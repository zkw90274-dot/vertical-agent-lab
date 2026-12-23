"""P2 offline retrieval ablation runner (BM25 baseline -> page expansion -> RRF -> rerank).

Does not call any answer LLM and does not modify default retrieval/QA behavior.
See ``docs/literature/n1-preregistration-p2-hybrid.md`` for the frozen protocol.

Run from repo root:
    python real_datasheet_qa/experiments/p2_hybrid/run_ablation.py --types multi_hop --limit 4
    python real_datasheet_qa/experiments/p2_hybrid/run_ablation.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    DEFAULT_MANIFEST,
    DEFAULT_QUESTIONS,
    load_jsonl,
)
from real_datasheet_qa.eval import retrieval_metrics  # noqa: E402
from real_datasheet_qa.retrieval_hybrid import (  # noqa: E402
    DEFAULT_RERANK_POOL,
    DEFAULT_RRF_DEPTH,
    EMBEDDING_BATCH_SIZE,
    EMBEDDING_DIM,
    EMBEDDING_MODEL,
    LAYERS,
    RRF_K,
    DenseIndex,
    EmbeddingClient,
    HybridRetriever,
    _write_json_atomic,
    embed_query,
    gold_quote_metrics,
)
from shared.config import load_settings  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent

RETRIEVAL_KEYS = (
    "chunk_recall@1",
    "chunk_recall@5",
    "doc_recall@1",
    "doc_recall@5",
    "hit@1",
    "hit@5",
    "full_hit@1",
    "full_hit@5",
)
SECONDARY_KEYS = (
    "gold_quotes_covered@1",
    "gold_quotes_covered@5",
    "gold_quotes_any@1",
    "gold_quotes_any@5",
)
GROUP_TYPES = ("all", "simple", "multi_hop", "table_timing")

# Frozen baseline (preregistration §1.2; 90 answerable questions).
PREREG_BASELINE_COUNTS: dict[str, dict[str, tuple[int, int]]] = {
    "all": {
        "chunk_recall@1": (56, 90),
        "chunk_recall@5": (75, 90),
        "doc_recall@1": (80, 90),
        "doc_recall@5": (90, 90),
        "hit@1": (63, 90),
        "hit@5": (80, 90),
        "full_hit@1": (49, 90),
        "full_hit@5": (70, 90),
    },
    "simple": {
        "chunk_recall@1": (33, 50),
        "chunk_recall@5": (44, 50),
        "doc_recall@1": (50, 50),
        "doc_recall@5": (50, 50),
        "hit@1": (33, 50),
        "hit@5": (44, 50),
        "full_hit@1": (33, 50),
        "full_hit@5": (44, 50),
    },
    "multi_hop": {
        "chunk_recall@1": (7, 20),
        "chunk_recall@5": (13, 20),
        "doc_recall@1": (10, 20),
        "doc_recall@5": (20, 20),
        "hit@1": (14, 20),
        "hit@5": (18, 20),
        "full_hit@1": (0, 20),
        "full_hit@5": (8, 20),
    },
    "table_timing": {
        "chunk_recall@1": (16, 20),
        "chunk_recall@5": (18, 20),
        "doc_recall@1": (20, 20),
        "doc_recall@5": (20, 20),
        "hit@1": (16, 20),
        "hit@5": (18, 20),
        "full_hit@1": (16, 20),
        "full_hit@5": (18, 20),
    },
}

FROZEN_HASHES = {
    "real_datasheet_qa/questions.jsonl": "ebe5011d10a2d113d89985171a1fca4269dc15467bc77a5488b087419ef15324",
    "real_datasheet_qa/eval.py": "43e1085016ca5a7804095ec196532d8d145095716e77679da8f9ba20dd09025e",
    "real_datasheet_qa/ask.py": "0805a8d08fb0695df39b29acc162930778bd54c76584babc3bfd00c44943c93b",
    "real_datasheet_qa/common.py": "2a5283d0701925f6baf8582f775142b9b7d9723d8fecdfd55879108cd7f70db6",
    "real_datasheet_qa/retriever.py": "7d45e9290a34d3d8079e0d5c40ef9ec47725db974499d88dfde466f66acb3068",
    "real_datasheet_qa/manifest.json": "950592ef629cc4e78aef5475e21bd27816578cb6da4a869889fa0cf1f06abba6",
    "index/real_datasheet/chunks.jsonl": "a8d7b448a0f8b0d3581949c72e358f270ac198753a4d35bdd375e3df345f2b2c",
    "index/real_datasheet/index_meta.json": "72d43b84366f8bfca42046d380e8f7c04544c444df45d4d7f210c58268fb21c7",
}
# ask.py is not used by retrieval experiments; record drift but do not fail.
CRITICAL_FROZEN = [k for k in FROZEN_HASHES if not k.endswith("ask.py")]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _latency_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "mean": 0.0, "p50": 0.0, "p95": 0.0}
    ordered = sorted(values)
    n = len(ordered)
    p95 = ordered[min(n - 1, int(round(0.95 * (n - 1))))]
    return {
        "n": n,
        "mean": round(sum(values) / n, 3),
        "p50": round(statistics.median(values), 3),
        "p95": round(p95, 3),
    }


def _baseline_metrics(
    hybrid: HybridRetriever, questions: list[dict[str, Any]]
) -> dict[str, Any]:
    buckets: dict[tuple[str, str], list[float]] = defaultdict(list)
    for item in questions:
        if item["type"] == "unanswerable":
            continue
        hits = hybrid.baseline(item["question"], k=5)
        metrics = retrieval_metrics(item, hits)
        if metrics is None:
            continue
        for key, value in metrics.items():
            buckets[(item["type"], key)].append(float(value))
            buckets[("all", key)].append(float(value))
    out: dict[str, Any] = {}
    for group in GROUP_TYPES:
        n = len(buckets[(group, "hit@5")])
        out[group] = {
            "n": n,
            "metrics": {
                key: (
                    round(sum(buckets[(group, key)]) / n, 6) if n else 0.0
                )
                for key in RETRIEVAL_KEYS
            },
            "counts": {
                key: round(sum(buckets[(group, key)]), 2) for key in RETRIEVAL_KEYS
            },
        }
    return out


def _check_frozen(baseline: dict[str, Any]) -> list[str]:
    """Compare recomputed L0 baseline with the preregistered counts."""
    problems: list[str] = []
    for group, expected in PREREG_BASELINE_COUNTS.items():
        actual = baseline[group]
        for key, (num, den) in expected.items():
            want = num / den
            got = actual["metrics"][key]
            tolerance = 0.5 / den + 1e-6
            if abs(got - want) > tolerance:
                problems.append(
                    f"baseline drift {group}.{key}: got {got:.4f}, prereg {want:.4f}"
                )
    return problems


def _select_questions(
    questions: list[dict[str, Any]],
    limit: int | None,
    types: list[str] | None,
) -> tuple[list[dict[str, Any]], bool]:
    pool = [
        item
        for item in questions
        if not types or item["type"] in types
    ]
    if limit is None:
        return pool, not types
    answerable = [item for item in pool if item["type"] != "unanswerable"]
    unanswerable = [item for item in pool if item["type"] == "unanswerable"]
    selected = answerable[: max(0, limit)]
    if len(selected) < limit:
        selected += unanswerable[: limit - len(selected)]
    return selected, False


def _secondary_agg(
    per_question: list[dict[str, Any]],
    layer: str,
    group: str,
    variant: str,
) -> dict[str, Any]:
    values: list[dict[str, float]] = []
    for record in per_question:
        if record["type"] == "unanswerable":
            continue
        if group != "all" and record["type"] != group:
            continue
        sec = record["layers"][layer]["secondary"]
        if sec and sec.get(variant):
            values.append(sec[variant])
    n = len(values)
    return {
        "n_questions_with_quotes": n,
        "means": {
            key: round(sum(v[key] for v in values) / n, 6) if n else 0.0
            for key in SECONDARY_KEYS
        },
        "counts": {
            key: round(sum(v[key] for v in values), 2) for key in SECONDARY_KEYS
        },
    }


def _summarize_layer(
    per_question: list[dict[str, Any]],
    layer: str,
    retrieval_latencies: dict[str, list[float]],
    total_latencies: dict[str, list[float]],
) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for group in GROUP_TYPES:
        rows: list[dict[str, float]] = []
        for record in per_question:
            if record["type"] == "unanswerable":
                continue
            if group != "all" and record["type"] != group:
                continue
            metrics = record["layers"][layer]["retrieval"]
            if metrics is not None:
                rows.append(metrics)
        n = len(rows)
        summary[group] = {
            "n": n,
            "means": {
                key: round(sum(r[key] for r in rows) / n, 6) if n else 0.0
                for key in RETRIEVAL_KEYS
            },
            "counts": {
                key: round(sum(r[key] for r in rows), 2) for key in RETRIEVAL_KEYS
            },
        }
    return {
        "summary": summary,
        "secondary": {
            group: {
                "seed_only": _secondary_agg(per_question, layer, group, "seed"),
                "expanded": _secondary_agg(per_question, layer, group, "expanded"),
            }
            for group in GROUP_TYPES
        },
        "latency_ms": {
            "retrieval": _latency_stats(retrieval_latencies[layer]),
            "total": _latency_stats(total_latencies[layer]),
        },
        "embedding_calls_per_query": 0 if layer in ("L0_baseline", "L1_page_expansion") else 1,
    }


def _fmt(value: float) -> str:
    return f"{value:.4f}"


def _fmt_count(value: float) -> str:
    return str(int(value)) if abs(value - round(value)) < 1e-9 else f"{value:.1f}"


def _build_report(results: dict[str, Any], initial_build: dict[str, Any] | None = None) -> str:
    meta = results["meta"]
    layers = results["layers"]
    gate = results["gate"]
    base = results["baseline_recomputed"]
    layers_order = list(LAYERS)
    lines: list[str] = []
    lines.append("# N1-P2 离线检索消融报告：混合检索（BM25+dense）+ 同页扩展 + embedding 相似度重排")
    lines.append("")
    lines.append("> 由 `real_datasheet_qa/experiments/p2_hybrid/run_ablation.py` 依据预注册 "
                 "`docs/literature/n1-preregistration-p2-hybrid.md` 生成；未调用答案 LLM，未改默认行为。")
    lines.append("")
    lines.append("## 0. 运行信息与结论")
    lines.append("")
    lines.append(f"- 运行时间（UTC）：{meta['run_start_utc']} → {meta['run_end_utc']}，墙钟 {meta['wall_seconds']:.1f} s")
    lines.append(f"- 题目：{meta['n_selected']} 题（含 {meta['n_selected_answerable']} 可答；全库 120 题 90 可答）；k=5；无答案 LLM 调用")
    lines.append(f"- 检索基线：BM25（k1=1.5, b=0.75）+ H3 实体路由；索引 30 docs / 2527 pages / 5940 chunks")
    lines.append(f"- embedding：`{meta['embedding_model']}`（{meta['embedding_dim']} 维；批量 {meta['embedding_batch_size']}）；"
                 f"缓存 `{meta['cache_path']}`（cache_hit={meta['cache_hit']}）")
    lines.append(f"- 参数：RRF k={RRF_K}，候选深度={DEFAULT_RRF_DEPTH}，重排候选池={DEFAULT_RERANK_POOL}；"
                 "L3 为 embedding 余弦相似度重排（bi-encoder），**不是 cross-encoder**（网关无专用 rerank 模型）")
    lines.append(f"- 冻结基线复核：{'一致' if not results['frozen_check']['problems'] else '不一致'}；"
                 f"文件哈希漂移：{results['frozen_check']['hash_drift'] or '无'}"
                 + ("（仅 `ask.py` 被并行会话改动；本实验不读取/不使用它，其余关键文件无漂移）"
                    if results["frozen_check"]["hash_drift"] == ["real_datasheet_qa/ask.py"] else ""))
    lines.append("")
    g1 = gate["criteria"]["G1_full_hit_at_5_not_below_baseline"]
    g2 = gate["criteria"]["G2_multi_hop_full_hit_at_5_ge_12_of_20"]
    lines.append(f"**门禁（候选层 {gate['candidate_layer']}）**：{'通过' if gate['passed'] else '不通过'}。")
    lines.append(f"- G1 总体 full_hit@5 ≥ 基线 0.7778（70/90）：实际 {g1['actual']:.4f}（{g1['count']}/90）→ {'达标' if g1['passed'] else '未达标'}")
    lines.append(f"- G2 multi_hop full_hit@5 ≥ 12/20（0.6000）：实际 {g2['actual']:.4f}（{g2['count']}/20）→ {'达标' if g2['passed'] else '未达标'}")
    if not gate["passed"]:
        lines.append("- 按预注册：门禁不通过只记录事实，**不调参、不追加试验层**；中间层仅作探索性对照。")
    lines.append("")
    lines.append("## 1. 各层主指标（全部可答题，n=90 或所选子集）")
    lines.append("")
    header = "| 层 | " + " | ".join(RETRIEVAL_KEYS) + " |"
    lines.append(header)
    lines.append("|---|" + "---|" * len(RETRIEVAL_KEYS))
    for layer in layers_order:
        s = layers[layer]["summary"]["all"]
        lines.append(
            f"| {layer} | " + " | ".join(_fmt(s["means"][k]) for k in RETRIEVAL_KEYS) + " |"
        )
    lines.append("")
    lines.append("计数（all）：")
    lines.append("")
    lines.append("| 层 | n | chunk_recall@1 | chunk_recall@5 | doc_recall@1 | doc_recall@5 | hit@1 | hit@5 | full_hit@1 | full_hit@5 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for layer in layers_order:
        s = layers[layer]["summary"]["all"]
        cells = [_fmt_count(s['counts'][k]) for k in RETRIEVAL_KEYS]
        lines.append(f"| {layer} | {s['n']} | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("## 2. 分类型指标")
    lines.append("")
    for group in ("simple", "multi_hop", "table_timing"):
        s0 = layers["L0_baseline"]["summary"][group]
        lines.append(f"### {group}（n={s0['n']}）")
        lines.append("")
        lines.append("| 层 | " + " | ".join(RETRIEVAL_KEYS) + " | full_hit@5 计数 | hit@5 计数 |")
        lines.append("|---|" + "---|" * (len(RETRIEVAL_KEYS) + 2))
        for layer in layers_order:
            s = layers[layer]["summary"][group]
            n = s["n"] or 1
            counts = [_fmt_count(s['counts'][k]) for k in RETRIEVAL_KEYS]
            lines.append(
                f"| {layer} | " + " | ".join(_fmt(s["means"][k]) for k in RETRIEVAL_KEYS)
                + f" | {counts[-1]}/{s['n']} | {counts[5]}/{s['n']} |"
            )
        lines.append("")
    lines.append("## 3. 次要指标：gold quote 覆盖率（独立于 eval.py，不参与门禁）")
    lines.append("")
    lines.append("seed-only = 仅命中 chunk 的 `text`；expanded = 附加同页相邻块的 `expanded_text`（L0 无扩展字段，按 seed 计）。")
    lines.append("")
    for group in ("all", "multi_hop"):
        lines.append(f"### {group}")
        lines.append("")
        lines.append("| 层 | 文本 | gold_quotes_covered@1 | gold_quotes_covered@5 | gold_quotes_any@1 | gold_quotes_any@5 | n(有 quote) |")
        lines.append("|---|---|---|---|---|---|---|")
        for layer in layers_order:
            for variant, label in (("seed_only", "seed-only"), ("expanded", "expanded")):
                sec = layers[layer]["secondary"][group][variant]
                lines.append(
                    f"| {layer} | {label} | "
                    + " | ".join(_fmt(sec["means"][k]) for k in SECONDARY_KEYS)
                    + f" | {sec['n_questions_with_quotes']} |"
                )
        lines.append("")
    lines.append("## 4. 延迟、embedding 调用与成本")
    lines.append("")
    lines.append("| 层 | embedding 调用/题 | 检索 mean ms | 检索 p50 ms | 检索 p95 ms | 合计 mean ms | 合计 p50 ms | 合计 p95 ms |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for layer in layers_order:
        lat = layers[layer]["latency_ms"]
        lines.append(
            f"| {layer} | {layers[layer]['embedding_calls_per_query']} | "
            f"{lat['retrieval']['mean']} | {lat['retrieval']['p50']} | {lat['retrieval']['p95']} | "
            f"{lat['total']['mean']} | {lat['total']['p50']} | {lat['total']['p95']} |"
        )
    lines.append("")
    qe = results["query_embedding"]
    lines.append(f"- 查询期 embedding：共享 1 次/题（L2 与 L3 复用同一查询向量）；实际调用 {qe['calls']} 次，"
                 f"HTTP 尝试 {qe['attempts']}，重试 {qe['retries']}，失败尝试 {qe['failed_attempts']}；"
                 f"prompt_tokens={qe['prompt_tokens']}，网关报告 cost={qe['cost']}，opencode.list_cost={qe['list_cost']:.8f}；"
                 f"embedding 延迟 mean/p95={qe['latency_ms']['mean']}/{qe['latency_ms']['p95']} ms")
    lines.append(f"- 合计延迟口径：L0/L1 = 纯检索（无 embedding）；L2/L3 = 检索 + 共享查询 embedding 延迟。")
    b = results["index_build"]
    lines.append(f"- 索引 embedding（本次运行）：cache_hit={b.get('cache_hit')}，"
                 f"模型 {b.get('model')}，维度 {b.get('dim')}，chunks={b.get('count')}；"
                 f"本次远程批次数={b.get('remote_calls', 0)}，复用 partial={b.get('batches_from_partial', 0)}，"
                 f"HTTP 尝试={b.get('attempts', 0)}，重试={b.get('retries', 0)}，失败尝试={b.get('failed_attempts', 0)}，"
                 f"prompt_tokens={b.get('prompt_tokens', 0)}，cost={b.get('cost', 0.0)}，"
                 f"opencode.list_cost={b.get('list_cost', 0.0):.8f}，建索引墙钟={b.get('build_wall_ms', 0.0)/1000:.1f} s")
    lines.append(f"- 全量墙钟：{meta['wall_seconds']:.1f} s；运行时 {meta['python']} / numpy {meta['numpy']}。")
    if initial_build:
        cache_path = initial_build.get("cache_path", "")
        cache_size = ""
        if cache_path and Path(cache_path).is_file():
            cache_size = f"，缓存文件 {Path(cache_path).stat().st_size / (1 << 20):.2f} MB"
        lines.append(
            f"- 索引 embedding 初始构建（smoke 运行实际远程构建，全量运行复用缓存 cache_hit=True，0 远程调用）："
            f"chunks={initial_build.get('count')}，批次数={initial_build.get('batches_total')}，"
            f"remote_calls={initial_build.get('remote_calls', 0)}，attempts={initial_build.get('attempts', 0)}，"
            f"retries={initial_build.get('retries', 0)}，failed_attempts={initial_build.get('failed_attempts', 0)}，"
            f"prompt_tokens={initial_build.get('prompt_tokens', 0)}，cost={initial_build.get('cost', 0.0)}，"
            f"opencode.list_cost={initial_build.get('list_cost', 0.0):.8f}，"
            f"build_wall={initial_build.get('build_wall_ms', 0.0)/1000:.1f} s{cache_size}"
        )
    lines.append("")
    lines.append("## 5. 门禁（预注册 §4，唯一正式判定）")
    lines.append("")
    lines.append(f"- 候选层 `{gate['candidate_layer']}`；结论：**{'通过' if gate['passed'] else '不通过'}**。")
    lines.append(f"- G1：L3 总体 full_hit@5 = {g1['actual']:.4f}（{g1['count']}/90），要求 ≥ baseline 0.7778（70/90）→ {'通过' if g1['passed'] else '未通过'}")
    lines.append(f"- G2：L3 multi_hop full_hit@5 = {g2['actual']:.4f}（{g2['count']}/20），要求 ≥ 12/20 → {'通过' if g2['passed'] else '未通过'}")
    lines.append("- 探索性（不替代正式判定）：")
    for layer, e in gate["exploratory_by_layer"].items():
        lines.append(
            f"  - {layer}: 总体 full_hit@5 {e['full_hit_at_5']:.4f}（{e['full_hit_count']}/90），"
            f"multi_hop {e['multi_hop_full_hit_at_5']:.4f}（{e['multi_hop_count']}/20），"
            f"G1 {'✓' if e['G1'] else '✗'} / G2 {'✓' if e['G2'] else '✗'}"
        )
    lines.append("")
    lines.append("## 6. 与 P1 多跳检索方案的叠加性说明（未实测）")
    lines.append("")
    lines.append("- P1（另一独立会话，`retrieval_v2.py` / `experiments/p1_multihop`）与本实验并行；写定本预注册时尚无 `n1-preregistration-p1-multihop.md`。"
                 "本实验未读取、未修改 P1 目录，也未共享参数，因此**不能宣称组合效果**。")
    lines.append("- 结构上可叠加点：`retrieval_hybrid` 的 L2/L3 是「查询文本 + 查询向量 → 排序列表」的纯排序层，"
                 "其 `rrf_fuse` 可合并任意多条排名列表；若 P1 在查询侧生成多条子查询/改写，可把每条子查询分别送入 BM25 或本模块 RRF 再统一 RRF 融合。"
                 "若 P1 修改的是检索器实现（`retrieval_v2.py`），需另写适配层并单独预注册评测，不能默认兼容。")
    lines.append("- L1 页扩展仅在各命中上附加同页相邻块 `expanded_text`（不改变排名），与排名层正交，理论上可叠加到 P1 输出，但同样未实测。")
    lines.append("- 叠加前需注意：本轮 L1 在 `eval.py` 页对级指标上结构性恒等于 L0；若下游使用 `expanded_text`，需另行验证答案/引用指标。")
    lines.append("")
    lines.append("## 7. 局限与未做事项")
    lines.append("")
    lines.append("- 非盲、探索性：同一 120 题已多次使用；simple n=50、multi_hop n=20、table_timing n=20，不做显著性宣称、不外推。")
    lines.append("- 无 cross-encoder/专用 rerank 模型：L3 只是同空间 bi-encoder 余弦重排，不能等同于交叉编码器重排。")
    lines.append("- 查询与文档均直接用 `qwen3-embedding-8b` 无 instruction 前缀；`match_text` 口径的 gold quote 覆盖仅为次要诊断。")
    lines.append("- 未改默认 `retriever.py`/`ask.py`/`eval.py`/`questions.jsonl`；未调用答案 LLM，未做端到端答案评测；未测候选深度/RRF 权重/重排池的敏感性（预注册禁止调参）。")
    lines.append("- 未覆盖对 30 道 unanswerable 的拒答行为变化（本实验只有检索指标；unanswerable 仅计入延迟与调用统计）。")
    lines.append("- 依赖未做 PDF 读取、未核验 chunk 边界以外的版面结构。")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P2 offline hybrid retrieval ablation.")
    parser.add_argument("--index", default=str(DEFAULT_INDEX_DIR))
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--limit", type=int, default=None, help="first N answerable questions")
    parser.add_argument("--types", default=None, help="comma-separated question types")
    parser.add_argument("--embed-batch-size", type=int, default=EMBEDDING_BATCH_SIZE)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    started_at = time.perf_counter()
    run_start_utc = _utcnow()
    index_dir = Path(args.index)
    questions_path = Path(args.questions)
    manifest_path = Path(args.manifest)
    types = [t.strip() for t in args.types.split(",") if t.strip()] if args.types else None
    questions = load_jsonl(questions_path)
    selected, is_full = _select_questions(questions, args.limit, types)
    if not selected:
        raise SystemExit("no questions selected")
    out_json = Path(args.out) if args.out else OUT_DIR / (
        "ablation_results.json" if is_full else "smoke_results.json"
    )

    # Frozen-file verification.
    actual_hashes = {
        rel: (_sha256(ROOT / rel) if (ROOT / rel).is_file() else "MISSING")
        for rel in FROZEN_HASHES
    }
    drift = [
        rel for rel, expected in FROZEN_HASHES.items() if actual_hashes[rel] != expected
    ]
    critical_drift = [rel for rel in drift if rel in CRITICAL_FROZEN]
    if critical_drift:
        raise SystemExit(
            "frozen file hash mismatch (refusing to run): " + ", ".join(critical_drift)
        )

    settings = load_settings()
    chunks = load_jsonl(index_dir / "chunks.jsonl")
    print(f"[p2] questions={len(questions)} selected={len(selected)} full={is_full} "
          f"chunks={len(chunks)} model={EMBEDDING_MODEL}", flush=True)

    # Ensure dense cache (resume-aware; cached across smoke/full).
    with EmbeddingClient(settings, model=EMBEDDING_MODEL) as build_client:
        dense = DenseIndex.build_or_load(
            index_dir,
            chunks,
            build_client,
            model=EMBEDDING_MODEL,
            batch_size=args.embed_batch_size,
            expected_dim=EMBEDDING_DIM,
            log=lambda msg: print(msg, flush=True),
        )
    print(f"[p2] dense ready: cache_hit={dense.stats.get('cache_hit')} "
          f"count={dense.n_chunks} dim={dense.dim}", flush=True)

    hybrid = HybridRetriever(index_dir, manifest_path, dense_index=dense)
    baseline_all = _baseline_metrics(hybrid, questions)
    problems = _check_frozen(baseline_all)
    frozen_check = {
        "baseline_matches_prereg": not problems,
        "problems": problems,
        "hash_drift": drift,
        "hashes": actual_hashes,
    }
    if problems:
        print("[p2] WARNING baseline differs from prereg: " + "; ".join(problems), flush=True)

    meta: dict[str, Any] = {
        "protocol": "docs/literature/n1-preregistration-p2-hybrid.md",
        "run_start_utc": run_start_utc,
        "command_argv": sys.argv[1:],
        "mode": "full" if is_full else "subset",
        "selected_types": types,
        "limit": args.limit,
        "n_selected": len(selected),
        "n_selected_answerable": sum(1 for q in selected if q["type"] != "unanswerable"),
        "n_selected_by_type": {
            t: sum(1 for q in selected if q["type"] == t)
            for t in ("simple", "multi_hop", "table_timing", "unanswerable")
        },
        "embedding_model": EMBEDDING_MODEL,
        "embedding_dim": dense.dim,
        "embedding_batch_size": args.embed_batch_size,
        "cache_path": dense.stats.get("cache_path"),
        "cache_hit": bool(dense.stats.get("cache_hit")),
        "params": {
            "rrf_k": RRF_K,
            "candidate_depth": DEFAULT_RRF_DEPTH,
            "rerank_pool": DEFAULT_RERANK_POOL,
            "rerank_method": "bi-encoder cosine similarity (not cross-encoder)",
            "k": 5,
        },
        "python": platform.python_version(),
        "numpy": np.__version__,
        "index_counts": {
            "chunks": len(chunks),
            "pages": (
                sum(1 for _ in (index_dir / "pages.jsonl").open(encoding="utf-8"))
                if (index_dir / "pages.jsonl").is_file()
                else 0
            ),
        },
    }
    if is_full:
        _write_json_atomic(
            OUT_DIR / "pre_run.json",
            {
                "written_utc": _utcnow(),
                "meta": meta,
                "frozen_check": frozen_check,
                "index_build": dense.stats,
            },
        )
        print(f"[p2] wrote {OUT_DIR / 'pre_run.json'}", flush=True)

    # Measurement loop.
    per_question: list[dict[str, Any]] = []
    ret_lat: dict[str, list[float]] = {layer: [] for layer in LAYERS}
    tot_lat: dict[str, list[float]] = {layer: [] for layer in LAYERS}
    embed_lat: list[float] = []

    with EmbeddingClient(settings, model=EMBEDDING_MODEL) as query_client:
        for seq, item in enumerate(selected, start=1):
            q = item["question"]
            layer_records: dict[str, Any] = {}
            q_embed_ms = 0.0

            t0 = time.perf_counter()
            hits0 = hybrid.baseline(q, k=5)
            lat0 = (time.perf_counter() - t0) * 1000.0
            layer_records["L0_baseline"] = hits0
            ret_lat["L0_baseline"].append(lat0)
            tot_lat["L0_baseline"].append(lat0)

            t0 = time.perf_counter()
            hits1 = hybrid.page_expansion(q, k=5)
            lat1 = (time.perf_counter() - t0) * 1000.0
            layer_records["L1_page_expansion"] = hits1
            ret_lat["L1_page_expansion"].append(lat1)
            tot_lat["L1_page_expansion"].append(lat1)

            t0 = time.perf_counter()
            qvec, _ = embed_query(query_client, q, expected_dim=dense.dim)
            q_embed_ms = (time.perf_counter() - t0) * 1000.0
            embed_lat.append(q_embed_ms)

            t0 = time.perf_counter()
            hits2 = hybrid.rrf(q, qvec, k=5)
            lat2 = (time.perf_counter() - t0) * 1000.0
            layer_records["L2_rrf"] = hits2
            ret_lat["L2_rrf"].append(lat2)
            tot_lat["L2_rrf"].append(lat2 + q_embed_ms)

            t0 = time.perf_counter()
            hits3 = hybrid.rerank(q, qvec, k=5)
            lat3 = (time.perf_counter() - t0) * 1000.0
            layer_records["L3_rerank"] = hits3
            ret_lat["L3_rerank"].append(lat3)
            tot_lat["L3_rerank"].append(lat3 + q_embed_ms)

            layers_out: dict[str, Any] = {}
            for layer in LAYERS:
                hits = layer_records[layer]
                metrics = retrieval_metrics(item, hits)
                secondary = None
                if metrics is not None:
                    seed = gold_quote_metrics(item, hits, text_field="text")
                    expanded = gold_quote_metrics(item, hits, text_field="expanded_text")
                    secondary = {"seed": seed, "expanded": expanded}
                layers_out[layer] = {
                    "hits": [
                        {
                            "chunk_id": h["chunk_id"],
                            "doc": h["doc"],
                            "page": int(h["page"]),
                        }
                        for h in hits
                    ],
                    "retrieval": metrics,
                    "secondary": secondary,
                    "retrieval_ms": round(
                        {
                            "L0_baseline": lat0,
                            "L1_page_expansion": lat1,
                            "L2_rrf": lat2,
                            "L3_rerank": lat3,
                        }[layer],
                        3,
                    ),
                }
            per_question.append(
                {
                    "id": item.get("id"),
                    "type": item["type"],
                    "embedding_ms": round(q_embed_ms, 3),
                    "layers": layers_out,
                }
            )
            if seq == 1 or seq % 10 == 0 or seq == len(selected):
                print(f"[p2] {seq}/{len(selected)} {item.get('id')} "
                      f"L0={lat0:.2f}ms L1={lat1:.2f}ms L2={lat2:.2f}ms "
                      f"L3={lat3:.2f}ms embed={q_embed_ms:.1f}ms", flush=True)
        query_stats = dict(query_client.stats)

    layers: dict[str, Any] = {
        layer: _summarize_layer(per_question, layer, ret_lat, tot_lat)
        for layer in LAYERS
    }

    # Formal gate on L3 (prereg §4).
    l3_all = layers["L3_rerank"]["summary"]["all"]
    l3_multi = layers["L3_rerank"]["summary"]["multi_hop"]
    g1_count = int(round(l3_all["counts"]["full_hit@5"]))
    g2_count = int(round(l3_multi["counts"]["full_hit@5"]))
    g1_actual = l3_all["means"]["full_hit@5"]
    g2_actual = l3_multi["means"]["full_hit@5"]
    # Only a full run (90 answerable) can satisfy the preregistered gate.
    gate_evaluable = len(selected) == len(questions) or (
        sum(1 for q in selected if q["type"] != "unanswerable") == 90
    )
    g1_pass = bool(gate_evaluable and g1_count >= 70)
    g2_pass = bool(gate_evaluable and g2_count >= 12)
    exploratory: dict[str, Any] = {}
    for layer in LAYERS:
        s_all = layers[layer]["summary"]["all"]
        s_multi = layers[layer]["summary"]["multi_hop"]
        c_all = int(round(s_all["counts"]["full_hit@5"]))
        c_multi = int(round(s_multi["counts"]["full_hit@5"]))
        exploratory[layer] = {
            "full_hit_at_5": s_all["means"]["full_hit@5"],
            "full_hit_count": c_all,
            "multi_hop_full_hit_at_5": s_multi["means"]["full_hit@5"],
            "multi_hop_count": c_multi,
            "G1": bool(c_all >= 70 and gate_evaluable),
            "G2": bool(c_multi >= 12 and gate_evaluable),
        }
    gate = {
        "candidate_layer": "L3_rerank",
        "evaluable": gate_evaluable,
        "criteria": {
            "G1_full_hit_at_5_not_below_baseline": {
                "threshold": 70 / 90,
                "actual": g1_actual,
                "count": g1_count,
                "n": 90,
                "passed": g1_pass,
            },
            "G2_multi_hop_full_hit_at_5_ge_12_of_20": {
                "threshold": 0.6,
                "actual": g2_actual,
                "count": g2_count,
                "n": 20,
                "passed": g2_pass,
            },
        },
        "passed": bool(g1_pass and g2_pass),
        "exploratory_by_layer": exploratory,
    }

    run_end_utc = _utcnow()
    wall_seconds = time.perf_counter() - started_at
    meta["run_end_utc"] = run_end_utc
    meta["wall_seconds"] = round(wall_seconds, 3)

    index_build = dict(dense.stats)

    # Drop unused per-question embedding latency list from aggregate; keep stats.
    query_embedding = {
        "model": EMBEDDING_MODEL,
        "calls": int(query_stats.get("calls", 0)),
        "attempts": int(query_stats.get("attempts", 0)),
        "retries": int(query_stats.get("retries", 0)),
        "failed_attempts": int(query_stats.get("failed_attempts", 0)),
        "prompt_tokens": int(query_stats.get("prompt_tokens", 0)),
        "total_tokens": int(query_stats.get("total_tokens", 0)),
        "cost": float(query_stats.get("cost", 0.0)),
        "list_cost": float(query_stats.get("list_cost", 0.0)),
        "latency_ms": _latency_stats(embed_lat),
        "per_layer_calls_per_query": {
            "L0_baseline": 0,
            "L1_page_expansion": 0,
            "L2_rrf": 1,
            "L3_rerank": 1,
        },
        "note": "one query embedding per question, shared by L2 and L3",
    }

    results = {
        "meta": meta,
        "frozen_check": frozen_check,
        "baseline_recomputed_full": baseline_all,
        "baseline_recomputed": baseline_all,
        "index_build": index_build,
        "params": meta["params"],
        "layers": layers,
        "query_embedding": query_embedding,
        "gate": gate,
        "per_question": per_question,
    }
    _write_json_atomic(out_json, results)
    print(f"[p2] wrote {out_json}", flush=True)

    if is_full:
        initial_build = None
        smoke_path = OUT_DIR / "smoke_results.json"
        if dense.stats.get("cache_hit") and smoke_path.is_file():
            try:
                smoke_data = json.loads(smoke_path.read_text(encoding="utf-8"))
                candidate = smoke_data.get("index_build") or {}
                if candidate.get("cache_hit") is False:
                    initial_build = candidate
            except (OSError, json.JSONDecodeError):
                initial_build = None
        report_path = OUT_DIR / "report.md"
        report_path.write_text(
            _build_report(results, initial_build=initial_build),
            encoding="utf-8",
            newline="\n",
        )
        print(f"[p2] wrote {report_path}", flush=True)
        print(f"[p2] GATE passed={gate['passed']} "
              f"G1={g1_count}/90 G2={g2_count}/20", flush=True)
    else:
        for layer in LAYERS:
            s = layers[layer]["summary"]["all"]
            print(f"[smoke] {layer}: full_hit@5={s['means']['full_hit@5']:.4f} "
                  f"chunk_recall@5={s['means']['chunk_recall@5']:.4f} "
                  f"lat_total_mean={layers[layer]['latency_ms']['total']['mean']}ms",
                  flush=True)
        print(f"[smoke] query embedding calls={query_embedding['calls']} "
              f"prompt_tokens={query_embedding['prompt_tokens']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
