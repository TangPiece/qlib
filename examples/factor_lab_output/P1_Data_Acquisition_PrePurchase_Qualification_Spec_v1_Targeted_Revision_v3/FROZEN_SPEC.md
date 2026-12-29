# P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v3 冻结规格

授权级别：`READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY`

## 目标

按独立审查意见，对 `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v2` 做更小范围的定点修订，补齐盘中生效时间的原始证据链，并区分 CSI1000 策略正式需求与 D4 行业暴露附加诊断。

## 范围

只修订：

1. R01：补充原始时间证据字段及标准化追溯要求。
2. R02：补充原始时区、时间转换、更正版本的审计规则。
3. R05：确保盘中事件回放引用可追溯的原始生效时间。
4. R08：区分 CSI1000 策略正式需求与 D4 行业暴露附加诊断需求。

其余已通过内容冻结。不重新执行四个既有审计包；不重新盘点；不探测 399101；不联系供应商；不询价、不采购；不调用真实 API、不下载、不采集；不修改代码、Registry、DataWarehouse、Qlib；不运行回测或训练；不改变任何研究协议；不改变 Phase 1 round1。

Paper=NO；Live=NO；Forward=UNTOUCHED。

## 交付物

`p1_dataset_acceptance_criteria.csv`、`vendor_sample_validation_protocol.md`、`timestamp_semantics_matrix.csv`、`research_window_requirements.csv`、`procurement_decision_rules.md`、`decision_report.md`、`gate.json`。

## 完成状态

`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
