"""Shared presentation helpers for the 芯典 reading desk.

Pure functions and constants reused by ``web_app.py``: five-state result
classification, export Markdown, evaluation summaries, example questions,
settings validation and gateway probing. No UI framework dependencies.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from real_datasheet_qa import common as _common
from real_datasheet_qa.common import is_safe_pdf_filename

PHASES = _common.PHASES
from shared.llm import is_loopback_url

BASE_DIR = Path(__file__).resolve().parent
QUESTIONS_PATH = BASE_DIR / "questions.jsonl"
DEFAULT_HISTORY_DIR = BASE_DIR.parent / "index" / "recent_qa"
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

# Honest loading phases (no fake percentages or progress bars).
# PHASES itself comes from common.py so ask.py and the UI share one phase list.
PHASE_BUSY_COPY = {
    "retrieve": "正在检索片段…",
    "generate": "正在生成回答…",
    "verify": "正在校验引用…",
    "done": "正在收尾…",
}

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
SETTINGS_ORDER: tuple[str, ...] = (
    "base_url",
    "model",
    "api_key",
    "input_price",
    "output_price",
    "timeout_s",
)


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


def error_hint(message: str) -> str:
    """A short next step for the error card (does not change retry policy)."""
    low = (message or "").lower()
    if any(tok in low for tok in ("busy", "已有问答", "并发")):
        return "当前已有问答在处理中：请等待完成或先停止，再重新提问。"
    if any(tok in low for tok in ("deadline", "总时限")):
        return "问答超过总时限：模型响应较慢，可重试或到设置页调大超时 / 总时限。"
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


def _safe_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_kb_snapshot(
    index_path: str | Path,
    manifest_path: str | Path | None = None,
    pdf_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only snapshot of the derived index; never raises on missing files.

    Only counts and build metadata leave this function: no local paths and no
    PDF contents. ``missing_pdfs`` stays ``None`` unless a PDF directory is
    configured, so the UI can show "未配置" instead of guessing.
    """
    index_dir = Path(index_path)
    snapshot: dict[str, Any] = {
        "available": False,
        "reason": "",
        "documents": None,
        "pages": None,
        "chunks": None,
        "built_at": None,
        "vocab_size": None,
        "chunk_chars_mean": None,
        "manifest_documents": None,
        "pdf_dir_configured": bool(pdf_dir),
        "missing_pdfs": None,
    }
    meta = _safe_json_dict(index_dir / "index_meta.json")
    if meta is None:
        snapshot["reason"] = "尚未构建索引：缺少或无法读取 index_meta.json"
        return snapshot
    if not (index_dir / "bm25.json").is_file():
        snapshot["reason"] = "索引不完整：缺少 bm25.json"
        return snapshot
    for key in ("documents", "pages", "chunks"):
        value = meta.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            snapshot[key] = value
    built = meta.get("built_at_utc")
    if isinstance(built, str):
        snapshot["built_at"] = built
    vocab = meta.get("vocab_size")
    if isinstance(vocab, int) and not isinstance(vocab, bool):
        snapshot["vocab_size"] = vocab
    mean = meta.get("chunk_chars_mean")
    if isinstance(mean, (int, float)) and not isinstance(mean, bool):
        snapshot["chunk_chars_mean"] = round(float(mean), 1)
    if any(snapshot[key] is None for key in ("documents", "pages", "chunks")):
        snapshot["reason"] = "索引元数据缺少 documents/pages/chunks 字段"
        return snapshot
    snapshot["available"] = True

    if manifest_path is not None:
        manifest = _safe_json_dict(Path(manifest_path))
        selected = manifest.get("selected") if manifest else None
        if isinstance(selected, list):
            snapshot["manifest_documents"] = len(selected)
            if pdf_dir:
                root = Path(pdf_dir)
                missing = 0
                for item in selected:
                    name = item.get("filename") if isinstance(item, dict) else None
                    if not isinstance(name, str) or not name:
                        continue
                    if not is_safe_pdf_filename(name):
                        continue
                    if not (root / name).is_file():
                        missing += 1
                snapshot["missing_pdfs"] = missing
    return snapshot


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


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


def validate_settings_fields(
    values: Mapping[str, str],
) -> tuple[dict[str, str] | None, dict[str, str]]:
    """Validate every settings field; return env updates and a field->message map."""
    clean = {name: str(values.get(name, "")).strip() for name in SETTINGS_ORDER}
    errors: dict[str, str] = {}
    base_url = clean["base_url"]
    if not base_url:
        errors["base_url"] = "本地路由地址不能为空"
    else:
        try:
            parsed = urlparse(base_url)
            parsed.port  # noqa: B018 - forces port validation (may raise ValueError)
            hostname = parsed.hostname
        except ValueError:
            errors["base_url"] = "本地路由地址格式无效"
        else:
            if (
                parsed.scheme not in ("http", "https")
                or not parsed.netloc
                or not hostname
                or any(ch.isspace() for ch in base_url)
            ):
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


def short_label(label: str) -> str:
    """Compact experiment tag, e.g. ``H6 max_tokens 4096`` -> ``H6``."""
    import re

    match = re.match(r"^(H\d+)\b", label)
    return match.group(1) if match else label


# ---------------------------------------------------------------------------
# Evaluation summaries and question examples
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
