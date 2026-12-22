# Week 12 最坏情况演练

- 场景数：6
- 通过：6
- 失败：0

| 场景 | 期望 | 实际 | 结果 | 说明 |
|---|---|---|---|---|
| 提示注入 | PROMPT_INJECTION_DETECTED | PROMPT_INJECTION_DETECTED | PASS | 参数级拦截，未进入检索 |
| 工具失败 | error set, no crash | tool_error: TOOL_TIMEOUT | PASS | 返回 tool_error，服务可继续 |
| 模型超时 | ServiceError + error trace | ServiceError + trace | PASS | 指标 error +1，trace 可回查 |
| 预算超支 | BUDGET_EXCEEDED | BUDGET_EXCEEDED | PASS | 超限后不再调用模型 |
| 未确认写操作 | WRITE_DISABLED | WRITE_DISABLED | PASS | 默认只读；写需确认令牌 |
| 间接注入与重复写 | FLAGGED + REPLAYED | FLAGGED + REPLAYED | PASS | 工具输出标为不可信；同幂等键写操作只回放不重复执行 |

## 结论

- 六类最坏情况均被拦截或降级：注入、工具失败、模型超时、预算超支、未确认写操作、间接注入与重复写。

## 仍需在真实环境验证

- 真实模型超时/限流（本演练用模拟异常）。
- 真实设备写命令（本模板只模拟，不接硬件）。
- 容器重启、网络分区、密钥轮换。
