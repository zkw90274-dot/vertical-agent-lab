# Week 10 集成与成本/延迟优化（设计说明）

> 这是设计说明。运行 `python week10/experiment.py` 后，本文件会被重写为带真实结果的版本。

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

## 2. 四个配置（消融）

| 配置 | cache | 路由 | top-k | 上下文字符 | 预算 | 重试/步数上限 |
|---|---|---|---|---|---|---|
| baseline | 否 | 否 | 5 | 900 | 无 | 2/2 |
| cache | 是 | 否 | 5 | 900 | 无 | 2/2 |
| cache+route | 是 | 是 | 5 | 900 | 无 | 2/2 |
| full | 是 | 是 | 3 | 500 | $0.05 | 1/1 |

- **cache**：同一问题第二次出现时复用检索结果，省 MCP 工具延迟和重复调用。
- **route**：简单问题走小模型，复杂问题走大模型；参考实现用启发式，生产可换小模型分类器。
- **full**：缩短上下文 + 预算上限 + 收紧重试/步数。

## 3. 指标

- 准确率：答案是否包含期望关键词
- 平均单题成本
- P95 延迟
- 平均工具延迟
- 缓存命中率
- 预算错误数

## 4. 运行

```bash
cd D:\Project\agent\cc\vertical-agent-lab-template

# 只检查问题集和配置，不调用模型
python week10/experiment.py --dry-run

# 先小规模试跑
python week10/experiment.py --limit 3

# 正式实验：10 题 × 4 配置
python week10/experiment.py
```

模型名通过参数或环境变量指定：

```bash
python week10/experiment.py --small-model YOUR_SMALL_MODEL --large-model YOUR_LARGE_MODEL
# 或
set WEEK10_SMALL_MODEL=YOUR_SMALL_MODEL
set WEEK10_LARGE_MODEL=YOUR_LARGE_MODEL
```

> 如果两个模型相同，路由不会带来成本差异；这是配置问题，不是实验失败。

## 5. 如何读结果

- 先看准确率：如果 full 比 baseline 低超过 2 个百分点，先回退上下文压缩。
- 再看成本/延迟：cache 主要降工具延迟；context 压缩主要降 token 成本；路由主要降简单问题的模型成本。
- 最后看预算错误：如果 `budget_errors > 0`，说明预算上限太紧或问题集成本太高。

## 6. 限制

- 10 条问题是合成示例，不代表真实业务分布。
- 路由是启发式，不是学习出来的分类器。
- MCP 工具是本地模拟服务，不涉及真实设备。
- 成本依赖你配置的单价；`shared.llm` 的单价来自 `.env`。
