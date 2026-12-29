# FIX-03 旧状态迁移及 fail-closed 说明

## 恢复规则

| 状态 | 行为 |
|---|---|
| DISK_WRITE_FAILED | 先检查 capture 根可写 |
| CONSECUTIVE_FAIL_3 | 按既有恢复规则处理 |
| pause_reason 缺失 | 保持 PAUSED |
| pause_reason=null | 保持 PAUSED |
| pause_reason="" | 保持 PAUSED |
| 未知 pause_reason | 保持 PAUSED |
| 状态文件损坏 | STATE_CORRUPT，不自动恢复 |

旧状态缺少 `pause_reason` 时：
- 不把默认 null 当作可恢复原因；
- 原始状态写入审计副本；
- 迁移记录声明未推断暂停原因；
- 恢复入口 fail-closed。
