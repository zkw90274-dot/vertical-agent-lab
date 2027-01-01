//! 证据侧栏：点击引用或正文锚点打开，调用 `GET /api/page` 展示原文片段与
//! 高亮定位，并显示运行诊断（模型、耗时、Tokens、成本、命中、引用、
//! raw_answer）；Esc / 关闭按钮关闭并还原焦点。
//!
//! 状态由 [`RailState`] 持有（在 `AskView` 中作为字段）；网络请求由
//! `AskView` 放到后台线程执行，结果通过 [`RailState::apply_page_result`]
//! 与 [`RailState::apply_hit_page_result`] 写回。本模块只做纯逻辑与渲染。

use std::collections::BTreeMap;
use std::ops::Range;
use std::rc::Rc;

use gpui_kit::assets::IconName;
use gpui_kit::base::TestTextExt as _;
use gpui_kit::component::button::{Button, ButtonVariants as _};
use gpui_kit::component::spinner::Spinner;
use gpui_kit::component::{Icon, Sizable as _, StyledExt as _, h_flex, v_flex};
use gpui_kit::prelude::FluentBuilder as _;
use gpui_kit::{
    AnyElement, App, ClickEvent, FocusHandle, FontWeight, HighlightStyle, InteractiveElement as _,
    IntoElement, KeyDownEvent, ParentElement as _, Role, SharedString,
    StatefulInteractiveElement as _, Styled as _, StyledText, TestSupportExt as _, Window, div, px,
};

use crate::api::ApiError;
use crate::api::models::{AskResult, Citation, PageContext};
use crate::ui::answer::{
    self, VALIDATION_SCOPE_NOTE, format_cost, format_ms, format_tokens, rejection_explanation,
    truncate_chars,
};
use crate::ui::shell::ClickHandler;
use crate::ui::theme::PaperPalette;

/// 点击诊断列表中某条命中的展开/收起按钮（参数为 `result.hits` 下标）。
pub type HitHandler = Rc<dyn Fn(usize, &ClickEvent, &mut Window, &mut App)>;

/// 侧栏展示模式。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RailMode {
    /// 引文核对：展示引文与原文定位。
    Citation,
    /// 运行诊断：展示模型、耗时、Tokens、成本、命中与引用。
    Diagnostics,
}

/// 要核对的引用（从 [`Citation`] 复制而来）。
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct CitationTarget {
    pub source_id: String,
    pub doc: String,
    pub page: u32,
    pub quote: String,
}

impl CitationTarget {
    pub fn from_citation(citation: &Citation) -> Self {
        Self {
            source_id: citation.source_id.trim().to_string(),
            doc: citation.doc.trim().to_string(),
            page: citation.page,
            quote: citation.quote.trim().to_string(),
        }
    }
}

/// `/api/page` 的加载状态。
#[derive(Debug, Clone, PartialEq)]
pub enum PageLoadState {
    Loading,
    Loaded(PageContext),
    Failed(String),
}

/// 证据侧栏状态。
pub struct RailState {
    open: bool,
    mode: RailMode,
    citation: Option<CitationTarget>,
    result: Option<AskResult>,
    page: PageLoadState,
    /// 当前引文页加载请求序号；过期结果会被丢弃。
    request_seq: u64,
    expanded_hit: Option<usize>,
    /// 诊断模式下命中的页首文本缓存，键为 `(doc, page)`。
    hit_pages: BTreeMap<(String, u32), PageLoadState>,
}

impl Default for RailState {
    fn default() -> Self {
        Self::new()
    }
}

impl RailState {
    pub fn new() -> Self {
        Self {
            open: false,
            mode: RailMode::Citation,
            citation: None,
            result: None,
            page: PageLoadState::Loading,
            request_seq: 0,
            expanded_hit: None,
            hit_pages: BTreeMap::new(),
        }
    }

    pub fn is_open(&self) -> bool {
        self.open
    }

    #[allow(dead_code)]
    pub fn mode(&self) -> RailMode {
        self.mode
    }

    pub fn citation(&self) -> Option<&CitationTarget> {
        self.citation.as_ref()
    }

    pub fn result(&self) -> Option<&AskResult> {
        self.result.as_ref()
    }

    pub fn page(&self) -> &PageLoadState {
        &self.page
    }

    #[allow(dead_code)]
    pub fn request_seq(&self) -> u64 {
        self.request_seq
    }

    pub fn expanded_hit(&self) -> Option<usize> {
        self.expanded_hit
    }

    pub fn hit_page(&self, doc: &str, page: u32) -> Option<&PageLoadState> {
        self.hit_pages.get(&(doc.to_string(), page))
    }

    /// 打开引用核对；返回本次 `/api/page` 请求的序号（用于丢弃过期结果）。
    pub fn open_citation(&mut self, target: CitationTarget, result: AskResult) -> u64 {
        self.open = true;
        self.mode = RailMode::Citation;
        self.citation = Some(target);
        self.result = Some(result);
        self.page = PageLoadState::Loading;
        self.expanded_hit = None;
        self.request_seq += 1;
        self.request_seq
    }

    /// 打开运行诊断。
    pub fn open_diagnostics(&mut self, result: AskResult) -> u64 {
        self.open = true;
        self.mode = RailMode::Diagnostics;
        self.citation = None;
        self.result = Some(result);
        self.page = PageLoadState::Loading;
        self.expanded_hit = None;
        self.request_seq += 1;
        self.request_seq
    }

    /// 关闭侧栏并使在途的页加载结果失效。
    pub fn close(&mut self) {
        self.open = false;
        self.citation = None;
        self.page = PageLoadState::Loading;
        self.expanded_hit = None;
        self.request_seq += 1;
    }

    /// 写回引用页加载结果；序号过期或侧栏已关闭时返回 `false`。
    pub fn apply_page_result(&mut self, seq: u64, result: Result<PageContext, ApiError>) -> bool {
        if !self.open || self.mode != RailMode::Citation || seq != self.request_seq {
            return false;
        }
        self.page = match result {
            Ok(page) => PageLoadState::Loaded(page),
            Err(err) => PageLoadState::Failed(err.user_message()),
        };
        true
    }

    /// 诊断模式下展开/收起某条命中，并返回该命中的 `(doc, page)`；
    /// 若需要加载页首文本，调用方可用 [`RailState::mark_hit_page_loading`]。
    pub fn toggle_hit(&mut self, hit_index: usize) -> Option<(String, u32)> {
        let result = self.result.as_ref()?;
        let hit = result.hits.get(hit_index)?;
        let key = (hit.doc.clone(), hit.page);
        if self.expanded_hit == Some(hit_index) {
            self.expanded_hit = None;
            return None;
        }
        self.expanded_hit = Some(hit_index);
        Some(key)
    }

    /// 标记某页页首文本正在加载，返回 `true` 表示调用方应发起
    /// `api.page(doc, page, "")`。已有成功结果时不重复请求；上次失败或
    /// 加载中断（如任务被新一轮请求替换）时允许重新请求。
    pub fn begin_hit_page_load(&mut self, doc: &str, page: u32) -> bool {
        let key = (doc.to_string(), page);
        match self.hit_pages.get(&key) {
            Some(PageLoadState::Loaded(_)) => false,
            _ => {
                self.hit_pages.insert(key, PageLoadState::Loading);
                true
            }
        }
    }

    /// 写回命中的页首文本；过期（侧栏已关闭或该命中未展开）时丢弃。
    pub fn apply_hit_page_result(
        &mut self,
        doc: &str,
        page: u32,
        result: Result<PageContext, ApiError>,
    ) -> bool {
        if !self.open || self.mode != RailMode::Diagnostics {
            return false;
        }
        let state = match result {
            Ok(page_context) => PageLoadState::Loaded(page_context),
            Err(err) => PageLoadState::Failed(err.user_message()),
        };
        self.hit_pages.insert((doc.to_string(), page), state);
        true
    }
}

// ---------------------------------------------------------------------------
// 纯逻辑
// ---------------------------------------------------------------------------

/// 运行诊断里的一行键值。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DiagnosticsRow {
    /// 稳定的英文键（用于元素 id）。
    pub key: &'static str,
    pub label: &'static str,
    pub value: String,
}

/// 汇总运行诊断的键值行（数据全部来自当前 result）。
pub fn diagnostics_rows(result: &AskResult, fallback_model: &str) -> Vec<DiagnosticsRow> {
    let state_view = answer::resolve_state(result, None);
    let model = if !result.model.trim().is_empty() {
        result.model.trim().to_string()
    } else if !fallback_model.trim().is_empty() {
        fallback_model.trim().to_string()
    } else {
        "—".to_string()
    };
    let missing = if result.missing.is_empty() {
        "无".to_string()
    } else {
        result.missing.join("；")
    };
    vec![
        DiagnosticsRow {
            key: "state",
            label: "状态",
            value: state_view.label,
        },
        DiagnosticsRow {
            key: "model",
            label: "模型",
            value: model,
        },
        DiagnosticsRow {
            key: "total",
            label: "总耗时",
            value: format_ms(result.latency_ms),
        },
        DiagnosticsRow {
            key: "retrieval",
            label: "检索耗时",
            value: format_ms(result.retrieval_ms),
        },
        DiagnosticsRow {
            key: "generation",
            label: "生成耗时",
            value: format_ms(result.llm_ms),
        },
        DiagnosticsRow {
            key: "tokens",
            label: "Tokens",
            value: format_tokens(result.prompt_tokens, result.completion_tokens),
        },
        DiagnosticsRow {
            key: "cost",
            label: "成本",
            value: format_cost(result.cost_usd),
        },
        DiagnosticsRow {
            key: "hits",
            label: "检索命中",
            value: format!("{} 条", result.hits.len()),
        },
        DiagnosticsRow {
            key: "citations",
            label: "通过引用",
            value: format!("{} 条", result.citations.len()),
        },
        DiagnosticsRow {
            key: "rejected",
            label: "被拒引用",
            value: format!("{} 条", result.rejected_citations.len()),
        },
        DiagnosticsRow {
            key: "missing",
            label: "缺失项",
            value: missing,
        },
    ]
}

/// 拼出原文上下文全文（`before` + `match` + `after`，截断处加省略号），
/// 并给出需要高亮的字节区间；未定位到引文时返回 `None`。
pub fn highlight_text(ctx: &PageContext) -> (String, Option<Range<usize>>) {
    let mut full = String::new();
    if ctx.truncated_before {
        full.push('…');
    }
    full.push_str(&ctx.before);
    let start = full.len();
    let mut end = start;
    if ctx.found && !ctx.quote.is_empty() {
        full.push_str(&ctx.quote);
        end = full.len();
    }
    full.push_str(&ctx.after);
    if ctx.truncated_after {
        full.push('…');
    }
    let span = if end > start { Some(start..end) } else { None };
    (full, span)
}

// ---------------------------------------------------------------------------
// 渲染
// ---------------------------------------------------------------------------

/// 渲染证据侧栏所需的数据与回调。
pub struct RailProps<'a> {
    pub state: &'a RailState,
    /// `/api/meta` 的模型名；result 未带模型时用于诊断展示。
    pub model_fallback: &'a str,
    pub on_close: ClickHandler,
    /// 引用页加载失败后重试。
    pub on_retry: ClickHandler,
    /// 诊断模式展开/收起某条命中。
    pub on_toggle_hit: HitHandler,
}

/// 渲染右侧证据侧栏（固定宽度面板）。
pub fn render_rail(
    props: RailProps<'_>,
    focus_handle: &FocusHandle,
    on_key_down: impl Fn(&KeyDownEvent, &mut Window, &mut App) + 'static,
    p: &PaperPalette,
) -> AnyElement {
    let RailProps {
        state,
        model_fallback,
        on_close,
        on_retry,
        on_toggle_hit,
    } = props;
    let is_diag = state.mode == RailMode::Diagnostics;

    let title = if is_diag {
        "运行诊断"
    } else {
        "证据来源"
    };
    let close_click = Rc::clone(&on_close);
    let header = h_flex()
        .w_full()
        .flex_shrink_0()
        .items_center()
        .justify_between()
        .px_4()
        .py_3()
        .border_b_1()
        .border_color(p.line)
        .child(
            h_flex()
                .items_center()
                .gap_2()
                .child(
                    Icon::new(if is_diag {
                        IconName::PanelRightOpen
                    } else {
                        IconName::BookOpen
                    })
                    .size(px(16.))
                    .text_color(p.accent),
                )
                .child(
                    div()
                        .id("rail-title")
                        .role(Role::Label)
                        .aria_label(title)
                        .test_support()
                        .text_sm()
                        .font_semibold()
                        .text_color(p.ink)
                        .child(title)
                        .test_text(title),
                ),
        )
        .child(
            Button::new("rail-close")
                .ghost()
                .small()
                .icon(IconName::X)
                .tooltip("关闭 (Esc)")
                .accessibility_label("关闭侧栏")
                .on_click(move |ev, window, cx| close_click(ev, window, cx)),
        );

    let body_children: Vec<AnyElement> = if is_diag {
        render_diagnostics(state, model_fallback, &on_toggle_hit, p)
    } else {
        render_citation_body(state, &on_retry, p)
    };

    v_flex()
        .id("rail")
        .key_context("Rail")
        .track_focus(focus_handle)
        .on_key_down(on_key_down)
        .w(px(400.))
        .h_full()
        .flex_shrink_0()
        .bg(p.surface)
        .border_l_1()
        .border_color(p.line)
        .child(header)
        .child(
            v_flex()
                .id("rail-body")
                .flex_1()
                .min_h_0()
                .w_full()
                .overflow_y_scroll()
                .p_4()
                .gap_3()
                .children(body_children),
        )
        .into_any_element()
}

fn rail_kicker(id: &'static str, text: String, p: &PaperPalette) -> AnyElement {
    div()
        .id(id)
        .role(Role::Label)
        .aria_label(text.clone())
        .test_support()
        .text_xs()
        .text_color(p.accent)
        .font_medium()
        .child(text.clone())
        .test_text(text)
        .into_any_element()
}

fn rail_section_title(id: SharedString, text: String, p: &PaperPalette) -> AnyElement {
    div()
        .id(id)
        .role(Role::Label)
        .aria_label(text.clone())
        .test_support()
        .text_xs()
        .font_medium()
        .text_color(p.ink_3)
        .child(text.clone())
        .test_text(text)
        .into_any_element()
}

fn render_citation_body(
    state: &RailState,
    on_retry: &ClickHandler,
    p: &PaperPalette,
) -> Vec<AnyElement> {
    let mut out: Vec<AnyElement> = Vec::new();
    let target = state.citation.clone().unwrap_or_default();
    let has_quote = !target.quote.is_empty();

    out.push(rail_kicker("rail-kicker", "引文核对".to_string(), p));
    out.push(
        div()
            .id("rail-doc")
            .role(Role::Label)
            .aria_label(if target.doc.is_empty() {
                "未知文档".to_string()
            } else {
                target.doc.clone()
            })
            .test_support()
            .text_base()
            .font_semibold()
            .text_color(p.ink)
            .child(if target.doc.is_empty() {
                "未知文档".to_string()
            } else {
                target.doc.clone()
            })
            .test_text(if target.doc.is_empty() {
                "未知文档".to_string()
            } else {
                target.doc.clone()
            })
            .into_any_element(),
    );

    let source_badge = if target.source_id.is_empty() {
        "摘录".to_string()
    } else {
        target.source_id.clone()
    };
    let page_label = format!("第 {} 页", target.page);
    let verify_label = if has_quote {
        "逐字校验通过"
    } else {
        "未附引文"
    };
    let sub_summary = format!("{source_badge} · {page_label} · {verify_label}");
    out.push(
        h_flex()
            .id("rail-sub")
            .role(Role::Label)
            .aria_label(sub_summary.clone())
            .test_support()
            .items_center()
            .flex_wrap()
            .gap_2()
            .child(
                div()
                    .id("rail-source-badge")
                    .role(Role::Label)
                    .aria_label(source_badge.clone())
                    .test_support()
                    .px_2()
                    .py(px(1.))
                    .rounded(px(6.))
                    .bg(p.accent_soft)
                    .text_color(p.accent_ink)
                    .text_xs()
                    .font_semibold()
                    .child(source_badge.clone())
                    .test_text(source_badge),
            )
            .child(
                div()
                    .id("rail-page-label")
                    .role(Role::Label)
                    .aria_label(page_label.clone())
                    .test_support()
                    .text_xs()
                    .text_color(p.ink_2)
                    .child(page_label.clone())
                    .test_text(page_label),
            )
            .child(
                div()
                    .id("rail-verify-status")
                    .role(Role::Label)
                    .aria_label(verify_label)
                    .test_support()
                    .text_xs()
                    .text_color(if has_quote { p.green } else { p.amber })
                    .child(verify_label)
                    .test_text(verify_label),
            )
            .into_any_element(),
    );

    // 引文摘录
    out.push(rail_section_title(
        SharedString::from("rail-quote-title"),
        "引文摘录".to_string(),
        p,
    ));
    let quote_text = if has_quote {
        format!("“{}”", target.quote)
    } else {
        "（该引用未附引文原文）".to_string()
    };
    out.push(
        div()
            .id("rail-quote")
            .role(Role::Label)
            .aria_label(target.quote.clone())
            .test_support()
            .w_full()
            .px_3()
            .py_2()
            .rounded(px(8.))
            .bg(p.accent_soft)
            .border_l_1()
            .border_color(p.accent)
            .text_sm()
            .line_height(px(23.))
            .text_color(if has_quote { p.accent_ink } else { p.ink_3 })
            .child(quote_text.clone())
            .test_text(quote_text)
            .into_any_element(),
    );

    // 原文定位
    out.push(rail_section_title(
        SharedString::from("rail-page-title"),
        "原文定位".to_string(),
        p,
    ));
    match state.page() {
        PageLoadState::Loading => {
            out.push(
                h_flex()
                    .id("rail-page-loading")
                    .role(Role::Status)
                    .aria_label("正在读取原文页…")
                    .test_support()
                    .items_center()
                    .gap_2()
                    .child(Spinner::new().small().color(p.accent))
                    .child(
                        div()
                            .text_xs()
                            .text_color(p.ink_3)
                            .child("正在读取原文页…")
                            .test_text("正在读取原文页…"),
                    )
                    .into_any_element(),
            );
        }
        PageLoadState::Failed(message) => {
            let retry = Rc::clone(on_retry);
            out.push(
                v_flex()
                    .id("rail-page-error")
                    .role(Role::Alert)
                    .aria_label(message.clone())
                    .test_support()
                    .w_full()
                    .gap_2()
                    .px_3()
                    .py_2()
                    .rounded(px(8.))
                    .bg(p.red_soft)
                    .child(
                        div()
                            .text_xs()
                            .line_height(px(20.))
                            .text_color(p.red)
                            .child(message.clone())
                            .test_text(message.clone()),
                    )
                    .child(
                        Button::new("rail-retry")
                            .outline()
                            .small()
                            .icon(IconName::RefreshCw)
                            .label("重试")
                            .on_click(move |ev, window, cx| retry(ev, window, cx)),
                    )
                    .into_any_element(),
            );
        }
        PageLoadState::Loaded(ctx) => {
            let (full, span) = highlight_text(ctx);
            let meta_line = format!("{} · 第 {} 页", ctx.doc, ctx.page);
            let meta = h_flex()
                .id("rail-page-meta")
                .role(Role::Label)
                .aria_label(meta_line.clone())
                .test_support()
                .items_center()
                .justify_between()
                .gap_2()
                .child(
                    div()
                        .min_w_0()
                        .text_xs()
                        .text_color(p.ink_2)
                        .child(meta_line.clone())
                        .test_text(meta_line),
                )
                .when(ctx.found, |this| {
                    this.child(
                        div()
                            .flex_shrink_0()
                            .px_2()
                            .py(px(1.))
                            .rounded(px(6.))
                            .bg(p.green_soft)
                            .text_color(p.green)
                            .text_xs()
                            .child("已定位")
                            .test_text("已定位"),
                    )
                })
                .when(!ctx.found && !ctx.quote.is_empty(), |this| {
                    this.child(
                        div()
                            .id("rail-page-not-found")
                            .role(Role::Label)
                            .aria_label("未能在该页定位到引文")
                            .test_support()
                            .flex_shrink_0()
                            .px_2()
                            .py(px(1.))
                            .rounded(px(6.))
                            .bg(p.amber_soft)
                            .text_color(p.amber)
                            .text_xs()
                            .child("未定位到引文")
                            .test_text("未能在该页定位到引文"),
                    )
                });
            out.push(meta.into_any_element());

            if !ctx.found {
                let notice = if ctx.quote.is_empty() {
                    "未提供引文：以下为该页页首文本。"
                } else {
                    "未能在该页原文中定位到引文；以下为该页页首文本，请人工核对。"
                };
                out.push(
                    div()
                        .id("rail-page-notice")
                        .role(Role::Label)
                        .aria_label(notice)
                        .test_support()
                        .text_xs()
                        .text_color(p.amber)
                        .child(notice)
                        .test_text(notice)
                        .into_any_element(),
                );
            }

            // 上下文文本：before（弱化）+ match（高亮）+ after（弱化）
            let mut text_box = div()
                .id("rail-page-text")
                .role(Role::Label)
                .aria_label(full.clone())
                .test_support()
                .w_full()
                .px_3()
                .py_2()
                .rounded(px(8.))
                .bg(p.surface_2)
                .text_sm()
                .line_height(px(25.))
                .text_color(p.ink_2);
            let styled = if let Some(range) = span {
                let highlight = HighlightStyle {
                    color: Some(p.ink),
                    font_weight: Some(FontWeight::SEMIBOLD),
                    background_color: Some(p.amber_soft),
                    ..Default::default()
                };
                StyledText::new(full.clone()).with_highlights(vec![(range, highlight)])
            } else {
                StyledText::new(full.clone())
            };
            text_box = text_box.child(styled);
            out.push(text_box.into_any_element());

            if ctx.truncated_before || ctx.truncated_after {
                let mut notes: Vec<&str> = Vec::new();
                if ctx.truncated_before {
                    notes.push("前文已截断");
                }
                if ctx.truncated_after {
                    notes.push("后文已截断");
                }
                let note = format!("（{}）", notes.join("，"));
                out.push(
                    div()
                        .id("rail-page-truncated")
                        .role(Role::Label)
                        .aria_label(note.clone())
                        .test_support()
                        .text_xs()
                        .text_color(p.ink_3)
                        .child(note.clone())
                        .test_text(note)
                        .into_any_element(),
                );
            }
        }
    }
    out
}

fn render_diagnostics(
    state: &RailState,
    model_fallback: &str,
    on_toggle_hit: &HitHandler,
    p: &PaperPalette,
) -> Vec<AnyElement> {
    let mut out: Vec<AnyElement> = Vec::new();
    let Some(result) = state.result() else {
        out.push(
            div()
                .id("rail-diag-empty")
                .role(Role::Label)
                .child("暂无诊断数据")
                .into_any_element(),
        );
        return out;
    };

    // 基本信息
    for row in diagnostics_rows(result, model_fallback) {
        let value = row.value.clone();
        out.push(
            h_flex()
                .id(SharedString::from(format!("rail-diag-{}", row.key)))
                .role(Role::Label)
                .aria_label(format!("{}：{value}", row.label))
                .test_support()
                .w_full()
                .items_start()
                .gap_2()
                .child(
                    div()
                        .flex_shrink_0()
                        .w(px(72.))
                        .text_xs()
                        .text_color(p.ink_3)
                        .child(row.label),
                )
                .child(
                    div()
                        .min_w_0()
                        .flex_1()
                        .text_xs()
                        .line_height(px(20.))
                        .text_color(p.ink_2)
                        .child(value.clone())
                        .test_text(value),
                )
                .into_any_element(),
        );
    }

    // 检索命中（可展开页首文本）
    out.push(rail_section_title(
        SharedString::from("rail-hits-title"),
        format!("检索命中（{}）", result.hits.len()),
        p,
    ));
    if result.hits.is_empty() {
        out.push(
            div()
                .id("rail-hits-empty")
                .text_xs()
                .text_color(p.ink_3)
                .child("无命中")
                .into_any_element(),
        );
    }
    for (hit_index, hit) in result.hits.iter().enumerate() {
        let expanded = state.expanded_hit() == Some(hit_index);
        let doc_name = if hit.doc.trim().is_empty() {
            "未知文档".to_string()
        } else {
            hit.doc.trim().to_string()
        };
        let doc_line = format!("{} · p.{} · score {:.3}", doc_name, hit.page, hit.score);
        let toggle = Rc::clone(on_toggle_hit);
        let toggle_label = if expanded {
            "收起页首"
        } else {
            "展开页首"
        };
        let mut row = v_flex()
            .id(SharedString::from(format!("rail-hit-{hit_index}")))
            .w_full()
            .gap_1()
            .px_2()
            .py_1()
            .rounded(px(8.))
            .bg(p.surface_2)
            .child(
                h_flex()
                    .w_full()
                    .items_center()
                    .justify_between()
                    .gap_2()
                    .child(
                        h_flex()
                            .min_w_0()
                            .flex_1()
                            .items_center()
                            .gap_1()
                            .child(
                                div()
                                    .flex_shrink_0()
                                    .px_1()
                                    .rounded(px(4.))
                                    .bg(p.accent_soft)
                                    .text_color(p.accent_ink)
                                    .text_xs()
                                    .child(format!("{}", hit_index + 1)),
                            )
                            .child(
                                div()
                                    .id(SharedString::from(format!("rail-hit-{hit_index}-meta")))
                                    .role(Role::Label)
                                    .aria_label(doc_line.clone())
                                    .test_support()
                                    .min_w_0()
                                    .text_xs()
                                    .text_color(p.ink_2)
                                    .child(doc_line.clone())
                                    .test_text(doc_line),
                            ),
                    )
                    .child(
                        Button::new(SharedString::from(format!("rail-hit-{hit_index}-toggle")))
                            .ghost()
                            .small()
                            .label(toggle_label)
                            .accessibility_label(format!("命中 {}：{toggle_label}", hit_index + 1))
                            .on_click(move |ev, window, cx| toggle(hit_index, ev, window, cx)),
                    ),
            );
        let excerpt = truncate_chars(hit.citation.trim(), 160).0;
        if !excerpt.is_empty() {
            row = row.child(
                div()
                    .text_xs()
                    .line_height(px(18.))
                    .text_color(p.ink_3)
                    .child(excerpt),
            );
        }
        if expanded {
            row = row.child(render_hit_page(state, hit_index, &doc_name, hit.page, p));
        }
        out.push(row.into_any_element());
    }

    // 引用校验：通过 + 被拒
    out.push(rail_section_title(
        SharedString::from("rail-citations-title"),
        format!(
            "引用校验（通过 {} · 被拒 {}）",
            result.citations.len(),
            result.rejected_citations.len()
        ),
        p,
    ));
    out.push(
        div()
            .id("rail-validation-note")
            .role(Role::Label)
            .aria_label(VALIDATION_SCOPE_NOTE)
            .test_support()
            .text_xs()
            .line_height(px(18.))
            .text_color(p.ink_3)
            .child(VALIDATION_SCOPE_NOTE)
            .into_any_element(),
    );
    for (citation_index, citation) in result.citations.iter().enumerate() {
        let source_id = if citation.source_id.trim().is_empty() {
            "摘录".to_string()
        } else {
            citation.source_id.trim().to_string()
        };
        let line = format!(
            "{source_id} · {} · 第 {} 页 · 已通过",
            citation.doc.trim(),
            citation.page
        );
        out.push(
            v_flex()
                .id(SharedString::from(format!(
                    "rail-citation-{citation_index}"
                )))
                .role(Role::Label)
                .aria_label(line.clone())
                .test_support()
                .w_full()
                .gap_1()
                .px_2()
                .py_1()
                .rounded(px(8.))
                .bg(p.green_soft)
                .child(
                    div()
                        .text_xs()
                        .text_color(p.green)
                        .child(line.clone())
                        .test_text(line),
                )
                .when(!citation.quote.trim().is_empty(), |this| {
                    let quote = truncate_chars(citation.quote.trim(), 120).0;
                    this.child(
                        div()
                            .text_xs()
                            .text_color(p.ink_2)
                            .child(format!("“{quote}”")),
                    )
                })
                .into_any_element(),
        );
    }
    for (rejected_index, rejected) in result.rejected_citations.iter().enumerate() {
        let source_id = rejected
            .source_id
            .as_deref()
            .map(str::trim)
            .filter(|value| !value.is_empty())
            .unwrap_or("未编号")
            .to_string();
        let reason = rejection_explanation(rejected.reason.as_deref().unwrap_or(""));
        let doc = rejected
            .doc
            .as_deref()
            .map(str::trim)
            .filter(|value| !value.is_empty())
            .map(|doc| match rejected.page {
                Some(page) => format!("（{doc} · 第 {page} 页）"),
                None => format!("（{doc}）"),
            })
            .unwrap_or_default();
        let line = format!("{source_id} · {reason}{doc}");
        let mut row = v_flex()
            .id(SharedString::from(format!(
                "rail-rejected-{rejected_index}"
            )))
            .role(Role::Label)
            .aria_label(line.clone())
            .test_support()
            .w_full()
            .gap_1()
            .px_2()
            .py_1()
            .rounded(px(8.))
            .bg(p.red_soft)
            .child(
                div()
                    .text_xs()
                    .text_color(p.red)
                    .child(line.clone())
                    .test_text(line),
            );
        if let Some(quote) = rejected
            .quote
            .as_deref()
            .map(str::trim)
            .filter(|value| !value.is_empty())
        {
            let quote = truncate_chars(quote, 120).0;
            row = row.child(
                div()
                    .text_xs()
                    .text_color(p.ink_2)
                    .child(format!("“{quote}”")),
            );
        }
        out.push(row.into_any_element());
    }

    // 缺失项
    if !result.missing.is_empty() {
        out.push(rail_section_title(
            SharedString::from("rail-missing-title"),
            format!("缺失项（{}）", result.missing.len()),
            p,
        ));
        for (missing_index, item) in result.missing.iter().enumerate() {
            out.push(
                div()
                    .id(SharedString::from(format!("rail-missing-{missing_index}")))
                    .role(Role::Label)
                    .aria_label(item.clone())
                    .test_support()
                    .text_xs()
                    .text_color(p.amber)
                    .child(format!("· {}", item.trim()))
                    .test_text(item.trim().to_string())
                    .into_any_element(),
            );
        }
    }

    // raw_answer
    let raw = result.raw_answer.trim().to_string();
    out.push(rail_section_title(
        SharedString::from("rail-raw-title"),
        format!("原始输出（{} 字）", raw.chars().count()),
        p,
    ));
    if raw.is_empty() {
        out.push(
            div()
                .id("rail-raw-answer")
                .role(Role::Label)
                .aria_label("（无原始输出）")
                .test_support()
                .text_xs()
                .text_color(p.ink_3)
                .child("（无原始输出）")
                .test_text("（无原始输出）")
                .into_any_element(),
        );
    } else {
        out.push(
            div()
                .id("rail-raw-answer")
                .role(Role::Label)
                .aria_label(raw.clone())
                .test_support()
                .w_full()
                .max_h(px(260.))
                .overflow_y_scroll()
                .p_2()
                .rounded(px(8.))
                .bg(p.surface_2)
                .text_xs()
                .line_height(px(19.))
                .text_color(p.ink_2)
                .child(raw.clone())
                .test_text(raw)
                .into_any_element(),
        );
    }

    out
}

fn render_hit_page(
    state: &RailState,
    hit_index: usize,
    doc: &str,
    page: u32,
    p: &PaperPalette,
) -> AnyElement {
    match state.hit_page(doc, page) {
        Some(PageLoadState::Loaded(ctx)) => {
            let head = truncate_chars(ctx.after.trim(), 1200).0;
            let mut boxed = div()
                .id(SharedString::from(format!("rail-hit-{hit_index}-page")))
                .role(Role::Label)
                .aria_label(head.clone())
                .test_support()
                .w_full()
                .max_h(px(200.))
                .overflow_y_scroll()
                .p_2()
                .rounded(px(6.))
                .bg(p.bg)
                .text_xs()
                .line_height(px(19.))
                .text_color(p.ink_2)
                .child(head.clone())
                .test_text(head);
            if ctx.truncated_after {
                boxed = boxed.child(
                    div()
                        .text_xs()
                        .text_color(p.ink_3)
                        .child("（页首文本已截断）"),
                );
            }
            boxed.into_any_element()
        }
        Some(PageLoadState::Failed(message)) => v_flex()
            .id(SharedString::from(format!("rail-hit-{hit_index}-error")))
            .role(Role::Label)
            .aria_label(message.clone())
            .test_support()
            .gap_1()
            .child(
                div()
                    .text_xs()
                    .text_color(p.red)
                    .child(message.clone())
                    .test_text(message.clone()),
            )
            .child(
                div()
                    .text_xs()
                    .text_color(p.ink_3)
                    .child("收起后重新展开可重试"),
            )
            .into_any_element(),
        _ => h_flex()
            .id(SharedString::from(format!("rail-hit-{hit_index}-loading")))
            .role(Role::Status)
            .aria_label("正在读取页首文本…")
            .test_support()
            .items_center()
            .gap_2()
            .child(Spinner::new().small().color(p.accent))
            .child(
                div()
                    .text_xs()
                    .text_color(p.ink_3)
                    .child("正在读取页首文本…")
                    .test_text("正在读取页首文本…"),
            )
            .into_any_element(),
    }
}

// ---------------------------------------------------------------------------
// 测试
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::api::models::{Citation, Hit, RejectedCitation};

    fn citation(source_id: &str, doc: &str, page: u32, quote: &str) -> Citation {
        Citation {
            doc: doc.to_string(),
            page,
            quote: quote.to_string(),
            source_id: source_id.to_string(),
        }
    }

    fn sample_result() -> AskResult {
        AskResult {
            state: "answered".to_string(),
            state_label: "已回答".to_string(),
            model: "deepseek-ai/DeepSeek-V3".to_string(),
            latency_ms: 1234.5,
            retrieval_ms: 120.0,
            llm_ms: 1100.0,
            prompt_tokens: 1000,
            completion_tokens: 200,
            cost_usd: 0.0012,
            hits: vec![
                Hit {
                    doc: "a.pdf".into(),
                    page: 3,
                    score: 0.9,
                    ..Default::default()
                },
                Hit {
                    doc: "b.pdf".into(),
                    page: 7,
                    score: 0.5,
                    ..Default::default()
                },
            ],
            citations: vec![citation("S1", "a.pdf", 3, "ESR max 60")],
            rejected_citations: vec![RejectedCitation {
                source_id: Some("S2".into()),
                quote: Some("not in page".into()),
                doc: Some("b.pdf".into()),
                page: Some(7),
                reason: Some("quote is not a substring of cited page text".into()),
            }],
            missing: vec!["工作温度".into()],
            ..Default::default()
        }
    }

    fn page_context(found: bool) -> PageContext {
        PageContext {
            doc: "a.pdf".into(),
            page: 3,
            found,
            before: "前文".into(),
            quote: if found {
                "引文".into()
            } else {
                String::new()
            },
            after: "后文".into(),
            truncated_before: false,
            truncated_after: false,
        }
    }

    #[test]
    fn open_citation_sets_state_and_increments_seq() {
        let mut rail = RailState::new();
        assert!(!rail.is_open());
        let target = CitationTarget::from_citation(&citation("S1", "a.pdf", 3, " ESR "));
        assert_eq!(target.quote, "ESR");
        let seq = rail.open_citation(target, sample_result());
        assert!(rail.is_open());
        assert_eq!(rail.mode(), RailMode::Citation);
        assert_eq!(seq, 1);
        assert_eq!(rail.page(), &PageLoadState::Loading);
        let seq2 = rail.open_diagnostics(sample_result());
        assert_eq!(seq2, 2);
        assert_eq!(rail.mode(), RailMode::Diagnostics);
        assert!(rail.citation().is_none());
    }

    #[test]
    fn apply_page_result_ignores_stale_seq_and_closed_rail() {
        let mut rail = RailState::new();
        let target = CitationTarget::from_citation(&citation("S1", "a.pdf", 3, "ESR"));
        let seq = rail.open_citation(target.clone(), sample_result());
        // 过期序号被丢弃
        assert!(!rail.apply_page_result(seq + 1, Ok(page_context(true))));
        assert_eq!(rail.page(), &PageLoadState::Loading);
        // 正确序号生效
        assert!(rail.apply_page_result(seq, Ok(page_context(true))));
        assert!(matches!(rail.page(), PageLoadState::Loaded(ctx) if ctx.found));
        // 新请求使旧结果失效
        let seq2 = rail.open_citation(target, sample_result());
        assert_eq!(seq2, seq + 1);
        assert!(!rail.apply_page_result(seq, Ok(page_context(false))));
        // 关闭后不再接收
        rail.close();
        assert!(!rail.is_open());
        assert!(!rail.apply_page_result(seq2, Ok(page_context(true))));
    }

    #[test]
    fn apply_page_result_maps_errors_to_friendly_message() {
        let mut rail = RailState::new();
        let seq = rail.open_citation(
            CitationTarget::from_citation(&citation("S1", "a.pdf", 3, "ESR")),
            sample_result(),
        );
        let err = ApiError::Status {
            status: 404,
            message: "未找到该页文本".into(),
        };
        assert!(rail.apply_page_result(seq, Err(err)));
        match rail.page() {
            PageLoadState::Failed(message) => assert_eq!(message, "未找到该页文本"),
            other => panic!("unexpected page state: {other:?}"),
        }
    }

    #[test]
    fn hit_toggle_and_hit_pages() {
        let mut rail = RailState::new();
        assert_eq!(rail.toggle_hit(0), None);
        rail.open_diagnostics(sample_result());
        // 第一次展开：返回 (doc, page)
        assert_eq!(rail.toggle_hit(1), Some(("b.pdf".to_string(), 7)));
        assert_eq!(rail.expanded_hit(), Some(1));
        // 正在加载时可以重新发起（避免任务被替换后永远停在 Loading）
        assert!(rail.begin_hit_page_load("b.pdf", 7));
        assert!(rail.begin_hit_page_load("b.pdf", 7));
        let mut ctx = page_context(false);
        ctx.after = "页首文本".into();
        assert!(rail.apply_hit_page_result("b.pdf", 7, Ok(ctx)));
        assert!(matches!(
            rail.hit_page("b.pdf", 7),
            Some(PageLoadState::Loaded(ctx)) if ctx.after == "页首文本"
        ));
        // 已有成功结果：不重复请求
        assert!(!rail.begin_hit_page_load("b.pdf", 7));
        // 失败后允许重试
        assert!(rail.apply_hit_page_result(
            "a.pdf",
            3,
            Err(ApiError::Status {
                status: 404,
                message: "未找到该页文本".into()
            })
        ));
        assert!(rail.begin_hit_page_load("a.pdf", 3));
        // 收起
        assert_eq!(rail.toggle_hit(1), None);
        assert_eq!(rail.expanded_hit(), None);
        // 越界命中
        assert_eq!(rail.toggle_hit(99), None);
    }

    #[test]
    fn hit_page_result_ignored_outside_diagnostics() {
        let mut rail = RailState::new();
        assert!(!rail.apply_hit_page_result("a.pdf", 3, Ok(page_context(false))));
        rail.open_diagnostics(sample_result());
        assert!(rail.apply_hit_page_result("a.pdf", 3, Ok(page_context(false))));
        rail.close();
        rail.open_citation(
            CitationTarget::from_citation(&citation("S1", "a.pdf", 3, "ESR")),
            sample_result(),
        );
        assert!(!rail.apply_hit_page_result("a.pdf", 3, Ok(page_context(false))));
    }

    #[test]
    fn diagnostics_rows_cover_expected_fields() {
        let rows = diagnostics_rows(&sample_result(), "fallback-model");
        let by_key = |key: &str| {
            rows.iter()
                .find(|row| row.key == key)
                .map(|row| row.value.clone())
                .unwrap_or_default()
        };
        assert_eq!(by_key("state"), "已回答");
        assert_eq!(by_key("model"), "deepseek-ai/DeepSeek-V3");
        assert_eq!(by_key("total"), "1.23 s");
        assert_eq!(by_key("retrieval"), "120 ms");
        assert_eq!(by_key("generation"), "1.10 s");
        assert_eq!(by_key("tokens"), "1000 / 200（共 1200）");
        assert_eq!(by_key("cost"), "$0.00120");
        assert_eq!(by_key("hits"), "2 条");
        assert_eq!(by_key("citations"), "1 条");
        assert_eq!(by_key("rejected"), "1 条");
        assert_eq!(by_key("missing"), "工作温度");

        // 模型为空时回退；缺失为空时显示“无”
        let mut result = sample_result();
        result.model.clear();
        result.missing.clear();
        let rows = diagnostics_rows(&result, "meta-model");
        let value = |key: &str| {
            rows.iter()
                .find(|row| row.key == key)
                .map(|row| row.value.clone())
                .unwrap_or_default()
        };
        assert_eq!(value("model"), "meta-model");
        assert_eq!(value("missing"), "无");
        let rows = diagnostics_rows(&result, "");
        assert_eq!(
            rows.iter().find(|row| row.key == "model").unwrap().value,
            "—"
        );
        // 无 state 字段时仍能按时钟与命中推断
        let mut inferred = sample_result();
        inferred.state.clear();
        inferred.state_label.clear();
        let rows = diagnostics_rows(&inferred, "");
        assert_eq!(
            rows.iter().find(|row| row.key == "state").unwrap().value,
            "已回答"
        );
    }

    #[test]
    fn highlight_text_locates_match_with_cjk() {
        let ctx = page_context(true);
        let (full, span) = highlight_text(&ctx);
        assert_eq!(full, "前文引文后文");
        let range = span.expect("found match should have a span");
        assert_eq!(&full[range], "引文");
    }

    #[test]
    fn highlight_text_adds_truncation_ellipsis() {
        let mut ctx = page_context(true);
        ctx.truncated_before = true;
        ctx.truncated_after = true;
        let (full, span) = highlight_text(&ctx);
        assert_eq!(full, "…前文引文后文…");
        let range = span.expect("span");
        assert_eq!(&full[range], "引文");
    }

    #[test]
    fn highlight_text_without_match_has_no_span() {
        let ctx = PageContext {
            doc: "a.pdf".into(),
            page: 1,
            found: false,
            before: String::new(),
            quote: String::new(),
            after: "页首页首".into(),
            truncated_before: false,
            truncated_after: true,
        };
        let (full, span) = highlight_text(&ctx);
        assert_eq!(full, "页首页首…");
        assert!(span.is_none());
        // found 但 quote 为空
        let mut ctx_found = page_context(false);
        ctx_found.found = true;
        let (_, span) = highlight_text(&ctx_found);
        assert!(span.is_none());
    }
}
