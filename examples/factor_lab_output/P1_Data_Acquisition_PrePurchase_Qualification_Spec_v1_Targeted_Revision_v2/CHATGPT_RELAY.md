【Cursor 执行完成回传】P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v2

状态：TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY
修订对象：P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v1
修订范围：R01、R02、R05、R08
范围：A01、A04、A05、A06、A07、B05
P2：未展开

交付物 7 份齐全。
研究窗口仍为 32 条；仅 1 条 B05 元数据更正；其余窗口起止、回看和最低覆盖未改写；4 条候选研究继续为 UNKNOWN。
触及 2007—2009 年公告时间 NOT_RECOVERABLE 的 6 条财报窗口继续为 BLOCKED_PIT_DATA。
时间字段由 17 个补为 18 个，新增 effective_timestamp。
数值门槛仍为 PROPOSED。
判定单位仍为数据集 × 研究项目 × 供应商。B05 行业成分与行业权重可分别判定。

定点修订事实：
- R01：新增 effective_timestamp，须同时保存日期、时刻和时区。INTRADAY 必须有官方原文核验的精确时刻。BEFORE_OPEN 和 AFTER_CLOSE 继续使用日级时段语义。UNKNOWN 不得用于 PIT。
- R02：盘中事件必须用 effective_timestamp 与 KT 比较。当前日频研究 KT 为交易日 15:00 Asia/Shanghai（07:00 UTC）。13:30 与 15:30 不得视为同一生效情形。信息可得门控 available_time ≤ KT 与生效门控 effective_timestamp ≤ KT 分开判定。
- R05：A01 日频 membership_start / membership_end 必须能按盘中时刻与当日 KT 的比较结果导出。13:30 调入在当日 KT 已生效；15:30 调入不得用于当日 KT。盘中研究不得只使用日频区间字段。A07 与 B05 的日频区间使用同一套导出规则。
- R08：核实 DeepSeek_CSI1000_LGBM_N20M20_v2 为中证1000 LightGBM 选股，宇宙 CSI1000，样本外主评估 2017-01-03 至 2026-11-12。该包规格不使用行业字段，D4 行业暴露因无 PIT 行业字段记为不可计算。研究项目由误标的 CSI300 历史成分选股研究更正为 CSI1000 历史成分选股研究。窗口起止未改。日频覆盖率分母按 CSI1000 证券-交易日。

SAMPLE_PASS ≠ PIT_QUALIFIED
ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION ≠ PURCHASE_AUTHORIZED

六个数据集现状仍全部为 INSUFFICIENT_EVIDENCE。
DATA_SOURCE_QUALIFICATION = NOT_PASSED
HISTORICAL_PIT = NOT_PASSED
六个数据集均未升级为 QUALIFIED。
399101 日频 PIT = FAIL
采购授权：无
开发授权：无
采集授权：无

未重新执行四个既有审计包。未重新盘点。未探测 399101。
供应商联系、询价、采购、真实 API、下载、采集均为 0。
未修改代码、Registry、DataWarehouse、Qlib、研究协议和 Phase 1 round1。
未运行回测或训练。
Paper=NO；Live=NO；Forward=UNTOUCHED。
原方案与 Targeted_Revision_v1 七份文件未被改写。

保护区前后指纹一致：
- DataWarehouse 95226 files e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files 3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713

SHA256：
- decision_report.md 2620020477335a34c5b51d2d0b82e8cd3dcbb5f31404716b9348d3eb07b41d17
- p1_dataset_acceptance_criteria.csv 1dbc34c41afcc7add860f698010aafda96a82bdda13c3f29767b3020be0f5beb
- timestamp_semantics_matrix.csv f0ba450ddf3847de6de6d481c1d1ffd520cb3b47da9f60dd0855b3d673478af1
- vendor_sample_validation_protocol.md a9386c1406a69d3b2985663f16d366b405eba53e3a3db3073ff91e3d17093d00
- research_window_requirements.csv 587bb8c3a23040b13b5c2e9caaf954935b6bfd3cf817dd44f3db2999e070b035
- procurement_decision_rules.md fa6cbcab49197cc17a6522fe2747de99dbb107061a133961c0a7eaf14a3a970b
- gate.json 5192162794884eca08c986c5c7a221e0804cf36332ee87aeb200aa49e2f4d8cb
