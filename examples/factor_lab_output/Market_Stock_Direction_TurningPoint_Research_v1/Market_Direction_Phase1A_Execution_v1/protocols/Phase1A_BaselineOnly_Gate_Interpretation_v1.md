# Phase 1A Baseline-Only Gate Interpretation v1

冻结时点：任何 B0/B1/B2 拟合和预测指标计算之前。  
授权：`AUTHORIZED_PHASE1A_ONLY`。仅允许 B0、B1、B2。不授权额外机器学习模型。

## 预测器集合

本次执行没有 B0/B1/B2 之外的挑战者。不得临时增加模型来满足 G2。

## G1

分别判定，不得事后只保留较好的一条：

- `G1_B1`：Validation、H=21 上，B1 相对 B0
- `G1_B2`：Validation、H=21 上，B2 相对 B0

单条 PASS 条件与冻结规则相同：Log Loss 与 Brier 点估计严格低于 B0，ECE `<= 0.10`，且两项配对差值 95% CI 上界均 `< 0`。

线级 G1：

- PASS：`G1_B1` 与 `G1_B2` 至少一条 PASS
- CONDITIONAL：无一 PASS，但至少一条相对 B0 的 Log Loss 与 Brier 点估计同时严格改善
- FAIL：B1 与 B2 均未在点估计上同时优于 B0

必须同时报告两条结果。线级 PASS 不表示两条都成立。

## G2

冻结 G2 要求挑战者同时严格优于 B1 与 B2。  
本次无授权挑战者，因此：

- 线级 G2 = FAIL
- 原因码：`NO_AUTHORIZED_CHALLENGER_BEYOND_B1_B2`
- 另报 B1 对 B2、B2 对 B1 的描述性配对差值，不得据此把 G2 改判 PASS

## G3

分别对 B1、B2 按冻结年度规则判定。  
线级 G3：至少一条基线 G3 PASS 则为 PASS；否则若至少一条满足“至少一年更好”但未全部满足则为 CONDITIONAL；否则 FAIL。

## OOS 继续条件

一次性 OOS 评价仅当 Validation 上同时满足：

- G0 = PASS
- 线级 G1 = PASS
- 线级 G2 = PASS
- 线级 G3 = PASS

否则不计算 OOS 预测指标。G0 仍可报告 OOS 样本数量。  
OOS 不得用于补救 Validation 失败。

## 总 Gate

- PASS：G0–G4 全部 PASS
- CONDITIONAL：G1 有改善迹象，但 G2 或 G3 未全部满足
- FAIL：未超过 B0，或泄漏，或无法复现

因本次 G2 结构性无法 PASS，总 Gate 最高只能到 CONDITIONAL，不得写成 PASS。
