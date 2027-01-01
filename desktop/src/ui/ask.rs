//! 问答视图：欢迎页示例、多行输入框与草稿、线程、SSE 流式阶段与耗时、
//! 取消、`enhance` 预览、证据侧栏与运行诊断。
//!
//! 集成契约（`XindianApp` 侧接线，见各 setter 文档）：
//! - `AskView::new(cx)` 创建，`/api/meta` 就绪时调用 [`AskView::set_meta`]；
//! - 后端就绪后调用 [`AskView::set_api`] 注入 `Arc<ApiClient>`；
//! - [`AskView::set_on_history_changed`] 在实时回答落定后刷新历史列表；
//! - [`AskView::set_on_draft_changed`] 持久化草稿；启动时用
//!   [`AskView::set_draft`] 恢复草稿；
//! - 「新对话」调用 [`AskView::reset_thread`]，打开历史条目调用
//!   [`AskView::open_history_item`]；
//! - 提示词增强快捷键：`cx.bind_keys(crate::ui::enhance::key_bindings())`。
//!
//! 网络读取全部在后台线程 / GPUI 后台执行器上完成，UI 线程只做非阻塞
//! `try_recv` 轮询，不会阻塞渲染。

use std::rc::Rc;
use std::sync::Arc;
use std::sync::mpsc::TryRecvError;
use std::time::{Duration, Instant};

use gpui_kit::assets::IconName;
use gpui_kit::base::TestTextExt as _;
use gpui_kit::component::button::{Button, ButtonVariants as _};
use gpui_kit::component::input::{InputEvent, Textarea, TextareaState};
use gpui_kit::component::{Disableable as _, Icon, Sizable as _, StyledExt as _, h_flex, v_flex};
use gpui_kit::prelude::FluentBuilder as _;
use gpui_kit::{
    AnyElement, App, AppContext as _, ClickEvent, Context, Entity, FocusHandle, Focusable as _,
    InteractiveElement as _, IntoElement, KeyDownEvent, ParentElement as _, Pixels, Render, Role,
    ScrollHandle, SharedString, StatefulInteractiveElement as _, Styled as _, Subscription, Task,
    TestSupportExt as _, Window, div, point, px,
};

use crate::api::models::{AskResult, EnhanceResult, ExampleQuestion, HistoryItem, Meta};
use crate::api::{ApiClient, ApiError, AskEvent, AskStream};
use crate::ui::answer::{self, AnswerCardProps, CitationHandler, LoadingCardProps};
use crate::ui::enhance::{self, EnhancePanelProps, EnhancePrompt, EnhanceState};
use crate::ui::rail::{self, CitationTarget, RailProps, RailState};
use crate::ui::shell::ClickHandler;
use crate::ui::theme::{self, PaperPalette};

const EXAMPLES_DESCRIPTION: &str =
    "在 30 份真实电子元器件数据手册中检索、回答，并为每条结论核对原文引用；证据不足时，明确拒答。";

const COMPOSER_PLACEHOLDER: &str =
    "问一个数据手册问题，例如：STM32WB 的 HSE ESR 最大允许值是多少？";

/// SSE 事件轮询间隔（非阻塞 `try_recv`；同时驱动流式耗时的刷新）。
const STREAM_POLL_INTERVAL: Duration = Duration::from_millis(60);
/// 距底部小于该像素值视为「跟随中」，新内容到达时自动滚动到底部。
const AUTO_SCROLL_THRESHOLD: f32 = 96.0;
/// 输入框最少/最多显示行数（auto_grow）。
const COMPOSER_MIN_ROWS: usize = 2;
const COMPOSER_MAX_ROWS: usize = 8;
/// 停止时若 turn_id 尚未从首个 SSE 事件中获知：最多等待 40 × 50 ms 再取消。
const CANCEL_TURN_ID_WAIT_ATTEMPTS: u32 = 40;
const CANCEL_TURN_ID_POLL_INTERVAL: Duration = Duration::from_millis(50);

const ERROR_NO_API: &str = "无法连接本地服务：请确认芯典后端已启动后重试。";
const ERROR_STREAM_DROPPED: &str = "连接已中断，未收到完整回答，请重试。";

/// 回答落定（实时提问，非历史打开）后触发；由集成层接到历史列表刷新。
pub type HistoryChangedHandler = Rc<dyn Fn(&mut Window, &mut App)>;
/// 草稿变化（用户输入、发送清空、采用/撤销增强等）回调；由集成层写入 Preferences。
pub type DraftChangedHandler = Rc<dyn Fn(&str, &mut Window, &mut App)>;

/// 线程中的一轮问答。
struct Turn {
    question: String,
    /// 后端分配的 turn_id（首个 SSE 事件到达后可得），用于 `/cancel`。
    turn_id: Option<String>,
    loading: bool,
    /// 当前阶段键（`retrieve` / `generate` / `verify` / `done`）。
    phase: Option<String>,
    phase_detail: String,
    phase_started_at: Instant,
    started_at: Instant,
    /// 已收到过的阶段键（按顺序），用于真实阶段步进。
    seen_phases: Vec<String>,
    result: Option<AskResult>,
    error: Option<String>,
    cancelled: bool,
    from_history: bool,
    history_id: Option<String>,
    saved_at: Option<String>,
    trace_open: bool,
    raw_open: bool,
    /// 进行中的 SSE 流句柄（仅当前活动轮次持有）。
    stream: Option<AskStream>,
}

impl Turn {
    fn new(question: String) -> Self {
        let now = Instant::now();
        Self {
            question,
            turn_id: None,
            loading: true,
            phase: None,
            phase_detail: String::new(),
            phase_started_at: now,
            started_at: now,
            seen_phases: Vec::new(),
            result: None,
            error: None,
            cancelled: false,
            from_history: false,
            history_id: None,
            saved_at: None,
            trace_open: false,
            raw_open: false,
            stream: None,
        }
    }
}

/// 问答视图。
pub struct AskView {
    meta: Option<Meta>,
    api: Option<Arc<ApiClient>>,
    turns: Vec<Turn>,
    /// 当前正在流式接收的轮次下标。
    active: Option<usize>,
    poll_task: Option<Task<()>>,
    /// 流代次：每次新流/停止/复位递增，过期轮询任务据此自行退出。
    stream_generation: u64,
    /// 多行输入框状态（惰性创建：`TextareaState::new` 需要 `Window`）。
    composer: Option<Entity<TextareaState>>,
    composer_subscription: Option<Subscription>,
    /// 输入框创建前通过 `set_draft` 预置的草稿。
    pending_draft: String,
    /// 无窗口回调中请求清空输入框；下一帧渲染时应用。
    pending_composer_clear: bool,
    /// 输入区下方的校验/发送错误提示。
    composer_error: Option<String>,
    thread_scroll: ScrollHandle,
    rail: RailState,
    rail_focus: FocusHandle,
    rail_return_focus: Option<FocusHandle>,
    page_task: Option<Task<()>>,
    hit_page_task: Option<Task<()>>,
    enhance: EnhanceState,
    enhance_subscription: Option<Subscription>,
    enhance_task: Option<Task<()>>,
    on_history_changed: Option<HistoryChangedHandler>,
    on_draft_changed: Option<DraftChangedHandler>,
}

impl AskView {
    pub fn new(cx: &mut Context<Self>) -> Self {
        Self {
            meta: None,
            api: None,
            turns: Vec::new(),
            active: None,
            poll_task: None,
            stream_generation: 0,
            composer: None,
            composer_subscription: None,
            pending_draft: String::new(),
            pending_composer_clear: false,
            composer_error: None,
            thread_scroll: ScrollHandle::new(),
            rail: RailState::new(),
            rail_focus: cx.focus_handle(),
            rail_return_focus: None,
            page_task: None,
            hit_page_task: None,
            enhance: EnhanceState::default(),
            enhance_subscription: None,
            enhance_task: None,
            on_history_changed: None,
            on_draft_changed: None,
        }
    }

    // -- 集成接口 -----------------------------------------------------------

    /// 由 `XindianApp` 在 `/api/meta` 加载（或刷新）后调用。
    pub fn set_meta(&mut self, meta: Option<&Meta>, cx: &mut Context<Self>) {
        self.meta = meta.cloned();
        cx.notify();
    }

    /// 示例问题（后端返回的全部；渲染时取前四个）。
    pub fn examples(&self) -> &[ExampleQuestion] {
        self.meta
            .as_ref()
            .map(|meta| meta.examples.as_slice())
            .unwrap_or(&[])
    }

    /// 注入/更新 API 客户端（后端就绪后由 `XindianApp` 调用；失败时传 `None`）。
    pub fn set_api(&mut self, api: Option<Arc<ApiClient>>, cx: &mut Context<Self>) {
        self.api = api;
        cx.notify();
    }

    /// 设置「回答落定后刷新历史」回调（实时提问成功落定时触发；历史打开不触发）。
    pub fn set_on_history_changed(
        &mut self,
        handler: Option<HistoryChangedHandler>,
        _cx: &mut Context<Self>,
    ) {
        self.on_history_changed = handler;
    }

    /// 设置草稿变化回调（用户输入、发送清空、采用/撤销增强时触发）。
    pub fn set_on_draft_changed(
        &mut self,
        handler: Option<DraftChangedHandler>,
        _cx: &mut Context<Self>,
    ) {
        self.on_draft_changed = handler;
    }

    /// 当前是否有一个流式回答在进行中。
    #[allow(dead_code)]
    pub fn is_streaming(&self) -> bool {
        self.active.is_some()
    }

    /// 当前输入框草稿（输入框尚未创建时返回预置草稿）。
    pub fn draft(&self, cx: &App) -> String {
        match &self.composer {
            Some(composer) => composer.read(cx).value().to_string(),
            None => self.pending_draft.clone(),
        }
    }

    /// 程序化写入草稿（如启动时从 Preferences 恢复）；不触发 `on_draft_changed`。
    pub fn set_draft(&mut self, text: &str, window: &mut Window, cx: &mut Context<Self>) {
        if let Some(composer) = &self.composer {
            composer.update(cx, |state, cx| state.set_value(text, window, cx));
        }
        self.pending_draft = text.to_string();
        self.enhance.clear_adopted_if_changed(text);
        self.composer_error = None;
        cx.notify();
    }

    /// 「新对话」复位：取消进行中的流、清空线程与草稿、关闭侧栏与增强预览。
    #[allow(dead_code)]
    pub fn reset_thread(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.cancel_active_silently();
        self.turns.clear();
        self.active = None;
        self.composer_error = None;
        self.close_rail_silently();
        self.enhance.reset();
        self.enhance_subscription = None;
        self.enhance_task = None;
        if let Some(composer) = &self.composer {
            composer.update(cx, |state, cx| state.set_value("", window, cx));
        }
        self.pending_draft.clear();
        self.rail_return_focus = None;
        self.emit_draft_changed("", window, cx);
        cx.notify();
    }

    /// 打开历史条目：取消进行中的流、清空 loading，以 `from_history` 视图
    /// 展示该条目（不触发历史刷新回调）。
    #[allow(dead_code)]
    pub fn open_history_item(
        &mut self,
        item: &HistoryItem,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        self.cancel_active_silently();
        self.turns.clear();
        self.active = None;
        self.composer_error = None;
        self.close_rail_silently();
        self.enhance.reset();
        self.enhance_subscription = None;
        self.enhance_task = None;
        self.composer_error = None;
        let now = Instant::now();
        self.turns.push(Turn {
            question: item.question.clone(),
            turn_id: None,
            loading: false,
            phase: None,
            phase_detail: String::new(),
            phase_started_at: now,
            started_at: now,
            seen_phases: Vec::new(),
            result: Some(item.result.clone()),
            error: None,
            cancelled: false,
            from_history: true,
            history_id: Some(item.id.clone()),
            saved_at: Some(item.saved_at.clone()),
            trace_open: false,
            raw_open: false,
            stream: None,
        });
        if let Some(composer) = &self.composer {
            composer.update(cx, |state, cx| state.set_value("", window, cx));
        }
        self.pending_draft.clear();
        self.rail_return_focus = None;
        self.thread_scroll.set_offset(point(px(0.), px(0.)));
        self.emit_draft_changed("", window, cx);
        cx.notify();
    }

    /// 「新对话」复位（无窗口变体）：用于从 App 回调中调用，输入框清空延迟到下一帧。
    pub fn reset_thread_deferred(&mut self, cx: &mut Context<Self>) {
        self.cancel_active_silently();
        self.turns.clear();
        self.active = None;
        self.composer_error = None;
        self.close_rail_silently();
        self.enhance.reset();
        self.enhance_subscription = None;
        self.enhance_task = None;
        self.pending_draft.clear();
        self.pending_composer_clear = true;
        self.rail_return_focus = None;
        cx.notify();
    }

    /// 打开历史条目（无窗口变体）：用于从 App 回调中调用。
    pub fn open_history_item_deferred(&mut self, item: &HistoryItem, cx: &mut Context<Self>) {
        self.cancel_active_silently();
        self.turns.clear();
        self.active = None;
        self.composer_error = None;
        self.close_rail_silently();
        self.enhance.reset();
        self.enhance_subscription = None;
        self.enhance_task = None;
        let now = Instant::now();
        self.turns.push(Turn {
            question: item.question.clone(),
            turn_id: None,
            loading: false,
            phase: None,
            phase_detail: String::new(),
            phase_started_at: now,
            started_at: now,
            seen_phases: Vec::new(),
            result: Some(item.result.clone()),
            error: None,
            cancelled: false,
            from_history: true,
            history_id: Some(item.id.clone()),
            saved_at: Some(item.saved_at.clone()),
            trace_open: false,
            raw_open: false,
            stream: None,
        });
        self.pending_draft.clear();
        self.pending_composer_clear = true;
        self.rail_return_focus = None;
        self.thread_scroll.set_offset(point(px(0.), px(0.)));
        cx.notify();
    }

    // -- 输入框 -------------------------------------------------------------

    /// 惰性创建多行输入框并订阅其事件（需要 `Window`，因此放在首次渲染）。
    fn ensure_composer(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.composer.is_some() {
            return;
        }
        let initial = self.pending_draft.clone();
        let state = cx.new(|cx| {
            TextareaState::new(window, cx)
                .placeholder(COMPOSER_PLACEHOLDER)
                .auto_grow(COMPOSER_MIN_ROWS, COMPOSER_MAX_ROWS)
                // 多行模式下：Enter 触发 PressEnter（不插入换行），Shift+Enter 插入换行。
                .submit_on_enter(true)
                .default_value(initial)
        });
        let subscription = cx.subscribe_in(
            &state,
            window,
            |this: &mut Self, state, event: &InputEvent, window, cx| match event {
                InputEvent::Change => this.on_composer_changed(state, window, cx),
                InputEvent::PressEnter { shift, .. } => {
                    // 输入法组合期间不发送；Shift+Enter 只换行不发送。
                    if !*shift && !state.read(cx).is_composing() {
                        this.submit_from_composer(window, cx);
                    }
                }
                _ => {}
            },
        );
        self.composer_subscription = Some(subscription);
        self.composer = Some(state);
    }

    fn on_composer_changed(
        &mut self,
        state: &Entity<TextareaState>,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        let value = state.read(cx).value().to_string();
        self.enhance.clear_adopted_if_changed(&value);
        self.composer_error = None;
        self.emit_draft_changed(&value, window, cx);
        cx.notify();
    }

    fn emit_draft_changed(&self, text: &str, window: &mut Window, cx: &mut Context<Self>) {
        if let Some(handler) = self.on_draft_changed.clone() {
            handler(text, window, cx);
        }
    }

    /// 程序化写入输入框（不触发 `InputEvent::Change`，需手动同步状态与回调）。
    fn write_composer(&mut self, text: &str, window: &mut Window, cx: &mut Context<Self>) {
        if let Some(composer) = &self.composer {
            composer.update(cx, |state, cx| state.set_value(text, window, cx));
        }
        self.pending_draft = text.to_string();
        self.enhance.clear_adopted_if_changed(text);
        self.emit_draft_changed(text, window, cx);
    }

    fn focus_composer(&self, window: &mut Window, cx: &mut Context<Self>) {
        if let Some(composer) = &self.composer {
            composer.update(cx, |state, cx| state.focus(window, cx));
        }
    }

    // -- 提问与流式接收 -----------------------------------------------------

    fn submit_from_composer(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.active.is_some() {
            return;
        }
        let question = self.draft(cx);
        self.submit_question(&question, window, cx);
    }

    /// 提交一个问题：校验长度 → 清空输入框与增强状态 → 启动 SSE 流并轮询。
    fn submit_question(&mut self, raw: &str, window: &mut Window, cx: &mut Context<Self>) {
        if self.active.is_some() {
            return;
        }
        let question = raw.trim().to_string();
        if question.is_empty() {
            return;
        }
        if let Some(meta) = &self.meta {
            let max = meta.max_question_chars;
            if max > 0 && question.chars().count() > max {
                self.composer_error = Some(format!("问题过长（最多 {max} 字），请精简后再发送。"));
                cx.notify();
                return;
            }
        }
        self.composer_error = None;

        // 发送后清空输入框，并丢弃增强预览与「撤销采用」。
        self.write_composer("", window, cx);
        if self.enhance.open {
            self.enhance.close_preview();
            self.enhance_subscription = None;
            self.enhance_task = None;
        }
        self.enhance.adopted_undo = None;
        self.enhance.adopted_value = None;

        let Some(api) = self.api.clone() else {
            let mut turn = Turn::new(question);
            turn.loading = false;
            turn.error = Some(ERROR_NO_API.to_string());
            self.turns.push(turn);
            self.thread_scroll.scroll_to_bottom();
            cx.notify();
            return;
        };

        let stream = api.ask_stream(&question);
        let mut turn = Turn::new(question);
        turn.turn_id = stream.turn_id();
        turn.stream = Some(stream);
        self.turns.push(turn);
        self.active = Some(self.turns.len() - 1);
        self.stream_generation += 1;
        self.thread_scroll.scroll_to_bottom();
        self.start_polling(window, cx);
        cx.notify();
    }

    /// 启动前台轮询任务：每隔 [`STREAM_POLL_INTERVAL`] 非阻塞读取一次 SSE 事件。
    fn start_polling(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let generation = self.stream_generation;
        let executor = cx.background_executor().clone();
        let task = cx.spawn_in(window, async move |this, cx| {
            loop {
                executor.timer(STREAM_POLL_INTERVAL).await;
                let keep_going = cx.update(|window, cx| {
                    let Some(view) = this.upgrade() else {
                        return false;
                    };
                    view.update(cx, |this, cx| {
                        if this.stream_generation != generation {
                            return false;
                        }
                        let keep = this.drain_stream(window, cx);
                        if keep && this.active.is_some() {
                            // 刷新流式耗时显示（真实经过时间）。
                            cx.notify();
                        }
                        keep
                    })
                });
                match keep_going {
                    Ok(true) => continue,
                    _ => break,
                }
            }
        });
        self.poll_task = Some(task);
    }

    /// 非阻塞地取出当前流的所有已到达事件并更新对应轮次；返回是否继续轮询。
    fn drain_stream(&mut self, window: &mut Window, cx: &mut Context<Self>) -> bool {
        let Some(index) = self.active else {
            return false;
        };
        if index >= self.turns.len() {
            self.active = None;
            return false;
        }

        let mut events: Vec<AskEvent> = Vec::new();
        let mut disconnected = false;
        let mut learned_turn_id: Option<String> = None;
        if let Some(stream) = self.turns[index].stream.as_ref() {
            learned_turn_id = stream.turn_id();
            loop {
                match stream.try_recv() {
                    Ok(event) => {
                        let terminal = event.is_terminal();
                        events.push(event);
                        if terminal {
                            break;
                        }
                    }
                    Err(TryRecvError::Empty) => break,
                    Err(TryRecvError::Disconnected) => {
                        disconnected = true;
                        break;
                    }
                }
            }
        }

        let mut continue_polling = true;
        let mut history_changed = false;
        {
            let turn = &mut self.turns[index];
            if turn.turn_id.is_none() {
                if let Some(id) = learned_turn_id {
                    if !id.is_empty() {
                        turn.turn_id = Some(id);
                    }
                }
            }
            for event in events {
                match apply_stream_event(turn, event) {
                    StreamStep::Continue => {}
                    StreamStep::Terminal => continue_polling = false,
                    StreamStep::ResultLanded => {
                        history_changed = true;
                        continue_polling = false;
                    }
                }
            }
            if disconnected && turn.loading {
                turn.loading = false;
                turn.phase = None;
                turn.stream = None;
                turn.error = Some(ERROR_STREAM_DROPPED.to_string());
                continue_polling = false;
            }
        }

        if !continue_polling && self.active == Some(index) {
            self.active = None;
        }
        // 新内容到达时：仅当用户仍在底部附近才自动滚动，上滚查看时不打断。
        self.thread_scroll.scroll_to_bottom_if_near();
        cx.notify();
        if history_changed {
            if let Some(handler) = self.on_history_changed.clone() {
                handler(window, cx);
            }
        }
        continue_polling
    }

    /// 停止当前流式回答：本地立即停止接收并显示取消卡，同时在后台线程
    /// 调用 `POST /api/ask/{turn_id}/cancel`。
    fn stop_active(&mut self, _window: &mut Window, cx: &mut Context<Self>) {
        let Some(index) = self.active.take() else {
            return;
        };
        self.stream_generation += 1;
        self.poll_task = None;
        let api = self.api.clone();
        if let Some(turn) = self.turns.get_mut(index) {
            let stream = turn.stream.take();
            let known_id = turn
                .turn_id
                .clone()
                .filter(|id| !id.is_empty())
                .or_else(|| stream.as_ref().and_then(|s| s.turn_id()))
                .filter(|id| !id.is_empty());
            if turn.loading {
                turn.loading = false;
                turn.cancelled = true;
                turn.phase = None;
            }
            if let Some(api) = api {
                if known_id.is_some() || stream.is_some() {
                    cancel_in_background(api, known_id, stream);
                }
            }
        }
        cx.notify();
    }

    /// 取消进行中的流（不发取消卡，供复位/打开历史使用）。
    fn cancel_active_silently(&mut self) {
        self.stream_generation += 1;
        self.poll_task = None;
        if let Some(index) = self.active.take() {
            if let Some(turn) = self.turns.get_mut(index) {
                let stream = turn.stream.take();
                let known_id = turn
                    .turn_id
                    .clone()
                    .filter(|id| !id.is_empty())
                    .or_else(|| stream.as_ref().and_then(|s| s.turn_id()))
                    .filter(|id| !id.is_empty());
                turn.loading = false;
                if let Some(api) = self.api.clone() {
                    if known_id.is_some() || stream.is_some() {
                        cancel_in_background(api, known_id, stream);
                    }
                }
            }
        }
    }

    // -- 回答交互 -----------------------------------------------------------

    fn toggle_trace(&mut self, index: usize, cx: &mut Context<Self>) {
        if let Some(turn) = self.turns.get_mut(index) {
            turn.trace_open = !turn.trace_open;
            cx.notify();
        }
    }

    fn toggle_raw(&mut self, index: usize, cx: &mut Context<Self>) {
        if let Some(turn) = self.turns.get_mut(index) {
            turn.raw_open = !turn.raw_open;
            cx.notify();
        }
    }

    // -- 证据侧栏 -----------------------------------------------------------

    fn remember_rail_focus(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.rail.is_open() {
            return;
        }
        let fallback = self
            .composer
            .as_ref()
            .map(|composer| composer.read(cx).focus_handle(cx));
        self.rail_return_focus = window.focused(cx).or(fallback);
    }

    fn open_citation_for(
        &mut self,
        turn_index: usize,
        citation_index: usize,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        let Some(result) = self
            .turns
            .get(turn_index)
            .and_then(|turn| turn.result.clone())
        else {
            return;
        };
        let Some(citation) = result.citations.get(citation_index) else {
            return;
        };
        let target = CitationTarget::from_citation(citation);
        self.remember_rail_focus(window, cx);
        let seq = self.rail.open_citation(target.clone(), result);
        self.rail_focus.focus(window, cx);
        self.load_rail_page(seq, &target.doc, target.page, &target.quote, window, cx);
        cx.notify();
    }

    fn open_diagnostics_for(
        &mut self,
        turn_index: usize,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        let Some(result) = self
            .turns
            .get(turn_index)
            .and_then(|turn| turn.result.clone())
        else {
            return;
        };
        self.remember_rail_focus(window, cx);
        self.rail.open_diagnostics(result);
        self.page_task = None;
        self.hit_page_task = None;
        self.rail_focus.focus(window, cx);
        cx.notify();
    }

    /// 后台调用 `GET /api/page` 并写回侧栏；过期序号的结果会被丢弃。
    fn load_rail_page(
        &mut self,
        seq: u64,
        doc: &str,
        page: u32,
        quote: &str,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        let Some(api) = self.api.clone() else {
            self.rail.apply_page_result(
                seq,
                Err(ApiError::Protocol(
                    "无法连接本地服务，请确认芯典后端已启动".to_string(),
                )),
            );
            return;
        };
        let doc = doc.to_string();
        let quote = quote.to_string();
        let task = cx.spawn_in(window, async move |this, cx| {
            let result = cx
                .background_spawn(async move { api.page(&doc, page, &quote) })
                .await;
            let _ = cx.update(|_window, cx| {
                let _ = this.update(cx, |this, cx| {
                    if this.rail.apply_page_result(seq, result) {
                        cx.notify();
                    }
                });
            });
        });
        self.page_task = Some(task);
    }

    fn retry_rail_page(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let (Some(target), Some(result)) =
            (self.rail.citation().cloned(), self.rail.result().cloned())
        else {
            return;
        };
        let seq = self.rail.open_citation(target.clone(), result);
        self.load_rail_page(seq, &target.doc, target.page, &target.quote, window, cx);
        cx.notify();
    }

    fn toggle_rail_hit(&mut self, hit_index: usize, window: &mut Window, cx: &mut Context<Self>) {
        let Some((doc, page)) = self.rail.toggle_hit(hit_index) else {
            cx.notify();
            return;
        };
        if self.rail.begin_hit_page_load(&doc, page) {
            let Some(api) = self.api.clone() else {
                let _ = self.rail.apply_hit_page_result(
                    &doc,
                    page,
                    Err(ApiError::Protocol(
                        "无法连接本地服务，请确认芯典后端已启动".to_string(),
                    )),
                );
                cx.notify();
                return;
            };
            let doc_for_task = doc.clone();
            let task = cx.spawn_in(window, async move |this, cx| {
                let result = cx
                    .background_spawn(async move { api.page(&doc_for_task, page, "") })
                    .await;
                let _ = cx.update(|_window, cx| {
                    let _ = this.update(cx, |this, cx| {
                        if this.rail.apply_hit_page_result(&doc, page, result) {
                            cx.notify();
                        }
                    });
                });
            });
            self.hit_page_task = Some(task);
        }
        cx.notify();
    }

    fn close_rail(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if !self.rail.is_open() {
            return;
        }
        self.rail.close();
        self.page_task = None;
        self.hit_page_task = None;
        if let Some(handle) = self.rail_return_focus.take() {
            handle.focus(window, cx);
        }
        cx.notify();
    }

    /// 静默关闭侧栏（复位/打开历史时使用，不做焦点还原）。
    fn close_rail_silently(&mut self) {
        self.rail.close();
        self.page_task = None;
        self.hit_page_task = None;
        self.rail_return_focus = None;
    }

    // -- 提示词增强 ---------------------------------------------------------

    fn on_enhance_action(
        &mut self,
        _: &EnhancePrompt,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        self.trigger_enhance(window, cx);
    }

    fn trigger_enhance(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.request_enhance(false, window, cx);
    }

    /// 触发 `/api/enhance`：`retry` 为真时用原始草稿重新增强并保留旧预览。
    fn request_enhance(&mut self, retry: bool, window: &mut Window, cx: &mut Context<Self>) {
        if self.enhance.loading {
            return;
        }
        let original = if retry && !self.enhance.original.trim().is_empty() {
            self.enhance.original.clone()
        } else {
            self.draft(cx)
        };
        if original.trim().is_empty() {
            self.composer_error = Some("请先输入要增强的问题。".to_string());
            cx.notify();
            return;
        }
        if let Some(meta) = &self.meta {
            let max = meta.max_draft_chars;
            if max > 0 && original.chars().count() > max {
                self.composer_error = Some(format!("草稿过长（最多 {max} 字），请精简后再增强。"));
                cx.notify();
                return;
            }
        }
        let Some(api) = self.api.clone() else {
            self.enhance.open = true;
            self.enhance.loading = false;
            self.enhance.error = Some(ERROR_NO_API.to_string());
            cx.notify();
            return;
        };

        let fresh = !self.enhance.open || !retry;
        if fresh {
            // 新预览：丢弃旧编辑器，等新结果到达后按新文本重建。
            self.enhance.editor = None;
            self.enhance_subscription = None;
        }
        let seq = self.enhance.begin(&original, fresh);
        self.composer_error = None;
        let draft_for_call = original;
        let task = cx.spawn_in(window, async move |this, cx| {
            let result = cx
                .background_spawn(async move { api.enhance(&draft_for_call) })
                .await;
            let _ = cx.update(|window, cx| {
                let _ = this.update(cx, |this, cx| this.finish_enhance(seq, result, window, cx));
            });
        });
        self.enhance_task = Some(task);
        cx.notify();
    }

    fn finish_enhance(
        &mut self,
        seq: u64,
        result: Result<EnhanceResult, ApiError>,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        if !self.enhance.apply_result(seq, result) {
            return;
        }
        if self.enhance.error.is_none() && !self.enhance.enhanced.is_empty() {
            if let Some(editor) = self.enhance.editor.clone() {
                let text = self.enhance.enhanced.clone();
                editor.update(cx, |state, cx| state.set_value(text, window, cx));
            } else {
                self.ensure_enhance_editor(window, cx);
            }
        }
        cx.notify();
    }

    /// 惰性创建预览编辑器（需要 `Window`）；仅在预览已有内容且非加载中时创建。
    fn ensure_enhance_editor(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if !self.enhance.open
            || self.enhance.loading
            || self.enhance.enhanced.trim().is_empty()
            || self.enhance.editor.is_some()
        {
            return;
        }
        let initial = self.enhance.enhanced.clone();
        let state = cx.new(|cx| {
            TextareaState::new(window, cx)
                .auto_grow(3, 8)
                .default_value(initial)
        });
        let subscription = cx.subscribe_in(
            &state,
            window,
            |this: &mut Self, state, event: &InputEvent, _window, cx| {
                if matches!(event, InputEvent::Change) {
                    this.enhance.enhanced = state.read(cx).value().to_string();
                    cx.notify();
                }
            },
        );
        self.enhance_subscription = Some(subscription);
        self.enhance.editor = Some(state);
    }

    fn adopt_enhance(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let Some(text) = self.enhance.adopt() else {
            return;
        };
        self.enhance_subscription = None;
        self.enhance_task = None;
        self.composer_error = None;
        // adopted_value 与写入文本一致，撤销采用保持可用。
        self.write_composer(&text, window, cx);
        self.focus_composer(window, cx);
        cx.notify();
    }

    fn undo_adopt_enhance(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let Some(original) = self.enhance.undo_adopt() else {
            return;
        };
        self.composer_error = None;
        self.write_composer(&original, window, cx);
        self.focus_composer(window, cx);
        cx.notify();
    }

    fn retry_enhance(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.request_enhance(true, window, cx);
    }

    fn discard_enhance(&mut self, cx: &mut Context<Self>) {
        self.enhance.close_preview();
        self.enhance_subscription = None;
        self.enhance_task = None;
        cx.notify();
    }

    // -- 渲染 ---------------------------------------------------------------

    fn render_welcome(&self, cx: &mut Context<Self>, p: &PaperPalette) -> AnyElement {
        let examples: Vec<ExampleQuestion> = self.examples().iter().take(4).cloned().collect();
        let has_examples = !examples.is_empty();

        let rows: Vec<AnyElement> = examples
            .into_iter()
            .enumerate()
            .map(|(index, example)| {
                let question = example.question.clone();
                example_row(
                    index,
                    example,
                    p,
                    cx.listener(move |this: &mut Self, _: &ClickEvent, window, cx| {
                        this.submit_question(&question, window, cx);
                    }),
                )
            })
            .collect();

        v_flex()
            .id("ask-welcome")
            .size_full()
            .items_center()
            .justify_center()
            .px_10()
            .py_8()
            .gap_6()
            .child(
                v_flex()
                    .items_center()
                    .gap_3()
                    .max_w(px(680.))
                    .child(
                        div()
                            .size(px(56.))
                            .flex()
                            .items_center()
                            .justify_center()
                            .rounded(px(18.))
                            .bg(p.accent_soft)
                            .text_color(p.accent)
                            .child(Icon::new(IconName::BookOpen).size(px(26.))),
                    )
                    .child(
                        div()
                            .id("ask-hero-title")
                            .role(Role::Label)
                            .aria_label("问数据手册，答必有据。")
                            .test_support()
                            .text_size(px(30.))
                            .font_bold()
                            .text_color(p.ink)
                            .child("问数据手册，答必有据。")
                            .test_text("问数据手册，答必有据。"),
                    )
                    .child(
                        div()
                            .id("ask-hero-description")
                            .role(Role::Label)
                            .aria_label(EXAMPLES_DESCRIPTION)
                            .test_support()
                            .text_sm()
                            .line_height(px(22.))
                            .text_color(p.ink_2)
                            .child(EXAMPLES_DESCRIPTION)
                            .test_text(EXAMPLES_DESCRIPTION),
                    ),
            )
            .when(has_examples, |this| {
                this.child(
                    v_flex()
                        .w_full()
                        .max_w(px(760.))
                        .gap_2()
                        .child(
                            div()
                                .id("ask-examples-title")
                                .role(Role::Label)
                                .aria_label("试试这些问题")
                                .test_support()
                                .px_1()
                                .text_xs()
                                .font_medium()
                                .text_color(p.ink_3)
                                .child("试试这些问题（点击直接提问）")
                                .test_text("试试这些问题（点击直接提问）"),
                        )
                        .children(rows),
                )
            })
            .into_any_element()
    }

    fn render_thread(&self, cx: &mut Context<Self>, p: &PaperPalette) -> AnyElement {
        let turns: Vec<AnyElement> = (0..self.turns.len())
            .map(|index| self.render_turn(index, cx, p))
            .collect();
        v_flex()
            .id("ask-thread")
            .size_full()
            .overflow_y_scroll()
            .track_scroll(&self.thread_scroll)
            .child(
                h_flex().w_full().justify_center().child(
                    v_flex()
                        .w_full()
                        .max_w(px(860.))
                        .px_6()
                        .py_6()
                        .gap_5()
                        .children(turns),
                ),
            )
            .into_any_element()
    }

    fn render_turn(&self, index: usize, cx: &mut Context<Self>, p: &PaperPalette) -> AnyElement {
        let Some(turn) = self.turns.get(index) else {
            return div().into_any_element();
        };

        let question = turn.question.clone();
        let bubble = h_flex().w_full().justify_end().child(
            div()
                .id(SharedString::from(format!("turn-{index}-question")))
                .role(Role::Label)
                .aria_label(question.clone())
                .test_support()
                .max_w(px(640.))
                .px_4()
                .py_2()
                .rounded(px(14.))
                .bg(p.accent_soft)
                .text_color(p.ink)
                .text_sm()
                .line_height(px(22.))
                .child(question.clone())
                .test_text(question),
        );

        let assistant: AnyElement = if turn.loading {
            let phases = answer::phase_list(self.meta.as_ref());
            let busy = answer::busy_copy(self.meta.as_ref(), turn.phase.as_deref().unwrap_or(""));
            let now = Instant::now();
            answer::render_loading_card(
                LoadingCardProps {
                    index,
                    phases: &phases,
                    phase: turn.phase.as_deref(),
                    seen_phases: &turn.seen_phases,
                    phase_detail: &turn.phase_detail,
                    busy_text: &busy,
                    phase_elapsed_ms: now
                        .saturating_duration_since(turn.phase_started_at)
                        .as_secs_f64()
                        * 1000.0,
                    total_elapsed_ms: now.saturating_duration_since(turn.started_at).as_secs_f64()
                        * 1000.0,
                    turn_id: turn.turn_id.as_deref(),
                },
                p,
            )
        } else if let Some(result) = &turn.result {
            let on_toggle_trace: ClickHandler = Rc::new(cx.listener(
                move |this: &mut Self, _: &ClickEvent, _window, cx| {
                    this.toggle_trace(index, cx);
                },
            ));
            let on_toggle_raw: ClickHandler = Rc::new(cx.listener(
                move |this: &mut Self, _: &ClickEvent, _window, cx| {
                    this.toggle_raw(index, cx);
                },
            ));
            let on_open_diagnostics: ClickHandler = Rc::new(cx.listener(
                move |this: &mut Self, _: &ClickEvent, window, cx| {
                    this.open_diagnostics_for(index, window, cx);
                },
            ));
            let on_open_citation: CitationHandler = {
                let weak = cx.entity().downgrade();
                Rc::new(move |citation_index, _ev, window, cx| {
                    let _ = weak.update(cx, |this, cx| {
                        this.open_citation_for(index, citation_index, window, cx);
                    });
                })
            };
            answer::render_answer_card(
                AnswerCardProps {
                    index,
                    result,
                    meta: self.meta.as_ref(),
                    trace_open: turn.trace_open,
                    raw_open: turn.raw_open,
                    history_id: turn.history_id.as_deref(),
                    saved_at: turn.saved_at.as_deref(),
                    from_history: turn.from_history,
                    on_toggle_trace,
                    on_toggle_raw,
                    on_open_citation,
                    on_open_diagnostics,
                },
                p,
            )
        } else if let Some(error) = &turn.error {
            answer::render_error_card(index, error, p)
        } else {
            answer::render_cancelled_card(index, p)
        };

        v_flex()
            .w_full()
            .gap_2()
            .child(bubble)
            .child(assistant)
            .into_any_element()
    }

    fn render_composer(&self, cx: &mut Context<Self>, p: &PaperPalette) -> AnyElement {
        let draft = self.draft(cx);
        let draft_empty = draft.trim().is_empty();
        let streaming = self.active.is_some();
        let enhancing = self.enhance.loading;

        let send_click: ClickHandler =
            Rc::new(cx.listener(|this: &mut Self, _: &ClickEvent, window, cx| {
                this.submit_from_composer(window, cx);
            }));
        let stop_click: ClickHandler =
            Rc::new(cx.listener(|this: &mut Self, _: &ClickEvent, window, cx| {
                this.stop_active(window, cx);
            }));
        let enhance_click: ClickHandler =
            Rc::new(cx.listener(|this: &mut Self, _: &ClickEvent, window, cx| {
                this.trigger_enhance(window, cx);
            }));
        let adopt_click: ClickHandler =
            Rc::new(cx.listener(|this: &mut Self, _: &ClickEvent, window, cx| {
                this.adopt_enhance(window, cx);
            }));
        let retry_click: ClickHandler =
            Rc::new(cx.listener(|this: &mut Self, _: &ClickEvent, window, cx| {
                this.retry_enhance(window, cx);
            }));
        let discard_click: ClickHandler =
            Rc::new(cx.listener(|this: &mut Self, _: &ClickEvent, _window, cx| {
                this.discard_enhance(cx);
            }));
        let undo_click: ClickHandler =
            Rc::new(cx.listener(|this: &mut Self, _: &ClickEvent, window, cx| {
                this.undo_adopt_enhance(window, cx);
            }));

        let column = v_flex()
            .w_full()
            .flex_shrink_0()
            .items_center()
            .px_6()
            .pt_2()
            .pb_5()
            .child(
                v_flex()
                    .w_full()
                    .max_w(px(860.))
                    .gap_2()
                    .when(self.enhance.open, |this| {
                        this.child(enhance::render_enhance_panel(
                            EnhancePanelProps {
                                state: &self.enhance,
                                editor: self.enhance.editor.as_ref(),
                                on_adopt: adopt_click,
                                on_retry: retry_click,
                                on_discard: discard_click,
                            },
                            p,
                        ))
                    })
                    .when(self.enhance.can_undo_adopt(), |this| {
                        this.child(
                            h_flex()
                                .id("enhance-adopted-bar")
                                .role(Role::Status)
                                .aria_label("已采用增强的问题")
                                .test_support()
                                .w_full()
                                .items_center()
                                .justify_between()
                                .gap_2()
                                .px_3()
                                .py_2()
                                .rounded(px(10.))
                                .bg(p.accent_soft)
                                .child(
                                    div()
                                        .text_xs()
                                        .text_color(p.accent_ink)
                                        .child("已采用增强的问题")
                                        .test_text("已采用增强的问题"),
                                )
                                .child(
                                    Button::new("enhance-undo-adopt")
                                        .ghost()
                                        .small()
                                        .icon(IconName::Undo2)
                                        .label("撤销采用")
                                        .accessibility_label("撤销采用")
                                        .on_click(move |ev, window, cx| undo_click(ev, window, cx)),
                                ),
                        )
                    })
                    .when_some(self.composer_error.clone(), |this, message| {
                        this.child(
                            h_flex()
                                .id("ask-composer-error")
                                .role(Role::Alert)
                                .aria_label(message.clone())
                                .test_support()
                                .w_full()
                                .items_center()
                                .gap_2()
                                .px_3()
                                .py_2()
                                .rounded(px(10.))
                                .bg(p.red_soft)
                                .child(
                                    Icon::new(IconName::CircleAlert)
                                        .size(px(14.))
                                        .text_color(p.red),
                                )
                                .child(
                                    div()
                                        .text_xs()
                                        .text_color(p.red)
                                        .child(message.clone())
                                        .test_text(message),
                                ),
                        )
                    }),
            )
            .child(
                v_flex()
                    .id("ask-composer")
                    .w_full()
                    .max_w(px(860.))
                    .gap_2()
                    .px_4()
                    .pt_3()
                    .pb_3()
                    .rounded(px(16.))
                    .bg(p.surface)
                    .border_1()
                    .border_color(p.line)
                    .when_some(self.composer.as_ref(), |this, state| {
                        this.child(
                            Textarea::new(state)
                                .w_full()
                                .aria_label(COMPOSER_PLACEHOLDER)
                                .accessibility_id("ask-input"),
                        )
                    })
                    .child(
                        h_flex()
                            .w_full()
                            .items_center()
                            .justify_between()
                            .gap_2()
                            .child(
                                h_flex()
                                    .items_center()
                                    .gap_2()
                                    .child(
                                        Button::new("ask-enhance")
                                            .ghost()
                                            .small()
                                            .icon(IconName::Sparkles)
                                            .label("增强提问")
                                            .tooltip("提示词增强（Ctrl/⌘ + E）")
                                            .accessibility_label("增强提问")
                                            .disabled(draft_empty || enhancing || streaming)
                                            .on_click(move |ev, window, cx| {
                                                enhance_click(ev, window, cx)
                                            }),
                                    )
                                    .child(
                                        div()
                                            .id("ask-composer-hint")
                                            .role(Role::Label)
                                            .aria_label("Enter 发送 · Shift+Enter 换行")
                                            .test_support()
                                            .text_xs()
                                            .text_color(p.ink_3)
                                            .child("Enter 发送 · Shift+Enter 换行")
                                            .test_text("Enter 发送 · Shift+Enter 换行"),
                                    ),
                            )
                            .child(
                                h_flex()
                                    .items_center()
                                    .gap_2()
                                    .when(streaming, |this| {
                                        this.child(
                                            Button::new("ask-stop")
                                                .danger()
                                                .small()
                                                .icon(IconName::CircleStop)
                                                .label("停止")
                                                .tooltip("停止生成")
                                                .accessibility_label("停止生成")
                                                .on_click(move |ev, window, cx| {
                                                    stop_click(ev, window, cx)
                                                }),
                                        )
                                    })
                                    .when(!streaming, |this| {
                                        this.child(
                                            Button::new("ask-send")
                                                .primary()
                                                .icon(IconName::ArrowUp)
                                                .label("发送")
                                                .tooltip("发送（Enter）")
                                                .accessibility_label("发送问题")
                                                .disabled(draft_empty)
                                                .on_click(move |ev, window, cx| {
                                                    send_click(ev, window, cx)
                                                }),
                                        )
                                    }),
                            ),
                    ),
            );
        column.into_any_element()
    }

    fn render_rail(&self, cx: &mut Context<Self>, p: &PaperPalette) -> AnyElement {
        let model_fallback = self
            .meta
            .as_ref()
            .map(|meta| meta.model.clone())
            .unwrap_or_default();
        let on_close: ClickHandler =
            Rc::new(cx.listener(|this: &mut Self, _: &ClickEvent, window, cx| {
                this.close_rail(window, cx);
            }));
        let on_retry: ClickHandler =
            Rc::new(cx.listener(|this: &mut Self, _: &ClickEvent, window, cx| {
                this.retry_rail_page(window, cx);
            }));
        let on_toggle_hit: rail::HitHandler = {
            let weak = cx.entity().downgrade();
            Rc::new(move |hit_index, _ev, window, cx| {
                let _ = weak.update(cx, |this, cx| {
                    this.toggle_rail_hit(hit_index, window, cx);
                });
            })
        };
        let on_key_down = cx.listener(|this: &mut Self, ev: &KeyDownEvent, window, cx| {
            if ev.keystroke.key == "escape" {
                this.close_rail(window, cx);
            }
        });
        rail::render_rail(
            RailProps {
                state: &self.rail,
                model_fallback: &model_fallback,
                on_close,
                on_retry,
                on_toggle_hit,
            },
            &self.rail_focus,
            on_key_down,
            p,
        )
    }
}

impl Render for AskView {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        self.ensure_composer(window, cx);
        if self.pending_composer_clear {
            self.pending_composer_clear = false;
            if let Some(composer) = &self.composer {
                composer.update(cx, |state, cx| state.set_value("", window, cx));
            }
            self.pending_draft.clear();
            self.emit_draft_changed("", window, cx);
        }
        self.ensure_enhance_editor(window, cx);
        let p = theme::palette(theme::current_appearance(cx));

        let body = if self.turns.is_empty() {
            self.render_welcome(cx, &p)
        } else {
            self.render_thread(cx, &p)
        };
        let composer = self.render_composer(cx, &p);
        let main = v_flex()
            .flex_1()
            .min_w_0()
            .h_full()
            .child(div().flex_1().min_h_0().w_full().child(body))
            .child(composer);
        let rail_panel = if self.rail.is_open() {
            Some(self.render_rail(cx, &p))
        } else {
            None
        };

        v_flex()
            .id("ask-root")
            .key_context(enhance::KEY_CONTEXT)
            .on_action(cx.listener(Self::on_enhance_action))
            .size_full()
            .child(
                h_flex()
                    .flex_1()
                    .min_h_0()
                    .w_full()
                    .child(main)
                    .when_some(rail_panel, |this, rail| this.child(rail)),
            )
    }
}

/// 示例问题卡片：整行可点击，点击直接提问。
fn example_row(
    index: usize,
    example: ExampleQuestion,
    p: &PaperPalette,
    on_click: impl Fn(&ClickEvent, &mut Window, &mut App) + 'static,
) -> AnyElement {
    let question = example.question.clone();
    let hover_bg = p.hover;
    let border = p.line;
    h_flex()
        .id(SharedString::from(format!("ask-example-{index}")))
        .role(Role::Button)
        .aria_label(format!("示例问题：{}", example.question))
        .test_support()
        .w_full()
        .items_center()
        .gap_3()
        .px_3()
        .py_2()
        .rounded(px(10.))
        .bg(p.surface)
        .border_1()
        .border_color(border)
        .cursor_pointer()
        .hover(move |style| style.bg(hover_bg))
        .child(
            div()
                .id(SharedString::from(format!("ask-example-{index}-type")))
                .role(Role::Label)
                .aria_label(example.type_label.clone())
                .test_support()
                .flex_shrink_0()
                .rounded(px(6.))
                .bg(p.accent_soft)
                .px_2()
                .py_1()
                .text_xs()
                .text_color(p.accent_ink)
                .child(example.type_label.clone())
                .test_text(example.type_label),
        )
        .child(
            div()
                .id(SharedString::from(format!("ask-example-{index}-question")))
                .role(Role::Label)
                .aria_label(question.clone())
                .test_support()
                .min_w_0()
                .flex_1()
                .text_sm()
                .text_color(p.ink_2)
                .child(question.clone())
                .test_text(question),
        )
        .child(
            Icon::new(IconName::ArrowUp)
                .size(px(14.))
                .text_color(p.ink_3),
        )
        .on_click(on_click)
        .into_any_element()
}

// ---------------------------------------------------------------------------
// 辅助函数
// ---------------------------------------------------------------------------

/// 处理单个 SSE 事件后对轮询的影响。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum StreamStep {
    /// 继续轮询。
    Continue,
    /// 轮次已终结（result / error / cancelled / 传输错误 / 流关闭）。
    Terminal,
    /// 实时回答落定（非历史轮次）：停止轮询并通知集成层刷新历史。
    ResultLanded,
}

/// 把一个 [`AskEvent`] 应用到轮次状态上（纯状态机，不涉及 UI）。
fn apply_stream_event(turn: &mut Turn, event: AskEvent) -> StreamStep {
    match event {
        AskEvent::Phase {
            turn_id,
            phase,
            detail,
            ..
        } => {
            if !turn_id.is_empty() {
                turn.turn_id = Some(turn_id);
            }
            if turn.phase.as_deref() != Some(phase.as_str()) {
                turn.phase_started_at = Instant::now();
            }
            if !turn.seen_phases.iter().any(|seen| seen == &phase) {
                turn.seen_phases.push(phase.clone());
            }
            turn.phase = Some(phase);
            turn.phase_detail = detail;
            StreamStep::Continue
        }
        AskEvent::Result {
            turn_id, result, ..
        } => {
            if !turn_id.is_empty() {
                turn.turn_id = Some(turn_id);
            }
            turn.result = Some(result);
            turn.loading = false;
            turn.cancelled = false;
            turn.phase = None;
            turn.phase_detail.clear();
            turn.error = None;
            turn.stream = None;
            if turn.from_history {
                StreamStep::Terminal
            } else {
                StreamStep::ResultLanded
            }
        }
        AskEvent::Error {
            turn_id,
            message,
            detail,
            ..
        } => {
            if !turn_id.is_empty() {
                turn.turn_id = Some(turn_id);
            }
            turn.error = Some(stream_error_message(&message, &detail));
            turn.loading = false;
            turn.phase = None;
            turn.stream = None;
            StreamStep::Terminal
        }
        AskEvent::Cancelled { turn_id, .. } => {
            if !turn_id.is_empty() {
                turn.turn_id = Some(turn_id);
            }
            turn.loading = false;
            turn.cancelled = true;
            turn.phase = None;
            turn.stream = None;
            StreamStep::Terminal
        }
        AskEvent::TransportError { message } => {
            let message = message.trim();
            turn.error = Some(if message.is_empty() {
                ERROR_NO_API.to_string()
            } else {
                message.to_string()
            });
            turn.loading = false;
            turn.phase = None;
            turn.stream = None;
            StreamStep::Terminal
        }
        AskEvent::Closed => {
            if turn.loading {
                turn.loading = false;
                turn.phase = None;
                turn.stream = None;
                turn.error = Some(ERROR_STREAM_DROPPED.to_string());
            }
            StreamStep::Terminal
        }
    }
}

/// SSE `error` 事件的友好文案：后端 `message` 已是中文提示，缺失时退回 detail。
fn stream_error_message(message: &str, detail: &str) -> String {
    let message = message.trim();
    if !message.is_empty() {
        return message.to_string();
    }
    let detail = detail.trim();
    if detail.is_empty() {
        "回答失败，请重试。".to_string()
    } else {
        format!("回答失败：{detail}")
    }
}

/// 当前滚动位置距底部是否在阈值内（`offset_y` 向下为负，`max_y` 为最大滚动量）。
fn near_bottom(offset_y: Pixels, max_y: Pixels) -> bool {
    f32::from(max_y + offset_y) <= AUTO_SCROLL_THRESHOLD
}

/// 自动滚动辅助：仅当用户仍在底部附近（未上滚查看历史）时才滚到底部。
trait ScrollFollowExt {
    fn scroll_to_bottom_if_near(&self);
}

impl ScrollFollowExt for ScrollHandle {
    fn scroll_to_bottom_if_near(&self) {
        if near_bottom(self.offset().y, self.max_offset().y) {
            self.scroll_to_bottom();
        }
    }
}

/// 在后台线程调用 `POST /api/ask/{turn_id}/cancel`（绝不阻塞 UI 线程）。
///
/// 若 `turn_id` 尚未从首个 SSE 事件中获知，则在后台线程内短暂等待流读到
/// `turn_id` 后再取消；等待期间保持流句柄存活以便读取线程继续工作。
fn cancel_in_background(api: Arc<ApiClient>, turn_id: Option<String>, stream: Option<AskStream>) {
    let spawned = std::thread::Builder::new()
        .name("xindian-cancel-ask".to_string())
        .spawn(move || {
            let mut id = turn_id;
            if id.is_none() {
                if let Some(stream) = stream {
                    for _ in 0..CANCEL_TURN_ID_WAIT_ATTEMPTS {
                        if let Some(found) = stream.turn_id() {
                            if !found.is_empty() {
                                id = Some(found);
                                break;
                            }
                        }
                        std::thread::sleep(CANCEL_TURN_ID_POLL_INTERVAL);
                    }
                }
            }
            if let Some(id) = id {
                let _ = api.cancel_ask(&id);
            }
        });
    // 线程极短，失败（如系统线程耗尽）时静默放弃：UI 已本地停止接收。
    drop(spawned);
}

// ---------------------------------------------------------------------------
// 测试
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn near_bottom_respects_threshold_and_direction() {
        // 没有内容：offset=0, max=0 → 视为在底部
        assert!(near_bottom(px(0.), px(0.)));
        // 在底部：offset = -max
        assert!(near_bottom(px(-500.), px(500.)));
        // 距底部 40px：仍在阈值内
        assert!(near_bottom(px(-460.), px(500.)));
        // 距底部 200px：用户已上滚，不打断
        assert!(!near_bottom(px(-300.), px(500.)));
        // 在顶部
        assert!(!near_bottom(px(0.), px(500.)));
    }

    #[test]
    fn stream_error_message_prefers_backend_message() {
        assert_eq!(
            stream_error_message("请求被限流：稍后重试。", "detail"),
            "请求被限流：稍后重试。"
        );
        assert_eq!(
            stream_error_message("  ", "some detail"),
            "回答失败：some detail"
        );
        assert_eq!(stream_error_message("", ""), "回答失败，请重试。");
    }

    #[test]
    fn turn_new_starts_loading_with_clean_state() {
        let turn = Turn::new("STM32 的 ESR？".to_string());
        assert!(turn.loading);
        assert!(turn.result.is_none());
        assert!(turn.error.is_none());
        assert!(!turn.cancelled);
        assert!(!turn.from_history);
        assert!(!turn.trace_open);
        assert!(!turn.raw_open);
        assert!(turn.stream.is_none());
        assert!(turn.seen_phases.is_empty());
    }

    #[test]
    fn examples_are_empty_before_meta() {
        // 仅验证元数据切片逻辑的纯部分：空 meta 时 examples 为空。
        let meta = Meta::default();
        assert!(meta.examples.is_empty());
    }

    fn phase_event(phase: &str, detail: &str) -> AskEvent {
        AskEvent::Phase {
            turn_id: "t-1".to_string(),
            seq: 1,
            phase: phase.to_string(),
            detail: detail.to_string(),
        }
    }

    #[test]
    fn stream_phase_events_drive_real_steps_and_elapsed_clock() {
        let mut turn = Turn::new("问题".to_string());
        assert_eq!(
            apply_stream_event(&mut turn, phase_event("retrieve", "")),
            StreamStep::Continue
        );
        assert_eq!(turn.turn_id.as_deref(), Some("t-1"));
        assert_eq!(turn.phase.as_deref(), Some("retrieve"));
        assert_eq!(turn.seen_phases, vec!["retrieve".to_string()]);
        let first_started = turn.phase_started_at;

        // 同一阶段重复到达：不重复记录、不重置阶段计时。
        assert_eq!(
            apply_stream_event(&mut turn, phase_event("retrieve", "")),
            StreamStep::Continue
        );
        assert_eq!(turn.seen_phases, vec!["retrieve".to_string()]);
        assert_eq!(turn.phase_started_at, first_started);

        // 进入下一阶段：记录顺序，更新阶段计时。
        assert_eq!(
            apply_stream_event(&mut turn, phase_event("generate", "等待模型")),
            StreamStep::Continue
        );
        assert_eq!(turn.phase.as_deref(), Some("generate"));
        assert_eq!(turn.phase_detail, "等待模型");
        assert_eq!(
            turn.seen_phases,
            vec!["retrieve".to_string(), "generate".to_string()]
        );
        assert!(turn.phase_started_at >= first_started);
        assert!(turn.loading);
    }

    #[test]
    fn stream_result_lands_and_requests_history_refresh() {
        let mut turn = Turn::new("问题".to_string());
        apply_stream_event(&mut turn, phase_event("verify", ""));
        let result = AskResult {
            state: "answered".to_string(),
            ..Default::default()
        };
        let step = apply_stream_event(
            &mut turn,
            AskEvent::Result {
                turn_id: "t-1".to_string(),
                seq: 4,
                result: result.clone(),
            },
        );
        assert_eq!(step, StreamStep::ResultLanded);
        assert!(!turn.loading);
        assert!(turn.phase.is_none());
        assert!(turn.error.is_none());
        assert_eq!(turn.result, Some(result));
        assert!(turn.stream.is_none());

        // 历史轮次重放 result 事件不触发历史刷新
        let mut history_turn = Turn::new("旧问题".to_string());
        history_turn.from_history = true;
        history_turn.loading = false;
        let step = apply_stream_event(
            &mut history_turn,
            AskEvent::Result {
                turn_id: String::new(),
                seq: 1,
                result: AskResult::default(),
            },
        );
        assert_eq!(step, StreamStep::Terminal);
    }

    #[test]
    fn stream_error_and_cancel_and_transport_events() {
        let mut turn = Turn::new("问题".to_string());
        let step = apply_stream_event(
            &mut turn,
            AskEvent::Error {
                turn_id: "t-2".to_string(),
                seq: 2,
                message: "请求被限流：稍后重试。".to_string(),
                detail: "raw".to_string(),
            },
        );
        assert_eq!(step, StreamStep::Terminal);
        assert!(!turn.loading);
        assert_eq!(turn.turn_id.as_deref(), Some("t-2"));
        assert_eq!(turn.error.as_deref(), Some("请求被限流：稍后重试。"));
        assert!(turn.result.is_none());

        let mut turn = Turn::new("问题".to_string());
        let step = apply_stream_event(
            &mut turn,
            AskEvent::Cancelled {
                turn_id: "t-3".to_string(),
                seq: 5,
            },
        );
        assert_eq!(step, StreamStep::Terminal);
        assert!(turn.cancelled);
        assert!(!turn.loading);
        assert!(turn.error.is_none());

        let mut turn = Turn::new("问题".to_string());
        let step = apply_stream_event(
            &mut turn,
            AskEvent::TransportError {
                message: "无法连接本地服务，请确认芯典后端已启动".to_string(),
            },
        );
        assert_eq!(step, StreamStep::Terminal);
        assert!(!turn.loading);
        assert_eq!(
            turn.error.as_deref(),
            Some("无法连接本地服务，请确认芯典后端已启动")
        );

        let mut turn = Turn::new("问题".to_string());
        apply_stream_event(
            &mut turn,
            AskEvent::TransportError {
                message: "  ".into(),
            },
        );
        assert_eq!(turn.error.as_deref(), Some(ERROR_NO_API));
    }

    #[test]
    fn stream_closed_without_terminal_is_reported_as_interrupted() {
        let mut turn = Turn::new("问题".to_string());
        let step = apply_stream_event(&mut turn, AskEvent::Closed);
        assert_eq!(step, StreamStep::Terminal);
        assert!(!turn.loading);
        assert_eq!(turn.error.as_deref(), Some(ERROR_STREAM_DROPPED));

        // 已有结果后收到 Closed：不覆盖结果、不产生错误
        let mut turn = Turn::new("问题".to_string());
        apply_stream_event(
            &mut turn,
            AskEvent::Result {
                turn_id: "t".into(),
                seq: 1,
                result: AskResult::default(),
            },
        );
        assert_eq!(
            apply_stream_event(&mut turn, AskEvent::Closed),
            StreamStep::Terminal
        );
        assert!(turn.error.is_none());
        assert!(turn.result.is_some());
    }
}
