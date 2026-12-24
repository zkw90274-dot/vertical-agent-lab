# N1-P2 预注册（round 2）：指令化查询 embedding + 重复页槽位 dense 页补位

- 写定日期：2026-12-24
- 状态：**§1–§6 在 round 2 实现与门禁运行之前写定**；§7 在运行后追加，不改 §1–§6。
- 前序：`docs/literature/n1-preregistration-p2-hybrid.md`（round 1，L3 门禁未通过：总体 65/90、multi_hop 6/20；L2 72/90、9/20）、`docs/literature/n1-failure-attribution-p1p2.md` §2（归因）、`docs/literature/n1-preregistration-p1-multihop-round2.md`（P1 round 2 已通过并接入当前默认检索）。
- 范围：只新增 `real_datasheet_qa/retrieval_hybrid_v2.py` 与 `real_datasheet_qa/experiments/p2_hybrid_round2/`；不改默认 `retriever.py` / `ask.py` / `eval.py` / 题库 / 索引 / 既有实验产物（只读既有 embedding 缓存 `index/real_datasheet/embeddings/`，不重建、不写回）；不调用答案 LLM。

## 0. 披露（非盲、基线已变）

- **非盲设计**：round 1 失败归因（L2 RRF 等权 7 得 5 失、multi_hop 9/20；L3 bi-encoder 余弦重排 0 得 7 失；查询 embedding 均值 1795 ms；无 cross-encoder）之后才写定本轮；期间已确认带 Qwen3 查询指令的 dense top-5 比裸查询高（67→74/90）、并用新默认基线与候选规则做过探测。属**探索性非盲**工作，同 120 题已多次使用，不外推、不做显著性宣称。
- **基线变更**：P1 round 2 已通过并接入 `DatasheetRetriever.retrieve` 多文档分支，因此当前默认检索在 90 可答题上为 full_hit@5 **77/90（0.8556）**、multi_hop **15/20**（来自 `experiments/p1_multihop_round2_full/eval_results.jsonl`/`eval_summary.json`）。本轮同时报告对 round 1 冻结阈值（≥70/90、≥12/20）与**对当前默认基线不退化**两组判定，不把 P1 的增益冒充为 P2 增益。
- **查询 embedding 成本**：离线批量 32 条/请求；在线单条查询 embedding 的 round 1 实测均值约 1.8 s/次（P95 ~3.1 s）。本轮**不将 embedding 路径接入默认在线检索**（门禁通过只解除“可继续评估”的限制）。
- Embedding 模型与缓存：`opencode-go/qwen3-embedding-8b`（4096 维），5940 chunk float16 缓存（`chunks_sha256 a8d7b448…`）；round 1 已核实无专用 rerank/cross-encoder。
- 不改 `ask.py` / `eval.py` / H6 冻结数字；不读 PDF、不读/打印 `.env`。

## 1. 冻结对象与基线（写定时刻 sha256）

| 文件 | sha256 |
|---|---|
| `real_datasheet_qa/questions.jsonl` | `ebe5011d10a2d113d89985171a1fca4269dc15467bc77a5488b087419ef15324` |
| `real_datasheet_qa/eval.py` | `43e1085016ca5a7804095ec196532d8d145095716e77679da8f9ba20dd09025e` |
| `real_datasheet_qa/common.py` | `2a5283d0701925f6baf8582f775142b9b7d9723d8fecdfd55879108cd7f70db6` |
| `real_datasheet_qa/retriever.py` | `be062c3b0421408e8b14aff016f5617757e448f81e5ed381a65a09d039783c46` |
| `real_datasheet_qa/manifest.json` | `950592ef629cc4e78aef5475e21bd27816578cb6da4a869889fa0cf1f06abba6` |
| `index/real_datasheet/chunks.jsonl` | `a8d7b448a0f8b0d3581949c72e358f270ac198753a4d35bdd375e3df345f2b2c` |
| `experiments/p1_multihop_round2_full/eval_summary.json` | `6030581e9ce2c5b05f4efe086a87c7abd85899484cac504b3d5644b6e4d09120` |


## 2. 假设（来自 round 1 归因）

- **H1（指令化查询）**：Qwen3-Embedding 查询侧按官方用法加指令前缀后，dense 排序显著改善（裸查询 dense top-5 full_hit@5 67/90 → 带指令 74/90；multi_hop 8→9）。
- **H2（只在重复页槽位补 dense 页）**：当前默认 top-5 中同一页出现 >1 个 chunk 的槽位是冗余（不增加页覆盖）；若某 matched doc 的 dense 最高页不在当前 top-5 页集合中，用该页 dense 最优 chunk 替换**最低名次的重复页槽位**（保留每页首个/所有不同页与原有顺序），可无损加入 dense 页证据；不重排、不 RRF、不加同页兄弟、不动无匹配文档查询。
- **H3**：候选不劣化当前默认（总体、multi_hop、逐题 full_hit@5 无退化），并达到 round 1 冻结阈值。

## 3. 算法（确定性，`retrieval_hybrid_v2.dense_page_fill`）

1. 查询向量：`text = QUERY_INSTRUCTION + question`，其中
   `QUERY_INSTRUCTION = "Instruct: Given a search query, retrieve relevant passages that answer the question\nQuery: "`；调用现有 `EmbeddingClient.embed`（批量 32；返回向量单位化 float32）。文档向量沿用已有缓存（raw chunk 文本，无指令）。
2. `base = retriever.retrieve(question, k=5)`（当前默认，已含 P1 round 2 多文档分支）。若为空返回。
3. `matched = match_query_docs(question, retriever.doc_identifiers)`；为空返回 `base`。
4. `scores = dense_cosine(query_vec, all_chunks)`（float32，已单位化）；`hits = list(base)`，`pages = {(h.doc, h.page)}`。
5. 按 `matched` 原顺序对每个 `doc`：
   - 若该 doc 无 chunk → 跳过；
   - `top_idx = argmax_{idx in doc}(scores[idx], -idx)`（并列取较小 index）；`pg = (doc, chunks[top_idx].page)`；
   - 若 `pg in pages` → 跳过；
   - 在该页 chunk 中取 `rep_idx = argmax(scores[idx], -idx)`；
   - 在当前 `hits` 中找重复页槽位：`dup = [i for i,h in enumerate(hits) if (h.doc,h.page) 已在此前出现]`；若为空 → 跳过；
   - 取 `evict = dup[-1]`（名次最低的重复页槽位），`hits[evict] = fused_hit(rep_idx, scores[rep_idx], dense_cosine=scores[rep_idx])`；`pages.add(pg)`。
6. 输出 `hits`（长度与 `base` 相同；不同页顺序保持原 `hits` 顺序；不做额外重排）。同一输入两次运行结果必须一致。

## 4. 指标与门禁（写定，不调参）

- 主指标：`eval.py::retrieval_metrics(item, hits, ks=(1,5))` 对 90 题可答题；分 `all` 与 `multi_hop (20)`。
- 基线 B：当前默认 `DatasheetRetriever.retrieve`（77/90 总体、15/20 multi_hop；与 `p1_multihop_round2_full/eval_summary.json` 一致须在静态检查通过）。
- **门禁（全部满足才算通过）**：
  1. **G1（round 1 冻结阈值）**：候选总体 `full_hit@5` ≥ 0.7778（≥70/90）；
  2. **G2（round 1 冻结阈值）**：候选 `multi_hop full_hit@5` ≥ 12/20（0.60）；
  3. **G3（对当前默认不退化·总体）**：候选总体 `full_hit@5` ≥ 基线 0.8556（≥77/90）；
  4. **G4（对当前默认不退化·多跳）**：候选 `multi_hop full_hit@5` ≥ 基线 15/20；
  5. **G5（逐题无退化）**：相对当前默认 `full_hit@5` 从 1 变 0 的题数 = 0。
- 同时记录：`chunk_recall@5`、`hit@5`、分题型、平均不同页数、候选增益/退化题列表、dense 替换次数、查询 embedding 批量耗时/调用数/tokens/成本（按网关返回 usage）、embedding 缓存是否命中。
- 停止规则：全量只运行一次；不调参、不追加层；未通过或通过都如实记录（通过也不接入默认）。

## 5. 实施与产物

- 新增：`real_datasheet_qa/retrieval_hybrid_v2.py`；`tests/test_hybrid_round2.py`（离线，假 embedding / 合成小索引）。
- 运行：`real_datasheet_qa/experiments/p2_hybrid_round2/gate.py` → `gate_results.json`、`report.md`、`run.log`。
- 冻结复核（gate 内）：§1 文件哈希（chunks 与 embedding 缓存 meta 匹配）、当前默认检索基线复算与 `eval_summary` 一致、候选确定性（一次重算相同）。

## 6. 结论适用性

- 仅适用于冻结 120 题与当前网关模型/索引；非盲探索；无独立留出集。候选依赖每次查询的 embedding 调用（离线批量；在线单条 ~1.8 s），本轮不集成。
- 若门禁通过：记录为“P2 round 2 在已升级的默认检索上可无损叠加 dense 页补位”；下一步需独立留出集与延迟预算评估后再谈默认启用。

## 7. 结果（2026-12-24，运行后追加；§1–§6 不改）

- 预注册 §1–§6 sha256（追加前）：`9f062e6022d7b5a990422793b27ba23438d3952d53a91045f4e1563ab32f4c72`；运行 UTC 2026-12-24T01:59:15+00:00 → 2026-12-24T01:59:27+00:00，墙钟 11.97 s；答案 LLM 0 次。
- 静态检查：冻结文件哈希全部一致；embedding 缓存命中（opencode-go/qwen3-embedding-8b，4096 维，cache_hit=true）；确定性（20 道 multi_hop 重算 hits 相同）通过。
- 查询 embedding：4 次批量调用（32 条/批，120 题；tokens 6488，网关成本 $0；离线批量墙钟 10064.61 ms；在线单条 ~1.8 s 为 round 1 实测未重测）。
- 门禁结果：**PASS**（overall_pass=true）

| 门禁 | 值 | 阈值/基线 | 通过 |
|---|---|---|---|
| G1 总体 full_hit@5 ≥0.7778 | 0.8667 | ≥0.7778 | True |
| G2 multi_hop full_hit@5 ≥12/20 | 15 | ≥12/20 | True |
| G3 总体 ≥ 当前默认（77/90） | 78 | ≥ 77 | True |
| G4 multi_hop ≥ 当前默认（15/20） | 15 | ≥ 15 | True |
| G5 逐题 full_hit@5 退化 =0 | 0 | =0 | True |

- 指标：当前默认 77/90（0.8556）、multi_hop 15/20、hit@5 81/90、chunk_recall@5 79/90、平均不同页 4.33 → 候选 78/90（0.8667，+1）、multi_hop 15/20、hit@5 82、chunk_recall@5 80、平均不同页 4.41。
- 逐题：新获得 full_hit@5 `q042`；退化 `[]`；7 题 hits 发生替换（q013/q042/q051/q052/q059/q070/q089），其余 83 题不变。
- 结论：round 2 五门禁通过；相比 round 1（65/90、multi 6/20）提升；但其中含 P1 round 2 接入带来的当前默认基线提升（77/90、15/20），候选相对当前默认仅 +1 full_hit / +1 chunk recall（q042）且零退化。非盲探索；**不接入默认检索**（查询 embedding 在线延迟 ~1.8 s/次，需独立留出集与端到端预算评估另议）。
- 产物：`real_datasheet_qa/retrieval_hybrid_v2.py`、`real_datasheet_qa/experiments/p2_hybrid_round2/{gate.py,gate_results.json,report.md,run.log}`。
