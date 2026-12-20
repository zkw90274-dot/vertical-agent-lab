# Week 10：集成 + 成本/延迟优化

**目标**：把 MCP 接进 Agent，并用数据证明优化有效。

## 交付物

- integration.md（真实运行结果：配置、结果表、缓存命中/未命中、哪个优化贡献最大、逐题 before/after）
- cost_latency.csv：before/after 逐题结果（12 题 × 2 轮 = 24 行）
- experiment_meta.json（真实运行时与 CSV 同目录生成，供 `week12/eval_summary.py` 做资格判定）
- 预算/重试/步数上限

## 验收标准

- [ ] 成本或延迟降低 ≥20%，准确率不下降（真实运行后判定）
- [ ] 预算上限能拦住超支
- [ ] 能说清哪个优化贡献最大

> **当前状态（2026-12-19）**：Week 10 已 **真实运行完成**（`qualified=true`，`blockers=[]`）。
> 模型为 Magpie 本地网关（`LLM_BASE_URL=http://127.0.0.1:3424/v1`，用环境变量覆盖，未改 `.env`）上的
> 蚂蚁数科模型：small = `maas-api-antdigital/deepseek-v4.1-flash-1214`，
> large = `maas-api-antdigital/qwen4-max`；单价通过命令行参数传入且两个模型 input/output 均 >0。
> 结果：5 个配置准确率均为 91.7%（22/24，失分均为 q11 的两轮），
> baseline → 最终配置平均成本 −64.8%、平均延迟 −64.9%（详见下方「真实运行结果」）。
> `week12/eval_summary.py` 中 Week 10 已由 pending 变为 ready。

## 参考实现（建议先自己写一遍，再看）

- `mcp_client.py`：最小 MCP stdio 客户端（2026-07-28 无状态协议）：`server/discover` / `tools/list` / `tools/call`；每个请求在 `params._meta` 带协议版本与 client capabilities，结果校验 `resultType: complete`，带超时和 JSON 解析
- `pipeline.py`：把 MCP `search_datasheet` 接进 Datasheet QA；支持 retrieval cache、启发式模型路由、上下文压缩、预算/重试/步数上限；指标包含命中/未命中成本与工具延迟、均值/中位数 + bootstrap 95% CI
- `experiment.py`：单变量消融阶梯 + 冷/热重复轮次，生成 before/after 报告与 `experiment_meta.json`
- `questions.jsonl`：12 条可回答问题（10 条 simple + 2 条 complex，后者用于触发路由到大模型）
- `integration.md`：真实运行结果（配置、结果表、缓存命中/未命中、哪个优化贡献最大、逐题 before/after）
- `cost_latency.csv`：逐题 before/after 结果（真实运行后覆盖表头占位）
- `preflight.py` + `preflight.md`：消融设计的离线预检（不调用模型）
- `tests/test_week10_integration.py`：29 条测试，覆盖单变量阶梯、冷/热缓存命中、路由切换、统计口径、dry-run 阻塞提示、实验拒绝运行与 per-model 单价/计费（无 MCP SDK 时集成用例自动跳过）
- `tests/test_week10_preflight.py`：21 条测试
- `tests/test_week12_eval_summary_guard.py`：15 条防假绿守卫测试（tmp 目录，不改真实产物）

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
# 两个模型单价不同时，用 --small/large-input-price、--*-output-price（USD/1M tokens）分别传入
python week10/experiment.py --small-model YOUR_SMALL_MODEL --large-model YOUR_LARGE_MODEL \
  --small-input-price YOUR_SMALL_INPUT_PRICE --small-output-price YOUR_SMALL_OUTPUT_PRICE \
  --large-input-price YOUR_LARGE_INPUT_PRICE --large-output-price YOUR_LARGE_OUTPUT_PRICE
```

### 真实运行前置条件（U2）

1. 每个模型提供真实非零输入/输出单价（USD / 1M tokens）：通过 `--small-input-price` / `--small-output-price` / `--large-input-price` / `--large-output-price` 传入；未传的一侧回退 `.env` 的 `LLM_INPUT_PRICE_PER_1M` / `LLM_OUTPUT_PRICE_PER_1M`。真实运行要求两个模型的 input/output **均 >0**（不要用假价格凑非零）。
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

### 真实运行结果（2026-12-19）

**命令**（Magpie 本地网关 `http://127.0.0.1:3424/v1`，通过环境变量覆盖 `.env`，未修改 `.env`）：

```bash
LLM_BASE_URL=http://127.0.0.1:3424/v1 LLM_TIMEOUT_SECONDS=180 \
python week10/experiment.py \
  --small-model maas-api-antdigital/deepseek-v4.1-flash-1214 \
  --large-model maas-api-antdigital/qwen4-max \
  --small-input-price 0.15 --small-output-price 0.60 \
  --large-input-price 1.413 --large-output-price 4.24 \
  --repeats 2
```

**模型与单价来源**：运行前通过 `GET http://127.0.0.1:3424/v1/models/<id>` 复核 `pricing.prompt` / `pricing.completion`（每 token 计价，×1e6 = USD/1M tokens）：

| 角色 | 模型 | input $/1M | output $/1M | 元数据 |
|---|---|---:|---:|---|
| small | `maas-api-antdigital/deepseek-v4.1-flash-1214` | 0.15 | 0.60 | prompt `0.00000015`, completion `0.0000006` |
| large | `maas-api-antdigital/qwen4-max` | 1.413 | 4.24 | prompt `0.000001413`, completion `0.00000424` |

（运行前同批复核的备选 large `maas-api-antdigital/kimi-k3.1-pro` 为 2.0 / 10.0，本次未使用。）

**结果**（`week10/experiment_meta.json`：`qualified=true`、`blockers=[]`；12 题 × 5 配置 × 2 轮 = 120 次运行，24 次/配置；`cache` 命中率 0.5；路由在 `cache+route` 配置中 small 20 次 / large 4 次；全部配置 `errors=0`、`budget_errors=0`）：

| 配置 | n | 准确率 | 平均成本 | 延迟均值 [bootstrap 95% CI] | 延迟中位数 | 平均工具延迟 | 缓存命中率 |
|---|---:|---:|---:|---|---:|---:|---:|
| baseline | 24 | 91.7% | $0.001116 | 5745.2 ms [2720.7, 11093.2] | 3231.1 ms | 2.6 ms | 0.0% |
| cache | 24 | 91.7% | $0.001149 | 2700.7 ms [2117.4, 3450.5] | 2020.3 ms | 1.0 ms | 50.0% |
| cache+route | 24 | 91.7% | $0.000497 | 7120.7 ms [1623.8, 17730.4] | 1702.2 ms | 1.2 ms | 50.0% |
| cache+route+context | 24 | 91.7% | $0.000408 | 2063.7 ms [1605.7, 2620.3] | 1787.4 ms | 0.9 ms | 50.0% |
| cache+route+context+budget-retry | 24 | 91.7% | $0.000393 | 2018.2 ms [1547.2, 2561.3] | 1365.6 ms | 1.4 ms | 50.0% |

- 准确率：5 个配置均为 22/24（91.7%）；2 次失分都是 q11（complex）的 cold/hot 两轮，准确率不下降。
- 成本：baseline → 最终配置 −64.8%；baseline → cache+route 单步 −56.7%（路由贡献最大），cache+route → context −18.0%，context → budget-retry −3.7%，cache 单步 +2.9%。
- 延迟：baseline → 最终配置均值 −64.9%（中位数 3231.1 → 1365.6 ms）；但单步延迟 CI 在 n=24 下较宽（见 `week10/integration.md` §4），且 q06 的 baseline hot 轮有一次约 65 s 的长尾调用；如需检出 20% 均值下降每组约需 n≈1927。
- 说明：cache 只缓存检索结果，不缓存 LLM 回答，因此 cache 臂成本不降反小幅上升（+2.9%）；`budget_errors=0` 是因为 120 次运行累计成本均低于 $0.05 上限，预算拦截逻辑由 `week10/preflight.py` 离线验证。

### 防假绿（`week12/eval_summary.py`）

`week12/eval_summary.py` 不会仅凭 `week10/cost_latency.csv` 有数据行就把 Week 10 标为 ready。只有以下条件全部满足才判 ready，否则保持 pending 并在原因列写明：

- `week10/experiment_meta.json` 存在且可解析；
- `small` / `large` 为两个不同的已配置模型；
- 若 `pricing.models` 存在，则分别校验 small/large 各自 input/output 单价 >0；旧格式（无 `pricing.models`）回退校验顶层 `pricing.input_price_per_1m` / `output_price_per_1m`；同时实测 CSV 成本与 meta 平均成本 >0（显式 `--allow-zero-cost` 才会放宽成本项，默认关闭）；
- 缓存命中率 >0；
- 模型路由实际同时调用了 small 与 large 模型。

### MCP 协议版本（2026-07-28，2026-12-20 已迁移）

- `mcp_client.py` 按 **2026-07-28** 无状态规范实现：先 `server/discover` 确认 `supportedVersions` 含 `2026-07-28`；每个请求的 `params._meta` 携带 `io.modelcontextprotocol/protocolVersion` 与 `io.modelcontextprotocol/clientCapabilities`；不再使用 `initialize` 握手；每个结果校验 `resultType == "complete"`（MRTR `inputRequired` 不支持）。
- 服务端 `week09/mcp_server/server.py` 使用官方 `mcp` SDK（`requirements-mcp.txt` 要求 `>=2.4,<3`），实现 `server/discover` 与无状态请求（SDK 同时兼容旧客户端握手）。
- 实测：`tests/test_week10_integration.py`（真实 stdio 集成测试）在 mcp 2.4.0 上通过。
- 已知限制：最小客户端只覆盖 `server/discover` / `tools/list` / `tools/call`，未实现 MRTR、资源订阅、采样等完整能力。
- 10+2 条问题是合成示例，不代表真实业务分布。
- 路由是启发式，不是学习出来的分类器。
- MCP 工具是本地模拟服务，不涉及真实设备。
- retrieval cache 只缓存检索结果（降低重复检索的工具延迟），不缓存 LLM 回答；成本按 `LLMClient(settings, price_overrides)` 逐模型单价计算（未命中 override 时回退 settings 的全局单价）。
