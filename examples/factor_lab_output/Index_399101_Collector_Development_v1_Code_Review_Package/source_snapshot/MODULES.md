# Index_399101_Collector_Development_v1 模块说明

本目录是独立采集器本地开发代码。默认拒绝真实网络，默认拒绝真实启动。

| 模块 | 文件 | 职责 |
|---|---|---|
| Collector | collector.py | 编排状态机、证据提交与恢复 |
| Scheduler | scheduler.py | 16:30/16:50/17:10 触发、幂等、成功后停请求 |
| CalendarReader | calendar_reader.py | 只读交易日历 |
| ClockChecker | clock_checker.py | SYNCED / UNSYNCED / UNKNOWN |
| Fetcher | fetcher.py | 仅 Fixture 适配；无适配器则拒绝真实请求 |
| Validator | validator.py | HTTP/结构/dateStr/只数 |
| EvidenceWriter | evidence_writer.py | temp -> fsync -> SHA256 -> 最终文件 |
| Parser | parser.py | 仅成功后写 parsed |
| StateStore | state_store.py | 次数、暂停、最终状态持久化 |
| IsolationGuard | isolation_guard.py | 全部写入入口 |
| Alerter | alerter.py | 告警追加，不授权补数 |
| AuditExporter | audit_exporter.py | A1–A6 分栏导出，不自动 PASS |

测试入口：`tests/run_t01_t28.py`
