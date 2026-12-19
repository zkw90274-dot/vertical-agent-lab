# Week 05：Datasheet 解析与索引

**目标**：把 PDF Datasheet 变成可检索、可引用页码的知识库。

## 交付物

- ingest.py：解析文本/表格/页码
- index/：BM25 + 向量混合索引
- retrieval_eval.md：20 条检索测试

## 验收标准

- [ ] top-5 包含正确页码 ≥80%
- [ ] 每条结果有文档名 + 页码
- [ ] 表格内容没有被整段丢掉

## 参考实现（建议先自己写一遍，再看）

- `rag.py`：PDF/文本解析、按页保留页码、章节切分、分块（默认 500 token / 70 overlap，按空白分词近似）、本地 BM25 + HashingEmbedder 混合检索、二阶段 rerank、引用格式
- `ingest.py`：建索引，输出 `index/chunks.jsonl` 和 `index/manifest.json`
- `retrieval.py`：查询并打印 `[文档 p.页码 §章节]` 引用
- `eval_retrieval.py`：20 条查询的 top-1/top-5/MRR 评测，生成 `retrieval_eval.md`
- `sample_docs/`：3 份合成 Datasheet（TPS54331、STM32F103、errata），用于离线演示
- `retrieval_queries.jsonl`：20 条英文查询 + 期望文档/页码/关键词
- `tests/test_week05_rag.py`：14 条离线测试，不联网

```bash
# 1) 建索引（sample_docs 是 txt；真实 PDF 把 --docs 指到你的目录）
python week05/ingest.py

# 2) 查询
python week05/retrieval.py "TPS54331 input voltage range"
python week05/retrieval.py "STM32F103 ADC resolution" --top-k 3 --json

# 3) 评测
python week05/eval_retrieval.py
```

示例结果（20 条查询）：

- top-1 准确率 **65%**
- top-5 准确率 **95%**
- MRR **0.79**

其中 `q09`（“maximum clock frequency” 对 “72 MHz”）是 MISS：离线 HashingEmbedder 只做词面匹配，不理解同义改写。这正是生产环境要换真实 embedding / cross-encoder reranker 的原因。

### 真实 PDF 与生产化

- 解析 PDF 需要安装 `pip install -r requirements-rag.txt`（PyMuPDF）；示例用 `.txt` 是为了离线可跑。
- `parse_pdf_file` 会保留页码，并尽力抽取表格（`page.find_tables()`），表格以 `[TABLE]` 文本块进入索引。
- 默认 HashingEmbedder **不是语义模型**，只用于跑通混合检索管线；生产请替换为真实 embedding API/模型。
- 生产建议：真实 embedding + 向量库（Chroma/FAISS/托管搜索）+ cross-encoder reranker + 权限过滤。
- 真实 Datasheet 是英文；中文查询需要翻译层或多语言 embedding，否则 BM25 词面匹配会很差。
- 来源 URL 可用 `--sources sources.json` 传入，格式：`{"tps54331_datasheet.txt": "https://..."}`。

## 工作区

本周代码放在 `week05/`。公共代码放 `shared/`。

详细任务与常见坑见 `../docs/PLAN.md` 的 Week 5。

> 先写测试/评测，再写实现；每周日更新 `../docs/LOG.md`。
