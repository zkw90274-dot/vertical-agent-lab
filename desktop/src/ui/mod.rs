//! GPUI views and theme.
//!
//! Ownership for the parallel implementation sessions:
//! - shared (this session): `theme`, `shell`, and the composition in `app.rs`
//! - session B (ask flow): `ask` (extended), `answer`, `rail`, `enhance`
//! - session C (history / eval / settings): `history`, `eval`, `settings`

pub mod answer;
pub mod ask;
pub mod enhance;
pub mod eval;
pub mod history;
pub mod rail;
pub mod settings;
pub mod shell;
pub mod theme;
