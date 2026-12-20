# N1 · H5：有依据的答案格式（grounded answer format）

预注册文件：`docs/literature/n1-preregistration-h5.md`（§3 提示词文本、§4 阈值、§7 结果）。

## 改动

- 生产改动仅 `real_datasheet_qa/ask.py::build_messages` 的 `user = (...)` 字符串（+11/−1 行）：
  - 第 1–4 条原文保留（含 JSON 示例），仅第 4 条字符串末尾新增 `\n`；
  - 追加第 5–9 条：多小问按顺序逐项作答；保留所引片段中的英文原术语/参数名/标签/表头行名及数值/单位/符号写法（表格多值按原文顺序与格式）；公式/计算先写中间量或原文依据；保持简洁；重申不改变拒答规则。
  - 未改 `SYSTEM_PROMPT`、JSON schema、`parse_json_payload`、`verify_citations`、`answer_question` 其余部分、`max_tokens=3000`、拒答逻辑、`retriever.py`、`eval.py`、`common.py`、`questions.jsonl`、`manifest.json`、索引与模型配置；未新增/修改测试。
- `ask.py` sha256：改动前 `f363a5ee9c3177e46b9a86ca534c3c64482b4d16dea954ee89f36a6775186066` → 改动后 `61531b4220a79f537c3ea4a2d970007f25d5e406de33486404a513df11aabd01`。

## 命令

```bash
# 全量 120 题（一次运行，约 7.3 分钟；退出码 0）
python -u real_datasheet_qa/eval.py \
  --results real_datasheet_qa/experiments/h5_grounded_format/eval_results.jsonl \
  --summary real_datasheet_qa/experiments/h5_grounded_format/eval_summary.json \
  --report  real_datasheet_qa/experiments/h5_grounded_format/report.md \
  > real_datasheet_qa/experiments/h5_grounded_format/run.log 2>&1
```

## 静态检查（§5.1，零 LLM 调用，全部通过）

- 7 个冻结文件 sha256 与预注册 §2.1 一致（`ask.py` 改动前 `f363a5ee…`）。
- diff 仅限 `build_messages` 的 `user` 提示词（+11/−1）。
- 提示词与预注册 §3.2 代码块逐字符比对：长度 787 字符，差异 0；无题号/关键词/器件型号。
- `python -m pytest -q`：419 passed, 1 skipped, 0 failed。
- 检索确定性抽检（90 道可答题）：all hit@5 0.8889 / full_hit@5 0.7778 / chunk_recall@5 0.8333 / doc_recall@5 1.0000，与 H3 完全一致。

## 文件清单

| 文件 | 说明 |
|---|---|
| `eval_results.jsonl` | 120 题逐题结果（含答案、引用校验、关键词命中、错误、tokens、延迟） |
| `eval_summary.json` | 汇总指标与运行元数据 |
| `report.md` | `eval.py` 生成的评测报告 |
| `run.log` | 运行日志 |
| `README.md` | 本文件 |

## 关键结果与判定

- 运行：120/120，模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`，temperature=0.0，top-k=5，同一索引（30 文档 / 2527 页 / 5940 chunks）。
- 主指标：可答题准确率 **58/90（64.4%）**（阈值 ≥57/90）达标；12 道目标题 **6/12** 转正确（阈值 ≥4/12）达标（q007/q009/q013/q015/q038/q082）。
- 护栏：
  - 不可答拒答 30/30；过度拒答 17/90（=阈值）；引用有效 91/92 = 98.91%，被拒 1（≤1）；simple 42/50、multi_hop 2/20、table_timing 14/20；检索指标与 H3 一致；成本 $0.06404（≤$0.080）；平均延迟 3087.6 ms（≤3778 ms）——均达标。
  - **解析失败 + 模型调用失败 = 1 + 4 = 5/120（阈值 ≤3/120）未达标**；模型调用失败率 4/120 = 3.33%（≤5%）。
  - 错误题号：解析失败 `q060`；模型调用失败 `q053`、`q059`、`q065`、`q085`。
- 新退化（H3 正确 → H5 错误）：`q016`（缺关键词 `L 2.2 µH`）、`q090`（转为过度拒答）。
- 非目标题改善：`q046`（过度拒答 → 正确）。
- **结论（按预注册 §4.3.2）**：H5 **未通过（部分通过）**——主指标 2/2 达标、格式类护栏全部达标，但失败类护栏（解析失败 + 模型调用失败 ≤3/120）未过。运行有效（模型失败率 ≤5%），不重跑。

## 成本 / 墙钟 / 延迟

- 成本：$0.06404（H3 $0.05904）；tokens：prompt 218,935 / completion 51,996（总 270,931；H3 198,099 / 48,880）。
- 墙钟：438.5 s（H3 400.7 s）。
- 延迟：均值 3087.6 ms、中位 2014.5 ms、P95 9658.1 ms；平均检索延迟 2.80 ms。
