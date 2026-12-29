# INCREMENTAL_LOW_CLOSE_VWAP_DEV_OOS_01

## 结论

- **status**: PASS
- **veto_reasons**: []
- Paper=NO / Live=NO
- EP Forward 未改（`ep_forward_unchanged=true`）
- 未重跑候选、未重跑基线（`candidate_rerun=false`, `baseline_rerun=false`）

## 冻结规格摘要

| 项 | 定义 |
|---|---|
| 候选 | `LOW_CLOSE_VWAP_DEV_21D_TOP10_EW` |
| 候选表达式 | `-1 * Mean(Abs($close / $vwap - 1), 21)` |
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
| I9 | 基线 lot_violations=fee_missing=negative_cash=non_t1_open=lot_floor_reallocation_violations = 0 |
| I10 | 候选 lot_violations=fee_missing=negative_cash=non_t1_open = 0 |
| I11 | 候选 untradable/target ≤ 0.05 |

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

## 关键数字

| 指标 | 数值 |
|---|---|
| candidate_excess_100k | 0.14235266653245437 |
| baseline_excess_100k | -0.08833736369116985 |
| annual_net_excess_increment_100k | 0.23069003022362422 |
| candidate_excess_200k | 0.1421934647597496 |
| baseline_excess_200k | -0.13670855514741254 |
| annual_net_excess_increment_200k | 0.2789020199071621 |
| candidate_sharpe_100k | 1.1737436922526487 |
| baseline_sharpe_100k | -0.3798843433390218 |
| sharpe_increment_100k | 1.5536280355916705 |
| candidate_sharpe_200k | 1.1444317562272408 |
| baseline_sharpe_200k | -0.4916502519225483 |
| sharpe_increment_200k | 1.636082008149789 |
| sharpe_increment_sum | 3.1897100437414596 |
| baseline_n_rebalance_days | 46 |
| baseline_n_daily_returns | 956 |
| baseline_benchmark_missing_days | 0 |
| candidate_untradable_ratio | 0.0 |

## 来源路径

- 候选（只读，禁止重跑）: `/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/LOW_CLOSE_VWAP_DEV_21D_CSI300_OOS_01`
  - excess: `excess_oos.json`
  - portfolio: `portfolio_oos_100k.json`, `portfolio_oos_200k.json`
  - execution: `execution_report.json`
- 基线 MOM12-1（只读，禁止重跑）: `/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/INCREMENTAL_LOW_VOL_21D_OOS_01`
  - `baseline_portfolio_report_100k.json`, `baseline_portfolio_report_200k.json`
  - 合规字段: `incremental_report.json` → `execution_compliance`

## 缺口 / 不可验证

- `announcement_alignment`: UNVERIFIED（本包不核验公告对齐）
- `l2_field_count`: 0（本包不使用 L2）
- `coverage_used_for_gate`: false（覆盖率未参与本 Gate）
