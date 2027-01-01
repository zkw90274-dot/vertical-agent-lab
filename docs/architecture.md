# 架构说明（按当前实现重写）

> 更新日期：2027-01-01（主界面替换为 Rust + GPUI 原生桌面应用；Python 仅保留本地 API 引擎；旧浏览器前端与 Tern 控制台已移除）。本文按仓库实际代码重写，取代此前的空白模板。
> 相关文档：仓库总览与目录见 `README.md`；Week 10 集成/缓存/路由消融见 `week10/integration.md`；最终结果、局限与取舍见 `week12/final_report.md`；逐轮实测复核见 `docs/VERIFICATION.md`；Agent 常见坑与优化手法调研（含"明确不做"清单）见 `docs/agent-pitfalls-research.md`。

## 1. 一句话架构

仓库有两条主线，共用薄封装的 LLM 客户端、评测纪律与安全护栏：

- **N1 真实数据手册问答**（`real_datasheet_qa/`）：固定流水线 `问题 → BM25 + 型号实体路由检索（多文档走 round-2 基线锚定） → LLM(JSON) → 引用子串硬校验 → 可答/拒答`，带 120 题冻结评测与预注册实验 H1–H6；P0/P1/P2 离线模块（claim 校验、薄 AgentRunner、混合检索）见组件清单，默认问答路径只接入多跳 round-2。
- **串口/日志诊断 Agent**（Week 5–12 参考实现）：状态机 `observe → hypothesize → verify → conclude`，工具经 Week 9 护栏与 MCP 暴露，Week 10 做成本/延迟消融，Week 11 封装成 FastAPI 服务，Week 12 做最坏情况演练。

```text
用户 → 交互层(Rust + GPUI 桌面端 / CLI) → 本地 API(FastAPI JSON/SSE) → 编排层(固定流水线 或 状态机) → 工具/知识层(BM25 索引、日志、模拟设备命令)
                                              ↑                                          │
                                        Trace / 评测 ←──────── 护栏(allowlist/校验/限流/审计/幂等) ←──┘
```

## 2. 组件清单

| 层 / 路径 | 职责 | 输入 → 输出 | 失败处理 |
|---|---|---|---|
| `shared/config.py` | `.env` 配置（模型、超时、单价、重试参数、`WEB_MAX_RETRIES`、`WEB_ASK_DEADLINE_SECONDS`、`WEB_MAX_CONCURRENT_ASKS`）；`read_env_file` 纯解析，`load_settings` 不修改 `os.environ`（`override=True` 仍让 `.env` 覆盖已有进程变量） | 环境变量 + `.env` 映射 → `Settings` | 缺失/占位符/非法值抛 `RuntimeError`；`scripts/check_env.py` 只校验不打印值 |
| `shared/llm.py` | OpenAI-compatible `/chat/completions` 客户端，token/成本/延迟统计；`is_loopback_url()` 让 `127.0.0.1/localhost/::1` 绕过系统代理（`trust_env=False`，避开 `NO_PROXY` 含 `[::1]` 时的 httpx 端口解析异常） | messages → `LLMResult` | 超时/网络/非 200/非 JSON/空 content → `LLMError(status_code)`；`max_retries>0` 时仅对 429/5xx/超时/连接错误做指数退避+full jitter（遵守 `Retry-After`、受 `retry_deadline_s` 约束），4xx 与解析类错误不重试；评测默认 `max_retries=0` |
| `shared/trace.py` | 通用 JSONL 轨迹记录 | 事件 dict → 文件 | 调用方负责错误分类 |
| `week01/`–`week04/` | 参考实现：CLI 聊天/错误映射、结构化输出与校验重试、ReAct 工具循环（`max_steps=6`）、pass^k 评测 | — | 429/5xx/超时映射为友好错误；校验失败带反馈重试一次 |
| `week05/`–`week06/` | 参考 RAG：混合索引演示（哈希嵌入 + BM25 + 轻量 rerank）、带引用问答与拒答 | PDF/文本 → chunks/索引；问题 → 答案+引用 | 引用不匹配则拒答；`preflight.py` 离线检查 |
| `real_datasheet_qa/`（N1） | 真实数据手册问答：`ingest.py`（PyMuPDF、500–800 字符分块、BM25；staging + 原子目录切换，保留 `embeddings/`，记录 `manifest_sha256` 与逐文档 `outcome`）、`retriever.py`（H3 型号实体路由；多文档分支委派 `retrieval_v3.py` round-2 基线锚定+聚焦页补位）、`common.py`（H2 Unicode 兼容引用定位；单一来源的 `PHASES` 阶段词表）、`ask.py`（H5 提示词、H6 `max_tokens=4096`、引用校验、拒答；阶段边界检查 `cancel_event` / `deadline` 并抛 `QuestionCancelled` / `QuestionDeadlineExceeded`）、`kb_check.py`（只读一致性检查）、`index_snapshot.py`（CLI 索引快照/回滚）、`eval.py`、`stats_intervals.py`；离线研究模块 `support_check.py`（claim 校验 checker v2）、`agent_runtime.py`（薄 AgentRunner，**实验性离线分支，未接入**）、`retrieval_hybrid.py` / `retrieval_hybrid_v2.py`（混合检索 round-1/round-2，未接入） | PDF 目录 → `manifest.json` + 本地索引（不入库）；问题 → `answer_question` 结果 | 无命中/引用被拒/解析失败 → 安全拒答并计入指标；`LLMError` 记为 model_error；题库与评分冻结 |
| `desktop/`（Rust + GPUI Kit 1.2.0） | **芯典桌面版（唯一主界面）**：`main.rs` 入口与窗口；`api/`（serde 模型、SSE 解析、reqwest blocking 客户端、Python sidecar 探测/隐藏启动/关闭）；`state/preferences.rs`（主题/草稿，`%APPDATA%/xindian-desktop/preferences.json`）；`ui/`（暖纸明暗主题、侧栏/历史搜索重命名置顶删除、问答 SSE 流式/取消/五态/引用/过程折叠/证据侧栏高亮、提示词增强预览/采用/撤销、评测图表表格、设置分组/未保存保护/测试连接/知识库一致性、全局 `Ctrl/⌘+K`/`Ctrl/⌘+E`）；`assets/` 图标；`portable` feature 内嵌 zip 运行包（精简 Python 3.11 + 引擎源码 + 只读索引/评测摘要），首次启动解压到 `%LOCALAPPDATA%\Xindian\engine`（保留 `.env` 与 `index/recent_qa`）。启动时探测 `127.0.0.1:8765`，未运行则隐藏启动 `.venv`/内置 Python 引擎并在退出时只停止自己启动的子进程 | HTTP/SSE 请求 ↔ 本地 API | 后台线程/GPUI 异步不阻塞 UI；连接失败显示状态与错误提示；API Key 仅掩码显示 |
| `real_datasheet_qa/web_app.py`（仅本地 API 引擎） | **本地 FastAPI 引擎**（供桌面端连接，不再提供浏览器页面、`GET /` 与 `/static`）：`WebService` 复用 `ask.answer_question` 与 `desk.py` 的纯函数/评测读取/知识库快照与 `kb_check.py` 只读检查；`HistoryStore`（`index/recent_qa/history.json`，支持重命名/置顶）与每问结构化 trace（`index/recent_qa/qa_trace.jsonl`，复用 `shared/trace.py`）；turn 注册表 + `POST /api/ask/{turn_id}/cancel` 在阶段边界取消且不写历史；SSE 事件带 `turn_id`/`seq`；并发上限与总 deadline（`WEB_MAX_CONCURRENT_ASKS` / `WEB_ASK_DEADLINE_SECONDS`）；`index_meta.json` 指纹变化时热刷新检索器（切换瞬时缺失保留旧检索器）；提示词增强（同网关 JSON `{enhanced, notes}`）；掩码设置写回 `.env` 并用纯解析 `load_settings(override=True)` 重建客户端（不改 `os.environ`）；`GET /api/page` 复用 `locate_quote` 做页内高亮；`GET /api/meta` 返回 `knowledge_base` 快照与按文件指纹缓存的 `check` | 问题/草稿/设置/历史 id/页查询 → SSE `phase/result/error/cancelled` 或 JSON（见 `web_app.py` 路由与模块 README 接口表） | 空/超长输入 422；增强/模型失败 502 + 友好提示；并发超限/总时限/索引/配置不可用转错误事件；Host 白名单/跨站 `Origin` 403；请求体 >64 KB 413；API Key 不回传；仅默认监听 `127.0.0.1` |
| `week07/` | 诊断 Agent：`diagnose.py` 状态机（observe→hypothesize→verify→conclude）、受控工具、`confirm_fn` 人工确认；`semantic_judge.py` 仅对机械判分漏判做盲评兜底；`judge_bias_probe.py` 位置/冗长偏差探针 | 日志 + 案例 → 结论/证据/是否 sufficient | 步数上限；证据不足拒答；写操作默认只读 + 确认 |
| `week09/guardrails.py` + `week09/mcp_server/` | 工具边界：白名单、参数校验、路径校验、注入模式扫描、限流、审计（按键名与文本模式脱敏）、只读默认、写确认令牌、`idempotency_key` 回放、只读工具输出标 `untrusted` 并对可疑指令打 `untrusted_warning`；MCP 服务暴露 3 个工具（MCP 2026-07-28 无状态） | 工具名 + 参数 → 结果或结构化错误码 | 违规 → `TOOL_NOT_ALLOWED`/`INVALID_ARGS`/`PROMPT_INJECTION_DETECTED`/`RATE_LIMITED`/`WRITE_DISABLED`/`CONFIRMATION_REQUIRED`/`IDEMPOTENCY_CONFLICT`；`tools_snapshot.json` 用哈希钉住工具描述 |
| `week10/` | 集成 + 成本/延迟消融（缓存 / 启发式路由 / 上下文裁剪 / 预算与重试上限），通过 MCP 调 `search_datasheet`；bootstrap 95% CI | 问题 → 答案、成本、延迟、工具错误 | 工具失败返回 `tool_error`；预算超限返回 `BUDGET_EXCEEDED` |
| `week11/` | FastAPI 服务：`/health`、`/run`、`/trace/{id}`、`/metrics`；`TraceStore`（默认脱敏 + 保留 200 条）、`MetricsStore`；可选 `WEEK11_API_KEY` 鉴权、每客户端限流、请求体上限、`/run` 软超时、`X-Request-ID` 贯穿 trace | 问题 → 答案 + trace_id + metrics | 模型失败 → 502 + error trace；超时 → 504；鉴权失败 401；限流 429 + `Retry-After`；体过大 413 |
| `week12/` | 最终评测汇总、最坏情况演练（6 场景：参数注入、工具失败、模型超时、预算超支、未确认写、间接注入与重复写）、交付检查清单 | — | 演练不通过即失败退出 |
| `scripts/verify_docs_consistency.py`、`scripts/record_showcase.py`、`scripts/launch_desktop.py`、`scripts/package_windows.py`、`docs/showcase/` | 14 项文档一致性检查（含测试计数、命令路径、指针）；静/动态展示页录制与桌面版截图（`docs/showcase/desktop/`）；桌面启动器定位/构建 `xindian-desktop` 并启动；Windows 独立包脚本（下载并校验 Python embeddable、组装最小 site-packages/引擎/索引 payload、`cargo --features portable` 构建并生成 `dist/` exe/zip/SHA256） | — | 任一项失败返回非 0；启动器错误写 `logs/desktop-launch.log`；打包校验失败中止（payload 阶段导入自检 + kb_check） |
| `docs/agent-pitfalls-research.md` | 9 域 58 条 Agent 工程坑/优化手法调研、覆盖矩阵与 P0/P1/P2 路线 | — | — |

## 3. 关键决策

| 决策 | 选项 | 选择 | 理由 | 代价 |
|---|---|---|---|---|
| 单 Agent / 多 Agent | 单线程流水线/状态机 vs 多 Agent | **单 Agent / 工作流** | 任务边界清晰、上下文共享、可测可控；多 Agent 成本约 15× 且有 14 类已知失败模式（见调研 A2） | 不做开放式自治 |
| N1 检索方案 | 向量库 / GraphRAG / BM25+规则 | **BM25 + 型号实体路由（多文档 round-2 基线锚定）+ 引用校验** | 30 份手册/5940 chunks 规模下可解释、零基础设施、可预注册单变量实验；多跳 round-2 只替换未受保护的尾部槽位 | 语义泛化弱；混合检索 round-2 有 +1/90 增益但未接入（在线 embedding ~1.8 s/次）；缺独立留出集 |
| 评测与改进 | 凭感觉迭代 vs 预注册 | **固定题库/评分 + 预注册门禁 + 冻结** | 防止对同一 120 题过拟合；H1/H4 门禁失败即停是纪律样本 | 新想法需要先写预注册；缺独立留出集（已有 v0.2 协议） |
| LLM 重试默认值 | 全局默认重试 vs 显式启用 | **评测默认 0（`LLM_MAX_RETRIES`）；芯典桌面端（本地引擎）默认 2（`WEB_MAX_RETRIES`）；服务默认 2（`WEEK11_LLM_MAX_RETRIES`）** | 保持历史评测可复现；交互/服务对瞬时 429/5xx/超时更稳 | 评测断网仍按失败计（如实） |
| MCP 协议 | 旧 initialize 握手 vs 2026-07-28 无状态 | **2026-07-28 无状态 + 兼容旧握手** | `server/discover`、`_meta`、`resultType`；最小客户端可测 | 未实现 MRTR `inputRequired`、资源订阅、采样 |
| 数据合规 | 提交 PDF vs 清单+短引用 | **PDF 不入库，只提交 manifest sha256 与短引用** | 版权与隐私；可复现需本地 PDF 目录 | 陌生人需自备 PDF 才能重建索引 |
| 重依赖 | LangChain 等框架 vs 薄封装 | **手写 httpx + Pydantic + 本地 BM25** | 控制流/prompt/上下文自有、可审计；依赖少 | 部分通用能力需自己实现 |
| 主交互层 | 浏览器 Web UI vs Rust + GPUI 原生桌面端 | **「芯典」Rust + GPUI 桌面端（GPUI Kit 1.2.0）+ Python 本地 API 引擎（`127.0.0.1:8765`）** | 原生高性能桌面体验、无 WebView/JS/浏览器依赖；保留已验证的 N1 检索/LLM/引用校验/评测/历史逻辑为本地 sidecar；暖纸排版与 SSE 阶段/严格引用校验保持一致；浏览器前端与旧 Tern 已移除 | Python 引擎仍需本地 Python 环境；GPUI pre-1.0 需锁定 `=1.2.0` 与 `Cargo.lock`；本机无鉴权，不能公网暴露 |
| 提示词增强 | 前端模板拼接 vs LLM 改写 | **LLM 改写（JSON `{enhanced, notes}`，只改写不回答、不编造）** | 改善口语化/含糊问题的检索命中；保留型号/数值/单位/语言；预览可编辑 + 采用后可撤销 | 增加一次模型调用（约 0.3–2 s），失败时给出友好错误、不阻塞问答 |

## 4. 数据流

**N1 数据手册问答（默认流程）**

```text
本地 PDF 目录(只读) → ingest.py → index/real_datasheet/{pages,chunks,bm25}.json*（不入库）
问题 → retriever.retrieve(k=5)（H3 型号实体路由；多文档委派 retrieval_v3 round-2；未命中回退全局 BM25）
     → ask.build_messages（H5 格式约束）
     → LLM（JSON，temperature=0，max_tokens=4096）
     → verify_citations（locate_quote：H2 Unicode 兼容归一 + 原文精确切片；不通过则丢弃）
     → 有有效引用且 sufficient → 回答；否则拒答 → eval.py 计分并写 JSONL/汇总/报告
```

**串口诊断 + 服务化**

```text
日志案例 → week07 状态机（工具：read_log/parse_frames/search_kb/send_command）
        → 每个工具经 week09.guardrails（校验/限流/审计/写确认/幂等）
        → 结论 + 证据 + sufficient；不足则拒答
Week 11：POST /run → FastAPI 中间件（X-Request-ID、body 上限、可选鉴权、限流）
        → run_request → week06.ask.answer_question（经 shared.llm，默认重试 2）
        → 写脱敏 TraceStore + 更新 MetricsStore → 返回答案/trace_id
GET /trace/{id}、/metrics 用于回查与指标报告；芯典本地 API 引擎直接调用同一个 answer_question。
```

## 5. 失败处理与降级

| 场景 | 行为 |
|---|---|
| LLM 429/5xx/超时/连接错误 | 重试开启时按退避+jitter 重试（遵守 `Retry-After`、受截止时间与重试预算约束）；耗尽或关闭时抛 `LLMError` |
| 模型返回非 JSON / 字段缺失 | 解析失败 → N1 记为 `parse_error` 并安全拒答；Week 2 做一次带校验反馈的重试 |
| 引用不在所引页原文 | 丢弃该引用；若无有效引用 → 拒答并标注缺少证据 |
| 检索无命中 | 返回“检索未找到相关片段”拒答；记 `no_hits` |
| 工具越权/非法参数/注入 | 执行前拦截并返回结构化错误码；读工具输出打不可信标记，不改变写权限 |
| 写操作未确认 / 重放 | 未开启或令牌错误 → 拒绝；同 `idempotency_key` 同参 → 回放（`replayed=true`），同键异参 → `IDEMPOTENCY_CONFLICT` |
| 服务未就绪 / 超时 / 过载 | `/health` 报 `degraded`；`/run` 未就绪 503、超时 504、限流 429、体过大 413、鉴权失败 401 |
| 下游工具失败 / 预算超支 | Week 10 返回 `tool_error` / `BUDGET_EXCEEDED`，不崩溃 |
| Web UI 索引/模型/增强失败 | SSE `error` 事件或 HTTP 502 + 分类提示与重试；历史不记录失败项；引用/页上下文失败只影响侧栏并明说原因 |

## 6. 安全边界

- **Agent 能访问**：30 份数据手册的派生索引（只读）、白名单日志案例（只读）、`device_command` 模拟写（默认禁用）。
- **不能访问**：任意文件路径（`case_id` 仅 `caseNN`、`doc_prefix` 仅字母数字 `_`/`-`）、任意工具（allowlist）、真实设备写（无硬件，仅模拟）。
- **必须人工确认**：写命令需 `allow_write` + 确认令牌；Week 7 经 `confirm_fn` 人工确认。
- **注入防护**：参数级正则扫描（已知模式）+ 只读输出标 `untrusted` / `untrusted_warning` + `wrap_untrusted` 定界工具；注：正则可被改写绕过，生产需叠加数据/指令隔离与输出侧校验。
- **密钥与隐私**：`.env` 不入库、不打印；审计日志按键名与文本模式脱敏；Week 11 trace 默认脱敏邮箱/令牌式字符串并保留最近 200 条。
- **服务边界**：默认仅本机示例；可选 API key、每客户端限流、请求体上限、软超时；TLS/多租户未实现，公网部署需反向代理与额外隔离。
- **审计**：Week 9 `audit.log` 记录时间、caller、session、request_id、工具、脱敏参数、结果码、是否回放、耗时；Week 11 trace 可按 `trace_id` 回查。

## 7. 运行与验证

```bash
# 离线测试（默认不联网、不调模型）
python -m pytest -q
# 文档一致性（14 项）
python scripts/verify_docs_consistency.py
# N1 统计复算（不改分、不调模型）
python real_datasheet_qa/stats_intervals.py
# 安全测试与最坏情况演练
python week09/security_tests.py
python week12/worst_case_drill.py
# 桌面版测试与启动（Rust + GPUI；需 Python .venv 作为本地引擎）
cargo test -p xindian-desktop
cargo build --release -p xindian-desktop
python scripts/launch_desktop.py
# 仅启动本地 API 引擎（桌面端通常自动拉起）
python real_datasheet_qa/web_app.py --no-browser --port 8765
```

## 8. 明确不做 / 暂缓

多 Agent 编排、长期记忆、GraphRAG / 向量数据库、框架迁移、微调/RL、多租户与 TLS 终止均不在当前范围；理由与依据见 `docs/agent-pitfalls-research.md` §5 与 `week12/final_report.md` §8。

## 9. 后续演进（已立项/候选）

- P1 补强（2026-12-22 已完成）：`shared/llm.py` 重试/退避/抖动/截止时间；Week 9 间接注入标记、幂等键、审计文本脱敏、工具描述快照；Week 11 可选鉴权/限流/体上限/超时/trace 脱敏与保留；N1 统计区间与配对检验、v0.2 留出集协议、裁判偏差探针。
- P0 信任闭环与 P1/P2 round-2（2026-12-24，见 `docs/VERIFICATION.md` §21–§24）：五类状态/引用原文抽屉/最近问答/配置页（旧 Tern 控制台已移除，能力由芯典浏览器版承接）；多跳检索 round-2 通过门禁并接入默认多文档分支；混合检索 round-2 通过门禁但**未接入**（在线 embedding ~1.8 s/次）；claim checker v2 使自动拒答策略满足历史绝对阈值，但相对新基线有退化，**仅保留审计模式**。
- 浏览器版主界面与提示词增强（2026-12-28，见 `docs/VERIFICATION.md` §29）：FastAPI + 原生前端；问答/评测/设置三视图；引用侧栏与页内高亮；历史单条删除与清空；提示词增强（预览/采用/撤销）；同源 `Origin` 检查；本机回环绕过系统代理。
- 移除 Tern 前端（2026-12-28，见 `docs/VERIFICATION.md` §30）：删除 `tern_app.py`、64 项 Tern 测试、32 张 Tern 截图、`requirements-ui.txt` 与 `tern-sdk`；纯展示逻辑迁到 `desk.py`（当前 13 项测试）。
- DeepTutor 借鉴 P0（2026-12-28，见 `docs/VERIFICATION.md` §31）：`common.PHASES` 作为阶段单一来源、SSE `turn_id/seq`、服务端阶段边界取消且不写历史、每问 JSONL trace、`WEB_MAX_RETRIES` 配置化、`load_settings` 不污染 `os.environ`、检索器按 `index_meta.json` 指纹热刷新、知识库只读快照；前端局部更新加载卡、滚动跟随/减弱动效/rail 遮罩焦点管理、正文内联引用锚点、草稿保留、设置未保存保护与还原。仅借鉴机制，不引入 Next.js/WebSocket/多用户/插件体系等重架构。
- 全项目深度验收与安全加固（2026-12-28，见 `docs/VERIFICATION.md` §34）：Host 白名单（防 DNS rebinding）、更换网关 origin 需重填 API Key、64 KB 请求体上限与安全响应头；`/api/meta` 知识库检查按文件指纹缓存；设置保存后以 `.env` 为准；`kb_check` 空元数据判失败、不可信 manifest 文件名不参与路径探测/哈希；索引原子切换瞬时缺失时保留内存检索器。测试 612 条（系统 Python 567 通过 / 45 跳过），docs gate 14/14。
- Rust + GPUI 桌面版替换（2027-01-01，见 `docs/VERIFICATION.md` §35）：新增 `desktop/`（GPUI Kit 1.2.0，锁定 `Cargo.lock`）作为唯一 UI；Python `web_app.py` 去 Web 化仅保留 `/api/*`；删除浏览器前端与 `/static`、迁移图标到 `desktop/assets/`；实现设置/历史/评测/问答/证据侧栏/增强/主题/偏好；GPUI Kit driver 端到端脚本与真实 sidecar 冒烟通过；Python 测试 614（系统 569 通过 / 45 跳过）、Rust 129 条通过。
- 仍待做：独立留出集 v0.2 与人工金标（只完成协议与阶段 A 的 8 题 AI 辅助复核）；混合检索接入前的延迟预算/查询向量缓存；自动拒答的人工 claim 金标校准；桌面端安装包/签名与多端适配；PDF 页级跳转。完整待办见 `docs/TODO.md`。
- DeepTutor 借鉴 P1/P2（2026-12-28，见 `docs/VERIFICATION.md` §32）：前端过程折叠与 `raw_answer` grid 折叠动画、加载呼吸、新消息定位闪烁、主题 View Transition；设置页分组与只读知识库一致性检查（`kb_check.py`）；`/api/ask` 并发上限与总 deadline；依赖方向由 `tests/test_architecture.py` 固化；`ingest.py` staging + 原子切换（保留 `embeddings/`、写入 `manifest_sha256`/逐文档 `outcome`）；`agent_runtime.py` 显式标注实验性离线分支；历史重命名/置顶/搜索（`PATCH /api/history/{id}`）；CLI 索引快照/回滚（`index_snapshot.py`，网页不暴露）。

## 10. 依赖方向规则

`tests/test_architecture.py` 用 AST 扫描 import 并强制执行：

| 模块 | 允许依赖 | 禁止依赖 |
|---|---|---|
| `shared/config.py`、`shared/trace.py`、`shared/llm.py` | 标准库、第三方通用库（dotenv/httpx） | `real_datasheet_qa.*`、`fastapi` / `uvicorn` / `starlette` |
| `real_datasheet_qa` 核心模块（`ask.py`、`retriever.py`、`ingest.py`、`common.py`、`eval.py`、`kb_check.py`、`index_snapshot.py` 等） | `real_datasheet_qa.common` / 核心模块、`shared.*` | `web_app`、`desk`、`fastapi` / `uvicorn` / `starlette` |
| `real_datasheet_qa/desk.py` | `common`、`shared.*`、标准库 | `web_app`、FastAPI/Uvicorn/Starlette |
| `real_datasheet_qa/web_app.py` | `desk`、`ask`、`common`、`retriever`、`kb_check`、`shared.*`、FastAPI/Uvicorn | 其他内部模块（新增依赖需同步白名单） |
| `desktop/`（Rust） | `gpui-kit = "=1.2.0"`、`serde`/`serde_json`、`reqwest`（rustls）与标准库；仅通过 HTTP/SSE 与本地 API 交互 | 不直接读写 `.env`/PDF/索引；不在 Rust 内重写检索或 LLM 逻辑 |
- 需要新预注册的实验（模型级联、长上下文/压缩、N1 v0.2、延迟优化）：见 `docs/agent-pitfalls-research.md` §4 的 P2 表与 `docs/literature/n1-holdout-v0.2-protocol.md`。
