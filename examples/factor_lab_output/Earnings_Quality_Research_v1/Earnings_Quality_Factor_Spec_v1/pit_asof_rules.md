# PIT as-of 计算规则 — Earnings_Quality_Factor_Spec_v1

## 硬约束（纪律不变）

1. **唯一门控字段**：`available_time`。对任意决策日 / 调仓日 / 评价日 \(KT\)，仅使用 `available_time ≤ KT` 的财报与派生量。
2. **禁止**用 `report_period_end`（报告期）替代可用时点。
3. **禁止**用最新财报倒推历史 as-of 的可见值（禁止前视回填 / 最新倒推）。
4. **禁止**用未来未成熟财报补历史缺失（禁止未来补历史）。
5. **修订可见回放**：按 revision 在 \(KT\) 下可见的最新版本取值；禁止 last-write-wins 覆盖历史 as-of；**禁止**后来修订 / 后来发布回填历史 as-of。

## 墙钟精度（继承 DATA_READY）

- `publish_time ≡ available_time` 且多为 date-only → UTC 16:00。
- 结论：支持 **asof PIT**；不支持声称真实盘后墙钟 / 精确事件驱动（PARTIAL）。
- 本规格下的因子仅用于 asof 截面研究，不授权 PEAD 类分钟级事件研究。

## 修订 / 追溯调整

1. statements / announce 按 `(instrument, period, revision)` 保留快照。
2. 在 \(KT\) 下，每个财政季取当时可见的**最新 revision** 字段值，再差分 SQ / 求和 TTM / 构造资产标准化 \(E\) / 估计 AR(1)。
3. 修订仅影响其 `available_time` 之后的 as-of；历史 as-of 不变。
4. `is_restatement=true` 可打质量标签，但**不得**因此用未可见版本替换。

## 单季净利润差分（共用上游）

| 财政季 | 构造 |
|---|---|
| Q1 | `Q1_cum` |
| Q2 | `H1_cum − Q1_cum` |
| Q3 | `9M_cum − H1_cum` |
| Q4 | `FY_cum − 9M_cum` |

差分所涉全部累计财报均须 `available_time ≤ KT`；任一端不可用 → `INCOMPUTABLE_SQ_DIFF`；禁止静默填补。

## 季度 / TTM / 平均资产 / Persistence

| 量 | 规则 |
|---|---|
| 流量 YTD | 先按上表可见累计值差分得 SQ |
| TTM | 连续 4 个财政季 SQ 之和；缺口 → 不可计算 |
| Accruals / OCF 地板平均资产 | `avg_total_assets=(TA_t+TA_{t−4})/2`；两端均须 PIT 可见 |
| Accruals 分母 | 必须用年度期间平均总资产；**禁止**静默退化为期末资产 |
| Persistence 季度平均资产 | `avg_TA_quarter=(TA_t+TA_{t−1})/2`；**不得**复用应计 `(TA_t+TA_{t−4})/2` |
| Persistence \(E_t\) | `single_quarter_net_profit_t / avg_TA_quarter_t`；相邻配对两端均须当前 KT 可见；禁跨缺失拼接 |
| Persistence AR(1) 窗 | 截至当前可用季的最近 12 个日历季；≥8 组有效相邻配对；ρ 不可计算无替代值 |
| 宇宙 | CSI300 PIT **严格历史成分**；禁止最新成分倒推 |
| 年度 | Q4 可作子集分析；主因子口径仍为 TTM 或 SQ 窗 |

## 停牌 / 退市 / 缺失财报

| 情形 | 财务因子 PIT | 说明 |
|---|---|---|
| 停牌 | 仍可按可见财报计算因子值 | 可交易性留给交易层 |
| 退市 | 停更；历史 as-of 保留 | 不前视补数 |
| 财报缺失 / 季缺口 | 标记不可计算 | 禁止用邻期或未来填补 |
| missing_announce | 该 period/revision 不进入可见集 | 覆盖率单独监控 |

## as-of 计算伪流程（规范，非执行）

```
for KT in evaluation_dates:
  visible = filings where available_time <= KT
  build SQ (Q1/H1/9M/FY diffs) / TTM / avg_total_assets / avg_TA_quarter / E / AR1 windows from visible only
  emit factor or explicit reason_code; if rho incomputable emit no substitute
```

本包 **不执行** 上述计算（`factor_calculation_authorized=false`）。
