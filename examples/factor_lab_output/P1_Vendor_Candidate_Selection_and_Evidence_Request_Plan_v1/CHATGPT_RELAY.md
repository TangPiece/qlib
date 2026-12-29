【Cursor 执行完成回传】P1_Vendor_Candidate_Selection_and_Evidence_Request_Plan_v1

状态：PLANNING_COMPLETED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_VENDOR_CANDIDATE_AND_EVIDENCE_REQUEST_PLANNING_ONLY
前置基线：P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v6
范围：A01、A04、A05、A06、A07、B05
P2：未展开
399101：未纳入本包询证对象；日频 PIT 继续 FAIL

交付物 7 份齐全。
询证对象 7 个。B05 行业成分与行业权重分开登记。
候选来源 32 条，全部来自既有审计登记或本地已购资产。本轮未搜索新的外部供应商名单。
询证条目 91 条，状态全部为 PLANNED_NOT_SENT。
研究窗口继续沿用 v6 的 32 条；本包未改写窗口文件。
数值门槛仍为 PROPOSED。
供应商首次可得时间不要求精确到小时或分钟。日期级同期证据可以接受。

候选圈定事实：
- 官方公开渠道、本地已购快照、本地派生表和第三方线索分开登记。
- 官方页面可读只证明渠道存在，不证明历史完整、版本可还原或首次可得时间可核验。
- 本地月度成分快照、Qlib instruments 区间、当前 ST 截面、简称变更、推断式行业区间、指数成分权重表和行业指数日线，都不能单独作为对应 PIT 合格证据。
- 中证商业数据产品仅因官方 FAQ 提及而保留为未联系候选，能力 UNKNOWN。
- 本轮不选定采购对象，不比较报价。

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
原方案与 Targeted_Revision_v1 至 v6 未被改写。

保护区前后指纹一致：
- DataWarehouse 95226 files e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files 3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
