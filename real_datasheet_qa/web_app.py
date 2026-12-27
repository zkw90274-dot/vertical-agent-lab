"""Browser UI for the N1 real-datasheet QA agent.

The primary interface no longer depends on Tern: this module serves a local
single-page app over FastAPI and exposes the agent's inputs/outputs as a
small HTTP API. Tern's console (``tern_app.py``) stays available as a
fallback and shares the same history file format.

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
import json
import queue
import sys
import threading
import time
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

from real_datasheet_qa import tern_app  # noqa: E402
from real_datasheet_qa.ask import answer_question  # noqa: E402
from real_datasheet_qa.common import DEFAULT_INDEX_DIR  # noqa: E402
from real_datasheet_qa.retriever import DatasheetRetriever  # noqa: E402
from shared.config import load_settings, update_env_file  # noqa: E402
from shared.llm import LLMClient  # noqa: E402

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
DEFAULT_PORT = 8765
MAX_QUESTION_CHARS = 4000
MAX_DRAFT_CHARS = 2000
MAX_HISTORY = tern_app.MAX_HISTORY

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
# History store (same file/schema as Tern, under index/recent_qa/)
# ---------------------------------------------------------------------------


class HistoryStore:
    """Thread-safe recent-QA store compatible with Tern's ``history.json``."""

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
        return clean[: self.limit]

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
            items = items[: self.limit]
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


def validate_settings_update(
    payload: Mapping[str, Any], current_api_key: str = ""
) -> tuple[dict[str, str] | None, dict[str, str]]:
    """Validate a settings form and return env updates plus field errors.

    A blank ``api_key`` keeps the existing key; the caller handles the case
    where no key is configured yet.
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
    form = tern_app.SettingsForm(values)
    updates, errors = form.validate_fields()
    if errors:
        return None, errors
    assert updates is not None
    # A blank key never rewrites the stored key when it already exists.
    if not supplied_key and current_api_key:
        updates.pop("LLM_API_KEY", None)
    return updates, {}


# ---------------------------------------------------------------------------
# Service layer (no FastAPI dependency; easy to unit test offline)
# ---------------------------------------------------------------------------


Runner = Callable[..., dict[str, Any]]
Enhancer = Callable[[str], dict[str, Any]]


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
        questions_path: Path = QUESTIONS_PATH,
        eval_dir: Path = BASE_DIR,
        k: int = 5,
        max_tokens: int = 4096,
    ) -> None:
        self.index_path = Path(index_path)
        self._runner = runner
        self._enhancer = enhancer
        self._retriever = retriever
        self._page_lookup = page_lookup
        self._client_factory = client_factory or (lambda settings: LLMClient(settings))
        self._settings_loader = settings_loader
        self._env_updater = env_updater
        self._gateway_probe = gateway_probe or tern_app.probe_gateway
        self.history = history_store or HistoryStore(history_dir)
        self.questions_path = Path(questions_path)
        self.eval_dir = Path(eval_dir)
        self.k = max(1, int(k))
        self.max_tokens = max(256, int(max_tokens))
        self._client: Any | None = None
        self._lock = threading.Lock()

    # -- lazy dependencies -------------------------------------------------

    def _load_settings(self) -> Any:
        try:
            return self._settings_loader()
        except Exception as exc:  # noqa: BLE001 - surfaced as a safe status
            raise RuntimeError("模型配置不可用，请检查 .env 或到设置页填写连接信息。") from exc

    def _reload_settings(self) -> Any:
        """Re-read .env after a save, overriding values already in os.environ."""
        try:
            return self._settings_loader(override=True)
        except TypeError:
            return self._settings_loader()

    def _get_client(self) -> Any:
        with self._lock:
            if self._client is None:
                settings = self._load_settings()
                if int(getattr(settings, "max_retries", 0)) != 2:
                    settings = replace(settings, max_retries=2)
                self._client = self._client_factory(settings)
            return self._client

    def _get_retriever(self) -> Any:
        if self._retriever is None:
            with self._lock:
                if self._retriever is None:
                    try:
                        self._retriever = DatasheetRetriever(self.index_path)
                    except Exception as exc:  # noqa: BLE001
                        raise RuntimeError(
                            f"索引不可用：{exc.__class__.__name__}: {str(exc)[:120]}"
                        ) from exc
        return self._retriever

    def _real_runner(self, question: str, on_phase: Any = None) -> dict[str, Any]:
        retriever = self._get_retriever()
        client = self._get_client()
        return answer_question(
            question,
            retriever,
            client,
            k=self.k,
            max_tokens=self.max_tokens,
            on_phase=on_phase,
        )

    # -- public API --------------------------------------------------------

    def ask(self, question: str, on_phase: Any = None) -> dict[str, Any]:
        q = str(question or "").strip()
        if not q:
            raise ValueError("问题不能为空")
        if len(q) > MAX_QUESTION_CHARS:
            raise ValueError(f"问题过长（最多 {MAX_QUESTION_CHARS} 字）")
        runner = self._runner or self._real_runner
        result = runner(q, on_phase=on_phase)
        entry = self.history.add(q, result)
        return public_result(q, result, history_id=entry["id"], saved_at=entry["saved_at"])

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
            settings = self._settings_loader()
            model = settings.model
            config_ok = True
        except Exception:  # noqa: BLE001
            model = ""
            config_ok = False
        examples = []
        for qid, qtype, question in tern_app.load_examples(self.questions_path):
            examples.append(
                {
                    "id": qid,
                    "type": qtype,
                    "type_label": tern_app.TYPE_LABELS.get(qtype, qtype),
                    "question": question,
                }
            )
        return {
            "app": "芯典",
            "tagline": "数据手册阅读台",
            "subtitle": "EE-Datasheet-QA Agent",
            "model": model,
            "config_ok": config_ok,
            "index_ready": (self.index_path / "bm25.json").is_file(),
            "index_path_hint": "运行 python real_datasheet_qa/ingest.py --pdf-dir <PDF_DIR> 构建索引",
            "examples": examples,
            "states": tern_app.RESULT_STATE_COPY,
            "phases": [{"key": key, "label": label} for key, label in tern_app.PHASES],
            "phase_busy": tern_app.PHASE_BUSY_COPY,
            "max_question_chars": MAX_QUESTION_CHARS,
            "max_draft_chars": MAX_DRAFT_CHARS,
            "validation_scope": tern_app.VALIDATION_SCOPE_NOTE,
        }

    def eval_overview(self) -> dict[str, Any]:
        overview = tern_app.load_overview(self.eval_dir)
        items = [
            {
                "label": s.label,
                "short": tern_app.short_label(s.label),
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
                for key, label in tern_app.TYPE_ORDER
            ],
        }

    def settings(self) -> dict[str, Any]:
        try:
            return public_settings(self._settings_loader())
        except Exception:  # noqa: BLE001
            return public_settings(None)

    def save_settings(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        current_key = ""
        try:
            current_key = str(self._settings_loader().api_key or "")
        except Exception:  # noqa: BLE001
            current_key = ""
        updates, errors = validate_settings_update(payload, current_key)
        if errors:
            return {"ok": False, "errors": errors}
        assert updates is not None
        try:
            self._env_updater(updates)
            new_settings = self._reload_settings()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "errors": {"_form": f"保存失败：{exc.__class__.__name__}"}}
        with self._lock:
            self._client = None
        return {"ok": True, "errors": {}, "settings": public_settings(new_settings)}

    def test_settings(self, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        current_key = ""
        try:
            current_key = str(self._settings_loader().api_key or "")
        except Exception:  # noqa: BLE001
            current_key = ""
        if payload:
            updates, errors = validate_settings_update(payload, current_key)
            if errors:
                return {"ok": False, "message": "请先修正表单中的错误", "errors": errors}
            assert updates is not None
            if not payload.get("api_key") and current_key:
                # probe needs the real key; validation already checked presence
                updates = {**updates, "LLM_API_KEY": current_key}
        else:
            try:
                settings = self._settings_loader()
            except Exception:  # noqa: BLE001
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

    def history_items(self) -> list[dict[str, Any]]:
        items = []
        for entry in self.history.list():
            enriched = public_result(entry["question"], entry["result"])
            items.append(
                {
                    "id": entry["id"],
                    "saved_at": entry.get("saved_at", ""),
                    "question": entry["question"],
                    "result": enriched,
                }
            )
        return items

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
    state = tern_app.result_state(result)
    meta = tern_app.RESULT_STATE_COPY[state]
    payload = dict(result)
    payload.update(
        {
            "question": question,
            "state": state,
            "state_label": meta["label"],
            "state_head": meta["head"],
            "state_tone": meta["tone"],
            "display_answer": tern_app.display_answer(result),
            "validation_scope": tern_app.VALIDATION_SCOPE_NOTE,
            "export_markdown": tern_app.build_export_markdown(question, result),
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

    class SettingsPayload(BaseModel):
        base_url: str = ""
        model: str = ""
        api_key: str = ""
        input_price: str | float | int = "0"
        output_price: str | float | int = "0"
        timeout_s: str | float | int = "30"

    class SettingsTestPayload(BaseModel):
        base_url: str | None = None
        model: str | None = None
        api_key: str | None = None
        input_price: str | float | int | None = None
        output_price: str | float | int | None = None
        timeout_s: str | float | int | None = None


def _sse(event: Mapping[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def _error_event(exc: Exception) -> dict[str, Any]:
    message = str(exc) or exc.__class__.__name__
    return {
        "type": "error",
        "message": tern_app.error_hint(message),
        "detail": message[:400],
    }


def create_app(service: WebService | None = None) -> Any:
    """Build the FastAPI app around a service instance (injectable in tests)."""
    if not HAS_WEB_DEPS:  # pragma: no cover - optional extra not installed
        raise RuntimeError("需要安装 Web 依赖：pip install -r requirements-web.txt")
    service = service or build_default_service()
    app = FastAPI(title="芯典 · 数据手册阅读台", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service

    def check_origin(request: Request) -> None:
        origin = request.headers.get("origin")
        if not origin:
            return
        host = request.headers.get("host", "")
        if urlparse(origin).netloc != host:
            raise HTTPException(status_code=403, detail="跨站请求被拒绝")

    @app.middleware("http")
    async def no_store(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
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

        def generate() -> Any:
            events: queue.Queue[dict[str, Any]] = queue.Queue()

            def on_phase(phase: str, detail: str = "") -> None:
                events.put({"type": "phase", "phase": str(phase), "detail": str(detail or "")})

            def work() -> None:
                try:
                    result = service.ask(question, on_phase=on_phase)
                    events.put({"type": "result", "result": result})
                except Exception as exc:  # noqa: BLE001
                    events.put(_error_event(exc))

            worker = threading.Thread(target=work, daemon=True)
            worker.start()
            while True:
                event = events.get()
                yield _sse(event)
                if event.get("type") in ("result", "error"):
                    break

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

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
    app = create_app(service)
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
