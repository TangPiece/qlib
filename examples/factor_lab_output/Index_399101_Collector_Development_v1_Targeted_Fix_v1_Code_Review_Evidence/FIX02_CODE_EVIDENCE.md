# FIX-02 代码证据

本包只读，未改源码，未重跑测试。

## 状态识别

`EvidenceWriter.detect_incomplete`：
- 仅 tmp，且最终 raw/成功 manifest/parsed 未齐：`TMP_RAW`，blocking
- 最终 raw/成功 manifest/parsed 已齐，仅残留 tmp：`RESIDUAL_TMP_AFTER_COMMIT`，blocking=false
- 最终 raw 内容哈希不在文件名中：`HASH_MISMATCH`，blocking
- 成功 manifest 但 parsed 不存在：`MANIFEST_WITHOUT_PARSED`，blocking
- raw 存在但无对应 manifest：`RAW_WITHOUT_MANIFEST`
- parsed 存在但无成功 manifest：`PARSED_WITHOUT_SUCCESS` / `PARSED_WITHOUT_MANIFEST`

`Collector.recover`：
- 先清理 `RESIDUAL_TMP_AFTER_COMMIT`
- 仅当存在非残留 tmp 的 finding，且当日 `day_final==SUCCESS_CAPTURED` 时，改记 `DAY_FAILED`
- 残留 tmp 不降级成功
- 重复 recover：成功日保持成功；清理成功后残留 tmp 消失

## 事务转换

| 状态 | 识别 | recover 后 |
|---|---|---|
| TMP_RAW | 有 tmp，事务未齐 | 告警；若当日不是成功，不自动改成 DAY_FAILED |
| RAW_WITHOUT_MANIFEST | 有 raw 无 manifest | 告警；若当日已是成功则降为 DAY_FAILED |
| MANIFEST_WITHOUT_PARSED | 成功 manifest 缺 parsed | 同上 |
| HASH_MISMATCH | raw 内容与文件名哈希不符 | 若当日是成功则降为 DAY_FAILED |
| RESIDUAL_TMP_AFTER_COMMIT | 成功事务残留 tmp | 清理或 WARN，成功保持 |
| SUCCESS_CAPTURED | day_final | 无阻断项则保持 |
| DAY_FAILED | day_final | 不改回成功 |
| REQUESTING | 触发过程中状态 | recover 不改写该字段 |

## RAW_WITHOUT_MANIFEST 后 REQUESTING 如何终结

当前代码没有把 `REQUESTING` 收口为确定终态。

`inject_crash_after_raw` 路径：
1. `commit_raw` 成功
2. `mark_fired(..., CRASH_AFTER_RAW)`
3. 直接返回 `status=INCOMPLETE`，但持久化 `state.status` 仍是此前写入的 `REQUESTING`
4. 未写 manifest，未写 `day_final`

随后 `recover`：
- 能识别 `RAW_WITHOUT_MANIFEST`
- 因当日不是 `SUCCESS_CAPTURED`，不改 `day_final`，也不改 `status`
- 所以 `REQUESTING` 可以在重启后继续存在

后续请求：
- 同一 slot 已 `fired`，`should_request` 返回 `IDEMPOTENT_SKIP`，不会在同一时刻重发
- 后续 slot：若 `attempt_no < SLOT_ATTEMPT[slot]` 且当日无终态，允许再次请求
- 新请求使用新的 `attempt_no` 与新 `capture_id`，会新建另一份 raw
- 第一份无 manifest 的 raw 仍保留

重复 raw：
- 同一 capture_id 的 raw 禁止覆盖
- 不同 attempt 可以并存多份 raw

错误成功：
- 若后续 slot 采集成功，当日可变成 `SUCCESS_CAPTURED`
- 此时第一份 `RAW_WITHOUT_MANIFEST` 仍在
- 再 `recover` 时，因当日已是成功且存在阻断项，会把该日改记 `DAY_FAILED`

因此：
- 不会在同一已触发 slot 立即重发
- 可能在后续 slot 再次请求
- 可能出现同日多份 raw
- `REQUESTING` 可能持续到后续 trigger 或跨日滚动
- 跨日时若上一日无 `day_final`，`_roll_trade_date` 会把上一日补记 `DAY_FAILED`，不补成功
- 人工审计可同时看到残留 `REQUESTING`、无 manifest 的 raw、以及 `RAW_WITHOUT_MANIFEST` 告警，但缺少单一确定终态

结论：FIX-02 对“成功后残留 tmp 不降级”已实现；`RAW_WITHOUT_MANIFEST` 的恢复终态仍不完整，不能声称 PROCESS_LEVEL_RECOVERY 已验证。

## 幂等与降级

- 重复 recover 对成功+残留 tmp：幂等，成功保持
- 成功事务不会仅因无害残留 tmp 降级
- 成功事务若同时存在 `HASH_MISMATCH` 或 `RAW_WITHOUT_MANIFEST`，recover 会降级
- manifest 提交失败：当前 `_run_attempt` 在成功路径上先写 parsed 再写 manifest；若 manifest 写入抛错，该异常未在该段单独收口。半成功需靠 detect_incomplete 识别，而不是靠 REQUESTING 自动终结
