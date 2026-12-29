# CONSOLE_NONTRAIN_IC_BACKFILL_01

- status: **PASS**
- Paper=NO，Live=NO；EP Forward 未改；训练模型条目未改。
- 口径：OOS 2023-01-03~2026-12-15 每日 CSI300 PIT 截面；未来收益 adjclose(T+21)/adjclose(T)-1；有效股票<100 的日不计；IC=Pearson、Rank IC=Spearman 的日均值；ICIR=均值/样本标准差（不年化）。切换策略按冻结决策日志逐日取当期子策略因子。

## Gate

- G1_low_vol_mean_matches_alpha_pack: True
- G2_pipeline_reproduces_low_close_vwap_dev: True
- G3_regime_decisions_match_frozen_log: True
- G4_epdelta_decisions_match_frozen_log: True
- G5_n_days_ge_500: True
- G6_all_card_values_finite: True
- G7_forward_unchanged_before_apply: True
- G8_non_target_runs_unchanged: True
- G9_forward_unchanged_after_apply: True

## 结果

| strategy_id | IC | ICIR | Rank IC | Rank ICIR | n_days |
|---|---:|---:|---:|---:|---:|
| low_vol_21d | 0.0430 | 0.1481 | 0.1036 | 0.3724 | 936 |
| regime_index_mom_volfilter_63d | 0.0762 | 0.2608 | 0.0997 | 0.3614 | 936 |
| regime_index_mom_volfilter_vwapmom_epdelta_63d | 0.0694 | 0.3748 | 0.0806 | 0.3678 | 936 |
| cta_etf_trend_v1 | 不适用 | 不适用 | 不适用 | 不适用 | — |
| cta_etf_trend_v2_lowvol | 不适用 | 不适用 | 不适用 | 不适用 | — |

CTA：CTA 每日截面仅 4 只 ETF（0/1 趋势信号），低于截面 IC 口径要求的 100 只，不适用；不填数。

## 切换策略分臂

- regime_index_mom_volfilter_63d 臂A: IC 0.0689，ICIR 0.2172，Rank IC 0.1118，Rank ICIR 0.3720，有效日 684
- regime_index_mom_volfilter_63d 臂B: IC 0.0957，ICIR 0.4611，Rank IC 0.0671，Rank ICIR 0.3503，有效日 252
- regime_index_mom_volfilter_63d 仅信号日（参考，不上卡片）: IC 0.0397，Rank IC 0.0582，有效日 45
- regime_index_mom_volfilter_vwapmom_epdelta_63d 臂A: IC 0.0598，ICIR 0.3405，Rank IC 0.0856，Rank ICIR 0.3747，有效日 684
- regime_index_mom_volfilter_vwapmom_epdelta_63d 臂B: IC 0.0957，ICIR 0.4611，Rank IC 0.0671，Rank ICIR 0.3503，有效日 252
- regime_index_mom_volfilter_vwapmom_epdelta_63d 仅信号日（参考，不上卡片）: IC 0.0624，Rank IC 0.0617，有效日 45

## 自检

```json
{
  "low_vol_ref": {
    "ic_mean": 0.04302849503255171,
    "rankic_mean": 0.10359189560727725,
    "n_days": 936
  },
  "close_vwap_dev_ref": {
    "h21_ic_mean": 0.046713243061333336,
    "h21_ic_std": 0.3082711263277982,
    "h21_rankic_mean": 0.10581321041170351,
    "h21_rankic_std": 0.28799286286320974,
    "h21_ic_n_days": 936
  },
  "close_vwap_dev_recomputed": {
    "IC": 0.046713243061333336,
    "ic_std": 0.3082711263277982,
    "Rank IC": 0.10581321041170351,
    "rankic_std": 0.28799286286320974,
    "n_days": 936
  }
}
```

## 回写文件

- LOW_VOL_21D_OOS_100k_positions.json
- LOW_VOL_21D_OOS_200k_positions.json
- REGIME_INDEX_MOM_VOLFILTER_63D_OOS_100k_positions.json
- REGIME_INDEX_MOM_VOLFILTER_63D_OOS_200k_positions.json
- REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_OOS_100k_positions.json
- REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_OOS_200k_positions.json
- CTA_ETF_TREND_V1_OOS_positions.json
- CTA_ETF_TREND_V2_LOWVOL_OOS_positions.json
