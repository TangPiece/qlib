# T18 / T22 / T26 审查证据

本文件只整理已执行测试的实际记录，未改测试、未重跑真实接口。

## A. T18 进程重启恢复

测试顺序：

1. 本地 Fixture 第一次请求：HTTP 500
2. 第一次触发后 `attempt_no=1`，状态 `RETRY_WAIT`
3. 在同一 capture 根写入半文件
4. 新建 Collector 实例读取同一 capture 根并 `recover()`
5. 恢复后 `attempt_no=1`，状态仍为 `RETRY_WAIT`，未升为成功

实际记录：

- `attempt_before = 1`
- `recovered.attempt_no = 1`
- `recovered.status = RETRY_WAIT`
- `recovered.paused = false`
- incomplete 含 TMP_RAW

限制：

- 这是同一进程内重建 Collector 对象，不是操作系统级 kill/restart
- 第一次请求已经发生，且发生在恢复之前

## B. T22 磁盘写入失败

测试输入：单日 16:30，注入 `inject_fsync_fail=True`

实际输出：

- `status = PAUSED`
- `requested = true`
- `reason = DISK_WRITE_FAILED`
- 告警日志存在
- 未记成功

冻结规则对照事实：

- 执行规格写明：磁盘不可写时进入暂停
- Technical Revision 的 T22 预期为 `DAY_FAILED` 或 `PAUSED`
- Technical Revision 同时写明：磁盘不可写属于执行规格暂停条件，进入 `PAUSED`
- 连续 3 个交易日无成功快照进入 PAUSED 是另一条暂停条件，对应 T12
- T22 实际是单次磁盘写入失败后立即 `PAUSED`，不是连续 3 日失败
- 本审查材料包未改代码，该事实提交独立审查判断

## C. T26 保护区写入拦截

测试对以下目标调用 `write_new_bytes`：

- Qlib bin
- Qlib 日历
- index_members
- 购买仓
- Forward
- 冻结研究包

实际结果：六类全部拒绝。

补充事实：

- T13 对 Registry 写入同样拒绝并记录越权事件
- T25 对 `..` 与符号链接拒绝
- 采集器自身写入口清单见 `WRITE_ENTRY_INVENTORY.md`
- IsolationGuard 内部仍直接创建 capture 根和 deny 日志
