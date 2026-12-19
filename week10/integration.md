# Week 10 集成与成本/延迟优化（设计说明）

> 这是设计说明。运行 `python week10/experiment.py` 后，本文件会被重写为带真实结果的版本（同时生成 `week10/cost_latency.csv` 与 `week10/experiment_meta.json`）。
> 当前仍为 **pending**：未真实运行（前置条件 U2：两个不同模型 + 真实非零输入/输出单价，见 `week10/README.md`）。

## 1. 架构

```text
Question
   │
   ▼
DatasheetPipeline
   │
   ├──► MCPStdioClient ──► Week 9 MCP server
   │                         └─ search_datasheet
   │
   ├── retrieval cache (optional)
   ├── heuristic model routing (optional)
   ├── context top-k / char limit
   └── LLM answer ──► shared.llm.LLMClient
```

- MCP 客户端实现的是 2024-11-05 握手（`initialize`）；v4 §4.5 指出 2026-07-28 修订版已移除该握手，迁移列下一轮，当前不盲改协议代码。

## 2. 五个配置（单变量消融阶梯）

| 配置 | cache | 路由 | top-k | 上下文字符 | 预算 | 重试/步数上限 | 相对上一步只改 |
|---|---|---|---|---|---|---|---|
| baseline | 否 | 否 | 5 | 900 | 无 | 2/2 | — |
| cache | 是 | 否 | 5 | 900 | 无 | 2/2 | `use_cache` |
| cache+route | 是 | 是 | 5 | 900 | 无 | 2/2 | `route_small_model` |
| cache+route+context | 是 | 是 | 3 | 500 | 无 | 2/2 | `context_top_k` + `context_char_limit`（上下文压缩） |
| cache+route+context+budget-retry | 是 | 是 | 3 | 500 | $0.05 | 1/1 | `max_budget_usd` + 重试/步数收紧 |

- **cache**：同一问题在重复轮次（默认 `--repeats 2`）第二次出现时复用检索结果：第 1 轮 cold（miss），第 2 轮 hot（hit）。baseline 与 cache 臂只差 `use_cache` 一个开关；报告分别给出命中/未命中的平均成本与工具延迟。retrieval cache 只缓存检索结果，不缓存 LLM 回答。
- **route**：简单问题走小模型，复杂问题走大模型；问题集含 10 条 simple + 2 条 complex（q11/q12 会被 `is_simple_question` 判为 complex）。参考实现用启发式，生产可换小模型分类器。
- **context**：同时收紧 `context_top_k` 与 `context_char_limit`（归为「上下文压缩」一个维度）。
- **budget-retry**：加入累计预算上限 $0.05，并把重试/工具步数上限从 2/2 收紧到 1/1。

## 3. 指标与统计口径

- 准确率：答案是否包含期望关键词
- 平均成本、中位成本（命中/未命中分别报告平均成本）
- 延迟：均值、中位数 + bootstrap 95% CI（固定种子、可复现）；命中/未命中的平均工具延迟
- 样本量：n = 问题数 × 重复次数；报告注明 n，并按观测变异估算「检出 20% 均值下降（α=0.05 双侧、power=0.8）每组约需 n」
- P95：在 n<20 时退化为最大值，仅保留为参考字段，不作为结论
- 缓存命中率、预算错误数、各模型实际调用次数

## 4. 运行

```bash
cd D:\Project\agent\cc\vertical-agent-lab-template

# 只检查配置与实验前置条件，不调用模型、不写产物
python week10/experiment.py --dry-run

# 离线预检
python week10/preflight.py

# 正式实验：12 题 × 5 配置 × 2 轮 = 120 次 pipeline 运行（会调用模型并产生费用）
python week10/experiment.py
```

模型名通过参数或环境变量指定（必须为两个不同模型）：

```bash
python week10/experiment.py --small-model YOUR_SMALL_MODEL --large-model YOUR_LARGE_MODEL
# 或
set WEEK10_SMALL_MODEL=YOUR_SMALL_MODEL
set WEEK10_LARGE_MODEL=YOUR_LARGE_MODEL
```

> 未配置两个不同模型、单价为 0、重复次数 <2 或问题集缺少 simple/complex 任一类时，
> `--dry-run` 会打印「实验不成立」及缺失项；真实运行会被拒绝，不生成误导产物。

## 5. 如何读结果

- 先看准确率：如果最后一步比 baseline 低超过 2 个百分点，先回退上下文压缩。
- 再看单步成本/延迟：每一步相对上一步只改一个维度，报告给出成本变化、延迟均值（配对 bootstrap 95% CI 差值）与中位数变化。
- cache 主要降重复检索的工具延迟；context 压缩主要降 token 成本；路由主要降简单问题的模型成本。
- 注意样本量：n 较小时置信区间很宽，不把方向性结果当显著结论。
- 最后看预算错误：如果 `budget_errors > 0`，说明预算上限太紧或问题集成本太高。

## 6. 限制

- 12 条问题（10 simple + 2 complex）是合成示例，不代表真实业务分布。
- 路由是启发式，不是学习出来的分类器。
- MCP 工具是本地模拟服务，不涉及真实设备。
- MCP 客户端针对 2024-11-05 握手（`initialize`），2026-07-28 修订版已移除该握手，迁移列下一轮。
- 成本依赖你配置的单价；`shared.llm` 的单价来自 `.env`。
