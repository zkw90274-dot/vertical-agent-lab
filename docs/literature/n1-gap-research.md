# N1 缺口检索笔记：剩余短板的 GitHub 项目与论文（H4/H5 候选草案）

> **后续结果（2026-12-20）**：H4 门禁未过（`multi_hop full_hit@5` 11/20 < 12、gold-quote 2/2 9/20 < 11），按协议未跑全量、代码已恢复；H5 未通过（部分通过：58/90，5/120 失败护栏未过）；H6 未通过（部分通过：62/90，过度拒答 19/90 与引用有效率 97.89% 两护栏未过）。H5/H6 经用户决定保留，当前默认见 `experiments/h6_max_tokens/report.md` 与各预注册 §7（`n1-preregistration-h4.md`、`n1-preregistration-h5.md`、`n1-preregistration-h6.md`）。
>
> 范围：只针对 H2+H3 之后的剩余失败点补充检索与候选设计；不改题库、`eval.py`、`ask.py`、`retriever.py`、`common.py`、预注册或实验产物，不写预注册。配对：`n1-retrieval-notes.md`、`n1-preregistration.md` §6、`n1-preregistration-h3.md` §7、`real_datasheet_qa/experiments/h3_entity_routing/eval_results.jsonl`。

## 0. 检索与核实说明

- 检索日期 2026-12-20。GitHub REST API（`repos/{owner}/{repo}` 取 star/license，`contents`/`trees` 打开 README、源码与提示词）；arXiv API 核对标题/作者/年份/摘要/comment；HyDE、CoVe 出处另经 ACL Anthology 检索核对。OpenAlex / Semantic Scholar / DBLP 当日限流或不可用，未作依据。
- 核实规则：表内仓库与论文均实际打开核实；**star 数为 2026-12-20 查询 GitHub API 所得**；license 取 API `license.spdx_id`（`RAG_Techniques` 另打开 LICENSE 确认非商用自定义许可）。未核实内容见 §7。
- H3 基线（从 `eval_results.jsonl` 重新统计）：准确率 53/90（58.9%），过度拒答 17/90，不可答拒答 30/30，引用有效 95/96；simple 37/50、multi_hop 2/20、table_timing 14/20；可答 90 题检索 hit@5 0.889、full_hit@5 0.778、chunk_recall@5 0.833、doc_recall@5 1.000；multi_hop full_hit@5 8/20、hit@5 18/20、chunk_recall@5 0.65。
- 离线补充核对（不进入 `eval.py` 口径）：用 `common.match_text` 检查 H3 top-5 chunk 是否包含 `questions.jsonl` 的 `gold_quotes`。multi_hop 中两条 quote 都在 top-5 的仅 7/20（q051/q054/q056/q057/q059/q062/q063），至少一条在 16/20；页级 `full_hit@5` 会高估证据覆盖（q061/q068 命中 gold 页但命中错 chunk）。

## 1. 结论摘要（H4/H5 草案与推荐顺序）

**推荐先做 H5（有依据的答案格式），再做 H4（multi_hop 分子查询检索）。** 两者均为单变量、不改评分与题库；H5 零额外调用、直接覆盖 12 道“语义接近但字面缺关键词”的题；H4 只影响 `|M|=2` 的 20 道 multi_hop（实测 120 题中仅这 20 题的 `match_query_docs` 命中 2 个文档，simple/table/unanswerable 均 `|M|≤1`），不触碰 30/30 不可答路径，但多一次 LLM 调用且端到端收益受模型拒答行为限制。

### H5 草案：有依据的答案格式（改 `ask.py::build_messages`）

- **针对**：simple q007/q009/q013/q015/q023/q038/q040；multi_hop q051/q056/q057（quote 已在 top-5）；table_timing q082/q087（共 12 道，语义与引用均接近，仅字面未命中）。
- **改动点**：只改 `real_datasheet_qa/ask.py::build_messages` 的用户提示词块；`SYSTEM_PROMPT`、JSON schema、`verify_citations`、拒答规则、`max_tokens=3000`、检索与 `eval.py` 不动。加入通用要求：①多小问按顺序分项作答；②保留引用片段中的英文原术语、参数标签、表头/行名、数值写法与单位（标签与值一起写；表格多值按原文顺序/格式列出）；③涉及计算写出引用片段中的中间量；④证据不足仍须 `sufficient=false`、`citations=[]`；引用仍须逐字子串并通过校验。**提示词不得含题号或任何 `expected_keywords` 字符串**。
- **预期幅度**：方向为正、零新增调用；可触及上限约 12 题，保守预期 +3~8 题正确（53/90→56~61/90，约 62%~68%）；q039/q043/q054/q055 等标注/来源冲突题不预期被修好（§5）。
- **成本/风险**：调用次数不变（120），延迟基本不变；答案可能变长。风险：面向已知失败编写提示词→关键词迎合/过拟合；答案变长加剧 3000 token 截断/空回复（H3 已有 q059 截断解析失败、q079/q085 因推理耗尽 3000 token 返回空内容）；格式压力可能让模型硬答，须守住不可答拒答 30/30 与引用有效 95/96；温度 0 也不保证确定。
- **门禁**：①静态检查（零成本）：diff 仅 `build_messages`，提示词不含题号/期望关键词，拒答条款与 JSON schema 保留，现有单测通过。②低成本 LLM 门禁：固定 40 题切片=全部 20 道 multi_hop（q051–q070）+ 文件顺序前 10 道 simple（q001–q010）+ 前 10 道 unanswerable（q091–q100）。H3 基线 20/40 正确（8/10、2/20、10/10），multi_hop 过度拒答 11/20，解析失败 1（q059）。草案阈值：切片正确 ≥24/40、simple ≥8/10、unanswerable 10/10、解析+模型错误 ≤1、multi_hop 过度拒答 ≤11/20；通过后 120 题全量确认（阈值以预注册冻结为准）。

### H4 草案：multi_hop 按文档子查询检索（改 `ask.py::answer_question` 检索阶段 + `retriever.py` 新方法）

- **针对**：9 道 `full_hit@5=0` 且过度拒答（q052/q053/q058/q064/q065/q066/q067/q069/q070）、2 道命中 gold 页错 chunk 而拒答（q061：quote 在 `tp4056::p11::c2`，top-5 仅 `p11::c1`；q068：quote 在 TP4057 `p7::c3`，top-5 仅 `p7::c0`）及 q060/q055 等单跳缺失。
- **改动点**：仅当 `match_query_docs` 返回 `|M|≥2` 时（当前=全部 20 道 multi_hop），在 `ask.py::answer_question` 的 `hits = retriever.retrieve(...)` 前加一次 LLM 调用：输入原问题 + 命中文档名，输出 JSON 子查询列表（每文档一条，允许英文术语/原型号），且只可选 `M` 中文档；随后 `retriever.py` 新增 `retrieve_with_doc_queries(question, doc_queries, k=5)`（或等价可选参数）在各文档内用各自子查询跑原 BM25，保持 k=5、k1=1.5、b=0.75、H3 轮询交织与排序；解析失败、缺文档、空子查询**回退 H3 整句检索**。`build_messages`、评分、题库不动。
- **预期幅度**：依据：20/20 multi_hop 均 `|M|=2`，11 道缺第二跳页/正确 chunk；子查询去掉整句中文 bigram 噪声、保留该文档英文术语。检索层预期 `full_hit@5` 8/20→11~14/20，gold-quote 2/2 覆盖 7/20→10~13/20；但 H3 中 `full_hit@5=1` 的 8 题仅 2 题答对（4 缺关键词、2 拒答），端到端 multi_hop 保守预期 2/20→3~5/20，全量约 53/90→54~58/90（每题约 1.1 个百分点，n=20 不稳）。q051/q054/q056/q057 证据已在 top-5，H4 不预期改善；q059 为截断/解析问题，H4 不解决。
- **成本/风险**：仅 20 题各多 1 次 LLM 调用（120→140 次调用，+17% 调用数），全量墙钟预计增加数十秒（H3 平均全流程约 3.0 s/题）。风险：JSON 解析失败（q059 先例，需回退）；子查询偏题漏实体导致检索回退；对 20 道模板化 multi_hop 过拟合；温度 0 波动；若未来不可答题 `|M|≥2` 需防误触发（当前 30 道不可答均 `|M|≤1`，须单测证明分支只在 `|M|≥2` 触发）。
- **门禁**：检索-only，仅对 20 道 multi_hop 各调 1 次分解 LLM（共 20 次，不生成答案），用 `eval.retrieval_metrics` 与离线 gold-quote containment 评估。草案阈值：解析/回退 ≤2/20；`full_hit@5` ≥12/20（≥+4）；gold-quote 2/2 ≥11/20（≥+4）；原 `full_hit@5=1` 跌回 0 不超过 1 题；单测核对 simple/table/unanswerable 检索输出与 H3 完全一致。通过后 120 题全量确认：multi_hop 正确数提升、不可答拒答 30/30、引用有效不降、解析+模型错误不高于基线（1+2）；阈值以预注册冻结为准。

## 2. GitHub 项目表（star/license 取自 GitHub API，2026-12-20）

| 编号 | 仓库（链接） | stars | license | 核心做法（已打开源码/README 核实） | 可借鉴 / 不采用 | 核实 |
|---|---|---|---|---|---|---|
| G1 | [StonyBrookNLP/ircot](https://github.com/StonyBrookNLP/ircot) | 288 | Apache-2.0 | IRCoT 官方实现；`prompts/` 提供上下文+CoT 提示，`commaqa/inference/ircot.py` 按已生成推理生成下一跳查询并迭代检索 | 借鉴“由已得推理生成下一跳查询再检索”；不引入研究评估脚本/检索服务 | API+源码/提示词 |
| G2 | [ofirpress/self-ask](https://github.com/ofirpress/self-ask) | 325 | MIT | 官方代码与数据；demo notebook 用 “Are follow up questions needed here:” 逐步追问，再给 “So the final answer is:” | 借鉴先子问题再综合的骨架；不采用（仅 demo/数据，无引用校验/JSON 约束） | API+README+notebook |
| G3 | [run-llama/llama_index](https://github.com/run-llama/llama_index) | 53,308 | MIT | `SubQuestionQueryEngine` + `question_gen/prompts.py`：给定问题与 tools，输出 JSON 子问题列表，每条绑定 `tool_name`，分发后汇总 | 直接借鉴 H4 的 JSON 输出与“子问题→文档/工具”映射；不引入框架依赖 | API+源码/提示词 |
| G4 | [NirDiamant/RAG_Techniques](https://github.com/NirDiamant/RAG_Techniques) | 30,780 | 自定义非商用（API `NOASSERTION`；LICENSE 为 Custom License Agreement，禁止商业用途） | `all_rag_techniques/query_transformations.ipynb` 含 Sub-query Decomposition 提示词，把复杂查询拆成 2–4 条子查询 | 仅借鉴概念；不复制代码/文本（非商用许可），不采用多框架 notebook 依赖 | API+LICENSE+notebook |
| G5 | [vibrantlabsai/ragas](https://github.com/vibrantlabsai/ragas) | 16,644 | Apache-2.0 | Faithfulness：答案拆 statements，用提示词逐条对照 context 判支持度（`src/ragas/metrics/_faithfulness.py`） | 借鉴“逐条陈述核对证据”与 JSON 结构；不引入依赖（RAGAS 论文已在旧笔记） | API+源码（旧名 explodinggradients/ragas 重定向） |
| G6 | [confident-ai/deepeval](https://github.com/confident-ai/deepeval) | 20,347 | Apache-2.0 | FaithfulnessMetric：从 context 抽 truths、输出抽 claims，生成 `yes/no/borderline`+reason JSON（`templates/generate_verdicts.txt`） | 借鉴“claim+verdict+reason”JSON 模板与逐条校验；不采用重框架 | API+源码/模板 |
| G7 | [567-labs/instructor](https://github.com/567-labs/instructor) | 14,202 | MIT | `instructor/v2/core/retry.py`：捕获 `ValidationError`/`JSONDecodeError` 等，按 `max_retries` 有界重试并把错误反馈模型 | 借鉴“有界重试+错误反馈”处理 JSON 失败；不引入依赖，可手写最小重试 | API+源码 |
| G8 | [mangiucugna/json_repair](https://github.com/mangiucugna/json_repair) | 5,149 | MIT | 修复缺引号/逗号、括号不闭合、截断值等畸形 JSON | 仅作最后兜底；**不作 q059 主修复**（截断输出缺 citations，修 JSON 仍无法过引用校验） | API+README |
| G9 | [princeton-nlp/ALCE](https://github.com/princeton-nlp/ALCE) | 535 | MIT | 官方代码：`prompts/` 带引用作答提示，`eval.py` 用 NLI 模型（`google/t5_xxl_true_nli_mixture`）算 citation recall/precision | 借鉴“每陈述须由引用支撑”与引用质量评测概念；不引入大 NLI 模型依赖 | API+源码/README |
| G10 | [AkariAsai/self-rag](https://github.com/AkariAsai/self-rag) | 2,452 | MIT | 官方实现：reflection tokens 判断是否检索、相关性、支持度与有用性 | 借鉴按需检索/支持度自检概念；不采用（需微调 Llama2 模型，本地网关不可用） | API+README |

## 3. 论文表（新核实且能对应失败例；旧笔记 12 篇不重复）

| 编号 | 标题 / 作者 / 年份 / 出处 | 链接 | 对应失败例 | 可用点 |
|---|---|---|---|---|
| P1 | Least-to-Most Prompting Enables Complex Reasoning in Large Language Models；Zhou et al.；2022 / ICLR 2023 | [arXiv:2205.10625](https://arxiv.org/abs/2205.10625) | multi_hop q052/q055/q064/q065/q066/q067/q069/q070；H5 分项作答 | 拆复杂问题为更简单子问题并顺序求解，支持 H4 子查询与 H5 逐小问作答 |
| P2 | Decomposed Prompting: A Modular Approach for Solving Complex Tasks；Khot et al.；2022 / ICLR 2023 | [arXiv:2210.02406](https://arxiv.org/abs/2210.02406) | multi_hop 双文档题 | 提示分解并委派给专门提示/函数的子任务；对应“每文档一条子查询”的模块化检索 |
| P3 | Adaptive-RAG: Learning to Adapt Retrieval-Augmented LLMs through Question Complexity；Jeong et al.；2024 / NAACL 2024 | [arXiv:2403.14403](https://arxiv.org/abs/2403.14403) | simple 与 multi_hop 的检索策略差异 | 按复杂度选检索策略；本仓库用确定性 `|M|≥2` 路由，不采用其训练分类器 |
| P4 | Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection；Asai et al.；ICLR 2024 | [arXiv:2310.11511](https://arxiv.org/abs/2310.11511) | q061/q068 有页证据却拒答；q051 等支持度 | 反思 token（是否检索/相关/支持/有用）提示按需检索与支持度自检；需微调模型，不直接采用 |
| P5 | Chain-of-Retrieval Augmented Generation (CoRAG)；Wang et al.；NeurIPS 2025 | [arXiv:2501.14342](https://arxiv.org/abs/2501.14342) | q069/q058（两跳均未命中）、q059 | 链式生成子查询并逐步检索；为 H4 提供概念依据（其训练方法不采用） |
| P6 | Query2doc: Query Expansion with Large Language Models；Wang, Yang & Wei；EMNLP 2023 | [arXiv:2303.07678](https://arxiv.org/abs/2303.07678) | simple q007/q013/q023 等中文问句 vs 英文手册错配 | LLM 生成伪文档/扩展词改善词法检索；留作后续独立候选（H6），本轮不做 |
| P7 | Enabling Large Language Models to Generate Text with Citations (ALCE)；Gao et al.；EMNLP 2023 | [arXiv:2305.14627](https://arxiv.org/abs/2305.14627) | H5 的 12 道字面缺关键词题；引用质量 | 答案带可核验引用、citation recall/precision 评测；支持 H5 保留原文术语/逐小问给证据 |
| P8 | Attributed Question Answering: Evaluation and Modeling for Attributed Large Language Models；Bohnet et al.；2022 / arXiv 预印本 | [arXiv:2212.08037](https://arxiv.org/abs/2212.08037) | H5；结论与证据对应 | 答案归属检索证据的评测框架；支持每条结论须由片段支撑的设计 |
| P9 | Chain-of-Verification Reduces Hallucination in Large Language Models；Dhuliawala et al.；Findings of ACL 2024 | [arXiv:2309.11495](https://arxiv.org/abs/2309.11495) | q013/q051 等中间量与标签 | 草稿→核查问题→独立回答→修正；多轮调用本轮不引入，可作 H5 不达标后的候选 |
| P10 | Plan-and-Solve Prompting: Improving Zero-Shot Chain-of-Thought Reasoning by Large Language Models；Wang et al.；ACL 2023 | [arXiv:2305.04091](https://arxiv.org/abs/2305.04091) | H5 提示结构；multi_hop 分步作答 | 提示先制定计划再执行；支持 H5“先分小问再逐项作答”模板（不增加调用） |

## 4. 失败例映射（诚实版）

- **H5 预期改善**：simple q007/q009/q013/q015/q023/q038/q040；multi_hop q051/q056/q057；table_timing q082/q087（共 12 道，均为语义接近、引用有效、仅缺字面关键词）。
- **H5 不预期改善**：q039（问 RCOSC 最高却要求 `±1%`）、q043（p1 的 200mA 与 p16 的 100mA 冲突，答案按 p16 作答）、q054（要求问句未问的 `001000`/`AD0`）、q055（要求问句未问的 `1.19V`/`MIC1P, MIC1N`）——标注/来源问题；q052/q053/q058/q060/q064/q065/q066/q067/q069/q070（证据不在 top-5）；q059（截断解析失败）；q061/q068（引用片段不在 top-5 chunk）；q079/q085（模型空回复）。
- **H4 预期改善检索层**：q052/q053/q055/q058/q060/q064/q065/q066/q067/q069/q070（缺页或缺 quote）+ q061/q068（同页错 chunk，子查询可能命中 `p11::c2`/`p7::c3`）；q059 的 gold quote 本已在命中 chunk 中（离线 2/2），不靠 H4 修，需另行处理截断/重试。端到端仍取决于模型是否作答（H3 中 `full_hit@5=1` 的 8 题仅 2 题答对）。
- **H4 不预期改善**：q051/q054/q056/q057（证据已在 top-5，属 H5/标注层）；simple/table/unanswerable（`|M|≤1`，分支不触发，检索不变）。

## 5. 评测集/标注局限观察（只记录，不改题、不改评分）

1. **q054**：`expected_keywords` 含 `001000`、`AD0`；问句只问 R/W 位，答案 `0` 正确且引用 ES8316 p6 表中行；把表格上下文一并纳入关键词。
2. **q055**：含 `1.19V`、`MIC1P, MIC1N`；问句只问通道编号与差分输入组数，答案“第 15 通道 / 4 组”语义正确；上下文过收。
3. **q056**：含 `ADC High Pass Filter`；问句只问群延迟，答案 `21/fs` 正确；表头行名纳入关键词。
4. **q057**：含 `Default value: 00000000`、`System clock pulse cycle time`、`20 1000 ns`；答案 `00000000`、20 ns/1000 ns 语义正确，失败于未照抄表头/表行格式。
5. **q051**：含 `TA = –40 to 125 °C`、`VOUT=3.3V`；答案给出 125 °C、85 °C、3.3 V 且引用原文，失败于未照抄标签/条件文本。
6. **q039**：问句只问 RCOSC 模式最高值，gold quote 为 “±8% in RCOSC mode and ±1% in PLL mode”；答案 `±8%` 正确，却因关键词同时要求 PLL 的 `±1%` 判错。
7. **q043**：问句问两电阻设定输出电流范围；gold 第 1 页写 “0.5mA and 200mA”，H3 检索到第 16 页 “0.5mA TO 100mA” 并据此作答；文档内部表述冲突 + gold 页选择问题。
8. **页/chunk 粒度**：q059 gold page 标 SIT65 p7，但 gold quote 已出现在 top-5 的 p1/p3 chunk；q061/q068 命中 gold 页但 top-5 未含承载 quote 的 chunk（页级 `full_hit@5` 高估证据覆盖）。
9. **输出预算**：q059 `completion_tokens=3000` 且 JSON 字符串未闭合（`invalid_json: Unterminated string`）；q079/q085 网关报 502 空回复并提示 3000 token 被推理耗尽。加长提示词/逐项引用时需监控该类错误（不与 H5 同批改动）。

## 6. 不建议做的事

- **不改 `expected_keywords`、gold 页或评分口径**：会失去与 H1/H2/H3 的可比性；疑似标注问题只记录，不作改分理由。
- **不在提示词塞题号/期望关键词/按题特判**：对 120 题过拟合，不能推广；H5 只写通用格式要求。
- **不同时改 H4 与 H5（或顺手改 `max_tokens`/检索参数）**：单变量原则，失败无法归因；输出预算与结构化重试另立假设。
- **不放松拒答规则**：H3 过度拒答集中在 multi_hop，主因是证据缺失；放松会威胁 30/30 不可答护栏。
- **不引入 LlamaIndex/Haystack/RAGFlow/LangChain 等重型框架或外部向量库/检索服务**：本仓库为纯 Python+BM25+本地网关，只借 G3/G4 的提示与 JSON 模式；不引入 ALCE 的 T5 NLI 模型或 Self-RAG 微调模型。
- **不用 `json_repair` 代替截断/重试治理**：q059 截断输出无完整 citations，修 JSON 仍无法过引用校验，还可能固化不完整答案。
- **不复用 RAG_Techniques 代码/文本**（非商用许可）；**不引入外部黑盒服务/闭源评测**（不可复现，违背本地实验隔离）。

## 7. 未核实 / 排除项

- **HyDE**（Gao et al., ACL 2023, [arXiv:2212.10496](https://arxiv.org/abs/2212.10496)，ACL Anthology 2023.acl-long.99）：已核实，但依赖稠密向量检索；本仓库无向量库且本轮保持纯 BM25，未采用。
- **ReAct**（Yao et al., ICLR 2023, [arXiv:2210.03629](https://arxiv.org/abs/2210.03629)）：已核实；与旧笔记 A1/A2（Self-Ask、IRCoT）重叠，不重复列入。
- **Self-Ask、IRCoT、MuSiQue、MultiHop-RAG、BM25、BEIR、Query Expansion、MMR、Lost in the Middle、SQuAD 2.0、Zhou 2025、RAGAS**：已在 `n1-retrieval-notes.md` 核实，不重复详述。
- **deepset-ai/haystack**（27,282 stars，Apache-2.0）与 **infiniflow/ragflow**（95,709 stars，Apache-2.0）：仅核实仓库元数据与 README（编排/平台级框架），未做内部源码审计，未发现可直接映射的单变量实现，不纳入主表、不作为方法依据。
- **RAG_Techniques 其它 notebook**（self_rag、adaptive_retrieval 等）：仅确认目录存在，未逐篇核实，且受非商用许可限制，未纳入。
- **OpenAlex / Semantic Scholar / DBLP**：检索当日限流或返回异常，未用于核实；会议出处以 arXiv comment、ACL Anthology 检索结果及仓库 README 引用为准。
- 未克隆或运行任何外部仓库代码，未修改除本文件外的任何文件。
