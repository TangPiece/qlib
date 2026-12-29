# Earnings_Quality_Coverage_Denominator_Audit_v1

- parent: `Earnings_Quality_Research_v1`
- status: **DIAGNOSIS_COMPLETE**
- generated_at_utc: 2026-12-08T17:07:00.051694+00:00
- Paper=NO / Live=NO
- 未重算因子；未改 Spec；未覆盖 Materialization；未改 EP/Forward

## 五项分类裁决

| 项 | 裁决 |
|---|---|
| A 分母 | **COVERAGE_DENOMINATOR_VALID** |
| B PIT 缺口 | **PIT_DATA_GAP_CONFIRMED** |
| C 源映射 | **SOURCE_MAPPING_ISSUE_FOUND** |
| D 因子实现 | **FACTOR_IMPLEMENTATION_ISSUE_NOT_FOUND** |
| E Persistence 窗 | **PERSISTENCE_WINDOW_VALID** |

## 一、覆盖率分母审计

- CSI300 instruments 最早区间起点：`2005-04-08`（官方起点 2005-04-08）
- 覆盖窗：`2007-01-01` .. `2025-12-31`（与物化 compute_config 一致；**不含** 2005–2006）
- 覆盖日数：4618；日历交易日：4618
- 分母分布：min=298, p50=300.0, max=300
- member_n≠300 天数：3（均为 2009-12-29..31 的 298）
- 重建分母 vs 物化 mismatch 天数：0
- 非交易日纳入：0；正式可用前纳入覆盖窗：0
- 四因子分母一致：True
- 裁决：`COVERAGE_DENOMINATOR_VALID`

## 二、逐年覆盖率（四因子，全日频物化表）

- 物化覆盖窗为 2007–2025；**2005–2006 不在覆盖率分母内**（配置 `coverage_start=2007-01-01`）。
- CSI300 instruments 自 2005-04-08 起有成员；2005–2025 分母人数见 `denominator_hist_csi300_by_year_2005_2025.csv`（审计重建，未改物化）。
- 因子观测报告期可早至 1990，但**未**进入日度覆盖分母。
- 详见 `coverage_by_year_four_factors.csv`。突出：

- `eq_accruals_ratio` 2010：year_coverage=0.3285, daily_median=0.1467, daily_p10=0.0800, min=0.0767
- `eq_ocf_to_net_profit` 2010：year_coverage=0.3192, daily_median=0.1467, daily_p10=0.0800, min=0.0767
- `eq_net_profit_yoy` 2010：year_coverage=0.7844, daily_median=0.8000, daily_p10=0.7300, min=0.6333
- `eq_earnings_persistence` 2010：year_coverage=0.4608, daily_median=0.4883, daily_p10=0.1033, min=0.1033

## 三、缺失原因（月末 asof 回放，主因互斥）

主因优先级：MISSING_ANNOUNCE → TTM_GAP → INSUFFICIENT_HISTORY/HISTORY_GAP → NEAR_ZERO_NI/NEGATIVE_NI → INVALID_ASSET → … → OTHER。每行仅计一个主因。

详见 `missing_reason_primary_by_factor.csv` / `missing_reason_primary_by_factor_year.csv`。

### eq_accruals_ratio

| primary_reason | n |
|---|---:|
| INCOMPUTABLE_TTM_GAP | 7946 |
| MISSING_ANNOUNCE | 1510 |
| INVALID_ASSET | 966 |

### eq_ocf_to_net_profit

| primary_reason | n |
|---|---:|
| INCOMPUTABLE_TTM_GAP | 7946 |
| NEGATIVE_NI | 2300 |
| MISSING_ANNOUNCE | 1510 |
| INVALID_ASSET | 966 |
| NEAR_ZERO_NI | 337 |

### eq_net_profit_yoy

| primary_reason | n |
|---|---:|
| PROFIT_TO_LOSS | 2424 |
| INCOMPUTABLE_SQ_DIFF | 2330 |
| MISSING_LAG_SQ | 1877 |
| LOSS_TO_PROFIT | 1827 |
| MISSING_ANNOUNCE | 1510 |
| CONTINUED_LOSS | 1277 |
| LOW_BASE | 10 |

### eq_earnings_persistence

| primary_reason | n |
|---|---:|
| INSUFFICIENT_HISTORY | 7035 |
| HISTORY_GAP | 1854 |
| MISSING_ANNOUNCE | 1510 |

## 四、PIT 与财报历史 / TTM_GAP

- 月末缺失中 TTM_GAP 占比：0.3521
- 观测层 accruals TTM_GAP 行数：40578
- 2010-05-05 accruals 覆盖率：0.07666666666666666
- 2010-05-05 主因计数：`{'INCOMPUTABLE_TTM_GAP': 263, 'COMPUTABLE': 23, 'MISSING_ANNOUNCE': 7, 'INVALID_ASSET': 7}`
- 2009FY announce 滞后中位：gap=450.0 / ok=93.0
- TTM_GAP 样本 2010Q1 可见但 2009Q2-Q4 不全：{'sample_n': 80, 'n': 80, 'share': 1.0}
- available 1900 占位行：24
- ni_ttm_abs_median：126985898.1（unit_plausible=True）
- flags：['INFO_OBS_HAS_1900_PLACEHOLDER_ROWS_FILTERED_IN_ASOF', 'NOTE_SYSTEMIC_TTM_GAP_2010_MAY', 'ANNOUNCE_AVAILABLE_TIME_SYSTEMATIC_LAG']
- 裁决：B=`PIT_DATA_GAP_CONFIRMED`；C=`SOURCE_MAPPING_ISSUE_FOUND`；D=`FACTOR_IMPLEMENTATION_ISSUE_NOT_FOUND`

说明：2010-05 起 accruals/OCF 日度覆盖率塌至 ~0.08；根因是 announce available_time 使 2009Q2–Q4 在 KT 不可见，连续 TTM 无法拼装。因子按 Spec 拒算，**非**公式实现错误证据。本包**未**用未来财报验证历史因子值；**未**自行修复 announce。

## 五、Persistence 专项

- n_valid_pairs：mean=8.222, p50=11.0, max=11.0
- <8 占比：0.2931（n=86682）；≥8 占比：0.7069
- INSUFFICIENT_HISTORY：61177；HISTORY_GAP（断链）：6176
- INVALID_ASSET reason_code 占比：0.000000
- OK 且 pairs<8 违规：0；min_pairs 仍为 8（未放宽）
- 裁决：`PERSISTENCE_WINDOW_VALID`

## 保护与边界

- Materialization sha256 核对：match=True（checked=41）
- Spec status：FROZEN
- 禁止事项遵守：未重算因子、未改公式/阈值/窗口/PIT、未降门槛、未跑 IC/收益/训练/回测、Paper/Live=NO

## 产物

- `CHATGPT_RELAY.md` (1676 bytes)
- `REPORT.md` (5133 bytes)
- `WORKER_RETURN.json` (1814 bytes)
- `coverage_by_year_four_factors.csv` (11764 bytes)
- `crisis_2010_05_05_reason_counts.csv` (718 bytes)
- `denominator_audit.json` (1652 bytes)
- `denominator_by_year.csv` (636 bytes)
- `denominator_daily_member_n.csv` (236107 bytes)
- `denominator_hist_csi300_by_year_2005_2025.csv` (653 bytes)
- `gate.json` (3934 bytes)
- `missing_reason_primary_by_factor.csv` (755 bytes)
- `missing_reason_primary_by_factor_year.csv` (13627 bytes)
- `missing_reason_secondary_by_factor.csv` (29 bytes)
- `persistence_diagnostics.json` (1209 bytes)
- `run_earnings_quality_coverage_denominator_audit_v1.py` (49190 bytes)
- `ttm_pit_diagnostics.json` (2484 bytes)
- `year_coverage_with_reason_top_month_end.csv` (12388 bytes)

