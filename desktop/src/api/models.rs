//! Serde models for the local Python engine's `/api/*` contract.
//!
//! The models mirror `real_datasheet_qa/web_app.py` (read-only contract):
//! `/api/meta`, `/api/history` (GET/PATCH/DELETE), `/api/eval`,
//! `/api/settings` (GET/PUT/POST test), `/api/enhance`, `/api/page`,
//! `/api/ask` (SSE) and `/api/ask/{turn_id}/cancel`.
//!
//! Every struct is lenient on purpose: unknown fields are ignored, missing
//! optional fields fall back to [`Default`], and fields that the backend may
//! add later are kept in `extra` where the full payload matters.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use serde_json::Value;

/// `GET /api/meta` — engine summary shown by the shell status area.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Meta {
    pub app: String,
    pub tagline: String,
    pub subtitle: String,
    pub model: String,
    pub config_ok: bool,
    pub index_ready: bool,
    pub knowledge_base: KnowledgeBase,
    pub kb_check_command: String,
    pub index_path_hint: String,
    pub examples: Vec<ExampleQuestion>,
    /// Result-state copy keyed by state key (`answered`, `no_hits`, ...).
    pub states: BTreeMap<String, StateCopy>,
    pub phases: Vec<PhaseInfo>,
    /// Busy copy keyed by phase key (`retrieve`, `generate`, ...).
    pub phase_busy: BTreeMap<String, String>,
    pub max_question_chars: usize,
    pub max_draft_chars: usize,
    pub validation_scope: String,
}

/// `knowledge_base` block inside [`Meta`].
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct KnowledgeBase {
    pub available: bool,
    pub reason: String,
    pub documents: Option<u64>,
    pub pages: Option<u64>,
    pub chunks: Option<u64>,
    pub built_at: Option<String>,
    pub vocab_size: Option<u64>,
    pub chunk_chars_mean: Option<f64>,
    pub manifest_documents: Option<u64>,
    pub pdf_dir_configured: bool,
    pub missing_pdfs: Option<u64>,
    pub check: KbCheck,
}

/// Consistency check result embedded in [`KnowledgeBase`].
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct KbCheck {
    pub ok: bool,
    pub checked_at: String,
    pub deep: bool,
    pub checks: Vec<KbCheckItem>,
}

/// One check inside [`KbCheck`].
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct KbCheckItem {
    pub name: String,
    pub status: String,
    pub detail: String,
}

/// One example question from [`Meta::examples`].
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct ExampleQuestion {
    pub id: String,
    #[serde(rename = "type")]
    pub kind: String,
    pub type_label: String,
    pub question: String,
}

/// Presentation copy for one result state (`states` map in [`Meta`]).
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct StateCopy {
    pub head: String,
    pub badge: String,
    pub tone: String,
    pub icon: String,
    pub label: String,
}

/// One loading phase (`phases` list in [`Meta`]).
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct PhaseInfo {
    pub key: String,
    pub label: String,
}

// ---------------------------------------------------------------------------
// History
// ---------------------------------------------------------------------------

/// `GET /api/history` response.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct HistoryList {
    pub items: Vec<HistoryItem>,
}

/// One stored Q&A entry. `result` is the enriched result returned by
/// `public_result` at the time the question was answered.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct HistoryItem {
    pub id: String,
    pub saved_at: String,
    pub question: String,
    /// User-chosen title; empty string when never renamed.
    pub title: String,
    pub pinned: bool,
    pub result: AskResult,
}

impl HistoryItem {
    /// Title shown in the history list: the custom title, else the question.
    pub fn display_title(&self) -> &str {
        if self.title.trim().is_empty() {
            &self.question
        } else {
            &self.title
        }
    }
}

/// `PATCH /api/history/{id}` request. `None` fields are omitted.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct HistoryPatch {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub title: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub pinned: Option<bool>,
}

/// `PATCH /api/history/{id}` response.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct HistoryPatchResponse {
    pub ok: bool,
    pub item: Option<HistoryItem>,
}

/// Generic `{"ok": true}` response (history delete / clear).
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct OkResponse {
    pub ok: bool,
}

// ---------------------------------------------------------------------------
// Ask result
// ---------------------------------------------------------------------------

/// Finished answer result as returned by `/api/ask` (`result` event) and
/// stored inside history items. All fields tolerate absence; unknown fields
/// are preserved in `extra`.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct AskResult {
    pub question: String,
    /// One of `answered`, `no_hits`, `insufficient`, `citations_rejected`,
    /// `parse_error`.
    pub state: String,
    pub state_label: String,
    pub state_head: String,
    pub state_tone: String,
    pub display_answer: String,
    pub answer: String,
    pub sufficient: bool,
    pub refused: bool,
    pub parse_error: bool,
    pub citations: Vec<Citation>,
    pub rejected_citations: Vec<RejectedCitation>,
    pub missing: Vec<String>,
    pub errors: Vec<String>,
    pub hits: Vec<Hit>,
    pub model: String,
    pub retrieval_ms: f64,
    pub llm_ms: f64,
    pub latency_ms: f64,
    pub prompt_tokens: u64,
    pub completion_tokens: u64,
    pub cost_usd: f64,
    pub raw_answer: String,
    pub history_id: Option<String>,
    pub saved_at: Option<String>,
    pub validation_scope: String,
    pub export_markdown: String,
    #[serde(flatten)]
    pub extra: BTreeMap<String, Value>,
}

impl AskResult {
    /// Verified citation matching `source_id`, if present.
    pub fn citation(&self, source_id: &str) -> Option<&Citation> {
        self.citations
            .iter()
            .find(|citation| citation.source_id == source_id)
    }
}

/// A citation whose quote was located in the cited page text.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Citation {
    pub doc: String,
    pub page: u32,
    pub quote: String,
    pub source_id: String,
}

/// A citation the backend refused to accept, with the reason.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct RejectedCitation {
    pub source_id: Option<String>,
    pub quote: Option<String>,
    pub doc: Option<String>,
    pub page: Option<u32>,
    pub reason: Option<String>,
}

/// One retrieval hit listed in [`AskResult::hits`].
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Hit {
    pub chunk_id: String,
    pub doc: String,
    pub page: u32,
    pub score: f64,
    pub citation: String,
    #[serde(flatten)]
    pub extra: BTreeMap<String, Value>,
}

// ---------------------------------------------------------------------------
// SSE events (`POST /api/ask`)
// ---------------------------------------------------------------------------

/// One SSE `data:` payload from `/api/ask`, tagged by `type`.
///
/// Every backend event carries `turn_id` and a monotonically increasing
/// `seq`; `phase` events additionally carry `phase`/`detail`, `result`
/// carries the finished [`AskResult`], `error` carries `message`/`detail`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum AskStreamEvent {
    Phase {
        #[serde(default)]
        turn_id: String,
        #[serde(default)]
        seq: u64,
        #[serde(default)]
        phase: String,
        #[serde(default)]
        detail: String,
    },
    Result {
        #[serde(default)]
        turn_id: String,
        #[serde(default)]
        seq: u64,
        result: AskResult,
    },
    Error {
        #[serde(default)]
        turn_id: String,
        #[serde(default)]
        seq: u64,
        #[serde(default)]
        message: String,
        #[serde(default)]
        detail: String,
    },
    Cancelled {
        #[serde(default)]
        turn_id: String,
        #[serde(default)]
        seq: u64,
    },
    /// Any event type this client does not know yet.
    #[serde(other)]
    Unknown,
}

impl AskStreamEvent {
    /// Parse one SSE `data` payload (the JSON text after `data:`).
    ///
    /// Unknown `type` values parse to [`AskStreamEvent::Unknown`]; malformed
    /// JSON or a mismatched payload shape returns an error message.
    pub fn parse(data: &str) -> Result<Self, String> {
        let trimmed = data.trim();
        if trimmed.is_empty() {
            return Err("空的 SSE data".to_string());
        }
        serde_json::from_str::<Self>(trimmed).map_err(|err| format!("无法解析 SSE 事件: {err}"))
    }

    /// Terminal events end the stream: `result`, `error`, `cancelled`.
    pub fn is_terminal(&self) -> bool {
        matches!(
            self,
            Self::Result { .. } | Self::Error { .. } | Self::Cancelled { .. }
        )
    }

    /// The `turn_id` carried by the event (empty when absent).
    pub fn turn_id(&self) -> &str {
        match self {
            Self::Phase { turn_id, .. }
            | Self::Result { turn_id, .. }
            | Self::Error { turn_id, .. }
            | Self::Cancelled { turn_id, .. } => turn_id,
            Self::Unknown => "",
        }
    }

    /// The `seq` carried by the event (0 when absent).
    pub fn seq(&self) -> u64 {
        match self {
            Self::Phase { seq, .. }
            | Self::Result { seq, .. }
            | Self::Error { seq, .. }
            | Self::Cancelled { seq, .. } => *seq,
            Self::Unknown => 0,
        }
    }
}

// ---------------------------------------------------------------------------
// Eval
// ---------------------------------------------------------------------------

/// `GET /api/eval` response.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct EvalOverview {
    pub history: Vec<EvalRun>,
    pub current: Option<EvalRun>,
    pub types: Vec<EvalType>,
}

/// One experiment summary.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct EvalRun {
    pub label: String,
    pub short: String,
    pub path: String,
    pub model: String,
    pub started_at: String,
    pub all: EvalMetrics,
    pub by_type: BTreeMap<String, EvalMetrics>,
}

/// Category label (`types` in [`EvalOverview`]).
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct EvalType {
    pub key: String,
    pub label: String,
}

/// Metric block for `all` or one question type. Unknown metrics are kept in
/// `extra`; `retrieval` and `failure_categories` stay free-form maps.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct EvalMetrics {
    #[serde(default, deserialize_with = "null_to_zero")]
    pub n: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub n_answerable: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub n_unanswerable: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub answer_correct: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub answer_accuracy: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub refusal_correct: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub refusal_accuracy: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub over_refusal_count: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub over_refusal_rate: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub parse_error_rate: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub model_error_rate: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub citation_valid_citations: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub citation_proposed: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub citation_valid_rate: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub answers_with_valid_citation_rate: f64,
    pub retrieval: BTreeMap<String, Value>,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub latency_ms_mean: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub latency_ms_median: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub latency_ms_p95: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub retrieval_ms_mean: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub prompt_tokens: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub completion_tokens: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub cost_usd_total: f64,
    #[serde(default, deserialize_with = "null_to_zero")]
    pub cost_usd_mean: f64,
    pub failure_categories: BTreeMap<String, Value>,
    #[serde(flatten)]
    pub extra: BTreeMap<String, Value>,
}

/// Deserialize an `f64` where JSON `null` means "not applicable" rather than
/// zero. The real `/api/eval` payload has `null` in per-type metrics whose
/// denominator is zero (e.g. `refusal_accuracy` for answerable question types,
/// `answer_accuracy` / `over_refusal_rate` / `citation_valid_rate` for
/// `unanswerable`). A missing field still falls back to `Default` via the
/// container attribute; `null` maps to `0.0`. The field keeps type `f64` so
/// callers distinguish "missing" by the metric's denominator being zero.
fn null_to_zero<'de, D>(deserializer: D) -> Result<f64, D::Error>
where
    D: serde::Deserializer<'de>,
{
    Ok(Option::<f64>::deserialize(deserializer)?.unwrap_or(0.0))
}

// ---------------------------------------------------------------------------
// Settings
// ---------------------------------------------------------------------------

/// `GET /api/settings` — masked settings (the API key is never returned).
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct SettingsView {
    pub config_ok: bool,
    pub config_error: Option<String>,
    pub base_url: String,
    pub model: String,
    pub api_key_set: bool,
    pub input_price: String,
    pub output_price: String,
    pub timeout_s: String,
}

/// Request body for `PUT /api/settings` and `POST /api/settings/test`.
/// `None` fields are omitted from the JSON body.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct SettingsUpdate {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub base_url: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub model: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub api_key: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub input_price: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub output_price: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub timeout_s: Option<String>,
}

impl SettingsUpdate {
    /// Validate that at least one field is set.
    pub fn is_empty(&self) -> bool {
        self.base_url.is_none()
            && self.model.is_none()
            && self.api_key.is_none()
            && self.input_price.is_none()
            && self.output_price.is_none()
            && self.timeout_s.is_none()
    }
}

/// `PUT /api/settings` response.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct SaveSettingsResult {
    pub ok: bool,
    /// Field-level validation errors keyed by field name (`_form` for form
    /// level failures).
    pub errors: BTreeMap<String, String>,
    pub settings: Option<SettingsView>,
}

/// `POST /api/settings/test` response.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct TestSettingsResult {
    pub ok: bool,
    pub message: String,
    pub errors: BTreeMap<String, String>,
}

// ---------------------------------------------------------------------------
// Enhance / page / cancel
// ---------------------------------------------------------------------------

/// `POST /api/enhance` response.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct EnhanceResult {
    pub original: String,
    pub enhanced: String,
    pub notes: Vec<String>,
    pub model: String,
    pub latency_ms: f64,
}

/// `GET /api/page` response: page text around the located quote.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct PageContext {
    pub doc: String,
    pub page: u32,
    pub found: bool,
    pub before: String,
    #[serde(rename = "match")]
    pub quote: String,
    pub after: String,
    pub truncated_before: bool,
    pub truncated_after: bool,
}

/// `POST /api/ask/{turn_id}/cancel` response.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct CancelResult {
    pub ok: bool,
    pub cancelled: bool,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn meta_tolerates_missing_optional_fields() {
        let meta: Meta = serde_json::from_str(
            r#"{"app":"芯典","model":"m","config_ok":true,"index_ready":false}"#,
        )
        .expect("minimal meta should parse");
        assert_eq!(meta.app, "芯典");
        assert_eq!(meta.model, "m");
        assert!(meta.config_ok);
        assert!(!meta.index_ready);
        assert!(meta.examples.is_empty());
        assert!(!meta.knowledge_base.available);
        assert_eq!(meta.knowledge_base.missing_pdfs, None);
    }

    #[test]
    fn meta_parses_full_contract_shape() {
        let raw = r#"{
            "app":"芯典","tagline":"数据手册阅读台","subtitle":"EE-Datasheet-QA Agent",
            "model":"deepseek","config_ok":true,"index_ready":true,
            "knowledge_base":{"available":true,"reason":"","documents":30,"pages":2527,
                "chunks":5940,"built_at":"2026-12-01T00:00:00+00:00","vocab_size":42240,
                "chunk_chars_mean":812.5,"manifest_documents":30,"pdf_dir_configured":true,
                "missing_pdfs":0,"check":{"ok":true,"checked_at":"t","deep":false,
                "checks":[{"name":"index_meta","status":"pass","detail":"ok"}]}},
            "kb_check_command":"python real_datasheet_qa/kb_check.py --deep",
            "index_path_hint":"hint",
            "examples":[{"id":"q1","type":"simple","type_label":"单跳 simple","question":"问?"}],
            "states":{"answered":{"head":"回答","badge":"已回答","tone":"success","icon":"check","label":"已回答"}},
            "phases":[{"key":"retrieve","label":"检索"}],
            "phase_busy":{"retrieve":"正在检索片段…"},
            "max_question_chars":4000,"max_draft_chars":8000,
            "validation_scope":"scope","future_field":123
        }"#;
        let meta: Meta = serde_json::from_str(raw).expect("full meta should parse");
        assert_eq!(meta.examples[0].kind, "simple");
        assert_eq!(meta.knowledge_base.pages, Some(2527));
        assert_eq!(meta.knowledge_base.check.checks[0].name, "index_meta");
        assert_eq!(meta.states["answered"].tone, "success");
        assert_eq!(meta.phase_busy["retrieve"], "正在检索片段…");
    }

    #[test]
    fn history_patch_omits_none_fields() {
        let patch = HistoryPatch {
            title: Some("新标题".into()),
            pinned: None,
        };
        let json = serde_json::to_string(&patch).unwrap();
        assert_eq!(json, r#"{"title":"新标题"}"#);
        let bare = HistoryPatch::default();
        assert_eq!(serde_json::to_string(&bare).unwrap(), "{}");
    }

    #[test]
    fn history_item_display_title_falls_back_to_question() {
        let mut item = HistoryItem {
            question: "问题".into(),
            ..Default::default()
        };
        assert_eq!(item.display_title(), "问题");
        item.title = "   ".into();
        assert_eq!(item.display_title(), "问题");
        item.title = "标题".into();
        assert_eq!(item.display_title(), "标题");
    }

    #[test]
    fn ask_result_tolerates_missing_fields_and_keeps_extras() {
        let raw = r#"{
            "question":"STM32WB 的 HSE ESR 最大值？","state":"answered","state_label":"已回答",
            "state_head":"回答","state_tone":"success","display_answer":"…","answer":"…",
            "sufficient":true,"refused":false,"parse_error":false,
            "citations":[{"doc":"stm32wb.pdf","page":12,"quote":"q","source_id":"S1"}],
            "rejected_citations":[{"source_id":null,"quote":null,"reason":"bad"}],
            "missing":[],"errors":[],"hits":[{"chunk_id":"c1","doc":"stm32wb.pdf","page":12,"score":0.91,"citation":"…","text":"extra hit text"}],
            "model":"m","retrieval_ms":1.0,"llm_ms":2.0,"latency_ms":3.0,
            "prompt_tokens":10,"completion_tokens":20,"cost_usd":0.001,"raw_answer":"{}",
            "history_id":"h1","saved_at":"2026-12-31T00:00:00+00:00",
            "validation_scope":"scope","export_markdown":"md export","trace":["t"]
        }"#;
        let result: AskResult = serde_json::from_str(raw).expect("result should parse");
        assert_eq!(result.state, "answered");
        assert_eq!(result.citations.len(), 1);
        assert_eq!(result.citation("S1").unwrap().page, 12);
        assert!(result.citation("S2").is_none());
        assert_eq!(result.hits[0].extra.get("text").unwrap(), "extra hit text");
        assert!(result.extra.contains_key("trace"));

        // A no-hits result omits `sufficient` and other optional fields.
        let minimal: AskResult =
            serde_json::from_str(r#"{"state":"no_hits","answer":"未检索到"}"#).unwrap();
        assert_eq!(minimal.state, "no_hits");
        assert!(!minimal.sufficient);
        assert!(minimal.citations.is_empty());
        assert_eq!(minimal.history_id, None);
    }

    #[test]
    fn ask_stream_event_roundtrip_and_parse() {
        let phase = AskStreamEvent::parse(
            r#"{"turn_id":"abc","seq":1,"type":"phase","phase":"retrieve","detail":"检索 top-5 片段"}"#,
        )
        .unwrap();
        assert_eq!(
            phase,
            AskStreamEvent::Phase {
                turn_id: "abc".into(),
                seq: 1,
                phase: "retrieve".into(),
                detail: "检索 top-5 片段".into(),
            }
        );
        assert!(!phase.is_terminal());
        assert_eq!(phase.turn_id(), "abc");
        assert_eq!(phase.seq(), 1);

        let result = AskStreamEvent::parse(
            r#"{"turn_id":"abc","seq":4,"type":"result","result":{"state":"answered","answer":"a"}}"#,
        )
        .unwrap();
        assert!(result.is_terminal());
        match &result {
            AskStreamEvent::Result {
                turn_id,
                seq,
                result,
            } => {
                assert_eq!(turn_id, "abc");
                assert_eq!(*seq, 4);
                assert_eq!(result.answer, "a");
            }
            other => panic!("expected result event, got {other:?}"),
        }

        let error = AskStreamEvent::parse(
            r#"{"turn_id":"abc","seq":2,"type":"error","message":"模型调用失败","detail":"boom"}"#,
        )
        .unwrap();
        assert!(error.is_terminal());
        assert!(matches!(error, AskStreamEvent::Error { .. }));

        let cancelled =
            AskStreamEvent::parse(r#"{"turn_id":"abc","seq":5,"type":"cancelled"}"#).unwrap();
        assert_eq!(
            cancelled,
            AskStreamEvent::Cancelled {
                turn_id: "abc".into(),
                seq: 5
            }
        );

        let unknown =
            AskStreamEvent::parse(r#"{"turn_id":"abc","seq":6,"type":"progress","x":1}"#).unwrap();
        assert_eq!(unknown, AskStreamEvent::Unknown);

        assert!(AskStreamEvent::parse("").is_err());
        assert!(AskStreamEvent::parse("{not json").is_err());
    }

    #[test]
    fn eval_overview_parses_metrics_with_free_form_maps() {
        let raw = r#"{
            "history":[{"label":"基线","short":"base","path":"a.json","model":"m","started_at":"t",
                "all":{"n":120,"answer_accuracy":0.4667,"retrieval":{"hit@5":0.67},
                       "failure_categories":{"over_refusal":39},"new_metric":1.5},
                "by_type":{"simple":{"n":30}}}],
            "current":{"label":"基线","short":"base","path":"a.json","model":"m","started_at":"t"},
            "types":[{"key":"simple","label":"单跳 simple"}]
        }"#;
        let overview: EvalOverview = serde_json::from_str(raw).unwrap();
        assert_eq!(overview.history[0].all.n, 120.0);
        assert!((overview.history[0].all.answer_accuracy - 0.4667).abs() < 1e-9);
        assert_eq!(
            overview.history[0].all.retrieval["hit@5"],
            serde_json::json!(0.67)
        );
        assert!(overview.history[0].all.extra.contains_key("new_metric"));
        assert!(overview.current.is_some());
        assert_eq!(overview.types[0].key, "simple");
    }

    #[test]
    fn eval_metrics_map_null_to_zero_and_keep_denominators() {
        // Shape taken from real `experiments/*/eval_summary.json`: answerable
        // types have `refusal_accuracy: null`; `unanswerable` has
        // `answer_accuracy` / `over_refusal_rate` / `citation_valid_rate: null`.
        let raw = r#"{
            "history":[{"label":"H1 基线","short":"H1","path":"p","model":"m","started_at":"t",
                "all":{"n":120,"n_answerable":90,"n_unanswerable":30,"answer_accuracy":0.4667,
                       "refusal_accuracy":1.0,"over_refusal_rate":0.4333,"citation_valid_rate":0.8,
                       "answers_with_valid_citation_rate":null,"retrieval":{"hit@5":0.67},
                       "cost_usd_total":0.12},
                "by_type":{
                    "simple":{"n":30,"n_answerable":30,"n_unanswerable":0,"answer_accuracy":0.6,
                              "refusal_accuracy":null,"over_refusal_rate":0.4,"citation_valid_rate":null},
                    "unanswerable":{"n":30,"n_answerable":0,"n_unanswerable":30,"answer_accuracy":null,
                                    "refusal_accuracy":1.0,"over_refusal_rate":null,"citation_valid_rate":null}
                }}],
            "current":null,
            "types":[{"key":"simple","label":"单跳 simple"}]
        }"#;
        let overview: EvalOverview =
            serde_json::from_str(raw).expect("null metrics must deserialize");
        let all = &overview.history[0].all;
        assert_eq!(all.n, 120.0);
        assert_eq!(all.answers_with_valid_citation_rate, 0.0);
        assert!((all.answer_accuracy - 0.4667).abs() < 1e-9);
        assert_eq!(all.cost_usd_total, 0.12);

        let simple = &overview.history[0].by_type["simple"];
        assert_eq!(simple.n_answerable, 30.0);
        assert_eq!(simple.n_unanswerable, 0.0);
        assert_eq!(simple.refusal_accuracy, 0.0);
        assert_eq!(simple.citation_valid_rate, 0.0);
        assert!((simple.answer_accuracy - 0.6).abs() < 1e-9);
        assert!((simple.over_refusal_rate - 0.4).abs() < 1e-9);

        let unanswerable = &overview.history[0].by_type["unanswerable"];
        assert_eq!(unanswerable.answer_accuracy, 0.0);
        assert_eq!(unanswerable.over_refusal_rate, 0.0);
        assert_eq!(unanswerable.citation_valid_rate, 0.0);
        assert_eq!(unanswerable.refusal_accuracy, 1.0);
        assert_eq!(unanswerable.n_unanswerable, 30.0);
        // A type missing from `by_type` stays absent (UI treats it as missing).
        assert!(!overview.history[0].by_type.contains_key("multi_hop"));
    }

    #[test]
    fn settings_models_roundtrip() {
        let view: SettingsView = serde_json::from_str(
            r#"{"config_ok":false,"config_error":"模型配置不可用","base_url":"","model":"","api_key_set":false,"input_price":"0","output_price":"0","timeout_s":"30"}"#,
        )
        .unwrap();
        assert!(!view.config_ok);
        assert_eq!(view.config_error.as_deref(), Some("模型配置不可用"));

        let update = SettingsUpdate {
            base_url: Some("http://127.0.0.1:3424/v1".into()),
            api_key: Some(String::new()),
            ..Default::default()
        };
        assert!(!update.is_empty());
        assert_eq!(
            serde_json::to_string(&update).unwrap(),
            r#"{"base_url":"http://127.0.0.1:3424/v1","api_key":""}"#
        );

        let saved: SaveSettingsResult = serde_json::from_str(
            r#"{"ok":false,"errors":{"api_key":"切换网关需重新填写 API Key"}}"#,
        )
        .unwrap();
        assert!(!saved.ok);
        assert!(saved.settings.is_none());
        assert!(saved.errors.contains_key("api_key"));

        let tested: TestSettingsResult =
            serde_json::from_str(r#"{"ok":true,"message":"连接成功：模型可用"}"#).unwrap();
        assert!(tested.ok);
        assert!(tested.errors.is_empty());
    }

    #[test]
    fn page_enhance_cancel_models() {
        let page: PageContext = serde_json::from_str(
            r#"{"doc":"a.pdf","page":3,"found":true,"before":"b","match":"q","after":"a","truncated_before":false,"truncated_after":true}"#,
        )
        .unwrap();
        assert_eq!(page.quote, "q");
        assert!(page.truncated_after);
        assert!(!page.found || page.page == 3);

        let enhance: EnhanceResult = serde_json::from_str(
            r#"{"original":"o","enhanced":"e","notes":["n"],"model":"m","latency_ms":12.5}"#,
        )
        .unwrap();
        assert_eq!(enhance.enhanced, "e");
        assert_eq!(enhance.notes, vec!["n".to_string()]);

        let cancel: CancelResult = serde_json::from_str(r#"{"ok":true,"cancelled":true}"#).unwrap();
        assert!(cancel.cancelled);
    }
}
