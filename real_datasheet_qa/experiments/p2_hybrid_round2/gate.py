"""N1-P2 round-2 gate: instructed query embedding + duplicate-slot dense page fill.

Preregistered in docs/literature/n1-preregistration-p2-hybrid-round2.md.
Runs once; writes gate_results.json, report.md, run.log (stdout redirect).
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import (
    DEFAULT_INDEX_DIR,
    DEFAULT_MANIFEST,
    DEFAULT_QUESTIONS,
    load_jsonl,
)
from real_datasheet_qa.eval import retrieval_metrics
from real_datasheet_qa.retrieval_hybrid import (
    DenseIndex,
    EmbeddingClient,
    HybridRetriever,
)
from real_datasheet_qa.retrieval_hybrid_v2 import dense_page_fill, embed_queries
from shared.config import load_settings

OUT_DIR = Path(__file__).resolve().parent
K = 5
ANSWERABLE_TYPES = ("simple", "multi_hop", "table_timing")
FROZEN = {
    "real_datasheet_qa/questions.jsonl": "ebe5011d10a2d113d89985171a1fca4269dc15467bc77a5488b087419ef15324",
    "real_datasheet_qa/eval.py": "43e1085016ca5a7804095ec196532d8d145095716e77679da8f9ba20dd09025e",
    "real_datasheet_qa/common.py": "2a5283d0701925f6baf8582f775142b9b7d9723d8fecdfd55879108cd7f70db6",
    "real_datasheet_qa/retriever.py": "be062c3b0421408e8b14aff016f5617757e448f81e5ed381a65a09d039783c46",
    "real_datasheet_qa/manifest.json": "950592ef629cc4e78aef5475e21bd27816578cb6da4a869889fa0cf1f06abba6",
    "index/real_datasheet/chunks.jsonl": "a8d7b448a0f8b0d3581949c72e358f270ac198753a4d35bdd375e3df345f2b2c",
    "real_datasheet_qa/experiments/p1_multihop_round2_full/eval_summary.json": "6030581e9ce2c5b05f4efe086a87c7abd85899484cac504b3d5644b6e4d09120",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _brief(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"chunk_id": h["chunk_id"], "doc": h["doc"], "page": int(h["page"])} for h in hits]


def _metrics(item: dict[str, Any], hits: list[dict[str, Any]]) -> dict[str, float]:
    out = retrieval_metrics(item, hits, ks=(1, 5))
    return out or {}


def _evaluate(records: list[dict[str, Any]], fn) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in records:
        hits = fn(item)
        rows.append({"id": item["id"], "type": item["type"], "metrics": _metrics(item, hits), "hits": _brief(hits)})
    return rows


def _agg(rows: list[dict[str, Any]], group: str) -> dict[str, Any]:
    subset = rows if group == "all" else [r for r in rows if r["type"] == group]
    def mean(key: str) -> float:
        return round(sum(r["metrics"][key] for r in subset) / len(subset), 4) if subset else 0.0

    def count(key: str) -> int:
        return int(sum(r["metrics"][key] for r in subset))
    return {
        "n": len(subset),
        "means": {k: mean(k) for k in ("full_hit@5", "hit@5", "hit@1", "chunk_recall@5", "doc_recall@5")},
        "counts": {k: count(k) for k in ("full_hit@5", "hit@5", "hit@1", "chunk_recall@5")},
    }


def _distinct_pages(hits: list[dict[str, Any]]) -> int:
    return len({(h["doc"], int(h["page"])) for h in hits})


def main() -> int:
    started = time.perf_counter()
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    print("frozen hashes:", {p: _sha256(ROOT / p) == h for p, h in FROZEN.items()})
    static_ok = all(_sha256(ROOT / p) == h for p, h in FROZEN.items())
    questions = load_jsonl(DEFAULT_QUESTIONS)
    answerable = [q for q in questions if q["type"] in ANSWERABLE_TYPES]
    assert len(questions) == 120 and len(answerable) == 90
    by_id = {q["id"]: q for q in answerable}

    settings = load_settings()
    client = EmbeddingClient(settings)
    hybrid = HybridRetriever(DEFAULT_INDEX_DIR, DEFAULT_MANIFEST)
    dense = DenseIndex.build_or_load(DEFAULT_INDEX_DIR, hybrid.base.chunks, client, log=print)
    hybrid.dense = dense
    dense_cache = dict(dense.stats)
    assert dense_cache.get("cache_hit") is True, dense_cache

    base_rows = _evaluate(answerable, lambda item: hybrid.base.retrieve(item["question"], k=K))
    base_all = _agg(base_rows, "all")
    base_multi = _agg(base_rows, "multi_hop")
    print("baseline", base_all["counts"]["full_hit@5"], "multi", base_multi["counts"]["full_hit@5"])

    stats_before = copy.deepcopy(client.stats)
    t_embed = time.perf_counter()
    vecs = embed_queries(client, [q["question"] for q in questions], batch_size=32, expected_dim=dense.dim)
    embed_wall_ms = (time.perf_counter() - t_embed) * 1000.0
    stats_after = client.stats
    embed_stats = {
        k: (stats_after.get(k, 0) - stats_before.get(k, 0))
        for k in ("calls", "attempts", "retries", "failed_attempts", "prompt_tokens", "total_tokens", "cost", "list_cost", "remote_ms")
    }
    embed_stats["batch_wall_ms"] = round(embed_wall_ms, 3)
    embed_stats["query_count"] = len(vecs)
    embed_stats["dim"] = dense.dim
    print("embedded", len(vecs), "queries in", round(embed_wall_ms, 1), "ms")

    q_index = {q["id"]: i for i, q in enumerate(questions)}
    cand_rows = _evaluate(
        answerable,
        lambda item: dense_page_fill(hybrid, item["question"], vecs[q_index[item["id"]]], k=K),
    )
    # Determinism: recompute 20 multi_hop candidates and compare hits.
    det_diff: list[str] = []
    for item in [q for q in answerable if q["type"] == "multi_hop"]:
        again = dense_page_fill(hybrid, item["question"], vecs[q_index[item["id"]]], k=K)
        prev = next(r for r in cand_rows if r["id"] == item["id"])["hits"]
        if _brief(again) != prev:
            det_diff.append(item["id"])
    print("deterministic_diff", det_diff)

    cand_all = _agg(cand_rows, "all")
    cand_multi = _agg(cand_rows, "multi_hop")
    base_map = {r["id"]: r for r in base_rows}
    cand_map = {r["id"]: r for r in cand_rows}
    gained = [i for i in base_map if base_map[i]["metrics"]["full_hit@5"] < cand_map[i]["metrics"]["full_hit@5"]]
    regressed = [i for i in base_map if base_map[i]["metrics"]["full_hit@5"] > cand_map[i]["metrics"]["full_hit@5"]]
    changed = [
        {
            "id": i, "type": by_id[i]["type"],
            "base": [h["chunk_id"] for h in base_map[i]["hits"]],
            "candidate": [h["chunk_id"] for h in cand_map[i]["hits"]],
        }
        for i in base_map
        if base_map[i]["hits"] != cand_map[i]["hits"]
    ]
    base_pages = round(sum(_distinct_pages(r["hits"]) for r in base_rows) / len(base_rows), 2)
    cand_pages = round(sum(_distinct_pages(r["hits"]) for r in cand_rows) / len(cand_rows), 2)

    gates = {
        "G1_overall_full_hit@5_ge_0.7778": {
            "value": cand_all["means"]["full_hit@5"],
            "threshold": 0.7778,
            "pass": cand_all["means"]["full_hit@5"] >= 0.7778,
        },
        "G2_multi_hop_full_hit@5_ge_12_of_20": {
            "value": cand_multi["counts"]["full_hit@5"],
            "threshold": ">= 12/20",
            "pass": cand_multi["counts"]["full_hit@5"] >= 12,
        },
        "G3_overall_not_below_current_baseline": {
            "value": cand_all["counts"]["full_hit@5"],
            "baseline": base_all["counts"]["full_hit@5"],
            "pass": cand_all["counts"]["full_hit@5"] >= base_all["counts"]["full_hit@5"],
        },
        "G4_multi_hop_not_below_current_baseline": {
            "value": cand_multi["counts"]["full_hit@5"],
            "baseline": base_multi["counts"]["full_hit@5"],
            "pass": cand_multi["counts"]["full_hit@5"] >= base_multi["counts"]["full_hit@5"],
        },
        "G5_question_regressions_eq_0": {
            "value": len(regressed),
            "regressed_ids": regressed,
            "pass": len(regressed) == 0,
        },
    }
    overall_pass = all(g["pass"] for g in gates.values()) and static_ok and not det_diff
    print("gates", {k: (v["value"], v["pass"]) for k, v in gates.items()}, "overall", overall_pass)

    result = {
        "meta": {
            "experiment": "N1-P2 round 2: instructed query embedding + duplicate-slot dense page fill",
            "preregistration": "docs/literature/n1-preregistration-p2-hybrid-round2.md",
            "started_at_utc": started_at,
            "finished_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "wall_s": round(time.perf_counter() - started, 2),
            "k": K,
            "embedding_model": dense.model,
            "embedding_dim": dense.dim,
            "embedding_cache_hit": dense_cache.get("cache_hit"),
            "embedding_stats": embed_stats,
            "answer_llm_calls": 0,
        },
        "static_checks": {"frozen_hashes_ok": static_ok, "deterministic_diff_ids": det_diff},
        "baseline_current_default": {"all": base_all, "multi_hop": base_multi},
        "candidate": {"all": cand_all, "multi_hop": cand_multi},
        "per_type": {g: {"baseline": _agg(base_rows, g), "candidate": _agg(cand_rows, g)} for g in ("simple", "multi_hop", "table_timing")},
        "gates": gates,
        "overall_pass": overall_pass,
        "decision": "PASS" if overall_pass else "FAIL",
        "gained_full_hit_ids": gained,
        "regressed_full_hit_ids": regressed,
        "changed_questions": changed,
        "distinct_pages_mean": {"baseline": base_pages, "candidate": cand_pages},
    }
    (OUT_DIR / "gate_results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# N1-P2 round 2 门禁报告：指令化查询 embedding + 重复页槽位 dense 页补位",
        "",
        "- 预注册：`docs/literature/n1-preregistration-p2-hybrid-round2.md`",
        f"- 运行 UTC：{result['meta']['started_at_utc']} → {result['meta']['finished_at_utc']}，墙钟 {result['meta']['wall_s']} s；零答案 LLM 调用",
        f"- Embedding：`{dense.model}`（{dense.dim} 维，缓存命中 {dense_cache.get('cache_hit')}；批量 32 查询，{embed_stats['calls']} 次调用，batch 墙钟 {embed_stats['batch_wall_ms']} ms，tokens {embed_stats.get('prompt_tokens')}，成本 {embed_stats.get('cost')}）",
        f"- 判定：**{result['decision']}**（overall_pass={overall_pass}）",
        "",
        "## 1. 静态检查",
        f"- 冻结文件 sha256 全部一致：{static_ok}",
        f"- 确定性（20 道 multi_hop 重算 hits 一致）：{not det_diff}（diff={det_diff}）",
        "",
        "## 2. 门禁",
        "",
        "| 门禁 | 值 | 阈值/基线 | 通过 |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| G1 总体 full_hit@5 ≥ 0.7778（round 1 阈值） | {gates['G1_overall_full_hit@5_ge_0.7778']['value']} | ≥ 0.7778 | {gates['G1_overall_full_hit@5_ge_0.7778']['pass']} |",
        f"| G2 multi_hop full_hit@5 ≥ 12/20（round 1 阈值） | {gates['G2_multi_hop_full_hit@5_ge_12_of_20']['value']} | ≥ 12/20 | {gates['G2_multi_hop_full_hit@5_ge_12_of_20']['pass']} |",
        f"| G3 总体 ≥ 当前默认（{gates['G3_overall_not_below_current_baseline']['baseline']}/90） | {gates['G3_overall_not_below_current_baseline']['value']} | ≥ 基线 | {gates['G3_overall_not_below_current_baseline']['pass']} |",
        f"| G4 multi_hop ≥ 当前默认（{gates['G4_multi_hop_not_below_current_baseline']['baseline']}/20） | {gates['G4_multi_hop_not_below_current_baseline']['value']} | ≥ 基线 | {gates['G4_multi_hop_not_below_current_baseline']['pass']} |",
        f"| G5 逐题 full_hit@5 退化 = 0 | {gates['G5_question_regressions_eq_0']['value']} | = 0 | {gates['G5_question_regressions_eq_0']['pass']} |",
        "",
        "## 3. 指标对比（90 可答 / 20 multi_hop）",
        "",
        "| 组 | full_hit@5 均值 | full_hit@5 计数 | hit@5 | chunk_recall@5 | 平均不同页数 |",
        "|---|---|---|---|---|---|",
        f"| 当前默认 all | {base_all['means']['full_hit@5']:.4f} | {base_all['counts']['full_hit@5']}/90 | {base_all['means']['hit@5']:.4f} | {base_all['means']['chunk_recall@5']:.4f} | {base_pages} |",
        f"| 候选 all | {cand_all['means']['full_hit@5']:.4f} | {cand_all['counts']['full_hit@5']}/90 | {cand_all['means']['hit@5']:.4f} | {cand_all['means']['chunk_recall@5']:.4f} | {cand_pages} |",
        f"| 当前默认 multi_hop | {base_multi['means']['full_hit@5']:.4f} | {base_multi['counts']['full_hit@5']}/20 | {base_multi['means']['hit@5']:.4f} | {base_multi['means']['chunk_recall@5']:.4f} | — |",
        f"| 候选 multi_hop | {cand_multi['means']['full_hit@5']:.4f} | {cand_multi['counts']['full_hit@5']}/20 | {cand_multi['means']['hit@5']:.4f} | {cand_multi['means']['chunk_recall@5']:.4f} | — |",
        "",
        f"- 新获得 full_hit@5：{gained or '无'}；退化：{regressed or '无'}；候选改动题数 {len(changed)}",
        "",
        "## 4. 结论",
        "",
        "- 门禁通过仅说明候选在**已升级的当前默认检索**之上满足 §4 的五个条件；非盲探索、无独立留出集。",
        "- 本轮不接入默认检索（查询 embedding 在线延迟约 1.8 s/次；是否值得需另立端到端延迟预算与独立留出集评估）。",
    ]
    (OUT_DIR / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if overall_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
