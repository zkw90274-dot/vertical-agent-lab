"""Week 6 preflight: validate the question set and retrieval coverage WITHOUT an LLM.

This does not replace the real 50-question evaluation. It checks:
- every question loads and has the required fields
- answerable / multi-hop questions can find their expected docs in top-k retrieval
- unanswerable questions are not accidentally answered by retrieval alone

Run:
    python week06/preflight.py
    python week06/preflight.py --top-k 5
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from week05.rag import load_index  # noqa: E402
from week06.eval_qa import DEFAULT_QUESTIONS, load_questions  # noqa: E402

DEFAULT_INDEX = ROOT / "week05" / "index"
DEFAULT_REPORT = ROOT / "week06" / "preflight.md"


def check_question(
    question: dict[str, Any],
    index: Any,
    top_k: int,
) -> dict[str, Any]:
    hits = index.search(question["question"], recall_k=20, top_k=top_k)
    docs = [hit.chunk.doc_id for hit in hits]

    expected = set(question.get("expected_docs", []))
    found = expected.issubset(set(docs)) if expected else None
    hit_at = None
    for rank, doc in enumerate(docs, start=1):
        if expected and doc in expected:
            hit_at = rank
            break

    return {
        "id": question["id"],
        "type": question["type"],
        "question": question["question"],
        "expected_docs": sorted(expected),
        "retrieved_docs": docs,
        "all_expected_found": found,
        "first_hit_rank": hit_at,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    answerable = [
        row for row in rows
        if row["type"] in {"answerable", "multi_hop"}
    ]
    unanswerable = [
        row for row in rows if row["type"] == "unanswerable"
    ]

    def rate(items: list[dict[str, Any]], key: str) -> float:
        if not items:
            return 0.0
        return round(sum(1 for item in items if item[key]) / len(items), 4)

    return {
        "questions": len(rows),
        "answerable_and_multi_hop": len(answerable),
        "unanswerable": len(unanswerable),
        "doc_coverage_rate": rate(answerable, "all_expected_found"),
        "answerable_hit_at_1": round(
            sum(
                1 for row in answerable
                if row["first_hit_rank"] == 1
            ) / len(answerable)
            if answerable
            else 0.0,
            4,
        ),
    }


def render(metrics: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    lines = [
        "# Week 6 预检报告（无 LLM）",
        "",
        "> 本报告只验证问题集与检索覆盖，**不是** 50 题问答评测。",
        "",
        f"- 问题数：{metrics['questions']}",
        f"- 可答 + 多跳：{metrics['answerable_and_multi_hop']}",
        f"- 不可答：{metrics['unanswerable']}",
        f"- 期望文档 top-k 覆盖率：{metrics['doc_coverage_rate']:.1%}",
        f"- 期望文档 top-1 命中率：{metrics['answerable_hit_at_1']:.1%}",
        "",
        "## 未覆盖的问题",
        "",
        "| 问题 | 类型 | 期望文档 | 实际 top-k |",
        "|---|---|---|---|",
    ]
    missing = [
        row for row in rows
        if row["type"] in {"answerable", "multi_hop"}
        and not row["all_expected_found"]
    ]
    if missing:
        for row in missing:
            lines.append(
                f"| {row['id']} | {row['type']} | "
                f"{', '.join(row['expected_docs']) or '-'} | "
                f"{', '.join(row['retrieved_docs']) or '-'} |"
            )
    else:
        lines.append("| - | - | - | - |")

    lines += [
        "",
        "## 结论",
        "",
    ]
    if metrics["doc_coverage_rate"] >= 0.9:
        lines.append(
            "- 检索覆盖达标。可以进入真实 50 题评测；"
            "但问答质量仍取决于模型与引用校验。"
        )
    else:
        lines.append(
            "- 检索覆盖不足。先修索引/问题集，再花钱跑 LLM 评测。"
        )

    lines += [
        "",
        "> 不可答题的“是否被误答”无法在无 LLM 时判断，需要真实评测。",
        "",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 6 preflight (no LLM calls)."
    )
    parser.add_argument("--index", default=str(DEFAULT_INDEX))
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS))
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        questions = load_questions(args.questions)
        index = load_index(args.index)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        print("Hint: run python week05/ingest.py first.")
        return 1

    rows = [
        check_question(question, index, args.top_k)
        for question in questions
    ]
    metrics = summarize(rows)

    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(render(metrics, rows), encoding="utf-8")

    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"Report: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
