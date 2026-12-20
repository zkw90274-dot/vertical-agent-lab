"""Zero-cost retrieval-only gate for N1-H3 entity routing (no LLM calls).

Runs the production ``DatasheetRetriever.retrieve`` and
``real_datasheet_qa.eval.retrieval_metrics`` over the frozen 120-question
benchmark (skipping unanswerable items), aggregates retrieval metrics for
simple / multi_hop / table_timing / all, and checks the pre-registered gate
thresholds (docs/literature/n1-preregistration-h3.md §4.1).

Run from the repository root:
    python real_datasheet_qa/experiments/h3_entity_routing/gate.py

Writes ``gate_results.json`` and ``gate_stdout.log`` next to this file.
"""

from __future__ import annotations

import hashlib
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    DEFAULT_MANIFEST,
    DEFAULT_QUESTIONS,
    load_jsonl,
    write_json,
)
from real_datasheet_qa.eval import retrieval_metrics  # noqa: E402
from real_datasheet_qa.retriever import (  # noqa: E402
    DatasheetRetriever,
    match_query_docs,
)

HERE = Path(__file__).resolve().parent
K = 5
TYPES = ("simple", "multi_hop", "table_timing")
METRIC_KEYS = (
    "hit@1",
    "hit@5",
    "full_hit@1",
    "full_hit@5",
    "chunk_recall@1",
    "chunk_recall@5",
    "doc_recall@1",
    "doc_recall@5",
)
GATE_THRESHOLDS = {
    "multi_hop": {"metric": "full_hit@5", "threshold": 0.300},
    "simple": {"metric": "full_hit@5", "threshold": 0.700},
    "table_timing": {"metric": "full_hit@5", "threshold": 0.800},
}
SIMULATED = {
    "simple": {"hit@5": 0.88, "full_hit@5": 0.88},
    "multi_hop": {"hit@5": 0.90, "full_hit@5": 0.40},
    "table_timing": {"hit@5": 0.90, "full_hit@5": 0.90},
    "all": {"full_hit@5": 0.778},
}
SIMULATED_MULTI_HOP_FULL_HIT_IDS = (
    "q051",
    "q054",
    "q056",
    "q057",
    "q061",
    "q062",
    "q063",
    "q068",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
    return ordered[idx]


def _aggregate(records: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"n": len(records)}
    for key in METRIC_KEYS:
        values = [r["metrics"][key] for r in records]
        out[key] = round(sum(values) / len(values), 4) if values else 0.0
    return out


def main() -> int:
    started = time.perf_counter()
    questions = [
        q for q in load_jsonl(DEFAULT_QUESTIONS) if q["type"] != "unanswerable"
    ]
    retriever = DatasheetRetriever(DEFAULT_INDEX_DIR, manifest_path=DEFAULT_MANIFEST)

    per_question: list[dict[str, Any]] = []
    latencies_ms: list[float] = []
    for item in questions:
        question = item["question"]
        matched_docs = match_query_docs(question, retriever.doc_identifiers)
        t0 = time.perf_counter()
        hits = retriever.retrieve(question, k=K)
        retrieval_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(retrieval_ms)
        metrics = retrieval_metrics(item, hits) or {}
        per_question.append(
            {
                "id": item["id"],
                "type": item["type"],
                "matched_docs": matched_docs,
                "retrieval_ms": round(retrieval_ms, 3),
                "metrics": {key: metrics.get(key, 0.0) for key in METRIC_KEYS},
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

    by_type: dict[str, Any] = {}
    for t in TYPES:
        by_type[t] = _aggregate([r for r in per_question if r["type"] == t])
    by_type["all"] = _aggregate(per_question)

    multi_hop_full_hit_ids = [
        r["id"]
        for r in per_question
        if r["type"] == "multi_hop" and r["metrics"]["full_hit@5"] == 1.0
    ]
    gate_checks: dict[str, Any] = {}
    for t, spec in GATE_THRESHOLDS.items():
        value = by_type[t][spec["metric"]]
        count = round(value * by_type[t]["n"])
        gate_checks[t] = {
            "metric": spec["metric"],
            "threshold": spec["threshold"],
            "value": value,
            "count": f"{count}/{by_type[t]['n']}",
            "simulated": SIMULATED[t][spec["metric"]],
            "passed": value >= spec["threshold"],
        }
    gate_pass = all(check["passed"] for check in gate_checks.values())

    wall_s = time.perf_counter() - started
    results = {
        "experiment": "N1-H3 entity routing zero-cost gate (retrieval-only, no LLM)",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": "python real_datasheet_qa/experiments/h3_entity_routing/gate.py",
        "k": K,
        "questions_path": str(DEFAULT_QUESTIONS),
        "index_dir": str(DEFAULT_INDEX_DIR),
        "manifest_path": str(DEFAULT_MANIFEST),
        "sha256": {
            "questions.jsonl": _sha256(DEFAULT_QUESTIONS),
            "manifest.json": _sha256(DEFAULT_MANIFEST),
            "retriever.py": _sha256(ROOT / "real_datasheet_qa" / "retriever.py"),
        },
        "n_questions_non_unanswerable": len(questions),
        "matched_at_least_one_doc": sum(1 for r in per_question if r["matched_docs"]),
        "matched_doc_counts": {
            t: sum(1 for r in per_question if r["type"] == t and r["matched_docs"])
            for t in TYPES
        },
        "by_type": by_type,
        "simulated": SIMULATED,
        "gate_thresholds": gate_checks,
        "gate_pass": gate_pass,
        "multi_hop_full_hit@5_ids": multi_hop_full_hit_ids,
        "multi_hop_full_hit@5_simulated_ids": list(SIMULATED_MULTI_HOP_FULL_HIT_IDS),
        "retrieval_latency_ms": {
            "mean": round(statistics.fmean(latencies_ms), 3) if latencies_ms else 0.0,
            "median": round(statistics.median(latencies_ms), 3) if latencies_ms else 0.0,
            "p95": round(_p95(latencies_ms), 3),
            "max": round(max(latencies_ms), 3) if latencies_ms else 0.0,
        },
        "wall_clock_s": round(wall_s, 2),
        "per_question": per_question,
    }
    write_json(HERE / "gate_results.json", results)

    lines: list[str] = []
    lines.append("N1-H3 zero-cost gate (retrieval-only, no LLM calls)")
    lines.append(
        f"questions={len(questions)} (non-unanswerable)  k={K}  wall_clock={wall_s:.2f}s"
    )
    lines.append(
        "matched at least one doc: "
        f"{results['matched_at_least_one_doc']}/{len(questions)} "
        f"({results['matched_doc_counts']})"
    )
    lines.append("")
    lines.append("Aggregate retrieval metrics by type:")
    lines.append(
        "type          n    "
        + "  ".join(f"{key:>14}" for key in METRIC_KEYS)
    )
    for t in (*TYPES, "all"):
        agg = by_type[t]
        lines.append(
            f"{t:<12} {agg['n']:>3}    "
            + "  ".join(f"{agg[key]:>14.4f}" for key in METRIC_KEYS)
        )
    lines.append("")
    lines.append("Gate thresholds (§4.1) vs §2.3 simulation:")
    for t, check in gate_checks.items():
        verdict = "PASS" if check["passed"] else "FAIL"
        lines.append(
            f"  {t:<12} {check['metric']} value={check['value']:.4f} "
            f"({check['count']}) threshold>={check['threshold']:.3f} "
            f"simulated={check['simulated']:.3f} -> {verdict}"
        )
    lines.append(f"GATE: {'PASS' if gate_pass else 'FAIL'}")
    lines.append("")
    lines.append(
        "multi_hop full_hit@5 ids: "
        + ", ".join(multi_hop_full_hit_ids)
        + f"  ({len(multi_hop_full_hit_ids)}/{by_type['multi_hop']['n']})"
    )
    lines.append(
        "multi_hop full_hit@5 simulated ids: "
        + ", ".join(SIMULATED_MULTI_HOP_FULL_HIT_IDS)
    )
    lines.append(
        "retrieval latency ms: mean={mean} median={median} p95={p95} max={max}".format(
            **results["retrieval_latency_ms"]
        )
    )
    lines.append("")
    lines.append("Per-question matched doc set M:")
    for r in per_question:
        lines.append(f"  {r['id']} [{r['type']}] M={r['matched_docs']}")

    text = "\n".join(lines) + "\n"
    (HERE / "gate_stdout.log").write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    return 0 if gate_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
