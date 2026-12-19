# 难例集 v2 修复记录（2026-12-14）

## 1. 为什么有 v2

round 7 的 21 次失败里，判分审计发现 **7 次是字面短语误杀、6 次是用例缺陷**，只有 8 次是真实模型错误。其中两条用例的夹具与标注自相矛盾：

| 用例 | 矛盾 | 证据 |
|---|---|---|
| `hard10` | 日志写「已回退内部振荡器」，又说「从未到达 main」；标注说 HSE 阻塞启动 | `week08/hard/audit/hard10_forensics.md` |
| `hard05` | 两只 12 pF 负载电容串联约 6 pF，正好等于 CL=6 pF 规格；且负载电容偏大应使晶振变慢，标注却说 +61 ppm 变快 | `week08/hard/audit/grading_audit.md` §3.3 |

v1 原始夹具已冻结在 `week08/hard/archive/round7_cases_v1/`（含 `hard_cases.jsonl`、`hard05.log`、`hard10.log`）。rounds 1–7 只能与 v1 比较，round 8 起使用 v2，**跨版本不得直接相减**。

## 2. 夹具修复

### 2.1 hard10 日志

```diff
 [00.000] boot: stage1
-[00.010] clk: HSE ready flag = 0 after 500 ms
-[00.020] clk: falling back to internal oscillator
-[00.030] boot: reset source = IWDG
-[00.040] boot: same sequence on 3 consecutive attempts
-[00.050] boot: never reaches main()
+[00.500] clk: HSE ready flag = 0 after 500 ms
+[00.510] clk: clock init blocked: HSE required for PLL, no fallback
+[00.520] boot: reset source = IWDG
+[00.530] boot: same sequence on 3 consecutive attempts
+[00.540] boot: never reaches main()
```

- 只改日志，不改 KB-115，避免一次动两个变量。
- 定向验证（同一模型、两臂各 3 次）：control 2/6 → fix 6/6（`hard10_forensics.md` §4）。本机复跑修复后的真实文件：**5/6**（baseline 2/3、improved 3/3）；唯一失败是 baseline 正确描述了 HSE 但选了 KB-102，属于 KB 选择噪声，不是夹具矛盾。

### 2.2 hard05 夹具

```diff
-[00.010] rtc: 32.768 kHz oscillator measured 32.770 Hz
+[00.010] rtc: 32.768 kHz oscillator measured 32.770 kHz
-[00.030] rtc: fitted load caps = 12 pF each
+[00.030] rtc: fitted load caps = 3 pF each
```

用例标注同步改为：

- `root_cause`: “the RTC crystal load capacitance is **below** the specified CL, pulling the oscillator about 60 ppm fast”
- `discriminator`: “the fitted load caps are **3 pF each (about 1.5 pF in series)** against a 6 pF crystal specification”

物理依据：Pierce 振荡器的负载电容为两只电容串联再加杂散；3 pF + 3 pF 串联约 1.5 pF，低于 6 pF 规格，晶振被拉**快**。原夹具的 12 pF + 12 pF 串联约 6 pF，本来是对的，因此原标注「两倍 CL、跑快」两个方向都错。

定向验证：修复后 6 次调用中 5 次判过；唯一失败说 “load-capacitance mismatch”（连字符），属于判分词形态问题，已加入 accept。

## 3. 判分词补丁（只加 `accept_keywords`）

| 用例 | 新增接受短语 | 依据 | 泄漏检查 | 负向对照 |
|---|---|---|---|---|
| hard01 | `reference is not configured` | 答案机制正确，仅缺 `reference input` 字面 | 不在日志/症状 | “calibration factor is wrong” 仍判 0 |
| hard02 | `SPI mode mismatch` | 与 KB-104 标题一致，CPOL/CPHA 即 mode | 不在日志/症状 | “payload corrupted” 仍判 0 |
| hard05 | `load-capacitance` | 连字符变体 | 不在日志/症状 | —（夹具另有物理一致性测试） |
| hard09 | `stack exhaustion` | 与 `stack overflow` 同义 | 不在日志/症状 | “heap fragmented” 仍判 0 |
| hard10 | `HSE oscillator` | 日志只写 HSE，不写 crystal | 不在日志/症状 | —（KB 门仍要求 KB-115） |
| hard11 | `checksum coverage` | 与 `check coverage` 同义 | 不在日志/症状 | “payload corrupted” 仍判 0 |
| hard17 | `alternate-function` | 连字符变体 | 不在日志/症状 | “device address wrong” 仍判 0 |

回归测试：`tests/test_week08_case_grading_v2.py`（6 条接受短语 + 1 条 HSE 措辞 + 5 条负向对照 + 2 条夹具一致性，共 5 个测试函数）。

## 4. 修复后的状态

- `preflight_hard`：100 项检查 0 失败，22 项元数据 0 失败。
- `pytest tests/test_week08_case_grading_v2.py tests/test_week08_preflight_hard.py`：11 passed。
- round 8 起两臂必须同用 v2；v1 的 75.0% / 90.0% 不再作为最终数字引用，只作为历史对照。

## 5. 未修复、需在报告中声明的事

1. **判分仍是字面包含**：`grade_case` 不做分词或语义匹配。v2 只补了已证实的等价短语，不保证覆盖所有转述。
2. **`top3` 是整案判定**：关键词命中但 KB 选错仍记 0；`hard10` baseline 的 1/6 失败属于此类。
3. **hard06 的 KB-107 cause 未同步**：KB 写的是擦除超时，用例标注是 WRP 写保护；答案正文正确也可能因 KB 门失败。需要单开一轮变量，不在本次修复范围。
4. **hard05 判分不检查方向**：`expected_keywords` 只有 `load capacitance`，说「负载电容偏大导致变快」仍可能命中。夹具已自洽，但判分无法区分方向错误。
