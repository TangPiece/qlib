# P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v4 报告

状态：`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
授权级别：`READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY`
Paper=NO；Live=NO；Forward=UNTOUCHED。

本报告是对 `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v3` 的定点修订。数值门槛仍为规划建议（`PROPOSED`），待独立审查确认。本轮不是六个数据集的资格判定。

## 1. 摘要

- 覆盖六个 P1 数据集：A01、A04、A05、A06、A07、B05。未扩展 P2。
- 研究窗口仍为 32 条。窗口起止、宇宙和研究包未改。4 条候选研究继续为 `UNKNOWN`。6 条财报窗口继续为 `BLOCKED_PIT_DATA`。潜在用途窗口仍为 2 条。
- 时间字段仍为 24 个。本轮只澄清可得时间、日期级映射和修订版本语义，不新增字段。
- 当前没有供应商样本，六个数据集的现状均为 `INSUFFICIENT_EVIDENCE`。
- `DATA_SOURCE_QUALIFICATION = NOT_PASSED`；`HISTORICAL_PIT = NOT_PASSED`。
- 采购授权：无。开发授权：无。采集授权：无。

## 2. 本次修订对照

| 编号 | 修订内容 |
|---|---|
| R1 | 当前 B05 正式验收分母只包含已确认正式研究需求：CSI300 日频研究为证券-交易日，Earnings_Quality 行业切面为行业-年度切面。CSI1000 D4 不进入当前覆盖率、采购缺口、供应商验收和采购价值判断。只有未来独立冻结 D4 研究协议后，才启用 CSI1000 证券-交易日分母。D4 不可计算不影响 CSI1000 策略可运行性 |
| R2 | A01、A04、A07 及 B05 成分补齐 `available_time ≤ KT`。A05 使用首发版本自身的可信可得时间。A06 使用每个修订版本自身的可信可得时间，不得用 `revision_time` 代替。B05 权重独立满足 `weight_available_time ≤ KT`，不得继承成分可得时间。信息可得与实际生效必须同时满足。不得用 `retrieved_at` 代替历史可得时间 |
| R3 | 只有官方发布时间、没有供应商首次可得证据时，官方发布时间只作为可得时间的保守依据。有经验证的供应商首次可得时间时，须同时保留官方发布时间和供应商首次可得时间。日期级映射必须使用经确认的目标市场交易日历；日历覆盖不足或日期状态无法确认时记 `UNKNOWN`，不得自行推算。即使 `revision_time` 与 `publish_time` 相同，也不能仅凭 `revision_time` 推断修订版本在历史 KT 已经可得 |
| R4 | 只读核实 `EP_Value_Industry_Cycle_Attribution_v1`。研究脚本自 `2017-01-03` 加载 PIT 成分和行业面板；252 日滚动使用 `min_periods=252` 并丢弃不足窗口；已发布滚动年末从 2018 起。该研究允许前期滚动统计为空，因此最低覆盖起点保持 `2017-01-03`，不前移。行业动量行的“窗口起点前 252 个交易日”规则不适用于本行 |

## 3. KT 双门控

当前 P1 研究窗口均为日频研究，as-of 时点取当日 KT。

- 信息门控：`available_time ≤ KT`。B05 权重单独使用 `weight_available_time ≤ KT`。
- 生效门控：成分、ST 状态或行业归属是否已经切换，按 `effective_session` 判断；`INTRADAY` 另须可追溯的 `effective_timestamp ≤ KT`。
- 两项必须同时满足。只满足生效门控、未满足信息可得门控时，该 KT 不得使用该记录。
- A05、A06 不使用成分生效门控，但必须按各版本自身的可信可得时间判断。

## 4. 日期级映射与官方发布时间

- 日期级映射取官方发布日期之后第一个经确认交易日的 `07:00 UTC`。
- 交易日历必须是经确认的目标市场交易日历。
- 日历覆盖不足、节假日或交易日状态无法确认时，映射结果为 `UNKNOWN`。
- 官方发布时间不等于研究系统当时已经取得数据。
- `weight_available_time` 独立确定，不继承成分可得时间。

## 5. EP 行业归因 252 日回看核实

核实依据：

- 研究窗口起点为 `2017-01-03`，与协议 IS 起点一致。
- 脚本从该日起加载 PIT 成分掩码，并在该掩码上构建行业面板，没有把行业面板前推到窗口起点之前 252 个交易日。
- 价格加载虽有预热，但行业中性计算使用的是窗口内行业面板。
- 252 日滚动均值要求完整 252 个观测；不足时该滚动点被丢弃。
- 已发布 gate 中，行业中性 IC 的滚动年末从 2018 起算，2017 年没有完整滚动年末。
- 对照行 `Sector_Momentum_QC_v1 / Sector_Momentum_Conditional_v1` 明确要求窗口起点前 252 个交易日的行业归属，因为合成行业收益需要回看期内行业归属。EP 行业归因没有这项冻结要求。

因此本行窗口日期保持不变。本轮没有为提高供应商覆盖率调整窗口。

## 6. 保持冻结的内容

- 六个数据集范围不变。
- `SAMPLE_PASS ≠ PIT_QUALIFIED`。
- `ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION ≠ PURCHASE_AUTHORIZED`。
- A05 与 A06 继续独立验收。
- 32 条研究窗口起止不变。4 条 `UNKNOWN`、6 条 `BLOCKED_PIT_DATA`、2 条潜在用途保持既有分类。
- 盘中原始时间证据链、`13:30` / `15:30` 回放规则、`N_SELECTED` 分母、不可恢复财报区间、ST 潜在用途、399101 阻塞边界均保持既有定义。
- 行业权重 0.5 个百分点门槛继续为 `PROPOSED`。
- 判定单位仍为数据集 × 研究项目 × 供应商。B05 行业成分与行业权重可分别判定。

## 7. 本轮未做事项

- 未重新执行四个既有审计包。
- 未重新盘点数据资产，未重新探测 399101。
- 未联系供应商，未询价，未采购。
- 未调用真实 API，未下载，未采集。
- 未修改代码、Registry、DataWarehouse、Qlib、Forward 和 Phase 1 round1。
- 未运行回测或训练。
- 未改变任何研究协议。
- 没有数据集被升级为 QUALIFIED 或 PIT_QUALIFIED。
- 未改写原方案、Targeted_Revision_v1、Targeted_Revision_v2 和 Targeted_Revision_v3 的七份规划文件。
