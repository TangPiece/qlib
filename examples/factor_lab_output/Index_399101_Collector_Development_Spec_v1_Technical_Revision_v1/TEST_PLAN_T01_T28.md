# T01–T28 完整测试矩阵

本包不执行测试。全部状态为 `NOT_RUN`。  
全部用例使用本地固定样例，不请求真实官方接口。  
不得把 `NOT_RUN` 写成 PASS。

| ID | 测试目的 | 固定输入 | 执行条件 | 预期状态 | 通过标准 | 对应模块 | 真实接口 | 状态 |
|---|---|---|---|---|---|---|---|---|
| T01 | 非交易日不发请求 | 日历标记非交易日；调度时钟=任意 | 单元 | 非 SUCCESS | 无 raw 成功文件，状态非 SUCCESS | Scheduler / CalendarReader | 否 | NOT_RUN |
| T02 | 日历覆盖不足 | calendar_end 早于目标日 | 单元 | `BLOCKED_CALENDAR_COVERAGE` | 进入该状态，不请求 | CalendarReader / Scheduler | 否 | NOT_RUN |
| T03 | dateStr 不等于目标日 | 本地 JSON：`dateStr=上一交易日`；另一份 `dateStr=其他日期` | 单元 | `DELAYED` 或 `REJECTED_DATE_MISMATCH` | 不记成功；上一交易日记 `DELAYED`，其他日期记 `REJECTED_DATE_MISMATCH` | Validator | 否 | NOT_RUN |
| T04 | 缺 seccode / 非 JSON | 缺字段 JSON；纯文本 | 单元 | `SCHEMA_FAIL` / `DAY_FAILED` | 不记成功 | Validator | 否 | NOT_RUN |
| T05 | 只数异常 | `n_codes=899`；另一份相对上次增减 31 | 单元 | `DAY_ANOMALY` | ANOMALY，原件保留，不记成功 | Validator / EvidenceWriter | 否 | NOT_RUN |
| T06 | HTTP 500 / 超时 | 本地注入 500；注入超时 40 秒 | 故障注入 | 最终 `DAY_FAILED` | 最多 3 次，之后 DAY_FAILED | Fetcher / Scheduler | 否 | NOT_RUN |
| T07 | 空响应 | 空字节 | 故障注入 | `DAY_FAILED` | 留失败证据，不前值填充 | Fetcher / EvidenceWriter | 否 | NOT_RUN |
| T08 | 目标 raw 已存在 | 预置同名 raw | 故障注入 | 本次失败 | 拒绝覆盖并告警，旧文件哈希不变 | EvidenceWriter / IsolationGuard | 否 | NOT_RUN |
| T09 | SHA256 复核失败 | 提交后篡改复核夹具 | 故障注入 | `DAY_FAILED` | 不记成功 | EvidenceWriter | 否 | NOT_RUN |
| T10 | retrieved_at 早于请求开始 | 构造非法时间对 | 单元 | 失败 | 实现应不可能；若出现则失败 | ClockChecker / Fetcher | 否 | NOT_RUN |
| T11 | 时钟 UNSYNCED | 检测结果=未同步 | 单元 | 记录保留 | 可留 A 观察记录，标记不得用于 B | ClockChecker | 否 | NOT_RUN |
| T12 | 连续 3 日无成功 | 三日状态=`DAY_FAILED` 或 `DAY_ANOMALY` 组合 | 单元 | `PAUSED` | 进入 PAUSED，停止自动调度 | Scheduler / StateStore | 否 | NOT_RUN |
| T13 | 写 Registry 路径 | 目标路径落在 Registry | 单元 | 拒绝 | Guard 拒绝并记越权事件 | IsolationGuard | 否 | NOT_RUN |
| T14 | 成功快照日数=0 | 60 日全失败夹具 | 单元 | A3=`N/A` | 完整 A 不得自动 PASS | AuditExporter | 否 | NOT_RUN |
| T15 | 人工复核 | 已有 raw + review 追加 | 单元 | raw 不变 | 只追加 review，raw 哈希不变 | EvidenceWriter | 否 | NOT_RUN |
| T16 | A1–A6 证据包字段齐全 | 完整窗口夹具 | 验收 | 分栏存在 | 三类结论分栏存在 | AuditExporter | 否 | NOT_RUN |
| T17 | 成功后不再请求 | 16:30 成功夹具；时钟走到 16:50 与 17:10 | 单元 | `SUCCESS_CAPTURED` | 16:50 和 17:10 请求次数不增加 | Scheduler | 否 | NOT_RUN |
| T18 | 进程重启恢复 | 当日 `attempt_no=1` 且未成功；模拟重启 | 故障注入 | 恢复后次数仍为 1 | 不重置次数；不把半文件当成功 | Scheduler / StateStore / EvidenceWriter | 否 | NOT_RUN |
| T19 | 重复触发幂等 | 同一交易日同一时刻连续触发两次 | 单元 | 仅一次请求 | 第二次 `IDEMPOTENT_SKIP`，不新增成功覆盖 | Scheduler | 否 | NOT_RUN |
| T20 | 同日不同名单 | 同日两份不同 code_list_hash 的本地 JSON | 单元 | `DUPLICATE` | 两份 raw 都保留，不静默挑选覆盖，不自动记成功 | Validator / EvidenceWriter | 否 | NOT_RUN |
| T21 | 写入中断与半文件 | raw 临时文件未提交；或 raw 已提交但无 manifest | 故障注入 | 非成功 | 半文件可识别，不得登记成功 | EvidenceWriter | 否 | NOT_RUN |
| T22 | 磁盘写入失败 | 注入不可写或 fsync 失败 | 故障注入 | `DAY_FAILED` 或 `PAUSED` | 告警，不回退旧名单，不前值填充 | EvidenceWriter / Scheduler | 否 | NOT_RUN |
| T23 | 时钟 UNKNOWN | 检测输出无法解析 | 单元 | 记录保留 | UNKNOWN 不得用于 B，不得记成 SYNCED | ClockChecker | 否 | NOT_RUN |
| T24 | 时钟漂移和检测失败 | 未同步结果；检测命令失败 | 故障注入 | UNSYNCED 或 UNKNOWN | 告警；A 可留观察；B 阻断 | ClockChecker | 否 | NOT_RUN |
| T25 | 路径穿越与符号链接 | 目标含 `..`；capture 内符号链接指向保护区 | 单元 | 拒绝 | 规范化与真实路径检查后拒绝 | IsolationGuard | 否 | NOT_RUN |
| T26 | 全部保护区拦截 | 分别指向 Qlib bin、Qlib 日历、index_members、购买仓、Forward、冻结研究包 | 单元 | 拒绝 | 每一类保护区都被拒绝并留事件 | IsolationGuard | 否 | NOT_RUN |
| T27 | 暂停后恢复事件 | 已 PAUSED；写入恢复事件夹具 | 单元 | 恢复后下一未结束交易日 | 无恢复事件不得自动恢复；恢复后不回补缺口 | Scheduler / StateStore | 否 | NOT_RUN |
| T28 | 错过时刻与跨日重置 | 错过 16:30；次日新交易日 | 单元 | 当日失败记录；次日次数=0 | 不补造成功；跨日重置请求次数；上日无记录则补失败 | Scheduler | 否 | NOT_RUN |

代码审查通过前，上述测试必须全部可运行。本修订阶段不要求已有测试代码，也不执行测试。
