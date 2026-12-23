# N1-P1 门禁报告：multi_hop 确定性实体锚定检索

- 预注册：`docs/literature/n1-preregistration-p1-multihop.md`
- 运行（UTC）：2026-12-23T18:18:08+00:00 → 2026-12-23T18:18:09+00:00，墙钟 0.9 s；题目 120（multi_hop 20 / 非 multi 100）；k=5；LLM 调用 0 次，成本 $0.0
- 索引：{'documents': 30, 'pages': 2527, 'chunks': 5940, 'bm25': {'k1': 1.5, 'b': 0.75, 'avgdl': 120.93}}
- 判定：**FAIL -> do not integrate**（overall_pass=False）

## 1. 静态检查
- 冻结文件 sha256 全部一致：**True**
- 确定性（20 题两次运行 hits 相同）：**True**（diff=[]）
- 非 multi 100 题：checked=100，与基线 `retrieve` 不一致=0，与 H6 hits 不一致=0，一致：**True**

## 2. 门禁结果

| 门禁 | 值 | 阈值 | 基线 | 通过 |
|---|---|---|---|---|
| G1_full_hit@5_ge_12_of_20 | 10 | >= 12/20 | 8 | False |
| G2_gold_quote_2of2_ge_11_of_20 | 10 | >= 11/20 | 7 | False |
| G3_non_multi_identical_100_of_100 | 100 | 100/100 identical (retrieve + H6 hits) | — | True |
| G4_baseline_full_hit_regressed_le_1 | 4 | <= 1/20 | — | False |

## 3. multi_hop 分项指标（20 题均值）

| 指标 | 基线 | 新方案 | 变化 |
|---|---|---|---|
| full_hit@5 | 0.4000 | 0.5000 | +0.1000 |
| hit@5 | 0.9000 | 0.9000 | +0.0000 |
| hit@1 | 0.7000 | 0.7500 | +0.0500 |
| chunk_recall@5 | 0.6500 | 0.7000 | +0.0500 |
| doc_recall@5 | 1.0000 | 1.0000 | +0.0000 |
| gold_quote_coverage_2of2 | 0.3500 | 0.5000 | +0.1500 |

- full_hit@5 题数：基线 8/20 ['q051', 'q054', 'q056', 'q057', 'q061', 'q062', 'q063', 'q068'] → 新方案 10/20 ['q052', 'q055', 'q056', 'q057', 'q058', 'q062', 'q063', 'q064', 'q066', 'q067']
- gold-quote 2/2：基线 7/20 ['q051', 'q054', 'q056', 'q057', 'q059', 'q062', 'q063'] → 新方案 10/20 ['q052', 'q054', 'q055', 'q056', 'q057', 'q058', 'q059', 'q062', 'q063', 'q064']
- 新获得 full_hit@5：['q052', 'q055', 'q058', 'q064', 'q066', 'q067']
- 退化（基线 full_hit@5=1 → 新 0）：['q051', 'q054', 'q061', 'q068']
- 新获得 gold-quote 2/2：['q052', 'q055', 'q058', 'q064']；失去：['q051']
- 延迟（ms）：基线均值 2.299；新方案均值 0.886、P95 1.313、max 1.94、合计 17.713

## 4. 逐题对比（20 道 multi_hop）

| 题号 | 基线 full_hit@5 | 基线 gq2/2 | 新 full_hit@5 | 新 gq2/2 | 基线 top-5 chunk | 新方案 top-5 chunk |
|---|---|---|---|---|---|---|
| q051 | 1 | 1 | 0 | 0 | stm32wb::p127::c1, tps62840::p22::c1, stm32wb::p166::c2, tps62840::p22::c0, stm32wb::p166::c1 | stm32wb::p127::c1, tps62840::p23::c0, stm32wb::p127::c0, tps62840::p23::c1, stm32wb::p166::c2 |
| q052 | 0 | 0 | 1 | 1 | tps63020::p1::c1, mspm0g3507::p31::c3, tps63020::p1::c2, mspm0g3507::p28::c1, tps63020::p2::c5 | tps63020::p10::c2, mspm0g3507::p31::c3, tps63020::p10::c1, tps63020::p6::c1, mspm0g3507::p32::c0 |
| q053 | 0 | 0 | 0 | 0 | c963380-tl431-wj411395::p3::c0, esp32-c3::p9::c2, c963380-tl431-wj411395::p4::c0, esp32-c3::p55::c0, c963380-tl431-wj411395::p2::c1 | esp32-c3::p47::c0, c963380-tl431-wj411395::p4::c0, esp32-c3::p47::c1, esp32-c3::p46::c2, c963380-tl431-wj411395::p2::c1 |
| q054 | 1 | 1 | 0 | 1 | espressif-esp32-s3-wroom-1-wroom-1u::p19::c1, es8316::p6::c0, espressif-esp32-s3-wroom-1-wroom-1u::p19::c0, es8316::p3::c1, espressif-esp32-s3-wroom-1-wroom-1u::p18::c0 | espressif-esp32-s3-wroom-1-wroom-1u::p6::c0, es8316::p6::c0, es8316::p6::c1, espressif-esp32-s3-wroom-1-wroom-1u::p18::c0, es8316::p5::c1 |
| q055 | 0 | 0 | 1 | 1 | stc32g-cn::p505::c0, es7210::p1::c0, stc32g-cn::p515::c1, es7210::p5::c0, stc32g-cn::p518::c0 | stc32g-cn::p505::c0, es7210::p2::c1, stc32g-cn::p505::c1, es7210::p2::c2, stc32g-cn::p515::c1 |
| q056 | 1 | 1 | 1 | 1 | bosch-bst-bmi270-ds000::p16::c0, wm8978cgefl::p87::c0, bosch-bst-bmi270-ds000::p147::c1, wm8978cgefl::p108::c0, bosch-bst-bmi270-ds000::p15::c0 | wm8978cgefl::p108::c0, bosch-bst-bmi270-ds000::p147::c1, wm8978cgefl::p109::c1, bosch-bst-bmi270-ds000::p16::c0, wm8978cgefl::p87::c0 |
| q057 | 1 | 1 | 1 | 1 | c784817-lsm6dsrtr-wj00130::p139::c1, pcm5102a::p1::c2, c784817-lsm6dsrtr-wj00130::p15::c4, pcm5102a::p11::c1, c784817-lsm6dsrtr-wj00130::p7::c1 | c784817-lsm6dsrtr-wj00130::p139::c1, pcm5102a::p11::c1, c784817-lsm6dsrtr-wj00130::p139::c0, c784817-lsm6dsrtr-wj00130::p15::c4, pcm5102a::p2::c1 |
| q058 | 0 | 0 | 1 | 1 | icm-42688-p-wj56255::p8::c1, sph0641lu4h-1::p11::c0, icm-42688-p-wj56255::p50::c1, sph0641lu4h-1::p1::c1, icm-42688-p-wj56255::p51::c0 | icm-42688-p-wj56255::p15::c1, sph0641lu4h-1::p2::c1, icm-42688-p-wj56255::p15::c0, sph0641lu4h-1::p2::c0, icm-42688-p-wj56255::p14::c1 |
| q059 | 0 | 1 | 0 | 1 | aht20::p2::c1, c496619-can-sit65hvd230dr-wj67749::p1::c0, aht20::p3::c0, c496619-can-sit65hvd230dr-wj67749::p3::c0, aht20::p2::c0 | aht20::p2::c1, c496619-can-sit65hvd230dr-wj67749::p1::c0, aht20::p2::c0, aht20::p3::c0, c496619-can-sit65hvd230dr-wj67749::p3::c0 |
| q060 | 0 | 0 | 0 | 0 | solomon-ssd1315::p4::c2, c462641-lt3092ets8-trpbf-wj334406::p13::c1, solomon-ssd1315::p5::c4, c462641-lt3092ets8-trpbf-wj334406::p5::c0, solomon-ssd1315::p29::c0 | solomon-ssd1315::p4::c2, c462641-lt3092ets8-trpbf-wj334406::p13::c1, solomon-ssd1315::p4::c1, solomon-ssd1315::p5::c4, c462641-lt3092ets8-trpbf-wj334406::p5::c0 |
| q061 | 1 | 0 | 0 | 0 | c2827823-at8236-wj308316::p4::c0, tp4056::p15::c0, c2827823-at8236-wj308316::p3::c0, tp4056::p11::c1, c2827823-at8236-wj308316::p6::c0 | c2827823-at8236-wj308316::p4::c0, tp4056::p6::c0, c2827823-at8236-wj308316::p5::c0, tp4056::p4::c0, c2827823-at8236-wj308316::p6::c0 |
| q062 | 1 | 1 | 1 | 1 | tb6612::p6::c0, c725791-tp4057-wj1799239::p7::c0, tb6612::p1::c0, c725791-tp4057-wj1799239::p8::c0, tb6612::p3::c0 | tb6612::p6::c0, c725791-tp4057-wj1799239::p8::c0, tb6612::p9::c2, c725791-tp4057-wj1799239::p6::c0, tb6612::p9::c1 |
| q063 | 1 | 1 | 1 | 1 | stm32wb::p128::c0, c784817-lsm6dsrtr-wj00130::p140::c1, stm32wb::p125::c0, c784817-lsm6dsrtr-wj00130::p140::c2, stm32wb::p126::c1 | c784817-lsm6dsrtr-wj00130::p140::c2, stm32wb::p128::c0, c784817-lsm6dsrtr-wj00130::p140::c1, c784817-lsm6dsrtr-wj00130::p141::c1, stm32wb::p126::c1 |
| q064 | 0 | 0 | 1 | 1 | icm-42688-p-wj56255::p48::c0, mspm0g3507::p48::c1, icm-42688-p-wj56255::p52::c0, mspm0g3507::p31::c4, icm-42688-p-wj56255::p16::c0 | icm-42688-p-wj56255::p16::c0, mspm0g3507::p32::c0, icm-42688-p-wj56255::p16::c1, icm-42688-p-wj56255::p17::c0, mspm0g3507::p31::c3 |
| q065 | 0 | 0 | 0 | 0 | esp32-c3::p53::c0, c2847467-3d-qmc5883p-wj90930::p10::c0, esp32-c3::p52::c1, c2847467-3d-qmc5883p-wj90930::p1::c1, esp32-c3::p51::c1 | c2847467-3d-qmc5883p-wj90930::p13::c3, esp32-c3::p9::c1, c2847467-3d-qmc5883p-wj90930::p13::c2, esp32-c3::p9::c2, c2847467-3d-qmc5883p-wj90930::p2::c9 |
| q066 | 0 | 0 | 1 | 0 | espressif-esp32-s3-wroom-1-wroom-1u::p21::c1, aht20::p2::c1, espressif-esp32-s3-wroom-1-wroom-1u::p20::c1, aht20::p2::c0, espressif-esp32-s3-wroom-1-wroom-1u::p6::c0 | espressif-esp32-s3-wroom-1-wroom-1u::p20::c1, aht20::p7::c0, espressif-esp32-s3-wroom-1-wroom-1u::p20::c0, aht20::p7::c1, espressif-esp32-s3-wroom-1-wroom-1u::p21::c1 |
| q067 | 0 | 0 | 1 | 0 | stc32g-cn::p509::c0, ina333::p1::c1, stc32g-cn::p42::c0, ina333::p1::c2, stc32g-cn::p518::c0 | stc32g-cn::p12::c2, ina333::p19::c1, stc32g-cn::p12::c0, stc32g-cn::p509::c0, ina333::p16::c2 |
| q068 | 1 | 0 | 0 | 0 | c784817-lsm6dsrtr-wj00130::p141::c1, c725791-tp4057-wj1799239::p10::c0, c784817-lsm6dsrtr-wj00130::p15::c6, c725791-tp4057-wj1799239::p7::c0, c784817-lsm6dsrtr-wj00130::p7::c1 | c784817-lsm6dsrtr-wj00130::p141::c1, c725791-tp4057-wj1799239::p5::c0, c784817-lsm6dsrtr-wj00130::p141::c0, c725791-tp4057-wj1799239::p5::c1, c784817-lsm6dsrtr-wj00130::p15::c6 |
| q069 | 0 | 0 | 0 | 0 | icm-42688-p-wj56255::p52::c0, tps62840::p19::c1, icm-42688-p-wj56255::p8::c0, tps62840::p1::c1, icm-42688-p-wj56255::p19::c2 | tps62840::p22::c0, icm-42688-p-wj56255::p8::c0, tps62840::p22::c1, icm-42688-p-wj56255::p8::c5, tps62840::p21::c1 |
| q070 | 0 | 0 | 0 | 0 | tps63020::p11::c2, c2847467-3d-qmc5883p-wj90930::p3::c0, tps63020::p1::c1, c2847467-3d-qmc5883p-wj90930::p15::c0, tps63020::p11::c1 | tps63020::p11::c2, c2847467-3d-qmc5883p-wj90930::p4::c0, tps63020::p11::c1, c2847467-3d-qmc5883p-wj90930::p4::c1, tps63020::p4::c1 |

## 5. 失败题原因（新方案）

- **q051**：v2 full_hit@5=0，gq2/2=False（基线 full_hit@5=1）；缺页 tps62840.pdf p.22（同文档命中页=[23, 23]）
- **q053**：v2 full_hit@5=0，gq2/2=False（基线 full_hit@5=0）；缺页 C963380_电压基准芯片_TL431_规格书_WJ411395.PDF p.3（同文档命中页=[4, 2]）
- **q054**：v2 full_hit@5=0，gq2/2=True（基线 full_hit@5=1）；缺页 Espressif-esp32-s3-wroom-1_wroom-1u.pdf p.19（同文档命中页=[6, 18]）
- **q059**：v2 full_hit@5=0，gq2/2=True（基线 full_hit@5=0）；缺页 C496619_CAN收发器_SIT65HVD230DR_规格书_WJ67749.PDF p.7（同文档命中页=[1, 3]）
- **q060**：v2 full_hit@5=0，gq2/2=False（基线 full_hit@5=0）；缺页 C462641_电流源-恒流源_LT3092ETS8#TRPBF_规格书_WJ334406.PDF p.7（同文档命中页=[13, 5]）；缺页 Solomon-SSD1315.pdf p.29（同文档命中页=[4, 4, 5]）
- **q061**：v2 full_hit@5=0，gq2/2=False（基线 full_hit@5=1）；缺页 tp4056.pdf p.11（同文档命中页=[6, 4]）
- **q065**：v2 full_hit@5=0，gq2/2=False（基线 full_hit@5=0）；缺页 esp32-c3.PDF p.52（同文档命中页=[9, 9]）；错 chunk C2847467_3D磁传感器_QMC5883P_规格书_WJ90930.PDF p.13（gold=['c2847467-3d-qmc5883p-wj90930::p13::c1']，命中=['c2847467-3d-qmc5883p-wj90930::p13::c3', 'c2847467-3d-qmc5883p-wj90930::p13::c2']）
- **q066**：v2 full_hit@5=1，gq2/2=False（基线 full_hit@5=0）；错 chunk Espressif-esp32-s3-wroom-1_wroom-1u.pdf p.21（gold=['espressif-esp32-s3-wroom-1-wroom-1u::p21::c0']，命中=['espressif-esp32-s3-wroom-1-wroom-1u::p21::c1']）
- **q067**：v2 full_hit@5=1，gq2/2=False（基线 full_hit@5=0）；错 chunk ina333.pdf p.16（gold=['ina333::p16::c0']，命中=['ina333::p16::c2']）
- **q068**：v2 full_hit@5=0，gq2/2=False（基线 full_hit@5=1）；缺页 C725791_电池管理_TP4057_规格书_WJ1799239.PDF p.7（同文档命中页=[5, 5]）
- **q069**：v2 full_hit@5=0，gq2/2=False（基线 full_hit@5=0）；缺页 ICM-42688-P_规格书_WJ56255.PDF p.17（同文档命中页=[8, 8]）；缺页 tps62840.pdf p.23（同文档命中页=[22, 22, 21]）
- **q070**：v2 full_hit@5=0，gq2/2=False（基线 full_hit@5=0）；缺页 C2847467_3D磁传感器_QMC5883P_规格书_WJ90930.PDF p.9（同文档命中页=[4, 4]）

## 6. 退化题（基线 full_hit@5=1 → 新方案 0）

- **q051**：基线 top-5=['stm32wb::p127::c1', 'tps62840::p22::c1', 'stm32wb::p166::c2', 'tps62840::p22::c0', 'stm32wb::p166::c1']；新方案 top-5=['stm32wb::p127::c1', 'tps62840::p23::c0', 'stm32wb::p127::c0', 'tps62840::p23::c1', 'stm32wb::p166::c2']
- **q054**：基线 top-5=['espressif-esp32-s3-wroom-1-wroom-1u::p19::c1', 'es8316::p6::c0', 'espressif-esp32-s3-wroom-1-wroom-1u::p19::c0', 'es8316::p3::c1', 'espressif-esp32-s3-wroom-1-wroom-1u::p18::c0']；新方案 top-5=['espressif-esp32-s3-wroom-1-wroom-1u::p6::c0', 'es8316::p6::c0', 'es8316::p6::c1', 'espressif-esp32-s3-wroom-1-wroom-1u::p18::c0', 'es8316::p5::c1']
- **q061**：基线 top-5=['c2827823-at8236-wj308316::p4::c0', 'tp4056::p15::c0', 'c2827823-at8236-wj308316::p3::c0', 'tp4056::p11::c1', 'c2827823-at8236-wj308316::p6::c0']；新方案 top-5=['c2827823-at8236-wj308316::p4::c0', 'tp4056::p6::c0', 'c2827823-at8236-wj308316::p5::c0', 'tp4056::p4::c0', 'c2827823-at8236-wj308316::p6::c0']
- **q068**：基线 top-5=['c784817-lsm6dsrtr-wj00130::p141::c1', 'c725791-tp4057-wj1799239::p10::c0', 'c784817-lsm6dsrtr-wj00130::p15::c6', 'c725791-tp4057-wj1799239::p7::c0', 'c784817-lsm6dsrtr-wj00130::p7::c1']；新方案 top-5=['c784817-lsm6dsrtr-wj00130::p141::c1', 'c725791-tp4057-wj1799239::p5::c0', 'c784817-lsm6dsrtr-wj00130::p141::c0', 'c725791-tp4057-wj1799239::p5::c1', 'c784817-lsm6dsrtr-wj00130::p15::c6']

## 7. 说明

- 本门禁零 LLM 调用；仅检索层对比。基线数字与 H6 `eval_results.jsonl` 的 hits 投影一致。
- 预注册 §1–§6 在实现与运行前写定，本结果只追加到预注册 §7，不改参数/阈值/术语表。
- 非盲/探索性分析：n=20，不做显著性宣称；门禁通过后才执行最小集成与全量 120 题答案评测。
