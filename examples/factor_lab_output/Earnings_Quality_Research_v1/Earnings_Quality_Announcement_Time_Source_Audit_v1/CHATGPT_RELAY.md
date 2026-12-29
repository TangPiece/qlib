【Cursor 执行完成回传】Earnings_Quality_Announcement_Time_Source_Audit_v1

status: DIAGNOSIS_COMPLETE
Paper: NO
Live: NO

裁决:
- A: ANNOUNCEMENT_FIELD_MAPPING_INVALID
- B: AVAILABLE_TIME_SEMANTICS_INVALID
- C: NOT_RECOVERABLE
- D: SOURCE_MAPPING_ROOT_CAUSE_CONFIRMED

关键数字:
- 危机日 2010-05-05 accruals 覆盖 ≈ 0.0766666666666666
- 2009FY r0 announce lag 中位 = 455.0；>365 天占比 = 0.951015531660693
- TTM_GAP 组 2009FY lag 中位 = 454.0（n=1469）
- 正常对照 2009FY lag 中位 = 85.0（n=18）
- publish_time ≡ available_time 率 = 1.0
- Materialization 核心哈希未改 = True

冻结事实:
- Spec FROZEN；Materialization 仍为 FAIL（本包不改判、不重物化）
- announce 日历主路径 = 东财 NOTICE_DATE→r0 / UPDATE→r1；CSMAR 仅差错更正披露日→r1
- 本地无独立首发公告日字段（UNVERIFIABLE）；禁止用 publish_time 证明真实公告时刻
- 2010 年前 FY/季报 r0 lag 系统性约一年量级；2010 年后回落至正常披露窗附近
- 授权位: announcement_time_source_audit=true；factor_recompute/ic/training/backtest/parameter_search/paper/live=false
- 未修改 available_time / PIT / Spec / Forward；未重算因子
