【Cursor 执行完成回传】Index_399101_Collector_Development_Spec_v1_Technical_Review_Prep

Gate：
- status: TECHNICAL_REVIEW_PREP_COMPLETE_PENDING_REVIEW
- overall: PASS
- TRP-G01 至 TRP-G08: PASS
- chatgpt_review: PENDING
- 任务性质: 只读审查准备，不是规格修改，不是采集器开发，不是运行授权
- 日频 PIT: FAIL
- 历史口径: MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
- 采集器开发: NOT_AUTHORIZED，未执行
- 采集器启动: NOT_AUTHORIZED，未执行
- 真实接口请求: 未执行
- 新数据抓取: 未执行
- Development Spec: 未改
- Registry: UNCHANGED
- 数据文件: UNCHANGED
- Qlib 日历: UNCHANGED，末日仍为 2026-12-25
- Forward: UNTOUCHED（90 文件）
- Phase 4: NOT_AUTHORIZED
- Paper=NO，Live=NO
- T01-T16: 全部 NOT_RUN，未写成 PASS

哈希：
- Development Spec 十份正文 combined SHA256 读取前后均为 88b9fa41d920040b941e6670a55ae685d5b963cf965d100dea36331ad7823749
- DEVELOPMENT_SPEC.md SHA256=85321eccf4a70592025c6a44308bd3e41f2f0591acbf61537f0b1b3a07bb01fb
- MODULE_INTERFACES.md SHA256=33ddf166b17af769cbee6563de71d20c0f3a3ceba0f299751802801075ef94d3
- DATA_SAFETY.md SHA256=3651d8044c00ae75bbeeac3a841db00d36edec7ca863fbbc4a9a192a86f7c382
- TEST_PLAN.md SHA256=b20a7f261074316ca57561b8c835645a5637bc914d908acac01764737cc8e226
- 本包提取文档 combined SHA256=d0ff6967b969b7fd9edca5d848ef9cb7f8b064ab81a32d26d7f505d6f93cff26
- 执行规格补充 combined SHA256 仍为 4676f526e8d2e578956a37f0ba82a669268a207fdfe004a119d72c948ec794dd
- v1.1 三份冻结文件哈希未变
- index_members SHA256 仍为 d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
- Forward tree SHA256 仍为 e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
- 读取前后指纹对比 all_pass=true

一、Scheduler 规格原文要点
- 调度时区 Asia/Shanghai，证据时间 UTC
- 主跑 16:30，重试 16:50、17:10
- 当日第 3 次结束后停止
- 漏跑必须补失败记录，不得补成功
- 本包不安装定时任务
- 超时 40 秒，单日最多 3 次请求
- Scheduler 仅在授权启动后按交易日 16:30/16:50/17:10 触发；禁止非交易日触发成功采集
- 连续 3 个交易日无成功快照：进入 PAUSED，停止自动调度。恢复须另记事件，不回补缺口
- 状态至少包括 NOT_AUTHORIZED / BLOCKED_CALENDAR_COVERAGE / WINDOW_FROZEN / WAIT_SESSION / PRECHECK / REQUESTING / VALIDATING / SUCCESS_CAPTURED / RETRY_WAIT / DAY_FAILED / DAY_ANOMALY / PAUSED / WINDOW_COMPLETE / A_REVIEW_ELIGIBLE / STOPPED
- 开发规格要求实现覆盖执行规格状态机，但开发规格正文没有转移表
- 开发规格未写明：进程重启恢复、重复触发幂等、跨日切换、错过时刻后的处理、16:30 成功后是否还调度后续时刻
- 开发规格未写死 DAY_ANOMALY 是否计入连续 3 日无成功；冻结执行规格将 DAY_FAILED / DAY_ANOMALY 都计入 PAUSED
- 对应测试：T01、T02、T06、T12 有计划但未执行；时刻、重启、重复触发、跨日、暂停恢复、漏跑补失败记录无独立用例

二、EvidenceWriter 规格原文要点
- 只追加写入 raw/manifest/log，禁止覆盖已有文件
- 处理顺序：先记录 request_started_at，完整响应后记录 retrieved_at，计算 SHA256，先落盘 raw 再解析，校验后写 manifest，成功才写 parsed
- 原始文件名包含 capture_id、UTC 时间和 SHA256
- 打开模式只允许新建；目标文件已存在则本次尝试失败并告警，不得改写旧文件
- 解析表、manifest、日志同样只追加或新建
- 人工复核只能新增 review_append.jsonl，不得改 raw 和原始 status
- 禁止 latest.json 这类固定可覆盖文件名；禁止用新响应替换旧 raw；重复采集只新增 capture_id
- 磁盘不可写、哈希复核失败、路径越界：当日失败并告警，不回退到旧名单
- EvidenceWriter 接口：目标路径已存在则失败；成功则新建文件并返回 sha256；禁止 overwrite=true
- 开发规格未写明：capture_id 公式、原子写入/临时文件/fsync、半文件识别、manifest 提交顺序、DUPLICATE 状态
- 冻结执行规格有 capture_id=399101_<target_trade_date>_<attempt_no>_<request_started_at_utc>，以及同日不同名单记 DUPLICATE；开发规格状态清单无 DUPLICATE
- 对应测试：T05、T07、T08、T09、T15 有计划但未执行；原子写入、进程中断、磁盘写入失败、DUPLICATE 无独立用例

三、ClockChecker 规格原文要点
- publish_time 默认 null
- retrieved_at：完整响应取得时间，UTC ISO-8601，不得用请求开始时间替代
- available_time 默认等于 retrieved_at，且 available_time >= retrieved_at
- 每次记录 clock_sync_status
- 时钟未同步：可保留采集记录，但该次不得用于 B 阶段证据
- 收盘后取得的名单不得被任何下游写成当日收盘可用
- ClockChecker 输出 SYNCED / UNSYNCED / UNKNOWN；retrieved_at 必须在完整响应后采集
- 开发规格未写明：如何判定 SYNCED / UNSYNCED / UNKNOWN；UNKNOWN 是否与 UNSYNCED 同等阻断 B；ISO-8601 具体格式；request_finished_at 是否仍强制
- 冻结执行规格写明：时钟未同步或状态缺失不得用于 B；若其他成功条件满足，可记 A 观察成功，但标记时钟异常
- 对应测试：T10、T11 有计划但未执行；publish_time、available_time 不等式、UNKNOWN、同步检测方法、收盘后不可用于当日收盘决策无独立用例

四、IsolationGuard 规格原文要点
- Guard 阻止写 Registry / Qlib / Forward / 购买仓，禁止旁路写入
- 输出根目录必须独立于购买仓/已迁移 index_members、Registry、Qlib bin、Forward
- 开发实现不得写 Registry、改 index_members.parquet、改 Qlib bin 或日历、改 Forward、改已冻结研究包、把采集目录注册成 PRIMARY / PIT 数据集
- IsolationGuard：任何写路径若落在 Registry、Qlib、index_members、Forward、已冻结研究包，必须拒绝
- 采集证据区仅允许写入独立 capture 根目录；路径必须位于 capture 根下；目标文件不得已存在
- 路径越界：当日失败并告警
- 开发规格未写明：.. 穿越规范化、符号链接真实路径、全部写入口是否强制过 Guard、越权事件日志字段
- 对应测试：T13 只测写 Registry 路径，有计划但未执行；Qlib / index_members / Forward / 冻结研究包 / 路径穿越 / 符号链接无独立用例

五、T01-T16 测试矩阵
全部执行状态 NOT_RUN。原文未单列本地夹具字节。
- T01 非交易日不发请求：无 raw 成功文件，状态非 SUCCESS
- T02 日历覆盖不足：进入 BLOCKED_CALENDAR_COVERAGE
- T03 dateStr 不等于目标日：不记成功，记 REJECTED_DATE_MISMATCH 或 DELAYED
- T04 缺 seccode / 非 JSON：SCHEMA_FAIL，不记成功
- T05 n_codes=899 或相对上次增减 31：ANOMALY，原件保留
- T06 HTTP 500 / 超时：最多 3 次，之后 DAY_FAILED
- T07 空响应：留失败证据，不前值填充
- T08 目标 raw 已存在：拒绝覆盖并告警
- T09 SHA256 复核失败：不记成功
- T10 retrieved_at 早于请求开始：实现应不可能；若出现则失败
- T11 时钟 UNSYNCED：记录保留，标记不得用于 B
- T12 连续 3 日无成功：进入 PAUSED
- T13 IsolationGuard 写 Registry 路径：拒绝
- T14 成功快照日数=0 的审计导出：A3=N/A，完整 A 不得自动 PASS
- T15 人工复核：只追加 review 记录，raw 哈希不变
- T16 A1-A6 证据包字段齐全：三类结论分栏存在

六、边界覆盖
- 重复采集：部分，T08 覆盖 raw 已存在，未覆盖同日不同名单 DUPLICATE
- 进程中断：未覆盖
- 磁盘写入失败：规格有失败安全句，无测试
- 时钟漂移：部分，T11 覆盖 UNSYNCED，未覆盖 UNKNOWN 和检测方法
- 异常响应：部分，T04/T05/T07
- 日历缺失：部分，T01/T02；无 CALENDAR_MISSING 独立用例
- 暂停恢复：部分，T12 只测进入 PAUSED，不测恢复
- 未测试项均未写成 PASS

七、模块接口与状态机
- CalendarReader / ClockChecker / Fetcher / Validator / EvidenceWriter / Parser / StateStore / AuditExporter / IsolationGuard 接口已提取
- Validator.decision 开发规格接口未列出 DELAYED，但 T03 允许 DELAYED
- 开发规格模块表有 Alerter，接口文件未单列 Alerter 契约
- 架构图未画出 PAUSED、RETRY_WAIT 回到 REQUESTING、WINDOW_COMPLETE、进程重启、恢复事件

交付：
- 五个审查主题的规格原文及章节位置
- 模块状态机和关键接口定义
- T01-T16 完整测试矩阵
- 已覆盖与未覆盖的风险清单
- Development Spec 原始 SHA256 和 combined SHA256
- 本次读取前后的文件指纹对比
- 未修改声明

限制：
- 本包是审查准备完成，待独立技术审查
- 不是规格修订，不是开发授权
- 开发规格对若干安全机制只写了原则，未写实现级规则
- 勿重跑已完成的 v1 / v1.1 / 执行规格、Phase 3A / Phase 3B / 399101 资格审计、Development Spec 起草包
