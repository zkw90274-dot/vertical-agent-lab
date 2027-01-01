//! Local application state that is independent of GPUI rendering.

// Preference helpers used by later sessions (draft persistence, theme labels)
// are covered by unit tests before the UI consumes them.
#![allow(dead_code)]

pub mod preferences;

pub use preferences::{Appearance, Preferences, PreferencesStore, ThemePreference};
