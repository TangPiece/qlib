# SWITCH_TRACK_63D_CLOSEVWAPDEV_VWAPMOM_CSI300_OOS_01

## 冻结规格摘要
- 候选名: SWITCH_TRACK_63D_CLOSEVWAPDEV_VWAPMOM_TOP10_EW
- F_A: `-1 * Mean(Abs($close / $vwap - 1), 21)`
- F_B: `$vwap / Ref($vwap, 21) - 1`
- 切换窗口: 63；阈值: 无（写死比较规则）
- 切换: 双影子 63 日累计收益比较；shadowA>=shadowB → A，否则 B；首次/窗口缺失 → A
- 宇宙: CSI300 PIT；OOS 2023-01-03~2026-12-15
- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；5bp min5；印花税 2023-08-28 切点；滑点0
- 本包不做截面 IC/RankIC/分层；不跑 LEAN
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
- S17 switch_decision_log 字段齐全且无无原因 null

## Gate 结果（机械填写）
- status: FAIL
- veto_reasons: ['S1', 'S2', 'S3']
- checks: {"S1": false, "S2": false, "S3": false, "S4": true, "S5": true, "S6": true, "S7": true, "S8": true, "S9": true, "S10": true, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true, "S17": true}

## 关键数字
- annual_net_excess_100k: 0.03319784826610883
- annual_net_excess_200k: 0.041257748562159025
- yearly_net_excess_100k_2025: -0.07358818738556283
- yearly_net_excess_200k_2025: 0.032134490570008056
- sharpe_100k: 0.3105852992104794
- sharpe_200k: 0.321227243249505
- switch_count: 8
- a_periods: 34
- b_periods: 12
- first/last switch: 2023-04-10 / 2026-07-27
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
- yearly_net_excess_100k: {"2023": 0.10808757121755086, "2024": 0.058680408984844945, "2025": -0.07358818738556283, "2026": 0.02474737294480256}
- yearly_net_excess_200k: {"2023": 0.0914803637317374, "2024": 0.050530006293171725, "2025": 0.032134490570008056, "2026": -0.008807408504845737}
- yearly_n_days_100k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}
- yearly_n_days_200k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}

## 切换摘要
- switch_dates: ['2023-04-10', '2023-05-12', '2024-12-02', '2024-12-31', '2025-08-11', '2026-04-23', '2026-05-27', '2026-07-27']
- A_period_return/excess_100k: 0.5123676892888334 / 0.5471962746093959
- B_period_return/excess_100k: -0.23230765099211037 / -0.2959559932782111
- A_period_return/excess_200k: 0.5298927854847684 / 0.5647213708053309
- B_period_return/excess_200k: -0.21855019115342034 / -0.28219853343952106

## 覆盖率（只报告不进门）
- close_oos_coverage: 0.9986973180076628
- vwap_oos_coverage: 0.9986973180076628
- raw_open_oos_coverage: 0.9986973180076628
- raw_close_oos_coverage: 0.9986973180076628
- announcement_alignment: UNVERIFIED
- l2_field_count: 0

## 缺口
- announcement_alignment: 不可验证（标 UNVERIFIED，未做公告对齐审计）
