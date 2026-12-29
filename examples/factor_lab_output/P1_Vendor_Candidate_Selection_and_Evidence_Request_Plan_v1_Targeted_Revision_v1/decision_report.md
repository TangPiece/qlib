# P1_Vendor_Candidate_Selection_and_Evidence_Request_Plan_v1_Targeted_Revision_v1 报告

状态：`TARGETED_REVISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`
授权级别：`READ_ONLY_VENDOR_CANDIDATE_AND_EVIDENCE_REQUEST_PLANNING_ONLY`
Paper=NO；Live=NO；Forward=UNTOUCHED。

本报告是对 `P1_Vendor_Candidate_Selection_and_Evidence_Request_Plan_v1` 的定点修订。候选范围、询证对象数量和询证条目数量保持不变。本轮不联系供应商，不获取样本，不改变数据资格。

## 1. 摘要

- 覆盖 A01、A04、A05、A06、A07、B05。未扩展 P2。
- 询证对象仍为 7 个。B05 行业成分和行业权重继续分开登记。
- 候选来源仍为 32 条。未搜索新的外部供应商名单。
- 询证条目仍为 91 条，状态全部为 `PLANNED_NOT_SENT`。
- 研究窗口继续沿用 v6 的 32 条，本包未改写窗口文件。
- 六个数据集现状仍全部为 `INSUFFICIENT_EVIDENCE`。
- `DATA_SOURCE_QUALIFICATION = NOT_PASSED`；`HISTORICAL_PIT = NOT_PASSED`。
- 采购授权：无。开发授权：无。采集授权：无。联系供应商：无。

## 2. 本次修订对照

| 编号 | 修订内容 |
|---|---|
| VCP-02-01 | 修正 A04_C04。媒体转载仍为 `THIRD_PARTY_CLUE_ONLY`，不得单独作为资格证据。中证 2026-12-11 收市后生效已有官方公告原文和附件核验，不再写成主要来自媒体转载 |
| VCP-03-01 | 将 `independent_of` 重命名为 `independently_evaluated_with`，并分开记录 `depends_on` 与 `acceptance_gate`。独立验收不代表没有数据依赖；一个对象通过不代表关联对象自动通过 |
| VCP-04-01 | 日期级证据只允许用于供应商首次可得时间。`INTRADAY` 的 `effective_timestamp` 不允许用日期级证据替代官方精确时刻 |
| VCP-04-02 | B05 每条权重记录必须独立保存渠道、三个来源时间、`weight_available_time`、证据等级、`evidence_id` 和 `evidence_sha256`，且 `weight_available_time = research_source_available_time` |

## 3. 候选范围

候选集合与原规划包相同。A04 媒体转载仍只作基线外的第三方线索。本地无事件表、月度快照、Qlib 区间、当前 ST 截面、简称变更、推断式行业区间、指数成分权重表和行业指数日线，仍不能单独作为对应 PIT 合格证据。

官方页面可读只证明渠道存在。本地已购表可以对照，不能证明历史 PIT。商业产品未联系，不得假设其具备版本链或首次可得证据。

## 4. 询证材料

91 条询证条目未重生成，只补充时间精度适用范围，并细化 B05 权重记录级字段。每个询证对象仍要求字段字典、历史覆盖证明、版本机制说明、同期首次可得证据、日期级原始证据字段、更新延迟说明、官方原文可核对性，以及许可、历史授权、续期费用和本地存储限制。

缺少字段字典或版本机制说明时，未来验收直接记 `INSUFFICIENT_EVIDENCE`。

## 5. 保持冻结的内容

- v6 验收规则、时间语义和采购判定规则不改写。
- 研究窗口 32 条不改写。4 条候选研究继续 `UNKNOWN`。6 条财报窗口继续 `BLOCKED_PIT_DATA`。2 条潜在用途不构成当前采购需求。
- CSI1000 D4 继续不进入当前 B05 分母。
- 数值门槛继续为 `PROPOSED`。
- `SAMPLE_PASS ≠ PIT_QUALIFIED`。
- `ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION ≠ PURCHASE_AUTHORIZED`。
- `time_evidence_class` 粒度、交易日历边界测试和门槛冻结，留待样本验收前处理。

## 6. 本轮未做事项

- 未联系供应商，未询价，未发送询证函。
- 未获取样本，未调用真实 API，未下载，未采集。
- 未重新执行既有审计，未重新盘点，未探测 399101。
- 未重新生成候选清单，未重写研究窗口。
- 未修改代码、Registry、DataWarehouse、Qlib、Forward 和 Phase 1 round1。
- 未改写原规划包、原方案和 Targeted_Revision_v1 至 v6。
- 未运行回测或训练。
- 没有数据集被升级为 QUALIFIED 或 PIT_QUALIFIED。
- 未选定采购对象。
