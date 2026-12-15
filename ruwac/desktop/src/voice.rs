use crate::view::View;
use gtk::prelude::*;
use std::{
    cell::RefCell,
    io::{self, Read},
    process::{Command, Stdio},
    rc::Rc,
    sync::mpsc,
    time::Duration,
};

pub(crate) mod dictation;

fn audio_helper(script: &'static str) -> Command {
    let mut helper = Command::new("python3");
    helper.arg("-I").arg("-c").arg(script);
    helper
}

enum Event {
    StartFailed,
    Ready,
    Ended(Option<i32>),
}

struct Sharing {
    consent: Option<io::PipeWriter>,
    events: mpsc::Receiver<Event>,
    _focus_watch: FocusWatch,
}

struct FocusWatch(
    Vec<(
        gtk::glib::WeakRef<gtk::glib::Object>,
        gtk::glib::SignalHandlerId,
    )>,
);

impl FocusWatch {
    fn new(
        root: &gtk::Box,
        window: &gtk::Window,
        tabs: &adw::TabView,
        stop: impl Fn() + Clone + 'static,
    ) -> Self {
        let revoke = stop.clone();
        let active = window.connect_is_active_notify(move |window| {
            if !window.is_active() {
                revoke();
            }
        });
        let revoke = stop.clone();
        let view = root.downgrade();
        let focus = window.connect_focus_widget_notify(move |window| {
            if !view.upgrade().is_some_and(|root| owns_focus(window, &root)) {
                revoke();
            }
        });
        let view = root.downgrade();
        let selected = tabs.connect_selected_page_notify(move |tabs| {
            if !view.upgrade().is_some_and(|root| selected_tab(tabs, &root)) {
                stop();
            }
        });
        let window = window.upcast_ref::<gtk::glib::Object>().downgrade();
        let tabs = tabs.upcast_ref::<gtk::glib::Object>().downgrade();
        Self(vec![
            (window.clone(), active),
            (window, focus),
            (tabs, selected),
        ])
    }
}

impl Drop for FocusWatch {
    fn drop(&mut self) {
        for (object, handler) in self.0.drain(..) {
            if let Some(object) = object.upgrade() {
                object.disconnect(handler);
            }
        }
    }
}

impl Sharing {
    fn start(voice_id: &str, token: &str, pid: u32, focus_watch: FocusWatch) -> io::Result<Self> {
        Self::start_with_monitor(voice_id, token, pid, focus_watch, |run| {
            std::thread::Builder::new()
                .name("ruwac-audio".into())
                .spawn(run)
                .map(drop)
        })
    }

    fn start_with_monitor(
        voice_id: &str,
        token: &str,
        pid: u32,
        focus_watch: FocusWatch,
        spawn: impl FnOnce(Box<dyn FnOnce() + Send>) -> io::Result<()>,
    ) -> io::Result<Self> {
        // Create the consent pipe before dispatch. Dropping its writer revokes
        // sharing even if the worker has not started the helper yet.
        let (input, consent) = io::pipe()?;
        let mut helper = audio_helper(include_str!("../../../scripts/voice-audio.py"));
        helper
            .args([
                voice_id,
                std::env::current_exe()?.to_str().ok_or_else(|| {
                    io::Error::other("The RUWAC Desktop executable path is not UTF-8")
                })?,
                token,
                &pid.to_string(),
            ])
            .stdin(input)
            .stdout(Stdio::piped());
        let (sender, events) = mpsc::channel();
        spawn(Box::new(move || {
            // Only a running monitor may start the helper. It owns the child
            // until wait completes, including when the view goes away.
            let Ok(mut child) = helper.spawn() else {
                let _ = sender.send(Event::StartFailed);
                return;
            };
            drop(helper);
            let mut output = child.stdout.take().expect("piped audio helper output");
            let mut ready = [0; 6];
            if output.read_exact(&mut ready).is_ok() && &ready == b"READY\n" {
                let _ = sender.send(Event::Ready);
            }
            drop(output);
            let result = child.wait().ok().and_then(|status| status.code());
            let _ = sender.send(Event::Ended(result));
        }))?;
        Ok(Self {
            consent: Some(consent),
            events,
            _focus_watch: focus_watch,
        })
    }
}

fn revoke(share: &RefCell<Option<Sharing>>, button: &gtk::Button, status: &gtk::Label) {
    // Drop the consent pipe before touching GTK. Making a focused button
    // insensitive can synchronously emit another focus notification.
    let consent = share
        .borrow_mut()
        .as_mut()
        .and_then(|active| active.consent.take());
    if let Some(consent) = consent {
        drop(consent);
        button.set_sensitive(false);
        status.set_text("Stopping audio sharing…");
    }
}

fn owns_focus(window: &gtk::Window, root: &gtk::Box) -> bool {
    window.is_active()
        && gtk::prelude::GtkWindowExt::focus(window)
            .is_some_and(|focus| crate::tiles::contains(root, &focus))
}

fn selected_tab(tabs: &adw::TabView, root: &gtk::Box) -> bool {
    tabs.selected_page()
        .is_some_and(|page| crate::tiles::contains(&page.child(), root))
}

fn available(view: &View, pane: &str) -> Option<(gtk::Window, adw::TabView)> {
    if !view.root.is_mapped()
        || view.detached.get()
        || view.finished.get()
        || view.target.borrow().as_str() != pane
        || !view.image_paste_destination_alive(pane)
    {
        return None;
    }
    let tabs = view
        .root
        .ancestor(adw::TabView::static_type())
        .and_downcast::<adw::TabView>()?;
    let window = view.root.root().and_downcast::<gtk::Window>()?;
    (selected_tab(&tabs, &view.root) && owns_focus(&window, &view.root)).then_some((window, tabs))
}

pub fn install(view: &Rc<View>, pane: String, pid: u32, voice_id: String) {
    let controls = gtk::Box::new(gtk::Orientation::Horizontal, 8);
    let button = gtk::Button::with_label("Share microphone and speakers");
    button.set_widget_name("terminal-share-audio");
    let status = gtk::Label::new(Some("While shared, the microphone stays on between turns."));
    status.set_wrap(true);
    status.set_xalign(0.0);
    button.set_tooltip_text(Some(
        "The microphone stays on between turns. Leaving this pane stops sharing.",
    ));
    controls.append(&button);
    controls.append(&status);
    view.root.prepend(&controls);

    let share = Rc::new(RefCell::new(None::<Sharing>));
    let state = Rc::downgrade(&share);
    let stop_button = button.downgrade();
    let stop_status = status.downgrade();
    let stop = move || {
        if let (Some(state), Some(button), Some(status)) = (
            state.upgrade(),
            stop_button.upgrade(),
            stop_status.upgrade(),
        ) {
            revoke(&state, &button, &status);
        }
    };
    let unmap = stop.clone();
    view.root.connect_unmap(move |_| unmap());

    let view = Rc::downgrade(view);
    button.connect_clicked(move |button| {
        if share.borrow().is_some() {
            revoke(&share, button, &status);
            return;
        }
        let Some(terminal) = view.upgrade() else {
            return;
        };
        let Some((window, tabs)) = available(&terminal, &pane) else {
            status.set_text("Focus the original remote agent pane before sharing.");
            return;
        };
        let Some(token) = crate::launches::image_transport(&terminal.session, &pane, pid) else {
            status.set_text("The original SSH connection is unavailable.");
            return;
        };
        let watch = FocusWatch::new(&terminal.root, &window, &tabs, stop.clone());
        let Ok(started) = Sharing::start(&voice_id, &token, pid, watch) else {
            status.set_text("Could not start the desktop audio helper.");
            return;
        };
        *share.borrow_mut() = Some(started);
        button.set_label("Stop sharing audio");
        status.set_text("Connecting audio…");
        terminal.focus();
        let (view, pane) = (view.clone(), pane.clone());
        let (share, button, status) = (
            Rc::downgrade(&share),
            button.downgrade(),
            status.downgrade(),
        );
        gtk::glib::timeout_add_local(Duration::from_millis(50), move || {
            let (Some(share), Some(button), Some(status)) =
                (share.upgrade(), button.upgrade(), status.upgrade())
            else {
                return gtk::glib::ControlFlow::Break;
            };
            if !view.upgrade().is_some_and(|view| available(&view, &pane).is_some()) {
                revoke(&share, &button, &status);
            }
            let event = share.borrow().as_ref().map(|active| active.events.try_recv());
            let Some(event) = event else {
                return gtk::glib::ControlFlow::Break;
            };
            match event {
                Ok(Event::Ready) => {
                    let permitted = share.borrow().as_ref().is_some_and(|active| active.consent.is_some());
                    if permitted {
                        status.set_text("Microphone and speakers shared");
                    }
                }
                ended @ (Ok(Event::StartFailed | Event::Ended(_)) | Err(mpsc::TryRecvError::Disconnected)) => {
                    let permitted = share.borrow_mut().take().is_some_and(|active| active.consent.is_some());
                    let message = if !permitted {
                        "Audio sharing stopped"
                    } else {
                        // Only the helper's defined exit codes cross into the UI.
                        match ended {
                            Ok(Event::StartFailed) => "Could not start the desktop audio helper.",
                            Ok(Event::Ended(Some(2))) => {
                                "Install the local PipeWire, WirePlumber and PulseAudio tools to share audio."
                            }
                            Ok(Event::Ended(Some(3))) => {
                                "Select a local microphone and speakers in your sound settings."
                            }
                            Ok(Event::Ended(Some(4))) => "The selected audio device disconnected.",
                            Ok(Event::Ended(Some(5))) => {
                                "Audio could not use the original SSH connection or remote audio endpoint."
                            }
                            _ => "The desktop audio helper stopped unexpectedly.",
                        }
                    };
                    status.set_text(message);
                    button.set_label("Share microphone and speakers");
                    button.set_sensitive(true);
                    return gtk::glib::ControlFlow::Break;
                }
                Err(mpsc::TryRecvError::Empty) => (),
            }
            gtk::glib::ControlFlow::Continue
        });
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unavailable_monitor_refuses_audio_before_starting_the_helper() {
        let result = Sharing::start_with_monitor(
            "generated-voice",
            "generated-token",
            1,
            FocusWatch(Vec::new()),
            |_| Err(io::ErrorKind::WouldBlock.into()),
        );
        assert!(matches!(result, Err(error) if error.kind() == io::ErrorKind::WouldBlock));
    }

    #[test]
    fn consent_revoked_before_dispatch_stops_the_helper_before_device_setup() {
        let mut queued = None;
        let mut sharing = Sharing::start_with_monitor(
            // This deliberately invalid identity would fail validation if the
            // helper did not see EOF before starting any audio setup.
            "generated-voice",
            "generated-token",
            1,
            FocusWatch(Vec::new()),
            |worker| {
                queued = Some(worker);
                Ok(())
            },
        )
        .unwrap();
        drop(sharing.consent.take());
        let worker = std::thread::spawn(queued.unwrap());
        assert!(matches!(
            sharing.events.recv_timeout(Duration::from_secs(5)),
            Ok(Event::Ended(Some(0)))
        ));
        worker.join().unwrap();
    }
}
