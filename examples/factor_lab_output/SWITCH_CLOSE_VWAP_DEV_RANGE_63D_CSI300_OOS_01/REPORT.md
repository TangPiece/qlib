# SWITCH_CLOSE_VWAP_DEV_RANGE_63D_CSI300_OOS_01

## 冻结规格摘要
- 候选名: SWITCH_CLOSE_VWAP_DEV_RANGE_63D_TOP10_EW
- F_A: `-1 * Mean(Abs($close / $vwap - 1), 21)`
- F_B: `-1 * Mean(($high - $low) / $close, 21)`
- 切换窗口: 63；阈值: 0.0（写死）
- 切换: 影子 A 63 日复利超额 >0 → 下一期 A，否则 B；首次/窗口缺失 → A
- 宇宙: CSI300 PIT；OOS 2023-01-03~2026-12-15
- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；5bp min5；印花税 2023-08-28 切点；滑点0
- 本包不做截面 IC/RankIC/分层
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

## Gate 结果（机械填写）
- status: FAIL
- veto_reasons: ['S3', 'S4']
- checks: {"S1": true, "S2": true, "S3": false, "S4": false, "S5": true, "S6": true, "S7": true, "S8": true, "S9": true, "S10": true, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true}

## 关键数字
- annual_net_excess_100k: 0.121133472231433
- annual_net_excess_200k: 0.12168012598879452
- yearly_net_excess_100k_2025: -0.13084063654488065
- yearly_net_excess_200k_2025: -0.1364840469276447
- sharpe_100k: 1.0294623539259629
- sharpe_200k: 1.0069118353753816
- switch_count: 8
- a_periods: 35
- b_periods: 11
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
- yearly_net_excess_100k: {"2023": 0.24684330551551437, "2024": 0.2171379765062793, "2025": -0.13084063654488065, "2026": 0.14217651298918832}
- yearly_net_excess_200k: {"2023": 0.24816418292259668, "2024": 0.22323424089905375, "2025": -0.1364840469276447, "2026": 0.14395546337827458}
- yearly_n_days_100k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}
- yearly_n_days_200k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}

## 切换摘要
- switch_dates: ['2024-04-24', '2024-05-28', '2024-11-01', '2024-12-31', '2025-09-09', '2026-03-24', '2026-05-27', '2026-07-27']
- A_period_return/excess: 0.5373195067384668 / 0.5126043962043882
- B_period_return/excess: 0.02752578147248741 / 0.02568345018232243

## 覆盖率（只报告不进门）
- close_oos_coverage: 0.9986973180076628
- vwap_oos_coverage: 0.9986973180076628
- high_oos_coverage: 0.9986973180076628
- low_oos_coverage: 0.9986973180076628
- raw_open_oos_coverage: 0.9986973180076628
- raw_close_oos_coverage: 0.9986973180076628
- announcement_alignment: UNVERIFIED
- l2_field_count: 0

## 缺口
- announcement_alignment: 不可验证（标 UNVERIFIED，未做公告对齐审计）
