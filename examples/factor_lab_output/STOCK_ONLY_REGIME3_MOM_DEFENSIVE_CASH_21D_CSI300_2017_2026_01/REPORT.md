# STOCK_ONLY_REGIME3_MOM_DEFENSIVE_CASH_21D_CSI300_2017_2026_01

## 冻结规格摘要
- 候选名: STOCK_ONLY_REGIME3_MOM_DEFENSIVE_CASH_21D_TOP10_EW
- F_H（强趋势）: `$close/Ref($close,21)-1`；高分做多
- F_L（防御）: `-1*Std($close/Ref($close,1)-1, 21)`；有效收益<15→空；高分做多
- Regime: mom63<-0.1→CASH；else mom>0 且 vol63<vol252→STRONG；else→DEFENSIVE
- 不足252或缺字段→DEFENSIVE+missing（mom可算且<-0.10→CASH）
- 研究窗 2017-01-03~2026-12-15；IS 2017-01-03~2021-12-31（只报告）；OOS 2022-01-04~2026-12-15（进门）
- 调仓：研究窗日历 0,21,42,...；T Close / T+1 Open；首成 2017-01-04；持有至 2026-12-15
- COST_V1: 100k/200k；lot100；lot_floor；佣金5bp min5；印花税 2023-08-28 切点；滑点0；现金不买
- 禁止 ETF / l2_ / fundamentals / asset_turnover；禁止跨 2016 预热；used_2007_2016=false
- Paper=NO；Live=NO；Forward 未改（见 run_meta）

## Gate 标准（机械 S1–S28）
- S1/S2 全窗 excess>0.10
- S3/S4 OOS excess>0.10
- S5–S8 2018、2022 两档 yearly excess>0
- S9/S10 牛市年至少4年两档 excess>0
- S11 牛市年无任何一年两档均<-0.10
- S12–S15 全窗与 OOS Sharpe≥0.20
- S16–S20 执行合规（lot/fee/neg_cash/non_t1/untradable≤5%）
- S21 bench missing=0
- S22 全窗 n_rebalance≥100；S23 OOS n_rebalance≥50
- S24 全窗 n_daily≥2400；S25 OOS n_daily≥1200
- S26 报告完整；S27 decision_log 完整；S28 used_2007_2016=false 且无 ETF/l2/财务

## Gate 结果
- status: FAIL
- veto_reasons: ['S1', 'S2', 'S3', 'S4', 'S5', 'S6', 'S9', 'S11', 'S12', 'S14', 'S15', 'S25']
- checks: {"S1": false, "S2": false, "S3": false, "S4": false, "S5": false, "S6": false, "S7": true, "S8": true, "S9": false, "S10": true, "S11": false, "S12": false, "S13": true, "S14": false, "S15": false, "S16": true, "S17": true, "S18": true, "S19": true, "S20": true, "S21": true, "S22": true, "S23": true, "S24": true, "S25": false, "S26": true, "S27": true, "S28": true}

## 关键数字
- research_excess_100k: -0.004830186897985644
- research_excess_200k: 0.02073718403264091
- oos_excess_100k: 0.04214437452117237
- oos_excess_200k: 0.059156003103715604
- sharpe_research_100k/200k: 0.16596487647198666 / 0.2930217832673031
- sharpe_oos_100k/200k: 0.07112062790718757 / 0.17651506217427743
- state_counts: {"STRONG": 29, "DEFENSIVE": 76, "CASH": 10}
- switch_count: 39
- n_rebalance_full/oos: 115 / 57
- n_daily_full/oos: 2415 / 1199
- bear_years_2018_2022: {"2018": {"100k": -0.03275391083811885, "200k": -0.03830579252351041}, "2022": {"100k": 0.027656305705097917, "200k": 0.0009975131574144758}}
- bull_years_summary: {"2017": {"100k": -0.28467937740654903, "200k": -0.2848015243177058}, "2019": {"100k": 0.003410083564801214, "200k": 0.06071529506148665}, "2020": {"100k": 0.017867901025024002, "200k": 0.2350749080431762}, "2024": {"100k": 0.026681870642453198, "200k": 0.02713320615496384}, "2025": {"100k": -0.15490537887532096, "200k": 0.09678997581499993}}
- bull_pos_years_100k/200k: 3 / 4
- lot_violations: 0
- fee_missing_count: 0
- negative_cash_days: 0
- tradable_target_ratio: 1.0
- benchmark_missing_days: 0
- used_2007_2016: false
- forward_unchanged: True

## 分年年化净超额（2017–2026；无 2007–2016）
- yearly_net_excess_100k: {"2017": -0.28467937740654903, "2018": -0.03275391083811885, "2019": 0.003410083564801214, "2020": 0.017867901025024002, "2021": 0.0347613347826633, "2022": 0.027656305705097917, "2023": 0.18568001623096098, "2024": 0.026681870642453198, "2025": -0.15490537887532096, "2026": 0.09982891775548963}
- yearly_net_excess_200k: {"2017": -0.2848015243177058, "2018": -0.03830579252351041, "2019": 0.06071529506148665, "2020": 0.2350749080431762, "2021": 0.012357062377274297, "2022": 0.0009975131574144758, "2023": 0.11451231217725422, "2024": 0.02713320615496384, "2025": 0.09678997581499993, "2026": 0.06676237285786901}

## IS（只报告不进门）
- is_excess_100k: -0.05491407909965229
- is_excess_200k: -0.020587214444117707

## 覆盖率（只报告不进门）
- close_research_coverage: 0.9897792494481236
- close_oos_coverage: 0.9988212399221573
- raw_open_oos_coverage: 0.9988212399221573
- announcement_alignment: UNVERIFIED
- l2_field_count: 0

## 缺口
- announcement_alignment: 不可验证（标 UNVERIFIED）
