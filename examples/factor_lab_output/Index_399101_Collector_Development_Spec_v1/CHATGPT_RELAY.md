【Cursor 执行完成回传】Index_399101_Collector_Development_Spec_v1

Gate：
- status: DEVELOPMENT_SPEC_DRAFTED_PENDING_REVIEW
- overall: PASS
- DS-G01 至 DS-G08: PASS
- chatgpt_review: PENDING
- 日频 PIT: FAIL
- 历史口径: MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
- 采集器开发: 未授权，未执行
- 采集器启动: 未授权，未执行
- 接口请求: 未执行
- 新数据抓取: 未执行
- Registry: 未改
- 数据文件: 未改
- v1.1 协议: 未改
- 执行规格: 未改
- Phase 4: NOT_AUTHORIZED
- Paper=NO，Live=NO，Forward=UNTOUCHED（90 文件）

规格要点：
- 采集器定位为独立轻量模块，不依赖现有研究脚本，不改 DataWarehouse 架构
- 模块：Scheduler、CalendarReader、ClockChecker、Fetcher、Validator、EvidenceWriter、Parser、StateStore、AuditExporter、IsolationGuard
- 主源参数：indexcode=399101，page=1，rows=1000
- 超时 40 秒，单日最多 3 次；调度 16:30 / 16:50 / 17:10
- 日历只读 Qlib；覆盖不足则 BLOCKED_CALENDAR_COVERAGE；本包不更新日历
- 原始响应只新建不覆盖；路径越界拒绝
- retrieved_at 为完整响应 UTC 时间；available_time 默认等于 retrieved_at；publish_time 默认 null
- ANOMALY 隔离，原件保留，不自动替代
- 连续 3 个交易日无成功快照则暂停
- AuditExporter 必须分栏输出 A1-A6 原始状态、任务记录/证据管理结论、有效运行能力结论；成功快照日数为 0 时 A3=N/A
- 测试计划 T01-T16 使用本地固定样例，本包未执行测试，也未请求真实接口
- 代码审查 14 项标准已列出，供未来开发完成后使用
- 工作量估算约 5 人日，不构成开发授权
- 保护区：Registry、index_members、Qlib bin/日历、Forward、已冻结研究包

一致性：
- v1.1 协议哈希未变
- 执行规格补充 combined SHA256 仍为 4676f526e8d2e578956a37f0ba82a669268a207fdfe004a119d72c948ec794dd
- Registry 与 index_members 哈希未变
- 未创建采集器代码文件

交付：
- Development Spec 正文
- 系统架构图
- 模块与接口定义
- 数据安全及不可覆盖设计
- 测试计划与验收矩阵
- 风险及故障处理矩阵
- 开发工作量估算
- 冻结协议一致性检查
- 文档 SHA256
- 未授权事项清单

哈希：
- combined SHA256=88b9fa41d920040b941e6670a55ae685d5b963cf965d100dea36331ad7823749

限制：
- 本包是开发规格草案，待独立评审
- 当前不批准实际开发
- 开发规格通过不等于开发授权，开发完成不等于试运行授权，运行成功不等于 PIT 资格通过
- 勿重跑已完成的 v1 / v1.1 / 执行规格、Phase 3A / Phase 3B / 399101 资格审计
