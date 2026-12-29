# OOS Prediction Qualification Audit

> 只读；不重训/不重预测。IC=按日截面相关再均值。ASYMMETRIC 标签。非交易收益。

## 总裁决：`FAIL`

| 子项 | 结论 | 原因摘要 |
|---|---|---|
| DATA_INTEGRITY | **PASS** | 预测有限率/行数与 manifest 一致；2023–2025 成熟 H21 配对充足；ASYMMETRIC 已标记 |
| PREDICTION_PERSISTENCE | **PASS** | 在评估年中 H10/H42 与 H21 IC 同号比例均 ≥ 50% |
| OOS_YEAR_STABILITY | **FAIL** | 独立年份不足：2023–2025 仅 1 年 IC&RankIC 双正（需 ≥2）；年份=[2024]；检测到合并掩盖：pooled 为正但正年份数不足 |
| BASELINE_COMPARISON | **PASS** | ex-2026 上 LGBM H21 IC=0.013475 RankIC=0.003905 均严格优于常数/截面均值基准（约定 0） |
| PREDICTION_DISTRIBUTION | **PASS** | 非常数预测（日均唯一值=17.3，std=0.00056）；ex-2026 Top−Bottom 分位标签差=0.00360644>0 |

## 各年 H21（主标签）
| year | IC | RankIC | ICIR | RankICIR | IC>0 | RankIC>0 | n_days |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2023 | -0.031354 | -0.039995 | -0.292632 | -0.349742 | 0.388430 | 0.409091 | 242 |
| 2024 | 0.061477 | 0.054251 | 0.452944 | 0.335882 | 0.694215 | 0.657025 | 242 |
| 2025 | 0.010317 | -0.002515 | 0.073412 | -0.017399 | 0.469136 | 0.460905 | 243 |
| 2026 | 0.079578 | 0.093711 | 0.501875 | 0.766153 | 0.748744 | 0.783920 | 199 |
| ex2026 | 0.013475 | 0.003905 | 0.100577 | 0.026651 | 0.517194 | 0.508941 | 727 |
| 2023_2026 | 0.027681 | 0.023204 | 0.194721 | 0.158571 | 0.566955 | 0.568035 | 926 |

## H10 / H42（仅持续性）
| year | H10 IC | H21 IC | H42 IC |
|---|---:|---:|---:|
| 2023 | -0.024233 | -0.031354 | -0.068062 |
| 2024 | 0.047992 | 0.061477 | 0.004785 |
| 2025 | 0.006920 | 0.010317 | 0.014704 |
| 2026 | 0.041697 | 0.079578 | 0.067595 |

## 门槛（运行前冻结，未事后调整）
```json
{
  "DATA_INTEGRITY": {
    "pred_finite_rate_min": 0.999,
    "manifest_rows_must_match": true,
    "min_mature_h21_pairs_per_full_year": 50000,
    "alignment_status_required": "ASYMMETRIC"
  },
  "PREDICTION_PERSISTENCE": {
    "ic_abs_floor": 0.01,
    "full_years": [
      2023,
      2024,
      2025
    ],
    "aux_same_sign_frac_min": 0.5
  },
  "OOS_YEAR_STABILITY": {
    "full_years": [
      2023,
      2024,
      2025
    ],
    "min_positive_ic_and_rankic_years": 2,
    "ex2026_ic_mean_min": 0.0,
    "ex2026_rankic_mean_min": 0.0
  },
  "BASELINE_COMPARISON": {
    "require_lgbm_ic_gt_baselines_ex2026": true,
    "require_lgbm_rankic_gt_baselines_ex2026": true,
    "min_ic_edge": 0.0
  },
  "PREDICTION_DISTRIBUTION": {
    "approx_constant_forbidden": true,
    "daily_unique_mean_min": 5.0,
    "overall_std_min": 1e-06,
    "ex2026_top_minus_bottom_decile_min": 0.0
  }
}
```

- IC CSV: `OOS_Annual_IC_RankIC_Report.csv`
- Decile CSV: `OOS_Decile_Monotonicity_Report.csv`
- Forward untouched: `True`
- Paper/Live: NO/NO；COST_V1_CA=BLOCKED；model_quality_formally_accepted=false
