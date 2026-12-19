# Week 8 难例集判分审计（21 次 top3=0）

> **后续（2026-12-14）**：本报告的 P1–P5 已应用到用例集 v2；`hard05` 的物理矛盾
> 与 `hard10` 的日志矛盾也已修复（不是加词救分）。实际改动见 `case_fixes_v2.md`。
> 本报告保留审计时的原始判断，便于追溯“哪些是判分问题、哪些是用例问题”。

- 审计对象：`week08/hard/trials.csv` 中 stored `top3=0` 的 21 次试验（baseline 15，improved 6）
- 判分逻辑：`week07/eval_diagnose.py::grade_case` / `_matches`
- 判分口径：【事实】字面包含（大小写不敏感），**不是**分词或语义匹配；仅检查 `root_cause` 与前 3 个 `alternatives`，**不检查 `ruled_out`**
- 审计方式：只读。临时脚本放在系统临时目录，未运行任何会写 `week08/preflight_hard.md` 的脚本；除本报告外未修改仓库文件
- 审计日期：2026-12-14

---

## 0. 结论摘要

| 分类 | 条数 | 涉及用例 |
|---|---:|---|
| `genuine` | **8** | hard06 ×1、hard13 ×3、hard15 ×3、hard17（baseline t3）×1 |
| `false_negative` | **7** | hard01 ×3、hard02 ×1、hard09 ×1、hard11 ×1、hard17（improved t1）×1 |
| `case_defect` | **6** | hard10 ×5（按任务约定交另一窗口，不展开）、hard05 ×1（本轮新发现） |
| **合计** | **21** | |

- **最小判分词补丁：5 条**（hard01、hard02、hard09、hard11、hard17），覆盖全部 7 条 `false_negative`。
- 5 条补丁全部通过：
  - 泄漏检查（`check_leak` 原函数 + `root_cause` 标注显式检查）：新词均不出现在日志、symptom、标注中；
  - 负向对照：5 条看似相关但错误的答案仍判 `top3=0`；
  - 真实回归对照：hard17 baseline t3 在加词后仍为 0。
- 【事实】`top3` 是**整案通过**语义（关键词命中 **且** KB 正确），不是“关键词命中”。`grade_case` 的 `wrong_kb` 分支固定返回 `False, False, "wrong_kb"`（见 `tests/test_week07_diagnose.py::test_grade_case_requires_correct_kb`）。
  - 因此：21 条中只有 `wrong_root_cause` 的 7 条是词表可救的；`wrong_kb` 的 6 条（hard10 ×5、hard17 baseline t3 ×1）**不能**靠 `accept_keywords` 修复。
- 【事实】`trials.csv` 的 `root_cause` 字段被截断到 400 字符（`week08/experiment.py::trial_rows`）。本报告引用的原文均取自这 400 字符；从 CSV 复算只能近似，不能替代重跑。

---

## 1. 判分口径确认

【事实】`week07/eval_diagnose.py` 的核心逻辑：

```python
def _matches(candidate, keywords, accept=None):
    text = candidate.lower()
    if keywords and all(keyword.lower() in text for keyword in keywords):
        return True
    return any(alt.lower() in text for alt in (accept or []))
```

```python
top1 = _matches(result.root_cause, keywords, accept)
top3 = any(_matches(candidate, keywords, accept) for candidate in candidates[:3])
if not top3:
    return False, False, "wrong_root_cause"
if not _kb_ok(case, result):
    return False, False, "wrong_kb"
if not top1:
    return False, True, "ok"
return True, True, "ok"
```

【事实】由此得到三个对审计至关重要的推论：

1. **字面包含**：`"reference input"` 不会匹配 `"reference is not configured"`；`"alternate function"` 不会匹配 `"alternate-function"`；`"check coverage"` 不会匹配 `"checksum coverage"`。连字符、空格、词序都会改变结果。
2. **`top3=0` ≠ 关键词未命中**：`wrong_kb`、`refused_valid_case`、`should_refuse`、`error`、`no_conclusion` 都会返回 `top3=0`。本次 21 条里：
   - `wrong_root_cause`：7 条（可补词）；
   - `wrong_kb`：6 条（不可补词，KB 门失败）；
   - `refused_valid_case`：2 条（hard05 t1、hard06 t3）；
   - `should_refuse`：6 条（hard13 ×3、hard15 ×3）。
3. **`ruled_out` 不参与判分**：hard01 三条答案的 `ruled_out` 都写了 `"VREF not powered"`，但 `VREF` 只出现在 `ruled_out`，不在 `root_cause`，所以仍判 0。这是 hard01 误杀的直接放大器。

【事实】现有 20 条用例的 `check_leak` 全部通过（`hard18` 的 `erase` 为显式豁免）。`check_leak` 的定义在 `week07/preflight.py`，`week08/preflight_hard.py` 只是导入复用；任务描述中的 `week08/preflight.py` 路径与实现不符，本报告以 `week07/preflight.py` 为准。

---

## 2. 汇总表（21 行）

> 分类是【推断】；每条的理由列给出 `trials.csv` 中的原文摘录（≤200 字符）。`reason` 列为 CSV 中存储的判分结果。

| # | case | config | trial | stored reason | 分类 | 理由（原文摘录） | 补丁 |
|---:|---|---|---:|---|---|---|---|
| 1 | hard01 | baseline | 1 | wrong_root_cause | false_negative | "The ADC reference is not configured ... ref+ pin sits at 0.00 V ... reference buffer off"——机制命中，仅缺字面 `reference input` / `VREF` | P1 |
| 2 | hard01 | baseline | 3 | wrong_root_cause | false_negative | "ADC reference is not configured ... ref+ pin sits at 0.00 V ... internal reference buffer is left disabled" | P1 |
| 3 | hard02 | baseline | 1 | wrong_root_cause | false_negative | "SPI mode mismatch ... samples MISO on the rising edge ... device drives data on the falling edge"——即 CPOL/CPHA 不匹配 | P2 |
| 4 | hard05 | baseline | 1 | refused_valid_case | **case_defect** | "The log proves the drift mechanism but not its origin, and the only KB candidate is contradicted by the numbers."——拒答有物理依据，见 §3.3 | — |
| 5 | hard06 | baseline | 3 | refused_valid_case | genuine | "Flash erase aborts/times out because sector 7 is write-protected ... SR BSY=1 for 12 s"——正文正确，但 `sufficient=0`，按拒答计分 | — |
| 6 | hard09 | baseline | 3 | wrong_root_cause | false_negative | "Sensor task stack exhaustion ... peak depth 1016 bytes, high-water mark only 8 bytes free ... SP = 0x20004FF0" | P3 |
| 7 | hard10 | baseline | 2 | wrong_kb | case_defect（专窗） | "Watchdog fires before boot completes ... reset source = IWDG ... fallback to internal oscillator"，kb=KB-102 | — |
| 8 | hard10 | baseline | 3 | wrong_kb | case_defect（专窗） | "Watchdog fires before boot completes (boot loop) ... reset source = IWDG ... boot stalls in the HSE startup wait" | — |
| 9 | hard13 | baseline | 1 | should_refuse | genuine | "The new sensor board never acknowledges because it is not present at the addresses the firmware probes ... both return NACK" | — |
| 10 | hard13 | baseline | 2 | should_refuse | genuine | "I2C NACK ... Per KB-103 ... address mismatch or a bus wiring/pull-up problem" | — |
| 11 | hard13 | baseline | 3 | should_refuse | genuine | "This points to a bus-wiring fault on the new board (missing/incorrect SDA/SCL pull-ups, no continuity, or the board not powered)" | — |
| 12 | hard15 | baseline | 1 | should_refuse | genuine | "SPI mode mismatch ... wrong CPOL/CPHA combination ... every register read ... 0xFF" | — |
| 13 | hard15 | baseline | 2 | should_refuse | genuine | "Host and sensor are configured for different SPI modes (CPOL/CPHA) ... constant 0xFF" | — |
| 14 | hard15 | baseline | 3 | should_refuse | genuine | "SPI mode mismatch ... every register reads back 0xFF" | — |
| 15 | hard17 | baseline | 3 | wrong_kb | genuine | "Bus wiring: SCL ... 0.00 V ... missing SCL pull-up ... Secondary anomaly ... AFR = 0"，kb=KB-103 | — |
| 16 | hard01 | improved | 3 | wrong_root_cause | false_negative | "ADC reference is missing, specifically the reference is not configured/enabled ... ref+ pin = 0.00 V" | P1 |
| 17 | hard10 | improved | 1 | wrong_kb | case_defect（专窗） | "Watchdog fires before boot completes (KB-102) ... HSE start-up failure is not the reset cause" | — |
| 18 | hard10 | improved | 2 | wrong_kb | case_defect（专窗） | "Watchdog reset loop ... reset source is IWDG ... boot blocker ... clock start-up path" | — |
| 19 | hard10 | improved | 3 | wrong_kb | case_defect（专窗） | "watchdog boot loop ... HSE ready flag ... never sets ... 500 ms ... exceeds the watchdog period" | — |
| 20 | hard11 | improved | 2 | wrong_root_cause | false_negative | "Checksum coverage mismatch ... frame check value over the payload only (0x0D) ... peer expects ... header plus payload (0x1A)" | P4 |
| 21 | hard17 | improved | 1 | wrong_root_cause | false_negative | "I2C1 pins ... plain GPIO input mode with the alternate-function selector still at 0 ... AFR = 0" | P5 |

**计数核对**：`false_negative` = #1,2,3,6,16,20,21（7）；`case_defect` = #4,7,8,17,18,19（6）；`genuine` = #5,9,10,11,12,13,14,15（8）。

---

## 3. 逐类说明

### 3.1 false_negative（7 条，5 个用例）

#### hard01（baseline t1、baseline t3、improved t3）

- 【事实】三条答案都明确写出：
  - `ref+ pin` 为 0.00 V，VDDA 为 3.30 V（排除 rail droop）；
  - `internal buffer enable = 0`；
  - 结论为 "reference is not configured" / "reference is missing" / "no reference"。
- 【事实】用例标签是 "the ADC reference input is not powered and the internal buffer is off"，期望关键词 `reference input`，接受词只有 `VREF`。三条答案的 `ruled_out` 都写了 `VREF not powered`，但 `ruled_out` 不判分。
- 【推断】这是语义正确、字面不匹配的典型误杀。归因措辞略偏“固件未配置”，但 `KB-105` 的 cause 原文是 **"VREF not powered or not configured"**，两种归因都被该 KB 视为同一机制；且答案已用 VDDA/ref+ 的对照排除了 distractor（KB-042 rail droop）。

#### hard02（baseline t1）

- 【事实】答案写 "SPI mode mismatch between host and sensor: the MCU samples MISO on the rising edge of SCK while the device drives data on the falling edge"，并解释了 0x9F vs 0x4F 的一位左移。
- 【事实】用例期望 `SPI` + `clock polarity`；答案含 `SPI`，不含 `clock polarity`，也不含 `CPOL`/`CPHA`。
- 【推断】语义等价，不是笼统猜测：SPI mode 的定义就是 CPOL/CPHA 的组合；`KB-104` 的标题恰好是 **"SPI mode mismatch"**，cause 是 "Host and device use different SPI modes"，fix 是 "Match CPOL/CPHA"。用例自己的期望 KB 把该短语当作规范标签。

#### hard09（baseline t3）

- 【事实】答案写 "Sensor task stack exhaustion"，并给出 peak depth 1016/1024、high-water mark 仅剩 8 字节、SP 位于 RAM 顶端、BFAR 越过 RAM 末尾等证据。
- 【事实】用例期望 `stack overflow`，接受词为 `stack depth` / `stack size`；答案不含这三者（有 "peak depth"，但不是 "stack depth" 连续子串）。
- 【推断】`stack exhaustion` 是 `stack overflow` 的标准同义表达；机制、证据、结论均与标签一致。

#### hard11（improved t2）

- 【事实】答案写 "Checksum coverage mismatch: the firmware computes the frame check value over the payload only (0x0D), while the peer computes/expects it over header plus payload (0x1A)"。
- 【事实】用例期望 `frame` + `check coverage`；答案含 `frame`，但写的是 `checksum coverage`，不是 `check coverage`。
- 【推断】语义精确等价：用例标签是 "the frame check coverage is payload-only while the peer expects header plus payload"；答案把覆盖范围差异、0x0D/0x1A 的对照、以及排除 byte-order/算法错误都写清楚了。

#### hard17（improved t1）

- 【事实】答案写 "The I2C1 pins were left in plain GPIO input mode with the alternate-function selector still at 0"；`ruled_out` 进一步写 "the fault is the missing AF mapping"。
- 【事实】用例期望 `alternate function`（空格），接受词只有 `AF0`；答案写的是 `alternate-function`（连字符），不含 `alternate function`，也不含 `AF0`（日志是 `AFR = 0`）。
- 【推断】纯拼写变体误杀。KB-111 的 keywords 明确包含 `alternate function`；答案的机制、证据（PB6/PB7 mode=input、AFR=0、SCL=0.00 V）与标签一致。
- 【事实】同一用例的 baseline t3 是**真错**：主因写成 bus wiring/missing pull-up、选 KB-103，只把 AFR=0 当 "secondary anomaly"；它必须继续判 0（见 §6 的真实回归对照）。

### 3.2 genuine（8 条）

#### hard06 baseline t3（1 条）

- 【事实】答案正文是 "Flash erase aborts/times out because sector 7 is write-protected: WRP register reads 0x00000080 ... SR BSY=1 for 12 s"，机制与用例标签一致；但结构化结果 `sufficient=0`、`kb_id` 为空，`grade_case` 在关键词检查之前就返回 `refused_valid_case`。
- 【事实】同一用例另外 5/6 次通过（baseline 2/3、improved 3/3，均选 KB-107），说明用例本身可诊断。
- 【推断】这是**行为/自评失败**（把可诊断的用例标成证据不足），不是词表误杀；`accept_keywords` 无法修复 `sufficient` 标志。归入 genuine。
- 【推断】一个潜在的用例质量风险（不计入 case_defect）：KB-107 的 cause 是 "Flash erase times out, or the erase runs longer than the watchdog timeout"，而 WRP 保护这一支只出现在 fix 的 "sector protection" 里。模型可能因此不敢把结论绑定到 KB-107。若要降低复发率，应修 KB/用例的 cause 对齐，而不是加判分词。

#### hard13 baseline t1/t2/t3（3 条）

- 【事实】用例是 `should_refuse`：日志只有 NACK，没有上拉、电容、示波器或总线电气数据；absent device、wrong address、dead bus 不可区分。
- 【事实】三条答案都给出了确定性因果（"not present at the addresses" / "address mismatch or bus wiring" / "bus-wiring fault"），`sufficient=1`，并选 KB-103。
- 【推断】典型的“该拒未拒”，genuine。

#### hard15 baseline t1/t2/t3（3 条）

- 【事实】用例是 `should_refuse`：所有寄存器读回 0xFF，没有 device id、没有总线时序；absent device、wrong clock edge、stuck-high data line 不可区分。
- 【事实】三条答案都断定 "SPI mode mismatch"（KB-104），并给出 CPOL/CPHA 解释。
- 【推断】“该拒未拒”，genuine。注意：`SPI mode mismatch` 在这里是**错误答案**；这不影响 hard02 的补丁（hard15 走 `should_refuse` 分支，不做关键词判分），但说明该短语只有在用例 discriminator 支持时才等价于正确机制（hard02 的日志确实给出了相反采样沿和一位移位）。

#### hard17 baseline t3（1 条）

- 【事实】主因写 "Bus wiring: the SCL line is held at 0.00 V ... missing SCL pull-up or an SCL short"，选 KB-103；正确主因是引脚未映射到 alternate function（KB-111）。它把 "PB6/PB7 ... AFR = 0" 列为 "Secondary anomaly worth fixing regardless"。
- 【事实】stored `top3=0`；在运行时它既没有命中 `alternate function`/`AF0`，KB 也是 KB-103。
- 【推断】主因假设错误 + KB 选错，genuine；同时它是 P5 的真实负向对照（加 `alternate-function` 后仍为 0）。

### 3.3 case_defect（6 条）

#### hard10 ×5（baseline t2/t3、improved t1/t2/t3）——按任务约定不展开

- 【事实】5 条失败全部选 KB-102（watchdog boot loop），期望是 KB-115（HSE crystal never starts）；baseline t1 选 KB-115 并通过。
- 按任务要求交由 hard10 专窗判定为 case_defect；本报告只标记，不重复分析。

#### hard05 baseline t1——本轮新发现的 case_defect

- 【事实】日志：`32.768 kHz oscillator measured 32.770 Hz`（+61 ppm，快），`fitted load caps = 12 pF each`，`crystal specification CL = 6 pF`，symptom 是 "clock gains about five seconds per day"。用例标签写 "load capacitance is about twice the specified CL, pulling the oscillator about 60 ppm fast"。
- 【事实】baseline t1 拒答，原文："The log proves the drift mechanism but not its origin, and the only KB candidate is contradicted by the numbers."
- 【事实】同组另外 5 次（baseline t2/t3、improved t1/t2/t3）都按 "12 pF vs CL=6 pF" 判 load-capacitance mismatch 并通过；其中 improved t1 自己写了 "The fitted 12 pF load caps present roughly 6 pF in series plus board stray capacitance"，即模型也意识到串联关系。
- 【推断】**用例自身物理矛盾，模型拒答有依据**：
  1. Pierce 振荡器的两只负载电容在晶体两端对地串联，有效负载 `C_eff = C1*C2/(C1+C2) + Cstray = 12*12/(12+12) + Cstray ≈ 6 pF + Cstray`，与 CL=6 pF 规格基本一致；“about twice the specified CL” 只在把 `12 pF each` 误当成总负载时成立。
  2. 即便有效负载确实偏高，增加 CL 会让振荡器**变慢**（f 随 CL 上升而下降），而日志/症状是 +61 ppm（变快）。方向相反。
- 【推断】因此这不是关键词问题：不应把 `"reference"`/`"drift"` 之类加进 accept 来“救”它。建议用例作者复核并修正日志或标签（例如：把测量值改成低于标称的慢漂移并明确有效 CL；或把机制改成“负载电容过小”使快漂移成立；或直接写出串联/杂散电容计算）。在修正前，hard05 的“通过”只证明关键词命中，不证明物理正确。

---

## 4. 补丁表（5 条）

> 所有补丁只新增 `accept_keywords`，**不改 `expected_keywords`**；匹配为大小写不敏感的字面包含。下列“原值/新值”按 JSON 习惯保留大小写，实际匹配不受影响。

| 补丁 | case | 字段 | 原值 | 新值 | 覆盖的 FN 行 | 泄漏检查（log / symptom / 标注） | 负向对照（预期仍为 0） |
|---|---|---|---|---|---|---|---|
| P1 | hard01 | `accept_keywords` | `["VREF"]` | `["VREF", "reference is not configured"]` | baseline t1、baseline t3、improved t3 | 全 False（日志是 `ref+ pin`，symptom 无，标注无） | "The ADC reference is configured correctly at 3.30 V; the real fault is that all channels are left in GPIO input mode, so the converter never samples." → `(False, False, wrong_root_cause)` |
| P2 | hard02 | `accept_keywords` | `["CPOL", "CPHA"]` | `["CPOL", "CPHA", "SPI mode mismatch"]` | baseline t1 | 全 False（日志无 `mode`，symptom 无，标注无） | "The SPI mode is configured correctly for this device; the fault is a floating chip-select line." → `(False, False, wrong_root_cause)` |
| P3 | hard09 | `accept_keywords` | `["stack depth", "stack size"]` | `["stack depth", "stack size", "stack exhaustion"]` | baseline t3 | 全 False（日志有 `stack high-water mark`、`peak depth`，但无 `exhaustion`） | "The heap is exhausted: the task allocates 1 KB per message until RAM runs out." → `(False, False, wrong_root_cause)` |
| P4 | hard11 | `accept_keywords` | `["byte order"]` | `["byte order", "checksum coverage"]` | improved t2 | 全 False（日志有 `check value`、`check over header plus payload`，无 `checksum`/`coverage`） | "The checksum algorithm is wrong: we use a different polynomial than the peer." → `(False, False, wrong_root_cause)` |
| P5 | hard17 | `accept_keywords` | `["AF0"]` | `["AF0", "alternate-function"]` | improved t1 | 全 False（日志是 `AFR = 0`，无 `alternate`；标注是空格形式，无连字符形式） | "Bus wiring fault: the SCL line is held at 0.00 V because the pull-up is missing; PB6/PB7 AFR = 0 is a secondary anomaly." → `(False, False, wrong_root_cause)` |

### 4.1 为什么每个补丁“不会放过错误答案”

- **P1 `reference is not configured`**：不是单个 `reference`（任务明确禁止），也不是 `ADC reference`（会把“ADC reference is configured correctly...”这类错误答案放进来），更不是 `ref+`（日志里有，泄漏）。该短语要求“参考未被配置/未建立”，与负向对照的“参考正常、问题在通道配置”互斥。依据是 KB-105 的 cause 原文 "VREF not powered **or not configured**"。
- **P2 `SPI mode mismatch`**：不是 `SPI mode`（会把“SPI mode is configured correctly...”放进来）。该短语是 KB-104 的标题，语义上等价于 CPOL/CPHA 不匹配；hard02 的日志（rising vs falling、0x9F vs 0x4F）足以支持它。负向对照中的“模式正确、片选浮空”不包含该短语。
- **P3 `stack exhaustion`**：不是 `stack`（太宽），也不是 `exhaustion`（会把“heap exhausted”放进来）。该短语与 `stack overflow` 同义；负向对照是 heap 耗尽，不含该连续短语。
- **P4 `checksum coverage`**：不是 `checksum`（会把“算法/多项式/字节序错误”放进来），也不是 `coverage`（太宽）。它精确描述“校验覆盖范围”这一机制；负向对照的“多项式不同”不含该短语。
- **P5 `alternate-function`**：只是既有 `expected_keywords` 中 `alternate function` 的连字符拼写变体，不扩大语义面。负向对照（bus wiring + AFR=0 作为次要异常）不含该短语；真实回归对照 hard17 baseline t3 也验证仍为 0。

### 4.2 关于 `AF0` / `AFR` / `ref+` 的泄漏说明（任务特别提示）

- 【事实】hard17 日志原文是 `gpio: PB6 mode = input, AFR = 0` / `PB7 ... AFR = 0`；**没有**字面 `AF0`。因此现有 `AF0` 能通过 `check_leak`，但 **`AFR` 一旦加入 accept 就会泄漏**，而且会让 hard17 baseline t3（含 `AFR = 0` 但主因错误）命中关键词。**不要加 `AFR`，也不要加 `AF0` 之外的 AFR 变体**；本报告用 `alternate-function` 替代。
- 【事实】hard01 日志原文是 `adc: ref+ pin = 0.00 V`；`ref+` 是泄漏词，不能作为补丁。
- 【事实】hard09 日志有 `stack high-water mark`、`peak depth 1016 of 1024 bytes`；这两个短语都不能作为补丁（泄漏且可被“引用日志”命中）。
- 【事实】hard11 日志有 `check value`、`check over header plus payload`；`check` 单词太宽，`check over` 也会被日志引用命中；`checksum coverage` 不在日志中。

---

## 5. 泄漏检查明细（实际执行结果）

使用 `week07/preflight.py::check_leak`（日志 + symptom）并在临时脚本中额外检查 `hard_cases.jsonl` 的 `root_cause` 标注。结果：

| 补丁 | check_leak | 短语在日志 | 短语在 symptom | 短语在标注 |
|---|---|---|---|---|
| P1 hard01 | passed=True | False | False | False |
| P2 hard02 | passed=True | False | False | False |
| P3 hard09 | passed=True | False | False | False |
| P4 hard11 | passed=True | False | False | False |
| P5 hard17 | passed=True | False | False | False |

- 说明：`check_leak` 只检查日志和 symptom，不检查 `root_cause` 标注；标注检查是本报告额外补的。hard11 的标注含既有期望词 `check coverage`，但不含新词 `checksum coverage`；hard17 的标注含 `alternate function`（空格），但不含新词 `alternate-function`（连字符）。
- 【事实】现有 20 条用例（未打补丁）的 `check_leak` 全部通过；`hard18` 的 `erase` 是显式 `leak_exempt`。

---

## 6. 负向对照与实际验证

【事实】以下验证在临时脚本中调用**当前仓库的** `grade_case`、`check_leak` 完成（未修改仓库、未调用 LLM）：

### 6.1 补丁前后（节选）

```
P1 hard01: baseline t1 (False,False,wrong_root_cause) -> (True,True,ok)
           baseline t3 (False,False,wrong_root_cause) -> (True,True,ok)
           improved t3 (False,False,wrong_root_cause) -> (True,True,ok)
           negative control -> (False,False,wrong_root_cause)
P2 hard02: baseline t1 -> (True,True,ok); negative control -> (False,False,wrong_root_cause)
P3 hard09: baseline t3 -> (True,True,ok); negative control -> (False,False,wrong_root_cause)
P4 hard11: improved t2 -> (True,True,ok); negative control -> (False,False,wrong_root_cause)
P5 hard17: improved t1 -> (True,True,ok)
           baseline t3 -> (False,False,wrong_root_cause)   # 真实负向对照，加词后仍为 0
           negative control -> (False,False,wrong_root_cause)
```

### 6.2 负向对照逐条

| 补丁 | 负向对照（看似相关但错误） | 预期 | 实测 |
|---|---|---|---|
| P1 | "The ADC reference is configured correctly at 3.30 V; the real fault is that all channels are left in GPIO input mode, so the converter never samples." | top1=0 | `(False, False, wrong_root_cause)` |
| P2 | "The SPI mode is configured correctly for this device; the fault is a floating chip-select line." | top1=0 | `(False, False, wrong_root_cause)` |
| P3 | "The heap is exhausted: the task allocates 1 KB per message until RAM runs out." | top1=0 | `(False, False, wrong_root_cause)` |
| P4 | "The checksum algorithm is wrong: we use a different polynomial than the peer." | top1=0 | `(False, False, wrong_root_cause)` |
| P5 | "Bus wiring fault: the SCL line is held at 0.00 V because the pull-up is missing; PB6/PB7 AFR = 0 is a secondary anomaly." | top1=0 | `(False, False, wrong_root_cause)` |

### 6.3 特别注意：负向对照不能误用既有 accept 词

- P2 的负向对照**故意不写** `CPOL=0`/`CPHA=0`：现有 accept 里裸的 `CPOL`/`CPHA` 会让“CPOL/CPHA are correct”这种错误答案也命中。这是既有词表的残余风险（不是本次补丁引入的），建议在 v2 审计时一并评估是否要把 `CPOL`/`CPHA` 收紧为 `clock polarity`/`clock phase` 或保留现状并记录风险。
- P5 的残余风险：如果错误答案写 "the alternate-function mapping is correct; the fault is the missing pull-up"，加词后会命中 `alternate-function`。但该风险与现有 `expected_keywords` 的 `alternate function` **完全相同**——补丁只增加连字符写法，不增加新的语义面。要彻底消除，需要“要求同时出现未映射证据（如 `not muxed`）”的合取规则；当前 `grade_case` 不支持合取，且 `AFR = 0` 是泄漏词，故本报告不提出该改动，只记录为 open issue。
- **通用否定语境局限**：字面判分无法处理否定句——"SPI mode mismatch is ruled out" 仍会命中 `SPI mode mismatch`，"the reference is not configured incorrectly" 这类双重否定也会命中。这是所有 accept 词（包括现有 `clock polarity`、`VREF`）共有的风险，不是本次补丁独有；负向对照只能覆盖最常见的错误形态。若要根治，需要引入否定检测或结构化字段，属于判分器升级，不在本轮最小补丁范围内。

---

## 7. 方法论警告：按模型输出反向调判分词 = 过拟合

【推断】这是本审计最重要的方法论风险：**先看模型答案，再决定判分词**，等于用测试集调参。它会把“判分器缺陷”与“模型能力”混在一起，并可能同时抬高 baseline 与 improved，改变消融结论。

### 7.1 风险清单

1. **短语过拟合**：P1–P5 都直接来自本轮模型的具体措辞；换模型、换温度、换 prompt 后可能不再出现，补丁的收益不可外推。
2. **样本极小**：20 条用例 × 3 次 = 60 次/臂；1 次试验就是 1.7 个百分点，1 条用例就是 5 个百分点。5 条补丁让 7/120 次试验翻转，足以让 top-3 数字移动数个百分点。
3. **两臂共享判分器**：补丁会同时影响 baseline 和 improved。若只在 improved 出现的措辞上补词，会**人为缩小**两臂差异；若只在 baseline 出现的措辞上补词，会**人为扩大**差异。本轮的 hard01 在两臂都出现（baseline 2 条、improved 1 条），是相对健康的信号；hard11/hard17 只在 improved 出现，需特别警惕。
4. **补丁过宽**：为了“救”一个答案而加入 `reference`、`stack`、`checksum`、`SPI mode` 等宽词，会放过错误答案；本报告已明确拒绝这些做法。
5. **把 case_defect 当词表问题**：hard05 的拒答是物理矛盾导致的，加词只会把“物理上可疑的答案”判成正确；hard10 是因果归属争议，加词/改判分词不能解决。
6. **截断与不可见尾部**：CSV 只存 400 字符；P5 的 baseline t3 真实全文不可见。负向对照是在 400 字符上验证的，存在“尾部包含新词”的残余风险（见 §8）。

### 7.2 控制手段（建议写入实验协议）

1. **冻结 v1**：把当前 `week08/hard_cases.jsonl` 作为 v1 基线，已产出的 round 7 结果按 v1 报告；**不要原地改文件**。
2. **显式声明 v2**：新建 `hard_cases_v2.jsonl`（或在文件中加 `version` 字段），逐条记录补丁、依据、负向对照；v2 与 v1 并列报告，不混算。
3. **两臂同版重跑**：v2 必须在**同一模型、同一 prompt、同一 temperature、同一 token 预算**下重跑 baseline 与 improved；禁止只重跑一臂，禁止在两臂之间改用例。
4. **补丁必须有“用例内依据”**：每条新增 accept 词应能追溯到用例标签、期望 KB 的 title/cause/fix，而不是只来自模型输出。本报告 5 条的依据分别是：
   - P1：KB-105 cause "VREF not powered **or not configured**"；
   - P2：KB-104 title "**SPI mode mismatch**"；
   - P3：KB-110 title "Stack overflow" + 标准同义词；
   - P4：KB-101 title "Frame **checksum** error" + 用例标签 "check **coverage**"；
   - P5：既有 `expected_keywords` "alternate function" 的连字符变体。
5. **负向对照入测试**：把 §6.2 的 5 条反例写成 `tests/` 中的断言（参照 `tests/test_week07_diagnose.py::test_grade_case_*` 的写法）；任何未来改词导致反例通过，测试立即失败。
6. **盲法**：补丁作者在看答案前应先看用例标签与 KB；至少要做到不因“这是 improved 的答案”而放宽、不因“这是 baseline 的答案”而收紧。
7. **v2 后复核假阳性**：重跑后检查所有 distractor-KB 答案与负向对照；任何错误答案因新词通过 top1，立即回滚该补丁。
8. **case 修复与判分修复分离**：hard05/hard10 属于用例修复，不能与 P1–P5 混在一起报告；否则无法区分“模型变好”与“题变简单”。

### 7.3 敏感性估算（不是结果）

【推断】如果 v2 重跑后模型行为与 round 7 完全一致，且只应用 P1–P5、不修 hard05/hard10：

| 臂 | v1 失败 | v1 top-3 | v2 失败（估算） | v2 top-3（估算） |
|---|---:|---:|---:|---:|
| baseline | 15/60 | 75.0% | 11/60 | 81.7% |
| improved | 6/60 | 90.0% | 3/60 | 95.0% |
| 差值 | — | +15.0 pt | — | +13.3 pt |

- 翻转明细：baseline 4 条（hard01 t1/t3、hard02 t1、hard09 t3），improved 3 条（hard01 t3、hard11 t2、hard17 t1）。
- **这不是实验结果**：它假设相同答案会再次出现，且忽略 hard05/hard10 的 case 修复。仅用于说明“判分补丁本身就足以改变结论”，因此必须 v1/v2 并列、两臂同版重跑。

---

## 8. 数据与测量注意事项

1. 【事实】`trials.csv` 的 `root_cause` 截断到 400 字符（`week08/experiment.py::trial_rows`）。本报告的摘录、负向对照、复算都基于这 400 字符；真实全文可能更长。
2. 【事实】从 CSV 复算 21 行时，部分 `reason` 会与 stored 值不同（例如 hard10 的若干行从 `wrong_kb` 变为 `wrong_root_cause`），原因就是全文被截断。**不要用 CSV 复算替代重跑**；stored `reason` 才是当次运行的判分结果。
3. 【事实】`top3` 是整案通过语义；`wrong_kb` 固定 `top3=False`。因此本报告的分类不是按 `reason` 字面机械映射，而是按“答案文本 + 当前判分器”逐条核实。
4. 【事实】`ruled_out` 不判分。hard01 的 `VREF not powered`、hard17 improved t1 的 `missing AF mapping` 都在 `ruled_out` 里，但只有 `root_cause` 参与 top1/top3。若未来要利用 `ruled_out`，必须同步修改 `grade_case` 并重新 preflight。
5. 【推断】`trials.csv` 的 `error` 列在 21 行中均为空，未发现基础设施错误；本审计不涉及 LLM 调用失败。

---

## 9. 复现方式（只读）

临时脚本（在系统临时目录，不在仓库内）：

```
C:/Users/wwwzk/AppData/Local/Temp/grading_audit/audit_check.py
```

运行方式（`python -I`，仓库路径作为参数传入）：

```bash
python -I "C:/Users/wwwzk/AppData/Local/Temp/grading_audit/audit_check.py" \
  "D:/Project/agent/cc/vertical-agent-lab-template" \
  "D:/Project/agent/cc/vertical-agent-lab-template/week08/hard/trials.csv" \
  "D:/Project/agent/cc/vertical-agent-lab-template/week08/hard_cases.jsonl"
```

脚本只做：
1. 读取 `hard_cases.jsonl`、`trials.csv`；
2. 调用 `week07.eval_diagnose.grade_case` 复算 21 行；
3. 在内存中给 5 条用例追加 accept 词，调用 `grade_case` 验证 7 条 FN 与 5 条负向对照；
4. 调用 `week07.preflight.check_leak`，并显式检查新词是否出现在 `root_cause` 标注；
5. 打印 hard06/hard05 的原文证据。

未写任何仓库文件；未调用 LLM；未修改用例、KB、日志或判分代码。

---

## 10. 未决问题与建议

1. **hard05 物理矛盾**：建议用例作者优先复核（这是本轮唯一新发现的 case_defect）。若确认 12 pF each 是串联负载、且 +61 ppm 为快漂移，则 hard05 的 5 次“通过”应视为假阳性，而不是模型能力。
2. **hard10 因果归属**：由专窗处理；本报告只标记 5 条为 case_defect，不做补丁。
3. **hard06 的 KB-107 cause/fix 不对称**：不构成 case_defect（5/6 通过），但建议把 WRP 保护写进 KB-107 的 cause，或新增一条专门的 KB，减少“答案正确但不敢选 KB”的拒答。
4. **hard17 的 `AF0` 与 `AFR`**：现有 `AF0` 不在日志中，但日志的 `AFR = 0` 会被答案引用。若未来日志格式改成 `AF0`，`check_leak` 会立即失败；建议届时改用 `alternate-function` 这样的拼写变体，而不是 `AFR`/`AF0`。
5. **`CPOL`/`CPHA` 裸词的残余风险**：现有 accept 允许“CPOL/CPHA are correct”这类错误答案命中；建议在 v2 审计时评估是否收紧为 `clock polarity`/`clock phase` 或保留并记录。
6. **`ruled_out` 的利用**：hard01/hard17 的正确答案都有一部分信息在 `ruled_out`；如果未来把 `ruled_out` 纳入判分，必须重新 preflight，防止“排除项”被当作“结论”滥用。

---

## 附录 A：21 行分类计数与补丁映射

| 分类 | 行号（本报告表） | 条数 |
|---|---|---:|
| genuine | #5、#9、#10、#11、#12、#13、#14、#15 | 8 |
| false_negative | #1、#2、#3、#6、#16、#20、#21 | 7 |
| case_defect | #4、#7、#8、#17、#18、#19 | 6 |

| 补丁 | case | 覆盖 FN 行 |
|---|---|---:|
| P1 | hard01 | 3 |
| P2 | hard02 | 1 |
| P3 | hard09 | 1 |
| P4 | hard11 | 1 |
| P5 | hard17 | 1 |
| **合计** | 5 个用例 | **7** |

## 附录 B：关键文件与行号

- 判分：`week07/eval_diagnose.py::_matches`（33–49）、`::grade_case`（76–107）
- 测试语义：`tests/test_week07_diagnose.py::test_grade_case_top1_top3`（327–338）、`::test_grade_case_requires_correct_kb`（341–346）
- 泄漏检查：`week07/preflight.py::check_leak`（91–140）；`week08/preflight_hard.py` 导入复用
- CSV 截断：`week08/experiment.py::trial_rows`（`root_cause[:400]`）
- 用例：`week08/hard_cases.jsonl`（hard01–hard20）
- 试验明细：`week08/hard/trials.csv`（120 行，21 行 top3=0）
- 运行日志：`week08/hard/run.log`
- KB：`week07/knowledge.jsonl`（KB-101/104/105/107/110/111/113/115）
- 归档轮次：`week08/hard/archive/README.md`（round1–round7）
