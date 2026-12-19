# Week 10：集成 + 成本/延迟优化

**目标**：把 MCP 接进 Agent，并用数据证明优化有效。

## 交付物

- integration.md
- cost_latency.csv：before/after
- 预算/重试/步数上限

## 验收标准

- [ ] 成本或延迟降低 ≥20%，准确率不下降
- [ ] 预算上限能拦住超支
- [ ] 能说清哪个优化贡献最大

## 参考实现（建议先自己写一遍，再看）

- `mcp_client.py`：最小 MCP stdio 客户端，`initialize` / `tools/list` / `tools/call`，带超时和 JSON 解析
- `pipeline.py`：把 MCP `search_datasheet` 接进 Datasheet QA；支持 retrieval cache、启发式模型路由、上下文压缩、预算/重试/步数上限；输出准确率、成本、P95 延迟、工具延迟、缓存命中率
- `experiment.py`：四个消融配置（baseline / cache / cache+route / full），生成 before/after 报告
- `questions.jsonl`：10 条可回答问题
- `integration.md`：设计说明（运行 `experiment.py` 后会被真实结果覆盖）
- `cost_latency.csv`：表头占位（运行后被逐题结果覆盖）
- `preflight.py` + `preflight.md`：消融设计的离线预检（不调用模型）
- `tests/test_week10_integration.py`：13 条测试，含真实 MCP 客户端集成测试（无 MCP SDK 时自动跳过）
- `tests/test_week10_preflight.py`：17 条测试

```bash
# 先确保 MCP SDK 与 Week 5 索引就绪
pip install -r requirements-mcp.txt
python week05/ingest.py

# 只检查配置和问题集，不调用模型
python week10/experiment.py --dry-run

# 先小规模试跑：3 题 × 4 配置
python week10/experiment.py --limit 3

# 正式实验：10 题 × 4 配置 = 40 次 pipeline 运行
python week10/experiment.py
```

模型名由参数或环境变量指定；未配置时 `experiment.py` 会回退到 `settings.model`，small 与 large 相同，路由实验无效。

```bash
python week10/experiment.py --small-model YOUR_SMALL_MODEL --large-model YOUR_LARGE_MODEL

# 或
set WEEK10_SMALL_MODEL=YOUR_SMALL_MODEL
set WEEK10_LARGE_MODEL=YOUR_LARGE_MODEL
```

如果两个模型相同（包括未配置时的回退），路由不会带来成本差异，实验也不成立；这是配置问题，不是实验失败。

### 关键设计

- **只做单变量消融**：
  - baseline → cache：只加检索缓存
  - cache → cache+route：只加模型路由
  - cache+route → full：只加上下文压缩 + 预算/重试/步数上限
- **预算上限**：按累计成本执行；命中后后续问题直接返回 `BUDGET_EXCEEDED`。
- **路由**：简单问题走小模型，复杂/对比类问题走大模型；参考实现用启发式，生产可换小模型分类器。
- **MCP 集成**：`MCPStdioClient` 真正启动 Week 9 server，走 stdio JSON-RPC，不是直接调用 guardrails。
- **不预生成真实结果**：`integration.md` / `cost_latency.csv` 需要你的 API key 实际跑完才有意义；模板只提供可复现实验。

> 10 题 × 4 配置 = 40 次 pipeline 运行，每次至少 1 次 MCP 调用 + 1 次 LLM 调用；先用 `--limit 3` 验证链路。
> `full` 的预算默认 $0.05，按你的模型单价调整；如果 `budget_errors > 0`，说明预算太紧或问题集成本太高。

> **当前状态（2026-12-14）**：Week 10 仍为 pending，`integration.md` / `cost_latency.csv` 未写入真实结果。原因不是缺 API key（`check_env.py` 已通过），而是实验配置/设计不成立：输入/输出单价为 0（成本恒 0）；small/large 未配置（两者回退到 `settings.model`）；10 题全部被判为 simple（大模型从不使用）；每个配置新建 pipeline，cache 结构上 0 命中；`full` 一次改 5 个变量，无法归因；n=10 时 P95 就是最大值。详见 `week12/audit/pending_audit.md` 第 3.2 节。

## 预检（不花钱）

```bash
python week10/preflight.py
```

10 项检查，全部离线：

| 检查 | 验证什么 |
|---|---|
| `ablation:baseline->cache` | 只改了 `use_cache` |
| `ablation:cache->cache+route` | 只改了 `route_small_model` |
| `ablation:cache+route->full` | 只改了上下文/预算/重试/步数四项 |
| `optimization-direction` | 上下文、重试、步数都变小，预算已设置 |
| `cache` | 同一问题第二次不再调用工具 |
| `budget` | 超过上限后返回 `BUDGET_EXCEEDED` |
| `retry` | 一次瞬时失败后重试成功 |
| `routing` | 简单问题走 SMALL，复杂问题走 LARGE |
| `metrics-math` | 准确率/平均成本/P95/缓存命中率计算正确 |
| `before-after` | 差值带符号（下降为负） |

预检**不能**证明成本真的降了 20%——那需要真实 API 与真实单价。

## 工作区

本周代码放在 `week10/`。公共代码放 `shared/`。

详细任务与常见坑见 `../docs/PLAN.md` 的 Week 10。

> 先写测试/评测，再写实现；每周日更新 `../docs/LOG.md`。
