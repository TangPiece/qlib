# REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_HIST_2007_2016_01

## 包性质（硬声明）
- **非 OOS 资格重判；仅历史窗审计**
- 不套用「全窗>10% + 2025>0」；PASS 仅表示交付与执行合规
- Paper=NO；Live=NO；Forward 未改（见 run_meta / D7）

## 冻结规格摘要
- 候选名: REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_TOP10_EW
- F_A: `-1 * Mean(Abs($close / $vwap - 1), 21)`
- F_B: `$vwap / Ref($vwap, 21) - 1`（高分做多；vwap_t 非有限或 vwap_{t-21} 非有限/<=0 → 空）
- Regime 窗口: mom=63 / vol_short=63 / vol_long=252；mom阈值=0.0（写死）
- Regime: mom>0 且 vol63<vol252 → 下一期 B，否则 A；窗口缺失 → A
- 宇宙: CSI300 PIT；主窗 2007-01-04~2016-12-30（日历对齐首末交易日 2007-01-04~2016-12-30，共 2432 日）
- LOAD_START: 2005-01-04
- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；5bp min5；印花税成交日<2023-08-28 为 0.001（本窗全程）；滑点0
- 本包不做截面 IC/RankIC/分层；不做资金分账；禁止搜参
- 产物 portfolio_hist_* / excess_hist.json 为历史窗结果（非 OOS）

## Gate 标准（交付门 D1–D8，机械）
- D1 两档 portfolio_hist 报告生成
- D2 n_daily_returns == 主窗交易日数-1（日历核 expected=2431；主窗交易日=2432）
- D3 yearly_excess 含 2007…2016 共 10 年且无缺失年
- D4 lot_violations=0；fee_missing=0；negative_cash_days=0；non_t1_open=0
- D5 benchmark_missing_days=0
- D6 regime_decision_log 每调仓日含 mom/vol63/vol252/selected/missing；无无原因 null
- D7 forward_unchanged=true；paper/live=NO
- D8 REPORT 写明「非 OOS 资格重判；仅历史窗审计」

## Gate 结果（机械填写）
- status: PASS
- veto_reasons: []
- checks: {"D1": true, "D2": true, "D3": true, "D4": true, "D5": true, "D6": true, "D7": true, "D8": true}

## 关键数字（只报告，不进停止条件）
- annual_net_excess_100k: -0.08793883958720683
- annual_net_excess_200k: -0.08499991216662806
- sharpe_100k: -0.012158718278147011
- sharpe_200k: 0.012771929075881297
- switch_count: 25
- a_periods: 83
- b_periods: 33
- n_rebalance_days: 116
- n_daily_returns: 2431
- hist_calendar_days: 2432
- expected_n_daily: 2431
- lot_violations: 0
- fee_missing_count: 0
- negative_cash_days: 0
- non_t1_open_trades: 0
- tradable_target_ratio: 0.9887931034482759
- benchmark_missing_days: 0
- forward_unchanged: True
- paper: false
- live: false

## 分年年化净超额（2007–2016）
- yearly_net_excess_100k: {"2007": -1.008596597946234, "2008": 0.09413622477761596, "2009": -0.8078493651879874, "2010": 0.00958684480841454, "2011": -0.030124134148590387, "2012": -0.06718226128447147, "2013": 0.0033122578260325053, "2014": -0.1770605386701083, "2015": 0.32914452480982836, "2016": -0.1629616969151435}
- yearly_net_excess_200k: {"2007": -0.9689789432166322, "2008": 0.0701432005605589, "2009": -0.810520015138186, "2010": -0.0058853090540252895, "2011": -0.0323813150135559, "2012": -0.06741055302258392, "2013": 0.012531092737468441, "2014": -0.15973656356787713, "2015": 0.4248974409499362, "2016": -0.16298020035580696}
- yearly_n_days_100k: {"2007": 241, "2008": 246, "2009": 244, "2010": 242, "2011": 244, "2012": 243, "2013": 238, "2014": 245, "2015": 244, "2016": 244}
- yearly_n_days_200k: {"2007": 241, "2008": 246, "2009": 244, "2010": 242, "2011": 244, "2012": 243, "2013": 238, "2014": 245, "2015": 244, "2016": 244}

## Regime 摘要
- switch_dates: ['2007-10-17', '2007-12-14', '2009-02-03', '2009-09-02', '2009-12-08', '2010-02-05', '2010-08-16', '2010-11-23', '2011-02-28', '2011-05-31', '2012-05-15', '2012-06-13', '2013-11-06', '2014-01-06', '2014-04-11', '2014-05-14', '2014-06-13', '2014-07-14', '2014-08-12', '2014-12-16', '2015-12-28', '2016-01-27', '2016-05-04', '2016-07-05', '2016-09-01']
- A_period_return/excess: 0.20392317555936712 / -0.40933947167229356
- B_period_return/excess: -0.42794679924030465 / -0.42054410112334395

## 覆盖率（只报告不进门）
- close_hist_coverage: 0.9654095291353821
- vwap_hist_coverage: 0.9654095291353821
- raw_open_hist_coverage: 0.9654095291353821
- raw_close_hist_coverage: 0.9654095291353821
- announcement_alignment: UNVERIFIED
- l2_field_count: 0

## 缺口
- announcement_alignment: 不可验证（标 UNVERIFIED，未做公告对齐审计）
