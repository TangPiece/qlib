【Cursor 执行完成回传】Rolling21D_VolPrice_Final_Protocol_Clarification_v1

状态：FINAL_PROTOCOL_CLARIFIED_PENDING_FREEZE_REVIEW / TRAINING_AUTHORIZATION = FALSE
本轮 R01–R03 全部 PASS。这只表示协议的最终修订已经完成；协议冻结和训练授权是两道独立的 Gate，本轮都没有获得。
本轮没有实例化或运行任何模型，没有训练，没有在真实数据上计算 IC 或 Rank IC，没有读取或使用 OOS 表现，也没有生成实验记录。
Paper=NO，Live=NO；EP Forward 未改（90 个文件在执行前后 SHA256 逐个一致）。

一、R01 同编号 seed 比较的统计解释
- 五组比较保留：A_LightGBM 的 seed=k 对比 B_LSTM 的 seed=k，k=0..4。
- 协议写明：两种模型的随机过程不同。A 是分箱抽样加逐树列采样，B 是权重初始化加 batch 打乱。整数 seed 相同，并不表示两者的随机实验过程相互匹配。
- 因此，五组比较不称为配对统计检验，4/5 的方向一致性不解释为统计显著性，也不基于五组结果计算任何配对检验（例如配对 t 检验、符号检验、Wilcoxon 检验）。这一条只作预先注册的方向一致性描述。
- 评价代码中，判定输出字段 c2_interpretation 固定为 DIRECTIONAL_CONSISTENCY_DESCRIPTION_ONLY_NOT_A_PAIRED_STATISTICAL_TEST。字段名由 paired_seeds、c2_paired_wins 改为 same_index_seeds、c2_same_index_B_gt_A_count。合成数据自检确认输出中不含 p_value、paired_t、wilcoxon、sign_test 等任何配对检验统计量。
- 协议同时写明：初始参数指纹两两不同只能证明初始化不同，不能证明五次训练结果在统计上相互独立；5 个 seed 不作为 5 份独立的市场样本。

二、R02 B 优于 A 的判定条件（三条须同时满足）
1. B 的 OOS Rank IC 均值的 5 个 seed 中位数高于 A；
2. 在五组同编号 seed 的比较中，至少 4/5 组 B 高于 A。这一条只作方向一致性检查；
3. B 的 Newey-West t 的 5 个 seed 中位数 ≥ 2。
- 新增断言：A 和 B 都必须恰好包含预注册的 seed 0–4。上一版取两者的交集，这一版改为严格相等。
- 合成数据自检：三条都满足时判定通过；只有 3/5 组 B 更高时判定失败；t 值过低时判定失败。

三、R03 完整结果报告
- 新增强制报告函数，逐个列出：A_LightGBM 的 5 个 seed、B_LSTM 的 5 个 seed、A_Ridge 参照结果。
- 每一项都给出：Rank IC 均值、ICIR、Newey-West t、非重叠 Rank IC、各年度 Rank IC。同时报告 5 个 seed 的中位数（年度指标也给出中位数）和 A/B 判定结果。Ridge 标注为不参与主结论。
- 缺任何一个 seed 或任何一项指标，函数都会直接报错，因此不可能只输出中位数。
- 合成数据自检：报告列出 5+5 个 seed 和 Ridge，并附中位数；缺 seed、缺指标两种情况都会被拦截。

四、与上一版（Revision 版）的差异
- 只有评价代码改变：判定输出字段、seed 完整性断言，以及新增的完整报告函数。各指标的计算函数（日度 Rank IC、ICIR、Newey-West、非重叠抽样、年度、中位数汇总）以及对齐断言，逐行未改。
- 11 份 qrun 配置、研究子类代码、OOS 评价参照、两份 dataset 配置的 sha256 与上一版逐一相同。12 个 Qlib 原生依赖源码的 sha256 也相同，并且相对 commit f4700caf 没有改动。
- 数据集、特征、标签、21 日窗口、标准化、模型架构、超参数、随机种子、训练轮数、早停规则、OOS 使用规则和评价指标计算定义，全部未改。

五、最新指纹
- 评价代码 sha256 前缀：fc099797（上一版为 8b057773）。
- OOS 评价参照 sha256 前缀：4f8bdc4b，内容未变：280,736 行，有效标签 280,384 行，无效 352 行，939 个信号日。
- 环境：Qlib commit f4700caf；lightgbm 4.7.0，torch 2.14.1，sklearn 1.9.1。
- 静态校验全部 PASS，合成数据自检全部 PASS（包括上一版的 Newey-West 对照、Rank IC 对照、非重叠结构检查和 R06 的五种拦截）。

六、未解决问题（与上一版相同）
1. 外部公司行为和停牌清单仍为 UNVERIFIED。
2. LightGBM 的行采样在 Alpha158 原配置下不生效，本协议保持原配置。
3. 可复现性只限于同一环境（macOS、CPU、上述库版本、固定线程数），不保证跨平台逐位一致。
4. 实验 A 在 test 段被截尾的样本占比高于 train 段（7.76% 对 4.82%），只作记录。
