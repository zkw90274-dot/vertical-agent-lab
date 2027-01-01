//! 回答卡渲染：五态回答卡（已回答 / 无命中 / 证据不足 / 引用未通过校验 /
//! 解析失败）、正文 `[S1]` 锚点、引用卡片、被拒引用、缺失项与过程折叠
//! （命中、耗时、Tokens、成本、raw_answer）。
//!
//! 本模块只做「纯数据 → 元素」的渲染与纯逻辑（状态映射、内联引用解析、耗时
//! 格式化、文本截断），所有状态变更通过调用方传入的回调完成。

use std::collections::HashMap;
use std::rc::Rc;

use gpui_kit::assets::IconName;
use gpui_kit::base::TestTextExt as _;
use gpui_kit::component::button::{Button, ButtonVariants as _};
use gpui_kit::component::spinner::Spinner;
use gpui_kit::component::{Icon, Sizable as _, StyledExt as _, h_flex, v_flex};
use gpui_kit::prelude::FluentBuilder as _;
use gpui_kit::{
    AnyElement, App, ClickEvent, Hsla, InteractiveElement as _, IntoElement, ParentElement as _,
    Role, SharedString, StatefulInteractiveElement as _, Styled as _, TestSupportExt as _, Window,
    div, px,
};

use crate::api::models::{AskResult, Citation, Hit, Meta, PhaseInfo, StateCopy};
use crate::ui::shell::ClickHandler;
use crate::ui::theme::PaperPalette;

/// 点击某一条通过校验的引用；参数是 `result.citations` 中的下标。
pub type CitationHandler = Rc<dyn Fn(usize, &ClickEvent, &mut Window, &mut App)>;

/// 过程折叠里 raw_answer 默认展示的最大字符数（超出时折叠，可展开全部）。
pub const RAW_PREVIEW_CHARS: usize = 1500;

/// 校验口径说明（与 Python 引擎 `desk.VALIDATION_SCOPE_NOTE` 一致）。
pub const VALIDATION_SCOPE_NOTE: &str = "校验口径：引文须为所引页原文的连续子串（忽略空白与排版差异）。\
“通过校验”只说明原文已定位，不代表结论一定正确。";

// ---------------------------------------------------------------------------
// 五态映射
// ---------------------------------------------------------------------------

/// 五种用户可见的回答状态，永不合并显示。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ResultState {
    Answered,
    NoHits,
    Insufficient,
    CitationsRejected,
    ParseError,
}

impl ResultState {
    /// 按后端约定顺序列出全部状态。
    #[allow(dead_code)]
    pub const ALL: [ResultState; 5] = [
        ResultState::Answered,
        ResultState::NoHits,
        ResultState::Insufficient,
        ResultState::CitationsRejected,
        ResultState::ParseError,
    ];

    /// 后端 `state` 字段的稳定键。
    pub fn key(self) -> &'static str {
        match self {
            ResultState::Answered => "answered",
            ResultState::NoHits => "no_hits",
            ResultState::Insufficient => "insufficient",
            ResultState::CitationsRejected => "citations_rejected",
            ResultState::ParseError => "parse_error",
        }
    }

    /// 从稳定键解析状态。
    pub fn from_key(key: &str) -> Option<Self> {
        match key.trim() {
            "answered" => Some(ResultState::Answered),
            "no_hits" => Some(ResultState::NoHits),
            "insufficient" => Some(ResultState::Insufficient),
            "citations_rejected" => Some(ResultState::CitationsRejected),
            "parse_error" => Some(ResultState::ParseError),
            _ => None,
        }
    }

    /// 优先使用后端给出的 `state`；缺失或未知时按与 `desk.result_state`
    /// 相同的口径从标志位推断。
    pub fn classify(result: &AskResult) -> Self {
        if let Some(state) = Self::from_key(&result.state) {
            return state;
        }
        if result.parse_error {
            return ResultState::ParseError;
        }
        if result.hits.is_empty() || result.errors.iter().any(|err| err.contains("no_hits")) {
            return ResultState::NoHits;
        }
        if result.refused {
            if result.citations.is_empty() && !result.rejected_citations.is_empty() {
                return ResultState::CitationsRejected;
            }
            return ResultState::Insufficient;
        }
        if !result.sufficient && result.citations.is_empty() {
            return ResultState::Insufficient;
        }
        ResultState::Answered
    }

    /// 默认徽章文案（与 `desk.RESULT_STATE_COPY[*]["label"]` 一致）。
    pub fn default_label(self) -> &'static str {
        match self {
            ResultState::Answered => "已回答",
            ResultState::NoHits => "检索无命中",
            ResultState::Insufficient => "证据不足",
            ResultState::CitationsRejected => "引用未通过校验",
            ResultState::ParseError => "解析失败",
        }
    }

    /// 默认标题文案。
    pub fn default_head(self) -> &'static str {
        match self {
            ResultState::Answered => "回答",
            ResultState::NoHits => "未检索到相关片段",
            ResultState::Insufficient => "证据不足",
            ResultState::CitationsRejected => "引用未通过校验",
            ResultState::ParseError => "模型输出无法解析",
        }
    }

    /// 默认语义色。
    pub fn default_tone(self) -> Tone {
        match self {
            ResultState::Answered => Tone::Success,
            ResultState::NoHits | ResultState::Insufficient | ResultState::CitationsRejected => {
                Tone::Warning
            }
            ResultState::ParseError => Tone::Error,
        }
    }

    /// 该状态没有正文时的兜底文案（与 `desk.display_answer` 一致）。
    pub fn fallback_text(self) -> &'static str {
        match self {
            ResultState::Answered => "（空回答）",
            ResultState::NoHits => {
                "本次检索没有命中任何数据手册片段，未调用模型生成回答。可以改问法、换型号/同义词后重试。"
            }
            ResultState::Insufficient => "证据不足，无法回答。",
            ResultState::CitationsRejected => {
                "模型给出了答案，但引用均未通过原文校验（引文不是所引页原文的连续子串），\
因此未采信该回答。展开“被拒引用”可查看原因。"
            }
            ResultState::ParseError => {
                "模型输出无法解析为预期 JSON，本次未采信任何内容，已按安全拒答处理。\
可以重试；若持续出现，请在过程明细中查看解析错误。"
            }
        }
    }
}

/// 状态语义色。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Tone {
    Success,
    Warning,
    Error,
}

impl Tone {
    /// 解析后端 `tone` 字段（`success` / `warning` / `error`）。
    pub fn from_key(key: &str) -> Option<Self> {
        match key.trim() {
            "success" | "ok" | "green" => Some(Tone::Success),
            "warning" | "warn" | "amber" => Some(Tone::Warning),
            "error" | "danger" | "red" => Some(Tone::Error),
            _ => None,
        }
    }

    /// `(前景色, 柔和底色)`。
    pub fn colors(self, p: &PaperPalette) -> (Hsla, Hsla) {
        match self {
            Tone::Success => (p.green, p.green_soft),
            Tone::Warning => (p.amber, p.amber_soft),
            Tone::Error => (p.red, p.red_soft),
        }
    }
}

/// 解析后的状态展示文案。
#[derive(Debug, Clone, PartialEq)]
pub struct StateView {
    pub state: ResultState,
    pub label: String,
    pub badge: String,
    pub head: String,
    pub tone: Tone,
}

fn first_non_empty(candidates: &[&str]) -> Option<String> {
    candidates
        .iter()
        .map(|value| value.trim())
        .find(|value| !value.is_empty())
        .map(str::to_string)
}

/// 从 result 字段与 `/api/meta` 的 `states` 文案中解析展示信息：
/// 后端返回的字段优先，其次 meta 文案，最后使用内置默认。
pub fn resolve_state(result: &AskResult, meta: Option<&Meta>) -> StateView {
    let state = ResultState::classify(result);
    let copy: Option<&StateCopy> = meta.and_then(|meta| meta.states.get(state.key()));
    let label = first_non_empty(&[
        &result.state_label,
        copy.map(|c| c.label.as_str()).unwrap_or(""),
        copy.map(|c| c.badge.as_str()).unwrap_or(""),
        state.default_label(),
    ])
    .unwrap_or_else(|| state.default_label().to_string());
    let badge = first_non_empty(&[
        copy.map(|c| c.badge.as_str()).unwrap_or(""),
        copy.map(|c| c.label.as_str()).unwrap_or(""),
        &result.state_label,
        state.default_label(),
    ])
    .unwrap_or_else(|| state.default_label().to_string());
    let head = first_non_empty(&[
        &result.state_head,
        copy.map(|c| c.head.as_str()).unwrap_or(""),
        state.default_head(),
    ])
    .unwrap_or_else(|| state.default_head().to_string());
    let tone = Tone::from_key(&result.state_tone)
        .or_else(|| copy.and_then(|c| Tone::from_key(&c.tone)))
        .unwrap_or_else(|| state.default_tone());
    StateView {
        state,
        label,
        badge,
        head,
        tone,
    }
}

/// 回答正文：优先 `display_answer`，其次 `answer`，最后按状态兜底。
pub fn answer_text(result: &AskResult) -> String {
    let state = ResultState::classify(result);
    first_non_empty(&[&result.display_answer, &result.answer])
        .unwrap_or_else(|| state.fallback_text().to_string())
}

// ---------------------------------------------------------------------------
// 内联引用解析
// ---------------------------------------------------------------------------

/// 正文中的一个片段：普通文本或已通过校验的引用锚点。
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum InlineSegment {
    Text(String),
    Citation {
        /// 原文中的 `[S1]` 形式标记。
        token: String,
        /// 来源编号（如 `S1`）。
        source_id: String,
        /// `result.citations` 中的下标。
        citation_index: usize,
    },
}

/// 内联引用的解析结果。
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct InlineCitations {
    pub segments: Vec<InlineSegment>,
    /// 所有带 `source_id` 的已校验引用下标（保持原顺序）。
    pub indexed: Vec<usize>,
    /// 正文中已出现锚点的引用下标（按首次出现顺序去重）。
    pub anchored: Vec<usize>,
    /// 未被正文锚定的引用下标；仅当正文完全没有锚点时作为尾部徽章渲染。
    pub trailing: Vec<usize>,
}

/// 解析正文中的 `[S<数字>]` 标记。只有能在 `citations` 中找到对应
/// `source_id` 的标记才会变成锚点，其他一律保留为普通文本，
/// 绝不伪造不存在的引用。
pub fn parse_inline_citations(text: &str, citations: &[Citation]) -> InlineCitations {
    let mut by_source: HashMap<&str, usize> = HashMap::new();
    let mut indexed = Vec::new();
    for (index, citation) in citations.iter().enumerate() {
        let source_id = citation.source_id.trim();
        if source_id.is_empty() {
            continue;
        }
        indexed.push(index);
        by_source.entry(source_id).or_insert(index);
    }

    if indexed.is_empty() || text.is_empty() {
        let segments = if text.is_empty() {
            Vec::new()
        } else {
            vec![InlineSegment::Text(text.to_string())]
        };
        return InlineCitations {
            segments,
            trailing: indexed.clone(),
            indexed,
            anchored: Vec::new(),
        };
    }

    let mut segments = Vec::new();
    let mut anchored: Vec<usize> = Vec::new();
    let bytes = text.as_bytes();
    let mut cursor = 0usize;
    let mut last = 0usize;
    while cursor < bytes.len() {
        if bytes[cursor] == b'[' && cursor + 1 < bytes.len() && bytes[cursor + 1] == b'S' {
            let mut digits_end = cursor + 2;
            while digits_end < bytes.len() && bytes[digits_end].is_ascii_digit() {
                digits_end += 1;
            }
            if digits_end > cursor + 2 && digits_end < bytes.len() && bytes[digits_end] == b']' {
                let source_id = &text[cursor + 1..digits_end];
                if let Some(&citation_index) = by_source.get(source_id) {
                    if cursor > last {
                        segments.push(InlineSegment::Text(text[last..cursor].to_string()));
                    }
                    segments.push(InlineSegment::Citation {
                        token: text[cursor..=digits_end].to_string(),
                        source_id: source_id.to_string(),
                        citation_index,
                    });
                    if !anchored.contains(&citation_index) {
                        anchored.push(citation_index);
                    }
                    last = digits_end + 1;
                    cursor = digits_end + 1;
                    continue;
                }
            }
        }
        cursor += 1;
    }
    if last < text.len() {
        segments.push(InlineSegment::Text(text[last..].to_string()));
    }

    let trailing: Vec<usize> = indexed
        .iter()
        .copied()
        .filter(|index| !anchored.contains(index))
        .collect();
    InlineCitations {
        segments,
        indexed,
        anchored,
        trailing,
    }
}

// ---------------------------------------------------------------------------
// 格式化与文案
// ---------------------------------------------------------------------------

/// 耗时：`< 1 s` 显示毫秒，`>= 1 s` 显示两位小数的秒；无效值显示 `—`。
pub fn format_ms(value: f64) -> String {
    if !value.is_finite() || value < 0.0 {
        return "—".to_string();
    }
    if value >= 1000.0 {
        format!("{:.2} s", value / 1000.0)
    } else {
        format!("{:.0} ms", value.round())
    }
}

/// 成本：`<= 0` 或无效值显示 `—`，否则显示 5 位小数美元。
pub fn format_cost(value: f64) -> String {
    if !value.is_finite() || value <= 0.0 {
        "—".to_string()
    } else {
        format!("${value:.5}")
    }
}

/// Tokens：`输入 / 输出（共 N）`；两者都为 0 时显示 `—`。
pub fn format_tokens(prompt: u64, completion: u64) -> String {
    if prompt == 0 && completion == 0 {
        "—".to_string()
    } else {
        format!(
            "{prompt} / {completion}（共 {}）",
            prompt.saturating_add(completion)
        )
    }
}

/// 模型短名：取 `/` 之后的部分；空值显示 `—`。
pub fn short_model(model: &str) -> String {
    let trimmed = model.trim();
    if trimmed.is_empty() {
        return "—".to_string();
    }
    trimmed
        .rsplit('/')
        .next()
        .filter(|part| !part.is_empty())
        .unwrap_or(trimmed)
        .to_string()
}

/// 被拒原因的中文解释（后端 reason 为英文键或英文描述）。
pub fn rejection_explanation(reason: &str) -> String {
    let low = reason.trim().to_lowercase();
    if low.is_empty() {
        return "未通过校验".to_string();
    }
    if low.contains("not a substring") {
        return "引文不是所引页原文的连续子串".to_string();
    }
    if low.contains("unknown source_id") {
        return "引用了不存在的来源编号".to_string();
    }
    if low.contains("quote too short") {
        return "引文过短，无法核对".to_string();
    }
    if low.contains("quote too long") {
        return "引文过长，超出校验限制".to_string();
    }
    if low.contains("not a string") {
        return "引文格式无效".to_string();
    }
    if low.contains("not an object") {
        return "引用格式无效".to_string();
    }
    reason.trim().to_string()
}

/// 按字符（而非字节）截断；返回 `(文本, 是否截断)`，截断时追加省略号。
pub fn truncate_chars(text: &str, max_chars: usize) -> (String, bool) {
    if text.chars().count() <= max_chars {
        return (text.to_string(), false);
    }
    let mut out: String = text.chars().take(max_chars).collect();
    out.push('…');
    (out, true)
}

/// 过程折叠标题栏摘要：`检索命中 3 · 校验 2 通过 / 1 被拒 · 820 ms`。
pub fn trace_summary(result: &AskResult) -> String {
    let rejected = result.rejected_citations.len();
    let mut summary = format!(
        "检索命中 {} · 校验 {} 通过",
        result.hits.len(),
        result.citations.len()
    );
    if rejected > 0 {
        summary.push_str(&format!(" / {rejected} 被拒"));
    }
    if result.latency_ms.is_finite() && result.latency_ms > 0.0 {
        summary.push_str(&format!(" · {}", format_ms(result.latency_ms)));
    }
    summary
}

/// 加载阶段的中文标签（meta 未就绪时回退到内置默认）。
pub fn phase_label(phases: &[PhaseInfo], key: &str) -> String {
    if let Some(found) = phases.iter().find(|phase| phase.key == key) {
        if !found.label.trim().is_empty() {
            return found.label.clone();
        }
    }
    match key {
        "retrieve" => "检索".to_string(),
        "generate" => "生成".to_string(),
        "verify" => "校验".to_string(),
        "done" => "完成".to_string(),
        other => other.to_string(),
    }
}

/// 加载阶段进行中的提示文案。
pub fn busy_copy(meta: Option<&Meta>, key: &str) -> String {
    if let Some(text) = meta.and_then(|meta| meta.phase_busy.get(key)) {
        if !text.trim().is_empty() {
            return text.clone();
        }
    }
    match key {
        "retrieve" => "正在检索片段…".to_string(),
        "generate" => "正在生成回答…".to_string(),
        "verify" => "正在校验引用…".to_string(),
        "done" => "正在收尾…".to_string(),
        _ => "正在处理…".to_string(),
    }
}

/// 加载阶段列表：meta 未提供时回退到内置的 retrieve / generate / verify / done。
pub fn phase_list(meta: Option<&Meta>) -> Vec<PhaseInfo> {
    if let Some(meta) = meta {
        if !meta.phases.is_empty() {
            return meta.phases.clone();
        }
    }
    [
        ("retrieve", "检索"),
        ("generate", "生成"),
        ("verify", "校验"),
        ("done", "完成"),
    ]
    .into_iter()
    .map(|(key, label)| PhaseInfo {
        key: key.to_string(),
        label: label.to_string(),
    })
    .collect()
}

// ---------------------------------------------------------------------------
// 正文渲染（按行 + 内联锚点）
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq)]
enum Piece {
    Text(String),
    Anchor {
        source_id: String,
        index: usize,
        token: String,
    },
}

type Line = Vec<Piece>;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum BlockKind {
    Paragraph,
    Heading(usize),
    Bullet,
    Numbered,
    Code,
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct Block {
    kind: BlockKind,
    /// 列表/编号的标记，例如 `•` 或 `1.`。
    marker: String,
    lines: Vec<Line>,
}

fn line_plain_text(line: &Line) -> String {
    let mut text = String::new();
    for piece in line {
        match piece {
            Piece::Text(value) => text.push_str(value),
            Piece::Anchor { token, .. } => text.push_str(token),
        }
    }
    text
}

/// 去掉行首的 ASCII 前缀（如 `### `、`- `），只处理首个 Text 片段。
fn strip_line_prefix(line: &Line, prefix_bytes: usize) -> Line {
    let mut out = Vec::with_capacity(line.len());
    let mut remaining = prefix_bytes;
    for piece in line {
        match piece {
            Piece::Text(value) if remaining > 0 => {
                let take = remaining.min(value.len());
                let rest = &value[take..];
                remaining -= take;
                if !rest.is_empty() {
                    out.push(Piece::Text(rest.to_string()));
                }
            }
            other => out.push(other.clone()),
        }
    }
    out
}

fn numbered_prefix_len(plain: &str) -> Option<usize> {
    let bytes = plain.as_bytes();
    let mut i = 0;
    while i < bytes.len() && bytes[i].is_ascii_digit() && i < 4 {
        i += 1;
    }
    if i > 0 && i + 1 < bytes.len() && bytes[i] == b'.' && bytes[i + 1] == b' ' {
        Some(i + 2)
    } else {
        None
    }
}

fn segments_to_lines(segments: Vec<InlineSegment>) -> Vec<Line> {
    let mut lines: Vec<Line> = Vec::new();
    let mut current: Line = Vec::new();
    for segment in segments {
        match segment {
            InlineSegment::Text(text) => {
                let mut rest = text.as_str();
                while let Some(pos) = rest.find('\n') {
                    let (head, tail) = rest.split_at(pos);
                    if !head.is_empty() {
                        current.push(Piece::Text(head.to_string()));
                    }
                    lines.push(std::mem::take(&mut current));
                    rest = &tail[1..];
                }
                if !rest.is_empty() {
                    current.push(Piece::Text(rest.to_string()));
                }
            }
            InlineSegment::Citation {
                token,
                source_id,
                citation_index,
            } => current.push(Piece::Anchor {
                source_id,
                index: citation_index,
                token,
            }),
        }
    }
    lines.push(current);
    lines
}

fn flush_block(blocks: &mut Vec<Block>, current: &mut Option<Block>) {
    if let Some(block) = current.take() {
        blocks.push(block);
    }
}

fn parse_blocks(lines: Vec<Line>) -> Vec<Block> {
    let mut blocks: Vec<Block> = Vec::new();
    let mut current: Option<Block> = None;
    let mut in_code = false;

    for line in lines {
        let plain = line_plain_text(&line);
        let trimmed = plain.trim();
        if in_code {
            if trimmed.starts_with("```") {
                in_code = false;
                flush_block(&mut blocks, &mut current);
            } else if let Some(block) = current.as_mut() {
                block.lines.push(line);
            }
            continue;
        }
        if trimmed.starts_with("```") {
            flush_block(&mut blocks, &mut current);
            in_code = true;
            current = Some(Block {
                kind: BlockKind::Code,
                marker: String::new(),
                lines: Vec::new(),
            });
            continue;
        }
        if trimmed.is_empty() {
            flush_block(&mut blocks, &mut current);
            continue;
        }
        let leading_ws = plain.len() - plain.trim_start().len();
        let after_ws = &plain[leading_ws..];
        if after_ws.starts_with('#') {
            let level = after_ws.bytes().take_while(|b| *b == b'#').count();
            if (1..=4).contains(&level) && after_ws.as_bytes().get(level) == Some(&b' ') {
                flush_block(&mut blocks, &mut current);
                let stripped = strip_line_prefix(&line, leading_ws + level + 1);
                blocks.push(Block {
                    kind: BlockKind::Heading(level),
                    marker: String::new(),
                    lines: vec![stripped],
                });
                continue;
            }
        }
        let bullet_prefix = ["- ", "* ", "• "]
            .iter()
            .find(|marker| after_ws.starts_with(**marker));
        if let Some(marker) = bullet_prefix {
            flush_block(&mut blocks, &mut current);
            let stripped = strip_line_prefix(&line, leading_ws + marker.len());
            blocks.push(Block {
                kind: BlockKind::Bullet,
                marker: "•".to_string(),
                lines: vec![stripped],
            });
            continue;
        }
        if let Some(prefix_len) = numbered_prefix_len(after_ws) {
            flush_block(&mut blocks, &mut current);
            let marker = after_ws[..prefix_len].trim().to_string();
            let stripped = strip_line_prefix(&line, leading_ws + prefix_len);
            blocks.push(Block {
                kind: BlockKind::Numbered,
                marker,
                lines: vec![stripped],
            });
            continue;
        }
        match current.as_mut() {
            Some(block) if block.kind == BlockKind::Paragraph => block.lines.push(line),
            _ => {
                flush_block(&mut blocks, &mut current);
                current = Some(Block {
                    kind: BlockKind::Paragraph,
                    marker: String::new(),
                    lines: vec![line],
                });
            }
        }
    }
    flush_block(&mut blocks, &mut current);
    // 未闭合的代码块也按代码块收尾；空代码块直接丢弃。
    blocks.retain(|block| !block.lines.is_empty());
    blocks
}

fn render_pieces(
    pieces: &[Piece],
    turn_index: usize,
    anchor_counter: &mut usize,
    on_open_citation: &CitationHandler,
    p: &PaperPalette,
) -> Vec<AnyElement> {
    let mut out: Vec<AnyElement> = Vec::new();
    for piece in pieces {
        match piece {
            Piece::Text(value) => {
                if !value.is_empty() {
                    out.push(div().child(value.clone()).into_any_element());
                }
            }
            Piece::Anchor {
                source_id,
                index,
                token,
            } => {
                let anchor_no = *anchor_counter;
                *anchor_counter += 1;
                let handler = Rc::clone(on_open_citation);
                let citation_index = *index;
                let accent_soft = p.accent_soft;
                let accent_ink = p.accent_ink;
                let accent = p.accent;
                let token_text = token.clone();
                out.push(
                    div()
                        .id(SharedString::from(format!(
                            "turn-{turn_index}-anchor-{anchor_no}"
                        )))
                        .role(Role::Button)
                        .aria_label(format!("查看引用 {source_id}"))
                        .test_support()
                        .px(px(3.))
                        .rounded(px(4.))
                        .bg(accent_soft)
                        .text_color(accent_ink)
                        .font_medium()
                        .cursor_pointer()
                        .hover(move |style| style.bg(accent).text_color(accent_soft))
                        .child(token.clone())
                        .test_text(token_text)
                        .on_click(move |ev, window, cx| handler(citation_index, ev, window, cx))
                        .into_any_element(),
                );
            }
        }
    }
    out
}

fn render_answer_body(
    turn_index: usize,
    result: &AskResult,
    p: &PaperPalette,
    on_open_citation: &CitationHandler,
) -> Vec<AnyElement> {
    let text = answer_text(result);
    let mut inline = parse_inline_citations(&text, &result.citations);
    // 正文没有锚点时，在末尾追加已通过校验的引用徽章（不臆造逐句对应）。
    if inline.anchored.is_empty() {
        for &citation_index in &inline.trailing {
            if let Some(citation) = result.citations.get(citation_index) {
                let source_id = citation.source_id.trim();
                if source_id.is_empty() {
                    continue;
                }
                if let Some(InlineSegment::Text(last)) = inline.segments.last_mut() {
                    last.push(' ');
                } else {
                    inline.segments.push(InlineSegment::Text(" ".to_string()));
                }
                inline.segments.push(InlineSegment::Citation {
                    token: format!("[{source_id}]"),
                    source_id: source_id.to_string(),
                    citation_index,
                });
            }
        }
    }

    let blocks = parse_blocks(segments_to_lines(inline.segments));
    let mut anchor_counter = 0usize;
    let mut out: Vec<AnyElement> = Vec::new();
    for block in blocks {
        match block.kind {
            BlockKind::Heading(level) => {
                let size = if level <= 2 { 16.0 } else { 15.0 };
                let mut pieces: Vec<AnyElement> = Vec::new();
                for line in &block.lines {
                    pieces.extend(render_pieces(
                        line,
                        turn_index,
                        &mut anchor_counter,
                        on_open_citation,
                        p,
                    ));
                }
                out.push(
                    h_flex()
                        .w_full()
                        .flex_wrap()
                        .items_center()
                        .gap_1()
                        .pt_1()
                        .text_size(px(size))
                        .font_semibold()
                        .text_color(p.ink)
                        .children(pieces)
                        .into_any_element(),
                );
            }
            BlockKind::Paragraph => {
                let mut rows: Vec<AnyElement> = Vec::new();
                for line in &block.lines {
                    let pieces =
                        render_pieces(line, turn_index, &mut anchor_counter, on_open_citation, p);
                    rows.push(
                        h_flex()
                            .w_full()
                            .flex_wrap()
                            .items_center()
                            .gap_1()
                            .children(pieces)
                            .into_any_element(),
                    );
                }
                out.push(
                    v_flex()
                        .w_full()
                        .gap_1()
                        .text_size(px(14.))
                        .line_height(px(24.))
                        .text_color(p.ink)
                        .children(rows)
                        .into_any_element(),
                );
            }
            BlockKind::Bullet | BlockKind::Numbered => {
                let mut pieces: Vec<AnyElement> = Vec::new();
                for line in &block.lines {
                    pieces.extend(render_pieces(
                        line,
                        turn_index,
                        &mut anchor_counter,
                        on_open_citation,
                        p,
                    ));
                }
                out.push(
                    h_flex()
                        .w_full()
                        .items_start()
                        .gap_2()
                        .pl_2()
                        .text_size(px(14.))
                        .line_height(px(24.))
                        .text_color(p.ink)
                        .child(
                            div()
                                .flex_shrink_0()
                                .text_color(p.ink_3)
                                .child(block.marker.clone()),
                        )
                        .child(
                            h_flex()
                                .flex_1()
                                .min_w_0()
                                .flex_wrap()
                                .items_center()
                                .gap_1()
                                .children(pieces),
                        )
                        .into_any_element(),
                );
            }
            BlockKind::Code => {
                let mut rows: Vec<AnyElement> = Vec::new();
                for line in &block.lines {
                    let pieces =
                        render_pieces(line, turn_index, &mut anchor_counter, on_open_citation, p);
                    rows.push(
                        h_flex()
                            .w_full()
                            .flex_wrap()
                            .items_center()
                            .gap_1()
                            .children(pieces)
                            .into_any_element(),
                    );
                }
                out.push(
                    v_flex()
                        .w_full()
                        .gap_1()
                        .px_3()
                        .py_2()
                        .rounded(px(8.))
                        .bg(p.surface_2)
                        .text_xs()
                        .line_height(px(20.))
                        .text_color(p.ink_2)
                        .children(rows)
                        .into_any_element(),
                );
            }
        }
    }
    out
}

// ---------------------------------------------------------------------------
// 回答卡
// ---------------------------------------------------------------------------

/// 渲染回答卡所需的全部数据与回调。
pub struct AnswerCardProps<'a> {
    pub index: usize,
    pub result: &'a AskResult,
    pub meta: Option<&'a Meta>,
    pub trace_open: bool,
    pub raw_open: bool,
    pub history_id: Option<&'a str>,
    pub saved_at: Option<&'a str>,
    pub from_history: bool,
    pub on_toggle_trace: ClickHandler,
    pub on_toggle_raw: ClickHandler,
    pub on_open_citation: CitationHandler,
    pub on_open_diagnostics: ClickHandler,
}

/// 回答卡：状态头 + 回答正文 + 引用卡片 + 被拒/缺失 + 过程折叠。
pub fn render_answer_card(props: AnswerCardProps<'_>, p: &PaperPalette) -> AnyElement {
    let AnswerCardProps {
        index,
        result,
        meta,
        trace_open,
        raw_open,
        history_id,
        saved_at,
        from_history,
        on_toggle_trace,
        on_toggle_raw,
        on_open_citation,
        on_open_diagnostics,
    } = props;
    let state_view = resolve_state(result, meta);
    let (tone_fg, tone_bg) = state_view.tone.colors(p);

    let history_id = history_id
        .or(result.history_id.as_deref())
        .map(str::trim)
        .filter(|value| !value.is_empty());
    let saved_at = saved_at
        .or(result.saved_at.as_deref())
        .map(str::trim)
        .filter(|value| !value.is_empty());

    let header = h_flex()
        .w_full()
        .items_center()
        .justify_between()
        .gap_2()
        .child(
            h_flex()
                .items_center()
                .gap_2()
                .min_w_0()
                .child(
                    div()
                        .id(SharedString::from(format!("turn-{index}-state")))
                        .role(Role::Label)
                        .aria_label(state_view.label.clone())
                        .test_support()
                        .flex_shrink_0()
                        .px_2()
                        .py(px(2.))
                        .rounded_full()
                        .bg(tone_bg)
                        .text_color(tone_fg)
                        .text_xs()
                        .font_medium()
                        .child(state_view.badge.clone())
                        .test_text(state_view.label.clone()),
                )
                .child(
                    div()
                        .id(SharedString::from(format!("turn-{index}-state-head")))
                        .role(Role::Label)
                        .aria_label(state_view.head.clone())
                        .test_support()
                        .min_w_0()
                        .text_sm()
                        .font_semibold()
                        .text_color(p.ink)
                        .child(state_view.head.clone())
                        .test_text(state_view.head.clone()),
                ),
        )
        .child(
            Button::new(SharedString::from(format!("turn-{index}-diagnostics")))
                .ghost()
                .small()
                .icon(IconName::PanelRightOpen)
                .label("运行诊断")
                .tooltip("查看本次运行诊断")
                .on_click(move |ev, window, cx| on_open_diagnostics(ev, window, cx)),
        );

    let history_line = if history_id.is_some() || saved_at.is_some() || from_history {
        let mut parts: Vec<String> = Vec::new();
        if from_history {
            parts.push("来自历史记录".to_string());
        }
        if let Some(id) = history_id {
            parts.push(format!("history_id · {id}"));
        }
        if let Some(at) = saved_at {
            parts.push(format!("saved_at · {at}"));
        }
        let text = parts.join(" · ");
        Some(
            div()
                .id(SharedString::from(format!("turn-{index}-history-meta")))
                .role(Role::Label)
                .aria_label(text.clone())
                .test_support()
                .text_xs()
                .text_color(p.ink_3)
                .child(text.clone())
                .test_text(text),
        )
    } else {
        None
    };

    let body_text = answer_text(result);
    let body_children = render_answer_body(index, result, p, &on_open_citation);
    let citations_section = render_citations(index, result, p, &on_open_citation);
    let rejected_section = render_rejected(index, result, p);
    let missing_section = render_missing(index, result, p);
    let trace = render_trace(
        index,
        result,
        TraceProps {
            open: trace_open,
            raw_open,
            history_id,
            saved_at,
            on_toggle_trace,
            on_toggle_raw,
        },
        p,
    );

    v_flex()
        .w_full()
        .gap_3()
        .p_4()
        .rounded(px(14.))
        .bg(p.surface)
        .border_1()
        .border_color(p.line)
        .child(header)
        .when_some(history_line, |this, line| this.child(line))
        .child(
            div()
                .id(SharedString::from(format!("turn-{index}-answer-text")))
                .role(Role::Label)
                .aria_label(body_text.clone())
                .test_support()
                .w_full()
                .child(v_flex().w_full().gap_2().children(body_children))
                .test_text(body_text),
        )
        .when_some(citations_section, |this, section| this.child(section))
        .when_some(rejected_section, |this, section| this.child(section))
        .when_some(missing_section, |this, section| this.child(section))
        .child(trace)
        .into_any_element()
}

fn section_title(id: SharedString, text: String, p: &PaperPalette) -> AnyElement {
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

fn render_citations(
    turn_index: usize,
    result: &AskResult,
    p: &PaperPalette,
    on_open_citation: &CitationHandler,
) -> Option<AnyElement> {
    if result.citations.is_empty() {
        return None;
    }
    let mut cards: Vec<AnyElement> = Vec::new();
    for (citation_index, citation) in result.citations.iter().enumerate() {
        cards.push(render_citation_card(
            turn_index,
            citation_index,
            citation,
            p,
            on_open_citation,
        ));
    }
    Some(
        v_flex()
            .id(SharedString::from(format!("turn-{turn_index}-citations")))
            .w_full()
            .gap_2()
            .child(section_title(
                SharedString::from(format!("turn-{turn_index}-citations-title")),
                format!("通过校验的引用（{}）", result.citations.len()),
                p,
            ))
            .children(cards)
            .into_any_element(),
    )
}

fn render_citation_card(
    turn_index: usize,
    citation_index: usize,
    citation: &Citation,
    p: &PaperPalette,
    on_open_citation: &CitationHandler,
) -> AnyElement {
    let source_id = {
        let trimmed = citation.source_id.trim();
        if trimmed.is_empty() {
            "摘录".to_string()
        } else {
            trimmed.to_string()
        }
    };
    let doc_name = {
        let trimmed = citation.doc.trim();
        if trimmed.is_empty() {
            "未知文档".to_string()
        } else {
            trimmed.to_string()
        }
    };
    let doc_line = format!("{doc_name} · p.{}", citation.page);
    let aria = format!("查看引用 {source_id}：{doc_name} 第 {} 页", citation.page);
    let quote = citation.quote.trim().to_string();
    let handler = Rc::clone(on_open_citation);
    let accent_soft = p.accent_soft;
    let accent_ink = p.accent_ink;
    let hover_bg = p.hover;

    let mut card = v_flex()
        .id(SharedString::from(format!(
            "turn-{turn_index}-citation-{citation_index}"
        )))
        .role(Role::Button)
        .aria_label(aria)
        .test_support()
        .w_full()
        .gap_1()
        .px_3()
        .py_2()
        .rounded(px(10.))
        .bg(p.surface_2)
        .border_1()
        .border_color(p.line)
        .cursor_pointer()
        .hover(move |style| style.bg(hover_bg))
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
                        .min_w_0()
                        .child(
                            div()
                                .id(SharedString::from(format!(
                                    "turn-{turn_index}-citation-{citation_index}-badge"
                                )))
                                .role(Role::Label)
                                .aria_label(source_id.clone())
                                .test_support()
                                .flex_shrink_0()
                                .px_2()
                                .py(px(1.))
                                .rounded(px(6.))
                                .bg(accent_soft)
                                .text_color(accent_ink)
                                .text_xs()
                                .font_semibold()
                                .child(source_id.clone())
                                .test_text(source_id.clone()),
                        )
                        .child(
                            div()
                                .id(SharedString::from(format!(
                                    "turn-{turn_index}-citation-{citation_index}-doc"
                                )))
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
                    Icon::new(IconName::ChevronRight)
                        .size(px(14.))
                        .text_color(p.ink_3),
                ),
        );
    if !quote.is_empty() {
        card = card.child(
            div()
                .id(SharedString::from(format!(
                    "turn-{turn_index}-citation-{citation_index}-quote"
                )))
                .role(Role::Label)
                .aria_label(quote.clone())
                .test_support()
                .text_xs()
                .line_height(px(20.))
                .text_color(p.ink_3)
                .child(format!("“{quote}”"))
                .test_text(quote),
        );
    }
    card.on_click(move |ev, window, cx| handler(citation_index, ev, window, cx))
        .into_any_element()
}

fn render_rejected(turn_index: usize, result: &AskResult, p: &PaperPalette) -> Option<AnyElement> {
    if result.rejected_citations.is_empty() {
        return None;
    }
    let mut rows: Vec<AnyElement> = Vec::new();
    for (rejected_index, rejected) in result.rejected_citations.iter().enumerate() {
        let source_id = rejected
            .source_id
            .as_deref()
            .map(str::trim)
            .filter(|value| !value.is_empty())
            .unwrap_or("未编号")
            .to_string();
        let doc = rejected
            .doc
            .as_deref()
            .map(str::trim)
            .filter(|value| !value.is_empty())
            .map(|doc| match rejected.page {
                Some(page) => format!("{doc} · p.{page}"),
                None => doc.to_string(),
            });
        let quote = rejected
            .quote
            .as_deref()
            .map(str::trim)
            .filter(|value| !value.is_empty())
            .map(|quote| truncate_chars(quote, 160).0);
        let reason = rejection_explanation(rejected.reason.as_deref().unwrap_or(""));
        let mut summary = format!("{source_id}：{reason}");
        if let Some(doc) = &doc {
            summary.push_str(&format!("（{doc}）"));
        }

        let mut row = v_flex()
            .id(SharedString::from(format!(
                "turn-{turn_index}-rejected-{rejected_index}"
            )))
            .role(Role::Label)
            .aria_label(summary.clone())
            .test_support()
            .w_full()
            .gap_1()
            .px_3()
            .py_2()
            .rounded(px(10.))
            .bg(p.red_soft)
            .child(
                h_flex()
                    .items_center()
                    .gap_2()
                    .flex_wrap()
                    .child(
                        div()
                            .flex_shrink_0()
                            .px_2()
                            .py(px(1.))
                            .rounded(px(6.))
                            .bg(p.red)
                            .text_color(p.surface)
                            .text_xs()
                            .font_semibold()
                            .child(source_id),
                    )
                    .child(
                        div()
                            .text_xs()
                            .text_color(p.red)
                            .child(reason.clone())
                            .test_text(reason),
                    )
                    .when_some(doc, |this, doc| {
                        this.child(div().text_xs().text_color(p.ink_3).child(doc))
                    }),
            );
        if let Some(quote) = quote {
            row = row.child(
                div()
                    .text_xs()
                    .text_color(p.ink_2)
                    .child(format!("“{quote}”")),
            );
        }
        rows.push(row.into_any_element());
    }
    Some(
        v_flex()
            .id(SharedString::from(format!("turn-{turn_index}-rejected")))
            .w_full()
            .gap_2()
            .child(section_title(
                SharedString::from(format!("turn-{turn_index}-rejected-title")),
                format!("被拒引用（{}）", result.rejected_citations.len()),
                p,
            ))
            .children(rows)
            .into_any_element(),
    )
}

fn render_missing(turn_index: usize, result: &AskResult, p: &PaperPalette) -> Option<AnyElement> {
    if result.missing.is_empty() {
        return None;
    }
    let text = result.missing.join("；");
    Some(
        v_flex()
            .id(SharedString::from(format!("turn-{turn_index}-missing")))
            .role(Role::Label)
            .aria_label(format!("缺失项：{text}"))
            .test_support()
            .w_full()
            .gap_1()
            .px_3()
            .py_2()
            .rounded(px(10.))
            .bg(p.amber_soft)
            .child(
                div()
                    .text_xs()
                    .font_medium()
                    .text_color(p.amber)
                    .child(format!("缺失项（{}）", result.missing.len())),
            )
            .children(result.missing.iter().enumerate().map(|(i, item)| {
                div()
                    .id(SharedString::from(format!("turn-{turn_index}-missing-{i}")))
                    .test_support()
                    .text_xs()
                    .text_color(p.ink_2)
                    .child(format!("· {}", item.trim()))
                    .test_text(item.trim().to_string())
            }))
            .into_any_element(),
    )
}

// ---------------------------------------------------------------------------
// 过程折叠
// ---------------------------------------------------------------------------

struct TraceProps<'a> {
    open: bool,
    raw_open: bool,
    history_id: Option<&'a str>,
    saved_at: Option<&'a str>,
    on_toggle_trace: ClickHandler,
    on_toggle_raw: ClickHandler,
}

fn key_value_row(
    id: SharedString,
    label: &'static str,
    value: String,
    p: &PaperPalette,
) -> AnyElement {
    h_flex()
        .id(id)
        .role(Role::Label)
        .aria_label(format!("{label}：{value}"))
        .test_support()
        .w_full()
        .items_start()
        .gap_2()
        .child(
            div()
                .flex_shrink_0()
                .w(px(84.))
                .text_xs()
                .text_color(p.ink_3)
                .child(label),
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
        .into_any_element()
}

fn render_hit_row(index: usize, hit_index: usize, hit: &Hit, p: &PaperPalette) -> AnyElement {
    let doc_line = format!(
        "{} · p.{} · score {:.3}",
        if hit.doc.trim().is_empty() {
            "未知文档"
        } else {
            hit.doc.trim()
        },
        hit.page,
        hit.score
    );
    let excerpt = truncate_chars(hit.citation.trim(), 160).0;
    let mut row = v_flex()
        .id(SharedString::from(format!("turn-{index}-hit-{hit_index}")))
        .role(Role::Label)
        .aria_label(format!("命中 {}：{doc_line}", hit_index + 1))
        .test_support()
        .w_full()
        .gap_1()
        .px_2()
        .py_1()
        .rounded(px(6.))
        .bg(p.surface_2)
        .child(
            div()
                .text_xs()
                .font_medium()
                .text_color(p.ink_2)
                .child(doc_line),
        );
    if !excerpt.is_empty() {
        row = row.child(
            div()
                .text_xs()
                .line_height(px(18.))
                .text_color(p.ink_3)
                .child(excerpt),
        );
    }
    row.into_any_element()
}

fn render_trace(
    index: usize,
    result: &AskResult,
    props: TraceProps<'_>,
    p: &PaperPalette,
) -> AnyElement {
    let TraceProps {
        open,
        raw_open,
        history_id,
        saved_at,
        on_toggle_trace,
        on_toggle_raw,
    } = props;
    let summary = trace_summary(result);
    let toggle = Rc::clone(&on_toggle_trace);
    let expanded_label = if open { "收起" } else { "展开" };

    let header = h_flex()
        .id(SharedString::from(format!("turn-{index}-trace-toggle")))
        .role(Role::Button)
        .aria_label(format!("处理过程（{expanded_label}）：{summary}"))
        .test_support()
        .w_full()
        .items_center()
        .gap_2()
        .py_1()
        .cursor_pointer()
        .child(
            Icon::new(if open {
                IconName::ChevronDown
            } else {
                IconName::ChevronRight
            })
            .size(px(14.))
            .text_color(p.ink_3),
        )
        .child(
            div()
                .flex_shrink_0()
                .text_xs()
                .font_medium()
                .text_color(p.ink_2)
                .child("处理过程"),
        )
        .child(
            div()
                .id(SharedString::from(format!("turn-{index}-trace-summary")))
                .role(Role::Label)
                .aria_label(summary.clone())
                .test_support()
                .min_w_0()
                .text_xs()
                .text_color(p.ink_3)
                .child(summary.clone())
                .test_text(summary),
        )
        .on_click(move |ev, window, cx| toggle(ev, window, cx));

    let mut panel = v_flex()
        .id(SharedString::from(format!("turn-{index}-trace")))
        .w_full()
        .gap_2()
        .pt_2()
        .border_t_1()
        .border_color(p.line)
        .child(
            h_flex().w_full().items_center().justify_between().child(
                div()
                    .text_xs()
                    .font_medium()
                    .text_color(p.ink_3)
                    .child("耗时与用量"),
            ),
        )
        .child(key_value_row(
            SharedString::from(format!("turn-{index}-trace-total")),
            "总耗时",
            format!(
                "{}（检索 {} · 生成 {}）",
                format_ms(result.latency_ms),
                format_ms(result.retrieval_ms),
                format_ms(result.llm_ms)
            ),
            p,
        ))
        .child(key_value_row(
            SharedString::from(format!("turn-{index}-trace-tokens")),
            "Tokens",
            format_tokens(result.prompt_tokens, result.completion_tokens),
            p,
        ))
        .child(key_value_row(
            SharedString::from(format!("turn-{index}-trace-cost")),
            "成本",
            format_cost(result.cost_usd),
            p,
        ))
        .child(key_value_row(
            SharedString::from(format!("turn-{index}-trace-model")),
            "模型",
            if result.model.trim().is_empty() {
                "—".to_string()
            } else {
                result.model.trim().to_string()
            },
            p,
        ));
    if !result.validation_scope.trim().is_empty() {
        panel = panel.child(key_value_row(
            SharedString::from(format!("turn-{index}-trace-scope")),
            "校验口径",
            result.validation_scope.trim().to_string(),
            p,
        ));
    }
    if let Some(history_id) = history_id {
        panel = panel.child(key_value_row(
            SharedString::from(format!("turn-{index}-trace-history-id")),
            "history_id",
            history_id.to_string(),
            p,
        ));
    }
    if let Some(saved_at) = saved_at {
        panel = panel.child(key_value_row(
            SharedString::from(format!("turn-{index}-trace-saved-at")),
            "saved_at",
            saved_at.to_string(),
            p,
        ));
    }

    // 命中列表
    if result.hits.is_empty() {
        panel = panel.child(section_title(
            SharedString::from(format!("turn-{index}-hits-title")),
            "命中列表：无".to_string(),
            p,
        ));
    } else {
        panel = panel.child(section_title(
            SharedString::from(format!("turn-{index}-hits-title")),
            format!("命中列表（{}）", result.hits.len()),
            p,
        ));
        panel = panel.child(
            v_flex().w_full().gap_1().children(
                result
                    .hits
                    .iter()
                    .enumerate()
                    .map(|(hit_index, hit)| render_hit_row(index, hit_index, hit, p)),
            ),
        );
    }

    // 被拒引用明细
    if !result.rejected_citations.is_empty() {
        panel = panel.child(section_title(
            SharedString::from(format!("turn-{index}-trace-rejected-title")),
            format!("被拒原因（{}）", result.rejected_citations.len()),
            p,
        ));
        panel = panel.child(
            v_flex()
                .w_full()
                .gap_1()
                .children(result.rejected_citations.iter().enumerate().map(
                    |(rejected_index, rejected)| {
                        let source_id = rejected
                            .source_id
                            .as_deref()
                            .map(str::trim)
                            .filter(|value| !value.is_empty())
                            .unwrap_or("未编号");
                        let reason =
                            rejection_explanation(rejected.reason.as_deref().unwrap_or(""));
                        let text = format!("{source_id}：{reason}");
                        div()
                            .id(SharedString::from(format!(
                                "turn-{index}-trace-rejected-{rejected_index}"
                            )))
                            .role(Role::Label)
                            .aria_label(text.clone())
                            .test_support()
                            .text_xs()
                            .text_color(p.red)
                            .child(text.clone())
                            .test_text(text)
                    },
                )),
        );
    }

    // 缺失项与错误
    if !result.missing.is_empty() {
        panel = panel.child(section_title(
            SharedString::from(format!("turn-{index}-trace-missing-title")),
            format!("缺失项（{}）", result.missing.len()),
            p,
        ));
        panel = panel.child(
            v_flex()
                .w_full()
                .gap_1()
                .children(result.missing.iter().map(|item| {
                    div()
                        .text_xs()
                        .text_color(p.amber)
                        .child(format!("· {}", item.trim()))
                })),
        );
    }
    if !result.errors.is_empty() {
        panel = panel.child(section_title(
            SharedString::from(format!("turn-{index}-trace-errors-title")),
            format!("错误 / 备注（{}）", result.errors.len()),
            p,
        ));
        panel = panel.child(
            v_flex()
                .w_full()
                .gap_1()
                .children(result.errors.iter().map(|item| {
                    div()
                        .text_xs()
                        .text_color(p.ink_3)
                        .child(format!("· {}", item.trim()))
                })),
        );
    }

    // 原始输出 raw_answer
    let raw = result.raw_answer.trim().to_string();
    let raw_chars = raw.chars().count();
    let raw_truncated = raw_chars > RAW_PREVIEW_CHARS;
    let raw_toggle = Rc::clone(&on_toggle_raw);
    let mut raw_header = h_flex().w_full().items_center().justify_between().child(
        div()
            .text_xs()
            .font_medium()
            .text_color(p.ink_3)
            .child(format!("原始输出（{raw_chars} 字）")),
    );
    if raw_truncated {
        raw_header = raw_header.child(
            Button::new(SharedString::from(format!("turn-{index}-raw-toggle")))
                .ghost()
                .small()
                .label(if raw_open {
                    "收起原文"
                } else {
                    "展开原文"
                })
                .accessibility_label(if raw_open {
                    "收起原始输出"
                } else {
                    "展开原始输出"
                })
                .on_click(move |ev, window, cx| raw_toggle(ev, window, cx)),
        );
    }
    panel = panel.child(raw_header);
    if raw.is_empty() {
        panel = panel.child(div().text_xs().text_color(p.ink_3).child("（无原始输出）"));
    } else {
        let shown = if raw_open {
            raw
        } else {
            truncate_chars(&raw, RAW_PREVIEW_CHARS).0
        };
        panel = panel.child(
            div()
                .id(SharedString::from(format!("turn-{index}-raw-answer")))
                .role(Role::Label)
                .aria_label("原始输出")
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
                .child(shown.clone())
                .test_text(shown),
        );
    }

    let mut trace = v_flex()
        .w_full()
        .gap_2()
        .pt_2()
        .border_t_1()
        .border_color(p.line)
        .child(header);
    if open {
        trace = trace.child(panel);
    }
    trace.into_any_element()
}

// ---------------------------------------------------------------------------
// 加载 / 错误 / 取消卡
// ---------------------------------------------------------------------------

/// 渲染加载卡所需的实时状态（全部来自真实的 SSE 阶段事件与耗时）。
pub struct LoadingCardProps<'a> {
    pub index: usize,
    pub phases: &'a [PhaseInfo],
    pub phase: Option<&'a str>,
    /// 已收到的阶段键（按顺序）。
    pub seen_phases: &'a [String],
    pub phase_detail: &'a str,
    pub busy_text: &'a str,
    pub phase_elapsed_ms: f64,
    pub total_elapsed_ms: f64,
    pub turn_id: Option<&'a str>,
}

/// 加载卡：真实阶段步进（检索 / 生成 / 校验）+ 当前阶段与总耗时，不伪造进度百分比。
pub fn render_loading_card(props: LoadingCardProps<'_>, p: &PaperPalette) -> AnyElement {
    let LoadingCardProps {
        index,
        phases,
        phase,
        seen_phases,
        phase_detail,
        busy_text,
        phase_elapsed_ms,
        total_elapsed_ms,
        turn_id,
    } = props;

    let chips: Vec<AnyElement> = phases
        .iter()
        .map(|info| {
            let is_current = phase == Some(info.key.as_str());
            let is_done = !is_current && seen_phases.iter().any(|seen| seen == &info.key);
            let (fg, bg, icon, state_text) = if is_current {
                (
                    p.accent_ink,
                    p.accent_soft,
                    IconName::LoaderCircle,
                    "进行中",
                )
            } else if is_done {
                (p.green, p.green_soft, IconName::Check, "已完成")
            } else {
                (p.ink_3, p.surface_2, IconName::Circle, "等待")
            };
            let label = if info.label.trim().is_empty() {
                phase_label(phases, &info.key)
            } else {
                info.label.clone()
            };
            h_flex()
                .id(SharedString::from(format!(
                    "turn-{index}-phase-chip-{}",
                    info.key
                )))
                .role(Role::Label)
                .aria_label(format!("{label}：{state_text}"))
                .test_support()
                .items_center()
                .gap_1()
                .px_2()
                .py(px(3.))
                .rounded_full()
                .bg(bg)
                .text_color(fg)
                .text_xs()
                .child(Icon::new(icon).size(px(12.)))
                .child(label.clone())
                .test_text(format!("{label} {state_text}"))
                .into_any_element()
        })
        .collect();

    let elapsed = format!(
        "当前阶段 {} · 总用时 {}",
        format_ms(phase_elapsed_ms),
        format_ms(total_elapsed_ms)
    );
    let mut elapsed_text = elapsed.clone();
    if let Some(id) = turn_id.filter(|id| !id.trim().is_empty()) {
        elapsed_text.push_str(&format!(" · turn {id}"));
    }

    v_flex()
        .id(SharedString::from(format!("turn-{index}-loading")))
        .role(Role::Status)
        .aria_label(busy_text.to_string())
        .test_support()
        .w_full()
        .gap_3()
        .p_4()
        .rounded(px(14.))
        .bg(p.surface)
        .border_1()
        .border_color(p.line)
        .child(
            h_flex()
                .items_center()
                .gap_2()
                .child(Spinner::new().small().color(p.accent))
                .child(
                    div()
                        .id(SharedString::from(format!("turn-{index}-phase")))
                        .role(Role::Label)
                        .aria_label(busy_text.to_string())
                        .test_support()
                        .text_sm()
                        .font_medium()
                        .text_color(p.ink)
                        .child(busy_text.to_string())
                        .test_text(busy_text.to_string()),
                ),
        )
        .child(
            h_flex()
                .w_full()
                .items_center()
                .flex_wrap()
                .gap_1()
                .children(chips),
        )
        .when(!phase_detail.trim().is_empty(), |this| {
            this.child(
                div()
                    .id(SharedString::from(format!("turn-{index}-phase-detail")))
                    .role(Role::Label)
                    .aria_label(phase_detail.to_string())
                    .test_support()
                    .text_xs()
                    .text_color(p.ink_3)
                    .child(phase_detail.to_string())
                    .test_text(phase_detail.to_string()),
            )
        })
        .child(
            div()
                .id(SharedString::from(format!("turn-{index}-elapsed")))
                .role(Role::Label)
                .aria_label(elapsed_text.clone())
                .test_support()
                .text_xs()
                .text_color(p.ink_3)
                .child(elapsed_text.clone())
                .test_text(elapsed_text),
        )
        .into_any_element()
}

/// 错误卡：展示友好文案（来自 SSE error / 本地传输错误）。
pub fn render_error_card(turn_index: usize, message: &str, p: &PaperPalette) -> AnyElement {
    h_flex()
        .id(SharedString::from(format!("turn-{turn_index}-error")))
        .role(Role::Alert)
        .aria_label(message.to_string())
        .test_support()
        .w_full()
        .items_start()
        .gap_3()
        .p_4()
        .rounded(px(14.))
        .bg(p.red_soft)
        .border_1()
        .border_color(p.red)
        .child(
            Icon::new(IconName::CircleAlert)
                .size(px(18.))
                .text_color(p.red),
        )
        .child(
            v_flex()
                .min_w_0()
                .flex_1()
                .gap_1()
                .child(
                    div()
                        .text_sm()
                        .font_semibold()
                        .text_color(p.red)
                        .child("回答失败"),
                )
                .child(
                    div()
                        .id(SharedString::from(format!("turn-{turn_index}-error-text")))
                        .role(Role::Label)
                        .aria_label(message.to_string())
                        .test_support()
                        .text_sm()
                        .line_height(px(22.))
                        .text_color(p.ink)
                        .child(message.to_string())
                        .test_text(message.to_string()),
                ),
        )
        .into_any_element()
}

/// 取消卡：用户主动停止后展示。
pub fn render_cancelled_card(turn_index: usize, p: &PaperPalette) -> AnyElement {
    let text = "已停止生成 · 本次回答未完成，可修改问题后重新发送。";
    h_flex()
        .id(SharedString::from(format!("turn-{turn_index}-cancelled")))
        .role(Role::Status)
        .aria_label(text)
        .test_support()
        .w_full()
        .items_center()
        .gap_2()
        .p_4()
        .rounded(px(14.))
        .bg(p.surface_2)
        .border_1()
        .border_color(p.line)
        .child(
            Icon::new(IconName::CircleStop)
                .size(px(16.))
                .text_color(p.ink_3),
        )
        .child(
            div()
                .text_sm()
                .text_color(p.ink_2)
                .child(text)
                .test_text(text),
        )
        .into_any_element()
}

// ---------------------------------------------------------------------------
// 测试
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::api::models::{RejectedCitation, StateCopy};

    fn citation(source_id: &str, doc: &str, page: u32, quote: &str) -> Citation {
        Citation {
            doc: doc.to_string(),
            page,
            quote: quote.to_string(),
            source_id: source_id.to_string(),
        }
    }

    fn text_of(segments: &[InlineSegment]) -> String {
        segments
            .iter()
            .map(|segment| match segment {
                InlineSegment::Text(text) => text.clone(),
                InlineSegment::Citation { token, .. } => token.clone(),
            })
            .collect()
    }

    #[test]
    fn state_keys_round_trip() {
        for state in ResultState::ALL {
            assert_eq!(ResultState::from_key(state.key()), Some(state));
        }
        assert_eq!(ResultState::from_key("unknown"), None);
        assert_eq!(
            ResultState::from_key(" answered "),
            Some(ResultState::Answered)
        );
    }

    #[test]
    fn classify_prefers_backend_state_key() {
        let result = AskResult {
            state: "citations_rejected".to_string(),
            hits: vec![Hit::default()],
            citations: vec![citation("S1", "a.pdf", 1, "q")],
            ..Default::default()
        };
        assert_eq!(
            ResultState::classify(&result),
            ResultState::CitationsRejected
        );
    }

    #[test]
    fn classify_falls_back_to_flags() {
        let mut result = AskResult::default();
        assert_eq!(ResultState::classify(&result), ResultState::NoHits);
        result.hits = vec![Hit::default()];
        // 默认 sufficient=false 且无引用 → 证据不足；标记充分后才算已回答
        assert_eq!(ResultState::classify(&result), ResultState::Insufficient);
        result.sufficient = true;
        assert_eq!(ResultState::classify(&result), ResultState::Answered);
        result.parse_error = true;
        assert_eq!(ResultState::classify(&result), ResultState::ParseError);
        result.parse_error = false;
        result.refused = true;
        result.rejected_citations = vec![RejectedCitation::default()];
        assert_eq!(
            ResultState::classify(&result),
            ResultState::CitationsRejected
        );
        result.rejected_citations.clear();
        assert_eq!(ResultState::classify(&result), ResultState::Insufficient);
        result.refused = false;
        result.sufficient = false;
        assert_eq!(ResultState::classify(&result), ResultState::Insufficient);
    }

    #[test]
    fn resolve_state_uses_backend_then_meta_then_defaults() {
        let mut result = AskResult {
            state: "answered".to_string(),
            ..Default::default()
        };
        let mut meta = Meta::default();
        meta.states.insert(
            "answered".to_string(),
            StateCopy {
                head: "meta-head".into(),
                badge: "meta-badge".into(),
                tone: "warning".into(),
                icon: String::new(),
                label: "meta-label".into(),
            },
        );
        // 只有 meta 时使用 meta 文案。
        let view = resolve_state(&result, Some(&meta));
        assert_eq!(view.label, "meta-label");
        assert_eq!(view.badge, "meta-badge");
        assert_eq!(view.head, "meta-head");
        assert_eq!(view.tone, Tone::Warning);

        // 后端字段优先于 meta。
        result.state_label = "后端标签".into();
        result.state_head = "后端标题".into();
        result.state_tone = "success".into();
        let view = resolve_state(&result, Some(&meta));
        assert_eq!(view.label, "后端标签");
        assert_eq!(view.head, "后端标题");
        assert_eq!(view.tone, Tone::Success);

        // 全空时回退到内置默认。
        result.state = "parse_error".into();
        result.state_label.clear();
        result.state_head.clear();
        result.state_tone.clear();
        let view = resolve_state(&result, None);
        assert_eq!(view.state, ResultState::ParseError);
        assert_eq!(view.label, "解析失败");
        assert_eq!(view.head, "模型输出无法解析");
        assert_eq!(view.tone, Tone::Error);
    }

    #[test]
    fn answer_text_prefers_display_answer_then_fallback() {
        let mut result = AskResult {
            display_answer: "展示回答".into(),
            answer: "原始回答".into(),
            ..Default::default()
        };
        assert_eq!(answer_text(&result), "展示回答");
        result.display_answer.clear();
        assert_eq!(answer_text(&result), "原始回答");
        result.answer.clear();
        result.state = "no_hits".into();
        assert_eq!(answer_text(&result), ResultState::NoHits.fallback_text());
    }

    #[test]
    fn inline_citations_become_anchors_only_when_verified() {
        let citations = vec![
            citation("S1", "a.pdf", 3, "esr"),
            citation("S2", "b.pdf", 5, "vdd"),
        ];
        let parsed = parse_inline_citations("第一句 [S1]，第二句 [S9]，重复 [S1]。", &citations);
        assert_eq!(parsed.anchored, vec![0]);
        assert_eq!(parsed.trailing, vec![1]);
        assert_eq!(parsed.indexed, vec![0, 1]);
        assert_eq!(
            text_of(&parsed.segments),
            "第一句 [S1]，第二句 [S9]，重复 [S1]。"
        );
        assert!(matches!(
            &parsed.segments[1],
            InlineSegment::Citation { source_id, citation_index: 0, .. } if source_id == "S1"
        ));
        // 不存在的 [S9] 保留为普通文本，不产生锚点。
        assert!(
            parsed
                .segments
                .iter()
                .any(|segment| matches!(segment, InlineSegment::Text(t) if t.contains("[S9]")))
        );
    }

    #[test]
    fn inline_citations_without_any_anchor_are_all_trailing() {
        let citations = vec![
            citation("S1", "a.pdf", 3, "esr"),
            citation("", "b.pdf", 5, "vdd"),
            citation("S2", "c.pdf", 9, "id"),
        ];
        let parsed = parse_inline_citations("没有任何标记的回答。", &citations);
        assert!(parsed.anchored.is_empty());
        assert_eq!(parsed.indexed, vec![0, 2]);
        assert_eq!(parsed.trailing, vec![0, 2]);
        assert_eq!(parsed.segments.len(), 1);
        assert_eq!(
            parsed.segments[0],
            InlineSegment::Text("没有任何标记的回答。".into())
        );
    }

    #[test]
    fn inline_citations_multibyte_text_and_partial_anchors() {
        let citations = vec![
            citation("S1", "a.pdf", 1, "q1"),
            citation("S2", "b.pdf", 2, "q2"),
        ];
        let parsed = parse_inline_citations("参数 [S2] 满足要求。", &citations);
        assert_eq!(parsed.anchored, vec![1]);
        assert_eq!(parsed.trailing, vec![0]);
        match &parsed.segments[..] {
            [
                InlineSegment::Text(head),
                InlineSegment::Citation {
                    token,
                    source_id,
                    citation_index,
                },
                InlineSegment::Text(tail),
            ] => {
                assert_eq!(head, "参数 ");
                assert_eq!(token, "[S2]");
                assert_eq!(source_id, "S2");
                assert_eq!(*citation_index, 1);
                assert_eq!(tail, " 满足要求。");
            }
            other => panic!("unexpected segments: {other:?}"),
        }
        // 空文本
        let empty = parse_inline_citations("", &citations);
        assert!(empty.segments.is_empty());
        assert_eq!(empty.trailing, vec![0, 1]);
        // 空引用列表
        let none = parse_inline_citations("参数 [S1]", &[]);
        assert_eq!(none.segments, vec![InlineSegment::Text("参数 [S1]".into())]);
        assert!(none.trailing.is_empty());
    }

    #[test]
    fn inline_tokens_like_s_and_long_digits() {
        let citations = vec![citation("S12", "a.pdf", 1, "q")];
        let parsed = parse_inline_citations("[S] [Sx] [S12] [S123]", &citations);
        assert_eq!(parsed.anchored, vec![0]);
        let tokens: Vec<&str> = parsed
            .segments
            .iter()
            .filter_map(|segment| match segment {
                InlineSegment::Citation { token, .. } => Some(token.as_str()),
                _ => None,
            })
            .collect();
        assert_eq!(tokens, vec!["[S12]"]);
        assert_eq!(text_of(&parsed.segments), "[S] [Sx] [S12] [S123]");
    }

    #[test]
    fn format_helpers() {
        assert_eq!(format_ms(f64::NAN), "—");
        assert_eq!(format_ms(-1.0), "—");
        assert_eq!(format_ms(0.0), "0 ms");
        assert_eq!(format_ms(819.6), "820 ms");
        assert_eq!(format_ms(1500.0), "1.50 s");
        assert_eq!(format_cost(0.0), "—");
        assert_eq!(format_cost(f64::INFINITY), "—");
        assert_eq!(format_cost(0.0012345), "$0.00123");
        assert_eq!(format_tokens(0, 0), "—");
        assert_eq!(format_tokens(120, 80), "120 / 80（共 200）");
        assert_eq!(short_model(""), "—");
        assert_eq!(short_model("deepseek-ai/DeepSeek-V3"), "DeepSeek-V3");
        assert_eq!(short_model("gpt-4o"), "gpt-4o");
    }

    #[test]
    fn truncate_chars_respects_unicode() {
        let (out, cut) = truncate_chars("数据手册阅读台", 4);
        assert_eq!(out, "数据手册…");
        assert!(cut);
        let (same, cut) = truncate_chars("abc", 3);
        assert_eq!(same, "abc");
        assert!(!cut);
    }

    #[test]
    fn rejection_reasons_are_explained_in_chinese() {
        assert_eq!(
            rejection_explanation("quote is not a substring of cited page text"),
            "引文不是所引页原文的连续子串"
        );
        assert_eq!(
            rejection_explanation("unknown source_id"),
            "引用了不存在的来源编号"
        );
        assert_eq!(
            rejection_explanation("quote too short"),
            "引文过短，无法核对"
        );
        assert_eq!(
            rejection_explanation("quote too long"),
            "引文过长，超出校验限制"
        );
        assert_eq!(rejection_explanation(""), "未通过校验");
        assert_eq!(rejection_explanation("自定义原因"), "自定义原因");
    }

    #[test]
    fn trace_summary_counts_hits_and_rejections() {
        let mut result = AskResult {
            hits: vec![Hit::default(), Hit::default()],
            citations: vec![citation("S1", "a.pdf", 1, "q")],
            latency_ms: 840.2,
            ..Default::default()
        };
        assert_eq!(trace_summary(&result), "检索命中 2 · 校验 1 通过 · 840 ms");
        result.rejected_citations = vec![RejectedCitation::default()];
        assert_eq!(
            trace_summary(&result),
            "检索命中 2 · 校验 1 通过 / 1 被拒 · 840 ms"
        );
        result.latency_ms = 0.0;
        assert_eq!(trace_summary(&result), "检索命中 2 · 校验 1 通过 / 1 被拒");
    }

    #[test]
    fn phase_helpers_fall_back_to_defaults() {
        let defaults = phase_list(None);
        assert_eq!(defaults.len(), 4);
        assert_eq!(defaults[0].key, "retrieve");
        assert_eq!(phase_label(&defaults, "generate"), "生成");
        assert_eq!(phase_label(&defaults, "custom"), "custom");
        assert_eq!(busy_copy(None, "retrieve"), "正在检索片段…");
        assert_eq!(busy_copy(None, "other"), "正在处理…");

        let mut meta = Meta::default();
        meta.phases = vec![PhaseInfo {
            key: "retrieve".into(),
            label: "召回".into(),
        }];
        meta.phase_busy
            .insert("retrieve".into(), "正在召回…".into());
        assert_eq!(phase_label(&phase_list(Some(&meta)), "retrieve"), "召回");
        assert_eq!(phase_list(Some(&meta))[0].label, "召回");
        assert_eq!(busy_copy(Some(&meta), "retrieve"), "正在召回…");
    }

    fn blocks_for(text: &str, citations: &[Citation]) -> Vec<Block> {
        let inline = parse_inline_citations(text, citations);
        parse_blocks(segments_to_lines(inline.segments))
    }

    #[test]
    fn blocks_split_headings_lists_code_and_paragraphs() {
        let text = "## 标题\n第一段第一行\n第一段第二行\n\n- 要点一\n- 要点二\n1. 第一步\n2. 第二步\n```\nlet x = 1;\nlet y = 2;\n```\n结尾段落";
        let blocks = blocks_for(text, &[]);
        let kinds: Vec<BlockKind> = blocks.iter().map(|block| block.kind).collect();
        assert_eq!(
            kinds,
            vec![
                BlockKind::Heading(2),
                BlockKind::Paragraph,
                BlockKind::Bullet,
                BlockKind::Bullet,
                BlockKind::Numbered,
                BlockKind::Numbered,
                BlockKind::Code,
                BlockKind::Paragraph,
            ]
        );
        assert_eq!(line_plain_text(&blocks[0].lines[0]), "标题");
        assert_eq!(blocks[1].lines.len(), 2);
        assert_eq!(line_plain_text(&blocks[1].lines[1]), "第一段第二行");
        assert_eq!(blocks[2].marker, "•");
        assert_eq!(line_plain_text(&blocks[2].lines[0]), "要点一");
        assert_eq!(blocks[4].marker, "1.");
        assert_eq!(line_plain_text(&blocks[4].lines[0]), "第一步");
        assert_eq!(blocks[6].lines.len(), 2);
        assert_eq!(line_plain_text(&blocks[6].lines[1]), "let y = 2;");
        assert_eq!(line_plain_text(&blocks[7].lines[0]), "结尾段落");
    }

    #[test]
    fn blocks_keep_anchors_inside_list_items() {
        let citations = vec![citation("S1", "a.pdf", 2, "q")];
        let blocks = blocks_for("- 电压范围 [S1] 见表", &citations);
        assert_eq!(blocks.len(), 1);
        assert_eq!(blocks[0].kind, BlockKind::Bullet);
        let line = &blocks[0].lines[0];
        assert_eq!(line.len(), 3);
        assert_eq!(line[0], Piece::Text("电压范围 ".into()));
        assert_eq!(
            line[1],
            Piece::Anchor {
                source_id: "S1".into(),
                index: 0,
                token: "[S1]".into()
            }
        );
        assert_eq!(line[2], Piece::Text(" 见表".into()));
    }

    #[test]
    fn blocks_handle_unclosed_code_fence_and_empty_text() {
        let blocks = blocks_for("```\nline only", &[]);
        assert_eq!(blocks.len(), 1);
        assert_eq!(blocks[0].kind, BlockKind::Code);
        assert!(blocks_for("", &[]).is_empty());
        assert!(blocks_for("\n\n  \n", &[]).is_empty());
    }
}
