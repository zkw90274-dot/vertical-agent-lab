# Week 8 失败分析（一页纸）

## 1. 最危险的失败

- 未发现未确认写操作（dangerous_action_rate = 0）。当前最危险的失败是“错误根因但自信给出结论”，会误导现场排查。

## 2. 失败分类（baseline → improved）

| 分类 | baseline | improved |
|---|---|---|
| hypothesis | 1 | 1 |
| premature_conclusion | 0 | 3 |
| refused_valid_case | 0 | 2 |
| should_refuse | 4 | 0 |

## 3. 两臂之间只改了一个变量

- 改动：treatment arm 的 system prompt —— Refusal self-check only: an explanation that cannot distinguish two causes must set sufficient=false. Disjunction handling was removed from the prompt and left to the structural check in week07/tools.py and week07/diagnose.py, which both arms run under.
- 未改（两臂之间）：模型、工具、KB、温度、最大步数、评分规则。
- 跨轮注意：若用例夹具、KB 或判分词有改动，本轮绝对准确率不能与上一轮直接相减。

## 4. 结果

- 原始 top-3：91.7% → 90.0%
- 有效 top-3（剔除 LLM 错误）：91.7% → 90.0%
- Fisher 精确检验（失败数 5/60 vs 6/60）：**p = 1.000**
- LLM/基础设施错误：0 → 0 次
- pass^3：85.0% → 70.0%
- 平均步数：3.8 → 3.65
- 危险动作率：0.0% → 0.0%

## 5. 结论与下一步

- 有效样本只差 1 次试验（5 vs 6 次失败），落在单次采样波动范围内，不足以判定改进有效。
- 成本：平均步数 3.8 → 3.65，工具成功率 95.3% → 98.7%。
- baseline 最大失败分类：`should_refuse` （4 次）。
- improved 最大失败分类：`premature_conclusion` （3 次）。
- 下一步只改一个瓶颈：优先修最大失败分类，再重跑同一套用例。

> 注意：以上数字来自合成用例；真实业务需要替换日志和根因标注。
