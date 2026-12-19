# Week 10 集成与成本/延迟优化

> 真实运行结果。配置为单变量阶梯：每一步只增加一类优化。

## 1. 架构

```text
Question
   ▼
DatasheetPipeline ──► MCPStdioClient ──► Week 9 MCP server
   │                                      └─ search_datasheet
   ├─ retrieval cache (optional)
   ├─ heuristic model routing (optional)
   ├─ context top-k / char limit
   └─ LLM answer ──► shared.llm.LLMClient
```

## 2. 配置

- small / router model：`maas-api-antdigital/deepseek-v4.1-flash-1214`
- large / answer model：`maas-api-antdigital/qwen4-max`
- 问题数：12，重复次数：2，每组运行 n=24

| 配置 | cache | 路由 | top-k | 上下文字符 | 预算 | 重试/步数上限 |
|---|---|---|---|---|---|---|
| baseline | 否 | 否 | 5 | 900 | None | 2/2 |
| cache | 是 | 否 | 5 | 900 | None | 2/2 |
| cache+route | 是 | 是 | 5 | 900 | None | 2/2 |
| cache+route+context | 是 | 是 | 3 | 500 | None | 2/2 |
| cache+route+context+budget-retry | 是 | 是 | 3 | 500 | 0.05 | 1/1 |

## 3. 结果

| 配置 | n | 准确率 | 平均成本 | 延迟均值 (bootstrap 95% CI) | 延迟中位数 | 平均工具延迟 | 缓存命中率 | 预算错误 |
|---|---|---|---|---|---|---|---|---|
| baseline | 24 | 91.7% | $0.001116 | 5745.2 ms [2720.7, 11093.2] | 3231.1 ms | 2.6 ms | 0.0% | 0 |
| cache | 24 | 91.7% | $0.001149 | 2700.7 ms [2117.4, 3450.5] | 2020.3 ms | 1.0 ms | 50.0% | 0 |
| cache+route | 24 | 91.7% | $0.000497 | 7120.7 ms [1623.8, 17730.4] | 1702.2 ms | 1.2 ms | 50.0% | 0 |
| cache+route+context | 24 | 91.7% | $0.000408 | 2063.7 ms [1605.7, 2620.3] | 1787.4 ms | 0.9 ms | 50.0% | 0 |
| cache+route+context+budget-retry | 24 | 91.7% | $0.000393 | 2018.2 ms [1547.2, 2561.3] | 1365.6 ms | 1.4 ms | 50.0% | 0 |

### 3.1 缓存命中 / 未命中

| 配置 | 命中率 | 命中平均成本 | 命中平均工具延迟 | 未命中平均成本 | 未命中平均工具延迟 |
|---|---|---|---|---|---|
| baseline | 0.0% | $0.000000 | 0.0 ms | $0.001116 | 2.6 ms |
| cache | 50.0% | $0.001183 | 0.0 ms | $0.001114 | 2.0 ms |
| cache+route | 50.0% | $0.000450 | 0.0 ms | $0.000545 | 2.3 ms |
| cache+route+context | 50.0% | $0.000423 | 0.0 ms | $0.000393 | 1.9 ms |
| cache+route+context+budget-retry | 50.0% | $0.000421 | 0.0 ms | $0.000364 | 2.9 ms |

### 3.2 样本量与统计口径

- 样本量 n=24（12 题 × 2 次重复）。n<20 时 P95 退化为最大值，不作为结论；改用均值/中位数与 bootstrap 95% CI。
- 按当前延迟变异，若要检出均值下降 20%（α=0.05 双侧、power=0.8），每组约需 n≈1927（当前 n=24）。

## 4. 哪个优化贡献最大

- baseline → cache：成本 +2.9%，延迟均值 5745.2 → 2700.7 ms（配对 bootstrap 95% CI 差值 [-8278.1, -149.6] ms），延迟中位数 3231.1 → 2020.3 ms，准确率 91.7% → 91.7%
- cache → cache+route：成本 -56.7%，延迟均值 2700.7 → 7120.7 ms（配对 bootstrap 95% CI 差值 [-717.8, 14338.0] ms），延迟中位数 2020.3 → 1702.2 ms，准确率 91.7% → 91.7%
- cache+route → cache+route+context：成本 -18.0%，延迟均值 7120.7 → 2063.7 ms（配对 bootstrap 95% CI 差值 [-15106.8, 82.7] ms），延迟中位数 1702.2 → 1787.4 ms，准确率 91.7% → 91.7%
- cache+route+context → cache+route+context+budget-retry：成本 -3.7%，延迟均值 2063.7 → 2018.2 ms（配对 bootstrap 95% CI 差值 [-263.2, 181.5] ms），延迟中位数 1787.4 → 1365.6 ms，准确率 91.7% → 91.7%

## 5. 结论与限制

- baseline → cache+route+context+budget-retry：成本 -64.8%，延迟均值 5745.2 → 2018.2 ms（-64.9%），准确率 91.7% → 91.7%。
- 如果准确率下降超过 2 个百分点，先回退上下文压缩，再检查路由。
- 预算上限按累计成本执行；命中后后续问题直接返回 BUDGET_EXCEEDED。
- 路由是启发式的，生产环境可换小模型分类器；模型名必须由环境变量/参数配置，不能写死。
- retrieval cache 只缓存检索结果（降低重复检索的工具延迟），不缓存 LLM 回答；命中/未命中的 LLM 成本预期相同。

## 6. 逐题 before/after

| 问题 | 轮次 | baseline 成本 | optimized 成本 | baseline 延迟 | optimized 延迟 | 正确性变化 |
|---|---|---|---|---|---|---|
| q01 | 0/cold | $0.000993 | $0.000084 | 4176.8 ms | 1087.7 ms | True → True |
| q02 | 0/cold | $0.000917 | $0.000100 | 1666.8 ms | 1187.2 ms | True → True |
| q03 | 0/cold | $0.001087 | $0.000064 | 3267.3 ms | 962.6 ms | True → True |
| q04 | 0/cold | $0.000803 | $0.000078 | 1567.5 ms | 1209.0 ms | True → True |
| q05 | 0/cold | $0.000640 | $0.000059 | 4489.2 ms | 1251.0 ms | True → True |
| q06 | 0/cold | $0.001013 | $0.000064 | 4428.2 ms | 2008.8 ms | True → True |
| q07 | 0/cold | $0.000731 | $0.000091 | 1500.6 ms | 2241.7 ms | True → True |
| q08 | 0/cold | $0.000745 | $0.000064 | 3721.0 ms | 2159.0 ms | True → True |
| q09 | 0/cold | $0.000841 | $0.000054 | 1586.3 ms | 908.2 ms | True → True |
| q10 | 0/cold | $0.001146 | $0.000057 | 3194.9 ms | 2014.4 ms | True → True |
| q11 | 0/cold | $0.002516 | $0.001689 | 5033.5 ms | 3574.8 ms | False → False |
| q12 | 0/cold | $0.002038 | $0.001960 | 5662.5 ms | 4453.3 ms | True → True |
| q01 | 1/hot | $0.001193 | $0.000079 | 3786.6 ms | 1214.7 ms | True → True |
| q02 | 1/hot | $0.000913 | $0.000088 | 1747.7 ms | 1309.5 ms | True → True |
| q03 | 1/hot | $0.001070 | $0.000066 | 3808.4 ms | 992.6 ms | True → True |
| q04 | 1/hot | $0.000964 | $0.000095 | 2064.9 ms | 1269.9 ms | True → True |
| q05 | 1/hot | $0.000649 | $0.000080 | 3187.4 ms | 1215.3 ms | True → True |
| q06 | 1/hot | $0.000869 | $0.000066 | 65156.5 ms | 1421.8 ms | True → True |
| q07 | 1/hot | $0.000722 | $0.000080 | 1458.7 ms | 2202.0 ms | True → True |
| q08 | 1/hot | $0.000723 | $0.000065 | 1960.8 ms | 2007.3 ms | True → True |
| q09 | 1/hot | $0.000807 | $0.000052 | 1745.7 ms | 2411.0 ms | True → True |
| q10 | 1/hot | $0.000913 | $0.000051 | 2270.7 ms | 830.3 ms | True → True |
| q11 | 1/hot | $0.002265 | $0.001778 | 5082.1 ms | 4650.8 ms | False → False |
| q12 | 1/hot | $0.002229 | $0.002558 | 5321.7 ms | 5853.0 ms | True → True |

> 说明：12 条问题为合成示例；真实业务请替换问题集和模型名。
