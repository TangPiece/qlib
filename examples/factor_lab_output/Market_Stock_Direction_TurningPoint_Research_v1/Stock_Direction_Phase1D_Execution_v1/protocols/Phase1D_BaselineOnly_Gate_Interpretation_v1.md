# Phase 1D Baseline-Only Gate Interpretation v1

冻结时点：任何 D1/D2 基线拟合和预测指标计算之前。  
授权：`AUTHORIZED_PHASE1D_ONLY`。仅允许 B0/B1/B2/B3。D1 与 D2 独立判定。

## G1

分别判定 B1、B2、B3 相对 B0，不得事后只保留最好的一条。

线级 G1：

- PASS：至少一条相对 B0 的 G1 PASS
- CONDITIONAL：无一 PASS，但至少一条 Log Loss 与 Brier 点估计同时严格优于 B0
- FAIL：三条均未在点估计上同时优于 B0

## G2

冻结 G2 要求挑战者同时严格优于 B1、B2、B3。本次无额外挑战者，因此：

- 线级 G2 = FAIL
- 解释：`NO_DEMONSTRATED_INCREMENTAL_VALUE`
- 必须完整报告 B3 对 B1、B3 对 B2、B2 对 B1 的配对差值
- 不得因 B3 分层好看或只赢一条基线而把 G2 改判 PASS

B3 增量观察单独记录，不替代线级 G2。

## G3

分别判定各基线。线级记录 `PASS_WITH_MODEL_DIFFERENCES` 若至少一条 PASS 且并非全部 PASS；全部 PASS 才记 PASS；全部未 PASS 记 FAIL。

## OOS

某条线仅当自身 Validation G0/G1/G2/G3 全部 PASS 才允许一次性 OOS。D1 与 D2 独立决定。因线级 G2 结构性无法 PASS，本轮预期不进入 OOS。

## 总 Gate

与 1A 相同：G0–G4 全部 PASS 才为 PASS。G2 FAIL 时最高 CONDITIONAL。D1、D2 不得合并成一个总 PASS。
