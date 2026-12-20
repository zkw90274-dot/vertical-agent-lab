# Week 12 交付文档修复报告

> **历史文档（2026-12-14）**：本文记录当时修过的文档不一致；后续状态以 `docs/VERIFICATION.md` 与当前仓库文件为准。

- **日期**：2026-12-14
- **依据**：`week12/audit/pending_audit.md` 的 D01–D22 清单与第 3.2 / 6.1 节
- **范围**：只改有确凿证据的事实性不一致；未改代码逻辑，未做风格改写
- **约束执行**：未修改 `week08/` 任何文件；未修改 `week12/eval_summary.py` / `eval_summary.md`；未运行 `week10/experiment.py`；未执行 git 操作；未读取或输出 `.env` 的值；未填写 `YOUR_NAME_HERE`

---

## 1. 改动文件清单

| # | 文件 | 对应项 |
|---|---|---|
| 1 | `week12/交付检查清单.md` | D02、D03、D04、D05、D06 |
| 2 | `week12/final_report.md` | D09/D10（4.2 节、第 5/8 节） |
| 3 | `week12/README.md` | D07、D08 |
| 4 | `README.md`（根） | D15、D19 |
| 5 | `week06/README.md` | D16 |
| 6 | `week09/README.md` | D17 |
| 7 | `week10/README.md` | D18 |
| 8 | `week12/preflight.py` | D12、D13 |
| 9 | `week12/preflight.md` | 重新生成（同时修复 D11） |

---

## 2. 逐项改动（前 → 后）

### 2.1 `week12/交付检查清单.md`

| 编号 | 位置 | 改动前 | 改动后 |
|---|---|---|---|
| D02 | :86 | `` `183 passed, 1 skipped`（FastAPI 未装时跳过 1 条） `` | `` `304 passed, 0 failed, 1 skipped`（1 条 skip 因 `fastapi` 未安装） `` |
| D02 | :405（一页纸验收表） | `183 passed` | `304 passed, 0 failed, 1 skipped` |
| D03 | :93 | `python week05/retrieval_eval.py` | `python week05/eval_retrieval.py` |
| D04 | :168 | `### 3.2 Week 7：20 例诊断` | `### 3.2 Week 7：24 例诊断` |
| D05 | :200 | `全量（20 例 × 3 次 × 2 配置 = 120 次）` | `全量（主集 24 例 × 3 次 × 2 配置 = 144 次；另有难例集 20 例，是另一套）` |
| D06 | :164 | 无 top-k 口径说明 | 新增：默认 `top-k=5` 引用有效率 82.5%，未达 95%；`--top-k 10` 为 97.5% 才达标；给出复现命令 `python week06/eval_qa.py --top-k 10 --report week06/qa_eval_report_topk10.md` |
| D06 | :409（一页纸验收表） | `python week06/eval_qa.py`；`引用 ≥95%，拒答 ≥80%`；证据 `qa_eval_report.md` | `python week06/eval_qa.py --top-k 10 --report week06/qa_eval_report_topk10.md`；`引用 ≥95%（top-k=10 为 97.5%；默认 top-k=5 仅 82.5%），拒答 ≥80%`；证据 `qa_eval_report_topk10.md` |

未改动任何复选框勾选状态。

### 2.2 `week12/final_report.md`

- **4.2 节标题**：`### 4.2 待真实运行` → `### 4.2 真实运行结果与待运行项`
- **Week 6**：原为“待真实运行”一行表格，现补入真实数字：
  - 总体准确率 top-k=5 / top-k=10：86.0% / 98.0%
  - 可答题准确率：82.5% / 97.5%
  - 引用有效率：82.5% / 97.5%
  - 拒答准确率：100.0% / 100.0%
  - P95 延迟：4915 ms / 3621 ms
  - 来源：`week06/qa_eval_report.md`、`week06/qa_eval_report_topk10.md`
  - 口径：默认 top-k=5 未达 95% 线，top-k=10 才达标；成本 $0 是“未计价”，不是免费
- **Week 7**：补入 24 例（20 可诊断 + 4 证据不足）真实数字：
  - top-1 / top-3（单次）：100.0% / 100.0%
  - pass^3：95.8%（23/24）；pass@3：100.0%
  - 平均步数 / 写操作：3.62 / 0
  - KB 命中率 / 拒答准确率：100.0% / 100.0%
  - 来源：`week07/diagnosis_eval.md`、`week07/pass_k.md`
  - 口径：单次 top-1 不代表稳定性；`case17` 有一次基础设施抖动；n=24 偏小
- **Week 8**：写入难例集 round 7（单轮）真实数字：
  - 有效 top-3：75.0% → 90.0%（45/60 vs 54/60）
  - Fisher 精确检验：p=0.053
  - pass^3：55% → 80%
  - 来源：`week08/hard/eval_report.md`
  - 明确注明：这是另一套 20 例难例集，不是主集；单轮、不显著（p>0.05）
  - 主集单独注明：run2 原始 top-3 98.6% vs 98.6%，pass^3 95.8% vs 95.8%，平均步数 3.64 → 4.06，来源 `week08/eval_report.md`
- **Week 10**：保留“仍待真实运行”，阻塞原因改为审计 3.2 节的精确项：
  - 输入/输出单价为 0（成本恒 0）
  - `WEEK10_SMALL_MODEL` / `WEEK10_LARGE_MODEL` 未配置，small == large
  - 10 题全部被判为 simple，大模型从不使用
  - 每个配置新建 pipeline，cache 结构上 0 命中
  - `full` 一次改 5 个变量，无法归因
  - n=10 时 P95 就是最大值
- **第 5 节**：`结果需真实运行后填入` → 主集 run2 98.6% vs 98.6%，难例集 round 7 75.0% → 90.0%（p=0.053，不显著），详见 4.2
- **第 8 节下一步**：`把 Week 8 的改进在真实 API 上跑完` → `扩大 Week 8 难例集的样本与重复轮次，确认 round 7 的方向是否稳定`
- `YOUR_NAME_HERE` 保持原样。

### 2.3 `week12/README.md`

| 编号 | 位置 | 改动前 | 改动后 |
|---|---|---|---|
| D08 | :26 | `tests/test_week12_final.py`：8 条测试 | 10 条测试 |
| D07 | :21 | `eval_summary.py` 标记 Week 6/7/8/10 的待运行项 | 标记 Week 10 的待运行项（Week 6/7/8 已有产物） |
| D07 | :23 | `final_report.md` 已填入合成样例数字 | 已填入 Week 5/11 合成样例数字与 Week 6/7/8 真实评测数字，Week 10 标注“待真实运行” |
| D07 | :59 | 待真实运行：Week 6 QA、Week 7 诊断、Week 8 消融、Week 10 成本/延迟 | 待真实运行：Week 10 成本/延迟（Week 6/7/8 已完成，数字见 `final_report.md` 第 4.2 节） |
| D07 关联 | :70 | 补上真实运行的 Week 6/7/8/10 数字 | 补上 Week 10 的真实数字（Week 6/7/8 已回填） |

### 2.4 根 `README.md`

| 编号 | 位置 | 改动前 | 改动后 |
|---|---|---|---|
| D19 | :88 | `├── index/  # 检索索引（默认不提交）` | `├── week05/index/  # 检索索引（默认不提交；根 index/ 仅为占位）` |
| D15 | :254 | Week 7/8/10 的数字必须用你的 API key 跑出来；Week 6 已跑过 | Week 6/7/8 已用本地网关真实跑过；Week 10 仍未跑，需要你的 API key |

### 2.5 `week06/README.md`

| 位置 | 改动前 | 改动后 |
|---|---|---|
| :8 | `- eval_set.jsonl：50 题...` | `- week06/qa_questions.jsonl：50 题...` |

### 2.6 `week09/README.md`

| 位置 | 改动前 | 改动后 |
|---|---|---|
| :8 | `security_tests.md：10 条注入/越权测试` | `security_tests.md：13 条注入/越权测试` |
| :13 | `- [ ] 10/10 安全测试通过` | `- [ ] 13/13 安全测试通过` |

### 2.7 `week10/README.md`

| 位置 | 改动前 | 改动后 |
|---|---|---|
| :44 | `模型名必须由参数或环境变量指定` | 未配置时 `experiment.py` 回退到 `settings.model`，small 与 large 相同，路由实验无效 |
| :54 | 如果两个模型相同，路由不会带来成本差异 | 如果两个模型相同（包括未配置时的回退），路由不会带来成本差异，实验也不成立 |
| :70 | 无当前状态说明 | 新增 Week 10 pending 的精确阻塞点（单价 0、small/large 未配置、10 题全 simple、cache 0 命中、full 多变量、n=10） |

### 2.8 `week12/preflight.py` 与重新生成的 `week12/preflight.md`

| 编号 | 位置 | 改动前 | 改动后 |
|---|---|---|---|
| D12 | `preflight.py:348` → `preflight.md:30` | “仓库里没有 `.env`，索引与日志被忽略。” | “`.env` 存在，但被 `.gitignore` / `.dockerignore` 忽略；索引与日志同样被忽略。” |
| D13 | `preflight.py:352` → `preflight.md:34` | “不能证明 Week 7/8/10 的真实评测数字（Week 6 已跑过）” | “不能证明 Week 10 的真实评测数字（Week 6/7/8 已跑过，见 `week06/qa_eval_report.md`、`week07/diagnosis_eval.md`、`week08/eval_report.md`）” |
| D11 | `preflight.md:15` | “report lists 2 pending item(s)” | 重跑后为 “report lists 1 pending item(s)” |

---

## 3. 验证结果

### 3.1 pytest

命令：

```bash
python -m pytest -q
```

结果：

```text
Pytest: 309 passed, 0 failed, 1 skipped in 3.22s
```

最终验证前另跑过两次，结果同为 `309 passed, 0 failed, 1 skipped`（6.04s / 4.84s）。

说明：

- 审计基线为 **304 passed / 0 failed / 1 skipped**；本次实际运行 **309 passed**，多出 5 条通过。未修改任何测试文件；多出的 5 条与 `tests/test_week08_case_grading_v2.py` 一致（该文件含 5 条测试，修改时间 2026-12-14 09:18），属于主窗口并行处理 Week 8 的增量，不是本次改动。
- 关键约束满足：**0 failed**、**1 skipped**。
- 清单中按任务要求记录审计基线 `304 passed, 0 failed, 1 skipped`；1 条 skip 的原因是 `fastapi` 未安装。

### 3.2 preflight

命令：

```bash
python week12/preflight.py
```

输出：

```json
{
  "checks": 8,
  "passed": 8,
  "failed": 0
}
Report: D:\Project\agent\cc\vertical-agent-lab-template\week12\preflight.md
```

生成报告中的关键行：

- `summary-report | PASS | report lists 1 pending item(s)`（D11 已消除）
- `.env` 存在但被忽略（D12 已修正）
- 仅 Week 10 的真实评测数字不能证明（D13 已修正）

---

## 4. 未做的事与原因

1. **未勾选任何交付复选框**：按任务要求，勾选与否由交付者决定。
2. **未修改 `week08/`**：主窗口正在处理 Week 8 实验，避免冲突；Week 8 数字只读取了 `week08/eval_report.md` 与 `week08/hard/eval_report.md` 作为证据。
3. **未修改 `week12/eval_summary.py` / `week12/eval_summary.md`**：由主窗口负责（D14）。
4. **未运行 `week10/experiment.py`**：会覆盖产物且当前配置无效。
5. **未执行 git 操作**：仓库不是 git 仓库，且任务明确禁止；D20（v1.0 tag 无支撑）保持原状。
6. **未填写 `YOUR_NAME_HERE`**：不编造作者。
7. **D01 未改**：`week12/交付检查清单.md:13` 仍写 Week 6/7/8/10 真实数字“未生成”。该项不在本次任务枚举的 D02–D06 范围内，且涉及交付状态口径，留给交付者统一处理。
8. **D21 / D22 未改**：`logs/week07_eval.log` 是历史日志；`week08/README.md` 的“+14%”属于两轮合并口径且 `week08/` 禁止修改。
9. **未读取或输出 `.env` 的值**：只依据审计报告中的布尔结论与 `scripts/check_env.py` 的通过状态。
10. **未改代码逻辑**：仅改文档文案与 `preflight.py` 的两条硬编码输出字符串。

---

## 5. 证据来源

- `week12/audit/pending_audit.md`（D01–D22、3.2、6.1）
- `week06/qa_eval_report.md`、`week06/qa_eval_report_topk10.md`
- `week07/diagnosis_eval.md`、`week07/pass_k.md`
- `week08/eval_report.md`、`week08/hard/eval_report.md`（只读）
- `week09/security_tests.md`（13 项 PASS）
- `week10/experiment.py:95-104`（缺省回退 `settings.model`）
- `tests/test_week12_final.py`（10 条测试）
