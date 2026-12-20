# N1-H5 预注册：有依据的答案格式（grounded answer format）（含 §7 结果）

- 写定日期：2026-12-20
- 状态：**预注册已写定；H5 实验已执行（未通过（部分通过）），用户决定保留；结果见 §7（§1–§6 未改）**。
- 前序文件：`docs/literature/n1-preregistration.md`（H1 门禁失败、H2 通过）、`docs/literature/n1-preregistration-h3.md`（H3 未通过：部分达成）、`docs/literature/n1-gap-research.md`（H5 草案来源）。
- 执行方式：实验由后续独立会话执行。本文件写定后**不改假设、阈值、提示词与指标口径**，只允许追加第 7 节「结果」。
- 关联记录：`real_datasheet_qa/experiments/h1_quota/`、`real_datasheet_qa/experiments/h2_unicode/`、`real_datasheet_qa/experiments/h3_entity_routing/`

## 0. 披露：提示词设计已观察 H3 逐题失败（非盲测）

- H5 的提示词是在**查看 H3 逐题结果之后**设计的，不是盲测；§1 的 12 道目标题直接来自 H3 的失败统计（`real_datasheet_qa/experiments/h3_entity_routing/eval_results.jsonl`），提示词条款也是针对这些失败的字面表述问题写的。因此存在**设计过拟合与适应风险**。
- H5 的**确认性部分**是：本文件写定后，在冻结的 120 题上执行一次真实全量 LLM 运行（`eval.py`），按 §4 预先写定的主指标与护栏判定。该全量结果在预注册时尚未观察到。
- 同一 120 题已先后用于 **H1（仅门禁、未调 LLM）、H2（全量）、H3（全量）、本轮 H5** 多次尝试；属**探索性分析**。`multi_hop` 仅 n=20（1 题=5 个百分点），`table_timing` n=20，`simple` n=50，`unanswerable` n=30；**不做显著性宣称、不外推到其他语料、模型或提示模板**。结论以效应方向与预注册阈值是否达到为主。
- **冻结**：不改 `questions.jsonl` 的题目/`expected_keywords`/gold 页；不改 `eval.py` 的评分口径（`expected_keywords` 归一后逐条字面 substring、全部命中才 `kw_ok`）与检索指标口径；不改 `manifest.json`、索引与模型配置。评分/题库在本轮不可改。

## 1. 背景与假设

- **当前状态**：H2（`locate_quote` Unicode 兼容归一）与 H3（型号实体路由）均已合入当前代码（HEAD `4aa4d7d`；`retriever.py` 为 H3 版本）。H3 全量后 37 道可答题未达到 `correct`：过度拒答 17、已作答且引用有效但缺字面关键词 17（其中 12 道为本轮目标集，另 5 道为 q039/q043/q054/q055/q060 等标注/证据限制题）、解析失败 1（q059）、模型调用失败 2（q079/q085）。
- **H5 假设（单变量）**：仅改写 `ask.py::build_messages` 的**用户提示词**，要求模型 ①多小问按顺序逐项作答、②保留引用片段中的英文原术语/参数名/标签/表头行名及数值/单位/符号写法（表格多值按原文顺序/格式列出）、③公式或计算先写中间量或原文依据、④保持简洁、⑤不改变拒答规则。预期让“语义已接近且引用已支撑、但用了中文转述/不同数字格式/漏写中间量或原文标签”的 12 道题转为满足字面关键词，同时不损害不可答拒答与引用有效率。
- **12 道目标题（H3 基线全部 `correct=false` 且 `refused=false`，目标题正确数基线 0/12）**：

| 题号 | 类型 | H3 `missing_keywords` |
|---|---|---|
| q007 | simple | `almost 11 minutes` |
| q009 | simple | `2K byte` |
| q013 | simple | `1.02W` |
| q015 | simple | `RPROG=10K` |
| q023 | simple | `3-wire I2S` |
| q038 | simple | `6 bytes`、`1 byte` |
| q040 | simple | `1 2 4 8` |
| q051 | multi_hop | `TA = –40 to 125 °C`、`TA=85°C` |
| q056 | multi_hop | `ADC High Pass Filter` |
| q057 | multi_hop | `Default value: 00000000`、`System clock pulse cycle time`、`20 1000 ns` |
| q082 | table_timing | `internal feedback resistors`、`A1 and A2` |
| q087 | table_timing | `VOUT nominal` |

- 其中 **q051/q056/q057 的 gold quote 已在 H3 top-5 chunk 中**（离线用 `common.match_text` 核对 `gold_quotes` 覆盖为 2/2；`n1-gap-research.md` §0），失败在答案表述而非检索；其余 9 道为 simple/table_timing 在 H3 已有作答与有效引用。
- **q055、q060 不在目标集**：q055 的 `expected_keywords` 含问句未问的 `1.19V`/`MIC1P, MIC1N`（标注过收）且检索只命中 ES7210 p1/p5，q060 仅命中一跳（`full_hit@5=0`）且只答出一半；两者涉及标注/证据问题，不纳入目标题。q039/q043/q054 亦有标注或来源冲突（见 `n1-gap-research.md` §5），同样不在目标集，不据此调提示词。
- **预期机制与边界**：这条改动针对的是**答案表面形式**而非检索；对证据不在 top-5 的题（如 q052/q053/q058/q064–q070）与截断/模型调用失败（q059/q079/q085）不预期改善。按 `n1-gap-research.md` §1，保守预期 +3~8 题正确（上限 12 题），接受不确定性并用预注册阈值裁决。

## 2. 冻结信息与基线

### 2.1 冻结文件（当前 sha256，2026-12-20 用 `sha256sum` 现算）

当前代码状态：HEAD `4aa4d7d`（H2+H3 已提交；`ask.py` 为待按 §3 改动的版本）。

| 文件 | 当前 sha256 | 说明 |
|---|---|---|
| `real_datasheet_qa/questions.jsonl` | `ebe5011d10a2d113d89985171a1fca4269dc15467bc77a5488b087419ef15324` | 与 H1/H2/H3 相同，未改 |
| `real_datasheet_qa/eval.py` | `43e1085016ca5a7804095ec196532d8d145095716e77679da8f9ba20dd09025e` | 未改 |
| `real_datasheet_qa/ask.py` | `f363a5ee9c3177e46b9a86ca534c3c64482b4d16dea954ee89f36a6775186066` | 本轮待改文件；此哈希为改动前值，改动后新哈希记录于 §7 |
| `real_datasheet_qa/common.py` | `2a5283d0701925f6baf8582f775142b9b7d9723d8fecdfd55879108cd7f70db6` | H2 改动已保留 |
| `real_datasheet_qa/retriever.py` | `7d45e9290a34d3d8079e0d5c40ef9ec47725db974499d88dfde466f66acb3068` | H3 改动已保留 |
| `real_datasheet_qa/report.md` | `5fee6f8b237150bfee4470b09ae554645319e563b20e1930c6ebeeb73f9a3a05` | 原始基线报告，未改 |
| `real_datasheet_qa/manifest.json` | `950592ef629cc4e78aef5475e21bd27816578cb6da4a869889fa0cf1f06abba6` | 实体路由元数据来源，未改 |

**冻结声明**：

- 执行前复核上表七个 sha256 与当前文件一致；若 `questions.jsonl`、`eval.py`、`common.py`、`retriever.py`、`manifest.json` 任一不一致，停止并报告。`ask.py` 只允许按 §3 改动一处，其余文件必须保持上表哈希。
- 不改 `questions.jsonl`、`eval.py`、`common.py`、`retriever.py`、`manifest.json`、索引、模型/温度/top-k、`SYSTEM_PROMPT`、JSON schema 第 4 条、`max_tokens=3000`、`verify_citations`、拒答降级逻辑。
- 基线产品与 H2/H3 实验目录（`real_datasheet_qa/eval_results.jsonl`、`eval_summary.json`、`report.md`、`experiments/h2_unicode/`、`experiments/h3_entity_routing/`）不得覆盖。

### 2.2 H3 基线数字（当前代码/默认流程，来源：`experiments/h3_entity_routing/eval_results.jsonl` 与 §7 报告）

- 运行信息：120 题（50 simple / 20 multi_hop / 20 table_timing / 30 unanswerable）；模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`；top-k=5；temperature=0.0；30 文档 / 2527 页 / 5940 chunks；墙钟 400.7 s（外部 402 s）；prompt/completion tokens 198,099/48,880；成本 **$0.05904**。
- 端点与错误：
  - 可答题答案准确率 **53/90（58.9%）**；过度拒答 **17/90（18.9%）**；不可答拒答 **30/30（100%）**；
  - 引用有效 **95/96（98.96%）**（被拒 1 条：q063 S1）；解析失败 **1/120（0.83%，q059，`invalid_json: Unterminated string`）**；模型调用失败 **2/120（1.67%，q079/q085，HTTP 502 空回复）**；解析失败+模型调用失败合计 **3/120（2.5%）**；
  - 平均延迟 **3022.6 ms**（中位 2254.6、P95 8629.8 ms；平均检索延迟 2.83 ms）。
- 分类型：simple **37/50**（74.0%，过度拒答 4/50）；multi_hop **2/20**（10.0%，过度拒答 11/20，解析失败 1）；table_timing **14/20**（70.0%，过度拒答 2/20，模型错误 2）；unanswerable **30/30 拒答**。
- 检索（90 道可答题，确定性，与 H3 一致才可使用当前代码基线）：all **hit@5 0.889（0.8889）/ full_hit@5 0.778（0.7778）/ chunk_recall@5 0.833（0.8333）/ doc_recall@5 1.000**；分类型：simple hit@5 0.88 / full_hit@5 0.88 / chunk_recall@5 0.88；multi_hop hit@5 0.90 / full_hit@5 0.40 / chunk_recall@5 0.65；table_timing hit@5 0.90 / full_hit@5 0.90 / chunk_recall@5 0.90。
- **目标题基线**：12 道目标题全部 `correct=false`、`refused=false`、`kw_ok=false`（0/12）。

## 3. 改动（单变量：只改 `ask.py::build_messages` 的 user 提示词）

### 3.1 范围

只改 `real_datasheet_qa/ask.py::build_messages` 中的 `user = (...)` 字符串：保留原有第 1–4 条文本与 JSON 示例不变（只在第 4 条末尾补一个 `\n` 以便追加），在其后追加第 5–9 条。`SYSTEM_PROMPT`、messages 结构、`sources`、`parse_json_payload`、`verify_citations`、`answer_question` 其他部分、`max_tokens=3000`、拒答降级逻辑、检索（`retriever.py`）、评分（`eval.py`）、题库与索引均不动；不新增/修改测试（现有测试须通过）。

### 3.2 必须逐字写入的完整提示词文本

执行会话须把 `build_messages` 的 `user = (...)` 赋值**逐字**替换为下面代码块（除 `{question}`、`{context}` 两个 f-string 变量外不得改字；不得换行重排或增删标点）：

```python
    user = (
        "请仅依据下面检索到的数据手册片段回答问题。\n\n"
        f"问题：{question}\n\n"
        f"检索片段：\n{context}\n\n"
        "输出要求：\n"
        "1. 只使用片段中的信息作答。若片段不足以回答问题，设置 sufficient=false，"
        "answer 说明无法回答，citations 为空数组。\n"
        "2. 每个引用必须给出 source_id 和 quote。quote 必须是该片段原文中逐字连续的子串，"
        "不要改写、不要使用省略号、不要翻译、不要加引号；长度 10~200 字符，"
        "只摘录支撑答案的最短关键句。\n"
        "3. 答案中提到的每个关键数值都应能在所给 quote 中找到。\n"
        "4. 只输出一个 JSON 对象，不要 markdown 代码块，格式："
        '{"answer": string, "sufficient": boolean, '
        '"citations": [{"source_id": "S1", "quote": string}], "missing": [string]}\n'
        "5. 如果问题包含多个小问，请按问题中出现的顺序逐项作答，每个小问给出明确结论，"
        "不要只回答其中一部分。\n"
        "6. 回答时必须保留所引片段中的英文原术语、参数名/标签、表头/行名以及数值、单位和符号的原始写法："
        "不要把原文英文术语替换成中文转述，不要改写数值、单位或符号；"
        "若片段以表格形式列出多个取值，请按原文顺序与原文格式列出。\n"
        "7. 若答案涉及公式或计算，请先写出片段给出的中间量或原文依据，再给出最终结果；"
        "中间量与结果都应能在所给 quote 中找到。\n"
        "8. 保持 answer 简洁，只写回答问题所需的内容，避免冗长复述或无关展开，以免输出过长被截断。\n"
        "9. 以上格式要求不改变拒答规则：若片段不足以回答问题，仍须设置 sufficient=false，"
        "answer 说明无法回答，citations 为空数组；不得为满足格式而猜测或补全片段中没有的信息。"
    )
```

**逐字性要求**：第 1–4 条（含 `1.`/`2.`/`3.`/`4.` 的原文与 JSON 示例）保持原样，仅第 4 条字符串末尾新增 `\n`；第 5–9 条为新追加的完整文本。提示词中**不得出现任何题号（如 q007）、`expected_keywords` 字符串、具体器件型号或答案词**；不得按题号/题型分支；`build_messages` 的返回结构与 `sources` 不变。

### 3.3 取舍说明（为何这样写、为何不更激进）

- **不写“证据不足也要回答”或“尽量多写”**：H3 已有 17 道过度拒答且主要因证据缺失，放松拒答会威胁 30/30 不可答护栏；第 9 条反而重申原拒答规则。
- **保留原文英文术语/标签/单位，但不要求整段照抄表格或追加长引文**：第 6 条只要求保留所引片段中的术语、标签、表头/行名、数值/单位/符号与表格多值的原文顺序/格式；第 8 条明确简洁，避免输出变长触发 3000 token 截断/空回复（H3 已有 q059 截断、q079/q085 空回复）。
- **不把 `expected_keywords` 或任何题号/器件词写进提示词**：避免把 12 道目标题硬编码成提示；第 5–9 条是通用指令，对所有题（含不可答题）一致生效。
- **不改引用校验与 JSON schema**：第 2 条引用规则保持原样，引用仍须逐字子串并通过 `verify_citations`；JSON 格式不变，避免解析层混淆。
- **未加“先输出推理再输出 JSON”**：避免额外 token 消耗和解析失败；仍按原第 4 条只输出一个 JSON 对象。

## 4. 阈值、成功判据与停止规则

### 4.1 主指标（全量 120 题，须同时满足）

| 主指标 | 阈值 | H3 基线 | 依据 |
|---|---|---|---|
| 可答题答案准确率 | **≥ 57/90（63.3%）** | 53/90（58.9%） | 较 H3 +4 题；12 道目标题若至少 4 道转化即可达到，给格式指令留现实空间 |
| 目标题（12 道）转正确数 | **≥ 4/12** | 0/12 | 直接检验机制是否生效；目标题列表见 §1，不改题、不改关键词 |

### 4.2 护栏（须同时满足）

| 护栏 | 阈值 | H3 基线 | 说明 |
|---|---|---|---|
| 不可答拒答准确率 | **30/30** | 30/30 | 格式要求不得诱发对不可答题作答 |
| 过度拒答率（可答题） | **≤ 17/90** | 17/90 | 不得因格式要求恶化拒答 |
| 引用有效率 | **≥ 98.0%** 且**被拒引用 ≤ 1** | 95/96（98.96%），被拒 1 | 不改引用规则；不允许系统性引用失效 |
| 解析失败 + 模型调用失败 | **≤ 3/120** 且模型调用失败率 **≤ 5%（≤ 6/120）** | 1 + 2 = 3/120；2/120（1.67%） | 防止提示词加长导致截断/空回复增多 |
| 分类型准确率下界 | simple **≥ 37/50**；multi_hop **≥ 2/20**；table_timing **≥ 14/20** | 37/50、2/20、14/20 | 不得牺牲任一类型 |
| 检索指标（确定性） | **与 H3 完全一致**：all hit@5 0.889、full_hit@5 0.778、chunk_recall@5 0.833、doc_recall@5 1.000 | 同左 | 检索未改动，必须逐项复现；不一致即实现/运行异常 |
| 总成本 | **≤ $0.080** | $0.05904 | 约 1.35× H3；提示词略长带来的 prompt token 增幅有限 |
| 平均延迟 | **≤ 3778 ms（1.25× H3 的 3022.6 ms）** | 3022.6 ms | 提示词更长可能略增 completion token 与网关抖动；25% 余量兼顾稳定性，超过视为护栏失败并记录 |

- **次要指标（记录，不单独判成败）**：中位/P95 延迟、平均检索延迟、prompt/completion tokens、逐题 `missing_keywords`、被拒引用详情、失败题号与新出现的退化题号。

### 4.3 停止规则

1. **静态检查失败即停止**（见 §5.1：sha256 不一致、diff 超出 `ask.py::build_messages`、提示词与 §3 文本不一致或含题号/期望关键词、`pytest` 失败、检索指标与 H3 不一致的抽检失败）；不得继续调用 LLM。
2. **全量未达主指标或任一护栏未过**：如实记录为 H5 未通过/部分通过（按主指标与护栏分别列明），**不调提示词、不改评分、不复跑**；不得在同轮修改阈值或 §3 文本后重试。
3. **运行无效**：若模型调用失败率 > 5%（> 6/120）、进程中断或网关异常导致运行不完整，则本次运行无效，允许按**完全相同配置**重跑一次；再次失败则停止并记录无效运行。
4. **不做 40 题切片门禁**：全量 120 题本身约 $0.06、5–7 分钟（H3 墙钟 400.7 s），直接全量更干净，也避免先看子集再决定是否继续带来的子集选择/适应偏差；因此只做静态检查后直接全量。
5. 不得基于中途进度提前停止，也不得用 `--limit` 的部分结果替代全量结论；不新增/修改 `eval.py` 或任何评分脚本。

## 5. 评测协议与结果回写

### 5.1 静态检查（零 LLM 调用，全部通过才进入全量）

1. 复核 §2.1 七个冻结文件 sha256；`questions.jsonl`、`eval.py`、`common.py`、`retriever.py`、`manifest.json`、`report.md` 必须与 §2.1 一致。
2. 检查 `git diff -- real_datasheet_qa/ask.py`（或等价文件对比）：改动仅限 `build_messages` 的 `user` 提示词；`SYSTEM_PROMPT`、JSON 第 4 条示例、`parse_json_payload`、`verify_citations`、`answer_question` 及其他文件无改动；无误加的测试/脚本/产物。
3. 逐字核对：实际 `build_messages` 构造出的提示词模板与 §3.2 代码块逐字符一致（可用只读小脚本比对；差异必须为 0）；确认提示词中无题号（`q\d+`）、`expected_keywords` 字符串或具体器件型号。
4. 运行 `python -m pytest -q`，要求通过（允许与基线相同的既有 skip）。
5. 检索确定性抽检（不调 LLM）：用 `DatasheetRetriever` 与 `eval.retrieval_metrics` 复核 90 道可答题检索指标，与 H3 完全一致（all hit@5 0.8889、full_hit@5 0.7778、chunk_recall@5 0.8333、doc_recall@5 1.0000）；不一致则停止。

### 5.2 单次真实全量 120 题

- 行使同一默认模型/配置（与 H3 相同：`maas-api-antdigital/deepseek-v4.1-flash-1214`、temperature=0.0、top-k=5、同一索引），命令：

```bash
python -u real_datasheet_qa/eval.py \
  --results real_datasheet_qa/experiments/h5_grounded_format/eval_results.jsonl \
  --summary real_datasheet_qa/experiments/h5_grounded_format/eval_summary.json \
  --report  real_datasheet_qa/experiments/h5_grounded_format/report.md \
  > real_datasheet_qa/experiments/h5_grounded_format/run.log 2>&1
```

- 新目录 `real_datasheet_qa/experiments/h5_grounded_format/` 仅由执行会话创建并写入；**不覆盖** `real_datasheet_qa/report.md`、`real_datasheet_qa/eval_results.jsonl`、`real_datasheet_qa/eval_summary.json` 或 H2/H3 目录。
- 成本估计≈ $0.06（H3 $0.05904，上限 $0.080）；墙钟约 5–7 分钟（H3 400.7 s）；调用次数不变（120 次）。
- 运行前记录命令、`ask.py` 改动后 sha256、diff；运行后记录成本、墙钟、模型调用失败数/解析失败数、逐题结果路径，并把结果按 §4 判定写入 §7（无论成功/部分/失败）。

## 6. 执行声明

- 本文件由文献调研会话于 2026-12-20 写定；写定后不得修改 §1–§6 的假设、阈值、提示词文本、评测协议与口径，只允许在 §7 追加结果。
- 实验由后续独立会话执行；执行前完成 §5.1 静态检查，执行后如实记录成功/失败/无效运行，不改题库/评分/检索，不基于结果调提示词。
- 除 `real_datasheet_qa/ask.py::build_messages` 的 user 提示词与 `real_datasheet_qa/experiments/h5_grounded_format/` 产物、本文件 §7 外，不修改其他代码或文档；不做 git 写操作。

## 7. 结果

> 执行日期：2026-12-20（UTC 运行区间 2026-12-20T07:07:53+00:00 → 07:15:11+00:00）。执行会话按 §3–§5 完成静态检查后，单次全量 120/120 题（退出码 0，118/120 题正常返回、无中断）。运行有效：模型调用失败率 4/120（3.33%）≤ 5%，未触发 §4.3.3 重跑条件。产物目录：`real_datasheet_qa/experiments/h5_grounded_format/`（`eval_results.jsonl`、`eval_summary.json`、`report.md`、`run.log`、`README.md`）。

### 7.1 静态检查（§5.1，零 LLM 调用，全部通过）

1. **冻结文件 sha256 复核**：`questions.jsonl`（`ebe5011d…`）、`eval.py`（`43e10850…`）、`common.py`（`2a5283d0…`）、`retriever.py`（`7d45e929…`）、`report.md`（`5fee6f8b…`）、`manifest.json`（`950592ef…`）、`ask.py` 改动前（`f363a5ee9c3177e46b9a86ca534c3c64482b4d16dea954ee89f36a6775186066`）均与 §2.1 一致。
2. **改动范围**：`git diff -- real_datasheet_qa/ask.py` 为 +11/−1，仅 `build_messages` 内 `user = (...)`：第 4 条字符串末尾补 `\n` 并追加第 5–9 条；`SYSTEM_PROMPT`、JSON schema、`parse_json_payload`、`verify_citations`、`answer_question` 其余部分、`max_tokens=3000` 与拒答逻辑均未改；无其他文件改动、无新增测试/脚本。
3. **提示词逐字符比对**：直接从本文件 §3.2 代码块（dedent 后）exec 生成期望 user 文本（`question="Q"`、`context=""`），与 `build_messages("Q", [])` 的 `messages[1]["content"]` 比较：两者长度均 787 字符，**差异 0**。提示词中无 `q\d+` 题号、无 `expected_keywords` 字面量、无器件型号（对 `questions.jsonl` 关键词与 `manifest.json` 标识符逐一扫描，仅原第 2 条自带的数字 `200` 与条款编号 `6` 作为普通子串命中，属 §3.2 原文）。
4. **pytest**：`python -m pytest -q` → **419 passed, 1 skipped, 0 failed**（7.71 s；skip 为既有 fastapi 缺失）。
5. **检索确定性抽检**（90 道可答题，`DatasheetRetriever` + `eval.retrieval_metrics`，零 LLM）：all hit@5 **0.8889**、full_hit@5 **0.7778**、chunk_recall@5 **0.8333**、doc_recall@5 **1.0000**；simple 0.88/0.88/0.88、multi_hop 0.90/0.40/0.65、table_timing 0.90/0.90/0.90。与 §2.2（H3）完全一致。

**`ask.py` sha256**：改动前 `f363a5ee9c3177e46b9a86ca534c3c64482b4d16dea954ee89f36a6775186066` → 改动后 **`61531b4220a79f537c3ea4a2d970007f25d5e406de33486404a513df11aabd01`**。

### 7.2 全量结果与 H3 基线对比

| 指标 | H3 基线 | H5 结果 | 变化 |
|---|---|---|---|
| 可答题答案准确率 | 53/90（58.9%） | **58/90（64.4%）** | +5 题 |
| 不可答拒答 | 30/30 | 30/30 | 0 |
| 过度拒答（可答题） | 17/90 | 17/90 | 0（组成变化：新增 q043/q079/q090，移出 q046/q053/q065） |
| 引用有效 / 被拒 | 95/96（98.96%），被拒 1 | 91/92（98.91%），被拒 1（q063 S1） | 被拒数不变 |
| 解析失败 | 1/120（q059） | 1/120（q060） | 题号变化 |
| 模型调用失败 | 2/120（q079/q085，1.67%） | 4/120（q053/q059/q065/q085，3.33%） | +2 |
| 解析失败 + 模型调用失败 | 3/120 | 5/120 | +2 |
| simple | 37/50 | 42/50 | +5 |
| multi_hop | 2/20 | 2/20 | 0 |
| table_timing | 14/20 | 14/20 | 0 |
| 目标题（12 道）转正确 | 0/12 | **6/12** | +6 |
| 总成本 | $0.05904 | $0.06404 | +$0.005 |
| 墙钟 | 400.7 s | 438.5 s | +37.8 s |
| 平均延迟 | 3022.6 ms | 3087.6 ms | +65.0 ms |
| 中位 / P95 延迟 | 2254.6 / 8629.8 ms | 2014.5 / 9658.1 ms | — |
| 平均检索延迟 | 2.83 ms | 2.80 ms | — |
| tokens（prompt / completion） | 198,099 / 48,880 | 218,935 / 51,996 | +20,836 / +3,116 |

### 7.3 逐项阈值判定（§4）

| 类别 | 指标 | 阈值 | H5 | 判定 |
|---|---|---|---|---|
| 主指标 | 可答题准确率 | ≥ 57/90（63.3%） | 58/90（64.4%） | **达标** |
| 主指标 | 目标题转正确 | ≥ 4/12 | 6/12 | **达标** |
| 护栏 | 不可答拒答 | 30/30 | 30/30 | 达标 |
| 护栏 | 过度拒答 | ≤ 17/90 | 17/90 | 达标（恰好等于阈值） |
| 护栏 | 引用有效率 / 被拒引用 | ≥ 98.0% 且 ≤ 1 | 91/92 = 98.91%，被拒 1 | 达标 |
| 护栏 | 解析失败 + 模型调用失败 | ≤ 3/120 且模型失败率 ≤ 5% | 1 + 4 = **5/120**；模型失败 4/120 = 3.33% | **未达标**（合计 5 > 3；模型失败率子条件达标） |
| 护栏 | simple | ≥ 37/50 | 42/50 | 达标 |
| 护栏 | multi_hop | ≥ 2/20 | 2/20 | 达标（恰好等于下界） |
| 护栏 | table_timing | ≥ 14/20 | 14/20 | 达标（恰好等于下界） |
| 护栏 | 检索指标（all，确定性） | 与 H3 完全一致 | hit@5 0.8889 / full_hit@5 0.7778 / chunk_recall@5 0.8333 / doc_recall@5 1.0000 | 达标 |
| 护栏 | 总成本 | ≤ $0.080 | $0.06404 | 达标 |
| 护栏 | 平均延迟 | ≤ 3778 ms | 3087.6 ms | 达标 |

**结论（按 §4.3.2）**：**H5 未通过（部分通过）** —— 主指标 2/2 达标（准确率 58/90、目标题 6/12），格式相关护栏（拒答、引用、分类型准确率、检索、成本、延迟）全部达标；**护栏「解析失败 + 模型调用失败 ≤ 3/120」未达标**（5/120，其中模型调用失败 4/120 本身 ≤ 5%）。运行有效，不重跑、不改提示词。

### 7.4 12 道目标题逐题对比（H3 → H5）

| 题号 | 类型 | H3 correct / refused / kw_ok / missing / 引用 | H5 correct / refused / kw_ok / missing / 引用 | 转化 |
|---|---|---|---|---|
| q007 | simple | false / false / false / `almost 11 minutes` / 3/3 | true / false / true / — / 1/1 | ✅ |
| q009 | simple | false / false / false / `2K byte` / 2/2 | true / false / true / — / 2/2 | ✅ |
| q013 | simple | false / false / false / `1.02W` / 1/1 | true / false / true / — / 1/1 | ✅ |
| q015 | simple | false / false / false / `RPROG=10K` / 1/1 | true / false / true / — / 1/1 | ✅ |
| q023 | simple | false / false / false / `3-wire I2S` / 1/1 | false / false / false / `3-wire I2S` / 2/2 | ✗ |
| q038 | simple | false / false / false / `6 bytes`、`1 byte` / 1/1 | true / false / true / — / 1/1 | ✅ |
| q040 | simple | false / false / false / `1 2 4 8` / 1/1 | false / false / false / `1 2 4 8` / 1/1 | ✗ |
| q051 | multi_hop | false / false / false / `TA = –40 to 125 °C`、`TA=85°C` / 2/2 | false / false / false / `TA = –40 to 125 °C`、`TA=85°C` / 2/2 | ✗ |
| q056 | multi_hop | false / false / false / `ADC High Pass Filter` / 2/2 | false / false / false / `ADC High Pass Filter` / 2/2 | ✗ |
| q057 | multi_hop | false / false / false / `Default value: 00000000`、`System clock pulse cycle time`、`20 1000 ns` / 2/2 | false / false / false / `MAG_OFFY_[7:0]`、`Default value: 00000000`、`20 1000 ns` / 2/2 | ✗ |
| q082 | table_timing | false / false / false / `internal feedback resistors`、`A1 and A2` / 1/1 | true / false / true / — / 1/1 | ✅ |
| q087 | table_timing | false / false / false / `VOUT nominal` / 1/1 | false / false / false / `VOUT nominal` / 1/1 | ✗ |

转化题号（6/12）：**q007、q009、q013、q015、q038、q082**。未转化 6 道：q023、q040、q051、q056、q057、q087（均为答案已给出且引用有效、仍缺字面关键词）。q057 命中集合有变化（H3 缺 `System clock pulse cycle time` 而命中 `MAG_OFFY_[7:0]`，H5 反之）。

### 7.5 新出现退化题号、错误题号与异常说明

- **新退化题号（H3 `correct=true` → H5 `correct=false`）**：
  - `q016`（simple）：H3 正确 → H5 已作答、引用有效（1/1），缺关键词 `L 2.2 µH`（`kw_ok=false`）。
  - `q090`（table_timing）：H3 正确 → H5 过度拒答（`refused=true`，`kw_ok=true`，无引用）。
- **非目标题改善**：`q046`（simple）：H3 过度拒答 → H5 正确。
- **解析失败题号**：`q060`（multi_hop，1/120）。
- **模型调用失败题号**：`q053`（multi_hop）、`q059`（multi_hop）、`q065`（multi_hop）、`q085`（table_timing），合计 4/120（3.33%）。
- **被拒引用**：1 条，`q063` S1（与 H3 相同）。
- **异常说明**：
  - 错误题号相对 H3 有明显迁移：q059 由解析失败变为模型调用失败；q079 由模型调用失败变为过度拒答；q053/q065 由过度拒答变为模型调用失败；q060 由正常作答变为解析失败；q085 两轮均为模型调用失败。multi_hop 的模型调用失败由 0 增至 3（q053/q059/q065），是把「解析失败 + 模型调用失败」合计推到 5/120、超过护栏 ≤3/120 的直接原因；提示词变长（prompt tokens +10.5%）与网关抖动/输出截断的具体占比无法从现有记录区分。
  - 12 道目标题中 6 道转化，simple 准确率 +5（37→42/50），目标题转化是准确率提升的主要来源；multi_hop 与 table_timing 准确率与 H3 持平，但它们各自的过度拒答率分别由 11/20→9/20 与 2/20→4/20（multi_hop 减少的 2 道过度拒答转为模型调用失败）。
  - 按 §4.3.2：本轮不调提示词、不改评分、不复跑；`ask.py` 的 §3 改动保留在工作区待编排者验收。
