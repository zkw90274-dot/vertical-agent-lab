# Week 02：结构化输出 + 成本意识

**目标**：让模型稳定返回 JSON，并能算清一次调用多少钱。

## 交付物

- extract.py：字段抽取 + schema 校验
- classify.py：问题分类
- cost_log.csv：token/单价/成本
- 15 条测试

## 验收标准

- [ ] 20 个样本 JSON 解析成功率 ≥95%
- [ ] 非法 JSON 不会崩溃
- [ ] 每次调用有成本记录

## 参考实现（建议先自己写一遍，再看）

- `structured.py`：`extract_spec` / `classify_question`、JSON 解析、Pydantic 校验、失败重试一次、CSV 成本日志
- `tests/test_week02_structured.py`：15 条离线测试，不联网
- 成本日志默认写到 `logs/week02_costs.csv`

```bash
# 抽取器件参数
python week02/structured.py extract "TPS54331: 4.5-28V input, 3A output, SOIC-8"

# 分类问题
python week02/structured.py classify "我的板子上电后串口没有输出，怎么排查？"

# 从文件读取
python week02/structured.py extract --file sample.txt

# 如果服务端不支持 response_format，可关闭 JSON mode
python week02/structured.py extract "..." --no-json-mode

# 跑本周测试
pytest tests/test_week02_structured.py
```

> 参考实现故意保持简单：只做“文本 → 结构化 JSON”，没有 RAG、没有工具调用。Week 3 再加工具循环。

## 工作区

本周代码放在 `week02/`。公共代码放 `shared/`。

详细任务与常见坑见 `../docs/PLAN.md` 的 Week 2。

> 先写测试/评测，再写实现；每周日更新 `../docs/LOG.md`。
