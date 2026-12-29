# LOW_OPEN_VWAP_DEV_21D_CSI300_OOS_01

## 冻结规格摘要
- 候选名: LOW_OPEN_VWAP_DEV_21D_TOP10_EW
- 表达式: `-1 * Mean(Abs($open / $vwap - 1), 21)`
- 方向: 高分做多（过去 21 日开盘价相对 VWAP 绝对偏离均值越低，因子越高）
- 置空: dev_t=Abs(open_t/vwap_t-1)；open_t 非有限或 vwap_t 非有限或 <=0 → dev 空；factor=-1*Mean(dev,21)；窗口有效 dev <15 → 因子空
- 宇宙: CSI300 PIT；IS 2017-01-03~2022-12-30；OOS 2023-01-03~2026-12-15
- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor 不重分配
- Paper=NO；Live=NO；Forward 未改（见 run_meta）

## Gate 标准（机械）
- S1 RankIC_mean_h21>0
- S2 RankIC NW t≥2
- S3 IC_mean_h21>0
- S4 layer_g5-g1>0
- S5/S6 annual_net_excess_100k/200k>0.10
- S7/S8 sharpe≥0.20
- S9 lot_violations=0
- S10 fee_missing=0
- S11 negative_cash_days=0
- S12 non_t1_open=0
- S13 untradable/target≤0.05
- S14 bench missing=0
- S15 n_rebalance≥40
- S16 h21 n_days≥500

## Gate 结果（机械填写）
- status: FAIL
- veto_reasons: ['S5', 'S6']
- checks: {"S1": true, "S2": true, "S3": true, "S4": true, "S5": false, "S6": false, "S7": true, "S8": true, "S9": true, "S10": true, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true}

## 关键数字
- h21_rankic_mean: 0.10844790142405325
- h21_rankic_nw_t: 3.4852370023868606
- h21_ic_mean: 0.04911536912685369
- layer_g5_minus_g1: 0.008519923821768
- h21_rankic_n_days: 936
- annual_net_excess_100k: 0.06345818512971446
- annual_net_excess_200k: 0.063833062429685
- sharpe_100k: 0.5831859263715619
- sharpe_200k: 0.5704173503626921
- account_max_drawdown_100k: -0.17967480332137442
- account_max_drawdown_200k: -0.1889400209851374
- n_rebalance_days: 46
- n_daily_returns: 956
- lot_violations: 0
- fee_missing_count: 0
- negative_cash_days: 0
- non_t1_open_trades: 0
- tradable_target_ratio: 1.0
- benchmark_missing_days: 0
- forward_unchanged: True

## 覆盖率（只报告不进门）
- open_oos_coverage: 0.9986973180076628
- vwap_oos_coverage: 0.9986973180076628
- raw_open_oos_coverage: 0.9986973180076628
- raw_close_oos_coverage: 0.9986973180076628
- announcement_alignment: UNVERIFIED
- l2_field_count: 0

## 缺口
- announcement_alignment: 不可验证（标 UNVERIFIED，未做公告对齐审计）
