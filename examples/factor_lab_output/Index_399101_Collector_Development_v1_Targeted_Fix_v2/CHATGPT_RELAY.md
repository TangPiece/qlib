【Cursor 执行完成回传】Index_399101_Collector_Development_v1_Targeted_Fix_v2

状态：TARGETED_FIX_V2_COMPLETED_PENDING_INDEPENDENT_REVIEW
开发验收：未自行标记 PASS
授权级别：LOCAL_TARGETED_CODE_FIX_AND_FIXTURE_TEST_ONLY
依据：Targeted Fix v1 独立审查 REVISE；FIX-01 REVISE；FIX-02 FAIL；FIX-03 FAIL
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
DataWarehouse 全树：未改，95226 文件，sha256 e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
Qlib cn_data 全树：未改，1037939 文件，sha256 3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
冻结研究包：未改
原 T01–T28：未重跑，历史报告 sha256 98ab737ee42b8f12a69bc33238e9b631dfa3f1f72ed44ee2924869b6fe621988
v1 十七项定点测试：未重跑
399101 日频 PIT：FAIL
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
Fetcher 仍默认拒绝真实网络。ALLOW_REAL_NETWORK=False。

修改文件及前后 SHA256：
- collector.py ca5897187cf88d4823b820b422f1b81081a9ecde77dde69d9519b242764e46ff → e212f8aa1973180e9e443971686ba851146b0e337d3ab507c566f96e24f7019e
- evidence_writer.py d1d3fbf9e00b746e41d0568babee3696b3300f19af2a81f1bdbd7bd9f743668c → b45b4491a84f8ff6ebc78659fddd3edb787cd941b0a0ac30f0f170b82ba796f1
- isolation_guard.py e2f73d5966b12470a2dc38d5357c646641e04fce4c518123e8501b2b0eca7cf9 → 043b254fae95e75da0e2e2cbf41d9c84aa5420b8bfdb94a4baaec0083e55c36f
- scheduler.py 83e4a7d251141d61908eb44412beee353364b48c0c8125e2cc5e3863bafd914d → 6c37c05a663b763cfd750585d1b19a70c5145511e212431b9d6ebb6db53d4ee7
- state_store.py 158e9c671836d5d3b493a6cafec18d5c01c08d29e6d3fc96193f084906f6f1fc → 64d217edd06a2c2e3c2cc6515787036cecdafdca614a9268b05d58507e51afd1
- transaction_store.py 新增 → f4eb31c87d17052aa3259da84b15e0f157fc9cf42608095a2a89558552266cf2
- tests/run_targeted_fix_v2.py 新增 → 810604ec0bcadaae7139e2092c940d2e80e283eae731fadf6e6c6cf13106819c

FIX-01：
写入、追加、读取、unlink、state replace 改为 capture 根目录 fd + 相对路径操作，目录打开带 O_NOFOLLOW。F_GETPATH 失败拒绝，不再回退 dest.resolve() 后继续写。EvidenceWriter 读取 tmp/raw 改为 Guard fd 读取，最终 raw 使用刚读出的字节提交。本轮不宣称绝对消除所有操作系统竞态。F_GETPATH 失败时 O_EXCL 可能留下空文件，但不会继续写入。

FIX-02：
新增按 capture_id 追加的事务日志。状态包括 REQUEST_STARTED、RAW_COMMITTED、PARSED_COMMITTED、MANIFEST_COMMITTED、SUCCESS_CAPTURED、INCOMPLETE、HASH_MISMATCH、CLEANUP_PENDING、CLEANUP_COMPLETED、DAY_FAILED。日状态、成功快照、未解决事务分开保存。RAW_WITHOUT_MANIFEST 在 recover 后进入 INCOMPLETE，REQUESTING 被终结。同日未解决事务且无成功快照时，后续 slot 不发请求。另一 capture 的不完整事务不再把已成功快照降为 DAY_FAILED。重复 recover 不新建 raw。

FIX-03：
paused=true 且 pause_reason 缺失、null、空字符串或未知值时，恢复入口保持 PAUSED。状态文件损坏时保持 STATE_CORRUPT，不自动恢复。DISK_WRITE_FAILED 仍先检查可写。CONSECUTIVE_FAIL_3 仍按既有规则恢复。旧状态缺少 pause_reason 时保留原始审计副本，不推断暂停原因。

新增定点测试：33 PASS / 0 FAIL / 0 BLOCKED。真实请求 0。新数据抓取 0。静态检查未发现禁用网络导入。

剩余限制：PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。目录 fd 方案缩小窗口但不宣称绝对无竞态。V2-03-05 未穷尽全部缺字段组合。V2-03-11 复用 V2-03-08/09 的 backfill=false 结果。

本包完成后停止。不启动真实采集，不安装定时任务，不进入 Phase 4，不改 Forward。
