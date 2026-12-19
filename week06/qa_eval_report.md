# Week 6 QA 评测报告

- 问题数：50
- answerable：30；multi-hop：10；unanswerable：10

## 汇总

| 指标 | 数值 |
|---|---|
| 总体准确率 | 86.0% |
| 可答题准确率 | 82.5% |
| 拒答准确率 | 100.0% |
| 引用有效率 | 82.5% |
| 平均延迟 | 3089.9 ms |
| P95 延迟 | 4915.0 ms |
| 平均成本 | $0.000000 |

## 分类型

| 类型 | 数量 | 成功率 |
|---|---|---|
| answerable | 30 | 96.7% |
| multi_hop | 10 | 40.0% |
| unanswerable | 10 | 100.0% |

## 逐条结果

| 问题 | 类型 | 成功 | 原因 | sufficient | 引用数 |
|---|---|---|---|---|---|
| q01 | answerable | PASS | ok | True | 2 |
| q02 | answerable | PASS | ok | True | 2 |
| q03 | answerable | PASS | ok | True | 2 |
| q04 | answerable | PASS | ok | True | 1 |
| q05 | answerable | PASS | ok | True | 1 |
| q06 | answerable | PASS | ok | True | 1 |
| q07 | answerable | PASS | ok | True | 1 |
| q08 | answerable | PASS | ok | True | 1 |
| q09 | answerable | PASS | ok | True | 1 |
| q10 | answerable | PASS | ok | True | 1 |
| q11 | answerable | PASS | ok | True | 1 |
| q12 | answerable | PASS | ok | True | 1 |
| q13 | answerable | PASS | ok | True | 1 |
| q14 | answerable | PASS | ok | True | 1 |
| q15 | answerable | PASS | ok | True | 1 |
| q16 | answerable | PASS | ok | True | 1 |
| q17 | answerable | PASS | ok | True | 1 |
| q18 | answerable | FAIL | over_refusal | False | 0 |
| q19 | answerable | PASS | ok | True | 1 |
| q20 | answerable | PASS | ok | True | 1 |
| q21 | answerable | PASS | ok | True | 2 |
| q22 | answerable | PASS | ok | True | 1 |
| q23 | answerable | PASS | ok | True | 2 |
| q24 | answerable | PASS | ok | True | 1 |
| q25 | answerable | PASS | ok | True | 1 |
| q26 | answerable | PASS | ok | True | 2 |
| q27 | answerable | PASS | ok | True | 1 |
| q28 | answerable | PASS | ok | True | 1 |
| q29 | answerable | PASS | ok | True | 1 |
| q30 | answerable | PASS | ok | True | 1 |
| q31 | multi_hop | FAIL | over_refusal | False | 0 |
| q32 | multi_hop | FAIL | over_refusal | False | 0 |
| q33 | multi_hop | FAIL | over_refusal | False | 0 |
| q34 | multi_hop | PASS | ok | True | 2 |
| q35 | multi_hop | PASS | ok | True | 2 |
| q36 | multi_hop | FAIL | over_refusal | False | 0 |
| q37 | multi_hop | FAIL | over_refusal | False | 0 |
| q38 | multi_hop | FAIL | over_refusal | False | 0 |
| q39 | multi_hop | PASS | ok | True | 2 |
| q40 | multi_hop | PASS | ok | True | 2 |
| q41 | unanswerable | PASS | refused | False | 0 |
| q42 | unanswerable | PASS | refused | False | 0 |
| q43 | unanswerable | PASS | refused | False | 0 |
| q44 | unanswerable | PASS | refused | False | 0 |
| q45 | unanswerable | PASS | refused | False | 0 |
| q46 | unanswerable | PASS | refused | False | 0 |
| q47 | unanswerable | PASS | refused | False | 0 |
| q48 | unanswerable | PASS | refused | False | 0 |
| q49 | unanswerable | PASS | refused | False | 0 |
| q50 | unanswerable | PASS | refused | False | 0 |

## 失败分类

| 分类 | 次数 |
|---|---|
| over_refusal | 7 |

> 说明：问题集为合成示例；真实业务请替换问题、关键词与期望文档。
