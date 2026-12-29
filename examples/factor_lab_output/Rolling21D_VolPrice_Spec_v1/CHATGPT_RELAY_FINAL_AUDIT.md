【Cursor 执行完成回传】Rolling21D_VolPrice_Final_Spec_Audit_v1

状态：FINAL_SPEC_REVIEWED_PENDING_FREEZE。实验 A 为 READY_FOR_FREEZE；实验 B 为 CONDITIONAL，原因是删除恒定列后输入维度出了问题，见第三部分。
本轮用 Qlib 原生的 DataHandlerLP 和 MTSDatasetH，按后续 workflow 会使用的配置构建了数据，只做核验，没有训练。未计算 IC 或 RankIC，未分层，未回测，未搜参，未启动实验 B。Paper=NO，Live=NO，EP Forward 未改（执行前后逐文件指纹一致）。

更正：上一轮回传说实验 B 只有 1 个恒定列，这不对。实际有 3 个：T 日 Close/Close、T 日 Volume/Volume、T 日 Amount/Amount，都恒等于 1。

一、实验 A 最终特征（11 个）
- 清单：
  - Mean($amount,21)、Std($amount,21)、Max($amount,21)
  - Mean($amount,5)/Mean($amount,21)、Mean($volume,5)/Mean($volume,21)
  - Slope(Log($amount),21)、Slope(Log($volume),21)
  - $close/Ref($close,20)-1、Std($close/Ref($close,1)-1,20)
  - $close/(Sum($vwap*$volume,21)/Sum($volume,21))-1、Corr($amount,$close/Ref($close,1)-1,20)
- 已删除：Sum($amount,21)、Sum($volume,21)、Mean($volume,21)。
- 质量审计（严格样本 712,553 行）：
  - NaN、Inf 均为 0；
  - 没有全局恒定的特征；截面标准差为 0 的日期占比均为 0；
  - 完全重复（逐日截面 Spearman 最小值 ≥ 0.9999）：无；
  - 标准化后的 NaN、Inf 也是 0。
- 高相关特征对（逐日截面 Spearman 均值，不属于完全重复）：

| 特征对 | 均值 |
|---|---|
| Std 与 Max（成交额） | 0.990 |
| 成交额 5/21 比 与 成交量 5/21 比 | 0.986 |
| 成交额趋势 与 成交量趋势 | 0.982 |
| Mean 与 Max（成交额） | 0.968 |
| Mean 与 Std（成交额） | 0.948 |

- 截面尺度问题：用各特征与 Log($factor) 的逐日截面 Spearman 均值来衡量。
  - 已删除的 Sum($volume,21) 和 Mean($volume,21) 都是 -0.624，这从数据上证实了复权尺度干扰。
  - 保留的 11 个特征中，绝对值最大的是 Std($close/Ref($close,1)-1,20)，为 -0.110；三个成交额水平特征分别为 0.084、0.073、0.079；其余 7 个的绝对值都不超过 0.021。

二、标准化与训练目标
- RobustZScoreNorm 的拟合区间是 2017-01-03 ~ 2021-12-02，即 train 段。
  - 拟合出的 MAD 与手算 train 段 MAD 的最大相对差为 1.75e-7；
  - 中位数的最大差异在 float32 精度范围内。
- train 段中位数与全样本中位数最大相差 30.5%，说明拟合区间确实影响参数，而参数只来自 train。
- 不使用 Fillna。
- 训练目标：先 DropnaLabel，再做 CSRankNorm，得到横截面相对收益排名。learn 标签 703,586 行，没有 NaN，取值范围 [-1.718, 1.730]。
- 评价标签：原始复权收益。infer 标签与原始表达式值逐行一致。
- Alpha 评价不等于组合收益；模型预测值不能解释为预期收益率。

三、实验 B 输入结构
- 设计为 126 列（21 天 × 6 字段）。恒定列有 3 个，删除后实际维度是 123 列。
- MTSDatasetH 的 input_size 模式要求列数是 input_size 的整数倍（代码中有 assert），然后用 reshape(6,-1).T 还原成序列。123 既不是 6 的倍数，也不是 21 的倍数，删除恒定列后无法还原成 21×6 的矩形序列。
- 保留 126 列时的实测：
  - 首个训练日的 batch 形状为 (270, 21, 6)，还原出的序列与原始列一一对应；
  - 进入 MTSDatasetH 前，特征中的 NaN 为 0，所以它内部的 nan_to_num 实际改动了 0 个单元格；
  - 3 个恒定列经 RobustZScoreNorm 处理后仍是常数。
- 除恒定列外：没有完全重复的列；10 万行子样本上，任意两列的全局 Spearman 都没有达到 0.999。原始特征和标准化后特征的 NaN、Inf 均为 0。
- 「删除恒定列」与「保持 21×6 序列结构、使用 MTSDatasetH 的 input_size 模式」两者无法同时满足。

四、标签与时间切分
- 标签：Ref($close,-21)/Ref($open,-1)-1，口径标记为 Adjusted_Return_Internal_Consistent。外部公司行为核验仍为 UNVERIFIED，内部复权一致不等于外部已核验。
- 时间切分不变，标签区间不重叠：
  - Train：2017-01-03 ~ 2021-12-02，标签到 2021-12-31 结束；
  - Valid：2022-01-04 ~ 2022-12-01，标签到 2022-12-30 结束；
  - OOS：2023-01-03 ~ 2026-11-19，共 939 天，一次性冻结。
- 每个分段边界都隔开 21 个信号日。

五、数据限制与未解决事实
1. 停牌判断没有外部清单核验。
2. 公司行为没有交易所公告核验。
3. 复权成交量的绝对水平有个股尺度问题，第一版不使用。
4. 第一版不使用换手率，也不使用未经验证的新增字段。
5. 实验 B 删除 3 个恒定列后为 123 列，与 MTSDatasetH(input_size=6) 的 21×6 还原不兼容。
6. 实验 A 有 5 对高相关特征（0.948 ~ 0.990），不属于完全重复。
7. Qlib 回测默认的涨跌停判定基于 change 字段（原始价收盘涨跌幅），与「T+1 开盘一字板」口径不同，属于 Trading 阶段的问题。
8. 严格窗口规则会剔除 train 段 3.3% 的 PIT 样本，全部是疑似停牌窗口。
9. 模型选择和超参数尚未定义，没有训练授权。
