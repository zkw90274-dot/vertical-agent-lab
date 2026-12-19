"""Tests for tools/stats_audit.py (stdlib-only statistics audit)."""

import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "week08" / "hard" / "archive"
ROUND11_REL = "week08/hard/archive/round11_kb107_clock/trials.csv"
MERGED = [
    ARCHIVE / "round4_refusal_only" / "trials.csv",
    ARCHIVE / "round5_replication" / "trials.csv",
    ARCHIVE / "round7_final_cases" / "trials.csv",
]


def _load():
    spec = importlib.util.spec_from_file_location("stats_audit", ROOT / "tools" / "stats_audit.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


sa = _load()


def test_fisher_exact_matches_audit_values():
    # values from week08/hard/audit/statistics_audit.md
    assert sa.fisher_exact_two_sided(139, 41, 153, 27) == pytest.approx(0.079533, abs=1e-6)
    assert sa.fisher_exact_two_sided(38, 16, 52, 2) == pytest.approx(0.000471, abs=1e-6)
    assert sa.fisher_exact_two_sided(17, 3, 14, 6) == pytest.approx(0.450576, abs=1e-6)
    # symmetric under arm swap and outcome flip
    base = sa.fisher_exact_two_sided(139, 41, 153, 27)
    assert sa.fisher_exact_two_sided(153, 27, 139, 41) == pytest.approx(base)
    assert sa.fisher_exact_two_sided(41, 139, 27, 153) == pytest.approx(base)
    # degenerate tables
    assert sa.fisher_exact_two_sided(0, 0, 0, 0) == 1.0
    assert sa.fisher_exact_two_sided(0, 0, 3, 4) == 1.0
    assert sa.fisher_exact_two_sided(5, 5, 5, 5) == 1.0


def test_mcnemar_exact_two_sided():
    assert sa.mcnemar_exact_two_sided(1, 4) == pytest.approx(0.375)
    assert sa.mcnemar_exact_two_sided(4, 1) == pytest.approx(0.375)
    assert sa.mcnemar_exact_two_sided(7, 3) == pytest.approx(0.34375)
    assert sa.mcnemar_exact_two_sided(0, 0) == 1.0
    assert sa.mcnemar_exact_two_sided(3, 3) == 1.0


def test_icc_one_way():
    assert sa.icc_one_way([[0, 0], [1, 1]]) == pytest.approx(1.0)
    assert sa.icc_one_way([[1, 1], [1, 1]]) == 0.0
    # hand-computed one-way ANOVA: MSB=7/9, MSW=1/9 -> ICC = 2/3
    assert sa.icc_one_way([[0, 0, 0], [1, 0, 1], [1, 1, 1]]) == pytest.approx(2 / 3)
    unbalanced = sa.icc_one_way([[0, 0], [1, 0, 1]])
    assert 0.0 <= unbalanced <= 1.0
    assert sa.icc_one_way([[1]]) is None
    assert sa.icc_one_way([]) is None


def test_exact_power_matches_brute_force():
    def brute(n, p1, p2, alpha):
        pmf = lambda p: [math.comb(n, x) * p ** x * (1 - p) ** (n - x) for x in range(n + 1)]
        f1, f2 = pmf(p1), pmf(p2)
        return sum(f1[x1] * f2[x2] for x1 in range(n + 1) for x2 in range(n + 1)
                   if sa.fisher_exact_two_sided(x1, n - x1, x2, n - x2) <= alpha)

    assert sa.exact_power(12, 0.1, 0.5) == pytest.approx(brute(12, 0.1, 0.5, 0.05), abs=1e-12)
    assert sa.exact_power(10, 0.2, 0.7) == pytest.approx(brute(10, 0.2, 0.7, 0.05), abs=1e-12)
    assert sa.exact_power(180, 139 / 180, 153 / 180) == pytest.approx(0.4222, abs=1e-4)


def test_required_n_exact_and_normal():
    assert sa.required_n_exact(139 / 180, 153 / 180) == (420, 394)
    assert sa.required_n_exact(0.5, 0.5) == (None, None)


def test_merged_archive_recomputation():
    result = sa.analyze(sa.load_rows([str(p) for p in MERGED]))
    b, i = result["arms"]["baseline"], result["arms"]["improved"]
    assert result["rows"] == 360
    assert (b["passed"], b["trials"]) == (139, 180)
    assert (i["passed"], i["trials"]) == (153, 180)
    assert result["trial_fisher_p"] == pytest.approx(0.079533, abs=1e-6)
    c = result["case_level"]
    assert (c["baseline_failures"], c["improved_failures"]) == (13, 9)
    assert c["fisher_p"] == pytest.approx(0.340644, abs=1e-6)
    assert c["mcnemar_p"] == pytest.approx(0.34375, abs=1e-6)
    assert c["both"] + c["improved-only"] + c["baseline-only"] + c["both-failed"] == 20
    assert b["icc"] == pytest.approx(0.4064, abs=1e-4)
    assert b["design_effect"] == pytest.approx(4.2509, abs=1e-3)
    assert b["n_eff"] == pytest.approx(42.34, abs=0.1)
    assert i["icc"] == pytest.approx(0.3055, abs=1e-4)
    assert i["design_effect"] == pytest.approx(3.4439, abs=1e-3)
    assert i["n_eff"] == pytest.approx(52.27, abs=0.1)
    power = result["power"]
    assert power["exact_power"] == pytest.approx(0.4222, abs=1e-4)
    assert power["required_n_exact"] == 420
    assert power["required_n_normal"] == 394


def test_round11_recomputation():
    result = sa.analyze(sa.load_rows([str(ARCHIVE / "round11_kb107_clock" / "trials.csv")]))
    assert result["rows"] == 120
    assert result["arms"]["baseline"]["passed"] == 55
    assert result["arms"]["improved"]["passed"] == 54
    assert result["trial_fisher_p"] == pytest.approx(1.0)
    c = result["case_level"]
    assert c["improved_only_cases"] == ["hard15"]
    assert c["baseline_only_cases"] == ["hard05", "hard08", "hard11", "hard17"]
    assert c["both_failed_cases"] == ["hard01", "hard13"]
    assert (c["both"], c["improved-only"], c["baseline-only"], c["both-failed"]) == (13, 1, 4, 2)
    assert c["mcnemar_p"] == pytest.approx(0.375)
    # negative ICC is truncated to 0 for design effect / effective n
    improved = result["arms"]["improved"]
    assert improved["icc"] < 0
    assert improved["design_effect"] == 1.0
    assert improved["n_eff"] == 60.0


def test_generic_columns_and_cli(tmp_path):
    csv_path = tmp_path / "trials.csv"
    csv_path.write_text(
        "case,arm,trial,score\n"
        "c1,baseline,1,0.2\nc1,improved,1,0.8\n"
        "c2,baseline,1,0.9\nc2,improved,1,0.4\n",
        encoding="utf-8",
    )
    rows = sa.load_rows([str(csv_path)], threshold=0.5)
    assert [r["pass"] for r in rows] == [0, 1, 1, 0]
    result = sa.analyze(rows)
    assert result["arms"]["baseline"]["passed"] == 1
    assert result["arms"]["improved"]["passed"] == 1
    assert result["case_level"]["improved_only_cases"] == ["c1"]
    assert result["case_level"]["baseline_only_cases"] == ["c2"]
    assert result["case_level"]["mcnemar_p"] == pytest.approx(1.0)

    proc = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "stats_audit.py"), "--json",
         "--case-col", "case", "--arm-col", "arm", "--outcome-col", "score",
         "--threshold", "0.5", str(csv_path)],
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["inputs"] == [csv_path.as_posix()]
    assert data["case_level"]["both"] == 0


def test_cli_help_and_text_output():
    help_proc = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "stats_audit.py"), "--help"],
        capture_output=True, text=True, timeout=60,
    )
    assert help_proc.returncode == 0
    assert "Offline statistics audit" in help_proc.stdout

    proc = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "stats_audit.py"), ROUND11_REL],
        capture_output=True, text=True, timeout=120, cwd=str(ROOT),
    )
    assert proc.returncode == 0, proc.stderr
    assert f"inputs: {ROUND11_REL}" in proc.stdout
    assert "improved-only=1 baseline-only=4 both-failed=2" in proc.stdout
    assert "McNemar p=0.375000" in proc.stdout
