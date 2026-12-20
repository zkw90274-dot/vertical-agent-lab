# N1 · H2：引用校验 Unicode 兼容归一（预注册 §3）

预注册文件：`docs/literature/n1-preregistration.md`（§3 假设、§6 结果）。

## 改动

- 文件：`real_datasheet_qa/common.py`，仅 `locate_quote`（及配套的模块级 `_QUOTE_TRANSLATE` 表）。
- 归一规则：
  - 复用 `_MATCH_TRANSLATE`：Ω（U+03A9）→ ω、µ（U+00B5）/μ（U+03BC）→ u、破折号/波浪号/全角百分号 → ASCII 对应字符；
  - 显式补 U+2126 OHM SIGN → ω（原 `_MATCH_TRANSLATE` 中标注 U+2126 的条目实际是重复的 U+03A9，`match_text` 靠 `.lower()` 把 U+2126 转为 ω，故未暴露）；
  - `℃` → `°C`（保持大小写，对齐 NFKC；`match_text` 先小写化，所以表里的 `°c` 是小写前提）。
- 实现：`quote` 与 `page_text` 两侧逐字符归一，忽略空白；`page_text` 每个归一后字符记录原下标（`℃` 1→2 字符展开），命中后返回**原始 `page_text` 的精确切片**（保证 `result in page_text`）；空 target 返回 `None`；其他字母不做大小写归一。
- 未改：`match_text`、`ask.py`、`retriever.py`、`eval.py`、`questions.jsonl`、索引、基线产物。

## 测试

- 新增 `tests/test_locate_quote.py`（7 项）：q082 真实案例（page U+2126 / quote U+03A9）、µ/μ 变体、`25℃` vs `25°C`、破折号与全角变体、空白不敏感、未命中/空引用/大小写敏感返回 None、返回切片为原文精确子串。
- `python -m pytest -q`：407 passed, 1 skipped, 0 failed（基线 400 passed + 1 skipped；skip 为环境缺 fastapi 的既有用例）。

## 全量运行

```bash
python -u real_datasheet_qa/eval.py \
  --results real_datasheet_qa/experiments/h2_unicode/eval_results.jsonl \
  --summary real_datasheet_qa/experiments/h2_unicode/eval_summary.json \
  --report  real_datasheet_qa/experiments/h2_unicode/report.md \
  > real_datasheet_qa/experiments/h2_unicode/run.log 2>&1
```

- UTC 2026-12-20T06:08:30Z → 06:13:42Z，墙钟 311.6 s（外部计时 313 s），退出码 0，120/120 完成。
- 模型/温度/top-k/索引同基线；模型调用失败 1/120（q085，与基线同题）；未触发规则 4 重跑。

## 结果（基线 → H2）

| 指标 | 基线 | H2 | 阈值 | 达标 |
|---|---|---|---|---|
| 可答题答案准确率 | 42/90（46.7%） | 43/90（47.8%） | ≥ 43/90 | 是 |
| 不可答拒答准确率 | 30/30 | 30/30 | = 30/30 | 是 |
| 过度拒答率 | 39/90（43.3%） | 38/90（42.2%） | ≤ 38/90 | 是 |
| 引用有效率 | 61/62（98.4%） | 64/65（98.5%）；被拒 1 | ≥ 98.4% 且被拒 ≤ 1 | 是 |
| 解析失败 / 模型调用失败 | 0 / 1 | 0 / 1 | 0% / ≤ 1/120 | 是 |
| 平均延迟（ms） | 2552 | 2465 | 同量级 | 是 |
| 总成本（USD） | 0.0587 | 0.0565 | ≤ 0.080 | 是 |

分类型准确率（基线 → H2）：simple 28/50 → 29/50；multi_hop 1/20 → 1/20；table_timing 13/20 → 13/20；unanswerable 拒答 30/30 → 30/30。

## q082 与引用复核

- q082：`refused false`（基线 true）、S2 引用通过校验（ina333.pdf p15 原文精确切片）、`rejected_citations []`（基线 1 条）；但 `correct false` / `kw_ok false`——本次答案文本为中文，不含冻结的英文 `expected_keywords`。
- 本次模型原始引用已输出 U+2126（并非 U+03A9），故该题校验通过部分归因于模型波动；归一修复用基线被拒的 U+03A9 引用对真实页面实测可命中并返回原文切片（基线返回 None）。
- 规则 2 复核：基线被拒引用仅 q082 S2，新结果通过且归一后为同一段原文；新结果 65 条模型原始引用用基线空白不敏感算法复核 65/65 均通过（0 条仅因归一通过），无过度放宽。新结果唯一被拒引用为 q063 S1（模型将上一行单位 "ns" 拼入引文，原文不连续），与归一无关。
- 逐题变化：q039 correct False→True；q082 refused True→False；q059 kw_ok False→True。

结论：预注册阈值全部达标，H2 通过；保留代码与测试。

## 文件清单

- `eval_results.jsonl`：120 题逐题结果（含 citations / rejected_citations / retrieval 指标）
- `eval_summary.json`：分层汇总与运行 meta
- `report.md`：eval.py 生成的分层报告
- `run.log`：运行日志
- `README.md`：本文件
