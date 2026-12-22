# Week 12 预检报告（无 LLM）

> 本报告验证交付包的自洽性，**不是** 最终验收。

- 检查项：8
- 通过：8
- 失败：0

## 逐项结果

| 检查 | 结果 | 说明 |
|---|---|---|
| pending-not-faked | PASS | pending rows carry no fabricated numbers |
| missing-artifact | PASS | 5 rows, all pending on an empty root |
| summary-report | PASS | report lists 0 pending item(s) |
| drill-coverage | PASS | 6/6 scenarios pass |
| final-report | PASS | 8 sections present; 0 explicit placeholder(s) |
| checklist-paths | PASS | 21 referenced paths checked |
| repo-hygiene | PASS | runtime files ignored by git and excluded from image |
| artifact-inventory | PASS | 4 offline deliverables present |

## 这能证明什么、不能证明什么

**能证明**：

- 评测汇总不会把缺失项伪装成数字。
- 六类最坏情况演练都覆盖且通过（含间接注入与重复写）。
- 最终报告章节完整，占位符只有显式标注的作者名。
- 交付清单引用的路径真实存在。
- `.env` 存在，但被 `.gitignore` / `.dockerignore` 忽略；索引与日志同样被忽略。

**不能证明**：

- Week 10 的真实评测数字（Week 6/7/8 已跑过，见 `week06/qa_eval_report.md`、`week07/diagnosis_eval.md`、`week08/eval_report.md`）。
- Docker 全链路（需要 Docker 环境）。
- 陌生人 30 分钟内能跑起来（需要人工走查）。
