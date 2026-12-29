# Market_Stock_Direction_Phase1A_1D_Bootstrap_Protocol_Clarification_v1

- 总 Gate：**PASS**
- 本包只冻结 Bootstrap 协议
- 未计算预测指标，未运行 Bootstrap，未训练，未拟合基线
- 未重跑 Phase 0 / Readiness / 上一澄清包审计
- Phase 1A / 1D 执行授权：false
- Paper=NO；Live=NO；Forward 未改；父包方向标签未改

## Gate 标准

PASS 需同时满足：

1. 区块长度由预先规则 `L(H)=H` 冻结，确认性 `L=21`
2. 抽样算法冻结为 circular block bootstrap
3. 1A 按交易日抽样；1D 抽中某日后保留该日全部有效股票
4. 1A 与 1D 使用同一 L 与同一算法，但独立判定
5. 种子 21、重复 1000、配对差值 CI 口径写死
6. Forward 与父标签指纹不变

本包 PASS 不授权 1A/1D 执行。

## 已冻结

- 确认性区块长度：21 个连续交易日
- 描述性其余 H：`L=H`，不进入主 Gate
- 算法：circular block bootstrap，固定 L
- 1D 禁止按股票做 iid 抽样
- `B=1000`，`seed=21`，95% 百分位区间
- 同一次重抽样同时用于预测器与基线，CI 针对配对差值
- G1/G2 仍要求 Log Loss 与 Brier 差值 CI 上界均 `< 0`

## 申请条件

- 1A、1D 可在本包之后分别独立申请执行授权
- 1A 失败不阻断 1D
- 1B / 1C 仍不启动
