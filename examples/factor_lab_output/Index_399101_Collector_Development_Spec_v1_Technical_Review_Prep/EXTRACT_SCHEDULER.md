# Scheduler 规格原文提取

提取原则：只摘 Development Spec 及其架构/接口/测试/风险原文。开发规格未展开、但正文声明必须覆盖的冻结执行规格，另栏对照，不改写开发规格。

## 1. 16:30 / 16:50 / 17:10 调度

来源：`DEVELOPMENT_SPEC.md` 第 5 节，第 76–82 行

```text
## 5. 调度实现

- 时区：调度 `Asia/Shanghai`，证据时间 UTC
- 主跑 16:30，重试 16:50、17:10
- 当日第 3 次结束后停止
- 漏跑必须补失败记录，不得补成功
- 本包不安装定时任务
```

来源：`DEVELOPMENT_SPEC.md` 第 2 节模块表，第 39 行

```text
| Scheduler | 仅在授权启动后按交易日 16:30/16:50/17:10 触发 | 非交易日触发成功采集 |
```

来源：`ARCHITECTURE.md` 第 7 行

```text
PRE -->|通过| SCH[Scheduler 16:30/16:50/17:10]
```

开发规格未写明：

- 进程如何在三个时刻被唤醒
- 错过某一时刻后是否立即补触发，还是等到下一固定时刻
- 16:30 已成功后，16:50 / 17:10 是否仍进入调度
- 非交易日调度进程是否启动

冻结执行规格对照（开发规格要求实现覆盖，但开发规格正文未复述全文）：

`Index_399101_Daily_Capture_Execution_Spec_v1` 第 4 节：

```text
| 主跑 | 16:30 | 第一次请求 |
| 重试 1 | 16:50 | 仅当主跑未成功 |
| 重试 2 | 17:10 | 仅当重试 1 仍未成功 |

- 非交易日不调度
- 当日 17:10 重试结束后仍未成功，记失败并停止，不得夜间无限重试
- 不得在次日用新名单补写昨日成功快照
- 漏跑必须补记失败记录，不得静默缺失
```

## 2. 单日最多 3 次请求

来源：`DEVELOPMENT_SPEC.md` 第 3 节，第 53–54 行

```text
超时：40 秒
单日最多 3 次请求。
```

来源：`TEST_PLAN.md` T06

```text
| T06 | 故障注入 | HTTP 500 / 超时 | 最多 3 次，之后 DAY_FAILED |
```

开发规格未写明：第 4 次请求如何被拒绝的接口契约。执行规格第 9 节写明「1 次主跑 + 2 次重试」。

## 3. 进程重启、重复触发、跨日恢复

Development Spec 已写：

- 漏跑必须补失败记录，不得补成功（第 5 节）
- 状态至少包括 `WAIT_SESSION` / `PRECHECK` / `REQUESTING` / `VALIDATING` / `SUCCESS_CAPTURED` / `RETRY_WAIT` / `DAY_FAILED` / `DAY_ANOMALY` / `PAUSED`（第 9 节）

Development Spec 未写明：

- 进程重启后如何读取 StateStore 并恢复当日状态
- 同一时刻被重复触发时如何防止第二次请求或第二次成功登记
- 跨日时如何关闭上一日并打开下一日
- `WAIT_SESSION` 到 `PRECHECK` 的转移条件
- 已 `SUCCESS_CAPTURED` 后再触发的行为

`MODULE_INTERFACES.md` StateStore 仅写：

```text
- 记录每日最终状态、连续失败计数、暂停标记、窗口冻结信息
```

未给出重启恢复接口、锁或幂等键。

`RISK_MATRIX.md`：

```text
| 重复运行 | 同日多次启动 | 新 capture_id | 覆盖旧 raw |
| 漏跑 | 无当日记录 | 补失败记录 | 次日补成功 |
```

重复运行的开发要求是「新 capture_id」，不是「禁止第二次请求」。是否允许同日额外请求，开发规格未单独冻结。

冻结执行规格对照：

- 同一交易日每次尝试都是新 `capture_id`
- 成功快照一经登记，不得被后续重跑改写
- 若同日出现多份不同名单，全部保留，状态记 `DUPLICATE`，不得静默挑选覆盖
- 恢复后从下一个尚未结束的交易日继续；已失败日期不补成功

## 4. 连续 3 个交易日无成功快照后的暂停及恢复

来源：`DEVELOPMENT_SPEC.md` 第 8 节，第 121 行

```text
连续 3 个交易日无成功快照：进入 `PAUSED`，停止自动调度。恢复须另记事件，不回补缺口。
```

来源：`TEST_PLAN.md` T12

```text
| T12 | 单元 | 连续 3 日无成功 | 进入 PAUSED |
```

来源：`RISK_MATRIX.md`

```text
| 连续失败 | 3 日无成功 | PAUSED | 自动延长窗口或回补 |
```

开发规格未写明：

- 「无成功快照」是否包含 `DAY_ANOMALY`
- 暂停日是否必须继续记失败/暂停记录
- 恢复事件的字段、授权主体、从哪一日继续
- 恢复后是否检查日历覆盖

冻结执行规格对照：

```text
- 连续 3 个交易日 DAY_FAILED / DAY_ANOMALY：PAUSED
- PAUSED 不得自动改窗口，不得回补缺口
- 暂停期间窗口日期仍继续流逝；暂停日必须记失败/暂停记录，不得事后补成功
- 恢复：必须另记恢复事件；恢复后从下一个尚未结束的交易日继续；已失败日期不补成功
- 连续失败：告警并暂停自动调度，等待人工/独立决定是否恢复
```

开发规格把 `DAY_ANOMALY` 是否计入「连续 3 日无成功」未写死；执行规格将 `DAY_FAILED` / `DAY_ANOMALY` 都计入暂停条件。

## 5. 状态机原文

来源：`DEVELOPMENT_SPEC.md` 第 9 节，第 123–130 行

```text
## 9. 状态机、日志、告警、恢复

实现必须覆盖执行规格状态机，至少包括：

`NOT_AUTHORIZED` / `BLOCKED_CALENDAR_COVERAGE` / `WINDOW_FROZEN` / `WAIT_SESSION` / `PRECHECK` / `REQUESTING` / `VALIDATING` / `SUCCESS_CAPTURED` / `RETRY_WAIT` / `DAY_FAILED` / `DAY_ANOMALY` / `PAUSED` / `WINDOW_COMPLETE` / `A_REVIEW_ELIGIBLE` / `STOPPED`

日志分文件：scheduler / capture / alert。
告警不授权补数。
```

开发规格列出了状态名，但没有转移表。完整转移规则在冻结执行规格 `STATE_MACHINE.md`，本包只读对照，不把它改写成开发规格已展开。

执行规格状态机主路径：

```text
NOT_AUTHORIZED
  -> WINDOW_FROZEN
  -> WAIT_SESSION
  -> PRECHECK
  -> REQUESTING
  -> VALIDATING
  -> SUCCESS_CAPTURED | RETRY_WAIT | DAY_FAILED | DAY_ANOMALY
  -> WAIT_SESSION
  -> WINDOW_COMPLETE
  -> A_REVIEW_ELIGIBLE
```

执行规格禁止转移：

```text
- 任何状态都不得转到“用前日名单写成今日成功”
- DAY_FAILED 不得改写成 SUCCESS_CAPTURED
- A_REVIEW_ELIGIBLE 不得自动变成 PIT_QUALIFIED
```

## 6. 对应测试

| 审查点 | 开发规格测试 | 执行状态 |
|---|---|---|
| 非交易日不发请求 | T01 | 未执行 |
| 日历覆盖不足 | T02 | 未执行 |
| 单日最多 3 次 | T06 | 未执行 |
| 连续 3 日无成功进入 PAUSED | T12 | 未执行 |
| 16:30/16:50/17:10 时刻本身 | 无独立用例 | 未覆盖 |
| 进程重启 | 无独立用例 | 未覆盖 |
| 重复触发 | 无独立用例；风险矩阵仅要求新 capture_id | 未覆盖 |
| 跨日恢复 | 无独立用例 | 未覆盖 |
| 暂停后恢复 | 无独立用例；仅规定恢复须另记事件 | 未覆盖 |
| 漏跑补失败记录 | 无独立用例 | 未覆盖 |
