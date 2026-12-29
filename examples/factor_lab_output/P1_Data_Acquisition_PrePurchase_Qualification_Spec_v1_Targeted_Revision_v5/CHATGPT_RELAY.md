【Cursor 执行完成回传】P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v5

状态：TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY
修订对象：P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v4
修订范围：V5-1、V5-2、V5-3、V5-4、V5-5
范围：A01、A04、A05、A06、A07、B05
P2：未展开

交付物 7 份齐全。
研究窗口仍为 32 条；窗口起止、宇宙和研究包未改；窗口文件与 Targeted_Revision_v4 保持一致。
4 条候选研究继续为 UNKNOWN。
触及 2007—2009 年公告时间 NOT_RECOVERABLE 的 6 条财报窗口继续为 BLOCKED_PIT_DATA。
潜在用途窗口仍为 2 条。
时间字段由 24 个增至 28 个。新增 official_public_available_time、vendor_first_available_time、research_source_available_time 和 research_data_source_channel。
数值门槛仍为 PROPOSED。
判定单位仍为数据集 × 研究项目 × 供应商。B05 行业成分与行业权重可分别判定。

定点修订事实：
- V5-1：增加三个独立时间字段。official_public_available_time 表示官方原始信息公开时间；vendor_first_available_time 表示供应商首次提供该条记录的时间；research_source_available_time 表示研究实际使用的数据源首次可用时间。research_data_source_channel 取值为 OFFICIAL、VENDOR 或 UNKNOWN。三者不能互相替代。
- V5-2：按研究实际使用的数据渠道判定历史 PIT。研究使用供应商数据时，必须有供应商首次可得时间证据；仅有官方发布时间不能认定该供应商数据具有历史 PIT 资格。研究直接使用官方原始渠道时，必须明确官方渠道就是实际研究数据来源，并保留原始公告及可获取证据。实际研究来源无法证明时，记 UNKNOWN 或 INSUFFICIENT_EVIDENCE。有经验证的供应商首次可得时间时，available_time 取官方公开时间与供应商首次可得时间中的较晚者。available_time 必须等于 research_source_available_time。
- V5-3：供应商样本验收按官方渠道与供应商渠道分别执行。官方比对通过只证明与官方原文一致，不证明供应商记录在对应历史 KT 已经可得。
- V5-4：G2/G3 使用实际研究数据源可得时间。任意 KT 回放须满足 available_time ≤ KT。B05 的 weight_available_time 按同一渠道规则独立确定，不得继承成分可得时间，也不得用官方权重发布时间直接代替供应商权重可得时间。
- V5-5：保留全部研究窗口、覆盖门槛、既有审计结论和数据集状态。

官方发布时间仍然是有效证据，但它证明的是官方公开时间，而不是供应商交付时间。日期级映射继续只用于官方公开时间的保守代理：取官方发布日期之后第一个经确认交易日的 07:00 UTC；交易日历覆盖不足或日期状态无法确认时记 UNKNOWN。日期级映射不自动得到供应商数据的 available_time。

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
原方案、Targeted_Revision_v1、Targeted_Revision_v2、Targeted_Revision_v3 与 Targeted_Revision_v4 七份文件未被改写。

保护区前后指纹一致：
- DataWarehouse 95226 files e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files 3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
