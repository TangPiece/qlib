# A/B 档及行业指数日线实施优先级

本文件只记录盘点后的建议优先级，不构成开发或采集授权。Phase 1 round1 冻结范围不变。

## P0：A 档时点关键数据

| 顺序 | dataset_id | 本地现状 | 主要阻塞 |
|---|---|---|---|
| 1 | index_adjustment_announce_events | 本地无表 | 持续采集渠道未验证 |
| 2 | index_adjustment_effective_events | 本地无表 | 生效日不能由 asof 替代 |
| 3 | index_members | 有月度 asof，无 publish/available | 历史日频 PIT 不能由当前名单回填 |
| 4 | index_weights | 有 source_date，非完整 PIT | 与成分必须分表 |
| 5 | disclosure / statements / fund_announce / restatement | 有报告期与公告日，公告渠道官方性未确认 | 修订版本还原未证明 |
| 6 | fund_pit | 有 available_time，但末日落后公告表 | 覆盖滞后，不能假装已齐 |
| 7 | suspend / ST / delist / name / shares | 部分嵌在购买日线或当前主数据 | 独立历史状态表缺失或不完整 |
| 8 | etf_nav_share_scale | 有净值份额，无公布时间，末日 2026-11-09 | 用户要求保留公布时间，当前不具备 |
| 9 | trading_calendar | Qlib 日历到 2026-12-25；仓库 calendars 为空 | 无会话时刻表 |

399101 单独登记：日频 PIT 继续 FAIL；10 个缺口交易日永久保留。

## P0：行业指数日线

| dataset_id | 结论 |
|---|---|
| industry_index_daily_sw | 完整申万体系缺失；仅 4 只名称含“申万”的 SH/SZ 指数 |
| industry_index_daily_citic | 完整缺失 |
| industry_index_daily_csi_cnindex_sz | 部分存在，且多条中证/全指行业类指数已停更 |

行业指数日线即使后续可补行情，也不能替代行业历史成分和权重。

## P1：B 档

| dataset_id | 本地现状 | 版本风险 |
|---|---|---|
| etf_adj_factor | 独立表到 2026-10-23 | 高，复权版本敏感 |
| etf_auction | 权威 parquet 到 2026-11-30 | 中，权威源分裂 |
| industry_members_history | 仅部分指数成分快照 | 高，无公布时间 |
| industry_weights_history | 仅部分指数权重快照 | 高 |
| macro_vintages | 本地无 | 高，修订版本可能丢失 |
| index_futures_daily | 本地无 | UNKNOWN，本轮未验证可否按需补取 |
| options_daily | 本地无 | UNKNOWN，本轮未验证可否按需补取 |

## 不在本轮扩大的 C 档上下文

index_daily、etf_raw_daily、astock_daily 属于可事后补取的行情条，但仍受 Phase 1 round1 与 Runtime 未授权约束。本包不扩大 round1。
