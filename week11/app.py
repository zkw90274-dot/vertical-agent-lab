"""Week 11 FastAPI adapter.

Run:
    uvicorn week11.app:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from week11.service import (
    ServiceError,
    ServiceState,
    create_default_state,
    health_payload,
    run_request,
)


class RunRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)


def create_app(state: ServiceState | None = None) -> FastAPI:
    service_state = state or create_default_state()
    app = FastAPI(
        title="Vertical Agent Service",
        version="1.0.0",
        description="Week 11 deployment reference: RAG QA with traces and metrics.",
    )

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
    def run(request: RunRequest) -> dict:
        if not service_state.ready:
            raise HTTPException(
                status_code=503,
                detail={
                    "message": service_state.load_error
                    or "service is not ready"
                },
            )
        try:
            return run_request(
                service_state,
                request.question,
                request.top_k,
            )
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
