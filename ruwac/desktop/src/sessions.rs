use crate::{clipboard::Broker, view::View, worker::Rpc};
use adw::prelude::*;
use gtk::glib;
use serde_json::{Value, json};
use std::{cell::RefCell, path::PathBuf, rc::Rc, time::Duration};

pub fn append(
    tabs: &adw::TabView,
    views: &Rc<RefCell<Vec<Rc<View>>>>,
    socket: &PathBuf,
    broker: &Broker,
    id: &str,
    name: &str,
) -> Rc<View> {
    if let Some(v) = views.borrow().iter().find(|v| v.session == id).cloned() {
        if let Some(page) = crate::tiles::page(tabs, &v.root) {
            tabs.set_selected_page(&page);
        }
        v.focus();
        return v;
    }
    let v = View::new(socket.clone(), id.into(), broker.clone());
    let page = crate::tiles::append(tabs, &v.root);
    page.set_title(&terminal_title(name));
    views.borrow_mut().push(v.clone());
    tabs.set_selected_page(&page);
    v.focus();
    v
}
/// Create the replacement before closing an ended view, including the only tab.
pub fn install_recovery(
    window: &adw::ApplicationWindow,
    tabs: &adw::TabView,
    views: &Rc<RefCell<Vec<Rc<View>>>>,
    socket: &PathBuf,
    broker: &Broker,
) {
    let group = gtk::gio::SimpleActionGroup::new();
    let busy = Rc::new(std::cell::Cell::new(false));
    for (name, replace) in [("new", false), ("replace", true)] {
        let action = gtk::gio::SimpleAction::new(name, Some(&String::static_variant_type()));
        let (t, v, s, b) = (
            tabs.downgrade(),
            views.clone(),
            socket.clone(),
            broker.clone(),
        );
        let busy = busy.clone();
        action.connect_activate(move |_, parameter| {
            let Some(old) = parameter.and_then(|p| p.str()).map(str::to_owned) else { return; };
            let Some(tabs) = t.upgrade() else { return; };
            let previous = v.borrow().iter().find(|view| view.session == old && crate::tiles::page(&tabs, &view.root).is_some()).cloned();
            let Some(previous) = previous else { return; };
            if busy.replace(true) { return; }
            let (tx, rx) = std::sync::mpsc::sync_channel(1);
            let worker_socket = s.clone();
            std::thread::spawn(move || {
                let result = (|| {
                    let mut rpc = Rpc::connect(&worker_socket)?;
                    rpc.call("session.create", json!({"name":"Terminal","argv":crate::shell::default_terminal_argv().map_err(std::io::Error::other)?}))
                })();
                let _ = tx.send(result);
            });
            let (t, v, s, b) = (t.clone(), v.clone(), s.clone(), b.clone());
            let busy = busy.clone();
            glib::timeout_add_local(Duration::from_millis(20), move || match rx.try_recv() {
                Ok(Ok(reply)) => {
                    busy.set(false);
                    if let (Some(tabs), Some(id)) = (t.upgrade(), reply["session"].as_str()) {
                        append(&tabs, &v, &s, &b, id, "Terminal");
                        if replace {
                            if let Some(page) = crate::tiles::page(&tabs, &previous.root) { tabs.close_page(&page); }
                        }
                    } else { previous.warn("New terminal was not created; the previous tab remains open"); }
                    glib::ControlFlow::Break
                }
                Ok(Err(error)) => { busy.set(false); previous.warn(&format!("New terminal failed: {error}")); glib::ControlFlow::Break }
                Err(std::sync::mpsc::TryRecvError::Empty) => glib::ControlFlow::Continue,
                Err(_) => { busy.set(false); previous.warn("New terminal request failed; the previous tab remains open"); glib::ControlFlow::Break }
            });
        });
        group.add_action(&action);
    }
    window.insert_action_group("terminal", Some(&group));
}
pub fn controls(
    tabs: adw::TabView,
    views: Rc<RefCell<Vec<Rc<View>>>>,
    socket: PathBuf,
    broker: Broker,
) -> gtk::Box {
    let root = gtk::Box::new(gtk::Orientation::Horizontal, 6);
    let add = gtk::Button::with_label("New terminal");
    add.set_widget_name("terminal-new");
    let reopen = gtk::Button::with_label("Sessions…");
    root.append(&add);
    root.append(&reopen);
    let (t, v, s, b) = (tabs.clone(), views.clone(), socket.clone(), broker.clone());
    add.connect_clicked(move |button| {
        button.set_sensitive(false);
        let (tx, rx) = std::sync::mpsc::sync_channel(1);
        let worker_socket = s.clone();
        std::thread::spawn(move || {
            let r = (|| {
                let mut rpc = Rpc::connect(&worker_socket)?;
                rpc.call("session.create", json!({"name":"Terminal","argv":crate::shell::default_terminal_argv().map_err(|e| std::io::Error::other(e))?}))
            })();
            let _ = tx.send(r);
        });
        let (t, v, s, b, button) = (t.clone(), v.clone(), s.clone(), b.clone(), button.clone());
        glib::timeout_add_local(Duration::from_millis(20), move || match rx.try_recv() {
            Ok(r) => {
                button.set_sensitive(true);
                match r {
                    Ok(r) => {
                        if let Some(id) = r["session"].as_str() {
                            append(&t, &v, &s, &b, id, "Terminal");
                        }
                    }
                    Err(e) => button.set_tooltip_text(Some(&e.to_string())),
                }
                glib::ControlFlow::Break
            }
            Err(std::sync::mpsc::TryRecvError::Empty) => glib::ControlFlow::Continue,
            Err(_) => {
                button.set_sensitive(true);
                button.set_tooltip_text(Some("Session request failed"));
                glib::ControlFlow::Break
            }
        });
    });
    let (t, v, s, b) = (tabs, views, socket.clone(), broker);
    reopen.connect_clicked(move |button| {
        let dialog = gtk::Dialog::builder()
            .title("Persistent terminal sessions")
            .modal(true)
            .default_width(520)
            .build();
        if let Some(w) = button.root().and_then(|w| w.downcast::<gtk::Window>().ok()) {
            dialog.set_transient_for(Some(&w));
        }
        dialog.add_button("Close", gtk::ResponseType::Close);
        dialog.connect_response(|d, _| d.close());
        let status = gtk::Label::new(Some("Loading…"));
        dialog.content_area().append(&status);
        dialog.present();
        let (tx, rx) = std::sync::mpsc::sync_channel(1);
        let socket = s.clone();
        std::thread::spawn(move || {
            let r = (|| {
                let mut rpc = Rpc::connect(&socket)?;
                rpc.call("session.list", json!({}))
            })();
            let _ = tx.send(r);
        });
        let (t, v, s, b, d) = (
            t.clone(),
            v.clone(),
            s.clone(),
            b.clone(),
            dialog.downgrade(),
        );
        glib::timeout_add_local(Duration::from_millis(20), move || {
            let Some(d) = d.upgrade().filter(|d| d.is_visible()) else {
                return glib::ControlFlow::Break;
            };
            match rx.try_recv() {
                Ok(r) => {
                    match r {
                        Ok(Value::Array(rows)) => {
                            status.set_text(
                                "Reopen a view. Closing a tab leaves its processes running.",
                            );
                            for row in rows {
                                if let (Some(id), Some(name)) =
                                    (row["id"].as_str(), row["name"].as_str())
                                {
                                    let button = gtk::Button::with_label(&format!(
                                        "{} · {} · {} windows{}",
                                        name,
                                        &id[..id.len().min(16)],
                                        row["windows"].as_array().map_or(0, Vec::len),
                                        if row["restored"] == true {
                                            " · restored history"
                                        } else {
                                            ""
                                        }
                                    ));
                                    button.set_tooltip_text(Some(id));
                                    d.content_area().append(&button);
                                    let (t, v, s, b, id, name, d) = (
                                        t.clone(),
                                        v.clone(),
                                        s.clone(),
                                        b.clone(),
                                        id.to_owned(),
                                        name.to_owned(),
                                        d.clone(),
                                    );
                                    button.connect_clicked(move |_| {
                                        append(&t, &v, &s, &b, &id, &name);
                                        d.close();
                                    });
                                }
                            }
                        }
                        Ok(_) => status.set_text("Invalid session response"),
                        Err(e) => status.set_text(&e.to_string()),
                    };
                    glib::ControlFlow::Break
                }
                Err(std::sync::mpsc::TryRecvError::Empty) => glib::ControlFlow::Continue,
                Err(_) => {
                    status.set_text("Session list failed");
                    glib::ControlFlow::Break
                }
            }
        });
    });
    root
}

fn agent_job<'a>(target: &crate::launches::AgentTarget, jobs: &'a [Value]) -> Option<&'a Value> {
    jobs.iter().find(|job| {
        job["id"] == target.pane
            && job["session"] == target.session
            && job["window"] == target.window
    })
}

fn observed_agent_terminal(
    target: &crate::launches::AgentTarget,
    job: Option<&Value>,
) -> &'static str {
    let Some(job) = job else {
        return "Terminal state unknown";
    };
    let pid = job["pid"].as_u64();
    let matches_pid = pid == Some(u64::from(target.pid));
    match job["phase"].as_str() {
        Some("running") if matches_pid => "Terminal running",
        Some("ended" | "exited" | "restored_history") if matches_pid || pid.is_none() => {
            "Terminal ended"
        }
        _ => "Terminal state unknown",
    }
}

fn agent_terminal_activity(
    target: &crate::launches::AgentTarget,
    job: Option<&Value>,
    session_available: bool,
) -> String {
    if !session_available {
        return "Saved terminal unavailable".into();
    }
    let state = observed_agent_terminal(target, job);
    if let Some(job) = job.filter(|row| row["pid"].as_u64() == Some(u64::from(target.pid))) {
        let age = &job["last_output_age_ms"];
        if age.is_u64() {
            return format!(
                "{state} · Last terminal output {} ago",
                crate::jobs::age(age)
            );
        }
    }
    state.into()
}

/// Agent sessions for the agent menu, filled asynchronously.
pub fn agent_sessions(
    tabs: adw::TabView,
    views: Rc<RefCell<Vec<Rc<View>>>>,
    socket: PathBuf,
    broker: Broker,
) -> gtk::Box {
    crate::launches::refresh();
    let body = gtk::Box::new(gtk::Orientation::Vertical, 4);
    body.set_widget_name("agent-sessions");
    let heading = gtk::Label::new(Some("Agent sessions"));
    heading.set_xalign(0.0);
    heading.add_css_class("heading");
    body.append(&heading);
    let status = gtk::Label::new(Some("Loading…"));
    status.set_xalign(0.0);
    status.add_css_class("dim-label");
    body.append(&status);
    let (tx, rx) = std::sync::mpsc::sync_channel(1);
    let list_socket = socket.clone();
    std::thread::spawn(move || {
        let result = Rpc::connect(&list_socket).and_then(|mut rpc| {
            let sessions = rpc.call("session.list", json!({}))?;
            let jobs = if sessions.as_array().is_some_and(|rows| !rows.is_empty()) {
                crate::jobs::fetch_with(|method, params| rpc.call(method, params))
                    .unwrap_or_default()
            } else {
                Vec::new()
            };
            Ok((sessions, jobs))
        });
        let _ = tx.send(result);
    });
    let weak = body.downgrade();
    glib::timeout_add_local(Duration::from_millis(20), move || {
        let Some(body) = weak.upgrade() else {
            return glib::ControlFlow::Break;
        };
        if crate::launches::loading() {
            return glib::ControlFlow::Continue;
        }
        let (sessions, jobs, live_list_available) = match rx.try_recv() {
            Err(std::sync::mpsc::TryRecvError::Empty) => return glib::ControlFlow::Continue,
            Ok(Ok((Value::Array(sessions), jobs))) => (sessions, jobs, true),
            _ => (Vec::new(), Vec::new(), false),
        };
        let names: std::collections::HashMap<_, _> = sessions
            .iter()
            .filter_map(|row| Some((row["id"].as_str()?, row["name"].as_str()?)))
            .collect();
        let mut targets = crate::launches::agent_targets();
        targets.sort_by_key(|target| !names.contains_key(target.session.as_str()));
        let mut buttons = Vec::new();
        for target in targets {
            let name = names
                .get(target.session.as_str())
                .map(|name| (*name).to_owned());
            let job = agent_job(&target, &jobs);
            let activity = agent_terminal_activity(&target, job, name.is_some());
            let window = job.and_then(|job| job["window_name"].as_str());
            let title = match (&name, window) {
                (Some(name), Some(window)) => format!("{name} / {window}"),
                (Some(name), None) => name.clone(),
                (None, _) => "Saved terminal".into(),
            };
            let label = format!("{} · {} · {title}", target.provider, target.machine);
            let button = gtk::Button::new();
            button.set_widget_name("agent-session");
            button.add_css_class("flat");
            button.set_tooltip_text(Some(&format!("{}\n{label}", target.pane)));
            let details = target.configured_session.as_ref().map_or_else(
                || activity.clone(),
                |session| format!("{activity} · Configured session: {session}"),
            );
            let accessible = format!("{label}. {details}");
            button.update_property(&[gtk::accessible::Property::Label(&accessible)]);
            let content = gtk::Box::new(gtk::Orientation::Vertical, 0);
            let title_label = gtk::Label::new(Some(&label));
            title_label.set_xalign(0.0);
            title_label.set_ellipsize(gtk::pango::EllipsizeMode::End);
            content.append(&title_label);
            let summary = gtk::Label::new(Some(&details));
            summary.set_xalign(0.0);
            summary.set_ellipsize(gtk::pango::EllipsizeMode::End);
            summary.add_css_class("dim-label");
            content.append(&summary);
            button.set_child(Some(&content));
            let (t, v, s, b) = (tabs.clone(), views.clone(), socket.clone(), broker.clone());
            let status = status.clone();
            let searchable = format!("{label} {} {details}", target.pane).to_lowercase();
            button.set_sensitive(name.is_some());
            button.connect_clicked(move |button| {
                let Some(name) = &name else {
                    return;
                };
                if !crate::launches::agent_target_current(&target) {
                    status.set_text("Saved agent changed. Reopen this menu to refresh it.");
                    return;
                }
                append(&t, &v, &s, &b, &target.session, name).focus_launch_pane(
                    &target.window,
                    &target.pane,
                    target.pid,
                );
                if let Some(pop) = button
                    .ancestor(gtk::Popover::static_type())
                    .and_downcast::<gtk::Popover>()
                {
                    pop.popdown();
                }
            });
            buttons.push((button, searchable));
        }
        status.set_text(if !live_list_available {
            "Live terminal list unavailable"
        } else if buttons.is_empty() {
            "None yet — start one from a host below"
        } else if !buttons.iter().any(|(button, _)| button.is_sensitive()) {
            "No saved terminal is currently available"
        } else {
            "Choose a saved agent terminal"
        });
        if buttons.len() > 1 {
            let search = gtk::SearchEntry::new();
            search.set_placeholder_text(Some("Provider, machine, session or state"));
            search.connect_search_changed({
                let buttons: Vec<_> = buttons
                    .iter()
                    .map(|(button, text)| (button.downgrade(), text.clone()))
                    .collect();
                move |search| {
                    let query = search.text().to_lowercase();
                    for (button, text) in &buttons {
                        if let Some(button) = button.upgrade() {
                            button.set_visible(
                                query.split_whitespace().all(|word| text.contains(word)),
                            );
                        }
                    }
                }
            });
            body.append(&search);
        }
        for (button, _) in buttons {
            body.append(&button);
        }
        glib::ControlFlow::Break
    });
    body
}

#[cfg(test)]
mod agent_menu_tests {
    use super::*;

    #[test]
    fn only_a_matching_saved_pane_and_pid_can_report_running() {
        let target = crate::launches::AgentTarget {
            session: "session-a".into(),
            window: "window-a".into(),
            pane: "pane-a".into(),
            pid: 3,
            provider: "codex".into(),
            machine: "host".into(),
            configured_session: None,
        };
        let mut row = json!({"id":"pane-a","session":"session-a","window":"window-a","pid":3,
                             "phase":"running","last_output_age_ms":12_000});
        let observed = |row| {
            let jobs = [row];
            observed_agent_terminal(&target, agent_job(&target, &jobs))
        };
        assert_eq!(observed(row.clone()), "Terminal running");
        assert_eq!(
            agent_terminal_activity(&target, Some(&row), true),
            "Terminal running · Last terminal output 12s ago"
        );
        assert_eq!(
            agent_terminal_activity(&target, Some(&row), false),
            "Saved terminal unavailable"
        );
        row["pid"] = json!(4);
        assert_eq!(observed(row.clone()), "Terminal state unknown");
        assert_eq!(
            agent_terminal_activity(&target, Some(&row), true),
            "Terminal state unknown"
        );
        row["pid"] = json!(3);
        row["phase"] = json!("ended");
        assert_eq!(observed(row.clone()), "Terminal ended");
        row["pid"] = json!(4);
        row["phase"] = json!("exited");
        assert_eq!(observed(row.clone()), "Terminal state unknown");
        row["pid"] = Value::Null;
        assert_eq!(observed(row.clone()), "Terminal ended");
        row["window"] = json!("window-b");
        assert_eq!(observed(row), "Terminal state unknown");
    }
}

pub fn fixture(widget: &impl IsA<gtk::Widget>, label: &str) -> bool {
    let widget = widget.as_ref();
    if let Some(button) = widget.downcast_ref::<gtk::Button>() {
        if (label == "New terminal" && button.widget_name() == "terminal-new")
            || button.label().as_deref() == Some(label)
            || button
                .tooltip_text()
                .is_some_and(|t| t.lines().next() == Some(label))
        {
            button.emit_clicked();
            return true;
        }
    }
    let mut child = widget.first_child();
    while let Some(w) = child {
        if fixture(&w, label) {
            return true;
        }
        child = w.next_sibling();
    }
    false
}

/// Only the generic local tab gets a host suffix; named remote/agent sessions
/// retain their explicit endpoint names. No shell command or network lookup.
pub fn terminal_title(name: &str) -> String {
    if name != "Terminal" {
        return name.into();
    }
    static HOST: std::sync::OnceLock<String> = std::sync::OnceLock::new();
    let host = HOST.get_or_init(|| {
        let mut buf = [0u8; 256];
        if unsafe { libc::gethostname(buf.as_mut_ptr().cast(), buf.len()) } != 0 {
            return "local".into();
        }
        let end = buf.iter().position(|b| *b == 0).unwrap_or(buf.len());
        let text: String = String::from_utf8_lossy(&buf[..end])
            .chars()
            .filter(|c| !c.is_control())
            .take(80)
            .collect();
        if text.is_empty() {
            "local".into()
        } else {
            text
        }
    });
    format!("Terminal · {host}")
}
