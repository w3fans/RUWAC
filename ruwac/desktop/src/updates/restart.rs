use super::{in_background, installed_command, refresh_engines};
use adw::prelude::*;
use gtk::glib;
use serde_json::Value;
use std::{
    cell::RefCell,
    io::{BufRead, BufReader, Read, Write},
    path::{Path, PathBuf},
    process::{Child, ChildStdin, ChildStdout, Stdio},
    rc::Rc,
};

struct RestartCommand {
    child: Option<Child>,
    input: Option<ChildStdin>,
    output: BufReader<ChildStdout>,
}

impl RestartCommand {
    fn start(socket: &Path) -> Result<(Self, Value), String> {
        let args = [
            "--socket".into(),
            socket.as_os_str().into(),
            "engine".into(),
            "restart".into(),
            "--desktop-pipe".into(),
        ];
        let mut child = installed_command(&args, false)?
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .map_err(|error| error.to_string())?;
        let mut command = Self {
            input: child.stdin.take(),
            output: BufReader::new(child.stdout.take().expect("piped CLI stdout")),
            child: Some(child),
        };
        let preview = command.message()?;
        Ok((command, preview))
    }

    fn message(&mut self) -> Result<Value, String> {
        let mut line = Vec::new();
        (&mut self.output)
            .take((ruwac_protocol::MAX_FRAME + 1) as u64)
            .read_until(b'\n', &mut line)
            .map_err(|error| error.to_string())?;
        if line.is_empty() {
            self.wait()?;
            return Err("The restart helper exited before reporting its result".into());
        }
        if !line.ends_with(b"\n") || line.len() > ruwac_protocol::MAX_FRAME {
            return Err("The restart helper response exceeded its limit".into());
        }
        serde_json::from_slice(&line).map_err(|error| error.to_string())
    }

    fn wait(&mut self) -> Result<(), String> {
        drop(self.input.take());
        let Some(child) = self.child.take() else {
            return Ok(());
        };
        let output = child
            .wait_with_output()
            .map_err(|error| error.to_string())?;
        if output.status.success() {
            Ok(())
        } else {
            let detail = String::from_utf8_lossy(&output.stderr);
            Err(if detail.trim().is_empty() {
                "Engine restart helper failed".into()
            } else {
                detail.trim().into()
            })
        }
    }

    fn confirm(mut self, phrase: &str) -> Result<String, String> {
        let mut input = self
            .input
            .take()
            .ok_or("The restart helper no longer accepts input")?;
        writeln!(input, "{phrase}").map_err(|error| error.to_string())?;
        drop(input);
        let answer = self.message()?;
        self.wait()?;
        answer["result"]
            .as_str()
            .map(str::to_owned)
            .ok_or_else(|| "Engine restart was not confirmed".into())
    }
}

impl Drop for RestartCommand {
    fn drop(&mut self) {
        // Closing the input without a confirmation cancels the prepared request.
        drop(self.input.take());
        if let Some(mut child) = self.child.take() {
            std::thread::spawn(move || {
                let _ = child.wait();
            });
        }
    }
}

fn show_prompt(
    parent: &gtk::Window,
    preview: Value,
    command: RestartCommand,
    finished: impl Fn(Option<Result<String, String>>) + Clone + 'static,
) -> Result<(), String> {
    let description = preview["preview"]
        .as_str()
        .ok_or("The restart impact is unavailable")?;
    let phrase = preview["phrase"]
        .as_str()
        .filter(|phrase| {
            phrase
                .strip_prefix("restart ")
                .is_some_and(|pid| pid.parse::<u32>().is_ok())
        })
        .ok_or("The restart confirmation is invalid")?
        .to_owned();
    let expires = preview["expires_in_seconds"]
        .as_u64()
        .filter(|seconds| (1..=60).contains(seconds))
        .ok_or("The restart confirmation expiry is invalid")? as u32;
    let dialog = gtk::Dialog::builder()
        .title("Restart engine?")
        .modal(true)
        .transient_for(parent)
        .destroy_with_parent(true)
        .default_width(620)
        .build();
    dialog.set_widget_name("engine-restart-dialog");
    let detail = gtk::Label::new(Some(description));
    detail.set_widget_name("engine-restart-impact");
    detail.set_wrap(true);
    detail.set_xalign(0.0);
    detail.set_selectable(true);
    let scroll = gtk::ScrolledWindow::builder()
        .min_content_height(120)
        .max_content_height(360)
        .propagate_natural_height(true)
        .child(&detail)
        .build();
    let entry = gtk::Entry::new();
    entry.set_widget_name("engine-restart-phrase");
    entry.set_placeholder_text(Some(&format!("Type {phrase} to confirm")));
    let content = dialog.content_area();
    content.set_spacing(12);
    content.set_margin_top(12);
    content.set_margin_bottom(12);
    content.set_margin_start(12);
    content.set_margin_end(12);
    content.append(&scroll);
    content.append(&entry);
    dialog.add_button("Cancel", gtk::ResponseType::Cancel);
    let accept = dialog.add_button("Restart engine", gtk::ResponseType::Accept);
    accept.set_widget_name("engine-restart-confirm");
    accept.add_css_class("destructive-action");
    accept.set_sensitive(false);
    dialog.set_default_response(gtk::ResponseType::Cancel);
    let expected = phrase.clone();
    entry.connect_changed(move |entry| accept.set_sensitive(entry.text().as_str() == expected));
    let expected = phrase.clone();
    let weak = dialog.downgrade();
    entry.connect_activate(move |entry| {
        if entry.text().as_str() == expected
            && let Some(dialog) = weak.upgrade()
        {
            dialog.response(gtk::ResponseType::Accept);
        }
    });
    let pending = Rc::new(RefCell::new(Some(command)));
    let response_entry = entry.clone();
    dialog.connect_response(move |dialog, response| {
        if let Some(command) = pending.borrow_mut().take() {
            if response == gtk::ResponseType::Accept && response_entry.text().as_str() == phrase {
                let phrase = phrase.clone();
                let finished = finished.clone();
                in_background(
                    move || command.confirm(&phrase),
                    move |result| finished(Some(result)),
                );
            } else {
                drop(command);
                finished(None);
            }
        }
        dialog.close();
    });
    let weak = dialog.downgrade();
    glib::timeout_add_seconds_local_once(expires, move || {
        if let Some(dialog) = weak.upgrade() {
            dialog.response(gtk::ResponseType::Cancel);
        }
    });
    dialog.present();
    entry.grab_focus();
    Ok(())
}

pub(super) fn button(
    list: &gtk::Box,
    status: &gtk::Label,
    own: &Path,
    target: PathBuf,
) -> gtk::Button {
    let button = gtk::Button::with_label("Restart…");
    button.set_widget_name(&format!(
        "engine-restart-{}",
        target.file_name().unwrap_or_default().to_string_lossy()
    ));
    button.set_sensitive(own != target);
    button.set_tooltip_text(Some(if own == target {
        "Open a window on another engine to restart this one"
    } else {
        "Review the terminals and clients affected by a restart"
    }));
    let own = own.to_owned();
    let list = list.downgrade();
    let status = status.downgrade();
    button.connect_clicked(move |button| {
        let Some(parent) = button
            .root()
            .and_then(|root| root.downcast::<gtk::Window>().ok())
        else {
            return;
        };
        button.set_sensitive(false);
        let status = status.clone();
        let list = list.clone();
        let own = own.clone();
        let target = target.clone();
        let button = button.downgrade();
        let parent = parent.downgrade();
        let finished = move |result: Option<Result<String, String>>| {
            if let Some(button) = button.upgrade() {
                button.set_sensitive(true);
            }
            if let Some(status) = status.upgrade() {
                match result {
                    Some(Ok(detail)) => {
                        status.set_text(&detail);
                        if let Some(list) = list.upgrade() {
                            refresh_engines(&list, &status, &own);
                        }
                    }
                    Some(Err(error)) => status.set_text(&error),
                    None => status.set_text("Engine restart cancelled."),
                }
            }
        };
        in_background(
            move || RestartCommand::start(&target),
            move |result| {
                let outcome = match (result, parent.upgrade()) {
                    (Ok((command, preview)), Some(parent)) => {
                        show_prompt(&parent, preview, command, finished.clone())
                    }
                    (Err(error), Some(_)) => Err(error),
                    _ => return,
                };
                if let Err(error) = outcome {
                    finished(Some(Err(error)));
                }
            },
        );
    });
    button
}
