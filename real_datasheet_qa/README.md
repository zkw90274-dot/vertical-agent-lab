# EE-Datasheet-QA v0.1（真实数据手册问答）

在本地 **30 份真实电子元器件数据手册**（2527 页、约 352 万字符）上做的「BM25 检索 + 引用校验问答 + 可复现评测」最小闭环：

- 语料：MCU/无线、传感器、模拟/信号链、电源/电池、音频、接口/显示、电机驱动 7 类共 30 份去重可读 PDF（见 `manifest.json`）。
- 检索：逐页抽文本 → 500–800 字符分块 → BM25（英文/数字词元 + 中文 bigram），无向量库。
- 问答：本地 Magpie 网关的蚂蚁数科模型（`shared.llm.LLMClient`）；每个引用 `quote` 必须是所引页抽取文本的子串（空白不敏感匹配后回填页面精确切片），否则丢弃引用；没有可核验引用就拒答。
- 评测：120 题（50 simple / 20 multi_hop / 20 table_timing / 30 unanswerable）+ 退化基线（echo question，不调模型）+ 逐题结果 JSONL + 报告 Markdown。

## 数据政策（重要）

- **PDF 原件是第三方版权文档，不进入仓库**（`.gitignore` 已有 `*.pdf`）。仓库只提交：`manifest.json`（文件名 / sha256 / 页数 / 字符数 / 短标题 / 分类）、`questions.jsonl` 中带页码的短 `quote`、以及评测与报告。
- PDF 以只读方式从**本地目录**读取，路径通过 `--pdf-dir <PDF_DIR>` 或环境变量 `DATASHEET_PDF_DIR` 传入；**提交的文件不记录本机个人路径**。
- 派生索引（`pages.jsonl`、`chunks.jsonl`、`bm25.json`、`index_meta.json`）写到根目录 `index/real_datasheet/`（已被 `index/*` 忽略），不提交。
- 不调用外部服务；LLM 只走本地网关（`.env` 里的 `LLM_BASE_URL`），不打印 `.env` 任何值。

## 目录

| 文件 | 作用 |
|---|---|
| `manifest.json` | 30 份入选文档元数据 + 21 条 excluded（含原因） |
| `ingest.py` | PyMuPDF 逐页抽文本、分块、BM25 建索引到 `index/real_datasheet/` |
| `retriever.py` | 载入索引，`query -> top-k chunks`（doc/page/score/text/citation） |
| `ask.py` | 检索 → LLM → JSON 答案 + 引用子串校验 → 可答/拒答 |
| `questions.jsonl` | 120 题题库（9 个字段，见下） |
| `build_questions.py` | LLM 起草 + 机器校验生成题库（seed=20261220） |
| `questions_provenance.json` | 题库 provenance（模型、时间、配额、拒绝原因、抽检修正） |
| `verify_questions.py` | 校验 schema / 配额 / quotes 精确子串 / 去重 / 关键词约束 |
| `eval.py` | 真实全量评测；`--dry-run` 不调 LLM；`--limit`；`--report-only` 重建报告 |
| `baseline.py` | 退化基线：把问题原样当答案，复用 `eval.score_answer` |
| `report.md` | 真实全量结果 + baseline 对比 + 失败例 + 失败分析 |
| `baseline_report.md` / `baseline_summary.json` | 退化基线报告与汇总 |
| `eval_results.jsonl` / `eval_summary.json` | 逐题结果（数字可回溯）与汇总/元信息 |
| `failure_analysis.md` | 基于逐题结果整理的失败根因分析（被 `report.md` 第 6 节引用） |

## 30 份选取与 excluded 摘要

本地目录共 **51 个文件**，按 sha256 去重后 **49 份**；其中 2 份无文本可抽（扫描件），1 份是 RoHS 认证资料、2 份是同型号/同系列重复或配额取舍。最终入选 30 份：

| 类别 | 数量 | 文档 |
|---|---|---|
| MCU/无线 | 5 | STM32WB、MSPM0G3507、ESP32-C3、ESP32-S3-WROOM-1/1U、STC32G（中文） |
| 传感器 | 6 | BMI270（Rev 1.5）、BMI088、LSM6DSRTR、ICM-42688-P、QMC5883P、AHT20（中文） |
| 模拟/信号链 | 2 | INA333、LT3092 |
| 电源/电池 | 5 | TP4056、TP4057、TPS62840（中文）、TPS63020（中文）、TL431 |
| 音频 | 6 | ES8316、ES7210、WM8978、MAX97220、PCM5102A（中文）、SPH0641LU4H-1 |
| 接口/显示 | 4 | CH340N（中文）、SIT65HVD230（中文）、TXS0104E（中文）、SSD1315 |
| 电机驱动 | 2 | AT8236（中文）、TB6612FNG |

excluded（21 条 = 19 份去重后文档 + 2 个重复文件）：`TP4057.pdf` / `tps63021.pdf` 与入选文件 sha256 相同；`bmp280.pdf`（49 页）与 `XL7EL89CKI-111YLC-32M.pdf`（1 页）抽取文本为 0 字符（疑扫描件）；`C3020408_...ROHS认证...PDF` 为认证资料而非数据手册；`BMI270.pdf` 为入选 BMI270（Rev 1.5）的旧版 Rev 1.3；其余 15 份按类别配额排除（同系列/同类已有覆盖）。完整清单与原因见 `manifest.json` 的 `excluded`。

## 复现步骤（约 30 分钟；其中建题约 12 分钟、评测约 5.5 分钟）

前置：Python 3.11 + `.venv` 已安装 `requirements-dev.txt` 与 `requirements-rag.txt`（含 `pymupdf`）；`.env` 已指向本地 Magpie 网关与 Ant 模型（`.env.example` 说明字段，不要把 `.env` 提交）。

```bash
# 1) 建索引：30 份、2527 页、5940 chunks，约 6 秒（校验每份 PDF 的 sha256）
python real_datasheet_qa/ingest.py --pdf-dir <PDF_DIR>
#    或 DATASHEET_PDF_DIR=<PDF_DIR> python real_datasheet_qa/ingest.py

# 2) 校验题库（120 题、配额、110 条 gold_quotes 精确子串、去重）— 约 1 秒
python real_datasheet_qa/verify_questions.py

# 3) 离线评测预检（不调 LLM）
python real_datasheet_qa/eval.py --dry-run

# 4) 退化基线（不调 LLM，top-1 必须 < 30%）
python real_datasheet_qa/baseline.py

# 5) 真实全量评测（120 题，调用本地网关，约 5.5 分钟，约 $0.06）
python real_datasheet_qa/eval.py

# 6)（可选）重新生成题库：AI 起草 + 机器校验，约 11.6 分钟、约 $0.07
python real_datasheet_qa/build_questions.py

# 7)（可选）只重建 report.md（不调 LLM）
python real_datasheet_qa/eval.py --report-only

# 8) 单题交互
python real_datasheet_qa/retriever.py "TP4056 最大充电电流" -k 5
python real_datasheet_qa/ask.py "What is the maximum charging current that the TP4056 supports?"
```

`ingest.py` 的 `--only-manifest` 是默认行为（只索引 manifest 的 30 份）；PDF 目录缺失或 sha256 不匹配会直接报错退出。测试离线运行：`pytest tests/test_real_datasheet_qa.py`（依赖真实 PDF 的测试在目录不存在时自动 skip）。

## 题库 120 题：来源与校验

- **构成**：50 simple / 20 multi_hop / 20 table_timing / 30 unanswerable；作答类 90 题覆盖全部 30 份文档；multi_hop 全部跨 2 份文档（`gold_pages` 去重后最少 2 个 `(doc,page)`）。
- **字段**：`id, type, question, expected_docs, gold_pages, gold_quotes, expected_keywords, should_refuse`。其中 `gold_pages` 为 `[{"doc","page"}]`，`gold_quotes` 为 `[{"doc","page","quote"}]`。
- **生成方式**：`build_questions.py`（seed=20261220）确定性地抽取候选 chunk（跳过目录页/修订记录/低信息量页），由本地 Ant 模型 `maas-api-antdigital/deepseek-v4.1-flash-1214` 起草问题 + 逐字引文 + 关键词；共 124 次 LLM 调用、$0.0661、697 s（详见 `questions_provenance.json`）。
- **机器校验**（`verify_questions.py`，exit 0）：
  - 题库 120 条、类型配额精确、id 唯一、问题文本与近重复检查；
  - 110/110 条 `gold_quotes` 是所标页抽取文本的**精确子串**（其中 20 条 multi_hop 题各 2 条）；
  - 每个 `expected_keywords` 逐字出现在同题 gold quote 中，且不出现在问题文本中（防止退化基线白捡）；
  - 每个 gold quote 对应 `gold_pages` 中声明的 `(doc, page)`；
  - 不可答题 30 条：20 条语料外器件（型号在 30 份文档全文中 0 次出现）+ 10 条语料内器件的“不存在的属性”模板（单价/库存/现货/交期/报价/批发/含税等词在语料全文中 0 次出现）。
- **诚实声明**：题库为 **AI 起草 + 机器验证，未人工逐条复核**。作者对 120 条做了通读抽查，只改写了 3 条泄露“片段A/B”措辞的问题文本（q013/q066/q069，未改 gold/关键词），记录在 `questions_provenance.json` 的 `spot_check_corrections`。抽查发现的已知题库瑕疵：个别 `expected_keywords` 含额外条件（如 q039 把 PLL 模式的 ±1% 也设为必需关键词），以及个别表格题依赖 PyMuPDF 表格抽取顺序（如 q085 的重充延时表）。

## 评分口径

- **可答题答案准确率**：`未拒答 ∧ expected_keywords 全部出现在答案中 ∧ 至少一条引用通过原文子串校验`。关键词比对做拼写归一（大小写、空白、Ω/Ω、µ/μ、℃/°C 等），仍是子串匹配。
- **引用有效率**：通过校验的引用数 / 模型给出的引用数（含被丢弃的）；`eval.py` 会独立复核返回的引用。
- **拒答准确率**：不可答题中 `refused=true` 的比例；**过度拒答率**：可答题中 `refused=true` 的比例。
- **检索 recall@k**：可答题上，chunk 级 = top-k 命中的 gold `(doc,page)` 占该题 gold 页比例的平均；文档级 = top-k 命中的 `expected_docs` 比例的平均；另报 `hit@k`（至少命中一页）与 `full_hit@k`（多跳全命中）。
- **平均延迟**：单题端到端 = 检索 + LLM 调用；**成本**：按网关 `/v1/models/<id>` 的 `pricing.prompt/completion`（×1e6 = USD/1M tokens）计。
- **退化基线**：不检索、不调模型，`answer = question`、`sufficient=true`、无引用，走同一个 `eval.score_answer`。

## 实测结果（真实全量，2026-12-20 UTC）

模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`，temperature=0，top-k=5，120 题，墙钟 **320.9 s**，总成本 **$0.0587**（227,463 prompt tokens / 40,885 completion tokens，计价 $0.15 / $0.6 每 1M），平均延迟 **2552 ms**（中位 1987，P95 4928），检索平均 **2.1 ms**。

| 类型 | N | 答案准确率 | 拒答准确率 | 过度拒答率 | 引用有效率 | chunk recall@1 | chunk recall@5 | doc recall@1 | doc recall@5 |
|---|---|---|---|---|---|---|---|---|---|
| simple | 50 | 56.0% (28/50) | — | 28.0% | 100% (41/41) | 0.540 | 0.660 | 0.680 | 0.780 |
| multi_hop | 20 | 5.0% (1/20) | — | 95.0% | 100% | 0.200 | 0.325 | 0.225 | 0.375 |
| table_timing | 20 | 65.0% (13/20) | — | 30.0% | 93.3% (14/15) | 0.700 | 0.800 | 0.800 | 0.800 |
| unanswerable | 30 | — | 100% (30/30) | — | — | — | — | — | — |
| **全部可答** | 90 | **46.7% (42/90)** | — | **43.3% (39/90)** | **98.4% (61/62)** | **0.500** | **0.617** | **0.606** | **0.694** |

- 退化基线：可答 top-1 **0.0% (0/90)**，不可答拒答 0%，引用 N/A → **满足 top-1 < 30%**（`baseline_report.md`）。
- 模型调用失败 1/120（q085：推理内容耗尽 `max_tokens=3000`，网关返回空 content）；解析失败 0。
- 失败根因分布（48 道可答失败）：BM25 未命中 gold 页 28；多跳缺一跳导致拒答 13（`full_hit@5` 仅 0.05）；关键词字面/出题歧义 6；模型调用失败 1。详见 `report.md` 与 `failure_analysis.md`。

## 诚实局限

1. **从合成数据到真实数据的第一版**：此前 Week 5/6 示例用合成样例 Datasheet；本项目首次在真实 PDF（含扫描件排除、重复文件去重）上验证，结论只代表这 30 份文档与这套 BM25 配置。
2. **AI 起草题库、未人工逐条复核**：问题、gold quote、关键词均由模型起草 + 机器校验；抽检发现了个别关键词过严/带歧义（见上），会让准确率偏低。
3. **BM25 非语义、中文问句对英文手册天然吃亏**：中文 bigram 只在 4 份中文手册里出现，常把中文文档顶到英文手册前面；型号变体（LSM6DSRTR vs LSM6DSR、TPS6302x）和正文页缺少型号名也会漏召回。
4. **多跳与单轮 top-5 不匹配**：两跳证据竞争 5 个 chunk 预算，20 题里只有 1 题两跳全命中；严格拒答策略把“只答一半”变成过度拒答（43.3%）。
5. **表格抽取噪声**：PyMuPDF 的纯文本模式会打散表格列/行（如 TPS62840 应用图、TP4057 延时表），部分 gold quote 语义对齐但可读性差，个别题依赖抽取顺序。
6. **引用校验只验证“逐字子串”，不验证“语义蕴含”**：引用通过校验不代表模型结论一定被 quote 支持；已通过拒答策略降低风险，但未做蕴含判定。
7. **Unicode 异体字严格匹配**：`Ω`（U+03A9）与 `Ω`（U+2126）视为不同字符，本次导致 1 条合法引用被拒并降级为拒答；空白（含中文换行）已做到不敏感。
8. **不可答题偏易**：30 条以语料外器件和不存在属性为主，未覆盖“语料内有相似器件需辨别”的对抗性不可答问题。
9. **单次运行、小样本**：120 题（可答 90）只跑了一次；temperature=0 但网关输出并非严格确定（两次运行总成本 0.0563 vs 0.0587）。
10. **索引不在仓库**：`index/real_datasheet/` 被 gitignore，克隆后必须自己跑 `ingest.py` 才能 `verify_questions.py`（子串校验）和 `eval.py`；无 PDF 时 `verify_questions.py --no-substrings` 只能做 schema/配额校验。
