# DIAG_2025_PANEL_CLOSE_VWAP_DEV_01

## 说明
- 诊断年：2025；只做分年诊断完整性，**诊断 PASS ≠ 交易资格**。
- Paper=NO，Live=NO；未开组合/切换/Forward。
- Forward 未改：True
- COST_V1：T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；5bp min5；印花税切点。

## 候选池（冻结 8）

| ID | 表达式 |
|---|---|
| A | `-1 * Mean(Abs($close / $vwap - 1), 21)` |
| B | `-1 * Std($open / Ref($close, 1) - 1, 21)` |
| C | `-1 * Std(Min($close / Ref($close, 1) - 1, 0), 21)` |
| D | `-1 * Std($close / $open - 1, 21)` |
| E | `-1 * Mean(($high - $low) / $close, 21)` |
| F | `-1 * Mean(($high - $close) / $close, 21)` |
| G | `-1 * Std($high / $low - 1, 21)` |
| H | `Ref($close,21)/Ref($close,252)-1` |

## 关键数字摘要（2025）

| ID | excess_100k | excess_200k | RankIC mean | RankIC NW t | corr vs A | n_common |
|---|---:|---:|---:|---:|---:|---:|
| A | -10.8685% | -10.9536% | 0.000707 | 0.010 | 1.0000 | 243 |
| B | -18.4593% | -19.1992% | -0.023138 | -0.350 | 0.7560 | 243 |
| C | -20.5276% | -20.6919% | -0.020360 | -0.332 | 0.7794 | 243 |
| D | -12.1017% | -12.7327% | -0.010137 | -0.145 | 0.8888 | 243 |
| E | -15.0370% | -15.6171% | 0.003968 | 0.056 | 0.8923 | 243 |
| F | -15.1842% | -15.3596% | -0.002484 | -0.037 | 0.8072 | 243 |
| G | -14.1696% | -14.6258% | 0.015869 | 0.230 | 0.8665 | 243 |
| H | -15.1453% | -20.0103% | 0.012754 | 0.297 | 0.1606 | 243 |

## 影子 A 63 日超额（仅报告）

- n_records / n_non_null: 12 / 12
- min / max / mean: -0.1368219014956974 / 0.07415068591768481 / -0.002285455696594376
- positive_ratio: 0.5833333333333334
- nonpositive_ratio: 0.4166666666666667

## Gate（诊断完整性）

- status: **PASS**
- veto_reasons: []

| Check | 含义 | 结果 |
|---|---|---|
| D1 | 八候选两档年化净超额有值 | True |
| D2 | 八候选 IC/RankIC mean 与 NW t 有值 | True |
| D3 | 两档 n_daily_returns==243 | True |
| D4 | 与 A 的 corr 有值且共同日==243 | True |
| D5 | benchmark_missing==0 | True |
| D6 | 执行合规（lot/fee/cash/T+1） | True |
| D7 | shadowA 逐日非空且条数==调仓日数(12) | True |
| D8 | 必落盘 JSON/REPORT 完整 | True |
| D9 | l2_field_count==0 | True |
| D10 | Forward 未改且 candidate_ids=[A..H] | True |

## 执行汇总

- lot_violations: 0
- fee_missing_count: 0
- negative_cash_days: 0
- non_t1_open_trades: 0
- tradable_target_ratio: 1.0
- n_rebalance_days_2025: 12
- n_trading_days_2025: 243

