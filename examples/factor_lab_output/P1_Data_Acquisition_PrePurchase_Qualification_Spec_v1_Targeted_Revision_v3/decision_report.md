# P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v3 报告

状态：`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
授权级别：`READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY`
Paper=NO；Live=NO；Forward=UNTOUCHED。

本报告是对 `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v2` 的定点修订。数值门槛仍为规划建议（`PROPOSED`），待独立审查确认。本轮不是六个数据集的资格判定。

## 1. 摘要

- 覆盖六个 P1 数据集：A01、A04、A05、A06、A07、B05。未扩展 P2。
- 研究窗口仍为 32 条。仅 1 条 B05 窗口改变需求性质和备注；窗口起止、宇宙和研究包未改。4 条候选研究继续为 `UNKNOWN`。6 条财报窗口继续为 `BLOCKED_PIT_DATA`。潜在用途窗口由 1 条增为 2 条。
- 时间语义矩阵由 18 个字段补为 24 个字段，新增官方原始时间证据链字段。
- 当前没有供应商样本，六个数据集的现状均为 `INSUFFICIENT_EVIDENCE`。
- `DATA_SOURCE_QUALIFICATION = NOT_PASSED`；`HISTORICAL_PIT = NOT_PASSED`。
- 采购授权：无。开发授权：无。采集授权：无。

## 2. 本次修订对照

| 编号 | 修订内容 |
|---|---|
| R01 | 在保留 `effective_timestamp` 的同时，新增 `effective_timestamp_raw`、`effective_timezone_raw`、`timestamp_normalization_method`、`source_document_id`、`source_document_sha256`、`source_revision_id`。标准化时刻必须能回溯到官方原文。`INTRADAY` 仍要求官方原文核验的精确时刻。`UNKNOWN` 不得用于 PIT |
| R02 | 盘中比较继续使用 `effective_timestamp ≤ KT`。原始时区无法确认、精确时刻无法确认、标准化规则缺失或不可复算时，不得生成可用于盘中 PIT 的标准化时刻。更正公告改变生效时间时，必须保留更正前后版本。抓取时间不得当作官方生效时间 |
| R05 | A01 日频区间导出和盘中回放继续按 v2 的 `13:30` / `15:30` 规则执行，但所用 `effective_timestamp` 必须能回溯到官方原始生效时间。缺少原始证据链的盘中事件不能导出日频区间，也不得用于 PIT |
| R08 | 保留 `DeepSeek_CSI1000_LGBM_N20M20_v2` 的 CSI1000 归属、宇宙和窗口。策略冻结规格不使用行业字段，B05 不是该策略当前正式需求。D4 在 v1 冻结规格中列为不计门槛的诊断并预先记为 NA，未发现独立冻结的 D4 诊断研究包。该行需求性质改为 `POTENTIAL_USE_NOT_CURRENT_REQUIREMENT`，不构成当前采购缺口。D4 不可计算不影响策略可运行性 |

## 3. 原始时间证据链

`effective_timestamp` 继续作为与 KT 比较的标准化时刻，但不得单独保存。

- 必须保存官方原文中的原始时间字符串和原始时区。
- 必须记录标准化规则，并能由原始证据复算。
- 必须绑定官方原文标识、原文哈希和公告/更正版本。
- 不能只保存转换后的时间戳。
- 不能把抓取时间当成官方生效时间。
- 更正公告改变生效时间时，必须保留前后版本。
- 无法确认原始时区或精确时刻时，必须标为 `UNKNOWN`，不得用于盘中 PIT。

`BEFORE_OPEN` 和 `AFTER_CLOSE` 继续使用日级时段语义。若原文给出了生效时间字符串，仍保存原始字符串。

本条只规定未来供应商验收字段，不授权新增采集系统。

## 4. 盘中生效规则

当前 P1 研究窗口均为日频研究，as-of 时点取当日 KT。

- 信息门控：`available_time ≤ KT`。
- 盘中生效门控：可追溯的 `effective_timestamp ≤ KT`。两项同时满足，该 KT 才能使用新生效名单、状态或行业归属。
- 日频调入起点：`BEFORE_OPEN` 或 `INTRADAY` 且时刻不晚于当日 KT，取生效日；`AFTER_CLOSE` 或 `INTRADAY` 且时刻晚于当日 KT，取下一交易日。
- 日频调出终点：`BEFORE_OPEN` 或 `INTRADAY` 且时刻不晚于当日 KT，取上一交易日；`AFTER_CLOSE` 或 `INTRADAY` 且时刻晚于当日 KT，取生效日本身。
- 只有生效日期、没有官方核验盘中时刻的 `INTRADAY` 事件，不得用于 PIT。
- 只有转换后时刻、缺少官方原始时间证据的 `INTRADAY` 事件，不得用于 PIT。

A07 的 `state_start` / `state_end` 和 B05 的行业成分区间使用同一套日频导出规则。

## 5. B05 需求性质核实

核实依据：

- 研究包名称和冻结规格均为中证1000 LightGBM 滚动选股。
- 股票池为 PIT 中证1000。
- 样本外主评估窗口为 `2017-01-03` 至 `2026-11-12`，与原窗口起止一致，因此未改窗口日期。
- v1 冻结规格写明不使用任何行业字段；D4 行业暴露列为不计门槛的诊断，并预先记为无 PIT 行业、不可计算。
- v2 报告和 gate 继续记录 D4 为 NA。
- 未发现独立冻结的 D4 诊断研究包或单独研究任务。
- 既有依赖矩阵曾把该诊断归入 `CSI300 历史成分选股研究`。v2 已更正为 CSI1000 归属；本轮进一步区分策略正式需求与附加诊断。

因此该行继续保留，不删除。策略正式需求与 D4 附加诊断分开登记：前者不依赖 B05；后者目前只是潜在用途，不构成当前采购缺口。

## 6. 保持冻结的内容

- 六个数据集范围不变。
- `SAMPLE_PASS ≠ PIT_QUALIFIED`。
- `ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION ≠ PURCHASE_AUTHORIZED`。
- A05 与 A06 继续独立验收。A05、A06 验收行未改。
- 日期级 `available_time` 映射、时间证据等级、`N_SELECTED` 分母、不可恢复财报区间、ST 潜在用途、399101 阻塞边界、UNKNOWN 窗口均保持既有定义。
- 行业权重 0.5 个百分点门槛继续为 `PROPOSED`。
- 判定单位仍为数据集 × 研究项目 × 供应商。B05 行业成分与行业权重可分别判定。
- 其余 31 条研究窗口未改。

## 7. 本轮未做事项

- 未重新执行四个既有审计包。
- 未重新盘点数据资产，未重新探测 399101。
- 未联系供应商，未询价，未采购。
- 未调用真实 API，未下载，未采集。
- 未修改代码、Registry、DataWarehouse、Qlib、Forward 和 Phase 1 round1。
- 未运行回测或训练。
- 未改变任何研究协议。
- 没有数据集被升级为 QUALIFIED 或 PIT_QUALIFIED。
- 未改写原方案、Targeted_Revision_v1 和 Targeted_Revision_v2 的七份规划文件。
