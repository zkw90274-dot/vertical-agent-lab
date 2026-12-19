# KB-107 / hard06 修复记录（2026-12-14）

## 1. 问题

`hard06` 的标注根因是 **sector 7 被 WRP 写保护，erase 根本没开始**；日志给出
`WRP = 0x00000080`、`CR PER = 1`、`SR BSY = 1 for 12 s`。

但 KB-107 的 cause 只有两支：

```text
Flash erase times out, or the erase runs longer than the watchdog timeout
```

两支都不覆盖「写保护」。round 8 的六次 hard06 试验全部靠同一个缝隙通过：

- 选 `kb_id=KB-107`（flash erase 桶）；
- `ruled_out="the erase runs longer than the watchdog timeout"`（排掉看门狗支路）；
- 正文写 WRP 写保护。

结构契约只要求 `ruled_out` 指名一支，不要求正文落在 KB cause 的某一支上，所以判分通过，
但知识库条目与正确答案并不一致。这是覆盖缺口，不是模型能力问题。

## 2. 修法

只改 KB-107 一条（共享 KB，两臂同时生效）：

```diff
-"cause": "Flash erase times out, or the erase runs longer than the watchdog timeout",
-"fix": "Check clock, unlock sequence, and sector protection; feed the watchdog during long erases"
+"cause": "Flash erase times out, or the target sector is write-protected, or the erase runs longer than the watchdog timeout",
+"fix": "Check clock, unlock sequence, and sector protection (WRP); feed the watchdog during long erases"
```

- 保留析取结构，`_cause_branches` 现在切出 3 支：
  `Flash erase times out` / `the target sector is write-protected` / `the erase runs longer than the watchdog timeout`。
- 每支都有独占词元：`times` / `sector, write, target, protected` / `runs, timeout, longer, watchdog`，
  `_branch_uniques` 全部非空，满足可满足性护栏。
- 旧答案的 `ruled_out` 仍然合法：`Flash erase times out` 命中第 1 支，
  `the erase runs longer than the watchdog timeout` 命中第 3 支。

## 3. 定向验证

同一模型、同一 prompt，两臂各跑：

| 用例 | 次数 | 结果 | KB | ruled_out |
|---|---:|---|---|---|
| hard06 | 6（3/臂） | **6/6** | KB-107 ×6 | 全部命中第 3 支（看门狗） |
| hard18 | 6（3/臂） | **6/6** | KB-107 ×6 | 第 1 支或第 2 支，均合法 |
| Week 7 case10 | 4（2/臂） | **4/4** | KB-107 ×4 | 第 2 支或第 3 支，均合法 |

共 16 次真实调用，0 次基础设施错误。`week08/preflight_hard.py` 100 项 0 失败、
22 项元数据 0 失败；`week07/preflight.py` 0 失败。

## 4. 影响范围与版本

- KB-107 被 `hard06`、`hard18`、Week 7 `case10` 共用；三者在定向验证中都没有回归。
- 修改前的 KB 已冻结在 `archive/round8_kb_before_hard06_fix/knowledge.jsonl`。
- round 8 的产物在 `archive/round8_v2/`；round 9 起 KB 为 v3，**不能与 round 8 直接相减**。

## 5. 全量 round 9 确认

120 次运行，0 次基础设施错误：

- `hard06` 两臂 **3/3**，全部 `kb=KB-107`，`ruled_out` 全部命中第 3 支（看门狗）。
- `hard18` 两臂 **3/3**，`ruled_out` 命中第 1 支或第 2 支，均合法。
- 总体：baseline 88.3%（53/60），improved 91.7%（55/60），Fisher p=0.762。
- 失败结构：baseline 7 次全在应拒答用例；improved 5 次全在可诊断用例。
  case 层修好 5 条拒答、弄坏 4 条可诊断（McNemar p=1.0）——**错误转移，不是净改进**。
- 结论：KB-107 v3 没有引入回归；hard06 的修复在全量轮次里稳定。

## 6. 仍未修

- **Week 7 `case10` 的「flash 控制器时钟过低」仍不是 KB-107 的独立支路**。它现在靠
  「选 KB-107 + 排掉写保护/看门狗支路」通过，和 hard06 修好前是同一类缝隙。
  要彻底修，应再加第 4 支（clock below datasheet minimum），但那会继续扩大 KB-107 的桶，
  且与本次「只修 hard06」的单变量原则冲突；留作下一轮候选。
- 结构契约仍只校验「`ruled_out` 指名一支」，不校验正文是否落在 KB 的某一支上。
  这是 `DISJUNCTIVE_CAUSE` 的设计边界，不在本次修复范围。
