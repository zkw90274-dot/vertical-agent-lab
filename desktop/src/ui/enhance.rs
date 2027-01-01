//! 提示词增强：`POST /api/enhance` 预览（可编辑）、「采用 / 重新增强 / 放弃 /
//! 撤销采用」与 notes 展示，失败时友好提示。
//!
//! 快捷键 `Ctrl/⌘ + E` 通过 [`EnhancePrompt`] action 暴露：
//! - 集成层在应用初始化时调用 `cx.bind_keys(enhance::key_bindings())`；
//! - `AskView` 根元素带有 `key_context("Ask")` 与 `.on_action(...)` 处理该 action。
//!
//! 状态由 [`EnhanceState`] 持有（在 `AskView` 中作为字段）；网络请求由
//! `AskView` 放到后台线程执行，结果通过 [`EnhanceState::apply_result`] 写回。

use std::rc::Rc;

use gpui_kit::assets::IconName;
use gpui_kit::base::TestTextExt as _;
use gpui_kit::component::button::{Button, ButtonVariants as _};
use gpui_kit::component::input::{Textarea, TextareaState};
use gpui_kit::component::spinner::Spinner;
use gpui_kit::component::{Icon, Sizable as _, StyledExt as _, h_flex, v_flex};
use gpui_kit::prelude::FluentBuilder as _;
use gpui_kit::{
    AnyElement, Entity, InteractiveElement as _, IntoElement, KeyBinding, ParentElement as _, Role,
    SharedString, StatefulInteractiveElement as _, Styled as _, TestSupportExt as _, actions, div,
    px,
};

use crate::api::ApiError;
use crate::api::models::EnhanceResult;
use crate::ui::answer::{format_ms, short_model};
use crate::ui::shell::ClickHandler;
use crate::ui::theme::PaperPalette;

actions!(xindian, [EnhancePrompt]);

/// `AskView` 根元素的 key context（`key_bindings` 中的绑定作用域）。
pub const KEY_CONTEXT: &str = "Ask";

/// 触发提示词增强的快捷键（Windows/Linux 为 Ctrl+E，macOS 为 ⌘+E）。
///
/// 注意：`KeyBinding::new` 使用 `Keystroke::parse`，不接受 `secondary-` 别名
/// （该别名只在 `Keystroke::parse_with_os` 中解析），因此按平台分别绑定。
#[cfg(target_os = "macos")]
pub const ENHANCE_KEYSTROKE: &str = "cmd-e";
/// 触发提示词增强的快捷键（Windows/Linux 为 Ctrl+E，macOS 为 ⌘+E）。
#[cfg(not(target_os = "macos"))]
pub const ENHANCE_KEYSTROKE: &str = "ctrl-e";

/// 提示词增强的全局键位绑定；集成层在应用初始化时调用
/// `cx.bind_keys(crate::ui::enhance::key_bindings())` 注册。
pub fn key_bindings() -> Vec<KeyBinding> {
    vec![KeyBinding::new(
        ENHANCE_KEYSTROKE,
        EnhancePrompt,
        Some(KEY_CONTEXT),
    )]
}

/// 提示词增强的错误 → 用户友好的中文提示（限流 / 未配置 / 校验失败等）。
pub fn friendly_enhance_error(err: &ApiError) -> String {
    match err {
        ApiError::Status { status, message } => {
            let msg = message.trim();
            let low = msg.to_lowercase();
            if *status == 429
                || low.contains("rate limit")
                || low.contains("too many requests")
                || low.contains("429")
                || msg.contains("限流")
            {
                return "提示词增强请求被限流，请稍后重试。".to_string();
            }
            let unconfigured = low.contains("api key")
                || low.contains("api_key")
                || low.contains("not configured")
                || low.contains("unauthorized")
                || msg.contains("未配置")
                || msg.contains("模型配置")
                || msg.contains("鉴权");
            if *status == 502 || *status == 503 || *status == 500 {
                if unconfigured {
                    return "模型未配置或配置不可用：请到设置页填写并测试模型连接后再增强。"
                        .to_string();
                }
                if msg.is_empty() {
                    return format!("提示词增强失败（{status}），请稍后重试。");
                }
                return format!("提示词增强失败：{msg}");
            }
            if matches!(*status, 400 | 413 | 422) {
                if msg.is_empty() {
                    return "请先输入要增强的问题。".to_string();
                }
                return msg.to_string();
            }
            if msg.is_empty() {
                format!("提示词增强失败（{status}），请稍后重试。")
            } else {
                format!("提示词增强失败：{msg}")
            }
        }
        other => other.user_message(),
    }
}

/// 提示词增强的视图状态。
#[derive(Default)]
pub struct EnhanceState {
    /// 预览面板是否打开。
    pub open: bool,
    /// 是否正在请求 `/api/enhance`。
    pub loading: bool,
    /// 触发增强时的原始草稿（「撤销采用」恢复此文本）。
    pub original: String,
    /// 增强后的问题（预览编辑器中的当前文本）。
    pub enhanced: String,
    pub notes: Vec<String>,
    pub model: String,
    pub latency_ms: f64,
    /// 友好错误文案。
    pub error: Option<String>,
    /// 预览编辑器（惰性创建，关闭预览时置空）。
    pub editor: Option<Entity<TextareaState>>,
    /// 请求序号；返回时序号不匹配则丢弃。
    pub request_seq: u64,
    /// 采用增强后可撤销的原始草稿；`None` 表示没有可撤销的采用。
    pub adopted_undo: Option<String>,
    /// 采用后写入输入框的文本；输入框内容变化后撤销失效。
    pub adopted_value: Option<String>,
}

impl std::fmt::Debug for EnhanceState {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("EnhanceState")
            .field("open", &self.open)
            .field("loading", &self.loading)
            .field("original", &self.original)
            .field("enhanced", &self.enhanced)
            .field("error", &self.error)
            .field("request_seq", &self.request_seq)
            .finish_non_exhaustive()
    }
}

impl EnhanceState {
    /// 开始一次增强请求并返回请求序号。
    ///
    /// `fresh` 为 `true` 时先清空上一次的预览内容（首次触发/关闭后再次触发）；
    /// 为 `false` 时保留旧预览直到新结果到达（「重新增强」）。
    pub fn begin(&mut self, original: &str, fresh: bool) -> u64 {
        if fresh {
            self.enhanced.clear();
            self.notes.clear();
            self.model.clear();
            self.latency_ms = 0.0;
        }
        self.open = true;
        self.loading = true;
        self.error = None;
        self.original = original.to_string();
        self.request_seq += 1;
        self.request_seq
    }

    /// 写回 `/api/enhance` 的结果；序号不匹配或面板已关闭时返回 `false`。
    pub fn apply_result(&mut self, seq: u64, result: Result<EnhanceResult, ApiError>) -> bool {
        if seq != self.request_seq || !self.open {
            return false;
        }
        self.loading = false;
        match result {
            Ok(res) => {
                let enhanced = if res.enhanced.trim().is_empty() {
                    self.original.clone()
                } else {
                    res.enhanced
                };
                self.enhanced = enhanced;
                self.notes = res.notes;
                self.model = res.model;
                self.latency_ms = res.latency_ms;
                self.error = None;
            }
            Err(err) => {
                self.error = Some(friendly_enhance_error(&err));
            }
        }
        true
    }

    /// 关闭预览（放弃 / 采用后调用），使在途请求失效；保留「撤销采用」信息。
    pub fn close_preview(&mut self) {
        self.open = false;
        self.loading = false;
        self.error = None;
        self.editor = None;
        self.enhanced.clear();
        self.notes.clear();
        self.model.clear();
        self.latency_ms = 0.0;
        self.request_seq += 1;
    }

    /// 完全复位（新对话 / 打开历史时调用）。
    pub fn reset(&mut self) {
        let seq = self.request_seq + 1;
        *self = Self {
            request_seq: seq,
            ..Self::default()
        };
    }

    /// 采用当前预览文本：记录「撤销采用」，关闭预览并返回要写回输入框的文本。
    /// 预览为空时返回 `None` 且不改变状态。
    pub fn adopt(&mut self) -> Option<String> {
        let enhanced = self.enhanced.trim().to_string();
        if enhanced.is_empty() {
            return None;
        }
        let original = self.original.clone();
        self.close_preview();
        self.adopted_undo = Some(original);
        self.adopted_value = Some(enhanced.clone());
        Some(enhanced)
    }

    /// 撤销采用：清除撤销记录并返回要恢复的原始草稿。
    pub fn undo_adopt(&mut self) -> Option<String> {
        let original = self.adopted_undo.take();
        self.adopted_value = None;
        original
    }

    /// 输入框内容变化后，若与「采用」写入的文本不同则撤销失效。
    pub fn clear_adopted_if_changed(&mut self, current: &str) {
        if let Some(expected) = &self.adopted_value {
            if expected != current {
                self.adopted_value = None;
                self.adopted_undo = None;
            }
        }
    }

    /// 当前是否有可撤销的采用。
    pub fn can_undo_adopt(&self) -> bool {
        self.adopted_undo.is_some()
    }

    /// 预览模型/耗时摘要（`V3 · 820 ms`）；都没有时返回 `None`。
    pub fn meta_line(&self) -> Option<String> {
        let mut parts: Vec<String> = Vec::new();
        if !self.model.trim().is_empty() {
            parts.push(short_model(&self.model));
        }
        if self.latency_ms.is_finite() && self.latency_ms > 0.0 {
            parts.push(format_ms(self.latency_ms));
        }
        if parts.is_empty() {
            None
        } else {
            Some(parts.join(" · "))
        }
    }
}

/// 渲染提示词增强预览面板所需的数据与回调。
pub struct EnhancePanelProps<'a> {
    pub state: &'a EnhanceState,
    pub editor: Option<&'a Entity<TextareaState>>,
    /// 采用增强（写回输入框并关闭预览）。
    pub on_adopt: ClickHandler,
    /// 重新增强（使用原始草稿再请求一次）。
    pub on_retry: ClickHandler,
    /// 放弃 / 取消请求。
    pub on_discard: ClickHandler,
}

/// 提示词增强预览面板（可编辑的增强文本 + notes + 模型/耗时 + 操作按钮）。
pub fn render_enhance_panel(props: EnhancePanelProps<'_>, p: &PaperPalette) -> AnyElement {
    let EnhancePanelProps {
        state,
        editor,
        on_adopt,
        on_retry,
        on_discard,
    } = props;

    let mut meta_header = h_flex()
        .items_center()
        .gap_2()
        .child(
            Icon::new(IconName::Sparkles)
                .size(px(15.))
                .text_color(p.accent),
        )
        .child(
            div()
                .id("enhance-title")
                .role(Role::Label)
                .aria_label("提示词增强")
                .test_support()
                .text_sm()
                .font_semibold()
                .text_color(p.ink)
                .child("提示词增强")
                .test_text("提示词增强"),
        );
    if let Some(meta) = state.meta_line() {
        meta_header = meta_header.child(
            div()
                .id("enhance-meta")
                .role(Role::Label)
                .aria_label(meta.clone())
                .test_support()
                .text_xs()
                .text_color(p.ink_3)
                .child(meta.clone())
                .test_text(meta),
        );
    }

    let header = h_flex()
        .w_full()
        .items_center()
        .justify_between()
        .child(meta_header)
        .when(state.loading, |this| {
            this.child(
                h_flex()
                    .items_center()
                    .gap_2()
                    .child(Spinner::new().small().color(p.accent))
                    .child(
                        div()
                            .id("enhance-loading")
                            .role(Role::Status)
                            .aria_label("正在增强问题…")
                            .test_support()
                            .text_xs()
                            .text_color(p.accent)
                            .child("正在增强问题…")
                            .test_text("正在增强问题…"),
                    ),
            )
        });

    let has_preview = !state.enhanced.trim().is_empty();

    let retry = Rc::clone(&on_retry);
    let discard = Rc::clone(&on_discard);
    let adopt = Rc::clone(&on_adopt);
    let actions = h_flex()
        .w_full()
        .items_center()
        .justify_end()
        .gap_2()
        .when(has_preview && !state.loading, |this| {
            this.child(
                Button::new("enhance-adopt")
                    .primary()
                    .small()
                    .icon(IconName::Check)
                    .label("采用增强")
                    .accessibility_label("采用增强")
                    .on_click(move |ev, window, cx| adopt(ev, window, cx)),
            )
        })
        .when(!state.loading, |this| {
            this.child(
                Button::new("enhance-retry")
                    .outline()
                    .small()
                    .icon(IconName::RefreshCw)
                    .label("重新增强")
                    .accessibility_label("重新增强")
                    .on_click(move |ev, window, cx| retry(ev, window, cx)),
            )
        })
        .child(
            Button::new("enhance-discard")
                .ghost()
                .small()
                .label(if state.loading { "取消" } else { "放弃" })
                .accessibility_label(if state.loading {
                    "取消增强"
                } else {
                    "放弃增强"
                })
                .on_click(move |ev, window, cx| discard(ev, window, cx)),
        );

    let notes: Vec<AnyElement> = state
        .notes
        .iter()
        .enumerate()
        .filter(|(_, note)| !note.trim().is_empty())
        .map(|(note_index, note)| {
            let note = note.trim().to_string();
            div()
                .id(SharedString::from(format!("enhance-note-{note_index}")))
                .role(Role::Label)
                .aria_label(note.clone())
                .test_support()
                .px_2()
                .py(px(1.))
                .rounded(px(6.))
                .bg(p.accent_soft)
                .text_color(p.accent_ink)
                .text_xs()
                .child(note.clone())
                .test_text(note)
                .into_any_element()
        })
        .collect();

    v_flex()
        .id("enhance-panel")
        .w_full()
        .gap_2()
        .p_3()
        .rounded(px(12.))
        .bg(p.surface)
        .border_1()
        .border_color(p.accent)
        .child(header)
        .when_some(state.error.clone(), |this, message| {
            this.child(
                h_flex()
                    .id("enhance-error")
                    .role(Role::Alert)
                    .aria_label(message.clone())
                    .test_support()
                    .w_full()
                    .items_start()
                    .gap_2()
                    .px_3()
                    .py_2()
                    .rounded(px(8.))
                    .bg(p.red_soft)
                    .child(
                        Icon::new(IconName::CircleAlert)
                            .size(px(15.))
                            .text_color(p.red),
                    )
                    .child(
                        div()
                            .min_w_0()
                            .flex_1()
                            .text_xs()
                            .line_height(px(20.))
                            .text_color(p.red)
                            .child(message.clone())
                            .test_text(message),
                    ),
            )
        })
        .when_some(
            editor.filter(|_| has_preview && !state.loading),
            |this, editor| {
                this.child(
                    Textarea::new(editor)
                        .w_full()
                        .aria_label("增强后的问题")
                        .accessibility_id("enhance-preview-input"),
                )
            },
        )
        .when(!notes.is_empty(), |this| {
            this.child(h_flex().w_full().flex_wrap().gap_1().children(notes))
        })
        .child(actions)
        .into_any_element()
}

// ---------------------------------------------------------------------------
// 测试
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn enhance_result(enhanced: &str, notes: &[&str]) -> EnhanceResult {
        EnhanceResult {
            original: "原始问题".into(),
            enhanced: enhanced.to_string(),
            notes: notes.iter().map(|note| note.to_string()).collect(),
            model: "deepseek-ai/DeepSeek-V3".into(),
            latency_ms: 820.0,
        }
    }

    #[test]
    fn key_bindings_bind_ctrl_or_cmd_e_in_ask_context() {
        let bindings = key_bindings();
        assert_eq!(bindings.len(), 1);
        #[cfg(target_os = "macos")]
        assert_eq!(ENHANCE_KEYSTROKE, "cmd-e");
        #[cfg(not(target_os = "macos"))]
        assert_eq!(ENHANCE_KEYSTROKE, "ctrl-e");
        assert_eq!(KEY_CONTEXT, "Ask");
    }

    #[test]
    fn friendly_errors_cover_rate_limit_and_unconfigured() {
        let rate = friendly_enhance_error(&ApiError::Status {
            status: 429,
            message: "slow down".into(),
        });
        assert!(rate.contains("限流"), "{rate}");

        let rate_in_502 = friendly_enhance_error(&ApiError::Status {
            status: 502,
            message: "LLM 调用失败：HTTP 429 rate limit".into(),
        });
        assert!(rate_in_502.contains("限流"), "{rate_in_502}");

        let unconfigured = friendly_enhance_error(&ApiError::Status {
            status: 502,
            message: "模型配置不可用，请检查 .env 或到设置页填写连接信息。".into(),
        });
        assert!(unconfigured.contains("设置页"), "{unconfigured}");

        let generic = friendly_enhance_error(&ApiError::Status {
            status: 502,
            message: "模型响应超时".into(),
        });
        assert_eq!(generic, "提示词增强失败：模型响应超时");

        let empty_generic = friendly_enhance_error(&ApiError::Status {
            status: 500,
            message: "".into(),
        });
        assert!(empty_generic.contains("500"), "{empty_generic}");

        let validation = friendly_enhance_error(&ApiError::Status {
            status: 422,
            message: "请先输入要增强的问题".into(),
        });
        assert_eq!(validation, "请先输入要增强的问题");

        let empty_validation = friendly_enhance_error(&ApiError::Status {
            status: 422,
            message: "".into(),
        });
        assert_eq!(empty_validation, "请先输入要增强的问题。");

        let not_found = friendly_enhance_error(&ApiError::Status {
            status: 404,
            message: "记录不存在".into(),
        });
        assert_eq!(not_found, "提示词增强失败：记录不存在");
    }

    #[test]
    fn state_machine_begin_apply_and_stale_results() {
        let mut state = EnhanceState::default();
        let seq = state.begin("原始问题", true);
        assert!(state.open);
        assert!(state.loading);
        assert_eq!(seq, 1);

        // 过期序号被丢弃
        assert!(!state.apply_result(seq + 1, Ok(enhance_result("增强后", &[]))));
        assert!(state.loading);
        assert!(state.enhanced.is_empty());

        // 正确序号落定
        assert!(state.apply_result(seq, Ok(enhance_result("增强后的问题", &["补充型号"]))));
        assert!(!state.loading);
        assert_eq!(state.enhanced, "增强后的问题");
        assert_eq!(state.notes, vec!["补充型号".to_string()]);
        assert_eq!(state.model, "deepseek-ai/DeepSeek-V3");
        assert_eq!(state.latency_ms, 820.0);
        assert!(state.error.is_none());
        assert_eq!(state.meta_line().as_deref(), Some("DeepSeek-V3 · 820 ms"));
    }

    #[test]
    fn state_machine_error_keeps_previous_preview_on_retry() {
        let mut state = EnhanceState::default();
        let seq = state.begin("原始问题", true);
        state.apply_result(seq, Ok(enhance_result("第一次增强", &[])));

        // 重新增强：不复位旧预览
        let seq = state.begin("原始问题", false);
        assert!(state.loading);
        assert_eq!(state.enhanced, "第一次增强");
        state.apply_result(
            seq,
            Err(ApiError::Status {
                status: 429,
                message: "rate limit".into(),
            }),
        );
        assert!(!state.loading);
        assert_eq!(state.enhanced, "第一次增强");
        assert!(state.error.as_deref().unwrap_or("").contains("限流"));

        // 重新开始一次全新的增强会清空旧预览
        let seq = state.begin("另一个问题", true);
        assert!(state.enhanced.is_empty());
        assert!(state.error.is_none());
        assert_eq!(state.original, "另一个问题");
        // 空增强结果回退到原文
        state.apply_result(
            seq,
            Ok(EnhanceResult {
                enhanced: "  ".into(),
                ..Default::default()
            }),
        );
        assert_eq!(state.enhanced, "另一个问题");
    }

    #[test]
    fn adopt_undo_and_change_invalidation() {
        let mut state = EnhanceState::default();
        let seq = state.begin("原始问题", true);
        state.apply_result(seq, Ok(enhance_result("增强后的问题", &[])));

        let adopted = state.adopt().expect("adopt returns text");
        assert_eq!(adopted, "增强后的问题");
        assert!(!state.open);
        assert!(state.can_undo_adopt());
        assert_eq!(state.adopted_value.as_deref(), Some("增强后的问题"));
        assert_eq!(state.adopted_undo.as_deref(), Some("原始问题"));

        // 写入文本与采用值一致：撤销保持可用
        state.clear_adopted_if_changed("增强后的问题");
        assert!(state.can_undo_adopt());

        // 用户修改输入框：撤销失效
        state.clear_adopted_if_changed("增强后的问题 + 补充");
        assert!(!state.can_undo_adopt());
        assert!(state.undo_adopt().is_none());
    }

    #[test]
    fn undo_adopt_restores_original() {
        let mut state = EnhanceState::default();
        let seq = state.begin("原始问题", true);
        state.apply_result(seq, Ok(enhance_result("增强后的问题", &[])));
        state.adopt();
        assert_eq!(state.undo_adopt().as_deref(), Some("原始问题"));
        assert!(!state.can_undo_adopt());
        assert!(state.adopted_value.is_none());
    }

    #[test]
    fn adopt_empty_preview_is_noop() {
        let mut state = EnhanceState::default();
        let _ = state.begin("原始问题", true);
        assert!(state.adopt().is_none());
        assert!(state.open);
        assert!(!state.can_undo_adopt());
    }

    #[test]
    fn close_preview_invalidates_inflight_request() {
        let mut state = EnhanceState::default();
        let seq = state.begin("原始问题", true);
        state.close_preview();
        assert!(!state.open);
        assert!(!state.loading);
        assert!(!state.apply_result(seq, Ok(enhance_result("迟到结果", &[]))));
        assert!(state.enhanced.is_empty());
    }

    #[test]
    fn reset_clears_adopted_and_invalidates_requests() {
        let mut state = EnhanceState::default();
        let seq = state.begin("原始问题", true);
        state.apply_result(seq, Ok(enhance_result("增强后的问题", &[])));
        state.adopt();
        state.reset();
        assert!(!state.open);
        assert!(!state.can_undo_adopt());
        assert!(state.adopted_value.is_none());
        assert!(state.original.is_empty());
        assert!(!state.apply_result(seq, Ok(enhance_result("迟到结果", &[]))));
        // 复位后序号继续递增，不会与旧请求冲突
        let next = state.begin("新问题", true);
        assert!(next > seq);
    }

    #[test]
    fn meta_line_handles_missing_values() {
        let mut state = EnhanceState::default();
        assert!(state.meta_line().is_none());
        state.model = "gpt-4o".into();
        assert_eq!(state.meta_line().as_deref(), Some("gpt-4o"));
        state.model.clear();
        state.latency_ms = 450.0;
        assert_eq!(state.meta_line().as_deref(), Some("450 ms"));
    }
}
