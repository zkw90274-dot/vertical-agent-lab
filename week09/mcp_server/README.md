# Week 9 MCP Server

把 Week 5 的 Datasheet 检索和 Week 7 的日志读取包装成 MCP 工具。所有调用都经过 `week09/guardrails.py`。

## 安装与运行

```bash
cd D:\Project\agent\cc\vertical-agent-lab-template
pip install -r requirements-mcp.txt
python week05/ingest.py          # 首次运行，生成 Datasheet 索引
python week09/mcp_server/server.py
```

服务默认使用 stdio transport。

已在 MCP SDK **2.2.0** 上验证 `initialize` / `tools/list` / `tools/call`（`search_datasheet`）。服务器同时兼容 MCP 1.x 的 `FastMCP` 和 2.x 的 `MCPServer`。

## MCP Host 配置示例

```json
{
  "mcpServers": {
    "vertical-agent-lab": {
      "command": "python",
      "args": ["week09/mcp_server/server.py"],
      "env": {
        "WEEK09_CALLER": "my-laptop"
      }
    }
  }
}
```

Windows 下如果 `python` 不在 PATH，把 `command` 换成虚拟环境里的 `python.exe` 绝对路径。

## 暴露的工具

| 工具 | 读/写 | 说明 |
|---|---|---|
| `search_datasheet` | 读 | 检索本地 Datasheet；`top_k` 1–10；`doc_prefix` 只允许字母/数字/`_`/`-` |
| `read_serial_log` | 读 | 只读 `caseNN` 白名单日志；`limit` 1–100 |
| `device_command` | 模拟写 | 默认 `dry_run=true`；`dry_run=false` 需要 `WEEK09_ALLOW_WRITE=1` 且 `confirm_token` 匹配 |

> `device_command` **不会执行真实命令**，只返回 `executed=false, simulated=true`。生产环境如果要接真实设备，必须在 guardrail 层之外再加硬件急停/联锁，不能只靠 MCP 参数。

## 环境变量

| 变量 | 作用 |
|---|---|
| `WEEK09_CALLER` | 写入审计日志的调用者标识 |
| `WEEK09_ALLOW_WRITE` | 设为 `1` 时才允许 `dry_run=false` |
| `WEEK09_CONFIRM_TOKEN` | 写命令确认令牌；不要提交到 Git |

当前 `Policy()` 默认 `allow_write=False`；如需演示写路径，在代码里显式构造 `Policy(allow_write=True, confirm_token=...)`，不要用默认值放开。

## 审计与安全测试

```bash
python week09/security_tests.py
```

输出：

- `week09/security_tests.md`
- `week09/audit.log`

审计日志字段：时间、request_id、session_id、caller、tool、args（敏感字段脱敏）、ok、error_code、duration_ms。

## 工具描述快照（防工具元数据漂移）

工具描述是模型可见指令，也是供应链攻击面（tool poisoning / rug pull）。仓库用 `tools_snapshot.json` 固定工具名、描述、参数 schema 与返回注解的 sha256：

```bash
python week09/mcp_server/tool_snapshot.py          # 校验；有漂移返回非 0
python week09/mcp_server/tool_snapshot.py --write  # 人工复核改动后更新快照
```

`tests/test_week09_mcp_tools_snapshot.py` 会在描述或参数被改动时失败；改工具后请先审阅 diff 再 `--write`，不要无脑刷新快照。快照只覆盖 `server.py` 的 AST 元数据，不替代依赖审计与最小权限。
