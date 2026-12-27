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
| `ingest.py` | PyMuPDF 逐页抽文本、分块、BM25 建索引到 `index/real_datasheet/`；先写 staging（从旧索引复制以保留 `embeddings/` 等无关产物）再原子切换，失败保留旧索引；`index_meta.json` 记录 `manifest_sha256` 与逐文档 `outcome` |
| `retriever.py` | 载入索引，`query -> top-k chunks`（doc/page/score/text/citation）；含 manifest 型号实体路由（H3）；多文档分支接入 P1 round-2 检索（`retrieval_v3.py`，2026-12-24） |
| `common.py` | 文本归一（`match_text`）与引用原文定位（`locate_quote`：H2 起 Unicode 兼容归一后空白不敏感子串，返回原文精确切片） |
| `ask.py` | 检索 → LLM → JSON 答案 + 引用子串校验 → 可答/拒答 |
| `web_app.py` | **浏览器版阅读台（主界面）**：FastAPI 应用 + 服务层（`WebService` / `HistoryStore` / 提示词增强 / 掩码设置 / 页上下文 / SSE 含 `turn_id`/`seq` / turn 注册表与取消 / 并发上限与总 deadline / 每问 trace / 历史重命名与置顶 / 知识库只读快照与一致性检查）；`python real_datasheet_qa/web_app.py` 在 `127.0.0.1:8765` 启动 |
| `web/` | 浏览器版原生前端：`index.html`（SVG 图标与骨架）、`styles.css`（Claude 风格暖纸明暗主题，无外部资源）、`app.js`（状态机、SSE、引用侧栏、提示词增强预览、评测/设置渲染、历史搜索/重命名/置顶、过程折叠、View Transition 主题、hash 深链） |
| `desk.py` | 共享展示层纯函数（无 UI 框架依赖）：五态分类与文案、`display_answer`、`build_export_markdown`、`error_hint`（含 busy/deadline）、评测摘要读取、示例题读取、设置字段校验、`probe_gateway`、`load_kb_snapshot`；供 `web_app.py` 与测试复用 |
| `kb_check.py` | 知识库一致性只读检查（CLI 与 `WebService` 复用）：索引文件、行数、文档集合、`manifest_sha256`、`built_at`，可选 `--deep` 校验源 PDF SHA-256；不写索引、不打印文件内容 |
| `index_snapshot.py` | CLI 索引快照/回滚（`create` / `list` / `restore`）：时间戳副本写到 `index/snapshots/`，恢复走 staging + 原子目录切换；网页不暴露 |
| `agent_runtime.py` | P1 薄 AgentRunner + 只读本地工具（预算、工具校验、熔断/隔舱、trace 脱敏；**实验性离线分支，未接入默认问答路径与网页服务**） |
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
| `tests/test_desk.py` | 共享展示层离线测试（13 项：评测摘要读取/缺失容错、每题型示例读取、五态分类、错误提示分类、设置字段校验（含畸形 URL）、`probe_gateway` 模拟传输、导出 Markdown、阶段单一来源、知识库快照容错与不安全文件名跳过） |
| `tests/test_web_app.py` | 浏览器版后端离线测试（42 项：增强 JSON 解析与失败、公共结果五态、设置校验/掩码/不泄露 Key/保存与探测/保存后文件优先/跨 origin 重填 Key/畸形 URL 字段错误、历史持久化与重命名/置顶、页上下文定位、评测读取、HTTP 路由与静态资源、/api/ask SSE `turn_id`/`seq` 与错误、服务端取消、并发上限、总 deadline、结构化 trace、配置重载、索引热刷新与切换瞬时缺失、知识库快照与检查缓存、重试策略、同源 Origin 拒绝、Host 白名单/请求体上限/安全响应头、回环地址绕过代理识别；未装 fastapi/uvicorn 时整体 skip） |
| `tests/test_kb_check.py` | 知识库一致性只读检查测试（9 项：通过、缺失告警、计数/清单/PDF 不一致、CLI 退出码、非 UTF-8 损坏文件、非法 manifest 文件名、空/不完整元数据、非法文件名不参与哈希、不可读 PDF） |
| `tests/test_index_snapshot.py` | 索引快照/回滚测试（3 项：往返含 embeddings、非法名称/缺失快照/CLI、完整索引与不安全名称校验） |
| `tests/test_architecture.py` | 依赖方向测试（3 项：shared 不依赖业务/Web 框架、核心模块不依赖 Web/desk、desk 纯展示与 web_app 内部依赖白名单） |
| `tests/test_ingest_atomic.py` | ingest 原子发布测试（2 项：staging 保留 embeddings、失败回滚旧索引、逐文档 outcome 与 `manifest_sha256` 实际比对、非法 manifest 文件名拒绝） |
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

「芯典」是主界面：FastAPI 提供本机 HTTP API 与静态资源，前端是零构建的原生 HTML/CSS/JS（无 npm、无外部字体/CDN）；桌面快捷方式「芯典 阅读台」通过 `scripts/launch_web.py` 隐藏启动服务并打开浏览器。视觉语言参考 Claude 官网的暖纸排版（衬线标题 + 陶土色 accent + 安静的分隔线），交互结构参考 Alma / Kettu 的侧边栏 + 主会话 + 证据侧栏。实现不改变 `ask.py` 的检索、引用校验与评测口径。

```bash
pip install -r requirements-web.txt          # fastapi / uvicorn（requirements-all.txt 亦包含）
python real_datasheet_qa/web_app.py          # 启动并自动打开 http://127.0.0.1:8765/
python real_datasheet_qa/web_app.py --port 8765 --no-browser
python real_datasheet_qa/web_app.py --k 5 --max-tokens 4096 --index index/real_datasheet
```

- **外部访问与安全边界**：只依赖浏览器与本机 Python 服务；默认只监听 `127.0.0.1`、无鉴权，**请勿暴露公网**。所有请求校验 Host 白名单（`127.0.0.1` / `localhost` / `::1`，显式 `--host` 可追加该主机），防 DNS rebinding；写接口（`PUT/PATCH/DELETE/POST` 中带 `Origin` 的请求）拒绝跨站来源；请求体上限 64 KB；响应带 `X-Frame-Options: DENY`、`X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer` 与 `Content-Security-Policy: frame-ancestors 'none'`。API Key 只写不读（`GET /api/settings` 只返回 `api_key_set` 布尔值）；设置页留空 Key 时仅在网关 origin 未变时保留原值，更换地址需重新填写 Key。本机回环地址调用 `httpx` 时自动 `trust_env=False`，避免系统 `NO_PROXY` 含 `[::1]` 时的端口解析报错（`shared/llm.py` `is_loopback_url`）。
- **三个视图**：问答 / 评测 / 设置（侧边栏切换，支持 `#eval`、`#settings`、`#history=<id>` 深链）。
- **问答**：空闲页 4 条题库示例（单跳 / 多跳 / 表格时序 / 不可答，点击直接提问）；用户气泡右对齐、回答卡按五类状态着色（已回答 / 检索无命中 / 证据不足 / 引用未通过校验 / 解析失败）；加载卡展示 SSE 推来的真实阶段（检索 / 生成 / 校验）与呼吸提示、已用时，流式阶段只局部更新加载卡；可停止等待——前端调用 `POST /api/ask/{turn_id}/cancel`，服务端在阶段边界（检索后 / 模型返回后 / 校验后）取消且不写最近问答；整条问答受 `WEB_ASK_DEADLINE_SECONDS` 总时限约束，跨标签页并发受 `WEB_MAX_CONCURRENT_ASKS` 限制（超出返回友好 busy 错误）；错误卡显示友好提示、原始细节与重试；输入框草稿保存在 localStorage，刷新不丢；用户上滚离开底部时结果落定仅以描边闪烁提示、不强行滚动。回答卡底部可展开「过程」（检索命中 / 通过与被拒引用 / 耗时 / Tokens / 成本 / raw_answer），与「运行诊断」侧栏共用数据。
- **引用与证据侧栏**：引用卡片带 S 徽章、文档 · 页码、折叠换行的引文（`flowText`）；回答正文末尾（或 `[S1]` 标记处）有可点内联引用锚点；点击打开右侧栏，展示引文与用 `locate_quote` 定位的页内上下文（`<mark>` 高亮）；窄屏（≤1360px）以带遮罩、`inert` 主区、`role=dialog`、焦点陷阱与 Esc/焦点还原的抽屉呈现（关闭时先把焦点还给触发按钮再设 `aria-hidden`）；「运行诊断」展示状态、模型、总/检索/生成耗时、Tokens、成本、检索命中（可看页首文本）、通过/被拒引用（中文原因）、缺失项与 `raw_answer`；折叠块（`raw_answer` 与过程）使用 grid `0fr→1fr` 220ms 展开动画与 `aria-expanded`。
- **最近问答与 trace**：最近问答保存在 `index/recent_qa/history.json`（`{"version": 1, "items": [...]}`，最多 12 条；条目可选 `title`、`pinned`）；每问另写结构化 JSONL trace 到 `index/recent_qa/qa_trace.jsonl`（`qa_start` / `qa_phase` / `qa_end`，含 request_id、outcome=result/cancelled/timeout/error、state、耗时、Tokens、成本、引用计数；不记录问题原文），`index/*` 被忽略；侧边栏可搜索（按标题/问题本地过滤）、重命名（`PATCH /api/history/{id}`，Enter 保存 / Esc 取消 / 空标题恢复原问题）、置顶（置顶条目排在前面）、重开（不重调模型）、单条删除、清空；每条结果显示状态色点与相对时间；导出 Markdown 与复制答案在前端完成（导出文本由服务端 `build_export_markdown` 生成）。
- **评测页**：读取已提交的 `eval_summary.json` / `experiments/*/eval_summary.json`；4 个指标卡（答案准确率、过度拒答率、引用校验通过率、不可答拒答率，带较基线 pp 与方向着色）、H1–H6 对比表、当前摘要的分题型条形；页面明说数字来自已提交实验产物而非实时测量。
- **设置页**：按「模型连接」「计费与超时」分组并配说明；本地路由地址、模型 / 路由组、API Key（密码框，已配置时占位「留空保持不变」）、输入/输出单价与超时；就地校验（复用 `desk.validate_settings_fields` 的规则），保存原子写回仓库根 `.env` 并用纯解析的 `load_settings(override=True)` 重建客户端（不改写进程 `os.environ`；保存后后续读取也以 `.env` 为准）；有未保存修改提示、离开保护（`beforeunload` 与站内切换视图确认）与「还原为已保存」；「测试连接」只请求 `GET /models`，不返回也不打印 Key。运行环境卡片展示只读**知识库快照**（`desk.load_kb_snapshot`：文档 / 页数 / 分块 / 构建时间 / 缺失源 PDF 数，基于 `index_meta.json` 与 `manifest.json`，跳过非法文件名）与**一致性检查**（`kb_check.run_checks` 按索引文件 / manifest / PDF 目录的 mtime+size 指纹缓存，文件变化后自动重算；深入 PDF SHA 校验需运行 `python real_datasheet_qa/kb_check.py --deep`）；网页不提供上传、删除、重建、恢复快照或检索参数编辑。
- **索引热刷新与运行时限制**：`WebService` 记录 `index_meta.json` 的 mtime/size，重建或恢复索引后下次提问自动重建检索器，无需重启；原子切换瞬间 `index_meta.json` 暂时缺失时继续使用内存中的旧检索器。浏览器版 LLM 重试次数来自 `WEB_MAX_RETRIES`（默认 2），单问总时限 `WEB_ASK_DEADLINE_SECONDS`（默认 120），并发上限 `WEB_MAX_CONCURRENT_ASKS`（默认 2），评测仍由 `LLM_MAX_RETRIES` 控制（默认 0）。
- **本地运维 CLI**：`python real_datasheet_qa/ingest.py --pdf-dir <PDF_DIR>` 写 staging 后原子切换（保留 `embeddings/`，失败旧索引不变）；`python real_datasheet_qa/kb_check.py [--deep]` 只读一致性检查；`python real_datasheet_qa/index_snapshot.py create|list|restore` 索引快照/回滚（默认写到 `index/snapshots/`，网页不暴露）。
- **提示词增强**：输入框「增强提示词」或 `Ctrl/⌘+E`；`POST /api/enhance` 用同一本地网关调模型，要求只改写问题（保留型号/数值/单位/语言，补充使问题明确的限定，不回答、不编造事实），输出 JSON `{enhanced, notes}`（`temperature=0.2`、`max_tokens=512`、`response_format=json_object`）；解析容错（剥离非 JSON 包裹、纯文本回退）并在格式异常时返回 422/502 友好错误。前端显示原问题、增强结果（可编辑）、改动说明、采用/重新增强/放弃；采用后一键撤销恢复原草稿。
- **HTTP 接口（Agent 输入输出口）**：

| 方法与路径 | 输入 | 输出 |
|---|---|---|
| `GET /`、`GET /static/*` | — | 单页应用与静态资源（无外部依赖） |
| `GET /api/meta` | — | 应用信息、模型名、配置/索引就绪、`knowledge_base` 只读快照与 `check`、`kb_check_command`、4 条示例、五态文案、阶段文案、校验口径、长度上限 |
| `POST /api/ask` | `{"question": "..."}` | `text/event-stream`：每个事件带 `turn_id` 与单调 `seq`；`{"type":"phase","phase":"retrieve/generate/verify/done","detail"}` → `{"type":"result","result":{...含 state/display_answer/citations/hits/trace/export_markdown}}`、`{"type":"error","message","detail"}`（含 busy/deadline）或 `{"type":"cancelled"}` |
| `POST /api/ask/{turn_id}/cancel` | 路径 turn_id | `{"ok": bool, "cancelled": bool}`；置位取消事件，服务端在下一个阶段边界停止且不写历史 |
| `POST /api/enhance` | `{"draft": "..."}` | `{original, enhanced, notes[], model, latency_ms}`；空/超长 422，模型失败 502 |
| `GET /api/history` | — | `{items:[{id, saved_at, question, title, pinned, result}]}`（最多 12 条，置顶在前） |
| `PATCH /api/history/{id}` | `{"title"?: str, "pinned"?: bool}` | `{ok: true, item}`；空 title 恢复显示原问题；不存在 404，空更新 422 |
| `DELETE /api/history/{id}`、`DELETE /api/history` | 路径 id | `{ok: true}`；不存在 404 |
| `GET /api/eval` | — | `{history:[{label, short, model, started_at, all, by_type}], current, types}` |
| `GET /api/settings`、`PUT /api/settings` | 表单字段（`api_key` 留空保持） | 掩码后的设置 / `{ok, errors, settings}` |
| `POST /api/settings/test` | 可选表单字段（缺省用已保存设置） | `{ok, message}`（`GET /models` 结果，不含 Key） |
| `GET /api/page?doc=&page=&quote=` | 文档名、页码、引文（可选） | `{doc, page, found, before, match, after, truncated_*}`（引文附近上下文） |

- **图标与启动器**：`web/icon.svg`（页内书页 + 对勾线稿，favicon/品牌标记）、`web/icon.ico`（256/128/64/48/32/16 六尺寸）、`web/icon-256.png`（apple-touch-icon）；`scripts/launch_web.py` 检测本服务是否已运行，未运行则用项目 venv 的 Python 以 `CREATE_NO_WINDOW` 后台启动 `web_app.py --no-browser` 并等待 `/api/meta` 就绪，再打开浏览器；服务已在运行时直接打开浏览器，不重复拉起。
- **截图与验证**：`docs/showcase/web/`（`web-hero.png`、`web-hero-dark.png`、`web-answer.png`、`web-eval.png`、`web-settings.png`，Chrome headless 1440×900 @2x 真实渲染）；2026-12-28 用 Kettu 浏览器完成真实交互验收（提问、引用侧栏、提示词增强采用/撤销、评测、设置测试连接、深色主题）；记录见 `docs/VERIFICATION.md` §29。DeepTutor 借鉴 P0 的验收见 `docs/VERIFICATION.md` §31，P1/P2（过程折叠、历史搜索/重命名/置顶、设置分组、知识库一致性、View Transition、并发/deadline、原子 ingest、快照 CLI）的验收见 §32/§33；当前 `tests/test_web_app.py` 42 项、`tests/test_desk.py` 13 项、`tests/test_kb_check.py` 9 项、`tests/test_index_snapshot.py` 3 项、`tests/test_architecture.py` 3 项、`tests/test_ingest_atomic.py` 2 项；全项目深度验收与安全加固见 `docs/VERIFICATION.md` §34。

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

> 来源：`experiments/h6_max_tokens/report.md`、`eval_summary.json`、`eval_results.jsonl`；预注册与判定见 `docs/literature/n1-preregistration-h6.md` §7。H6 评测时的默认流程 = 原始基线 + H2（`common.py` 引用校验 Unicode 兼容归一）+ H3（`retriever.py` 型号实体路由）+ H5（`ask.py` 提示词要求逐小问作答、保留原文英文术语/标签/数值单位写法）+ H6（`ask.py` 答案调用 `max_tokens` 默认 4096）；代码改动已随提交 `6c2d08c` 入库，本节数字为当时冻结评测快照（当时 `ask.py` sha256 `0805a8d0…`）。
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
