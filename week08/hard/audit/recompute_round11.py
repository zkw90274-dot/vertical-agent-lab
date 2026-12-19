"""Recompute case-level statistics for Week 8 hard-set round 11 from raw trials.

Usage (from the repository root):
    python week08/hard/audit/recompute_round11.py
    python week08/hard/audit/recompute_round11.py --json

Source: week08/hard/archive/round11_kb107_clock/trials.csv
Only the standard library is used; no network and no LLM calls.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TRIALS = ROOT / "week08" / "hard" / "archive" / "round11_kb107_clock" / "trials.csv"
CONFIGS = ("baseline", "improved")


def _mcnemar_exact_two_sided(a: int, b: int) -> float:
    """Exact two-sided McNemar p-value (binomial test on discordant pairs)."""
    n = a + b
    if n == 0:
        return 1.0
    k = min(a, b)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return min(1.0, 2.0 * tail)


def compute(trials_path: Path = TRIALS) -> dict:
    with trials_path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))

    result: dict = {
        "source": str(trials_path.relative_to(ROOT)).replace("\\", "/"),
        "rows": len(rows),
        "configs": dict(Counter(r["config"] for r in rows)),
        "cases": len({r["case_id"] for r in rows}),
        "infra_errors": sum(1 for r in rows if (r.get("error") or "").strip()),
    }

    metrics = {}
    for metric in ("top1", "top3"):
        failed = {}
        pass_counts = {}
        for cfg in CONFIGS:
            cfg_rows = [r for r in rows if r["config"] == cfg]
            passed = sum(int(float(r[metric])) for r in cfg_rows)
            pass_counts[cfg] = {"passed": passed, "total": len(cfg_rows),
                                "rate": passed / len(cfg_rows) if cfg_rows else 0.0}
            failed[cfg] = {r["case_id"] for r in cfg_rows if int(float(r[metric])) == 0}
        fixed = sorted(failed["baseline"] - failed["improved"])      # baseline failed, improved passed
        broke = sorted(failed["improved"] - failed["baseline"])      # improved failed, baseline passed
        both = sorted(failed["baseline"] & failed["improved"])
        metrics[metric] = {
            "trial_pass": pass_counts,
            "failed_cases": {cfg: sorted(failed[cfg]) for cfg in CONFIGS},
            "failed_case_count": {cfg: len(failed[cfg]) for cfg in CONFIGS},
            "fixed_by_improved": fixed,
            "broken_by_improved": broke,
            "both_failed": both,
            "counts": {"fixed": len(fixed), "broken": len(broke), "both": len(both)},
            "mcnemar_p": _mcnemar_exact_two_sided(len(fixed), len(broke)),
        }
    result["top1"] = metrics["top1"]
    result["top3"] = metrics["top3"]

    steps = {}
    for cfg in CONFIGS:
        vals = [float(r["steps"]) for r in rows if r["config"] == cfg]
        steps[cfg] = sum(vals) / len(vals)
    result["avg_steps"] = steps
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args()

    r = compute()
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0

    t3 = r["top3"]
    print(f"round 11 ({r['source']}): {r['rows']} rows, {r['cases']} cases, "
          f"infra_errors={r['infra_errors']}")
    print(f"  top-1: baseline {r['top1']['trial_pass']['baseline']['passed']}/60, "
          f"improved {r['top1']['trial_pass']['improved']['passed']}/60")
    print(f"  top-3: baseline {t3['trial_pass']['baseline']['passed']}/60, "
          f"improved {t3['trial_pass']['improved']['passed']}/60")
    print(f"  case failed: baseline {t3['failed_case_count']['baseline']} "
          f"({', '.join(t3['failed_cases']['baseline'])}), "
          f"improved {t3['failed_case_count']['improved']} "
          f"({', '.join(t3['failed_cases']['improved'])})")
    print(f"  transitions: fixed {t3['counts']['fixed']} ({', '.join(t3['fixed_by_improved'])}), "
          f"broken {t3['counts']['broken']} ({', '.join(t3['broken_by_improved'])}), "
          f"both {t3['counts']['both']} ({', '.join(t3['both_failed'])})")
    print(f"  McNemar exact two-sided p = {t3['mcnemar_p']:.3f}")
    print(f"  avg steps: baseline {r['avg_steps']['baseline']:.2f}, "
          f"improved {r['avg_steps']['improved']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
