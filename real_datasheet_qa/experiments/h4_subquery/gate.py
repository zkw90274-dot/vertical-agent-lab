"""N1-H4 retrieval gate: 20 multi_hop questions, 1 decomposition LLM call each.

Calls the same production functions as ``ask.answer_question``:
``match_query_docs``, ``build_decomposition_messages``,
``validate_decomposition_payload`` and ``DatasheetRetriever.retrieve_with_doc_queries``
with the same model configuration (temperature=0.0, max_tokens=512,
response_format={"type": "json_object"}, default model). No answer LLM is called.

Run from repo root:
    python real_datasheet_qa/experiments/h4_subquery/gate.py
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

from real_datasheet_qa.ask import (  # noqa: E402
    build_decomposition_messages,
    parse_json_payload,
    validate_decomposition_payload,
)
from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    DEFAULT_MANIFEST,
    DEFAULT_QUESTIONS,
    load_jsonl,
    match_text,
    write_json,
)
from real_datasheet_qa.eval import gateway_pricing, retrieval_metrics  # noqa: E402
from real_datasheet_qa.retriever import (  # noqa: E402
    DatasheetRetriever,
    match_query_docs,
)
from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient, LLMError  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent
H5_RESULTS = ROOT / "real_datasheet_qa" / "experiments" / "h5_grounded_format" / "eval_results.jsonl"
BASELINE_FULL_HIT_IDS = ["q051", "q054", "q056", "q057", "q061", "q062", "q063", "q068"]
BASELINE_FULL_HIT_COUNT = 8
BASELINE_GOLD_QUOTE_COUNT = 7
K = 5
DECOMP_TEMPERATURE = 0.0
DECOMP_MAX_TOKENS = 512
DECOMP_RESPONSE_FORMAT = {"type": "json_object"}


def _gold_quote_coverage(item: dict[str, Any], hits: list[dict[str, Any]]) -> bool:
    """Two gold quotes both normalized-substrings of top-k texts concatenated."""
    gold_quotes = item.get("gold_quotes") or []
    if len(gold_quotes) != 2:
        return False
    norm = match_text("".join(h["text"] for h in hits[:K]))
    return all(match_text(g["quote"]) in norm for g in gold_quotes)


def _recompute_h5_baseline(
    items: list[dict[str, Any]], chunks_by_id: dict[str, str]
) -> dict[str, Any]:
    h5 = {
        row["id"]: row
        for row in (
            json.loads(line) for line in H5_RESULTS.read_text(encoding="utf-8").splitlines()
        )
    }
    full_hit_ids: list[str] = []
    gold_quote_ids: list[str] = []
    for item in items:
        row = h5[item["id"]]
        hit_ids = [h["chunk_id"] for h in row["hits"][:K]]
        texts = [chunks_by_id[cid] for cid in hit_ids]
        if retrieval_metrics(item, row["hits"])["full_hit@5"] == 1.0:
            full_hit_ids.append(item["id"])
        norm = match_text("".join(texts))
        if all(match_text(g["quote"]) in norm for g in item["gold_quotes"]):
            gold_quote_ids.append(item["id"])
    return {
        "full_hit@5_count": len(full_hit_ids),
        "full_hit@5_ids": full_hit_ids,
        "gold_quote_2of2_count": len(gold_quote_ids),
        "gold_quote_2of2_ids": gold_quote_ids,
    }


def _check_non_multi_consistency(retriever: DatasheetRetriever) -> dict[str, Any]:
    questions = load_jsonl(DEFAULT_QUESTIONS)
    h5 = {
        row["id"]: row
        for row in (
            json.loads(line) for line in H5_RESULTS.read_text(encoding="utf-8").splitlines()
        )
    }
    checked = 0
    mismatched: list[str] = []
    for item in questions:
        matched = match_query_docs(item["question"], retriever.doc_identifiers)
        if len(matched) >= 2:
            continue
        checked += 1
        hits = retriever.retrieve(item["question"], k=K)
        proj = [
            {"chunk_id": h["chunk_id"], "doc": h["doc"], "page": h["page"], "score": h["score"]}
            for h in hits
        ]
        h5_proj = [
            {"chunk_id": h["chunk_id"], "doc": h["doc"], "page": h["page"], "score": h["score"]}
            for h in h5[item["id"]]["hits"]
        ]
        if proj != h5_proj:
            mismatched.append(item["id"])
    return {
        "checked": checked,
        "mismatched": mismatched,
        "identical": checked == 100 and not mismatched,
    }


def main() -> int:
    started_at = datetime.now(timezone.utc)
    wall_t0 = time.perf_counter()
    settings = load_settings()
    model = settings.model
    gw = gateway_pricing(settings, model)
    if gw:
        price_override = {model: gw}
        in_price, out_price = gw
    else:
        price_override = None
        in_price, out_price = settings.input_price_per_1m, settings.output_price_per_1m
    client = LLMClient(settings, price_overrides=price_override)
    retriever = DatasheetRetriever(DEFAULT_INDEX_DIR, DEFAULT_MANIFEST)
    chunks_by_id = {c["chunk_id"]: c["text"] for c in retriever.chunks}

    all_questions = load_jsonl(DEFAULT_QUESTIONS)
    items = [q for q in all_questions if q["type"] == "multi_hop"]
    print(
        f"model={model} pricing=${in_price}/1M in, ${out_price}/1M out; "
        f"multi_hop questions: {len(items)}"
    )

    records: list[dict[str, Any]] = []
    for idx, item in enumerate(items, start=1):
        question = item["question"]
        matched_docs = match_query_docs(question, retriever.doc_identifiers)
        alias_table = {f"D{i}": doc for i, doc in enumerate(matched_docs, start=1)}
        docs = [(doc, retriever.doc_titles.get(doc, "")) for doc in matched_docs]
        messages = build_decomposition_messages(question, docs)

        attempts: list[dict[str, Any]] = []
        decomp_prompt_tokens = 0
        decomp_completion_tokens = 0
        decomp_cost_usd = 0.0
        decomp_latency_ms = 0.0
        doc_queries: dict[str, str] | None = None
        fallback_reason: str | None = None
        raw_content = ""
        raw_queries_payload: Any = None

        for attempt in range(1, 3):  # one retry allowed on LLMError only
            t0 = time.perf_counter()
            attempt_info: dict[str, Any] = {"attempt": attempt}
            try:
                result = client.chat(
                    messages,
                    temperature=DECOMP_TEMPERATURE,
                    max_tokens=DECOMP_MAX_TOKENS,
                    response_format=DECOMP_RESPONSE_FORMAT,
                    model=None,
                )
            except LLMError as exc:
                elapsed = (time.perf_counter() - t0) * 1000
                decomp_latency_ms += elapsed
                attempt_info.update(
                    {"ok": False, "error": f"LLMError: {exc}", "latency_ms": round(elapsed, 1)}
                )
                attempts.append(attempt_info)
                fallback_reason = f"LLMError: {exc}"
                continue
            decomp_prompt_tokens += result.prompt_tokens
            decomp_completion_tokens += result.completion_tokens
            decomp_cost_usd += result.cost_usd
            decomp_latency_ms += result.latency_ms
            raw_content = result.content or ""
            attempt_info.update(
                {
                    "ok": True,
                    "prompt_tokens": result.prompt_tokens,
                    "completion_tokens": result.completion_tokens,
                    "cost_usd": result.cost_usd,
                    "latency_ms": round(result.latency_ms, 1),
                }
            )
            attempts.append(attempt_info)
            try:
                payload = parse_json_payload(raw_content)
                raw_queries_payload = payload.get("queries")
                doc_queries = validate_decomposition_payload(payload, matched_docs)
                fallback_reason = None
            except (json.JSONDecodeError, ValueError, TypeError, KeyError) as exc:
                doc_queries = None
                fallback_reason = str(exc)
            break

        if doc_queries:
            hits = retriever.retrieve_with_doc_queries(question, doc_queries, k=K)
        else:
            hits = retriever.retrieve(question, k=K)
        metrics = retrieval_metrics(item, hits)
        full_hit = bool(metrics and metrics["full_hit@5"] == 1.0)
        gold_quote_2of2 = _gold_quote_coverage(item, hits)

        record = {
            "id": item["id"],
            "question": question,
            "matched_docs": matched_docs,
            "alias_table": alias_table,
            "decomposition": {
                "calls": len(attempts),
                "attempts": attempts,
                "raw_content": raw_content,
                "raw_queries": raw_queries_payload,
                "doc_queries": doc_queries,
                "fallback_reason": fallback_reason,
                "prompt_tokens": decomp_prompt_tokens,
                "completion_tokens": decomp_completion_tokens,
                "cost_usd": decomp_cost_usd,
                "latency_ms": round(decomp_latency_ms, 1),
            },
            "hits": [
                {
                    "chunk_id": h["chunk_id"],
                    "doc": h["doc"],
                    "page": h["page"],
                    "score": h["score"],
                }
                for h in hits
            ],
            "full_hit@5": full_hit,
            "gold_quote_coverage_2of2": gold_quote_2of2,
            "baseline_full_hit@5": item["id"] in BASELINE_FULL_HIT_IDS,
        }
        records.append(record)
        status = "FALLBACK" if fallback_reason else "OK"
        print(
            f"[{idx:02d}/20] {item['id']} {status} full_hit@5={int(full_hit)} "
            f"goldq2/2={int(gold_quote_2of2)} latency={decomp_latency_ms:.0f}ms "
            f"docs={matched_docs}"
            + (f" reason={fallback_reason}" if fallback_reason else "")
        )

    fallback_ids = [r["id"] for r in records if r["decomposition"]["fallback_reason"]]
    full_hit_ids = [r["id"] for r in records if r["full_hit@5"]]
    gold_quote_ids = [r["id"] for r in records if r["gold_quote_coverage_2of2"]]
    regressed_ids = [
        r["id"]
        for r in records
        if r["baseline_full_hit@5"] and not r["full_hit@5"]
    ]
    total_calls = sum(r["decomposition"]["calls"] for r in records)
    total_cost = sum(r["decomposition"]["cost_usd"] for r in records)
    total_prompt = sum(r["decomposition"]["prompt_tokens"] for r in records)
    total_completion = sum(r["decomposition"]["completion_tokens"] for r in records)
    total_latency_ms = sum(r["decomposition"]["latency_ms"] for r in records)
    wall_s = time.perf_counter() - wall_t0

    h5_baseline = _recompute_h5_baseline(items, chunks_by_id)
    non_multi = _check_non_multi_consistency(retriever)

    gates = {
        "fallback_le_2_of_20": {
            "value": len(fallback_ids),
            "threshold": "<= 2/20",
            "pass": len(fallback_ids) <= 2,
        },
        "full_hit@5_ge_12_of_20": {
            "value": len(full_hit_ids),
            "threshold": ">= 12/20",
            "baseline_h5": h5_baseline["full_hit@5_count"],
            "pass": len(full_hit_ids) >= 12,
        },
        "gold_quote_2of2_ge_11_of_20": {
            "value": len(gold_quote_ids),
            "threshold": ">= 11/20",
            "baseline_h5": h5_baseline["gold_quote_2of2_count"],
            "pass": len(gold_quote_ids) >= 11,
        },
        "baseline_full_hit_regressions_le_1": {
            "value": len(regressed_ids),
            "threshold": "<= 1/20",
            "regressed_ids": regressed_ids,
            "pass": len(regressed_ids) <= 1,
        },
        "non_multi_retrieval_identical": {
            **non_multi,
            "pass": non_multi["identical"],
        },
    }
    overall_pass = all(g["pass"] for g in gates.values())

    summary = {
        "meta": {
            "model": model,
            "pricing_usd_per_1m": {"input": in_price, "output": out_price},
            "started_at_utc": started_at.isoformat(timespec="seconds"),
            "finished_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "wall_s": round(wall_s, 1),
            "k": K,
            "decomposition_config": {
                "temperature": DECOMP_TEMPERATURE,
                "max_tokens": DECOMP_MAX_TOKENS,
                "response_format": DECOMP_RESPONSE_FORMAT,
            },
            "questions": len(records),
            "index": {
                "documents": len({c["doc"] for c in retriever.chunks}),
                "pages": len(retriever.pages),
                "chunks": len(retriever.chunks),
            },
        },
        "summary": {
            "decomposition_calls": total_calls,
            "fallback_count": len(fallback_ids),
            "fallback_ids": fallback_ids,
            "full_hit@5_count": len(full_hit_ids),
            "full_hit@5_ids": full_hit_ids,
            "gold_quote_2of2_count": len(gold_quote_ids),
            "gold_quote_2of2_ids": gold_quote_ids,
            "baseline_full_hit@5_regressed_ids": regressed_ids,
            "baseline_h5_recomputed": h5_baseline,
            "decomposition_prompt_tokens": total_prompt,
            "decomposition_completion_tokens": total_completion,
            "decomposition_cost_usd": round(total_cost, 6),
            "decomposition_latency_ms_total": round(total_latency_ms, 1),
            "decomposition_latency_ms_avg": round(total_latency_ms / len(records), 1),
            "non_multi_consistency": non_multi,
        },
        "gates": gates,
        "overall_pass": overall_pass,
    }
    output = {"summary": summary, "records": records}
    write_json(OUT_DIR / "gate_results.json", output)

    print("=" * 72)
    print(
        f"fallback={len(fallback_ids)}/20 (<=2) | "
        f"full_hit@5={len(full_hit_ids)}/20 (>=12) | "
        f"gold_quote_2of2={len(gold_quote_ids)}/20 (>=11) | "
        f"baseline_regressed={len(regressed_ids)}/20 (<=1, ids={regressed_ids}) | "
        f"non_multi_identical={non_multi['identical']}"
    )
    print(
        f"decomposition calls={total_calls} cost=${total_cost:.6f} "
        f"tokens={total_prompt}/{total_completion} "
        f"latency_avg={total_latency_ms / len(records):.1f}ms wall={wall_s:.1f}s"
    )
    print(f"GATE OVERALL: {'PASS' if overall_pass else 'FAIL'}")
    return 0 if overall_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
