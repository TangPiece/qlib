# 数据采集架构设计

包：`Earnings_Quality_Prospective_Announcement_Ledger_v1`  
授权：`ledger_architecture_design_authorized=true`；**`production_collection_authorized=false`**

## 1. 总览

```
┌─────────────┐   poll    ┌──────────────────┐
│ CNINFO/SSE/ │ ────────► │ Collector Worker │
│ SZSE/BSE…   │           │ (dry-run default)│
└─────────────┘           └────────┬─────────┘
                                   │
                    ┌──────────────┼──────────────┐
                    ▼              ▼              ▼
             Raw Object       Event Ledger    Run / Health
             Store (SHA256)   (append-only)   Metrics
```

原则：

- **观测账本独立于 EM 快照**；不写回历史 `available_time`。
- **append-only** 事件；修订新增行。
- 生产采集须另授权；本包仅架构 + dry-run 骨架。

## 2. 组件

| 组件 | 职责 |
|---|---|
| Scheduler | 定时触发（建议交易日高频 + 盘后补扫） |
| Source Adapters | 按交易所/巨潮协议拉取列表与正文 |
| Normalizer | 统一 instrument / report_period / type |
| Deduper | `dedupe_key` + `document_hash` 去重 |
| Revision Linker | 识别修订/更正并设置 `revision_of` |
| Archiver | 原始字节落盘 + SHA256 |
| Ledger Writer | 事务写入 event + document + run（生产时） |
| Miss Detector | 漏采检测（期望日历 vs 已观测） |
| Retry Queue | 失败重试（指数退避 + 上限） |
| Health Probe | 来源可达性 / 延迟 |

## 3. 定时采集

| 层 | 建议频率（设计） | 目的 |
|---|---|---|
| 盘中快扫 | 每 5–15 分钟 | 降低 `first_seen_at` 延迟 |
| 盘后全量 | 每日 1–2 次 | 补漏与修订 |
| 周末/假日 | 降频保活 | 来源可用性 |

每次运行写入 `ingestion_run`；`mode` 默认为 `DRY_RUN`，直至 `production_collection_authorized=true`。

## 4. 漏采检测

1. **期望集**：CSI300（或授权宇宙）× 近期报告期窗口 × 定期报告类型。
2. **已观测集**：账本中 `INGESTED` 事件。
3. **缺口**：超过监管披露截止窗口仍未见 → `MISS_SUSPECT` 告警（见监控）。
4. **对照**：可选与交易所日历/预约披露（若未来可得）交叉；不得用 EM NOTICE 当作真值关闭缺口。

## 5. 失败重试

| 错误类 | 策略 |
|---|---|
| 网络/5xx | 指数退避，最多 N 次；记 `FAILED` + retry_queue |
| 4xx 永久 | 不重试；`FAILED` + 人工 |
| 解析失败 | 保留原始字节；`QUARANTINED` 或 `FAILED` |
| 哈希不一致 | 拒绝入库；`CONFLICT` |

重试不得改变既有成功事件的 `first_seen_at`。

## 6. 重复公告识别

`dedupe_key` 建议规范化：

```
hash(
  instrument,
  report_period,
  announcement_type,
  source,
  normalize(title),
  announcement_date | "NA",
  document_hash
)
```

规则：

- 同 `document_hash` → 确认为重复内容；后续观测只更新 run 统计，**不**新开 FIRST 事件；可记录 `DUPLICATE` 指针。
- 同逻辑键、不同 hash → 可能修订或冲突：进入 Revision Linker / Conflict。
- 跨 source 同 hash → 多源镜像；保留多行或主源 + 镜像指针（实现可选），但 PIT 去重按 `(instrument, report_period, disclosure_role chain)`。

## 7. 修订追踪

1. 标题/类型含「更正」「补充」或源提供修正标记 → `disclosure_role=CORRECTION|REVISION`。
2. 链接到同 instrument+period 最近 `FIRST`/`REVISION` 的 `event_id`。
3. 无法安全链接 → `CONFLICT`，禁止静默当 FIRST。
4. 禁止 UPDATE 覆盖旧行正文语义。

## 8. 原始文件归档与 SHA256

1. 拉取字节 → 计算 SHA256 → 以 `hash` 为内容寻址键存储。
2. `source_document` 与 `announcement_event.document_hash` 必须一致。
3. 归档类 `RAW_IMMUTABLE`：禁止覆盖同 hash 不同内容（碰撞视作严重事故）。
4. 元数据-only 条目不得标记为 `OBSERVED_WITH_RAW`。

## 9. 来源可用性监控

- 每次 poll 前后探测；写入 `source_health`。
- 连续失败触发告警（见 `MONITORING_AND_EXCEPTIONS.md`）。

## 10. 数据完整性审计（设计检查点）

每日（设计）：

- 事件 hash ↔ 归档文件 hash 一致率 = 100%
- `INGESTED` 必有 raw
- `first_seen_at` 单调性（按 revision 链）
- 无非法时间混用（schema 校验器）

## 11. 安全与授权闸门

```
if not production_collection_authorized:
  mode = DRY_RUN
  forbid writes to production ledger / object store
```

本轮：仅允许设计文档 + 可选 dry-run 伪代码；**禁止**生产写入。

## 12. 与方案 C/D 的关系

- **接受 C**：不尝试修复历史 EM 路径。
- **设计 D**：本架构自「采集启动日」向前积累可审计观测；不回填不可恢复历史。
