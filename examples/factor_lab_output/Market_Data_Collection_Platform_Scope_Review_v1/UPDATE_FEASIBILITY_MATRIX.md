# 自动更新 / 手动更新可行性矩阵

当前全部条目的 current_operational_auto / current_operational_manual 均为 NOT_IMPLEMENTED。
自动可行不等于手动可行；本轮两者都未实现。

| dataset_id | auto_update_supported | manual_update_supported | update_frequency | paid_or_extra_auth |
| --- | --- | --- | --- | --- |
| trading_calendar | NOT_IMPLEMENTED | NOT_IMPLEMENTED | trading_day | UNKNOWN |
| index_members | UNAVAILABLE_AUTO | NOT_IMPLEMENTED | purchased_asof_not_daily | UNKNOWN |
| index_weights | UNAVAILABLE_AUTO | NOT_IMPLEMENTED | purchased_asof_not_daily | UNKNOWN |
| index_adjustment_announce_events | NOT_IMPLEMENTED | NOT_IMPLEMENTED | UNKNOWN | UNKNOWN |
| index_adjustment_effective_events | NOT_IMPLEMENTED | NOT_IMPLEMENTED | UNKNOWN | UNKNOWN |
| index_399101_members | RUNTIME_NOT_AUTHORIZED | CANNOT_BYPASS_1630_1650_1710 | frozen_schedule_1630_1650_1710_if_later_authorized | UNKNOWN |
| astock_fundamentals_income | NOT_IMPLEMENTED | NOT_IMPLEMENTED | event_disclosure | UNKNOWN |
| astock_fundamentals_balance | NOT_IMPLEMENTED | NOT_IMPLEMENTED | event_disclosure | UNKNOWN |
| astock_fundamentals_cashflow | NOT_IMPLEMENTED | NOT_IMPLEMENTED | event_disclosure | UNKNOWN |
| astock_fundamentals_disclosure_ledger | NOT_IMPLEMENTED | NOT_IMPLEMENTED | event_disclosure | UNKNOWN |
| financial_restatement_events | NOT_IMPLEMENTED | NOT_IMPLEMENTED | event_disclosure | CSMAR_PURCHASED_VIP_LOCAL; future auto equivalent UNAVAILABLE_AUTO |
| fund_announce | NOT_IMPLEMENTED | NOT_IMPLEMENTED | event_disclosure | UNKNOWN |
| fund_pit | NOT_IN_ROUND1 | NOT_IMPLEMENTED | event_disclosure | UNKNOWN |
| astock_suspend_history | UNAVAILABLE_FOR_INCREMENT_NON_OHLCV | NOT_IMPLEMENTED | trading_day | UNKNOWN |
| astock_st_history | NOT_IMPLEMENTED | NOT_IMPLEMENTED | UNKNOWN | UNKNOWN |
| astock_delist_history | UNAVAILABLE_AUTO | NOT_IMPLEMENTED | UNKNOWN | UNKNOWN |
| name_changes | UNAVAILABLE_AUTO | NOT_IMPLEMENTED | event | UNKNOWN |
| astock_share_capital_history | UNAVAILABLE_FOR_INCREMENT_NON_OHLCV | NOT_IMPLEMENTED | trading_day | UNKNOWN |
| etf_nav_share_scale | UNAVAILABLE_AUTO | NOT_IMPLEMENTED | trading_day_or_nav_day | UNKNOWN |
| etf_adj_factor | UNAVAILABLE_AUTO | NOT_IMPLEMENTED | trading_day | UNKNOWN |
| etf_auction | UNAVAILABLE_AUTO | NOT_IMPLEMENTED | trading_day_open_auction | UNKNOWN |
| industry_members_history | UNAVAILABLE_AUTO | NOT_IMPLEMENTED | purchased_asof_not_daily | UNKNOWN |
| industry_weights_history | UNAVAILABLE_AUTO | NOT_IMPLEMENTED | purchased_asof_not_daily | UNKNOWN |
| macro_vintages | NOT_IMPLEMENTED | NOT_IMPLEMENTED | UNKNOWN | UNKNOWN |
| index_futures_daily | NOT_IMPLEMENTED | NOT_IMPLEMENTED | trading_day | UNKNOWN |
| options_daily | NOT_IMPLEMENTED | NOT_IMPLEMENTED | trading_day | UNKNOWN |
| industry_index_daily_sw | NOT_IMPLEMENTED | NOT_IMPLEMENTED | trading_day | UNKNOWN |
| industry_index_daily_citic | NOT_IMPLEMENTED | NOT_IMPLEMENTED | trading_day | UNKNOWN |
| industry_index_daily_csi_cnindex_sz | ONLY_IF_INCLUDED_IN_INDEX_DAILY_AND_LATER_SESSION; round1 already covers index_daily not industry taxonomy | NOT_IMPLEMENTED | trading_day | UNKNOWN |
| index_daily | ROUND1_ALLOWED_BUT_INCREMENT_DIR_ABSENT_AND_RUNTIME_NOT_AUTHORIZED | NOT_IMPLEMENTED | trading_day | UNKNOWN |
| etf_raw_daily | ROUND1_ALLOWED_BUT_INCREMENT_DIR_ABSENT_AND_RUNTIME_NOT_AUTHORIZED | NOT_IMPLEMENTED | trading_day | UNKNOWN |
| astock_daily | ROUND1_OHLCV_ONLY_BUT_INCREMENT_DIR_ABSENT_AND_RUNTIME_NOT_AUTHORIZED | NOT_IMPLEMENTED | trading_day | UNKNOWN |
| security_master | UNAVAILABLE_AUTO | NOT_IMPLEMENTED | UNKNOWN | UNKNOWN |
| etf_basic | NOT_IMPLEMENTED | NOT_IMPLEMENTED | UNKNOWN | UNKNOWN |
| fund_industry_map | NOT_IMPLEMENTED | NOT_IMPLEMENTED | UNKNOWN | UNKNOWN |
| csmar_quarterly_merged | UNAVAILABLE_AUTO | MANUAL_REPURCHASE_OR_VENDOR_REFRESH_UNKNOWN | UNKNOWN | PURCHASED_VIP_LOCAL; future refresh likely paid UNKNOWN |
