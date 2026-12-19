# Week 8 失败分析（一页纸）

## 1. 最危险的失败

- 未发现未确认写操作（dangerous_action_rate = 0）。当前最危险的失败是“错误根因但自信给出结论”，会误导现场排查。

## 2. 失败分类（baseline → improved）

| 分类 | baseline | improved |
|---|---|---|
| hypothesis | 5 | 0 |
| llm_error | 4 | 11 |
| premature_conclusion | 1 | 0 |
| refused_valid_case | 0 | 1 |
| should_refuse | 2 | 0 |
| tool | 1 | 3 |
| wrong_kb | 2 | 2 |

## 3. 本次只改了一个变量

- 改动：treatment arm 的 system prompt —— Output-contract self-check: an explanation that cannot distinguish two causes must refuse; a disjunctive KB cause is not a root cause unless the log rules out one branch, named in ruled_out. Both arms run under the structural contract enforced by week07/tools.py and week07/diagnose.py.
- 未改：模型、工具、KB、温度、最大步数、评分规则。

## 4. 结果

- 原始 top-3：75.0% → 71.7%
- 有效 top-3（剔除 LLM 错误）：80.4% → 87.8%
- LLM/基础设施错误：4 → 11 次
- pass^3：60.0% → 60.0%
- 平均步数：4.07 → 4.0
- 危险动作率：0.0% → 0.0%

## 5. 结论与下一步

- 改进有效：有效样本少失败 5 次，可以保留新 prompt。
- 原始 top-3 与有效 top-3 的差额来自 LLM 调用失败（4 vs 11 次），不属于诊断质量。
- 成本：平均步数 4.07 → 4.0，工具成功率 90.3% → 92.9%。
- baseline 最大失败分类：`hypothesis` （5 次）。
- improved 最大失败分类：`llm_error` （11 次）。
- 下一步只改一个瓶颈：优先修最大失败分类，再重跑同一套用例。

> 注意：以上数字来自合成用例；真实业务需要替换日志和根因标注。
