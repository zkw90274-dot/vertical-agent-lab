# N1-H6 预注册：提高答案调用 token 预算（`max_tokens` 3000 → 4096）（含 §7 结果）

- 写定日期：2026-12-20
- 状态：**预注册已写定；H6 实验已执行（未通过（部分通过）），用户决定保留；结果见 §7（§1–§6 未改）**。
- 前序文件：`docs/literature/n1-preregistration.md`（H1 门禁失败、H2 通过）、`n1-preregistration-h3.md`（H3 未通过：部分达成）、`n1-preregistration-h5.md`（H5 未通过（部分通过））、`n1-preregistration-h4.md`（H4 门禁未过，代码已恢复）。
- 执行方式：实验由后续独立会话执行。本文件写定后**不改假设、阈值、改动参数与指标口径**，只允许追加第 7 节「结果」。
- 关联记录：`real_datasheet_qa/experiments/h1_quota/`、`h2_unicode/`、`h3_entity_routing/`、`h4_subquery/`、`h5_grounded_format/`

## 0. 披露：由 H5 护栏未通过与网关报错直接触发（非盲）

- H6 由 H5 预注册判定「未通过（部分通过）」及网关 3000-token 报错直接触发，**非盲**：H5 主指标达成（准确率 58/90=64.4%，目标题 6/12），但「解析失败+模型调用失败 ≤3/120」护栏未过（实际 5/120：q060 解析失败；q053/q059/q065/q085 模型空回复）。H3 也出现过 q059 截断（`completion_tokens=3000`）、q079/q085 空回复；网关报错原文明确写「an empty reply … cut at its length, the whole output spent on reasoning (the request's limit was 3000 tokens: raise max_tokens in the agent, or ask for less reasoning)」。H5 的 q060 实际 `completion_tokens=3000` 且报 `invalid_json: Unterminated string`。
- **基线 = 当前工作区 H3+H5 提示词**：用户已决定**保留 H5 提示词**作为当前基线。H4 门禁未过，`ask.py`/`retriever.py` 已恢复为 H4 前版本并复核 sha256（§2.1）。
- **确认性部分**是：在冻结的 120 题上执行一次真实全量 LLM 运行（`eval.py`），按 §4 预先写定的主指标与护栏判定；该结果在预注册时尚未观察到。
- 同一 120 题已先后用于 **H1、H2、H3、H5、H4（仅门禁）、本轮 H6** 多次尝试；属**探索性分析**。`multi_hop` 仅 n=20（1 题=5 个百分点），`table_timing` n=20，`simple` n=50，`unanswerable` n=30；**不做显著性宣称、不外推到其他语料/模型/提示模板**。H5 提示词的保留是用户决定，不属于本轮待检验变量。
- **冻结**：不改 `questions.jsonl` 的题目/`expected_keywords`/gold 页；不改 `eval.py` 的评分口径（`expected_keywords` 归一后逐条字面 substring，全部命中才 `kw_ok`）与检索指标口径；不改 `manifest.json`、索引与模型配置。

## 1. 背景与假设

- **H5 基线（当前工作区，来源：`experiments/h5_grounded_format/eval_results.jsonl`、`eval_summary.json`、`report.md`）**：全量 120 题，准确率 **58/90（64.4%）**、不可答拒答 **30/30**、过度拒答 **17/90**、引用 **91/92（98.91%，被拒 1 条 q063 S1）**、解析失败 **1（q060）**、模型调用失败 **4（q053/q059/q065/q085，3.33%）**、合计 **5/120**；simple **42/50**、multi_hop **2/20**、table_timing **14/20**；成本 **$0.06404**、墙钟 **438.5 s**、平均延迟 **3087.6 ms**（中位 2014.5 / P95 9658.1 ms）、检索延迟 **2.8 ms**、tokens **218,935 / 51,996**。
- **检索确定性指标（H5 与 H3 相同）**：all hit@5 **0.8889**、full_hit@5 **0.7778**、chunk_recall@5 **0.8333**、doc_recall@5 **1.0000**。
- **H6 假设（单变量：只提高答案调用 token 预算）**：把答案调用的 `max_tokens` 默认值从 **3000** 提高到 **4096**，可减少推理耗尽预算导致的空回复（HTTP 502 `empty reply`）与 JSON 截断（`completion_tokens=3000`、`invalid_json: Unterminated string`），从而把解析失败+模型调用失败之和降回 **≤3/120**，同时不损失准确率与不可答拒答护栏。
- **机制与边界**：H5 的 5 道错误题（q053/q059/q060/q065/q085）中 4 道为空回复、1 道为截断解析失败；增加 1096 token 预算只影响输出受限的题，对未触顶的题不改行为（temperature=0.0、同模型、同提示词、同检索）。预期错误数下降，准确率方向不降；若问题来自网关非确定性或模型本身空回复而非 token 预算，则 H6 不保证全部修复，按 §4 阈值裁决。

## 2. 冻结信息与基线

### 2.1 冻结文件（当前 sha256，2026-12-20 用 `sha256sum` 现算）

当前工作区：HEAD `4aa4d7d`；`ask.py` 为 H5 提示词版本（工作区 modified，用户决定保留）；`retriever.py` 为 H3 版本（H4 门禁失败后已恢复）。H6 待改 `ask.py` 的两处 `max_tokens` 默认值，下表为**改动前**哈希；改动后 `ask.py` 新哈希记录于 §7，其余 6 个文件必须保持上表哈希。

| 文件 | 当前 sha256 | 说明 |
|---|---|---|
| `real_datasheet_qa/questions.jsonl` | `ebe5011d10a2d113d89985171a1fca4269dc15467bc77a5488b087419ef15324` | 未改，冻结 |
| `real_datasheet_qa/eval.py` | `43e1085016ca5a7804095ec196532d8d145095716e77679da8f9ba20dd09025e` | 未改，冻结 |
| `real_datasheet_qa/ask.py` | `61531b4220a79f537c3ea4a2d970007f25d5e406de33486404a513df11aabd01` | H5 版本；H6 待改（改动前哈希） |
| `real_datasheet_qa/common.py` | `2a5283d0701925f6baf8582f775142b9b7d9723d8fecdfd55879108cd7f70db6` | H2 改动保留，冻结 |
| `real_datasheet_qa/retriever.py` | `7d45e9290a34d3d8079e0d5c40ef9ec47725db974499d88dfde466f66acb3068` | H3 版本（H4 已恢复），冻结 |
| `real_datasheet_qa/manifest.json` | `950592ef629cc4e78aef5475e21bd27816578cb6da4a869889fa0cf1f06abba6` | 冻结 |
| `real_datasheet_qa/report.md` | `5fee6f8b237150bfee4470b09ae554645319e563b20e1930c6ebeeb73f9a3a05` | 原始基线报告，冻结 |

**冻结声明**：

- 执行前复核上表 7 个 sha256 与当前文件一致（若与预期不符，停止并报告）。`questions.jsonl`、`eval.py`、`common.py`、`retriever.py`、`manifest.json`、`report.md` 必须始终保持在上述哈希。
- H6 只允许改 `ask.py` 的两处 `max_tokens` 默认值（§3）；不改其他任何代码/提示词/参数：`build_messages` 的 H5 提示词、`SYSTEM_PROMPT`、`parse_json_payload`、`verify_citations`、`temperature=0.0`、`model`、`k=5`、`response_format`、拒答降级逻辑、`eval.py`、`common.py`、`retriever.py`、`questions.jsonl`、`manifest.json`、索引均不动；不新增/修改测试（现有测试须全过）。
- 不覆盖 `real_datasheet_qa/report.md`、`real_datasheet_qa/eval_results.jsonl`、`real_datasheet_qa/eval_summary.json` 或 `experiments/h1_quota/`、`h2_unicode/`、`h3_entity_routing/`、`h4_subquery/`、`h5_grounded_format/` 的任何文件。

### 2.2 H5 基线数字（当前代码/工作区）

- 运行信息：120 题（50 simple / 20 multi_hop / 20 table_timing / 30 unanswerable）；模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`；temperature=0.0；top-k=5；索引 30 文档 / 2527 页 / 5940 chunks；墙钟 438.5 s；prompt/completion tokens 218,935/51,996；成本 $0.06404；平均延迟 3087.6 ms（中位 2014.5、P95 9658.1 ms）；平均检索延迟 2.8 ms。
- 端点：可答题准确率 58/90（64.4%）；不可答拒答 30/30；过度拒答 17/90；引用有效 91/92（98.91%，被拒 1 条 q063 S1）；解析失败 1（q060，`invalid_json: Unterminated string`，`completion_tokens=3000`）；模型调用失败 4（q053/q059/q065/q085，HTTP 502 空回复，3.33%）；解析失败+模型调用失败合计 5/120。
- 分类型：simple 42/50、multi_hop 2/20、table_timing 14/20、unanswerable 30/30。
- 检索确定性指标（H5 与 H3 相同）：hit@5 0.8889、full_hit@5 0.7778、chunk_recall@5 0.8333、doc_recall@5 1.0000。
- H5 预注册判定：**未通过（部分通过）**（主指标达成；错误数护栏 5/120 > 3/120 未过；运行有效、未重跑）；H5 提示词由用户决定保留。

## 3. 改动（单变量：仅提高答案调用 `max_tokens` 默认值 3000 → 4096）

只改 `real_datasheet_qa/ask.py` 的两处数值（当前行号 185 与 309，改动仅数值 `3000` → `4096`，其余字符不变）：

1. `answer_question(...)` 函数签名：
   - 改前：`    max_tokens: int = 3000,`
   - 改后：`    max_tokens: int = 4096,`
2. `main()` 的 CLI 参数默认：
   - 改前：`    parser.add_argument("--max-tokens", type=int, default=3000, help="completion token budget")`
   - 改后：`    parser.add_argument("--max-tokens", type=int, default=4096, help="completion token budget")`

说明（必须写清）：

- `eval.py` 调用 `answer_question` 时**不传 `max_tokens`**（调用仅传 `question`、`retriever`、`client`、`k=args.k`、`model=args.model`、`temperature=args.temperature`），因此答案调用会使用函数默认值 **4096**；CLI 默认同步为 4096 只为与函数默认一致；如显式传入 `--max-tokens` 仍以显式值为准（本实验不传）。
- 不改其他任何内容：`build_messages` 的 H5 提示词、`SYSTEM_PROMPT`、`parse_json_payload`、`verify_citations`、`answer_question` 其他逻辑与调用参数（`temperature=0.0`、`response_format={"type": "json_object"}`、`model=model`、`k=5`）、拒答降级逻辑、`retriever.py`、`common.py`、`eval.py`、`questions.jsonl`、`manifest.json`、索引均不动；不新增/修改测试。

## 4. 阈值、成功判据与停止规则

### 4.1 主指标（全量 120 题，须同时满足）

| 主指标 | 阈值 | 基线 |
|---|---|---|
| 解析失败 + 模型调用失败 | **≤ 3/120** | H5：5/120；H3：3/120 |
| 可答题准确率 | **≥ 58/90（64.4%，不低于 H5）** | 58/90（64.4%） |

### 4.2 护栏（须同时满足）

| 护栏 | 阈值 | H5 基线 |
|---|---|---|
| 不可答拒答 | **30/30** | 30/30 |
| 过度拒答（可答题） | **≤ 17/90** | 17/90 |
| 引用有效率 | **≥ 98.0%** 且被拒引用 **≤ 1** | 91/92（98.91%），被拒 1（q063 S1） |
| 模型调用失败率 | **≤ 5%（≤ 6/120）** | 4/120（3.33%） |
| 分类型准确率下界 | simple **≥ 42/50**；multi_hop **≥ 2/20**；table_timing **≥ 14/20** | 42/50；2/20；14/20 |
| 检索确定性指标 | 与 H3/H5 完全一致：hit@5 **0.8889**、full_hit@5 **0.7778**、chunk_recall@5 **0.8333**、doc_recall@5 **1.0000** | 同左 |
| 总成本 | **≤ $0.090** | $0.06404 |
| 平均延迟 | **≤ 3860 ms（1.25× H5 的 3087.6 ms）** | 3087.6 ms |

### 4.3 次要记录项（不单独判成败）

- 错误拆分：解析失败、模型调用失败各几题及题号；H5 中 5 道错误题（q053/q059/q060/q065/q085）在 H6 的结果；
- 与 H5 相比的改善/退化题号（答案正确性与拒答状态）；
- prompt/completion tokens 变化、各题 `completion_tokens`；
- 各题 `completion_tokens` 达到 **4096** 的题号（若仍截断）；
- P95 延迟、中位延迟、平均检索延迟、墙钟与成本。

### 4.4 停止规则

1. **静态检查失败即停止**（§5.1）；不得调用 LLM。
2. **全量未达主指标或任一护栏未过**：如实记录失败/部分通过，**不调 `max_tokens`、不调提示词、不改评分、不复跑**；不得在同轮修改阈值后重试。
3. **运行无效**：若模型调用失败率 >5%（>6/120）、进程中断或网关异常导致运行不完整，则本次无效，允许按**完全相同配置**重跑一次；再次失败则停止并记录无效运行。
4. **不做单独门禁**：H6 无检索改动，直接全量 120 题；静态检查已包含检索确定性抽检。
5. 不以 `--limit` 部分运行替代全量；不基于中途结果提前停止或调参。

## 5. 评测协议与结果回写

### 5.1 静态检查（零 LLM 调用，全部通过才进入全量）

1. 复核 §2.1 七个冻结文件 sha256；`questions.jsonl`、`eval.py`、`common.py`、`retriever.py`、`manifest.json`、`report.md` 必须与 §2.1 一致；记录改动前/后 `ask.py` 的 sha256（改动前须为 `61531b4220a79f537c3ea4a2d970007f25d5e406de33486404a513df11aabd01`）。
2. `git diff -- real_datasheet_qa/ask.py`（及等价对比）：diff 仅限两处 `max_tokens` 默认值 `3000` → `4096`（`answer_question` 签名与 `main()` 的 `--max-tokens` 默认），无其他任何改动；不新增/修改测试或其他文件。
3. H5 提示词核对：`build_messages` 的 `user` 提示词与 H5 预注册 §3.2 代码块逐字符一致（H5 执行记录长度 787 字符、差异 0；可只读比对/打印），`SYSTEM_PROMPT` 未变。
4. 运行 `python -m pytest -q`，要求全过（记录 passed/skipped/failed 数；基线预期 419 passed, 1 skipped）。
5. 检索确定性抽检（不调 LLM）：`retriever.py`/`common.py` 未改，抽查/复核 90 道可答题检索指标与 H3/H5 完全一致（hit@5 0.8889、full_hit@5 0.7778、chunk_recall@5 0.8333、doc_recall@5 1.0000）；若不一致立即停止。

### 5.2 单次真实全量 120 题

- 同一默认模型/配置（与 H5 相同：`maas-api-antdigital/deepseek-v4.1-flash-1214`、temperature=0.0、top-k=5、同一索引），命令：

```bash
python -u real_datasheet_qa/eval.py \
  --results real_datasheet_qa/experiments/h6_max_tokens/eval_results.jsonl \
  --summary real_datasheet_qa/experiments/h6_max_tokens/eval_summary.json \
  --report  real_datasheet_qa/experiments/h6_max_tokens/report.md \
  > real_datasheet_qa/experiments/h6_max_tokens/run.log 2>&1
```

- 新目录 `real_datasheet_qa/experiments/h6_max_tokens/` 仅由执行会话创建并写入；**不覆盖** `real_datasheet_qa/report.md`、`eval_results.jsonl`、`eval_summary.json` 或 H2/H3/H4/H5 目录。
- 成本估计：H5 基线 $0.06404，加上截断/空回复题可能多出的 completion tokens（每 1000 tokens 约 $0.0006；20 题以内显著增长），预计 **≤ $0.075**；墙钟约 **440–550 s**（H5 438.5 s）；答案调用次数不变（120 次）。
- 运行前记录命令、改动前/后 `ask.py` sha256 与 diff；运行后记录成本、墙钟、错误拆分与题号、H5 五道错误题结果、相对 H5 的改善/退化题号、tokens、延迟、达 4096 的题号，并把逐项判定结果写入 §7（成功/部分通过/失败均如实记录）。

## 6. 执行声明

- 本文件由文献调研会话于 2026-12-20 写定；写定后不得修改 §1–§6 的假设、阈值、改动参数、评测协议与口径，只允许在 §7 追加结果。
- 实验由后续独立会话执行：先完成 §5.1 静态检查，再执行一次 §5.2 全量，按 §4 判定并写入 §7；失败/停止规则按 §4.4，不调参复试。
- 除 `real_datasheet_qa/ask.py` 两处 `max_tokens` 默认值、`real_datasheet_qa/experiments/h6_max_tokens/` 产物及本文件 §7 外，不修改其他代码或文档；不做 git 写操作。

## 7. 结果

> 执行日期：2026-12-20（UTC 运行区间 2026-12-20T07:39:15+00:00 → 07:46:09+00:00）。执行会话按 §3–§5 完成静态检查后，单次全量 120/120 题（退出码 0，无中断，未触发重跑）。运行有效：模型调用失败率 1/120（0.83%）≤ 5%，未触发 §4.4.3 重跑条件。产物目录：`real_datasheet_qa/experiments/h6_max_tokens/`（`eval_results.jsonl`、`eval_summary.json`、`report.md`、`run.log`、`README.md`）。

### 7.1 静态检查（§5.1，零 LLM 调用，全部通过）

1. **冻结文件 sha256 复核**：`questions.jsonl`（`ebe5011d…`）、`eval.py`（`43e10850…`）、`common.py`（`2a5283d0…`）、`retriever.py`（`7d45e929…`）、`manifest.json`（`950592ef…`）、`report.md`（`5fee6f8b…`）均与 §2.1 一致；`ask.py` 改动前为 `61531b42…`（与 §2.1 一致）。
2. **改动范围**：对照改动前副本（仓库外临时目录）`diff -u`，仅 2 行变更：`answer_question` 签名 `max_tokens: int = 3000,` → `4096`；`main()` 的 `parser.add_argument("--max-tokens", type=int, default=3000, ...)` 中 `default=3000` → `4096`。其余字符不变；无其他文件改动、无新增/修改测试。
3. **H5 提示词核对**：从 `n1-preregistration-h5.md` §3.2 代码块 dedent 后 exec 生成期望 user（`question="Q"`、`context=""`），与 `build_messages("Q", [])` 返回的 `messages[1]["content"]` 比较：两者长度均 787 字符，**差异 0**；`SYSTEM_PROMPT` 与改动前一致，`build_messages` 输出与改动前完全相同。
4. **pytest**：`python -m pytest -q` → **419 passed, 1 skipped, 0 failed**（7.17 s）。
5. **检索确定性抽检**（90 道可答题，`DatasheetRetriever` + `eval.retrieval_metrics`，零 LLM）：all hit@5 **0.8889**、full_hit@5 **0.7778**、chunk_recall@5 **0.8333**、doc_recall@5 **1.0000**，与 H3/H5 完全一致。

**`ask.py` sha256**：改动前 `61531b4220a79f537c3ea4a2d970007f25d5e406de33486404a513df11aabd01` → 改动后 **`0805a8d08fb0695df39b29acc162930778bd54c76584babc3bfd00c44943c93b`**。

### 7.2 全量结果与 H5 基线对比

| 指标 | H5 基线 | H6 结果 | 变化 |
|---|---|---|---|
| 可答题答案准确率 | 58/90（64.4%） | **62/90（68.9%）** | +4 题 |
| 不可答拒答 | 30/30 | 30/30 | 0 |
| 过度拒答（可答题） | 17/90 | 19/90 | +2（组成变化：新增 q046/q053/q065，移出 q043） |
| 引用有效 / 被拒 | 91/92（98.91%），被拒 1（q063 S1） | 93/95（97.89%），被拒 2（q054 S2、q063 S1） | 被拒 +1 |
| 解析失败 | 1/120（q060） | 0/120 | −1 |
| 模型调用失败 | 4/120（q053/q059/q065/q085，3.33%） | 1/120（q085，0.83%） | −3 |
| 解析失败 + 模型调用失败 | 5/120 | **1/120** | −4 |
| simple | 42/50 | 43/50 | +1 |
| multi_hop | 2/20 | 4/20 | +2 |
| table_timing | 14/20 | 15/20 | +1 |
| 总成本 | $0.06404 | $0.06588 | +$0.00184 |
| 墙钟 | 438.5 s | 414.0 s | −24.5 s |
| 平均延迟 | 3087.6 ms | 3262.7 ms | +175.1 ms |
| 中位 / P95 延迟 | 2014.5 / 9658.1 ms | 2267.95 / 9569.8 ms | — |
| 平均检索延迟 | 2.80 ms | 3.02 ms | — |
| tokens（prompt / completion） | 218,935 / 51,996 | 224,979 / 53,551 | +6,044 / +1,555 |

### 7.3 逐项阈值判定（§4）

| 类别 | 指标 | 阈值 | H6 | 判定 |
|---|---|---|---|---|
| 主指标 | 解析失败 + 模型调用失败 | ≤ 3/120 | 0 + 1 = 1/120 | **达标** |
| 主指标 | 可答题准确率 | ≥ 58/90（64.4%） | 62/90（68.9%） | **达标** |
| 护栏 | 不可答拒答 | 30/30 | 30/30 | 达标 |
| 护栏 | 过度拒答（可答题） | ≤ 17/90 | 19/90（21.1%） | **未达标** |
| 护栏 | 引用有效率 / 被拒引用 | ≥ 98.0% 且 ≤ 1 | 93/95 = 97.89%，被拒 2 | **未达标**（两项子条件均未过） |
| 护栏 | 模型调用失败率 | ≤ 5%（≤ 6/120） | 1/120 = 0.83% | 达标 |
| 护栏 | simple | ≥ 42/50 | 43/50 | 达标 |
| 护栏 | multi_hop | ≥ 2/20 | 4/20 | 达标 |
| 护栏 | table_timing | ≥ 14/20 | 15/20 | 达标 |
| 护栏 | 检索指标（确定性） | 与 H3/H5 完全一致 | hit@5 0.8889 / full_hit@5 0.7778 / chunk_recall@5 0.8333 / doc_recall@5 1.0000 | 达标 |
| 护栏 | 总成本 | ≤ $0.090 | $0.06588 | 达标 |
| 护栏 | 平均延迟 | ≤ 3860 ms | 3262.7 ms | 达标 |

**结论（按 §4.4.2）**：**H6 未通过（部分通过）** —— 主指标 2/2 达标（「解析失败 + 模型调用失败」1/120 ≤ 3；可答题准确率 62/90 ≥ 58/90），不可答拒答、模型调用失败率、分类型准确率、检索指标、成本、延迟护栏均达标；但**两条护栏未达标**：① 过度拒答 19/90 > 17/90（较 H5 +2）；② 引用有效率 93/95 = 97.89% < 98.0%，且被拒引用 2 条 > 1（新增 q054 S2，q063 S1 仍在）。按 §4.4.2 不调 `max_tokens`、不调提示词、不改评分、不复跑，未改阈值。

### 7.4 H5 五道错误题在 H6 的结果

| 题号 | 类型 | H5 状态 | H6 状态 | H6 completion_tokens | 说明 |
|---|---|---|---|---|---|
| q053 | multi_hop | 模型调用失败（HTTP 502 空回复） | 拒答（过度拒答） | 746 | 不再报错，但 sufficient=false，缺 `–40 °C`/`1000 hours`/`VKA=Vref` |
| q059 | multi_hop | 模型调用失败（HTTP 502 空回复） | **正确** | 2183 | 关键词全部命中 |
| q060 | multi_hop | 解析失败（`invalid_json: Unterminated string`，ct=3000） | 解析成功但答案错误 | 2832 | JSON 完整；缺 `VIN = 36V`（H5 缺 `VIN = 36V` 与 `VDD - VSS = 1.65V to 3.5V`） |
| q065 | multi_hop | 模型调用失败（HTTP 502 空回复） | 拒答（过度拒答） | 2559 | 不再报错，但 sufficient=false，缺 `Adjacent channel selectivity`/`NACK`/`acknowledge` |
| q085 | table_timing | 模型调用失败（HTTP 502 空回复） | 仍为模型调用失败（HTTP 502 空回复，报错明示 limit 4096） | 0 | 唯一剩余错误；4096 预算下仍清空 reasoning |

### 7.5 次要记录项与异常说明

- **错误拆分**：解析失败 0 题；模型调用失败 1 题（q085，HTTP 502 空回复，错误信息明示 `the request's limit was 4096 tokens`）。
- **改善题号**（正确性，H5 非正确 → H6 正确）：q023、q039、q040、q051、q059、q087（6 题；其中 q059 为 H5 模型调用失败转为正确）。
- **退化题号**（H5 正确 → H6 非正确）：q013（缺 `1.02W`）、q046（转为拒答，新增过度拒答）（2 题）。净 +4。
- **拒答状态变化**：q043 refused → wrong（移出过度拒答）；q046 correct → refused、q053 model_error → refused、q065 model_error → refused（进入过度拒答）；q060 parse_error → wrong；其余未列题状态与 H5 相同。
- **`completion_tokens` 达到 4096 的题号**：**无**。H6 最大为 q052 的 2878（其次 q060 2832、q065 2559、q059 2183）；H5 中达 3000 上限的 q060 在 H6 为 2832。
- **引用被拒明细**：q054 S2（ES8316.pdf p.6，`quote is not a substring of cited page text`，新增）；q063 S1（STM32WB.pdf p.128，与 H5 相同，仍在）。
- **延迟与成本**：平均 3262.7 ms（中位 2267.95、P95 9569.8 ms）、平均检索 3.02 ms；墙钟 414.0 s；成本 $0.06588；tokens 224,979 / 53,551。
- **非确定性说明**：temperature=0.0 下 H5 与 H6 仍出现未触顶题目的答案差异（q013、q046、q023、q039、q040、q051、q087 等），属网关/模型侧非确定性；H6 的准确率提升与过度拒答/引用护栏变化不能全部归因于 `max_tokens` 单变量（预注册已声明为探索性分析）。q085 在 4096 预算下仍返回空回复，表明该题错误并非 3000 预算截断所致。
- **`ask.py`**：改动前后 sha256 见 §7.1；两处默认值改动保留在工作区，未做 git 写操作。
