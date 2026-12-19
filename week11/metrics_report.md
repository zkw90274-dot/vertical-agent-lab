# Week 11 服务指标报告

- 数据源：`week11/sample_service.log`
- 请求数：5

## 汇总

| 指标 | 数值 |
|---|---|
| 已回答 | 3 |
| 拒答 | 1 |
| 错误 | 1 |
| 成功率 | 60.0% |
| 错误率 | 20.0% |
| 拒答率 | 20.0% |
| 平均成本 | $0.000820 |
| P95 延迟 | 30000.0 ms |

## 错误分类

| 错误 | 次数 |
|---|---|
| LLMError: request timed out | 1 |

## 最近请求

| trace_id | sufficient | 引用数 | 成本 | 延迟 | 错误 |
|---|---|---|---|---|---|
| sample01 | True | 2 | $0.001200 | 120.5 ms | - |
| sample02 | True | 1 | $0.000800 | 95.0 ms | - |
| sample03 | False | 0 | $0.000600 | 80.0 ms | - |
| sample04 | False | 0 | $0.000000 | 30000.0 ms | LLMError: request timed out |
| sample05 | True | 3 | $0.001500 | 150.0 ms | - |

> 说明：本报告由 trace JSONL 生成；sample_service.log 是合成样例。
