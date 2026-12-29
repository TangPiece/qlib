# P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v5 报告

状态：`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
授权级别：`READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY`
Paper=NO；Live=NO；Forward=UNTOUCHED。

本报告是对 `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v4` 的定点修订。数值门槛仍为规划建议（`PROPOSED`），待独立审查确认。本轮不是六个数据集的资格判定。

## 1. 摘要

- 覆盖六个 P1 数据集：A01、A04、A05、A06、A07、B05。未扩展 P2。
- 研究窗口仍为 32 条。窗口起止、宇宙和研究包未改。文件内容与 Targeted_Revision_v4 保持一致。4 条候选研究继续为 `UNKNOWN`。6 条财报窗口继续为 `BLOCKED_PIT_DATA`。潜在用途窗口仍为 2 条。
- 时间字段由 24 个增至 28 个。新增 `official_public_available_time`、`vendor_first_available_time`、`research_source_available_time` 和 `research_data_source_channel`。
- `available_time` 继续作为 KT 信息可得门控字段，取值必须等于 `research_source_available_time`。
- 当前没有供应商样本，六个数据集的现状均为 `INSUFFICIENT_EVIDENCE`。
- `DATA_SOURCE_QUALIFICATION = NOT_PASSED`；`HISTORICAL_PIT = NOT_PASSED`。
- 采购授权：无。开发授权：无。采集授权：无。

## 2. 本次修订对照

| 编号 | 修订内容 |
|---|---|
| V5-1 | 增加三个独立时间字段：`official_public_available_time` 表示官方原始信息公开时间，`vendor_first_available_time` 表示供应商首次提供该条记录的时间，`research_source_available_time` 表示研究实际使用的数据源首次可用时间。另记录 `research_data_source_channel`，取值为 `OFFICIAL`、`VENDOR` 或 `UNKNOWN`。三者不能互相替代 |
| V5-2 | 按研究实际使用的数据渠道判定历史 PIT。研究使用供应商数据时，必须有供应商首次可得时间证据；仅有官方发布时间不能认定该供应商数据具有历史 PIT 资格。研究直接使用官方原始渠道时，必须明确官方渠道就是实际研究数据来源，并保留原始公告及可获取证据。实际研究来源无法证明时，记 `UNKNOWN` 或 `INSUFFICIENT_EVIDENCE`。有经验证的供应商首次可得时间时，`available_time` 取官方公开时间与供应商首次可得时间中的较晚者 |
| V5-3 | 供应商样本验收按官方渠道与供应商渠道分别执行。官方比对通过只证明与官方原文一致，不证明供应商记录在对应历史 KT 已经可得 |
| V5-4 | G2/G3 使用实际研究数据源可得时间。任意 KT 回放须满足 `available_time ≤ KT`，且 `available_time = research_source_available_time`。B05 的 `weight_available_time` 按同一渠道规则独立确定，不得继承成分可得时间，也不得用官方权重发布时间直接代替供应商权重可得时间 |
| V5-5 | 保留全部研究窗口、覆盖门槛、既有审计结论和数据集状态。不做无关调整 |

官方发布时间仍然是有效证据，但它证明的是官方公开时间，而不是供应商交付时间。日期级映射继续只用于官方公开时间的保守代理：取官方发布日期之后第一个经确认交易日的 `07:00 UTC`；交易日历覆盖不足或日期状态无法确认时记 `UNKNOWN`。日期级映射不自动得到供应商数据的 `available_time`。

## 3. 三个时间与实际研究渠道

当前 P1 研究窗口均为日频研究，as-of 时点取当日 KT。

- 官方公开：`official_public_available_time`。
- 供应商首次可得：`vendor_first_available_time`。
- 实际研究数据源可得：`research_source_available_time`。
- KT 信息门控：`available_time ≤ KT`，且 `available_time = research_source_available_time`。B05 权重单独使用 `weight_available_time ≤ KT`。
- 生效门控：成分、ST 状态或行业归属是否已经切换，按 `effective_session` 判断；`INTRADAY` 另须可追溯的 `effective_timestamp ≤ KT`。
- 两项必须同时满足。只满足生效门控、未满足信息可得门控时，该 KT 不得使用该记录。
- A05、A06 不使用成分生效门控，但必须按各版本自身实际研究数据源的可信可得时间判断。
- 不得用 `retrieved_at` 代替任何历史可得时间。

渠道判定：

- `VENDOR`：必须证明供应商首次可得时间。
- `OFFICIAL`：必须明确官方渠道就是实际研究数据来源，并保留原始公告及可获取证据。
- `UNKNOWN`：不得用于历史 PIT。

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
- v4 的 R1–R4 结论保持不变。本轮不重做 R4 核实，也不调整窗口。

## 5. 本轮未做事项

- 未重新执行四个既有审计包。
- 未重新盘点数据资产，未重新探测 399101。
- 未联系供应商，未询价，未采购。
- 未调用真实 API，未下载，未采集。
- 未修改代码、Registry、DataWarehouse、Qlib、Forward 和 Phase 1 round1。
- 未运行回测或训练。
- 未改变任何研究协议。
- 没有数据集被升级为 QUALIFIED 或 PIT_QUALIFIED。
- 未改写原方案、Targeted_Revision_v1、Targeted_Revision_v2、Targeted_Revision_v3 和 Targeted_Revision_v4 的规划文件。
