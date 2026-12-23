# N1-P2 预注册：混合检索（BM25 + dense embedding）+ 同页扩展 + embedding 相似度重排（离线检索消融）

- 写定日期：2026-12-24
- 状态：**预注册已写定；全量离线消融已执行（门禁不通过），结果见 §7（§1–§6 未改）**。
- 范围：**仅检索层离线消融**，不调用答案 LLM、不做端到端答案指标、不改默认检索/问答/评测行为；不改 `questions.jsonl`、`eval.py` 评分口径、`retriever.py`、`ask.py`、`manifest.json`、索引与模型配置。
- 前序文件：`docs/literature/n1-preregistration.md`、`n1-preregistration-h3.md`（实体路由）、`n1-preregistration-h4.md`、`n1-preregistration-h5.md`、`n1-preregistration-h6.md`、`n1-gap-research.md`（混合检索/重排理由）。
- 并行边界：另一独立会话执行 P1（多跳检索，`retrieval_v2.py` / `experiments/p1_multihop`）。本文件写定时 `docs/literature/n1-preregistration-p1-multihop.md` 尚不存在；本实验不读写 P1 的任何文件，不与其共享参数或产物。若 P1 之后提出可叠加方案，仅在 §7 记录兼容性说明，不修改本预注册。

## 0. 披露（非盲、范围与限制）

- **非盲设计**：设计来源为 `n1-gap-research.md` 的混合检索/重排候选，以及 H3/H4/H5 已有的逐题检索失败分析；本实验在查看过当前基线检索指标与失败题（如 multi_hop `full_hit@5` 8/20、q061/q068 命中 gold 页但命中错 chunk）后写定，属**探索性分析**，同一 120 题已被多次使用，不做显著性宣称、不外推到其他语料/模型。
- **模型可用性（实测前提，2026-12-24）**：本地网关 `/v1/models` 返回 47 个模型，其中含 `opencode-go/qwen3-embedding-8b`（`POST /v1/embeddings` 可用，输出 4096 维）；**未发现专用 rerank / cross-encoder 模型**。因此 L3「重排」采用**同一 embedding 模型的查询–块余弦相似度重排（bi-encoder 相似度）**，**明确不是 cross-encoder**，其证据能力弱于真正的交叉编码器；若把该层解读为 cross-encoder 重排即属误读。
- **基线已知**：基线是确定性 BM25 + H3 实体路由，其 120 题离线检索指标在写定本文件时已可复现（下表），与 H3/H4/H5/H6 报告中的检索基线一致。
- **不训练、不调参**：所有层参数（RRF 常数、候选深度、批量、重排候选池）在本文件中写定，全量只跑一次；不按结果调整。

## 1. 冻结对象与基线

### 1.1 冻结文件 sha256（写定时刻）

| 文件 | sha256 |
|---|---|
| `real_datasheet_qa/questions.jsonl` | `ebe5011d10a2d113d89985171a1fca4269dc15467bc77a5488b087419ef15324` |
| `real_datasheet_qa/eval.py` | `43e1085016ca5a7804095ec196532d8d145095716e77679da8f9ba20dd09025e` |
| `real_datasheet_qa/ask.py` | `0805a8d08fb0695df39b29acc162930778bd54c76584babc3bfd00c44943c93b` |
| `real_datasheet_qa/common.py` | `2a5283d0701925f6baf8582f775142b9b7d9723d8fecdfd55879108cd7f70db6` |
| `real_datasheet_qa/retriever.py` | `7d45e9290a34d3d8079e0d5c40ef9ec47725db974499d88dfde466f66acb3068` |
| `real_datasheet_qa/manifest.json` | `950592ef629cc4e78aef5475e21bd27816578cb6da4a869889fa0cf1f06abba6` |
| `index/real_datasheet/chunks.jsonl` | `a8d7b448a0f8b0d3581949c72e358f270ac198753a4d35bdd375e3df345f2b2c` |
| `index/real_datasheet/index_meta.json` | `72d43b84366f8bfca42046d380e8f7c04544c444df45d4d7f210c58268fb21c7` |

- 语料：30 份文档 / 2527 页 / 5940 chunks（`char_count` 总和 3,323,310，最大 800）。
- 本实验新增文件仅：`real_datasheet_qa/retrieval_hybrid.py`、`real_datasheet_qa/experiments/p2_hybrid/*`、`tests/test_retrieval_hybrid.py`、本预注册文档；`index/real_datasheet/embeddings/` 为新增 gitignored 缓存（`index/*` 已忽略）。既有文件只读。

### 1.2 基线 L0（当前默认检索：BM25 k1=1.5 b=0.75 + H3 实体路由，top-5）

口径：`eval.py::retrieval_metrics`，仅 90 道可答题（30 道 unanswerable 不计入检索指标）；括号内为命中计数。

| 子集（n） | chunk_recall@1 | chunk_recall@5 | doc_recall@1 | doc_recall@5 | hit@1 | hit@5 | full_hit@1 | full_hit@5 |
|---|---|---|---|---|---|---|---|---|
| all（90） | 0.6222 (56) | 0.8333 (75) | 0.8889 (80) | 1.0000 (90) | 0.7000 (63) | 0.8889 (80) | 0.5444 (49) | **0.7778 (70)** |
| simple（50） | 0.6600 (33) | 0.8800 (44) | 1.0000 (50) | 1.0000 (50) | 0.6600 (33) | 0.8800 (44) | 0.6600 (33) | 0.8800 (44) |
| multi_hop（20） | 0.3500 (7) | 0.6500 (13) | 0.5000 (10) | 1.0000 (20) | 0.7000 (14) | 0.9000 (18) | 0.0000 (0) | **0.4000 (8/20)** |
| table_timing（20） | 0.8000 (16) | 0.9000 (18) | 1.0000 (20) | 1.0000 (20) | 0.8000 (16) | 0.9000 (18) | 0.8000 (16) | 0.9000 (18) |

> 口径提醒：`eval.py::retrieval_metrics` 的 `chunk_recall`/`hit`/`full_hit` 均以 **gold (doc, page) 页对** 判定（不是 chunk_id 级），`doc_recall` 为文档级。这决定了 L1 同页扩展的指标行为（见 §2 L1）。

## 2. 消融层定义（累计、参数写定、不调参）

公共约定：
- 语料 embedding：模型 `opencode-go/qwen3-embedding-8b`，4096 维；端点 `{LLM_BASE_URL}/embeddings`，鉴权取自 `shared.config.load_settings()`；**不打印密钥或 `.env` 内容**。输入为 chunk 原文（不截断、不加模型专属指令前缀）；输出向量做 L2 归一化后以 **float16** 存入 `index/real_datasheet/embeddings/`，配 meta（模型名、维度、chunk 数、`chunks.jsonl` sha256）。批量 64，单批最多 3 次重试（指数退避），分批缓存支持断点续跑。
- 查询 embedding：每查询 1 次调用（L2/L3）；不做跨运行查询缓存（延迟按冷查询测量）。L0/L1 查询 embedding 调用 0 次。
- 检索输出：与 `DatasheetRetriever` 同形（`chunk_id/doc/page/score/text/citation`），扩展层另加 `seed_chunk_id/expanded_chunk_ids/expanded_text`，不改变默认检索。
- L0 基线：`DatasheetRetriever.retrieve(q, k=5)` 原样。

### L1：+ 页扩展（同页相邻块、上下文扩展）
- 定义：对 L0 的 top-5 每个命中（seed），取其**同一 `(doc, page)` 内 `chunk_index ± 1`** 的相邻块，按 `chunk_index` 升序与 seed 文本去重拼接为 `expanded_text`（换行连接）；`expanded_chunk_ids` 记录参与块 id；命中排序、命中的 `(doc, page)` 与 `text` 字段保持不变，下游可选用 `expanded_text` 作为上下文。
- 设计依据：按 `eval.py` 口径所有检索指标均为页对级，同页相邻块**不产生新的页对**；若把相邻块作为额外排名槽插入 top-5，只会挤占其他页/文档的槽位且无有原则的权重（需引入魔数衰减），因此 L1 采用「保留排名、扩展上下文」的确定性形式。**预期主指标与 L0 完全相同**（结构性恒等），其价值由**次要指标**（gold quote 证据覆盖）与下游可读上下文体现。
- 次要指标（预注册）：`gold_quotes_covered@k`（可答题且有 gold_quotes，全部 gold quote 经 `common.match_text` 归一后均为 top-k `expanded_text` 归一文本的子串）与 `gold_quotes_any@k`（至少一条 quote 覆盖），分别在 seed-only `text` 与 `expanded_text` 两套文本上计算，报告扩展带来的增量；仅诊断，不参与门禁。

### L2：+ RRF（BM25 + dense）
- 两条候选列表，深度 N=50：
  1. **BM25 列表**：直接调用当前 `DatasheetRetriever.retrieve(q, k=50)`（完整保留 H3 实体路由与轮询语义）。
  2. **dense 列表**：查询向量与全部 5940 个 chunk 向量（float16 存储，计算时转 float32）点积余弦（两侧均已单位化）；排序键 `(-cosine, chunk_index)`。路由镜像 H3：若 `match_query_docs(q, doc_identifiers)` 命中文档集合 `M`（`|M|≥1`），仅在 `M` 内取每文档 top-50，文档按其 top-1 相似度降序、同分按文档名升序，再轮询交错至 50 条；若未命中，取全局 top-50。
- **RRF**：对两条列表 `score(i) = 1/(60 + rank_bm25(i)) + 1/(60 + rank_dense(i))`（缺项视为 0，rank 从 1 起，等权）。融合排序并列时：dense 余弦高者优先，再按 `chunk_index` 升序。
- 输出：融合 top-5 作为命中（保留 L1 的 `expanded_text` 附加字段）；融合 top-10 作为 L3 的候选池。RRF 常数 60、深度 50、等权均不做网格搜索。

### L3：+ 重排（embedding 余弦相似度，bi-encoder，非 cross-encoder）
- 定义：取 L2 融合 top-10 候选，按「查询向量–候选 chunk 向量余弦相似度」降序重排（并列沿用 L2 融合顺序），取前 5；每条同样附加 L1 的 `expanded_text`。重排复用 L2 已算出的查询向量与缓存 chunk 向量，**查询期不增加 embedding 调用**。
- 方法声明：这是 bi-encoder 相似度重排，不是 cross-encoder / 专用 rerank 模型（网关无此类模型）；且 L2 的 RRF 已含 dense 排序，L3 只是在融合候选池内用原始余弦重新排序，存在收益上限。不假装为 cross-encoder，不引入任何新模型。

## 3. 指标、分项与测量

- **主指标（门禁依据）**：`eval.py::retrieval_metrics(item, hits, ks=(1,5))`，对 90 道可答题逐题计算后取均值：`chunk_recall@1/@5`、`doc_recall@1/@5`、`hit@1/@5`、`full_hit@1/@5`。分项：`all`（90）、`simple`（50）、`multi_hop`（20）、`table_timing`（20）；同时记录计数（x/20 等）。unanswerable（30）按 `eval.py` 口径返回 None，不计入检索指标，但**计入延迟/调用统计**（实际检索会跑全部 120 题）。
- **次要指标**：§2 L1 定义的 gold quote 覆盖率（@1/@5，seed-only vs expanded），独立于 `eval.py`，不参与门禁。
- **调用与成本**：
  - 建索引：chunk 数、批次数、请求次数、重试/失败次数、累计 prompt_tokens（取自响应 `usage.prompt_tokens`）、网关报告的 `cost`/`list_cost`（如有）、建索引墙钟秒数与均值延迟/批。
  - 查询期：每层 120 题的总 embedding 调用次数、prompt_tokens、报告成本；每层每题检索延迟（ms，mean/p50/p95）、查询 embedding 延迟（L2/L3，mean/p95）、合计延迟（含 embedding）。L0/L1 的 embedding 调用为 0。
  - 全量运行墙钟总时长。
- 计时仅在单进程、顺序执行下测量；检索延迟含 dense 内存矩阵点积但不含 chunk 向量加载/建索引时间。

## 4. 门禁（写定，不调参）

全栈候选 = **L3（L0→L1→L2→L3 累计）**。必须同时满足：
1. **G1**：L3 总体 `full_hit@5`（90 题均值）**不低于基线 0.7778（≥70/90）**；
2. **G2**：L3 `multi_hop full_hit@5` **≥ 12/20（≥0.60）**。

判定规则：
- 两项同时满足 → 门禁通过，可进入下一步（下一会话另行预注册端到端改动/LLM 评测）；本轮**仍不改默认行为**。
- 任一不满足 → 门禁不通过：**如实记录事实，不调参、不追加试验层**；中间层（L1/L2）的指标与门禁对照仅作探索性报告，不替代 L3 正式判定。
- L1 主指标按定义恒等于 L0，不单独设门禁。
- 若运行期出现基础设施失败（网关错误/超批次），仅允许对失败批次重试与断点续跑，不改算法；失败与重试如实记录。

## 5. 实施与产物

- 实现：`real_datasheet_qa/retrieval_hybrid.py`（`EmbeddingClient`、`DenseIndex`/缓存、`HybridRetriever`：`baseline()`/`with_expansion()`/`rrf()`/`rerank()` 或统一 `retrieve(layer)`；不打印密钥）。
- 脚本：`real_datasheet_qa/experiments/p2_hybrid/run_ablation.py`（`--limit` 小样本调通、`--build-index`；默认全量只跑一次）。
- 产物（均在 `real_datasheet_qa/experiments/p2_hybrid/`）：`pre_run.json`（冻结哈希、基线、配置、环境）、`ablation_results.json`（逐题 + 汇总 + 门禁）、`report.md`、`run.log`。
- 缓存：`index/real_datasheet/embeddings/`（float16 `.npy` + meta；gitignored；含模型名与 `chunks.jsonl` 哈希，失配则重建）。
- 测试：`tests/test_retrieval_hybrid.py`（离线、假 embedder；不触网、不依赖真实索引/密钥）。
- 执行顺序：先写预注册（本文件）→ 实现与离线测试 → `--limit` 小样本（≤10 题）验证管线与缓存断点 → 全量一次。

## 6. 预注册预期（方向性，非结论）

- L1：主指标恒等 L0；gold quote 覆盖（expanded）应不低于 seed-only（同页相邻块可覆盖被切分的 quote），但不保证每页都有相邻块（836 页仅单块，扩展无增量）。
- L2：BM25+embedding RRF 可能提升 simple/table 或 `chunk_recall@1`，但 dense 对型号/数值/表格精确匹配可能弱于 BM25，multi_hop 的双文档覆盖与页级 `full_hit@5` 是否达到 12/20 不确定；RRF 等权可能稀释 BM25 的实体路由优势。
- L3：因无 cross-encoder，仅在同一稠密空间内重排，预期增益有限，甚至与 RRF 的方向冲突（dense 已在融合中）。
- 若门禁未过，结论应为「在预注册参数下，该混合+重排方案不足以替代/叠加当前默认检索」，而非否定混合检索本身。

## 7. 结果（2026-12-24 追加；不改 §1–§6）

- **执行**：先 `--types multi_hop --limit 4` 小样本调通管线（`smoke_results.json`/`smoke.log`），再全量运行一次（`run.log`）。全量 UTC 2026-12-23T17:24:31Z → 17:28:09Z（本地 2026-12-24），墙钟 **218.4 s**；120 题（90 可答），k=5；**无答案 LLM 调用**。产物：`real_datasheet_qa/experiments/p2_hybrid/ablation_results.json`、`report.md`、`pre_run.json`、`run.log`、`smoke_results.json`、`smoke.log`。
- **冻结复核**：`questions.jsonl` / `eval.py` / `common.py` / `retriever.py` / `manifest.json` / `chunks.jsonl` / `index_meta.json` 的 sha256 均与 §1.1 一致（0 漂移）；L0 复算指标与 §1.2 逐项一致。`ask.py` 在写定后被并行会话改动（当前 sha256 `7f85df27…` ≠ 写定值 `0805a8d0…`），本实验不读取/不使用 `ask.py`（仅记录）；
- **embedding 索引构建**（小样本运行实际远程构建；全量运行 `cache_hit=True`，0 远程调用）：`opencode-go/qwen3-embedding-8b`，4096 维，5940 chunks × 93 批（batch=64），93 次远程调用，0 重试，0 失败；prompt_tokens=1,401,802；网关报告 cost=0.0（订阅/额度），`opencode.list_cost`=0.01401802；build 墙钟 423.9 s（远程 422.7 s）。缓存 `index/real_datasheet/embeddings/opencode-go_qwen3-embedding-8b.a8d7b448a0f8b0d3.f16.npy`（float16、单位化，46.41 MB）+ meta（model/dim/count/chunks sha256）。
- **查询期 embedding**：共享 1 次/题（L2 与 L3 复用同一查询向量）；120 次调用，0 重试/失败；prompt_tokens=4326；cost=0.0，list_cost=0.00004326；查询 embedding 延迟 mean/p50/p95 = 1795/1696/3091 ms。
- **主指标（90 可答题）**：

| 层 | chunk_recall@1 | chunk_recall@5 | doc_recall@1 | doc_recall@5 | hit@1 | hit@5 | full_hit@1 | full_hit@5 |
|---|---|---|---|---|---|---|---|---|
| L0_baseline | 0.6222 | 0.8333 | 0.8889 | 1.0000 | 0.7000 | 0.8889 | 0.5444 | 0.7778 (70/90) |
| L1_page_expansion | 0.6222 | 0.8333 | 0.8889 | 1.0000 | 0.7000 | 0.8889 | 0.5444 | 0.7778 (70/90) |
| L2_rrf | 0.5778 | 0.8556 | 0.8889 | 1.0000 | 0.6556 | 0.9111 | 0.5000 | 0.8000 (72/90) |
| L3_rerank | 0.5278 | 0.7944 | 0.8889 | 0.9722 | 0.5667 | 0.8667 | 0.4889 | 0.7222 (65/90) |

- **分项（means；括号为计数）**：

| 子集 | 层 | chunk@1 | chunk@5 | doc@1 | doc@5 | hit@1 | hit@5 | full@1 | full@5 |
|---|---|---|---|---|---|---|---|---|---|
| simple (50) | L0 / L1 | 0.66 | 0.88 | 1.00 | 1.00 | 0.66 | 0.88 | 0.66 | 0.88 (44/50) |
| simple | L2 | 0.64 | 0.90 | 1.00 | 1.00 | 0.64 | 0.90 | 0.64 | 0.90 (45/50) |
| simple | L3 | 0.66 | 0.84 | 1.00 | 1.00 | 0.66 | 0.84 | 0.66 | 0.84 (42/50) |
| multi_hop (20) | L0 / L1 | 0.35 | 0.65 (13) | 0.50 | 1.00 | 0.70 | 0.90 (18) | 0.00 | 0.40 (8/20) |
| multi_hop | L2 | 0.35 | 0.70 (14) | 0.50 | 1.00 | 0.70 | 0.95 (19) | 0.00 | 0.45 (9/20) |
| multi_hop | L3 | 0.175 (3.5) | 0.625 (12.5) | 0.50 | 0.875 (17.5) | 0.35 (7) | 0.95 (19) | 0.00 | 0.30 (6/20) |
| table_timing (20) | L0 / L1 | 0.80 | 0.90 | 1.00 | 1.00 | 0.80 | 0.90 | 0.80 | 0.90 (18/20) |
| table_timing | L2 | 0.65 (13) | 0.90 | 1.00 | 1.00 | 0.65 (13) | 0.90 | 0.65 (13) | 0.90 (18/20) |
| table_timing | L3 | 0.55 (11) | 0.85 (17) | 1.00 | 1.00 | 0.55 (11) | 0.85 (17) | 0.55 (11) | 0.85 (17/20) |

> `chunk_recall`/`doc_recall` 在 multi_hop（2 gold 页）按 `eval.py` 口径以 0.5 为步长，故计数出现 3.5/12.5/17.5。

- **次要指标（gold quote 覆盖，不参与门禁）**：L1 主指标结构性恒等 L0，但 `expanded_text` 使 all 的 `gold_quotes_covered@5` 66→69/90、`any@5` 75→79/90，multi_hop `covered@5` 7→8/20、`any@5` 16→18/20；L2 的 `expanded` 覆盖最高（all `covered@5` 71/90、`any@5` 79/90；multi_hop `covered@5` 10/20、`any@5` 18/20；seed-only 为 63/90、73/90、6/20、16/20）；L3 `expanded` all `covered@5` 66/90、multi_hop 7/20（因命中池本身变差）。
- **延迟**：检索 mean/p95（ms）L0 2.10/5.19、L1 1.80/5.00、L2 4.52/7.58、L3 4.49/8.01；含查询 embedding 合计 mean/p50/p95：L0/L1 同检索，L2 1799.5/1696.2/3094.8、L3 1799.5/1696.2/3094.5（L2/L3 共享同一查询 embedding；延迟主要来自每次约 1.8 s 的 embedding 调用）。
- **门禁判定（正式，§4）**：候选 L3 **不通过**。G1 L3 总体 `full_hit@5`=0.7222（65/90）< 基线 70/90（0.7778）→ 未达标；G2 L3 `multi_hop full_hit@5`=0.3000（6/20）< 12/20 → 未达标。按协议：仅记录事实，不调参、不追加试验层。
- **探索性对照（不替代正式判定）**：L2_rrf G1 通过（72/90 ≥ 70/90），G2 未通过（9/20 < 12/20）；其代价是 `@1` 整体下降（chunk_recall@1 56→52、hit@1 63→59；table_timing `full_hit@1` 16→13）——RRF 提升了 `@5` 的大覆盖（chunk@5 75→77、hit@5 80→82、full_hit@5 70→72）但把部分精确命中的页对挤出第 1 位。L3 的 bi-encoder 余弦重排在 RRF 候选池内进一步伤害 BM25 精确匹配（简单/表格分项 `@1` 与 `@5` 均降），并非真正 cross-encoder 重排，符合 §6 对收益有限的预期。
- **与 P1 的叠加性（未实测）**：本轮未读取/修改 P1 目录，也未共享参数；预注册写定时 `n1-preregistration-p1-multihop.md` 不存在。结构上 L2/L3 是「查询文本 + 查询向量 → 排序」层，`rrf_fuse` 可合并多条排名列表，若 P1 产出多条子查询可在查询侧组合；L1 `expanded_text` 与排名正交；但需另行预注册验证，不宣称兼容或组合效果。
- **未做**：未改默认 `retriever.py`/`ask.py`/`eval.py`/`questions.jsonl`/索引/模型配置；未做端到端答案评测；未做参数敏感性/显著性检验；未覆盖不可答拒答行为。

