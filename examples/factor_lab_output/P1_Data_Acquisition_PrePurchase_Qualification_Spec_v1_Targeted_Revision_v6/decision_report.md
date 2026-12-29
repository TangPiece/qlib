# P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v6 报告

状态：`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
授权级别：`READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY`
Paper=NO；Live=NO；Forward=UNTOUCHED。

本报告是对 `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v5` 的定点修订。数值门槛仍为规划建议（`PROPOSED`），待独立审查确认。本轮不是六个数据集的资格判定。执行授权同时明确：供应商首次可得时间允许停留在日期级，不要求精确到时刻。

## 1. 摘要

- 覆盖六个 P1 数据集：A01、A04、A05、A06、A07、B05。未扩展 P2。
- 研究窗口仍为 32 条。窗口起止、宇宙和研究包未改。文件内容与 Targeted_Revision_v5 保持一致。4 条候选研究继续为 `UNKNOWN`。6 条财报窗口继续为 `BLOCKED_PIT_DATA`。潜在用途窗口仍为 2 条。
- 时间字段由 28 个增至 33 个。新增 `vendor_first_available_raw`、`vendor_date_semantics`、`vendor_timezone_basis`、`vendor_evidence_id` 和 `vendor_evidence_sha256`。
- `available_time` 继续作为 KT 信息可得门控字段，取值必须等于 `research_source_available_time`。
- 供应商日期级首次可得时间可以用于日频历史 PIT 判定，不要求小时或分钟。该日期不得解释为当日零点或当日 KT。
- B05 每条权重记录必须独立保存自身渠道、三个来源时间字段、`weight_available_time`、证据等级和证据标识及哈希。
- 当前没有供应商样本，六个数据集的现状均为 `INSUFFICIENT_EVIDENCE`。
- `DATA_SOURCE_QUALIFICATION = NOT_PASSED`；`HISTORICAL_PIT = NOT_PASSED`。
- 采购授权：无。开发授权：无。采集授权：无。

## 2. 本次修订对照

| 编号 | 修订内容 |
|---|---|
| V6-1 | 补齐供应商日期级首次可得时间证据及保守映射。供应商只提供日期时，必须有供应商自身的同期证据，并保存原始日期字符串、日期语义、时区或时区确认依据、同期证据标识及哈希。不要求精确到小时或分钟。只有日期且没有时刻时，不得解释为当日零点或当日 KT。只有在日期语义、时区和目标市场交易日历均可确认时，才允许映射为该日期之后第一个经确认交易日的 `07:00 UTC`。任一条件无法确认时记 `UNKNOWN`。供应商时间与官方公开时间必须分别保留；供应商日期映射不能由官方发布日期映射结果直接复制产生。不得因缺少时刻而一律丢弃日期级供应商证据 |
| V6-2 | 明确 B05 权重必须在记录级独立保存 `research_data_source_channel`、`official_public_available_time`、`vendor_first_available_time`、`research_source_available_time`、`weight_available_time`、`time_evidence_class` 以及证据标识及哈希。`weight_available_time` 必须等于该权重记录自身的 `research_source_available_time`。成分与权重即使属于同一指数、同一交易日，也不能默认共用渠道或时间证据。行业成分来自官方、行业权重来自供应商时，必须允许成分为 `OFFICIAL`、权重为 `VENDOR` |
| V6-3 | 同步本报告和 Gate 状态、修订摘要。研究窗口、覆盖门槛、既有审计结论和数据集状态保持不变 |

官方发布时间仍然是有效证据，但它证明的是官方公开时间，而不是供应商交付时间。官方日期级映射继续只用于官方公开时间的保守代理：取官方发布日期之后第一个经确认交易日的 `07:00 UTC`。供应商日期级映射使用同一保守时点，但输入必须是供应商自身的首次可得日期，不能复制官方映射结果。交易日历覆盖不足或日期状态无法确认时记 `UNKNOWN`。

## 3. 三个时间、供应商日期级证据与实际研究渠道

当前 P1 研究窗口均为日频研究，as-of 时点取当日 KT。

- 官方公开：`official_public_available_time`。
- 供应商首次可得：`vendor_first_available_time`。允许日期级证据；不要求精确到时刻。
- 实际研究数据源可得：`research_source_available_time`。
- KT 信息门控：`available_time ≤ KT`，且 `available_time = research_source_available_time`。B05 权重单独使用 `weight_available_time ≤ KT`，且按该条权重记录自身渠道判定。
- 生效门控：成分、ST 状态或行业归属是否已经切换，按 `effective_session` 判断；`INTRADAY` 另须可追溯的 `effective_timestamp ≤ KT`。盘中生效时刻的精度要求不扩展为供应商首次可得时间必须精确到时刻。
- 两项必须同时满足。只满足生效门控、未满足信息可得门控时，该 KT 不得使用该记录。
- A05、A06 不使用成分生效门控，但必须按各版本自身实际研究数据源的可信可得时间判断。
- 不得用 `retrieved_at` 代替任何历史可得时间。

渠道判定：

- `VENDOR`：必须证明供应商首次可得时间。日期级同期证据可以接受，不要求时刻。
- `OFFICIAL`：必须明确官方渠道就是实际研究数据来源，并保留原始公告及可获取证据。
- `UNKNOWN`：不得用于历史 PIT。

日期级供应商证据完整时，证据等级为 `VENDOR_DATE_ONLY_CONSERVATIVE`。供应商同期证据含可核验时刻时，证据等级仍为 `VENDOR_FIRST_AVAILABLE_VERIFIED`。

## 4. 保持冻结的内容

- 六个数据集范围不变。
- `SAMPLE_PASS ≠ PIT_QUALIFIED`。
- `ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION ≠ PURCHASE_AUTHORIZED`。
- A05 与 A06 继续独立验收。
- 32 条研究窗口起止不变。4 条 `UNKNOWN`、6 条 `BLOCKED_PIT_DATA`、2 条潜在用途保持既有分类。
- 当前 B05 正式验收分母仍只包含已确认正式研究需求。CSI1000 D4 仍不进入当前覆盖率、采购缺口、供应商验收和采购价值判断。
- EP 行业归因最低覆盖起点仍为 `2017-01-03`。
- 盘中原始时间证据链、`13:30` / `15:30` 回放规则、`N_SELECTED` 分母、不可恢复财报区间、ST 潜在用途、399101 阻塞边界均保持既有定义。
- 行业权重 0.5 个百分点门槛继续为 `PROPOSED`。
- 判定单位仍为数据集 × 研究项目 × 供应商。B05 行业成分与行业权重可分别判定。
- v4 的 R1–R4 结论和 v5 的三个时间字段分离结论保持不变。本轮不重做既有审计，也不调整窗口。

## 5. 本轮未做事项

- 未重新执行四个既有审计包。
- 未重新盘点数据资产，未重新探测 399101。
- 未联系供应商，未询价，未采购。
- 未调用真实 API，未下载，未采集。
- 未修改代码、Registry、DataWarehouse、Qlib、Forward 和 Phase 1 round1。
- 未运行回测或训练。
- 未改变任何研究协议。
- 没有数据集被升级为 QUALIFIED 或 PIT_QUALIFIED。
- 未改写原方案、Targeted_Revision_v1、Targeted_Revision_v2、Targeted_Revision_v3、Targeted_Revision_v4 和 Targeted_Revision_v5 的规划文件。
