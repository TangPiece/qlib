【Cursor 执行完成回传】Index_399101_Collector_Development_v1_Targeted_Fix_v4

状态：TARGETED_FIX_V4_COMPLETED_PENDING_INDEPENDENT_REVIEW
开发验收：未自行标记 PASS
授权级别：LOCAL_CODE_FIX_AND_NEW_FIXTURE_TESTS_ONLY
Collector_Runtime：NOT_AUTHORIZED
真实 API 请求：0
新数据采集：0
Scheduler_Installed：FALSE
Long_Running_Process：NOT_STARTED
PROCESS_LEVEL_RECOVERY：NOT_VERIFIED
Clock reliability：NOT_VERIFIED
Paper=NO
Live=NO
Phase 4：NOT_AUTHORIZED
原 T01–T28：未重跑
v1 十七项：未重跑
v2 三十三项：未重跑
v3 三十二项：未重跑
399101 日频 PIT：FAIL
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
ALLOW_REAL_NETWORK=False

修改文件及前后 SHA256：
- audit_exporter.py 320deec5b2f8a608788a3d009ad81426cc55d3a7925b80dad266dafc0b72424f → 4451c5462188958791110dbe75da6f2b7856501d99c04666ca8fd6ad22bcde82
- collector.py f47bbe4e2de96eb3eb25499e5bdb85e3cf087b783156e24c50ee1317e9473dd3 → efc3a90f9eba562e48491d3bf78e91ff8b7ba007c673cad44cb713a8900b008b
- isolation_guard.py 7f4fd378980a30b67aa5dfe999e9723cd1897303a55fbe0280e721a6a2861f7d → 174ab8098c46e390a81b98542e89478441e4ce107786e0bb48a4e8b2f80193f1
- state_store.py b8476cf860bc315dba3d7ebc081de8163b1ed227191da8be137cbd9233ffe572 → 7109b28355c8cc5c3e56db57690514ae74a6c678336f60c2e3b740f7f432f9a6
- transaction_store.py fd618e259ec60a8c162b72dc2fca31b6a1e31fbe7d761d793a2f8af92120623a → 229e7c60dc3e02f5de2132e77b7ec68303b66fd6d373a88500eee6d42e501fab
- tests/run_targeted_fix_v4.py 新增 → ab3a4bdd49b5a773162a794199e3059a24fa9270119a215347a67641a0df360f
未改：fetcher.py、clock_checker.py、scheduler.py、T01–T28/v1/v2/v3 测试文件。

FIX-01
audit_exporter.py 113-120：存在性与枚举改走 Guard.exists_nofollow / listdir_nofollow，不再 Path.exists/glob。
isolation_guard.py 217-238：fstat 复核根 fd 后，再 lstat capture_root；路径仍在但为符号链接、非目录或 inode 不同，则 ROOT_PATH_FD_MISMATCH，且只记内存 deny，不向替换路径写日志。
exists_nofollow 561-578 改走 _open_existing_dirfd；父目录缺失返回 False，不 mkdir。
write 452/459、append 497/503、read 528/534、listdir 327、replace 582/595、unlink_tmp 623/631、unlink_probe 645：相对打开前再次复核根身份。
V4-01-02：write/append/read/listdir/replace/unlink 均为 ROOT_PATH_FD_MISMATCH；替换目录仅剩 marker.txt；原 keep.txt 仍在。
V4-01-01：符号链接被拒绝，Registry 不变；实际 deny_reason=PROTECTED_PATH。
V4-01-03：exists_nofollow 返回 False，缺失目录未创建。
复核与随后相对打开之间仍有窗口。F_GETPATH=50 为 macOS 接口。不宣称零竞态。

FIX-02
transaction_store.py 221-242：list_trade_dates / scan_all_trade_dates / unresolved_anywhere。
collector.py recover 123-147、trigger 305-368：无论 current_trade_date 是否为空都扫描全部事务目录。遗留未完成且无成功持有时 recover=INCOMPLETE，trigger requested=false。
解析 123-168：空日志、seq 缺口、prev_status、非法转移、checksum、重复记录均 TxCorrupt。
V4-02-01 至 08、10：recover=TX_CORRUPT，trigger=TX_CORRUPT，requested=false，fetches=0，raws=[]，manifests=[]，原日志不变。
V4-02-09：current_trade_date 为空且遗留 REQUEST_STARTED；recover=INCOMPLETE，trigger=INCOMPLETE，requested=false，fetches=0。
同一进程 recover，不是操作系统级重启。checksum 仍不是前序哈希链。

FIX-03
state_store.py 81-89：current_trade_date 必须真实 YYYY-MM-DD。
133-140：attempt_no 0..3，consecutive_no_success 0..3。
173-207：day_final 键为交易日、值为已知枚举；day_success_snapshot / day_unresolved_tx / fired_slots / same_day_hashes 校验内部结构。
165-170：paused=true 仅允许 PAUSED/STATE_CORRUPT/TX_CORRUPT；paused=false 不得为 PAUSED。
损坏只改内存，save 在 load_error 时拒绝。resume 248-249、trigger 302-303：不恢复、不请求。
V4-03-01 至 09：STATE_CORRUPT，resumed=false，requested=false，fetches=0，无新 raw/manifest，原状态文件不变。
V4-03-10：合法 DISK 恢复 resumed=true 且 backfill=false。
重构 Collector 不是操作系统级进程恢复。

新增定点测试：26 PASS / 0 FAIL / 0 BLOCKED / 0 NOT_RUN。静态检查 PASS。
TEST_RUN.log 由测试报告摘要重建，不是现场 stdout 原文。

剩余限制：PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。Clock reliability 仍 NOT_VERIFIED。真实 Fetcher 未实现。calendar_reader 仍 Path.exists 只读 Qlib 日历。inspect 仍 Path.exists。

保护区前后指纹：
Forward：未改，90 文件，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
Registry 五文件：未改
index_members：未改，d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
DATA_CATALOG.md：未改，ea7a85733d574e446f5b58aa7276db1d18fe7030a7c5f5d638c46d252ffcc323
Qlib calendar：未改，e3e92e2aed82a82379450f97cb0c3aa607b4c7d54feee0e6c6313e74e3a78572，末日 2026-12-25
DataWarehouse 全树：未改，95226 文件，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
Qlib cn_data 全树：未改，1037939 文件，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
冻结研究包（含 v3 两包）：未改
原 T01–T28 报告：未改，98ab737ee42b8f12a69bc33238e9b631dfa3f1f72ed44ee2924869b6fe621988
改前 DataWarehouse 指纹第一次因未全局排序得到非规范哈希；规范方法复核后与上述历史值一致，数据文件未改。

本包完成后停止。
