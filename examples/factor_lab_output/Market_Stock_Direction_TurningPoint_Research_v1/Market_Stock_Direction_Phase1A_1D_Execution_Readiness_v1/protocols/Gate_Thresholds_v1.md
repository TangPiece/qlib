# Gate Thresholds v1

数值门槛在任何 1A/1D 训练或基线拟合前冻结。禁止用 OOS 反向修改。  
门槛依据 Train/Validation 样本量与类别分布制定，不依据 OOS 表现。

主期限：`H=21`。

## 最低样本

- 1A Validation 保留标注日 `>= 200`（已核对 464）
- 1D Validation 保留标注行 `>= 20000`（已核对 H=21 绝对方向 138911）

## 置信区间

按信号日做 block bootstrap，1000 次，种子 21，报告 95% CI。  
1D 以交易日为块，不按单行独立重采样。

## 多重比较

主结论只看 H=21。  
其余 H 全部报告。不得因某一个非主期限更好而改主期限。

## 1A

G1 预测能力，Validation 且 H=21：

- Log Loss 严格低于 B0
- Brier Score 严格低于 B0
- ECE `<= 0.10`

G2 增量价值，Validation 且 H=21：

- Log Loss 与 Brier 均严格低于 B1
- Log Loss 与 Brier 均严格低于 B2

G3 时间稳定性：

- Validation 两个自然年中，至少一年 H=21 Log Loss 低于该年 B0
- 任一年 H=21 Log Loss 不得高于该年 B0 的 1.05 倍

## 1D

D1、D2 分别判定，不得合并。

G1，Validation 且 H=21：

- Log Loss 严格低于 B0
- Brier 严格低于 B0
- ECE `<= 0.10`

G2，Validation 且 H=21：

- Log Loss 与 Brier 均严格低于 B1、B2、B3

G3：

- Validation 两个自然年中，至少一年 H=21 Log Loss 低于该年 B0
- 任一年 H=21 Log Loss 不得高于该年 B0 的 1.05 倍

## 总判定

- PASS：G0–G4 全部通过
- CONDITIONAL：G1 有改善迹象，但 G2 或 G3 未全部满足
- FAIL：未超过 B0，或存在泄漏，或无法复现

OOS 结果不得用于改判上述门槛，也不得单独构成 PASS。
