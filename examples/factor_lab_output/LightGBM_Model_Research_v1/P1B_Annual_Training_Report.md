# P1-B Annual Training Report

- 固定 best_iteration（来自 P1-A）=`1`
- 不再早停（early_stopping_rounds=0）
- Expanding：每年用此前全部成熟标签重训
- 无搜参；未按 OOS/Holdout 改配置

| Model | Train end (purged) | Maturity cutoff | Train N | Predict | Pred rows | Missing |
|---|---|---|---:|---|---:|---:|
| LGBM_2023 | 2022-11-30 | 2022-12-30 | 421817 | 2023-01-03~2023-12-29 | 72600 | 0 |
| LGBM_2024 | 2023-11-29 | 2023-12-29 | 494399 | 2024-01-02~2024-12-31 | 72600 | 0 |
| LGBM_2025 | 2024-11-29 | 2024-12-31 | 566841 | 2025-01-02~2025-12-31 | 72900 | 0 |
| LGBM_2026 | 2025-12-01 | 2025-12-31 | 639398 | 2026-01-05~2026-12-02 | 66300 | 0 |

- 合并预测：`predictions/prediction_oos.parquet`（n=284400）
- Paper=NO，Live=NO；trading_qualification=BLOCKED
