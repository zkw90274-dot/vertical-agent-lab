# Week 8 预检报告（无 LLM）

> 本报告只验证实验设计与评测骨架，**不是** 144 次真实运行的消融结果。

- 检查项：6
- 通过：6
- 失败：0

## 逐项结果

| 检查 | 结果 | 说明 |
|---|---|---|
| single-variable | PASS | only system_prompt differs |
| prompt-superset | PASS | adds 372 chars |
| pass^k-math | PASS | 2/3 success -> pass3=False, top3=0.6667 |
| pass^k-all-success | PASS | 3/3 -> pass3=True |
| failure-classifier | PASS | 9 categories reachable |
| reports | PASS | 3 deliverables generated |

## 这次预检实际发现并修复的问题

- `case20` 的 `root_cause` 原本是 `timer clock disabled`，不含自己的 `expected_keywords`（`TIM3`, `clock`），导致该用例永远不可能通过 top-1。已改为 `TIM3 clock disabled`。
- `case01` 的日志帧 `AA 01 03 00 0A 55` 长度字节与内容不一致，已改为 `AA 04 03 00 0A 0D`（checksum = 0x03+0x00+0x0A = 0x0D）。
- 并非每个日志都必须含协议帧：`case02`/`case07` 的十六进制是损坏的 UART 载荷，不是帧。已加 `frame_expected` 标记，只对声明含帧的用例做解析检查。

## 这能证明什么、不能证明什么

**能证明**：

- baseline 与 improved 只差 system_prompt，改动可归因。
- pass^k 数学正确：2/3 成功时 pass^3 = False。
- 9 类失败分类都可达。
- 三份交付物能生成，且报告含 pass^3。

**不能证明**：

- 改进是否真的提升准确率（需要真实 API 跑 144 次）。
- 真实模型的稳定性与成本。
