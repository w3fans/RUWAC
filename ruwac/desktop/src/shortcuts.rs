//! Window-level shortcuts run before terminal/RDP input controllers.
use gtk::{gdk, prelude::*};
use std::{
    cell::{Cell, RefCell},
    collections::HashSet,
};

/// Quick host menus remain available even while keys are mapped to a remote.
pub fn host_menu(key: gdk::Key, mods: gdk::ModifierType) -> Option<bool> {
    if (mods - gdk::ModifierType::LOCK_MASK) != gdk::ModifierType::ALT_MASK {
        return None;
    }
    match key.to_unicode()?.to_ascii_lowercase() {
        'm' => Some(false),
        _ => None,
    }
}

pub fn altgr(key: gdk::Key) -> bool {
    matches!(key, gdk::Key::ISO_Level3_Shift | gdk::Key::Alt_R)
}
/// Workspace tab for 1…9 and 0 (tab 10).
pub fn tab_index(key: gdk::Key) -> Option<i32> {
    match key.to_unicode()? {
        c @ '1'..='9' => Some(c as i32 - '1' as i32),
        '0' => Some(9),
        _ => None,
    }
}
pub fn select_tab(tabs: &adw::TabView, index: i32) {
    // Missing tabs are deliberately a no-op.
    if index < tabs.n_pages() {
        tabs.set_selected_page(&tabs.nth_page(index));
    }
}
/// The same Alt+digit pressed twice within this window selects the second
/// row of tabs: tabs 11-20 are labelled 11, 22 … 99, 00.
pub const DOUBLE_DIGIT_WINDOW: std::time::Duration = std::time::Duration::from_millis(800);
fn chord_tab_index(
    last: &Cell<Option<(i32, std::time::Instant)>>,
    index: i32,
    pages: i32,
    now: std::time::Instant,
) -> i32 {
    let repeated = last.get().is_some_and(|(digit, at)| {
        digit == index && now.saturating_duration_since(at) < DOUBLE_DIGIT_WINDOW
    });
    if repeated && index + 10 < pages {
        last.set(None);
        index + 10
    } else {
        last.set((index + 10 < pages).then_some((index, now)));
        index
    }
}
/// Label shown on tab `index`: 1-9, 0, then 11, 22 … 99, 00.
pub fn tab_number_label(index: usize) -> String {
    match index {
        0..=8 => (index + 1).to_string(),
        9 => "0".to_owned(),
        10..=18 => (index - 9).to_string().repeat(2),
        19 => "00".to_owned(),
        _ => String::new(),
    }
}
#[cfg(test)]
mod double_digit_tests {
    use super::*;
    #[test]
    fn labels_continue_with_doubled_digits() {
        let labels: Vec<_> = (0..21).map(tab_number_label).collect();
        assert_eq!(
            &labels[..10],
            ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"]
        );
        assert_eq!(
            &labels[10..20],
            ["11", "22", "33", "44", "55", "66", "77", "88", "99", "00"]
        );
        assert_eq!(labels[20], "");
    }
    #[test]
    fn doubled_tabs_require_the_same_digit_in_the_same_window() {
        let t = std::time::Instant::now();
        let first = Cell::new(None);
        let second = Cell::new(None);
        let at = |ms| t + std::time::Duration::from_millis(ms);
        assert_eq!(chord_tab_index(&first, 1, 20, at(0)), 1);
        assert_eq!(chord_tab_index(&second, 1, 20, at(150)), 1);
        assert_eq!(chord_tab_index(&first, 1, 20, at(300)), 11);
        assert_eq!(chord_tab_index(&first, 1, 12, at(400)), 1);
        assert_eq!(chord_tab_index(&first, 1, 11, at(500)), 1);
        assert_eq!(chord_tab_index(&first, 1, 12, at(600)), 1);
        assert_eq!(chord_tab_index(&first, 1, 12, at(1500)), 1);
    }

    #[test]
    fn key_repeat_cannot_count_as_a_second_tap() {
        let mode = LocalMode::default();
        let alt = gdk::ModifierType::ALT_MASK;
        assert_eq!(mode.number_press(gdk::Key::_1, 10, alt, 12), Some(Some(0)));
        mode.press(gdk::Key::_1, 10);
        mode.cancel_focus_chord();
        assert_eq!(mode.number_press(gdk::Key::_1, 10, alt, 12), Some(None));
        mode.release(10);
        assert_eq!(mode.number_press(gdk::Key::_1, 10, alt, 12), Some(Some(10)));
    }

    #[test]
    fn window_deactivation_clears_the_pending_digit_and_held_key() {
        let mode = LocalMode::default();
        let alt = gdk::ModifierType::ALT_MASK;
        assert_eq!(mode.number_press(gdk::Key::_1, 10, alt, 12), Some(Some(0)));
        mode.cancel();
        assert_eq!(mode.number_press(gdk::Key::_1, 10, alt, 12), Some(Some(0)));
    }
}
/// Alt+digit (no other modifiers) selects a RUWAC tab unless keys are mapped.
pub fn alt_tab_index(key: gdk::Key, mods: gdk::ModifierType) -> Option<i32> {
    let allowed = (gdk::ModifierType::ALT_MASK | gdk::ModifierType::LOCK_MASK).bits();
    if !mods.contains(gdk::ModifierType::ALT_MASK) || mods.bits() & !allowed != 0 {
        return None;
    }
    tab_index(key)
}

/// AltGr tap toggles Map keys: a clean press and release of AltGr with no
/// other key in between. AltGr held with a key stays layout input (@, \ …).
/// Off (default): Alt+1…9/0 switch RUWAC tabs and system shortcuts such as
/// Alt+Tab stay with this computer. On: they go to the terminal program or
/// remote desktop (a RUWAC session switches its windows with Alt+N).
#[derive(Default)]
pub struct LocalMode {
    active: Cell<bool>,
    last_tab_digit: Cell<Option<(i32, std::time::Instant)>>,
    tab_keys_held: RefCell<HashSet<u32>>,
    held: Cell<Option<u32>>,
    other_held: RefCell<HashSet<u32>>,
    chorded: Cell<bool>,
    buttons: Cell<u32>,
}
impl LocalMode {
    pub fn active(&self) -> bool {
        self.active.get()
    }
    /// Call before recording the press. A repeated key is consumed without
    /// switching tabs. Release the digit, then tap again to select 11–20.
    pub fn number_press(
        &self,
        key: gdk::Key,
        code: u32,
        mods: gdk::ModifierType,
        pages: i32,
    ) -> Option<Option<i32>> {
        if !self.active() {
            if let Some(index) = alt_tab_index(key, mods) {
                if !self.tab_keys_held.borrow_mut().insert(code) {
                    return Some(None);
                }
                return Some(Some(chord_tab_index(
                    &self.last_tab_digit,
                    index,
                    pages,
                    std::time::Instant::now(),
                )));
            }
        }
        if !matches!(key, gdk::Key::Alt_L | gdk::Key::Alt_R) {
            self.last_tab_digit.set(None);
        }
        None
    }
    pub fn press(&self, key: gdk::Key, code: u32) {
        if altgr(key) {
            match self.held.get() {
                None => {
                    self.held.set(Some(code));
                    self.chorded
                        .set(!self.other_held.borrow().is_empty() || self.buttons.get() != 0);
                }
                Some(held) if held != code => self.chorded.set(true),
                _ => {} // Auto-repeat must not erase an already observed chord.
            }
        } else {
            self.other_held.borrow_mut().insert(code);
            self.chord();
        }
    }
    pub fn chord(&self) {
        if self.held.get().is_some() {
            self.chorded.set(true);
        }
    }
    pub fn pointer(&self, button: u32, down: bool) {
        self.chord();
        if (1..=32).contains(&button) {
            let bit = 1u32 << (button - 1);
            self.buttons.set(if down {
                self.buttons.get() | bit
            } else {
                self.buttons.get() & !bit
            });
        }
    }
    pub fn cancel(&self) {
        self.last_tab_digit.set(None);
        self.tab_keys_held.borrow_mut().clear();
        self.cancel_focus_chord();
    }
    fn cancel_focus_chord(&self) {
        self.held.set(None);
        self.other_held.borrow_mut().clear();
        self.buttons.set(0);
        self.chorded.set(false);
    }
    /// Only the physical release of a clean AltGr tap toggles the host mode.
    pub fn release(&self, code: u32) -> Option<bool> {
        self.tab_keys_held.borrow_mut().remove(&code);
        self.other_held.borrow_mut().remove(&code);
        if self.held.get() != Some(code) {
            return None;
        }
        self.held.set(None);
        if self.chorded.get() {
            return None;
        }
        self.last_tab_digit.set(None);
        self.active.set(!self.active.get());
        Some(self.active.get())
    }
}

/// Track cancellation and pointer chords consistently in main and detached windows.
pub fn bind_mode(window: &gtk::Window, mode: &std::rc::Rc<LocalMode>) {
    crate::tab_strip::bind_key_hints(window, mode);
    let cancelled = mode.clone();
    window.connect_is_active_notify(move |w| {
        if !w.is_active() {
            cancelled.cancel();
        }
    });
    let cancelled = mode.clone();
    // Selecting a tab moves focus within this window. Keep the number chord
    // through that transition while cancelling pending AltGr routing.
    window.connect_focus_widget_notify(move |_| cancelled.cancel_focus_chord());
    let pointer_mode = mode.clone();
    let pointer = gtk::EventControllerLegacy::new();
    pointer.set_propagation_phase(gtk::PropagationPhase::Capture);
    pointer.connect_event(move |_, event| {
        match event.event_type() {
            gdk::EventType::ButtonPress | gdk::EventType::ButtonRelease => {
                if let Some(button) = event.downcast_ref::<gdk::ButtonEvent>() {
                    pointer_mode.pointer(
                        button.button(),
                        event.event_type() == gdk::EventType::ButtonPress,
                    );
                }
            }
            gdk::EventType::Scroll | gdk::EventType::TouchBegin => pointer_mode.chord(),
            _ => (),
        }
        gtk::glib::Propagation::Proceed
    });
    window.add_controller(pointer);
}

#[cfg(test)]
mod application_key_tests {
    use super::*;

    #[test]
    fn former_window_shortcuts_are_not_tab_or_machine_actions() {
        use gdk::{Key, ModifierType as Mod};
        let mode = LocalMode::default();
        for (key, modifiers) in [
            (Key::t, Mod::CONTROL_MASK | Mod::SHIFT_MASK),
            (Key::n, Mod::CONTROL_MASK | Mod::SHIFT_MASK),
            (Key::F10, Mod::empty()),
            (Key::period, Mod::CONTROL_MASK),
            (Key::Home, Mod::CONTROL_MASK | Mod::ALT_MASK),
            (Key::Return, Mod::CONTROL_MASK | Mod::ALT_MASK),
        ] {
            assert_eq!(mode.number_press(key, 1, modifiers, 20), None);
            assert_eq!(host_menu(key, modifiers), None);
        }
    }
}

#[cfg(test)]
mod local_mode_tests {
    use super::*;
    #[test]
    fn altgr_tap_toggles_and_altgr_chords_do_not() {
        let mode = LocalMode::default();
        mode.press(gdk::Key::ISO_Level3_Shift, 108);
        assert_eq!(mode.release(108), Some(true));
        assert!(mode.active());
        // AltGr+v types @ on many layouts: no toggle.
        mode.press(gdk::Key::ISO_Level3_Shift, 108);
        mode.press(gdk::Key::v, 55);
        assert_eq!(mode.release(108), None);
        assert_eq!(mode.release(55), None);
        assert!(mode.active());
        mode.press(gdk::Key::Alt_R, 108);
        assert_eq!(mode.release(108), Some(false));
        assert_eq!(
            alt_tab_index(gdk::Key::_2, gdk::ModifierType::ALT_MASK),
            Some(1)
        );
        assert_eq!(
            alt_tab_index(gdk::Key::_0, gdk::ModifierType::ALT_MASK),
            Some(9)
        );
        assert_eq!(
            alt_tab_index(gdk::Key::_2, gdk::ModifierType::empty()),
            None
        );
    }
}

#[cfg(test)]
mod menu_tests {
    use super::*;
    #[test]
    fn menu_chords_exclude_remote_altgr_ctrl_and_super() {
        assert_eq!(
            host_menu(gdk::Key::m, gdk::ModifierType::ALT_MASK),
            Some(false)
        );
        assert_eq!(
            host_menu(
                gdk::Key::a,
                gdk::ModifierType::ALT_MASK | gdk::ModifierType::LOCK_MASK
            ),
            None
        );
        for key in [
            gdk::Key::a,
            gdk::Key::s,
            gdk::Key::x,
            gdk::Key::A,
            gdk::Key::S,
            gdk::Key::X,
        ] {
            assert_eq!(host_menu(key, gdk::ModifierType::ALT_MASK), None);
        }
        for mods in [
            gdk::ModifierType::empty(),
            gdk::ModifierType::CONTROL_MASK | gdk::ModifierType::ALT_MASK,
            gdk::ModifierType::ALT_MASK | gdk::ModifierType::SUPER_MASK,
            gdk::ModifierType::ALT_MASK | gdk::ModifierType::SHIFT_MASK,
        ] {
            assert_eq!(host_menu(gdk::Key::m, mods), None);
        }
    }
}

#[cfg(test)]
mod physical_tap_tests {
    use super::*;
    #[test]
    fn modifier_chord_and_repeat_never_become_a_tap() {
        let m = LocalMode::default();
        m.press(gdk::Key::Alt_R, 108);
        m.press(gdk::Key::Shift_L, 50);
        m.press(gdk::Key::Alt_R, 108);
        assert_eq!(m.release(108), None);
        m.release(50);
        assert!(!m.active());
        m.press(gdk::Key::Control_L, 37);
        m.press(gdk::Key::Alt_R, 108);
        assert_eq!(m.release(108), None);
        m.release(37);
    }
    #[test]
    fn physical_release_survives_changed_key_symbol() {
        let m = LocalMode::default();
        m.press(gdk::Key::A, 38);
        m.release(38);
        m.press(gdk::Key::Alt_R, 108);
        assert_eq!(m.release(108), Some(true));
    }
    #[test]
    fn focus_loss_and_pointer_chords_cancel_tap_without_changing_mode() {
        let m = LocalMode::default();
        m.press(gdk::Key::Alt_R, 108);
        m.cancel();
        assert_eq!(m.release(108), None);
        assert!(!m.active());
        m.pointer(1, true);
        m.press(gdk::Key::Alt_R, 108);
        assert_eq!(m.release(108), None);
        m.pointer(1, false);
        m.press(gdk::Key::Alt_R, 108);
        m.pointer(1, true);
        assert_eq!(m.release(108), None);
        m.pointer(1, false);
        m.press(gdk::Key::Alt_R, 108);
        assert_eq!(m.release(108), Some(true));
        m.cancel();
        assert!(m.active());
    }
}
