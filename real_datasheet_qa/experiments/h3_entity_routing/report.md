# EE-Datasheet-QA v0.1 评测报告

> 本文件由 `real_datasheet_qa/eval.py` 根据 `eval_results.jsonl` 生成；所有数字均可回溯到逐题结果。

## 0. 运行信息

- 运行时间（UTC）：2026-12-20T06:26:22+00:00 → 2026-12-20T06:33:03+00:00，墙钟 400.7 s
- 模型：`maas-api-antdigital/deepseek-v4.1-flash-1214`（本地 Magpie 网关，`shared.llm.LLMClient`）
- 计价（USD / 1M tokens）：input=0.15，output=0.6 （来源：gateway /v1/models/maas-api-antdigital/deepseek-v4.1-flash-1214 pricing.prompt/completion × 1e6）
- 题目数：120 / 120，top-k=5，temperature=0.0
- 索引：30 份文档 / 2527 页 / 5940 chunks；BM25 k1=1.5 b=0.75 vocab=42240
- 失败分析来源：`real_datasheet_qa/failure_analysis.md`（如存在，由人工基于逐题结果整理）

## 1. 总览（真实全量）

| 指标 | 值 |
|---|---|
| 答案准确率（可答题，53/90） | 58.9% |
| 拒答准确率（不可答题，30/30） | 100.0% |
| 过度拒答率（可答题，17/90） | 18.9% |
| 引用有效率（有效引用/模型给出引用，95/96） | 99.0% |
| 含有效引用的回答占比 | 58.3% |
| 解析失败率 | 0.8% |
| 模型调用失败率 | 1.7% |
| 平均延迟 / 中位数 / P95（ms） | 3023 / 2255 / 8630 |
| 平均检索延迟（ms） | 2.8 |
| 总成本 / 平均每题（USD） | 0.0590 / 0.00049 |
| tokens（prompt / completion） | 198099 / 48880 |

## 2. 分类型指标

| 类型 | N | 答案准确率 | 拒答准确率 | 过度拒答率 | 引用有效率 | chunk recall@1 | chunk recall@5 | doc recall@1 | doc recall@5 | 平均延迟 ms |
|---|---|---|---|---|---|---|---|---|---|---|
| simple | 50 | 74.0% | — | 8.0% | 100.0% | 0.660 | 0.880 | 1.000 | 1.000 | 2562 |
| multi_hop | 20 | 10.0% | — | 55.0% | 94.1% | 0.350 | 0.650 | 0.500 | 1.000 | 5338 |
| table_timing | 20 | 70.0% | — | 10.0% | 100.0% | 0.800 | 0.900 | 1.000 | 1.000 | 3301 |
| unanswerable | 30 | — | 100.0% | — | — | — | — | — | — | 2061 |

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

### F1 q009（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：ICM-42688-P 的 FIFO 缓冲区容量是多少？
- gold 页：ICM-42688-P_规格书_WJ56255.PDF p.10
- 期望关键词：2K byte；实际命中：无
- 检索 top-5：ICM-42688-P_规格书_WJ56255.PDF p.8, ICM-42688-P_规格书_WJ56255.PDF p.36, ICM-42688-P_规格书_WJ56255.PDF p.82, ICM-42688-P_规格书_WJ56255.PDF p.1, ICM-42688-P_规格书_WJ56255.PDF p.2
- 模型输出：sufficient=True refused=False citation_valid=2/2
- 答案摘录：ICM-42688-P 的 FIFO 缓冲区容量为 2K 字节（2 kB）。

### F2 q012（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：在单电源工作条件下，INA333 的 VIN+ 和 VIN– 为保证线性工作必须比地高多少？
- gold 页：ina333.pdf p.18
- 期望关键词：0.1 V；实际命中：无
- 检索 top-5：ina333.pdf p.14, ina333.pdf p.20, ina333.pdf p.16, ina333.pdf p.13, ina333.pdf p.3
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：检索片段未提供单电源工作条件下 INA333 输入共模电压范围（VIN+ 和 VIN– 相对地需高出的最小电压）的相关规格，因此无法回答该问题。片段仅涉及引脚功能、射频干扰滤波、输入阻抗及噪声性能等内容。

### F3 q028（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：Solomon SSD1315 中用于 Panel driving 的 VCC 电压范围是多少？
- gold 页：Solomon-SSD1315.pdf p.6
- 期望关键词：7.5V – 16.5V；实际命中：无
- 检索 top-5：Solomon-SSD1315.pdf p.8, Solomon-SSD1315.pdf p.22, Solomon-SSD1315.pdf p.20, Solomon-SSD1315.pdf p.7, Solomon-SSD1315.pdf p.34
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：检索片段仅说明 VCC 是用于 panel driving 的电源引脚（“Power supply for panel driving voltage”，且为最正的电源电压引脚），但未给出任何具体的电压范围数值，因此无法回答 VCC 电压范围是多少。

### F4 q043（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：LT3092 使用两个电阻可将输出电流设置在什么范围内？
- gold 页：C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.1
- 期望关键词：200mA；实际命中：0.5mA
- 检索 top-5：C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.16, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.18, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.17, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.19, C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.14
- 模型输出：sufficient=True refused=False citation_valid=1/1
- 答案摘录：LT3092 可将输出电流设置在 0.5mA 至 100mA 范围内。

### F5 q058（multi_hop）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：ICM-42688-P 的 I2C 总线每条线允许的容性负载上限与 SPH0641LU4H-1 的 DATA 输出端允许的负载电容上限分别是多少？
- gold 页：ICM-42688-P_规格书_WJ56255.PDF p.15, SPH0641LU4H-1.pdf p.2
- 期望关键词：400 pF, 140 pF, Capacitive Load, CLOAD；实际命中：无
- 检索 top-5：ICM-42688-P_规格书_WJ56255.PDF p.8, SPH0641LU4H-1.pdf p.11, ICM-42688-P_规格书_WJ56255.PDF p.50, SPH0641LU4H-1.pdf p.1, ICM-42688-P_规格书_WJ56255.PDF p.51
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：检索片段中未包含 ICM-42688-P 的 I2C 总线容性负载上限，也未包含 SPH0641LU4H-1 的 DATA 输出端负载电容上限；所给片段仅为目录、I2C 时序说明和封装标记等，无法据此作答。


## 6. 失败分析

自动分类统计（未提供 failure_analysis.md）：
- 过度拒答（gold 页已在 top-5 内但仍拒答）: 12
- 检索未命中（top-5 不含任何 gold 页）: 8
- 答案缺少关键词: almost 11 minutes: 1
- 答案缺少关键词: 1.02W: 1
- 答案缺少关键词: RPROG=10K: 1
- 答案缺少关键词: 3-wire I2S: 1
- 答案缺少关键词: 6 bytes, 1 byte: 1
- 答案缺少关键词: ±1%: 1
- 答案缺少关键词: 1 2 4 8: 1
- 答案缺少关键词: TA = –40 to 125 °C, TA=85°C: 1
- 答案缺少关键词: 001000, AD0: 1
- 答案缺少关键词: 1.19V, MIC1P, MIC1N: 1
- 答案缺少关键词: ADC High Pass Filter: 1
- 答案缺少关键词: Default value: 00000000, System clock pulse cycle time, 20 1000 ns: 1
- 答案缺少关键词: 2.0, 5.5, 3.3V: 1
- 答案缺少关键词: VIN = 36V, VDD - VSS = 1.65V to 3.5V: 1
- 答案缺少关键词: internal feedback resistors, A1 and A2: 1
- 答案缺少关键词: tRECHG, 200: 1
- 答案缺少关键词: VOUT nominal: 1
