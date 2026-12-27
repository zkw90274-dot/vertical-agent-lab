# EE-Datasheet-QA v0.1（真实数据手册问答）

在本地 **30 份真实电子元器件数据手册**（2527 页、约 352 万字符）上做的「BM25 检索 + 引用校验问答 + 可复现评测」最小闭环：

- 语料：MCU/无线、传感器、模拟/信号链、电源/电池、音频、接口/显示、电机驱动 7 类共 30 份去重可读 PDF（见 `manifest.json`）。
- 检索：逐页抽文本 → 500–800 字符分块 → BM25（英文/数字词元 + 中文 bigram），无向量库；问题命中 manifest 型号/标题时先做**型号实体路由**（单文档内 BM25，或多文档按首条命中分数轮询交织），未命中回退全局 BM25；多文档（≥2 个命中型号）在路由之上走 P1 round-2 检索（`retrieval_v3.py`：基线锚定 + 缺失聚焦页补位，2026-12-24 门禁通过并接入）。
- 问答：本地 Magpie 网关的蚂蚁数科模型（`shared.llm.LLMClient`）；每个引用 `quote` 必须是所引页抽取文本的子串（先做 **Unicode 兼容归一**（Ω/Ω、µ/μ、℃/°C 等）再空白不敏感匹配，命中后回填 `page_text` 原文精确切片），否则丢弃引用；没有可核验引用就拒答。H5 提示词要求逐小问作答、保留原文英文术语/标签/数值单位写法；H6 答案调用 `max_tokens` 默认 4096。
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
| `retriever.py` | 载入索引，`query -> top-k chunks`（doc/page/score/text/citation）；含 manifest 型号实体路由（H3）；多文档分支接入 P1 round-2 检索（`retrieval_v3.py`，2026-12-24） |
| `common.py` | 文本归一（`match_text`）与引用原文定位（`locate_quote`：H2 起 Unicode 兼容归一后空白不敏感子串，返回原文精确切片） |
| `ask.py` | 检索 → LLM → JSON 答案 + 引用子串校验 → 可答/拒答 |
| `web_app.py` | **浏览器版阅读台（主界面）**：FastAPI 应用 + 服务层（`WebService` / `HistoryStore` / 提示词增强 / 掩码设置 / 页上下文 / SSE）；`python real_datasheet_qa/web_app.py` 在 `127.0.0.1:8765` 启动 |
| `web/` | 浏览器版原生前端：`index.html`（SVG 图标与骨架）、`styles.css`（Claude 风格暖纸明暗主题，无外部资源）、`app.js`（状态机、SSE、引用侧栏、提示词增强预览、评测/设置渲染、hash 深链） |
| `tern_app.py` | 可选 Tern 控制台回退（TSP 屏幕应用：问答 / 评测 / 配置页；复用 `ask.answer_question` 与已提交的评测摘要；配置页写入 `.env`；非 Tern 环境回退纯文本；与 Web UI 共用 `index/recent_qa/history.json`） |
| `agent_runtime.py` | P1 薄 AgentRunner + 只读本地工具（预算、工具校验、熔断/隔舱、trace 脱敏；未接入默认问答路径） |
| `support_check.py` | P1 claim 级支持校验（确定性 checker v2；H6 与 2026-12-24 新快照离线复核与拒答策略模拟；未接入默认问答路径） |
| `retrieval_hybrid.py` | P2 混合检索消融（BM25 + dense RRF、页扩展、embedding 余弦重排；门禁未通过，未接入默认检索） |
| `retrieval_v2.py` | P1 确定性多跳检索 round 1（实体锚定、2 轮上限补证、页/表扩展；门禁未通过，未接入默认检索） |
| `retrieval_v3.py` | P1 多跳检索 round 2（基线锚定 + 缺失聚焦页补位，无兄弟扩展；门禁通过，已接入 `retriever.py` 多文档分支） |
| `retrieval_hybrid_v2.py` | P2 混合检索 round 2（Qwen3 指令化查询 embedding + 重复页槽位 dense 页补位；门禁通过，未接入默认检索） |
| `questions.jsonl` | 120 题题库（9 个字段，见下） |
| `build_questions.py` | LLM 起草 + 机器校验生成题库（seed=20261220） |
| `questions_provenance.json` | 题库 provenance（模型、时间、配额、拒绝原因、抽检修正） |
| `verify_questions.py` | 校验 schema / 配额 / quotes 精确子串 / 去重 / 关键词约束 |
| `eval.py` | 真实全量评测；`--dry-run` 不调 LLM；`--limit`；`--report-only` 重建报告 |
| `baseline.py` | 退化基线：把问题原样当答案，复用 `eval.score_answer` |
| `report.md` | 真实全量结果 + baseline 对比 + 失败例 + 失败分析 |
| `baseline_report.md` / `baseline_summary.json` | 退化基线报告与汇总 |
| `eval_results.jsonl` / `eval_summary.json` | 逐题结果（数字可回溯）与汇总/元信息 |
| `failure_analysis.md` | 基于逐题结果整理的失败根因分析（被 `report.md` 第 6 节引用；正文分析的是 H2/H3 之前的原始基线，文末附 H3 与 H6 之后剩余失败概览） |
| `stats_intervals.py` / `stats_intervals.md` | 从已提交 JSONL 复算 Wilson 95% CI 与配对精确 McNemar（不改评分、不调模型）；R13 新增；`failure_analysis.md` 文末另有 H6 失败→RAG 七类故障点映射 |
| `experiments/` | N1 预注册实验产物：`h1_quota/`（门禁失败，未调 LLM）、`h2_unicode/`（通过）、`h3_entity_routing/`（未通过（部分达成），保留）、`h4_subquery/`（门禁未过，代码已恢复）、`h5_grounded_format/`（未通过（部分通过），保留）、`h6_max_tokens/`（当前默认流程结果，未通过（部分通过），保留）；P1/P2 新增：`p1_runtime/`（AgentRunner 报告）、`p1_claim_support/`（claim 支持校验离线报告与 AI 辅助金标）、`p2_hybrid/`（混合检索消融，门禁未通过）、`p1_multihop/`（确定性多跳检索 round 1 门禁，未通过、未集成）、`p1_multihop_round2/`（round 2 门禁，通过）、`p1_multihop_round2_full/`（接入后全量 120 题端到端结果）、`p2_hybrid_round2/`（P2 round 2 门禁，通过）、`p1_claim_support_round2/`（claim checker v2 新快照策略复核） |
| `tests/test_locate_quote.py` | H2 引用校验归一测试（7 项，仓库根 `tests/`） |
| `tests/test_retriever_routing.py` | H3 型号实体路由测试（12 项，仓库根 `tests/`） |
| `tests/test_tern_app.py` | Tern 控制台离线测试（64 项：数据加载、草稿编辑、键盘与取消、工作线程、居中版心与示例数字键、内嵌提交/清空动作、受控披露与 `d`、评测当前行、视图与 reconcile、配置表单/校验/保存/测试连接/隐藏密钥/二次 Esc 确认、焦点节点派生 id、点击外部失焦与按键门控、示例点击保持焦点、配置字段焦点切换/失焦/Tab 恢复、抽屉关闭恢复焦点；P0 新增五类状态分类与文案、引用选中/原文抽屉/高亮/被拒原因、最近问答持久化与清空、Markdown 导出、防覆盖提示、错误提示分类、浮层 reconcile；P1/P2 新增加载阶段四阶段进度与慢等待提示、评测页 H5→H6 分段对照；未装 `tern-sdk` 时整体 skip） |
| `tests/test_web_app.py` | 浏览器版后端离线测试（22 项：增强 JSON 解析与失败、公共结果五态、设置校验/掩码/不泄露 Key/保存与探测、历史持久化、页上下文定位、评测读取、HTTP 路由与静态资源、/api/ask SSE 阶段与错误、同源 Origin 拒绝、回环地址绕过代理识别；未装 fastapi/uvicorn 时整体 skip） |
| `tests/test_agent_runtime.py` | P1 AgentRunner 离线测试（49 项：预算上限、工具契约与参数校验、只读约束、熔断/隔舱、trace 脱敏、降级；无 LLM 调用） |
| `tests/test_support_check.py` | P1 claim 支持校验测试（19 项：claim 切分、锚点提取、支持判定、策略模拟、LLM 裁判解析；checker v2 斜杠成对标识符与通用大写词 2 项） |
| `tests/test_retrieval_hybrid.py` | P2 混合检索消融测试（5 项：RRF 融合、字段解析与 embedding 客户端缓存/鉴权） |
| `tests/test_retrieval_v3.py` | P1 round-2 多跳检索测试（5 项：锚保护、聚焦页补位、无兄弟扩展、单文档回退、确定性、`retriever.retrieve` 多文档委派） |
| `tests/test_hybrid_round2.py` | P2 round-2 混合检索测试（5 项：重复页槽位 dense 页补位、无槽位/页已存在不变、确定性、查询指令与向量归一） |
| `tests/test_n1_stats_intervals.py` | N1 统计区间/配对检验复算测试（4 项） |
| `docs/literature/` | N1 文献笔记与预注册（仓库根 `docs/`）：`n1-retrieval-notes.md`（定向文献）、`n1-gap-research.md`（GitHub+论文缺口检索，H4/H5 草案）、`n1-preregistration.md`（H1/H2）、`n1-preregistration-h3.md`（H3）、`n1-preregistration-h4.md`（H4）、`n1-preregistration-h5.md`（H5）、`n1-preregistration-h6.md`（H6）、`n1-holdout-v0.2-protocol.md`（v0.2 留出集与人工复核协议草案，未造题）、`n1-v0.1-keyword-review.md`（H6 关键词未命中 8 题复核）、`n1-preregistration-p1-claim-support.md`（P1 claim 支持校验）、`n1-preregistration-p2-hybrid.md`（P2 混合检索）、`n1-preregistration-p1-multihop.md`（P1 多跳检索 round 1）、`n1-failure-attribution-p1p2.md`（P1/P2 失败归因与修复分析）、`n1-preregistration-p1-multihop-round2.md`（P1 多跳检索 round 2）、`n1-preregistration-p1-claim-support-round2.md`（P1 claim 支持 round 2）、`n1-preregistration-p2-hybrid-round2.md`（P2 混合检索 round 2） |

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

# 7b) 统计区间与配对检验复算（不调 LLM；写 stats_intervals.md）
python real_datasheet_qa/stats_intervals.py

# 8) 单题交互
python real_datasheet_qa/retriever.py "TP4056 最大充电电流" -k 5
python real_datasheet_qa/ask.py "What is the maximum charging current that the TP4056 supports?"

# 9) N1 预注册实验（独立输出路径，不覆盖基线 report.md / eval_results.jsonl / eval_summary.json）
#    H3 零成本检索门禁（不调 LLM）
python real_datasheet_qa/experiments/h3_entity_routing/gate.py
#    H3 全量 120 题（约 6.7 分钟）
python -u real_datasheet_qa/eval.py \
  --results real_datasheet_qa/experiments/h3_entity_routing/eval_results.jsonl \
  --summary real_datasheet_qa/experiments/h3_entity_routing/eval_summary.json \
  --report  real_datasheet_qa/experiments/h3_entity_routing/report.md > real_datasheet_qa/experiments/h3_entity_routing/run.log 2>&1
#    H2 全量命令见 experiments/h2_unicode/README.md（在 H3 改动前于基线上运行）；H1 门禁已失败并回退，产物见 experiments/h1_quota/
#    H5 全量命令见 experiments/h5_grounded_format/README.md；H6 全量命令见 experiments/h6_max_tokens/README.md（当前默认流程，约 6.9 分钟）
#    H4 门禁已未通过、代码已恢复（重跑 gate.py 需 H4 改动存在）；门禁记录见 experiments/h4_subquery/
```

`ingest.py` 的 `--only-manifest` 是默认行为（只索引 manifest 的 30 份）；PDF 目录缺失或 sha256 不匹配会直接报错退出。测试离线运行：`pytest tests/test_real_datasheet_qa.py`（依赖真实 PDF 的测试在目录不存在时自动 skip）。

## 芯典 · 浏览器版阅读台（主界面，外部访问）

主界面已从 Tern 迁到浏览器并更名为「芯典」：FastAPI 提供本机 HTTP API 与静态资源，前端是零构建的原生 HTML/CSS/JS（无 npm、无外部字体/CDN）；桌面快捷方式「芯典 阅读台」通过 `scripts/launch_web.py` 隐藏启动服务并打开浏览器。视觉语言参考 Claude 官网的暖纸排版（衬线标题 + 陶土色 accent + 安静的分隔线），交互结构参考 Alma / Kettu 的侧边栏 + 主会话 + 证据侧栏。实现不改变 `ask.py` 的检索、引用校验与评测口径。

```bash
pip install -r requirements-web.txt          # fastapi / uvicorn（requirements-all.txt 亦包含）
python real_datasheet_qa/web_app.py          # 启动并自动打开 http://127.0.0.1:8765/
python real_datasheet_qa/web_app.py --port 8765 --no-browser
python real_datasheet_qa/web_app.py --k 5 --max-tokens 4096 --index index/real_datasheet
```

- **外部访问与安全边界**：只依赖浏览器与本机 Python 服务，不需要 Tern；默认只监听 `127.0.0.1`、无鉴权，**请勿暴露公网**。写接口（`PUT/DELETE/POST` 中带 `Origin` 的请求）拒绝跨站来源；API Key 只写不读（`GET /api/settings` 只返回 `api_key_set` 布尔值）；设置页留空 Key 时保留原值。本机回环地址调用 `httpx` 时自动 `trust_env=False`，避免系统 `NO_PROXY` 含 `[::1]` 时的端口解析报错（`shared/llm.py` `is_loopback_url`）。
- **三个视图**：问答 / 评测 / 设置（侧边栏切换，支持 `#eval`、`#settings`、`#history=<id>` 深链）。
- **问答**：空闲页 4 条题库示例（单跳 / 多跳 / 表格时序 / 不可答，点击直接提问）；用户气泡右对齐、回答卡按五类状态着色（已回答 / 检索无命中 / 证据不足 / 引用未通过校验 / 解析失败）；加载卡展示 SSE 推来的真实阶段（检索 / 生成 / 校验）与已用时，可停止等待；错误卡显示友好提示、原始细节与重试。
- **引用与证据侧栏**：引用卡片带 S 徽章、文档 · 页码、折叠换行的引文（`flowText` 与 Tern `flow_text` 同语义）；点击打开右侧栏，展示引文与用 `locate_quote` 定位的页内上下文（`<mark>` 高亮）；「运行诊断」展示状态、模型、总/检索/生成耗时、Tokens、成本、检索命中（可看页首文本）、通过/被拒引用（中文原因）、缺失项与 `raw_answer`。
- **最近问答**：与 Tern 共用 `index/recent_qa/history.json`（`{"version": 1, "items": [...]}`，最多 12 条，`index/*` 被忽略）；侧边栏可重开（不重调模型）、单条删除、清空；每条结果显示状态色点与相对时间；导出 Markdown 与复制答案在前端完成（导出文本由服务端 `build_export_markdown` 生成）。
- **评测页**：读取已提交的 `eval_summary.json` / `experiments/*/eval_summary.json`；4 个指标卡（答案准确率、过度拒答率、引用校验通过率、不可答拒答率，带较基线 pp 与方向着色）、H1–H6 对比表、当前摘要的分题型条形；页面明说数字来自已提交实验产物而非实时测量。
- **设置页**：本地路由地址、模型 / 路由组、API Key（密码框，已配置时占位「留空保持不变」）、输入/输出单价与超时；就地校验（复用了 `tern_app.SettingsForm` 的规则），保存原子写回仓库根 `.env` 并 `load_settings(override=True)` 重建客户端；「测试连接」只请求 `GET /models`，不返回也不打印 Key。
- **提示词增强**：输入框「增强提示词」或 `Ctrl/⌘+E`；`POST /api/enhance` 用同一本地网关调模型，要求只改写问题（保留型号/数值/单位/语言，补充使问题明确的限定，不回答、不编造事实），输出 JSON `{enhanced, notes}`（`temperature=0.2`、`max_tokens=512`、`response_format=json_object`）；解析容错（剥离非 JSON 包裹、纯文本回退）并在格式异常时返回 422/502 友好错误。前端显示原问题、增强结果（可编辑）、改动说明、采用/重新增强/放弃；采用后一键撤销恢复原草稿。
- **HTTP 接口（Agent 输入输出口）**：

| 方法与路径 | 输入 | 输出 |
|---|---|---|
| `GET /`、`GET /static/*` | — | 单页应用与静态资源（无外部依赖） |
| `GET /api/meta` | — | 应用信息、模型名、配置/索引就绪、4 条示例、五态文案、阶段文案、校验口径、长度上限 |
| `POST /api/ask` | `{"question": "..."}` | `text/event-stream`：`{"type":"phase","phase":"retrieve/generate/verify/done","detail"}` → `{"type":"result","result":{...含 state/display_answer/citations/hits/trace/export_markdown}}` 或 `{"type":"error","message","detail"}` |
| `POST /api/enhance` | `{"draft": "..."}` | `{original, enhanced, notes[], model, latency_ms}`；空/超长 422，模型失败 502 |
| `GET /api/history` | — | `{items:[{id, saved_at, question, result}]}`（最多 12 条） |
| `DELETE /api/history/{id}`、`DELETE /api/history` | 路径 id | `{ok: true}`；不存在 404 |
| `GET /api/eval` | — | `{history:[{label, short, model, started_at, all, by_type}], current, types}` |
| `GET /api/settings`、`PUT /api/settings` | 表单字段（`api_key` 留空保持） | 掩码后的设置 / `{ok, errors, settings}` |
| `POST /api/settings/test` | 可选表单字段（缺省用已保存设置） | `{ok, message}`（`GET /models` 结果，不含 Key） |
| `GET /api/page?doc=&page=&quote=` | 文档名、页码、引文（可选） | `{doc, page, found, before, match, after, truncated_*}`（引文附近上下文） |

- **图标与启动器**：`web/icon.svg`（页内书页 + 对勾线稿，favicon/品牌标记）、`web/icon.ico`（256/128/64/48/32/16 六尺寸）、`web/icon-256.png`（apple-touch-icon）；`scripts/launch_web.py` 检测本服务是否已运行，未运行则用项目 venv 的 Python 以 `CREATE_NO_WINDOW` 后台启动 `web_app.py --no-browser` 并等待 `/api/meta` 就绪，再打开浏览器；服务已在运行时直接打开浏览器，不重复拉起。
- **截图与验证**：`docs/showcase/web/`（`web-hero.png`、`web-hero-dark.png`、`web-answer.png`、`web-eval.png`、`web-settings.png`，Chrome headless 1440×900 @2x 真实渲染）；2026-12-28 用 Kettu 浏览器完成真实交互验收（提问、引用侧栏、提示词增强采用/撤销、评测、设置测试连接、深色主题）与 22 项离线测试；记录见 `docs/VERIFICATION.md` §29。本轮还修复了网关 `GET /models` 探测（`probe_gateway`）与本机客户端对系统代理环境变量的依赖。

## Tern 交互控制台（可选回退 UI）

用 [Tern](https://github.com/stencil-hq/tern) 1.0.0 的 Tern Surface Protocol 把 N1 问答做成在 Tern 终端里运行的原生界面（`tern-sdk==0.2.0`，Python ≥3.11，仅标准库，MIT）。不改变 `ask.py` 默认流程、评测口径与静态展示页；不安装 Tern 时程序自动回退纯文本。

```bash
pip install -r requirements-ui.txt          # 安装 tern-sdk==0.2.0
# 安装 Tern 1.0.0（Windows PowerShell：irm https://stencil.so/tern.ps1 | iex；macOS/Linux：curl -fsSL https://stencil.so/tern.sh | sh）
python real_datasheet_qa/tern_app.py        # 在 Tern 终端窗格内运行：打开交互控制台
python real_datasheet_qa/tern_app.py --eval # 任意终端：纯文本打印评测概览
python real_datasheet_qa/tern_app.py --question "TP4056 充电电流上限是多少？"  # 任意终端：单问纯文本
```

- **问答页（阅读台，72ch 居中列）**：标题“问数据手册” + 一句说明 + 单环输入条（主按钮“提问”内嵌；空草稿禁用，原生 × 清空）→ 4 条题库示例以 2×2 卡片显示（单跳 / 多跳 / 表格时序 / 不可答；点击或按 1–4 填入不自动提交，填入后提示“已填入 · Enter 提问”）→ 提交后问题以右对齐气泡回显，引文展示把 PDF/模型换行折叠为一段（`flow_text`），加载卡用 skeleton + 计时 + “停止 Esc”（可取消）→ 结果卡按状态语义着色并带中文徽标，按五类状态分开呈现：已回答 / 检索无命中 / 证据不足 / 引用未通过校验（模型给了答案但引用全被拒，不展示编造答案）/ 模型输出无法解析（不再写成“证据不足”）；回答卡正文 66ch，并写明“引用校验（原文子串匹配）：N 通过 / M 被拒”与“通过校验只说明原文已定位，不代表结论一定正确”；调用失败错误卡用等宽 `code` 块保真错误原文，给分类下一步提示并提供“重试 / 打开配置”。
- **引用原文抽屉（P0）**：通过原文校验的引用行可选中（`↑`/`↓` 或点击高亮，`Enter` 或点击打开右侧浮层 `overlay(side="right")`），抽屉显示通过/被拒状态、doc · p.N、引文原文、页面上下文（用 `locate_quote` 定位并以 `mark` 高亮；本地无 PDF 时用索引 `page_text`，无页上下文则明说）、被拒原因与解释；`Esc` 关闭；被拒引用需先按 `d` 展开（表中行可选中），选中后同样可开抽屉。
- **最近问答与导出（P0）**：顶栏右侧“最近问答（N）”打开本地浮层（最多 12 条，`--history-dir` 可改，默认 `index/recent_qa/history.json` 已被 `.gitignore` 的 `index/*` 忽略；“清空全部”需二次确认）；`↑↓`/Enter 重开旧结果（不重新调模型，标注“本地记录”）；可导出 Markdown 到 `index/recent_qa/exports/`（含问题、状态、答案、精确引文与页码、被拒引用与原因；不含密钥/本机路径）；结果页再次提问前提示“新提问将替换当前结果；上一结果保存在「最近问答」”；`--history-dir ""` 可关闭本地历史。
- **加载进度与评测对照（P1/P2）**：加载卡显示四阶段徽标（检索 / 生成 / 校验 / 完成，✓/●/○，不伪造百分比进度条），超过 10 秒显示慢等待提示（`role=loading-hint`）；评测页用分段控件切换「H6 分题型 / 对照 H5 → H6」（`c` 键切换），数据来自已提交的 `eval_summary.json`。
- **受控披露**：被拒引用与“检索命中 + 处理流程”默认折叠（点击或 `d`，草稿为空时生效）。
- **评测页（104ch 居中工作区）**：统计条（当前默认 H6：准确率 68.9%、过度拒答 21.1%、不可答拒答 100%、引用有效率 97.89%；仅过度拒答 warning）、当前分题型表、原始基线→H2→H3→H5→H6 历程表（当前 H6 行 `selected`，历程与说明保持可见；全部从已提交的 `eval_summary.json` 读取，不硬编码数字）；统计条只出现在本页。
- **按键**：`Enter` 提问 / 保存（结果页且草稿为空时打开当前选中引用的原文抽屉）；`↑`/`↓` 在结果页切换引用（展开被拒引用后包含被拒行）、在历史浮层切换记录；`Tab` 在问答/评测页切换视图、在配置页切换字段；`1–4` 在空闲页填入示例、`d` 在结果页展开/收起明细（草稿非空时让位给文本输入）；`Esc` 依次关闭抽屉 / 取消进行中的请求 / 清空草稿 / 取消引用选中（不会退出），历史浮层中 `Esc` 关闭浮层，配置页有未保存修改时首次 `Esc` 显示“确认离开？”，再按才返回问答并保留草稿；`Ctrl+T` 测试连接；`Ctrl+C`/`Ctrl+D` 退出。
- **焦点与失焦**：输入框按 Tern 派生节点 id 获得焦点（聚焦环 + 闪烁光标）；点击输入框外空白/其他控件后失焦（光标隐藏、聚焦环消失），失焦时字母/Backspace 等文本键不改草稿或配置字段；再次点击输入框恢复焦点；示例卡片点击填入后保持输入框焦点（按 `1–4` 填入同样聚焦）；配置字段点击/`Tab` 切换焦点；引用原文与最近问答浮层点击外部或 `Esc` 关闭后焦点回到问答输入框。
- **配置页（84ch 居中，分组卡片 + row 字段，控件 380px）**：字段人话化并就地显示校验错误；界面内编辑本地路由地址（如本地 Magpie `http://127.0.0.1:3424/v1`）、模型/路由组（示例 `group/claude-chain`）、API Key（掩码显示 + 内置单一显隐控件）、请求超时与输入/输出单价；未保存修改显示「未保存的更改」且仅此时“保存并应用”为主按钮。Enter 或「保存并应用」原子写回仓库根 `.env`（保留注释与其他键）并立即重建 `LLMClient`，无需重启；「测试连接」在线程中请求 `GET {LLM_BASE_URL}/models`，只报告 HTTP 状态、模型数与是否包含当前模型，不返回也不打印 key；环境变量对照默认折叠（受控披露）。
- **样式边界**：仅在 surface 作用域内通过 `Surface.stylesheet` 注入 Tern CSS 变量（列宽/居中/节奏/引用行/选中态/抽屉上下文），不写 hex、不改字体栈与宿主全局主题；只用 Tern 文档列出的变量（`--bg-4` / `--bg-5` / `--l1` / `--l2` / `--fill-2` / `--accent-tint` 等；此前误用的 `--card` / `--raise` / `--fill-1` 已移除）；回答/拒答/错误/加载卡用 `tone` 语义着色 + 中文徽标，去掉 Tern 内置英文状态胶囊；2026-12-25 UI/UX 重设计复核见 `docs/VERIFICATION.md` §27。浮层位于 Tern 1.0 的 `layer` 区（`main`/`dock`/`layer` 三区），一次只开一层。
- **全局命令 `datasheet-qa`（可选，Windows）**：按根 README「全局命令 `datasheet-qa`」把包装脚本（含仓库绝对路径）放入 PATH 目录后，在 Tern 窗格内直接输入 `datasheet-qa` 即在当前窗格启动控制台，附加参数 `--eval` / `--question "..."` 原样透传；普通终端中回退纯文本。
- **Windows 注意**：Tern 的伪终端按控制台输出代码页解码程序写出的 UTF-8 字节；中文 Windows 默认 cp936 会把含中文的帧 JSON 解坏（Tern 报 `malformed f body`）。`tern_app.py` 在连接前把控制台输入/输出代码页切到 65001 并在退出时恢复，无需手工 `chcp`。
- **边界**：Tern 是本地桌面壳，GitHub Pages 访客看不到原生界面；Tern 项目 2026-12 才公开（v1.0.0），协议可能演进，故保留纯文本回退。每次提问走真实本地网关（H6 实测均值约 $0.00055/题、3.26 s），只在提交时调用；对 429/5xx/超时默认重试 2 次（`--max-retries` 可调，`shared/llm.py`）。配置页写入的 key 以明文存在本地 `.env`（已被 `.gitignore` 忽略），UI 默认掩码显示；共享机器请自行限制文件权限。
- **实测**：Tern 1.0.0 离线 `tern shot` 场景截图保存在 `docs/showcase/tern/`（2026-12-25 已用 UI/UX 重设计后的界面重拍全部 32 张，含深色与各状态；[回答 `ask-answer.png`](../docs/showcase/tern/ask-answer.png)、[加载 `ask-loading.png`](../docs/showcase/tern/ask-loading.png)、[拒答 `ask-refused.png`](../docs/showcase/tern/ask-refused.png)、[调用失败 `ask-error.png`](../docs/showcase/tern/ask-error.png)、[评测 `eval.png`](../docs/showcase/tern/eval.png)、[空闲 `ask-idle.png`](../docs/showcase/tern/ask-idle.png)、[空闲（深色）`ask-idle-dark.png`](../docs/showcase/tern/ask-idle-dark.png)、[配置页 `settings.png`](../docs/showcase/tern/settings.png)）；P0 新增（均含 `-dark`）：[回答态 `ask-answered-p0.png`](../docs/showcase/tern/ask-answered-p0.png)、[引用原文抽屉 `ask-citation-drawer-p0.png`](../docs/showcase/tern/ask-citation-drawer-p0.png)、[最近问答 `ask-history-p0.png`](../docs/showcase/tern/ask-history-p0.png)、[展开明细 `ask-details-p0.png`](../docs/showcase/tern/ask-details-p0.png)、[检索无命中 `ask-state-no-hits-p0.png`](../docs/showcase/tern/ask-state-no-hits-p0.png)、[证据不足 `ask-state-insufficient-p0.png`](../docs/showcase/tern/ask-state-insufficient-p0.png)、[引用未通过校验 `ask-state-citations-rejected-p0.png`](../docs/showcase/tern/ask-state-citations-rejected-p0.png)/[展开 `ask-state-citations-rejected-open-p0.png`](../docs/showcase/tern/ask-state-citations-rejected-open-p0.png)、[解析失败 `ask-state-parse-error-p0.png`](../docs/showcase/tern/ask-state-parse-error-p0.png)；P1/P2 新增（均含 `-dark`）：[加载阶段进度 `ask-loading-p1.png`](../docs/showcase/tern/ask-loading-p1.png)、[评测 H5→H6 对照 `eval-compare-p2.png`](../docs/showcase/tern/eval-compare-p2.png)。复核记录见 `docs/VERIFICATION.md` §14、§17、§19、§20、§21、§22。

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

## 实测结果

### 当前默认流程结果（2026-12-20，H2+H3+H5+H6 之后）

> 来源：`experiments/h6_max_tokens/report.md`、`eval_summary.json`、`eval_results.jsonl`；预注册与判定见 `docs/literature/n1-preregistration-h6.md` §7。H6 评测时的默认流程 = 原始基线 + H2（`common.py` 引用校验 Unicode 兼容归一）+ H3（`retriever.py` 型号实体路由）+ H5（`ask.py` 提示词要求逐小问作答、保留原文英文术语/标签/数值单位写法）+ H6（`ask.py` 答案调用 `max_tokens` 默认 4096），代码改动保留在工作区（`ask.py` sha256 `0805a8d0…`）。
>
> 统计区间与配对检验（R13，从 JSONL 复算）：见 `stats_intervals.md`。可答题准确率 68.9%（Wilson 95% CI 58.7%–77.5%）；过度拒答 21.1%（14.0%–30.6%）；multi_hop 4/20=20.0%（8.1%–41.6%）；原始基线→H6 配对精确 McNemar p≈1.1e-5（不一致 22 对：21 题转对、1 题转错 q090；未做多重比较校正，同一 120 题探索性）。

模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`，temperature=0，top-k=5，120 题，墙钟 **414.0 s**，总成本 **$0.06588**（224,979 prompt tokens / 53,551 completion tokens，计价 $0.15 / $0.6 每 1M），平均延迟 **3262.7 ms**（中位 2267.9，P95 9569.8），检索平均 **3.02 ms**。

| 类型 | N | 答案准确率 | 拒答准确率 | 过度拒答率 | 引用有效率 |
|---|---|---|---|---|---|
| simple | 50 | 86.0% (43/50) | — | 8.0% (4/50) | 100.0% |
| multi_hop | 20 | 20.0% (4/20) | — | 55.0% (11/20) | 90.5% |
| table_timing | 20 | 75.0% (15/20) | — | 20.0% (4/20) | 100.0% |
| unanswerable | 30 | — | 100% (30/30) | — | — |
| **全部可答** | 90 | **68.9% (62/90)** | — | **21.1% (19/90)** | **97.9% (93/95)** |

检索级联（可答题，与 H3/H5 完全一致）：

| 指标 | simple | multi_hop | table_timing | all |
|---|---|---|---|---|
| hit@1 | 0.660 | 0.700 | 0.800 | 0.700 |
| hit@5 | 0.880 | 0.900 | 0.900 | 0.889 |
| full_hit@1 | 0.660 | 0.000 | 0.800 | 0.544 |
| full_hit@5 | 0.880 | 0.400 | 0.900 | 0.778 |
| chunk_recall@5 | 0.880 | 0.650 | 0.900 | 0.833 |
| doc_recall@5 | 1.000 | 1.000 | 1.000 | 1.000 |

- 解析失败 0/120；模型调用失败 1/120（q085，0.83%）；引用被拒 2 条（q054 S2、q063 S1）；无题达到 4096 completion tokens（最大 2878，q052）。
- 预注册判定（`docs/literature/n1-preregistration-h6.md` §4/§7）：主指标 2/2 达标（「解析失败 + 模型调用失败」1/120 ≤ 3/120；可答题准确率 62/90 ≥ 58/90）；护栏中不可答拒答 30/30、模型调用失败率 0.83% ≤ 5%、simple/multi_hop/table_timing、检索指标、成本 ≤ $0.090、平均延迟 ≤ 3860 ms 达标；**过度拒答 19/90 > 17/90** 与 **引用有效率 93/95 = 97.89% < 98.0% 且被拒 2 条 > 1** 未达标 → 按预注册判为 **未通过（部分通过）**。用户决定保留 H5 提示词与 H6 `max_tokens=4096`；基线产物不覆盖。
- H5（有依据的答案格式，`ask.py::build_messages` 提示词）：全量 120 题，准确率 **58/90（64.4%）**（主指标 ≥57/90 达成）、12 道目标题转对 6/12（q007/q009/q013/q015/q038/q082；≥4/12 达成）、过度拒答 17/90、不可答拒答 30/30、引用 91/92（98.91%，被拒 1 条 q063 S1）、simple 42/50、multi_hop 2/20、table_timing 14/20、成本 $0.06404、墙钟 438.5 s；**解析失败 1（q060）+ 模型调用失败 4（q053/q059/q065/q085）= 5/120 > 3/120 护栏未过** → **未通过（部分通过）**；用户决定保留（`experiments/h5_grounded_format/`）。
- H4（multi_hop 按文档子查询检索）：零成本/低成本门禁未通过（20 道 multi_hop、20 次拆解 LLM，成本 $0.003223、墙钟 37.3 s、平均拆解延迟 1832.5 ms）：拆解回退 1/20（q059 模型只返 D1，通过）、`multi_hop full_hit@5` **11/20 < 12** 未过（基线 8/20）、gold-quote 2/2 **9/20 < 11** 未过（基线 7/20）、原 `full_hit@5=1` 的 8 题跌回 1 题（q061，通过）、非 multi 100 题检索与 H3/H5 逐题一致（通过）；按协议未跑全量、未调参，`ask.py`/`retriever.py` 已恢复为 `61531b42…`/`7d45e929…`，测试已撤回（`experiments/h4_subquery/`）。
- H3（型号实体路由）：全量 120 题准确率 53/90（58.9%）、过度拒答 17/90、引用 95/96（98.96%）；主指标 1（≥ 50/90）达标、主指标 2（multi_hop ≥ 5/20，实际 2/20）未达标、四项护栏达标 → **未通过（部分达成）**；用户决定保留（`experiments/h3_entity_routing/`）。
- H2（`locate_quote` Unicode 兼容归一）按预注册阈值通过：43/90（47.8%）、过度拒答 38/90（42.2%）、引用有效率 64/65（98.5%）、不可答拒答 30/30、成本 $0.0565、墙钟约 311.6 s；simple 29/50、multi_hop 1/20、table_timing 13/20（`experiments/h2_unicode/`）。
- H1（文档级配额 top-5）零成本门禁失败（`multi_hop full_hit@5` 0.050 < 0.20），未调用 LLM，代码已回退（`experiments/h1_quota/`）。
- 累计（同一 120 题，探索性）：原始基线 42/90（46.7%）→ H2 43/90 → H3 53/90（58.9%）→ H5 58/90（64.4%）→ H6 **62/90（68.9%）**；multi_hop 1/20 → 2/20 → 4/20；解析失败+模型调用失败 3（H3）→ 5（H5）→ 1（H6）。
- 盲测披露：H3/H5/H6 均为非盲设计（预注册 §0 已披露），H5/H6 改动的保留是用户决定、不属于实验待检验变量；同一 120 题上先后多次尝试，属探索性分析；multi_hop 仅 n=20，不外推。

### N1 实验历程

| 实验 | 改动 | 预注册 / 判定 | 产物 | 当前状态 |
|---|---|---|---|---|
| H1 文档级配额 top-5 | `retriever.py` | `docs/literature/n1-preregistration.md`（§6）；门禁失败，未调 LLM | `experiments/h1_quota/` | 已回退 |
| H2 Unicode 兼容归一 | `common.py::locate_quote` | `docs/literature/n1-preregistration.md`（§6）；通过（43/90） | `experiments/h2_unicode/` | 保留 |
| H3 型号实体路由 | `retriever.py` | `docs/literature/n1-preregistration-h3.md` §7；未通过（部分达成） | `experiments/h3_entity_routing/` | 保留（用户决定） |
| H4 按文档子查询 | 门禁期间 `ask.py`/`retriever.py`（已恢复） | `docs/literature/n1-preregistration-h4.md` §7；门禁未过，未跑全量 | `experiments/h4_subquery/` | 已恢复 |
| H5 有依据的答案格式 | `ask.py::build_messages` 提示词 | `docs/literature/n1-preregistration-h5.md` §7；未通过（部分通过：58/90，失败 5/120 护栏未过） | `experiments/h5_grounded_format/` | 保留（用户决定） |
| H6 答案 token 预算 3000→4096 | `ask.py` 两处默认值 | `docs/literature/n1-preregistration-h6.md` §7；未通过（部分通过：62/90，过度拒答与引用两护栏未过） | `experiments/h6_max_tokens/` | 保留（用户决定） |

> H3/H5/H6 代码改动的保留均为用户决定；基线产物（`report.md`、`eval_results.jsonl`、`eval_summary.json`）未覆盖。

### 基线结果（H2/H3 之前，来源 `report.md`）

> `report.md`、`eval_results.jsonl`、`eval_summary.json`、`failure_analysis.md` 是 H2/H3 之前的**原始基线产物**，未覆盖；当前默认流程结果见 `experiments/h6_max_tokens/`。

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
3. **BM25 非语义、中文问句对英文手册天然吃亏**：中文 bigram 只在 4 份中文手册里出现，常把中文文档顶到英文手册前面；型号变体（LSM6DSRTR vs LSM6DSR、TPS6302x）和正文页缺少型号名也会漏召回。H3 型号实体路由缓解了「正文页缺型号锚点」的型号锚定问题，但中文问句 vs 英文正文的词法错配仍在（q016、q035 未命中任何文档、回退全局 BM25）。
4. **多跳与单轮 top-5 不匹配**：两跳证据竞争 5 个 chunk 预算，20 题里只有 1 题两跳全命中；严格拒答策略把“只答一半”变成过度拒答（43.3%）。H3 实体路由后 multi_hop `full_hit@5` 0.050→0.400、过度拒答 95%→55%、准确率 5%→10%；H5/H6 之后 multi_hop 准确率 4/20（20.0%），过度拒答仍 11/20；H4 按文档子查询门禁未过（`full_hit@5` 11/20 < 12），未跑全量。原因包括关键词字面未命中、只答一跳、严格拒答。
5. **表格抽取噪声**：PyMuPDF 的纯文本模式会打散表格列/行（如 TPS62840 应用图、TP4057 延时表），部分 gold quote 语义对齐但可读性差，个别题依赖抽取顺序。
6. **引用校验只验证“逐字子串”，不验证“语义蕴含”**：引用通过校验不代表模型结论一定被 quote 支持；已通过拒答策略降低风险，但未做蕴含判定。
7. **Unicode 异体字严格匹配（已修复，H2）**：`Ω`（U+03A9）与 `Ω`（U+2126）曾视为不同字符，导致 1 条合法引用被拒并降级为拒答；H2 在 `locate_quote` 中加入 Unicode 兼容归一后，q082 不再因此被拒，但该题因答案缺英文关键词（`kw_ok=false`）仍未转为正确（+1 增量来自 q039）。空白（含中文换行）已做到不敏感。
8. **不可答题偏易**：30 条以语料外器件和不存在属性为主，未覆盖“语料内有相似器件需辨别”的对抗性不可答问题。
9. **单次运行、小样本**：120 题（可答 90）每次只跑一次；现有基线、H2、H3、H5、H6 五次全量运行，temperature=0 但网关输出并非严格确定（如 q039 的正确性在 H2/H3 间翻转，五次总成本 0.0587 / 0.0565 / 0.05904 / 0.06404 / 0.06588）。H5/H6 等为同一 120 题上多次尝试的探索性结果，multi_hop 仅 n=20（1 题 = 5 个百分点）。
10. **索引不在仓库**：`index/real_datasheet/` 被 gitignore，克隆后必须自己跑 `ingest.py` 才能 `verify_questions.py`（子串校验）和 `eval.py`；无 PDF 时 `verify_questions.py --no-substrings` 只能做 schema/配额校验。
11. **H6 较 H5 的两项护栏略退**：过度拒答 17/90→19/90（新增 q046/q053/q065，移出 q043）、引用有效率 98.91%→97.89%（被拒 1→2 条，新增 q054 S2），是 H6 预注册判定「未通过（部分通过）」的原因；H5 的「解析失败 + 模型调用失败 ≤ 3/120」也未过（5/120，H6 降至 1/120）。
12. **题库标注异常仍在**：如 q055 的 `1.19V`/`MIC1P, MIC1N` 等关键词字面与手册原文不完全一致；按预注册不改题库/评分口径，失败如实计入。
13. **结构性失败未解**：过度拒答 19/90（simple 4 / multi_hop 11 / table_timing 4）与缺关键词 8 题（simple 3 / multi_hop 5）仍占 H6 剩余 28 道失败中的 27 道；BM25 词法错配仍在。
