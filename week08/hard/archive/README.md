# 难例集消融存档

难例集（`week08/hard_cases.jsonl`，20 条）跑过七轮正式消融，另有 1 轮作废。
基线 prompt 各轮相同；treatment 假设、结构契约和 token 预算不同，所以各轮分开看，不平均。

> **v1 冻结（2026-12-14）**：round 7 结束后，原始夹具与两条日志已冻结到
> `round7_cases_v1/`（`hard_cases.jsonl`、`hard05.log`、`hard10.log`）。
> `hard05` / `hard10` 的夹具矛盾修复、判分词放宽后，工作区用例集变为 v2；
> rounds 1–7 只能与 v1 比较，round 8 起使用 v2，**跨版本不得直接相减**。
> 修复依据见 `../audit/case_fixes_v2.md`。
>
> **round 8（v2）** 已归档到 `round8_v2/`；**round 9（KB v3）** 已归档到
> `round9_kb107_wrp/`；**round 10（判分 v3）** 已归档到 `round10_grader_v3/`；
> **round 11（KB v4，case10）** 已归档到 `round11_kb107_clock/`；
> **round 12（判分 v4，裁决预算 bug）** 已归档到 `round12_judge_budget_bug/`；
> **round 13（判分 v4，预算 1024）** 已归档到 `round13_judge_v4/`；
> **round 14（hard01 夹具 v3 + 判分 v4）** 已归档到 `round14_hard01_fixture/`；
> **round 15（KB v5，KB-102 作用域）** 已归档到 `round15_kb102_scope/`；
> **round 16（hard17 夹具 v4）** 已归档到 `round16_hard17_fixture/`；
> **round 17（KB v6，回退 KB-102 作用域）** 是当前工作区结果，产物在 `..`（`week08/hard/`）。
> `hard17` 修复后用例集从 v3 升到 v4，rounds 1–15 只能与 v4 之前的版本比较，
> **跨版本不得直接相减**；修复依据见 `../audit/hard17_fixture_fix.md`。
> v2 结果：两臂均 90.0%（54/60），p=1.0；round 7 的 +15.0 未复现。
> round 9：88.3% vs 91.7%（p=0.762）；round 10：两臂均 93.3%（p=1.0）；
> round 11：91.7% vs 90.0%（p=1.0）；round 13：88.3% vs 93.3%（p=0.529）；
> round 14：90.0% vs 95.0%（p=0.491）；round 15：90.0% vs 95.0%（p=0.491）；
> round 16：93.3% vs 93.3%（p=1.0）；round 17：原始 91.7% vs 96.7%（p=0.439），
> 有效 94.8% vs 96.7%（p=0.677；baseline 2 次 LLM 超时）。

### v2 / KB v3 之后（不计入上面的七轮）

| 轮次 | 夹具 / 判分 / KB | baseline | improved | 结论 |
|---|---|---|---|---|
| round8_v2 | `hard05`/`hard10` 修复 + 7 条判分词；KB-107 v2（2 支） | 90.0%（54/60） | 90.0%（54/60） | p=1.0；round 7 的 +15.0 未复现 |
| round9_kb107_wrp | 同 v2；KB-107 v3（补写保护支路） | 88.3%（53/60） | 91.7%（55/60） | p=0.762；拒答 7→0、可诊断 0→5，错误转移 |
| round10_grader_v3 | 同 round 9；`hard03`/`hard11` 各加 1 条 accept | 93.3%（56/60） | 93.3%（56/60） | p=1.0；拒答 4→0、可诊断 0→4，错误转移 |
| round11_kb107_clock | 同 round 10；KB-107 补时钟支路（case10） | 91.7%（55/60） | 90.0%（54/60） | p=1.0；拒答 4→1、可诊断 1→5；4 轮无净改进 |
| round12_judge_budget_bug | 判分 v4 语义裁决；`max_tokens=256` | 86.7%（52/60） | 91.7%（55/60） | **作废**：1 次裁决 `finish_reason=length` |
| round13_judge_v4 | 同 round 12；裁决预算 1024 | 88.3%（53/60） | 93.3%（56/60） | p=0.529；裁决 3 次、3 翻、0 错误 |
| round14_hard01_fixture | 同 round 13；hard01 夹具 v3（排除 not-configured 支） | 90.0%（54/60） | 95.0%（57/60） | p=0.491；裁决 1 次、1 翻；hard01 两臂 3/3 |
| round15_kb102_scope | 同 round 14；KB-102 限定为无 earlier fault 的 boot 超时（KB v5） | 90.0%（54/60） | 95.0%（57/60） | p=0.491；机械 86.7% vs 93.3%；裁决 3 次、3 翻；hard10 失败移到 baseline |
| round16_hard17_fixture | 同 round 15；hard17 夹具 v4（SCL 空闲为高、写明 PB6/PB7） | 93.3%（56/60） | 93.3%（56/60） | p=1.0；两臂失败全在拒答边界（hard13/hard14）；hard17 两臂 3/3 |
| round17_kb102_revert | 同 round 16；KB-102 回退到 v4 文本（KB v6） | 91.7%（55/60）；有效 94.8%（55/58） | 96.7%（58/60）；有效 96.7% | 原始 p=0.439，有效 p=0.677；baseline 2 次 LLM 超时；hard14 两臂 3/3；hard10 两臂 2/3 |

> round 9 的 `hard06`/`hard18` 两臂都是 3/3；KB-107 v3 的定向验证 16/16。
> 修改前的 KB 在 `round8_kb_before_hard06_fix/knowledge.jsonl`。

| 轮次 | treatment 假设 | 结构契约 | token 预算 | baseline 有效 top-3 | treatment 有效 top-3 | 结论 |
|---|---|---|---|---|---|---|
| round1_crosscheck | conclude 前交叉验证两条独立证据，KB 弱就重查 | 无 | 1024 | 80.0% | 75.4% | 无改进，成本 +12% |
| round2_contract | 输出契约自检：解释里说「无法区分」就必须拒答 | 无 | 1024 | 76.7% | 76.7% | 拒答错误清零，换成等量过度拒答，净 0 |
| round3a_truncated | 契约写进结构（`sufficient` 必填 + `ruled_out`） | 有 | 1024 | — | — | **作废**：15 次 `finish_reason=length`，测到的是截断 |
| round3_structural | 同上，并把 completion 预算提到 4096 | 有 | 4096 | 80.0% | 76.7% | top-3 −3.3pp、pass^3 0；应拒答 6→0（p=0.019），可诊断 6→14（p=0.071） |
| round4_refusal_only | 只留「说不清就拒答」，析取规则交给结构 | 有 | 4096 | 76.7% | 88.3% | +11.7，p=0.148；拒答 6→1，可诊断 8→6 |
| round5_replication | 与 round4 完全相同，原样复现 | 有 | 4096 | 80.0% | 76.7% | **未复现**（−3.3，p=0.83）；两轮合并 +4.2（p=0.52），拒答 10→2（p=0.024） |
| round6_kb_fix | 补全 KB-107 的 cause（擦除超时或超过看门狗），prompt 不变 | 有 | 4096 | 75.0% | 85.0% | hard18 0/3→2/3（6/6 改选 KB-107）；整体 +10.0，p=0.254 |
| round7_final_cases（外层） | 最终用例集（KB 修复 + hard18 判分词 `erase`），prompt 不变 | 有 | 4096 | 75.0% | **90.0%** | +15.0，p=0.053；hard18 3/3；三轮合并拒答 16/54→2/54（试验层 p=0.0005；case 层不显著，见 `../audit/statistics_audit.md`） |

## 轮次之间的差异

- **round1 → round2**：只换了 treatment prompt。
- **round2 → round3**：两臂共享两项基础设施改动：
  1. `week07/tools.py` + `week07/diagnose.py` 的结构契约（`sufficient` 必填、
     析取式 KB 条目必须用 `ruled_out` 指名排除的一支）；
  2. `max_tokens` 1024 → 4096。
  因此 round3 的 baseline 不能与 round2 的 baseline 直接相减当作 prompt 效应。
- **round3a**：round3 的第一次运行，`max_tokens` 仍是 1024。模型把预算花在
  `reasoning_content` 上，改进组 11/60、基线组 4/60 次返回空内容，
  `finish_reason=length`。旧口径把它记为基础设施错误并从有效样本剔除，
  会制造「改进组有效样本更好」的假象。该轮数据不再使用。
  证据：`round3a_truncated/empty_response_evidence.log`（响应里
  `finish_reason='length'`，`reasoning_content` 停在权衡两支的半句上）。
- **round3 与 round3a 的 treatment prompt 相同**，只差 token 预算。
- **round3 → round4**：只删 treatment prompt 里的析取规则与 `ruled_out` 说明，
  结构、预算、模型、用例全部不变。round4 因此是 round3 结论的直接检验。
- **round4 → round5**：完全不变，用于复现 round4 的 +11.7。结果是**没有复现**。
- **round5 → round6**：只改共享 KB 里 KB-107 一条（cause 扩成「超时或超过看门狗」），
  prompt、结构、预算、用例全部不变。round6 的绝对准确率因此不能与 round1–5 直接相减。
- **round6 之后**：hard18 的 `expected_keywords` 从 `flash erase` 放宽到 `erase`，
  并加显式泄漏豁免（`erase` 出现在日志里）。定向验证 baseline 9/9、improved 9/9。
- **round6 → round7**：唯一差异是 hard18 的判分词（round7 用放宽后的版本）。
  prompt、结构、预算、KB 全部不变；round7 的 hard18 两臂都是 3/3，验证了定向结论。

> round1 的 treatment prompt 已被 round2 替换，结果保留作对照。
> round1 证明「交叉验证」无效；round2 证明「契约自检」能修好目标用例但会外溢；
> round3 证明结构把过度拒答从 7 压到 3、但全量 prompt 让可诊断失败翻倍；
> round4 删掉析取规则后点估计首次转正（+11.7，p=0.148）；
> round5 原样复现失败（−3.3），两轮合并整体无差异（+4.2，p=0.52），
> 只有拒答子组稳定（10/36 → 2/36，p=0.024）；
> round6 换变量修知识库，hard18 从 0/3 修到 2/3，是六轮里唯一可归因的单点修复；
> round7 在最终用例集上重跑，hard18 稳定 3/3，整体 75.0% → 90.0%（p=0.053），
> 三轮合并后拒答子组 16/54 → 2/54（试验层 p=0.0005），可诊断子组 25 vs 25 持平。
> **但这是伪重复**：同一 case 每臂 9 次，ICC≈0.31–0.41；case 层拒答 4/6 vs 2/6（p=0.567），
> 总体 13/20 vs 9/20（p=0.344），都不显著。见 `../audit/statistics_audit.md`。
