# 判分 v3：hard03 / hard11 等价短语（2026-12-14）

## 1. 触发证据

round 9 的 improved 臂有 5 次失败，其中 2 次是字面判分误杀（原文见
`archive/round9_kb107_wrp/trials.csv`）：

| 用例 | 答案原文 | 用例词表 | 为什么判 0 |
|---|---|---|---|
| `hard03` | “the alternate-function register still 0” | expected `alternate function`；accept `AF0`、`GPIO output` | 连字符写法不匹配空格写法 |
| `hard11` | “Checksum scope mismatch” | expected `frame` + `check coverage`；accept `byte order`、`checksum coverage` | `checksum scope` 与 `check coverage` 不同 |

两次的 KB 都选对了（KB-111 / KB-101），根因也正确；失败只来自词表形态。

## 2. 改动

只加 `accept_keywords`，不改 `expected_keywords`：

| 用例 | 原 accept | 新 accept |
|---|---|---|
| `hard03` | `["AF0", "GPIO output"]` | `["AF0", "GPIO output", "alternate-function"]` |
| `hard11` | `["byte order", "checksum coverage"]` | `["byte order", "checksum coverage", "checksum scope"]` |

泄漏检查：`alternate-function` 与 `checksum scope` 都不在对应日志和 symptom 中。
负向对照：`hard03` 的 “timer clock is disabled” 与 `hard11` 的 “payload bytes are corrupted”
仍判 0。回归测试在 `tests/test_week08_case_grading_v2.py`。

## 3. 对 round 9 的回看（仅作参考，不作为主结果）

若把 v3 词表直接回放到 round 9 的 120 条试验，improved 从 55/60 变成 **57/60（95.0%）**，
baseline 不变 53/60（88.3%），Fisher p 从 0.762 变为 0.322。**这是事后口径**，
不能替代新一轮；round 10 才是 v3 的主结果。

## 4. round 10 确认

120 次运行，0 次基础设施错误。`hard03` 与 `hard11` 两臂都是 **3/3**，v3 词表在全量轮次里生效。
总体：baseline 93.3%（56/60） vs improved 93.3%（56/60），Fisher p=1.0。
失败结构仍是错误转移：baseline 4 次全在应拒答，improved 4 次全在可诊断
（`hard01`×2、`hard08`、`hard17`），case 层 2 条修好、3 条弄坏（McNemar p=1.0）。

## 5. 风险声明

- 这是本项目第三次在看到结果后调整判分词（hard18 `erase`、v2 的 7 条、本次 2 条）。
  每一次都只加等价短语、都做泄漏检查与负向对照，但**仍然属于研究者自由度**。
- v3 与 v2、v1 的绝对准确率不可直接相减；报告必须并列版本。
- 如果下一轮再出现新的等价表述，应先判断是否属于同一类形态问题，再决定是否升 v4；
  不能把「每次失败就加词」变成流程。
