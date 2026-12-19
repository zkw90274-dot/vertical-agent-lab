# KB-107 / case10 修复记录（2026-12-14）

## 1. 问题

Week 7 `case10` 的标注根因是 **flash 控制器 AHB 时钟 8 MHz，低于 datasheet 要求的 24 MHz**；
日志明写 `AHB bus = 8 MHz, datasheet requires >= 24 MHz`。

但 KB-107 在上一轮（hard06 修复）后只有三支：

```text
Flash erase times out, or the target sector is write-protected,
or the erase runs longer than the watchdog timeout
```

三支都不覆盖「时钟过低」。case10 仍然靠「选 KB-107 + `ruled_out` 排掉写保护/看门狗支路」通过，
和 hard06 修好前是同一类覆盖缺口。

## 2. 修法

只改 KB-107 一条（共享 KB，两臂同时生效）：

```diff
-"cause": "Flash erase times out, or the target sector is write-protected, or the erase runs longer than the watchdog timeout"
+"cause": "Flash erase times out, or the target sector is write-protected, or the flash controller clock is below the datasheet minimum, or the erase runs longer than the watchdog timeout"
```

- `_cause_branches` 现在切出 4 支：
  `Flash erase times out` / `the target sector is write-protected` /
  `the flash controller clock is below the datasheet minimum` / `the erase runs longer than the watchdog timeout`。
- 每支独占词元：`times` / `sector, write, target, protected` /
  `controller, clock, below, datasheet, minimum` / `runs, timeout, longer, watchdog`。
- 旧的 `ruled_out` 写法仍合法；hard06 的答案现在可以直接排掉时钟支路。

## 3. 定向验证

| 用例 | 次数 | 结果 | KB | ruled_out |
|---|---:|---|---|---|
| Week 7 case10 | 6（3/臂） | **6/6** | KB-107 ×6 | 写保护或看门狗支路 |
| hard06 | 6（3/臂） | **6/6** | KB-107 ×6 | 时钟支路 |
| hard18 | 6（3/臂） | **6/6** | KB-107 ×6 | 写保护或超时支路 |

共 18 次真实调用，0 次基础设施错误。`week08/preflight_hard.py` 100 项 0 失败、
22 项元数据 0 失败；`week07/preflight.py` 0 失败。

## 4. 影响范围与版本

- KB-107 被 `hard06`、`hard18`、Week 7 `case10` 共用；三者在定向验证中都没有回归。
- 修改前的 KB 已冻结在 `archive/round10_grader_v3/knowledge_before_case10_fix.jsonl`。
- round 11 起 KB 为 v4，**不能与 round 9/10 直接相减**。
- round 11 的 20 条难例集不含 case10；case10 的证据来自本报告的定向验证，
  不是 round 11 的全量结果。

## 5. round 11 确认

120 次运行，0 次基础设施错误：

- `hard06` 两臂 **3/3**、`hard18` 两臂 **3/3**，全部 `kb=KB-107`；KB-107 v4 没有回归。
- 总体：baseline 91.7%（55/60） vs improved 90.0%（54/60），Fisher p=1.0。
- 失败结构仍是转移：baseline 5 次失败里 4 次在应拒答，improved 6 次全在可诊断。
- 这是 round 8–11 连续第四轮没有净改进；`case10` 本身的证据仍来自第 3 节的定向验证。

## 6. 仍未修

- 结构契约仍只校验「`ruled_out` 指名一支」，不校验正文是否落在 KB 的某一支上，
  也不校验被指名的那支是否真的被日志排除。这是 `DISJUNCTIVE_CAUSE` 的设计边界。
- Week 7 的 `diagnosis_eval.md` / `pass_k.md` 是 KB v1 时代的历史产物；
  当前 KB 已到 v4，Week 7 数字不能视为可用当前 KB 原样复现。
