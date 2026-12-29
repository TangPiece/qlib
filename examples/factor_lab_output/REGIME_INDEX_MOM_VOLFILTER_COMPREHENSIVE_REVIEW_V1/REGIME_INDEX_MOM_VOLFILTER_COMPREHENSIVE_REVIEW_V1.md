# REGIME_INDEX_MOM_VOLFILTER 全面评审 V1

本报告执行的是已冻结评审规格。它不是策略通过证明，也没有总 PASS。

- 生成时间：2026-12-18T00:22:28+08:00
- Paper=NO；Live=NO；Forward=WAITING；未启动，未修改。
- 原 OOS 包和复现包只读。
- 截面诊断使用冻结公式重建，因为原包没有保存因子面板。

## A. 历史收益

状态：`MIXED_HISTORICAL_EVIDENCE`。

2023-01-03 至 2026-12-15 两档年化净超额为 0.1875023633249 / 0.18309131448920812，Sharpe 为 0.9518488232635982 / 0.8681610715139586。四个自然年都为正。2025 年净超额 0.40777727617029025 / 0.442536753306211，明显高于 2023、2024 和 2026。

账户回撤由日收益复算，状态 `PASS_ACCOUNT_ONLY`。超额回撤路径未复算：原包只保存了超额最大回撤标量，没有基准日收益序列。

这只说明该历史窗口有正的净超额，并且收益在年份之间不均匀。它不说明未来还有同样的收益。

## B. 复现

状态：`EXACT_REPRODUCTION_PASS`。

复现对照 29 项，最大绝对差 0.0，容差 1e-09。

## C. 相对 MOM12-1 的历史增量

状态：`COMPARABILITY_VERIFIED`。

归档增量净超额 100k=0.27583972701606985，200k=0.31979986963662066。基线净超额 100k=-0.08833736369116985，200k=-0.13670855514741254。candidate_rerun=False。这些数字不是本次重跑出来的。

协议核对见 R03。比较口径通过不等于未来仍能超过 MOM12-1，也不把增量拆成某一个因子的功劳。

## D. 跨时期稳健性

状态：`CROSS_PERIOD_MIXED`。

2007-01-04 至 2016-12-30 年化净超额为 -0.08793883958720683 / -0.08499991216662806，信息比率为 -0.5655358088555544 / -0.5199601974126337。该窗口没有用来改规则。它和 2023–2026 的正超额同时成立，所以不能只展示后面一段。

## E. Regime 机制

状态：['IMPLEMENTATION_VERIFIED', 'ATTRIBUTION_AVAILABLE', 'INDEPENDENT_REGIME_VALUE_NOT_ESTABLISHED']。

R08=LOGIC_MATCH_PIT_NOT_VERIFIABLE。已保存的 mom/vol 字段与冻结 if 规则一致，切换次数也能对上。原始指数窗口的逐点时间戳没有保存在包里，本次没有重取行情去新证无前视。

R07=PASS。100k 的 A/B 累计收益与归档一致；200k 只与自身总收益对账，因为归档没有单独保存 200k 的区间收益。分区差异不是因果证据，也没有证明当前阈值是有效预测器。

## F. 执行可行性

状态：['HISTORICAL_AGGREGATE_PASS', 'REAL_EXECUTION_NOT_VERIFIED', 'CAPACITY_NOT_VERIFIED']。

汇总计数里整手违规、费用漏计、负现金、非 T+1、基准缺失均为 0。原包没有逐笔成交，佣金和印花税不能逐笔重放。滑点假设是 0，没有真实成交对照。100k 和 200k 不能外推成容量。

## G. 因子预测力

状态：`FACTOR_DIAGNOSTICS_COMPLETED`。

诊断计算完成不等于预测力通过。未设置 IC 或分层的通过阈值。

- F_A：观测 45，mean IC 0.014362，ICIR 0.1597，mean RankIC 0.066648，RankICIR 0.7809，正 IC 占比 0.5111。
  分层 NON_MONOTONIC，Q5-Q1 0.004588，有效期 45。
- F_B：观测 45，mean IC -0.018867，ICIR -0.3157，mean RankIC -0.030920，RankICIR -0.6137，正 IC 占比 0.4222。
  分层 NON_MONOTONIC，Q5-Q1 -0.001044，有效期 45。

## H. 未来有效性

状态：`NOT_ESTABLISHED`。本次评审没有新的独立未来样本。

## I. Paper / Live / Forward

- Paper=NO
- Live=NO
- Forward=WAITING，起始 2026-12-16，可用日 0，要求 63
- forward_start_authorized=false

这些状态不因本报告而改变。

## 步骤状态

- R01 PASS
- R02 PASS
- R03 PASS
- R04 PASS_ACCOUNT_ONLY
- R05 PASS
- R06 PASS_STRATEGY_TAIL_ONLY
- R07 PASS
- R08 LOGIC_MATCH_PIT_NOT_VERIFIABLE
- R09 PASS
- R10 PASS
- R11 AGGREGATE_ONLY
- R12 BOUNDARY_REVIEW_COMPLETED
- R13 PASS
- R14 本文件

## 未验证项

- 几何超额回撤、超额月季分布、超额集中度、连续负超额：原包无基准日收益序列。
- 逐笔费用与成交价。
- 真实滑点、ADV、冲击成本和容量。
- Regime 原始指数窗口的逐点 PIT 时间戳。
- 未来收益。
