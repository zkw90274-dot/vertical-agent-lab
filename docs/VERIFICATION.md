# 本轮实测验证记录（VERIFICATION）

> 记录日期：2026-12-19
> 基线：`bd7505e`（`chore: import vertical-agent-lab-template snapshot as baseline`）
> 执行者：会话 C（WS-C：CI / 环境 / 仓库卫生）
> 原则：只记录实际执行过的命令与真实输出；未执行的项如实标 blocked / pending。
> 说明（2026-12-24 维护）：本文件按轮次追加；§1–§7 中较早的 pending / blocked 状态以最新小节（§8 Docker、§9 N1、§10 MCP 迁移与文档维护、§11 依赖锁定、§12 N1 文献与实验、§13 R10 缺口检索与 H4/H5/H6、§14 Tern 交互控制台、§15 R12 Agent 坑与优化调研、§16 R13 P0+P1 补强、§17 Tern 配置页与本地 Magpie 路由组、§18 项目深度维护、§19 Tern 界面重构、§20 Tern 界面生产稿 v1 实施、§21 方向调研 P0 信任闭环与评测治理、§22 P0–P2 全量验收复核、§23 失败归因与多跳检索 round 2、§24 P2 混合检索与 claim checker round 2）为准。

## 1. 环境

| 项 | 实测值 |
|---|---|
| 操作系统 | Windows 11 Pro 10.0.26300 |
| Shell | Git Bash |
| 系统 `python` | Python 3.14.6（`D:\Path\python\python.exe`） |
| 本机 3.11 | 未预装（`py -3.11 --version` → `No suitable Python runtime found`） |
| 项目虚拟环境 | `.venv/`（已被 `.gitignore` 忽略），经 `uv venv --python 3.11 --seed .venv` 创建 → **CPython 3.11.14**（与 CI `python-version: "3.11"`、`pyproject.toml` 的 `requires-python = ">=3.11"` 对齐） |
| Docker | 未安装：`docker --version` → `bash: line 1: docker: command not found`（exit 127） |
| `.env` 自检 | `python scripts/check_env.py` → `OK: environment looks ready.`（exit 0，仅校验，不打印值） |

venv 中关键依赖版本（`pip list`）：

- pytest 9.2.0、ruff 0.17.8
- fastapi 0.168.3、uvicorn 0.58.0、starlette 1.11.1
- mcp 2.4.0
- pymupdf 2.3、pymupdf4llm 2.3
- httpx 0.29.0、python-dotenv 1.2.4、pydantic 2.14.4

## 2. 实际命令与输出摘要

### 2.1 安装四组依赖

```bash
.venv/Scripts/python.exe -m pip install \
  -r requirements-dev.txt -r requirements-rag.txt \
  -r requirements-mcp.txt -r requirements-web.txt
```

结果：exit 0，全部从 PyPI 正常下载/安装（网络可用，`curl -sI https://pypi.org/simple/pytest/` → HTTP 200）。

### 2.2 构建 Week 5 索引

```bash
.venv/Scripts/python.exe week05/ingest.py
```

结果：exit 0

```
Documents: 3
  - errata_notes (pages=1, version=unknown)
  - stm32f103_datasheet (pages=3, version=unknown)
  - tps54331_datasheet (pages=3, version=unknown)
Chunks: 11
Index: week05/index
Manifest: week05/index/manifest.json
```

产物：`week05/index/chunks.jsonl`（4533 B）、`week05/index/manifest.json`（946 B）——均在 `.gitignore` 排除范围内，不进入版本控制。

### 2.3 全量测试（venv）

```bash
.venv/Scripts/python.exe -m pytest -q
```

结果：exit 0，**320 passed in 2.66s**（墙钟约 4 s），**0 failed / 0 error / 0 skipped**。

> 说明：本次运行发生在会话 A/B 尚未落盘改动时；A/B 完成后的最终全量复跑由编排者执行（任务书 §5）。

### 2.4 `test_week11_service` 由 skipped 变为 passed

```bash
.venv/Scripts/python.exe -m pytest -q tests/test_week11_service.py tests/test_week12_final.py -v
```

结果：**20 passed in 0.56s**（`test_week11_service.py` 10 passed，`test_week12_final.py` 10 passed）。

- 先前 skipped 的原因：`tests/test_week11_service.py:173` 有 `pytest.importorskip("fastapi")`。
- 安装 `requirements-web.txt`（含 fastapi）后该模块正常收集并全部通过。

### 2.5 测试副作用修复与哈希验证

- 修改 `week12/worst_case_drill.py`：`main(out_path: Path | None = None)`，无参时仍写 `DEFAULT_REPORT`（保持原 CLI 行为）；测试 `test_drill_cli(tmp_path)` 改为写入 `tmp_path`。
- 受控文件 `week12/worst_case_drill.md` 的 SHA-256（pytest 前 / 后 / 默认 CLI 运行后）：

```
713d4e85d8628fbe34026dc64b84ab056af001a7b15fc38338c812e67a3c3afc  (三次完全一致)
```

- `git diff --name-only -- week12/worst_case_drill.md` → 空输出。
- pytest 前后对全部 336 个受控文件做 `sha256sum` 快照并 `diff`：**IDENTICAL**（无任何受控文件被测试改写）。
- 默认 CLI 复核：`.venv/Scripts/python.exe week12/worst_case_drill.py` → exit 0，5 个场景全 PASS，生成内容与原有 `week12/worst_case_drill.md` 逐字节相同。
- 其它测试写盘核查：
  - 其余写入均落 `tmp_path`（如 `eval_summary`、`audit.log`、各 preflight `--report`）。
  - `tests/test_week06_preflight.py:122` 会向仓库相对路径写 `week06/_preflight_test.md`，随后 `unlink()`；全量 pytest 后 `git status` 无未跟踪文件。不属会话 C 所有权，未修改，仅记录为残余风险（若测试中断可能残留未跟踪文件）。

### 2.6 CI 静态核对（`.github/workflows/ci.yml`）

步骤顺序：

1. `actions/checkout@v4`
2. `actions/setup-python@v5`，`python-version: "3.11"`
3. `pip install -r requirements-dev.txt -r requirements-rag.txt -r requirements-mcp.txt -r requirements-web.txt`
4. `python week05/ingest.py`
5. `python scripts/verify_docs_consistency.py`
6. `python -m pytest -q`

本机按同等命令（venv 内 Python 3.11.14）逐条复跑：第 1–4、6 步均通过。第 5 步当前受阻：`scripts/verify_docs_consistency.py` 由会话 A 新建，截至本记录时文件尚不存在（运行报 `can't open file ... [Errno 2]`, exit 2）；CI 步骤已按要求写入，待会话 A 产出后即可执行。

### 2.7 仓库卫生（G5 相关实测）

- `git check-ignore -q .env && echo OK` → `OK`
- `git ls-files | grep -Ei '(^|/)\.env$|\.pdf$'` → 无匹配
- `git log --oneline` → 仅 `bd7505e chore: import vertical-agent-lab-template snapshot as baseline`（本轮提交由编排者统一执行，会话 C 未执行任何 git 写命令）
- 全量 pytest 后 `git status --short` 仅含会话 C 的 3 个已修改文件，无未跟踪文件。

## 3. blocked / pending 项

| 项 | 状态 | 证据 / 说明 |
|---|---|---|
| Docker 容器化实测（任务书 U5） | **blocked** | 本机无 Docker：`docker --version` exit 127 |
| `python scripts/verify_docs_consistency.py`（G1） | **pending（依赖会话 A）** | 脚本尚未存在，运行 exit 2；CI 步骤已加 |
| 会话 A/B 完成后的全量 pytest 复跑（G0/G2/G3） | **pending（编排者执行）** | 本记录 320 passed 为 A/B 改动前的实测 |
| `tests/test_week06_preflight.py` 相对路径临时文件 | 观察项（未改） | 测试内创建并删除，正常结束无残留；不属会话 C 所有权 |

## 4. 编排者最终复核（2026-12-19，会话 A/B/C 全部完成后）

> 本节为最终状态；与 §2.6 第 5 步、§3 的 pending 行冲突时以本节为准。

| 门 | 命令（`.venv/Scripts/python.exe`，Python 3.11.14） | 结果 |
|---|---|---|
| G0/G4 | `python -m pytest -q` | **347 passed in 1.82s**（0 failed / 0 skipped；A/B 改动后） |
| G1 | `python scripts/verify_docs_consistency.py` | **SUMMARY: 14 passed, 0 failed**（exit 0；§2.6 第 5 步现已通过） |
| G2 | `python week10/experiment.py --dry-run`；`python week10/preflight.py`；`python week12/eval_summary.py` | 三条均 exit 0；preflight 12/12；`eval_summary.md` 中 Week 10 仍 `pending`；`week10/cost_latency.csv` 仅表头 1 行 |
| G3 | `tests/test_week12_eval_summary_guard.py`（11 条守卫）+ 测试集整体 | 通过 |
| G5 | 重复执行 G1/G2 与 pytest 前后对比 `git ls-files` 哈希；`git status --porcelain` | 受控文件哈希一致；状态为空 |

- 提交：`8d40da4`（docs，14 文件）· `e220ec3`（fix(week10)，16 文件）· `30e5f13`（chore(ci)，4 文件）；基线 `bd7505e`。
- 仍未闭环：Docker 实测（U5，本机无 Docker）；Week 10 真实运行（U2，需两个模型+真实单价）；`docs/LOG.md` 的时间栏按设计为「未记录」；`week06` 默认 `top-k=5` 引用有效率 82.5% < 95% 验收线保留未达标事实。

## 5. 第二轮复核（会话 D：Week 10 蚂蚁数科真跑，2026-12-19）

> 用户答复：目标 = 开源 / 能力练习；授权使用 Magpie 的蚂蚁数科模型；署名如实。

| 项 | 结果 |
|---|---|
| 网关与模型 | Magpie `http://127.0.0.1:3424/v1`；small=`maas-api-antdigital/deepseek-v4.1-flash-1214`（$0.15/$0.60 per 1M tokens），large=`maas-api-antdigital/qwen4-max`（$1.413/$4.24 per 1M tokens）；单价取自 `GET /v1/models/<id>` 的 `pricing.prompt/completion`（每 token × 1e6） |
| 小试 | 2 题（q01 simple + q11 complex）× 5 配置 × 2 轮 = 20 次；`qualified=true`、cache 0.5、双模型各 2 次、无错误（`logs/week10_trial/`，gitignored） |
| 正式运行 | 12 题 × 5 配置 × 2 轮 = **120 次**，errors=0、budget_errors=0；第一次正式运行被 Kettu 重启中断（无产物），以 `python -u` 重跑完成（22:10:13→22:18:20，EXIT=0） |
| 结果 | 5 配置准确率均 **91.7%**（22/24，q11 两轮失分）；baseline → 最终配置：平均成本 $0.001116 → $0.000393（**−64.8%**），延迟均值 5745.2 → 2018.2 ms（**−64.9%**）；baseline 一次 65 s 长尾拉高均值/CI；预算上限本轮未触发（120 次总成本 < $0.05） |
| meta | `week10/experiment_meta.json`：qualified=true、blockers=[]、cache.cache_hit_rate=0.5、routing small 20 / large 4、pricing.models 记录两模型单价与来源 |
| eval_summary | 重跑后 Week 10 行 `已生成 | ready`，pending 0 条；`eval_table.csv` 同步 |
| 测试 / 一致性 | `.venv` 全量 pytest **355 passed**（347 + 8 新测试）；`scripts/verify_docs_consistency.py` **14/14 PASS**（`check_eval_summary_state` / `check_final_report` 已随新状态更新） |
| 署名 | `week12/final_report.md` 作者改为 `zkw90274-dot（AI 协作生成，见 docs/LOG.md）`；`docs/LOG.md` 披露保留 |
| 仍 blocked | Docker 实测（U5，本机无 Docker）；Week 11 `metrics_report` 仍为合成样例；W6 默认 top-k=5 引用 82.5% < 95% 保留未达标事实 |

## 6. 第三轮复核（会话 E/F：N4 / N5 / N6，2026-12-19）

| 项 | 结果 |
|---|---|
| N4 统计审计外化 | 新增 `tools/stats_audit.py`（纯标准库：Fisher / McNemar 精确 p、ICC(1)、设计效应、有效 n、精确功效与所需样本量）、`tests/test_stats_audit.py`（9 条，含真实归档复算）、`docs/articles/statistics-audit.md`（约 1800 字）；README 增「文章与工具」入口。复算与 `statistics_audit.md` 一致：ICC 0.4064/0.3055、有效 n≈42/52、round 11 1 修好/4 弄坏/2 两臂都失败、McNemar p=0.375 |
| N5 报告勘误 | v4（并同步 `docs/REPORT.md`）：§4.3 chunk 级 top-5 召回 95% → **85%（34/40，口径写明）**；附录 B #6/#9/#10 归因修正（#6 属 v4 起草期自查，非 v3 说法）；§4.5 补小写 must 说明；§2.3 引文、§6.7 45% 基线、素材统计核对修正；未改章节编号 |
| N6 收尾 | `tests/test_week06_preflight.py` 临时文件改 `tmp_path`；`week12/交付检查清单.md` 按证据勾选 39/59（余下为 Docker、Demo、tag、陌生人走查等未验证项，如实未勾）；§0 FastAPI 状态更新为 TestClient 10 passed |
| 验收 | `.venv` 全量 pytest **364 passed**；`scripts/verify_docs_consistency.py` **14/14 PASS**；提交 `387f079`（N4）、`bab5311`（N5/N6） |
| 仍未闭环 | Docker 实测（U5）；Demo 录屏（用户决定不做）；`v1.0` tag（本轮打）；陌生人走查未做 |

## 7. 第四轮复核（会话 G：R4 静态展示页，2026-12-20）

| 项 | 结果 |
|---|---|
| 页面 | `docs/showcase/index.html`：单文件、内联 CSS/JS、无外部请求；三视图（Datasheet QA 回放 / 串口诊断回放 / 评测总览）；`docs/index.html` 入口（meta refresh → `showcase/index.html`） |
| 录制数据 | `docs/showcase/showcase_data.json`：4 条真实录制（模型 `maas-api-antdigital/deepseek-v4.1-flash-1214` via Magpie，`2026-12-20T03:09:41Z`）：QA q03 可答（引用校验通过）、q41 拒答；诊断 case01 成功（KB-106，证据 O1–O3）、case21 证据不足拒答；4 条均首次成功、未重试 |
| 录制脚本 | `scripts/record_showcase.py`：`--dry-run` 离线校验 exit 0；真实重录原子写入并注入 HTML 数据块 |
| 测试 | `tests/test_showcase.py` 13 条（fixture schema、引用原文回查、时间线证据、HTML 无外链/含数据、dry-run）；venv 全量 **377 passed**；`verify_docs_consistency.py` **14/14 PASS** |
| 浏览器复核 | 本地 `http.server` + Kettu 浏览器逐视图检查：QA 可答/拒答、诊断成功/拒答、评测总览均渲染正常；HTML 无任何 `http(s)` 外链 |
| 评审补丁 | 评测总览 Week 8 卡片补注「run1 单轮；run2 方向翻转；两轮合并有效样本 2/142 vs 0/142，Fisher p≈0.50 不显著；唯一稳定差异为步数 +14%」（编排者补充） |
| 提交 | `abf2a33` docs(showcase)（6 文件） |


## 8. 第五轮复核（会话 H：R5 Docker 实测，2026-12-20）

> 环境：Windows 11 + Docker Desktop（Linux 容器，`docker 29.10.2` / `docker compose v5.8.1`，`docker info` 报 32 CPU / 16.6 GB）。
> 约束：未改 `.env`、未打印 `.env` 或任何 key；未执行 git 写命令；所有临时 override 文件放在仓库外（`cc/.r5-tmp/`）。

| 项 | 结果 |
|---|---|
| R5-1 构建 | `docker compose build` exit 0，首次 **33.4 s**（拉 `python:3.11-slim` + `pip install -r requirements-web.txt` + 镜像内 `python week05/ingest.py`：3 份文档 / 11 chunks，索引 `/app/week05/index/{chunks.jsonl,manifest.json}`）；镜像 `vertical-agent-lab:latest` **270 MB**（ID `fdb8ce52bd2a`）。`docker-compose.yml` 增加 `image: vertical-agent-lab:latest` 固定镜像名（回滚需要，见 §8 回滚行） |
| R5-3 容器内访问本机 Magpie | 容器内 `host.docker.internal` 解析为 `192.168.65.254`，`GET http://host.docker.internal:3424/v1/models` 返回 **200**，无需 TCP 转发。做法：仓库外临时 override 用 `environment.LLM_BASE_URL: http://host.docker.internal:3424/v1` 覆盖 `env_file` 注入的值（`.env` 未动），`docker compose -f docker-compose.yml -f <override> up -d` |
| 本机端口冲突 | 宿主 `0.0.0.0:8000` 被系统服务 `iphlpsvc`（svchost PID 6072）占用。首次 override 只写 `ports: ["127.0.0.1:8010:8000"]` 时 compose 合并两端口的 `ports` 列表，同时发布 `0.0.0.0:8000` 与 `127.0.0.1:8010`；容器 healthy，但 `curl http://127.0.0.1:8000/health` 超时（HTTP 000），`8010` 正常。最终用 `ports: !override ["127.0.0.1:8010:8000"]` 替换（`docker compose config` 仅见 `published: "8010"`），实跑 healthy、`/health` 200。已写入 `week11/runbook.md` §11 |
| R5-2 `/health` | `{"status":"ok","ready":true,"error":null,"uptime_seconds":37.9,"version":"week11"}`，HTTP 200；`docker inspect` 健康状态 `healthy` |
| R5-2 `POST /run` | 真实模型调用：`{"question":"What is the input voltage range of TPS54331?","top_k":5}` → HTTP 200，1.74 s；`trace_id=03815885cb18463b87fcdf2f1b8dae12`，`sufficient=true`，`citations=2`（`tps54331_datasheet p.1 §Features`、`p.2 §Electrical Characteristics`），回答 “The TPS54331 input voltage range is 3.5 V to 28 V.”；`metrics`：requests 1 / answered 1 / avg_cost_usd 0.00018465 / p95_latency_ms 1738.6 |
| R5-2 `/trace/{id}` | 200，返回同一记录（`sufficient=true`、`citation_count=2`、`error=null`）；`/trace/nope` → 404 `{"detail":"trace not found"}` |
| R5-2 `/metrics` | 初始全 0；/run 后 `requests=1, answered=1, success_rate=1.0`；restart 后重置为 0（内存指标，符合预期） |
| R5-2 `/docs` 等 | `/docs` → 200（1021 B，`<title>Vertical Agent Service - Swagger UI</title>`）；`/openapi.json` 路径 `['/', '/health', '/metrics', '/run', '/trace/{trace_id}']`；`/` → `{"service":"vertical-agent-lab","docs":"/docs","health":"/health"}` |
| R5-2 日志卷 | 宿主 `logs/week11_service.jsonl` 落盘 1 行 / 265 B（trace_id 同上）；`docker compose logs --tail=8 agent` 可见 uvicorn 访问日志；`restart` 后 `/trace/{id}` 仍 200（trace 持久化），指标归零。`metrics_report.py --log logs/week11_service.jsonl --out <临时路径>` 正常生成报告（2 请求 / 成功率 100% / p95 1738.6 ms）；仓库内 `week11/metrics_report.md` 保留与 `sample_service.log` 配对的合成样例未覆盖 |
| R5-4 生命周期 | `docker compose restart` → 约 32 s 后 `healthy`，`/health` ok（uptime 31.8）；`down` + `up -d` → `healthy`，`/health` ok（uptime 31.3） |
| R5-4 回滚演练 | 原 runbook §8 的 `docker tag <previous-image> vertical-agent-lab:previous` + `docker compose up -d` 不成立（compose 构建的镜像名是项目名派生，`up` 也不会用 `previous` tag），已改写为镜像 tag 回滚并演练：① `docker tag vertical-agent-lab:latest vertical-agent-lab:previous`；② 模拟坏版本（基于 `previous` 构建 `CMD uvicorn week11.app:missing_module` 的 `latest`）→ `up -d --force-recreate --no-build` → 容器 `Restarting (3)`、RestartCount=4、日志 `Attribute "missing_module" not found in module "week11.app"`、`/health` HTTP 000；③ `down` → `docker tag previous latest` → `up -d --no-build --force-recreate` → `healthy`；四层复验：`/health` ok、`/run` 200 / 1.22 s / trace_id `b3ab2031353b4579875ce2b7a580b91c` / sufficient / 2 citations、`/trace/{id}` 200 error=null、`/metrics` requests=1；坏镜像 `aa93d4bc0b3f` 已删 |
| R5-5 镜像卫生 | `docker run --rm --entrypoint sh vertical-agent-lab:latest -c "ls -la /app \| grep -i env"` → 仅 `.env.example`（918 B）；`find /app -iname '*.pdf'` 无结果；`/app/.git`、`/app/.venv` 不存在；`/app/logs` 不在镜像内（运行时由卷挂载创建）。全程未输出 `.env` 内容或 key |
| R5-6 文档 | `docs/VERIFICATION.md` 本节；`week11/runbook.md` §1/§8/§9/§11（固定镜像名、真实回滚步骤、本机 Docker Desktop + 本地网关 + 8000 端口占用）；`week11/preflight.py` 去掉「本机无 Docker / 本机无 FastAPI」旧文案并重生成 `week11/preflight.md`（9/9）；`week12/交付检查清单.md` §0/§4/§5/§6/§8 补勾 Docker 7 项与打 tag（`v1.0`/`v1.1`），注明 Demo 录屏用户决定不做 |
| 清理 | `docker compose down` → 容器与网络已移除，`docker ps -a` 无残留；未启动 TCP 转发进程（无需清理）；保留镜像 `vertical-agent-lab:latest` 与 `:previous`（同一 ID `fdb8ce52bd2a`，270 MB） |
| 验收 | `.venv` 全量 pytest **377 passed**；`scripts/verify_docs_consistency.py` **14/14 PASS** |
| 未完成 / 备注 | 本机宿主 8000 端口被 `iphlpsvc` 占用，实测用 `8010`；`logs/week11_service.jsonl` 为本轮实测产物（gitignored）；`real_datasheet_qa/` 为另一会话（R6）在写，未触碰 |

## 9. 第六轮复核（会话 I：R6 N1 真实数据手册 QA，2026-12-20）

| 项 | 结果 |
|---|---|
| 语料 | 本地数据手册目录（只读；路径不入库）：51 个文件 → sha256 去重 49 → `manifest.json` 选 **30 份**（2527 页、约 352 万字符、5940 chunks、BM25 vocab 42240）；excluded 21 条（2 份无文本扫描件、2 份重复、1 份 RoHS 认证资料等）；PDF 不入库；索引在 gitignored `index/real_datasheet/` |
| 题库 | `questions.jsonl` **120 题**：50 simple / 20 multi_hop / 20 table_timing / 30 unanswerable；110/110 `gold_quotes` 校验为对应页抽取文本精确子串；`verify_questions.py` exit 0；`questions_provenance.json` 记录 AI 起草 + 机器校验 + 抽查（未人工逐条复核，已写入局限） |
| 真实全量 | 模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`（Magpie 网关，$0.15/$0.60 per 1M），120/120 题，top-k=5，墙钟 320.9 s，总成本 $0.0587：答案准确率 **46.7%**（42/90）、拒答准确率 **100%**（30/30）、过度拒答 **43.3%**、引用有效率 **98.4%**（61/62）、chunk recall@5 **0.678**、full_hit@5 0.556、平均延迟 2552 ms。分类型：simple 56.0% / multi_hop 5.0% / table_timing 65.0% |
| 基线 | echo-question 退化基线 top-1 **0.0%**（0/90）< 30% PASS；拒答准确率 0% |
| 验收 | `.venv` 全量 pytest **401 passed**（377 + 24 新测试）；`scripts/verify_docs_consistency.py` **14/14 PASS**；`verify_questions.py` exit 0；`eval.py --dry-run` exit 0 |
| 提交 | `62812f0` feat(real-datasheet-qa)（21 文件；无 PDF、无本机路径）；本节记录 |
| 主要局限（如实） | multi_hop 仅 5%（检索 full_hit@5 0.05 + 过度拒答 95%）；simple 过度拒答 28%；BM25 非语义；表格抽取噪声；题库 AI 起草未人工逐条复核；仅单模型 |

## 10. 第七轮复核（MCP 2026-07-28 迁移 + 文档维护与清理，2026-12-20）

| 项 | 结果 |
|---|---|
| MCP 迁移 | `week10/mcp_client.py` 改写为 2026-07-28 无状态协议：`server/discover` 校验 `supportedVersions` 含 `2026-07-28`；每个请求 `params._meta` 带 `io.modelcontextprotocol/protocolVersion` 与 `io.modelcontextprotocol/clientCapabilities`；无 `initialize` 握手；结果校验 `resultType == "complete"`；`week09/mcp_server/server.py`（SDK 2.4.0）已提供 `server/discover`；`requirements-mcp.txt` 提为 `mcp>=2.4,<3` |
| MCP 验证 | 真实 stdio 集成：discover → `supportedVersions=['2026-07-28']` → `tools/list` → `tools/call` 成功；`tests/test_week10_integration.py` 29 passed（含新协议断言；全量 401 passed） |
| 文档维护 | 更新 `week10/README.md`、`week12/final_report.md`、`docs/showcase/index.html`（局限：Docker 实测范围、MCP 能力范围）、`docs/LOG.md`（Week 0/9/10/11/12 与 M4 对齐现状）、`README.md`（git 远端、Docker 范围）、`docs/REPORT.md` 与 `cc/…_v4.md` 对旧 MCP 客户端的注记、`week12/audit/pending_audit.md` / `doc_fix_report.md` 加历史文档横幅 |
| 清理 | 删除工作区遗留的 `__pycache__`、`.pytest_cache` 与 `logs/` 下临时文件（pdf_survey、r6_ask_test 等，均 gitignored）；无受控文件被删除 |
| 验收 | `.venv` 全量 pytest **401 passed**（其中原旧协议测试已改写为 2026-07-28 断言）；`scripts/verify_docs_consistency.py` 14/14 PASS；工作区干净；无 PDF/密钥入库 |

## 11. 第八轮复核（requirements 锁定，2026-12-20）

| 项 | 结果 |
|---|---|
| 锁定文件 | `requirements-all.txt`（dev+rag+mcp+web 合并入口）→ `requirements.lock`（`uv pip compile requirements-all.txt --universal --generate-hashes --python-version 3.11 -o requirements.lock`；60 个包、102 KB，含哈希与平台/版本标记） |
| 关键版本 | fastapi 0.168.3、starlette 1.11.2、mcp 2.4.0、mcp-types 2.4.0、pydantic 2.14.4、httpx 0.29.0、pymupdf 2.3、pytest 9.2.0、ruff 0.17.8、uvicorn 0.58.0 |
| 验证 | 全新 Python 3.11 venv：`pip install --require-hashes -r requirements.lock` exit 0；该 venv 内 `pytest -q` → **401 passed**；原 `.venv` 401 passed 不变 |
| CI | `.github/workflows/ci.yml` 安装步骤改为 `pip install --require-hashes -r requirements.lock`（其后仍为建 week05 索引 → 一致性脚本 → pytest） |
| 文档 | README 增加「依赖锁定（可复现安装）」小节与目录条目；`requirements-all.txt` 新增 |

---

## 12. 第九轮复核（会话 R9：N1 文献定向调研 + H1/H2/H3 预注册实验，2026-12-20）

> 约束：只同步文档；未改代码、测试、题库或实验产物；未执行 git 写操作；未读取 `.env`。

| 项 | 结果 |
|---|---|
| 文献 | 12 篇论文经检索核实（arXiv/DOI/ACL 链接可访问），与 `docs/REPORT.md` 现有引用无重叠；笔记 `docs/literature/n1-retrieval-notes.md`；预注册 `docs/literature/n1-preregistration.md`（H1/H2）、`docs/literature/n1-preregistration-h3.md`（H3） |
| H1（文档级配额 top-5） | 零成本门禁失败：`multi_hop full_hit@5` 0.050 < 0.20（simple 0.680、table_timing 0.750；hit@5 0.700、doc_recall@5 0.550 但 full_hit 未变）；未调用 LLM，代码已回退；诊断：两跳 gold 页同时进 top-50 候选仅 7/20，gold 页全量排名常在 52–1117。产物 `real_datasheet_qa/experiments/h1_quota/` |
| H2（`locate_quote` Unicode 兼容归一） | 预注册阈值通过：43/90（47.8%）、过度拒答 38/90（42.2%）、引用有效率 64/65（98.5%）、不可答拒答 30/30、成本 $0.0565、墙钟约 311.6 s；simple 29/50、multi_hop 1/20、table_timing 13/20。q082 不再因 Ω 被拒但缺英文关键词（`kw_ok=false`）未转正确；+1 来自 q039（temperature=0 模型波动）。改动 `real_datasheet_qa/common.py` + `tests/test_locate_quote.py`（7 项）。产物 `real_datasheet_qa/experiments/h2_unicode/` |
| H3 门禁（型号实体路由） | PASS，复现预注册前只读模拟：`multi_hop full_hit@5` 0.400（8/20）、simple 0.880（44/50）、table_timing 0.900（18/20）；88/90 命中 ≥1 文档（仅 q016、q035 回退全局）；multi_hop 20/20 命中双文档；检索延迟 1.677 ms。产物 `real_datasheet_qa/experiments/h3_entity_routing/gate.py`、`gate_results.json` |
| H3 全量 | 有效运行（退出码 0，墙钟 400.7 s，成本 $0.05904，prompt 198099 / completion 48880 tokens）：准确率 **53/90（58.9%）**、过度拒答 **17/90（18.9%）**、不可答拒答 30/30、引用有效率 95/96（98.96%，被拒 1 条 q063 S1）、解析失败 1/120（q059）、模型调用失败 2/120（q079/q085，1.67%）；平均延迟 3022.6 ms / 中位 2254.6 ms / P95 8629.8 ms，平均检索延迟 2.83 ms。分类型：simple 37/50（74.0%，过度拒答 4/50）、multi_hop 2/20（10.0%，过度拒答 11/20）、table_timing 14/20（70.0%，过度拒答 2/20）。检索级联（可答题）：hit@1 0.700 / hit@5 0.889 / full_hit@1 0.544 / full_hit@5 0.778 / chunk_recall@5 0.833 / doc_recall@5 1.000；multi_hop hit@5 0.90 / full_hit@5 0.40 |
| 预注册判定 | H3 主指标 1（可答题准确率 ≥ 50/90）达标；主指标 2（multi_hop 准确率 ≥ 5/20）未达标（2/20）；四项护栏全部达标 → **未通过（部分达成）**。披露：H3 预注册 §0 已说明编排者预注册前做过只读检索-only 模拟（门禁非盲测），确认性部分为全量 LLM 运行；同一 120 题上先后尝试 H1/H2/H3，属探索性分析，n=20 multi_hop 不外推。用户决定保留 H2+H3 代码改动，基线产物不覆盖 |
| 测试 | `python -m pytest -q`（系统 Python 3.14）→ **419 passed, 1 skipped**；`.venv/Scripts/python.exe -m pytest -q`（Python 3.11，含 fastapi）→ **420 passed**；共收集 420 条，skip 为 `tests/test_week11_service.py` 缺 fastapi 的既有用例 |
| 文档一致性 | `python scripts/verify_docs_consistency.py` → **14/14 PASS**（`SUMMARY: 14 passed, 0 failed`） |
| 产物路径 | `docs/literature/`（3 份）；`real_datasheet_qa/experiments/{h1_quota,h2_unicode,h3_entity_routing}/`；`tests/test_locate_quote.py`、`tests/test_retriever_routing.py`（12 项） |
| 文档同步 | `real_datasheet_qa/README.md`、根 `README.md`、`docs/LOG.md`、`real_datasheet_qa/failure_analysis.md`、`docs/literature/n1-retrieval-notes.md`、本文件 §12 |
| 提交 | `2bbbb35` feat(n1)（代码/测试/实验产物/文献笔记）；本文件及 README/LOG 等随文档同步提交 |

---

## 13. 第十轮复核（会话 R10：GitHub+论文缺口检索，H4/H5/H6 预注册实验，2026-12-20）

> 约束：只同步文档；未改代码、测试、题库或实验产物；未执行 git 写操作；未读取 `.env`。

| 项 | 结果 |
|---|---|
| 缺口检索 | GitHub 项目 10 个经 API 核实（IRCoT、Self-Ask、LlamaIndex、RAG_Techniques、RAGAS、DeepEval、Instructor、json_repair、ALCE、Self-RAG；另排除 Haystack/RAGFlow）；论文 10 篇经 arXiv/ACL 核实（Least-to-Most、Decomposed Prompting、Adaptive-RAG、Self-RAG、CoRAG、Query2Doc、ALCE、Attributed QA、CoVe、Plan-and-Solve）。笔记 `docs/literature/n1-gap-research.md`（含 H4/H5 草案） |
| H4（multi_hop 按文档子查询检索） | 门禁（20 道 multi_hop，20 次拆解 LLM，成本 $0.003223，墙钟 37.3 s，平均拆解延迟 1832.5 ms）**未通过**：拆解回退 1/20（q059 模型只返 D1；通过）、`multi_hop full_hit@5` **11/20 < 12** 未过（基线 8/20）、gold-quote 2/2 **9/20 < 11** 未过（基线 7/20）、原 `full_hit@5=1` 的 8 题跌回 1 题（q061；通过）、非 multi 100 题检索与 H3/H5 逐题一致（通过）。按协议未跑全量、未调参；`ask.py`/`retriever.py` 已恢复为 `61531b42…`/`7d45e929…`，测试已撤回。产物 `real_datasheet_qa/experiments/h4_subquery/`；预注册 `docs/literature/n1-preregistration-h4.md` §7 |
| H5（有依据的答案格式，`ask.py::build_messages` 提示词） | 全量 120 题（墙钟 438.5 s，成本 $0.06404，tokens 218935/51996，平均延迟 3087.6 ms / 中位 2014.5 / P95 9658.1，检索延迟 2.8 ms）：准确率 **58/90（64.4%）**（主指标 ≥57/90 达标）、12 道目标题转对 **6/12**（q007/q009/q013/q015/q038/q082；≥4/12 达标）、不可答拒答 30/30、过度拒答 17/90、引用 91/92（98.91%，被拒 1 条 q063 S1）、simple 42/50、multi_hop 2/20、table_timing 14/20；**解析失败 1（q060）+ 模型调用失败 4（q053/q059/q065/q085）= 5/120 > 3/120 护栏未过** → **未通过（部分通过）**；用户决定保留。产物 `real_datasheet_qa/experiments/h5_grounded_format/`；预注册 `docs/literature/n1-preregistration-h5.md` §7 |
| H6（`max_tokens` 3000→4096，单变量） | 全量 120 题（120/120，退出码 0，墙钟 414.0 s，成本 $0.06588，tokens 224979/53551，平均延迟 3262.7 ms / 中位 2267.9 / P95 9569.8，检索延迟 3.02 ms）：准确率 **62/90（68.9%）**（主指标 ≥58/90 达标，+4）、解析失败 0 + 模型调用失败 1（q085）= **1/120**（主指标 ≤3 达标）、不可答拒答 30/30、simple 43/50、multi_hop 4/20、table_timing 15/20、检索指标与 H3/H5 完全一致（hit@5 0.8889 / full_hit@5 0.7778 / chunk_recall@5 0.8333 / doc_recall@5 1.0000）、模型调用失败率 0.83% ≤5%、成本 ≤$0.090、平均延迟 ≤3860 ms 达标；**过度拒答 19/90 > 17 护栏未过**（新增 q046/q053/q065，移出 q043）；**引用有效 93/95（97.89%）< 98% 且被拒 2（q054 S2、q063 S1）> 1 护栏未过** → **未通过（部分通过）**；用户决定保留。与 H5 相比改善 q023/q039/q040/q051/q059/q087，退化 q013/q046；无题达到 4096 completion tokens（最大 2878，q052）。产物 `real_datasheet_qa/experiments/h6_max_tokens/`；预注册 `docs/literature/n1-preregistration-h6.md` §7 |
| 当前默认状态 | H2+H3+H5+H6：`ask.py` sha256 `0805a8d08fb0695df39b29acc162930778bd54c76584babc3bfd00c44943c93b`；准确率 62/90（68.9%）、过度拒答 19/90（21.1%）、不可答拒答 30/30、引用 93/95（97.89%）、full_hit@5 0.778；累计（同一 120 题，探索性）：原始基线 42/90（46.7%）→ H2 43/90 → H3 53/90 → H5 58/90 → H6 62/90。H6 之后剩余 28 道失败：过度拒答 19（simple 4：q012/q014/q028/q046、multi_hop 11、table_timing 4：q079/q084/q086/q090）+ 缺关键词 8（simple 3：q013/q016/q043、multi_hop 5：q054/q055/q056/q057/q060）+ 模型错误 1（q085）；被拒引用 2 条（q054 S2、q063 S1） |
| 测试 | `python -m pytest -q`（系统 Python 3.14）→ **419 passed, 1 skipped**；`.venv/Scripts/python.exe -m pytest -q`（Python 3.11，含 fastapi）→ **420 passed**；共收集 420 条，skip 为 `tests/test_week11_service.py` 缺 fastapi 的既有用例 |
| 文档一致性 | `python scripts/verify_docs_consistency.py` → **14/14 PASS**（`SUMMARY: 14 passed, 0 failed`） |
| 产物路径 | `docs/literature/`（新增 `n1-gap-research.md`、`n1-preregistration-h4.md`、`n1-preregistration-h5.md`、`n1-preregistration-h6.md`）；`real_datasheet_qa/experiments/{h4_subquery,h5_grounded_format,h6_max_tokens}/` |
| 文档同步 | `real_datasheet_qa/README.md`、根 `README.md`、`docs/LOG.md`、`real_datasheet_qa/failure_analysis.md`、`docs/literature/n1-gap-research.md`、`docs/literature/n1-retrieval-notes.md`、三份 H4/H5/H6 预注册头部、本文件 §13 |
| 提交 | `6c2d08c` feat(n1)（代码/实验产物/文献笔记）；本文件及 README/LOG 等随文档同步提交 |


## 14. 第十一轮复核（会话 R11：Tern 交互控制台，2026-12-20）

> 约束：未改 `ask.py` 默认流程、题库、评分与实验产物；未打印 `.env` 或任何 key；未执行 git 写操作（改动留在工作区）。

| 项 | 结果 |
|---|---|
| 项目调研 | `stencil-hq/tern`：MIT、Rust、886★ / 72 fork / 52 open issues、2026-12-08 公开、最新 tag `v1.0.0`、2 位贡献者；Windows x64/ARM64 签名安装包。`tern-sdk`（Python）：MIT、PyPI 0.2.0（2026-10-31）、要求 Python ≥3.11、纯标准库、wheel 74599 B、无传递依赖；实测 `connect()` 在 Tern 外返回 `None`，`tern_sdk.plain(view)` 可输出纯文本回退 |
| 安装 | 官方 PowerShell 安装脚本（先下载检查再执行）→ `Using Tern 1.0.0 (signature verified)`，下载 87 MB setup 并安装到 `%LOCALAPPDATA%\Programs\Tern`；`tern --version` → `tern 1.0.0 (02e75c1)` |
| 代码 | 新增 `real_datasheet_qa/tern_app.py`：Tern TSP 屏幕应用（`app="datasheet-qa"`、`mode="screen"`）。问答页（输入框、4 条题库示例、回答/拒答/解析失败/调用失败四态、通过校验引用表、被拒引用表、告警、检索 top-5 表、四步 trace）；评测概览页（当前分题型表 + 原始基线→H6 历程表，均读取已提交 `eval_summary.json`，不硬编码数字）；复用 `ask.answer_question`；LLM 调用在工作线程；Windows 在连接前把控制台代码页切 65001 并在退出时恢复；纯文本回退 `--eval` / `--question` |
| Windows 编码坑 | 首轮 headless 渲染空白：Tern 返回 `ErrorEvent(ev='error', sf=None, msg='malformed f body: expected `,` or `}` at line 1 column 577')`。最小对照（含中文的 hello 卡片）复现（column 140）；根因是 SDK 用 `os.write` 写 UTF-8 字节，而 ConPTY 按控制台输出代码页（中文 Windows 默认 cp936）解码；`SetConsoleOutputCP(65001)` 后最小对照与正式应用均正常，已封装为 `enable_utf8_console()` 并在退出时恢复 |
| Tern 实测（headless `tern shot`，Tern 1.0.0 真实渲染管线） | 空闲页（855 元素）、真实问答 `TP4056 充电电流上限是多少？`（964 元素：`已回答`、引用 S5 `tp4056.pdf` p.11、top-5、trace 1872 ms / 1389 tok / $0.00029）、拒答 `NE555 定时器的电源电压工作范围是多少？`（944 元素：`拒答`、缺少证据、0 引用、判定拒答）、调用失败（849 元素，`--index C:/nonexistent_index_dir` → `调用失败` + 重试按钮）、评测概览（909 元素：分题型表 + 历程表 + 说明）五态截图均正常，存于 `docs/showcase/tern/`（`ask-idle.png`、`ask-answer.png`、`ask-refused.png`、`ask-error.png`、`eval.png`） |
| CLI 回退实测 | `.venv/Scripts/python.exe real_datasheet_qa/tern_app.py --eval` 输出评测概览；`--question` 两问（TP4056 exit 0 已回答；NE555 exit 0 拒答），输出与 Tern 视图同源 |
| 测试 | 新增 `tests/test_tern_app.py` 23 项（离线：摘要/示例加载、草稿编辑、键位、工作线程、四态视图、滚动与等待计时、reconcile；未装 `tern-sdk` 时整体 skip）；系统 `python -m pytest -q` → **419 passed, 24 skipped**；`.venv` → **443 passed**；全新 3.11 venv 从 `requirements.lock` 安装后 **443 passed**；共收集 443 条 |
| 用户实机反馈后补修 | 通过 Tern 守护进程控制通道检查用户打开的窗口（`tern ls` / `process` / `capture --surfaces`）：Python 进程存活、界面已渲染回答、`tern send keys Tab` 切到评测概览再切回、`tern send text` + `Enter` 与逐键 `keys n e 5 5 5` + `Enter` 均能触发新请求（0.6 s 后加载态、约 6 s 后新结果），确认主循环无卡死。补修三处：每次渲染后显式 `surface.focus("ask.input")`（点击示例行/结果返回后不依赖 FocusEvent）、加载态显示“已等待 N s”且每 0.5 s 重绘、`main` 包入 `ui.scroll`（1400×620 短窗口 `wheel` 可滚动看到完整 trace）；headless 复测空闲/回答/拒答/错误/评测五态正常 |
| 依赖 | 新增 `requirements-ui.txt`（`-r requirements.txt` + `tern-sdk==0.2.0`）并加入 `requirements-all.txt`；`uv pip compile requirements-all.txt --universal --generate-hashes --python-version 3.11 -o requirements.lock` 重锁：61 个包、104831 B，仅新增 tern-sdk 4 行（2 个 sha256） |
| 文档一致性 | `python scripts/verify_docs_consistency.py` → **14/14 PASS**（`SUMMARY: 14 passed, 0 failed`） |
| 文档同步 | 根 `README.md`（N1 段落、命令、依赖锁定/测试计数、目录树）、`real_datasheet_qa/README.md`（目录表、Tern 控制台小节）、`docs/LOG.md`（R11 追加；历史测试计数改为非匹配措辞）、本文件 §14 |
| 提交 | 未提交（改动留在工作区，等待用户确认） |


## 15. 第十二轮复核（会话 R12：Agent 常见坑与优化手法深度调研，2026-12-22）

> 约束：只新增调研文档与索引；未改代码、题库、评分或实验产物；未读取 `.env`；未执行 git 写操作。

| 项 | 结果 |
|---|---|
| 来源核实 | 68 条来源（S1–S68）：官方文档/规范经 HTTP 状态与正文核实；论文经 arXiv API 按 ID 核实标题/首次提交日期/摘要（含 2026 年 9 篇）；GitHub 经 API 核实 star/license/最近推送（2026-12-22 时点） |
| 产出 | `docs/agent-pitfalls-research.md`：9 个域 58 条“坑/症状 → 优化手法 → 来源 → 本项目现状”清单；覆盖统计 已覆盖 16 / 部分 34 / 缺口 5 / 暂缓 3；P0/P1/P2 补强路线（P0 文档收口、P1 四项可执行补强、P2 预注册实验候选）；“明确不做”清单；附录按 12 周映射 |
| 质量自检 | 逐域计数复核一致（16+34+5+3=58）；厂商收益数字均标【厂商报告】并给出出处；未核实项与缺口写入 §7 |
| 文档一致性 | `python scripts/verify_docs_consistency.py` → **14/14 PASS** |
| 测试 | 本轮未改代码/测试，测试规模 443 条不变 |
| 提交 | 未提交（与 R11 工作区改动一并等待用户确认） |


## 16. 第十三轮复核（会话 R13：P0 + P1 补强落地，2026-12-22）

> 约束：未改 N1 题库、评分、既有实验产物与默认流程（`ask.py`、`retriever.py` 未动）；未读取或打印 `.env`；按用户要求与 R11（Tern）、R12（调研）改动一起提交。

| 项 | 结果 |
|---|---|
| P0 文档收口 | `docs/architecture.md` 按实际代码重写（含 `README.md`/`week10/integration.md`/`week12/final_report.md` 指针）；`week12/final_report.md` 增 §8.1「明确不做/暂缓」并更新 §6/§7/§8；README 边界与 env 表；`real_datasheet_qa/failure_analysis.md` 增 H6 失败→RAG 七类映射（28=6+7+6+5+3+1） |
| P1-1 运行时韧性 | `shared/llm.py`：`max_retries>0` 时仅对 429/5xx/超时/连接错误重试，指数退避 + full jitter、遵守 `Retry-After`（受 `retry_max_delay_s` 上限）、总 `retry_deadline_s`、耗尽错误含尝试次数；空 content/非 JSON/4xx 不重试；默认 `max_retries=0`（评测可复现），Tern 默认 2、Week 11 服务默认 2；`tests/test_llm_resilience.py` 10 项 |
| P1-2 安全 | `week09/guardrails.py`：只读输出 `untrusted`/`untrusted_warning`、`wrap_untrusted` 定界、写 `idempotency_key` 回放/冲突、审计按文本模式脱敏；`security_tests.py` 19/19 PASS；`week12/worst_case_drill.py` 6/6 PASS |
| P1-3 服务加固 | `week11/app.py`：可选 API key（401）、每客户端限流（429 + Retry-After）、请求体上限（413）、`/run` 软超时（504）、`X-Request-ID` 作为 `trace_id` 贯穿；`week11/service.py` `TraceStore` 默认脱敏邮箱/令牌并保留最近 200 条；`tests/test_week11_service.py` 14 项（系统 Python 因缺 fastapi 跳过 3 项端点用例） |
| P1-4 评测卫生 | `real_datasheet_qa/stats_intervals.py` → `stats_intervals.md`：Wilson 95% CI（准确率 68.9% [58.7%, 77.5%]、过度拒答 21.1% [14.0%, 30.6%]、multi_hop 20.0% [8.1%, 41.6%]）+ 基线→H6 配对精确 McNemar p≈1.1e-5（21 对转对；1 对转错 q090）；`docs/literature/n1-holdout-v0.2-protocol.md`（协议草案，未造题）；`week07/judge_bias_probe.py`（位置/冗长偏差探针，4 项测试） |
| P1-5 MCP 工具快照 | `week09/mcp_server/tool_snapshot.py` + `tools_snapshot.json`：`device_command`/`read_serial_log`/`search_datasheet` 元数据 sha256，3 项测试检测漂移 |
| 测试 | 共收集 472 条；`.venv` **472 passed**；系统 Python 3.14：**446 passed, 26 skipped**；全新 3.11 venv 从 `requirements.lock`（哈希校验）安装后 **472 passed** |
| 脚本实跑 | `python week09/security_tests.py` 19/19；`python week12/worst_case_drill.py` 6/6；`python week12/preflight.py` 8/8；`python week11/preflight.py` 9/9；`python week07/judge_bias_probe.py` 自检正常 |
| 文档一致性 | `python scripts/verify_docs_consistency.py` → **14/14 PASS** |
| 覆盖矩阵更新 | `docs/agent-pitfalls-research.md`：已覆盖 17 / 部分 36 / 缺口 2 / 暂缓 3；剩余缺口 B4（长任务压缩/进度文件）与 G2（熔断/降级） |
| 提交 | 与 R11/R12 改动合并提交并推送（见 git 记录） |


## 17. 第十四轮复核（R13 后续：Tern 配置页与本地 Magpie 路由组，2026-12-23）

> 约束：未改 N1 题库、评分、默认流程（`ask.py`/`retriever.py`）与实验产物；未打印 `.env` 或任何 key；改动经用户确认后提交并打 `v1.6` 标签（见 git 记录）。

| 项 | 结果 |
|---|---|
| 配置 UI | `real_datasheet_qa/tern_app.py` 增第三个「配置」标签：`SettingsForm`（纯状态）+ 6 个字段——`LLM_BASE_URL` 本地路由地址、`LLM_MODEL` 模型/路由组、`LLM_API_KEY`（`secret=True` 掩码 + 显示/隐藏按钮，并兼容 `ActionEvent` reveal）、`LLM_INPUT_PRICE_PER_1M`、`LLM_OUTPUT_PRICE_PER_1M`、`LLM_TIMEOUT_SECONDS`；Tab/Shift+Tab 切字段，Enter 保存并应用，Esc 返回问答；校验必填、URL scheme、数值有限且超时 > 0 |
| 保存与生效 | `shared/config.py`：`update_env_file()` 按行更新/追加 `.env`（保留注释/顺序/其他键，含空格等值 JSON 引号化，临时文件 + `os.replace` 原子写）+ `load_settings(..., override=True)`；`build_console` 保存后重新 `load_settings` 并重建 `LLMClient`，下一次提问立即使用新配置；配置加载失败时表单为空，可在 UI 填完保存 |
| 连接测试 | `probe_gateway()` 仅 `GET {LLM_BASE_URL}/models`，报告 HTTP 状态/模型数/是否包含当前模型；不返回、不打印 key；在后台线程执行，`poll_worker` 回收结果；真实本地 Magpie 实测返回「连接成功：HTTP 200，47 个模型，已包含 group/claude-chain」 |
| 本地 Magpie 切换 | `.env`（gitignored，未打印）改为 `LLM_MODEL=group/claude-chain`，单价置 0（`/v1/models` 未提供该路由组单价）；`examples/minimal_chat.py "Reply with exactly: pong"` → `pong`（36+12 tokens，约 1.6 s）；`tern_app.py --question "TP4056 充电电流上限是多少？"` → 已回答 `1000mA`、引用 S5 `tp4056.pdf` p.11、模型 `claude-chain`、4802 ms |
| Tern 实测 | Tern 1.0.0 headless `tern shot`（`run` 启动 `tern_app.py`，Tab 两次进配置页）：配置页 929 元素渲染正常，截图 `docs/showcase/tern/settings.png`；按 Enter 保存后显示「✓ 已保存到 .env 并应用；下一次提问立即生效。」（931 元素）；顶栏标注改为「评测模型」以区分评测产物模型与当前配置模型 |
| 测试 | `tests/test_tern_app.py` 23→29 项；新增 `tests/test_config_env.py` 3 项；共收集 **481** 条；`.venv` **481 passed**；系统 Python 3.14（未装 fastapi / tern-sdk）：**449 passed, 32 skipped**（缺 fastapi 3 + 缺 tern-sdk 29） |
| 文档 | 根 README（Tern 配置页、测试计数、截图）、`real_datasheet_qa/README.md`、`.env.example`、`week12/交付检查清单.md`、`docs/LOG.md`、本节；`scripts/verify_docs_consistency.py` → **14/14 PASS** |
| 启动器 | 新增 `start_tern.cmd`（CRLF / 纯 ASCII）：检查 `.venv\Scripts\python.exe` 与 `tern-sdk`（缺失打印修复命令并 `pause`）；优先 PATH 中 `tern`，否则回退 `%LOCALAPPDATA%\Programs\Tern\tern.com`/`tern.exe`；`start "" tern -e ".venv\Scripts\python.exe real_datasheet_qa\tern_app.py"`。实测 `cmd /c .\start_tern.cmd` 后 `tern ls --json` 出现标签命令 `.venv\Scripts\python.exe real_datasheet_qa\tern_app.py`（运行中），`tern capture @focused --surfaces` 显示控制台界面；随后用 `taskkill /F /IM tern.exe` 关闭测试 Tern（2026-12-23 维护轮已移除该文件，见 §18） |
| 提交 | 经用户确认后与 Tern 配置页、启动器、文档改动一起提交并推送到 `origin/main`，打 `v1.6` 标签；`.env`（本地配置）不入库 |
| 未验证/限制 | headless 场景坐标 `click` 未触发 TSP 按钮（鼠标点击路径未验证；按钮 `on_click` 回调由离线测试覆盖，Enter 保存路径已实测）；API Key 以本地明文存 `.env`（UI 默认掩码，未做系统密钥链）；未重跑全新 venv（本轮未改依赖）；`start_tern.cmd` 仅在 Windows Tern 1.0.0 + 本机 PATH 环境验证，`TERN` 回退分支未单独实测 |


## 18. 第十五轮复核（项目深度维护，2026-12-23）

> 约束：未改代码逻辑、测试断言、评测数字与依赖；未执行 git 写操作（改动留在工作区）。

| 项 | 结果 |
|---|---|
| README 全局命令 | 根 README 增「全局命令 `datasheet-qa`（可选，Windows）」：`<REPO>` 占位包装脚本（校验 `.venv\Scripts\python.exe`、`cd /d <REPO>`、透传 `%*`）；在 Tern 窗格内于当前窗格启动，普通终端回退纯文本；`real_datasheet_qa/README.md` 同步说明。本机 `%APPDATA%\npm\datasheet-qa.cmd` 已实测（`pwsh -NoProfile -Command "datasheet-qa --eval"` 输出评测概览；headless Tern `run "datasheet-qa"` 渲染 857 元素控制台界面），脚本不入库 |
| 路径脱敏 | 提交文档中的个人/工作区绝对路径替换为 `%USERPROFILE%` / `%APPDATA%` / `%TEMP%` / `<REPO>`：`docs/REPORT.md`、`week08/hard/audit/{grading_audit,hard10_forensics,statistics_audit}.md`、`week12/audit/{pending_audit,doc_fix_report}.md`、`week09/mcp_server/README.md`、`week11/runbook.md`；原始运行日志保持原样 |
| 清单同步 | `week12/交付检查清单.md` 中 tag/Release 行更新为 `v1.0`–`v1.6` |
| 启动器收敛 | 按用户决定删除仓库根 `start_tern.cmd`；README（两处）、`real_datasheet_qa/README.md` 去除引用并只保留全局命令 `datasheet-qa` 路径；全局包装脚本缺失提示改为指向 README；v1.6 标签/Release 仍保留历史文件，当前 `main` 不再包含 |
| workbuddy 清理 | 确认项目外层 `workbuddy/` 仅有 v1/v2 调研报告 docx 与生成中间 HTML，内容对应 `../cc/` 同名 markdown（v4 已在 `docs/REPORT.md`），全仓无引用 → 删除该目录；运行中的 WorkBuddy 应用及其用户目录未动 |
| 验证 | 提交文本个人/工作区绝对路径扫描 0（原始运行日志除外）；`git diff --check` 通过；`.venv` 全量 pytest **481 passed**；`scripts/verify_docs_consistency.py` → **14/14 PASS** |
| 边界 | 只做文档/说明维护与残留清理，不改行为；`datasheet-qa` 为 Windows 本机 PATH 包装（不在仓库）；未提交 |

---

## 19. 第十六轮复核（Tern 界面风格与交互重构，2026-12-23）

> 约束：未改评测数字、默认问答流程、依赖与 `.env`；未执行 git 写操作（改动留在工作区）。

| 项 | 结果 |
|---|---|
| 信息架构 | 顶栏收敛为 `Datasheet QA · 真实数据手册问答`，移除“Tern 控制台”badge 与右上角“退出”按钮；评测统计条只保留在「评测」页（标签由「评测概览」缩短为「评测」），问答/配置页不再常驻 |
| 问答页 | 问题与回答成对显示（独立提问块；`ui.message` 在快速挂载时漏绘文字，已换为 `ui.col` + `ui.text` 并 headless 复验）；示例完整显示且仅留中文题型，点击填入输入框；加载可停止，`Esc` 取消并忽略迟到结果；错误卡「重试」+「打开配置」；回答卡显示“引用校验：N 通过 / M 被拒”，0 成本不显示；通过校验引用默认可见，被拒引用与“检索命中 + 处理流程”默认折叠为 `ui.section` |
| 配置页 | 分组卡片（模型连接 / 成本估算（可选））+ `ui.field(variant="row")` 设置行；label 人话化，env 名收进折叠「环境变量对照」；API Key 单一内置显隐控件；逐字段就地错误并聚焦首个非法字段；保存/测试反馈分离；「未保存的更改」badge；`Ctrl+T` 测试连接 |
| 键盘语义 | `Esc` 不再退出（问答页清空草稿 / 取消请求，评测与配置页返回问答，配置页保留未保存草稿）；退出仅 `Ctrl+C`/`Ctrl+D`；legend 按页更新 |
| 测试 | `tests/test_tern_app.py` 29→31 项；全量共 **483** 条；`.venv` **483 passed**；系统 Python 3.14（未装 fastapi / tern-sdk）**449 passed, 34 skipped** |
| Tern 实测 | Tern 1.0.0 headless `tern shot`：空闲（836 元素）、加载（839）、回答（919）、拒答（897）、错误（837）、评测（907）、配置（954）七态 light + dark 均渲染正常；新增 `docs/showcase/tern/ask-loading.png`，其余六张重拍；配置页校验失败态（未保存 badge、字段红框、保存失败文案）实测；折叠 section 点击展开实测；回答/拒答截图使用本地 Magpie 真实返回结果（先同步调用保存，再在 headless 渲染） |
| 文档一致性 | `scripts/verify_docs_consistency.py` → **14/14 PASS**；`git diff --check` 通过 |
| 边界 | 未做交互式桌面窗口人工走查；P1（复制、`Ctrl+R` 显隐密钥、窄窗口）与 P2（配置 overlay、历史、自定义品牌样式）未做；不改评测数字与依赖 |

---

## 20. 第十七轮复核（Tern 界面生产稿 v1 实施，2026-12-23）

> 约束：未改评测数字、默认问答流程、依赖与 `.env`；未执行 git 写操作（改动留在工作区）。流程：两路 Claude 会话（视觉导演 / 交互评审）交叉评审 → 可视生产稿 v1（artifact）→ 用户确认后实施。

| 项 | 结果 |
|---|---|
| 版心与样式 | `DESK_CSS` 经 `surface.stylesheet("desk", ...)` 注入：问答 720px / 评测 1040px / 配置 840px 居中列，答案正文与引用组 66ch，配置 row 字段控件 340px；只用 Tern 变量，无 hex、不改字体栈/宿主主题 |
| 空闲页 | 标题“问数据手册”+ 说明；单环输入条（内嵌 primary“提问”、原生 ×、空草稿禁用“先输入问题”）；`suggestions variant="cards"` 2×2，中文题型；点击或 1–4 只填入不提交，填入后“已填入 · Enter 提问” |
| 加载/错误 | 加载：skeleton 3 行 + spinner 计时 + “停止 Esc”，无重复说明与英文 Running 胶囊；错误：`ui.code` 保真原文 + 中文“错误”徽标 + 重试/打开配置 |
| 回答/拒答 | 引文式问题回显；回答卡精简 head/meta，0 成本不显示（含 trace）；引用校验摘要可见；通过校验的引用为可换行引用行（`code` 编号 + 文档·页 + 完整原文），不再被表格截断 |
| 渐进披露 | 被拒引用、检索命中/处理流程、环境变量对照改为受控披露（按钮 + 自维护布尔）；结果页 `d` 开合被拒与明细（草稿为空时生效）；纯文本 `--question` 仍展开全部 |
| 评测/配置 | 评测 1040px，历程保持可见、H6 当前行 `selected`；配置 840px、340px 控件，dirty 时保存才 primary，首次 Esc 出“确认离开？”条、再按才离开并保留草稿 |
| 测试 | `tests/test_tern_app.py` 31→37 项；全量共 **489** 条；`.venv` **489 passed**；系统 Python 3.14（未装 fastapi / tern-sdk）**449 passed, 40 skipped** |
| Tern 实测 | Tern 1.0.0 headless `tern shot`：空闲（834 元素）、加载（848）、回答（851）、拒答（840）、错误（849）、评测（908）、配置（942）七态 light + dark 渲染正常；新增 `ask-idle-dark.png` 并重拍其余截图。交互实测：`1` 填入示例、`d` 展开明细、点击内嵌“提问”提交、点击 × 清空、配置 dirty 后 Esc 确认条、340px 控件、1000×620 小窗可用 |
| 文档一致性 | `scripts/verify_docs_consistency.py` → **14/14 PASS**；`git diff --check` 通过 |
| 边界 | 未做交互式桌面窗口人工走查；纯键盘遍历不覆盖受控披露头（`d` 覆盖结果页明细；环境变量对照仅点击）；P1/P2 其余未做 |


## 21. 第十八轮复核（方向调研 P0：信任闭环 + 评测治理，2026-12-24）

> 依据：三路调研合成报告（产品 / 技术与工具 / 交互与视觉，2026-12-23）与用户确认的 P0 范围。约束：只改 Tern 控制台与文档；不改 `ask.py` / `retriever.py` / 题库 / `eval.py` / 历史评测数字；未读取或输出 `.env`；未做 git 写操作。

| 项 | 结果 |
|---|---|
| 评测治理 | 新增 `docs/literature/n1-v0.1-keyword-review.md`：逐题复核 H6「作答但关键词未命中」8 题（q013/q016/q043/q054/q055/q056/q057/q060）→ 6 题主要属评测口径/标注问题（q054 另暴露第二断言无有效引用）、2 题模型答错（q043、q060）；H6 68.9% 记为保守下界，未改 v0.1 题库/评分/历史结论；`docs/literature/n1-holdout-v0.2-protocol.md` 头部补记进度（其余 112 题人工复核、方案 A/B 选择与 v0.2 造题/运行均未做）；独立留出集 v0.2 尚未创建 |
| 五类状态与文案 | `result_state()` 区分 answered / no_hits / insufficient / citations_rejected / parse_error；解析失败不再写“证据不足”，引用全被拒时不展示模型编造答案；回答卡写明“引用校验（原文子串匹配）：N 通过 / M 被拒”与“通过校验只说明原文已定位，不代表结论一定正确”；调用失败给分类下一步提示；`no_hits` 不再显示“缺少证据 / 错误与告警”，解析失败告警卡改为“解析错误” error tone |
| 引用回原文 | 引用行可选中（`↑↓` / 点击）并可点开右侧 `overlay(side="right")` 抽屉（Tern `layer` 区）：通过/被拒状态、doc · p.N、引文、页面上下文（`locate_quote` 定位 + `mark` 高亮；无 PDF 用索引 `page_text`）、被拒原因与解释；`Enter` 在结果页且草稿为空时打开当前引用；`Esc` 关闭；被拒引用展开后可选中进抽屉 |
| 防覆盖 / 本地历史 / 导出 | 结果页新提问前提示“新提问将替换当前结果；上一结果保存在「最近问答」”；`index/recent_qa/history.json` 最多 12 条（已被 `index/*` 忽略，不含密钥/本机路径），顶栏“最近问答（N）”浮层可 `↑↓`/Enter 重开（标注“本地记录”，不重新调模型）、“清空全部”二次确认；导出 Markdown 到 `index/recent_qa/exports/`（精确引文、页码、被拒原因）；`--history-dir ""` 可关闭 |
| 样式 | 移除未见于 Tern 变量文档的 `--fill-1`，改用 `--card` / `--raise` / `--accent`；新增 `citation-row/citation-row-active`、`citation-context`、`history-row-active`、`replace-hint` 角色样式（仅 Tern token，无 hex，不改字体栈） |
| 测试 | `tests/test_tern_app.py` 37→52 项（五类状态分类与文案、编造答案不展示、引用选中/抽屉/高亮、键盘导航与 Esc 顺序、被拒引用抽屉、点击/选中处理器、历史持久化/重开/清空/上限、导出内容与无密钥、防覆盖提示、错误提示分类、浮层 reconcile、无命中/解析失败去噪）；全量 489→**504**；`.venv` **504 passed**；系统 Python 3.14（未装 fastapi / tern-sdk）**449 passed, 55 skipped**；ruff 仅剩基线已有的 7 条 noqa/未用变量提示 |
| 截图 | Tern 1.0.0（tern 1.0.2 CLI）headless 1400×900@2 双主题，新增 18 张到 `docs/showcase/tern/`：`ask-answered-p0`、`ask-details-p0`、`ask-citation-drawer-p0`、`ask-history-p0`、`ask-state-no-hits-p0`、`ask-state-insufficient-p0`、`ask-state-citations-rejected-p0`、`ask-state-citations-rejected-open-p0`、`ask-state-parse-error-p0`（均含 `-dark`）；截图为测试数据驱动的状态展示，不是真实模型回答；`ask-idle-p0` 与既有 `ask-idle` 同类 |
| Tern 实测注意 | `overlay` 有 220 ms 入场动画，headless 首拍可能拍到抽屉尚在屏幕外的 transform；需在打开后等待并多拍一帧。`history` 曾因 `time.time_ns()` 在同一时钟滴答生成重复 id 导致 reconcile 报 duplicate key，已改为 `时间戳-序号` 并用测试覆盖。Tern `tern shot` 截图需覆盖 `--theme both` 时，个别场景深色首拍可能未捕获浮层，需单独补拍 |
| 文档同步 | 根 `README.md`、`real_datasheet_qa/README.md`、`week12/交付检查清单.md`（测试计数 504 / 52 / 55）、本文件 §21 |
| 文档一致性 | `scripts/verify_docs_consistency.py` → **14/14 PASS**；`git diff --check` 通过（P0 完成时；P1/P2 合入后的复跑见 §22） |
| 边界 | 未做真实 Tern 桌面窗口人工走查（仅 headless 截图 + 离线测试）；PDF 页级跳转未做（仅索引页文本上下文）；命令面板/多轮/流式/评测对照台属 P1/P2；独立留出集 v0.2 与人工金标未做 |

## 22. P0–P2 全量验收复核（2026-12-24）

> 范围：P0 信任闭环（已落地，见 §21）与 P1/P2 并行会话产出（薄 AgentRunner、claim 支持校验、混合检索消融、Tern 加载阶段进度与评测对照）。约束：不改冻结评测产物、题库与评测口径；新模块未接入默认问答路径；未做 git 写操作。

| 项 | 结果 |
|---|---|
| 冻结产物 | 预注册哈希复核：`questions.jsonl`、`eval.py`、`common.py`、`retriever.py`、`manifest.json`、`index/real_datasheet/chunks.jsonl`、`index_meta.json`、`experiments/h6_max_tokens/eval_results.jsonl` 均与预注册一致；`ask.py` 仅新增可选 `on_phase` 回调（默认 None、阶段 `retrieve`/`generate`/`verify`/`done`、回调异常被吞掉），默认行为未变；该哈希漂移由并行 Tern 会话引入，已在 claim / 混合检索报告中披露 |
| P1 多跳检索 | 预注册 `docs/literature/n1-preregistration-p1-multihop.md`（§1–§6 先于实现与运行写定，§7 追加结果/失败分析）；`retrieval_v2.py`（确定性实体锚定 + 有限 2 轮补证 + 页/表扩展，单测未新增）+ `experiments/p1_multihop/`（`gate.py`、`gate_results.json`、`gate_stdout.log`、`report.md`，零 LLM、0.9 s）；**门禁不通过**：multi_hop full_hit@5 8/20→10/20（需 ≥12）、gold-quote 2/2 7/20→10/20（需 ≥11）、非 multi 100/100 一致（通过）、基线退化 4/20（q051/q054/q061/q068，需 ≤1）；按预注册不调参、不复试、不集成，未跑全量 120 题；默认检索仍为 `retriever.py`（哈希未变），`tests/test_retrieval_v2.py` 未创建（仅门禁通过时要求） |
| P1 AgentRunner | `real_datasheet_qa/agent_runtime.py`（2722 行）+ 4 个只读本地工具（`search_datasheet`、`get_page_context`、`calculate`、`compare_parts`）+ `tests/test_agent_runtime.py` 49 项通过；覆盖预算硬上限、工具参数校验、只读约束、熔断（closed/open/half-open）、隔舱、trace 脱敏、降级到单轮；报告 `experiments/p1_runtime/report.md`；**未接入** Tern/CLI/默认问答，无真实模型端到端运行 |
| P1 Claim 支持校验 | 预注册 `n1-preregistration-p1-claim-support.md`；`support_check.py` + `tests/test_support_check.py` 17 项通过；H6 120 题离线 181 claims：可答作答 93 claims 中 supported 88（94.6%）/ unsupported 5（q007#2、q033#0、q035#1、q054#1、q063#0）/ no_evidence 0；策略模拟仅 `audit_only` 通过门禁（G1/G2/G3 均过），新增拒答策略均未过（`strict_any_unsupported` 过度拒答 24/90、`strict_any_non_supported` 25/90、`all_claims_unsupported` 20/90）；**暂缓启用自动拒答/拦截**；AI 辅助金标 67 条与 checker 一致 66/67=98.5%（明确非人工，`human_review.csv` 待人工标注）；可选 LLM 裁判仅作诊断、不参与门禁；报告 `experiments/p1_claim_support/report.md` |
| P2 混合检索消融 | 预注册 `n1-preregistration-p2-hybrid.md`；`retrieval_hybrid.py` + `tests/test_retrieval_hybrid.py` 5 项通过；L0 基线 full_hit@5 70/90（multi_hop 8/20）→ L1 页扩展同 L0 → L2 BM25+dense RRF（k=60）72/90（multi_hop 9/20，@1 下降）→ L3 embedding 余弦重排（非 cross-encoder）65/90（multi_hop 6/20）；**门禁不通过**（候选 L3：G1 0.7222 < 0.7778、G2 0.3000 < 0.6000），按预注册不调参、不追加试验层、不集成；embedding 建库 423.9 s、全量消融 218.4 s、查询 embedding 均值约 1.8 s/次（缓存 `index/real_datasheet/embeddings/` 已被 `index/*` 忽略）；报告 `experiments/p2_hybrid/report.md` |
| Tern P1/P2 | `ask.answer_question(..., on_phase=None)` 可选回调；加载卡四阶段徽标（检索 / 生成 / 校验 / 完成，不伪造进度条）+ 10 s 慢等待提示；评测页分段控件「H6 分题型 / 对照 H5 → H6」（`c` 切换），数据读 `eval_summary.json`；`tests/test_tern_app.py` 52→57、`tests/test_real_datasheet_qa.py` 24→27；新增截图 4 张：`ask-loading-p1`、`eval-compare-p2`（各含 `-dark`） |
| 测试 | `.venv`（Python 3.11，含 fastapi / tern-sdk）**583 passed**；系统 Python 3.14（未装 fastapi / tern-sdk）**523 passed, 60 skipped**（skip 为 `test_week11_service` 3 条 + `test_tern_app` 57 条）；`pytest --collect-only` 583 |
| 文档一致性 | `scripts/verify_docs_consistency.py` → **14/14 PASS**；`git diff --check` 通过；根 `README.md`、`real_datasheet_qa/README.md`、`week12/交付检查清单.md` 计数更新为 583 / 523 / 60 / 57 |
| 源码卫生 | 新增 Python 文件 `ruff check` **清零**（F401/F841/F541/RUF046/RUF100/PYI034/PYI036/S110/SIM102/SIM103/TRY004/TRY203 等，均为风格/类型注解/未用导入变量，行为不变）；修改的既有文件保留基线 26 条（`ask.py` / `tern_app.py` / `tests/test_real_datasheet_qa.py` / `tests/test_tern_app.py` 旧代码未动）；新增文件与 diff 未检出本机用户名路径或真实密钥（测试仅含假 token 字面量）；P2 实验产物中的本机仓库绝对路径已替换为 `<REPO>` |
| 边界 | 未接入默认路径；未做人工金标；未做真实模型端到端的 AgentRunner / 多跳运行；未做 Tern 桌面窗口人工走查（仅 headless 截图 + 离线测试）；P1 多跳检索门禁未过、未集成；工作区改动未提交 |

## 23. 失败归因与多跳检索 round 2（2026-12-24）

> 依据：P1/P2 门禁失败归因（`docs/literature/n1-failure-attribution-p1p2.md`）；按要求先归因、再修复并验证。约束：round 2 预注册 §1–§6 先于实现/运行写定；只改多文档检索分支；不改题库、`eval.py`、H6 冻结产物；未做 git 写操作。

| 项 | 结果 |
|---|---|
| 失败归因（三条未过门禁路线） | 多跳 round 1：doc 聚焦查询改写页排序（4 道退化各丢 1 个 gold 页）+ 同页兄弟扩展占位（重复页槽 0.45→1.30、平均不同页 4.55→3.70），6 gain / 4 loss；混合检索：L2 RRF 净 +2（7 得 5 失，multi_hop 9/20），L3 bi-encoder 余弦重排 0 得 7 失（65/90、6/20，multi_hop 文档覆盖 2.0→1.75），查询 embedding 均值 1795 ms，架构性无稳定增益；claim 支持：5 条 unsupported 中 3 条是引文外细节/推导的过严判定、4 条落在 H6 答对题，且 G1/G2 阈值 = 基线无余量，任何新增拒答必破门禁，自动拒答结构性不可行，保留 `audit_only` |
| 多跳 round 2 预注册 | `docs/literature/n1-preregistration-p1-multihop-round2.md`（§1–§6 写定后才实现/运行；非盲、同 120 题探索性披露；门禁沿用 G1 ≥12/20、G2 ≥11/20、G3 非 multi 100/100、G4 退化 ≤1/20） |
| 门禁结果（单次运行） | **PASS**：G1 15/20、G2 12/20、G3 100/100、G4 0/20；full_hit@5 8→15、gold-quote 2/2 7→12（+q052/q053/q055/q058/q064/q065/q066，无退化）；chunk_recall@5 0.65→0.85；零 LLM、1.67 s；冻结哈希一致、确定性通过；产物 `real_datasheet_qa/experiments/p1_multihop_round2/`（`gate.py`、`gate_results.json`、`report.md`、`gate_stdout.log`） |
| 集成与测试 | 新增 `real_datasheet_qa/retrieval_v3.py`（复用 `retrieval_v2.doc_ranked`；基线锚定 + 缺失聚焦页补位；无兄弟扩展）；`retriever.py` 仅多文档分支委派 v3，原 H3 路由保留为 `_retrieve_baseline`；新增 `tests/test_retrieval_v3.py` 5 项；全量 `.venv` **588 passed**，系统 Py3.14 **528 passed, 60 skipped** |
| 全量端到端 | 120 题 `eval.py` → `real_datasheet_qa/experiments/p1_multihop_round2_full/`（591.9 s，模型为当前 `.env` 的 `group/claude-chain`；H6 原模型 `maas-api-antdigital/deepseek-v4.1-flash-1214` 已不在网关 47 个可用模型内，答案/引用指标不可与 H6 直接对比）：可答准确 64/90（71.1%）、过度拒答 14/90（15.6%）、不可答拒答 30/30（100%）、引用有效 107/107（100%）、解析失败 1/120、模型调用失败 0；**模型无关的检索指标**与 H6 同索引对比：full_hit@5 0.7778→0.8556（70→77/90，multi_hop 8→15/20）、chunk_recall@5 0.8333→0.8778（75→79/90）、hit@5 0.8889→0.9000，其余检索指标不变——与 round 2 门禁的 +7 full_hit / +4 chunk recall 增益一致；检索延迟均值 3.2 ms；LLM 平均 4932 ms / P95 12718 ms；tokens 223,767 / 64,402；成本 $0（`.env` 单价 0） |
| 未修复（结构性） | 混合检索（需页级融合/cross-encoder 与独立留出集）、claim 自动拒答（需人工金标与策略重设计）——按归因不启用、不改默认、不再同批调参 |
| 验证 | `scripts/verify_docs_consistency.py` → 14/14 PASS；`git diff --check` 通过；新增文件 ruff 清零；`retriever.py` 保留既有 5 条基线 ruff 提示未动 |
| 边界 | 非盲、同批探索性；独立留出集 v0.2 与人工金标仍未建；Tern 走默认 `retriever.retrieve`，多文档检索随集成生效；改动未提交 |

## 24. 其他失败项修复：P2 混合检索 round 2 + claim checker v2 round 2（2026-12-24）

> 依据：`docs/literature/n1-failure-attribution-p1p2.md`；两个 round 2 各自先预注册、后单次运行；均未接入默认问答/默认检索（P1 round 2 已在 §23 接入，成为新默认基线）。

| 项 | 结果 |
|---|---|
| P2 混合检索 round 2 预注册 | `docs/literature/n1-preregistration-p2-hybrid-round2.md`（§1–§6 写定后运行；非盲披露；候选：Qwen3 查询指令 + 重复页槽位 dense 页补位） |
| P2 round 2 门禁（单次、11.97 s、零答案 LLM） | **PASS**：G1 总体 full_hit@5 0.8667（78/90）≥0.7778；G2 multi_hop 15/20 ≥12；G3 对当前默认 77→78（+1）；G4 multi_hop 15=15；G5 逐题退化 0；新获得 q042、无退化；改 7 题 hits、其余 83 题不变；平均不同页 4.33→4.41；冻结哈希一致、确定性通过；产物 `real_datasheet_qa/experiments/p2_hybrid_round2/` |
| P2 embedding 成本 | 缓存命中（`opencode-go/qwen3-embedding-8b`、4096 维、5940 chunks）；离线批量 32 条/请求：4 次调用、tokens 6,488、$0、10.06 s（120 题）；在线单条查询 embedding 按 round 1 实测约 1.8 s/次，**不接入默认检索**；新增 `tests/test_hybrid_round2.py` 5 项 |
| P1 claim 支持 round 2 预注册 | `docs/literature/n1-preregistration-p1-claim-support-round2.md`（checker v2：`_IDENT_STOP` 增加通用大写词；`/` 成对标识符按段匹配；primary 新快照 `experiments/p1_multihop_round2_full/eval_results.jsonl`，H6 仅作对照） |
| Claim round 2 结果（primary 新快照） | 基线 64/90（71.1%）、过度拒答 14/90（15.6%）、不可答拒答 30/30、引用 107/107；checker v2：194 claims（supported 101 / no_evidence 89 / unsupported 4：q013#0、q020#0、q039#0、q068#2）；`strict_any_unsupported` 62/90（68.9%）、18/90、30/30 **三关通过**；`all_claims_unsupported` 63/90、16/90、30/30 **通过**；`strict_any_non_supported` 61/90、19/90 未过 G2；`audit_only` 通过；H6 对照结论不变（unsupported 5，仅 `audit_only` 通过） |
| Claim 解读（必须同读） | 门禁为 H6 时代绝对阈值；新快照基线本身高于阈值；通过的两个策略相对新基线分别降 2/1 正确、增 4/2 过度拒答 → 属“历史阈值下通过、对新基线退化”，**不启用自动拒答**、不改默认行为；人工金标与独立留出集仍未建 |
| 测试与文档 | `.venv` 全量 **595 passed**；系统 Python 3.14 **535 passed, 60 skipped**；`scripts/verify_docs_consistency.py` 14/14 PASS；`git diff --check` 通过；新增文件 ruff 清零；README / 模块 README / checklist 计数更新为 595 / 535 / 60；失败归因文档追加 §5 |
| 边界 | 两项 round 2 均为非盲、同 120 题探索性；不外推；P2 embedding 未上线；claim 拒答未启用；H6 基线数字未改 |


## 25. Tern 输入焦点与点击外部失焦交互修复（2026-12-24）

> 触发：用户实机反馈（先是不显示输入光标，随后是点击空白处光标不消失）；仅改 Tern 控制台界面交互与测试/文档，不改 `ask.py`、检索、题库、评测口径与历史结论。

| 项 | 结果 |
|---|---|
| 光标不显示根因 | Tern `focus` 操作按视图派生的节点 id 寻址（实际为 `main.main.scroll.ask.page.ask.stage.ask.input` / `...settings...api_key`），此前传的是构造 key `ask.input` / `settings.*`，无节点匹配；且主循环每次渲染都无条件重新 `focus`，无法失焦 |
| 修复（焦点 id） | 新增 `node_id_for_key` / `key_for_node_id` 用 `tern_sdk.reconcile.View.build(view)` 做逻辑 key ↔ 派生 id 映射；`Console.focus_node_id()` 供主循环每次渲染/`FocusEvent` 后使用；`handle_focus` / `handle_action` 先映射再切配置字段焦点或 reveal |
| 修复（失焦与门控） | 问答/配置输入与引用/历史浮层增加 `actions={"outside": ...}`：点击外部失焦（隐藏聚焦环与键盘焦点，sans `field` 光标不再显示）；`input_focused` 状态控制 `focus_id()`/`focus_node_id()` 返回 `None`；失焦时文本键不改草稿/配置字段；示例卡片点击的 activate 先于输入 outside 动作到达时用 `_refocus_pending` 保持焦点；配置字段点击互换、`Tab` 恢复并切换、`继续编辑`/关闭浮层/重选历史后恢复问答焦点；引用与最近问答浮层点击外部关闭（原 `on_action close` 未接 `actions`） |
| 回归测试 | `tests/test_tern_app.py` 58→62 项（派生 id 焦点、问答失焦/输入门控、示例点击保持焦点、配置字段失焦/切换/Tab、浮层关闭恢复焦点并断言 `outside=close`）；`.venv` 全量 **600 passed**；系统 Python 3.14 **535 passed, 65 skipped** |
| 真实 Tern headless 复核 | `tern shot` 点击输入框：`.sf-input.focused` 出现、`.sf-caret` 随闪烁相位 opacity `1 → 0 → 1`；点击空白：`.focused` 消失、光标不再显示，失焦后输入 `zzz` 不进入草稿；示例卡片点击后保持 `.focused` 与光标；配置页空白失焦/点击字段切换/失焦输入被忽略/失焦后 `Tab` 恢复并切到下一字段（下一轮实际运行需重启 `datasheet-qa` 载入新模块） |
| 文档与验证 | README / 模块 README / checklist 测试计数同步为 600 / 535 / 65 与 62 项 Tern 测试；`scripts/verify_docs_consistency.py` 14/14 PASS；`git diff --check` 通过；新增代码 ruff 无新增提示（既有基线 7 条） |
| 边界 | 不改变 `ask.py`/`retriever.py`/实验产物/`.env`；改动未提交；无独立桌面人工走查（仅 headless `tern shot` + 离线测试） |


## 26. 待办文档化与全量项目维护（2026-12-24）

> 目的：把当前待办固化到仓库文档，随后做一次项目级维护检查；不改问答/检索/评测口径、依赖与 `.env`。

| 项 | 结果 |
|---|---|
| 待办文档 | 新增 `docs/TODO.md`（成熟度结论、阻塞项、研究/接入决策、Tern 收尾、工程卫生、明确不做清单）；README 首页与 `docs/architecture.md` §9 增加指针；引用的协议与代码路径均已核对存在 |
| 测试 | `.venv` 全量 600 条通过；系统 Python 3.14 为 535 条通过、65 条跳过（与 README / 模块 README / checklist 计数一致） |
| 文档一致性 | `scripts/verify_docs_consistency.py` → 14/14 PASS（含 pytest 收集 600 条）；`git diff --check` 通过 |
| 链接检查 | 全仓 143 个 Markdown 的相对链接扫描：仅 `docs/REPORT.md` 两处 `…` 占位符被当成链接，无真实失效链接 |
| 脱敏与密钥 | 已跟踪文件无本机绝对路径（`C:\Users\...` / `/Users/...` / 本机用户名）；无跟踪 `.env`、PDF、私钥；仅 `.env.example` 占位 `YOUR_API_KEY_HERE` 与测试里的假 key（如 `sk-test-secret`）；`.env` 保持 ignored 且未读取 |
| 体积与临时文件 | 既有跟踪文件 518 个 + 新增 `docs/TODO.md`；最大跟踪文件为实验产物 `real_datasheet_qa/experiments/p2_hybrid/ablation_results.json`（约 749 KB），其余为实验 JSONL 与展示截图；无 `.tmp`/`.bak`/`scratch/` 残留；清理测试生成的 `__pycache__` / `.pytest_cache` / `.ruff_cache` |
| Lint 基线 | 改动文件仅余既有 7 条 ruff 基线提示（RUF100×6、RUF059×1）；全仓 `ruff check .` 默认规则 324 条既有提示（集中在历史周代码），未批量清理以免混合功能改动，已在 TODO §4 记录 |
| 文档体量 | `README.md` 381 行、`docs/TODO.md` 62 行、`docs/architecture.md` 125 行、`docs/VERIFICATION.md` 477 行、`docs/LOG.md` 672 行、`docs/REPORT.md` 1173 行，均在软上限内 |
| 发布状态 | 本轮提交在 `v1.8`（`fb79dac`）之后；未移动 `v1.8` 标签、未改 Release，是否重新发布记入 `docs/TODO.md` §4 |
| 边界 | 本轮仅修复 Tern 焦点/失焦交互、补待办文档与文档维护，不改 `ask.py` / 检索 / 题库 / 实验产物 / 依赖 / `.env` |


## 27. Tern 控制台 UI/UX 重设计与引文换行折叠（2026-12-25）

> 目的：按用户要求把精力放在 UI 设计与交互体验上；随后修复回答页引文被 PDF 换行拆成竖排碎片的问题。不改 `ask.py`、检索、题库、评测口径、依赖与 `.env`。

| 项 | 结果 |
|---|---|
| 问答页 | 用户问题改右对齐气泡（`--accent-tint`）；回答卡按状态 `tone` 着色（已回答 / 证据不足 / 错误 / 加载）并加中文徽标；引用改为通栏卡片（S 徽章、hover/active、右侧 chevron）；被拒引用与检索命中/处理流程补齐图标且展开箭头随状态翻转；导出按钮加 download 图标；示例卡片按类型配图标；缺证据改为图标行 |
| 引用原文浮层 | 引文改左侧 accent 竖线 quote block；底部新增「上一条 / 下一条」与 `1 / N` 位置指示，单条或首尾自动禁用；移除与按钮箭头重复的键帽 |
| 历史 / 评测 / 配置 | 历史行为通栏卡片 + 状态色标（已回答绿 / 证据不足琥珀）+ chevron，清空改危险态 + trash；评测章节标题统一为图标 + 分隔线，对照 delta 按指标方向着色（准确率升绿降红、过度拒答降绿升红、0 灰）；配置 row 输入框修为 380px 对齐，保存/测试反馈改图标行（✓ / ✗ / spinner），环境变量对照箭头翻转 |
| 引文排版修复 | 新增 `flow_text()`：把 PDF/模型引文的换行折叠为一段（CJK 行间不加空格、拉丁行间一个空格），用于引用行与原文浮层引文块；`locate_quote` 校验与 `mark` 高亮仍使用原始 `quote` |
| 样式 token | 移除误用的 `--card` / `--raise` / `--fill-1`，改用 Tern 文档列出的 `--bg-4` / `--bg-5` / `--l1` / `--l2` / `--fill-2` / `--accent-tint` 等，无 hex、不改字体栈 |
| 测试 | `tests/test_tern_app.py` 62→64（多行引文展示折叠 + `flow_text` CJK/拉丁规则）；`.venv` 全量 **602 passed**；系统 Python 3.14 **535 passed, 67 skipped** |
| Tern 实测 | headless `tern shot` 复核 12 个状态 light + dark：idle / answer / loading / refused / error / eval / compare / settings / settings_saved / history / citation / expanded；临时驱动与截图留在仓库外，未入库 |
| 文档与验证 | README / 模块 README / checklist 测试计数同步为 602 / 535 / 67 与 64 项 Tern 测试；修正模块 README 中 `--card`/`--raise` 与 340px 的过时描述；`docs/TODO.md` 基线更新；`scripts/verify_docs_consistency.py` 14/14 PASS；`git diff --check` 通过 |
| 边界 | 仅改 `real_datasheet_qa/tern_app.py`、测试与文档；未重拍 `docs/showcase/tern/` 截图；不改 `ask.py` / 检索 / 题库 / 实验产物 / 依赖 / `.env` |


## 28. Tern 截图重拍与 README 视觉化（2026-12-25）

> 目的：把 `docs/showcase/tern/` 的 32 张截图全部更新为 UI/UX 重设计后的界面；把根 README 从长段落改为视觉优先（Hero + 界面一览 + 交互一览），文字细节下沉到模块 README。

| 项 | 结果 |
|---|---|
| 截图重拍 | 32 张全部重拍为 2800×1800（1400×900 @2x）：idle / loading / answer / refused / no-hits / citations-rejected（含 open）/ parse-error / error / details / citation-drawer / history / eval / compare / settings 及深色版；临时驱动在仓库外，未入库 |
| 截图复核 | answer 气泡 + 通栏引用卡片、refused 琥珀卡、rejected-open 展开表、parse-error 错误卡、details 展开明细、citation 抽屉上一条/下一条、history 状态色标、compare delta 方向色、settings 380px 输入框；模型名更新为当前 `group/claude-chain` |
| README | 顶部改为居中 Hero（主截图 + 4 枚徽章 + 快捷入口）；新增「界面一览」双列截图矩阵（6 组主状态 + 可折叠深色区）与「交互一览」按键表 + 设计要点；原长段 Tern 描述拆为 5 条能力 bullet；保留指标、快速开始、目录等原有内容与命令 |
| 测试与门禁 | `.venv` 全量 **602 passed**；`scripts/verify_docs_consistency.py` 14/14 PASS；`git diff --check` 通过 |
| 边界 | 不改代码、测试、依赖与 `.env`；仅更新截图与文档 |

## 29. 浏览器版阅读台（外部访问主界面）与提示词增强（2026-12-28）

> 触发：用户要求把主界面从 Tern 内迁到外部浏览器访问，参考 Alma 与 Kettu，并加入提示词增强；只新增交互层与后端 API，不改 `ask.py` 检索/引用校验/评分口径、题库、评测结论与 `.env`。

| 项 | 结果 |
|---|---|
| 参考与设计 | 读 Alma（`alma-server` REST/WebSocket + 多端客户端、Prompt Optimizer 在输入框旁、支持撤销）与 Kettu（侧栏 + 主会话 + 上下文侧栏、审批/结构化问答、移动端平价）；据此定下「左侧会话/导航 + 中间问答 + 右侧证据栏」信息架构和 HTTP/SSE 输入输出口 |
| 后端 | 新增 `real_datasheet_qa/web_app.py`：`WebService`（惰性 reTriever/client、`ask`/`enhance`/`page_context`/`settings`/`eval_overview`/`history_items`）、`HistoryStore`（与 Tern 共用 `index/recent_qa/history.json`，最多 12 条，原子写入）、`public_result`（五态标签 + `display_answer` + `export_markdown`）、`enhance_prompt`（同网关 JSON 改写）、`validate_settings_update` / `public_settings`（复用 `tern_app.SettingsForm` 规则、Key 只写不读）；FastAPI 路由 `/`、`/static/*`、`/api/meta`、`/api/ask`（SSE：phase → result/error）、`/api/enhance`、`/api/history[/{id}]`、`/api/eval`、`/api/settings`、`/api/settings/test`、`/api/page` |
| 前端 | 新增 `real_datasheet_qa/web/{index.html,styles.css,app.js}`：Claude 官网风格暖纸底色 + 陶土 accent + 衬线标题（零外部字体/CDN、明暗双主题）；空闲页示例卡片、用户气泡、五态回答卡/拒答卡、加载阶段步进（真实 SSE `retrieve/generate/verify` + 计时 + 停止）、引用卡片、证据侧栏（引文 + `locate_quote` 页内高亮 + 运行诊断）、评测指标卡/对比表/分题型条形、掩码设置表单（就地校验、保存、测试连接）、提示词增强预览（可编辑、采用/重新增强/放弃、一键撤销）、hash 深链 `#eval` / `#settings` / `#history=<id>` |
| 提示词增强 | 输入框「增强提示词」或 `Ctrl/⌘+E`；system 明确「只改写不回答、不编造器件事实、保留型号/数值/单位/语言」，`response_format=json_object`、`temperature=0.2`、`max_tokens=512`；解析支持被包裹 JSON 与纯文本回退；空草稿 422、模型失败 502 友好提示；前端保留原问题并可撤销 |
| 安全边界 | 默认监听 `127.0.0.1:8765`（无鉴权、不暴露公网）；带 `Origin` 的写请求校验同 host，否则 403；`GET /api/settings` 与所有响应不包含 API Key；API 响应 `Cache-Control: no-store`；静态目录只读挂载 |
| 实机问题与修复 | Kettu 浏览器首次提问报 `Invalid port: ':1]'`：系统 `NO_PROXY` 含 `[::1]`，httpx 创建 Client 时解析失败；在 `shared/llm.py` 新增 `is_loopback_url()` 并对本机地址使用 `trust_env=False`，`tern_app.probe_gateway` 同步处理；修复后真实问答、增强与测试连接均通过 |
| 浏览器真实验收（Kettu browser） | 首页渲染 → 点单跳示例得到已回答（S1 · STM32WB.pdf p.119 · 引文换行折叠）→ 点击引用展开右侧栏（引文 + 页内高亮上下文）→ 运行诊断（5 条命中、Tokens 1572/233、耗时 2.52 s、raw_answer 折叠）→ 提示词增强真实调用（返回改写 + 3 条 notes）→ 采用增强填入输入框 → 撤销恢复原草稿 → 不可答示例（NE555）呈现「证据不足」琥珀卡与缺失项 chips → 深色主题切换 → 评测页 4 指标卡/对比表/分型条形 → 设置页掩码 Key、测试连接成功；无控制台报错 |
| 截图 | `docs/showcase/web/`：`web-hero.png`、`web-answer.png`、`web-eval.png`、`web-settings.png`（浅色）与 `web-hero-dark.png`（深色），Chrome headless 1440×900 @2x 真实页面（2880×1800）；README 顶部与「界面一览」改为浏览器版主图，Tern 32 张截图折叠为可选回退 |
| 测试 | 新增 `tests/test_web_app.py` 22 项（增强解析/纯文本/非法、提示词、设置掩码/校验/不泄露 Key/保存与探测、五态、历史持久化/删除/清空、失败不记历史、页上下文、评测读取、静态资源、meta/设置、`/api/ask` SSE 与错误事件、空问题 422、增强 502、跨站 Origin 403、回环地址判断）；`.venv` 全量 **624 passed**；系统 Python 3.14 **535 passed, 89 skipped**（skip：week11 3 + Tern 64 + Web 22） |
| 文档与门禁 | README / 模块 README / architecture / TODO / LOG / checklist 与 `docs/showcase/web/` 同步；`scripts/verify_docs_consistency.py` 14/14 PASS；`git diff --check` 通过；本轮未改依赖与 lock，未提交 |
