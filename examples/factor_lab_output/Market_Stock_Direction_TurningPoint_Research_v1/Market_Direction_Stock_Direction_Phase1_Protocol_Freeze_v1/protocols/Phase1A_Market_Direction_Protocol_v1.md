# Phase 1A Market Direction Protocol v1

状态：协议冻结；执行未授权。

## 目标

预测 CSI300 未来 H 日 `P(UP)`、`P(DOWN)`、`P(FLAT)`。每个 H 独立评价。

标签引用 Phase 0 市场方向正式标签：

`R_m,t,H = Close_{t+H} / Open_{t+1} - 1`

- UP：R > 0
- DOWN：R < 0
- FLAT：R = 0

## 基线

- B0：训练期历史类别频率
- B1：过去 21 日市场收益方向
- B2：冻结 MA200 趋势状态，只作既有规则对照，禁止重搜 MA 参数

B1 定义冻结为：`Trend_21 = Close_t / Close_{t-21} - 1`。  
`Trend_21 > 0` 预测 UP，`< 0` 预测 DOWN，`= 0` 预测 FLAT。  
概率基线在正式执行包中必须先冻结，本协议不授权现在计算。

B2 沿用既有诊断定义：Bull / Bear / Sideways。  
Bull：`Close > MA200 AND MA50 > MA200`；Bear 反向；其余 Sideways。  
映射到方向概率的规则必须在 1A 执行前冻结，禁止搜窗口。

## 成功问题

模型是否改善市场方向概率预测，而不是仅仅识别历史趋势。

## Gate

G0–G4 独立判定。数值门槛在执行前冻结。
