# Week 12 评测汇总

| 领域 | 指标 | 数值 | 来源 | 状态 |
|---|---|---|---|---|
| RAG 检索 | top-1 准确率 | 65.0% | `week05/retrieval_eval.md` | sample dataset |
| RAG 检索 | top-5 准确率 | 95.0% | `week05/retrieval_eval.md` | sample dataset |
| RAG 检索 | MRR | 0.7917 | `week05/retrieval_eval.md` | sample dataset |
| 服务指标 | 请求数 | 5 | `week11/metrics_report.md` | sample log |
| 服务指标 | 成功率 | 60.0% | `week11/metrics_report.md` | sample log |
| 服务指标 | 错误率 | 20.0% | `week11/metrics_report.md` | sample log |
| 服务指标 | P95 延迟 | 30000.0 ms | `week11/metrics_report.md` | sample log |
| 服务指标 | 平均成本 | 0.000820 USD | `week11/metrics_report.md` | sample log |
| Week 6 QA | 总体准确率 | 86.0% | `week06/qa_eval_report.md` | real run |
| Week 6 QA | 可答题准确率 | 82.5% | `week06/qa_eval_report.md` | real run |
| Week 6 QA | 拒答准确率 | 100.0% | `week06/qa_eval_report.md` | real run |
| Week 6 QA | 引用有效率 | 82.5% | `week06/qa_eval_report.md` | real run |
| Week 6 QA | P95 延迟 | 4915.0 ms | `week06/qa_eval_report.md` | real run |
| Week 7 诊断 | top-1 准确率 | 100.0% | `week07/diagnosis_eval.md` | real run |
| Week 7 诊断 | top-3 准确率 | 100.0% | `week07/diagnosis_eval.md` | real run |
| Week 7 诊断 | 平均步数 | 3.62 | `week07/diagnosis_eval.md` | real run |
| Week 7 诊断 | 写操作尝试 | 0 | `week07/diagnosis_eval.md` | real run |
| Week 7 诊断 | KB 命中率 | 100.0% | `week07/diagnosis_eval.md` | real run |
| Week 7 诊断 | 拒答准确率 | 100.0% | `week07/diagnosis_eval.md` | real run |
| Week 7 诊断 | pass^k（每次都过） (k=3) | 95.8% | `week07/pass_k.md` | real run |
| Week 7 诊断 | pass@k（至少过一次） (k=3) | 100.0% | `week07/pass_k.md` | real run |
| Week 8 消融 | 完整评测结果 | 已生成 | `week08/eval_report.md` | ready |
| Week 8 难例集 | 完整评测结果 | 已生成 | `week08/hard/eval_report.md` | ready |
| Week 10 成本/延迟 | 完整评测结果 | 待真实运行（CSV 无数据行，未真实运行） | `week10/cost_latency.csv` | pending |

## 待真实运行

- Week 10 成本/延迟：`week10/cost_latency.csv`

> 说明：Week 5 / Week 11 的数字来自合成样例；Week 6 / Week 7 是真实运行结果；
> Week 7 的 top-1 只来自单次运行；抖动见 `week07/pass_k.md`（同一套用例跑 3 次的 pass^3 低于单次平均）。
> Week 7 的评测集已重做：关键词不再出现在日志里，退化基线（复印日志）top-1 = 0.0%，见 `week07/baseline_report.md`。
> Week 8 主集两轮：准确率差异不显著（p ≈ 0.50），唯一稳定的差异是 improved 多约 14% 步数，见 `week08/README.md` 与 `week08/eval_runs/`；根目录 `eval_report.md` 为 run1（run2 报告在 2026-12-14 的误覆盖中丢失，原始 `eval_runs/run2.log` 仍在）。
> Week 8 难例集（20 条）：v1 七轮 + v2 九轮（round 8–11、13–17；round 12 作废）。round 7 单轮 75.0% → 90.0%（p=0.053）；round 8 修夹具/判分词后两臂均 90.0%（p=1.0），+15.0 未复现；round 9 补 KB-107 写保护支路后 88.3% vs 91.7%（p=0.762），round 10 判分 v3 后两臂均 93.3%（p=1.0）；round 11 补 KB-107 时钟支路后 91.7% vs 90.0%（p=1.0）；round 13 判分 v4 语义裁决后 88.3% vs 93.3%（p=0.529）；round 14 hard01 夹具 v3 后 90.0% vs 95.0%（p=0.491）；round 15 KB-102 作用域后 90.0% vs 95.0%（p=0.491，机械 86.7% vs 93.3%）；round 16 hard17 夹具 v4 后两臂均 93.3%（p=1.0，机械 90.0% vs 93.3%），两臂剩余失败全部落在拒答边界，42 次可诊断试验两臂 0 失败；round 17 回退 KB-102 后原始 91.7% vs 96.7%（p=0.439）、有效 94.8% vs 96.7%（p=0.677），baseline 2 次 LLM 超时放大了原始差；hard14 回归消失（两臂 3/3），hard10 两臂 2/3。round 8–11、13–17 九轮都没有显著净改进，错误结构持续转移。试验层合并存在伪重复：ICC≈0.31–0.41，v1 case 层 13/20 vs 9/20（p=0.344），拒答 4/6 vs 2/6（p=0.567）；round 9 case 层 5/20 vs 4/20（McNemar p=1.0）；round 11 case 层 3/20 vs 6/20（McNemar p=0.375）；round 13 case 层 5/20 vs 3/20（McNemar p=0.625）；round 14 case 层 4/20 vs 3/20（McNemar p=1.0）；round 15 case 层 5/20 vs 3/20（McNemar p=0.688）；round 16 case 层 2/20 vs 2/20（McNemar p=1.0）；round 17 case 层 3/20 vs 2/20（McNemar p=1.0）。见 `week08/hard/audit/statistics_audit.md` 与 `kb107_hard06_fix.md`。
> Week 10 保持 pending：真实运行尚未完成（前置条件见 `week10/README.md` 的 U2：两个不同模型、真实非零输入/输出单价）。即使 `week10/cost_latency.csv` 有数据行，若缺少 `week10/experiment_meta.json`、单价或平均成本为 0、缓存命中率为 0、模型路由未同时调用 small/large，`week12/eval_summary.py` 仍判 pending。
