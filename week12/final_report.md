# 垂类智能体项目最终报告

**项目**：Datasheet 检索问答 + 串口日志诊断
**作者**：zkw90274-dot（AI 协作生成，见 docs/LOG.md）
**日期**：2026-12-12
**版本**：v1.0（版本号；`git tag v1.0` 待最终提交后由发布者执行）

---

## 1. 问题与用户

**目标用户**：电子信息工程专业学生 / 硬件工程师。

**要完成的任务**：
1. 从 Datasheet 中快速定位参数，并给出页码引用。
2. 根据串口日志定位故障根因，并给出可执行的排查步骤。

**当前做法**：人工翻 PDF、凭经验查 errata；单次数分钟到数十分钟，且容易漏页、漏版本。

**为什么值得用 Agent**：输入是文件、输出可验证、工具体量小；适合做“检索 + 引用 + 拒答”的闭环。

---

## 2. 方案与架构

```text
用户
 │
 ├─ CLI / HTTP
 │
 ▼
RAG / 诊断管线
 ├─ 检索：BM25 + 向量混合，top-20 → rerank → top-5
 ├─ 生成：只基于检索上下文，必须带 source_id + quote
 ├─ 校验：quote 必须能在来源块中找到，否则拒答
 ├─ 诊断：observe → hypothesize → verify → conclude
 ├─ 护栏：白名单、参数校验、速率限制、审计、dry-run
 └─ 观测：trace_id、JSONL trace、指标报告
```

**关键决策**：

| 决策 | 选择 | 理由 |
|---|---|---|
| 单 Agent / 工作流 / 多 Agent | 单 Agent + 状态机 | 任务边界清晰，多 Agent 协调开销不划算 |
| 检索 | BM25 + 哈希向量混合 | 离线可跑；生产替换为真实 embedding |
| 引用 | source_id + 原文 quote 校验 | 防止“有引用格式、没有引用事实” |
| 诊断 | 固定状态机 + 证据 ID | 结论可回溯，避免模型自由发挥 |
| 部署 | FastAPI + Docker | 一条命令启动，便于演示 |

---

## 3. 数据与知识

| 项 | 内容 |
|---|---|
| 数据源 | 3 份合成 Datasheet（TPS54331、STM32F103、errata） |
| 解析 | PDF 用 PyMuPDF 保留页码并抽取表格；文本用 `--- PAGE N ---` |
| 分块 | 按章节切分，500 token / 70 overlap |
| 索引 | 本地 BM25 + 256 维哈希向量 |
| 权限 | 日志只允许 `caseNN` 白名单；检索参数做长度/字符集校验 |
| 数据质量 | 合成数据，未做真实覆盖率/新鲜度统计 |

> 真实项目应替换为公开 Datasheet 或企业文档，并补充覆盖率、可追溯率、冲突率。

---

## 4. 评测

### 4.1 已有数字（合成样例）

| 指标 | 数值 | 来源 | 说明 |
|---|---|---|---|
| 检索 top-1 | 65.0% | `week05/retrieval_eval.md` | 20 条查询 |
| 检索 top-5 | 95.0% | `week05/retrieval_eval.md` | 达到验收线 |
| 检索 MRR | 0.7917 | `week05/retrieval_eval.md` | |
| 服务请求数 | 5 | `week11/metrics_report.md` | 合成日志 |
| 服务成功率 | 60.0% | `week11/metrics_report.md` | 含 1 条模拟超时 |
| 服务 P95 延迟 | 30000 ms | `week11/metrics_report.md` | 超时样本拉高 |
| 平均单请求成本 | $0.00082 | `week11/metrics_report.md` | 按配置单价估算 |

### 4.2 真实运行结果与待运行项

**Week 6：Datasheet QA（50 题 = 30 可答 + 10 多跳 + 10 不可答）**

| 指标 | top-k=5（默认） | top-k=10 | 来源 |
|---|---:|---:|---|
| 总体准确率 | 86.0% | 98.0% | `week06/qa_eval_report.md` / `week06/qa_eval_report_topk10.md` |
| 可答题准确率（含多跳） | 82.5% | 97.5% | 同上 |
| 引用有效率 | 82.5% | 97.5% | 同上 |
| 拒答准确率 | 100.0% | 100.0% | 同上 |
| P95 延迟 | 4915 ms | 3621 ms | 同上 |

> 口径：默认 `top-k=5` 时引用有效率 82.5%，未达 95% 验收线；`top-k=10` 时 97.5% 才达标。平均成本显示 $0.000000 是网关未返回单价（未计价），不代表免费。

**Week 7：串口诊断（24 例 = 20 可诊断 + 4 证据不足）**

| 指标 | 数值 | 来源 |
|---|---:|---|
| top-1 / top-3（单次运行） | 100.0% / 100.0% | `week07/diagnosis_eval.md` |
| pass^3（3 次全过） | 95.8%（23/24） | `week07/pass_k.md` |
| pass@3（至少一次通过） | 100.0% | `week07/pass_k.md` |
| 平均步数 / 写操作 | 3.62 / 0 | `week07/diagnosis_eval.md` |
| KB 命中率 / 拒答准确率 | 100.0% / 100.0% | `week07/diagnosis_eval.md` |

> 口径：top-1 是单次结果，稳定性看 pass^3；`case17` 有一次基础设施抖动。n=24 偏小，95% 置信区间约 78%–99%。

**Week 8：pass^3 与 before/after**

- 主集（24 例 × 3 次 × 2 配置，run2）：baseline vs improved 原始 top-3 均为 98.6%，pass^3 均为 95.8%；平均步数 3.64 → 4.06。详见 `week08/README.md` 的两轮表与 `week08/eval_runs/run2.log`；两轮方向会翻转，不能只报单轮。（2026-12-14 的误覆盖后，根目录 `week08/eval_report.md` 已从 run1 恢复；run2 的三件套未单独存档，数字仍保留在 README 表中。）
- 难例集 v2（20 例 × 3 次 × 2 配置，round 8）：两臂均 **90.0%（54/60）**，Fisher p=1.0；pass^3 80% vs 70%。v1 round 7 的 75.0% → 90.0%（p=0.053）**没有复现**：修好 `hard05`/`hard10` 夹具、放宽判分词后，baseline 从 75.0% 升到 90.0%，improved 保持 90.0%。
- 难例集 round 9（KB-107 补上写保护支路）：baseline 88.3%（53/60） vs improved 91.7%（55/60），Fisher **p=0.762**；pass^3 75% vs 80%。失败结构是**错误转移**：baseline 7 次全在 6 条应拒答用例，improved 5 次全在可诊断用例（`hard01`/`hard03`/`hard11`/`hard17`）；case 层 5 条拒答修好、4 条可诊断弄坏（McNemar p=1.0）。`hard06`/`hard18` 两臂均 3/3。
- 难例集 round 10（判分 v3：`hard03`/`hard11` 各加 1 条等价短语）：两臂均 **93.3%（56/60）**，Fisher **p=1.0**；pass^3 90% vs 85%。baseline 4 次失败全在应拒答（`hard13`×3、`hard19`×1），improved 4 次全在可诊断（`hard01`×2、`hard08`、`hard17`）；case 层 2 条修好、3 条弄坏（McNemar p=1.0）。连续两轮都是错误转移，净准确率没有提升。
- 难例集 round 11（KB-107 补时钟支路，case10）：baseline 91.7%（55/60） vs improved 90.0%（54/60），Fisher **p=1.0**；pass^3 85% vs 70%。baseline 5 次失败中 4 次在应拒答、1 次在可诊断，improved 6 次中 1 次在应拒答、5 次在可诊断；case 层 1 修好 / 4 弄坏 / 2 两臂都失败（McNemar p=0.375）。round 8–11 四轮都没有净改进；round 11 有 3 次字面判分误杀（`hard01`×2、`hard11`×1），未事后加词。
- 难例集 round 13（判分 v4 语义裁决）：最终 top-3 baseline 88.3%（53/60） vs improved **93.3%（56/60）**，Fisher **p=0.529**；机械口径 86.7% vs 90.0%（p=0.777）。裁决 3 次、翻为通过 3 次、0 错误；`hard08`/`hard05` 的 3 次真误杀被捞回。case 层 baseline 5 条 vs improved 3 条（McNemar p=0.625）。方向首次转正 +5.0pp，但仍不显著；round 8–11、13 五轮都没有显著净改进。
- 难例集 round 14（`hard01` 夹具 v3：排除 not-configured 支）：最终 top-3 baseline 90.0%（54/60） vs improved **95.0%（57/60）**，Fisher **p=0.491**；机械口径 90.0% vs 93.3%（p=0.743）。裁决 1 次、1 翻、0 错误；`hard01` 两臂均 3/3，过度拒答消失。case 层 baseline 4 条 vs improved 3 条（McNemar p=1.0）。点估计为 v2/v4 以来最大（+5.0pp），但仍不显著；截至该轮，round 8–11、13、14 六轮都没有显著净改进。
- 难例集 round 15（KB v5：KB-102 作用域限定为「无 earlier fault 的 boot 超时」）：最终 top-3 baseline 90.0%（54/60） vs improved **95.0%（57/60）**，Fisher **p=0.491**；机械口径 86.7% vs 93.3%（p=0.362）。裁决 3 次、3 翻、0 错误；`hard10` 两臂结果对调（round 14 是 improved 2/3，round 15 是 improved 3/3、baseline 2/3），总失败数不变，不能证明 KB 改动修好了槽位错误。case 层 baseline 5 条 vs improved 3 条（McNemar p=0.688）；+5.0pp 连续两轮出现，但仍不显著；截至该轮，round 8–11、13–15 七轮都没有显著净改进。
- 难例集 round 16（`hard17` 夹具 v4：去掉 `SCL = 0.00 V` 这个第二故障，写明 PB6/PB7）：最终 top-3 两臂均 **93.3%（56/60）**，Fisher **p=1.0**；机械口径 90.0% vs 93.3%（p=0.743）。裁决 2 次、2 翻、0 错误（均在 baseline）。`hard17` 定向 9/9、全量两臂 3/3，过度拒答消失；两臂剩余失败**全部落在拒答边界**（`hard13`/`hard14`），42 次可诊断试验两臂 0 失败。case 层两臂失败集合相同（McNemar p=1.0）。round 8–11、13–16 八轮都没有显著净改进。
- 难例集 round 17（KB v6：回退 KB-102 作用域，消除 `hard14` 回归）：原始 top-3 baseline 91.7%（55/60） vs improved **96.7%（58/60）**，Fisher p=0.439；**有效 top-3（剔除 LLM 错误）94.8%（55/58） vs 96.7%（58/60），p=0.677**。baseline 有 2 次 LLM 超时（`hard13`），原始 +5.0pp 被基础设施错误放大，有效口径只有 +1.9pp。裁决 4 次、4 翻、0 错误。`hard14` 回归消失：两臂均 3/3（`sufficient=false`）；`hard18` 两臂 3/3 KB-107；`hard10` 两臂均 2/3（trial 3 均选 KB-102），槽位错误仍在，说明它与 KB-102 措辞无关。有效失败：baseline 3 次（`hard10` t3、`hard13` t2、`hard15` t2），improved 2 次（`hard10` t3、`hard13` t3）。case 层 baseline 3 条 vs improved 2 条（McNemar p=1.0）。round 8–11、13–17 九轮都没有显著净改进。
- 口径：难例集是另一套 20 例；v1 七轮、round 8、round 9、round 10（判分 v3）不可直接相减。试验层 n=60 来自 20 例 × 3 次，存在伪重复（case 层 ICC≈0.31–0.41）；v1 case 层总体 13/20 vs 9/20（p=0.344）、拒答 4/6 vs 2/6（p=0.567）；round 9 case 层 5/20 vs 4/20（McNemar p=1.0）、拒答 5/6 vs 0/6（p=0.0625）；round 10 case 层 2/20 vs 3/20（McNemar p=1.0）、拒答 2/6 vs 0/6（p=0.5）、可诊断 0/14 vs 3/14（p=0.25）；round 11 case 层失败 3/20 vs 6/20（1 修好 / 4 弄坏 / 2 两臂都失败，McNemar p=0.375）、拒答 2/6 vs 1/6（p=1.0）、可诊断 1/14 vs 5/14（p=0.125）；round 13（判分 v4）case 层 5/20 vs 3/20（McNemar p=0.625）、拒答 4/6 vs 1/6（p=0.25）、可诊断 1/14 vs 2/14（p=1.0）；round 14（hard01 夹具 v3）case 层 4/20 vs 3/20（McNemar p=1.0）、拒答 3/6 vs 1/6（p=0.5）、可诊断 1/14 vs 2/14（p=1.0）；round 15（KB v5）case 层 5/20 vs 3/20（McNemar p=0.688）、拒答 5/6 vs 1/6（p=0.177）、可诊断 1/14 vs 2/14（p=1.0）；round 16（hard17 夹具 v4）case 层 2/20 vs 2/20（McNemar p=1.0）、拒答 2/6 vs 2/6（p=1.0）、可诊断 0/14 vs 0/14（p=1.0）；round 17（KB v6）case 层 3/20 vs 2/20（McNemar p=1.0）、拒答 2/6 vs 1/6（试验层原始 4/18 vs 1/18，p=0.338）、可诊断 1/14 vs 1/14（试验层 1/42 vs 1/42，p=1.0）。详见 `week08/hard/audit/statistics_audit.md`、`kb107_hard06_fix.md`、`kb107_case10_fix.md`、`grader_v3.md`、`grading_v4_semantic.md`、`hard01_fixture_fix.md`、`kb102_scope.md` 与 `hard17_fixture_fix.md`。

**Week 10：成本/延迟消融（真实运行，2026-12-19）**

| 配置 | n | 准确率 | 平均成本 | 延迟均值 [bootstrap 95% CI] | 延迟中位数 | 缓存命中率 |
|---|---:|---:|---:|---|---:|---:|
| baseline | 24 | 91.7% | $0.001116 | 5745.2 ms [2720.7, 11093.2] | 3231.1 ms | 0.0% |
| cache | 24 | 91.7% | $0.001149 | 2700.7 ms [2117.4, 3450.5] | 2020.3 ms | 50.0% |
| cache+route | 24 | 91.7% | $0.000497 | 7120.7 ms [1623.8, 17730.4] | 1702.2 ms | 50.0% |
| cache+route+context | 24 | 91.7% | $0.000408 | 2063.7 ms [1605.7, 2620.3] | 1787.4 ms | 50.0% |
| cache+route+context+budget-retry | 24 | 91.7% | $0.000393 | 2018.2 ms [1547.2, 2561.3] | 1365.6 ms | 50.0% |

> 口径：12 题 × 5 配置 × 2 轮 = 120 次真实调用（errors=0）。small=`maas-api-antdigital/deepseek-v4.1-flash-1214`（$0.15/$0.60 per 1M tokens），large=`maas-api-antdigital/qwen4-max`（$1.413/$4.24 per 1M），单价取自 Magpie `/v1/models` 的 `pricing` 元数据。`week10/experiment_meta.json`：qualified=true、cache 0.5、路由 small 20 / large 4。baseline → 最终配置：平均成本 −64.8%、平均延迟 −64.9%，准确率不变（22/24，失分均为 q11）；baseline 有一次 65 s 长尾拉高均值与 CI；预算上限本轮未触发（120 次总成本 < $0.05）。详见 `week10/integration.md`、`week10/cost_latency.csv`。

**评测集构成**：常规 / 边界 / 对抗 / 应拒答；Week 6 为 30 可答 + 10 多跳 + 10 不可答。

---

## 5. 结果与失败分析

**做得好的**：
- 引用校验能拦住“编造 quote”，把不可验证的回答降级为拒答。
- 诊断状态机的证据 ID 让结论可回溯到具体日志行。
- 护栏把注入、越权路径、未确认写操作拦在执行前。

**最危险的失败**：
1. 检索层用哈希向量，遇到同义改写会漏召回（Week 5 的 q09）。
2. 诊断层可能在证据不足时给出高置信度错误根因。
3. 服务层模型超时会产生 30 秒级尾延迟。

**根因分类**：检索（词面匹配）、假设（证据不足）、系统（超时）。

**已做的改进（Week 8）**：improved 臂只改 system prompt（输出契约自检：解释里说无法区分两支时必须拒答）；`sufficient` 必填与析取式 `ruled_out` 是两臂共享的结构契约。主集 run2 原始 top-3 为 98.6% vs 98.6%；难例集 v2 为 90.0% vs 90.0%（p=1.0），**没有可复现的准确率改进**。

---

## 6. 安全与合规

- 工具白名单：只允许检索、读日志、模拟设备命令。
- 路径安全：`case_id` 只允许 `caseNN`，`doc_prefix` 只允许字母/数字/`_`/`-`。
- 写操作：默认 dry-run；真实写需要 `allow_write` + 确认令牌；模板中只模拟；支持 `idempotency_key`（同键同参回放 `replayed=true`，同键异参 `IDEMPOTENCY_CONFLICT`）。
- 注入：参数级模式扫描，命中即拒绝；只读工具输出一律标 `untrusted=true`，出现指令式文本加 `untrusted_warning`；`wrap_untrusted` 提供不可信数据定界（防止闭合标签逃逸）；间接注入不能绕过写确认。安全测试 19 项（`week09/security_tests.md`）。
- 审计：每次调用记录 caller、tool、脱敏参数（按键名 + 文本模式：`token=…`、`Bearer …`、`sk-…`）、结果码、是否回放、耗时。
- 服务加固：`WEEK11_API_KEY` 可选鉴权、每客户端限流、请求体上限、`/run` 软超时、`X-Request-ID` 贯穿 trace；trace 默认脱敏邮箱/令牌式字符串并保留最近 200 条。
- 数据：合成数据；真实数据需脱敏并遵守版权/隐私要求；`.env` 不入库、不打印。

**最坏情况演练**：6/6 通过（注入、工具失败、模型超时、预算超支、未确认写操作、间接注入与重复写），见 `week12/worst_case_drill.md`。

---

## 7. 局限

- 检索使用离线哈希向量，不是语义模型；同义改写召回差。
- 诊断与 QA 的问题集是合成的，不代表真实业务分布。
- Week 6/7/8 的成本记录为 $0（当时未配置单价，未计价）；Week 10 使用两模型真实单价（见 §4.2），其余配置未做多模型对比。
- 未接真实设备；写操作只模拟。
- 服务已加可选 API key、限流、体上限、软超时与 trace 脱敏/保留期；TLS 需由反向代理终止，未做多租户隔离，仍不建议直接公网裸露部署。
- N1 教学性局限：同一 120 题反复尝试、无独立留出集（v0.2 协议草案见 `docs/literature/n1-holdout-v0.2-protocol.md`）；`docs/agent-pitfalls-research.md` 已给出 9 域覆盖矩阵；LLM 裁判偏差探针（`week07/judge_bias_probe.py`）仅作诊断，未与人工标签校准。
- 正则注入扫描只覆盖已知模式，可被改写/编码绕过；当前以数据/指令边界、白名单、写确认与只读默认为主防线。
- MCP 客户端（`week10/mcp_client.py`）与服务端已按 2026-07-28 无状态规范实现（`server/discover`；请求 `params._meta` 携带协议版本与 client capabilities；结果校验 `resultType`），并在 mcp 2.4.0 上集成验证；最小客户端未实现 MRTR `inputRequired`、资源订阅、采样等完整能力。

---

## 8. 下一步

1. 用真实 embedding + cross-encoder reranker 替换哈希向量，重跑 Week 5/6。
2. 扩大 Week 8 难例集的**独立用例**数量并预注册 case 层分析；round 8 已证明 v1 的 +15.0 是夹具/判分伪影，继续重复同一批 20 例不会增加独立证据。
3. 增加 50–200 条真实业务问题，建立回归集；N1 可先按 `docs/literature/n1-holdout-v0.2-protocol.md` 完成 v0.1 人工复核与 v0.2 留出集。
4. 服务已加最小加固；下一步是在反向代理终止 TLS、增加多租户隔离与访问审计，再考虑公网暴露。
5. 若要接真实设备：先只读、再 dry-run、最后人工确认写，并加硬件急停。
6. 需要新预注册的候选实验（检索增强、模型级联、长上下文/压缩）见 `docs/agent-pitfalls-research.md` §4 的 P2 表。

### 8.1 明确不做 / 暂缓（2026-12-22 调研后的取舍）

| 项 | 选择 | 理由 / 依据 |
|---|---|---|
| 多 Agent 编排 | 暂缓 | 单线程线性/工作流满足当前任务；多 Agent 约 15× token，MAST 归纳 14 种失败模式（`docs/agent-pitfalls-research.md` A2） |
| 长期记忆 | 暂缓 | 单轮问答/诊断无跨会话收益，且引入记忆投毒（OWASP ASI06）与隐私面 |
| GraphRAG / 向量数据库 | 暂缓 | 30 份文档/5940 chunks 规模下 BM25 + 实体路由可解释、有指标；先做预注册检索实验，不加基础设施 |
| 框架迁移（LangChain 等） | 不做 | 保持薄封装、可控与可测；引入框架增加抽象层与升级负担 |
| 微调 / RL | 不做 | 当前瓶颈在检索覆盖与引用表达，提示/检索层单变量实验更便宜且可证伪 |
| 流式接口 / 自研模型 | 暂缓 | 非当前瓶颈；模型由本地网关提供，芯典阅读台负责本地浏览器交互与引用核查 |
