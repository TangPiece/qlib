# Purging / Embargo Rules v1

## 标签窗口

信号日 T 的标签在 `T+H` 收盘后才完整可用。  
`T+H` 为信号日后第 H 个交易日。

## Purging

- Train 样本：若 `exit_date >= Validation 起始日 2021-01-04`，从 Train 拟合与 Train 评价中剔除
- Validation 样本：若 `exit_date >= OOS 起始日 2023-01-03`，从 Validation 评价中剔除
- 不得为增加样本量取消 Purging

个股面板按同一 `exit_date` 规则处理。同一股票不同日期标签重叠保留，但跨期样本必须 purge。  
市场标签被多个股票共享，不因此删除个股样本；评价时必须报告有效交易日数。

## Embargo

本协议 `embargo_trading_days = 0`。  
跨期污染已由标签窗口 Purging 处理。不再额外删除边界前样本。

## 已核对的边界事实（只读审查）

市场 H=21：Train purge 21 日，保留 953；Validation purge 21 日，保留 464。  
个股 H=21：Train purge 6285 行；Validation purge 6290 行。  
对齐失败：市场各 H 均为 0。
