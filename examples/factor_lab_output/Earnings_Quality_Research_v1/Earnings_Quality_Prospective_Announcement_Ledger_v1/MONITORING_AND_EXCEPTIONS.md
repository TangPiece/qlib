# 监控与异常规则

包：`Earnings_Quality_Prospective_Announcement_Ledger_v1`  
性质：设计规范（生产采集未授权，监控实现待后续授权包）

## 1. 监控维度

| 维度 | 指标 | 告警意图 |
|---|---|---|
| 来源可用性 | 可达率、延迟 p95、连续失败次数 | 采集中断 |
| 采集完整性 | 漏采嫌疑数、期望 vs 观测覆盖率 | 漏采 |
| 延迟 | `first_seen_at - announcement_timestamp` 分布（仅 VERIFIED） | 观测滞后 |
| 质量 | UNVERIFIABLE 占比、METADATA_ONLY 占比、QUARANTINED 占比 | 证据不足 |
| 一致性 | hash 不匹配、修订链断裂、时间语义违规 | 数据损坏 |
| 重复/冲突 | DUPLICATE 率、CONFLICT 未决数 | 去重/链接故障 |
| 授权合规 | PRODUCTION 写入且授权位为 false | 硬熔断 |

## 2. 异常代码

| code | 严重级 | 含义 | 默认处置 |
|---|---|---|---|
| `SRC_UNREACHABLE` | P1 | 来源不可达 | 重试 + 告警 |
| `MISS_SUSPECT` | P2 | 超窗未见定期报告 | 补扫 + 人工 |
| `HASH_MISMATCH` | P0 | 声明 hash ≠ 归档 | 拒绝入库 |
| `TIME_SEMANTICS_VIOLATION` | P0 | 日期冒充时间戳等 | 拒绝 / 隔离 |
| `FIRST_SEEN_REGRESSION` | P0 | 试图回改 first_seen_at | 拒绝 |
| `REVISION_LINK_AMBIGUOUS` | P2 | 修订链不确定 | CONFLICT |
| `OFFICIAL_TIME_UNVERIFIABLE` | info | 官方时间不可验证 | 标签，不伪造 |
| `AUTH_PRODUCTION_DENIED` | P0 | 未授权生产写入 | 硬停止 |
| `EM_NOTICE_PIT_ATTEMPT` | P0 | 试图用 EM 开门控 | 拒绝 |
| `RAW_MISSING_FOR_INGESTED` | P0 | INGESTED 无原文 | 降级 QUARANTINED |

## 3. 阈值阈值（设计）

| 条件 | 动作 |
|---|---|
| 任一核心源连续失败 ≥ 3 个调度周期 | P1 告警 |
| 日漏采嫌疑 / 期望 > 阈值（实施时标定） | P2 |
| hash 不匹配 > 0 | P0 暂停该 source adapter |
| 未授权 PRODUCTION | 进程退出非零 |
| CONFLICT 未决超过 SLA | P2 升级人工 |

## 4. 审计日志

每次异常至少记录：`run_id`、`instrument`、`report_period`、`source`、`code`、`detail`、墙钟。  
审计日志保留策略见 `RETENTION_POLICY.md`。

## 5. 与历史路径隔离

监控**不得**将「与 EM NOTICE 一致」解释为健康或真值恢复。EM 对照仅诊断，差异不自动修复历史 Materialization。
