# EE-Datasheet-QA v0.1 评测报告

> 本文件由 `real_datasheet_qa/eval.py` 根据 `eval_results.jsonl` 生成；所有数字均可回溯到逐题结果。

## 0. 运行信息

- 运行时间（UTC）：2026-12-24T00:38:59+00:00 → 2026-12-24T00:48:51+00:00，墙钟 591.9 s
- 模型：`group/claude-chain`（本地 Magpie 网关，`shared.llm.LLMClient`）
- 计价（USD / 1M tokens）：input=0.0，output=0.0 （来源：.env LLM_INPUT_PRICE_PER_1M / LLM_OUTPUT_PRICE_PER_1M）
- 题目数：120 / 120，top-k=5，temperature=0.0
- 索引：30 份文档 / 2527 页 / 5940 chunks；BM25 k1=1.5 b=0.75 vocab=42240
- 失败分析来源：`real_datasheet_qa/failure_analysis.md`（如存在，由人工基于逐题结果整理）

## 1. 总览（真实全量）

| 指标 | 值 |
|---|---|
| 答案准确率（可答题，64/90） | 71.1% |
| 拒答准确率（不可答题，30/30） | 100.0% |
| 过度拒答率（可答题，14/90） | 15.6% |
| 引用有效率（有效引用/模型给出引用，107/107） | 100.0% |
| 含有效引用的回答占比 | 64.2% |
| 解析失败率 | 0.8% |
| 模型调用失败率 | 0.0% |
| 平均延迟 / 中位数 / P95（ms） | 4932 / 3169 / 12718 |
| 平均检索延迟（ms） | 3.2 |
| 总成本 / 平均每题（USD） | 0.0000 / 0.00000 |
| tokens（prompt / completion） | 223767 / 64402 |

## 2. 分类型指标

| 类型 | N | 答案准确率 | 拒答准确率 | 过度拒答率 | 引用有效率 | chunk recall@1 | chunk recall@5 | doc recall@1 | doc recall@5 | 平均延迟 ms |
|---|---|---|---|---|---|---|---|---|---|---|
| simple | 50 | 84.0% | — | 6.0% | 100.0% | 0.660 | 0.880 | 1.000 | 1.000 | 3460 |
| multi_hop | 20 | 30.0% | — | 35.0% | 100.0% | 0.350 | 0.850 | 0.500 | 1.000 | 9422 |
| table_timing | 20 | 80.0% | — | 20.0% | 100.0% | 0.800 | 0.900 | 1.000 | 1.000 | 7212 |
| unanswerable | 30 | — | 100.0% | — | — | — | — | — | — | 2869 |

口径：答案准确率 = 未拒答 且 expected_keywords 全部出现在答案中 且 至少一条引用通过原文子串校验；chunk recall@k = top-k 中命中的 gold (doc,page) 比例（可答题平均）；doc recall@k = top-k 中命中的 expected_docs 比例。

## 3. 检索覆盖（可答题，含多跳全命中）

| 类型 | hit@1 | hit@5 | full_hit@1 | full_hit@5 |
|---|---|---|---|---|
| simple | 0.660 | 0.880 | 0.660 | 0.880 |
| multi_hop | 0.700 | 0.950 | 0.000 | 0.750 |
| table_timing | 0.800 | 0.900 | 0.800 | 0.900 |
| all | 0.700 | 0.900 | 0.544 | 0.856 |

## 4. 与退化基线对比

未找到 `baseline_summary.json`，请先运行 `python real_datasheet_qa/baseline.py`。

## 5. 失败例（自动抽取）

### F1 q012（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：在单电源工作条件下，INA333 的 VIN+ 和 VIN– 为保证线性工作必须比地高多少？
- gold 页：ina333.pdf p.18
- 期望关键词：0.1 V；实际命中：无
- 检索 top-5：ina333.pdf p.14, ina333.pdf p.20, ina333.pdf p.16, ina333.pdf p.13, ina333.pdf p.3
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：检索片段中未包含 INA333 在单电源工作条件下 VIN+ 和 VIN– 为保证线性工作所需的共模输入电压（相对地为高的余量）相关说明；片段仅涉及 RFI 滤波、噪声性能、引脚功能与应用电路，无法据此回答该问题。

### F2 q028（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：Solomon SSD1315 中用于 Panel driving 的 VCC 电压范围是多少？
- gold 页：Solomon-SSD1315.pdf p.6
- 期望关键词：7.5V – 16.5V；实际命中：无
- 检索 top-5：Solomon-SSD1315.pdf p.8, Solomon-SSD1315.pdf p.22, Solomon-SSD1315.pdf p.20, Solomon-SSD1315.pdf p.7, Solomon-SSD1315.pdf p.34
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法回答：所给片段只说明 VCC 是面板驱动电压的供电引脚，未给出其电压范围数值。

### F3 q043（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：LT3092 使用两个电阻可将输出电流设置在什么范围内？
- gold 页：C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.1
- 期望关键词：200mA；实际命中：0.5mA
- 检索 top-5：C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.16, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.18, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.17, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.19, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.14
- 模型输出：sufficient=True refused=False citation_valid=3/3
- 答案摘录：依据片段，LT3092 的输出电流可设置在 IOUT = 0.5mA TO 100mA 范围内（最小为 IOUT ≥0.5mA，最大为 100mA）。片段还显示，IOUT 的设定关系为 IOUT = 200mV R1；当 R1 取 2Ω 时，对应 IOUT 为 100mA。

### F4 q069（multi_hop）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：ICM-42688-P 在 3-wire SPI 时序表征条件中给出的 VDD 电压，与 TPS62840 在 PFM/PWM Operation 条件下给出的最高 VIN 电压分别是多少？
- gold 页：ICM-42688-P_规格书_WJ56255.PDF p.17, tps62840.pdf p.23
- 期望关键词：VDD = 1.8 V, VIN=6.5V；实际命中：无
- 检索 top-5：ICM-42688-P_规格书_WJ56255.PDF p.52, tps62840.pdf p.19, ICM-42688-P_规格书_WJ56255.PDF p.8, tps62840.pdf p.1, tps62840.pdf p.22
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法完整回答。片段未给出 ICM-42688-P 在 3-wire SPI 时序表征条件下的 VDD 电压；因此第一小问缺少依据。TPS62840 片段虽包含 PFM/PWM Operation 相关曲线标注，但按整体片段不足规则，无法给出带原文引用的完整结论。

### F5 q079（table_timing）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：ICM-42688-P 在 EXTERNAL CLOCK SOURCE 条件下，Clock Frequency 的最小值、典型值和最大值分别是多少？
- gold 页：ICM-42688-P_规格书_WJ56255.PDF p.14
- 期望关键词：32；实际命中：31, 50 kHz
- 检索 top-5：ICM-42688-P_规格书_WJ56255.PDF p.23, ICM-42688-P_规格书_WJ56255.PDF p.1, ICM-42688-P_规格书_WJ56255.PDF p.50, ICM-42688-P_规格书_WJ56255.PDF p.51, ICM-42688-P_规格书_WJ56255.PDF p.9
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法完整回答。所给片段中没有 EXTERNAL CLOCK SOURCE 条件下 Clock Frequency 的最小值、典型值和最大值分项列表。片段仅说明外部时钟输入支持 31kHz to 50kHz 的范围，其中包含两个数值，但未标注 typical 值，也未以表格形式给出 min/typical/max 字段。因此，无法分别给出三项数值。


## 6. 失败分析

自动分类统计（未提供 failure_analysis.md）：
- 过度拒答（gold 页已在 top-5 内但仍拒答）: 9
- 检索未命中（top-5 不含任何 gold 页）: 6
- 答案缺少关键词: RPROG=10K: 1
- 答案缺少关键词: L 2.2 µH: 1
- 答案缺少关键词: ±1%: 1
- 答案缺少关键词: 1 2 4 8: 1
- 答案缺少关键词: TA=85°C: 1
- 答案缺少关键词: 1000 hours, VKA=Vref: 1
- 答案缺少关键词: 001000, AD0: 1
- 答案缺少关键词: 1.19V, MIC1P, MIC1N: 1
- 答案缺少关键词: ADC High Pass Filter: 1
- 答案缺少关键词: System clock pulse cycle time, 20 1000 ns: 1
- 答案缺少关键词: Adjacent channel selectivity, NACK, acknowledge: 1
