# Rolling21D_VolPrice_Spec_v1 — 最终规格（Final Spec Audit）

> 指令：`Rolling21D_VolPrice_Final_Spec_Audit_v1`。  
> 状态：实验 A **READY_FOR_FREEZE**；实验 B **CONDITIONAL**（删除恒定列后的输入维度问题，见第 3 节）。总状态：**FINAL_SPEC_REVIEWED_PENDING_FREEZE**（不含训练授权）。  
> Paper=NO，Live=NO；EP Forward 未改。未训练、未计算 IC/RankIC、未分层、未回测、未搜参、未启动实验 B。  
> 证据：
> - [`FINAL_SPEC_AUDIT.json`](FINAL_SPEC_AUDIT.json)，由 [`final_spec_audit_v1.py`](final_spec_audit_v1.py) 生成，使用 Qlib 原生 `DataHandlerLP` 和 `MTSDatasetH` 构建，未训练；
> - [`REVISION_CHECKS.json`](REVISION_CHECKS.json)；
> - [`LABEL_ADJUSTMENT_CHECK.json`](LABEL_ADJUSTMENT_CHECK.json)。
>
> 上一版：[`SPEC_REVISED.md`](SPEC_REVISED.md)。

## 1. 共用定义（不变）

| 项 | 值 |
|---|---|
| Universe | CSI300 PIT |
| 信号 / 入场 / 出场 | T 收盘后 / T+1 开盘 / T+21 收盘 |
| 特征窗口 | T-20 ~ T（21 个交易日） |
| 标签 | `Ref($close, -21) / Ref($open, -1) - 1`，口径标记 **Adjusted_Return_Internal_Consistent** |
| 外部公司行为核验 | **UNVERIFIED**。内部复权一致性 ≠ 外部公司行为已核验 |
| 主样本 | instruments 用 `ExpressionDFilter`：7 个行情字段的 21 日计数之和 ≥ 147（不做任何填充） |

## 2. 实验 A 最终特征（11 个）

| 组 | 名称 | Qlib 表达式 |
|---|---|---|
| A1 | AMT_MEAN21 | `Mean($amount, 21)` |
| A1 | AMT_STD21 | `Std($amount, 21)` |
| A1 | AMT_MAX21 | `Max($amount, 21)` |
| A2 | AMT_RATIO_5_21 | `Mean($amount, 5) / Mean($amount, 21)` |
| A2 | VOL_RATIO_5_21 | `Mean($volume, 5) / Mean($volume, 21)` |
| A2 | AMT_TREND21 | `Slope(Log($amount), 21)` |
| A2 | VOL_TREND21 | `Slope(Log($volume), 21)` |
| A3 | RET21 | `$close / Ref($close, 20) - 1` |
| A3 | VOLATILITY21 | `Std($close / Ref($close, 1) - 1, 20)` |
| A3 | VWAP_DEV21 | `$close / (Sum($vwap * $volume, 21) / Sum($volume, 21)) - 1` |
| A3 | AMT_RET_CORR21 | `Corr($amount, $close / Ref($close, 1) - 1, 20)` |

删除的特征：

- `Sum($amount,21)`：与 `Mean($amount,21)` 完全重复。
- `Sum($volume,21)`、`Mean($volume,21)`：复权成交量水平带有截面尺度问题。

### 2.1 特征质量审计（严格样本，712,553 行）

| 检查 | 结果 |
|---|---|
| NaN / Inf | 11 个特征均为 0 |
| 全局恒定 | 无 |
| 逐日截面恒定（截面标准差为 0 的日期占比） | 均为 0 |
| 完全重复（逐日截面 Spearman 最小值 ≥ 0.9999） | 无 |
| 标准化后（infer）的 NaN / Inf | 0 / 0 |

高相关特征对（逐日截面 Spearman 均值 ≥ 0.9，属于诊断信息，不是完全重复）：

| 特征对 | 均值 |
|---|---|
| AMT_STD21 – AMT_MAX21 | 0.990 |
| AMT_RATIO_5_21 – VOL_RATIO_5_21 | 0.986 |
| AMT_TREND21 – VOL_TREND21 | 0.982 |
| AMT_MEAN21 – AMT_MAX21 | 0.968 |
| AMT_MEAN21 – AMT_STD21 | 0.948 |

截面尺度问题：各特征与 `Log($factor)` 的逐日截面 Spearman 均值如下。

| 特征 | 均值 |
|---|---|
| VOL_SUM21 / VOL_MEAN21（已删除，仅作参照） | **−0.624** |
| AMT_MEAN21 / AMT_STD21 / AMT_MAX21 | 0.084 / 0.073 / 0.079 |
| VOLATILITY21 | −0.110 |
| 其余 7 个特征 | 绝对值 ≤ 0.021 |

保留的 11 个特征都没有超过 0.3 的标记阈值。这也从数据上证实，复权成交量水平特征带有明显的复权尺度干扰。

## 3. 实验 B 输入结构

- 设计：21 天 × 6 字段（OHLC 相对 T 日收盘价；Volume 相对 T 日成交量；Amount 相对 T 日成交额），共 126 列，字段在外层、滞后从 20 到 0。
- **恒定列共 3 个**：`CLOSE_L00`、`VOLUME_L00`、`AMOUNT_L00`，三者都等于「T 日值 / T 日值」= 1。上一轮回传只列了 `CLOSE_L00`，本轮更正为 3 个。经 RobustZScoreNorm 处理后，这 3 列仍是常数。
- 删除 3 个恒定列后的实际维度：**123 列**。
- 与 `MTSDatasetH(input_size=6)` 的兼容性：**不兼容**。`input_size` 模式要求列数是 input_size 的整数倍（代码中有 assert），再用 `reshape(6, -1).T` 还原序列；123 既不是 6 的倍数，也不是 21 的倍数，删除后无法还原为 21×6 的矩形序列。
- 保留 126 列时的实测（只构建数据集，未训练）：
  - 首个训练日的 batch 形状为 (270, 21, 6)；
  - 还原出的序列与扁平列一一对应，核对一致；
  - 进入 `MTSDatasetH` 前，learn 特征中的 NaN 为 0，所以内部的 `nan_to_num` 改变了 0 个单元格。
- 除恒定列外：没有完全重复的列；10 万行子样本上的全局 Spearman 没有任何一对达到 0.999。原始特征和标准化后特征的 NaN、Inf 均为 0。
- 标准化：RobustZScoreNorm，只用 train 段（2017-01-03 ~ 2021-12-02）拟合；不使用 Fillna。
- 状态：**CONDITIONAL**。「删除恒定列」和「保持 21×6 序列结构并用 MTSDatasetH input_size 模式」不能同时满足。

## 4. 标准化只由 Train 拟合（实证）

- 下面以实验 A 为例，取自 handler 内 `RobustZScoreNorm` 的拟合参数：
  - `fit_start_time` = 2017-01-03，`fit_end_time` = 2021-12-02；
  - 中位数与手算 train 中位数的最大绝对差为 0.0156。这是成交额量级约 \(10^5\)~\(10^6\) 时的 float32 精度误差，相对误差约 \(10^{-7}\)；
  - MAD 与手算 train MAD 的最大相对差为 \(1.75\times10^{-7}\)。
- train 中位数与全样本中位数的最大相对差为 30.5%。可见拟合区间确实影响参数，而参数只来自 train 段。
- Valid 和 OOS 不参与标准化参数的拟合；整个流程不使用 Fillna，也没有 `nan_to_num` 的实际填补（0 个格子被改动）。

## 5. 训练目标与评价目标

| 项 | 定义 | 实证 |
|---|---|---|
| 训练目标 | `DropnaLabel` 后做 `CSRankNorm`，得到横截面相对收益排名标签 | learn 标签 703,586 行，NaN 为 0，取值范围 [−1.718, 1.730] |
| 评价标签 | 原始复权收益 `Ref($close,-21)/Ref($open,-1)-1` | infer 标签与原始表达式值逐行相同 |

- Alpha 评价（IC、RankIC）衡量的是预测的排序能力，不等于实际组合收益。
- 模型预测值不能解释为预期收益率。

## 6. 时间切分（不变，已复核）

| 段 | 信号日 | 标签区间 |
|---|---|---|
| Train | 2017-01-03 ~ 2021-12-02 | 至 2021-12-31 |
| Valid | 2022-01-04 ~ 2022-12-01 | 至 2022-12-30 |
| OOS | 2023-01-03 ~ 2026-11-19（939 天，一次性冻结） | 至 2026-12-18 |

- 相邻段之间隔开 21 个信号日，标签区间不重叠。
- OOS 不参与特征筛选、超参数选择、窗口调整，也不参与训练截止日的选择。

## 7. 数据限制与未解决问题

1. 停牌判断（有行但 NaN）没有外部停牌清单核验。
2. 公司行为没有交易所公告核验，标签口径为 Adjusted_Return_Internal_Consistent。
3. 复权成交量的绝对水平有个股尺度问题，第一版不用。
4. 第一版不用换手率，也不用任何未经验证的新增字段。
5. 实验 B 删除 3 个恒定列后为 123 列，与 `MTSDatasetH(input_size=6)` 的 21×6 还原不兼容。
6. 实验 A 有 5 对高相关特征（0.948 ~ 0.990），不是完全重复。
7. Qlib 回测默认的涨跌停判定基于 `$change`（原始价收盘涨跌幅），与 T+1 开盘一字板不是同一口径，属于 Trading 阶段的问题。
8. 严格窗口规则会剔除 train 段 3.3% 的 PIT 样本（疑似停牌）。
9. 模型选择和超参数尚未定义，也没有训练授权。

## 8. Gate

见 [`gate.json`](gate.json)（`phase = Final_Spec_Audit`）。即使 Gate 为 PASS，也只代表规格具备冻结条件，不自动获得训练授权。
