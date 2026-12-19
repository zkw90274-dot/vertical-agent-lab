"""Offline tests for the Week 12 preflight (no LLM, no delivery run)."""

from pathlib import Path

import week12.preflight as preflight
from week12.worst_case_drill import DrillResult
from week12.preflight import (
    Check,
    _ignored,
    check_artifact_inventory,
    check_checklist_paths,
    check_drill_coverage,
    check_final_report,
    check_missing_artifact_is_pending,
    check_pending_not_faked,
    check_repo_hygiene,
    check_summary_report_mentions_pending,
    main,
    render,
    run_preflight,
)


def test_ignored_exact_name():
    assert _ignored(".env", ".env\n") is True


def test_ignored_dir_glob():
    assert _ignored("week05/index/chunks.jsonl", "week05/index/*\n") is True


def test_ignored_basename_pattern():
    assert _ignored("logs/week01_calls.jsonl", "*.jsonl\n") is True


def test_ignored_negation_is_skipped():
    # A "!" line must not be treated as an ignore rule.
    assert _ignored(".env.example", "!.env.example\n") is False


def test_ignored_unrelated_file():
    assert _ignored("week12/final_report.md", ".env\nlogs/*\n") is False


def test_check_pending_not_faked():
    result = check_pending_not_faked()
    assert result.passed is True
    assert "fabricated" in result.detail


def test_check_pending_not_faked_detects_number(monkeypatch):
    monkeypatch.setattr(
        preflight,
        "collect",
        lambda root: [
            {"area": "Week 6 QA", "artifact": "x", "value": "78.5%",
             "status": "pending"}
        ],
    )
    result = preflight.check_pending_not_faked()
    assert result.passed is False
    assert "78.5%" in result.detail


def test_check_missing_artifact_is_pending(tmp_path):
    result = check_missing_artifact_is_pending(tmp_path)
    assert result.passed is True
    assert "all pending" in result.detail


def test_check_missing_artifact_detects_fabrication(monkeypatch):
    """A non-empty artifact must still not be reported as pending with a number."""
    def fake_collect(root):
        return [
            {"area": "Week 8 消融", "artifact": "week08/eval_report.md",
             "value": "已生成", "status": "ready"}
        ]

    monkeypatch.setattr(preflight, "collect", fake_collect)
    result = preflight.check_missing_artifact_is_pending(Path("."))
    assert result.passed is False
    assert "non-pending" in result.detail


def test_check_summary_report_mentions_pending():
    result = check_summary_report_mentions_pending()
    assert result.passed is True
    assert "pending item" in result.detail


def test_check_summary_report_hides_pending(monkeypatch):
    monkeypatch.setattr(
        preflight,
        "collect",
        lambda root: [
            {"area": "Week 8 消融", "artifact": "week08/eval_report.md",
             "metric": "完整评测结果", "value": "待真实运行",
             "status": "pending"}
        ],
    )
    monkeypatch.setattr(
        preflight,
        "render_markdown",
        lambda rows: "| 领域 | 指标 |\n|---|---|\n",
    )
    result = preflight.check_summary_report_mentions_pending()
    assert result.passed is False
    assert "hides" in result.detail


def test_check_drill_coverage(tmp_path):
    result = check_drill_coverage(tmp_path)
    assert result.passed is True
    assert "5/5" in result.detail


def test_check_drill_coverage_missing_scenario(monkeypatch):
    monkeypatch.setattr(
        preflight,
        "run_drill",
        lambda tmp: [
            DrillResult(
                name="提示注入", expected="blocked", actual="blocked",
                passed=True,
            )
        ],
    )
    result = preflight.check_drill_coverage(Path("."))
    assert result.passed is False
    assert "missing scenarios" in result.detail


def test_check_final_report():
    result = check_final_report()
    assert result.passed is True
    assert "sections present" in result.detail


def test_check_final_report_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(preflight, "ROOT", tmp_path)
    result = preflight.check_final_report()
    assert result.passed is False
    assert "missing" in result.detail


def test_check_final_report_missing_section(monkeypatch, tmp_path):
    week = tmp_path / "week12"
    week.mkdir()
    (week / "final_report.md").write_text("# 只有标题\n", encoding="utf-8")
    monkeypatch.setattr(preflight, "ROOT", tmp_path)

    result = preflight.check_final_report()
    assert result.passed is False
    assert "missing sections" in result.detail


def test_check_checklist_paths():
    result = check_checklist_paths()
    assert result.passed is True
    assert "referenced paths" in result.detail


def test_check_checklist_paths_missing_file(monkeypatch, tmp_path):
    week = tmp_path / "week12"
    week.mkdir()
    (week / "交付检查清单.md").write_text(
        "- [ ] `week99/not_there.py`\n", encoding="utf-8"
    )
    monkeypatch.setattr(preflight, "ROOT", tmp_path)

    result = preflight.check_checklist_paths()
    assert result.passed is False
    assert "week99/not_there.py" in result.detail


def test_check_repo_hygiene():
    result = check_repo_hygiene()
    assert result.passed is True
    assert "ignored" in result.detail


def test_check_repo_hygiene_flags_unignored_runtime_file(monkeypatch, tmp_path):
    (tmp_path / ".gitignore").write_text(".env\n", encoding="utf-8")
    (tmp_path / ".dockerignore").write_text(".env\nlogs/\nweek05/index/\n",
                                            encoding="utf-8")
    monkeypatch.setattr(preflight, "ROOT", tmp_path)

    result = preflight.check_repo_hygiene()
    assert result.passed is False
    assert "week05/index/chunks.jsonl" in result.detail


def test_check_artifact_inventory():
    result = check_artifact_inventory()
    assert result.passed is True
    assert "offline deliverables" in result.detail


def test_check_artifact_inventory_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(preflight, "ROOT", tmp_path)
    result = preflight.check_artifact_inventory()
    assert result.passed is False
    assert "week12/final_report.md" in result.detail


def test_run_preflight_all_pass():
    checks, metrics = run_preflight()
    assert metrics["checks"] == 8
    assert metrics["failed"] == 0
    assert all(check.passed for check in checks)


def test_render_report():
    checks = [Check("pending-not-faked", True, "no fabricated numbers")]
    metrics = {"checks": 1, "passed": 1, "failed": 0}
    report = render(checks, metrics)
    assert "# Week 12 预检报告" in report
    assert "不是" in report
    assert "不能证明" in report


def test_main_runs(tmp_path):
    out = tmp_path / "preflight.md"
    assert main(["--report", str(out)]) == 0
    assert out.exists()
    assert "Week 12" in out.read_text(encoding="utf-8")
