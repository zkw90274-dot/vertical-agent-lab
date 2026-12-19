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
- 真实 API 调用的结果未单独存档；作者署名 `YOUR_NAME_HERE` 待本人填写（U3）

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
- 协议实现针对 2024-11-05 握手（`initialize`）；v4 报告 §4.5 指出现行规范修订版 2026-07-28 已移除该握手，迁移列入下一轮（本轮未改代码）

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
- `week10/cost_latency.csv` 仅表头

### 评测/测试结果
- **pending（未真实运行）**；dry-run 与 preflight 可执行

### 卡点与未完成
- 当前配置下实验不成立：输入/输出单价为 0（成本恒 0）；`WEEK10_SMALL_MODEL` / `WEEK10_LARGE_MODEL` 未配置（small == large）；10 题全部被判为 simple（大模型从不使用）；每个配置新建 pipeline，cache 结构上 0 命中；`full` 一次改 5 个变量无法归因；n=10 时 P95 就是最大值
- 需要真实运行前置（U2）：两个不同模型名 + 真实输入/输出单价

### 下周只改一件事
- 修实验设计，再等 U2 配置

### 时间花费
- 未记录

**状态**：pending（设计说明，未真实运行）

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

### 卡点与未完成
- 本机未装 `fastapi`，`/health`、`/run`、`/trace`、`/metrics` HTTP 端点未实测
- 本机无 Docker，`docker compose up` 全链路与回滚演练未实测（U5）

### 下周只改一件事
- 在有 Docker/FastAPI 的环境完成四层验证

### 时间花费
- 未记录

**状态**：可运行代码 + sample 指标（部署未实测）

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
- FastAPI 端点与 Docker 全链路未实测（U5）
- 3–5 分钟 Demo 未录制；`git tag v1.0` 未打

### 下周只改一件事
- 完成 U5 中的阻塞项（Docker 实测），再按 `交付检查清单.md` 逐项勾选

### 时间花费
- 未记录

**状态**：真实运行汇总已完成（含 Week 10 真实运行）；Demo/tag/部署实测未完成

---

## 里程碑记录

| 里程碑 | 日期 | 结果 | 链接/证据 |
|---|---|---|---|
| M1：CLI Agent + 评测 | 2026-12-12～12-16（AI 协作重建；非个人投入记录） | 代码 + 离线测试；无真实 API 运行产物 | `week01/`–`week04/`、`tests/` |
| M2：Datasheet RAG | 同上 | Week 5 sample 运行；Week 6 真实运行（默认 top-k=5 引用有效率 82.5%，未达 95%） | `week05/retrieval_eval.md`、`week06/qa_eval_report.md`、`week06/qa_eval_report_topk10.md` |
| M3：串口诊断 Agent | 同上 | Week 7 真实运行；Week 8 两轮 + 难例集未证明改进有效 | `week07/diagnosis_eval.md`、`week07/pass_k.md`、`week08/README.md` |
| M4：部署 + 最终报告 | 部分完成 | Week 11 仅 sample 指标、部署未实测；Week 12 报告与汇总已出，Week 10 已真实运行（蚂蚁数科两模型），Demo/tag 未完成 | `week12/final_report.md`、`week12/eval_summary.md`、`week12/交付检查清单.md`、`week10/integration.md` |
