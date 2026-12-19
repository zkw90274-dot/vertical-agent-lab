# 判分 v4：语义裁决（2026-12-14）

## 1. 为什么不再加词

前四轮（v1、v2、v3、KB v4）反复出现同一类失败：答案根因正确，但没命中字面词表。

| 轮次 | 误杀例子 | 当时的处理 |
|---|---|---|
| round 8 | `stack is too small and overflowed`、`clock gated off` | 未处理 |
| round 9 | `alternate-function register`、`Checksum scope mismatch` | 下一轮加词 |
| round 10 | `no working voltage reference`、`no conversion reference` | 未处理 |
| round 11 | `checksum covers the header plus payload` | 未处理 |

继续「失败一次、加一条短语」会把判分调成对模型措辞的拟合。v4 改用**语义裁决**：
机械判分失败时，让一个盲判模型回答「候选答案是否与参考根因同一物理根因」。

## 2. 触发条件

只有同时满足以下四条才送裁决：

1. 机械判分为 `wrong_root_cause`；
2. `sufficient=true`（不是拒答）；
3. KB 门通过；
4. 不是基础设施错误。

拒答、KB 错误、工具错误、超步数都不送裁决，保持原判。

## 3. 裁决提示词（盲判）

裁决器只看到：

- 用例 `symptom`；
- 参考 `root_cause`；
- `discriminator`（决定性观察）；
- 编号后的候选答案（root_cause + 前 2 个 alternatives）。

它**看不到** arm 名称、trial 编号、机械判分结果。提示词要求：

> 哪个候选与参考根因是同一物理根因？措辞可以不同；不要接受不同根因、下游症状、
> 或只复述日志的答案。只回答第一个匹配编号或 NONE。

`temperature=0`，`max_tokens=1024`。预算踩过两次坑：

- 8 token：隐藏 reasoning 直接吃光，`finish_reason=length`，content 为空；
- 256 token：round 12 的 `hard08 improved 2` 仍被吃光，裁决记为 `error`；
- 1024 token：同一条答案连续两次都返回 `1`，确认是真误杀。

round 12 因此归档为 `archive/round12_judge_budget_bug/`，主结果改用 round 13。

## 4. 校准（真实模型，非离线断言）

### 4.1 存档失败回放

round 8–11 中所有 `wrong_root_cause` + `sufficient=true` + KB 正确的试验：

| 轮次 | 用例 | 裁决 | 说明 |
|---|---|---|---|
| round 8 | hard11 baseline 3 | 1 | `Checksum scope mismatch` |
| round 8 | hard09 improved 1 | 1 | `stack is too small and overflowed` |
| round 8 | hard12 improved 2 | 1 | `clock gated off` |
| round 9 | hard03 improved 3 | 1 | `alternate-function register` |
| round 9 | hard11 improved 3 | 1 | `Checksum scope mismatch` |

5/5 翻为通过；没有把真正错误的答案翻过来。

### 4.2 已知正确 / 负向对照

- 4 条已知正确表述（hard01、hard03、hard11×2）→ 全部 `1`。
- 6 条负向对照（hard01 校准错误、hard02 载荷损坏、hard11 载荷损坏、
  hard17 地址错误、hard09 堆碎片、hard08 USB 时钟过慢）→ 全部 `NONE`。

## 5. 报告口径

`eval_report.md` 的 top-1/top-3 是**语义裁决后的最终值**；同一报告新增
「语义裁决」表，列出机械 top-1/top-3、裁决次数、翻为通过次数、裁决错误次数。
`trials.csv` 新增 `mechanical_top1`、`mechanical_top3`、`judge`、`reason` 四列，
其中 `judge` 为 `1/2/3`、`none` 或 `error: ...`。

## 6. round 13 结果

120 次运行，1 次基础设施错误（improved `hard17` HTTP 502），裁决 3 次、翻为通过 3 次、
0 次错误。三次翻案分别是 `hard08` baseline、`hard05` improved、`hard08` improved，
回放原文确认都是根因正确的真误杀。

| 口径 | baseline | improved | Fisher |
|---|---|---|---|
| 最终 top-3（裁决后） | 88.3%（53/60） | **93.3%（56/60）** | p=0.529 |
| 机械 top-3（未裁决） | 86.7%（52/60） | 90.0%（54/60） | p=0.777 |

方向首次转正 +5.0pp，但仍不显著；round 8–11、13 五轮都没有显著净改进。
裁决器没有把负向对照翻过来（校准阶段 6/6 `NONE`），本轮也没有出现裁决错误。

## 7. 风险与边界

- **裁决器与 Agent 同模型家族**：可能系统性偏宽或偏严。负向对照 6/6 是必要条件，
  不是充分条件；主结果同时给机械值，读者可自行判断。
- **裁决是随机的**：`temperature=0` 降低方差，但不保证逐次可复现；每轮必须落盘
  `judge` 列，不能只保留最终分数。
- **成本**：只对失败试验调用，round 11 量级约 4–6 次/轮，远低于重跑成本。
- **不是通用语义指标**：它仍然是「模型判模型」，不能替代人工标注或真正的语义相似度评估；
  它是一种可审计的兜底，不是判分的最终形态。
- **跨版本不可比**：v4 与 v1–v3 的绝对准确率不可直接相减。
