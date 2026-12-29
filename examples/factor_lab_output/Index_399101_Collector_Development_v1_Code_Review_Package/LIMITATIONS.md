# 未解决缺陷、风险和限制

1. 真实官方接口请求未授权，也未实现 live Fetcher。
2. 默认 ClockChecker 可探测本机网络对时，但 T01–T28 使用注入时钟，本机时钟可靠性仍为 NOT_VERIFIED。
3. 官方 publish_time 仍无证据，成功 manifest 中保持 null。
4. 本地 Qlib 日历末日仍为 2026-12-25，未更新。
5. T20 在成功后的第二份不同名单通过 Validator / EvidenceWriter 单元路径验证；Scheduler 在 SUCCESS_CAPTURED 后不会自动再请求。
6. 崩溃恢复为故障注入，不是生产进程中断实测。
7. 历史日频 PIT 仍为 FAIL。
8. 历史月频口径仍为 MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT。
9. 采集器启动、定时任务、60 日观察、A/B/C 评审均未授权。
10. T01–T28 PASS 不等于运行资格或 PIT 资格。
