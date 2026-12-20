# N1 定向文献笔记：数据手册问答的检索、多跳与拒答校准

> 范围：只针对 `real_datasheet_qa` 已确认的失败点做有边界的文献检索与笔记；不改代码、题库、评分口径。
> 配对文件：`docs/literature/n1-preregistration.md`（H1/H2 预注册；结果见其 §6）。
>
> **后续结果（2026-12-20）**：H1 门禁失败（未调用 LLM，代码已回退）；H2 通过；H3 按预注册判为未通过（部分达成，主指标 2 未达阈值）；R10 缺口检索见 `n1-gap-research.md`，H4 门禁未过（代码已恢复），H5/H6 未通过（部分通过）但经用户决定保留，当前默认见 `experiments/h6_max_tokens/report.md` 与 `n1-preregistration-h5.md` / `n1-preregistration-h6.md` §7。详见 `n1-preregistration.md` §6 与 `n1-preregistration-h3.md` §7。

## 0. 检索与核实说明

- 检索日期：2026-12-20。
- 检索方式：Exa 网页检索各方向关键词初筛；再用 WebFetch 打开 arXiv abs 页、ACL Anthology 页、NeurIPS / DOI 落地页，复核标题、作者、年份、出处与摘要原文。正文中的论文数字均来自实际读到的摘要或页面正文。
- 核实规则：标题、作者列表、年份/出处、链接四项与打开页面一致才写入正文；未能核实或未纳入的条目列在第 6 节，不进正文。
- 与 `docs/REPORT.md` 的关系：报告 §6.2 / §11 已引用 τ-bench（pass^k），本轮 12 篇与报告现有引用无重叠，不重复推荐。

## 1. 结论摘要（先看这里）

1. **最值得先试的是 H1b：文档级配额（每文档最多 2 个 chunk，top-5 总预算不变）**，只改 `real_datasheet_qa/retriever.py` 的 `DatasheetRetriever.retrieve`。依据：`eval_results.jsonl` 的 20 道 multi_hop 中，15 题 top-5 存在单文档 ≥3 个 chunk、6 题单文档占满 5 席（q054/q055/q065/q066/q067/q068），直接对应 `failure_analysis.md` §2「长文档霸榜、第二跳被挤出 top-5」。改动零 LLM 成本、确定性，不改 BM25 打分。
2. **H1a（查询拆解 / 子查询并集）方向正确，但本轮不先做**：Self-Ask 与 IRCoT 支持「多跳需要子查询或交替检索」，但它要么多一次 LLM 调用（成本、延迟、非确定），要么依赖中文问句连接词切分（20 道 multi_hop 高度模板化，规则易过拟合且可能伤 simple）。留作 H1b 失败后的独立实验。
3. **第二个值得做的是 H2：引用校验的 Unicode 兼容归一**（改 `real_datasheet_qa/common.py::locate_quote`：两端对 Ω/Ω、µ/μ 等兼容字符归一后再做空白不敏感子串匹配，命中后仍返回 page_text 原始精确切片）。这是全量结果里唯一由引用校验直接造成的拒答（q082：U+03A9 vs U+2126），确定性可复现；预计准确率 46.7%→47.8%（43/90）、过度拒答 43.3%→42.2%（38/90）、引用有效率 98.4%→100%（62/62），不可答拒答 30/30 不变。
4. **不要做「放松拒答提示」**：39 例过度拒答中，34 例模型未提出任何引用（top-5 没有可支撑证据），4 例只答出一跳并附有效引用（q060/q067/q068/q070），1 例是 q082 的引用校验问题。过度拒答的主因在检索证据缺失（H1），不在拒答阈值；提示层要求「证据不全也要答」最多把 `refused` 标志改小，无法把缺关键词的答案变成正确，还会威胁 30/30 的不可答拒答。
5. **最大的失败桶其实不在多跳**：28/48 失败是 BM25 中文问句 vs 英文手册的词法错配（`failure_analysis.md` §1，q007/q008/q013）。查询扩展（B3）与按型号路由到文档是 H1/H2 之后的下一优先级；本轮不混入，以保持单变量。

## 2. 论文清单

### A. 多跳检索

| 编号 | 标题 | 作者 / 年份 / 出处 | 链接 | 对应失败 | 一句话方法 |
|---|---|---|---|---|---|
| A1 | Measuring and Narrowing the Compositionality Gap in Language Models | Press et al., 2023, Findings of EMNLP | [arXiv:2210.03350](https://arxiv.org/abs/2210.03350) / [ACL](https://aclanthology.org/2023.findings-emnlp.378/) | multi_hop full_hit@5 0.05；q054 | self-ask：先自问自答子问题再给最终答案 |
| A2 | Interleaving Retrieval with Chain-of-Thought Reasoning for Knowledge-Intensive Multi-Step Questions | Trivedi et al., 2023, ACL | [arXiv:2212.10509](https://arxiv.org/abs/2212.10509) / [ACL](https://aclanthology.org/2023.acl-long.557/) | q054；multi_hop 过度拒答 95% | IRCoT：检索与 CoT 句子交替，用已推导内容决定下一步检索 |
| A3 | MuSiQue: Multihop Questions via Single-hop Question Composition | Trivedi et al., 2022, TACL | [arXiv:2108.00573](https://arxiv.org/abs/2108.00573) / [ACL](https://aclanthology.org/2022.tacl-1.31/) | multi_hop hit@5 0.60 vs full_hit@5 0.05 | 自底向上组合相连的单跳问题并过滤捷径，构造必须多跳的题 |
| A4 | MultiHop-RAG: Benchmarking Retrieval-Augmented Generation for Multi-Hop Queries | Tang & Yang, 2024, arXiv 预印本 | [arXiv:2401.15391](https://arxiv.org/abs/2401.15391) | 多跳证据检索口径；unanswerable 30/30 | RAG 多跳基准：四类查询（含 null）与 MAP@K/MRR@K/Hit@K |

### B. 检索与上下文组织

| 编号 | 标题 | 作者 / 年份 / 出处 | 链接 | 对应失败 | 一句话方法 |
|---|---|---|---|---|---|
| B1 | The Probabilistic Relevance Framework: BM25 and Beyond | Robertson & Zaragoza, 2009, Found. Trends IR | [DOI](https://doi.org/10.1561/1500000019) | 28/48 BM25 未召回；q007/q013 | BM25/BM25F 的概率相关性框架与参数化综述 |
| B2 | BEIR: A Heterogeneous Benchmark for Zero-shot Evaluation of Information Retrieval Models | Thakur et al., 2021, NeurIPS D&B | [arXiv:2104.08663](https://arxiv.org/abs/2104.08663) / [NeurIPS](https://datasets-benchmarks-proceedings.neurips.cc/paper/2021/hash/65b9eea6e1cc6bb9f0cd2a47751a186f-Abstract-round2.html) | anti-pattern：无证据换向量库 | 18 个零样本 IR 数据集；BM25 是稳健基线 |
| B3 | Query Expansion by Prompting Large Language Models | Jagerman et al., 2023, arXiv 预印本 | [arXiv:2305.03653](https://arxiv.org/abs/2305.03653) | 28/48 中英词法错配；q007/q013 | 用 LLM 扩展查询词（原查询重复 5 次加权） |
| B4 | The Use of MMR, Diversity-Based Reranking for Reordering Documents and Producing Summaries | Carbonell & Goldstein, 1998, SIGIR | [DOI](https://doi.org/10.1145/290941.291025) | q054/q055/q066 单文档霸榜 | MMR：在相关性上减去冗余度做多样性重排 |
| B5 | Lost in the Middle: How Language Models Use Long Contexts | Liu et al., 2024, TACL | [arXiv:2307.03172](https://arxiv.org/abs/2307.03172) / [DOI](https://doi.org/10.1162/tacl_a_00638) | 关联弱（当前仅 5 个短 chunk） | 相关信息在长上下文首尾最好、中部显著退化 |

### C. 拒答 / 选择性预测 / 校准

| 编号 | 标题 | 作者 / 年份 / 出处 | 链接 | 对应失败 | 一句话方法 |
|---|---|---|---|---|---|
| C1 | Know What You Don't Know: Unanswerable Questions for SQuAD | Rajpurkar et al., 2018, ACL | [arXiv:1806.03822](https://arxiv.org/abs/1806.03822) / [ACL](https://aclanthology.org/P18-2124/) | unanswerable 30/30；拒答边界 | SQuAD 2.0：对抗性不可答问题，要求系统会弃答 |
| C2 | Do Retrieval Augmented Language Models Know When They Don't Know? | Zhou et al., 2025 (arXiv) / AAAI 2026 | [arXiv:2509.01476](https://arxiv.org/abs/2509.01476) | 过度拒答 39/90；q060/q067/q068/q070 | 研究 RALM 在有无相关上下文下的校准与 over-refusal |

### D. RAG 评测口径

| 编号 | 标题 | 作者 / 年份 / 出处 | 链接 | 对应失败 | 一句话方法 |
|---|---|---|---|---|---|
| D1 | RAGAS: Automated Evaluation of Retrieval Augmented Generation | Es et al., 2024, EACL Demo | [arXiv:2309.15217](https://arxiv.org/abs/2309.15217) / [ACL](https://aclanthology.org/2024.eacl-demo.16/) | 关键词字面误伤 6 题；q087 chunk 粒度 | 无参照 LLM 指标：Faithfulness、Answer Relevance、Context Relevance |

## 3. 逐篇三行说明

**A1 Self-Ask（Press et al. 2023）**
- 问题/方法：测量「组合性差距」，并用 elicitive prompting（含 self-ask）让模型先提出并回答后续子问题，再给最终答案；带/不带搜索引擎均可。
- 对应失败：multi_hop `full_hit@5=0.05`（仅 q063 两跳齐全）；q054 第二跳 ES8316 完全未进 top-5。
- 可检验改动 + 预测（作为 H1a，本轮不跑）：在 `ask.py::answer_question` 检索前用一次 LLM 调用把问题拆成 2 个子查询并做并集检索（总预算仍 5 chunk）；若两跳独立检索，预测 multi_hop full_hit@5 0.05→≥0.30，但每题多 1 次 LLM 调用（成本约 +$0.01–0.02，延迟上升），且需重新固定拆解提示。

**A2 IRCoT（Trivedi et al. 2023）**
- 问题/方法：单轮 retrieve-and-read 对多步问答不够，因为「该检索什么」取决于已推出的中间结论；IRCoT 让检索与 CoT 句子交替进行。摘要报告 GPT-3 下检索最高提升 21 点、下游 QA 最高提升 15 点（HotpotQA、2WikiMultihopQA、MuSiQue、IIRC）。
- 对应失败：q054 的 top-5 全被 ESP32-S3 占满（检索被问题前半段主导），单一查询无法根据第一跳结果产生第二跳查询；multi_hop 过度拒答 95%。
- 可检验改动 + 预测（H3 方向，本轮不做）：在 `ask.py::answer_question` 做两轮检索（第一轮取 top-2，第二轮用「原问题 + 第一轮命中上下文中的实体/关键词」再检索），预测 multi_hop full_hit@5 ≥0.40，成本上限约翻倍（≤$0.12/120 题），属于比 H1b 更大的改动。

**A3 MuSiQue（Trivedi et al. 2022）**
- 问题/方法：已有跨跳基准常可被捷径解出；MuSiQue 自底向上组合彼此依赖的单跳问题，并加强过滤，使多跳推理成为必需。
- 对应失败：本仓库 multi_hop `hit@5=0.60` 但 `full_hit@5=0.05`，说明「只命中一跳」不等于可答；与 `failure_analysis.md` §2 的 11 题一跳缺失一致。
- 可检验改动 + 预测：不改代码；为 H1b 提供指标依据——必须以 `full_hit@5` 为主指标（而非 `hit@5`）。预测 H1b 若有效，应表现为 `full_hit@5` 上升 +0.25 以上而 `hit@5` 基本不变（把部分命中转为全命中）。

**A4 MultiHop-RAG（Tang & Yang 2024）**
- 问题/方法：面向 RAG 的多跳基准（609 篇英文新闻、2,556 条查询），定义 inference / comparison / temporal / null 四类查询；证据检索用 MAP@K、MRR@K、Hit@K 评估，并显示现有 embedding 模型与 LLM 在多跳查询上明显欠佳。
- 对应失败：本仓库 multi_hop 多为 comparison 型双实体题（q051/q052/q054/q056 等），gold 两页对应多条证据；其 null 查询与我们的不可答 30 题同构（应拒答而非硬答）。
- 可检验改动 + 预测：不改代码；H1b 结果中同时报告 multi_hop `full_hit@5`（全部证据进入 top-5）与 `hit@5`，并核对不可答拒答不掉。预测：配额能提升证据齐全率；若 null 类不可答题拒答 <30/30，则视为护栏失败。

**B1 BM25 and Beyond（Robertson & Zaragoza 2009）**
- 问题/方法：系统阐述概率相关性框架（BIM、相关反馈、BM25、BM25F），说明词频饱和与长度归一（k1、b）等建模假设及参数作用。
- 对应失败：本仓库 BM25 是唯一检索器；q007（gold 页无型号词元，被 stc32g-cn 中文 bigram 压过）、q013（正文页不含 LT3092）是词法结构上限，不是 k1/b 参数能修的；28/48 失败属此类。
- 可检验改动 + 预测：不建议调 k1=1.5 / b=0.75（在同一 120 题上调参=过拟合本评测集）；H1b 只把 `BM25Index.search` 候选深度从 5 提到 50 再做配额，不改打分公式，保证归因干净。

**B2 BEIR（Thakur et al. 2021）**
- 问题/方法：构建 18 个异构零样本 IR 基准评估 OOD 泛化，摘要结论为「BM25 是稳健基线，reranking 与 late-interaction 模型平均零样本表现最好」。
- 对应失败：`failure_analysis.md` §1 提到「或用 embedding 检索」；但中文问句对英文手册属于域外场景，直接换向量库缺乏本域证据，且会同时改变检索器与成本结构。
- 可检验改动 + 预测：本轮不做；若未来引入 dense/rerank，必须跑同一 120 题并与 BM25 基线对比。预测：dense 可能改善 q007/q013 类词法错配，但需嵌入模型与索引重建成本，不能与 H1b 混为一次实验。

**B3 Query Expansion by Prompting LLMs（Jagerman et al. 2023）**
- 问题/方法：让 LLM 为查询生成扩展词后再做词法检索，并把原查询重复 5 次以保持原词权重；在 MS-MARCO passage 开发集上评估 Recall@1K、MRR@10、nDCG@10。
- 对应失败：28/48 失败的根因（§1）：中文 bigram（计数/溢出/开启/时间/结温）在英文手册中零匹配，而型号词只出现在封面；q007、q008、q013 是典型。
- 可检验改动 + 预测（H3 方向，本轮不做）：在 `ask.py` 检索前增加一次「中文→英文术语 + 型号归一」查询扩展（如 开启时间→turn-on time、LSM6DSRTR→LSM6DSR），预测 simple `hit@5` 0.660→≥0.80、总体准确率 46.7%→≥55%；每题多一次 LLM 调用，成本约增加 $0.01–0.03。需单独预注册。

**B4 MMR（Carbonell & Goldstein 1998）**
- 问题/方法：Maximal Marginal Relevance 在重排中把查询相关性与信息新颖性结合，减少返回结果的冗余；摘要指出其在多文档摘要中优势最明显。
- 对应失败：q054（5/5 chunk 全来自 ESP32-S3，ES8316 片段 0 个）、q055（5/5 来自 stc32g-cn）、q066；20 道 multi_hop 中 15 题 top-5 单文档 ≥3 chunk、6 题占满 5 席（`eval_results.jsonl` 复核）。
- 可检验改动 + 预测：H1b 用「每文档最多 2 个 chunk」这一无需相似度计算的离散版多样性约束，改动只在 `retriever.py::DatasheetRetriever.retrieve`；预测 multi_hop full_hit@5 0.05→≥0.30，LLM 成本不变，检索延迟仍在毫秒级。

**B5 Lost in the Middle（Liu et al. 2024）**
- 问题/方法：在多文档问答与键值检索中，相关信息位于上下文开头或结尾时表现最好，位于中部时显著退化，即使长上下文模型也如此。
- 对应失败：本仓库 top-5 共 5 个 500–800 字符 chunk，上下文很短；过度拒答的 39 题里 34 题是证据缺失而非证据被埋没，故该文与现有失败对应较弱。
- 可检验改动 + 预测：本轮不做；若 H1b 成功，可低优先级尝试把「每个命中文档的最高分 chunk」放到 S1 与 S5 两端（只改 `build_context` 排序），预计差异 ≤2–3 题，不作为主实验。

**C1 SQuAD 2.0（Rajpurkar et al. 2018）**
- 问题/方法：在 SQuAD 上加入 5 万余条由众包者对抗性编写的不可答问题，要求系统在段落无答案时弃答；摘要报告强模型在 SQuAD 86% F1、在 SQuAD 2.0 仅 66% F1。
- 对应失败：本仓库 30/30 不可答拒答正确，但 `failure_analysis.md` §6 自己说明这些题是「明显缺证据」，难度低于对抗性不可答题；拒答能力本质靠「无证据即拒答」的护栏。
- 可检验改动 + 预测：不改代码、不改题库；H2 的硬性护栏是这条能力不得下降（30/30）。预测：若在提示里放宽拒答，不可答拒答率会下行，属于用本项换过度拒答的不划算交易。

**C2 Do RALMs Know When They Don't Know?（Zhou et al., AAAI 2026）**
- 问题/方法：考察 RALM 在不同内外部知识状态下的校准（摘要：检索文档不相关时仍会拒答本来可答的问题，即 over-refusal）；in-context fine-tuning 可缓解 over-refusal，但拒答变好不等于校准或准确率更高；最后提出简单的拒答机制以平衡拒答与正答。
- 对应失败：本仓库过度拒答 39/90（43.3%），但逐题复核显示 34 例无任何引用、4 例仅一跳有有效引用（q060/q067/q068/q070）、1 例 q082 被引用校验误拒——即 over-refusal 主要是证据缺失的后果而非阈值过严。
- 可检验改动 + 预测：支持 H2 只做引用兼容归一（不碰 sufficient 判定）；预测该改动使 q082 转正确，准确率 46.7%→47.8%、过度拒答 43.3%→42.2%、不可答拒答保持 30/30。若未来引入置信度/自一致性信号（需多次采样），需另立预注册。

**D1 RAGAS（Es et al. 2024）**
- 问题/方法：提出无人工参照的 RAG 自动评测指标，演示论文列出 Faithfulness（答案是否被上下文支撑）、Answer Relevance（是否切题）、Context Relevance（检索上下文是否聚焦）三项（注：context precision/recall 未在该论文中核实到，正文不引用）。
- 对应失败：q015/q016/q031/q038/q039/q040 语义正确但关键词字面不匹配（§3，按 90 题计低估约 7–9pp）；q087 页面命中但 chunk 只覆盖同页另一段落（§4）；关键词+子串校验无法衡量语义忠实度。
- 可检验改动 + 预测：本轮不改评分器（预注册冻结口径）；仅用其三维度设计后续人工/LLM 复核表，作为 H1 报告的辅助分析。预测：judge 化的 faithfulness/relevance 可识别那 6 题语义正确，但需额外 LLM 成本与校准，不能替代现有口径做前后对比。

## 4. 两个预注册实验的取舍理由

- **H1 选 H1b（文档级配额）而非 H1a（查询拆解）**：现有逐题结果已显示多跳失败与「单文档占满 top-5」强相关（15/20 题单文档 ≥3 chunk、6/20 题占满 5 席；q054 的 ES8316 零命中），配额是直接针对该机制的零成本、确定性、单函数改动；文献中 MMR（B4）为多样性重排提供方法依据，MultiHop-RAG（A4）与 MuSiQue（A3）支持以「全部证据齐备」（full_hit@5）为口径。H1a 虽受 Self-Ask（A1）与 IRCoT（A2）支持，但要么加一次 LLM 调用、要么写问句切分规则（本题库 20 道 multi_hop 模板化，容易过拟合，且规则会作用于 simple/table_timing），不适合作为第一刀。
- **H2 选引用兼容归一、不做提示放松**：引文校验是全量结果里唯一确定性缺陷（q082：U+03A9 vs U+2126；`match_text` 已有 Ω/Ω/µ/μ 归一，但 `locate_quote` 没有）；而过度拒答 39 例中 34 例无任何引用，说明提示放松没有证据基础（C2 也表明拒答变好 ≠ 校准或准确率更高），且威胁 C1 要求的 30/30 不可答拒答。关键词字面误伤的 6 题（§3）需要改评分器同义归一或提示改变输出语言，属另一个变量，本轮不并入。
- **为什么值得各跑一次全量**：单次 120 题成本 $0.0587、墙钟 320.9 s（`report.md` §0），两次合计 < $0.12 / 约 11 分钟；H1 的检索指标可用 `eval.py --dry-run` 零成本预检，H2 改动确定且仅作用于引用校验。

## 5. 不建议做的事（反模式）

- **无证据换向量库 / embedding**：会同时改变检索器、索引与成本，无法归因；BEIR（B2）只说明要按目标域评测，不能证明本域上 dense 一定更好。
- **一次改两个变量**（如同时做配额 + 查询扩展，或 H1 + H2 合并跑）：结果无法拆分，违背预注册。
- **为读论文而读论文**：本笔记中的 B5、D1 等仅作背景/后续观测，不进本轮改动；L2（词法错配）与 L3（关键词字面）是另外两个大桶，但不在 H1/H2 中硬塞。
- **改题库、改 `expected_keywords`、改评分口径**：会破坏与 46.7% 等基线数字的可比性；本轮冻结 `questions.jsonl` sha256 与评分器。
- **在同一 120 题上反复调参直到达标**（如把 quota 从 2 改 3、再改 1；或改 k1/b）：属于对评测集过拟合，应把失败写进报告而不是迭代凑数。
- **把文献里的数字当成本仓库结论**：论文数字只用于机制判断；本仓库结论只认自己跑出的 120 题全量结果。

## 6. 未核实/被排除的条目

| 条目 | 核实状态 | 未纳入原因 |
|---|---|---|
| HotpotQA（Yang et al., EMNLP 2018，[arXiv:1809.09600](https://arxiv.org/abs/1809.09600) / [ACL D18-1259](https://aclanthology.org/D18-1259/)） | 已核实 | 12 篇上限；多跳评测思想已由 MuSiQue / MultiHop-RAG 覆盖，其 supporting-facts 口径与本仓库 `gold_pages` + `full_hit@5` 同源 |
| 2WikiMultiHopQA（Ho et al., COLING 2020，[arXiv:2011.01060](https://arxiv.org/abs/2011.01060) / [ACL](https://aclanthology.org/2020.coling-main.580/)） | 已核实 | 数据集论文，与 MuSiQue 重叠；不影响本轮改动 |
| ARES（Saad-Falcon et al., NAACL 2024，[arXiv:2311.09476](https://arxiv.org/abs/2311.09476) / [ACL](https://aclanthology.org/2024.naacl-long.20/)） | 已核实 | 需训练轻量 judge + PPI，本仓库 120 题规模与成本不匹配 |
| Evaluating Retrieval Quality in Retrieval-Augmented Generation（Salemi & Zamani, SIGIR 2024，[DOI](https://doi.org/10.1145/3626772.3657957)） | 已核实（ACM DL 检索结果） | 逐文档 LLM 判分成本高；本轮沿用既有 recall/hit/full_hit 口径 |
| Selective Classification for Deep Neural Networks（Geifman & El-Yaniv, NeurIPS 2017，[arXiv:1705.08500](https://arxiv.org/abs/1705.08500)） | 已核实 | 仅借用 risk–coverage 视角说明「放松拒答=用不可答拒答换过度拒答」不划算，未作为改动依据 |
| τ-bench / pass^k | 已核实 | `docs/REPORT.md` §6.2 / §11 已引用，本轮不重复推荐 |
| RAGAS 的 context precision / context recall | 未核实到一手论文 | 未在 EACL 2024 演示论文（2024.eacl-demo.16）中核实到；正文不引用 |
