# N1 · H3：型号实体路由检索（预注册 §3）

预注册文件：`docs/literature/n1-preregistration-h3.md`（§3 算法、§4 阈值、§7 结果）。

## 改动

- 生产改动仅 `real_datasheet_qa/retriever.py`：
  - 新增 `normalize_entity_text`（小写 + 仅保留 `str.isalnum()` 字符）、`extract_entity_tokens`（正则 `[A-Za-z0-9][A-Za-z0-9.+#/_-]*` 提取并归一）。
  - 新增 `build_doc_identifiers(manifest_path)`：取 `manifest.json` 的 `selected` 每项，从 `filename` 去扩展名的 stem 与 `title` 提取 token，归一后保留「长度 ≥ 4、至少含 1 个数字和 1 个字母」作为该文档标识符集合；manifest 缺失/空/损坏返回 `{}`（退化为全局 BM25）。
  - 新增 `match_query_docs(query, doc_identifiers)`：`q_norm` 为问题全文同法归一；文档 D 命中当且仅当 (a) D 的任一标识符是 `q_norm` 子串，或 (b) 问题存在长度 ≥ 6 的归一 token 是 D 的某个标识符的前缀；结果按 manifest 顺序。
  - `DatasheetRetriever.__init__(index_dir=DEFAULT_INDEX_DIR, manifest_path=DEFAULT_MANIFEST)`：新增可选 manifest 路径参数（向后兼容，默认 `real_datasheet_qa.common.DEFAULT_MANIFEST`）；标识符表按已加载 chunks 的 `doc` 过滤（语料文档 = 索引内文档；本仓库 30 个索引文档与 manifest `selected` 完全一致，故与 §3 模拟无差异）。
  - `DatasheetRetriever.retrieve(query, k=5)`：每次查询仅调用一次 `self.bm25.search(query, k=self.bm25.n_docs)` 得完整排序；|M|=0 → 原全局 top-k；|M|=1 → 仅该文档 chunk 内按 BM25 原顺序取 top-k；|M|≥2 → 各文档内 BM25 列表按首条命中分数降序、同分按文件名（`doc`）升序排列，轮询交织（A1, B1, C1, A2, B2, …）至取满 k，列表取尽则跳过；所有命中列表为空回退全局 top-k。新增 `_make_hit` 复用原 hit 字段与 `round(float(score), 4)` 四舍五入。
  - 未改 `BM25Index`、`tokenize`、k1=1.5、b=0.75、`ask.py`、`eval.py`、`common.py`、`questions.jsonl`、`manifest.json`、索引。
- 新增测试 `tests/test_retriever_routing.py`（12 项）：归一化、标识符表过滤、manifest 缺失/空、子串与长度 ≥ 6 前缀匹配及 manifest 顺序、无命中=全局 BM25、默认/缺失 manifest 回退、单文档路由、双文档按首条分数轮询交织、同分按文件名升序、列表取尽跳过、全空回退全局、hit 字段结构与 `round(...,4)`。
- 测试结果：`python -m pytest -q` → **419 passed, 1 skipped, 0 failed**（基线+H2 407 passed + 12 新增；skip 为既有 `tests/test_week11_service.py` 缺 fastapi）。

## 命令

```bash
# 零成本门禁（检索-only，无 LLM）
python real_datasheet_qa/experiments/h3_entity_routing/gate.py

# 全量 120 题（约 6.7 分钟）
python -u real_datasheet_qa/eval.py \
  --results real_datasheet_qa/experiments/h3_entity_routing/eval_results.jsonl \
  --summary real_datasheet_qa/experiments/h3_entity_routing/eval_summary.json \
  --report  real_datasheet_qa/experiments/h3_entity_routing/report.md \
  > real_datasheet_qa/experiments/h3_entity_routing/run.log 2>&1
```

## 零成本门禁（gate.py，0.70 s，$0）

| 指标 | 阈值 | 实测 | 基线 | §2.3 模拟 | 达标 |
|---|---|---|---|---|---|
| `multi_hop full_hit@5` | ≥ 0.300 | 0.4000（8/20） | 0.050 | 0.40 | 是 |
| `simple full_hit@5` | ≥ 0.700 | 0.8800（44/50） | 0.660 | 0.88 | 是 |
| `table_timing full_hit@5` | ≥ 0.800 | 0.9000（18/20） | 0.800 | 0.90 | 是 |

- 门禁 **PASS**；multi_hop full_hit@5 题号 q051、q054、q056、q057、q061、q062、q063、q068 与模拟完全一致；88/90 命中 ≥1 文档（q016、q035 未命中），multi_hop 20/20 命中双文档；检索延迟 mean 1.677 ms / P95 4.401 ms。

## 全量 120 题结果（有效运行，06:26:21Z → 06:33:03Z）

- 墙钟 402 s（meta 400.7 s），退出码 0，120/120 完成；成本 **$0.05904**（prompt 198099 / completion 48880 tokens）。
- 模型调用失败 2/120（1.67%，q079、q085 HTTP 502）；解析失败 1/120（0.83%，q059 invalid_json）；未触发规则 4 重跑。

| 主指标 | 阈值 | 原始基线 | H2 | H3 | 达标 |
|---|---|---|---|---|---|
| 可答题答案准确率 | ≥ 50/90 | 42/90 | 43/90 | **53/90（58.9%）** | 是 |
| `multi_hop` 准确率 | ≥ 5/20 | 1/20 | 1/20 | **2/20（10.0%）** | **否** |

| 护栏 | 阈值 | 原始基线 | H2 | H3 | 达标 |
|---|---|---|---|---|---|
| 过度拒答率 | ≤ 31/90 | 39/90 | 38/90 | **17/90（18.9%）** | 是 |
| 不可答拒答 | ≥ 29/30 | 30/30 | 30/30 | **30/30** | 是 |
| 引用有效率 | ≥ 98.0% | 61/62 | 64/65 | **95/96（98.96%）**，被拒 1（q063 S1） | 是 |
| 模型调用失败率 | ≤ 5% | 1/120 | 1/120 | **2/120（1.67%）** | 是 |

- 分类型（H3）：simple 37/50（74.0%）、过度拒答 4/50；multi_hop 2/20（10.0%）、过度拒答 11/20；table_timing 14/20（70.0%）、过度拒答 2/20；unanswerable 拒答 30/30。
- 检索级联（H3，可答题）：all hit@1 0.7000 / hit@5 0.8889 / full_hit@1 0.5444 / full_hit@5 0.7778 / chunk_recall@5 0.8333 / doc_recall@5 1.0000。
- 延迟：平均 3022.6 ms / 中位 2254.6 ms / P95 8629.8 ms；平均检索延迟 2.83 ms（H2：2465.4 / 1926.8 / 5831.6，2.52 ms）。

**结论：H3 未通过**——门禁通过并复现模拟，但预注册主指标 `multi_hop` 准确率 2/20 未达 ≥ 5/20（可答题总准确率与四项护栏均达标）。按 §4.3 规则 3 不调参、不重跑；门禁未失败，保留 `retriever.py` 与新增测试于工作区。

## 文件清单

- `gate.py`：零成本门禁脚本（复用生产 `DatasheetRetriever.retrieve` 与 `eval.retrieval_metrics`）
- `gate_results.json` / `gate_stdout.log`：门禁指标、逐题命中文档集合 M、multi_hop full_hit@5 题号
- `eval_results.jsonl`：120 题逐题结果（含 retrieval / hits / citations / rejected_citations）
- `eval_summary.json`：分层汇总与运行 meta
- `report.md`：`eval.py` 生成的报告
- `run.log`：全量运行日志
- `pre_run.json`：运行前命令、git HEAD 与文件 sha256 记录
- `README.md`：本文件
