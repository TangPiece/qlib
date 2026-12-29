# 数据保留策略

包：`Earnings_Quality_Prospective_Announcement_Ledger_v1`

## 1. 保留类

| retention_class | 内容 | 保留期（设计） | 可变性 |
|---|---|---|---|
| `RAW_IMMUTABLE` | 原始公告文件字节 | **永久**（研究生命周期内） | 不可覆盖；仅可追加新 hash |
| `LEDGER_EVENT` | announcement_event 行 | 永久 | append-only；禁止改 first_seen_at / hash |
| `DERIVED` | 日聚合指标、延迟直方图 | ≥ 滚动 3 年或与研究窗对齐 | 可重建 |
| `DIAGNOSTIC` | dry-run 输出、临时对照 | ≥ 90 天 | 可清理 |
| `AUDIT_LOG` | 异常与授权快照 | ≥ 5 年 | append-only |

## 2. 删除与更正

- **禁止**物理删除已 `INGESTED` 且曾进入任何 PIT 回放的事件/原文（法律或合规另案授权除外）。
- 错误录入：新增更正事件或 `QUARANTINED` 标记；不擦除历史行。
- `DUPLICATE` / `FAILED` 诊断行：可按 DIAGNOSTIC 策略归档压缩，但须保留指向最终 INGESTED 的指针。

## 3. 存储与校验

- 原文内容寻址：`sha256`；定期抽样重算校验。
- 异地/第二副本（设计建议）：至少 1 个离线或异区副本。
- 备份恢复演练：恢复后 hash 与 ledger 一致率 100%。

## 4. 隐私与合规

- 仅公开披露文档；不采集非公开材料。
- 遵守来源 ToS / 频率限制；本设计不授权违规爬取。

## 5. 与历史包隔离

- 本策略**不**授权清理或改写 Materialization / Spec / Forward 产物。
- EM 对照旁路表属 DIAGNOSTIC，不得升格为 RAW 真值。
