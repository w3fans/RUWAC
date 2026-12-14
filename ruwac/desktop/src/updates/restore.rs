//! Workspace recovery stays separate from the confirmed, destructive engine restart.
mod plan;
use super::{in_background, installed_command, open_engine_window};
use crate::{sidebar_shell::Shell, tiles, workspace, workspace_control::Control};
use adw::prelude::*;
use gtk::glib;
use plan::{Plan, Session};
use std::{path::Path, rc::Rc, sync::Arc};

pub(crate) fn install(
    window: &adw::ApplicationWindow,
    choices: &gtk::Box,
    control: &Rc<Control>,
    offer: bool,
) {
    let restore = gtk::CheckButton::with_label("Restore previous workspace on startup");
    restore.set_active(Shell::prefs().restore_workspace);
    restore.set_tooltip_text(Some("Reopen saved tabs and offer sessions from an older engine after updates. Closing the window keeps programs running."));
    restore.connect_toggled(|b| {
        if !b.is_sensitive() {
            return;
        }
        let enabled = b.is_active();
        if let Err(e) = Shell::update(|settings| settings.restore_workspace = enabled) {
            b.set_tooltip_text(Some(&e));
            b.set_sensitive(false);
            b.set_active(!enabled);
        }
    });
    choices.append(&restore);
    let button = gtk::Button::with_label("Restore from older engine…");
    choices.append(&button);
    let weak = Rc::downgrade(control);
    button.connect_clicked(move |b| {
        let Some(parent) = b.root().and_downcast::<gtk::Window>() else {
            return;
        };
        if let Some(control) = weak.upgrade() {
            show(&parent, &control, false);
        }
    });
    if offer && default_directory(&control.socket) {
        let weak = Rc::downgrade(control);
        let win = window.downgrade();
        glib::idle_add_local_once(move || {
            if let Some((parent, control)) = win.upgrade().zip(weak.upgrade()) {
                show(parent.upcast_ref(), &control, true);
            }
        });
    }
}
fn default_directory(socket: &Path) -> bool {
    std::env::var_os("XDG_RUNTIME_DIR")
        .is_some_and(|p| socket.parent() == Some(Path::new(&p).join("ruwac").as_path()))
}

fn dialog(parent: &gtk::Window, title: &str) -> (gtk::Window, gtk::Box) {
    let area = gtk::Box::new(gtk::Orientation::Vertical, 12);
    let dialog = gtk::Window::builder()
        .child(&area)
        .title(title)
        .modal(true)
        .destroy_with_parent(true)
        .transient_for(parent)
        .default_width(510)
        .build();

    area.set_margin_top(18);
    area.set_margin_bottom(18);
    area.set_margin_start(18);
    area.set_margin_end(18);
    (dialog, area)
}

fn close_button(window: &gtk::Window, text: &str) -> gtk::Button {
    let button = gtk::Button::with_label(text);
    window.set_default_widget(Some(&button));
    let weak = window.downgrade();
    button.connect_clicked(move |_| {
        if let Some(window) = weak.upgrade() {
            window.close();
        }
    });
    button
}
fn label(text: &str) -> gtk::Label {
    let label = gtk::Label::new(Some(text));
    label.set_wrap(true);
    label.set_xalign(0.);
    label
}
fn show(parent: &gtk::Window, control: &Rc<Control>, automatic: bool) {
    let socket = control.socket.clone();
    let weak = parent.downgrade();
    let control = control.clone();
    in_background(
        move || plan::discover(socket),
        move |plans| {
            let Some(parent) = weak.upgrade().filter(|w| w.is_visible()) else {
                return;
            };
            if automatic && !plans.as_ref().is_ok_and(|p| !p.is_empty()) {
                return;
            }
            let (dialog, body) = dialog(&parent, "Restore terminal sessions");
            let status = label(
                "Reopen keeps your programs running on the older engine. Move replaces them with fresh local shells on this engine.",
            );
            body.append(&status);
            match plans {
                Ok(plans) if plans.is_empty() => status.set_text(
                    "No detached live workspaces found. Close the older desktop and detach its clients, then try again from the updated window.",
                ),
                Err(e) => status.set_text(&e),
                Ok(plans) => {
                    for plan in plans {
                        body.append(&actions(&dialog, &status, control.clone(), plan));
                    }
                }
            }
            body.append(&close_button(&dialog, "Close"));
            dialog.present();
        },
    );
}

fn actions(
    dialog: &gtk::Window,
    status: &gtk::Label,
    control: Rc<Control>,
    plan: Plan,
) -> gtk::Box {
    let row = gtk::Box::new(gtk::Orientation::Horizontal, 8);
    let summary = label(&format!(
        "v{} · {} sessions",
        plan.version,
        plan.sessions.len()
    ));
    summary.set_hexpand(true);
    row.append(&summary);
    let live = gtk::Button::with_label("Reopen live");
    row.append(&live);
    let source = plan.source.clone();
    let message = status.clone();
    let owner = dialog.downgrade();
    live.connect_clicked(move |b| {
        let args = [
            "--socket".into(),
            source.clone().into(),
            "--new-instance".into(),
        ];
        let owner = owner.clone();
        let message = message.clone();
        open_engine_window(
            b,
            installed_command(&args, true),
            move |result| match result {
                Ok(()) => {
                    if let Some(d) = owner.upgrade() {
                        d.close()
                    }
                }
                Err(e) => message.set_text(&e),
            },
        );
    });
    let start = gtk::Button::with_label("Move to fresh shells…");
    row.append(&start);
    let plan = Arc::new(plan);
    let owner = dialog.downgrade();
    start.connect_clicked(move |_| {
        if let Some(d) = owner.upgrade() {
            confirm(&d, control.clone(), plan.clone())
        }
    });
    row
}

fn confirm(owner: &gtk::Window, control: Rc<Control>, plan: Arc<Plan>) {
    let (dialog, area) = dialog(owner, "Move sessions and end old programs?");
    let notice = format!(
        "Create {} fresh local shells on v{}, one per session. This will close {} old panes on v{}, including running jobs and SSH connections. Unsaved work and terminal history will be lost. Commands will not be replayed.",
        plan.sessions.len(),
        env!("CARGO_PKG_VERSION"),
        plan.pane_count(),
        plan.version
    );
    area.append(&label(&notice));
    let names = plan
        .sessions
        .iter()
        .map(|s| format!("{}  ·  {}", s.name, s.id))
        .collect::<Vec<_>>()
        .join("\n");
    let list = gtk::ScrolledWindow::builder()
        .min_content_height(110)
        .max_content_height(230)
        .propagate_natural_height(true)
        .child(&label(&names))
        .build();
    area.append(&list);
    let consent =
        gtk::ToggleButton::with_label("I have saved my work and want to end the old programs");
    area.append(&consent);
    let status = label("");
    area.append(&status);
    let cancel = close_button(&dialog, "Cancel");
    let accept = gtk::Button::with_label("End old programs and move");
    let buttons = gtk::Box::new(gtk::Orientation::Horizontal, 8);
    buttons.set_halign(gtk::Align::End);
    buttons.append(&cancel);
    buttons.append(&accept);
    area.append(&buttons);
    accept.add_css_class("destructive-action");
    accept.set_sensitive(false);
    let button = accept.clone();
    consent.connect_toggled(move |b| button.set_sensitive(b.is_active()));
    let owner = owner.downgrade();
    let weak = dialog.downgrade();
    accept.connect_clicked(move |b| {
        let Some(d) = weak.upgrade() else { return };
        if !consent.is_active() || !b.is_sensitive() {
            return;
        }
        b.set_sensitive(false);
        consent.set_sensitive(false);
        cancel.set_sensitive(false);
        d.set_deletable(false);
        status.set_text("Starting fresh shells…");
        let (window, parent, status, close) =
            (weak.clone(), owner.clone(), status.clone(), cancel.clone());
        let done = move |text: String| {
            status.set_text(&text);
            if let Some(d) = window.upgrade() {
                d.set_deletable(true);
                close.set_sensitive(true);
                close.set_label("Done");
                d.connect_hide(move |_| {
                    if let Some(parent) = parent.upgrade() {
                        parent.close()
                    }
                });
            }
        };
        start_move(control.clone(), plan.clone(), weak.clone(), done);
    });
    dialog.present();
}

fn start_move(
    control: Rc<Control>,
    plan: Arc<Plan>,
    window: glib::WeakRef<gtk::Window>,
    done: impl FnOnce(String) + 'static,
) {
    // Reject oversized destinations before starting any replacement processes.
    let preview_ids: Vec<_> = plan
        .sessions
        .iter()
        .map(|_| ruwac_protocol::id("session"))
        .collect();
    if let Err(e) = preview(&control, &plan, &preview_ids) {
        return done(format!("Old programs kept. {e}"));
    }
    let request = plan.clone();
    in_background(
        move || request.prepare(),
        move |result| {
            let new = match result {
                Ok(v) => v,
                Err(e) => {
                    return done(format!(
                        "Old programs kept. {e} Check Sessions for any new shells."
                    ));
                }
            };
            if window.upgrade().is_none_or(|d| !d.is_visible()) {
                return;
            }
            if let Err(e) = display(&control, &plan, &new) {
                return done(format!(
                    "Old programs kept. {e} New shells are available in Sessions."
                ));
            }
            in_background(
                move || plan.finish(&new),
                move |result| {
                    done(match result {
                        Ok(()) => "Sessions moved. The new tabs are ready.".into(),
                        Err(e) => format!(
                            "New shells opened. Cleanup stopped. {e} Check the remaining sessions on the older engine."
                        ),
                    })
                },
            );
        },
    );
}

fn preview(control: &Control, plan: &Plan, ids: &[String]) -> Result<Vec<workspace::Tab>, String> {
    let tabs = plan.tabs(ids);
    let mut preview = (control.record)()?;
    preview.tabs.extend_from_slice(&tabs);
    preview.sessions.extend_from_slice(ids);
    workspace::validate(&preview).map_err(|e| e.to_string())?;
    Ok(tabs)
}

fn display(control: &Control, plan: &Plan, new: &[Session]) -> Result<(), String> {
    let ids: Vec<_> = new.iter().map(|s| s.id.clone()).collect();
    let tabs = preview(control, plan, &ids)?;
    control
        .known_sessions
        .borrow_mut()
        .extend(new.iter().map(|s| s.id.clone()));
    let offset = control.tabs.n_pages();
    tiles::restore(&control.tabs, &tabs, &control.memory, |layout| {
        (control.create)(layout)
    });
    if control.tabs.n_pages() != offset + tabs.len() as i32 || tabs.is_empty() {
        return Err("Some tabs could not be opened.".into());
    }
    control
        .tabs
        .set_selected_page(&control.tabs.nth_page(offset));
    let current = (control.record)()?;
    if !new.iter().all(|s| current.sessions.contains(&s.id)) {
        return Err("New sessions are missing from the workspace.".into());
    }
    workspace::save(&current).map_err(|e| e.to_string())
}
