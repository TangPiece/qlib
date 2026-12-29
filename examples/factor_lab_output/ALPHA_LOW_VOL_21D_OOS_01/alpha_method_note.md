# Alpha 统计方法

- 候选在每个 OOS 交易日 T 用收盘后的 `-1 * Std($adjclose / Ref($adjclose, 1) - 1, 21)`。
- 未来收益 `Ret(T,h) = $adjclose(T+h) / $adjclose(T) - 1`。T+h 按交易日历向后数 h 个交易日。
- T+h 晚于 2026-12-15 的信号日整日不进入该 horizon，不截断，不前向填充。
- 当日成分只取 `start<=T<=end`。因子和未来收益都有限的股票才进入截面。少于 100 只的交易日不计算、不计入有效日。相关结果非有限的交易日同样不计入。
- IC 是 Pearson，RankIC 是 Spearman（平均秩）。
- 均值的 t 使用已有的 Newey-West 实现，lag 固定为 21。Bartlett 权重为 `1 - k/(L+1)`。
- 增量在同一共同截面上分别算候选和 MOM12-1，再做逐日差。基线表达式为 `Ref($close,21)/Ref($close,252)-1`。
- 覆盖率不参与本包通过。IS 不设门，也不计算。
- 本包不构建 Top10，不计算费用和净超额。
