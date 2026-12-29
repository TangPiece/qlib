# STOCK_CASH_MOM126_VOL21_MOM126_RANGE_CSI300_2017_2026_02

## 规格
- F_MOM126: `$close/Ref($close,126)-1`。close_t 非有限，或 126 个交易日前 close 非有限或<=0，因子为空。i<126 不用窗前价格。高分做多。
- F_RANGE: `-1*Mean(($high-$low)/$close,21)`。当日 close 非有限或<=0，或 high/low 非有限，则该日 range 为空；21 日窗口有效值少于 15，因子为空。高分做多。
- Regime：index_mom_126d = close(i)/close(i-126)-1；index_vol_21d / index_vol_252d 为以 T 为末端的 21/252 个日收益样本标准差 ddof=1。
- 三个字段都有效且 mom126 < -0.05 且 vol21 > vol252：cash。T+1 卖出可卖持仓，不买入。
- 否则三个字段都有效且 mom126 > 0：strong_trend，F_MOM126 Top10。
- 否则 defensive，F_RANGE Top10。i<252 或任一字段非有限：defensive 且 regime_window_missing=true，不得因部分字段像空仓就空仓。
- 研究窗 2017-01-03~2026-12-15。IS 2017-01-03~2021-12-31 只报告。OOS 2022-01-04~2026-12-15。
- 调仓索引 0,21,42,...。T Close 信号，T+1 Open 成交。首次成交 2017-01-04。持有到 2026-12-15 收盘。
- 目标金额 = 调仓前权益/10。不足 10 只不把权重加给其他股票。整手 100，floor 为 0 则 lot_floor。
- 卖出：不在新 Top10 的持仓，选中因子升序；因子为空按代码升序并先卖。买入：因子降序。
- 费用：佣金买卖 5bp 最低 5 元；印花税成交日早于 2023-08-28 为 0.001，当日及之后 0.0005；滑点 0。
- 股票池为 csi300.txt 的 T 日 PIT。指数为 sh000300 close。价格从 2017-01-03 起读，因子用窗内 shift。
- E 不适用，因为本包无 ETF，不读取 ETF parquet。
- Paper=NO。Live=NO。Forward 未改。used_2007_2016=false。
- 公告日 UNVERIFIED，不参与停止。

## Gate
- gate: STOCK_CASH_MOM126_VOL21_MOM126_RANGE_CSI300_2017_2026_02
- status: FAIL
- veto_triggered: true
- veto_reasons: ["S1", "S2", "S3", "S4", "S8", "S11", "S12"]
- forward_unchanged: true
- S1: pass=false value=0.02502005083503156
- S2: pass=false value=0.043520780504801904
- S3: pass=false value=0.032344450404008684
- S4: pass=false value=0.04404901000091355
- S5: pass=true value={"100k": 0.18996487750563085, "200k": 0.19054509761737537}
- S6: pass=true value={"100k": 0.10333971510867612, "200k": 0.10191754094122618}
- S7: pass=true value={"2018_both_positive": true, "2022_both_positive": true}
- S8: pass=false value={"count": 0, "years": []}
- S9: pass=true value=0.30550120317465274
- S10: pass=true value=0.36225487744069684
- S11: pass=false value=0.06528486452210377
- S12: pass=false value=0.13551345546195226
- S13: pass=true value=0
- S14: pass=true value=0
- S15: pass=true value=0
- S16: pass=true value=0
- S17: pass=true value={"100k": 0.008849557522123894, "200k": 0.008626410086264101}
- S18: pass=true value=0
- S19: pass=true value=115
- S20: pass=true value=57
- S21: pass=true value=2415
- S22: pass=true value=1199
- S23: pass=true value={"research": "ok", "oos": "ok"}
- S24: pass=true value={"n_decisions": 115, "window_missing": 12, "i_lt_252": 12, "violations": []}
- S25: pass=true value={"used_2007_2016": false, "l2_field_count": 0, "etf_used": false, "fundamentals_used": false, "asset_turnover_used": false, "parquet_opens": [], "load_start": "2017-01-03"}

## 关键数字
- research_index_annual_return: 0.018693
- research_annual_net_excess_100k: 0.025020
- research_annual_net_excess_200k: 0.043521
- oos_index_annual_return: -0.043843
- oos_annual_net_excess_100k: 0.032344
- oos_annual_net_excess_200k: 0.044049
- sharpe_research_100k: 0.305501
- sharpe_research_200k: 0.362255
- sharpe_oos_100k: 0.065285
- sharpe_oos_200k: 0.135513
- research_net_excess_gt_010_100k: false
- research_net_excess_gt_010_200k: false
- daily_excess_mean_100k: 0.000122
- daily_excess_mean_200k: 0.000232
- information_ratio_100k: 0.165323
- information_ratio_200k: 0.273598
- excess_max_drawdown_100k: -0.406481
- excess_max_drawdown_200k: -0.397892
- final_asset_100k: 150684.460997
- final_asset_200k: 356637.609778
- annual_turnover_100k: 524.865364
- annual_turnover_200k: 579.971821
- account_max_drawdown_100k: -0.345726
- account_max_drawdown_200k: -0.361799
- n_rebalance_full: 115
- n_rebalance_oos: 57
- n_daily_returns_full: 2415
- n_daily_returns_oos: 1199
- benchmark_missing_days: 0
- lot_violations: 0
- fee_missing_count: 0
- negative_cash_days: 0
- non_t1_open_trades: 0
- 目标不可交易占比口径：计划买入是非空仓 Top10 的每一只，计划卖出是不在新 Top10 的持仓；空仓的“不买入”不计入。两档都要 <=0.05。 100k=0.008850 (13/1469)，200k=0.008626 (13/1507)。
- OOS initial_cash 是 OOS 首个日收益前的账户权益。100k=159208.825097，200k=356289.084225。

## 分年净超额
- 2017: 100k -0.225412 / 200k -0.228490 / n_days 243
- 2018: 100k 0.189965 / 200k 0.190545 / n_days 243
- 2019: 100k -0.035776 / 200k 0.011689 / n_days 244
- 2020: 100k -0.172106 / 200k -0.016146 / n_days 243
- 2021: 100k 0.237501 / 200k 0.182855 / n_days 243
- 2022: 100k 0.103340 / 200k 0.101918 / n_days 242
- 2023: 100k 0.221304 / 200k 0.204572 / n_days 242
- 2024: 100k -0.159339 / 200k -0.180392 / n_days 242
- 2025: 100k -0.042406 / 200k 0.189904 / n_days 243
- 2026: 100k 0.001051 / 200k -0.075348 / n_days 230
- 牛市年两档同正: 0 年，年份 无
- 2018: 100k 0.189965 / 200k 0.190545
- 2022: 100k 0.103340 / 200k 0.101918

## 三状态
- state_counts: strong_trend 51，defensive 49，cash 15
- switch_count: 25
- 空仓期数: 5
- 窗口不足调仓日: 12
空仓出现 15 个调仓日、5 期。
- strong_trend 期收益 100k/200k: -0.004807 / 0.170798
- defensive 期收益 100k/200k: 0.565863 / 0.580588
- cash 期收益 100k/200k: -0.033042 / -0.036400
- strong_trend 期超额 100k/200k: 0.059276 / 0.234881
- defensive 期超额 100k/200k: 0.008172 / 0.022897
- cash 期超额 100k/200k: 0.147809 / 0.144451

## IS（只报告，不参与 Gate）
- is_annual_net_excess_100k: 0.016813
- is_annual_net_excess_200k: 0.042759

## 覆盖与限制
- close_research_coverage: 0.989779
- close_oos_coverage: 0.998821
- raw_open_research_coverage: 0.989779
- raw_open_oos_coverage: 0.998821
- raw_close_research_coverage: 0.989779
- raw_close_oos_coverage: 0.998821
- announcement_alignment: UNVERIFIED
- l2_field_count: 0
- unparsed_membership_lines: 0
- etf_used: false
- used_2007_2016: false
- Paper=NO
- Live=NO
- Forward 未改: true

