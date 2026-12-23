# P1：薄 AgentRunner + 只读本地工具契约（附 P2 运行时韧性）

> 日期：2026-12-24
> 产物：`real_datasheet_qa/agent_runtime.py`、`tests/test_agent_runtime.py`
> 性质：**新增模块与离线单测，不改变默认问答路径**（未改 `ask.py` / `retriever.py` / `tern_app.py` 的既有行为；未接入 Tern、CLI 或 FastAPI 服务）。
> 验证范围：全部为无 LLM、无 PDF、无网络的确定性测试；**未做真实模型端到端运行**。

---

## 1. 目标与边界

N1 当前是固定单轮：`BM25 + 型号实体路由 → 一次 LLM → 引用子串校验 → 拒答`，没有工具循环、预算和熔断。本实验按 `docs/agent-pitfalls-research.md` 的 P1/P2 缺口，提供一个**可叠加的运行时骨架**：

- 有界工具循环：步数、工具调用数、token、估算成本、墙钟全部设硬上限；超限终止并安全降级。
- 工具契约：4 个本地确定性只读工具，统一结构化证据格式，检索文本按不可信数据处理。
- 运行时韧性：简单熔断器（closed / open / half-open）、有界并发隔舱（bulkhead）、运行时级重试逐次经熔断器。
- 可观测性：逐事件 trace（内存、可选 JSONL、可注入回调），脱敏且不记录密钥。

**不改默认路径**：`AgentRunner` 只在被显式调用时生效；默认问答仍是 `ask.answer_question`（单轮、引用校验、拒答）。`shared.llm` 默认重试策略保持不变（评测默认 0 次）。

---

## 2. 设计

### 2.1 模块结构（`real_datasheet_qa/agent_runtime.py`）

| 组件 | 职责 | 关键点 |
|---|---|---|
| `BudgetLimits` | 单次运行的硬预算 | 默认 `max_steps=4`、`max_tool_calls=6`、`max_tokens=8000`、`max_cost_usd=0.05`、`max_wall_s=30`；构造时校验非法值 |
| `ToolRegistry` / `ToolSpec` | 只读工具注册表 | 名称/描述/参数 schema/处理器；**非 `read_only=True` 工具在注册期直接抛 `ReadOnlyViolation`**；重复名/非法名/空描述拒绝 |
| `validate_arguments` | JSON Schema 子集校验 | `type/required/additionalProperties=false/minimum/maximum/minLength/maxLength/enum/minItems/maxItems/items`；不引入新依赖 |
| `ToolContext` / `ToolResult` | 运行期证据账本与工具返回 | 结果含 `ok/evidence/data/error/truncated`；`to_model_content()` 用 `week09.guardrails.wrap_untrusted` 包装 |
| 4 个工具 | 见 §3 | 全部本地、确定性、只读、无 LLM 调用、无文件写入 |
| `CircuitBreaker` | 上游熔断 | closed/open/half-open；连续上游失败达阈值打开；冷却后半开只放行一个探测；探测成功闭合、失败重新打开并重置冷却；线程安全，可选状态变更回调 |
| `Bulkhead` | 隔舱 | 非阻塞信号量，满时快速失败 `BulkheadFullError`；默认每个 runner 一个 `max_concurrent=1` 的隔舱，可传入共享隔舱约束并发 |
| `AgentRunner` | 薄循环编排 | 注入 `chat_fn` 或 `llm_client`；预算检查、工具调度、熔断/隔舱包装、trace、降级 |
| `AgentResult` | 结构化结果 | `status`（`ok`/`degraded`/`error`）、`answer`、`stop_reason`、步数/调用数/token/成本/耗时、`evidence`、`error`、`fallback`、`trace_events`、`tool_snapshot_sha256` |

### 2.2 有界循环与预算检查顺序

每次 `run(question)`：

1. 校验问题：非空字符串、`<= 4000` 字符。
2. `run_start` trace；若配置了 `expected_tool_snapshot` 且与当前注册表快照不一致，直接以 `tool_snapshot_mismatch` 停止（不调用 LLM）。
3. 循环每一轮：
   - **调用 LLM 前**检查墙钟、token、成本、步数；
   - `steps += 1` 后调用 LLM（经 bulkhead → breaker → 可选运行时重试）；
   - 累加 usage 后**立即检查** token / 成本 / 墙钟；
   - 无 `tool_calls` → 正常返回 `status="ok"`、`stop_reason="final"`；
   - 若已是最后一步且模型仍请求工具 → 直接以 `max_steps` 终止，**不执行**这些工具（它们只会浪费预算）；
   - 逐个工具调用前检查工具调用预算与墙钟，超限立即停止；
   - 工具异常/参数错误/未知工具不抛出，转为结构化错误观察返回给模型（循环仍受其他预算约束）。

成本口径：直接累加 `LLMResult.cost_usd`（由 `shared.llm` 按模型单价估算），不在运行时重复计价。

### 2.3 降级矩阵

| 终止原因 `stop_reason` | 默认行为 |
|---|---|
| `max_steps` / `max_tool_calls` / `max_tokens` / `max_cost_usd` / `max_wall_s` | 若提供了 `llm_client` 且 `enable_ask_fallback=True` 且熔断器为 closed：调用现有单轮 `ask.answer_question(question, retriever, llm_client)`；结果 `status="degraded"`，保留 fallback 字典与 `error` |
| `circuit_open` / `llm_error` / `bulkhead_full` / 预算耗尽但熔断器非 closed | **不**把默认单轮回退打进已打开的上游（降级事件标记 `skipped_breaker_open` 或 `skipped_non_limit`），返回结构化错误 |
| 显式传入 `fallback_fn` | 任何终止原因都可调用自定义安全兜底（例如缓存答案或静态拒答） |
| 无可用回退，或回退本身抛错/返回非字典 | `status="error"`、`answer=""`、`error={"code","message"}`（回退失败为 `FALLBACK_FAILED`） |
| 循环内部未预期异常 | 外层兜底转 `runtime_error` 并按上述规则降级，不向调用方泄漏未分类异常 |

### 2.4 熔断与重试

- 上游失败分类 `is_upstream_failure`：
  - `LLMError` 且 `status_code is None`（超时/网络等）、`429`、`5xx` → 计为上游失败，可重试；
  - `LLMError` 非可重试 4xx → 不计入熔断、不重试，直接 `llm_error`；
  - `CircuitOpenError` / `BulkheadFullError` 属于本层快速失败信号，不计入上游失败，也不再重试。
- 运行时级重试由 `llm_max_attempts` 控制，**默认 1**（避免与 `shared.llm` 已有重试叠加）；每次尝试都重新经过 `Bulkhead` 与 `CircuitBreaker.before_call()`。若前一次失败已触发熔断，下一次尝试会被熔断器快速拒绝，不会再次打到上游（测试覆盖）。
- 半开探测期间若上游返回非可重试 4xx，视为“上游可达”以释放探测独占并闭合熔断，同时该次调用仍以 `llm_error` 结束。
- 说明：`shared.llm` 的**内部**重试发生在单次 runtime 尝试内部，熔断器只看到整次调用的最终结果；若需要逐 HTTP 尝试记账，需要改 `shared.llm`（本次按约束未改）。

### 2.5 Trace 与脱敏

`AgentRunner` 维护 `self._events`，同时可选追加 JSONL 文件和调用注入的 `trace_callback`（回调异常被吞掉，观测故障不影响回答）。事件：

`run_start`、`llm_call`、`llm_attempt_failed`、`llm_result`、`tool_call`、`tool_result`、`breaker_rejected`、`final`、`degrade`、`runtime_error`、`run_end`。

脱敏规则：

- 键名精确匹配敏感集合（`api_key`、`authorization`、`password`、`secret`、`token`、`access_token` 等）→ `"***"`；**不会误伤 `prompt_tokens` / `completion_tokens` 等计数**；
- 字符串复用 `week09.guardrails.SECRET_TEXT_RE`（`Bearer ...`、`sk-...`、`api_key=...` 等）替换为 `[redacted]`，并截断到 500 字符；
- 工具异常消息同样脱敏后进入 `ToolResult.error`，防止密钥经错误路径进入模型上下文或 trace。

---

## 3. 工具契约

### 3.1 统一证据结构

所有工具返回 `evidence: list[dict]`，每条至少包含以下 7 个键：

```json
{
  "source_id": "tp4056::p3::c0",
  "doc": "TP4056.pdf",
  "page": 3,
  "quote": "逐字片段（有长度上限）",
  "value": null,
  "unit": null,
  "condition": null
}
```

约定：

- `quote` 始终是抽取文本的**逐字子串/前缀**，便于后续引用校验；`search_datasheet` 单条上限 400 字符（与 `ask.MAX_QUOTE_CHARS` 对齐），`get_page_context` 单次总上限 1200 字符。
- 派生证据（`calculate`）使用 `doc="calculation"`、`page=null`、附加 `derived=true`，不会被 `compare_parts` 当作数据手册证据。
- `compare_parts` 发现的单元格证据额外带 `model` / `parameter` 标注，并同样满足 7 键。
- 所有工具输出的模型可见文本由 `ToolResult.to_model_content()` 经 `wrap_untrusted` 包装：附加不可信数据声明、限制 `source` 为安全字符、中和内容内部的 `<untrusted_data` / `</untrusted_data>` 定界标记，检索片段中的注入文本只能作为数据留在块内。运行时还会在 `tool_result` trace 中记录 `injection_flagged` / `injection_sources`。
- 工具描述属于安全边界：`ToolRegistry.snapshot()` 对名称、描述、参数 schema、`read_only` 计算逐工具 sha256 与合并 sha256；当前固定快照：

```text
2cdb83fcc81c0bef9ea455a123479981451e364ff3a871d6dc7cfcd1907f84cf
```

离线测试将该值钉死，任何描述/schema 改动都会导致测试失败，需显式复核后更新常量；`AgentRunner` 还可通过 `expected_tool_snapshot` 在运行时拒绝漂移的工具元数据。

### 3.2 四个工具

| 工具 | 输入 | 输出与边界 | 明确局限 |
|---|---|---|---|
| `search_datasheet` | `query`（1–500 字符）、`top_k`（1–10，默认 5） | 包装现有 `DatasheetRetriever.retrieve`；每条证据含 `source_id`（chunk_id）、`doc`、`page`、`quote`（≤400 字符）、`score`、`citation`、`truncated`；不返回整页 | 仍是既有 BM25 + 型号实体路由；截断超过 400 字符的片段，不返回完整 chunk |
| `get_page_context` | `doc`、`page`（≥1）、可选 `chunk_id`、`max_chars`（默认 600） | 有 `chunk_id` 时返回该块 + 同页相邻块；否则从页首块开始；无 chunks 的页回退到 `page_text`；总字符数硬上限 `PAGE_CONTEXT_HARD_CAP=1200`，超出请求自动钳制并标记 `truncated`；未知 doc/page/chunk 返回 `NOT_FOUND` | 相邻块扩展受预算约束；不含跨页上下文；短页在硬上限内可能完整返回 |
| `calculate` | `operation`（`convert` 或固定公式名）；转换用 `value/from_unit/to_unit`；公式用 `inputs={name:{value,unit}}` | 纯函数、闭集枚举，无 `eval/exec`；单位表覆盖长度/频率/电压/电流/电阻/电容/时间/功率及温度仿射换算（仅 `convert`）；固定公式：欧姆定律三种形式、电功率、RC 时间常数、分压、频率↔周期；返回派生证据（`value/unit/dimension/formula/expression`） | `DIMENSION_MISMATCH`、`UNKNOWN_UNIT`、`CALCULATION_ERROR`（除零/非有限结果）、非法参数均结构化报错；电阻不区分毫欧（`mohm` 按数据手册惯例视为兆欧），不支持任意表达式解析 |
| `compare_parts` | `models`（1–6 个唯一型号）、`parameters`（1–12 个唯一参数标签） | 仅使用**本次运行已检索到**的证据账本（`search_datasheet`/`get_page_context` 产出）；输出 `grid[model][parameter]` 单元格：`status`（`found`/`MISSING`）、`value`、`unit`、`display`、`condition`、`source_id`、`doc`、`page`、`quote`；无证据单元格显式 `MISSING` 且 citation 字段为 `null`；绝不跨型号补全；同时返回 7 键证据列表与 `limitations` | 最小可靠抽取：参数标签按字面（忽略大小写、容忍空白）在同一行匹配，取标签后 80 字符内第一个数值及单位；非数值或换行后的值记为 `MISSING`；型号归属要求型号文本出现在引用片段或文件名中，片段同时提到多个无关目标型号时整体忽略为歧义；不做同义词扩展、表格结构推断或单位归一 |

**`compare_parts` 的诚实定位**：它没有实现通用结构化参数抽取/表格解析，而是“可逐格核验的最小确定性版本”：每个 `found` 单元格都携带原文逐字引用，`MISSING` 是显式结果而不是猜测；上述局限同时写入工具返回的 `data.limitations`，便于上层与评测感知。

---

## 4. 测试结果

命令与实测输出（2026-12-24，本机离线运行）：

```text
$ python -m pytest -q tests/test_agent_runtime.py
49 passed in 0.37s

$ python -m pytest -q
506 passed, 60 skipped in 8.89s
```

说明：全量套件中其余用例包含仓库既有测试与其他未改动模块；本实验新增 49 条全部通过。测试全部使用合成索引（合成 chunks/pages/BM25 与手写 manifest）与脚本化假 LLM，**无 LLM 调用、无 PDF 读取、无网络**。

`tests/test_agent_runtime.py` 覆盖清单（49 条）：

| 类别 | 覆盖点 |
|---|---|
| 注册表与快照（3） | 4 工具只读/描述/schema、确定性快照与钉死哈希、描述篡改导致哈希变化且只影响对应工具、非只读工具注册被拒、重复/非法 spec 拒绝 |
| 参数校验与异常隔离（2） | 缺必填、类型错误、越界、额外参数、空字符串、未知工具、非法枚举、数组长度/条目类型；处理器异常转 `TOOL_EXCEPTION` 且消息脱敏、注册表后续仍可用 |
| `search_datasheet`（3） | 结构化 7 键、命中与 top_k、长片段截断到 400、空结果 `ok`、`untrusted` 包装、内部定界标签中和 |
| `get_page_context`（3） | `max_chars` 截断、硬上限钳制、锚点+相邻块扩展、未知 doc/page/chunk `NOT_FOUND`、无 chunks 页的页文本回退 |
| `calculate`（3） | 线性/温度单位换算、量纲不匹配、未知单位、公式结果与输出单位、除零/NaN/布尔/缺参/多余键、禁止代码执行（闭集枚举） |
| `compare_parts`（6） | 并排比较与逐格引用、跨型号不补全、空账本全 `MISSING`、歧义片段忽略、解析规则（大小写/空白、非数值缺失）、重复/空参数校验、忽略派生证据 |
| 循环与工具调用（5） | 无工具直接终答、单工具→终答（工具消息不可信包装）、并行多工具与字典参数、非法 JSON/未知工具/非法参数作为可恢复观察、工具异常隔离 |
| 预算耗尽（5） | `max_steps`、`max_tool_calls`、`max_tokens`、`max_cost_usd`、`max_wall_s` 分别终止且不执行多余工具 |
| 降级与错误（6） | 默认回退调用 `ask.answer_question`（monkeypatch 验证参数）、熔断打开时跳过默认回退、自定义回退用于上游错误、回退失败结构化错误、无回退结构化错误（`MAX_TOKENS`/`LLM_ERROR`） |
| Trace（2） | JSONL 文件与回调记录一致、事件齐全、密钥脱敏且 `prompt_tokens` 不被误脱敏、回调异常不影响运行 |
| 不可信隔离（1） | 注入片段被标记 `injection_flagged`、定界标签无法逃逸、证据原文按数据处理 |
| 快照守卫与输入校验（2） | `expected_tool_snapshot` 不匹配时不调 LLM、非法问题/预算参数抛 `ValueError` |
| 端到端无 LLM 路径（1） | 检索 → `compare_parts` → 终答的完整循环 |
| 熔断/隔舱（7） | 直连状态机迁移（阈值打开、冷却拒绝、半开单探测、探测失败重开、探测成功闭合、成功清零计数）、runner 级打开/拒绝/恢复、重试经熔断器、闭态重试恢复、4xx 不重试不熔断、bulkhead 单位测试、bulkhead 满时快速失败与释放后恢复 |

---

## 5. 局限与未做事项

**按任务边界明确未做：**

- **未接入 Tern / 默认问答 / CLI / FastAPI 服务**：`ask.py` 单轮主路径、`tern_app.py` 默认行为、`retriever.py` 均未改动；`AgentRunner` 需要调用方显式构造。
- **无沙箱**：工具不执行代码、不读写文件、不访问网络；但运行时本身没有进程级/容器级隔离。`calculate` 只接受闭集公式与单位表，`inputs` 不参与任何表达式解析。
- **无外部检索**：仅包装本地 `DatasheetRetriever` 索引；没有 web/外部数据源，也没有新的检索算法或索引改动。
- **无真实模型端到端运行**：离线测试用假 LLM 验证循环与降级；没有用真实模型测工具调用协议适配、提示词效果或答案质量，因此本实验不声称准确率/延迟/成本收益。
- **未修改 `shared.llm`**：其内部重试对熔断器不可见；运行时级重试默认 `1` 次以避免双重退避。需要逐 HTTP 尝试记账时需后续给 `shared.llm` 增加回调或观察者接口。

**已知局限：**

- `compare_parts` 是最小可靠抽取版本：仅同行字面标签 + 首个数值 + 可核验引用；不做表格结构解析、同义词、范围值拆分或单位归一；歧义片段整体忽略（宁可 `MISSING` 不误填）。
- `calculate` 单位表为精选子集，不支持毫欧、任意组合单位或自由公式；温度仅支持 `convert`（仿射换算），不能参与公式运算。
- `get_page_context` 的硬上限为 1200 字符（单次），`search_datasheet` 单条 400 字符；短页可能在上限内完整返回；跨页上下文不支持。
- 熔断器/隔舱为进程内内存状态：不跨进程共享、不持久化；半开探测按单线程语义实现（同一时刻仅一个探测），没有健康检查端点、动态阈值或后台恢复任务。
- Trace 为追加式 JSONL/内存列表，无轮转、保留期或访问控制；默认不写任何文件（只有显式传入 `trace_path` 才落盘）。
- 工具快照哈希是元数据完整性守卫（测试钉死当前哈希），不是签名或可信来源证明；工具本身仍来自本地代码。
- 测试数据为合成索引，未读取仓库外 PDF；真实数据手册的表格排版、跨行数值、多型号并列表格会降低 `compare_parts` 的召回（表现为更多 `MISSING`，不会伪造数值）。
