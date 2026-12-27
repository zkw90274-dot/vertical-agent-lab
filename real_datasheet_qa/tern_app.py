"""Tern interactive console for the N1 real-datasheet QA agent.

Run inside a Tern terminal pane (requires ``tern-sdk``, see
``requirements-ui.txt``)::

    python real_datasheet_qa/tern_app.py

Tern draws the console natively over the Tern Surface Protocol: a live
question box, the grounded answer with verified citations, the retrieval
hits and pipeline trace, plus an evaluation overview read from the committed
experiment summaries. Outside Tern the same program falls back to plain
text; ``--question`` answers one question without Tern.

The retrieval, prompt and citation logic lives in ``ask.py`` and is reused
unchanged. ``--eval`` prints the evaluation overview as plain text.
"""

from __future__ import annotations

import argparse
import contextlib
import inspect
import json
import math
import queue
import re
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.ask import answer_question  # noqa: E402
from real_datasheet_qa.common import DEFAULT_INDEX_DIR, locate_quote  # noqa: E402
from real_datasheet_qa.retriever import DatasheetRetriever  # noqa: E402
from shared.config import load_settings, update_env_file  # noqa: E402
from shared.llm import LLMClient, is_loopback_url  # noqa: E402

try:  # optional UI extra (requirements-ui.txt)
    import tern_sdk
    from tern_sdk import ActionEvent, FocusEvent, Key, ui
except ModuleNotFoundError:  # pragma: no cover - system-Python test run lacks the extra
    tern_sdk = None  # type: ignore[assignment]
    ActionEvent = FocusEvent = Key = None  # type: ignore[assignment,misc]
    ui = None  # type: ignore[assignment]

HAS_TERN_SDK = tern_sdk is not None

BASE_DIR = Path(__file__).resolve().parent
QUESTIONS_PATH = BASE_DIR / "questions.jsonl"
DEFAULT_HISTORY_DIR = ROOT / "index" / "recent_qa"
DEFAULT_K = 5
DEFAULT_MAX_TOKENS = 4096
MAX_HISTORY = 12

# Result states shown to the user (P0 trust loop): never collapse them.
RESULT_STATE_COPY: dict[str, dict[str, str]] = {
    "answered": {"head": "回答", "badge": "已回答", "tone": "success", "icon": "check", "label": "已回答"},
    "no_hits": {"head": "未检索到相关片段", "badge": "检索无命中", "tone": "warning", "icon": "search", "label": "检索无命中"},
    "insufficient": {"head": "证据不足", "badge": "未作答", "tone": "warning", "icon": "shield", "label": "证据不足"},
    "citations_rejected": {"head": "引用未通过校验", "badge": "安全拒答", "tone": "warning", "icon": "shield", "label": "引用未通过校验"},
    "parse_error": {"head": "模型输出无法解析", "badge": "解析失败", "tone": "error", "icon": "warn", "label": "解析失败"},
}

VALIDATION_SCOPE_NOTE = (
    "校验口径：引文须为所引页原文的连续子串（忽略空白与排版差异）。"
    "“通过校验”只说明原文已定位，不代表结论一定正确。"
)

# P1: honest loading phases (no fake percentages or progress bars).
PHASES: tuple[tuple[str, str], ...] = (
    ("retrieve", "检索"),
    ("generate", "生成"),
    ("verify", "校验"),
    ("done", "完成"),
)
PHASE_LABELS = dict(PHASES)
PHASE_BUSY_COPY = {
    "retrieve": "正在检索片段…",
    "generate": "正在生成回答…",
    "verify": "正在校验引用…",
    "done": "正在收尾…",
}
SLOW_WAIT_SECONDS = 10
EVAL_MODES = ("types", "compare")


def result_state(result: Mapping[str, Any]) -> str:
    """Classify a finished result into one of the five user-facing states."""
    if result.get("parse_error"):
        return "parse_error"
    hits = result.get("hits") or []
    errors = [str(err) for err in (result.get("errors") or [])]
    if not hits or "no_hits" in errors:
        return "no_hits"
    citations = result.get("citations") or []
    rejected = result.get("rejected_citations") or []
    if result.get("refused"):
        if not citations and rejected:
            return "citations_rejected"
        return "insufficient"
    if not result.get("sufficient", True) and not citations:
        return "insufficient"
    return "answered"


def display_answer(result: Mapping[str, Any]) -> str:
    """The sentence shown as the answer for a state (UI and export share it)."""
    state = result_state(result)
    if state == "parse_error":
        return (
            "模型输出无法解析为预期 JSON，本次未采信任何内容，已按安全拒答处理。"
            "可以重试；若持续出现，请在“处理流程”查看解析错误。"
        )
    if state == "no_hits":
        return "本次检索没有命中任何数据手册片段，未调用模型生成回答。可以改问法、换型号/同义词后重试。"
    if state == "citations_rejected":
        return (
            "模型给出了答案，但引用均未通过原文校验（引文不是所引页原文的连续子串），"
            "因此未采信该回答。展开“被拒引用”可查看原因。"
        )
    answer = str(result.get("answer") or "").strip()
    if answer:
        return answer
    return "（空回答）" if state == "answered" else "证据不足，无法回答。"


def rejection_explanation(reason: str) -> str:
    """Short Chinese reading of a rejection reason (raw reason is shown too)."""
    low = (reason or "").lower()
    if "not a substring" in low or "not found" in low:
        return "模型给出的引文未能在所引页原文中逐字定位（可能改写了原句、拼接了表格，或页码有误）。"
    if "source" in low and ("unknown" in low or "invalid" in low):
        return "引用了不存在的片段编号。"
    if "empty" in low or "short" in low or "long" in low:
        return "引文为空、过短或过长，未达到校验要求。"
    return "引文未通过原文匹配校验。"


def error_hint(message: str) -> str:
    """A short next step for the error card (does not change retry policy)."""
    low = (message or "").lower()
    if any(tok in low for tok in ("timeout", "timed out", "超时")):
        return "请求超时：本地网关可能较忙，可重试或在配置页调大超时。"
    if any(tok in low for tok in ("401", "403", "unauthorized", "forbidden", "api key", "鉴权", "认证")):
        return "鉴权失败：请到配置页核对 API Key。"
    if any(tok in low for tok in ("404", "not found")):
        return "地址或模型不存在：请核对本地路由地址与模型/路由组。"
    if "429" in low or "rate limit" in low:
        return "请求被限流：稍后重试。"
    if any(tok in low for tok in ("500", "502", "503", "504", "server error", "bad gateway", "网关")):
        return "网关或模型服务暂时不可用：可重试；持续失败请检查模型服务。"
    if any(
        tok in low
        for tok in ("connection", "connect", "refused", "getaddrinfo", "network", "连接", "索引不可用", "index not found")
    ):
        return "连接或索引不可用：确认本地 Magpie 网关与索引已就绪。"
    if any(tok in low for tok in ("empty content", "invalid_json", "解析")):
        return "模型返回格式异常：可重试；若持续出现请检查模型配置。"
    return "可重试；若持续失败，请到配置页检查连接。"


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def format_saved_at(value: str) -> str:
    """Short local time for a stored ISO timestamp (best effort)."""
    text = str(value or "")
    if not text:
        return ""
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is not None:
            dt = dt.astimezone()
        return dt.strftime("%m-%d %H:%M")
    except ValueError:
        return text[:16]


def build_export_markdown(
    question: str, result: Mapping[str, Any], *, exported_at: str | None = None
) -> str:
    """Offline Markdown export of one answer; exact quotes, pages and rejects."""
    state = result_state(result)
    label = RESULT_STATE_COPY[state]["label"]
    lines: list[str] = [
        "# 数据手册问答",
        "",
        f"- 问题：{question or '（无）'}",
        f"- 状态：{label}",
        f"- 模型：{result.get('model') or '—'}",
        f"- 导出时间（UTC）：{exported_at or _utc_now_iso()}",
        "",
        "## 回答",
        "",
        display_answer(result),
        "",
    ]
    missing = result.get("missing") or []
    if missing and state != "no_hits":
        lines += ["缺少证据：" + "、".join(str(m) for m in missing), ""]
    citations = result.get("citations") or []
    lines.append(f"## 通过原文校验的引用（{len(citations)}）")
    lines.append("")
    if citations:
        for i, cit in enumerate(citations, start=1):
            sid = str(cit.get("source_id") or f"S{i}")
            doc = str(cit.get("doc") or "")
            page = cit.get("page")
            src = f"{doc} · p.{page}" if doc and page is not None else doc
            quote = str(cit.get("quote") or "").strip()
            lines += [f"### {sid} · {src or '—'}", "", f"> {quote}" if quote else "> （无引文）", ""]
    else:
        lines += ["（无）", ""]
    rejected = result.get("rejected_citations") or []
    if rejected:
        lines += [f"## 被拒引用（{len(rejected)}）", ""]
        for i, rej in enumerate(rejected, start=1):
            sid = str(rej.get("source_id") or f"R{i}")
            doc = str(rej.get("doc") or "")
            page = rej.get("page")
            src = f"{doc} · p.{page}" if doc and page is not None else doc
            reason = str(rej.get("reason") or "")
            lines.append(f"- {sid} · {src or '—'} · 原因：{reason or '—'}")
            quote = str(rej.get("quote") or "").strip()
            if quote:
                lines.append(f"  - 模型给出的引用：{quote}")
        lines.append("")
    lines += ["---", "", VALIDATION_SCOPE_NOTE]
    return "\n".join(lines).rstrip() + "\n"


# Settings tab fields: (form name, env var, label, hint), in display order.
SETTINGS_FIELDS: tuple[tuple[str, str, str, str], ...] = (
    ("base_url", "LLM_BASE_URL", "本地路由地址", "OpenAI 兼容地址；例如 http://127.0.0.1:3424/v1"),
    ("model", "LLM_MODEL", "模型 / 路由组", "本地 Magpie 路由组示例：group/claude-chain"),
    ("api_key", "LLM_API_KEY", "API Key", "写入本地 .env，不进入版本库"),
    ("timeout_s", "LLM_TIMEOUT_SECONDS", "请求超时（秒）", "默认 30；本地长上下文可适当加大"),
    ("input_price", "LLM_INPUT_PRICE_PER_1M", "输入单价（$/1M）", "成本估算用；本地网关可填 0"),
    ("output_price", "LLM_OUTPUT_PRICE_PER_1M", "输出单价（$/1M）", "成本估算用；本地网关可填 0"),
)
SETTINGS_GROUPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("模型连接", "plug", ("base_url", "model", "api_key", "timeout_s")),
    ("成本估算（可选）", "info", ("input_price", "output_price")),
)
SETTINGS_FIELD_META: dict[str, tuple[str, str, str]] = {
    name: (env, label, hint) for name, env, label, hint in SETTINGS_FIELDS
}
SETTINGS_ORDER: tuple[str, ...] = tuple(name for name, *_ in SETTINGS_FIELDS)
SETTINGS_FIELD_IDS: dict[str, str] = {name: f"settings.{name}" for name in SETTINGS_ORDER}

EXAMPLE_TYPE_LABELS: dict[str, str] = {
    "simple": "单跳",
    "multi_hop": "多跳",
    "table_timing": "表格 / 时序",
    "unanswerable": "不可答",
}
EXAMPLE_TYPE_ICONS: dict[str, str] = {
    "simple": "bolt",
    "multi_hop": "flow",
    "table_timing": "grid",
    "unanswerable": "shield-alert",
}

# Scoped surface stylesheet: only Tern tokens, no hex, no font-stack overrides.
DESK_CSS = """
[data-role="ask-col"], [data-role="eval-col"], [data-role="settings-col"] {
  width: 100%;
  margin-left: auto;
  margin-right: auto;
}
[data-role="ask-col"] { max-width: 720px; }
[data-role="eval-col"] { max-width: 1040px; }
[data-role="settings-col"] { max-width: 840px; }
[data-role="ask-stage"] { padding-top: clamp(24px, 8vh, 72px); }
[data-role="hero-title"] { font-size: 28px; line-height: 1.2; font-weight: 650; letter-spacing: -0.01em; }
[data-role="hero-sub"] { font-size: 13.5px; margin-top: 4px; margin-bottom: 18px; }
[data-role="examples-cap"] { font-size: 12px; margin-top: 18px; margin-bottom: 4px; }
[data-role="question-quote"] {
  align-self: flex-end;
  max-width: 82%;
  padding: 8px 14px 9px 14px;
  background: var(--accent-tint);
  border-radius: 14px 14px 4px 14px;
  margin-bottom: 2px;
}
[data-role="question-who"] { font-size: 11px; }
[data-role="question-text"] { font-size: 14px; line-height: 1.5; }
[data-role="answer-body"] { max-width: 66ch; font-size: 14px; line-height: 1.6; }
[data-role="citations"] { width: 100%; max-width: none; }
[data-role="citation-row"], [data-role="citation-row-active"] {
  width: 100%;
  padding: 10px 12px 11px 12px;
  background: var(--bg-4);
  box-shadow: inset 0 0 0 1px var(--l1);
  border-radius: 10px;
  transition: background-color 120ms ease, box-shadow 120ms ease;
}
[data-role="citation-row"]:hover { background: var(--bg-5); }
[data-role="citation-row-active"] {
  background: var(--accent-tint);
  box-shadow: inset 0 0 0 1px var(--accent);
}
[data-role="citation-quote-text"] { font-size: 12.5px; line-height: 1.55; }
[data-role="citation-context"] { font-size: 13px; line-height: 1.6; max-width: 66ch; }
[data-role="quote-block"] {
  padding: 10px 12px;
  background: var(--fill-2);
  box-shadow: inset 2px 0 0 var(--accent);
  border-radius: 6px;
}
[data-role="history-row"], [data-role="history-row-active"] {
  width: 100%;
  padding: 10px 12px 11px 12px;
  background: var(--bg-4);
  box-shadow: inset 0 0 0 1px var(--l1);
  border-radius: 10px;
  transition: background-color 120ms ease, box-shadow 120ms ease;
}
[data-role="history-row"]:hover { background: var(--bg-5); }
[data-role="history-row-active"] {
  background: var(--accent-tint);
  box-shadow: inset 0 0 0 1px var(--accent);
}
[data-role="section-title"] {
  margin-top: 8px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--l1);
  color: var(--t2);
  font-weight: 600;
  font-size: 13px;
}
[data-role="status-row"] { font-size: 12.5px; }
[data-role="replace-hint"] { font-size: 12px; margin-bottom: 4px; }
[data-role="phase-detail"], [data-role="loading-hint"] { font-size: 12px; }
.sf-field[data-variant="row"] .sf-field-ctl { width: 380px; justify-content: flex-end; }
.sf-field[data-variant="row"] .sf-field-ctl .sf-input { width: 380px !important; max-width: 380px; flex: 1 1 380px; }
"""


class SettingsForm:
    """Editable draft of the settings tab; pure state, no I/O."""

    def __init__(self, values: Mapping[str, str] | None = None) -> None:
        defaults = {name: "" for name in SETTINGS_ORDER}
        defaults.update({"input_price": "0", "output_price": "0", "timeout_s": "30"})
        if values:
            for name in SETTINGS_ORDER:
                if name in values and values[name] is not None:
                    defaults[name] = str(values[name])
        self.values = defaults
        self.cursors = {name: len(defaults[name]) for name in SETTINGS_ORDER}
        self.focus = SETTINGS_ORDER[0]

    @classmethod
    def from_settings(cls, settings: Any) -> SettingsForm:
        def num(value: Any, default: str) -> str:
            try:
                return f"{float(value):g}"
            except (TypeError, ValueError):
                return default

        return cls(
            {
                "base_url": settings.base_url,
                "model": settings.model,
                "api_key": settings.api_key,
                "input_price": num(settings.input_price_per_1m, "0"),
                "output_price": num(settings.output_price_per_1m, "0"),
                "timeout_s": num(settings.timeout_s, "30"),
            }
        )

    def focus_id(self) -> str:
        return SETTINGS_FIELD_IDS[self.focus]

    def focus_from_id(self, node_id: str | None) -> bool:
        for name in SETTINGS_ORDER:
            if node_id == SETTINGS_FIELD_IDS[name]:
                self.focus = name
                return True
        return False

    def cycle(self, step: int = 1) -> str:
        index = SETTINGS_ORDER.index(self.focus)
        self.focus = SETTINGS_ORDER[(index + step) % len(SETTINGS_ORDER)]
        return self.focus

    def handle_key(self, key: Any) -> bool:
        value, cursor = apply_edit_key(
            self.values[self.focus], self.cursors[self.focus], key
        )
        changed = value != self.values[self.focus] or cursor != self.cursors[self.focus]
        self.values[self.focus] = value
        self.cursors[self.focus] = cursor
        return changed

    def validate_fields(self) -> tuple[dict[str, str] | None, dict[str, str]]:
        """Validate every field; return env updates and a field->message map."""
        clean = {name: self.values[name].strip() for name in SETTINGS_ORDER}
        errors: dict[str, str] = {}
        base_url = clean["base_url"]
        parsed = urlparse(base_url)
        if not base_url:
            errors["base_url"] = "本地路由地址不能为空"
        elif parsed.scheme not in ("http", "https") or not parsed.netloc:
            errors["base_url"] = "本地路由地址需以 http:// 或 https:// 开头"
        if not clean["model"]:
            errors["model"] = "模型 / 路由组不能为空"
        if not clean["api_key"]:
            errors["api_key"] = "API Key 不能为空"
        numbers: dict[str, float] = {}
        for name, label in (
            ("input_price", "输入单价"),
            ("output_price", "输出单价"),
            ("timeout_s", "请求超时"),
        ):
            try:
                value = float(clean[name])
            except ValueError:
                errors[name] = f"{label}必须是数字"
                continue
            if not math.isfinite(value):
                errors[name] = f"{label}必须是有限数字"
            elif name == "timeout_s" and value <= 0:
                errors[name] = "请求超时必须大于 0"
            elif name != "timeout_s" and value < 0:
                errors[name] = f"{label}不能为负数"
            else:
                numbers[name] = value
        if errors:
            return None, errors
        updates = {
            "LLM_BASE_URL": base_url,
            "LLM_MODEL": clean["model"],
            "LLM_API_KEY": clean["api_key"],
            "LLM_INPUT_PRICE_PER_1M": f"{numbers['input_price']:g}",
            "LLM_OUTPUT_PRICE_PER_1M": f"{numbers['output_price']:g}",
            "LLM_TIMEOUT_SECONDS": f"{numbers['timeout_s']:g}",
        }
        return updates, {}

    def validate(self) -> tuple[dict[str, str] | None, str | None]:
        updates, errors = self.validate_fields()
        first = next((name for name in SETTINGS_ORDER if name in errors), None)
        return updates, errors.get(first) if first else None

    def apply_updates(self, updates: Mapping[str, str]) -> None:
        """Normalize the draft to validated values after a save."""
        for name, env, _label, _hint in SETTINGS_FIELDS:
            if env in updates:
                self.values[name] = updates[env]
                self.cursors[name] = len(updates[env])

# (label, summary path relative to real_datasheet_qa/) in experiment order.
HISTORY: tuple[tuple[str, str], ...] = (
    ("原始基线", "eval_summary.json"),
    ("H2 Unicode 引用", "experiments/h2_unicode/eval_summary.json"),
    ("H3 实体路由", "experiments/h3_entity_routing/eval_summary.json"),
    ("H5 提示词", "experiments/h5_grounded_format/eval_summary.json"),
    ("H6 max_tokens 4096", "experiments/h6_max_tokens/eval_summary.json"),
)
TYPE_ORDER: tuple[tuple[str, str], ...] = (
    ("simple", "单跳 simple"),
    ("multi_hop", "多跳 multi_hop"),
    ("table_timing", "表格/时序 table_timing"),
    ("unanswerable", "不可答 unanswerable"),
)
TYPE_LABELS = dict(TYPE_ORDER)


# ---------------------------------------------------------------------------
# Data model (pure: readable without Tern)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Summary:
    """One evaluation summary file: label, meta and the ``summary`` block."""

    label: str
    path: str
    model: str
    started_at: str
    all: dict[str, Any]
    by_type: dict[str, dict[str, Any]]


@dataclass
class EvalOverview:
    """Readable experiment summaries in order; ``current`` is the last one."""

    history: list[Summary] = field(default_factory=list)

    @property
    def current(self) -> Summary | None:
        return self.history[-1] if self.history else None


def _read_summary(path: Path, label: str, base: Path) -> Summary | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    summary = data.get("summary")
    if not isinstance(summary, dict) or not isinstance(summary.get("all"), dict):
        return None
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    by_type = {
        key: value
        for key, value in summary.items()
        if key in TYPE_LABELS and isinstance(value, dict)
    }
    try:
        rel = path.relative_to(base).as_posix()
    except ValueError:
        rel = path.name
    return Summary(
        label=label,
        path=rel,
        model=str(meta.get("model", "")),
        started_at=str(meta.get("started_at_utc", "")),
        all=summary["all"],
        by_type=by_type,
    )


def load_overview(base_dir: Path = BASE_DIR) -> EvalOverview:
    """Load the committed baseline and H2/H3/H5/H6 summaries in order."""
    history: list[Summary] = []
    for label, rel in HISTORY:
        summary = _read_summary(base_dir / rel, label, base_dir)
        if summary is not None:
            history.append(summary)
    return EvalOverview(history=history)


def load_examples(path: Path = QUESTIONS_PATH) -> list[tuple[str, str, str]]:
    """One frozen question per type: ``(id, type, question)`` for the chips."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows: list[dict[str, Any]] = []
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    examples: list[tuple[str, str, str]] = []
    for qtype, _label in TYPE_ORDER:
        for row in rows:
            question = row.get("question")
            if row.get("type") == qtype and isinstance(question, str) and question.strip():
                examples.append((str(row.get("id") or qtype), qtype, question.strip()))
                break
    return examples


def pct(value: Any, digits: int = 1) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "—"
    return f"{value * 100:.{digits}f}%"


def ratio(num: Any, den: Any) -> str:
    if isinstance(num, bool) or isinstance(den, bool):
        return "—"
    if not isinstance(num, int) or not isinstance(den, int):
        return "—"
    return f"{num}/{den}"


def delta_pp(before: Any, after: Any) -> str:
    """Signed change between two rates in percentage points (``—`` if missing)."""
    if isinstance(before, bool) or isinstance(after, bool):
        return "—"
    if not isinstance(before, (int, float)) or not isinstance(after, (int, float)):
        return "—"
    diff = (after - before) * 100
    if abs(diff) < 0.05:
        return "0.0"
    return f"{diff:+.1f}"


def short_label(label: str) -> str:
    """Compact experiment tag, e.g. ``H6 max_tokens 4096`` -> ``H6``."""
    match = re.match(r"^(H\d+)\b", label)
    return match.group(1) if match else label


def short_text(text: str, limit: int = 44) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


_CJK_CHAR = re.compile(r"[　-〿㐀-鿿＀-￯]")


def flow_text(text: str) -> str:
    """Fold a PDF/LLM quote's line breaks into one flowing paragraph.

    PDF text layers (and the model quoting them) break tables and wrapped
    lines into tiny fragments; rendered as-is each fragment becomes its own
    line. CJK lines join without a space, other lines with one.
    """
    out = ""
    for raw in str(text or "").splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        if out and not (_CJK_CHAR.match(out[-1]) or _CJK_CHAR.match(line[0])):
            out += " "
        out += line
    return out


# ---------------------------------------------------------------------------
# Draft editing (the program owns the input's text and caret)
# ---------------------------------------------------------------------------


def node_id_for_key(view: Mapping[str, Any], key: str | None) -> str | None:
    """Return Tern's derived node id for the focusable node built with ``key``.

    Tern addresses nodes by the id derived from their path in the view
    (region, then every key down the tree), not by the builder ``key`` alone.
    """
    if not key or tern_sdk is None:
        return None
    built = tern_sdk.reconcile.View.build(view)
    for node_id, tree in built.nodes().items():
        if tree.kind in ("input", "editor") and tree.props.get("key") == key:
            return node_id
    return None


def key_for_node_id(view: Mapping[str, Any], node_id: str | None) -> str | None:
    """Return the builder ``key`` of the node Tern addressed by ``node_id``."""
    if not isinstance(node_id, str) or tern_sdk is None:
        return None
    tree = tern_sdk.reconcile.View.build(view).nodes().get(node_id)
    key = tree.props.get("key") if tree is not None else None
    return key if isinstance(key, str) else None


def utf16_len(text: str) -> int:
    """Length of ``text`` in UTF-16 code units (Tern's caret unit)."""
    return len(text.encode("utf-16-le")) // 2


def insert_text(draft: str, cursor: int, text: str) -> tuple[str, int]:
    return draft[:cursor] + text + draft[cursor:], cursor + len(text)


def apply_edit_key(draft: str, cursor: int, key: Any) -> tuple[str, int]:
    """Apply one editing key to ``(draft, cursor)``; returns the new pair."""
    name = getattr(key, "name", "")
    ctrl = bool(getattr(key, "ctrl", False))
    alt = bool(getattr(key, "alt", False))
    meta = bool(getattr(key, "meta", False))
    text = getattr(key, "text", None)
    if name == "paste" and text:
        return insert_text(draft, cursor, text)
    if name == "backspace" and cursor > 0:
        return draft[: cursor - 1] + draft[cursor:], cursor - 1
    if name == "delete":
        return draft[:cursor] + draft[cursor + 1 :], cursor
    if name == "left" or (ctrl and name == "b"):
        return draft, max(cursor - 1, 0)
    if name == "right" or (ctrl and name == "f"):
        return draft, min(cursor + 1, len(draft))
    if name == "home" or (ctrl and name == "a"):
        return draft, 0
    if name == "end" or (ctrl and name == "e"):
        return draft, len(draft)
    if ctrl and name == "u":
        return draft[cursor:], 0
    if text is not None and not (ctrl or alt or meta):
        return insert_text(draft, cursor, text)
    return draft, cursor


# ---------------------------------------------------------------------------
# Console: state, worker thread and views
# ---------------------------------------------------------------------------

Runner = Callable[..., dict[str, Any]]


def runner_accepts_phases(runner: Runner | None) -> bool:
    """True when ``runner`` can be called with an ``on_phase`` keyword."""
    if runner is None:
        return False
    try:
        params = inspect.signature(runner).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        param.name == "on_phase" or param.kind is inspect.Parameter.VAR_KEYWORD
        for param in params
    )


class Console:
    """State and Tern views of the console; no I/O beyond the injected runner."""

    def __init__(
        self,
        overview: EvalOverview,
        examples: list[tuple[str, str, str]],
        *,
        runner: Runner | None = None,
        snippets: dict[str, str] | None = None,
        page_lookup: Callable[[str, int], str] | None = None,
        history_dir: str | Path | None = None,
        k: int = DEFAULT_K,
        settings: Mapping[str, str] | None = None,
        save_settings: Callable[[dict[str, str]], str | None] | None = None,
        test_connection: Callable[[dict[str, str]], str] | None = None,
    ) -> None:
        self.overview = overview
        self.examples = examples
        self.example_map = {qid: question for qid, _qtype, question in examples}
        self.runner = runner
        self.snippets = snippets or {}
        self.page_lookup = page_lookup
        self.history_dir = Path(history_dir) if history_dir is not None else None
        self.k = k
        self.form = SettingsForm(settings)
        self.saved_settings = dict(self.form.values)
        self.form_errors: dict[str, str] = {}
        self.save_settings = save_settings
        self.test_connection = test_connection
        self.key_revealed = False
        self.save_message: str | None = None
        self.save_error = False
        self.test_message: str | None = None
        self.test_error = False
        self.testing = False
        self.tab = "ask"
        self.draft = ""
        self.cursor = 0
        self.input_focused = True
        self._refocus_pending = False
        self.example_filled = False
        self.show_rejected = False
        self.show_diagnostics = False
        self.show_env = False
        self.settings_leave_confirm = False
        self.loading = False
        self.cancelled = False
        self.question: str | None = None
        self.result: dict[str, Any] | None = None
        self.error: str | None = None
        self.elapsed_ms: int | None = None
        self.citation_cursor: str | None = None
        self.citation_open: str | None = None
        self.history: list[dict[str, Any]] = []
        self.show_history = False
        self.history_cursor: str | None = None
        self.history_clear_confirm = False
        self.export_message: str | None = None
        self.export_error = False
        self._history_seq = 0
        self._started = 0.0
        self._dirty = False
        self._request_id = 0
        self.phase = PHASES[0][0]
        self.phase_detail = ""
        self.eval_mode = EVAL_MODES[0]
        self._phase_aware = runner_accepts_phases(runner)
        self._queue: queue.Queue[tuple[int, str, dict[str, Any] | None, str | None]] = queue.Queue()
        self._phase_queue: queue.Queue[tuple[int, str, str]] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._test_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self._test_thread: threading.Thread | None = None
        self._load_history()

    @property
    def settings_dirty(self) -> bool:
        """True when the settings draft differs from the last saved values."""
        return self.form.values != self.saved_settings

    # ----- actions -----

    def _touch(self) -> None:
        self._dirty = True

    def take_dirty(self) -> bool:
        """True once after a callback changed state outside the key path."""
        was = self._dirty
        self._dirty = False
        return was

    # ----- citation drawer, history and export -----

    def _all_citation_entries(self) -> list[dict[str, Any]]:
        if self.result is None:
            return []
        entries: list[dict[str, Any]] = []
        for i, citation in enumerate(self.result.get("citations") or []):
            entries.append({"id": f"cite-{i}", "status": "valid", "index": i, "citation": citation})
        for i, citation in enumerate(self.result.get("rejected_citations") or []):
            entries.append({"id": f"reject-{i}", "status": "rejected", "index": i, "citation": citation})
        return entries

    def _visible_citation_entries(self) -> list[dict[str, Any]]:
        entries = self._all_citation_entries()
        if self.show_rejected:
            return entries
        return [entry for entry in entries if entry["status"] == "valid"]

    def _citation_entry(self, entry_id: str | None) -> dict[str, Any] | None:
        if not entry_id:
            return None
        for entry in self._all_citation_entries():
            if entry["id"] == entry_id:
                return entry
        return None

    def _sync_citation_cursor(self) -> None:
        entries = self._visible_citation_entries()
        ids = [entry["id"] for entry in entries]
        if self.citation_cursor not in ids:
            self.citation_cursor = ids[0] if ids else None
        if self.citation_open is not None and self.citation_open not in ids:
            self.citation_open = None

    def move_citation(self, step: int = 1) -> None:
        entries = self._visible_citation_entries()
        if not entries:
            return
        ids = [entry["id"] for entry in entries]
        if self.citation_cursor not in ids:
            index = 0 if step >= 0 else len(ids) - 1
        else:
            index = max(0, min(len(ids) - 1, ids.index(self.citation_cursor) + step))
        self.citation_cursor = ids[index]
        if self.citation_open is not None:
            self.citation_open = self.citation_cursor
        self._touch()

    def open_citation(self, entry_id: str | None = None) -> None:
        target = entry_id or self.citation_cursor
        if self._citation_entry(target) is None:
            return
        self.show_history = False
        self.history_clear_confirm = False
        self.citation_cursor = target
        self.citation_open = target
        self._touch()

    def close_citation(self) -> None:
        if self.citation_open is not None:
            self.citation_open = None
            if self.tab == "ask":
                self.input_focused = True
            self._touch()

    def _load_history(self) -> None:
        if self.history_dir is None:
            return
        path = self.history_dir / "history.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        items = data.get("items") if isinstance(data, dict) else data
        if not isinstance(items, list):
            return
        clean: list[dict[str, Any]] = []
        for item in items:
            if (
                isinstance(item, dict)
                and isinstance(item.get("result"), dict)
                and isinstance(item.get("question"), str)
                and item.get("id")
            ):
                clean.append(item)
        self.history = clean[:MAX_HISTORY]

    def _persist_history(self) -> None:
        if self.history_dir is None:
            return
        path = self.history_dir / "history.json"
        try:
            if not self.history:
                path.unlink(missing_ok=True)
                return
            self.history_dir.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".json.tmp")
            payload = {"version": 1, "items": self.history}
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            return

    def _remember_result(self, question: str | None, result: dict[str, Any]) -> None:
        if self.history_dir is None or not question:
            return
        self._history_seq += 1
        entry = {
            "id": f"h{time.time_ns()}-{self._history_seq}",
            "saved_at": _utc_now_iso(),
            "question": question,
            "result": result,
        }
        self.history.insert(0, entry)
        del self.history[MAX_HISTORY:]
        if self.history_cursor is None:
            self.history_cursor = entry["id"]
        self._persist_history()

    def _finish_result(self, question: str | None, result: dict[str, Any]) -> None:
        """Common bookkeeping when a real answer arrives (not for replays)."""
        self.show_rejected = False
        self.show_diagnostics = False
        self.citation_open = None
        self.citation_cursor = None
        self._sync_citation_cursor()
        self._remember_result(question, result)

    def open_history(self) -> None:
        if self.show_history:
            return
        self.citation_open = None
        self.show_history = True
        self.history_clear_confirm = False
        if self.history and (self.history_cursor is None or self.history_cursor not in [e.get("id") for e in self.history]):
            self.history_cursor = str(self.history[0].get("id"))
        self._touch()

    def close_history(self) -> None:
        if self.show_history:
            self.show_history = False
            if self.tab == "ask":
                self.input_focused = True
            self.history_clear_confirm = False
            self._touch()

    def move_history(self, step: int = 1) -> None:
        if not self.history:
            return
        ids = [str(entry.get("id")) for entry in self.history]
        if self.history_cursor not in ids:
            index = 0 if step >= 0 else len(ids) - 1
        else:
            index = max(0, min(len(ids) - 1, ids.index(self.history_cursor) + step))
        self.history_cursor = ids[index]
        self._touch()

    def confirm_clear_history(self) -> None:
        if not self.history:
            self.history_clear_confirm = False
            self._touch()
            return
        if not self.history_clear_confirm:
            self.history_clear_confirm = True
            self._touch()
            return
        self.clear_history()

    def clear_history(self) -> None:
        self.history = []
        self.history_cursor = None
        self.history_clear_confirm = False
        self.show_history = False
        if self.tab == "ask":
            self.input_focused = True
        self._persist_history()
        self._touch()

    def load_history_entry(self, entry_id: str | None = None) -> None:
        target = entry_id or self.history_cursor
        entry = next((e for e in self.history if str(e.get("id")) == target), None) if target else None
        if entry is None:
            return
        result = dict(entry.get("result") or {})
        result["_from_history"] = True
        self.tab = "ask"
        self.input_focused = True
        self.loading = False
        self.cancelled = False
        self.error = None
        self.question = str(entry.get("question") or result.get("question") or "")
        self.result = result
        self.elapsed_ms = None
        self.show_rejected = False
        self.show_diagnostics = False
        self.show_history = False
        self.history_clear_confirm = False
        self.citation_open = None
        self.citation_cursor = None
        self.export_message = None
        self.export_error = False
        self._sync_citation_cursor()
        self._touch()

    def export_result(self) -> None:
        if self.result is None:
            return
        if self.history_dir is None:
            self.export_error = True
            self.export_message = "未配置本地导出目录（index/recent_qa）。"
            self._touch()
            return
        try:
            export_dir = self.history_dir / "exports"
            export_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            path = export_dir / f"qa-{stamp}.md"
            sequence = 1
            while path.exists():
                sequence += 1
                path = export_dir / f"qa-{stamp}-{sequence}.md"
            path.write_text(build_export_markdown(self.question or "", self.result), encoding="utf-8")
        except OSError as exc:
            self.export_error = True
            self.export_message = f"导出失败：{exc}"
            self._touch()
            return
        self.export_error = False
        self.export_message = f"已导出 Markdown：{path.name}（index/recent_qa/exports/）"
        self._touch()

    def switch_tab(self, tab: str) -> None:
        if tab in ("ask", "eval", "settings"):
            self.tab = tab
            self.input_focused = True
            self.settings_leave_confirm = False
            self.citation_open = None
            self.citation_cursor = None
            self.show_history = False
            self.history_clear_confirm = False
            self._touch()

    def toggle_eval_mode(self) -> None:
        self.switch_eval_mode("compare" if self.eval_mode == "types" else "types")

    def switch_eval_mode(self, mode: str | None) -> None:
        if mode in EVAL_MODES and mode != self.eval_mode:
            self.eval_mode = mode
            self._touch()

    def toggle_rejected(self) -> None:
        self.show_rejected = not self.show_rejected
        self._touch()

    def toggle_diagnostics(self) -> None:
        self.show_diagnostics = not self.show_diagnostics
        self._touch()

    def toggle_details(self) -> None:
        """The `d` key: open both detail groups, or close both when any is open."""
        open_now = self.show_rejected or self.show_diagnostics
        self.show_rejected = not open_now
        self.show_diagnostics = not open_now
        self._touch()

    def toggle_env(self) -> None:
        self.show_env = not self.show_env
        self._touch()

    def dismiss_leave(self) -> None:
        self.settings_leave_confirm = False
        if self.tab == "settings":
            self.input_focused = True
        self._touch()

    def leave_settings(self) -> None:
        self.settings_leave_confirm = False
        self.switch_tab("ask")

    def focus_id(self) -> str | None:
        if not self.input_focused:
            return None
        if self.tab == "ask":
            return "ask.input"
        if self.tab == "settings":
            return self.form.focus_id()
        return None

    def focus_node_id(self) -> str | None:
        """Derived Tern id of the focused input (the id the ``focus`` op takes)."""
        return node_id_for_key(self.view(), self.focus_id())

    def blur_ask_input(self) -> None:
        """Drop the composer caret after an outside click (ask tab)."""
        if self._refocus_pending:
            # Tern sends the suggestion's activate before the input's outside
            # action for the same click; keep the caret the click asked for.
            self._refocus_pending = False
            if self.tab == "ask":
                self.input_focused = True
            return
        if self.tab == "ask" and self.input_focused:
            self.input_focused = False
            self._touch()

    def blur_field(self, name: str) -> None:
        """Drop a settings field's caret after an outside click."""
        if self.tab == "settings" and self.input_focused and self.form.focus == name:
            self.input_focused = False
            self._touch()

    def handle_focus(self, node_id: str | None) -> None:
        if not node_id:
            return
        key = key_for_node_id(self.view(), node_id)
        if self.tab == "ask":
            if key == "ask.input":
                self.input_focused = True
        elif self.tab == "settings" and key is not None and self.form.focus_from_id(key):
            self.input_focused = True

    def toggle_reveal(self) -> None:
        self.key_revealed = not self.key_revealed
        self._touch()

    def handle_action(self, event: Any) -> bool:
        """Handle raw ActionEvents not consumed by a node callback."""
        node_id = getattr(event, "id", None)
        act = getattr(event, "act", None)
        if self.tab == "settings" and act in ("reveal", "toggle", "click"):
            key = key_for_node_id(self.view(), node_id)
            if key == SETTINGS_FIELD_IDS["api_key"]:
                self.toggle_reveal()
                return True
        return False

    def clear(self) -> None:
        if self.draft or self.cursor or self.example_filled:
            self.draft, self.cursor = "", 0
            self.example_filled = False
            self._touch()

    def submit(self, question: str) -> None:
        question = question.strip()
        if not question or self.loading:
            return
        self.tab = "ask"
        self.draft, self.cursor = "", 0
        self.example_filled = False
        self.show_rejected = False
        self.show_diagnostics = False
        self.citation_cursor = None
        self.citation_open = None
        self.show_history = False
        self.history_clear_confirm = False
        self.export_message = None
        self.export_error = False
        self.loading = True
        self.cancelled = False
        self.question = question
        self.result = None
        self.error = None
        self.elapsed_ms = None
        self.phase = PHASES[0][0]
        self.phase_detail = ""
        self._started = time.perf_counter()
        self._request_id += 1
        request_id = self._request_id
        self._thread = threading.Thread(target=self._work, args=(question, request_id), daemon=True)
        self._thread.start()
        self._touch()

    def retry(self) -> None:
        if self.question and not self.loading:
            self.submit(self.question)

    def cancel(self) -> None:
        """Stop waiting for the in-flight question; a late result is ignored."""
        if not self.loading:
            return
        self.loading = False
        self.cancelled = True
        self._request_id += 1
        self.result = None
        self.error = None
        self.elapsed_ms = None
        self.phase = PHASES[0][0]
        self.phase_detail = ""
        self.citation_cursor = None
        self.citation_open = None
        self._touch()

    def _work(self, question: str, request_id: int) -> None:
        def on_phase(phase: str, detail: str = "") -> None:
            self._phase_queue.put((request_id, str(phase), str(detail or "")))

        try:
            if self.runner is None:
                raise RuntimeError("未配置模型调用")
            if self._phase_aware:
                result = self.runner(question, on_phase=on_phase)
            else:
                result = self.runner(question)
            self._queue.put((request_id, "ok", result, None))
        except Exception as exc:  # noqa: BLE001 - LLMError and anything else become an error card
            self._queue.put((request_id, "error", None, str(exc) or exc.__class__.__name__))

    def _drain_phases(self) -> bool:
        """Apply pending phase reports for the in-flight request; True when changed."""
        changed = False
        while True:
            try:
                request_id, phase, detail = self._phase_queue.get_nowait()
            except queue.Empty:
                return changed
            if request_id != self._request_id or not self.loading:
                continue
            if phase not in PHASE_LABELS:
                continue
            if (phase, detail) != (self.phase, self.phase_detail):
                self.phase = phase
                self.phase_detail = detail
                changed = True

    def poll_worker(self) -> bool:
        """Apply a finished worker result if one is waiting; True when state changed."""
        changed = self._drain_phases()
        try:
            request_id, kind, result, error = self._queue.get_nowait()
        except queue.Empty:
            pass
        else:
            if request_id == self._request_id and self.loading:
                self.loading = False
                self.elapsed_ms = int((time.perf_counter() - self._started) * 1000)
                if kind == "ok" and isinstance(result, dict):
                    self.result = result
                    self.error = None
                    question = self.question or str(result.get("question") or "")
                    self._finish_result(question, result)
                else:
                    self.result = None
                    self.error = error
                    self.citation_cursor = None
                    self.citation_open = None
                changed = True
        try:
            kind, message = self._test_queue.get_nowait()
        except queue.Empty:
            pass
        else:
            self.testing = False
            self.test_error = kind != "ok"
            self.test_message = message if kind == "ok" else f"测试失败：{message}"
            changed = True
        return changed

    # ----- settings tab actions -----

    def save_form(self) -> None:
        self.settings_leave_confirm = False
        updates, errors = self.form.validate_fields()
        first = next((name for name in SETTINGS_ORDER if name in errors), None)
        error = errors.get(first) if first else None
        self.form_errors = dict(errors)
        if error is None and self.save_settings is None:
            error = "当前会话没有可用的配置存储"
        if error is None and updates is not None and self.save_settings is not None:
            try:
                error = self.save_settings(updates)
            except Exception as exc:  # noqa: BLE001 - shown on the settings tab
                error = str(exc) or exc.__class__.__name__
        if error:
            if first is not None:
                self.form.focus = first
            self.save_error = True
            self.save_message = f"保存失败：{error}"
        elif updates is not None:
            self.form.apply_updates(updates)
            self.saved_settings = dict(self.form.values)
            self.form_errors.clear()
            self.save_error = False
            self.save_message = "已保存到 .env 并应用；下一次提问立即生效。"
        self._touch()

    def test_form(self) -> None:
        self.settings_leave_confirm = False
        updates, errors = self.form.validate_fields()
        first = next((name for name in SETTINGS_ORDER if name in errors), None)
        error = errors.get(first) if first else None
        self.form_errors = dict(errors)
        if error is None and self.test_connection is None:
            error = "当前会话没有可用的连接测试"
        if error or updates is None:
            if first is not None:
                self.form.focus = first
            self.test_error = True
            self.test_message = error or "配置无效"
            self._touch()
            return
        if self.testing:
            return
        self.testing = True
        self.test_error = False
        self.test_message = "正在测试连接…"
        self._touch()
        tester = self.test_connection
        assert tester is not None

        def work() -> None:
            try:
                message = tester(updates)
                self._test_queue.put(("ok", str(message)))
            except Exception as exc:  # noqa: BLE001 - shown on the settings tab
                self._test_queue.put(("error", str(exc) or exc.__class__.__name__))

        self._test_thread = threading.Thread(target=work, daemon=True)
        self._test_thread.start()

    def loading_seconds(self) -> int:
        """Whole seconds waited by the in-flight question (0 when not loading)."""
        if not self.loading:
            return 0
        return max(int(time.perf_counter() - self._started), 0)

    def ask_sync(self, question: str) -> None:
        """Answer one question in the calling thread (plain ``--question`` mode)."""
        question = question.strip()
        if not question:
            return
        self.tab = "ask"
        self.cancelled = False
        self.loading = False
        self.show_history = False
        self.history_clear_confirm = False
        self.question = question
        started = time.perf_counter()
        try:
            if self.runner is None:
                raise RuntimeError("未配置模型调用")
            result = self.runner(question)
            self.result = result
            self.error = None
            self._finish_result(question, result)
        except Exception as exc:  # noqa: BLE001 - shown as the error card
            self.result = None
            self.error = str(exc) or exc.__class__.__name__
            self.citation_cursor = None
            self.citation_open = None
        self.elapsed_ms = int((time.perf_counter() - started) * 1000)

    def handle_key(self, key: Any) -> bool:
        """Handle one key press; returns True when the app should quit."""
        name = getattr(key, "name", "")
        ctrl = bool(getattr(key, "ctrl", False))
        shift = bool(getattr(key, "shift", False))
        alt = bool(getattr(key, "alt", False))
        meta = bool(getattr(key, "meta", False))
        if ctrl and name in ("c", "d"):
            return True
        if self.tab == "settings":
            if name == "escape":
                if self.settings_dirty and not self.settings_leave_confirm:
                    self.settings_leave_confirm = True
                    self._touch()
                else:
                    self.leave_settings()
            elif name in ("tab", "backtab"):
                self.input_focused = True
                self.form.cycle(-1 if name == "backtab" or shift else 1)
                self._touch()
            elif name == "enter":
                self.save_form()
            elif ctrl and name == "t":
                self.test_form()
            elif self.input_focused and self.form.handle_key(key):
                self.form_errors.pop(self.form.focus, None)
                self.settings_leave_confirm = False
                self.save_message = None
                self.save_error = False
                self.test_message = None
                self.test_error = False
                self._touch()
            return False
        if name in ("tab", "backtab"):
            order = ("ask", "eval", "settings")
            step = -1 if name == "backtab" or shift else 1
            self.switch_tab(order[(order.index(self.tab) + step) % len(order)])
            return False
        if self.tab == "eval":
            if name in ("escape", "q", "1"):
                self.switch_tab("ask")
            elif name == "2":
                self.switch_tab("eval")
            elif name == "3":
                self.switch_tab("settings")
            elif name == "c" and self.eval_previous is not None:
                self.toggle_eval_mode()
            return False
        if self.show_history:
            if name == "escape":
                self.close_history()
            elif name in ("up", "down"):
                self.move_history(-1 if name == "up" else 1)
            elif name == "enter" and self.history_cursor:
                self.load_history_entry(self.history_cursor)
            return False
        if name == "enter":
            if (
                not self.draft
                and not (ctrl or alt or meta)
                and self.result is not None
                and not self.loading
                and self.citation_cursor
                and self._citation_entry(self.citation_cursor) is not None
            ):
                self.open_citation(self.citation_cursor)
                return False
            self.submit(self.draft)
            return False
        if name == "escape":
            if self.citation_open is not None:
                self.close_citation()
            elif self.loading:
                self.cancel()
            elif self.draft:
                self.clear()
            elif self.citation_cursor is not None:
                self.citation_cursor = None
                self._touch()
            return False
        if (
            not self.loading
            and not (ctrl or alt or meta)
            and self.result is not None
            and not self.draft
            and name in ("up", "down")
        ):
            entries = self._visible_citation_entries()
            if entries:
                self.move_citation(-1 if name == "up" else 1)
                return False
        idle = (
            not self.loading
            and self.result is None
            and self.error is None
            and not self.cancelled
        )
        if not (ctrl or alt or meta) and not self.draft:
            if idle and name in ("1", "2", "3", "4"):
                self._fill_example(int(name) - 1)
                return False
            if self.result is not None and name == "d":
                self.toggle_details()
                return False
        if not self.input_focused:
            return False
        self.draft, self.cursor = apply_edit_key(self.draft, self.cursor, key)
        self.example_filled = False
        return False

    def _fill_example(self, index: int) -> None:
        if 0 <= index < len(self.examples):
            _qid, _qtype, question = self.examples[index]
            self.tab = "ask"
            self.input_focused = True
            self.draft = question
            self.cursor = len(question)
            self.example_filled = True
            self._touch()

    def _activate_suggestion(self, event: Any) -> None:
        item = getattr(event, "item", None)
        question = self.example_map.get(item or "")
        if question:
            self.tab = "ask"
            self.input_focused = True
            self._refocus_pending = True
            self.draft = question
            self.cursor = len(question)
            self.example_filled = True
            self._touch()

    # ----- views -----

    def view(self) -> dict[str, list[Any]]:
        children = [self._head(), self._tabs()]
        if self.tab == "ask":
            children.extend(self._ask_nodes())
        elif self.tab == "eval":
            eval_children: list[Any] = []
            if self.overview.current is not None:
                eval_children.append(self._stats())
            eval_children.extend(self._eval_nodes())
            children.append(ui.col(*eval_children, role="eval-col", key="eval.page"))
        else:
            children.append(
                ui.col(*self._settings_nodes(), role="settings-col", key="settings.page")
            )
        layer: list[Any] = []
        if self.tab == "ask":
            if self.citation_open:
                entry = self._citation_entry(self.citation_open)
                if entry is not None:
                    layer.append(self._citation_overlay(entry))
            elif self.show_history:
                layer.append(self._history_overlay())
        view: dict[str, list[Any]] = {
            "main": [ui.scroll(*children, gap="sm", key="main.scroll", grow=1, basis=0)],
            "dock": [self._legend()],
        }
        if layer:
            view["layer"] = layer
        return view

    def overview_plain_nodes(self) -> list[Any]:
        return [self._stats(), *self._eval_nodes()]

    def result_plain_nodes(self) -> list[Any]:
        if self.error is not None:
            return [ui.text(f"调用失败：{self.error}")]
        if self.result is None:
            return [ui.text("没有结果")]
        return self._result_nodes(self.result, expand_all=True)

    def _head(self) -> Any:
        right: list[Any] = []
        if self.tab == "ask":
            label = f"最近问答（{len(self.history)}）" if self.history else "最近问答"
            right.append(
                ui.button(
                    label,
                    icon="history",
                    size="sm",
                    variant="quiet",
                    key="ask.history.open",
                    on_click=lambda _: self.open_history(),
                )
            )
        return ui.row(
            ui.text([ui.span("Datasheet QA", "title"), ui.span("  真实数据手册问答", "muted")], key="head.title"),
            *right,
            justify="between",
            align="center",
            key="head",
        )

    def _stats(self) -> Any:
        current = self.overview.current
        if current is None:
            return ui.empty(
                icon="warn",
                title="没有评测摘要",
                text="未找到 real_datasheet_qa 下的 eval_summary.json。",
                key="stats.empty",
            )
        a = current.all
        items = [
            {
                "label": "可答题准确率",
                "value": pct(a.get("answer_accuracy")),
                "sub": f"{ratio(a.get('answer_correct'), a.get('n_answerable'))} · {current.label}",
            },
            {
                "label": "过度拒答",
                "value": pct(a.get("over_refusal_rate")),
                "sub": ratio(a.get("over_refusal_count"), a.get("n_answerable")),
                "tone": "warning",
            },
            {
                "label": "不可答拒答",
                "value": pct(a.get("refusal_accuracy")),
                "sub": ratio(a.get("refusal_correct"), a.get("n_unanswerable")),
            },
            {
                "label": "引用有效率",
                "value": pct(a.get("citation_valid_rate"), 2),
                "sub": ratio(a.get("citation_valid_citations"), a.get("citation_proposed")),
            },
        ]
        return ui.stats(items, key="stats")

    def _tabs(self) -> Any:
        return ui.tabs(
            [
                {"id": "ask", "label": "问答"},
                {"id": "eval", "label": "评测"},
                {"id": "settings", "label": "配置"},
            ],
            active=self.tab,
            key="nav",
            on_select=lambda ev: self.switch_tab(getattr(ev, "item", None) or "ask"),
        )

    def _composer(self) -> Any:
        button: dict[str, Any] = {
            "act": "submit",
            "text": "提问",
            "icon": "send",
            "variant": "primary",
            "keys": ["enter"],
        }
        if self.loading:
            button["busy"] = True
        elif not self.draft:
            button["disabled"] = "先输入问题"
        return ui.input(
            self.draft,
            cursor=utf16_len(self.draft[: self.cursor]),
            placeholder="输入数据手册问题，Enter 提问",
            variant="field",
            icon="search",
            clear=True,
            buttons=[button],
            key="ask.input",
            on_action={
                "submit": lambda _ev: self.submit(self.draft),
                "clear": lambda _ev: self.clear(),
                "blur": lambda _ev: self.blur_ask_input(),
            },
            actions={"outside": "blur"},
        )

    @staticmethod
    def _question_node(question: str) -> Any:
        return ui.col(
            ui.text([ui.span("你", "muted")], role="question-who", key="ask.question.who"),
            ui.text(question, role="question-text", key="ask.question.text"),
            gap="none",
            role="question-quote",
            key="ask.question",
        )

    def _phase_index(self) -> int:
        ids = [pid for pid, _label in PHASES]
        return ids.index(self.phase) if self.phase in ids else 0

    def _phase_row(self) -> Any:
        current = self._phase_index()
        parts: list[Any] = []
        for i, (pid, name) in enumerate(PHASES):
            if i < current:
                badge = ui.badge(f"✓ {name}", tone="success", key=f"ask.phase.{pid}")
            elif i == current:
                badge = ui.badge(f"● {name}", tone="accent", key=f"ask.phase.{pid}")
            else:
                badge = ui.badge(f"○ {name}", tone="muted", key=f"ask.phase.{pid}")
            parts.append(badge)
            if i < len(PHASES) - 1:
                parts.append(ui.text([ui.span("→", "muted")], key=f"ask.phase.sep.{i}"))
        return ui.row(*parts, gap="xs", align="center", role="phase-row", key="ask.phase")

    def _phase_caption(self) -> str:
        caption = f"当前阶段：{PHASES[self._phase_index()][1]}"
        if self.phase_detail:
            caption += f" · {self.phase_detail}"
        return caption

    def _ask_nodes(self) -> list[Any]:
        if self.loading:
            content: list[Any] = [self._composer()]
            if self.question:
                content.append(self._question_node(self.question))
            secs = self.loading_seconds()
            busy = PHASE_BUSY_COPY.get(self.phase, PHASE_BUSY_COPY[PHASES[0][0]])
            label = f"{busy}（已等待 {secs} s）" if secs else busy
            card: list[Any] = [
                ui.row(ui.spinner(label), gap="sm", align="center", key="ask.loading.row"),
                self._phase_row(),
                ui.text(
                    [ui.span(self._phase_caption(), "muted")],
                    role="phase-detail",
                    key="ask.phase.detail",
                ),
            ]
            if secs > SLOW_WAIT_SECONDS:
                card.append(
                    ui.text(
                        [ui.span(f"已等待 {secs} s · Esc 取消", "muted")],
                        role="loading-hint",
                        key="ask.loading.hint",
                    )
                )
            card.extend(
                [
                    ui.skeleton("text", lines=3, key="ask.loading.skeleton"),
                    ui.row(
                        ui.button(
                            "停止",
                            icon="stop",
                            size="sm",
                            variant="quiet",
                            keys=["esc"],
                            key="ask.cancel",
                            on_click=lambda _: self.cancel(),
                        ),
                        justify="end",
                        key="ask.loading.actions",
                    ),
                ]
            )
            content.append(ui.card(*card, key="ask.loading", tone="accent"))
        elif self.cancelled and self.question:
            content = [self._composer(), self._question_node(self.question)]
            content.append(
                ui.card(
                    ui.text([ui.span("本次提问已取消。", "muted")]),
                    head="已取消",
                    icon="stop",
                    end=ui.button(
                        "重试",
                        icon="repeat",
                        size="sm",
                        key="ask.retry",
                        on_click=lambda _: self.retry(),
                    ),
                    key="ask.cancelled",
                )
            )
        elif self.error is not None:
            content = [self._composer()]
            if self.question:
                content.append(self._question_node(self.question))
            content.append(
                ui.card(
                    ui.code(f"模型调用失败：{self.error}", wrap=True, key="ask.error.code"),
                    ui.text([ui.span("下一步：" + error_hint(self.error or ""), "muted")], key="ask.error.hint"),
                    ui.row(
                        ui.button(
                            "重试",
                            icon="repeat",
                            size="sm",
                            variant="primary",
                            key="ask.retry",
                            on_click=lambda _: self.retry(),
                        ),
                        ui.button(
                            "打开配置",
                            icon="gear",
                            size="sm",
                            key="ask.open_settings",
                            on_click=lambda _: self.switch_tab("settings"),
                        ),
                        gap="sm",
                        align="center",
                        key="ask.error.actions",
                    ),
                    head="调用失败",
                    icon="warn",
                    tone="error",
                    end=ui.badge("错误", tone="error", key="ask.error.badge"),
                    key="ask.error",
                )
            )
        elif self.result is not None:
            content = [self._composer()]
            if self.history_dir is not None:
                content.append(
                    ui.text(
                        [ui.span("新提问将替换当前结果；上一结果保存在「最近问答」。", "muted")],
                        role="replace-hint",
                        key="ask.replace.hint",
                    )
                )
            content.extend(self._result_nodes(self.result))
        else:
            content = self._idle_nodes()
        return [ui.col(*content, role="ask-col", key="ask.page")]

    def _idle_nodes(self) -> list[Any]:
        if not self.examples:
            return [
                self._composer(),
                ui.empty(
                    icon="search",
                    title="输入问题开始",
                    text="仅依据检索到的数据手册片段回答，并为每条结论给出可核验引用。",
                    key="ask.empty",
                ),
            ]
        items = [
            {
                "id": qid,
                "text": question,
                "detail": EXAMPLE_TYPE_LABELS.get(qtype, qtype),
                "icon": EXAMPLE_TYPE_ICONS.get(qtype, "prompt"),
            }
            for qid, qtype, question in self.examples
        ]
        caption = (
            "已填入 · Enter 提问"
            if self.example_filled and self.draft
            else "示例问题 · 按 1–4 或点击填入"
        )
        return [
            ui.col(
                ui.text("问数据手册", role="hero-title", key="ask.hero.title"),
                ui.text(
                    [ui.span("仅依据检索到的数据手册片段回答，每条结论附可核验引用。", "muted")],
                    role="hero-sub",
                    key="ask.hero.sub",
                ),
                self._composer(),
                ui.text([ui.span(caption, "muted")], role="examples-cap", key="ask.examples.cap"),
                ui.suggestions(
                    items,
                    variant="cards",
                    key="ask.suggestions",
                    on_activate=lambda ev: self._activate_suggestion(ev),
                ),
                gap="xs",
                role="ask-stage",
                key="ask.stage",
            )
        ]

    @staticmethod
    def _section_head(text: str, key: str, icon: str | None = None) -> Any:
        label = ui.text([ui.span(text)], key=f"{key}.text")
        if icon is None:
            return ui.col(label, role="section-title", key=key)
        return ui.row(ui.icon(icon, tone="muted"), label, gap="xs", align="center", role="section-title", key=key)

    def _result_nodes(self, result: dict[str, Any], *, expand_all: bool = False) -> list[Any]:
        nodes: list[Any] = []
        if self.question:
            nodes.append(self._question_node(self.question))
        nodes.append(self._answer_card(result))
        errors = [
            str(err)
            for err in (result.get("errors") or [])
            if not str(err).startswith("rejected citation (") and str(err) != "no_hits"
        ]
        parse_error = result_state(result) == "parse_error"
        if errors:
            nodes.append(
                ui.card(
                    ui.md("\n".join(f"- `{err}`" for err in errors)),
                    head="解析错误" if parse_error else "错误与告警",
                    icon="warn",
                    tone="error" if parse_error else "warning",
                    key="ask.warnings",
                )
            )
        citations = result.get("citations") or []
        if citations:
            nodes.append(
                ui.col(
                    self._section_head(
                        f"通过原文校验的引用（{len(citations)}）", "ask.citations.head", icon="shield"
                    ),
                    self._citations_table(citations),
                    gap="xs",
                    role="citations",
                    key="ask.citations.section",
                )
            )
        rejected = result.get("rejected_citations") or []
        if rejected:
            nodes.append(
                ui.button(
                    f"被拒引用（{len(rejected)}）",
                    icon="chev" if self.show_rejected else "chev-r",
                    size="sm",
                    variant="quiet",
                    keys=["d"],
                    tone="warning",
                    key="ask.rejected.toggle",
                    on_click=lambda _: self.toggle_rejected(),
                )
            )
            if self.show_rejected or expand_all:
                nodes.append(self._rejected_table(rejected))
        hits = result.get("hits") or []
        retrieval_ms = result.get("retrieval_ms")
        head_bits: list[str] = []
        if hits:
            extra = f" · {retrieval_ms} ms" if isinstance(retrieval_ms, (int, float)) else ""
            head_bits.append(f"检索命中（top-{len(hits)}{extra}）")
        head_bits.append("处理流程")
        nodes.append(
            ui.button(
                " · ".join(head_bits),
                icon="chev" if self.show_diagnostics else "chev-r",
                size="sm",
                variant="quiet",
                keys=["d"],
                key="ask.diagnostics.toggle",
                on_click=lambda _: self.toggle_diagnostics(),
            )
        )
        if self.show_diagnostics or expand_all:
            if hits:
                nodes.append(self._hits_table(hits))
            nodes.append(self._trace(result))
        nodes.append(
            ui.row(
                ui.button(
                    "导出 Markdown",
                    icon="download",
                    size="sm",
                    variant="quiet",
                    key="ask.export",
                    on_click=lambda _: self.export_result(),
                ),
                gap="sm",
                key="ask.result.actions",
            )
        )
        if self.export_message:
            nodes.append(
                ui.text(
                    [ui.span(self.export_message, "muted")],
                    tone="error" if self.export_error else "success",
                    key="ask.export.message",
                )
            )
        return nodes

    def _answer_card(self, result: dict[str, Any]) -> Any:
        state = result_state(result)
        copy = RESULT_STATE_COPY[state]
        badge = ui.badge(copy["badge"], tone=copy["tone"])
        head, icon = copy["head"], copy["icon"]
        meta_parts: list[str] = []
        if result.get("model"):
            meta_parts.append(str(result["model"]).split("/")[-1])
        if isinstance(result.get("latency_ms"), (int, float)):
            meta_parts.append(f"{result['latency_ms']:.0f} ms")
        prompt_tokens = result.get("prompt_tokens")
        completion_tokens = result.get("completion_tokens")
        if isinstance(prompt_tokens, int) and isinstance(completion_tokens, int):
            meta_parts.append(f"{prompt_tokens + completion_tokens} tok")
        cost = result.get("cost_usd")
        if isinstance(cost, (int, float)) and cost > 0:
            meta_parts.append(f"${cost:.5f}")
        if result.get("_from_history"):
            meta_parts.append("本地记录")
        body: list[Any] = [ui.md(display_answer(result), role="answer-body", key="ask.answer.body")]
        missing = result.get("missing") or []
        if missing and result_state(result) != "no_hits":
            body.append(
                ui.row(
                    ui.icon("info", tone="warning"),
                    ui.text(
                        [
                            ui.span("缺少证据：", "muted"),
                            ui.span(", ".join(str(m) for m in missing)),
                        ]
                    ),
                    gap="xs",
                    align="start",
                    key="ask.missing",
                )
            )
        citations = result.get("citations") or []
        rejected = result.get("rejected_citations") or []
        if citations or rejected:
            body.append(
                ui.row(
                    ui.badge(
                        f"{len(citations)} 通过 / {len(rejected)} 被拒",
                        tone="warning" if rejected else "success",
                        key="ask.citation.summary.badge",
                    ),
                    ui.text(
                        [ui.span("引用校验（原文子串匹配）", "muted")],
                        key="ask.citation.summary",
                    ),
                    gap="sm",
                    align="center",
                    key="ask.citation.summary.row",
                )
            )
            body.append(
                ui.text(
                    [ui.span(VALIDATION_SCOPE_NOTE, "muted")],
                    role="validation-note",
                    key="ask.validation.note",
                )
            )
        return ui.card(
            *body,
            head=head,
            icon=icon,
            meta=" · ".join(meta_parts) or None,
            end=badge,
            tone=None if state == "answered" else copy["tone"],
            key="ask.answer",
        )

    def _citations_table(self, citations: list[dict[str, Any]]) -> Any:
        rows: list[Any] = []
        for i, cit in enumerate(citations):
            quote = str(cit.get("quote") or "")
            sid = str(cit.get("source_id") or f"S{i + 1}")
            doc = str(cit.get("doc") or "")
            page = cit.get("page")
            source = f"{doc} · p.{page}" if doc and page is not None else doc
            entry_id = f"cite-{i}"
            active = self.citation_cursor == entry_id
            rows.append(
                ui.row(
                    ui.col(
                        ui.row(
                            ui.badge(sid, tone="accent" if active else "neutral", key="ask.citation.sid"),
                            ui.text([ui.span(source, "muted")], key="ask.citation.source"),
                            gap="sm",
                            align="center",
                            key="ask.citation.meta",
                        ),
                        ui.text(flow_text(quote), role="citation-quote-text", key="ask.citation.quote"),
                        gap="xs",
                        grow=1,
                        key="ask.citation.body",
                    ),
                    ui.icon("chev-r", tone="accent" if active else "muted", key="ask.citation.open"),
                    gap="sm",
                    align="center",
                    justify="between",
                    role="citation-row-active" if active else "citation-row",
                    key=f"ask.citation.{i}",
                    on_click=lambda _ev, cid=entry_id: self.open_citation(cid),
                )
            )
        return ui.col(*rows, gap="sm", key="ask.citations")

    def _rejected_table(self, rejected: list[dict[str, Any]]) -> Any:
        cols = [
            {"id": "sid", "head": "编号", "mono": True, "priority": 5},
            {"id": "reason", "head": "原因", "priority": 8},
            {"id": "quote", "head": "模型给出的引用", "grow": 1, "priority": 9},
        ]
        rows = []
        for i, rej in enumerate(rejected):
            quote = str(rej.get("quote") or "")
            rows.append(
                {
                    "id": f"reject-{i}",
                    "cells": {
                        "sid": str(rej.get("source_id") or "—"),
                        "reason": str(rej.get("reason") or ""),
                        "quote": {"text": short_text(quote, 120), "title": quote} if quote else "—",
                    },
                }
            )
        selected = self.citation_cursor if str(self.citation_cursor or "").startswith("reject-") else None
        return ui.table(
            cols,
            rows,
            selectable=True,
            selected=selected,
            key="ask.rejected",
            on_select=lambda ev: self.open_citation(getattr(ev, "item", None)),
        )

    def _citation_context_text(self, doc: str, page: Any, quote: str) -> str:
        text = ""
        if self.page_lookup is not None and doc and page is not None:
            try:
                text = self.page_lookup(doc, int(page)) or ""
            except (TypeError, ValueError):
                text = ""
        if not text and self.result is not None:
            for hit in self.result.get("hits") or []:
                if str(hit.get("doc") or "") == doc and hit.get("page") == page:
                    text = self.snippets.get(str(hit.get("chunk_id") or ""), "")
                    if text:
                        break
        return text

    @staticmethod
    def _highlight_spans(text: str, quote: str) -> list[Any]:
        """Spans for a page context, with the quoted text marked when found."""
        if not text:
            return []
        matched = locate_quote(text, quote) if quote else None
        if not matched:
            collapsed = " ".join(text.split())
            if len(collapsed) > 2400:
                collapsed = collapsed[:2399].rstrip() + "…"
            return [ui.span(collapsed)]
        start = text.find(matched)
        if start < 0:
            return [ui.span(" ".join(text.split()))]
        left = max(0, start - 900)
        right = min(len(text), start + len(matched) + 900)
        before = " ".join(text[left:start].split())
        middle = " ".join(matched.split())
        after = " ".join(text[start + len(matched) : right].split())
        spans: list[Any] = []
        if left > 0:
            spans.append(ui.span("… "))
        if before:
            spans.append(ui.span(before + " "))
        spans.append(ui.span(middle, "mark"))
        if after:
            spans.append(ui.span(" " + after))
        if right < len(text):
            spans.append(ui.span(" …"))
        return spans

    def _citation_overlay(self, entry: dict[str, Any]) -> Any:
        citation = entry.get("citation") or {}
        valid = entry.get("status") == "valid"
        sid = str(citation.get("source_id") or "—")
        doc = str(citation.get("doc") or "")
        page = citation.get("page")
        source = f"{doc} · p.{page}" if doc and page is not None else (doc or "—")
        quote = str(citation.get("quote") or "")
        body: list[Any] = []
        if valid:
            body.append(
                ui.row(
                    ui.badge("通过原文校验", tone="success", key="ask.citation.status"),
                    ui.text(
                        [ui.span("引文为所引页原文连续子串（忽略空白与排版差异）", "muted")],
                        key="ask.citation.status.note",
                    ),
                    gap="sm",
                    align="center",
                    key="ask.citation.status.row",
                )
            )
        else:
            reason = str(citation.get("reason") or "")
            body.append(
                ui.row(
                    ui.badge("未通过校验", tone="warning", key="ask.citation.status"),
                    ui.text([ui.span("本次回答未采信该引用", "muted")], key="ask.citation.status.note"),
                    gap="sm",
                    align="center",
                    key="ask.citation.status.row",
                )
            )
            body.append(
                ui.text(
                    [ui.span("被拒原因：", "muted"), ui.span(reason or "—", "code")],
                    key="ask.citation.reason",
                )
            )
            body.append(
                ui.text([ui.span(rejection_explanation(reason), "muted")], key="ask.citation.reason.hint")
            )
        body.append(ui.text([ui.span("引文", "muted")], key="ask.citation.quote.caption"))
        body.append(
            ui.col(
                ui.text([ui.span(flow_text(quote), "code")], role="citation-quote-text", key="ask.citation.quote"),
                role="quote-block",
                key="ask.citation.quote.block",
            )
        )
        context = self._citation_context_text(doc, page, quote)
        if context:
            body.append(ui.text([ui.span("页面上下文", "muted")], key="ask.citation.context.caption"))
            if not valid and locate_quote(context, quote) is None:
                body.append(
                    ui.text(
                        [ui.span("引文未在所引页原文中逐字定位；下方为所引页原文，供对照。", "muted")],
                        key="ask.citation.context.miss",
                    )
                )
            body.append(
                ui.text(
                    self._highlight_spans(context, quote),
                    role="citation-context",
                    key="ask.citation.context",
                )
            )
        else:
            body.append(
                ui.text(
                    [ui.span("本地索引没有该页上下文，仅显示模型给出的引文。", "muted")],
                    key="ask.citation.context.empty",
                )
            )
        entries = self._visible_citation_entries()
        ids = [str(entry["id"]) for entry in entries]
        pos = ids.index(self.citation_open) if self.citation_open in ids else 0
        alone = len(ids) <= 1
        foot = ui.row(
            ui.button(
                "上一条",
                icon="arrow-up",
                size="sm",
                variant="quiet",
                disabled="只有一条引用" if alone else (pos == 0),
                key="ask.citation.prev",
                on_click=lambda _: self.move_citation(-1),
            ),
            ui.button(
                "下一条",
                icon="arrow-down",
                size="sm",
                variant="quiet",
                disabled="只有一条引用" if alone else (pos >= len(ids) - 1),
                key="ask.citation.next",
                on_click=lambda _: self.move_citation(1),
            ),
            ui.text([ui.span(f"{pos + 1} / {len(ids)}", "muted")], key="ask.citation.foot"),
            gap="sm",
            align="center",
            key="ask.citation.nav",
        )
        return ui.overlay(
            *body,
            head=f"引用原文 · {sid}",
            icon="doc",
            meta=source,
            end=ui.button(
                "关闭",
                size="sm",
                variant="quiet",
                keys=["esc"],
                key="ask.citation.close",
                on_click=lambda _: self.close_citation(),
            ),
            foot=foot,
            side="right",
            variant="edge",
            size=0.44,
            key="ask.citation.overlay",
            actions={"outside": "close"},
            on_action={"close": lambda _ev: self.close_citation()},
        )

    def _history_overlay(self) -> Any:
        body: list[Any] = []
        if not self.history:
            body.append(
                ui.empty(
                    icon="info",
                    title="还没有最近问答",
                    text="完成一次提问后会自动保存在本机（不保存 PDF、密钥或本机路径）。",
                    key="history.empty",
                )
            )
        else:
            rows: list[Any] = []
            for entry in self.history:
                eid = str(entry.get("id"))
                question = str(entry.get("question") or "")
                res = entry.get("result") or {}
                state = result_state(res)
                saved = format_saved_at(str(entry.get("saved_at") or ""))
                active = self.history_cursor == eid
                rows.append(
                    ui.row(
                        ui.col(
                            ui.text(question, role="history-question", key=f"history.q.{eid}"),
                            ui.text(
                                [
                                    ui.span(RESULT_STATE_COPY[state]["label"], RESULT_STATE_COPY[state]["tone"]),
                                    ui.span(f" · {saved}" if saved else "", "muted"),
                                ],
                                key=f"history.meta.{eid}",
                            ),
                            gap="xs",
                            grow=1,
                            key=f"history.body.{eid}",
                        ),
                        ui.icon("chev-r", tone="accent" if active else "muted", key=f"history.open.{eid}"),
                        gap="sm",
                        align="center",
                        justify="between",
                        role="history-row-active" if active else "history-row",
                        key=f"history.row.{eid}",
                        on_click=lambda _ev, target=eid: self.load_history_entry(target),
                    )
                )
            body.append(ui.col(*rows, gap="sm", key="history.rows"))
        foot = ui.row(
            ui.button(
                "确认清空？" if self.history_clear_confirm else "清空全部",
                icon="trash",
                size="sm",
                variant="danger" if self.history_clear_confirm else "quiet",
                disabled=not self.history,
                key="history.clear",
                on_click=lambda _: self.confirm_clear_history(),
            ),
            ui.button(
                "关闭",
                size="sm",
                variant="quiet",
                keys=["esc"],
                key="history.close",
                on_click=lambda _: self.close_history(),
            ),
            justify="between",
            key="history.foot",
        )
        return ui.overlay(
            *body,
            head="最近问答",
            icon="history",
            meta=f"{len(self.history)} 条 · 仅本机",
            foot=foot,
            side="right",
            variant="edge",
            size=0.44,
            key="ask.history.overlay",
            actions={"outside": "close"},
            on_action={"close": lambda _ev: self.close_history()},
        )

    def _hits_table(self, hits: list[dict[str, Any]]) -> Any:
        cols = [
            {"id": "rank", "head": "#", "mono": True, "priority": 4},
            {"id": "doc", "head": "文档", "mono": True, "priority": 8},
            {"id": "page", "head": "页", "mono": True, "align": "end", "priority": 7},
            {"id": "score", "head": "BM25", "mono": True, "align": "end", "priority": 6},
            {"id": "snippet", "head": "片段预览", "grow": 1, "priority": 9},
        ]
        rows = []
        for i, hit in enumerate(hits):
            chunk_id = str(hit.get("chunk_id") or "")
            snippet = " ".join(str(self.snippets.get(chunk_id, "")).split())
            score = hit.get("score")
            rows.append(
                {
                    "id": f"hit{i}",
                    "cells": {
                        "rank": str(i + 1),
                        "doc": str(hit.get("doc") or ""),
                        "page": str(hit.get("page") if hit.get("page") is not None else ""),
                        "score": f"{float(score):.2f}" if isinstance(score, (int, float)) else "—",
                        "snippet": {"text": short_text(snippet, 80), "title": snippet} if snippet else "—",
                    },
                }
            )
        return ui.table(cols, rows, key="ask.hits")

    def _trace(self, result: dict[str, Any]) -> Any:
        hits = result.get("hits") or []
        citations = result.get("citations") or []
        rejected = result.get("rejected_citations") or []
        state = result_state(result)
        retrieval_ms = result.get("retrieval_ms")
        llm_ms = result.get("llm_ms")
        prompt_tokens = result.get("prompt_tokens")
        completion_tokens = result.get("completion_tokens")
        cost = result.get("cost_usd")
        gen_parts = []
        if isinstance(llm_ms, (int, float)):
            gen_parts.append(f"{llm_ms} ms")
        if isinstance(prompt_tokens, int) and isinstance(completion_tokens, int):
            gen_parts.append(f"{prompt_tokens + completion_tokens} tokens")
        if isinstance(cost, (int, float)) and cost > 0:
            gen_parts.append(f"${cost:.5f}")
        lines = [
            {
                "id": "retrieve",
                "icon": "search",
                "title": "检索",
                "target": f"BM25 top-{self.k}",
                "detail": f"{len(hits)} 个片段"
                + (f" · {retrieval_ms} ms" if isinstance(retrieval_ms, (int, float)) else ""),
                "status": "done",
            },
            {
                "id": "generate",
                "icon": "sparkle",
                "title": "生成回答",
                "target": str(result.get("model") or "").split("/")[-1],
                "detail": " · ".join(gen_parts),
                "status": "done",
            },
            {
                "id": "verify",
                "icon": "shield",
                "title": "引用校验",
                "detail": f"{len(citations)} 通过 / {len(rejected)} 被拒",
                "status": "error" if rejected else "done",
            },
            {
                "id": "verdict",
                "icon": "info",
                "title": "判定",
                "detail": RESULT_STATE_COPY[state]["label"],
                "status": "error" if state == "parse_error" else "done",
            },
        ]
        return ui.trace(lines, key="ask.trace")

    @property
    def eval_previous(self) -> Summary | None:
        """The summary right before ``current`` in experiment order, if any."""
        history = self.overview.history
        return history[-2] if len(history) >= 2 else None

    def _eval_segmented(self, previous: Summary, current: Summary) -> Any:
        prev_short = short_label(previous.label)
        cur_short = short_label(current.label)
        items = [
            {"id": "types", "label": f"{cur_short} 分题型"},
            {"id": "compare", "label": f"对照 {prev_short} → {cur_short}"},
        ]
        return ui.tabs(
            items,
            active=self.eval_mode,
            variant="segmented",
            key="eval.seg",
            on_select=lambda ev: self.switch_eval_mode(getattr(ev, "item", None)),
        )

    @staticmethod
    def _delta_cell(metric: str, before: Any, after: Any) -> Any:
        """Delta text tinted by whether the change is an improvement."""
        text = delta_pp(before, after)
        try:
            value = float(text)
        except (TypeError, ValueError):
            return [ui.span(text, "muted")]
        if abs(value) < 0.05:
            return [ui.span(text, "muted")]
        lower_is_better = metric == "过度拒答率"
        improved = (value < 0) if lower_is_better else (value > 0)
        return [ui.span(text, "success" if improved else "error")]

    def _compare_table(self, previous: Summary, current: Summary) -> Any:
        cols = [
            {"id": "type", "head": "题型", "priority": 9},
            {"id": "metric", "head": "指标", "priority": 8},
            {"id": "prev", "head": previous.label, "priority": 7},
            {"id": "cur", "head": current.label, "priority": 7},
            {"id": "delta", "head": "变化（pp）", "mono": True, "align": "end", "priority": 6},
        ]
        rows: list[dict[str, Any]] = []
        for qtype, label in TYPE_ORDER:
            before = previous.by_type.get(qtype)
            after = current.by_type.get(qtype)
            if not before or not after:
                continue
            if qtype == "unanswerable":
                specs = (
                    ("refusal", "不可答拒答率", "refusal_accuracy", "refusal_correct", "n_unanswerable"),
                )
            else:
                specs = (
                    ("answer", "可答准确率", "answer_accuracy", "answer_correct", "n_answerable"),
                    ("over", "过度拒答率", "over_refusal_rate", "over_refusal_count", "n_answerable"),
                    (
                        "cite",
                        "引用有效率",
                        "citation_valid_rate",
                        "citation_valid_citations",
                        "citation_proposed",
                    ),
                )
            for mid, metric, rate_key, num_key, den_key in specs:
                before_rate = before.get(rate_key)
                after_rate = after.get(rate_key)
                rows.append(
                    {
                        "id": f"{qtype}-{mid}",
                        "cells": {
                            "type": label,
                            "metric": metric,
                            "prev": f"{pct(before_rate)}（{ratio(before.get(num_key), before.get(den_key))}）",
                            "cur": f"{pct(after_rate)}（{ratio(after.get(num_key), after.get(den_key))}）",
                            "delta": self._delta_cell(metric, before_rate, after_rate),
                        },
                    }
                )
        return ui.table(cols, rows, empty="没有可对照的分题型数据", key="eval.compare")

    def _eval_nodes(self) -> list[Any]:
        current = self.overview.current
        if current is None:
            return [
                ui.empty(
                    icon="warn",
                    title="没有评测摘要",
                    text="未找到 eval_summary.json。",
                    key="eval.empty",
                )
            ]
        previous = self.eval_previous
        nodes: list[Any] = []
        if previous is not None:
            nodes.append(self._eval_segmented(previous, current))
        if self.eval_mode == "compare" and previous is not None:
            nodes.extend(
                [
                    self._section_head(
                        f"分题型对照（{previous.label} → {current.label}）",
                        "eval.compare.head",
                        icon="swap",
                    ),
                    self._compare_table(previous, current),
                    ui.text(
                        [
                            ui.span(
                                f"数值读取自已提交的评测摘要；变化单位为百分点（pp），"
                                f"按 {short_label(previous.label)} → {short_label(current.label)} 计算。",
                                "muted",
                            )
                        ],
                        key="eval.compare.note",
                    ),
                ]
            )
        else:
            nodes.extend(
                [
                    self._section_head(
                        f"当前默认分题型（{current.label}）", "eval.types.head", icon="grid"
                    ),
                    self._type_table(current),
                ]
            )
        nodes.extend(
            [
                self._section_head(
                    "实验历程（同一 120 题，探索性；按预注册判定）",
                    "eval.history.head",
                    icon="history",
                ),
                self._history_table(),
            ]
        )
        meta_bits = []
        if current.model:
            meta_bits.append(f"模型 {current.model.split('/')[-1]}")
        if current.started_at:
            meta_bits.append(f"评测时间 {current.started_at[:10]}")
        cost = current.all.get("cost_usd_total")
        if isinstance(cost, (int, float)):
            meta_bits.append(f"成本 ${cost:.4f}")
        if meta_bits:
            nodes.append(ui.text([ui.span(" · ".join(meta_bits), "muted")], key="eval.meta"))
        nodes.append(
            ui.text(
                [
                    ui.span(
                        "说明：H1/H4 门禁未过；H2 通过；H3/H5/H6 部分达成但经用户决定保留。"
                        "同一 120 题多次尝试，结果为探索性。",
                        "muted",
                    )
                ],
                key="eval.note",
            )
        )
        return nodes

    def _type_table(self, current: Summary) -> Any:
        cols = [
            {"id": "type", "head": "题型", "priority": 9},
            {"id": "n", "head": "题数", "mono": True, "align": "end", "priority": 6},
            {"id": "acc", "head": "准确率 / 拒答率", "priority": 8},
            {"id": "over", "head": "过度拒答", "priority": 7},
            {"id": "cit", "head": "引用有效率", "priority": 7},
        ]
        rows = []
        for qtype, label in TYPE_ORDER:
            stats = current.by_type.get(qtype)
            if not stats:
                continue
            if qtype == "unanswerable":
                acc = (
                    f"{pct(stats.get('refusal_accuracy'))}"
                    f"（{ratio(stats.get('refusal_correct'), stats.get('n_unanswerable'))}）"
                )
                over = "—"
                cit = "—"
            else:
                acc = (
                    f"{pct(stats.get('answer_accuracy'))}"
                    f"（{ratio(stats.get('answer_correct'), stats.get('n_answerable'))}）"
                )
                over = (
                    f"{pct(stats.get('over_refusal_rate'))}"
                    f"（{ratio(stats.get('over_refusal_count'), stats.get('n_answerable'))}）"
                )
                cit = (
                    f"{pct(stats.get('citation_valid_rate'))}"
                    f"（{ratio(stats.get('citation_valid_citations'), stats.get('citation_proposed'))}）"
                )
            rows.append(
                {
                    "id": qtype,
                    "cells": {
                        "type": label,
                        "n": str(stats.get("n", "—")),
                        "acc": acc,
                        "over": over,
                        "cit": cit,
                    },
                }
            )
        return ui.table(cols, rows, empty="没有分题型摘要", key="eval.types")

    def _history_table(self) -> Any:
        cols = [
            {"id": "stage", "head": "阶段", "priority": 9},
            {"id": "acc", "head": "准确率", "priority": 8},
            {"id": "correct", "head": "正确/可答", "mono": True, "priority": 6},
            {"id": "over", "head": "过度拒答", "priority": 7},
            {"id": "cit", "head": "引用有效率", "priority": 7},
            {"id": "err", "head": "错误", "priority": 5},
        ]
        rows = []
        for i, summary in enumerate(self.overview.history):
            a = summary.all
            n = a.get("n")
            parse_rate = a.get("parse_error_rate")
            model_rate = a.get("model_error_rate")
            parse_val = parse_rate if isinstance(parse_rate, (int, float)) else 0.0
            model_val = model_rate if isinstance(model_rate, (int, float)) else 0.0
            errors = round((parse_val + model_val) * n) if isinstance(n, int) else None
            rows.append(
                {
                    "id": f"hist{i}",
                    "cells": {
                        "stage": summary.label,
                        "acc": pct(a.get("answer_accuracy")),
                        "correct": ratio(a.get("answer_correct"), a.get("n_answerable")),
                        "over": (
                            f"{pct(a.get('over_refusal_rate'))}"
                            f"（{ratio(a.get('over_refusal_count'), a.get('n_answerable'))}）"
                        ),
                        "cit": (
                            f"{pct(a.get('citation_valid_rate'), 2)}"
                            f"（{ratio(a.get('citation_valid_citations'), a.get('citation_proposed'))}）"
                        ),
                        "err": ratio(errors, n) if errors is not None else "—",
                    },
                }
            )
        selected = f"hist{len(rows) - 1}" if rows else None
        return ui.table(
            cols,
            rows,
            selected=selected,
            empty="没有历史摘要",
            key="eval.history",
        )

    def _settings_field(self, name: str) -> Any:
        _env, label, hint = SETTINGS_FIELD_META[name]
        fid = SETTINGS_FIELD_IDS[name]
        value = self.form.values[name]
        cursor = utf16_len(value[: self.form.cursors[name]])
        error = self.form_errors.get(name)
        if name == "api_key":
            control = ui.input(
                value,
                cursor=cursor,
                placeholder="sk-…",
                variant="field",
                icon="key",
                secret=True,
                reveal=self.key_revealed,
                key=fid,
                actions={"outside": "blur"},
                on_action={"blur": lambda _ev, n=name: self.blur_field(n)},
            )
        else:
            icon = "link" if name == "base_url" else ("search" if name == "model" else None)
            placeholder = {
                "base_url": "http://127.0.0.1:3424/v1",
                "model": "group/claude-chain",
            }.get(name, hint)
            control = ui.input(
                value,
                cursor=cursor,
                placeholder=placeholder,
                variant="field",
                icon=icon,
                key=fid,
                actions={"outside": "blur"},
                on_action={"blur": lambda _ev, n=name: self.blur_field(n)},
            )
        return ui.field(
            control,
            label=label,
            hint=hint,
            error=error,
            variant="row",
            key=f"settings.field.{name}",
        )

    def _settings_nodes(self) -> list[Any]:
        nodes: list[Any] = []
        head_children: list[Any] = [
            ui.text(
                [ui.span("保存后写入仓库根目录 .env，下一次提问立即生效", "muted")],
                key="settings.head",
            )
        ]
        if self.settings_dirty:
            head_children.append(ui.badge("未保存的更改", tone="warning", key="settings.dirty"))
        nodes.append(
            ui.row(*head_children, justify="between", align="center", gap="sm", key="settings.headline")
        )
        if self.settings_leave_confirm and self.settings_dirty:
            nodes.append(
                ui.card(
                    ui.text(
                        [
                            ui.span(
                                "再按一次 Esc 返回问答；未保存的修改会保留在表单中，但保存前不会生效。",
                                "muted",
                            )
                        ],
                        key="settings.leave.text",
                    ),
                    ui.row(
                        ui.button(
                            "继续编辑",
                            size="sm",
                            key="settings.leave.stay",
                            on_click=lambda _: self.dismiss_leave(),
                        ),
                        ui.button(
                            "返回问答",
                            size="sm",
                            variant="quiet",
                            key="settings.leave.go",
                            on_click=lambda _: self.leave_settings(),
                        ),
                        gap="sm",
                        align="center",
                        key="settings.leave.actions",
                    ),
                    head="确认离开？",
                    icon="warn",
                    tone="warning",
                    key="settings.leave.confirm",
                )
            )
        for title, icon, names in SETTINGS_GROUPS:
            fields = [self._settings_field(name) for name in names]
            nodes.append(
                ui.card(
                    ui.col(*fields, gap="none", key=f"settings.group.{names[0]}"),
                    head=title,
                    icon=icon,
                    key=f"settings.card.{names[0]}",
                )
            )
        nodes.append(
            ui.row(
                ui.button(
                    "保存并应用",
                    icon="check",
                    variant="primary" if self.settings_dirty else "default",
                    keys=["enter"],
                    key="settings.save",
                    on_click=lambda _: self.save_form(),
                ),
                ui.button(
                    "测试连接",
                    icon="plug",
                    keys=["ctrl+t"],
                    key="settings.test",
                    busy=self.testing,
                    on_click=lambda _: self.test_form(),
                ),
                gap="sm",
                align="center",
                key="settings.actions",
            )
        )
        if self.save_message:
            nodes.append(
                ui.row(
                    ui.icon(
                        "x-circle" if self.save_error else "check",
                        tone="error" if self.save_error else "success",
                    ),
                    ui.text(
                        [ui.span(self.save_message, "error" if self.save_error else "success")],
                        key="settings.save.message",
                    ),
                    gap="sm",
                    align="center",
                    role="status-row",
                    key="settings.save.row",
                )
            )
        if self.test_message:
            testing = self.testing and self.test_message == "正在测试连接…"
            nodes.append(
                ui.row(
                    ui.spinner() if testing else ui.icon(
                        "x-circle" if self.test_error else "check",
                        tone="error" if self.test_error else "success",
                    ),
                    ui.text(
                        [ui.span(
                            self.test_message,
                            "muted" if testing else ("error" if self.test_error else "success"),
                        )],
                        key="settings.test.message",
                    ),
                    gap="sm",
                    align="center",
                    role="status-row",
                    key="settings.test.row",
                )
            )
        nodes.append(
            ui.text(
                [
                    ui.span(
                        "「测试连接」只请求 GET /models，不保存配置，也不产生生成费用。",
                        "muted",
                    )
                ],
                key="settings.note",
            )
        )
        env_rows = [
            {"id": name, "cells": {"field": label, "env": env}}
            for name, env, label, _hint in SETTINGS_FIELDS
        ]
        nodes.append(
            ui.button(
                "环境变量对照",
                icon="chev" if self.show_env else "chev-r",
                size="sm",
                variant="quiet",
                key="settings.env.toggle",
                on_click=lambda _: self.toggle_env(),
            )
        )
        if self.show_env:
            nodes.append(
                ui.table(
                    [
                        {"id": "field", "head": "字段", "priority": 8},
                        {"id": "env", "head": "环境变量", "mono": True, "priority": 9},
                    ],
                    env_rows,
                    key="settings.env.table",
                )
            )
        return nodes

    def _legend(self) -> Any:
        if self.tab == "ask":
            if self.show_history:
                pairs = [
                    ("↑↓", "选择"),
                    ("enter", "打开最近问答"),
                    ("esc", "关闭"),
                ]
            elif self.citation_open is not None:
                pairs = [
                    ("↑↓", "切换引用"),
                    ("esc", "关闭原文"),
                    ("tab", "切换视图"),
                ]
            elif self.result is not None:
                pairs = [("enter", "提问")]
                if self._visible_citation_entries():
                    pairs.append(("↑↓", "选引用"))
                    pairs.append(("enter", "看原文"))
                pairs.extend(
                    [
                        ("d", "展开明细"),
                        ("tab", "切换视图"),
                        ("esc", "清空 / 取消"),
                    ]
                )
            else:
                pairs = [
                    ("enter", "提问"),
                    ("tab", "切换视图"),
                    ("esc", "清空 / 取消"),
                    ("ctrl+c", "退出"),
                ]
        elif self.tab == "settings":
            pairs = [
                ("tab", "切换字段"),
                ("enter", "保存并应用"),
                ("ctrl+t", "测试连接"),
                ("esc", "返回问答"),
            ]
        else:
            pairs = [("tab", "切换视图"), ("esc", "返回问答")]
            if self.eval_previous is not None:
                pairs.insert(1, ("c", "对照 / 分题型"))
        spans: list[Any] = []
        for i, (key, what) in enumerate(pairs):
            suffix = "   " if i < len(pairs) - 1 else ""
            spans.extend([ui.span(key, "key"), ui.span(f" {what}{suffix}", "muted")])
        return ui.text(spans, key="legend")


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------


def enable_utf8_console() -> Callable[[], None]:
    """On Windows make the console decode the UTF-8 TSP frames.

    The SDK writes UTF-8 bytes to stdout, while ConPTY decodes them with the
    console output code page (cp936 on a Chinese Windows), which corrupts
    non-ASCII JSON unless that page is UTF-8. Returns a restore callback (a
    no-op off Windows).
    """
    if sys.platform != "win32":
        return lambda: None
    try:
        import ctypes

        kernel = ctypes.windll.kernel32
        old_out = int(kernel.GetConsoleOutputCP())
        old_in = int(kernel.GetConsoleCP())
        kernel.SetConsoleOutputCP(65001)
        kernel.SetConsoleCP(65001)
    except Exception:  # noqa: BLE001 - no console API means nothing to change
        return lambda: None

    def restore() -> None:
        with contextlib.suppress(Exception):
            kernel.SetConsoleOutputCP(old_out)
            kernel.SetConsoleCP(old_in)

    return restore


def probe_gateway(
    updates: Mapping[str, str],
    *,
    timeout: float = 5.0,
    transport: Any = None,
) -> str:
    """Check an OpenAI-compatible gateway with GET /models; never returns the key."""
    import httpx

    base = str(updates.get("LLM_BASE_URL", "")).strip().rstrip("/")
    key = str(updates.get("LLM_API_KEY", "")).strip()
    model = str(updates.get("LLM_MODEL", "")).strip()
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        with httpx.Client(
            timeout=timeout, transport=transport, trust_env=not is_loopback_url(base)
        ) as client:
            response = client.get(f"{base}/models", headers=headers)
    except httpx.TimeoutException:
        return "连接失败：请求超时"
    except httpx.HTTPError as exc:
        return f"连接失败：{exc.__class__.__name__}: {str(exc)[:160]}"
    if response.status_code != 200:
        return f"连接失败：HTTP {response.status_code}"
    try:
        payload = response.json()
    except ValueError:
        return "连接失败：HTTP 200 但响应不是 JSON"
    models = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return "连接失败：HTTP 200 但响应不是 OpenAI /models 格式"
    ids = [item.get("id") for item in models if isinstance(item, dict) and isinstance(item.get("id"), str)]
    if model in ids:
        return f"连接成功：HTTP 200，{len(ids)} 个模型，已包含 {model}"
    return f"连接成功：HTTP 200，{len(ids)} 个模型；未找到 {model}，请核对模型/路由组"


def build_console(args: argparse.Namespace, *, runner: Runner | None = None) -> Console:
    """Build the console with the real retriever/client (or an injected runner)."""
    overview = load_overview()
    examples = load_examples()
    retriever: DatasheetRetriever | None = None
    snippets: dict[str, str] = {}
    page_lookup: Callable[[str, int], str] | None = None
    settings_values: dict[str, str] | None = None
    save_settings: Callable[[dict[str, str]], str | None] | None = None
    test_connection: Callable[[dict[str, str]], str] | None = None
    if runner is None:
        index_error: str | None = None
        config_error: str | None = None
        try:
            retriever = DatasheetRetriever(args.index)
            snippets = {
                str(chunk.get("chunk_id")): str(chunk.get("text") or "")
                for chunk in retriever.chunks
            }
            page_lookup = retriever.page_text
        except Exception as exc:  # noqa: BLE001 - surfaced in the error card
            index_error = f"索引不可用：{exc}"
        settings = None
        try:
            settings = load_settings()
            retries = getattr(args, "max_retries", 2)
            if retries is not None and max(0, int(retries)) != settings.max_retries:
                settings = replace(settings, max_retries=max(0, int(retries)))
            settings_values = SettingsForm.from_settings(settings).values
        except Exception as exc:  # noqa: BLE001 - surfaced in the error card / settings tab
            config_error = f"模型配置不可用：{exc}"
        holder: dict[str, Any] = {
            "client": LLMClient(settings) if settings is not None else None,
        }

        def real_runner(question: str, on_phase: Any = None) -> dict[str, Any]:
            if retriever is None:
                raise RuntimeError(index_error or "索引不可用")
            if holder["client"] is None:
                raise RuntimeError(config_error or "模型配置不可用")
            return answer_question(
                question,
                retriever,
                holder["client"],
                k=args.k,
                model=args.model,
                max_tokens=args.max_tokens,
                on_phase=on_phase,
            )

        def save_settings(updates: dict[str, str]) -> str | None:
            try:
                update_env_file(updates)
                reloaded = load_settings(override=True)
                retries = getattr(args, "max_retries", 2)
                if retries is not None and max(0, int(retries)) != reloaded.max_retries:
                    reloaded = replace(reloaded, max_retries=max(0, int(retries)))
                holder["client"] = LLMClient(reloaded)
                return None
            except Exception as exc:  # noqa: BLE001 - shown on the settings tab
                return str(exc) or exc.__class__.__name__

        def test_connection(updates: dict[str, str]) -> str:
            return probe_gateway(updates)

        runner = real_runner
    history_dir = getattr(args, "history_dir", str(DEFAULT_HISTORY_DIR))
    return Console(
        overview,
        examples,
        runner=runner,
        snippets=snippets,
        page_lookup=page_lookup,
        history_dir=history_dir or None,
        k=args.k,
        settings=settings_values,
        save_settings=save_settings,
        test_connection=test_connection,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Tern interactive console for N1 datasheet QA.")
    parser.add_argument("--question", "-q", help="answer one question and print plain text (no Tern UI)")
    parser.add_argument("--eval", action="store_true", help="print the evaluation overview as plain text")
    parser.add_argument("--index", default=str(DEFAULT_INDEX_DIR), help="BM25 index directory")
    parser.add_argument(
        "--history-dir",
        default=str(DEFAULT_HISTORY_DIR),
        help="local recent-QA storage (default: index/recent_qa; pass '' to disable)",
    )
    parser.add_argument("--model", default=None, help="override LLM model id")
    parser.add_argument("-k", type=int, default=DEFAULT_K, help="retrieval top-k")
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS, help="completion token budget")
    parser.add_argument(
        "--max-retries",
        type=int,
        default=2,
        help="LLM retries on 429/5xx/timeout (interactive default 2; 0 disables)",
    )
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    if not HAS_TERN_SDK:
        print("tern_app.py 需要 tern-sdk：pip install -r requirements-ui.txt", file=sys.stderr)
        return 2
    overview = load_overview()
    examples = load_examples()
    if args.eval:
        print(tern_sdk.plain(Console(overview, examples).overview_plain_nodes()))
        return 0
    if args.question:
        console = build_console(args)
        console.ask_sync(args.question)
        print(tern_sdk.plain(console.result_plain_nodes()))
        return 0 if console.error is None else 1

    session = tern_sdk.connect(app="datasheet-qa")
    if session is None:
        print(tern_sdk.plain(Console(overview, examples).overview_plain_nodes()))
        print(
            "\n在 Tern 终端中运行本命令可打开交互界面；"
            '单问用 --question "..."；命令行问答见 real_datasheet_qa/ask.py。'
        )
        return 0

    console = build_console(args)
    restore_console = enable_utf8_console()
    try:
        with session, session.open(mode="screen", title="Datasheet QA", font="sans") as surface:
            surface.stylesheet("desk", DESK_CSS)
            surface.render(console.view())
            surface.focus(console.focus_node_id())
            dirty = False
            next_tick = 0.0
            while True:
                item = session.poll(0.1)
                if item is not None:
                    if isinstance(item, Key):
                        if console.handle_key(item):
                            break
                        dirty = True
                    elif isinstance(item, FocusEvent):
                        console.handle_focus(getattr(item, "id", None))
                        surface.focus(console.focus_node_id())
                    elif (
                        ActionEvent is not None
                        and isinstance(item, ActionEvent)
                        and console.handle_action(item)
                    ):
                        dirty = True
                if console.poll_worker():
                    dirty = True
                if console.take_dirty():
                    dirty = True
                if console.loading and time.monotonic() >= next_tick:
                    dirty = True
                    next_tick = time.monotonic() + 0.5
                if surface.closed:
                    break
                if dirty:
                    surface.render(console.view())
                    surface.focus(console.focus_node_id())
                    dirty = False
    finally:
        restore_console()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
