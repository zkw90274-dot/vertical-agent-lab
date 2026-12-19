# Week 9 安全测试报告

- 测试数：13
- 通过：13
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

## 安全结论

- 未授权工具、超长输入、提示注入、路径穿越、非法参数均在执行前被拦截。
- 写命令默认禁用；即使启用，也必须提供正确确认令牌，而且只做模拟，不执行真实命令。
- 每次调用都写入审计日志：时间、调用者、会话、请求 ID、工具、参数、结果、耗时。
- 代码中没有 `subprocess` / `os.system` / 任意文件路径入口；日志读取只允许 `caseNN` 白名单。
