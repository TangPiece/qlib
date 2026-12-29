# EvidenceWriter 提交与恢复流程

本文件把不可覆盖存储写成可审查的提交顺序。本包不写采集文件。

## 1. capture_id

必须使用冻结执行规格公式：

```text
capture_id = 399101_<target_trade_date>_<attempt_no>_<request_started_at_utc>
```

- `target_trade_date`：`YYYY-MM-DD`
- `attempt_no`：1 / 2 / 3
- `request_started_at_utc`：UTC，文件名去掉冒号，例如 `20261228T083000Z`

同一次尝试的 raw、manifest、parsed 必须共用同一个 `capture_id`。

## 2. 目录与命名

未来若授权采集，输出根目录必须独立。建议结构沿用执行规格：

```text
raw/YYYY-MM-DD/detail_<capture_id>_<request_started_at_utc>_<sha256>.json
manifest/YYYY-MM-DD/<capture_id>.json
parsed/YYYY-MM-DD/<capture_id>.parquet
```

`YYYY-MM-DD` 使用目标交易日。  
所有最终文件名禁止覆盖式固定名。

## 3. 提交顺序

一次尝试必须按以下顺序提交：

1. IsolationGuard 检查全部目标路径
2. 若最终 raw 路径已存在：拒绝，告警，本次失败
3. 写入同目录临时文件 `*.tmp.<capture_id>`
4. 对临时文件 `fsync` 或等效持久化
5. 计算临时文件 SHA256，并与内存原始字节 SHA256 复核
6. 将临时文件提交为最终 raw；提交必须是新建，不得覆盖
7. 再次读取最终 raw，复核 SHA256
8. 校验完成后再提交 manifest
9. 仅当 decision=`SUCCESS` 且 raw、manifest 都已提交，才写 parsed
10. parsed 失败：保留 raw 和失败 manifest，不得改写 raw，不得记成功

manifest 未完成时，不得登记为成功。  
raw 已写入但 manifest 未完成：重启后该次只能视为未完成尝试，不得当成成功采集。

## 4. 半文件识别

以下任一情况视为半文件或未完成提交：

- 存在 `*.tmp.<capture_id>` 且最终 raw 不存在
- 最终 raw 存在，但 SHA256 与文件名或 manifest 不一致
- 最终 raw 存在，但对应 manifest 不存在
- manifest 存在，但 `commit_status` 不是 `COMMITTED`
- parsed 存在，但 manifest 未标记成功

处理规则：

- 半文件不得登记为成功
- 保留半文件作为失败证据，或另存 `incomplete/` 证据目录；不得删除后假裝从未发生
- 该次记失败；若仍有重试次数，可在后续固定时刻重试，但必须使用新的 `capture_id`
- 不得用半文件内容生成成功 parsed

## 5. 覆盖与重复

- 任何最终目标文件已存在：拒绝覆盖
- 重复采集只新增 `capture_id`
- 同一交易日出现多份不同名单：全部保留，状态记 `DUPLICATE`，不得静默挑选一份作为成功覆盖其他版本
- `DUPLICATE` 不自动记成功
- 成功快照一经登记，不得被后续重跑改写

## 6. 磁盘失败

磁盘不可写、fsync 失败、SHA256 复核失败、路径越界：

- 当日该次失败并告警
- 不回退到旧名单
- 不前值填充
- 磁盘不可写属于执行规格暂停条件，进入 `PAUSED`

## 7. 人工复核

只能追加 `review_append.jsonl`。  
不得改 raw，不得改原始 `manifest.status`。
