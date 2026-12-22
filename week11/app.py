"""Week 11 FastAPI adapter.

Run:
    uvicorn week11.app:app --host 0.0.0.0 --port 8000

Optional hardening (environment variables, see week11/runbook.md):
    WEEK11_API_KEY                 require X-API-Key or Bearer token when set
    WEEK11_RATE_LIMIT_PER_MINUTE   per-client sliding window (default 60; 0 disables)
    WEEK11_MAX_BODY_BYTES          reject larger request bodies (default 16384)
    WEEK11_REQUEST_TIMEOUT_SECONDS soft deadline for /run (default 45; 0 disables)
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import math
import os
import re
import uuid
from dataclasses import dataclass
from functools import partial

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from week11.service import (
    FixedWindowRateLimiter,
    ServiceError,
    ServiceState,
    create_default_state,
    health_payload,
    run_request,
)

REQUEST_ID_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")
PUBLIC_PATHS = frozenset({"/", "/health"})


@dataclass(frozen=True)
class GuardSettings:
    api_key: str | None = None
    rate_limit_per_minute: int = 60
    max_body_bytes: int = 16_384
    request_timeout_s: float = 45.0


def _env_number(name: str, default: float, *, integer: bool = False) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw) if integer else float(raw)
    except ValueError:
        return default


def guard_settings_from_env() -> GuardSettings:
    api_key = os.getenv("WEEK11_API_KEY", "").strip() or None
    return GuardSettings(
        api_key=api_key,
        rate_limit_per_minute=int(
            _env_number("WEEK11_RATE_LIMIT_PER_MINUTE", 60, integer=True)
        ),
        max_body_bytes=int(_env_number("WEEK11_MAX_BODY_BYTES", 16_384, integer=True)),
        request_timeout_s=float(
            _env_number("WEEK11_REQUEST_TIMEOUT_SECONDS", 45.0)
        ),
    )


class RunRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)


def create_app(
    state: ServiceState | None = None,
    *,
    guard: GuardSettings | None = None,
) -> FastAPI:
    service_state = state or create_default_state()
    guard = guard or guard_settings_from_env()
    rate_limiter = FixedWindowRateLimiter(guard.rate_limit_per_minute)
    app = FastAPI(
        title="Vertical Agent Service",
        version="1.0.0",
        description="Week 11 deployment reference: RAG QA with traces and metrics.",
    )

    @app.middleware("http")
    async def hardening_middleware(request: Request, call_next):
        supplied_id = (request.headers.get("X-Request-ID") or "").strip()
        request_id = (
            supplied_id if REQUEST_ID_RE.fullmatch(supplied_id) else uuid.uuid4().hex[:16]
        )
        request.state.request_id = request_id
        path = request.url.path

        if request.method in ("POST", "PUT", "PATCH"):
            raw_length = request.headers.get("content-length", "").strip()
            if raw_length.isdigit() and int(raw_length) > guard.max_body_bytes:
                return JSONResponse(
                    status_code=413,
                    content={
                        "detail": {
                            "message": "request body too large",
                            "limit_bytes": guard.max_body_bytes,
                        }
                    },
                    headers={"X-Request-ID": request_id},
                )

        client_key = request.client.host if request.client else "anonymous"
        if path not in PUBLIC_PATHS:
            if guard.api_key:
                supplied = request.headers.get("X-API-Key", "").strip()
                if not supplied:
                    authorization = request.headers.get("Authorization", "")
                    if authorization.lower().startswith("bearer "):
                        supplied = authorization[7:].strip()
                if not supplied or not hmac.compare_digest(supplied, guard.api_key):
                    return JSONResponse(
                        status_code=401,
                        content={"detail": {"message": "unauthorized"}},
                        headers={
                            "X-Request-ID": request_id,
                            "WWW-Authenticate": "Bearer",
                        },
                    )
                client_key = "key:" + hashlib.sha256(supplied.encode("utf-8")).hexdigest()[:16]

            allowed, retry_after = rate_limiter.allow(client_key)
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content={
                        "detail": {
                            "message": "rate limit exceeded",
                            "retry_after_s": round(retry_after, 2),
                        }
                    },
                    headers={
                        "X-Request-ID": request_id,
                        "Retry-After": str(max(1, math.ceil(retry_after))),
                    },
                )

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    @app.get("/")
    def root() -> dict:
        return {
            "service": "vertical-agent-lab",
            "docs": "/docs",
            "health": "/health",
        }

    @app.get("/health")
    def health() -> dict:
        return health_payload(service_state)

    @app.post("/run")
    async def run(request: RunRequest, http_request: Request) -> dict:
        if not service_state.ready:
            raise HTTPException(
                status_code=503,
                detail={
                    "message": service_state.load_error
                    or "service is not ready"
                },
            )
        request_id = getattr(http_request.state, "request_id", None)
        task = run_in_threadpool(
            partial(
                run_request,
                service_state,
                request.question,
                request.top_k,
                request_id=request_id,
            )
        )
        try:
            if guard.request_timeout_s > 0:
                return await asyncio.wait_for(task, timeout=guard.request_timeout_s)
            return await task
        except asyncio.TimeoutError as exc:
            raise HTTPException(
                status_code=504,
                detail={
                    "trace_id": request_id,
                    "message": (
                        "request timed out after "
                        f"{guard.request_timeout_s:g}s"
                    ),
                },
            ) from exc
        except ServiceError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={
                    "trace_id": exc.trace_id,
                    "message": str(exc),
                },
            ) from exc

    @app.get("/trace/{trace_id}")
    def trace(trace_id: str) -> dict:
        record = service_state.trace_store.get(trace_id)
        if record is None:
            raise HTTPException(status_code=404, detail="trace not found")
        return record

    @app.get("/metrics")
    def metrics() -> dict:
        return service_state.metrics.snapshot()

    return app


app = create_app()
