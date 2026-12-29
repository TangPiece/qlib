# Rolling21D_VolPrice_Spec_v1 — 修订规格（Revision）

> 状态：**SPEC_REVISED_PENDING_REVIEW**。本版只做规格修订与只读核验，不产生训练授权。  
> Paper=NO，Live=NO；EP Forward 未改。未训练、未计算 IC/RankIC、未分层、未回测、未搜参。  
> 证据：
> - [`LABEL_ADJUSTMENT_CHECK.json`](LABEL_ADJUSTMENT_CHECK.json)，由 [`label_adjustment_check_v1.py`](label_adjustment_check_v1.py) 生成；
> - [`REVISION_CHECKS.json`](REVISION_CHECKS.json)，由 [`revision_checks_v1.py`](revision_checks_v1.py) 生成；
> - [`DATA_FACTS.json`](DATA_FACTS.json)。
>
> 上一版：[`SPEC_DRAFT.md`](SPEC_DRAFT.md)（保留作历史）。后续训练与回测统一用 Qlib 原生 workflow（handler / dataset / model / record），不自写回测脚本。

## 1. 时点、Universe 与标签

| 项 | 冻结值 |
|---|---|
| Universe | CSI300 PIT（`csi300.txt` 历史区间） |
| 日历 | Qlib 交易日历；所有日期边界按日历下标计算 |
| 信号时点 | T 日收盘后 |
| 特征窗口 | **T-20 ~ T，共 21 个交易日（冻结）**，不使用 T+1 及之后任何数据 |
| 入场 / 出场 | T+1 开盘 / T+21 收盘（H=21） |
| 标签 | `Ref($close, -21) / Ref($open, -1) - 1` |

### 1.1 标签复权核验结果

结论：开盘价和收盘价使用**同一复权基准**，判 PASS。核验基于数据内部一致性，范围是 CSI300 历史上的全部 636 只成分股，区间 2016-11 ~ 2026-12。

| 检查 | 结果 |
|---|---|
| 实质除权日（\|factor 比 − 1\| > 0.5%） | 4,609 个；99.98% 为 factor 上升 |
| 复权隔夜跳空中位数绝对值：除权日 vs 普通日 | 0.43% vs 0.36%（同分布量级） |
| 原始价隔夜跳空中位数：除权日 | −1.67%（原始价出现除权缺口，复权价没有） |
| 日内 OHLC 关系违例（high < max(open, close) 或 low > min(open, close)） | 0 / 1,408,251 |
| vwap 落在 [low, high] 之外的行（容差 0.1%） | 0 |
| 标签：Qlib 表达式 vs 按日历位移手算 | 最大差 0.0，可复现 |
| 复权基准是否随新数据回改历史 | 与更早的数据快照（末日 2026-12-16）对比：636 只股票的历史 close 和 factor 全部未变；期间有 3 只发生实质除权（含 SH600519），其历史也未被改写 |
| 外部公司行为核对 | **UNVERIFIED**（未接入交易所公告，无法核对 factor 数值与真实分红送转是否一致） |

字段口径（经验核实）：

- `$open/$high/$low/$close/$vwap` 是复权价，复权价 = 原始价 × `$factor`。复权基准固定，factor 在每次分红送转时上升。
- `$adjclose` 等于 `$close` × 常数（每只股票内部为常数），即同一套复权、不同基准，本规格不使用。
- `$volume` = 原始手数 ÷ `$factor`（复权成交量，跨除权日连续）。`$amount` 是原始成交额，单位千元：`$amount = 0.1 × $vwap × $volume` 对所有行成立（偏差 < 1e-7）。
- `$change` 是**原始价**的收盘涨跌幅，除权日包含除权缺口，与复权收益不同。
- 标签的经济含义：T+1 开盘到 T+21 收盘的**复权收益**，等价于分红再投资、送转中性化后的持有收益。6.7% 的样本在标签区间内有实质除权；这些样本中，复权标签比原始价收益高，中位数高 1.90%。

## 2. 主样本规则（实验 A、B 共用）

- 样本条件：PIT 在册，且 T-20 ~ T 内 `$open/$high/$low/$close/$volume/$amount/$vwap` 每天都有效。
- **不进行**零填充、均值填充或前向填充。缺任意一天的任意必要字段，该样本就不进入主实验。
- Qlib 原生实现：在 handler 的 `instruments` 中写 `filter_pipe`。下面的配置与 pandas 手算样本集逐行对账一致，各 712,553 行，差集为 0。

```yaml
instruments:
  market: csi300
  filter_pipe:
    - filter_type: ExpressionDFilter
      rule_expression: "(Count($open, 21) + Count($high, 21) + Count($low, 21) + Count($close, 21) + Count($volume, 21) + Count($amount, 21) + Count($vwap, 21)) >= 147"
      filter_start_time: null
      filter_end_time: null
      keep: false
```

- 必须在样本层显式过滤，原因是 Qlib 滚动算子都用 `min_periods=1`：窗口不完整时会用剩余天数照算，不会返回 NaN。
- 诊断字段 `valid_days_21d = Count($close, 21)` 只用于统计，不进模型。
- 缺失原因分开记录：

| 窗口不完整的原因 | IS | OOS |
|---|---|---|
| 仅「有行但 NaN」（疑似停牌） | 12,183 | 964 |
| 仅「无行情行」（数据源缺失 / 上市前 / 退市后） | 0 | 0 |
| 两者都有 | 0 | 0 |

「有行但 NaN 视为停牌」是推断，没有外部停牌清单核对，标为 UNVERIFIED。

## 3. 实验 A 特征（第一版删除换手率，不引入新数据源）

所有特征都经过 Qlib 表达式自身的 `get_extended_window_size` 审计：左扩展都是 20，右扩展都是 0，即只用 T-20 ~ T 的数据。

| 组 | 名称 | Qlib 表达式 |
|---|---|---|
| A1 成交规模 | AMT_SUM21 | `Sum($amount, 21)` |
| A1 | AMT_MEAN21 | `Mean($amount, 21)` |
| A1 | AMT_STD21 | `Std($amount, 21)` |
| A1 | AMT_MAX21 | `Max($amount, 21)` |
| A1 | VOL_SUM21 | `Sum($volume, 21)` |
| A1 | VOL_MEAN21 | `Mean($volume, 21)` |
| A2 成交行为变化 | AMT_RATIO_5_21 | `Mean($amount, 5) / Mean($amount, 21)` |
| A2 | VOL_RATIO_5_21 | `Mean($volume, 5) / Mean($volume, 21)` |
| A2 | AMT_TREND21 | `Slope(Log($amount), 21)`（对数成交额对时间序号的回归斜率） |
| A2 | VOL_TREND21 | `Slope(Log($volume), 21)` |
| A3 价格与成交结合 | RET21 | `$close / Ref($close, 20) - 1` |
| A3 | VOLATILITY21 | `Std($close / Ref($close, 1) - 1, 20)` |
| A3 | VWAP_DEV21 | `$close / (Sum($vwap * $volume, 21) / Sum($volume, 21)) - 1` |
| A3 | AMT_RET_CORR21 | `Corr($amount, $close / Ref($close, 1) - 1, 20)` |

说明：

- 收益类特征需要前一日收盘价，所以用 20 个日收益（T-19 ~ T），只涉及 T-20 ~ T 的收盘价，不越窗。
- 在严格样本（712,553 行）上，14 个特征的 NaN 和 Inf 比例都是 0。
- 成交额、成交量、波动、相关性都只是交易活跃度和量价关系的描述，不代表资金净流入，也不代表因果。

## 4. 实验 B 设计（不训练、不启动 LSTM/GRU/TCN）

- 输入：21 天 × 6 字段（open、high、low、close、volume、amount）。每个单元格是第 i 天前（i = 20 ~ 0）的字段值，相对 T 日同口径基准做比值：
  - 价格：`Ref($f, i) / $close`
  - 成交量：`Ref($volume, i) / $volume`
  - 成交额：`Ref($amount, i) / $amount`
- 列顺序：字段在外层，滞后从 20 到 0，共 126 列（`OPEN_L20 … AMOUNT_L00`）。
- Dataset：`MTSDatasetH(seq_len=21, input_size=6)`。在 `input_size` 模式下，每行用 `reshape(6, 21).T` 得到 21×6 序列，窗口严格按交易日历对齐。
- **不采用** `MTSDatasetH` 原生的跨行切片模式。核实到它有三个与第 2 节规则冲突的行为：
  1. 内部对全部特征执行 `np.nan_to_num`，会把 NaN 静默变成 0；
  2. 按「同一股票相邻行」拼接序列，而行的相邻不等于交易日相邻（会受停牌、DropnaLabel、成分区间影响）；
  3. 历史不足 seq_len 行时会补零。
- 第 2 节的过滤器保证进入 dataset 的 126 列在严格样本上没有 NaN 和 Inf（核验结果：NaN 格 0，Inf 格 0），`nan_to_num` 实际不会改变任何值。
- 标准化：特征用 `RobustZScoreNorm(fields_group=feature, clip_outlier=true)`，只用 train 段拟合；不使用 `Fillna`。训练标签用 `DropnaLabel` 加 `CSRankNorm(label)`；评价用原始标签。
- 样本对齐：实验 B 与实验 A 使用同一个 instruments 过滤器和同一套切分，样本集逐行一致。

## 5. 时间切分（按交易日历下标计算，可审计）

规则：前一段最后一个信号日 T 的标签区间是 [T+1, T+21]，它的结束日 T+21 必须**早于**后一段的第一个信号日。

| 段 | 首个信号日 | 最后信号日 | 信号日数 | 标签区间 |
|---|---|---|---|---|
| train | 2017-01-03 | 2021-12-02 | 1,196 | 2017-01-04 ~ 2021-12-31 |
| valid | 2022-01-04 | 2022-12-01 | 221 | 2022-01-05 ~ 2022-12-30 |
| OOS | 2023-01-03 | 2026-11-19（标签已成熟） | 939 | 2023-01-04 ~ 2026-12-18 |

- train/valid 之间隔开 21 个信号日，valid/OOS 之间也是 21 个；valid 的标签全部在 IS 内结束。
- OOS 可以预测到 2026-12-18，但最后 21 个信号日的标签未成熟，不进评价。
- 只允许按时间顺序切分。OOS 不参与特征筛选、超参数选择和窗口调整；标准化只用 train 段拟合。
- Qlib workflow 中，`segments` 按上表的信号日写入（闭区间）。

各段严格样本量：

| 段 | PIT 行 | 严格窗口行（占比） | 严格且标签有效 | 每日有效均值 / 最小 |
|---|---|---|---|---|
| train | 358,800 | 346,928（96.69%） | 344,674 | 288.2 / 260 |
| valid | 66,300 | 66,062（99.64%） | 66,009 | 298.7 / 296 |
| OOS | 281,700 | 280,736（99.66%） | 280,384 | 298.6 / 294 |

标签缺失（严格样本内）的分解：

| 段 | T+1 开盘缺失 | T+21 收盘缺失 |
|---|---|---|
| train | 242 | 2,075 |
| valid | 9 | 44 |
| OOS | 31 | 324 |

## 6. 可交易性与评价分层

| 层级 | 评价内容 | 样本规则 |
|---|---|---|
| Alpha | 预测排序能力（IC、RankIC） | 严格样本中标签有效的全部样本；T+1 一字涨停的样本**照常参与**评价 |
| Portfolio | 选股组合的理论收益 | 后续阶段定义 |
| Trading | 停牌、涨跌停后的可成交收益 | T+1 开盘停牌或一字涨停不可买；不得把不可成交的样本当正常成交 |

交易约束不混入 Alpha 标签。Trading 阶段使用 Qlib 原生回测（Exchange、deal_price=open）。需要注意：Qlib 默认的涨跌停判定 `limit_threshold=float` 用的是 `$change`，即**原始价收盘涨跌幅**，与「T+1 开盘一字板」不是同一口径（见第 7 节）。

## 7. 未解决问题清单（只列事实）

1. 外部公司行为核对：UNVERIFIED。factor 的内部一致性已通过，但数值是否与真实分红送转一致，没有外部数据可以核对。
2. 停牌推断：「有行但 NaN」视为停牌，没有外部停牌清单核对，标为 UNVERIFIED。
3. 成交量水平特征：`VOL_SUM21` 和 `VOL_MEAN21` 的单位是「原始手数 ÷ 累计复权因子」。factor 的截面分布为 P1 0.008 ~ P99 2.9，所以成交量水平在截面上带有个股特有的缩放。比值类和趋势类特征（VOL_RATIO_5_21、VOL_TREND21）不受影响；成交额类特征是原始金额，也不受影响。
4. 冗余：严格窗口下 `AMT_SUM21 ≡ 21 × AMT_MEAN21`，`VOL_SUM21 ≡ 21 × VOL_MEAN21`（已核验），两组都是截面排序完全相同的特征对。
5. 实验 B 的 `CLOSE_L00` 恒等于 1（它是归一化基准），是常数列。
6. Qlib 回测的默认涨跌停判定基于 `$change`（原始价收盘涨跌幅，除权日包含除权缺口），与 T+1 开盘一字板口径不同。Trading 阶段需要确定 `limit_threshold` 的口径（Qlib 支持用表达式元组自定义）。
7. 严格窗口规则会剔除 train 段 3.3% 的 PIT 样本（全部是疑似停牌窗口），存在样本选择效应；`valid_days_21d` 诊断统计已保留。
8. 实验 A 的模型选择、标签训练变换和超参数，本轮均未定义，也没有训练授权。

## 8. Gate

见 [`gate.json`](gate.json)。本轮 PASS 只代表规格修订完成，不代表训练授权。
