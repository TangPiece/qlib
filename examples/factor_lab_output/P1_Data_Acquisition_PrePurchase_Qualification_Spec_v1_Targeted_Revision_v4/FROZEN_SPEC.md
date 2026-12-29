# P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v4 冻结规格

授权级别：`READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY`

## 目标

按独立审查意见，对 `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v3` 做更小范围的定点修订，使 CSI1000 D4 彻底退出当前 B05 验收分母，补齐 KT 信息可得门控，并明确日期级映射与官方发布时间的保守边界。

## 范围

只修订：

1. R1：当前 B05 正式验收分母只包含已确认正式研究需求；CSI1000 D4 不进入当前覆盖率、采购缺口、供应商验收和采购价值判断。
2. R2：A01/A04/A05/A06/A07/B05 补齐 `available_time ≤ KT`；B05 权重独立满足 `weight_available_time ≤ KT`；信息可得与实际生效必须同时满足。
3. R3：官方发布时间只作为可得时间的保守依据；日期级映射依赖经确认的交易日历；`revision_time` 不能代替可得时间。
4. R4：只读核实 EP 行业归因 252 日回看窗口，不改研究窗口日期。

其余已通过内容冻结。不重新执行四个既有审计包；不重新盘点；不探测 399101；不联系供应商；不询价、不采购；不调用真实 API、不下载、不采集；不修改代码、Registry、DataWarehouse、Qlib；不运行回测或训练；不改变任何研究协议；不改变 Phase 1 round1。

Paper=NO；Live=NO；Forward=UNTOUCHED。

## 交付物

`p1_dataset_acceptance_criteria.csv`、`vendor_sample_validation_protocol.md`、`timestamp_semantics_matrix.csv`、`research_window_requirements.csv`、`procurement_decision_rules.md`、`decision_report.md`、`gate.json`。

## 完成状态

`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
