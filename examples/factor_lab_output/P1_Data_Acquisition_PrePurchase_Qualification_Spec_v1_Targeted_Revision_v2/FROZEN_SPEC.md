# P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v2 冻结规格

授权级别：`READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY`

## 目标

按独立审查意见，对 `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v1` 做更小范围的定点修订，使盘中生效事件和 B05 研究项目元数据具备可执行验收定义。

## 范围

只修订：

1. R01：增加盘中生效时间字段 `effective_timestamp`。
2. R02：补充盘中生效时刻与 KT 的比较规则。
3. R05：明确盘中事件的 A01 成分区间回放规则。
4. R08：核实并修正 B05 中 CSI300/CSI1000 研究项目元数据不一致。

其余已通过内容冻结。不重新执行四个既有审计包；不重新盘点；不探测 399101；不联系供应商；不询价、不采购；不调用真实 API、不下载、不采集；不修改代码、Registry、DataWarehouse、Qlib；不运行回测或训练；不改变任何研究协议；不改变 Phase 1 round1。

Paper=NO；Live=NO；Forward=UNTOUCHED。

## 交付物

`p1_dataset_acceptance_criteria.csv`、`vendor_sample_validation_protocol.md`、`timestamp_semantics_matrix.csv`、`research_window_requirements.csv`、`procurement_decision_rules.md`、`decision_report.md`、`gate.json`。

## 完成状态

`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
