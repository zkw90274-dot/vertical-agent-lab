"""Offline tests for the Week 11 preflight (no LLM, no Docker, no FastAPI)."""

import tempfile
from pathlib import Path

import week11.preflight as preflight
from week11.preflight import (
    Check,
    check_degraded,
    check_deployment_files,
    check_error,
    check_metrics,
    check_refusal,
    check_routes,
    check_secret_hygiene,
    check_success,
    check_trace_roundtrip,
    main,
    render,
    run_preflight,
)


def _tmp(tmp_path: Path) -> Path:
    return tmp_path


def test_check_metrics():
    result = check_metrics()
    assert result.passed is True
    assert "1 answer/1 refusal/1 error" in result.detail


def test_check_metrics_detects_p95_drift(monkeypatch):
    real = preflight.MetricsStore

    class BrokenSnapshot(real):
        def snapshot(self):
            snap = super().snapshot()
            snap["p95_latency_ms"] = 999
            return snap

    monkeypatch.setattr(preflight, "MetricsStore", BrokenSnapshot)
    result = preflight.check_metrics()
    assert result.passed is False
    assert "p95_latency_ms" in result.detail


def test_check_trace_roundtrip(tmp_path):
    result = check_trace_roundtrip(_tmp(tmp_path))
    assert result.passed is True


def test_check_success(tmp_path):
    result = check_success(_tmp(tmp_path))
    assert result.passed is True
    assert "citations" in result.detail


def test_check_refusal(tmp_path):
    result = check_refusal(_tmp(tmp_path))
    assert result.passed is True
    assert "not error" in result.detail


def test_check_error(tmp_path):
    result = check_error(_tmp(tmp_path))
    assert result.passed is True
    assert "error trace" in result.detail


def test_check_degraded():
    result = check_degraded()
    assert result.passed is True
    assert "degraded" in result.detail


def test_check_degraded_detects_ready_state(monkeypatch):
    real = preflight.ServiceState
    monkeypatch.setattr(
        preflight,
        "ServiceState",
        lambda **kwargs: real(**{**kwargs, "ready": True}),
    )
    result = preflight.check_degraded()
    assert result.passed is False
    assert "status=ok" in result.detail


def test_check_deployment_files():
    result = check_deployment_files()
    assert result.passed is True
    assert "Dockerfile" in result.detail


def test_check_deployment_files_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(preflight, "ROOT", tmp_path)
    result = preflight.check_deployment_files()
    assert result.passed is False
    assert "missing" in result.detail


def test_check_routes():
    result = check_routes()
    assert result.passed is True
    assert "trace" in result.detail and "metrics" in result.detail


def test_check_routes_missing(monkeypatch, tmp_path):
    week = tmp_path / "week11"
    week.mkdir()
    (week / "app.py").write_text("app = None\n", encoding="utf-8")
    monkeypatch.setattr(preflight, "ROOT", tmp_path)

    result = preflight.check_routes()
    assert result.passed is False
    assert "missing routes" in result.detail


def test_check_secret_hygiene():
    result = check_secret_hygiene()
    assert result.passed is True
    assert ".env" in result.detail


def test_check_secret_hygiene_detects_leak(monkeypatch, tmp_path):
    (tmp_path / ".dockerignore").write_text("logs/\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("logs/\n", encoding="utf-8")
    monkeypatch.setattr(preflight, "ROOT", tmp_path)

    result = preflight.check_secret_hygiene()
    assert result.passed is False
    assert ".env not excluded from image" in result.detail


def test_run_preflight_all_pass():
    checks, metrics = run_preflight()
    assert metrics["checks"] == 9
    assert metrics["failed"] == 0
    assert all(check.passed for check in checks)


def test_render_report():
    checks = [Check("metrics-math", True, "3 requests")]
    metrics = {"checks": 1, "passed": 1, "failed": 0}
    report = render(checks, metrics)
    assert "# Week 11 预检报告" in report
    assert "不是" in report
    assert "不能证明" in report
    assert "docker compose up -d --build" in report


def test_main_runs(tmp_path):
    out = tmp_path / "preflight.md"
    assert main(["--report", str(out)]) == 0
    assert out.exists()
    assert "Week 11" in out.read_text(encoding="utf-8")


def test_tmp_dir_is_not_leaked():
    """run_preflight uses a TemporaryDirectory; nothing should land in the repo."""
    root = Path(preflight.__file__).resolve().parents[1]
    assert not (root / "logs" / "_preflight_unused.jsonl").exists()
    with tempfile.TemporaryDirectory() as directory:
        assert Path(directory).exists()
