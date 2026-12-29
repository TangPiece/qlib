# 异常值与缺失值处理规范 — Earnings_Quality_Factor_Spec_v1

## 原则

1. **定义层**只决定：可计算 / 不可计算 / 旗标 / 是否进入主排序；不做静默填补。
2. **禁止**按历史 IC / 收益调整公式、地板或 winsor 阈值并回写本规格。
3. 评价层 winsor / 中性化属后续授权包；不得改变本包主公式。
4. **禁止**用期末资产静默替代平均总资产。
5. **禁止**在 Persistence ρ 不可计算时产生替代值。

## 数值地板

| 符号 | 状态 / 定稿 | 用途 |
|---|---|---|
| `TA_MIN_ABS` | 1e6 CNY（既有；本轮未改） | 平均总资产绝对技术地板（Accruals / Persistence 季度平均均适用） |
| `NI_REL_FLOOR` | **0.1% × avg_total_assets**（定稿） | OCF/NI 相对近零地板（`avg_total_assets=(TA_t+TA_{t−4})/2`） |
| `NI_MIN_ABS` | **`0.01` CNY**（ChatGPT 裁决；单位=CNY 元） | OCF/NI 绝对技术地板 = **源披露精度下限 / 最小可表示非零金额**；**不是**经济有效性门槛；旧稿默认 1e6 **作废** |
| `NI_SQ_MIN_ABS` | 1e5 CNY（既有；本轮未改） | 单季净利润低基数门槛（YoY） |
| `OUTLIER_ABS` | 5 | 绝对值过大打标（不删除） |

### NI_TTM 单位 / 精度（绝对地板比较前提）
- 单位：CNY **元**（原币）；`currency=CNY`；adapter **恒等换算**（无万元缩放）。
- 源披露精度：CSMAR 数值字符串小数位 ≤2 → **0.01 CNY**。
- `NI_TTM` 与 `NI_MIN_ABS=0.01` 同以 CNY 元比较；**无需**单位换算。
- `NI_MIN_ABS` **含义**：仅数据表示精度下限；经济分母保护仍由 `0.1% × avg_total_assets` 承担。
- 若源数据出现比 0.01 **更粗**精度或单位不一致 → **数据质量异常**；**不得**静默换算。

## 统一原因码 / 标签

| code | 适用 | 含义 |
|---|---|---|
| `MISSING_NI` | Accruals / OCF-NI | 净利润 TTM 缺失 |
| `MISSING_OCF` | Accruals / OCF-NI | 经营现金流 TTM 缺失 |
| `INCOMPUTABLE_TTM_GAP` | Accruals / OCF-NI | TTM 所需季不连续 |
| `INCOMPUTABLE_SQ_DIFF` | YoY / Persistence / TTM 上游 | 单季差分所需累计财报在 KT 不可见 |
| `INCOMPUTABLE_AVG_ASSETS` | Accruals / OCF-NI / Persistence | 对应平均资产两端缺一或不可见 |
| `INCOMPUTABLE_ASSET_FLOOR` | Accruals / OCF-NI / Persistence | 平均资产 ≤0 或低于 `TA_MIN_ABS` |
| `NEAR_ZERO_NI` | OCF-NI | \|NI\| 低于相对或绝对地板 → **强制缺失；不进主排序** |
| `NEGATIVE_NI` | OCF-NI | NI\<0（保留有符号比率；**不进主排序**） |
| `MISSING_LAG_SQ` | YoY | 去年同季 SQ 缺失 |
| `NORMAL_GROWTH` | YoY | 正常增长标签（可进主排序） |
| `LOW_BASE` | YoY | 低基数；**不进主排序**；保留标签 |
| `LOSS_TO_PROFIT` | YoY | 由亏转盈；不进主排序；保留标签 |
| `PROFIT_TO_LOSS` | YoY | 由盈转亏；不进主排序；保留标签 |
| `CONTINUED_LOSS` | YoY | 持续亏损；不进主排序；保留标签 |
| `OUTLIER_ABS_GT5` | 多因子 | \|value\|>5 旗标 |
| `ASSET_JUMP` | Accruals | 资产同比阶跃过大旗标 |
| `INSUFFICIENT_HISTORY` | Persistence | 有效相邻配对不足 8 |
| `HISTORY_GAP` | Persistence | 窗内日历季不连续 / 禁止跨缺失拼接 |
| `ZERO_VARIANCE` | Persistence | AR(1) 解释变量零方差 |
| `OLS_FAIL` | Persistence | 回归失败 / 非有限 ρ；**不产生替代 ρ** |
| `MISSING_ANNOUNCE` | 共同 | 无公告挂接，不可见 |
| `DATA_COVERAGE_FAIL` | 覆盖率验收 | 可计算性门槛不足；禁止降标宣称通过 |

## 因子特定规则摘要

### eq_accruals_ratio
- 分母 = `(TA_t + TA_{t−4}) / 2`；两端均须 available。
- 不可计算：TTM 缺口、平均资产不可得、资产地板。
- 方向：越低越好；极端值打标不截断为 0。
- **禁止**静默退化为期末资产。

### eq_ocf_to_net_profit
- 主排序三项 **AND**：`NI_TTM>0`；`|NI_TTM| ≥ 0.1%×avg_total_assets`；`|NI_TTM| ≥ NI_MIN_ABS(=0.01 CNY)`。
- 相对地板（经济分母保护）：`|NI_TTM| < 0.1% × avg_total_assets` → `NEAR_ZERO_NI` 强制缺失；**不进主排序**。
- 绝对技术地板：`|NI_TTM| < 0.01 CNY` → 同标 `NEAR_ZERO_NI` 强制缺失；**不进主排序**；`NI_MIN_ABS` 仅为源披露精度下限，**非**经济门槛。
- 任一主排序条件不满足 → 不进主排序；近零地板失败 → 强制缺失。
- `NEGATIVE_NI` → 可出有符号值 + 旗标；**不进主排序**。
- 分子分母期间必须同 TTM；单位均为 CNY 元；粗精度/单位不一致禁静默换算。

### eq_net_profit_yoy
- 五类标签：正常增长 / 低基数 / 由亏转盈 / 由盈转亏 / 持续亏损。
- 低基数失真及其他非正常标签：**不进主排序**，保留标签。
- **不是**持续性；**不得**称为盈利持续性。

### eq_earnings_persistence
- `E_t = single_quarter_net_profit_t / avg_TA_quarter_t`；`avg_TA_quarter=(TA_t+TA_{t−1})/2`。
- **不得**用应计 `(TA_t+TA_{t−4})/2` 作分母。
- 窗：截至当前可用季的最近 12 个日历季；至少 8 组有效相邻季度配对；每对两端均须当前 KT 可见。
- **不允许**跨缺失季拼接；禁未来财报；ρ 不可计算时无替代值。
- 须保存：`n_valid_pairs`、`window_start_quarter`、`window_end_quarter`、`regression_status`、`incomputable_reason`。
- 方向：ρ 越高越好。

### 扣非
- 仅独立敏感性诊断；不得替代主定义；不得与主结果混合。

## 停牌 / 退市
- 停牌 ≠ 财务缺失。
- 退市后无新值；不回填。
