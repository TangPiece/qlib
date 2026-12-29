# P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v1 报告

状态：`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
授权级别：`READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY`
Paper=NO；Live=NO；Forward=UNTOUCHED。

本报告是对 `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1` 的定点修订。数值门槛仍为规划建议（`PROPOSED`），待独立审查确认。本轮不是六个数据集的资格判定。

## 1. 摘要

- 覆盖六个 P1 数据集：A01、A04、A05、A06、A07、B05。未扩展 P2。
- 研究窗口仍为 32 条。原窗口起止、回看和最低覆盖未被改写。4 条候选研究继续为 `UNKNOWN`。
- 时间语义矩阵由 7 个字段补齐到 17 个字段，覆盖验收标准使用的全部时间字段。
- 当前没有供应商样本，六个数据集的现状均为 `INSUFFICIENT_EVIDENCE`。
- `DATA_SOURCE_QUALIFICATION = NOT_PASSED`；`HISTORICAL_PIT = NOT_PASSED`。
- 采购授权：无。开发授权：无。采集授权：无。

## 2. 各数据集验收要点

| 数据集 | 核心验收条件 | 主要风险 |
|---|---|---|
| A01 指数历史成分 | 全部定期调整逐次核对官方生效日和名单；`A01_EVENT_LINKAGE` 为 PASS | 供应商只提供月末快照或推断区间 |
| A04 指数调整公告 | 原文和附件齐全；公布时间、生效时间和 `effective_session` 一致；反向抽查无遗漏 | 早期公告缺失；缺少日内时刻 |
| A05 财报首次披露版本 | 首发科目值、首次披露时间、首次可得时间分别通过；数值、披露时间和首发版本覆盖分别统计 | 首发值被修订值覆盖；早期披露时间不可恢复 |
| A06 财报更正、修订及版本链 | 版本链从 A05 首发版本开始且无断裂；官方修订事件召回率按 `N_SELECTED` 计算 | 混入供应商更新时间；修订前值缺失 |
| A07 历史 ST 状态 | 公告日、实施日、撤销生效日分别核对；包含已退市证券 | 由简称推断；早期事件缺失 |
| B05 行业历史成分及权重 | 成分生效、分类公布、权重日期和权重可得时间分开验收；成分与权重可有不同结论 | 新版分类回填；用 `weight_date` 代替可得时间 |

## 3. 研究窗口

窗口定义保持原方案：

- 协议主窗口为 2017-01-03 至数据末日。
- EPDELTA 长窗对照自 2006-03-14 开始，财务记录需自 2004-01-01 起可得。
- Earnings_Quality 覆盖评估窗口为 2007-01-01 至 2025-12-31，并需要起点前 12 个日历季。
- 白马腿自 2021-10-15 开始。
- 现有 ST 过滤需求涉及 2010、2014 和 2021 年起点。`Stock_CS_Direction_T6_v1` 自 2005 年起的全市场评分只是潜在用途，因为当前 ST 过滤为 OFF。
- 行业动量需要 2017-01-03 前 252 个交易日的行业归属。

候选研究没有冻结窗口，记为 `UNKNOWN`，不得为验收补造。

触及 2007 至 2009 年公告时间不可恢复区间的 6 条财报窗口标为 `BLOCKED_PIT_DATA`：

- A05：EPDELTA 2006 长窗、EPDELTA 2007-2016 对照、Earnings_Quality、Zhipu CSI800。
- A06：EPDELTA 2006 长窗、Earnings_Quality。

这些窗口同时记录 `HISTORICAL_VALUE_COVERAGE`、`HISTORICAL_DISCLOSURE_TIME_COVERAGE`、`HISTORICAL_FIRST_VERSION_COVERAGE` 和 `PIT_USABILITY`。报告期数值存在，不等于历史披露时间可以恢复。采购规划不改变既有 `NOT_RECOVERABLE` 结论。本方案没有修改任何已冻结研究协议。

## 4. 时间语义

`available_time` 是成分、公告、财报和 ST 状态的 as-of 门控字段。行业权重使用 `weight_available_time`，不得用 `weight_date` 代替。

每条记录标注 `time_evidence_class`：

- `OFFICIAL_TIMESTAMP_VERIFIED`
- `OFFICIAL_DATE_ONLY_CONSERVATIVE`
- `VENDOR_FIRST_AVAILABLE_VERIFIED`
- `RETRIEVAL_TIME_ONLY`
- `UNKNOWN`

`RETRIEVAL_TIME_ONLY` 不得用于证明历史 PIT。官方只提供日期时，映射到发布日之后第一个交易日的 KT（交易日 07:00 UTC）。交易日当日仅有日期的公告，不能在当日 KT 视为可用。该映射是保守代理，不是历史真实取得时刻的还原。

`revision_time` 只表示修订版本对外发布的时间，不再同时表示修订发生、公告作出和公开发布。

样本一致率和召回率以 `N_SELECTED` 为分母。不可验证样本保留在分母中。10% 是证据充分性门槛，不是错误容忍度。100 条中 90 条一致、10 条不可验证，不能判定通过。

## 5. 专项边界

- A01：Qlib instruments 区间存在不构成历史成分 PIT 证据。A01 依赖 A04 事件回放。
- A04：单次公告描述、快照差异描述和完整历史事件研究分开。`effective_session` 允许值为 `BEFORE_OPEN`、`INTRADAY`、`AFTER_CLOSE`、`UNKNOWN`。
- A05 与 A06：分别验收。
- A07：公告、实施、撤销和可得时间分开。取得 ST 数据不能解除 399101 研究的阻塞。
- B05：CSI300 推断式行业区间不构成全市场历史分类 PIT 证据。日频研究的 99% 覆盖率分母为证券-交易日；Earnings_Quality 行业切面沿用行业-年度切面。
- `ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION` 只允许进入商业评估，不允许真实 API 测试、下载或试用数据，除非另行授权。

## 6. 主要风险

- 2007 至 2009 年财报公告时间的既有结论为 `NOT_RECOVERABLE`，相关长窗财报研究保持 `BLOCKED_PIT_DATA`。
- 100% 一致率且不可验证样本必须为 0，门槛较严，可能使多数供应商停留在 `INSUFFICIENT_EVIDENCE`。
- 官方原文在早期年份可能无法取得。
- 费用、许可和预算均为 `UNKNOWN`。

## 7. 本轮未做事项

- 未重新执行四个既有审计包。
- 未重新盘点数据资产，未重新探测 399101。
- 未联系供应商，未询价，未采购。
- 未调用真实 API，未下载，未采集。
- 未修改代码、Registry、DataWarehouse、Qlib、Forward 和 Phase 1 round1。
- 未运行回测或训练。
- 未改变任何研究协议。
- 没有数据集被升级为 QUALIFIED 或 PIT_QUALIFIED。

## 8. 本次修订对照

| 编号 | 修订内容 |
|---|---|
| R01 | 补齐时间字段定义，重新界定 `revision_time`，并区分 B05 的生效、公布、权重日期和权重可得时间 |
| R02 | 增加时间证据等级、日期级映射情形，以及与 07:00 UTC KT 的比较规则 |
| R03 | 明确 `N_SELECTED` 等统计分母；不可验证样本保留在分母中 |
| R04 | 财报窗口拆分三类覆盖并标注 `PIT_USABILITY`；不可恢复区间保持 `BLOCKED_PIT_DATA` |
| R05 | 增加 `A01_EVENT_LINKAGE`，并把 A04 事件回放写入 A01 验收 |
| R06 | 全市场评分的 ST 需求标为潜在用途 |
| R07 | 说明 A07 不能解除 399101 阻塞 |
| R08 | 明确行业归属覆盖率分母，并保留 Earnings_Quality 的行业-年度切面口径 |
| R09 | 明确行业权重比对的基准、分类体系、权重日期和官方披露精度 |
| R10 | 明确商业评估不包含 API 测试、下载或试用 |
| R11 | 保留 4 条 `UNKNOWN` 窗口 |
