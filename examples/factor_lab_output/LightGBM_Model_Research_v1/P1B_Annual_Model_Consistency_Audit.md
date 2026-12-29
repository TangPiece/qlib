# P1B Annual Model Consistency Audit

## 结论：`PASS`

- frozen best_iteration: `1`
- same preprocessing DropnaLabel only: `True`

| model | cutoff | train_end | exit≤cut | boost=1 | trees | feat158 | paths | pred>cut | pass |
|---|---|---|---|---|---:|---|---|---|---|
| LGBM_2023 | 2022-12-30 | 2022-11-30 | True | True | 1 | True | True | True | True |
| LGBM_2024 | 2023-12-29 | 2023-11-29 | True | True | 1 | True | True | True | True |
| LGBM_2025 | 2024-12-31 | 2024-11-29 | True | True | 1 | True | True | True | True |
| LGBM_2026 | 2025-12-31 | 2025-12-01 | True | True | 1 | True | True | True | True |

无日期穿越：各年 predict_start > maturity_cutoff；训练末信号退出日 ≤ cutoff。
