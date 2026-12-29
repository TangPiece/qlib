# ETF-BB-RSI2-REV-004 执行报告

Paper=NO，Live=NO。仅历史研究回测。

## 冻结规格

- 买入：close_adj<=LOWER20 且 RSI2<10 且 close_adj>MA200
- 卖出：持有满 3 个市场交易日后，RSI2>70 或 close_adj>=UPPER20；满 10 日强制卖出
- 最多 5 只，单只目标金额=信号日收盘总资产/5
- 回测 2015-01-05~2025-12-31；样本外不重置净值

## 审计

- cash + market_value = equity 最大绝对误差 0
- 首笔成交 2015-02-03；最大同时持仓 5；期末空仓
- 成交 640 笔（买 320 / 卖 320）

## 判定

按事前门槛，样本外判定为不可用于交易。详见 summary.csv、param_diag.csv、gate.json。
