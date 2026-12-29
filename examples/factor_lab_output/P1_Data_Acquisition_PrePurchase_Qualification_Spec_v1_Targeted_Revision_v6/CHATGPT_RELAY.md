【Cursor 执行完成回传】P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v6

状态：TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY
修订对象：P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v5
修订范围：V6-1、V6-2、V6-3
范围：A01、A04、A05、A06、A07、B05
P2：未展开

交付物 7 份齐全。
研究窗口仍为 32 条；窗口起止、宇宙和研究包未改；窗口文件与 Targeted_Revision_v5 保持一致。
4 条候选研究继续为 UNKNOWN。
触及 2007—2009 年公告时间 NOT_RECOVERABLE 的 6 条财报窗口继续为 BLOCKED_PIT_DATA。
潜在用途窗口仍为 2 条。
时间字段由 28 个增至 33 个。新增 vendor_first_available_raw、vendor_date_semantics、vendor_timezone_basis、vendor_evidence_id 和 vendor_evidence_sha256。
数值门槛仍为 PROPOSED。
判定单位仍为数据集 × 研究项目 × 供应商。B05 行业成分与行业权重可分别判定。

定点修订事实：
- V6-1：补齐供应商日期级首次可得时间证据及保守映射。供应商只提供日期时，必须有供应商自身的同期证据，并保存原始日期字符串、日期语义、时区或时区确认依据、同期证据标识及哈希。供应商首次可得时间不要求精确到小时或分钟。只有日期且没有时刻时，不得解释为当日零点或当日 KT。只有在日期语义、时区和目标市场交易日历均可确认时，才允许映射为该日期之后第一个经确认交易日的 07:00 UTC。任一条件无法确认时记 UNKNOWN。供应商时间与官方公开时间必须分别保留；供应商日期映射不能由官方发布日期映射结果直接复制产生。不得因缺少时刻而一律丢弃日期级供应商证据。日期级供应商证据完整时，证据等级可为 VENDOR_DATE_ONLY_CONSERVATIVE。
- V6-2：明确 B05 权重必须在记录级独立保存 research_data_source_channel、official_public_available_time、vendor_first_available_time、research_source_available_time、weight_available_time、time_evidence_class 以及证据标识及哈希。weight_available_time 必须等于该权重记录自身的 research_source_available_time。成分与权重即使属于同一指数、同一交易日，也不能默认共用渠道或时间证据。行业成分来自官方、行业权重来自供应商时，必须允许成分为 OFFICIAL、权重为 VENDOR。
- V6-3：同步报告和 Gate 状态、修订摘要。研究窗口、覆盖门槛、既有审计结论和数据集状态保持不变。

available_time 必须等于 research_source_available_time。研究使用供应商数据时，available_time 取官方公开时间与供应商首次可得时间中的较晚者。官方日期级映射继续只用于官方公开时间的保守代理。供应商日期级映射使用同一保守时点，但输入必须是供应商自身的首次可得日期。

当前 B05 正式验收分母仍只包含已确认正式研究需求。CSI1000 D4 仍不进入当前覆盖率、采购缺口、供应商验收和采购价值判断。
EP 行业归因最低覆盖起点仍为 2017-01-03。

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
原方案、Targeted_Revision_v1、Targeted_Revision_v2、Targeted_Revision_v3、Targeted_Revision_v4 与 Targeted_Revision_v5 七份文件未被改写。

保护区前后指纹一致：
- DataWarehouse 95226 files e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files 3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
