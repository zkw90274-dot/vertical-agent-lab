# N1-P2 round 2 门禁报告：指令化查询 embedding + 重复页槽位 dense 页补位

- 预注册：`docs/literature/n1-preregistration-p2-hybrid-round2.md`
- 运行 UTC：2026-12-24T01:59:15+00:00 → 2026-12-24T01:59:27+00:00，墙钟 11.97 s；零答案 LLM 调用
- Embedding：`opencode-go/qwen3-embedding-8b`（4096 维，缓存命中 True；批量 32 查询，4 次调用，batch 墙钟 10064.61 ms，tokens 6488，成本 0.0）
- 判定：**PASS**（overall_pass=True）

## 1. 静态检查
- 冻结文件 sha256 全部一致：True
- 确定性（20 道 multi_hop 重算 hits 一致）：True（diff=[]）

## 2. 门禁

| 门禁 | 值 | 阈值/基线 | 通过 |
|---|---|---|---|
| G1 总体 full_hit@5 ≥ 0.7778（round 1 阈值） | 0.8667 | ≥ 0.7778 | True |
| G2 multi_hop full_hit@5 ≥ 12/20（round 1 阈值） | 15 | ≥ 12/20 | True |
| G3 总体 ≥ 当前默认（77/90） | 78 | ≥ 基线 | True |
| G4 multi_hop ≥ 当前默认（15/20） | 15 | ≥ 基线 | True |
| G5 逐题 full_hit@5 退化 = 0 | 0 | = 0 | True |

## 3. 指标对比（90 可答 / 20 multi_hop）

| 组 | full_hit@5 均值 | full_hit@5 计数 | hit@5 | chunk_recall@5 | 平均不同页数 |
|---|---|---|---|---|---|
| 当前默认 all | 0.8556 | 77/90 | 0.9000 | 0.8778 | 4.33 |
| 候选 all | 0.8667 | 78/90 | 0.9111 | 0.8889 | 4.41 |
| 当前默认 multi_hop | 0.7500 | 15/20 | 0.9500 | 0.8500 | — |
| 候选 multi_hop | 0.7500 | 15/20 | 0.9500 | 0.8500 | — |

- 新获得 full_hit@5：['q042']；退化：无；候选改动题数 7

## 4. 结论

- 门禁通过仅说明候选在**已升级的当前默认检索**之上满足 §4 的五个条件；非盲探索、无独立留出集。
- 本轮不接入默认检索（查询 embedding 在线延迟约 1.8 s/次；是否值得需另立端到端延迟预算与独立留出集评估）。
