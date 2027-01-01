//! Warm-paper theme: maps the web UI's CSS tokens (`styles.css` `:root` and
//! `html[data-theme="dark"]`) onto GPUI Kit's [`Theme`] / [`ThemeColor`].
//!
//! [`apply`] switches the registered mode first (so all untouched component
//! tokens come from the matching default light/dark theme) and then overlays
//! the warm-paper palette in a second update, which is what GPUI Kit requires
//! when changing both mode and colors.

use gpui_kit::component::{ActiveTheme as _, Theme, ThemeColor, ThemeMode};
use gpui_kit::{App, Hsla, px, rgb};

use crate::state::Appearance;

/// Color tokens taken from `real_datasheet_qa/web/styles.css`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PaperPalette {
    /// `--bg`
    pub bg: Hsla,
    /// `--bg-soft`
    pub bg_soft: Hsla,
    /// `--sidebar`
    pub sidebar: Hsla,
    /// `--surface`
    pub surface: Hsla,
    /// `--surface-2`
    pub surface_2: Hsla,
    /// `--hover`
    pub hover: Hsla,
    /// `--ink`
    pub ink: Hsla,
    /// `--ink-2`
    pub ink_2: Hsla,
    /// `--ink-3`
    pub ink_3: Hsla,
    /// `--line`
    pub line: Hsla,
    /// `--line-2`
    pub line_2: Hsla,
    /// `--accent` (terracotta)
    pub accent: Hsla,
    /// `--accent-hover`
    pub accent_hover: Hsla,
    /// `--accent-soft`
    pub accent_soft: Hsla,
    /// `--accent-ink`
    pub accent_ink: Hsla,
    /// Text drawn on solid accent / success / danger fills.
    pub on_accent: Hsla,
    /// `--green`
    pub green: Hsla,
    /// `--green-soft`
    pub green_soft: Hsla,
    /// `--amber`
    pub amber: Hsla,
    /// `--amber-soft`
    pub amber_soft: Hsla,
    /// `--red`
    pub red: Hsla,
    /// `--red-soft`
    pub red_soft: Hsla,
}

fn hex(value: u32) -> Hsla {
    rgb(value).into()
}

/// Warm-paper palette for the given appearance.
pub fn palette(appearance: Appearance) -> PaperPalette {
    match appearance {
        Appearance::Light => PaperPalette {
            bg: hex(0xfaf9f5),
            bg_soft: hex(0xf4f1ea),
            sidebar: hex(0xf0ece3),
            surface: hex(0xffffff),
            surface_2: hex(0xf7f4ee),
            hover: hex(0xe9e4d9),
            ink: hex(0x1f1e1d),
            ink_2: hex(0x57534c),
            ink_3: hex(0x8b857b),
            line: hex(0xe4ded2),
            line_2: hex(0xd3cbbc),
            accent: hex(0xc4613f),
            accent_hover: hex(0xad5133),
            accent_soft: hex(0xf6e6dd),
            accent_ink: hex(0x8d3f24),
            on_accent: hex(0xffffff),
            green: hex(0x2e7755),
            green_soft: hex(0xe5f1e9),
            amber: hex(0x966200),
            amber_soft: hex(0xfbf0d8),
            red: hex(0xa63d2f),
            red_soft: hex(0xf9e4df),
        },
        Appearance::Dark => PaperPalette {
            bg: hex(0x1e1d1b),
            bg_soft: hex(0x252320),
            sidebar: hex(0x181716),
            surface: hex(0x262421),
            surface_2: hex(0x2d2a26),
            hover: hex(0x322f2a),
            ink: hex(0xf5f1e9),
            ink_2: hex(0xbdb6aa),
            ink_3: hex(0x8d867b),
            line: hex(0x3a3631),
            line_2: hex(0x4b453e),
            accent: hex(0xe08a6b),
            accent_hover: hex(0xeda084),
            accent_soft: hex(0x3a2a23),
            accent_ink: hex(0xf2c2ae),
            on_accent: hex(0x1e1d1b),
            green: hex(0x8cc7a8),
            green_soft: hex(0x22352c),
            amber: hex(0xe4b65e),
            amber_soft: hex(0x3a3020),
            red: hex(0xf09a8b),
            red_soft: hex(0x3d2622),
        },
    }
}

/// Overlay the warm-paper palette onto a [`ThemeColor`].
///
/// Fields not touched here keep whatever the registered light/dark theme
/// provided, so every component stays coherent.
pub fn apply_palette(colors: &mut ThemeColor, p: &PaperPalette) {
    let transparent = gpui_kit::hsla(0.0, 0.0, 0.0, 0.0);

    // Core surfaces and text.
    colors.background = p.bg;
    colors.foreground = p.ink;
    colors.border = p.line;
    colors.muted = p.bg_soft;
    colors.muted_foreground = p.ink_3;
    colors.accent = p.hover;
    colors.accent_foreground = p.ink;
    colors.primary = p.accent;
    colors.primary_hover = p.accent_hover;
    colors.primary_active = p.accent_hover;
    colors.primary_foreground = p.on_accent;
    colors.secondary = p.surface_2;
    colors.secondary_hover = p.hover;
    colors.secondary_active = p.hover;
    colors.secondary_foreground = p.ink;
    colors.input = p.surface;
    colors.caret = p.ink;
    colors.ring = p.accent;
    colors.selection = p.accent.opacity(0.25);

    // Semantic status colors.
    colors.danger = p.red;
    colors.danger_hover = p.red;
    colors.danger_active = p.red;
    colors.danger_foreground = p.on_accent;
    colors.success = p.green;
    colors.success_hover = p.green;
    colors.success_active = p.green;
    colors.success_foreground = p.on_accent;
    colors.warning = p.amber;
    colors.warning_hover = p.amber;
    colors.warning_active = p.amber;
    colors.warning_foreground = p.on_accent;
    colors.info = p.accent;
    colors.info_hover = p.accent_hover;
    colors.info_active = p.accent_hover;
    colors.info_foreground = p.on_accent;

    // Links.
    colors.link = p.accent;
    colors.link_hover = p.accent_hover;
    colors.link_active = p.accent_hover;

    // Button tokens.
    colors.button = p.surface;
    colors.button_hover = p.hover;
    colors.button_active = p.hover;
    colors.button_foreground = p.ink;
    colors.button_primary = p.accent;
    colors.button_primary_hover = p.accent_hover;
    colors.button_primary_active = p.accent_hover;
    colors.button_primary_foreground = p.on_accent;
    colors.button_secondary = p.surface_2;
    colors.button_secondary_hover = p.hover;
    colors.button_secondary_active = p.hover;
    colors.button_secondary_foreground = p.ink;
    colors.button_danger = p.red;
    colors.button_danger_hover = p.red;
    colors.button_danger_active = p.red;
    colors.button_danger_foreground = p.on_accent;
    colors.button_success = p.green;
    colors.button_success_hover = p.green;
    colors.button_success_active = p.green;
    colors.button_success_foreground = p.on_accent;
    colors.button_warning = p.amber;
    colors.button_warning_hover = p.amber;
    colors.button_warning_active = p.amber;
    colors.button_warning_foreground = p.on_accent;
    colors.button_info = p.accent;
    colors.button_info_hover = p.accent_hover;
    colors.button_info_active = p.accent_hover;
    colors.button_info_foreground = p.on_accent;

    // Sidebar.
    colors.sidebar = p.sidebar;
    colors.sidebar_foreground = p.ink;
    colors.sidebar_border = p.line;
    colors.sidebar_accent = p.hover;
    colors.sidebar_accent_foreground = p.ink;
    colors.sidebar_primary = p.accent;
    colors.sidebar_primary_foreground = p.on_accent;

    // Popover / lists.
    colors.popover = p.surface;
    colors.popover_foreground = p.ink;
    colors.list = p.surface;
    colors.list_hover = p.bg_soft;
    colors.list_active = p.accent_soft;
    colors.list_active_border = p.accent;
    colors.list_even = p.surface_2;
    colors.list_head = p.bg_soft;
    colors.list_highlight_foreground = p.accent_ink;

    // Tabs and chrome.
    colors.tab = p.surface;
    colors.tab_active = p.surface;
    colors.tab_active_foreground = p.ink;
    colors.tab_foreground = p.ink_2;
    colors.tab_bar = p.bg_soft;
    colors.tab_bar_segmented = p.bg_soft;
    colors.title_bar = p.bg;
    colors.title_bar_border = p.line;
    colors.status_bar = p.bg_soft;
    colors.status_bar_border = p.line;
    colors.window_border = p.line_2;

    // Tables.
    colors.table = p.surface;
    colors.table_active = p.accent_soft;
    colors.table_active_border = p.accent;
    colors.table_even = p.surface_2;
    colors.table_head = p.bg_soft;
    colors.table_head_foreground = p.ink_2;
    colors.table_foot = p.bg_soft;
    colors.table_foot_foreground = p.ink_2;
    colors.table_hover = p.bg_soft;
    colors.table_row_border = p.line;

    // Containers and small controls.
    colors.group_box = p.bg_soft;
    colors.group_box_foreground = p.ink;
    colors.accordion = p.bg_soft;
    colors.description_list_label = p.bg_soft;
    colors.description_list_label_foreground = p.ink_2;
    colors.skeleton = p.hover;
    colors.progress_bar = p.accent;
    colors.slider_bar = p.line_2;
    colors.slider_thumb = p.accent;
    colors.switch = p.line_2;
    colors.switch_thumb = p.surface;
    colors.scrollbar = transparent;
    colors.scrollbar_thumb = p.ink_3.opacity(0.45);
    colors.scrollbar_thumb_hover = p.ink_3.opacity(0.7);
    colors.drop_target = p.accent.opacity(0.25);
    colors.drag_border = p.accent;

    // Charts.
    colors.chart_bullish = p.green;
    colors.chart_bearish = p.red;
    colors.chart_grid = p.line;
}

/// Build a complete [`ThemeColor`] for tests (defaults + palette).
#[cfg(test)]
pub fn theme_colors(appearance: Appearance) -> ThemeColor {
    let mut colors = ThemeColor::default();
    apply_palette(&mut colors, &palette(appearance));
    colors
}

/// The appearance currently applied to the global theme.
pub fn current_appearance(cx: &App) -> Appearance {
    if cx.theme().mode.is_dark() {
        Appearance::Dark
    } else {
        Appearance::Light
    }
}

/// Apply the warm-paper theme for `appearance` to the global GPUI Kit theme
/// and refresh every window.
pub fn apply(appearance: Appearance, cx: &mut App) {
    let mode = match appearance {
        Appearance::Light => ThemeMode::Light,
        Appearance::Dark => ThemeMode::Dark,
    };
    let current = cx.try_global::<Theme>().map(|theme| theme.mode);
    if current != Some(mode) {
        // Loads the registered theme for the mode (and creates the global if
        // it does not exist yet).
        Theme::change(mode, None, cx);
    }
    let p = palette(appearance);
    Theme::update(cx, move |theme| {
        let mut colors = theme.colors;
        apply_palette(&mut colors, &p);
        theme.colors = colors;
        theme.radius = px(10.);
        theme.radius_lg = px(14.);
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn light_palette_matches_styles_css_tokens() {
        let p = palette(Appearance::Light);
        assert_eq!(p.bg, hex(0xfaf9f5));
        assert_eq!(p.sidebar, hex(0xf0ece3));
        assert_eq!(p.ink, hex(0x1f1e1d));
        assert_eq!(p.accent, hex(0xc4613f));
        assert_eq!(p.line, hex(0xe4ded2));
        assert_eq!(p.red, hex(0xa63d2f));
        assert_eq!(p.green, hex(0x2e7755));
    }

    #[test]
    fn dark_palette_matches_styles_css_tokens() {
        let p = palette(Appearance::Dark);
        assert_eq!(p.bg, hex(0x1e1d1b));
        assert_eq!(p.sidebar, hex(0x181716));
        assert_eq!(p.surface, hex(0x262421));
        assert_eq!(p.ink, hex(0xf5f1e9));
        assert_eq!(p.accent, hex(0xe08a6b));
        assert_eq!(p.line, hex(0x3a3631));
    }

    #[test]
    fn theme_colors_map_core_tokens() {
        let light = theme_colors(Appearance::Light);
        let p = palette(Appearance::Light);
        assert_eq!(light.background, p.bg);
        assert_eq!(light.foreground, p.ink);
        assert_eq!(light.border, p.line);
        assert_eq!(light.muted, p.bg_soft);
        assert_eq!(light.muted_foreground, p.ink_3);
        assert_eq!(light.primary, p.accent);
        assert_eq!(light.primary_foreground, p.on_accent);
        assert_eq!(light.button_primary, p.accent);
        assert_eq!(light.sidebar, p.sidebar);
        assert_eq!(light.danger, p.red);
        assert_eq!(light.success, p.green);
        assert_eq!(light.warning, p.amber);
        assert_eq!(light.list_active, p.accent_soft);

        let dark = theme_colors(Appearance::Dark);
        let d = palette(Appearance::Dark);
        assert_eq!(dark.background, d.bg);
        assert_eq!(dark.button_primary, d.accent);
        assert_eq!(dark.button_primary_foreground, d.on_accent);
        assert_eq!(dark.sidebar, d.sidebar);
        assert_ne!(light.background, dark.background);
    }
}
