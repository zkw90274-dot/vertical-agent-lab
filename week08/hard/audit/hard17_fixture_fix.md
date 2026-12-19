# hard17 过度拒答修复记录（2026-12-14）

## 1. 问题

`hard17` 在 improved 臂上反复过度拒答（`sufficient=false`、无 `kb_id`），
而 baseline 臂几乎从不拒答。round 15 trial 3 的拒答正文（完整探针复现）说：

> "Two independent, unexplained anomalies ... (1) PB6 and PB7 are configured as plain
> inputs with AFR = 0 ... no alternate-function mapping to i2c1 ... (2) **SCL reads
> 0.00 V while SDA reads 3.29 V**: with the pins merely in input mode and pull-ups
> present, both lines should idle high like SDA, so something on the board appears
> to be holding SCL low (missing/faulty SCL pull-up, SCL shorted or mis-routed ...).
> Either fault alone explains 'start condition never completes' ... the 6-line log
> holds no measurement that separates them ... Not conclusive."

这不是模型乱拒：**日志里确实同时存在两个独立故障的证据**。

## 2. 物理核对【事实】

| 日志行 | 含义 |
|---|---|
| `SCL line reads 0.00 V, SDA reads 3.29 V` | SDA 被上拉为高，SCL 被外部拉低 |
| `PB6 mode = input, AFR = 0` | MCU 侧没有把引脚交给 I2C 外设 |
| `i2c1: start condition never completes` | 总线没有产生起始条件 |

- 若 PB6/PB7 只是普通输入且板上有上拉，**两条线都应空闲为高**（SDA 已经是 3.29 V）。
- SCL 单独读到 0.00 V，只能由**第二个板级故障**解释：上拉缺失、短路或新 pinout 接错。
- 标注的 `root_cause` 只说「引脚没有复用为 alternate function」，`discriminator` 也把
  「SCL stuck at 0 V」当作证据；但 0 V 本身支持 KB-103 的 wiring 支路。
- 结构契约规定：解释里若说「两个原因无法区分」，必须 `sufficient=false`。
  模型按契约拒答是**正确行为**；错的是夹具同时给了两个故障。

这与 hard01 的失败同类：不是 prompt 触发过度拒答，而是夹具与 gold 不一致。

## 3. 修法

改一行日志，让两条线都在上拉作用下空闲为高，并写明 I2C 引脚映射：

```diff
-[00.020] i2c1: SCL line reads 0.00 V, SDA reads 3.29 V
+[00.020] i2c1: SCL (PB6) reads 3.29 V, SDA (PB7) reads 3.29 V
```

用例标注同步：

```diff
-"discriminator": "SCL is stuck at 0 V with PB6 in input mode and AFR = 0; an address
-                  or wiring fault would not leave the pin un-muxed."
+"discriminator": "SCL and SDA both idle high on the pull-ups while PB6/PB7 are plain
+                  GPIO inputs with AFR = 0; an address or wiring fault would not
+                  leave the pins un-muxed."
```

`root_cause`、`expected_kb`、判分词不变。现在唯一可见的异常是
`PB6/PB7 mode = input, AFR = 0`，gold 与日志一一对应；KB-103 的 wiring/address
支路没有任何正面证据。

## 4. 泄漏检查与回归

- 期望词 `alternate function`、接受词 `AF0` / `alternate-function` 均不在新日志和 symptom 中。
- `week07/preflight.py` → 0 failed。
- `week08/preflight_hard.py` → 100 checks / 0 failed；22 meta / 0 failed。
- `python -m pytest -q` → **319 passed, 1 skipped**（新增
  `test_hard17_log_leaves_the_missing_mux_as_the_only_fault`）。

## 5. 定向验证（修复后，真实模型）

| 配置 | 次数 | 结果 | 说明 |
|---|---:|---|---|
| baseline | 3 | **3/3** | `sufficient=true`、`kb_id=KB-111` |
| improved | 6 | **6/6** | `sufficient=true`、`kb_id=KB-111` |

合计 **9/9**；0 次拒答、0 次错误 KB。修复前同一 improved prompt 的探针是 2/6 拒答
（另 1/6 选 KB-103），拒答正文都明确以 `SCL = 0.00 V` 作为第二个独立故障。

## 6. round 16 复核（修复后全量）

| 指标 | baseline | improved |
|---|---|---|
| 最终 top-3 | 93.3%（56/60） | 93.3%（56/60） |
| 机械 top-3 | 90.0%（54/60） | 93.3%（56/60） |
| `hard17` | **3/3（KB-111）** | **3/3（KB-111）** |
| 应拒答失败 | 4/18 | 4/18 |
| 可诊断失败 | **0/42** | **0/42** |

Fisher p=1.0（最终）、0.743（机械）；case 层两臂失败集合相同（`hard13`/`hard14`），
McNemar p=1.0；0 次基础设施错误。

**`hard17` 的过度拒答消失，且两臂都是 3/3；但净 top-3 打平。**
两臂剩余失败全部落在拒答边界，42 次可诊断试验两臂 0 失败。
这证明夹具修复解决了 hard17 的局部问题，但没有、也不能改变
「treatment 只转移拒答错误」的整体结论。

## 7. 版本与影响

- 用例集从 v3 升到 **v4**；round 15 及以前的 hard 集结果不能与 round 16 直接相减。
- 修改前的 `hard17.log` 与用例集冻结在
  `../archive/round15_kb102_scope/hard17_before_fix.log`、
  `hard_cases_before_hard17_fix.jsonl`。
- 影响面：只有 `hard17` 使用 `hard17.log`；`case05` 等其它用例不受影响。
- 残余风险：日志仍要求模型知道「PB6/PB7 是 I2C1 引脚」；新行已用括号写明，
  不再依赖隐含假设。
