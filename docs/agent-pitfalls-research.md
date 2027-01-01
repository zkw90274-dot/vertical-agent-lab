# Agent 工程常见坑与优化手法：深度调研与项目覆盖矩阵

> 调研日期：2026-12-22（检索与核实均在此日）
> 范围：LLM / 垂类 Agent 从立项、上下文、提示与工具、RAG、评测、可靠性、成本延迟、安全护栏到部署运维的常见坑与常用优化手法。
> 方法：一手论文（arXiv API 按 ID 核实标题/日期/摘要）、官方文档与规范（HTTP 200 + 正文核实）、一手工程博客（正文核实）、GitHub（API 核实 star/license/最近推送）。厂商文档中的收益数字一律标注【厂商报告】。
> 配对：`docs/REPORT.md`（v4）、`docs/literature/n1-retrieval-notes.md`、`docs/literature/n1-gap-research.md`、`docs/VERIFICATION.md`、`docs/LOG.md`。
> 说明：本文主体为调研、覆盖盘点与补强建议；文中标注 R13 的 P0/P1 落地与覆盖矩阵更新见 `docs/VERIFICATION.md` §16，2026-12-24 的 P1/P2 round-2 结果见 §24。未核实内容见 §7。

## 0. 结论摘要

**这个项目在"评测纪律"和"安全底线"上已经明显强于一般练手项目**：预注册 + 门禁 + 冻结题库/评分（N1 H1–H6）、退化基线、过度拒答与引用有效率护栏、引用原文子串校验（含 Unicode 兼容归一）、pass^k / Fisher / bootstrap、失败分析、最坏情况演练（注入/工具失败/模型超时/预算/未确认写）、依赖锁定与文档一致性脚本、数据合规（PDF 不入库、短引用、无个人路径）。这些恰好是多数 Agent 项目最缺的部分。

**差距集中在"运行时韧性"和"工程化收口"**：

| 排序 | 差距 | 典型证据 | 建议 |
|---|---|---|---|
| 1 | `docs/architecture.md` 仍是空白模板 | 文件开头自述"尚未按实际实现重写" | P0：按实际代码重写（组件、数据流、关键决策、失败处理、安全边界） |
| 2 | LLM 客户端没有重试/退避/抖动/总时限 | `shared/llm.py` 只有 30 s HTTP 超时与错误映射；week01 只提示 429/5xx | P1：有界重试 + full jitter + 遵守 Retry-After + 只重试可重试错误 + 重试预算，配 mock 单测 |
| 3 | 提示注入防护偏薄：正则扫描只覆盖工具参数 | `week09/guardrails.py` 的 `INJECTION_PATTERNS` 只扫工具调用参数；无"检索内容/工具输出是不可信数据"的隔离与测试 | P1：数据/指令分层（定界/spotlighting 思路）+ 间接注入测试 + 工具输出注入用例 |
| 4 | 评测卫生的"最后一公里"：N1 无独立留出集、单次运行、无区间；LLM 裁判无偏差探针 | `real_datasheet_qa/README.md` 诚实披露题库 AI 起草未逐条复核、同一 120 题多次尝试；`week07/semantic_judge.py` 无位置/冗长偏差测试 | P1：用现有 JSONL 复算 Wilson/bootstrap CI 与配对 McNemar；写 v0.2 留出集协议；裁判偏差探针 |
| 5 | 服务层没有认证/限流/TLS/请求上限；trace 保存原始问答 | `week12/final_report.md` §7 自述"未做鉴权、限流、TLS、多租户"；`week11/service.py` trace 含 question 原文 | P1：最小 API key、每客户端限流、请求体上限、trace 可配置脱敏/保留期 |
| 6 | 工具结果/可变上下文没有系统治理（pivot：滚动摘要、进度文件、工具结果清理） | 单轮服务不需要长任务 harness，但项目没有一处演示 compaction/结构化笔记；`week10` 缓存无 TTL/租户键 | P2：文档说明为何暂缓；若要补，做最小"进度文件 + 压缩"复现实验 |
| 7 | MCP/工具安全供应链未覆盖 | MCP 已迁 2026-07-28 规范（好），但无工具描述漂移/投毒/钉住测试 | P1/P2：工具描述快照哈希 + 变更告警测试（对应 Invariant 的 tool poisoning / rug pull） |
| 8 | 成本/延迟优化只做了本地一层 | week10 有缓存/路由/上下文裁剪/预算消融；无 prompt caching、批处理、级联、流式 | P2：先确认网关是否支持 provider prompt cache，再决定是否做实测 |

**建议节奏**：先做 P0（文档收口，小时级）→ 再做 P1 的四项可执行补强（每项 0.5–1 天、带离线测试、不触碰 N1 评分口径）→ P2 里只选"能用现有数据和本地网关验证"的实验，严格沿用 N1 的预注册纪律。

> **进展（2026-12-22，R13）**：上文第 1–5、7 项已落地（P0 三项 + P1 五项全部完成：架构文档/不做清单/RAG 七类映射、LLM 重试退避、间接注入与幂等、服务最小加固、统计区间/留出集协议/裁判偏差探针、MCP 工具快照）；覆盖矩阵已按 R13 后状态更新。复核见 `docs/VERIFICATION.md` §16；第 6、8 项保留为暂缓/P2。

---

## 1. 调研方法与来源等级

- **时间**：2026-12-22。论文以 arXiv API `id_list` 批量核实（标题、首次提交日期、摘要）；网页以 HTTP 状态 + 正文核实；GitHub 以 API 核实 star/license/最近推送；star 数为查询时点值。
- **来源分级**（沿用 REPORT.md 的口径）：
  - **A 级**：同行评议/预印本论文、官方规范与官方文档（Anthropic / OpenAI / OWASP / MCP / OpenTelemetry / Google SRE / W3C 类）。
  - **B 级**：厂商工程博客与官方工程指南（Anthropic Engineering、AWS、Stripe、Cognition、Chroma 等）——事实可参考，收益数字标【厂商报告】。
  - **C 级**：从业者文章（Hamel Husain 等）——只作实践线索。
- **2026 年新增文献**：本次补入 2026 年 1–12 月的综述/评测论文 9 篇（S58–S67、S65 等），用于确认"这些坑到 2026 年仍是活跃问题"，而不是只引用 2023–2024 年的老结论。
- **覆盖状态**标记：`已覆盖`（有实现且可运行/可测）、`部分`（有相关实现但缺关键一环）、`缺口`（没有）、`暂缓`（评估后认为当前场景不需要，文档应显式说明）。

---

## 2. 坑与优化手法清单（9 个域）

> 每行格式：**典型坑/症状** → **常用优化手法** → 来源 → 本项目现状。来源编号见 §6。

### 2.1 架构与任务选型

| # | 常见坑 / 症状 | 常用优化手法 | 来源 | 本项目现状 |
|---|---|---|---|---|
| A1 | 一上来就做"自治 Agent"：能用单次调用+检索解决的任务被包成多步循环，成本、延迟、调试难度都上升 | 先找最简单方案（单次 LLM、固定工作流、检索增强），只有在任务需要模型动态决定步骤时才上 Agent；复杂度与收益算账 | S1、S11、S66 | 已覆盖：REPORT §2.3/§5；`week03/agent.py` 有界 ReAct（`max_steps=6`）；N1 是固定检索→生成→校验流水线 |
| A2 | 默认多 Agent：子 Agent 上下文割裂、隐式决策冲突、互相重复劳动；多 Agent token 约为聊天的 15 倍 | 单线程线性 Agent；只把窄范围、可并行的只读研究交给子 Agent，并写清目标/返回格式/工具/边界；上下文完整共享或显式压缩 | S4、S27、S32、S67 | 部分：REPORT 讲了编排模式；代码全程单 Agent；尚未在 final_report 明确写"为什么不做多 Agent" |
| A3 | 无边界自治：循环步数、token、花费、墙钟时间不设上限，失控后才发现 | `max_steps`、token/$ 预算、总超时、终止条件、降级输出、演练预算耗尽 | S11、S17（LLM10）、S18（ASI08） | 已覆盖：`week03` max_steps；`week10` `max_budget_usd`/`max_retries`/`max_tool_calls`；`week12/worst_case_drill.py` 预算超支与模型超时演练 |
| A4 | 把工具/接口当普通 API 设计，忽视 Agent 的感知与上下文限制（Harness / ACI 决定可用性） | 先写真实任务评测再迭代工具；让 Agent 参与改写工具描述；错误信息可恢复；把接口当 UX 设计 | S3、S47、S66、S9 | 部分：工具都有 schema 与结构化错误码；没有工具可用性评测，也没有"让 Agent 改工具描述"的闭环 |
| A5 | 先把功能写完再想评测：凭感觉迭代，回归靠嘴说 | 评测驱动；错误分析先行；先建 20 条左右真实任务的小评测，再逐步扩 | S4、S12、S26、S30 | 已覆盖：`week04`/`week08` 评测与统计；N1 预注册 H1–H6 与冻结口径；Hamel 式数据查看器未做（JSONL 已可替代） |
| A6 | 把控制权交给框架：提示词、上下文、状态机藏在框架里，出问题改不动 | "Own your prompts / context / control flow"；薄封装或直接调 API；把 Agent 当状态机/无状态 reducer | S25 | 已覆盖：全手写 HTTP（`shared/llm.py`）、Pydantic 校验、本地 BM25；无 LangChain/LlamaIndex 依赖 |

### 2.2 上下文工程与记忆

| # | 常见坑 / 症状 | 常用优化手法 | 来源 | 本项目现状 |
|---|---|---|---|---|
| B1 | Context rot：上下文越长表现越差，信息放中间更易漏；干扰项比"没有信息"更伤 | 控制窗口长度；按需检索（just-in-time）；信息重排/分段；专门评测长上下文与位置效应 | S29、S34、S55、S64 | 部分：N1 top-k=5、week10 字符/条数裁剪；无长上下文/位置对照实验 |
| B2 | 多轮漂移：对话一长就忘掉先前约束、误解指代，平均性能显著下降 | 每轮重述关键约束；把状态/结论外置到结构化状态或文件；用状态机而不是纯聊天历史 | S35 | 部分：`week07/diagnose.py` 有 observe→hypothesize→verify→conclude 状态机；`week01` 历史有界；但没有多轮长对话评测 |
| B3 | 工具输出/原文大段塞进上下文：token 爆掉、注意力被噪声吸走 | 工具结果截断/分页/摘要；清理过期工具结果；用代码执行或程序化调用处理中间数据（只回传结论） | S2、S3、S6、S7 | 部分：`week10` 缩短上下文；`week09` 长字符串截断；N1 只回传短引用；无工具结果清理/动态工具发现 |
| B4 | 只靠自动压缩（compaction）：摘要丢掉关键决策/未完成事项，新会话接不上 | 结构化笔记/进度文件（progress file）、任务清单、git/状态快照、跨会话清单，再把摘要当辅助 | S2、S5、S65 | 缺口：没有长任务 harness 或压缩/进度文件演示（当前单轮场景可暂不做，但文档未说明） |
| B5 | 记忆无治理：记忆被污染、过期、串租户；隐私与合规风险 | 写入审核/门控；TTL 与作用域；按用户/租户隔离；可删除；用回归集重放 | S18（ASI06）、S54、S68、S25 | 暂缓：无长期记忆；现为单轮无状态问答/诊断，建议在 final_report 写明选择理由 |
| B6 | 缓存陷阱：前缀不稳定导致 provider 缓存不命中；自建缓存键漏模型/top_k/租户；无 TTL/容量/指标 | 稳定前缀（静态在前、动态与时间戳在后）；缓存键含模型/参数/租户/版本；TTL/LRU；记录命中率与节省；provider 缓存写入 1.25×/2×、读取 0.1×（Anthropic 文档） | S10、S13、S25 | 部分：`week10/pipeline.py` 仅 `question → hits` 进程内字典，无 TTL/容量/租户；未使用 provider prompt caching |

### 2.3 提示、结构化输出与自我修正

| # | 常见坑 / 症状 | 常用优化手法 | 来源 | 本项目现状 |
|---|---|---|---|---|
| C1 | 模型输出不是合法 JSON、字段缺失或类型不对；把解析失败当小概率事故 | 明确 schema/JSON mode；容错提取；带校验错误的单次重试或修复；解析失败安全降级并计入指标 | S11、S3、S12 | 已覆盖：`week02/structured.py`（Pydantic + 提取 + 单次反馈重试 + 成本日志）；N1 把 `parse_error` 计入失败率；week12 演练 |
| C2 | 让模型"再检查一遍"就以为能自我纠错：无外部反馈时推理自纠错不可靠，甚至越改越差 | 外部验证器（测试、引用子串、规则/计算校验）；工具/检索反馈；高风险时自一致采样投票；把"审查器"和"生成器"分开 | S36、S51、S52、S53 | 已覆盖：N1 引用子串硬校验 + 拒答；H2 Unicode 归一；`week02` 校验反馈重试；`week07/semantic_judge.py` 只做机械判分兜底 |
| C3 | 提示词对评测集过拟合：反复针对测试题改 prompt/规则，换一批题就退化 | 预注册与冻结题库/评分；单变量实验；留出集；错误按题孤立分析；门禁失败即停 | S4、S26、S30、S59 | 部分：N1 预注册、冻结题库/评分、H4 门禁失败即停是正面样本；但同一 120 题反复尝试（H1–H6），无独立留出集 |
| C4 | 拒答与格式/安全规则互相打架：为了格式或"保守"误拒正常问题 | 把拒答规则单独写清（"格式不改变拒答规则"）；量化过度拒答/误拒率；用良性对照集校准（XSTest 思路）；按风险分层 | S42、S11 | 部分：N1 过度拒答 19/90 已进护栏指标；H5 提示词第 9 条明确"格式要求不改变拒答规则"；没有专门的良性对照集/误拒校准 |
| C5 | 把检索内容、网页、工具输出当指令：直接/间接提示注入，目标劫持 | 数据与指令分层（定界/spotlighting）；上下文最小化；计划先于执行（Plan-then-Execute）；动作白名单/选择器；双 LLM；入口与出口都设护栏 | S37、S38、S39、S40、S41、S17（LLM01）、S18（ASI01/02） | 部分：R13 已加只读工具输出 `untrusted` 标记、`untrusted_warning` 与 `wrap_untrusted` 定界（`week09/guardrails.py`，19 项安全测试）；参数正则扫描仍可被改写/编码绕过，未接入模型分类器/Spotlighting |
| C6 | 只给 JSON schema，不给示例；工具描述含糊，调用参数频繁出错 | 给少量高质量工具示例（Anthropic 报告 72%→90%）；让 Agent 参与改写工具描述并留出集验证（报告任务完成时间 -40%）【厂商报告】 | S3、S7 | 部分：工具 schema 手写、描述简短；无工具示例与描述质量评测 |

### 2.4 工具设计、MCP 与协议

| # | 常见坑 / 症状 | 常用优化手法 | 来源 | 本项目现状 |
|---|---|---|---|---|
| D1 | 工具/工具集爆炸：几十上百个工具定义塞满上下文、相互重叠、拉偏策略 | 合并工具、按需发现（Tool Search 把初始上下文 77K→8.7K tokens，准确率报告 49%→74% / 79.5%→88.1%）、代码执行方式调用 MCP（150,000→2,000 tokens，报告 -98.7%）、程序化工具调用（token -37%）、工具结果不回到上下文 | S3、S6、S7 | 暂缓：MCP 只暴露 3 个工具（`search_datasheet`、`read_serial_log`、`device_command`），规模不构成问题；文档未说明"何时才需要工具搜索" |
| D2 | 工具命名/参数含糊、错误信息不可操作；返回原始 ID、冗长元数据、无分页 | 命名空间前缀（`crm_contacts_search`）；返回高信号字段而非原始 ID/元数据；错误给下一步建议；分页/截断；结构化错误码 | S3、S25、S47、S48 | 部分：`week09` 有结构化错误码、参数大小校验、白名单；返回体量小；无命名空间与分页约定、无工具可用性评测 |
| D3 | 工具副作用 + 重试：超时重发导致重复写、重复命令、重复扣费 | 幂等键（同一操作重试复用同一 key，服务端回放结果）；dry-run；默认只读；高风险动作二次确认；重试预算 | S23、S20、S11 | 部分：`week07`/`week09` 默认只读、写需确认令牌、dry-run 测试；R13 已加写操作 `idempotency_key`（同参回放/异参冲突）与测试；真实设备仍只模拟 |
| D4 | 信任 MCP/第三方工具元数据：工具描述投毒、rug pull（信任后改描述）、跨服务器遮蔽；confused deputy、token passthrough、会话劫持、本地服务器被攻破 | 展示完整工具描述、区分用户可见/模型可见元数据；固定服务器与工具版本/哈希；限制跨服务器数据流；入口/出口护栏；OAuth 规范与最小权限 | S28、S16、S18（ASI04）、S17（LLM03） | 部分：MCP 已迁 2026-07-28 无状态规范；服务端本地可信；无工具描述完整性/钉住/投毒测试 |
| D5 | 协议版本漂移/能力协商不一致：客户端与服务端字段理解不同 | 按规范做版本协商（`server/discover`、`_meta` 携带版本与 client capabilities、校验 `resultType`）；对协议字段做集成测试 | S16（安全规范）；MCP 规范 2026-07-28；项目 `week10/integration.md` | 已覆盖：MCP 2026-07-28（stateless）迁移、最小客户端集成与测试（见 `docs/VERIFICATION.md` §10） |
| D6 | 工具输出里的不可信内容被当事实或指令（注入经工具结果回到模型） | 同 C5：把工具输出标注为不可信数据；输出过滤/定界；动作参数再做策略校验（副作用前） | S37、S38、S28 | 部分：R13 将只读工具输出一律标 `untrusted`，对指令式文本打 `untrusted_warning`，`wrap_untrusted` 可定界并防边界标签逃逸（有测试）；未在所有提示词模板中强制使用定界包装 |

### 2.5 检索与知识接入

| # | 常见坑 / 症状 | 常用优化手法 | 来源 | 本项目现状 |
|---|---|---|---|---|
| E1 | RAG 七类故障点：缺失内容、漏掉排名靠前文档、没有进上下文、未抽取出来、格式不对、特异性不符、回答不完整 | 按这七类做错误分析与回归；扩充/重排/抽取/格式化分别治理；逐题根因而不是只看总分 | S43 | 部分：`real_datasheet_qa/failure_analysis.md` 有逐题根因，R13 已把 H6 剩余 28 道失败机械映射到七类（6/7/6/5/3 + 1 模型错误）；按类别的回归测试尚未建立 |
| E2 | 分块破坏语义/表格：chunk 离开原文上下文就检索不到 | 上下文前缀（Contextual Retrieval：报告 miss rate -35%/-49%，加重排 -67%【厂商报告】）；表格感知分块；合理重叠；用评测验证 | S8、S44 | 部分：500–800 字符分块 + 标题；无上下文前缀/表格专用分块；已列入 N1 下一步 |
| E3 | 检索方法单一：只有 BM25 或只有哈希向量，没有重排与查询理解 | 混合检索（BM25 + 语义向量）+ 重排；查询改写/分解/多跳（Agentic RAG）；按需引入而非堆料 | S44、S45、S46、S48 | 部分：`week05` 有"哈希向量 + BM25 + 轻量 rerank"演示（非语义）；N1 用 BM25 + 实体路由；无真实 embedding/reranker；H4 子查询门禁未过 |
| E4 | 指标误导：只报单一 recall 或只看页级命中，把"命中错 chunk"算成成功 | 分层指标（hit@k / full_hit@k / chunk recall@k / doc recall@k / answer accuracy / over-refusal / citation validity）；按题型分层；逐题可回查 | S45、S46、S30、S59 | 已覆盖：N1 指标丰富且可回查 JSONL；已披露页级 `full_hit@5` 高估 chunk 覆盖 |
| E5 | 编造引用/无依据回答：模型给"看起来像原文"的引文 | 引用必须可回查（空白不敏感子串/Unicode 归一后定位原文切片）；无有效引用则拒答；忠实性/覆盖度评测；生成与核验分离 | S46、S43、S8 | 已覆盖：N1 子串硬校验 + H2 Unicode 归一 + 无有效引用拒答；`week06` 有引用校验 |
| E6 | 数据治理事故：版权 PDF、个人路径、密钥进仓库或日志 | 只提交清单哈希与短引用；源数据只读；不记录本机路径；许可核对；日志/告警脱敏 | S17（LLM02/03）、S18（ASI04） | 已覆盖：`manifest.json` sha256、PDF 不入库、短引用、无个人路径；展示截图已复核 |

### 2.6 评测、统计与迭代

| # | 常见坑 / 症状 | 常用优化手法 | 来源 | 本项目现状 |
|---|---|---|---|---|
| F1 | 凭感觉评测/只看总分：不知道失败集中在哪 | 错误分析（人工读样本、聚类、计数）；二元 pass/fail + 理由；数据查看器；按题型/来源分层 | S26、S12、S4 | 已覆盖：`week08/failure_analysis.md`、N1 失败分析、分题型指标、showcase 数据；无交互式数据查看器 |
| F2 | 只看准确率、忽略成本与可复现：又贵又不稳；无留出集导致过拟合 | 成本-准确率联合优化；留出集；标准化报告与复现清单；评测集覆盖典型/边界/对抗样本 | S30、S59、S60、S12 | 部分：评测记录成本/延迟/tokens，有固定参数与预注册；无独立留出集；CI 只跑单测与文档一致性，不跑真模型评测 |
| F3 | 小样本 + 随机性：单次运行、只报均值或 pass@k；温度 0 也波动 | pass^k 可靠性指标；重复运行；置信区间/bootstrap；McNemar/Fisher；样本量估计；预注册与停规则 | S31、S30、S60、S32 | 已覆盖：`week04` pass^k；`week08` Fisher；`week10` bootstrap CI；`tools/stats_audit.py`；R13 新增 `real_datasheet_qa/stats_intervals.py`（Wilson 95% CI + 配对 McNemar，基线→H6 p≈1.1e-5）；N1 仍为单次全量 |
| F4 | LLM-as-judge 偏差：位置偏好、冗长偏好、自我偏好；自动评分与人不一致 | 二元评判+理由；交换位置/去偏；与人工标签校准后再用；分歧处抽样复核；过程级评分（Agent-as-a-Judge） | S33、S61、S57、S12、S4 | 部分：`week07/semantic_judge.py` 仅机械判分漏判时盲评兜底；R13 新增 `week07/judge_bias_probe.py`（位置/冗长偏差探针，脚本化自检；`--live` 才调模型）；未与人工标签校准 |
| F5 | 基准污染/标注错误：数据被记住；题目是 AI 起草的且未逐条复核 | 私有/新题留出集；人工复核与 provenance；污染检查（记忆化检测）；金句/关键词规则校验 | S56、S57、S59、S30 | 部分：题库有 provenance 与机器校验、人工抽查 3 题改写；未逐条人工复核（q055 等标注异常已披露）；R13 写了 `docs/literature/n1-holdout-v0.2-protocol.md`（含 v0.1 人工复核清单与 v0.2 留出集协议，未造题） |
| F6 | Goodhart/评估集过拟合：同一批题反复调，指标好看但泛化差 | 预注册+停规则；探索性声明；新数据/新题验证；不在门禁失败后改阈值 | S30、S59、S4 | 部分：预注册+披露探索性；仍为同一 120 题；H4 门禁失败即停不调参是正面样本；R13 给出 v0.2 留出集协议草案，尚无独立验证 |
| F7 | 基准饱和与真实分布脱节：合成题≠用户题；极少失败率需要极大样本才知道 | 用真实日志/专家题；分层与切片；样本量/统计功效计算；面向"五个九"的样本高效方法 | S60、S62、S4、S12 | 部分：Week 5–8 合成数据；N1 真实 PDF 但问题 AI 起草；最终报告如实声明局限 |

### 2.7 可靠性、成本与延迟

| # | 常见坑 / 症状 | 常用优化手法 | 来源 | 本项目现状 |
|---|---|---|---|---|
| G1 | 重试风暴/抖动缺失：429 或超时后立刻重试，压垮下游；不遵守 Retry-After | 指数退避 + full/equal/decorrelated jitter；遵守 Retry-After；只重试幂等/瞬时错误（429/5xx/超时/连接）；每次请求重试预算（SRE 建议最多 3 次） | S22、S20、S23 | 已覆盖（R13）：`shared/llm.py` 支持 `max_retries` 有界重试，指数退避 + full jitter、遵守 `Retry-After`（受上限约束）、总 `retry_deadline_s`、只重试 429/5xx/超时/连接错误；`tests/test_llm_resilience.py` 10 项离线测试；评测默认 0，芯典桌面端（本地引擎）默认 2，服务默认 2 |
| G2 | 没有熔断/降级/隔离：下游持续失败时还不断打满；单点错误放大成级联失败 | Circuit Breaker（closed/open/half-open）；bulkhead/并发上限；fallback 模型或降级回答；健康检查与快速失败 | S24、S18（ASI08）、S20 | 缺口：无熔断、无 fallback/降级模型、无 bulkhead；`week11` 只做错误记录与 trace，模型超时返回错误 |
| G3 | 成本失控：长上下文、工具输出、重试与循环叠加；不做成本预算 | 预算上限与早停；`max_tokens`/输出限制；上下文裁剪；路由/级联（FrugalGPT、RouteLLM）；批处理（-50%）；prompt caching（读 0.1×） | S49、S50、S10、S13、S14、S17（LLM10） | 部分：`week10` 预算/路由/裁剪/缓存消融；N1 H6 `max_tokens` 实验；未用 prompt caching、批处理或级联 |
| G4 | 缓存误用：语义缓存错误命中、缓存过期、键漏模型/top_k/版本/租户、无容量与指标 | 键里包含模型/参数/版本/租户；TTL/LRU；记录命中率与节省；需要时旁路缓存；保持提示前缀稳定 | S10、S13、S25 | 部分：`week10` 缓存键是 question，进程内字典无 TTL/容量；无命中率指标；未使用 provider 缓存 |
| G5 | 延迟：只看均值不看 p95；串行工具调用、上下文过大、全量等待 | 并行工具/子任务（多 Agent 并行报告最多省 90% 时间）；流式输出降低 TTFT；精简上下文；模型路由；记录 p50/p95 | S4、S1、S12 | 部分：`week10`/`week11`/N1 记录平均/中位/p95；`week11` 同步阻塞、无流式/SSE |
| G6 | 超时与截止时间：只有单次 HTTP 超时，没有端到端 deadline；慢请求占满线程 | 端到端 deadline；请求级取消；并发上限/队列；快速失败；把长任务异步化 | S20、S11 | 部分：`shared/config.py` 30 s 超时；`week11` 同步处理；无并发限流、队列或取消 |
| G7 | 模型/版本漂移：提供方更新模型或换别名后行为变化 | 固定模型版本/快照；回归评测；灰度/影子流量；回滚开关；记录评测时的模型名 | S59、S30、S12 | 部分：模型名与参数写入 eval meta/配置；无模型版本钉住、无回归门禁；week10 路由用占位模型名 |
| G8 | 非幂等重试造成重复副作用（重复写、重复扣费） | 幂等键 + 去重 + 结果回放；只读默认；写前确认 | S23、S11 | 部分：只读默认 + 确认令牌；无幂等键（同 D3） |

### 2.8 安全、护栏与人在回路

| # | 常见坑 / 症状 | 常用优化手法 | 来源 | 本项目现状 |
|---|---|---|---|---|
| SEC1 | 直接/间接提示注入：检索文档、日志、网页、邮件、工具返回都可能带指令；正则容易被编码/改写绕过 | 把不可信内容与指令分层（定界/spotlighting）；上下文最小化；Plan-then-Execute / Action-Selector / Dual LLM / Code-Then-Execute（设计模式论文六种）；入口与出口护栏；用 AgentDojo 类动态环境评测 | S37、S38、S39、S40、S41、S17（LLM01） | 部分：R13 增加只读工具输出 `untrusted`/`untrusted_warning` 与 `wrap_untrusted` 定界 + 间接注入测试（`security_tests` 19 项、`worst_case_drill` 6 场景）；参数侧仍是正则扫描，未覆盖编码绕过/模型分类器/Spotlighting |
| SEC2 | 过度代理/工具滥用：工具权限过大、参数不校验、高风险动作无确认 | 最小权限；工具 allowlist；参数大小/类型/路径校验；写操作确认令牌；默认只读；dry-run | S11、S17（LLM06）、S18（ASI02/03） | 已覆盖：`week09` 工具白名单、输入上限、非法参数、路径遍历、限流、写禁用/确认；13 项安全测试；`week07` 确认函数 |
| SEC3 | 敏感信息泄露/输出处理不当：密钥进 prompt/日志/trace；模型输出被当代码执行 | 最小化敏感数据；日志/trace 脱敏与保留期；输出编码/沙箱执行；错误信息不回显密钥 | S17（LLM02/05）、S18（ASI05）、S11 | 部分：R13 Week 11 trace 默认脱敏邮箱/令牌并保留最近 200 条；`.env` 忽略、`check_env` 不打印、Week 9 审计按键名+文本模式脱敏；无正式保留期/多租户隔离 |
| SEC4 | 记忆/上下文投毒与多租户串号：污染记忆、共享缓存串用户 | 缓存键绑定租户/用户；不可信来源标注；记忆写入审核；隔离与清理 | S18（ASI06）、S17（LLM04）、S28 | 部分：无多租户/长期记忆；`week10` 缓存无租户键；REPORT §7.2 已列 ASI03/06 风险排序 |
| SEC5 | 护栏自身是坑：正则误报/漏报、误拒正常请求、只在入口检查、fail-open、拖慢延迟 | 分层护栏（规则 + 模型分类器 + 输出校验）；副作用前再校验；高风险 fail-closed；良性对照集量化误拒；按风险分级 | S42、S38、S15、S37 | 部分：规则护栏 + 19 项安全测试（新增间接注入、幂等、审计脱敏）；无良性对照集/误拒率、无模型分类器；高风险写 fail-closed |
| SEC6 | 人在回路缺失或失效：没有升级触发、审批疲劳、无审计 | 明确触发（失败阈值/高风险动作/低置信）；可控审批与回滚；审计日志；演练 | S11、S20、S18（ASI09） | 已覆盖：`week07` `confirm_fn`；`week09` 确认令牌；`week11` runbook；`week12` 演练；缺"按失败次数/低置信自动升级"的规则 |
| SEC7 | 供应链：MCP 服务器/插件/工具投毒、rug pull、依赖漏洞 | 固定版本/哈希；工具描述完整性校验；最小权限；来源白名单；依赖锁定与扫描 | S28、S16、S17（LLM03）、S18（ASI04） | 部分：`requirements.lock` 哈希、本地 MCP；R13 新增 `week09/mcp_server/tool_snapshot.py` + `tools_snapshot.json`（工具描述/参数 sha256 快照测试）；无依赖审计 CI/服务器来源白名单 |

### 2.9 工程化、部署与可观测性

| # | 常见坑 / 症状 | 常用优化手法 | 来源 | 本项目现状 |
|---|---|---|---|---|
| I1 | 服务裸奔：无认证、无限流、无 TLS/请求上限，公网即可被打爆或越权 | API key/鉴权；按客户端限流；请求体上限；TLS/反向代理；最小暴露面；超时 | S17（LLM10）、S18（ASI03）、S11 | 部分（R13）：`WEEK11_API_KEY` 可选鉴权（`X-API-Key`/Bearer）、每客户端限流、请求体上限、`/run` 软超时、`X-Request-ID`；TLS 需反向代理、多租户未做 |
| I2 | 可观测性不足：只有零散日志，无 trace/指标/成本，无法按请求回查；trace 泄露 PII | 结构化 trace（trace_id、span、tokens、cost、latency、retrieval、工具调用）；指标与 SLO；GenAI 语义约定；脱敏与抽样 | S19、S21、S11 | 部分：`week11` TraceStore + metrics（错误率、拒答率、p95、成本）+ trace_id 回查；R13 trace 默认脱敏与 200 条保留；无 OTel 字段、无跨 MCP span |
| I3 | 配置/密钥/版本管理混乱：`.env` 被提交或打印；模型/提示词变更无记录 | secrets 管理；配置自检且不打印值；提示词/模型版本化；变更评审 | S17（LLM02）、S59 | 部分：`.env` 忽略、`scripts/check_env.py` 只校验不打印；模型写入 eval meta；R13 新增重试/服务加固 env 说明（`.env.example`、README、runbook）；仍无显式提示词版本号/变更日志 |
| I4 | 部署不可复现：依赖漂移、环境差异、镜像无健康检查 | lockfile 哈希；固定 Python；Docker（非 root/健康检查）；CI 从锁文件安装 | S30、S59 | 已覆盖：`requirements.lock` 60 包哈希、`Dockerfile`/`docker-compose.yml`、CI、preflight（§8 实测） |
| I5 | 无发布安全网：无预检、无回滚、无演练 | preflight；回滚脚本；最坏情况演练；runbook；逐轮验收记录 | S20、S5 | 已覆盖：`week11` runbook/preflight；`week12/worst_case_drill.py` 5 场景；`docs/VERIFICATION.md` 逐轮复核 |
| I6 | 长任务状态丢失：中断后从头开始；进度不可见 | 外部进度文件、git/状态快照、幂等重入、子 Agent 隔离 | S5、S2、S25 | 暂缓：当前是单请求服务；`week07` 状态机无持久化恢复（如需长任务再补） |

### 2.10 覆盖统计

| 域 | 已覆盖 | 部分 | 缺口 | 暂缓 |
|---|---|---|---|---|
| 1 架构与任务选型 | 4 | 2 | 0 | 0 |
| 2 上下文工程与记忆 | 0 | 4 | 1 | 1 |
| 3 提示、结构化输出与自我修正 | 2 | 4 | 0 | 0 |
| 4 工具设计、MCP 与协议 | 1 | 4 | 0 | 1 |
| 5 检索与知识接入 | 3 | 3 | 0 | 0 |
| 6 评测、统计与迭代 | 2 | 5 | 0 | 0 |
| 7 可靠性、成本与延迟 | 1 | 6 | 1 | 0 |
| 8 安全、护栏与人在回路 | 2 | 5 | 0 | 0 |
| 9 工程化、部署与可观测性 | 2 | 3 | 0 | 1 |
| **合计** | **17** | **36** | **2** | **3** |

读法（R13 之后）：项目在"评测、安全底线、数据合规、可复现工程"上是强项；剩余 2 个缺口是 **B4（长任务压缩/进度文件，当前场景暂缓）** 与 **G2（熔断/降级）**；0 个已覆盖的域是 **2 上下文工程**（4 部分 + 1 缺口 + 1 暂缓）。R13 已把 G1（重试/退避）、I1（服务最小加固）、D6（工具输出不可信标记）从缺口转为已覆盖/部分。

---

## 3. 本项目已覆盖的亮点（值得保留的资产）

- **评测纪律**：预注册（`docs/literature/n1-preregistration*.md`）、固定题库/评分、门禁失败即停并回退代码（H1/H4）、探索性声明、退化基线、过度拒答与引用有效率护栏。
- **引用与拒答**：子串硬校验 + Unicode 兼容归一（H2）+ 无有效引用拒绝 + 负结果如实记录。
- **统计意识**：pass^k、Fisher 精确检验、bootstrap CI、统计分析脚本 `tools/stats_audit.py`、对伪重复/多重比较的自查（`docs/articles/statistics-audit.md`）。
- **安全底线**：工具白名单、只读默认、写确认令牌、路径遍历/非法参数/输入上限/限流、审计脱敏、13 项安全测试、最坏情况演练（`week12/worst_case_drill.py`）。
- **工程化**：`requirements.lock` 哈希锁定、CI、Docker、preflight、runbook、`scripts/verify_docs_consistency.py`（14 项一致性检查）、芯典 Rust + GPUI 桌面版与静态展示页。
- **诚实的局限声明**：`week12/final_report.md` §7、`real_datasheet_qa/README.md` 的"诚实局限"、`docs/VERIFICATION.md` 的 blockers。

---

## 4. 建议补强路线（R12 候选，按投入产出排序）

> 进展（2026-12-22）：以下 P0 三项与 P1 五项已在 R13 全部落地（代码 + 离线测试 + 文档，见 `docs/VERIFICATION.md` §16）。
> 进展（2026-12-24）：P0 信任闭环（五类状态/引用原文抽屉/最近问答/配置页）已落地；P2 部分启动，状态见下方 P2 状态与 `docs/VERIFICATION.md` §21–§24。
> 进展（2027-01-01）：主界面替换为 Rust + GPUI 原生桌面端「芯典」，Python `web_app.py` 仅保留本地 API 引擎；旧浏览器前端与旧 Tern 前端均已移除（`desk.py` 承接共享展示逻辑）。

### P0 · 文档收口（小时级，零风险）

1. **重写 `docs/architecture.md`**：目前是空白模板，文档自述"尚未按实际实现重写"。用实际模块补全：组件与职责、两条主数据流（N1 问答；串口诊断状态机）、关键决策（单 Agent、BM25+实体路由、预注册）、失败处理、安全边界与"不做清单"（多 Agent、长期记忆、GraphRAG）。验收：`docs-pointers` 检查保持通过，README 现有指针不破坏。
2. **在 `week12/final_report.md` §8 / README 增加"为什么不做"**：多 Agent（成本 15×、MAST 失败模式）、长期记忆（单轮场景无收益 + 投毒面）、GraphRAG/向量库（当前数据量与已有检索指标下 ROI 低）。把"暂缓"从遗漏变成显式决策。
3. **N1 失败分析对照 RAG 七类故障点**：在 `real_datasheet_qa/failure_analysis.md` 追加映射表（缺内容/漏排序/未进上下文/未抽取/格式/特异性/不完整 → 对应题号），不改评分口径。

### P1 · 可执行补强（每项 0.5–1 天，离线测试，不改 N1 默认流程）

1. **`shared/llm.py` 运行时韧性**：可配置 `max_retries`、指数退避 + full jitter、解析并遵守 `Retry-After`、只对 429/5xx/超时/连接错误重试、总 deadline 预算、重试耗尽后明确错误；用 `httpx.MockTransport` 写离线测试（429→成功、5xx→成功、400 不重试、耗尽失败、deadline 停止）；README/接口文档注明默认行为。**风险**：不要让既有 `eval.py` 重试失败请求而悄悄改变历史实验语义——默认关闭或仅在芯典/服务层启用，保持评测可复现。
2. **安全补强（week09 + week12）**：① "不可信数据"边界：检索片段/日志/工具输出在进入提示前加固定定界与规则（只作数据，不作指令），新增间接注入用例（恶意文本藏在日志/KB/工具返回中，不得触发越权或写操作）；② 工具写操作幂等键（重复确认令牌/重复调用不重复执行）与测试；③ 审计日志脱敏回归测试；④ 把"正则护栏的局限与分层路线"写进 `week09/README.md` 与安全测试报告。验收：安全测试从 13 项扩到 ≥18 项，全部离线通过；`worst_case_drill` 5→6 场景（加间接注入/重复写）。
3. **week11 服务最小加固**：可选 API key（未配置时显式告警/文档说明，避免"看起来安全"）、按客户端简单限流、请求体上限、请求级超时、trace 可配置脱敏与保留期、`X-Request-ID`、健康检查；补接口测试与 runbook。TLS 建议在 runbook 里给反向代理方案而不是自签证书演示。
4. **评测卫生（零额外 LLM 成本）**：① 用现有 `real_datasheet_qa/eval_results.jsonl` 与原始基线 JSONL 复算 Wilson 区间、配对 McNemar、按题型区间，写入 N1 报告（不改分数、不重跑）；② 写 `docs/literature/n1-holdout-v0.2-protocol.md`（只写协议与验收门，不造题）：如何抽新题、至少多少人复核、预注册模板、与现有 120 题的可比性边界；③ `week07/semantic_judge.py` 偏差探针：交换候选顺序、加长措辞、空答案/无关答案，离线记录表现并注明未做人工校准。
5. **MCP 工具元数据完整性（P1/P2 边界）**：为 MCP 工具描述做快照哈希（`week09` 测试里校验工具列表/描述未被悄悄改动），演示 tool poisoning/rug pull 的检测；同步在 README 写"工具描述是安全边界的一部分"。工作量小、演示价值高。

### P2 · 需要新预注册或更多数据的实验（先不自动执行）

| 候选 | 对应坑 | 前置条件 / 门禁思路 |
|---|---|---|
| P2-1 检索增强（上下文分块前缀 / 表格感知分块 / reranker） | E2、E3 | 先确认本地网关是否有 embedding/rerank 能力；预注册 top-5 `full_hit@5` 与 multi_hop 门槛；单变量、冻结题库 |
| P2-2 模型级联/路由（小模型先答，低置信升级大模型） | G3、G7 | 需要两个可用模型与置信度代理（如引用校验失败/拒答触发升级）；记录成本-准确率曲线与 p95 |
| P2-3 长上下文/多轮/压缩演示（lost-in-the-middle、进度文件） | B1、B2、B4 | 用小规模合成任务 + 真实网关；预注册位置/长度/压缩条件；评估指标提前冻结 |
| P2-4 N1 v0.2 留出集 | C3、F5、F6 | 人工抽检现有 120 题 + 独立新题 30–60 条（复核后冻结）；与 v0.1 分开报告 |
| P2-5 Prompt caching / Batch 实测 | G3、G4、B6 | 先探测网关是否透传 cache 命中/折扣字段；若无，如实写"本地网关不支持，未测" |

> P2 状态（2026-12-24）：
> - P2-1 已做两轮预注册——多跳检索 round-2 通过门禁并接入默认多文档分支（`retrieval_v3.py`）；混合检索 round-1 未过、round-2 通过五门禁但未接入（`retrieval_hybrid_v2.py`，在线查询 embedding 约 1.8 s/次）；claim 支持 checker v2 使自动拒答策略满足历史绝对阈值，但相对新基线退化，仅保留 `audit_only`，不启用自动拒答。
> - P2-4 仅有协议草案（`docs/literature/n1-holdout-v0.2-protocol.md`）与阶段 A 的 8 题 AI 辅助复核；人工复核 120 题与独立新题均未做。
> - P2-2、P2-3、P2-5 未启动。

### 执行方式建议

如果按之前的分工模式推进：P0 与 P1-4（文档/复算）一个会话完成；P1-1（`shared/llm.py`）一个会话；P1-2 + P1-5（安全）一个会话；P1-3（服务加固）一个会话；编排者独立复算测试/接口并同步 VERIFICATION。P2 每一项都先写预注册再跑。

---

## 5. 明确不做 / 暂缓（写进最终报告，避免"以为是漏做"）

| 项 | 判断 | 依据 |
|---|---|---|
| 多 Agent 架构 | 暂缓 | 单线程线性 Agent 更符合"共享上下文 + 隐式决策"原则；多 Agent 约 15× token，且 MAST 归纳出 14 种失败模式（规格不清、协调失败、验证不足） |
| 长期记忆 | 暂缓 | 当前是单轮问答/诊断，无跨会话收益；记忆带来投毒（ASI06）与隐私面；需要时先做写入审核/TTL/作用域 |
| GraphRAG / 向量数据库 | 暂缓 | 现语料 30 份/5940 chunks，BM25 + 实体路由已有可测指标；先做基于失败证据的检索实验（P2-1），不先加基础设施 |
| 框架迁移（LangChain/LlamaIndex） | 不做 | 项目价值在薄封装与可控性；引入框架增加抽象层与升级负担，且当前手写链路可测 |
| 微调 / RL | 不做 | 评测显示瓶颈主要在检索证据覆盖与引用表达，提示/检索层的单变量实验更便宜可证伪 |
| 流式/手机端等 UI 增强 | 暂缓 | 服务端同步返回已满足当前演示；芯典桌面端为本地原生桌面界面交互，不改变评测指标（已实现阶段级 SSE、证据侧栏与提示词增强） |

---

## 6. 来源清单（均于 2026-12-22 核实）

> 论文以 arXiv API 核实（标题/日期/摘要）；网页经 HTTP 状态与正文核实；GitHub 经 API 核实。厂商报告数字标【厂商报告】，仅代表其自测结果。

### 官方规范、文档与工程指南

- **S1** Anthropic, *Building effective agents*, 2024-12-19 — https://www.anthropic.com/engineering/building-effective-agents
- **S2** Anthropic, *Effective context engineering for AI agents*, 2025-09-29 — https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
- **S3** Anthropic, *Writing effective tools for agents*, 2025-09 — https://www.anthropic.com/engineering/writing-tools-for-agents
- **S4** Anthropic, *How we built our multi-agent research system*, 2025-06-13 — https://www.anthropic.com/engineering/multi-agent-research-system
- **S5** Anthropic, *Effective harnesses for long-running agents*, 2025-11-26 — https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents
- **S6** Anthropic, *Code execution with MCP: Building more efficient agents*, 2025-11-04 — https://www.anthropic.com/engineering/code-execution-with-mcp
- **S7** Anthropic, *Introducing advanced tool use*, 2025-11-24 — https://www.anthropic.com/engineering/advanced-tool-use
- **S8** Anthropic, *Introducing Contextual Retrieval*, 2024-09-19 — https://www.anthropic.com/news/contextual-retrieval
- **S9** Anthropic, *Best practices for Claude Code*（2026 版）— https://code.claude.com/docs/en/best-practices
- **S10** Anthropic, *Prompt caching*（文档）— https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- **S11** OpenAI, *A practical guide to building agents*（PDF，34 页）— https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf
- **S12** OpenAI, *Evaluation best practices* — https://developers.openai.com/api/docs/guides/evaluation-best-practices
- **S13** OpenAI, *Prompt caching* — https://developers.openai.com/api/docs/guides/prompt-caching
- **S14** OpenAI, *Batch API FAQ* — https://help.openai.com/en/articles/9197833-batch-api-faq
- **S15** OpenAI Agents SDK, *Guardrails* — https://openai.github.io/openai-agents-python/guardrails/
- **S16** Model Context Protocol, *Security Best Practices* — https://modelcontextprotocol.io/specification/2025-06-18/basic/security_best_practices（并核实规范入口 2026-07-28：https://modelcontextprotocol.io/specification/2026-07-28）
- **S17** OWASP, *Top 10 for LLM Applications 2025* — https://genai.owasp.org/llm-top-10/
- **S18** OWASP, *Top 10 for Agentic Applications 2026*（PDF）— https://genai.owasp.org/download/52117/
- **S19** OpenTelemetry, *GenAI semantic conventions* — https://opentelemetry.io/docs/specs/semconv/gen-ai/（已迁至 `open-telemetry/semantic-conventions-genai`，Apache-2.0，625★）
- **S20** Google SRE Book, *Handling Overload* — https://sre.google/sre-book/handling-overload/
- **S21** Google SRE Book, *Monitoring Distributed Systems* — https://sre.google/sre-book/monitoring-distributed-systems/
- **S22** AWS Architecture Blog, *Exponential Backoff And Jitter* — https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/
- **S23** Stripe, *Designing robust and predictable APIs with idempotency* — https://stripe.com/blog/idempotency
- **S24** Martin Fowler, *CircuitBreaker*, 2014 — https://martinfowler.com/bliki/CircuitBreaker.html
- **S25** HumanLayer, *12-Factor Agents*（GitHub）— https://github.com/humanlayer/12-factor-agents（API：27,774★，最近推送 2025-09-21，license 字段 NOASSERTION）
- **S26** Hamel Husain, *A Field Guide to Rapidly Improving AI Products* — https://hamel.dev/blog/posts/field-guide/（另见 *Your AI Product Needs Evals* — https://hamel.dev/blog/posts/evals/）
- **S27** Cognition, *Don't Build Multi-Agents*, 2025-06-12 — https://cognition.com/blog/dont-build-multi-agents
- **S28** Invariant Labs, *MCP Security Notification: Tool Poisoning Attacks* — https://invariantlabs.ai/blog/mcp-security-notification-tool-poisoning-attacks
- **S29** Chroma, *Context Rot: How Increasing Input Tokens Impacts LLM Performance* — https://www.trychroma.com/research/context-rot（复现仓库 `chroma-core/context-rot`，MIT，327★）

### 论文（arXiv 已核实）

- **S30** Kapoor et al., *AI Agents That Matter*, arXiv:2407.01502（2024-07-01）
- **S31** Yao et al., *τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains*, arXiv:2406.12045（2024-06-17）
- **S32** Cemri et al., *Why Do Multi-Agent LLM Systems Fail?*, arXiv:2503.13657（2025-03-17；14 种失败模式 / 3 类 / 1,600+ traces / 7 框架 / κ=0.88）
- **S33** Zheng et al., *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena*, arXiv:2306.05685（2023-06-09）
- **S34** Liu et al., *Lost in the Middle: How Language Models Use Long Contexts*, arXiv:2307.03172（2023-07-06）
- **S35** Laban et al., *LLMs Get Lost in Multi-Turn Conversation*, arXiv:2505.06120（2025-05）
- **S36** Huang et al., *Large Language Models Cannot Self-Correct Reasoning Yet*, arXiv:2310.01798（2023-10）
- **S37** Greshake et al., *Not what you've signed up for: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection*, arXiv:2302.12173（2023-02-23）
- **S38** Beurer-Kellner et al., *Design Patterns for Securing LLM Agents against Prompt Injections*, arXiv:2506.08837（2025-06-10；六种模式：Action-Selector、Plan-Then-Execute、LLM Map-Reduce、Dual LLM、Code-Then-Execute、Context-Minimization）
- **S39** Hines et al., *Defending Against Indirect Prompt Injection Attacks With Spotlighting*, arXiv:2403.14720（2024-03-20）
- **S40** Debenedetti et al., *AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents*, arXiv:2406.13352（2024-06-19）
- **S41** Debenedetti et al., *Defeating Prompt Injections by Design*（CaMeL）, arXiv:2503.18813（2025-03）
- **S42** Röttger et al., *XSTest: A Test Suite for Identifying Exaggerated Safety Behaviours in Large Language Models*, arXiv:2308.01263（2023-08-02）
- **S43** Barnett et al., *Seven Failure Points When Engineering a Retrieval Augmented Generation System*, arXiv:2401.05856（2024-01-11）
- **S44** Wang et al., *Searching for Best Practices in Retrieval-Augmented Generation*, arXiv:2407.01219（2024-07-01）
- **S45** Singh et al., *Agentic Retrieval-Augmented Generation: A Survey on Agentic RAG*, arXiv:2501.09136（2025-01-15）
- **S46** Es et al., *RAGAS: Automated Evaluation of Retrieval Augmented Generation*, arXiv:2309.15217（2023-09-26）
- **S47** Yang et al., *SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering*, arXiv:2405.15793（2024-05-06）
- **S48** Patil et al., *Gorilla: Large Language Model Connected with Massive APIs*, arXiv:2305.15334（2023-05-24）
- **S49** Chen et al., *FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance*, arXiv:2305.05176（2023-05-09）
- **S50** Ong et al., *RouteLLM: Learning to Route LLMs with Preference Data*, arXiv:2406.18665（2024-06-26）
- **S51** Madaan et al., *Self-Refine: Iterative Refinement with Self-Feedback*, arXiv:2303.17651（2023-03-30）
- **S52** Wang et al., *Self-Consistency Improves Chain of Thought Reasoning in Language Models*, arXiv:2203.11171（2022-03-21）
- **S53** Yao et al., *ReAct: Synergizing Reasoning and Acting in Language Models*, arXiv:2210.03629（2022-10-06）
- **S54** Packer et al., *MemGPT: Towards LLMs as Operating Systems*, arXiv:2310.08560（2023-10-12）
- **S55** Modarressi et al., *NoLiMa: Long-Context Evaluation Beyond Literal Matching*, arXiv:2502.05167（2025-02-07）
- **S56** *The SWE-Bench Illusion: When State-of-the-Art LLMs Remember Instead of Reason*, arXiv:2506.12286（2025-06-14）
- **S57** *Agent-as-a-Judge: Evaluate Agents with Agents*, arXiv:2410.10934（2024-10-14）
- **S58** *Beyond the Leaderboard: A Synthesis of Tool-Use, Planning, and Reasoning Failures in Large Language Model Agents*, arXiv:2607.05775（2026-07-07；综合 27 篇文献/19 个基准）
- **S59** *Towards More Standardized AI Evaluation: From Models to Agents*, arXiv:2602.18029（2026-02-20）
- **S60** *Measuring Five-Nines Reliability: Sample-Efficient LLM Evaluation in Saturated Benchmarks*, arXiv:2605.11209（2026-05-11）
- **S61** *Agent-as-a-Judge*（综述）, arXiv:2601.05111（2026-01-08）
- **S62** *The Horizon Gap: Planning, Memory, Execution, Training, and Evaluation for Long-Horizon LLM Agents*, arXiv:2608.06663（2026-08-07）
- **S63** *Agentic Context Engineering: Evolving Contexts for Self-Improving Language Models*, arXiv:2510.04618（2025-10-06）
- **S64** *A Survey of Context Engineering for Large Language Models*, arXiv:2507.13334（2025-07-17）
- **S65** *From Prompt Engineering to Context Engineering: A Practical Guide for Contemporary AI Tools*, arXiv:2612.12444（2026-12-08）
- **S66** *From Question Answering to Task Completion: A Survey on Agent System and Harness Design*, arXiv:2606.20683（2026-06-14）
- **S67** *Architectural Design, Not Only Model Intelligence, Governs Multi-Agent LLM Performance*, arXiv:2602.03128（2026-02-03）
- **S68** *Memory in the Age of AI Agents*, arXiv:2512.13564（2025-12-15）

### 关键数字的出处提醒

- "多 Agent 约 15× token、单 Agent 约 4×；内部研究评测 +90.2%；BrowseComp 上 token 解释约 80% 方差；3–5 个子 Agent 并行省时最多 90%；重写工具描述任务完成时间 -40%"——S4，【厂商报告】。
- "Tool Search Tool 77K→8.7K tokens；PTC token -37%；Tool Use Examples 72%→90%"——S7，【厂商报告】。
- "MCP 代码执行 150,000→2,000 tokens（-98.7%）"——S6，【厂商报告】。
- "Contextual Retrieval miss rate -35%/-49%/-67%（含 rerank），约 $1.02/百万文档 token"——S8，【厂商报告】。
- "SWE-bench 类基准存在记忆化/污染风险"——S56；"agent 基准只看准确率会选错方案"——S30；"pass^k 与 GPT-4o pass^8 <25%（retail）"——S31。
- "多 Agent 14 种失败模式 / 3 类 / 1,600+ traces / 7 框架 / κ=0.88"——S32。
- "Anthropic prompt cache：写 1.25×/2×，读 0.1×，默认 5 分钟 TTL，最小 512–4,096 tokens（按模型）"——S10；"OpenAI prompt cache 自动、≥1,024 tokens（按模型）、最多省 95%"——S13；"Batch API -50%、24 小时窗口"——S14。

---

## 7. 局限与未核实项

- 本文是工程选型与覆盖调研，不是系统性综述（未做 PRISMA 式检索与双人编码）；2026 年新论文以 arXiv 摘要与条目为准，未逐篇通读全文。
- 部分厂商数字（多 Agent 收益、Tool Search 省 token、Contextual Retrieval、代码执行 MCP）来自厂商自测，未在本地复现，已逐条标【厂商报告】。
- 未实测本地 Magpie 网关是否支持 prompt caching / Batch / embedding / reranker；相关建议均以"先探测再决定"为前提。
- 未评估多语言/多模态场景，也未把 ABAC/多租户、合规审计等企业需求展开到实现层。
- OpenAI 指南 PDF 为 34 页英文原文，本文只提取了与架构、护栏、人工介入相关的要点；细节以其原文为准。
- 星级、license、推送时间均为 2026-12-22 API 查询时点值；`12-factor-agents` 的 license 在 GitHub API 返回 NOASSERTION，使用前需自行核对仓库 LICENSE。

---

## 附：如何把本文映射回 12 周

| 周 | 已对应的坑/手法条目 |
|---|---|
| Week 1 | A6、B6、C1、G6 |
| Week 2 | C1、C2、G3 |
| Week 3 | A1、A3、C2、D2 |
| Week 4 | A5、F1、F3 |
| Week 5 | E2、E3、E4 |
| Week 6 | C4、E5、E6 |
| Week 7 | B2、D3、SEC2、SEC6 |
| Week 8 | F1、F3、F6 |
| Week 9 | D3、D4、SEC1–SEC7 |
| Week 10 | A3、B3、G3、G4、G5 |
| Week 11 | I1–I5 |
| Week 12 | A5、D5、F7、I5 |

（P0/P1 的补强项建议落在对应周或新增"横切加固"小节，而不是打乱 12 周主结构。）
