# 数据源及历史覆盖审计表

| dataset_id | source_name | source_officiality | purchased_start | latest_date | redownload_full_history |
| --- | --- | --- | --- | --- | --- |
| trading_calendar | qlib_cn_data_calendar | ENGINE_READ_LAYER_NOT_EXCHANGE_OFFICIAL_ARCHIVE | 2000-01-04 | 2026-12-25 | NOT_PROBED_THIS_ROUND |
| index_members | purchased_monthly_asof_members | PURCHASED_THIRD_PARTY | 1991-04-30 | 2026-12-11 | UNAVAILABLE_AUTO_DOCUMENTED |
| index_weights | purchased_weight_snapshots | PURCHASED_THIRD_PARTY | 2005-04-29 | 2026-12-11 | UNAVAILABLE_AUTO_DOCUMENTED |
| index_adjustment_announce_events | UNKNOWN | UNKNOWN | UNAVAILABLE | UNAVAILABLE | NOT_PROBED_THIS_ROUND |
| index_adjustment_effective_events | UNKNOWN | UNKNOWN | UNAVAILABLE | UNAVAILABLE | NOT_PROBED_THIS_ROUND |
| index_399101_members | purchased_monthly_asof_members | PURCHASED_THIRD_PARTY | 2005-12-30 | 2026-12-11 | HISTORICAL_DAILY_UNAVAILABLE_PRIOR_PROBE |
| astock_fundamentals_income | purchased_per_stock_statements | PURCHASED_THIRD_PARTY | 2014-03-31 | 2026-10-30 | NOT_PROBED_THIS_ROUND |
| astock_fundamentals_balance | purchased_per_stock_statements | PURCHASED_THIRD_PARTY | 2014-03-31 | 2026-10-30 | NOT_PROBED_THIS_ROUND |
| astock_fundamentals_cashflow | purchased_per_stock_statements | PURCHASED_THIRD_PARTY | 2014-03-31 | 2026-10-30 | NOT_PROBED_THIS_ROUND |
| astock_fundamentals_disclosure_ledger | purchased_disclosure_ledger | PURCHASED_THIRD_PARTY | 2014-04-09 | 2026-10-30 | NOT_PROBED_THIS_ROUND |
| financial_restatement_events | em_notice + csmar_correct_declare + csmar wide table | MIXED_PURCHASED_AND_VENDOR_NOTICE | fund_announce present; dedicated table UNAV | 2026-11-14 | NOT_PROBED_THIS_ROUND |
| fund_announce | em_notice 566903; csmar_correct_declare 14647 | VENDOR_NOTICE_NOT_EXCHANGE_OFFICIAL_ARCHIVE | UNKNOWN | 2026-11-14 | NOT_PROBED_THIS_ROUND |
| fund_pit | pit_long_table_available_time | DERIVED_OR_STAGED_FROM_PURCHASED_AND_NOTICE | metrics/by_year present | 2026-06-06 | NOT_PROBED_THIS_ROUND |
| astock_suspend_history | purchased_unadjusted_panel | PURCHASED_THIRD_PARTY | 2000-01-04 | 2026-11-12 | NOT_PROBED_THIS_ROUND |
| astock_st_history | purchased_security_master | PURCHASED_THIRD_PARTY | UNAVAILABLE | current_master_only | NOT_PROBED_THIS_ROUND |
| astock_delist_history | purchased_security_master | PURCHASED_THIRD_PARTY | UNKNOWN | list_date_max 2026-10-22 | NOT_PROBED_THIS_ROUND |
| name_changes | purchased_name_changes | PURCHASED_THIRD_PARTY | UNKNOWN | 2026-10-29 | NOT_PROBED_THIS_ROUND |
| astock_share_capital_history | purchased_unadjusted_panel | PURCHASED_THIRD_PARTY | 2000-01-04 | 2026-11-12 | NOT_PROBED_THIS_ROUND |
| etf_nav_share_scale | standalone_nav_share_table | PURCHASED_THIRD_PARTY | 2001-08-29 | 2026-11-09 | UNAVAILABLE_AUTO_DOCUMENTED |
| etf_adj_factor | standalone_table_through_20261023 | PURCHASED_THIRD_PARTY | 2010-01-04 | 2026-10-23 | UNAVAILABLE_AUTO_AFTER_STANDALONE_END |
| etf_auction | purchased_auction_parquet | PURCHASED_THIRD_PARTY | 2010-01-04 | 2026-11-30 | UNAVAILABLE_AUTO_DOCUMENTED |
| industry_members_history | purchased_monthly_asof_members | PURCHASED_THIRD_PARTY | depends_on_index | 2026-12-11 | UNAVAILABLE_AUTO_DOCUMENTED |
| industry_weights_history | purchased_weight_snapshots | PURCHASED_THIRD_PARTY | depends_on_index | index_weights asof_max 2026-12-11 | UNAVAILABLE_AUTO_DOCUMENTED |
| macro_vintages | UNKNOWN | UNKNOWN | UNAVAILABLE | UNAVAILABLE | NOT_PROBED_THIS_ROUND |
| index_futures_daily | UNKNOWN | UNKNOWN | UNAVAILABLE | UNAVAILABLE | NOT_PROBED_THIS_ROUND |
| options_daily | UNKNOWN | UNKNOWN | UNAVAILABLE | UNAVAILABLE | NOT_PROBED_THIS_ROUND |
| industry_index_daily_sw | UNKNOWN | UNKNOWN | UNAVAILABLE | related 4 indexes last 2026-12-25 | NOT_PROBED_THIS_ROUND |
| industry_index_daily_citic | UNKNOWN | UNKNOWN | UNAVAILABLE | UNAVAILABLE | NOT_PROBED_THIS_ROUND |
| industry_index_daily_csi_cnindex_sz | purchased_index_daily | PURCHASED_THIRD_PARTY | varies; earliest among named set 2009-07-03 | 2026-12-25 | NOT_PROBED_THIS_ROUND |
| index_daily | purchased_index_daily | PURCHASED_THIRD_PARTY | 2005-01-04 | 2026-12-25 | NOT_PROBED_THIS_ROUND |
| etf_raw_daily | purchased_unadjusted_ohlc | PURCHASED_THIRD_PARTY | 2010-01-04 | 2026-12-11 | NOT_PROBED_THIS_ROUND |
| astock_daily | purchased_unadjusted_panel | PURCHASED_THIRD_PARTY | 2000-01-04 | 2026-11-12 | NOT_PROBED_THIS_ROUND |
| security_master | purchased_security_master | PURCHASED_THIRD_PARTY | UNKNOWN | list_date_max 2026-10-22 | NOT_PROBED_THIS_ROUND |
| etf_basic | purchased_etf_basic | PURCHASED_THIRD_PARTY | list_date_min 20050223 | list_date_max 20260902 | NOT_PROBED_THIS_ROUND |
| fund_industry_map | purchased_or_staged_industry_map | UNKNOWN | 1990-12-31 | 2025-03-31 | NOT_PROBED_THIS_ROUND |
| csmar_quarterly_merged | purchased_csmar_raw_and_wide_table | PURCHASED_CSMAR_VIP | 不可验证 | 不可验证 | UNAVAILABLE_AUTO |

覆盖缺口详见 JSON。本轮真实 API 请求 = 0，重新下载完整历史除既有文档外一律 NOT_PROBED_THIS_ROUND。
