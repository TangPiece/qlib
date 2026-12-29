# Direction_Label_And_Data_Qualification_Phase0_Remediation_v1

- 本包只做补充审查，不覆盖原标签，不改判父包为 PASS
- 父包 Gate 维持：CONDITIONAL
- 建议父包 Gate：CONDITIONAL
- Phase 1A 授权：false
- Paper=NO；Live=NO
- Forward 未改：true

## R01 个股拐点覆盖率（分母=PIT 且 T 日有效收盘）

- 分母：717992
- 趋势覆盖：0.9963230788086775
- 波动率覆盖：0.9916015777334566
- 候选可计算覆盖：0.982880032089494
- 不可计算数量：12292
- 原因分布：{'missing_trend_lookback_close': 2640, 'missing_vol_window_close': 3390, 'pending_candidate_window': 6262}
- 有效收盘样本状态：{'REVERSAL_UNCONFIRMED': 150902, 'UNDETERMINED': 6030, 'REVERSAL_CONFIRMED': 292510, 'NO_CANDIDATE': 258629, 'NO_CLEAR_TREND': 3608, 'PENDING_CONFIRMATION': 51, 'PENDING_CANDIDATE_WINDOW': 6262}

## R02 波动率公式

- 代码实现：B_t = 1.5 * Std(logret[t-20:t], ddof=1)
- 代码是否乘 √21：False
- 协议文件是否写 √21：False
- 原标签未重生成、未覆盖

## R03 规格一致性

- 趋势/窗口/确认规则与协议文件一致：True
- √21 解释状态：NEEDS_FREEZE_INTERPRETATION
- 若确认必须乘 √21，受影响市场/个股 barrier 行数：2418 / 711962

