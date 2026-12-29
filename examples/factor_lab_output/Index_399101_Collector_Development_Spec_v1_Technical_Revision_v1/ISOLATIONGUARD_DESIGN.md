# IsolationGuard 安全边界和写入路径设计

本文件把隔离原则写成强制机制。本包不创建采集目录。

## 1. 强制入口

以下写入口必须全部经过 IsolationGuard，禁止模块直接写文件：

- raw 临时文件与最终 raw
- manifest
- parsed
- StateStore
- scheduler / capture / alert 日志
- gaps / duplicates / review_append
- AuditExporter 输出
- 恢复事件
- 任何临时文件、锁文件、半文件归档

不允许 Fetcher、Parser、Scheduler、Alerter 或其他模块绕过 Guard 直接写文件。

## 2. 路径检查顺序

每次写入前必须：

1. 将目标路径转为绝对路径
2. 规范化，消除 `.` 和 `..`
3. 若路径存在或父路径存在，解析符号链接得到真实路径
4. 确认真实路径位于独立 capture 根目录之下
5. 确认真实路径不落在任何保护区或其子路径
6. 确认最终目标文件尚不存在；日志类 append-only 文件除外，且 append 也必须过 Guard
7. 任一步失败：拒绝写入，记录越权或拒绝事件，当日失败并告警

只检查字符串前缀、不解析 `..` 和符号链接，视为不合格实现。

## 3. 保护区

保护范围不得缩小：

- DataWarehouse Registry
- 已迁移 `index_members` 及购买仓原件
- Qlib bin
- Qlib 交易日历
- Forward journal / meta
- 已冻结研究包

采集器不得在现有数据仓库中增加写入例外。  
capture 根目录必须独立于上述保护区。

## 4. 越权事件

越权或拒绝写入必须留下可审计事件，至少包含：

- `event_ts` UTC
- `module`
- `requested_path`
- `canonical_path`
- `realpath`
- `deny_reason`：`PATH_ESCAPE` / `SYMLINK_ESCAPE` / `PROTECTED_PATH` / `OUTSIDE_CAPTURE_ROOT` / `OVERWRITE_DENIED`
- `target_trade_date`
- `capture_id`（若有）
- `action = DENIED`

拒绝后：

- 本次尝试失败
- 写 alert 日志
- 不得改道写到其他未授权位置
- 不得回退到旧名单

## 5. 只读访问

CalendarReader 只读 Qlib 日历。  
Guard 对保护区只读或不访问。  
只读失败不得改用自写日期加减。
