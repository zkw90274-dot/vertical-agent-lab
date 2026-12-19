"""Evaluate Week 6 answers on a 50-question set.

Run:
    python week06/eval_qa.py --dry-run
    python week06/eval_qa.py --limit 5
    python week06/eval_qa.py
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
from week02.structured import CostLog  # noqa: E402
from week04.eval import p95  # noqa: E402
from week05.rag import load_index  # noqa: E402
from week06.ask import RAGAnswer, answer_question  # noqa: E402

DEFAULT_INDEX = ROOT / "week05" / "index"
DEFAULT_QUESTIONS = ROOT / "week06" / "qa_questions.jsonl"
DEFAULT_REPORT = ROOT / "week06" / "qa_eval_report.md"
DEFAULT_COST_LOG = ROOT / "logs" / "week06_costs.csv"
VALID_TYPES = {"answerable", "multi_hop", "unanswerable"}


def load_questions(path: str | Path) -> list[dict[str, Any]]:
    question_path = Path(path)
    questions: list[dict[str, Any]] = []
    for line_no, line in enumerate(
        question_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            question = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"{question_path}:{line_no}: invalid JSON: {exc}"
            ) from exc
        for key in ("id", "question", "type", "should_refuse"):
            if key not in question:
                raise ValueError(
                    f"{question_path}:{line_no}: missing {key!r}"
                )
        if question["type"] not in VALID_TYPES:
            raise ValueError(
                f"{question_path}:{line_no}: invalid type "
                f"{question['type']!r}"
            )
        questions.append(question)
    return questions


def grade_answer(
    question: dict[str, Any],
    result: RAGAnswer,
) -> tuple[bool, str]:
    if question.get("should_refuse"):
        if any(
            error.startswith(
                ("llm_error", "unexpected", "structured_output_error")
            )
            for error in result.errors
        ):
            return False, "system_error"
        if not result.sufficient:
            return True, "refused"
        return False, "false_answer"

    if not result.sufficient:
        return False, "over_refusal"
    if result.errors:
        return False, "citation_error"

    answer = result.answer.lower()
    missing_keywords = [
        keyword
        for keyword in question.get("expected_keywords", [])
        if keyword.lower() not in answer
    ]
    if missing_keywords:
        return False, "generation_miss"

    expected_docs = set(question.get("expected_docs", []))
    cited_docs = {item["doc_id"] for item in result.citations}
    if expected_docs and not expected_docs.issubset(cited_docs):
        return False, "citation_miss"
    if not result.citations:
        return False, "citation_miss"
    return True, "ok"


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def evaluate(
    questions: list[dict[str, Any]],
    answer_fn: Callable[[dict[str, Any]], RAGAnswer],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, int]]:
    rows: list[dict[str, Any]] = []
    for question in questions:
        result = answer_fn(question)
        success, reason = grade_answer(question, result)
        rows.append(
            {
                "id": question["id"],
                "type": question["type"],
                "question": question["question"],
                "success": success,
                "reason": reason,
                "sufficient": result.sufficient,
                "citations": len(result.citations),
                "latency_ms": result.latency_ms,
                "cost_usd": result.cost_usd,
                "errors": result.errors,
                "answer": result.answer[:300],
            }
        )

    total = len(rows)
    answerable = [row for row in rows if row["type"] != "unanswerable"]
    unanswerable = [row for row in rows if row["type"] == "unanswerable"]
    citation_valid = [
        row for row in answerable
        if row["sufficient"] and row["citations"] > 0
        and not row["errors"]
    ]

    metrics = {
        "questions": total,
        "answerable": sum(1 for row in rows if row["type"] == "answerable"),
        "multi_hop": sum(1 for row in rows if row["type"] == "multi_hop"),
        "unanswerable": len(unanswerable),
        "overall_accuracy": round(
            sum(1 for row in rows if row["success"]) / total if total else 0.0,
            4,
        ),
        "answer_accuracy": round(
            sum(1 for row in answerable if row["success"]) / len(answerable)
            if answerable
            else 0.0,
            4,
        ),
        "refusal_accuracy": round(
            sum(1 for row in unanswerable if row["success"])
            / len(unanswerable)
            if unanswerable
            else 0.0,
            4,
        ),
        "citation_valid_rate": round(
            len(citation_valid) / len(answerable) if answerable else 0.0,
            4,
        ),
        "avg_latency_ms": round(
            _mean([row["latency_ms"] for row in rows]), 1
        ),
        "p95_latency_ms": round(
            p95([row["latency_ms"] for row in rows]), 1
        ),
        "avg_cost_usd": round(
            _mean([row["cost_usd"] for row in rows]), 8
        ),
    }

    by_type: dict[str, dict[str, Any]] = {}
    for type_name in ("answerable", "multi_hop", "unanswerable"):
        subset = [row for row in rows if row["type"] == type_name]
        by_type[type_name] = {
            "count": len(subset),
            "success_rate": round(
                sum(1 for row in subset if row["success"]) / len(subset)
                if subset
                else 0.0,
                4,
            ),
        }
    metrics["by_type"] = by_type

    failures: Counter[str] = Counter()
    for row in rows:
        if not row["success"]:
            failures[row["reason"]] += 1

    return metrics, rows, dict(failures)


def render_report(
    metrics: dict[str, Any],
    rows: list[dict[str, Any]],
    failures: dict[str, int],
) -> str:
    lines = [
        "# Week 6 QA 评测报告",
        "",
        f"- 问题数：{metrics['questions']}",
        f"- answerable：{metrics['answerable']}；"
        f"multi-hop：{metrics['multi_hop']}；"
        f"unanswerable：{metrics['unanswerable']}",
        "",
        "## 汇总",
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        f"| 总体准确率 | {metrics['overall_accuracy']:.1%} |",
        f"| 可答题准确率 | {metrics['answer_accuracy']:.1%} |",
        f"| 拒答准确率 | {metrics['refusal_accuracy']:.1%} |",
        f"| 引用有效率 | {metrics['citation_valid_rate']:.1%} |",
        f"| 平均延迟 | {metrics['avg_latency_ms']} ms |",
        f"| P95 延迟 | {metrics['p95_latency_ms']} ms |",
        f"| 平均成本 | ${metrics['avg_cost_usd']:.6f} |",
        "",
        "## 分类型",
        "",
        "| 类型 | 数量 | 成功率 |",
        "|---|---|---|",
    ]
    for type_name, item in metrics["by_type"].items():
        lines.append(
            f"| {type_name} | {item['count']} | "
            f"{item['success_rate']:.1%} |"
        )

    lines += [
        "",
        "## 逐条结果",
        "",
        "| 问题 | 类型 | 成功 | 原因 | sufficient | 引用数 |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['id']} | {row['type']} | "
            f"{'PASS' if row['success'] else 'FAIL'} | "
            f"{row['reason']} | {row['sufficient']} | "
            f"{row['citations']} |"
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

    lines += [
        "",
        "> 说明：问题集为合成示例；真实业务请替换问题、关键词与期望文档。",
        "",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 6 QA evaluation (reference implementation)."
    )
    parser.add_argument("--index", default=str(DEFAULT_INDEX))
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS))
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--no-cost-log", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        questions = load_questions(args.questions)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    if args.limit is not None:
        if args.limit < 1:
            print("ERROR: --limit must be >= 1")
            return 1
        questions = questions[: args.limit]

    if not questions:
        print("ERROR: no questions")
        return 1

    if args.dry_run:
        counts = Counter(question["type"] for question in questions)
        print(
            f"OK: {len(questions)} questions "
            f"(answerable={counts['answerable']}, "
            f"multi_hop={counts['multi_hop']}, "
            f"unanswerable={counts['unanswerable']})"
        )
        return 0

    if args.top_k < 1:
        print("ERROR: --top-k must be >= 1")
        return 1

    try:
        index = load_index(args.index)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        print("Hint: run python week05/ingest.py first.")
        return 1

    try:
        settings = load_settings()
        client = LLMClient(settings)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1

    cost_log = (
        None
        if args.no_cost_log
        else CostLog(DEFAULT_COST_LOG)
    )

    print(
        f"Running {len(questions)} questions; this may cost money. "
        "Use --dry-run to validate first."
    )

    def answer_fn(question: dict[str, Any]) -> RAGAnswer:
        try:
            return answer_question(
                question["question"],
                index,
                client,
                top_k=args.top_k,
                model=settings.model,
                cost_log=cost_log,
            )
        except LLMError as exc:
            return RAGAnswer(
                answer="",
                sufficient=False,
                errors=[f"llm_error: {exc}"],
            )
        except Exception as exc:  # noqa: BLE001 - one question must not stop eval
            return RAGAnswer(
                answer="",
                sufficient=False,
                errors=[f"unexpected: {type(exc).__name__}: {exc}"],
            )

    metrics, rows, failures = evaluate(questions, answer_fn)

    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        render_report(metrics, rows, failures),
        encoding="utf-8",
    )

    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"Report: {report_path}")
    if metrics["citation_valid_rate"] < 0.95:
        print("WARNING: citation valid rate < 95%.")
    if metrics["refusal_accuracy"] < 0.8:
        print("WARNING: refusal accuracy < 80%.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
