# Formula And Coverage Freeze v1

## 公式

冻结公式：

```text
r_t = ln(Close_t / Close_t-1)
sigma_21,t = Std(r_t-20, ..., r_t; ddof=1) * sqrt(21)
B_t = 1.5 * sigma_21,t
```

当前实现：

```text
sigma_21,t = Std(r_t-20, ..., r_t; ddof=1)
B_t = 1.5 * sigma_21,t
```

状态：SPEC_DEVIATION_CONFIRMED。
已有拐点标签在公式问题解决前不得用于后续预测研究。

## 覆盖率

```text
右删失：PENDING_CANDIDATE_WINDOW
候选覆盖率分母：可进入候选观察的样本，排除右删失
候选覆盖率分子：完成候选判定的样本（含 NO_CANDIDATE / NO_CLEAR_TREND / CONFIRMED / UNCONFIRMED / PENDING_CONFIRMATION）
真实不可计算：missing_trend_lookback_close / missing_vol_window_close / UNDETERMINED
市场层与个股层同一规则
```

本冻结不自动改写父包 Gate。
