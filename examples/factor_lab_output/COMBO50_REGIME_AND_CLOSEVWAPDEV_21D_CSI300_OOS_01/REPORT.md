# COMBO50_REGIME_AND_CLOSEVWAPDEV_21D_CSI300_OOS_01

## 冻结规格摘要
- 候选名: COMBO50_REGIME_AND_CLOSEVWAPDEV_21D_TOP10_EW
- 资金分账: 100k→50k/50k；200k→100k/100k；比例写死 50/50，禁止搜参
- 子账户1=Regime；子账户2=固定 LOW_CLOSE_VWAP_DEV（始终 F_A）
- 两子账户独立 COST_V1；禁止子账户间再平衡
- 总资产日收益 = (A1+A2)_t / (A1+A2)_{t-1} - 1
- F_A: `-1 * Mean(Abs($close / $vwap - 1), 21)`
- F_B: `$vwap / Ref($vwap, 21) - 1`（高分做多）
- Regime 窗口: 63；阈值: 0.0（写死）
- Regime: index_mom_63d >0 → 下一期 B，否则 A；首次/窗口缺失 → A
- 宇宙: CSI300 PIT；OOS 2023-01-03~2026-12-15
- COST_V1: 同日调仓；T Close / T+1 Open；各子账户 Top10 EW；21 日；lot100；lot_floor；5bp min5；印花税切点；滑点0
- 本包不做截面 IC/RankIC/分层
- Paper=NO；Live=NO；Forward 未改（见 run_meta）

## Gate 标准（机械）
- S1/S2 总组合 excess_100k/200k >0.10
- S3/S4 2025 yearly 总组合 excess >0
- S5/S6 sharpe≥0.20
- S7–S11 两子账户合计执行合规
- S12 bench missing=0
- S13 n_rebalance≥40
- S14 n_daily_returns=956
- S15 2025 yearly_n_days=243
- S16 两档总组合报告均生成
- S17 regime_decision_log 完整（无无原因 null）
- S18 两子账户报告完整

## Gate 结果（机械填写）
- status: FAIL
- veto_reasons: ['S1', 'S3', 'S4']
- checks: {"S1": false, "S2": true, "S3": false, "S4": false, "S5": true, "S6": true, "S7": true, "S8": true, "S9": true, "S10": true, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true, "S17": true, "S18": true}

## 关键数字
- annual_net_excess_100k: 0.09517425900937293
- annual_net_excess_200k: 0.10518957739533552
- yearly_net_excess_100k_2025: -0.05355651889282931
- yearly_net_excess_200k_2025: -0.03221576364297496
- sharpe_100k: 0.8238483394872561
- sharpe_200k: 0.8136106747982342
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
- yearly_net_excess_100k: {"2023": 0.17829864603836287, "2024": 0.09752037003260594, "2025": -0.05355651889282931, "2026": 0.13269825794202117}
- yearly_net_excess_200k: {"2023": 0.18728259091041566, "2024": 0.09853558423949393, "2025": -0.03221576364297496, "2026": 0.140694934543106}
- yearly_n_days_100k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}
- yearly_n_days_200k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}

## Regime 摘要（子账户1）
- switch_dates: ['2023-02-08', '2023-05-12', '2024-03-22', '2024-06-27', '2024-09-26', '2025-03-10', '2025-05-13', '2025-06-12', '2025-07-11', '2026-03-24', '2026-04-23', '2026-07-27']
- a_periods / b_periods: 23 / 23

## 覆盖率（只报告不进门）
- close_oos_coverage: 0.9986973180076628
- vwap_oos_coverage: 0.9986973180076628
- raw_open_oos_coverage: 0.9986973180076628
- raw_close_oos_coverage: 0.9986973180076628
- announcement_alignment: UNVERIFIED
- l2_field_count: 0

## 缺口
- announcement_alignment: 不可验证（标 UNVERIFIED，未做公告对齐审计）
