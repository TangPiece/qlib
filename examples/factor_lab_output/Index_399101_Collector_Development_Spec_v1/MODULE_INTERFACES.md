# 模块与接口定义

以下为未来开发必须实现的接口契约。本包不提供实现代码。

## CalendarReader

- 输入：目标日期字符串 `YYYY-MM-DD`
- 输出：`is_trade_day`、`calendar_end`、`coverage_ok`
- 失败：日历文件不可读或目标日超出覆盖

## ClockChecker

- 输出：`clock_sync_status` = `SYNCED` / `UNSYNCED` / `UNKNOWN`
- `retrieved_at` 必须在完整响应后采集

## Fetcher

- 输入：冻结 URL 与参数、timeout=40s
- 输出：`http_status`、`raw_bytes`、`request_started_at`、`retrieved_at`、`error`
- 禁止在 Fetcher 内改写响应或补日期

## Validator

- 输入：raw_bytes、target_trade_date、上一成功快照只数（可空）
- 输出：`parse_ok`、`dateStr`、`n_codes`、`code_list_hash`、`decision`
- `decision` 取值：`SUCCESS` / `RETRYABLE_FAIL` / `ANOMALY` / `REJECTED_DATE_MISMATCH` / `SCHEMA_FAIL`

## EvidenceWriter

- 输入：capture_id、raw_bytes、manifest 字段
- 行为：目标路径已存在则失败；成功则新建文件并返回 sha256
- 禁止 overwrite=true

## Parser

- 仅在 `decision=SUCCESS` 时写 parsed
- `code` 输出 6 位字符串

## StateStore

- 记录每日最终状态、连续失败计数、暂停标记、窗口冻结信息

## AuditExporter

- 输出 A1–A6 分项状态、三类结论、指标分母
- 成功快照日数为 0 时 A3=`N/A`

## IsolationGuard

- 任何写路径若落在 Registry、Qlib、index_members、Forward、已冻结研究包，必须拒绝
