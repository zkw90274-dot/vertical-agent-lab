# Week 06：带引用回答 + 拒答 + 评测

**目标**：回答必须带页码引用；没有证据时敢说“资料不足”。

## 交付物

- ask.py：基于检索回答 + 引用校验
- week06/qa_questions.jsonl：50 题（30 可答/10 多跳/10 不可答）
- qa_eval_report.md：正确率/引用/拒答/成本（top-k=10 报告见 `qa_eval_report_topk10.md`）
- 3 分钟 Demo

## 验收标准

- [ ] 可答题引用准确率 ≥95%
- [ ] 不可答题拒答准确率 ≥80%
- [ ] 没有编造页码
- [ ] 能说清 3 个失败案例的根因

## 参考实现（建议先自己写一遍，再看）

- `ask.py`：检索 top-k → 模型只基于来源回答 → 返回 `answer / sufficient / citations(source_id + exact quote) / missing` → 逐条校验 quote 是否真的在引用块中 → 通过则回答，否则拒答
- `eval_qa.py`：50 题评测（30 可答 / 10 多跳 / 10 不可答）、分类型指标、失败分类、Markdown 报告
- `qa_questions.jsonl`：50 条合成问题，带 `expected_keywords` / `expected_docs` / `should_refuse`
- `preflight.py`：**无 LLM 预检**，验证 50 题能加载、期望文档能被检索覆盖；不消耗 token
- `preflight.md`：当前预检结果（50 题，检索覆盖 100%）
- `tests/test_week06_qa.py`、`tests/test_week06_preflight.py`：24 条离线测试，不联网

```bash
# 先确保 Week 5 索引已建好
python week05/ingest.py

# 单题问答
python week06/ask.py "What is the input voltage range of TPS54331?"
python week06/ask.py --json "What package does STM32F103 use?"

# 无 LLM 预检（不花钱）
python week06/preflight.py

# 只校验问题集，不调用模型
python week06/eval_qa.py --dry-run

# 先小规模试跑
python week06/eval_qa.py --limit 5

# 正式评测：50 题，会产生费用
python week06/eval_qa.py
```

输出：

- `week06/qa_eval_report.md`：总体/分类型/逐题/失败分类
- `logs/week06_costs.csv`：每次调用成本（默认写入，`--no-cost-log` 可关闭）

### 关键设计

- **引用校验是硬门槛**：模型必须给出 `source_id` 和原文 quote；quote 必须能在对应 chunk 中找到。找不到就拒答，避免“看起来有引用，其实是编的”。
- **sufficient=false 就拒答**：不把“模型不知道”伪装成答案。
- **空答案也拒答**：防止“有引用但没回答”。
- **不可答题的系统错误不算拒答成功**：`llm_error` / `unexpected` / `structured_output_error` 会记为 `system_error`，避免把故障刷成“拒答准确率”。

### 真实评测结果（2026-12-12）

模型：本地 magpie 网关 `group/claude-chain`，索引为 Week 5 的 3 份样例文档（11 个 chunk）。
两次全量 50 题，唯一差别是 `--top-k`：

| 指标 | top-k=5（默认） | top-k=10 |
|---|---|---|
| 总体准确率 | 86.0% | **98.0%** |
| 可答题准确率 | 82.5% | **97.5%** |
| 拒答准确率 | 100.0% | 100.0% |
| 引用有效率 | 82.5% | **97.5%** |
| 平均延迟 | 3089.9 ms | **2880.5 ms** |
| P95 延迟 | 4915.0 ms | **3621.3 ms** |
| 平均成本 | $0（网关不返回单价） | 同左 |

分类型（top-k=10）：answerable 96.7%、multi_hop **100%**（top-5 时只有 40%）、unanswerable 100%。

报告：`qa_eval_report.md`（top-5）、`qa_eval_report_topk10.md`（top-10）。

#### 失败根因

**top-5 的 7 个失败里，6 个是检索召回不足，1 个是模型概率性拒答。**

逐条核对「每个期望关键词所在的 chunk 是否进了 top-5」：

| 题 | 类型 | 缺失的关键词 chunk | 判定 |
|---|---|---|---|
| q18 | answerable | `72`（STM32 §Features，排 #6） | 检索漏 |
| q31 | multi_hop | `85`（STM32 §General，排 #6） | 检索漏 |
| q32 | multi_hop | `SOIC-8` #8、`LQFP-48` #9 | 检索漏 |
| q33 | multi_hop | `64`（STM32 §Features，排 #7） | 检索漏 |
| q36 | multi_hop | `72`（排 #10） | 检索漏 |
| q37 | multi_hop | `USART` #7、`3 A` #6 | 检索漏 |
| q38 | multi_hop | 无——`BOOT` #2、`SWDIO` #4 都在 | **模型不稳定** |

前 6 题把 `top_k` 改成 10 后全部 PASS：证据补齐，模型就不再拒答。

q38 单独重放 5 次（同样 `top_k=5`）：**4 次 PASS / 1 次 over_refusal**。检索每次都齐，是模型这一次判断「证据不足」。这类失败无法靠调检索消除。

**关键点：`preflight.py` 报的「期望文档 top-5 覆盖率 100%」是文档级指标，掩盖了 chunk 级召回不足。**
文档进去了，但含答案的那一段没进去，模型拿不到证据只能拒答——而拒答本身是**正确行为**，错在检索。

**top-k=10 下的唯一失败 q12 也是概率性的，不是系统性缺陷。**
同一题重放 3 次：1 次把 `[tps54331_datasheet p.2 §Pin Configuration]` 当成 `source_id`（应为 `S1`），被 `verify_citations` 拦下并拒答；2 次正常。同一输入、同一模型，结果不稳定。

这恰好说明**引用校验在起作用**：模型把引用标签写错时，系统拒答而不是放行一个无法溯源的答案。

#### 结论

- 引用校验、拒答、拒答不计入系统错误——三条设计都经受住了真实调用。
- 确定性失败（6 题）全部来自检索；概率性失败（q38、q12）各 1 题，两次评测各出现一次，属于模型采样噪声。**86% 与 98% 的差距主要是检索，不是模型。**
- `top_k=10` 的延迟反而更低（3621 ms vs 4915 ms P95），因为少了因证据不足触发的重试。
- 当前 98% 是**小样本 + 合成语料**的结果（3 份文档、11 个 chunk），不足以外推到真实 Datasheet。5 次重放同一题就出现 1 次翻转，说明单次 50 题的结果本身有约 ±2 个百分点的抖动。

> 成本列为 0 是因为网关不返回每 token 单价。要真实成本，需在 `.env` 填 `LLM_INPUT_PRICE_PER_1M` / `LLM_OUTPUT_PRICE_PER_1M`。

> 50 题 × 每题至少 1 次模型调用，可能产生明显费用；先用 `--limit 5` 验证链路。
> 问题集是合成的；真实业务请替换问题、关键词和期望文档。
> 真实 Datasheet 是英文；中文查询需要翻译层或多语言 embedding，否则 Week 5 的词面检索会很差。

## 工作区

本周代码放在 `week06/`。公共代码放 `shared/`。

详细任务与常见坑见 `../docs/PLAN.md` 的 Week 6。

> 先写测试/评测，再写实现；每周日更新 `../docs/LOG.md`。
