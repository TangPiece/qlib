【Cursor 执行完成回传】Index_399101_Future_Daily_PIT_Capture_Readiness_v1.1 补充修订

Gate：
- status: PROTOCOL_SUPPLEMENTED_PENDING_FINAL_REVIEW
- overall: PASS
- freeze_status: SUPPLEMENTED_PENDING_FINAL_INDEPENDENT_REVIEW
- 初评: PASS_WITH_LIMITATIONS / PENDING_FREEZE
- 终评: PENDING
- 日频 PIT: FAIL
- 历史口径: MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
- 采集器: 未启动，未授权
- 新数据抓取: 未执行
- 未重跑 v1 接口探测
- 未重跑 v1.1 一致性检查
- Registry: 未改
- 数据文件: 未改
- Phase 4: NOT_AUTHORIZED
- Paper=NO，Live=NO，Forward=UNTOUCHED（90 文件）

本轮仅补充协议文字及差异记录：
- CAPTURE_OPERATIONAL 客观准入：A1 采集任务记录；A2 交易日覆盖且无无记录交易日；A3 成功快照 dateStr 等于目标交易日；A4 原始响应或无响应失败证据及 SHA256 可复核；A5 失败原因齐全且未前值填充；A6 重复采集独立保留且历史原始响应未被覆盖
- A 通过只证明观察窗口内采集运行和完整性，不代表历史 PIT 资格
- AVAILABILITY_AUDITED 条件：B1 A 已通过；B2 retrieved_at 为完整响应取得时间且统一时区、优先 UTC；B3 时钟同步状态齐全且用于审计的成功记录已同步；B4 原始证据齐全可复核；B5 available_time 计算可复核且未提前到 retrieved_at 之前；B6 独立审计确认实际使用时间不得早于 available_time，收盘后名单不得用于该日收盘决策
- PIT_QUALIFIED 条件：C1 A 通过；C2 B 通过；C3 官方主源；C4 研究使用时间不早于 available_time；C5 变更/缺口处理合规；C6 独立评审明确批准
- 未同时满足对应条件时：A 保持采集观察状态；B 不允许作为正式 PIT；C 保持非 PIT 状态
- retrieved_at 统一时区，优先 UTC，ISO-8601
- 每次采集记录机器时钟同步状态；未同步或缺失时，该次时间证据不得用于 B 阶段通过
- retrieved_at 必须是完整响应取得时间，不得用请求开始时间替代
- 数据实际使用时间不得早于 available_time
- 连续运行天数只能作为 A 阶段观察材料之一，不能单独构成 B/C 通过证据，也不能单独构成 PIT 资格证据

未改结论：
- 历史 254 快照仍为 MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
- 10 个交易日缺口未回补
- publish_time 无官方证据时仍为 null
- available_time = retrieved_at 仍只是本地保守可用时间
- Registry 15 文件哈希与 Phase 3B after-state 一致
- index_members 哈希未变

补充后协议哈希：
- FROZEN_SPEC SHA256=5d2482768a480e7d9e3e49f1024cd72e248723e4337afe1b277be956773a17df
- CAPTURE_PROTOCOL_v1.1 SHA256=fd496162a807c23470b950417aaa1676c4d904aa2a7fde0ba4bd16d2ba3efce6
- PROTOCOL_DIFF SHA256=73b301d2a75b06a4ca59c32a540702cb7baddcbd022592b72b61892957517ae7
- PROTOCOL_SUPPLEMENT_DIFF SHA256=881cad3c27cb2cee84651c5d8d7c840a0a47d1912325bead653e34139a81d5f5
- combined SHA256=fb907c8d0dc804f1fcc5817634b77bc7515bffab6bccee732f4e10edebd7547c

限制：
- 修订稿待最终独立评审，尚未正式冻结
- 不是采集执行，也不是 PIT 资格通过
- 连续运行稳定性仍为 NOT_VERIFIED
- 勿重跑已完成的 v1 可行性探测、v1.1 一致性检查、Phase 3A / Phase 3B / 399101 资格审计
