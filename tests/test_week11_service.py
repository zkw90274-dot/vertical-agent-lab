"""Offline tests for Week 11 service core, metrics and endpoints."""

import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from week11.metrics_report import (
    load_records,
    main as metrics_main,
    render_report,
    summarize,
)
from week11.service import (
    MetricsStore,
    ServiceError,
    ServiceState,
    TraceStore,
    health_payload,
    run_request,
)

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class FakeAnswer:
    answer: str = "3.5 V to 28 V"
    sufficient: bool = True
    citations: list | None = None
    cost_usd: float = 0.001

    def __post_init__(self):
        if self.citations is None:
            self.citations = [{"doc_id": "tps54331", "page": 1}]


def make_state(tmp_path, answer_fn):
    return ServiceState(
        answer_fn=answer_fn,
        trace_store=TraceStore(tmp_path / "trace.jsonl"),
        metrics=MetricsStore(),
    )


def test_metrics_store():
    metrics = MetricsStore()
    metrics.record(ok=True, refused=False, cost_usd=0.001, latency_ms=10)
    metrics.record(ok=True, refused=True, cost_usd=0.001, latency_ms=20)
    metrics.record(ok=False, refused=False, cost_usd=0.0, latency_ms=30)

    snapshot = metrics.snapshot()

    assert snapshot["requests"] == 3
    assert snapshot["answered"] == 1
    assert snapshot["refusals"] == 1
    assert snapshot["errors"] == 1
    assert snapshot["success_rate"] == 0.3333
    assert snapshot["error_rate"] == 0.3333
    assert snapshot["refusal_rate"] == 0.3333
    assert snapshot["p95_latency_ms"] == 30


def test_trace_store_roundtrip(tmp_path):
    store = TraceStore(tmp_path / "trace.jsonl")
    store.append({"trace_id": "t1", "question": "q"})

    assert store.get("t1")["question"] == "q"
    assert store.get("missing") is None


def test_run_request_success(tmp_path):
    state = make_state(tmp_path, lambda question, top_k: FakeAnswer())

    response = run_request(state, "input voltage?", top_k=3)

    assert response["sufficient"] is True
    assert response["citations"]
    assert state.metrics.snapshot()["answered"] == 1
    assert state.trace_store.get(response["trace_id"])["sufficient"] is True


def test_run_request_refusal(tmp_path):
    state = make_state(
        tmp_path,
        lambda question, top_k: FakeAnswer(
            answer="资料不足",
            sufficient=False,
            citations=[],
            cost_usd=0.0005,
        ),
    )

    response = run_request(state, "price?")

    assert response["sufficient"] is False
    assert state.metrics.snapshot()["refusals"] == 1


def test_run_request_error(tmp_path):
    def fail(question, top_k):
        raise ValueError("boom")

    state = make_state(tmp_path, fail)

    with pytest.raises(ServiceError):
        run_request(state, "q")

    assert state.metrics.snapshot()["errors"] == 1


def test_health_payload():
    ready = ServiceState(
        answer_fn=lambda q, k: FakeAnswer(),
        trace_store=TraceStore(ROOT / "logs" / "unused.jsonl"),
        metrics=MetricsStore(),
        ready=True,
    )
    degraded = ServiceState(
        answer_fn=lambda q, k: FakeAnswer(),
        trace_store=TraceStore(ROOT / "logs" / "unused.jsonl"),
        metrics=MetricsStore(),
        ready=False,
        load_error="missing env",
    )

    assert health_payload(ready)["status"] == "ok"
    assert health_payload(degraded)["status"] == "degraded"
    assert health_payload(degraded)["error"] == "missing env"


def test_metrics_report_summary():
    records = [
        {
            "trace_id": "t1", "sufficient": True, "cost_usd": 0.001,
            "latency_ms": 10, "citation_count": 1, "error": None,
        },
        {
            "trace_id": "t2", "sufficient": False, "cost_usd": 0.001,
            "latency_ms": 20, "citation_count": 0, "error": None,
        },
        {
            "trace_id": "t3", "sufficient": False, "cost_usd": 0.0,
            "latency_ms": 30, "citation_count": 0,
            "error": "LLMError: timeout",
        },
    ]

    summary = summarize(records)
    report = render_report("test.log", summary, records)

    assert summary["requests"] == 3
    assert summary["answered"] == 1
    assert summary["refusals"] == 1
    assert summary["errors"] == 1
    assert "LLMError: timeout" in report
    assert "t1" in report


def test_metrics_report_cli(tmp_path):
    output = tmp_path / "report.md"
    code = metrics_main([
        "--log", str(ROOT / "week11" / "sample_service.log"),
        "--out", str(output),
    ])
    assert code == 0
    assert output.exists()
    assert "Week 11 服务指标报告" in output.read_text(encoding="utf-8")


def test_app_endpoints(tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from week11.app import create_app

    state = make_state(
        tmp_path,
        lambda question, top_k: FakeAnswer(),
    )
    client = TestClient(create_app(state))

    assert client.get("/health").json()["status"] == "ok"

    response = client.post(
        "/run",
        json={"question": "input voltage?", "top_k": 3},
    )
    assert response.status_code == 200
    trace_id = response.json()["trace_id"]

    trace = client.get(f"/trace/{trace_id}")
    assert trace.status_code == 200
    assert trace.json()["trace_id"] == trace_id

    assert client.get("/metrics").json()["requests"] == 1
    assert client.get("/trace/missing").status_code == 404
    assert client.post("/run", json={"question": ""}).status_code == 422


def test_docker_files_exist():
    assert (ROOT / "Dockerfile").exists()
    assert (ROOT / "docker-compose.yml").exists()
    assert (ROOT / "requirements-web.txt").exists()
    assert (ROOT / "week11" / "runbook.md").exists()
