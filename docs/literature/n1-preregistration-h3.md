# N1-H3 预注册：型号实体路由检索（含 §7 结果）

- 写定日期：2026-12-20
- 状态：**预注册已写定；H3 实验已执行，结果见 §7（§1–§6 未改）**。
- 前序文件：`docs/literature/n1-preregistration.md`（H1 门禁失败、H2 通过）、`docs/literature/n1-retrieval-notes.md`
- 执行方式：实验由后续独立会话执行。本文件写定后**不改假设、阈值、算法参数与指标口径**，只允许追加第 7 节「结果」。
- 关联记录：`real_datasheet_qa/experiments/h1_quota/`、`real_datasheet_qa/experiments/h2_unicode/`

## 0. 披露：预注册前已观察到检索-only 模拟结果（非盲测）

- 编排者在预注册写定**之前**，已用只读检索-only 模拟（调用 `DatasheetRetriever` 与 `eval.retrieval_metrics`，**未调用 LLM**）在 90 道可答题上观察过 §3 规则的检索指标，数字见 §2.3。
- 因此 **H3 的检索指标不是盲测**；§4.1 的零成本门禁只用于核对执行会话的实现是否复现模拟结果，**不作为独立证据**。
- H3 的**确认性部分**是：随后 120 题真实全量 LLM 运行（`eval.py`）对端到端指标（准确率、过度拒答、引用有效率、不可答拒答）的影响。该全量结果在预注册时尚未观察到。
- 同一 120 题已先后用于 H1（仅门禁，未调 LLM）与 H2（全量）两轮尝试；本文件对统计口径有明确声明（§5）。

## 1. 背景与假设（H3 与 H1/H2 的关系）

- **H1（文档级配额）门禁失败**：`multi_hop full_hit@5` 仍为 0.050（1/20），未调 LLM，代码已回退。诊断显示 20 道 multi_hop 中两条 gold 页同时进入 top-50 候选的仅 7/20，gold 页在完整 BM25 排名中常在 52–1117 名（如 q055 第 376、q067 第 1117、q069 第 25/24）。说明「在全局 top-k 内重新分配名额」无法触达排位靠后的 gold 页，问题在全局 BM25 的词法错配（`failure_analysis.md` §1：中文问句 vs 英文手册、正文页缺型号锚点）。
- **H2（`locate_quote` Unicode 兼容归一）通过**：保留 `common.py` 改动与测试。当前代码状态 = 基线 + H2 改动；本次 H3 **只改 `retriever.py`（+ 新增测试）**，不动 `common.py`、`ask.py`、`eval.py`、题库与索引。
- **H3 假设**：数据手册正文页常缺型号锚点（如 q007 的 `bmi088.pdf` p.27、q013 的 LT3092 p.15），但问题句本身常包含型号（如 BMI088、LSM6DSRTR、LT3092、ESP32-S3、ES8316）。先从问题中**确定性识别被提及的文档**（实体路由），再在命中文档内用原 BM25 排序取 top-k；对多实体问题按各文档列表轮询交织。预期把 gold 页从全局排名 52–1117 拉回 top-5，同时不新增任何 LLM 调用。
- 对比基线：优先使用 **H2 全量运行**（当前代码）的 43/90（47.8%）准确率、38/90 过度拒答；同时并列**原始基线**（`report.md`）42/90、39/90。

## 2. 冻结信息与基线

### 2.1 冻结文件（当前 sha256，2026-12-20 用 `sha256sum` 现算）

| 文件 | 当前 sha256 | 说明 |
|---|---|---|
| `real_datasheet_qa/questions.jsonl` | `ebe5011d10a2d113d89985171a1fca4269dc15467bc77a5488b087419ef15324` | 与 H1/H2 时相同 |
| `real_datasheet_qa/eval.py` | `43e1085016ca5a7804095ec196532d8d145095716e77679da8f9ba20dd09025e` | 未改 |
| `real_datasheet_qa/ask.py` | `f363a5ee9c3177e46b9a86ca534c3c64482b4d16dea954ee89f36a6775186066` | 未改 |
| `real_datasheet_qa/common.py` | `2a5283d0701925f6baf8582f775142b9b7d9723d8fecdfd55879108cd7f70db6` | H2 改动已保留 |
| `real_datasheet_qa/retriever.py` | `bfdb9df5c93cafdf24876581a41e37c0fb4c29ca4ee67a353c370ab7489562d9` | H1 已回退，当前=基线 |
| `real_datasheet_qa/report.md` | `5fee6f8b237150bfee4470b09ae554645319e563b20e1930c6ebeeb73f9a3a05` | 原始基线报告，未改 |
| `real_datasheet_qa/manifest.json` | `950592ef629cc4e78aef5475e21bd27816578cb6da4a869889fa0cf1f06abba6` | 实体路由的文档元数据来源 |

**冻结声明**：

- 不改 `questions.jsonl` 的题目、`expected_keywords`、gold 页码；不改 `eval.py::score_answer` / `retrieval_metrics` 的评分与指标口径；不改 `ask.py` 的提示词、拒答规则与引用校验；不改 `BM25Index`、`tokenize`、k1=1.5、b=0.75 与索引。
- 执行会话在改动前复核 `questions.jsonl`、`manifest.json`、`eval.py`、`ask.py`、`common.py` 的 sha256 与上表一致；若不一致，停止执行并报告。
- 只改 `real_datasheet_qa/retriever.py`（+ 新增测试）；H1 已回退，H3 不与 H1 叠加。H2 的 `common.py` 改动保持不动。
- `eval.py::run_dry`（`--dry-run`）只做输入校验与单条检索冒烟，**不计算 120 题检索指标**；零成本门禁须用不调用 LLM 的检索-only 统计（复用 `DatasheetRetriever.retrieve` 与 `eval.retrieval_metrics`，只读，不写基线 `eval_results.jsonl`）。

### 2.2 基线数字

**H2 全量运行（当前代码，H3 的主要对比基线）**：120 题，模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`，top-k=5，temperature=0.0，30 文档 / 2527 页 / 5940 chunks；UTC 2026-12-20T06:08:30Z → 06:13:42Z，墙钟 311.6 s；成本 $0.0565（prompt/completion tokens 227463/37316）。来源：`real_datasheet_qa/experiments/h2_unicode/eval_summary.json` 与 `docs/literature/n1-preregistration.md` §6。

| 指标 | 原始基线（`report.md`） | H2 全量（当前代码） |
|---|---|---|
| 答案准确率（可答题） | 42/90（46.7%） | **43/90（47.8%）** |
| 拒答准确率（不可答题） | 30/30（100%） | **30/30（100%）** |
| 过度拒答率（可答题） | 39/90（43.3%） | **38/90（42.2%）** |
| 引用有效率（有效/给出） | 61/62（98.4%） | 64/65（98.5%） |
| 解析失败率 / 模型调用失败率 | 0.0% / 1/120（0.8%） | 0.0% / 1/120（0.8%） |
| 平均延迟 / 中位数 / P95（ms） | 2552 / 1987 / 4928 | 2465 / 1927 / 5832 |
| 平均检索延迟（ms） | 2.1 | 2.5 |
| 总成本（USD） | 0.0587 | 0.0565 |

H2 分类型（当前代码）：simple 准确率 29/50（58.0%），过度拒答 14/50（28.0%）；multi_hop 1/20（5.0%），过度拒答 19/20（95.0%）；table_timing 13/20（65.0%），过度拒答 5/20（25.0%）；unanswerable 拒答 30/30。

检索基线（两轮相同，来源 `report.md` §2–§3 / H2 逐题结果）：simple hit@5 0.660、full_hit@5 0.660；multi_hop hit@5 0.600、full_hit@5 0.050；table_timing hit@5 0.800、full_hit@5 0.800；all 可答题 hit@5 0.678、full_hit@5 0.556；chunk recall@5 simple 0.660 / multi_hop 0.325 / table_timing 0.800；doc recall@5 simple 0.780 / multi_hop 0.375 / table_timing 0.800。

### 2.3 已观察到的检索-only 模拟数字（编排者预运行，非盲测，见 §0）

规则同 §3，90 道可答题：

| 类型 | hit@5 基线 → 模拟 | full_hit@5 基线 → 模拟 |
|---|---|---|
| simple | 0.660 → 0.88 | 0.660 → 0.88 |
| multi_hop | 0.600 → 0.90 | 0.050 → 0.40（8/20：q051/q054/q056/q057/q061/q062/q063/q068） |
| table_timing | 0.800 → 0.90 | 0.800 → 0.90 |
| all（可答题） | — | full_hit@5 0.556 → 0.778 |

- 90 道可答题中 88 道命中至少 1 个文档；multi_hop 20/20 命中两个文档；仅 q016、q035 未命中，走基线回退（|M|=0 全局 top-k）。
- 这些数字**只用于门禁核对**（§4.1），不作为 H3 有效的独立证据。

## 3. 精确算法（执行会话按此原样实现，不改参数）

### 3.1 文档标识符表

对 `manifest.json` 的 `selected` 每个文档，取 `filename` 去扩展名的 stem 与 `title`，用正则 `[A-Za-z0-9][A-Za-z0-9.+#/_-]*` 提取 token；对 token 做归一（小写、仅保留字母数字字符）；保留「长度 ≥ 4、至少含 1 个数字和 1 个字母」的 token 作为该文档的标识符集合。

### 3.2 实体识别

对问题文本用同一归一函数得 `q_norm`，并提取问题 token（同一正则、同一归一）。文档 D 被命中，当且仅当 (a) D 的任一标识符是 `q_norm` 的子串，或 (b) 问题存在长度 ≥ 6 的 token 是 D 的某个标识符的前缀。命中集合记为 M。

### 3.3 路由检索（`real_datasheet_qa/retriever.py` 的 `DatasheetRetriever.retrieve`）

- |M| = 0：保持原 BM25 全局 top-k；
- |M| = 1：仅在该文档的 chunk 内按 BM25 原顺序取 top-k；
- |M| ≥ 2：对 M 中每个文档分别取「该文档内 BM25 排序」列表；按各文档首条命中分数降序（同分按文件名升序）排列各列表，然后**轮询交织**（A1, B1, C1, A2, B2, …）直至取满 k（k=5）；某列表取尽则跳过。
- 返回的 hit 字段/格式/score 四舍五入与现实现一致；BM25Index、tokenize、k1/b 不改；ask.py、eval.py、题库、索引不改。

实现说明（不新增可调参数）：为得到「该文档内 BM25 排序」，实现应对全部 chunk 的 BM25 分数按现有打分公式排序后按 `doc` 过滤（等价于对该文档内所有 chunk 排序），不新增候选截断参数；`k` 仍为调用方传入的 `k=5`。

### 3.4 改动范围

只改 `retriever.py`（+ 新增测试）；现有 `DatasheetRetriever.__init__` 不强制新参数，manifest 默认用 `DEFAULT_MANIFEST`（测试可用 tmp 文件注入）。

## 4. 阈值、成功判据与停止规则

### 4.1 零成本门禁（检索-only，不调 LLM；须同时满足）

| 指标 | 阈值 | 基线 | 模拟 | 理由 |
|---|---|---|---|---|
| `multi_hop full_hit@5` | **≥ 0.300**（≥ 6/20） | 0.050 | 0.40 | 位于基线与模拟之间，确认路由真正生效且给实现留余量 |
| `simple full_hit@5` | **≥ 0.700**（≥ 35/50） | 0.660 | 0.88 | 防止路由损害单跳题；不低于基线并留出提升 |
| `table_timing full_hit@5` | **≥ 0.800**（≥ 16/20） | 0.800 | 0.90 | 不低于基线 |

- 门禁只用于复现 §2.3 的模拟（非独立证据，见 §0）。**门禁未过不得调参复试**：先逐条核对实现是否符合 §3（仅修正实现偏差，不改规则与参数）；若仍不过，停止并记录失败，**不调用 LLM、不花费用**。
- 门禁用检索-only 脚本（复用 `DatasheetRetriever.retrieve` 与 `eval.retrieval_metrics`），输出写到终端或 `real_datasheet_qa/experiments/h3_entity_routing/`，不覆盖基线 `eval_results.jsonl`。

### 4.2 全量 120 题主指标与护栏

- **主指标（须同时满足）**：
  - 可答题答案准确率 **≥ 50/90（55.6%）**（H2 基线 43/90；原始基线 42/90）；
  - `multi_hop` 答案准确率 **≥ 5/20（25.0%）**（H2 与原始基线均为 1/20，5.0%）。
- **护栏（须同时满足）**：
  - 过度拒答率 **≤ 31/90（≤ 34.4%）**（H2 基线 38/90；原始基线 39/90）；
  - 不可答拒答准确率 **≥ 29/30（≥ 96.7%）**（H2 基线 30/30；若为 29/30 须逐题复核，< 29/30 直接失败）；
  - 引用有效率 **≥ 98.0%**（H2 基线 64/65 = 98.5%）；
  - 模型调用失败率 **≤ 5%**（≤ 6/120；H2 基线 1/120）。
- **阈值理由**：
  - 模拟显示 multi_hop `full_hit@5` 由 1/20 增至 8/20（+7），simple 潜在 +11、table_timing 潜在 +2；按「新增可答证据部分转化为正确」（不要求 100% 转化，需考虑关键词字面与引用/答法失误）设准确率 43→50（+7）与 multi_hop 1→5（+4，即新增 8 题中至少一半转正确）。
  - 过度拒答 38→≤31（−7）与 multi_hop 新增的 7 道 full_hit 对齐；simple 的 11 道潜在提升作为余量。若只降 1–3 题，说明证据补齐未转化为回答，判失败。
  - 不可答拒答 30/30 是护栏核心：实体路由可能让「语料内器件但不存在的属性」题把上下文集中到该器件手册，若模型误答则拒答率下降；允许 1 题波动以吸收 temperature=0 下的非确定性。
  - 引用有效率 ≥ 98%（1–2 条无效引用仍可接受），但若出现系统性引用失效（>2 条）判护栏失败。
- **次要指标（记录，不单独作为成败判据）**：分类型（cut）准确率与过度拒答率；检索级联指标（hit@1/5、full_hit@1/5、chunk recall@1/5、doc recall@1/5）；平均/中位/P95 延迟、平均检索延迟；成本与 tokens。
- **成本估计**：无额外 LLM 调用，单次 120 题全量 ≈ $0.06（H2 为 $0.0565）、墙钟 ≈ 320 s（H2 为 311.6 s）；路由检索需对所有 chunk 打分后过滤，检索延迟预计仍为个位数毫秒，实测后记录。

### 4.3 失败 / 停止规则

1. **门禁未过**：按 §4.1 处理（只核对实现；不改 `MAX_PER_DOC`、阈值、正则、长度门槛等任何参数，不调 LLM），停止并记录负结果。
2. **门禁通过后**：执行单次 120 题真实全量运行（`eval.py`）。
3. **全量未达主指标或任一护栏**：判定 H3 失败/部分失败，如实记录；**不调参、不改提示、不改评分、不复跑**；不得在同轮改阈值或修改 §3 规则后重试。
4. **运行无效**：若模型调用失败率 > 5%（> 6/120）、进程中断或网关异常导致运行不完整：本次无效，允许按**完全相同配置**重跑一次；再一次失败则停止并记录无效运行。
5. 不得基于中途进度提前停止，也不得用 `--limit` 的部分结果替代全量结论。

## 5. 评测协议与结果回写

- 流程：实现 §3 并新增单元测试 → 检索-only 零成本门禁（§4.1）→ 门禁通过后单次 120 题真实全量（`python real_datasheet_qa/eval.py`，temperature=0.0，k=5）。
- 全量产物用 `--results` / `--summary` / `--report` 指向 `real_datasheet_qa/experiments/h3_entity_routing/`（如 `eval_results.jsonl`、`eval_summary.json`、`report.md`），**不覆盖** `real_datasheet_qa/report.md`、`eval_results.jsonl`、`eval_summary.json` 或 H2 实验目录。
- 运行前记录命令、代码 diff（仅 `retriever.py` + 测试）、`git`/文件哈希；运行后记录成本、墙钟、模型调用失败数与逐题结果路径。结果无论好坏写入该目录，并在本文件 §7 追加「结果」。
- **统计口径声明**：本文为探索性分析；`multi_hop` 仅 n=20（1 题 = 5 个百分点）、`table_timing` n=20、`simple` n=50、`unanswerable` n=30；**同一 120 题上已先后进行 H1/H2/H3 多次尝试**，且 H3 的检索指标在预注册前已被观察到（§0），存在多重比较与适应风险；结论以效应方向与预注册阈值是否达到为主，**不做显著性宣称、不外推到其他语料或模型**。

## 6. 执行声明

- 本文件由文献调研会话于 2026-12-20 在 H3 实验前写定；之后不得修改 §1–§5 的假设、阈值、算法与口径，只允许在 §7 追加结果。
- 实验由后续独立会话执行；执行前复核 §2.1 的 sha256，执行后如实记录成功/失败/无效运行。
- 不改 `real_datasheet_qa/` 之外的代码与文档（除本文件 §7 与 `experiments/h3_entity_routing/` 产物）；不做 git 写操作。

## 7. 结果（2026-12-20 执行；§1–§6 未改动）

### 零成本门禁（检索-only）—— 通过

- 脚本：`real_datasheet_qa/experiments/h3_entity_routing/gate.py`（复用 `DatasheetRetriever.retrieve` 与 `eval.retrieval_metrics`，仅检索、不调 LLM）；命令 `python real_datasheet_qa/experiments/h3_entity_routing/gate.py`；产物 `gate_results.json`、`gate_stdout.log`；墙钟 0.70 s，成本 $0；检索延迟 mean 1.677 / median 1.271 / P95 4.401 ms。
- 改动前冻结校验：§2.1 七项 sha256 全部一致（`questions.jsonl` `ebe5011d…`、`eval.py` `43e10850…`、`ask.py` `f363a5ee…`、`common.py` `2a5283d0…`、`retriever.py` 基线 `bfdb9df5…`、`report.md` `5fee6f8b…`、`manifest.json` `950592ef…`）。

| 门禁指标 | 阈值 | 实测 | 基线 | §2.3 模拟 | 达标 |
|---|---|---|---|---|---|
| `multi_hop full_hit@5` | ≥ 0.300 | **0.4000（8/20）** | 0.050 | 0.40 | 是 |
| `simple full_hit@5` | ≥ 0.700 | **0.8800（44/50）** | 0.660 | 0.88 | 是 |
| `table_timing full_hit@5` | ≥ 0.800 | **0.9000（18/20）** | 0.800 | 0.90 | 是 |

- 其余检索指标（`gate_results.json`）：simple hit@1 0.6600、hit@5 0.8800、full_hit@1 0.6600、chunk_recall@1/@5 0.6600/0.8800、doc_recall@1/@5 1.0000/1.0000；multi_hop hit@1 0.7000、hit@5 0.9000、full_hit@1 0.0000、chunk_recall@1/@5 0.3500/0.6500、doc_recall@1/@5 0.5000/1.0000；table_timing hit@1 0.8000、hit@5 0.9000、full_hit@1 0.8000、chunk_recall@1/@5 0.8000/0.9000、doc_recall@1/@5 1.0000/1.0000；all hit@1 0.7000、hit@5 0.8889、full_hit@1 0.5444、full_hit@5 0.7778（模拟 0.778）、chunk_recall@1/@5 0.6222/0.8333、doc_recall@1/@5 0.8889/1.0000。
- 实体识别核对：90 道可答题中 88 道命中 ≥1 文档（simple 48/50、multi_hop 20/20、table_timing 20/20）；仅 q016、q035 未命中（|M|=0 走全局 BM25）；|M|=1 共 68 题、|M|=2 共 20 题（全部 multi_hop，均命中两文档）、|M|=0 共 2 题。
- multi_hop full_hit@5 的 8 题为 q051、q054、q056、q057、q061、q062、q063、q068，与 §2.3 模拟列出的题号及三项门禁数字完全一致。门禁通过。

### 全量 120 题 —— 有效运行；结论：**未通过（主指标 `multi_hop` 未达标）**

- 生产改动仅 `real_datasheet_qa/retriever.py`（+ 新增 `tests/test_retriever_routing.py`）；`questions.jsonl`、`eval.py`、`ask.py`、`common.py`、`manifest.json`、`report.md`、基线产物及 H2 目录均未改动（运行后复核冻结文件 sha256 同 §2.1；`retriever.py` 新值 `7d45e9290a34d3d8079e0d5c40ef9ec47725db974499d88dfde466f66acb3068`）。
- 测试：`python -m pytest -q` → **419 passed, 1 skipped, 0 failed**（基线+H2 407 passed 1 skipped + 新增 12 项；skip 为既有 `tests/test_week11_service.py` 缺 fastapi）。
- 命令：`python -u real_datasheet_qa/eval.py --results real_datasheet_qa/experiments/h3_entity_routing/eval_results.jsonl --summary real_datasheet_qa/experiments/h3_entity_routing/eval_summary.json --report real_datasheet_qa/experiments/h3_entity_routing/report.md > real_datasheet_qa/experiments/h3_entity_routing/run.log 2>&1`
- 运行：UTC 2026-12-20T06:26:21Z（外部计时；meta `06:26:22Z`）→ 06:33:03Z，墙钟 **402 s**（meta `duration_s` 400.7 s）；120/120 完成，退出码 0；模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`、temperature=0.0、k=5、索引 30 文档 / 2527 页 / 5940 chunks / vocab 42240 / k1=1.5 / b=0.75（同基线、H2）。
- 异常：模型调用失败 **2/120（1.67%；q079、q085，HTTP 502 empty reply）**；解析失败 **1/120（0.83%；q059 invalid_json，输出截断）**。模型调用失败率 ≤ 5%，未触发 §4.3 规则 4 重跑。

**主指标（§4.2）**

| 主指标 | 阈值 | 原始基线 | H2 全量 | H3 全量 | 达标 |
|---|---|---|---|---|---|
| 可答题答案准确率 | ≥ 50/90（55.6%） | 42/90（46.7%） | 43/90（47.8%） | **53/90（58.9%）** | 是 |
| `multi_hop` 答案准确率 | ≥ 5/20（25.0%） | 1/20（5.0%） | 1/20（5.0%） | **2/20（10.0%）** | **否** |

**护栏（§4.2）**

| 护栏 | 阈值 | 原始基线 | H2 全量 | H3 全量 | 达标 |
|---|---|---|---|---|---|
| 过度拒答率（可答题） | ≤ 31/90（34.4%） | 39/90（43.3%） | 38/90（42.2%） | **17/90（18.9%）** | 是 |
| 不可答拒答准确率 | ≥ 29/30（96.7%） | 30/30 | 30/30 | **30/30（100%）** | 是 |
| 引用有效率（有效/给出） | ≥ 98.0% | 61/62（98.4%） | 64/65（98.5%） | **95/96（98.96%）**；被拒 1（q063 S1） | 是 |
| 模型调用失败率 | ≤ 5%（≤ 6/120） | 1/120 | 1/120（q085） | **2/120（1.67%）**（q079、q085） | 是 |

- 不可答拒答 30/30，未出现 29/30，无需逐题复核。
- 引用被拒 1 条为 q063 S1（`Accumulated jitter on 56 cycles(4) - - ±0.25(2) - ns` 非所引 STM32WB.pdf p.128 原文连续子串，与 H2 同题同类），其余 95 条有效。

**分类型 cut 指标（原始基线 → H2 → H3）**

| 类型 | n | 准确率 | 过度拒答 | 引用有效 | 错误 |
|---|---|---|---|---|---|
| simple | 50 | 28/50（56.0%）→ 29/50（58.0%）→ **37/50（74.0%）** | 14 → 14 → **4/50（8.0%）** | 60/60 | 0 |
| multi_hop | 20 | 1/20（5.0%）→ 1/20（5.0%）→ **2/20（10.0%）** | 19 → 19 → **11/20（55.0%）** | 16/17（94.1%） | 解析失败 1（q059） |
| table_timing | 20 | 13/20（65.0%）→ 13/20（65.0%）→ **14/20（70.0%）** | 6 → 5 → **2/20（10.0%）** | 19/19 | 模型错误 2（q079、q085） |
| unanswerable | 30 | 拒答 30/30 → 30/30 → **30/30（100%）** | — | — | 0 |

- 过度拒答题：simple q012、q014、q028、q046；multi_hop q052、q053、q058、q061、q064、q065、q066、q067、q068、q069、q070；table_timing q084、q086。
- 逐题对比 H2：正确 +11（q008、q016、q017、q018、q022、q031、q032、q042、q047、q062、q077），−1（q039）；H2 拒答→H3 作答 21 题，H2 作答→H3 拒答 0 题。
- `multi_hop` 诊断：full_hit@5 达 8/20，但仅 q062、q063 转为正确（2/20）；q051、q054、q056、q057 已作答但缺 1–3 个关键短语（`kw_ok=false`），q061、q068 虽 top-5 含双 gold 页仍过度拒答，q059 解析失败；其余 11 题未 full_hit 且被拒答（共 11 道过度拒答）。

**检索级联指标（可答题 90 题；基线 = H2 → H3）**

| 指标 | simple | multi_hop | table_timing | all |
|---|---|---|---|---|
| hit@1 | 0.540 → **0.660** | 0.400 → **0.700** | 0.700 → **0.800** | 0.5444 → **0.7000** |
| hit@5 | 0.660 → **0.880** | 0.600 → **0.900** | 0.800 → **0.900** | 0.6778 → **0.8889** |
| full_hit@1 | 0.540 → **0.660** | 0.000 → **0.000** | 0.700 → **0.800** | 0.4556 → **0.5444** |
| full_hit@5 | 0.660 → **0.880** | 0.050 → **0.400** | 0.800 → **0.900** | 0.5556 → **0.7778** |
| chunk_recall@1 | 0.540 → 0.660 | 0.200 → 0.350 | 0.700 → 0.800 | 0.5000 → 0.6222 |
| chunk_recall@5 | 0.660 → 0.880 | 0.325 → 0.650 | 0.800 → 0.900 | 0.6167 → 0.8333 |
| doc_recall@1 | 0.680 → 1.000 | 0.225 → 0.500 | 0.800 → 1.000 | 0.6056 → 0.8889 |
| doc_recall@5 | 0.780 → 1.000 | 0.375 → 1.000 | 0.800 → 1.000 | 0.6944 → 1.0000 |

**延迟、成本与墙钟**

| 指标 | 原始基线 | H2 全量 | H3 全量 |
|---|---|---|---|
| 平均延迟（ms） | 2552.3 | 2465.4 | 3022.6 |
| 中位延迟（ms） | 1987.2 | 1926.8 | 2254.6 |
| P95 延迟（ms） | 4928.2 | 5831.6 | 8629.8 |
| 平均检索延迟（ms） | 2.07 | 2.52 | 2.83 |
| prompt / completion tokens | 227463 / 40885 | 227463 / 37316 | 198099 / 48880 |
| 总成本（USD） | 0.05865 | 0.05651 | 0.05904 |
| 墙钟（s） | 320.9（meta） | 311.6 | 400.7（meta；外部 402 s） |

**产物路径**：`real_datasheet_qa/experiments/h3_entity_routing/`：`eval_results.jsonl`（120 题逐题）、`eval_summary.json`、`report.md`、`run.log`、`gate.py`、`gate_results.json`、`gate_stdout.log`、`pre_run.json`、`README.md`。（基线 `real_datasheet_qa/eval_results.jsonl`/`eval_summary.json`/`report.md` 与 `experiments/h2_unicode/` 未改。）

**结论**：零成本门禁通过且复现 §2.3 模拟；全量 120 题为有效运行。**主指标 `multi_hop` 准确率 2/20（10.0%）未达预注册阈值 ≥ 5/20（25.0%）**，按 §4.3 规则 3 判定 **H3 未通过（部分主要指标未达标）**：可答题总准确率（53/90，58.9%）及四项护栏均达标，simple/table_timing 明显改善，但 multi_hop 的证据补齐（full_hit@5 8/20）未充分转化为正确回答。按规则 3 不调参、不改提示/评分、不重跑；门禁未失败，`retriever.py` 与 `tests/test_retriever_routing.py` 保留在工作区由编排者审阅后决定。
