# Index_399101_Collector_Development_Spec_v1_Technical_Revision_v1

任务性质：仅修订开发规格文档。  
授权来源：用户「按照ChatGPT的规划执行」。ChatGPT 规划为定点修订开发规格，不开发采集器。

## 修订依据

- `Index_399101_Future_Daily_PIT_Capture_Readiness_v1.1`：FROZEN
- `Index_399101_Daily_Capture_Execution_Spec_v1`：FROZEN_WITH_LIMITATIONS
- 执行规格补充 combined SHA256：`4676f526e8d2e578956a37f0ba82a669268a207fdfe004a119d72c948ec794dd`
- `Index_399101_Collector_Development_Spec_v1` 原文 combined SHA256：`88b9fa41d920040b941e6670a55ae685d5b963cf965d100dea36331ad7823749`
- ChatGPT 独立技术审查：REVISE

`capture_id` 公式以冻结执行规格为准：`399101_<target_trade_date>_<attempt_no>_<request_started_at_utc>`。

## 本包禁止

- 不创建采集器代码
- 不安装定时任务
- 不请求官方接口
- 不抓取新数据
- 不执行 T01–T28
- 不修改 Registry 或任何数据文件
- 不修改 Qlib bin 或日历
- 不修改 Forward
- 不修改已冻结研究包，包括原 Development Spec v1 正文
- 不启动 Phase 4
- 不重跑 v1、v1.1、Execution Spec、Phase 3A、Phase 3B 及 399101 资格审计

## 完成后状态

- Development Spec=REVISION_DRAFT_PENDING_REVIEW
- Collector_Development=NOT_AUTHORIZED
- Collector=NOT_STARTED
- Collector_Runtime=NOT_AUTHORIZED
- Registry=UNCHANGED
- Forward=UNTOUCHED
- Phase4=NOT_AUTHORIZED
- Paper=NO
- Live=NO

完成后停止，等待独立评审。本修订完成不等于开发授权。
