# Direction_TurningPoint_Formula_And_Coverage_Freeze_v1

本包只冻结公式解释与覆盖率口径，不重生成标签，不改 Phase 0 为 PASS。

- 父包 Gate：CONDITIONAL
- Phase 1A 授权：false
- Paper=NO；Live=NO
- Forward 未改
- 标签重生成授权：false

## 最终公式（按本轮 ChatGPT 裁决）

- `r_t = ln(Close_t / Close_{t-1})`
- `sigma_21,t = Std(logret[t-20:t], ddof=1) * sqrt(21)`
- `B_t = 1.5 * sigma_21,t`

当前代码实现为：

- `sigma_21,t = Std(logret[t-20:t], ddof=1)`
- `B_t = 1.5 * sigma_21,t`
- 未乘 `sqrt(21)`

裁决：`SPEC_DEVIATION_CONFIRMED`。

## 右删失与覆盖率分母

- `PENDING_CANDIDATE_WINDOW` = 信号日后不足 21 个交易日，属于右删失
- 候选计算覆盖率分母排除右删失样本
- 真实不可计算：趋势回看缺失、波动率窗口缺失、UNDETERMINED
- 市场与个股采用同一规则
- 个股分母：CSI300 PIT 且 T 日有效收盘，再排除右删失
- 诊断数字：排除右删失后个股候选覆盖 0.991528
- 该口径尚未回写父包 Gate，父包仍为 CONDITIONAL

## 影响范围

- 市场拐点相关行：2418
- 个股已计算 barrier 的拐点行：711962
- 方向标签不受该公式影响

## 未授权

- 不重生成市场/个股拐点标签
- 不进入 Phase 1
- 不改 Forward
