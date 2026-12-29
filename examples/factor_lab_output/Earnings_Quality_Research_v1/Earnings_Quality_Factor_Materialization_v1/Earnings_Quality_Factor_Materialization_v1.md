# Earnings_Quality_Factor_Materialization_v1

- parent: `Earnings_Quality_Research_v1`
- status: **FAIL**
- generated_at_utc: 2026-12-08T16:57:44.440063+00:00
- Paper=NO / Live=NO
- IC computed: **false**
- Spec: Earnings_Quality_Factor_Spec_v1 = FROZEN

## 授权边界

- 已授权：因子计算、数据质量验收
- 未授权：IC / RankIC / ICIR、分层收益、因子收益回测、综合评分、训练、搜参、Paper/Live

## 因子状态

| factor_id | status | full_mean | daily_median | daily_p10 | ind_year | blocker |
|---|---|---|---|---|---|---|
| eq_accruals_ratio | DATA_COVERAGE_FAIL | 0.8477 | 0.8867 | 0.7767 | 0.8560428754430024 | DATA_COVERAGE_FAIL |
| eq_ocf_to_net_profit | DATA_COVERAGE_FAIL | 0.8091 | 0.8400 | 0.7433 | 0.809012249903751 | DATA_COVERAGE_FAIL |
| eq_net_profit_yoy | DATA_COVERAGE_FAIL | 0.8345 | 0.8400 | 0.7600 | 0.8240052872653144 | DATA_COVERAGE_FAIL |
| eq_earnings_persistence | DATA_COVERAGE_FAIL | 0.8480 | 0.8800 | 0.7700 | 0.8529899972125767 | DATA_COVERAGE_FAIL |

## PIT / 修订审计

- available_time_present: PASS
- wall_clock_precision: PARTIAL (PARTIAL expected)
- restatement_visible_replay: PASS
- restatement_groups_checked: 0
- restatement_time_order_violations: 0

## 异常摘要

```json
{
  "duplicate_keys": 0,
  "value_inf": 0,
  "announce_before_period_end_n": 548,
  "abs_value_gt5_n": 48762,
  "ni_ttm_abs_median": 126985898.1,
  "unit_cny_yuan_plausible": true,
  "reason_code_top": {
    "": 420781,
    "OK": 209067,
    "NORMAL_GROWTH": 169280,
    "INCOMPUTABLE_TTM_GAP": 81156,
    "MISSING_ANNOUNCE": 77316,
    "INSUFFICIENT_HISTORY": 61177,
    "NEGATIVE_NI": 37306,
    "CONTINUED_LOSS": 25840,
    "MISSING_LAG_SQ": 22713,
    "PROFIT_TO_LOSS": 22308,
    "INCOMPUTABLE_SQ_DIFF": 18093,
    "LOSS_TO_PROFIT": 17976,
    "INCOMPUTABLE_AVG_ASSETS": 11470,
    "HISTORY_GAP": 6176,
    "NEAR_ZERO_NI": 2113,
    "LOW_BASE": 210,
    "INCOMPUTABLE_ASSET_FLOOR": 14
  }
}
```

## Persistence 配对

```json
{
  "n_rows": 295749,
  "regression_status_counts": {
    "INCOMPUTABLE": 86682,
    "OK": 209067
  },
  "incomputable_reason_counts": {
    "MISSING_ANNOUNCE": 19329,
    "INSUFFICIENT_HISTORY": 61177,
    "": 209067,
    "HISTORY_GAP": 6176
  },
  "n_valid_pairs_describe": {
    "min": 0,
    "p50": 11.0,
    "mean": 8.222421715711635,
    "max": 11
  }
}
```

## 观测层摘要

```json
{
  "eq_accruals_ratio": {
    "n_rows_latest": 295749,
    "n_finite": 230100,
    "n_main_ranking": 230100,
    "period_min": "1990-12-31",
    "period_max": "2026-03-31",
    "available_min": "1900-01-01 16:00:00+00:00",
    "available_max": "2026-06-06 16:00:00+00:00"
  },
  "eq_ocf_to_net_profit": {
    "n_rows_latest": 295749,
    "n_finite": 227987,
    "n_main_ranking": 190681,
    "period_min": "1990-12-31",
    "period_max": "2026-03-31",
    "available_min": "1900-01-01 16:00:00+00:00",
    "available_max": "2026-06-06 16:00:00+00:00"
  },
  "eq_net_profit_yoy": {
    "n_rows_latest": 295749,
    "n_finite": 235614,
    "n_main_ranking": 169280,
    "period_min": "1990-12-31",
    "period_max": "2026-03-31",
    "available_min": "1900-01-01 16:00:00+00:00",
    "available_max": "2026-06-06 16:00:00+00:00"
  },
  "eq_earnings_persistence": {
    "n_rows_latest": 295749,
    "n_finite": 209067,
    "n_main_ranking": 209067,
    "period_min": "1990-12-31",
    "period_max": "2026-03-31",
    "available_min": "1900-01-01 16:00:00+00:00",
    "available_max": "2026-06-06 16:00:00+00:00"
  }
}
```

## 产物

- `CHATGPT_RELAY.md` (3617 bytes)
- `Earnings_Quality_Factor_Materialization_v1.md` (5898 bytes)
- `REPORT.md` (5898 bytes)
- `WORKER_RETURN.json` (2725 bytes)
- `_pre_integrity.json` (1101 bytes)
- `_run_log.txt` (5600 bytes)
- `anomaly_counts.json` (695 bytes)
- `anomaly_detail_sample_eq_accruals_ratio.csv` (332224 bytes)
- `anomaly_detail_sample_eq_earnings_persistence.csv` (352336 bytes)
- `anomaly_detail_sample_eq_net_profit_yoy.csv` (382658 bytes)
- `anomaly_detail_sample_eq_ocf_to_net_profit.csv` (363892 bytes)
- `compute_config.json` (1883 bytes)
- `coverage_by_year_eq_accruals_ratio.csv` (1326 bytes)
- `coverage_by_year_eq_earnings_persistence.csv` (1373 bytes)
- `coverage_by_year_eq_net_profit_yoy.csv` (1408 bytes)
- `coverage_by_year_eq_ocf_to_net_profit.csv` (1439 bytes)
- `coverage_daily_all_factors.csv` (991060 bytes)
- `coverage_daily_eq_accruals_ratio.csv` (236265 bytes)
- `coverage_daily_eq_earnings_persistence.csv` (264994 bytes)
- `coverage_daily_eq_net_profit_yoy.csv` (235967 bytes)
- `coverage_daily_eq_ocf_to_net_profit.csv` (253987 bytes)
- `coverage_eq_accruals_ratio.json` (6137 bytes)
- `coverage_eq_earnings_persistence.json` (6117 bytes)
- `coverage_eq_net_profit_yoy.json` (6612 bytes)
- `coverage_eq_ocf_to_net_profit.json` (6445 bytes)
- `coverage_industry_year_eq_accruals_ratio.csv` (50745 bytes)
- `coverage_industry_year_eq_earnings_persistence.csv` (50083 bytes)
- `coverage_industry_year_eq_net_profit_yoy.csv` (53126 bytes)
- `coverage_industry_year_eq_ocf_to_net_profit.csv` (52038 bytes)
- `eq_accruals_ratio_latest.csv` (66295312 bytes)
- `eq_earnings_persistence_latest.csv` (62433904 bytes)
- `eq_net_profit_yoy_latest.csv` (62678704 bytes)
- `eq_ocf_to_net_profit_latest.csv` (64219033 bytes)
- `factors_observations_all_revisions.parquet` (31509431 bytes)
- `factors_observations_latest_revision.parquet` (30994060 bytes)
- `gate.json` (29323 bytes)
- `missing_announce_slices_eq_accruals_ratio.csv` (4786 bytes)
- `missing_announce_slices_eq_earnings_persistence.csv` (4786 bytes)
- `missing_announce_slices_eq_net_profit_yoy.csv` (4786 bytes)
- `missing_announce_slices_eq_ocf_to_net_profit.csv` (4786 bytes)
- `persistence_pair_diagnostics.json` (359 bytes)
- `pit_revision_audit.json` (798 bytes)
- `run_earnings_quality_factor_materialization_v1.py` (65044 bytes)
- `sha256sums.json` (6581 bytes)

## 保护包完整性

- match: True

## 备注

- size_bucket：流通市值序列不可验证，使用 total_assets/avg_total_assets 代理并显式标记。
- 覆盖率分子 = 主排序硬门槛合格且有限值（OCF/NI 仅正 NI 合格；YoY 仅 NORMAL_GROWTH；Persistence 仅 regression_status=OK）。
- 未修改冻结公式/窗口/阈值；未静默期末资产退化；ρ 不可计算无替代。
