# Rolling21D_VolPrice_Training_Protocol_Freeze_v1（协议草案，待冻结审查）

状态：`TRAINING_PROTOCOL_PROPOSED_PENDING_FREEZE` / `TRAINING_AUTHORIZATION = FALSE`。
本轮没有实例化或运行任何模型，没有训练，没有使用 OOS 数据。Paper=NO，Live=NO，EP Forward 未改。
证据：
- 静态校验：`PROTOCOL_STATIC_CHECKS.json`；
- 指纹：`PROTOCOL_FINGERPRINTS.json`；
- qrun 配置：`workflows/*.yaml`；
- 研究子类：`research_models.py`；
- 生成脚本：`build_protocol_configs_v1.py`。

## 1. 模型与输入结构

| 运行 | 模型（Qlib 原生） | 输入 | 数据集配置 |
|---|---|---|---|
| A_Ridge | `LinearModel(estimator=ridge)` | 11 个统计特征 | 实验 A 冻结配置 |
| A_LightGBM（种子 0–4） | `LGBModel` | 11 个统计特征 | 实验 A 冻结配置 |
| B_LSTM（种子 0–4） | `LSTMFullEval`（继承原生 `LSTM`，只改评估批次和预测维度） | 126 列，在模型内 reshape 成 21×6 | 实验 B 冻结配置（Per_Position 标准化） |

- 实验 A 的代表模型预先指定为 A_LightGBM；A_Ridge 作为可解释的线性参照。
- GRU 和 TCN 子类已经实现（`GRUFullEval`、`TCNFullEval`），但不在 v1 协议的运行清单里。

## 2. 损失、优化器、学习率、batch_size、种子（全部固定，不搜参）

| 项 | A_Ridge | A_LightGBM | B_LSTM |
|---|---|---|---|
| 目标 / 损失 | CSRankNorm 标签，最小二乘 + L2 惩罚 | CSRankNorm 标签，`loss=mse` | CSRankNorm 标签，`loss=mse` |
| 优化 | 解析解；`alpha=1.0`，`fit_intercept=True` | GBDT：`learning_rate=0.2`，`num_leaves=210`，`max_depth=8`，`subsample=0.8789`，`colsample_bytree=0.8879`，`lambda_l1=205.6999`，`lambda_l2=580.9768` | Adam，`lr=1e-3`；`hidden_size=64`，`num_layers=2`，`dropout=0`，`d_feat=6` |
| batch_size | — | — | 800 |
| 种子 | 不需要（确定性解） | 0、1、2、3、4（`seed`，并设 `deterministic=True`、`num_threads=8`、`force_row_wise=True`） | 0、1、2、3、4（`seed` 固定 numpy 和 torch） |
| 参数来源 | 本协议给定 | 逐字取自 Qlib 官方 Alpha158 LightGBM 基准（该基准同样用 DropnaLabel + CSRankNorm 标签） | 逐字取自 Qlib 官方 Alpha360 LSTM 基准（同样是 d_feat=6 的序列输入、CSRankNorm 标签） |

## 3. 训练轮数、早停、模型选择

| 项 | A_Ridge | A_LightGBM | B_LSTM |
|---|---|---|---|
| 拟合数据 | 只用 train（`include_valid=False`） | train | train |
| 上限 | — | `num_boost_round=1000` | `n_epochs=200` |
| 早停指标 | 无 | valid 上的 l2（LightGBM 用全部 66,009 行） | valid 上的 −MSE（`metric=loss`），由 `test_epoch` 计算，覆盖全部 66,009 行 |
| patience | — | `early_stopping_rounds=50` | `early_stop=20` |
| 选择规则 | 唯一解 | 取 valid 最优轮次 | 取 valid 最优 epoch 并恢复其参数（原生逻辑） |

除早停外，valid 不用于任何选择：不选超参数，不选种子，不选模型，不选特征。

## 4. Batch 规则

- **训练**：原生 `train_epoch` 每轮随机打乱后 drop_last。batch_size 为 800 时，每轮随机丢 674 行，每轮丢的样本不同，种子固定后可复现。这一点接受，不处理。
- **验证早停**：`LSTMFullEval.test_epoch` 保留最后一个不满批次，并按批次样本数加权，结果等于全样本指标。断言覆盖 66,009 行。（原生实现在 batch_size 800 时每轮会固定丢 409 行。）
- **预测**：每批输出用 `np.atleast_1d`；断言预测行数等于 infer 行数（OOS 为 280,736 行）。
- **NaN**：fit 之前断言 train 和 valid 的 learn 数据没有 NaN，predict 之前断言 infer 特征没有 NaN；出现 NaN 直接报错，不填补、不删行。
- **不调整 batch_size 来凑整除。**

## 5. OOS 使用规则

1. OOS（2023-01-03 ~ 2026-11-19，评价 280,384 行）只用于最终冻结模型的独立评价，不得用于早停、模型选择、超参数、种子、特征、窗口或标准化。
2. 每个预注册运行（共 11 个）只跑一次。看到 OOS 结果之后，不得补跑别的种子，不得改配置后重跑，不得删减评价年份。
3. 运行失败（报错、断言失败）可以修复工程问题后重跑，但需要记录原因，而且不得改动第 1、2、3 节的任何设定。
4. 尾部 6,300 行（2026-11-20 ~ 2026-12-18）标签未成熟，不在 test 段内，不参与任何评价。

## 6. 执行形态与评价（Alpha 阶段）

- **执行**：每个 yaml 用 `qrun` 跑 Qlib 原生 workflow，在 recorder 中落盘。不写自制的训练或回测脚本。
- **Record**：
  - `SignalRecord`：模型对 test 段做 predict；评价标签取 DK_R，即原始复权收益；
  - `SigAnaRecord`：`ana_long_short=False`，`ann_scaler=252`，输出日度 IC、ICIR、Rank IC、Rank ICIR。
- **不使用 `PortAnaRecord`**：组合与交易回测属于后续 Portfolio / Trading 阶段，不在本协议内。
- **补充统计**：只读取 recorder 落盘的 pred 和 label，不重算 Alpha。
  - 日度 Rank IC 序列的 Newey-West t 值，滞后 20，因为 21 日标签相互重叠；
  - 每隔 21 个交易日取样的非重叠 Rank IC 均值，对 21 种起点取平均。

## 7. A/B 比较规则（预注册，看到 OOS 之后不得更改）

1. 主指标：OOS 日度 Rank IC 的均值，评价标签为原始复权收益。
2. 每个模型的 5 个种子都要报告；带种子的模型取 5 个种子的**中位数**作为代表值。不挑选种子，不做事后集成。
3. 比较对象：B_LSTM 对 A_LightGBM；A_Ridge 只作参照。
4. 判定 B 优于 A，需要同时满足：B 的种子中位数 > A 的种子中位数；按种子配对（种子 k 对种子 k）有 ≥ 4/5 对是 B > A；B 的种子中位数对应的 Newey-West t 值 ≥ 2。
5. 所有模型都报告：Rank IC 均值、ICIR、Newey-West t 值、非重叠 Rank IC、各年 Rank IC。不因结果好坏增减指标。
6. 增量价值（实验 C：B 对 A 做残差化后的 Rank IC）另行预注册，不在 v1 协议内，也不授权。

## 8. 指纹（冻结后不得自行修改）

记录在 `PROTOCOL_FINGERPRINTS.json`，包括：
- Qlib commit `f4700caf`；12 个原生依赖源码相对该提交无改动，并逐个记录 sha256；
- lightgbm 4.7.0，torch 2.14.1，sklearn 1.9.1；
- 11 份 workflow yaml、`research_models.py` 以及两份 dataset 配置文件的 sha256。

## 9. 待裁决与已知限制

1. Ridge 的 `alpha=1.0` 是本协议直接给定的，没有来源依据；在 344,674 个样本、标准化后的特征上，接近 OLS。
2. LightGBM 和 LSTM 的超参数借自 Qlib 官方基准，这些基准原本针对 Alpha158 / Alpha360 的特征集，本研究没有调参。
3. 运行环境只有 CPU，`GPU=0` 实际不生效；`num_threads=8` 是固定值。
4. GRU 和 TCN 不在 v1 运行清单中。
5. 外部公司行为、停牌清单仍为 UNVERIFIED。
