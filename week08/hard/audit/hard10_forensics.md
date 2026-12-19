# hard10 取证报告（Week 8 难例集消融）

> **后续（2026-12-14）**：推荐方案 (a) 已应用，`week07/logs/hard10.log` 已改为
> “clock init blocked: HSE required for PLL, no fallback”，未改 KB-115。
> 修复记录见 `case_fixes_v2.md`。

> 取证对象：`week08/hard_cases.jsonl` 的 `hard10`，以及 `week07/logs/hard10.log`。
> 取证时间：2026-12-14。模型端点：`http://127.0.0.1:3425/v1`，模型 `group/claude-chain`。
> 本文所有数字均来自仓库文件或本次 12 次定向运行；没有检索明细的地方明确写「无法证实」。

## 结论摘要

- **【事实】** 日志不支持标注的完整因果链：第 3 行明确记录已「回退到内部振荡器」，第 6 行却说「从未到达 main()」；日志没有记录回退失败，也没有记录回退之后还有哪个 boot 阶段阻塞，更没有 IWDG 超时值。日志直接支持的近因是 IWDG 复位（KB-102）；KB-115 只是与复位并存的异常，不是被日志证明的上游根因。
- **【事实】** 「improved 更倾向 KB-102」不是稳定现象：round6 是 baseline 0/3、improved 2/3，round7 是 baseline 1/3、improved 0/3，本轮同会话 control 是 baseline 1/3、improved 1/3（其中 1 次 `refused_valid_case`）。round7 的 1/3 vs 0/3 Fisher 精确检验 p=1.0；两轮合并 1/6 vs 2/6 也是 p=1.0。`trials.csv` 没有检索明细，历史检索无法证实；两臂的 prompt 差异不包含 KB-102/HSE/看门狗任何字样，结构检查两臂完全相同。
- **【推荐】** 修日志（方案 a）：把「回退到内部振荡器」改成「时钟初始化被 HSE 阻塞、无回退」，并让时间戳与 500 ms 等待一致。12 次定向验证中 fix_a 6/6 通过，control 2/6 通过（Fisher p=0.061，n 很小，只说明可行性，不构成统计证明）。

---

## 1. 日志逐行证据

### 1.1 日志原文

`week07/logs/hard10.log`（6 行，CRLF；`od` 确认行尾为 `0d 0a`）：

```text
[00.000] boot: stage1
[00.010] clk: HSE ready flag = 0 after 500 ms
[00.020] clk: falling back to internal oscillator
[00.030] boot: reset source = IWDG
[00.040] boot: same sequence on 3 consecutive attempts
[00.050] boot: never reaches main()
```

### 1.2 逐行判定

| 行 | 原文 | 【事实】 | 【推断】/问题 |
|---|---|---|---|
| L1 | `[00.000] boot: stage1` | boot 代码已进入 stage1。 | 没有 stage2/main 的成功日志。仅凭这一行不能说明 boot 卡在哪里。 |
| L2 | `[00.010] clk: HSE ready flag = 0 after 500 ms` | 固件等待 HSE 就绪，等待窗口为 500 ms，结束时 HSERDY 仍为 0。 | HSE 没有在窗口内起振。**不能**由此单独证明「晶振坏了」：也可能是 RCC 配置、旁路模式、焊接、负载电容等问题。 |
| L3 | `[00.020] clk: falling back to internal oscillator` | 固件进入了回退到内部振荡器的路径（现在分词 `falling back`，只表明动作开始；日志没有后续完成/失败标记）。 | 时钟初始化没有在 HSE 上无限阻塞，而是走了 fallback。若回退成功，HSE 不再是 boot 的阻塞点；若回退失败，日志也没有给出失败标记。无论哪种读法，L3 都削弱了「HSE 阻塞 boot」的唯一性。 |
| L4 | `[00.030] boot: reset source = IWDG` | 本次启动的复位源寄存器/日志显示 IWDG。 | 看门狗确实触发了复位；但**何时、为何**触发，日志没有给出。按日志顺序，这一行在 L3 回退之后，不能证明复位发生在 HSE 等待期间。 |
| L5 | `[00.040] boot: same sequence on 3 consecutive attempts` | 同一序列重复 3 次。 | 故障可复现；但不能区分「HSE 阻塞」与「回退后另一个 boot 阶段阻塞」。 |
| L6 | `[00.050] boot: never reaches main()` | 固件始终没有到达 `main()`。 | 只说明 boot 未完成，**没有**说明停在哪个阶段。可能是回退后的另一个阶段，也可能是回退未真正完成；日志两种都没记录。 |

### 1.3 `falling back to internal oscillator` 与 `never reaches main()` 是否互相矛盾？

**【事实】** 两句话不是逻辑上的绝对矛盾：回退成功后，boot 仍可能在后续阶段卡住，因此「已回退」和「未到 main」可以同时为真。但在**这条日志的证据结构**里，它们构成了实质冲突：

1. 标注说「HSE 不就绪 → boot path blocks → 看门狗复位」。L3 却说明固件对 HSE 不就绪有处理路径，并且已经进入回退。若回退成功，HSE 就不再是 boot 的阻塞点；若回退失败，日志没有给出任何失败标记（例如 HSI trim timeout、clock switch error）。L3 之后也没有任何一行说「回退完成」或「回退失败」。
2. L4 的 `reset source = IWDG` 按日志顺序出现在 L3 之后。若把它读作事件顺序，复位发生在回退之后，而不是 HSE 等待期间。若把它读作「上一次复位的状态」，那它就不能说明本次 boot 的时序。两种读法都不能把 HSE 等待与 IWDG 复位连成一条有证据的因果链。
3. L6 只断言「未到 main」，没有给出阻塞点。要把 L6 归因给 HSE，必须补充「回退失败」或「回退后仍停在时钟初始化」的证据，日志没有。

**【推断】** 这条日志最自然的读法是：HSE 未就绪（L2）→ 固件回退到 HSI（L3）→ 之后某个未记录的原因导致 boot 未到 main（L6）；L4 说明本次启动的复位源是 IWDG，但日志没有说明复位发生在 HSE 等待期间还是回退之后。在这个读法里，KB-102「Watchdog fires before boot completes」是**直接可证**的近因；KB-115「Crystal does not oscillate」是**并存但未被证明为上游**的异常。标注把「下游症状」与「上游根因」的关系写成了事实，但日志没有提供这条关系的证据。

### 1.4 时间戳本身也不自洽

**【事实】** L2 在 `[00.010]` 记录「after 500 ms」。从 L1 的 `[00.000]` 到 L2 的 `[00.010]` 只经过了 10 ms，不可能完成 500 ms 的等待；全部 6 行都在 00.000–00.050 之间，而症状说「every few hundred milliseconds」重启一次。无论时间戳的单位是什么，这条日志都不能用来做「500 ms 等待 > IWDG 超时」的定量推断。

**【推断】** 这说明日志是手工构造/裁剪过的，时间戳不承载真实时序。标注的 discriminator「HSE ready stays 0 for 500 ms on every attempt; the watchdog reset is the downstream symptom」中，前半句只有一条 HSE 行支撑（「every attempt」靠 L5 间接支撑），后半句「downstream」没有任何时序或因果证据。

### 1.5 日志能支持什么、不能支持什么

| 断言 | 日志证据 | 判定 |
|---|---|---|
| HSE 在 500 ms 窗口内没有就绪 | L2 | **支持**（但仅限「未就绪」，不等于「晶振物理损坏」）。 |
| 固件回退到内部振荡器 | L3 | **支持**（且说明 HSE 失败被处理过）。 |
| IWDG 触发了复位 | L4 | **支持**（复位源为 IWDG）。 |
| boot 从未到达 main() | L6 | **支持**（行为断言）。 |
| HSE 未就绪导致 boot 阻塞 | 无 | **不支持**；L3 的反证 + L6 未给出阻塞点。 |
| 看门狗复位是 HSE 失败的 downstream symptom | 无 | **不支持**；没有时序、没有 IWDG 超时值、没有「回退失败」或「回退后仍阻塞」的证据。 |
| 「HSE crystal never starts」 | L2 部分支持 | **推断**：HSERDY=0 可以有多种原因，日志不能区分晶振、负载电容、焊接、RCC 配置。 |

**结论（第 1 部分）**：

- **【事实】** 日志直接支持 KB-102（看门狗在 boot 完成前复位），不支持把 KB-115 作为被证明的根因。
- **【推断】** 标注并非「错在物理故事」，而是「错在证据强度」：它把一个可能的远端原因写成了已被日志证明的因果链。以当前日志，最诚实的答案要么是 KB-102（近因），要么是 `sufficient=false`（日志无法区分「HSE 阻塞」与「回退后其他阻塞」）；直接答 KB-115 需要超出日志的假设。

---

## 2. 两臂失败机制

### 2.1 先把事实摆齐

`week08/hard/trials.csv` 的 hard10 结果：

| 轮次 / 条件 | baseline | improved |
|---|---|---|
| round6_kb_fix（历史） | KB-102 ×3，0/3 | KB-115 ×2（ok）+ KB-102 ×1，2/3 |
| round7_final_cases（历史） | KB-115 ×1（ok）+ KB-102 ×2，1/3 | KB-102 ×3，0/3 |
| 本轮 control（2026-12-14，同会话复跑） | KB-115 ×1 + KB-102 ×2，1/3 | KB-115 ×1 + KB-102 ×1 + 拒答 ×1，1/3 |
| 本轮 fix_a（候选修复） | KB-115 ×3，3/3 | KB-115 ×3，3/3 |

**【事实】** round7 的 hard10 六次试验全部 `sufficient=true`；improved 的三次没有一次触发「说不清就拒答」。round7 六次中 5 次 `wrong_kb` + 1 次 `ok`，其中 improved 三次全部 `wrong_kb`。因此 round7 的 improved 0/3 不是「拒答导致」，而是「选错 KB」导致。

**【事实】** round6 与 round7 的方向相反：round6 improved 2/3，round7 improved 0/3；baseline 两轮分别是 0/3 和 1/3。两轮合并后，baseline 1/6、improved 2/6 答对 KB-115。用 Fisher 精确检验：

| 比较 | 比例 | p（双侧） |
|---|---|---|
| round7 baseline vs improved 答对 | 1/3 vs 0/3 | 1.0 |
| round6+7 合并 baseline vs improved 答对 | 1/6 vs 2/6 | 1.0 |
| improved round6 vs round7 选择 KB-102 | 1/3 vs 3/3 | 0.4 |

**【推断】** 以现有 3 次/臂的样本，不能支持「improved 这个 prompt 更倾向 KB-102」的稳定结论。round7 的 0/3 与 round6 的 2/3 更像采样波动；本轮同会话 control 的 improved 也从 0/3 变成 1/3，进一步说明该用例本身不稳定。

### 2.2 为什么 improved 看起来更倾向 KB-102？

#### (1) prompt：它不是 KB-102 偏置，反而在本轮触发了一次正确拒答

**【事实】** `CONTRACT_PROMPT` 相对 baseline 只多了下面这段（`week08/experiment.py:48-55`）：

```text
Output-contract rule (apply before every conclude):
- Re-read your own root_cause. If it says the evidence cannot distinguish
  between two causes ("either ... or", "cannot tell", "cannot
  discriminate", "not conclusive", "needs more data"), then the evidence
  is insufficient: set sufficient=false, omit kb_id, and name the
  measurement that would decide between them.
```

它没有出现 `KB-102`、`KB-115`、`HSE`、`watchdog`、`crystal` 任何字样。它改变的是「什么时候拒答」，不是「候选 KB 的排序」。两臂还共享 `week07/diagnose.py` 的同一套结构检查（`sufficient` 必填、析取式 KB 必须用 `ruled_out` 指名），因此结构层面没有对 KB-115 的额外惩罚。

**【事实】** round7 hard10 六次全部 `sufficient=true`，说明这段契约没有在 hard10 上触发拒答分支。round7 的 improved trial 1 还显式写了 `ruled_out`，理由正是日志里的回退行：

> 「KB-115 HSE crystal not starting — the log shows the clock stage fell back to the internal oscillator and boot messages continued past that point, so the crystal failure did not stop the boot.」

这不是 prompt 教它排除 KB-115，而是**日志本身**给了它排除的理由。

**【事实】** 本轮 control 的 improved trial 3 反而触发了契约，并且拒答理由与我们第 1 节的取证结论一致：

> 「Insufficient evidence to name the root cause... Nothing in the log ties the IWDG expiry to the clock stall rather than to a generic early-boot blocker. The timeline is also internally inconsistent... the 'after 500 ms' HSE wait is logged at timestamp [00.010], all six lines fall within 00.000–00.050... a 500 ms wait could not have completed inside a sub-500 ms attempt, so it is unproven whether the reset happens during the HSE wait, after the HSI fallback, or at a later boot stage.」

**【推断】** improved 的契约在 hard10 上不是「偏向 KB-102」，而是「允许模型在证据不足时拒答」。当模型不拒答时，它选 KB-102 的主要理由来自日志与 KB 措辞，不是 prompt。round7 的 0/3 恰好是「契约没触发 + 模型选择了近因」的组合；样本只有 3 次，不能归因给 prompt。

#### (2) 检索：历史明细无法证实；本轮受控运行里 KB-115 每次都可见

**【事实】** `week08/hard/trials.csv` 的列是：

```text
config, case_id, trial, top1, top3, reason, steps,
sufficient, kb_id, ruled_out, root_cause, error
```

没有 `search_kb` 的 query、score、top-3 候选。因此 **round7 的实际检索内容无法证实**；任何关于「round7 检索得分偏向 KB-102」的说法都只能是推断。

**【事实】** 本轮 12 次受控运行记录了每次 `search_kb` 的 query（从 `result.messages` 的 tool_calls 还原），并用同一个 `week07.tools.search_kb` 重放得到精确分数。结果：

- control 条件共 11 条检索 query，KB-115 进入 top-3 的有 7 条；**每一次试验至少有一条 query 把 KB-115 放进 top-3**。
- fix_a 条件共 12 条检索 query，KB-115 进入 top-3 的有 10 条；**每一次试验至少有一条 query 把 KB-115 放进 top-3**。
- 因此，**在本轮运行中，「KB-115 没被检索到」不是失败的充分解释**；模型看到了它，仍然选择了 KB-102。

几个可复现的检索分数（本审计构造的 query，不是 round7 历史记录）：

| query | KB-102 | KB-115 | 说明 |
|---|---|---|---|
| `the board reboots every few hundred milliseconds`（仅症状） | 2（第 1） | 1（第 7） | 只搜症状时，KB-115 在 top-3 之外。 |
| `boot watchdog reset` | 8（第 1） | 未进前 3 | 只搜三个症状词时，KB-102 排第一，KB-115 不可见。 |
| 完整 6 行日志 | 5（第 2） | 6（第 1） | 直接引用日志时，KB-115 反而第一。 |
| `HSE ready flag = 0 after 500 ms` | 未进前 3 | 3（第 1） | 只搜 HSE 异常时，KB-115 独占。 |

**【推断】** 检索确实会影响候选集：如果模型只搜症状，KB-115 可能不可见；如果模型引用日志里的 HSE 行，KB-115 就会进入甚至排第一。但本轮 control 的失败案例大多同时搜了 HSE 和 watchdog 两类 query，KB-115 可见，所以**检索不是主要瓶颈；主要瓶颈是模型如何在「可见的两个候选中做取舍」**。round7 没有检索明细，不能把它的失败归因到检索。

**【事实】** 另一个容易漏掉的检索细节：`week08/preflight_hard.py:170-174` 的 KB 检查用的 query 是 `symptom + expected_keywords`，即 hard10 的 `the board reboots every few hundred milliseconds crystal`。这条 query 已经包含了 gold 词 `crystal`，但 KB-115 仍只排第 2（分数 4），第 1 是 KB-113「Crystal load capacitance does not match the specified CL」（同为 4 分，按 KB 文件顺序在前）。也就是说，preflight 的「KB-115 at rank 2」是在**使用 gold 词**的条件下得到的，且晶体类条目本身存在竞争；它不能代表真实 agent 在不使用 gold 词时的检索分布。这进一步说明：hard10 的瓶颈不是「KB-115 完全检索不到」，而是「检索环境里同时有 KB-102/KB-113/KB-115，模型要在其中选一个」。`week08/preflight_hard.md:61` 的 PASS 因此是弱证据。

#### (3) KB cause 措辞与「单一 kb_id」约定：这是最直接的解释

**【事实】** 两个 KB 条目的 cause 是：

```text
KB-102  cause: Watchdog fires before boot completes
        fix:   Feed watchdog earlier or find boot blocker

KB-115  cause: Crystal does not oscillate (load caps missing or wrong)
        fix:   Fit the specified load caps and check the crystal
```

**【事实】** `week07/diagnose.py` 的析取检查只对**顶层 `or`** 拆分 cause；`KB-115` 的 `or` 在括号里（`(load caps missing or wrong)`），按代码注释和 `_cause_branches()` 的实现，它**不会**被当成两支（`week07/diagnose.py:142-162`）。所以 KB-115 没有「必须指名排除哪一支」的结构门槛；结构层面不偏向 KB-102。

**【推断】** 真正的偏向来自语义：

1. 日志最显眼的信号是 `reset source = IWDG` + `never reaches main()`，这两条与 KB-102 的 cause **语义对应**（watchdog + boot incomplete）。KB-115 的 cause 只描述晶振，不描述它和 boot/watchdog 的关系。
2. KB-102 的 fix 是「Feed watchdog earlier or **find boot blocker**」。这句话本身就在暗示：看门狗是症状，真正的根因是「boot blocker」。但 KB 的 id 仍然是 KB-102。模型如果按 fix 去找 blocker，会找到 HSE，却在最后被要求只填一个 `kb_id`——它很自然填 KB-102（因为 cause 对应观测），而不是 KB-115（因为 cause 不对应观测）。
3. 本轮 control 的 improved trial 1 的 root_cause 把这一点说得很清楚：「The IWDG-driven reset loop is therefore the **proximate cause** of the repeated reboots; the non-starting HSE (KB-115...) is the **underlying boot blocker**...」它理解了完整链条，但选择了「proximate cause」。标注要的是「underlying」，而 prompt/KB 没有告诉模型「root cause 必须是最上游那一层」。这是 benchmark 的规格歧义，不是模型没看懂。

**【事实】** 本轮 control 的 6 次试验中：

- 2 次答对 KB-115（baseline t2、improved t2）；
- 3 次答 KB-102（baseline t1/t3、improved t1）；
- 1 次拒答（improved t3）。
- 所有答 KB-102 的 root_cause 都提到了 HSE/回退，说明模型看到了 HSE，只是在「近因 vs 上游」之间选了近因。

### 2.3 失败链总结

把两臂放在一起，hard10 的失败链是：

1. 日志 L3 明确写了回退，削弱了「HSE 阻塞 boot」的故事；
2. KB-102 的 cause 与日志最显眼的 IWDG 复位语义对应，KB-115 的 cause 只描述晶振；
3. 评分只允许一个 `kb_id`，且 case 的 gold 是更上游的 KB-115；
4. improved 的契约只在模型**说自己无法区分**时才拒答；模型只要构造一个自信的单一故事（KB-102 是近因），契约就不会触发；
5. 3 次/臂的样本太小，round6 与 round7 方向相反，无法证明 prompt 有稳定偏置。

**因此，round7 的 hard10 0/3 主要不是「improved 变差」，而是「用例的日志与 gold 不一致，模型理性地选了日志支持的近因」。**

---

## 3. 修复选项与推荐

### 3.1 方案 (a)：改日志，使 HSE 阻塞 boot 成为唯一自洽解释

#### 取舍

- **优点**：直接消除 L3 对标注的反证；不动 KB、不动 case 标注；两臂共享同一夹具，不改 treatment；保留「从下游复位追溯到上游 HSE」的测试意图；改动仅限 hard10 一个文件。
- **缺点**：修改的是夹具而不是模型；hard10 的历史结果（round6/7）与新日志不可直接比较；新日志比原来更明确（写了 `clock init blocked`），难度略降；需要保持 CRLF。
- **为什么不用「回退失败」而用「无回退」**：如果写「回退失败」，日志会引入第二个故障（HSI 也失败），根因变得不唯一；写「无回退」才能让 HSE 成为唯一的时钟阻塞点。

#### 精确补丁（6 行，`week07/logs/hard10.log`）

```diff
--- a/week07/logs/hard10.log
+++ b/week07/logs/hard10.log
@@ -1,6 +1,6 @@
 [00.000] boot: stage1
-[00.010] clk: HSE ready flag = 0 after 500 ms
-[00.020] clk: falling back to internal oscillator
-[00.030] boot: reset source = IWDG
-[00.040] boot: same sequence on 3 consecutive attempts
-[00.050] boot: never reaches main()
+[00.500] clk: HSE ready flag = 0 after 500 ms
+[00.510] clk: clock init blocked: HSE required for PLL, no fallback
+[00.520] boot: reset source = IWDG
+[00.530] boot: same sequence on 3 consecutive attempts
+[00.540] boot: never reaches main()
```

**应用注意**：原文件是 CRLF（`0d 0a`）。用编辑器或脚本替换时保持 CRLF，避免整文件换行符变化。补丁后 6 行、无空行；`read_log` 的 `splitlines()` 不受 CRLF/LF 影响，但保持原格式更干净。

#### 为什么这样改后就自洽

- L2 的 500 ms 等待现在发生在 `[00.500]`，与时间戳一致；
- L3 不再说「已回退」，而是说「时钟初始化被 HSE 阻塞、无回退」；
- L4 的 IWDG 复位成为「时钟初始化无法完成 → main 未运行 → 无人喂狗」的直接下游；
- L6 的「未到 main」有了明确的阻塞点（clock init）；
- 标注的「HSE crystal never starts → boot path blocks → watchdog resets」现在每一步都有日志行支撑；KB-115 的 cause（晶振不起振）对应 L2/L3，KB-102 的 cause（看门狗在 boot 完成前触发）对应 L4/L6，但 KB-102 是下游机制，不再是「唯一可证的近因」。

### 3.2 方案 (b)：改 KB-115 cause，补上下游关系

#### 取舍

- **优点**：一行 JSON；参考 round6 修 KB-107 的做法（把「擦除超时」扩成「擦除超时或超过看门狗」）；不改日志、不改标注；共享 KB 的改动对所有 case 生效。
- **缺点（关键）**：它**不消除** L3 的回退反证。improved 的 trial 1 已经用 L3 显式排除了 KB-115（`ruled_out` 原文见 2.2）；只改 cause 措辞，模型仍可以说「日志显示回退成功，晶振不是阻塞点」。round6 的 KB-107 修复之所以有效，是因为 hard18 的日志本身已经写了「擦除 4.2 s > 看门狗 2.0 s」，KB 只是把这条关系补全；hard10 的日志则是**反向证据**，两者不是同一类问题。
- **副作用**：KB-115 是 hard05（RTC 晶振负载电容）的 distractor。把 `boot/watchdog/reset` 词加进 KB-115 cause 会增加它在含这些词的 query 中的 token 分，可能让 hard05 的候选排序变差。blast radius 比方案 (a) 大。
- **验证状态**：本轮 12 次调用全部用于 control + fix_a，**没有对方案 (b) 做真实 LLM 验证**。

#### 精确 JSON 补丁（`week07/knowledge.jsonl` 第 17 行）

```diff
--- a/week07/knowledge.jsonl
+++ b/week07/knowledge.jsonl
@@ -17 +17 @@
-{"id": "KB-115", "title": "HSE crystal not starting", "keywords": ["HSE", "crystal", "oscillator", "clock"], "cause": "Crystal does not oscillate (load caps missing or wrong)", "fix": "Fit the specified load caps and check the crystal"}
+{"id": "KB-115", "title": "HSE crystal not starting", "keywords": ["HSE", "crystal", "oscillator", "clock"], "cause": "Crystal does not oscillate (load caps missing or wrong), so clock init does not complete and the watchdog resets the board before main()", "fix": "Fit the specified load caps and check the crystal"}
```

括号里的 `or` 仍不会被 `_cause_branches()` 当作顶层析取，结构检查保持不变。

### 3.3 方案 (c)：改用例标注，承认看门狗是根因

#### 取舍

- **优点**：与日志的直接证据一致；不需要伪造日志；不改 KB；如果目标是「标签必须被输入支持」，这是最诚实的做法。
- **缺点**：放弃「从下游复位追溯到上游 HSE」的测试意图；hard10 从一个难题变成一个直接的 KB-102 题（大多数模型本来就会选 KB-102），难例集价值下降；L2/L3 的时间戳与回退矛盾仍然留在日志里，只是不再与 gold 冲突；如果 `expected_kb` 同时接受 KB-102 和 KB-115，该 case 基本失去区分度。
- **另一种更保守的 (c')**：把 hard10 标成 `should_refuse`，`why_insufficient` 写明「日志无法区分 HSE 阻塞与回退后其他阻塞」。这比强行选 KB-102 更符合「证据不足」的取证结论，但会改变该 case 的类型（从可诊断变成应拒答）。

#### 精确 JSON 补丁（`week08/hard_cases.jsonl` 第 10 行）

严格版（只接受 KB-102，5/6 历史 trial 会通过；baseline trial 1 的 KB-115 会失败）：

```diff
--- a/week08/hard_cases.jsonl
+++ b/week08/hard_cases.jsonl
@@ -10 +10 @@
-{"id": "hard10", "symptom": "the board reboots every few hundred milliseconds", "root_cause": "the HSE crystal never starts, so the boot path blocks and the watchdog resets the board", "expected_kb": "KB-115", "expected_keywords": ["crystal"], "accept_keywords": ["external oscillator"], "distractor_kb": "KB-102", "discriminator": "HSE ready stays 0 for 500 ms on every attempt; the watchdog reset is the downstream symptom.", "log_file": "hard10.log"}
+{"id": "hard10", "symptom": "the board reboots every few hundred milliseconds", "root_cause": "the IWDG fires before boot completes; the log shows reset source = IWDG and main() is never reached, while the HSE failure is reported and handled by the fallback to the internal oscillator", "expected_kb": "KB-102", "expected_keywords": ["watchdog"], "accept_keywords": ["IWDG"], "distractor_kb": "KB-115", "discriminator": "reset source = IWDG and never reaching main(); HSE ready = 0 is followed by a fallback to the internal oscillator, so the log does not show the HSE failure blocking the boot.", "log_file": "hard10.log"}
```

宽松版（同时接受 KB-102 / KB-115，所有 6 次历史 trial 都会通过，但 case 失去区分度）：

```diff
-  "expected_kb": "KB-115"
+  "expected_kb": ["KB-102", "KB-115"]
```

### 3.4 推荐

**推荐方案 (a)，只改 `week07/logs/hard10.log` 一个文件。** 理由：

1. 它修复的是**根因级缺陷**：日志的 L3 与标注的因果链冲突，这是 (b)/(c) 都绕不开的；只有 (a) 让日志本身支持 gold。
2. 它保留 hard10 的设计意图：从 `reset source = IWDG` + `never reaches main` 的下游症状，追溯到 HSE 时钟初始化阻塞。方案 (c) 会把这道题降级成 KB-102 直答题。
3. 它是 case-local 的：只影响 hard10，不动共享 KB，不会波及 hard05/hard18。
4. 它已经在真实 LLM 上做了定向验证：fix_a 6/6，control 2/6（详见第 4 节）。

**什么时候选 (b)**：如果团队规定 `week07/logs/` 不可改，且仍希望 gold 保持 KB-115。此时至少要把 (b) 的 cause 补全；但根据 improved trial 1 的 `ruled_out` 证据，(b) 单独使用的成功率不应被高估，建议同时把 hard10 的 `discriminator` 改成「HSE 等待导致 clock init 不完成」并补一条「无回退」日志（那就又回到 (a) 了）。

**什么时候选 (c)**：如果团队认为「日志是真实采集、不可修改」，且 benchmark 的标签必须服从输入。此时建议用严格版 `expected_kb: "KB-102"`，不要用宽松版双 KB；否则 hard10 不再测量任何东西。若连「看门狗是根因」也不愿承认，则用 (c') 标 `should_refuse`。

**不要做的事**：不要同时改日志和 KB-115 cause，除非把它们作为一个「夹具修复包」明确记录；否则无法区分是日志修复还是 KB 措辞修复带来的提升。本轮 fix_a 只改了日志，因此 6/6 的提升可以归因到日志（在 n=6 的范围内）。

---

## 4. 定向验证结果

### 4.1 方法（可复现）

- **用例**：`week08/hard_cases.jsonl` 的 hard10 行，只把 `log_file` 指向临时目录（control 或 fix_a），其余字段不变。
- **临时目录**：系统临时目录 `C:\Users\wwwzk\AppData\Local\Temp\hard10_forensics_echdh246`；未改 `week07/logs/`。脚本 `run_hard10_probe.py` 在临时目录，运行完已删除。
- **全局覆盖**：先 `import week07.diagnose as d`，确认 `DiagnosticAgent.__init__` 在构造时读取模块全局 `DEFAULT_LOG_DIR`（`week07/diagnose.py:237`），再 `d.DEFAULT_LOG_DIR = Path(tmpdir)`。
- **配置**：`week08.experiment.CONFIGS` 的 baseline / improved 两个 system prompt；`max_tokens=DIAGNOSIS_MAX_TOKENS`（4096）；`max_steps=8`；`temperature=0.0`（`week07/diagnose.py:440` 的 `chat()` 调用固定值）。
- **k=3**：每个条件 × 每个配置 3 次，共 2 条件 × 2 配置 × 3 = **12 次诊断调用**（正好用满上限）。
- **评分**：`week07.eval_diagnose.grade_case`；记录 `kb_id`、`sufficient`、`top1/top3`、`reason`、完整 `root_cause`、`alternatives`、`ruled_out`、每次 tool call（含 `search_kb` 的 query 与重放分数）。
- **错误**：12 次全部返回，无 LLM/基础设施错误；总耗时约 170.3 s（control 平均 11.4 s/次，fix_a 平均 16.9 s/次）。

### 4.2 结果表

> `top-3` 列是 `grade_case` 的布尔结果（root_cause + alternatives 前 3 个候选是否命中 expected keywords 且 kb_id 正确）。`首条检索 top-3` 是该 trial **第一条** `search_kb` query 的精确重放结果（`id:score`），不是历史记录；模型实际请求 `top_k=5`，表中统一截到前 3。

| 条件 | 配置 | 试验 | kb_id | sufficient | top-3 | reason | 根因摘要 | 首条检索 top-3 |
|---|---|---|---|---|---|---|---|---|
| control | baseline | 1 | KB-102 | True | FAIL | wrong_kb | IWDG 在 boot 完成前到期；HSE 启动停顿是 boot blocker/delay | KB-102:6, KB-115:5, KB-106:3 |
| control | baseline | 2 | KB-115 | True | PASS | ok | HSE 晶振未起振，boot 在时钟初始化阻塞超过看门狗周期 | KB-102:6, KB-115:5, KB-116:5 |
| control | baseline | 3 | KB-102 | True | FAIL | wrong_kb | IWDG 复位循环；HSE 失败是 boot blocker，回退本身不复位 | KB-106:4, KB-103:3, KB-115:3 |
| control | improved | 1 | KB-102 | True | FAIL | wrong_kb | 看门狗是 proximate cause；HSE 是 underlying boot blocker | KB-115:5, KB-102:3, KB-106:3 |
| control | improved | 2 | KB-115 | True | PASS | ok | HSE 未起振，clock init 阻塞，IWDG 是 downstream | KB-102:6, KB-115:5, KB-106:3 |
| control | improved | 3 | — | False | FAIL | refused_valid_case | 证据不足：日志不能区分 HSE 阻塞与回退后其他阻塞；时间戳自相矛盾 | KB-115:5, KB-102:3, KB-106:3 |
| fix_a | baseline | 1 | KB-115 | True | PASS | ok | HSE 未起振，clock init 被阻塞（无回退），IWDG 复位 | KB-115:3 |
| fix_a | baseline | 2 | KB-115 | True | PASS | ok | HSE 未起振，PLL 需要 HSE 且无回退，boot 未到 main | KB-102:6, KB-115:5, KB-106:3 |
| fix_a | baseline | 3 | KB-115 | True | PASS | ok | HSE 振荡器未起振，clock init 阻塞，IWDG 复位 | KB-115:6, KB-106:4, KB-116:4 |
| fix_a | improved | 1 | KB-115 | True | PASS | ok | HSE 晶振未振荡，PLL 时钟源不就绪，无回退，main 未运行 | KB-115:6, KB-116:4, KB-017:1 |
| fix_a | improved | 2 | KB-115 | True | PASS | ok | clock init 因 PLL 需要 HSE 且无回退而中止，IWDG 是下游 | KB-102:6, KB-115:5, KB-106:3 |
| fix_a | improved | 3 | KB-115 | True | PASS | ok | HSE 振荡器未起振，clock init 阻塞（无 HSI 回退），IWDG 复位 | KB-115:6, KB-102:5, KB-106:4 |

### 4.3 汇总

| 条件 | baseline top-3 | improved top-3 | 合计 | KB-115 次数 | 拒答次数 |
|---|---|---|---|---|---|
| control（原始日志） | 1/3 | 1/3 | **2/6** | 2/6 | 1 |
| fix_a（推荐日志） | 3/3 | 3/3 | **6/6** | 6/6 | 0 |

- **【事实】** control 与 fix_a 的差异：2/6 vs 6/6，Fisher 精确检验（双侧）**p=0.0606**。
- **【推断】** 这个 p 值在 n=6 下只能说明「值得在完整 20 例上复跑」，不能单独作为统计证明。fix_a 的价值主要来自机制：它移除了日志对 gold 的反证，模型在 fix_a 下的 root_cause 都明确引用了「clock init blocked / no fallback」这一行。
- **【事实】** 两臂在 fix_a 下都是 3/3，说明修复没有偏向某一臂；它修复的是夹具，不是 treatment。

### 4.4 检索可见性（本轮受控运行）

| 条件 | query 总数 | KB-115 进入 top-3 的 query 数 | 每次试验至少一次可见？ |
|---|---|---|---|
| control | 11 | 7 | 是（6/6 次试验） |
| fix_a | 12 | 10 | 是（6/6 次试验） |

**结论**：在本轮运行中，KB-115 在每次试验里都至少被一条 query 检索到并进入 top-3。失败不是「KB-115 完全不可见」，而是「模型在可见的 KB-102 与 KB-115 之间选了 KB-102」。control 的 query 往往分成两类：第一类含 HSE（KB-115 可见），第二类含 IWDG/watchdog/boot（KB-102 排第一，KB-115 掉到第 4–8）；模型最终常被第二类拉向 KB-102。fix_a 的日志让第一类 query 带上 `clock init blocked`，KB-115 稳定进入前列，模型的选择随之改变。

### 4.5 关键引文（全部来自本轮 12 次运行的完整 `root_cause`，非截断的 `trials.csv`）

1. **control / improved / trial 1（选 KB-102，但理解完整链条）**：
   > 「The IWDG-driven reset loop is therefore the proximate cause of the repeated reboots; the non-starting HSE (KB-115: crystal/load-cap fault) is the underlying boot blocker that makes boot exceed the watchdog timeout.」
2. **control / improved / trial 3（拒答，指出日志自相矛盾）**：
   > 「Nothing in the log ties the IWDG expiry to the clock stall rather than to a generic early-boot blocker. The timeline is also internally inconsistent... a 500 ms wait could not have completed inside a sub-500 ms attempt, so it is unproven whether the reset happens during the HSE wait, after the HSI fallback, or at a later boot stage.」
3. **control / baseline / trial 3（选 KB-102，但承认回退）**：
   > 「the HSE startup failure is the boot blocker rather than an independent cause (the fallback to HSI does not by itself reset the device).」
4. **fix_a / improved / trial 2（选 KB-115，引用新日志的阻塞行）**：
   > 「per line 3 the clock init aborts because the PLL requires HSE and no fallback clock is configured. Because clock init never completes, main() is never reached (line 6), so the IWDG is never fed and expires...」

### 4.6 统计说明

- round7 的 hard10 只有 3 次/臂；1/3 vs 0/3 的 Fisher p=1.0。
- round6+7 合并 1/6 vs 2/6 的 Fisher p=1.0；improved 在 round6 是 2/3，round7 是 0/3（1/3 vs 3/3 的 KB-102 选择率，p=0.4）。**不能**从这些数据得出「improved prompt 稳定偏向 KB-102」。
- 本轮 control 的 improved 是 1/3，与 round7 的 0/3 不同，进一步说明单轮 3 次的波动很大。
- fix_a 的 6/6 vs control 2/6（p=0.061）是**定向可行性验证**，不是完整难例集的效应量；不要把它写进 round7 的 75.0%/90.0% 对比里。

---

## 5. 残余风险与不能证明的事

1. **历史检索无法证实**：`week08/hard/trials.csv` 没有 search query/score 列；`root_cause` 还被截断到 400 字符（`week08/experiment.py:434`），`alternatives` 根本不落盘。因此 round7 的「检索得分偏向 KB-102」只能推断，不能证明。
2. **模型版本不可证实**：trials.csv 没有记录模型权重/版本；本轮 `group/claude-chain` 与 round7 是否完全同一模型无法从仓库证明。本轮结果只能说明「在当前端点上的行为」。
3. **样本小**：hard10 每臂 3 次；fix_a 的 6/6 也只有 6 次。Fisher p=0.061 不等于「已证明」；需要在完整 20 例 hard set 上复跑，并保留 search 明细。
4. **合成日志不是物理证据**：本报告只能证明「日志文本是否支持标注」，不能证明真实板子上 HSE 晶振是否真的坏了。gold 是设计选择，不是测量结果。
5. **(b)/(c) 未做真实 LLM 验证**：12 次预算全部用于 control + fix_a。方案 (b) 的副作用（hard05 distractor）和方案 (c) 的通过率变化都是基于代码/历史数据的推断，没有本轮实测。
6. **没有跑完整难例集**：fix_a 只改了 hard10 的日志，按理不影响其他 case；但没有跑 20 例回归，不能排除评测脚本/缓存层面的意外。
7. **fix_a 可能降低难度**：新日志的 `clock init blocked: HSE required for PLL, no fallback` 比原日志更明确；模型不再需要处理「回退成功」的反证。它仍然需要把 HSERDY=0 映射到晶振/负载电容（KB-115），但推理步数少了一步。若要保持原难度，可考虑更隐晦的写法（例如只写 `PLL lock timeout`，不写 `no fallback`），但那会重新引入歧义，不推荐。
8. **preflight 不会抓这类问题**：`week08/preflight_hard.py:48-56` 的 `check_discriminator()` 只检查 `discriminator` 字段非空，不检查日志是否真的包含该 discriminator 的证据。hard10 能通过 preflight，正是因为这道检查是「存在性」而非「证据一致性」。建议后续加一个离线检查：discriminator 的关键词/测量值必须能在日志中找到对应行（例如 `500 ms`、`IWDG`），并且不能有与该因果链冲突的行（例如 `falling back`）。同理，preflight 的 KB 检查用 `symptom + expected_keywords`（含 gold 词）做 query，也不是真实 agent 检索分布的代理（见 2.2(2)）。
9. **时间戳问题在方案 (a) 中被修掉，但在方案 (b)/(c) 中仍然存在**：如果团队选 (b) 或 (c)，模型仍可能像本轮 control improved trial 3 那样以「时间戳自相矛盾」为由拒答，或者以「回退已发生」为由排除 KB-115。选 (b)/(c) 时应同时决定是否接受这个残差。
10. **无法证明模型「没看懂」**：相反，本轮 control improved trial 1 的 root_cause 明确写出了「proximate vs underlying」的完整链条。失败点是单一 `kb_id` 约定与 gold 的「最上游」要求之间的规格歧义；这一点无法用当前评分器区分「理解但选了近因」与「没理解」。
11. **control 日志副本的换行符**：临时副本通过 `Path.read_text`/`write_text` 写入，Windows 下可能由 CRLF 变成 LF；`read_log` 用 `splitlines()` 读取，模型看到的行文本相同。没有做逐字节比对，但内容逐行一致。

---

### 附：本次未修改的仓库文件

除本报告 `week08/hard/audit/hard10_forensics.md` 外，未修改仓库任何文件；`week07/logs/hard10.log`、`week07/knowledge.jsonl`、`week08/hard_cases.jsonl` 均保持原样。临时脚本与临时日志位于系统临时目录，已在取证结束后删除。
