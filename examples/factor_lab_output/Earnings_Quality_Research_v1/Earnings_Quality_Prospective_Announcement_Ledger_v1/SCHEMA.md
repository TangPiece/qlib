# 前瞻公告事件账本 — 数据表结构

包：`Earnings_Quality_Prospective_Announcement_Ledger_v1`  
母项目：`Earnings_Quality_Research_v1`  
性质：**设计文档**（`production_collection_authorized=false`；本轮不写生产账本）

## 1. 目标

建立**独立于东财 EM NOTICE→available_time 映射**的前瞻公告事件账本，记录：

- 官方披露侧声明的日期/时间（若可得且可验证）
- 本系统**首次实际观察到**的时刻与证据
- 本地采集写入时刻
- 报告期与公告类型
- 首发 / 修订 / 更正关系与原始文件指纹

本账本**不**回填历史不可恢复区间；**不**替代或修改既有 Spec / Materialization 中的 `available_time`。

## 2. 逻辑实体

| 实体 | 说明 |
|---|---|
| `announcement_event` | 一次可观测的披露事件（首发或修订/更正） |
| `source_document` | 原始文件/API 响应归档（含 SHA256） |
| `ingestion_run` | 一次采集作业运行 |
| `source_health` | 来源可用性快照 |

## 3. 主表：`announcement_event`

### 3.1 必填字段（本包冻结的最小集）

| 字段 | 类型 | 空值策略 | 语义 |
|---|---|---|---|
| `event_id` | UUID / ULID | 禁止空 | 账本主键；插入时生成，永不复用 |
| `instrument` | string | 禁止空 | Qlib 风格代码，如 `SH600000` / `SZ000001` |
| `report_period` | date | 禁止空 | **财报报告期结束日**（如 `2026-03-31`）；≠ 公告日 |
| `announcement_type` | enum | 禁止空 | 见 §3.3 |
| `source` | enum | 禁止空 | 见 §3.4 |
| `announcement_date` | date \| null | 可空 | **官方公告日期**（日历日）；无官方声明或不可验证 → `null` + 质量位 |
| `announcement_timestamp` | timestamptz \| null | 可空 | **官方公告时间戳**（墙钟）；仅日期可得时**禁止**伪造为 UTC16；必须 `null` |
| `first_seen_at` | timestamptz | 禁止空 | **系统首次观察时间**（本账本对该事件证据的最早观测） |
| `captured_at` | timestamptz | 禁止空 | **本地采集写入时间**（本行入库时刻） |
| `source_document_id` | string | 禁止空 | 关联 `source_document.document_id` |
| `document_hash` | string(64) | 禁止空 | 原始文档 SHA256（hex 小写）；与归档一致 |
| `revision_of` | UUID \| null | 可空 | 指向被修订/更正的既有 `event_id`；首发为 `null` |
| `ingestion_status` | enum | 禁止空 | 见 §3.5 |

### 3.2 推荐扩展字段（设计纳入，实现可选）

| 字段 | 类型 | 语义 |
|---|---|---|
| `disclosure_role` | enum | `FIRST` / `REVISION` / `CORRECTION` / `OTHER` |
| `official_time_quality` | enum | `TIMESTAMP_VERIFIED` / `DATE_ONLY` / `UNVERIFIABLE` / `ABSENT` |
| `observation_quality` | enum | `OBSERVED_WITH_RAW` / `OBSERVED_METADATA_ONLY` / `FAILED` |
| `title` | string \| null | 公告标题（原文） |
| `source_url` | string \| null | 抓取 URL（若有） |
| `exchange` | enum \| null | `SSE` / `SZSE` / `BSE` / `OTHER` |
| `ingestion_run_id` | string | 关联采集运行 |
| `dedupe_key` | string | 规范化去重键（见 COLLECTION） |
| `conflict_group_id` | string \| null | 冲突簇 ID |
| `notes` | string \| null | 人工/审计备注 |
| `created_by` | string | 写入方（collector 版本） |
| `schema_version` | string | 如 `ledger_schema_v1` |

### 3.3 `announcement_type`（枚举）

| 值 | 含义 |
|---|---|
| `PERIODIC_REPORT` | 定期报告（年报/半年报/季报正文） |
| `EARNINGS_PREANNOUNCE` | 业绩预告 |
| `EARNINGS_EXPRESS` | 业绩快报 |
| `CORRECTION` | 更正公告 |
| `SUPPLEMENT` | 补充公告 |
| `OTHER_DISCLOSURE` | 其他与财务披露相关 |

### 3.4 `source`（枚举）

| 值 | 含义 |
|---|---|
| `CNINFO` | 巨潮资讯 |
| `SSE` | 上交所 |
| `SZSE` | 深交所 |
| `BSE` | 北交所 |
| `VENDOR_FEED` | 经授权的独立 vendor（须在实施 Gate 登记） |
| `MANUAL` | 人工补录（须附证据；默认高审计等级） |

**禁止**将东财 EM `NOTICE_DATE` 静默写入本账本冒充独立首发真值。若对照需要，仅可进旁路对照表，且标记 `COMPARE_ONLY`。

### 3.5 `ingestion_status`（枚举）

| 值 | 含义 |
|---|---|
| `PENDING` | 已发现候选，未完成校验 |
| `INGESTED` | 已入库且证据齐全 |
| `DUPLICATE` | 识别为重复（指向已有 event） |
| `CONFLICT` | 多源冲突，待裁决 |
| `FAILED` | 采集/解析失败 |
| `QUARANTINED` | 质量隔离，不得进入 PIT 可见集 |

## 4. 首发 / 修订 / 更正关系

```
FIRST 事件:  revision_of IS NULL, disclosure_role=FIRST
REVISION:    revision_of = <prior event_id>, disclosure_role=REVISION
CORRECTION:  revision_of = <prior event_id>, disclosure_role=CORRECTION
```

规则：

1. **不得**就地 UPDATE 覆盖首发行的财务语义字段；修订/更正一律**新增行**。
2. `revision_of` 必须指向同 `instrument` + 同 `report_period` 的既有事件（允许跨 `announcement_type` 仅当业务上确为更正链，并写入 `notes`）。
3. 链上 `first_seen_at` **严格单调不减**（后继事件的 `first_seen_at` ≥ 被修订事件的 `first_seen_at`）；违反 → `CONFLICT` / `QUARANTINED`。
4. 禁止用后来修订回填「修订前 as-of」可见状态（见 `PIT_PROTOCOL.md`）。

## 5. `source_document`

| 字段 | 类型 | 语义 |
|---|---|---|
| `document_id` | string | 主键 |
| `document_hash` | string(64) | SHA256 |
| `content_type` | string | MIME / `application/pdf` 等 |
| `byte_size` | int | 字节数 |
| `storage_uri` | string | 对象存储或本地归档 URI（设计位；生产写入需另授权） |
| `fetched_at` | timestamptz | 拉取时刻 |
| `source` | enum | 同主表 |
| `http_status` / `fetch_error` | optional | 失败诊断 |
| `retention_class` | enum | 见 `RETENTION_POLICY.md` |

同一 `document_hash` 可被多事件引用（去重存储）；事件行必须仍持有自己的 `source_document_id` 指针。

## 6. `ingestion_run`

| 字段 | 语义 |
|---|---|
| `run_id` | 运行 ID |
| `started_at` / `finished_at` | 墙钟 |
| `collector_version` | 采集器版本 |
| `mode` | `DRY_RUN` / `PRODUCTION`（本包仅设计；默认禁止 PRODUCTION） |
| `sources_attempted` | 来源列表 |
| `stats` | 发现/入库/失败/重复计数 JSON |
| `authorization_snapshot` | 运行时授权位快照 |

## 7. 旁路对照表（可选，非 PIT 输入）

`em_notice_compare_only`：仅用于与历史 EM NOTICE 对照诊断，**禁止**作为 PIT `available_time` 来源。

## 8. 约束摘要

- 日期级字段不得冒充时间戳级（`announcement_date` ≠ `announcement_timestamp`）。
- `first_seen_at`、`captured_at`、`announcement_*`、`report_period` **四类时间语义不得混成单一 available_time 列**。
- 无法验证官方首次披露时间 → `official_time_quality=UNVERIFIABLE`，官方时间字段置空或仅保留带标签的日期，**禁止伪造**。
- 本轮不创建生产库、不执行生产写入。

机器可读定义见同目录 `schema.json`。
