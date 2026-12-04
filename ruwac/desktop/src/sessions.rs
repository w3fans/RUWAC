use crate::{clipboard::Broker, view::View, worker::Rpc};
use adw::prelude::*;
use gtk::glib;
use serde_json::{Value, json};
use std::{cell::RefCell, collections::HashSet, path::PathBuf, rc::Rc, time::Duration};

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

fn agent_button(target: &crate::launches::AgentTarget, title: &str, activity: &str) -> gtk::Button {
    let label = format!("{} · {} · {title}", target.provider, target.machine);
    let details = target.configured_session.as_ref().map_or_else(
        || activity.to_owned(),
        |session| format!("{activity} · Configured session: {session}"),
    );
    agent_menu_button(&target.pane, &label, &details)
}

fn agent_menu_button(pane: &str, label: &str, details: &str) -> gtk::Button {
    let button = gtk::Button::new();
    button.set_widget_name("agent-session");
    button.add_css_class("flat");
    button.set_tooltip_text(Some(&format!("{pane}\n{label}\n{details}")));
    let accessible = format!("{label}. {details}");
    button.update_property(&[gtk::accessible::Property::Label(&accessible)]);
    let content = gtk::Box::new(gtk::Orientation::Vertical, 0);
    for (text, secondary) in [(label, false), (details, true)] {
        let line = gtk::Label::new(Some(text));
        line.set_xalign(0.0);
        line.set_ellipsize(gtk::pango::EllipsizeMode::End);
        if secondary {
            line.add_css_class("dim-label");
        }
        content.append(&line);
    }
    button.set_child(Some(&content));
    button
}

fn filter_agent_row(row: &impl IsA<gtk::Widget>, query: &str) {
    let searchable = row.tooltip_text().unwrap_or_default().to_lowercase();
    row.set_visible(
        query
            .split_whitespace()
            .all(|word| searchable.contains(word)),
    );
}

fn add_agent_row(rows: &gtk::Box, search: &gtk::SearchEntry, button: &gtk::Button) {
    filter_agent_row(button, &search.text().to_lowercase());
    rows.append(button);
    search.set_visible(true);
}

#[derive(Debug, PartialEq, Eq)]
pub(crate) struct ObservedAgent<'a> {
    process: &'a str,
    session: &'a str,
    window: &'a str,
    pane: &'a str,
    pty_pid: u32,
    foreground_pid: u32,
    started_ms: u64,
}

impl<'a> ObservedAgent<'a> {
    pub(crate) fn from_job(job: &'a Value) -> Option<Self> {
        if job["phase"] != "running" {
            return None;
        }
        let process = job["foreground"]["command"].as_str()?;
        if !matches!(process, "codex" | "claude" | "kimi") {
            return None;
        }
        Some(Self {
            process,
            session: job["session"].as_str()?,
            window: job["window"].as_str()?,
            pane: job["pane"].as_str()?,
            pty_pid: u32::try_from(job["pid"].as_u64()?).ok()?,
            foreground_pid: u32::try_from(job["foreground"]["pid"].as_u64()?).ok()?,
            started_ms: job["started_ms"].as_u64()?,
        })
    }

    pub(crate) fn fingerprint(&self) -> String {
        use sha2::{Digest, Sha256};
        let identity = json!([
            self.process,
            self.session,
            self.window,
            self.pane,
            self.pty_pid,
            self.foreground_pid,
            self.started_ms
        ]);
        format!("{:x}", Sha256::digest(identity.to_string()))
    }
}

pub(crate) fn observed_agent_for_window(
    rpc: &mut Rpc,
    pane: &str,
    daemon: &str,
    fingerprint: &str,
) -> std::io::Result<(String, String, String, u32)> {
    if rpc.daemon_identity()? != daemon {
        return Err(std::io::Error::other("The selected engine changed"));
    }
    let job = rpc.call("job.query", json!({"pane":pane}))?;
    let target = ObservedAgent::from_job(&job)
        .filter(|target| target.pane == pane && target.fingerprint() == fingerprint)
        .ok_or_else(|| std::io::Error::other("The selected foreground process changed"))?;
    Ok((
        target.session.to_owned(),
        target.window.to_owned(),
        target.pane.to_owned(),
        target.pty_pid,
    ))
}

fn observed_agent_row(job: &Value, engine: Option<&str>) -> Option<gtk::Button> {
    let target = ObservedAgent::from_job(job)?;
    let host = job["host"].as_str().unwrap_or("Local terminal");
    let name = job["session_name"].as_str().unwrap_or("Terminal");
    let window = job["window_name"].as_str().unwrap_or("Window");
    let mut title = format!("{} · {host} · {name} / {window}", target.process);
    if let Some(version) = engine {
        title.push_str(&format!(" · Engine {version}"));
    }
    let mut details = format!(
        "Foreground PID {} · Agent state unknown",
        target.foreground_pid
    );
    if job["last_output_age_ms"].is_u64() {
        details.push_str(&format!(
            " · Last terminal output {} ago",
            crate::jobs::age(&job["last_output_age_ms"])
        ));
    }
    if let Some(cwd) = job["foreground"]["cwd"].as_str() {
        details.push_str(&format!(" · {cwd}"));
    }
    Some(agent_menu_button(target.pane, &title, &details))
}

fn observed_agent_button(
    job: Value,
    tabs: adw::TabView,
    views: Rc<RefCell<Vec<Rc<View>>>>,
    socket: PathBuf,
    broker: Broker,
    status: gtk::Label,
) -> Option<gtk::Button> {
    let button = observed_agent_row(&job, None)?;
    let status = status.downgrade();
    let job = Rc::new(job);
    button.connect_clicked(move |button| {
        let Some(target) = ObservedAgent::from_job(&job) else {
            return;
        };
        button.set_sensitive(false);
        let (tx, rx) = std::sync::mpsc::sync_channel(1);
        let (socket, pane) = (socket.clone(), target.pane.to_owned());
        let query_socket = socket.clone();
        std::thread::spawn(move || {
            let result = Rpc::connect(&query_socket)
                .and_then(|mut rpc| rpc.call("job.query", json!({"pane":pane})));
            let _ = tx.send(result);
        });
        let (button, status, job) = (button.downgrade(), status.clone(), job.clone());
        let (tabs, views, broker) = (tabs.clone(), views.clone(), broker.clone());
        glib::timeout_add_local(Duration::from_millis(20), move || {
            let Some(button) = button.upgrade() else {
                return glib::ControlFlow::Break;
            };
            if !button.is_mapped() {
                button.set_sensitive(true);
                return glib::ControlFlow::Break;
            }
            let current = match rx.try_recv() {
                Err(std::sync::mpsc::TryRecvError::Empty) => return glib::ControlFlow::Continue,
                Ok(Ok(value)) => value,
                _ => Value::Null,
            };
            match ObservedAgent::from_job(&current) {
                Some(target) if Some(&target) == ObservedAgent::from_job(&job).as_ref() => {
                    let name = current["session_name"].as_str().unwrap_or("Terminal");
                    append(&tabs, &views, &socket, &broker, target.session, name)
                        .focus_job_pane(target.window, target.pane, Some(target.pty_pid));
                    if let Some(pop) = button.ancestor(gtk::Popover::static_type()).and_downcast::<gtk::Popover>() {
                        pop.popdown();
                    }
                }
                _ => {
                    if let Some(status) = status.upgrade() {
                        status.set_text("Foreground process changed or is unavailable. Reopen Agents to refresh.");
                    }
                }
            }
            glib::ControlFlow::Break
        });
    });
    Some(button)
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
    status.set_widget_name("agent-session-status");
    status.set_xalign(0.0);
    status.add_css_class("dim-label");
    body.append(&status);
    let search = gtk::SearchEntry::new();
    search.set_widget_name("agent-session-search");
    search.set_placeholder_text(Some("Provider, machine, session, project or state"));
    search.set_visible(false);
    body.append(&search);
    let rows = gtk::Box::new(gtk::Orientation::Vertical, 4);
    body.append(&rows);
    let weak_rows = rows.downgrade();
    search.connect_search_changed(move |search| {
        let query = search.text().to_lowercase();
        let mut next = weak_rows.upgrade().and_then(|rows| rows.first_child());
        while let Some(row) = next {
            filter_agent_row(&row, &query);
            next = row.next_sibling();
        }
    });
    list_preserved_agents(&rows, &search, &status, socket.clone());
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
    let weak = rows.downgrade();
    let weak_search = search.downgrade();
    glib::timeout_add_local(Duration::from_millis(20), move || {
        let Some((rows, search)) = weak.upgrade().zip(weak_search.upgrade()) else {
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
        let saved_panes: HashSet<_> = targets.iter().map(|target| target.pane.clone()).collect();
        let any_local = !targets.is_empty();
        let any_live = targets
            .iter()
            .any(|target| names.contains_key(target.session.as_str()));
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
            let button = agent_button(&target, &title, &activity);
            let (t, v, s, b) = (tabs.clone(), views.clone(), socket.clone(), broker.clone());
            let status = status.clone();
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
            add_agent_row(&rows, &search, &button);
        }
        let mut any_observed = false;
        for job in jobs {
            if job["pane"]
                .as_str()
                .is_some_and(|pane| saved_panes.contains(pane))
            {
                continue;
            }
            if let Some(button) = observed_agent_button(
                job,
                tabs.clone(),
                views.clone(),
                socket.clone(),
                broker.clone(),
                status.clone(),
            ) {
                add_agent_row(&rows, &search, &button);
                any_observed = true;
            }
        }
        if status.text() == "Loading…" {
            status.set_text(if !live_list_available {
                "Live terminal list unavailable"
            } else if any_observed || any_live {
                "Choose an agent terminal"
            } else if !any_local {
                "None yet — start one from a host below"
            } else {
                "No saved terminal is currently available"
            });
        }
        glib::ControlFlow::Break
    });
    body
}

fn list_preserved_agents(
    rows: &gtk::Box,
    search: &gtk::SearchEntry,
    status: &gtk::Label,
    socket: PathBuf,
) {
    let (tx, rx) = std::sync::mpsc::sync_channel(1);
    std::thread::spawn(move || {
        let _ = tx.send(crate::launches::preserved_agents(&socket));
    });
    let (rows, search, status) = (rows.downgrade(), search.downgrade(), status.downgrade());
    glib::timeout_add_local(Duration::from_millis(50), move || {
        let (Some(rows), Some(search), Some(status)) =
            (rows.upgrade(), search.upgrade(), status.upgrade())
        else {
            return glib::ControlFlow::Break;
        };
        let (agents, incomplete) = match rx.try_recv() {
            Err(std::sync::mpsc::TryRecvError::Empty) => return glib::ControlFlow::Continue,
            Ok(Ok(snapshot)) => snapshot,
            _ => (Vec::new(), true),
        };
        for agent in agents {
            let target = agent.target();
            let button = if let Some(target) = &target {
                let session = agent.job["session_name"]
                    .as_str()
                    .unwrap_or("Saved terminal");
                let title = match agent.job["window_name"].as_str() {
                    Some(window) => format!("{session} / {window} · Engine {}", agent.version),
                    None => format!("{session} · Engine {}", agent.version),
                };
                let activity = agent_terminal_activity(target, Some(&agent.job), true);
                agent_button(target, &title, &activity)
            } else if let Some(button) = agent
                .entry
                .is_none()
                .then(|| observed_agent_row(&agent.job, Some(&agent.version)))
                .flatten()
            {
                button
            } else {
                continue;
            };
            let weak_status = status.downgrade();
            button.connect_clicked(move |button| {
                let Some(status) = weak_status.upgrade() else {
                    return;
                };
                if agent.target() != target {
                    status.set_text("Saved agent changed. Reopen this menu to refresh it.");
                    return;
                }
                let weak_status = status.downgrade();
                crate::updates::open_preserved_agent(button, &agent, move |result| {
                    if let Some(status) = weak_status.upgrade() {
                        match result {
                            Ok(()) => {
                                status.set_text("Opening the terminal in its engine’s window…")
                            }
                            Err(error) => {
                                status.set_text(&format!("Unable to open the terminal: {error}"))
                            }
                        }
                    }
                });
            });
            add_agent_row(&rows, &search, &button);
            status.set_text("Choose an agent terminal");
        }
        if incomplete {
            let note =
                gtk::Label::new(Some("Some terminals on other engines could not be checked"));
            note.set_xalign(0.0);
            note.set_wrap(true);
            note.add_css_class("dim-label");
            if let Some(parent) = rows.parent().and_downcast::<gtk::Box>() {
                parent.append(&note);
            }
        }
        glib::ControlFlow::Break
    });
}

#[cfg(test)]
mod agent_menu_tests {
    use super::*;

    #[test]
    fn observed_agent_requires_current_foreground_job_identity() {
        let job = json!({
            "phase":"running", "session":"s", "window":"w", "pane":"p", "pid":3,
            "started_ms":123, "command":"bash", "agent_state":"unknown",
            "foreground":{"command":"codex", "pid":4, "cwd":"/project"}
        });
        let original = ObservedAgent::from_job(&job).unwrap();
        assert_eq!(original.process, "codex");
        let mut current = job.clone();
        current["foreground"]["cwd"] = json!("/project/subdir");
        assert_eq!(ObservedAgent::from_job(&current), Some(original));
        let fingerprint = ObservedAgent::from_job(&current).unwrap().fingerprint();
        current["foreground"]["pid"] = json!(5);
        assert_ne!(
            ObservedAgent::from_job(&current).unwrap().fingerprint(),
            fingerprint
        );
        assert_ne!(
            ObservedAgent::from_job(&current),
            ObservedAgent::from_job(&job)
        );
        current["foreground"] = json!({"command":"claude", "pid":6});
        assert_eq!(ObservedAgent::from_job(&current).unwrap().process, "claude");
        current["foreground"]["command"] = json!("kimi");
        assert_eq!(ObservedAgent::from_job(&current).unwrap().process, "kimi");
        current["foreground"]["command"] = json!("ssh");
        assert!(ObservedAgent::from_job(&current).is_none());
        current["foreground"]["command"] = json!("codex");
        current["phase"] = json!("exited");
        assert!(ObservedAgent::from_job(&current).is_none());
    }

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
