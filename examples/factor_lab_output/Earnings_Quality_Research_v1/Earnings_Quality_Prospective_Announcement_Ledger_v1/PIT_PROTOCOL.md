# 前瞻 PIT 协议

包：`Earnings_Quality_Prospective_Announcement_Ledger_v1`  
范围：仅前瞻公告账本 → 未来因子 as-of（**因子计算本轮未授权**）

## 1. 设计原则

历史路径（方案 C）已终止：不可恢复的历史首发公告时间不得继续支撑 PIT 因子研究。  
前瞻路径（方案 D）仅允许：

> **已实际观察到、且持有原始证据**的公告事件，参与决策日 \(KT\) 的可见集。

## 2. 可见性谓词（前瞻）

对决策日 / 评价日 \(KT\)（timestamptz）：

```
visible(event, KT) :=
  event.ingestion_status = INGESTED
  AND event.observation_quality = OBSERVED_WITH_RAW
  AND event.first_seen_at <= KT
  AND raw_archive_exists(event.source_document_id, event.document_hash)
  AND event not in QUARANTINED/CONFLICT unresolved
```

说明：

- 门控主键是 **`first_seen_at`（观测下界）+ 原始证据**，不是混成的 `available_time`。
- 若同时存在可验证的 `announcement_timestamp`，可额外做**对照审计**，但**不得**在证据缺失时用官方声明时间单独开门控。
- 仅有 `announcement_date`（DATE_ONLY）时：不得伪造墙钟；日期级研究须显式标注精度，且仍须满足 `first_seen_at ≤ KT` 与原始证据。

## 3. 硬性禁止

| 禁止项 | 说明 |
|---|---|
| 历史修订回填 | 在 \(KT_0\) 已固定的可见集，不得因 \(t>KT_0\) 的修订/更正而改写 |
| 无证据伪造公告时间 | 官方时间 UNVERIFIABLE / ABSENT 时禁止填假值 |
| 由报告期推断首发 | `report_period` → 公告时间 **非法** |
| 由入库时间推断首发 | `captured_at` / DB insert → 官方首发 **非法**；亦不得用其替换 `first_seen_at` 历史值 |
| 用 EM NOTICE 开门控 | 旁路对照表不得进入 `visible()` |
| 元数据-only 开门控 | `OBSERVED_METADATA_ONLY` 默认不可见 |
| 修改历史 Materialization available_time | 本包禁止 |

## 4. 修订可见回放

1. 首发与修订均为独立 `event` 行；修订通过 `revision_of` 链接。
2. 在 \(KT\) 下，对同一 `(instrument, report_period, announcement_type 链)`：
   - 取所有 `visible(event, KT)` 的事件；
   - 财务数值层（未来因子）取当时可见的**最新修订版本**；
   - **禁止** last-write-wins 覆盖「过去 as-of 快照」。
3. 采集延迟可审计：`delay = first_seen_at - announcement_timestamp`（仅当官方墙钟 VERIFIED）；否则记录 `delay_vs_official = UNVERIFIABLE`。

## 5. 与 Spec `pit_asof_rules` 的衔接

既有 Spec 要求「唯一门控字段 `available_time`」。在**历史路径终止**后：

- Spec 定义**保留**（FROZEN），四因子公式不改。
- **新前瞻实现**若未来获授权接入因子，必须：
  1. 从本账本导出**显式命名**的门控字段（建议 `pit_gate_time := first_seen_at`，质量列分列存放）；
  2. **不得**把多语义时间压成旧 EM `available_time` 而不标注来源；
  3. 另开授权包做映射设计；本包**不**执行映射、不物化因子。

## 6. 回放可复现性

给定：

- 账本事件快照（含 `first_seen_at`、状态、hash）
- 原始归档不可变存储
- \(KT\) 序列

则 `visible` 集合必须可字节级复现（同一输入 → 同一 event_id 集合）。任何静默 UPDATE 首见时刻或替换 hash 的行为视为协议违规。

## 7. 精度声明

| 模式 | 是否允许（设计） | 声明 |
|---|---|---|
| 观测时间戳 as-of | 是（前瞻） | 以 `first_seen_at` 为下界 |
| 官方墙钟 as-of | 仅 VERIFIED 对照 | 不得单独替代观测证据 |
| 日期级 as-of | 显式标注 DATE_ONLY | 禁止声称盘中事件研究 |
| 历史 2007–2025 EM 路径 | **终止**（方案 C） | BLOCKED_PIT_DATA |
