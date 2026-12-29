【Cursor 执行完成回传】Index_399101_Collector_Development_v1_Targeted_Fix_v3_Code_Review_Package

状态：TARGETED_FIX_V3_CODE_REVIEW_PACKAGE_SUBMITTED_PENDING_INDEPENDENT_REVIEW
模式：只读
源码修改：否
测试修改：否
32 项 V3 测试重跑：否
v2 三十三项重跑：否
v1 十七项重跑：否
原 T01–T28 重跑：否
开发验收：未自行标记 PASS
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
399101 日频 PIT：FAIL
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
ALLOW_REAL_NETWORK=False

源码 30 文件，哈希与 v3 完成后一致。关键哈希：
collector.py f47bbe4e2de96eb3eb25499e5bdb85e3cf087b783156e24c50ee1317e9473dd3
evidence_writer.py a1a268d9bfb8aabf5fba1e53fbe345cccdbbdc3d2dad51f6f4359345561038ce
isolation_guard.py 7f4fd378980a30b67aa5dfe999e9723cd1897303a55fbe0280e721a6a2861f7d
scheduler.py 6c37c05a663b763cfd750585d1b19a70c5145511e212431b9d6ebb6db53d4ee7
state_store.py b8476cf860bc315dba3d7ebc081de8163b1ed227191da8be137cbd9233ffe572
transaction_store.py fd618e259ec60a8c162b72dc2fca31b6a1e31fbe7d761d793a2f8af92120623a
tests/run_targeted_fix_v3.py 40f6352af4dd8fb39784d765f6dffefc4775d23476310aa8cd58ad0948007f05
环境：Python 3.12.14，pandas 2.3.3，pyarrow 23.0.1，pytest 9.1.1
历史测试：32 PASS / 0 FAIL / 0 BLOCKED / 0 NOT_RUN。静态检查 PASS。完整源码、diff、测试实现与原始日志已落盘。本条只提交行级事实。

FIX-01
初始化仍 inspect + Path.resolve。成功后记录根 fd 的 dev/ino，再 _assert_root_still_safe。
isolation_guard.py 217-232：fstat 复核 inode；F_GETPATH 取当前真实路径；落入保护区则 ROOT_MOVED_TO_PROTECTED。判定基于 fd 真实路径再 resolve，不是只比初始化字符串。
写 436-477、追加 479-508、读 510-542、枚举 312-330、replace 560-598、unlink_tmp 600-619 先复核根身份。deny 日志追加跳过该复核以免递归。unlink_probe 自身不先复核，随后 unlink_tmp 会复核。
O_EXCL 后身份失败：257-285 仅同一 inode 才删除。V3-01-03 leftover=false，cleaned=true。
list_capture_ids / detect_incomplete 走 Guard.listdir_nofollow，符号链接 SYMLINK_ESCAPE。
V3-01-02 五项均为 ROOT_MOVED_TO_PROTECTED。通过条件只要求五项原因。leftover 用非递归 glob，历史 n_leftover=0。未测根 inode 被替换。
exists_nofollow 走 _ensure_parent_dirfd，缺失父目录会 mkdir。
audit_exporter 仍 Path.exists/glob。复核与随后打开/写入之间仍有窗口。F_GETPATH=50 为 macOS 接口。不宣称零竞态。

FIX-02
记录：v=1，seq，prev_status，checksum_alg=sha256。checksum 覆盖除 checksum 外规范 JSON。不是前序 checksum 哈希链。
解析 123-168：截断、非法 JSON、checksum、seq 从 1 连续、prev_status、转移表、重复 (seq,checksum)。删除中间记录会造成 seq 缺口；重排会造成 seq 或 prev_status 不匹配。
写入走 _write_all：短写继续，零字节失败，再 fsync，写后回读 checksum。
REQUEST_STARTED 不能直接到 SUCCESS_CAPTURED。RAW/PARSED/MANIFEST 不自动升 SUCCESS。
recover 124-132、trigger 286-309：TxCorrupt 则 TX_CORRUPT 且 requested=false。不删除原日志。current_trade_date 为空时不扫描事务目录。
V3-02-05/06/07 历史：recover/trigger=TX_CORRUPT，requested=false，raws=[]，fetches=0。同一进程 recover，不是操作系统级重启。未检查 manifest 数量。
V3-02-04 只断言 fsync 写入失败。V3-02-08 只测写入侧非法转移。
未测：中间记录删除、重排、重复记录、空日志、磁盘上非法转移记录。

FIX-03
必要字段含 paused/status/pause_reason/current_trade_date/attempt_no/consecutive_no_success 及五个日映射与两个列表。
paused 必须严格 bool。attempt_no 非 bool 整数且 >=0，无上限。current_trade_date 只要求 null 或 str，不校验日期格式。day_final 只要求 dict。不检查 paused=true 与 status 一致性。
缺字段、类型错误、未知枚举、空文件、JSON 损坏：STATE_CORRUPT。paused 缺失不再默认 False。save 在 load_error 时拒绝。损坏文件不覆盖。
resume 226-234、trigger 286-288：load_error 则不恢复、不请求。合法恢复不能绕过损坏检查。
V3-03-01 至 12：重构 Collector 后 load_error 非空，resumed=false，requested=false。通过条件未要求 raw/manifest/fetches，历史 actual 也未记录这三项。
V3-03-13 原始字节保持。V3-03-14 合法 DISK 恢复 backfill=false。
未测：缺 day_final、日期格式错误、paused 与 status 不一致、attempt_no 超上限。重构 Collector 不是操作系统级进程恢复。

保护区：
Forward：现场复核未改，90 文件，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
Registry 五文件：现场复核未改
index_members：现场复核未改，d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
DATA_CATALOG.md：现场复核未改，ea7a85733d574e446f5b58aa7276db1d18fe7030a7c5f5d638c46d252ffcc323
Qlib calendar：现场复核未改，e3e92e2aed82a82379450f97cb0c3aa607b4c7d54feee0e6c6313e74e3a78572，末日 2026-12-25
冻结研究包：现场复核未改
原 T01–T28 报告：未改，98ab737ee42b8f12a69bc33238e9b631dfa3f1f72ed44ee2924869b6fe621988
DataWarehouse 全树：本只读包未重算，沿用 v3 完成后指纹，95226 文件，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
Qlib cn_data 全树：本只读包未重算，沿用 v3 完成后指纹，1037939 文件，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b

本包完成后停止。
