【Cursor 执行完成回传】Index_399101_Collector_Development_v1_Code_Review_Package 补充证据

Gate：
- status: REVIEW_PACKAGE_SUPPLEMENT_SUBMITTED_PENDING_INDEPENDENT_REVIEW
- chatgpt_independent_review: PENDING
- LOCAL_DEVELOPMENT_AND_FIXTURE_TEST_PASS: 未获独立批准
- 源代码: 未修改
- 测试: 未修改，未重跑
- Collector_Runtime: NOT_AUTHORIZED
- Real_API_Request: 0
- New_Data_Capture: 0
- Scheduler_Installed: FALSE
- PROCESS_LEVEL_RECOVERY: PROCESS_LEVEL_RECOVERY_NOT_VERIFIED
- 时钟可靠性: NOT_VERIFIED
- live Fetcher: 未实现
- 日频 PIT: FAIL
- Forward: UNTOUCHED（90 文件）
- Paper=NO，Live=NO

T18：
- 持久化字段含 status / paused / current_trade_date / attempt_no / consecutive_no_success / day_final
- 写入链：StateStore.save -> IsolationGuard.write_state_bytes
- 读取链：Collector.__init__ 调用 StateStore.load；recover 再次 load
- T18 实际为第一次 HTTP 500 后 attempt_no=1，再重建 Collector 并 recover，次数仍为 1
- 无 OS 级 kill/restart 测试
- 明确标记 PROCESS_LEVEL_RECOVERY_NOT_VERIFIED

T22：
- DISK_WRITE_FAILED 在 collector._run_attempt 中直接设置 paused=True 并返回 PAUSED
- 该路径不调用 _finalize_day，因此不增加 consecutive_no_success
- 三日规则由 _bump_no_success 独立执行，阈值 3
- 恢复入口 apply_resume_event 不区分暂停原因，恢复后 backfill=False
- 暂停期间 trigger 不发请求

T26 检索事实：
- 采集器运行写盘集中在 IsolationGuard.write_new_bytes / append_bytes / write_state_bytes
- EvidenceWriter / StateStore / Alerter / Collector 日志与 gaps / AuditExporter 均调用上述 Guard 方法
- Guard 自身会 mkdir capture 根，并直接 append deny_events.jsonl
- 若构造时把 capture 根指到保护区，Guard.__init__ 当前不会再做保护区拒绝
- 运行代码未发现 Path.write_bytes / write_text / shutil / os.rename / socket / urllib / requests / httpx
- clock_checker 仅用 subprocess 只读执行 systemsetup
- write_new_bytes 使用 O_EXCL；检查与打开之间仍有 TOCTOU 窗口
- write_state_bytes 对残留 state tmp 直接 unlink
- 测试夹具存在直接写盘，但不属于采集器运行路径

Fetcher：
- 默认 adapter 为空时 assert_network_allowed
- ALLOW_REAL_NETWORK 固定 False，未读取环境变量
- 即使开关被改为 True，当前仍因 live fetcher 未实现而拒绝
- 默认路径 real_request_count 保持 0
- TIMEOUT_SECONDS=40 已定义，但无真实超时请求实现

EvidenceWriter：
- temp 经 Guard O_EXCL 新建
- Guard 内 write + fsync + 目录 fsync
- tmp SHA256 与最终 raw SHA256 复核
- 最终 raw 已存在则 OVERWRITE_DENIED
- parsed 仅 success_candidate 时写入；成功 manifest 在 parsed 成功后提交
- detect_incomplete 识别 TMP_RAW / RAW_WITHOUT_MANIFEST
- commit_raw 成功后未删除 tmp
- 若 SUCCESS_CAPTURED 日仍留 tmp，recover 会把该日改记 DAY_FAILED
- DUPLICATE 使用不同 capture_id 新建 raw，不覆盖

ClockChecker：
- 默认方法 macos systemsetup -getusingnetworktime
- on=SYNCED，off=UNSYNCED，失败或无法解析=UNKNOWN
- 非 SYNCED 则 B 阻断
- request_started_at / request_finished_at / retrieved_at 均在 Fetcher 生成，时间为 UTC
- T01-T28 使用注入 detector，未跑默认本机命令
- 时钟可靠性保持 NOT_VERIFIED

哈希：
- collector.py SHA256=3fc2fcb8cb327b907c9cb9d8b50c01e58e332da6f3e67da1ebe748b2b692734d
- isolation_guard.py SHA256=33b8128bbf7f4fcb7843233751aee8cf354c635f5f7316768788ba8e1e036200
- evidence_writer.py SHA256=083452ce09ded3f4b8ee4c1b9c58f9848090ffe6fe7b0b6a275a83dfaf809c87
- fetcher.py SHA256=c8661b00e4212942486933de218a0d61671f83b0f68378ee8cc7a41ffdd90d03
- clock_checker.py SHA256=b25101b5d245ec8663dc33a66210b7e3675ff969ba69ac35178c03f980e67592
- state_store.py SHA256=f24c2e488aa289e74e5c0ae1fd46793828cc85dce5d684705e03b803c3a8c8a8
- 源文件整理前后 SHA256 未变化
- index_members SHA256 仍为 d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
- Forward tree SHA256 仍为 e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
- Qlib 日历末日仍为 2026-12-25

限制：
- Cursor 自评不代替独立代码审查
- T01-T28 PASS 只代表本地 Fixture 测试报告结果
- 勿重跑已完成测试与历史审计
