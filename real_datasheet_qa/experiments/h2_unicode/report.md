# EE-Datasheet-QA v0.1 评测报告

> 本文件由 `real_datasheet_qa/eval.py` 根据 `eval_results.jsonl` 生成；所有数字均可回溯到逐题结果。

## 0. 运行信息

- 运行时间（UTC）：2026-12-20T06:08:30+00:00 → 2026-12-20T06:13:42+00:00，墙钟 311.6 s
- 模型：`maas-api-antdigital/deepseek-v4.1-flash-1214`（本地 Magpie 网关，`shared.llm.LLMClient`）
- 计价（USD / 1M tokens）：input=0.15，output=0.6 （来源：gateway /v1/models/maas-api-antdigital/deepseek-v4.1-flash-1214 pricing.prompt/completion × 1e6）
- 题目数：120 / 120，top-k=5，temperature=0.0
- 索引：30 份文档 / 2527 页 / 5940 chunks；BM25 k1=1.5 b=0.75 vocab=42240
- 失败分析来源：`real_datasheet_qa/failure_analysis.md`（如存在，由人工基于逐题结果整理）

## 1. 总览（真实全量）

| 指标 | 值 |
|---|---|
| 答案准确率（可答题，43/90） | 47.8% |
| 拒答准确率（不可答题，30/30） | 100.0% |
| 过度拒答率（可答题，38/90） | 42.2% |
| 引用有效率（有效引用/模型给出引用，64/65） | 98.5% |
| 含有效引用的回答占比 | 45.0% |
| 解析失败率 | 0.0% |
| 模型调用失败率 | 0.8% |
| 平均延迟 / 中位数 / P95（ms） | 2465 / 1927 / 5832 |
| 平均检索延迟（ms） | 2.5 |
| 总成本 / 平均每题（USD） | 0.0565 / 0.00047 |
| tokens（prompt / completion） | 227463 / 37316 |

## 2. 分类型指标

| 类型 | N | 答案准确率 | 拒答准确率 | 过度拒答率 | 引用有效率 | chunk recall@1 | chunk recall@5 | doc recall@1 | doc recall@5 | 平均延迟 ms |
|---|---|---|---|---|---|---|---|---|---|---|
| simple | 50 | 58.0% | — | 28.0% | 100.0% | 0.540 | 0.660 | 0.680 | 0.780 | 2332 |
| multi_hop | 20 | 5.0% | — | 95.0% | 80.0% | 0.200 | 0.325 | 0.225 | 0.375 | 3485 |
| table_timing | 20 | 65.0% | — | 25.0% | 100.0% | 0.700 | 0.800 | 0.800 | 0.800 | 2682 |
| unanswerable | 30 | — | 100.0% | — | — | — | — | — | — | 1864 |

口径：答案准确率 = 未拒答 且 expected_keywords 全部出现在答案中 且 至少一条引用通过原文子串校验；chunk recall@k = top-k 中命中的 gold (doc,page) 比例（可答题平均）；doc recall@k = top-k 中命中的 expected_docs 比例。

## 3. 检索覆盖（可答题，含多跳全命中）

| 类型 | hit@1 | hit@5 | full_hit@1 | full_hit@5 |
|---|---|---|---|---|
| simple | 0.540 | 0.660 | 0.540 | 0.660 |
| multi_hop | 0.400 | 0.600 | 0.000 | 0.050 |
| table_timing | 0.700 | 0.800 | 0.700 | 0.800 |
| all | 0.544 | 0.678 | 0.456 | 0.556 |

## 4. 与退化基线对比

未找到 `baseline_summary.json`，请先运行 `python real_datasheet_qa/baseline.py`。

## 5. 失败例（自动抽取）

### F1 q007（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：BMI088 的完整 24-bit SENSORTIME 计数器在溢出前能计数多长时间？
- gold 页：bmi088.pdf p.27
- 期望关键词：655.36 s, almost 11 minutes；实际命中：无
- 检索 top-5：stc32g-cn.pdf p.570, stc32g-cn.pdf p.574, stc32g-cn.pdf p.569, stc32g-cn.pdf p.651, stc32g-cn.pdf p.610
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法回答。检索片段均来自 STC32G 系列技术手册，内容涉及 PWMA 定时器/计数器（预分频、自动重装载、更新事件等），没有任何关于 BMI088 或其 24-bit SENSORTIME 计数器的信息，因此无法确定其溢出前的计数时间。

### F2 q008（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：LSM6DSRTR 的开启时间（Ton）是多少？
- gold 页：C784817_姿态传感器-陀螺仪_LSM6DSRTR_规格书_WJ00130.PDF p.29
- 期望关键词：35 ms；实际命中：无
- 检索 top-5：C2827823_有刷直流电机驱动芯片_AT8236_规格书_WJ308316.PDF p.4, C784817_姿态传感器-陀螺仪_LSM6DSRTR_规格书_WJ00130.PDF p.1, stc32g-cn.pdf p.122, stc32g-cn.pdf p.488, C496619_CAN收发器_SIT65HVD230DR_规格书_WJ67749.PDF p.7
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：检索片段中未提供 LSM6DSRTR 的开启时间（Ton）参数；仅能确认该型号的封装与包装信息，无法据此回答 Ton 数值。

### F3 q009（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：ICM-42688-P 的 FIFO 缓冲区容量是多少？
- gold 页：ICM-42688-P_规格书_WJ56255.PDF p.10
- 期望关键词：2K byte；实际命中：无
- 检索 top-5：ICM-42688-P_规格书_WJ56255.PDF p.8, ICM-42688-P_规格书_WJ56255.PDF p.36, ICM-42688-P_规格书_WJ56255.PDF p.82, ICM-42688-P_规格书_WJ56255.PDF p.1, ICM-42688-P_规格书_WJ56255.PDF p.2
- 模型输出：sufficient=True refused=False citation_valid=2/2
- 答案摘录：ICM-42688-P 的 FIFO 缓冲区容量为 2 kB（2K 字节），可通过串行接口访问。

### F4 q012（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：在单电源工作条件下，INA333 的 VIN+ 和 VIN– 为保证线性工作必须比地高多少？
- gold 页：ina333.pdf p.18
- 期望关键词：0.1 V；实际命中：无
- 检索 top-5：C2827823_有刷直流电机驱动芯片_AT8236_规格书_WJ308316.PDF p.3, aht20.pdf p.3, aht20.pdf p.2, stc32g-cn.pdf p.520, C2827823_有刷直流电机驱动芯片_AT8236_规格书_WJ308316.PDF p.7
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：检索片段中没有任何关于 INA333 仪表放大器的内容，也未涉及单电源工作条件下 VIN+ 和 VIN– 相对于地所需的共模电压裕量。片段分别来自 AT8236 电机驱动芯片规格书、AHT20 温湿度传感器数据手册和 STC32G 单片机技术手册，均与 INA333 无关，因此无法依据这些片段回答该问题。

### F5 q013（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：在 LT3092 数据手册给出的计算示例中，得出的结温 TJ 是多少？
- gold 页：C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.15
- 期望关键词：80.6°C, 1.02W；实际命中：无
- 检索 top-5：stc32g-cn.pdf p.146, stc32g-cn.pdf p.112, stc32g-cn.pdf p.95, stc32g-cn.pdf p.783, aht20.pdf p.6
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法回答。提供的检索片段均来自 STC32G 系列技术手册和 AHT20 传感器数据手册，没有包含 LT3092 数据手册的任何内容，因此我无法确定其计算示例中得出的结温 TJ。


## 6. 失败分析

自动分类统计（未提供 failure_analysis.md）：
- 检索未命中（top-5 不含任何 gold 页）: 28
- 过度拒答（gold 页已在 top-5 内但仍拒答）: 12
- 答案缺少关键词: RPROG=10K: 1
- 答案缺少关键词: L 2.2 µH: 1
- 答案缺少关键词: 56 cycles: 1
- 答案缺少关键词: 6 bytes, 1 byte: 1
- 答案缺少关键词: 1 2 4 8: 1
- 答案缺少关键词: internal feedback resistors, A1 and A2: 1
- 答案缺少关键词: tRECHG, 200: 1
