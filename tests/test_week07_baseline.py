"""Offline tests for the Week 7 baselines and pass^k aggregation (no LLM)."""

from pathlib import Path

from week07 import baseline_diagnose as bl
from week07 import pass_k_report as pk


def test_run_on_real_cases_has_discrimination():
    """The whole point of the rebuilt eval set: echoing the log must fail.

    If copy_log starts passing, a keyword has leaked back into a log.
    """
    from week07.diagnose import load_cases

    result = bl.run(load_cases())
    assert result["copy_log"]["top1"] <= bl.GATE_COPY_LOG_TOP1
    assert result["kb_oracle"]["top1"] >= 0.99
    assert result["gate"]["copy_log_ok"] is True
    assert result["gate"]["oracle_ok"] is True


def test_oracle_kb_handles_list():
    case = {"expected_kb": ["KB-042", "KB-106"]}
    assert bl._oracle_kb(case) == "KB-042"
    assert bl._oracle_kb({"expected_kb": "KB-017"}) == "KB-017"
    assert bl._oracle_kb({}) is None


def test_parse_report_reads_rows(tmp_path):
    report = tmp_path / "r.md"
    report.write_text(
        "| 用例 | 症状 | 诊断 | KB | top-1 | top-3 | 步数 |\n"
        "|---|---|---|---|---|---|---|\n"
        "| case01 | s | d | KB-042 | PASS | PASS | 3 |\n"
        "| case02 | s | d | - | FAIL | FAIL | 4 |\n",
        encoding="utf-8",
    )
    rows = pk.parse_report(report)
    assert rows == {"case01": True, "case02": False}


def test_summarize_detects_flaky_case():
    runs = [
        {"c1": True, "c2": True},
        {"c1": False, "c2": True},
        {"c1": True, "c2": True},
    ]
    summary = pk.summarize(runs)
    assert summary["runs"] == 3
    assert summary["pass_k"] == 0.5          # c2 only
    assert summary["pass_any"] == 1.0
    assert summary["flaky"] == ["c1"]
    assert summary["always_fail"] == []


def test_summarize_all_pass():
    runs = [{"c1": True}, {"c1": True}]
    summary = pk.summarize(runs)
    assert summary["pass_k"] == 1.0
    assert summary["flaky"] == []


def test_render_mentions_flaky(tmp_path):
    runs = [{"c1": True, "c2": True}, {"c1": False, "c2": True}]
    text = pk.render(pk.summarize(runs), ["a.md", "b.md"])
    assert "pass^2" in text
    assert "c1" in text
    assert "抖动用例" in text
