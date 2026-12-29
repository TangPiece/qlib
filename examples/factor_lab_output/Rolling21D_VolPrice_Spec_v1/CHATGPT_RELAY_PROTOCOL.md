【Cursor 执行完成回传】Rolling21D_VolPrice_Training_Protocol_Freeze_v1

状态：TRAINING_PROTOCOL_PROPOSED_PENDING_FREEZE / TRAINING_AUTHORIZATION = FALSE
本轮只起草协议并做静态校验：未实例化或运行任何模型，未训练，未使用 OOS，未生成任何实验记录。Paper=NO，Live=NO。EP Forward 未改（逐文件指纹一致），生产数据、数据库、采集器均未修改。数据集、特征、21 日窗口、标准化方式均未改动。

一、模型与输入（全部为 Qlib 原生模型类，用 qrun workflow 执行）

| 运行 | 模型 | 输入 |
|---|---|---|
| A_Ridge | LinearModel(estimator=ridge) | 11 个统计特征 |
| A_LightGBM，种子 0–4 | LGBModel | 11 个统计特征 |
| B_LSTM，种子 0–4 | 继承原生 LSTM 的研究子类，只改评估批次和预测维度 | 126 列，在模型内 reshape 成 21×6，按位置标准化（Per_Position） |

- 实验 A 的代表模型预先指定为 A_LightGBM，A_Ridge 作可解释的线性参照。
- GRU、TCN 的同类子类已经实现，但不在 v1 运行清单中。
- 数据集配置逐字复用已冻结的 A、B 配置，静态核对一致。

二、损失、优化器、学习率、batch_size、种子（全部固定，不搜参）
- 三类模型的训练目标都是 CSRankNorm 标签，损失为 MSE。
- A_Ridge：
  - alpha=1.0，fit_intercept=True，只用 train 拟合；
  - alpha 是本协议直接给定的，没有来源依据。
- A_LightGBM：
  - 超参数逐字取自 Qlib 官方 Alpha158 基准（该基准同样用 DropnaLabel + CSRankNorm 标签）：learning_rate 0.2，num_leaves 210，max_depth 8，subsample 0.8789，colsample_bytree 0.8879，lambda_l1 205.6999，lambda_l2 580.9768；
  - 为可复现性设置：deterministic=True，num_threads=8，force_row_wise=True。
- B_LSTM：
  - 超参数逐字取自 Qlib 官方 Alpha360 基准（同样是 d_feat=6 的序列输入、CSRankNorm 标签）：Adam，lr 1e-3，hidden 64，2 层，dropout 0，batch_size 800。
- 种子：LightGBM 和 LSTM 都预注册 0、1、2、3、4；Ridge 是确定性解，不需要种子。不按任何数据段的表现挑选种子。
- 运行环境只有 CPU。

三、训练轮数、早停、模型选择
- A_Ridge：只用 train 拟合，不早停。
- A_LightGBM：最多 1000 轮；早停看 valid 的 l2，用全部 66,009 行；patience 为 50 轮；取 valid 最优轮次。
- B_LSTM：最多 200 个 epoch；早停看 valid 的 −MSE，覆盖全部 66,009 行；patience 为 20；取 valid 最优 epoch 并恢复其参数。
- 除早停外，valid 不用于任何选择：不选超参数、种子、模型或特征。

四、Batch 规则（研究子类已实现，静态核验通过）
- 训练：保持原生随机打乱加 drop_last。batch_size 为 800 时，每轮随机丢 674 行，每轮不同，种子固定后可复现；接受，不处理。
- 验证早停：子类的 test_epoch 保留最后一个不满批次，按批次样本数加权，结果等于全样本指标，并断言覆盖全部 66,009 行。原生实现在 batch_size 800 时每轮会固定丢 409 行。
- 预测：每批输出用 np.atleast_1d；断言预测行数等于 infer 行数（OOS 为 280,736 行）。
- NaN：fit 之前和 predict 之前都断言没有 NaN，出现即报错，不填补、不删行；因此 GRU 原生的 dropna 必然不起作用。
- 不调整 batch_size 来凑整除。
- 静态测试：按全样本切分批次，行数 344,674、66,009、280,736、1、801、1,601 在 batch_size 800 和 2000 下覆盖率均为 100%。

五、OOS 使用规则
1. OOS（2023-01-03 ~ 2026-11-19，评价 280,384 行）只用于最终冻结模型的独立评价，不得用于早停、模型选择、超参数、种子、特征、窗口或标准化。
2. 11 个预注册运行每个只跑一次。看到 OOS 结果后不得补跑别的种子，不得改配置后重跑，不得删减评价年份。
3. 运行报错或断言失败时，可以修复工程问题后重跑，但需要记录原因，而且不得改动第二、三部分的设定。
4. 尾部 6,300 行标签未成熟，不参与任何评价。

六、执行与评价（Alpha 阶段）
- 执行：每个运行一个 qrun 配置，在 Qlib recorder 中落盘，不写自制的训练或回测脚本。
- Record：
  - SignalRecord：对 test 段做 predict，评价标签用原始复权收益；
  - SigAnaRecord：ana_long_short=False，ann_scaler=252，输出日度 IC、ICIR、Rank IC、Rank ICIR。
- 不挂 PortAnaRecord：组合与交易回测属于后续阶段。
- 补充统计：只读 recorder 落盘的预测值与标签，计算日度 Rank IC 的 Newey-West t 值（滞后 20，因为 21 日标签相互重叠），以及每隔 21 个交易日取样的非重叠 Rank IC（对 21 种起点取平均）。

七、A/B 比较规则（预注册，看到 OOS 后不得更改）
1. 主指标：OOS 日度 Rank IC 均值，评价标签为原始复权收益。
2. 每个模型 5 个种子全部报告；以种子中位数作代表值，不挑选种子，不做事后集成。
3. 比较对象：B_LSTM 对 A_LightGBM；A_Ridge 只作参照。
4. 判定 B 优于 A，需要同时满足：
   - B 的种子中位数 > A 的种子中位数；
   - 按种子配对（种子 k 对种子 k），至少 4/5 对是 B 更高；
   - B 中位数种子的 Newey-West t ≥ 2。
5. 所有模型统一报告：Rank IC 均值、ICIR、Newey-West t、非重叠 Rank IC、各年 Rank IC。
6. 增量价值实验 C（B 对 A 残差化后的 Rank IC）不在 v1 协议内。

八、指纹（冻结后不得自行修改）
- Qlib 提交 f4700caf。模型、数据集、处理器、过滤器、记录器共 12 个原生源码文件相对该提交没有改动，并记录了各自的 sha256。
- 依赖版本：lightgbm 4.7.0，torch 2.14.1，sklearn 1.9.1。
- 11 份 workflow 配置、研究子类代码、两份数据集配置都记录了 sha256。

九、待裁决与已知限制
1. Ridge 的 alpha=1.0 没有来源依据；在 344,674 个样本、标准化后的特征上，效果接近 OLS。
2. LightGBM 和 LSTM 的超参数借自 Qlib 的 Alpha158、Alpha360 基准，这些基准原本针对不同的特征集，本研究没有调参。
3. GRU、TCN 不在 v1 运行清单中。
4. 外部公司行为、停牌清单仍为 UNVERIFIED。
