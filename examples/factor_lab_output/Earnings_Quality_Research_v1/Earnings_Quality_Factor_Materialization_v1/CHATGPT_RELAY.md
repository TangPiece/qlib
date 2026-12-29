【Cursor 执行完成回传】Earnings_Quality_Factor_Materialization_v1

parent: Earnings_Quality_Research_v1
status: FAIL
Paper: NO
Live: NO
IC computed: false
Spec: Earnings_Quality_Factor_Spec_v1 = FROZEN（公式/窗口/阈值未改）
Forward / Quant_Model_Research_v2 / Ridge CLOSED / 2027: 本 worker 未修改

Authorizations exercised: factor_calculation=YES; data_quality_audit=YES;
IC/returns/training/backtest/search/composite/paper/live=NO

Factor statuses:
- eq_accruals_ratio: DATA_COVERAGE_FAIL; full_mean=0.8477305854050341; daily_median=0.8866666666666667; daily_p10=0.7766666666666666; ind_year=0.8560428754430024; blocker=DATA_COVERAGE_FAIL
  coverage_by_year_worst3: 2010:mean=0.328, 2011:mean=0.680, 2008:mean=0.761
- eq_ocf_to_net_profit: DATA_COVERAGE_FAIL; full_mean=0.8090600635776938; daily_median=0.84; daily_p10=0.7433333333333333; ind_year=0.809012249903751; blocker=DATA_COVERAGE_FAIL
  coverage_by_year_worst3: 2010:mean=0.319, 2011:mean=0.663, 2008:mean=0.743
- eq_net_profit_yoy: DATA_COVERAGE_FAIL; full_mean=0.8344627917409069; daily_median=0.84; daily_p10=0.76; ind_year=0.8240052872653144; blocker=DATA_COVERAGE_FAIL
  coverage_by_year_worst3: 2007:mean=0.734, 2008:mean=0.745, 2009:mean=0.773
- eq_earnings_persistence: DATA_COVERAGE_FAIL; full_mean=0.8480069090602573; daily_median=0.88; daily_p10=0.77; ind_year=0.8529899972125767; blocker=DATA_COVERAGE_FAIL
  coverage_by_year_worst3: 2010:mean=0.461, 2008:mean=0.758, 2009:mean=0.767

Coverage fail root cause (fact): under strict available_time<=KT, many names show INCOMPUTABLE_TTM_GAP when FY/prior quarters only appear via late restatements; as-of then points at latest incomputable filing (no silent carry-forward / end-assets fallback).
Frozen thresholds NOT lowered.

PIT/revision:
- available_time_present=PASS
- available_time_nonnull_rate_among_non_missing_announce=1.0
- missing_announce_row_rate=0.06535609587859977
- wall_clock_precision=PARTIAL
- restatement_visible_replay=PASS
- restatement_groups_checked=0
- violations=0

Anomaly summary:
{"duplicate_keys": 0, "value_inf": 0, "announce_before_period_end_n": 548, "abs_value_gt5_n": 48762, "ni_ttm_abs_median": 126985898.1, "unit_cny_yuan_plausible": true, "reason_code_top": {"": 420781, "OK": 209067, "NORMAL_GROWTH": 169280, "INCOMPUTABLE_TTM_GAP": 81156, "MISSING_ANNOUNCE": 77316, "INSUFFICIENT_HISTORY": 61177, "NEGATIVE_NI": 37306, "CONTINUED_LOSS": 25840, "MISSING_LAG_SQ": 22713, "PROFIT_TO_LOSS": 22308, "INCOMPUTABLE_SQ_DIFF": 18093, "LOSS_TO_PROFIT": 17976, "INCOMPUTABLE_AVG_ASSETS": 11470, "HISTORY_GAP": 6176, "NEAR_ZERO_NI": 2113, "LOW_BASE": 210, "INCOMPUTABLE_ASSET_FLOOR": 14}}

Persistence pair diagnostics:
{"n_rows": 295749, "regression_status_counts": {"INCOMPUTABLE": 86682, "OK": 209067}, "incomputable_reason_counts": {"MISSING_ANNOUNCE": 19329, "INSUFFICIENT_HISTORY": 61177, "": 209067, "HISTORY_GAP": 6176}, "n_valid_pairs_describe": {"min": 0, "p50": 11.0, "mean": 8.222421715711635, "max": 11}}

Observation summary:
{"eq_accruals_ratio": {"n_rows_latest": 295749, "n_finite": 230100, "n_main_ranking": 230100, "period_min": "1990-12-31", "period_max": "2026-03-31", "available_min": "1900-01-01 16:00:00+00:00", "available_max": "2026-06-06 16:00:00+00:00"}, "eq_ocf_to_net_profit": {"n_rows_latest": 295749, "n_finite": 227987, "n_main_ranking": 190681, "period_min": "1990-12-31", "period_max": "2026-03-31", "available_min": "1900-01-01 16:00:00+00:00", "available_max": "2026-06-06 16:00:00+00:00"}, "eq_net_profit_yoy": {"n_rows_latest": 295749, "n_finite": 235614, "n_main_ranking": 169280, "period_min": "1990-12-31", "period_max": "2026-03-31", "available_min": "1900-01-01 16:00:00+00:00", "available_max": "2026-06-06 16:00:00+00:00"}, "eq_earnings_persistence": {"n_rows_latest": 295749, "n_finite": 209067, "n_main_ranking": 209067, "period_min": "1990-12-31", "period_max": "2026-03-31", "available_min": "1900-01-01 16:00:00+00:00", "available_max": "2026-06-06 16:00:00+00:00"}}

Coverage thresholds (frozen): full_mean>=0.90; daily_median>=0.90; daily_p10>=0.85; valid_industry_year>=0.70 (group n>=10). Fail code=DATA_COVERAGE_FAIL.

size_bucket_basis=TOTAL_ASSETS_PROXY_CIRC_MV_UNAVAILABLE (explicit; circulating MV not verified).
No silent end-assets fallback. No rho substitute when incomputable.
Waiting for ChatGPT review.