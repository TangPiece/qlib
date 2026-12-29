# REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_REPRO_01

## 冻结规格摘要
- 候选名: REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_TOP10_EW
- F_A: `-1 * Mean(Abs($close / $vwap - 1), 21)`
- F_B: `$vwap / Ref($vwap, 21) - 1`（高分做多；vwap_t 非有限或 vwap_{t-21} 非有限/<=0 → 空）
- Regime 窗口: mom=63 / vol_short=63 / vol_long=252；mom阈值=0.0（写死）
- Regime: mom>0 且 vol63<vol252 → 下一期 B，否则 A；窗口缺失 → A
- 宇宙: CSI300 PIT；OOS 2023-01-03~2026-12-15
- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；5bp min5；印花税 2023-08-28 切点；滑点0
- 本包不做截面 IC/RankIC/分层；不做资金分账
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
- S17 regime_decision_log 含 mom/vol63/vol252/selected/missing；无无原因 null

## Gate 结果（机械填写）
- status: PASS
- veto_reasons: []
- checks: {"S1": true, "S2": true, "S3": true, "S4": true, "S5": true, "S6": true, "S7": true, "S8": true, "S9": true, "S10": true, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true, "S17": true}

## 关键数字
- annual_net_excess_100k: 0.1875023633249
- annual_net_excess_200k: 0.18309131448920812
- yearly_net_excess_100k_2025: 0.40777727617029025
- yearly_net_excess_200k_2025: 0.442536753306211
- sharpe_100k: 0.9518488232635982
- sharpe_200k: 0.8681610715139586
- switch_count: 12
- a_periods: 34
- b_periods: 12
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
- yearly_net_excess_100k: {"2023": 0.12786702298263775, "2024": 0.16001725084447327, "2025": 0.40777727617029025, "2026": 0.10625396372243501}
- yearly_net_excess_200k: {"2023": 0.10640508000416826, "2024": 0.1487770529794794, "2025": 0.442536753306211, "2026": 0.1000110998297048}
- yearly_n_days_100k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}
- yearly_n_days_200k: {"2023": 241, "2024": 242, "2025": 243, "2026": 230}

## Regime 摘要
- switch_dates: ['2023-02-08', '2023-05-12', '2024-05-28', '2024-06-27', '2025-02-07', '2025-03-10', '2025-05-13', '2025-06-12', '2025-07-11', '2025-11-14', '2026-01-15', '2026-03-24']
- A_period_return/excess: 0.46409181872733885 / 0.44963675093962996
- B_period_return/excess: 0.34022033931620177 / 0.328245528559425

## 覆盖率（只报告不进门）
- close_oos_coverage: 0.9986973180076628
- vwap_oos_coverage: 0.9986973180076628
- raw_open_oos_coverage: 0.9986973180076628
- raw_close_oos_coverage: 0.9986973180076628
- announcement_alignment: UNVERIFIED
- l2_field_count: 0

## 缺口
- announcement_alignment: 不可验证（标 UNVERIFIED，未做公告对齐审计）

## 复现对照

- compare_status: MATCH
- 对照对象: 同规则 OOS_01 归档数字；本包不覆盖 OOS_01
- 容差: 数值绝对差 <= 1e-9；整数项必须相等
- 最大绝对差: 0.0
- 超差字段: 无
- annual_net_excess_100k: 0.1875023633249
- annual_net_excess_200k: 0.18309131448920812
- sharpe_100k: 0.9518488232635982
- sharpe_200k: 0.8681610715139586
- Forward 未改: True
- 原包目录哈希未变: True

## 裁决归档

- 归档名: REGIME_INDEX_MOM_VOLFILTER_REPRODUCTION_V1
- 裁决: EXACT_REPRODUCTION_PASS / REPRODUCTION_PASS
- 含义: 历史 OOS 成交回测与原包 29 项精确一致。不是新的截面 IC、不是相对 MOM12-1 的增量证明、也不是未来有效性证明。
- 原始策略规则: FROZEN
- 原 OOS_01 包: 保留，未修改
- 新增 IC: NOT RUN
- 新增 MOM12-1 增量: 不因本次复现宣称通过
- Paper=NO；Live=NO；Forward=WAITING
- 本轮结束。不授权启动 Paper、Live 或 Forward。后续研究须另立任务，不得改这套已冻结规则。
