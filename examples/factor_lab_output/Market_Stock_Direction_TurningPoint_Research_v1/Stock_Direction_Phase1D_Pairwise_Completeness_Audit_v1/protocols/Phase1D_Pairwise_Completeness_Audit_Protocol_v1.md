# Phase 1D Pairwise Completeness Audit Protocol v1

本包只核对既有 `Stock_Direction_Phase1D_Execution_v1` 产物。

## 允许

- 读取已落盘 Validation H=21 股票-日点估计
- 读取已落盘 paired bootstrap delta_ci
- 对缺失的反向配对，将已存 CI 反号：`[-p975, -p025]`
- 用已存点估计做差，得到 LogLoss / Brier 差值

## 禁止

- 重拟合 B0-B3
- 从预测文件重算 LogLoss / Brier / ECE
- 重跑 Bootstrap
- 运行 OOS
- 新增模型或特征
- 改写原始 D1/D2 Gate

## Gate

- PASS：D1/D2 各 6 组指定比较齐全，且均含 LogLoss 与 Brier 差值及 95% CI；原始结论可对账；Forward 未改
- FAIL：缺项、对账失败、或改动原始产物
