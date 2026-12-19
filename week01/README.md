# Week 01：Python + API + CLI 聊天机器人

**目标**：从命令行调用 LLM，处理超时/鉴权/限流，不崩溃。

## 交付物

- chat.py：支持单轮/多轮对话
- 10 条测试：正常、空输入、超长、401、429、超时
- README：如何配置 key、如何运行

## 验收标准

- [ ] 10/10 测试通过
- [ ] 没有明文 key
- [ ] 错误信息能指导下一步
- [ ] 能说清 401/429/超时分别怎么处理

## 参考实现（建议先自己写一遍，再看）

- `chat.py`：单轮 + 交互多轮、历史裁剪、401/429/超时错误映射、JSONL 调用日志
- `tests/test_week01_chat.py`：11 条离线测试，不联网
- 依赖：`.env` 里的 `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`

```bash
# 单轮
python week01/chat.py "用一句话解释什么是 Agent"

# 交互多轮
python week01/chat.py --interactive

# 跑本周测试
pytest tests/test_week01_chat.py
```

交互模式命令：`/exit`、`/reset`、`/history`。

> 参考实现故意保持简单：没有工具调用、没有 RAG。Week 2–4 再逐步加上。

## 工作区

本周代码放在 `week01/`。公共代码放 `shared/`。

详细任务与常见坑见 `../docs/PLAN.md` 的 Week 1。

> 先写测试/评测，再写实现；每周日更新 `../docs/LOG.md`。
