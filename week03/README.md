# Week 03：工具调用 + ReAct 循环

**目标**：让模型自己决定调哪个工具，并记录每一步。

## 交付物

- agent.py + tools.py
- 3 个工具：计算器、时间、文件搜索
- trace.jsonl：step/tool/args/result/latency
- 20 条测试

## 验收标准

- [ ] 20/20 测试通过
- [ ] 没有无限循环
- [ ] 工具错误能被模型看到并处理
- [ ] 任意运行可用 trace 回放

## 参考实现（建议先自己写一遍，再看）

- `agent.py`：ReAct 风格循环、最大步数限制、工具错误回填、JSONL 轨迹
- `tools.py`：`calculator` / `current_time` / `search_files`，每个工具都有名称、描述、参数 schema、返回结构和稳定错误码
- `tests/test_week03_agent.py`：20 条离线测试，不联网
- `trace_sample.jsonl`：一次合成运行示例，展示 `llm_call` / `tool_call` / `tool_result` / `final` 的字段
- 文件搜索默认限定在 `data/raw/` 沙箱，禁止 `../` 越界

```bash
# 计算
python week03/agent.py "2+2 等于多少？"

# 本地文件搜索（先在 data/raw/ 放一个 txt/md/log）
python week03/agent.py "查一下本地资料里有没有 TPS54331"

# 交互模式
python week03/agent.py --interactive

# 自定义最大步数 / 关闭 trace
python week03/agent.py --max-steps 4 --no-trace "..."

# 跑本周测试
pytest tests/test_week03_agent.py
```

> 参考实现假设服务端支持 OpenAI-compatible `tools` / `tool_calls`。如果服务端不支持工具调用，需要换模型或改用其他协议。

> 参考实现故意保持简单：没有 RAG、没有多 Agent；Week 4 再加评测 harness。

## 工作区

本周代码放在 `week03/`。公共代码放 `shared/`。

详细任务与常见坑见 `../docs/PLAN.md` 的 Week 3。

> 先写测试/评测，再写实现；每周日更新 `../docs/LOG.md`。
