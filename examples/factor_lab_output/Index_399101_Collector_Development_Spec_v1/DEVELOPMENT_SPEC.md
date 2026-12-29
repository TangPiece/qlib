# Index_399101_Collector_Development_Spec_v1

本文件规定未来若另案授权开发时，采集器必须如何实现，以及如何证明实现符合已冻结协议和执行规格。  
本包不开发采集器，不请求接口，不写采集数据。

## 1. 目标与非目标

目标：给出独立轻量采集器的实现边界、模块接口、存储、测试和代码审查标准。

非目标：

- 不实现代码
- 不启动调度
- 不更新 Qlib 日历
- 不改 DataWarehouse / Registry
- 不把采集结果注册为 PIT 数据集
- 不回补历史缺口

## 2. 系统架构

采集器必须是独立模块，建议未来代码落点与现有研究脚本、Qlib bin、购买仓成分表隔离。本包不创建该代码目录。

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

模块边界：

| 模块 | 职责 | 禁止 |
|---|---|---|
| Scheduler | 仅在授权启动后按交易日 16:30/16:50/17:10 触发 | 非交易日触发成功采集 |
| CalendarReader | 只读 Qlib 交易日历 | 自写日期加减、更新日历 |
| Fetcher | 请求冻结主源并保存原始字节 | 把 download-history 当主源 |
| Validator | 日期、结构、只数、哈希 | 自动修正名单 |
| EvidenceWriter | 只追加写入 raw/manifest/log | 覆盖已有文件 |
| Parser | 仅对通过校验的成功响应生成解析表 | 解析失败仍记成功 |
| StateStore | 记录状态机与暂停 | 回补失败日 |
| AuditExporter | 生成 A1–A6 证据 | 自行宣布 A/B/C 通过 |
| Guard | 阻止写 Registry/Qlib/Forward/购买仓 | 任何旁路写入 |

## 3. 接口请求与响应处理

冻结主源：国证 `sample-detail/detail`  
冻结参数：`indexcode=399101&page=1&rows=1000`  
超时：40 秒  
单日最多 3 次请求。

处理顺序：

1. 记录 `request_started_at` UTC
2. 发起请求
3. 完整响应到达后记录 `retrieved_at` UTC，不得用请求开始时间替代
4. 计算原始字节 SHA256
5. 先落盘 raw，再解析
6. 校验 HTTP、JSON、`dateStr`、`seccode`、`n_codes`
7. 写 manifest；成功才写 parsed

`download-history`、新浪、当前截面接口不得作为主源。对照源若未来另案允许，只能写 crosscheck，不得改官方名单。

## 4. 交易日历与启动阻断

- 只读本地 Qlib 交易日历
- 当前已知日历末日：`2026-12-25`
- 目标日不在日历中：不得记成功，记 `CALENDAR_MISSING`
- 启动时若日历不覆盖未来交易日：`BLOCKED_CALENDAR_COVERAGE`
- 开发阶段不得为了让采集器可跑而更新日历；日历更新须另案授权

## 5. 调度实现

- 时区：调度 `Asia/Shanghai`，证据时间 UTC
- 主跑 16:30，重试 16:50、17:10
- 当日第 3 次结束后停止
- 漏跑必须补失败记录，不得补成功
- 本包不安装定时任务

## 6. 不可覆盖存储

未来若授权开发，输出根目录必须独立于：

- 购买仓 / 已迁移 `index_members`
- Registry
- Qlib bin
- Forward

写入规则：

- 原始文件名包含 `capture_id`、UTC 时间和 SHA256
- 打开模式只允许新建，不允许覆盖
- 若目标文件已存在：本次尝试失败并告警，不得改写旧文件
- 解析表、manifest、日志同样只追加或新建

人工复核只能新增 `review_append.jsonl`，不得改 raw 和原始 status。

## 7. 时间与时钟

- `publish_time` 默认 `null`
- `retrieved_at`：完整响应取得时间，UTC ISO-8601
- `available_time`：默认等于 `retrieved_at`
- `available_time >= retrieved_at`
- 每次记录 `clock_sync_status`
- 时钟未同步：可保留采集记录，但该次不得用于 B 阶段证据
- 收盘后取得的名单不得被任何下游写成当日收盘可用

## 8. ANOMALY 与暂停

隔离阈值沿用执行规格：

- `n_codes < 900` 或 `> 1100`
- 或相对上次成功增减超过 30 只

`ANOMALY` 不等于源数据错误。原件保留，不替代，不记成功。

连续 3 个交易日无成功快照：进入 `PAUSED`，停止自动调度。恢复须另记事件，不回补缺口。

## 9. 状态机、日志、告警、恢复

实现必须覆盖执行规格状态机，至少包括：

`NOT_AUTHORIZED` / `BLOCKED_CALENDAR_COVERAGE` / `WINDOW_FROZEN` / `WAIT_SESSION` / `PRECHECK` / `REQUESTING` / `VALIDATING` / `SUCCESS_CAPTURED` / `RETRY_WAIT` / `DAY_FAILED` / `DAY_ANOMALY` / `PAUSED` / `WINDOW_COMPLETE` / `A_REVIEW_ELIGIBLE` / `STOPPED`

日志分文件：scheduler / capture / alert。  
告警不授权补数。

## 10. A1–A6 证据自动生成

开发完成后，采集器应能导出：

- 窗口 60 日任务记录
- 每日最终状态
- 成功快照 `dateStr` 对照
- raw 清单与 SHA256 复核结果
- 失败原因
- 覆盖检测结果
- 三类结论分栏：A1–A6 原始状态、任务记录/证据管理结论、有效运行能力结论

导出器不得自动把 A 阶段写成完整 PASS。成功快照日数为 0 时，A3 必须导出 `N/A`。

## 11. 测试与验收

见测试计划。开发授权若未来给出，代码审查必须先于任何试运行。  
本包不做测试执行，因为尚无采集器代码，且禁止请求接口。

## 12. 隔离保护

开发实现不得：

- 写 Registry
- 改 `index_members.parquet`
- 改 Qlib bin 或日历
- 改 Forward
- 改已冻结研究包
- 把采集目录注册成 PRIMARY / PIT 数据集

## 13. 开发完成后的门禁

即使未来开发完成，仍须另案：

1. 独立代码审查
2. 试运行授权
3. 60 日观察
4. A 阶段独立评审

任一未完成，不得进入下一门。
