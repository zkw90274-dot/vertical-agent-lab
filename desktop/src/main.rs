//! 芯典 · 数据手册阅读台 — native desktop shell (Rust + GPUI Kit).
//!
//! The binary is the only user interface: it talks to the local Python engine
//! (`real_datasheet_qa/web_app.py`) over `http://127.0.0.1:<port>/api/*`.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod api;
mod app;
#[cfg(feature = "portable")]
mod portable;
mod state;
mod ui;

use gpui_kit::{
    AppContext as _, TaskExt as _, TitlebarOptions, WindowBounds, WindowOptions, px, size,
};

use app::{WINDOW_TITLE, XindianApp};

/// Default window size (logical pixels).
const DEFAULT_WINDOW_WIDTH: f32 = 1280.0;
const DEFAULT_WINDOW_HEIGHT: f32 = 820.0;
/// Minimum window size (logical pixels).
const MIN_WINDOW_WIDTH: f32 = 1024.0;
const MIN_WINDOW_HEIGHT: f32 = 680.0;

fn window_options(cx: &mut gpui_kit::App) -> WindowOptions {
    WindowOptions {
        window_bounds: Some(WindowBounds::centered(
            None,
            size(px(DEFAULT_WINDOW_WIDTH), px(DEFAULT_WINDOW_HEIGHT)),
            cx,
        )),
        window_min_size: Some(size(px(MIN_WINDOW_WIDTH), px(MIN_WINDOW_HEIGHT))),
        titlebar: Some(TitlebarOptions {
            title: Some(WINDOW_TITLE.into()),
            ..Default::default()
        }),
        ..Default::default()
    }
}

fn main() {
    gpui_kit::application()
        .with_assets(gpui_kit::assets::Assets)
        .run(|cx| {
            // Must be first: initialises Base, Component, icons and themes.
            gpui_kit::init(cx);
            let options = window_options(cx);
            gpui_kit::open_window(options, cx, |window, cx| {
                cx.new(|cx| XindianApp::new(window, cx))
            })
            .detach_and_log_err(cx);
        });
}
