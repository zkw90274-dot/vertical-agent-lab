"""Week 11 service core: metrics, trace store, request handling.

FastAPI is a thin adapter in `week11/app.py`; this module stays testable
without web dependencies.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TRACE_LOG = ROOT / "logs" / "week11_service.jsonl"
DEFAULT_INDEX = ROOT / "week05" / "index"

TRACE_ID_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")
TRACE_SECRET_RE = re.compile(
    r"(?i)(bearer\s+[A-Za-z0-9._\-]{6,}"
    r"|sk-[A-Za-z0-9_\-]{8,}"
    r"|(?:api[_-]?key|token|password|secret)\s*[=:]\s*\S+"
    r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})"
)


def redact_trace_text(text: str) -> str:
    """Redact token-like strings and e-mail addresses before writing a trace."""
    return TRACE_SECRET_RE.sub("[redacted]", text)


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw not in ("0", "false", "no", "off")


class ServiceError(RuntimeError):
    def __init__(self, trace_id: str, message: str) -> None:
        super().__init__(message)
        self.trace_id = trace_id
        self.status_code = 502


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)
    return ordered[index]


class MetricsStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests = 0
        self.errors = 0
        self.refusals = 0
        self.total_cost = 0.0
        self.latencies: list[float] = []

    def record(
        self,
        *,
        ok: bool,
        refused: bool,
        cost_usd: float,
        latency_ms: float,
    ) -> None:
        with self._lock:
            self.requests += 1
            if not ok:
                self.errors += 1
            elif refused:
                self.refusals += 1
            self.total_cost += max(0.0, cost_usd)
            self.latencies.append(max(0.0, latency_ms))

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            requests = self.requests
            errors = self.errors
            refusals = self.refusals
            total_cost = self.total_cost
            latencies = list(self.latencies)

        answered = max(0, requests - errors - refusals)
        return {
            "requests": requests,
            "answered": answered,
            "errors": errors,
            "refusals": refusals,
            "success_rate": round(
                answered / requests if requests else 0.0, 4
            ),
            "error_rate": round(
                errors / requests if requests else 0.0, 4
            ),
            "refusal_rate": round(
                refusals / requests if requests else 0.0, 4
            ),
            "avg_cost_usd": round(
                total_cost / requests if requests else 0.0, 8
            ),
            "p95_latency_ms": round(_p95(latencies), 1),
        }


class TraceStore:
    """Append-only JSONL trace store with optional redaction and retention."""

    REDACTED_FIELDS = ("question", "answer", "error", "message")

    def __init__(
        self,
        path: str | Path = DEFAULT_TRACE_LOG,
        *,
        max_records: int = 200,
        redact: bool = True,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.max_records = max(0, int(max_records))
        self.redact = bool(redact)
        self._lock = threading.Lock()

    def _prepare(self, record: dict[str, Any]) -> dict[str, Any]:
        if not self.redact:
            return dict(record)
        prepared = dict(record)
        for key in self.REDACTED_FIELDS:
            value = prepared.get(key)
            if isinstance(value, str):
                prepared[key] = redact_trace_text(value)
        return prepared

    def append(self, record: dict[str, Any]) -> None:
        prepared = self._prepare(record)
        with self._lock:
            lines: list[str] = []
            if self.path.exists():
                lines = [
                    line
                    for line in self.path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
            lines.append(json.dumps(prepared, ensure_ascii=False))
            if self.max_records > 0 and len(lines) > self.max_records:
                lines = lines[-self.max_records :]
            self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def get(self, trace_id: str) -> dict[str, Any] | None:
        with self._lock:
            if not self.path.exists():
                return None
            for line in self.path.read_text(
                encoding="utf-8"
            ).splitlines():
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                if record.get("trace_id") == trace_id:
                    return record
        return None


class FixedWindowRateLimiter:
    """In-memory per-client rate limiter (60 s sliding window)."""

    def __init__(self, limit_per_minute: int, window_s: float = 60.0) -> None:
        self.limit = max(0, int(limit_per_minute))
        self.window_s = window_s
        self._lock = threading.Lock()
        self._events: dict[str, list[float]] = {}

    def allow(self, key: str, now: float | None = None) -> tuple[bool, float]:
        """Return (allowed, retry_after_seconds). limit <= 0 disables limiting."""
        if self.limit <= 0:
            return True, 0.0
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_s
        with self._lock:
            events = [t for t in self._events.get(key, []) if t > cutoff]
            if len(events) >= self.limit:
                self._events[key] = events
                retry_after = max(0.0, events[0] + self.window_s - current)
                return False, retry_after
            events.append(current)
            self._events[key] = events
            return True, 0.0


@dataclass
class ServiceState:
    answer_fn: Callable[[str, int], Any]
    trace_store: TraceStore
    metrics: MetricsStore
    ready: bool = True
    load_error: str | None = None
    started_at: float = field(default_factory=time.time)


def health_payload(state: ServiceState) -> dict[str, Any]:
    return {
        "status": "ok" if state.ready else "degraded",
        "ready": state.ready,
        "error": state.load_error,
        "uptime_seconds": round(time.time() - state.started_at, 1),
        "version": "week11",
    }


def run_request(
    state: ServiceState,
    question: str,
    top_k: int = 5,
    *,
    request_id: str | None = None,
) -> dict[str, Any]:
    if request_id and TRACE_ID_RE.fullmatch(request_id):
        trace_id = request_id
    else:
        trace_id = uuid.uuid4().hex
    started = time.perf_counter()

    try:
        result = state.answer_fn(question, top_k)
    except Exception as exc:  # noqa: BLE001 - service boundary
        latency_ms = (time.perf_counter() - started) * 1000
        state.metrics.record(
            ok=False,
            refused=False,
            cost_usd=0.0,
            latency_ms=latency_ms,
        )
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "trace_id": trace_id,
            "question": question,
            "top_k": top_k,
            "sufficient": False,
            "citation_count": 0,
            "cost_usd": 0.0,
            "latency_ms": round(latency_ms, 1),
            "error": f"{type(exc).__name__}: {exc}",
        }
        state.trace_store.append(record)
        raise ServiceError(trace_id, str(exc)) from exc

    latency_ms = (time.perf_counter() - started) * 1000
    sufficient = bool(getattr(result, "sufficient", False))
    cost_usd = float(getattr(result, "cost_usd", 0.0))
    citations = getattr(result, "citations", []) or []

    state.metrics.record(
        ok=True,
        refused=not sufficient,
        cost_usd=cost_usd,
        latency_ms=latency_ms,
    )
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "trace_id": trace_id,
        "question": question,
        "top_k": top_k,
        "sufficient": sufficient,
        "citation_count": len(citations),
        "cost_usd": round(cost_usd, 8),
        "latency_ms": round(latency_ms, 1),
        "error": None,
    }
    state.trace_store.append(record)

    return {
        "trace_id": trace_id,
        "answer": getattr(result, "answer", ""),
        "sufficient": sufficient,
        "citations": citations,
        "metrics": state.metrics.snapshot(),
    }


def create_default_state() -> ServiceState:
    trace_store = TraceStore(
        DEFAULT_TRACE_LOG,
        max_records=_env_int("WEEK11_TRACE_MAX_RECORDS", 200),
        redact=_env_flag("WEEK11_TRACE_REDACT", True),
    )
    metrics = MetricsStore()

    try:
        from shared.config import load_settings
        from shared.llm import LLMClient
        from week02.structured import CostLog
        from week05.rag import load_index
        from week06.ask import answer_question

        settings = load_settings()
        service_retries = _env_int("WEEK11_LLM_MAX_RETRIES", 2)
        if settings.max_retries != max(0, service_retries):
            settings = replace(settings, max_retries=max(0, service_retries))
        client = LLMClient(settings)
        index = load_index(DEFAULT_INDEX)
        cost_log = CostLog(ROOT / "logs" / "week11_costs.csv")

        def answer(question: str, top_k: int) -> Any:
            return answer_question(
                question,
                index,
                client,
                top_k=top_k,
                model=settings.model,
                cost_log=cost_log,
            )

        return ServiceState(
            answer_fn=answer,
            trace_store=trace_store,
            metrics=metrics,
            ready=True,
        )
    except Exception as exc:  # noqa: BLE001 - degraded startup
        return ServiceState(
            answer_fn=lambda _question, _top_k: (_ for _ in ()).throw(
                RuntimeError("service is not ready")
            ),
            trace_store=trace_store,
            metrics=metrics,
            ready=False,
            load_error=f"{type(exc).__name__}: {exc}",
        )
