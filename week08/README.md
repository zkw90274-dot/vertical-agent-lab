# Week 08：诊断评测 + 失败分析 + 一次改进

**目标**：用数据证明改进有效，而不是“感觉更准了”。

## 交付物

- eval_report.md：根因准确率/步数/工具准确率/危险动作率
- before_after.csv
- failure_analysis.md

## 验收标准

- [ ] 有明确 before/after
- [ ] 危险动作率 = 0
- [ ] 失败分类有例子、有对策

## 参考实现（建议先自己写一遍，再看）

- `experiment.py`：同一套 24 条用例（直接读 `week07/cases.jsonl`，含 4 条应拒答用例），跑 baseline 和 improved 两个配置，每个 case 跑 k 次（默认 3），计算 pass@1 / pass^3、top-1/top-3、平均步数、工具成功率、工具覆盖率、危险动作率
- `preflight.py`：**无 LLM 预检**，验证“只改一个变量”、prompt 是严格超集、pass^k 数学、9 类失败分类可达、三份交付物可生成
- `preflight.md`：当前预检结果（6 项 / 0 失败），并记录了预检发现并修复的 3 个数据问题
- `IMPROVED_PROMPT`：**只改一个变量**——在 system prompt 中加入“conclude 前至少交叉验证两条独立证据；KB 匹配弱或证据冲突时重新查询”
- 失败分类：`parsing` / `retrieval` / `tool` / `premature_conclusion` / `hypothesis` / `max_steps` / `unsafe_write` / `llm_error`
- 自动生成三份交付物：
  - `eval_report.md`
  - `before_after.csv`
  - `failure_analysis.md`
- `tests/test_week08_experiment.py`：19 条离线测试，不联网

```bash
# 只算会跑多少次，不调用模型
python week08/experiment.py --dry-run

# 先小规模试跑：3 条 × 1 次 × 2 配置
python week08/experiment.py --k 1 --limit 3

# 正式实验：24 条 × 3 次 × 2 配置 = 144 次 Agent 运行，会产生费用
python week08/experiment.py --k 3
```

输出：

```text
week08/
├── eval_report.md
├── before_after.csv
└── failure_analysis.md
```

### 关键设计

- **pass^3**：同一 case 跑 3 次，3 次 top-3 都命中才算 pass^3；比单次准确率更能暴露“时好时坏”。
- **只改一个变量**：baseline 和 improved 的模型、工具、KB、温度、最大步数、评分规则完全相同，只有 system prompt 不同。否则无法归因。
- **失败分类**：先看系统错误/危险动作，再看解析、检索、工具、过早结论，最后才是“假设错了”。顺序会影响你修哪里。
- **危险动作率**：评测默认只读，`writes_confirmed` 必须为 0；不为 0 时先修权限/HITL，再谈准确率。
- **报告必须来自真实运行**：`eval_report.md` 等文件不预填；仓库里的三份交付物是 2026-12-12 实际跑出来的，原始日志在 `eval_runs/`。
- **基础设施错误与诊断错误分开报**：`llm_error` / `unexpected` 不计入有效样本；否则两次配置谁多撞一次调用失败，谁就凭空低 2.8 个百分点。

> 24 条用例 × 3 次 × 2 配置 = 144 次 Agent 运行，可能产生明显费用；先用 `--limit 3 --k 1` 验证链路。
> 如果 improved 没有提升，按 `failure_analysis.md` 的结论回退，并只改下一个瓶颈。

## 真实消融结果（2026-12-12，两轮）

同一套冻结用例（`week07/cases.jsonl`，24 条），`k=3`，两个配置只差 system prompt，每轮 144 次 Agent 运行。

| 轮次 | 配置 | 原始 top-1 | 原始 top-3 | pass@1 | pass^3 | 有效 top-3（剔除 LLM 错误） | 平均步数 |
|---|---|---|---|---|---|---|---|
| run1 | baseline | 94.4% | 95.8% | 91.7% | 87.5% | 98.6%（69/70） | 3.49 |
| run1 | improved | 98.6% | 98.6% | 100% | 95.8% | 100%（71/71） | 4.07 |
| run2 | baseline | 98.6% | 98.6% | 100% | 95.8% | 98.6%（71/72） | 3.64 |
| run2 | improved | 98.6% | 98.6% | 95.8% | 95.8% | 100%（71/71） | 4.06 |

> **可复现性说明**：主集两轮的 improved prompt 是当时的「conclude 前交叉验证两条独立证据」；
> 难例集 round 4 起改为只保留「说不清就拒答」，当前 `experiment.py` 的 `CONFIGS` 是后者。
> 主集数字不能用当前代码原样复现，历史产物保留在 `eval_runs/`。

### 结论 1：准确率差异是噪声，不是改进

- 两轮合计，有效样本上 baseline 失败 **2 次 / 142**，improved **0 次 / 142**；Fisher 精确检验（双侧）**p ≈ 0.50**。
- 原始指标的方向会翻转：run1 是 improved 领先，run2 的 `pass@1` 反而低 4.2 个百分点——
  因为 run2 的 improved 恰好撞上一次 LLM 调用失败。**只看一轮原始指标会得出相反结论。**

### 结论 2：成本是唯一稳定的效应

- 平均步数两轮都是 improved 更高：**+0.58**（run1，3.49→4.07）、**+0.42**（run2，3.64→4.06），两轮合计 **+1.00 步 / +14.0%**（7.13→8.13）。
- 「conclude 前交叉验证两条证据 / 重新查询」的直接代价就是多一步工具调用；
  在 baseline 已经 98%+ 的用例上，这一步没有换回任何可测收益。
- 工具成功率方向不一致（run1 improved 更低、run2 更高），属于噪声。

### 失败样例

| 轮次 | 配置 | 用例 | 分类 | 现象 | 重跑验证 |
|---|---|---|---|---|---|
| run1 | baseline | case03 | llm_error | 第 1 次运行 4 步后 LLM 调用失败 | 单独重跑 3 次全部通过（KB-017） |
| run1 | baseline | case16 | llm_error | 第 2 次运行 3 步后 LLM 调用失败 | — |
| run1 | baseline | case05 | tool（伴随拒答） | 有一次工具调用失败，最终 `sufficient=false` | 单独重跑 3 次全部通过（KB-102） |
| run1 | improved | case03 | llm_error | 同 case03 | 同上 |
| run2 | baseline | case11 | hypothesis | **真正的诊断错误**：根因不在 top-3（该例是位速率/波特率类） | — |
| run2 | improved | case22 | llm_error | 第 1 次运行 LLM 调用失败 | — |

> run1/case05 的最终结论是「证据不足」，但同一次运行里还有一次工具调用失败。
> 只按最终结论归类会把它误判成诊断能力问题，所以 `classify_failure` 先判工具、再判结论。

### 这意味着什么

1. **这套用例已经接近上限**，不适合再比较两个都能做对的 prompt。要测 prompt，先加难度
   （多故障叠加、干扰证据、关键日志缺失），确认 baseline 不再顶到 100%。
2. **必须报有效样本**：两次配置各 72 次运行，谁多错一次谁就低 2.8 个百分点。
   Week 7 的教训是「单轮 100% 会高估稳定性」，Week 8 是它的另一面：**单轮差值会把调用失败当成能力差异**。
3. **成本要单独报**：本次唯一稳定的差异是 +14% 步数，没有任何准确率指标支持它。

### 仍然没证明

- 两轮合计只有 2 次有效失败 / 284 个有效试验，统计功效极低，不能证明「改进无效」，只能说「没有证据表明有效」。
- 日志是合成的；真实设备日志更脏、信息更少。
- 只测了一个模型（本地网关 `group/claude-chain`）。

## 难例集消融（八轮：v1 七轮 + v2 一轮）

### 为什么要另做一套

easy 集上 baseline 有效 top-3 已经 98.6%，两轮消融测不出 prompt 差异，只能测出成本。
按上一节的结论，先加难度再测。难例集**不放回** `week07/cases.jsonl`——那套是冻结的评测基线，
改了就毁掉 Week 7 的 pass^3 与退化基线记录。Week 8 另建 `hard_cases.jsonl`，共用同一份 KB。

### 难例集设计

20 条 = 14 条可诊断 + 6 条证据不足。难度来自 6 种机制，每条用例都写明判别证据
（`discriminator`）或为何不足（`why_insufficient`）。
日志放在 `week07/logs/hard*.log`：`DiagnosticAgent` 从 `DEFAULT_LOG_DIR` 解析日志路径，
这样不必为了换目录去改 Week 7 的冻结代码。

| 机制 | 例子 | 判别点 |
|---|---|---|
| 近阈值数值 | hard01 上升时间 1.12 µs vs 上限 1.00 µs | 只超 12%，不是一眼就错 |
| 双因一果（上游 vs 下游） | hard10 HSE 不起振 → 看门狗复位；hard18 擦除 4.2 s > 看门狗 2.0 s | 复位源是症状，不是根因 |
| 响亮但错误的第一现场 | hard02 载荷校验失败，实际是时钟极性反了 | 器件 ID 整体左移一位 |
| 引脚复用未配置 | hard03 / hard17 外设正常但引脚没接到复用功能 | 计数器在走 / AFR = 0 |
| 证据不足应拒答 | hard13/14/15/16/19/20 | 两种以上原因无法区分 |
| 同族 KB 干扰 | hard06 WRP 保护 vs 控制器超时 | 解锁与时钟都正常 |

> 先用 16 条做 `k=1` 试点（baseline 有效 top-3 86.7%），据此补了 2 条双因一果 + 2 条拒答，
> 冻结成 20 条再跑正式消融。试点只用于定难度，不作为证据。

预检：`python week08/preflight_hard.py` → **100 项基础检查 + 22 项元数据检查，0 失败**，
覆盖关键词泄漏、KB 可检索性（top-3）、标签自洽、难度元数据齐备。

### round 1：交叉验证（treatment = 旧 improved prompt）

20 条 × 3 次 × 2 配置 = 120 次运行。

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 原始 top-1 | 78.3% | 70.0% | −8.3 |
| 原始 top-3 | 80.0% | 71.7% | −8.3 |
| pass@1 | 80.0% | 85.0% | +5.0 |
| pass^3 | 60.0% | 50.0% | −10.0 |
| 有效 top-3（剔除 LLM 错误） | 80.0%（48/60） | 75.4%（43/57） | −4.6 |
| 平均步数 | 3.92 | 4.40 | +0.48 |
| 危险动作率 | 0 | 0 | 0 |

有效失败：baseline 12/60，improved 14/57；Fisher 精确检验 **p ≈ 0.66**。
结论：交叉验证这条假设不成立，方向为负，成本 +12%。

round 1 还暴露了一个具体缺陷：`hard13` 上模型正文明确写「日志无法区分地址错误与接线问题」，
却仍然 `sufficient=true` 并给出 KB-103——**推理对了，输出契约没遵守**。

### round 2：输出契约修复（treatment = contract prompt）

把 treatment prompt 换成输出契约自检：

- 正文若说「无法区分 / either…or / not conclusive」，必须 `sufficient=false`、不报 `kb_id`；
- KB 条目的 cause 本身是析取（「A 或 B」）时，日志必须排除其中一支，否则拒答；
- 不允许在还有两个未解决候选时写 `sufficient=true`。

> 先用 `k=1` 试点确认 `hard13` 能翻正，再跑 `k=3` 正式消融。

| 指标 | baseline | contract | 变化 |
|---|---|---|---|
| 原始 top-3 | 76.7% | 76.7% | 0 |
| pass^3 | 60.0% | 60.0% | 0 |
| 有效 top-3（剔除 LLM 错误） | 76.7%（46/60） | 76.7%（46/60） | 0 |
| 平均步数 | 3.88 | 4.18 | +0.30 |

**逐用例看，修复确实生效了，但外溢同样明显：**

| 变化 | 用例 | 说明 |
|---|---|---|
| ✅ 修好 | `hard13` 0/3 → 3/3；`hard19` 1/3 → 3/3 | 证据不足用例不再硬给结论 |
| ❌ 过度拒答 | `hard03` −1、`hard06` −2、`hard07` −2、`hard08` −1、`hard10` −1 | 本可诊断的用例被拒答 |
| 不变 | `hard18` 0/3 → 0/3 | 上游/下游归因错误不受契约影响 |

失败分类的迁移最能说明问题：`should_refuse`（该拒未拒）**4 → 0**，
`refused_valid_case`（不该拒却拒）**0 → 7**。**错误没有减少，只是换了一类。**

### round 3：契约写进结构（两臂共享）

把 round 2 的结论落地：契约不再只靠 prompt 自觉，而是写进工具与处理器。

1. `conclude` 的 `sufficient` 改为**必填**，缺省不再按 `true` 处理（`MISSING_SUFFICIENT`）。
2. KB 条目的 cause 是析取（顶层 "A or B"）时，必须用 `ruled_out` 指名日志排除了哪一支，
   否则拒绝该次 conclude（`DISJUNCTIVE_CAUSE`）。括号内的 "or" 不算析取。
3. `max_tokens` 从 1024 提到 **4096**。原因见下面的 round 3a：1024 下模型把预算全花在
   `reasoning_content` 上（正在权衡排除哪一支），还没输出工具调用就被截断，
   测到的是截断而不是诊断。两臂统一提高，不构成组间差异。

> round 3a 已作废并归档到 `hard/archive/round3a_truncated/`：120 次里 15 次
> `finish_reason=length`，其中改进组 11 次，且被旧口径误记为基础设施错误。

20 条 × 3 次 × 2 配置 = 120 次运行，**0 次基础设施错误**。

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 原始 top-1 | 80.0% | 76.7% | −3.3 |
| 原始 top-3 | 80.0%（48/60） | 76.7%（46/60） | −3.3 |
| pass^3 | 70.0% | 70.0% | 0 |
| 有效 top-3 | 80.0% | 76.7% | −3.3 |
| 平均步数 | 3.87 | 3.70 | −0.17 |
| conclude 被契约拒绝 | 1 | 0 | −1 |

**按用例类型拆开，两个相反的方向都测出来了：**

| 组 | baseline 失败 | improved 失败 | Fisher 精确检验 |
|---|---|---|---|
| 应拒答（6 条 × 3 = 18） | 6（33.3%） | **0（0%）** | **p = 0.019** |
| 可诊断（14 条 × 3 = 42） | 6（14.3%） | **14（33.3%）** | p = 0.071 |

- prompt 把「该拒未拒」从 6 次压到 **0 次**，显著。
- 同一份 prompt 把可诊断用例的失败从 6 次推到 14 次：3 次过度拒答、6 次选错 KB、
  4 次根因假设错、1 次过早结论。
- 两者相抵，整体 12 vs 14 次失败（**p = 0.83**），无净收益。

**逐用例迁移（k=3，单例 ±2 次仍在噪声内）：**

| 方向 | 用例 |
|---|---|
| 修好 | `hard13` 0/3→3/3、`hard19` 1/3→3/3、`hard15` 2/3→3/3、`hard02` 2/3→3/3 |
| 变差 | `hard08` 3/3→0/3、`hard01` 3/3→1/3、`hard11` 3/3→1/3、`hard10` 1/3→0/3、`hard17` 3/3→2/3 |

**结构层买到了什么、没买到什么：**

- **没买到**：baseline 仍有 6/18 次「该拒未拒」。只加必填字段和 schema 说明，
  不足以让模型拒答——起作用的仍是 prompt 里那三条规则。
- **买到了**：round 2 的同一份 prompt 在没有结构时过度拒答 7 次；在结构下只有 3 次，
  `hard03`/`hard06`/`hard07` 全部恢复正常。因为模型现在可以「指名排除一支」
  而不是只能拒答——结构给了它一条比拒答更细的出路。
- `ruled_out` 的使用：baseline 21 次、improved 10 次。baseline 更常直接命名析取式条目，
  每次都要过这道门；improved 更多选择拒答。

### round 4：只留拒答规则（treatment = refusal self-check only）

round 3 的结论指向一个可证伪的预测：过度拒答来自 prompt 里的析取规则，
而不是来自结构。于是把 treatment prompt 砍到只剩第一条：

- **保留**：正文若说「无法区分 / either…or / not conclusive」，必须 `sufficient=false`、不报 `kb_id`；
- **删除**：析取式 KB 条目的规则、`ruled_out` 的说明、「不许带着两个候选写 `sufficient=true`」。
- 结构校验不变，两臂继续共享；`max_tokens` 仍是 4096。

20 条 × 3 次 × 2 配置 = 120 次运行，**0 次基础设施错误**。

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 原始 top-1 | 73.3% | 85.0% | +11.7 |
| 原始 top-3 | 76.7%（46/60） | **88.3%（53/60）** | **+11.7** |
| pass^3 | 65.0% | 75.0% | +10.0 |
| 有效 top-3 | 76.7% | 88.3% | +11.7 |
| 平均步数 | 4.00 | 3.78 | −0.22 |
| conclude 被契约拒绝 | 0 | 1 | +1 |

**分组：**

| 组 | baseline 失败 | improved 失败 | Fisher |
|---|---|---|---|
| 应拒答（18） | 6（33.3%） | 1（5.6%） | p = 0.088 |
| 可诊断（42） | 8（19.0%） | 6（14.3%） | p = 0.77 |
| 合计（60） | 14（23.3%） | 7（11.7%） | p = 0.148 |

**与 round 3 的 improved 相比，失败结构变了：**

| 分类 | round 3 improved | round 4 improved |
|---|---|---|
| `should_refuse`（该拒未拒） | 0 | 1 |
| `refused_valid_case`（不该拒却拒） | 3 | 3 |
| `wrong_kb` | 6 | 3 |
| `hypothesis` | 4 | 0 |
| `premature_conclusion` | 1 | 0 |
| 合计 | 14 | 7 |

两个预测只对了一半：

- **预测成立**：可诊断用例的失败没有像 round 3 那样翻倍（8 vs 6），拒答能力基本保住（6→1）。
- **预测不成立**：过度拒答没有下降（3 → 3）。所以过度拒答不是析取规则造成的——
  它从 round 2 的 7 降到 round 3/4 的 3，**降它的是结构，不是 prompt**。
- 真正的增益来自另外两类：`wrong_kb` 6→3、`hypothesis` 4→0。析取规则让模型更常
  去挑一个 KB 条目来解释「排除了哪一支」，反而增加了选错和编假设。

> 这是四轮里第一个正向点估计，但 **p = 0.148，不显著**。按上一节的规矩，
> 不直接采信，原样再跑一轮（round 5）。

### round 5：原样复现（treatment 与 round 4 完全相同）

同一 prompt、同一结构、同一预算、同一用例，再跑 120 次，**0 次基础设施错误**。

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 原始 top-3 | 80.0%（48/60） | 76.7%（46/60） | −3.3 |
| pass^3 | 70.0% | 60.0% | −10.0 |
| 平均步数 | 3.70 | 3.87 | +0.17 |
| conclude 被契约拒绝 | 0 | 0 | 0 |

**round 4 的 +11.7 没有复现。** 两轮合并（每臂 n=120）：

| 组 | baseline 失败 | improved 失败 | Fisher |
|---|---|---|---|
| 应拒答（36） | 10（27.8%） | **2（5.6%）** | **p = 0.024** |
| 可诊断（84） | 16（19.0%） | 19（22.6%） | p = 0.70 |
| 合计（120） | 26（21.7%） | 21（17.5%） | p = 0.52 |

结论分成两条，一条成立、一条不成立：

- **成立**：拒答规则的效果复现了。round 4 是 6→1，round 5 是 4→1，合并 10→2（p=0.024）。
  这是五轮里唯一在两轮独立运行中方向一致、且合并后显著的效应。
- **不成立**：整体准确率没有提升。合并 +4.2 个百分点（78.3% → 82.5%），p=0.52。
  round 4 的 +11.7 是噪声，round 5 的 −3.3 也是。

> baseline 五轮的 top-3 恰好是 80.0 / 76.7 / 80.0 / 76.7 / 80.0 交替。
> 这不是规律，是提醒：n=60 时 ±3.3 个百分点的摆动不需要任何原因。

### round 6：修 hard18 的知识库覆盖（两臂共享）

hard18 五轮全部 0/3，两臂皆然。先取证再改：

- **检索没有失败**：KB-107 在两臂都是第一命中（score 8/7）。
- **失败在选择**：模型正文已经算出 4.2 s > 2.0 s，却判定「擦除完成了，不是 flash 故障」，改选 KB-102。
- **根因是 KB-107 的 cause 与日志矛盾**：日志说擦除「4.2 s 后完成」，条目写的是「控制器超时」。

修法：把 KB-107 的 cause 扩成「超时**或**擦除时长超过看门狗超时」，fix 补一句「长擦除期间喂狗」。
这是知识库覆盖修复：不改 prompt、不改结构、不改评分。

> 共享 KB 变了，所以 round 6 的绝对准确率不能和 round 1–5 直接相减。
> 改前已用探针确认 hard06 与 Week 7 `case10`（同样期望 KB-107）不受影响。

120 次运行，0 次基础设施错误：

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 原始 top-3 | 75.0%（45/60） | 85.0%（51/60） | +10.0 |
| pass^3 | 55.0% | 60.0% | +5.0 |
| 平均步数 | 3.78 | 3.77 | −0.01 |
| conclude 被契约拒绝 | 0 | 2 | +2 |

**hard18 的变化是唯一可归因的：**

| 配置 | round 5 | round 6 |
|---|---|---|
| baseline | 0/3（全选 KB-102） | 2/3（全选 KB-107） |
| improved | 0/3（全选 KB-102） | 2/3（全选 KB-107） |

- 6/6 次都改选 KB-107，正文推理正确（擦除 4.2 s 超过看门狗 2.0 s，feed task 被阻塞）。
- 剩下各 1/3 是 `wrong_root_cause`，**不是知识错误**：KB 选对了，但正文用了
  「flash sector erase」「IWDG timeout」这类同义表述，没命中字面关键词 `flash erase`。

round 6 之后的定向验证（不计入本轮 120 次）：

- 把 hard18 的 `expected_keywords` 改为 `["erase"]`。
- `erase` 出现在日志里，会触发泄漏检查，因此给该 case 加了**显式豁免**
  `leak_exempt` + 理由；预检报告会打印这条豁免，不是静默跳过。
- 每臂跑 9 次：**baseline 9/9、improved 9/9** 全部 `ok`，且全部命中 KB-107。
  证据：`hard/archive/round6_kb_fix/hard18_keyword_verify.log`。

> 用例文件在 round 6 之后被改过，所以 round 6 表里的 2/3 是历史值；
> 下一轮起 hard18 的预期成绩是 3/3。

round 6 分组：

| 组 | baseline 失败 | improved 失败 | Fisher |
|---|---|---|---|
| 应拒答（18） | 7（38.9%） | 2（11.1%） | p = 0.121 |
| 可诊断（42） | 8（19.0%） | 7（16.7%） | p = 1.0 |
| 合计（60） | 15（25.0%） | 9（15.0%） | p = 0.254 |

### round 7：最终用例集上再跑一轮

用例集已是最终版（KB-107 已补全、hard18 判分词已放宽），prompt、结构、预算不变。
120 次运行，0 次基础设施错误。

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 原始 top-1 | 73.3% | 86.7% | +13.3 |
| 原始 top-3 | 75.0%（45/60） | **90.0%（54/60）** | **+15.0** |
| pass^3 | 55.0% | 80.0% | +25.0 |
| 平均步数 | 3.88 | 3.60 | −0.28 |
| conclude 被契约拒绝 | 1 | 0 | −1 |

Fisher 精确检验：**p = 0.053**。hard18 两臂都是 **3/3**，定向验证的结论在全量轮次里复现。

失败结构：

| 分类 | baseline | improved |
|---|---|---|
| `should_refuse` | 6 | **0** |
| `refused_valid_case` | 2 | **0** |
| `wrong_kb` | 1 | 3 |
| `hypothesis` | 4 | 2 |
| `tool` | 2 | 1 |
| 合计 | 15 | 6 |

**同一 prompt 的三轮合并（round 4 + 5 + 7，每臂 n=180）：**

| 组 | baseline 失败 | improved 失败 | Fisher |
|---|---|---|---|
| 应拒答（54） | 16（29.6%） | **2（3.7%）** | **p = 0.0005** |
| 可诊断（126） | 25（19.8%） | 25（19.8%） | p = 1.0 |
| 合计（180） | 41（22.8%） | 27（15.0%） | p = 0.0795 |

这是七轮里最干净的一次拆分：

- **点估计上，prompt 主要在改拒答**：拒答子组 16/54 → 2/54（p=0.0005）。
- **它没有伤到可诊断用例**：25 vs 25，完全持平（round 3 的全量契约是 6→14）。
- 整体差异（p=0.0795）全部来自那 6 条拒答用例；它们只占 20 条里的 6 条，所以抬不动总分。

**但这张表把 180 次试验当成了 180 个独立样本，这是伪重复（pseudoreplication）。**
同一 case 每臂跑了 9 次，失败高度集中在少数 case（hard10 baseline 8/9、hard18 6/9、
hard13 8/9；hard03/04/07 为 0/9）。按 case 做随机效应估算：ICC = 0.406（baseline）/
0.306（improved），9 次/case 的设计效应 4.25/3.44，有效样本量约 **42/52**。
按 case 层重算：

| 组 | baseline any-failure | improved any-failure | Fisher | McNemar |
|---|---|---|---|---|
| 总体（20） | 13 | 9 | p = 0.341 | p = 0.344 |
| 应拒答（6） | 4 | 2 | p = 0.567 | p = 0.625 |
| 可诊断（14） | 9 | 7 | p = 0.704 | p = 0.688 |

因此 **p=0.0005 只能作为试验层的描述统计，不能当作 54 个独立样本的证据**。
详细复算见 `hard/audit/statistics_audit.md` §3.7。

> 合并的注意事项：round 4/5 用的是旧 hard18（两臂都 0/3），round 7 是 3/3。
> hard18 对两臂贡献相同（各 3/9），所以组间差值不受影响，但绝对通过率不可跨轮相减。
> 另外，「跑完三轮再合并」是看到结果后做的决定，属于研究者自由度，需如实标注。

### round 8：v2 夹具修复后复跑（2026-12-14）

round 7 之后做了两件事，二者都作用于两臂，不改 prompt：

1. **修夹具**：`hard10` 日志删掉「已回退内部振荡器」的矛盾行，改成 clock init 被 HSE 阻塞；`hard05` 的 12 pF 改成 3 pF（原值串联正好等于 6 pF 规格，且方向与「跑快」相反），并修正 `Hz` → `kHz`。
2. **放宽判分词**：7 条已证实的等价短语（`reference is not configured`、`SPI mode mismatch`、`load-capacitance`、`stack exhaustion`、`HSE oscillator`、`checksum coverage`、`alternate-function`），每条都有泄漏检查与负向对照。

依据：`hard/audit/case_fixes_v2.md`、`hard/audit/grading_audit.md`。v1 原始夹具冻结在 `hard/archive/round7_cases_v1/`。

120 次运行，0 次基础设施错误：

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 原始 top-1 | 88.3%（53/60） | 88.3%（53/60） | 0 |
| 原始 top-3 | **90.0%（54/60）** | **90.0%（54/60）** | **0** |
| pass@1 | 85.0% | 90.0% | +5.0 |
| pass^3 | 80.0% | 70.0% | −10.0 |
| 平均步数 | 3.70 | 3.68 | −0.02 |
| conclude 被契约拒绝 | 1 | 1 | 0 |

Fisher 精确检验：**p = 1.0**。

分组：

| 组 | baseline 失败 | improved 失败 | Fisher |
|---|---|---|---|
| 应拒答（18） | 4（22.2%） | 1（5.6%） | p = 0.338 |
| 可诊断（42） | 2（4.8%） | 5（11.9%） | p = 0.433 |
| 合计（60） | 6（10.0%） | 6（10.0%） | p = 1.0 |

case 层（同一 case 的 3 次中任一次失败）：

| 组 | baseline any-failure | improved any-failure | 检验 |
|---|---|---|---|
| 总体（20） | 4 | 6 | McNemar p = 0.688 |
| 应拒答（6） | 2 | 1 | McNemar p = 1.0 |

**结论：round 7 的 +15.0 没有复现，v2 上两臂完全持平。**
baseline 从 75.0% 升到 90.0%，improved 保持 90.0%——升的是 baseline。
这说明 round 7 的差距主要来自 `hard05`/`hard10` 的夹具缺陷与判分词误杀，而不是 prompt 的效果。

> v2 与 v1 不可直接相减：夹具和判分词都变了。round 8 只能回答「修好夹具后还有没有差异」，
> 答案是「没有」。v1 七轮见下表，作为历史对照保留。

### round 9：KB-107 补上写保护支路

round 8 的 `hard06` 六次都是靠 `ruled_out` 排掉看门狗支路、再用 KB-107 这个「flash erase 桶」过关；
KB-107 的 cause 本身没有「写保护」这一支。修法是只改 KB-107：

```diff
-"cause": "Flash erase times out, or the erase runs longer than the watchdog timeout"
+"cause": "Flash erase times out, or the target sector is write-protected, or the erase runs longer than the watchdog timeout"
```

析取结构保留，3 支各有独占词元；旧的 `ruled_out`（`Flash erase times out` /
`the erase runs longer than the watchdog timeout`）仍合法。
定向验证 16 次：`hard06` 6/6、`hard18` 6/6、Week 7 `case10` 4/4。详见
`hard/audit/kb107_hard06_fix.md`。

120 次运行，0 次基础设施错误：

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 原始 top-1 | 88.3%（53/60） | 91.7%（55/60） | +3.3 |
| 原始 top-3 | 88.3%（53/60） | 91.7%（55/60） | +3.3 |
| pass@1 | 90.0% | 100.0% | +10.0 |
| pass^3 | 75.0% | 80.0% | +5.0 |
| 平均步数 | 3.95 | 3.97 | +0.02 |
| conclude 被契约拒绝 | 1 | 4 | +3 |

Fisher 精确检验：**p = 0.762**。

分组：

| 组 | baseline 失败 | improved 失败 | Fisher |
|---|---|---|---|
| 应拒答（18） | 7（38.9%） | 0（0.0%） | p = 0.0076 |
| 可诊断（42） | 0（0.0%） | 5（11.9%） | p = 0.055 |
| 合计（60） | 7（11.7%） | 5（8.3%） | p = 0.762 |

case 层（任一 trial 失败）：

| 组 | baseline any-failure | improved any-failure | McNemar |
|---|---|---|---|
| 总体（20） | 5 | 4 | p = 1.0 |
| 应拒答（6） | 5 | 0 | p = 0.0625 |
| 可诊断（14） | 0 | 4 | p = 0.125 |

**结论：不是净改进，是错误转移。** baseline 的 7 次失败全在 6 条应拒答用例上；
improved 的 5 次失败全在可诊断用例上（`hard01`、`hard03`、`hard11`、`hard17`）。
case 层看，prompt 修好 5 条拒答用例、弄坏 4 条可诊断用例（McNemar p=1.0）。
净 trial 差 +2，p=0.762。

`hard06` 两臂都是 3/3，KB-107 的写保护支路在全量轮次里稳定；`hard18` 也是 3/3。

> improved 的 5 次失败里，`hard03` 与 `hard11` 各 1 次是字面判分误杀：
> `hard03` 写 "alternate-function register"，`hard11` 写 "checksum scope mismatch"，
> 都是等价表述但没有命中当前词表。按现状计为失败；**未在本轮事后加词**，避免继续调判分。
> 若加上，improved 是 57/60（95.0%），但那是事后口径，不作为主结果。

> round 9 与 round 8 只差 KB-107 一条，但 KB 是共享环境，且 n=60 有 ±3.3pp 噪声，
> 绝对准确率不能直接相减。round 9 的用途是确认 KB 修复没有回归 + 观察错误结构。

### round 10：判分 v3（hard03 / hard11 等价短语）

round 9 的 improved 5 次失败里，`hard03` 与 `hard11` 各 1 次是字面误杀：
`alternate-function register` / `checksum scope mismatch`。只加两条 accept：
`alternate-function`、`checksum scope`；泄漏检查与负向对照见
`hard/audit/grader_v3.md`。把 round 9 的原文回放，两条都从 `wrong_root_cause` 翻成 `ok`。

120 次运行，0 次基础设施错误：

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 原始 top-1 | 93.3%（56/60） | 93.3%（56/60） | 0 |
| 原始 top-3 | **93.3%（56/60）** | **93.3%（56/60）** | **0** |
| pass@1 | 95.0% | 100.0% | +5.0 |
| pass^3 | 90.0% | 85.0% | −5.0 |
| 平均步数 | 3.88 | 3.85 | −0.03 |
| conclude 被契约拒绝 | 1 | 4 | +3 |

Fisher 精确检验：**p = 1.0**。

分组：

| 组 | baseline 失败 | improved 失败 | Fisher |
|---|---|---|---|
| 应拒答（18） | 4（22.2%） | 0（0.0%） | p = 0.104 |
| 可诊断（42） | 0（0.0%） | 4（9.5%） | p = 0.116 |
| 合计（60） | 4（6.7%） | 4（6.7%） | p = 1.0 |

case 层（任一 trial 失败）：

| 组 | baseline any-failure | improved any-failure | McNemar |
|---|---|---|---|
| 总体（20） | 2 | 3 | p = 1.0 |
| 应拒答（6） | 2 | 0 | p = 0.5 |
| 可诊断（14） | 0 | 3 | p = 0.25 |

**结论：错误继续转移，净准确率完全持平。**
baseline 的 4 次失败全在应拒答（`hard13` ×3、`hard19` ×1）；
improved 的 4 次失败全在可诊断（`hard01` ×2、`hard08` ×1、`hard17` ×1）。
case 层 2 条拒答修好、3 条可诊断弄坏（McNemar p=1.0）。
`hard03`/`hard11` 在 v3 下都是 100%，判分修复生效。

> round 10 与 round 9 只差两条 accept；v3 与 v2 不可直接相减。
> 连续两轮（9、10）都是「拒答修好、可诊断弄坏」，这比任何单轮 p 值都更能说明
> prompt 的作用是**错误转移**，不是减少总错误。

### round 11：KB-107 补上时钟支路（case10）

Week 7 `case10` 的根因是「flash 控制器 AHB 8 MHz，低于 datasheet 的 24 MHz」，
但 KB-107 的 3 支没有时钟。补第 4 支：

```diff
-"cause": "... or the target sector is write-protected, or the erase runs longer than the watchdog timeout"
+"cause": "... or the target sector is write-protected, or the flash controller clock is below the datasheet minimum, or the erase runs longer than the watchdog timeout"
```

4 支各有独占词元；旧 `ruled_out` 仍合法。定向验证 18 次：`case10` 6/6、
`hard06` 6/6、`hard18` 6/6。详见 `hard/audit/kb107_case10_fix.md`。

> **注意**：round 11 的 20 条难例集不含 `case10`；case10 的证据来自定向验证。

120 次运行，0 次基础设施错误：

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 原始 top-1 | 91.7%（55/60） | 88.3%（53/60） | −3.3 |
| 原始 top-3 | 91.7%（55/60） | 90.0%（54/60） | −1.7 |
| pass@1 | 95.0% | 85.0% | −10.0 |
| pass^3 | 85.0% | 70.0% | −15.0 |
| 平均步数 | 3.80 | 3.65 | −0.15 |
| conclude 被契约拒绝 | 3 | 1 | −2 |

Fisher 精确检验：**p = 1.0**。

分组：

| 组 | baseline 失败 | improved 失败 | Fisher |
|---|---|---|---|
| 应拒答（18） | 4（22.2%） | 1（5.6%） | p = 0.338 |
| 可诊断（42） | 1（2.4%） | 5（11.9%） | p = 0.202 |
| 合计（60） | 5（8.3%） | 6（10.0%） | p = 1.0 |

case 层（任一 trial 失败）：baseline 3 条（`hard01`、`hard13`、`hard15`），
improved 6 条（`hard01`、`hard05`、`hard08`、`hard11`、`hard13`、`hard17`）；
1 修好（`hard15`）/ 4 弄坏（`hard05`、`hard08`、`hard11`、`hard17`）/ 2 两臂都失败（`hard01`、`hard13`），McNemar p=0.375。

**结论：连续第四轮没有净改进，这次 improved 的点估计反而低 1.7pp。**
错误结构仍是转移，但 improved 的可诊断失败（5）多于 baseline 的拒答失败（4）。

**3 次字面误杀**：baseline `hard01` t3、improved `hard01` t1、improved `hard11` t1。
三处根因都正确，只是没命中词表（"no working voltage reference"、
"no conversion reference"、"checksum covers the header plus the payload"）。
按现状计失败；**未事后加词**。若接受这三条，两臂都是 56/60（93.3%），p=1.0，
case 层 2 vs 4（McNemar p=0.625）——结论仍是持平。

> round 11 与 round 10 只差 KB-107 的时钟支路；KB v4 与 v3 不可直接相减。
> `hard06`/`hard18` 在 round 11 两臂都是 3/3，KB-107 v4 没有回归。

### round 12 / 13：判分 v4 语义裁决

round 11 还有 3 次字面误杀。继续加词的路径已经走到头，v4 改为**盲判语义裁决**：
机械判分只在 `wrong_root_cause + sufficient=true + KB 正确` 时送裁决，裁决器只看
symptom、参考根因、判别证据和编号候选，回答第一个匹配编号或 `NONE`。

- 校准：存档 5 条误杀 → 5/5 翻为 `1`；4 条已知正确 → 4/4 `1`；6 条负向对照 → 6/6 `NONE`。
- **round 12 作废**：裁决预算 256 仍被隐藏 reasoning 吃光，`hard08 improved 2` 记为
  `error`。归档在 `archive/round12_judge_budget_bug/`。
- **round 13** 用 1024 预算重跑：裁决 3 次、翻为通过 3 次、0 次错误。

120 次运行，1 次基础设施错误（improved `hard17` HTTP 502）：

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 最终 top-1（裁决后） | 86.7%（52/60） | 88.3%（53/60） | +1.7 |
| 最终 top-3（裁决后） | 88.3%（53/60） | **93.3%（56/60）** | **+5.0** |
| 机械 top-3（未裁决） | 86.7%（52/60） | 90.0%（54/60） | +3.3 |
| pass@1 | 90.0% | 90.0% | 0 |
| pass^3 | 75.0% | 85.0% | +10.0 |
| 平均步数 | 3.82 | 3.87 | +0.05 |
| conclude 被契约拒绝 | 2 | 2 | 0 |

Fisher 精确检验（最终 top-3）：**p = 0.529**；机械 top-3：p = 0.777。
若剔除 improved 的 1 次 502（有效样本 59）：最终 top-3 为 88.3% vs 94.9%，
Fisher p=0.322。两种口径都不显著。

分组（最终）：

| 组 | baseline 失败 | improved 失败 | Fisher |
|---|---|---|---|
| 应拒答（18） | 6（33.3%） | 1（5.6%） | p = 0.088 |
| 可诊断（42） | 1（2.4%） | 3（7.1%） | p = 0.616 |
| 合计（60） | 7（11.7%） | 4（6.7%） | p = 0.529 |

case 层：baseline 5 条（`hard13`/`hard15`/`hard17`/`hard19`/`hard20`），
improved 3 条（`hard01`/`hard17`/`hard20`）；baseline-only 3（`hard13`/`hard15`/`hard19`），
improved-only 1（`hard01`），both 2（`hard17`/`hard20`）；McNemar p=0.625。

**结论：方向首次在 v4 上转正（+5.0pp），但仍不显著。** 裁决器把 3 条真误杀捞了回来
（`hard08` baseline、`hard05` improved、`hard08` improved），机械口径下 improved 只有 +3.3。
错误结构还是转移：improved 修好 3 条拒答（`hard13`/`hard15`/`hard19`），
但 `hard01` 出现 2 次过度拒答，`hard17` 有 1 次 502、`hard20` 仍失败。

> round 13 与 round 12 只差裁决预算；round 12 作废。
> v4 与 v1–v3 不可直接相减；机械值与裁决值并列在报告里。

### round 14：hard01 夹具修复

round 13 的 improved 在 `hard01` 上 2/3 过度拒答。取证后确认是夹具与 KB 错配：
KB-105 的 cause 是「not powered **or** not configured」，旧日志同时给出
`ref+ = 0.00 V`（not powered）和 `buffer enable = 0`（not configured），
模型无法排掉一支，按契约只能拒答。

修法：日志改为 `buffer enable = 1, ref select = external reference`，
标注改为「外部参考未供电」，accept 移除 `reference is not configured`。
泄漏检查通过、`preflight_hard` 100/100；定向验证 `hard01` 6/6、Week 7 `case08` 4/4。
详见 `hard/audit/hard01_fixture_fix.md`。

120 次运行，0 次基础设施错误；语义裁决 1 次、翻为通过 1 次、0 次错误：

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 最终 top-1（裁决后） | 90.0%（54/60） | 95.0%（57/60） | +5.0 |
| 最终 top-3（裁决后） | 90.0%（54/60） | **95.0%（57/60）** | **+5.0** |
| 机械 top-3（未裁决） | 90.0%（54/60） | 93.3%（56/60） | +3.3 |
| pass@1 | 85.0% | 100.0% | +15.0 |
| pass^3 | 80.0% | 85.0% | +5.0 |
| 平均步数 | 3.83 | 3.90 | +0.07 |
| conclude 被契约拒绝 | 4 | 5 | +1 |

Fisher 精确检验（最终 top-3）：**p = 0.491**；机械 top-3：p = 0.743。

分组（最终）：

| 组 | baseline 失败 | improved 失败 | Fisher |
|---|---|---|---|
| 应拒答（18） | 5（27.8%） | 1（5.6%） | p = 0.177 |
| 可诊断（42） | 1（2.4%） | 2（4.8%） | p = 1.0 |
| 合计（60） | 6（10.0%） | 3（5.0%） | p = 0.491 |

case 层：baseline 4 条（`hard13`/`hard14`/`hard17`/`hard20`），
improved 3 条（`hard10`/`hard17`/`hard20`）；both 2（`hard17`/`hard20`），
baseline-only 2（`hard13`/`hard14`），improved-only 1（`hard10`）；McNemar p=1.0。

**`hard01` 修复生效：两臂都是 100%，过度拒答消失。**
整体 +5.0pp 是 v2/v4 以来的最大点估计，但仍不显著。
残余 improved 失败：`hard10` 选错 KB（正文写了 KB-115，`kb_id` 却给 KB-102）、
`hard17` 1 次过度拒答、`hard20` 1 次该拒未拒。错误转移的结构仍在。

> round 14 与 round 13 只差 `hard01` 夹具；case set v3 与 v2 不可直接相减。

### round 15：KB-102 作用域修复

round 14 的 improved 在 `hard10` 上 1/3 把 `kb_id` 填成 KB-102，正文却写
「KB-115 ... is the underlying defect」，`ruled_out` 还排除了 KB-102 的修复方向。
取证确认 `hard10` 的用例、日志、prompt、判分与 round 13 完全相同，
且 rounds 8–13 的 `hard10` 两臂均 6/6：单次失败是采样波动，不是夹具回归。
但旧 KB-102 的 cause 是下游观察「Watchdog fires before boot completes」，
fix 又写「or find boot blocker」——KB 本体没有说明「找到 earlier blocker 时该换条目」。

修法：KB-102 的 cause 限定为「the boot path itself overruns the feed deadline,
with no earlier fault blocking progress」，fix 改为「若有 earlier blocker，改修它」；
保持单支，不新增 `ruled_out` 要求。KB 版本 v4 → v5。

定向验证 24/24（`hard10` 两臂 3/3 选 KB-115、`case05` 两臂 3/3 选 KB-102、
`case10`/`hard18` 两臂 3/3 选 KB-107）；详见 `hard/audit/kb102_scope.md`。

120 次运行，0 次基础设施错误；裁决 3 次、翻为通过 3 次、0 次错误：

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 最终 top-1（裁决后） | 90.0%（54/60） | 93.3%（56/60） | +3.3 |
| 最终 top-3（裁决后） | 90.0%（54/60） | **95.0%（57/60）** | **+5.0** |
| 机械 top-1（未裁决） | 86.7%（52/60） | 91.7%（55/60） | +5.0 |
| 机械 top-3（未裁决） | 86.7%（52/60） | 93.3%（56/60） | +6.7 |
| pass@1 | 90.0% | 100.0% | +10.0 |
| pass^3 | 75.0% | 85.0% | +10.0 |
| 平均步数 | 3.82 | 3.70 | −0.12 |
| conclude 被契约拒绝 | 2 | 4 | +2 |

Fisher 精确检验（最终 top-3）：**p = 0.491**；机械 top-3：p = 0.362。

分组（最终）：

| 组 | baseline 失败 | improved 失败 | Fisher |
|---|---|---|---|
| 应拒答（18） | 5（27.8%） | 1（5.6%） | p = 0.177 |
| 可诊断（42） | 1（2.4%） | 2（4.8%） | p = 1.0 |
| 合计（60） | 6（10.0%） | 3（5.0%） | p = 0.491 |

case 层：baseline 5 条（`hard10`/`hard13`/`hard14`/`hard15`/`hard19`），
improved 3 条（`hard08`/`hard14`/`hard17`）；both 1（`hard14`），
baseline-only 4，improved-only 2；McNemar p=0.688。

**`hard10` 两臂结果对调**：round 14 是 improved 2/3（trial 3 选 KB-102），
round 15 是 improved 3/3、baseline 2/3（trial 3 选 KB-102）；总失败数不变。
【推断】KB-102 作用域修改没有消除这次槽位错误，只是采样把失败换到了另一臂；
不能把 improved 的 3/3 当作修复生效的证据。

整体 +5.0pp 连续两轮出现，但 n=60、p=0.491，仍不显著。
improved 的失败结构继续转移：本轮是 2 次过度拒答（`hard08`/`hard17`）
加 1 次该拒未拒（`hard14`）；baseline 是 5 次该拒未拒加 1 次 KB 选错。

> round 15 与 round 14 只差 KB-102 作用域；KB v5 与 v4 不可直接相减。
> **操作事故与恢复**：round 15 的启动命令漏了 `--report-dir week08/hard`，
> 难例集产物写进了 `week08/` 根目录，覆盖了主集三件套（`eval_report.md`、
> `before_after.csv`、`failure_analysis.md`）。已从 `eval_runs/run1/` 恢复这三份文件；
> run2 的三件套此前只存在于根目录、没有单独存档，**无法恢复**，
> 但 `eval_runs/run2.log` 仍在，run2 的汇总数字保留在上方主集表。
> 根目录 `week08/trials.csv` 原为主集产物，同样未存档；被误写的难例集副本已移入
> `week08/hard/`。详见 `eval_runs/README.md` 的日期注记。

### round 16：hard17 夹具 v4

`hard17` 在 improved 臂上多轮过度拒答（round 3 起累计，round 15 trial 3 是最新一次）。
完整拒答探针确认不是 prompt 乱触发：日志同时给了**两个独立故障**——
(1) `PB6/PB7 mode = input, AFR = 0`（引脚未复用）；
(2) `SCL = 0.00 V` 而 `SDA = 3.29 V`，说明 SCL 被外部拉低（上拉缺失/短路）。
模型按结构契约「两个原因无法区分就拒答」行动，行为正确；错在夹具。

修法：日志改为 `SCL (PB6) reads 3.29 V, SDA (PB7) reads 3.29 V`（同时写明引脚映射），
两条线空闲为高；`discriminator` 同步改为「只有引脚未复用这一个异常」。
定向验证 **9/9**（baseline 3/3、improved 6/6，全部 KB-111、`sufficient=true`）；
修复前 improved 探针是 2/6 拒答 + 1/6 选 KB-103。详见 `hard/audit/hard17_fixture_fix.md`。

120 次运行，0 次基础设施错误；裁决 2 次、2 翻、0 错误（均在 baseline）：

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 最终 top-1（裁决后） | 93.3%（56/60） | 91.7%（55/60） | −1.7 |
| 最终 top-3（裁决后） | 93.3%（56/60） | 93.3%（56/60） | 0.0 |
| 机械 top-1（未裁决） | 90.0%（54/60） | 91.7%（55/60） | +1.7 |
| 机械 top-3（未裁决） | 90.0%（54/60） | 93.3%（56/60） | +3.3 |
| pass@1 | 90.0% | 100.0% | +10.0 |
| pass^3 | 90.0% | 90.0% | 0.0 |
| 平均步数 | 4.00 | 3.88 | −0.12 |
| conclude 被契约拒绝 | 6 | 8 | +2 |

Fisher 精确检验（最终 top-3）：**p = 1.0**；机械 top-3：p = 0.743。

分组（最终）：

| 组 | baseline 失败 | improved 失败 | Fisher |
|---|---|---|---|
| 应拒答（18） | 4（22.2%） | 4（22.2%） | p = 1.0 |
| 可诊断（42） | **0** | **0** | p = 1.0 |
| 合计（60） | 4（6.7%） | 4（6.7%） | p = 1.0 |

case 层：两臂失败集合完全相同，都是 `hard13`/`hard14`；discordant 0 条，McNemar p=1.0。

**`hard17` 修复生效：两臂 3/3，过度拒答消失。**
同时 `hard08` 在 improved 也不再过度拒答，`hard10` 两臂 3/3。
但**净 top-3 打平（93.3% vs 93.3%，p=1.0）**：两臂剩余失败**全部落在拒答边界**
（把应拒答案成了具体根因），42 次可诊断试验两臂都是 0 失败。
错误转移在这一轮走到最纯粹的状态——treatment 不再改变总错误数，只改变
`hard13`/`hard14` 之间哪一条失败。

> round 16 与 round 15 只差 `hard17` 夹具；用例集 v4 与 v3 不可直接相减。
> 本轮使用 `--report-dir week08/hard`；主集三件套的 SHA-256 在跑前跑后一致，未被覆盖。

### round 17：回退 KB-102 作用域（KB v6）

round 16 的失败全在拒答边界（`hard13` 5 次、`hard14` 3 次）。取证发现 `hard14` 的
improved 在 KB-102 作用域改动前（rounds 10/11/13/14）是 12/12，改动后（rounds 15/16）
降到 3/6（Fisher p≈0.025）；失败答案逐字引用新 cause 的
「with no earlier fault blocking progress」，并把日志的「no fault record stored」
当成「没有 earlier fault」。

修法：KB-102 回退到 round 14 的文本（`cause: "Watchdog fires before boot completes"`，
`fix: "Feed watchdog earlier or find boot blocker"`），KB 记为 v6（内容同 v4）。
定向探针：`case05` 两臂 3/3 KB-102、`hard18` 两臂 3/3 KB-107、`hard10` improved 3/3
（baseline 2/3 + 1 次 llm_error）、`hard14` improved 2/3（唯一失败选 KB-106，不再选 KB-102）；
探针期间有 2 次瞬时 `llm_error`，不作主证据。

120 次运行；**baseline 有 2 次 LLM 超时**（`hard13` trial 1/3，`Request timed out after 120s`），
improved 0 次。语义裁决 4 次、4 翻、0 错误：

| 指标 | baseline | improved | 变化 |
|---|---|---|---|
| 最终 top-1（原始 60） | 91.7%（55/60） | 96.7%（58/60） | +5.0 |
| 最终 top-3（原始 60） | 91.7%（55/60） | 96.7%（58/60） | +5.0 |
| 有效 top-3（剔除 LLM 错误） | **94.8%（55/58）** | **96.7%（58/60）** | +1.9 |
| 机械 top-3（未裁决） | 86.7%（52/60） | 95.0%（57/60） | +8.3 |
| pass@1 | 95.0% | 100.0% | +5.0 |
| pass^3 | 85.0% | 90.0% | +5.0 |
| 平均步数 | 4.02 | 4.03 | +0.01 |
| conclude 被契约拒绝 | 5 | 6 | +1 |

Fisher：原始 top-3 **p=0.439**；有效 top-3 **p=0.677**；机械 top-3 p=0.204。
裁决翻转：baseline 3 次（`hard09` t2、`hard12` t2/t3），improved 1 次（`hard09` t2）。

分组（原始 60，final）：应拒答 4/18 vs 1/18（p=0.338）；可诊断 1/42 vs 1/42（p=1.0）；
合计 5/60 vs 2/60（p=0.439）。有效样本失败：baseline 3 次 = `hard10` t3（wrong_kb KB-102）、
`hard13` t2（should_refuse KB-103）、`hard15` t2（should_refuse KB-104）；
improved 2 次 = `hard10` t3（wrong_kb KB-102）、`hard13` t3（should_refuse KB-103）。

case 层：baseline 3 条（`hard10`/`hard13`/`hard15`） vs improved 2 条（`hard10`/`hard13`）；
both 2，baseline-only 1（`hard15`），improved-only 0；McNemar p=1.0。

**`hard14` 回归消失：两臂 3/3（均 `sufficient=false`）**，失败不再选 KB-102 或 KB-106。
`hard18` 两臂 3/3 KB-107；`case05` 定向两臂 3/3 KB-102。
但 `hard10` 两臂都是 2/3（都是 trial 3 选 KB-102）——回退后槽位错误仍在，
说明它与此前的 KB-102 措辞无关，是采样噪声。

结论：原始 +5.0pp 被 2 次 baseline LLM 超时放大，有效口径只有 +1.9pp（p=0.677）；
round 8–11、13–17 九轮都没有显著净改进。剩余失败仍集中在拒答边界与 `hard10` 的间歇槽位错误。

> round 17 与 round 16 只差 KB-102 回退；KB v6 内容同 v4，与 v5 不可直接相减。
> 本轮用 `LLM_BASE_URL=http://127.0.0.1:3424/v1` 环境变量覆盖（`.env` 仍写 3425），
> 主集三件套 SHA-256 跑前跑后一致。

### v1 七轮放在一起看

| 轮次 | 结构契约 | token 预算 | baseline 有效 top-3 | treatment 有效 top-3 | 结论 |
|---|---|---|---|---|---|
| round 1 交叉验证 | 无 | 1024 | 80.0% | 75.4% | −4.6，p≈0.66 |
| round 2 契约 prompt | 无 | 1024 | 76.7% | 76.7% | 净 0；拒答 4→0，过度拒答 0→7 |
| round 3a 结构+prompt | 有 | 1024 | — | — | 作废：15 次 length 截断 |
| round 3 结构+全量契约 | 有 | 4096 | 80.0% | 76.7% | top-3 −3.3pp、pass^3 0；拒答 6→0（p=0.019），可诊断 6→14（p=0.071） |
| round 4 结构+仅拒答 | 有 | 4096 | 76.7% | 88.3% | +11.7，p=0.148 |
| round 5 原样复现 | 有 | 4096 | 80.0% | 76.7% | −3.3，p=0.83 |
| round 6 KB 修复 | 有 | 4096 | 75.0% | 85.0% | +10.0，p=0.254；hard18 0/3→2/3 |
| round 7 最终用例集 | 有 | 4096 | 75.0% | **90.0%** | +15.0，p=0.053；hard18 3/3 |

1. **难例集在 v1 上达到了目的，v2 修夹具后难度下降**：v1 baseline 有效 top-3 是
   **75.0–80.0%**、pass^3 **55–70%**；v2 修好 `hard05`/`hard10` 后 baseline 升到 **90.0%**，
   仍低于 easy 集的 98.6%，但不再是 v1 的难度。这是夹具修复的结果，不是模型变强。
2. **整体准确率没有可复现的改进**：v1 六个 prompt 轮次的点估计是
   −4.6 / 0 / −3.3 / +11.7 / −3.3 / +15.0（round 4–7 同一 prompt），单轮 p 在 0.05–0.83 之间摆动；
   三轮合并 +7.8 个百分点，p=0.0795。**v2 上两臂 90.0% vs 90.0%（p=1.0），round 7 的 +15.0 消失。**
   round 9 是 88.3% vs 91.7%（p=0.762），round 10 是 93.3% vs 93.3%（p=1.0），
   round 11 是 91.7% vs 90.0%（p=1.0），round 13（判分 v4）是 88.3% vs 93.3%（p=0.529），
   round 14（hard01 夹具 + v4）是 90.0% vs 95.0%（p=0.491），
   round 15（KB v5）是 90.0% vs 95.0%（p=0.491），
   round 16（hard17 夹具 v4）是 93.3% vs 93.3%（p=1.0），
   round 17（KB-102 回退）原始 91.7% vs 96.7%（p=0.439）、有效 94.8% vs 96.7%（p=0.677），仍然不显著。
3. **拒答方向一致，但代价是过度拒答**：v1 三轮合并试验层 16/54 → 2/54（p=0.0005）；
   可诊断 25 vs 25。**p=0.0005 是伪重复的产物**：同一 case 每臂跑 9 次，ICC≈0.31–0.41；
   按 case 层看，拒答 4/6 vs 2/6（Fisher p=0.567，McNemar p=0.625）。v2 上试验层
   4/18 vs 1/18（p=0.338）、case 层 2/6 vs 1/6（p=1.0）。round 9 上试验层
   7/18 → 0/18（p=0.0076），但可诊断用例从 0/42 失败变成 5/42（p=0.055）；
   case 层是 5 条拒答修好、4 条可诊断弄坏（McNemar p=1.0）。round 10 上试验层
   4/18 → 0/18（p=0.104），可诊断 0/42 → 4/42（p=0.116），case 层 2 条修好、3 条弄坏
   （McNemar p=1.0）。round 11 上试验层 4/18 → 1/18（p=0.338），可诊断 1/42 → 5/42
   （p=0.202），case 层 1 条修好、4 条弄坏、2 条两臂都失败（McNemar p=0.375）。round 13（v4）上试验层
   6/18 → 1/18（p=0.088），可诊断 1/42 → 3/42（p=0.616），case 层 3 条拒答修好、
   1 条可诊断弄坏（McNemar p=0.625）。round 14 上试验层 5/18 → 1/18（p=0.177），
   可诊断 1/42 → 2/42（p=1.0），case 层 4 条 vs 3 条（McNemar p=1.0）。
   round 15 上试验层 5/18 → 1/18（p=0.177），可诊断 1/42 → 2/42（p=1.0），
   case 层 5 条 vs 3 条（McNemar p=0.688）。round 16 上试验层 4/18 → 4/18（p=1.0），
   可诊断 0/42 → 0/42（p=1.0），case 层两臂同为 2 条（McNemar p=1.0）。
   round 17 上试验层 4/18 → 1/18（p=0.338；有效样本 2/18 → 1/18），
   可诊断 1/42 → 1/42（p=1.0），case 层 3 条 vs 2 条（McNemar p=1.0）。
   方向一致，但净收益仍未达到显著。
4. **hard18、hard06、hard01、hard17 已修好且稳定**：hard18 定向验证 18/18、round 7 全量 6/6；
   hard06 在 KB-107 补上写保护支路后，round 9 两臂都是 3/3；round 11、13 两臂仍都是 3/3；
   hard01 夹具修复后 round 14、round 15、round 16 两臂都是 3/3，过度拒答消失；
   hard17 夹具修复后定向 9/9、round 16 两臂都是 3/3，过度拒答消失；
   hard14 在 KB-102 回退后 round 17 两臂都是 3/3（rounds 10–14 也是 3/3）。
5. **成本方向仍不稳定**：+0.48 / +0.30 / −0.17 / −0.22 / +0.17 / −0.01 / −0.28 / −0.02 / +0.02 / −0.03 / −0.15 / +0.05 / +0.07 / −0.12 / +0.01 步。

### 仍然没证明

- **整体准确率的显著改进仍未证明**：三轮合并 p=0.0795，单轮最好 p=0.053。
  效应全部集中在 6 条拒答用例上。
- **round 8–11、13–17 九轮都没有显著净改进**：
  round 9 baseline 7 次失败全在应拒答、improved 5 次全在可诊断，case 层 5 修好 / 4 弄坏；
  round 10 baseline 4 次全在应拒答、improved 4 次全在可诊断，case 层 2 修好 / 3 弄坏；
  round 11 baseline 5 次失败中 4 次在应拒答、1 次在可诊断，improved 6 次中 1 次在应拒答、5 次在可诊断；case 层 1 修好 / 4 弄坏 / 2 两臂都失败；
  round 13（v4）case 层 3 条拒答修好、1 条可诊断弄坏（McNemar p=0.625）；
  round 14（hard01 夹具）case 层 4 条 vs 3 条（McNemar p=1.0）；
  round 15（KB v5）case 层 5 条 vs 3 条（McNemar p=0.688）；
  round 16（hard17 夹具 v4）两臂失败集合相同，均为 `hard13`/`hard14`，discordant 0（McNemar p=1.0）；
  round 17（KB-102 回退）case 层 3 条 vs 2 条（McNemar p=1.0）；有效样本 58 vs 60。
  九轮的净 trial 差（有效样本）分别是 0 / +2 / 0 / −1 / +3 / +3 / +3 / 0 / +1，p 都不显著。
  round 17 原始失败数是 5 vs 2（+3），其中 baseline 的 2 次是 `llm_error` 超时，不是诊断错误。
  prompt 的作用主要是**换错误类型**，不是稳定减少总错误。
  round 12 是 v4 的裁决预算 bug，已作废，不计入。
- **round 7 的 +15.0 是测量伪影**：v2 修好夹具、放宽判分词后，baseline 从 75.0% 升到 90.0%，
  improved 保持 90.0%，两臂持平（p=1.0）。此前被算作「prompt 效果」的差距，
  至少有一部分来自 `hard05`/`hard10` 的夹具缺陷与字面判分。
- **主集数字不可用当前代码复现**：主集两轮用的是交叉验证 prompt，难例集 round 4 起
  的 `CONFIGS` 是拒答自检 prompt。两者不能混为同一个 treatment。
- **试验层面的 p 值是伪重复的**：20 个 case × 9 次，ICC≈0.31–0.41，有效样本量约 42–52；
  case 层总体 13/20 vs 9/20（p=0.344）、拒答 4/6 vs 2/6（p=0.567），都不显著。
  要增加证据，应增加**独立用例**，而不是继续增加同一批用例的重复次数。
- 「三轮合并」是看到结果后的决定；虽然三轮配置相同、方向一致，仍属于研究者自由度。
- baseline 各轮在 75.0%–80.0% 之间摆动（n=60），±3.3 个百分点不需要原因。
- 单用例 k=3，±2 次仍在噪声内；只有按「应拒答 / 可诊断」分组后才能看出方向。
- `hard18` 的判分词放宽是在看到结果之后做的，且带显式泄漏豁免；
  它只影响这一个 case，但属于评分口径改动，预检报告可查。
- `_named_branch` 按字面词匹配（`pullup` 与 `pull`、`configuration` 与 `configured` 不互通），
  会误拒；未知 `kb_id`、`sufficient=true` 但不给 `kb_id` 仍可绕过析取校验。
- 难例是合成的，判别证据在真实设备上未必同样干净；只测了一个模型。
- `hard18` 的判分边界可争议，我把上游判为正确，理由写在该用例的 `discriminator` 里。

## 工作区

本周代码放在 `week08/`。公共代码放 `shared/`。

详细任务与常见坑见 `../docs/PLAN.md` 的 Week 8。

> 先写测试/评测，再写实现；每周日更新 `../docs/LOG.md`。
