# 未解决问题及剩余限制

本包只完成定点修复与新增 Fixture 测试，不是开发验收 PASS，也不是运行授权。

1. 原开发包审查结论仍为 REVISE；本包状态仅为 `TARGETED_FIX_COMPLETED_PENDING_INDEPENDENT_REVIEW`。
2. 原 T01–T28 未重跑，T26 / EvidenceWriter 的历史审查结论仍以原审查为准，等待本次独立复核。
3. `PROCESS_LEVEL_RECOVERY` 仍为 `NOT_VERIFIED`。FIX-02-04 在 raw 已提交但进程中断后，recover 能识别 `RAW_WITHOUT_MANIFEST`，但当日状态仍可能停留在 `REQUESTING`。
4. 时钟可靠性仍为 `NOT_VERIFIED`。
5. Fetcher 仍默认拒绝真实网络；live fetcher 未实现；`ALLOW_REAL_NETWORK=False`。
6. Collector_Runtime 仍为 `NOT_AUTHORIZED`。
7. 399101 日频 PIT 仍为 FAIL；历史口径仍为 `MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT`。
8. 缺口交易日 2026-12-14 至 2026-12-25 仍永久不回补。
9. DataWarehouse 全树 SHA256、Qlib bin 全树 SHA256 在修复前未记录，本包标为不可验证；已对账 Registry 五文件、index_members、DATA_CATALOG、calendar、Forward、冻结包哈希，且这些路径在修复开始后无新增 mtime。
10. FIX-02-06 在 parsed 失败时未写出成功 manifest，因此 `detect_incomplete` 当时无 `MANIFEST_WITHOUT_PARSED`；该类型仅在成功 manifest 缺少 parsed 时触发。
11. `commit_raw` 若在 tmp 已写但最终 raw 未提交时发生 SHA256 失败，tmp 可能残留，需由后续 recover 识别为 `TMP_RAW`。
12. 旧状态文件若只有 `paused=true` 而没有 `pause_reason`，恢复入口不会走磁盘可写探测。本包新产生的磁盘暂停会写入 `pause_reason`。
13. Phase 4 仍为 `NOT_AUTHORIZED`。Paper=NO，Live=NO。Forward 未改。
