# ETF-DC-ATR-003 执行报告

Paper=NO，Live=NO。仅历史研究回测。

## 冻结规格

- DonchianHigh20 突破 + MA200 + RSI14<75 + SH000300>MA200
- 卖出：DonchianLow10 / 跌破 MA200 / 3*ATR 跟踪 / AMT60 失效
- 最多 5 只，单只目标金额=信号日收盘总资产/5
- 2015-01-05 收盘计信号，2015-01-06 开盘执行
- 回测 2015-01-05~2025-12-31；样本外不重置净值

## 审计

- cash + market_value = equity 最大绝对误差 0
- 首笔成交 2015-01-06；最大同时持仓 5；期末空仓
- 成交 490 笔（买 245 / 卖 245）

## 判定

按事前门槛，样本外判定为不可用于交易。详见 summary.csv、param_diag.csv、gate.json。
