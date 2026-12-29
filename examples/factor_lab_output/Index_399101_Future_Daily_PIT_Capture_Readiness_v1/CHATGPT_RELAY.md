【Cursor 执行完成回传】Index_399101_Future_Daily_PIT_Capture_Readiness_v1

Gate：
- status: READINESS_PROTOCOL_DRAFTED_PENDING_REVIEW
- overall: PASS_WITH_LIMITATIONS
- R-G01 至 R-G07: PASS
- chatgpt_review: PENDING
- 日频 PIT: FAIL
- 历史口径: MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
- 采集器: 未启动
- Registry: 未改
- 数据文件: 未改
- Phase 4: NOT_AUTHORIZED
- Paper=NO，Live=NO，Forward=UNTOUCHED（90 文件）

冻结规格摘要：
- 本包只读编制 399101 未来日频 PIT 可行性与实施协议，不构成采集执行授权
- 历史 254 个快照仅允许按 asof_date 做月度历史结构观察
- 不得将 asof 扩展到其他交易日，不得补造 publish_time / available_time
- 既有研究包及其月度 last-asof 使用方式保持不变
- 2026-12-14 至 2026-12-25 共 10 个交易日缺口永久保留

关键数字：
- 历史 asof 254 个，2005-12-30 至 2026-12-11；末日 956 只；2026-11-30 为 957 只
- 购买仓字段仍仅为 asof_date / index_code / code
- 国证 detail 默认只返回 20 条；page=1&rows=1000 返回 956 条，dateStr=2026-12-25
- 该 956 只与购买仓 2026-12-11 名单、当前截面 956 只完全一致
- 国证 detail 带历史 date 参数仍返回同一份 2026-12-25 截面，不能取历史日
- 国证 detail 无 publish_time / available_time；weight 仅 10 只有数值，946 只为 --
- 国证 download-history 无日期参数：2026-11-30 / 957，与购买仓同日名单一致
- 国证 download-history 带 date 或 start/end：仍为 2026-11-30 / 957，忽略请求日
- download-history 相对当前 detail 多 002717；该股在购买仓最后出现于 2026-11-30，2026-12-11 已不在
- 国证调样下载当前返回“样本历史调样文件不存在”
- 新浪最新成分为 24 页且非官方；新浪历史页当前仅 1 条
- 当前截面接口 timestamp 是 2026-12-27T11:57:10.778Z 拉取时刻，不是官方公布时间
- HTTP Date / Cache-Control 不能当作 publish_time
- Registry 15 文件哈希与 Phase 3B after-state 一致；index_members 哈希未变

可行性事实：
- 若后续单独授权，国证 detail 全量接口可作为从正式启动日起逐日抓取当前名单的候选主源，且必须核验 dateStr 等于目标交易日
- 该能力不能回补历史，也不能回补 10 个缺口交易日
- download-history 目前滞后且忽略请求日，不能当历史 PIT，也不能当当前日频主源
- 已探测源均无可靠官方 publish_time / available_time；连续落盘本身不等于 PIT PASS
- 协议已写明：每交易日独立采集、失败留缺口、禁止前值填充、禁止当前名单回填、历史与未来数据隔离、Registry 分登记、原始响应 SHA256、重复不覆盖

限制：
- 本包是协议与可行性草案，不是采集执行，也不是 PIT 资格通过
- 未做连续多日运行观察
- 未验证官方接口长期稳定性
- 勿重跑已完成的 Phase 3A / Phase 3B / 399101 资格审计
