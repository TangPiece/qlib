# P1_Vendor_Candidate_Selection_and_Evidence_Request_Plan_v1_Targeted_Revision_v1 冻结规格

授权级别：`READ_ONLY_VENDOR_CANDIDATE_AND_EVIDENCE_REQUEST_PLANNING_ONLY`

## 目标

按独立审查意见，对 `P1_Vendor_Candidate_Selection_and_Evidence_Request_Plan_v1` 做定点修订。不重做候选盘点，不重新生成询证清单，不改写研究窗口。

## 范围

只修订四项：

1. VCP-02-01：修正 A04_C04 事实备注。中证 2026-12-11 收市后生效已有官方公告原文和附件核验。媒体转载仍只是第三方线索，不得升级为官方来源。
2. VCP-03-01：明确询证对象字段语义。独立验收不等于没有数据依赖；依赖对象通过不等于本对象自动通过。
3. VCP-04-01：限定日期级证据只适用于供应商首次可得时间。A04 盘中生效时刻仍须官方精确时间证据。
4. VCP-04-02：明确 B05 每条权重记录必须独立保存的渠道、时间字段和证据字段，且 `weight_available_time = research_source_available_time`。

其余已通过内容冻结。候选仍为 32 条，询证对象仍为 7 个，询证条目仍为 91 条。研究窗口继续沿用 v6 的 32 条。

## 禁止事项

不联系供应商、不询价、不发送询证函；不购买、不试用、不调用真实 API、不下载、不采集；不修改 Registry、DataWarehouse、Qlib；不改 Phase 1 round1；不修改 Forward；不重跑既有审计；不重新盘点；不探测 399101；不改写原规划包、原方案和 Targeted_Revision_v1 至 v6；不运行回测或训练；Paper=NO；Live=NO。

## 交付物

`vendor_candidate_matrix.csv`、`evidence_request_checklist.csv`、`inquiry_object_register.csv`、`commercial_terms_request.md`、`candidate_selection_rules.md`、`decision_report.md`、`gate.json`。

## 完成状态

`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
