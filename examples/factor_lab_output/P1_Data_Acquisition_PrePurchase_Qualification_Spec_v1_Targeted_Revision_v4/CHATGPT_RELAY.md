【Cursor 执行完成回传】P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v4

状态：TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY
修订对象：P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v3
修订范围：R1、R2、R3、R4
范围：A01、A04、A05、A06、A07、B05
P2：未展开

交付物 7 份齐全。
研究窗口仍为 32 条；窗口起止、宇宙和研究包未改；4 条候选研究继续为 UNKNOWN。
触及 2007—2009 年公告时间 NOT_RECOVERABLE 的 6 条财报窗口继续为 BLOCKED_PIT_DATA。
潜在用途窗口仍为 2 条。
时间字段仍为 24 个。
数值门槛仍为 PROPOSED。
判定单位仍为数据集 × 研究项目 × 供应商。B05 行业成分与行业权重可分别判定。

定点修订事实：
- R1：当前 B05 正式验收分母只包含已确认正式研究需求。CSI300 日频研究为证券-交易日，Earnings_Quality 行业切面为行业-年度切面。CSI1000 D4 不进入当前覆盖率、采购缺口、供应商验收和采购价值判断。只有未来独立冻结 D4 研究协议后，才启用 CSI1000 证券-交易日分母。D4 不可计算不影响 CSI1000 策略可运行性。
- R2：A01、A04、A07 及 B05 成分补齐 available_time ≤ KT。A05 使用首发版本自身的可信可得时间。A06 使用每个修订版本自身的可信可得时间，不得用 revision_time 代替。B05 权重独立满足 weight_available_time ≤ KT，不得继承成分可得时间。信息可得与实际生效必须同时满足。不得用 retrieved_at 代替历史可得时间。
- R3：只有官方发布时间、没有供应商首次可得证据时，官方发布时间只作为可得时间的保守依据。有经验证的供应商首次可得时间时，须同时保留官方发布时间和供应商首次可得时间。日期级映射必须使用经确认的目标市场交易日历；日历覆盖不足或日期状态无法确认时记 UNKNOWN，不得自行推算。即使 revision_time 与 publish_time 相同，也不能仅凭 revision_time 推断修订版本在历史 KT 已经可得。
- R4：只读核实 EP_Value_Industry_Cycle_Attribution_v1。研究脚本自 2017-01-03 加载 PIT 成分和行业面板；252 日滚动使用 min_periods=252 并丢弃不足窗口；已发布滚动年末从 2018 起。该研究允许前期滚动统计为空，因此最低覆盖起点保持 2017-01-03，不前移。行业动量行的窗口起点前 252 个交易日规则不适用于本行。窗口日期未改。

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
原方案、Targeted_Revision_v1、Targeted_Revision_v2 与 Targeted_Revision_v3 七份文件未被改写。

保护区前后指纹一致：
- DataWarehouse 95226 files e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files 3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
