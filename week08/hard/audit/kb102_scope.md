# KB-102 下游/上游作用域修复记录（2026-12-14）

> **2026-12-16 回退注记**：本文第 1–8 节的 KB-102 作用域修复已在 round 17 前**回退**
> （KB v6，内容恢复到 round 14 的文本）。原因：作用域从句
> 「with no earlier fault blocking progress」在 round 15/16 让 `hard14` 的
> 「no fault record stored」被当成「没有 earlier fault」，improved `hard14`
> 从 12/12 降到 3/6。回退后的定向探针与 round 17 结果见第 9 节。
> `round16_hard17_fixture/knowledge_before_kb102_revert.jsonl` 保留了 KB v5 快照。

## 1. 问题

round 14 的 improved 臂在 `hard10` 上 1/3 失败，`reason=wrong_kb`。失败试验的正文：

> "Boot completes stage1 but blocks in clock init ... (**KB-115 HSE crystal not starting
> is the underlying defect**). Because the code never reaches main() — and therefore
> never kicks the IWDG — the watchdog times out and resets the chip ..."

`kb_id` 却填了 **KB-102**（Boot loop / watchdog）。同一试验的 `ruled_out` 还明确排除了
KB-102 的修复方向：

> "Feed watchdog earlier — feeding the watchdog cannot break this loop, because the
> boot code never reaches main()"

即：**模型已经算出上游是 KB-115，也否定了 KB-102 的修复，但 `kb_id` 槽位仍填了 KB-102。**

## 2. 取证：这不是夹具回归【事实】

| 证据 | 结果 |
|---|---|
| `hard10.log` | round 8 修复后未再改动（6 行，clock init blocked） |
| `hard10` 用例行 | 与 round 13 冻结的 `hard_cases_before_hard01_fix.jsonl` 逐字节相同 |
| 基线 prompt / improved 契约 / 判分 v4 | round 13 → 14 未变 |
| rounds 8–13 的 hard10 | 每轮两臂 3/3，共 6/6，KB 全部 KB-115 |
| round 13 的 hard10 | 两臂 3/3，KB 全部 KB-115 |

同一输入在 round 13 是 6/6，round 14 出现 1 次，属**采样波动**，不是夹具或判分回归。

## 3. 但这次选择为什么"可辩护"【推断】

旧 KB-102：

```json
{"id": "KB-102", "title": "Boot loop / watchdog",
 "cause": "Watchdog fires before boot completes",
 "fix": "Feed watchdog earlier or find boot blocker"}
```

- `hard10.log` 同时写 `reset source = IWDG` 和 `never reaches main()`，
  **"watchdog fires before boot completes" 字面为真**；
- `fix` 里的 "**or find boot blocker**" 本身承认「boot blocker 可能是另一条」，
  但没有说明「找到 blocker 时，根因条目应换成 blocker 的 KB」；
- 结果：KB 本体把**下游复位**写成了根因条目，模型照条目填 `kb_id` 是可辩护的。

这是 KB 作用域缺陷，不是模型能力缺陷；与 round 8 修的夹具矛盾是两层问题。

## 4. 修法

只改 `week07/knowledge.jsonl` 的 KB-102 一行：

```diff
-"cause": "Watchdog fires before boot completes"
-"fix": "Feed watchdog earlier or find boot blocker"
+"cause": "Watchdog fires before boot completes because the boot path itself
+          overruns the feed deadline, with no earlier fault blocking progress"
+"fix": "Feed the watchdog earlier during boot; if the log shows an earlier
+        blocker, fix that blocker instead"
```

- **保持单支**：新 cause 不含顶层 `or`，`_cause_branches` 仍返回 1 支，
  不会让每次选 KB-102 都强制要求 `ruled_out`；
- **作用域互斥**：HSE 不起振（hard10）、擦除 4.2 s > 2.0 s（hard18）、
  时钟过慢（case10）都是「earlier fault blocking progress」，KB-102 明确排除；
- **修复指向**：`fix` 不再把「find boot blocker」留在 KB-102 内，而是要求换到 blocker 的条目。

## 5. 影响面

KB-102 在用例集中出现的位置：

| 角色 | 用例 |
|---|---|
| `expected_kb` | Week 7 `case05`（watchdog 复位，日志无上游故障） |
| `distractor_kb` | Week 7 `case03`/`case10`/`case13`/`case20`；`hard10`/`hard18` |

新作用域对 `case05` 仍成立：日志只有重复 stage1、`RCC_CSR` 复位和 `main()` 未到达，
没有任何上游故障。

## 6. 定向验证（真实模型，k=3/臂）

| 用例 | 期望 | baseline | improved |
|---|---|---|---|
| `hard10` | KB-115 | **3/3** | **3/3** |
| `case05` | KB-102 | **3/3** | **3/3** |
| `case10` | KB-107（时钟支路） | **3/3** | **3/3** |
| `hard18` | KB-107（看门狗时长支路） | **3/3** | **3/3** |

合计 **24/24**，0 次基础设施错误。机械口径 23/24：`hard10` improved trial 2 写
"HSE never starts"，未含 `expected_keywords` 的 `crystal` 或 accept 里的
"HSE oscillator"，被裁决器翻为通过（`mechanical_top1=0`、`top1=1`）。
KB 选择本身 24/24 全部落到期望条目。

## 7. 预检与测试

- `python week07/preflight.py` → 0 failed
- `python week08/preflight_hard.py` → 100 checks / 0 failed；22 meta / 0 failed
- `python -m pytest -q` → **318 passed, 1 skipped**
- 新增 `test_kb102_is_scoped_out_when_an_earlier_fault_is_logged`（作用域短语、单支、
  `hard10` 日志确有 early fault）

## 8. round 15 复核（修复后全量）

| 指标 | baseline | improved |
|---|---|---|
| 最终 top-3 | 90.0%（54/60） | 95.0%（57/60） |
| 机械 top-3 | 86.7%（52/60） | 93.3%（56/60） |
| `hard10` | 2/3（trial 3 选 KB-102） | **3/3（KB-115）** |
| 应拒答失败 | 5/18 | 1/18 |
| 可诊断失败 | 1/42 | 2/42 |

Fisher p=0.491（最终）、0.362（机械）；case 层 5 vs 3（McNemar p=0.688）；
裁决 3 次、3 翻、0 错误；0 次基础设施错误。

**与 round 14 对照，`hard10` 的两臂结果对调**：round 14 是 improved 2/3
（trial 3 选 KB-102），round 15 是 improved 3/3、baseline 2/3（trial 3 选 KB-102）。
两轮总失败数都是 9/120。**不能把 improved 的 3/3 当作 KB 作用域修复生效的证据**：
失败槽位只是转移到了另一臂。该结果与第 2 节的判断一致——这次槽位错误的主因是
单次采样，而不是 KB 文本；KB-102 的作用域修复是正确的本体维护，但效应量无法从
这一轮估计。

## 9. 回退与 round 17 复核

### 9.1 回退原因

round 15 的作用域从句有副作用：`hard14`（应拒答）日志尾行是 `boot: no fault record stored`，
模型把它当作新 cause 里「with no earlier fault blocking progress」的正面证据。失败答案原文
（round 16 improved t2）：

> "Per KB-102, the discriminating check is whether an earlier fault is blocking boot
> progress — the log explicitly reports 'no fault record stored,' ruling out that
> alternative..."

| 期间 | improved `hard14` |
|---|---|
| KB-102 旧文本（rounds 10/11/13/14） | 12/12 |
| KB-102 新文本（rounds 15/16） | 3/6（失败均为 KB-102） |

Fisher p≈0.025（样本小，属强信号而非定论）。

### 9.2 回退

KB-102 恢复为 round 14 的文本（cause `"Watchdog fires before boot completes"`，
fix `"Feed watchdog earlier or find boot blocker"`），记为 KB v6（内容同 v4）。
KB v5 快照在 `../archive/round16_hard17_fixture/knowledge_before_kb102_revert.jsonl`。

### 9.3 定向探针（真实模型，k=3/臂）

| 用例 | baseline | improved |
|---|---|---|
| `hard14` | 2/3（另 1 次 llm_error） | 2/3（唯一失败选 KB-106，不再选 KB-102） |
| `hard10` | 2/3（另 1 次 llm_error） | 3/3 |
| `case05` | 3/3（KB-102） | 3/3（KB-102） |
| `hard18` | 3/3（KB-107） | 3/3（KB-107） |

探针里的 2 次 `llm_error` 为瞬时超时。

### 9.4 round 17 全量（120 次，2 次基础设施错误）

baseline 在 `hard13` t1/t3 出现 `Request timed out after 120s`（llm_error），improved 0 次。

| 指标 | baseline | improved |
|---|---|---|
| 最终 top-3（原始 60） | 91.7%（55/60） | 96.7%（58/60） |
| 有效 top-3（剔除 LLM 错误） | 94.8%（55/58） | 96.7%（58/60） |
| 机械 top-3 | 86.7%（52/60） | 95.0%（57/60） |
| `hard14` | **3/3** | **3/3** |
| `hard10` | 2/3（t3 选 KB-102） | 2/3（t3 选 KB-102） |
| `hard18` | 3/3（KB-107） | 3/3（KB-107） |

Fisher：原始 p=0.439，有效 p=0.677；case 层 3 vs 2（McNemar p=1.0）。

**结论**：回退消除了 `hard14` 回归（两臂 3/3）；`hard10` 的槽位错误仍在（两臂各 1 次，
均为 trial 3），说明它与此前 KB-102 措辞无关，是采样噪声。原始 +5.0pp 被 2 次
baseline LLM 超时放大，有效口径只有 +1.9pp；整体不显著。

## 10. 版本与边界

- KB 版本从 v4 升到 **v5**；round 14 及以前的 KB 快照冻结在
  `../archive/round14_hard01_fixture/knowledge_before_kb102_scope.jsonl`。
- 【推断】round 14 的 1 次失败**不能**归因给旧 KB 文本——同文本前六轮均通过；
  这次修复是 KB 本体加固，不是对单次采样的因果证明。
- 残余风险：若日志没有明确写出上游故障，模型仍可能选 KB-102；
  该情形下 KB-102 仍是正确条目（`case05`）。
