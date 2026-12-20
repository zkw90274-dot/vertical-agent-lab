"""Week 11 preflight: validate service core and deployment config WITHOUT an LLM.

Checks:
1. Metrics math: answered/refused/error accounting, p95.
2. Trace roundtrip by trace_id; missing id returns None.
3. run_request success path records metrics + trace.
4. Refusal path is counted as refusal, not error.
5. Exception path raises ServiceError and records an error trace.
6. Degraded startup: /health reports degraded, and answer_fn refuses.
7. Docker/compose/runbook files exist and are consistent.
8. Required routes are declared in app.py.

FastAPI is optional: route checks fall back to source inspection.

Run:
    python week11/preflight.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from week11.service import (  # noqa: E402
    MetricsStore,
    ServiceError,
    ServiceState,
    TraceStore,
    health_payload,
    run_request,
)

DEFAULT_REPORT = ROOT / "week11" / "preflight.md"


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class FakeAnswer:
    answer: str = "3.5 V to 28 V"
    sufficient: bool = True
    citations: list[dict[str, Any]] | None = None
    cost_usd: float = 0.001

    def __post_init__(self) -> None:
        if self.citations is None:
            self.citations = [{"doc_id": "tps54331", "page": 1}]


def _state(tmp: Path, answer_fn) -> ServiceState:
    return ServiceState(
        answer_fn=answer_fn,
        trace_store=TraceStore(tmp / "trace.jsonl"),
        metrics=MetricsStore(),
    )


def check_metrics() -> Check:
    metrics = MetricsStore()
    metrics.record(ok=True, refused=False, cost_usd=0.001, latency_ms=10)
    metrics.record(ok=True, refused=True, cost_usd=0.001, latency_ms=20)
    metrics.record(ok=False, refused=False, cost_usd=0.0, latency_ms=30)
    snap = metrics.snapshot()

    expected = {
        "requests": 3,
        "answered": 1,
        "refusals": 1,
        "errors": 1,
        "success_rate": 0.3333,
        "error_rate": 0.3333,
        "refusal_rate": 0.3333,
        "p95_latency_ms": 30,
    }
    wrong = {
        key: (snap[key], value)
        for key, value in expected.items()
        if snap[key] != value
    }
    if wrong:
        return Check("metrics-math", False, f"mismatch: {wrong}")
    return Check("metrics-math", True, "3 requests -> 1 answer/1 refusal/1 error")


def check_trace_roundtrip(tmp: Path) -> Check:
    store = TraceStore(tmp / "trace.jsonl")
    store.append({"trace_id": "t1", "question": "q"})
    found = store.get("t1")
    missing = store.get("nope")
    if found != {"trace_id": "t1", "question": "q"}:
        return Check("trace-roundtrip", False, f"got {found}")
    if missing is not None:
        return Check("trace-roundtrip", False, "missing id should be None")
    return Check("trace-roundtrip", True, "read back by trace_id")


def check_success(tmp: Path) -> Check:
    state = _state(tmp, lambda question, top_k: FakeAnswer())
    response = run_request(state, "input voltage?", top_k=3)
    trace = state.trace_store.get(response["trace_id"])
    snap = state.metrics.snapshot()

    problems = []
    if not response["sufficient"]:
        problems.append("not sufficient")
    if not response["citations"]:
        problems.append("no citations")
    if trace is None or trace.get("sufficient") is not True:
        problems.append("trace missing/incorrect")
    if snap["answered"] != 1:
        problems.append(f"answered={snap['answered']}")
    if problems:
        return Check("request-success", False, "; ".join(problems))
    return Check("request-success", True, "answer + citations + trace + metric")


def check_refusal(tmp: Path) -> Check:
    state = _state(
        tmp,
        lambda question, top_k: FakeAnswer(
            answer="资料不足",
            sufficient=False,
            citations=[],
            cost_usd=0.0005,
        ),
    )
    run_request(state, "price?")
    snap = state.metrics.snapshot()
    if snap["refusals"] != 1 or snap["errors"] != 0:
        return Check(
            "request-refusal",
            False,
            f"refusals={snap['refusals']}, errors={snap['errors']}",
        )
    return Check("request-refusal", True, "counted as refusal, not error")


def check_error(tmp: Path) -> Check:
    def fail(question, top_k):
        raise TimeoutError("simulated timeout")

    state = _state(tmp, fail)
    try:
        run_request(state, "q")
        return Check("request-error", False, "no exception raised")
    except ServiceError as exc:
        trace = state.trace_store.get(exc.trace_id)
        snap = state.metrics.snapshot()
        if trace is None or not trace.get("error"):
            return Check("request-error", False, "trace has no error")
        if snap["errors"] != 1:
            return Check("request-error", False, f"errors={snap['errors']}")
        return Check(
            "request-error",
            True,
            "ServiceError + error trace + error metric",
        )


def check_degraded() -> Check:
    state = ServiceState(
        answer_fn=lambda question, top_k: (_ for _ in ()).throw(
            RuntimeError("not ready")
        ),
        trace_store=TraceStore(ROOT / "logs" / "_preflight_unused.jsonl"),
        metrics=MetricsStore(),
        ready=False,
        load_error="missing env",
    )
    payload = health_payload(state)
    problems = []
    if payload["status"] != "degraded":
        problems.append(f"status={payload['status']}")
    if payload["ready"] is not False:
        problems.append("ready should be False")
    if payload["error"] != "missing env":
        problems.append(f"error={payload['error']}")
    if problems:
        return Check("degraded-startup", False, "; ".join(problems))
    return Check("degraded-startup", True, "health reports degraded")


def check_deployment_files() -> Check:
    required = {
        "Dockerfile": ROOT / "Dockerfile",
        "docker-compose.yml": ROOT / "docker-compose.yml",
        ".dockerignore": ROOT / ".dockerignore",
        "requirements-web.txt": ROOT / "requirements-web.txt",
        "runbook": ROOT / "week11" / "runbook.md",
    }
    missing = [name for name, path in required.items() if not path.exists()]
    if missing:
        return Check("deployment-files", False, f"missing {missing}")

    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    problems = []
    # Accept both shell form ("uvicorn week11.app:app ...") and exec form
    # (CMD ["uvicorn", "week11.app:app", ...]).
    has_uvicorn = "uvicorn" in dockerfile
    has_app = "week11.app:app" in dockerfile
    if not (has_uvicorn and has_app):
        problems.append("Dockerfile missing uvicorn entrypoint")
    if "/health" not in dockerfile:
        problems.append("Dockerfile missing healthcheck")
    if "8000:8000" not in compose:
        problems.append("compose missing port mapping")
    if ".env" not in compose:
        problems.append("compose missing env_file")
    if problems:
        return Check("deployment-files", False, "; ".join(problems))
    return Check("deployment-files", True, "Dockerfile/compose/runbook present")


def check_routes() -> Check:
    source = (ROOT / "week11" / "app.py").read_text(encoding="utf-8")
    expected = ["/health", "/run", "/trace/{trace_id}", "/metrics"]
    missing = [route for route in expected if f'"{route}"' not in source]
    if missing:
        return Check("routes", False, f"missing routes {missing}")
    if "status_code=503" not in source:
        return Check("routes", False, "no 503 path for degraded service")
    if "status_code=404" not in source:
        return Check("routes", False, "no 404 path for missing trace")
    return Check("routes", True, "health/run/trace/metrics declared")


def check_secret_hygiene() -> Check:
    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    problems = []
    if ".env" not in dockerignore:
        problems.append(".env not excluded from image")
    if ".env" not in gitignore:
        problems.append(".env not ignored by git")
    if "logs/" not in dockerignore:
        problems.append("logs not excluded from image")
    if problems:
        return Check("secret-hygiene", False, "; ".join(problems))
    return Check("secret-hygiene", True, ".env and logs excluded")


def run_preflight() -> tuple[list[Check], dict[str, Any]]:
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        checks = [
            check_metrics(),
            check_trace_roundtrip(tmp),
            check_success(tmp),
            check_refusal(tmp),
            check_error(tmp),
            check_degraded(),
            check_deployment_files(),
            check_routes(),
            check_secret_hygiene(),
        ]

    metrics = {
        "checks": len(checks),
        "passed": sum(1 for check in checks if check.passed),
        "failed": sum(1 for check in checks if not check.passed),
    }
    return checks, metrics


def render(checks: list[Check], metrics: dict[str, Any]) -> str:
    lines = [
        "# Week 11 预检报告（无 LLM / 无 Docker）",
        "",
        "> 本报告验证服务核心与部署配置，**不是** 真实 HTTP 全链路验证"
        "（Docker / 真实 HTTP 实测记录见 `docs/VERIFICATION.md` §8）。",
        "",
        f"- 检查项：{metrics['checks']}",
        f"- 通过：{metrics['passed']}",
        f"- 失败：{metrics['failed']}",
        "",
        "## 逐项结果",
        "",
        "| 检查 | 结果 | 说明 |",
        "|---|---|---|",
    ]
    for check in checks:
        lines.append(
            f"| {check.name} | {'PASS' if check.passed else 'FAIL'} | "
            f"{check.detail} |"
        )

    lines += [
        "",
        "## 这能证明什么、不能证明什么",
        "",
        "**能证明**：",
        "",
        "- 指标口径正确：已回答/拒答/错误分开计数，P95 计算无误。",
        "- trace 可按 trace_id 回查；错误请求也会留下 error trace。",
        "- 启动降级时 `/health` 返回 degraded，而不是直接崩溃。",
        "- Dockerfile/compose/runbook 存在且关键配置一致。",
        "- `.env` 与 `logs/` 不会进镜像或 Git。",
        "",
        "**不能证明**（本脚本离线运行，不调用 Docker、不启动服务、不发 HTTP 请求）：",
        "",
        "- 容器能否真正启动并通过健康检查（实测见 `docs/VERIFICATION.md` §8）。",
        "- 真实 HTTP 请求的响应与状态码（离线由 `tests/test_week11_service.py` 的 TestClient 覆盖，容器实测见 `docs/VERIFICATION.md` §8）。",
        "- 容器内索引构建、模型连通性、TLS/鉴权。",
        "",
        "## 真实环境补验清单",
        "",
        "> 以下六项已于 2026-12-20 在 Docker Desktop 上完成实测，记录见 `docs/VERIFICATION.md` §8。",
        "",
        "- [x] `docker compose up -d --build`",
        "- [x] `curl /health` 返回 `ok`",
        "- [x] `curl -X POST /run` 返回 citations 与 trace_id",
        "- [x] `curl /trace/{id}` 能回查",
        "- [x] `curl /metrics` 数字增长",
        "- [x] 回滚后重跑以上四层",
        "",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 11 preflight (no LLM, no Docker)."
    )
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    checks, metrics = run_preflight()

    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(render(checks, metrics), encoding="utf-8")

    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"Report: {report}")
    return 0 if metrics["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
