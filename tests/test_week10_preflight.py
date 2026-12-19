"""Offline tests for the Week 10 preflight (no LLM, no MCP)."""

import week10.preflight as preflight
from week10.pipeline import CONFIGS, PipelineConfig
from week10.preflight import (
    Check,
    _changed,
    check_before_after,
    check_budget,
    check_cache,
    check_metrics_math,
    check_optimization_direction,
    check_question_mix,
    check_retry,
    check_routing,
    check_step_changes,
    main,
    render,
    run_preflight,
)

# baseline -> cache -> cache+route -> +context -> +budget-retry, copied from
# week10.pipeline.CONFIGS so a failure here points at the preflight logic,
# not at the ablation design.
_GOOD_CONFIGS = [
    PipelineConfig(name="baseline"),
    PipelineConfig(name="cache", use_cache=True),
    PipelineConfig(name="cache+route", use_cache=True, route_small_model=True),
    PipelineConfig(
        name="cache+route+context",
        use_cache=True,
        route_small_model=True,
        context_top_k=3,
        context_char_limit=500,
    ),
    PipelineConfig(
        name="cache+route+context+budget-retry",
        use_cache=True,
        route_small_model=True,
        context_top_k=3,
        context_char_limit=500,
        max_budget_usd=0.05,
        max_retries=1,
        max_tool_calls=1,
    ),
]


def test_changed_ignores_name():
    a = PipelineConfig(name="a")
    b = PipelineConfig(name="b")
    assert _changed(a, b) == set()


def test_changed_reports_single_field():
    a = PipelineConfig(name="a")
    b = PipelineConfig(name="a", use_cache=True)
    assert _changed(a, b) == {"use_cache"}


def test_check_step_changes_four_steps():
    checks = check_step_changes()
    assert [check.name for check in checks] == [
        "ablation:baseline->cache",
        "ablation:cache->cache+route",
        "ablation:cache+route->cache+route+context",
        "ablation:cache+route+context->cache+route+context+budget-retry",
    ]
    assert all(check.passed for check in checks)


def test_check_step_changes_detects_extra_change(monkeypatch):
    noisy = list(_GOOD_CONFIGS)
    noisy[1] = PipelineConfig(
        name="cache", use_cache=True, max_retries=3
    )
    monkeypatch.setattr(preflight, "CONFIGS", noisy)

    checks = preflight.check_step_changes()
    assert checks[0].passed is False
    assert "max_retries" in checks[0].detail


def test_check_step_changes_detects_bundled_final_step(monkeypatch):
    """Old `full` bundled 5 variables; the last step must only add budget/retry."""
    noisy = list(_GOOD_CONFIGS)
    noisy[4] = PipelineConfig(
        name="full",
        use_cache=True,
        route_small_model=True,
        context_top_k=4,
        context_char_limit=400,
        max_budget_usd=0.05,
        max_retries=1,
        max_tool_calls=1,
    )
    monkeypatch.setattr(preflight, "CONFIGS", noisy)

    checks = preflight.check_step_changes()
    assert checks[-1].passed is False
    assert "context_top_k" in checks[-1].detail


def test_check_optimization_direction():
    result = check_optimization_direction()
    assert result.passed is True
    assert "budget set" in result.detail


def test_check_optimization_direction_detects_regression(monkeypatch):
    baseline = PipelineConfig(name="baseline")
    worse = PipelineConfig(
        name="full",
        context_top_k=9,
        context_char_limit=4000,
        max_retries=4,
        max_tool_calls=8,
        max_budget_usd=None,
    )
    monkeypatch.setattr(
        preflight, "CONFIGS", [baseline, baseline, baseline, worse]
    )

    result = check_optimization_direction()
    assert result.passed is False
    assert "context_top_k increased" in result.detail
    assert "max_budget_usd not set" in result.detail


def test_check_cache():
    result = check_cache()
    assert result.passed is True
    assert "1 tool call" in result.detail
    assert "50%" in result.detail


def test_check_budget():
    result = check_budget()
    assert result.passed is True
    assert "BUDGET_EXCEEDED" not in result.detail


def test_check_retry():
    result = check_retry()
    assert result.passed is True
    assert "second attempt" in result.detail


def test_check_routing():
    result = check_routing()
    assert result.passed is True
    assert "SMALL" in result.detail and "LARGE" in result.detail


def test_check_metrics_math():
    result = check_metrics_math()
    assert result.passed is True


def test_check_metrics_math_detects_wrong_p95(monkeypatch):
    monkeypatch.setattr(
        preflight,
        "evaluate",
        lambda results: {
            "accuracy": 1.0,
            "avg_cost_usd": 0.002,
            "p95_latency_ms": 999.0,
            "cache_hit_rate": 0.5,
        },
    )
    result = preflight.check_metrics_math()
    assert result.passed is False
    assert "p95" in result.detail


def test_check_metrics_math_detects_bad_ci(monkeypatch):
    monkeypatch.setattr(
        preflight,
        "evaluate",
        lambda results: {
            "accuracy": 1.0,
            "avg_cost_usd": 0.002,
            "avg_latency_ms": 15.0,
            "median_latency_ms": 15.0,
            "latency_ci95_ms": [100.0, 200.0],
            "p95_latency_ms": 20.0,
            "cache_hit_rate": 0.5,
            "cache_hit_avg_tool_latency_ms": 2.0,
            "cache_miss_avg_tool_latency_ms": 1.0,
        },
    )
    result = preflight.check_metrics_math()
    assert result.passed is False
    assert "latency_ci95" in result.detail


def test_check_question_mix():
    result = check_question_mix()
    assert result.passed is True
    assert "simple=10" in result.detail
    assert "complex=2" in result.detail


def test_check_question_mix_detects_all_simple():
    result = check_question_mix(
        [{"id": "q1", "question": "What is the input voltage?"}]
    )
    assert result.passed is False
    assert "complex=0" in result.detail


def test_check_before_after():
    result = check_before_after()
    assert result.passed is True
    assert "signed deltas" in result.detail


def test_check_before_after_detects_positive_delta(monkeypatch):
    monkeypatch.setattr(
        preflight,
        "before_after_rows",
        lambda before, after: [
            {"delta_cost_usd": 0.001, "delta_latency_ms": 10.0}
        ],
    )
    result = check_before_after()
    assert result.passed is False
    assert "delta_cost" in result.detail


def test_run_preflight_all_pass():
    checks, metrics = run_preflight()
    assert metrics["checks"] == 12
    assert metrics["failed"] == 0
    assert metrics["configs"] == [config.name for config in CONFIGS]
    assert all(check.passed for check in checks)


def test_render_report():
    checks = [Check("cache", True, "1 tool call, second hit cache")]
    metrics = {
        "checks": 1,
        "passed": 1,
        "failed": 0,
        "configs": ["baseline", "full"],
    }
    report = render(checks, metrics)
    assert "# Week 10 预检报告" in report
    assert "不是" in report
    assert "不能证明" in report
    assert "bootstrap" in report


def test_main_runs(tmp_path):
    out = tmp_path / "preflight.md"
    assert main(["--report", str(out)]) == 0
    assert out.exists()
    assert "Week 10" in out.read_text(encoding="utf-8")
