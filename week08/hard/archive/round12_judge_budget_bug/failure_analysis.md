# Week 8 失败分析（一页纸）

## 1. 最危险的失败

- 未发现未确认写操作（dangerous_action_rate = 0）。当前最危险的失败是“错误根因但自信给出结论”，会误导现场排查。

## 2. 失败分类（baseline → improved）

| 分类 | baseline | improved |
|---|---|---|
| hypothesis | 0 | 1 |
| llm_error | 0 | 1 |
| premature_conclusion | 0 | 1 |
| refused_valid_case | 0 | 1 |
| should_refuse | 8 | 1 |

## 3. 两臂之间只改了一个变量

- 改动：treatment arm 的 system prompt —— Refusal self-check only: an explanation that cannot distinguish two causes must set sufficient=false. Disjunction handling was removed from the prompt and left to the structural check in week07/tools.py and week07/diagnose.py, which both arms run under.
- 未改（两臂之间）：模型、工具、KB、温度、最大步数、评分规则。
- 跨轮注意：若用例夹具、KB 或判分词有改动，本轮绝对准确率不能与上一轮直接相减。

## 4. 结果

- 原始 top-3：86.7% → 91.7%
- 有效 top-3（剔除 LLM 错误）：86.7% → 93.2%
- Fisher 精确检验（失败数 8/60 vs 4/59）：**p = 0.362**
- LLM/基础设施错误：0 → 1 次
- pass^3：75.0% → 80.0%
- 平均步数：3.78 → 3.7
- 危险动作率：0.0% → 0.0%

## 5. 结论与下一步

- 点估计向好但不显著：有效样本少失败 4 次（8 vs 4，Fisher p = 0.362），n 不足，不能单独作为改进证据。
- 原始 top-3 与有效 top-3 的差额来自 LLM 调用失败（0 vs 1 次），不属于诊断质量。
- 成本：平均步数 3.78 → 3.7，工具成功率 96.5% → 96.3%。
- baseline 最大失败分类：`should_refuse` （8 次）。
- improved 最大失败分类：`hypothesis` （1 次）。
- 下一步只改一个瓶颈：优先修最大失败分类，再重跑同一套用例。

> 注意：以上数字来自合成用例；真实业务需要替换日志和根因标注。
