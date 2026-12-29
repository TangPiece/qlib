# 剩余限制（只读复核，未改代码）

1. PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。V2 崩溃测试是 fixture 注入。
2. Clock reliability 仍 NOT_VERIFIED。
3. dirfd 缩小窗口，不宣称操作系统竞态为零。
4. F_GETPATH 若在 O_EXCL 创建之后失败，可能留下空文件；当前无专门隔离清理。V2-01-04 因 inject 在创建前失败，未覆盖该残留路径。
5. V2-01-05 历史通过条件是 Registry 哈希不变；实际 denied=False。
6. 事务日志无逐条 checksum，无短写循环，半行 JSON 损坏没有映射到 STATE_CORRUPT 的完整入口。
7. RAW_TEMP_WRITTEN 已定义但成功路径未记录。
8. detect_incomplete / list_capture_ids 仍用 Path.glob/iterdir/exists，不经 dirfd。
9. V2-03-05 未穷尽缺字段组合；paused 字段缺失会被默认 False。
10. V2-03-11 复用 V2-03-08/09 的 backfill=false。
11. 本包未重跑 33 项测试，历史结果仍为 33 PASS / 0 FAIL。
12. 399101 日频 PIT 仍 FAIL；历史口径仍 MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT。
13. Collector_Runtime 仍 NOT_AUTHORIZED。Phase 4 仍 NOT_AUTHORIZED。Paper=NO，Live=NO。
