# Week 10 预检报告（无 LLM）

> 本报告只验证消融设计与管线逻辑，**不是** 真实运行（调用模型）的成本/延迟结果。

- 配置：baseline, cache, cache+route, cache+route+context, cache+route+context+budget-retry
- 检查项：12
- 通过：12
- 失败：0

## 逐项结果

| 检查 | 结果 | 说明 |
|---|---|---|
| ablation:baseline->cache | PASS | expected ['use_cache'], got ['use_cache'] |
| ablation:cache->cache+route | PASS | expected ['route_small_model'], got ['route_small_model'] |
| ablation:cache+route->cache+route+context | PASS | expected ['context_char_limit', 'context_top_k'], got ['context_char_limit', 'context_top_k'] |
| ablation:cache+route+context->cache+route+context+budget-retry | PASS | expected ['max_budget_usd', 'max_retries', 'max_tool_calls'], got ['max_budget_usd', 'max_retries', 'max_tool_calls'] |
| optimization-direction | PASS | context/retries/steps shrink; budget set |
| cache | PASS | 1 tool call for 2 runs (cold miss + hot hit), hit rate 50% |
| budget | PASS | spend stops at cap |
| retry | PASS | recovered on second attempt |
| routing | PASS | simple->SMALL, complex->LARGE |
| metrics-math | PASS | accuracy/cost/mean/median/ci/p95/cache correct |
| before-after | PASS | signed deltas correct |
| question-mix | PASS | simple=10, complex=2 |

## 这能证明什么、不能证明什么

**能证明**：

- 每一步消融只改了声明的维度，结果可归因。
- 缓存冷/热重复可命中，预算、重试、路由、指标、before/after 的计算逻辑正确。
- 问题集同时包含 simple 与 complex 题，路由分支可被触发。

**不能证明**：

- 成本或延迟真的下降 20%（需要真实 API 与真实模型单价）。
- 少量样本下延迟差异统计显著（报告改用中位数/均值 + bootstrap 区间，并注明所需样本量）。
- 路由启发式在真实问题上足够准（需要真实问题集）。
- 缩短上下文不会损失准确率（需要真实评测）。
