# Earnings_Quality_Factor_Spec_v1

> **正式冻结裁决：`FROZEN`**（ChatGPT）
> 因子计算 / IC / 训练 / 回测：**尚未授权**。Paper=NO，Live=NO。


- 母项目：`Earnings_Quality_Research_v1`
- 本包：`Earnings_Quality_Factor_Spec_v1`
- 阶段：FACTOR_SPECIFICATION（仅协议；**不**计算因子值 / IC / 收益）
- status：**FROZEN**（`NI_MIN_ABS=0.01 CNY` 已按 ChatGPT 裁决写入；open_freeze 已清空；协议已 FROZEN；≠「研究通过」/ Alpha PASS；因子计算尚未授权）
- Paper=NO；Live=NO
- 授权硬边界：`factor_calculation_authorized=false`；`ic_calculation_authorized=false`；`training_authorized=false`；`backtest_authorized=false`；`parameter_search_authorized=false`

## 0. 范围与非目标

### 本包做什么
- 按 ChatGPT 最终裁决统一四个独立因子（三质量 + 一增长率对照）的精确定义、PIT、异常与覆盖率验收口径。
- **本轮**仅写入 `eq_ocf_to_net_profit` 的 `NI_MIN_ABS = 0.01 CNY`（源披露精度下限）；**不**计算因子 / IC / 收益；**不**改其它三因子公式。
- **不**按历史 IC / 收益反改定义。
- **不**计算因子值 / IC / 分层 / 收益；不训练；不回测；不搜参。

### 本包不做什么
- 不物化新因子列、不跑全量诊断、不训练、不回测、不开 Paper/Live。
- 不修改 EP / Ridge / LightGBM / Quant_Model_Research_v2 / 2027 前瞻协议 / EP Forward / Ridge CLOSED 包。

### 上游约束（只读引用）
- `Earnings_Quality_Data_Readiness_Audit_v1` = PASS / DATA_READY。
- DATA_READY ≠ 因子质量通过 ≠ 假设成立。
- 保留：`publish≡available` 不证明真实公告墙钟；`missing_announce` 需后续按年/行业/规模监控；墙钟精度 = PARTIAL。

### 裁决落地说明
Persistence 季度平均资产口径已写入；本轮按 ChatGPT 裁决写入 `NI_MIN_ABS=0.01 CNY`（源披露精度下限，非经济门槛）并关闭对应 open_freeze。status 仍为 `READY_FOR_FINAL_REVIEW`，**不得**自行标 `FROZEN`。

---

## 1. 原始字段 → 因子字段映射

| 用途 | 原始 / 中间字段 | CSMAR / 口径 | 层 | 因子消费 |
|---|---|---|---|---|
| 归母净利润（流量 YTD） | `net_profit_parent` | 归属于母公司所有者的净利润；合并(A)；CNY | statements | 四因子主定义共用 |
| 扣非净利润（敏感性） | `net_profit_deducted` | 扣非归母净利润；合并(A) | statements | **仅独立敏感性诊断**；不得替代主定义；不得与主结果混合 |
| 经营现金流净额（流量 YTD） | `cash_from_operations` | 经营活动产生的现金流量净额；合并(A) | statements | Accruals / OCF-NI |
| 资产总计（时点） | `total_assets` | 资产总计；合并(A) | statements | Accruals 分母；Persistence 季度标准化；OCF-NI 相对地板 |
| 单季归母净利 | `net_profit_sq` / `single_quarter_net_profit` | YTD 累计按财政季差分（见 §6.0）；连续季 | 中间态 | YoY；Persistence 分子 |
| 年度期间平均总资产 | `avg_total_assets` | `(TA_t + TA_{t−4}) / 2`；两端均须 PIT 可见 | 中间态 | **仅** Accruals；OCF-NI 相对地板 |
| 季度期间平均总资产 | `avg_TA_quarter` | `(TA_t + TA_{t−1}) / 2`；两端均须 PIT 可见 | 中间态 | **仅** Persistence 分母；**不得**复用应计 `(TA_t+TA_{t−4})/2` |
| 资产标准化单季盈利 | `E_t = single_quarter_net_profit_t / avg_TA_quarter_t` | Persistence 专用序列 | 中间态 | `eq_earnings_persistence` |
| TTM 归母净利 | `net_income_ttm` | sum(SQ net_profit_parent, 连续 4 季) | pit_metric | Accruals / OCF-NI |
| TTM 经营现金流 | `cash_from_operations_ttm` | sum(SQ cash_from_operations, 连续 4 季) | pit_metric | Accruals / OCF-NI |
| 公告可用时点 | `available_time` | 公告日历；date-only→UTC16 | announce | 一律 as-of 门控 |
| 修订号 | `revision` / `is_restatement` | 修订可见回放 | announce/statements | PIT 修订规则 |

详细机读表见：`field_mapping_spec.json` / `field_mapping_spec.csv`。

---

## 2. 三因子 + 增长率对照：公式与方向

> `eq_net_profit_yoy` **不是**持续性因子；仅作增长率对照，禁止与 `eq_earnings_persistence` 混称。

| factor_id | 名称 | 公式（裁决定稿） | 期间口径 | 方向（质量语义） | 备注 |
|---|---|---|---|---|---|
| `eq_accruals_ratio` | Accruals Ratio | `(NI_TTM − OCF_TTM) / avg_total_assets` | 分子分母对齐 TTM 窗 | **越低越好** | 分母 = 年度期间平均资产 `(TA_t+TA_{t−4})/2`；禁止静默退化为期末资产 |
| `eq_ocf_to_net_profit` | OCF to Net Profit | `OCF_TTM / NI_TTM` | 同 TTM 窗 | **越高越好**（主排序仅正 NI 合格样本） | 相对地板 + 绝对技术地板；负 NI 不进主排序 |
| `eq_net_profit_yoy` | Net Profit YoY（增长率） | `(SQ_t − SQ_{t−4}) / \|SQ_{t−4}\|` | 单季同比 | **非质量方向**；**不得**称为盈利持续性 | 低基数失真不进主排序；保留标签 |
| `eq_earnings_persistence` | Earnings Persistence | 滚动 OLS：`E_t = α + ρ E_{t−1}` 的 `ρ` | 最近 12 个日历季 / ≥8 组有效相邻配对 | **ρ 越高越好** | `E_t = SQ_t / avg_TA_quarter_t`；`avg_TA_quarter=(TA_t+TA_{t−1})/2`；禁跨缺失拼接；ρ 不可计算时无替代值 |

机读表：`formula_direction_table.json` / `.csv`。

---

## 3. 因子 1：`eq_accruals_ratio`（Accruals Ratio）

### 3.1 精确定义（裁决：保留平均总资产）
\[
\text{eq\_accruals\_ratio}_{i,t}
= \frac{\text{NI\_TTM}_{i,t} - \text{OCF\_TTM}_{i,t}}
{\text{avg\_total\_assets}_{i,t}}
\]

其中 `NI_TTM = net_income_ttm`，`OCF_TTM = cash_from_operations_ttm`。

### 3.2 字段口径
- **净利润**：`net_profit_parent`（归母净利润），**不是**净利润总额、**不是**扣非。
- **经营现金流**：`cash_from_operations`。
- **合并口径**：仅合并报表（编码 A）。
- **单位**：CNY；比率无量纲。

### 3.3 季度 / TTM
- 流量科目披露为 **YTD 累计** → 先差分得 **单季 SQ**（构造规则见 §6.0），再对连续 4 个财政季求和得 **TTM**。
- 任一季缺口 → 该 as-of 下 TTM **不可计算**（`INCOMPUTABLE_TTM_GAP`），禁止用非连续季凑合。
- 主定义统一为 **TTM**。

### 3.4 平均总资产（冻结；**仅 Accruals / OCF-NI 地板**）
\[
\text{avg\_total\_assets}_{i,t}
= \frac{\text{TA}_{i,t}^{\text{PIT}} + \text{TA}_{i,t-4}^{\text{PIT}}}{2}
\]

规则：
1. `total_assets` 为资产负债表**时点**值，不做 YTD 差分。
2. `TA_t` 与 `TA_{t−4}` 计算时点均须 `available_time ≤ KT` 可见。
3. 任一端缺失 / 非有限 → `INCOMPUTABLE_AVG_ASSETS`。
4. `avg_total_assets ≤ 0` 或低于绝对技术地板 `TA_MIN_ABS`（默认 `1e6` CNY）→ `INCOMPUTABLE_ASSET_FLOOR`。
5. **禁止**静默退化为期末资产；legacy `accruals_ratio`（期末资产分母）仅作对照，不得与主定义混用。
6. **本公式不得**用作 Persistence 的 `E_t` 分母（Persistence 用 §6.1 的相邻季平均）。

### 3.5 方向与极端值
- 质量语义：**应计越低越好**。
- 评价层可对原始值做 1%/99% winsor；**定义层不按 IC 调阈值**。
- `|eq_accruals_ratio| > 5`：保留原值 + `OUTLIER_ABS_GT5`。
- `|TA_t / TA_{t−4} − 1| > 2`：打标 `ASSET_JUMP`；默认仍计算。

### 3.6 不可计算条件
`NI_TTM` / `OCF_TTM` / `avg_TA` 任一缺失；TTM 季缺口；资产非正/低于地板；非有限浮点。

---

## 4. 因子 2：`eq_ocf_to_net_profit`（OCF / Net Profit）

### 4.1 精确定义
\[
\text{eq\_ocf\_to\_net\_profit}_{i,t}
= \frac{\text{OCF\_TTM}_{i,t}}{\text{NI\_TTM}_{i,t}}
\]

分子、分母必须同属一个连续 4 季 TTM 窗。

### 4.2 NI_TTM 单位 / 精度 / 换算（有证据；非经验编造）

| 项 | 定稿事实 | 证据依据 |
|---|---|---|
| 原始字段 | `net_profit_parent`（YTD 累计归母净利润） | Data Readiness `field_mapping` / statements 层 |
| 原始币种标签 | `currency = CNY`（全表唯一） | statements parquet `currency` 列；上游 `unit_currency=PASS` |
| 金额单位 | **CNY 元（原币）**；**不是**万元 / 千元 | 量级：YTD abs 中位数约 6e7、TA abs 中位数约 3e9；与「元」一致；adapter 无 ×10000 |
| 单位换算 | **恒等换算**：CSMAR 数值 → `float(value)` 直写；**无**万元↔元缩放 | `csmar_adapter` 解析路径无 scale 因子 |
| 源披露精度 | CSMAR 宽表数值字符串小数位 **median=p90=max=2** → **0.01 CNY（分）** | 本地国泰安季度合并 CSV 抽样字符串小数位 |
| staging 存储 | `value` 为 float64；可出现 >2 位小数伪影 | statements parquet dtype=double；**不得**把浮点伪影当作更高披露精度 |
| `NI_TTM` | `net_income_ttm = sum(SQ net_profit_parent, 连续 4 季)` | PIT metrics `unit=currency`；继承 **CNY 元**；无额外年化/缩放 |
| TTM 精度 | 由 YTD 差分再求和导出；**无独立厂商精度声明** | 仅能继承源字段 0.01 CNY 量级；差分/求和会放大舍入，但幅度仍远小于「百万元」启发式 |

### 4.3 相对地板 + 绝对技术地板（`NI_MIN_ABS` 已裁决）

**三项主排序条件（须同时满足，AND）：**
1. `NI_TTM > 0`
2. `abs(NI_TTM) ≥ 0.1% × avg_total_assets`（相对地板 / 经济分母保护；`avg_total_assets=(TA_t+TA_{t−4})/2`）
3. `abs(NI_TTM) ≥ NI_MIN_ABS = 0.01 CNY`（绝对技术地板 = 源披露精度下限）

任一不满足 → 不进主排序；相对/绝对近零地板失败 → `NEAR_ZERO_NI` 强制缺失。

| 条件 | 处理 | 标记 / 主排序 |
|---|---|---|
| `NI_TTM` 缺失 / 非有限 | 不计算 | `MISSING_NI` |
| `OCF_TTM` 缺失 | 不计算 | `MISSING_OCF` |
| `avg_total_assets` 不可得（两端可见性/地板失败） | 相对地板无法判定 → 不计算 | `INCOMPUTABLE_AVG_ASSETS` / `INCOMPUTABLE_ASSET_FLOOR` |
| `\|NI_TTM\| < 0.1% × avg_total_assets` | **强制缺失** | `NEAR_ZERO_NI`；**不进主排序** |
| `\|NI_TTM\| < 0.01 CNY`（`NI_MIN_ABS`） | **强制缺失**（源精度下限） | `NEAR_ZERO_NI`；**不进主排序** |
| `NI_TTM < 0` 且已过相对与绝对地板 | 保留有符号值 + 旗标 | `NEGATIVE_NI`；**不进主排序** |
| 上述三项主排序条件均满足 | 主排序合格样本 | 无近零/负 NI 硬缺失 |

#### 绝对技术地板数值状态：**已裁决**

| 项 | 定稿 |
|---|---|
| 符号 | `NI_MIN_ABS` |
| 单位 | **CNY 元**（与 `NI_TTM` 同单位；比较前**无需**再换算） |
| 具体数值 | **`0.01` CNY**（ChatGPT 裁决） |
| 含义 | **仅**源披露精度下限 / 最小可表示非零金额；**不是**经济有效性门槛 |
| 经济分母保护 | 仍由相对地板 `0.1% × avg_total_assets` 承担 |
| 依据 | 已验证源披露精度 = 0.01 CNY；裁决将其定为绝对技术地板数值；旧稿默认 1e6 **仍作废** |
| 触发后处理 | `abs(NI_TTM) < 0.01 CNY` → 值强制缺失 + `NEAR_ZERO_NI` + **不进主排序**（与相对地板相同标签） |
| 数据质量异常 | 若源数据出现比 0.01 **更粗**精度或单位不一致 → **数据质量异常**；**不得**静默换算 / 缩放 |
| 禁止 | 不得按 IC/收益搜参改数；不得把 `0.01` 解读为经济门槛；不得静默沿用无证据 `1e6` |

说明：
- 相对地板与绝对地板**任一**触发近零 → `NEAR_ZERO_NI`。
- 负 NI **保留有符号值**，但**不进主排序**；质量解释须与盈利样本隔离。
- 地板是可计算性 / 防误导规则，**不是**按 IC 搜参结果。
- 相对地板所用 `avg_total_assets` 仍为年度期间平均 `(TA_t+TA_{t−4})/2`（与 Accruals 同口径；与 Persistence 季度平均分离）。
- `open_freeze_point eq_ocf_to_net_profit_NI_MIN_ABS_numeric` **已关闭**；本包 status 仍为 `READY_FOR_FINAL_REVIEW`，**不得**自行标 FROZEN。

### 4.4 方向
- 主排序（正 NI 合格样本）：比率越高 → 现金含量越高 → 质量越好。
- 全样本直接按数值排序不安全；须报告 `NEGATIVE_NI` / `NEAR_ZERO_NI` 占比。

### 4.5 覆盖率统计
- 主覆盖率分子 = 主排序合格且有限值样本。
- 另报：`finite_incl_negative_ni_rate`、`positive_ni_eligible_rate`、`near_zero_ni_rate`（本包只定口径，不跑全量）。

---

## 5. 增长率对照：`eq_net_profit_yoy`（**不是**持续性）

### 5.1 定义（裁决：通过）
\[
\text{eq\_net\_profit\_yoy}_{i,t}
= \frac{\text{SQ}_{t} - \text{SQ}_{t-4}}{|\text{SQ}_{t-4}|}
\]

- `SQ` = `single_quarter_net_profit`（按 §6.0 由 YTD `net_profit_parent` 差分）；`t−4` = 去年同季。
- 命名与文档中**禁止**称为「盈利持续性」。

### 5.2 标签体系（必须区分并打标）

| 标签 | 条件（摘要） | 主排序 |
|---|---|---|
| `NORMAL_GROWTH` | 两端同号为正、过低基数地板、非异常扭亏语境 | 可进 |
| `LOW_BASE` | `\|SQ_{t−4}\|` 低于低基数地板（或相对失真规则触发） | **不进主排序**；可保留诊断标签 |
| `LOSS_TO_PROFIT` | `SQ_{t−4}<0` 且 `SQ_t>0`（由亏转盈） | **不进主排序**；保留标签 |
| `PROFIT_TO_LOSS` | `SQ_{t−4}>0` 且 `SQ_t<0`（由盈转亏） | **不进主排序**；保留标签 |
| `CONTINUED_LOSS` | `SQ_t<0` 且 `SQ_{t−4}<0`（持续亏损） | **不进主排序**；保留标签 |

硬缺失：
- lag SQ 缺失 / 非有限 → `MISSING_LAG_SQ`。
- 低基数失真 → 值可缺省或不进主排序，但标签保留为 `LOW_BASE`。
- `|yoy| > 5` → 保留 + `OUTLIER_ABS_GT5`。

### 5.3 方向警示
- YoY **不得**单独当作盈利质量或持续性证据。
- 与 `eq_earnings_persistence` 必须分列、分评、分覆盖率。

---

## 6. 因子 3：`eq_earnings_persistence`（资产标准化 AR(1)）

### 6.0 单季净利润构造（共用；Persistence / YoY / TTM 差分上游）

设财政年累计披露：`Q1_cum`、`H1_cum`（半年）、`9M_cum`（前三季）、`FY_cum`（全年）。单季归母净利润：

| 财政季 | 构造 |
|---|---|
| Q1 | `Q1 = Q1_cum` |
| Q2 | `Q2 = H1_cum − Q1_cum` |
| Q3 | `Q3 = 9M_cum − H1_cum` |
| Q4 | `Q4 = FY_cum − 9M_cum` |

PIT / 修订硬规则：
1. 差分所涉**全部**累计财报，在计算时点均须 `available_time ≤ KT` 可见。
2. **禁止**用后来修订 / 后来发布回填历史 as-of。
3. 差分所需任一端不可用 / 非有限 → 该季 `single_quarter_net_profit` **不可计算**（`INCOMPUTABLE_SQ_DIFF`），**禁止**静默填补。
4. 修订仅影响其 `available_time` 之后的 as-of；历史 as-of 不变。

### 6.1 精确定义（本轮校正：季度平均资产）
盈利序列为**资产标准化**：
\[
E_t = \frac{\text{single\_quarter\_net\_profit}_t}{\text{avg\_TA\_quarter}_t}
\]
其中
\[
\text{avg\_TA\_quarter}_t = \frac{\text{TA}_t + \text{TA}_{t-1}}{2}
\]

硬约束：
1. **不得**用应计的 `(TA_t + TA_{t−4}) / 2` 作为本因子季度标准化分母。
2. `TA_t` 与 `TA_{t−1}` 计算时点均须 `available_time ≤ KT` 可见；任一端缺失 / 非有限 → 该期 `E_t` 不可用（`INCOMPUTABLE_AVG_ASSETS`）。
3. `avg_TA_quarter ≤ 0` 或低于 `TA_MIN_ABS` → `INCOMPUTABLE_ASSET_FLOOR`；该期 `E_t` 不可用。
4. `single_quarter_net_profit_t` 不可计算 → 该期 `E_t` 不可用。

滚动 OLS：
\[
E_t = \alpha + \rho\, E_{t-1} + \varepsilon_t
\]
因子值 = \(\hat\rho\)。**ρ 不可计算时不产生替代值**（无默认 ρ、无邻期借用、无缩短窗凑合输出）。

### 6.2 窗口与最少观测（校正定稿）
| 参数 | 定稿 | 说明 |
|---|---|---|
| `window_definition` | **截至当前可用季度的最近 12 个日历季度** | 按日历季滚动；仅 `available_time ≤ KT` 的季进入候选 |
| `window_quarters` | **12** | 最近 12 个日历季 |
| `min_pairs` | **8** | 至少 **8** 组有效**相邻**季度配对 |
| `require_adjacent` | **true** | 配对必须为相邻日历季 \((E_t, E_{t-1})\) |
| `forbid_stitch_across_missing` | **true** | **缺失季不得跨越拼接** |
| `pair_availability` | 两端均当前 KT 可见 | 每对两期均须当前 KT 下可用 |
| `min_var_E` | `> 0` | \(\mathrm{Var}(E_{t-1})=0\) → 不可计算 |

### 6.3 必须落盘的回归元数据（计算包义务；本包只定口径）
每次 as-of 输出须保存（或在不可计算时同等记录）：
| 字段 | 含义 |
|---|---|
| `n_valid_pairs` | 有效相邻配对数 |
| `window_start_quarter` | 窗口起始季 |
| `window_end_quarter` | 窗口截止季 |
| `regression_status` | 如 `OK` / `INCOMPUTABLE` |
| `incomputable_reason` | 原因码；可计算时为空 |
| `rho` | 仅 `regression_status=OK` 时有限值；否则**缺省，无替代** |

### 6.4 PIT / 禁止未来
1. 仅 `available_time ≤ KT` 的财报进入序列。
2. **禁止**未来财报；**禁止**用最新倒推历史 as-of。
3. 修订仅影响其 `available_time` 之后的 as-of。
4. 不可计算须显式原因码，禁止静默填补。

### 6.5 异常与不可计算
| 条件 | 标记 |
|---|---|
| 有效相邻配对 < 8 | `INSUFFICIENT_HISTORY` |
| 窗内日历季不连续 / 跨缺失拼接会被需要 | `HISTORY_GAP` |
| 单季净利润差分所需累计不可见 | `INCOMPUTABLE_SQ_DIFF`（该期无效） |
| 某期 `E` 因季度平均资产不可得 | `INCOMPUTABLE_AVG_ASSETS` / `INCOMPUTABLE_ASSET_FLOOR`（该期无效） |
| OLS 失败 / 非有限 ρ | `OLS_FAIL`（不产生替代 ρ） |
| 解释变量零方差 | `ZERO_VARIANCE` |
| 窗内超高波动（可选诊断） | `HIGH_VOL_WINDOW`（仍可输出 ρ） |

### 6.6 方向
- \(\hat\rho\) **越高越好**（持续性越强）。
- \(\hat\rho < 0\) 允许保留（均值回复），不作缺失。
- **不得**与 `eq_net_profit_yoy` 合成同一因子。

### 6.7 与已有代理的关系
- 已有 PIT：`net_profit_yoy`、`earnings_volatility` **不是**本包 `eq_earnings_persistence`。
- 旧候选「水平未标准化 AR(1)」已废止。
- 上一版误用 `(TA_t+TA_{t−4})/2` 作 Persistence 分母已废止；主定义为相邻季平均资产标准化。

---

## 7. 扣非净利润（敏感性）

- `net_profit_deducted` **仅**用于独立敏感性诊断。
- **不得**替代任一主因子定义。
- **不得**与主结果混合报告为同一结论。
- 敏感性须另开诊断 id / 报表分区，且须在授权计算包中单独声明。

---

## 8. PIT as-of 计算规则（共同；纪律不变）

详见 `pit_asof_rules.md` / `pit_asof_rules.json`。摘要：

1. **唯一时间门控**：`available_time ≤ KT`；**禁止**用 `report_period_end` 替代。
2. **修订可见回放**；禁止 last-write-wins 覆盖历史 as-of。
3. **禁止**报告期替代可用时点；**禁止**最新倒推；**禁止**未来补历史。
4. 墙钟：`publish≡available` → asof PIT 可用；盘后精确墙钟 = PARTIAL。
5. 停牌 ≠ 财务缺失；退市后停更，不前视回填。
6. `missing_announce` 不得臆造 available_time；覆盖率单列监控。

---

## 9. 异常值与缺失值处理规范（共同）

详见 `outlier_missing_rules.md` / `.json`。

| 层 | 允许 | 禁止 |
|---|---|---|
| 定义 / 可计算性 | 标缺失、旗标、不可计算原因码 | 按 IC 改公式；静默填补；期末资产静默退化；ρ 不可计算时给替代值 |
| 评价预处理（后续包） | winsor、行业/市值中性化（若授权） | 回写改本规格主公式 |
| 交易层 | 停牌/涨跌停规则 | 用交易状态改写财务定义 |

---

## 10. 覆盖率与可计算性验收标准（可计算性门槛，非有效性）

详见 `coverage_acceptance_criteria.md` / `.json`。

### 10.1 宇宙
- **CSI300 PIT 严格历史成分**（与 Data Readiness 一致）；不得用最新成分倒推历史。

### 10.2 统一门槛（裁决定稿；四因子共用可计算性门槛）
| 指标 | 下限 |
|---|---|
| 全样本平均覆盖率 | **≥ 90%** |
| 日度截面覆盖率中位数 | **≥ 90%** |
| 日度截面覆盖率 P10 | **≥ 85%** |
| 有效行业-年度分组覆盖率 | **≥ 70%**（仅分组有效样本 **≥ 10** 才纳入该统计） |

- 覆盖率 = 可计算有限值且通过该因子主排序硬门槛的样本数 / 当日宇宙成分数。
- 本门槛衡量**可计算性**，**不是**因子有效性 / IC / 收益通过。

### 10.3 失败语义
- 不足 → **`DATA_COVERAGE_FAIL`**。
- **禁止**降标宣称通过；禁止为凑覆盖率放宽 PIT、静默填补、缩短 AR(1) 窗或改公式（除非 ChatGPT 显式改规格）。

### 10.4 切面监控
- 另报 year × industry × size；`missing_announce` 触及率按切面监控。
- 切面相对全截面低 20pct 以上 → `COVERAGE_SKEW` 预警（不自动改定义）。

---

## 11. 与现有 fund_cn 物化指标的差异声明

| 物化 metric | 本包 factor_id | 差异 |
|---|---|---|
| `accruals_ratio` | `eq_accruals_ratio` | 分母：期末 TA → **年度期间平均 TA (t 与 t−4)**；禁止静默退化 |
| `ocf_to_net_profit` | `eq_ocf_to_net_profit` | 增加相对地板 `0.1%×avg_TA` + 绝对技术地板；负 NI 不进主排序 |
| `net_profit_yoy` | `eq_net_profit_yoy` | 公式同；明确非持续性；五类标签；低基数等不进主排序 |
| （无） | `eq_earnings_persistence` | **相邻季平均资产**标准化单季净利 AR(1)；最近 12 日历季 / ≥8 有效相邻配对；ρ 不可计算无替代 |

在 `factor_calculation_authorized=false` 期间，禁止为对齐本规格而改写生产 metrics 或重算全库。

---

## 12. 相对上一版变更要点

1. **本轮（ChatGPT 裁决写入）**：`NI_MIN_ABS = 0.01 CNY`（源披露精度下限 / 最小可表示非零金额；**非**经济有效性门槛）；撤销 UNRESOLVED；关闭 `eq_ocf_to_net_profit_NI_MIN_ABS_numeric`；三项 AND 主排序定稿；粗精度/单位不一致 → 数据质量异常、禁静默换算。
2. **上一轮已写入（保持）**：`NI_TTM` 单位=CNY 元、恒等换算、源精度证据；相对地板 0.1%×avg_TA；`NEAR_ZERO_NI` / `NEGATIVE_NI` 逻辑；旧稿 1e6 作废。
3. **更早轮次（保持）**：Persistence `avg_TA_quarter=(TA_t+TA_{t−1})/2`；单季 Q1/H1/9M/FY 差分 PIT；AR(1) 12 日历季 / ≥8 相邻配对 / 无跨缺失拼接 / ρ 无替代。
4. **保持不变**：Accruals `(TA_t+TA_{t−4})/2`；YoY 非持续性；扣非仅敏感性；覆盖率门槛；PIT/修订规则；**不改**其它三因子公式。
5. **status**：仍为 **`READY_FOR_FINAL_REVIEW`**；仍不得标 FROZEN / 研究通过 / Alpha PASS。

---

## 13. 授权与完整性声明

- 未计算因子值 / IC / 分层 / 收益；未训练；未回测；未搜参。
- Paper=NO；Live=NO。
- 未修改受保护包（EP Forward、Quant_Model_Research_v2、Ridge CLOSED、2027 前瞻协议等）。
- status 仅为 `READY_FOR_FINAL_REVIEW`，**不是** FROZEN / 研究通过 / Alpha PASS。
