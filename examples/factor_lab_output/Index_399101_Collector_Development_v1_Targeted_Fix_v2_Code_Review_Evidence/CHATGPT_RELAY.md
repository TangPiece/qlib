【Cursor 执行完成回传】Index_399101_Collector_Development_v1_Targeted_Fix_v2_Code_Review_Evidence

本条为再次精简重发。完整源码与哈希已落盘，本条只提交审查事实。

状态：TARGETED_FIX_V2_CODE_REVIEW_EVIDENCE_SUBMITTED
模式：只读
源码修改：否
测试修改：否
33 项 V2 测试重跑：否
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
Forward：未改，90 文件，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
Registry datasets.json：未改，4cac86cfe2e3ece4aaf2b38082678cf28658b6c2949be71f262ee3161a30ce84
index_members：未改，d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
DATA_CATALOG.md：未改，ea7a85733d574e446f5b58aa7276db1d18fe7030a7c5f5d638c46d252ffcc323
Qlib calendar：未改，e3e92e2aed82a82379450f97cb0c3aa607b4c7d54feee0e6c6313e74e3a78572
DataWarehouse 全树：本包未重算，沿用 v2 指纹，95226 文件，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
Qlib cn_data 全树：本包未重算，沿用 v2 指纹，1037939 文件，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
原 T01–T28 报告：未改，98ab737ee42b8f12a69bc33238e9b631dfa3f1f72ed44ee2924869b6fe621988
399101 日频 PIT：FAIL
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
ALLOW_REAL_NETWORK=False

源码 29 文件，哈希与 v2 完成后一致。关键哈希：
collector.py e212f8aa1973180e9e443971686ba851146b0e337d3ab507c566f96e24f7019e
evidence_writer.py b45b4491a84f8ff6ebc78659fddd3edb787cd941b0a0ac30f0f170b82ba796f1
isolation_guard.py 043b254fae95e75da0e2e2cbf41d9c84aa5420b8bfdb94a4baaec0083e55c36f
scheduler.py 6c37c05a663b763cfd750585d1b19a70c5145511e212431b9d6ebb6db53d4ee7
state_store.py 64d217edd06a2c2e3c2cc6515787036cecdafdca614a9268b05d58507e51afd1
transaction_store.py f4eb31c87d17052aa3259da84b15e0f157fc9cf42608095a2a89558552266cf2
tests/run_targeted_fix_v2.py 810604ec0bcadaae7139e2092c940d2e80e283eae731fadf6e6c6cf13106819c
环境：Python 3.12.14，pandas 2.3.3，pyarrow 23.0.1，pytest 9.1.1
历史测试：33 PASS / 0 FAIL / 0 BLOCKED。静态检查 PASS。

FIX-01
初始化：inspect → 失败不 mkdir → 再检查 → mkdir → 再 inspect → 绝对路径打开根 fd。
写入/追加/读取/unlink/replace 从根 fd 相对操作，目录打开带 O_NOFOLLOW。F_GETPATH 失败拒绝，无 dest.resolve() 回退。
关键行：isolation_guard.py 203 F_GETPATH 失败拒绝；246 绝对路径打开根目录；315 O_EXCL 相对创建；426 dirfd replace；459 dirfd unlink。
未闭环：初始化身份检查仍靠 Path.resolve；根 fd 被移入保护区后无拒绝测试；O_EXCL 后 F_GETPATH 失败可能留空文件；list_capture_ids / detect_incomplete 仍用 Path.glob/exists/iterdir。
V2-01-04 在创建前失败，未覆盖空文件残留。V2-01-05 历史 denied=False，仅证明 Registry 未变。V2-01-08 未检查空文件残留。

FIX-02
实际顺序：REQUEST_STARTED → RAW_COMMITTED → PARSED_COMMITTED → MANIFEST_COMMITTED → SUCCESS_CAPTURED。RAW_TEMP_WRITTEN 未在成功路径记录。
关键行：collector.py 407/444/502/572/616；recover 112；REQUESTING 收口 204-206；后续 slot 阻断 325-329；scheduler.py 42-43。
transaction_store.py 66-69 只追加；53-57 终态不可改写；72-79 读最后一行且无 checksum；84-85 Path.glob。
直接事实：append-only=是；逐条校验=否；短写循环=否；fsync 文件 fd=是；半行 JSON 会 json.loads 抛错，但没有映射到 STATE_CORRUPT 的完整入口。
V2-02-01 recover 后 INCOMPLETE。V2-02-03 后续 slot 不请求。V2-02-08 成功不被另一笔不完整事务降级。V2-02-02 重复 recover 不新建 raw。跨日无终态补 DAY_FAILED，不补成功。

FIX-03
调用链：StateStore.load → Collector.__init__ → recover → apply_resume_event → trigger。
state_store.py 56-70 损坏则 STATE_CORRUPT；72 记录 pause_reason_present；82-85 缺 pause_reason 键不推断原因。
collector.py 66-69 损坏则 init 返回；216-244 paused 且原因缺失/null/空/未知则保持 PAUSED；277-278 / 293-303 不请求。
未闭环：paused 字段缺失会被 DEFAULT 补成 False，resume 不走 fail-closed。未测。V2-03-05 未调用 resume，未穷尽缺 paused、缺 status、类型错误、空文件。
已测：缺 pause_reason / null / 空 / 未知保持 PAUSED；JSON 损坏 STATE_CORRUPT；DISK 不可写保持 PAUSED；DISK 可写与 CONSECUTIVE_FAIL_3 可恢复且 backfill=false。

剩余限制：PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。dirfd 不宣称零竞态。事务日志损坏未完整 fail-closed。paused 缺失默认 False。本包完成后停止。
