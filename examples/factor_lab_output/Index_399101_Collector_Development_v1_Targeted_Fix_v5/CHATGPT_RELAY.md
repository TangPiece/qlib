【Cursor 执行完成回传】Index_399101_Collector_Development_v1_Targeted_Fix_v5

状态：TARGETED_FIX_V5_COMPLETED_PENDING_INDEPENDENT_REVIEW
开发验收：未自行标记 PASS
授权级别：LOCAL_CODE_FIX_AND_NEW_FIXTURE_TESTS_ONLY
范围：仅 FIX-01 与 FIX-03；FIX-02 未改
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
v1 / v2 / v3 / v4 定点测试：未重跑
399101 日频 PIT：FAIL
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
ALLOW_REAL_NETWORK=False
FIX-01 隔离结论：NOT_PROVEN

修改文件及前后 SHA256：
- collector.py efc3a90f9eba562e48491d3bf78e91ff8b7ba007c673cad44cb713a8900b008b → ca3233e26baf883a356eebc6c9bf391d33196300f637d3f6c1fcafa51be555cf
- isolation_guard.py 174ab8098c46e390a81b98542e89478441e4ce107786e0bb48a4e8b2f80193f1 → abf321f7e5200cd8d7f95c90b64c961191789da2bdfedb05aa669bfaea4b68bb
- scheduler.py 6c37c05a663b763cfd750585d1b19a70c5145511e212431b9d6ebb6db53d4ee7 → f9a40756d7bf922b3c6d4c8333ffec23bd208b093066a956eb9b131d8ae02acf
- state_store.py 7109b28355c8cc5c3e56db57690514ae74a6c678336f60c2e3b740f7f432f9a6 → d9d5575b49a7ec562a2fd1d15f588e17b7a9c5f95193c1521fa27fd583f7b3f9
- tests/run_targeted_fix_v5.py 新增 → 5c5bedd141abb588da66ada9ab108fe7d9a925d7431be115f5119d45f25f4848
未改：transaction_store.py 229e7c60dc3e02f5de2132e77b7ec68303b66fd6d373a88500eee6d42e501fab；fetcher.py；audit_exporter.py；v4 测试文件。

FIX-01
改代码前已提交安全模型：同 UID rename 无法阻止；dirfd 跟随 inode；额外 F_GETPATH/lstat/inode 检查不等于消除 TOCTOU。
isolation_guard.py 221-227：根失守后 deny 只记内存，不沿 dirfd 写日志。
264-305：根身份/路径/保护区复核；移入保护区返回 ROOT_MOVED_TO_PROTECTED。
307-339：分段写入，每段后复核；检测后停止继续写。
552-579：O_EXCL 打开前再核；打开后、写后复核；失败按同一 inode 清理。
737-747：replace 未完成时删除本次 tmp。
V5-01-01：根已移入保护区后 write/append/replace/unlink_tmp/unlink_probe/listdir/audit 均为 ROOT_MOVED_TO_PROTECTED；保护区无新增文件。
V5-01-02：根替换为指向保护区的符号链接，ROOT_PATH_FD_MISMATCH，保护区无新增文件。
V5-01-03：check-then-open 窗口移动后拒绝，未创建新业务文件。
V5-01-04：open-then-write 窗口移动后拒绝，最终无残留业务文件。
V5-01-05：write-in-progress 窗口移动后，检测前已写入 32 字节；随后停止并清理，最终残留 0。该窗口不能证明零写入。
V5-01-06：replace 窗口移动后拒绝，state.json 未出现，tmp 已清理。
V5-01-07：unlink 窗口移动后拒绝，原 tmp 仍在。
V5-01-08：并发移动后拒绝，最终无 concurrent.txt 残留。
同 UID 下无法严格阻止窗口内写入。FIX-01=NOT_PROVEN。

FIX-03
state_store.py 171-173：paused=false 且 status=STATE_CORRUPT/TX_CORRUPT 返回 CORRUPT_STATUS_UNPAUSED。
253-258：损坏状态禁止 save 覆盖。
collector.py 69-71、114-121、126-133、261-268、321-323：构造/recover/resume/trigger 不看 paused 单独放行。
scheduler.py 34-38：load_error 或 STATE_CORRUPT/TX_CORRUPT 直接拒绝请求。
resume 264-268 扫描事务日志。
V5-03-01：paused=false+STATE_CORRUPT，load_error=STATE_CORRUPT:CORRUPT_STATUS_UNPAUSED；recover/resume/trigger/Scheduler 阻断；fetches=0；raws=[]；manifests=[]；requested=false；resumed=false；原状态 SHA256 不变。
V5-03-02：paused=false+TX_CORRUPT，同样 load 拒绝并全入口阻断，原状态 SHA256 不变。
V5-03-03：paused=true+STATE_CORRUPT，load_error 为空，status 保持 STATE_CORRUPT，全入口阻断，原状态 SHA256 不变。
V5-03-04：paused=true+TX_CORRUPT，status 保持 TX_CORRUPT，全入口阻断，原状态 SHA256 不变。
V5-03-05：损坏事务日志 recover=TX_CORRUPT，resume.resumed=false，trigger.requested=false，fetches=0，原状态与原事务日志 SHA256 不变。

新增定点测试：16 PASS / 0 FAIL / 0 BLOCKED / 0 NOT_RUN。静态检查 PASS。
原始 stdout 已保存。stderr 为空。exit code 0。runtime_ms 1399。

保护区前后指纹：
Forward：未改，90 文件，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
Registry 五文件：未改
index_members：未改，d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
DATA_CATALOG.md：未改，ea7a85733d574e446f5b58aa7276db1d18fe7030a7c5f5d638c46d252ffcc323
Qlib calendar：未改，e3e92e2aed82a82379450f97cb0c3aa607b4c7d54feee0e6c6313e74e3a78572，末日 2026-12-25
DataWarehouse 全树：未改，95226 文件，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
Qlib cn_data 全树：未改，1037939 文件，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
冻结研究包（含 v4 与 v4 补充审查包）：未改
原 T01–T28 报告：未改，98ab737ee42b8f12a69bc33238e9b631dfa3f1f72ed44ee2924869b6fe621988

剩余限制：PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。Clock reliability 仍 NOT_VERIFIED。真实 Fetcher 未实现。calendar_reader 仍 Path.exists。inspect 仍 Path.exists。checksum 仍不是前序哈希链。

本包完成后停止。
