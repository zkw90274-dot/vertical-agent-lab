"""Offline tests for the Week 7 preflight (no LLM)."""

from week07.preflight import (
    Check,
    check_frames,
    check_kb,
    check_label,
    check_leak,
    check_log,
    check_state_machine,
    load_kb,
    main,
    render,
    run_preflight,
)


def test_load_kb():
    kb = load_kb()
    assert "KB-042" in kb
    assert "keyword" not in kb["KB-042"]  # schema sanity
    assert kb["KB-042"]["title"]


def test_check_label_consistent():
    case = {
        "id": "c1",
        "root_cause": "3.3V rail droop; check LDO",
        "expected_keywords": ["LDO"],
    }
    assert check_label(case).passed is True


def test_check_label_inconsistent():
    case = {
        "id": "c2",
        "root_cause": "timer clock disabled",
        "expected_keywords": ["TIM3", "clock"],
    }
    result = check_label(case)
    assert result.passed is False
    assert "TIM3" in result.detail


def test_check_log_missing(tmp_path, monkeypatch):
    case = {"id": "c3", "log_file": "does_not_exist.log"}
    result = check_log(case)
    assert result.passed is False
    assert "missing" in result.detail


def test_check_log_ok():
    case = {"id": "case01", "log_file": "case01.log"}
    result = check_log(case)
    assert result.passed is True
    assert "lines" in result.detail


def test_check_kb_ranked():
    case = {
        "id": "case01",
        "log_file": "case01.log",
        "symptom": "ERR-042 3.3V rail droop detected",
        "expected_keywords": ["LDO"],
        "expected_kb": "KB-042",
    }
    result = check_kb(case, load_kb())
    assert result.passed is True
    assert "KB-042" in result.detail


def test_check_kb_no_expectation():
    case = {"id": "case14", "log_file": "case14.log", "expected_kb": None}
    result = check_kb(case, load_kb())
    assert result.passed is True
    assert "acceptable" in result.detail


def test_check_frames_not_expected():
    case = {
        "id": "case02",
        "log_file": "case02.log",
        "frame_expected": False,
    }
    result = check_frames(case)
    assert result.passed is True
    assert "n/a" in result.detail


def test_check_frames_expected_ok():
    case = {
        "id": "case04",
        "log_file": "case04.log",
        "frame_expected": True,
    }
    result = check_frames(case)
    assert result.passed is True
    assert "frame(s)" in result.detail


def test_check_state_machine():
    checks = check_state_machine()
    assert len(checks) == 2
    assert all(check.passed for check in checks)


def test_run_preflight_all_pass():
    checks, metrics = run_preflight()
    assert metrics["cases"] == 24
    assert metrics["failed"] == 0
    assert metrics["writes_confirmed"] == 0
    assert all(check.passed for check in checks)


def test_check_leak_detects_keyword_in_log(tmp_path, monkeypatch):
    import week07.preflight as preflight

    (tmp_path / "x.log").write_text(
        "boot ok\nerr: LDO failure\nboot ok\n", encoding="utf-8"
    )
    monkeypatch.setattr(preflight, "DEFAULT_LOG_DIR", tmp_path)
    case = {
        "id": "x",
        "log_file": "x.log",
        "symptom": "resets",
        "expected_keywords": ["LDO"],
    }
    check = preflight.check_leak(case)
    assert check.passed is False
    assert "log" in check.detail


def test_check_leak_detects_keyword_in_symptom(tmp_path, monkeypatch):
    import week07.preflight as preflight

    (tmp_path / "y.log").write_text("boot ok\nerr: 0x04\nboot ok\n", encoding="utf-8")
    monkeypatch.setattr(preflight, "DEFAULT_LOG_DIR", tmp_path)
    case = {
        "id": "y",
        "log_file": "y.log",
        "symptom": "watchdog keeps firing",
        "expected_keywords": ["watchdog"],
    }
    check = preflight.check_leak(case)
    assert check.passed is False
    assert "symptom" in check.detail


def test_check_leak_passes_when_clean(tmp_path, monkeypatch):
    import week07.preflight as preflight

    (tmp_path / "z.log").write_text("boot ok\nerr: 0x04\nboot ok\n", encoding="utf-8")
    monkeypatch.setattr(preflight, "DEFAULT_LOG_DIR", tmp_path)
    case = {
        "id": "z",
        "log_file": "z.log",
        "symptom": "device reboots before main",
        "expected_keywords": ["watchdog"],
    }
    assert preflight.check_leak(case).passed is True


def test_check_label_rejects_refusal_with_keywords():
    case = {
        "id": "r1",
        "should_refuse": True,
        "expected_keywords": ["LDO"],
        "root_cause": "insufficient evidence",
    }
    check = check_label(case)
    assert check.passed is False


def test_check_label_accepts_refusal_without_keywords():
    case = {
        "id": "r2",
        "should_refuse": True,
        "expected_keywords": [],
        "root_cause": "insufficient evidence",
    }
    assert check_label(case).passed is True


def test_render_report():
    checks = [Check("case01", "label", True, "ok")]
    metrics = {
        "cases": 1,
        "checks": 1,
        "passed": 1,
        "failed": 0,
        "by_check": {"label": {"total": 1, "failed": 0}},
        "cases_with_kb": 1,
        "cases_without_kb": 0,
        "writes_confirmed": 0,
    }
    report = render(checks, metrics)
    assert "# Week 7 预检报告" in report
    assert "不能证明" in report


def test_main_runs(tmp_path):
    out = tmp_path / "preflight.md"
    assert main(["--report", str(out)]) == 0
    assert out.exists()
