//! 评测视图：接入 `GET /api/eval`。
//!
//! 展示当前/历史运行的指标卡（答题准确率、过度拒答率、引用校验通过率、不可答
//! 拒答率及较基线变化）、预注册实验对比表、分题型横向条形图与历史运行表。
//! 数据缺失（分母为 0 或该题型未运行）时显示「—」，不编造数字。
//!
//! 所有请求都在后台线程执行并通过短轮询回到 UI 线程，不阻塞渲染。

use std::sync::Arc;
use std::sync::mpsc::{self, TryRecvError};
use std::time::Duration;

use gpui_kit::base::TestTextExt as _;
use gpui_kit::component::button::Button;
use gpui_kit::component::{Sizable as _, StyledExt as _, h_flex, v_flex};
use gpui_kit::prelude::FluentBuilder as _;
use gpui_kit::{
    AnyElement, ClickEvent, Context, InteractiveElement as _, IntoElement, ParentElement as _,
    Render, Role, ScrollHandle, SharedString, StatefulInteractiveElement as _, Styled as _,
    TestSupportExt as _, Window, div, px, relative,
};

use crate::api::{ApiClient, EvalMetrics, EvalOverview, EvalRun};
use crate::ui::theme::{self, PaperPalette};

const POLL_INTERVAL: Duration = Duration::from_millis(25);
const PAGE_DESCRIPTION: &str = "120 题冻结题库（50 单跳 / 20 多跳 / 20 表格时序 / 30 不可答）上的可复现评测；数字来自仓库内已提交的实验摘要，不是实时测量。";
const EMPTY_DESCRIPTION: &str = "还没有可读取的评测摘要。";
const EMPTY_HINT: &str = "请运行评测脚本生成 eval_summary.json。";

// ---------------------------------------------------------------------------
// Pure formatting helpers (unit-tested)
// ---------------------------------------------------------------------------

/// A 0..1 rate is only meaningful when its denominator is positive; otherwise
/// it is reported as missing (`None` → rendered as "—").
fn rate(value: f64, denom: f64) -> Option<f64> {
    (denom > 0.0 && value.is_finite() && value >= 0.0).then_some(value)
}

/// Percentage with one decimal; `None` (missing data) renders as "—".
fn fmt_pct(value: Option<f64>) -> String {
    match value {
        Some(value) => format!("{:.1}%", value * 100.0),
        None => "—".to_string(),
    }
}

/// `count/denom` with rounded integers; missing data renders as "—".
fn fmt_ratio(count: f64, denom: f64) -> String {
    if denom > 0.0 && count.is_finite() && count >= 0.0 {
        format!("{}/{}", count.round() as i64, denom.round() as i64)
    } else {
        "—".to_string()
    }
}

/// Direction of a baseline delta.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum DeltaTone {
    Better,
    Worse,
    Same,
    Unknown,
}

/// Change from baseline in percentage points, e.g. `+8.2 pp`, `−3.0 pp`,
/// `持平` or `—` when either value is missing.
fn delta_pp(
    baseline: Option<f64>,
    current: Option<f64>,
    lower_is_better: bool,
) -> (String, DeltaTone) {
    let (Some(base), Some(cur)) = (baseline, current) else {
        return ("—".to_string(), DeltaTone::Unknown);
    };
    let delta = (cur - base) * 100.0;
    if !delta.is_finite() {
        return ("—".to_string(), DeltaTone::Unknown);
    }
    if delta.abs() < 0.05 {
        return ("持平".to_string(), DeltaTone::Same);
    }
    let sign = if delta > 0.0 { "+" } else { "−" };
    let improved = if lower_is_better {
        delta < 0.0
    } else {
        delta > 0.0
    };
    (
        format!("{sign}{:.1} pp", delta.abs()),
        if improved {
            DeltaTone::Better
        } else {
            DeltaTone::Worse
        },
    )
}

/// Compact timestamp: ISO-8601 → `YYYY-MM-DD HH:MM` (empty when unknown).
fn format_timestamp(value: &str) -> String {
    let text = value.trim();
    if text.is_empty() {
        return String::new();
    }
    text.replace('T', " ").chars().take(16).collect()
}

/// Whether `run` is the run currently highlighted (`current`).
fn is_current(run: &EvalRun, current: &EvalRun) -> bool {
    if !run.path.is_empty() && !current.path.is_empty() {
        run.path == current.path
    } else {
        run.label == current.label
    }
}

/// Baseline run for the delta comparison: the earliest run, unless it is the
/// current run itself (only one run available → no comparison).
fn baseline_run<'a>(history: &'a [EvalRun], current: &EvalRun) -> Option<&'a EvalRun> {
    let first = history.first()?;
    if history.len() < 2 || is_current(first, current) {
        None
    } else {
        Some(first)
    }
}

/// One metric card on the overview grid.
#[derive(Debug, Clone, PartialEq)]
struct MetricCard {
    id: &'static str,
    label: &'static str,
    value: String,
    sub: String,
    delta: String,
    tone: DeltaTone,
}

fn build_cards(current: &EvalMetrics, baseline: Option<&EvalMetrics>) -> Vec<MetricCard> {
    let answer_accuracy = rate(current.answer_accuracy, current.n_answerable);
    let over_refusal = rate(current.over_refusal_rate, current.n_answerable);
    let citation_valid = rate(current.citation_valid_rate, current.citation_proposed);
    let refusal_accuracy = rate(current.refusal_accuracy, current.n_unanswerable);

    let base_answer = baseline.and_then(|b| rate(b.answer_accuracy, b.n_answerable));
    let base_over = baseline.and_then(|b| rate(b.over_refusal_rate, b.n_answerable));
    let base_citation = baseline.and_then(|b| rate(b.citation_valid_rate, b.citation_proposed));
    let base_refusal = baseline.and_then(|b| rate(b.refusal_accuracy, b.n_unanswerable));

    let (answer_delta, answer_tone) = delta_pp(base_answer, answer_accuracy, false);
    let (over_delta, over_tone) = delta_pp(base_over, over_refusal, true);
    let (citation_delta, citation_tone) = delta_pp(base_citation, citation_valid, false);
    let (refusal_delta, refusal_tone) = delta_pp(base_refusal, refusal_accuracy, false);

    vec![
        MetricCard {
            id: "answer-accuracy",
            label: "答案准确率",
            value: fmt_pct(answer_accuracy),
            sub: format!(
                "{} 可答题",
                fmt_ratio(current.answer_correct, current.n_answerable)
            ),
            delta: answer_delta,
            tone: answer_tone,
        },
        MetricCard {
            id: "over-refusal",
            label: "过度拒答率",
            value: fmt_pct(over_refusal),
            sub: format!(
                "{} 可答题",
                fmt_ratio(current.over_refusal_count, current.n_answerable)
            ),
            delta: over_delta,
            tone: over_tone,
        },
        MetricCard {
            id: "citation-valid",
            label: "引用校验通过率",
            value: fmt_pct(citation_valid),
            sub: format!(
                "{} 条引用",
                fmt_ratio(current.citation_valid_citations, current.citation_proposed)
            ),
            delta: citation_delta,
            tone: citation_tone,
        },
        MetricCard {
            id: "refusal-accuracy",
            label: "不可答拒答率",
            value: fmt_pct(refusal_accuracy),
            sub: format!(
                "{} 不可答题",
                fmt_ratio(current.refusal_correct, current.n_unanswerable)
            ),
            delta: refusal_delta,
            tone: refusal_tone,
        },
    ]
}

/// Values shown in the experiment comparison table, in column order:
/// 答案准确率 / 过度拒答率 / 引用校验 / 不可答拒答率.
fn comparison_values(run: &EvalRun) -> [String; 4] {
    let m = &run.all;
    [
        fmt_pct(rate(m.answer_accuracy, m.n_answerable)),
        fmt_pct(rate(m.over_refusal_rate, m.n_answerable)),
        fmt_pct(rate(m.citation_valid_rate, m.citation_proposed)),
        fmt_pct(rate(m.refusal_accuracy, m.n_unanswerable)),
    ]
}

/// One row of the per-type bar chart.
#[derive(Debug, Clone, PartialEq)]
struct TypeBar {
    key: String,
    label: String,
    text: String,
    note: String,
    fraction: Option<f32>,
}

fn build_type_bars(overview: &EvalOverview, run: &EvalRun) -> Vec<TypeBar> {
    let types: Vec<(String, String)> = if overview.types.is_empty() {
        run.by_type
            .iter()
            .map(|(key, _)| (key.clone(), key.clone()))
            .collect()
    } else {
        overview
            .types
            .iter()
            .map(|item| (item.key.clone(), item.label.clone()))
            .collect()
    };

    types
        .into_iter()
        .map(|(key, label)| {
            let metrics = run.by_type.get(&key);
            // Unanswerable questions have no answer to be accurate: the
            // meaningful measure for that type is the refusal accuracy.
            let (metric_label, value, note_value) = if key == "unanswerable" {
                (
                    "拒答率",
                    metrics.and_then(|m| rate(m.refusal_accuracy, m.n_unanswerable)),
                    metrics.map(|m| fmt_ratio(m.refusal_correct, m.n_unanswerable)),
                )
            } else {
                (
                    "答案准确率",
                    metrics.and_then(|m| rate(m.answer_accuracy, m.n_answerable)),
                    metrics.map(|m| fmt_ratio(m.answer_correct, m.n_answerable)),
                )
            };
            let note = match note_value {
                Some(ratio) if ratio != "—" => format!("{metric_label} · {ratio}"),
                _ => metric_label.to_string(),
            };
            TypeBar {
                key,
                label,
                text: fmt_pct(value),
                note,
                fraction: value.map(|v| v.clamp(0.0, 1.0) as f32),
            }
        })
        .collect()
}

fn tone_color(tone: DeltaTone, p: &PaperPalette) -> gpui_kit::Hsla {
    match tone {
        DeltaTone::Better => p.green,
        DeltaTone::Worse => p.red,
        DeltaTone::Same | DeltaTone::Unknown => p.ink_3,
    }
}

// ---------------------------------------------------------------------------
// View
// ---------------------------------------------------------------------------

/// 评测视图。
pub struct EvalView {
    api: Option<Arc<ApiClient>>,
    data: Option<EvalOverview>,
    loaded: bool,
    loading: bool,
    reload_pending: bool,
    error: Option<String>,
    /// Tracked scroll handles: a GPUI element only receives wheel events when
    /// its scroll offset is tracked by a handle.
    page_scroll: ScrollHandle,
    table_scroll: ScrollHandle,
    runs_scroll: ScrollHandle,
}

// Integration surface for `app.rs`: wired once the shell composes the
// feature views; not every method is consumed by the current skeleton yet.
#[allow(dead_code)]
impl EvalView {
    pub fn new(_cx: &mut Context<Self>) -> Self {
        Self {
            api: None,
            data: None,
            loaded: false,
            loading: false,
            reload_pending: false,
            error: None,
            page_scroll: ScrollHandle::new(),
            table_scroll: ScrollHandle::new(),
            runs_scroll: ScrollHandle::new(),
        }
    }

    /// Inject (or clear) the API client. A `Some` client triggers an automatic
    /// background load; `None` marks the backend as unavailable.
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

    /// Reload `GET /api/eval` in the background.
    pub fn refresh(&mut self, cx: &mut Context<Self>) {
        let Some(api) = self.api.clone() else {
            cx.notify();
            return;
        };
        if self.loading {
            self.reload_pending = true;
            return;
        }
        self.loading = true;
        cx.notify();

        let (tx, rx) = mpsc::channel::<Result<EvalOverview, crate::api::ApiError>>();
        let fallback = tx.clone();
        let spawned = std::thread::Builder::new()
            .name("xindian-eval".to_string())
            .spawn(move || {
                let _ = tx.send(api.eval());
            });
        if let Err(err) = spawned {
            self.loading = false;
            self.error = Some(format!("无法启动后台线程：{err}"));
            cx.notify();
            return;
        }
        drop(fallback);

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
            let _ = this.update(cx, |this, cx| {
                this.loading = false;
                match outcome {
                    Some(Ok(overview)) => {
                        this.data = Some(overview);
                        this.loaded = true;
                        this.error = None;
                    }
                    Some(Err(err)) => {
                        // Keep any previously loaded data; show the failure.
                        this.error = Some(err.user_message());
                    }
                    None => {
                        this.error = Some("后台任务意外中断".to_string());
                    }
                }
                cx.notify();
                if this.reload_pending {
                    this.reload_pending = false;
                    this.refresh(cx);
                }
            });
        })
        .detach();
    }

    /// Latest loaded overview, if any.
    pub fn overview(&self) -> Option<&EvalOverview> {
        self.data.as_ref()
    }

    /// True while a request is in flight.
    pub fn is_loading(&self) -> bool {
        self.loading
    }

    /// Last request error, if any.
    pub fn error(&self) -> Option<&str> {
        self.error.as_deref()
    }

    // -- rendering ----------------------------------------------------------

    fn render_page_head(
        title: &'static str,
        description: &'static str,
        p: &PaperPalette,
    ) -> AnyElement {
        v_flex()
            .gap_1()
            .child(
                div()
                    .id("eval-page-title")
                    .role(Role::Label)
                    .aria_label(title)
                    .test_support()
                    .text_size(px(22.))
                    .font_bold()
                    .text_color(p.ink)
                    .child(title)
                    .test_text(title),
            )
            .child(
                div()
                    .text_sm()
                    .text_color(p.ink_2)
                    .child(description)
                    .test_text(description),
            )
            .into_any_element()
    }

    fn render_retry_button(cx: &mut Context<Self>) -> AnyElement {
        Button::new("eval-retry")
            .small()
            .label("重试")
            .on_click(cx.listener(|this, _: &ClickEvent, _window, cx| this.refresh(cx)))
            .into_any_element()
    }

    fn render_error_banner(
        &self,
        message: &str,
        p: &PaperPalette,
        cx: &mut Context<Self>,
    ) -> AnyElement {
        h_flex()
            .id("eval-error")
            .items_center()
            .gap_3()
            .px_4()
            .py_3()
            .rounded(px(10.))
            .bg(p.red_soft)
            .child(
                div()
                    .id("eval-error-text")
                    .role(Role::Label)
                    .aria_label(message.to_string())
                    .test_support()
                    .flex_1()
                    .text_xs()
                    .text_color(p.red)
                    .child(message.to_string())
                    .test_text(message.to_string()),
            )
            .child(Self::render_retry_button(cx))
            .into_any_element()
    }

    fn render_cards(cards: &[MetricCard], p: &PaperPalette) -> AnyElement {
        h_flex()
            .id("eval-cards")
            .w_full()
            .flex_wrap()
            .gap_3()
            .items_stretch()
            .children(cards.iter().map(|card| {
                let aria = format!("{}：{}，较基线 {}", card.label, card.value, card.delta);
                v_flex()
                    .id(SharedString::from(format!("eval-card-{}", card.id)))
                    .role(Role::Label)
                    .aria_label(aria)
                    .test_support()
                    .flex_1()
                    .min_w(px(220.))
                    .gap_1()
                    .p_4()
                    .rounded(px(12.))
                    .bg(p.surface)
                    .border_1()
                    .border_color(p.line)
                    .child(
                        div()
                            .text_xs()
                            .text_color(p.ink_3)
                            .child(card.label)
                            .test_text(card.label),
                    )
                    .child(
                        div()
                            .text_size(px(26.))
                            .font_bold()
                            .text_color(p.ink)
                            .child(card.value.clone())
                            .test_text(card.value.clone()),
                    )
                    .child(
                        div()
                            .text_xs()
                            .text_color(p.ink_3)
                            .child(card.sub.clone())
                            .test_text(card.sub.clone()),
                    )
                    .child(
                        h_flex()
                            .items_center()
                            .gap_1()
                            .child(div().text_xs().text_color(p.ink_3).child("较基线"))
                            .child(
                                div()
                                    .text_xs()
                                    .font_medium()
                                    .text_color(tone_color(card.tone, p))
                                    .child(card.delta.clone())
                                    .test_text(card.delta.clone()),
                            ),
                    )
            }))
            .into_any_element()
    }

    fn render_comparison(
        history: &[EvalRun],
        current: &EvalRun,
        table_scroll: &ScrollHandle,
        p: &PaperPalette,
    ) -> AnyElement {
        const COL_LABEL: f32 = 210.;
        const COL_MODEL: f32 = 96.;
        let header_cells = ["答案准确率", "过度拒答率", "引用校验", "不可答拒答率"];

        let header = h_flex()
            .w_full()
            .px_4()
            .py_2()
            .gap_3()
            .items_center()
            .border_b_1()
            .border_color(p.line)
            .child(
                div()
                    .w(px(COL_LABEL))
                    .flex_shrink_0()
                    .text_xs()
                    .font_medium()
                    .text_color(p.ink_3)
                    .child("实验"),
            )
            .child(
                div()
                    .flex_1()
                    .min_w(px(COL_MODEL))
                    .text_xs()
                    .font_medium()
                    .text_color(p.ink_3)
                    .child("模型"),
            )
            .children(header_cells.iter().map(|title| {
                div()
                    .w(px(COL_MODEL))
                    .flex_shrink_0()
                    .text_right()
                    .text_xs()
                    .font_medium()
                    .text_color(p.ink_3)
                    .child(*title)
            }));

        let rows = history.iter().enumerate().map(|(index, run)| {
            let current_row = is_current(run, current);
            let values = comparison_values(run);
            let row_bg = if current_row {
                p.accent_soft
            } else {
                p.surface
            };
            let label_fg = if current_row { p.accent_ink } else { p.ink };
            let aria = format!("{} {}", run.label, values.join(" "));
            h_flex()
                .id(SharedString::from(format!("eval-run-row-{index}")))
                .role(Role::Label)
                .aria_label(aria)
                .test_support()
                .w_full()
                .px_4()
                .py_2()
                .gap_3()
                .items_center()
                .rounded(px(8.))
                .bg(row_bg)
                .child(
                    h_flex()
                        .w(px(COL_LABEL))
                        .flex_shrink_0()
                        .gap_2()
                        .items_center()
                        .child(
                            div()
                                .text_xs()
                                .font_medium()
                                .text_color(label_fg)
                                .whitespace_nowrap()
                                .overflow_hidden()
                                .text_ellipsis()
                                .child(run.label.clone())
                                .test_text(run.label.clone()),
                        )
                        .when(current_row, |el| {
                            el.child(
                                div()
                                    .px_1p5()
                                    .rounded(px(6.))
                                    .bg(p.accent)
                                    .text_color(p.on_accent)
                                    .text_xs()
                                    .child("当前")
                                    .test_text("当前"),
                            )
                        }),
                )
                .child(
                    div()
                        .flex_1()
                        .min_w(px(COL_MODEL))
                        .text_xs()
                        .text_color(p.ink_2)
                        .whitespace_nowrap()
                        .overflow_hidden()
                        .text_ellipsis()
                        .child(run.model.clone())
                        .test_text(run.model.clone()),
                )
                .children(values.into_iter().map(|value| {
                    div()
                        .w(px(COL_MODEL))
                        .flex_shrink_0()
                        .text_right()
                        .text_xs()
                        .text_color(p.ink_2)
                        .child(value.clone())
                        .test_text(value)
                }))
        });

        v_flex()
            .id("eval-comparison")
            .w_full()
            .rounded(px(12.))
            .bg(p.surface)
            .border_1()
            .border_color(p.line)
            .child(
                h_flex()
                    .w_full()
                    .px_4()
                    .pt_4()
                    .pb_3()
                    .items_center()
                    .justify_between()
                    .gap_3()
                    .child(
                        div()
                            .id("eval-comparison-title")
                            .role(Role::Label)
                            .aria_label("预注册实验对比")
                            .test_support()
                            .text_size(px(15.))
                            .font_bold()
                            .text_color(p.ink)
                            .child("预注册实验对比")
                            .test_text("预注册实验对比"),
                    )
                    .child(
                        div()
                            .text_xs()
                            .text_color(p.ink_3)
                            .child(format!("当前展示：{}", current.label))
                            .test_text(format!("当前展示：{}", current.label)),
                    ),
            )
            .child(
                div()
                    .id("eval-table-scroll")
                    .w_full()
                    .overflow_x_scroll()
                    .track_scroll(table_scroll)
                    .child(
                        v_flex()
                            .min_w(px(760.))
                            .w_full()
                            .px_1()
                            .pb_2()
                            .gap_0p5()
                            .child(header)
                            .children(rows),
                    ),
            )
            .into_any_element()
    }

    fn render_type_bars(bars: &[TypeBar], current: &EvalRun, p: &PaperPalette) -> AnyElement {
        let rows = bars.iter().map(|bar| {
            h_flex()
                .id(SharedString::from(format!("eval-type-{}", bar.key)))
                .role(Role::Label)
                .aria_label(format!("{}：{}", bar.label, bar.text))
                .test_support()
                .w_full()
                .py_1p5()
                .gap_3()
                .items_center()
                .child(
                    div()
                        .w(px(170.))
                        .flex_shrink_0()
                        .text_xs()
                        .text_color(p.ink_2)
                        .whitespace_nowrap()
                        .overflow_hidden()
                        .text_ellipsis()
                        .child(bar.label.clone())
                        .test_text(bar.label.clone()),
                )
                .child(
                    div()
                        .id(SharedString::from(format!("eval-bar-track-{}", bar.key)))
                        .flex_1()
                        .min_w(px(80.))
                        .h(px(10.))
                        .rounded_full()
                        .bg(p.surface_2)
                        .overflow_hidden()
                        .when_some(bar.fraction, |el, fraction| {
                            el.child(
                                div()
                                    .h_full()
                                    .rounded_full()
                                    .bg(p.accent)
                                    .w(relative(fraction)),
                            )
                        }),
                )
                .child(
                    div()
                        .w(px(64.))
                        .flex_shrink_0()
                        .text_right()
                        .text_sm()
                        .font_medium()
                        .text_color(p.ink)
                        .child(bar.text.clone())
                        .test_text(bar.text.clone()),
                )
                .child(
                    div()
                        .w(px(150.))
                        .flex_shrink_0()
                        .text_right()
                        .text_xs()
                        .text_color(p.ink_3)
                        .whitespace_nowrap()
                        .child(bar.note.clone())
                        .test_text(bar.note.clone()),
                )
        });

        v_flex()
            .id("eval-by-type")
            .w_full()
            .rounded(px(12.))
            .bg(p.surface)
            .border_1()
            .border_color(p.line)
            .px_4()
            .pt_4()
            .pb_4()
            .gap_2()
            .child(
                h_flex()
                    .items_center()
                    .justify_between()
                    .gap_3()
                    .child(
                        div()
                            .id("eval-by-type-title")
                            .role(Role::Label)
                            .aria_label("分题型表现")
                            .test_support()
                            .text_size(px(15.))
                            .font_bold()
                            .text_color(p.ink)
                            .child("分题型表现")
                            .test_text("分题型表现"),
                    )
                    .child(
                        div()
                            .text_xs()
                            .text_color(p.ink_3)
                            .child(format!("当前展示：{}", current.label))
                            .test_text(format!("当前展示：{}", current.label)),
                    ),
            )
            .children(rows)
            .into_any_element()
    }

    fn render_runs_table(
        history: &[EvalRun],
        current: &EvalRun,
        runs_scroll: &ScrollHandle,
        p: &PaperPalette,
    ) -> AnyElement {
        let header_cells = ["模型", "开始时间", "题数", "状态"];
        let header = h_flex()
            .w_full()
            .px_4()
            .py_2()
            .gap_3()
            .items_center()
            .border_b_1()
            .border_color(p.line)
            .child(
                div()
                    .w(px(230.))
                    .flex_shrink_0()
                    .text_xs()
                    .font_medium()
                    .text_color(p.ink_3)
                    .child("运行"),
            )
            .child(
                div()
                    .flex_1()
                    .min_w(px(110.))
                    .text_xs()
                    .font_medium()
                    .text_color(p.ink_3)
                    .child(header_cells[0]),
            )
            .child(
                div()
                    .w(px(150.))
                    .flex_shrink_0()
                    .text_xs()
                    .font_medium()
                    .text_color(p.ink_3)
                    .child(header_cells[1]),
            )
            .child(
                div()
                    .w(px(56.))
                    .flex_shrink_0()
                    .text_right()
                    .text_xs()
                    .font_medium()
                    .text_color(p.ink_3)
                    .child(header_cells[2]),
            )
            .child(
                div()
                    .w(px(56.))
                    .flex_shrink_0()
                    .text_right()
                    .text_xs()
                    .font_medium()
                    .text_color(p.ink_3)
                    .child(header_cells[3]),
            );

        let rows = history.iter().enumerate().map(|(index, run)| {
            let current_row = is_current(run, current);
            let short = if run.short.trim().is_empty() {
                run.label.clone()
            } else {
                run.short.clone()
            };
            let started = format_timestamp(&run.started_at);
            let started = if started.is_empty() {
                "—".to_string()
            } else {
                started
            };
            let count = fmt_ratio(run.all.n, run.all.n);
            let status = if current_row { "当前" } else { "历史" };
            let status_fg = if current_row { p.accent_ink } else { p.ink_3 };
            h_flex()
                .id(SharedString::from(format!("eval-history-row-{index}")))
                .role(Role::Label)
                .aria_label(format!("{short} {started} {status}"))
                .test_support()
                .w_full()
                .px_4()
                .py_2()
                .gap_3()
                .items_center()
                .when(current_row, |el| el.bg(p.accent_soft).rounded(px(8.)))
                .child(
                    h_flex()
                        .w(px(230.))
                        .flex_shrink_0()
                        .gap_2()
                        .items_center()
                        .child(
                            div()
                                .text_xs()
                                .font_medium()
                                .text_color(if current_row { p.accent_ink } else { p.ink })
                                .child(short.clone())
                                .test_text(short.clone()),
                        )
                        .child(
                            div()
                                .text_xs()
                                .text_color(p.ink_3)
                                .whitespace_nowrap()
                                .overflow_hidden()
                                .text_ellipsis()
                                .child(run.label.clone())
                                .test_text(run.label.clone()),
                        ),
                )
                .child(
                    div()
                        .flex_1()
                        .min_w(px(110.))
                        .text_xs()
                        .text_color(p.ink_2)
                        .whitespace_nowrap()
                        .overflow_hidden()
                        .text_ellipsis()
                        .child(run.model.clone())
                        .test_text(run.model.clone()),
                )
                .child(
                    div()
                        .w(px(150.))
                        .flex_shrink_0()
                        .text_xs()
                        .text_color(p.ink_2)
                        .child(started.clone())
                        .test_text(started),
                )
                .child(
                    div()
                        .w(px(56.))
                        .flex_shrink_0()
                        .text_right()
                        .text_xs()
                        .text_color(p.ink_2)
                        .child(count.clone())
                        .test_text(count),
                )
                .child(
                    div()
                        .w(px(56.))
                        .flex_shrink_0()
                        .text_right()
                        .text_xs()
                        .font_medium()
                        .text_color(status_fg)
                        .child(status)
                        .test_text(status),
                )
        });

        v_flex()
            .id("eval-history")
            .w_full()
            .rounded(px(12.))
            .bg(p.surface)
            .border_1()
            .border_color(p.line)
            .child(
                h_flex()
                    .w_full()
                    .px_4()
                    .pt_4()
                    .pb_3()
                    .items_center()
                    .justify_between()
                    .child(
                        div()
                            .id("eval-history-title")
                            .role(Role::Label)
                            .aria_label("历史运行")
                            .test_support()
                            .text_size(px(15.))
                            .font_bold()
                            .text_color(p.ink)
                            .child("历史运行")
                            .test_text("历史运行"),
                    )
                    .child(
                        div()
                            .text_xs()
                            .text_color(p.ink_3)
                            .child(format!("共 {} 次运行", history.len()))
                            .test_text(format!("共 {} 次运行", history.len())),
                    ),
            )
            .child(
                div()
                    .id("eval-history-scroll")
                    .w_full()
                    .overflow_x_scroll()
                    .track_scroll(runs_scroll)
                    .child(
                        v_flex()
                            .min_w(px(620.))
                            .w_full()
                            .px_1()
                            .pb_2()
                            .gap_0p5()
                            .child(header)
                            .children(rows),
                    ),
            )
            .into_any_element()
    }

    fn render_content(
        &self,
        overview: &EvalOverview,
        p: &PaperPalette,
        cx: &mut Context<Self>,
    ) -> AnyElement {
        let history = &overview.history;
        let Some(current) = overview.current.as_ref().or_else(|| history.last()) else {
            return v_flex()
                .gap_4()
                .child(Self::render_page_head("评测", EMPTY_DESCRIPTION, p))
                .child(
                    v_flex()
                        .id("eval-empty")
                        .w_full()
                        .p_6()
                        .rounded(px(12.))
                        .bg(p.surface)
                        .border_1()
                        .border_color(p.line)
                        .gap_3()
                        .items_start()
                        .child(
                            div()
                                .text_sm()
                                .text_color(p.ink_2)
                                .child(EMPTY_HINT)
                                .test_text(EMPTY_HINT),
                        )
                        .child(Self::render_retry_button(cx)),
                )
                .into_any_element();
        };

        let baseline = baseline_run(history, current);
        let cards = build_cards(&current.all, baseline.map(|run| &run.all));
        let bars = build_type_bars(overview, current);

        v_flex()
            .gap_5()
            .child(Self::render_page_head("评测结果", PAGE_DESCRIPTION, p))
            .when_some(self.error.clone(), |el, message| {
                el.child(self.render_error_banner(&message, p, cx))
            })
            .child(Self::render_cards(&cards, p))
            .child(Self::render_comparison(
                history,
                current,
                &self.table_scroll,
                p,
            ))
            .child(Self::render_type_bars(&bars, current, p))
            .child(Self::render_runs_table(
                history,
                current,
                &self.runs_scroll,
                p,
            ))
            .into_any_element()
    }
}

impl Render for EvalView {
    fn render(&mut self, _window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let p = theme::palette(theme::current_appearance(cx));

        let body: AnyElement = if let Some(overview) = &self.data {
            self.render_content(overview, &p, cx)
        } else if self.loading {
            v_flex()
                .gap_4()
                .child(Self::render_page_head("评测", EMPTY_DESCRIPTION, &p))
                .child(
                    div()
                        .id("eval-loading")
                        .role(Role::Label)
                        .aria_label("正在读取评测摘要…")
                        .test_support()
                        .text_sm()
                        .text_color(p.ink_3)
                        .child("正在读取评测摘要…")
                        .test_text("正在读取评测摘要…"),
                )
                .into_any_element()
        } else if let Some(error) = &self.error {
            let message = format!("无法读取评测数据：{error}");
            v_flex()
                .gap_4()
                .child(Self::render_page_head("评测", EMPTY_DESCRIPTION, &p))
                .child(self.render_error_banner(&message, &p, cx))
                .into_any_element()
        } else if self.api.is_none() && !self.loaded {
            v_flex()
                .gap_4()
                .child(Self::render_page_head("评测", EMPTY_DESCRIPTION, &p))
                .child(
                    div()
                        .id("eval-loading")
                        .role(Role::Label)
                        .aria_label("正在连接本地服务…")
                        .test_support()
                        .text_sm()
                        .text_color(p.ink_3)
                        .child("正在连接本地服务…")
                        .test_text("正在连接本地服务…"),
                )
                .into_any_element()
        } else {
            v_flex()
                .gap_4()
                .child(Self::render_page_head("评测", EMPTY_DESCRIPTION, &p))
                .child(
                    v_flex()
                        .id("eval-empty")
                        .w_full()
                        .p_6()
                        .rounded(px(12.))
                        .bg(p.surface)
                        .border_1()
                        .border_color(p.line)
                        .gap_3()
                        .items_start()
                        .child(
                            div()
                                .text_sm()
                                .text_color(p.ink_2)
                                .child(EMPTY_HINT)
                                .test_text(EMPTY_HINT),
                        )
                        .child(Self::render_retry_button(cx)),
                )
                .into_any_element()
        };

        v_flex().size_full().min_h_0().child(
            div()
                .id("eval-scroll")
                .size_full()
                .overflow_y_scroll()
                .track_scroll(&self.page_scroll)
                .child(
                    // `flex_none` keeps the content at its natural height so the
                    // scroll container has an overflow range to scroll.
                    v_flex()
                        .flex_none()
                        .w_full()
                        .max_w(px(1120.))
                        .mx_auto()
                        .px_6()
                        .py_6()
                        .child(body),
                ),
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::api::EvalType;
    use std::collections::BTreeMap;

    fn metrics(answer_accuracy: f64, n_answerable: f64) -> EvalMetrics {
        EvalMetrics {
            n: 120.0,
            n_answerable,
            n_unanswerable: 0.0,
            answer_accuracy,
            ..Default::default()
        }
    }

    fn run(label: &str, short: &str, path: &str, all: EvalMetrics) -> EvalRun {
        EvalRun {
            label: label.to_string(),
            short: short.to_string(),
            path: path.to_string(),
            model: "m".to_string(),
            started_at: "2026-12-30T10:00:00Z".to_string(),
            all,
            by_type: BTreeMap::new(),
        }
    }

    #[test]
    fn missing_denominators_render_as_dash() {
        assert_eq!(fmt_pct(rate(0.0, 0.0)), "—");
        assert_eq!(fmt_pct(rate(f64::NAN, 10.0)), "—");
        assert_eq!(fmt_pct(rate(-1.0, 10.0)), "—");
        assert_eq!(fmt_pct(rate(0.5, 90.0)), "50.0%");
        assert_eq!(fmt_ratio(0.0, 0.0), "—");
        assert_eq!(fmt_ratio(42.0, 90.0), "42/90");
    }

    #[test]
    fn delta_pp_formats_sign_and_direction() {
        assert_eq!(
            delta_pp(Some(0.4), Some(0.482), false),
            ("+8.2 pp".to_string(), DeltaTone::Better)
        );
        assert_eq!(
            delta_pp(Some(0.4), Some(0.37), false),
            ("−3.0 pp".to_string(), DeltaTone::Worse)
        );
        // Lower is better for over-refusal: a negative delta is an improvement.
        assert_eq!(
            delta_pp(Some(0.5), Some(0.4), true),
            ("−10.0 pp".to_string(), DeltaTone::Better)
        );
        assert_eq!(
            delta_pp(Some(0.4), Some(0.5), true),
            ("+10.0 pp".to_string(), DeltaTone::Worse)
        );
        assert_eq!(
            delta_pp(Some(0.4), Some(0.4001), false),
            ("持平".to_string(), DeltaTone::Same)
        );
        assert_eq!(
            delta_pp(None, Some(0.4), false),
            ("—".to_string(), DeltaTone::Unknown)
        );
        assert_eq!(
            delta_pp(Some(0.4), None, false),
            ("—".to_string(), DeltaTone::Unknown)
        );
    }

    #[test]
    fn build_cards_uses_denominators_to_detect_missing_data() {
        let current = EvalMetrics {
            n: 120.0,
            n_answerable: 90.0,
            n_unanswerable: 30.0,
            answer_correct: 42.0,
            answer_accuracy: 0.4666,
            refusal_correct: 30.0,
            refusal_accuracy: 1.0,
            over_refusal_count: 39.0,
            over_refusal_rate: 0.4333,
            citation_valid_citations: 61.0,
            citation_proposed: 62.0,
            citation_valid_rate: 0.9838,
            ..Default::default()
        };
        let base = EvalMetrics {
            n: 120.0,
            n_answerable: 90.0,
            n_unanswerable: 30.0,
            answer_correct: 40.0,
            answer_accuracy: 0.4444,
            refusal_correct: 30.0,
            refusal_accuracy: 1.0,
            over_refusal_count: 40.0,
            over_refusal_rate: 0.4444,
            citation_valid_citations: 60.0,
            citation_proposed: 62.0,
            citation_valid_rate: 0.9677,
            ..Default::default()
        };
        let cards = build_cards(&current, Some(&base));
        assert_eq!(cards.len(), 4);
        assert_eq!(cards[0].value, "46.7%");
        assert_eq!(cards[0].sub, "42/90 可答题");
        assert_eq!(cards[0].tone, DeltaTone::Better);
        assert_eq!(cards[1].sub, "39/90 可答题");
        assert_eq!(cards[1].tone, DeltaTone::Better);
        assert_eq!(cards[2].sub, "61/62 条引用");
        assert_eq!(cards[3].value, "100.0%");
        assert_eq!(cards[3].sub, "30/30 不可答题");
        assert_eq!(cards[3].delta, "持平");

        // Empty metrics (n_* == 0) must not invent zero percentages.
        let empty = build_cards(&EvalMetrics::default(), None);
        for card in &empty {
            assert_eq!(card.value, "—", "card {} should be missing", card.id);
            assert_eq!(card.delta, "—");
            assert!(card.sub.starts_with("—"));
        }
    }

    #[test]
    fn baseline_is_skipped_when_only_the_current_run_exists() {
        let only = run("原始基线", "B", "eval_summary.json", metrics(0.4, 90.0));
        let history = vec![only.clone()];
        assert!(baseline_run(&history, &only).is_none());

        let first = run("原始基线", "B", "eval_summary.json", metrics(0.4, 90.0));
        let second = run(
            "H2 Unicode 引用",
            "H2",
            "experiments/h2/eval_summary.json",
            metrics(0.5, 90.0),
        );
        let history = vec![first.clone(), second.clone()];
        assert_eq!(
            baseline_run(&history, &second).map(|r| r.label.as_str()),
            Some("原始基线")
        );
        // If the current run is the first entry, there is nothing to compare against.
        assert!(baseline_run(&history, &first).is_none());
        assert!(is_current(&second, &second));
        assert!(!is_current(&first, &second));
    }

    #[test]
    fn comparison_values_show_dash_for_missing_metrics() {
        // Answerable run: the accuracy column is meaningful, the unanswerable
        // column has no denominator and must render as "—".
        let answerable = run("r", "r", "p", metrics(0.5, 90.0));
        let values = comparison_values(&answerable);
        assert_eq!(values[0], "50.0%");
        assert_eq!(values[1], "0.0%");
        assert_eq!(values[2], "—");
        assert_eq!(values[3], "—");

        // No metrics at all (all denominators zero): every column is missing.
        let empty = comparison_values(&run("e", "e", "p", EvalMetrics::default()));
        assert_eq!(empty, ["—", "—", "—", "—"]);
    }

    #[test]
    fn type_bars_use_refusal_accuracy_for_unanswerable() {
        let mut by_type = BTreeMap::new();
        by_type.insert(
            "simple".to_string(),
            EvalMetrics {
                n_answerable: 50.0,
                answer_correct: 28.0,
                answer_accuracy: 0.56,
                refusal_accuracy: 0.0,
                ..Default::default()
            },
        );
        by_type.insert(
            "unanswerable".to_string(),
            EvalMetrics {
                n_unanswerable: 30.0,
                refusal_correct: 30.0,
                refusal_accuracy: 1.0,
                answer_accuracy: 0.0,
                ..Default::default()
            },
        );
        let mut run = run("r", "r", "p", metrics(0.5, 90.0));
        run.by_type = by_type;
        let overview = EvalOverview {
            history: vec![run.clone()],
            current: Some(run.clone()),
            types: vec![
                EvalType {
                    key: "simple".to_string(),
                    label: "单跳 simple".to_string(),
                },
                EvalType {
                    key: "multi_hop".to_string(),
                    label: "多跳 multi_hop".to_string(),
                },
                EvalType {
                    key: "unanswerable".to_string(),
                    label: "不可答 unanswerable".to_string(),
                },
            ],
        };
        let bars = build_type_bars(&overview, &run);
        assert_eq!(bars.len(), 3);
        assert_eq!(bars[0].text, "56.0%");
        assert_eq!(bars[0].note, "答案准确率 · 28/50");
        assert_eq!(bars[0].fraction, Some(0.56));
        // Missing type: no bar, dash text.
        assert_eq!(bars[1].text, "—");
        assert_eq!(bars[1].fraction, None);
        assert_eq!(bars[2].text, "100.0%");
        assert_eq!(bars[2].note, "拒答率 · 30/30");
    }

    #[test]
    fn format_timestamp_trims_iso_value() {
        assert_eq!(format_timestamp("2026-12-30T10:00:00Z"), "2026-12-30 10:00");
        assert_eq!(format_timestamp(""), "");
    }
}
