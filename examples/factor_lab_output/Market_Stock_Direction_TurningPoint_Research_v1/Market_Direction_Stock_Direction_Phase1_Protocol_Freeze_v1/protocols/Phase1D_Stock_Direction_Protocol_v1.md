# Phase 1D Stock Direction Protocol v1

状态：协议冻结；执行未授权。

## 必须拆成两个子任务

### D1 个股绝对方向

预测 `P(STOCK_UP)`、`P(STOCK_DOWN)`、`P(STOCK_FLAT)`。

标签：`R_i,t,H = Close_i,t+H / Open_i,t+1 - 1`  
仅 CSI300 PIT 当日成分。

### D2 个股相对方向

预测 `P(RELATIVE_UP)`、`P(RELATIVE_DOWN)`、`P(RELATIVE_FLAT)`。

标签：`ER_i,t,H = R_i,t,H - R_m,t,H`

绝对方向与相对方向不得合并评价。  
`STOCK_UP` 不等于 `RELATIVE_UP`。

## 基线

- B0：历史类别频率
- B1：个股过去 21 日动量
- B2：市场方向基线
- B3：简单截面动量排序

B1/B3 的排序与概率转换规则必须在执行前冻结。

## 检查重点

- 是否具有跨股票预测能力
- 是否跨年稳定
- 是否只是捕捉市场整体上涨
- 相对方向是否真正优于市场基准

Phase 1D 预测能力不等于可交易 Alpha。

## 与 1A 的关系

1A 失败不阻断 1D。
