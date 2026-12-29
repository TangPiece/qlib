# Phase 1 Master Protocol v1

母项目：`Market_Stock_Direction_TurningPoint_Research_v1`  
执行包：`Market_Direction_Stock_Direction_Phase1_Protocol_Freeze_v1`  
冻结来源：ChatGPT Phase 1 总协议裁决

## 授权

```text
protocol_freeze_authorized = true
phase1a_execution_authorized = false
phase1b_execution_authorized = false
phase1c_execution_authorized = false
phase1d_execution_authorized = false
model_training_authorized = false
factor_evaluation_authorized = false
backtest_authorized = false
parameter_search_authorized = false
Paper = NO
Live = NO
Forward = UNCHANGED
```

本包只冻结协议。即使本包 PASS，也不授权 Phase 1A–1D 执行。

## 四条独立研究线

| 线 | 问题 | 不得混同 |
|---|---|---|
| 1A | 市场未来方向概率 | 不是当前状态识别 |
| 1B | 广度是否提供方向增量 | 不是相关关系本身 |
| 1C | 趋势衰减与潜在反转预警 | 不是事后确认标签本身 |
| 1D | 个股绝对方向与相对方向 | 两者不得合并评价 |

状态识别、方向预测、拐点预警必须分开。禁止做成一个综合牛熊分数。

## 数据与标签

- SSOT：Qlib
- 市场：CSI300；个股：CSI300 PIT
- 研究价：Qlib `$open` / `$close` 归一化复权价
- 信号：T Close；成交参考：T+1 Open
- IS：2017-01-03 ~ 2022-12-30
- OOS：2023-01-03 ~ 2026-12-17
- H：`{1,5,10,21,42,63}`
- 方向标签：Phase 0 正式标签，禁止重定义
- 拐点标签：TurningPoint_Label_v2
- FLAT 严格按原定义，禁止新增收益阈值

## PIT

所有特征必须满足 `AvailableTime(feature) <= T Close`。

禁止：未来数据、未披露财务、把未来确认拐点当作 T 日特征、用当前成分替代 PIT、在 OOS 上拟合标准化/选特征/选模型。

## 时间切分

- 训练期：2017-01-03 ~ 2020-12-31
- 验证期：2021-01-04 ~ 2022-12-30
- OOS：2023-01-03 ~ 2026-12-17，只作一次性历史泛化证据

禁止用 OOS 搜参、选模、选特征、选阈值或重新划分。

训练/验证边界按交易日历取闭区间内实际交易日，不改窗口定义。

## 评价指标

主要：Log Loss、Brier Score、Calibration Error  
辅助：Accuracy、Balanced Accuracy、Macro F1、MCC、ROC-AUC、PR-AUC、Reliability Diagram

必须报告：IS 总体、IS 分年度、OOS 总体、OOS 分年度、不同市场状态、各 H、样本数、类别分布、缺失率、置信区间。

不得仅凭 Accuracy 宣布成功。

## Gate 结构

每条线独立：

- G0 数据、标签、PIT 资格
- G1 预测能力
- G2 增量价值
- G3 时间稳定性
- G4 研究结论复现

PASS / CONDITIONAL / FAIL 的数值门槛必须在各子研究正式执行前另行冻结。本包只冻结结构，禁止根据未来结果反向调整。

## 依赖与并行

1. 本协议冻结必须先完成。
2. 1A 与 1D 可独立申请授权，允许并行。
3. 1B 需要固定的市场方向基线，以及合格广度数据。
4. 1C 需要单独完成时间泄漏审查。
5. 1A 失败不阻断 1D。

## 禁止

不训练、不计算 IC/RankIC、不做因子评价、不回测、不搜参、不选模、不建组合、不做交易资格、不启动 Forward、不改 EP / Market Watch / 生产系统、不重跑 Phase 0、不重生成标签、不改 OOS、不开 Paper/Live。
