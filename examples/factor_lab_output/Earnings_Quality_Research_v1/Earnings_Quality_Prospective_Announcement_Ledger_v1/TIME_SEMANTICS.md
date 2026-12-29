# 时间语义协议

包：`Earnings_Quality_Prospective_Announcement_Ledger_v1`  
状态：设计冻结候选（本轮 `DESIGN_COMPLETE`）

## 1. 五类时间（必须严格区分）

| 符号 | 字段 | 含义 | 精度 | 可否伪造 |
|---|---|---|---|---|
| T_official_date | `announcement_date` | 官方声明的**公告日历日** | 日期级 | 不可验证则 `null` + `UNVERIFIABLE` |
| T_official_ts | `announcement_timestamp` | 官方声明的**公告墙钟时间戳** | 时间戳级 | **禁止**由日期冒充；无墙钟则 `null` |
| T_first_seen | `first_seen_at` | 本系统对**该事件证据**的首次观察时刻 | 时间戳级 | 必须真实观测；禁止回填改写 |
| T_captured | `captured_at` | 本行写入本地账本的时刻 | 时间戳级 | 写入时生成；可 ≥ T_first_seen |
| T_period | `report_period` | **财报报告期结束日** | 日期级 | 业务属性；**绝非**可用时点 |

另：`source_document.fetched_at` 为单次拉取时刻，可等于或接近某次观测，但**不**自动成为 `first_seen_at`（首见以该 `document_hash`/`event` 证据链上最早成功观测为准）。

## 2. 禁止混用规则

1. **不得**把 `announcement_date` / `announcement_timestamp` / `first_seen_at` / `captured_at` / `report_period` 混成单一 `available_time` 列。
2. **日期级不得冒充时间戳级**：仅有官方日期时，`announcement_timestamp` 必须为 `null`，`official_time_quality=DATE_ONLY`；禁止填 `日期 + UTC16:00` 并声称官方墙钟。
3. **无法验证官方首次披露时间** → `official_time_quality=UNVERIFIABLE`；不得用 EM NOTICE、入库时间或报告期推断首发官方时间。
4. **`first_seen_at` ≠ 官方首发时间**：它是观测侧下界；前瞻 PIT 以观测证据为准（见 `PIT_PROTOCOL.md`）。
5. **`captured_at` ≠ `first_seen_at`**：重放入库、补归档、迁移可导致 `captured_at` 晚于 `first_seen_at`；首见时刻不得被迁移覆盖。
6. **`report_period` 禁止**作为 as-of 门控或首发公告时间代理。

## 3. 质量标签

| `official_time_quality` | 条件 |
|---|---|
| `TIMESTAMP_VERIFIED` | 官方源提供可核对墙钟，且原始证据归档 |
| `DATE_ONLY` | 仅官方日历日可得且证据归档；时间戳字段 null |
| `UNVERIFIABLE` | 官方时间无法独立验证（含仅有 vendor 二手日期且无原文） |
| `ABSENT` | 源未提供任何官方时间字段 |

| `observation_quality` | 条件 |
|---|---|
| `OBSERVED_WITH_RAW` | 有原始文件 + SHA256；可进入 PIT 候选 |
| `OBSERVED_METADATA_ONLY` | 仅有列表元数据；默认 **不得**单独作为 PIT 门控 |
| `FAILED` | 观测失败 |

## 4. 时区与存储

- 所有时间戳字段：`timestamptz`，存储 UTC，展示可转 `Asia/Shanghai`。
- 日期字段：无时区的 `date`（交易所日历日语义）。
- 跨日边界（如晚间披露）：以源声明日期为准写入 `announcement_date`；观测时刻仍用真实 `first_seen_at`。

## 5. 与历史 Materialization 的关系

- 历史 Spec/Materialization 使用的 `available_time`（EM NOTICE 映射）**保持只读**；本协议**不修改**之。
- 上游裁决：Materialization=`FAIL`，语义补充为 `BLOCKED_BY_UNRECOVERABLE_HISTORICAL_ANNOUNCEMENT_TIME`；**不改判为 Alpha FAIL**。
- 四因子历史研究 = `BLOCKED_PIT_DATA`；定义保留；禁止转入 IC。
- 本账本服务**采集启动日之后**的前瞻路径（方案 D），不宣称修复 2007–2025 历史首发真值。

## 6. 判定速查

| 问题 | 应用字段 |
|---|---|
| 报告期是哪一季？ | `report_period` |
| 官方说哪天公告？ | `announcement_date`（或 UNVERIFIABLE） |
| 官方墙钟几点？ | `announcement_timestamp` 或 null |
| 我们最早何时看到证据？ | `first_seen_at` |
| 这行何时写入库？ | `captured_at` |
| PIT 可见门控（前瞻）？ | 见 `PIT_PROTOCOL.md`（观测+证据，非混成 available_time） |
