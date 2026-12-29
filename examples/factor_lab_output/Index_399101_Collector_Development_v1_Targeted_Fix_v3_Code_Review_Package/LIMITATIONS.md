# 剩余限制

1. PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。V3-03 重构 Collector 是同进程重新加载。
2. Clock reliability 仍 NOT_VERIFIED。测试注入 SYNCED。
3. 根身份复核缩小窗口，不宣称操作系统竞态为零。
4. Fetcher 真实网络与超时能力未实现，ALLOW_REAL_NETWORK=False。
5. 事务日志有 seq / prev_status / 单条 checksum，不是前序 checksum 哈希链。V3 未测中间记录删除、重排、重复记录。
6. State schema 未校验 current_trade_date 格式、day_final 内部值、paused 与 status 一致性、attempt_no 上限。
7. V3-03 异常用例未记录 raw / manifest / fetches。
8. 399101 日频 PIT 仍 FAIL；历史口径仍 MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT。
9. Collector_Runtime 仍 NOT_AUTHORIZED。Phase 4 仍 NOT_AUTHORIZED。Paper=NO，Live=NO。
