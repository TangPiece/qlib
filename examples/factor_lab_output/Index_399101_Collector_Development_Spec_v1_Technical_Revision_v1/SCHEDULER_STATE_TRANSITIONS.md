# Scheduler 完整状态转移表

本表把执行规格状态机写成开发必须实现的转移规则。本包不运行调度。

## 1. 计数与时刻

- 交易日：只认 Qlib 日历
- 调度时刻：16:30 / 16:50 / 17:10 Asia/Shanghai
- `attempt_no`：当日已消耗请求次数，范围 0–3
- 成功定义：校验通过、raw 与 manifest 均已提交、`dateStr` 等于目标交易日、非 ANOMALY、非 DUPLICATE 冲突未决
- 进程重启：从 StateStore 恢复 `attempt_no`、当日最终状态、暂停标记；不得把 `attempt_no` 清零

## 2. 主路径转移

| 当前状态 | 条件 | 下一状态 | 是否发请求 |
|---|---|---|---|
| `NOT_AUTHORIZED` | 无启动授权 | `NOT_AUTHORIZED` | 否 |
| `NOT_AUTHORIZED` | 另案启动授权且启动条件满足 | `WINDOW_FROZEN` | 否 |
| `WINDOW_FROZEN` | 窗口已冻结 | `WAIT_SESSION` | 否 |
| `WAIT_SESSION` | 非交易日 | `WAIT_SESSION` | 否 |
| `WAIT_SESSION` | 日历不覆盖目标日 | `BLOCKED_CALENDAR_COVERAGE` | 否 |
| `WAIT_SESSION` | 到达 16:30 且当日未成功且 `attempt_no=0` | `PRECHECK` | 否 |
| `WAIT_SESSION` | 到达 16:50 且当日未成功且上次未取得有效快照且 `attempt_no<3` | `PRECHECK` | 否 |
| `WAIT_SESSION` | 到达 17:10 且当日未成功且上次未取得有效快照且 `attempt_no<3` | `PRECHECK` | 否 |
| `WAIT_SESSION` | 当日已 `SUCCESS_CAPTURED` 且到达 16:50 或 17:10 | `SUCCESS_CAPTURED` | 否 |
| `PRECHECK` | 日历、授权、目录、Guard 通过 | `REQUESTING` | 否 |
| `PRECHECK` | 目标日不在日历 | `DAY_FAILED` | 否 |
| `PRECHECK` | 启动级日历覆盖不足 | `BLOCKED_CALENDAR_COVERAGE` | 否 |
| `PRECHECK` | 磁盘不可写或时钟状态不可记录 | `PAUSED` | 否 |
| `REQUESTING` | 请求已发出 | `VALIDATING` | 是，`attempt_no += 1` |
| `VALIDATING` | 成功条件全部满足 | `SUCCESS_CAPTURED` | 否 |
| `VALIDATING` | 可重试失败且 `attempt_no<3` 且仍有后续固定时刻 | `RETRY_WAIT` | 否 |
| `VALIDATING` | 可重试失败且 `attempt_no=3` 或 17:10 已结束 | `DAY_FAILED` | 否 |
| `VALIDATING` | `dateStr` 为上一交易日且仍可重试 | `RETRY_WAIT`，当日暂记 `DELAYED` | 否 |
| `VALIDATING` | `n_codes` 异常 | `DAY_ANOMALY` | 否 |
| `VALIDATING` | 结构失败，不可重试 | `DAY_FAILED` | 否 |
| `RETRY_WAIT` | 到达下一固定时刻 | `PRECHECK` | 否 |
| `SUCCESS_CAPTURED` | 下一交易日开始且窗口未结束 | `WAIT_SESSION` | 否 |
| `DAY_FAILED` | 下一交易日开始且连续无成功日数 < 3 | `WAIT_SESSION` | 否 |
| `DAY_ANOMALY` | 下一交易日开始且连续无成功日数 < 3 | `WAIT_SESSION` | 否 |
| `DAY_FAILED` 或 `DAY_ANOMALY` | 连续 3 个交易日无成功快照 | `PAUSED` | 否 |
| `WINDOW` 内 60 日均有最终记录 | 窗口结束 | `WINDOW_COMPLETE` | 否 |
| `WINDOW_COMPLETE` | 记录与证据门槛满足，可申请 A 评审 | `A_REVIEW_ELIGIBLE` | 否 |
| 任意运行态 | 窗口结束或人工停止 | `STOPPED` | 否 |

## 3. 成功后停止当日后续请求

当日一旦 `SUCCESS_CAPTURED`：

- 16:50、17:10 只写 scheduler 日志，状态保持 `SUCCESS_CAPTURED`
- 不得再次请求
- 不得生成新的成功快照覆盖已登记成功记录

## 4. 重试条件

允许进入下一重试时刻，必须同时满足：

1. 当日尚未 `SUCCESS_CAPTURED`
2. 前次结果不是不可重试的 `SCHEMA_FAIL` / `DAY_ANOMALY`
3. `attempt_no < 3`
4. 当前时刻是 16:50 或 17:10
5. 未 `PAUSED` / `STOPPED`

`DELAYED` 与 `REJECTED_DATE_MISMATCH` 可在当日剩余固定时刻重试；重试耗尽则 `DAY_FAILED`。

## 5. 错过时刻

- 错过 16:30：补记该时刻失败/漏跑记录，不得在 16:31–16:49 自行补发成功采集
- 错过 16:50：同样补记，等待 17:10；若 17:10 也错过，当日 `DAY_FAILED`
- 17:10 之后不得夜间补跑
- 任何漏跑都不得写成成功

## 6. 重复触发幂等

同一 `target_trade_date + slot + attempt_no` 只能有一次有效请求。  
重复触发必须：

- 不增加第二次请求
- 不覆盖已有 raw/manifest
- 写 scheduler 日志：`IDEMPOTENT_SKIP`
- 保持原状态

独立授权的人工复采若未来另案允许，必须使用新的 `capture_id` 追加，不得由 Scheduler 自动触发，也不得覆盖旧文件。

## 7. 进程重启

重启后必须：

1. 读取 StateStore
2. 恢复当日 `attempt_no` 和最终状态
3. 若存在未提交完成的 raw/manifest，按 EvidenceWriter 半文件规则处理，不得把半成品登记为成功
4. 若当日已成功，不得重跑请求
5. 若当日未成功且仍有未到的固定时刻且 `attempt_no<3`，回到 `WAIT_SESSION` 或 `RETRY_WAIT`
6. 不得重置请求次数

## 8. 跨日

- 新交易日开始时，当日 `attempt_no` 重置为 0
- 上一交易日若没有最终记录，必须补失败记录，不得补成功
- 窗口日期不因失败或暂停改写
- 非交易日不重置出额外采集日

## 9. 暂停与恢复

- `DAY_FAILED` 与 `DAY_ANOMALY` 都计入连续无成功交易日
- 连续 3 个交易日无成功快照：`PAUSED`
- 暂停期间停止自动调度
- 暂停日必须留失败/暂停记录
- 恢复必须另写独立审计事件，至少包含：恢复时间、授权来源、恢复原因、恢复后起始交易日
- 恢复后从下一个尚未结束的交易日继续
- 已失败日期不补成功
- 恢复不得改写冻结窗口

## 10. 禁止转移

- 任何状态不得转到“用前日名单写成今日成功”
- `DAY_FAILED` 不得改写成 `SUCCESS_CAPTURED`
- `WINDOW_COMPLETE` 不得自动变成 A 通过
- `A_REVIEW_ELIGIBLE` 不得自动变成 `PIT_QUALIFIED`
- `PAUSED` 不得自动恢复
