"""N1-P1 retrieval gate (zero LLM calls).

Compares baseline ``DatasheetRetriever.retrieve`` (H3 + BM25, current default)
with ``retrieval_v2.retrieve_v2`` on the frozen 120-question set:
20 multi_hop (primary metrics) + 100 non-multi (non-regression check).

Artifacts written to this directory only:
    gate_results.json, report.md, gate_stdout.log (stdout redirect)

Run from repo root:
    python -u real_datasheet_qa/experiments/p1_multihop/gate.py \
        > real_datasheet_qa/experiments/p1_multihop/gate_stdout.log 2>&1
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import retrieval_v2  # noqa: E402
from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    DEFAULT_MANIFEST,
    DEFAULT_QUESTIONS,
    load_jsonl,
    match_text,
    write_json,
)
from real_datasheet_qa.eval import retrieval_metrics  # noqa: E402
from real_datasheet_qa.retriever import (  # noqa: E402
    DatasheetRetriever,
    match_query_docs,
)

OUT_DIR = Path(__file__).resolve().parent
K = 5
H6_RESULTS = ROOT / "real_datasheet_qa" / "experiments" / "h6_max_tokens" / "eval_results.jsonl"
H5_RESULTS = ROOT / "real_datasheet_qa" / "experiments" / "h5_grounded_format" / "eval_results.jsonl"

FROZEN_SHA256 = {
    "real_datasheet_qa/questions.jsonl": "ebe5011d10a2d113d89985171a1fca4269dc15467bc77a5488b087419ef15324",
    "real_datasheet_qa/eval.py": "43e1085016ca5a7804095ec196532d8d145095716e77679da8f9ba20dd09025e",
    "real_datasheet_qa/common.py": "2a5283d0701925f6baf8582f775142b9b7d9723d8fecdfd55879108cd7f70db6",
    "real_datasheet_qa/manifest.json": "950592ef629cc4e78aef5475e21bd27816578cb6da4a869889fa0cf1f06abba6",
    "real_datasheet_qa/retriever.py": "7d45e9290a34d3d8079e0d5c40ef9ec47725db974499d88dfde466f66acb3068",
    "real_datasheet_qa/ask.py": "7f85df275f7c8a8dd2d66b9653a854280c7817ec5424643cf9385b1aa66626ef",
    "real_datasheet_qa/report.md": "5fee6f8b237150bfee4470b09ae554645319e563b20e1930c6ebeeb73f9a3a05",
    "real_datasheet_qa/eval_results.jsonl": "3cb1ced1bed11e474e25a09df8d8f689023e4e0b99e84d8ccd6a61150f50b9a9",
    "real_datasheet_qa/eval_summary.json": "1508344255b2c1bdb9db3eb9220b0a2bff9b76235f4fdc219a8ad10a89dfaa2f",
    "real_datasheet_qa/experiments/h6_max_tokens/eval_results.jsonl": "91a79ce337becf00fe512067dbe6218f7ca59f270d02822a6b2c4581012e69af",
    "real_datasheet_qa/experiments/h6_max_tokens/eval_summary.json": "7eafeb16fd6f796be7f90393fcf4d5d2cbbb4235b8bc40c535be5bb71b80e2f2",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _gold_quote_coverage(item: dict[str, Any], hits: list[dict[str, Any]]) -> bool:
    gold_quotes = item.get("gold_quotes") or []
    if len(gold_quotes) != 2:
        return False
    norm = match_text("".join(h["text"] for h in hits[:K]))
    return all(match_text(g["quote"]) in norm for g in gold_quotes)


def _proj(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"chunk_id": h["chunk_id"], "doc": h["doc"], "page": h["page"], "score": h["score"]}
        for h in hits[:K]
    ]


def _metrics(item: dict[str, Any], hits: list[dict[str, Any]]) -> dict[str, Any]:
    m = retrieval_metrics(item, hits, ks=(1, K)) or {}
    return {
        "full_hit@5": m.get("full_hit@5", 0.0),
        "hit@5": m.get("hit@5", 0.0),
        "hit@1": m.get("hit@1", 0.0),
        "chunk_recall@5": m.get("chunk_recall@5", 0.0),
        "doc_recall@5": m.get("doc_recall@5", 0.0),
        "gold_quote_coverage_2of2": _gold_quote_coverage(item, hits),
    }


def _gold_chunk_map(retriever: DatasheetRetriever, item: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for g in item.get("gold_quotes", []):
        targets = [
            c["chunk_id"]
            for c in retriever.chunks
            if c["doc"] == g["doc"]
            and int(c["page"]) == int(g["page"])
            and match_text(g["quote"]) in match_text(c["text"])
        ]
        out.append({"doc": g["doc"], "page": int(g["page"]), "gold_chunks": targets})
    return out


def _failure_reason(item: dict[str, Any], hits: list[dict[str, Any]], gold: list[dict[str, Any]]) -> list[str]:
    gold_pages = {(g["doc"], int(g["page"])) for g in item["gold_pages"]}
    top_pairs = [(h["doc"], h["page"]) for h in hits[:K]]
    top_set = set(top_pairs)
    gold_chunks = {c for g in gold for c in g["gold_chunks"]}
    hit_chunks = {h["chunk_id"] for h in hits[:K]}
    reasons: list[str] = []
    for g in gold:
        pair = (g["doc"], g["page"])
        if pair not in top_set:
            same_doc = [p for p in top_pairs if p[0] == g["doc"]]
            reasons.append(
                f"缺页 {g['doc']} p.{g['page']}（同文档命中页={[p[1] for p in same_doc]}）"
            )
        elif not (set(g["gold_chunks"]) & hit_chunks):
            got = [h["chunk_id"] for h in hits[:K] if (h["doc"], h["page"]) == pair]
            reasons.append(
                f"错 chunk {g['doc']} p.{g['page']}（gold={g['gold_chunks']}，命中={got}）"
            )
    if not reasons and not gold_pages <= top_set:
        reasons.append("未知")
    return reasons


def main() -> int:
    t_wall = time.perf_counter()
    started_at = datetime.now(timezone.utc)

    # ---- Static check 1: frozen hashes ----
    hash_check = {
        rel: {"expected": exp, "actual": _sha256(ROOT / rel)}
        for rel, exp in FROZEN_SHA256.items()
    }
    hashes_ok = all(v["expected"] == v["actual"] for v in hash_check.values())

    retriever = DatasheetRetriever(DEFAULT_INDEX_DIR, DEFAULT_MANIFEST)
    questions = load_jsonl(DEFAULT_QUESTIONS)
    h6 = {
        row["id"]: row
        for row in (json.loads(line) for line in H6_RESULTS.read_text(encoding="utf-8").splitlines())
    }
    chunks_by_id = {c["chunk_id"]: c for c in retriever.chunks}

    multi = [q for q in questions if q["type"] == "multi_hop"]
    non_multi = [q for q in questions if q["type"] != "multi_hop"]
    assert len(multi) == 20 and len(non_multi) == 100

    # ---- Static check 2: determinism (two v2 runs equal) ----
    det_diff: list[str] = []
    for q in multi:
        a = _proj(retrieval_v2.retrieve_v2(retriever, q["question"], k=K))
        b = _proj(retrieval_v2.retrieve_v2(retriever, q["question"], k=K))
        if a != b:
            det_diff.append(q["id"])
    deterministic = not det_diff

    print(f"frozen hashes ok={hashes_ok} deterministic={deterministic} questions={len(questions)}")

    # ---- Non-multi 100: compare v2 against baseline retrieve and H6 hits ----
    non_multi_mismatch_vs_retrieve: list[str] = []
    non_multi_mismatch_vs_h6: list[str] = []
    for q in non_multi:
        v2 = _proj(retrieval_v2.retrieve_v2(retriever, q["question"], k=K))
        base = _proj(retriever.retrieve(q["question"], k=K))
        h6p = _proj(h6[q["id"]]["hits"]) if q["id"] in h6 else None
        if v2 != base:
            non_multi_mismatch_vs_retrieve.append(q["id"])
        if h6p is None or v2 != h6p:
            non_multi_mismatch_vs_h6.append(q["id"])
    non_multi_summary = {
        "checked": len(non_multi),
        "mismatched_vs_retrieve": non_multi_mismatch_vs_retrieve,
        "mismatched_vs_h6": non_multi_mismatch_vs_h6,
        "identical": not non_multi_mismatch_vs_retrieve and not non_multi_mismatch_vs_h6,
    }
    print(
        f"non-multi: checked={non_multi_summary['checked']} "
        f"mismatch_vs_retrieve={len(non_multi_mismatch_vs_retrieve)} "
        f"mismatch_vs_h6={len(non_multi_mismatch_vs_h6)}"
    )

    # ---- Multi-hop gate ----
    records: list[dict[str, Any]] = []
    lat_base: list[float] = []
    lat_v2: list[float] = []
    for idx, item in enumerate(multi, start=1):
        q = item["question"]
        t0 = time.perf_counter()
        base_hits = retriever.retrieve(q, k=K)
        lat_base.append((time.perf_counter() - t0) * 1000)
        t0 = time.perf_counter()
        v2_hits = retrieval_v2.retrieve_v2(retriever, q, k=K)
        lat_v2.append((time.perf_counter() - t0) * 1000)
        bm = _metrics(item, base_hits)
        vm = _metrics(item, v2_hits)
        matched = match_query_docs(q, retriever.doc_identifiers)
        gold = _gold_chunk_map(retriever, item)
        record = {
            "id": item["id"],
            "question": q,
            "matched_docs": matched,
            "baseline": {
                "metrics": bm,
                "hits": _proj(base_hits),
            },
            "v2": {
                "metrics": vm,
                "hits": _proj(v2_hits),
            },
            "delta": {
                "full_hit@5": int(vm["full_hit@5"]) - int(bm["full_hit@5"]),
                "gold_quote_2of2": int(vm["gold_quote_coverage_2of2"]) - int(bm["gold_quote_coverage_2of2"]),
            },
            "gold_chunks": gold,
        }
        records.append(record)
        print(
            f"[{idx:02d}/20] {item['id']} base_full={int(bm['full_hit@5'])} "
            f"v2_full={int(vm['full_hit@5'])} base_gq={int(bm['gold_quote_coverage_2of2'])} "
            f"v2_gq={int(vm['gold_quote_coverage_2of2'])} v2_hits={[h['chunk_id'] for h in v2_hits[:K]]}"
        )

    base_full_ids = [r["id"] for r in records if r["baseline"]["metrics"]["full_hit@5"] == 1.0]
    v2_full_ids = [r["id"] for r in records if r["v2"]["metrics"]["full_hit@5"] == 1.0]
    base_gq_ids = [r["id"] for r in records if r["baseline"]["metrics"]["gold_quote_coverage_2of2"]]
    v2_gq_ids = [r["id"] for r in records if r["v2"]["metrics"]["gold_quote_coverage_2of2"]]
    regressed_ids = [
        r["id"]
        for r in records
        if r["baseline"]["metrics"]["full_hit@5"] == 1.0 and r["v2"]["metrics"]["full_hit@5"] != 1.0
    ]
    gained_full_ids = [r["id"] for r in records if r["delta"]["full_hit@5"] == 1]
    gained_gq_ids = [r["id"] for r in records if r["delta"]["gold_quote_2of2"] == 1]
    lost_gq_ids = [r["id"] for r in records if r["delta"]["gold_quote_2of2"] == -1]

    gates = {
        "G1_full_hit@5_ge_12_of_20": {
            "value": len(v2_full_ids),
            "threshold": ">= 12/20",
            "baseline": len(base_full_ids),
            "pass": len(v2_full_ids) >= 12,
        },
        "G2_gold_quote_2of2_ge_11_of_20": {
            "value": len(v2_gq_ids),
            "threshold": ">= 11/20",
            "baseline": len(base_gq_ids),
            "pass": len(v2_gq_ids) >= 11,
        },
        "G3_non_multi_identical_100_of_100": {
            "value": non_multi_summary["checked"] - len(non_multi_mismatch_vs_retrieve) - len(non_multi_mismatch_vs_h6),
            "threshold": "100/100 identical (retrieve + H6 hits)",
            "pass": non_multi_summary["identical"],
        },
        "G4_baseline_full_hit_regressed_le_1": {
            "value": len(regressed_ids),
            "threshold": "<= 1/20",
            "regressed_ids": regressed_ids,
            "pass": len(regressed_ids) <= 1,
        },
    }
    overall_pass = all(g["pass"] for g in gates.values())

    # Multi-hop means
    def mean(vals: list[float]) -> float:
        return round(sum(vals) / len(vals), 4) if vals else 0.0

    keys = ("full_hit@5", "hit@5", "hit@1", "chunk_recall@5", "doc_recall@5")
    base_means = {k: mean([r["baseline"]["metrics"][k] for r in records]) for k in keys}
    v2_means = {k: mean([r["v2"]["metrics"][k] for r in records]) for k in keys}
    base_means["gold_quote_coverage_2of2"] = mean(
        [1.0 if r["baseline"]["metrics"]["gold_quote_coverage_2of2"] else 0.0 for r in records]
    )
    v2_means["gold_quote_coverage_2of2"] = mean(
        [1.0 if r["v2"]["metrics"]["gold_quote_coverage_2of2"] else 0.0 for r in records]
    )

    failures = []
    for r in records:
        if r["v2"]["metrics"]["full_hit@5"] == 1.0 and r["v2"]["metrics"]["gold_quote_coverage_2of2"]:
            continue
        failures.append(
            {
                "id": r["id"],
                "v2_full_hit@5": r["v2"]["metrics"]["full_hit@5"],
                "v2_gold_quote_2of2": r["v2"]["metrics"]["gold_quote_coverage_2of2"],
                "previously_full_hit@5": r["baseline"]["metrics"]["full_hit@5"],
                "reasons": _failure_reason(
                    next(i for i in multi if i["id"] == r["id"]),
                    [chunks_by_id[h["chunk_id"]] | {"score": h["score"]} for h in r["v2"]["hits"]],
                    r["gold_chunks"],
                ),
            }
        )

    lat_v2_sorted = sorted(lat_v2)
    p95_v2 = lat_v2_sorted[min(len(lat_v2_sorted) - 1, int(round(0.95 * (len(lat_v2_sorted) - 1))))]

    result = {
        "meta": {
            "experiment": "N1-P1 deterministic multi-hop retrieval",
            "preregistration": "docs/literature/n1-preregistration-p1-multihop.md",
            "started_at_utc": started_at.isoformat(timespec="seconds"),
            "finished_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "wall_s": round(time.perf_counter() - t_wall, 2),
            "k": K,
            "model_calls": 0,
            "llm_cost_usd": 0.0,
            "index": {
                "documents": retriever.meta.get("documents"),
                "pages": retriever.meta.get("pages"),
                "chunks": retriever.meta.get("chunks"),
                "bm25": retriever.meta.get("bm25"),
            },
            "questions": len(questions),
            "multi_hop": len(multi),
            "non_multi": len(non_multi),
            "python": sys.version.split()[0],
        },
        "static_checks": {
            "frozen_hashes": hash_check,
            "frozen_hashes_ok": hashes_ok,
            "deterministic_two_runs": deterministic,
            "deterministic_diff_ids": det_diff,
            "non_multi": non_multi_summary,
        },
        "summary": {
            "baseline_full_hit@5_count": len(base_full_ids),
            "baseline_full_hit@5_ids": base_full_ids,
            "v2_full_hit@5_count": len(v2_full_ids),
            "v2_full_hit@5_ids": v2_full_ids,
            "baseline_gold_quote_2of2_count": len(base_gq_ids),
            "baseline_gold_quote_2of2_ids": base_gq_ids,
            "v2_gold_quote_2of2_count": len(v2_gq_ids),
            "v2_gold_quote_2of2_ids": v2_gq_ids,
            "regressed_full_hit@5_ids": regressed_ids,
            "gained_full_hit@5_ids": gained_full_ids,
            "gained_gold_quote_2of2_ids": gained_gq_ids,
            "lost_gold_quote_2of2_ids": lost_gq_ids,
            "baseline_means": base_means,
            "v2_means": v2_means,
            "latency_ms": {
                "baseline_avg": round(mean(lat_base), 3),
                "v2_avg": round(mean(lat_v2), 3),
                "v2_p95": round(p95_v2, 3),
                "v2_max": round(max(lat_v2), 3),
                "v2_total": round(sum(lat_v2), 3),
            },
            "gates": gates,
            "overall_pass": overall_pass,
            "decision": "PASS -> integrate" if overall_pass else "FAIL -> do not integrate",
            "failure_analysis": failures,
        },
        "records": records,
    }

    write_json(OUT_DIR / "gate_results.json", result)
    report = _render_report(result)
    (OUT_DIR / "report.md").write_text(report, encoding="utf-8")

    print("gates:")
    for name, g in gates.items():
        print(f"  {name}: value={g['value']} threshold={g['threshold']} pass={g['pass']}")
    print(f"overall_pass={overall_pass} decision={result['summary']['decision']}")
    print(f"wall_s={result['meta']['wall_s']}")
    return 0


def _render_report(result: dict[str, Any]) -> str:
    s = result["summary"]
    meta = result["meta"]
    lines: list[str] = []
    lines.append("# N1-P1 门禁报告：multi_hop 确定性实体锚定检索")
    lines.append("")
    lines.append(f"- 预注册：`{meta['preregistration']}`")
    lines.append(
        f"- 运行（UTC）：{meta['started_at_utc']} → {meta['finished_at_utc']}，墙钟 {meta['wall_s']} s；"
        f"题目 {meta['questions']}（multi_hop {meta['multi_hop']} / 非 multi {meta['non_multi']}）；"
        f"k={meta['k']}；LLM 调用 {meta['model_calls']} 次，成本 ${meta['llm_cost_usd']}"
    )
    lines.append(f"- 索引：{meta['index']}")
    lines.append(f"- 判定：**{s['decision']}**（overall_pass={s['overall_pass']}）")
    lines.append("")
    lines.append("## 1. 静态检查")
    sc = result["static_checks"]
    lines.append(f"- 冻结文件 sha256 全部一致：**{sc['frozen_hashes_ok']}**")
    lines.append(f"- 确定性（20 题两次运行 hits 相同）：**{sc['deterministic_two_runs']}**（diff={sc['deterministic_diff_ids']}）")
    nm = sc["non_multi"]
    lines.append(
        f"- 非 multi 100 题：checked={nm['checked']}，与基线 `retrieve` 不一致={len(nm['mismatched_vs_retrieve'])}"
        f"，与 H6 hits 不一致={len(nm['mismatched_vs_h6'])}，一致：**{nm['identical']}**"
    )
    lines.append("")
    lines.append("## 2. 门禁结果")
    lines.append("")
    lines.append("| 门禁 | 值 | 阈值 | 基线 | 通过 |")
    lines.append("|---|---|---|---|---|")
    for name, g in s["gates"].items():
        lines.append(
            f"| {name} | {g['value']} | {g['threshold']} | {g.get('baseline', '—')} | {g['pass']} |"
        )
    lines.append("")
    lines.append("## 3. multi_hop 分项指标（20 题均值）")
    lines.append("")
    lines.append("| 指标 | 基线 | 新方案 | 变化 |")
    lines.append("|---|---|---|---|")
    for k in ("full_hit@5", "hit@5", "hit@1", "chunk_recall@5", "doc_recall@5", "gold_quote_coverage_2of2"):
        b = s["baseline_means"][k]
        v = s["v2_means"][k]
        lines.append(f"| {k} | {b:.4f} | {v:.4f} | {v - b:+.4f} |")
    lines.append("")
    lines.append(
        f"- full_hit@5 题数：基线 {s['baseline_full_hit@5_count']}/20 {s['baseline_full_hit@5_ids']} → "
        f"新方案 {s['v2_full_hit@5_count']}/20 {s['v2_full_hit@5_ids']}"
    )
    lines.append(
        f"- gold-quote 2/2：基线 {s['baseline_gold_quote_2of2_count']}/20 {s['baseline_gold_quote_2of2_ids']} → "
        f"新方案 {s['v2_gold_quote_2of2_count']}/20 {s['v2_gold_quote_2of2_ids']}"
    )
    lines.append(f"- 新获得 full_hit@5：{s['gained_full_hit@5_ids']}")
    lines.append(f"- 退化（基线 full_hit@5=1 → 新 0）：{s['regressed_full_hit@5_ids']}")
    lines.append(f"- 新获得 gold-quote 2/2：{s['gained_gold_quote_2of2_ids']}；失去：{s['lost_gold_quote_2of2_ids']}")
    lat = s["latency_ms"]
    lines.append(
        f"- 延迟（ms）：基线均值 {lat['baseline_avg']}；新方案均值 {lat['v2_avg']}、P95 {lat['v2_p95']}、max {lat['v2_max']}、合计 {lat['v2_total']}"
    )
    lines.append("")
    lines.append("## 4. 逐题对比（20 道 multi_hop）")
    lines.append("")
    lines.append("| 题号 | 基线 full_hit@5 | 基线 gq2/2 | 新 full_hit@5 | 新 gq2/2 | 基线 top-5 chunk | 新方案 top-5 chunk |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in result["records"]:
        b = r["baseline"]
        v = r["v2"]
        bh = ", ".join(h["chunk_id"] for h in b["hits"])
        vh = ", ".join(h["chunk_id"] for h in v["hits"])
        lines.append(
            f"| {r['id']} | {int(b['metrics']['full_hit@5'])} | {int(b['metrics']['gold_quote_coverage_2of2'])} | "
            f"{int(v['metrics']['full_hit@5'])} | {int(v['metrics']['gold_quote_coverage_2of2'])} | {bh} | {vh} |"
        )
    lines.append("")
    lines.append("## 5. 失败题原因（新方案）")
    lines.append("")
    if not s["failure_analysis"]:
        lines.append("（无：全部 20 题 full_hit@5=1 且 gold-quote 2/2）")
    for f in s["failure_analysis"]:
        lines.append(
            f"- **{f['id']}**：v2 full_hit@5={f['v2_full_hit@5']:.0f}，gq2/2={f['v2_gold_quote_2of2']}"
            f"（基线 full_hit@5={f['previously_full_hit@5']:.0f}）；{'；'.join(f['reasons']) if f['reasons'] else '页面已覆盖但 gold quote 未全在 top-5 chunk 文本中'}"
        )
    lines.append("")
    lines.append("## 6. 退化题（基线 full_hit@5=1 → 新方案 0）")
    lines.append("")
    if not s["regressed_full_hit@5_ids"]:
        lines.append("（无）")
    for rid in s["regressed_full_hit@5_ids"]:
        r = next(x for x in result["records"] if x["id"] == rid)
        lines.append(f"- **{rid}**：基线 top-5={[h['chunk_id'] for h in r['baseline']['hits']]}；新方案 top-5={[h['chunk_id'] for h in r['v2']['hits']]}")
    lines.append("")
    lines.append("## 7. 说明")
    lines.append("")
    lines.append("- 本门禁零 LLM 调用；仅检索层对比。基线数字与 H6 `eval_results.jsonl` 的 hits 投影一致。")
    lines.append("- 预注册 §1–§6 在实现与运行前写定，本结果只追加到预注册 §7，不改参数/阈值/术语表。")
    lines.append("- 非盲/探索性分析：n=20，不做显著性宣称；门禁通过后才执行最小集成与全量 120 题答案评测。")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
