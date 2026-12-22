# Week 09：MCP + 安全护栏

**目标**：把工具通过 MCP 暴露，并加上硬护栏。

## 交付物

- mcp_server/：包装 Datasheet 检索或日志读取
- security_tests.md：19 条注入/越权/间接注入/幂等测试
- audit.log 样例

## 验收标准

- [ ] 19/19 安全测试通过
- [ ] 不能任意读文件/执行命令
- [ ] dry-run 生效
- [ ] 审计日志可追溯

## 参考实现（建议先自己写一遍，再看）

- `guardrails.py`：工具白名单、参数校验、提示注入检测、速率限制、审计日志（按键名 + 文本模式脱敏）、dry-run、只读输出标记 `untrusted` 与 `untrusted_warning`、`wrap_untrusted` 定界、写操作 `idempotency_key` 回放/冲突检测
- `mcp_server/server.py`：FastMCP 包装三个工具（Datasheet 检索、日志读取、模拟设备命令），所有调用都经过 guardrails
- `mcp_server/tool_snapshot.py` + `tools_snapshot.json`：用 AST 提取工具名/描述/参数 schema 并做 sha256 快照，检测工具元数据漂移（tool poisoning / rug pull 防护，`python week09/mcp_server/tool_snapshot.py` 校验，`--write` 复核后更新）
- `mcp_server/README.md`：MCP Host 配置示例
- `security_tests.py`：19 条安全检查，生成 `security_tests.md` 和 `audit.log`
- `requirements-mcp.txt`：MCP SDK 依赖
- `tests/test_week09_guardrails.py`：20 条离线测试，不联网；`tests/test_week09_mcp_tools_snapshot.py`：3 条工具快照测试

```bash
# 1) 安全测试（不需要 API key）
python week09/security_tests.py

# 2) 安装 MCP SDK 并启动服务
pip install -r requirements-mcp.txt
python week05/ingest.py          # 首次运行，生成 Datasheet 索引
python week09/mcp_server/server.py
```

输出：

- `week09/security_tests.md`：19/19 安全测试结果
- `week09/audit.log`：审计日志样例

### 关键设计

- **白名单**：只允许 `search_datasheet` / `read_serial_log` / `device_command`；其他工具一律 `TOOL_NOT_ALLOWED`。
- **路径安全**：`case_id` 只允许 `caseNN`；`doc_prefix` 只允许字母/数字/`_`/`-`；没有任意文件路径入口。
- **提示注入（参数侧）**：对参数做模式扫描，命中返回 `PROMPT_INJECTION_DETECTED`；正则可被改写/编码绕过，属于分层防线的一层，不是全部。
- **不可信数据边界（输出侧）**：只读工具结果一律标 `untrusted=true`；结果中出现指令式文本时加 `untrusted_warning`（`PROMPT_INJECTION_IN_TOOL_OUTPUT`）；`wrap_untrusted(source, text)` 提供不可信数据定界并中和边界标签；注入文本不能绕过写确认令牌。
- **速率限制**：默认 60 次/分钟/调用者/工具；超限返回 `RATE_LIMITED`。
- **写操作**：`device_command` 默认 `dry_run=true`；`dry_run=false` 需要 `allow_write` + 正确 `confirm_token`，而且只做模拟，`executed=false`；支持 `idempotency_key`（同键同参回放 `replayed=true`，同键异参 `IDEMPOTENCY_CONFLICT`）。
- **审计**：每次调用记录时间、request_id、session_id、caller、tool、脱敏 args（按键名与文本模式）、ok、error_code、replayed、duration_ms。
- **工具元数据完整性**：`mcp_server/tools_snapshot.json` 固定工具名/描述/参数 sha256；描述或 schema 变动会被测试拦下，需人工复核后 `--write`。
- **无命令执行**：代码中没有 `subprocess` / `os.system`；`device_command` 只返回模拟结果。

> MCP 服务默认 stdio；在 MCP Host 中配置 `command: python, args: [week09/mcp_server/server.py]`。
> `device_command` 不会控制真实设备；生产环境必须在 guardrail 之外再加硬件急停/联锁。

## 工作区

本周代码放在 `week09/`。公共代码放 `shared/`。

详细任务与常见坑见 `../docs/PLAN.md` 的 Week 9。

> 先写测试/评测，再写实现；每周日更新 `../docs/LOG.md`。
