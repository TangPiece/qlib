【Cursor 执行完成回传】Earnings_Quality_Prospective_Announcement_Source_Authorization_Decision_v1

## Gate
- status: DECISION_EVIDENCE_COMPLETE
- pit_ready: false
- shadow_collection_authorized: false
- production_collection_authorized: false
- collector_development_authorized: false
- Paper: NO；Live: NO
- Shadow: 未启动（SHADOW_NOT_RUN）
- IC / 训练 / 回测: 未执行

## 已记录的裁决约束
- Source & Identity Readiness = CONDITIONAL（接受）
- 不批准 Shadow；不批准生产采集
- 暂停进一步采集器开发；本包为决策证据，非 Shadow 实施
- Spec FROZEN；Materialization FAIL；四因子历史路径 BLOCKED_PIT_DATA；接受 C
- Forward / available_time / Spec / Materialization：本包未改写；Materialization 核心哈希 match=true（core_mismatch_n=0）

## 问题 1｜来源范围候选（未直接认定）
候选命题：先只验证 CNINFO + 上交所 + 深交所，暂不把北交所列为当前采集范围。
- 主宇宙 CSI300_PIT：历史曾入选 ever BSE = 0
- asof 2020-12-31 至 2025-12-08：CSI300 截面 BSE 成分均为 0；排除 BSE 覆盖损失绝对数=0、占比=0.0
- 对照：CSI500 / CSI800 / CSI1000 在本地 instruments 上 ever BSE 亦为 0
- 对照：全市场 all asof 2025-12-08 BSE 占比约 5.22%（285/5462）；csiall 约 3.70%（187/5057）
- 上游 BSE 列表契约 FAIL；反爬绕过流程 BLOCKED（本轮未绕过）
- 未将「CSI300 零损失」直接认定为「排除无影响 / 永久授权排除」

## 问题 2｜合规确认清单状态
来源 × 条款（自动访问 / 频率限制 / 原文保存 / 长期研究归档 / 官方 API 或授权接口）：
- CNINFO：全部 UNVERIFIED
- SSE：全部 UNVERIFIED
- SZSE：全部 UNVERIFIED
- BSE：全部 UNVERIFIED；反爬绕过 = BLOCKED；列表契约上游 FAIL
- 人工 ToS 签署：未完成
- 不得据此授权 Shadow 或生产采集

## 问题 3｜主体身份映射（离线）
- 身份映射内存设计与离线单元测试完成
- 测试：9 run / 0 fail / 0 error；was_successful=true
- 未建生产写路径；未接入因子计算；未写生产公告账本

## 明确未做
- Shadow / 生产采集 / 采集器扩写或部署
- 绕过北交所反爬
- 修改 Spec / Materialization / available_time / EP Forward
- 工人侧 AI Relay（本文件供调度回传）
