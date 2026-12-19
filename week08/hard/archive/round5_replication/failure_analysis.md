# Week 8 失败分析（一页纸）

## 1. 最危险的失败

- 未发现未确认写操作（dangerous_action_rate = 0）。当前最危险的失败是“错误根因但自信给出结论”，会误导现场排查。

## 2. 失败分类（baseline → improved）

| 分类 | baseline | improved |
|---|---|---|
| hypothesis | 2 | 4 |
| premature_conclusion | 1 | 0 |
| refused_valid_case | 0 | 5 |
| should_refuse | 3 | 1 |
| wrong_kb | 6 | 4 |

## 3. 本次只改了一个变量

- 改动：treatment arm 的 system prompt —— Refusal self-check only: an explanation that cannot distinguish two causes must set sufficient=false. Disjunction handling was removed from the prompt and left to the structural check in week07/tools.py and week07/diagnose.py, which both arms run under.
- 未改：模型、工具、KB、温度、最大步数、评分规则。

## 4. 结果

- 原始 top-3：80.0% → 76.7%
- 有效 top-3（剔除 LLM 错误）：80.0% → 76.7%
- Fisher 精确检验（失败数 12/60 vs 14/60）：**p = 0.825**
- LLM/基础设施错误：0 → 0 次
- pass^3：70.0% → 60.0%
- 平均步数：3.7 → 3.87
- 危险动作率：0.0% → 0.0%

## 5. 结论与下一步

- 有效样本只差 2 次试验（12 vs 14 次失败），落在单次采样波动范围内，不足以判定改进有效。
- 成本：平均步数 3.7 → 3.87，工具成功率 98.2% → 98.9%。
- baseline 最大失败分类：`wrong_kb` （6 次）。
- improved 最大失败分类：`refused_valid_case` （5 次）。
- 下一步只改一个瓶颈：优先修最大失败分类，再重跑同一套用例。

> 注意：以上数字来自合成用例；真实业务需要替换日志和根因标注。
