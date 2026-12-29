# DEEPSEEK_FIXED10_ETF_CASH_2017_2026_01

## Gate
- status: PASS
- c0_pass: True
- execution_issues: []
- Paper: NO
- Live: NO
- forward_untouched: True

## 冻结规格摘要
- 10 只固定 ETF，月度调仓，允许空仓
- 信号：每月最后交易日收盘；ret120>0 且 close_adj>MA60；最多 3 只，每只目标权重 1/3
- 成交：下一交易日未复权开盘，先卖后买，100 份整手
- 费用：佣金 0.025% 最低 5 元；滑点 0.05%；印花税 0
- 区间：2017-01-03 ~ 2026-12-11；初始资金 1000000
- 信号价：后复权 close；估值：qty * 未复权价 * adj_t / adj_buy

## 关键数字
- final_nav: 1475206.7148004423
- total_return: 0.4752067148004424
- annualized_return: 0.04143947380298196
- annual_vol: 0.17335985680502186
- max_drawdown: -0.4385535389000985
- sharpe: 0.32151520500430114
- calmar: 0.09449125392286888
- turnover: 78.68531901302894
- n_trades: 385
- n_rebalance: 119
- avg_holdings: 2.497100248550124
- cash_ratio_avg: 0.16924945827543444
- benchmark_total_return: 0.1937389234530551

## C0
- bench_ok: True
- window_n: 2414
- 510300.SH: tradable_ratio=1.000000 pass=True reason=
- 510500.SH: tradable_ratio=1.000000 pass=True reason=
- 159915.SZ: tradable_ratio=0.999586 pass=True reason=
- 512100.SH: tradable_ratio=0.999586 pass=True reason=
- 510880.SH: tradable_ratio=1.000000 pass=True reason=
- 159928.SZ: tradable_ratio=1.000000 pass=True reason=
- 159929.SZ: tradable_ratio=1.000000 pass=True reason=
- 512880.SH: tradable_ratio=1.000000 pass=True reason=
- 518880.SH: tradable_ratio=1.000000 pass=True reason=
- 511010.SH: tradable_ratio=1.000000 pass=True reason=
