# 待办与下一步

> 更新：2027-01-01。本文是当前唯一的待办清单；已完成工作的过程记录见 `docs/LOG.md` 与 `docs/VERIFICATION.md`，范围边界见 `docs/architecture.md` §8 与 `week12/final_report.md` §8.1。
>
> 状态基线：标签 `v1.8` 指向 `fb79dac`（含 P0 信任闭环、P1 多跳检索 round-2 接入、P2 混合检索与 claim checker round-2 门禁）。此后提交 `c0f004f` 加入浏览器版主界面「芯典」（FastAPI + 原生前端）、提示词增强、更名/图标/桌面快捷方式；此后又移除旧 Tern 前端、落地 DeepTutor P0/P1/P2 交互与生命周期改进与安全加固（提交 `af2f0fa`），并把主界面完全替换为 Rust + GPUI 原生桌面端（`desktop/`，Python 仅作本地 API 引擎；当前工作区改动，待提交）。发布前需要重新决定是否打新标签或移动标签。
>
> 验证基线（2027-01-01）：Python `.venv` 全量 614 条通过；系统 Python 3.14 为 569 条通过、45 条跳过；Rust `cargo test -p xindian-desktop` 129 条通过；`scripts/verify_docs_consistency.py` 14/14 PASS。

## 成熟度结论

- **作为学习 / 参考型垂类 Agent 实验项目**：接近成熟。评测纪律、预注册与门禁、失败归因、可复现实验产物、浏览器版阅读台「芯典」、提示词增强、依赖锁定、CI 与发布流程都已具备。
- **作为生产级垂类 Agent 产品**：仍是早期原型。核心结论建立同一批 120 题的非盲探索上，缺独立留出集与人工金标；默认流程是固定流水线而非自主多步 Agent；P2 混合检索与 claim 自动拒答未进入默认路径；只支持本地私用部署。
- **建议顺序**：先补独立留出集与人工金标 → 再决定 P2 接入或 claim 自动拒答 → 最后做人工走查和小缺口。

## 1. 阻塞项：独立留出集与人工金标（最高优先级）

- [ ] **阶段 A 题库人工复核**：120 题中仅完成 8 题「作答但关键词未命中」的 AI 辅助复核（见 `docs/literature/n1-v0.1-keyword-review.md`），其余 112 题人工复核未做。
- [ ] **选择 v0.2 规模并预注册**：在方案 A（120 题）与方案 B（48 题）中选定，冻结题集、评分口径、主指标与停规则（记录 sha256），按「留出集只看一次」运行并单独报告。协议见 `docs/literature/n1-holdout-v0.2-protocol.md`。
- [ ] **Claim 人工金标**：建立 100–200 条人工 claim 标注（现有 67 条为 AI 辅助、非人工），用于校准 `support_check.py` 的遗漏与误报。
- **验收**：独立留出集 + 人工金标均完成并单独报告；在此之前所有门禁结论只对冻结的 120 题探索性成立，不外推。

## 2. 研究 / 接入决策

### P2-1 混合检索 round 2 是否接入默认

- [ ] 明确在线延迟预算；评估查询向量缓存 / 离线批量预计算等方案。
- [ ] 若决定接入：先写预注册，在独立留出集上复核后再改默认检索。
- **现状**：`retrieval_hybrid_v2.py` 已通过五门禁（78/90、multi_hop 15/20、相对当前默认 +1 且 0 退化），但未接入默认；在线查询 embedding 约 1.8 s/次，且结论非盲、无独立留出集。

### P1 Claim 支持校验自动拒答

- [ ] 基于人工 claim 金标重新设计拒答策略。
- [ ] 在新基线与独立留出集上复核；门禁阈值改为相对当前基线的非退化约束，而不是复用历史绝对阈值。
- **现状**：checker v2 使 `strict_any_unsupported` 与 `all_claims_unsupported` 在新快照上满足历史绝对阈值，但相对新基线分别下降 2/1 个正确回答、增加 4/2 个过度拒答；默认仅 `audit_only`，不启用自动拒答。

### P2 其余候选（未启动）

- [ ] P2-2 模型级联（小模型起草 + 大模型复核）——未评估网关能力与成本。
- [ ] P2-3 长上下文 / 压缩与进度文件——当前单轮场景收益待评估。
- [ ] P2-5 Prompt caching / Batch 实测——先探测本地网关是否透传 cache 命中或折扣字段。
- 前置：各自需要先写预注册；不在同一 120 题上反复追加试验层。见 `docs/agent-pitfalls-research.md` §4。

## 3. 交互收尾（芯典浏览器版）

- [ ] **浏览器版人工走查**：Kettu 浏览器已验收问答、引用侧栏、增强预览/采用/撤销、评测、设置测试连接与深色主题（2026-12-28）；仍缺 Firefox/Safari、窄屏/手机与屏幕阅读器检查，以及关闭浏览器后重开（localStorage 主题、历史列表）的回归。
- [ ] **PDF 页级跳转**：引用原文抽屉目前只展示索引中的页文本上下文，未提供按页/PDF 定位跳转。
- [ ] **工作台候选（P1/P2）**：命令面板、多轮（不做假多轮）、逐 token 流式输出（注意与引用子串硬校验的展示顺序）、评测对照台（浏览器版已有评测对比表与提示词增强）。
- 已完成（2026-12-24）：输入框派生节点 id 聚焦、点击外部失焦并隐藏光标、失焦时文本键门控、示例点击保持焦点、配置字段焦点切换与 `Tab` 恢复、浮层点击外部关闭并恢复焦点（见 `docs/VERIFICATION.md` §25）。
- 已完成（2026-12-25）：Tern 控制台 UI/UX 重设计（问题气泡、回答卡状态语义色、通栏引用卡片与 chevron、原文浮层上一条/下一条导航、历史状态色标、评测 delta 方向色、配置 380px 输入框与图标反馈行、示例类型图标）与引文换行折叠 `flow_text()`（见 `docs/VERIFICATION.md` §27）。
- 已完成（2026-12-28）：浏览器版阅读台成为主界面并更名「芯典」，新增图标与桌面快捷方式（FastAPI + 原生前端、Claude 风格暖纸明暗主题、三视图、SSE 阶段、引用/证据侧栏与页内高亮、历史单条删除与清空、深链、掩码设置与测试连接）；提示词增强（预览可编辑 + 采用 + 一键撤销）；本机回环地址绕过系统代理修复；见 `docs/VERIFICATION.md` §29。
- 已完成（2026-12-28）：按用户决定移除 Tern 前端适配（`tern_app.py`、64 项 Tern 测试、32 张 Tern 截图、`requirements-ui.txt`/`tern-sdk`）；共享展示逻辑迁至 `desk.py`（当前 13 项离线测试）；见 `docs/VERIFICATION.md` §30。
- 已完成（2026-12-28）：借鉴 DeepTutor 的 P0 批次——局部更新加载卡与滚动/减弱动效/rail 对话框化与焦点管理、全局 focus-visible；SSE `turn_id/seq`、服务端阶段边界取消且不写历史、每问 JSONL trace、阶段词表单一来源、`WEB_MAX_RETRIES`、`load_settings` 不污染环境、检索器热刷新；设置未保存保护与还原、知识库只读快照、正文内联引用锚点、草稿保留；见 `docs/VERIFICATION.md` §31。
- 已完成（2026-12-28）：借鉴 DeepTutor 的 P1/P2 批次——过程折叠卡与 `raw_answer` 折叠动画、加载呼吸、新消息定位闪烁、主题 View Transition；设置页分组、只读知识库一致性检查（`kb_check.py`）；`/api/ask` 并发上限与总 deadline；依赖方向测试（`tests/test_architecture.py`）；`ingest.py` staging 原子发布与 `manifest_sha256`/逐文档 `outcome`；`agent_runtime.py` 显式标注实验性离线分支；历史重命名/置顶/搜索（`PATCH /api/history/{id}`）；CLI 索引快照/回滚（`index_snapshot.py`，网页不暴露）；见 `docs/VERIFICATION.md` §32。
- 已完成（2027-01-01）：主界面完全替换为 Rust + GPUI 桌面端（`desktop/`，GPUI Kit 1.2.0 锁定）：问答 SSE/取消/五态/引用与证据侧栏高亮/过程折叠、提示词增强、评测、设置与未保存确认、历史搜索/重命名/置顶/删除、暖纸明暗主题、偏好持久化；Python `web_app.py` 去 Web 化仅保留 `/api/*`，删除 `web/index.html`/`styles.css`/`app.js` 与旧截图，图标迁至 `desktop/assets/`；`scripts/launch_desktop.py` 启动器与快捷方式；driver 端到端与真实 sidecar 验证通过；见 `docs/VERIFICATION.md` §35。
- 已完成（2026-12-28）：全项目深度验收与安全加固——独立代码审查、安全审查与文档一致性审计；修复设置保存后被进程环境变量覆盖的回归、畸形 `base_url` 500、`kb_check` 空元数据假绿、长问题重命名 422、索引切换瞬时缺失竞态、Host 白名单（防 DNS rebinding）、跨 origin 复用 API Key、64 KB 请求体上限、安全响应头、KB 检查指纹缓存、不可信 manifest 文件名过滤等；见 `docs/VERIFICATION.md` §34。

## 4. 待跟进（来自 §34 深度验收）

- [x] 桌面包交付（2027-01-01）：Windows 11 x64 单文件独立 exe（`dist/xindian-desktop-win11-x64.exe`，内嵌精简 Python 3.11 + 引擎 + 只读索引）与本机隔离验收完成，见 `docs/VERIFICATION.md` §36；按用户决定产物只留本机 `dist/`，源码/打包脚本随 tag `v2.0` 入库，不上传公开 Release；代码签名/安装包/自动更新仍待做。GPUI driver 看不到 Textarea 的 id（composer 以坐标点击测试），可跟踪上游或加测试包装。
- [ ] 剩余既有项按需处理：`/api/enhance` 与 `/api/settings/test` 尚未纳入并发/总时限控制；错误响应 `detail` 仍可能包含上游错误片段（本地私用边界）；桌面端主要交互已由 driver 脚本覆盖但无像素级视觉回归；进程在 rename 之间被强杀可能留下隐藏备份目录。详见 `docs/VERIFICATION.md` §34.3、§35.3。

## 5. 工程卫生（低优先，不阻塞功能）

- [ ] 全仓既有 ruff 提示（2026-12-28 复跑约 350 条，集中在历史周示例代码与旧文件；本次改动与新增 Python 文件经 `ruff check --select F` 无未使用导入/未定义名错误）。如要清零，单独开一轮 lint 清理，不与功能改动混合。
- [ ] 如要把本轮交互层改动纳入发布：决定是否移动 `v1.8` 标签或打 `v1.8.1` / `v1.9`，并同步 Release 说明。

## 6. 明确不做 / 范围外（非待办）

- Demo 录屏（用户决定不做）。
- 陌生人按 README 在 30 分钟内跑起来（用户决定不做，交付检查清单保持未勾）。
- 公网 / 多租户部署、TLS 由反向代理终止（当前仅本地私用）。
- 多 Agent 编排、长期记忆、GraphRAG / 向量数据库、框架迁移、微调 / RL。
- 依据：`docs/agent-pitfalls-research.md` §5、`docs/architecture.md` §8、`week12/final_report.md` §8.1。
