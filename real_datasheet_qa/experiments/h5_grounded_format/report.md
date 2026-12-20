# EE-Datasheet-QA v0.1 评测报告

> 本文件由 `real_datasheet_qa/eval.py` 根据 `eval_results.jsonl` 生成；所有数字均可回溯到逐题结果。

## 0. 运行信息

- 运行时间（UTC）：2026-12-20T07:07:53+00:00 → 2026-12-20T07:15:11+00:00，墙钟 438.5 s
- 模型：`maas-api-antdigital/deepseek-v4.1-flash-1214`（本地 Magpie 网关，`shared.llm.LLMClient`）
- 计价（USD / 1M tokens）：input=0.15，output=0.6 （来源：gateway /v1/models/maas-api-antdigital/deepseek-v4.1-flash-1214 pricing.prompt/completion × 1e6）
- 题目数：120 / 120，top-k=5，temperature=0.0
- 索引：30 份文档 / 2527 页 / 5940 chunks；BM25 k1=1.5 b=0.75 vocab=42240
- 失败分析来源：`real_datasheet_qa/failure_analysis.md`（如存在，由人工基于逐题结果整理）

## 1. 总览（真实全量）

| 指标 | 值 |
|---|---|
| 答案准确率（可答题，58/90） | 64.4% |
| 拒答准确率（不可答题，30/30） | 100.0% |
| 过度拒答率（可答题，17/90） | 18.9% |
| 引用有效率（有效引用/模型给出引用，91/92） | 98.9% |
| 含有效引用的回答占比 | 56.7% |
| 解析失败率 | 0.8% |
| 模型调用失败率 | 3.3% |
| 平均延迟 / 中位数 / P95（ms） | 3088 / 2015 / 9658 |
| 平均检索延迟（ms） | 2.8 |
| 总成本 / 平均每题（USD） | 0.0640 / 0.00053 |
| tokens（prompt / completion） | 218935 / 51996 |

## 2. 分类型指标

| 类型 | N | 答案准确率 | 拒答准确率 | 过度拒答率 | 引用有效率 | chunk recall@1 | chunk recall@5 | doc recall@1 | doc recall@5 | 平均延迟 ms |
|---|---|---|---|---|---|---|---|---|---|---|
| simple | 50 | 84.0% | — | 8.0% | 100.0% | 0.660 | 0.880 | 1.000 | 1.000 | 2843 |
| multi_hop | 20 | 10.0% | — | 45.0% | 93.8% | 0.350 | 0.650 | 0.500 | 1.000 | 5527 |
| table_timing | 20 | 70.0% | — | 20.0% | 100.0% | 0.800 | 0.900 | 1.000 | 1.000 | 3107 |
| unanswerable | 30 | — | 100.0% | — | — | — | — | — | — | 1856 |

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
- 答案摘录：所给片段不足以回答该问题：片段中未提及单电源工作条件下 VIN+、VIN– 为保证线性工作必须高于地的电压值（共模输入范围或 headroom 指标）。片段仅涉及 RFI 滤波、噪声性能、输入偏置电流回路、增益公式及引脚功能（VIN+ 3 I Positive input、VIN– 2 I Negative input），未给出该线性工作输入电压范围数值。

### F2 q028（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：Solomon SSD1315 中用于 Panel driving 的 VCC 电压范围是多少？
- gold 页：Solomon-SSD1315.pdf p.6
- 期望关键词：7.5V – 16.5V；实际命中：无
- 检索 top-5：Solomon-SSD1315.pdf p.8, Solomon-SSD1315.pdf p.22, Solomon-SSD1315.pdf p.20, Solomon-SSD1315.pdf p.7, Solomon-SSD1315.pdf p.34
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法回答：检索片段仅说明 VCC 是 Panel driving 的电源引脚（"Power supply for panel driving voltage"），但未给出任何 VCC 电压范围数值或上下限参数，因此不能确定其电压范围。

### F3 q043（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：LT3092 使用两个电阻可将输出电流设置在什么范围内？
- gold 页：C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.1
- 期望关键词：200mA；实际命中：0.5mA
- 检索 top-5：C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.16, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.18, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.17, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.19, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.14
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法回答：检索片段未明确给出“使用两个电阻”设置 LT3092 输出电流的完整范围；片段中虽出现“IOUT = 0.5mA TO 100mA”，但其上下文是 DAC Controlled Current Source，不能确认对应“两个电阻”条件。

### F4 q058（multi_hop）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：ICM-42688-P 的 I2C 总线每条线允许的容性负载上限与 SPH0641LU4H-1 的 DATA 输出端允许的负载电容上限分别是多少？
- gold 页：ICM-42688-P_规格书_WJ56255.PDF p.15, SPH0641LU4H-1.pdf p.2
- 期望关键词：400 pF, 140 pF, Capacitive Load, CLOAD；实际命中：无
- 检索 top-5：ICM-42688-P_规格书_WJ56255.PDF p.8, SPH0641LU4H-1.pdf p.11, ICM-42688-P_规格书_WJ56255.PDF p.50, SPH0641LU4H-1.pdf p.1, ICM-42688-P_规格书_WJ56255.PDF p.51
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：所给片段不足以回答该问题：片段中未出现 ICM-42688-P 关于 I2C 总线每条线容性负载上限的任何参数，也未出现 SPH0641LU4H-1 的 DATA 输出端允许的负载电容上限。所给片段只包含 ICM-42688-P 规格书中的目录页、I2C 读写时序术语说明，以及 SPH0641LU4H-1 的产品简介与包装/标记信息，均不含上述两个容性负载参数。

### F5 q069（multi_hop）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：ICM-42688-P 在 3-wire SPI 时序表征条件中给出的 VDD 电压，与 TPS62840 在 PFM/PWM Operation 条件下给出的最高 VIN 电压分别是多少？
- gold 页：ICM-42688-P_规格书_WJ56255.PDF p.17, tps62840.pdf p.23
- 期望关键词：VDD = 1.8 V, VIN=6.5V；实际命中：无
- 检索 top-5：ICM-42688-P_规格书_WJ56255.PDF p.52, tps62840.pdf p.19, ICM-42688-P_规格书_WJ56255.PDF p.8, tps62840.pdf p.1, ICM-42688-P_规格书_WJ56255.PDF p.19
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法完整回答：所给片段未包含 ICM-42688-P 在 3-wire SPI 时序表征条件中给出的 VDD 电压，因此不能依据这些片段给出该问题的完整答案。


## 6. 失败分析

自动分类统计（未提供 failure_analysis.md）：
- 过度拒答（gold 页已在 top-5 内但仍拒答）: 10
- 检索未命中（top-5 不含任何 gold 页）: 7
- 答案缺少关键词: L 2.2 µH: 1
- 答案缺少关键词: 3-wire I2S: 1
- 答案缺少关键词: ±1%: 1
- 答案缺少关键词: 1 2 4 8: 1
- 答案缺少关键词: TA = –40 to 125 °C, TA=85°C: 1
- 答案缺少关键词: –40 °C, 25℃, 1000 hours, VKA=Vref: 1
- 答案缺少关键词: 001000, AD0: 1
- 答案缺少关键词: 1.19V, MIC1P, MIC1N: 1
- 答案缺少关键词: ADC High Pass Filter: 1
- 答案缺少关键词: MAG_OFFY_[7:0], Default value: 00000000, 20 1000 ns: 1
- 答案缺少关键词: 2.0, 5.5, 3.3V: 1
- 答案缺少关键词: VIN = 36V, VDD - VSS = 1.65V to 3.5V: 1
- 答案缺少关键词: Adjacent channel selectivity, NACK, acknowledge: 1
- 答案缺少关键词: tRECHG, 200: 1
- 答案缺少关键词: VOUT nominal: 1
