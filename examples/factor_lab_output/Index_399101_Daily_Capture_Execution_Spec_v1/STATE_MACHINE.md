# 采集任务状态机

本状态机只定义未来若授权运行时的状态，本包不执行。

## 状态

| 状态 | 含义 |
|---|---|
| `NOT_AUTHORIZED` | 采集未授权，默认状态 |
| `BLOCKED_CALENDAR_COVERAGE` | 本地日历未覆盖目标交易日 |
| `WINDOW_FROZEN` | 启动登记已写入 60 日窗口 |
| `WAIT_SESSION` | 等待目标交易日调度时刻 |
| `PRECHECK` | 检查交易日、日历、时钟、目录可写 |
| `REQUESTING` | 发起主跑或重试 |
| `VALIDATING` | 检查 HTTP、结构、dateStr、只数、哈希 |
| `SUCCESS_CAPTURED` | 当日成功快照已登记 |
| `RETRY_WAIT` | 等待下一次有限重试 |
| `DAY_FAILED` | 当日失败，已留独立记录 |
| `DAY_ANOMALY` | 当日异常，已留原始证据，不记成功 |
| `PAUSED` | 连续失败或其他阻断后暂停 |
| `WINDOW_COMPLETE` | 60 个交易日均已有最终记录 |
| `A_REVIEW_ELIGIBLE` | 达到申请 A 评审条件，尚未评审 |
| `STOPPED` | 停止，不再请求 |

## 主路径

```text
NOT_AUTHORIZED
  -> WINDOW_FROZEN          # 仅在另案启动授权且启动条件满足后
  -> WAIT_SESSION
  -> PRECHECK
  -> REQUESTING
  -> VALIDATING
  -> SUCCESS_CAPTURED | RETRY_WAIT | DAY_FAILED | DAY_ANOMALY
  -> WAIT_SESSION           # 下一个交易日
  -> WINDOW_COMPLETE
  -> A_REVIEW_ELIGIBLE
```

## 失败与阻断

- 日历缺失：`PRECHECK` -> `BLOCKED_CALENDAR_COVERAGE` 或当日 `DAY_FAILED`
- 主跑失败且仍有重试次数：`RETRY_WAIT` -> `REQUESTING`
- 重试耗尽：`DAY_FAILED`
- 连续 3 个交易日 `DAY_FAILED` / `DAY_ANOMALY`：`PAUSED`
- `PAUSED` 不得自动改窗口，不得回补缺口
- `WINDOW_COMPLETE` 不自动进入 B/C，也不自动判定 A 通过

## 禁止转移

- 任何状态都不得转到“用前日名单写成今日成功”
- `DAY_FAILED` 不得改写成 `SUCCESS_CAPTURED`
- `A_REVIEW_ELIGIBLE` 不得自动变成 `PIT_QUALIFIED`
