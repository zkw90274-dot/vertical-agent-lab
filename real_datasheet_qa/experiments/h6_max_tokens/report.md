# EE-Datasheet-QA v0.1 评测报告

> 本文件由 `real_datasheet_qa/eval.py` 根据 `eval_results.jsonl` 生成；所有数字均可回溯到逐题结果。

## 0. 运行信息

- 运行时间（UTC）：2026-12-20T07:39:15+00:00 → 2026-12-20T07:46:09+00:00，墙钟 414.0 s
- 模型：`maas-api-antdigital/deepseek-v4.1-flash-1214`（本地 Magpie 网关，`shared.llm.LLMClient`）
- 计价（USD / 1M tokens）：input=0.15，output=0.6 （来源：gateway /v1/models/maas-api-antdigital/deepseek-v4.1-flash-1214 pricing.prompt/completion × 1e6）
- 题目数：120 / 120，top-k=5，temperature=0.0
- 索引：30 份文档 / 2527 页 / 5940 chunks；BM25 k1=1.5 b=0.75 vocab=42240
- 失败分析来源：`real_datasheet_qa/failure_analysis.md`（如存在，由人工基于逐题结果整理）

## 1. 总览（真实全量）

| 指标 | 值 |
|---|---|
| 答案准确率（可答题，62/90） | 68.9% |
| 拒答准确率（不可答题，30/30） | 100.0% |
| 过度拒答率（可答题，19/90） | 21.1% |
| 引用有效率（有效引用/模型给出引用，93/95） | 97.9% |
| 含有效引用的回答占比 | 59.2% |
| 解析失败率 | 0.0% |
| 模型调用失败率 | 0.8% |
| 平均延迟 / 中位数 / P95（ms） | 3263 / 2268 / 9570 |
| 平均检索延迟（ms） | 3.0 |
| 总成本 / 平均每题（USD） | 0.0659 / 0.00055 |
| tokens（prompt / completion） | 224979 / 53551 |

## 2. 分类型指标

| 类型 | N | 答案准确率 | 拒答准确率 | 过度拒答率 | 引用有效率 | chunk recall@1 | chunk recall@5 | doc recall@1 | doc recall@5 | 平均延迟 ms |
|---|---|---|---|---|---|---|---|---|---|---|
| simple | 50 | 86.0% | — | 8.0% | 100.0% | 0.660 | 0.880 | 1.000 | 1.000 | 2667 |
| multi_hop | 20 | 20.0% | — | 55.0% | 90.5% | 0.350 | 0.650 | 0.500 | 1.000 | 7183 |
| table_timing | 20 | 75.0% | — | 20.0% | 100.0% | 0.800 | 0.900 | 1.000 | 1.000 | 2893 |
| unanswerable | 30 | — | 100.0% | — | — | — | — | — | — | 1888 |

口径：答案准确率 = 未拒答 且 expected_keywords 全部出现在答案中 且 至少一条引用通过原文子串校验；chunk recall@k = top-k 中命中的 gold (doc,page) 比例（可答题平均）；doc recall@k = top-k 中命中的 expected_docs 比例。

## 3. 检索覆盖（可答题，含多跳全命中）

| 类型 | hit@1 | hit@5 | full_hit@1 | full_hit@5 |
|---|---|---|---|---|
| simple | 0.660 | 0.880 | 0.660 | 0.880 |
| multi_hop | 0.700 | 0.900 | 0.000 | 0.400 |
| table_timing | 0.800 | 0.900 | 0.800 | 0.900 |
| all | 0.700 | 0.889 | 0.544 | 0.778 |

## 4. 与退化基线对比

未找到 `baseline_summary.json`，请先运行 `python real_datasheet_qa/baseline.py`。

## 5. 失败例（自动抽取）

### F1 q012（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：在单电源工作条件下，INA333 的 VIN+ 和 VIN– 为保证线性工作必须比地高多少？
- gold 页：ina333.pdf p.18
- 期望关键词：0.1 V；实际命中：无
- 检索 top-5：ina333.pdf p.14, ina333.pdf p.20, ina333.pdf p.16, ina333.pdf p.13, ina333.pdf p.3
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法回答。检索片段未给出单电源工作条件下 VIN+ 和 VIN– 为保证线性工作所需高于地的电压值，也未提供输入共模电压范围相关规格。

### F2 q028（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：Solomon SSD1315 中用于 Panel driving 的 VCC 电压范围是多少？
- gold 页：Solomon-SSD1315.pdf p.6
- 期望关键词：7.5V – 16.5V；实际命中：无
- 检索 top-5：Solomon-SSD1315.pdf p.8, Solomon-SSD1315.pdf p.22, Solomon-SSD1315.pdf p.20, Solomon-SSD1315.pdf p.7, Solomon-SSD1315.pdf p.34
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：检索片段仅在 PIN DESCRIPTION 和 SEG/COM Driving Block 中说明 VCC 是面板驱动电源（“Power supply for panel driving voltage”），是最高正电压，但未给出任何具体的电压数值范围（如最小值/最大值或单位 V），因此无法回答其电压范围。

### F3 q043（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：LT3092 使用两个电阻可将输出电流设置在什么范围内？
- gold 页：C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.1
- 期望关键词：200mA；实际命中：0.5mA
- 检索 top-5：C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.16, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.18, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.17, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.19, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.14
- 模型输出：sufficient=True refused=False citation_valid=1/1
- 答案摘录：LT3092 的输出电流可设置范围为 IOUT = 0.5mA TO 100mA，即 0.5mA 至 100mA。

### F4 q058（multi_hop）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：ICM-42688-P 的 I2C 总线每条线允许的容性负载上限与 SPH0641LU4H-1 的 DATA 输出端允许的负载电容上限分别是多少？
- gold 页：ICM-42688-P_规格书_WJ56255.PDF p.15, SPH0641LU4H-1.pdf p.2
- 期望关键词：400 pF, 140 pF, Capacitive Load, CLOAD；实际命中：无
- 检索 top-5：ICM-42688-P_规格书_WJ56255.PDF p.8, SPH0641LU4H-1.pdf p.11, ICM-42688-P_规格书_WJ56255.PDF p.50, SPH0641LU4H-1.pdf p.1, ICM-42688-P_规格书_WJ56255.PDF p.51
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法回答。所给片段中未包含 ICM-42688-P 的 I2C 总线每条线允许的容性负载上限信息，也未包含 SPH0641LU4H-1 的 DATA 输出端允许的负载电容上限信息。片段[S1]仅为目录/图表列表，[S3][S5]为 I2C 读写流程与术语说明，[S2][S4]为包装、标记与产品概述内容。

### F5 q069（multi_hop）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：ICM-42688-P 在 3-wire SPI 时序表征条件中给出的 VDD 电压，与 TPS62840 在 PFM/PWM Operation 条件下给出的最高 VIN 电压分别是多少？
- gold 页：ICM-42688-P_规格书_WJ56255.PDF p.17, tps62840.pdf p.23
- 期望关键词：VDD = 1.8 V, VIN=6.5V；实际命中：无
- 检索 top-5：ICM-42688-P_规格书_WJ56255.PDF p.52, tps62840.pdf p.19, ICM-42688-P_规格书_WJ56255.PDF p.8, tps62840.pdf p.1, ICM-42688-P_规格书_WJ56255.PDF p.19
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法回答：所给片段中没有 ICM-42688-P 在 3-wire SPI 时序表征条件下给出的 VDD 电压数值（相关片段仅说明该器件支持 3-wire SPI，并列出 Figure 3. 3-Wire SPI Bus Timing Diagram 位于第 17 页，未包含表征条件中的 VDD 取值）；因此不满足完整作答条件，整体判定为检索片段不足。


## 6. 失败分析

自动分类统计（未提供 failure_analysis.md）：
- 过度拒答（gold 页已在 top-5 内但仍拒答）: 13
- 检索未命中（top-5 不含任何 gold 页）: 7
- 答案缺少关键词: 1.02W: 1
- 答案缺少关键词: L 2.2 µH: 1
- 答案缺少关键词: 001000, AD0: 1
- 答案缺少关键词: 1.19V, MIC1P, MIC1N: 1
- 答案缺少关键词: ADC High Pass Filter: 1
- 答案缺少关键词: MAG_OFFY_[7:0], Default value: 00000000, 20 1000 ns: 1
- 答案缺少关键词: VIN = 36V: 1
- 答案缺少关键词: tRECHG, 200: 1
