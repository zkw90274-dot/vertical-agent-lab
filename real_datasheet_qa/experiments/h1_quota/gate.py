"""Zero-cost retrieval-only gate for H1 (document-level quota top-5).

Implements N1 preregistration §2:
- Runs ``DatasheetRetriever.retrieve`` (no LLM calls) on the frozen 120-question
  set, skipping unanswerable questions.
- Scores hits with ``eval.retrieval_metrics`` and aggregates per type.
- Records BM25 gold-page rank diagnostics for the 20 multi_hop questions.
- Writes ``gate_results.json`` next to this script.

Run from the repository root:
    python real_datasheet_qa/experiments/h1_quota/gate.py
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import retriever as retriever_mod  # noqa: E402
from real_datasheet_qa.common import DEFAULT_QUESTIONS, load_jsonl  # noqa: E402
from real_datasheet_qa.eval import RETRIEVAL_KEYS, retrieval_metrics  # noqa: E402
from real_datasheet_qa.retriever import DatasheetRetriever  # noqa: E402

OUT_PATH = Path(__file__).resolve().parent / "gate_results.json"
TYPES = ("simple", "multi_hop", "table_timing")
RANK_CAP = 1000


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def gold_page_best_ranks(
    ranked: list[tuple[int, float]],
    chunks: list[dict[str, Any]],
    gold_pages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Best (smallest) 1-based BM25 rank for each gold page's chunks."""
    best: dict[tuple[str, int], int] = {}
    for rank, (idx, _score) in enumerate(ranked, start=1):
        chunk = chunks[idx]
        key = (chunk["doc"], int(chunk["page"]))
        if key not in best:
            best[key] = rank
    out = []
    for g in gold_pages:
        key = (g["doc"], int(g["page"]))
        rank = best.get(key)
        out.append(
            {
                "doc": key[0],
                "page": key[1],
                "best_rank": rank if (rank is not None and rank <= RANK_CAP) else ">1000",
            }
        )
    return out


def main() -> int:
    questions = load_jsonl(DEFAULT_QUESTIONS)
    retriever = DatasheetRetriever()

    records: list[dict[str, Any]] = []
    for item in questions:
        if item["type"] == "unanswerable":
            continue
        t0 = time.perf_counter()
        hits = retriever.retrieve(item["question"], k=5)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        metrics = retrieval_metrics(item, hits)
        assert metrics is not None
        records.append(
            {
                "id": item["id"],
                "type": item["type"],
                "retrieval": metrics,
                "retrieval_ms": round(elapsed_ms, 4),
                "hits": [
                    {
                        "chunk_id": h["chunk_id"],
                        "doc": h["doc"],
                        "page": h["page"],
                        "score": h["score"],
                    }
                    for h in hits
                ],
            }
        )

    groups: dict[str, list[dict[str, Any]]] = {"all": records}
    for t in TYPES:
        groups[t] = [r for r in records if r["type"] == t]

    by_type: dict[str, Any] = {}
    for name, rows in groups.items():
        metrics = {
            key: round(_mean([r["retrieval"][key] for r in rows]), 6) for key in RETRIEVAL_KEYS
        }
        by_type[name] = {
            "n": len(rows),
            "metrics": metrics,
            "counts": {
                "hit@5": sum(1 for r in rows if r["retrieval"]["hit@5"] >= 1.0),
                "full_hit@5": sum(1 for r in rows if r["retrieval"]["full_hit@5"] >= 1.0),
                "hit@1": sum(1 for r in rows if r["retrieval"]["hit@1"] >= 1.0),
                "full_hit@1": sum(1 for r in rows if r["retrieval"]["full_hit@1"] >= 1.0),
            },
            "mean_retrieval_ms": round(_mean([r["retrieval_ms"] for r in rows]), 4),
        }

    # Diagnostics only (does not change gate judgment): multi_hop gold-page ranks
    # in the full BM25 ranking and in the top-50 candidate pool.
    diagnostics: list[dict[str, Any]] = []
    n_both_top50 = 0
    n_both_full = 0
    for item in questions:
        if item["type"] != "multi_hop":
            continue
        ranked = retriever.bm25.search(item["question"], k=retriever.bm25.n_docs)
        ranks = gold_page_best_ranks(ranked, retriever.chunks, item["gold_pages"])
        numeric = [r["best_rank"] for r in ranks if isinstance(r["best_rank"], int)]
        both_top50 = len(ranks) > 0 and len(numeric) == len(ranks) and all(x <= 50 for x in numeric)
        both_full = len(ranks) > 0 and len(numeric) == len(ranks)
        n_both_top50 += int(both_top50)
        n_both_full += int(both_full)
        diagnostics.append(
            {
                "id": item["id"],
                "gold_page_ranks": ranks,
                "both_in_top50": both_top50,
                "both_in_full_ranking": both_full,
            }
        )

    mh = by_type["multi_hop"]["metrics"]
    sp = by_type["simple"]["metrics"]
    gate_pass = not (mh["full_hit@5"] < 0.20 or sp["full_hit@5"] < 0.600)

    result = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "code_state": {
            "CANDIDATE_K": retriever_mod.CANDIDATE_K,
            "MAX_PER_DOC": retriever_mod.MAX_PER_DOC,
        },
        "n_questions_scored": len(records),
        "by_type": by_type,
        "multi_hop_diagnostics": {
            "n_multi_hop": len(diagnostics),
            "both_gold_pages_in_top50_candidates": n_both_top50,
            "both_gold_pages_in_full_bm25_ranking": n_both_full,
            "rank_cap": RANK_CAP,
            "questions": diagnostics,
        },
        "gate": {
            "rule": "fail if multi_hop full_hit@5 < 0.20 or simple full_hit@5 < 0.600",
            "multi_hop_full_hit@5": mh["full_hit@5"],
            "simple_full_hit@5": sp["full_hit@5"],
            "passed": gate_pass,
            "decision": "PASS" if gate_pass else "FAIL",
        },
    }
    OUT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("by_type", "gate")}, ensure_ascii=False, indent=2))
    print(f"multi_hop diagnostics: both in top50={n_both_top50}/20, both in full ranking={n_both_full}/20")
    print(f"wrote {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
