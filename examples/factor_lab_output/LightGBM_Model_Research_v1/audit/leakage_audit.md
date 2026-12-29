# Leakage Audit（P0 版）— LightGBM_Model_Research_v1

结论：leakage_gate = **PASS**

## 检查项

1. 特征未来函数：Alpha158 158 个表达式中负向 Ref 数量 = 0（只用 ≤t 的 OHLCV/VWAP，T Close 可用）
2. 标签成熟：所有段保留样本的最大退出日 ≤ 段截止日 = True
3. 跨段：每个训练集末个保留样本的退出日 < 下游段首个信号日（H10/H21/H42 × Train→Valid、Valid→Holdout、各 OOS 训练→预测）：

| 检查 | 训练集末个保留退出日 | 下游首个信号日 | 结果 |
|---|---|---|---|
| train→validation H10 | 2020-12-31 | 2021-01-04 | PASS |
| validation→holdout H10 | 2021-12-31 | 2022-01-04 | PASS |
| LGBM_2023 train→predict H10 | 2022-12-30 | 2023-01-03 | PASS |
| LGBM_2024 train→predict H10 | 2023-12-29 | 2024-01-02 | PASS |
| LGBM_2025 train→predict H10 | 2024-12-31 | 2025-01-02 | PASS |
| LGBM_2026 train→predict H10 | 2025-12-31 | 2026-01-05 | PASS |
| train→validation H21 | 2020-12-31 | 2021-01-04 | PASS |
| validation→holdout H21 | 2021-12-31 | 2022-01-04 | PASS |
| LGBM_2023 train→predict H21 | 2022-12-30 | 2023-01-03 | PASS |
| LGBM_2024 train→predict H21 | 2023-12-29 | 2024-01-02 | PASS |
| LGBM_2025 train→predict H21 | 2024-12-31 | 2025-01-02 | PASS |
| LGBM_2026 train→predict H21 | 2025-12-31 | 2026-01-05 | PASS |
| train→validation H42 | 2020-12-31 | 2021-01-04 | PASS |
| validation→holdout H42 | 2021-12-31 | 2022-01-04 | PASS |
| LGBM_2023 train→predict H42 | 2022-12-30 | 2023-01-03 | PASS |
| LGBM_2024 train→predict H42 | 2023-12-29 | 2024-01-02 | PASS |
| LGBM_2025 train→predict H42 | 2024-12-31 | 2025-01-02 | PASS |
| LGBM_2026 train→predict H42 | 2025-12-31 | 2026-01-05 | PASS |

4. 标准化泄漏：infer_processors=[]（不做特征拟合标准化）；learn_processors 只有 DropnaLabel → 无 fit_start/fit_end 跨段拟合
5. 早停：Valid 2021 只用于确定 best_iteration；Holdout 2022 与 OOS 不参与早停；OOS 重训不再早停
6. 超参：冻结，P0 未搜参；P1–P3 禁止按 OOS 调整特征/标签/窗口/超参
7. PIT：样本仅取信号日 t 在 CSI300 成分区间内（D.features span 过滤 ＝ load_point_in_time_mask）

## 残余风险（披露）

- 复权价来自源后复权价（2 位小数）归一化，factor 日间漂移 p50≈1.979e-05（取整噪声）、p99≈0.0007926（尾部含小额除权）；不构成未来信息
- 个股复权 open（含分红）对比价格指数 SH000300（不含分红）→ 超额含股息差，是口径偏差，不是泄漏
- CSI300 成分表本身的 PIT 正确性依赖 instruments/csi300.txt（协议 SSOT 指定来源），P0 未与外部成分历史交叉核对
