【Cursor 执行完成回传】Rolling21D_VolPrice_ExperimentB_Architecture_Revision_v1

状态：EXPERIMENT_A_FROZEN_CANDIDATE / EXPERIMENT_B_ARCHITECTURE_REVIEWED / TRAINING_NOT_AUTHORIZED
本轮未训练，未计算 IC 或 RankIC，未分层，未回测，未搜参，未启动 LSTM、GRU、TCN。Paper=NO，Live=NO。EP Forward 未改（执行前后逐文件指纹一致）。生产数据、数据库、采集器均未修改。

一、实验 A：FROZEN_CANDIDATE
- 11 个特征不变。5 对高相关特征（0.948 ~ 0.990）的审计结果保留，不按相关性预先删除。
- 已生成 Qlib DatasetH 配置，包括 handler、样本过滤、标签、处理器和切分，并记录了 sha256 指纹。
- 按 Qlib 原生模型的读取方式核验：train 和 valid 读 learn 数据，test 读 infer 数据。
  - 行数：train 344,674，valid 66,009，test 280,736；
  - 特征 NaN、Inf 均为 0；
  - test 段有 352 行标签为 NaN（T+1 或 T+21 没有行情），评价时剔除。
- 标准化 clip ±3 的截断占比：train 4.82%，valid 5.40%，test 7.76%。

二、实验 B：最终输入架构
- 窗口构建：由 Qlib 表达式引擎完成。每只股票、每个交易日按交易日历用 Ref 平移，取 T-20 到 T。锚定方式：OHLC 除以 T 日收盘价，Volume 和 Amount 各自除以 T 日自身值。
- 列布局：126 列，字段主序（open、high、low、close、volume、amount），每个字段内滞后从 20 到 0。
- 数据集：Qlib DatasetH。样本过滤、标签、切分、处理器与实验 A 是同一份配置。
- 序列化在 Qlib 原生模型内部完成：
  - LSTM 和 GRU：x.reshape(N,6,21).permute(0,2,1)，得到 (N,21,6)；
  - TCN：x.reshape(N,6,21)，即通道 × 时间。
  这些原生模型的训练和预测流程里都没有 nan_to_num。
- 标准化：RobustZScoreNorm，126 个位置各自用 train 段拟合，clip ±3，不使用 Fillna。截断占比：train 3.68%，valid 3.95%，test 3.28%。
- 进入模型的特征 NaN、Inf 均为 0，train 和 valid 的标签 NaN 为 0。

三、恒定位置处理
- 3 个恒定位置是张量中 (t=20, close)、(t=20, volume)、(t=20, amount)，原始值在全部 712,553 行中都严格等于 1。
- train 拟合出的中位数为 1、MAD 为 0、scale 为 1.48e-12。标准化后，这 3 个位置在 train、valid、OOS 各段的 learn 和 infer 数据中都严格等于 0。
- 这等价于固定的 21×6 零输入 Mask：保留 21×6 结构，不删除任何字段通道，其余 123 个位置不受影响。
- 这个结论依赖按位置的 RobustZScoreNorm。如果改成按通道标准化，需要重新核验。

四、张量构建与样本对齐审计（712,553 个样本）
- 用独立张量构建器做对照：把原始字段整理成「Qlib 交易日历 × 股票」的面板，缺行记为 NaN，不做任何填补；再逐样本按（股票列，T 日的日历下标）切出 T-20 到 T，构建 (N,21,6)。
- 与 Qlib 原生路径（DatasetH 输出加上模型内的 reshape）逐元素对账：

| 检查 | 结果 |
|---|---|
| 原始比值最大相对差 | 5.96e-8（超出容差 1e-5 的单元格为 0） |
| 标准化后最大绝对差（非恒定位置） | 5.83e-6（超出容差 1e-3 的单元格为 0） |
| 两条路径的 NaN 单元格 | 均为 0 |
| 窗口 | 第 t 步对应 T-(20-t) 个交易日，滞后 ≥ 0，不使用 T 日之后的数据 |
| 跨股票拼接 | 不存在：每个样本只取所属股票自己的列 |
| 补零、nan_to_num | 未发生，也不需要 |

五、方案比较
1. 保留 126 维，经 DatasetH 进入原生模型、在模型内 reshape，恒定位置作固定零 Mask：采用，证据见第三、四部分。
2. MTSDatasetH(input_size=6)：不采用。
   - 构建数据时无条件执行 nan_to_num，属于静默填补；
   - 所有分段都用 learn 数据，test 段标签被 CSRankNorm 改写，并经 DropnaLabel 删行（test 段 learn 280,384 行，infer 287,036 行）；
   - 仓库内原生使用它的模型只有 TRA。
3. TSDatasetH(step_len=21)，每行用单日特征：不采用。
   - 在严格样本上，有 2.60% 的样本前 20 个交易日不全在样本索引中（train 4.13%，valid 1.96%，OOS 0.95%），原因是 PIT 宇宙进出和严格过滤，需要补 NaN 或前向填充；
   - 单日特征无法按每个样本的 T 日锚定。
4. 日变化率改写：按指令禁止，未评估。

六、A/B 样本一致性
- Universe 与样本过滤：同一份 instruments 配置（CSI300 PIT 加严格 21 日完整窗口规则）。
- 样本与日期：raw、infer、learn 三套数据的行索引逐行相同，共 712,553 行，其中 learn 703,586 行。信号日数：train 1,196 天，valid 221 天，test 939 天，A、B 完全相同。
- 标签：表达式相同，raw、infer、learn 的标签逐值相同。
- 时间切分相同：Train 2017-01-03 ~ 2021-12-02，Valid 2022-01-04 ~ 2022-12-01，OOS 2023-01-03 ~ 2026-11-19。
- 处理器配置相同；标准化都只用 train 拟合。
- 训练目标都是 CSRankNorm，评价标签都是原始复权收益。
- 回看长度：A、B 的左扩展都是 20 个交易日，右扩展都是 0，B 没有拿到更多历史。

七、未解决事实
1. 外部公司行为核验 UNVERIFIED，停牌判断也没有外部清单核验。标签口径为 Adjusted_Return_Internal_Consistent。
2. 恒定位置严格为 0 依赖按位置的 RobustZScoreNorm。
3. 实验 A 在 test 段的截断占比（7.76%）高于 train（4.82%），说明特征分布有漂移，只作记录，没有处理。
4. 模型类型、超参数、损失函数、批次和早停规则都没有定义。另外，Qlib 原生 LSTM、GRU、TCN 在训练和评估时都会丢弃最后一个不满批次的样本。
5. Qlib 回测默认的涨跌停判定基于 change 字段，与「T+1 一字板」口径不同，属于 Trading 阶段的问题。

八、Gate
架构审查的检查项全部 PASS；外部公司行为与停牌仍为 UNVERIFIED。本轮 PASS 只代表规格架构审查通过，不代表训练授权。
