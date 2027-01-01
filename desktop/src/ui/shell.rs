//! Application shell: the persistent sidebar and the top bar.
//!
//! `shell` only renders chrome from plain data. Navigation, theme and status
//! are injected by `app::XindianApp`; the recent-history block is supplied by
//! the `history` module (session C) as a pre-rendered element.

use std::rc::Rc;

use gpui_kit::base::TestTextExt as _;
use gpui_kit::component::button::{Button, ButtonVariants as _};
use gpui_kit::component::{Icon, IconName, StyledExt as _, h_flex, v_flex};
use gpui_kit::{
    AnyElement, App, ClickEvent, InteractiveElement as _, IntoElement, ParentElement as _, Role,
    SharedString, StatefulInteractiveElement as _, Styled as _, TestSupportExt as _, Window, div,
    px,
};

use crate::state::Appearance;
use crate::ui::theme::{self, PaperPalette};

/// Click handler for ordinary buttons.
pub type ClickHandler = Rc<dyn Fn(&ClickEvent, &mut Window, &mut App)>;
/// Handler invoked when a navigation entry is chosen.
pub type ViewSelectHandler = Rc<dyn Fn(&ViewId, &mut Window, &mut App)>;

/// Top-level views of the main area.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum ViewId {
    Ask,
    Eval,
    Settings,
}

impl ViewId {
    /// All views in sidebar order.
    pub const ALL: [ViewId; 3] = [ViewId::Ask, ViewId::Eval, ViewId::Settings];

    /// Stable key used in element ids (`nav-ask`, ...).
    pub fn key(self) -> &'static str {
        match self {
            ViewId::Ask => "ask",
            ViewId::Eval => "eval",
            ViewId::Settings => "settings",
        }
    }

    /// Sidebar / topbar title.
    pub fn title(self) -> &'static str {
        match self {
            ViewId::Ask => "问答",
            ViewId::Eval => "评测",
            ViewId::Settings => "设置",
        }
    }

    /// Topbar subtitle (same copy as the web frontend).
    pub fn subtitle(self) -> &'static str {
        match self {
            ViewId::Ask => "检索 · 生成 · 引用校验",
            ViewId::Eval => "120 题冻结评测 · 预注册实验 H1–H6",
            ViewId::Settings => "本地模型连接与运行环境",
        }
    }

    /// Icon shown next to the title.
    pub fn icon(self) -> IconName {
        match self {
            ViewId::Ask => IconName::Bot,
            ViewId::Eval => IconName::ChartPie,
            ViewId::Settings => IconName::Settings,
        }
    }
}

/// Connection tone for the sidebar status dot.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StatusTone {
    Ok,
    Warn,
    Bad,
    Pending,
}

impl StatusTone {
    fn dot_color(self, p: &PaperPalette) -> gpui_kit::Hsla {
        match self {
            StatusTone::Ok => p.green,
            StatusTone::Warn => p.amber,
            StatusTone::Bad => p.red,
            StatusTone::Pending => p.ink_3,
        }
    }
}

/// Text shown in the sidebar footer: connection state, model and index.
#[derive(Debug, Clone, PartialEq)]
pub struct SidebarStatus {
    pub tone: StatusTone,
    pub label: SharedString,
    pub model: SharedString,
    pub index: SharedString,
}

/// Data + callbacks required to render the sidebar.
pub struct SidebarProps {
    pub active_view: ViewId,
    pub appearance: Appearance,
    pub status: SidebarStatus,
    /// Pre-rendered recent-history block (owned by the history module).
    pub history: AnyElement,
    pub on_new_chat: ClickHandler,
    pub on_select_view: ViewSelectHandler,
}

/// Render the sidebar (brand, new chat, navigation, history slot, footer).
pub fn render_sidebar(props: SidebarProps) -> impl IntoElement {
    let SidebarProps {
        active_view,
        appearance,
        status,
        history,
        on_new_chat,
        on_select_view,
    } = props;
    let p = theme::palette(appearance);

    let brand = h_flex()
        .px_4()
        .pt_5()
        .pb_3()
        .gap_3()
        .items_center()
        .child(
            div()
                .size(px(36.))
                .flex()
                .items_center()
                .justify_center()
                .rounded(px(10.))
                .bg(p.accent)
                .text_color(p.on_accent)
                .child(Icon::new(IconName::BookOpen).size(px(19.))),
        )
        .child(
            v_flex()
                .child(
                    div()
                        .id("brand-name")
                        .role(Role::Label)
                        .aria_label("芯典")
                        .test_support()
                        .text_size(px(19.))
                        .line_height(px(24.))
                        .font_bold()
                        .text_color(p.ink)
                        .child("芯典")
                        .test_text("芯典"),
                )
                .child(
                    div()
                        .id("brand-subtitle")
                        .role(Role::Label)
                        .aria_label("数据手册阅读台")
                        .test_support()
                        .text_xs()
                        .text_color(p.ink_3)
                        .child("数据手册阅读台")
                        .test_text("数据手册阅读台"),
                ),
        );

    let new_chat = {
        let on_new_chat = Rc::clone(&on_new_chat);
        div().px_3().pb_2().child(
            Button::new("new-chat")
                .w_full()
                .h(px(38.))
                .icon(IconName::Plus)
                .label("新对话")
                .tooltip("新对话（Ctrl/⌘ + K）")
                .on_click(move |ev, window, cx| on_new_chat(ev, window, cx)),
        )
    };

    let nav = v_flex()
        .px_3()
        .gap_1()
        .children(ViewId::ALL.into_iter().map(|view| {
            let on_select = Rc::clone(&on_select_view);
            nav_item(view, view == active_view, &p, on_select)
        }));

    let footer = v_flex()
        .px_4()
        .py_3()
        .gap_2()
        .border_t_1()
        .border_color(p.line)
        .child(
            h_flex()
                .items_center()
                .gap_2()
                .child(
                    div()
                        .size(px(8.))
                        .rounded_full()
                        .bg(status.tone.dot_color(&p)),
                )
                .child(
                    div()
                        .id("status-label")
                        .role(Role::Label)
                        .aria_label(status.label.clone())
                        .test_support()
                        .text_xs()
                        .font_medium()
                        .text_color(p.ink_2)
                        .child(status.label.clone())
                        .test_text(status.label.clone()),
                ),
        )
        .child(
            h_flex().items_center().gap_2().child(
                div()
                    .id("status-model")
                    .role(Role::Label)
                    .aria_label(status.model.clone())
                    .test_support()
                    .min_w_0()
                    .overflow_hidden()
                    .rounded(px(6.))
                    .bg(p.surface_2)
                    .px_2()
                    .py_1()
                    .text_xs()
                    .text_color(p.ink_2)
                    .child(status.model.clone())
                    .test_text(status.model.clone()),
            ),
        )
        .child(
            div()
                .id("status-index")
                .role(Role::Label)
                .aria_label(status.index.clone())
                .test_support()
                .text_xs()
                .text_color(p.ink_3)
                .child(status.index.clone())
                .test_text(status.index.clone()),
        )
        .child(
            div()
                .id("local-only-note")
                .role(Role::Label)
                .aria_label("本地运行，仅监听本机地址")
                .test_support()
                .text_xs()
                .text_color(p.ink_3)
                .child("本地运行，仅监听本机地址")
                .test_text("本地运行，仅监听本机地址"),
        );

    v_flex()
        .h_full()
        .w(px(272.))
        .flex_shrink_0()
        .bg(p.sidebar)
        .border_r_1()
        .border_color(p.line)
        .child(brand)
        .child(new_chat)
        .child(nav)
        .child(v_flex().flex_1().min_h_0().mt_3().child(history))
        .child(footer)
}

/// One sidebar navigation row. Styled as a button for assistive tech and the
/// UI driver (`role:button`, accessible label = `view.title()`).
fn nav_item(
    view: ViewId,
    selected: bool,
    p: &PaperPalette,
    on_select: ViewSelectHandler,
) -> impl IntoElement {
    let fg = if selected { p.accent_ink } else { p.ink_2 };
    let bg = if selected { p.accent_soft } else { p.sidebar };
    let hover_bg = if selected { p.accent_soft } else { p.hover };
    h_flex()
        .id(SharedString::from(format!("nav-{}", view.key())))
        .role(Role::Button)
        .aria_label(view.title())
        .test_support()
        .w_full()
        .h(px(38.))
        .px_3()
        .gap_2()
        .items_center()
        .rounded(px(9.))
        .bg(bg)
        .text_color(fg)
        .cursor_pointer()
        .hover(move |style| style.bg(hover_bg))
        .child(Icon::new(view.icon()).size(px(17.)))
        .child(div().text_sm().font_medium().child(view.title()))
        .on_click(move |_ev, window, cx| on_select(&view, window, cx))
}

/// Render the top bar: view title/subtitle and the theme toggle.
pub fn render_topbar(
    view: ViewId,
    appearance: Appearance,
    on_toggle_theme: ClickHandler,
) -> impl IntoElement {
    let p = theme::palette(appearance);
    let icon = if appearance.is_dark() {
        IconName::Sun
    } else {
        IconName::Moon
    };
    let tooltip = if appearance.is_dark() {
        "切换到浅色主题"
    } else {
        "切换到深色主题"
    };
    h_flex()
        .h(px(60.))
        .flex_shrink_0()
        .px_6()
        .items_center()
        .justify_between()
        .border_b_1()
        .border_color(p.line)
        .bg(p.bg)
        .child(
            h_flex()
                .items_baseline()
                .gap_3()
                .child(
                    div()
                        .text_size(px(17.))
                        .font_semibold()
                        .text_color(p.ink)
                        .child(view.title())
                        .test_text(view.title()),
                )
                .child(
                    div()
                        .text_xs()
                        .text_color(p.ink_3)
                        .child(view.subtitle())
                        .test_text(view.subtitle()),
                ),
        )
        .child(
            Button::new("toggle-theme")
                .ghost()
                .icon(icon)
                .tooltip(tooltip)
                .accessibility_label("切换深浅色")
                .on_click(move |ev, window, cx| on_toggle_theme(ev, window, cx)),
        )
}

/// Simple centered empty-state panel shared by the placeholder views.
#[allow(dead_code)]
pub fn placeholder_panel(
    appearance: Appearance,
    icon: IconName,
    title: &'static str,
    description: &'static str,
) -> impl IntoElement {
    let p = theme::palette(appearance);
    v_flex()
        .size_full()
        .items_center()
        .justify_center()
        .px_8()
        .child(
            v_flex()
                .max_w(px(520.))
                .items_center()
                .gap_3()
                .px_8()
                .py_10()
                .rounded(px(16.))
                .bg(p.surface)
                .border_1()
                .border_color(p.line)
                .child(
                    div()
                        .size(px(48.))
                        .flex()
                        .items_center()
                        .justify_center()
                        .rounded_full()
                        .bg(p.accent_soft)
                        .text_color(p.accent_ink)
                        .child(Icon::new(icon).size(px(22.))),
                )
                .child(
                    div()
                        .id("placeholder-title")
                        .role(Role::Label)
                        .aria_label(title)
                        .test_support()
                        .text_size(px(18.))
                        .font_semibold()
                        .text_color(p.ink)
                        .child(title)
                        .test_text(title),
                )
                .child(
                    div()
                        .id("placeholder-description")
                        .role(Role::Label)
                        .aria_label(description)
                        .test_support()
                        .text_sm()
                        .text_color(p.ink_3)
                        .child(description)
                        .test_text(description),
                ),
        )
}
