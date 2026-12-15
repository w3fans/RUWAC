//! Local, explicitly initiated dictation. Only a reviewed draft enters the PTY.
use super::*;
use gtk::glib;
use std::{
    io::{BufRead, BufReader, Write},
    path::PathBuf,
    sync::Arc,
};

enum Update {
    Recording,
    Decoding,
    Done(Result<String, &'static str>),
}

struct Job {
    control: io::PipeWriter,
    events: mpsc::Receiver<Update>,
    microphone: bool,
}

fn message(code: Option<i32>) -> &'static str {
    match code {
        Some(2) => "Install pactl and parec to record from this desktop.",
        Some(3) => {
            "No microphone available. Check Sound input settings or enable microphone redirection on your RDP client and reconnect. You can also open a WAV file."
        }
        Some(4) => "Microphone disconnected. Check the input and try again.",
        Some(6) => {
            "Install whisper-cli and ggml-base.bin in ~/.local/share/RUWAC/dictation/ to enable local speech recognition."
        }
        Some(7) => "No speech detected. Check the input volume and try again.",
        Some(8) => "Transcription failed. Check the local Whisper model and try a shorter clip.",
        Some(9) => {
            "Choose a local 16-bit PCM WAV file up to 60 seconds long (8–48 kHz, mono or stereo)."
        }
        _ => "Could not run the local dictation helper.",
    }
}

fn draft(text: &str) -> Option<String> {
    let line = text.split_whitespace().collect::<Vec<_>>().join(" ");
    (!line.is_empty() && line.chars().count() <= 4096 && !line.chars().any(char::is_control))
        .then_some(line)
}

impl Job {
    fn start(file: Option<PathBuf>) -> io::Result<Self> {
        let (input, mut control) = io::pipe()?;
        let microphone = file.is_none();
        if let Some(path) = file {
            let bytes = path.as_os_str().as_encoded_bytes();
            if bytes.len() > 4095 || bytes.contains(&b'\n') {
                return Err(io::Error::other("Invalid local path"));
            }
            control.write_all(bytes)?;
            control.write_all(b"\n")?;
        }
        let mut helper = audio_helper(include_str!("../../../gui/dictation.py"));
        helper
            .arg(if microphone {
                "--dictate"
            } else {
                "--dictate-wav"
            })
            .stdin(input)
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        let (sender, events) = mpsc::channel();
        std::thread::Builder::new().spawn(move || {
            let Ok(mut child) = helper.spawn() else {
                return;
            };
            drop(helper);
            let output = child.stdout.take().expect("piped dictation output");
            let mut text = None;
            let mut decoding = false;
            for line in BufReader::new(output.take(17000))
                .lines()
                .map_while(Result::ok)
            {
                if decoding {
                    text = draft(&line);
                    break;
                }
                match line.as_str() {
                    "RECORDING" => {
                        let _ = sender.send(Update::Recording);
                    }
                    "TRANSCRIBING" => {
                        decoding = true;
                        let _ = sender.send(Update::Decoding);
                    }
                    _ => break,
                }
            }
            let code = child.wait().ok().and_then(|s| s.code());
            let result = text
                .filter(|_| code == Some(0))
                .ok_or_else(|| message(code));
            let _ = sender.send(Update::Done(result));
        })?;
        Ok(Self {
            control,
            events,
            microphone,
        })
    }
}

struct Dialog {
    job: RefCell<Option<Job>>,
    record: gtk::Button,
    file: gtk::Button,
    paste: gtk::Button,
    status: gtk::Label,
    entry: gtk::Entry,
}

impl Dialog {
    fn start(&self, path: Option<PathBuf>) {
        if self.job.borrow().is_some() {
            return;
        }
        let result = Job::start(path);
        let Ok(job) = result else {
            self.status.set_text(message(None));
            return;
        };
        self.status.set_text(if job.microphone {
            "Opening microphone…"
        } else {
            "Reading WAV file…"
        });
        self.record.set_sensitive(false);
        self.file.set_sensitive(false);
        self.paste.set_sensitive(false);
        self.entry.set_sensitive(false);
        self.job.replace(Some(job));
    }

    fn finish(&self, result: Result<String, &str>) {
        self.job.take();
        self.record.set_label("Start recording");
        self.record.set_sensitive(true);
        self.file.set_sensitive(true);
        self.entry.set_sensitive(true);
        match result {
            Ok(text) => {
                self.entry.set_text(&text);
                self.entry.grab_focus();
                self.status
                    .set_text("Review and edit your draft before pasting.");
            }
            Err(error) => self.status.set_text(error),
        }
        self.paste
            .set_sensitive(draft(&self.entry.text()).is_some());
    }

    fn poll(&self) {
        let update = self.job.borrow().as_ref().map(|job| job.events.try_recv());
        match update {
            Some(Ok(Update::Recording)) => {
                self.status
                    .set_text("Recording… Stops automatically after 60 seconds.");
                self.record.set_label("Stop and transcribe");
                self.record.set_sensitive(true);
            }
            Some(Ok(Update::Decoding)) => {
                self.status.set_text("Transcribing locally…");
                self.record.set_sensitive(false);
            }
            Some(Ok(Update::Done(result))) => self.finish(result),
            Some(Err(mpsc::TryRecvError::Disconnected)) => self.finish(Err(message(None))),
            _ => {}
        }
    }
}

pub(crate) fn open(view: &Rc<View>) {
    let Some(parent) = view.root.root().and_downcast::<gtk::Window>() else {
        return;
    };
    let Some(tabs) = view
        .root
        .ancestor(adw::TabView::static_type())
        .and_downcast::<adw::TabView>()
    else {
        return;
    };
    let pane = view.target.borrow().clone();
    let worker = Arc::downgrade(&view.worker.borrow().state);
    let target = Rc::downgrade(view);
    let destination = Rc::new(move || {
        target.upgrade().filter(|v| {
            v.root.is_mapped()
                && !v.detached.get()
                && !v.finished.get()
                && *v.target.borrow() == pane
                && selected_tab(&tabs, &v.root)
                && worker.ptr_eq(&Arc::downgrade(&v.worker.borrow().state))
                && v.image_paste_destination_alive(&pane)
        })
    });
    if destination().is_none() {
        view.status
            .set_text("Select a connected terminal to dictate");
        return;
    }
    let window = gtk::Window::builder()
        .title("Dictate")
        .modal(true)
        .transient_for(&parent)
        .destroy_with_parent(true)
        .default_width(510)
        .build();
    let body = gtk::Box::new(gtk::Orientation::Vertical, 12);
    body.set_margin_start(18);
    body.set_margin_end(18);
    body.set_margin_top(18);
    body.set_margin_bottom(18);
    let actions = gtk::Box::new(gtk::Orientation::Horizontal, 8);
    let buttons = gtk::Box::new(gtk::Orientation::Horizontal, 8);
    buttons.set_halign(gtk::Align::End);
    let ui = Rc::new(Dialog {
        job: RefCell::new(None),
        record: gtk::Button::with_label("Start recording"),
        file: gtk::Button::with_label("Open WAV…"),
        paste: gtk::Button::with_label("Paste into terminal"),
        status: gtk::Label::new(Some(
            "Record or open up to 60 seconds of speech. Whisper processes audio on this desktop.",
        )),
        entry: gtk::Entry::builder()
            .placeholder_text("Editable draft")
            .max_length(4096)
            .build(),
    });
    ui.status.set_xalign(0.);
    ui.status.set_wrap(true);
    ui.status.set_max_width_chars(55);
    ui.paste.set_sensitive(false);
    ui.paste.add_css_class("suggested-action");
    let cancel = gtk::Button::with_label("Cancel");
    actions.append(&ui.record);
    actions.append(&ui.file);
    buttons.append(&cancel);
    buttons.append(&ui.paste);
    body.append(&ui.status);
    body.append(&actions);
    body.append(&ui.entry);
    body.append(&buttons);
    window.set_child(Some(&body));
    let state = Rc::downgrade(&ui);
    let parent = window.downgrade();
    let current = destination.clone();
    ui.record.connect_clicked(move |button| {
        if !parent.upgrade().is_some_and(|window| window.is_active()) || current().is_none() {
            return;
        }
        let Some(ui) = state.upgrade() else { return };
        if ui.job.borrow().is_none() {
            ui.start(None);
        } else if let Some(job) = ui.job.borrow_mut().as_mut() {
            button.set_sensitive(false);
            let _ = job.control.write_all(b"s");
        }
    });
    let parent = window.downgrade();
    let state = Rc::downgrade(&ui);
    ui.file.connect_clicked(move |_| {
        let Some(window) = parent.upgrade() else {
            return;
        };
        let state = state.clone();
        gtk::FileDialog::builder()
            .title("Open a 16-bit PCM WAV recording")
            .build()
            .open(
                Some(&window),
                None::<&gtk::gio::Cancellable>,
                move |chosen| {
                    if let (Ok(file), Some(ui)) = (chosen, state.upgrade()) {
                        if let Some(path) = file.path() {
                            ui.start(Some(path));
                        } else {
                            ui.status.set_text(message(Some(9)));
                        }
                    }
                },
            );
    });
    let state = Rc::downgrade(&ui);
    ui.entry.connect_changed(move |entry| {
        if let Some(ui) = state.upgrade() {
            ui.paste
                .set_sensitive(ui.job.borrow().is_none() && draft(&entry.text()).is_some());
        }
    });
    let parent = window.downgrade();
    let state = Rc::downgrade(&ui);
    let current = destination.clone();
    ui.paste.connect_clicked(move |_| {
        let (Some(window), Some(ui), Some(view)) = (parent.upgrade(), state.upgrade(), current())
        else {
            return;
        };
        if window.is_active()
            && ui.job.borrow().is_none()
            && let Some(text) = draft(&ui.entry.text())
        {
            window.close();
            view.focus();
            view.paste(text);
        }
    });
    let parent = window.downgrade();
    cancel.connect_clicked(move |_| {
        if let Some(window) = parent.upgrade() {
            window.close()
        }
    });
    let state = Rc::downgrade(&ui);
    window.connect_is_active_notify(move |window| {
        if !window.is_active()
            && let Some(ui) = state.upgrade()
            && ui.job.borrow().as_ref().is_some_and(|job| job.microphone)
        {
            ui.finish(Err("Recording cancelled because the window lost focus."));
        }
    });
    let state = Rc::downgrade(&ui);
    window.connect_unmap(move |_| {
        if let Some(ui) = state.upgrade() {
            ui.job.take();
        }
    });
    window.present();
    let weak = window.downgrade();
    glib::timeout_add_local(Duration::from_millis(40), move || {
        let Some(window) = weak.upgrade().filter(|w| w.is_mapped()) else {
            return glib::ControlFlow::Break;
        };
        if destination().is_none() {
            window.close();
            return glib::ControlFlow::Break;
        }
        ui.poll();
        glib::ControlFlow::Continue
    });
}

#[cfg(test)]
mod tests {
    use super::draft;
    #[test]
    fn only_a_single_bounded_reviewable_line_can_be_pasted() {
        assert_eq!(
            draft("  open\r\nthe\tproject\n").as_deref(),
            Some("open the project")
        );
        for bad in [" ", "\x1b[201~", "submit\0", "\x03", &"a".repeat(4097)] {
            assert_eq!(draft(bad), None);
        }
    }
}
