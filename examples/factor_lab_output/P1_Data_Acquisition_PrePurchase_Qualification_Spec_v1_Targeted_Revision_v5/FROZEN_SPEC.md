# P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v5 冻结规格

授权级别：`READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY`

## 目标

按独立审查意见，对 `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v4` 做更小范围的定点修订，严格区分官方公开时间、供应商首次可得时间和研究实际数据源可得时间。

## 范围

只修订一个主题：

1. 增加三个独立时间字段：`official_public_available_time`、`vendor_first_available_time`、`research_source_available_time`，并记录实际研究数据渠道 `research_data_source_channel`。
2. 按研究实际使用的数据渠道制定历史 PIT 判定规则。研究使用供应商数据时，必须有供应商首次可得时间证据；仅有官方发布时间不能认定该供应商数据具有历史 PIT 资格。研究直接使用官方原始渠道时，必须明确官方渠道就是实际研究数据来源，并保留原始公告及可获取证据。实际研究来源无法证明时，记 `UNKNOWN` 或 `INSUFFICIENT_EVIDENCE`。
3. 修改供应商样本验收方法，使官方渠道与供应商渠道分别验收。
4. 同步 G2/G3 采购决策门，使信息可得门控使用实际研究数据源可得时间。
5. 保留所有研究窗口、覆盖门槛、既有审计结论和数据集状态，不做无关调整。

`available_time` 继续作为 KT 信息可得门控字段，但其取值必须等于 `research_source_available_time`，不得由 `official_public_available_time` 或 `publish_time` 自动替代。B05 的 `weight_available_time` 按同一渠道规则独立确定。

其余已通过内容冻结。不重新执行四个既有审计包；不重新盘点；不探测 399101；不联系供应商；不询价、不采购；不调用真实 API、不下载、不采集；不修改代码、Registry、DataWarehouse、Qlib；不运行回测或训练；不改变任何研究协议；不改变 Phase 1 round1。

Paper=NO；Live=NO；Forward=UNTOUCHED。

## 交付物

`p1_dataset_acceptance_criteria.csv`、`vendor_sample_validation_protocol.md`、`timestamp_semantics_matrix.csv`、`research_window_requirements.csv`、`procurement_decision_rules.md`、`decision_report.md`、`gate.json`。

## 完成状态

`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
