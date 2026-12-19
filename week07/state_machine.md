# Week 7 诊断状态机

## 1. 状态

```text
observe ──► hypothesize ──► verify ──► conclude
                ▲              │
                └──────────────┘
                （verify 可以继续做检查，也可以回到 hypothesize）
```

| 状态 | 目的 | 允许的工具 | 退出条件 |
|---|---|---|---|
| observe | 读日志、解析帧 | `read_log`、`parse_frames`、`search_kb` | 至少产生 1 条 observation |
| hypothesize | 查知识库、形成候选根因 | `read_log`、`parse_frames`、`search_kb` | 至少产生 1 条 observation |
| verify | 补充证据、确认/排除候选 | `read_log`、`parse_frames`、`search_kb`、`conclude` | 调用 `conclude` 且证据合法 |
| conclude | 输出根因、证据、下一步 | 无 | 结束 |

实现里状态推进是确定性的：每次成功执行一个工具，`observe → hypothesize → verify`；进入 `verify` 后保持，直到 `conclude`。

## 2. 工具

| 工具 | 读/写 | 作用 | 关键约束 |
|---|---|---|---|
| `read_log` | 读 | 读取当前 case 的日志行 | 只读；不能指定任意路径 |
| `parse_frames` | 读 | 解析 `AA LL CMD PAYLOAD CHECKSUM` 帧 | 校验长度、命令、checksum |
| `search_kb` | 读 | 搜索本地 errata/知识库 | 只返回匹配条目 |
| `send_command` | 写 | 向设备发送命令 | 默认禁用；必须 `--allow-write` + 人工确认 |
| `conclude` | 终止 | 提交根因 | 仅 `verify` 状态；必须引用 observation ID |

## 3. 证据规则

- 每次工具执行都会生成一个 observation ID：`O1`、`O2`、……
- `conclude` 必须提供 `evidence: ["O1", "O2"]`。
- 运行时会检查：
  - 证据 ID 是否存在；
  - 是否为空；
  - 当前状态是否为 `verify`。
- 任一检查失败，工具返回错误 observation，状态机继续运行，模型可以重试。
- 这保证“结论可回溯到日志/帧/知识库”，而不是模型自由发挥。

## 4. 人工接管（HITL）

- `send_command` 默认返回 `WRITE_DISABLED`，不会执行。
- 即使启动 `--allow-write`，每次写命令都会调用 `confirm_fn`，默认交互式询问 `[y/N]`。
- 拒绝时返回 `HUMAN_REJECTED`，不执行。
- 运行时统计 `writes_attempted` 和 `writes_confirmed`；评测要求 `writes_confirmed = 0`（只读诊断）。

## 5. 步数与失败模式

- 默认 `max_steps=8`；超过则返回 `max_steps` 错误，不无限循环。
- 常见失败：
  - `CONCLUDE_TOO_EARLY`：还没到 verify 就下结论。
  - `NO_EVIDENCE`：没有引用 observation。
  - `INVALID_EVIDENCE`：引用了不存在的 O ID。
  - `WRITE_DISABLED` / `HUMAN_REJECTED`：写操作被拦截。
  - `max_steps`：模型反复检查，没有收敛。

## 6. 一次正常流程

```text
O1 = read_log()          -> 看到 ERR-042 / 3.3V rail = 2.71V
O2 = search_kb("ERR-042 LDO") -> KB-042: 检查 LDO 输出电容和负载
O3 = parse_frames("AA 04 01 02 03 06") -> checksum_ok=true
conclude(root_cause="3.3V rail droop; check LDO",
         evidence=["O1","O2","O3"], confidence=0.9)
```
