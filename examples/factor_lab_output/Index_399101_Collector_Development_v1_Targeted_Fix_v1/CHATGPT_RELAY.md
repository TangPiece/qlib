【Cursor 执行完成回传】Index_399101_Collector_Development_v1_Targeted_Fix_v1

状态：TARGETED_FIX_COMPLETED_PENDING_INDEPENDENT_REVIEW
开发验收：未自行标记 PASS
授权级别：LOCAL_TARGETED_CODE_FIX_AND_FIXTURE_TEST_ONLY
原开发包审查：REVISE
Collector_Runtime：NOT_AUTHORIZED
Real_API_Request：0
New_Data_Capture：0
Scheduler_Installed：FALSE
Long_Running_Process：NOT_STARTED
PROCESS_LEVEL_RECOVERY：NOT_VERIFIED
Clock reliability：NOT_VERIFIED
Paper=NO
Live=NO
Phase 4：NOT_AUTHORIZED
Forward：未改，90 文件，tree sha256 e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
Registry 五文件：未改
index_members：未改，sha256 d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
DATA_CATALOG.md：未改，sha256 ea7a85733d574e446f5b58aa7276db1d18fe7030a7c5f5d638c46d252ffcc323
Qlib calendar：未改，sha256 e3e92e2aed82a82379450f97cb0c3aa607b4c7d54feee0e6c6313e74e3a78572，末日 2026-12-25
冻结研究包：未改
原 T01–T28：未重跑，历史报告 sha256 98ab737ee42b8f12a69bc33238e9b631dfa3f1f72ed44ee2924869b6fe621988
399101 日频 PIT：FAIL
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT

修改文件及前后 SHA256：
- collector.py 3fc2fcb8cb327b907c9cb9d8b50c01e58e332da6f3e67da1ebe748b2b692734d → ca5897187cf88d4823b820b422f1b81081a9ecde77dde69d9519b242764e46ff
- evidence_writer.py 083452ce09ded3f4b8ee4c1b9c58f9848090ffe6fe7b0b6a275a83dfaf809c87 → d1d3fbf9e00b746e41d0568babee3696b3300f19af2a81f1bdbd7bd9f743668c
- isolation_guard.py 33b8128bbf7f4fcb7843233751aee8cf354c635f5f7316768788ba8e1e036200 → e2f73d5966b12470a2dc38d5357c646641e04fce4c518123e8501b2b0eca7cf9
- state_store.py f24c2e488aa289e74e5c0ae1fd46793828cc85dce5d684705e03b803c3a8c8a8 → 158e9c671836d5d3b493a6cafec18d5c01c08d29e6d3fc96193f084906f6f1fc
- tests/run_targeted_fix_v1.py 新增 → eade94416bd2b5ecbdcd5540c9220ac173460772ed0e2b4991f618f5f78a0e1e
未改：fetcher.py、clock_checker.py、原 T01–T28 测试脚本。Fetcher 仍默认拒绝真实网络。ALLOW_REAL_NETWORK=False。

FIX-01：
Guard 初始化先检查规范化路径与真实路径，再创建 capture 目录。capture 根位于保护区、或符号链接指向保护区时拒绝初始化，只记内存事件，不在保护区创建目录或 deny 日志。mkdir 前再次复核。写入前复核真实路径；新建文件使用 O_EXCL 与 O_NOFOLLOW；打开后用 F_GETPATH 核对 fd。deny 日志改为 Guard 内部 fd 追加。
定点结果：FIX-01-01 至 FIX-01-06 全部 PASS。FIX-01-01 拒绝且未创建目录。FIX-01-03 父路径替换后拒绝。FIX-01-04 并发替换后拒绝，Registry 哈希不变。

FIX-02：
成功事务残留 tmp 分类为 RESIDUAL_TMP_AFTER_COMMIT，recover 清理或告警，不把 SUCCESS_CAPTURED 降级。清理失败保留 raw 与成功证据。阻断项包括 TMP_RAW、RAW_WITHOUT_MANIFEST、HASH_MISMATCH、MANIFEST_WITHOUT_PARSED。raw 禁止覆盖。DUPLICATE 保留独立 capture_id 与独立 raw。
定点结果：FIX-02-01 至 FIX-02-08 全部 PASS。成功后残留 tmp 并重复 recover 后日状态仍为 SUCCESS_CAPTURED，raw/manifest 哈希不变。清理失败时成功保持。RAW_WITHOUT_MANIFEST 触发结果为 INCOMPLETE。哈希被篡改后识别 HASH_MISMATCH，recover 后该日为 DAY_FAILED。DUPLICATE 判定成立，两份 raw 保留，首份哈希不变。

FIX-03：
磁盘写入失败仍暂停，并记录 pause_reason=DISK_WRITE_FAILED。恢复入口先做 capture 根可写探测。探测失败保持 PAUSED，不发请求。探测成功才解除暂停，backfill=false，不回补失败日。连续三日无成功仍暂停，pause_reason=CONSECUTIVE_FAIL_3。
定点结果：FIX-03-01 至 FIX-03-03 全部 PASS。不可写时 resume 保持 PAUSED 且后续 trigger 不发请求。可写后 resumed=true、backfill=false，次日 SUCCESS_CAPTURED，旧失败日不是成功。三日规则第三日 PAUSED。

新增定点测试：17 PASS / 0 FAIL / 0 BLOCKED。真实请求 0。新数据抓取 0。

剩余限制：
原 T01–T28 未重跑。PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED；raw 已提交但 manifest 未写时，recover 能识别 RAW_WITHOUT_MANIFEST，但当日状态可能仍为 REQUESTING。DataWarehouse 全树哈希与 Qlib bin 全树哈希在修复前未记录，标不可验证；已对账的 Registry、index_members、DATA_CATALOG、calendar、Forward、冻结包哈希一致。旧状态若只有 paused 而无 pause_reason，恢复入口不会走磁盘可写探测。本包新产生的磁盘暂停会写入 pause_reason。

本包完成后停止。不启动真实采集，不安装定时任务，不进入 Phase 4，不改 Forward。
