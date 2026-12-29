# Index_399101_Collector_Development_Spec_v1 Technical Revision v1

本文件是 Development Spec v1 的定点修订稿。  
只补严实现级规则，不修改已冻结 v1.1 协议和执行规格。  
本包不开发采集器，不执行测试，不请求接口。

原 Development Spec v1 正文保持原文件不变，combined SHA256 仍为 `88b9fa41d920040b941e6670a55ae685d5b963cf965d100dea36331ad7823749`。

## 1. 目标与非目标

目标：把未来若另案授权开发时必须遵守的调度、证据、时钟、隔离和测试规则写到可审查的实现级。

非目标：不实现代码；不启动调度；不更新 Qlib 日历；不改 DataWarehouse / Registry；不把采集结果注册为 PIT 数据集；不回补历史缺口。

## 2. 系统架构

采集器必须是独立模块。所有写文件入口必须经过 IsolationGuard。本包不创建代码目录。

```text
[Scheduler]
    -> [Precheck: calendar / clock / disk / auth]
    -> [Fetcher: CNI detail page=1 rows=1000]
    -> [EvidenceWriter: temp -> fsync -> commit raw]
    -> [Validator: HTTP / schema / dateStr / n_codes]
    -> [EvidenceWriter: commit manifest]
    -> [Parser: success-only parsed table]
    -> [StateStore: day status / pause / window]
    -> [AuditExporter: A1-A6 evidence pack]
    -> [Alerter]
[IsolationGuard] 拦截上述全部写入口
```

| 模块 | 职责 | 禁止 |
|---|---|---|
| Scheduler | 仅在授权启动后按交易日 16:30/16:50/17:10 触发 | 成功后继续请求；非交易日成功采集 |
| CalendarReader | 只读 Qlib 交易日历 | 自写日期加减、更新日历 |
| ClockChecker | 判定 SYNCED / UNSYNCED / UNKNOWN | 把 UNKNOWN 当成 SYNCED |
| Fetcher | 请求冻结主源并保存原始字节 | 把 download-history 当主源 |
| Validator | 日期、结构、只数、哈希 | 自动修正名单 |
| EvidenceWriter | 临时文件、持久化、提交 raw/manifest/parsed | 覆盖已有文件；绕过 Guard |
| Parser | 仅对通过校验的成功响应生成解析表 | 解析失败仍记成功；改写 raw |
| StateStore | 记录状态机、请求次数、暂停 | 重启后重置当日次数；回补失败日 |
| AuditExporter | 生成 A1–A6 证据 | 自行宣布 A/B/C 通过 |
| IsolationGuard | 规范化路径并拒绝保护区写入 | 任何旁路写入 |
| Alerter | 按契约发告警并写 alert 日志 | 用告警授权补数 |

## 3. 接口请求与响应处理

冻结主源：国证 `sample-detail/detail`  
冻结参数：`indexcode=399101&page=1&rows=1000`  
超时：40 秒  
单日最多 3 次请求。进程重启不得重置该计数。

处理顺序：

1. 记录 `request_started_at` UTC
2. 发起请求
3. 完整响应到达后记录 `retrieved_at` UTC，不得用请求开始时间替代
4. 记录 `request_finished_at` UTC；无完整响应时 `retrieved_at` 可空，但必须留下失败证据
5. 计算原始字节 SHA256
6. EvidenceWriter 以临时文件写入 raw，fsync 后提交为最终 raw；目标已存在则失败
7. 再校验 HTTP、JSON、`dateStr`、`seccode`、`n_codes`
8. 提交 manifest；仅当 raw 与 manifest 都提交成功且校验通过，才允许登记成功
9. 成功才写 parsed；parsed 失败不得影响或覆盖 raw 原件

`download-history`、新浪、当前截面接口不得作为主源。

## 4. 交易日历与启动阻断

- 只读本地 Qlib 交易日历
- 当前已知日历末日：`2026-12-25`
- 目标日不在日历中：不得记成功，记 `CALENDAR_MISSING` / `DAY_FAILED`
- 启动时若日历不覆盖未来交易日：`BLOCKED_CALENDAR_COVERAGE`
- 本包不更新日历；日历更新须另案授权

## 5. 调度实现

详见 `SCHEDULER_STATE_TRANSITIONS.md`。

强制规则：

- 时区：调度 `Asia/Shanghai`，证据时间 UTC
- 主跑 16:30，重试 16:50、17:10
- 16:30 已成功取得有效快照后，16:50 和 17:10 不得再请求
- 仅前次未取得有效成功快照时，才允许进入下一重试时刻
- 当日第 3 次结束后停止
- 错过预定时刻不得事后补造成功采集
- 漏跑必须补失败记录，不得补成功
- 重复触发必须幂等
- 跨交易日按冻结规则重置每日请求计数；上一日若无最终记录，必须补失败记录
- 本包不安装定时任务

## 6. 不可覆盖存储

详见 `EVIDENCEWRITER_COMMIT_RECOVERY.md`。

`capture_id` 必须采用冻结执行规格公式：

`399101_<target_trade_date>_<attempt_no>_<request_started_at_utc>`

- `attempt_no` 从 1 开始，主跑为 1，重试为 2、3
- 时间戳使用 UTC，文件名去掉冒号
- 原始文件名必须包含 SHA256 前 16 位以上
- 禁止 `latest.json` 这类固定可覆盖文件名
- 目标文件已存在：本次尝试失败并告警，不得改写旧文件
- 同日不同名单必须保留全部原始响应，状态记 `DUPLICATE`，不得静默挑选覆盖
- 人工复核只能新增 `review_append.jsonl`

## 7. 时间与时钟

详见 `CLOCKCHECKER_RULES.md`。

- `publish_time` 无官方证据时为 `null`
- `retrieved_at`：完整响应取得时间，UTC ISO-8601
- `available_time`：无更早官方证据时等于 `retrieved_at`
- `available_time >= retrieved_at`
- 必须记录 `request_started_at`、`request_finished_at`、`retrieved_at`
- `clock_sync_status` 只能是 `SYNCED` / `UNSYNCED` / `UNKNOWN`
- `UNSYNCED`、`UNKNOWN`、状态缺失：该次不得用于 B 阶段证据
- 时钟异常可保留 A 阶段观察记录，但必须标记时间证据异常
- 收盘后取得的名单不得被任何下游写成当日收盘可用
- 不得降低 v1.1 的 A/B/C 准入要求

## 8. ANOMALY、DUPLICATE 与暂停

隔离阈值沿用执行规格：`n_codes < 900` 或 `> 1100`，或相对上次成功增减超过 30 只。  
`ANOMALY` 不等于源数据错误。原件保留，不替代，不记成功。  
`DAY_FAILED` 和 `DAY_ANOMALY` 均计入连续无成功交易日。  
连续 3 个交易日无成功快照：进入 `PAUSED`，停止自动调度。  
暂停恢复必须产生独立审计事件，不得回补缺口。

## 9. 状态机、日志、告警、恢复

状态至少包括：

`NOT_AUTHORIZED` / `BLOCKED_CALENDAR_COVERAGE` / `WINDOW_FROZEN` / `WAIT_SESSION` / `PRECHECK` / `REQUESTING` / `VALIDATING` / `SUCCESS_CAPTURED` / `RETRY_WAIT` / `DAY_FAILED` / `DAY_ANOMALY` / `DUPLICATE` / `PAUSED` / `WINDOW_COMPLETE` / `A_REVIEW_ELIGIBLE` / `STOPPED`

`WINDOW_COMPLETE`、`A_REVIEW_ELIGIBLE` 不得自动触发资格升级。  
`DAY_FAILED` 不得改写成 `SUCCESS_CAPTURED`。  
完整转移表见 `SCHEDULER_STATE_TRANSITIONS.md`。

日志分文件：scheduler / capture / alert。  
告警不授权补数。

## 10. A1–A6 证据自动生成

导出窗口 60 日任务记录、每日最终状态、成功快照 `dateStr` 对照、raw 清单与 SHA256 复核、失败原因、覆盖检测，以及三类结论分栏。  
导出器不得自动把 A 阶段写成完整 PASS。成功快照日数为 0 时，A3 必须导出 `N/A`。  
本观察窗口 A 阶段结论上限仍为 `TASK_RECORD_AND_EVIDENCE_MANAGEMENT_PASS`，不得写成 `EFFECTIVE_DAILY_CAPTURE_OPERATIONAL_PASS`。

## 11. 测试与验收

见 `TEST_PLAN_T01_T28.md`。保留 T01–T16，新增 T17–T28。  
全部测试使用本地固定样例，不请求真实接口。  
本包不执行测试，全部保持 `NOT_RUN`。  
开发授权若未来给出，代码审查必须先于任何试运行。

## 12. 隔离保护

详见 `ISOLATIONGUARD_DESIGN.md`。

所有写入口必须经过 IsolationGuard。保护范围不得缩小：

- Registry
- `index_members` 及购买仓原件
- Qlib bin
- Qlib 日历
- Forward
- 已冻结研究包

不得把采集目录注册成 PRIMARY / PIT 数据集。

## 13. 开发完成后的门禁

即使未来开发完成，仍须另案：独立代码审查、试运行授权、60 日观察、A 阶段独立评审。  
任一未完成，不得进入下一门。  
本修订稿通过评审也不等于开发授权。
