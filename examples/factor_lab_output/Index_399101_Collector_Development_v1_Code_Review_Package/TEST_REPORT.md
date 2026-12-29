# T01–T28 测试报告

代码版本：Index_399101_Collector_Development_v1  
执行条件：本地固定样例，无真实官方接口。  
结果：28/28 PASS，0 FAIL，0 BLOCKED，0 NOT_RUN。

| ID | 预期 | 实际摘要 | 状态 |
|---|---|---|---|
| T01 | 非交易日不请求 | WAIT_SESSION，requested=false | PASS |
| T02 | 日历覆盖不足 | BLOCKED_CALENDAR_COVERAGE，无请求 | PASS |
| T03 | 日期不匹配 | DELAYED / REJECTED_DATE_MISMATCH | PASS |
| T04 | 缺字段 / 非 JSON | DAY_FAILED | PASS |
| T05 | 只数异常 | DAY_ANOMALY，原件保留 | PASS |
| T06 | HTTP 500 / 超时 | 3 次后 DAY_FAILED | PASS |
| T07 | 空响应 | DAY_FAILED，不前值填充 | PASS |
| T08 | 目标 raw 已存在 | DAY_FAILED，旧哈希不变 | PASS |
| T09 | SHA256 复核失败 | 不记成功 | PASS |
| T10 | retrieved_at 早于请求开始 | 不记成功 | PASS |
| T11 | UNSYNCED | A 观察可成功，B 不可用 | PASS |
| T12 | 连续 3 日无成功 | PAUSED，后续不调度 | PASS |
| T13 | 写 Registry | Guard 拒绝 | PASS |
| T14 | 60 日零成功 | A3=N/A，silent_missing=0，不得自动 PASS | PASS |
| T15 | 人工复核 | raw 哈希不变 | PASS |
| T16 | A1–A6 分栏 | A/B/C 三类结论分栏存在 | PASS |
| T17 | 成功后不再请求 | 后续时刻请求次数不增加 | PASS |
| T18 | 重启恢复 | attempt_no 仍为 1 | PASS |
| T19 | 重复触发幂等 | IDEMPOTENT_SKIP | PASS |
| T20 | 同日不同名单 | DUPLICATE，两份 raw 保留 | PASS |
| T21 | 半文件 | 非成功，可识别 | PASS |
| T22 | 磁盘写入失败 | PAUSED 并告警 | PASS |
| T23 | UNKNOWN | 不得用于 B，不得记 SYNCED | PASS |
| T24 | 漂移和检测失败 | 告警，B 阻断 | PASS |
| T25 | 穿越与符号链接 | 拒绝 | PASS |
| T26 | 全部保护区 | 全部拒绝 | PASS |
| T27 | 暂停后恢复 | 无事件不恢复；恢复后不回补 | PASS |
| T28 | 错过时刻与跨日 | 当日 DAY_FAILED；次日重新计数 | PASS |

完整输入、步骤、实际结果见 `TEST_REPORT_T01_T28.json`。

即使 28 项全部 PASS，也只代表本地开发与固定样例测试通过，不代表运行资格或 PIT 资格。
