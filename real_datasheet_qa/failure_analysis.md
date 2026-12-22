> 说明（2026-12-20 补充）：本文件正文分析的是 **H2/H3 之前的原始基线运行**（42/90）。当前默认流程（H2+H3+H5+H6 之后）结果见 `experiments/h6_max_tokens/report.md` 与 `docs/literature/n1-preregistration-h6.md` §7；H3 之后结果见 `experiments/h3_entity_routing/report.md` 与 `docs/literature/n1-preregistration-h3.md` §7。文末「H3 之后剩余失败概览」「H6 之后剩余失败概览」为补充，原分析未改写。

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

### 附：H3 之后剩余失败概览（2026-12-20）

基于 `experiments/h3_entity_routing/eval_results.jsonl`（120 题全量，有效运行、退出码 0）与 `docs/literature/n1-preregistration-h3.md` §7，仅记录已核实数字：

- 总览：可答题准确率 53/90（58.9%）；过度拒答 17/90（18.9%）；不可答拒答 30/30；引用有效率 95/96（98.96%，被拒 1 条 q063 S1）。
- 过度拒答 17 例分布：simple 4（q012、q014、q028、q046）/ multi_hop 11（q052、q053、q058、q061、q064、q065、q066、q067、q068、q069、q070）/ table_timing 2（q084、q086）。
- multi_hop 准确率 2/20（10.0%）：`full_hit@5` 已达 8/20（q051、q054、q056、q057、q061、q062、q063、q068），其中仅 q062、q063 转为正确；q051、q054、q056、q057 已作答但 `kw_ok=false`（缺 1–3 个关键词，关键词字面未命中）；q061、q068 虽 top-5 含双 gold 页仍过度拒答。未 full_hit 的 12 题中：q052、q053、q058、q064、q065、q066、q067、q069、q070 过度拒答；q055、q060 作答但 `kw_ok=false`；q059 解析失败（invalid_json，输出截断）。
- 模型调用失败 2/120（1.67%）：q079、q085（HTTP 502 empty reply，均为 table_timing）。
- 分类型过度拒答：simple 4/50、multi_hop 11/20、table_timing 2/20。
- 引用被拒 1 条：q063 S1（`Accumulated jitter on 56 cycles(4) - - ±0.25(2) - ns` 非所引页原文连续子串，该题仍判正确）。

### 附：H6 之后剩余失败概览（2026-12-20）

基于 `experiments/h6_max_tokens/eval_results.jsonl`（120 题全量，有效运行、退出码 0）与 `docs/literature/n1-preregistration-h6.md` §7，仅记录已核实数字：

- 总览：可答题准确率 62/90（68.9%）；不可答拒答 30/30；引用有效率 93/95（97.89%，被拒 2 条：q054 S2、q063 S1）；解析失败 0；模型调用失败 1/120（q085，0.83%）。
- 剩余可答失败 28 题 = 过度拒答 19 + 未拒答但缺关键词 8 + 模型错误 1：
  - 过度拒答 19：simple 4（q012、q014、q028、q046）/ multi_hop 11（q052、q053、q058、q061、q064、q065、q066、q067、q068、q069、q070）/ table_timing 4（q079、q084、q086、q090）。
  - 未拒答但缺关键词 8：simple 3（q013 缺 `1.02W`、q016 缺 `L 2.2 µH`、q043 缺 `200mA`）/ multi_hop 5（q054 缺 `001000, AD0`；q055 缺 `1.19V, MIC1P, MIC1N`；q056 缺 `ADC High Pass Filter`；q057 缺 `MAG_OFFY_[7:0], Default value: 00000000, 20 1000 ns`；q060 缺 `VIN = 36V`）。
  - 模型错误 1：q085（table_timing，模型调用失败，`tRECHG, 200` 未命中）。
- 被拒引用 2 条：q054 S2（ES8316.pdf p.6）与 q063 S1（STM32WB.pdf p.128），均为所引页原文非连续子串。
- 分类型准确率：simple 43/50（86.0%）、multi_hop 4/20（20.0%）、table_timing 15/20（75.0%）。

### 附：H6 剩余失败对照 RAG 七类故障点（2026-12-22）

> 七类来自 Barnett et al., *Seven Failure Points When Engineering a RAG System*（arXiv:2401.05856）：FP1 Missing Content、FP2 Missed the Top Ranked Documents、FP3 Not in Context（consolidation 限制）、FP4 Not Extracted、FP5 Wrong Format、FP6 Incorrect Specificity、FP7 Incomplete（原文用词 Incomplete）。下面按 H6 `eval_results.jsonl` 的检索字段与拒答/作答状态做机械分组（不改评分）。

| 分组（H6） | 题数 | 题号 | 最接近的故障点 | 建议方向 |
|---|---|---|---|---|
| 拒答且 top-5 不含 gold 页（hit@5=0） | 6 | q012、q028、q058、q069、q079、q084 | FP1 缺失内容 / FP2 漏掉排名靠前文档 | 检索覆盖（实体路由误伤、查询改写、混合检索/重排） |
| 拒答且 hit@5=1、full_hit@5=0（证据不完整） | 7 | q052、q053、q064、q065、q066、q067、q070 | FP3 未进上下文（两跳只拿到一跳） | 多跳检索/上下文扩展；H4 子查询门禁未过，需新预注册 |
| 拒答但 full_hit@5=1（证据在上下文里仍拒答） | 6 | q014、q046、q061、q068、q086、q090 | FP4 未抽取（模型层） / FP7 回答不完整 | 提示词/答案格式（H5 已做一轮）、模型拒答策略评估 |
| 作答但缺关键词且 full_hit@5=1 | 5 | q013、q016、q054、q056、q057 | FP6 特异性不符（含关键词字面/标注冗余） | 关键词评分/标注复核（q055 类异常）；答案表达 |
| 作答但缺关键词且 full_hit@5=0 | 3 | q043、q055、q060 | FP1/FP3 证据不足 + FP7 不完整 | 检索 + 拒答校准；q055 关键词标注异常 |
| 模型调用失败 | 1 | q085 | 不在七类内（系统/生成长度截断） | 客户端重试 + 输出预算（H6 已将 max_tokens 提到 4096） |

- 合计 6+7+6+5+3+1 = 28 = 过度拒答 19 + 作答缺关键词 8 + 模型错误 1。
- 被拒引用 2 条（q054 S2、q063 S1）属引文生成/定位格式问题（接近 FP5 Wrong Format 的引用变体），按规则丢弃但不改变判定（q063 仍正确）。
- 说明：这是按现有字段的机械归类，一题可能跨多类（例如 FP3 与 FP7 同时存在）；未在失败题上追加调参，避免对同一 120 题进一步过拟合。
- 区间与配对检验从已提交 JSONL 复算，见 `stats_intervals.md`（Wilson 95% CI 与原始基线→H6 配对 McNemar p≈1.1e-5）。
