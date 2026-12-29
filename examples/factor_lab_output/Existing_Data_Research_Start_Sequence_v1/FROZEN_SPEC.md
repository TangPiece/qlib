# Existing_Data_Research_Start_Sequence_v1 冻结规格

授权级别：`READ_ONLY_EXISTING_DATA_RESEARCH_START_SEQUENCE_ONLY`

## 目标

在既有数据条件下，直接利用已完成的 24 个数据集、15 个研究项目、PIT 矩阵和研究价值决策，形成研究启动顺序。不重做本地数据盘点，不重做资格审计，不重新探测 399101，不联系供应商。

## 既有依据（只引用，不重跑）

- `Market_Data_Collection_Platform_Scope_Review_v1`
- `Market_Data_Source_Qualification_v1`
- `Market_Data_Source_Evidence_Gap_Closure_v1`
- `Data_Acquisition_and_Research_Value_Decision_v1`
- `P1_Data_Acquisition_PrePurchase_Qualification_Spec_v1_Targeted_Revision_v6`
- `P1_Vendor_Candidate_Selection_and_Evidence_Request_Plan_v1_Targeted_Revision_v1`

`P1_Current_Asset_Research_Usability_and_NoPurchase_Path_v1` 已撤回，不执行。

## 启动状态枚举

- `CAN_START`：现有行情或可重算指标足以按既有口径开展观察或趋势研究；不得声称成分 PIT、预测能力或实盘可执行。
- `LIMITED_SCOPE`：可按限定口径启动，但必须披露宇宙、ST、行业或股本限制；不得冒充原定严格 PIT 目标。
- `FROZEN`：因 PIT 缺口、窗口未知、本地无数据或既有 FAIL 结论，原定研究目标不得启动。
- 替代研究单独登记：可用已有数据做描述或诊断，但不能替代原定研究目标。

## 判定规则

- 只使用既有决策包矩阵、v6 研究窗口和供应商规划结论。
- 六个 P1 数据集现状仍为 `INSUFFICIENT_EVIDENCE`。
- `DATA_SOURCE_QUALIFICATION = NOT_PASSED`；`HISTORICAL_PIT = NOT_PASSED`。
- 399101 日频 PIT 继续 `FAIL`；10 个交易日缺口不回补。
- Qlib `csi300.txt` 可继续作为协议引擎宇宙，但不能写成历史成分 PIT 证据。
- 最终财报值不能用于声称无前视偏差的历史财报选股。
- CSI300 推断式申万一级区间只能做受限诊断，不能代替行业历史成分和权重。
- ETF 份额变化不等于真实资金流。本地集合竞价表只是日线开盘价代理。
- 本包不授权实际运行回测、训练、Paper 或 Live。

## 禁止事项

不重新盘点本地数据资产；不重跑既有审计；不探测 399101；不联系供应商、不询价、不发送询证函；不购买、不下载、不采集；不修改 Registry、DataWarehouse、Qlib、Forward、Phase 1 round1；不改写既有决策包、v6 和供应商规划包；不运行回测或训练；Paper=NO；Live=NO。

## 交付物

`research_start_sequence.csv`、`start_gate_requirements.md`、`decision_report.md`、`gate.json`。

## 完成状态

`START_SEQUENCE_COMPLETED_PENDING_INDEPENDENT_REVIEW`
