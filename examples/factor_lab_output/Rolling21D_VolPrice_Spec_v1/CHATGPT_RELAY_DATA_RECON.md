【Cursor 执行完成回传】Rolling21D_VolPrice_Final_Data_Reconciliation_v1

状态：DATA_RECONCILIATION_PASS / TRAINING_NOT_AUTHORIZED
本轮只读：未训练，未实例化或运行任何模型，未计算 IC/RankIC，未分层，未回测，未搜参。Paper=NO，Live=NO。EP Forward 未改（执行前后逐文件指纹一致），生产数据、数据库、采集器均未修改。实验 B 已在规格中冻结 Normalization_Mode = Per_Position。

一、全阶段行数对账（A 与 B 每层数字完全相同）
OOS = 2023-01-03 ~ 2026-11-19（标签成熟段）；尾部 = 2026-11-20 ~ 2026-12-18（21 个信号日，标签未成熟，不在 test 段内）。

| 层 | Train | Valid | OOS | 尾部 |
|---|---|---|---|---|
| PIT 成员单元格 | 358,800 | 66,300 | 281,700 | 6,300 |
| 有行情行 | 358,790 | 66,300 | 281,602 | 6,300 |
| 严格 21 日窗口过滤后 = Raw = Infer | 346,928 | 66,062 | 280,736 | 6,300 |
| Infer 中特征含 NaN 的行 | 0 | 0 | 0 | 0 |
| DropnaLabel 前 → 后 | 346,928 → 344,674 | 66,062 → 66,009 | 280,736 → 280,384 | 6,300 → 0 |
| CSRankNorm 前 → 后（之后标签 NaN 为 0） | 344,674 → 344,674 | 66,009 → 66,009 | 280,384 → 280,384 | 0 |
| 模型可读取（train/valid 经 fit 读 learn 数据，OOS 经 predict 读 infer 数据） | 344,674 | 66,009 | 280,736 | 0 |
| 有效标签行 | 344,674 | 66,009 | 280,384 | 0 |
| 标签 NaN 行 | 2,254 | 53 | 352 | 6,300 |
| 其中 T+1 开盘缺失 / T+21 收盘缺失 / 两者都缺 | 242 / 2,075 / 63 | 9 / 44 / 0 | 31 / 324 / 3 | 300 / 6,300 / 300 |
| 信号日数 | 1,196 | 221 | 939 | 21 |

二、此前回传的数字解释（全部等式经程序核验成立）
- 280,736：OOS 段 infer 行数，即实验 A 的 test 读取行数。
- 280,384：OOS 段 DropnaLabel 之后的行数，也是严格样本中标签有效的行数和实验 B 的 test learn 行数。
- 352：280,736 − 280,384，即 OOS 段内标签为 NaN 的行。
- 287,036：从 2023-01-03 统计到日历末日 2026-12-18 的 infer 行数，等于 280,736 加上尾部 6,300 行。上一轮这项统计没有在 2026-11-19 截止。
- 6,652：287,036 − 280,384 = 尾部 6,300 行 + 352 行。尾部标签全部为 NaN，被 DropnaLabel 删除。
- 结论：这些差异全部来自统计边界和标签有效性，不是数据、配置或缓存版本不一致。

三、A/B 逐行一致性（instrument × signal_date × label × sample_validity）
- Train：raw 交集 346,928，有效标签交集 344,674，learn 交集 344,674；只在 A、只在 B 都是 0。
- Valid：raw 66,062，有效标签 66,009，learn 66,009；只在 A、只在 B 都是 0。
- OOS：raw 280,736，有效标签 280,384，learn 280,384，最终评价样本 280,384；只在 A、只在 B 都是 0。
- 尾部：raw 6,300；只在 A、只在 B 都是 0。
- 各段标签值逐行最大差都是 0.0，标签是否有效逐行完全相同。

四、Batch 完整性（Qlib 原生 LSTM、GRU、TCN 三者实现相同；默认 batch_size 2000）
- 训练 train_epoch：每轮随机打乱后 drop_last，train 每轮随机丢 674 行，每轮丢的样本不同。
- 验证早停 test_epoch(valid)：按固定顺序 drop_last，valid 每轮固定丢 9 行，都是 2022-12-01 按代码排序的最后 9 只股票（SZ300760 ~ SZ300999）。这只影响早停指标。
- 预测 predict（valid 和 test 都用它）：不丢样本，valid 66,009 行、OOS 280,736 行全部有预测值，不存在有效样本没有预测值的情况。
- 潜在风险：predict 的最后一批如果只剩 1 个样本，squeeze 后成为 0 维数组，np.concatenate 会报错。当前三段的余数是 674、9、736，不会触发。
- GRU 的 fit 会对 train/valid 再做 dropna。当前特征 NaN 为 0，所以没有删行，但这个机制会静默删行。
- 修订方案（本轮未改代码）：
  1. 研究用模型继承原生类，只覆写 test_epoch，按 predict 的方式保留最后一个不满批次，让 valid 早停指标覆盖全部 66,009 行；train_epoch 保持随机打乱加 drop_last。
  2. 在同一子类中，把 predict 每批输出改为 np.atleast_1d，消除单样本批次的风险。
  3. 加断言：预测行数等于 infer 行数；valid 与 OOS 的预测覆盖率为 100%；GRU dropna 删除的行数必须为 0。
  4. 不采用「调整 batch_size 让余数为 0」：这依赖具体行数，而且相当于为了数据形状去调超参数。

五、配置一致性
A、B 两份 DatasetH 配置除特征外逐项相同（特征数分别为 11、126），相同项包括：
- Universe 与样本过滤；
- 标签表达式；
- segments（test 段为 2023-01-03 ~ 2026-11-19）；
- handler 时间范围；
- infer processors（标准化只用 train 拟合，区间 2017-01-03 ~ 2021-12-02，与 train 段完全相同）；
- learn processors（DropnaLabel + CSRankNorm）。

六、未解决事实
1. 外部公司行为核验、停牌清单核验仍为 UNVERIFIED。标签口径为 Adjusted_Return_Internal_Consistent。
2. 原生模型的 valid 早停会固定丢 9 行，需要在训练协议中处理。
3. 实验 A 的 test 截断占比 7.76%，train 为 4.82%，只记录、不处理。
4. 模型类型、超参数、损失函数、早停规则尚未定义。

七、Gate
行数对账、A/B 逐行一致性、配置一致性均为 PASS；预测覆盖率 100%。Batch 完整性为 PASS_WITH_REVISION_PROPOSAL，因为验证早停固定丢 9 行。本轮 PASS 只代表数据管线对账完成，不代表训练授权。
