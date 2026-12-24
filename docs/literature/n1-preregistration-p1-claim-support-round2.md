# N1-P1 预注册（round 2）：Claim 支持校验 checker v2 + 拒答策略复核（新系统快照） 

- 写定日期：2026-12-24
- 状态：**§1–§6 在 round 2 评估运行之前写定**；§7 结果运行后追加，不改 §1–§6。
- 前序：`docs/literature/n1-preregistration-p1-claim-support.md`（round 1，H6 快照：仅 `audit_only` 通过）；`docs/literature/n1-failure-attribution-p1p2.md` §3（归因）。
- 范围：只改 `real_datasheet_qa/support_check.py`（确定性 checker 归一规则）并离线重算策略指标；不改 `ask.py` / `eval.py` / 题库 / 检索默认 / 任何 H6 冻结产物；不读 PDF、不读/打印 `.env`；不自动启用拒答。

## 0. 披露（非盲、快照变更与限制）

- **非盲**：本文件写定前已看过 round 1 的 H6 结果，以及新快照 `experiments/p1_multihop_round2_full/eval_results.jsonl` 的汇总（可答 64/90=71.1%、过度拒答 14/90=15.6%、不可答拒答 30/30、引用 107/107、解析失败 1/120）。
- **快照变更**：primary 评估数据从 H6 快照换为 **2026-12-24 新全量快照**（round 2 多跳检索 + 当前网关模型 `group/claude-chain`）。同一 120 题、同一索引；**不是独立留出集**；H6 原模型 `maas-api-antdigital/deepseek-v4.1-flash-1214` 已不在网关可用列表中。H6 冻结结果仅作 secondary 对照，不改写其数字。
- **门禁是绝对阈值**：沿用 round 1 的 G1 ≤19/90（21.1%）、G2 ≥62/90（68.9%）、G3 30/30。新快照基线本身已高于 G2 阈值（64/90）且低于 G1 阈值（14/90），因此“策略通过门禁”**不等于**该策略相对新基线无退化；策略新增的拒答数、正确数变化必须如实报告，不据此自动启用自动拒答。
- **Checker 不读金标**：支持校验只消费结果 dict 的 `question` / `answer` / `citations` / `rejected_citations` / `hits`；策略模拟才用 `should_refuse` / `kw_ok` / `citation_valid_count` 重算指标（与 round 1 相同）。

## 1. 冻结对象（写定时刻 sha256）

| 文件 | sha256 |
|---|---|
| `real_datasheet_qa/questions.jsonl` | `ebe5011d10a2d113d89985171a1fca4269dc15467bc77a5488b087419ef15324` |
| `real_datasheet_qa/eval.py` | `43e1085016ca5a7804095ec196532d8d145095716e77679da8f9ba20dd09025e` |
| `real_datasheet_qa/ask.py` | `7f85df275f7c8a8dd2d66b9653a854280c7817ec5424643cf9385b1aa66626ef` |
| `real_datasheet_qa/common.py` | `2a5283d0701925f6baf8582f775142b9b7d9723d8fecdfd55879108cd7f70db6` |
| `real_datasheet_qa/retriever.py` | `be062c3b0421408e8b14aff016f5617757e448f81e5ed381a65a09d039783c46` |
| `real_datasheet_qa/support_check.py`（checker v2） | `742dd3514d8f387bcb41e2cde32510353a11c7cf90c301b17ad5c97da74bc909` |
| `real_datasheet_qa/experiments/h6_max_tokens/eval_results.jsonl`（round 1 快照） | `91a79ce337becf00fe512067dbe6218f7ca59f270d02822a6b2c4581012e69af` |
| `real_datasheet_qa/experiments/p1_multihop_round2_full/eval_results.jsonl`（primary 快照） | `c6416f0786ac184c083eaaaa84adc8dc74835771a8f726a66195c7ea12d4e66b` |

## 2. Round 1 失败归因（摘要）

- H6 5 条 unsupported：q007#2、q033#0、q035#1（`missing_required_anchors`，引文外推导/细节，答案在 H6 判对）与 q054#1、q063#0（`rejected_citation_dominant`）；反向漏检 q043、q060。
- H6 门禁 G1/G2 阈值都恰好等于基线，**零余量**：任何新增拒答都破 G1/G2；只有 `audit_only` 通过。

## 3. Round 2 变更（checker v2，仅归一化修复）

1. **通用大写词不计为标识符**：`_IDENT_STOP` 增加 CLOCK、TIME、DATA、MODE、TEST、RATE、TYPE、UNIT、VALUE、PAGE、TABLE、NOTE、SYSTEM、TIMING、PERIOD、CYCLE、OUTPUT、INPUT、POWER、SIGNAL（普通英文/工程词，非区分性型号/引脚标识符）。
2. **斜杠成对标识符**：`_anchor_matches` 对含 `/` 的 identifier 锚点（如 `MIC1P/MIC1N`）按 `/` 拆分，要求每段都在合法引文 norm 中以标识符边界出现（对应引文以逗号/空白并列的常见写法 `mic1p, mic1n`）。
3. `CHECKER_VERSION = "p1-claim-support-v2"`；策略定义、门禁与重算口径与 round 1 完全一致（`audit_only`、`strict_any_unsupported`、`strict_any_non_supported`、`all_claims_unsupported`；G1 ≤19/90、G2 ≥62/90、G3 30/30）。

## 4. 假设

- **H1**：两条归一化修复消除了 round 1 已知的假阳性类型（引文列表用逗号而答案用斜杠成对写法；表格标题/测试名中的普通大写词），不改变 H6 快照上的 unsupported 集合（5 条）。
- **H2**：在新快照上，`strict_any_unsupported` 与/或 `all_claims_unsupported` 至少一个策略同时满足 G1–G3；`strict_any_non_supported` 可不过。
- **H3**：不宣称泛化；结果只说明 checker v2 + 固定历史阈值的关系。

## 5. 评估协议与门禁（只跑一次）

- 输入：primary `experiments/p1_multihop_round2_full/eval_results.jsonl`（120 题）；secondary `experiments/h6_max_tokens/eval_results.jsonl`（仅对照）。
- 流程：`support_check.evaluate_answer` 逐题 → `simulate_policy` 四策略 → 按 round 1 公式重算指标（仅改 `refused` 及派生字段）。
- 每策略判定：G1 过度拒答 ≤19/90、G2 可答准确率 ≥62/90（=68.9%）、G3 不可答拒答 30/30；三项全过为通过。
- 成功判据：primary 快照上至少一个**新增拒答**策略（`strict_any_unsupported` / `strict_any_non_supported` / `all_claims_unsupported` 之一）同时过三关；`audit_only` 作为对照必然过。
- 停止规则：一次运行；看到结果后不追加 checker 规则或策略变体（如要再改，另写新预注册）。
- 产物：`real_datasheet_qa/experiments/p1_claim_support_round2/`：`evaluate_r2.py`、`eval_results_auto.jsonl`、`summary.json`、`report.md`、`run.log`。

## 6. 限制

- 非盲、同 120 题、不同模型快照（`group/claude-chain` vs H6 `deepseek`）；绝对阈值沿用 H6 值；无人工金标、无独立留出集；不得据此把自动拒答设为默认。

## 7. 结果（2026-12-24，运行后追加；§1–§6 不变）

- 预注册 §1–§6 sha256（追加前）：`06d25127d78cd9e0a28726b7734b103133fa560f57a2d9ac0b9958fbeae3792e`；运行产物：`real_datasheet_qa/experiments/p1_claim_support_round2/`（`eval_results_auto.jsonl`、`summary.json`、`report.md`、`run.log`、`evaluate_r2.py`）；无 LLM 调用。
- Primary 新快照基线：可答正确 64/90（71.1%）、过度拒答 14/90（15.6%）、不可答拒答 30/30、引用 107/107。
- Checker v2 结果：claims 194；supported 101 / no_evidence 89 / unsupported 4（q013#0 缺 TA,JA；q020#0 缺 SNR；q039#0 缺 PLL；q068#2 缺 RPROG,VCC,VBAT,VUVLO）；耗时 30.6 ms。对比 checker v1：q021（CLOCK）与 q055（MIC 成对斜杠）两条假阳性消除。
- 策略与门禁（primary 快照）：

| 策略 | 可答正确 | 准确率 | 过度拒答 | 不可答拒答 | G1 | G2 | G3 | 总判定 |
|---|---|---|---|---|---|---|---|---|
| `audit_only` | 64 | 71.1% | 14 | 30 | ✅ | ✅ | ✅ | 通过 |
| `strict_any_unsupported` | 62 | 68.9% | 18 | 30 | ✅ | ✅ | ✅ | 通过 |
| `strict_any_non_supported` | 61 | 67.8% | 19 | 30 | ✅ | ❌ | ✅ | 未通过 |
| `all_claims_unsupported` | 63 | 70.0% | 16 | 30 | ✅ | ✅ | ✅ | 通过 |

- 新增拒答题：`strict_any_unsupported` q013,q020,q039,q065；`strict_any_non_supported` q013,q020,q039,q046,q065；`all_claims_unsupported` q020,q039。
- **门禁通过的新增拒答策略**：`strict_any_unsupported`（62/90、18/90、30/30）与 `all_claims_unsupported`（63/90、16/90、30/30）；`strict_any_non_supported` 未过（准确率 61<62）；`audit_only` 对照通过。按 §5 成功判据：**通过**。
- H6 快照对照（checker v2，不参与本轮门禁）：unsupported 仍为 5 条；`audit_only` 通过，`strict_any_unsupported` 58/24 未通过、`strict_any_non_supported` 58/25 未通过、`all_claims_unsupported` 61/20 未通过（H6 门禁结论不变）。
- **限制（必须与结论同读）**：新快照与 H6 不同模型（`group/claude-chain` vs `deepseek-v4.1-flash`）；门禁是 H6 时代的绝对阈值，新基线本身已高于阈值（64/90、14/90）；通过门禁的两个策略相对新基线分别下降 2/1 个正确、增加 4/2 个过度拒答——属于在“历史阈值”下通过、在新基线下退化。**不据此启用自动拒答**，默认行为不变；仍需人工金标与独立留出集。
