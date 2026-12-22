"""Offline tests for N1 confidence intervals and paired McNemar recomputation."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import stats_intervals as si  # noqa: E402


def test_wilson_interval_reference_values():
    low, high = si.wilson_interval(50, 100)
    assert low == pytest.approx(0.4038, abs=0.001)
    assert high == pytest.approx(0.5962, abs=0.001)
    low0, high0 = si.wilson_interval(0, 10)
    assert low0 == pytest.approx(0.0)
    assert 0.27 < high0 < 0.29
    low1, high1 = si.wilson_interval(10, 10)
    assert high1 == pytest.approx(1.0)
    assert 0.71 < low1 < 0.73
    assert si.wilson_interval(0, 0) == (0.0, 0.0)


def test_exact_mcnemar_values():
    assert si.exact_mcnemar(1, 21) == pytest.approx(1.0967254638671875e-05)
    assert si.exact_mcnemar(5, 5) == 1.0
    assert si.exact_mcnemar(0, 0) == 1.0
    assert si.exact_mcnemar(0, 10) == pytest.approx(2 / 1024)


def test_committed_h6_and_baseline_recompute():
    baseline = si.load_records(si.DEFAULT_BASELINE)
    current = si.load_records(si.DEFAULT_CURRENT)
    assert len(baseline) == 120 and len(current) == 120

    summary = si.summarize(current)
    assert summary["answer_correct"] == 62
    assert summary["answerable"] == 90
    assert summary["over_refusal"] == 19
    assert summary["refusal_correct"] == 30
    assert summary["citation_valid"] == 93
    assert summary["citation_proposed"] == 95
    assert si.summarize(baseline)["answer_correct"] == 42

    paired = si.paired_table(baseline, current, only_answerable=True)
    assert paired["both"] == 41
    assert paired["baseline_only"] == 1
    assert paired["current_only"] == 21
    assert paired["neither"] == 27
    assert paired["discordant"] == 22
    assert paired["p_value"] < 1e-4

    all_paired = si.paired_table(baseline, current, only_answerable=False)
    assert all_paired["discordant"] == paired["discordant"]


def test_cli_writes_report(tmp_path):
    out = tmp_path / "stats.md"
    assert si.main(["--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "Wilson 95% CI" in text
    assert "68.9%" in text and "58.7%" in text
    assert "McNemar" in text
    assert "原始基线" in text or "可答题 90 题" in text
