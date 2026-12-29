# LOW_AMIHUD_21D_CSI300_OOS_01

## 冻结规格摘要
- 候选名: LOW_AMIHUD_21D_TOP10_EW
- 表达式: `-1 * Mean(Abs($close / Ref($close, 1) - 1) / $amount, 21)`
- 方向: 高分做多（过去 21 日 Amihud 非流动性均值越低，因子越高）
- 置空: r_t=close_t/close_{t-1}-1；close_t 非有限或 close_{t-1} 非有限或 <=0 → r 空；amihud_t=Abs(r_t)/amount_t；amount 非有限或 <=0 或 r 空 → amihud 空；factor=-1*Mean(amihud,21)；窗口有效 amihud <15 → 因子空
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
- veto_reasons: ['S2', 'S5', 'S6', 'S7', 'S8']
- checks: {"S1": true, "S2": false, "S3": true, "S4": true, "S5": false, "S6": false, "S7": false, "S8": false, "S9": true, "S10": true, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true}

## 关键数字
- h21_rankic_mean: 0.010438979160092872
- h21_rankic_nw_t: 0.6076620594044283
- h21_ic_mean: 0.004128959866555193
- layer_g5_minus_g1: 0.0024366134048784973
- h21_rankic_n_days: 936
- annual_net_excess_100k: -0.03679415728257429
- annual_net_excess_200k: -0.04345562475930831
- sharpe_100k: -0.22443738907372776
- sharpe_200k: -0.1684070100180916
- account_max_drawdown_100k: -0.20110511275533705
- account_max_drawdown_200k: -0.2804393027397005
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
- close_is_coverage: 0.9839296321681517
- close_oos_coverage: 0.9986973180076628
- amount_is_coverage: 0.9839296321681517
- amount_oos_coverage: 0.9986973180076628
- raw_open_oos_coverage: 0.9986973180076628
- raw_close_oos_coverage: 0.9986973180076628
- announcement_alignment: UNVERIFIED
- l2_field_count: 0
