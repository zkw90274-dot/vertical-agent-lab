# 垂类智能体（Vertical Agent）设计与落地调研报告

> **版本说明**：本文件同步自 `cc/垂类智能体设计与落地调研报告_v4.md`（v4.0，2026-12-12 重新取证版；不是 v3 的增补）。
> **操作口径**：12 周执行以 `docs/PLAN.md`（与 `cc/垂类智能体12周学习检查清单.md` 同步，仅第 3 行配套报告路径不同）为准；§9.2 的 12 周表只是建议路径。

**版本**：v4.0（重做版，2026-12-12）
**面向对象**：电子信息工程专业本科生
**调研方法**：用 Agent Reach（本地 CLI，14 个渠道）做一手抓取 + 只读本地语料做事实提取。本轮共发起 81 次检索/阅读请求，成功 68 次，落盘 146 个不同 URL；按 URL 去重后的正文合计约 111.1 万字符（`research_v4/sources/_index.tsv` 合计 1,111,272 字符，含 12 个正文为 0 的 URL），抓取返回累计约 157.8 万字符（`research_v4/raw/ledger.jsonl` 合计 1,577,807，含跨查询重复命中）；所有引文均可回溯到 `research_v4/sources/` 下的本地文件。
**与 v3 的关系**：v4 不是 v3 的增补，而是**重新取证**。附录 B 逐条列出 v3 → v4 的 10 处更正及依据（其中部分为补充/细化而非 v3 的事实错误；第 6 条是 v4 起草期自查，不对应 v3 原文）。

> **标记说明**
> `【事实】`：有本次抓取的一手页面直接支持，附引文。
> `【推断】`：基于事实的工程综合，不是原文结论。
> `【厂商声明】`：供应商/客户自报，未经独立审计。
> `【经验值】`：工程经验或个别从业者自述，**不是基准**，需按项目重新标定。
> `【未证实】`：本轮语料无法确认，标注出来而不是含糊带过。

---

## 目录

0. 一页结论
1. 定义与边界：什么才算"垂类智能体"
2. 架构：五层、三拓扑、Agent = Model + Harness
3. 能力模块：上下文、工具、记忆、人工接管
4. 数据与知识接入：RAG 与协议层
5. 开发流程：八阶段与验收门
6. 评测：从 pass@k 到 pass^k，以及为什么大多数评测不可信
7. 挑战：失败率、agent washing、OWASP 的十类风险
8. 案例拆解（含 Klarna 的完整时间线）
9. 电子信息工程背景的学习路径
10. 事实、推断与不确定性
11. 资料来源与可信度分级
附录 A：本次 Agent Reach 实测报告
附录 B：v3 → v4 勘误表
附录 C：可直接运行的评测 harness 骨架

---

## 0. 一页结论

1. **垂类智能体不是"更懂行业的聊天机器人"，而是把领域流程、私有知识、可执行工具和验收标准封装成能闭环完成任务的系统。** 判据不是"回答像不像专家"，而是"能否在权限边界内、可重复地完成任务，并在失败时安全退出"。

2. **生产环境的真实形态比宣传朴素得多。** 一项覆盖 20 个深度案例、86 位已部署系统从业者、26 个领域的系统研究给出：**68% 的生产 Agent 在需要人工介入前最多执行 10 步；70% 只靠提示现成模型、不做权重微调；74% 主要依赖人工评测**；而"可靠性（随时间保持一致的正确行为）"是所有从业者列出的首要开发挑战。
   来源：[Measuring Agents in Production (arXiv:2512.04123)](https://arxiv.org/abs/2512.04123)

3. **同一个模型，换一套 Harness，分数可以差一个数量级。** OpenAI 原文："GPT-4's performance on SWE-bench Lite varies between 2.7% using an early RAG-based scaffold and 28.3% using CodeR." —— **先优化 Harness，再换模型**。这句话在 v3 里就有，本轮把它从"引用"升级为"有一手原文可查"。

4. **评测的关键指标不是平均成功率，而是 pass^k（同一任务连续 k 次全部成功）。** τ-bench 论文原文："even state-of-the-art function calling agents (like gpt-4o) succeed on < 50% of the tasks, and are quite inconsistent (pass^8 < 25% in retail)"。**平均分掩盖抖动，pass^k 暴露抖动。**

5. **协议层正在快速换代，网上大部分教程已经过期。** MCP 当前修订版是 **2026-07-28**，相对 2025-11-25 做了**破坏性**改动：移除 `initialize` 握手、移除协议级会话与 `Mcp-Session-Id`、新增 `server/discover`、移除 SSE 断线重连。你手上任何按 `initialize` + `2024-11-05` 写的 MCP 代码，都已经是**两代之前**的写法（本仓库 `week10/mcp_client.py` 在 2026-12-12 写此句时就是；2026-12-20 已迁移到 2026-07-28）。

6. **OWASP 的 Agentic Top 10 是 ASI01–ASI10，不是"Excessive Agency"。** `Excessive Agency` 是 **LLM06:2025** 的名字；Agentic 榜里与它相关的是 **ASI02 Tool Misuse and Exploitation**，原文只说 "related to"，不是同一条。

7. **市场热度与落地率之间的缺口有数据支撑，但具体数字要用对口径。** Gartner：到 2027 年底超过 40% 的 agentic AI 项目会被取消，原因是成本上升、商业价值不清、风险控制不足；并直言"成千上万的 agentic 厂商里只有约 130 家是真的"（agent washing）。G2 2026 调研：66% 的组织已在受限或规模化生产中使用 Agent。**两个数字不矛盾——一个说项目会死，一个说活下来的在变多。**

8. **对 EE 学生**：你的优势是闭环控制、信号链、协议栈和测试思维。最快路径是做一个"有工具、有知识库、有 pass^k 评测、有写保护"的小闭环，而不是先学一堆框架。

---

## 1. 定义与边界：什么才算"垂类智能体"

### 1.1 Agent 的严格定义（一手原文）

Anthropic 在其工程博客里把 agentic systems 分成两类，这是目前被引用最多的定义：

> "Workflows are systems where LLMs and tools are orchestrated through predefined code paths."
> "Agents, on the other hand, are systems where LLMs dynamically direct their own processes and tool usage, maintaining control over how they accomplish tasks."

来源：[Anthropic, Building effective AI agents](https://www.anthropic.com/research/building-effective-agents)

同一篇还有一句常被忽略、但对工程决策最关键的话：

> "When building applications with LLMs, we recommend finding the simplest solution possible, and only increasing complexity when needed. This might mean not building agentic systems at all."

`【推断】` 这句话把"要不要做 Agent"变成了一个**成本判断**而非技术判断：agentic 系统用延迟和成本换任务表现，只有当任务表现的价值超过这两项成本时才成立。绝大多数"垂类智能体"项目失败，是因为跳过了这一步。

### 1.2 垂类智能体的四个判据

`【推断】` 把上面的定义落到"垂类"上，需要四个可检验的判据。每条都给出**否证条件**——不满足就不是垂类智能体，只是套了行业词的聊天机器人。

| 判据 | 具体含义 | 否证条件（出现即不成立） |
|---|---|---|
| **任务边界** | 有明确的输入空间、输出物、终止条件 | 说不清"什么请求该拒答" |
| **领域知识** | 私有文档/规则/参数，且能定位到具体出处 | 答案无法溯源到文档或数据行 |
| **领域工具** | 能调用真实系统（仪器、PLC、工单、数据库） | 全部动作止于"生成一段文字" |
| **领域验收** | 有可自动判定的成败标准 | 只能靠"看起来对不对"来评价 |

`【推断】` 这四条与第 6 节的评测设计是一一对应的：**判据不可测 = 项目不可验收**。这也是本报告把评测放在架构之后、案例之前的原因。

### 1.3 与相邻概念的区别

| 概念 | 谁决定流程 | 典型形态 | 常见误标 |
|---|---|---|---|
| Prompt / RAG 问答 | 人（固定 prompt） | 一问一答 | 被叫成"智能体" |
| Workflow | 代码（预定义路径） | 流水线、编排图 | 被叫成"Agent" |
| Agent | 模型（动态决定） | 工具循环、状态机 | 被叫成"Copilot" |
| Multi-Agent | 模型 + 编排协议 | 角色分工、委派 | 被叫成"Agent 团队" |

`【事实】` 这个区分不是学术界洁癖。Gartner 把混用命名为 **"agent washing"**：

> "Many vendors are contributing to the hype by engaging in 'agent washing' – the rebranding of existing products, such as AI assistants, robotic process automation (RPA) and chatbots, without substantial agentic capabilities. Gartner estimates only about 130 of the thousands of agentic AI vendors are real."

来源：[Gartner, 2025-06-25](https://www.gartner.com/en/newsroom/press-releases/2025-06-25-gartner-predicts-over-40-percent-of-agentic-ai-projects-will-be-canceled-by-end-of-2027)

`【推断】` 对采购方：要求厂商回答"模型在哪一步做了代码没规定的决定"。答不出来就是 workflow 或 chatbot。

### 1.4 最小概念表（EE 背景友好）

| 概念 | 一句话 | EE 类比 |
|---|---|---|
| Context | 模型这一步能看到的全部输入 | 当前采样窗口 |
| Tool | 模型可以调用的函数，含 schema | 外设寄存器接口 |
| State / Checkpoint | 跨步持久化的中间结果 | 掉电保持的 NVRAM |
| Trace | 一次运行的完整记录 | 逻辑分析仪抓包 |
| Guardrail | 输入/输出/动作的硬约束 | 硬件互锁 |
| HITL | 人在关键点确认 | 手动/自动切换开关 |
| pass^k | 连续 k 次全对 | 连续 k 次上电自检通过 |

`【推断】` 最后一行是本报告认为最值得 EE 学生记住的类比：**工业设备不关心"平均无故障时间"，关心"这一次能不能过"**。Agent 也一样。

### 1.5 应用场景地图

`【推断】` 按"验收可自动化程度 × 错误代价"分四象限，只有右上角（可自动验收 + 错误代价高）是垂类智能体最该先做的地方：

| | 错误代价低 | 错误代价高 |
|---|---|---|
| **验收可自动** | 内部工具、代码补全、日志摘要 | 工单分派、测试报告生成、器件选型核对 |
| **验收难自动** | 创意草稿、会议纪要 | 医疗建议、法律意见、资金操作 |

`【推断】` 左下角看起来最容易做，但**做出来最难证明有价值**——这是大量"Demo 很惊艳、上线没人用"的来源。建议从右上角切。

### 1.6 电子信息工程的六个切入口

`【推断】` 这六条是"领域工具"判据在 EE 里的具体落点，每条都对应一个可写进简历的闭环：

| 切入口 | 领域知识 | 领域工具 | 验收标准 |
|---|---|---|---|
| 硬件调试助手 | 数据手册、勘误表、原理图 | 示波器/逻辑分析仪读数、串口日志 | 定位到具体引脚/寄存器/页 |
| 器件选型 | 参数表、封装、供货 | 参数检索、替代料比对 | 参数逐项满足 + 有出处 |
| 测试自动化 | 测试规范、判定门限 | 仪器 SCPI、治具控制 | 报告可复现，门限判定一致 |
| 固件诊断 | 日志格式、错误码表 | 日志解析、寄存器读取 | 根因 + 证据行号 |
| 协议一致性 | 协议规范、时序图 | 报文解析、抓包 | 逐字段对照规范条款 |
| 产线异常分析 | 工艺参数、失效模式 | MES/测试数据查询 | 给出可执行的工艺调整量 |

`【推断】` 六个里**最容易做出量化评测的是"固件诊断"和"协议一致性"**：输入是文本日志/报文，输出是可字符串匹配的结论，评测集可以手工构造几十条。本仓库 Week 7 做的就是这个方向（同时也在那次实践里踩到了"评测集关键词泄漏"的坑，见 6.7 节）。

---

## 2. 架构：五层、三拓扑、Agent = Model + Harness

### 2.1 分层参考架构

`【推断】` 五层划分的价值在于**故障定位**：出问题时先判断在哪一层，而不是"模型不行"。

| 层 | 职责 | 典型组件 | 故障表现 |
|---|---|---|---|
| 交互层 | 入口、澄清、展示 | CLI / Web / IM / 语音 | 用户说不清、上下文丢失 |
| 编排层 | 状态机、循环、预算 | 自研循环 / LangGraph / 工作流引擎 | 死循环、步骤爆炸 |
| 能力层 | 工具、检索、记忆 | MCP Server、向量库、KV | 调错工具、检索不到 |
| 协议层 | 接入与身份 | MCP、A2A、OAuth | 版本不兼容、权限不清 |
| 系统层 | 运行、观测、成本 | 容器、Trace、计费 | 超时、账单失控 |

### 2.2 单 Agent 的内部循环

`【推断】` 最小闭环是 `observe → think → act → observe`，工业上必须加三个硬约束：

1. **步数上限**：`【事实】` 生产系统里 68% 在人工介入前最多 10 步（MAP 研究）。把它做成硬上限，不是建议值。
2. **预算上限**：token/费用/墙钟时间任一超限即中止，返回部分结果。
3. **写操作闸门**：任何不可逆动作前必须有一次显式确认。

`【推断】` 这三条不是"最佳实践"，是**把 Agent 从"演示品"变成"可交付系统"的分界线**。本仓库 Week 7 的状态机把 `conclude` 限制在 `verify` 之后、且证据 ID 必须真实存在，本质就是第 1、3 条的实例。

### 2.3 编排模式

| 模式 | 何时用 | 代价 | 反例 |
|---|---|---|---|
| 单 Agent + 工具 | 默认起点 | 上下文会膨胀 | —— |
| 顺序流水线 | 步骤固定、可分别验收 | 不灵活 | 需要动态分支时 |
| 路由（分类后分发） | 输入类型差异大 | 分类错则全错 | 类别边界模糊 |
| 并行 + 汇总 | 子任务独立 | 汇总处丢信息 | 子任务强依赖 |
| 多 Agent 委派 | 权限隔离、跨域 | 调试成本陡增 | 只是为了"看起来高级" |

`【事实】` 业界对"要不要框架"存在**真实分歧**，两边都有从业者原话（HN 讨论，均为个人观点）：

- 反方："We've removed LangChain and LangGraph from our project at work because they are literally worthless, just adding complexity and making you write MORE code…"
- 反方："I don't see the point of agent frameworks. Other than durability and checkpoints how does it help me?"
- 正方："in prod, you're going to need RAG, proper memory, tools, and orchestration anyway. Without standards you'll just end up writing your own janky framework on top of requests."
- 厂商/官方立场（Anthropic）："Frameworks can help you get started quickly, but don't hesitate to reduce abstraction layers and build with basic components as you move to production."

来源：[HN 44303865](https://news.ycombinator.com/item?id=44303865)（"literally worthless"）、[HN 47070455](https://news.ycombinator.com/item?id=47070455)（"durability and checkpoints" 与 "janky framework"）、[Anthropic](https://www.anthropic.com/research/building-effective-agents)

`【推断】` 分歧的实质不是"框架好不好"，而是**团队规模与人员经验**。一个人做原型，框架的抽象层是净负担；十个人协作、需要持久化和可观测性时，自研框架的成本会迅速超过学习成本。**判断依据应该是"你要不要自己实现 checkpoint 和重放"，而不是"别人都在用"。**

`【经验值】` 一个具体的框架成本信号（评论者自述，非测量）："the state of every graph is a stupid JSON blob with very minimal typing, and it's so hard figuring out how data moves through the system." —— 这是选择图编排框架时最该先验证的一点：**状态结构有没有类型**。来源：[HN 44303599](https://news.ycombinator.com/item?id=44303599)

### 2.4 部署形态

| 形态 | 适用 | 关键约束 |
|---|---|---|
| 本地 CLI | 个人、离线、敏感数据 | 无多租户隔离 |
| 单机服务 | 小团队 | 需要并发与超时控制 |
| 容器 + 网关 | 生产 | 健康检查、限流、密钥管理 |
| 边缘/设备侧 | 低延迟、断网可用 | 模型必须小，工具必须本地 |

`【推断】` 设备侧 Agent 是 EE 学生最容易做出差异化的形态：模型小、工具近、验收硬。代价是**上下文预算极小**，第 3.1 节的"上下文衰减"在这里会放大。

### 2.5 一页纸架构：Agent = Model + Harness

`【推断】` 把整个系统压成一句话：**Agent = Model + Harness**。模型负责"这一步做什么决定"，Harness 负责其余全部：

```
Harness = 循环控制 + 上下文构造 + 工具路由 + 状态持久化 + 预算/步数闸门 + Trace + 评测
```

`【事实】` 这个拆分的工程价值有硬证据：**同一个 GPT-4，只换 scaffold，SWE-bench Lite 从 2.7% 到 28.3%**（OpenAI 原文，见 6.5 节）。另有从业者基于 SWE-Bench Pro 的观察："if you point Augment, Cursor, and Claude Code at it with the same underlying model, they finish 17 problems apart on 731 issues with nothing different but the scaffold around them."（`【厂商声明】`，Morph 团队博客）

`【推断】` 由此得出一条对本课程最重要的结论：**在预算有限时，把时间投在 Harness 上（上下文构造、工具设计、状态与重放、评测），收益远高于追新模型。** 追模型是别人的工作，Harness 是你的工作。

### 2.6 用信号链理解 Agent

`【推断】` EE 背景的人理解 Agent 最快的方式是把它当一条**带反馈的采样链**：

| 信号链环节 | Agent 对应 | 常见失真 |
|---|---|---|
| 传感器 | 用户输入、工具返回 | 噪声、格式错、注入 |
| 抗混叠滤波 | 输入校验、结构化 | 过滤过度丢信息 |
| 采样保持 | 上下文快照 | 快照过期 |
| 量化 | 工具 schema 约束 | 量化误差 = 参数被截断 |
| 反馈环 | 观察 → 再决策 | 环路延迟导致振荡（死循环） |
| 输出驱动 | 写操作 | 无互锁则误动作 |

`【推断】` 这张表的用处是：**遇到问题先定位在链路的哪一环**。例如"模型老是调错工具"多半是量化环节（schema 描述含糊），不是传感器（模型笨）。

---

## 3. 能力模块：上下文、工具、记忆、人工接管

### 3.1 上下文工程：不是"塞得下"，是"放得对"

`【事实】` Chroma 的研究者发布的技术报告（HN 上由其本人发布）给出的结论：

> "Model performance is non-uniform across context lengths, including state-of-the-art GPT-4.1, Claude 4, Gemini 2.5, and Qwen3 models. This highlights the need for context engineering. Whether relevant information is present in a model's context is not all that matters; what matters more is how that information is presented."

来源：[HN 44564248（Context Rot）](https://news.ycombinator.com/item?id=44564248)

`【事实】` 这个结论有争议，而且是**有价值的那种争议**。同一讨论串里：

- 质疑派："its existence and severity is purely anecdotal. As far as I know, nobody has actually measured context rot systematically."（cubefox，[HN 48524620](https://news.ycombinator.com/item?id=48524620)）
- 报告方：已发技术报告并开源复现代码（HN 44564248）
- 反向证据派："I wouldn't assume a longer context is always worse."（blixt，引 Many-Shot ICL 的正向增益）

`【推断】` 正确的读法是：**"长上下文必然变差"不成立；"长上下文里塞了无关内容会让表现变差"有较强支持**。工程动作不是"尽量短"，而是**控制信噪比**——把无关检索结果、失败重试的残骸、过期的中间结论清出去。

`【经验值】` 从业者给出的上下文预算经验（均为个人自述，非测量）：

- "use at most 50% of the models context window with the recommendation to not go over 25% for large context window models"
- "Even with good context the rot will start to become apparent around 100k tokens (with Gemini 2.5)."
- "Claude Code with Opus or Sonnet gets worse the more compactions happen … even clearing the context and asking it to re-read the relevant files … gives better results."

`【推断】` 三条经验指向同一个机制：**压缩是有损的**。频繁 compaction 会把"当时不重要、现在关键"的细节丢掉。可行的工程对策是把关键状态**外置到结构化存储**（检查点/笔记文件），而不是指望模型自己记住。

### 3.2 工具设计五要素

`【推断】` 工具是 Harness 里最容易被做坏的部分。五个要素缺一个，模型就会用错：

| 要素 | 具体要求 | 做坏的典型症状 |
|---|---|---|
| 名称 | 动词 + 对象，无歧义 | `search` / `query` 泛名，模型乱选 |
| 描述 | 写"什么时候**不**该用" | 只写功能，不写边界 |
| 参数 | 每个参数有类型、范围、单位 | 单位缺失 → 数量级错 |
| 返回 | 结构化 + 明确的"空结果"语义 | 空列表与失败无法区分 |
| 错误 | 机器可读错误码 + 人可读提示 | 一律 `error: failed` |

`【事实】` 工具粒度与 schema 冲突不是理论问题，有具体报告：

- "The most common breakage I see is the agent picking the wrong tool because the schema descriptions are too similar — the model confuses …"（Reddit 检索摘要，`【经验值】`，仅摘要可引）
- "Defining some of the functions as tools was where some of the 'self' parameter issues … came up - since those parameters aren't added by the LLM, but LangGraph/Pydantic errors if there missing."（HN 41722243，发帖人 jgilhuly）

`【推断】` 第二条揭示了一个具体陷阱：**框架会在工具调用里注入隐式参数**，而模型不知道也不该知道。设计工具时要区分"模型填的参数"和"运行时注入的参数"，混在一起会让错误信息指向完全错误的方向。

### 3.3 记忆三级

`【推断】` 用存储层次类比，比"短期/长期记忆"更好落地：

| 级别 | 存什么 | 生命周期 | EE 类比 | 典型实现 |
|---|---|---|---|---|
| L1 工作区 | 当前任务全部上下文 | 一次运行 | 寄存器 | prompt + 工具返回 |
| L2 检查点 | 状态快照、可重放 | 一次会话/可恢复 | RAM | checkpoint、事件日志 |
| L3 知识库 | 领域文档、规则 | 长期 | Flash | 向量库 / 关键词索引 |

`【推断】` 三级之间**升级需要显式规则**。最常见的错误是让模型"自己决定记什么"——结果是记得多、记得乱、还污染后续上下文（对应 OWASP ASI06 Memory & Context Poisoning）。可行做法：写入 L3 必须经过结构化抽取 + 人工/规则审核。

### 3.4 人工接管的四个触发点

`【推断】` HITL 不是"加个确认按钮"，而是四个**必须触发**的位置：

| 触发点 | 判据 | 动作 |
|---|---|---|
| 不可逆操作前 | 付款、删除、发布、控设备 | 阻塞等确认 |
| 置信度低 | 结论无证据 / 多候选并列 | 给候选 + 请求裁决 |
| 预算/步数接近上限 | 剩余预算 < 阈值 | 中止并交回部分结果 |
| 证据冲突 | 工具返回互相矛盾 | 展示冲突，不擅自取舍 |

`【事实】` MCP 规范自身把"显式用户同意"写进了工具调用要求（虽然是小写 must，见 4.5 节的说明）：

> "Hosts must obtain explicit user consent before invoking any tool"
> "Tools represent arbitrary code execution and must be treated with appropriate caution."

来源：[MCP 2025-11-25 规范](https://modelcontextprotocol.io/specification/2025-11-25)

`【推断】` 注意"工具即任意代码执行"这句话的分量：**每个工具都是一个潜在的后门**。这就是第 7.2 节 ASI02 的根源。

---

## 4. 数据与知识接入：RAG 与协议层

### 4.1 六种知识接入方式与选型

`【推断】` 按"知识更新频率 × 查询形态"选：

| 方式 | 适用 | 代价 | 何时不该用 |
|---|---|---|---|
| 全量塞进上下文 | 小文档（<30k token）、一次性 | 每次调用都付费 | 文档会更新 |
| 关键词/BM25 检索 | 术语明确、编号类 | 不懂同义 | 用户表述口语化 |
| 向量检索 | 语义相近表述 | 不懂精确编号 | 需要"必须命中"的编号 |
| 混合检索 | 通用默认 | 两套索引要维护 | 数据量极小 |
| 结构化查询（SQL/API） | 参数、状态、工单 | 需要 schema | 非结构化文本 |
| 知识图谱 | 多跳关系 | 构建成本高 | 单跳问答 |

`【推断】` 表里最重要的一行是"混合检索"后面的代价。混合检索几乎总是比单一方式好，但**两套索引的一致性是长期负担**——文档更新时要同步，权重还要按查询类型调。本仓库 Week 6 的实测就撞在这上面：文档级召回 100%，但含答案的 **chunk** 只有 85%（top-5，34/40）——**索引进去了，答案段落没进去**。

### 4.2 数据源分类

| 类别 | 例子 | 接入难点 | 验收要点 |
|---|---|---|---|
| 规范/手册 | 数据手册、协议规范 | 版面复杂、图表 | 引用到页/节 |
| 结构化参数 | 参数表、BOM、测试记录 | 单位、版本 | 数值逐项比对 |
| 日志/时序 | 串口日志、抓包、告警 | 噪声、量大 | 定位到行号/时间戳 |
| 工单/对话 | 客服记录、维修记录 | 口语、缩写 | 意图 + 处置一致 |
| 实时状态 | 传感器、MES、库存 | 延迟、权限 | 新鲜度标注 |

### 4.3 RAG 的基本链路与工程参数

`【推断】` 链路：`解析 → 切分 → 索引 → 召回 → 重排 → 组装 → 生成 → 引用校验`。每一环都有可测的失败：

| 环节 | 关键参数 | 失败表现 | 怎么测 |
|---|---|---|---|
| 解析 | 版面/表格还原 | 表格变乱码 | 抽样人工看 |
| 切分 | 大小、重叠 | 答案被切断 | chunk 级召回率 |
| 索引 | 向量模型、混合权重 | 同义/编号不匹配 | 分类型召回率 |
| 召回 | top-k | k 太小丢答案 | 召回率 vs k 曲线 |
| 重排 | 重排模型 | 把对的排下去 | top-1 命中率 |
| 组装 | 上下文预算 | 塞太多反而变差 | 端到端准确率 |
| 生成 | 温度、格式约束 | 编造引用 | 引用有效率 |
| 校验 | 引用是否存在 | 假引用通过 | 拦截率 |

`【经验值】` 本仓库 Week 6 在 3 份文档、11 个 chunk、50 题上的实测（本地网关，非公开基准）：

| 指标 | top-k=5 | top-k=10 |
|---|---|---|
| 总体准确率 | 86.0% | 98.0% |
| 可答题准确率 | 82.5% | 97.5% |
| 拒答准确率 | 100.0% | 100.0% |
| 引用有效率 | 82.5% | 97.5% |

`【推断】` 这组数字的价值不在绝对值（数据量太小），而在**它暴露了一个指标口径问题**：预检报"期望文档 top-5 覆盖率 100%"，但端到端准确率只有 82.5%。差异来自**文档级召回 ≠ chunk 级召回**。补算 chunk 级（口径：40 条可答题 = 30 条 answerable + 10 条 multi-hop 中，期望关键词所在 chunk 全部进入 top-k 的题数）：top-5 **85%（34/40）**（q18、q31、q32、q33、q36、q37 共 6 题的期望 chunk 未进 top-5，见 `week06/README.md` 逐条核对）、top-10 100%（40/40；上述 6 题证据补齐后全部通过，top-10 唯一失败 q12 是概率性引用格式错误，不是检索缺失）。**任何 RAG 评测都必须报 chunk 级召回，否则会系统性高估。**

### 4.4 GraphRAG 与知识图谱

`【推断】` 只在两种情况下值得：**多跳关系**（A 的供应商的另一个产品的召回记录）和**需要解释路径**（为什么推荐这个替代料）。单跳问答用图谱是纯成本。判断方法：把你的 20 条测试题画成"实体-关系图"，如果多数题只涉及 1–2 个跳，别上图谱。

### 4.5 协议与接口：MCP 与 A2A（本轮最重要的修正）

`【事实】` **MCP 是 Agent 接入工具/数据源的协议；A2A 是 Agent 之间互操作的协议。** A2A 由 Google 发起，2025-06-23 在 Open Source Summit North America 捐给 Linux Foundation。Linux Foundation 新闻稿原文："A2A enables autonomous agents to discover one another, exchange information securely and collaborate across systems." Google 的 Mike Smith 对两者关系的原话："the idea behind MCP is to connect agents to tools and data sources. A2A is all about connecting agents to each other."

来源：[Linux Foundation 新闻稿](https://www.linuxfoundation.org/press/linux-foundation-launches-the-agent2agent-protocol-project-to-enable-secure-intelligent-communication-between-ai-agents)、[The New Stack](https://thenewstack.io/google-donates-the-agent2agent-protocol-to-the-linux-foundation/)

`【事实】` **MCP 的当前修订版是 2026-07-28，不是 2025-11-25。** 官方 versioning 页原文："The **current** protocol version is **2026-07-28**."

来源：[MCP Versioning](https://modelcontextprotocol.io/specification/versioning)

`【事实】` 2026-07-28 相对 2025-11-25 的**破坏性变更**（原文摘要）：

1. "Remove protocol-level sessions and the `Mcp-Session-Id` header from the Streamable HTTP transport."
2. "Make MCP stateless: remove the `initialize`/`notifications/initialized` handshake. Every request now carries its protocol version and client capabilities in `_meta`."
3. "Add `server/discover`: servers MUST implement this RPC to advertise their supported protocol versions, capabilities, and identity."
4. "Replace the HTTP GET endpoint and `resources/subscribe`/`resources/unsubscribe` with `subscriptions/listen`."
5. "Remove `ping`, `logging/setLevel`, and `notifications/roots/list_changed`."
6. "All results now carry a required `resultType` field."
7. "Remove SSE stream resumability and message redelivery (the `Last-Event-ID` header and SSE event IDs)."
8. 引入 **MRTR（Multi Round-Trip Requests）** 模式，服务端不再主动发起 `roots/list` / `sampling/createMessage` / `elicitation/create`，改为返回 `InputRequiredResult`。

来源：[MCP 2026-07-28 Key Changes](https://modelcontextprotocol.io/specification/2026-07-28/changelog)

`【推断】` 第 2 条对学习者是**最要紧的一条**：几乎所有中文教程、大量开源 SDK 示例、以及本仓库自己的 `week10/mcp_client.py`，都还在用 `initialize` + `protocolVersion: "2024-11-05"` 的三段式握手（注：本仓库 `week10/mcp_client.py` 已于 2026-12-20 迁移到 2026-07-28）。这在 2026-07-28 下已经是**被移除的机制**。写代码时要么钉住旧版本并在文档里写明，要么按新版写；**最坏的是以为自己写的是"最新"**。

`【事实】` 传输层与授权（这两点是 v3 未覆盖、本轮补抓的）：

- "1. [stdio](…): newline-delimited messages over the standard streams of a client-launched subprocess. 2. [Streamable HTTP](…): each message is an HTTP POST to a single MCP endpoint"
- "Authorization is **OPTIONAL** for MCP implementations."；"A protected _MCP server_ acts as an [OAuth 2.1 resource server]"；"Authorization servers **MUST** implement OAuth 2.1 with appropriate security measures"
- "Implementations using an STDIO transport **SHOULD NOT** follow this specification, and instead retrieve credentials from the environment."

来源：[Transports 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports)、[Authorization 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)

`【推断】` 这解释了一个常见困惑：**本地 stdio 型 MCP Server 不该走 OAuth，靠环境变量拿凭据；只有 HTTP 型才走 OAuth 2.1**。把两者混为一谈会让"我的 MCP Server 要不要做鉴权"变成无解的问题。

`【事实】` 同页 "Security and Trust & Safety → Key Principles" 中两条相关要求用的是**小写 must**（"Hosts must obtain explicit user consent before invoking any tool"、"Tools represent arbitrary code execution and must be treated with appropriate caution."）；该页开头同时声明：关键词只有在**全大写**出现时才按 BCP 14 解释。因此这两条不是规范级 MUST 要求，应作为**指导性原则**引用（§3.4 的引用即按此口径）。

来源：[MCP 2025-11-25 规范](https://modelcontextprotocol.io/specification/2025-11-25)

`【事实】` v3 里写的"2026 年与 MCP 一同纳入 Agentic AI Foundation（AAIF）生态"——**本轮语料中零命中**，无法证实。标注为 `【未证实】`，不应继续引用。

### 4.6 数据治理与质量指标

`【推断】` 四个必须测的治理指标，都能自动算：

| 指标 | 定义 | 为什么重要 |
|---|---|---|
| 引用有效率 | 引用能定位到真实片段的比例 | 防编造出处 |
| 知识新鲜度 | 文档版本与索引版本的一致率 | 防答过期参数 |
| 覆盖缺口 | 无命中查询的占比 | 决定补哪些文档 |
| 冲突率 | 多来源互相矛盾的查询占比 | 决定要不要人工裁决环节 |

`【经验值】` 本仓库 Week 6 的引用有效率在 top-k=5 时是 82.5%，且失败案例里有一例是模型把 `[tps54331_datasheet p.2 §Pin Configuration]` 当成了 `source_id`（应为 `S1`）。这说明**引用校验器必须校验"引用指向的对象存在"，而不只是"格式像引用"**。

---

## 5. 开发流程：八阶段与验收门

`【推断】` 八个阶段，每个阶段必须有**可判定的验收门**。没有门的阶段不是阶段，是"做过了"。

| # | 阶段 | 产出物 | 验收门（不过就不许进下一阶段） |
|---|---|---|---|
| 1 | 场景立项与算账 | 一页纸：任务、频率、现状成本、目标成本 | 能说清"现在谁在做、花多久、错一次赔多少" |
| 2 | 流程拆解与任务规格 | 任务清单 + 输入/输出/终止条件 | 每条任务有可自动判定的成功定义 |
| 3 | 工具与系统接入 | 工具清单 + schema + 权限表 | 每个工具能单独调用并返回结构化结果 |
| 4 | 知识与数据接入 | 索引 + 引用格式 | chunk 级召回率达标（不是文档级） |
| 5 | 评测集建设 | 20–50 条带标注用例 + 退化基线 | 退化基线分数显著低于真跑（见 6.7） |
| 6 | 原型与内测 | 可运行闭环 + trace | 20 条用例 pass^1 达标，且失败可归因 |
| 7 | 灰度上线 | 监控、预算闸门、回滚预案 | 写操作 0 越权；预算超限自动中止 |
| 8 | 运营迭代 | 失败案例库 + 回归集 | 每次改动跑回归集，退化即回滚 |

`【推断】` 阶段 5 的"退化基线"是本报告最想强调的一条工程纪律，它不是学术概念，而是**一分钟就能做的自检**：把输入原样喂给评分函数，如果分数很高，说明评分器在测"有没有抄到输入"，而不是"有没有答对"。本仓库 Week 7 就靠这个自检发现：20 条诊断用例里，19 条的期望关键词逐字出现在日志里，于是"把整份日志原样输出"这个假诊断拿了 95% 的 top-1 分。

### 5.1 阶段 1：场景立项与算账

`【推断】` 三个必须算的数：

1. **现状单位成本**：人做一次要多久 × 时薪。
2. **错误成本**：错一次的期望损失（含返工、赔偿、停机）。
3. **接管成本**：Agent 不确定时转人工的比例 × 人工成本。

`【推断】` 三者相加才是"总成本"。大量项目只算第 1 项，上线后发现接管率 40%，总成本反而更高——这是"Demo 惊艳、上线没人用"的经济学解释。

### 5.2 阶段 2：流程拆解与任务规格

`【推断】` 一条任务规格必须包含五元组：

```
(task_id, 输入约束, 输出物, 终止条件, 成功判据)
```

`【推断】` 缺任何一个都会在评测阶段爆炸。最常见的是缺"终止条件"——模型不知道什么时候该停，于是无限调用工具或过早给结论。

### 5.3 阶段 3：工具与系统接入

`【推断】` 工具接入的验收标准是"**能单独调用**"：不经过模型，直接用脚本调用工具，看返回是否结构化、错误是否可读。这一步能提前发现 80% 的工具设计问题。

`【事实】` MCP 的 current 修订版把"服务端必须能被发现"写成了硬要求（"servers MUST implement this RPC"），这意味着工具接入不再只是"我这边能调通"，还包括**能力声明可被客户端查询**。

### 5.4 阶段 4：知识与数据接入

见 4.3。核心纪律：**报 chunk 级召回，不报文档级召回**。

### 5.5 阶段 5：评测集建设

`【推断】` 最小可用评测集的四条构造规则（每条都从实际踩坑里来）：

| 规则 | 为什么 | 反例（本仓库真实踩过） |
|---|---|---|
| 答案词不得出现在输入里 | 否则"复印输入"就能得分 | 期望关键词 `LDO` 出现在日志里 |
| 每题至少一个干扰项 | 单一候选 = 无区分度 | 20 题里 19 题只有一个可能答案 |
| 必须有"无法判断"用例 | 测拒答能力 | 全部用例都有唯一正解 |
| top-1 与 top-3 必须可分离 | 两者相等说明无区分度 | top-1 = top-3 = 100% |

### 5.6 阶段 6：原型与内测

`【推断】` 内测的最小要求不是"跑通"，而是"**失败可归因**"。每条失败必须能落进一个类别：检索没召回 / 工具调错 / 参数错 / 推理错 / 拒答错 / 幻觉。归不了类的失败等于没有信息。

### 5.7 阶段 7：灰度上线

`【推断】` 灰度期的三个硬闸门：预算上限、步数上限、写操作白名单。三者都必须是**代码里的硬约束**，不能是提示词里的"请不要"。

### 5.8 阶段 8：运营迭代

`【推断】` 把线上失败案例**回流成评测用例**，是唯一能让系统随时间变好的机制。没有回流的项目，三个月后能力原地踏步。

---

## 6. 评测：从 pass@k 到 pass^k，以及为什么大多数评测不可信

### 6.1 先统一术语

| 术语 | 含义 | 对应问题 |
|---|---|---|
| Task | 一条可独立评分的请求 | 要测什么 |
| Trial | 同一任务的一次完整运行 | 这次对了吗 |
| Grader | 判定 trial 成败的规则/脚本/模型 | 怎么算对 |
| Transcript | 一次 trial 的完整轨迹 | 为什么对/错 |
| Outcome | 任务结束后的外部状态 | 世界真的变了吗 |
| Harness | 发任务、并发、记录、评分、汇总的基础设施 | 怎么规模化地测 |

`【推断】` 垂类 Agent 必须优先评 **Outcome**。τ-bench 的做法是"对话结束后比对数据库状态"，而不是"看回答像不像"。

### 6.2 pass@k 与 pass^k：最容易混的一对指标

`【事实】` τ-bench 论文原文定义：

> "we propose a new metric – passˆk (pass hat k), defined as the chance that all k i.i.d. task trials are successful, averaged across tasks."

并明确与 pass@k 的分工：

> "For tasks like code generation with good verification techniques (unit tests), the community has defined the pass@k … we propose a new metric – passˆk"

来源：[τ-bench 论文（ICLR 2025）](https://proceedings.iclr.cc/paper_files/paper/2025/file/1b126cc38b8638e07bef37e7b2bb72bf-Paper-Conference.pdf)

`【事实】` 两者的公式（来自 agent-evals 的指标文档，代码里就是这么算的）：

| 指标 | 含义 | 公式 |
|---|---|---|
| pass@1 | 通过 trial 的占比 | `c / n` |
| pass@k | k 次里**至少一次**通过 | `1 − C(n−c, k) / C(n, k)` |
| pass^k | k 次**全部**通过 | `C(c, k) / C(n, k)` |

等价展开（数值更稳）：`C(c,k)/C(n,k) = Π_{i=0..k−1} (c−i)/(n−i)`。边界：`n < k` 返回 null；`c < k` 时 pass^k 恰为 0。

来源：[agent-evals metrics](https://github.com/DavidKloster/agent-evals/blob/main/docs/metrics.md)

`【推断】` **这两个指标回答的是相反的问题**：pass@k 问"给它 k 次机会能不能做对"（关心能力上限），pass^k 问"连续 k 次都要对，它行不行"（关心可靠性）。产品上线要看后者。用 pass@k 汇报进度、用 pass^k 汇报质量，不能混。

`【事实】` 真实衰减有多快（均匀假设下的对照表，来自 pass^k 概念页）：

| 单次成功率 | pass^1 | pass^2 | pass^4 | pass^8 |
|---|---|---|---|---|
| 80% | 80.0% | 64.0% | 41.0% | 16.8% |
| 90% | 90.0% | 81.0% | 65.6% | 43.0% |
| 95% | 95.0% | 90.3% | 81.5% | 66.3% |
| 99% | 99.0% | 98.0% | 96.1% | 92.3% |

来源：[sandtable: pass^k](https://sandtable.dev/concepts/pass-k)

`【事实】` τ-bench 实测的崩塌幅度：

> "even state-of-the-art function calling agents (like gpt-4o) succeed on < 50% of the tasks, and are quite inconsistent (passˆ8 < 25% in retail)"

另据论文正文："Even for the best-performing gpt-4o function calling agent which has a > 60% average task success, passˆ8 drops to < 25%."

`【推断】` 注意后半句：**平均成功率 >60% 的 Agent，pass^8 掉到 <25%**。如果只报平均分，会得出"接近可用"的结论；报 pass^8，结论是"每 8 次连续使用就有 3/4 概率出一次错"。这就是为什么本报告把 pass^k 放在指标体系的第一位。

`【经验值】` 一个必须知道的统计陷阱："With 10 tasks, one flaky task moves pass^k by up to 10 points. Treat small differences between runs as noise."（sandtable）——**小样本上的 pass^k 差异没有意义**。同理，4 次全过给出的置信区间是 51%–100%，不是 100%。

### 6.3 离线基准：它们测什么，不测什么

| 基准 | 测什么 | 不测什么 | 已知缺陷 |
|---|---|---|---|
| τ-bench / τ²-bench | 多轮对话 + 领域 API + 策略遵循，末态数据库比对 | 长任务、跨系统 | 旧仓库任务已过时，官方要求用 τ³-bench |
| SWE-bench Verified | 代码修复、测试通过 | 需求歧义、架构取舍 | 500 题，可能被预训练污染 |
| GAIA | 通用助手多步任务 | 领域规则遵循 | 与生产任务分布差异大 |

`【事实】` τ-bench 官方仓库的警告（这条很多人不知道）：

> "The tasks in this repo are not updated. This repository contains outdated versions of the airline and retail tasks. Please use τ³-bench"

来源：[sierra-research/tau-bench](https://github.com/sierra-research/tau-bench)

`【事实】` SWE-bench Verified 的来源与规模：

> "Together with the authors of SWE-bench, we are releasing SWE-bench Verified: a subset of the original test set from SWE-bench, consisting of 500 samples verified to be non-problematic by our human annotators. This version supersedes the original SWE-bench and SWE-bench Lite test sets."

`【事实】` 同一页面还自陈了污染风险："large foundation models that are pre-trained on internet text are likely to be contaminated on the tasks"。

`【事实】` GAIA 的定位（论文摘要原文）：

> "GAIA proposes real-world questions that require a set of fundamental abilities such as reasoning, multi-modality handling, web browsing, and generally tool-use proficiency. GAIA questions are conceptually simple for humans yet challenging for most advanced AIs"

来源：[GAIA (arXiv:2311.12983)](https://arxiv.org/abs/2311.12983)

`【推断】` GAIA 测的是"通用助手的综合工具使用"，恰好**不含领域规则遵循**——这正是垂类评测必须自建用例的原因，而不是直接拿公开榜代替。

`【推断】` 所以基准的正确用法只有三种：比较架构/模型的**相对**能力、做**回归**测试、发现**典型失败模式**。不能用来承诺客户"我们准确率 90%"。

### 6.4 自建评测 harness：最小可用版本

`【推断】` 一个能跑的 harness 只需要五个文件：

```
cases.jsonl      # 一条任务一行：id, input, 期望判据
grade.py         # 纯函数： (case, result) -> (passed, reason)
run.py           # 驱动：并发、重试、记录 trace
report.py        # 汇总：pass^1 / pass^k / 失败分类 / 成本
baseline.py      # 退化基线：不调模型，把输入原样喂给 grade
```

`【推断】` `baseline.py` 是这套东西里最有价值、也最容易被跳过的一个。它回答一个问题：**"如果我不做任何智能处理，能拿多少分？"** 如果这个分数很高，你的评测集在测别的东西。

`【事实】` 评测基础设施自身也会腐化，这是一线反馈："Testing intermediate trajectories, retries, and non-deterministic state often turns into flaky LLM judges, slow test runs, or snapshot diffs that become painful to maintain."（HN 49430207，作者 kiops）

`【推断】` 对策是**把判据尽量做成确定性的**：能用"工具是否被调用"就不用"回答是否合理"；能用"字段是否相等"就不用"语义是否相近"。LLM-as-judge 只留给确实无法规则化的部分，且要固定模型版本、记录 judge 的原始输出。

`【事实】` 一个具体的 judge 稳定性反例（Reddit 评论，`【经验值】`）："Same transcript scored 7/10 on one run, 4/10 on the next." 该评论者的结论是换回"dumb binary checks"。

### 6.5 Harness 效应：为什么"换模型"常常不是最优动作

`【事实】` OpenAI 在 SWE-bench Verified 公告里的原话：

> "Looking at the difference between the worst- and best-performing scaffolds for a given model on the SWE-bench leaderboards, we can see that, for example, GPT‑4's performance on SWE-bench Lite varies between 2.7% using an early RAG-based scaffold and 28.3% using CodeR."

来源：[OpenAI: Introducing SWE-bench Verified](https://openai.com/index/introducing-swe-bench-verified/)

`【事实】` 同一现象的另一份观察（`【厂商声明】`，Morph 团队博客）："if you point Augment, Cursor, and Claude Code at it with the same underlying model, they finish 17 problems apart on 731 issues with nothing different but the scaffold around them."

`【推断】` 2.7% → 28.3% 是 **10.5 倍**。这个倍数的意义不是"某个 scaffold 特别好"，而是：**在同一模型下，Harness 的设计空间比模型选择的设计空间大一个数量级**。对预算有限的学生项目，这是唯一现实的优化方向。

`【推断】` 但要避免过度解读：这个对比来自 SWE-bench Lite（代码修复），换到别的任务上倍数会变。正确结论是"Harness 值得优先投入"，不是"Harness 能提升 10 倍"。

### 6.6 线上评测：Trace 是一等公民

`【推断】` 线上没有"标准答案"，只有 trace。最小 trace 应包含：输入、每次工具调用的参数与返回、模型原始输出、耗时、token、费用、最终状态。没有 trace 的线上系统等于黑盒，出问题只能靠猜。

`【事实】` 可观测性缺口有量化数据（`【厂商声明】`，Dataiku/Harris Poll，3,151 名 AI 决策者，2026-09）：

> "Just 36% of AI decision-makers have full real-time observability into all agents and systems, including what agents are doing, what data they access, and what actions they take"
> "68% of AI decision-makers say if an AI agent failed or acted outside policy right now, it could take days to detect, if detected at all"

来源：[Dataiku Enterprise AI Success Report 2026](https://www.dataiku.com/company/news/dataiku-enterprise-ai-success-report-2026)

`【推断】` 这两条是本报告里最"扎心"的数据：**三分之二的组织承认，Agent 出错可能要几天才发现**。对个人项目，等价的风险是"没有 trace，你根本不知道自己上周的改动把哪条用例弄坏了"。

### 6.7 退化基线：一次真实的方法论事故

这一节记录本仓库 Week 7 的实测过程，因为它是"评测集设计错误"最清晰的样本。

**第一轮结果**：20 条固件诊断用例，top-1 100%、top-3 100%、平均 4.05 步、写操作 0 次。看起来完美。

**触发的怀疑**：top-1 与 top-3 完全相等。这在这类任务里几乎不可能——除非评分没有区分度。

**退化基线测试**（不调用模型，把假"诊断"直接喂给评分函数）：

| 假诊断 | top-1 | top-3 |
|---|---|---|
| 原样输出整份日志 | **95.0%** | 95.0% |
| 只输出 `symptom` 字段 | 45.0% | 45.0% |
| 输出 `expected_keywords` 本身 | 100% | 100% |

> **口径注记（2026-12-19 核对）**：本表是 v1 评测集（20 条）时期的记录，**原始基线输出未归档**。仓库现存可核对的证据只有：① 第一版「复印日志」top-1 = 95.0% 与「20 条里 19 条日志逐字含期望关键词」见 `README.md`、`week07/README.md` 的事后记述（无原始输出文件）；② 第一轮真跑日志 `logs/week07_eval.log`（20 例、top-1 100%、平均 4.05 步）。「只输出 `symptom` 字段 = 45.0%」一行**无任何归档产物可复核**，按早期未归档运行保留，不作为可复现数字引用。现行 v2（24 例）的退化基线实测：`copy_log` 0.0%、`symptom_only` 0.0%、`kb_oracle` 100.0%（`week07/baseline_report.md`）。

**根因**：评分规则是"结论里是否包含全部 `expected_keywords`"，而这些关键词在日志里本来就有。20 条里 19 条的日志逐字包含全部期望关键词。

**结论**：那次 100% 只证明了"状态机能跑通、证据校验没误杀、写保护生效"，**没有证明诊断能力**。

**修正后的评测集设计要求**（已写进验收门）：

1. 期望关键词不得出现在输入里（答案必须来自知识库或推理）
2. 每题至少一个干扰项（同一份日志有两个候选根因，只有一个对）
3. 必须有"无法判断"用例（测拒答）
4. 退化基线分数必须显著低于真跑（本仓库的门槛：复印日志的 top-1 < 30%）

`【推断】` 这个事故的普遍性远超一个课程作业：**任何"从输入里抽取结论"的任务，都天然存在关键词泄漏风险**。日志诊断、报文解析、工单分类、文档问答全都在内。验收门里加一条自动化检查（"期望词是否出现在输入中"）的成本是十分钟，收益是避免一个假的 100%。

---

## 7. 挑战：失败率、agent washing、OWASP 的十类风险

### 7.1 市场热度与失败率：两组不矛盾的数据

`【事实】` Gartner（2025-06-25 新闻稿）：

> "Over 40% of agentic AI projects will be canceled by the end of 2027, due to escalating costs, unclear business value or inadequate risk controls."

同一篇给出的调研与判断：

> 2025 年 1 月对 3,412 名参会者的调查：19% 表示组织在 agentic AI 上有"重大投入"，42% 保守投入，8% 未投入，31% 观望或不确定。
> "Gartner estimates only about 130 of the thousands of agentic AI vendors are real."

来源：[Gartner 新闻稿](https://www.gartner.com/en/newsroom/press-releases/2025-06-25-gartner-predicts-over-40-percent-of-agentic-ai-projects-will-be-canceled-by-end-of-2027)

`【事实】` G2（2026 年 7 月调研，1,019 名 B2B 决策者）：

> "8 in 10 B2B software buyers we polled say their companies purchased AI agent software or services in the past 12 months, a 25% increase from our 2025 study. The number of organizations using agents in limited or scaled production also hit 66%, an 18% year-over-year increase. Among respondents whose agent pilots concluded in the past year, 46% say more than half of those pilots advanced to full production."

来源：[G2 2026 AI Agents Insight Report](https://sell.g2.com/g2-2026-ai-agents-insight-report)

`【事实】` Anthropic 委托 Material 的调研（500+ 美国技术负责人，2025 年末）：

> "More than half (57%) now use agents to handle multi-stage workflows, while 16% have progressed to cross-functional or end-to-end processes spanning multiple teams or business functions."
> 编码 Agent：86% 的组织"已把 AI 编码 Agent 用于生产代码"（企业 91%、中小企业 83%）。

来源：[The 2026 State of AI Agents Report](https://resources.anthropic.com/hubfs/State%20of%20AI%20Agents%20Report.pdf)

`【推断】` 三组数字放在一起才是完整图景：**采用率在快速上升（66%/86%），同时项目死亡率也很高（>40% 会被取消）**。这不矛盾——意味着"大量试点、大量淘汰、少数规模化"。对学习者的含义：不要用"采用率高"论证"这个方向稳"，也不要因为"死亡率高"就不做；要做的是**把验收门做硬**，让自己成为活下来的那一批。

`【事实】` 一个被广泛误引的数字需要澄清。MIT NANDA 报告被媒体概括为"95% 的企业 AI 项目失败"，但该数字在不同页指代不同总体：组织（"95% of organisations are getting zero return"）、试点（"Only 5% of integrated AI pilots are extracting millions in value"）、工具（"Only 5% of custom enterprise AI tools reach production"）、解决方案（"A 95% failure rate for enterprise AI solutions"）。且"成功"的定义在报告内部有两套（自报的生产力影响 vs 部署超越试点且有可测 KPI）。

来源：[MIT NANDA 报告正文](https://assets-eu-01.kc-usercontent.com/7ff82934-dc53-0199-2df4-63cc0bc840bc/1c9155fa-b0bf-4d3b-b3d6-edaf626f3f78/v0.1_State_of_AI_in_Business_2025_Report.pdf)、[对该说法的口径分析](https://bardak.ai/posts/mit-95-percent-ai-pilots-fail)

`【推断】` 引用这个数字时**必须带上总体**（是组织、试点还是工具），否则就是误导。这也是本报告在第 10 节专门讨论"市场数据口径"的原因。

`【事实】` 垂类（行业专用）需求侧有独立数据（`【厂商声明】`，Dataiku/Harris Poll，3,151 人，9 国 6 行业）：

> "91% expect AI reasoning that understands their industry to become a competitive requirement by the end of 2027. And 73% say general-purpose solutions consistently fail to capture their industry's regulations, workflows, and decision logic."
> "more than half (51%) say at least a quarter of their AI budget was wasted because AI projects never reached production."
> "71% would choose an industry-specific AI solution"（在核心能力相当的前提下）

来源：[Dataiku Enterprise AI Success Report 2026](https://www.dataiku.com/company/news/dataiku-enterprise-ai-success-report-2026)

`【推断】` 这组数据是"垂类"这个方向最直接的需求侧证据，但它是**厂商委托的调查**，被调查者的回答与采购意向相关，存在社会赞许偏差。当"方向信号"用可以，当"市场规模"用不行。

### 7.2 安全：OWASP Agentic Top 10（ASI01–ASI10）

`【事实】` 官方清单（来自 OWASP 原始 PDF，非摘要页）：

| 编号 | 名称（原文） |
|---|---|
| ASI01 | Agent Goal Hijack |
| ASI02 | Tool Misuse and Exploitation |
| ASI03 | Identity and Privilege Abuse |
| ASI04 | Agentic Supply Chain Vulnerabilities |
| ASI05 | Unexpected Code Execution (RCE) |
| ASI06 | Memory & Context Poisoning |
| ASI07 | Insecure Inter-Agent Communication |
| ASI08 | Cascading Failures |
| ASI09 | Human-Agent Trust Exploitation |
| ASI10 | Rogue Agents |

来源：[OWASP Top 10 for Agentic Applications 2026（PDF）](https://genai.owasp.org/download/52117/)

`【事实】` 两条容易搞错的归属关系：

- **Excessive Agency 不是 ASI 条目**，它是 OWASP **LLM06:2025** 的名字。ASI02 的原文只说"This relates to **LLM06:2025** (Excessive Agency)"，是"相关"，不是"同一条"。
- ASI02 的机制描述："Agents can misuse legitimate tools due to prompt injection, misalignment, or unsafe delegation or ambiguous instruction – leading to data exfiltration, tool output manipulation or workflow hijacking."
- ASI06 的机制描述："adversaries corrupt or seed this context with malicious or misleading data, causing future reasoning, planning, or tool use to become biased, unsafe, or aid exfiltration."

`【推断】` 对垂类 Agent，优先级排序应该是：

| 优先级 | 风险 | 理由 | 最小可行对策 |
|---|---|---|---|
| P0 | ASI02 工具滥用 | 工具就是权限 | 参数白名单 + 范围校验 + 写操作二次确认 |
| P0 | ASI01 目标劫持 | 检索内容/网页都可能注入 | 把检索内容标记为不可信数据，不与指令同层 |
| P1 | ASI06 记忆投毒 | 长期记忆会累积污染 | 写入需审核；定期重放回归集 |
| P1 | ASI08 级联失败 | 一次工具错误被后续放大 | 每次工具调用后校验，失败即停 |
| P2 | ASI03 身份与权限 | 多租户串号 | 每次调用绑定主体身份，不共享缓存 |
| P2 | ASI09 信任滥用 | 用户过度相信输出 | 强制展示出处与不确定性 |

`【事实】` 一线报告里有一条与 ASI03 完全对应的实例（`【经验值】`，HN 47325105，作者 harperlabs）：

> "7. Authorization confusion — multi-tenant system, cached context from User A bleeds into User B's session"

`【推断】` 这条的价值在于它把"权限"从一个抽象风险变成了一个具体 bug：**共享缓存 + 无主体绑定 = 串号**。修法很土：缓存 key 里加 tenant/user。

---

## 8. 案例拆解

### 8.1 Klarna：一条完整的"过度自动化 → 回退"时间线

这是本报告能找到的、证据链最完整的公开案例。四个独立来源相互印证：

| 时间 | 事件 | 来源 |
|---|---|---|
| 2024-02 | Klarna 官方称 AI 助手首月承接三分之二客服对话（230 万次），平均解决时间 < 2 分钟 | CX Dive 2025-05-09 回溯报道 |
| 2024 年内 | 宣布 AI 可完成 700 名客服的工作；暂停招聘一年多；员工从 5,500 降至 3,400 | Fast Company 2026-01-12 |
| 2025-05 | 转向：客户"始终可以选择与真人对话"；启动 Uber 式客服试点 | Bloomberg（标题与导语）/ CX Dive |
| 2026-01（媒体评述） | "六个月后，客户满意度显著下降，服务质量不稳定"；工程师/设计师被临时调去答客服 | Fast Company（媒体评述，非 Klarna 官方确认） |
| 2026-02 | CEO 说明：AI 答简单问题，人工转为"VIP 体验"；澄清此前是停止使用外包而非裁员 | CX Dive 2026-02-20 |

`【事实】` 官方口径的转折点原话（Klarna 发言人 Clare Nordstrom 给 CX Dive 的邮件）：

> "While Klarna pioneered the use of AI in customer service with groundbreaking results, this strategy will now evolve to the next level. AI gives us speed. Talent gives us empathy."

`【事实】` 需要注意的是，Klarna 并未放弃 AI：同一篇报道里，发言人称聊天机器人仍处理三分之二的客户咨询，响应时间改善 82%，重复问题下降 25%。**变化的是"兜底路径"必须存在，而不是"AI 退场"。**

`【推断】` 三条对这个课程直接有用的结论：

1. **"能处理多少比例"不是验收指标，"最坏情况有没有出路"才是。** Klarna 的 AI 处理了 2/3，剩下 1/3 的处置方式决定了品牌受损程度。
2. **成本节省会掩盖质量下降，直到它变成公关事件。** 需要预先定义"质量红线"指标（本例中应是 CSAT 与重复联系率），而不是只看单位成本。
3. **人工兜底不是"降级方案"，是产品的一部分。** 设计时就要给它 SLA 和入口，而不是出事后临时拉工程师接电话。

`【推断】` 反面教训同样重要：把 Klarna 读成"AI 客服失败"是错的。它成功处理了大部分流量，失败的是**没有为长尾设计路径**。这个区分决定了你从案例里学到的是"别用 AI"还是"要设计兜底"。

### 8.2 代码 Agent：Harness 决定分数的实证

见 6.5。核心事实：同一 GPT-4，SWE-bench Lite 上 2.7%（早期 RAG scaffold）vs 28.3%（CodeR scaffold）。这是"Harness 优先"最硬的一条证据。

`【推断】` 对学生的可操作版本：不要在还没有 trace、没有回归集、没有工具 schema 规范的时候去换模型。先把这三样补齐，收益比换模型大。

### 8.3 案例横向对比

| 维度 | Klarna（客服） | 代码 Agent | 固件诊断（本仓库 Week 7） |
|---|---|---|---|
| 任务边界 | 清晰（客服问答） | 清晰（修 issue） | 清晰（定位根因） |
| 领域知识 | 产品/政策 | 代码库 | 错误码表 + 日志格式 |
| 领域工具 | 订单/退款系统 | 文件编辑 + 测试执行 | 日志解析 + 知识库检索 |
| 领域验收 | 解决率 + CSAT | 测试通过 | 根因关键词 + 证据 ID |
| 主要失败模式 | 长尾无人兜底 | 上下文污染、定位错 | **评测集泄漏（本项目实际踩到）** |
| 教训 | 兜底路径是产品的一部分 | Harness > 模型 | 退化基线是必需的自检 |

### 8.4 失败模式清单（按出现频率）

`【推断】` 综合本轮一手材料，按"被提到的次数"排序：

| # | 失败模式 | 一手证据 |
|---|---|---|
| 1 | 上下文污染 / 上下文腐烂 | Chroma 报告 + 多条 HN 讨论 |
| 2 | 工具 schema 描述含糊导致选错工具 | Reddit 检索摘要（`【经验值】`） |
| 3 | 静默失败（无报错，只是变错） | "No error. Just wrong behavior."（HN 47325105） |
| 4 | 成本失控 | 多条 Reddit 帖（本轮仅拿到摘要，见 10.4） |
| 5 | 状态/检查点难调试 | "state of every graph is a stupid JSON blob"（HN 44303599） |
| 6 | 评测基础设施自身不稳 | "flaky LLM judges, slow test runs"（HN 49430207） |
| 7 | 多租户上下文串号 | "cached context from User A bleeds into User B's session"（HN 47325105） |
| 8 | 框架迁移成为长期负债 | "It still isn't complete, it just introduces a lot of abstraction layers"（HN 44303599） |

`【推断】` 第 3 条"静默失败"是最危险的，因为它不会触发任何告警。对策只有一条：**每次工具调用后做结果校验**，而不是等最后看输出像不像。

---

## 9. 电子信息工程背景的学习路径

### 9.1 能力地图

`【推断】` 四个能力块，按"能独立交付一个闭环"倒推：

| 能力块 | 具体内容 | 可验证的产出 |
|---|---|---|
| 任务建模 | 把领域流程拆成可判定任务 | 一份 20 条任务的规格表 |
| Harness 工程 | 循环、工具、状态、预算、trace | 一个能跑的 CLI Agent |
| 数据接入 | 切分、混合检索、引用校验 | chunk 级召回率报告 |
| 评测 | 用例设计、退化基线、pass^k | 一份带失败归因的评测报告 |

### 9.2 12 周计划

> **注记**：本节 12 周表只是**建议路径**；实际 12 周操作口径以 `docs/PLAN.md`（≡ `cc/垂类智能体12周学习检查清单.md`）为准。

| 周 | 主题 | 验收门 |
|---|---|---|
| 1–2 | 定义与边界、读一手文档 | 写出自己项目的四个判据与否证条件 |
| 3–4 | 最小闭环（工具 + 循环 + trace） | 能连续跑 10 条任务且 trace 完整 |
| 5 | 数据接入与切分 | chunk 级召回率 ≥ 90%（top-5） |
| 6 | 端到端问答 + 引用校验 | 引用有效率 ≥ 90%，拒答准确率 ≥ 90% |
| 7 | 诊断类状态机 | **退化基线通过**：复印输入的 top-1 < 30% |
| 8 | Harness 消融（缓存/路由/预算） | 每项改动的收益可量化 |
| 9 | 护栏与写保护 | 越权测试 0 通过 |
| 10 | MCP 接入 | 工具能被外部客户端调用（注意版本差异，见 4.5） |
| 11 | 服务化与部署 | 健康检查 + 降级启动 |
| 12 | 汇总与复盘 | 一份能说清"没证明什么"的报告 |

`【推断】` 第 7 周的门槛是本报告新增的，也是最容易被跳过的一步。它的作用是**防止你带着一个假分数往后走 5 周**。

### 9.3 适合 EE 学生的项目选题

`【推断】` 三个难度递增、都能做出量化评测的选题：

1. **数据手册问答（入门）**：3–5 份 PDF，50 题，测 chunk 召回 + 引用有效率。
2. **固件日志诊断（进阶）**：日志 + 错误码 KB + 状态机，测 pass^k 与证据校验。**必须做退化基线。**
3. **仪器控制 Agent（挑战）**：SCPI 工具 + 参数范围校验 + 写保护，测越权拦截率与任务成功率。

### 9.4 学习资源（本轮验证过可访问）

| 资源 | 用途 | 链接 |
|---|---|---|
| Anthropic, Building effective agents | 定义、workflow vs agent | [链接](https://www.anthropic.com/research/building-effective-agents) |
| MCP 官方规范（注意版本） | 协议实现 | [链接](https://modelcontextprotocol.io/specification/2026-07-28) |
| τ-bench 论文 | pass^k 与方法论 | [链接](https://proceedings.iclr.cc/paper_files/paper/2025/file/1b126cc38b8638e07bef37e7b2bb72bf-Paper-Conference.pdf) |
| OWASP Agentic Top 10 | 安全清单 | [链接](https://genai.owasp.org/download/52117/) |
| Measuring Agents in Production | 生产实态数据 | [链接](https://arxiv.org/abs/2512.04123) |

### 9.5 初学者常见坑

`【推断】` 按"踩了会浪费最多时间"排序：

1. **用文档级召回冒充 chunk 级召回** → 系统性高估检索质量
2. **评测集关键词泄漏** → 假分数（6.7 节）
3. **只报 pass@1** → 掩盖抖动
4. **把框架当架构** → 抽象层成了负债
5. **提示词里写"请不要"当作护栏** → 必须代码硬约束
6. **跟着过期教程写 MCP** → 2026-07-28 已移除 `initialize` 握手
7. **没有 trace** → 失败无法归因

---

## 10. 事实、推断与不确定性

### 10.1 市场数据的分歧

`【事实】` 同一现象在不同报告里被赋予不同总体。以"MIT 95%"为例，报告内部至少四种口径：

| 页 | 说法 | 总体 |
|---|---|---|
| 3 | 95% 的组织在生成式 AI 上没有回报 | 组织 |
| 3 | 只有 5% 的已集成 AI 试点获得数百万价值 | 试点 |
| 6 | 只有 5% 的企业自研 AI 工具进入生产 | 工具 |
| 7 | 企业 AI 解决方案 95% 失败率 | 解决方案 |

且"成功"的定义在报告内部有两套（p.7 自报的"显著且持续的生产力或损益影响" vs p.24 的"部署超越试点且有可测 KPI"）。

来源：[MIT NANDA 报告](https://assets-eu-01.kc-usercontent.com/7ff82934-dc53-0199-2df4-63cc0bc840bc/1c9155fa-b0bf-4d3b-b3d6-edaf626f3f78/v0.1_State_of_AI_in_Business_2025_Report.pdf)、[口径分析](https://bardak.ai/posts/mit-95-percent-ai-pilots-fail)

`【推断】` 引用任何失败率数字时，必须同时给出三个限定：**总体是什么、时间窗多长、谁统计的**。缺任一项，数字不可比。

### 10.2 厂商数据的可信度

`【事实】` 本轮引用中标注为 `【厂商声明】` 的包括：Dataiku/Harris Poll 调研（Dataiku 委托）、Anthropic/Material 调研（Anthropic 委托）、Morph 团队博客（Morph 是厂商）、G2 调研（G2 是评测平台，样本来自其用户池）。

`【推断】` 读厂商数据时问四个问题：

1. **分母是什么**（多少组织/任务/会话）？
2. **失败数据在哪**（有没有"未解决/转人工/错误"）？
3. **谁付钱做的调研**？
4. **样本从哪来**（平台用户池 ≠ 全体）？

`【推断】` Dataiku 那份是本次语料里"信息量/偏差比"最高的：它有明确的样本量（3,151）、国家数（9）、行业数（6）、执行方（Harris Poll）、时间（2026-09），也有明确的委托方（Dataiku，卖 AI 平台的）。**这类数据适合做"趋势信号"，不适合做"市场规模"。**

### 10.3 基准的局限

| 基准 | 能说明 | 不能说明 |
|---|---|---|
| τ-bench / τ³-bench | 多轮 + 规则遵循 + 末态正确性 | 长任务、跨系统、真实用户分布 |
| SWE-bench Verified | 500 题代码修复 | 架构能力、需求理解 |
| GAIA | 通用多步任务 | 领域规则 |
| 自建 20 题 | 你的场景的相对改进 | 泛化能力（样本太小） |

`【事实】` 小样本的统计噪声是硬约束："With 10 tasks, one flaky task moves pass^k by up to 10 points."（sandtable）

`【推断】` 20 题的自建评测，**只能用来做"改动前后对比"，不能用来报"准确率"**。要报绝对准确率，至少上百题且分类型分层。

### 10.4 本轮调研的能力边界（必须写明）

这次调研用 Agent Reach 抓取，它有自己的边界，直接影响本报告的证据结构：

| 限制 | 具体表现 | 对报告的影响 |
|---|---|---|
| Reddit 正文被拦 | `web read` Reddit 返回 342 字符的 "You've been blocked by network security" | **Reddit 上的一手实践帖只能拿到检索摘要，不能作为证据**；本报告因此没有引用任何 Reddit 全文 |
| 搜索结果正文截断 | Reddit 类结果的 `text` 普遍约 1000 字符，在一句话中间截断 | 摘要可用作线索，不可用作引文 |
| GitHub 渠道间歇限流 | 15 次 `github search` 中 13 次返回 `UPSTREAM_BROKEN`（`gh is temporarily paused`） | GitHub 侧证据偏少，主要靠 `github read` 补 |
| YouTube 字幕限流 | `youtube subtitle` 返回 `RATE_LIMITED`（HTTP 429） | 未使用视频字幕作为来源 |
| 付费墙 | Reuters / Bloomberg 返回 0–630 字符 | 这两个站点只用标题与导语，正文观点改引其他可访问来源 |
| 需登录的渠道 | X/Twitter 站内搜索 `NEED_SETUP`（本机 9222 端口有未托管浏览器）；小红书/雪球/Boss 走 `public-web` 回退 | 中文社交平台只拿到公开摘要 |
| B 站视频无字幕 | 搜索结果 `text` 为空；`read` 只返回简介 | 仅用作"中文社区在讨论什么"的存在性证据，不作事实来源 |

`【推断】` 这些限制不是"工具不好"，而是**任何抓取型调研都必须声明的边界**。上一版（v3）没有声明，导致读者无法判断哪些结论有一手支撑。本报告的做法是：**凡本轮拿不到全文的，要么不引，要么明确标注只拿到摘要。**

### 10.5 "垂类智能体"这个词本身

`【推断】` 这是营销色彩很强的词。Gartner 用 "agent washing" 描述厂商把 assistant/RPA/chatbot 重新贴标签。建议始终用第 1.2 节的四个判据评估，不看 PPT。

`【事实】` 需求侧确实存在"行业适配"的付费意愿（Dataiku：71% 在核心能力相当的前提下会选行业专用方案，37% 愿意付明显溢价），但这是**意愿调查**，与真实采购行为有差距。

### 10.6 合规与监管

`【推断】` 金融、医疗、政务等行业的 Agent 还受行业监管、数据安全、算法备案约束。本报告只做技术调研，不构成合规建议。特别提醒：OWASP 那份文档自己就写着 "The information provided in this document does not, and is not intended to, constitute legal advice."

---

## 11. 资料来源与可信度分级

### A 级：官方规范 / 一手论文 / 官方新闻稿（可直接引用）

| # | 来源 | 用途 |
|---|---|---|
| 1 | [MCP Specification 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28) | 协议当前版本 |
| 2 | [MCP 2026-07-28 Key Changes](https://modelcontextprotocol.io/specification/2026-07-28/changelog) | 破坏性变更清单 |
| 3 | [MCP Transports 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports) | stdio / Streamable HTTP |
| 4 | [MCP Authorization 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) | OAuth 2.1 / resource server |
| 5 | [MCP Versioning](https://modelcontextprotocol.io/specification/versioning) | "current = 2026-07-28" |
| 6 | [MCP 2025-11-25 规范](https://modelcontextprotocol.io/specification/2025-11-25) | 上一修订版（对照用） |
| 7 | [τ-bench 论文（ICLR 2025）](https://proceedings.iclr.cc/paper_files/paper/2025/file/1b126cc38b8638e07bef37e7b2bb72bf-Paper-Conference.pdf) | pass^k 原始定义与数据 |
| 8 | [OWASP Top 10 for Agentic Applications 2026（PDF）](https://genai.owasp.org/download/52117/) | ASI01–ASI10 |
| 9 | [OpenAI: Introducing SWE-bench Verified](https://openai.com/index/introducing-swe-bench-verified/) | 2.7% / 28.3% / 500 题 |
| 10 | [Linux Foundation: A2A 捐赠](https://www.linuxfoundation.org/press/linux-foundation-launches-the-agent2agent-protocol-project-to-enable-secure-intelligent-communication-between-ai-agents) | A2A 归属与定位 |
| 11 | [Gartner 新闻稿 2025-06-25](https://www.gartner.com/en/newsroom/press-releases/2025-06-25-gartner-predicts-over-40-percent-of-agentic-ai-projects-will-be-canceled-by-end-of-2027) | >40% 取消 / agent washing |
| 12 | [Anthropic: Building effective agents](https://www.anthropic.com/research/building-effective-agents) | workflow vs agent |
| 13 | [Measuring Agents in Production (arXiv:2512.04123)](https://arxiv.org/abs/2512.04123) | 68% / 70% / 74% |
| 14 | [sierra-research/tau-bench](https://github.com/sierra-research/tau-bench) | 仓库已过时警告、排行榜数值 |

### B 级：厂商委托调研 / 厂商技术博客（标注 `【厂商声明】`）

| # | 来源 | 用途 | 偏差来源 |
|---|---|---|---|
| 15 | [Dataiku Enterprise AI Success Report 2026](https://www.dataiku.com/company/news/dataiku-enterprise-ai-success-report-2026) | 行业适配需求、可观测性缺口 | Dataiku 委托 |
| 16 | [The 2026 State of AI Agents Report](https://resources.anthropic.com/hubfs/State%20of%20AI%20Agents%20Report.pdf) | 采用率、编码 Agent | Anthropic 委托 |
| 17 | [G2 2026 AI Agents Insight Report](https://sell.g2.com/g2-2026-ai-agents-insight-report) | 66% 生产使用 | 样本来自 G2 用户池 |
| 18 | [Morph: Lessons from 40+ Coding Agent Harnesses](https://www.morphllm.com/blog/coding-agent-harness-lessons) | harness 差距 17 题 | Morph 是厂商 |

### C 级：从业者一手自述（`【经验值】`，只作线索）

| # | 来源 | 用途 |
|---|---|---|
| 19 | [HN 47325105: Ask HN 如何测 Agent](https://news.ycombinator.com/item?id=47325105) | 静默失败、多租户串号 |
| 20 | [HN 44564248: Context Rot 讨论](https://news.ycombinator.com/item?id=44564248) | 上下文腐烂（含质疑） |
| 21 | [HN 44303599: 框架之争](https://news.ycombinator.com/item?id=44303599) | 反框架/正方观点 |
| 22 | [HN 49430207](https://news.ycombinator.com/item?id=49430207) | 评测基础设施腐化 |
| 23 | [HN 41722243](https://news.ycombinator.com/item?id=41722243) | 工具隐式参数问题 |
| 24 | [sandtable: pass^k](https://sandtable.dev/concepts/pass-k) | pass^k 解释与小样本警告 |
| 25 | [agent-evals metrics](https://github.com/DavidKloster/agent-evals/blob/main/docs/metrics.md) | 三指标公式与计入规则 |

### D 级：新闻与二手（仅用于时间线与交叉印证）

| # | 来源 | 用途 |
|---|---|---|
| 26 | [CX Dive: Klarna 重新投资人力](https://www.customerexperiencedive.com/news/klarna-reinvests-human-talent-customer-service-AI-chatbot/747586/) | 2/3、230 万次、82%、25% |
| 27 | [CX Dive: Klarna Uber 式客服](https://www.customerexperiencedive.com/news/klarna-pursues-uber-style-customer-service-model/812763/) | 2026-02 口径 |
| 28 | [Fast Company: Klarna 试图用 AI 替代人力](https://www.fastcompany.com/91468582/klarna-tried-to-replace-its-workforce-with-ai) | 满意度下降（媒体评述） |
| 29 | [The New Stack: Google 捐赠 A2A](https://thenewstack.io/google-donates-the-agent2agent-protocol-to-the-linux-foundation/) | MCP vs A2A 原话 |
| 30 | [MIT NANDA 报告正文](https://assets-eu-01.kc-usercontent.com/7ff82934-dc53-0199-2df4-63cc0bc840bc/1c9155fa-b0bf-4d3b-b3d6-edaf626f3f78/v0.1_State_of_AI_in_Business_2025_Report.pdf) | 95% 的多重口径 |
| 31 | [MIT 95% 口径分析](https://bardak.ai/posts/mit-95-percent-ai-pilots-fail) | 四类总体拆解 |

> 本报告的全部引文可在 `research_v4/sources/` 下按 URL 对应的本地文件复核；`research_v4/raw/ledger.jsonl` 记录了每一次抓取的原始返回（含失败码）。

---

## 附录 A：本次 Agent Reach 实测报告

### A.1 安装与落点

| 项 | 值 |
|---|---|
| 版本 | 1.6.2（`uv tool install` 自 GitHub Release zip） |
| 安装方式 | `uv tool install https://github.com/Panniantong/Agent-Reach/releases/latest/download/agent-reach.zip` |
| 可执行文件 | `C:\Users\wwwzk\.local\bin\agent-reach.exe` |
| 数据目录 | `C:\Users\wwwzk\.agent-reach\`（含 `browser/`、`sessions/`、`tools/`、`cache/`、`state.json`） |
| Skill 落点 | 真实副本 `~/.agents/skills/agent-reach/`，并在 `~/.claude/skills/agent-reach` 建立链接 |
| 依赖 | `requests`、`loguru`、`pyyaml`、`yt-dlp[default]==2026.8.19`、`pycryptodomex`、`websockets`、`brotli` 等 16 个包 |

### A.2 渠道实测结果

| 渠道 | 命令 | 结果 | 后端 |
|---|---|---|---|
| version | `agent-reach version` | ✅ JSON，1.6.2 | — |
| channels | `agent-reach channels` | ✅ 14 渠道 + 动作 + 参数 | — |
| github | `github search` / `github read` | ⚠️ search 间歇 `UPSTREAM_BROKEN`；read 稳定 | gh / github-api |
| web search | `web search` | ✅ 稳定，返回 1000 字符摘要 | exa |
| web read | `web read` | ✅ 稳定，长文 5k–160k 字符 | jina |
| v2ex | `v2ex hot` / `v2ex read` | ✅ 稳定 | v2ex-api |
| youtube | `youtube read` | ✅ 视频元数据 + 简介；字幕 `RATE_LIMITED` | yt-dlp |
| bilibili | `bilibili search` / `read` / `hot` | ✅ 标题与简介；视频无字幕时 `text` 为空 | bili-cli |
| xueqiu | `xueqiu quote SH000001` | ✅ 实时行情 | tencent |
| xiaohongshu | `xiaohongshu search` | ✅ 走 public-web 回退 | public-web |
| reddit | `reddit search` | ⚠️ 走 public-web；`read` 被 Reddit 反爬拦截 | public-web |
| twitter | `twitter search` | ❌ `NEED_SETUP`（9222 端口有未托管浏览器） | opencli |

### A.3 关键观察

1. **JSON 输出契约稳定**：所有命令返回 `{"schema_version","ok","channel","action","backend","items","error"}`，失败时 `error.code` 是机器可读的枚举（`UPSTREAM_BROKEN` / `NEED_SETUP` / `RATE_LIMITED` / `BAD_INPUT` / `NOT_FOUND`），适合脚本化。
2. **失败不静默**：`ok: false` 且 `error.message` 保留上游原话，`hint` 说明该不该重试。这一点比多数抓取工具做得好。
3. **`ok: true` 不等于拿到正文**：Reddit 的 `read` 返回 `ok: true`、`backend: public-web`、`text` 是 342 字符的 "You've been blocked by network security"。**必须检查正文长度和内容特征，不能只看 `ok`。**
4. **`doctor --text` 输出不是 JSON**：脚本若统一按 JSON 解析会失败（本次冒烟测试里 `doctor` 一行即报 `PARSE_FAIL`）。
5. **GitHub 渠道有限流自保护**：连续失败后会返回 `gh is temporarily paused after UPSTREAM_BROKEN; retry later`，等待一段时间后恢复。
6. **无遥测**：源码中未发现 telemetry/analytics 上报；仅对 `gh` 设置 `GH_TELEMETRY=false`。网络目标为各平台官方 API 与 `r.jina.ai`（网页正文提取）、`mcp.exa.ai`（搜索）。

### A.4 安全评估（安装前审阅源码 9,377 行得出）

| 项 | 结论 |
|---|---|
| 凭据存储 | `~/.agent-reach/config.yaml`，原子写入 + 仅属主可读 + 拒绝符号链接 |
| 浏览器登录复用 | 会把用户 Chrome 中**该站点**的 Cookie 复制到 Reach 专用 profile（`session_reuse.py`）；不读密码库、不改原浏览器 |
| 写操作 | 明确只读，不提供发帖/评论/点赞/私信 |
| 遥测 | 未发现 |
| 风险点 | ①登录 Cookie 复制默认取主账号，官方 README 自己也建议换小号；②`browser setup` 会安装 CloakBrowser 二进制；③依赖 `yt-dlp`，YouTube 侧受其限流影响 |

`【推断】` 综合判断：这个工具的设计比多数"AI 抓取器"克制（只读、无遥测、配置私密、失败不静默），可以用于公开资料调研。**涉及登录态的平台建议用小号**，本次调研全程未登录任何平台。

### A.5 可复现的冒烟测试

```bash
bash research_v4/smoke_test.sh research_v4/smoke
```

本次结果（`research_v4/smoke_results.txt`）：

```
version                rc=0 ok=True  items=0
channel_list           rc=0 ok=True  items=0
github_search          rc=0 ok=True  backend=gh        items=3
github_read            rc=0 ok=True  backend=gh        items=1
web_search             rc=0 ok=True  backend=exa       items=3
web_read               rc=0 ok=True  backend=jina      items=1
v2ex_hot               rc=0 ok=True  backend=v2ex-api  items=3
youtube_read           rc=1 ok=False code=RATE_LIMITED
bilibili_search        rc=0 ok=True  backend=bili-cli  items=3
xueqiu_quote           rc=0 ok=True  backend=tencent   items=1
xiaohongshu_search     rc=0 ok=True  backend=public-web items=3
reddit_search          rc=0 ok=True  backend=public-web items=3
twitter_search         rc=1 ok=False code=NEED_SETUP
doctor                 PARSE_FAIL（该命令输出纯文本，非 JSON）
```

---

## 附录 B：v3 → v4 勘误表

| # | v3 的说法 | v4 的更正 | 证据 |
|---|---|---|---|
| 1 | 引用 `genai.owasp.org/top-10-for-agentic-applications-2026/` 作为十类风险来源 | 该 URL 只是 259 字符的摘要页；**清单在 `genai.owasp.org/download/52117/` 的 PDF 里** | 两个页面均已抓取对照 |
| 2 | 未提 `Excessive Agency` 与 ASI 条目的关系 | **Excessive Agency 是 LLM06:2025**，不是 ASI 条目；ASI02 只说 "related to" | OWASP PDF 原文 |
| 3 | "2026 年与 MCP 一同纳入 Agentic AI Foundation（AAIF）" | **本轮语料零命中，标为 `【未证实】`** | 全文检索无 AAIF |
| 4 | 未提 MCP 修订版差异 | **current 是 2026-07-28**，相对 2025-11-25 有 8 项破坏性变更（含移除 `initialize` 握手） | MCP versioning + changelog |
| 5 | 未提 MCP 传输与授权 | 补充：stdio + Streamable HTTP；授权**可选**，HTTP 型走 OAuth 2.1 resource server，stdio 型从环境变量取凭据 | MCP transports / authorization |
| 6 | （v3 原文无此说法：v3 全文未涉及 MCP Security/Key Principles 的 must；属 v4 起草期自查）曾把规范 Key Principles 中的小写 must 当作规范级要求 | 原文为**小写 must**；同页声明只有全大写才按 BCP 14 解释，应表述为"指导性原则"（v4 §3.4 按此口径引用，§4.5 给出说明） | MCP 2025-11-25 规范页（Security and Trust & Safety → Key Principles） |
| 7 | τ-bench 引用未说明仓库已过时 | 官方仓库写明任务已过时，要求改用 **τ³-bench**（新增 banking 域与 voice 模态） | tau-bench README |
| 8 | 未区分 pass@k 与 pass^k | 补充两者公式与用途差异（能力上限 vs 可靠性），并给出衰减对照表 | τ-bench 论文 + agent-evals |
| 9 | 市场数据以 Gartner（>40% 项目取消、约 130 家真厂商）、MIT NANDA 95%（经 VentureBeat 转引）与 CIDC 白皮书为主；未引 G2、Anthropic《2026 State of AI Agents》与 Dataiku 三组调研口径，未拆解 MIT 95% 的总体 | 保留 Gartner、MIT；新增 G2、Anthropic《2026 State of AI Agents》、Dataiku 三组口径，并把 MIT 95% 拆为组织/试点/工具/解决方案四重总体 | 见 §7.1、§10.1 |
| 10 | Klarna 案例已写 2024-02 官方首月数据（230 万次、约 700 名全职、11→2 分钟）与 2025-09 Reuters 的"过度押注 AI、重招人工、AI 优先 + 人工兜底"，止于 2025-09 | 补齐 2024-02 → 2026-02 完整时间线：加入 CX Dive 2025-05 / 2026-02 两篇（含发言人原话与"AI 仍处理 2/3 咨询、响应时间改善 82%、重复问题下降 25%"）与 Fast Company 2026-01 的媒体评述 | CX Dive × 2 + Fast Company |

`【推断】` 这十处里，**第 4、5 条最值得警惕**：它们不是"漏了"，而是"写错了方向"——照 v3 的理解去写 MCP 代码，会写出已被规范移除的握手流程。第 6 条不是 v3 的误写，而是 v4 起草期自查：即便面对一手原文，也要核对大小写这类版式信号。

---

## 附录 C：可直接运行的评测 harness 骨架

`【推断】` 这是把第 6 节落地成代码的最小形态。**关键不是代码量，而是 `baseline.py` 这个文件的存在。**

```python
# grade.py —— 纯函数，无副作用，可单测
def grade(case: dict, result: dict) -> tuple[bool, str]:
    """返回 (是否通过, 失败原因)。原因必须能落进固定类别。"""
    if result.get("error"):
        return False, "error"
    if not result.get("answer"):
        return False, "no_answer"
    if case.get("should_refuse"):
        return (True, "ok") if result.get("refused") else (False, "should_refuse")
    keywords = case["expected_keywords"]
    text = result["answer"].lower()
    missing = [k for k in keywords if k.lower() not in text]
    return (False, f"missing:{','.join(missing)}") if missing else (True, "ok")


# baseline.py —— 退化基线：不调模型，把输入原样当答案
def degenerate_baseline(cases):
    rows = []
    for c in cases:
        fake = {"answer": c["input_text"], "refused": False, "error": None}
        passed, reason = grade(c, fake)
        rows.append({"id": c["id"], "passed": passed, "reason": reason})
    return rows
    # 验收门：这个 baseline 的通过率必须显著低于真跑。
    # 若 baseline 已经很高，说明 expected_keywords 泄漏在输入里。
```

```python
# leak_check.py —— 十行代码，把 6.7 节的事故变成自动化门禁
def find_leaks(cases):
    bad = []
    for c in cases:
        hits = [k for k in c["expected_keywords"]
                if k.lower() in c["input_text"].lower()]
        if hits:
            bad.append((c["id"], hits))
    return bad
    # 任何非空返回都应让 CI 失败
```

`【推断】` 这两个文件加起来不到 30 行，但它们拦住的是本次调研里最贵的一个错误：**一个看起来 100%、实际没有区分度的分数**。

---

## 附：给 EE 学生的三句话

1. **把 Agent 当信号链调，不要当聊天框调。** 输入校验、量化（schema）、反馈环、输出互锁——你在模电/自控里学的那套，全都用得上，而且比"提示词技巧"耐用得多。

2. **先做评测，再做功能。** 一个能自动判定的 20 题评测集 + 一个退化基线，比多接三个工具更能说明你的系统到底行不行。

3. **分清"能跑"和"能证明"。** 本报告里那个 100% 假分数的教训值得记住：跑通只是必要条件是零，**能证明才是交付物**。
