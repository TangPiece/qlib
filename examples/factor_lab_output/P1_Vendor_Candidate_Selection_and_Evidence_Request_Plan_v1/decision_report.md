# P1_Vendor_Candidate_Selection_and_Evidence_Request_Plan_v1 报告

状态：`PLANNING_COMPLETED_PENDING_INDEPENDENT_REVIEW`
授权级别：`READ_ONLY_VENDOR_CANDIDATE_AND_EVIDENCE_REQUEST_PLANNING_ONLY`
Paper=NO；Live=NO；Forward=UNTOUCHED。

本报告只做只读规划。它圈定六个 P1 数据集的候选来源和未来询证材料，不联系供应商，不获取样本，不改变数据资格。

## 1. 摘要

- 覆盖 A01、A04、A05、A06、A07、B05。未扩展 P2。
- 询证对象 7 个：六个数据集中，B05 拆成行业成分和行业权重。
- 候选来源 32 条，全部来自既有审计登记或本地已购资产。本轮未搜索新的外部供应商名单。
- 询证条目 91 条，状态全部为 `PLANNED_NOT_SENT`。
- 供应商首次可得时间允许停留在日期级，不要求精确到小时或分钟。
- 研究窗口继续沿用 v6 的 32 条，本包未改写窗口文件。
- 六个数据集现状仍全部为 `INSUFFICIENT_EVIDENCE`。
- `DATA_SOURCE_QUALIFICATION = NOT_PASSED`；`HISTORICAL_PIT = NOT_PASSED`。
- 采购授权：无。开发授权：无。采集授权：无。联系供应商：无。

## 2. 候选范围

| 数据集 | 保留询证的官方/商业候选 | 只作基线或不得单独作为 PIT 证据的本地来源 |
|---|---|---|
| A01 | 中证官网最新样本列表；中证商业数据产品（未联系，能力 UNKNOWN） | 本地月度成分快照；Qlib CSI300 区间；第三方线索 |
| A04 | 中证官方调整公告；国证官方调整公告 | 本地无事件表；媒体转载 |
| A05 | 巨潮、上交所、深交所、北交所官方披露 | 本地三表最终值；CSMAR；fund_announce；fund_pit |
| A06 | 官方更正或修订公告 | CSMAR 差错更正披露日期；东方财富更新日标记 |
| A07 | 交易所风险警示公告；巨潮风险警示公告 | 当前 ST 截面；简称变更 |
| B05 成分 | 申万、中证、中信官方分类渠道 | CSI300 推断式申万一级区间；fund_industry_map；行业指数日线 |
| B05 权重 | 申万 / 中证 / 中信官方行业权重（档案能力 UNKNOWN） | 指数成分权重表；推算权重 |

官方页面可读只证明渠道存在。本地已购表可以对照，不能证明历史 PIT。商业产品未联系，不得假设其具备版本链或首次可得证据。

## 3. 询证材料

每个询证对象都规划了同一组前置材料：字段字典、历史覆盖证明、版本机制说明、同期首次可得证据、日期级原始证据字段、更新延迟说明、官方原文可核对性，以及许可、历史授权、续期费用和本地存储限制。

专项要求包括：

- A01 必须能把成分区间关联到调整事件，并包含已退市或已调出证券。
- A04 必须保留公告原文、附件、公布时间和生效时段。盘中生效时刻的精度要求不扩展为供应商首次可得时间必须有时刻。
- A05 必须分别证明数值、披露时间和首发版本覆盖。触及 2007–2009 年公告时间的窗口继续为 `BLOCKED_PIT_DATA`。
- A06 必须独立于 A05，保存修订前后值和官方更正对照。
- A07 必须分列实施与撤销，并包含窗口起点时仍有效的 ST 状态。取得 ST 数据不能解除 399101 阻塞。
- B05 成分与权重分开交付、分开询证。权重记录必须独立保存渠道、三个来源时间、`weight_available_time` 和证据哈希。

缺少字段字典或版本机制说明时，未来验收直接记 `INSUFFICIENT_EVIDENCE`。

## 4. 保持冻结的内容

- v6 验收规则、时间语义和采购判定规则不改写。
- 研究窗口 32 条不改写。4 条候选研究继续 `UNKNOWN`。6 条财报窗口继续 `BLOCKED_PIT_DATA`。2 条潜在用途不构成当前采购需求。
- CSI1000 D4 继续不进入当前 B05 分母。
- 数值门槛继续为 `PROPOSED`。
- `SAMPLE_PASS ≠ PIT_QUALIFIED`。
- `ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION ≠ PURCHASE_AUTHORIZED`。
- `time_evidence_class` 粒度、交易日历边界测试和门槛冻结，留待样本验收前处理。

## 5. 本轮未做事项

- 未联系供应商，未询价，未发送询证函。
- 未获取样本，未调用真实 API，未下载，未采集。
- 未重新执行既有审计，未重新盘点，未探测 399101。
- 未修改代码、Registry、DataWarehouse、Qlib、Forward 和 Phase 1 round1。
- 未改写原方案和 Targeted_Revision_v1 至 v6。
- 未运行回测或训练。
- 没有数据集被升级为 QUALIFIED 或 PIT_QUALIFIED。
- 未选定采购对象。
