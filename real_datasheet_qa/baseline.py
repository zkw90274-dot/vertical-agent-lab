"""Degraded baseline: echo the question as the answer, score with the same scorer.

No LLM call, no retrieval. The echoed question is passed through
``eval.score_answer`` so the baseline and the RAG pipeline share one scorer.
Requirement: top-1 answer accuracy on answerable questions must be < 30%.

Run:
    python real_datasheet_qa/baseline.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import DEFAULT_QUESTIONS, PKG_DIR, load_jsonl  # noqa: E402
from real_datasheet_qa.eval import (  # noqa: E402
    aggregate,
    score_answer,
    TYPES,
)

MAX_TOP1_ACCURACY = 0.30


def baseline_result(item: dict[str, Any]) -> dict[str, Any]:
    """Degenerate answer: echo the question verbatim, never refuse, no citations."""
    return {
        "answer": item["question"],
        "sufficient": True,
        "refused": False,
        "citations": [],
        "rejected_citations": [],
        "errors": [],
        "hits": [],
        "parse_error": False,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cost_usd": 0.0,
        "retrieval_ms": 0.0,
        "llm_ms": 0.0,
        "latency_ms": 0.0,
    }


def run_baseline(questions: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for item in questions:
        result = baseline_result(item)
        scored = score_answer(item, result, page_lookup=None)
        records.append(
            {
                "id": item["id"],
                "type": item["type"],
                "question": item["question"],
                "should_refuse": item["type"] == "unanswerable",
                "expected_docs": item["expected_docs"],
                "gold_pages": item["gold_pages"],
                "expected_keywords": item["expected_keywords"],
                "retrieval": None,
                "hits": [],
                "answer": result["answer"],
                "sufficient": True,
                "refused": False,
                "parse_error": False,
                "model_error": None,
                "errors": [],
                "missing": [],
                "citations": [],
                "rejected_citations": [],
                "citation_valid_count": scored["citation_valid_count"],
                "citation_invalid_count": scored["citation_invalid_count"],
                "citation_proposed": scored["citation_proposed"],
                "matched_keywords": scored["matched_keywords"],
                "missing_keywords": scored["missing_keywords"],
                "kw_ok": scored["kw_ok"],
                "correct": scored["correct"],
                "over_refusal": scored["over_refusal"],
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "cost_usd": 0.0,
                "retrieval_ms": 0.0,
                "llm_ms": 0.0,
                "latency_ms": 0.0,
                "raw_answer": "",
            }
        )
    summary = aggregate(records)
    # Baseline has no retrieval, so drop the N/A retrieval block from its summary.
    for group in summary.values():
        group["retrieval"] = None
    return records, summary


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def render_baseline_report(summary: dict[str, Any], records: list[dict[str, Any]]) -> str:
    all_s = summary["all"]
    top1 = all_s["answer_accuracy"] or 0.0
    verdict = "PASS" if top1 < MAX_TOP1_ACCURACY else "FAIL"
    lines = [
        "# EE-Datasheet-QA v0.1 退化基线报告",
        "",
        "基线定义：不调用模型、不检索，把输入问题原样当作答案（`answer = question`，`sufficient=true`，无引用），",
        "再用 `real_datasheet_qa/eval.py` 中的同一个 `score_answer` 评分器评分。",
        "",
        "## 结果",
        "",
        "| 指标 | 值 |",
        "|---|---|",
        f"| 可答题 top-1 答案准确率 | {_pct(all_s['answer_accuracy'])}（{all_s['answer_correct']}/{all_s['n_answerable']}） |",
        f"| 不可答题拒答准确率 | {_pct(all_s['refusal_accuracy'])}（{all_s['refusal_correct']}/{all_s['n_unanswerable']}） |",
        f"| 可答题过度拒答率 | {_pct(all_s['over_refusal_rate'])} |",
        f"| 引用有效率 | {_pct(all_s['citation_valid_rate'])} |",
        f"| top-1 < 30% 约束 | **{verdict}** |",
        "",
        "## 分类型",
        "",
        "| 类型 | N | 答案准确率 | 拒答准确率 | 过度拒答率 |",
        "|---|---|---|---|---|",
    ]
    for name in TYPES:
        s = summary[name]
        lines.append(
            f"| {name} | {s['n']} | {_pct(s['answer_accuracy'])} | {_pct(s['refusal_accuracy'])} | {_pct(s['over_refusal_rate'])} |"
        )
    failed = [r for r in records if not r["correct"]]
    lines.extend(
        [
            "",
            "## 说明",
            "",
            "- 基线没有检索与引用，因此答案要得分必须同时满足：问题原文里已经包含全部 `expected_keywords` 且存在有效引用；"
            "由于题库校验强制 `expected_keywords` 不出现在问题中，可答题得分应接近 0。",
            "- 不可答题基线从不拒答，因此拒答准确率为 0；这给出判断「是否只会答/拒答」的下界。",
            f"- 失败题数：{len(failed)}/{len(records)}。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run degraded echo-question baseline.")
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS))
    parser.add_argument("--out-dir", default=str(PKG_DIR))
    args = parser.parse_args(list(argv) if argv is not None else None)

    questions = load_jsonl(args.questions)
    records, summary = run_baseline(questions)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_doc = {
        "definition": "echo question as answer; no LLM; no retrieval; scored by eval.score_answer",
        "max_top1_accuracy_allowed": MAX_TOP1_ACCURACY,
        "summary": summary,
        "failure_categories": {
            "unanswerable_not_refused": sum(1 for r in records if r["should_refuse"] and not r["correct"]),
            "answerable_keyword_miss": sum(1 for r in records if not r["should_refuse"] and not r["correct"]),
        },
    }
    (out_dir / "baseline_summary.json").write_text(
        json.dumps(summary_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "baseline_report.md").write_text(
        render_baseline_report(summary, records), encoding="utf-8"
    )
    all_s = summary["all"]
    top1 = all_s["answer_accuracy"] or 0.0
    print(
        f"Baseline: top-1 answer accuracy (answerable) = {_pct(top1)} "
        f"({all_s['answer_correct']}/{all_s['n_answerable']}); "
        f"refusal accuracy = {_pct(all_s['refusal_accuracy'])}; "
        f"over-refusal = {_pct(all_s['over_refusal_rate'])}"
    )
    print(f"Wrote {out_dir / 'baseline_report.md'} and {out_dir / 'baseline_summary.json'}")
    if top1 < MAX_TOP1_ACCURACY:
        print(f"PASS: baseline top-1 {top1 * 100:.1f}% < 30%")
        return 0
    print(f"FAIL: baseline top-1 {top1 * 100:.1f}% >= 30%")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
