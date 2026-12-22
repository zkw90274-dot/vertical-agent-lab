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
import json
import queue
import sys
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.ask import answer_question  # noqa: E402
from real_datasheet_qa.common import DEFAULT_INDEX_DIR  # noqa: E402
from real_datasheet_qa.retriever import DatasheetRetriever  # noqa: E402
from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient  # noqa: E402

try:  # optional UI extra (requirements-ui.txt)
    import tern_sdk
    from tern_sdk import FocusEvent, Key, ui
except ModuleNotFoundError:  # pragma: no cover - system-Python test run lacks the extra
    tern_sdk = None  # type: ignore[assignment]
    FocusEvent = Key = None  # type: ignore[assignment,misc]
    ui = None  # type: ignore[assignment]

HAS_TERN_SDK = tern_sdk is not None

BASE_DIR = Path(__file__).resolve().parent
QUESTIONS_PATH = BASE_DIR / "questions.jsonl"
DEFAULT_K = 5
DEFAULT_MAX_TOKENS = 4096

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


def short_text(text: str, limit: int = 44) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------------------
# Draft editing (the program owns the input's text and caret)
# ---------------------------------------------------------------------------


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

Runner = Callable[[str], dict[str, Any]]


class Console:
    """State and Tern views of the console; no I/O beyond the injected runner."""

    def __init__(
        self,
        overview: EvalOverview,
        examples: list[tuple[str, str, str]],
        *,
        runner: Runner | None = None,
        snippets: dict[str, str] | None = None,
        k: int = DEFAULT_K,
    ) -> None:
        self.overview = overview
        self.examples = examples
        self.example_map = {qid: question for qid, _qtype, question in examples}
        self.runner = runner
        self.snippets = snippets or {}
        self.k = k
        self.tab = "ask"
        self.draft = ""
        self.cursor = 0
        self.loading = False
        self.question: str | None = None
        self.result: dict[str, Any] | None = None
        self.error: str | None = None
        self.elapsed_ms: int | None = None
        self.quit_requested = False
        self._started = 0.0
        self._queue: queue.Queue[tuple[str, dict[str, Any] | None, str | None]] = queue.Queue()
        self._thread: threading.Thread | None = None

    # ----- actions -----

    def request_quit(self) -> None:
        self.quit_requested = True

    def switch_tab(self, tab: str) -> None:
        if tab in ("ask", "eval"):
            self.tab = tab

    def clear(self) -> None:
        self.draft, self.cursor = "", 0

    def submit(self, question: str) -> None:
        question = question.strip()
        if not question or self.loading:
            return
        self.tab = "ask"
        self.draft, self.cursor = "", 0
        self.loading = True
        self.question = question
        self.result = None
        self.error = None
        self.elapsed_ms = None
        self._started = time.perf_counter()
        self._thread = threading.Thread(target=self._work, args=(question,), daemon=True)
        self._thread.start()

    def retry(self) -> None:
        if self.question and not self.loading:
            self.submit(self.question)

    def _work(self, question: str) -> None:
        try:
            if self.runner is None:
                raise RuntimeError("未配置模型调用")
            result = self.runner(question)
            self._queue.put(("ok", result, None))
        except Exception as exc:  # noqa: BLE001 - LLMError and anything else become an error card
            self._queue.put(("error", None, str(exc) or exc.__class__.__name__))

    def poll_worker(self) -> bool:
        """Apply a finished worker result if one is waiting; True when state changed."""
        try:
            kind, result, error = self._queue.get_nowait()
        except queue.Empty:
            return False
        self.loading = False
        self.elapsed_ms = int((time.perf_counter() - self._started) * 1000)
        if kind == "ok":
            self.result = result
        else:
            self.error = error
        return True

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
        self.question = question
        started = time.perf_counter()
        try:
            if self.runner is None:
                raise RuntimeError("未配置模型调用")
            self.result = self.runner(question)
            self.error = None
        except Exception as exc:  # noqa: BLE001 - shown as the error card
            self.result = None
            self.error = str(exc) or exc.__class__.__name__
        self.elapsed_ms = int((time.perf_counter() - started) * 1000)

    def handle_key(self, key: Any) -> bool:
        """Handle one key press; returns True when the app should quit."""
        name = getattr(key, "name", "")
        ctrl = bool(getattr(key, "ctrl", False))
        if ctrl and name in ("c", "d"):
            return True
        if name in ("tab", "backtab"):
            self.switch_tab("eval" if self.tab == "ask" else "ask")
            return False
        if self.tab == "eval":
            if name in ("escape", "q", "1"):
                self.switch_tab("ask")
            elif name == "2":
                self.switch_tab("eval")
            return False
        if name == "enter":
            self.submit(self.draft)
            return False
        if name == "escape":
            if self.draft:
                self.clear()
                return False
            return True
        self.draft, self.cursor = apply_edit_key(self.draft, self.cursor, key)
        return False

    def _activate_suggestion(self, event: Any) -> None:
        item = getattr(event, "item", None)
        question = self.example_map.get(item or "")
        if question:
            self.submit(question)

    # ----- views -----

    def view(self) -> dict[str, list[Any]]:
        children = [self._head(), self._stats(), self._tabs()]
        if self.tab == "ask":
            children.extend(self._ask_nodes())
        else:
            children.extend(self._eval_nodes())
        return {
            "main": [ui.scroll(*children, gap="sm", key="main.scroll", grow=1, basis=0)],
            "dock": [self._legend()],
        }

    def overview_plain_nodes(self) -> list[Any]:
        return [self._stats(), *self._eval_nodes()]

    def result_plain_nodes(self) -> list[Any]:
        if self.error is not None:
            return [ui.text(f"调用失败：{self.error}")]
        if self.result is None:
            return [ui.text("没有结果")]
        return self._result_nodes(self.result)

    def _head(self) -> Any:
        current = self.overview.current
        model = current.model.split("/")[-1] if current and current.model else "—"
        meta = f"  N1 真实数据手册问答 · 默认流程 H2+H3+H5+H6 · 模型 {model}"
        return ui.row(
            ui.text([ui.span("Datasheet QA", "title"), ui.span(meta, "muted")], key="head.title"),
            ui.row(
                ui.badge("Tern 控制台", tone="accent"),
                ui.button(
                    "退出",
                    icon="power",
                    size="sm",
                    variant="quiet",
                    key="quit",
                    on_click=lambda _: self.request_quit(),
                ),
                gap="sm",
                align="center",
                key="head.end",
            ),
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
                "tone": "info",
            },
        ]
        return ui.stats(items, key="stats")

    def _tabs(self) -> Any:
        return ui.tabs(
            [{"id": "ask", "label": "问答"}, {"id": "eval", "label": "评测概览"}],
            active=self.tab,
            key="nav",
            on_select=lambda ev: self.switch_tab(getattr(ev, "item", None) or "ask"),
        )

    def _composer(self) -> Any:
        return ui.row(
            ui.input(
                self.draft,
                cursor=utf16_len(self.draft[: self.cursor]),
                placeholder="输入数据手册问题，Enter 提交",
                variant="field",
                icon="search",
                key="ask.input",
                grow=1,
            ),
            ui.button(
                "提问",
                icon="send",
                variant="primary",
                keys=["enter"],
                key="ask.submit",
                disabled="正在生成…" if self.loading else None,
                on_click=lambda _: self.submit(self.draft),
            ),
            ui.button(
                "清空",
                icon="x",
                size="sm",
                variant="quiet",
                key="ask.clear",
                disabled="正在生成…" if self.loading else None,
                on_click=lambda _: self.clear(),
            ),
            gap="sm",
            align="center",
            key="ask.composer",
        )

    def _ask_nodes(self) -> list[Any]:
        nodes: list[Any] = [self._composer()]
        if self.loading:
            secs = self.loading_seconds()
            label = f"正在检索并生成回答…（已等待 {secs} s）" if secs else "正在检索并生成回答…"
            nodes.append(
                ui.card(
                    ui.row(
                        ui.spinner(label),
                        ui.text([ui.span("通常 2–10 秒；完成后自动刷新", "muted")]),
                        gap="sm",
                        align="center",
                        key="ask.loading.row",
                    ),
                    head=self.question or "处理中",
                    icon="search",
                    status="running",
                    key="ask.loading",
                )
            )
        elif self.error is not None:
            nodes.append(
                ui.card(
                    ui.text(f"模型调用失败：{self.error}"),
                    ui.text([ui.span("修复后点击重试，或重新输入问题。", "muted")]),
                    head="调用失败",
                    icon="warn",
                    tone="error",
                    status="error",
                    end=ui.button(
                        "重试",
                        icon="repeat",
                        size="sm",
                        key="ask.retry",
                        on_click=lambda _: self.retry(),
                    ),
                    key="ask.error",
                )
            )
        elif self.result is not None:
            nodes.extend(self._result_nodes(self.result))
        else:
            nodes.extend(self._idle_nodes())
        return nodes

    def _idle_nodes(self) -> list[Any]:
        if not self.examples:
            return [
                ui.empty(
                    icon="search",
                    title="输入问题开始",
                    text="仅依据检索到的数据手册片段回答，并为每条结论给出可核验引用。",
                    key="ask.empty",
                )
            ]
        items = [
            {
                "id": qid,
                "text": short_text(question),
                "detail": f"{TYPE_LABELS.get(qtype, qtype)} · {qid}",
                "keys": [],
            }
            for qid, qtype, question in self.examples
        ]
        return [
            ui.text([ui.span("示例问题（点击直接提问，或自行输入）", "muted")], key="ask.examples.head"),
            ui.suggestions(
                items,
                variant="rows",
                key="ask.suggestions",
                on_activate=lambda ev: self._activate_suggestion(ev),
            ),
        ]

    @staticmethod
    def _section_head(text: str, key: str) -> Any:
        return ui.text([ui.span(text, "muted")], key=key)

    def _result_nodes(self, result: dict[str, Any]) -> list[Any]:
        nodes: list[Any] = [self._answer_card(result)]
        rejected = result.get("rejected_citations") or []
        if rejected:
            nodes.append(self._section_head(f"被拒引用（{len(rejected)}）", "ask.rejected.head"))
            nodes.append(self._rejected_table(rejected))
        errors = [
            str(err)
            for err in (result.get("errors") or [])
            if not str(err).startswith("rejected citation (")
        ]
        if errors:
            nodes.append(
                ui.card(
                    ui.md("\n".join(f"- `{err}`" for err in errors)),
                    head="错误与告警",
                    icon="warn",
                    tone="warning",
                    key="ask.warnings",
                )
            )
        citations = result.get("citations") or []
        if citations:
            nodes.append(self._section_head(f"通过校验的引用（{len(citations)}）", "ask.citations.head"))
            nodes.append(self._citations_table(citations))
        hits = result.get("hits") or []
        if hits:
            retrieval_ms = result.get("retrieval_ms")
            extra = f" · {retrieval_ms} ms" if isinstance(retrieval_ms, (int, float)) else ""
            nodes.append(self._section_head(f"检索命中（top-{len(hits)}{extra}）", "ask.hits.head"))
            nodes.append(self._hits_table(hits))
        nodes.append(self._trace(result))
        return nodes

    def _answer_card(self, result: dict[str, Any]) -> Any:
        refused = bool(result.get("refused"))
        parse_error = bool(result.get("parse_error"))
        answer = str(result.get("answer") or "").strip() or "（空回答）"
        if parse_error:
            badge = ui.badge("解析失败 · 已拒答", tone="error")
            head, icon = "拒答（解析失败）", "warn"
        elif refused:
            badge = ui.badge("拒答", tone="warning")
            head, icon = "拒答", "shield"
        else:
            badge = ui.badge("已回答", tone="success")
            head, icon = "回答", "check"
        meta_parts: list[str] = []
        if result.get("model"):
            meta_parts.append(str(result["model"]).split("/")[-1])
        if isinstance(result.get("latency_ms"), (int, float)):
            meta_parts.append(f"{result['latency_ms']:.0f} ms")
        prompt_tokens = result.get("prompt_tokens")
        completion_tokens = result.get("completion_tokens")
        if isinstance(prompt_tokens, int) and isinstance(completion_tokens, int):
            meta_parts.append(f"{prompt_tokens + completion_tokens} tok")
        if isinstance(result.get("cost_usd"), (int, float)):
            meta_parts.append(f"${result['cost_usd']:.5f}")
        body: list[Any] = [ui.md(answer)]
        missing = result.get("missing") or []
        if missing:
            body.append(
                ui.text([ui.span("缺少证据：", "muted"), ui.span(", ".join(str(m) for m in missing))])
            )
        return ui.card(
            *body,
            head=head,
            icon=icon,
            meta=" · ".join(meta_parts) or None,
            end=badge,
            key="ask.answer",
        )

    def _citations_table(self, citations: list[dict[str, Any]]) -> Any:
        cols = [
            {"id": "sid", "head": "编号", "mono": True, "priority": 5},
            {"id": "doc", "head": "文档", "mono": True, "priority": 8},
            {"id": "page", "head": "页", "mono": True, "align": "end", "priority": 7},
            {"id": "quote", "head": "原文引用", "grow": 1, "priority": 9},
        ]
        rows = []
        for i, cit in enumerate(citations):
            quote = str(cit.get("quote") or "")
            rows.append(
                {
                    "id": f"cit{i}",
                    "cells": {
                        "sid": str(cit.get("source_id") or f"S{i + 1}"),
                        "doc": str(cit.get("doc") or ""),
                        "page": str(cit.get("page") if cit.get("page") is not None else ""),
                        "quote": {"text": quote, "title": quote} if quote else "",
                    },
                }
            )
        return ui.table(cols, rows, key="ask.citations")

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
                    "id": f"rej{i}",
                    "cells": {
                        "sid": str(rej.get("source_id") or "—"),
                        "reason": str(rej.get("reason") or ""),
                        "quote": {"text": short_text(quote, 120), "title": quote} if quote else "—",
                    },
                }
            )
        return ui.table(cols, rows, key="ask.rejected")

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
        parse_error = bool(result.get("parse_error"))
        refused = bool(result.get("refused"))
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
        if isinstance(cost, (int, float)):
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
                "detail": "解析失败（按拒答）" if parse_error else ("拒答" if refused else "已回答"),
                "status": "error" if parse_error else "done",
            },
        ]
        return ui.trace(lines, key="ask.trace")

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
        nodes: list[Any] = [
            self._section_head(f"当前默认分题型（{current.label}）", "eval.types.head"),
            self._type_table(current),
            self._section_head("实验历程（同一 120 题，探索性；按预注册判定）", "eval.history.head"),
            self._history_table(),
        ]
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
        return ui.table(cols, rows, empty="没有历史摘要", key="eval.history")

    def _legend(self) -> Any:
        if self.tab == "ask":
            pairs = [("enter", "提交"), ("tab", "切换视图"), ("esc", "清空 / 退出")]
        else:
            pairs = [("tab", "切换视图"), ("esc", "返回问答")]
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


def build_console(args: argparse.Namespace, *, runner: Runner | None = None) -> Console:
    """Build the console with the real retriever/client (or an injected runner)."""
    overview = load_overview()
    examples = load_examples()
    retriever: DatasheetRetriever | None = None
    client: LLMClient | None = None
    snippets: dict[str, str] = {}
    init_error: str | None = None
    if runner is None:
        try:
            retriever = DatasheetRetriever(args.index)
            snippets = {str(chunk.get("chunk_id")): str(chunk.get("text") or "") for chunk in retriever.chunks}
        except Exception as exc:  # noqa: BLE001 - surfaced in the error card
            init_error = f"索引不可用：{exc}"
        try:
            settings = load_settings()
            retries = getattr(args, "max_retries", 2)
            if retries is not None and max(0, int(retries)) != settings.max_retries:
                settings = replace(settings, max_retries=max(0, int(retries)))
            client = LLMClient(settings)
        except Exception as exc:  # noqa: BLE001 - surfaced in the error card
            init_error = init_error or f"模型配置不可用：{exc}"
        if retriever is None or client is None:
            message = init_error or "索引或模型客户端未就绪"

            def real_runner(_question: str) -> dict[str, Any]:
                raise RuntimeError(message)

        else:

            def real_runner(question: str) -> dict[str, Any]:
                return answer_question(
                    question,
                    retriever,
                    client,
                    k=args.k,
                    model=args.model,
                    max_tokens=args.max_tokens,
                )

        runner = real_runner
    return Console(overview, examples, runner=runner, snippets=snippets, k=args.k)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Tern interactive console for N1 datasheet QA.")
    parser.add_argument("--question", "-q", help="answer one question and print plain text (no Tern UI)")
    parser.add_argument("--eval", action="store_true", help="print the evaluation overview as plain text")
    parser.add_argument("--index", default=str(DEFAULT_INDEX_DIR), help="BM25 index directory")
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
            surface.render(console.view())
            surface.focus("ask.input")
            dirty = False
            next_tick = 0.0
            while True:
                item = session.poll(0.1)
                if item is not None:
                    if isinstance(item, Key):
                        if console.handle_key(item):
                            break
                        dirty = True
                    elif isinstance(item, FocusEvent) and console.tab == "ask":
                        surface.focus("ask.input")
                if console.poll_worker():
                    dirty = True
                if console.loading and time.monotonic() >= next_tick:
                    dirty = True
                    next_tick = time.monotonic() + 0.5
                if console.quit_requested or surface.closed:
                    break
                if dirty:
                    surface.render(console.view())
                    surface.focus("ask.input" if console.tab == "ask" else None)
                    dirty = False
    finally:
        restore_console()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
