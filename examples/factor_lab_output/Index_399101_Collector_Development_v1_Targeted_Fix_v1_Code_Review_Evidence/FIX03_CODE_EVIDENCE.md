# FIX-03 代码证据

本包只读，未改源码，未重跑测试。

## 新状态

磁盘写入失败：
- `paused=true`
- `pause_reason=DISK_WRITE_FAILED`
- `status=PAUSED`

`apply_resume_event`：
1. 校验 resume 事件字段
2. 仅当 `paused` 且 `pause_reason == "DISK_WRITE_FAILED"` 时探测可写
3. 探测失败：保持 PAUSED，返回 `resumed=false`，`backfill=false`，不写 resume 成功事件，不解除暂停
4. 探测成功或非该原因：写 resume 事件，`paused=false`，`pause_reason=null`，`status=WAIT_SESSION`，`consecutive_no_success=0`，`backfill=false`

暂停期间 `trigger`：不发请求；交易日无终态则记 `PAUSED`。

连续三日无成功：`pause_reason=CONSECUTIVE_FAIL_3`，恢复时不走磁盘探测分支。

## 兼容问题：必须标为未解决

`pause_reason` 探测条件是精确等于 `DISK_WRITE_FAILED`。

| 状态 | 恢复时是否做可写探测 | 是否可能解除暂停 |
|---|---|---|
| paused + DISK_WRITE_FAILED | 是 | 仅探测成功后 |
| paused + pause_reason 缺失 / null | 否 | 是，直接走普通恢复 |
| paused + pause_reason 空字符串 | 否 | 是 |
| paused + 未知 pause_reason | 否 | 是 |
| 旧状态文件无 pause_reason 键 | load 后合并默认值 null | 是，可能绕过磁盘检查 |
| 状态 JSON 损坏 | `load` 抛错，Collector 初始化失败 | 不进入恢复 |
| 三日失败暂停 | 否 | 按普通恢复 |

结论：旧状态或未知 `pause_reason` 可以绕过本次新增的磁盘可写性检查。当前不是 fail-closed。FIX-03 不能声称完全通过。

## 其他

- 本包新产生的磁盘暂停会写 `pause_reason`
- 定点测试 FIX-03-01/02/03 覆盖新状态，未覆盖旧状态缺字段
- `inject_disk_unwritable` 仅测试注入；生产探测走 `probe_writable`
