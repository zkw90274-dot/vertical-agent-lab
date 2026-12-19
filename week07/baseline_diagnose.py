"""Degenerate baselines for the Week 7 eval set.

These run WITHOUT any model. They answer one question: could a fake
"diagnosis" that never reasons still score well? If yes, the eval set
measures copying, not diagnosis.

Baselines:
    copy_log      echo the whole log as the root cause
    symptom_only  echo the symptom field as the root cause
    kb_oracle     emit the expected keyword (upper bound; must be 100%)

Run:
    python week07/baseline_diagnose.py
    python week07/baseline_diagnose.py --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from week07.diagnose import (  # noqa: E402
    DEFAULT_CASES,
    DiagnosisResult,
    load_cases,
)
from week07.eval_diagnose import grade_case  # noqa: E402
from week07.tools import DEFAULT_LOG_DIR  # noqa: E402


def _result(root_cause: str | None, kb_id: str | None = None,
            sufficient: bool = True) -> DiagnosisResult:
    return DiagnosisResult(
        root_cause=root_cause,
        confidence=1.0,
        evidence=["O1"],
        next_steps=[],
        alternatives=[],
        steps=1,
        observations=[],
        trace_path=None,
        error=None,
        writes_attempted=0,
        writes_confirmed=0,
        kb_id=kb_id,
        sufficient=sufficient,
    )


def _oracle_kb(case: dict[str, Any]) -> str | None:
    """A fake diagnosis is handed the right KB id, so any failure is the
    grader's fault, not the baseline's."""
    expected = case.get("expected_kb")
    if isinstance(expected, list):
        return expected[0] if expected else None
    return expected


def copy_log(case: dict[str, Any]) -> DiagnosisResult:
    path = DEFAULT_LOG_DIR / case["log_file"]
    text = path.read_text(encoding="utf-8", errors="ignore")
    return _result(text, kb_id=_oracle_kb(case))


def symptom_only(case: dict[str, Any]) -> DiagnosisResult:
    return _result(case["symptom"], kb_id=_oracle_kb(case))


def kb_oracle(case: dict[str, Any]) -> DiagnosisResult:
    keywords = case.get("expected_keywords") or []
    if not keywords:
        # Refusal cases: the oracle refuses.
        return _result("insufficient evidence", kb_id=None, sufficient=False)
    return _result(" ".join(keywords), kb_id=_oracle_kb(case))


BASELINES = {
    "copy_log": copy_log,
    "symptom_only": symptom_only,
    "kb_oracle": kb_oracle,
}

# A case set is acceptable only if echoing the input scores clearly worse
# than real reasoning. kb_oracle is the sanity check that the labels work.
GATE_COPY_LOG_TOP1 = 0.30


def run(cases: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, fn in BASELINES.items():
        rows = []
        for case in cases:
            top1, top3, reason = grade_case(case, fn(case))
            rows.append(
                {
                    "id": case["id"],
                    "top1": top1,
                    "top3": top3,
                    "reason": reason,
                    "should_refuse": bool(case.get("should_refuse")),
                }
            )
        total = len(rows)
        diag = [r for r in rows if not r["should_refuse"]]
        out[name] = {
            "top1": round(sum(1 for r in rows if r["top1"]) / total, 4),
            "top3": round(sum(1 for r in rows if r["top3"]) / total, 4),
            "diagnosable_top1": (
                round(sum(1 for r in diag if r["top1"]) / len(diag), 4)
                if diag else None
            ),
            "passed_ids": [r["id"] for r in rows if r["top1"]],
        }
    out["gate"] = {
        "copy_log_top1_max": GATE_COPY_LOG_TOP1,
        "copy_log_ok": out["copy_log"]["top1"] <= GATE_COPY_LOG_TOP1,
        "oracle_ok": out["kb_oracle"]["top1"] >= 0.99,
    }
    return out


def render(result: dict[str, Any], cases: int) -> str:
    lines = [
        "# Week 7 退化基线",
        "",
        "> 不调用模型，把假「诊断」直接喂给评分函数。"
        "分数高说明评测集在测「有没有抄到输入」。",
        "",
        f"- 用例数：{cases}",
        "",
        "| 基线 | top-1 | top-3 | 可诊断用例 top-1 |",
        "|---|---|---|---|",
    ]
    for name in BASELINES:
        item = result[name]
        diag = item["diagnosable_top1"]
        lines.append(
            f"| {name} | {item['top1']:.1%} | {item['top3']:.1%} | "
            f"{'-' if diag is None else f'{diag:.1%}'} |"
        )
    gate = result["gate"]
    lines += [
        "",
        "## 验收门",
        "",
        f"- 复印日志 top-1 ≤ {gate['copy_log_top1_max']:.0%}："
        f"{'PASS' if gate['copy_log_ok'] else 'FAIL'}"
        f"（实测 {result['copy_log']['top1']:.1%}）",
        f"- 关键词 oracle top-1 ≥ 99%："
        f"{'PASS' if gate['oracle_ok'] else 'FAIL'}"
        f"（实测 {result['kb_oracle']['top1']:.1%}）",
        "",
    ]
    if result["copy_log"]["passed_ids"]:
        lines.append(
            "复印日志仍能通过的用例："
            + ", ".join(result["copy_log"]["passed_ids"])
        )
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Week 7 degenerate baselines.")
    parser.add_argument("--cases", default=str(DEFAULT_CASES))
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--report",
        default=str(ROOT / "week07" / "baseline_report.md"),
    )
    args = parser.parse_args(argv)

    try:
        cases = load_cases(args.cases)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    result = run(cases)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        text = render(result, len(cases))
        Path(args.report).write_text(text, encoding="utf-8", newline="\n")
        print(text)
    return 0 if result["gate"]["copy_log_ok"] and result["gate"]["oracle_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
