# ETF_AVAILABILITY_AUDIT_2017_2026_01

## Gate
- status: FAIL
- gate: ETF_AVAILABILITY_AUDIT_2017_2026
- veto_triggered: true
- Paper: NO；Live: NO
- forward_untouched: true
- used_2007_2016: false
- l2_field_count: 0
- 本包未跑回测、未算收益/IC、未改 Qlib bundle。

## 冻结规格摘要
- 研究窗: 2017-01-03 ~ 2026-12-15（n=2416）
- IS: 2017-01-03 ~ 2022-12-30（n=1459）
- OOS: 2023-01-03 ~ 2026-12-15（n=957）
- T+1 信号日 T: 2017-01-03 ~ 2026-12-14（n=2415）
- 分母: 区间 day.txt 全部交易日；停牌计入分母
- raw_open=$open/$factor；raw_close=$close/$factor；factor 非有限或<=0 → raw 空
- 必核 ETF: sh510300, sh510500；只报告: sh510050, sz159919, sh512100

## Gate E1–E8（仅必核）
### sh510300
- E1_fields_exist: False
- E2_open_close_factor_coverage: False
- E3_raw_open_close_coverage: False
- E4_adjclose_volume_coverage: False
- E5_calendar_alignment: False
- E6_t1_tradable_ratio: False
- E7_first_last_valid: False
- E8_integrity: False

### sh510500
- E1_fields_exist: False
- E2_open_close_factor_coverage: False
- E3_raw_open_close_coverage: False
- E4_adjclose_volume_coverage: False
- E5_calendar_alignment: False
- E6_t1_tradable_ratio: False
- E7_first_last_valid: False
- E8_integrity: False

## 否决

- sh510300.E1_missing_fields:open,close,adjclose,factor,volume
- sh510300.E2_IS_open:0.0
- sh510300.E2_OOS_open:0.0
- sh510300.E2_IS_close:0.0
- sh510300.E2_OOS_close:0.0
- sh510300.E2_IS_factor:0.0
- sh510300.E2_OOS_factor:0.0
- sh510300.E3_IS_raw_open:0.0
- sh510300.E3_OOS_raw_open:0.0
- sh510300.E3_IS_raw_close:0.0
- sh510300.E3_OOS_raw_close:0.0
- sh510300.E4_IS_adjclose:0.0
- sh510300.E4_OOS_adjclose:0.0
- sh510300.E4_IS_volume:0.0
- sh510300.E4_OOS_volume:0.0
- sh510300.E5_calendar:missing=2416,extra=0
- sh510300.E6_t1_tradable_ratio:0.0
- sh510300.E7_first_last:first=None,last=None
- sh510300.E8_unexplained_null:missing_required_bins:open,close,adjclose,factor,volume
- sh510500.E1_missing_fields:open,close,adjclose,factor,volume
- sh510500.E2_IS_open:0.0
- sh510500.E2_OOS_open:0.0
- sh510500.E2_IS_close:0.0
- sh510500.E2_OOS_close:0.0
- sh510500.E2_IS_factor:0.0
- sh510500.E2_OOS_factor:0.0
- sh510500.E3_IS_raw_open:0.0
- sh510500.E3_OOS_raw_open:0.0
- sh510500.E3_IS_raw_close:0.0
- sh510500.E3_OOS_raw_close:0.0
- sh510500.E4_IS_adjclose:0.0
- sh510500.E4_OOS_adjclose:0.0
- sh510500.E4_IS_volume:0.0
- sh510500.E4_OOS_volume:0.0
- sh510500.E5_calendar:missing=2416,extra=0
- sh510500.E6_t1_tradable_ratio:0.0
- sh510500.E7_first_last:first=None,last=None
- sh510500.E8_unexplained_null:missing_required_bins:open,close,adjclose,factor,volume

## ETF 明细

### sh510300 (GATE)
- required_fields_all_exist: False
- field_exists: {"open": false, "close": false, "adjclose": false, "factor": false, "volume": false, "vwap": false, "amount": false}
- disk_non_l2_bins: []
- disk_l2_bin_count (未使用): 100
- IS open/close/factor: 0 / 0 / 0
- OOS open/close/factor: 0 / 0 / 0
- IS raw_open/raw_close: 0 / 0
- OOS raw_open/raw_close: 0 / 0
- IS adjclose/volume: 0 / 0
- OOS adjclose/volume: 0 / 0
- IS vwap/amount (报告): 0 / 0
- OOS vwap/amount (报告): 0 / 0
- missing_calendar_days / extra_calendar_days: 2416 / 0
- t1_tradable_ratio: 0 (0/2415)
- first_valid_date / last_valid_date: None / None
- unexplained_null: True

### sh510500 (GATE)
- required_fields_all_exist: False
- field_exists: {"open": false, "close": false, "adjclose": false, "factor": false, "volume": false, "vwap": false, "amount": false}
- disk_non_l2_bins: []
- disk_l2_bin_count (未使用): 100
- IS open/close/factor: 0 / 0 / 0
- OOS open/close/factor: 0 / 0 / 0
- IS raw_open/raw_close: 0 / 0
- OOS raw_open/raw_close: 0 / 0
- IS adjclose/volume: 0 / 0
- OOS adjclose/volume: 0 / 0
- IS vwap/amount (报告): 0 / 0
- OOS vwap/amount (报告): 0 / 0
- missing_calendar_days / extra_calendar_days: 2416 / 0
- t1_tradable_ratio: 0 (0/2415)
- first_valid_date / last_valid_date: None / None
- unexplained_null: True

### sh510050 (report-only)
- required_fields_all_exist: False
- field_exists: {"open": false, "close": false, "adjclose": false, "factor": false, "volume": false, "vwap": false, "amount": false}
- disk_non_l2_bins: []
- disk_l2_bin_count (未使用): 100
- IS open/close/factor: 0 / 0 / 0
- OOS open/close/factor: 0 / 0 / 0
- IS raw_open/raw_close: 0 / 0
- OOS raw_open/raw_close: 0 / 0
- IS adjclose/volume: 0 / 0
- OOS adjclose/volume: 0 / 0
- IS vwap/amount (报告): 0 / 0
- OOS vwap/amount (报告): 0 / 0
- missing_calendar_days / extra_calendar_days: 2416 / 0
- t1_tradable_ratio: 0 (0/2415)
- first_valid_date / last_valid_date: None / None
- unexplained_null: True

### sz159919 (report-only)
- required_fields_all_exist: False
- field_exists: {"open": false, "close": false, "adjclose": false, "factor": false, "volume": false, "vwap": false, "amount": false}
- disk_non_l2_bins: []
- disk_l2_bin_count (未使用): 100
- IS open/close/factor: 0 / 0 / 0
- OOS open/close/factor: 0 / 0 / 0
- IS raw_open/raw_close: 0 / 0
- OOS raw_open/raw_close: 0 / 0
- IS adjclose/volume: 0 / 0
- OOS adjclose/volume: 0 / 0
- IS vwap/amount (报告): 0 / 0
- OOS vwap/amount (报告): 0 / 0
- missing_calendar_days / extra_calendar_days: 2416 / 0
- t1_tradable_ratio: 0 (0/2415)
- first_valid_date / last_valid_date: None / None
- unexplained_null: True

### sh512100 (report-only)
- required_fields_all_exist: False
- field_exists: {"open": false, "close": false, "adjclose": false, "factor": false, "volume": false, "vwap": false, "amount": false}
- disk_non_l2_bins: []
- disk_l2_bin_count (未使用): 100
- IS open/close/factor: 0 / 0 / 0
- OOS open/close/factor: 0 / 0 / 0
- IS raw_open/raw_close: 0 / 0
- OOS raw_open/raw_close: 0 / 0
- IS adjclose/volume: 0 / 0
- OOS adjclose/volume: 0 / 0
- IS vwap/amount (报告): 0 / 0
- OOS vwap/amount (报告): 0 / 0
- missing_calendar_days / extra_calendar_days: 2416 / 0
- t1_tradable_ratio: 0 (0/2415)
- first_valid_date / last_valid_date: None / None
- unexplained_null: True

