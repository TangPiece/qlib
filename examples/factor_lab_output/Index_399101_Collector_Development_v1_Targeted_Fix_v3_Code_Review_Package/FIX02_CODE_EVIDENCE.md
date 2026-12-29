# FIX-02 只读代码证据

本文件只陈述当前 transaction_store.py 与 Collector 调用链。本包未改源码、未改测试、未重跑测试。

## 记录格式与校验

每条记录字段：`v=1`，`seq`，`prev_status`，`event_ts`，`trade_date`，`capture_id`，`status`，`checksum_alg=sha256`，`checksum`。checksum 覆盖除 checksum 外的规范 JSON（sort_keys，分隔符无空格）。

解析 `_parse_log_bytes`（transaction_store.py 123-168）检查：

- 空文件、未以换行结束、空行、非法 JSON、非对象
- 版本或 checksum 算法不支持
- 单条 checksum 不匹配
- `seq` 必须从 1 连续递增
- trade_date / capture_id 必须匹配
- status 必须属于已知集合
- `prev_status` 必须等于上一条 status
- 转移必须属于 ALLOWED_TX_TRANSITIONS
- `(seq, checksum)` 重复则拒绝

因此：删除中间记录会造成序号缺口；重排会造成 seq 或 prev_status 不匹配；重复记录会先撞上 seq 异常。逐条 checksum 不是前序 checksum 的哈希链，链完整性靠 seq + prev_status + 转移表。

写入：`record` 先 `history` 校验现有日志，再追加。追加走 Guard.append_bytes → `_write_all`：短写继续，零字节失败；随后 fsync。写后回读最后一条 checksum。

短写注入只把第一轮写成 1 字节，不是操作系统任意短写。零字节与 fsync 失败走注入开关。

## 状态转移表

```
None -> REQUEST_STARTED
REQUEST_STARTED -> RAW_TEMP_WRITTEN | RAW_COMMITTED | DAY_FAILED | INCOMPLETE
RAW_TEMP_WRITTEN -> RAW_COMMITTED | INCOMPLETE | DAY_FAILED
RAW_COMMITTED -> PARSED_COMMITTED | MANIFEST_COMMITTED | INCOMPLETE | HASH_MISMATCH | DAY_FAILED
PARSED_COMMITTED -> MANIFEST_COMMITTED | INCOMPLETE | DAY_FAILED
MANIFEST_COMMITTED -> SUCCESS_CAPTURED | DAY_FAILED | INCOMPLETE
SUCCESS_CAPTURED -> CLEANUP_PENDING
CLEANUP_PENDING -> CLEANUP_PENDING | CLEANUP_COMPLETED
INCOMPLETE / HASH_MISMATCH / DAY_FAILED / CLEANUP_COMPLETED -> 无后继
```

REQUEST_STARTED 不能直接到 SUCCESS_CAPTURED。RAW/PARSED/MANIFEST 不会自动升为 SUCCESS。

## 损坏到阻断请求

- `history` 遇损坏抛 TxCorrupt，不把损坏日志解释为空。
- `scan_trade_date` 扫描当日全部 capture 日志。
- `recover`：load 后若有 current_trade_date，则 `_reconcile_transactions` → `scan_trade_date`；捕获 TxCorrupt 返回 TX_CORRUPT。
- `trigger`：load 后扫描 current_trade_date；`_roll_trade_date` 后再 reconcile；两处 TxCorrupt 均 `requested=False`。
- Collector 不删除原损坏日志。

若 `current_trade_date` 为空，recover/trigger 不会扫描当日事务目录。V3-02-05/06/07 在损坏前把 current_trade_date 写成当日。

## 历史测试对应

| 编号 | 历史结果要点 | 覆盖边界 |
|---|---|---|
| V3-02-01 | seq=1, v=1 | 正常追加 |
| V3-02-02 | status=REQUEST_STARTED, checksum_ok=true | 注入短写后记录完整。通过条件只检查 status |
| V3-02-03 | failed=true, parsed_ok=false | 零字节不得提交成功事务 |
| V3-02-04 | failed=true | 只断言写入失败，未断言后续 trigger 不请求 |
| V3-02-05 | recover/trigger=TX_CORRUPT, requested=false, raws=[], fetches=0 | 半行。同一进程内 recover，不是操作系统级重启 |
| V3-02-06 | 同上 | 非法 JSON |
| V3-02-07 | 同上 | checksum 不匹配 |
| V3-02-08 | failed=true | 写入侧拒绝 REQUEST_STARTED→SUCCESS_CAPTURED。未测磁盘上已落盘的非法转移记录 |
| V3-02-09 | raw 仍为 1 | 重复 recover |
| V3-02-10 | requested=false, reason=UNRESOLVED_TX | 未解决事务不发新请求 |

未纳入 V3 测试：中间记录删除、记录重排、重复记录、空日志文件、磁盘上非法转移但 checksum 重算后的记录。代码对 seq 缺口、prev_status、重复键有检查，但这些路径本轮没有 Fixture 证据。

V3-02-05/06/07 的通过条件要求 recover/trigger 为 TX_CORRUPT 且 requested=false；历史 actual 同时记录 raws=[]、fetches=0。未检查 manifest 数量。
