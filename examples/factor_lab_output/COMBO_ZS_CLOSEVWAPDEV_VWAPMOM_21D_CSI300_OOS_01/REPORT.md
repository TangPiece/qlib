# COMBO_ZS_CLOSEVWAPDEV_VWAPMOM_21D_CSI300_OOS_01

## 冻结规格摘要
- 组合名: COMBO_ZS_CLOSEVWAPDEV_VWAPMOM_21D_TOP10_EW
- F_A: `-1 * Mean(Abs($close / $vwap - 1), 21)`
- F_B: `$vwap / Ref($vwap, 21) - 1`
- 权重: 0.5 / 0.5（写死）
- 组合规则: 双因子均非空 → 截面 zscore(ddof=1) → S=0.5*z_FA+0.5*z_FB → Top10；截面无效(n<100或std无效)不调仓、沿用上期并记 insufficient；首次无效全现金
- 宇宙: CSI300 PIT；IS 2017-01-03~2022-12-30（只报告）；OOS 2023-01-03~2026-12-15
- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；5bp min5；印花税 2023-08-28 切点；滑点0
- 本包不做截面 IC/RankIC/分层进 Gate；不跑 LEAN
- Paper=NO；Live=NO；Forward 未改（见 run_meta）

## Gate 标准（机械）
- S1/S2 annual_net_excess_100k/200k >0.10
- S3/S4 2025 yearly_net_excess_100k/200k >0
- S5/S6 sharpe≥0.20
- S7 lot_violations=0
- S8 fee_missing=0
- S9 negative_cash_days=0
- S10 non_t1_open=0
- S11 untradable/target≤0.05
- S12 bench missing=0
- S13 n_rebalance≥40
- S14 n_daily_returns=956
- S15 2025 yearly_n_days=243
- S16 两档报告均生成
- S17 调仓日截面人数为数值无无原因 null；不足日记 insufficient
- S18 combo_weight_fa=0.5 且 combo_weight_fb=0.5

## Gate 结果（机械填写）
- status: FAIL
- veto_reasons: ['S1', 'S2', 'S3']
- checks: {"S1": false, "S2": false, "S3": false, "S4": true, "S5": true, "S6": true, "S7": true, "S8": true, "S9": true, "S10": true, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true, "S17": true, "S18": true}

## 关键数字
- annual_net_excess_100k: 0.04374372637320989
- annual_net_excess_200k: 0.07845073157781846
- yearly_net_excess_100k_2025: -0.12997308055669432
- yearly_net_excess_200k_2025: 0.012886829715657022
- sharpe_100k: 0.3474069767625818
- sharpe_200k: 0.4678680547791354
- combo_cross_section_min/max/mean: 295/300/299.1128526645768
- insufficient_count: 0
- combo_weight_fa/fb: 0.5/0.5
- s_std_mean: 0.6237611466352914
- fa_fb_zscore_corr_mean: -0.17906239404255905
- s_fa_spearman_mean: 0.6418726214868056
- s_fb_spearman_mean: 0.6405842551293941
- n_rebalance_days: 46
- n_daily_returns: 956
- yearly_n_days_2025: 243
- lot_violations: 0
- fee_missing_count: 0
- negative_cash_days: 0
- non_t1_open_trades: 0
- tradable_target_ratio: 1.0
- benchmark_missing_days: 0
- forward_unchanged: True

## 分年年化净超额
- yearly_net_excess_100k: {"2023": -0.008360276949768819, "2024": 0.20529324943113392, "2025": -0.12997308055669432, "2026": 0.12508857564048392}
- yearly_net_excess_200k: {"2023": -0.019290692129542486, "2024": 0.21844332174396763, "2025": 0.012886829715657022, "2026": 0.12888602918539727}
- yearly_n_days_100k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}
- yearly_n_days_200k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}

## 覆盖率（只报告不进门）
- close_oos_coverage: 0.9986973180076628
- open_oos_coverage: 0.9986973180076628
- vwap_oos_coverage: 0.9986973180076628
- raw_open_oos_coverage: 0.9986973180076628
- raw_close_oos_coverage: 0.9986973180076628
- announcement_alignment: UNVERIFIED
- l2_field_count: 0

## 缺口
- announcement_alignment: 不可验证（标 UNVERIFIED，未做公告对齐审计）
- 本包不做截面 IC/RankIC/分层（相关字段填 null）
