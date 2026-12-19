"""Evaluate retrieval against a query set.

Run:
    python week05/eval_retrieval.py --dry-run
    python week05/eval_retrieval.py
    python week05/eval_retrieval.py --top-k 5 --report week05/retrieval_eval.md
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from week05.rag import citation, load_index  # noqa: E402

DEFAULT_INDEX = ROOT / "week05" / "index"
DEFAULT_QUERIES = ROOT / "week05" / "retrieval_queries.jsonl"
DEFAULT_REPORT = ROOT / "week05" / "retrieval_eval.md"


def load_queries(path: str | Path) -> list[dict[str, Any]]:
    query_path = Path(path)
    queries: list[dict[str, Any]] = []
    for line_no, line in enumerate(
        query_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            query = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"{query_path}:{line_no}: invalid JSON: {exc}"
            ) from exc
        for key in ("id", "query"):
            if key not in query:
                raise ValueError(f"{query_path}:{line_no}: missing {key!r}")
        queries.append(query)
    return queries


def _matches(query: dict[str, Any], chunk: Any) -> bool:
    expected_doc = query.get("expected_doc")
    expected_page = query.get("expected_page")
    expected_pages = query.get("expected_pages")
    must_contain = query.get("must_contain")

    if expected_doc and chunk.doc_id != expected_doc:
        return False
    if expected_pages:
        if chunk.page not in {int(page) for page in expected_pages}:
            return False
    elif expected_page is not None and chunk.page != int(expected_page):
        return False
    if must_contain and str(must_contain).lower() not in chunk.text.lower():
        return False
    return True


def evaluate(
    index: Any,
    queries: list[dict[str, Any]],
    top_k: int = 5,
    recall_k: int = 20,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []

    for query in queries:
        hits = index.search(
            query["query"],
            recall_k=recall_k,
            top_k=top_k,
        )
        rank = None
        for position, hit in enumerate(hits, start=1):
            if _matches(query, hit.chunk):
                rank = position
                break

        top = hits[0] if hits else None
        rows.append(
            {
                "id": query["id"],
                "query": query["query"],
                "rank": rank,
                "top_citation": citation(top.chunk) if top else "",
                "top_score": round(top.score, 4) if top else 0.0,
            }
        )

    total = len(rows)
    metrics = {
        "queries": total,
        "top_k": top_k,
        "top1_accuracy": round(
            sum(1 for row in rows if row["rank"] == 1) / total
            if total
            else 0.0,
            4,
        ),
        "top_k_accuracy": round(
            sum(
                1
                for row in rows
                if row["rank"] is not None and row["rank"] <= top_k
            )
            / total
            if total
            else 0.0,
            4,
        ),
        "mrr": round(
            sum(1.0 / row["rank"] for row in rows if row["rank"]) / total
            if total
            else 0.0,
            4,
        ),
    }
    return metrics, rows


def render_report(
    metrics: dict[str, Any],
    rows: list[dict[str, Any]],
) -> str:
    lines = [
        "# Week 5 检索评测报告",
        "",
        f"- 查询数：{metrics['queries']}",
        f"- top-k：{metrics['top_k']}",
        f"- top-1 准确率：{metrics['top1_accuracy']:.1%}",
        f"- top-k 准确率：{metrics['top_k_accuracy']:.1%}",
        f"- MRR：{metrics['mrr']:.4f}",
        "",
        "## 逐条结果",
        "",
        "| 查询 | 命中排名 | top-1 引用 | 分数 |",
        "|---|---|---|---|",
    ]
    for row in rows:
        rank = row["rank"] if row["rank"] is not None else "MISS"
        lines.append(
            f"| {row['id']} | {rank} | {row['top_citation']} | "
            f"{row['top_score']:.4f} |"
        )

    lines += [
        "",
        "> 说明：样本为合成 Datasheet；真实数据请重新标注 expected_doc/page。",
        "",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 5 retrieval evaluation (reference implementation)."
    )
    parser.add_argument("--index", default=str(DEFAULT_INDEX))
    parser.add_argument("--queries", default=str(DEFAULT_QUERIES))
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--recall-k", type=int, default=20)
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        queries = load_queries(args.queries)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    if not queries:
        print("ERROR: no queries")
        return 1

    if args.dry_run:
        print(f"OK: {len(queries)} queries")
        return 0

    if args.top_k < 1 or args.recall_k < 1:
        print("ERROR: --top-k and --recall-k must be >= 1")
        return 1

    try:
        index = load_index(args.index)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        print("Hint: run python week05/ingest.py first.")
        return 1

    metrics, rows = evaluate(
        index,
        queries,
        top_k=args.top_k,
        recall_k=args.recall_k,
    )

    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        render_report(metrics, rows),
        encoding="utf-8",
    )

    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"Report: {report_path}")
    if metrics["top_k_accuracy"] < 0.8:
        print(
            "WARNING: top-k accuracy < 80%. "
            "Check parsing, chunking, and expected labels."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
