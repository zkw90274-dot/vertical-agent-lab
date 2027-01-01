# 芯典桌面版（Rust + GPUI）替换计划

> 日期：2026-12-31。目标：用 Rust + GPUI（GPUI Kit）原生桌面应用**完全替换现有 Web 前端**，保留 Python 本地问答引擎与全部既有能力；最后用自动化测试与驱动脚本自测确认。

## 1. 可行性与环境核查

| 项 | 结论 |
|---|---|
| Rust 工具链 | `rustc 1.101.0` / `cargo 1.101.0`，`stable-x86_64-pc-windows-msvc`；VS Build Tools 位于 `D:\Path\msvc\BuildTools`，Windows SDK `10.0.26100.0` 已安装 |
| GPUI | Apache-2.0，当前 crates.io 版本 `gpui 0.3.0`；README 声明原生支持 macOS / Windows / Linux / FreeBSD；pre-1.0，API 可能破坏性变化，必须锁定精确版本与 `Cargo.lock` |
| GPUI Kit | `gpui-kit 1.2.0`（Apache-2.0），封装 `gpui-base` + `gpui-component`，含 75+ 组件（Input/Textarea/Sidebar/Tabs/Sheet/Dialog/Notification/Icon/Table/Chart/Theme 等）、AccessKit 无障碍、UI 集成测试与 Windows 可用的进程内 `driver`（stdin 或命名管道；支持 find/click/type/key/screenshot/record/resize/appearance） |
| 冒烟实测 | 在仓库外临时 crate 依赖 `gpui-kit = "=1.2.0"`，`cargo build --features driver` 成功（首次约 2 分钟）；真实窗口启动、中文正常渲染（`芯典 · 数据手册阅读台`/`开始提问`）、driver `find role:button` 与 `screenshot` 均成功（Windows，无报错） |
| 参考源码 | 只读浅克隆在仓库外 `ref/gpui-kit`；规范文档位于其 `skills/gpui-kit/SKILL.md`、`skills/gpui-kit-design-guides/SKILL.md`、`examples/ai_recipes/README.md`、`website/docs/driver.md` |
| 已知风险 | GPUI pre-1.0 迭代快（需要按源码/文档实际 API 编码，并定期复查编译）；GPUI Kit 默认主题与现有暖纸风格不同（需自定义主题 token）；Windows 中文输入法与字体、SSE 流式读、子进程生命周期需实测；`driver` 命令集仍可能变化（随依赖版本锁定） |

## 2. 架构决策

```text
xindian-desktop（Rust + GPUI，唯一用户界面）
   │  HTTP / SSE  http://127.0.0.1:<port>/api/*
   ▼
Python 本地引擎进程（现有 real_datasheet_qa/web_app.py，改为仅提供 JSON/SSE API）
   └─ 检索 / LLM / 引用校验 / 历史 / 设置 / trace / 知识库检查 / 评测读取（保持不动）
```

- **Rust 负责全部界面与交互**：三视图（问答 / 评测 / 设置）、侧栏与最近问答、流式加载与取消、引用卡片与证据侧栏、提示词增强、过程折叠、明暗主题、焦点/键盘/无障碍。
- **Python 保留为本地 sidecar 引擎**：N1 检索、LLM 调用、引用子串校验、评测口径、历史与 `.env` 设置写入已稳定且被现有测试覆盖，不在本次重写；`/api/*` 契约保持不变。
- **彻底移除 Web 前端**：删除 `real_datasheet_qa/web/index.html`、`styles.css`、`app.js`，移除 Python 的 `/` 与 `/static` 路由（图标资源迁入 Rust crate），不再提供任何浏览器页面。
- **启动方式**：Rust 应用启动时探测本机 API；若未运行则用 `.venv` Python 以隐藏窗口方式启动 `web_app.py --no-browser`，等待就绪后连接；仅关闭自己启动的子进程。保留桌面快捷方式入口（更新为启动 Rust 可执行文件）。
- **通信**：`reqwest` 阻塞客户端运行在后台线程（`no_proxy`、禁用系统代理），通过 channel 把事件送回 GPUI 主线程；SSE 采用流式按行解析并带单元测试。默认端口 8765，可用 `XINDIAN_API_PORT` 覆盖；`XINDIAN_API_URL` 可连接已有服务。
- **不引入**：npm/JS、WebView、Tauri、Electron、服务端渲染；不重写检索/LLM 到 Rust。

### 目录规划

```text
Cargo.toml                     # workspace（members = ["desktop"]）
desktop/
  Cargo.toml                   # gpui-kit = "=1.2.0", serde, serde_json, reqwest(blocking/json/rustls-tls)
  Cargo.lock                   # 锁定依赖
  src/
    main.rs                    # 入口：gpui_kit::application/init/open_window
    app.rs                     # 根视图、状态与事件循环、视图切换
    api/
      backend.rs               # 探测/启动/复用/关闭 Python sidecar
      client.rs                # /api/* 客户端（meta/history/ask SSE/enhance/eval/settings/page）
      models.rs                # serde 数据模型（与 JSON 契约对齐）
      sse.rs                   # SSE 行解析器（单元测试）
    state/
      preferences.rs           # 主题/草稿等本地偏好（用户目录，不入仓库）
    ui/
      theme.rs                 # 暖纸明暗主题（色调映射自 styles.css）
      shell.rs                 # 侧栏、顶栏、主区、status footer
      history.rs               # 搜索/重命名/置顶/删除/清空
      ask.rs                   # 欢迎页/示例/输入框/线程/取消
      answer.rs                # 五态回答卡/引用/过程折叠/错误
      rail.rs                  # 证据侧栏（页内定位高亮/诊断/raw_answer）
      enhance.rs               # 提示词增强预览/采用/撤销
      eval.rs                  # 指标卡/对比表/分题型/历史表
      settings.rs              # 分组表单/未保存保护/测试连接/知识库快照与检查
  assets/                      # icon.ico 等（由 real_datasheet_qa/web 迁入）
  tests/                       # API/SSE 单测与 UI 集成测试（必要时）
```

### 依赖与版本策略

- `gpui-kit = "=1.2.0"`（精确锁定）、`serde`/`serde_json`、`reqwest`（`blocking`, `json`, `rustls-tls`，不启用默认 OpenSSL 特性）。不额外引入不必要的 UI/状态库（KISS）。
- 提交 `Cargo.lock`；忽略 `target/`。
- 所有 GPUI/GPUI Kit API 以 `ref/gpui-kit` 源码与 `gpui-kit.com` 文档为准，不凭训练记忆臆造。

## 3. 功能对齐清单（验收口径）

### 外壳与主题
- [ ] 主窗口标题「芯典 · 数据手册阅读台」，默认约 1280×820、最小 1024×680；中文正常显示。
- [ ] 左侧栏：品牌、新对话（Ctrl/⌘+K）、问答/评测/设置导航、最近问答搜索框与列表、清空全部、底部状态（模型/索引/配置）与「本地运行，仅监听本机地址」。
- [ ] 暖纸浅色 + 深色主题，默认跟随系统，可手动切换并持久化；正文/衬线标题/terracotta accent 风格与现有 `styles.css` 对齐。
- [ ] 键盘：Enter 发送、Shift+Enter 换行、Ctrl/⌘+E 增强、Esc 关闭预览/侧栏、Ctrl/⌘+K 新对话。

### 问答
- [ ] 欢迎页 +四类示例（单跳/多跳/表格时序/不可答），点击示例直接提问。
- [ ] 输入框草稿本地持久化；发送/新对话清空；空输入禁用发送。
- [ ] 真实 SSE 阶段（retrieve → generate → verify）与耗时显示、停止按钮调用 `/api/ask/{turn_id}/cancel`；取消显示取消卡且不写入历史；错误显示友好提示。
- [ ] 五种结果状态（已回答 / 无命中 / 证据不足 / 引用未通过校验 / 解析失败）独立呈现。
- [ ] 回答正文、内联 `[S1]` 锚点、引用卡片（S 徽章/文档·页/引文）、被拒引用、缺失项。
- [ ] 过程折叠：检索命中/通过与被拒引用/耗时（总/检索/生成）/Tokens/成本/raw_answer。
- [ ] 证据侧栏：点击引用/正文锚点打开，调用 `/api/page` 展示原文片段与 `<mark>` 高亮；运行诊断含模型、耗时、Tokens、成本、命中、引用与 raw_answer；Esc/关闭按钮关闭并还原焦点。
- [ ] 历史答案重开不重新调模型；打开历史项视图与来源标识。

### 提示词增强
- [ ] 按钮与快捷键打开；请求 `/api/enhance`；预览可编辑；「采用」「重新增强」「放弃」「撤销采用」；notes 展示；失败友好提示。

### 最近问答
- [ ] 列表来自 `/api/history`，置顶优先，支持按标题/问题过滤。
- [ ] 重命名（输入框 Enter 保存 / Esc 取消 / 失焦保存，空白恢复原问题，前端截断 80 字）、置顶/取消置顶、单条删除、清空全部（`PATCH/DELETE /api/history`）。
- [ ] 请求失败 toast/通知，不破坏既有列表。

### 评测
- [ ] 读取 `/api/eval`：关键指标卡、较基线变化、实验对比表（H1–H6）、分题型条形图、历史运行表；缺失数据容错显示。

### 设置与知识库
- [ ] 分组「模型连接 / 计费与超时」；字段回填、Key 只显示「已配置/留空保持不变」不回显。
- [ ] 就地校验、未保存修改提示、还原为已保存、保存（`PUT /api/settings`）、离开页面前确认。
- [ ] 「测试连接」调用 `/api/settings/test` 并展示成功/失败信息；切换网关 origin 且 Key 留空时展示后端返回的错误。
- [ ] 只读知识库快照（文档/页数/分块/构建时间/缺失 PDF）与一致性检查结果（通过/告警项/命令提示）；网页不再提供上传/重建。
- [ ] 明暗主题切换入口。

### 后端与工程
- [ ] 移除 `real_datasheet_qa/web/index.html`、`styles.css`、`app.js` 与 `/`、`/static` 路由；`tests/test_web_app.py` 同步更新（静态资源测试改为断言 Web UI 已移除，其余 API 测试保持通过）。
- [ ] Rust `cargo test` 覆盖 SSE 解析、API 模型、偏好/状态逻辑、后端探测/启动参数；可选 GPUI Kit 集成测试。
- [ ] Rust driver 端到端脚本可驱动真实窗口（三视图、示例提问/mock SSE、历史操作、设置保存/校验、主题切换、引用侧栏）并产出截图。
- [ ] 启动脚本与桌面快捷方式改为启动 Rust 应用；不再自动打开浏览器。
- [ ] `docs/`、`README.md`、模块 README、`docs/ARCHITECTURE`/`TODO`/`VERIFICATION`/`LOG` 更新；新截图替换旧 Web 展示图。

## 4. 工作步骤与 Claude 会话编排

> 约束（所有会话）：只读参考 `ref/gpui-kit` 的规范与源码；不读写 `.env` 内容、不打印密钥；不做 git 写操作；不启动嵌套会话；不破坏现有 Python API 语义；代码注释/界面文案保持中文；每个会话结束汇报改动文件、验证命令与结果。

### Phase 0：计划与基线（本文件，已完成）
- 核查工具链、GPUI/GPUI Kit 能力、driver 冒烟、现有 API/前端功能清单。
- 产出本计划文档。

### Phase 1：基础骨架（Claude 会话 A，串行先行）
交付：
1. 根 `Cargo.toml` workspace + `desktop/` crate，锁定 `gpui-kit = "=1.2.0"`，`Cargo.lock`，`.gitignore` 增加 `target/`。
2. `api/models.rs`、`api/sse.rs`、`api/client.rs`、`api/backend.rs`：与现有 `/api/*` 对齐；`SSE` 解析单测；后台线程 + channel；探测/启动 Python sidecar（隐藏窗口、等待就绪、退出清理）。
3. `ui/theme.rs`（暖纸明暗 token 与 GPUI Kit Theme 设置）、`main.rs`/`app.rs`/`ui/shell.rs` 骨架：打开真实窗口，左栏 + 主区 + 设置/评测/问答空态，中文标题，driver 可 find/screenshot。
4. `cargo check`/`cargo test` 通过；临时 driver 脚本打开窗口并截图确认。
验收：`cargo run --manifest-path desktop/Cargo.toml`（或 workspace）可启动窗口并连接/启动 backend；无 Python 改动。

### Phase 2：并行功能会话（B / C / D 并行，文件边界隔离）
- **会话 B（Ask / Enhance / Rail）**：实现 `ui/ask.rs`、`ui/answer.rs`、`ui/rail.rs`、`ui/enhance.rs` 与相关状态；SSE 流式、取消、五态、引用/侧栏、过程折叠、草稿；只改自己的 ui 模块与必要共享接口（通过会话 A 预留的 AppState 事件/Message 扩展，需先读骨架）。
- **会话 C（History / Eval / Settings）**：实现 `ui/history.rs`、`ui/eval.rs`、`ui/settings.rs` 与对应状态/事件；搜索/重命名/置顶/删除/清空、评测图表/表格、设置表单与未保存保护、测试连接、知识库快照/检查、主题切换；只改自己的 ui 模块。
- **会话 D（后端去 Web 化 + 启动/打包）**：移除 Python 静态文件与 `/`、`/static`；迁移图标到 `desktop/assets/`；更新 `tests/test_web_app.py`；实现 `scripts/launch_desktop.py`（构建或启动 exe、不打开浏览器）并保留/更新 `scripts/launch_web.py` 兼容或替换桌面快捷方式目标；不改 Rust ui 模块。
- 注：若并行产生接口不一致，由会话 A 预留的 `AppState`/事件枚举作为唯一接口；会话 B/C 不得改 `app.rs` 外壳结构（可提出补丁说明，由集成阶段合入）。

### Phase 3：集成与体验打磨（会话 E + 我）
- 合并 B/C/D，修复编译/布局/焦点/滚动/输入法/中文换行/暗色主题问题；补齐缺失交互；用 driver 脚本走通全部验收项并截图。
- 更新 `scripts/launch_desktop.py` 与桌面快捷方式「芯典 阅读台」指向 Rust 可执行文件（保留图标）；验证从快捷方式启动。

### Phase 4：自测验收（我执行）
1. `cargo fmt --check`、`cargo test`、`cargo check`、Python 全量 pytest（.venv 与系统 Python）、`verify_docs_consistency.py`、`git diff --check`。
2. 启动真实 backend + Rust app（driver 模式），运行端到端脚本：
   - 窗口/三视图/主题切换/设置页 KB 检查；
   - 历史搜索/重命名/置顶/删除（测试后恢复原有 1 条历史，保持 `index/recent_qa/history.json` 原状）；
   - Ask 流式（可用离线 mock SSE 或真实网关最小验证）+ 取消 + 引用侧栏 + 增强；
   - 截图检查视觉（浅色/深色、长文本、窄窗口）。
3. 确认 `/`、`/static/*` 已不再提供 Web UI；旧 Web 文件已删除；`git status` 无 `.env`/PDF/索引/临时产物；清理测试进程与临时数据。
4. 文档同步（README/architecture/模块 README/TODO/VERIFICATION/LOG）；如发现缺陷先修复再复测。

## 5. 已知风险与应对

| 风险 | 应对 |
|---|---|
| GPUI/GPUI Kit pre-1.0 API 变动或文档与源码不符 | 精确版本 + `Cargo.lock`；以 `ref/gpui-kit` 源码与 `cargo doc`/示例为准；每阶段先 `cargo check` |
| 暖纸视觉与 GPUI Kit 默认主题差距 | 自定义 `Theme::update`/主题 JSON，逐项对齐 `styles.css` token；用 driver 截图对照 |
| Windows 中文输入/IME、字体回退 | 选用系统中文 UI 字体并实测 `type`/输入框；必要时调整 `font_family` |
| 子进程泄漏/重复启动 | 复用已有健康服务；仅清理自己启动的子进程；退出时等待并终止；端口/进程可测 |
| SSE 取消与并发 | 严格解析 `turn_id`/`seq`，收到 terminal 事件停止；断开/停止调用 cancel 接口；后台线程不阻塞 UI |
| 历史/设置测试污染真实数据 | driver 测试前备份/还原 `index/recent_qa/history.json`，使用临时 `XINDIAN_API_URL` 或 mock backend 做写操作 |
| 没有 Web 回退后调试困难 | driver + screenshot + Rust/Python 双侧日志；保留 API 层测试；不删除 Python 服务能力 |

## 6. 执行记录（2027-01-01，已完成）

- Phase 0–4 全部完成，验收见 `docs/VERIFICATION.md` §35。
- 交付：Rust 桌面端 `desktop/`（GPUI Kit 1.2.0 锁定，129 项单测通过，release/debug 可执行文件）；Python 引擎仅保留 `/api/*`（614 项测试通过）；旧 Web 前端文件与截图删除；`scripts/launch_desktop.py` 与 `desktop/assets/` 图标；`docs/showcase/desktop/` 截图。
- 与计划的偏差/说明：
  - 输入框（Textarea）在 GPUI Kit driver 中未暴露可查询 id，端到端脚本用坐标点击输入区后键入；功能本身经 Enter 提交、草稿持久化与重启恢复验证。
  - 历史打开/设置保存等回调改为「无窗口延迟更新输入框」，因为同步事件回调内 `App::with_window` 对非 root 视图返回 `None`；不改变用户可见行为。
  - 桌面快捷方式更新为 `target/release/xindian-desktop.exe`；`scripts/launch_web.py` 保留为兼容壳。
- 独立 Windows 11 单文件 exe 已完成：`scripts/package_windows.py` + `desktop` feature `portable`（内嵌精简 Python 3.11、引擎与只读索引，解压到 `%LOCALAPPDATA%\Xindian\engine`），本机验收见 `docs/VERIFICATION.md` §36。
- 尚未做：代码签名、安装包/自动更新、CI 中加入 `cargo test` 与 release 构建、像素级视觉回归、真实 IME 人工测试。
