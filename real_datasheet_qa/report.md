# EE-Datasheet-QA v0.1 评测报告

> 本文件由 `real_datasheet_qa/eval.py` 根据 `eval_results.jsonl` 生成；所有数字均可回溯到逐题结果。

## 0. 运行信息

- 运行时间（UTC）：2026-12-20T04:33:42+00:00 → 2026-12-20T04:39:03+00:00，墙钟 320.9 s
- 模型：`maas-api-antdigital/deepseek-v4.1-flash-1214`（本地 Magpie 网关，`shared.llm.LLMClient`）
- 计价（USD / 1M tokens）：input=0.15，output=0.6 （来源：gateway /v1/models/maas-api-antdigital/deepseek-v4.1-flash-1214 pricing.prompt/completion × 1e6）
- 题目数：120 / 120，top-k=5，temperature=0.0
- 索引：30 份文档 / 2527 页 / 5940 chunks；BM25 k1=1.5 b=0.75 vocab=42240
- 失败分析来源：`real_datasheet_qa/failure_analysis.md`（如存在，由人工基于逐题结果整理）

## 1. 总览（真实全量）

| 指标 | 值 |
|---|---|
| 答案准确率（可答题，42/90） | 46.7% |
| 拒答准确率（不可答题，30/30） | 100.0% |
| 过度拒答率（可答题，39/90） | 43.3% |
| 引用有效率（有效引用/模型给出引用，61/62） | 98.4% |
| 含有效引用的回答占比 | 45.0% |
| 解析失败率 | 0.0% |
| 模型调用失败率 | 0.8% |
| 平均延迟 / 中位数 / P95（ms） | 2552 / 1987 / 4928 |
| 平均检索延迟（ms） | 2.1 |
| 总成本 / 平均每题（USD） | 0.0587 / 0.00049 |
| tokens（prompt / completion） | 227463 / 40885 |

## 2. 分类型指标

| 类型 | N | 答案准确率 | 拒答准确率 | 过度拒答率 | 引用有效率 | chunk recall@1 | chunk recall@5 | doc recall@1 | doc recall@5 | 平均延迟 ms |
|---|---|---|---|---|---|---|---|---|---|---|
| simple | 50 | 56.0% | — | 28.0% | 100.0% | 0.540 | 0.660 | 0.680 | 0.780 | 2193 |
| multi_hop | 20 | 5.0% | — | 95.0% | 100.0% | 0.200 | 0.325 | 0.225 | 0.375 | 4109 |
| table_timing | 20 | 65.0% | — | 30.0% | 93.3% | 0.700 | 0.800 | 0.800 | 0.800 | 2776 |
| unanswerable | 30 | — | 100.0% | — | — | — | — | — | — | 1964 |

口径：答案准确率 = 未拒答 且 expected_keywords 全部出现在答案中 且 至少一条引用通过原文子串校验；chunk recall@k = top-k 中命中的 gold (doc,page) 比例（可答题平均）；doc recall@k = top-k 中命中的 expected_docs 比例。

## 3. 检索覆盖（可答题，含多跳全命中）

| 类型 | hit@1 | hit@5 | full_hit@1 | full_hit@5 |
|---|---|---|---|---|
| simple | 0.540 | 0.660 | 0.540 | 0.660 |
| multi_hop | 0.400 | 0.600 | 0.000 | 0.050 |
| table_timing | 0.700 | 0.800 | 0.700 | 0.800 |
| all | 0.544 | 0.678 | 0.456 | 0.556 |

## 4. 与退化基线对比

基线定义：不调用模型、不检索，直接把问题原文当作答案（`real_datasheet_qa/baseline.py`），走同一评分器。

| 指标 | 退化基线 (echo question) | RAG 管道（真实全量） |
|---|---|---|
| 可答题答案准确率（top-1） | 0.0% | 46.7% |
| 不可答题拒答准确率 | 0.0% | 100.0% |
| 可答题过度拒答率 | 0.0% | 43.3% |
| 引用有效率 | — | 98.4% |

- 基线 top-1 < 30% 约束：**PASS**（0.0%）

## 5. 失败例（自动抽取）

### F1 q007（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：BMI088 的完整 24-bit SENSORTIME 计数器在溢出前能计数多长时间？
- gold 页：bmi088.pdf p.27
- 期望关键词：655.36 s, almost 11 minutes；实际命中：无
- 检索 top-5：stc32g-cn.pdf p.570, stc32g-cn.pdf p.574, stc32g-cn.pdf p.569, stc32g-cn.pdf p.651, stc32g-cn.pdf p.610
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法回答。所提供的检索片段全部来自 STC32G 系列技术手册（S1–S5），内容涉及 PWMA 定时器/计数器的预分频、自动重装载、溢出与更新事件等，均未提及 BMI088，也没有任何关于 SENSORTIME 计数器的位数、时钟频率或溢出时间的信息。因此，依据这些片段无法确定 BMI088 的完整 24-bit SENSORTIME 计数器在溢出前能计数多长时间。

### F2 q008（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：LSM6DSRTR 的开启时间（Ton）是多少？
- gold 页：C784817_姿态传感器-陀螺仪_LSM6DSRTR_规格书_WJ00130.PDF p.29
- 期望关键词：35 ms；实际命中：无
- 检索 top-5：C2827823_有刷直流电机驱动芯片_AT8236_规格书_WJ308316.PDF p.4, C784817_姿态传感器-陀螺仪_LSM6DSRTR_规格书_WJ00130.PDF p.1, stc32g-cn.pdf p.122, stc32g-cn.pdf p.488, C496619_CAN收发器_SIT65HVD230DR_规格书_WJ67749.PDF p.7
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法回答：检索片段中仅包含 LSM6DSRTR 的器件摘要（温度范围、封装、包装），未提供开启时间（Ton）参数。

### F3 q009（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：ICM-42688-P 的 FIFO 缓冲区容量是多少？
- gold 页：ICM-42688-P_规格书_WJ56255.PDF p.10
- 期望关键词：2K byte；实际命中：无
- 检索 top-5：ICM-42688-P_规格书_WJ56255.PDF p.8, ICM-42688-P_规格书_WJ56255.PDF p.36, ICM-42688-P_规格书_WJ56255.PDF p.82, ICM-42688-P_规格书_WJ56255.PDF p.1, ICM-42688-P_规格书_WJ56255.PDF p.2
- 模型输出：sufficient=True refused=False citation_valid=1/1
- 答案摘录：ICM-42688-P 的 FIFO 缓冲区容量为 2K 字节（2 kB）。

### F4 q012（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：在单电源工作条件下，INA333 的 VIN+ 和 VIN– 为保证线性工作必须比地高多少？
- gold 页：ina333.pdf p.18
- 期望关键词：0.1 V；实际命中：无
- 检索 top-5：C2827823_有刷直流电机驱动芯片_AT8236_规格书_WJ308316.PDF p.3, aht20.pdf p.3, aht20.pdf p.2, stc32g-cn.pdf p.520, C2827823_有刷直流电机驱动芯片_AT8236_规格书_WJ308316.PDF p.7
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：检索片段中没有任何关于 INA333 的内容，无法确定单电源工作条件下 VIN+ 和 VIN– 为保证线性工作必须比地高多少。片段分别涉及 AT8236 电机驱动芯片、AHT20 温湿度传感器和 STC32G 单片机手册，均未提及 INA333 的输入共模电压范围。

### F5 q013（simple）—— 检索未命中（top-5 不含任何 gold 页）
- 问题：在 LT3092 数据手册给出的计算示例中，得出的结温 TJ 是多少？
- gold 页：C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.15
- 期望关键词：80.6°C, 1.02W；实际命中：无
- 检索 top-5：stc32g-cn.pdf p.146, stc32g-cn.pdf p.112, stc32g-cn.pdf p.95, stc32g-cn.pdf p.783, aht20.pdf p.6
- 模型输出：sufficient=False refused=True citation_valid=0/0
- 答案摘录：无法回答。检索片段中没有任何来自 LT3092 数据手册的内容，也没有给出任何结温 TJ 的计算示例或数值；片段均为 STC32G 系列技术手册与 AHT20 数据手册的内容，与问题无关。


## 6. 失败分析

以下分析基于 `eval_results.jsonl`（最终一次真实全量运行，模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`，temperature=0）逐题复核整理，数字与 `report.md` 一致。

**失败分布（可答题 90 题中 48 题失败）**

| 根因 | 数量 | 分布 |
|---|---|---|
| BM25 未召回 gold 页（top-5 chunk recall@5 = 0） | 28 | simple 16 / multi_hop 8 / table_timing 4 |
| 检索命中部分证据但模型拒答（过度拒答） | 13 | multi_hop 11 / table_timing 2 |
| 答案已给出但有通过校验的引用、关键词未命中 | 6 | simple 6（q015/q016/q031/q038/q039/q040） |
| 模型调用失败（网关返回空 content） | 1 | q085（`model_error`，答案为空） |
| 不可答题 | 30/30 正确拒答 | 0 失败 |

### 1. 中文问句 + 英文手册的 BM25 词法错配（28/48）

- **q007**（simple，gold `bmi088.pdf` p.27）：问题「BMI088 的完整 24-bit SENSORTIME 计数器在溢出前能计数多长时间？」top-5 全部是 `stc32g-cn.pdf` 的定时器/PWM 章节。根因：中文问句的 CJK bigram（计数、数器、溢出、时间）只存在于少数中文手册里，BM25 把这些中文页排得很高；而 "BMI088" 这个词元只出现在 BMI088 手册的前几页，gold 页 p.27 本身不含型号名，被稀释。模型如实拒答。
- **q008**（simple，gold `LSM6DSRTR` 规格书 p.29）：问题「LSM6DSRTR 的开启时间（Ton）是多少？」top-5 只命中该 PDF 的第 1 页（封面参数表），未命中正文 p.29；同时中文 bigram（开启、时间）把 `stc32g-cn.pdf` 拉进 top-5。根因：型号 token 只在文档局部出现，正文页缺少实体锚点；中文词元在英文手册中零匹配。
- **q013**（simple，gold LT3092 规格书 p.15）：「LT3092 数据手册给出的计算示例中，得出的结温 TJ 是多少？」top-5 全是 `stc32g-cn.pdf` / `aht20.pdf`；正文页只有「TJ = 50°C + (1.02W • 30°C/W) = 80.6°C」，不含 "LT3092" 字样。根因同上：没有语义向量或实体扩展，只靠单轮 BM25 无法把“型号 + 中文意图”映射到不含型号名的正文页。
- **q009 / q023 / q034**（可答题但 chunk 未命中 gold 页）：模型仍从同文档其他页（例如 ICM-42688-P p.1 产品特性）答对了部分内容，说明 gold page 在数据手册中往往不是唯一出处，chunk 级 recall 会低估“实际可答性”。

**改进方向**：型号归一与扩展（LSM6DSRTR→LSM6DSR、TPS6302x→TPS63020）、中英术语同义扩展（开启时间→turn-on time）、按文档过滤的混合检索（先实体路由到文档再在文档内检索）、或用 embedding 检索补足词法。

### 2. 多跳需要两条证据同时进入 top-5，缺一条就按规则拒答（multi_hop 19/20 过度拒答）

- **q054**（multi_hop，gold ESP32-S3-WROOM-1 p.19 + ES8316 p.6）：「ESP32-S3 低功耗蓝牙 2 Mbps 发射器增益控制步长」+「ES8316 I2C 写寄存器时 Chip Address 之后的 R/W 位」。top-5 全被 `Espressif-esp32-s3-wroom-1_wroom-1u.pdf` 占满（p.19 命中 2 个 chunk、p.18、p.6、p.20），ES8316 一个片段都没进 top-5；模型明确回答“第一半能答、第二半片段里没有”，拒答。
- **q056 / q060 / q066** 等 11 题同型：gold 页里只有 1 跳进了 top-5，另一跳缺失；模型的 grounding 规则是“证据不全就拒答”，所以全部表现为过度拒答。
- 全量 20 道 multi_hop 中，`hit@5=12/20`（至少命中一跳），`full_hit@5=1/20`（5%，仅 q063 两跳都命中且答对）。根因：单次查询只有 5 个 chunk 预算，多跳两段文本在 BM25 分数上互相竞争，长文档（ESP32-S3 模组、STM32WB、LSM6DSR）尤其容易霸榜。可改进：按跳拆分查询（multi-query / per-document top-k）、对 top-5 做文档级配额（每文档最多 2 个 chunk）、或对 multi-hop 题库用 gold 页对照做诊断（本评测只用独立检索，不看 gold）。

### 3. 关键词字面匹配误伤：语义正确但判错（6 题直接判错 + 2 题同时算在检索未命中里）

- **q015**：模型答「RPROG 应设定为 10K」，关键词要求字面 `RPROG=10K`（带等号）→ 未命中。
- **q016**：模型答「电感 L 标称值为 2.2 µH」，关键词是 `["2.2 µH", "L 2.2 µH"]`；`2.2 µH` 命中、`L 2.2 µH` 因“L”和数值不相邻未命中，导致整题判错（同时该题在第一次运行中因跨行空白被误拒，修正 `locate_quote` 后引用已通过）。
- **q031**（「56 cycles」vs 答案「56 个周期」）、**q038**（关键词 `6 bytes` / `1 byte` vs 答案「6 字节 / 1 字节」）、**q040**（关键词 `1 2 4 8` vs 答案「1、2、4、8」）同型：中文答案翻译或标点差异导致字面串不匹配。
- **q039**（ICM-42688-P）：问题只问 RCOSC 模式下的 ODR uncertainty，gold 引文是「as high as ±8% in RCOSC mode and ±1% in PLL mode」，但出题模型把两个模式的值都放进 `expected_keywords`（`±8%`, `±1%`）；模型答对 ±8% 却因缺 ±1% 被判定错误——属于 AI 起草的关键词集合有歧义/冗余，机器校验只保证“关键词逐字出现在 gold 引文里”，无法发现它超出问题所问。
- 另有 **q009**（答「2K 字节（2 kB）」vs 关键词 `2K byte`）和 **q023**（答「3 线制」vs 关键词 `3-wire I2S`，且该手册原文把 I2S 误写成 I2C）语义上基本正确，也因关键词字面判错，同时归入“检索未命中 gold 页”桶。
- 这些题均已给出通过校验的引用，失败主要来自 `expected_keywords` 的字面串比对和出题关键词缺陷。按 90 道可答题计，关键词口径把本批准确率低估了约 7–9 个百分点（8/90 ≈ 8.9pp 上限）；抽查问答文本确认这些答案在语义上正确。

**改进方向**：题库的 `expected_keywords` 改为“数字+单位 / 型号”标准化值或中文别名集合，并要求所有关键词都是问题所问对象的值；评分器对中文数字单位做同义归一（byte/字节、cycles/周期）；或引入 LLM judge 只做语义复核（需额外成本与校准）。

### 4. 引用校验的严格性：Unicode 异体字导致 1 条合法引用被拒（q082）

- **q082**（table_timing，INA333 p.15）：问题问增益公式里 100 kΩ 的电阻来源。模型给出的 quote 是 `The 100 kΩin Equation 1 ...`，其中 Ω 是 U+03A9（GREEK CAPITAL LETTER OMEGA）；PDF 抽取原文是 `100 kΩin Equation 1 ...`，用的是 U+2126（OHM SIGN）。两者渲染几乎一样，但按字符精确比对不是子串，`verify_citations` 拒绝该引用；由于没有剩余有效引用，`ask.py` 按设计降级为拒答（引用有效率因此为 61/62 = 98.4%）。
- **q087**（table_timing，TPS63020 p.12）：top-1 **页面**命中 gold 页，但命中的 chunk 只包含同一页的 “comp low threshold 2.5%” 段落，包含 “comp high threshold set to typically 3.5% above VOUT nominal” 的相邻段落位于同一页的另一个 chunk 且未进 top-5；模型据片段拒答。说明 **page 级 hit@5 会高估证据可得性**，chunk 级检索粒度同样关键。
- 取舍：严格字面子串校验能挡住改写/编造的引用（本次共拦下 1 条），代价是对 Ω/Ω、µ/μ 这类排版异体字以及跨行空白过于敏感（跨行空白已在 `locate_quote` 中做到空白不敏感并回填原文精确切片；Unicode 异体字尚未做归一，属于已知局限）。

### 5. 模型调用失败 1/120（q085）

- q085（TP4057 充电重充延迟，table_timing）返回 `HTTP 502: API returned empty content`，`finish_reason=length`：该模型的推理内容占用 `max_tokens=3000` 的预算，最终 `content` 为空；评测脚本没有对空 content 做重试，按失败计（模型调用失败率 0.8%）。可改进：把 `max_tokens` 提到 4096 并在空 content/5xx 时重试一次（本次保留失败结果以如实反映链路可靠性）。

### 6. 不可答题（30/30 正确拒答）

- 20 道“语料外器件”题（NE555、LM358、ADC/MCP2515 等 20 个型号在 30 份文档全文中均 0 次出现）+ 10 道“语料内器件但不存在的属性”模板题（单价/库存/交期/报价/批发/含税等词在语料全文中均 0 次出现）。模型全部拒答、未产生引用（30 题 citation_proposed=0）。
- 第 1 次运行时 `q085` 等个别题曾因引用校验失败被降级为拒答；最终运行未出现“有引用但答非所问”的假可答。需要说明：这些不可答题以“明显缺证据”为主，难度低于“语料里有相似器件、需要辨别细微差异”的对抗性不可答题；该能力尚未在更难集合上验证。

### 附：两次真实全量运行对比（同一 120 题、同一模型、temperature=0）

| 指标 | 第 1 次（旧 `locate_quote` 空白敏感） | 第 2 次（最终，空白不敏感 + 回填精确切片） |
|---|---|---|
| 答案准确率 | 46.7%（42/90） | 46.7%（42/90） |
| 不可答拒答率 | 100%（30/30） | 100%（30/30） |
| 过度拒答率 | 44.4%（40/90） | 43.3%（39/90） |
| 引用有效率 | 95.3%（61/64） | 98.4%（61/62） |
| 总成本 USD | 0.0563 | 0.0587 |
| 墙钟耗时 s | 300.4 | 320.9 |

差异来自模型输出非严格确定性 + 引用空白匹配修正（q016/q081 的跨行空白引用现在通过）。
