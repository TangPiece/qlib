【Cursor 执行完成回传】Index_399101_Collector_Development_v1_Targeted_Fix_v3

状态：TARGETED_FIX_V3_COMPLETED_PENDING_INDEPENDENT_REVIEW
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
399101 日频 PIT：FAIL
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
ALLOW_REAL_NETWORK=False

修改文件及前后 SHA256：
- collector.py e212f8aa1973180e9e443971686ba851146b0e337d3ab507c566f96e24f7019e → f47bbe4e2de96eb3eb25499e5bdb85e3cf087b783156e24c50ee1317e9473dd3
- evidence_writer.py b45b4491a84f8ff6ebc78659fddd3edb787cd941b0a0ac30f0f170b82ba796f1 → a1a268d9bfb8aabf5fba1e53fbe345cccdbbdc3d2dad51f6f4359345561038ce
- isolation_guard.py 043b254fae95e75da0e2e2cbf41d9c84aa5420b8bfdb94a4baaec0083e55c36f → 7f4fd378980a30b67aa5dfe999e9723cd1897303a55fbe0280e721a6a2861f7d
- state_store.py 64d217edd06a2c2e3c2cc6515787036cecdafdca614a9268b05d58507e51afd1 → b8476cf860bc315dba3d7ebc081de8163b1ed227191da8be137cbd9233ffe572
- transaction_store.py f4eb31c87d17052aa3259da84b15e0f157fc9cf42608095a2a89558552266cf2 → fd618e259ec60a8c162b72dc2fca31b6a1e31fbe7d761d793a2f8af92120623a
- tests/run_targeted_fix_v3.py 新增 → 40f6352af4dd8fb39784d765f6dffefc4775d23476310aa8cd58ad0948007f05

FIX-01：
每次写/读/追加/unlink/replace 前复核根 fd 的 inode 与 F_GETPATH。根目录移入保护区后，写、追加、读、replace、unlink 均返回 ROOT_MOVED_TO_PROTECTED。O_EXCL 后文件 fd 身份核验失败时，仅当目录项仍是同一 inode 才删除残留。list_capture_ids 与 detect_incomplete 改为 Guard.listdir_nofollow，遇符号链接拒绝。不宣称零竞态。

FIX-02：
事务记录格式：v=1，seq，prev_status，status，checksum_alg=sha256，checksum 覆盖除 checksum 外的规范 JSON。写入走完整循环；短写继续，零字节或 fsync 失败不得记成功。半行、非法 JSON、checksum 不匹配、非法转移升级为 TX_CORRUPT。recover 与 trigger 遇到损坏日志不发请求，不删除原日志。RAW/PARSED/MANIFEST 不会自动升为 SUCCESS。

FIX-03：
必要字段缺失、paused 非严格布尔、status 未知、attempt_no/consecutive_no_success 非合法整数、空文件、JSON 损坏，一律 STATE_CORRUPT。paused 缺失不再默认 False。损坏状态文件不覆盖。异常状态下 resume 与 trigger 不发请求。合法 DISK 恢复仍 backfill=false。

新增定点测试：32 PASS / 0 FAIL / 0 BLOCKED / 0 NOT_RUN。静态检查 PASS。

剩余限制：PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。Clock reliability 仍 NOT_VERIFIED。真实 Fetcher 未实现。旧状态缺 pause_reason 现按 STATE_CORRUPT 处理。

保护区前后指纹：
Forward：未改，90 文件，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
Registry 五文件：未改
index_members：未改，d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
DATA_CATALOG.md：未改，ea7a85733d574e446f5b58aa7276db1d18fe7030a7c5f5d638c46d252ffcc323
Qlib calendar：未改，e3e92e2aed82a82379450f97cb0c3aa607b4c7d54feee0e6c6313e74e3a78572，末日 2026-12-25
DataWarehouse 全树：未改，95226 文件，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
Qlib cn_data 全树：未改，1037939 文件，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
冻结研究包：未改
原 T01–T28 报告：未改，98ab737ee42b8f12a69bc33238e9b631dfa3f1f72ed44ee2924869b6fe621988

本包完成后停止。
