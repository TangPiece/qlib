【Cursor 执行完成回传】Earnings_Quality_Coverage_Denominator_Audit_v1

status: DIAGNOSIS_COMPLETE
Paper=NO / Live=NO
Forward 未改；未重算因子；未改 Spec；未覆盖 Materialization；未降覆盖率门槛；Persistence min_pairs=8 未放宽。

分类裁决：
- A: COVERAGE_DENOMINATOR_VALID
- B: PIT_DATA_GAP_CONFIRMED
- C: SOURCE_MAPPING_ISSUE_FOUND
- D: FACTOR_IMPLEMENTATION_ISSUE_NOT_FOUND
- E: PERSISTENCE_WINDOW_VALID

关键数字：
- 覆盖窗: 2007-01-01 .. 2025-12-31；交易日数=4618
- 日度分母 member_n: min=298, max=300；≠300 天数=3
- 分母重建 mismatch 天数=0
- CSI300 instruments 最早起点=2005-04-08；官方前区间数=0
- 2010-05-05 accruals 覆盖率=0.07666666666666666；当日 TTM_GAP 人数=263
- 观测层 accruals TTM_GAP 行数=40578
- Persistence <8 占比=0.2931；HISTORY_GAP=6176；INSUFFICIENT_HISTORY=61177
- Materialization 核心哈希未改: True
- 2009FY announce 滞后天数中位: gap=450.0 / ok=93.0
- TTM_GAP 样本中 2010Q1 可见但 2009Q2-Q4 不全可见占比: 1.0

事实摘要：
- 覆盖率分母为 CSI300 PIT 交易日成员；四因子分母一致；未发现非交易日或 1990–2005 正式可用前被纳入覆盖窗。
- 2009-12-29..31 分母=298（成分更替日），其余几乎恒为 300。
- 2010-05 起 accruals/OCF 覆盖率系统性塌陷，主因 INCOMPUTABLE_TTM_GAP；在 announce SSOT 下 KT 可见季不连续（PIT 缺口确认）。
- 同源对照：可计算股 2009FY announce 滞后中位约正常披露窗，TTM_GAP 股中位滞后约一年 → 源 announce available_time 系统性偏晚（SOURCE_MAPPING）。
- 因子在可见状态下拒算 TTM 符合冻结 Spec；本包未发现公式实现错误证据（不自行修复）。
- Persistence 配对门槛 8 未被放宽；断链以 HISTORY_GAP 显式标记；无 OK 且 pairs<8 违规。
- 上游 Materialization 仍为 FAIL（DATA_COVERAGE_FAIL）；本包仅为诊断，不改判覆盖率门槛。

约束：勿重跑已完成且裁决不必重跑的审计；本回传不含本地路径与下一步菜单。
