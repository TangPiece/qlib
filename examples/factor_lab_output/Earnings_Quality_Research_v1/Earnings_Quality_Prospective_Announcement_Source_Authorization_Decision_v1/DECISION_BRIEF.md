# Decision Brief — Source Authorization Decision Evidence

包：`Earnings_Quality_Prospective_Announcement_Source_Authorization_Decision_v1`  
母项目：`Earnings_Quality_Research_v1`  
性质：三问题决策证据摘要（供裁决者）  
Paper=NO；Live=NO；Shadow 未开；生产采集未开；采集器开发未扩写。

## ChatGPT 裁决（已写入本包）

- Source & Identity Readiness = **CONDITIONAL**（接受）
- **不批准 Shadow**；**不批准生产采集**
- 暂停进一步采集器开发；本包是决策证据，不是实施 Shadow
- 历史路径：Spec FROZEN；Materialization FAIL；四因子 BLOCKED_PIT_DATA；接受 C
- IC / 训练 / 回测 = NO

## 授权位（本轮）

| 位 | 值 |
|---|---|
| source_authorization_decision_evidence_authorized | true |
| shadow_collection_authorized | false |
| production_collection_authorized | false |
| collector_development_authorized | false |

## 问题 1 — 来源范围（候选）

候选命题：先只验证 CNINFO + SSE + SZSE，暂不把 BSE 列为当前采集范围。

| 事实 | 数值 / 状态 |
|---|---|
| 主研究宇宙 | CSI300_PIT_strict_historical_constituents |
| CSI300 ever BSE | 0 |
| CSI300 各 asof（2020–2025）BSE 成分 | 全部 0 |
| 排除 BSE 对 CSI300 截面覆盖损失 | 绝对 0；占比 0.0 |
| CSI500 / CSI800 / CSI1000 ever BSE | 0 |
| all 宇宙 asof 2025-12-08 BSE 占比 | 约 5.22%（285/5462） |
| csiall asof 2025-12-08 BSE 占比 | 约 3.70%（187/5057） |
| 是否已认定「排除无影响 / 永久排除」 | **否**（仅候选事实） |
| 上游 BSE 列表契约 | FAIL；反爬绕过 BLOCKED |

## 问题 2 — 合规确认清单状态

| 来源 | 自动访问 | 频率限制 | 原文保存 | 长期归档 | 官方 API/授权接口 |
|---|---|---|---|---|---|
| CNINFO | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED |
| SSE | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED |
| SZSE | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED |
| BSE | UNVERIFIED；绕过=BLOCKED | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED（列表 FAIL） |

人工 ToS 签署：未完成 → 关键项保持 UNVERIFIED。不得据此授权 Shadow/生产。

## 问题 3 — 主体身份映射

| 事实 | 值 |
|---|---|
| 离线映射实现 | 完成（内存 append-only） |
| 单元测试 | 9 run / 0 fail / 0 error |
| 生产写路径 / 因子接入 | **未建 / 未接** |

## Materialization 哈希

| 项 | 值 |
|---|---|
| 核心 mismatch | 0 |
| match | true |
| 本包是否改写 Materialization | 否（只读校验） |

## Gate 状态摘要

- status：`DECISION_EVIDENCE_COMPLETE`
- pit_ready：false
- shadow_collection_authorized：false
- production_collection_authorized：false
