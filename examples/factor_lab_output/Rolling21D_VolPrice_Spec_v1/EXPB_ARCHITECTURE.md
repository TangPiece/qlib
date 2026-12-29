# Rolling21D_VolPrice_ExperimentB_Architecture_Revision_v1

状态：`EXPERIMENT_A_FROZEN_CANDIDATE` / `EXPERIMENT_B_ARCHITECTURE_REVIEWED` / `TRAINING_NOT_AUTHORIZED`。
Paper=NO，Live=NO，EP Forward 未改。本轮没有训练、IC、分层、回测或搜参，也没有启动 LSTM、GRU、TCN。证据见 `EXPB_ARCHITECTURE_AUDIT.json`，生成脚本是 `expb_architecture_audit_v1.py`。

## 1. 实验 A：冻结候选

- 11 个特征不变（清单见 `FINAL_SPEC.md`）。5 对高相关特征按设计保留，不预先删除，训练后再看贡献与稳定性，不允许按 OOS 结果反向删特征。
- Qlib `DatasetH` 配置是 `experiment_A_dataset_config.json`，sha256 为 `b970513f…b58c`。
- 原生读取路径（与 Qlib 模型 fit / predict 的调用方式相同）：
  - train / valid 用 learn 数据，test 用 infer 数据；
  - 行数分别为 344,674、66,009、280,736；
  - 特征 NaN 与 Inf 均为 0；
  - test 段有 352 行标签为 NaN（T+1 或 T+21 无行情），评价时剔除。
- `clip ±3` 的截断占比：train 4.82%，valid 5.40%，test 7.76%。

## 2. 实验 B：最终输入架构

| 层 | 实现 |
|---|---|
| 窗口构建 | Qlib 表达式引擎。每只股票、每个交易日用 `Ref($f, k)`（k = 20…0）按交易日历平移，取 T-20 到 T |
| 锚定 | OHLC 除以 T 日收盘价；Volume 与 Amount 各自除以 T 日自身值 |
| 列布局 | 126 列，字段主序（open、high、low、close、volume、amount），每个字段内滞后从 20 到 0 |
| 样本 | 与实验 A 同一个 `ExpressionDFilter` 严格窗口规则（7 个字段 × 21 天都必须非空） |
| 标准化 | `RobustZScoreNorm`，按列（126 个位置各自）用 train 段拟合，`clip_outlier=True`；不使用 Fillna |
| 数据集 | Qlib `DatasetH`（`experiment_B_dataset_config.json`，sha256 为 `41b89611…791a`） |
| 序列化 | 在 Qlib 原生模型内部完成：LSTM 和 GRU 做 `x.reshape(N, 6, 21).permute(0, 2, 1)` 得到 (N, 21, 6)；TCN 做 `x.reshape(N, 6, 21)`，即通道 × 时间 |
| 不使用 | `MTSDatasetH`、`TSDatasetH`、日变化率改写 |

### 恒定位置处理

T 日 Close/Close、Volume/Volume、Amount/Amount 三个位置在张量中是 (t = 20, close)、(t = 20, volume)、(t = 20, amount)。它们的原始值全部严格等于 1。train 拟合出的中位数是 1，MAD 是 0，scale 是 EPS×1.4826，标准化后这三个位置在 train、valid、OOS 各段、在 learn 和 infer 数据中都严格等于 0。

这等价于一个固定的 21×6 零输入 Mask：不携带信息，也不影响其余 123 个位置。21×6 结构保持完整，各字段通道都没有删除。

这个结论依赖当前的按列 `RobustZScoreNorm`。按 ChatGPT 裁决，冻结 `Normalization_Mode = Per_Position`；未经重新审查不得改为 Per_Channel。

### 张量构建与样本对齐审计（712,553 个样本）

独立张量构建器按「交易日历 × 股票」面板逐样本切出 T-20 到 T，与 Qlib 原生路径逐元素对账：

| 检查 | 结果 |
|---|---|
| 原始比值最大相对差 | 5.96e-8（超出容差 1e-5 的单元格数为 0） |
| 标准化后最大绝对差（非恒定位置） | 5.83e-6（超出容差 1e-3 的单元格数为 0） |
| 构建器 NaN 与 Qlib 原始 NaN | 都是 0：不需要补零，也不需要 `nan_to_num` |
| 窗口定义 | 第 t 步对应交易日历下标 pos(T) − (20 − t)；滞后 ≥ 0，不使用 T 日之后的数据 |
| 跨股票拼接 | 不存在：每个样本只取所属股票自己的列 |
| 回看长度 | A 和 B 的左扩展都是 20，右扩展都是 0 |

### 方案比较

| 方案 | 结论 | 证据 |
|---|---|---|
| B1：126 列、DatasetH、原生模型内 reshape，恒定位置作固定零 Mask | **采用** | 见上面的对账表 |
| B2：`MTSDatasetH(input_size=6)` | 不采用 | `setup_data` 无条件执行 `nan_to_num`，属于静默填补；所有分段都用 handler 的 learn 数据，test 段标签被 CSRankNorm 改写、DropnaLabel 删行（learn 280,384 行，infer 287,036 行）；仓库内原生使用它的模型只有 TRA |
| B3：`TSDatasetH(step_len=21)`，每行用单日特征 | 不采用 | 在严格样本上有 2.60% 的样本（train 4.13%，valid 1.96%，OOS 0.95%）前 20 个交易日不全在 handler 索引里，因为 PIT 宇宙进出和严格过滤，需要补 NaN 或前向填充；而且单日特征无法按样本的 T 日锚定 |
| 日变化率改写 | 按指令禁止，没有评估 | — |

## 3. A/B 公平性

| 条件 | 结果 |
|---|---|
| Universe 与样本过滤 | 同一个 instruments 配置（CSI300 PIT 加严格窗口过滤） |
| 信号日期、样本集 | raw、infer、learn 三套数据的索引逐行相同；train、valid、test 的信号日分别为 1,196、221、939 天，完全相同 |
| 标签 | 表达式相同；raw、infer、learn 的标签逐值相同 |
| 时间切分 | 同一个 segments |
| 标准化拟合范围 | 都只用 train |
| 训练目标 / 评价标签 | 都是 CSRankNorm / 原始复权收益 |
| 回看长度 | 都是 20 个交易日，B 没有拿到更多历史 |

## 4. 未解决问题

1. 外部公司行为核验 UNVERIFIED；停牌判断也没有外部清单核验。
2. 恒定位置严格为 0 依赖按列的 `RobustZScoreNorm`（MAD = 0 时除以 EPS），改变标准化方式需要重新核验。
3. 实验 A 在 test 段的截断占比（7.76%）高于 train（4.82%），说明特征分布有漂移，这是事实记录，没有处理。
4. 模型类型、超参数、损失函数、批次和早停规则都没有定义。另外，Qlib 原生 LSTM、GRU、TCN 在训练和评估时都会丢弃最后一个不满批次的样本，这属于训练规格要处理的事。
5. Qlib 回测默认的涨跌停判定基于 `$change`，和「T+1 一字板」口径不同，属于 Trading 阶段的问题。

## 5. Gate

架构审查的所有检查项都 PASS；外部公司行为与停牌维持 UNVERIFIED。本轮 PASS 只表示规格架构审查通过，不代表训练授权。
