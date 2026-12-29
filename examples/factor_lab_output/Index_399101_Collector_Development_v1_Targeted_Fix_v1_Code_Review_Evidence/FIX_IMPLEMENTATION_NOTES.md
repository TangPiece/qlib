# FIX-01 至 FIX-03 实现说明

授权级别：LOCAL_TARGETED_CODE_FIX_AND_FIXTURE_TEST_ONLY  
原 T01–T28 未重跑，历史报告哈希保持 `98ab737ee42b8f12a69bc33238e9b631dfa3f1f72ed44ee2924869b6fe621988`。

## FIX-01 IsolationGuard

- 初始化先检查规范化路径与真实路径，再创建 capture 目录。
- capture 根落入保护区、或真实路径指向保护区时，抛出 `GuardDenied`，只记内存拒绝事件。
- 初始化失败不创建保护区 capture 目录，不写 deny 日志。
- mkdir 前再次复核，防止父路径在检查后被替换。
- 写入前 `_revalidate`；`write_new_bytes` 使用 `O_EXCL | O_NOFOLLOW`；打开后用 macOS `F_GETPATH` 核对 fd 真实路径。
- deny 日志改为 Guard 内部 fd 追加，不再使用 `Path.open`。

## FIX-02 EvidenceWriter / recover

事务阶段：
1. 仅有 tmp：`TMP_RAW`，阻断成功。
2. raw 已提交、manifest 未提交：`RAW_WITHOUT_MANIFEST`，阻断成功。
3. 成功 manifest 缺少 parsed：`MANIFEST_WITHOUT_PARSED`，阻断成功。
4. 最终 raw 内容哈希与文件名不一致：`HASH_MISMATCH`，阻断成功。
5. raw + 成功 manifest + parsed 已齐，仅残留 tmp：`RESIDUAL_TMP_AFTER_COMMIT`，不阻断。

成功后残留 tmp 由 `cleanup_tmp` 经 Guard `unlink_tmp` 清理。清理失败保留 raw 与成功证据。  
`recover` 只在存在阻断项时把 `SUCCESS_CAPTURED` 改记 `DAY_FAILED`；无害残留 tmp 不降级。  
raw 仍禁止覆盖。DUPLICATE 继续保留独立 capture_id 与独立 raw。

## FIX-03 DISK_WRITE_FAILED 恢复

- 磁盘写入失败仍立即暂停，并记录 `pause_reason=DISK_WRITE_FAILED`。
- `apply_resume_event` 识别该暂停原因后先做 capture 根可写探测。
- 探测失败：保持 `PAUSED`，`resumed=false`，不发请求。
- 探测成功：按既有恢复流程解除暂停，`backfill=false`，不回补失败日。
- 连续三日无成功仍进入 `PAUSED`，`pause_reason=CONSECUTIVE_FAIL_3`。
