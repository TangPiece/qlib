# 模块状态机和关键接口定义

## 1. 开发规格状态清单

来源：`DEVELOPMENT_SPEC.md` 第 9 节。开发规格要求实现覆盖执行规格状态机，并至少包括：

`NOT_AUTHORIZED` / `BLOCKED_CALENDAR_COVERAGE` / `WINDOW_FROZEN` / `WAIT_SESSION` / `PRECHECK` / `REQUESTING` / `VALIDATING` / `SUCCESS_CAPTURED` / `RETRY_WAIT` / `DAY_FAILED` / `DAY_ANOMALY` / `PAUSED` / `WINDOW_COMPLETE` / `A_REVIEW_ELIGIBLE` / `STOPPED`

开发规格未给出转移表。

## 2. 开发规格架构流

来源：`DEVELOPMENT_SPEC.md` 第 2 节

```text
[Scheduler]
    -> [Precheck: calendar / clock / disk / auth]
    -> [Fetcher: CNI detail page=1 rows=1000]
    -> [Validator: HTTP / schema / dateStr / n_codes]
    -> [EvidenceWriter: append-only raw + sha256 + manifest]
    -> [Parser: success-only parsed table]
    -> [StateStore: day status / pause / window]
    -> [AuditExporter: A1-A6 evidence pack]
    -> [Alerter]
```

来源：`ARCHITECTURE.md`

```text
AUTH -> PRE
PRE -->|日历不足| BLOCKED_CALENDAR_COVERAGE
PRE -->|通过| Scheduler 16:30/16:50/17:10
Scheduler -> Fetcher -> Append-only Raw Store -> Validator
Validator -->|dateStr匹配且非异常| SUCCESS_CAPTURED
Validator -->|可重试失败| RETRY_WAIT
Validator -->|异常隔离| DAY_ANOMALY
Validator -->|重试耗尽| DAY_FAILED
SUCCESS_CAPTURED / DAY_FAILED / DAY_ANOMALY -> A1-A6 Evidence Export
Isolation Guard 保护 Registry / Qlib bin/calendar / index_members / Forward
```

架构图未画出：`PAUSED`、`RETRY_WAIT -> REQUESTING`、`WINDOW_COMPLETE`、进程重启、恢复事件。

## 3. 关键接口原文

来源：`MODULE_INTERFACES.md` 全文。

### CalendarReader

- 输入：目标日期字符串 `YYYY-MM-DD`
- 输出：`is_trade_day`、`calendar_end`、`coverage_ok`
- 失败：日历文件不可读或目标日超出覆盖

### ClockChecker

- 输出：`clock_sync_status` = `SYNCED` / `UNSYNCED` / `UNKNOWN`
- `retrieved_at` 必须在完整响应后采集

### Fetcher

- 输入：冻结 URL 与参数、timeout=40s
- 输出：`http_status`、`raw_bytes`、`request_started_at`、`retrieved_at`、`error`
- 禁止在 Fetcher 内改写响应或补日期

### Validator

- 输入：raw_bytes、target_trade_date、上一成功快照只数（可空）
- 输出：`parse_ok`、`dateStr`、`n_codes`、`code_list_hash`、`decision`
- `decision` 取值：`SUCCESS` / `RETRYABLE_FAIL` / `ANOMALY` / `REJECTED_DATE_MISMATCH` / `SCHEMA_FAIL`

接口未列出执行规格中的 `DELAYED`。测试 T03 允许 `REJECTED_DATE_MISMATCH` 或 `DELAYED`。

### EvidenceWriter

- 输入：capture_id、raw_bytes、manifest 字段
- 行为：目标路径已存在则失败；成功则新建文件并返回 sha256
- 禁止 overwrite=true

### Parser

- 仅在 `decision=SUCCESS` 时写 parsed
- `code` 输出 6 位字符串

### StateStore

- 记录每日最终状态、连续失败计数、暂停标记、窗口冻结信息

### AuditExporter

- 输出 A1–A6 分项状态、三类结论、指标分母
- 成功快照日数为 0 时 A3=`N/A`

### IsolationGuard

- 任何写路径若落在 Registry、Qlib、index_members、Forward、已冻结研究包，必须拒绝

开发规格模块表另有 Alerter，接口文件未单列 Alerter 契约。

## 4. 冻结执行规格状态机对照

开发规格写明「实现必须覆盖执行规格状态机」。执行规格主路径和失败规则见该冻结包 `STATE_MACHINE.md`。本包不修改该文件。对照要点：

- 主跑失败且仍有重试次数：`RETRY_WAIT` -> `REQUESTING`
- 重试耗尽：`DAY_FAILED`
- 连续 3 个交易日 `DAY_FAILED` / `DAY_ANOMALY`：`PAUSED`
- `PAUSED` 不得自动改窗口，不得回补缺口
- `WINDOW_COMPLETE` 不自动进入 B/C，也不自动判定 A 通过
- `DAY_FAILED` 不得改写成 `SUCCESS_CAPTURED`
