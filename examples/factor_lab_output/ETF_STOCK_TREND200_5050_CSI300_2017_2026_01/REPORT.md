# ETF_STOCK_TREND200_5050_CSI300_2017_2026_01

## 冻结规格摘要
- 候选名: ETF_STOCK_TREND200_5050_TOP10_PLUS_510300
- 股票因子: `-1*Mean(Abs($close/$vwap-1),21)`；高分做多；并列代码升序；最多 10 只，每只权重 5%
- 风险开启: 50% 股票 + 50% 510300.SH；防御: 100% 511010.SH
- Regime: index_mom_200d=sh000300_close(T)/sh000300_close(T-200)-1；>0 风险开启，否则防御
- 指数 200 日只在研究窗交易日上回溯；不足 200 日或价格无效 → 防御 + regime_window_missing
- 研究窗 2017-01-03~2026-12-11；IS 2017-01-03~2021-12-31（只报告）；OOS 2022-01-04~2026-12-11（进门）
- 调仓：研究窗索引 0,21,42,...；T Close / T+1 Open；首成 2017-01-04；持有至 2026-12-11
- 股票 raw_open=$open/$factor；ETF 用前复权 parquet open/close，未再除 Qlib $factor
- 股票费用 COST_V1；ETF 佣金 5bp 最低 5 元，印花税 0，滑点 0；lot 100；lot_floor；先卖后买
- 资金 100k 与 200k。超额基准是 sh000300，不是 510300 本身
- 禁止 l2_ / 财务 / asset_turnover；不在 ETF 上算截面 IC；used_2007_2016=false
- Paper=NO；Live=NO；Forward 未改（见 run_meta）

## Gate 标准（机械 E1–E4 与 S1–S23）
- E1 两只 ETF 的 open/close/vol 研究窗有限覆盖均>=0.99
- E2 相对研究窗 Qlib 交易日 missing=0 且 extra=0
- E3 两只 ETF 在 T+1 执行日 open>0、close>0、vol>0 的比例均>=0.99
- E4 字段存在，成交价与 parquet open/close 一致，未再除 Qlib $factor
- S1/S2 全窗年化净超额>0.10；S3/S4 OOS 年化净超额>0.10
- S5 2018 两档>=-0.05；S6 2022 两档>=-0.05
- S7 2018 与 2022 至少一年两档均>0
- S8 牛市年 {2017,2019,2020,2024,2025} 至少 3 年两档均>0
- S9–S12 全窗与 OOS 的两档 Sharpe>=0.20
- S13 lot_violations=0；S14 fee_missing=0；S15 negative_cash=0
- S16 non_t1_open_trades=0；S17 目标不可成交比例<=5%；S18 benchmark_missing=0
- S19 全窗 n_rebalance>=100；S20 OOS n_rebalance>=40
- S21 七份研究 JSON 完整；S22 决策日志与规则一致；S23 used_2007_2016=false

## Gate 结果
- status: FAIL
- veto_reasons: ['S1', 'S2', 'S3', 'S4', 'S8', 'S9', 'S10']
- checks: {"E1": true, "E2": true, "E3": true, "E4": true, "S1": false, "S2": false, "S3": false, "S4": false, "S5": true, "S6": true, "S7": true, "S8": false, "S9": false, "S10": false, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true, "S17": true, "S18": true, "S19": true, "S20": true, "S21": true, "S22": true, "S23": true}

## 关键数字
- research_excess_100k: -0.015130656764547723
- research_excess_200k: -0.01374058433802805
- oos_excess_100k: 0.07266264654645183
- oos_excess_200k: 0.07190897310819355
- sharpe_research_100k/200k: 0.08476553892096723 / 0.09929859506058525
- sharpe_oos_100k/200k: 0.4232903222750398 / 0.3995326270949688
- risk_on_periods / defensive_periods / missing: 58 / 57 / 10
- switch_count: 14
- n_rebalance_full/oos: 115 / 57
- n_daily_full/oos: 2413 / 1197
- bear_years_2018_2022: {"2018": {"100k": 0.14874406113063232, "200k": 0.15007161422570492}, "2022": {"100k": 0.24473783902627755, "200k": 0.24439654931552712}}
- bull_years_summary: {"2017": {"100k": -0.25104337053823966, "200k": -0.25118788191777974}, "2019": {"100k": -0.3705610283584859, "200k": -0.36883477764609274}, "2020": {"100k": -0.1975952416654725, "200k": -0.18508945511478236}, "2024": {"100k": -0.09750031583099927, "200k": -0.09640560140636634}, "2025": {"100k": -0.07578260138091197, "200k": -0.08382149626513469}}
- bull_both_pos_years: 0
- lot_violations: 0
- fee_missing_count: 0
- negative_cash_days: 0
- non_t1_open_trades: 0
- tradable_target_ratio: 1.0
- benchmark_missing_days: 0
- etf_stamp_tax: 0.0
- used_2007_2016: False
- forward_unchanged: True

## 分年年化净超额（2017–2026；无 2007–2016）
- yearly_net_excess_100k: {"2017": -0.25104337053823966, "2018": 0.14874406113063232, "2019": -0.3705610283584859, "2020": -0.1975952416654725, "2021": 0.020398085085281847, "2022": 0.24473783902627755, "2023": 0.09482994208231865, "2024": -0.09750031583099927, "2025": -0.07578260138091197, "2026": 0.13672268028886236}
- yearly_net_excess_200k: {"2017": -0.25118788191777974, "2018": 0.15007161422570492, "2019": -0.36883477764609274, "2020": -0.18508945511478236, "2021": 0.023142568826224563, "2022": 0.24439654931552712, "2023": 0.09934521816654607, "2024": -0.09640560140636634, "2025": -0.08382149626513469, "2026": 0.1350223882694479}

## IS（只报告不进门）
- is_excess_100k: -0.10496241734770351
- is_excess_200k: -0.10155969022355193

## ETF 数据
- E1/E2/E3/E4: True / True / True / True
- divided_by_qlib_factor: False
- price_identity_ok: True
- 510300.SH: missing=0 extra=0 cov={"open": 1.0, "close": 1.0, "vol": 1.0} t1=1.0
- 511010.SH: missing=0 extra=0 cov={"open": 1.0, "close": 1.0, "vol": 1.0} t1=1.0

## 执行摘要
- lot_floor_100k/200k: 42 / 14
- final_asset_100k/200k: 103437.38862050779 / 209635.03500570994
- cash_ratio_avg_100k/200k: 0.07564113410360457 / 0.040582711198087124

## 缺口
- announcement_alignment: 不可验证（标 UNVERIFIED）
