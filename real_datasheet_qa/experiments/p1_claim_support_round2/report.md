# N1-P1 claim 支持校验 round 2（checker v2 + 新快照策略复核）

- 预注册：`docs/literature/n1-preregistration-p1-claim-support-round2.md`；checker：`p1-claim-support-v2`
- primary 快照：`real_datasheet_qa/experiments/p1_multihop_round2_full/eval_results.jsonl`（sha256 `c6416f0786ac184c083eaaaa84adc8dc74835771a8f726a66195c7ea12d4e66b`）
- reference：H6 快照（只作对照，不改写其门禁结论）
- 生成时间（UTC）：2026-12-24T01:55:49+00:00；无 LLM 调用

## 1. 基线（primary 快照，未应用策略）

- 可答正确 64/90（71.1%）、过度拒答 14/90（15.6%）、不可答拒答 30/30、引用有效 107/107

## 2. 确定性 checker 结果

- claims 194；状态 {"supported": 101, "no_evidence": 89, "unsupported": 4}；建议 {"accepted": 71, "refused": 48, "flagged": 1}；耗时合计 30.623 ms（均值 0.2552 ms）

### 2.1 unsupported claims

| 题号 | 类型 | claim | reason | 缺失锚点 |
|---|---|---|---|---|
| q013 | simple | #0 | missing_required_anchors | TA, JA |
| q020 | simple | #0 | missing_required_anchors | SNR |
| q039 | simple | #0 | missing_required_anchors | PLL |
| q068 | multi_hop | #2 | missing_required_anchors | RPROG, VCC, VBAT, VUVLO |

## 3. 策略模拟与门禁（G1 ≤19/90、G2 ≥62/90、G3 30/30）

| 策略 | 可答正确 | 准确率 | 过度拒答 | 不可答拒答 | G1 | G2 | G3 | 总判定 |
|---|---|---|---|---|---|---|---|---|
| `audit_only` | 64 | 71.1% | 14 | 30 | ✅ | ✅ | ✅ | 通过 |
| `strict_any_unsupported` | 62 | 68.9% | 18 | 30 | ✅ | ✅ | ✅ | 通过 |
| `strict_any_non_supported` | 61 | 67.8% | 19 | 30 | ✅ | ❌ | ✅ | 未通过 |
| `all_claims_unsupported` | 63 | 70.0% | 16 | 30 | ✅ | ✅ | ✅ | 通过 |

新增拒答题：
- `strict_any_unsupported`：q013, q020, q039, q065
- `strict_any_non_supported`：q013, q020, q039, q046, q065
- `all_claims_unsupported`：q020, q039

## 4. H6 快照对照（checker v2；不参与本轮门禁判定）

| 策略 | 可答正确 | 过度拒答 | 不可答拒答 | G1 | G2 | G3 | 总判定 |
|---|---|---|---|---|---|---|---|
| `audit_only` | 62 | 19 | 30 | ✅ | ✅ | ✅ | 通过 |
| `strict_any_unsupported` | 58 | 24 | 30 | ❌ | ❌ | ✅ | 未通过 |
| `strict_any_non_supported` | 58 | 25 | 30 | ❌ | ❌ | ✅ | 未通过 |
| `all_claims_unsupported` | 61 | 20 | 30 | ❌ | ❌ | ✅ | 未通过 |

## 5. 结论与限制

- 通过门禁的新增拒答策略：strict_any_unsupported, all_claims_unsupported（`audit_only` 继续通过）。
- 这是沿用 H6 绝对阈值在新快照（round 2 检索 + `group/claude-chain` 模型）上的复核；新快照基线 64/90、14/90 本身高于阈值，策略相对新基线有退化（见 §3 对比 §1），**不构成启用自动拒答的依据**；不自动修改默认行为。
- 非盲、同 120 题、无人工金标、无独立留出集；不外推。
