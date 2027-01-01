//! Local engine API layer. This module has no GPUI dependency and can be
//! unit-tested without opening a window.
//!
//! - [`models`] — serde models mirroring `/api/*`
//! - [`sse`] — incremental Server-Sent Events parser
//! - [`client`] — blocking `reqwest` client and `/api/ask` stream thread
//! - [`backend`] — endpoint resolution, Python sidecar launch and lifecycle

// The re-exports below are the API surface consumed by the UI modules
// (including sessions B/C that extend the ask/history/eval/settings views).
// Several endpoints/models are not called by the Phase 1 shell yet and are
// exercised by the unit tests instead.
#![allow(unused_imports)]
#![allow(dead_code)]

pub mod backend;
pub mod client;
pub mod models;
pub mod sse;

pub use backend::{
    BackendError, BackendManager, BackendOrigin, BackendReport, BackendTarget, DEFAULT_BASE_URL,
    DEFAULT_PORT,
};
pub use client::{ApiClient, ApiError, AskEvent, AskStream, ClientConfig, Timeouts};
pub use models::*;
pub use sse::{SseEvent, SseParser};
