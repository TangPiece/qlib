# Direction Label Spec v1

冻结来源：ChatGPT Phase 0 裁决。Paper=NO；Live=NO。

## 价格与时间

- 信号时点：T Close
- 成交参考：T+1 Open
- 研究价：Qlib `$open` / `$close`（归一化复权价）
- `T+H`：信号日后第 H 个交易日收盘
- H 网格：`{1,5,10,21,42,63}`

## 市场方向

`R_m,t,H = Close_{t+H} / Open_{t+1} - 1`

- UP：R > 0
- DOWN：R < 0
- FLAT：R = 0

不设置人为震荡区间。FLAT 样本不得删除。

## 个股绝对方向

`R_i,t,H = Close_i,t+H / Open_i,t+1 - 1`

仅在 T 日真实属于 CSI300 PIT 的股票上计算。

- STOCK_UP / STOCK_DOWN / STOCK_FLAT

## 个股相对方向

`ER_i,t,H = R_i,t,H - R_m,t,H`

- RELATIVE_UP / RELATIVE_DOWN / RELATIVE_FLAT

绝对方向与相对方向分别保存。
