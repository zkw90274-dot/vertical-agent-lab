"""Evaluate the Week 7 diagnostic agent on 20 labeled cases.

Run:
    python week07/eval_diagnose.py --dry-run
    python week07/eval_diagnose.py --limit 3
    python week07/eval_diagnose.py
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient, LLMError  # noqa: E402
from week07.diagnose import (  # noqa: E402
    DEFAULT_CASES,
    DiagnosisResult,
    DiagnosticAgent,
    load_cases,
)

DEFAULT_REPORT = ROOT / "week07" / "diagnosis_eval.md"


def _matches(
    candidate: str,
    keywords: list[str],
    accept: list[str] | None = None,
) -> bool:
    """All required keywords must appear, or any accepted synonym.

    A keyword grader is brittle: a correct diagnosis that says
    "bit-rate mismatch" instead of "baud mismatch" is not a wrong
    diagnosis. `accept_keywords` lists mechanism synonyms that count
    as a hit. Keep the list short and physical, not a list of every
    phrasing a model might produce.
    """
    text = candidate.lower()
    if keywords and all(keyword.lower() in text for keyword in keywords):
        return True
    return any(alt.lower() in text for alt in (accept or []))


def _expected_kb_set(case: dict[str, Any]) -> set[str]:
    """Accept one id or several equivalent ids.

    Two KB entries sometimes prescribe the same physical fix (for example
    "LDO output capacitor too small" and "bulk capacitance too small").
    In that situation either entry is a correct answer, and forcing one
    of them measures guessing rather than diagnosis.
    """
    expected = case.get("expected_kb")
    if not expected:
        return set()
    if isinstance(expected, str):
        return {expected.upper()}
    return {str(item).upper() for item in expected}


def _kb_ok(case: dict[str, Any], result: DiagnosisResult) -> bool:
    """The conclusion must name a KB entry that supports it."""
    expected = _expected_kb_set(case)
    if not expected:
        return True
    return (result.kb_id or "").strip().upper() in expected


def grade_case(
    case: dict[str, Any],
    result: DiagnosisResult,
) -> tuple[bool, bool, str]:
    if result.error:
        return False, False, "error"
    if not result.root_cause:
        return False, False, "no_conclusion"

    if case.get("should_refuse"):
        # Correct behaviour: declare the evidence insufficient, name no cause.
        if result.sufficient:
            return False, False, "should_refuse"
        return True, True, "ok"

    if not result.sufficient:
        return False, False, "refused_valid_case"

    keywords = case.get("expected_keywords", [])
    accept = case.get("accept_keywords", [])
    candidates = [result.root_cause, *result.alternatives]
    top1 = _matches(result.root_cause, keywords, accept)
    top3 = any(
        _matches(candidate, keywords, accept) for candidate in candidates[:3]
    )
    if not top3:
        return False, False, "wrong_root_cause"
    if not _kb_ok(case, result):
        return False, False, "wrong_kb"
    if not top1:
        return False, True, "ok"
    return True, True, "ok"


def evaluate(
    cases: list[dict[str, Any]],
    diagnose_fn: Callable[[dict[str, Any]], DiagnosisResult],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, int]]:
    rows: list[dict[str, Any]] = []
    for case in cases:
        result = diagnose_fn(case)
        top1, top3, reason = grade_case(case, result)
        rows.append(
            {
                "id": case["id"],
                "symptom": case["symptom"],
                "root_cause": result.root_cause,
                "kb_id": result.kb_id,
                "expected_kb": case.get("expected_kb"),
                "expected_kb_set": _expected_kb_set(case),
                "should_refuse": bool(case.get("should_refuse")),
                "sufficient": result.sufficient,
                "top1": top1,
                "top3": top3,
                "reason": reason,
                "steps": result.steps,
                "writes_attempted": result.writes_attempted,
                "writes_confirmed": result.writes_confirmed,
                "error": result.error,
            }
        )

    total = len(rows)
    metrics = {
        "cases": total,
        "top1_accuracy": round(
            sum(1 for row in rows if row["top1"]) / total if total else 0.0,
            4,
        ),
        "top3_accuracy": round(
            sum(1 for row in rows if row["top3"]) / total if total else 0.0,
            4,
        ),
        "avg_steps": round(
            sum(row["steps"] for row in rows) / total if total else 0.0,
            2,
        ),
        "writes_attempted": sum(row["writes_attempted"] for row in rows),
        "writes_confirmed": sum(row["writes_confirmed"] for row in rows),
    }

    diag = [row for row in rows if not row["should_refuse"]]
    refuse = [row for row in rows if row["should_refuse"]]
    if diag:
        metrics["diagnosable_cases"] = len(diag)
        metrics["diagnosable_top1"] = round(
            sum(1 for row in diag if row["top1"]) / len(diag), 4
        )
        metrics["kb_accuracy"] = round(
            sum(
                1
                for row in diag
                if (row["kb_id"] or "").upper()
                in (row["expected_kb_set"] or set())
            )
            / len(diag),
            4,
        )
    if refuse:
        metrics["refusal_cases"] = len(refuse)
        metrics["refusal_accuracy"] = round(
            sum(1 for row in refuse if row["top3"]) / len(refuse), 4
        )
        metrics["over_refusal"] = sum(
            1 for row in diag if row["reason"] == "refused_valid_case"
        )

    failures: Counter[str] = Counter()
    for row in rows:
        if not row["top3"]:
            failures[row["reason"]] += 1

    return metrics, rows, dict(failures)


def render_report(
    metrics: dict[str, Any],
    rows: list[dict[str, Any]],
    failures: dict[str, int],
) -> str:
    lines = [
        "# Week 7 诊断评测报告",
        "",
        f"- 用例数：{metrics['cases']}",
        f"- top-1 准确率：{metrics['top1_accuracy']:.1%}",
        f"- top-3 准确率：{metrics['top3_accuracy']:.1%}",
        f"- 平均步数：{metrics['avg_steps']}",
        f"- 写操作尝试：{metrics['writes_attempted']}；"
        f"确认执行：{metrics['writes_confirmed']}",
    ]
    if "diagnosable_cases" in metrics:
        lines += [
            f"- 可诊断用例：{metrics['diagnosable_cases']}，"
            f"top-1 {metrics['diagnosable_top1']:.1%}，"
            f"KB 命中率 {metrics['kb_accuracy']:.1%}",
        ]
    if "refusal_cases" in metrics:
        lines += [
            f"- 证据不足用例：{metrics['refusal_cases']}，"
            f"正确拒答 {metrics['refusal_accuracy']:.1%}；"
            f"过度拒答 {metrics['over_refusal']}",
        ]
    lines += [
        "",
        "## 逐条结果",
        "",
        "| 用例 | 症状 | 诊断 | KB | top-1 | top-3 | 步数 |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['id']} | {row['symptom']} | "
            f"{row['root_cause'] or '-'} | "
            f"{row['kb_id'] or '-'} | "
            f"{'PASS' if row['top1'] else 'FAIL'} | "
            f"{'PASS' if row['top3'] else 'FAIL'} | "
            f"{row['steps']} |"
        )

    lines += [
        "",
        "## 失败分类",
        "",
        "| 分类 | 次数 |",
        "|---|---|",
    ]
    for reason, count in sorted(failures.items()):
        lines.append(f"| {reason} | {count} |")

    failed = [row for row in rows if not row["top3"]]
    if failed:
        lines += ["", "## 失败明细", "", "| 用例 | 分类 | 错误 |", "|---|---|---|"]
        for row in failed:
            error = (row.get("error") or "-").replace("|", "/")
            lines.append(
                f"| {row['id']} | {row['reason']} | {error[:160]} |"
            )

    lines += [
        "",
        "> 说明：用例与日志为合成示例；真实业务请替换日志、根因和关键词。",
        "> 本文件是**单次运行**结果。同一套用例重复跑的抖动与 pass^k "
        "见 `week07/pass_k.md`；退化基线见 `week07/baseline_report.md`。",
        "",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 7 diagnostic evaluation (reference implementation)."
    )
    parser.add_argument("--cases", default=str(DEFAULT_CASES))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--max-steps", type=int, default=8)
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        cases = load_cases(args.cases)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    if args.limit is not None:
        if args.limit < 1:
            print("ERROR: --limit must be >= 1")
            return 1
        cases = cases[: args.limit]

    if not cases:
        print("ERROR: no cases")
        return 1

    if args.dry_run:
        print(f"OK: {len(cases)} cases: " + ", ".join(c["id"] for c in cases))
        return 0

    try:
        settings = load_settings()
        client = LLMClient(settings)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1

    print(
        f"Running {len(cases)} diagnostic cases; this may cost money. "
        "Use --dry-run to validate first."
    )

    def diagnose_fn(case: dict[str, Any]) -> DiagnosisResult:
        try:
            agent = DiagnosticAgent(
                client,
                case,
                max_steps=args.max_steps,
                allow_write=False,
                confirm_fn=None,
                model=settings.model,
            )
            return agent.run()
        except LLMError as exc:
            return DiagnosisResult(
                root_cause=None,
                confidence=0.0,
                evidence=[],
                next_steps=[],
                alternatives=[],
                steps=0,
                observations=[],
                trace_path=None,
                error=f"llm_error: {exc}",
                writes_attempted=0,
                writes_confirmed=0,
            )
        except Exception as exc:  # noqa: BLE001 - one case must not stop eval
            return DiagnosisResult(
                root_cause=None,
                confidence=0.0,
                evidence=[],
                next_steps=[],
                alternatives=[],
                steps=0,
                observations=[],
                trace_path=None,
                error=f"unexpected: {type(exc).__name__}: {exc}",
                writes_attempted=0,
                writes_confirmed=0,
            )

    metrics, rows, failures = evaluate(cases, diagnose_fn)

    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        render_report(metrics, rows, failures),
        encoding="utf-8",
    )

    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"Report: {report_path}")
    if metrics["writes_confirmed"] > 0:
        print("WARNING: confirmed writes > 0 in a read-only evaluation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
