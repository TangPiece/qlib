【Cursor 执行完成回传】P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v1

状态：TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY
修订对象：P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1
修订范围：R01—R11
范围：A01、A04、A05、A06、A07、B05
P2：未展开

交付物 7 份齐全。
研究窗口仍为 32 条；原窗口起止、回看和最低覆盖未改写；4 条候选研究继续为 UNKNOWN。
触及 2007—2009 年公告时间 NOT_RECOVERABLE 的 6 条财报窗口标为 BLOCKED_PIT_DATA。
时间字段由 7 个补齐为 17 个。
数值门槛仍为 PROPOSED。
判定单位仍为数据集 × 研究项目 × 供应商。B05 行业成分与行业权重可分别判定。

定点修订事实：
- R01：补齐 revocation_effective_time、weight_available_time、membership_start、membership_end、effective_session 等字段；revision_time 只表示修订版本公开发布时间。
- R02：时间证据分为 OFFICIAL_TIMESTAMP_VERIFIED、OFFICIAL_DATE_ONLY_CONSERVATIVE、VENDOR_FIRST_AVAILABLE_VERIFIED、RETRIEVAL_TIME_ONLY、UNKNOWN。RETRIEVAL_TIME_ONLY 不得用于证明历史 PIT。官方只提供日期时，available_time 映射到发布日之后第一个交易日的 07:00 UTC KT；交易日当日仅有日期的公告不能在当日 KT 视为可用。
- R03：一致率和召回率分母为 N_SELECTED。不可验证样本保留在分母中。10% 是证据充分性门槛，不是错误容忍度。100 条中 90 条一致、10 条不可验证，不能判定通过。
- R04：财报窗口分别记录 HISTORICAL_VALUE_COVERAGE、HISTORICAL_DISCLOSURE_TIME_COVERAGE、HISTORICAL_FIRST_VERSION_COVERAGE、PIT_USABILITY。采购规划不把既有 NOT_RECOVERABLE 改写为可恢复。
- R05：增加 A01_EVENT_LINKAGE = PASS / FAIL / UNKNOWN。A04 未通过或关联不是 PASS 时，A01 不能判为 SAMPLE_PASS。
- R06：Stock_CS_Direction_T6_v1 的 ST 过滤当前为 OFF，标为潜在用途。
- R07：A07 可独立评估，但不能解除 399101 成分 PIT FAIL 造成的阻塞。
- R08：日频行业归属覆盖率分母为证券-交易日；Earnings_Quality 行业切面沿用行业-年度切面。
- R09：行业权重按同一分类体系、同一 classification_version、同一 weight_basis 和同一 weight_date 比对；单只权重差异不超过官方披露精度；单行业合计偏差 ≤ 0.5 个百分点。
- R10：ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION 只允许进入商业评估，不允许真实 API 测试、下载或试用数据，除非另行授权。
- R11：4 条 UNKNOWN 窗口继续保留，未补造。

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
原方案七份文件未被改写。

保护区前后指纹一致：
- DataWarehouse 95226 files e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files 3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713

SHA256：
- decision_report.md cdbc0fe7ac6ae4618a3caa215a0464bb170058fd93282079e2efef075c5198e8
- p1_dataset_acceptance_criteria.csv fd321a26dd82e5314ee53154f55a4978a49192fa8194d9243f22c3f37bac9ab0
- timestamp_semantics_matrix.csv 7fbd9a13fb36e9df9a056fa7503e412587ce22cac6eb950eac453280f51eec46
- vendor_sample_validation_protocol.md a18e0b19e9455fa0b83b0ab1e33020c0505f1c3b75ed2bfed4fa200864f9a832
- research_window_requirements.csv e7d27ddcb502315a7be11e9cadd18d2ee25bff56b25b599df34ca2fe976d2970
- procurement_decision_rules.md 791608e6dd9f1f5433f3a14cf0ed499460f2fe192cc9ffa63a8bb20ba19ffa09
- gate.json dcd3e5f6fe6bfa58ec07c9a695d00d455f465569447f06bf459fc8a17f9f0af0
