# 模块与接口定义（修订同步版）

本包不提供实现代码。以下契约与状态机、测试矩阵一致。

## CalendarReader

- 输入：目标日期字符串 `YYYY-MM-DD`
- 输出：`is_trade_day`、`calendar_end`、`coverage_ok`
- 失败：日历文件不可读或目标日超出覆盖

## ClockChecker

- 输出：`clock_sync_status` = `SYNCED` / `UNSYNCED` / `UNKNOWN`
- 同时输出：`clock_check_method`、`clock_check_raw`
- `retrieved_at` 必须在完整响应后采集
- `UNKNOWN` 与 `UNSYNCED` 同等不得用于 B 阶段
- 状态缺失不得用于 B 阶段

## Fetcher

- 输入：冻结 URL 与参数、timeout=40s
- 输出：`http_status`、`raw_bytes`、`request_started_at`、`request_finished_at`、`retrieved_at`、`error`
- 禁止在 Fetcher 内改写响应或补日期
- Fetcher 不得直接写文件，落盘只能经 EvidenceWriter + IsolationGuard

## Validator

- 输入：raw_bytes、target_trade_date、上一成功快照只数（可空）
- 输出：`parse_ok`、`dateStr`、`n_codes`、`code_list_hash`、`decision`
- `decision` 取值：`SUCCESS` / `RETRYABLE_FAIL` / `ANOMALY` / `DELAYED` / `REJECTED_DATE_MISMATCH` / `SCHEMA_FAIL` / `DUPLICATE`
- `dateStr` 等于上一交易日：`DELAYED`
- `dateStr` 为其他非目标日：`REJECTED_DATE_MISMATCH`
- 同日不同名单：`DUPLICATE`

## EvidenceWriter

- 输入：capture_id、raw_bytes、manifest 字段
- 行为：Guard 检查；目标路径已存在则失败；临时文件写入、fsync、SHA256 复核后新建最终文件
- 返回：sha256、commit_status
- 禁止 overwrite=true
- manifest 未完成不得返回成功提交

## Parser

- 仅在 `decision=SUCCESS` 且 raw、manifest 均已提交时写 parsed
- `code` 输出 6 位字符串
- parsed 失败不得改写 raw

## StateStore

- 记录每日最终状态、当日 `attempt_no`、连续失败计数、暂停标记、窗口冻结信息
- 重启后必须能恢复上述字段
- 所有写入经过 IsolationGuard

## AuditExporter

- 输出 A1–A6 分项状态、三类结论、指标分母
- 成功快照日数为 0 时 A3=`N/A`
- 不得自动宣布 A/B/C 通过

## IsolationGuard

- 任何写路径先规范化并解析真实路径
- 落在 Registry、Qlib bin、Qlib 日历、index_members、购买仓、Forward、已冻结研究包或其子路径，必须拒绝
- 不在 capture 根下，必须拒绝
- 拒绝时写越权事件

## Alerter

- 输入：`alert_type`、`target_trade_date`、`capture_id`、`severity`、`message`、`evidence_ref`
- 输出：alert 日志追加结果
- 必须覆盖：主跑失败、重试耗尽、日期不匹配、结构变化、SHA256 失败、时钟异常、连续 3 日失败、日历缺失、路径拒绝、半文件、DUPLICATE
- 告警不得触发补数、回填或自动恢复
- 写日志必须经过 IsolationGuard
