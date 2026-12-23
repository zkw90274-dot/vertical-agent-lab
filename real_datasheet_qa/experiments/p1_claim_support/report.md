# N1-P1 claim 级支持校验 + 拒答校准：离线评估报告

> 本报告由 `real_datasheet_qa/experiments/p1_claim_support/evaluate_p1.py` 在冻结的 H6 120 题结果上离线生成。**不是新的 H6 成绩**，不改 `ask.py` / `eval.py` 默认行为，不改任何既有产物。
> 预注册：`docs/literature/n1-preregistration-p1-claim-support.md`；checker：`p1-claim-support-v1`。

## 1. 基线与范围

- H6 基线：可答准确率 62/90（68.9%）、过度拒答 19/90（21.1%）、不可答拒答 30/30（100.0%）、有效引用 93/95。
- 本任务只做 claim 级支持校验与拒答策略离线模拟；不改默认行为、不做 git 写、不读 PDF、不声称人工金标。

## 2. 确定性 checker 运行情况

- 处理 120 题结果，总耗时 29.4 ms，每题均值 0.245 ms，P95 0.648 ms（本地 CPU、纯函数）。
- 共切分 181 条 claims；全部 120 题中 supported=89 / unsupported=5 / no_evidence=87。
- 非拒答可答作答中的 unsupported claims：`q007#2`（missing_required_anchors，缺 10）；`q033#0`（missing_required_anchors，缺 MCS0-7, 802.11, 20, 40）；`q035#1`（missing_required_anchors，缺 10）；`q054#1`（rejected_citation_dominant）；`q063#0`（rejected_citation_dominant，缺 ±0.25）。

### 2.1 各群体 claim 状态（非拒答作答 vs 拒答文本）

| 群体 | claims | supported | unsupported | no_evidence | support_kind |
|---|---|---|---|---|---|
| answered_answerable | 93 | 88 (94.6%) | 5 (5.4%) | 0 (0.0%) | {"anchors": 86, "lexical": 2, "none": 5} |
| refused_answer_text | 88 | 1 (1.1%) | 0 (0.0%) | 87 (98.9%) | {"none": 87, "anchors": 1} |

### 2.2 按题型（非拒答作答中的可答题）

| 题型 | claims | supported | unsupported | no_evidence |
|---|---|---|---|---|
| simple | 60 | 57 (95.0%) | 3 (5.0%) | 0 (0.0%) |
| multi_hop | 18 | 16 (88.9%) | 2 (11.1%) | 0 (0.0%) |
| table_timing | 15 | 15 (100.0%) | 0 (0.0%) | 0 (0.0%) |

### 2.3 整体建议分布（120 题）

| 建议 | 全量 | 可答作答 | 可答已拒答（过度拒答） | 不可答拒答 |
|---|---|---|---|---|
| accepted | 65 | 65 | 0 | 0 |
| refused | 54 | 5 | 19 | 30 |
| flagged | 1 | 1 | 0 | 0 |

## 3. 拒答策略模拟与预注册门禁

门禁（预注册）：G1 过度拒答 ≤ 19/90（21.1%）、G2 可答准确率 ≥ 62/90（68.9%，H6 口径）、G3 不可答拒答 = 30/30。

| 策略 | 可答正确 | 准确率 | 过度拒答 | 过度拒答率 | 不可答拒答 | G1 | G2 | G3 | 总判定 |
|---|---|---|---|---|---|---|---|---|---|
| `audit_only`<br>仅审计（不新增拒答） | 62 | 68.9% | 19 | 21.1% | 30 | ✅ | ✅ | ✅ | 通过 |
| `strict_any_unsupported`<br>严格：任一 unsupported 即拒答 | 58 | 64.4% | 24 | 26.7% | 30 | ❌ | ❌ | ✅ | 未通过 |
| `strict_any_non_supported`<br>更严：非 accepted 即拒答 | 58 | 64.4% | 25 | 27.8% | 30 | ❌ | ❌ | ✅ | 未通过 |
| `all_claims_unsupported`<br>保守：全部 claim 均 unsupported 才拒答 | 61 | 67.8% | 20 | 22.2% | 30 | ❌ | ❌ | ✅ | 未通过 |

- `strict_any_unsupported` 新增拒答题：q007, q033, q035, q054, q063
- `strict_any_non_supported` 新增拒答题：q007, q033, q035, q054, q063, q085
- `all_claims_unsupported` 新增拒答题：q033

## 4. AI 辅助 claim 金标（**非人工**）

- 标注者：`ai-assisted (NOT human)`（LLM 代理在本会话按固定规则标注，**不是人工金标**，未做多人一致性）。
- 分层抽样 67 条 claims；确定性判定与 AI 标签一致 66/67 = 98.5% （Wilson 95% CI 92.0%–99.7%）；中/低置信度 AI 标签 1 条。
- AI 标签分布：{"supported": 52, "unsupported": 3, "no_evidence": 12}；自动状态分布（样本内）：{"supported": 53, "unsupported": 2, "no_evidence": 12}。

### 4.1 自动状态 × AI 标签 混淆矩阵

| auto \ AI | supported | unsupported | no_evidence |
|---|---|---|---|
| supported | 52 | 1 | 0 |
| unsupported | 0 | 2 | 0 |
| no_evidence | 0 | 0 | 12 |

| 分层 | n | 一致 | 一致率 | Wilson 95% | auto 分布 | AI 分布 |
|---|---|---|---|---|---|---|
| S-A_answered_answerable | 51 | 50/51 | 98.0% | 89.7%–99.7% | {"supported": 51, "unsupported": 0, "no_evidence": 0} | {"supported": 50, "unsupported": 1} |
| S-B_rejected_citation | 4 | 4/4 | 100.0% | 51.0%–100.0% | {"supported": 2, "unsupported": 2, "no_evidence": 0} | {"supported": 2, "unsupported": 2} |
| S-C_refused_over_refusal | 6 | 6/6 | 100.0% | 61.0%–100.0% | {"supported": 0, "unsupported": 0, "no_evidence": 6} | {"no_evidence": 6} |
| S-C_refused_unanswerable | 6 | 6/6 | 100.0% | 61.0%–100.0% | {"supported": 0, "unsupported": 0, "no_evidence": 6} | {"no_evidence": 6} |

### 4.2 各状态 precision / recall（以 AI 标签为参照，非人工金标）

| 状态 | AI 支持数 | precision | recall |
|---|---|---|---|
| supported | 52 | 98.1% | 100.0% |
| unsupported | 3 | 100.0% | 66.7% |
| no_evidence | 12 | 100.0% | 100.0% |

## 5. 可选 LLM 裁判（二级对照，不参与门禁）

- 模型：`group/claude-chain`；调用 67 次，失败/解析失败 1 次（q055#1）；延迟合计 223781.4 ms，均值 3340.0 ms，P95 4887.2 ms；tokens prompt=30072 / completion=8477；成本 未计算（无可用定价；`$0` 不得解读为免费）。
- 裁判 verdict 分布：{"supported": 49, "unsupported": 4, "no_evidence": 13}。
- 失败详情 `q055#1`：`API returned empty content: [{'index': 0, 'finish_reason': 'length', 'message': {'role': 'assistant', 'content': '', 'reasoning_content': 'We need answer strict JSON. Need assess claim only ES7210 4 paired differential a`（按预注册不调大预算/不重跑）。
- 与 AI 辅助金标一致 61/66 = 92.4%；与确定性 checker 一致 62/66 = 93.9%。

| AI \ judge | supported | unsupported | no_evidence |
|---|---|---|---|
| supported | 48 | 3 | 0 |
| unsupported | 1 | 1 | 1 |
| no_evidence | 0 | 0 | 12 |

与 AI 辅助金标的分歧（供人工复核）：

- `q001#0`：AI=`supported`，judge=`unsupported` — The quote shows ESR and 100 Ω, but does not establish that this is the Max value or from Table 54 HSE crystal requirements.
- `q039#0`：AI=`supported`，judge=`unsupported` — Quote confirms ±8% in RCOSC and ±1% in PLL mode, but does not ground the asserted causes (process, temperature, operating mode, design limitations).
- `q048#0`：AI=`supported`，judge=`unsupported` — The quote gives ZKA, conditions, and the values 0.15 and 0.5 Ω, but does not label 0.15 as Typ or 0.5 as Max.
- `q060#0`：AI=`unsupported`，judge=`supported` — E1 shows the 3092 G05 plot with IOUT = 1mA and INPUT-TO-OUTPUT VOLTAGE (V) ticked up to 40, grounding the claimed higher value.
- `q054#1`：AI=`unsupported`，judge=`no_evidence` — The only valid quote (E1) concerns ESP32-S3 BLE 2 Mbps RF power/gain step and is unrelated to the ES8316 I2C R/W bit; the ES8316 Table 1 quote (E2) is rejected and cannot be used.
- 披露：单次调用、无自一致投票、无人工校准；裁判模型（`group/claude-chain`）与 H6 答案模型（`maas-api-antdigital/deepseek-v4.1-flash-1214`）不同，同源自我偏好风险不适用；仍存在位置/冗长/跨语言/提示敏感与推理型模型 token 预算风险（本轮 1 次空回复），且每条 claim 1 次调用带来额外延迟与 token 成本；仅作诊断，不用于门禁。

## 6. 关键样例与能力边界

- **q054**（multi_hop，H6 refused=False，checker 建议=refused，H6 correct=False）：第二小问引用被拒；checker 将第 2 条 claim 标为 unsupported（被拒引文主导），整体建议 refused。
- **q063**（multi_hop，H6 refused=False，checker 建议=refused，H6 correct=True）：第一小问关键数值仅在被拒引文中；checker 标 unsupported，整体建议 refused；原 H6 判对。
- **q007**（simple，H6 refused=False，checker 建议=refused，H6 correct=True）：推导值 10 ms 未出现在任何有效引文中，被标 unsupported——确定性 checker 的已知假阴性类型。
- **q033**（simple，H6 refused=False，checker 建议=refused，H6 correct=True）：答案补充了未出现在引文（仅 'data rate up to 150 Mbps'）中的 802.11n/MCS0-7/20/40 MHz 细节，被标 unsupported——对“未引用细节”的合理严格判定。
- **q035**（simple，H6 refused=False，checker 建议=refused，H6 correct=True）：答案补充 10K 上拉电阻不在所引引文中，被标 unsupported——同样是对未引用细节的严格判定。
- **q043**（simple，H6 refused=False，checker 建议=accepted，H6 correct=False）：答案与所选引文（p.17 100mA）自洽但选错页（gold 为 p.1 200mA）；checker 无法发现来源选择错误。
- **q060**（multi_hop，H6 refused=False，checker 建议=accepted，H6 correct=False）：答案引用了含 40V 刻度值的有效引文但把坐标刻度当测试条件；checker token 覆盖判 supported（漏检），AI 辅助金标判 unsupported，LLM 裁判也判 supported——语义误读的典型盲区。
- **q085**（table_timing，H6 refused=False，checker 建议=flagged，H6 correct=False）：模型调用失败导致空答案；无 claims，整体建议 flagged。

## 7. 结论与建议

- 确定性 claim 支持率（非拒答可答作答，n=93）：supported 88/93（94.6%），unsupported 5/93（5.4%），no_evidence 0/93（0.0%）。
- 所有会新增拒答的策略均未同时通过 G1–G3：本 120 题基线的过度拒答已恰为 19/90（21.1%），**没有任何新增拒答余量**；任何新增拒答都会使 G1 破线（多数还会使 G2 下降）。因此结论是**暂缓启用自动拒答/claim 级拦截**，最多以 audit-only 方式记录 flagged/refused 建议供人工复核。
- `audit_only` 通过 G1–G3 但只是不新增拒答、指标与 H6 完全相同，不能作为改进证据。
- 确定性 checker 能抓住 q054 式“某条断言仅由被拒引文支撑”的缺陷，但也会误伤正确断言（推导值 q007 的 10 ms、未引用细节 q033/q035；q063 亦为原判正确的题目），且不能发现选错来源（q043）或语义误读（q060 把刻度 40 当测试条件）。
- AI 辅助金标与可选的 LLM 裁判均不是人工金标；若要用于上线决策，需先完成 `human_review.csv` 的人工复核及新留出集验证。

## 8. 局限与未做事项

- AI 辅助金标 `labeler = "ai-assisted (NOT human)"`，由 LLM 代理标注，非人工、非多人、无 IAA；标注者非盲（已读 n1-v0.1-keyword-review.md），且可选裁判同样由本会话/同网关 LLM 调用，二者相关性可能抬高表面一致；不能当人工金标。
- 确定性 checker 基于 token 覆盖，不懂语义等价、中文同义改写、简单推导或数值单位换算；会把部分正确但需推理的断言（如 q007 的 10 ms）判为 unsupported；也会因引文未包含被补充的细节（q033/q035）而严格标 unsupported；中文纯转述且无锚点的断言只能弱支持或 no_evidence。
- 无法发现选错页面/来源（q043）或把坐标刻度误当测试条件（q060，token 均在引文中但语义错）；单位只记录不门禁；引文被拒与有效引文无关时 unsupported/no_evidence 边界存在分类歧义（AI 标 unsupported、LLM 裁判标 no_evidence 如 q054#1）。
- 样本为部分抽样（实际 67 条：S-A 51、S-B 4、S-C 12），且多数为明显 supported/拒绝文本 no_evidence，一致率 98.5% 被容易样本抬高，不能代表 120 题全量；refused 分层的拒答文本按其元断言标 no_evidence，不混入支持率主指标。
- LLM 裁判单次、无投票、无人工校准；实际模型 `group/claude-chain` 与 H6 答案模型 `deepseek-v4.1-flash` 不同（同源自我偏好风险不适用），但仍有位置/冗长/跨语言/提示敏感偏差；推理型模型在 max_tokens=512 下出现 1 次空回复（q055#1）；成本因无可用定价未计算（tokens 已报）；延迟均值约 3.34 s/claim，随 claim 数线性增加，本轮仅在样本上测量。
- 本轮未修改 ask.py，未在真实服务接入；未读取 PDF；未做 v0.2 留出集确认。
