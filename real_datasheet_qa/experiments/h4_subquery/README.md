# N1 · H4：multi_hop 按文档子查询检索（per-document sub-queries）

预注册文件：`docs/literature/n1-preregistration-h4.md`（§3 设计、§4 阈值、§7 结果）。

## 结论（门禁未通过，未运行全量）

- 静态检查（§5.1）全部通过；检索门禁（§5.2，20 道 multi_hop × 1 次拆解调用）**未通过**：
  - 拆解回退 **1/20**（≤2，通过；q059：模型仅返回 D1，`alias count mismatch: expected 2, got 1`）
  - `full_hit@5` **11/20**（≥12，**未通过**；基线 8/20）
  - gold-quote 2/2 **9/20**（≥11，**未通过**；基线 7/20）
  - 基线 `full_hit@5=1` 的 8 题跌回 0：**1 题**（q061；≤1，通过）
  - 非 multi 检索一致性：100/100 与 H5 一致（通过）
- 按 §4.1/§4.3.2：不运行全量 120 题，不调参、不复试；`ask.py`/`retriever.py` 已恢复为 H4 前版本并复核 sha256，`tests/test_h4_subquery.py` 已删除；本目录保留门禁脚本、结果与改动 diff 作为记录。
- 门禁成本/耗时：20 次拆解调用，prompt 8,324 / completion 3,291 tokens，成本 **$0.003223**；拆解延迟平均 1832.5 ms（合计 36,649.3 ms）；墙钟 37.3 s；重试 0 次。

## 命令

```bash
# 门禁（20 道 multi_hop，各 1 次拆解 LLM，不生成答案；改动存在期间运行）
python -u real_datasheet_qa/experiments/h4_subquery/gate.py \
  > real_datasheet_qa/experiments/h4_subquery/gate_stdout.log 2>&1

# 静态检查（零 LLM）
python -m pytest -q
```

> 注：`ask.py`/`retriever.py` 已按 §4.3.2 恢复为 H4 前版本，直接重跑 `gate.py` 会因缺少 H4 接口而失败；改动内容见 `h4_changes.diff`。

## 改动说明（仅在门禁期间存在，已恢复）

- `real_datasheet_qa/retriever.py`（sha256 `7d45e929…` → `ce37b98f…`）：
  - 新增 `build_doc_titles(manifest_path=DEFAULT_MANIFEST)`：读取 manifest `selected`，返回 `{filename: str(title or "")}`，缺失/损坏/空/非 dict 返回 `{}`。
  - `DatasheetRetriever.__init__` 新增 `self.doc_titles`（按 `indexed_docs` 过滤，与 `doc_identifiers` 同规则）。
  - 新增 `retrieve_with_doc_queries(question, doc_queries, k=5)`：`doc_queries` 为空/非 dict/无有效项/全部无命中时回退 `retrieve(question, k)`；否则对每条 `(doc, query)` 用该子查询在完整 BM25 排名中按 doc 过滤取前 k 条，按 `(-首条分数, doc 文件名)` 排序后沿用 H3 轮询交织（A1, B1, A2, B2, …）取 top-k，`_make_hit` 生成 hit。`retrieve()`、`BM25Index`、`tokenize`、k1/b 未改。
- `real_datasheet_qa/ask.py`（sha256 `61531b42…` → `2e50ae2d…`）：
  - 导入 `match_query_docs`；新增 `DECOMPOSE_SYSTEM_PROMPT`、`build_decomposition_messages`、`validate_decomposition_payload`（与 §3.3/§3.4 逐字/逐条一致：别名 `D1..Dn` 仅接受别名、不重不漏不多、query 去空白非空且 ≤200 字符、返回按 `matched_docs` 顺序的 `{filename: query}`）。
  - `answer_question`：仅 `len(match_query_docs(...)) >= 2` 时调用一次拆解 LLM（`temperature=0.0`、`max_tokens=512`、`response_format={"type":"json_object"}`），解析/校验/API 失败回退 `retrieve()` 并以 `decomposition_fallback: ` 前缀记入 `errors`；tokens/cost/latency 累加；`|M|≤1` 不调用拆解且行为与改动前一致。
  - 兼容性说明：读取 `doc_identifiers`/`doc_titles` 使用 `getattr(retriever, ..., {})` 以兼容既有测试 `_FakeRetriever`；真实 `DatasheetRetriever` 始终具备这些属性。
  - H5 的 `build_messages` 提示词、`SYSTEM_PROMPT`、`parse_json_payload`、`verify_citations`、`max_tokens=3000`、拒答降级逻辑均未改。
- `tests/test_h4_subquery.py`：26 项离线测试（tmp 索引 + fake client，含长中文 filename），覆盖 §3.5 用例 ①–⑨；改动期间全量 pytest 445 passed / 1 skipped。门禁失败后已删除。

## 别名 / 提示词要点

- 文档以 `- D{i} | filename | title` 列给模型，模型只输出 `{"queries": [{"doc": "D1", "query": "..."}]}`；校验只接受 `D1..Dn`，拒绝 filename/标题/未知/重复/缺失别名、空或超长 query。
- 模板常量不含题号、`expected_keywords`、具体器件型号；与预注册 §3.3 渲染差异 0（用 §3.3 代码块 exec 对比验证）。
- 失败回退完全复用 H3 的 `retrieve()`，不改变拒答/解析错误字段。

## 文件清单

| 文件 | 说明 |
|---|---|
| `gate.py` | 检索门禁脚本（调用与生产相同的 `match_query_docs`/`build_decomposition_messages`/`validate_decomposition_payload`/`retrieve_with_doc_queries`） |
| `gate_results.json` | 门禁逐题与汇总结果（matched_docs、别名表、原始模型输出、doc_queries/回退原因、top-5 hits、full_hit@5、gold-quote 2/2、tokens/cost/latency、门禁判定） |
| `gate_stdout.log` | 门禁运行标准输出 |
| `h4_changes.diff` | 门禁期间 `ask.py`/`retriever.py` 相对改动前副本的 diff（存档） |
| `README.md` | 本文件 |

## 关键结果明细

- `full_hit@5=1`（11）：q051、q054、q056、q057、q062、q063、q064、q066、q067、q068、q070；相对基线新增 q064/q066/q067/q070，跌回 0 为 q061。
- gold-quote 2/2（9）：q051、q054、q056、q057、q059、q062、q063、q064、q070；相对基线新增 q064/q070，q068 丢失 2/2。
- 回退：q059（`alias count mismatch: expected 2, got 1`）→ 回退原检索，保留基线 gold-quote 2/2，但 `full_hit@5=0`。
