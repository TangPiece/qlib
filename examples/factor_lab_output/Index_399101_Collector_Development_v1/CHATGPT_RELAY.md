【Cursor 执行完成回传】Index_399101_Collector_Development_v1

Gate：
- status: COMPLETED_PENDING_INDEPENDENT_REVIEW
- overall: LOCAL_DEVELOPMENT_TEST_PASS_PENDING_INDEPENDENT_REVIEW
- chatgpt_review: PENDING
- 授权级别: LOCAL_DEVELOPMENT_AND_FIXTURE_TEST_ONLY
- Collector_Development: COMPLETED_PENDING_INDEPENDENT_REVIEW
- Collector_Runtime: NOT_AUTHORIZED
- Real_API_Request: NOT_AUTHORIZED，次数 0
- New_Data_Capture: NOT_AUTHORIZED，次数 0
- Scheduler_Installed: FALSE
- Long_Running_Process: NOT_STARTED
- T01-T28: 28 PASS / 0 FAIL / 0 BLOCKED / 0 NOT_RUN
- 日频 PIT: FAIL
- 历史口径: MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
- Registry: UNCHANGED
- DataWarehouse: UNCHANGED
- Qlib: UNCHANGED，日历末日仍为 2026-12-25
- Forward: UNTOUCHED（90 文件）
- Phase 4: NOT_AUTHORIZED
- Paper=NO，Live=NO

哈希：
- Technical Revision v1 combined SHA256 仍为 21b1e41df7339a7116f317e4301fce331c422acaef5a88cbeb1198d1a952d698
- 执行规格补充 combined SHA256 仍为 4676f526e8d2e578956a37f0ba82a669268a207fdfe004a119d72c948ec794dd
- 原 Development Spec v1 combined SHA256 仍为 88b9fa41d920040b941e6670a55ae685d5b963cf965d100dea36331ad7823749
- v1.1 三份冻结文件哈希未变
- index_members SHA256 仍为 d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
- Forward tree SHA256 仍为 e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
- Registry 五文件哈希未变
- Qlib 日历 SHA256 仍为 e3e92e2aed82a82379450f97cb0c3aa607b4c7d54feee0e6c6313e74e3a78572

已实现模块：
- Scheduler / CalendarReader / ClockChecker / Fetcher / Validator / EvidenceWriter / Parser / StateStore / AuditExporter / IsolationGuard / Alerter / Collector

冻结执行事实：
- capture_id = 399101_<target_trade_date>_<attempt_no>_<request_started_at_utc>
- 主源参数仍为 indexcode=399101&page=1&rows=1000
- 超时 40 秒，单日最多 3 次，时刻 16:30/16:50/17:10 Asia/Shanghai
- 默认 Fetcher 无 Fixture 时拒绝真实网络，real_request_count=0
- 默认 runtime 启动返回 NOT_AUTHORIZED
- raw 只新建不覆盖；SHA256 复核失败不记成功
- retrieved_at 为完整响应后 UTC 时间；publish_time 保持 null
- UNSYNCED / UNKNOWN 不得用于 B
- 成功快照日数为 0 时 A3=N/A，导出器不自动宣布 A/B/C 通过
- 连续 3 个无成功交易日进入 PAUSED；无恢复事件不得自动恢复
- 成功后后续时刻不再请求；重复触发 IDEMPOTENT_SKIP
- 重启后 attempt_no 不重置
- 半文件不得登记成功

T01-T28 摘要：
- T01 非交易日不请求 PASS
- T02 BLOCKED_CALENDAR_COVERAGE PASS
- T03 DELAYED / REJECTED_DATE_MISMATCH PASS
- T04 SCHEMA_FAIL / DAY_FAILED PASS
- T05 DAY_ANOMALY 且原件保留 PASS
- T06 最多 3 次后 DAY_FAILED PASS
- T07 空响应 DAY_FAILED 且不前值填充 PASS
- T08 拒绝覆盖且旧哈希不变 PASS
- T09 SHA256 复核失败不记成功 PASS
- T10 retrieved_at 早于请求开始则失败 PASS
- T11 UNSYNCED 可留 A 观察但不得用于 B PASS
- T12 连续 3 日无成功进入 PAUSED PASS
- T13 写 Registry 被拒绝 PASS
- T14 60 日零成功，A3=N/A，silent_missing=0，不得自动 PASS PASS
- T15 人工复核 raw 哈希不变 PASS
- T16 A1-A6 与 A/B/C 三类结论分栏存在 PASS
- T17 成功后 16:50 与 17:10 不再请求 PASS
- T18 重启后 attempt_no 仍为 1 PASS
- T19 重复触发 IDEMPOTENT_SKIP PASS
- T20 同日不同名单 DUPLICATE 且两份 raw 保留 PASS
- T21 半文件可识别且不得成功 PASS
- T22 磁盘写入失败进入 PAUSED 并告警 PASS
- T23 UNKNOWN 不得用于 B PASS
- T24 时钟异常告警且 B 阻断 PASS
- T25 路径穿越与符号链接拒绝 PASS
- T26 全部保护区拦截 PASS
- T27 无恢复事件不得自动恢复，恢复后不回补 PASS
- T28 错过时刻记当日失败，次日重新计数 PASS

限制事实：
- 本机默认时钟检测方法未纳入 T01-T28，时钟可靠性仍为 NOT_VERIFIED
- live Fetcher 未实现
- 官方 publish_time 仍无证据
- T01-T28 PASS 只代表本地开发与固定样例测试通过
- 勿重跑已完成的 v1 / v1.1 / 执行规格、Phase 3A / Phase 3B / 399101 资格审计、Development Spec v1、技术审查准备包、Technical Revision v1
