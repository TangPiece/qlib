# FIX-02 只读代码证据

本文件只陈述当前实现。本包未改代码、未重跑测试。

## 实际提交顺序

collector._run_attempt 成功路径的实际顺序是：

1. fetch
2. tx REQUEST_STARTED
3. EvidenceWriter.commit_raw：tmp 写入 → Guard 读 tmp → 写最终 raw → Guard 读最终 raw → 清理 tmp
4. tx RAW_COMMITTED
5. parser + commit_parsed_parquet
6. tx PARSED_COMMITTED
7. commit_manifest（写入 commit_status=COMMITTED）
8. tx MANIFEST_COMMITTED
9. 若失败/重试类 manifest：tx DAY_FAILED
10. 若 SUCCESS：tx SUCCESS_CAPTURED，并写 day_success_snapshot / day_final

因此 PARSED 在 MANIFEST 之前。状态名列表不能单独当作顺序证明。

RAW_TEMP_WRITTEN 在 TX_STATES 中定义，但 collector 成功路径没有记录该状态。tmp 写入后崩溃时，事务日志可能仍停在 REQUEST_STARTED。

## 事务日志

- 路径按 capture_id 分开：transactions/<trade_date>/<capture_id>.jsonl
- 写入：Guard.append_bytes，O_APPEND，写后 fsync 文件 fd
- append-only：只追加 JSON 行，不改写旧行
- 每条记录无独立 checksum / 长度前缀
- 未处理短写：os.write 一次写入全部字节，没有循环写满检查
- 半条日志：latest()/history() 对最后一行 json.loads；若半行无法解析，当前 recover 没有把 JSON 损坏转成 STATE_CORRUPT 的专门分支，会向上抛出
- 日志文件不存在：latest 返回 None
- 终态 SUCCESS_CAPTURED / INCOMPLETE / HASH_MISMATCH / DAY_FAILED 之后，只允许再记 CLEANUP_PENDING / CLEANUP_COMPLETED，或重复同一状态；否则返回当前终态不追加

list_capture_ids 用 Path.glob，不经 Guard。latest 先 Path.exists，再 Guard.read_bytes。

## 恢复

recover：
1. state.load；load_error 则 STATE_CORRUPT
2. 有 current_trade_date 则 `_reconcile_transactions`

`_reconcile_transactions`：
- detect_incomplete 扫描 raw/manifest/parsed
- 成功后残留 tmp：CLEANUP_PENDING → cleanup_tmp → 成功则 CLEANUP_COMPLETED
- 阻断项：若 capture 已在 success_ids 且不是 HASH_MISMATCH，不降级该成功事务，但仍可记入 unresolved 候选，随后 `unresolved = set(unresolved) - success_ids`
- HASH_MISMATCH：取消该 capture 的成功快照，记 HASH_MISMATCH
- 其他阻断：若最新事务不是终态，记 INCOMPLETE
- 事务日志中尚未终态的 capture：记 INCOMPLETE
- 有成功快照：日状态保持 SUCCESS_CAPTURED
- 无成功快照且 status==REQUESTING 或 unresolved 非空：status=INCOMPLETE

因此 RAW_WITHOUT_MANIFEST 后 REQUESTING 会被收口为 INCOMPLETE。重复 recover 不调用 fetch，也不新建 raw。

## 同日后续 slot

trigger 在 reconcile 之后：
- 若 day_final==SUCCESS_CAPTURED 或 success_snapshot 存在：不请求
- 若 state.unresolved(trade_date)：不请求，reason=UNRESOLVED_TX
- scheduler.should_request 同样：unresolved 且无 success_snapshot 则拒绝

已成功快照存在时，另一笔不完整 raw 不会把日状态降为 DAY_FAILED。V2-02-08 历史结果：first SUCCESS_CAPTURED，recover 后 day 仍 SUCCESS_CAPTURED，raws=2。

## 跨日

`_roll_trade_date`：若上一日无 day_final，补记 DAY_FAILED，不补成功。不改写已有 day_final。跨日恢复是否改写前一日成功结果：set_day_final 禁止把 SUCCESS_CAPTURED 改成其他状态。

## 崩溃点

| 崩溃点 | 代码行为 | 历史测试 |
|---|---|---|
| raw 已提交、manifest 未写 | inject_crash_after_raw：raw 已提交，tx RAW_COMMITTED，status 仍写 REQUESTING，返回 INCOMPLETE；recover 后不得保持 REQUESTING | V2-02-01 recover_status=INCOMPLETE，unresolved 非空 |
| parsed 提交中 | inject_crash_during_parsed 在写 parsed 前抛错；collector 记 INCOMPLETE | V2-02-07 非 SUCCESS |
| manifest 提交中 | inject_crash_during_manifest 在写 manifest 前抛错；此时 parsed 可能已提交 | V2-02-06 recover 非 REQUESTING |
| 成功后 tmp 清理失败 | inject_tmp_cleanup_fail | V2-02-11 成功保持 |

PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。上述崩溃是 fixture 注入，不是真实进程杀死。

## 事务状态转移表

| 前置 | 事件 | 写入顺序 | 持久化 | 后置 | 异常 | recover |
|---|---|---|---|---|---|---|
| 无 | 开始请求 | fetch 后 | tx jsonl append+fsync | REQUEST_STARTED | 写失败上抛 | 未终态则 INCOMPLETE |
| REQUEST_STARTED | raw 提交成功 | tmp→raw→hash | raw 文件 + tx | RAW_COMMITTED | EvidenceError/GuardDenied → DAY_FAILED 或 PAUSED | RAW_WITHOUT_MANIFEST → INCOMPLETE |
| RAW_COMMITTED | parsed 成功 | 写 parquet | parsed 文件 + tx | PARSED_COMMITTED | 记 INCOMPLETE，日状态 INCOMPLETE | PARSED_WITHOUT_MANIFEST 可被 detect |
| PARSED_COMMITTED | manifest 成功 | 写 manifest COMMITTED | manifest + tx | MANIFEST_COMMITTED | 记 INCOMPLETE | MANIFEST_WITHOUT_PARSED / 不完整则非成功 |
| MANIFEST_COMMITTED | 校验成功且 parsed_ok | 写 snapshot/day_final | state.json replace + tx | SUCCESS_CAPTURED | 无 | 保持成功 |
| MANIFEST_COMMITTED | 失败或重试类结果 | 记 day/attempt | tx DAY_FAILED | DAY_FAILED | 无 | 不作为 unresolved 采集事务 |
| 成功后残留 tmp | recover 发现 RESIDUAL_TMP | cleanup | tx CLEANUP_* | CLEANUP_COMPLETED 或保持 PENDING | 告警 | 不降级成功 |
| 任意非清状态 | 哈希与文件名不符 | 取消该成功快照 | tx HASH_MISMATCH | HASH_MISMATCH | 无 | 若该 capture 是成功快照则取消快照 |

## 直接回答

- transaction log 是否 append-only：是，只 append_bytes。
- 每条日志是否有完整性校验：否。
- append 是否处理部分写入：否，单次 os.write，无短写循环。
- 是否 fsync：append_bytes 对文件 fd fsync；未额外 fsync 父目录，除 write_new_bytes 成功路径 fsync parent_fd。
- 半条日志如何识别：无专门识别；json.loads 失败会抛错。
- 日志损坏是否 fail-closed：当前没有把事务日志损坏映射为 STATE_CORRUPT / PAUSED 的完整入口。
- RAW_COMMITTED 后崩溃：detect RAW_WITHOUT_MANIFEST，记 INCOMPLETE，status 离开 REQUESTING。
- PARSED_COMMITTED 后崩溃：parsed 已在、manifest 未完成时不得成功；V2-02-06/07 覆盖注入崩溃。
- MANIFEST_COMMITTED 后崩溃：若尚未写 SUCCESS_CAPTURED 与 snapshot，recover 依赖文件扫描与事务日志；V2-02-12 把 state 改回 REQUESTING 后 recover 不再保持 REQUESTING，历史结果为 SUCCESS_CAPTURED。
- SUCCESS_CAPTURED 是否可能被后续 INCOMPLETE 覆盖：tx.record 拒绝改写已确定终态；set_day_final 拒绝把 SUCCESS 改成其他状态。
- 同日后续 slot：unresolved 且无 success_snapshot 则不请求。
- 同日有成功快照和另一笔未完成事务：日状态保持成功，另一 raw 保留。
- 重复 recover：V2-02-02 三次后 raw 仍为 1，状态不变。
- 跨日恢复：上一日无终态补 DAY_FAILED；已成功不被改写。
