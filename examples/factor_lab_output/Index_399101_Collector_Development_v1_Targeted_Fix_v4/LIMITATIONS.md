# 剩余限制

1. PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。V4 测试中的 recover / 重构 Collector 不是操作系统级进程恢复。
2. Clock reliability 仍 NOT_VERIFIED。
3. dirfd 与根路径/fd inode 复核缩小窗口，复核与随后相对打开之间仍有竞态。不宣称零竞态。
4. Fetcher 真实网络与超时能力未实现，ALLOW_REAL_NETWORK=False。
5. calendar_reader 仍用 Path.exists 只读 Qlib 日历，该路径不在 capture 根内。
6. IsolationGuard.inspect / _realpath_for_check 仍用 Path.exists 做路径检查；capture 内业务枚举已改走 Guard。
7. 事务 checksum 不是前序 checksum 哈希链。
8. V4-01-01 把 audit 文件符号链接到 Registry 后，实际拒绝原因是 PROTECTED_PATH，不是 SYMLINK_ESCAPE。
9. 改前 DataWarehouse 全树指纹第一次使用了未全局排序的 walk 顺序，得到非规范哈希；随后用规范 files.sort() 方法复核，文件数与哈希与历史值一致。该差异不是数据文件变更。
10. TEST_RUN.log 由测试报告摘要重建，不是现场 stdout 原文。
11. 399101 日频 PIT 仍 FAIL；历史口径仍 MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT。
12. Collector_Runtime 仍 NOT_AUTHORIZED。Phase 4 仍 NOT_AUTHORIZED。Paper=NO，Live=NO。
