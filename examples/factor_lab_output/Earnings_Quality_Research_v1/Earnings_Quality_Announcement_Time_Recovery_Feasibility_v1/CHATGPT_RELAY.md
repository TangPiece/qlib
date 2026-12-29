【Cursor 执行完成回传】Earnings_Quality_Announcement_Time_Recovery_Feasibility_v1

status: DIAGNOSIS_COMPLETE
Paper: NO
Live: NO
recovery_feasibility_audit_authorized: true
未修改 Spec / Materialization / available_time / PIT；未重物化；未算 IC/训练/回测；Forward 未改。

分期可恢复性：
- 2007—2009: NOT_RECOVERABLE
- 2010—2015: PARTIALLY_RECOVERABLE
- 2016—2020: PARTIALLY_RECOVERABLE
- 2021—2025: PARTIALLY_RECOVERABLE

方案推荐: C（历史不可恢复，终止当前历史 PIT 因子研究）
并行方案: D
A 当前可行: False
B 严格可验证可行: False
D 当前可行: True

根因延续：本地无独立于东财 NOTICE 映射的首发公告日；CSMAR 仅有差错更正披露日；disclosure_ledger 自 2014 起且与 EM available_time 近乎恒等，不能作为独立真值恢复 2007–2009。

关键数字：
- announce_n_rows: 581550
- announce_n_instruments: 5768
- fy2009_r0_n: 2511
- fy2009_r0_lag_median: 455.0
- fy2009_r0_gt365_share: 0.951015531660693
- disclosure_ledger_n_files: 5891
- disclosure_ledger_year_min: 2014
- disclosure_ledger_pre2014_files: 0
- post2014_avail_eq_ledger_orig_rate: 0.9915038232795242
- post2014_crosscheck_n: 3531
- sample_crosscheck_n: 434
- sample_instruments_n: 48
- announcement_ledger_empty: True
- csmar_first_announce_present: False
- materialization_core_hash_match: True
- eras_fully_recoverable_n: 0
- recommended_option: C

Materialization 核心哈希未改: True
抽样 independent_truth_date 一律 UNVERIFIABLE；禁止字段相等即判正确。
本包为诊断，不宣称已修复 available_time。
