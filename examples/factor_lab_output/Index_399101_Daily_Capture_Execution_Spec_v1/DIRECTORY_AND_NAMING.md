# 数据目录与文件命名规范

本包不创建下列数据目录。以下仅作为未来若授权采集时的命名规范。

根目录建议：

```text
index_members_daily_pit_capture/399101/
  registry_local/
    start_freeze.json
    window_freeze.json
  raw/YYYY-MM-DD/
    detail_<capture_id>_<request_started_at_utc>_<sha256>.json
  parsed/YYYY-MM-DD/
    <capture_id>.parquet
  manifest/YYYY-MM-DD/
    <capture_id>.json
  logs/
    capture_log.jsonl
    scheduler_log.jsonl
    alert_log.jsonl
  gaps.jsonl
  duplicates.jsonl
```

命名规则：

- `YYYY-MM-DD` 使用目标交易日，不使用下载日替代
- `capture_id` = `399101_<target_trade_date>_<attempt_no>_<request_started_at_utc>`
- `attempt_no` 从 1 开始，主跑为 1，重试为 2、3
- 时间戳文件名使用 UTC，去掉冒号，例如 `20261228T083000Z`
- 原始文件名必须包含 SHA256 前 16 位以上
- 禁止使用会覆盖旧文件的固定文件名，例如 `latest.json`

`start_freeze.json` 至少包含：

- `authorization_ts`
- `formal_start_date`
- `calendar_source`
- `calendar_end_at_freeze`
- `protocol_version = v1.1`
- `execution_spec_version = v1`

`window_freeze.json` 至少包含：

- `observation_start`
- `observation_end`
- `expected_trade_days = 60`
- `trade_dates` 完整 60 日清单
- `frozen_at`

写入规则：只追加，不覆盖。  
历史购买仓成分目录不得作为本采集输出目录。
