# Week 10：集成 + 成本/延迟优化

**目标**：把 MCP 接进 Agent，并用数据证明优化有效。

## 交付物

- integration.md（设计说明；真实运行后会被结果覆盖）
- cost_latency.csv：before/after（当前仅表头）
- experiment_meta.json（真实运行时与 CSV 同目录生成，供 `week12/eval_summary.py` 做资格判定）
- 预算/重试/步数上限

## 验收标准

- [ ] 成本或延迟降低 ≥20%，准确率不下降（真实运行后判定）
- [ ] 预算上限能拦住超支
- [ ] 能说清哪个优化贡献最大

> **当前状态（2026-12-19）**：Week 10 仍为 **pending**。实验设计与代码已修好，但未真实运行：
> 本机 `.env` 的输入/输出单价为 0、未配置 `WEEK10_SMALL_MODEL` / `WEEK10_LARGE_MODEL`。
> 在这些前置条件（U2）满足前，`python week10/experiment.py --dry-run` 会明确打印「实验不成立」及缺失项，
> 真实运行会被拒绝，`week12/eval_summary.py` 也会保持 pending（不会因 CSV 有数据行而假绿）。

## 参考实现（建议先自己写一遍，再看）

- `mcp_client.py`：最小 MCP stdio 客户端，`initialize` / `tools/list` / `tools/call`，带超时和 JSON 解析
- `pipeline.py`：把 MCP `search_datasheet` 接进 Datasheet QA；支持 retrieval cache、启发式模型路由、上下文压缩、预算/重试/步数上限；指标包含命中/未命中成本与工具延迟、均值/中位数 + bootstrap 95% CI
- `experiment.py`：单变量消融阶梯 + 冷/热重复轮次，生成 before/after 报告与 `experiment_meta.json`
- `questions.jsonl`：12 条可回答问题（10 条 simple + 2 条 complex，后者用于触发路由到大模型）
- `integration.md`：设计说明（运行 `experiment.py` 后会被真实结果覆盖）
- `cost_latency.csv`：表头占位（运行后被逐题结果覆盖）
- `preflight.py` + `preflight.md`：消融设计的离线预检（不调用模型）
- `tests/test_week10_integration.py`：25 条测试，覆盖单变量阶梯、冷/热缓存命中、路由切换、统计口径、dry-run 阻塞提示与实验拒绝运行（无 MCP SDK 时集成用例自动跳过）
- `tests/test_week10_preflight.py`：21 条测试
- `tests/test_week12_eval_summary_guard.py`：11 条防假绿守卫测试（tmp 目录，不改真实产物）

### 消融配置（单变量阶梯）

| 配置 | cache | 路由 | top-k | 上下文字符 | 预算 | 重试/步数上限 | 相对上一步只改 |
|---|---|---|---|---|---|---|---|
| baseline | 否 | 否 | 5 | 900 | 无 | 2/2 | — |
| cache | 是 | 否 | 5 | 900 | 无 | 2/2 | `use_cache` |
| cache+route | 是 | 是 | 5 | 900 | 无 | 2/2 | `route_small_model` |
| cache+route+context | 是 | 是 | 3 | 500 | 无 | 2/2 | `context_top_k` + `context_char_limit`（上下文压缩） |
| cache+route+context+budget-retry | 是 | 是 | 3 | 500 | $0.05 | 1/1 | `max_budget_usd` + 重试/步数收紧 |

- **缓存可命中**：每个配置按 `--repeats`（默认 2）重复跑全部问题：第 1 轮为 cold（未命中），第 2 轮命中检索缓存。报告分别给出命中率与命中/未命中的平均成本、工具延迟；baseline 与 cache 臂只差 `use_cache`。
- **路由可测**：问题集含 2 条会被 `is_simple_question` 判为 complex 的题（q11/q12），simple 走小模型、complex 走大模型；真实运行时 `experiment_meta.json` 记录 small/large 实际调用次数。
- **统计口径**：n 较小（默认 12 题 × 2 轮 = 24）时 P95 退化为最大值，不再作为结论；报告用均值/中位数 + 固定种子的 bootstrap 95% CI，并按观测变异计算「检出 20% 均值下降每组约需 n」；P95 仅保留为参考字段。

```bash
# 先确保 MCP SDK 与 Week 5 索引就绪
pip install -r requirements-mcp.txt
python week05/ingest.py

# 只检查配置、单价、双模型、问题分布和缓存前提，不调用模型、不写产物
python week10/experiment.py --dry-run

# 离线预检（不调用模型）
python week10/preflight.py

# 正式实验：12 题 × 5 配置 × 2 轮 = 120 次 pipeline 运行（会调用模型并产生费用）
python week10/experiment.py
```

### 真实运行前置条件（U2）

1. `.env` 中配置真实的 `LLM_INPUT_PRICE_PER_1M` 与 `LLM_OUTPUT_PRICE_PER_1M`（均 >0；不要用假价格凑非零）。
2. 配置**两个不同**的模型，通过参数或环境变量：
   ```bash
   python week10/experiment.py --small-model YOUR_SMALL_MODEL --large-model YOUR_LARGE_MODEL
   # 或
   set WEEK10_SMALL_MODEL=YOUR_SMALL_MODEL
   set WEEK10_LARGE_MODEL=YOUR_LARGE_MODEL
   ```
   `.env.example` 已给出 `WEEK10_SMALL_MODEL` / `WEEK10_LARGE_MODEL` 占位；占位值（含 `YOUR_`）按未配置处理。未配置时两者回退到 `settings.model`，路由实验不成立。
3. 保持默认 `--repeats 2`，并保证所选问题同时包含 simple 与 complex（默认 12 题满足；用 `--limit` 截断后若缺少某一类，`--dry-run` 会报告路由不可测并拒绝真实运行）。
4. 首次试跑可把 `--report` / `--csv` 指向临时目录（`experiment_meta.json` 默认与 CSV 同目录），避免覆盖仓库产物。

任一前置条件不满足时：

- `python week10/experiment.py --dry-run` 退出码为 0，打印「实验不成立」及缺失项（不调用模型、不写 CSV/报告/meta）。
- 直接运行 `python week10/experiment.py` 会以退出码 1 拒绝运行，不产生误导产物。

### 防假绿（`week12/eval_summary.py`）

`week12/eval_summary.py` 不会仅凭 `week10/cost_latency.csv` 有数据行就把 Week 10 标为 ready。只有以下条件全部满足才判 ready，否则保持 pending 并在原因列写明：

- `week10/experiment_meta.json` 存在且可解析；
- `small` / `large` 为两个不同的已配置模型；
- 输入/输出单价与实测平均成本 >0（显式 `--allow-zero-cost` 才会放宽成本项，默认关闭）；
- 缓存命中率 >0；
- 模型路由实际同时调用了 small 与 large 模型。

### 已知限制（MCP 协议版本，D8）

- `mcp_client.py` 实现的是 **2024-11-05** 版 MCP 握手（`initialize` 请求 + initialized 通知，再 `tools/list` / `tools/call`）。
- v4 报告 §4.5 指出当前修订版 **2026-07-28** 已移除该 `initialize` 握手；本仓库尚未按新版规范迁移（无新版规范一手核对前不盲改协议实现），**迁移列下一轮**。
- 10+2 条问题是合成示例，不代表真实业务分布。
- 路由是启发式，不是学习出来的分类器。
- MCP 工具是本地模拟服务，不涉及真实设备。
- retrieval cache 只缓存检索结果（降低重复检索的工具延迟），不缓存 LLM 回答；成本依赖你配置的单价（`shared.llm` 从 `.env` 读取）。
