# hard01 过度拒答修复记录（2026-12-14）

## 1. 问题

round 13 的 improved 臂在 `hard01` 上 2/3 过度拒答。原文：

> "matches KB-105 ... but the log cannot discriminate between that entry's two branches:
> (a) VREF not powered (VREF+/ref+ pin measured 0.00 V) versus
> (b) VREF not configured (internal reference buffer enable = 0)."

这不是模型乱拒。KB-105 的 cause 是析取：

```text
VREF not powered or not configured
```

而 `hard01.log` 同时给出两支的正信号：

```text
[00.020] adc: ref+ pin = 0.00 V          ← 指向 not powered
[00.030] adc: internal buffer enable = 0 ← 指向 not configured
```

结构契约要求析取式 KB 必须用 `ruled_out` 排掉一支；日志两支都成立，模型无法排掉，
按「无法区分就拒答」只能拒答。**这是夹具与 KB 的错配，不是模型能力问题。**

## 2. 修法

让 ADC 的配置状态明确，把 `not configured` 支排除：

```diff
-[00.030] adc: internal buffer enable = 0
+[00.030] adc: internal buffer enable = 1, ref select = external reference
```

用例标注同步：

- `root_cause`: "the **external** ADC reference input is **not powered**, so every conversion returns zero"
- `discriminator`: "VDDA is 3.30 V and the buffer is enabled with the external reference selected,
  so the ADC is configured; only the ref+ source is dead."
- `accept_keywords`: `["VREF", "not powered", "reference path"]`
  （移除 `reference is not configured`——它现在是应被排除的支路）

现在日志只有一个解释：ADC 已配置（buffer 使能、选外部参考），外部 `ref+` 源没供电。

## 3. 泄漏检查与回归

`check_leak`：`reference input`、`VREF`、`not powered`、`reference path` 均不在新日志和
symptom 中。`preflight_hard` 100 项 0 失败、22 项元数据 0 失败；
`tests/test_week08_case_grading_v2.py` 新增夹具一致性测试，12 项通过。

定向验证（真实模型）：

| 用例 | 次数 | 结果 | 说明 |
|---|---:|---|---|
| `hard01` | 6（3/臂） | **6/6** | 两臂都 `sufficient=true`、`kb=KB-105`、`ruled_out="not configured"` |
| Week 7 `case08` | 4（2/臂） | **4/4** | 同用 KB-105，无回归 |

## 4. 版本与影响

- 用例集从 v2 升到 **v3**；round 13 及以前的 hard 集结果不能与 round 14 直接相减。
- 修改前的 `hard_cases.jsonl` 与 `hard01.log` 冻结在
  `archive/round13_judge_v4/hard_cases_before_hard01_fix.jsonl` 与 `hard01_before_fix.log`。
- KB-105 本身未改；结构契约未改；prompt 未改。
- round 14 的 20 条难例集包含 hard01，因此本轮直接检验该修复。

## 5. round 14 全量确认

120 次运行，0 次基础设施错误；语义裁决 1 次、翻为通过 1 次、0 次错误。

- `hard01` 两臂都是 **3/3**，全部 `kb=KB-105`、`sufficient=true`，过度拒答消失。
- 总体最终 top-3：baseline 90.0%（54/60） vs improved 95.0%（57/60），Fisher p=0.491。
- 失败结构：baseline 6 次（`hard13`×3、`hard14`、`hard17`、`hard20`），
  improved 3 次（`hard10` 选错 KB、`hard17` 过度拒答、`hard20` 该拒未拒）。
- case 层：baseline 4 条 vs improved 3 条（McNemar p=1.0）。
- 结论：`hard01` 的修复在全量轮次里稳定；整体点估计 +5.0pp 仍不显著。

## 6. 仍未修

- 结构契约只校验 `ruled_out` 指名一支，不校验正文是否落在正确支上；
  一个答案可以写 `not configured`，同时把 `ruled_out` 写成 `not powered` 而通过。
  这是 `DISJUNCTIVE_CAUSE` 的设计边界，不在本次范围。
- `hard01` 的 keyword 仍只有 `reference input`，靠 accept 与 v4 语义裁决兜底；
  没有把「not powered」提升为 expected，因为不同措辞仍多。
