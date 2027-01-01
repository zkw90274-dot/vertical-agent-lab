# 学习日志（重建版）

> **重建日志 · AI 协作生成**：本文件于 2026-12-19 重建，如实记录仓库中已有产物。现有产物由 AI 协作批量生成于 **2026-12-12～2026-12-16（约 4.3 天）**，**未记录个人学习工时**，不能当作 12 周个人投入的证明。
> **规则**：只记事实和数字；失败写清楚；下周只定一个改进点。时间栏统一写“未记录”（不伪造工时）。
> **状态口径**：`可运行代码`＝代码与离线测试存在；`sample`＝在合成样例数据上本地运行；`真实运行`＝经本地网关调用模型留下的产物；`pending`＝尚未真实运行。

---

## Week 0

### 本周目标
- 环境、仓库、选题

### 实际完成
- 搭建仓库脚手架：`docs/PLAN.md`、`docs/LOG.md`、`docs/REPORT.md`、`.env.example`、`.gitignore`、`scripts/check_env.py`
- 文档：`docs/PLAN.md` 为 12 周操作口径；`docs/REPORT.md` 为调研报告 v4（2026-12-12 重新取证版）

### 评测/测试结果
- 无评测数字

### 卡点与未完成
- 真实 API 调用的结果未单独存档（作者署名 U3 已确定：`zkw90274-dot`，AI 协作生成）

### 下周只改一件事
- 先跑通一次 API 调用并记录

### 时间花费
- 未记录

**状态**：文档与脚手架就绪（`docs/PLAN.md`、`docs/REPORT.md`、`scripts/check_env.py`）

---

## Week 1

### 本周目标
- Python + API + CLI 聊天机器人

### 实际完成
- `week01/chat.py`：单轮/交互多轮、历史裁剪、401/429/超时映射、JSONL 调用日志
- `tests/test_week01_chat.py`：11 条离线测试

### 评测/测试结果
- 离线测试通过；无真实 API 运行产物

### 卡点与未完成
- 真实 API 调用结果未提交存档

### 下周只改一件事
- 用真实调用验证错误映射

### 时间花费
- 未记录

**状态**：可运行代码 + 离线测试（无真实 API 运行记录）

---

## Week 2

### 本周目标
- 结构化输出 + 成本意识

### 实际完成
- `week02/structured.py`：`extract_spec` / `classify_question`、JSON 解析、schema 校验、失败重试、CSV 成本日志
- `tests/test_week02_structured.py`：15 条离线测试

### 评测/测试结果
- 离线测试通过；无 20 样本真实 JSON 成功率报告

### 卡点与未完成
- 清单约定的 `extract.py` / `classify.py` 合并在 `structured.py`；未产出真实 `cost_log.csv`

### 下周只改一件事
- 记录一次真实调用的 token 与成本

### 时间花费
- 未记录

**状态**：可运行代码 + 离线测试（无真实 API 运行记录）

---

## Week 3

### 本周目标
- 工具调用 + ReAct 循环

### 实际完成
- `week03/agent.py`、`week03/tools.py`：计算器/时间/文件搜索（沙箱）、最大步数、工具错误回填、JSONL trace
- `week03/trace_sample.jsonl`：合成运行示例
- `tests/test_week03_agent.py`：20 条离线测试

### 评测/测试结果
- 离线测试通过；trace 为合成样例

### 卡点与未完成
- 无真实模型工具调用运行产物

### 下周只改一件事
- 把 trace 接入评测 harness

### 时间花费
- 未记录

**状态**：可运行代码 + 离线测试（trace 为 sample）

---

## Week 4

### 本周目标
- 评测 harness + pass^k

### 实际完成
- `week04/eval.py`：规则评分、`pass@k` / `pass^k`、失败分类、Markdown 报告、baseline 对比
- `week04/tasks.jsonl`、`week04/sandbox/`
- `tests/test_week04_eval.py`：18 条离线测试

### 评测/测试结果
- 离线测试通过；无真实 `eval_report.md` 产物入库

### 卡点与未完成
- 未跑 20 条任务的真实 pass^5 报告

### 下周只改一件事
- 用真实评测集产出 baseline

### 时间花费
- 未记录

**状态**：可运行代码 + 离线测试（无真实评测报告产物）

---

## Week 5

### 本周目标
- Datasheet 解析与索引

### 实际完成
- `week05/rag.py`、`ingest.py`、`retrieval.py`、`eval_retrieval.py`
- `week05/sample_docs/`（3 份合成 Datasheet）、`retrieval_queries.jsonl`（20 条查询）
- `week05/retrieval_eval.md`、`week05/index/`

### 评测/测试结果
- 20 条查询：top-1 65.0%、top-5 95.0%、MRR 0.7917（合成样例，离线哈希向量；无 LLM）
- `tests/test_week05_rag.py`：14 条离线测试

### 卡点与未完成
- 合成数据 + 哈希向量，不代表真实文档分布（`q09` 同义改写漏召回）

### 下周只改一件事
- 在检索结果上加引用校验

### 时间花费
- 未记录

**状态**：sample（合成样例本地运行）

---

## Week 6

### 本周目标
- 带引用回答 + 拒答 + 评测

### 实际完成
- `week06/ask.py`、`eval_qa.py`、`qa_questions.jsonl`（50 题 = 30 可答 + 10 多跳 + 10 不可答）
- `week06/qa_eval_report.md`（top-k=5）、`week06/qa_eval_report_topk10.md`（top-k=10）
- `week06/preflight.py` / `preflight.md`

### 评测/测试结果
- 真实运行（本地网关，50 题 × 2 配置）：
  - top-k=5（默认）：总体准确率 86.0%，可答题准确率 82.5%，引用有效率 **82.5%（未达 95% 验收线）**，拒答准确率 100.0%，P95 4915 ms
  - top-k=10：总体准确率 98.0%，可答题准确率 97.5%，引用有效率 **97.5%**，拒答准确率 100.0%，P95 3621 ms
- 成本显示 $0.000000 是网关未返回单价（未计价），不是免费
- 离线测试：`tests/test_week06_qa.py`（18）+ `tests/test_week06_preflight.py`（6）

### 卡点与未完成
- 默认 `top-k=5` 未达 95% 验收线（事实保留，不改分、不降线）
- 合成问题集与合成文档

### 下周只改一件事
- 做退化基线，防止「抄日志」拿高分

### 时间花费
- 未记录

**状态**：真实运行（默认配置未达标）

---

## Week 7

### 本周目标
- 串口诊断 + 状态机 + HITL

### 实际完成
- `week07/diagnose.py`、`tools.py`、`state_machine.md`
- `week07/cases.jsonl`（24 条 = 20 可诊断 + 4 证据不足）、`week07/logs/`、`knowledge.jsonl`
- `week07/diagnosis_eval.md`、`week07/pass_k.md`、`week07/baseline_report.md`
- `week07/preflight.py` / `preflight.md`

### 评测/测试结果
- 真实运行（24 例）：top-1 / top-3 单次 100.0% / 100.0%；pass^3 95.8%（23/24）；pass@3 100.0%；平均步数 3.62；写操作 0；KB 命中率 100.0%；拒答准确率 100.0%
- 退化基线（复印日志）top-1 = 0.0%（`week07/baseline_report.md`）
- 口径提示：`logs/week07_eval.log` 是重建前 20 例评测集的历史日志，不代表当前 24 例口径

### 卡点与未完成
- n=24 偏小；`case17` 有一次基础设施抖动

### 下周只改一件事
- 用两轮重复消融判断 prompt 改进是否稳定

### 时间花费
- 未记录

**状态**：真实运行

---

## Week 8

### 本周目标
- 诊断评测 + 失败分析 + 一次改进

### 实际完成
- 主集：`week08/experiment.py`、两轮 24 例 × 3 次 × 2 配置（run1、run2），原始日志在 `week08/eval_runs/`；`week08/eval_report.md` 为 run1（run2 报告在 2026-12-14 误覆盖中丢失，`run2.log` 仍在）
- 难例集：`week08/hard_cases.jsonl`（20 例 = 14 可诊断 + 6 应拒答）；v1 round 1–7，v2 round 8–11、13–17（round 12 作废）；存档在 `week08/hard/archive/`
- `week08/README.md`、`week08/failure_analysis.md`、`week08/before_after.csv`

### 评测/测试结果
- 主集两轮：run1 top-3 95.8% → 98.6%、pass^3 87.5% → 95.8%、步数 3.49 → 4.07；run2 top-3 98.6% / 98.6%、pass^3 95.8% / 95.8%、步数 3.64 → 4.06
- 有效样本（剔除 LLM 错误）：baseline 失败 2/142，improved 0/142，Fisher p ≈ 0.50 — **准确率差异不显著**；唯一稳定效应是步数 **+14.0%**（两轮合计 7.13 → 8.13）
- 难例集 round 17：原始 91.7% vs 96.7%（p=0.439）、有效 94.8% vs 96.7%（p=0.677）；round 8–11、13–17 九轮均无显著净改进
- round 11 复算（`week08/hard/archive/round11_kb107_clock/trials.csv`）：case 层 baseline 失败 3/20、improved 失败 6/20；1 修好 / 4 弄坏 / 2 两臂都失败，McNemar p=0.375

### 卡点与未完成
- **未证明改进有效**：准确率差异不显著，步数 +14%
- 合成日志、单一模型；样本量小

### 下周只改一件事
- 把护栏从提示移到代码硬约束

### 时间花费
- 未记录

**状态**：真实运行（结论：未证明改进有效）

---

## Week 9

### 本周目标
- MCP + 安全护栏

### 实际完成
- `week09/guardrails.py`、`security_tests.py` / `security_tests.md`、`audit.log`
- `week09/mcp_server/server.py`（基于 MCP SDK；兼容 1.x `FastMCP` / 2.x `MCPServer`）

### 评测/测试结果
- 安全测试 13/13 PASS（`python week09/security_tests.py`）
- MCP server 在 MCP SDK 2.2.0 上验证 `initialize` / `tools/list` / `tools/call`

### 卡点与未完成
- 协议迁移：2026-12-20 已按 2026-07-28 无状态规范实现（`server/discover` + `params._meta` + `resultType`）；旧 2024-11-05 `initialize` 握手不再使用

### 下周只改一件事
- 用数据证明成本/延迟优化是否成立

### 时间花费
- 未记录

**状态**：可运行代码 + 离线真实执行（安全测试 13/13）

---

## Week 10

### 本周目标
- 集成 + 成本/延迟优化

### 实际完成
- 设计文档 `week10/integration.md`；`week10/experiment.py`、`pipeline.py`、`questions.jsonl`、`mcp_client.py`、`preflight.py`
- 2026-12-19 真实运行完成（Magpie 网关 · 蚂蚁数科模型：small=`deepseek-v4.1-flash-1214`，large=`qwen4-max`；per-model 真实单价）；`week10/cost_latency.csv`（24 行）、`experiment_meta.json`（qualified=true）、`integration.md`（真实结果）
- 2026-12-20 `mcp_client.py` 迁移至 2026-07-28 无状态协议（`server/discover` + `_meta`）

### 评测/测试结果
- 5 个配置准确率均 91.7%（22/24）；平均成本 $0.001116 → $0.000393（−64.8%）；延迟均值 5745.2 → 2018.2 ms（−64.9%）；cache 命中 0.5；路由 small 20 / large 4
- `eval_summary.md` 中 Week 10 为 ready；pytest 全绿

### 卡点与未完成
- 预算上限未在真实运行中触发（120 次总成本 < $0.05；逻辑由 preflight 离线测试覆盖）
- baseline 一次 65 s 长尾拉高均值与 CI；q11 两轮均失分（见 `week10/integration.md`）

### 下周只改一件事
- 无（已完成）

### 时间花费
- 未记录

**状态**：真实运行完成（qualified=true，Week 10 ready）

---

## Week 11

### 本周目标
- 部署 + 可观测性

### 实际完成
- `week11/app.py`、`service.py`、`metrics_report.py` / `metrics_report.md`、`runbook.md`、`sample_service.log`
- `Dockerfile`、`docker-compose.yml`（仓库根）、`week11/preflight.py` / `preflight.md`
- `tests/test_week11_service.py`（10 条）、`tests/test_week11_preflight.py`（18 条）

### 评测/测试结果
- 指标报告基于合成样例日志（`sample_service.log`），不是真实服务流量
- `metrics_report.md` 已生成
- 2026-12-19 `.venv`（Python 3.11）中 `tests/test_week11_service.py` 10 项通过（TestClient）
- 2026-12-20 Docker Desktop 实测：compose build、`/health`、`/run`（经 host.docker.internal 真调模型）、`/trace`、`/metrics`、restart、镜像 tag 回滚、日志卷；镜像内无 .env / pdf（见 `docs/VERIFICATION.md` §8）

### 卡点与未完成
- 服务未做鉴权/TLS/多租户；未做公网或集群部署
- 宿主 8000 被 `iphlpsvc` 占用，实测用 8010（见 runbook §11）

### 下周只改一件事
- 无（已完成）

### 时间花费
- 未记录

**状态**：可运行代码 + sample 指标 + Docker 实测通过

---

## Week 12

### 本周目标
- 最终评测 + 作品集

### 实际完成
- `week12/final_report.md`（2 页最终报告，含 Week 6/7/8 与 Week 10 真实数字；作者按 U3 如实署名为 `zkw90274-dot（AI 协作生成）`）
- `week12/eval_summary.py` / `eval_summary.md` / `eval_table.csv`（Week 10 ready，pending 清零）
- `week10` 真实运行（2026-12-19，Magpie 网关 · 蚂蚁数科模型）：12 题 × 5 配置 × 2 轮 = 120 次；`week10/integration.md`、`cost_latency.csv`、`experiment_meta.json`
- `week12/worst_case_drill.py` / `worst_case_drill.md`（5/5 通过）
- `week12/preflight.py` / `preflight.md`（8/8 通过）、`week12/交付检查清单.md`
- 审计记录：`week12/audit/pending_audit.md`、`statistics_audit.md`、`doc_fix_report.md`

### 评测/测试结果
- 最坏情况演练 5/5：提示注入、工具失败、模型超时、预算超支、未确认写操作
- 全量 pytest 通过（0 failed / 0 error；`fastapi` 未安装时 1 skipped，条数以实际输出为准）
- `eval_summary.md`：pending 清零（Week 10 为 ready）
- Week 10：5 配置准确率均 91.7%；平均成本 $0.001116 → $0.000393（−64.8%），延迟均值 5745.2 → 2018.2 ms（−64.9%）；cache 命中 0.5；路由 small 20 / large 4（见 `week10/integration.md`）

### 卡点与未完成
- Demo 录屏按用户决定不做（2026-12-20）
- 后续（2026-12-20）：Docker 实测、N1 真实手册 QA、MCP 2026-07-28 迁移、展示页与公开仓库均已完成（见 `docs/VERIFICATION.md` §8–§10）

### 下周只改一件事
- 无

### 时间花费
- 未记录

**状态**：已交付（Week 10/11 Docker/N1 均完成；`v1.0`、`v1.1` tag 已打；仓库公开 + GitHub Pages）

---

## 追加记录：R9 N1 文献定向调研 + H1/H2/H3 预注册实验（2026-12-20，AI 协作）

> 逐周记录之外的单次工作追加；AI 协作，时间花费未记录（非个人工时）。

### 实际完成
- 文献定向调研：12 篇论文经检索核实（arXiv/DOI/ACL 链接可访问，与 `docs/REPORT.md` 现有引用无重叠）→ `docs/literature/n1-retrieval-notes.md`
- 预注册：H1（文档级配额 top-5）/ H2（`locate_quote` Unicode 兼容归一）→ `docs/literature/n1-preregistration.md`；H1 门禁失败后由文献会话撰写 H3（型号实体路由检索）→ `docs/literature/n1-preregistration-h3.md`
- 代码：`real_datasheet_qa/common.py`（H2）+ `tests/test_locate_quote.py`（7 项）；`real_datasheet_qa/retriever.py`（H3）+ `tests/test_retriever_routing.py`（12 项）
- 实验产物：`real_datasheet_qa/experiments/h1_quota/`、`h2_unicode/`、`h3_entity_routing/`

### 评测/测试结果
- H1：零成本门禁失败（`multi_hop full_hit@5` 0.050 < 0.20；simple 0.680；table_timing 0.750），未调用 LLM，代码已回退
- H2：按预注册阈值通过——43/90（47.8%）、过度拒答 38/90（42.2%）、引用有效率 64/65（98.5%）、不可答拒答 30/30、成本 $0.0565、墙钟约 311.6 s。q082 不再因 Ω 被拒但缺英文关键词（`kw_ok=false`）未转正确；+1 来自 q039（temperature=0 模型波动）
- H3：门禁通过并复现预注册前只读模拟（`multi_hop full_hit@5` 0.400、simple 0.880、table_timing 0.900；检索延迟 1.677 ms）；全量 120 题有效运行，准确率 53/90（58.9%）、过度拒答 17/90（18.9%）、不可答拒答 30/30、引用有效率 95/96（98.96%）、full_hit@5 0.778；分类型 simple 37/50、multi_hop 2/20、table_timing 14/20。按预注册判定：主指标 1 达标、主指标 2（multi_hop ≥ 5/20）未达标（2/20）、四项护栏全部达标 → **未通过（部分达成）**
- 测试：`python -m pytest -q`（系统 Python 3.14）→ 419 通过 / 1 跳过；`.venv/Scripts/python.exe -m pytest -q`（Python 3.11，含 fastapi）→ 420 通过；共收集 420 条，skip 为 `tests/test_week11_service.py` 缺 fastapi 的既有用例（当轮快照；后续新增测试后当前计数以 README 为准）
- `python scripts/verify_docs_consistency.py` → 14/14 PASS

### 卡点与未完成
- H3 multi_hop 仅 2/20：证据补齐未充分转化为正确回答（关键词字面、只答一跳、严格拒答）
- 同一 120 题上先后尝试 H1/H2/H3，为探索性分析；multi_hop 仅 n=20，不外推；H3 检索门禁非盲测（已在预注册 §0 披露）
- 用户决定保留 H2+H3 代码改动；基线产物不覆盖

### 时间花费
- 未记录

**结论**：已完成并同步文档（见 `docs/VERIFICATION.md` §12）

---

## 追加记录：R10 GitHub/论文缺口检索 + H4/H5/H6 预注册实验（2026-12-20，AI 协作）

> 逐周记录之外的单次工作追加；AI 协作，时间花费未记录（非个人工时）。

### 实际完成
- 缺口检索：GitHub 项目 10 个经 API 核实（IRCoT、Self-Ask、LlamaIndex、RAG_Techniques、RAGAS、DeepEval、Instructor、json_repair、ALCE、Self-RAG；另排除 Haystack/RAGFlow）+ 论文 10 篇经 arXiv/ACL 核实（Least-to-Most、Decomposed Prompting、Adaptive-RAG、Self-RAG、CoRAG、Query2Doc、ALCE、Attributed QA、CoVe、Plan-and-Solve）→ `docs/literature/n1-gap-research.md`（含 H4/H5 草案）
- 预注册：H4（multi_hop 按文档子查询检索）→ `docs/literature/n1-preregistration-h4.md`；H5（有依据的答案格式）→ `docs/literature/n1-preregistration-h5.md`；H6（`max_tokens` 3000→4096）→ `docs/literature/n1-preregistration-h6.md`
- 代码：H5 提示词（`ask.py::build_messages` 追加第 5–9 条）+ H6 两处 `max_tokens=4096` 默认值保留在工作区（`ask.py` sha256 `0805a8d0…`）；H4 门禁未过后 `ask.py`/`retriever.py` 已恢复；H2/H3 未改
- 实验产物：`real_datasheet_qa/experiments/h4_subquery/`、`h5_grounded_format/`、`h6_max_tokens/`

### 评测/测试结果
- H4 门禁未过：20 道 multi_hop、20 次拆解 LLM（成本 $0.003223、墙钟 37.3 s、平均拆解延迟 1832.5 ms）；拆解回退 1/20、`full_hit@5` 11/20 < 12、gold-quote 2/2 9/20 < 11、原 `full_hit@5=1` 的 8 题跌回 1 题（q061）、非 multi 100/100 与 H3/H5 一致；按协议未跑全量、未调参
- H5 全量 120 题：准确率 58/90（64.4%）、12 道目标题转对 6/12、过度拒答 17/90、不可答拒答 30/30、引用 91/92（98.91%，被拒 1 条 q063 S1）；解析失败 1（q060）+ 模型调用失败 4（q053/q059/q065/q085）= 5/120 > 3/120 护栏未过 → 预注册判定 **未通过（部分通过）**；用户决定保留
- H6 全量 120 题（120/120，退出码 0，墙钟 414.0 s，成本 $0.06588）：准确率 62/90（68.9%）、解析失败+模型调用失败 1/120（仅 q085）、不可答拒答 30/30、simple 43/50、multi_hop 4/20、table_timing 15/20；过度拒答 19/90 > 17 与引用有效 93/95（97.89%，被拒 2 条：q054 S2、q063 S1）两护栏未过 → 预注册判定 **未通过（部分通过）**；用户决定保留
- 累计（同一 120 题，探索性）：原始基线 42/90（46.7%）→ H2 43/90 → H3 53/90（58.9%）→ H5 58/90（64.4%）→ H6 62/90（68.9%）
- 测试：`python -m pytest -q`（系统 Python 3.14）→ 419 通过 / 1 跳过；`.venv/Scripts/python.exe -m pytest -q`（Python 3.11，含 fastapi）→ 420 通过；共收集 420 条，skip 为 `tests/test_week11_service.py` 缺 fastapi 的既有用例（当轮快照；后续新增测试后当前计数以 README 为准）
- `python scripts/verify_docs_consistency.py` → 14/14 PASS

### 卡点与未完成
- multi_hop 仍弱：4/20（20.0%），过度拒答 11/20；H4 子查询方案未达门禁（`full_hit@5` 11/20 < 12）
- H6 较 H5：过度拒答 17→19/90、引用有效率 98.91%→97.89%（被拒 1→2 条）略退；解析失败+模型调用失败 5→1
- 同一 120 题上多次尝试（H1/H2/H3/H4 门禁/H5/H6），为探索性分析；multi_hop 仅 n=20，不外推
- 用户决定保留 H5 提示词与 H6 `max_tokens=4096`；基线产物不覆盖

### 时间花费
- 未记录

**结论**：已完成并同步文档（见 `docs/VERIFICATION.md` §13）

---

## 追加记录：R11 Tern 交互控制台（2026-12-20，AI 协作）

> 逐周记录之外的单次工作追加；AI 协作，时间花费未记录（非个人工时）。

### 实际完成
- 方案评审：调研 `stencil-hq/tern`（MIT，Rust，v1.0.0）与 `tern-sdk` 0.2.0（PyPI，Python ≥3.11，纯标准库），对比 TSP 交互屏 / ACP 聊天壳 / 浏览器块三条路径；经用户确认采用方案 A 并允许在本机安装 Tern
- 本机安装 Tern 1.0.0（官方 PowerShell 安装脚本，签名校验通过，per-user 安装到 `%LOCALAPPDATA%\Programs\Tern`）
- 代码：新增 `real_datasheet_qa/tern_app.py`（Tern Surface Protocol 屏幕应用：问答页 + 评测概览页 + 纯文本回退 `--eval` / `--question`；复用 `ask.answer_question` 与已提交的 `eval_summary.json`，不改检索/提示词/评分默认值；Windows 控制台代码页切 65001 并在退出时恢复）
- 测试：新增 `tests/test_tern_app.py`（23 项离线测试：摘要/示例加载、草稿编辑、键位、工作线程、四态视图与 reconcile；未装 `tern-sdk` 时整体 skip）
- 依赖：新增 `requirements-ui.txt`（`tern-sdk==0.2.0`）并纳入 `requirements-all.txt`，`uv pip compile` 重锁 `requirements.lock`（61 个包，仅新增 tern-sdk 4 行）

### 评测/测试结果
- Tern 1.0.0 headless `tern shot` 实测（正式 `tern_app.py` 在 Tern 真实渲染管线内）：空闲页、真实问答（TP4056，“已回答”+通过校验引用+检索 top-5+四步轨迹）、拒答（NE555，“拒答”+缺少证据）、调用失败（`--index` 不存在：错误卡+重试）、评测概览（分题型表+H1–H6 历程）五态截图均正常；`--question` 纯文本两问（可答/拒答）与 `--eval` 输出正常
- 发现并修复 Windows 编码坑：Tern 伪终端按控制台输出代码页（中文 Windows 默认 cp936）解码程序写出的 UTF-8 字节，含中文的 TSP 帧被解坏（Tern 报 `malformed f body: expected ... column N`）；改为连接前 `SetConsoleOutputCP(65001)` / `SetConsoleCP(65001)` 并在退出时恢复后渲染正常（最小 hello 对照 + 正式应用均验证）
- 测试：`python -m pytest -q`（系统 Python 3.14，未装 fastapi / tern-sdk）→ 419 通过 / 24 跳过；`.venv/Scripts/python.exe -m pytest -q`（Python 3.11，含 fastapi 与 tern-sdk）→ 443 通过；全新 3.11 venv 从 `requirements.lock` 安装后 443 通过；共收集 443 条（当轮快照；后续计数以 README 为准）
- 用户实机反馈后补修（同一轮）：通过 Tern 守护进程控制通道检查用户打开的窗口——进程存活、`capture --surfaces` 能看到已渲染回答、`Tab` 切视图与注入文本/按键提交新问题均正常（0.6 s 出现加载态、约 6 s 后出新答案），确认主循环未卡死；针对可能的卡顿观感补了三处：每次渲染后显式保持输入框焦点（点击示例行/结果返回后不再依赖 FocusEvent 才恢复焦点）、加载态显示“已等待 N s”并每 0.5 s 刷新、主内容放入可滚动容器（620 px 短窗口滚轮可看到完整 trace）；新增 1 项测试（共 23 项）
- `python scripts/verify_docs_consistency.py` → 14/14 PASS

### 卡点与未完成
- Tern 是本地桌面壳（2026-12 公开、v1.0.0、52 open issues），GitHub Pages 访客不可见；公开展示仍靠 `docs/showcase/index.html`
- 仅显示层集成，不在 120 题评测口径内；默认流程指标不变（H6：62/90，68.9%）
- 仅用 headless `tern shot` 实测，未做交互式桌面窗口人工走查；Tern 协议仍在快速演进，保留纯文本回退
- 改动在工作区，尚未提交（等待用户确认）

### 时间花费
- 未记录

**结论**：方案 A 已完成并实测（见 `docs/VERIFICATION.md` §14）

---

## 追加记录：R12 Agent 常见坑与优化手法深度调研（2026-12-22，AI 协作）

> 逐周记录之外的单次工作追加；AI 协作，时间花费未记录（非个人工时）。

### 实际完成
- 多源检索与核实：官方指南/文档（Anthropic、OpenAI、OWASP、MCP、OpenTelemetry、Google SRE 等）、工程博客（AWS、Stripe、Fowler、Cognition、Chroma、Invariant Labs、Hamel Husain 等）、论文（arXiv API 按 ID 核实，含 2026 年 1–12 月 9 篇）、GitHub 仓库（API 核实 star/license/最近推送）。
- 产出 `docs/agent-pitfalls-research.md`：9 个域 58 条“坑/症状 → 优化手法 → 来源 → 本项目现状”清单、覆盖统计（已覆盖 16 / 部分 34 / 缺口 5 / 暂缓 3）、P0/P1/P2 补强路线与“明确不做”清单、68 条来源（S1–S68，核实日期 2026-12-22）。
- 主要结论：项目在评测纪律、引用校验、数据合规、安全底线与可复现工程上已强于常见练手项目；最薄弱的是运行时韧性（重试/退避/熔断/幂等）、上下文工程、服务层鉴权/限流/TLS、间接提示注入与 MCP 工具元数据完整性；`docs/architecture.md` 仍为空白模板。
- 本轮仅新增调研文档与索引同步，未改代码、题库、评分或实验产物。

### 卡点与未完成
- P0/P1/P2 补强项尚未执行（等待用户确认范围）；P2 需先写预注册并探测本地网关能力（embedding/rerank/prompt cache/批处理）。
- 厂商报告数字未在本地复现，文中已逐条标注【厂商报告】。

**结论**：深度调研完成，见 `docs/agent-pitfalls-research.md`（复核记录见 `docs/VERIFICATION.md` §15）

---

## 追加记录：R13 P0 + P1 补强落地（2026-12-22，AI 协作）

> 逐周记录之外的单次工作追加；AI 协作，时间花费未记录（非个人工时）。

### 实际完成
- P0 文档收口：按实际代码重写 `docs/architecture.md`（取代空白模板）；`week12/final_report.md` 增补 §8.1「明确不做/暂缓」并更新 §6/§7/§8；README 补边界与 env 表；`real_datasheet_qa/failure_analysis.md` 增补 H6 剩余 28 道失败→RAG 七类故障点映射（6/7/6/5/3 + 1 模型错误）。
- P1-1 运行时韧性：`shared/llm.py` 支持可配置有界重试（指数退避 + full jitter、遵守 `Retry-After` 并受上限约束、总 `retry_deadline_s`、只重试 429/5xx/超时/连接错误；空 content 与非 JSON 不重试）；`shared/config.py` 增 `LLM_MAX_RETRIES` 等配置，默认 0 保持评测可复现；Tern 默认 2、Week 11 服务默认 2；`tests/test_llm_resilience.py` 10 项。
- P1-2 安全：`week09/guardrails.py` 增只读工具输出 `untrusted` 标记/`untrusted_warning`、`wrap_untrusted` 定界、写操作 `idempotency_key` 回放/冲突、审计文本模式脱敏；`security_tests.py` 13→19 项；`week12/worst_case_drill.py` 5→6 场景（含间接注入与重复写）。
- P1-3 服务加固：`week11/app.py` 增可选 API key（`X-API-Key`/Bearer）、每客户端限流（429 + `Retry-After`）、请求体上限（413）、`/run` 软超时（504）、`X-Request-ID` 贯穿 trace；`week11/service.py` `TraceStore` 默认脱敏邮箱/令牌并保留最近 200 条，`run_request` 支持 `request_id`；runbook §10/§12 与 README 更新。
- P1-4 评测卫生：新增 `real_datasheet_qa/stats_intervals.py` 与 `stats_intervals.md`（Wilson 95% CI + 配对精确 McNemar：可答题 68.9% [58.7%, 77.5%]，基线→H6 p≈1.1e-5；21 题转对、1 题转错 q090）；`docs/literature/n1-holdout-v0.2-protocol.md`（v0.1 人工复核清单 + v0.2 留出集协议草案，未造题）；`week07/judge_bias_probe.py`（位置/冗长偏差探针，脚本化自检；`--live` 才调模型）。
- P1-5 MCP 工具元数据快照：`week09/mcp_server/tool_snapshot.py` + `tools_snapshot.json`（3 个工具 AST 元数据 sha256，测试检测漂移）。
- 文档同步：README、`real_datasheet_qa/README.md`、week07/09/11/12 README、`week11/runbook.md`、`week12/交付检查清单.md`、`docs/agent-pitfalls-research.md`（R13 进展；覆盖矩阵 已覆盖 17 / 部分 36 / 缺口 2 / 暂缓 3）、`docs/VERIFICATION.md` §16、`.env.example`；week12/week11 preflight 重新生成。

### 评测/测试结果
- `.venv`：472 条通过（当轮快照）；系统 Python 3.14：446 通过 / 26 跳过；全新 3.11 venv 从 `requirements.lock` 安装后 472 通过；共收集 472 条（后续计数以 README 为准）
- `python week09/security_tests.py` → 19/19 PASS；`python week12/worst_case_drill.py` → 6/6 PASS；`python week07/judge_bias_probe.py` 自检正常；`python week12/preflight.py` 8/8；`python week11/preflight.py` 9/9
- `python real_datasheet_qa/stats_intervals.py` 生成 `stats_intervals.md`（数据口径未改）
- `python scripts/verify_docs_consistency.py` → 14/14 PASS
- 未改 N1 题库/评分/既有实验产物/默认流程（`ask.py`、`retriever.py` 未动）；未读取或打印 `.env`

### 卡点与未完成
- P2 实验（检索增强、模型级联、长上下文/压缩、N1 v0.2 造题与运行、prompt caching/batch 探测）未启动
- 服务 TLS/多租户未做；限流为单进程内存态；请求体上限只查 `Content-Length`；软超时不强杀线程
- 正则注入扫描仍可被绕过；LLM 裁判偏差探针未与人工标签校准；N1 仍无独立留出集
- 本轮改动与 R11 Tern、R12 调研改动一起提交

### 时间花费
- 未记录

**结论**：P0 + P1 已全部落地并测试通过（见 `docs/VERIFICATION.md` §16）

---

## 追加记录：R13 后续 — Tern 配置页与本地 Magpie 路由组（2026-12-23，AI 协作）

> 逐周记录之外的单次工作追加；AI 协作，时间花费未记录（非个人工时）。

### 实际完成
- Tern 控制台新增第三个「配置」标签：可编辑 `LLM_BASE_URL`（本地路由地址）、`LLM_MODEL`（模型/路由组）、`LLM_API_KEY`（掩码显示 + 显示/隐藏切换）、输入/输出单价、`LLM_TIMEOUT_SECONDS`；Tab 切换字段，Enter 或「保存并应用」写入，Esc 返回问答。
- 配置保存：`shared/config.py` 新增 `update_env_file()`（按行更新/追加，保留注释、顺序与其他键；JSON 引号安全值；临时文件 + `os.replace` 原子替换）与 `load_settings(..., override=True)`；保存后重建 `LLMClient` 并用新配置处理下一次提问，无需重启 Tern。
- 连接测试：`probe_gateway()` 仅请求 `GET {LLM_BASE_URL}/models`（只报告状态码、模型数量与是否包含当前模型，不打印 key），在工作线程执行；`SettingsForm` 做必填/URL/数值校验。
- 配置切换：`.env` 的 `LLM_MODEL` 改为本地 Magpie 路由组 `group/claude-chain`（单价置 0：Magpie `/v1/models` 未提供该组单价，避免沿用已关闭的蚂蚁数科单价造成成本误报）；未打印 `.env` 或 key。
- 测试：`tests/test_tern_app.py` 23→29 项（配置表单校验、字段编辑/焦点、保存、测试连接线程、配置页视图与 reconcile、`probe_gateway` MockTransport）；新增 `tests/test_config_env.py` 3 项（`.env` 更新保留注释/引号值/原子写、`override=True` 重载）；全量 472→481 条。
- 文档与截图：新增 `docs/showcase/tern/settings.png`（Tern headless 实测，929 元素）；更新根 README、`real_datasheet_qa/README.md`、`.env.example`、`week12/交付检查清单.md`（同步状态与计数）、`docs/VERIFICATION.md` §17。
- 启动器：新增 `start_tern.cmd`（CRLF、纯 ASCII）：检查 `.venv\Scripts\python.exe` 与 `tern-sdk`，缺失时提示安装命令；查找 PATH 中的 `tern`，否则回退 `%LOCALAPPDATA%\Programs\Tern\tern.com`/`tern.exe`；以 `tern -e ".venv\Scripts\python.exe real_datasheet_qa\tern_app.py"`（单个命令字符串，规避 Windows PowerShell 对逐 token 引号的 ParserError）打开 Tern 窗口运行控制台。

### 评测/测试结果
- `.venv`：481 条通过（当轮快照；后续计数以 README 为准）；系统 Python 3.14（未装 fastapi / tern-sdk）：449 通过 / 32 跳过；`pytest --collect-only` 481 条
- 真实网关：`examples/minimal_chat.py "Reply with exactly: pong"` → `pong`（36+12 tokens，1.6 s）；`tern_app.py --question "TP4056 充电电流上限是多少？"` → 已回答 1000 mA（引用 S5 `tp4056.pdf` p.11，模型 `claude-chain`，4802 ms）；`probe_gateway` 实测返回「连接成功：HTTP 200，47 个模型，已包含 group/claude-chain」
- Tern 1.0.0 headless `tern shot`：配置页 929 元素渲染正常；Enter 保存后页面显示「✓ 已保存到 .env 并应用；下一次提问立即生效。」
- 启动器实测：`cmd /c start_tern.cmd` 启动 Tern 窗口；`tern ls --json` 的标签命令为 `.venv\Scripts\python.exe real_datasheet_qa\tern_app.py`，`tern capture @focused --surfaces` 可见控制台界面；测试 Tern 进程已关闭（`taskkill /F /IM tern.exe`）
- **后续（2026-12-23 维护轮）**：按用户决定移除仓库根 `start_tern.cmd`，统一使用全局命令 `datasheet-qa`（见下「项目深度维护」）
- `scripts/verify_docs_consistency.py` → 14/14 PASS

### 卡点与未完成
- headless 场景的坐标 `click` 未触发 TSP 按钮（未验证鼠标点击路径；按钮 `on_click` 回调由离线测试覆盖，Enter 保存路径已在 headless 实测）
- 写回 `.env` 的 API Key 为本地明文（文件已被 `.gitignore` 忽略，UI 默认掩码）；未提供系统密钥链集成
- 未改 N1 题库/评分/默认流程；本轮改动经用户确认后提交并打 `v1.6` 标签（见 git 记录）

### 时间花费
- 未记录

**结论**：Tern 控制台具备可视配置入口，本地 Magpie `group/claude-chain` 可正常问答（见 `docs/VERIFICATION.md` §17）

---

## 追加记录：项目深度维护（2026-12-23，AI 协作）

> 逐周记录之外的单次工作追加；AI 协作，时间花费未记录（非个人工时）。

### 实际完成
- README 与 `real_datasheet_qa/README.md` 补充全局命令 `datasheet-qa`（Windows PATH 包装脚本模板 `<REPO>` 占位、在 Tern 窗格/普通终端的不同行为）；本机 `%APPDATA%\npm\datasheet-qa.cmd` 已按同一写法存在（未入库）。
- 启动器收敛：按用户决定删除仓库根 `start_tern.cmd`（v1.6 标签/Release 保留历史文件），README / `real_datasheet_qa/README.md` 去除对它的引用；全局包装脚本的缺失提示改为指向 README，不再引用 `start_tern.cmd`。
- 个人/工作区绝对路径脱敏（提交文档）：`docs/REPORT.md`（`%USERPROFILE%`）、`week08/hard/audit/{grading_audit,hard10_forensics,statistics_audit}.md`（`<TEMP>` / `<REPO>`）、`week12/audit/{pending_audit,doc_fix_report}.md`、`week09/mcp_server/README.md`、`week11/runbook.md`；历史原始运行日志不改。
- `week12/交付检查清单.md` 标签/Release 行同步为 `v1.0`–`v1.6`。
- 清理项目外层 `workbuddy/` 目录：确认只有 v1.0/v2.0 调研报告 docx 与生成中间 HTML（对应 `../cc/垂类智能体设计与落地调研报告*.md` 的 v1/v2 正文，v4 已在 `docs/REPORT.md`；全仓无引用），已删除；运行中的 WorkBuddy 应用及其用户目录未动。

### 验证
- 提交文档/代码中的用户目录、工作区绝对路径扫描 → 0（原始运行日志与审计原始数据除外）
- `git diff --check` 通过；`.venv` 全量 pytest → 481 条通过（当轮快照）；`scripts/verify_docs_consistency.py` → 14/14 PASS
- 本轮未执行 git 写操作（改动留在工作区）

### 未完成/边界
- 未改代码逻辑、测试断言、评测数字与依赖；`datasheet-qa` 是 Windows 本机 PATH 包装，不属于仓库交付物
- 工作区外 WorkBuddy 应用目录（用户缓存、AppData 安装/数据）属运行中的应用，未删除

### 时间花费
- 未记录

**结论**：文档与启动命令说明同步、个人路径清理、`workbuddy` 残留确认后删除（见 `docs/VERIFICATION.md` §18）

---

## 追加记录：Tern 界面风格与交互重构（2026-12-23，AI 协作）

> 逐周记录之外的单次工作追加；AI 协作，时间花费未记录（非个人工时）。

### 实际完成
- 设计定位：借 Claude 的阅读层级与 Apple 的交互纪律，保持 Tern 原生组件、主题与 light/dark 一致性；不覆盖全局配色、不引入自定义 CSS、不做假多轮对话。
- 信息架构：顶栏收敛为 `Datasheet QA · 真实数据手册问答`，移除“Tern 控制台”装饰 badge 与右上角“退出”按钮；评测统计条只保留在「评测」页（tab 标签由「评测概览」缩短为「评测」），问答页与配置页不再常驻。
- 问答页：提交后问题保留在回答上方（独立提问块，不再因消息组件快速挂载而漏绘）；示例问题完整显示并只留中文题型，点击改为填入输入框、按 Enter 提交；加载卡片增加「停止」，`Esc` 取消并忽略迟到结果；错误卡提供「重试」+「打开配置」；答案卡显示“引用校验：N 通过 / M 被拒”，成本为 0 时不显示；通过校验的引用默认可见，被拒引用与“检索命中 + 处理流程”默认折叠为 `ui.section`（点击展开，已 headless 实测）。
- 配置页：改为分组卡片（模型连接 / 成本估算（可选））+ `ui.field(variant="row")` 设置行；label 人话化，env 变量名收进默认折叠的「环境变量对照」；API Key 只保留 input 内置显隐控件；`validate_fields()` 提供逐字段错误并聚焦首个非法字段；保存/测试反馈分离；增加「未保存的更改」badge；`Ctrl+T` 测试连接；测试说明缩短。
- 键盘语义：`Esc` 不再退出应用（问答页清空草稿或取消请求，评测/配置页返回问答，配置页保留未保存草稿）；退出仅 `Ctrl+C` / `Ctrl+D`；legend 按页更新。
- 测试：`tests/test_tern_app.py` 29→31 项（新增取消/迟到结果忽略、统计条位置、问题保留与折叠 section、分组设置/未保存提示/就地错误等断言；更新 Esc、示例点击、配置消息字段等旧断言）。
- 截图：重拍 `docs/showcase/tern/` 的 `ask-idle.png`、`ask-answer.png`、`ask-refused.png`、`ask-error.png`、`eval.png`、`settings.png`，新增 `ask-loading.png`；同步根 README、`real_datasheet_qa/README.md`、`week12/交付检查清单.md`、`docs/VERIFICATION.md` §19。

### 验证
- `.venv` 全量 pytest → 483 条通过；系统 Python 3.14（未装 fastapi / tern-sdk）→ 449 通过 / 34 跳过；`pytest --collect-only` 483 条
- Tern 1.0.0 headless `tern shot`：空闲/加载/回答/拒答/错误/评测/配置七态渲染正常，light 与 dark 均通过；配置页校验失败态（未保存 badge + 字段红框 + 保存失败文案）实测；折叠 section 点击展开实测
- 回答/拒答截图使用本地 Magpie 真实返回结果（先同步调用并保存结果，再在 Tern headless 渲染）；加载/错误/空闲/评测/配置为实际程序 headless 运行
- `scripts/verify_docs_consistency.py` → 14/14 PASS；`git diff --check` 通过
- 本轮未执行 git 写操作（改动留在工作区）

### 未完成/边界
- 未改评测数字、默认问答流程、依赖与 `.env`；未做 P1 细节（复制按钮、`Ctrl+R` 显隐密钥、窄窗口检查）与 P2（配置 overlay sheet、历史记录、自定义品牌样式）
- 未做交互式桌面窗口人工走查；以上为离线测试 + Tern headless 实测

**结论**：界面层级与交互按方案完成重构，证据见 `docs/VERIFICATION.md` §19

---

## 追加记录：Tern 界面生产稿 v1 实施（阅读台，2026-12-23，AI 协作）

> 逐周记录之外的单次工作追加；AI 协作，时间花费未记录（非个人工时）。先由两路 Claude 会话（视觉导演 / 交互评审）交叉评审并产出可视生产稿 v1，经用户确认后实施。

### 实际完成
- 版心与作用域样式：`DESK_CSS` 通过 `surface.stylesheet("desk", ...)` 注入（仅 Tern 变量，无 hex/字体栈覆盖）：问答 720px、评测 1040px、配置 840px 居中列；问答舞台 `clamp(20px, 6vh, 56px)` 顶部留白；回答正文与引用组 66ch；配置 row 字段控件 340px（实测 `.sf-field[data-variant="row"] .sf-input` 生效）。
- 问答空闲：大标题“问数据手册” + 一句说明；单环输入条（`ui.input` 内嵌 primary `buttons` act=submit、原生 `clear` ×、空草稿 disabled 原因“先输入问题”）；`suggestions variant="cards"` 2×2，完整问题两行截断 + 中文题型；caption“按 1–4 或点击填入”，点击/数字键只填入不提交，填入后显示“已填入 · Enter 提问”。
- 加载/错误：加载卡改为 skeleton 3 行 + spinner 计时 + quiet“停止 Esc”，删重复说明与英文 Running 胶囊；错误卡使用 `ui.code` 保真原文 + 中文“错误”徽标 + “重试”primary/“打开配置”；错误/回答/拒答均去掉英文状态胶囊。
- 回答页：问题以引文式块回显；回答卡头部精简、meta 保留、成本为 0 时不显示（含 trace）；引用校验摘要可见；通过校验的引用改为可换行引用行（`code` 编号 + 文档·页 + 完整引文），不再被表格截断。
- 渐进披露：被拒引用、检索命中/处理流程、环境变量对照统一改为受控披露（quiet 按钮 + 自维护布尔 + 条件渲染）；结果页 `d` 同时开合被拒与明细（草稿为空时生效，草稿非空让位给文本输入），点击各按钮单独开合；`--question` 纯文本输出仍展开全部。
- 评测页：居中 1040px；统计条仅此处；实验历程保持可见，当前 H6 行 `selected`。
- 配置页：居中 840px；未保存时保存按钮才为 primary；首次 `Esc` 显示“确认离开？”条（继续编辑 / 返回问答），再按才离开并保留草稿；环境变量对照折叠；校验失败仍就地报错并聚焦首错字段。
- 测试：`tests/test_tern_app.py` 31→37 项（新增内嵌按钮动作/清空、数字键与 `d` 键优先级、受控披露、错误卡 `code`、评测当前行、二次 Esc 确认、环境变量披露）；全量 483→489 条。
- 截图：重拍 `docs/showcase/tern/` 的 7 张（`ask-idle`、`ask-loading`、`ask-answer`、`ask-refused`、`ask-error`、`eval`、`settings`），新增 `ask-idle-dark.png`。
- 文档：`README.md`、`real_datasheet_qa/README.md`、`week12/交付检查清单.md`、`docs/VERIFICATION.md` §20。

### 验证
- `.venv` 全量 pytest → 489 条通过；系统 Python 3.14（未装 fastapi / tern-sdk）→ 449 通过 / 40 跳过；`pytest --collect-only` 489 条
- Tern 1.0.0 headless：七态 light + dark 渲染正常（空闲 834、加载 848、回答 851、拒答 840、错误 849、评测 908、配置 942 元素）；另有深色空闲 `ask-idle-dark.png`
- 交互实测（headless）：按 1 填入首条示例并显示“已填入 · Enter 提问”；`d` 展开检索命中与 trace；点击内嵌“提问”提交；点击原生 × 清空；配置 dirty 后 Esc 出现“确认离开？”；配置控件 340px 实测；1000×620 小窗空闲/配置可用
- `scripts/verify_docs_consistency.py` → 14/14 PASS；`git diff --check` 通过
- 本轮未执行 git 写操作（改动留在工作区）

### 未完成/边界
- 未做交互式桌面窗口人工走查；纯键盘遍历仍不覆盖受控披露头（结果页 `d` 覆盖被拒+明细；环境变量对照仅点击）
- P1/P2 其余项（复制按钮、`Ctrl+R` 显隐密钥、配置 overlay、历史记录、自定义品牌主题）未做；不改评测数字、默认问答流程、依赖与 `.env`

**结论**：生产稿 v1 已按确认落地并通过离线测试与 Tern headless 复核（`docs/VERIFICATION.md` §20）

---

## 里程碑记录

| 里程碑 | 日期 | 结果 | 链接/证据 |
|---|---|---|---|
| M1：CLI Agent + 评测 | 2026-12-12～12-16（AI 协作重建；非个人投入记录） | 代码 + 离线测试；无真实 API 运行产物 | `week01/`–`week04/`、`tests/` |
| M2：Datasheet RAG | 同上 | Week 5 sample 运行；Week 6 真实运行（默认 top-k=5 引用有效率 82.5%，未达 95%） | `week05/retrieval_eval.md`、`week06/qa_eval_report.md`、`week06/qa_eval_report_topk10.md` |
| M3：串口诊断 Agent | 同上 | Week 7 真实运行；Week 8 两轮 + 难例集未证明改进有效 | `week07/diagnosis_eval.md`、`week07/pass_k.md`、`week08/README.md` |
| M4：部署 + 最终报告 | 完成（2026-12-20） | Week 11 Docker 实测通过（§8）；Week 10 真实运行；N1 真实手册 QA（§9）；MCP 2026-07-28 迁移（§10）；Demo 按用户决定不做；tag `v1.0`/`v1.1` | `docs/VERIFICATION.md`、`week12/final_report.md`、`week12/eval_summary.md`、`real_datasheet_qa/` |

## 追加记录：方向调研 P0 实施（信任闭环 + 评测治理，2026-12-24，AI 协作）

- 三路 Claude 会话（产品标杆 / Agent 技术与工具 / 交互与视觉）于 2026-12-23 完成调研，合成报告确认按 P0 执行。
- 评测治理：`docs/literature/n1-v0.1-keyword-review.md` 复核 H6 关键词未命中 8 题（6 题口径/标注、2 题模型答错；q054 另见未校验断言）；未改 v0.1 题库与历史数字；留出集 v0.2 协议补记进度。
- Tern 控制台：五类结果状态分开（解析失败不再称“证据不足”，引用全拒不展示编造答案）；引用行可选中并打开右侧原文抽屉（高亮引文、页面上下文、被拒原因）；“最近问答”本地保存/清空/重开与 Markdown 导出；防覆盖提示；错误分类提示；`--fill-1` 改为 `--card`/`--raise`/`--accent`。
- 测试与截图：`tests/test_tern_app.py` 37→52 项，全量 489→504。`.venv` 504 条通过；系统 Python 3.14 为 449 条通过、55 条跳过。Tern headless 双主题新增 P0 截图 18 张（状态展示为测试数据驱动）。不改变 `ask.py`/`retriever.py`/题库/评测口径与历史结论。

## 追加记录：P1/P2 并行会话产出与全量验收（2026-12-24，AI 协作）

- 按合成报告 P1/P2 路线并行执行 5 个会话：薄 AgentRunner（`agent_runtime.py` + 49 测）、claim 支持校验（`support_check.py` + 17 测，预注册 `n1-preregistration-p1-claim-support.md`）、混合检索消融（`retrieval_hybrid.py` + 5 测，预注册 `n1-preregistration-p2-hybrid.md`）、Tern 阶段进度与评测 H5→H6 对照、多跳检索（`retrieval_v2.py` + `experiments/p1_multihop/`，预注册 `n1-preregistration-p1-multihop.md`）。
- 结论：claim 支持校验仅 `audit_only` 通过门禁，新增拒答策略均未过（过度拒答 20–25/90），暂缓启用自动拒答；混合检索门禁不通过（L2 full_hit@5 72/90、multi_hop 9/20；L3 65/90、6/20），未集成；AgentRunner 与两个实验模块均未接入默认路径；Tern 加载四阶段进度与评测对照落地；多跳检索门禁不通过（multi_hop full_hit@5 8/20→10/20、gold-quote 2/2 7/20→10/20、非 multi 100/100 一致、基线退化 4/20），未集成、未跑全量（零 LLM、0.9 s）。
- 验收：`.venv` 583 条通过；系统 Python 3.14 为 523 条通过、60 条跳过；冻结产物哈希复核一致，`ask.py` 仅增可选 `on_phase`；`verify_docs_consistency.py` 14/14 PASS；`git diff --check` 通过；上述产出提交为 `4d9dae0`（提交前将 P2 实验产物中的本机绝对路径替换为 `<REPO>`）。
- 提交后清理：新增 Python 文件 ruff 清零（风格/类型注解/未用导入与变量，行为不变；既有文件基线 26 条未动），复跑 `.venv` 583 通过、系统 523 通过 / 60 跳过。

## 追加记录：P1/P2 失败归因与多跳检索 round 2（2026-12-24，AI 协作）

- 归因（`docs/literature/n1-failure-attribution-p1p2.md`）：多跳 round 1 的 6 gain/4 loss = per-doc 聚焦查询改写页排序 + 同页兄弟扩展占满名额；混合检索 L2 RRF 7 得 5 失（multi_hop 9/20）、L3 余弦重排 0 得 7 失（65/90），bi-encoder 无稳定增益且查询 embedding 均值 1.8 s；claim 支持 5 条 unsupported 中 3 条过严、4 条落在答对题，G1/G2 无余量，自动拒答结构性不可行，保留 `audit_only`。
- 修复：多跳 round 2 预注册后实现 `retrieval_v3.py`（基线锚定 + 缺失聚焦页补位，取消兄弟扩展），门禁单次运行通过：full_hit@5 8→15/20、gold-quote 2/2 7→12/20、非 multi 100/100、基线退化 0/20（零 LLM、1.67 s）；接入 `retriever.py` 多文档分支（保留 `_retrieve_baseline`），新增 `tests/test_retrieval_v3.py` 5 项。
- 验证：`.venv` 588 条通过；系统 Python 3.14 为 528 条通过、60 条跳过；全量 120 题端到端结果见 `real_datasheet_qa/experiments/p1_multihop_round2_full/`（可答准确 64/90（71.1%）、过度拒答 14/90（15.6%）、不可答拒答 30/30、引用有效 107/107（100%）、解析失败 1/120；模型为当前 `.env` 的 `group/claude-chain`（H6 原 deepseek 模型不在网关列表，不可直接对比），检索指标模型无关：full_hit@5 70→77/90、chunk_recall@5 75→79/90，与门禁增益一致）。

## 追加记录：P2 混合检索 round 2 与 claim checker v2 round 2（2026-12-24，AI 协作）

- P2：预注册 `n1-preregistration-p2-hybrid-round2.md` 后实现 `retrieval_hybrid_v2.py`（Qwen3 查询指令 + 重复页槽位 dense 页补位；不重排、不 RRF）；在已含 P1 round 2 的当前默认检索上单次门禁 **PASS**：78/90（+1 vs 当前默认 77）、multi_hop 15/20、逐题退化 0；零答案 LLM；离线批量 embedding 10.06 s（缓存命中）；未接入默认检索。
- P1 claim：checker v2（通用大写词停用 + 斜杠成对标识符匹配）在新全量快照（round 2 检索 + `group/claude-chain`，基线 64/90、14/90）上：`strict_any_unsupported` 62/90 正确、18/90 过度拒答、30/30 → 通过历史门禁 G1–G3；`all_claims_unsupported` 63/16/30 通过；`strict_any_non_supported` 61/19 未过；H6 对照结论不变（仅 `audit_only` 通过）。注意绝对阈值 + 新基线退化 → 不启用自动拒答。
- 验证：`.venv` 595 条通过；系统 Python 3.14 为 535 条通过、60 条跳过；`verify_docs_consistency.py` 14/14 PASS；`git diff --check` 通过；新增文件 ruff 清零；README / 模块 README / checklist / 失败归因文档 / 两份 round 2 预注册 §7 已同步。


## 追加记录：Tern 输入焦点与点击外部失焦交互修复（2026-12-24，AI 协作）

- 实机反馈修复：Tern 输入框 `focus` 使用派生节点 id（`node_id_for_key` / `key_for_node_id` 解析 `reconcile.View.build`），修复聚焦环与闪烁光标不显示；主循环改为每轮按 `focus_node_id()` 更新。
- 失焦交互：问答/配置输入与引用/历史浮层接入 `actions.outside`，点击空白或外部控件失焦并隐藏光标；失焦时文本键不改草稿/配置字段；示例点击保持焦点（处理 activate 先于 outside 的到达顺序）、点击配置字段切换焦点、失焦 `Tab` 重聚焦、`继续编辑`/关闭浮层/重选历史恢复问答焦点；引用与最近问答浮层支持点击外部关闭。
- 验证：`.venv` 600 条通过；系统 Python 3.14 为 535 条通过、65 条跳过；`tests/test_tern_app.py` 58→62；`verify_docs_consistency.py` 14/14 PASS；`git diff --check` 通过；真实 Tern headless 复核聚焦/失焦/输入门控/配置字段切换/示例保持焦点（下一轮运行需重启 `datasheet-qa`）。
- 未改 `ask.py`/检索/题库/评测口径/依赖/`.env`；改动后已随提交 `c0f004f` 入库。


## 追加记录：待办文档化与全量项目维护（2026-12-24，AI 协作）

- 待办文档：新增 `docs/TODO.md`（成熟度结论、独立留出集/人工金标阻塞项、P2/claim 接入决策、Tern 收尾、工程卫生、明确不做清单）；README 与 `docs/architecture.md` §9 增加指针；相关协议/代码引用已核对存在。
- 维护检查：`.venv` 600 条通过；系统 Python 3.14 为 535 条通过、65 条跳过；`verify_docs_consistency.py` 14/14 PASS；`git diff --check` 通过；Markdown 相对链接仅 `docs/REPORT.md` 两处 `…` 占位符；已跟踪文件无本机路径/密钥/PDF；`.env` 未读取、保持 ignored；清理 `__pycache__`/`.pytest_cache`/`.ruff_cache`；记录全仓既有 ruff 提示（默认规则 324 条，改动文件仅余 7 条既有基线）。
- 发布边界：本轮提交在 `v1.8`（`fb79dac`）之后，未移动标签或更新 Release；是否需要新标签见 `docs/TODO.md` §4。
- 不改 `ask.py`/检索/题库/实验产物/依赖/`.env`；Tern 焦点/失焦交互修复与待办文档随本轮维护一并提交推送。

## 追加记录：Tern 控制台 UI/UX 重设计与引文换行折叠（2026-12-25，AI 协作）

- 背景：用户要求「把精力放在 ui 设计和交互体验上而不是文字上」；随后反馈回答页引文被 PDF 换行拆成竖排短碎片。
- UI/UX 重设计（`real_datasheet_qa/tern_app.py`）：问题改右对齐气泡；回答卡按状态语义着色 + 中文徽标；引用改通栏卡片（S 徽章 / hover / 选中 / chevron）；示例卡片按类型配图标、缺证据改图标行；引用原文浮层 quote block + 上一条/下一条 + `1 / N`（去掉重复键帽）；历史行状态色标 + chevron、清空改危险态 + trash；评测章节图标标题 + delta 方向着色；配置输入框 380px 对齐 + 保存/测试图标反馈行 + 对照箭头翻转；把误用的 `--card`/`--raise`/`--fill-1` 换成 `--bg-4`/`--bg-5`/`--l1`/`--fill-2`/`--accent-tint` 等 Tern 变量。
- 引文排版：`tern_app.flow_text()` 将引文换行折叠为一段（CJK 行间无空格、拉丁行间一个空格），引用行与原文浮层共用；`locate_quote` 校验与 `mark` 高亮仍用原始 `quote`。
- 验证：`.venv` 全量 602 条通过；系统 Python 3.14 为 535 条通过、67 条跳过；`tests/test_tern_app.py` 62→64；`verify_docs_consistency.py` 14/14 PASS；`git diff --check` 通过；headless `tern shot` 复核 12 状态 light + dark（驱动与截图留在仓库外临时目录，未入库）。
- 文档维护：README / 模块 README / checklist 计数同步为 602 / 535 / 67 与 64 项 Tern 测试；修正模块 README 的 `--card`/`--raise`/340px 过时描述；`docs/TODO.md` 基线更新；未重拍 `docs/showcase/tern/` 截图。

## 追加记录：Tern 截图重拍与 README 视觉化（2026-12-25，AI 协作）

- 截图：用 UI/UX 重设计后的当前代码重拍 `docs/showcase/tern/` 全部 32 张（2800×1800，1400×900 @2x），覆盖 idle / loading / answer / refused / no-hits / citations-rejected（含 open）/ parse-error / error / details / citation-drawer / history / eval / compare / settings 与深色版；模型名统一为当前 `group/claude-chain`。
- README：顶部改为居中 Hero（主截图 + tests/Python/Tern/License 徽章 + 快捷入口）；新增「界面一览」双列截图矩阵（6 组主状态 + 可折叠深色区）与「交互一览」按键表 + 设计要点；原长段 Tern 描述拆为 5 条能力 bullet；保留指标、快速开始、目录等原有内容与命令。
- 验证：`.venv` 全量 602 条通过；`verify_docs_consistency.py` 14/14 PASS；`git diff --check` 通过；截图尺寸逐张核对为 2800×1800。

## 2026-12-28 · 浏览器版阅读台（主界面）与提示词增强

- 动机：主界面原先只在 Tern 内运行；参考 Alma（REST/SSE 后端 + 客户端）与 Kettu（侧栏 + 主会话 + 证据侧栏），把 UI 迁到外部浏览器访问；视觉采用 Claude 官网风格的暖纸底色 + 陶土 accent + 衬线标题，保留 Tern 控制台回退。
- 实现：新增 `real_datasheet_qa/web_app.py`（FastAPI 应用 + `WebService` / `HistoryStore` / 提示词增强 / 掩码设置 / 页上下文 / SSE）与 `real_datasheet_qa/web/{index.html,styles.css,app.js}`（原生、零构建、零外部资源）；复用 `ask.answer_question`、`tern_app` 的纯函数与 `build_export_markdown`，与 Tern 共用 `index/recent_qa/history.json`。
- Agent 输入输出口：`POST /api/ask`（SSE：phase → result/error）、`POST /api/enhance`、`GET/DELETE /api/history[/{id}]`、`GET /api/meta`、`GET /api/eval`、`GET/PUT /api/settings`、`POST /api/settings/test`、`GET /api/page`；写接口校验同源 `Origin`；API Key 只写不读；默认仅监听 `127.0.0.1:8765`。
- 提示词增强：输入框按钮或 `Ctrl/⌘+E` 调同一本地网关（JSON `{enhanced, notes}`、`temperature=0.2`、`max_tokens=512`），只改写不回答、不编造器件事实；预览可编辑，支持采用/重新增强/放弃与一键撤销。
- 修复：`shared/llm.py` 新增 `is_loopback_url`，本机网关调用 `trust_env=False`；`tern_app.probe_gateway` 同步处理，解决系统 `NO_PROXY` 含 `[::1]` 时 httpx 报 `Invalid port: ':1]'` 的问题。
- 验证：`tests/test_web_app.py` 22 项；`.venv` 全量 624 条通过。系统 Python 3.14 为 535 条通过、89 条跳过；Kettu 浏览器真实交互验收（提问、引用侧栏、增强采用/撤销、评测、设置测试连接、深色主题）；Chrome headless 截取 `docs/showcase/web/` 5 张 2880×1800 截图；文档一致性 14/14 PASS。

## 2026-12-28 · 移除 Tern 前端适配

- 用户决定不再使用 Tern：删除 `real_datasheet_qa/tern_app.py`、`tests/test_tern_app.py`（64 项）、`docs/showcase/tern/`（32 张截图）与 `requirements-ui.txt`；`requirements-all.txt` 与 `requirements.lock` 移除 `tern-sdk`（60 个包）。
- 共享展示纯函数迁到 `real_datasheet_qa/desk.py`（五态文案、导出 Markdown、错误提示、评测摘要、示例题、设置校验、网关探测），`web_app.py` 改用它；新增 `tests/test_desk.py` 9 项。
- README/模块 README/architecture/TODO/agent-pitfalls/检查清单/final_report 清理 Tern 段落与命令；`web/app.js` 去掉 Tern 说明，主题键改为 `xindian-theme`；历史 LOG/VERIFICATION 旧节保留。
- 验证：`.venv` 全量 569 条通过（当轮快照；P0 批次后 580 条，最终验收与加固后当前 612 条）。系统 Python 3.14 为 544 条通过、25 条跳过；文档一致性 14/14 PASS；重启服务后浏览器/API 复核正常。

## 2026-12-28 · 借鉴 DeepTutor 实施 P0 批次（AI 协作）

- 调研：浅克隆 HKUDS/DeepTutor 到仓库外 `ref/DeepTutor`，并行启动 4 个只读 Claude 会话分别分析「动效与布局」「整体架构」「设置与知识库」「交互与功能流」；汇总为 P0/P1/P2 借鉴清单并明确不照搬 Next.js / WebSocket / 多用户 / 插件体系。
- 布局动效：`renderThread()` 只在新建/切历史/结果落定时整树渲染，阶段事件局部更新加载卡（不再重播旧轮 `rise`）；`.thread` 改 `scroll-behavior: auto` + `overflow-anchor: none`，底部跟随阈值 80px；入场动画仅 `.turn.is-entering`；`prefers-reduced-motion` 补 `animation-iteration-count: 1`、滚动 `auto` 与 spinner `animation: none`；窄屏 rail 改带遮罩的固定抽屉，主区/侧栏 `inert`、`role=dialog`/`aria-modal`、Tab 陷阱、Esc 关闭、焦点还原与重绘焦点保持；全局 `:focus-visible` ring。
- 后端生命周期：`common.PHASES` 单一来源；SSE 事件带 `turn_id`/`seq`，新增 `cancelled`；turn 注册表 + `POST /api/ask/{turn_id}/cancel`，`answer_question` 在阶段边界检查 `cancel_event`，取消不写历史；每问 JSONL trace 写到 `index/recent_qa/qa_trace.jsonl`；`WEB_MAX_RETRIES` 进 `shared/config.py`（默认 2）；`load_settings` 改纯解析合并、不修改 `os.environ`；检索器按 `index_meta.json` 指纹热刷新。
- 设置/知识库/交互：设置页未保存提示、`beforeunload` 保护、「还原为已保存」与保存快照；`/api/meta` 返回 `knowledge_base` 只读快照（`desk.load_kb_snapshot`），设置页「运行环境」展示文档/页数/分块/构建时间/缺失源 PDF；回答正文末尾或 `[S1]` 处内联引用锚点；草稿存 localStorage；取消卡提示改为不保存到最近问答。
- 测试与验收：`tests/test_web_app.py` 22→30、`tests/test_desk.py` 9→11、`tests/test_config_env.py` +1；`.venv` 全量 580 条通过；系统 Python 3.14 为 547 条通过、33 条跳过；`verify_docs_consistency.py` 14/14 PASS；`git diff --check`、`node --check` 通过；Kettu 浏览器复核设置未保存/还原、知识库快照、草稿刷新保留、内联 `[S1]` 打开对话框 rail 与焦点还原、程序化停止后 trace `cancelled` 且历史不增、无 console 报错。
- 文档：README 徽章/测试状态/交互要点、模块 README 接口表与功能段、`docs/architecture.md`、`docs/TODO.md`、`docs/VERIFICATION.md` §31 同步；改动随本次提交入库。

## 2026-12-28 · 借鉴 DeepTutor 实施 P1/P2 批次（AI 协作）

- 动效/交互：新增通用折叠组件 `collapseBlock`（`aria-expanded` + grid `0fr→1fr` 220ms），回答卡内「过程」折叠与侧栏 `raw_answer` 折叠共用；加载提示呼吸 1.8s；用户上滚后结果落定仅描边闪烁 1.3s；主题切换接入 `document.startViewTransition`（减弱动效时瞬时）；rail 关闭顺序修正为先还原焦点再设 `aria-hidden`。
- 后端 P1：`WEB_ASK_DEADLINE_SECONDS`（默认 120）与 `WEB_MAX_CONCURRENT_ASKS`（默认 2）进 `shared/config.py`；`WebService.ask` 并发计数超限抛 `AskBusy`、总 deadline 在阶段边界抛 `QuestionDeadlineExceeded`，trace 记 `timeout` 且不写历史；`ingest.build_index` staging + 原子目录切换（保留 `embeddings/`、失败旧索引不变），`index_meta.json` 增加 `manifest_sha256` 与逐文档 `outcome`；`agent_runtime.py` 标注实验性离线分支；新增 `kb_check.py` 只读一致性检查与 `tests/test_architecture.py` 依赖方向门禁，`docs/architecture.md` 增加 §10；设置页分「模型连接 / 计费与超时」并展示一致性检查结果与命令。
- P2：`HistoryStore` 支持可选 `title`/`pinned`，`GET /api/history` 置顶优先，新增 `PATCH /api/history/{id}`；侧栏历史搜索、悬停置顶/重命名（Enter 保存 / Esc 取消）/删除；新增 `index_snapshot.py` CLI（`create`/`list`/`restore`，写到 `index/snapshots/`，网页不暴露）。
- 测试与验收：`tests/test_web_app.py` 30→33；新增 `test_kb_check.py` 4、`test_index_snapshot.py` 2、`test_architecture.py` 3、`test_ingest_atomic.py` 1；`.venv` 全量 593 条通过；系统 Python 3.14 为 557 条通过、36 条跳过；`verify_docs_consistency.py` 14/14 PASS；`node --check`、`git diff --check` 通过；`kb_check.py` 对真实索引 8 checks / 2 warnings / 0 failures；Kettu 浏览器复核设置分组/知识库检查、历史置顶/重命名/搜索、过程折叠与 raw 折叠、主题切换、无 console 报错。
- 文档：README、模块 README、`docs/architecture.md`、`docs/TODO.md`、`docs/VERIFICATION.md` §32 同步；改动随本次提交入库。

## 2026-12-28 · P1/P2 完整验收与独立复核修复（AI 协作）

- 验收方式：`.venv` 与系统 Python 3.14 全量 pytest、`verify_docs_consistency.py`、`node --check`、`git diff --check`；TestClient 端到端脚本（deadline SSE/历史 PATCH/meta 脱敏）；临时目录 CLI 实测（`index_snapshot.py` 往返与非法名称、`kb_check.py` 真实索引）；Kettu 浏览器回归（过程折叠、raw 折叠、rail 焦点、设置分组与知识库检查、主题切换、上滚后新消息闪烁、草稿）；并启动只读代码审查与安全审查子代理。
- 审查修复：历史结果补 `history_id/saved_at`；置顶项不再被条数上限优先淘汰；移除 KB 检查陈旧缓存并让 `/api/meta` 对损坏索引降级；`ask.emit()` 不再吞取消/deadline 控制异常；`kb_check` 处理非 UTF-8/嵌套 JSON 并拒绝非法 manifest 文件名；快照名路径限制、要求 4 个索引文件、拒绝符号链接与损坏元数据、统一失败清理；PDF SHA 分块读取；`_read_float` 拒绝 nan/inf；`check_origin` 捕获畸形 Origin；`/api/ask` 改为 worker 启动时注册 turn；宽屏 rail 重绘焦点与 `newChat` 重命名状态修复。
- 测试：新增/扩展 8 项回归测试（`test_web_app.py` 3、`test_kb_check.py` 2、`test_index_snapshot.py` 1、`test_ingest_atomic.py` 1、`test_config_env.py` 1）；`.venv` 当前 601 条通过；系统 Python 3.14 为 562 条通过、39 条跳过；文档门禁 14/14 PASS；Kettu 浏览器当前文档 console 为空。
- 残留风险已记入 `docs/VERIFICATION.md` §33.3（既有 DNS Rebinding/Host 白名单、崩溃窗口隐藏备份、历史持久化失败吞错、前端无 DOM 自动化、`--deep` 真实 PDF 未配置）。
- 文档：README、模块 README、`docs/TODO.md`、`docs/VERIFICATION.md` §33、交付检查清单同步；改动随本次提交入库。

## 2026-12-28 · 全项目深度测评、安全加固与文档同步（AI 协作）

- 验收方式：`.venv` 与系统 Python 3.14 全量 pytest、`verify_docs_consistency.py`、`node --check`、`git diff --check`、真实 `kb_check.py`、`pip check`、本地服务 HTTP 冒烟；另启动三个只读独立子代理（代码审查、安全审查、文档一致性审计）。
- 代码修复：设置保存后 `_prefer_file` 让后续读取以 `.env` 为准（修复进程环境变量覆盖保存值的回归）；`validate_settings_fields` 拒绝 `http://[`、非法端口与含空白 URL；`kb_check` 空/缺 `docs` 元数据判失败、非法 manifest 文件名不参与路径探测/哈希、深校验捕获不可读 PDF；前端重命名标题截断 80 字；`_get_retriever` 在原子切换瞬时缺失时保留旧检索器；`ingest.main` 捕获 `OSError`；架构测试覆盖相对/动态导入；离开设置页确认未保存修改。
- 安全加固：Host 白名单（`127.0.0.1` / `localhost` / `::1`，显式 `--host` 追加），防 DNS rebinding；更换网关 origin 需重填 API Key；64 KB 请求体上限与 `X-Frame-Options`/`X-Content-Type-Options`/`Referrer-Policy`/`Content-Security-Policy: frame-ancestors 'none'`；`/api/meta` KB 检查按文件指纹缓存（同时保持变更后自动重算）；设置字段长度上限；`.dockerignore` 排除 `index/`、`.env.*`、`data/private/`。
- 测试与门禁：新增 11 项回归测试（`test_web_app.py` 6、`test_kb_check.py` 3、`test_desk.py` 2）；`.venv` 612 条通过；系统 Python 3.14 为 567 通过、45 跳过；文档门禁 14/14 PASS；真实 `kb_check.py` 10 checks / 2 warnings / 0 failures；`node --check` 与 `git diff --check` 通过。
- 文档：README（徽章、测试状态、目录树、环境变量表、本地访问边界）、模块 README（测试数、安全边界、设置页/热刷新、H6 记录）、`docs/architecture.md`、`docs/TODO.md`、`docs/VERIFICATION.md`（§31 脱敏 + 新增 §34）、`docs/LOG.md`、`docs/agent-pitfalls-research.md`、`week12/交付检查清单.md` 同步；`.env.example` 补 `DATASHEET_PDF_DIR` 占位；全程无本机路径/密钥入库。
- 残留风险：见 `docs/VERIFICATION.md` §34.3（非问答接口并发/时限、错误详情、崩溃窗口、历史持久化吞错、前端无 DOM 自动化、`--deep` 真实 PDF 未配置、历史冻结日志路径）。
- 提交：全部改动随本次提交入库，未推送。


## 2027-01-01 · Rust + GPUI 桌面版替换与验收（AI 协作）

- 决策：按用户提供的 zed-industries/gpui 与 longbridge/gpui-kit 资料，将 Web 前端整体替换为 Rust + GPUI 原生桌面应用；Python `web_app.py` 保留为本地 API 引擎（不重写检索/LLM/引用校验/评测逻辑）；浏览器静态文件与 `/`、`/static` 路由移除。
- 步骤文档：`docs/gpui-desktop-plan.md`（可行性核查、架构、目录、功能对齐清单、会话编排、验收口径、风险）。
- 编排实施：会话 A 建 workspace/`desktop` 骨架与 API/SSE/sidecar/主题/外壳；会话 B 实现问答/五态/引用/过程折叠/证据侧栏/提示词增强；会话 C 实现历史/评测/设置与知识库检查；会话 D 去 Web 化、迁移图标、启动器与测试；主控完成 app.rs 接线、`Ctrl/⌘+K`、本地化离开确认、窗口无关回调修复与端到端验收。
- 代码：新增根 `Cargo.toml`/`Cargo.lock`、`desktop/`（`main.rs`、`app.rs`、`api/*`、`state/preferences.rs`、`ui/*`、`assets/`）；修改 `real_datasheet_qa/web_app.py`（仅 API）、`tests/test_web_app.py`、`scripts/launch_web.py`；新增 `scripts/launch_desktop.py`、`tests/test_launch_desktop.py`；删除 `real_datasheet_qa/web/{index.html,styles.css,app.js}` 与旧 `docs/showcase/web/` 截图；新增 `docs/showcase/desktop/` 7 张截图。
- 验证：`cargo test -p xindian-desktop` 129 条通过；`cargo fmt --check`、`cargo check`、`cargo build --release -p xindian-desktop` 通过；Python `.venv` 614 passed（系统 Python 569 通过 / 45 跳过）；docs gate 14/14 PASS；GPUI Kit driver 端到端脚本覆盖草稿恢复/流式问答/取消/增强/证据侧栏/过程折叠/历史重命名置顶搜索/评测/设置脏确认与保存与错误/主题切换；真实 Python sidecar 自动启动、页面原文加载与退出清理通过。
- 文档：README（桌面版主视觉/截图/交互/启动/环境变量/目录/测试基线）、`real_datasheet_qa/README.md`、`docs/architecture.md`、`docs/TODO.md`、`docs/VERIFICATION.md` §35、`docs/LOG.md`、`week12/交付检查清单.md`、`docs/gpui-desktop-plan.md` 同步。
- 未提交（等待用户确认）；未打 tag/Release；桌面快捷方式已指向 release 可执行文件（集成阶段更新）。


## 2027-01-01 · Windows 11 独立可执行文件打包与验收（AI 协作）

- 打包实现：`desktop` crate 版本 2.0.0，新增 feature `portable` + `desktop/src/portable.rs`（内嵌 `desktop/portable/payload.zip`，FNV 标记解压到 `%LOCALAPPDATA%\Xindian\engine`，保留 `.env` 与 `index/recent_qa`；`backend.rs` 的 `locate_repo_root` 优先使用便携运行时）；`scripts/package_windows.py` 下载并 SHA256 校验官方 Python 3.11.9 embeddable，组装最小 Python 包 + 引擎源码 + 只读索引/评测摘要，嵌入前做导入自检与 kb_check，再构建 `--features portable` release 并输出 `dist/` exe/zip/SHA256。
- 产物：`dist/xindian-desktop-win11-x64.exe`（48.8 MiB，SHA256 `7fdde4c6…53c7`）、`dist/xindian-desktop-win11-x64.zip`（29.8 MiB）、`dist/SHA256SUMS.txt`、`dist/README-Windows.txt`；payload 19.6 MiB / 1017 文件，不含 `.env`/PDF/历史/日志/本机路径。
- 测试：`--stage-only` 导入自检 + kb_check 通过；解压目录内置 Python 直接起引擎 `/api/meta`（30 文档、KB 10/2/0）、`/api/eval`、`/api/page` 正常、`/` 404；dist exe 复制到仓库外空目录 + 隔离 LOCALAPPDATA，3.9 秒完成首次解压并起引擎，设置写入便携目录 `.env` 后 meta 生效，窗口存在，`CloseMainWindow` exit 0 且端口关闭；portable+driver 构建验证独立版 UI（未配置「模型未配置」、评测真实指标、设置 KB 检查 10/2、保存配置后「就绪 · 本地索引」/「模型 · test/model」）；Rust 129 条、Python 614 条、docs gate 14/14（文档更新后复跑）。
- 文档：README（独立 exe 下载与打包命令）、`docs/architecture.md`、`docs/VERIFICATION.md` §36、`docs/LOG.md`、`docs/TODO.md`、`docs/gpui-desktop-plan.md` 同步。
- 发布决策：用户确认仅推送源码、打包脚本、文档与 tag `v2.0` 到 GitHub，不上传含派生索引的独立 exe 到公开 Release；`dist/` 产物保留本机（gitignored），README 不提供公开下载链接。
