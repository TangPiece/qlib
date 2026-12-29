# INCREMENTAL_REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_OOS_01

## 结论

- **status**: PASS
- **veto_reasons**: []
- Paper=NO / Live=NO
- EP Forward 未改（`ep_forward_unchanged=true`）
- 未重跑候选、未重跑基线（`candidate_rerun=false`, `baseline_rerun=false`）

## 冻结规格摘要

| 项 | 定义 |
|---|---|
| 候选 | `REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_TOP10_EW` |
| 候选表达式 A | `-1 * Mean(Abs($close / $vwap - 1), 21)` |
| 候选表达式 B | `$vwap / Ref($vwap, 21) - 1` |
| 基线 | `BASELINE_V1 = MOM12-1` |
| 基线表达式 | `Ref($close,21)/Ref($close,252)-1` |
| 计算模式 | 只读冻结 JSON 机械差分；不重算日收益/净值/IC；不成交 |

## Gate 标准（机械，任一不满足 → FAIL）

| Gate | 标准 |
|---|---|
| I1 | excess_increment_100k > 0 |
| I2 | excess_increment_200k > 0 |
| I3 | sharpe_increment_100k ≥ 0 |
| I4 | sharpe_increment_200k ≥ 0 |
| I5 | sharpe_increment_sum > 0 |
| I6 | baseline_n_rebalance_days = 46 |
| I7 | baseline_n_daily_returns = 956 |
| I8 | baseline_benchmark_missing_days = 0 |
| I9 | 基线 lot/fee/neg_cash/non_t1/lot_floor_reallocation = 0 |
| I10 | 候选 lot/fee/neg_cash/non_t1 = 0 |
| I11 | 候选 untradable/target ≤ 0.05 |
| I12 | 两档报告字段完整无无原因 null |
| I13 | candidate_rerun=false 且 baseline_rerun=false |
| I14 | coverage_used_for_gate=false；announcement_alignment=UNVERIFIED；l2_field_count=0 |

## Gate 结果

| Gate | 通过 |
|---|---|
| I1 | True |
| I2 | True |
| I3 | True |
| I4 | True |
| I5 | True |
| I6 | True |
| I7 | True |
| I8 | True |
| I9 | True |
| I10 | True |
| I11 | True |
| I12 | True |
| I13 | True |
| I14 | True |

## 关键数字

| 指标 | 数值 |
|---|---|
| candidate_excess_100k | 0.1875023633249 |
| baseline_excess_100k | -0.08833736369116985 |
| annual_net_excess_increment_100k | 0.27583972701606985 |
| candidate_excess_200k | 0.18309131448920812 |
| baseline_excess_200k | -0.13670855514741254 |
| annual_net_excess_increment_200k | 0.31979986963662066 |
| candidate_sharpe_100k | 0.9518488232635982 |
| baseline_sharpe_100k | -0.3798843433390218 |
| sharpe_increment_100k | 1.33173316660262 |
| candidate_sharpe_200k | 0.8681610715139586 |
| baseline_sharpe_200k | -0.4916502519225483 |
| sharpe_increment_200k | 1.359811323436507 |
| sharpe_increment_sum | 2.691544490039127 |
| baseline_n_rebalance_days | 46 |
| baseline_n_daily_returns | 956 |
| baseline_benchmark_missing_days | 0 |
| candidate_untradable_ratio | 0.0 |

## yearly / switch（只报告，不参与 Gate）

- switch_count: 12
- a_periods / b_periods / n_decisions: 34 / 12 / 46
- switch_dates: ['2023-02-08', '2023-05-12', '2024-05-28', '2024-06-27', '2025-02-07', '2025-03-10', '2025-05-13', '2025-06-12', '2025-07-11', '2025-11-14', '2026-01-15', '2026-03-24']
- yearly_net_excess_100k: {"2023": 0.12786702298263775, "2024": 0.16001725084447327, "2025": 0.40777727617029025, "2026": 0.10625396372243501}
- yearly_net_excess_200k: {"2023": 0.10640508000416826, "2024": 0.1487770529794794, "2025": 0.442536753306211, "2026": 0.1000110998297048}
- yearly_n_days_100k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}
- yearly_n_days_200k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}

## 来源路径（本地备忘）

- 候选（只读，禁止重跑）: `/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01`
- 基线 MOM12-1（只读，禁止重跑）: `/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/INCREMENTAL_LOW_VOL_21D_OOS_01`

## 缺口 / 不可验证

- `announcement_alignment`: UNVERIFIED（本包不核验公告对齐）
- `l2_field_count`: 0（本包不使用 L2）
- `coverage_used_for_gate`: false（覆盖率未参与本 Gate）
