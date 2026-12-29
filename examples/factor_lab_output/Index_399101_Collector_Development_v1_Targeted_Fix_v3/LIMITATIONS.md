# 剩余限制

1. PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。
2. Clock reliability 仍 NOT_VERIFIED。
3. dirfd 与根身份复核缩小窗口，不宣称零竞态。
4. Fetcher 真实网络与超时能力未实现，ALLOW_REAL_NETWORK=False。
5. 旧状态缺少 pause_reason 现在按必要字段缺失进入 STATE_CORRUPT，不再只保持 PAUSED。
6. 399101 日频 PIT 仍 FAIL；历史口径仍 MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT。
7. Collector_Runtime 仍 NOT_AUTHORIZED。Phase 4 仍 NOT_AUTHORIZED。Paper=NO，Live=NO。
