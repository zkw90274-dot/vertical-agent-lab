# N1-P1/P2 失败归因与下一步修复分析（2026-12-24）

> 范围：仅基于已提交的预注册、实验产物与逐题数据做离线归因；不改默认问答 / 检索 / 评测口径，不在同一批题上追加调参运行。
> 数据源：`real_datasheet_qa/experiments/p1_multihop/{gate_results.json,report.md}`、`experiments/p2_hybrid/{ablation_results.json,report.md}`、`experiments/p1_claim_support/{summary.json,report.md}`、冻结 `questions.jsonl` / `h6_max_tokens/eval_results.jsonl`。
> 纪律：同一 120 题已被 H1–H6 与 P1/P2 反复使用；本文件是**探索性**归因，不是独立验证。据此提出的第二轮必须另行预注册并标注非盲。

## 1. P1 多跳检索（round 1：`retrieval_v2.py`）：门禁未通过

结果：multi_hop 20 题 `full_hit@5` 8→10/20（门槛 ≥12）、gold-quote 2/2 7→10/20（门槛 ≥11）、
非 multi 100/100 一致、基线 `full_hit` 退化 4/20（门槛 ≤1）；零 LLM、0.9 s。
逐题：新获得 `q052,q055,q058,q064,q066,q067`（6 题）；退化 `q051,q054,q061,q068`（4 题）。

### 1.1 已量化的机制

| 机制 | 证据 |
|---|---|
| 文档聚焦查询改写页排序 | 4 道退化题各丢失 1 个 gold 页，且该文档的聚焦查询 top 页都不同于基线：q051 tps62840 p.22→p.23；q054 esp32-s3 p.19→p.6；q061 tp4056 p.11→p.6；q068 tp4057 p.7→p.5。v2 的 per-doc 查询只含分配到该文档的子句（无文档标识的子句被丢弃，仅保留“前者/后者”特例），再叠加术语表扩展与文档标识剥离，整题 BM25 的页内排序被改写。 |
| 同页兄弟扩展占满名额 | Tier 1 每文档 1 chunk（2 个）+ Tier 2 每个 Tier 1 页各 1 个同页兄弟（2 个）+ Tier 3 仅 1 个名额 → 两文档题最多只覆盖 3 个不同页。均值重复页槽位从基线 0.45 升到 v2 1.30，平均不同页数 4.55→3.70。退化题都表现为“聚焦页的兄弟 chunk 占位，基线里的另一个 gold 页被挤出 top-5”。 |
| 新获得页来自聚焦查询与页覆盖 | 6 道 gain 中，缺失的 gold 页正是对应文档的聚焦 top 页（q052 tps63020 p.10、q055 ES7210 p.2、q058 ICM p.15 与 SPH p.2、q064 mspm0g3507 p.32、q066 aht20 p.7）；q067 另靠 Tier 3 补到 ina333 p.16。 |

### 1.2 假设（代码审阅可解释，但未单独消融）

- 术语表把 conditions / performance / test / characteristics 等泛词扩展进英文查询，稀释排序信号。
- 中文长条件句按标点/连词切得过碎，丢失限定条件；中文手册（stc32g-cn）的英文扩展无效。
- 同页多 chunk 时纯词面加权难稳定选中含表格数值的正确 chunk。

### 1.3 对第二轮的直接含义

- 不能继续“整题重排 + 同页兄弟扩展”：它同时制造 6 个 gain 与 4 个 loss。
- 可检验的设计：**以基线 top-k 为锚**（保护每文档最早的基线命中与文档聚焦 top 页），只把未被保护的尾部基线槽位替换为“缺失的聚焦 top 页 chunk”，不再添加同页兄弟。退化由锚保护消除，gain 由聚焦页补入保留。→ 见 `n1-preregistration-p1-multihop-round2.md`。
- **Round 2 结果（2026-12-24）**：门禁通过——full_hit@5 8→15/20、gold-quote 2/2 7→12/20、非 multi 100/100 一致、基线退化 0/20（零 LLM、1.67 s）；已接入 `retriever.py` 多文档分支（`_retrieve_baseline` 保留原 H3 行为）。详见 round 2 预注册 §7–§8。

## 2. P2 混合检索与重排消融（`retrieval_hybrid.py`）：门禁未通过

| 层 | full_hit@5（90 可答） | multi_hop 20 题 | 相对前层增/失 |
|---|---|---|---|
| L0 基线 BM25 | 70 | 8 | — |
| L1 +页扩展 | 70 | 8 | 同 L0（扩展文本不进 chunk 级指标） |
| L2 +BM25/dense RRF | 72 | 9 | +7 / −5 |
| L3 +embedding 余弦重排 | 65 | 6 | 相对 L2 **+0 / −7** |

- **L2 RRF**：净 +2，但逐题是 7 得 5 失；增益分散在 simple（q012/q042/q043）、multi_hop（q060/q064）、table（q079），损失同样分散（q032/q046/q061/q068/q087）。平均不同页数从 4.55→4.80（几乎不动），说明 dense 图的加入没有稳定改善页覆盖，只是打乱了排序。
- **L3 余弦重排**：相对 L2 **0 得 7 失**（simple q008/q014/q047、multi_hop q056/q062/q063、table q074）；multi_hop 文档覆盖从 2.0 降到 1.75、不同页数 4.8→4.65。它把 top-10 按“chunk 文本与查询的 bi-encoder 余弦”重排，偏好表面相似的单页 chunk，进一步挤压跨文档/多页证据。
- **成本与可用性**：确认网关有 `opencode-go/qwen3-embedding-8b`（4096 维）；全量消融 218.4 s；查询 embedding 均值 1795 ms、P95 3091 ms、最大 5559 ms（120 次调用，无失败）。即使有效，在线增加 ~1.8 s 也不可接受；网关无 cross-encoder rerank 模型（L3 是 bi-encoder 相似度，不是 rerank 模型）。
- **结论**：不是单点 bug，而是“现有 bi-encoder + chunk 级 RRF/重排”在本检索任务上无稳定增益；按预注册不再在同一批题上追加试验层，**不集成、不作为默认**。若未来再做，需要页级融合/覆盖约束或真正的 cross-encoder，并在独立留出集上验证。

## 3. P1 Claim 支持校验与拒答校准：门禁只有 `audit_only` 通过

### 3.1 数据

- 120 题、181 claims；非拒答可答作答 93 claims：supported 88（94.6%）、unsupported 5（5.4%）。
- 5 条 unsupported：`q007#2`（missing_required_anchors：10 ms 为推导值）、`q033#0`（missing_required_anchors：802.11n/MCS0-7/20/40 MHz 是引文之外的细节）、`q035#1`（missing_required_anchors：10K 上拉不在所引引文）、`q054#1` 与 `q063#0`（rejected_citation_dominant）。其中 4 条所在答案在 H6 判对（q007/q033/q035/q063），1 条判错（q054）。
- 反向漏检：`q043`（引用有效但选错页）与 `q060`（把曲线坐标刻度当测试条件）被判 accepted，H6 判错——词面锚点不能验证“引文是否真的支持结论”。
- 金标：仅 67 条 AI 辅助标签（`labeler=ai-assisted (NOT human)`，与 checker 一致 66/67=98.5%）；LLM 裁判 1 次空回复，仅作诊断；无人工金标。

### 3.2 为什么所有新增拒答策略都不过

| 策略 | 可答正确 | 过度拒答 | G1 ≤19 | G2 ≥62 | 总判定 |
|---|---|---|---|---|---|
| `audit_only` | 62 | 19 | ✓ | ✓ | 通过 |
| `strict_any_unsupported` | 58 | 24 | ✗ | ✗ | 未通过 |
| `strict_any_non_supported` | 58 | 25 | ✗ | ✗ | 未通过 |
| `all_claims_unsupported` | 61 | 20 | ✗ | ✗ | 未通过 |

- **门禁没有余量**：G1 阈值 19/90 = 基线过度拒答 19/90，G2 阈值 62/90 = 基线正确数 62/90。任何新增拒答，只要拒掉的是答对题，就同时破 G1 与 G2；这三种策略分别新增 1–5 条拒答，其中 4/5 落在答对题上。
- **误报来源**：checker 的 `missing_required_anchors` 规则把“答案补充了未出现在所引引文中的推导/细节”一律视为 unsupported（3 条 false positive）；这类判断需要语义蕴含或人工校准，词面锚点无法区分“合理推导/补充”与“幻觉”。
- **漏报来源**：引用有效子串但不等于支持结论（q043 选错页、q060 误读曲线）无法由词面规则发现。
- 结论：不是实现 bug，而是**指标无余量 + 校准数据缺失**。当前唯一合规策略是 `audit_only`；自动拒答不启用。下一步必须先建人工金标（100–200 条），再考虑 claim 级“提示/审计标签”（不改变拒答）而不是自动拦截。

## 4. 交叉结论与修复顺序

1. **已修复并验证**：多跳检索 round 2（规则确定性、零成本、门禁 1.67 s）——门禁通过并接入；见 round 2 预注册 §7–§8。
2. **当时暂不修（结构性）**：混合检索（需 cross-encoder/页级融合与新留出集）；自动拒答（需人工金标 + 拒绝策略重新设计）。**round 2 更新见 §5**：混合检索已通过门禁但未接入；自动拒答仍未启用。
3. **公共缺口**：独立留出集 v0.2 与人工金标仍未建立——在此之前所有门禁结论都只对冻结的 120 题探索性成立，不外推。

## 5. 修复结果更新（2026-12-24，round 2）

- **P1 多跳检索**：round 2 门禁通过（full_hit@5 8→15/20、gold-quote 7→12/20、非 multi 100/100、基线退化 0/20），已接入 `retriever.py` 多文档分支；见 `n1-preregistration-p1-multihop-round2.md` §7–§8。
- **P2 混合检索**：round 2（`n1-preregistration-p2-hybrid-round2.md`）在已升级的当前默认检索上做“Qwen3 指令化查询 embedding + 重复页槽位 dense 页补位”，通过五门禁（总体 78/90、multi_hop 15/20、相对当前默认 +1 且 0 退化）；**未接入默认**（在线查询 embedding ~1.8 s/次；非盲探索；无独立留出集）。
- **P1 Claim 支持**：checker v2（斜杠成对标识符匹配 + 通用大写词停用；`n1-preregistration-p1-claim-support-round2.md`）在 2026-12-24 新快照（round 2 检索 + `group/claude-chain`）上使 `strict_any_unsupported`（62/90、18/90、30/30）与 `all_claims_unsupported`（63/90、16/90、30/30）通过历史门禁 G1–G3；H6 对照结论不变（仅 `audit_only` 通过）。注意：新快照基线 64/90、14/90，两策略相对新基线下降 2/1 正确、增加 4/2 过度拒答；绝对阈值不等于无退化；**不启用自动拒答**。
- 限制不变：无独立留出集 v0.2 / 人工金标；以上均非盲、同 120 题探索性，不外推。
