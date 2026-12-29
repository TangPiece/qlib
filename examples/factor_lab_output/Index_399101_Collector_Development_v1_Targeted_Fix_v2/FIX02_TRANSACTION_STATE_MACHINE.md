# FIX-02 事务状态机和恢复转移表

## 事务状态

REQUEST_STARTED → RAW_COMMITTED → PARSED_COMMITTED → MANIFEST_COMMITTED → SUCCESS_CAPTURED  
任一未完成崩溃点 → INCOMPLETE  
raw 哈希不一致 → HASH_MISMATCH  
成功后残留 tmp → CLEANUP_PENDING → CLEANUP_COMPLETED  
已提交失败/重试 manifest → DAY_FAILED（该 capture 终态，不阻断为未解决）

日状态与事务状态分离：
- capture 事务状态：transactions/<date>/<capture_id>.jsonl
- 当日采集状态：state.status / day_final
- 当日成功快照：day_success_snapshot
- 当日未解决事务：day_unresolved_tx

## 恢复规则

- RAW_WITHOUT_MANIFEST：该 capture_id 记 INCOMPLETE，status 不得停留 REQUESTING。
- 同日存在未解决事务且尚无成功快照：后续 slot 不发请求。
- 重复 recover 不新建 raw/manifest。
- 不完整事务不得升格为成功。
- 另一 capture_id 的不完整事务不得把已成功快照降为 DAY_FAILED。
- 成功 capture 自身 HASH_MISMATCH 时，取消该成功快照。

## 崩溃点

| 崩溃点 | 触发结果 | recover 后 |
|---|---|---|
| raw 已提交、manifest 未写 | 返回 INCOMPLETE，持久化曾为 REQUESTING | status 非 REQUESTING，unresolved 非空 |
| manifest 提交中崩溃 | 非 SUCCESS | recover 后非 REQUESTING |
| parsed 提交中崩溃 | 非 SUCCESS | recover 后非 SUCCESS |
