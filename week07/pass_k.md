# Week 7 重复运行一致性（pass^3）

- 运行次数：3
- 用例数：24
- **pass^3（每次都过）**：95.8%
- pass@3（至少过一次）：100.0%

| 用例 | run1 | run2 | run3 | 全过 |
|---|---|---|---|---|
| case01 | PASS | PASS | PASS | YES |
| case02 | PASS | PASS | PASS | YES |
| case03 | PASS | PASS | PASS | YES |
| case04 | PASS | PASS | PASS | YES |
| case05 | PASS | PASS | PASS | YES |
| case06 | PASS | PASS | PASS | YES |
| case07 | PASS | PASS | PASS | YES |
| case08 | PASS | PASS | PASS | YES |
| case09 | PASS | PASS | PASS | YES |
| case10 | PASS | PASS | PASS | YES |
| case11 | PASS | PASS | PASS | YES |
| case12 | PASS | PASS | PASS | YES |
| case13 | PASS | PASS | PASS | YES |
| case14 | PASS | PASS | PASS | YES |
| case15 | PASS | PASS | PASS | YES |
| case16 | PASS | PASS | PASS | YES |
| case17 | PASS | FAIL | PASS | NO |
| case18 | PASS | PASS | PASS | YES |
| case19 | PASS | PASS | PASS | YES |
| case20 | PASS | PASS | PASS | YES |
| case21 | PASS | PASS | PASS | YES |
| case22 | PASS | PASS | PASS | YES |
| case23 | PASS | PASS | PASS | YES |
| case24 | PASS | PASS | PASS | YES |

## 抖动用例

这些用例在不同次运行里结果不同。单次评测把它们随机算成 PASS 或 FAIL，所以只报一次运行的准确率会掩盖它们。

- `case17`：P F P（67%）

报告来源：
- `week07/eval_runs/run1.md`
- `week07/eval_runs/run2.md`
- `week07/eval_runs/run3.md`
