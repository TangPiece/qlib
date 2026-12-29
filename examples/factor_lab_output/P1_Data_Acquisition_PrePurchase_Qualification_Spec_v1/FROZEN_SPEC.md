# P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1 冻结规格

授权级别：`READ_ONLY_PREPURCHASE_QUALIFICATION_PLANNING_ONLY`

## 目标

基于已验收的 `Data_Acquisition_and_Research_Value_Decision_v1`，为六个 P1 数据集制定采购前置条件、供应商能力核验标准和样本验收协议。

## 范围

A01 指数历史成分；A04 指数调整公告、公布日和生效日；A05 财报首次披露版本；A06 财报更正、修订及版本链；A07 历史 ST 状态；B05 行业历史成分及权重。P2 不展开。

## 五道核验门

G1 历史覆盖门；G2 版本完整性门；G3 时间真实性门；G4 官方交叉验证门；G5 采购价值门。

## 约束

- 复用 Scope Review、Source Qualification、Evidence Gap Closure 和 Decision 四个既有包，不重跑。
- 不重新盘点数据资产，不重新探测 399101。
- 研究窗口只引用既有研究协议或脚本中的定义，不延长、缩短或修改。没有冻结窗口的候选研究记 `UNKNOWN`。
- 本包新提出的数值门槛均为规划建议，标记为 `PROPOSED`，待独立审查确认。
- A05 与 A06 分别验收。
- 数据访问能力、历史 PIT 资格、采购价值分别判定。
- 不联系供应商、不询价、不购买；不调用真实 API、不下载、不采集；不开发或运行 Collector；不写入 Registry、DataWarehouse、Qlib；不操作 Scheduler、Runtime、Webhook；不改 Phase 1 round1；不运行回测或训练。
- Paper=NO；Live=NO；Forward=UNTOUCHED。
- 不将任何数据集升级为 QUALIFIED 或 PIT_QUALIFIED，不改变现有研究项目状态。

## 交付物

`p1_dataset_acceptance_criteria.csv`、`vendor_sample_validation_protocol.md`、`timestamp_semantics_matrix.csv`、`research_window_requirements.csv`、`procurement_decision_rules.md`、`decision_report.md`、`gate.json`。

## 完成状态

`PREPURCHASE_SPEC_COMPLETED_PENDING_INDEPENDENT_REVIEW`
