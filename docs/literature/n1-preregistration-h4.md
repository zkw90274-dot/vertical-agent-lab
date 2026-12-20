# N1-H4 预注册：multi_hop 按文档子查询检索（per-document sub-queries）（含 §7 结果）

- 写定日期：2026-12-20
- 状态：**预注册已写定；H4 门禁已执行（门禁未过，代码已恢复），结果见 §7（§1–§6 未改）**。
- 前序文件：`docs/literature/n1-preregistration.md`（H1 门禁失败、H2 通过）、`docs/literature/n1-preregistration-h3.md`（H3 未通过：部分达成）、`docs/literature/n1-preregistration-h5.md`（H5 未通过（部分通过））、`docs/literature/n1-gap-research.md`（H4 草案来源）。
- 执行方式：实验由后续独立会话执行。本文件写定后**不改假设、阈值、算法、提示词与指标口径**，只允许追加第 7 节「结果」。
- 关联记录：`real_datasheet_qa/experiments/h1_quota/`、`h2_unicode/`、`h3_entity_routing/`、`h5_grounded_format/`

## 0. 披露：设计来源与基线选择（非盲测）

- H4 的设计来自 `docs/literature/n1-gap-research.md`：参考 GitHub 项目 LlamaIndex `SubQuestionQueryEngine`（问题 + tools → JSON 子问题列表，每条绑定 `tool_name`）、IRCoT（由已得推理生成下一跳查询）、Self-Ask（先子问题再综合）、Decomposed Prompting（按子任务委派）等；H4 是**非盲设计**——已看过 H3 与 H5 的逐题失败与检索指标，目标是补上 multi_hop 第二跳证据。
- **基线 = 当前工作区 H3+H5 提示词**：`ask.py` 当前为 H5 提示词版本（sha256 `61531b42…`），H5 预注册判定为**未通过（部分通过）**（主指标与多数护栏达成，但解析失败+模型调用失败 5/120 超过 ≤3/120 护栏），H5 提示词**暂留**待最终验收/用户决定。若最终回退 H5，端到端结论需按无 H5 的工作区重新基线，但 §4.1 的**检索级门禁不受答案提示词影响**（检索与提示词无关）。
- H4 的**确认性部分**是：门禁通过后在冻结的 120 题上执行一次真实全量 LLM 运行（`eval.py`）；该全量结果在预注册时尚未观察到。
- 同一 120 题已先后用于 **H1（仅门禁）、H2（全量）、H3（全量）、H5（全量）、本轮 H4** 多次尝试；属**探索性分析**。`multi_hop` 仅 n=20（1 题=5 个百分点），`table_timing` n=20，`simple` n=50，`unanswerable` n=30；**不做显著性宣称、不外推到其他语料/模型/提示模板**。
- **冻结**：不改 `questions.jsonl` 的题目/`expected_keywords`/gold 页；不改 `eval.py` 的评分口径（`expected_keywords` 归一后逐条字面 substring，全部命中才 `kw_ok`）与检索指标口径；不改 `manifest.json`、索引与模型配置。

## 1. 背景与假设

- **当前状态**：H2（`locate_quote` Unicode 兼容归一）与 H3（型号实体路由）已在检索层合入；H5 提示词版本在当前 `ask.py` 工作区暂留（见 §0）。H3/H5 的检索相同：120 题中 `match_query_docs` 返回 `|M|≥2` 的**恰好是全部 20 道 multi_hop**（每道 `|M|=2`），其余 100 道（simple 50、table_timing 20、unanswerable 30）均 `|M|≤1`。
- **问题证据**：H3（H5 检索未变）multi_hop top-5 同时含两条 gold quote 仅 **7/20**（q051/q054/q056/q057/q059/q062/q063），至少一条在 top-5 为 16/20；页级 `full_hit@5` 8/20；q061、q068 命中 gold 页但命中错 chunk（gold quote 分别在 `tp4056::p11::c2`、TP4057 `p7::c3`）；H3 中 **9 道 multi_hop 因缺第二跳证据过度拒答**（q052/q053/q058/q064/q065/q066/q067/q069/q070，均 `full_hit@5=0`）。
- **H4 假设（单变量：检索阶段）**：仅当 `match_query_docs(question, retriever.doc_identifiers)` 返回 `|M|≥2` 时，先调用**一次** LLM 把原问题拆成“按文档的子查询”（每个文档一条，只允许 `M` 中文件），再在各文档内用各自子查询跑原 BM25 全排序，沿用 H3 的轮询交织取 top-5。预期：去掉整句中文 bigram 噪声、保留该文档的英文术语/型号，把第二跳页/正确 chunk 拉进 top-5；任何解析/校验/API 失败回退 H3 原句检索，`|M|≤1` 的 100 题不调用拆解、检索行为完全不变。
- **预期指标（依据检索事实，不夸大）**：multi_hop `full_hit@5` 8/20→**11–14/20**；gold-quote 2/2 覆盖 7/20→**10–13/20**。端到端受答案阶段限制：H3 中 `full_hit@5=1` 的 8 题仅 2 题答对（4 题缺关键词、2 题拒答），H5 后 multi_hop 仍 2/20；故 multi_hop 准确率保守预期 2/20→**3–5/20**。q051/q054/q056/q057 的证据已在 top-5，H4 不预期改善其关键词问题；q059 类截断/解析问题不靠 H4 修。

## 2. 冻结信息与基线

### 2.1 冻结文件（当前 sha256，2026-12-20 用 `sha256sum` 现算）

当前工作区：HEAD `4aa4d7d`；`ask.py` 为 H5 提示词版本（被 `git status` 标为 modified，暂留）；`retriever.py` 为 H3 版本。H4 待改 `ask.py` 与 `retriever.py`，下表为**改动前**哈希；改动后哈希记录于 §7。

| 文件 | 当前 sha256 | 说明 |
|---|---|---|
| `real_datasheet_qa/questions.jsonl` | `ebe5011d10a2d113d89985171a1fca4269dc15467bc77a5488b087419ef15324` | 未改，冻结 |
| `real_datasheet_qa/eval.py` | `43e1085016ca5a7804095ec196532d8d145095716e77679da8f9ba20dd09025e` | 未改，冻结 |
| `real_datasheet_qa/ask.py` | `61531b4220a79f537c3ea4a2d970007f25d5e406de33486404a513df11aabd01` | H5 版本；H4 待改（改动前哈希） |
| `real_datasheet_qa/common.py` | `2a5283d0701925f6baf8582f775142b9b7d9723d8fecdfd55879108cd7f70db6` | H2 改动保留，冻结 |
| `real_datasheet_qa/retriever.py` | `7d45e9290a34d3d8079e0d5c40ef9ec47725db974499d88dfde466f66acb3068` | H3 版本；H4 待改（改动前哈希） |
| `real_datasheet_qa/manifest.json` | `950592ef629cc4e78aef5475e21bd27816578cb6da4a869889fa0cf1f06abba6` | 冻结 |
| `real_datasheet_qa/report.md` | `5fee6f8b237150bfee4470b09ae554645319e563b20e1930c6ebeeb73f9a3a05` | 原始基线报告，冻结 |

**冻结声明**：

- 执行前复核上表 7 个 sha256 与当前文件一致（若与预期不符，停止并报告）。`questions.jsonl`、`eval.py`、`common.py`、`manifest.json`、`report.md` 必须始终保持在上述哈希。
- H4 只允许改 `ask.py` 的拆解逻辑（§3.2）、`retriever.py` 的新方法与复用（§3.1）并新增 `tests/test_h4_subquery.py`；不改 `eval.py`、`common.py`、`questions.jsonl`、`manifest.json`、索引、模型/温度/top-k、H5 的 `build_messages` 提示词与 `SYSTEM_PROMPT`、`parse_json_payload`、`verify_citations`、`max_tokens=3000`、拒答降级逻辑。
- 不覆盖 `real_datasheet_qa/report.md`、`real_datasheet_qa/eval_results.jsonl`、`real_datasheet_qa/eval_summary.json` 或 `experiments/h1_quota/`、`h2_unicode/`、`h3_entity_routing/`、`h5_grounded_format/` 的任何文件。

### 2.2 H5 基线数字（当前代码/工作区；来源：`experiments/h5_grounded_format/eval_results.jsonl`、`eval_summary.json`、`report.md`）

- 运行信息：120 题（50 simple / 20 multi_hop / 20 table_timing / 30 unanswerable）；模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`；temperature=0.0；top-k=5；索引 30 文档 / 2527 页 / 5940 chunks（k1=1.5、b=0.75）；墙钟 **438.5 s**；prompt/completion tokens **218,935 / 51,996**；成本 **$0.06404**；平均延迟 **3087.6 ms**（中位 2014.5、P95 9658.1 ms）；平均检索延迟 **2.8 ms**。
- 端点与错误：
  - 可答题答案准确率 **58/90（64.4%）**；过度拒答 **17/90（18.9%）**；不可答拒答 **30/30（100%）**；
  - 引用有效 **91/92（98.91%）**，被拒引用 **1 条**（q063 S1）；
  - 解析失败 **1/120（0.83%，q060）**；模型调用失败 **4/120（3.33%，q053/q059/q065/q085）**；解析失败+模型调用失败 **5/120（4.17%）**；
  - H5 预注册判定：**未通过（部分通过）**——主指标达成（58/90 ≥57/90；目标题 6/12：q007/q009/q013/q015/q038/q082 ≥4/12），多数护栏达成，但解析失败+模型调用失败 5/120 超过 ≤3/120 护栏未过；模型失败率 3.33% ≤5%，运行有效、未重跑。相对 H3 的新增退化为 q016、q090。
- 分类型：simple **42/50（84.0%，过度拒答 4/50）**；multi_hop **2/20（10.0%，过度拒答 9/20，解析失败 1，模型调用失败 3）**；table_timing **14/20（70.0%，过度拒答 4/20，模型调用失败 1）**；unanswerable **30/30 拒答**。
- 检索（H5 与 H3 相同，90 道可答题）：all **hit@5 0.889（0.8889）/ full_hit@5 0.778（0.7778）/ chunk_recall@5 0.833（0.8333）/ doc_recall@5 1.000**；multi_hop hit@5 0.90 / full_hit@5 0.40（8/20）/ chunk_recall@5 0.65；simple hit@5 0.88 / full_hit@5 0.88 / chunk_recall@5 0.88；table_timing hit@5 0.90 / full_hit@5 0.90 / chunk_recall@5 0.90。
- 离线 gold-quote 基线（不进入 `eval.py` 口径，用 `common.match_text` 检查 H5 的 top-5 chunk）：multi_hop 两条 gold quote 都在 top-5 为 **7/20**（q051/q054/q056/q057/q059/q062/q063），至少一条为 16/20；`full_hit@5=1` 的题号为 q051/q054/q056/q057/q061/q062/q063/q068。

## 3. 改动（单变量：multi_hop 按文档子查询检索；精确设计）

### 3.1 `real_datasheet_qa/retriever.py`

在不修改 `BM25Index`、`tokenize`、k1=1.5、b=0.75 与 `retrieve()` 的前提下：

1. 新增 `build_doc_titles(manifest_path: str | Path = DEFAULT_MANIFEST) -> dict[str, str]`：仿照 `build_doc_identifiers` 读取 manifest 的 `selected` 列表，返回 `{filename: str(title or "")}`（`filename` 必须为非空 str；manifest 缺失/损坏/空/非 dict 返回 `{}`）。在 `DatasheetRetriever.__init__` 中增加 `self.doc_titles = {doc: title for doc, title in build_doc_titles(manifest_path).items() if doc in indexed_docs}`（与 `doc_identifiers` 相同的过滤规则；不影响检索结果）。标题仅用于 §3.3 拆解提示词的 `别名 | filename | title` 列表（模型只看到短别名 `D1..Dn`，不要求回抄长 filename）。
2. 新增方法：

```python
    def retrieve_with_doc_queries(
        self, question: str, doc_queries: dict[str, str], k: int = 5
    ) -> list[dict[str, Any]]:
        """Per-document BM25 retrieval with H3-style round-robin interleaving."""
```

精确算法：
- `k <= 0` 返回 `[]`；`doc_queries` 为空/非 dict → 返回 `self.retrieve(question, k)`。
- 遍历 `doc_queries.items()`（保持插入顺序）：跳过非 str 的 `doc` 或非 str/去空白后为空的 `query`；若没有有效项则回退 `self.retrieve(question, k)`。
- 对每个 `(doc, query)`：先用**该子查询**在完整 BM25 排名 `self.bm25.search(query, k=self.bm25.n_docs)` 中按 `self.chunks[idx]["doc"] == doc` 过滤，取前 `k` 条为该文档候选列表（顺序沿用 `search` 返回顺序）；无命中的文档不产生列表。
- 若所有文档列表为空 → 回退 `self.retrieve(question, k)`。
- 将非空文档列表按 `(-第一条命中分数, doc 文件名)` 升序排序（首条分数高者在前，同分按文件名升序）；按 H3 相同规则轮询交织（A1, B1, A2, B2, …）直到取满 `k` 或列表耗尽；用 `self._make_hit(idx, score)` 生成 hit（`score=round(float(score), 4)`，字段 `chunk_id/doc/page/score/text/citation` 与现有 `retrieve` 完全一致）。
- `retrieve()` 本身不修改、不重构；`|M|≤1` 路径与所有兜底调用均直接走现有 `retrieve()`，输出与改动前逐字节等价（可用 `_make_hit` 复用）。

### 3.2 `real_datasheet_qa/ask.py`

1. 导入 `match_query_docs`（`from real_datasheet_qa.retriever import DatasheetRetriever, match_query_docs`）。
2. 新增模块级常量 `DECOMPOSE_SYSTEM_PROMPT` 与函数 `build_decomposition_messages(question: str, docs: list[tuple[str, str]]) -> list[dict[str, str]]`（逐字文本见 §3.3；内部按 `docs` 顺序编号别名 `D1..Dn`）、`validate_decomposition_payload(payload: Any, matched_docs: list[str]) -> dict[str, str]`（按 `matched_docs` 顺序建立 `D1..Dn` 别名表，校验后把别名映射回 filename，返回 `{filename: query}`）。
3. `answer_question` 的流程（其余答案阶段、引用校验、拒答逻辑、`max_tokens=3000` 及返回字段语义不变）：
   - 开头计算 `matched_docs = match_query_docs(question, retriever.doc_identifiers)`；别名约定 `D{i}` ↔ `matched_docs[i-1]`（`i=1..len(matched_docs)`，顺序即 `matched_docs` 顺序）；初始化 `decomp_errors: list[str] = []`、`decomp_prompt_tokens = 0`、`decomp_completion_tokens = 0`、`decomp_cost_usd = 0.0`、`decomp_latency_ms = 0.0`、`doc_queries: dict[str, str] | None = None`。
   - **仅当 `len(matched_docs) >= 2`** 时调用一次拆解 LLM：
     - `docs = [(doc, getattr(retriever, "doc_titles", {}).get(doc, "")) for doc in matched_docs]`（顺序与 `matched_docs` 相同）；
     - `messages = build_decomposition_messages(question, docs)`（渲染 `- D1 | <filename> | <title>` 列表）；`t0 = time.perf_counter()`；调用 `result = client.chat(messages, temperature=0.0, max_tokens=512, response_format={"type": "json_object"}, model=model)`；
     - 调用成功：无论后续校验是否通过，先把 `result.prompt_tokens`、`result.completion_tokens`、`result.cost_usd`、`result.latency_ms` 累加到 `decomp_*` 累加器；
     - 解析：用现有 `parse_json_payload(result.content or "")`；随后严格校验（见 §3.4，只接受 `doc` 为 `D1..Dn` 别名并映射回 filename）；通过则 `doc_queries = validated_dict`（`{filename: query}`）；解析/校验失败则 `doc_queries = None` 并 `decomp_errors.append(f"decomposition_fallback: {reason}")`（捕获 `json.JSONDecodeError`、`ValueError` 及防御性 `TypeError`/`KeyError`）；
     - API 异常：捕获 `LLMError as exc`，`decomp_latency_ms += (time.perf_counter() - t0) * 1000`（无响应，不加 tokens/cost），`doc_queries = None`，`decomp_errors.append(f"decomposition_fallback: {exc}")`。
   - **`len(matched_docs) <= 1`**：不调用拆解 LLM（`client.chat` 的拆解调用次数为 0），`doc_queries = None`。
   - 检索阶段（计时只包住 BM25 调用）：`retrieval_started = time.perf_counter()`；若 `doc_queries` 非空则 `hits = retriever.retrieve_with_doc_queries(question, doc_queries, k=k)`，否则 `hits = retriever.retrieve(question, k=k)`；`retrieval_ms = (time.perf_counter() - retrieval_started) * 1000`。
   - `hits`、`base`（question/model/hits/retrieval_ms）与 `_page_lookup` 语义不变；无 `hits` 的早退分支须返回 `errors = decomp_errors + ["no_hits"]`，并把 `prompt_tokens/completion_tokens/cost_usd/llm_ms/latency_ms` 按下方累计值返回（`|M|≤1` 时与当前实现的 0/0/0.0/0.0/retrieval_ms 完全一致）。
   - 答案调用 `llm_result = client.chat(...)` 及其后 `build_messages`、`parse_json_payload`、`verify_citations` 流程不变；最终返回：
     - `prompt_tokens = decomp_prompt_tokens + llm_result.prompt_tokens`
     - `completion_tokens = decomp_completion_tokens + llm_result.completion_tokens`
     - `cost_usd = decomp_cost_usd + llm_result.cost_usd`（`|M|≤1` 时累加器为 0，值与当前一致）
     - `llm_ms = round(decomp_latency_ms + llm_result.latency_ms, 1)`
     - `latency_ms = round(retrieval_ms + decomp_latency_ms + llm_result.latency_ms, 1)`（`retrieval_ms` 仍只计 BM25 检索；`|M|≤1` 时与当前 `retrieval_ms + llm_result.latency_ms` 一致）
     - `errors = decomp_errors + errors`（拆解回退在前，原有答案/引用错误在后；`parse_error`/`model_error` 语义不变；拆解回退**不**置 `parse_error`，也**不**向外抛出 `LLMError`）。
   - 明确不改：`build_messages` 的 H5 提示词与 `SYSTEM_PROMPT`、`parse_json_payload`、`verify_citations`、`max_tokens=3000`、拒答降级逻辑、`eval.py`、题库、索引。

### 3.3 拆解提示词（必须逐字写入，system + user 完整文本）

以下代码块为必须实现的逐字文本（`docs` 为 `(filename, title)` 列表，顺序同 `matched_docs`；按顺序编号短别名 `D1..Dn`，每行 `- D{i} | {filename} | {title}`，标题缺失时 title 为空字符串；模板常量本身不得含题号/期望关键词/具体器件词）：

```python
DECOMPOSE_SYSTEM_PROMPT = (
    "你是数据手册检索查询拆解助手。你只负责把多跳问题拆成按文档分开的检索查询，"
    "不回答问题、不解释过程，只输出一个 JSON 对象。"
)


def build_decomposition_messages(
    question: str, docs: list[tuple[str, str]]
) -> list[dict[str, str]]:
    doc_lines = "\n".join(
        f"- D{i} | {filename} | {title}"
        for i, (filename, title) in enumerate(docs, start=1)
    )
    user = (
        "问题：\n"
        f"{question}\n\n"
        "允许的文档（别名 | filename | title）：\n"
        f"{doc_lines}\n\n"
        "任务：把上面的问题拆成按文档分开的检索查询。为每个允许的文档别名恰好生成一条 query，不得遗漏、重复或新增别名。\n"
        "要求：\n"
        "1. 每项的 doc 必须原样使用上面列出的别名（D1、D2、…），不要写 filename 或标题。\n"
        "2. 每条 query 只针对该文档回答原问题所需的信息；使用适合关键词检索的简洁关键词或短语，"
        "保留原问题中的型号与英文术语、参数名、单位（若该文档是中文手册，可使用中文术语）。\n"
        "3. 不要照搬整句中文问句，不要写出答案，不要加入与问题无关的主题；每条 query 不超过 40 个词。\n"
        "4. 只输出一个 JSON 对象，不要 markdown 代码块，格式：\n"
        '{"queries": [{"doc": "D1", "query": "<standalone search query>"}]}'
    )
    return [
        {"role": "system", "content": DECOMPOSE_SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]
```

### 3.4 解析与严格校验

- 用现有 `parse_json_payload` 解析拆解输出（不新增解析器；容错代码块/前后文字），随后 `validate_decomposition_payload(payload, matched_docs)` 严格校验：
  1. 建立别名表 `alias_to_doc = {f"D{i}": doc for i, doc in enumerate(matched_docs, start=1)}`（`D{i}` 与 `matched_docs[i-1]` 一一对应）；
  2. `payload` 必须为 JSON 对象（dict），且 `payload.get("queries")` 必须为 list；列表长度必须等于 `len(alias_to_doc)`；
  3. 每项必须为 dict，含 `doc`（str）与 `query`（str）；
  4. `doc` 必须原样是 `D1..Dn` 中的别名（**只接受别名**；filename、标题、带空白或其它字符串均视为非法别名），不得重复，且 `doc` 集合必须与全部别名集合**完全相等**（不重、不漏、不多）；
  5. 每个 `query.strip()` 非空且长度 `<= 200` 字符；
  6. 通过时返回 `{alias_to_doc[alias]: query.strip() for alias in alias_to_doc}`（即 `{filename: query}`，按 `matched_docs` 顺序取值）；否则抛出带原因说明的 `ValueError`（如 `queries is not a list`、`alias count mismatch`、`invalid alias`、`missing alias`、`extra alias`、`duplicate alias`、`empty query`、`query too long`）。
- 任一失败（非法 JSON、非法别名、缺别名、多/未知别名、重复别名、空查询、超长、类型错误、API 异常）均回退到 `retriever.retrieve(question, k=k)`，原因以 `decomposition_fallback: ` 前缀写入返回结果 `errors`；回退不改变拒答/解析错误字段，也不额外抛错。

### 3.5 新增测试（`tests/test_h4_subquery.py`，tmp 索引 + fake client，不联网）

- 照现有 `tests/test_retriever_routing.py` / `tests/test_real_datasheet_qa.py` 风格，用 `tmp_path` 构造小 chunks/pages/bm25.json/manifest（含 filename/title，至少覆盖一个长中文 filename），fake client 实现 `settings.model` 与 `chat`（返回 `LLMResult`/计数/可抛 `LLMError`）。
- 必测用例：① `retrieve_with_doc_queries` 轮询交织顺序（不同首条分数的两文档交替进入 top-k）；② 首条同分按文件名升序；③ 空 `doc_queries`、无效/空白查询、无任何命中时回退 `retrieve` 且与 `retrieve` 输出一致；④ `retrieve()` 在 `|M|≤1` 时的输出与 H3 预期/黄金列表逐字节等价（不改变既有路由行为）；⑤ 拆解提示词渲染：`docs` 按序得到 `- D1 | <filename> | <title>`（含长中文 filename），模型只要求输出 `D1..Dn` 别名；⑥ `validate_decomposition_payload` 正确把 `D1..Dn` 映射回 filename（`doc_queries` 为 filename→query，按 `matched_docs` 顺序）；拆解解析/校验失败（非法 JSON、非法别名（直接写 filename/标题或未知别名）、缺别名、重复别名、多/未知别名、空查询、超 200 字符、API `LLMError`）均回退到 `retrieve`，`errors` 含 `decomposition_fallback:` 且 `hits` 等于回退检索；⑦ `|M|≤1` 时拆解调用计数为 0（`client.chat` 总调用 1 次，仅答案调用）、`|M|≥2` 时拆解恰好 1 次（总调用 2 次，且拆解参数 `temperature=0.0`、`max_tokens=512`、`response_format={"type": "json_object"}`）；⑧ 拆解 tokens/cost/latency 计入返回字段（答案+拆解求和；`llm_ms` 与 `latency_ms` 按 §3.2 公式；`retrieval_ms` 仅 BM25）；⑨ 现有测试全过 `python -m pytest -q`。

## 4. 阈值与停止规则

### 4.1 检索门禁（仅 20 道 multi_hop；各 1 次拆解 LLM，共 20 次，不生成答案）

| 门禁指标 | 阈值（须同时满足） | H3/H5 检索基线 |
|---|---|---|
| 拆解解析/校验/API 回退 | **≤ 2/20** | — |
| multi_hop `full_hit@5`（页级，`eval.retrieval_metrics`） | **≥ 12/20** | 8/20 |
| multi_hop gold-quote 2/2 覆盖 | **≥ 11/20** | 7/20 |
| 原 `full_hit@5=1` 的 8 题（q051/q054/q056/q057/q061/q062/q063/q068）跌回 0 | **≤ 1 题** | — |
| simple/table/unanswerable 检索输出 | 与 H3/H5 逐题完全一致（100 题；单测+抽检） | — |
| 记录项 | 20 次拆解调用的总成本、总/平均耗时、逐题子查询与回退原因 | — |

- gold-quote 2/2 口径（仅门禁/分析用，不改 `eval.py`）：对每题取 top-5 hit 的 `text` 拼接，`match_text` 归一后检查 `questions.jsonl` 的 `gold_quotes` 两条 quote 是否都为归一文本的子串（与 `n1-gap-research.md` §0 相同）。
- **门禁未通过**：不跑全量 120 题；记录负结果与门禁数字；把 `ask.py`/`retriever.py` 恢复为 H4 前版本（复核 sha256 回到 `61531b4220a79f537c3ea4a2d970007f25d5e406de33486404a513df11aabd01` 与 `7d45e9290a34d3d8079e0d5c40ef9ec47725db974499d88dfde466f66acb3068`），并撤回依赖新接口的测试；**不得调参或复试**。

### 4.2 全量 120 题（仅门禁通过后）

**主指标（须同时满足）**

| 主指标 | 阈值 | H5 基线 |
|---|---|---|
| multi_hop 准确率 | **≥ 4/20（20.0%，较 H5 +2）** | 2/20 |
| 可答题总准确率 | **≥ 60/90（66.7%，较 H5 +2）** | 58/90（64.4%） |

**护栏（须同时满足）**

| 护栏 | 阈值 | H5 基线 |
|---|---|---|
| 不可答拒答 | **30/30** | 30/30 |
| 过度拒答（可答题） | **≤ 17/90** | 17/90 |
| 引用有效率 | **≥ 98.0%** 且被拒引用 **≤ 1** | 91/92（98.91%），被拒 1 |
| 解析失败 + 模型调用失败 | **≤ 6/120**（H5 基线 5，允许 +1 波动）**且模型调用失败率 ≤ 5%（≤ 6/120）** | 1+4=5/120；4/120（3.33%） |
| 分类型准确率下界 | simple **≥ 42/50**；table_timing **≥ 14/20** | 42/50；14/20 |
| 全量 multi_hop 检索 | **full_hit@5 ≥ 11/20** 且 **gold-quote 2/2 ≥ 10/20**（全量重新调用拆解，允许相对门禁轻微波动） | 8/20；7/20 |
| 全量拆解回退 | **≤ 3/20**（multi_hop，`decomposition_fallback:` 计数） | — |
| 总成本 | **≤ $0.085** | $0.06404 |
| 平均延迟 | **≤ 3860 ms（1.25× H5 的 3087.6 ms）** | 3087.6 ms |

- 说明：B 栏“解析失败 + 模型调用失败”仍指 `eval.py` 的答案阶段字段（`parse_error`/`model_error`）；拆解阶段的解析/校验/API 失败被 `answer_question` 捕获回退并以 `decomposition_fallback:` 记入 `errors`，单独用“全量拆解回退 ≤3/20”护栏约束，不计入 `model_error`。
- 次要记录项：门禁与全量逐题 `hits`/子查询/回退原因、逐题答案与 `missing_keywords`、与 H5 的改善/退化题号、中位/P95 延迟、tokens、拆解调用次数（全量应为 20 次）与成本。

### 4.3 停止规则

1. **静态检查失败即停止**（§5.1）；不得进行门禁或全量调用。
2. **门禁未过**：按 §4.1 记录负结果、恢复 `ask.py`/`retriever.py` 到 H4 前哈希并撤回新增测试，不跑全量、不调参复试。
3. **全量未达主指标或任一护栏未过**：如实记录失败/部分通过，**不调提示词、不调参数、不改阈值、不复跑**。
4. **运行无效**：全量模型调用失败率 >5%（>6/120）或进程中断/运行不完整 → 本次无效，可按**完全相同配置**重跑一次；再次失败则停止并记录无效运行。
5. 不做 `--limit` 部分运行替代全量；不以门禁结果替代全量判定。

## 5. 评测协议与结果回写

### 5.1 静态检查（零 LLM 调用，全部通过才进入门禁）

1. 复核 §2.1 的 7 个冻结 sha256；其中 `questions.jsonl`、`eval.py`、`common.py`、`manifest.json`、`report.md` 必须与 §2.1 完全一致（`ask.py`/`retriever.py` 为待改文件，改后哈希记入 §7）。
2. `git diff -- real_datasheet_qa/ask.py real_datasheet_qa/retriever.py`（及新增文件检查）：diff 范围仅 `ask.py` 的拆解逻辑（导入、`DECOMPOSE_SYSTEM_PROMPT`/`build_decomposition_messages`/`validate_decomposition_payload`、`answer_question` 中的拆解/回退/累加）与 `retriever.py` 的新方法及复用（`build_doc_titles`/`doc_titles`、`retrieve_with_doc_queries`；`retrieve()` 未改），以及新文件 `tests/test_h4_subquery.py`；无其他文件改动。
3. 拆解提示词逐字核对：`DECOMPOSE_SYSTEM_PROMPT` 与 `build_decomposition_messages(question, docs)` 渲染结果与 §3.3 代码块逐字符一致（差异为 0）；模板常量中无题号（`q\d+`）、无 `expected_keywords` 字符串、无具体器件型号（运行时 `doc_lines` 仅来自 `matched_docs` 的 `D1..Dn` 别名 + filename/title）。
4. 运行 `python -m pytest -q`，要求全过（记录 passed/skipped/failed 数；基线预期 419 passed, 1 skipped，加上新 H4 测试）。
5. 非 multi_hop 检索一致性抽检（不调 LLM）：对 100 道 `|M|≤1` 的题（simple/table/unanswerable）运行 `DatasheetRetriever.retrieve`，与 H5 `eval_results.jsonl` 的 `hits`（`chunk_id/doc/page/score`）逐题逐项完全一致；`retrieve()` 对 `|M|≤1` 与改前等价（单测 + 抽检）。若有差异立即停止。

### 5.2 检索门禁脚本

- 路径：`real_datasheet_qa/experiments/h4_subquery/gate.py`；输出 `real_datasheet_qa/experiments/h4_subquery/gate_results.json`（及 `gate_stdout.log`）。
- 门禁脚本必须调用**与生产相同**的 `match_query_docs`、`build_decomposition_messages`、`validate_decomposition_payload`、`DatasheetRetriever.retrieve_with_doc_queries` 与同一模型配置（`temperature=0.0`、`max_tokens=512`、`response_format={"type": "json_object"}`、默认模型）；只对 20 道 multi_hop 各调用 1 次拆解 LLM（共 20 次），**不调用答案生成 LLM**，不重写提示词/校验逻辑。
- `gate_results.json` 记录每题：`question`、`matched_docs`、别名表（`D1..Dn` → filename）、模型原始 `doc` 别名/`doc_queries`（映射回 filename；或 `decomposition_fallback` 原因）、top-5 `hits`（`chunk_id/doc/page/score`）、`full_hit@5`、`gold_quote_coverage_2of2`、拆解 tokens/cost/latency；以及汇总：回退数、`full_hit@5` 计数、gold-quote 2/2 计数、原 `full_hit@5=1` 跌回 0 的题号、20 次调用成本/耗时、逐项门禁通过与基线对比。判定按 §4.1 写死。

### 5.3 全量 120 题（仅门禁通过后）

- 同一默认模型/配置（与 H5 相同：`maas-api-antdigital/deepseek-v4.1-flash-1214`、temperature=0.0、top-k=5、同一索引），命令：

```bash
python -u real_datasheet_qa/eval.py \
  --results real_datasheet_qa/experiments/h4_subquery/eval_results.jsonl \
  --summary real_datasheet_qa/experiments/h4_subquery/eval_summary.json \
  --report  real_datasheet_qa/experiments/h4_subquery/report.md \
  > real_datasheet_qa/experiments/h4_subquery/run.log 2>&1
```

- 新目录 `real_datasheet_qa/experiments/h4_subquery/` 由执行会话创建；**不覆盖** `real_datasheet_qa/report.md`、`eval_results.jsonl`、`eval_summary.json` 或 H2/H3/H5 目录。全量前复核门禁通过且未修改代码；全量后记录命令、改动前/后 `ask.py`/`retriever.py` sha256、diff、门禁与全量指标、逐项阈值判定、错误与 `decomposition_fallback` 计数、相对 H5 的改善/退化题号、成本与墙钟。
- 成本与耗时估计：拆解 `max_tokens=512` 仅在模型确实需要时多花 token；即使 20 次拆解全部用满 512 completion tokens，completion 增量上限约 20×512×0.6/1M ≈ $0.0061（另加少量 prompt 增量）。门禁 20 次拆解调用属小额；全量 120 题答案调用 + 20 次拆解调用约 **$0.065–0.072**，墙钟约 **440–500 s**（H5 基线 438.5 s / $0.06404；成本护栏仍为 ≤$0.085）。
- 逐项判定结果（主指标/护栏/门禁、成功或失败及原因）追加写入 §7；无论成功/部分通过/失败均如实记录。

## 6. 执行声明

- 本文件由文献调研会话于 2026-12-20 写定；写定后不得修改 §1–§6 的假设、阈值、算法、提示词、评测协议与口径，仅允许在 §7 追加结果。
- 实验由后续独立会话执行：先完成 §5.1 静态检查，再执行 §5.2 门禁；门禁通过后执行一次 §5.3 全量，按 §4 判定并写入 §7；失败/停规则按 §4.3，不调参复试。
- 除 `real_datasheet_qa/ask.py` 拆解逻辑、`real_datasheet_qa/retriever.py` 新方法与复用、`tests/test_h4_subquery.py`、`real_datasheet_qa/experiments/h4_subquery/` 产物及本文件 §7 外，不修改其他代码或文档；不做 git 写操作。

## 7. 结果

> 执行日期：2026-12-20（UTC 门禁运行区间 2026-12-20T07:30:00+00:00 → 07:30:38+00:00，墙钟 37.3 s）。执行会话按 §5.1 完成静态检查后运行 §5.2 门禁（20 道 multi_hop，各 1 次拆解 LLM，共 20 次，无答案生成）。**门禁未通过**：`full_hit@5` 11/20 < 12、gold-quote 2/2 9/20 < 11（其余 3 项通过）。按 §4.1/§4.3.2 未运行全量 120 题，未调参、未复试；`ask.py`/`retriever.py` 已恢复为 H4 前版本并复核 sha256，新增测试已撤回；保留门禁脚本与产物于 `real_datasheet_qa/experiments/h4_subquery/`。

### 7.1 静态检查（§5.1，零 LLM 调用，全部通过）

1. **冻结文件 sha256 复核**：`questions.jsonl`（`ebe5011d…`）、`eval.py`（`43e10850…`）、`common.py`（`2a5283d0…`）、`manifest.json`（`950592ef…`）、`report.md`（`5fee6f8b…`）与 §2.1 一致；`ask.py` 改动前 `61531b42…`、`retriever.py` 改动前 `7d45e929…` 亦一致。改动前副本保存在仓库外临时目录用于 diff 与恢复。
2. **改动范围**：对照改动前副本，`ask.py` 仅 +120/−14 行（6 处 hunk：导入 `match_query_docs`；新增 `DECOMPOSE_SYSTEM_PROMPT`、`build_decomposition_messages`、`validate_decomposition_payload`；`answer_question` 拆解/回退/累加与 no-hits 早退分支累计字段），H5 的 `build_messages` 提示词、`SYSTEM_PROMPT`、`parse_json_payload`、`verify_citations`、`max_tokens=3000`、拒答降级逻辑均未动；`retriever.py` 仅新增 `build_doc_titles`、`DatasheetRetriever.doc_titles`、`retrieve_with_doc_queries`（+72 行），`retrieve()`/`BM25Index`/`tokenize`/k1/b 未改；新增 `tests/test_h4_subquery.py`（26 项）；无其他文件改动。改动 diff 存档于 `real_datasheet_qa/experiments/h4_subquery/h4_changes.diff`。
   - 实现说明：`answer_question` 读取标识符表使用 `getattr(retriever, "doc_identifiers", {})`、标题表使用 `getattr(retriever, "doc_titles", {})`，仅为兼容既有测试中的 `_FakeRetriever`（无这两个属性）；真实 `DatasheetRetriever` 始终具备该属性，语义与 §3.2 的 `retriever.doc_identifiers` / `retriever.doc_titles` 等价，`|M|≤1` 行为不变。
3. **拆解提示词逐字符比对**：从本文件 §3.3 代码块 exec 生成规范版本，与 `ask.DECOMPOSE_SYSTEM_PROMPT` 及 `ask.build_decomposition_messages(question, docs)` 渲染结果（含长中文 filename、空 title，以及 3 文档样例）比较：**差异 0**；`DECOMPOSE_SYSTEM_PROMPT` 63 字符，渲染 user 在 2 文档样例 441 字符、3 文档样例 524 字符。模板常量无 `q\d+` 题号、无 `expected_keywords` 字符串、无具体器件型号（`doc_lines` 仅来自运行时 `matched_docs` 的 `D1..Dn` + filename/title）。
4. **pytest**：改动后 `python -m pytest -q` → **445 passed, 1 skipped, 0 failed**（基线 419 + 新增 H4 测试 26）；恢复后复核 **419 passed, 1 skipped, 0 failed**。
5. **非 multi_hop 检索一致性抽检**（不调 LLM）：100 道 `|M|≤1` 题（simple 50 / table_timing 20 / unanswerable 30），`DatasheetRetriever.retrieve(question, k=5)` 的 `hits` 中 `chunk_id/doc/page/score` 与 `experiments/h5_grounded_format/eval_results.jsonl` 逐题逐项一致（0 差异）；改动后 `retrieve()` 与改动前副本在全部 120 题上的输出（含 `text`/`citation` 与键顺序）逐字节一致。120 题中 `match_query_docs` 返回 `|M|≥2` 的恰为 20 道 multi_hop（每道 `|M|=2`）。

### 7.2 门禁结果（§5.2；20 道 multi_hop，20 次拆解调用，无答案 LLM）

- 运行配置：模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`（默认模型），`temperature=0.0`、`max_tokens=512`、`response_format={"type": "json_object"}`、top-k=5；同一索引（30 文档 / 2527 页 / 5940 chunks）；与 `eval.py` 相同的 gateway 定价（$0.15/$0.6 per 1M）。
- 调用与成本：20 次拆解调用（每题首次即成功，重试 0 次）；prompt tokens **8,324** / completion tokens **3,291**；拆解成本 **$0.003223**；拆解延迟合计 **36,649.3 ms**、平均 **1832.5 ms**；门禁墙钟 **37.3 s**。
- 阈值判定（按 §4.1，须同时满足）：

| 门禁指标 | 阈值 | H3/H5 基线 | H4 门禁 | 判定 |
|---|---|---|---|---|
| 拆解解析/校验/API 回退 | ≤ 2/20 | — | **1/20**（q059：`alias count mismatch: expected 2, got 1`） | 通过 |
| multi_hop `full_hit@5` | ≥ 12/20 | 8/20 | **11/20** | **未通过**（差 1 题） |
| multi_hop gold-quote 2/2 覆盖 | ≥ 11/20 | 7/20 | **9/20** | **未通过**（差 2 题） |
| 原 `full_hit@5=1` 的 8 题跌回 0 | ≤ 1 题 | — | **1 题**（q061） | 通过（恰等于阈值） |
| simple/table/unanswerable 检索输出 | 完全一致 | — | 100/100 一致（0 差异） | 通过 |

- 汇总：`full_hit@5=1`（11 题）：q051、q054、q056、q057、q062、q063、q064、q066、q067、q068、q070；相对基线新增 q064/q066/q067/q070（+4），跌回 0 为 q061（−1），原 8 题中 q068 保留。gold-quote 2/2（9 题）：q051、q054、q056、q057、q059、q062、q063、q064、q070；相对基线新增 q064/q070（+2），q068 不再同时含两条 gold quote，q059 因回退到原检索保留基线覆盖。
- 门禁脚本重算的 H5 基线（由 H5 `eval_results.jsonl` hits + 索引 chunk 文本）：`full_hit@5` 8/20（q051/q054/q056/q057/q061/q062/q063/q068）、gold-quote 2/2 7/20（q051/q054/q056/q057/q059/q062/q063），与 §1/§2.2 记载一致。

#### 7.2.1 门禁逐题（完整 hits 与原始模型输出见 `gate_results.json`）

| 题号 | full_hit@5 | gold-quote 2/2 | 基线 full_hit@5 | 回退 | 模型返回的 doc_queries（别名已映射回 filename；回退题为原因） |
|---|---|---|---|---|---|
| q051 | 1 | 1 | 1 | 否 | STM32WB.pdf: STM32WB HSI48 accuracy 1.65 V to 3.6 V supply highest ambient temperature; tps62840.pdf: TPS62840 3.3 V 输出 Forced PWM Operation 曲线 最高 TA 环境温度 |
| q052 | 0 | 0 | 0 | 否 | mspm0g3507.pdf: MSPM0G3507 STOP2 唤醒到 RUN 典型唤醒时间 SYSOSC 禁用 wakeup time; tps63020.pdf: TPS63020 VINA 欠压锁定阈值 自动进入模式 输入电压恢复 最小工作输入电压 动作 |
| q053 | 0 | 0 | 0 | 否 | esp32-c3.PDF: ESP32-C3 LTSL 测试条件 温度 摄氏度; C963380_电压基准芯片_TL431_规格书_WJ411395.PDF: TL431 Typical Characteristics 曲线 Ta 温度 摄氏度 |
| q054 | 1 | 1 | 1 | 否 | Espressif-esp32-s3-wroom-1_wroom-1u.pdf: ESP32-S3-WROOM-1 低功耗蓝牙 2 Mbps 发射器 增益控制步长 典型值; ES8316.pdf: ES8316 I2C 接口模式 写寄存器 Chip Address R/W 位 设置 |
| q055 | 0 | 0 | 0 | 否 | stc32g-cn.pdf: STC32G ADC 通道 内部参考信号源 测量 通道编号; ES7210.pdf: ES7210 差分模拟麦克风输入 成对 数量 |
| q056 | 1 | 1 | 1 | 否 | BOSCH-bst-bmi270-ds000.pdf: BMI270 mechanical shock duration ≤ 200 µs maximum acceleration g; WM8978CGEFL.pdf: WM8978 ADC digital filter group delay fs |
| q057 | 1 | 1 | 1 | 否 | C784817_姿态传感器-陀螺仪_LSM6DSRTR_规格书_WJ00130.PDF: LSM6DSRTR MAG_OFFY_L register Y-axis hard iron offset LSbyte default value; pcm5102a.pdf: PCM5102A 时序要求 系统时钟脉冲周期时间 tSCY 最小值 最大值 |
| q058 | 0 | 0 | 0 | 否 | ICM-42688-P_规格书_WJ56255.PDF: ICM-42688-P I2C 总线 每条线 容性负载 上限 最大 pF; SPH0641LU4H-1.pdf: SPH0641LU4H-1 DATA 输出端 负载电容 上限 最大 pF |
| q059 | 0 | 1 | 0 | **是** | 回退：`alias count mismatch: expected 2, got 1`（模型仅返回 D1：aht20.pdf: AHT20 供电电压 范围 最小值 最大值 工作电压） |
| q060 | 0 | 0 | 0 | 否 | C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF: LT3092 Typical Performance Characteristics test conditions higher input voltage; Solomon-SSD1315.pdf: SSD1315 6800-Series MCU Parallel Interface Timing Characteristics supply voltage range |
| q061 | 0 | 0 | 1 | 否 | tp4056.pdf: TP4056 输入断电 输入电压低于电池电压 电池端消耗电流 上限 反向电流; C2827823_有刷直流电机驱动芯片_AT8236_规格书_WJ308316.PDF: AT8236 IN1 IN2 0V VM 休眠电流 最大值 |
| q062 | 1 | 1 | 1 | 否 | C725791_电池管理_TP4057_规格书_WJ1799239.PDF: TP4057 comparator 延迟时间 瞬态负载 充电周期提前终止; tb6612.PDF: TB6612FNG θj-a 热阻 IC only 条件 |
| q063 | 1 | 1 | 1 | 否 | STM32WB.pdf: STM32WB HSI48 PT jitter Paired transition jitter Accumulated jitter on 56 cycles VDD=3 V TA=-40 to 125 °C; C784817_姿态传感器-陀螺仪_LSM6DSRTR_规格书_WJ00130.PDF: LSM6DSRTR MAG_SI_XX_H Soft-iron correction row1 col1 coefficient MSbyte default value |
| q064 | 1 | 1 | 0 | 否 | mspm0g3507.pdf: MSPM0G3507 STOP2 模式 异步请求边沿 到 第一个 32MHz MCLK 边沿 延迟时间; ICM-42688-P_规格书_WJ56255.PDF: ICM-42688-P 4-Wire SPI 24-MHz SCLK low period |
| q065 | 0 | 0 | 0 | 否 | esp32-c3.PDF: ESP32-C3 电气特性 相邻信道选择性 C/I F = F0 + 2 MHz 典型值 dB; C2847467_3D磁传感器_QMC5883P_规格书_WJ90930.PDF: QMC5883P I2C 传输 应答时钟周期 高电平 数据线未拉低 发送方 识别 |
| q066 | 1 | 0 | 0 | 否 | Espressif-esp32-s3-wroom-1_wroom-1u.pdf: ESP32-S3-WROOM-1 Bluetooth LE 125 Kbps receiver sensitivity typical 30.8% PER dBm; aht20.pdf: AHT20 I2C 高速模式 时钟频率 最大值 KHz |
| q067 | 1 | 0 | 0 | 否 | stc32g-cn.pdf: STC32G ADC 静态特性表 ADC通道等效电阻 数值; ina333.pdf: INA333 input impedance input resistance |
| q068 | 1 | 0 | 1 | 否 | C784817_姿态传感器-陀螺仪_LSM6DSRTR_规格书_WJ00130.PDF: LSM6DSR MAG_SI_XZ_L 寄存器 MAG_SI_XZ_[7:0] 软铁校正系数 LSbyte 默认值; C725791_电池管理_TP4057_规格书_WJ1799239.PDF: TP4057 输入掉电 输入电压低于电池电压 关断模式 电池端消耗电流 小于 |
| q069 | 0 | 0 | 0 | 否 | ICM-42688-P_规格书_WJ56255.PDF: ICM-42688-P 3-wire SPI timing characterization conditions VDD voltage; tps62840.pdf: TPS62840 PFM/PWM Operation 最高 VIN 电压 |
| q070 | 1 | 1 | 0 | 否 | C2847467_3D磁传感器_QMC5883P_规格书_WJ90930.PDF: QMC5883P VDD 供电范围 上电复位 等待模式 POR; tps63020.pdf: TPS63020 buck-boost overlap control 两个斜坡 间隙 无开关活动 调整 |

### 7.3 结论与按 §4.3.2 的处理

- **门禁判定：未通过**（5 项中 2 项未达：`full_hit@5` 11/20 < 12；gold-quote 2/2 9/20 < 11；回退 1/20、基线跌回 1 题、非 multi 一致性 3 项通过）。
- 按 §4.1/§4.3.2：**不运行全量 120 题**，端到端主指标与护栏不适用（无 `eval_results.jsonl`/`eval_summary.json`/`report.md`）；不调提示词/参数、不改阈值、不复试。
- 恢复与清理：保存改动 diff 到 `h4_changes.diff`；用仓库外临时副本将 `ask.py`、`retriever.py` 原样恢复并复核 sha256 回到改动前值（见 7.4）；删除 `tests/test_h4_subquery.py`；保留 `experiments/h4_subquery/` 下 `gate.py`、`gate_results.json`、`gate_stdout.log`、`h4_changes.diff`、`README.md`。恢复后 7 个冻结文件 sha256 全部与 §2.1 一致，pytest 419 passed / 1 skipped。

### 7.4 改动前后 sha256 记录

| 文件 | 改动前（最终恢复后） | 改动存在期间（仅用于门禁） |
|---|---|---|
| `real_datasheet_qa/ask.py` | `61531b4220a79f537c3ea4a2d970007f25d5e406de33486404a513df11aabd01` | `2e50ae2d2e9917a7313f3c5bd52ab149adaac716c7e63e1b0ed70e76dbdd79a4` |
| `real_datasheet_qa/retriever.py` | `7d45e9290a34d3d8079e0d5c40ef9ec47725db974499d88dfde466f66acb3068` | `ce37b98fe3bc1836ebc991b9aa6f5879248514a90540c2ab911a51cd88148492` |

