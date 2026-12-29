# Event Identity and Revision Rules

包：`Earnings_Quality_Prospective_Announcement_Ledger_Implementation_Readiness_Audit_v1`  
上游基线：`SCHEMA.md` / `COLLECTION_ARCHITECTURE.md` / `TEST_PLAN.md`（只读）  
状态：实施细节冻结候选；`production_collection_authorized=false`

## 0. 总原则

1. **禁止**仅用 `(instrument, report_period)` 作为唯一键。
2. 事件主键是账本 `event_id`（UUID/ULID）；业务去重用 **复合 `identity_key` / `dedupe_key`**，不是报告期 alone。
3. 修订/更正 = **新行**；禁止就地 UPDATE 覆盖首发语义字段。
4. 跨源冲突保留证据；不得静默丢弃任一侧原始观测。

## 1. 身份键分层

### 1.1 禁止的伪唯一键

| 键 | 状态 |
|---|---|
| `instrument + report_period` | **禁止**作为唯一键 |
| `instrument + report_period + announcement_type` | **不足**（同类型可有首发+多次修订/更正） |
| 仅 `document_hash` | 可证内容相同，但不能单独表达「逻辑事件角色」 |

### 1.2 推荐键

| 键名 | 组成 | 用途 |
|---|---|---|
| `event_id` | ULID/UUID | 物理主键；永不复用 |
| `content_key` | `document_hash` | 字节级去重 |
| `dedupe_key` | 见下 | 同源重复观测折叠 |
| `logical_disclosure_key` | 见下 | 同公司同报告期同披露语义簇 |
| `revision_chain_id` | 稳定链 ID（首发 event_id 或显式 UUID） | 修订链归属 |

`dedupe_key`（与上游一致并冻结）：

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

`logical_disclosure_key`（新增，实施冻结）：

```
hash(
  instrument_identity_id,   # 见 §3 代码变更映射后的稳定 ID
  report_period,
  announcement_type_family, # PERIODIC / PREANNOUNCE / EXPRESS / OTHER
  disclosure_seq_hint       # 可选：源公告 ID；无则 "NA"
)
```

同 `logical_disclosure_key` 下允许多 `event_id`（FIRST / REVISION / CORRECTION）。

## 2. 同公司同报告期同类型重复去重

适用：同一 `instrument` + `report_period` + `announcement_type` 多次观测。

| 情形 | 判定 | 动作 |
|---|---|---|
| 同 `document_hash` | 内容重复 | 标 `DUPLICATE`；指向已有 `event_id`；**不**新开 FIRST；可更新 run 统计 |
| 同 `dedupe_key` | 重复观测 | 同上 |
| 同逻辑簇、不同 hash、标题/类型含更正补充 | 修订/更正 | 新行 + `revision_of` |
| 同逻辑簇、不同 hash、无修订信号 | 冲突候选 | `CONFLICT` + `conflict_group_id`；人工/规则裁决前 **不可见** |
| 跨 source、同 hash | 多源镜像 | 允许镜像行或主源+指针；PIT 去重按修订链最新可见版，不双计数值 |

## 3. 代码变更 / 退市 / 再上市

### 3.1 `instrument_identity_id`

- 账本对外展示与 Qlib 对齐仍用当期 `instrument`（如 `SH600000`）。
- 另维护 **稳定主体 ID** `instrument_identity_id`（设计字段；可等于内部映射表主键）。
- 代码变更（扩位、换代码、转板）：
  - 新观测用新 `instrument` 写入；
  - 通过映射表挂到同一 `instrument_identity_id`；
  - **不得**改写历史事件行的 `instrument` 字符串（append-only）；映射在旁路表。

### 3.2 退市

- 退市后仍可补采历史公告：新事件 `first_seen_at` = 实际观察；不回填。
- 退市标记写入扩展状态（如 `listing_status=DELISTED`），不删除事件。

### 3.3 再上市

- 再上市获得新交易代码时：新代码映射到**可能新的或延续的** `instrument_identity_id`（需公司公告/工商证据）；不确定 → `CONFLICT` / 人工，禁止自动合并财务修订链。

### 3.4 修订链接约束放宽说明

上游：`revision_of` 须同 `instrument` + 同 `report_period`。  
实施补充：允许同 `instrument_identity_id` + 同 `report_period`（代码已变时），但必须写入 `notes` 与映射证据；否则 `CONFLICT`。

## 4. 同报告期多次披露修订链

### 4.1 角色

| `disclosure_role` | 条件 |
|---|---|
| `FIRST` | `revision_of IS NULL`；该逻辑簇首个 INGESTED 正文事件 |
| `REVISION` | 指向先验事件；内容更新但非明示「更正」时可标 |
| `CORRECTION` | 标题/类型明示更正，或源修正标记 |
| `OTHER` | 无法归类；默认不得当 FIRST 抢占 |

### 4.2 链规则

1. 一律 **INSERT** 新 `event_id`；禁止 UPDATE 覆盖旧行财务语义。
2. `revision_of` 指向同主体 + 同 `report_period` 的既有事件。
3. 链上 `first_seen_at` **单调不减**；违反 → 拒绝 / `QUARANTINED`。
4. 在 \(KT\) 下取 `visible_v2` 集合中该链**最新**修订版本供未来因子层（因子计算未授权）。
5. **禁止** last-write-wins 改写过去 as-of 快照。

### 4.3 孤儿更正（上游 TEST_PLAN 开放项 — 本审计冻结）

**冻结策略**：`ORPHAN_CORRECTION_QUARANTINE`

- 仅见更正/补充、无可见 FIRST → `ingestion_status=CONFLICT` 或 `QUARANTINED`，`disclosure_role=CORRECTION`，`revision_of=null`，`notes=ORPHAN_CORRECTION`。
- **禁止**自动升格为 FIRST。
- 待 FIRST 后补观测出现，再人工或规则回链（回链只加新边/新行，不改旧 `first_seen_at`）。

## 5. 撤回 / 错误公告标记

| 信号 | 字段 / 状态 | PIT |
|---|---|---|
| 显式撤回公告 | `announcement_type` 可仍为相关类；扩展 `lifecycle=WITHDRAWN`；或 `ingestion_status=QUARANTINED` | 撤回事件自身可观测存证；**被撤回目标**自撤回生效时刻起不得作为最新有效版 |
| 错误公告 / 作废 | `lifecycle=RETRACTED` + 证据 | 进入隔离；不参与最新有效版 |
| 无法确认 | `CONFLICT` | 不可见直至裁决 |

实施要求：撤回/作废亦为**新行**，`revision_of` 指向被撤事件；保留原文 hash。

## 6. 跨来源日期冲突

### 6.1 优先级（官方时间字段写入，非 PIT 门控）

当多源对同一逻辑披露给出不同 `announcement_date` / `announcement_timestamp`：

| 优先级 | 源 | 说明 |
|---|---|---|
| 1 | 上市交易所源（SSE/SZSE/BSE 与 instrument 匹配者） | 与上市地一致时优先作官方声明 |
| 2 | CNINFO | 聚合源；可作主采集，冲突时让位于上市地交易所 |
| 3 | VENDOR_FEED | 须登记；默认可对照不可独断 |
| 4 | MANUAL | 须证据；审计等级高但默认不压过交易所原文 |

**PIT 门控仍以 `effective_available_at`（观测）为准**；官方日期优先级只影响 `announcement_*` 主写与质量标签，**不得**用高优先级源的官方日期回改他源观测的 `first_seen_at`。

### 6.2 冲突证据保留

1. 所有源的观测行或 `conflict_evidence` 子记录必须保留（URL、hash、声明时间、抓取时间）。
2. 主事件 `ingestion_status=CONFLICT` 直至裁决；或主行选一源写入官方字段，同时 `conflict_group_id` 挂齐旁证。
3. 裁决结果写入 `notes` / 裁决表；**禁止**删除少数派源证据。
4. 与 EM NOTICE 差异：仅进 `COMPARE_ONLY`，不得关闭 CONFLICT，不得改历史 Materialization。

## 7. 与 schema / 采集架构对齐检查表

- [x] 非 `(instrument, report_period)` 单键
- [x] `document_hash` 去重
- [x] 修订新增行 + `revision_of`
- [x] 孤儿更正策略已冻结
- [x] 代码变更映射不改历史行
- [x] 跨源冲突保留证据
- [x] 撤回/错误可标记且不丢原文

## 8. 本轮边界

不执行生产采集；不写入真实公告账本；不计算因子。Paper=NO / Live=NO。
