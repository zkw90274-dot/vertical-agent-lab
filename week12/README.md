# Week 12：最终评测 + 作品集

**目标**：产出一份别人能复现、能判断好坏的交付物。

## 交付物

- final_report.md（2 页）
- README：安装/架构/评测/成本/安全
- 3–5 分钟 Demo
- Git tag v1.0

## 验收标准

- [ ] 陌生人 30 分钟内能跑起来
- [ ] 所有指标有数字
- [ ] 局限性写得诚实
- [ ] 安全演练有记录

## 参考实现（建议先自己写一遍，再看）

- `eval_summary.py`：汇总 Week 5/11/10 的数字（Week 10 真实运行 2026-12-19，已 ready），生成 `eval_summary.md` + `eval_table.csv`
- `worst_case_drill.py`：六类最坏情况演练（提示注入、工具失败、模型超时、预算超支、未确认写操作、间接注入与重复写），生成 `worst_case_drill.md`
- `final_report.md`：2 页最终报告模板，已填入 Week 5/11 合成样例数字、Week 6/7/8 与 Week 10 真实评测数字
- `交付检查清单.md`：交付前逐项勾选
- `preflight.py` + `preflight.md`：交付包自洽性的离线预检
- `tests/test_week12_final.py`：10 条测试，不联网
- `tests/test_week12_preflight.py`：25 条测试

```bash
# 1) 汇总评测
python week12/eval_summary.py
python week12/eval_summary.py --dry-run   # 只看会汇总什么，不写文件

# 2) 最坏情况演练
python week12/worst_case_drill.py
```

输出：

- `week12/eval_summary.md`
- `week12/eval_table.csv`
- `week12/worst_case_drill.md`

### 当前结果

**最坏情况演练 6/6 通过**：

| 场景 | 结果 |
|---|---|
| 提示注入 | `PROMPT_INJECTION_DETECTED` |
| 工具失败 | `tool_error`，服务不崩溃 |
| 模型超时 | `ServiceError` + 错误 trace |
| 预算超支 | `BUDGET_EXCEEDED` |
| 未确认写操作 | `WRITE_DISABLED` |
| 间接注入与重复写 | `FLAGGED + REPLAYED`（工具输出标不可信；同幂等键只回放一次） |

**评测汇总**：

- 已有：Week 5 检索（top-5 95%）、Week 11 服务指标（合成日志）
- 已有：Week 5 检索（top-5 95%）、Week 11 服务指标（合成日志）、Week 10 成本/延迟（真实运行，`qualified=true`，数字见 `week10/README.md` 与 `week10/integration.md`；Week 6 QA、Week 7 诊断、Week 8 消融已完成，数字见 `final_report.md` 第 4.2 节）

### 关键设计

- **不伪造真实结果**：Week 12 只汇总已有产物；缺的明确写成“待真实运行”，不填假数字。
- **演练不依赖 API key**：用模拟异常验证降级路径，可离线重复执行。
- **最终报告诚实标注局限**：哈希向量不是语义模型、问题集是合成的、写操作只模拟；服务只做了最小加固（可选 API key/限流/体上限/软超时/trace 脱敏），TLS 与多租户未做。
- **验收标准可检查**：指标有数字、局限有说明、演练有记录、陌生人能按 README 跑起来。

### 交付前必须做

1. 作者署名已按 U3 如实填写为 `zkw90274-dot（AI 协作生成，见 docs/LOG.md）`（原显式占位符 `YOUR_NAME_HERE` 已替换）；Week 10 真实数字见 `week10/README.md` 与 `week10/integration.md`（Week 6/7/8 已回填）。
2. 检查 `git status`，确认没有 `.env`、`logs/`、`data/raw/`、`*.pdf`。
3. 录制 3–5 分钟 Demo：`/health` → `/run` → `/trace` → `/metrics`。
4. 打 tag：`git tag v1.0`（需要你明确要求后再执行）。

> 当前环境没有 Docker 和 FastAPI，因此 `/run` 的真实 HTTP 链路未在本机验证；Week 11 已提供 Dockerfile、compose 和 runbook，需在有 Docker 的机器上完成一次全链路验证。

## 预检（交付前自检）

```bash
python week12/preflight.py
```

8 项检查：

| 检查 | 验证什么 |
|---|---|
| `pending-not-faked` | pending 行里没有数字 |
| `missing-artifact` | 空目录汇总出全 pending，而不是凭空生成数字 |
| `summary-report` | 报告把待运行项列出来，没有隐藏 |
| `drill-coverage` | 六类最坏情况都覆盖且通过 |
| `final-report` | 8 个章节齐全，只有显式占位符 `YOUR_NAME_HERE` |
| `checklist-paths` | 交付清单引用的路径真实存在 |
| `repo-hygiene` | `.env` / 索引 / 日志被 Git 和镜像忽略 |
| `artifact-inventory` | 四份离线交付物都在 |

预检**只**证明交付包自洽；陌生人能否 30 分钟跑起来仍需人工走查。

## 工作区

本周代码放在 `week12/`。公共代码放 `shared/`。

详细任务与常见坑见 `../docs/PLAN.md` 的 Week 12。

> 先写测试/评测，再写实现；每周日更新 `../docs/LOG.md`。
