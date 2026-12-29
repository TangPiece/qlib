# REGIME_INDEX_MOM_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01

## 冻结规格摘要
- 候选名: REGIME_INDEX_MOM_VWAPMOM_CLOSEVWAPDEV_63D_TOP10_EW
- F_A: `-1 * Mean(Abs($close / $vwap - 1), 21)`
- F_B: `$vwap / Ref($vwap, 21) - 1`（高分做多；vwap_t 非有限或 vwap_{t-21} 非有限/<=0 → 空）
- Regime 窗口: 63；阈值: 0.0（写死）
- Regime: index_mom_63d >0 → 下一期 B，否则 A；首次/窗口缺失 → A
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
- S17 regime_decision_log 字段完整且无无原因 null

## Gate 结果（机械填写）
- status: FAIL
- veto_reasons: ['S1']
- checks: {"S1": false, "S2": true, "S3": true, "S4": true, "S5": true, "S6": true, "S7": true, "S8": true, "S9": true, "S10": true, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true, "S17": true}

## 关键数字
- annual_net_excess_100k: 0.06419210086982075
- annual_net_excess_200k: 0.10900562570117356
- yearly_net_excess_100k_2025: 0.12108925723448638
- yearly_net_excess_200k_2025: 0.310729738670235
- sharpe_100k: 0.42227851436065933
- sharpe_200k: 0.5300858225228634
- switch_count: 12
- a_periods: 23
- b_periods: 23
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
- yearly_net_excess_100k: {"2023": 0.12786702298263775, "2024": -0.07043310528537172, "2025": 0.12108925723448638, "2026": 0.06870535003368006}
- yearly_net_excess_200k: {"2023": 0.10640508000416826, "2024": -0.04461385601299983, "2025": 0.310729738670235, "2026": 0.09177975409684513}
- yearly_n_days_100k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}
- yearly_n_days_200k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}

## Regime 摘要
- switch_dates: ['2023-02-08', '2023-05-12', '2024-03-22', '2024-06-27', '2024-09-26', '2025-03-10', '2025-05-13', '2025-06-12', '2025-07-11', '2026-03-24', '2026-04-23', '2026-07-27']
- A_period_return/excess: 0.2630933510466329 / 0.36337065871021534
- B_period_return/excess: 0.027510051611569164 / -0.11351149201518496

## 覆盖率（只报告不进门）
- close_oos_coverage: 0.9986973180076628
- vwap_oos_coverage: 0.9986973180076628
- raw_open_oos_coverage: 0.9986973180076628
- raw_close_oos_coverage: 0.9986973180076628
- announcement_alignment: UNVERIFIED
- l2_field_count: 0

## 缺口
- announcement_alignment: 不可验证（标 UNVERIFIED，未做公告对齐审计）
