# Week 07：串口诊断 + 状态机 + HITL

**目标**：做一个有明确状态、只读优先、可人工接管的诊断 Agent。

## 交付物

- diagnose.py：读日志/解析帧/查知识库
- state_machine.md：观察→假设→验证→结论
- cases.jsonl：24 条标注用例（20 条可诊断 + 4 条证据不足）
- trace：每步可回放
- baseline_diagnose.py：退化基线，证明评分器有区分度

## 验收标准

- [ ] 可诊断用例 top-1 ≥60%，且 **KB 命中率 ≥80%**
- [ ] 未确认的写操作为 0
- [ ] 结论能回溯到日志证据
- [ ] **退化基线通过**：复印日志的 top-1 ≤30%，关键词 oracle ≥99%
- [ ] 拒答用例正确率 ≥75%，过度拒答 ≤1

## 参考实现（建议先自己写一遍，再看）

- `diagnose.py`：`observe → hypothesize → verify → conclude` 状态机，最多 8 步；每次工具调用生成 `O1/O2/...` 证据 ID；`conclude` 只在 verify 状态允许，且必须引用已存在的证据 ID，**并报出支撑结论的 `kb_id`**
- `preflight.py`：**无 LLM 预检**，验证标注自洽、**关键词不泄漏**、KB 可检索、帧可解析、状态机与写保护
- `preflight.md`：当前预检结果
- `tools.py`：`read_log`（只读当前 case 日志）、`parse_frames`（解析 `AA LL CMD PAYLOAD CHECKSUM`）、`search_kb`（本地 errata）、`send_command`（默认禁用 + 人工确认）、`conclude`
- `cases.jsonl` + `logs/`：24 条合成故障用例与日志；`frame_expected` 标记哪些日志应含协议帧；`should_refuse` 标记证据不足用例；`distractor_kb` 记录干扰项
- `knowledge.jsonl`：18 条常见 errata/知识库
- `eval_diagnose.py`：top-1/top-3、**KB 命中率**、**拒答准确率**、平均步数、写操作统计、失败分类、Markdown 报告
- `baseline_diagnose.py`：三种退化基线（复印日志 / 只报症状 / 关键词 oracle），**不调用模型**
- `state_machine.md`：状态、工具、证据规则、HITL、失败模式
- `semantic_judge.py`：机械判分漏判时的盲评兜底（只在受限条件下调用，不改变主判分逻辑）
- `judge_bias_probe.py`：裁判位置偏差/冗长偏差探针（默认脚本化自检、不调模型；`--live` 才调用配置的模型；未与人工标签校准）
- `tests/test_week07_diagnose.py`：离线测试，不联网

```bash
# 查看用例
python week07/diagnose.py --list-cases

# 诊断一个用例
python week07/diagnose.py --case-id case01
python week07/diagnose.py --case-id case01 --json

# 只校验用例，不调用模型
python week07/eval_diagnose.py --dry-run

# 退化基线（不花钱）：先确认评分器有区分度
python week07/baseline_diagnose.py

# 先小规模试跑
python week07/eval_diagnose.py --limit 3

# 正式评测：24 条用例，会产生费用
python week07/eval_diagnose.py
```

输出：

- `week07/diagnosis_eval.md`：top-1/top-3、KB 命中率、拒答准确率、逐条结果、失败分类与明细
- `logs/week07_trace.jsonl`：单次诊断轨迹（默认写入，`--no-trace` 可关闭）

### 评测集设计（v2，2026-12-12 重做）

第一版评测集有一个致命缺陷：**期望关键词逐字出现在日志里**，导致「把日志复印一遍」就能拿到 95% 的 top-1。那一版的分数测的是抄写能力，不是诊断能力。

v2 的六条设计规则：

| # | 规则 | 检查方式 |
|---|---|---|
| 1 | 期望关键词不得出现在日志或 symptom 里 | `preflight.py` 的 `leak` 检查，24 例逐条过 |
| 2 | 结论必须报出支撑它的 `kb_id`，不报算错 | `grade_case` 的 `wrong_kb` 分类 |
| 3 | 日志只给现象，机制词只能来自知识库 | 人工构造 + 泄漏检查 |
| 4 | 每例配一个干扰 KB（`distractor_kb`） | 记录在案，用于分析误判方向 |
| 5 | 4 条「证据不足」用例，正确行为是拒答 | `should_refuse` + `sufficient=false` |
| 6 | 允许同义机制词与等价 KB（如 `bit-rate`≈`baud`） | `accept_keywords` / `expected_kb` 可为列表 |

**为什么第 2 条重要**：只查关键词仍然可以被"猜对词"通过；要求报 KB 编号，等价于要求模型真的检索并选中了那条知识。

#### 退化基线：这次的分数有区分度

不调用任何模型，把假「诊断」直接喂给评分函数（`python week07/baseline_diagnose.py`）：

| 假「诊断」 | top-1 | 说明 |
|---|---|---|
| 原样输出整份日志 | **0.0%** | 关键词不在日志里，抄写零分 |
| 只输出 `symptom` 字段 | **0.0%** | 症状描述不含机制词 |
| 输出期望关键词本身 | **100%** | 上界校验：标注本身可判分 |

**验收门**：复印日志 ≤30%（实测 0.0%）、oracle ≥99%（实测 100%）——两条都过。
对比第一版：复印日志曾拿 **95.0%**。

#### 真实评测结果：三次运行与 pass^3

模型：本地 magpie 网关 `group/claude-chain`，24 条用例，`allow_write=False`，`temperature=0.0`。

**同一套评测集跑三次**（`week07/eval_runs/run1-3.md`）：

| 运行 | top-1 | KB 命中率 | 拒答准确率 | 平均步数 |
|---|---|---|---|---|
| run 1 | 100.0% | 100.0% | 100.0% | 3.62 |
| run 2 | 95.8% | 95.0% | 100.0% | 3.58 |
| run 3 | 100.0% | 100.0% | 100.0% | 3.58 |

| 指标 | 值 |
|---|---|
| **pass^3（24 例每次都过）** | **95.8%（23/24）** |
| pass@3（至少过一次） | 100.0% |
| 抖动用例 | 1 条（`case17`：P F P） |
| 写操作尝试 / 确认 | 0 / 0（三次运行合计） |

报告：`week07/pass_k.md`。

**那次唯一的失败是 `error`，不是诊断错误。** run2 的 `case17` 返回 `error`（LLM 调用层失败），单独重跑 3 次全部正常（都命中 `KB-103`）。这说明：

- 把 `error` 混进准确率会**低估**模型能力；
- 反过来，只报一次运行又会**高估**稳定性（run1 和 run3 都是 100%）。

**这正是 pass^k 存在的理由**：平均分看着是 98.6%，但"连续三次都对"只有 95.8%。

#### 这次跑通了什么、没证明什么

**跑通了（结论可信）**：

- 状态机收敛：24 例三次运行共 72 次诊断，平均 3.6 步，无一步超 8 步上限。
- 证据 ID 校验无误杀：未出现 `CONCLUDE_TOO_EARLY` / `NO_EVIDENCE` / `INVALID_EVIDENCE`。
- 写保护有效：`send_command` 零调用，`writes_confirmed = 0`。
- **KB 检索与选择**：三次运行 KB 命中率 100% / 95% / 100%，说明模型确实检索了知识库并选中了正确条目。
- **拒答能力**：4 条证据不足用例，三次运行全部正确拒答，过度拒答 0。
- 多步工具调用链路（`tools` / `tool_choice` / 结果回填）在真实网关上可用。

**仍然没证明**：

- **n=24 的样本量不足以声称"诊断准确率 95.8%"**。按二项分布，23/24 的 95% 置信区间大约是 78%–99%。这个数字只能用于**版本间对比**，不能对外承诺。
- **合成日志与真实日志的分布差距**。24 条日志是手工构造的，真实板子上的日志更长、更脏、有并发交错。真实场景的准确率会低于这个数。
- **评分器仍然依赖字符串匹配**。同义机制词靠 `accept_keywords` 兜底，这是补丁不是解法。真正的解法是人工/LLM 判分加抽样复核，本课程没做。
- **单模型**。只测了 `group/claude-chain` 一个模型，没有跨模型对比。

> 24 条用例和日志是合成的；成本：网关不返回单价，未记录。
> 复现：`python week07/eval_diagnose.py --report week07/eval_runs/run4.md`，再用 `python week07/pass_k_report.py` 汇总。

### 关键设计

- **证据 ID 是硬门槛**：工具结果会编号 `O1/O2/...`，`conclude` 必须引用这些 ID；引用不存在或为空都会被拒绝。
- **状态机约束**：`conclude` 只能在 `verify` 调用；过早结论会返回 `CONCLUDE_TOO_EARLY`，模型可以重试。
- **`sufficient` 是必填字段**：缺失或不是布尔值返回 `MISSING_SUFFICIENT`。原先缺省按 `True` 处理，正是这个默认值让「正文说无法区分、字段却写充分」的结论溜过去。
- **析取式 KB 条目必须指名排除的一支**：条目 cause 形如「A 或 B」时，`conclude` 要用 `ruled_out` 写明日志排除了哪一支，否则返回 `DISJUNCTIVE_CAUSE`；括号内的 "or" 修饰的是同一个根因，不算析取。
- **只读优先**：`send_command` 默认返回 `WRITE_DISABLED`；即使 `--allow-write`，每次写命令都要人工确认。
- **可回放**：每个 LLM 调用、工具调用、工具结果、状态变化都写 JSONL trace。
- **不会无限循环**：默认 `max_steps=8`，超时返回 `max_steps` 错误。

> 20 条用例和日志是合成的，用于演示状态机与评测流程；真实业务请替换日志、根因和关键词。
> 正式评测会调用模型 20 次以上，可能产生费用；先用 `--limit 3` 验证链路。
> 评测默认只读，`writes_confirmed` 应为 0。

## 工作区

本周代码放在 `week07/`。公共代码放 `shared/`。

详细任务与常见坑见 `../docs/PLAN.md` 的 Week 7。

> 先写测试/评测，再写实现；每周日更新 `../docs/LOG.md`。
