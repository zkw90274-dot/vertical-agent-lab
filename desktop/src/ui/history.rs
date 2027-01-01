//! 最近问答侧栏区块：接入 `GET/PATCH/DELETE /api/history`。
//!
//! 功能：置顶优先的列表、按标题/问题本地过滤、行内菜单的置顶/重命名/删除、
//! 清空全部（二次确认）、打开历史条目回调、加载/空态/失败重试与操作结果提示。
//!
//! 所有网络请求都在后台线程执行，通过短轮询把结果送回 UI 线程，UI 线程不做阻塞
//! I/O。集成方式（见 `app.rs`）：
//! - `set_api(Some(api), cx)`：注入 API 客户端并自动加载一次（`None` 表示后端不可用）；
//! - `refresh(cx)`：问答完成或后端恢复后刷新列表；
//! - `set_on_open(handler)`：点击条目时由集成层切到问答视图并打开该记录。

use std::collections::HashSet;
use std::rc::Rc;
use std::sync::Arc;
use std::sync::mpsc::{self, TryRecvError};
use std::time::Duration;

use gpui_kit::base::TestTextExt as _;
use gpui_kit::component::button::{Button, ButtonVariants as _};
use gpui_kit::component::input::{Escape, Input, InputEvent, InputState};
use gpui_kit::component::{
    Disableable as _, Icon, IconName, Sizable as _, StyledExt as _, h_flex, v_flex,
};
use gpui_kit::prelude::FluentBuilder as _;
use gpui_kit::{
    AnyElement, App, AppContext as _, ClickEvent, Context, Entity, InteractiveElement as _,
    IntoElement, ParentElement as _, Render, Role, ScrollHandle, SharedString,
    StatefulInteractiveElement as _, Styled as _, Subscription, TestSupportExt as _, Window, div,
    px,
};

use crate::api::{ApiClient, HistoryItem, HistoryPatch};
use crate::ui::theme::{self, PaperPalette};

/// Poll interval while waiting for a background request to finish.
const POLL_INTERVAL: Duration = Duration::from_millis(25);
/// How long a transient notice (success / failure hint) stays visible.
const NOTICE_TTL: Duration = Duration::from_secs(4);
/// Maximum title length accepted by the rename editor (matches the web UI).
pub const MAX_TITLE_CHARS: usize = 80;

// ---------------------------------------------------------------------------
// Pure helpers (unit-tested without a window)
// ---------------------------------------------------------------------------

/// Web-compatible title normalization: trim surrounding whitespace and keep at
/// most [`MAX_TITLE_CHARS`] characters. An empty result reverts the entry to
/// its original question (the backend stores `""`).
fn normalize_title(raw: &str) -> String {
    raw.trim().chars().take(MAX_TITLE_CHARS).collect()
}

/// Initial text of the rename editor: the current display title, capped at
/// [`MAX_TITLE_CHARS`] characters.
fn rename_initial_text(item: &HistoryItem) -> String {
    item.display_title().chars().take(MAX_TITLE_CHARS).collect()
}

/// Items matching `query` (case-insensitive, over title and question), pinned
/// first and otherwise keeping their original order.
fn visible_items<'a>(items: &'a [HistoryItem], query: &str) -> Vec<&'a HistoryItem> {
    let needle = query.trim().to_lowercase();
    let mut out: Vec<&HistoryItem> = items
        .iter()
        .filter(|item| {
            if needle.is_empty() {
                true
            } else {
                item.title.to_lowercase().contains(&needle)
                    || item.question.to_lowercase().contains(&needle)
            }
        })
        .collect();
    out.sort_by_key(|item| !item.pinned);
    out
}

/// Compact timestamp: ISO-8601 → `YYYY-MM-DD HH:MM` (empty when unknown).
fn format_saved_at(saved_at: &str) -> String {
    let text = saved_at.trim();
    if text.is_empty() {
        return String::new();
    }
    let normalized = text.replace('T', " ");
    normalized.chars().take(16).collect()
}

/// Secondary line under a row: answer state label and saved time, joined by
/// ` · `; either part may be absent.
fn meta_line(item: &HistoryItem) -> String {
    let state = if !item.result.state_label.trim().is_empty() {
        item.result.state_label.trim().to_string()
    } else {
        match item.result.state.as_str() {
            "answered" => "已回答".to_string(),
            "no_hits" => "未检索到".to_string(),
            "insufficient" => "证据不足".to_string(),
            "citations_rejected" => "引用未通过".to_string(),
            "parse_error" => "解析失败".to_string(),
            _ => String::new(),
        }
    };
    let time = format_saved_at(&item.saved_at);
    match (state.is_empty(), time.is_empty()) {
        (false, false) => format!("{state} · {time}"),
        (false, true) => state,
        (true, false) => time,
        (true, true) => String::new(),
    }
}

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum NoticeTone {
    Info,
    Error,
}

#[derive(Debug, Clone)]
struct Notice {
    tone: NoticeTone,
    text: SharedString,
    seq: u64,
}

/// Inline rename editor state: which item is being renamed and its text input.
struct RenameEdit {
    id: String,
    input: Entity<InputState>,
}

/// Callback invoked when a history entry is activated (clicked).
pub type OpenHandler = Rc<dyn Fn(&HistoryItem, &mut Window, &mut App)>;

/// 最近问答侧栏区块。
pub struct HistoryPanel {
    api: Option<Arc<ApiClient>>,
    items: Vec<HistoryItem>,
    /// At least one successful load completed (distinguishes empty vs. loading).
    loaded: bool,
    loading: bool,
    reload_pending: bool,
    load_error: Option<String>,
    notice: Option<Notice>,
    notice_seq: u64,
    query: String,
    search_input: Option<Entity<InputState>>,
    search_sub: Option<Subscription>,
    /// Item whose inline action row is expanded.
    menu_for: Option<String>,
    editing: Option<RenameEdit>,
    rename_sub: Option<Subscription>,
    confirm_clear: bool,
    clearing: bool,
    busy: HashSet<String>,
    on_open: Option<OpenHandler>,
    /// Scroll handle of the list (a hitbox only exists with a tracked handle,
    /// so the wheel can reach the list).
    list_scroll: ScrollHandle,
}

// Integration surface for `app.rs`: wired once the shell composes the
// feature views; not every method is consumed by the current skeleton yet.
#[allow(dead_code)]
impl HistoryPanel {
    pub fn new(_cx: &mut Context<Self>) -> Self {
        Self {
            api: None,
            items: Vec::new(),
            loaded: false,
            loading: false,
            reload_pending: false,
            load_error: None,
            notice: None,
            notice_seq: 0,
            query: String::new(),
            search_input: None,
            search_sub: None,
            menu_for: None,
            editing: None,
            rename_sub: None,
            confirm_clear: false,
            clearing: false,
            busy: HashSet::new(),
            on_open: None,
            list_scroll: ScrollHandle::new(),
        }
    }

    // -- integration surface ------------------------------------------------

    /// Inject (or clear) the API client. A `Some` client triggers an automatic
    /// background load so the list is populated at startup; `None` marks the
    /// backend as unavailable without discarding already loaded items.
    pub fn set_api(&mut self, api: Option<Arc<ApiClient>>, cx: &mut Context<Self>) {
        let has_api = api.is_some();
        self.api = api;
        if has_api {
            self.refresh(cx);
        } else {
            self.loading = false;
            cx.notify();
        }
    }

    /// Register the handler invoked when the user clicks a history entry.
    pub fn set_on_open(&mut self, handler: Option<OpenHandler>) {
        self.on_open = handler;
    }

    /// Reload `GET /api/history` in the background (also used by the retry
    /// button and by the integration layer after an answer was saved).
    pub fn refresh(&mut self, cx: &mut Context<Self>) {
        let Some(api) = self.api.clone() else {
            cx.notify();
            return;
        };
        if self.loading {
            // Coalesce concurrent refreshes into one follow-up load.
            self.reload_pending = true;
            return;
        }
        self.loading = true;
        self.load_error = None;
        cx.notify();

        spawn_background(
            cx,
            "xindian-history",
            move || api.history(),
            |this, outcome, cx| {
                this.loading = false;
                match outcome {
                    Some(Ok(items)) => {
                        this.items = items;
                        this.loaded = true;
                        this.load_error = None;
                        // Drop stale UI state that refers to vanished entries.
                        if let Some(edit) = &this.editing {
                            if !this.items.iter().any(|item| item.id == edit.id) {
                                this.editing = None;
                            }
                        }
                        if let Some(menu) = &this.menu_for {
                            if !this.items.iter().any(|item| item.id == *menu) {
                                this.menu_for = None;
                            }
                        }
                    }
                    Some(Err(message)) => {
                        if this.items.is_empty() {
                            this.load_error = Some(message);
                        } else {
                            // Keep the list intact; surface the failure as a notice.
                            this.set_notice(NoticeTone::Error, format!("刷新失败：{message}"), cx);
                        }
                    }
                    None => {
                        if this.items.is_empty() {
                            this.load_error = Some("后台任务意外中断".to_string());
                        } else {
                            this.set_notice(NoticeTone::Error, "刷新失败：后台任务意外中断", cx);
                        }
                    }
                }
                cx.notify();
                if this.reload_pending {
                    this.reload_pending = false;
                    this.refresh(cx);
                }
            },
        );
    }

    /// Currently stored items (backend order, unsorted).
    pub fn items(&self) -> &[HistoryItem] {
        &self.items
    }

    /// True while a history load is in flight.
    pub fn is_loading(&self) -> bool {
        self.loading
    }

    /// Last load error shown in the panel, if no items are available.
    pub fn load_error(&self) -> Option<&str> {
        self.load_error.as_deref()
    }

    // -- notices ------------------------------------------------------------

    fn set_notice(
        &mut self,
        tone: NoticeTone,
        text: impl Into<SharedString>,
        cx: &mut Context<Self>,
    ) {
        self.notice_seq = self.notice_seq.wrapping_add(1);
        let seq = self.notice_seq;
        self.notice = Some(Notice {
            tone,
            text: text.into(),
            seq,
        });
        cx.notify();
        cx.spawn(async move |this, cx| {
            cx.background_executor().timer(NOTICE_TTL).await;
            let _ = this.update(cx, |this, cx| {
                if this.notice.as_ref().is_some_and(|notice| notice.seq == seq) {
                    this.notice = None;
                    cx.notify();
                }
            });
        })
        .detach();
    }

    // -- item actions -------------------------------------------------------

    fn open_item(&mut self, id: &str, window: &mut Window, cx: &mut Context<Self>) {
        let Some(item) = self.items.iter().find(|item| item.id == id).cloned() else {
            return;
        };
        self.menu_for = None;
        cx.notify();
        if let Some(handler) = self.on_open.clone() {
            handler(&item, window, cx);
        }
    }

    fn toggle_menu(&mut self, id: &str, cx: &mut Context<Self>) {
        self.menu_for = if self.menu_for.as_deref() == Some(id) {
            None
        } else {
            Some(id.to_string())
        };
        cx.notify();
    }

    fn toggle_pin(&mut self, id: &str, _window: &mut Window, cx: &mut Context<Self>) {
        let Some(api) = self.api.clone() else {
            self.set_notice(NoticeTone::Error, "本地服务未连接，无法更新置顶", cx);
            return;
        };
        let Some(item) = self.items.iter().find(|item| item.id == id) else {
            return;
        };
        if self.busy.contains(id) {
            return;
        }
        let target = !item.pinned;
        let id_owned = id.to_string();
        self.busy.insert(id_owned.clone());
        self.menu_for = None;
        cx.notify();

        let id_work = id_owned.clone();
        spawn_background(
            cx,
            "xindian-history-patch",
            move || {
                api.update_history(
                    &id_work,
                    &HistoryPatch {
                        title: None,
                        pinned: Some(target),
                    },
                )
            },
            move |this, outcome, cx| {
                this.busy.remove(&id_owned);
                match outcome {
                    Some(Ok(updated)) => {
                        let message = if updated.pinned {
                            "已置顶"
                        } else {
                            "已取消置顶"
                        };
                        this.apply_item(updated);
                        this.set_notice(NoticeTone::Info, message, cx);
                    }
                    Some(Err(message)) => {
                        this.set_notice(NoticeTone::Error, format!("置顶失败：{message}"), cx);
                    }
                    None => {
                        this.set_notice(NoticeTone::Error, "置顶失败：后台任务意外中断", cx);
                    }
                }
                cx.notify();
            },
        );
    }

    fn start_rename(&mut self, id: &str, window: &mut Window, cx: &mut Context<Self>) {
        let Some(item) = self.items.iter().find(|item| item.id == id).cloned() else {
            return;
        };
        let initial = rename_initial_text(&item);
        self.menu_for = None;
        self.confirm_clear = false;
        let input = cx.new(|cx| InputState::new(window, cx).default_value(initial));
        input.update(cx, |state, cx| {
            state.focus(window, cx);
            state.select_all(window, cx);
        });
        let sub = cx.subscribe_in(
            &input,
            window,
            |this, entity, event: &InputEvent, window, cx| match event {
                InputEvent::PressEnter { .. } | InputEvent::Blur => {
                    this.commit_rename(entity, window, cx);
                }
                _ => {}
            },
        );
        self.editing = Some(RenameEdit {
            id: id.to_string(),
            input,
        });
        self.rename_sub = Some(sub);
        cx.notify();
    }

    fn cancel_rename(&mut self, cx: &mut Context<Self>) {
        if self.editing.take().is_some() {
            cx.notify();
        }
    }

    fn commit_rename(
        &mut self,
        entity: &Entity<InputState>,
        _window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        let Some(edit) = &self.editing else {
            return;
        };
        if edit.input.entity_id() != entity.entity_id() {
            return;
        }
        let raw = entity.read(cx).value().to_string();
        let Some(edit) = self.editing.take() else {
            return;
        };

        let title = normalize_title(&raw);
        let Some(item) = self.items.iter().find(|item| item.id == edit.id) else {
            cx.notify();
            return;
        };
        if item.title == title {
            // Nothing changed (or the blank input reverts to the original question).
            cx.notify();
            return;
        }
        let Some(api) = self.api.clone() else {
            self.set_notice(NoticeTone::Error, "本地服务未连接，无法重命名", cx);
            return;
        };
        if self.busy.contains(&edit.id) {
            cx.notify();
            return;
        }
        let id_owned = edit.id.clone();
        self.busy.insert(id_owned.clone());
        cx.notify();

        let id_work = id_owned.clone();
        spawn_background(
            cx,
            "xindian-history-rename",
            move || {
                api.update_history(
                    &id_work,
                    &HistoryPatch {
                        title: Some(title),
                        pinned: None,
                    },
                )
            },
            move |this, outcome, cx| {
                this.busy.remove(&id_owned);
                match outcome {
                    Some(Ok(updated)) => this.apply_item(updated),
                    Some(Err(message)) => {
                        this.set_notice(NoticeTone::Error, format!("重命名失败：{message}"), cx);
                    }
                    None => {
                        this.set_notice(NoticeTone::Error, "重命名失败：后台任务意外中断", cx);
                    }
                }
                cx.notify();
            },
        );
    }

    fn delete_item(&mut self, id: &str, cx: &mut Context<Self>) {
        let Some(api) = self.api.clone() else {
            self.set_notice(NoticeTone::Error, "本地服务未连接，无法删除", cx);
            return;
        };
        if self.busy.contains(id) {
            return;
        }
        let id_owned = id.to_string();
        self.busy.insert(id_owned.clone());
        self.menu_for = None;
        self.confirm_clear = false;
        cx.notify();

        let id_work = id_owned.clone();
        spawn_background(
            cx,
            "xindian-history-delete",
            move || api.delete_history(&id_work),
            move |this, outcome, cx| {
                this.busy.remove(&id_owned);
                match outcome {
                    Some(Ok(())) => {
                        this.items.retain(|item| item.id != id_owned);
                        if this
                            .editing
                            .as_ref()
                            .is_some_and(|edit| edit.id == id_owned)
                        {
                            this.editing = None;
                        }
                        this.set_notice(NoticeTone::Info, "已删除", cx);
                    }
                    Some(Err(message)) => {
                        this.set_notice(NoticeTone::Error, format!("删除失败：{message}"), cx);
                    }
                    None => {
                        this.set_notice(NoticeTone::Error, "删除失败：后台任务意外中断", cx);
                    }
                }
                cx.notify();
            },
        );
    }

    fn request_clear(&mut self, cx: &mut Context<Self>) {
        if self.items.is_empty() || self.clearing {
            return;
        }
        self.confirm_clear = true;
        self.menu_for = None;
        cx.notify();
    }

    fn cancel_clear(&mut self, cx: &mut Context<Self>) {
        if self.confirm_clear {
            self.confirm_clear = false;
            cx.notify();
        }
    }

    fn confirm_clear(&mut self, cx: &mut Context<Self>) {
        let Some(api) = self.api.clone() else {
            self.confirm_clear = false;
            self.set_notice(NoticeTone::Error, "本地服务未连接，无法清空", cx);
            return;
        };
        if self.clearing {
            return;
        }
        self.clearing = true;
        self.confirm_clear = false;
        cx.notify();

        spawn_background(
            cx,
            "xindian-history-clear",
            move || api.clear_history(),
            |this, outcome, cx| {
                this.clearing = false;
                match outcome {
                    Some(Ok(())) => {
                        this.items.clear();
                        this.editing = None;
                        this.menu_for = None;
                        this.busy.clear();
                        this.set_notice(NoticeTone::Info, "已清空最近问答", cx);
                    }
                    Some(Err(message)) => {
                        this.set_notice(NoticeTone::Error, format!("清空失败：{message}"), cx);
                    }
                    None => {
                        this.set_notice(NoticeTone::Error, "清空失败：后台任务意外中断", cx);
                    }
                }
                cx.notify();
            },
        );
    }

    fn apply_item(&mut self, updated: HistoryItem) {
        if let Some(slot) = self.items.iter_mut().find(|item| item.id == updated.id) {
            *slot = updated;
        }
    }

    // -- inputs -------------------------------------------------------------

    /// Lazily create the search input (needs a window) and subscribe to its
    /// change events. Called from `render`, so the entity is created once.
    fn ensure_search_input(
        &mut self,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Entity<InputState> {
        if let Some(input) = &self.search_input {
            return input.clone();
        }
        let input = cx.new(|cx| InputState::new(window, cx).placeholder("搜索最近问答…"));
        let sub = cx.subscribe(&input, |this, entity, event: &InputEvent, cx| {
            if matches!(event, InputEvent::Change) {
                this.query = entity.read(cx).value().to_string();
                cx.notify();
            }
        });
        self.search_input = Some(input.clone());
        self.search_sub = Some(sub);
        input
    }

    // -- rendering ----------------------------------------------------------

    fn render_row(
        &self,
        item: &HistoryItem,
        p: &PaperPalette,
        cx: &mut Context<Self>,
    ) -> AnyElement {
        let id = item.id.clone();
        let is_editing = self.editing.as_ref().is_some_and(|edit| edit.id == item.id);
        if is_editing {
            let Some(edit) = &self.editing else {
                return div().into_any_element();
            };
            let input = edit.input.clone();
            return v_flex()
                .id(SharedString::from(format!(
                    "history-rename-row-{}",
                    item.id
                )))
                .w_full()
                .px_2()
                .py_1()
                .on_action(cx.listener(|this, _: &Escape, _window, cx| this.cancel_rename(cx)))
                .child(
                    Input::new(&input)
                        .id("history-rename-input")
                        .aria_label("重命名这条记录")
                        .small()
                        .w_full(),
                )
                .into_any_element();
        }

        let busy = self.busy.contains(&item.id);
        let pinned = item.pinned;
        let menu_open = self.menu_for.as_deref() == Some(item.id.as_str());
        let title = item.display_title().to_string();
        let meta = meta_line(item);
        let hover = p.hover;
        let row_bg = if menu_open { p.hover } else { p.sidebar };

        let mut row = v_flex()
            .id(SharedString::from(format!("history-row-{}", item.id)))
            .w_full()
            .rounded(px(8.))
            .bg(row_bg);

        let main_id = id.clone();
        let main = h_flex()
            .id(SharedString::from(format!("history-item-{}", id)))
            .role(Role::Button)
            .aria_label(title.clone())
            .test_support()
            .flex_1()
            .min_w_0()
            .px_3()
            .py_2()
            .gap_2()
            .items_start()
            .rounded(px(8.))
            .cursor_pointer()
            .hover(move |style| style.bg(hover))
            .when(pinned, |el| {
                el.child(
                    div().mt(px(2.)).flex_shrink_0().child(
                        Icon::new(IconName::StarFill)
                            .size(px(12.))
                            .text_color(p.accent),
                    ),
                )
            })
            .child(
                v_flex()
                    .flex_1()
                    .min_w_0()
                    .gap_0p5()
                    .child(
                        div()
                            .text_sm()
                            .font_medium()
                            .text_color(p.ink)
                            .whitespace_nowrap()
                            .overflow_hidden()
                            .text_ellipsis()
                            .child(title.clone())
                            .test_text(title.clone()),
                    )
                    .when(!meta.is_empty(), |el| {
                        el.child(
                            div()
                                .text_xs()
                                .text_color(p.ink_3)
                                .whitespace_nowrap()
                                .overflow_hidden()
                                .text_ellipsis()
                                .child(meta.clone())
                                .test_text(meta.clone()),
                        )
                    }),
            )
            .on_click(cx.listener(move |this, _: &ClickEvent, window, cx| {
                this.open_item(&main_id, window, cx)
            }));

        let more_id = id.clone();
        let more =
            Button::new(SharedString::from(format!("history-more-{}", id)))
                .ghost()
                .compact()
                .icon(IconName::Ellipsis)
                .accessibility_label(format!("更多操作：{title}"))
                .tooltip("置顶 / 重命名 / 删除")
                .disabled(busy)
                .on_click(cx.listener(move |this, _: &ClickEvent, _window, cx| {
                    this.toggle_menu(&more_id, cx)
                }));

        row = row.child(
            h_flex()
                .w_full()
                .items_center()
                .child(main)
                .child(div().pr_1().child(more)),
        );

        if menu_open {
            let pin_id = id.clone();
            let rename_id = id.clone();
            let delete_id = id.clone();
            row = row.child(
                h_flex()
                    .px_3()
                    .pb_2()
                    .gap_1()
                    .child(
                        Button::new(SharedString::from(format!("history-pin-{}", id)))
                            .ghost()
                            .small()
                            .label(if pinned { "取消置顶" } else { "置顶" })
                            .disabled(busy)
                            .on_click(cx.listener(move |this, _: &ClickEvent, window, cx| {
                                this.toggle_pin(&pin_id, window, cx)
                            })),
                    )
                    .child(
                        Button::new(SharedString::from(format!("history-rename-{}", id)))
                            .ghost()
                            .small()
                            .label("重命名")
                            .disabled(busy)
                            .on_click(cx.listener(move |this, _: &ClickEvent, window, cx| {
                                this.start_rename(&rename_id, window, cx)
                            })),
                    )
                    .child(
                        Button::new(SharedString::from(format!("history-delete-{}", id)))
                            .ghost()
                            .small()
                            .label("删除")
                            .disabled(busy)
                            .on_click(cx.listener(move |this, _: &ClickEvent, _window, cx| {
                                this.delete_item(&delete_id, cx)
                            })),
                    ),
            );
        }

        row.into_any_element()
    }

    fn render_notice(&self, p: &PaperPalette) -> Option<AnyElement> {
        let notice = self.notice.as_ref()?;
        let (bg, fg) = match notice.tone {
            NoticeTone::Info => (p.surface_2, p.ink_2),
            NoticeTone::Error => (p.red_soft, p.red),
        };
        Some(
            div()
                .id("history-notice")
                .role(Role::Label)
                .aria_label(notice.text.clone())
                .test_support()
                .mx_3()
                .mb_2()
                .px_3()
                .py_2()
                .rounded(px(8.))
                .bg(bg)
                .text_xs()
                .text_color(fg)
                .child(notice.text.clone())
                .test_text(notice.text.clone())
                .into_any_element(),
        )
    }
}

fn hint_box(id: &'static str, text: impl Into<SharedString>, p: &PaperPalette) -> AnyElement {
    let text = text.into();
    div()
        .id(id)
        .role(Role::Label)
        .aria_label(text.clone())
        .test_support()
        .px_4()
        .py_3()
        .text_sm()
        .text_color(p.ink_3)
        .child(text.clone())
        .test_text(text)
        .into_any_element()
}

impl Render for HistoryPanel {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let p = theme::palette(theme::current_appearance(cx));
        let search_input = self.ensure_search_input(window, cx);

        let total = self.items.len();
        let visible = visible_items(&self.items, &self.query);

        let header = h_flex()
            .px_4()
            .pb_2()
            .items_center()
            .justify_between()
            .child(
                div()
                    .id("history-title")
                    .role(Role::Label)
                    .aria_label("最近问答")
                    .test_support()
                    .text_xs()
                    .font_medium()
                    .text_color(p.ink_3)
                    .child("最近问答")
                    .test_text("最近问答"),
            )
            .child(
                Button::new("history-clear")
                    .ghost()
                    .compact()
                    .label("清空")
                    .tooltip("清空最近问答")
                    .disabled(total == 0 || self.clearing)
                    .on_click(
                        cx.listener(|this, _: &ClickEvent, _window, cx| this.request_clear(cx)),
                    ),
            );

        let search = div().px_3().pb_2().child(
            Input::new(&search_input)
                .id("history-search")
                .aria_label("搜索最近问答")
                .cleanable(true)
                .small()
                .w_full(),
        );

        let confirm_bar = self.confirm_clear.then(|| {
            h_flex()
                .mx_3()
                .mb_2()
                .px_3()
                .py_2()
                .rounded(px(8.))
                .bg(p.amber_soft)
                .gap_2()
                .items_center()
                .child(
                    div()
                        .id("history-clear-prompt")
                        .role(Role::Label)
                        .aria_label("确认清空全部最近问答")
                        .test_support()
                        .flex_1()
                        .text_xs()
                        .text_color(p.amber)
                        .child(format!("清空全部 {total} 条记录？"))
                        .test_text(format!("清空全部 {total} 条记录？")),
                )
                .child(
                    Button::new("history-clear-confirm")
                        .danger()
                        .small()
                        .label("确认清空")
                        .disabled(self.clearing)
                        .on_click(
                            cx.listener(|this, _: &ClickEvent, _window, cx| this.confirm_clear(cx)),
                        ),
                )
                .child(
                    Button::new("history-clear-cancel")
                        .ghost()
                        .small()
                        .label("取消")
                        .on_click(
                            cx.listener(|this, _: &ClickEvent, _window, cx| this.cancel_clear(cx)),
                        ),
                )
        });

        let body: AnyElement =
            if self.api.is_none() && !self.loaded {
                hint_box("history-empty", "正在连接本地服务…", &p)
            } else if self.loading && !self.loaded {
                hint_box("history-empty", "正在读取最近问答…", &p)
            } else if let Some(error) = &self.load_error {
                let message = format!("加载失败：{error}");
                v_flex()
                    .id("history-error")
                    .px_4()
                    .py_3()
                    .gap_2()
                    .items_start()
                    .child(
                        div()
                            .id("history-error-text")
                            .role(Role::Label)
                            .aria_label(message.clone())
                            .test_support()
                            .text_xs()
                            .text_color(p.red)
                            .child(message.clone())
                            .test_text(message),
                    )
                    .child(Button::new("history-retry").small().label("重试").on_click(
                        cx.listener(|this, _: &ClickEvent, _window, cx| this.refresh(cx)),
                    ))
                    .into_any_element()
            } else if total == 0 {
                hint_box("history-empty", "还没有提问记录", &p)
            } else if visible.is_empty() {
                hint_box("history-empty", "没有匹配的记录", &p)
            } else {
                v_flex()
                    .id("history-list")
                    .flex_1()
                    .min_h_0()
                    .w_full()
                    .overflow_y_scroll()
                    .track_scroll(&self.list_scroll)
                    .child(
                        // `flex_none` keeps rows at their natural height so long
                        // lists overflow and scroll instead of being squeezed.
                        v_flex()
                            .flex_none()
                            .w_full()
                            .px_1()
                            .pb_2()
                            .gap_0p5()
                            .children(visible.iter().map(|item| self.render_row(item, &p, cx))),
                    )
                    .into_any_element()
            };

        let list_wrap = v_flex()
            .id("history-body")
            .flex_1()
            .min_h_0()
            .w_full()
            .child(body);

        v_flex()
            .size_full()
            .min_h_0()
            .child(header)
            .child(search)
            .when_some(confirm_bar, |el, bar| el.child(bar))
            .when_some(self.render_notice(&p), |el, notice| el.child(notice))
            .child(list_wrap)
    }
}

// ---------------------------------------------------------------------------
// Background work helper
// ---------------------------------------------------------------------------

/// Run `work` on a named worker thread and deliver its outcome to `on_done`
/// on the UI thread. The UI thread only polls a channel with a short timer, so
/// a slow or hung request never blocks rendering.
fn spawn_background<T, F, D>(
    cx: &mut Context<HistoryPanel>,
    thread_name: &'static str,
    work: F,
    on_done: D,
) where
    T: Send + 'static,
    F: FnOnce() -> Result<T, crate::api::ApiError> + Send + 'static,
    D: FnOnce(&mut HistoryPanel, Option<Result<T, String>>, &mut Context<HistoryPanel>) + 'static,
{
    let (tx, rx) = mpsc::channel::<Result<T, String>>();
    let fallback = tx.clone();
    let spawned = std::thread::Builder::new()
        .name(thread_name.to_string())
        .spawn(move || {
            let _ = tx.send(work().map_err(|err| err.user_message()));
        });
    if let Err(err) = spawned {
        let _ = fallback.send(Err(format!("无法启动后台线程：{err}")));
    }
    cx.spawn(async move |this, cx| {
        let outcome = loop {
            match rx.try_recv() {
                Ok(value) => break Some(value),
                Err(TryRecvError::Empty) => {
                    cx.background_executor().timer(POLL_INTERVAL).await;
                }
                Err(TryRecvError::Disconnected) => break None,
            }
        };
        let _ = this.update(cx, |this, cx| on_done(this, outcome, cx));
    })
    .detach();
}

#[cfg(test)]
mod tests {
    use super::*;

    fn item(id: &str, title: &str, question: &str, pinned: bool) -> HistoryItem {
        HistoryItem {
            id: id.to_string(),
            saved_at: "2026-12-31T08:30:15+00:00".to_string(),
            question: question.to_string(),
            title: title.to_string(),
            pinned,
            result: crate::api::AskResult::default(),
        }
    }

    #[test]
    fn normalize_title_trims_and_truncates_by_char() {
        assert_eq!(normalize_title("  标题  "), "标题");
        assert_eq!(normalize_title("   "), "");
        let long: String = "电".repeat(100);
        let normalized = normalize_title(&long);
        assert_eq!(normalized.chars().count(), MAX_TITLE_CHARS);
        assert!(normalized.chars().all(|ch| ch == '电'));
        // Truncation happens by characters, not bytes (emoji are single chars).
        let emoji: String = "😀".repeat(90);
        assert_eq!(normalize_title(&emoji).chars().count(), MAX_TITLE_CHARS);
    }

    #[test]
    fn rename_initial_text_prefers_title_then_question() {
        let renamed = item("1", "自定义标题", "原始问题", false);
        assert_eq!(rename_initial_text(&renamed), "自定义标题");
        let plain = item("2", "  ", "原始问题", false);
        assert_eq!(rename_initial_text(&plain), "原始问题");
    }

    #[test]
    fn visible_items_sorts_pinned_first_and_keeps_relative_order() {
        let items = vec![
            item("a", "", "问题 A", false),
            item("b", "", "问题 B", true),
            item("c", "", "问题 C", false),
            item("d", "", "问题 D", true),
        ];
        let ids: Vec<&str> = visible_items(&items, "")
            .into_iter()
            .map(|entry| entry.id.as_str())
            .collect();
        assert_eq!(ids, vec!["b", "d", "a", "c"]);
    }

    #[test]
    fn visible_items_filters_title_and_question_case_insensitively() {
        let items = vec![
            item("a", "STM32WB HSE", "问题 A", false),
            item("b", "", "ESP32 的 WiFi 功耗", false),
        ];
        let by_title = visible_items(&items, "  stm32wb ");
        assert_eq!(by_title.len(), 1);
        assert_eq!(by_title[0].id, "a");
        let by_question = visible_items(&items, "wifi");
        assert_eq!(by_question.len(), 1);
        assert_eq!(by_question[0].id, "b");
        assert!(visible_items(&items, "不存在的关键词").is_empty());
    }

    #[test]
    fn format_saved_at_is_compact_and_tolerates_empty() {
        assert_eq!(
            format_saved_at("2026-12-31T08:30:15+00:00"),
            "2026-12-31 08:30"
        );
        assert_eq!(format_saved_at("2026-12-31T08:30:15Z"), "2026-12-31 08:30");
        assert_eq!(format_saved_at("  "), "");
        assert_eq!(format_saved_at("2026-12-31"), "2026-12-31");
    }

    #[test]
    fn meta_line_joins_state_label_and_time() {
        let mut entry = item("a", "", "问题", false);
        assert_eq!(meta_line(&entry), "2026-12-31 08:30");
        entry.result.state_label = "已回答".to_string();
        assert_eq!(meta_line(&entry), "已回答 · 2026-12-31 08:30");
        entry.saved_at.clear();
        assert_eq!(meta_line(&entry), "已回答");
        entry.result.state_label.clear();
        entry.result.state = "answered".to_string();
        assert_eq!(meta_line(&entry), "已回答");
    }
}
