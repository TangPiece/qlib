【Cursor 执行完成回传】Index_399101_Collector_Development_Spec_v1_Technical_Revision_v1

Gate：
- status: REVISION_DRAFT_PENDING_REVIEW
- overall: PASS
- RV-G01 至 RV-G08: PASS
- chatgpt_review: PENDING
- 任务性质: 仅修订开发规格文档
- 日频 PIT: FAIL
- 历史口径: MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
- 采集器开发: NOT_AUTHORIZED，未执行
- 采集器启动: NOT_AUTHORIZED，未执行
- 测试: 未执行，T01-T28 全部 NOT_RUN
- 真实接口请求: 未执行
- 新数据抓取: 未执行
- 原 Development Spec v1: 未改
- v1.1 协议: 未改
- 执行规格: 未改
- Registry: UNCHANGED
- 数据文件: UNCHANGED
- Qlib 日历: UNCHANGED，末日仍为 2026-12-25
- Forward: UNTOUCHED（90 文件）
- Phase 4: NOT_AUTHORIZED
- Paper=NO，Live=NO

哈希：
- 原 Development Spec v1 combined SHA256 仍为 88b9fa41d920040b941e6670a55ae685d5b963cf965d100dea36331ad7823749
- 修订正文 combined SHA256=21b1e41df7339a7116f317e4301fce331c422acaef5a88cbeb1198d1a952d698
- 执行规格补充 combined SHA256 仍为 4676f526e8d2e578956a37f0ba82a669268a207fdfe004a119d72c948ec794dd
- v1.1 三份冻结文件哈希未变
- index_members SHA256 仍为 d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
- Forward tree SHA256 仍为 e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
- 一致性检查 all_pass=true

修订要点：
- capture_id 采用冻结执行规格公式 399101_<target_trade_date>_<attempt_no>_<request_started_at_utc>
- Scheduler 已给出完整状态转移表
- 16:30 成功后，16:50 和 17:10 不得再请求
- 仅前次未取得有效成功快照时才允许进入下一重试时刻
- 当日最多 3 次，进程重启不得重置请求次数
- 重复触发必须幂等
- 错过预定时刻不得事后补造成功采集
- 跨交易日重置每日请求计数；上一日无最终记录必须补失败记录
- DAY_FAILED 和 DAY_ANOMALY 均计入连续无成功交易日
- 连续 3 个交易日无成功快照进入 PAUSED
- 暂停恢复必须产生独立审计事件，不得回补缺口
- WINDOW_COMPLETE、A_REVIEW_ELIGIBLE 不得自动触发资格升级
- EvidenceWriter 提交顺序为 temp -> fsync -> SHA256 复核 -> 最终 raw -> manifest -> 成功后 parsed
- 目标文件已存在均拒绝覆盖
- manifest 未完成不得登记为成功
- 半文件不得记成功
- 同日不同名单全部保留并记 DUPLICATE
- parsed 失败不得影响或覆盖 raw
- 磁盘写入失败不得回退到旧名单
- ClockChecker 给出 SYNCED / UNSYNCED / UNKNOWN 判定依据
- UNKNOWN、UNSYNCED、状态缺失均不得用于 B 阶段
- 必须记录 request_started_at、request_finished_at、retrieved_at
- publish_time 无官方证据时为 null
- available_time 不得早于 retrieved_at
- 收盘后名单不得用于当日收盘决策
- IsolationGuard 覆盖全部写入口
- 写入前必须规范化路径、检查 .. 穿越、解析符号链接真实路径
- 保护区包括 Registry、index_members、购买仓、Qlib bin、Qlib 日历、Forward、已冻结研究包
- 越权写入必须拒绝并记录事件字段
- Validator.decision 已包含 DELAYED 和 DUPLICATE
- Alerter 已补正式接口契约
- 测试矩阵保留 T01-T16 并新增 T17-T28
- T17: 成功后不再请求
- T18: 进程重启及状态恢复
- T19: 重复触发幂等
- T20: 同日不同名单 DUPLICATE
- T21: 写入中断及半文件识别
- T22: 磁盘写入失败
- T23: 时钟 UNKNOWN
- T24: 时钟漂移和检测失败
- T25: 路径穿越及符号链接
- T26: 全部保护区写入拦截
- T27: 暂停后恢复事件
- T28: 错过时刻及跨日次数重置
- 全部测试使用本地固定样例，真实接口=否，状态=NOT_RUN

仍未验证：
- T01-T28 未执行
- 无采集器代码
- 时钟检测方法只冻结判定口径，未做本机实测
- 官方 publish_time 仍无证据
- 连续运行稳定性仍为 NOT_VERIFIED

交付：
- 修订后的 Development Spec 正文
- Scheduler 完整状态转移表
- EvidenceWriter 提交与恢复流程
- ClockChecker 判定及阻断规则
- IsolationGuard 安全边界和写入路径设计
- T01-T28 完整测试矩阵
- 模块接口和架构图同步版本
- 原规格与修订稿 DIFF
- 冻结协议一致性检查
- 修订前后 SHA256
- 未解决问题及未授权事项清单

限制：
- 本包是修订草案，待独立评审
- 修订完成不等于开发授权
- 开发完成不等于试运行授权
- 运行成功不等于 PIT 资格通过
- 勿重跑已完成的 v1 / v1.1 / 执行规格、Phase 3A / Phase 3B / 399101 资格审计、Development Spec v1、技术审查准备包
