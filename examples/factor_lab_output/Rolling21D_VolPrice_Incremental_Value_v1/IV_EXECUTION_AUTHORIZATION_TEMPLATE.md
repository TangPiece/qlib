# Incremental Value 正式执行授权申请（模板）

> 仅在协议冻结批准之后使用。冻结批准不自动授予执行权。

## 申请事项

- 包名：Rolling21D_VolPrice_Incremental_Value_Execution_v1
- 冻结协议版本：`<填写>`；冻结清单 sha256：`<填写>`
- G2 最终定义：`<填写冻结后的 G2 原文>`
- 执行范围：A_Ridge（基准）× B_LSTM seed 0–4；只读已归档 recorder；A_LightGBM 不纳入

## 执行前置（全部满足才执行）

- [ ] 协议冻结清单 --verify 通过
- [ ] Alpha 冻结清单 --verify 通过；FROZEN_RUN_RESULTS.json sha256 = b286ee97…
- [ ] 6 个 recorder 的 pred.pkl / label.pkl sha256 与 IV_DATA_AUDIT.json 一致
- [ ] EP Forward 90 个文件 sha 校验通过

## 执行内容（一次性，不迭代）

1. G0：重跑 IV-01 对齐审计
2. G1：实现正确性（真实数据抽样日 lstsq 复核 + 恒等式 + 非重叠覆盖）
3. IV-03 / IV-04 / IV-05 全部指标，逐 seed + 汇总
4. G2 / G3 判定按冻结定义机械执行；G4 原样披露

## 执行后不变量

- 不训练、不生成新预测、不改归档；不按结果改规格、秩方法或 seed
- Paper = NO；Live = NO；EP Forward = UNCHANGED；生产数据库 / 页面 / 采集器 = UNCHANGED；Market Watch V2.5 observation = PROTECTED

## 授权字段

- INCREMENTAL_VALUE_PROTOCOL_FREEZE_APPROVED = `<TRUE/FALSE>`
- INCREMENTAL_VALUE_EXECUTION_AUTHORIZED = `<TRUE/FALSE>`
- 授权指令原文：`<填写>`
