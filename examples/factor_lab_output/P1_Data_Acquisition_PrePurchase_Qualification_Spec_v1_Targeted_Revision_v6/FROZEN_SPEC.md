# P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v6 冻结规格

授权级别：`READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY`

## 目标

按独立审查意见，对 `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v5` 做更小范围的定点修订。执行授权同时明确：供应商首次可得时间允许停留在日期级，不要求精确到时刻。

## 范围

只修订三个主题：

1. V6-1：补齐供应商日期级首次可得时间的证据要求和保守映射规则。不要求供应商提供小时或分钟级时刻。日期级证据不得解释为当日零点或当日 KT，也不得由官方发布日期映射结果直接复制产生。日期语义、时区和目标市场交易日历均可确认时，映射为该日期之后第一个经确认交易日的 `07:00 UTC`。任一条件无法确认时记 `UNKNOWN`。
2. V6-2：明确 B05 权重必须在记录级独立保存渠道、三个来源时间字段、`weight_available_time`、证据等级和证据标识/哈希。成分与权重即使属于同一指数、同一交易日，也不能默认共用渠道或时间证据。
3. V6-3：同步报告和 Gate 状态、修订摘要。

其余已通过内容冻结。研究窗口、覆盖门槛、既有审计结论和数据集状态保持不变。不重新执行四个既有审计包；不重新盘点；不探测 399101；不联系供应商；不询价、不采购；不调用真实 API、不下载、不采集；不修改代码、Registry、DataWarehouse、Qlib；不运行回测或训练；不改变任何研究协议；不改变 Phase 1 round1。

Paper=NO；Live=NO；Forward=UNTOUCHED。

## 交付物

`p1_dataset_acceptance_criteria.csv`、`vendor_sample_validation_protocol.md`、`timestamp_semantics_matrix.csv`、`research_window_requirements.csv`、`procurement_decision_rules.md`、`decision_report.md`、`gate.json`。

## 完成状态

`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
