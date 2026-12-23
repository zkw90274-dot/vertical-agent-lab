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
import math
import queue
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.ask import answer_question  # noqa: E402
from real_datasheet_qa.common import DEFAULT_INDEX_DIR  # noqa: E402
from real_datasheet_qa.retriever import DatasheetRetriever  # noqa: E402
from shared.config import load_settings, update_env_file  # noqa: E402
from shared.llm import LLMClient  # noqa: E402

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
DEFAULT_K = 5
DEFAULT_MAX_TOKENS = 4096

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
[data-role="ask-stage"] { padding-top: clamp(20px, 6vh, 56px); }
[data-role="hero-title"] { font-size: 25px; line-height: 1.25; font-weight: 600; }
[data-role="hero-sub"] { font-size: 13px; margin-top: 2px; margin-bottom: 14px; }
[data-role="examples-cap"] { font-size: 12px; margin-top: 16px; margin-bottom: 2px; }
[data-role="question-quote"] {
  border-left-width: 2px;
  border-left-style: solid;
  border-left-color: var(--l2);
  padding-left: 12px;
  margin-bottom: 2px;
}
[data-role="question-who"] { font-size: 11px; }
[data-role="question-text"] { font-size: 14px; line-height: 1.5; }
[data-role="answer-body"] { max-width: 66ch; }
[data-role="citations"] { max-width: 66ch; }
[data-role="citation-row"] {
  padding-top: 9px;
  padding-right: 12px;
  padding-bottom: 10px;
  padding-left: 12px;
  background: var(--fill-1);
  border-width: 1px;
  border-style: solid;
  border-color: var(--l1);
  border-radius: 10px;
}
[data-role="citation-quote-text"] { font-size: 12.5px; line-height: 1.55; }
.sf-field[data-variant="row"] .sf-field-ctl { width: 340px; }
.sf-field[data-variant="row"] .sf-input { width: 340px; }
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
        settings: Mapping[str, str] | None = None,
        save_settings: Callable[[dict[str, str]], str | None] | None = None,
        test_connection: Callable[[dict[str, str]], str] | None = None,
    ) -> None:
        self.overview = overview
        self.examples = examples
        self.example_map = {qid: question for qid, _qtype, question in examples}
        self.runner = runner
        self.snippets = snippets or {}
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
        self._started = 0.0
        self._dirty = False
        self._request_id = 0
        self._queue: queue.Queue[tuple[int, str, dict[str, Any] | None, str | None]] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._test_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self._test_thread: threading.Thread | None = None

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

    def switch_tab(self, tab: str) -> None:
        if tab in ("ask", "eval", "settings"):
            self.tab = tab
            self.settings_leave_confirm = False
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
        self._touch()

    def leave_settings(self) -> None:
        self.settings_leave_confirm = False
        self.switch_tab("ask")

    def focus_id(self) -> str | None:
        if self.tab == "ask":
            return "ask.input"
        if self.tab == "settings":
            return self.form.focus_id()
        return None

    def handle_focus(self, node_id: str | None) -> None:
        if self.tab == "settings" and node_id:
            self.form.focus_from_id(node_id)

    def toggle_reveal(self) -> None:
        self.key_revealed = not self.key_revealed
        self._touch()

    def handle_action(self, event: Any) -> bool:
        """Handle raw ActionEvents not consumed by a node callback."""
        node_id = getattr(event, "id", None)
        act = getattr(event, "act", None)
        if self.tab == "settings" and node_id == SETTINGS_FIELD_IDS["api_key"] and act in (
            "reveal",
            "toggle",
            "click",
        ):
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
        self.loading = True
        self.cancelled = False
        self.question = question
        self.result = None
        self.error = None
        self.elapsed_ms = None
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
        self._touch()

    def _work(self, question: str, request_id: int) -> None:
        try:
            if self.runner is None:
                raise RuntimeError("未配置模型调用")
            result = self.runner(question)
            self._queue.put((request_id, "ok", result, None))
        except Exception as exc:  # noqa: BLE001 - LLMError and anything else become an error card
            self._queue.put((request_id, "error", None, str(exc) or exc.__class__.__name__))

    def poll_worker(self) -> bool:
        """Apply a finished worker result if one is waiting; True when state changed."""
        changed = False
        try:
            request_id, kind, result, error = self._queue.get_nowait()
        except queue.Empty:
            pass
        else:
            if request_id == self._request_id and self.loading:
                self.loading = False
                self.elapsed_ms = int((time.perf_counter() - self._started) * 1000)
                if kind == "ok":
                    self.result = result
                else:
                    self.error = error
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
                self.form.cycle(-1 if name == "backtab" or shift else 1)
                self._touch()
            elif name == "enter":
                self.save_form()
            elif ctrl and name == "t":
                self.test_form()
            elif self.form.handle_key(key):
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
            return False
        if name == "enter":
            self.submit(self.draft)
            return False
        if name == "escape":
            if self.loading:
                self.cancel()
            elif self.draft:
                self.clear()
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
        self.draft, self.cursor = apply_edit_key(self.draft, self.cursor, key)
        self.example_filled = False
        return False

    def _fill_example(self, index: int) -> None:
        if 0 <= index < len(self.examples):
            _qid, _qtype, question = self.examples[index]
            self.tab = "ask"
            self.draft = question
            self.cursor = len(question)
            self.example_filled = True
            self._touch()

    def _activate_suggestion(self, event: Any) -> None:
        item = getattr(event, "item", None)
        question = self.example_map.get(item or "")
        if question:
            self.tab = "ask"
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
        return self._result_nodes(self.result, expand_all=True)

    def _head(self) -> Any:
        return ui.row(
            ui.text([ui.span("Datasheet QA", "title"), ui.span("  真实数据手册问答", "muted")], key="head.title"),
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
            },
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

    def _ask_nodes(self) -> list[Any]:
        if self.loading:
            content: list[Any] = [self._composer()]
            if self.question:
                content.append(self._question_node(self.question))
            secs = self.loading_seconds()
            label = f"正在检索并生成回答…（已等待 {secs} s）" if secs else "正在检索并生成回答…"
            content.append(
                ui.card(
                    ui.row(ui.spinner(label), gap="sm", align="center", key="ask.loading.row"),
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
                    key="ask.loading",
                )
            )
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
                    ui.text([ui.span("修复后点击重试，或检查模型配置。", "muted")], key="ask.error.hint"),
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
            content = [self._composer(), *self._result_nodes(self.result)]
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
    def _section_head(text: str, key: str) -> Any:
        return ui.text([ui.span(text, "muted")], role="section-title", key=key)

    def _result_nodes(self, result: dict[str, Any], *, expand_all: bool = False) -> list[Any]:
        nodes: list[Any] = []
        if self.question:
            nodes.append(self._question_node(self.question))
        nodes.append(self._answer_card(result))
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
            nodes.append(
                ui.col(
                    self._section_head(f"通过校验的引用（{len(citations)}）", "ask.citations.head"),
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
                    icon="chev-r",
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
                icon="chev-r",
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
        cost = result.get("cost_usd")
        if isinstance(cost, (int, float)) and cost > 0:
            meta_parts.append(f"${cost:.5f}")
        body: list[Any] = [ui.md(answer, role="answer-body", key="ask.answer.body")]
        missing = result.get("missing") or []
        if missing:
            body.append(
                ui.text([ui.span("缺少证据：", "muted"), ui.span(", ".join(str(m) for m in missing))])
            )
        citations = result.get("citations") or []
        rejected = result.get("rejected_citations") or []
        if citations or rejected:
            body.append(
                ui.text(
                    [ui.span(f"引用校验：{len(citations)} 通过 / {len(rejected)} 被拒", "muted")]
                )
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
        rows: list[Any] = []
        for i, cit in enumerate(citations):
            quote = str(cit.get("quote") or "")
            sid = str(cit.get("source_id") or f"S{i + 1}")
            doc = str(cit.get("doc") or "")
            page = cit.get("page")
            source = f"{doc} · p.{page}" if doc and page is not None else doc
            rows.append(
                ui.col(
                    ui.row(
                        ui.text([ui.span(sid, "code")], key="ask.citation.sid"),
                        ui.text([ui.span(source, "muted")], key="ask.citation.source"),
                        gap="sm",
                        align="center",
                        key="ask.citation.meta",
                    ),
                    ui.text(quote, role="citation-quote-text", key="ask.citation.quote"),
                    gap="xs",
                    role="citation-row",
                    key=f"ask.citation.{i}",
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
            prefix = "✗ " if self.save_error else "✓ "
            nodes.append(
                ui.text(
                    [ui.span(prefix + self.save_message)],
                    tone="error" if self.save_error else "success",
                    key="settings.save.message",
                )
            )
        if self.test_message:
            prefix = "✗ " if self.test_error else "✓ "
            nodes.append(
                ui.text(
                    [ui.span(prefix + self.test_message)],
                    tone="error" if self.test_error else "success",
                    key="settings.test.message",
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
                icon="chev-r",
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
            if self.result is not None:
                pairs = [
                    ("enter", "提问"),
                    ("d", "展开明细"),
                    ("tab", "切换视图"),
                    ("esc", "清空 / 取消"),
                ]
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
        with httpx.Client(timeout=timeout, transport=transport) as client:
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

        def real_runner(question: str) -> dict[str, Any]:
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
    return Console(
        overview,
        examples,
        runner=runner,
        snippets=snippets,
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
            surface.focus(console.focus_id())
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
                        surface.focus(console.focus_id())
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
                    surface.focus(console.focus_id())
                    dirty = False
    finally:
        restore_console()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
