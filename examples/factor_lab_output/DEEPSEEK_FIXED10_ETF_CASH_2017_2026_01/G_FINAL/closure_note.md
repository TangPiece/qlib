# 关闭说明

## 1. 最终冻结规则标识

- rule_id: `FINAL_L120_M60_N3_M_BASE`
- L=120，M=60，N=3，freq=M，fee_case=base
- 未根据网格结果改最终规则。最终规则不是 L240_M120_N2_M。

## 2. 交付包文件名与 SHA256

- 文件名: final_deliverable.zip
- 文件数: 31
- SHA256: 36b55549b2432e1987b4c057e40046fd5b1cda10231eb9ef4e3103039586bdc1

## 3. 最终结果摘要数字

- 区间: 2017-01-03 ~ 2026-12-11
- initial_cash: 1000000.0
- final_nav: 1475206.7148004423
- total_return: 0.4752067148004424
- annualized_return: 0.0414394738029819
- max_drawdown: -0.4385535389000985
- sharpe: 0.3215152050043011
- benchmark_total_return: 0.1937389234530551
- excess_total_return: 0.2814677913473873
- n_trades: 385
- n_rebalance: 119
- 亏损年份: 2018, 2021, 2022, 2023, 2024, 2026
- 费用敏感性 final_nav: base=1475206.7148004423；zero=1565262.691055987；double=1390807.6619448713

## 4. 审计与可复现性结论

- final_audit_checks: 14/14
- reproducibility_check: 20/20
- f_pass: True
- acceptance_status: PASS
- acceptance_note: NO_DISCREPANCY

## 5. 未根据网格结果改最终规则

未根据网格结果改最终规则。网格最高 Sharpe 组合 L240_M120_N2_M 仅作为稳健性事实保留。

## 6. 未做模拟盘/实盘

Paper=NO，Live=NO。未做模拟盘，未做实盘。

## 7. 已知限制

- ETF 日线止于 2026-12-11。
- 基准 sh000300 为价格指数，不可交易。
- 信号使用 T 日收盘后信息，成交在下一交易日开盘，未使用未来信息。

## 8. 项目状态

- CLOSED
