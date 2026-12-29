# OOS Baseline Comparison

## 基准定义（无交易、无未来标签）
1. **常数预测**：所有 (datetime, instrument) 的 pred=0。截面方差为 0，日度 IC 不可定义；**约定 IC=RankIC=0**。
2. **每日截面均值预测**：pred[i,t] = mean_j(LGBM_pred[j,t])。仅使用当日已生成的 LGBM 分数，不使用标签或未来信息；摧毁截面排序；**约定 IC=RankIC=0**。

## 对比（H21，日截面 IC 再均值）
| window | LGBM IC | LGBM RankIC | const IC | cs_mean IC | edge IC | edge RankIC | beats? |
|---|---:|---:|---:|---:|---:|---:|---|
| ex2026 | 0.013475 | 0.003905 | 0 | 0 | 0.013475 | 0.003905 | YES |
| 2023_2026 | 0.027681 | 0.023204 | 0 | 0 | 0.027681 | 0.023204 | YES |

## BASELINE_COMPARISON：`PASS`

ex-2026 上 LGBM H21 IC=0.013475 RankIC=0.003905 均严格优于常数/截面均值基准（约定 0）

仅预测诊断，不得解释为交易超额。
