【Cursor 执行完成回传】Index_399101_Collector_Development_v1_Targeted_Fix_v1_Code_Review_Evidence

状态：TARGETED_FIX_CODE_REVIEW_EVIDENCE_SUBMITTED
模式：只读
源码修改：否
测试代码修改：否
原 T01–T28 重跑：否
本次 17 项定点测试重跑：否
开发验收：未自行标记 PASS
Collector_Runtime：NOT_AUTHORIZED
真实 API 请求：0
新数据采集：0
Scheduler：未安装
Long_Running_Process：NOT_STARTED
PROCESS_LEVEL_RECOVERY：NOT_VERIFIED
Clock reliability：NOT_VERIFIED
Paper=NO
Live=NO
Phase 4：NOT_AUTHORIZED
Forward：未改，90 文件，tree sha256 e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
Registry / index_members / DATA_CATALOG / Qlib calendar / 冻结包：只读复核未改
399101 日频 PIT：FAIL
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT

源代码快照：27 个文件，SHA256 与 Targeted Fix 完成后哈希一致。
修改后关键哈希：
- collector.py ca5897187cf88d4823b820b422f1b81081a9ecde77dde69d9519b242764e46ff
- evidence_writer.py d1d3fbf9e00b746e41d0568babee3696b3300f19af2a81f1bdbd7bd9f743668c
- isolation_guard.py e2f73d5966b12470a2dc38d5357c646641e04fce4c518123e8501b2b0eca7cf9
- state_store.py 158e9c671836d5d3b493a6cafec18d5c01c08d29e6d3fc96193f084906f6f1fc
- tests/run_targeted_fix_v1.py eade94416bd2b5ecbdcd5540c9220ac173460772ed0e2b4991f618f5f78a0e1e
环境：Python 3.12.14，pandas 2.3.3，pyarrow 23.0.1，pytest 9.1.1。
历史定点测试日志仍为 17 PASS / 0 FAIL / 0 BLOCKED。本包未重跑。

FIX-01 代码事实：
Guard 初始化先 inspect 规范化路径与真实路径，失败只记内存事件，不 mkdir。mkdir 前再次检查。write_new_bytes / append_bytes 在打开前复核，使用 O_NOFOLLOW，打开后 F_GETPATH，再对 fd 写入。deny 日志走 Guard 内部 fd 追加。运行时 Collector / EvidenceWriter / StateStore / Alerter / AuditExporter 的写入均调用 Guard。
未闭环处：_revalidate 与 os.open 之间仍有窗口；F_GETPATH 失败回退 dest.resolve()；write_state_bytes 的 os.replace 不再次 F_GETPATH；unlink 在复核后直接 Path.unlink；EvidenceWriter 对 tmp 的 read_bytes 不经 Guard。因此 TOCTOU 不能声称窗口为零。

FIX-02 代码事实：
成功事务残留 tmp 分类为 RESIDUAL_TMP_AFTER_COMMIT，recover 清理或告警，不降级 SUCCESS_CAPTURED。HASH_MISMATCH、RAW_WITHOUT_MANIFEST、MANIFEST_WITHOUT_PARSED、TMP_RAW 可识别。
未收口处：crash_after_raw 后持久化 status 仍为 REQUESTING。recover 能识别 RAW_WITHOUT_MANIFEST，但不改 REQUESTING，也不写 day_final。同一已 fired slot 会 IDEMPOTENT_SKIP。后续 slot 若当日无终态且 attempt_no 未满，仍可再次请求，并生成另一份 raw。若后续成功，再 recover 时因当日已是 SUCCESS_CAPTURED 且仍有 RAW_WITHOUT_MANIFEST，会把该日改记 DAY_FAILED。跨日时上一日无终态会补记 DAY_FAILED，不补成功。PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。

FIX-03 代码事实：
新状态 pause_reason=DISK_WRITE_FAILED 时，恢复前探测 capture 根可写；失败保持 PAUSED，不发请求；成功才解除暂停，backfill=false。三日失败暂停 pause_reason=CONSECUTIVE_FAIL_3，不走磁盘探测。
未解决问题：paused=true 且 pause_reason 缺失、null、空字符串或未知值时，恢复入口不做磁盘可写探测，可直接解除暂停。旧状态文件无 pause_reason 键时，load 合并默认 null，同样绕过。当前不是 fail-closed。FIX-03 不能声称完全通过。

保护区：
已对账指纹一致。DataWarehouse 全树哈希与 Qlib bin 全树哈希在修复前未记录，标不可验证。辅助 mtime 显示 Registry、index_members、DATA_CATALOG、calendar 早于修复开始，cn_data 最大 mtime 为 2026-12-26T04:17:35Z。mtime 不能替代全树哈希。未为补哈希改动保护区。

本包完成后停止。未改代码，未重跑测试，未启动真实采集。
