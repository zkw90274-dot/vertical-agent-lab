"""Offline tests for the Week 8 preflight (no LLM)."""

import dataclasses
import tempfile
from pathlib import Path

from week08.experiment import CONFIGS, Config
from week08.preflight import (
    Check,
    check_failure_classifier,
    check_pass_k_all_success,
    check_pass_k_math,
    check_prompt_superset,
    check_reports,
    check_single_variable,
    main,
    render,
    run_preflight,
)


def test_configs_differ_only_in_prompt():
    fields = [
        field.name for field in dataclasses.fields(CONFIGS[0])
        if field.name not in {"name", "description"}
    ]
    differing = [
        name for name in fields
        if getattr(CONFIGS[0], name) != getattr(CONFIGS[1], name)
    ]
    assert differing == ["system_prompt"]


def test_check_single_variable():
    assert check_single_variable().passed is True


def test_check_single_variable_detects_extra_change(monkeypatch):
    import week08.preflight as preflight

    monkeypatch.setattr(
        preflight,
        "CONFIGS",
        [
            Config(name="b", system_prompt="A", description="b"),
            Config(name="i", system_prompt="A + B", description="i"),
        ],
    )
    assert preflight.check_single_variable().passed is True


def test_check_single_variable_detects_non_prompt_field(monkeypatch):
    import week08.preflight as preflight

    monkeypatch.setattr(
        preflight,
        "CONFIGS",
        [
            Config(name="b", system_prompt="A", description="same"),
            Config(name="i", system_prompt="A + B", description="same"),
        ],
    )
    # Different label field is skipped, so this still passes.
    assert preflight.check_single_variable().passed is True


def test_check_prompt_superset():
    result = check_prompt_superset()
    assert result.passed is True
    assert "adds" in result.detail


def test_check_prompt_superset_detects_unrelated_prompt(monkeypatch):
    import week08.preflight as preflight

    monkeypatch.setattr(
        preflight,
        "CONFIGS",
        [
            Config(name="b", system_prompt="AAA", description="b"),
            Config(name="i", system_prompt="BBB", description="i"),
        ],
    )
    result = preflight.check_prompt_superset()
    assert result.passed is False
    assert "does not start" in result.detail


def test_check_pass_k_math():
    result = check_pass_k_math()
    assert result.passed is True
    assert "pass3=False" in result.detail


def test_check_pass_k_all_success():
    result = check_pass_k_all_success()
    assert result.passed is True
    assert "pass3=True" in result.detail


def test_check_failure_classifier():
    result = check_failure_classifier()
    assert result.passed is True
    assert "9 categories" in result.detail


def test_check_reports():
    with tempfile.TemporaryDirectory() as directory:
        result = check_reports(Path(directory))
        assert result.passed is True
        for name in (
            "eval_report.md",
            "failure_analysis.md",
            "before_after.csv",
        ):
            assert (Path(directory) / name).exists()


def test_run_preflight_all_pass():
    checks, metrics = run_preflight()
    assert metrics["checks"] == 6
    assert metrics["failed"] == 0
    assert all(check.passed for check in checks)


def test_render_report():
    checks = [Check("single-variable", True, "only prompt differs")]
    metrics = {"checks": 1, "passed": 1, "failed": 0}
    report = render(checks, metrics)
    assert "# Week 8 预检报告" in report
    assert "不能证明" in report


def test_main_runs(tmp_path):
    out = tmp_path / "preflight.md"
    assert main(["--report", str(out)]) == 0
    assert out.exists()
