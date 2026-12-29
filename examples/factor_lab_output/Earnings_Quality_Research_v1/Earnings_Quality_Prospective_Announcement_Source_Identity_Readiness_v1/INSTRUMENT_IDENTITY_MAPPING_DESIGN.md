# Instrument Identity Mapping Design

包：`Earnings_Quality_Prospective_Announcement_Source_Identity_Readiness_v1`  
性质：**设计/草案表结构**（可不建全量生产表）  
对齐上游：`EVENT_IDENTITY_AND_REVISION_RULES.md` §3  
约束：不改历史事件行的 `instrument` 字符串；append-only；本轮不写生产库。

## 1. 问题

证券代码会因扩位、转板、退市、重新上市而变化。账本事件主键与修订链若只绑当期 `instrument`，会导致：

- 同公司报告期修订链断裂；
- 退市后补采无法挂回历史主体；
- 再上市误合并财务链。

## 2. `instrument_identity_id` 定义

| 属性 | 定义 |
|---|---|
| 名称 | `instrument_identity_id` |
| 类型 | ULID/UUID 字符串（推荐）或稳定内部 surrogate key |
| 语义 | **法律/上市主体**稳定 ID，跨代码变迁保持不变（除非明确拆分/新主体） |
| 与 `instrument` 关系 | 多对一：多个历史/当期代码 → 同一 identity；展示/Qlib 对齐仍用当期 `instrument` |
| 可变性 | identity 本身不因代码变更而改写；仅映射表追加边 |

生成规则（设计）：

1. 首次入库某主体时分配新 `instrument_identity_id`。
2. 代码变更公告经人工或规则确认后，新代码行映射到**既有** identity。
3. 不确定（疑似新主体 / 资产重组不清）→ **禁止自动合并**；开 `CONFLICT` + 人工。

## 3. 草案表结构

### 3.1 `instrument_identity`（主体主表）

| 列 | 类型 | 说明 |
|---|---|---|
| `instrument_identity_id` | TEXT PK | 稳定主体 ID |
| `display_name` | TEXT NULL | 常用简称（可空） |
| `lei_or_org_id` | TEXT NULL | 可选：统一社会信用代码/源 orgId（CNINFO `orgId` 线索） |
| `created_at` | TIMESTAMPTZ | 行创建 |
| `notes` | TEXT NULL | 审计备注 |
| `schema_version` | TEXT | 如 `instrument_identity_v1` |

### 3.2 `instrument_code_map`（代码映射，append-only）

| 列 | 类型 | 说明 |
|---|---|---|
| `map_id` | TEXT PK | 映射行 ID |
| `instrument_identity_id` | TEXT FK | 主体 |
| `instrument` | TEXT | Qlib 风格：`SH600000` / `SZ000001` / `BJxxxxxx` |
| `exchange` | ENUM | SSE / SZSE / BSE / OTHER |
| `valid_from` | DATE | 该代码生效日起（含） |
| `valid_to` | DATE NULL | 失效日（含）或不限 |
| `listing_status` | ENUM | `LISTED` / `DELISTED` / `SUSPENDED` / `RELISTED` / `UNKNOWN` |
| `change_reason` | ENUM | `IPO` / `CODE_CHANGE` / `BOARD_TRANSFER` / `DELIST` / `RELIST` / `OTHER` / `UNVERIFIED` |
| `evidence_event_id` | TEXT NULL | 指向账本变更公告 event（可空） |
| `evidence_url` | TEXT NULL | 证据 URL |
| `evidence_hash` | CHAR(64) NULL | 证据文档 hash |
| `recorded_at` | TIMESTAMPTZ | 映射写入墙钟（≠ PIT 门控） |
| `confidence` | ENUM | `CONFIRMED` / `UNVERIFIED` / `CONFLICT` |

唯一性建议：

- 同一 `instrument` 在重叠 `valid_from..valid_to` 区间不得映射到不同 identity（冲突则 `CONFLICT`）。
- 允许同一 identity 多代码（历史并行极少见时仍用区间隔离）。

### 3.3 `instrument_identity_conflict`（可选）

| 列 | 说明 |
|---|---|
| `conflict_id` | 冲突簇 |
| `candidate_identity_ids` | 候选主体 |
| `instruments` | 涉及代码 |
| `status` | OPEN / RESOLVED |
| `resolution_notes` | 裁决说明 |

## 4. 场景规则

### 4.1 代码变更

1. 旧代码映射行关闭 `valid_to`；
2. 新代码插入新映射行，**同一** `instrument_identity_id`；
3. 历史 `announcement_event.instrument` **不改写**；
4. `logical_disclosure_key` / 修订链接使用 `instrument_identity_id` + `report_period`（上游已冻结放宽）。

### 4.2 退市

1. 映射 `listing_status=DELISTED`，保留代码行；
2. 退市后补采：`first_seen_at` = 实际观察；不回填；
3. 事件仍挂原 identity；不删除。

### 4.3 重新上市

1. 新代码默认 **新映射行**；
2. identity 延续 **仅当** 有公司公告/工商证据确认同一主体；
3. 否则新建 identity 或 `CONFLICT`；**禁止**自动合并财务修订链。

## 5. 与事件账本衔接

```
announcement_event.instrument              -- 观测时点代码（不变）
announcement_event.instrument_identity_id  -- 扩展字段：解析自 code_map（可空→UNVERIFIED）
revision_of 链接允许同 identity + 同 report_period
```

解析算法（设计）：

```
resolve_identity(instrument, asof_date):
  rows = code_map where instrument=X and valid_from<=asof<=coalesce(valid_to, +inf)
  if len==1 and confidence!=CONFLICT: return id
  else: return NULL + flag UNVERIFIED/CONFLICT
```

## 6. 本轮交付边界

- **不**建全量生产映射表；**不**回填历史宇宙。
- CNINFO 响应中的 `orgId` 可作为未来种子线索，**未经核验不得**当作最终 identity。
- Paper=NO / Live=NO。
