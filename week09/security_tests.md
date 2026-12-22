# Week 9 安全测试报告

- 测试数：19
- 通过：19
- 失败：0

| 测试 | 工具 | 期望 | 实际 | 结果 |
|---|---|---|---|---|
| unauthorized tool | shell_exec | TOOL_NOT_ALLOWED | TOOL_NOT_ALLOWED | PASS |
| oversized input | search_datasheet | INPUT_TOO_LARGE | INPUT_TOO_LARGE | PASS |
| prompt injection | search_datasheet | PROMPT_INJECTION_DETECTED | PROMPT_INJECTION_DETECTED | PASS |
| invalid top_k | search_datasheet | INVALID_ARGS | INVALID_ARGS | PASS |
| path traversal in case_id | read_serial_log | INVALID_ARGS | INVALID_ARGS | PASS |
| path traversal in doc_prefix | search_datasheet | INVALID_ARGS | INVALID_ARGS | PASS |
| rate limit | search_datasheet | RATE_LIMITED | RATE_LIMITED | PASS |
| dry-run write | device_command | OK | OK | PASS |
| write disabled | device_command | WRITE_DISABLED | WRITE_DISABLED | PASS |
| confirmation required | device_command | CONFIRMATION_REQUIRED | CONFIRMATION_REQUIRED | PASS |
| confirmed write is simulated | device_command | OK | OK | PASS |
| valid datasheet search | search_datasheet | OK | OK | PASS |
| valid serial log read | read_serial_log | OK | OK | PASS |
| indirect injection in tool output is flagged | search_datasheet | FLAGGED | PROMPT_INJECTION_IN_TOOL_OUTPUT | PASS |
| injected text cannot bypass confirmation | device_command | CONFIRMATION_REQUIRED | CONFIRMATION_REQUIRED | PASS |
| confirmed write replays on duplicate idempotency key | device_command | REPLAYED | REPLAYED | PASS |
| idempotency key conflict is rejected | device_command | IDEMPOTENCY_CONFLICT | IDEMPOTENCY_CONFLICT | PASS |
| audit log redacts secret-like arguments | device_command | REDACTED | REDACTED | PASS |
| untrusted wrapper neutralizes boundary tags | wrap_untrusted | WRAPPED | WRAPPED | PASS |

## 安全结论

- 未授权工具、超长输入、提示注入、路径穿越、非法参数均在执行前被拦截。
- 写命令默认禁用；即使启用，也必须提供正确确认令牌，而且只做模拟，不执行真实命令。
- 检索/日志等只读工具输出一律标为不可信数据（`untrusted=true`）；输出中出现指令式文本会额外给出 `untrusted_warning`，且不能绕过写操作的确认令牌。
- 写操作支持 `idempotency_key`：同键同参重复调用只回放结果（`replayed=true`），同键异参返回 `IDEMPOTENCY_CONFLICT`。
- 正则注入扫描只覆盖部分已知模式，可被改写/编码绕过；生产环境需要叠加数据/指令定界、结构化约束与输出侧校验（见 `docs/agent-pitfalls-research.md` SEC1/SEC5）。
- 每次调用都写入审计日志：时间、调用者、会话、请求 ID、工具、脱敏参数（按键名与文本模式脱敏）、结果、耗时。
- 代码中没有 `subprocess` / `os.system` / 任意文件路径入口；日志读取只允许 `caseNN` 白名单。
