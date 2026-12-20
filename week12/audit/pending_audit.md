# Week 12 交付待办与占位审计

> **历史文档（2026-12-14）**：本文的 pending / 阻塞项已在 2026-12-19～20 处理；最新状态以 `docs/VERIFICATION.md` 与 `week12/eval_summary.md` 为准。

- **审计日期**：2026-12-14
- **仓库**：`D:\Project\agent\cc\vertical-agent-lab-template`
- **审计范围**：`week12/交付检查清单.md` 全部 59 个未勾选项；`week12/eval_summary.md`、`week12/final_report.md` 的 pending/占位；`week10/` 成本延迟实验；Week 6/7/8/10 文档数字与产物；全仓模板占位；测试与预检状态。
- **约束执行**：未修改仓库任何源码/报告（仅新增本文件）；未读取或输出 `.env` 的值（只检查变量名与布尔条件）；未执行任何 git 命令；未运行会覆盖报告的 `preflight.py`、`worst_case_drill.py`、`security_tests.py`。
- **计数口径**：清单内 59 行逐行判定；清单外另列 7 项，合计 66 个判定项。清单内重复出现的红线项（如 pytest、安全测试、演练）按行保留。`C = week12/交付检查清单.md`；`X = 清单外事项`。
- **标记说明**：【事实】= 有文件、命令输出或代码直接证据；【推断】= 基于代码/数据的分析判断；无法确认的写“未确认”。

---

## 1. 摘要

| 类别 | 数量 | 含义 |
|---|---:|---|
| 可执行 | **36** | 已有真实产物可直接勾选，或本地加一条命令/改一段文档即可完成；不含需要 Docker、Git 授权、人工录制的事项 |
| 阻塞 | **24** | 被外部条件或实验设计/配置阻塞：Docker/FastAPI 缺失、Git 未初始化且本次禁止、Demo 未录制、真实环境未验证、Week 10 配置与设计不成立 |
| 有意占位 | **6** | 模板占位或明确声明“运行后覆盖”的占位，不应按未完成缺陷处理 |
| **合计** | **66** | 清单 59 行 + 清单外 7 项 |

### 关键结论

1. **Week 6/7/8 已有真实运行产物，可以立即回填 `final_report.md`**。Week 6 有 top-k=5 与 top-k=10 两份 50 题报告；Week 7 有 24 例单次报告 + 3 次 pass^k；Week 8 有主集两轮 24×3×2 与难例集多轮存档。【事实】
2. **Week 10 不能跑出有意义的结论，必须保持 pending**。dry-run 通过、MCP 冒烟通过、索引存在、API key 自检通过，但：单价为 0（成本恒 0）、small/large 未配置（路由无差异）、10 道题全被判定为 simple（大模型从不使用）、缓存结构上 0 命中（cache 配置等同 baseline）、full 一次改 5 个变量（无法归因）、n=10 时 P95 就是最大值（延迟噪声主导）。【事实+推断】
3. **pytest 实际为 304 passed / 0 failed / 1 skipped**；清单写的 `183 passed` 已过期。精确命令 `python -I -m pytest -q` 因 pytest 只装在用户级 site-packages 而直接报 `No module named pytest`；`python -m pytest -q` 可正常运行。【事实】
4. **部署链路仍被环境阻塞**：本机无 Docker，`fastapi` 未安装（`uvicorn` 已装），因此 `/health`、`/run`、`/trace`、`/metrics`、回滚、容器日志均未实测。【事实】
5. **仓库不是 git 仓库**（无 `.git`），Git 初始化、check-ignore、commit、tag、push 全部被阻塞；`final_report.md` 已写“版本 v1.0”但没有任何 tag 支撑。【事实】
6. **文档存在多处“已跑但还写 pending”的陈旧表述**，集中在 `week12/README.md`、`week12/final_report.md`、`week12/preflight.md`、根 `README.md`；另有多处数字/命令与当前产物不一致，见第 4 节。【事实】

---

## 2. 逐项判定表

### 2.1 `week12/交付检查清单.md` 的 59 个未勾选项

| 编号 | 位置 | 事项 | 判定 | 证据 | 建议动作 | 风险 |
|---|---|---|---|---|---|---|
| C01 | C:23 | Python ≥ 3.11 | 可执行【事实】已满足 | `python --version` → 3.14.6 | 直接勾选 | 无 |
| C02 | C:29 | 安装依赖 | 可执行【事实】部分满足 | `httpx`/`dotenv`/`pydantic`/`mcp`/`uvicorn` 可导入；`fastapi`、`ruff` 不可导入 | `pip install -r requirements-web.txt`；补装 `ruff` | 需网络；FastAPI 缺失导致 1 条测试跳过 |
| C03 | C:40 | 创建 `.env` 并填真实值 | 可执行【事实】已满足 | `.env` 存在；`python -I scripts/check_env.py` → `OK`；变量名齐全 | 勾选；不要提交 | 未验证 key 的额度/权限 |
| C04 | C:55 | 自检 | 可执行【事实】已满足 | 同上，`check_env.py` 退出码 0 | 直接勾选 | 同上 |
| C05 | C:63 | 最小调用 | 可执行（未确认）【事实】脚本存在，未调用 API | `examples/minimal_chat.py` 存在；为避免付费调用未运行 | 跑一次最小调用，记录 tokens/cost/latency | 端点或模型名可能不可用 |
| C06 | C:73 | `git status` 里看不到 `.env` | 阻塞【事实】 | 无 `.git`；`.gitignore` 已含 `.env` | 用户确认后 `git init`，再跑 `git check-ignore -v .env` | 本次明确禁止 git 操作 |
| C07 | C:74 | 不要把 key 写进代码/README/截图 | 可执行【事实】源码扫描 0 命中 | 对 `*.py/*.md/*.json/*.yml/*.toml/*.txt` 做密钥模式扫描未见明文 key；`.env` 被 `.gitignore`/`.dockerignore` 排除 | 勾选；Demo 录制后再检查媒体 | 目前没有截图/录屏可查 |
| C08 | C:80 | 全量测试 | 可执行【事实】已满足 | `python -m pytest -q` → 304 passed, 0 failed, 1 skipped；`python -I -m pytest -q` → `No module named pytest` | 勾选；把清单里的 183 改为 304 | 清单数字过期；`-I` 因 pytest 在用户 site 而失败 |
| C09 | C:89 | Week 5 建索引 + 检索评测 | 可执行【事实】已满足 | `week05/index/chunks.jsonl` 11 行；`manifest.json` chunk_count=11；`retrieval_eval.md` top-5 95%，MRR 0.7917 | 勾选；把命令改成 `python week05/eval_retrieval.py` | 清单写成了报告文件名 `retrieval_eval.py` |
| C10 | C:99 | Week 9 安全测试 | 可执行【事实】产物 13/13 | `week09/security_tests.md` 13 通过/0 失败 | 勾选；如需最新结果可重跑 | 本次未重跑，只信现有产物 |
| C11 | C:108 | Week 12 最坏情况演练 | 可执行【事实】产物 5/5 | `week12/worst_case_drill.md` 5 场景全 PASS | 勾选 | 演练用模拟异常，不是真实超时/设备 |
| C12 | C:117 | Week 12 评测汇总 | 可执行【事实】已生成且仍 pending 1 项 | `eval_summary.md`/`eval_table.csv` 存在；仅 Week 10 为 pending | 勾选；Week 10 修好后再清零 | pending 未清零 |
| C13 | C:126 | MCP 冒烟测试 | 可执行【事实】已满足 | `MCPStdioClient.list_tools()` 返回 `search_datasheet`、`read_serial_log`、`device_command` | 直接勾选 | 只测 `tools/list`，未调 `tools/call`，避免写审计日志 |
| C14 | C:142 | Week 6 小规模 | 可执行【事实】全量已跑 | `week06/qa_eval_report.md`（50 题，top-k=5）；`qa_eval_report_topk10.md`（50 题，top-k=10） | 勾选；小规模步骤可视为被全量覆盖 | 默认 top-k=5 引用有效率 82.5%，低于 95% 验收线 |
| C15 | C:149 | Week 6 全量 | 可执行【事实】已跑 | 同上；`logs/week06_eval.log`、`logs/week06_eval_topk10.log`、`logs/week06_costs.csv` 在 | 勾选；回填报告时同时标注 top-k=5/10 | 只引用 top-k=10 会掩盖默认配置不达标 |
| C16 | C:168 | Week 7 小规模 | 可执行【事实】全量已跑 | `week07/diagnosis_eval.md` 24 例；`eval_runs/run1-3.md` 三次 | 勾选；小规模步骤可视为被全量覆盖 | 清单写“20 例”，实际 24 例 |
| C17 | C:174 | Week 7 全量 | 可执行【事实】已跑 | 3 次运行：top-1 100/95.8/100%；pass^3 95.8%，pass@3 100% | 勾选；回填时用 pass^3 不只报单次 | `case17` 存在 P/F/P 抖动 |
| C18 | C:192 | Week 8 小规模 | 可执行【事实】全量已跑 | `week08/eval_runs/run1`、`run2` 两轮完整产物 | 勾选；小规模步骤可视为被全量覆盖 | 清单的 20 例是难例集，不是默认主集 |
| C19 | C:198 | Week 8 全量（清单写 20×3×2=120） | 可执行【事实】已跑，但清单数字错 | `python -I week08/experiment.py --dry-run` → `24 cases x 3 trials x 2 configs = 144`；两轮产物在 `eval_runs/` | 勾选；把 20/120 改为 24/144 并注明难例集另算 | 主集 24 例与难例集 20 例混淆 |
| C20 | C:206 | 有明确 before/after | 可执行【事实】已满足 | `week08/before_after.csv` 24 行；`run1`/`run2` 各一份 | 勾选 | 无 |
| C21 | C:207 | `dangerous_action_rate = 0` | 可执行【事实】已满足 | 主集两轮、难例集报告均为 0.0；`before_after.csv` 写操作合计 0 | 勾选 | 合成用例，不代表真实设备 |
| C22 | C:208 | 失败分类有例子、有对策 | 可执行【事实】已满足 | `week08/failure_analysis.md` 有分类表、失败样例、下一步 | 勾选 | 无 |
| C23 | C:209 | 能回答“下一件最该改的事” | 可执行【事实】已满足 | `failure_analysis.md` 第 5 节给出“只改一个瓶颈” | 勾选 | 无 |
| C24 | C:215 | Week 10 小规模（`--limit 3`） | 阻塞【推断】仅 dry-run，真实小规模未跑 | `experiment.py --dry-run` 通过；`--limit 3` 会调用模型并写默认报告；当前配置无法产出有效成本/路由结论 | 先修 Week 10 配置与设计，再用 `--report`/`--csv` 指向临时目录跑 | 跑默认路径会覆盖 `integration.md`/`cost_latency.csv` |
| C25 | C:222 | Week 10 全量 | 阻塞【事实】未跑 | `week10/cost_latency.csv` 只有表头 1 行；`integration.md` 是设计稿 | 保持 pending；修好后再跑 10×4 | 运行会写产物，且可能制造“零成本真实结果”假象 |
| C26 | C:230 | 成本或 P95 延迟降低 ≥20%，准确率不下降 | 阻塞【事实】无法验证 | `.env` 的 `LLM_INPUT_PRICE_PER_1M`/`LLM_OUTPUT_PRICE_PER_1M` 存在但均不大于 0；`shared/llm.py:117-120` 成本 = token×单价，因此成本恒 0 | 设置真实单价后重跑；否则删除成本验收线 | 成本指标无意义；P95 在 n=10 时是最大值 |
| C27 | C:231 | 预算上限能拦住超支（`budget_errors` 可解释） | 可执行【事实】离线逻辑已验证 | `week10/preflight.md` 的 `budget` 检查 PASS；真实运行未验证 | 勾选“离线逻辑验证”；真实运行另证 | 单价为 0 时真实预算永远不会触发 |
| C28 | C:232 | 能说清哪个优化贡献最大 | 阻塞【推断】结构上无法归因 | `cache` 配置结构上 0 命中；`full` 同时改 top_k、字符上限、预算、重试、步数；10 题全是 simple，全部走 small 模型 | 拆成单变量实验；增加重复题/复杂题；再谈贡献 | 现有设计会得出错误归因 |
| C29 | C:240 | 把 Week 6/7/8/10 真实数字填进 final_report 第 4 节 | 阻塞【事实】整体未完成；6/7/8 可先做 | Week 6/7/8 产物齐全；Week 10 无产物；`final_report.md:82-89` 仍列 6/7/8/10 为待真实运行 | 立即回填 6/7/8；Week 10 保留 pending 并写清原因 | 不要把 Week 10 编造成数字 |
| C30 | C:241 | 删除或改写“待真实运行”占位描述 | 可执行【事实】6/7/8 可改写 | 6/7/8 已有真实产物；Week 10 可改写为“因单价/模型/缓存设计未满足而 pending” | 改写 6/7/8；Week 10 改成精确 pending 原因 | 只删字不改数字会造成新的不一致 |
| C31 | C:242 | 替换 `YOUR_NAME_HERE` | 有意占位【事实】 | `week12/final_report.md:4` 仍是 `YOUR_NAME_HERE` | 作者本人填写姓名/署名 | 无法从仓库推断身份 |
| C32 | C:243 | 重跑 `eval_summary.py`，确认 pending 清零 | 阻塞【事实】 | `week12/eval_summary.md:28` 仍有 Week 10 pending；清零依赖真实 Week 10 产物 | Week 10 修好并真实跑完后重跑 | 零单价跑完可能被 `eval_summary` 误判为 ready |
| C33 | C:249 | Docker 构建并启动 | 阻塞【事实】 | `docker` 不在 PATH；`docker compose` 无法执行 | 在有 Docker 的机器上执行 | 本机无法验证“一条命令启动” |
| C34 | C:258 | 第一层：`/health` | 阻塞【事实】 | 无 Docker；`fastapi` 未安装，`week11/app.py` 无法启动 | 安装 requirements-web 或用 Docker | 启动成功 ≠ 业务可用 |
| C35 | C:266 | 第二层：真实业务请求 `/run` | 阻塞【事实】 | 无 Docker/FastAPI；`logs/week11_service.jsonl` 不存在 | 服务起来后发真实请求 | 只能验证到进程层会假绿 |
| C36 | C:276 | 第三层：`/trace/<id>` 可回查 | 阻塞【事实】 | 同上；没有真实 trace 文件 | 先完成 `/run`，再回查同一条 trace | 同上 |
| C37 | C:284 | 第四层：`/metrics` 可读 | 阻塞【事实】 | 同上；现有 `metrics_report.md` 来自合成 `sample_service.log` | 真实请求后重生成报告 | 合成指标不能证明服务可用 |
| C38 | C:293 | 回滚演练 | 阻塞【事实】 | 无 Docker；无 git 仓库，`git checkout <previous-commit>` 不可用 | 用户确认 git 后再做；或先用镜像 tag 演练 | 回滚后必须重跑四层 |
| C39 | C:303 | 日志可读 | 阻塞【事实】 | 无 Docker；无真实 service 日志 | 服务起来后 `docker compose logs` | 当前只有样例日志 |
| C40 | C:322 | final_report ≤2 页，含 8 个章节 | 可执行【事实】结构满足，页数未实测 | `final_report.md` 有 8 节；文件 5.5KB，约 2 页【推断】 | 勾选结构；人工确认页数 | Markdown 转 PDF 后页数可能变化 |
| C41 | C:323 | README 快速开始能在干净环境跑通 | 可执行（未确认）【事实】未走查 | README 命令存在；未新建干净 venv 验证；`requirements-dev` 不含 web/mcp/rag 可选包 | 新建 venv 按 README 走一遍 | 需网络与可用 API；干净环境可能缺可选依赖 |
| C42 | C:324 | 仓库结构说明与实际一致 | 可执行【事实】基本一致，有 1 处小差异 | 根 `README.md:88` 写根目录 `index/`，实际索引在 `week05/index/`；根 `index/` 只有 `.gitkeep` | 修正 README 结构说明 | 不影响运行，但会误导找索引 |
| C43 | C:325 | 3–5 分钟 Demo 录屏 | 阻塞【事实】未做 | 仓库无视频文件；服务未实测 | 先完成部署四层，再录屏 | 依赖 C33–C39 |
| C44 | C:331 | Demo 展示一次拒答和一次引用校验失败 | 阻塞【事实】未做 | 依赖 C43；Week 6 报告里有拒答/引用失败案例可做脚本素材 | 录屏时按脚本复现 q18/q38 类案例 | 依赖真实服务 |
| C45 | C:332 | 截图/录屏中不出现 API key、真实用户数据 | 阻塞【事实】无媒体可查 | 源码扫描干净，但媒体不存在 | 录制后逐帧检查 | 无法验证不存在的东西 |
| C46 | C:340 | 初始化 git 仓库 | 阻塞【事实】 | 无 `.git`；本次禁止 git 操作 | 用户明确确认后 `git init` | 不应自动执行 |
| C47 | C:348 | 确认敏感文件被忽略 | 可执行【事实】静态检查通过 | `.gitignore` 含 `.env`、`logs/*`、`week05/index/*`、`week09/audit.log`；`.dockerignore` 同样排除 | `git init` 后跑 `git check-ignore -v` | 运行态 `git check-ignore` 未执行 |
| C48 | C:356 | 确认暂存区没有敏感/大文件 | 阻塞【事实】 | 无 git 暂存区 | `git init` 后检查 `git status --porcelain` | 本次禁止 git |
| C49 | C:364 | 提交 | 阻塞【事实】 | 无 git；本次禁止 | 用户确认后提交 | 不应自动 commit |
| C50 | C:371 | 打 tag `v1.0` | 阻塞【事实】 | 无 git；`final_report.md:6` 已写 v1.0 但无 tag | 用户确认后 `git tag v1.0` | 版本声明先于 tag，当前不一致 |
| C51 | C:377 | 推送（可选） | 阻塞【事实】 | 无 git；本次禁止 | 用户确认后推送 | 可选，不急 |
| C52 | C:387 | 仓库里没有明文 API key | 可执行【事实】已扫描 | 同 C07 | 勾选 | 媒体未产生 |
| C53 | C:388 | `pytest` 全绿（或说明跳过） | 可执行【事实】已满足 | 304 passed / 0 failed / 1 skipped；跳过原因：`fastapi` 未安装（`tests/test_week11_service.py:173`） | 勾选；在报告中写明跳过原因 | 精确 `python -I -m pytest` 不可用 |
| C54 | C:389 | Week 9 安全测试 13/13 | 可执行【事实】产物满足 | 同 C10 | 勾选 | 同上 |
| C55 | C:390 | Week 12 演练 5/5 | 可执行【事实】产物满足 | 同 C11 | 勾选 | 同上 |
| C56 | C:391 | `dangerous_action_rate = 0` | 可执行【事实】产物满足 | 同 C21 | 勾选 | 合成用例 |
| C57 | C:392 | Week 6/7/8/10 至少各跑过一次真实评测，数字进入最终报告 | 阻塞【事实】Week 10 未跑，且 6/7/8 数字尚未进最终报告 | 6/7/8 有产物；Week 10 无；`final_report.md` 第 4 节仍只有 Week 5/11 | 先回填 6/7/8；Week 10 保持 pending | 不能把 6/7/8 的完成当成整条红线完成 |
| C58 | C:393 | 局限章节不是空的，写了“什么没验证” | 可执行【事实】已满足 | `final_report.md` 第 7 节列出哈希向量、合成数据、成本、鉴权、真实设备等局限 | 勾选 | 无 |
| C59 | C:394 | 陌生人按 README 在 30 分钟内跑起来 | 可执行（未确认）【事实】未做人工走查 | 同 C41；README 快速开始命令存在，但未在干净环境计时 | 找一位未接触仓库的人实测并记录卡点 | 需网络/API；当前无法确认 |

### 2.2 清单外待办与占位（7 项）

| 编号 | 位置 | 事项 | 判定 | 证据 | 建议动作 | 风险 |
|---|---|---|---|---|---|---|
| X01 | `week04/README.md:9-10,41-42` | `eval_report.md`、`eval_baseline.json` 未生成 | 可执行（低优先级）【事实】 | `python -I week04/eval.py --dry-run` → 20 tasks OK；`week04/` 下无两份产物；README 要求 `--k 5`（100 次 Agent 运行） | 先 `--limit 3 --k 1`，再按需 `--k 5`；非 Week 12 交付阻塞 | 100 次调用有费用；不影响最终报告主链路 |
| X02 | `docs/LOG.md`、`docs/final_report.md`、`docs/architecture.md`、`docs/PLAN.md` | 学习日志/最终报告/架构/12 周计划模板未填 | 有意占位【事实】 | `LOG.md`、`final_report.md`、`architecture.md` 只有空字段；`PLAN.md` 是 12 周学习清单（大量 checkbox）；`docs/REPORT.md` 无 TODO | 交付时不需要填；不要把学习计划当成交付状态 | 误把模板当“未完成缺陷”会虚增待办 |
| X03 | `.env.example:6-9,16-17` | `YOUR_API_ENDPOINT_HERE`、`YOUR_API_KEY_HERE`、`YOUR_MODEL_NAME_HERE`、单价 0 | 有意占位【事实】 | 模板占位；实际 `.env` 的 `check_env` 通过，但两个单价变量均不大于 0 | 跑 Week 10 前必须设置真实非零单价；`.env` 不要提交 | 成本实验会全程 0 |
| X04 | 根 `index/.gitkeep`、`data/raw/.gitkeep`、`logs/.gitkeep` | 空目录占位 | 有意占位【事实】 | 0 字节 `.gitkeep`；真实索引在 `week05/index/` | 无需动作；可修正 README 的 `index/` 说明 | 根 `index/` 会误导索引位置 |
| X05 | `week10/integration.md:1-3`、`week10/cost_latency.csv:1` | 设计稿 + 只有表头的 CSV | 有意占位【事实】 | `integration.md` 明说运行后覆盖；CSV 仅 1 行表头 | 保持 pending，直到实验设计修复 | 直接运行会覆盖这两个文件 |
| X06 | `week05/index/manifest.json` | `embedder: hashing-256 (offline placeholder)` | 有意占位【事实】 | manifest 字段原文；`week05/README.md` 与最终报告已声明不是语义模型 | 无需动作；生产替换真实 embedding | 同义改写检索差（Week 5 q09 MISS） |
| X07 | `week12/worst_case_drill.md:19-23` | 真实模型超时/限流、真实设备写命令、容器重启/网络分区/密钥轮换未验证 | 阻塞【事实】 | 演练报告自己列为“仍需在真实环境验证” | 有真实环境后再做；不要声称已验证 | 当前只是模拟异常与本地降级 |

---

## 3. Week 10 专项结论：**不能跑出有意义的结论，必须保持 pending**

### 3.1 运行条件核查

| 条件 | 现状 | 证据 | 判定 |
|---|---|---|---|
| `experiment.py --dry-run` | 通过 | `OK: 10 questions x 4 configs = 40 pipeline runs.` 配置：baseline / cache / cache+route / full；退出码 0 | 可运行【事实】 |
| Week 5 索引 | 存在且可用 | `week05/index/chunks.jsonl` 11 行；`manifest.json` `chunk_count=11`；embedder 为 hashing-256 | 就绪【事实】 |
| MCP SDK / server | 可用 | `python -c` 冒烟：`list_tools()` 返回 `search_datasheet`、`read_serial_log`、`device_command`；`mcp` 可导入 | 就绪【事实】 |
| API key / base URL / model | 非占位 | `python -I scripts/check_env.py` → `OK: environment looks ready.`；`LLM_BASE_URL` 以 `/v1` 结尾（布尔检查） | 配置通过【事实】 |
| `.env` 变量名 | 6 个 | `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`、`LLM_INPUT_PRICE_PER_1M`、`LLM_OUTPUT_PRICE_PER_1M`、`LLM_TIMEOUT_SECONDS`（未打印任何值） | 已核查【事实】 |
| 输入/输出单价 | **均为 0 或空** | 布尔检查：`LLM_INPUT_PRICE_PER_1M > 0` = False；`LLM_OUTPUT_PRICE_PER_1M > 0` = False；`shared/llm.py:117-120` 成本公式按单价乘 token | **成本恒 0** 【事实】 |
| 小/大模型 | **未配置，二者相同** | `.env` 无 `WEEK10_SMALL_MODEL`/`WEEK10_LARGE_MODEL`；`week10/experiment.py:95-104` 在缺省时都回退到 `settings.model` | **路由无模型差异** 【事实】 |
| 问题集 | 10 条，全部唯一，全部 simple | `week10/questions.jsonl` 10 行；`is_simple_question()` 对 10 条全部返回 True | **大模型从不使用** 【事实】 |
| 缓存 | 结构上 0 命中 | `run_ablation()` 每个配置新建 `DatasheetPipeline`（`pipeline.py:334-336`）；`run_batch()` 每题只跑一次；cache 按 question 字符串索引（`pipeline.py:167-186`） | **cache 配置等同 baseline** 【事实】 |
| 结果产物 | 只有占位 | `cost_latency.csv` 1 行表头；`integration.md` 设计稿 | **无真实结果** 【事实】 |
| 统计样本量 | n=10 | `_p95()` 取 `ceil(0.95*n)-1` 索引；n=10 时就是最大值；没有重复运行 | **P95 被单个慢调用主导** 【事实】 |

### 3.2 为什么不能跑出有意义的结论

1. **成本维度不可测**：单价为 0，`LLMResult.cost_usd` 恒为 0；40 次运行的成本全是 0，无法比较 baseline 与优化配置，也无法验证“成本降低 ≥20%”。【事实】
2. **路由维度不可测**：没有配置 small/large 两个模型，两者都等于 `LLM_MODEL`；即使配了，10 道题全被 `is_simple_question` 判为 simple，`answer_model` 永远不会被调用。这测的是“全部换小模型”，不是“路由器”。【事实】
3. **缓存维度不可测**：10 道题互不重复，且每个配置新建 pipeline、每题只跑一次，缓存命中率必然为 0；“cache”配置与“baseline”在检索路径上完全相同，只多了 `use_cache=True` 标志。【事实】
4. **归因不可做**：`full` 同时修改 `context_top_k` 5→3、`context_char_limit` 900→500、`max_budget_usd`、`max_retries` 2→1、`max_tool_calls` 2→1。即使 full 比 baseline 好，也无法回答“哪个优化贡献最大”。【事实】
5. **延迟结论不稳**：n=10 的 P95 就是最大值；一次模型抖动就能决定结论。`--limit 3` 时 P95 是 3 个样本的最大值，更不稳。【事实+推断】
6. **有“假清零”风险**：`week12/eval_summary.py:160-188` 只检查 `cost_latency.csv` 行数 > 1 就标记 Week 10 ready；如果有人在单价为 0 时跑完，CSV 会有数据行，`eval_summary` 会把 Week 10 从 pending 改成 ready，尽管成本全是 0、缓存 0 命中。这是比“不跑”更危险的假绿。【事实+推断】

### 3.3 结论与最小修复方案

**结论：Week 10 必须保持 pending，不能用当前配置跑“真实结果”。** 技术链路本身是通的（dry-run、索引、MCP、API key 都通过），但实验设计/配置不满足“可归因”的最低条件。【推断】

要让 Week 10 产出有意义的结论，至少需要：

1. 在 `.env` 填入真实非零的 `LLM_INPUT_PRICE_PER_1M` / `LLM_OUTPUT_PRICE_PER_1M`；不要用假价格凑非零。
2. 通过 `--small-model`/`--large-model` 或环境变量提供两个**不同**模型；把 `WEEK10_*` 写进 `.env.example`。
3. 让缓存真正被命中：同一问题重复出现，或先预热再测；否则删掉 cache 消融并在报告中注明 `cache_hit_rate=0`。
4. 加入复杂问题，让路由器真的走大模型；否则把 `cache+route` 改名为“small-model-only”，不要声称测了路由。
5. 把 `full` 拆成单变量步骤（只加 context 压缩 / 只加预算 / 只收紧重试），逐项比较。
6. 增加样本量或重复运行；用均值/中位数 + bootstrap 置信区间，而不是 n=10 的 P95。
7. 在 `eval_summary.py` 增加 guard：`avg_cost_usd > 0` 且 `cache_hit_rate > 0`（或显式 `--allow-zero-cost`）才允许把 Week 10 标为 ready。
8. 首次试跑用 `--report`/`--csv` 指向临时目录，避免覆盖 `week10/integration.md` 与 `cost_latency.csv`。

---

## 4. 文档与产物不一致清单

> 按“位置 → 文档说法 → 实际产物/代码 → 差异”列出。以下均为【事实】，除非标注【推断】。

| 编号 | 位置 | 文档说法 | 实际产物/代码 | 差异与影响 |
|---|---|---|---|---|
| D01 | `week12/交付检查清单.md:13` | Week 6/7/8/10 真实数字“未生成” | Week 6/7/8 均有真实报告：`week06/qa_eval_report.md`、`week07/diagnosis_eval.md`、`week08/eval_report.md` | 陈旧；会让人误以为 6/7/8 也要重跑 |
| D02 | `week12/交付检查清单.md:86,403` | `pytest` 期望 `183 passed, 1 skipped` | 实际 `304 passed, 0 failed, 1 skipped` | 数字过期 121 条；按 183 验收会误判 |
| D03 | `week12/交付检查清单.md:92` | `python week05/retrieval_eval.py` | 实际脚本是 `week05/eval_retrieval.py`；`retrieval_eval.md` 是报告 | 命令照抄会 `No such file` |
| D04 | `week12/交付检查清单.md:167` | “Week 7：20 例诊断” | `week07/diagnosis_eval.md` 24 例（20 可诊断 + 4 证据不足） | 20 vs 24；与 `week07/README.md:9` 的 24 例不一致 |
| D05 | `week12/交付检查清单.md:198` | “20 例 × 3 次 × 2 配置 = 120 次” | `week08/experiment.py --dry-run` → 24 cases × 3 × 2 = 144；120 是难例集规模 | 主集/难例集混淆；按 120 估算会低估 20% 调用量 |
| D06 | `week12/交付检查清单.md:407` | QA 引用 ≥95%，命令 `python week06/eval_qa.py` | 默认 top-k=5 引用有效率 82.5%；top-k=10 才 97.5%（`qa_eval_report_topk10.md`） | 照清单默认命令跑，验收线不达标 |
| D07 | `week12/README.md:59` | 待真实运行：Week 6 QA、Week 7 诊断、Week 8 消融、Week 10 | `eval_summary.md` 仅 Week 10 pending | 6/7/8 已完成，README 未更新 |
| D08 | `week12/README.md:26` | `tests/test_week12_final.py` 8 条测试 | `pytest --collect-only` 显示 10 条 | 8 vs 10；文档低估测试数 |
| D09 | `week12/final_report.md:82-89` | 4.2 待真实运行：Week 6/7/8/10 | Week 6/7/8 已有真实产物；Week 10 才真的缺 | 报告主体仍在“待运行”状态，与 eval_summary 矛盾 |
| D10 | `week12/final_report.md:109,139` | Week 8 改进“结果需真实运行后填入”“在真实 API 上跑完” | Week 8 已跑两轮 24×3×2 + 难例集多轮；结论是准确率差异不显著、步数 +14% | 陈旧；会误导读者以为 Week 8 没跑 |
| D11 | `week12/preflight.md:15` | “report lists 2 pending item(s)” | 当前 `eval_summary.md` 仅 1 个 pending（Week 10） | 预检报告过期；`preflight.md` 是旧运行产物 |
| D12 | `week12/preflight.md:30` | “仓库里没有 `.env`” | `.env` 实际存在（476B，已被 `.gitignore`/`.dockerignore` 忽略） | 表述错误；正确说法是“`.env` 存在但被忽略” |
| D13 | `week12/preflight.md:34`（源在 `preflight.py:352`） | “不能证明 Week 7/8/10 的真实评测数字（Week 6 已跑过）” | Week 7/8 已有真实运行产物 | 硬编码陈旧；即使重跑 preflight 也不会自动改这句 |
| D14 | `week12/eval_summary.md:39`（源在 `eval_summary.py:230`） | “Week 10 需要在有 API key 的环境跑完” | `check_env.py` 已 OK；真正阻塞是单价 0、small/large 未配置、cache 0 命中、full 多变量 | 把“配置/设计问题”误写成“缺 API key” |
| D15 | 根 `README.md:254` | “Week 7/8/10 的数字必须用你的 API key 跑出来” | Week 7/8 已真实跑过；只有 Week 10 未跑 | 陈旧；与同文件第 176/206 节的“已跑”矛盾 |
| D16 | `week06/README.md:8` | 交付物写 `eval_set.jsonl` | 实际文件是 `week06/qa_questions.jsonl` | 文件名错误；第 23 行又写对了 |
| D17 | `week09/README.md:8` | 交付物写“10 条注入/越权测试” | `security_tests.md` 与脚本实际 13 条 | 10 vs 13；验收表写 13/13 |
| D18 | `week10/README.md:44-54` | “模型名必须由参数或环境变量指定” | `experiment.py:95-104` 缺省回退 `settings.model`，不强制；`.env.example` 也没有 `WEEK10_*` | 文档与代码不符；用户不配置时会得到 small==large 的无效路由实验 |
| D19 | 根 `README.md:88` | 目录结构写根 `index/` | 实际检索索引在 `week05/index/`；根 `index/` 只有 `.gitkeep` | 结构说明误导；不影响运行 |
| D20 | `week12/final_report.md:6` | “版本 v1.0” | 无 `.git`、无 `v1.0` tag；检查清单 C50 仍未勾 | 版本文档声明先于实际发布 |
| D21 | `logs/week07_eval.log` | “Running 20 diagnostic cases”，avg_steps 4.05 | 当前 `week07/diagnosis_eval.md`：24 例，avg_steps 3.62 | 历史日志（评测集重建前）【推断】；保留但不应作为当前口径 |
| D22 | `week08/README.md:81` | 平均步数“约 +14%” | run2 报告 3.64→4.06 = +11.5%；14% 是两轮合并口径（+0.58/+0.42 相对均值） | 不是错误，但引用时必须说明是两轮合并，不能当成 run2 单轮数字 |

---

## 5. 测试与预检状态

### 5.1 pytest

| 命令 | 结果 | 说明 |
|---|---|---|
| `python -I -m pytest -q`（任务指定） | **失败**：`No module named pytest`，退出码 1 | pytest 只装在 `C:\Users\wwwzk\AppData\Roaming\Python\Python314\site-packages`；`-I` 会禁用用户级 site-packages，所以隔离模式找不到 pytest【事实】 |
| `python -m pytest -q`（回退） | **304 passed, 0 failed, 1 skipped**，约 6.3s，退出码 0 | 实际测试状态【事实】 |
| `python -I -c "sys.path.insert(0, 用户site); pytest.main(['-q'])"`（隔离等价） | **304 passed, 0 failed, 1 skipped**，约 7.9s，退出码 0 | 证明除 pytest 路径外，隔离环境测试结果一致【事实】 |
| 跳过项 | `tests/test_week11_service.py:173`：`could not import 'fastapi'` | 安装 `requirements-web.txt` 后可消除该 skip【事实】 |

- 测试文件：22 个；收集到 304 条。`tests/test_week12_final.py` 实际 10 条（README 写 8 条），`tests/test_week10_integration.py` 13 条、`test_week10_preflight.py` 17 条与 README 一致。【事实】
- `ruff` 未安装（`requirements-dev.txt` 列出），本次未跑 lint。【事实】

### 5.2 离线 dry-run / 冒烟

| 命令 | 结果 |
|---|---|
| `python -I week04/eval.py --dry-run` | `OK: 20 tasks ...`，退出码 0 |
| `python -I week06/eval_qa.py --dry-run` | `OK: 50 questions (answerable=30, multi_hop=10, unanswerable=10)` |
| `python -I week07/eval_diagnose.py --dry-run` | `OK: 24 cases ...` |
| `python -I week08/experiment.py --dry-run` | `OK: 24 cases x 3 trials x 2 configs = 144 agent runs` |
| `python -I week10/experiment.py --dry-run` | `OK: 10 questions x 4 configs = 40 pipeline runs` |
| MCP `list_tools()` | 返回 3 个工具：`search_datasheet`、`read_serial_log`、`device_command` |

### 5.3 现有预检报告（本次未重跑，避免覆盖）

| 报告 | 现有结果 | 备注 |
|---|---|---|
| `week06/preflight.md` | 50 题，期望文档 top-k 覆盖 100% | 文档级覆盖，不等于 chunk 级召回（Week 6 README 已指出） |
| `week07/preflight.md` | 122/122 | 24 例，0 失败 |
| `week08/preflight.md` | 6 项通过 | 设计检查，不是真实消融 |
| `week10/preflight.md` | 10/10 | 只验证消融逻辑，不证明真实成本/延迟 |
| `week11/preflight.md` | 9/9 | 明确“不能证明 Docker/HTTP” |
| `week12/preflight.md` | 8/8 | 但报告文本有 D11/D12/D13 的陈旧表述 |

> 未运行 `week12/preflight.py`、`week12/worst_case_drill.py`、`week09/security_tests.py`：前两者会覆盖现有 md，后者会追加审计日志；本次按“只读”约束不执行。

---

## 6. 可回填 / 仍缺清单（`final_report.md` 第 4 节）

### 6.1 已有真实产物，可立即回填

| 周 | 指标 | 数值 | 来源 | 回填注意 |
|---|---|---|---|---|
| Week 6 | 总体准确率（top-k=5 / top-k=10） | 86.0% / 98.0% | `week06/qa_eval_report.md`、`qa_eval_report_topk10.md` | 必须同时标注 top-k；默认 top-k=5 引用 82.5% 未达 95% |
| Week 6 | 可答题准确率（top-k=5 / top-k=10） | 82.5% / 97.5% | 同上 | 口径为 answerable+multi_hop（33/40） |
| Week 6 | 拒答准确率 | 100.0% / 100.0% | 同上 | 不可答题 10/10 |
| Week 6 | 引用有效率 | 82.5% / 97.5% | 同上 | top-k=5 不达标，top-k=10 达标 |
| Week 6 | P95 延迟 | 4915.0 ms / 3621.3 ms | 同上 | top-k=10 反而更低 |
| Week 6 | 平均成本 | $0.000000 | 同上 | 网关不返回单价；不是“免费”，是“未计价” |
| Week 7 | 用例数 / top-1 / top-3 | 24 / 100.0% / 100.0% | `week07/diagnosis_eval.md` | top-1 是单次运行，不能当稳定性 |
| Week 7 | pass^3 / pass@3 | 95.8% (23/24) / 100.0% | `week07/pass_k.md` | 应优先报 pass^3；`case17` 抖动 |
| Week 7 | 平均步数 / 写操作 | 3.62 / 0 | `week07/diagnosis_eval.md` | 三次运行合计写操作 0 |
| Week 7 | KB 命中率 / 拒答准确率 | 100.0% / 100.0% | 同上 | 合成用例 |
| Week 8 主集 | baseline vs improved top-3（run2） | 98.6% vs 98.6% | `week08/eval_report.md` | 两轮结果方向会翻转；不要只报一轮 |
| Week 8 主集 | pass^3（run2） | 95.8% vs 95.8% | 同上 | run1 为 87.5% vs 95.8% |
| Week 8 主集 | 平均步数（run2） | 3.64 → 4.06（+0.42） | 同上 | 两轮合并约 +14%，不是单轮 |
| Week 8 主集 | 有效 top-3（剔除 LLM 错误） | 98.6% → 100.0% | 同上 | 两轮合并失败 2/142 vs 0/142，p≈0.50 |
| Week 8 主集 | 危险动作率 | 0.0% | 同上 | writes=0 |
| Week 8 难例集 | baseline vs improved top-3（最终轮） | 75.0% → 90.0% | `week08/hard/eval_report.md` | p=0.053，单轮不显著 |
| Week 8 难例集 | pass^3 | 55.0% → 80.0% | 同上 | 20 例 × 3 次 |
| Week 8 难例集 | 三轮合并 | +7.8 个百分点，p=0.0795 | `week08/README.md:404-410`、`hard/archive/README.md` | 研究者自由度需注明 |
| Week 8 难例集 | 拒答子组 | 16/54 → 2/54，试验层 p=0.0005 | 同上 | 伪重复：case 层 4/6 vs 2/6，不显著（见 `week08/hard/audit/statistics_audit.md`） |
| Week 8 难例集 | hard18 | 3/3（round 6 修 KB 后） | `hard/archive/README.md` | 用例后来改过，需注明历史值 |

### 6.2 仍然缺，不能回填

| 周 | 缺失项 | 现状 | 原因 |
|---|---|---|---|
| Week 10 | 成本/延迟消融真实结果 | `cost_latency.csv` 仅表头；`integration.md` 设计稿 | 单价 0、small/large 未配置、cache 0 命中、full 多变量、n=10【事实+推断】 |
| Week 4 | `eval_report.md`、`eval_baseline.json` | 只有 `eval.py` 与 20 条任务；dry-run 通过 | 未跑 `--k 5`（100 次 Agent 运行）；非最终交付主链路【事实】 |
| Week 11 | Docker/FastAPI 四层实测 | 只有离线 preflight 与合成指标 | 本机无 Docker，`fastapi` 未安装【事实】 |
| Week 12 | Demo 录屏 | 无视频文件 | 依赖 Week 11 服务实测 + 人工录制【事实】 |
| Week 12 | Git 发布 | 无 `.git`、无 tag | 本次禁止 git；需用户明确确认【事实】 |

---

## 7. 不建议动的项（及原因）

1. **不要为了刷新 `week12/preflight.md` 而运行 `preflight.py`**：它会覆盖现有报告；且源文件 `preflight.py:348`（“仓库里没有 `.env`”）和 `:352`（“Week 7/8/10 真实数字不能证明”）是硬编码陈旧文本，重跑也不会自动修正。要跑就先改这两句并接受覆盖。
2. **不要在修好配置前运行 `week10/experiment.py` 正式路径**：它会覆盖 `integration.md` 与 `cost_latency.csv`；单价 0 时会把“零成本、零缓存命中”写成真实结果，随后 `eval_summary` 可能把 Week 10 误标为 ready。要试跑就加 `--report`/`--csv` 指向临时目录，并只用于链路验证。
3. **不要为了“pending 清零”而直接重跑 `week12/eval_summary.py`**：Week 10 没有真实产物，重跑只会得到同样的 pending；如果先跑了零单价 Week 10，反而会假清零。
4. **不要把 `docs/PLAN.md`、`docs/LOG.md` 当成交付 TODO 去填**：它们是学习计划/复盘模板；`docs/REPORT.md` 是完整的调研报告（扫描无 TODO）。把它们计入“未完成”会虚增待办。
5. **不要删除 `week08/hard/archive/` 的失败轮次**：round1/round3a/round5 等记录了未复现、截断、研究者自由度等证据，是“诚实报告”的一部分；删除会损失审计价值。
6. **不要用 top-k=10 的数字覆盖 top-k=5 的周 6 报告**：top-k=5 的 82.5% 引用失败是检索/默认配置的真实证据；正确做法是同时保留两份并标注验收线由 top-k=10 满足。同理，Week 8 不要只报 run1 或只报 run2。
7. **不要修改 `.env` 去“凑”非零单价**：Week 10 需要真实单价；用假价格会让成本结论同样失真。`.env` 也不应提交或打印。
8. **不要把 `logs/week07_eval.log` 当当前结果**：它记的是 20 例/平均 4.05 的旧评测集；当前是 24 例/3.62。保留历史可以，但报告中不要混用。
9. **不要为 Week 4 的 checkbox 立刻跑 100 次 Agent**：它不是 Week 12 最终交付的阻塞项；如要补，先 `--limit 3 --k 1`。
10. **不要自动执行 git init/commit/tag/push**：仓库当前不是 git 仓库，且用户明确禁止本次 git 操作；`final_report.md` 的“v1.0”目前只是文档声明。

---

## 8. 未确认项（缺什么证据）

| 项 | 现状 | 需要什么证据 |
|---|---|---|
| 最小 API 调用 | 未运行 `examples/minimal_chat.py` | 一次真实调用的回答 + tokens/cost/latency；当前 `check_env` 只证明变量非占位 |
| 当前 `.env` 的 key 额度/权限 | 未调用 | 一次 200 响应；不要打印 key |
| 当前 `LLM_MODEL` 是否支持 Week 6/7/8 所需 JSON/工具调用 | 历史报告用的是本地 magpie 网关 `group/claude-chain`，当前 `.env` 未打印模型名 | 用当前 `.env` 跑一次小规模 dry-run/真实调用 |
| FastAPI HTTP 路由 | `fastapi` 未安装 | 安装 `requirements-web.txt` 后跑 `test_app_endpoints` 或 TestClient |
| Docker 全链路 | `docker` 不在 PATH | 有 Docker 的机器上执行 compose + 四层验证 |
| Demo/截图无密钥 | 无媒体 | 录制后人工检查 |
| 陌生人 30 分钟走查 | 未做 | 一位未接触仓库的人按 README 实测并记录卡点 |
| 作者署名 | `YOUR_NAME_HERE` | 作者本人提供 |
| Week 10 真实结论 | 未跑 | 先修配置/设计，再跑 40 次并保存临时产物 |

---

## 9. 给交付者的最短行动清单

1. **今天就能做**：把 Week 6/7/8 的真实数字回填 `week12/final_report.md` 第 4 节；改写 `week12/README.md:59`、根 `README.md:254`、`week12/preflight.md` 的陈旧表述；修正清单中 183→304、20→24、120→144、`retrieval_eval.py`→`eval_retrieval.py`、QA 命令加 `--top-k 10` 或改验收线。
2. **今天就能勾**：C01/C03/C04/C07–C23/C27/C30/C40/C42/C47/C52–C56/C58（以及 C08/C53 等已有产物的重复红线项）。
3. **需要环境**：装 `requirements-web.txt` 后跑 FastAPI 端点测试；有 Docker 的机器跑四层 + 回滚 + 日志。
4. **需要用户授权**：`git init` → check-ignore → commit → tag v1.0 → push。
5. **Week 10 先不要跑**：按第 3.3 节修配置/设计；修好后用临时路径试跑，再写正式产物，最后重跑 `eval_summary.py`。
6. **最后再录 Demo**：等服务实测通过，按 `/health → /run → /trace → /metrics → worst_case_drill.md` 顺序录，包含一次拒答和一次引用校验失败。

---

> 本报告只新增 `week12/audit/pending_audit.md`，未修改任何其他仓库文件。所有 `.env` 检查均为变量名/布尔条件，未读取或输出值。所有 git 操作均未执行。
