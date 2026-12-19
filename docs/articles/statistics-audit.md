# 同一批 20 条难例跑了七轮：一次统计审计与伪重复的教训

> 本文复盘 Week 8 难例集消融实验的统计审计。所有数字均来自仓库归档数据与审计报告
> `week08/hard/audit/statistics_audit.md`，并可复现：先读结论，再看数据、公式与工具。

## 结论先行

1. **180 次试验不是 180 个独立样本。** 同一批 20 条难例，每轮每臂各跑 3 次；合并 3 轮后每个 case 每臂 9 次。按 case 做单因素随机效应估计，baseline 的 ICC = **0.4064**、improved 的 ICC = **0.3055**，9 次/case 的设计效应 4.25 / 3.44，有效样本量只有约 **42 / 52**（名义 N = 180）。试验层的显著性被伪重复（pseudoreplication）放大了。
2. **审计在 README 中查出 2 处硬数字错误并已更正**：round 6 应拒答子组的 `p = 0.075` 与声明的 `7/18 vs 2/18` 不符（正确双侧 Fisher p = **0.1212**；`0.075036` 属于 `9/18 vs 3/18`）；“六个 prompt 轮次的点估计”把 round 3 写成 0（实际为 **−3.3pp**）。
3. **合并后的总体结果不显著，且功效只有 42.2%。** `41/180 (22.78%) vs 27/180 (15.00%)`，双侧 Fisher p = **0.0795**；按该观测效应，180/臂的精确功效为 **42.2%**，精确枚举达到 80% 功效需要 **420/臂**（正态近似 394/臂）。p = 0.0795 只能说明“证据不足”，不是“有趋势”，更不是“证明无效”。
4. **多重比较后唯一存活的是合并拒答子组**（`16/54 vs 2/54`，p = 0.000471），但它在 case 层面不复现（`4/6 vs 2/6`，Fisher p = 0.567）。**下一步应当增加独立用例，而不是继续增加同一批 20 条 case 的重复次数。**

---

## 1. 实验设计与数据

- 难例集共 **20 条**：6 条应拒答（`hard13`/`14`/`15`/`16`/`19`/`20`）+ 14 条可诊断。
- 每轮每臂每 case 跑 **3 次**，即 60 trials/臂、120 trials/轮。
- round 1–7 属于 v1 夹具与判分词，round 8 起改用 v2，**跨版本不得直接相减**。v1 冻结于 round 7。
- round 4、5、7 使用同一套 prompt 与结构契约，合并后每臂 180 trials、每 case 9 trials。这也是本文做伪重复分析的样本。

数据路径：

- `week08/hard/archive/round4_refusal_only/trials.csv`
- `week08/hard/archive/round5_replication/trials.csv`
- `week08/hard/archive/round7_final_cases/trials.csv`
- `week08/hard/archive/round11_kb107_clock/trials.csv`

## 2. 试验层：数字核对与两处硬错误

合并 round 4+5+7 的失败数（失败 = top-3 未命中）：

| 组 | baseline 失败 | improved 失败 | Fisher（双侧） |
|---|---|---|---|
| 应拒答（54） | 16（29.6%） | 2（3.7%） | **0.000471** |
| 可诊断（126） | 25（19.8%） | 25（19.8%） | 1.000 |
| 合计（180） | 41（22.78%） | 27（15.00%） | **0.079533** |

按通过数表示：baseline 139/180（77.22%），improved 153/180（85.00%）。

审计逐项复算后发现 README 有 2 处硬数字错误：

1. **round 6 应拒答子组的 p 值**：声明是 `7/18 vs 2/18` 且 `p = 0.075`。按声明的数字做双侧 Fisher，结果应为 **0.1212**；`0.075036` 恰好等于 `9/18 vs 3/18` 的 Fisher p。README 已改为 0.121。
2. **round 3 的点估计**：六个 prompt 轮次的点估计一度写成 `... / 0 / ...`。round 3 的有效 top-3 实际是 `80.0% (48/60) vs 76.7% (46/60) = −3.3pp`，正确序列为 `−4.6 / 0 / −3.3 / +11.7 / −3.3 / +15.0`。README 已更正为 −3.3。

关于 `p = 0.0795` 的正确解读（详见审计 §3.5–3.6）：

- 在观测效应为真的假设下，`n = 180/臂` 的 p 值中位数就是 **0.0794**；0.0795 是典型结果，不是“差一点就显著”。
- 当前设计只有 **42.2%** 功效；95% CI 为差值 +7.8pp（−0.3 到 +15.8pp），仍包含有实际意义的效应。
- 若真实效应只有 4–6pp，正态近似需要约 700–1500/臂；按每轮 60/臂相当于再跑 9–22 轮。
- 不能事后改单侧（单侧 p = 0.0398 只有在方向预先指定时才合法），也不能把不显著读成“证明无效”。

## 3. 伪重复：ICC、设计效应与有效样本量

把 180 次/臂的试验当成独立样本，是这次审计发现的比抄错数字更严重的问题。失败高度集中在少数 case：`hard10` baseline 8/9、`hard18` baseline 6/9、`hard13` baseline 8/9，而 `hard03`/`hard04`/`hard07` 为 0/9。

对每臂的 trial 通过指示（0/1）按 case 分组，做单因素随机效应方差分析（ICC(1)）：

```text
ICC(1) = (MSB − MSW) / (MSB + (n0 − 1) × MSW)
n0     = (N − Σ n_i² / N) / (k − 1)      # 平衡设计 n0 = m（每 case 试验数）
设计效应 deff = 1 + (m − 1) × ICC
有效样本量 n_eff = N / deff
```

**假设**：各 case 相互独立；同一 case 内的 trial 共享一个随机 case 效应（单因素随机效应模型）；平衡设计下 m = 9。负 ICC 在设计效应与有效样本量中截断为 0。

| 臂 | ICC | m | 设计效应 | 有效 n（N = 180） |
|---|---|---|---|---|
| baseline | **0.4064** | 9 | **4.25** | **42.3** |
| improved | **0.3055** | 9 | **3.44** | **52.3** |

把分析单位换成 case（任一 trial 失败即该 case 失败）：

| 组 | baseline any-failure | improved any-failure | Fisher | McNemar 精确 p |
|---|---|---|---|---|
| 总体（20） | 13 | 9 | 0.3406 | 0.3438 |
| 应拒答（6） | 4 | 2 | 0.5671 | 0.6250 |
| 可诊断（14） | 9 | 7 | 0.7036 | 0.6875 |

总体 case 配对为：两臂都通过 4、仅 improved 通过 7、仅 baseline 通过 3、两臂都失败 6。可以看到：

- 试验层拒答子组 `p = 0.000471` 在 case 层变成 `p = 0.567`；独立单位只有 6 个 case，而不是 54 个独立 trial。
- 试验层 Fisher p 忽略聚类，通常偏小（anti-conservative）。在 ICC ≈ 0.31–0.41 下，名义 180 次试验只相当于约 42–52 个独立观测。

一个单轮例子（round 11）：试验层 `55/60 (91.7%) vs 54/60 (90.0%)`，p = 1.0；case 层 1 条修好（`hard15`）、4 条弄坏（`hard05`/`hard08`/`hard11`/`hard17`）、2 条两臂都失败（`hard01`/`hard13`）、13 条两臂都通过，McNemar 精确 p = **0.375**（case 层 Fisher p = 0.4506）。`week08/hard/audit/recompute_round11.py` 与 `tools/stats_audit.py` 都能复算这组数字。

## 4. 多重比较、研究者自由度与停止规则

- **检验数量**：README 正文的 hard 集共报告 17 个 Fisher 检验（另有 3 个 case 层检验与 7 个 pass^3 补充检验，合计可达 27 个）。对 17 个检验做 Holm（FWER）与 Benjamini–Hochberg（FDR），**只有合并拒答 p = 0.000471 存活**；合并总体 p = 0.0795 和 round 7 的 p = 0.0528 都不存活。并入 27 个检验后 Holm 最小阈值为 0.05/27 = 0.00185，合并拒答仍存活，结论不变。
- **optional stopping 与合并决定**：七轮是顺序看的：R4 首次正向（+11.7pp，p = 0.148）→ R5 原样复现失败（−3.3pp）→ R6 改 KB（+10.0pp，p = 0.254）→ R7（+15.0pp，p = 0.053）→ 事后合并 R4+R5+R7（+7.8pp，p = 0.0795）。README 已注明“跑完三轮再合并是看到结果后做的决定”。若做 7 次独立的零假设检验，FWER = 1 − 0.95⁷ = **30.2%**；实际检验因共享数据相关，不会正好是 30.2%，但一定高于单次 5%。
- **运行顺序未随机化**：两臂固定按 baseline 先、improved 后运行；若模型/API 随时间漂移，时间效应会与臂效应混淆。
- **不事后加词**：round 11 有 3 次字面误杀（根因正确但未命中词表），审计后仍按失败计，未事后扩充词表。即便接受这 3 条，两臂都是 56/60，p = 1.0，case 层 2 vs 4（McNemar p = 0.625），结论不变。
- **冻结测试集**：v1 在 round 7 后冻结，v2 自 round 8 起另行计数；不能把 v2 的 90.0% vs 90.0% 与 v1 的七轮混在一起比较。继续在同一批 20 条 case 上调参，本质上是在拟合这批 case。

## 5. 工具：`tools/stats_audit.py`

`tools/stats_audit.py` 仅使用 Python 标准库，离线运行、无副作用；`python tools/stats_audit.py --help` 可查看全部选项。默认自动识别 week08 archive 的 `trials.csv` 列（`case_id`/`config`/`top3`），也支持通用列名 `case_id`/`arm`/`passed`（或 `score` + `--threshold`），可用 `--case-col`、`--arm-col`、`--outcome-col` 覆盖。输出包括：每臂成功率、试验层双侧 Fisher 精确 p、case 层配对表（both / improved-only / baseline-only / both-failed）、精确 McNemar p、每臂 ICC / 设计效应 / 有效样本量，以及基于观测效应的精确功效与达到目标功效所需 n/臂（`--json` 输出机器可读结果）。

复现命令：

```bash
python tools/stats_audit.py week08/hard/archive/round11_kb107_clock/trials.csv

python tools/stats_audit.py week08/hard/archive/round4_refusal_only/trials.csv week08/hard/archive/round5_replication/trials.csv week08/hard/archive/round7_final_cases/trials.csv
```

合并数据的输出摘要（节选）：

```text
trial level: baseline 139/180 pass (77.22%) | improved 153/180 pass (85.00%) | Fisher exact two-sided p=0.079533
case pairing (any failed trial = case failure): both=4 improved-only=7 baseline-only=3 both-failed=6
  case failures: baseline 13/20 vs improved 9/20 | Fisher p=0.340644 | McNemar p=0.343750
  baseline: ICC=0.4064 m=9.0 design effect=4.25 n_eff=42.3 (N=180)
  improved: ICC=0.3055 m=9.0 design effect=3.44 n_eff=52.3 (N=180)
power (two-sided Fisher, alpha=0.05, observed rates, n=180/arm): exact power=42.2%
  required n/arm for 80% power: exact=420 (normal approx 394)
```

测试位于 `tests/test_stats_audit.py`，覆盖 Fisher、McNemar 精确 p、ICC / 设计效应 / 有效样本量、功效枚举以及上述归档数据的复算。

## 6. 下一次该怎么做

1. **增加独立 case，而不是重复次数**。重复试验只能降低测量噪声，不能增加 case 间的独立性；在 ICC ≈ 0.31–0.41 下，继续跑同一批 20 条 case 的边际信息量递减。优先扩充难例集（例如新增 20–40 条独立 case），再把 420/臂的名义计算作为次要参考。
2. **把分析单位改为 case**（或混合效应模型：固定效应 arm，随机截距 case 与 round），试验层 Fisher 只作为描述性/次要分析；若仍报告试验层 p，必须同时给出 ICC、设计效应与 case 层结果。
3. **预先冻结分析计划**：主终点（例如冻结用例的 case 层失败率）、检验方法、α = 0.05 双侧、固定轮数与停止规则；不做“看到结果再合并/再切子组”。
4. **随机化或交替运行顺序**，至少在同一 case 内交替两臂，降低时间漂移混淆。
5. **如实报告多重性**：对探索性 family 报告 Holm/BH；子组结果标注为探索性，不能因总体不显著就改把子组当主结论。

审计给出的粗略配对 t 功效估计是：当前 20 个 case、3 轮时约 27%；在“轮次独立、效应和 SD 不变”的强假设下，20 个 case 要达到 80% 约需 12–13 轮总计（即再跑 9–10 轮）。这是粗略推断而非精确设计，更加说明扩充独立 case 比重复同一批 case 更有效。

---

## 出处

- `week08/hard/audit/statistics_audit.md`：完整统计审计（数字核对、功效、ICC/伪重复、多重校正、研究者自由度）。
- `week08/README.md`：round 4+5+7 合并表、case 层表、round 11 结果与 v1 七轮汇总。
- `week08/hard/audit/recompute_round11.py`：round 11 case 层复算脚本。
- `week08/hard/archive/` 下各轮 `trials.csv`：原始逐 trial 数据。
- `tools/stats_audit.py` 与 `tests/test_stats_audit.py`：本文所用的离线统计审计工具与测试。
