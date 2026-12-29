# PIT Time Semantics v2

包：`Earnings_Quality_Prospective_Announcement_Ledger_Implementation_Readiness_Audit_v1`  
上游基线：`TIME_SEMANTICS.md` + `PIT_PROTOCOL.md`（Prospective Ledger Design，只读）  
状态：实施前补充；**不**宣称 `PIT_READY`；`production_collection_authorized=false`

## 0. 与上游一致性

本文件在上游五类时间分离之上，补齐：

1. **DATE_ONLY** 与 **TIMESTAMP_VERIFIED** 的明确 PIT 生效规则；
2. 派生字段 **`effective_available_at`** 的定义与禁止覆盖原始字段。

上游硬约束仍有效：不得混成单一历史 `available_time`；不得修改 Spec / Materialization；不得回填不可恢复历史。

## 1. 原始时间字段（只读语义，禁止覆盖）

| 字段 | 角色 | 可否被派生字段改写 |
|---|---|---|
| `announcement_date` | 官方日历日 | **否** |
| `announcement_timestamp` | 官方墙钟（仅 VERIFIED 非空） | **否** |
| `first_seen_at` | 系统对该事件证据的首次观察 | **否**（禁止回改） |
| `captured_at` | 本行入库墙钟 | **否**（可晚于 first_seen） |
| `report_period` | 报告期结束日 | **否**；绝非 as-of |

另：`source_document.fetched_at` 不自动成为 `first_seen_at`。

## 2. 官方时间精度分支

### 2.1 TIMESTAMP_VERIFIED（可信官方墙钟）

条件：`official_time_quality=TIMESTAMP_VERIFIED` 且 `announcement_timestamp` 非空，且原始证据可归档核对。

保留策略：

- **同时保留**官方时间戳 `announcement_timestamp` 与系统首次观察 `first_seen_at`；
- 二者独立存储；任一不得用另一者覆盖；
- 延迟审计：`delay = first_seen_at - announcement_timestamp`（可正可负；负值记 `CLOCK_SKEW_OR_EARLY_SEE` 供审计，不自动改写字段）。

### 2.2 DATE_ONLY（仅官方公告日期）

条件：`official_time_quality=DATE_ONLY`；`announcement_timestamp` **必须** `null`（禁止日期 + 伪造墙钟冒充）。

硬规则：

1. **不得在公告日当日收盘截面使用**该事件（DATE_ONLY 事件在公告日 \(D\) 的收盘 as-of **不可见**）。
2. DATE_ONLY 的交易所日历下界：最早允许进入可见集的交易日收盘截面为 **下一交易日** \(D^{+1}\) 收盘（相对 `announcement_date`）。
3. 同时仍须满足观测下界：不得早于系统实际 `first_seen_at`。
4. 因此 DATE_ONLY 的 PIT 生效时刻由下节 `effective_available_at` 取 max，而非单独用官方日期开门控。

### 2.3 UNVERIFIABLE / ABSENT

- 官方时间字段按上游：`null` 或仅带标签日期；**禁止伪造**。
- PIT 门控**不得**依赖官方时间；仅依赖观测 + 原始证据（见 §4）。
- `effective_available_at` 在此分支退化为以 `first_seen_at` 为主（仍受 raw / status 约束）。

## 3. `effective_available_at`（派生字段）

### 3.1 定义

`effective_available_at` 是**只读派生** PIT 生效下界（timestamptz，UTC 存储），用于前瞻 as-of 回放与未来导出适配。它：

- **不得**写入覆盖 `announcement_*` / `first_seen_at` / `captured_at`；
- **不得**被静默当作历史 Spec 的 `available_time`；
- 未来若导出，必须显式命名并分列质量标签。

记：

- \(T_{fs} = first\_seen\_at\)
- \(T_{off} = announcement\_timestamp\)（仅 TIMESTAMP_VERIFIED）
- \(D = announcement\_date\)（DATE_ONLY）
- \(Close(T) =\) 将时刻对齐到「该时刻所属 A 股交易日收盘截面」的规范函数（设计位；实现须固定交易日历 SSOT）
- \(NextTradingClose(D) =\) 公告日 \(D\) 之后**下一交易日**的收盘截面时刻

### 3.2 计算公式

```
# 公共前置：无证据 / 未入库 / 隔离 → 无有效 PIT 生效时刻
if not (INGESTED AND OBSERVED_WITH_RAW AND raw_archive_ok):
    effective_available_at = NULL   # 不可见
    return

if official_time_quality == TIMESTAMP_VERIFIED and announcement_timestamp is not null:
    # 官方墙钟完整保留作对照；可见性主键与上游 PIT_PROTOCOL 一致 = 首次观察
    effective_available_at = T_fs

elif official_time_quality == DATE_ONLY and announcement_date is not null:
    calendar_floor = NextTradingClose(announcement_date)  # 禁止公告日当日收盘
    effective_available_at = max(T_fs, calendar_floor)

else:  # UNVERIFIABLE / ABSENT / 无官方日期
    effective_available_at = T_fs
```

**冻结裁决（本审计）**：

| 分支 | `effective_available_at` | 官方字段 |
|---|---|---|
| TIMESTAMP_VERIFIED | `= first_seen_at` | 完整保留；对照审计 |
| DATE_ONLY | `= max(first_seen_at, NextTradingClose(announcement_date))` | 日期保留；timestamp null |
| UNVERIFIABLE/ABSENT | `= first_seen_at` | 不伪造 |

TIMESTAMP 分支与上游 `PIT_PROTOCOL.visible` 对齐：**观测 + 证据**为主；官方墙钟不单独开门控，也不覆盖 `first_seen_at`。

DATE_ONLY 分支在上游「仍须 first_seen ≤ KT」之上，**额外**施加「不得公告日当日收盘使用」，故取 max。

### 3.3 可见性谓词 v2

对决策时刻 \(KT\)：

```
visible_v2(event, KT) :=
  event.ingestion_status = INGESTED
  AND event.observation_quality = OBSERVED_WITH_RAW
  AND raw_archive_exists(...)
  AND event not in unresolved QUARANTINED/CONFLICT
  AND event.effective_available_at is not NULL
  AND event.effective_available_at <= KT
```

与上游 v1 的关系：v1 用 `first_seen_at <= KT`；v2 对 DATE_ONLY 更严（可能晚于 `first_seen_at`）。TIMESTAMP / UNVERIFIABLE 分支与 v1 等价（`effective_available_at = first_seen_at`）。

## 4. 后续补采历史公告（前瞻账本内）

适用：采集启动后，对**早已公告**但本系统**首次**在 \(t_{obs}\) 才观察到的事件。

规则：

1. `first_seen_at := t_obs`（真实首次观察）；**禁止**回填为官方公告日或公告墙钟。
2. `announcement_date` / `announcement_timestamp` 可按官方声明写入（带质量标签），但**不得**把 PIT 生效提前到公告日。
3. `effective_available_at` 按 §3 计算 → 补采事件**最早**从实际首次观察（及 DATE_ONLY 日历下界）之后生效。
4. 禁止：为「对齐历史截面」而把 `first_seen_at` / `effective_available_at` 改写到公告日。
5. 与方案 C 一致：本机制**不**修复 2007–2025 不可恢复历史 Materialization 路径。

## 5. 截面语义速查

| 场景 | 公告日当日收盘 | 下一交易日收盘 | 条件 |
|---|---|---|---|
| TIMESTAMP_VERIFIED 且 `first_seen_at` 已过 | 若 `effective_available_at<=收盘KT` 则可见 | 可见 | 观测+原文 |
| DATE_ONLY 且同日已观察 | **不可见** | 若 `max(fs, NextClose(D))<=KT` 则可见 | 禁止当日收盘 |
| 补采（fs 远晚于公告日） | 不可见 | 直至 `fs`（及 DATE_ONLY 下界）满足 | 不回填 |
| METADATA_ONLY / 无原文 | 不可见 | 不可见 | 上游硬禁 |

## 6. 导出与历史 Spec 隔离

- 前瞻导出建议字段名：`effective_available_at` + `pit_gate_time_source=LEDGER_V2` + 质量列。
- **禁止**静默映射为 EM `available_time`。
- 历史 Materialization `available_time`：**只读、不改**。

## 7. 本轮未授权

- 不执行生产采集；不计算因子；不标 `PIT_READY`。
- Paper=NO / Live=NO。
