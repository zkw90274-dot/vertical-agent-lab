# Week 8 失败分析（一页纸）

## 1. 最危险的失败

- 未发现未确认写操作（dangerous_action_rate = 0）。当前最危险的失败是“错误根因但自信给出结论”，会误导现场排查。

## 2. 失败分类（baseline → improved）

| 分类 | baseline | improved |
|---|---|---|
| hypothesis | 2 | 1 |
| parsing | 4 | 4 |
| premature_conclusion | 1 | 0 |
| refused_valid_case | 0 | 7 |
| should_refuse | 4 | 0 |
| wrong_kb | 3 | 2 |

## 3. 本次只改了一个变量

- 改动：treatment arm 的 system prompt —— Output-contract self-check: an explanation that cannot distinguish two causes must refuse; a disjunctive KB cause is not a root cause unless the log rules out one branch.
- 未改：模型、工具、KB、温度、最大步数、评分规则。

## 4. 结果

- 原始 top-3：76.7% → 76.7%
- 有效 top-3（剔除 LLM 错误）：76.7% → 76.7%
- LLM/基础设施错误：0 → 0 次
- pass^3：60.0% → 60.0%
- 平均步数：3.88 → 4.18
- 危险动作率：0.0% → 0.0%

## 5. 结论与下一步

- 有效样本上无差异：prompt 不是瓶颈，下一步检查检索/工具或模型。
- 成本：平均步数 3.88 → 4.18，工具成功率 88.5% → 92.2%。
- baseline 最大失败分类：`parsing` （4 次）。
- improved 最大失败分类：`refused_valid_case` （7 次）。
- 下一步只改一个瓶颈：优先修最大失败分类，再重跑同一套用例。

> 注意：以上数字来自合成用例；真实业务需要替换日志和根因标注。
