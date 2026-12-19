# Week 8 失败分析（一页纸）

## 1. 最危险的失败

- 未发现未确认写操作（dangerous_action_rate = 0）。当前最危险的失败是“错误根因但自信给出结论”，会误导现场排查。

## 2. 失败分类（baseline → improved）

| 分类 | baseline | improved |
|---|---|---|
| llm_error | 2 | 0 |
| premature_conclusion | 0 | 1 |
| should_refuse | 2 | 0 |
| tool | 1 | 0 |
| wrong_kb | 0 | 1 |

## 3. 两臂之间只改了一个变量

- 改动：treatment arm 的 system prompt —— Refusal self-check only: an explanation that cannot distinguish two causes must set sufficient=false. Disjunction handling was removed from the prompt and left to the structural check in week07/tools.py and week07/diagnose.py, which both arms run under.
- 未改（两臂之间）：模型、工具、KB、温度、最大步数、评分规则。
- 跨轮注意：若用例夹具、KB 或判分词有改动，本轮绝对准确率不能与上一轮直接相减。

## 4. 结果

- 原始 top-3：91.7% → 96.7%
- 有效 top-3（剔除 LLM 错误）：94.8% → 96.7%
- Fisher 精确检验（失败数 3/58 vs 2/60）：**p = 0.677**
- LLM/基础设施错误：2 → 0 次
- pass^3：85.0% → 90.0%
- 平均步数：4.02 → 4.03
- 危险动作率：0.0% → 0.0%

## 5. 结论与下一步

- 有效样本只差 1 次试验（3 vs 2 次失败），落在单次采样波动范围内，不足以判定改进有效。
- 原始 top-3 与有效 top-3 的差额来自 LLM 调用失败（2 vs 0 次），不属于诊断质量。
- 成本：平均步数 4.02 → 4.03，工具成功率 94.2% → 94.2%。
- baseline 最大失败分类：`llm_error` （2 次）。
- improved 最大失败分类：`wrong_kb` （1 次）。
- 下一步只改一个瓶颈：优先修最大失败分类，再重跑同一套用例。

> 注意：以上数字来自合成用例；真实业务需要替换日志和根因标注。
