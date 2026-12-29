# Rolling21D_VolPrice 训练协议 v1（Final Clarification 后，待最终冻结审查）

状态：`FINAL_PROTOCOL_CLARIFIED_PENDING_FREEZE_REVIEW` / `TRAINING_AUTHORIZATION = FALSE`。协议冻结与训练授权是两道独立的 Gate。
指令：
- `Rolling21D_VolPrice_Training_Protocol_Revision_v1`（R01–R06），修订前版本存档为 `TRAINING_PROTOCOL_v0.md`；
- `Rolling21D_VolPrice_Final_Protocol_Clarification_v1`（同编号 seed 比较的解释、判定条件、完整报告），修订前版本存档为 `TRAINING_PROTOCOL_v1rev.md`。
本轮没有实例化或运行任何模型，没有训练，没有计算真实数据上的 IC 或 Rank IC，没有读取或使用 OOS 表现，没有生成 mlruns。Paper=NO，Live=NO，EP Forward 未改。

证据文件：
- 静态校验 `PROTOCOL_STATIC_CHECKS.json`（含 `R01_lightgbm`、`R02_lstm` 两节）；
- 指纹 `PROTOCOL_FINGERPRINTS.json`；
- 评价定义与断言 `protocol_eval.py`，评价参照 `oos_eval_reference.csv.gz` 及其说明 `OOS_EVAL_REFERENCE.json`；
- 合成数据自检 `PROTOCOL_SELFTEST.json`（`protocol_selftest_v1.py`）；
- 研究子类 `research_models.py`，qrun 配置 `workflows/*.yaml`，生成脚本 `build_protocol_configs_v1.py`。

## 1. 模型与输入结构（与 v0 相同）

| 运行 | 模型 | 输入 | 数据集配置 |
|---|---|---|---|
| A_Ridge | Qlib 原生 `LinearModel(estimator=ridge)` | 11 个统计特征 | 实验 A 冻结配置 |
| A_LightGBM（种子 0–4） | `LGBModelAudited`：原生 `LGBModel` 训练逻辑不变，fit 后落盘实际生效参数 | 11 个统计特征 | 实验 A 冻结配置 |
| B_LSTM（种子 0–4） | `LSTMFullEval`：原生 `LSTM`，加全样本早停评估、安全预测、随机性控制和逐种子审计 | 126 列，在模型内 reshape 成 21×6 | 实验 B 冻结配置（Per_Position 标准化） |

- 主比较：B_LSTM 对 A_LightGBM。
- A_Ridge 的 `alpha=1.0` 是预先指定的固定基准值，不是经过验证的最优正则化强度；不在 valid 或 OOS 上调整；Ridge 只作线性参照，不参与 A/B 主结论。
- GRU、TCN 不在 v1 运行清单中。

## 2. 超参数与种子（固定，不搜参）

| 项 | A_Ridge | A_LightGBM | B_LSTM |
|---|---|---|---|
| 目标 / 损失 | CSRankNorm 标签，最小二乘 + L2 | CSRankNorm 标签，`loss=mse` | CSRankNorm 标签，`loss=mse` |
| 超参数 | `alpha=1.0`，`fit_intercept=True` | 逐字取自 Alpha158：`learning_rate=0.2`，`num_leaves=210`，`max_depth=8`，`subsample=0.8789`，`colsample_bytree=0.8879`，`lambda_l1=205.6999`，`lambda_l2=580.9768` | 逐字取自 Alpha360：Adam，`lr=1e-3`，`hidden_size=64`，`num_layers=2`，`dropout=0`，`d_feat=6`，`batch_size=800` |
| 可复现设置 | 确定性解 | `deterministic=True`，`force_row_wise=True`，`num_threads=1` | `torch_num_threads=4`，`torch.use_deterministic_algorithms(True)`，CPU |
| 种子 | 不需要 | `seed` 及 6 个子种子全部等于 k（k=0..4） | `seed`=k，统一控制 Python random、NumPy、PyTorch CPU |

## 3. R01：LightGBM 随机种子与采样参数（源码静态核验）

**参数传递路径。** yaml `task.model.kwargs` → `LGBModel.__init__(loss, early_stopping_rounds, num_boost_round, **kwargs)` → `self.params.update(kwargs)` → `lgb.train(self.params, …)`。在 macOS 上，本地 `LGBModel.__init__` 会把 `num_threads` 强制改为 1。以上三点都已从源码核验（`path_kwargs_into_params`、`path_params_into_lgb_train`、`darwin_forces_num_threads_1` 均为 true）。

**别名归一化。** 用 `lightgbm.basic._ConfigAliases` 把 yaml 键映射到规范参数名：`subsample` 对应 `bagging_fraction`，`colsample_bytree` 对应 `feature_fraction`，其余键与规范名相同。映射后没有重复的规范名。

**实际生效值**（lightgbm 4.7.0）：

| 参数 | yaml 值 | 实际生效 | 说明 |
|---|---|---|---|
| `bagging_freq` / `subsample_freq` | 未设置 | 0（默认） | Alpha158 原配置同样没有设置 |
| `bagging_fraction`（`subsample`） | 0.8789 | 写入但不生效 | LightGBM 只在 `bagging_freq>0` 时才做行采样，所以本协议下没有行采样 |
| `feature_fraction`（`colsample_bytree`） | 0.8879 | 生效，每棵树做列采样 | 由 `feature_fraction_seed` 控制 |
| `seed` | k | k | 未显式设置的子种子由它派生；显式设置的子种子优先 |
| `data_random_seed` | k（显式） | k | 生效：`bin_construct_sample_cnt` 默认 200,000，小于 train 的 344,674 行，分箱构建要做抽样 |
| `feature_fraction_seed` | k（显式） | k | 生效 |
| `bagging_seed` | k（显式） | k | 不生效，因为没有 bagging |
| `drop_seed` | k（显式） | k | 不生效，只在 dart 模式下使用（本协议是 gbdt） |
| `extra_seed` | k（显式） | k | 不生效，只在 `extra_trees=true` 时使用 |
| `objective_seed` | k（显式） | k | 不生效，只在 rank_xendcg 目标下使用（本协议是 mse） |
| `num_threads` | 1 | 1 | v0 写的是 8，但实际被强制为 1；v1 的 yaml 写明实际值 |

**结论。** 五个种子之间真正产生差异的随机过程有两个：分箱抽样（`data_random_seed`）和每棵树的列采样（`feature_fraction_seed`）。行采样不生效。Alpha158 超参数没有改动，也没有补 `bagging_freq`：原配置本来就没有这个参数，行采样不生效是 Alpha158 原基准的既有行为，在此作为事实列出。

**运行时核验。** fit 之后从 LightGBM 模型文本的 parameters 段读出实际生效参数（各子种子、`bagging_freq`、`bagging_fraction`、`feature_fraction`、`num_threads`、`deterministic`、`bin_construct_sample_cnt` 等），连同最优轮次、树数量和模型文本 sha256，写入 recorder 的 `seed_audit.pkl`。

## 4. R02：LSTM 随机种子（源码静态核验）

| 随机过程 | 控制方式 | 核验 |
|---|---|---|
| 网络初始化权重 | 原生 `LSTM.__init__` 先调用 `np.random.seed(seed)` 和 `torch.manual_seed(seed)`，再构建 `LSTMModel` | `native_seeds_before_net_build=true` |
| batch 打乱 | 原生 `train_epoch` 用 `np.random.shuffle(indices)`；子类在 fit 开头再次调用 `np.random.seed(seed)`，使打乱序列只由 seed 决定，不受数据加载阶段的影响 | `native_batch_shuffle_uses_np_random=true`，`subclass_reseeds_numpy_at_fit=true` |
| Python random | 原生代码没有使用；子类仍统一调用 `random.seed(seed)` | `native_uses_python_random=false`，`subclass_python_random_seeded=true` |
| DataLoader | 原生 LSTM 不使用 DataLoader，直接对 numpy 切片 | `native_uses_dataloader=false` |
| Dropout | `dropout=0`，没有随机丢弃 | 配置值 0.0 |
| 线程 / 算法 | `torch.set_num_threads(4)`，`torch.use_deterministic_algorithms(True)`，只用 CPU | 子类源码核验 |

**五次独立初始化。** 五份 yaml 的 seed 互不相同（0–4）。每个 qrun 都会重新实例化模型，`__init__` 按各自的 seed 构建网络。训练时会落盘 `init_param_sha256`，运行后断言五个种子的初始参数指纹两两不同。

**逐种子落盘**（`seed_audit.pkl`，并以 `audit_*` 前缀写入 recorder params）：seed、numpy、torch、python 各自的种子，线程数，确定性开关，设备，实际训练 epoch 数，最优 epoch，最优 valid 指标，valid 评估行数（应为 66,009），初始和最终参数 sha256，以及完整 valid 曲线。

**仍可能存在的非确定性来源。** 第一，不同机器、不同 torch 版本或底层 BLAS 下，浮点结果不保证逐位一致；本协议只保证在指纹记录的同一环境下可复现。第二，线程数改变会改变浮点归约顺序，所以线程数固定为 4。

## 5. 训练轮数、早停、Batch（与 v0 相同）

- **早停**：A_LightGBM 用 valid 上的 l2，`early_stopping_rounds=50`，`num_boost_round=1000`；B_LSTM 用 valid 上的 −MSE，`early_stop=20`，`n_epochs=200`，恢复最优 epoch 的参数。A_Ridge 只用 train 拟合。
- **valid 的用途**：只用于早停，不用于选择超参数、种子、模型或特征。
- **训练**：原生 drop_last，batch_size 为 800 时每轮随机丢 674 行，接受。
- **valid 评估**：保留最后一个不满批次并按样本数加权，覆盖全部 66,009 行。
- **预测**：每批输出用 `atleast_1d`，并断言预测行数等于 infer 行数。
- **NaN**：出现 NaN 直接报错，不填补、不删行。
- **batch_size**：不为凑整除而调整。

## 6. OOS 使用规则（与 v0 相同）

- **用途**：OOS（2023-01-03 至 2026-11-19）只用于最终评价，不用于早停或任何选择。
- **运行次数**：11 个运行每个只跑一次。看到结果后，不补跑种子，不改配置重跑，不删减评价年份。
- **工程失败**：可以修复后重跑，但要记录原因，且不改第 2 至 5 节的任何设定。
- **尾部数据**：2026-11-20 至 12-18 的 6,300 行标签未成熟，不参与评价。

## 7. R06：预测与标签对齐断言（强制；本轮只定义，没有对真实预测运行）

**输入。** recorder 中 `SignalRecord` 落盘的 pred.pkl 和 label.pkl（label 取 DK_R，即原始复权收益），以及冻结的评价参照 `oos_eval_reference.csv.gz`。

**评价参照**由 Qlib 原生 `DatasetH.prepare("test", col_set="label", data_key=DK_R)` 生成，内容如下：
- 实验 A 和实验 B 的标签逐行相同；
- 共 280,736 行，其中有效标签 280,384 行，无效 352 行；
- 939 个信号日，首个 2023-01-03，最后一个 2026-11-19；
- 键唯一；float32 往返完全一致；
- sha256 `4f8bdc4b…1d34d`。

**断言清单。** 在 `protocol_eval.align_and_assert` 中，任一条不满足即中止评价：
1. 按 instrument × signal_date 对齐，pred 和 label 都没有重复键；
2. pred 行数等于 280,736，键集合与参照相同，并且没有 NaN；
3. label 的键与 pred 逐行一致；label 数值与参照逐行相同（float32 比较，NaN 位置也相同），用来排除错位；
4. 无效标签恰好 352 行，剔除后最终评价样本恰好 280,384 行，键集合与参照的有效键集合相同；
5. 每日有效截面数量与参照逐日相同，共 939 天；同时输出每日截面数量。

**合成数据自检**（`PROTOCOL_SELFTEST.json`，全部 PASS）：
- 正确输入能通过；
- 重复键、标签错位一行、缺一行、预测含 NaN、每日数量不符这五种情况都会被拦截。

## 8. 评价指标定义（R03、R04、R05）

- **日度 Rank IC**：每个信号日，在有效标签样本上计算 pred 与 label 截面平均秩之间的 Pearson 相关，即 Spearman 相关。
- **ICIR**：日度 Rank IC 的均值除以标准差（ddof=1），不年化。
- **Newey-West t（R04）**：
  - 输入是日度截面 Rank IC 序列 \(r_1..r_T\)（OOS 期间 T=939）；
  - 计算公式：
    - \(e_t = r_t - \bar r\)；
    - \(\gamma_j = \frac{1}{T}\sum_{t=j+1}^{T} e_t e_{t-j}\)；
    - Bartlett 权重 \(w_j = 1 - \frac{j}{L+1}\)，L 固定为 20；
    - \(\mathrm{LRV} = \gamma_0 + 2\sum_{j=1}^{20} w_j \gamma_j\)；
    - \(t = \bar r / \sqrt{\mathrm{LRV}/T}\)。
  - 除以 T，不做有限样本自由度修正；不做预白化；不自动选 lag；不允许根据 OOS 结果改变 lag。
  - 自检：与 statsmodels HAC（`maxlags=20`，`use_correction=False`，Bartlett 核）的结果差 2.2e-16。
- **非重叠 Rank IC（R05）**，即 `NON_OVERLAPPING_RANK_IC_ROBUSTNESS_DIAGNOSTIC`：
  - 抽样方式：939 个信号日按时间编号 0..938；对起点 k=0..20，分别取编号 k、k+21、k+42、……的日子，每个起点有 44 或 45 天，相邻样本日的标签区间互不重叠。
  - 对每个起点求 Rank IC 均值 \(m_k\)，报告 21 个 \(m_k\) 的均值、最小值、最大值以及各起点的天数。
  - 21 个起点来自同一段市场历史，不是独立样本。它只作稳健性诊断，不作额外的显著性检验，也不能当作扩大了样本量。
  - 自检：步长全部为 21，每个信号日恰好被覆盖一次。
- **年度 Rank IC**：按信号日所在自然年，对日度 Rank IC 求均值。
- **模型汇总（R03）**：
  - 每个种子分别计算以上全部指标；
  - 模型汇总值取 5 个种子的中位数，包括 Rank IC 均值、Newey-West t、ICIR 和非重叠 Rank IC 均值；
  - 年度指标逐种子报告，并给出中位数；
  - 不按 OOS 表现选择任何单个种子；
  - 5 个种子不是 5 份独立的市场样本，不作为独立统计证据。
- 所有运行都报告全部指标，不因结果好坏增减指标。
- **完整结果报告（Clarification R03，强制）**：由 `protocol_eval.full_report` 生成。
  - 逐个列出 A_LightGBM 的 5 个种子、B_LSTM 的 5 个种子和 A_Ridge 参照结果。
  - 每一个都提供 Rank IC 均值、ICIR、Newey-West t、非重叠 Rank IC 和各年度 Rank IC，并同时报告 5 个种子的中位数。
  - 缺任何一个种子或任何一项指标都会直接报错。禁止只报告中位数而隐藏单个种子的结果。

## 9. A/B 比较规则（预注册，看到 OOS 之后不得更改）

判定 B 优于 A，三条必须同时满足：
1. B 的 OOS Rank IC 均值的 5 个种子中位数高于 A 的；
2. 在五组同编号种子的比较中（A_LightGBM 种子 k 对 B_LSTM 种子 k，k=0..4），至少 4/5 组是 B 的 Rank IC 均值更高。这一条只作方向一致性检查；
3. B 的 Newey-West t 的 5 个种子中位数 ≥ 2。

**同编号种子比较的统计解释（Clarification R01）。**
- A_LightGBM 种子 k 的随机过程是分箱抽样加逐树列采样；B_LSTM 种子 k 的随机过程是权重初始化加 batch 打乱。整数 seed 相同，并不表示两种模型的随机实验过程相互匹配。
- 因此，五组比较不称为配对统计检验，4/5 的方向一致性不解释为统计显著性，也不基于五组结果计算任何配对检验（例如配对 t 检验、符号检验、Wilcoxon 检验）。这一条只是预先注册的方向一致性描述。
- 判定输出字段 `c2_interpretation` 固定为 `DIRECTIONAL_CONSISTENCY_DESCRIPTION_ONLY_NOT_A_PAIRED_STATISTICAL_TEST`；输出中不含任何配对检验统计量。
- 初始参数指纹两两不同只能证明初始化不同，不能证明五次训练结果在统计上相互独立。5 个种子不作为 5 份独立的市场样本。

已删除 v0 中「选出 B 的中位数种子，再计算该种子的 Newey-West t」这条规则。合成数据自检覆盖了以下情况：
- 三条全部满足时，判定通过；
- 只有 3/5 组 B 更高时，判定失败；
- t 值过低时，判定失败；
- c2 被标注为「仅方向一致性」，且输出中没有配对检验统计量；
- 完整报告列出 5+5 个种子和 Ridge；缺种子、缺指标都会被拦截。

## 10. 执行形态（与 v0 相同）

- 每个 yaml 用 `qrun` 跑 Qlib 原生 workflow，记录写入 recorder。Record 只有 `SignalRecord` 和 `SigAnaRecord`（`ana_long_short=False`，`ann_scaler=252`），不使用 `PortAnaRecord`。
- 补充统计由 `protocol_eval.py` 计算，只读取 recorder 落盘的 pred 和 label，先执行 R06 断言，不重算 Alpha。

## 11. 与上一版的差异

**Revision 版相对 v0 的差异：**

| 项 | v0 | v1 | 原因 |
|---|---|---|---|
| LightGBM 模型类 | `LGBModel` | `LGBModelAudited`（训练逻辑不变） | R01：落盘实际生效参数 |
| LightGBM 子种子 | 只设 `seed` | 再显式设 6 个子种子，均等于 seed | R01：使实际随机过程可以静态核验 |
| LightGBM `num_threads` | 8 | 1 | v0 的值实际被强制为 1，v1 写明实际值，行为不变 |
| `bagging_freq` | 未设置 | 未设置（保持 Alpha158 原值） | 作为事实列出：行采样不生效 |
| LSTM 线程 / 确定性 | 未固定 | `torch_num_threads=4`，开启 `use_deterministic_algorithms` | R02 |
| LSTM Python random / fit 时重新播种 NumPy | 无 | 有 | R02 |
| 逐种子审计 | 无 | `seed_audit.pkl`（LightGBM 和 LSTM 都有） | R01、R02 |
| A/B 第 3 条 | 中位数种子的 NW t ≥ 2 | 5 个种子 NW t 的中位数 ≥ 2 | R03 |
| 各指标汇总 | Rank IC 均值取中位数 | 全部指标逐种子计算后取中位数；年度指标逐种子报告并给中位数 | R03 |
| Newey-West 定义 | 只写了 lag 20 | 完整公式、不做修正、经 statsmodels 对账 | R04 |
| 非重叠 Rank IC | 描述性 | 定义为稳健性诊断，明确抽样方式 | R05 |
| 对齐断言 | 无 | 5 条强制断言 + 冻结评价参照 + 合成自检 | R06 |
| Ridge | `alpha` 待裁决 | 预先指定的固定基准，不参与主结论 | 裁决意见 |

数据集、特征、标签、21 日窗口、标准化、模型架构、超参数数值、早停和 OOS 规则都没有改动。12 个原生依赖源码相对 Qlib commit `f4700caf` 没有改动。

**Final Clarification 相对 Revision 版的差异：**

| 项 | Revision 版 | Final Clarification 版 |
|---|---|---|
| A/B 第 2 条的名称 | 「同种子配对」 | 「五组同编号种子比较」，只作方向一致性检查 |
| 第 2 条的统计解释 | 未说明 | 明确不是配对统计检验，不解释为显著性，不计算配对检验 |
| 判定输出字段 | `paired_seeds`、`c2_paired_wins` | `same_index_seeds`、`c2_same_index_B_gt_A_count`、`c2_interpretation` |
| 种子完整性 | 取 A 与 B 种子的交集 | 断言 A 与 B 各自恰好是 0–4 这 5 个种子 |
| 完整报告 | 只有中位数汇总函数 | 新增 `full_report`：逐种子列出 5+5 个种子和 Ridge 的全部指标及中位数，缺项即报错 |

数据集、特征、标签、窗口、标准化、模型架构、超参数、随机种子、训练轮数、早停、OOS 规则和指标计算定义均未改动。11 份 yaml、`research_models.py`、评价参照和两份 dataset 配置的 sha256 与 Revision 版逐一相同；只有 `protocol_eval.py` 的 sha256 改变，改动内容仅限判定输出字段和新增的报告函数，指标计算函数逐行未改。

## 12. 指纹

`PROTOCOL_FINGERPRINTS.json` 中记录了：
- Qlib commit，以及 12 个原生源码各自的 sha256；
- 库版本：lightgbm 4.7.0、torch 2.14.1、sklearn 1.9.1；
- 11 份 yaml、`research_models.py`、`protocol_eval.py`、`oos_eval_reference.csv.gz` 和两份 dataset 配置的 sha256。

## 13. 未解决问题与已知限制

1. 外部公司行为和停牌清单仍为 UNVERIFIED。
2. LightGBM 的行采样（`subsample`）在 Alpha158 原配置下不生效；本协议保持原配置，没有补 `bagging_freq`。
3. 可复现性只在指纹记录的同一环境（macOS、CPU、上述库版本、固定线程数）下保证，不保证跨平台逐位一致。
4. 实验 A 在 test 段被截尾（clip）的样本占比高于 train 段（7.76% 对 4.82%），只作记录。
5. LightGBM 和 LSTM 的超参数借自 Qlib 官方基准，没有针对本研究调参。
6. GRU、TCN 以及增量实验 C 都不在 v1 范围内。
