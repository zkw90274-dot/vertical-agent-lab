# N1-P2 离线检索消融报告：混合检索（BM25+dense）+ 同页扩展 + embedding 相似度重排

> 由 `real_datasheet_qa/experiments/p2_hybrid/run_ablation.py` 依据预注册 `docs/literature/n1-preregistration-p2-hybrid.md` 生成；未调用答案 LLM，未改默认行为。

## 0. 运行信息与结论

- 运行时间（UTC）：2026-12-23T17:24:31+00:00 → 2026-12-23T17:28:09+00:00，墙钟 218.4 s
- 题目：120 题（含 90 可答；全库 120 题 90 可答）；k=5；无答案 LLM 调用
- 检索基线：BM25（k1=1.5, b=0.75）+ H3 实体路由；索引 30 docs / 2527 pages / 5940 chunks
- embedding：`opencode-go/qwen3-embedding-8b`（4096 维；批量 64）；缓存 `<REPO>/index\real_datasheet\embeddings\opencode-go_qwen3-embedding-8b.a8d7b448a0f8b0d3.f16.npy`（cache_hit=True）
- 参数：RRF k=60，候选深度=50，重排候选池=10；L3 为 embedding 余弦相似度重排（bi-encoder），**不是 cross-encoder**（网关无专用 rerank 模型）
- 冻结基线复核：一致；文件哈希漂移：['real_datasheet_qa/ask.py']（仅 `ask.py` 被并行会话改动；本实验不读取/不使用它，其余关键文件无漂移）

**门禁（候选层 L3_rerank）**：不通过。
- G1 总体 full_hit@5 ≥ 基线 0.7778（70/90）：实际 0.7222（65/90）→ 未达标
- G2 multi_hop full_hit@5 ≥ 12/20（0.6000）：实际 0.3000（6/20）→ 未达标
- 按预注册：门禁不通过只记录事实，**不调参、不追加试验层**；中间层仅作探索性对照。

## 1. 各层主指标（全部可答题，n=90 或所选子集）

| 层 | chunk_recall@1 | chunk_recall@5 | doc_recall@1 | doc_recall@5 | hit@1 | hit@5 | full_hit@1 | full_hit@5 |
|---|---|---|---|---|---|---|---|---|
| L0_baseline | 0.6222 | 0.8333 | 0.8889 | 1.0000 | 0.7000 | 0.8889 | 0.5444 | 0.7778 |
| L1_page_expansion | 0.6222 | 0.8333 | 0.8889 | 1.0000 | 0.7000 | 0.8889 | 0.5444 | 0.7778 |
| L2_rrf | 0.5778 | 0.8556 | 0.8889 | 1.0000 | 0.6556 | 0.9111 | 0.5000 | 0.8000 |
| L3_rerank | 0.5278 | 0.7944 | 0.8889 | 0.9722 | 0.5667 | 0.8667 | 0.4889 | 0.7222 |

计数（all）：

| 层 | n | chunk_recall@1 | chunk_recall@5 | doc_recall@1 | doc_recall@5 | hit@1 | hit@5 | full_hit@1 | full_hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| L0_baseline | 90 | 56 | 75 | 80 | 90 | 63 | 80 | 49 | 70 |
| L1_page_expansion | 90 | 56 | 75 | 80 | 90 | 63 | 80 | 49 | 70 |
| L2_rrf | 90 | 52 | 77 | 80 | 90 | 59 | 82 | 45 | 72 |
| L3_rerank | 90 | 47.5 | 71.5 | 80 | 87.5 | 51 | 78 | 44 | 65 |

## 2. 分类型指标

### simple（n=50）

| 层 | chunk_recall@1 | chunk_recall@5 | doc_recall@1 | doc_recall@5 | hit@1 | hit@5 | full_hit@1 | full_hit@5 | full_hit@5 计数 | hit@5 计数 |
|---|---|---|---|---|---|---|---|---|---|---|
| L0_baseline | 0.6600 | 0.8800 | 1.0000 | 1.0000 | 0.6600 | 0.8800 | 0.6600 | 0.8800 | 44/50 | 44/50 |
| L1_page_expansion | 0.6600 | 0.8800 | 1.0000 | 1.0000 | 0.6600 | 0.8800 | 0.6600 | 0.8800 | 44/50 | 44/50 |
| L2_rrf | 0.6400 | 0.9000 | 1.0000 | 1.0000 | 0.6400 | 0.9000 | 0.6400 | 0.9000 | 45/50 | 45/50 |
| L3_rerank | 0.6600 | 0.8400 | 1.0000 | 1.0000 | 0.6600 | 0.8400 | 0.6600 | 0.8400 | 42/50 | 42/50 |

### multi_hop（n=20）

| 层 | chunk_recall@1 | chunk_recall@5 | doc_recall@1 | doc_recall@5 | hit@1 | hit@5 | full_hit@1 | full_hit@5 | full_hit@5 计数 | hit@5 计数 |
|---|---|---|---|---|---|---|---|---|---|---|
| L0_baseline | 0.3500 | 0.6500 | 0.5000 | 1.0000 | 0.7000 | 0.9000 | 0.0000 | 0.4000 | 8/20 | 18/20 |
| L1_page_expansion | 0.3500 | 0.6500 | 0.5000 | 1.0000 | 0.7000 | 0.9000 | 0.0000 | 0.4000 | 8/20 | 18/20 |
| L2_rrf | 0.3500 | 0.7000 | 0.5000 | 1.0000 | 0.7000 | 0.9500 | 0.0000 | 0.4500 | 9/20 | 19/20 |
| L3_rerank | 0.1750 | 0.6250 | 0.5000 | 0.8750 | 0.3500 | 0.9500 | 0.0000 | 0.3000 | 6/20 | 19/20 |

### table_timing（n=20）

| 层 | chunk_recall@1 | chunk_recall@5 | doc_recall@1 | doc_recall@5 | hit@1 | hit@5 | full_hit@1 | full_hit@5 | full_hit@5 计数 | hit@5 计数 |
|---|---|---|---|---|---|---|---|---|---|---|
| L0_baseline | 0.8000 | 0.9000 | 1.0000 | 1.0000 | 0.8000 | 0.9000 | 0.8000 | 0.9000 | 18/20 | 18/20 |
| L1_page_expansion | 0.8000 | 0.9000 | 1.0000 | 1.0000 | 0.8000 | 0.9000 | 0.8000 | 0.9000 | 18/20 | 18/20 |
| L2_rrf | 0.6500 | 0.9000 | 1.0000 | 1.0000 | 0.6500 | 0.9000 | 0.6500 | 0.9000 | 18/20 | 18/20 |
| L3_rerank | 0.5500 | 0.8500 | 1.0000 | 1.0000 | 0.5500 | 0.8500 | 0.5500 | 0.8500 | 17/20 | 17/20 |

## 3. 次要指标：gold quote 覆盖率（独立于 eval.py，不参与门禁）

seed-only = 仅命中 chunk 的 `text`；expanded = 附加同页相邻块的 `expanded_text`（L0 无扩展字段，按 seed 计）。

### all

| 层 | 文本 | gold_quotes_covered@1 | gold_quotes_covered@5 | gold_quotes_any@1 | gold_quotes_any@5 | n(有 quote) |
|---|---|---|---|---|---|---|
| L0_baseline | seed-only | 0.5111 | 0.7333 | 0.6444 | 0.8333 | 90 |
| L0_baseline | expanded | 0.5111 | 0.7333 | 0.6444 | 0.8333 | 90 |
| L1_page_expansion | seed-only | 0.5111 | 0.7333 | 0.6444 | 0.8333 | 90 |
| L1_page_expansion | expanded | 0.5444 | 0.7667 | 0.7000 | 0.8778 | 90 |
| L2_rrf | seed-only | 0.4667 | 0.7000 | 0.5889 | 0.8111 | 90 |
| L2_rrf | expanded | 0.4889 | 0.7889 | 0.6444 | 0.8778 | 90 |
| L3_rerank | seed-only | 0.4222 | 0.6556 | 0.4778 | 0.8000 | 90 |
| L3_rerank | expanded | 0.4556 | 0.7333 | 0.5333 | 0.8667 | 90 |

### multi_hop

| 层 | 文本 | gold_quotes_covered@1 | gold_quotes_covered@5 | gold_quotes_any@1 | gold_quotes_any@5 | n(有 quote) |
|---|---|---|---|---|---|---|
| L0_baseline | seed-only | 0.0000 | 0.3500 | 0.6000 | 0.8000 | 20 |
| L0_baseline | expanded | 0.0000 | 0.3500 | 0.6000 | 0.8000 | 20 |
| L1_page_expansion | seed-only | 0.0000 | 0.3500 | 0.6000 | 0.8000 | 20 |
| L1_page_expansion | expanded | 0.0000 | 0.4000 | 0.7000 | 0.9000 | 20 |
| L2_rrf | seed-only | 0.0000 | 0.3000 | 0.5500 | 0.8000 | 20 |
| L2_rrf | expanded | 0.0000 | 0.5000 | 0.7000 | 0.9000 | 20 |
| L3_rerank | seed-only | 0.0000 | 0.2000 | 0.2500 | 0.8500 | 20 |
| L3_rerank | expanded | 0.0000 | 0.3500 | 0.3500 | 0.9500 | 20 |

## 4. 延迟、embedding 调用与成本

| 层 | embedding 调用/题 | 检索 mean ms | 检索 p50 ms | 检索 p95 ms | 合计 mean ms | 合计 p50 ms | 合计 p95 ms |
|---|---|---|---|---|---|---|---|
| L0_baseline | 0 | 2.101 | 1.674 | 5.189 | 2.101 | 1.674 | 5.189 |
| L1_page_expansion | 0 | 1.803 | 1.255 | 4.996 | 1.803 | 1.255 | 4.996 |
| L2_rrf | 1 | 4.515 | 4.136 | 7.584 | 1799.506 | 1696.178 | 3094.841 |
| L3_rerank | 1 | 4.489 | 4.192 | 8.011 | 1799.479 | 1696.23 | 3094.474 |

- 查询期 embedding：共享 1 次/题（L2 与 L3 复用同一查询向量）；实际调用 120 次，HTTP 尝试 120，重试 0，失败尝试 0；prompt_tokens=4326，网关报告 cost=0.0，opencode.list_cost=0.00004326；embedding 延迟 mean/p95=1794.99/3091.46 ms
- 合计延迟口径：L0/L1 = 纯检索（无 embedding）；L2/L3 = 检索 + 共享查询 embedding 延迟。
- 索引 embedding（本次运行）：cache_hit=True，模型 opencode-go/qwen3-embedding-8b，维度 4096，chunks=5940；本次远程批次数=0，复用 partial=0，HTTP 尝试=0，重试=0，失败尝试=0，prompt_tokens=0，cost=0.0，opencode.list_cost=0.00000000，建索引墙钟=0.0 s
- 全量墙钟：218.4 s；运行时 3.14.6 / numpy 2.5.2。
- 索引 embedding 初始构建（smoke 运行实际远程构建，全量运行复用缓存 cache_hit=True，0 远程调用）：chunks=5940，批次数=93，remote_calls=93，attempts=93，retries=0，failed_attempts=0，prompt_tokens=1401802，cost=0.0，opencode.list_cost=0.01401802，build_wall=423.9 s，缓存文件 46.41 MB

## 5. 门禁（预注册 §4，唯一正式判定）

- 候选层 `L3_rerank`；结论：**不通过**。
- G1：L3 总体 full_hit@5 = 0.7222（65/90），要求 ≥ baseline 0.7778（70/90）→ 未通过
- G2：L3 multi_hop full_hit@5 = 0.3000（6/20），要求 ≥ 12/20 → 未通过
- 探索性（不替代正式判定）：
  - L0_baseline: 总体 full_hit@5 0.7778（70/90），multi_hop 0.4000（8/20），G1 ✓ / G2 ✗
  - L1_page_expansion: 总体 full_hit@5 0.7778（70/90），multi_hop 0.4000（8/20），G1 ✓ / G2 ✗
  - L2_rrf: 总体 full_hit@5 0.8000（72/90），multi_hop 0.4500（9/20），G1 ✓ / G2 ✗
  - L3_rerank: 总体 full_hit@5 0.7222（65/90），multi_hop 0.3000（6/20），G1 ✗ / G2 ✗

## 6. 与 P1 多跳检索方案的叠加性说明（未实测）

- P1（另一独立会话，`retrieval_v2.py` / `experiments/p1_multihop`）与本实验并行；写定本预注册时尚无 `n1-preregistration-p1-multihop.md`。本实验未读取、未修改 P1 目录，也未共享参数，因此**不能宣称组合效果**。
- 结构上可叠加点：`retrieval_hybrid` 的 L2/L3 是「查询文本 + 查询向量 → 排序列表」的纯排序层，其 `rrf_fuse` 可合并任意多条排名列表；若 P1 在查询侧生成多条子查询/改写，可把每条子查询分别送入 BM25 或本模块 RRF 再统一 RRF 融合。若 P1 修改的是检索器实现（`retrieval_v2.py`），需另写适配层并单独预注册评测，不能默认兼容。
- L1 页扩展仅在各命中上附加同页相邻块 `expanded_text`（不改变排名），与排名层正交，理论上可叠加到 P1 输出，但同样未实测。
- 叠加前需注意：本轮 L1 在 `eval.py` 页对级指标上结构性恒等于 L0；若下游使用 `expanded_text`，需另行验证答案/引用指标。

## 7. 局限与未做事项

- 非盲、探索性：同一 120 题已多次使用；simple n=50、multi_hop n=20、table_timing n=20，不做显著性宣称、不外推。
- 无 cross-encoder/专用 rerank 模型：L3 只是同空间 bi-encoder 余弦重排，不能等同于交叉编码器重排。
- 查询与文档均直接用 `qwen3-embedding-8b` 无 instruction 前缀；`match_text` 口径的 gold quote 覆盖仅为次要诊断。
- 未改默认 `retriever.py`/`ask.py`/`eval.py`/`questions.jsonl`；未调用答案 LLM，未做端到端答案评测；未测候选深度/RRF 权重/重排池的敏感性（预注册禁止调参）。
- 未覆盖对 30 道 unanswerable 的拒答行为变化（本实验只有检索指标；unanswerable 仅计入延迟与调用统计）。
- 依赖未做 PDF 读取、未核验 chunk 边界以外的版面结构。
