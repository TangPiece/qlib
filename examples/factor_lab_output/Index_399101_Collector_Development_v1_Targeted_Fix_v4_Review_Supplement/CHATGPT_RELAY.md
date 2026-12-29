【Cursor 执行完成回传】Index_399101_Collector_Development_v1_Targeted_Fix_v4_Review_Supplement

状态：TARGETED_FIX_V4_REVIEW_SUPPLEMENT_SUBMITTED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_INDEPENDENT_REVIEW_ONLY
本包只读结论：REVISE
开发验收：未自行标记 PASS
源码修改：否
测试修改：否
V4 二十六项重跑：否
原 T01–T28 / v1 / v2 / v3 重跑：否
Collector_Runtime：NOT_AUTHORIZED
真实 API 请求：0
新数据采集：0
Scheduler_Installed：FALSE
Long_Running_Process：NOT_STARTED
Paper=NO
Live=NO
Phase 4：NOT_AUTHORIZED
399101 日频 PIT：FAIL
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
当前源码 31 文件哈希与 v4 完成后一致。

R01 REVISE
写/追加/读/枚举/replace/unlink 先 _assert_root_still_safe。打开前再次复核。打开后 _assert_under_root_fd 用 F_GETPATH 检查保护区，失败为 TOCTOU_PATH_CHANGED。
因此不能说检查通过后移动就必然写成功。但 write_new_bytes 先 O_EXCL 创建，再核验文件 fd。_assert_under_root_fd 通过后到写入完成之间仍有窗口。已打开 fd 仍指向同一 inode。
V4-01-02 只测操作前 inode 替换，六类操作均为 ROOT_PATH_FD_MISMATCH，替换目录仅 marker.txt。
V4 未测根目录移动、根符号链接、检查与打开之间的移动。本包未做注入复现。不能证明移入保护区后 dirfd 一定不能再写入。FIX-01 隔离边界仍未成立。

R02 REVISE
V4-01-02 覆盖替换后的 write/append/read/listdir/replace/unlink，并检查保护目录无新增、替换目录无新业务文件。
V4 未覆盖移动、根符号链接、unlink_probe、窗口内变化。
V4-01-01 只断言 denied 与 Registry 不变，实际 reason=PROTECTED_PATH，未检查 audit 目录新增文件。
历史 V3-01-02 覆盖移动后五项操作，通过条件只要求拒绝原因，不要求 leftover 为空；本包未重跑。

R03 PASS_WITH_LIMITATIONS
calendar_reader 对固定只读日历使用 Path.exists 与 read_text，会跟随符号链接，不写 capture。
inspect 的 Path.exists 参与写路径 realpath 判定。业务枚举已走 Guard。本包未构造 inspect 符号链接用例。

R04 REVISE
paused=true 仅允许 PAUSED/STATE_CORRUPT/TX_CORRUPT。paused=false 且 status=PAUSED 会拒绝。
schema 不拒绝 paused=false + STATE_CORRUPT，也不拒绝 paused=false + TX_CORRUPT。二者都在 KNOWN_STATUS 中。
resume/trigger/recover 只在 load_error 时阻断。trigger 只在 paused=true 时跳过请求。
V4-03-05/06 未覆盖上述两组合。是否实际发请求未运行验证。FIX-03 因此改为 REVISE。

R05 REVIEW_PENDING
ORIGINAL_TEST_OUTPUT_NOT_AVAILABLE
测试脚本 stdout 只打印摘要和 FAILS 列表。逐项结果在 TEST_REPORT JSON。
当前终端目录无该次原始 stdout 文件。会话记录保留 exit code 0、耗时 3307 ms、摘要 26 PASS。
包内 TEST_RUN.log 是摘要重建，不得称为现场 stdout。

R06 PASS_WITH_LIMITATIONS
26 项均在 run_all。FIX-02 的 V4-02-01 至 08、10 断言 fetches=0、raws=[]、manifests=[]、原日志不变。
FIX-03 的 V4-03-01 至 09 断言 resumed=false、requested=false、fetches=0、无新 raw/manifest、原状态文件不变。
FIX-01 仅 V4-01-02 检查保护目录无新增文件。

保护区：
Forward：未改，90 文件，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
Registry / index_members / DATA_CATALOG / Qlib calendar：未改
DataWarehouse 全树：未改，95226 文件，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
Qlib cn_data 全树：未改，1037939 文件，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
V4 包：本只读审查未改

V4 不具备本地开发验收条件。本包不授权修复、Runtime 或 Phase 4。
本包完成后停止。
