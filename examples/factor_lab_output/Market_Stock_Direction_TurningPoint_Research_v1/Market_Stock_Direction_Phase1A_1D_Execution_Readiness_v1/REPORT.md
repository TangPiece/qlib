# Market_Stock_Direction_Phase1A_1D_Execution_Readiness_v1

- 总 Gate：**PASS**
- 本包只做执行准备与只读资格审查
- Phase 1A / 1D 执行授权：false
- Paper=NO；Live=NO；Forward 未改
- 未训练、未计算 IC、未回测、未重生成标签

## 已冻结

- 1A / 1D 详细执行协议
- B0–B3 概率映射与加性平滑
- Purging 规则；Embargo = 0
- G1–G3 数值门槛
- 主期限 H=21
- block bootstrap 置信区间

## 只读资格

- 市场方向标签完整率各 H 均为 1.0，对齐失败 0
- 市场 H=21：Train 保留 953，Validation 保留 464
- 个股 H=21：Validation 绝对方向保留 138911
- 市场 FLAT 在已标注样本中为 0，与严格零收益定义一致
- 个股 FLAT 随 H 增大而减少，评价时保留该类，不删除

## 申请条件

- 1A：具备独立申请执行授权的条件
- 1D：具备独立申请执行授权的条件
- 本包 PASS 不自动授权执行

## 未解决问题

- 本包未拟合任何基线概率，也未计算预测指标
- 1B / 1C 仍不在本包范围
