【Cursor 执行完成回传】P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v3

状态：TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY
修订对象：P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v2
修订范围：R01、R02、R05、R08
范围：A01、A04、A05、A06、A07、B05
P2：未展开

交付物 7 份齐全。
研究窗口仍为 32 条；仅 1 条 B05 改变需求性质和备注；窗口起止、宇宙和研究包未改；4 条候选研究继续为 UNKNOWN。
触及 2007—2009 年公告时间 NOT_RECOVERABLE 的 6 条财报窗口继续为 BLOCKED_PIT_DATA。
潜在用途窗口由 1 条增为 2 条。
时间字段由 18 个补为 24 个，新增官方原始时间证据链字段。
A05、A06 验收行未改。
数值门槛仍为 PROPOSED。
判定单位仍为数据集 × 研究项目 × 供应商。B05 行业成分与行业权重可分别判定。

定点修订事实：
- R01：保留 effective_timestamp，并新增 effective_timestamp_raw、effective_timezone_raw、timestamp_normalization_method、source_document_id、source_document_sha256、source_revision_id。标准化时刻必须能回溯到官方原文。INTRADAY 必须有官方原文核验的精确时刻。UNKNOWN 不得用于 PIT。
- R02：盘中比较继续使用 effective_timestamp ≤ KT。原始时区无法确认、精确时刻无法确认、标准化规则缺失或不可复算时，不得生成可用于盘中 PIT 的标准化时刻。更正公告改变生效时间时，必须保留更正前后版本。抓取时间不得当作官方生效时间。
- R05：A01 日频区间导出和盘中回放继续按 13:30 / 15:30 与当日 KT 比较。所用 effective_timestamp 必须能回溯到官方原始生效时间。缺少原始证据链的盘中事件不能导出日频区间，也不得用于 PIT。
- R08：保留 DeepSeek_CSI1000_LGBM_N20M20_v2 的 CSI1000 归属、宇宙和窗口。策略冻结规格不使用行业字段，B05 不是该策略当前正式需求。D4 在 v1 冻结规格中列为不计门槛的诊断并预先记为 NA；v2 报告和 gate 继续记为 NA。未发现独立冻结的 D4 诊断研究包。该行需求性质改为 POTENTIAL_USE_NOT_CURRENT_REQUIREMENT，不构成当前采购缺口。D4 不可计算不影响策略可运行性，也不把整个研究包记为不可用。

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
原方案、Targeted_Revision_v1 与 Targeted_Revision_v2 七份文件未被改写。

保护区前后指纹一致：
- DataWarehouse 95226 files e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files 3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
