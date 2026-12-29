# Earnings_Quality_Announcement_Time_Recovery_Feasibility_v1

## 状态

- status: `DIAGNOSIS_COMPLETE`
- Paper: NO / Live: NO
- recovery_feasibility_audit_authorized: true
- 未修改 Spec / Materialization / available_time / PIT；未重物化；未算 IC/训练/回测

## Gate 标准（本包）

| 项 | 定义 |
|---|---|
| DIAGNOSIS_COMPLETE | 源可读；本地盘点+候选源+抽样+分期可恢复性+A–D 推荐齐全；Materialization 核心哈希未改；未假装已修复 |
| BLOCKED | 关键源不可读 |
| PASS | **不适用**（本包不宣称 available_time 已修复） |

## 分期可恢复性

| 分期 | 结论 |
|---|---|
| 2007—2009 | `NOT_RECOVERABLE` |
| 2010—2015 | `PARTIALLY_RECOVERABLE` |
| 2016—2020 | `PARTIALLY_RECOVERABLE` |
| 2021—2025 | `PARTIALLY_RECOVERABLE` |

说明：本地**无一期**达到 `RECOVERABLE`（缺独立于东财 NOTICE 映射的可验证首发日）。

## 方案比较与推荐

- **推荐**：`C` — 历史不可恢复，终止当前历史 PIT 因子研究
- **并行**：D
- A 可行：False
- B 严格可验证可行：False
- D 可行：True

推荐 C：终止依赖不可恢复首发公告时间的当前历史 PIT 因子研究路径；并行启动 D 前瞻采集。A 在引入独立源前不可行；B 在本地严格意义下无『可验证年份』，仅可作后续另议的操作性截断窗。

## 关键数字

- announce_n_rows: 581550
- announce_n_instruments: 5768
- fy2009_r0_n: 2511
- fy2009_r0_lag_median: 455.0
- fy2009_r0_gt365_share: 0.951015531660693
- disclosure_ledger_n_files: 5891
- disclosure_ledger_year_min: 2014
- disclosure_ledger_pre2014_files: 0
- post2014_avail_eq_ledger_orig_rate: 0.9915038232795242
- post2014_crosscheck_n: 3531
- sample_crosscheck_n: 434
- sample_instruments_n: 48
- announcement_ledger_empty: True
- csmar_first_announce_present: False
- materialization_core_hash_match: True
- eras_fully_recoverable_n: 0
- recommended_option: C

## 本地盘点摘要

1. staging announce：EM NOTICE→r0 / UPDATE→r1；CSMAR 仅更正日→r1。
2. CSMAR 原始/季度合并：**无首发公告日**；DeclareDate=差错更正披露日期。
3. disclosure_ledger（原始披露日）：覆盖自 **2014**；与 2014+ EM available_time **近乎恒等** → 非独立真值。
4. financial/announcement_ledger：**空**。
5. 巨潮/交易所历史公告库：**未落盘**。

## 时间精度与 PIT

- 日期级 as-of：操作性部分可用，但错误日期会系统性错 PIT。
- 时间戳级 as-of：本地不可用；**禁止**把日期级说成盘中时刻。
- 修订回放：结构部分存在；r0 错则基线错。
- 首发 vs 更正：名义可分，2010 前不可靠。

## 抽样核验

- 复用并扩展上游 sample_case_detail；含 2009FY 异常/对照、2010Q1/Q2、多行业补充票。
- `independent_truth_date=UNVERIFIABLE`；字段相等≠正确。

## 约束

- Paper=NO / Live=NO
- 未改 Forward / Spec / Materialization 核心哈希
- worker 不自行 AI Relay

