# DISK_WRITE_FAILED 恢复流程

1. raw 写入失败且原因含磁盘故障：`paused=true`，`pause_reason=DISK_WRITE_FAILED`，`status=PAUSED`。
2. 暂停期间 `trigger` 不发请求。
3. 人工恢复入口 `apply_resume_event` 读取 `pause_reason`。
4. 若为 `DISK_WRITE_FAILED`：
   - 先执行 capture 根可写探测；
   - 失败：保持 `PAUSED`，`resumed=false`，`backfill=false`；
   - 成功：写入独立 resume 审计事件，解除暂停，`status=WAIT_SESSION`，`backfill=false`。
5. 恢复后不把失败日改写成成功。
6. 连续三日无成功仍按原规则暂停，`pause_reason=CONSECUTIVE_FAIL_3`。该原因不走磁盘可写探测分支。

## 定点测试事实

| 测试 | 结果 |
|---|---|
| FIX-03-01 磁盘仍不可写 | PASS，resume 保持 PAUSED，后续 trigger `requested=false` |
| FIX-03-02 磁盘恢复可写 | PASS，`resumed=true`，`backfill=false`，次日 `SUCCESS_CAPTURED`，旧日不是成功 |
| FIX-03-03 三日无成功 | PASS，第三日 `PAUSED`，`pause_reason=CONSECUTIVE_FAIL_3` |
