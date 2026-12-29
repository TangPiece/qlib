# Earnings_Quality_Data_Readiness_Audit_v1

- 母项目：`Earnings_Quality_Research_v1`
- 生成时间（UTC）：2026-12-08T16:12:24.969539+00:00
- status：**DATA_READY**
- Paper=NO；Live=NO；training/backtest/parameter_search=false
- 本包只审计数据可测性，**不**验证收益 / IC / 分层 / 回测

## 研究假设（仅可测性）

在 CSI300 PIT 上，盈利质量高、应计占比低的企业，未来收益可能优于盈利质量差的企业。
先审计三个独立维度（暂不组综合分、不选优）：应计质量 / 现金盈利质量 / 盈利持续性。

## Gate 结论摘要

| 检查项 | 结果 |
|---|---|
| required_raw_fields | PASS |
| quarterly_annual_ttm | PASS |
| available_time_present | PASS |
| not_report_period_as_available | PASS |
| wall_clock_precision | PARTIAL |
| derived_metrics_present | PASS |
| ttm_buildable | PASS |
| csi300_coverage | PASS |
| protected_packages_unchanged | PASS |
| no_return_ic_backtest | PASS |

## 1. 原始字段存在性

- statements 行数：6119497；标的数：5835
- 报告期：1990-12-31 → 2026-03-31
- 来源：['csmar']；币种：['CNY']

| field_code | present | instrument_coverage | statement_types | CSMAR 中文名 |
|---|---|---|---|---|
| net_profit_parent | True | 1.0 | income | 归属于母公司所有者的净利润 |
| cash_from_operations | True | 1.0 | cashflow | 经营活动产生的现金流量净额 |
| total_assets | True | 1.0 | balance | 资产总计 |
| revenue | True | 0.999829 | income | 营业收入 |
| operating_profit | True | 1.0 | income | 营业利润 |
| net_profit_deducted | True | 0.991431 | income | 归属于上市公司股东的扣除非经常性损益的净利润 |

### 口径

- 合并/母公司：{'status': 'PASS', 'note': 'csmar_adapter 仅保留报表类型编码=A（合并）；母公司 B 未入库'}
- 单位：{'status': 'PASS', 'currencies': ['CNY'], 'note': '金额单位为 CNY 原币；非已年化单季；流量科目为披露 YTD 累计，后续 metrics 再拆 SQ/TTM'}
- 季度/年度：{'status': 'PASS', 'quarters_seen': [1, 2, 3, 4], 'note': 'Q1–Q4 均有观测；年度=Q4 报告期；TTM 需连续 4 季（由 metrics 层实现）'}

## 2. 公告日 / available_time

- announce 行数：581550；available_time 非空率：1.0
- publish≡available 率：1.0
- available UTC16 占比：1.0
- 公告相对报告期末滞后天数：{'p50': 202.0, 'p90': 469.0, 'p99': 1049.0, 'neg_rate': 0.00035250623334193105, 'note': 'lag=available_date - report_period_end；负值=公告早于报告期末（异常/不可验证）'}
- missing_announce marker count：14574
- restatement_rate：0.42288883157080215；revision>0 率：0.42288883157080215

**PIT 规则（冻结事实）**：禁止用当前财报倒推历史可用时间；禁止用简单报告期替代真实公告可用时间；
本库 `available_time` 来自公告日历（date-only 保守推到 UTC 16:00），可用于 asof，不可声称盘后墙钟精确。

## 3. PIT 派生指标

| metric | present | n_rows | n_instruments | avail_nonnull | value_nan | abs>5 rate |
|---|---|---|---|---|---|---|
| net_income_ttm | True | 223745 | 5726 | 1.0 | 0.0 |  |
| cash_from_operations_ttm | True | 223728 | 5726 | 1.0 | 0.0 |  |
| accruals_ratio | True | 223710 | 5726 | 1.0 | 0.0 | 0.0004112467033212641 |
| ocf_to_net_profit | True | 223713 | 5726 | 1.0 | 0.0 | 0.13567383209737477 |
| net_profit_yoy | True | 223674 | 5383 | 1.0 | 0.0 | 0.07774707833722293 |
| earnings_volatility | True | 195064 | 5272 | 1.0 | 0.0 | 0.07561108149120288 |

## 4. CSI300 PIT 覆盖

- 检查结果：PASS
- 核心三因子最小有限值覆盖：0.93

| asof | metric | members | pit_obs | finite | finite_cov |
|---|---|---|---|---|---|
| 2018-06-29 | accruals_ratio | 300 | 295 | 295 | 0.983333 |
| 2018-06-29 | ocf_to_net_profit | 300 | 295 | 295 | 0.983333 |
| 2018-06-29 | net_profit_yoy | 300 | 279 | 279 | 0.93 |
| 2018-06-29 | earnings_volatility | 300 | 264 | 264 | 0.88 |
| 2020-12-31 | accruals_ratio | 300 | 297 | 297 | 0.99 |
| 2020-12-31 | ocf_to_net_profit | 300 | 297 | 297 | 0.99 |
| 2020-12-31 | net_profit_yoy | 300 | 282 | 282 | 0.94 |
| 2020-12-31 | earnings_volatility | 300 | 271 | 271 | 0.903333 |
| 2022-06-30 | accruals_ratio | 300 | 300 | 300 | 1.0 |
| 2022-06-30 | ocf_to_net_profit | 300 | 300 | 300 | 1.0 |
| 2022-06-30 | net_profit_yoy | 300 | 292 | 292 | 0.973333 |
| 2022-06-30 | earnings_volatility | 300 | 277 | 277 | 0.923333 |
| 2024-06-28 | accruals_ratio | 300 | 300 | 300 | 1.0 |
| 2024-06-28 | ocf_to_net_profit | 300 | 300 | 300 | 1.0 |
| 2024-06-28 | net_profit_yoy | 300 | 298 | 298 | 0.993333 |
| 2024-06-28 | earnings_volatility | 300 | 294 | 294 | 0.98 |

## 5. 因子可计算性矩阵

| 维度 | 候选因子 | status | CSI300均值覆盖 | blocker |
|---|---|---|---|---|
| 应计质量 | accruals_ratio | **READY** | 0.9933332500000001 | - |
| 现金盈利质量 | ocf_to_net_profit | **READY** | 0.9933332500000001 | - |
| 盈利持续性 | net_profit_yoy | earnings_volatility | custom_AR1(ΔE) | **READY** | 0.9591665 | - |

## 6. 缺陷与风险

- **D1** [medium/PIT_timing] publish_time 与 available_time 高度一致（date-only→UTC16） → asof PIT（available≤KT）可用；盘后精确墙钟/事件驱动不可证 （已知限制）
- **D2** [medium/announce_coverage] missing_announce marker count=14574 → 部分 (instrument, period, revision) 无公告挂接；对应 PIT 指标可能缺失 （有证据）
- **D_outlier_ocf_to_net_profit** [low/outliers] ocf_to_net_profit |value|>5 占比 0.1357 → 截面极端值；后续 Alpha 需 winsor/过滤，本包不处理 （有证据）
- **D_outlier_net_profit_yoy** [low/outliers] net_profit_yoy |value|>5 占比 0.0777 → 截面极端值；后续 Alpha 需 winsor/过滤，本包不处理 （有证据）
- **D_outlier_earnings_volatility** [low/outliers] earnings_volatility |value|>5 占比 0.0756 → 截面极端值；后续 Alpha 需 winsor/过滤，本包不处理 （有证据）
- **D4** [info/restatement] statements revision>0 占比 0.048968 → 存在修订；PIT 按 available_time 可见修订回放，不可用最新报表覆盖历史 （有证据）

## 7. 保护包未改确认

- `EP_Shadow_Forward_Run_v1`：match=True sig=8dd0048f2f82d66601a2fd99d9a1539681356c02b4ccd7e6cf7721316a310efb
- `Quant_Model_Research_v2`：match=True sig=dec106f70a068573c44ffbf069f6dfd5837090188017d0fee615b18768d7485c
- `Ridge_Portfolio_Trading_Validation_v1`：match=True sig=9a3dbe8cd61080cd2cc6b34f31a3a1f0dd549015d9f80c287cf8979b060473b8

## 授权边界（再确认）

- 未计算因子收益 / IC / 分层 / 训练 / 回测 / TopK
- 未修改 EP Forward journal/meta、Quant_Model_Research_v2、2027 协议、Ridge CLOSED 包

