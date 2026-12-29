【Cursor 执行完成回传】Rolling21D_VolPrice_Training_Protocol_Revision_v1

状态：TRAINING_PROTOCOL_REVISED_PENDING_FREEZE_REVIEW / TRAINING_AUTHORIZATION = FALSE
本轮 R01–R06 全部 PASS。这只表示协议修订已经完成，不表示协议已冻结，也不表示获得训练授权。
本轮没有实例化或运行任何模型，没有训练，没有在真实数据上计算 IC 或 Rank IC，没有读取或使用 OOS 表现，也没有生成实验记录。
Paper=NO，Live=NO；EP Forward 未改（90 个文件执行前后 SHA256 逐个一致）。

一、R01 LightGBM 随机种子与采样参数（依据源码做静态核验）
- 参数传递路径：yaml 中的 kwargs 先进入 LGBModel.__init__，经 self.params.update(kwargs) 写入参数，再传给 lgb.train(self.params, …)。本地 LGBModel 在 macOS 上会把 num_threads 强制改为 1。以上均已从源码确认。
- 别名归一化（lightgbm 4.7.0，按 _ConfigAliases 映射）：subsample 对应 bagging_fraction，colsample_bytree 对应 feature_fraction；映射后没有重复的规范参数名。
- 各参数的实际生效情况：
  - bagging_freq（subsample_freq）没有设置，取默认值 0；Alpha158 原配置同样没有设置。
  - bagging_fraction=0.8789 写入了参数，但不生效：LightGBM 只在 bagging_freq>0 时才做行采样，所以本协议下没有行采样。
  - feature_fraction=0.8879 生效，每棵树做列采样。
  - 子种子设置：seed=k，并显式设 data_random_seed、feature_fraction_seed、bagging_seed、drop_seed、extra_seed、objective_seed，全部等于 k（k=0..4）。显式设置的子种子优先于由 seed 派生的值。
  - data_random_seed 生效：bin_construct_sample_cnt 默认 200,000，小于 train 的 344,674 行，构建分箱时需要抽样。
  - feature_fraction_seed 生效。
  - bagging_seed 不生效，因为没有 bagging。
  - drop_seed 只在 dart 模式下使用，本协议是 gbdt，不生效。
  - extra_seed 只在 extra_trees=true 时使用，不生效。
  - objective_seed 只在 rank_xendcg 目标下使用，本协议是 mse，不生效。
- 结论：五个种子之间真正产生差异的随机过程只有两个，即分箱抽样和逐树列采样。
- Alpha158 的超参数数值没有改动，也没有补 bagging_freq。行采样不生效是原基准本来的行为，在此作为事实列出。
- 与上一版的差异：上一版 num_threads=8 实际不生效（会被强制为 1），本版 yaml 写明实际值 1，训练行为不变。模型类改为原生 LGBModel 的审计子类，训练逻辑不变。fit 之后从模型文本的 parameters 段读取实际生效参数（各子种子、bagging_freq、bagging_fraction、feature_fraction、num_threads、deterministic、bin_construct_sample_cnt 等），连同最优轮次、树数量和模型文本 sha256，一起写入 recorder。
- 其他固定设置：deterministic=True，force_row_wise=True。

二、R02 LSTM 随机种子（依据源码做静态核验）
- 网络初始化：原生 LSTM.__init__ 先调用 np.random.seed(seed) 和 torch.manual_seed(seed)，然后才构建网络，因此初始化权重由 seed 决定。
- batch 打乱：原生 train_epoch 用 np.random.shuffle。研究子类在 fit 开始时再调用一次 np.random.seed(seed)，让打乱序列只由 seed 决定，不受数据加载阶段的影响。
- Python random：原生代码没有使用；子类仍然统一调用 random.seed(seed)。
- DataLoader：原生 LSTM 不使用 DataLoader，直接对 numpy 数组切片。
- dropout=0，没有随机丢弃。
- 线程与算法：torch.set_num_threads(4)，torch.use_deterministic_algorithms(True)，只用 CPU。
- 五次独立初始化：五份配置的 seed 各不相同（0–4），每次 qrun 都会重新实例化模型。训练时会记录初始参数的 sha256，运行后断言五个种子的初始参数指纹两两不同。
- 每个种子落盘的内容：seed，以及 numpy、torch、python random 各自的种子；线程数；确定性开关；设备；实际训练 epoch 数；最优 epoch；最优 valid 指标；valid 评估行数（应为 66,009）；初始和最终参数 sha256；完整 valid 曲线。
- 仍然存在的非确定性来源：不同机器、不同 torch 或 BLAS 版本下，浮点结果不保证逐位一致，所以只保证在指纹记录的同一环境下可复现；线程数改变会改变浮点归约顺序，因此线程数已固定。

三、R03 OOS 汇总规则
- 已删除上一版「选出 B 的中位数种子，再计算该种子的 Newey-West t」这条规则。
- 现在的做法：每个种子分别计算 Rank IC 均值、Newey-West t、ICIR、非重叠 Rank IC 和年度 Rank IC。模型汇总值取 5 个种子的中位数，覆盖 Rank IC 均值、NW t、ICIR 和非重叠均值；年度指标逐个种子报告，同时给出中位数。不按 OOS 表现选择任何单个种子；5 个种子不当作 5 份独立的统计证据。
- 判定 B 优于 A 需要同时满足三条：
  1. B 的 Rank IC 均值中位数高于 A；
  2. 同种子配对比较，至少 4/5 对 B 更高；
  3. B 的 NW t 中位数 ≥ 2。
- 判定逻辑已用合成数据自检：三条都满足时判定通过；只有 3/5 对胜出时判定失败；t 值过低时判定失败。
- Ridge 的 alpha=1.0 是预先指定的固定基准值，不在 valid 或 OOS 上调整，也不参与 A/B 主结论。

四、R04 Newey-West 口径
- 输入：OOS 日度截面 Rank IC 序列 r_1..r_T，T=939。
- 计算步骤：
  - e_t = r_t − 均值；
  - γ_j = (1/T)·Σ_{t=j+1..T} e_t·e_{t−j}；
  - Bartlett 权重 w_j = 1 − j/21，lag L=20 固定；
  - LRV = γ_0 + 2·Σ_{j=1..20} w_j·γ_j；
  - t = 均值 / sqrt(LRV/T)。
- 除以 T，不做有限样本自由度修正；不做预白化；不自动选择 lag；不根据 OOS 结果改变 lag。
- 合成数据自检：与 statsmodels HAC（maxlags=20，use_correction=False，Bartlett 核）的结果相差 2.2e-16。

五、R05 非重叠 Rank IC
- 定义为 NON_OVERLAPPING_RANK_IC_ROBUSTNESS_DIAGNOSTIC。
- 抽样方式：939 个信号日按时间编号为 0..938；对起点 k=0..20，分别取编号 k、k+21、k+42、……的日子，每个起点 44 或 45 天，相邻样本日的标签区间互不重叠。
- 对每个起点求 Rank IC 均值，报告 21 个起点均值的平均值、最小值、最大值，以及各起点的样本天数。
- 只作稳健性诊断，不当作独立样本，不作额外的显著性检验，也不能当作扩大了样本量。
- 合成数据自检：步长全部为 21，每个信号日恰好被覆盖一次。

六、R06 预测与标签对齐断言（本轮只定义断言，没有对真实预测运行）
- 冻结评价参照：用 Qlib 原生 DatasetH.prepare("test", col_set="label", data_key=DK_R) 取得原始复权标签。只包含标签和有效性，不包含任何预测。
  - 实验 A 与实验 B 的标签逐行相同；
  - 共 280,736 行，其中有效标签 280,384 行、无效 352 行；
  - 939 个信号日，从 2023-01-03 到 2026-11-19；
  - 键唯一；float32 往返完全一致；
  - 文件 sha256 前缀为 4f8bdc4b。
- 强制断言（任一条不满足就中止评价）：
  1. 按 instrument × signal_date 对齐，pred 和 label 都没有重复键；
  2. pred 共 280,736 行，键集合与参照一致，且没有 NaN；
  3. label 的键与 pred 逐行一致，label 数值与参照逐行相同（NaN 位置也相同），以此排除错位；
  4. 无效标签恰好 352 行，剔除后的最终评价样本恰好 280,384 行，且键集合等于参照的有效键集合；
  5. 每日有效截面数量与参照逐日一致，共 939 天，并输出每日截面数量。
- 合成数据自检：正确输入能够通过；重复键、标签错位一行、缺一行、预测含 NaN、每日数量不符这五种情况都会被拦截。

七、未改动的内容
- 数据集、特征、标签、21 日窗口、Per_Position 标准化、train-only 拟合、模型架构、Alpha158/Alpha360 超参数数值、早停规则、batch 规则、OOS 使用规则、只挂 SignalRecord 和 SigAnaRecord（不挂 PortAnaRecord）、不做实验 C、不加入 GRU 和 TCN，以上全部未改。
- 12 个 Qlib 原生依赖源码相对 commit f4700caf 没有改动。

八、指纹与环境
- 已记录：Qlib commit f4700caf，以及 12 个原生源码的 sha256。
- 库版本：lightgbm 4.7.0，torch 2.14.1，sklearn 1.9.1。
- 已记录 sha256 的文件：11 份 qrun 配置、研究子类代码、评价定义代码、OOS 评价参照、两份 dataset 配置。
- 静态校验全部 PASS：配置往返一致、类可导入、参数与子类及原生父类的构造函数签名匹配、dataset 与冻结配置一致、R01 和 R02 源码核验、全样本批次覆盖。

九、未解决问题
1. 外部公司行为和停牌清单仍为 UNVERIFIED。
2. LightGBM 行采样在 Alpha158 原配置下不生效，本协议保持原配置。
3. 可复现性只限于同一环境（macOS、CPU、上述库版本、固定线程数），不保证跨平台逐位一致。
4. 实验 A 在 test 段被截尾的样本占比高于 train 段（7.76% 对 4.82%），只作记录。
