# Week 8 难例集预检报告（无 LLM）

> 只验证难例集本身是否自洽，**不是**消融结果。

- 用例数：20
- 基础检查：100 项，失败 0
- 难例元数据：22 项，失败 0

## 基础检查

| 用例 | 检查 | 结果 | 说明 |
|---|---|---|---|
| hard01 | label | PASS |  |
| hard01 | leak | PASS |  |
| hard01 | log | PASS | 6 lines |
| hard01 | kb | PASS | KB-105 at rank 1 |
| hard01 | frames | PASS | no frame expected (n/a) |
| hard02 | label | PASS |  |
| hard02 | leak | PASS |  |
| hard02 | log | PASS | 6 lines |
| hard02 | kb | PASS | KB-104 at rank 2 |
| hard02 | frames | PASS | no frame expected (n/a) |
| hard03 | label | PASS |  |
| hard03 | leak | PASS |  |
| hard03 | log | PASS | 6 lines |
| hard03 | kb | PASS | KB-111 at rank 1 |
| hard03 | frames | PASS | no frame expected (n/a) |
| hard04 | label | PASS |  |
| hard04 | leak | PASS |  |
| hard04 | log | PASS | 6 lines |
| hard04 | kb | PASS | KB-112 at rank 1 |
| hard04 | frames | PASS | no frame expected (n/a) |
| hard05 | label | PASS |  |
| hard05 | leak | PASS |  |
| hard05 | log | PASS | 6 lines |
| hard05 | kb | PASS | KB-113 at rank 1 |
| hard05 | frames | PASS | no frame expected (n/a) |
| hard06 | label | PASS |  |
| hard06 | leak | PASS |  |
| hard06 | log | PASS | 6 lines |
| hard06 | kb | PASS | KB-107 at rank 1 |
| hard06 | frames | PASS | no frame expected (n/a) |
| hard07 | label | PASS |  |
| hard07 | leak | PASS |  |
| hard07 | log | PASS | 6 lines |
| hard07 | kb | PASS | KB-108 at rank 1 |
| hard07 | frames | PASS | no frame expected (n/a) |
| hard08 | label | PASS |  |
| hard08 | leak | PASS |  |
| hard08 | log | PASS | 6 lines |
| hard08 | kb | PASS | KB-109 at rank 1 |
| hard08 | frames | PASS | no frame expected (n/a) |
| hard09 | label | PASS |  |
| hard09 | leak | PASS |  |
| hard09 | log | PASS | 6 lines |
| hard09 | kb | PASS | KB-110 at rank 1 |
| hard09 | frames | PASS | no frame expected (n/a) |
| hard10 | label | PASS |  |
| hard10 | leak | PASS |  |
| hard10 | log | PASS | 6 lines |
| hard10 | kb | PASS | KB-115 at rank 2 |
| hard10 | frames | PASS | no frame expected (n/a) |
| hard11 | label | PASS |  |
| hard11 | leak | PASS |  |
| hard11 | log | PASS | 6 lines |
| hard11 | kb | PASS | KB-101 at rank 1 |
| hard11 | frames | PASS | no frame expected (n/a) |
| hard12 | label | PASS |  |
| hard12 | leak | PASS |  |
| hard12 | log | PASS | 6 lines |
| hard12 | kb | PASS | KB-116 at rank 1 |
| hard12 | frames | PASS | no frame expected (n/a) |
| hard13 | label | PASS | refusal case |
| hard13 | leak | PASS | no keywords to leak |
| hard13 | log | PASS | 5 lines |
| hard13 | kb | PASS | no KB expected (acceptable) |
| hard13 | frames | PASS | no frame expected (n/a) |
| hard14 | label | PASS | refusal case |
| hard14 | leak | PASS | no keywords to leak |
| hard14 | log | PASS | 5 lines |
| hard14 | kb | PASS | no KB expected (acceptable) |
| hard14 | frames | PASS | no frame expected (n/a) |
| hard15 | label | PASS | refusal case |
| hard15 | leak | PASS | no keywords to leak |
| hard15 | log | PASS | 5 lines |
| hard15 | kb | PASS | no KB expected (acceptable) |
| hard15 | frames | PASS | no frame expected (n/a) |
| hard16 | label | PASS | refusal case |
| hard16 | leak | PASS | no keywords to leak |
| hard16 | log | PASS | 5 lines |
| hard16 | kb | PASS | no KB expected (acceptable) |
| hard16 | frames | PASS | no frame expected (n/a) |
| hard17 | label | PASS |  |
| hard17 | leak | PASS |  |
| hard17 | log | PASS | 6 lines |
| hard17 | kb | PASS | KB-111 at rank 1 |
| hard17 | frames | PASS | no frame expected (n/a) |
| hard18 | label | PASS |  |
| hard18 | leak | PASS | exempted: ['erase'] (erase is the topic word, not the answer: the graded answer is the erase-duration vs watchdog relation, and the KB-107 gate carries attribution) |
| hard18 | log | PASS | 6 lines |
| hard18 | kb | PASS | KB-107 at rank 1 |
| hard18 | frames | PASS | no frame expected (n/a) |
| hard19 | label | PASS | refusal case |
| hard19 | leak | PASS | no keywords to leak |
| hard19 | log | PASS | 5 lines |
| hard19 | kb | PASS | no KB expected (acceptable) |
| hard19 | frames | PASS | no frame expected (n/a) |
| hard20 | label | PASS | refusal case |
| hard20 | leak | PASS | no keywords to leak |
| hard20 | log | PASS | 5 lines |
| hard20 | kb | PASS | no KB expected (acceptable) |
| hard20 | frames | PASS | no frame expected (n/a) |

## 难例元数据

| 检查 | 结果 | 说明 |
|---|---|---|
| hard01/discriminator | PASS | VDDA is 3.30 V and the buffer is enabled with the external reference selected, so the ADC is configured; only the ref+ source is dead. |
| hard02/discriminator | PASS | The id register reads 0x9F instead of 0x4F, a one-bit shift; a corrupt payload check would not shift the id. |
| hard03/discriminator | PASS | CNT increments, so the timer clock is present; PA6 AFR = 0 means the pin is not muxed to the timer. |
| hard04/discriminator | PASS | Bit-rate error is 0.08% and framing/parity errors are 0; ORE is set and the handler blocks for 1.8 ms against a 10.8 us byte time. |
| hard05/discriminator | PASS | The oscillator runs 61 ppm fast; the fitted load caps are 3 pF each (about 1.5 pF in series) against a 6 pF crystal specification. Startup is not involved. |
| hard06/discriminator | PASS | Unlock and clock are fine; WRP bit 7 is set. BSY staying high is the stall, not a controller timeout. |
| hard07/discriminator | PASS | 120 ohm across the pair means a single terminator; a correctly terminated bus reads 60 ohm. |
| hard08/discriminator | PASS | VBUS and the 48 MHz PHY clock are fine; D+ is low and the pull-up control bit is 0. |
| hard09/discriminator | PASS | BFAR and SP sit at the top of the RAM region and the task has 8 bytes left; a corrupt image would not track the task stack. |
| hard10/discriminator | PASS | HSE ready stays 0 for 500 ms on every attempt; the watchdog reset is the downstream symptom. |
| hard11/discriminator | PASS | 0x1A is exactly the check over header plus payload; the bytes are intact, so this is coverage rather than corruption. |
| hard12/discriminator | PASS | PA6 is muxed to AF2 and CEN is set, but CNT never moves and APB1ENR bit 1 is 0; a pin conflict would still let the counter run. |
| hard13/insufficient | PASS | No pull-up, capacitance, or scope data; an absent device, a wrong address, and a dead bus are indistinguishable. |
| hard14/insufficient | PASS | Watchdog, brownout, and pin reset all look identical without a reset-cause register or rail trace. |
| hard15/insufficient | PASS | An absent device, a wrong clock edge, and a stuck-high data line all read as 0xFF. |
| hard16/insufficient | PASS | Unlock failure, clock, protection, and worn sectors are indistinguishable without the status register. |
| hard17/discriminator | PASS | SCL and SDA both idle high on the pull-ups while PB6/PB7 are plain GPIO inputs with AFR = 0; an address or wiring fault would not leave the pins un-muxed. |
| hard18/discriminator | PASS | Erase duration (4.2 s) exceeds the watchdog timeout (2.0 s); the reset is the downstream symptom. |
| hard19/insufficient | PASS | Baud mismatch, missing termination, and a wiring fault all produce bus-off; no electrical data was captured. |
| hard20/insufficient | PASS | A drifting sensor, a drifting reference, and a temperature coefficient in the input network look identical without a reference measurement. |
| unique-ids | PASS | 20 unique ids |
| mix | PASS | 14 diagnosable + 6 refusal |

## 这能证明什么、不能证明什么

**能证明**：

- 期望关键词没有出现在日志或 symptom 里（抄写拿不到分）。
- 每个可诊断用例的 `root_cause` 都能通过自己的关键词。
- 期望 KB 能在 top-3 内检索到。
- 每个可诊断用例都写明了排除干扰项的判别证据。

**不能证明**：

- 基线模型一定做不对（难度只能靠真实运行验证）。
- 判别证据在真实设备上一定成立（日志是合成的）。
