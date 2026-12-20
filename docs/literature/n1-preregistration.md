# N1 预注册草稿：数据手册问答的检索与拒答校准实验（H1/H2；结果见 §6）

- 写定日期：2026-12-20
- 状态：**预注册已写定；H1 门禁失败、H2 按阈值通过，结果见 §6（§1–§4 未改）**。
- 配套笔记：`docs/literature/n1-retrieval-notes.md`
- 执行方式：实验由后续独立会话执行。本文件在实验前写定，之后**不改假设、不改阈值、不改指标口径**，只允许追加第 5 节「结果」。

## 1. 冻结信息与基线

### 1.1 冻结文件（实验前 sha256）

用 `sha256sum <file>` 于 2026-12-20 计算：

| 文件 | sha256 |
|---|---|
| `real_datasheet_qa/questions.jsonl` | `ebe5011d10a2d113d89985171a1fca4269dc15467bc77a5488b087419ef15324` |
| `real_datasheet_qa/eval.py` | `43e1085016ca5a7804095ec196532d8d145095716e77679da8f9ba20dd09025e` |
| `real_datasheet_qa/ask.py` | `f363a5ee9c3177e46b9a86ca534c3c64482b4d16dea954ee89f36a6775186066` |
| `real_datasheet_qa/retriever.py` | `bfdb9df5c93cafdf24876581a41e37c0fb4c29ca4ee67a353c370ab7489562d9` |
| `real_datasheet_qa/common.py` | `e3b3174545a3accdb188c359f17cbe93fb3b1ed46bf5db3fb5dd8eb5293ab279` |
| `real_datasheet_qa/report.md` | `5fee6f8b237150bfee4470b09ae554645319e563b20e1930c6ebeeb73f9a3a05` |
| `real_datasheet_qa/failure_analysis.md` | `d1814d9867319c2477629f503b8c24bb152426a7e5cd8991212f0556dd9479b9` |

**冻结声明**：

- 本轮不改 `questions.jsonl` 的题目、`expected_keywords`、gold 页码；不改 `eval.py::score_answer` / `retrieval_metrics` 的评分口径；不换模型、温度、top-k 总数与索引。
- 执行会话在改动前先复核 `questions.jsonl` 的 sha256 与上表一致；若不一致，停止执行并报告，不得继续。
- 只允许改 H1 或 H2 各自指定的单个函数（见第 2、3 节）；两个假设分开执行，不叠加改动。
- `eval.py::run_dry`（`--dry-run`）只做输入校验与单条检索冒烟，**不计算 120 题检索指标**；H1 的零成本门禁需用不调用 LLM 的检索-only 统计（复用 `DatasheetRetriever.retrieve` 与 `eval.retrieval_metrics`，仅读不写 `eval_results.jsonl`）。

### 1.2 基线数字（来源：`real_datasheet_qa/report.md`，2026-12-20 真实全量）

运行信息：30 份文档 / 2527 页 / 5940 chunks；BM25 k1=1.5、b=0.75、vocab=42240；120 题（50 simple / 20 multi_hop / 20 table_timing / 30 unanswerable）；模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`；top-k=5；temperature=0.0；运行 UTC 2026-12-20T04:33:42Z → 04:39:03Z，墙钟 320.9 s；计价 input=0.15 / output=0.6 USD per 1M tokens。

| 指标 | 基线值 |
|---|---|
| 答案准确率（可答题） | 46.7%（42/90） |
| 拒答准确率（不可答题） | 100.0%（30/30） |
| 过度拒答率（可答题） | 43.3%（39/90） |
| 引用有效率（有效/模型给出） | 98.4%（61/62） |
| 含有效引用的回答占比 | 45.0% |
| 解析失败率 / 模型调用失败率 | 0.0% / 0.8%（1/120，q085） |
| 平均延迟 / 中位数 / P95（ms） | 2552 / 1987 / 4928 |
| 平均检索延迟（ms） | 2.1 |
| 总成本 / 平均每题（USD） | 0.0587 / 0.00049 |
| tokens（prompt / completion） | 227463 / 40885 |

分类型（同上来源；口径见 `report.md` §2–§3）：

| 类型 | N | 答案准确率 | 过度拒答率 | 引用有效率 | chunk recall@1 | chunk recall@5 | doc recall@1 | doc recall@5 | hit@1 | hit@5 | full_hit@1 | full_hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| simple | 50 | 56.0% | 28.0% | 100.0% | 0.540 | 0.660 | 0.680 | 0.780 | 0.540 | 0.660 | 0.540 | 0.660 |
| multi_hop | 20 | 5.0% | 95.0% | 100.0% | 0.200 | 0.325 | 0.225 | 0.375 | 0.400 | 0.600 | 0.000 | 0.050 |
| table_timing | 20 | 65.0% | 30.0% | 93.3% | 0.700 | 0.800 | 0.800 | 0.800 | 0.700 | 0.800 | 0.700 | 0.800 |
| unanswerable | 30 | —（拒答准确率 100.0%） | — | — | — | — | — | — | — | — | — | — |
| all（可答题） | 90 | 46.7% | 43.3% | 98.4% | — | — | — | — | 0.544 | 0.678 | 0.456 | 0.556 |

补充复核（读 `real_datasheet_qa/eval_results.jsonl`，未重跑）：20 道 multi_hop 中，15 题 top-5 存在单文档 ≥3 个 chunk（q051/q053/q054/q055/q059/q060/q061/q062/q063/q065/q066/q067/q068/q069/q070），6 题单文档占满 5 席（q054/q055/q065/q066/q067/q068）；39 例过度拒答中 34 例未提出任何引用、4 例有一跳有效引用（q060/q067/q068/q070）、1 例为 q082（Ω 异体字导致引用被拒）。

## 2. 假设 H1：文档级配额 top-5（每文档最多 2 个 chunk）

**假设**：multi_hop 的两跳证据在 BM25 分数上互相竞争，长文档的多个 chunk 挤占 top-5，导致第二跳缺失（`failure_analysis.md` §2）。限制每个文档进入 top-5 的 chunk 数，可在不增加 LLM 调用、不改打分公式的前提下提升「两跳证据同时进入 top-5」的比例。

- **单变量改动点**：`real_datasheet_qa/retriever.py` 的 `DatasheetRetriever.retrieve(self, query, k=5)`。实现：先用 `self.bm25.search(query, k=CANDIDATE_K)` 取更深的候选（`CANDIDATE_K = 50`，仅扩大候选池、不改 BM25 分数与排序），再按原排序遍历，同一 `doc` 最多保留 `MAX_PER_DOC = 2` 个 chunk，选满 `k = 5` 即停，保持原 BM25 顺序返回。
- **不改**：`BM25Index`、`tokenize`、k1/b、`ask.py`（提示词、拒答规则、引用校验）、`eval.py`、题库、索引。
- **固定条件**：同模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`；temperature=0.0；max_tokens=3000；top-k 总预算 = 5 chunks；同一 120 题（sha256 冻结）；同一索引；单次真实全量运行。
- **主要指标与成功阈值**：
  - `multi_hop full_hit@5` 从 **0.050（1/20）→ ≥ 0.300（≥ 6/20）**。
  - **护栏（须同时满足）**：`simple full_hit@5 ≥ 0.600`（基线 0.660，33/50，最多允许丢 3 题）；`table_timing full_hit@5 ≥ 0.750`（基线 0.800，16/20，最多允许丢 1 题）；不可答拒答准确率 `≥ 29/30`（基线 30/30；若为 29/30 需逐题复核）；可答题总体准确率 `≥ 46.7%`（≥ 42/90）。
- **次要指标（记录，不单独作为成败判据）**：multi_hop `hit@5 ≥ 0.600`、multi_hop `chunk recall@5 ≥ 0.325`、multi_hop 答案准确率（基线 5.0%）与过度拒答率（基线 95.0%，目标 ≤ 80%）、总体过度拒答率 ≤ 43.3%、引用有效率 ≥ 98.4%、平均延迟（目标 ≤ 基线的 1.2 倍，即 ≤ 3062 ms）、平均检索延迟（≤ 10 ms）、总成本 ≤ $0.080、模型调用失败率 ≤ 5%（≤ 6/120）。
- **失败 / 停止规则**：
  1. **零成本门禁**：实现后用检索-only 统计（不调 LLM）对 120 题计算检索指标；若 `multi_hop full_hit@5 < 0.20` 或 `simple full_hit@5 < 0.600`，**不花 LLM 费用**，记录负结果并停止。不得在同轮改 `MAX_PER_DOC`（1/3）或 `CANDIDATE_K` 再试——那是新假设，需重新预注册。
  2. 全量运行后若主要指标未达 0.300，或任一护栏未过：判定 H1 失败/部分失败，如实写入报告，不调参复跑。
  3. 运行的模型调用失败率 > 5%、或运行中断：本次运行无效，允许按**完全相同配置**重跑一次；若再失败则停止并记录。
- **成本估计**：H1 不增加 LLM 调用次数，上下文仍为 5 个 chunk（约同量级 token），预计 ≈ $0.059（区间 $0.053–$0.065）、墙钟 ≈ 320 s（5–6 分钟）；检索深度 50 的额外开销在毫秒级。零成本门禁 < 1 分钟。
- **备选 H1a（本轮不执行，写在此处仅作备案）**：查询拆解 / 子查询并集检索（Self-Ask / IRCoT 方向）。改动点在检索前把问题拆成子查询、分别检索后并集去重，总预算仍 5 chunk。未选原因见笔记 §4：需多一次 LLM 调用（非确定、+成本）或依赖中文问句连接词规则（20 道 multi_hop 模板化，易过拟合且可能伤 simple）。若未来执行，须另写预注册，单列成功阈值（同样以 multi_hop full_hit@5 ≥ 0.300 为主）。

## 3. 假设 H2：引用校验 Unicode 兼容归一（单独一轮，不与 H1 叠加）

**假设**：`common.py::match_text` 已对 Ω/Ω、µ/μ、℃ 等兼容字符归一，但 `locate_quote` 只做空白不敏感匹配；q082 的合法引用因 U+03A9（GREEK CAPITAL LETTER OMEGA）与抽取原文 U+2126（OHM SIGN）不等而被拒，进而触发 `ask.py` 的拒答降级。让引用校验对兼容字符等价，可恢复该题并消除同类误拒。

- **单变量改动点**：`real_datasheet_qa/common.py::locate_quote`。对 `quote` 与 `page_text` 两侧做同一套 Unicode 兼容归一（至少覆盖 `_MATCH_TRANSLATE` 已列出的 Ω/Ω、µ/μ、℃ 与破折号变体；建议统一用 NFKC 或同等小表，映射须保持字符长度无关的子串查找），再做原有的空白不敏感子串匹配；命中后仍从**原始 `page_text`** 返回精确切片，保证存储的引用仍是原文子串。
- **不改**：`match_text`、`ask.py`（`sufficient` 判定、拒答逻辑、提示词）、`retriever.py`、`eval.py`、题库、索引。验收规则语义不变：「quote 必须是所引页原文子串」只把 Unicode 兼容等价视为同一字符。
- **固定条件**：同基线（模型、温度、top-k=5、120 题、索引、评分口径）；在**未应用 H1** 的基线上单独执行。若 H1 已先合入，则 H2 不得直接与 H1 结果比较，须重设基线或另立预注册。
- **指标与成功阈值**：
  - 主要：可答题答案准确率 **≥ 43/90（47.8%）**（基线 42/90）；不可答拒答准确率 **= 30/30（100%，不得下降）**；引用有效率 **≥ 98.4%（61/62）**且被拒引用数 ≤ 1（q082 通过校验；目标 62/62 = 100%）。
  - 次要：过度拒答率 **≤ 42.2%（≤ 38/90）**（基线 39/90）；解析失败率 0.0%；模型调用失败率 ≤ 1/120；总成本 ≤ $0.080；平均延迟与基线同量级。
- **失败 / 停止规则**：
  1. 不可答拒答准确率 < 30/30 → 判定失败，停止，不调提示或其他变量补救。
  2. 若兼容归一后任何新增通过校验的引用经人工复核并非所引页的同一段原文（仅归一后相等），视为放宽过度 → 立即停止并回退。
  3. 本轮不做提示层「放宽拒答」实验（39 例过度拒答中 34 例无任何引用，无证据基础，且威胁 30/30 护栏）；不做 `expected_keywords` 同义归一（评分口径冻结）。
  4. 模型调用失败率 > 5% 或运行中断：同上，允许完全相同配置重跑一次。
- **成本估计**：单次 120 题全量，≈ $0.059、墙钟 ≈ 320 s；无额外检索成本。

## 4. 评测协议与报告

- 每个假设 = **单次真实全量运行 120 题**（`python real_datasheet_qa/eval.py`，temperature=0.0），不做逐题多次采样；H1 先过零成本检索门禁再调 LLM。
- 运行前备份/不改基线的 `eval_results.jsonl`、`eval_summary.json`、`report.md`；实验产物写入独立文件或新记录，避免覆盖基线数字。
- 结果（无论好坏）写回 `real_datasheet_qa/report.md` 新节，或在 `real_datasheet_qa/` 下新增实验记录（含命令、代码 diff、逐题结果路径、成本、墙钟），并保留原始 JSONL 供回溯。
- 噪音说明：检索指标由冻结的索引与代码决定，确定性；LLM 相关指标在 temperature=0 下仍有小幅波动（`failure_analysis.md` 附录显示两次同题运行过度拒答 44.4%→43.3%、引用有效率 95.3%→98.4%，其中部分来自 `locate_quote` 代码修正、部分来自模型非确定性）。因此阈值留出至少 3–6 道题的余量；multi_hop 的检索指标不受此噪音影响。
- **统计口径声明**：本分析为探索性分析；`multi_hop` 仅 n=20（1 题 = 5 个百分点），`table_timing` n=20，`simple` n=50，`unanswerable` n=30。结论以**效应方向与预注册阈值是否达到**为主，不做显著性宣称，不外推到其他语料或模型。

## 5. 执行声明

- 本文件由文献调研会话于 2026-12-20 在实验前写定；之后不得修改第 1–4 节的假设、阈值与口径，只允许在第 5 节「结果」中追加。
- 实验由后续独立会话执行；执行前复核 `questions.jsonl` sha256（见 §1.1），执行后如实记录成功/失败/无效运行。
- 本轮不修改 `real_datasheet_qa/` 下任何文件、`docs/REPORT.md`、`docs/LOG.md`、README；不做 git 写操作。

## 6. 结果（待填）

### H1（文档级配额 top-5）—— 门禁失败（未调用 LLM，代码已回退）

- 执行：2026-12-20。唯一改动为 `real_datasheet_qa/retriever.py`：新增 `CANDIDATE_K = 50`、`MAX_PER_DOC = 2`；`DatasheetRetriever.retrieve` 从 BM25 top-50 候选中按原排序遍历，每文档最多保留 2 个 chunk，选满 `k = 5` 即停；`BM25Index`/`tokenize`/k1/b 等未改。
- 门禁命令：`python real_datasheet_qa/experiments/h1_quota/gate.py`（检索-only，不调用 LLM；墙钟 ≈ 1–2 s，成本 $0）。产物：`real_datasheet_qa/experiments/h1_quota/gate.py`、`gate_results.json`、`gate_stdout.log`。
- 判定（§2 规则 1）：`multi_hop full_hit@5 = 0.050（1/20）< 0.20` → **门禁失败**；`simple full_hit@5 = 0.680（34/50）≥ 0.600` 达标。按规则未调用 LLM、未跑全量 eval、未调整 `MAX_PER_DOC`/`CANDIDATE_K` 复试；已用只读 `git show HEAD:real_datasheet_qa/retriever.py` 恢复基线并复核 sha256 一致。

检索指标（90 道可答题，门禁结果 / 基线）：

| 类型 | N | hit@1 | hit@5 | full_hit@1 | full_hit@5 | chunk_recall@1 | chunk_recall@5 | doc_recall@1 | doc_recall@5 |
|---|---|---|---|---|---|---|---|---|---|
| simple | 50 | 0.540 / 0.540 | 0.680 / 0.660 | 0.540 / 0.540 | 0.680 / 0.660 | 0.540 / 0.540 | 0.680 / 0.660 | 0.680 / 0.680 | 0.800 / 0.780 |
| multi_hop | 20 | 0.400 / 0.400 | 0.700 / 0.600 | 0.000 / 0.000 | 0.050 / 0.050 | 0.200 / 0.200 | 0.375 / 0.325 | 0.225 / 0.225 | 0.550 / 0.375 |
| table_timing | 20 | 0.700 / 0.700 | 0.750 / 0.800 | 0.700 / 0.700 | 0.750 / 0.800 | 0.700 / 0.700 | 0.750 / 0.800 | 0.800 / 0.800 | 0.800 / 0.800 |
| all | 90 | 0.544 / 0.544 | 0.700 / 0.678 | 0.456 / 0.456 | 0.556 / 0.556 | 0.500 / — | 0.628 / — | 0.606 / — | 0.744 / — |

诊断（仅记录，不改变门禁判定）：20 道 multi_hop 中，两跳 gold 页 chunk 同时出现在 BM25 top-50 候选内的有 **7/20**（q051/q054/q062/q063/q064/q066/q069），同时出现在完整 BM25 排名（有词项命中）内的有 **19/20**（q067 的 ina333.pdf p16 排名 >1000）。各题两 gold 页的最佳排名：q051 STM32WB p127=6 / tps62840 p22=8；q052 mspm0g3507 p31=52 / tps63020 p10=538；q053 esp32-c3 p47=96 / TL431 p3=17；q054 esp32-s3-wroom-1 p19=1 / ES8316 p6=22；q055 stc32g p505=1 / ES7210 p2=376；q056 bmi270 p16=4 / WM8978 p108=69；q057 LSM6DSR p139=3 / pcm5102a p11=125；q058 ICM-42688-P p15=82 / SPH0641LU4H p2=373；q059 aht20 p2=1 / SIT65HVD230 p7=59；q060 LT3092 p7=108 / SSD1315 p29=5；q061 tp4056 p11=265 / AT8236 p4=1；q062 TP4057 p8=19 / tb6612 p6=6；q063 STM32WB p128=1 / LSM6DSR p140=2；q064 mspm0g3507 p32=44 / ICM-42688-P p16=10；q065 esp32-c3 p52=11 / QMC5883P p13=570；q066 esp32-s3-wroom-1 p21=1 / aht20 p7=28；q067 stc32g p509=1 / ina333 p16=>1000；q068 LSM6DSR p141=1 / TP4057 p7=424；q069 ICM-42688-P p17=25 / tps62840 p23=24；q070 QMC5883P p9=403 / tps63020 p11=3。配额使 multi_hop `hit@5` 0.600→0.700、`doc_recall@5` 0.375→0.550、`chunk_recall@5` 0.325→0.375，但按配额选出的第 5 席内仅 q063 两跳齐全（q051 两 gold 页位于配额第 4/6 席、q054 第 6/1 席、q062 第 12/4 席），`full_hit@5` 仍为 0.050；代价是 table_timing `full_hit@5` 0.800→0.750（丢 1 题）。
- 结论：H1 未通过零成本门禁，按预注册规则停止，不进入 LLM 全量评测。

### H2（引用校验 Unicode 兼容归一）—— 通过

- 执行：2026-12-20。唯一生产改动为 `real_datasheet_qa/common.py::locate_quote`：新增 `_QUOTE_TRANSLATE`——复用 `_MATCH_TRANSLATE`（Ω U+03A9→ω、µ/μ→u、破折号/波浪号/全角百分号等），并显式补上 U+2126 OHM SIGN→ω（原 `_MATCH_TRANSLATE` 第 2 个 Ω 条目实为重复的 U+03A9，`match_text` 靠 `.lower()` 把 U+2126 转为 ω，故未暴露）与 ℃→`°C`（保持大小写，对齐 NFKC；`_MATCH_TRANSLATE` 的 `°c` 以小写化为前提）。对 `quote` 与 `page_text` 逐字符归一（℃ 等 1→2 字符展开用位置映射记录原下标），仍忽略空白；命中后返回**原始 `page_text` 精确切片**（`result in page_text`）；空 target 返回 None；其余字母不做大小写归一。`match_text`、`ask.py`、`retriever.py`（H1 已回退至基线）、`eval.py`、题库、索引未改。
- 新增测试：`tests/test_locate_quote.py`（7 项：q082 真实案例、µ/μ 变体、℃ 与 °C 展开、破折号/全角变体、空白不敏感、未命中/空引用/大小写敏感返回 None、返回切片为原文精确子串）。全量 `python -m pytest -q`：**407 passed, 1 skipped，0 failed**（基线 400 passed + 1 skipped，skip 为 `tests/test_week11_service.py:173` 环境缺 fastapi；新增 7 项全部通过）。
- 运行：UTC 2026-12-20T06:08:30Z → 06:13:42Z，墙钟 311.6 s（外部计时 313 s）；120/120 完成，退出码 0；模型/温度/top-k/索引与基线一致（`eval_summary.json` meta 同基线）；模型调用失败 1/120（q085，与基线同题，0.83% ≤ 5%，未触发规则 4 重跑）。命令：`python -u real_datasheet_qa/eval.py --results real_datasheet_qa/experiments/h2_unicode/eval_results.jsonl --summary real_datasheet_qa/experiments/h2_unicode/eval_summary.json --report real_datasheet_qa/experiments/h2_unicode/report.md > real_datasheet_qa/experiments/h2_unicode/run.log 2>&1`。产物：`real_datasheet_qa/experiments/h2_unicode/`（`eval_results.jsonl`、`eval_summary.json`、`report.md`、`run.log`、`README.md`）；基线 `eval_results.jsonl`/`eval_summary.json`/`report.md` 未改动。

指标对比（基线 → H2）：

| 指标 | 基线 | H2 | 阈值 | 达标 |
|---|---|---|---|---|
| 可答题答案准确率 | 42/90（46.7%） | **43/90（47.8%）** | ≥ 43/90 | 是 |
| 不可答拒答准确率 | 30/30（100%） | **30/30（100%）** | = 30/30 | 是 |
| 过度拒答率（可答题） | 39/90（43.3%） | **38/90（42.2%）** | ≤ 38/90 | 是 |
| 引用有效率（有效/给出） | 61/62（98.4%） | **64/65（98.5%）**；被拒 1 | ≥ 98.4% 且被拒 ≤ 1 | 是（未达 62/62 目标值） |
| 含有效引用的回答占比 | 45.0% | 45.0% | — | 记录 |
| 解析失败率 / 模型调用失败率 | 0.0% / 1/120 | 0.0% / 1/120（q085） | 0% / ≤ 1/120 | 是 |
| 平均延迟 / 中位数 / P95（ms） | 2552 / 1987 / 4928 | 2465 / 1927 / 5832 | 同量级 | 是 |
| 平均检索延迟（ms） | 2.1 | 2.5 | — | 记录 |
| 总成本（USD） / tokens（prompt/completion） | 0.0587 / 227463 / 40885 | **0.0565** / 227463 / 37316 | ≤ $0.080 | 是 |

分类型答案准确率（基线 → H2）：simple 28/50（56.0%）→ 29/50（58.0%）；multi_hop 1/20（5.0%）→ 1/20（5.0%）；table_timing 13/20（65.0%）→ 13/20（65.0%）；unanswerable 拒答 30/30 → 30/30。逐题结果变化（两轮 temperature=0 仍有非确定性）：q039 `correct` False→True；q082 `refused` True→False；q059 `kw_ok` False→True。

q082 复核：
- `refused = false`（基线 true）、`sufficient = true`、`citations` 1 条（S2，ina333.pdf p15）通过校验、`rejected_citations = []`（基线 1 条被拒），引用为所引页原文精确切片。
- `correct = false`、`kw_ok = false`：本次答案文本为中文「100 kΩ 来自 A1 和 A2 两个内部反馈电阻之和。」，不含冻结的英文 `expected_keywords`（"internal feedback resistors"、"A1 and A2"）；评分口径冻结，未改。准确率 42→43 的增量来自 q039，而非 q082。
- 说明：本次运行模型对 q082 给出的原始引用已是 U+2126（与页面一致），并非 U+03A9，故该题引用在校验层通过部分归因于模型输出波动；归一修复本身经直接用基线被拒的 U+03A9 引用对 ina333.pdf p15 实测：原 `locate_quote` 返回 None，新 `locate_quote` 命中并返回精确原文切片 `The 100 kΩin Equation 1 comes from the sum of\nthe two internal feedback resistors of A1 and A2.`（`in page_text`），`match_text` 归一后与基线引用一致。

新增通过校验的引用复核（§3 规则 2）：基线被拒引用仅 **q082 S2** 1 条；新结果中该引用通过校验，归一后确为所引页同一段原文（空白差异外仅 Ω/Ω 码位差异，`match_text` 相等），未发现放宽过度。补充核查：对新结果 65 条模型原始引用逐条用基线空白不敏感算法复核，**65/65 均无需兼容归一即可通过**（0 条仅因归一而通过），不存在因归一被放宽而通过的新引用。新结果唯一的被拒引用为 q063 S1（模型把上一行的单位 "ns" 拼入所引段落，原文不连续），属真实无效引用，与归一无关。

- 结论：预注册 §3 主要与次要阈值**全部达标**（规则 1 未触发：不可答拒答 30/30；规则 2 未触发：无放宽过度的新增引用）。H2 判定**通过**，保留 `common.py` 改动与 `tests/test_locate_quote.py`，不触发回退。需注意：期望的「q082 转 correct、引用有效率 100%（62/62）」未在单次运行中复现，原因是模型输出波动（答案文本语言、引用字符选择、q063 拼接 "ns"）而非归一逻辑；按预注册不做调参复跑。

---

> 后续实验（H3 型号实体路由检索）的预注册见 `docs/literature/n1-preregistration-h3.md`。
