# N1-P1 预注册（round 2）：基线锚定 + 聚焦页补位的 multi_hop 检索

- 写定日期：2026-12-24
- 状态：**§1–§6 在实现与任何门禁结果之前写定**；§7「结果」在门禁运行后追加，追加时不改 §1–§6；若门禁通过，另按 §6.2 跑全量并追加 §8。
- 前序：`docs/literature/n1-preregistration-p1-multihop.md`（round 1，`retrieval_v2.py`，门禁未通过）、`docs/literature/n1-failure-attribution-p1p2.md`（归因）、门禁产物 `real_datasheet_qa/experiments/p1_multihop/`。
- 范围：只新增 `real_datasheet_qa/retrieval_v3.py` 与 `real_datasheet_qa/experiments/p1_multihop_round2/`；不改 `retriever.py` / `ask.py` / `eval.py` / 题库 / 索引 / 既有产物。零 LLM、零网络、只读本地索引。

## 0. 披露（非盲、同题重试、探索性）

- **非盲**：本设计是在看到 round 1 在同一 120 题上的逐题门禁结果与归因后写定的。round 1 的 4 个退化题（q051/q054/q061/q068）与 6 个新获得题（q052/q055/q058/q064/q066/q067）直接影响了本轮机制选择。
- **同题重试**：仍只在冻结的 120 题（含 20 道 multi_hop）上跑；无独立留出集。**任何通过都只对这批题程序性成立，不做泛化宣称**；阈值不放宽、口径不改，以便与 round 1 / H4 对比。
- **只跑一次**：门禁只运行一次；看到结果后不在同批题上再调参或追加变体（停止规则见 §7）。
- round 1 的失败机制（`n1-failure-attribution-p1p2.md` §1）：
  1. per-doc 聚焦查询改写页排序 → 4 个退化各丢 1 个 gold 页；
  2. 同页兄弟扩展占满名额 → 平均不同页数 4.55→3.70、重复页槽位 0.45→1.30；
  3. 6 个 gain 来自聚焦查询找到基线未覆盖的 gold 页。

## 1. 基线、冻结与门禁（与 round 1 / H4 相同）

- 冻结文件 sha256（运行前由 gate 脚本复核，全部一致才有效）：`questions.jsonl ebe5011d…`、`eval.py 43e10850…`、`common.py 2a5283d0…`、`manifest.json 950592ef…`、`retriever.py 7d45e929…`、`ask.py 7f85df27…`、`report.md 5fee6f8b…`、`eval_summary.json` 等（完整表见 round 1 `gate.py` 的 `FROZEN_SHA256`；round 2 gate 沿用同一表）。
- 基线（`DatasheetRetriever.retrieve`，H3 实体路由 + BM25，k=5）在 20 道 multi_hop 上：`full_hit@5` 8/20、gold-quote 2/2 7/20；非 multi 100 题与 H6 hits 一致。
- 门禁（全过才算通过）：
  - **G1** multi_hop `full_hit@5` ≥ **12/20**；
  - **G2** gold-quote 2/2 ≥ **11/20**；
  - **G3** 非 multi 100 题与基线 `retrieve` 及 H6 hits 均一致 **100/100**；
  - **G4** 基线 `full_hit@5` 退化题数 ≤ **1/20**。
- 记录指标：multi_hop 均值 `full_hit@5`、`hit@5`、`hit@1`、`chunk_recall@5`、`doc_recall@5`、gold-quote 2/2；逐题基线/新方案 top-5；平均不同页数/重复页槽位（诊断）；检索耗时。

## 2. 假设（针对性修复 round 1 的两类机制）

- **H1（锚保护）**：若保留基线 top-k 的“每文档最早命中”和“命中该文档聚焦 top 页的基线 chunk”，则基线已有的 8 个 full hit 与 7 个 gold-quote 不会丢；round 1 的 4 个退化（丢页均由聚焦查询改写排序造成）被消除。
- **H2（聚焦页补位）**：若只把**未受保护**的尾部署名槽位替换为“基线里缺失的、该文档聚焦 top 页的 chunk”（每文档至多补 1 个），并**完全取消同页兄弟扩展**，则 round 1 的 6 个 gain 得以保留，同时不同页覆盖不再被兄弟 chunk 挤压。
- **H3**：匹配文档 <2 的题（含全部 100 道非 multi）完全走基线 `retrieve`，行为逐条相同。
- 不做：术语表修改、子句切分修改、查询构造修改（继续原样复用 round 1 的 `retrieval_v2.doc_ranked`）；不做二次重排；不调用 LLM。

## 3. 算法（`retrieval_v3.retrieve_v3`，确定性）

输入：`retriever, question, k=5, matched=None`。

1. `k<=0` → `[]`；`question` 非字符串/空白 → 基线 `retriever.retrieve`；`matched` 默认 `match_query_docs(question, retriever.doc_identifiers)`；`len(matched)<2` → 基线 `retriever.retrieve(question, k=k)`（保持所有非 multi 完全一致）。
2. `base = retriever.retrieve(question, k=k)`；对每个 `doc in matched` 计算 `per_doc[doc] = retrieval_v2.doc_ranked(retriever, question, doc, retriever.doc_identifiers)`（原样复用 round 1 的聚焦排序）；全部为空则返回 `base`。
3. `doc_order = sorted(非空 per_doc, key=(-top_score, doc))`，`top_score = per_doc[doc][0][1]`；`focused_page[doc] = (chunks[idx].doc, int(chunks[idx].page))`，其中 `idx = per_doc[doc][0][0]`。
4. 保护集 `protected`：
   - 对每个 `doc`，`base` 中按原顺序第一条 `h["doc"] == doc` 的下标（若存在）；
   - `base` 中满足 `(h["doc"], int(h["page"])) == focused_page.get(h["doc"])` 的所有下标。
5. 候选补位 `additions`：按 `doc_order`，若 `focused_page[doc]` 不在 `base` 现有 `(doc,page)` 集合中，则加入 `per_doc[doc][0]` 对应的 chunk 与其得分（每文档至多 1 个）。
6. 替换规则：`kept = {0..len(base)-1}`；可淘汰下标 = 未受保护的 `base` 下标，按**基线名次从低到高**（下标从大到小）排列。对每个 addition：
   - 若当前保留数 < k：直接加入；
   - 否则若可淘汰非空：弹出名次最低的未受保护下标并淘汰之，再加入；
   - 否则停止（不再补位）。
7. 输出：保留的 `base` 命中按原基线顺序 + 新增命中按 addition 顺序；用 `retriever._make_hit(idx, score)` 构造，截断到 k。
8. 无同页兄弟扩展、无额外重排、无随机性。

## 4. 变更边界

- 新增：`real_datasheet_qa/retrieval_v3.py`、`real_datasheet_qa/experiments/p1_multihop_round2/gate.py`、运行产物 `gate_results.json` / `report.md` / `gate_stdout.log`。
- 不改：`retriever.py`、`ask.py`、`eval.py`、`questions.jsonl`、`retrieval_v2.py`、`retrieval_hybrid.py`、索引与全部既有产物；不读/打印 `.env`。

## 5. 静态检查（gate 脚本自动执行）

- 冻结文件 sha256 全部一致；`retriever.py` / `ask.py` 未变。
- multi_hop 20 题两次调用 `retrieve_v3` 的 hits 完全相同（确定性）。
- 非 multi 100 题：`retrieve_v3` 与基线 `retrieve`、与 H6 hits 全部一致（G3）。
- 门禁仅一次运行；运行日志写入 `gate_stdout.log`。

## 6. 判定与后续

- **门禁通过**：按 §6.2 集成与全量；**未通过**：不集成、不调参、不复试，记录到本文件 §7 与归因文档。
- §6.1 失败时：`retriever.py` 保持 `7d45e929…`，不创建 `tests/test_retrieval_v3.py`，默认行为不变。
- §6.2 通过时（须在 §7 记录后执行）：
  1. 以最小改动把多文档分支接入 `retriever.py`（保持现有 API 与现有测试兼容；非 multi 行为不变），新增 `tests/test_retrieval_v3.py`；
  2. 运行全量 120 题 `eval.py`（答案与引用指标、延迟、成本），产物只写入 `real_datasheet_qa/experiments/p1_multihop_round2_full/`，**不覆盖**冻结的 `report.md`、`eval_summary.json`、`eval_results.jsonl` 等；
  3. 结果追加为 §8。

## 7. 结果（门禁，2026-12-24）

- 预注册 §1–§6 sha256（追加本结果前）：`867fc67a7c5397267f7a99c4b2586296166c39f48e51ad7b44e2c6c8fc7df41f`；运行 UTC：2026-12-24T00:36:51+00:00 → 2026-12-24T00:36:53+00:00，墙钟 1.67 s；LLM 调用 0 次，成本 $0.0。
- 静态检查：冻结文件哈希全部一致；确定性（20 题两次运行 hits 相同）通过；非 multi 100 题与基线 `retrieve` 及 H6 hits 一致 100/100。
- 门禁结果：**通过**（overall_pass=True）

| 门禁 | 值 | 阈值 | 基线 | 通过 |
|---|---|---|---|---|
| G1 multi_hop `full_hit@5` | 15/20 | ≥ 12/20 | 8/20 | True |
| G2 gold-quote 2/2 | 12/20 | ≥ 11/20 | 7/20 | True |
| G3 非 multi 一致 | 100/100 | 100/100 | — | 通过 |
| G4 基线 full_hit 退化 | 0/20 | ≤ 1/20 | — | True |

- 对比基线：full_hit@5 8→15/20（+q052/q053/q055/q058/q064/q065/q066，无退化）；gold-quote 2/2 7→12/20（+q052/q053/q055/q058/q064，无丢失）；均值：full_hit@5 0.400→0.750、hit@5 0.900→0.950、hit@1 0.700→0.700、chunk_recall@5 0.650→0.850、doc_recall@5 1.000→1.000、gold-quote 2/2 0.350→0.600。
- 诊断：重复页槽位均值 0.45→0.35，平均不同页数 4.55→4.65；延迟基线均值 4.764 ms、新方案均值 6.939 ms、P95 12.789 ms、max 15.877 ms（合计 138.786 ms/20 题）。
- 对比 round 1（v2）：full_hit@5 10→15、gold-quote 10→12、基线退化 4→0；round 1 的 q051/q054/q061/q068 退化全部恢复，另新增 q053/q065 两个 full hit。
- 结论：门禁通过 → 按 §6.2 集成并跑全量 120 题（结果见 §8）。
- 披露：本轮非盲、同 120 题探索性设计；通过仅对本冻结题集程序性成立，不外推；无独立留出集。
- 产物：`real_datasheet_qa/retrieval_v3.py`、`real_datasheet_qa/experiments/p1_multihop_round2/{gate.py,gate_results.json,report.md,gate_stdout.log}`。

## 8. 全量端到端结果（门禁通过后，2026-12-24）

- 集成：`retriever.py` 多文档分支 → `retrieval_v3.retrieve_v3`；原 H3 路由保留为 `_retrieve_baseline`；新增 `tests/test_retrieval_v3.py` 5 项；全量 `.venv` 588 passed、系统 Python 3.14 528 passed / 60 skipped。
- 运行：`eval.py` 全量 120 题 → `real_datasheet_qa/experiments/p1_multihop_round2_full/`（`eval_results.jsonl`、`eval_summary.json`、`report.md`、`run.log`；未覆盖冻结产物；592.0 s）。
- 运行模型：`group/claude-chain`（当前 `.env`、本地 Magpie）；`maas-api-antdigital/deepseek-v4.1-flash-1214` 已不在网关 47 个可用模型列表中，**与 H6 不同模型**，答案/引用指标与 H6 不可直接对比，仅作当前环境的端到端冒烟。
- 检索指标（与模型无关；同 120 题、同索引对比 H6 冻结结果）：
  - `full_hit@5` 0.7778→**0.8556**（70→77/90；multi_hop 8→15/20 = +7，与门禁一致）
  - `chunk_recall@5` 0.8333→**0.8778**（75→79/90 = +4，与门禁 multi_hop +4 一致）
  - `hit@5` 0.8889→**0.9000**（80→81/90）；`hit@1` 0.7、`full_hit@1` 0.5444、`chunk_recall@1` 0.6222、`doc_recall@1` 0.8889、`doc_recall@5` 1.0 不变
- 端到端答案（换模型，**非 H6 对照**）：可答准确 64/90（71.1%）、过度拒答 14/90（15.6%）、不可答拒答 30/30（100%）、引用有效 107/107（100%）、解析失败 1/120（0.83%）、模型调用失败 0；检索延迟均值 3.2 ms；LLM 延迟均值 4932 ms / P95 12718 ms；prompt/completion tokens 223,767 / 64,402；成本 $0（`.env` 单价 0）。
- 限制：round 2 为非盲、同 120 题探索性设计；门禁通过仅为程序性结论，不外推；独立留出集 v0.2 与人工金标未建；`gate_results.json` 为集成前运行记录（集成后基线以 `_retrieve_baseline` 保留）。
