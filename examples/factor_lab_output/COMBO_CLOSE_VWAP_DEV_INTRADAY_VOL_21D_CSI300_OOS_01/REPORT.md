# COMBO_CLOSE_VWAP_DEV_INTRADAY_VOL_21D_CSI300_OOS_01

## 冻结规格摘要
- 组合名: COMBO_CLOSE_VWAP_DEV_INTRADAY_VOL_21D_TOP10_EW
- F1: `-1 * Mean(Abs($close / $vwap - 1), 21)`
- F2: `-1 * Std($close / $open - 1, 21)`
- 权重: 0.5 / 0.5（写死）
- 组合规则: 双因子均非空 → 截面 zscore(ddof=1) → S=0.5*z1+0.5*z2 → Top10；截面无效(n<100或std无效)不调仓、沿用上期；首次无效全现金
- 宇宙: CSI300 PIT；IS 2017-01-03~2022-12-30（只报告）；OOS 2023-01-03~2026-12-15
- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；5bp min5；印花税 2023-08-28 切点；滑点0
- Paper=NO；Live=NO；Forward 未改（见 run_meta）

## Gate 标准（机械）
- S1 RankIC_mean_h21>0
- S2 RankIC NW t≥2 (lag=21)
- S3 IC_mean_h21>0
- S4 layer g5-g1>0
- S5/S6 annual_net_excess_100k/200k >0.10
- S7/S8 sharpe≥0.20
- S9 lot_violations=0
- S10 fee_missing=0
- S11 negative_cash_days=0
- S12 non_t1_open=0
- S13 untradable/target≤0.05
- S14 bench missing=0
- S15 n_rebalance≥40
- S16 h21 n_days≥500
- S17 100k 档 2025 年度年化净超额 >0
- S18 200k 档 2025 年度年化净超额 >0

## Gate 结果（机械填写）
- status: FAIL
- veto_reasons: ['S17', 'S18']
- checks: {"S1": true, "S2": true, "S3": true, "S4": true, "S5": true, "S6": true, "S7": true, "S8": true, "S9": true, "S10": true, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true, "S17": false, "S18": false}

## 关键数字
- h21_rankic_mean: 0.1102963096136015
- h21_rankic_nw_t: 3.1664372508939964
- h21_ic_mean: 0.048865429858931414
- layer_g5_minus_g1: 0.00797350126601571
- h21_rankic_n_days: 936
- combo_cross_section_min/max/mean: 295/300/299.5015673981191
- annual_net_excess_100k: 0.12811487470782845
- annual_net_excess_200k: 0.12966749536485045
- sharpe_100k: 1.0981557283566468
- sharpe_200k: 1.0846507919862935
- n_rebalance_days: 46
- skipped_rebalance_days: 0
- lot_violations: 0
- fee_missing_count: 0
- negative_cash_days: 0
- non_t1_open_trades: 0
- tradable_target_ratio: 1.0
- benchmark_missing_days: 0
- forward_unchanged: True

## 分年年化净超额
- yearly_net_excess_100k: {"2023": 0.18806970621798413, "2024": 0.21128460629390888, "2025": -0.14149677074043598, "2026": 0.24339884994634142}
- yearly_net_excess_200k: {"2023": 0.18923875485597086, "2024": 0.22019256224974493, "2025": -0.1455464647744562, "2026": 0.245368494883634}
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
