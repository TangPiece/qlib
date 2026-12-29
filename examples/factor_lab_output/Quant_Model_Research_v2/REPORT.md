# Quant_Model_Research_v2 — P1 Training REPORT

> generated: 2026-12-08T22:28:22
> authorization: ChatGPT P1 训练正式授权
> Paper=NO，Live=NO；Historical OOS ≠ 全新 OOS；不做交易回测

## Gate

- phase: P1_Training
- training_authorized: true
- forward_untouched: True
- runtime_sec: 1298.4

## 关键指标

| window | oos | model | IC | RankIC | ICIR | pos_day | n_days | best_it | n_fit | purged |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| P1A | IS_Holdout_2022 | Ridge | 0.0890 | 0.0794 | 12.478 | 0.777 | 242 |  | 349674 | 6283 |
| P1A | IS_Holdout_2022 | LightGBM | 0.0517 | 0.0515 | 6.750 | 0.628 | 242 | 1 | 349674 | 6283 |
| P1A | IS_Holdout_2022 | DoubleEnsemble | 0.0441 | 0.0339 | 5.129 | 0.607 | 242 |  | 349674 | 6283 |
| V2_2023 | Historical_OOS_2023 | Ridge | 0.0344 | 0.0451 | 4.170 | 0.579 | 242 |  | 422173 | 6290 |
| V2_2023 | Historical_OOS_2023 | LightGBM | 0.0052 | 0.0030 | 0.694 | 0.459 | 242 | 11 | 422173 | 6290 |
| V2_2023 | Historical_OOS_2023 | DoubleEnsemble | -0.0020 | 0.0046 | -0.272 | 0.455 | 242 |  | 422173 | 6290 |
| V2_2024 | Historical_OOS_2024 | Ridge | 0.0784 | 0.0855 | 6.064 | 0.686 | 242 |  | 494755 | 6300 |
| V2_2024 | Historical_OOS_2024 | LightGBM | 0.0663 | 0.0598 | 8.215 | 0.686 | 242 | 1 | 494755 | 6300 |
| V2_2024 | Historical_OOS_2024 | DoubleEnsemble | 0.0821 | 0.0824 | 7.152 | 0.731 | 242 |  | 494755 | 6300 |
| V2_2025 | Historical_OOS_2025 | Ridge | 0.0181 | 0.0321 | 1.883 | 0.514 | 243 |  | 567196 | 6280 |
| V2_2025 | Historical_OOS_2025 | LightGBM | 0.0185 | -0.0016 | 1.790 | 0.490 | 243 | 32 | 567196 | 6280 |
| V2_2025 | Historical_OOS_2025 | DoubleEnsemble | -0.0063 | -0.0117 | -0.622 | 0.424 | 243 |  | 567196 | 6280 |
| V2_2026 | Historical_OOS_2026 | Ridge | 0.0552 | 0.0717 | 5.065 | 0.673 | 202 |  | 639753 | 6260 |
| V2_2026 | Historical_OOS_2026 | LightGBM | 0.0669 | 0.1239 | 6.021 | 0.649 | 202 | 5 | 639753 | 6260 |
| V2_2026 | Historical_OOS_2026 | DoubleEnsemble | 0.0891 | 0.1255 | 7.728 | 0.723 | 202 |  | 639753 | 6260 |

## 说明

- 评价为日截面 IC/RankIC 等，**非交易收益**；不作实盘承诺
- 关注跨年稳定性与相对 Ridge 的增量；禁止因某年差而改参
- DoubleEnsemble SR/FS 仅用 Final Fit 训练数据
