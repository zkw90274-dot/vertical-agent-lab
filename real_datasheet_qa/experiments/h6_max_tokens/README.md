# N1 · H6：提高答案调用 token 预算（`max_tokens` 3000 → 4096）

预注册文件：`docs/literature/n1-preregistration-h6.md`（§3 改动、§4 阈值、§7 结果）。

## 改动

- 生产改动仅 `real_datasheet_qa/ask.py` 两处数值（2 行，其余字符不变）：
  - `answer_question(...)` 签名：`max_tokens: int = 3000,` → `max_tokens: int = 4096,`；
  - `main()` 的 CLI 参数默认：`parser.add_argument("--max-tokens", type=int, default=3000, ...)` → `default=4096`。
  - `eval.py` 调用 `answer_question` 时不传 `max_tokens`，故答案调用使用函数默认值 4096。
  - 未改 `build_messages` 的 H5 提示词、`SYSTEM_PROMPT`、`parse_json_payload`、`verify_citations`、`answer_question` 其余逻辑、拒答降级逻辑、`retriever.py`、`common.py`、`eval.py`、`questions.jsonl`、`manifest.json`、索引与模型配置；未新增/修改测试。
- `ask.py` sha256：改动前 `61531b4220a79f537c3ea4a2d970007f25d5e406de33486404a513df11aabd01` → 改动后 `0805a8d08fb0695df39b29acc162930778bd54c76584babc3bfd00c44943c93b`。

## 命令

```bash
# 全量 120 题（一次运行，约 6.9 分钟；退出码 0）
python -u real_datasheet_qa/eval.py \
  --results real_datasheet_qa/experiments/h6_max_tokens/eval_results.jsonl \
  --summary real_datasheet_qa/experiments/h6_max_tokens/eval_summary.json \
  --report  real_datasheet_qa/experiments/h6_max_tokens/report.md \
  > real_datasheet_qa/experiments/h6_max_tokens/run.log 2>&1
```

## 静态检查（§5.1，零 LLM 调用，全部通过）

- 7 个冻结文件 sha256 与预注册 §2.1 一致（`ask.py` 改动前 `61531b42…`）。
- 对照改动前副本 diff：仅两处 `3000` → `4096`（`answer_question` 签名与 `--max-tokens` 默认）。
- H5 提示词与预注册 §3.2 代码块逐字符比对：长度 787 字符，差异 0；`SYSTEM_PROMPT` 未变。
- `python -m pytest -q`：419 passed, 1 skipped, 0 failed。
- 检索确定性抽检（90 道可答题）：all hit@5 0.8889 / full_hit@5 0.7778 / chunk_recall@5 0.8333 / doc_recall@5 1.0000，与 H3/H5 完全一致。

## 文件清单

| 文件 | 说明 |
|---|---|
| `eval_results.jsonl` | 120 题逐题结果（含答案、引用校验、关键词命中、错误、tokens、延迟） |
| `eval_summary.json` | 汇总指标与运行元数据 |
| `report.md` | `eval.py` 生成的评测报告 |
| `run.log` | 运行日志 |
| `README.md` | 本文件 |

## 关键结果与判定

- 运行：120/120，模型 `maas-api-antdigital/deepseek-v4.1-flash-1214`，temperature=0.0，top-k=5，同一索引（30 文档 / 2527 页 / 5940 chunks）；UTC 2026-12-20T07:39:15 → 07:46:09；墙钟 414.0 s；退出码 0。
- 主指标（2/2 达标）：
  - 「解析失败 + 模型调用失败」**1/120**（解析失败 0，模型调用失败 1：q085）≤ 3/120（H5：5/120）；
  - 可答题准确率 **62/90（68.9%）** ≥ 58/90（H5：58/90）。
- 护栏：
  - 不可答拒答 30/30（达标）；模型调用失败率 1/120 = 0.83% ≤ 5%（达标）；
  - simple 43/50、multi_hop 4/20、table_timing 15/20（均达标）；检索指标与 H3/H5 完全一致（达标）；
  - 总成本 $0.06588 ≤ $0.090（达标）；平均延迟 3262.7 ms ≤ 3860 ms（达标）；
  - **过度拒答 19/90 > 17/90（未达标）**；**引用有效 93/95 = 97.89% < 98.0% 且被拒 2 > 1（未达标）**（新增 q054 S2，q063 S1 仍在）。
- **判定（§4.4.2）：未通过（部分通过）** —— 主指标达成，但两条护栏未过；不调参、不复跑。
- 错误与变化：H5 五道错误题中 q059 转为正确、q060 转为解析成功但答案错误、q053/q065 转为拒答（过度拒答）、q085 仍为模型调用失败（4096 下仍空回复）。正确性改善 q023/q039/q040/q051/q059/q087（+6），退化 q013/q046（−2）。无题目 `completion_tokens` 达到 4096（最大 2878，q052）。tokens 224,979 / 53,551（H5：218,935 / 51,996）；中位/P95 延迟 2267.95 / 9569.8 ms；平均检索 3.02 ms。
