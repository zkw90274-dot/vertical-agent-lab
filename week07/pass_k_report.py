"""Compare several eval reports and compute per-case agreement.

Reading one report gives pass@1 for one sample. Three reports of the same
case set give pass^3: the share of cases that passed every time. The gap
between "passed at least once" and "passed every time" is the jitter that
a single run hides.

Run:
    python week07/pass_k_report.py week07/eval_runs/run4.md week07/eval_runs/run5.md ...
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROW_RE = re.compile(
    r"^\|\s*(case\d+)\s*\|.*?\|\s*(PASS|FAIL)\s*\|\s*(PASS|FAIL)\s*\|",
)


def parse_report(path: str | Path) -> dict[str, bool]:
    """Return {case_id: top-1 passed} for one report."""
    out: dict[str, bool] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        match = ROW_RE.match(line)
        if match:
            out[match.group(1)] = match.group(2) == "PASS"
    return out


def summarize(runs: list[dict[str, bool]]) -> dict[str, object]:
    cases = sorted(set().union(*runs)) if runs else []
    per_case = {}
    for case in cases:
        results = [run.get(case) for run in runs]
        seen = [r for r in results if r is not None]
        per_case[case] = {
            "runs": seen,
            "pass_all": bool(seen) and all(seen),
            "pass_any": any(seen),
            "rate": round(sum(seen) / len(seen), 3) if seen else 0.0,
        }
    n = len(cases)
    pass_k = sum(1 for c in per_case.values() if c["pass_all"]) / n if n else 0.0
    pass_any = sum(1 for c in per_case.values() if c["pass_any"]) / n if n else 0.0
    return {
        "runs": len(runs),
        "cases": n,
        "pass_k": round(pass_k, 4),
        "pass_any": round(pass_any, 4),
        "flaky": [
            case for case, item in per_case.items()
            if item["pass_any"] and not item["pass_all"]
        ],
        "always_fail": [
            case for case, item in per_case.items() if not item["pass_any"]
        ],
        "per_case": per_case,
    }


def render(summary: dict[str, object], paths: list[str]) -> str:
    k = summary["runs"]
    lines = [
        f"# Week 7 重复运行一致性（pass^{k}）",
        "",
        f"- 运行次数：{k}",
        f"- 用例数：{summary['cases']}",
        f"- **pass^{k}（每次都过）**：{summary['pass_k']:.1%}",
        f"- pass@{k}（至少过一次）：{summary['pass_any']:.1%}",
        "",
        "| 用例 | " + " | ".join(f"run{i + 1}" for i in range(k)) + " | 全过 |",
        "|---|" + "---|" * k + "---|",
    ]
    for case, item in sorted(summary["per_case"].items()):
        cells = []
        for value in item["runs"]:
            cells.append("PASS" if value else "FAIL")
        lines.append(
            f"| {case} | " + " | ".join(cells) + " | "
            f"{'YES' if item['pass_all'] else 'NO'} |"
        )
    lines += [
        "",
        "## 抖动用例",
        "",
        "这些用例在不同次运行里结果不同。单次评测把它们随机算成 PASS 或 FAIL，"
        "所以只报一次运行的准确率会掩盖它们。",
        "",
    ]
    if summary["flaky"]:
        for case in summary["flaky"]:
            item = summary["per_case"][case]
            cells = " ".join("P" if v else "F" for v in item["runs"])
            lines.append(f"- `{case}`：{cells}（{item['rate']:.0%}）")
    else:
        lines.append("- 无（全部用例在每次运行中结果一致）")
    lines.append("")
    if summary["always_fail"]:
        lines += ["## 始终失败", ""]
        lines += [f"- `{case}`" for case in summary["always_fail"]]
        lines.append("")
    lines.append("报告来源：")
    lines += [f"- `{path}`" for path in paths]
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compute pass^k across repeated Week 7 eval runs."
    )
    parser.add_argument("reports", nargs="+")
    parser.add_argument(
        "--out", default=str(Path(__file__).resolve().parent / "pass_k.md")
    )
    args = parser.parse_args(argv)

    runs = [parse_report(path) for path in args.reports]
    if not runs:
        print("ERROR: no reports")
        return 1
    if any(not run for run in runs):
        print("ERROR: a report had no parseable rows")
        return 1

    summary = summarize(runs)
    text = render(summary, args.reports)
    Path(args.out).write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
