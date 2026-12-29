# 未解决问题及限制

1. 本包状态仅为 TARGETED_FIX_V2_COMPLETED_PENDING_INDEPENDENT_REVIEW，未自行标记开发验收 PASS。
2. 原 T01–T28 与 v1 十七项定点测试未重跑。
3. PROCESS_LEVEL_RECOVERY 仍为 NOT_VERIFIED；本轮只验证本地夹具崩溃注入。
4. Clock reliability 仍为 NOT_VERIFIED。
5. Fetcher 仍默认拒绝真实网络。
6. 目录 fd 方案缩小 TOCTOU 窗口，不宣称绝对消除所有操作系统竞态。
7. F_GETPATH 失败时，O_EXCL 可能已创建空文件，但不会继续写入。
8. V2-03-05 只验证已知 DISK 原因在字段合并后仍保持 paused；更广的缺字段组合未穷尽。
9. V2-03-11 复用 V2-03-08/09 的 backfill=false 结果。
10. 399101 日频 PIT 仍为 FAIL。Phase 4 未授权。Paper=NO，Live=NO。
