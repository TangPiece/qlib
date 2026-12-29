# P1_Vendor_Candidate_Selection_and_Evidence_Request_Plan_v1 冻结规格

授权级别：`READ_ONLY_VENDOR_CANDIDATE_AND_EVIDENCE_REQUEST_PLANNING_ONLY`

## 目标

在 `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v6` 独立审查通过后，只做只读规划：为六个 P1 数据集确定供应商/官方候选范围，并写清未来询证所需材料。本包不联系供应商，不询价，不调用 API，不下载，不试用。

## 范围

覆盖六个数据集：A01、A04、A05、A06、A07、B05。不扩展 P2。399101 日频成分继续 `DEFER`，不纳入本包询证对象。

规划内容限于：

1. 针对每个数据集，仅从既有审计和本地已购资产中列出候选来源。不搜索新的外部供应商名单，不假设未登记来源具备 PIT 能力。
2. 明确每个询证对象需要的字段字典、历史覆盖证明、版本机制说明和同期首次可得证据。供应商首次可得时间允许停留在日期级，不要求精确到小时或分钟。
3. B05 行业成分与行业权重分成独立询证对象。
4. 明确商业许可、历史数据授权、续期费用和本地存储限制的询证项。费用、合同和使用限制一律记 `UNKNOWN`，不估算价格。

## 保持冻结

- 研究窗口仍以 v6 的 32 条为准，窗口文件不改写。
- v6 验收规则、时间语义、采购判定规则和 `PROPOSED` 门槛保持不变。
- `time_evidence_class` 粒度、交易日历边界测试和门槛冻结，留待样本验收前处理，本包不扩大修订。
- 六个数据集现状继续为 `INSUFFICIENT_EVIDENCE`。
- `DATA_SOURCE_QUALIFICATION = NOT_PASSED`；`HISTORICAL_PIT = NOT_PASSED`。
- 399101 日频 PIT 继续 `FAIL`。
- 2007–2009 年财报公告时间既有结论 `NOT_RECOVERABLE` 不改写。

## 禁止事项

不联系供应商、不询价、不提交采购申请；不购买数据、不签合同、不产生费用；不调用真实 API、不下载、不采集；不开发或修改 Collector；不修改 Registry、DataWarehouse、Qlib；不改 Phase 1 round1；不修改 Forward；不重跑既有审计；不重新盘点；不探测 399101；不改写原方案和 Targeted_Revision_v1 至 v6；不运行回测或训练；Paper=NO；Live=NO。

## 交付物

`vendor_candidate_matrix.csv`、`evidence_request_checklist.csv`、`inquiry_object_register.csv`、`commercial_terms_request.md`、`candidate_selection_rules.md`、`decision_report.md`、`gate.json`。

## 完成状态

`PLANNING_COMPLETED_PENDING_INDEPENDENT_REVIEW`
