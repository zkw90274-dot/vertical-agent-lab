# N1-P1 预注册：multi_hop 确定性实体锚定检索（clause 拆分 + 术语表扩展 + 页/同页上下文扩展）（H4 之后重做）

- 写定日期：2026-12-24
- 状态：**§1–§6 在实现与任何检索结果之前写定；§7「结果」在门禁运行后追加，追加时不改 §1–§6**（若门禁通过，§8 另记全量端到端结果）。
- 前序文件：`docs/literature/n1-preregistration.md`（H1/H2）、`n1-preregistration-h3.md`（实体路由）、`n1-preregistration-h4.md`（LLM 按文档子查询，门禁未过）、`n1-preregistration-h5.md`、`n1-preregistration-h6.md`、`n1-v0.1-keyword-review.md`。
- 关联记录：`real_datasheet_qa/experiments/h4_subquery/`（失败方案 H4）、`real_datasheet_qa/experiments/h6_max_tokens/`（当前默认全量）、`real_datasheet_qa/experiments/p1_multihop/`（本实验门禁）、`real_datasheet_qa/experiments/p1_multihop_full/`（门禁通过后的全量）。
- 范围：**只重做 multi_hop 检索**（方案 P1）。只读本地索引 `index/real_datasheet/`；不联网；不读/打印 `.env`；**不使用任何 LLM 拆解子问题**（不重跑 H4）。

## 0. 披露：非盲设计、探索性与并行边界

- **非盲设计（探索性）**：本方案在查看过 H6/H5 基线的逐题检索结果与失败题（multi_hop `full_hit@5` 8/20、gold-quote 2/2 7/20；q052/q053/q055/q058/q059/q060/q064/q065/q066/q067/q069/q070 等缺失第二跳页或错 chunk）后写定，并查阅了本地索引中这些题 gold 页/相邻 chunk 的文本结构（页内 chunk 切分、表格/曲线页特征）以确定「同页上下文扩展」与「表格感知」的可行形态。因此本实验属**探索性分析**，不是盲测；同一 120 题已被 H1–H6 多次使用；`multi_hop` 仅 n=20（1 题=5 个百分点）；**不做显著性宣称、不外推到其他语料/模型/提示模板**。
- **基线**：当前工作区默认检索 = H3 实体路由 + BM25（`retriever.py` sha256 `7d45e929…`），与 H5/H6 检索逐题一致（本文件写定时已用 `DatasheetRetriever.retrieve` 对 120 题复核，与 H6 `eval_results.jsonl` 的 `hits` 投影 0 差异）。
- **并行边界**：仓库另有并行会话在做 P1 claim-support（`support_check.py`、`experiments/p1_claim_support/`）与 P2 混合检索（`experiments/p2_hybrid/`）。本任务只使用 `docs/literature/n1-preregistration-p1-multihop.md`、`real_datasheet_qa/retrieval_v2.py`、`tests/test_retrieval_v2.py`、`real_datasheet_qa/experiments/p1_multihop/`、`real_datasheet_qa/experiments/p1_multihop_full/`；**不改** `retriever.py` 的默认行为（除非门禁通过，届时只改 `DatasheetRetriever.retrieve` 的 `|M|≥2` 分支并保持 API/字段/测试兼容），不读写其他 P1/P2 文件，不改共享文档（README/LOG/VERIFICATION/week12 清单/`tern_app.py`/`ask.py`），不执行 git 写操作，不读 PDF。

## 1. 冻结对象与基线

### 1.1 冻结文件 sha256（写定时刻现算）

| 文件 | sha256 | 说明 |
|---|---|---|
| `real_datasheet_qa/questions.jsonl` | `ebe5011d10a2d113d89985171a1fca4269dc15467bc77a5488b087419ef15324` | 冻结（不改题目/关键词/gold） |
| `real_datasheet_qa/eval.py` | `43e1085016ca5a7804095ec196532d8d145095716e77679da8f9ba20dd09025e` | 冻结（不改评分口径/检索指标口径） |
| `real_datasheet_qa/common.py` | `2a5283d0701925f6baf8582f775142b9b7d9723d8fecdfd55879108cd7f70db6` | 冻结（复用 `match_text`/`locate_quote`） |
| `real_datasheet_qa/manifest.json` | `950592ef629cc4e78aef5475e21bd27816578cb6da4a869889fa0cf1f06abba6` | 冻结 |
| `real_datasheet_qa/retriever.py` | `7d45e9290a34d3d8079e0d5c40ef9ec47725db974499d88dfde466f66acb3068` | 门禁阶段不改；门禁通过后只改 `retrieve()` 的 `|M|≥2` 分支（见 §3.4） |
| `real_datasheet_qa/ask.py` | `7f85df275f7c8a8dd2d66b9653a854280c7817ec5424643cf9385b1aa66626ef` | 不改（当前工作区含 P0 `on_phase` 改动与 H5 提示词、H6 `max_tokens=4096`） |
| `real_datasheet_qa/report.md` | `5fee6f8b237150bfee4470b09ae554645319e563b20e1930c6ebeeb73f9a3a05` | 冻结，不覆盖 |
| `real_datasheet_qa/eval_results.jsonl` | `3cb1ced1bed11e474e25a09df8d8f689023e4e0b99e84d8ccd6a61150f50b9a9` | 冻结，不覆盖 |
| `real_datasheet_qa/eval_summary.json` | `1508344255b2c1bdb9db3eb9220b0a2bff9b76235f4fdc219a8ad10a89dfaa2f` | 冻结，不覆盖 |
| `real_datasheet_qa/experiments/h6_max_tokens/eval_results.jsonl` | `91a79ce337becf00fe512067dbe6218f7ca59f270d02822a6b2c4581012e69af` | 当前默认全量基线（只读） |
| `real_datasheet_qa/experiments/h6_max_tokens/eval_summary.json` | `7eafeb16fd6f796be7f90393fcf4d5d2cbbb4235b8bc40c535be5bb71b80e2f2` | 基线汇总（只读） |

索引：`index/real_datasheet/` 30 文档 / 2527 页 / 5940 chunks / vocab 42240；BM25 k1=1.5、b=0.75、avgdl=120.93。不改索引。

### 1.2 基线数字（H6 全量，检索与 H5/H3 相同；来源 `experiments/h6_max_tokens/eval_results.jsonl`、`eval_summary.json`、`report.md`）

- 运行：120 题（50 simple / 20 multi_hop / 20 table_timing / 30 unanswerable），模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`，temperature=0.0，top-k=5；墙钟 414.0 s；成本 $0.0659；平均延迟 3263 ms、平均检索延迟 3.0 ms。
- 答案：可答题准确率 **62/90（68.9%）**；simple 43/50（86.0%）、multi_hop **4/20（20.0%）**、table_timing 15/20（75.0%）；unanswerable 拒答 30/30；过度拒答 19/90（multi_hop 11/20）；引用有效率 93/95（97.9%）；解析失败 0/120；模型调用失败 1/120。
- 检索（90 道可答题，`retrieval_metrics` 口径）：all hit@5 0.889 / full_hit@5 0.778 / chunk_recall@5 0.833 / doc_recall@5 1.000；simple hit@5 0.88 / full_hit@5 0.88；table_timing hit@5 0.90 / full_hit@5 0.90。
- **multi_hop 检索基线**：hit@1 0.70 / hit@5 0.90（18/20）/ `full_hit@5` 0.40（**8/20**：q051/q054/q056/q057/q061/q062/q063/q068）/ chunk_recall@5 0.65 / doc_recall@5 1.000。
- **gold-quote 基线**（离线口径，同 H4：用 `common.match_text` 检查 top-5 chunk 文本拼接是否含两条 `gold_quotes`）：**7/20**（q051/q054/q056/q057/q059/q062/q063）。
- 路由事实：120 题中 `match_query_docs(question, doc_identifiers)` 返回 `|M|≥2` 的**恰好是全部 20 道 multi_hop**（每道 `|M|=2`）；其余 100 题 `|M|≤1`。
- H4（LLM 按文档子查询）门禁失败（`full_hit@5` 11/20 < 12、gold-quote 9/20 < 11），代码已恢复；**本实验不重跑同一方案、不调用 LLM**。

## 2. 假设

**H_P1（单变量：仅 multi_hop 检索，`|M|≥2` 分支）**：H3 已把 multi_hop 路由到 2 份目标文档（doc_recall@5=1.000），失败主要发生在**文档内排序与证据覆盖**：(a) 整句中文问句在英文手册内只能靠少量 ASCII 术语打分，且文档标识符 token 在文档内分布均匀、只贡献噪声；(b) 中文意图词（如“欠压锁定”“群延迟”“容性负载”“输入阻抗”“相邻信道选择性”）与英文手册词面不匹配；(c) 单页被切成多 chunk，top-5 命中 gold 页却选错同页 chunk（q061/q068）。因此，在**不调用 LLM**、仅依赖确定性规则的前提下：

1. **实体锚定 + clause 拆分**：按标点/并列连词把问题切成子句，按子句内出现的文档实体（或“前者/后者”）把子句分配给对应文档；每文档用自己的子句作为检索查询；
2. **标识符去噪**：从文档内查询中移除该文档自身的标识符 token（路由已完成，文档名在文档内不具区分度）；
3. **术语表扩展**：用固定中英电子/数据手册通用术语表把中文意图词扩展为英文检索词（保留原中文词，兼容中文手册）；
4. **表格感知加权**：对含数字的条件/数值 token 与单位 token 在文档内打分时加权；
5. **有限轮次补证 + 页/同页上下文扩展**：每个文档先取最佳页的最佳 chunk，再在同页最多补 1 个同页兄弟 chunk（提升 gold-quote 覆盖），剩余名额按文档轮询取下一页；
6. 任一文档首轮无命中时，对该文档用整句问题做 1 次补充检索（最多 2 轮）。

预期：multi_hop `full_hit@5` **8/20 → 11–15/20**，gold-quote 2/2 **7/20 → 10–14/20**；非 multi 100 题输出与基线逐字节一致（v2 对其不生效）。端到端（若全量）受答案阶段限制，不在此承诺。

## 3. 改动与算法（精确设计）

### 3.1 新模块 `real_datasheet_qa/retrieval_v2.py`（不改 `retriever.py` 默认行为）

复用 `retriever.py` 的 `BM25Index`、`tokenize`、`normalize_entity_text`、`extract_entity_tokens`、`match_query_docs`。模块提供：

```python
def split_clauses(question: str) -> list[str]
def assign_clauses(question: str, matched_docs: list[str], doc_identifiers: dict[str, set[str]]) -> dict[str, list[str]]
def build_doc_query(doc: str, clauses: list[str], doc_identifiers: dict[str, set[str]]) -> str
def expand_glossary(text: str) -> str
def doc_scores(retriever, query: str, doc: str) -> dict[int, float]
def retrieve_v2(retriever, question: str, k: int = 5, matched: list[str] | None = None) -> list[dict[str, Any]]
```

`retrieve_v2(retriever, question, k, matched=None)` 的精确行为：

- `k <= 0` → `[]`。
- `matched = matched if matched is not None else match_query_docs(question, retriever.doc_identifiers)`。
- **`len(matched) < 2` → 直接返回 `retriever.retrieve(question, k=k)`**（非 multi 100 题输出与基线完全一致）。
- `len(matched) >= 2`：
  1. `clauses = split_clauses(question)`；`per_doc_clauses = assign_clauses(...)`。
  2. 对每个 `doc`：`doc_query = build_doc_query(doc, per_doc_clauses.get(doc, []), doc_identifiers)`；若 `doc_query` 为空（去空白后）则用整句 `question`。
  3. **轮次 1**：`scores = doc_scores(retriever, doc_query, doc)`（见 §3.2）。
  4. **轮次 2（有限补证）**：仅当轮次 1 的 `scores` 为空（该文档无任何 token 命中）时，用整句问题执行 `full_scores = doc_scores(retriever, question_without_identifiers, doc)`，按 `max(scores, full_scores)` 合并（同一 chunk 取较大分）。每文档最多 1 次补证、总轮次上限 2；不做更多轮。
  5. 若所有文档 `scores` 都为空 → 回退 `retriever.retrieve(question, k=k)`。
  6. 每文档按 `(-score, chunk_idx)` 排序得到 `R_d`；按首次出现顺序把 chunk 归并为页 `P_d`，页序 = 页内最佳 chunk 的排名。
  7. **选槽（总预算 k）**：
     - **Tier 1（实体锚定 · 每文档最佳页）**：各文档按 `(-R_d[0].score, doc 文件名)` 升序轮询，取文档最佳页的最佳 chunk（每文档 1 条），直到 k 填满或文档用完；
     - **Tier 2（同页上下文扩展）**：对每个已入选的页（按 Tier 1 顺序），最多补 **1** 个该页上排名最高的未选兄弟 chunk（`SIBLING_CAP_PER_PAGE = 1`）；各文档轮询，直到 k 填满；
     - **Tier 3（剩余页补位）**：按 Tier 1 文档顺序轮询各文档 `R_d` 中尚未入选的 chunk（跳过已入选页的剩余兄弟），直到 k 填满。
  8. 用 `retriever._make_hit(idx, score)` 生成 hit（字段与 `retrieve` 完全一致：`chunk_id/doc/page/score/text/citation`；`score` 为加权 BM25 原始分 `round(..., 4)`）。
  9. 返回顺序 = 入选顺序（Tier 1 → Tier 2 → Tier 3）。

### 3.2 打分规则（加权 BM25，复用索引与 k1/b）

对查询文本 `q`：`tokens = tokenize(q)`；若查询来自 `build_doc_query`，其已含术语表扩展后的文本。查询词权重 `w(t)`：

- 若 `t` 含数字（任意字符 `isdigit()`）或 `t` 属于固定单位集合 `UNIT_TOKENS`（`v, a, ma, ua, mv, hz, khz, mhz, ghz, us, ns, ms, s, pf, nf, uf, ohm, db, dbm, c, k, g, mw, w, %`）→ `w(t) = 2.0`；
- 否则 `w(t) = 1.0`。

`tf` 加权查询词频 `qtf[t] = count(t) × w(t)`。对文档 `doc` 的每个 chunk `idx`（只计 `chunks[idx]["doc"] == doc`）：

```
score(idx) = Σ_t qtf[t] · idf(t) · (tf(t,idx)·(k1+1)) / (tf(t,idx) + k1·(1 − b + b·dl(idx)/avgdl))
```

`idf(t)`、`k1`、`b`、`avgdl`、`dl(idx)`、`tf` 全部取自 `retriever.bm25`（与 `BM25Index.search` 同一公式，仅查询权重不同）；只对 `retriever.bm25.postings` 中出现的 token 累加。排序 `(-score, chunk_idx)`。

### 3.3 规则细节（确定性、有限、写死）

**3.3.1 `split_clauses(question)`**：按以下分隔符切分（保留非空段，去首尾空白，丢弃长度 0 的段；各分隔符按最长优先）：`。`、`；`、`;`、`？`、`?`、`，`、`,`、`而`、`同时`、`以及`、`并且`、`且`。不对英文逗号作数字内部切分保护（`1.65` 小数点不受影响；`3.3 V, TA` 会被切开，但子句分配按实体提及，丢失的只是无实体子句）。切分后**不合并**相邻段。

**3.3.2 `assign_clauses(question, matched_docs, doc_identifiers)`**：
- 对每个子句 `c`，用 `match_query_docs(c, {d: doc_identifiers[d] for d in matched_docs})` 得到提及的文档集合 `S`（只考虑 `matched_docs` 内的文档；`doc_identifiers` 中缺失的文档视为空集）。
- `|S| == 1` → 该子句归该文档。
- `|S| >= 2` → 该子句归 `S` 中全部文档。
- `S == ∅`：若 `c` 含 `前者` 且 `len(matched_docs) >= 1` → 归 `matched_docs[0]`；否则若 `c` 含 `后者` 且 `len(matched_docs) >= 2` → 归 `matched_docs[1]`；否则丢弃该子句。
- 输出保持各文档子句在原文中的顺序。

**3.3.3 标识符去噪**：对某文档 `doc`，令 `ids = doc_identifiers.get(doc, set())`；对查询文本分词 `tokenize(text)`，去掉满足 `len(t) >= 2 and (t in ids or any(t in ident for ident in ids))` 的 token（保留其余 token 顺序，以空格连接成新查询文本）。`mt`/`v` 等长度 <2 的 token 不受影响。`ids` 为空时不去噪。

**3.3.4 `expand_glossary(text)`**：遍历固定术语表 `GLOSSARY: list[tuple[str, str]]`（§3.5，按顺序）；若中文键 `zh` 出现在 `text` 中（字面 substring），把 `en` 追加到扩展结果（同一键只追加一次；`en` 原样追加，不重复去重已存在的英文词）。返回 `text + " " + " ".join(扩展词)`。仅对确定的中文键生效；术语表通用、不含题号/期望关键词/具体数值。

**3.3.5 `build_doc_query(doc, clauses, doc_identifiers)`**：
1. `text = " ".join(clauses).strip()`；若为空返回 `""`。
2. `text = expand_glossary(text)`。
3. 按 §3.3.3 去掉 `doc` 自身标识符 token。
4. 若结果 `tokenize` 为空 → 返回 `""`（调用方用整句问题兜底）。

**3.3.6 轮次 2 的整句查询**：`question_clean = 按 §3.3.3 去掉 doc 自身标识符 token 后的整句 question`（不扩展术语表，避免重复加权；若其 tokenize 为空则不执行轮次 2）。

**3.3.7 页/同页上下文扩展**：页由 `(doc, page)` 标识；兄弟 chunk = 同文档同页且未入选的 chunk，按 `(-score, chunk_idx)` 取第一个；每页最多补 1 个；`SIBLING_CAP_PER_PAGE = 1`。

**3.3.8 兜底与异常**：任何文档无命中不报错；全部为空 → 回退基线 `retrieve`；输入非 str 或空 → 返回 `[]`/回退基线；不抛异常。确定性：无随机、无时间依赖、无外部调用。

### 3.4 门禁通过后的最小集成（只在通过时执行）

`retriever.py::DatasheetRetriever.retrieve`：在计算 `matched = match_query_docs(...)` 之后、原有 `if not matched:` 之前增加：

```python
        if len(matched) >= 2:
            from real_datasheet_qa import retrieval_v2

            return retrieval_v2.retrieve_multi_hop(self, query, k=k, matched=matched)
```

其中 `retrieve_multi_hop(retriever, question, k, matched)` 执行 §3.1 步骤 1–9（不再重复匹配文档）。`|M|≤1` 路径与现有代码逐字节不变；不改 `BM25Index`、`tokenize`、`k1/b`、`_make_hit`、hit 字段。`tests/test_retriever_routing.py` 中若有多文档轮询断言（现有测试以 `|M|=2` 构造，期望 H3 轮询顺序），需确认兼容：门禁通过后运行全量测试；若既有测试与 §3.1 的新多文档顺序冲突，**只允许在 `retrieval_v2` 以新函数实现并在测试中改为覆盖 `retrieval_v2` 行为**，并在报告中明示（优先保持现有测试通过：若冲突不可调和则不集成并将该冲突记为失败条件之一，先更新预注册 §7 说明，不静默改测试）。见 §5.1 检查项。

### 3.5 固定术语表（中文键 → 英文扩展，写定后不改）

按顺序匹配、可重叠；仅中文字面出现即追加。R1（电压/电流/电源）：供电电压→`supply voltage vdd`；供电范围→`supply range supply voltage`；输入电压→`input voltage vin`；输出电压→`output voltage vout`；电压范围→`voltage range`；电压→`voltage`；电流→`current`；静态电流→`quiescent current`；休眠电流→`shutdown current sleep current`；欠压锁定→`undervoltage lockout uvlo`；阈值→`threshold`；关断模式→`shutdown mode`；恢复→`recovers restarts`；工作模式→`operating mode`；模式→`mode`；功耗→`power consumption`；电源→`power supply`。
R2（时序/数值/表）：唤醒时间→`wakeup time`；唤醒→`wakeup`；延迟时间→`delay time`；延迟→`delay`；异步请求→`asynchronous request`；边沿→`edge`；时钟频率→`clock frequency fscl`；系统时钟→`system clock`；脉冲周期→`pulse period`；周期时间→`period time`；低电平→`low period`；高电平→`high period`；时序→`timing`；上升时间→`rise time`；下降时间→`fall time`；频率→`frequency`；最小值→`minimum min`；最大值→`maximum max`；典型值→`typical`；上限→`maximum limit`；默认值→`default value`；测试条件→`test conditions`；测试→`test`；条件→`conditions`；特性→`characteristics`；曲线→`curve`；性能→`performance`；精度→`accuracy`；灵敏度→`sensitivity`；增益→`gain`；步长→`step`；比较器→`comparator`；热阻→`thermal resistance`；结温→`junction temperature`；通道→`channel`；参考信号源→`reference`；输入阻抗→`input impedance`；等效电阻→`equivalent resistance`；阻抗→`impedance`；电阻→`resistance`。
R3（数字滤波/音频/传感器/接口）：数字滤波器→`digital filter`；滤波器→`filter`；群延迟→`group delay`；容性负载→`capacitive load`；负载电容→`load capacitance load`；负载→`load`；差分→`differential`；模拟麦克风→`analog microphone mic`；麦克风输入→`microphone input mic input`；接收器→`receiver`；发送器→`transmitter`；发射器→`transmitter`；低功耗蓝牙→`bluetooth low energy ble`；相邻信道选择性→`adjacent channel selectivity`；信道→`channel`；应答→`acknowledge ack`；接收方→`receiver`；发送方→`transmitter`；上电复位→`power-on reset por`；待机模式→`standby mode`；等待模式→`standby suspend mode`；挂起模式→`suspend mode`；寄存器→`register`；校正→`correction`；软铁→`soft-iron`；硬铁→`hard-iron`；偏移→`offset`；补偿→`compensation`；高阻抗→`high impedance`；输出端→`output`；数据线→`sda data line`；输出负载→`output load`；波特率→`baud rate`；接口→`interface`；传输→`transfer`。

`UNIT_TOKENS = frozenset({"v","a","ma","ua","mv","hz","khz","mhz","ghz","us","ns","ms","s","pf","nf","uf","ohm","db","dbm","c","k","g","mw","w"})`；`NUMERIC_TOKEN_WEIGHT = 2.0`；`UNIT_TOKEN_WEIGHT = 2.0`；`SIBLING_CAP_PER_PAGE = 1`；`MAX_ROUNDS = 2`；`K = 5`。

## 4. 指标口径与门禁阈值

### 4.1 主指标（20 道 multi_hop，一次运行）

| 指标 | 口径 | 门禁阈值 | 基线 |
|---|---|---|---|
| multi_hop `full_hit@5` | `eval.retrieval_metrics(item, hits)[\"full_hit@5\"] == 1`（top-5 的 (doc,page) 覆盖全部 gold_pages） | **≥ 12/20** | 8/20 |
| multi_hop gold-quote 2/2 | 同 H4：`match_text` 检查 top-5 chunk 文本拼接同时含两条 `gold_quotes` | **≥ 11/20** | 7/20 |
| 非 multi 100 题不回归 | 对 120 题中 `|M|≤1` 的 100 题（simple 50 / table_timing 20 / unanswerable 30），`retrieve_v2(..., k=5)` 与 H6 `eval_results.jsonl` 的 hits 投影（`chunk_id/doc/page/score`）逐题完全一致 | **100/100 一致（0 不一致）** | 基线本身 |

**判定**：三项同时满足 = **门禁通过**；否则未通过。

### 4.2 记录项（不单独作为门禁，写入报告）

- 回归护栏（沿用 H4）：基线 `full_hit@5=1` 的 8 题（q051/q054/q056/q057/q061/q062/q063/q068）中新方案 `full_hit@5=0` 的题数，阈值 **≤ 1/20**，记为护栏 G4（与 G1–G3 一并判定；超过则门禁不通过）。
- 恢复题（基线 full_hit=0 → 新 full_hit=1 / gold-quote 2/2）、逐题 hits 对比、按文档 gold 页命中情况、逐题失败原因分类（缺页/错 chunk/路由无误但与页面无关）、hit@5、chunk_recall@5、doc_recall@5、新方案 top-5 的 gold 页数与 gold quote 数、v2 检索延迟（20 题逐题 ms、均值/P95）、回退触发次数（轮次 2 触发题号）、非 multi 100 题一致数。
- 失败题原因：输出新方案 top-5 chunk_id、gold 页/chunk、gold quote 是否在某页 chunk 中、是首轮还是补证轮、文档内排名，便于定性归因。
- 成本：本方案零 LLM、零外部调用，门禁阶段成本 $0；若之后跑全量，成本按 `eval.py` 统计，与检索层无关（仅记录报告）。

### 4.3 停止规则

1. 预注册写定并核对 §1.1 冻结 sha256 后才可编写 `retrieval_v2.py` 与 `gate.py`；写定后**不改 §1–§6 的假设、阈值、算法、参数、术语表与口径**。
2. 门禁只在 20 道 multi_hop + 100 道非 multi 上**运行一次**；**不在同批题上看到结果后再调参、改术语表、改顺序、改权重或复试**。
3. **门禁未过**：不集成 `retriever.py`，不改 `ask.py`，保留 `real_datasheet_qa/retrieval_v2.py` 与 `experiments/p1_multihop/`（门禁结果、报告、失败分析）；`retriever.py` 哈希须保持 `7d45e929…`。
4. **门禁通过**：按 §3.4 最小集成进 `retriever.py`，新增 `tests/test_retrieval_v2.py`，跑全量测试与 120 题 `eval.py` 一次；产物只写 `real_datasheet_qa/experiments/p1_multihop_full/`，**不覆盖** `real_datasheet_qa/report.md`、`eval_summary.json`、`eval_results.jsonl` 与任何既有实验目录。不做全量后的检索调参。
5. 运行无效判定：门禁脚本因代码异常/文件缺失中断 → 修复实现性 bug（不改算法/参数）后按原配置重跑一次并记录；因结果不符预期而改参数不属于允许范围。
6. 不做 `--limit` 部分运行替代全量；不以门禁结果替代端到端结论；全量结果即使准确率未升也如实记录，不再复试。

## 5. 评测协议与结果回写

### 5.1 门禁前静态检查（零 LLM）

1. 复核 §1.1 冻结 sha256；`ask.py`、`questions.jsonl`、`eval.py`、`common.py`、`manifest.json`、`report.md` 与冻结值一致。
2. `retrieval_v2.py` 不包含网络/LLM 调用、不读 `.env`、不读 PDF、不写任何既有产物；`gate.py` 只写 `experiments/p1_multihop/`。
3. 离线检查：`retrieve_v2` 对 100 道非 multi 题返回与 `retriever.retrieve` 完全相等的 hit 列表；对 20 道 multi_hop 题两次运行结果完全相同（确定性）。
4. 现有测试 `python -m pytest -q` 全部通过（门禁阶段 `retriever.py` 未改，应全部通过）。

### 5.2 门禁执行（一次）

`python -u real_datasheet_qa/experiments/p1_multihop/gate.py > real_datasheet_qa/experiments/p1_multihop/gate_stdout.log 2>&1`

产物：`gate_results.json`（meta、逐题记录、汇总、gates、失败分析）、`report.md`（基线与新方案逐题/分项对比、退化题、失败题原因）、`gate_stdout.log`。

### 5.3 全量（仅门禁通过）

`python -u real_datasheet_qa/eval.py --results real_datasheet_qa/experiments/p1_multihop_full/eval_results.jsonl --summary real_datasheet_qa/experiments/p1_multihop_full/eval_summary.json --report real_datasheet_qa/experiments/p1_multihop_full/report.md > real_datasheet_qa/experiments/p1_multihop_full/run.log 2>&1`

记录：答案准确率（all/分类型）、multi_hop 准确率与过度拒答、检索指标、引用有效率、失败分类、延迟、tokens、成本；产物仅写入 `p1_multihop_full/`。

## 6. 披露（非盲/探索性复核）

- 已知悉 H4 结果与 H5/H6 逐题失败；术语表、分隔符、权重、同页扩展上限均在看到本轮任何结果之前写定（本文件时间戳早于 `gate_results.json`）。
- 不宣称因果/显著：n=20 multi_hop；同一题集多次使用，存在过拟合风险；英文术语表定向覆盖常见中文问法，换语料/换语言可能失效；术语表与规则来自数据手册领域常识，但选择过程受失败样本影响（非盲）。
- 风险预判（写定前）：(a) 同页扩展可能把第二页挤出 top-5，导致 full_hit 下降（护栏 ≤1 退化）；(b) 术语表可能误扩展无关词（如“条件”“性能”高频词）稀释相关 chunk；(c) 数字/单位加权可能抬升含大量数值的表格页但非目标页；(d) 子句拆分在无实体子句（“哪个更低”）丢失信息；(e) 中文文档（stc32g-cn）术语表扩展基本无效。

## 7. 结果（门禁，2026-12-24；§1–§6 未改）

运行：`python -u real_datasheet_qa/experiments/p1_multihop/gate.py > real_datasheet_qa/experiments/p1_multihop/gate_stdout.log 2>&1`（退出码 0；墙钟 0.9 s；零 LLM 调用，成本 $0；UTC 2026-12-23T18:18:08Z → 18:18:09Z）。产物：`real_datasheet_qa/experiments/p1_multihop/{gate_results.json,report.md,gate_stdout.log}`；代码 `real_datasheet_qa/retrieval_v2.py`。预注册写定于结果前（`n1-preregistration-p1-multihop.md` sha256 `bda5ae5b…`，本 §7 为唯一追加）。

### 7.1 静态检查

- 冻结 sha256 11/11 一致；`retriever.py` 仍 `7d45e929…`，未改默认行为。
- 确定性：20 道 multi_hop 两次运行 hits 完全相同。
- 非 multi 100 题：`retrieve_v2` 与基线 `retrieve`、H6 `eval_results.jsonl` hits 投影逐题一致 **100/100**（0 不一致）。
- 现有测试 `python -m pytest -q`：523 passed, 60 skipped（门禁前；未改任何既有测试/代码）。

### 7.2 门禁判定：**未通过（FAIL）——不集成**

| 门禁 | 值 | 阈值 | 基线 | 通过 |
|---|---|---|---|---|
| G1 multi_hop `full_hit@5` | **10/20** | ≥ 12/20 | 8/20 | 否 |
| G2 multi_hop gold-quote 2/2 | **10/20** | ≥ 11/20 | 7/20 | 否 |
| G3 非 multi 100 题不回归 | **100/100** | 100/100 | — | 是 |
| G4 基线 `full_hit@5=1` 退化题数（护栏） | **4/20** | ≤ 1/20 | — | 否 |

### 7.3 multi_hop 分项（20 题均值）

| 指标 | 基线 | 新方案 | 变化 |
|---|---|---|---|
| full_hit@5 | 0.4000 | 0.5000 | +0.10 |
| hit@5 | 0.9000 | 0.9000 | 0.00 |
| hit@1 | 0.7000 | 0.7500 | +0.05 |
| chunk_recall@5 | 0.6500 | 0.7000 | +0.05 |
| doc_recall@5 | 1.0000 | 1.0000 | 0.00 |
| gold-quote 2/2 | 0.3500（7/20） | 0.5000（10/20） | +0.15 |

- `full_hit@5=1`：基线 {q051,q054,q056,q057,q061,q062,q063,q068} → 新方案 {q052,q055,q056,q057,q058,q062,q063,q064,q066,q067}。
- 新获得 full_hit@5：q052、q055、q058、q064、q066、q067。
- **退化（基线 full_hit@5=1 → 新 0）：q051、q054、q061、q068（4 题，超护栏）**。
- 新获得 gold-quote 2/2：q052、q055、q058、q064；失去：q051。
- 延迟（ms）：基线均值 2.299；新方案均值 0.886、P95 1.313、max 1.94（离线检索层，零 LLM）。

### 7.4 逐题对比（基线 → 新方案）

| 题号 | 基线 full | 基线 gq | 新 full | 新 gq | Δ(full/gq) |
|---|---|---|---|---|---|
| q051 | 1 | 1 | 0 | 0 | -1 / -1 |
| q052 | 0 | 0 | 1 | 1 | +1 / +1 |
| q053 | 0 | 0 | 0 | 0 | 0 / 0 |
| q054 | 1 | 1 | 0 | 1 | -1 / 0 |
| q055 | 0 | 0 | 1 | 1 | +1 / +1 |
| q056 | 1 | 1 | 1 | 1 | 0 / 0 |
| q057 | 1 | 1 | 1 | 1 | 0 / 0 |
| q058 | 0 | 0 | 1 | 1 | +1 / +1 |
| q059 | 0 | 1 | 0 | 1 | 0 / 0 |
| q060 | 0 | 0 | 0 | 0 | 0 / 0 |
| q061 | 1 | 0 | 0 | 0 | -1 / 0 |
| q062 | 1 | 1 | 1 | 1 | 0 / 0 |
| q063 | 1 | 1 | 1 | 1 | 0 / 0 |
| q064 | 0 | 0 | 1 | 1 | +1 / +1 |
| q065 | 0 | 0 | 0 | 0 | 0 / 0 |
| q066 | 0 | 0 | 1 | 0 | +1 / 0 |
| q067 | 0 | 0 | 1 | 0 | +1 / 0 |
| q068 | 1 | 0 | 0 | 0 | -1 / 0 |
| q069 | 0 | 0 | 0 | 0 | 0 / 0 |
| q070 | 0 | 0 | 0 | 0 | 0 / 0 |

### 7.5 失败题原因与退化题分析（门禁记录，未据此调参）

- **退化题（基线 full_hit@5=1 → 新 0；4 题）**：
  - q051：tps62840 目标页 p.22 被 p.23 取代（新 top-5 中 tps62840 命中 p23::c0/c1；STM32WB 仍命中 p127::c1，但 gold p.22 缺失）。
  - q054：ESP32-S3-WROOM-1 目标页 p.19 被挤出（新 top-5 中该文档命中 p6::c0、p18::c0；ES8316 p.6 仍命中）。
  - q061：tp4056 目标页 p.11 被挤出（新 top-5 中 tp4056 命中 p6::c0、p4::c0；AT8236 p.4 仍命中）。
  - q068：TP4057 目标页 p.7 被挤出（新 top-5 中 TP4057 命中 p5::c0/c1；LSM6DSR p.141 仍命中）。
- **未修复失败题（新方案 full_hit@5=0 且 gq2/2=0）**：
  - 缺页：q053（TL431 p.3 缺，命中 p.4/p.2；ESP32-C3 p.47 已命中）、q060（LT3092 p.7 与 SSD1315 p.29 均缺；命中 LT3092 p.13/p.5、SSD1315 p.4/p.5）、q065（ESP32-C3 p.52 缺，命中 p.9；QMC5883P p.13 命中但为 c2/c3 非 gold c1）、q069（ICM-42688-P p.17 缺，命中 p.8；tps62840 p.23 缺，命中 p.22/p.21）、q070（QMC5883P p.9 缺，命中 p.4；tps63020 p.11 已命中）。
  - 仅保留 gold-quote 2/2 但 full_hit@5=0：q059（AHT20 p.2 命中 p2::c0/c1，SIT65HVD230 p.7 仍缺，命中 p.1/p.3；gq 仍 1）。
  - 错 chunk：q066（ESP32-S3 p.21 命中但仅 c1，非 gold c0；AHT20 p.7 c0 已命中）、q067（ina333 p.16 命中但 c2，非 gold c0；stc32g p.509 c0 已命中）。
- **定性归因**：
  1. 术语表扩展对英文文档的排序噪声大（conditions/performance/test/条件/性能 等通用词稀释），是整体收益被抵消的主因之一；
  2. 同页兄弟扩展在 Tier 1 之后抢占名额，把跨文档第二页挤出，是 q051/q054/q061/q068 退化的直接机制（4 题新 top-5 中目标文档的最佳页均变成了非 gold 页）；
  3. 子句拆分在中文无标点并列/长条件句上切得过碎，实体锚定有时把子句分配给错误的文档短语；
  4. 对中文手册（stc32g-cn）英文扩展无效，但 q055 仍因子句+文档内查询获益；
  5. 同页 chunk 切分（2–6 chunk/页）下，仅靠词面加权难以稳定选到含表格数值的正确 chunk（q065/q066/q067）。

### 7.6 下一步（未执行；均需新预注册）

1. 回退方向：保留“实体锚定 + 文档内查询 + 标识符去噪”中有效的部分（q052/q055/q058/q064 的收益），**去掉同页兄弟扩展**或仅在空位时用；先做检索-only 消融。
2. 术语表缩小到高区分度短语（去掉 conditions/performance/test/特性/性能 等泛词），或仅对中文文档/中文问句启用。
3. 对“表格/曲线页”改用页级检索（页文本整体打分再选页内 chunk），而非 chunk 级加权。
4. H4 的 LLM 子查询亦未过；下一步候选：混合检索（embedding，P2 独立实验）或 rerank（需新预注册），不在本文件范围。

**结论**：按 §4.3.2 停止；**不集成 `retriever.py`**，`ask.py`、默认检索与既有产物均未变；保留 `retrieval_v2.py` 与 `experiments/p1_multihop/` 作为失败记录。
