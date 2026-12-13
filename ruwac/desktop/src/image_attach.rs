//! Native draft attachment runs on the existing authenticated terminal worker.
use crate::worker::Rpc;
#[path = "../../crates/ruwac-pty/src/attachment.rs"]
mod guard;
use serde_json::{Value, json};
use std::{
    io,
    path::Path,
    sync::atomic::{AtomicBool, Ordering},
    time::{Duration, Instant},
};

fn allowed(ticket: &AtomicBool) -> io::Result<()> {
    if ticket.load(Ordering::Acquire) {
        Ok(())
    } else {
        Err(io::Error::other(
            "Image attachment cancelled: focus, tab or target changed",
        ))
    }
}
fn target(
    rpc: &mut Rpc,
    session: &str,
    pane: &str,
    pid: Option<u64>,
    desktop_clipboard: bool,
) -> io::Result<u64> {
    let job = rpc.call("job.query", json!({"pane":pane}))?;
    let current = job["foreground"]["pid"]
        .as_u64()
        .ok_or_else(|| io::Error::other("Live agent foreground unavailable"))?;
    if job["session"] != session || job["selected"] != true || pid.is_some_and(|pid| pid != current)
    {
        return Err(io::Error::other("Image attachment target changed"));
    }
    let frame = rpc.call("client.render", json!({}))?;
    let selected = frame["panes"]
        .as_array()
        .and_then(|p| p.iter().find(|p| p["id"] == pane));
    if frame["active_pane"] != pane
        || !selected.is_some_and(|p| p["grid"]["bracketed_paste"] == true && p["ended"] != true)
    {
        return Err(io::Error::other(
            "Select a live agent pane with bracketed paste enabled",
        ));
    }
    let screen = rpc.call("pane.capture", json!({"pane":pane,"lines":100}))?;
    // A local nested RUWAC client hides the agent behind its own PTY; its
    // footer alone decides whether Ctrl+V may be forwarded.
    let text = screen["text"].as_str().unwrap_or("");
    let ready = match u32::try_from(current)
        .ok()
        .and_then(guard::foreground_provider)
    {
        Some(guard::Agent::Kimi) => desktop_clipboard && guard::kimi_draft_image(text).is_some(),
        Some(agent) => guard::ready(agent, text),
        None => {
            guard::ready(guard::Agent::Codex, text)
                || guard::ready(guard::Agent::Claude, text)
                || desktop_clipboard && guard::kimi_draft_image(text).is_some()
        }
    };
    if !ready {
        return Err(io::Error::other(
            "Wait until the agent's input box is ready (Codex loads its model first)",
        ));
    }
    Ok(current)
}
#[path = "../../crates/ruwac-pty/src/image_offer.rs"]
mod offer;
pub(crate) use offer::Process as ImagePasteProcess;

fn checked_target(
    rpc: &mut Rpc,
    session: &str,
    pane: &str,
    expected: Option<ImagePasteProcess>,
    desktop_clipboard: bool,
) -> io::Result<u64> {
    let pid = target(
        rpc,
        session,
        pane,
        expected.map(|process| u64::from(process.pid)),
        desktop_clipboard,
    )?;
    if expected.is_some_and(|process| !process.live()) {
        return Err(io::Error::other("Image attachment foreground changed"));
    }
    Ok(pid)
}

/// Bind the offer before forwarding Ctrl+V. The nested client claims using its
/// actual process identity and attaches through its existing authenticated RPC.
/// This worker returns immediately; focus cancellation stays with the GTK ticket.
pub fn start_nested(
    rpc: &mut Rpc,
    session: &str,
    pane: &str,
    path: &Path,
    expected: Option<ImagePasteProcess>,
    ticket: std::sync::Arc<AtomicBool>,
    done: std::sync::mpsc::SyncSender<Result<Value, String>>,
    desktop_clipboard: bool,
) -> io::Result<bool> {
    allowed(&ticket)?;
    let pid = checked_target(rpc, session, pane, expected, desktop_clipboard)?;
    if !local_ruwac_foreground(pid) {
        return Ok(false);
    }
    let expected = match expected {
        Some(process) => process,
        None => offer::Process::read(
            u32::try_from(pid).map_err(|_| io::Error::other("Invalid local TUI PID"))?,
        )?,
    };
    let worker = offer::Worker::reserve()?;
    let offer = offer::Offer::new(expected)?;
    let message = serde_json::to_vec(
        &json!({"version":1,"path":path,"desktop_clipboard":desktop_clipboard}),
    )?;
    if message.len() > offer::MAX_MESSAGE {
        return Err(io::Error::other("PNG handoff path too long"));
    }
    target(rpc, session, pane, Some(pid), desktop_clipboard)?;
    if !expected.live() {
        return Err(io::Error::other("Image attachment foreground changed"));
    }
    allowed(&ticket)?;
    rpc.call(
        "client.input",
        json!({"pane":pane,"kind":"keyboard","text":"\u{16}"}),
    )?;
    let pane = pane.to_owned();
    std::thread::spawn(move || {
        let _worker = worker;
        let result = (|| -> io::Result<Value> {
            let Some(mut stream) = offer.accept(|| ticket.load(Ordering::Acquire))? else {
                allowed(&ticket)?;
                // An older local TUI already received its native Ctrl+V. Keep
                // that compatibility route; absence of a claim is not proof
                // that the native clipboard failed or that the image attached.
                return Ok(json!({"pane":pane,"native_clipboard_key_forwarded":true,
                    "queued":true,"submitted":false,"consumed":false,
                    "draft_attachment_observed":false,"legacy_TUI":true}));
            };
            let request: Value = serde_json::from_slice(&offer::receive(&mut stream, || {
                ticket.load(Ordering::Acquire)
            })?)?;
            if request != json!({"version":1,"kind":"local-image"}) {
                return Err(io::Error::other("PNG handoff request rejected"));
            }
            allowed(&ticket)?;
            offer::send(&mut stream, &message)?;
            let mut result: Value = serde_json::from_slice(&offer::receive(&mut stream, || {
                ticket.load(Ordering::Acquire)
            })?)?;
            if result["version"] != 1 || result["queued"] != true || result["submitted"] != false {
                return Err(io::Error::other("PNG handoff receipt rejected"));
            }
            result["pane"] = json!(pane);
            result["local_nested_handoff"] = json!(true);
            result["draft_attachment_observed"] = json!(false);
            Ok(result)
        })()
        .map_err(|error| error.to_string());
        let _ = done.try_send(result);
    });
    Ok(true)
}

pub fn attach(
    rpc: &mut Rpc,
    session: &str,
    pane: &str,
    path: &Path,
    expected: Option<ImagePasteProcess>,
    ticket: &AtomicBool,
    native_api: bool,
    native_clipboard_key: bool,
    desktop_clipboard: bool,
) -> io::Result<Value> {
    allowed(ticket)?;
    let pid = checked_target(rpc, session, pane, expected, desktop_clipboard)?;
    let path = path
        .to_str()
        .ok_or_else(|| io::Error::other("Image path is not UTF-8"))?;
    // A local nested TUI owns another PTY, so its agent process is not in
    // this foreground group. Preserve the user's Ctrl+V instead of treating
    // the visible model footer as permission to inject a path through it.
    if native_clipboard_key && local_ruwac_foreground(pid) {
        checked_target(rpc, session, pane, expected, desktop_clipboard)?;
        allowed(ticket)?;
        rpc.call(
            "client.input",
            json!({"pane":pane,"kind":"keyboard","text":"\u{16}"}),
        )?;
        return Ok(json!({"pane":pane,"native_clipboard_key_forwarded":true,
            "submitted":false,"consumed":false,"queued":true}));
    }
    let process = u32::try_from(pid).map_err(|_| io::Error::other("Invalid foreground PID"))?;
    let kimi = desktop_clipboard && guard::foreground_provider(process) == Some(guard::Agent::Kimi);
    let agent = if kimi {
        guard::validate_file(path)?;
        guard::Agent::Kimi
    } else {
        guard::validate(path, process)?
    };
    // Daemons before v0.4.54 attach drafts only to Codex; their probe never
    // reports Claude Code. Use the guarded client paste route for them.
    let native_api = native_api
        && (agent != guard::Agent::Claude
            || rpc
                .call("agent.probe", json!({"pane":pane}))
                .is_ok_and(|probe| probe["adapter"] == "claude"));
    let before = rpc.call("pane.capture", json!({"pane":pane,"lines":100}))?;
    let image_count = |screen: &str| {
        if kimi {
            guard::kimi_draft_image(screen).unwrap_or(0)
        } else {
            guard::highest_image(screen)
        }
    };
    let before = image_count(before["text"].as_str().unwrap_or(""));
    target(rpc, session, pane, Some(pid), desktop_clipboard)?;
    if expected.is_some_and(|process| !process.live()) {
        return Err(io::Error::other("Image attachment foreground changed"));
    }
    allowed(ticket)?;
    if kimi {
        rpc.call(
            "pane.attachImage",
            json!({"pane":pane,"path":path,"foreground_pid":pid,"desktop_clipboard":true}),
        )?;
    } else if native_api {
        rpc.call(
            "pane.attachImage",
            json!({"pane":pane,"path":path,"foreground_pid":pid}),
        )?;
    } else {
        // Preserve old persistent engines. Same local process/file checks apply;
        // the already-authenticated attached client routes a literal path to the explicit pane.
        rpc.call(
            "client.input",
            json!({"pane":pane,"kind":"paste","text":path}),
        )?;
    }
    let end = Instant::now() + Duration::from_secs(3);
    let mut observed = false;
    while Instant::now() < end {
        if allowed(ticket).is_err() {
            break;
        }
        let job = rpc.call("job.query", json!({"pane":pane}))?;
        if job["foreground"]["pid"].as_u64() != Some(pid) {
            break;
        }
        let capture = rpc.call("pane.capture", json!({"pane":pane,"lines":100}))?;
        if image_count(capture["text"].as_str().unwrap_or("")) > before {
            observed = true;
            break;
        }
        std::thread::sleep(Duration::from_millis(40));
    }
    Ok(
        json!({"pane":pane,"path":path,"queued":true,"draft_attachment_observed":observed,"submitted":false,"consumed":false,"legacy_daemon":!native_api}),
    )
}

fn local_ruwac_foreground(pid: u64) -> bool {
    use std::os::unix::fs::MetadataExt;
    let root = std::path::PathBuf::from(format!("/proc/{pid}"));
    std::fs::metadata(&root).is_ok_and(|m| m.uid() == unsafe { libc::geteuid() })
        && std::fs::read_link(root.join("exe")).is_ok_and(|p| {
            p.file_name()
                .is_some_and(|n| n == "ruwac" || n == "ruwac (deleted)")
        })
}

fn local_foreground_for_key(pane_pid: u32, desktop_clipboard: bool) -> Option<ImagePasteProcess> {
    let stat = std::fs::read_to_string(format!("/proc/{pane_pid}/stat")).ok()?;
    // Field 8 is the controlling terminal's foreground process group.
    let group: u32 = stat
        .rsplit_once(") ")?
        .1
        .split_whitespace()
        .nth(5)?
        .parse()
        .ok()?;
    let process = ImagePasteProcess::read(group).ok()?;
    (guard::foreground_agent(group).is_some()
        || desktop_clipboard && guard::foreground_provider(group) == Some(guard::Agent::Kimi)
        || local_ruwac_foreground(u64::from(group)))
    .then_some(process)
}

/// GDK reads are asynchronous; the GTK thread continuously revokes worker delivery on focus changes.
pub fn clipboard(
    view: &std::rc::Rc<crate::view::View>,
    directory: std::path::PathBuf,
    selected: std::rc::Rc<dyn Fn() -> bool>,
    delay: Duration,
    done: impl FnOnce(Result<Value, String>) + 'static,
) {
    clipboard_route(view, directory, selected, delay, None, done);
}
pub fn clipboard_route(
    view: &std::rc::Rc<crate::view::View>,
    directory: std::path::PathBuf,
    selected: std::rc::Rc<dyn Fn() -> bool>,
    delay: Duration,
    remote: Option<crate::remote_image::Target>,
    done: impl FnOnce(Result<Value, String>) + 'static,
) {
    clipboard_route_inner(
        view, directory, selected, delay, remote, false, false, None, done,
    );
}
fn clipboard_route_inner(
    view: &std::rc::Rc<crate::view::View>,
    directory: std::path::PathBuf,
    selected: std::rc::Rc<dyn Fn() -> bool>,
    delay: Duration,
    remote: Option<crate::remote_image::Target>,
    native_clipboard_key: bool,
    desktop_clipboard: bool,
    expected: Option<ImagePasteProcess>,
    done: impl FnOnce(Result<Value, String>) + 'static,
) {
    use gtk::prelude::*;
    use std::sync::{Arc, mpsc};
    view.focus();
    let pane = view.target.borrow().clone();
    let epoch = view.broker.borrow().epoch();
    let valid = move |v: &crate::view::View| {
        selected()
            && !v.detached.get()
            && v.area.has_focus()
            && v.root
                .root()
                .and_downcast::<gtk::Window>()
                .is_some_and(|w| w.is_active())
            && *v.target.borrow() == pane
            && v.broker.borrow().active() == Some(v.session.as_str())
            && v.broker.borrow().epoch() == epoch
    };
    if !valid(view) {
        done(Err(
            "Select and focus the intended agent pane before attaching an image".into(),
        ));
        return;
    }
    let limit =
        match crate::staging::available_copies(&directory, if remote.is_some() { 3 } else { 2 }) {
            Ok(v) => v,
            Err(e) => {
                done(Err(e.to_string()));
                return;
            }
        };
    let weak = std::rc::Rc::downgrade(view);
    crate::clipboard::ingest_png(
        &view.area.display().clipboard(),
        directory,
        view.broker.clone(),
        epoch,
        limit,
        delay,
        move |result| {
            let image = match result {
                Ok(image) => image,
                Err(error) => {
                    done(Err(error));
                    return;
                }
            };
            let Some(view) = weak.upgrade() else {
                let _ = std::fs::remove_file(&image.path);
                done(Err("Terminal view closed".into()));
                return;
            };
            if !valid(&view) {
                let _ = std::fs::remove_file(&image.path);
                done(Err(
                    "Image attachment cancelled: focus or tab changed".into()
                ));
                return;
            }
            if let Err(error) = crate::staging::retain(&image.path) {
                let _ = std::fs::remove_file(&image.path);
                done(Err(error.to_string()));
                return;
            }
            let allowed = Arc::new(AtomicBool::new(true));
            let (send, receive) = mpsc::sync_channel(1);
            let remote_delivery = remote.is_some();
            let queued = if let Some(target) = remote {
                let (path, ticket) = (image.path.clone(), allowed.clone());
                std::thread::spawn(move || {
                    let result = crate::remote_image::send(&target, &path, &ticket);
                    let _ = send.send(result);
                });
                Ok(())
            } else {
                view.worker
                    .borrow()
                    .send(crate::worker::Command::AttachImage {
                        pane: view.target.borrow().clone(),
                        path: image.path.clone(),
                        allowed: allowed.clone(),
                        native_clipboard_key,
                        desktop_clipboard,
                        expected,
                        done: send,
                    })
            };
            if let Err(error) = queued {
                done(Err(error));
                return;
            }
            let end = Instant::now() + Duration::from_secs(if remote_delivery { 75 } else { 15 });
            let mut done = Some(done);
            gtk::glib::timeout_add_local(Duration::from_millis(16), move || {
                let valid = weak.upgrade().is_some_and(|view| valid(&view));
                if !valid {
                    allowed.store(false, Ordering::Release);
                }
                match receive.try_recv() {
                    Ok(result) => {
                        allowed.store(false, Ordering::Release);
                        let result = result
                            .map_err(|error| {
                                format!("{error}. Staged PNG retained at {}", image.path.display())
                            })
                            .map(|mut receipt| {
                                receipt["sha256"] = json!(image.sha256);
                                receipt["bytes"] = json!(image.bytes);
                                receipt["width"] = json!(image.width);
                                receipt["height"] = json!(image.height);
                                receipt["retention_hours"] = json!(24);
                                receipt["focus_current"] = json!(valid);
                                receipt
                            });
                        if let Some(done) = done.take() {
                            done(result);
                        }
                        gtk::glib::ControlFlow::Break
                    }
                    Err(mpsc::TryRecvError::Disconnected) => {
                        if let Some(done) = done.take() {
                            done(Err("Attachment worker disconnected; staged image retained, inspect the draft before retrying".into()));
                        }
                        gtk::glib::ControlFlow::Break
                    }
                    Err(mpsc::TryRecvError::Empty) if Instant::now() >= end => {
                        allowed.store(false, Ordering::Release);
                        if let Some(done) = done.take() {
                            done(Err("Attachment result timed out; staged image retained, inspect the draft before retrying".into()));
                        }
                        gtk::glib::ControlFlow::Break
                    }
                    _ => gtk::glib::ControlFlow::Continue,
                }
            });
        },
    );
}

/// Local image keys and the explicit Controls action share the guarded route.
/// Screen text is only a routing hint; worker process/file/model checks remain
/// authoritative before a path can reach a draft. Other programs keep their keys.
pub fn try_clipboard_paste(
    view: &std::rc::Rc<crate::view::View>,
    directory: Option<std::path::PathBuf>,
    require_foreground: bool,
    desktop_clipboard: bool,
) -> bool {
    use gtk::prelude::*;
    let formats = view.area.display().clipboard().formats();
    if !formats.contain_mime_type("image/png")
        || !desktop_clipboard
            && (formats.contain_mime_type("text/plain")
                || formats.contain_mime_type("text/plain;charset=utf-8"))
    {
        return false;
    }
    let expected = {
        let frame = view.frame.borrow();
        let pane = view.target.borrow();
        let Some(row) = frame
            .as_ref()
            .and_then(|frame| frame["panes"].as_array())
            .and_then(|panes| panes.iter().find(|p| p["id"] == pane.as_str()))
            .filter(|row| local_model_hint(&row["grid"], desktop_clipboard))
        else {
            return false;
        };
        if require_foreground {
            let Some(process) = row["pid"]
                .as_u64()
                .and_then(|pid| u32::try_from(pid).ok())
                .and_then(|pid| local_foreground_for_key(pid, desktop_clipboard))
            else {
                return false;
            };
            Some(process)
        } else {
            None
        }
    };
    let Some(directory) = directory else {
        view.warn("Private image staging is unavailable");
        return true;
    };
    if view.image_paste_pending() {
        view.warn("An image paste is already in progress");
        return true;
    }
    let ticket = view.begin_image_paste();
    let (valid_ticket, valid_view) = (ticket.clone(), std::rc::Rc::downgrade(view));
    let selected: std::rc::Rc<dyn Fn() -> bool> = std::rc::Rc::new(move || {
        valid_ticket.load(Ordering::Acquire)
            && valid_view.upgrade().is_some_and(|v| v.root.is_mapped())
    });
    let weak = std::rc::Rc::downgrade(view);
    view.warn("Reading clipboard PNG for the selected agent draft…");
    clipboard_route_inner(
        view,
        directory,
        selected,
        Duration::ZERO,
        None,
        true,
        desktop_clipboard,
        expected,
        move |result| {
            let Some(view) = weak.upgrade() else {
                return;
            };
            if !view.end_image_paste(&ticket) {
                return;
            }
            match result {
                Ok(receipt)
                    if receipt["local_nested_handoff"] == true
                        && receipt["focus_current"] == true =>
                {
                    view.warn("PNG sent to the nested agent draft; inspect it before submitting.")
                }
                Ok(receipt) if receipt["native_clipboard_key_forwarded"] == true => view
                    .warn("Ctrl+V forwarded to the nested RUWAC session; check the agent draft."),
                Ok(receipt)
                    if receipt["draft_attachment_observed"] == true
                        && receipt["focus_current"] == true =>
                {
                    view.warn("PNG attached to the draft; submit it when ready.")
                }
                Ok(_) => {
                    view.warn("Image attachment not confirmed; inspect the draft before retrying.")
                }
                Err(error) => view.warn(&error),
            }
        },
    );
    true
}

fn local_model_hint(grid: &Value, desktop_clipboard: bool) -> bool {
    if grid["bracketed_paste"] != true {
        return false;
    }
    let Some(rows) = grid["cells"].as_array() else {
        return false;
    };
    let mut text = String::new();
    for row in rows.iter().skip(rows.len().saturating_sub(100)) {
        if let Some(cells) = row.as_array() {
            for cell in cells {
                text.push_str(cell[0].as_str().unwrap_or(""));
            }
        }
        text.push('\n');
    }
    // Either supported agent's input footer: Codex or Claude Code. (Only Codex
    // was recognized before, so Ctrl+V into a nested Claude Code fell through
    // to a text paste of an image-only clipboard and sent nothing.)
    guard::ready(guard::Agent::Codex, &text)
        || guard::ready(guard::Agent::Claude, &text)
        || desktop_clipboard && guard::kimi_draft_image(&text).is_some()
}

#[cfg(test)]
mod local_paste_tests {
    use super::*;
    #[test]
    fn kimi_desktop_clipboard_requires_explicit_controls_and_a_ready_grid() {
        let cells = ["╭────╮", "│ >  │", "╰────╯", "context: 0%"].map(|line| {
            line.chars()
                .map(|c| json!([c.to_string()]))
                .collect::<Vec<_>>()
        });
        let mut grid = json!({"bracketed_paste":true,"cells":cells});

        assert!(!local_model_hint(&grid, false));
        assert!(local_model_hint(&grid, true));
        grid["bracketed_paste"] = json!(false);
        assert!(!local_model_hint(&grid, true));
    }
    #[test]
    fn routing_hint_requires_ready_grid_but_never_authorizes_a_process() {
        let mut grid = json!({"bracketed_paste":true,"cells":[[["GPT-6.1-Sol"]]]});
        assert!(local_model_hint(&grid, false));
        grid["bracketed_paste"] = json!(false);
        assert!(!local_model_hint(&grid, false));
        grid["bracketed_paste"] = json!(true);
        grid["cells"] = json!([[["shell prompt"]]]);
        assert!(!local_model_hint(&grid, false));
        // Claude Code's footer, full and shortened, also routes the image.
        for footer in [
            "  ⏵⏵ auto mode on (shift+tab to cycle)",
            "  ? for shortcuts",
            "  ⏵⏵ auto mode on · 1 shell",
        ] {
            let cells: Vec<Value> = footer.chars().map(|c| json!([c.to_string()])).collect();
            grid["cells"] = json!([cells]);
            assert!(local_model_hint(&grid, false), "{footer}");
        }
        assert!(!local_model_hint(&json!({}), false));
    }
}
