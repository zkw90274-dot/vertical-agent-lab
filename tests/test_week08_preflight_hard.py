"""Offline tests for the Week 8 hard case set and its preflight."""

from week07.diagnose import load_cases
from week08.preflight_hard import (
    DEFAULT_CASES,
    check_discriminator,
    check_mix,
    check_unique_ids,
    check_why_insufficient,
    render,
    run_preflight,
)


def test_hard_set_loads():
    cases = load_cases(DEFAULT_CASES)
    assert len(cases) == 20
    assert sum(1 for case in cases if case.get("should_refuse")) == 6
    assert len({case["id"] for case in cases}) == 20


def test_hard_preflight_passes():
    checks, meta = run_preflight()
    assert checks
    assert all(check.passed for check in checks)
    assert all(item.passed for item in meta)


def test_discriminator_required():
    assert not check_discriminator({"id": "x"}).passed
    assert check_discriminator(
        {"id": "x", "discriminator": "CNT moves, so the clock is alive"}
    ).passed


def test_refusal_reason_required():
    assert not check_why_insufficient({"id": "x"}).passed
    assert check_why_insufficient(
        {"id": "x", "why_insufficient": "two causes look identical"}
    ).passed


def test_mix_and_unique_ids():
    cases = [
        {"id": "a", "root_cause": "a", "expected_keywords": []},
        {"id": "a", "root_cause": "b", "expected_keywords": []},
    ]
    assert not check_unique_ids(cases).passed
    assert not check_mix(cases).passed


def test_render_contains_sections():
    checks, meta = run_preflight()
    report = render(checks, meta)
    assert "# Week 8 难例集预检报告" in report
    assert "不能证明" in report
    assert "判别证据" in report
