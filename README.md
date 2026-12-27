<div align="center">

# EE-Datasheet-QA · 芯典 阅读台

**本地数据手册问答，每条结论都能回看原文。**

[![tests](https://img.shields.io/badge/tests-624%20passed-2ea043?style=flat-square)](#运行测试)
[![python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](#快速开始)
[![Web UI](https://img.shields.io/badge/UI-Web%20%C2%B7%20FastAPI-c4613f?style=flat-square)](#启动浏览器版阅读台)
[![Tern](https://img.shields.io/badge/Tern-1.0-0ea5a4?style=flat-square)](https://github.com/stencil-hq/tern)
[![license](https://img.shields.io/badge/License-MIT-6b7280?style=flat-square)](LICENSE)

<img src="docs/showcase/web/web-answer.png" width="880" alt="芯典 阅读台（浏览器版）· 已回答">

<p>
  <sub>浏览器版主界面 · 引用校验 · 原文可回看</sub><br>
  <a href="docs/showcase/web/web-answer.png">浅色原图</a> ·
  <a href="docs/showcase/web/web-hero-dark.png">深色主题</a> ·
  <a href="#界面一览">全部界面</a> ·
  <a href="https://zkw90274-dot.github.io/vertical-agent-lab/showcase/index.html">在线展示页</a>
</p>

</div>

> **主界面已迁到浏览器并更名「芯典」**：`real_datasheet_qa/web_app.py`（FastAPI + 原生前端，Claude 官网风格暖纸排版）在本机 `http://127.0.0.1:8765/` 提供问答 / 评测 / 设置与提示词增强；桌面快捷方式「芯典 阅读台」可一键隐藏启动本地服务并打开浏览器；Tern 控制台保留为可选回退，两者共用同一份最近问答记录。

> 本仓库同时是 **12 周垂类智能体学习路线** 的项目脚手架：学习路线 [`docs/PLAN.md`](docs/PLAN.md) · 调研报告 [`docs/REPORT.md`](docs/REPORT.md)（v4）· Agent 工程坑 [`docs/agent-pitfalls-research.md`](docs/agent-pitfalls-research.md) · 每周记录 [`docs/LOG.md`](docs/LOG.md) · 待办 [`docs/TODO.md`](docs/TODO.md) · 交付检查 [`week12/交付检查清单.md`](week12/交付检查清单.md) · 最终报告 [`week12/final_report.md`](week12/final_report.md)。

## 界面一览

### 浏览器版（主界面）

> 由本机 Chrome headless 用当前代码真实渲染（1440×900 @2x），不是手绘稿；点击图片查看原图。

| 首页 · 暖纸排版 | 深色主题 |
|---|---|
| [![首页](docs/showcase/web/web-hero.png)](docs/showcase/web/web-hero.png) | [![深色首页](docs/showcase/web/web-hero-dark.png)](docs/showcase/web/web-hero-dark.png) |
| **已回答 · 引用卡片** | **评测 · 预注册实验对比** |
| [![已回答](docs/showcase/web/web-answer.png)](docs/showcase/web/web-answer.png) | [![评测](docs/showcase/web/web-eval.png)](docs/showcase/web/web-eval.png) |
| **设置 · 掩码 Key + 测试连接** | **证据侧栏**（点击引用展开） |
| [![设置](docs/showcase/web/web-settings.png)](docs/showcase/web/web-settings.png) | 右侧栏展示引文原文、`locate_quote` 页内高亮与运行诊断（见 `docs/VERIFICATION.md` §29） |

<details>
<summary><b>Tern 控制台（可选回退）· 32 张截图</b></summary>

> Tern 截图由 Tern 1.0.0 headless `tern shot` 用当前代码真实渲染（1400×900 @2x）。

| 已回答 · 引用校验 | 证据不足 · 安全拒答 |
|---|---|
| [![已回答](docs/showcase/tern/ask-answer.png)](docs/showcase/tern/ask-answer.png) | [![证据不足](docs/showcase/tern/ask-state-insufficient-p0.png)](docs/showcase/tern/ask-state-insufficient-p0.png) |
| **引用原文抽屉** · 原文高亮 + 上一条/下一条 | **最近问答** · 状态色标 + 清空确认 |
| [![引用原文](docs/showcase/tern/ask-citation-drawer-p0.png)](docs/showcase/tern/ask-citation-drawer-p0.png) | [![最近问答](docs/showcase/tern/ask-history-p0.png)](docs/showcase/tern/ask-history-p0.png) |
| **加载中** · 四阶段进度 + 可取消 | **引用未通过校验** · 展开被拒原因 |
| [![加载中](docs/showcase/tern/ask-loading-p1.png)](docs/showcase/tern/ask-loading-p1.png) | [![引用未通过校验](docs/showcase/tern/ask-state-citations-rejected-open-p0.png)](docs/showcase/tern/ask-state-citations-rejected-open-p0.png) |
| **检索无命中** | **模型输出无法解析** |
| [![检索无命中](docs/showcase/tern/ask-state-no-hits-p0.png)](docs/showcase/tern/ask-state-no-hits-p0.png) | [![解析失败](docs/showcase/tern/ask-state-parse-error-p0.png)](docs/showcase/tern/ask-state-parse-error-p0.png) |
| **展开明细** · 检索命中与处理流程 | **评测** · 对照 H5 → H6（delta 方向着色） |
| [![展开明细](docs/showcase/tern/ask-details-p0.png)](docs/showcase/tern/ask-details-p0.png) | [![评测对照](docs/showcase/tern/eval-compare-p2.png)](docs/showcase/tern/eval-compare-p2.png) |
| **空闲页** · 示例按题型配图标 | **配置** · 380px 输入框 + 图标反馈 |
| [![空闲页](docs/showcase/tern/ask-idle.png)](docs/showcase/tern/ask-idle.png) | [![配置](docs/showcase/tern/settings.png)](docs/showcase/tern/settings.png) |

<details>
<summary><b>深色主题截图（点击展开）</b></summary>

| 深色 · 已回答 | 深色 · 引用原文 |
|---|---|
| [![深色已回答](docs/showcase/tern/ask-answered-p0-dark.png)](docs/showcase/tern/ask-answered-p0-dark.png) | [![深色引用原文](docs/showcase/tern/ask-citation-drawer-p0-dark.png)](docs/showcase/tern/ask-citation-drawer-p0-dark.png) |
| **深色 · 空闲** | **深色 · 评测对照** |
| [![深色空闲](docs/showcase/tern/ask-idle-dark.png)](docs/showcase/tern/ask-idle-dark.png) | [![深色评测](docs/showcase/tern/eval-compare-p2-dark.png)](docs/showcase/tern/eval-compare-p2-dark.png) |

全部 32 张截图（含错误、拒答、历史、加载、状态图与深色版）见 [`docs/showcase/tern/`](docs/showcase/tern/)。
</details>

</details>

## 交互一览

### 浏览器版（主界面）

| 操作 | 动作 |
|---|---|
| `Enter` | 发送问题（`Shift+Enter` 换行；中文输入法组合中不误触发） |
| `Ctrl / ⌘ + E` | 提示词增强：调用本地网关改写问题，预览可编辑；采用 / 重新增强 / 放弃，采用后可一键撤销 |
| `Ctrl / ⌘ + K` | 新对话（保留「最近问答」历史） |
| `Esc` | 关闭增强预览 → 关闭证据侧栏 |
| 点击引用卡片 | 右侧展开引文原文与页内上下文（高亮命中）；「运行诊断」查看命中、耗时、Tokens、被拒原因与 raw_answer |
| 示例卡片 / 最近问答 | 点击示例直接提问；点击历史重开旧结果（不重新调模型）；支持单条删除与清空；`#eval` / `#settings` / `#history=<id>` 可深链 |

- **视觉语言**：暖纸底色 + 陶土 accent + 衬线标题（Claude 官网风格），零外部字体/CDN；明暗双主题，跟随系统并可手动切换。
- **反馈诚实**：加载只显示真实 SSE 阶段（检索 / 生成 / 校验）与已用时间，不伪造百分比；五类结果状态独立呈现，校验口径随结果可查。
- **引用与证据**：引文换行折叠为一段；侧栏用 `locate_quote` 在原文页定位并高亮，与 Tern 控制台语义一致。
- **提示词增强**：只改写用户问题（更明确、更易检索），不回答、不编造器件事实；返回 `enhanced + notes`，模型异常或限流给出友好提示。

### Tern 控制台（可选回退）

| 按键 | 动作 |
|---|---|
| `Enter` | 提问 / 打开当前选中引用的原文 |
| `↑` `↓` | 切换引用（含展开的被拒引用）/ 切换历史记录 |
| `Tab` | 问答 ↔ 评测 ↔ 配置；配置页切换字段 |
| `1`–`4` | 填入示例问题（不自动提交） |
| `d` | 展开 / 收起被拒引用、检索命中与处理流程 |
| `c` | 评测页切换「H6 分题型 / 对照 H5 → H6」 |
| `Esc` | 逐级关闭浮层 / 取消请求 / 清空草稿 / 二次确认离开 |
| `Ctrl+T` | 配置页测试连接 |

- **控制台版心**：问答 720px / 评测 1040px / 配置 840px；回答正文 66ch；问题右对齐气泡，回答卡按状态着色（已回答绿 / 证据不足与无命中琥珀 / 解析失败红 / 加载中 accent）。
- **引用可回看**：通栏引用卡片带 S 徽章、悬停/选中态与 chevron；原文抽屉高亮引文，底部上一条/下一条与 `1 / N` 位置；引文换行折叠为一段（`flow_text`）。
- **明暗双主题**：只用 Tern 语义 token（`--bg-*` / `--l1` / `--accent*` / `--t1..t4` 等），无 hex、不改字体栈。
- **验证**：`tern shot` 逐状态截图 + 64 项离线测试覆盖键盘、焦点、引用、历史、配置与评测视图。

## 启动浏览器版阅读台（主界面）

```bash
pip install -r requirements-web.txt           # fastapi / uvicorn（若只装过 requirements-dev.txt 需补装；requirements-all.txt 亦包含）
python real_datasheet_qa/web_app.py           # 启动本机 Web UI，默认 http://127.0.0.1:8765/ 并自动打开浏览器
python real_datasheet_qa/web_app.py --port 8765 --no-browser   # 不自动打开浏览器
```

- **外部访问**：只需浏览器打开本机地址，不依赖 Tern 运行时；默认只监听 `127.0.0.1:8765`、没有鉴权，**请勿暴露到公网**（`--host` 可改监听地址，页面只放本机）。
- **三个视图**：问答（示例卡片、状态区分、引用卡片、加载阶段、证据侧栏）、评测（指标卡 + 实验对比表 + 分题型条形）、设置（掩码 API Key；保存原子写回 `.env` 并重建客户端；测试连接只请求 `GET /models`）。
- **提示词增强**：输入框「增强提示词」或 `Ctrl/⌘+E`，由本地网关把草稿改写为更清晰的问题，预览可编辑后再采用；不会替你回答或编造参数。
- **与 Tern 共用历史**：最近问答读写 `index/recent_qa/history.json`（最多 12 条，已被忽略），源文件说明见 `real_datasheet_qa/README.md`。
- **桌面快捷方式**：`scripts/launch_web.py` 先检测 `127.0.0.1:8765` 是否已有本服务，没有则以无控制台窗口方式启动 `web_app.py`、等待就绪后再打开浏览器；桌面快捷方式「芯典 阅读台」指向 `pythonw.exe scripts/launch_web.py`，图标为 `real_datasheet_qa/web/icon.ico`（书页 + 校验对勾）。

<details>
<summary><b>可选回退：Tern 控制台</b></summary>

```bash
pip install -r requirements-ui.txt
datasheet-qa                                  # 在 Tern 窗格内启动（Windows，见下节）
python real_datasheet_qa/tern_app.py          # 在 Tern 终端内打开交互控制台
python real_datasheet_qa/tern_app.py --eval   # 任意终端：纯文本评测概览
```

</details>

---

## 展示页

- 单文件静态展示页（离线可看；回放 2026-12-20 真实录制，非实时）：[`docs/showcase/index.html`](docs/showcase/index.html)
- 在线版（GitHub Pages）：<https://zkw90274-dot.github.io/vertical-agent-lab/showcase/index.html>
- 展示页数据：`docs/showcase/showcase_data.json`（QA 可答/拒答 + 诊断成功/证据不足拒答，共 4 条轨迹）
- 重录（会调用真实 LLM 并覆盖数据与页面内嵌数据块）：

```bash
python scripts/record_showcase.py --dry-run   # 只校验 fixture 与参数，不调用 LLM
python scripts/record_showcase.py             # 真实录制 4 条轨迹
```

---

## 真实数据手册问答（EE-Datasheet-QA v0.1）

基于本地 30 份真实电子元器件数据手册（MCU / 传感器 / 电源 / 音频 / 接口显示 / 电机驱动）的检索 + 引用校验问答评测。PDF 不进入仓库，只提交 `manifest.json`（文件名/sha256/页数）与带页码的短引用；派生索引写到被忽略的 `index/real_datasheet/`。详见 [`real_datasheet_qa/README.md`](real_datasheet_qa/README.md)。

当前默认流程（H2 引用校验 Unicode 归一 + H3 型号实体路由检索 + H5 提示词 + H6 `max_tokens=4096`，2026-12-20 全量 120 题）：可答题准确率 **62/90（68.9%）**、过度拒答 **21.1%（19/90）**、不可答拒答 **100%（30/30）**、引用有效率 **97.9%（93/95）**、检索 full_hit@5 **0.778**；原始基线（H2/H3 之前）准确率 46.7%（42/90）。按预注册判定，H1 门禁失败（未调 LLM）、H4 门禁未过（未跑全量、代码已恢复）、H2 通过、H3/H5/H6 部分达成但经用户决定保留。文献笔记与预注册见 [`docs/literature/`](docs/literature/n1-gap-research.md)，实验产物见 [`real_datasheet_qa/experiments/`](real_datasheet_qa/experiments/h6_max_tokens/README.md)。2026-12-24：多跳检索 round 2（`retrieval_v3.py`，基线锚定 + 聚焦页补位）通过预注册门禁（检索-only：multi_hop full_hit@5 8→15/20、gold-quote 2/2 7→12/20、非 multi 100/100 一致、基线退化 0/20）并接入 `retriever.py` 的多文档分支；上列 H6 答案/引用数字是接入前用原检索得到的历史冻结结果，见 `docs/VERIFICATION.md` §23。2026-12-24 另：P2 混合检索 round 2（`retrieval_hybrid_v2.py`，指令化查询 embedding + 重复页槽位 dense 页补位）通过预注册五门禁（78/90、multi_hop 15/20、相对当前默认 +1 且 0 退化，未接入默认检索）；claim checker v2 在新快照上使 `strict_any_unsupported` 与 `all_claims_unsupported` 满足历史门禁阈值（对基线有退化，未启用自动拒答）；见 §24。

### 浏览器版阅读台能力

- **问答界面**：Claude 风格暖纸排版；空闲页衬线标题 + 四题型示例卡片；问题气泡右对齐；回答按五类状态独立呈现（已回答 / 检索无命中 / 证据不足 / 引用未通过校验 / 解析失败），错误卡带分类提示与重试。
- **加载与引用**：加载卡只显示真实的 `retrieve → generate → verify` SSE 阶段、当前细节与已用时，可停止等待；引用卡片带 `S1` 徽章、文档与页码、折叠换行的引文；被拒引用与诊断集中到右侧栏。
- **证据侧栏（Kettu 风格右栏）**：点击引用展开引文原文 + 带 `<mark>` 的页内上下文（`GET /api/page` 复用 `locate_quote`）；「运行诊断」展示状态、模型、耗时、Tokens、成本、检索命中、通过/被拒引用与 `raw_answer`。
- **提示词增强**：输入框按钮或 `Ctrl/⌘+E`；服务端用同一网关调模型（JSON `{enhanced, notes}`，低温度、限长），只改写不回答、不编造；前端支持预览编辑、采用、重新增强、放弃与一键撤销。
- **评测与设置**：评测页读取已提交 `eval_summary.json`（4 指标卡 + 较基线 pp + H1–H6 对比表 + 分题型条形）；设置页掩码显示 API Key（留空保持原 Key）、就地字段校验、保存后 `load_settings(override=True)` 重建客户端、`POST /api/settings/test` 探测网关。
- **Agent 输入输出接口（HTTP）**：输入为问题文本、增强草稿、设置表单、历史条目 id、页上下文查询；输出为 SSE 事件（`phase` / `result` / `error`）与 JSON（`GET /api/meta`、`GET/DELETE /api/history[/{id}]`、`GET /api/eval`、`GET/PUT /api/settings`、`POST /api/settings/test`、`POST /api/enhance`、`POST /api/ask`、`GET /api/page`）。
- **边界与安全**：默认仅本机监听；写接口拒绝跨站 `Origin`；API Key 只写不读；前端不加载外部资源；本机地址调用自动绕过系统代理（修复 `NO_PROXY` 含 `[::1]` 时 httpx 解析端口报错）。
- **实现与验证**：`real_datasheet_qa/web_app.py` + `web/{index.html,styles.css,app.js}`（无 npm / 无构建步骤）；`tests/test_web_app.py` 22 项离线测试（服务层 + HTTP API + SSE + 同源检查）；浏览器实机验收见 `docs/VERIFICATION.md` §29。

### Tern 控制台（可选回退）能力

- **问答页**：72ch 居中阅读列（标题 + 单环输入条内嵌主按钮 + 2×2 示例卡片，点击或 1–4 填入不自动提交，空输入禁用提问）；加载可停止/取消，显示四阶段进度（检索 / 生成 / 校验 / 完成，10 秒后提示慢等待）；五类结果状态分开呈现（已回答 / 检索无命中 / 证据不足 / 引用未通过校验 / 模型输出无法解析）。
- **引用与原文**：通过校验的引用可选中并打开右侧原文抽屉（↑↓ / Enter / 点击，原文 `mark` 高亮）；被拒引用与检索命中/处理流程用受控披露（点击或 `d`）；回答卡写明“通过校验只说明原文已定位，不代表结论一定正确”。
- **历史与导出**：最近问答上限 12 条本地保存（`index/recent_qa/`，可重开/清空），可导出 Markdown。
- **评测与配置**：评测页分段切换「H6 分题型 / 对照 H5 → H6」；配置页 84ch 分组卡片 + 380px row 控件（未保存提示、二次 Esc 确认、就地校验；本地路由地址 `LLM_BASE_URL`、模型/路由组 `LLM_MODEL`（本地 Magpie 示例 `group/claude-chain`）、API Key 掩码显示 + 单一显隐控件、单价与超时；保存原子写回仓库根 `.env` 并立即重建客户端，「测试连接」只请求 `GET /models`）。
- **非 Tern 回退**：纯文本 `--eval` / `--question "..."`；Tern 是本地桌面壳（Windows/macOS/Linux），不改变静态展示页与 `ask.py` 默认流程。详见 [`real_datasheet_qa/README.md`](real_datasheet_qa/README.md) 与 [`docs/VERIFICATION.md`](docs/VERIFICATION.md) §27。

```bash
python real_datasheet_qa/ingest.py --pdf-dir <PDF_DIR>       # 抽文本 + 分块 + BM25 索引（30 份，约 6 秒）
python real_datasheet_qa/verify_questions.py                 # 校验 120 题题库（配额/子串/去重）
python real_datasheet_qa/eval.py --dry-run                   # 离线预检，不调用 LLM
python real_datasheet_qa/baseline.py                         # 退化基线（不调用 LLM，top-1 < 30%）
python real_datasheet_qa/eval.py                             # 真实全量评测（调用本地网关 Ant 模型）
python real_datasheet_qa/web_app.py                          # 浏览器版阅读台（主界面，默认 127.0.0.1:8765）
python real_datasheet_qa/tern_app.py --eval                  # Tern 控制台纯文本回退：评测概览
python real_datasheet_qa/tern_app.py                         # 在 Tern 终端内打开交互控制台
```

### 全局命令 `datasheet-qa`（可选，Windows）

在 Tern 窗格中也可以像 `claude` 一样直接输入 `datasheet-qa` 启动控制台（在当前窗格运行）。这个命令不是仓库自带的安装项：把下面的包装脚本保存为 `datasheet-qa.cmd`，放进 PATH 中的任意目录（例如 npm 全局 bin `%APPDATA%\npm`，或自建目录并加入 PATH），并把 `<REPO>` 换成仓库绝对路径：

```bat
@echo off
setlocal
set "REPO=<REPO>"
set "PY=%REPO%\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [datasheet-qa] Missing "%PY%"
  exit /b 1
)
cd /d "%REPO%"
"%PY%" "%REPO%\real_datasheet_qa\tern_app.py" %*
endlocal
```

- 在 Tern 窗格中：`datasheet-qa` 打开交互控制台（问答 / 评测概览 / 配置）；`datasheet-qa --question "..."`、`datasheet-qa --eval` 走纯文本。
- 想把全局命令改为启动浏览器版：把包装脚本最后一行改为 `"%PY%" "%REPO%\real_datasheet_qa\web_app.py" %*`，输入 `datasheet-qa` 即启动 Web UI 并自动打开浏览器。
- 在普通终端运行：自动回退为纯文本评测概览。
- `%*` 原样透传参数；`cd /d` 只作用于子进程，不改变当前窗格所在目录。

---

## 1. 快速开始

### Windows（PowerShell）

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
# 编辑 .env，填入你的 API 配置
python scripts/check_env.py
python examples/minimal_chat.py "用一句话解释什么是 Agent"
```

如果 PowerShell 执行策略阻止激活：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
# 编辑 .env
python scripts/check_env.py
python examples/minimal_chat.py "用一句话解释什么是 Agent"
```

### 运行测试

```bash
pytest
```

测试不需要网络，也不会调用真实 API。

### 依赖锁定（可复现安装）

- `requirements-all.txt`：核心 + 五组可选依赖（dev / rag / mcp / web / ui）的合并入口；
- `requirements.lock`：由 `uv pip compile requirements-all.txt --universal --generate-hashes --python-version 3.11 -o requirements.lock` 生成（61 个包，含哈希与平台/版本标记）；CI 用 `pip install --require-hashes -r requirements.lock` 安装；
- 测试状态（2026-12-28，浏览器版主界面与提示词增强已落地）：共 624 条测试；系统 `python -m pytest -q`（Python 3.14，未装 fastapi / tern-sdk）→ **535 passed, 89 skipped**（skip 为 `tests/test_week11_service.py` 缺 fastapi 的 3 条端点用例 + `tests/test_tern_app.py` 缺 tern-sdk 的 64 条 + `tests/test_web_app.py` 缺 web 依赖的 22 条）；`.venv/Scripts/python.exe -m pytest -q`（Python 3.11，含 fastapi、uvicorn 与 tern-sdk）→ **624 passed**；本轮新增 `tests/test_web_app.py` 22 项（提示词增强解析、设置校验/掩码、五类状态、历史持久化、SSE、同源检查、静态资源、评测读取等）；`agent_runtime` 49、`support_check` 19（checker v2）、`retrieval_hybrid` 5、`retrieval_v3` 5、`retrieval_hybrid_v2` 5 项单测保持；`retrieval_v3`（多文档分支）已接入 `retriever.py`，其余未接入默认问答路径；本轮未改依赖与 `requirements.lock`。
- 更新依赖：修改 `requirements*.txt` 后重跑上面的 `uv pip compile` 命令。

---

## 2. 目录结构

```text
vertical-agent-lab/
├── README.md
├── .gitignore
├── .env.example
├── requirements.txt
├── requirements-dev.txt
├── requirements-rag.txt        # 第 5 周起按需安装
├── requirements-mcp.txt        # MCP SDK（2026-07-28 协议，>=2.4）
├── requirements-web.txt        # FastAPI / uvicorn
├── requirements-ui.txt         # Tern 交互控制台（tern-sdk==0.2.0）
├── requirements-all.txt        # 五组依赖合并入口（lock 来源）
├── requirements.lock           # uv 生成的通用锁定文件（含哈希；CI 使用）
├── pyproject.toml
├── docs/
│   ├── PLAN.md                 # 12 周检查清单
│   ├── REPORT.md               # 调研报告 v4（2026-12-12 重新取证版）
│   ├── LOG.md                  # 每周复盘
│   ├── agent-pitfalls-research.md  # Agent 常见坑与优化手法深度调研（2026-12-22）
│   ├── architecture.md         # 架构图与设计说明
│   ├── final_report.md         # 最终报告模板
│   └── literature/             # N1 文献笔记、缺口检索与预注册（H1–H6）
├── real_datasheet_qa/          # 真实数据手册问答（web_app.py + web/ 为浏览器版主界面；experiments/ 为 N1 实验产物）
├── shared/
│   ├── config.py               # 环境变量与配置
│   ├── llm.py                  # OpenAI-compatible API 封装
│   ├── trace.py                # JSONL 轨迹记录
│   └── eval.py                 # pass^k 评测骨架
├── examples/
│   └── minimal_chat.py         # 最小可运行示例
├── scripts/
│   ├── check_env.py            # 环境自检
│   └── setup.ps1               # Windows 一键安装
├── tests/
│   ├── test_eval.py
│   └── test_trace.py
├── data/raw/                   # 原始数据（默认不提交）
├── week05/index/               # 检索索引（默认不提交；根 index/ 仅为占位）
├── logs/                       # 轨迹与日志（默认不提交）
├── week01/ ... week12/         # 每周工作区
```

每个 `weekNN/README.md` 写明了该周目标、交付物和验收标准。日常开发在对应周目录里进行，公共代码放 `shared/`。

---

## 3. 环境变量

| 变量 | 必填 | 说明 |
|---|---|---|
| `LLM_BASE_URL` | 是 | OpenAI-compatible API 的 base URL，例如 `https://api.example.com/v1` |
| `LLM_API_KEY` | 是 | API key；不要提交到 Git |
| `LLM_MODEL` | 是 | 模型名 |
| `LLM_TIMEOUT_SECONDS` | 否 | 请求超时，默认 30 |
| `LLM_INPUT_PRICE_PER_1M` | 否 | 输入价格（USD / 1M tokens），用于成本统计 |
| `LLM_OUTPUT_PRICE_PER_1M` | 否 | 输出价格（USD / 1M tokens），用于成本统计 |
| `LLM_MAX_RETRIES` | 否 | 瞬时失败（429/5xx/超时/连接）重试次数，默认 0（评测保持单次可复现）；Tern 控制台默认 2、Week 11 服务默认 2 |
| `LLM_RETRY_BASE_DELAY_SECONDS` / `LLM_RETRY_MAX_DELAY_SECONDS` | 否 | 指数退避 + full jitter 的基数/上限，默认 0.5 / 8 |
| `LLM_RETRY_DEADLINE_SECONDS` | 否 | 单次 chat 的总重试时间预算，默认 20；≤0 关闭 |
| `WEEK11_API_KEY` | 否 | Week 11 服务鉴权密钥（设置后 `/run`、`/trace`、`/metrics` 需 `X-API-Key` 或 Bearer） |
| `WEEK11_RATE_LIMIT_PER_MINUTE` / `WEEK11_MAX_BODY_BYTES` / `WEEK11_REQUEST_TIMEOUT_SECONDS` | 否 | 服务保护：每客户端每分钟限流（默认 60，0 关闭）、请求体上限（默认 16384 B）、`/run` 软超时（默认 45 s，0 关闭） |
| `WEEK11_TRACE_REDACT` / `WEEK11_TRACE_MAX_RECORDS` / `WEEK11_LLM_MAX_RETRIES` | 否 | trace 脱敏（默认开）、保留条数（默认 200）、服务内 LLM 重试次数（默认 2） |

> `shared/llm.py` 假设服务端兼容 OpenAI 的 `/chat/completions` 接口。如果你用的是其他协议，只需要改 `shared/llm.py` 里的请求部分，其他代码不用动。

---

## 4. 每周工作流

1. 打开 `docs/PLAN.md`，只看当周部分。
2. 在 `weekNN/` 下写代码、测试、评测。
3. 每周日更新 `docs/LOG.md`：
   - 本周完成什么
   - 指标/基线/本次结果
   - 卡在哪里
   - 下周只改哪一件事
4. 提交时只提交代码、测试、文档和可公开的评测集；不要提交 `.env`、原始数据、索引和日志。

---

## 5. 这个模板已经给了什么

- 能跑通的 API 封装、超时与错误处理骨架
- JSONL 轨迹记录与读取
- pass^k 评测骨架与单元测试
- Week 1 参考实现：`week01/chat.py`（单轮/多轮、错误映射、调用日志）
- Week 2 参考实现：`week02/structured.py`（结构化输出、JSON 校验、CSV 成本日志）
- Week 3 参考实现：`week03/agent.py`（ReAct 工具循环、沙箱文件搜索、JSONL 轨迹）
- Week 4 参考实现：`week04/eval.py`（20 条任务、pass^k、失败分类、Markdown 报告、baseline 对比）
- Week 5 参考实现：`week05/rag.py`（PDF/文本解析、分块、BM25 + 哈希向量混合检索、引用、20 条检索评测）
- Week 6 参考实现：`week06/ask.py`（检索问答、引用 quote 校验、拒答）+ `week06/eval_qa.py`（50 题评测）
- Week 7 参考实现：`week07/diagnose.py`（串口日志诊断状态机、证据 ID、HITL）+ `week07/eval_diagnose.py`（24 条用例 top-1/top-3/KB 命中率/拒答）+ `week07/baseline_diagnose.py`（退化基线）
- Week 8 参考实现：`week08/experiment.py`（pass^3、baseline vs improved、失败分类、before/after 报告）
- Week 9 参考实现：`week09/guardrails.py`（白名单、校验、速率限制、审计脱敏、dry-run、幂等键、不可信输出标记）+ `week09/mcp_server/server.py`（MCP 工具）+ `tools_snapshot.json`（工具描述哈希钉住）
- Week 10 参考实现：`week10/pipeline.py`（MCP 集成、缓存、模型路由、预算/重试/步数上限）+ `week10/experiment.py`（消融与 before/after）
- Week 11 参考实现：`week11/app.py`（FastAPI `/health` `/run` `/trace` `/metrics`；可选 API key、限流、体上限、软超时、`X-Request-ID`）+ `week11/service.py` + Dockerfile/compose + `metrics_report.py`
- Week 12 参考实现：`week12/eval_summary.py`（评测汇总）+ `week12/worst_case_drill.py`（六类最坏情况演练，含间接注入与重复写）+ `week12/final_report.md`
- 每周工作区与验收标准
- Windows 环境自检与安装脚本

### 离线预检（不花钱、不联网）

在花 API 费用跑真实评测之前，先用预检验证数据与设计本身是否自洽：

| 周 | 命令 | 检查项 | 验证什么 |
|---|---|---|---|
| 6 | `python week06/preflight.py` | 50 题覆盖 | 30 可答 / 10 多跳 / 10 不可答，标注完整 |
| 7 | `python week07/preflight.py` | 122 项 | 日志行数、帧长度/校验和、标注与关键词一致、**关键词泄漏**、KB 可检索、状态机边界 |
| 8 | `python week08/preflight.py` | 6 项 | 单变量消融、prompt 是超集、pass^k 数学、9 类失败分类、三份报告 |
| 10 | `python week10/preflight.py` | 12 项 | 五段单步消融（baseline→cache→+route→+context→+budget/retry）、缓存冷/热命中、路由、预算/重试、指标（均值/中位数/CI）与差值符号 |
| 11 | `python week11/preflight.py` | 9 项 | 指标口径、trace 往返、成功/拒答/异常路径、降级启动、部署文件 |
| 12 | `python week12/preflight.py` | 8 项 | pending 不伪造、演练覆盖、报告章节、清单路径、仓库卫生 |

每个脚本都会写一份 `preflight.md`，并在末尾注明「这能证明什么 / 不能证明什么」。
当前本机结果：**Week 6/7/8/10/11/12 全部 0 失败**。

### Week 6 真实评测（已跑）

2026-12-12，本地 magpie 网关 `group/claude-chain`，Week 5 的 3 份样例文档（11 个 chunk），50 题：

| 指标 | top-k=5 | top-k=10 |
|---|---|---|
| 总体准确率 | 86.0% | 98.0% |
| 可答题准确率 | 82.5% | 97.5% |
| 拒答准确率 | 100.0% | 100.0% |
| 引用有效率 | 82.5% | 97.5% |
| P95 延迟 | 4915 ms | 3621 ms |

失败根因与结论见 `week06/README.md`。一句话：**6 个确定性失败全部来自 chunk 级检索召回不足**（文档进了 top-5，含答案的段落没进），
调大 `top_k` 后全部修复；另有 2 题属于模型采样噪声，同题重放会出现 PASS/FAIL 翻转。

### Week 7 真实评测（评测集已重做，分数现在有区分度）

**第一版评测集有缺陷**：20 条用例里 19 条的日志逐字包含期望关键词，不调用模型、把日志原样当结论就能拿 **95%** 的 top-1。
那一版的 100% 只证明流水线跑通，不证明诊断能力。

**v2 评测集（2026-12-12 重做）**：24 条用例（20 条可诊断 + 4 条证据不足），六条设计规则：

1. 期望关键词不得出现在日志或 symptom 里（`preflight.py` 自动检查）
2. 结论必须报出支撑它的 `kb_id`，不报算错
3. 日志只给现象，机制词只能来自知识库
4. 每例配一个干扰 KB，用于分析误判方向
5. 4 条「证据不足」用例，正确行为是拒答
6. 允许同义机制词与等价 KB

| 检查 | 结果 |
|---|---|
| 退化基线：复印日志 top-1 | **0.0%**（第一版是 95.0%） |
| 退化基线：关键词 oracle | 100%（上界校验通过） |
| 真实评测 top-1（3 次） | 100% / 95.8% / 100% |
| **pass^3（每次都过）** | **95.8%（23/24）** |
| KB 命中率 | 100% / 95% / 100% |
| 拒答准确率 / 过度拒答 | 100% / 0 |

唯一的抖动用例是 `case17`，run2 返回的是 `error`（LLM 调用层失败），单独重跑 3 次全部正常——
**这是基础设施抖动，不是诊断错误**。

**仍然没证明的**：n=24 太小（95% 置信区间约 78%–99%），且日志是合成的。这个数字只能做版本间对比，不能对外承诺。

详见 `week07/README.md`、`week07/pass_k.md`、`week07/baseline_report.md`。

### Week 8 真实消融（已跑，两轮）

2026-12-12，本地 magpie 网关 `group/claude-chain`，同一套 24 条用例 × 3 次 × 2 配置 = 144 次运行/轮。
两个配置只差 system prompt：主集两轮用的 improved prompt 是当时的「conclude 前交叉验证两条独立证据」；
难例集 round 4 起改为只保留「说不清就拒答」，当前 `week08/experiment.py` 的 `CONFIGS` 是后者，
因此主集数字不能用当前代码原样复现（历史产物保留在 `week08/eval_runs/`）。

| 指标 | baseline（run1 / run2） | improved（run1 / run2） |
|---|---|---|
| 原始 top-3 | 95.8% / 98.6% | 98.6% / 98.6% |
| 有效 top-3（剔除 LLM 调用失败） | 98.6% / 98.6% | 100% / 100% |
| 平均步数 | 3.49 / 3.64 | 4.07 / 4.06 |

一句话：**唯一稳定的差异是成本**——improved 每次多 0.4–0.6 步（约 +14%）；准确率差异是
有效样本 2 次失败 vs 0 次（Fisher 精确检验 p ≈ 0.50），不构成改进证据。
原始指标的方向会在两轮之间翻转，只看一轮会得出相反结论。详见 `week08/README.md`。

**难例集（20 条，另建，不改 Week 7 的冻结集）**：v1 上 baseline 有效 top-3 从 98.6% 降到 **75.0–80.0%**，
pass^3 从 95.8% 降到 **55–70%**，评测集重新有区分度。prompt 消融的失败结构一路在移动：
round 1「交叉验证」−4.6（p ≈ 0.66）；round 2「契约自检」拒答 4→0，换来过度拒答 0→7；
round 3 契约写进结构后拒答 6→0，但可诊断失败 6→14；round 4–7 只保留「说不清就拒答」，
单轮点估计 +11.7 / −3.3 / +10.0 / **+15.0**（p = 0.148 / 0.83 / 0.254 / 0.053）。
三轮合并（n=180/臂）：整体 +7.8（p = 0.0795），拒答子组 16/54 → 2/54（p = 0.0005），
可诊断子组 25 vs 25 持平。**但 p=0.0005 是伪重复**：同一 case 跑 9 次，ICC≈0.31–0.41；
按 case 层，总体 13/20 vs 9/20（p=0.344）、拒答 4/6 vs 2/6（p=0.567），都不显著。
round 8 修好 `hard05`/`hard10` 夹具、放宽判分词后，两臂均 **90.0%（54/60，p=1.0）**，
+15.0 未复现——baseline 从 75.0% 升到 90.0%，说明此前差距主要是夹具/判分伪影。
`hard18` 从 0/3 稳定到 3/3（定向验证 18/18）。详见 `week08/README.md` 与
`week08/hard/audit/statistics_audit.md`。

## 文章与工具

- 文章：[`docs/articles/statistics-audit.md`](docs/articles/statistics-audit.md) —— Week 8 同一批 20 条难例多轮迭代的统计审计：伪重复（ICC / 设计效应 / 有效样本量）、自查出的 2 处硬数字错误、多重比较与研究者自由度，以及“增加独立用例而不是重复次数”的结论。
- 工具：[`tools/stats_audit.py`](tools/stats_audit.py) —— 仅标准库、离线、无副作用的统计审计脚本：每臂成功率、Fisher 精确检验、case 层配对表与 McNemar 精确 p、ICC / 设计效应 / 有效样本量、基于观测效应的功效与所需样本量。

```bash
python tools/stats_audit.py week08/hard/archive/round11_kb107_clock/trials.csv
python tools/stats_audit.py week08/hard/archive/round4_refusal_only/trials.csv week08/hard/archive/round5_replication/trials.csv week08/hard/archive/round7_final_cases/trials.csv
```

## 6. 项目产出（运行后）

```text
week05/retrieval_eval.md      # 检索评测
week06/qa_eval_report.md      # 50 题 QA 评测（需 API key）
week07/diagnosis_eval.md      # 24 例诊断评测（需 API key）
week07/pass_k.md              # 重复运行一致性（pass^k）
week07/baseline_report.md     # 退化基线（不花钱）
week08/eval_report.md         # pass^3 与 before/after（需 API key）
week08/before_after.csv       # 逐用例 before/after
week08/failure_analysis.md    # 失败分析一页纸
week08/eval_runs/             # 两轮原始运行日志与报告
week08/hard/                  # 20 条难例集的消融报告与日志
week09/security_tests.md      # 19 项安全测试
week09/audit.log              # 审计日志
week10/integration.md         # 成本/延迟消融（需 API key）
week11/metrics_report.md      # 服务指标报告
week12/eval_summary.md        # 评测总表
week12/worst_case_drill.md    # 最坏情况演练
week12/final_report.md        # 最终报告
```

## 7. 这个模板没有替你完成的事

- **真实运行**：Week 6/7/8 与 Week 10 已用本地网关真实跑过（Week 10 用 Magpie 的蚂蚁数科两模型与真实单价，见 `week10/integration.md`）；模板不预填假数据。
- **真实数据**：样例 Datasheet 与日志是合成的；换成你的文档/日志后需要重新标注评测集。
- **Docker 实测范围**：已在 Docker Desktop 上验证 compose 构建、`/health`、`/run`、`/trace`、`/metrics` 与镜像 tag 回滚（`docs/VERIFICATION.md` §8）；未做公网/集群部署。
- **真实设备**：`device_command` 只模拟，不控硬件；接真实设备必须另加急停/联锁。
- **鉴权与公网部署**：Week 11 服务已有可选 API key、每客户端限流、请求体上限、软超时与 trace 脱敏/保留期；TLS 需由反向代理终止，未做多租户隔离，仍不能直接公网裸露部署。
- **明确不做 / 暂缓**：多 Agent 编排、长期记忆、GraphRAG/向量数据库、框架迁移、微调/RL、流式接口（理由与依据见 `docs/agent-pitfalls-research.md` §5 与 `week12/final_report.md` §8.1）；已覆盖/部分覆盖/缺口的逐项矩阵见 `docs/agent-pitfalls-research.md`。

这些正是学习目标。`examples/minimal_chat.py`、`week01/chat.py`、`week02/structured.py`、`week03/agent.py`、`week04/eval.py`、`week05/rag.py`、`week06/ask.py`、`week07/diagnose.py`、`week08/experiment.py`、`week09/guardrails.py`、`week10/pipeline.py`、`week11/app.py` 和 `week12/eval_summary.py` 都只是参考，不要直接当成作业提交。

---

## 7. 安全与合规

- 永远不要把 `.env`、API key、客户数据提交到 Git。
- 处理 Datasheet/协议文档时注意版权，默认只提交你自己写的解析结果或小型公开样本。
- 涉及真实设备时：先只读、再 dry-run、最后才允许写操作；必须有急停/人工确认。
- 对外发布 Demo 前，清理日志中的隐私数据和密钥。

---

## 8. 下一步

- 读 `docs/PLAN.md` 的 Week 0。
- 填好 `.env`，跑通 `python scripts/check_env.py`。
- 在 `docs/LOG.md` 写下你的选题和目标用户。
- 开始 Week 1。

---

## 9. 许可（License）

- 代码与文档采用 [MIT License](LICENSE)。
- 维护者：`zkw90274-dot`。仓库中的现有产物由 AI 协作生成与整理（如实记录见 `docs/LOG.md`）；样例 Datasheet / 日志为合成数据，仅用于教学与评测演示。
