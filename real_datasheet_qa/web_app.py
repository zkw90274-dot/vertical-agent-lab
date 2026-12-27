"""Browser UI for the N1 real-datasheet QA agent ("芯典").

This module serves a local single-page app over FastAPI and exposes the
agent's inputs/outputs as a small HTTP API. Pure presentation helpers live in
``desk.py``.

Run:
    python real_datasheet_qa/web_app.py
    python real_datasheet_qa/web_app.py --port 8765 --no-browser

Security notes:
    * Binds ``127.0.0.1`` by default; there is no authentication. Do not
      expose this server to the public internet.
    * The API key is never returned by any endpoint.
    * State-changing requests reject a foreign ``Origin`` header.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import queue
import sys
import threading
import time
import uuid
import webbrowser
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import desk, kb_check  # noqa: E402
from real_datasheet_qa.ask import (  # noqa: E402
    QuestionCancelled,
    QuestionDeadlineExceeded,
    answer_question,
)
from real_datasheet_qa.common import DEFAULT_INDEX_DIR  # noqa: E402
from real_datasheet_qa.retriever import DatasheetRetriever  # noqa: E402
from shared.config import (  # noqa: E402
    DEFAULT_WEB_ASK_DEADLINE_S,
    DEFAULT_WEB_MAX_CONCURRENT_ASKS,
    DEFAULT_WEB_MAX_RETRIES,
    load_settings,
    read_env_file,
    update_env_file,
)
from shared.llm import LLMClient  # noqa: E402
from shared.trace import TraceWriter  # noqa: E402

try:  # optional web extra (requirements-web.txt)
    import uvicorn
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
    from fastapi.staticfiles import StaticFiles
    from pydantic import BaseModel, Field
except ModuleNotFoundError:  # pragma: no cover - system-Python test run lacks the extra
    uvicorn = None  # type: ignore[assignment]
    FastAPI = HTTPException = Request = None  # type: ignore[assignment,misc]
    FileResponse = JSONResponse = StreamingResponse = StaticFiles = None  # type: ignore[assignment,misc]
    BaseModel = object  # type: ignore[assignment,misc]
    Field = None  # type: ignore[assignment]

HAS_WEB_DEPS = uvicorn is not None and FastAPI is not None

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
QUESTIONS_PATH = BASE_DIR / "questions.jsonl"
DEFAULT_HISTORY_DIR = ROOT / "index" / "recent_qa"
DEFAULT_TRACE_PATH = ROOT / "index" / "recent_qa" / "qa_trace.jsonl"
DEFAULT_PORT = 8765
MAX_QUESTION_CHARS = 4000
MAX_DRAFT_CHARS = 2000
MAX_HISTORY = desk.MAX_HISTORY
MAX_HISTORY_TITLE = 80

ENHANCE_SYSTEM_PROMPT = (
    "你是电子元器件数据手册问答的提示词优化器。"
    "你的唯一任务是改写用户的问题，让它更清晰、更具体、更容易在数据手册中检索到答案。"
    "规则：保留用户原有的型号、参数名、数值、单位、语言与提问意图；"
    "只补充使问题明确的限定（例如要查的参数、比较维度、输出格式），不要编造任何器件事实、数值或结论；"
    "不要回答问题本身；如果原问题已经清晰，只做最小润色或原样返回。"
    "只输出 JSON：{\"enhanced\": \"改写后的问题\", \"notes\": [\"简短说明改了什么\"]}"
)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _configured_pdf_dir() -> str:
    """Source PDF directory from the process env or .env (never returned raw)."""
    try:
        value = os.getenv("DATASHEET_PDF_DIR", "").strip()
        if value:
            return value
        return str(read_env_file().get("DATASHEET_PDF_DIR", "") or "").strip()
    except Exception:  # noqa: BLE001 - snapshot stays "unconfigured"
        return ""


# ---------------------------------------------------------------------------
# Prompt enhancement (pure parsing + one chat call)
# ---------------------------------------------------------------------------


def build_enhance_messages(draft: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": ENHANCE_SYSTEM_PROMPT},
        {"role": "user", "content": f"请优化下面这个数据手册问答问题：\n\n{draft}"},
    ]


def parse_enhance_payload(content: str, original: str) -> dict[str, Any]:
    """Parse the enhancer's JSON; fall back to plain text if it is not JSON."""
    text = str(content or "").strip()
    payload: Any = None
    try:
        payload = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if 0 <= start < end:
            try:
                payload = json.loads(text[start : end + 1])
            except ValueError:
                payload = None
    enhanced = ""
    notes: list[str] = []
    if isinstance(payload, dict):
        if isinstance(payload.get("enhanced"), str):
            enhanced = payload["enhanced"].strip()
        raw_notes = payload.get("notes")
        if isinstance(raw_notes, list):
            notes = [str(n).strip() for n in raw_notes if str(n).strip()][:5]
    elif text and not text.startswith("{"):
        # Some models ignore the JSON instruction; accept a plain rewrite.
        enhanced = text.strip().strip('"').strip("`").strip()
    if not enhanced:
        raise ValueError("提示词增强返回格式异常，请重试")
    if len(enhanced) > MAX_QUESTION_CHARS:
        enhanced = enhanced[:MAX_QUESTION_CHARS].rstrip()
    if not notes and enhanced != original.strip():
        notes = ["改写为更明确的提问"]
    return {"enhanced": enhanced, "notes": notes}


def enhance_prompt(draft: str, client: LLMClient) -> dict[str, Any]:
    """Rewrite a draft question via the local gateway; never answers it."""
    started = time.perf_counter()
    result = client.chat(
        build_enhance_messages(draft),
        temperature=0.2,
        max_tokens=512,
        response_format={"type": "json_object"},
    )
    parsed = parse_enhance_payload(result.content, draft)
    return {
        "original": draft,
        "enhanced": parsed["enhanced"],
        "notes": parsed["notes"],
        "model": client.settings.model,
        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
    }


# ---------------------------------------------------------------------------
# History store (index/recent_qa/history.json)
# ---------------------------------------------------------------------------


class HistoryStore:
    """Thread-safe recent-QA store backed by ``index/recent_qa/history.json``."""

    def __init__(self, history_dir: Path | None, limit: int = MAX_HISTORY) -> None:
        self.history_dir = Path(history_dir) if history_dir is not None else None
        self.limit = max(1, int(limit))
        self._lock = threading.Lock()
        self._seq = 0

    def _path(self) -> Path | None:
        return self.history_dir / "history.json" if self.history_dir is not None else None

    def _load_unlocked(self) -> list[dict[str, Any]]:
        path = self._path()
        if path is None:
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        items = data.get("items") if isinstance(data, dict) else data
        if not isinstance(items, list):
            return []
        clean: list[dict[str, Any]] = []
        for item in items:
            if (
                isinstance(item, dict)
                and isinstance(item.get("result"), dict)
                and isinstance(item.get("question"), str)
                and item.get("id")
            ):
                clean.append(item)
        return self._trim_items(clean)

    def _trim_items(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Enforce the limit by dropping the oldest non-pinned entries first."""
        kept = list(items)
        index = len(kept) - 1
        while len(kept) > self.limit and index >= 0:
            if not kept[index].get("pinned"):
                kept.pop(index)
            index -= 1
        return kept[: self.limit]

    def _persist_unlocked(self, items: list[dict[str, Any]]) -> None:
        path = self._path()
        if path is None:
            return
        try:
            if not items:
                path.unlink(missing_ok=True)
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".json.tmp")
            payload = {"version": 1, "items": items}
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            return

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._load_unlocked()

    def add(self, question: str, result: Mapping[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            entry = {
                "id": f"h{time.time_ns()}-{self._seq}",
                "saved_at": _utc_now_iso(),
                "question": question,
                "result": dict(result),
            }
            items = self._load_unlocked()
            items.insert(0, entry)
            items = self._trim_items(items)
            self._persist_unlocked(items)
            return entry

    def delete(self, item_id: str) -> bool:
        with self._lock:
            items = self._load_unlocked()
            kept = [item for item in items if item.get("id") != item_id]
            if len(kept) == len(items):
                return False
            self._persist_unlocked(kept)
            return True

    def update(self, item_id: str, updates: Mapping[str, Any]) -> dict[str, Any] | None:
        """Rename and/or pin a history entry; returns the updated entry or None."""
        with self._lock:
            items = self._load_unlocked()
            for item in items:
                if item.get("id") != item_id:
                    continue
                if "title" in updates:
                    title = str(updates.get("title") or "").strip()[:MAX_HISTORY_TITLE]
                    if title:
                        item["title"] = title
                    else:
                        item.pop("title", None)
                if "pinned" in updates:
                    if updates.get("pinned"):
                        item["pinned"] = True
                    else:
                        item.pop("pinned", None)
                self._persist_unlocked(items)
                return item
            return None

    def clear(self) -> None:
        with self._lock:
            self._persist_unlocked([])


# ---------------------------------------------------------------------------
# Settings (masked; writes .env via shared.config.update_env_file)
# ---------------------------------------------------------------------------


def public_settings(settings: Any | None, error: str | None = None) -> dict[str, Any]:
    """Settings safe to return to the browser: never includes the API key."""
    if settings is None:
        return {
            "config_ok": False,
            "config_error": error or "模型配置不可用，请检查 .env",
            "base_url": "",
            "model": "",
            "api_key_set": False,
            "input_price": "0",
            "output_price": "0",
            "timeout_s": "30",
        }
    return {
        "config_ok": True,
        "config_error": None,
        "base_url": settings.base_url,
        "model": settings.model,
        "api_key_set": bool(settings.api_key),
        "input_price": f"{settings.input_price_per_1m:g}",
        "output_price": f"{settings.output_price_per_1m:g}",
        "timeout_s": f"{settings.timeout_s:g}",
    }


def _url_origin(value: str) -> tuple[str, str] | None:
    try:
        parsed = urlparse(str(value or "").strip())
    except ValueError:
        return None
    if not parsed.scheme or not parsed.netloc:
        return None
    return (parsed.scheme.lower(), parsed.netloc.lower())


def validate_settings_update(
    payload: Mapping[str, Any],
    current_api_key: str = "",
    current_base_url: str = "",
) -> tuple[dict[str, str] | None, dict[str, str]]:
    """Validate a settings form and return env updates plus field errors.

    A blank ``api_key`` keeps the existing key only when the gateway origin is
    unchanged; switching to another origin requires re-entering the key so the
    stored secret is never forwarded to an arbitrary host.
    """
    supplied_key = str(payload.get("api_key") or "").strip()
    values = {
        "base_url": str(payload.get("base_url") or ""),
        "model": str(payload.get("model") or ""),
        "api_key": supplied_key or current_api_key,
        "input_price": str(payload.get("input_price") if payload.get("input_price") is not None else "0"),
        "output_price": str(
            payload.get("output_price") if payload.get("output_price") is not None else "0"
        ),
        "timeout_s": str(payload.get("timeout_s") if payload.get("timeout_s") is not None else "30"),
    }
    updates, errors = desk.validate_settings_fields(values)
    if errors:
        return None, errors
    assert updates is not None
    if not supplied_key and current_api_key and current_base_url:
        old_origin = _url_origin(current_base_url)
        if old_origin is not None and _url_origin(updates["LLM_BASE_URL"]) != old_origin:
            return None, {"api_key": "更换本地路由地址后请重新填写 API Key"}
    # A blank key never rewrites the stored key when it already exists.
    if not supplied_key and current_api_key:
        updates.pop("LLM_API_KEY", None)
    return updates, {}


# ---------------------------------------------------------------------------
# Service layer (no FastAPI dependency; easy to unit test offline)
# ---------------------------------------------------------------------------


Runner = Callable[..., dict[str, Any]]
Enhancer = Callable[[str], dict[str, Any]]


class AskBusy(Exception):
    """Raised when the configured concurrent-ask limit is already in use."""


class WebService:
    """State and agent calls behind the browser API."""

    def __init__(
        self,
        *,
        index_path: Path | str = DEFAULT_INDEX_DIR,
        history_dir: Path | str | None = DEFAULT_HISTORY_DIR,
        runner: Runner | None = None,
        enhancer: Enhancer | None = None,
        retriever: Any | None = None,
        page_lookup: Callable[[str, int], str] | None = None,
        client_factory: Callable[[Any], Any] | None = None,
        settings_loader: Callable[[], Any] = load_settings,
        env_updater: Callable[[Mapping[str, str]], Any] = update_env_file,
        gateway_probe: Callable[[Mapping[str, str]], str] | None = None,
        history_store: HistoryStore | None = None,
        trace_path: Path | str | None = DEFAULT_TRACE_PATH,
        questions_path: Path = QUESTIONS_PATH,
        eval_dir: Path = BASE_DIR,
        k: int = 5,
        max_tokens: int = 4096,
    ) -> None:
        self.index_path = Path(index_path)
        self._runner = runner
        self._enhancer = enhancer
        self._retriever = retriever
        self._retriever_injected = retriever is not None
        self._retriever_fingerprint: tuple[int, int] | None = None
        self._page_lookup = page_lookup
        self._client_factory = client_factory or (lambda settings: LLMClient(settings))
        self._settings_loader = settings_loader
        self._env_updater = env_updater
        self._gateway_probe = gateway_probe or desk.probe_gateway
        self.history = history_store or HistoryStore(history_dir)
        self.trace_path = Path(trace_path) if trace_path is not None else None
        self.questions_path = Path(questions_path)
        self.eval_dir = Path(eval_dir)
        self.k = max(1, int(k))
        self.max_tokens = max(256, int(max_tokens))
        self._client: Any | None = None
        self._prefer_file = False
        self._lock = threading.Lock()
        self._kb_check_lock = threading.Lock()
        self._kb_check_cache: tuple[tuple[Any, ...], dict[str, Any]] | None = None
        self._turns: dict[str, threading.Event] = {}
        self._turns_lock = threading.Lock()
        self._ask_lock = threading.Lock()
        self._active_asks = 0

    # -- lazy dependencies -------------------------------------------------

    def _call_settings_loader(self, override: bool = False) -> Any:
        try:
            return self._settings_loader(override=override)
        except TypeError:
            return self._settings_loader()

    def _load_settings(self) -> Any:
        try:
            return self._call_settings_loader(override=self._prefer_file)
        except Exception as exc:  # noqa: BLE001 - surfaced as a safe status
            raise RuntimeError("模型配置不可用，请检查 .env 或到设置页填写连接信息。") from exc

    def _reload_settings(self) -> Any:
        """Re-read .env after a save without mutating os.environ."""
        return self._call_settings_loader(override=True)

    def _current_settings_or_none(self) -> Any | None:
        try:
            return self._call_settings_loader(override=self._prefer_file)
        except Exception:  # noqa: BLE001
            return None

    def _get_client(self) -> Any:
        with self._lock:
            if self._client is None:
                settings = self._load_settings()
                retries = max(
                    0, int(getattr(settings, "web_max_retries", DEFAULT_WEB_MAX_RETRIES))
                )
                if int(getattr(settings, "max_retries", 0)) != retries:
                    settings = replace(settings, max_retries=retries)
                self._client = self._client_factory(settings)
            return self._client

    def _index_fingerprint(self) -> tuple[int, int] | None:
        try:
            stat = (self.index_path / "index_meta.json").stat()
        except OSError:
            return None
        return (stat.st_mtime_ns, stat.st_size)

    def _get_retriever(self) -> Any:
        if self._retriever_injected:
            return self._retriever
        fingerprint = self._index_fingerprint()
        with self._lock:
            if self._retriever is None:
                try:
                    self._retriever = DatasheetRetriever(self.index_path)
                except Exception as exc:  # noqa: BLE001
                    raise RuntimeError(
                        f"索引不可用：{exc.__class__.__name__}: {str(exc)[:120]}"
                    ) from exc
                self._retriever_fingerprint = fingerprint
            elif fingerprint is None:
                # ingest/restore atomically swap the index directory: a brief
                # missing index_meta.json must not discard a usable retriever.
                return self._retriever
            elif self._retriever_fingerprint != fingerprint:
                try:
                    refreshed = DatasheetRetriever(self.index_path)
                except Exception as exc:  # noqa: BLE001
                    raise RuntimeError(
                        f"索引不可用：{exc.__class__.__name__}: {str(exc)[:120]}"
                    ) from exc
                self._retriever = refreshed
                self._retriever_fingerprint = fingerprint
            return self._retriever

    def _real_runner(
        self,
        question: str,
        on_phase: Any = None,
        cancel_event: Any | None = None,
        deadline: float | None = None,
    ) -> dict[str, Any]:
        retriever = self._get_retriever()
        client = self._get_client()
        return answer_question(
            question,
            retriever,
            client,
            k=self.k,
            max_tokens=self.max_tokens,
            on_phase=on_phase,
            cancel_event=cancel_event,
            deadline=deadline,
        )

    def _ask_limits(self) -> tuple[int, float]:
        """Concurrent-ask limit and per-question wall-clock deadline from config."""
        settings = None
        try:
            settings = self._call_settings_loader(override=self._prefer_file)
        except Exception:  # noqa: BLE001 - limits still have defaults
            settings = None
        limit = max(
            1,
            int(
                getattr(
                    settings, "web_max_concurrent_asks", DEFAULT_WEB_MAX_CONCURRENT_ASKS
                )
            ),
        )
        deadline = float(
            getattr(settings, "web_ask_deadline_s", DEFAULT_WEB_ASK_DEADLINE_S)
        )
        if not math.isfinite(deadline) or deadline <= 0:
            deadline = DEFAULT_WEB_ASK_DEADLINE_S
        return limit, deadline

    def _kb_check_fingerprint(self) -> tuple[Any, ...]:
        files = (
            self.index_path / "index_meta.json",
            self.index_path / "pages.jsonl",
            self.index_path / "chunks.jsonl",
            self.index_path / "bm25.json",
            BASE_DIR / "manifest.json",
        )
        stats: list[tuple[int, int] | None] = []
        for path in files:
            try:
                stat = path.stat()
            except OSError:
                stats.append(None)
            else:
                stats.append((stat.st_mtime_ns, stat.st_size))
        try:
            pdf_dir = _configured_pdf_dir()
        except Exception:  # noqa: BLE001 - optional hint only
            pdf_dir = ""
        return (tuple(stats), pdf_dir)

    def _kb_check(self) -> dict[str, Any]:
        """Read-only KB consistency result cached by file fingerprints.

        Never raises to /api/meta; the cache is invalidated whenever the index,
        manifest or configured PDF directory changes.
        """
        manifest_file = BASE_DIR / "manifest.json"
        fingerprint = self._kb_check_fingerprint()
        with self._kb_check_lock:
            cached = self._kb_check_cache
            if cached is not None and cached[0] == fingerprint:
                result = cached[1]
                return {**result, "checks": list(result.get("checks", []))}
            try:
                result = kb_check.run_checks(
                    self.index_path, manifest_file, _configured_pdf_dir() or None, deep=False
                )
            except Exception as exc:  # noqa: BLE001 - meta must keep working on a damaged index
                return {
                    "ok": False,
                    "checked_at": _utc_now_iso(),
                    "deep": False,
                    "checks": [
                        {
                            "name": "kb_check",
                            "status": "fail",
                            "detail": f"一致性检查执行失败：{exc.__class__.__name__}",
                        }
                    ],
                }
            self._kb_check_cache = (fingerprint, result)
            return {**result, "checks": list(result.get("checks", []))}

    # -- turn registry / trace ---------------------------------------------

    def register_turn(self, turn_id: str, event: threading.Event) -> None:
        with self._turns_lock:
            self._turns[turn_id] = event

    def begin_turn(self) -> tuple[str, threading.Event]:
        turn_id = uuid.uuid4().hex[:12]
        event = threading.Event()
        self.register_turn(turn_id, event)
        return turn_id, event

    def cancel_turn(self, turn_id: str) -> bool:
        with self._turns_lock:
            event = self._turns.get(turn_id)
        if event is None:
            return False
        event.set()
        return True

    def end_turn(self, turn_id: str) -> None:
        with self._turns_lock:
            self._turns.pop(turn_id, None)

    def _trace(self, event: str, **fields: Any) -> None:
        if self.trace_path is None:
            return
        try:
            TraceWriter(self.trace_path).log(event, **fields)
        except Exception:  # noqa: BLE001 - tracing must never break QA
            return

    # -- public API --------------------------------------------------------

    def ask(
        self,
        question: str,
        on_phase: Any = None,
        cancel_event: Any | None = None,
        turn_id: str | None = None,
    ) -> dict[str, Any]:
        q = str(question or "").strip()
        if not q:
            raise ValueError("问题不能为空")
        if len(q) > MAX_QUESTION_CHARS:
            raise ValueError(f"问题过长（最多 {MAX_QUESTION_CHARS} 字）")
        limit, deadline_s = self._ask_limits()
        with self._ask_lock:
            if self._active_asks >= limit:
                raise AskBusy("当前已有问答在处理中（busy）")
            self._active_asks += 1
        deadline = time.monotonic() + deadline_s
        request_id = turn_id or uuid.uuid4().hex[:12]
        started = time.perf_counter()

        def is_cancelled() -> bool:
            return cancel_event is not None and cancel_event.is_set()

        def check_guards() -> None:
            if is_cancelled():
                raise QuestionCancelled("question cancelled")
            if time.monotonic() > deadline:
                raise QuestionDeadlineExceeded("ask deadline exceeded")

        def guarded_phase(phase: str, detail: str = "") -> None:
            check_guards()
            self._trace("qa_phase", request_id=request_id, phase=str(phase))
            if on_phase is not None:
                on_phase(phase, detail)

        try:
            self._trace("qa_start", request_id=request_id, question_chars=len(q))
            try:
                check_guards()
                if self._runner is None:
                    result = self._real_runner(
                        q,
                        on_phase=guarded_phase,
                        cancel_event=cancel_event,
                        deadline=deadline,
                    )
                else:
                    result = self._runner(q, on_phase=guarded_phase)
                check_guards()
            except QuestionCancelled:
                self._trace(
                    "qa_end",
                    request_id=request_id,
                    outcome="cancelled",
                    duration_ms=round((time.perf_counter() - started) * 1000, 1),
                )
                raise
            except QuestionDeadlineExceeded:
                self._trace(
                    "qa_end",
                    request_id=request_id,
                    outcome="timeout",
                    duration_ms=round((time.perf_counter() - started) * 1000, 1),
                )
                raise
            except Exception as exc:
                self._trace(
                    "qa_end",
                    request_id=request_id,
                    outcome="error",
                    error=exc.__class__.__name__,
                    duration_ms=round((time.perf_counter() - started) * 1000, 1),
                )
                raise
            entry = self.history.add(q, result)
            self._trace(
                "qa_end",
                request_id=request_id,
                outcome="result",
                state=desk.result_state(result),
                model=str(result.get("model") or ""),
                latency_ms=result.get("latency_ms"),
                retrieval_ms=result.get("retrieval_ms"),
                llm_ms=result.get("llm_ms"),
                prompt_tokens=result.get("prompt_tokens"),
                completion_tokens=result.get("completion_tokens"),
                cost_usd=result.get("cost_usd"),
                citations=len(result.get("citations") or []),
                rejected_citations=len(result.get("rejected_citations") or []),
                refused=bool(result.get("refused")),
                parse_error=bool(result.get("parse_error")),
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
            )
            return public_result(q, result, history_id=entry["id"], saved_at=entry["saved_at"])
        finally:
            with self._ask_lock:
                self._active_asks = max(0, self._active_asks - 1)

    def enhance(self, draft: str) -> dict[str, Any]:
        text = str(draft or "").strip()
        if not text:
            raise ValueError("请先输入要增强的问题")
        if len(text) > MAX_DRAFT_CHARS:
            raise ValueError(f"草稿过长（最多 {MAX_DRAFT_CHARS} 字）")
        if self._enhancer is not None:
            return self._enhancer(text)
        client = self._get_client()
        return enhance_prompt(text, client)

    def meta(self) -> dict[str, Any]:
        try:
            settings = self._call_settings_loader(override=self._prefer_file)
            model = settings.model
            config_ok = True
        except Exception:  # noqa: BLE001
            model = ""
            config_ok = False
        examples = []
        for qid, qtype, question in desk.load_examples(self.questions_path):
            examples.append(
                {
                    "id": qid,
                    "type": qtype,
                    "type_label": desk.TYPE_LABELS.get(qtype, qtype),
                    "question": question,
                }
            )
        kb_snapshot = desk.load_kb_snapshot(
            self.index_path,
            BASE_DIR / "manifest.json",
            _configured_pdf_dir(),
        )
        kb_snapshot["check"] = self._kb_check()
        return {
            "app": "芯典",
            "tagline": "数据手册阅读台",
            "subtitle": "EE-Datasheet-QA Agent",
            "model": model,
            "config_ok": config_ok,
            "index_ready": (self.index_path / "bm25.json").is_file(),
            "knowledge_base": kb_snapshot,
            "kb_check_command": "python real_datasheet_qa/kb_check.py --deep",
            "index_path_hint": "运行 python real_datasheet_qa/ingest.py --pdf-dir <PDF_DIR> 构建索引",
            "examples": examples,
            "states": desk.RESULT_STATE_COPY,
            "phases": [{"key": key, "label": label} for key, label in desk.PHASES],
            "phase_busy": desk.PHASE_BUSY_COPY,
            "max_question_chars": MAX_QUESTION_CHARS,
            "max_draft_chars": MAX_DRAFT_CHARS,
            "validation_scope": desk.VALIDATION_SCOPE_NOTE,
        }

    def eval_overview(self) -> dict[str, Any]:
        overview = desk.load_overview(self.eval_dir)
        items = [
            {
                "label": s.label,
                "short": desk.short_label(s.label),
                "path": s.path,
                "model": s.model,
                "started_at": s.started_at,
                "all": s.all,
                "by_type": s.by_type,
            }
            for s in overview.history
        ]
        return {
            "history": items,
            "current": items[-1] if items else None,
            "types": [
                {"key": key, "label": label}
                for key, label in desk.TYPE_ORDER
            ],
        }

    def settings(self) -> dict[str, Any]:
        try:
            return public_settings(
                self._call_settings_loader(override=self._prefer_file)
            )
        except Exception:  # noqa: BLE001
            return public_settings(None)

    def save_settings(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        current = self._current_settings_or_none()
        current_key = str(getattr(current, "api_key", "") or "")
        current_base_url = str(getattr(current, "base_url", "") or "")
        updates, errors = validate_settings_update(payload, current_key, current_base_url)
        if errors:
            return {"ok": False, "errors": errors}
        assert updates is not None
        try:
            self._env_updater(updates)
            self._prefer_file = True
            new_settings = self._reload_settings()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "errors": {"_form": f"保存失败：{exc.__class__.__name__}"}}
        with self._lock:
            self._client = None
        return {"ok": True, "errors": {}, "settings": public_settings(new_settings)}

    def test_settings(self, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        current = self._current_settings_or_none()
        current_key = str(getattr(current, "api_key", "") or "")
        current_base_url = str(getattr(current, "base_url", "") or "")
        if payload:
            updates, errors = validate_settings_update(payload, current_key, current_base_url)
            if errors:
                return {"ok": False, "message": "请先修正表单中的错误", "errors": errors}
            assert updates is not None
            if not payload.get("api_key") and current_key:
                # probe needs the real key; validation already checked presence
                updates = {**updates, "LLM_API_KEY": current_key}
        else:
            settings = self._current_settings_or_none()
            if settings is None:
                return {"ok": False, "message": "模型配置不可用，请先填写并保存"}
            updates = {
                "LLM_BASE_URL": settings.base_url,
                "LLM_API_KEY": settings.api_key,
                "LLM_MODEL": settings.model,
            }
        try:
            message = self._gateway_probe(updates)
        except Exception as exc:  # noqa: BLE001
            message = f"连接失败：{exc.__class__.__name__}"
        return {"ok": str(message).startswith("连接成功"), "message": str(message)}

    def _history_public(self, entry: Mapping[str, Any]) -> dict[str, Any]:
        enriched = public_result(
            entry["question"],
            entry["result"],
            history_id=entry["id"],
            saved_at=entry.get("saved_at", ""),
        )
        return {
            "id": entry["id"],
            "saved_at": entry.get("saved_at", ""),
            "question": entry["question"],
            "title": entry.get("title", ""),
            "pinned": bool(entry.get("pinned")),
            "result": enriched,
        }

    def history_items(self) -> list[dict[str, Any]]:
        entries = sorted(self.history.list(), key=lambda item: 0 if item.get("pinned") else 1)
        return [self._history_public(entry) for entry in entries]

    def update_history(self, item_id: str, updates: Mapping[str, Any]) -> dict[str, Any] | None:
        entry = self.history.update(item_id, updates)
        return self._history_public(entry) if entry is not None else None

    def delete_history(self, item_id: str) -> bool:
        return self.history.delete(item_id)

    def clear_history(self) -> None:
        self.history.clear()

    def page_context(self, doc: str, page: int, quote: str = "") -> dict[str, Any]:
        doc = str(doc or "").strip()
        if not doc or int(page) < 0:
            raise ValueError("缺少文档或页码")
        if self._page_lookup is not None:
            text = self._page_lookup(doc, int(page))
        else:
            retriever = self._get_retriever()
            text = retriever.page_text(doc, int(page))
        if not text:
            raise KeyError("未找到该页文本")
        quote = str(quote or "").strip()
        if quote:
            match = _locate_in_page(text, quote)
            if match is not None:
                start, end = match
                return {
                    "doc": doc,
                    "page": int(page),
                    "found": True,
                    "before": text[max(0, start - 1400) : start],
                    "match": text[start:end],
                    "after": text[end : end + 1400],
                    "truncated_before": start > 1400,
                    "truncated_after": end + 1400 < len(text),
                }
        return {
            "doc": doc,
            "page": int(page),
            "found": False,
            "before": "",
            "match": "",
            "after": text[:2800],
            "truncated_before": False,
            "truncated_after": len(text) > 2800,
        }


def _locate_in_page(page_text: str, quote: str) -> tuple[int, int] | None:
    """Locate a verified quote in page text using the same normalization as QA."""
    from real_datasheet_qa.common import locate_quote

    exact = locate_quote(page_text, quote)
    if not exact:
        return None
    at = page_text.find(exact)
    if at < 0:
        return None
    return at, at + len(exact)


def public_result(
    question: str,
    result: Mapping[str, Any],
    *,
    history_id: str | None = None,
    saved_at: str | None = None,
) -> dict[str, Any]:
    """Result plus precomputed presentation fields shared by UI and export."""
    state = desk.result_state(result)
    meta = desk.RESULT_STATE_COPY[state]
    payload = dict(result)
    payload.update(
        {
            "question": question,
            "state": state,
            "state_label": meta["label"],
            "state_head": meta["head"],
            "state_tone": meta["tone"],
            "display_answer": desk.display_answer(result),
            "validation_scope": desk.VALIDATION_SCOPE_NOTE,
            "export_markdown": desk.build_export_markdown(question, result),
        }
    )
    if history_id:
        payload["history_id"] = history_id
    if saved_at:
        payload["saved_at"] = saved_at
    return payload


def build_default_service(
    *,
    index_path: Path | str = DEFAULT_INDEX_DIR,
    k: int = 5,
    max_tokens: int = 4096,
) -> WebService:
    return WebService(index_path=index_path, k=k, max_tokens=max_tokens)


# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------


if HAS_WEB_DEPS:

    class AskRequest(BaseModel):
        question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)

    class EnhanceRequest(BaseModel):
        draft: str = Field(min_length=1, max_length=MAX_DRAFT_CHARS)

    class HistoryPatchRequest(BaseModel):
        title: str | None = Field(default=None, max_length=MAX_HISTORY_TITLE)
        pinned: bool | None = None

    class SettingsPayload(BaseModel):
        base_url: str = Field(default="", max_length=2048)
        model: str = Field(default="", max_length=256)
        api_key: str = Field(default="", max_length=4096)
        input_price: str | float | int = "0"
        output_price: str | float | int = "0"
        timeout_s: str | float | int = "30"

    class SettingsTestPayload(BaseModel):
        base_url: str | None = Field(default=None, max_length=2048)
        model: str | None = Field(default=None, max_length=256)
        api_key: str | None = Field(default=None, max_length=4096)
        input_price: str | float | int | None = None
        output_price: str | float | int | None = None
        timeout_s: str | float | int | None = None


ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
MAX_REQUEST_BYTES = 64 * 1024


def _host_header_name(value: str) -> str:
    host = str(value or "").strip().lower()
    if not host:
        return ""
    if host.startswith("["):
        end = host.find("]")
        return host[1:end] if end > 0 else ""
    return host.split(":", 1)[0].rstrip(".")


def _sse(event: Mapping[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def _error_event(exc: Exception) -> dict[str, Any]:
    message = str(exc) or exc.__class__.__name__
    return {
        "type": "error",
        "message": desk.error_hint(message),
        "detail": message[:400],
    }


def create_app(service: WebService | None = None, *, allowed_hosts: Any = None) -> Any:
    """Build the FastAPI app around a service instance (injectable in tests)."""
    if not HAS_WEB_DEPS:  # pragma: no cover - optional extra not installed
        raise RuntimeError("需要安装 Web 依赖：pip install -r requirements-web.txt")
    service = service or build_default_service()
    app = FastAPI(title="芯典 · 数据手册阅读台", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service
    allowed = set(ALLOWED_LOCAL_HOSTS)
    for item in allowed_hosts or ():
        name = str(item or "").strip().lower()
        if name and name not in ("0.0.0.0", "::"):
            allowed.add(name)

    def check_origin(request: Request) -> None:
        origin = request.headers.get("origin")
        if not origin:
            return
        host = request.headers.get("host", "")
        try:
            netloc = urlparse(origin).netloc
        except ValueError as exc:
            raise HTTPException(status_code=403, detail="跨站请求被拒绝") from exc
        if netloc.lower() != host.lower():
            raise HTTPException(status_code=403, detail="跨站请求被拒绝")

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Any:
        host_name = _host_header_name(request.headers.get("host", ""))
        if host_name not in allowed:
            return JSONResponse(status_code=403, content={"detail": "仅允许本机访问"})
        raw_length = request.headers.get("content-length")
        if raw_length is not None:
            try:
                length = int(raw_length)
            except ValueError:
                return JSONResponse(status_code=400, content={"detail": "请求长度无效"})
            if length < 0:
                return JSONResponse(status_code=400, content={"detail": "请求长度无效"})
            if length > MAX_REQUEST_BYTES:
                return JSONResponse(status_code=413, content={"detail": "请求体过大"})
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'")
        return response

    @app.get("/")
    def index() -> Any:
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/api/meta")
    def meta() -> Any:
        return service.meta()

    @app.get("/api/history")
    def history() -> Any:
        return {"items": service.history_items()}

    @app.delete("/api/history/{item_id}")
    def delete_history(item_id: str, request: Request) -> Any:
        check_origin(request)
        if not service.delete_history(item_id):
            raise HTTPException(status_code=404, detail="记录不存在")
        return {"ok": True}

    @app.patch("/api/history/{item_id}")
    def patch_history(item_id: str, payload: HistoryPatchRequest, request: Request) -> Any:
        check_origin(request)
        updates: dict[str, Any] = {}
        if payload.title is not None:
            updates["title"] = payload.title
        if payload.pinned is not None:
            updates["pinned"] = payload.pinned
        if not updates:
            raise HTTPException(status_code=422, detail="没有可更新的字段")
        item = service.update_history(item_id, updates)
        if item is None:
            raise HTTPException(status_code=404, detail="记录不存在")
        return {"ok": True, "item": item}

    @app.delete("/api/history")
    def clear_history(request: Request) -> Any:
        check_origin(request)
        service.clear_history()
        return {"ok": True}

    @app.get("/api/eval")
    def eval_overview() -> Any:
        return service.eval_overview()

    @app.get("/api/settings")
    def get_settings() -> Any:
        return service.settings()

    @app.put("/api/settings")
    def put_settings(payload: SettingsPayload, request: Request) -> Any:
        check_origin(request)
        data = payload.model_dump()
        data["api_key"] = data.get("api_key") or ""
        return JSONResponse(service.save_settings(data))

    @app.post("/api/settings/test")
    def test_settings(payload: SettingsTestPayload, request: Request) -> Any:
        check_origin(request)
        data = {k: v for k, v in payload.model_dump().items() if v is not None}
        return JSONResponse(service.test_settings(data or None))

    @app.get("/api/page")
    def page(doc: str, page: int, quote: str = "") -> Any:
        try:
            return service.page_context(doc, page, quote)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/enhance")
    def enhance(payload: EnhanceRequest, request: Request) -> Any:
        check_origin(request)
        try:
            return service.enhance(payload.draft)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            event = _error_event(exc)
            raise HTTPException(status_code=502, detail=event["message"]) from exc

    @app.post("/api/ask")
    def ask(payload: AskRequest, request: Request) -> Any:
        check_origin(request)
        question = payload.question.strip()
        if not question:
            raise HTTPException(status_code=422, detail="问题不能为空")
        turn_id = uuid.uuid4().hex[:12]
        cancel_event = threading.Event()
        events: queue.Queue[dict[str, Any]] = queue.Queue()

        def on_phase(phase: str, detail: str = "") -> None:
            events.put({"type": "phase", "phase": str(phase), "detail": str(detail or "")})

        def work() -> None:
            service.register_turn(turn_id, cancel_event)
            try:
                result = service.ask(
                    question,
                    on_phase=on_phase,
                    cancel_event=cancel_event,
                    turn_id=turn_id,
                )
                events.put({"type": "result", "result": result})
            except QuestionCancelled:
                events.put({"type": "cancelled"})
            except Exception as exc:  # noqa: BLE001
                events.put(_error_event(exc))
            finally:
                service.end_turn(turn_id)

        async def generate() -> Any:
            seq = 0
            terminal = False
            worker = threading.Thread(target=work, daemon=True)
            worker.start()
            try:
                while True:
                    try:
                        event = await asyncio.to_thread(events.get, timeout=0.25)
                    except queue.Empty:
                        if await request.is_disconnected():
                            cancel_event.set()
                            break
                        continue
                    seq += 1
                    if event.get("type") in ("result", "error", "cancelled"):
                        terminal = True
                    yield _sse({"turn_id": turn_id, "seq": seq, **event})
                    if terminal:
                        break
            finally:
                if not terminal:
                    cancel_event.set()

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/ask/{turn_id}/cancel")
    def cancel_ask(turn_id: str, request: Request) -> Any:
        check_origin(request)
        cancelled = service.cancel_turn(turn_id)
        return {"ok": cancelled, "cancelled": cancelled}

    if WEB_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    return app


def main(argv: list[str] | None = None) -> int:
    if not HAS_WEB_DEPS:
        print("需要安装 Web 依赖：pip install -r requirements-web.txt", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(description="芯典 · 外部浏览器阅读台")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认仅本机）")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--index", default=str(DEFAULT_INDEX_DIR))
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--max-tokens", type=int, default=4096)
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args(argv)
    service = build_default_service(index_path=args.index, k=args.k, max_tokens=args.max_tokens)
    app = create_app(service, allowed_hosts=[args.host])
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}/"
    print(f"芯典已启动：{url}")
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print("警告：当前监听非本机地址且没有鉴权，请勿暴露到公网。", file=sys.stderr)
    if not args.no_browser:
        threading.Timer(0.9, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
