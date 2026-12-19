# Week 04：评测 harness + pass^k

**目标**：从“看起来能跑”变成“可测量地可靠”。

## 交付物

- eval.py：run_once + pass_hat_k
- tasks.jsonl：20 条任务
- eval_report.md：成功率/pass^5/成本/延迟
- eval_baseline.json

## 验收标准

- [ ] 结果可复现
- [ ] 算了 pass^5，不只跑一次
- [ ] 每个失败有 trace 和分类

## 参考实现（建议先自己写一遍，再看）

- `eval.py`：加载 JSONL 任务、规则评分（contains / numeric / tool_used / no_tool / all_of / any_of）、`run_eval` + `pass^k`、汇总指标、失败分类、Markdown 报告、baseline 保存/对比
- `tasks.jsonl`：20 条合成任务，覆盖计算、时间、文件搜索、多步、无工具、安全
- `sandbox/notes.md`、`sandbox/errata.log`：给搜索任务用的本地样例数据
- `tests/test_week04_eval.py`：18 条离线测试，不联网

```bash
# 只校验任务文件，不调用模型
python week04/eval.py --dry-run

# 先小规模试跑（3 条 × 1 次）
python week04/eval.py --k 1 --limit 3

# 正式评测（20 条 × 5 次 = 100 次 Agent 运行，会产生费用）
python week04/eval.py --k 5

# 不保存 baseline / 不对比旧 baseline
python week04/eval.py --k 5 --no-save --no-compare
```

输出：

- `week04/eval_report.md`：汇总指标 + 分任务 + 失败分类
- `week04/eval_baseline.json`：本次结果，供下次对比

> 任务集是合成的，目的是演示评测流程，不代表真实业务效果。请用你自己的 50–200 条业务任务替换。
> 20 × 5 = 100 次 Agent 运行，可能产生明显费用；先用 `--limit 3 --k 1` 验证链路。

## 工作区

本周代码放在 `week04/`。公共代码放 `shared/`。

详细任务与常见坑见 `../docs/PLAN.md` 的 Week 4。

> 先写测试/评测，再写实现；每周日更新 `../docs/LOG.md`。
