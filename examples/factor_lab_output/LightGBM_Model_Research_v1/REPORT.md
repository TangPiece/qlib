# LightGBM_Model_Research_v1 — P0 Freeze Audit

> 生成：2026-12-08T00:42:45 ｜ Phase=P0 ｜ Paper=NO ｜ Live=NO ｜ 未训练 / 未预测 / 未回测 / 未搜参

## 1. 结论

**p0_verdict = FAIL**

根因：
- interface_gate=FAIL：num_threads 冻结值 -1 在本地 LGBModel(darwin) 被强制改为 1，无法原样传入，且多线程/单线程浮点累加顺序不同不保证逐位等价；按 DoD 不得自行替换，需裁决

| Gate | 结果 |
|---|---|
| interface_gate | FAIL |
| pit_gate | PASS |
| feature_coverage_gate | PASS |
| adjustment_gate | PASS |
| label_integrity_gate | PASS |
| leakage_gate | PASS |
| split_gate | PASS |
| ledger_readiness_gate | PASS |
| comparison_readiness_gate | PASS |
| forward_untouched | True |
| paper / live | false / false |
| **p0_verdict** | **FAIL** |

## 2. 冻结规格摘要（原样执行）

- 特征：Qlib Alpha158（158 列，日频，T Close 可用）；不混 Alpha360/L2Daily/FactorLab；infer_processors=[]，learn_processors=[DropnaLabel]
- 主标签 Y21 = [Open(t+22)/Open(t+1)-1] − 同式 SH000300；辅助 Y10/Y42 同构仅检验；回归
- 成熟：label_availability = 退出日 t+1+H；退出日 > 段截止日 → purge（Train/Valid/Holdout/各 OOS 训练集）
- 切分：IS 2017-01-03~2022-12-30（Train 2017–2020 / Valid 2021 仅早停 / Holdout 2022）；OOS 2023-01-03~2026-12-02，expanding 年度重训
- 超参：loss=mse, lr=0.05, num_leaves=31, max_depth=-1, feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=5, lambda_l1=0, lambda_l2=1, min_data_in_leaf=100, max_bin=255, num_boost_round=1000, early_stopping_rounds=100, seed=2026, num_threads=-1
- **早停解释（本 worker 采用，待 ChatGPT 确认）**：Train(2017–2020，退出日≤2020-12-31) + Valid(2021，退出日≤2021-12-31) 跑一次早停得 best_iteration；4 个年度 OOS 模型以该固定轮数重训，不再早停（实现入口：fit(num_boost_round=best_iteration, early_stopping_rounds=0)，lightgbm 4.7.0 中 early_stopping(0) → enabled=False）
- 交易（P3）：Top10 等权 / 21 交易日 / T Close→T+1 Open 差额换仓 / lot 100 / 10万+20万 / 佣金 5bp 最低 5 元 / 印花税 2023-08-28 前 1‰ 后 0.5‰（卖）/ 滑点 0（COST_V1）
- 协议 §9 有限修订只记在本包 config/protocol.json（LightGBM 仅作独立模型路线；禁止批量挖因子、禁止按 OOS 调整），SSOT 未改

## 3. 接口审计（LGBModel 15 项超参）

lightgbm 4.7.0 ｜ 平台 darwin ｜ 原样传入 14/15 ｜ 阻塞差异：num_threads

| 超参 | 冻结值 | 入口 | 实际生效 | 原样 | 语义等价 | 说明 |
|---|---|---|---|---|---|---|
| loss | mse | 构造参数 loss → params['objective']（LGBModel 只接受 mse/binary） | mse | 是 | 是 | lightgbm 中 'mse' 是 objective=regression(L2) 的别名；默认 metric=l2 |
| learning_rate | 0.05 | **kwargs → params['learning_rate']（lgb.train 时生效） | 0.05 | 是 | 是 | 规范参数名 |
| num_leaves | 31 | **kwargs → params['num_leaves']（lgb.train 时生效） | 31 | 是 | 是 | 规范参数名 |
| max_depth | -1 | **kwargs → params['max_depth']（lgb.train 时生效） | -1 | 是 | 是 | 规范参数名 |
| feature_fraction | 0.8 | **kwargs → params['feature_fraction']（lgb.train 时生效） | 0.8 | 是 | 是 | 规范参数名 |
| bagging_fraction | 0.8 | **kwargs → params['bagging_fraction']（lgb.train 时生效） | 0.8 | 是 | 是 | 规范参数名 |
| bagging_freq | 5 | **kwargs → params['bagging_freq']（lgb.train 时生效） | 5 | 是 | 是 | 规范参数名 |
| lambda_l1 | 0.0 | **kwargs → params['lambda_l1']（lgb.train 时生效） | 0.0 | 是 | 是 | 规范参数名 |
| lambda_l2 | 1.0 | **kwargs → params['lambda_l2']（lgb.train 时生效） | 1.0 | 是 | 是 | 规范参数名 |
| min_data_in_leaf | 100 | **kwargs → params['min_data_in_leaf']（lgb.train 时生效） | 100 | 是 | 是 | 规范参数名 |
| max_bin | 255 | **kwargs → params['max_bin']（lgb.train 时生效） | 255 | 是 | 是 | 规范参数名；Dataset 级参数，lgb.train 内 train_set._update_params(params) 在构造前注入，验证集 set_reference 复用 bin |
| num_boost_round | 1000 | 构造参数 num_boost_round（存 self.num_boost_round）→ lgb.train(num_boost_round=...)；fit(num_boost_round=N) 可覆盖 | 1000 | 是 | 是 | 不进 params；OOS 固定轮数可用 fit(num_boost_round=best_iteration) |
| early_stopping_rounds | 100 | 构造参数 early_stopping_rounds（存 self.early_stopping_rounds）→ callbacks=[lgb.early_stopping(n)]；fit(early_stopping_rounds=N) 可覆盖 | 100 | 是 | 是 | fit 恒挂 early_stopping 回调；lightgbm 4.x 中 stopping_rounds=0 → 回调 disabled，且 valid_sets 只含训练集时也自动禁用 → OOS 固定轮数可行 |
| seed | 2026 | **kwargs → params['seed']（lgb.train 时生效） | 2026 | 是 | 是 | 规范参数名；seed 派生 bagging_seed/feature_fraction_seed/data_random_seed |
| num_threads | -1 | **kwargs → params['num_threads'] | 1 | **否** | **否** | 本地 LGBModel 在 darwin 上强制 num_threads=1（libomp 双链接 SIGSEGV 规避，源码 __init__ 第 26–31 行），predict 也固定 num_threads=1；冻结值 -1 无法原样生效 |

附注：LGBModel 额外注入 verbosity=-1（非超参）；fit 内 valid_sets=[train, valid]，lightgbm 4.x 早停跳过训练集只看 valid l2；fit 调 R.log_metrics 需 R.start() 上下文。

## 4. 数据审计（Gate 0）

- 日历：数据末日 2026-12-04；冻结边界日全为交易日=True；OOS 末日 2026-12-02 之后另有 2 个交易日（不用于本包）
- PIT：2407 个交易日，每日成分数 300~300，窗口内出现过 607 只成分股，成分日样本 722100
- Alpha158：无负向 Ref（无未来函数）；与 qlib_bridge 配置一致=True；inf=0；成分日无任何特征行=108

| 年 | 成分日样本 | 平均覆盖 | 最低列覆盖 | 最低列 | <0.95 列数 | 整行完整率 |
|---|---|---|---|---|---|---|
| 2017 | 73200 | 0.9572 | 0.9165 | ROC60 | 82 | 0.8955 |
| 2018 | 72900 | 0.9709 | 0.9434 | ROC60 | 1 | 0.9335 |
| 2019 | 73200 | 0.9984 | 0.9915 | ROC60 | 0 | 0.9825 |
| 2020 | 72900 | 0.9989 | 0.9967 | ROC30 | 0 | 0.9926 |
| 2021 | 72900 | 0.9993 | 0.9974 | ROC60 | 0 | 0.9934 |
| 2022 | 72600 | 0.9996 | 0.9985 | ROC30 | 0 | 0.9963 |
| 2023 | 72600 | 1.0000 | 0.9997 | ROC60 | 0 | 0.9992 |
| 2024 | 72600 | 0.9993 | 0.9977 | ROC20 | 0 | 0.9950 |
| 2025 | 72900 | 0.9980 | 0.9959 | ROC10 | 0 | 0.9920 |
| 2026 | 66300 | 0.9990 | 0.9970 | ROC30 | 0 | 0.9933 |

- 复权：raw=adj/factor 落 0.01 价位格 1.0000（493 样本，最大偏差 open 0.0001093 / close 5.371e-05）；close/adjclose 恒定比例通过率 1.0000（714692 点）；$change=原始价环比，一致率 1.0000（713743 点）。首轮误按复权环比核对仅 0.3621，诊断后按字段实际定义修正（见 data_integrity.md）
- factor 日间漂移（|Δf|≤1e-3 桶）：p50 1.979e-05 / p99 0.0007926 / max 0.001 —— p50 为后复权价取整噪声，尾部含小额除权；披露不作 Gate
- SH000300：2017-01-03~2026-12-04 共 2409 日，open 缺失 0 日；factor 恒定=True

## 5. 标签完整性

- 抽样手算对账：120 个样本（每个 H 30 个有限值 + 10 个 NaN），直接读 .day.bin 原始 open 重算；最大绝对误差 **1.11e-07**（阈值 1e-6），NaN 不一致 0
- 各 H 最大误差：H10=1.09e-07；H21=1.11e-07；H42=9.72e-08

### H21 各段样本与 purge

| 段 | 信号区间 | 成熟截止 | 成分样本 | 标签缺失 | 有限标签 | purge 日数 | purge 样本 | 保留样本 | 末个保留信号日→退出日 |
|---|---|---|---|---|---|---|---|---|---|
| train | 2017-01-03 ~ 2020-12-31 | 2020-12-31 | 292200 | 9018 | 283182 | 22 | 6582 | 276600 | 2020-12-01 → 2020-12-31 |
| validation | 2021-01-04 ~ 2021-12-31 | 2021-12-31 | 72900 | 181 | 72719 | 22 | 6582 | 66137 | 2021-12-01 → 2021-12-31 |
| holdout | 2022-01-04 ~ 2022-12-30 | 2022-12-30 | 72600 | 94 | 72506 | 22 | 6590 | 65916 | 2022-11-30 → 2022-12-30 |
| oos_train_2023 | 2017-01-03 ~ 2022-12-30 | 2022-12-30 | 437700 | 9293 | 428407 | 22 | 6590 | 421817 | 2022-11-30 → 2022-12-30 |
| oos_train_2024 | 2017-01-03 ~ 2023-12-29 | 2023-12-29 | 510300 | 9301 | 500999 | 22 | 6600 | 494399 | 2023-11-29 → 2023-12-29 |
| oos_train_2025 | 2017-01-03 ~ 2024-12-31 | 2024-12-31 | 582900 | 9480 | 573420 | 22 | 6579 | 566841 | 2024-11-29 → 2024-12-31 |
| oos_train_2026 | 2017-01-03 ~ 2025-12-31 | 2025-12-31 | 655800 | 9844 | 645956 | 22 | 6558 | 639398 | 2025-12-01 → 2025-12-31 |
| oos_eval_2023 | 2023-01-03 ~ 2023-12-29 | 2026-12-02 | 72600 | 8 | 72592 | 0 | 0 | 72592 | 2023-12-29 → 2024-01-31 |
| oos_eval_2024 | 2024-01-02 ~ 2024-12-31 | 2026-12-02 | 72600 | 179 | 72421 | 0 | 0 | 72421 | 2024-12-31 → 2025-02-10 |
| oos_eval_2025 | 2025-01-02 ~ 2025-12-31 | 2026-12-02 | 72900 | 364 | 72536 | 0 | 0 | 72536 | 2025-12-31 → 2026-02-03 |
| oos_eval_2026 | 2026-01-05 ~ 2026-12-02 | 2026-12-02 | 66300 | 6148 | 60152 | 22 | 600 | 59552 | 2026-11-02 → 2026-12-02 |

### H10 / H42（仅检验）purge

| 段 | H10 purge 样本 / 保留 | H42 purge 样本 / 保留 |
|---|---|---|
| train | 3300 / 280578 | 12868 / 269339 |
| validation | 3297 / 69429 | 12872 / 59857 |
| holdout | 3300 / 69202 | 12890 / 59616 |
| oos_train_2023 | 3300 / 425806 | 12890 / 414552 |
| oos_train_2024 | 3300 / 498398 | 12900 / 487134 |
| oos_train_2025 | 3284 / 570847 | 12848 / 559579 |
| oos_train_2026 | 3280 / 643424 | 12824 / 632112 |
| oos_eval_2023 | 0 / 72592 | 0 / 72592 |
| oos_eval_2024 | 0 / 72433 | 0 / 72393 |
| oos_eval_2025 | 0 / 72573 | 0 / 72509 |
| oos_eval_2026 | 600 / 62863 | 598 / 53266 |

## 6. 切分 manifest（OOS）

| 模型 | 训练信号区间 | 成熟截止（退出日≤） | 预测区间 | 轮数 |
|---|---|---|---|---|
| LGBM_2023 | 2017-01-03 ~ 2022-12-30 | 2022-12-30 | 2023-01-03 ~ 2023-12-29 | best_iteration（固定，不早停） |
| LGBM_2024 | 2017-01-03 ~ 2023-12-29 | 2023-12-29 | 2024-01-02 ~ 2024-12-31 | best_iteration（固定，不早停） |
| LGBM_2025 | 2017-01-03 ~ 2024-12-31 | 2024-12-31 | 2025-01-02 ~ 2025-12-31 | best_iteration（固定，不早停） |
| LGBM_2026 | 2017-01-03 ~ 2025-12-31 | 2025-12-31 | 2026-01-05 ~ 2026-12-02 | best_iteration（固定，不早停） |

## 7. 账本与对照可用性

- COST_V1 账本（portfolio_share_ledger）合成调仓测试：印花税切换正确=True；逐票佣金/印花税可用同一 order_cost 精确派生=True；失败原因（lot_floor/stuck_buy/sold）正确=True
- 账本输出缺字段：佣金（逐票）、印花税（逐票）（P3 包装层派生，不改账本核心）
- P3 需处理：rebalance_day_ledger 逐票行不含佣金/印花税列；日级 sell_cost=佣金+印花税合计 → P3 需用同一 order_cost 逐票派生（本测试证明与账本合计逐分一致）
- P3 需处理：replay_topk_equity 只保存日级权益行，丢弃逐票 rows → P3 需在包装层收集 rows 输出交易明细
- P3 需处理：replay_topk_equity 里 day_comm=buy_cost、day_stamp=sell_cost 命名有误（未写入输出，不影响结果）→ P3 不复用该命名
- P3 需处理：rebalance_id 前缀写死 'ALSTM_'（仅标识）
- P3 需处理：load_and_freeze_pred 读 pickle；外部 pred 为 parquet 时需一行适配（score_wide 接口本身通用）
- P3 需处理：两档资金（10万/20万）通过 capital 参数各跑一次即可，无需改账本
- ALSTM 冻结产物：pred_frozen 717492 行（2017-01-03~2026-11-11），ledger 2017-01-03~2026-11-11（窗口 ['FULL']），gate=QUALIFIED_FOR_NEXT_REVIEW
- ALSTM pred 截止 2026-11-11 < 本包 OOS 末日 2026-12-02 → P3 对比只能在共同窗口（≤2026-11-11）
- ALSTM ledger 为 2017-01-03 起单条连续 FULL 账本（未在 2023-01-03 以 10万/20万 重置）→ 直接切片与 LGBM OOS 新开账本资金状态不同
- 严格同口径需用同一 P3 账本回放 pred_frozen（只回放冻结预测，不重训、不重跑 ALSTM 包）→ 列入 open_questions
- MOM12-1：已有 MOM Top10 COST_V1 日度权益（IS/OOS 分窗、10万/20万）；其是否按协议 §11 差额换仓及信号相位与本包一致，P0 不可验证 → 建议 P3 用同一账本以 BASELINE_V1 表达式 Ref($close,21)/Ref($close,252)-1 重算（P0 不计算）

## 8. Forward 指纹

- EP_Shadow_Forward_Run_v1 全部 90 个文件 sha256 前后一致：True；变更文件：无

## 9. Open questions

1. num_threads：冻结 -1，本地 LGBModel 在 macOS 强制 1（libomp SIGSEGV 规避）。是否接受 num_threads=1 作为平台冻结偏差（单线程确定性更强，速度慢）？
2. 早停解释（本 worker 采用）：Train 2017–2020 + Valid 2021 一次早停得 best_iteration，所有年度 OOS 模型固定该轮数、不再早停 —— 待确认
3. IS Holdout 2022 由早停模型（仅 Train 训练）预测、不重训 —— 待确认
4. 标签处理：冻结为原始 Y21 回归 + DropnaLabel；Qlib Alpha158 默认还有 CSZScoreNorm(label)，本包未采用 —— 待确认
5. 基准口径：个股复权 open 含分红复权，SH000300 为价格指数（本地无全收益指数）→ 超额含股息差，同式同日期但非全收益对全收益
6. OOS 评估标签：2026 年末段 H21 退出日超过 2026-12-02 的样本不可评估（数量见 purge_stats）；跨年退出允许用于评估
7. ALSTM 对照：pred 截止 2026-11-11，ledger 为 2017 起连续账本；严格同口径需在 P3 用同一账本回放 pred_frozen（不重训）
8. MOM12-1：已有 Regime_Strategy_Matrix_v1 日度权益，但 §11 差额换仓/信号相位一致性 P0 不可验证；建议 P3 同账本重算

## 10. 预注册阈值

```json
{
 "label_recon_max_abs_err": 1e-06,
 "label_recon_min_samples": 20,
 "pit_daily_min": 290,
 "pit_daily_max": 310,
 "feature_year_mean_cov_min": 0.95,
 "feature_year_min_cov_min": 0.8,
 "tick_grid_pass_rate_min": 0.995,
 "tick_grid_tol": 0.0015,
 "adjclose_ratio_pass_rate_min": 0.995,
 "change_consistency_pass_rate_min": 0.995,
 "bench_missing_max": 0
}
```
