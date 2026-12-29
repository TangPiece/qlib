【Cursor 执行完成回传】P1_Vendor_Candidate_Selection_and_Evidence_Request_Plan_v1_Targeted_Revision_v1

状态：TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_VENDOR_CANDIDATE_AND_EVIDENCE_REQUEST_PLANNING_ONLY
前置规划包：P1_Vendor_Candidate_Selection_and_Evidence_Request_Plan_v1
验收规格基线：P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v6
范围：A01、A04、A05、A06、A07、B05
P2：未展开
399101：未纳入本包询证对象；日频 PIT 继续 FAIL

本轮只落实四项定点修订：VCP-02-01、VCP-03-01、VCP-04-01、VCP-04-02。
未重新盘点候选来源。未重新生成 91 条询证条目。未改写 32 条研究窗口。

交付物 7 份齐全。
询证对象仍为 7 个。B05 行业成分与行业权重继续分开登记。
候选来源仍为 32 条。
询证条目仍为 91 条，状态全部为 PLANNED_NOT_SENT。
研究窗口继续沿用 v6 的 32 条。
数值门槛仍为 PROPOSED。

修订事实：
- A04_C04 仍为 THIRD_PARTY_CLUE_ONLY / MEDIA_REPRINT / NOT_ELIGIBLE_AS_SOLE_SOURCE。
- 中证 2026-11-27 公告所载 2026-12-11 收市后生效，主证据是已核验的官方公告原文和附件。媒体转载不得替代官方原文，也不得升级为官方来源。
- inquiry_object_register 使用 independently_evaluated_with、depends_on、acceptance_gate。独立验收不等于没有数据依赖；一个对象通过不代表关联对象自动通过。
- 日期级证据只允许用于供应商首次可得时间，且须有同期证据。INTRADAY 的 effective_timestamp 不允许用日期级证据替代官方精确时刻。
- B05 每条权重记录必须独立保存 research_data_source_channel、official_public_available_time、vendor_first_available_time、research_source_available_time、weight_available_time、time_evidence_class、evidence_id、evidence_sha256，且 weight_available_time 等于该权重记录自身的 research_source_available_time。

六个数据集现状仍全部为 INSUFFICIENT_EVIDENCE。
DATA_SOURCE_QUALIFICATION = NOT_PASSED
HISTORICAL_PIT = NOT_PASSED
六个数据集均未升级为 QUALIFIED。
399101 日频 PIT = FAIL
采购授权：无
开发授权：无
采集授权：无
联系供应商：0
询证函发送：0
样本接收：0

SAMPLE_PASS ≠ PIT_QUALIFIED
ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION ≠ PURCHASE_AUTHORIZED

未重新执行既有审计。未重新盘点。未探测 399101。
供应商联系、询价、采购、真实 API、下载、采集均为 0。
未修改代码、Registry、DataWarehouse、Qlib、研究协议和 Phase 1 round1。
未运行回测或训练。
Paper=NO；Live=NO；Forward=UNTOUCHED。
原规划包、原方案与 Targeted_Revision_v1 至 v6 未被改写。

保护区前后指纹一致：
- DataWarehouse 95226 files e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files 3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
