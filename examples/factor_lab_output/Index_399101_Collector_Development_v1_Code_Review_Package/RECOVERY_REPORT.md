# 文件写入及崩溃恢复测试报告

## 提交顺序

实现顺序：IsolationGuard 检查 -> 临时 raw -> fsync -> SHA256 复核 -> 新建最终 raw -> 校验 -> 成功时写 parsed -> 提交 manifest。  
parsed 失败时提交失败 manifest，不得记成功，不得改写 raw。

## 用例

| 用例 | 结果 | 证据要点 |
|---|---|---|
| T08 覆盖拒绝 | PASS | 预置 raw 哈希不变 |
| T09 SHA256 复核失败 | PASS | 不记成功 |
| T18 重启恢复 | PASS | attempt_no 仍为 1；半文件不当成功 |
| T21 raw 已提交无 manifest | PASS | 识别 RAW_WITHOUT_MANIFEST，状态非成功 |
| T22 fsync 失败 | PASS | PAUSED，告警，不前值填充 |
| T27 暂停与恢复 | PASS | 无恢复事件不自动恢复；失败日不回补 |

## 限制

崩溃模拟为本地故障注入，不是生产进程 kill 实测。  
目录 fsync 已在 Guard 写入后执行；跨文件系统 rename 未作为采集路径使用。
