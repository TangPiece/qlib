# P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v2 报告

状态：`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
授权级别：`READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY`
Paper=NO；Live=NO；Forward=UNTOUCHED。

本报告是对 `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v1` 的定点修订。数值门槛仍为规划建议（`PROPOSED`），待独立审查确认。本轮不是六个数据集的资格判定。

## 1. 摘要

- 覆盖六个 P1 数据集：A01、A04、A05、A06、A07、B05。未扩展 P2。
- 研究窗口仍为 32 条。除 1 条 B05 元数据外，其余窗口起止、回看、最低覆盖和项目名称均未改写。4 条候选研究继续为 `UNKNOWN`。6 条财报窗口继续为 `BLOCKED_PIT_DATA`。
- 时间语义矩阵由 17 个字段补为 18 个字段，新增 `effective_timestamp`。
- 当前没有供应商样本，六个数据集的现状均为 `INSUFFICIENT_EVIDENCE`。
- `DATA_SOURCE_QUALIFICATION = NOT_PASSED`；`HISTORICAL_PIT = NOT_PASSED`。
- 采购授权：无。开发授权：无。采集授权：无。

## 2. 本次修订对照

| 编号 | 修订内容 |
|---|---|
| R01 | 新增 `effective_timestamp`，要求同时保存日期、时刻和时区。`INTRADAY` 必须有官方原文核验的精确时刻。`BEFORE_OPEN` 和 `AFTER_CLOSE` 继续使用日级时段语义。`UNKNOWN` 不得用于 PIT |
| R02 | 盘中事件必须用 `effective_timestamp` 与 KT 比较。当前日频研究 KT 为交易日 `15:00 Asia/Shanghai`（`07:00 UTC`）。`13:30` 与 `15:30` 不得视为同一生效情形。信息可得门控与生效门控分开判定 |
| R05 | A01 日频 `membership_start` / `membership_end` 必须能按盘中时刻与当日 KT 的比较结果导出。`13:30` 调入在当日 KT 已生效；`15:30` 调入不得用于当日 KT。盘中研究不得只使用日频区间字段 |
| R08 | 核实 `DeepSeek_CSI1000_LGBM_N20M20_v2` 为中证1000 LightGBM 选股，宇宙 CSI1000，样本外主评估 `2017-01-03` 至 `2026-11-12`。该包规格不使用行业字段，D4 行业暴露因无 PIT 行业字段记为不可计算。研究项目由误标的 `CSI300 历史成分选股研究` 更正为 `CSI1000 历史成分选股研究`。窗口起止未改。日频覆盖率分母按 CSI1000 证券-交易日 |

## 3. 盘中生效规则

当前 P1 研究窗口均为日频研究，as-of 时点取当日 KT。

- 信息门控：`available_time ≤ KT`。
- 盘中生效门控：`effective_timestamp ≤ KT`。两项同时满足，该 KT 才能使用新生效名单、状态或行业归属。
- 日频调入起点：`BEFORE_OPEN` 或 `INTRADAY` 且时刻不晚于当日 KT，取生效日；`AFTER_CLOSE` 或 `INTRADAY` 且时刻晚于当日 KT，取下一交易日。
- 日频调出终点：`BEFORE_OPEN` 或 `INTRADAY` 且时刻不晚于当日 KT，取上一交易日；`AFTER_CLOSE` 或 `INTRADAY` 且时刻晚于当日 KT，取生效日本身。
- 只有生效日期、没有官方核验盘中时刻的 `INTRADAY` 事件，不得用于 PIT。

A07 的 `state_start` / `state_end` 和 B05 的行业成分区间使用同一套日频导出规则，避免同一缺口留在 ST 和行业数据上。

## 4. B05 元数据核实

核实依据：

- 研究包名称和冻结规格均为中证1000 LightGBM 滚动选股。
- 股票池为 PIT 中证1000，成分表起点 `2014-10-31`。
- 样本外主评估窗口为 `2017-01-03` 至 `2026-11-12`，与原窗口起止一致，因此未改窗口日期。
- 冻结规格写明不使用任何行业字段；执行结果中 D4 行业暴露为不可计算。
- 原窗口行把研究项目写成 `CSI300 历史成分选股研究`，与研究包和宇宙不一致。该误标来自既有依赖矩阵把 CSI1000 行业暴露诊断归入 CSI300 项目名称，不是该包实际用途。

更正后，该行只改变研究项目名称和备注，不改变窗口起止，也不把该需求解释为 CSI300 研究缺口。

## 5. 保持冻结的内容

- 六个数据集范围不变。
- `SAMPLE_PASS ≠ PIT_QUALIFIED`。
- `ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION ≠ PURCHASE_AUTHORIZED`。
- A05 与 A06 继续独立验收。
- 日期级 `available_time` 映射、时间证据等级、`N_SELECTED` 分母、不可恢复财报区间、ST 潜在用途、399101 阻塞边界、UNKNOWN 窗口均保持 v1 定义。
- 行业权重 0.5 个百分点门槛继续为 `PROPOSED`。
- 判定单位仍为数据集 × 研究项目 × 供应商。B05 行业成分与行业权重可分别判定。

## 6. 本轮未做事项

- 未重新执行四个既有审计包。
- 未重新盘点数据资产，未重新探测 399101。
- 未联系供应商，未询价，未采购。
- 未调用真实 API，未下载，未采集。
- 未修改代码、Registry、DataWarehouse、Qlib、Forward 和 Phase 1 round1。
- 未运行回测或训练。
- 未改变任何研究协议。
- 没有数据集被升级为 QUALIFIED 或 PIT_QUALIFIED。
- 未改写原方案和 Targeted_Revision_v1 的七份规划文件。
