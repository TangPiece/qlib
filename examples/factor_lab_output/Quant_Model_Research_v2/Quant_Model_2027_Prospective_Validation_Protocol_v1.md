# Quant_Model_2027_Prospective_Validation_Protocol_v1

> **状态：`FROZEN`（`PROTOCOL_FROZEN`）**
> ChatGPT **最终审阅通过**：`final_review = PASS`
> 协议正式冻结。**prospective_2027_executed = false**（仍不授权执行）。
> 本轮仅文档/gate 落地；未接 2027 数据、未预测、未训练、未回测、未进 P2/P3；未改 P1 产物 / Forward。
> Paper=NO，Live=NO。

## 冻结声明与授权

| 授权项 | 值 |
|---|---|
| protocol_freeze | **true** |
| connect_2027_data | false |
| generate_predictions | false |
| train | false |
| backtest | false |
| P2 | false |
| P3 | false |
| paper | false |
| live | false |
| prospective_2027_executed | **false** |

### 考试标准不可事后修改

本协议在 ChatGPT 最终审阅通过后即为 **FROZEN 考试标准**。自冻结起：

- **禁止**根据未来 2027 中间结果、正式结果或任何事后分析，修改门槛数值、ICIR 公式、月度定义、日截面有效样本规则、Handler、裁决码或评价时点。
- **禁止**为使结果「通过」而替换分母、放宽 cs_n、删除差日、改年化系数或重训模型。
- 任何变更须另开新协议版本并重新裁决；**不得**静默改写本 FROZEN 文本事后合规。

## 最终审阅项摘要（全部 PASS）

| 审阅项 | 结论 | 摘要 |
|---|---|---|
| thresholds_numeric | PASS | 门槛数值全部接受且锁定，不再改数值 |
| icir_rankicir_formula | PASS | mean/std(ddof=1)*sqrt(252)；先日截面再时间序列 |
| std_boundary | PASS | std <= 1e-12 → ICIR/RankICIR 不可计算；禁替换分母/强制赋值 |
| monthly_stability | PASS | 有效月≥15日；月度IC算术平均；正月严格>0；≥6；12月全报；不足→INSUFFICIENT_MONTHLY_SAMPLE |
| daily_cs_min5 | PASS | cs_n < 5 严格沿用 P1，不调整 |
| feature_handler | PASS | Fillna(0)+DropnaLabel；Inf不静默变0；禁改Handler |
| artifact_reproducibility | PASS | 指纹齐全；失败→FROZEN_MODEL_INTEGRITY_FAILURE；禁临时重训 |
| verdict_codes | PASS | PASS/FAIL/INSUFFICIENT_DATA/INTEGRITY_FAILURE 等裁决码完备 |
| no_execution_authorization | PASS | 不授权接数据/预测/训练/回测/P2/P3/Paper/Live |

## 0. 目的与边界

- **检验对象**：P1 **`V2_2026` Ridge**（Final Fit 至 2025-12-31）固定权重，对 2027 新数据的横截面预测能力。
- **严格前瞻**；模型老化是观察现象，**禁止**中途重训消除。
- 门槛 = 前瞻最低接受标准，**≠ 交易资格** / Paper / Live / 成本后盈利。
- COST_V1_CA = **BLOCKED**。

## 1. 冻结模型

| 项 | 指定 |
|---|---|
| 模型 | P1 `V2_2026` Ridge（唯一） |
| Final Fit | 至 2025-12-31 |
| 2027 | 同一权重；不重训、不更新、不覆盖 |
| 文件 | `ridge_model.pkl` |
| SHA256 | `9e9a8a83f6845276940629e682a6c37a299be2ee220d892632713927290bb15c` |
| 打分 | `score = Ridge.predict(X)` |

## 2. 正式评价门槛（预注册，数值冻结）

| 指标 | 门槛 |
|---|---|
| n_days 成熟有效 | ≥180 |
| Mean IC | ≥0.020 |
| Mean RankIC | ≥0.020 |
| ICIR | ≥0.50 |
| RankICIR | ≥0.50 |
| IC 正值日占比 | ≥50% |
| 月度 IC 稳定性 | 至少 6 个有效月份月度 IC **严格 > 0** |

门槛数值**锁定不变**（最终审阅接受，不再改数值）。

---

## 3. ICIR / RankICIR 公式（固定）

```
ICIR     = mean(daily_IC)     / std(daily_IC,     ddof=1) * sqrt(252)
RankICIR = mean(daily_RankIC) / std(daily_RankIC, ddof=1) * sqrt(252)
```

强制约束：

1. 仅使用**成熟有效交易日**的日度序列。
2. 先做**每日横截面** IC / RankIC，再对日度序列做时间聚合；**禁止**把所有股票×日合并后算整体相关。
3. 年化系数固定为 `sqrt(252)`；**禁止**改年化系数或改用 ddof=0。
4. **计算边界（正式解释，非新增表现门槛）**：若有效日数 < 2，或日度序列 `std(..., ddof=1) <= 1e-12`，则该 ICIR / RankICIR **不可计算**（记为不可用 / 非有限值）。
   - **不得**替换分母、抬高 std、或强制赋值为通过阈值以获取 PASS。
   - 该边界仅为数值稳定性定义，**不是**新增的表现类门槛。

Mean IC / Mean RankIC = 成熟有效日的日度 IC / RankIC **算术平均**。
IC 正值日占比 = (daily_IC > 0) 的天数 / 成熟有效日天数。

---

## 4. 月度稳定性（精确化）

| 规则 | 定义 |
|---|---|
| 有效月 | 该月成熟有效交易日数 **≥ 15** |
| 月度 IC | 该月有效日的日度 IC **算术平均** |
| 正 IC 月 | 月度 IC **严格 > 0**（`>`，不含 =0） |
| 通过条件 | **≥ 6** 个有效月满足月度 IC > 0 |
| 报告 | **12 个日历月全部报告** IC、RankIC、有效天数（含无效月） |
| 稳定性指标 | **只用 IC**；不改用 RankIC 判定月度稳定性 |
| 样本不足 | 有效月数 **< 6** → 裁决码 `INSUFFICIENT_MONTHLY_SAMPLE`（**不可判通过**） |

禁止只展示年度汇总；禁止剔除弱月后重报。

---

## 5. 每日横截面有效样本规则（复用 P1 冻结规则）

来源：P1 正式评价 `daily_ic_metrics`（训练脚本）及质量审计 `MIN_CS=5`。

### 5.1 P1 规则摘要（FROZEN，cs_n 阈值不调整）

1. 将 `pred` 与 `label(H20_B)` 按 index 对齐后 `dropna`。
2. 按交易日（MultiIndex 的 datetime 层）分组。
3. **若当日截面股票数 `cs_n < 5`，该日不计入 IC 序列**（严格沿用 P1；**不调整**该阈值）。
4. 当日 IC = Pearson；RankIC = Spearman。
5. 仅当统计量为有限值时计入日度序列。
6. **禁止**合并全部股票×日做整体相关。

### 5.2 每日必须记录

`n_csi300_pit`、`n_valid_pred`、`n_valid_label`、`n_ic_stocks`、`ic_included`、`exclude_reason`。

### 5.3 禁止

禁止事后删除差日；不满足日必须记原因。

---

## 6. 特征异常处理（复用 P1 Shared Handler）

- `infer_processors`: `Fillna(fields_group=feature, fill_value=0)`
- `learn_processors`: `DropnaLabel`
- 评价标签：H20_B + 成熟过滤
- 记录 Fillna 数量/比例；**Inf 不得静默变 0**
- 标签缺失 / 未成熟 / 特征异常分录
- **禁止**为提高覆盖改 Handler

---

## 7. 模型工件可复现性

必须保存：模型文件引用、SHA256、配置与特征列顺序指纹、每日输入矩阵指纹、每日预测 SHA256、程序版本与环境。

无法加载/预测 → `FROZEN_MODEL_INTEGRITY_FAILURE`：停止并保留错误证据；**禁止临时重训替代**。

宇宙：CSI300 **PIT**；禁止现成分替代历史。

---

## 8. 预测与评价分离

| 阶段 | 规则 |
|---|---|
| 生成预测 | **不读**未来标签 |
| 正式评价 | 标签成熟后由**独立评价程序**读标签 |
| 存储 | 预测与评价产物分离；不覆盖 P1 |

正式评价时点：**2028 年初之后**，且纳入评价的全部 H20 标签均已成熟。
- 2027 末信号的 H20 不在 2027 年内成熟
- 未成熟标签不作失败/零收益样本
- 报告：信号日期范围、标签成熟日期范围、有效交易日数、排除日期

---

## 9. 最终评价裁决

| 条件 | 裁决码 |
|---|---|
| 全部主要门槛 + 月度稳定性均满足 | `PROSPECTIVE_VALIDATION_PASS` |
| 样本充分，但任一主要门槛未满足 | `PROSPECTIVE_VALIDATION_FAIL` |
| 有效样本不足 | `INSUFFICIENT_DATA` |
| 有效月 < 6 | `INSUFFICIENT_MONTHLY_SAMPLE` |
| 工件完整性失败 | `INTEGRITY_FAILURE` / `FROZEN_MODEL_INTEGRITY_FAILURE` |
| ICIR/RankICIR 因 std≤1e-12 不可计算且该指标为必检项 | 不得强制 PASS；按不可计算/失败路径处理（非改门槛） |

**PASS ≠ 交易资格 / Paper / Live / 成本后盈利**。COST_V1_CA=BLOCKED。

---

## 10. 本轮明确未做

- 未接 2027 数据；未预测；未训练；未回测；未进 P2/P3
- 未改 P1 产物；未改 Forward；未重复审计 P1；未调用 AI Relay
