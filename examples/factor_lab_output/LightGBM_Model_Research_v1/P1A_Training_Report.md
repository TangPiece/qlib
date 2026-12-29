# P1-A Training Report

## 冻结规格
- 特征：Alpha158 only；宇宙：CSI300 PIT
- 标签：Y_H21 = Stock_adjOpen[t+22]/Open[t+1]-1 − H00300_Close[t+22]/Close[t+1]-1
- alignment_status: **ASYMMETRIC**（个股 Open vs 基准 Close）；不得宣称严格同步可交易总收益超额
- 处理器：仅 DropnaLabel；无 CSZScoreNorm(label)；无 Winsorize；不删异常样本
- 超参：loss=mse, lr=0.05, num_leaves=31, max_depth=-1, feature_fraction=0.8,
  bagging_fraction=0.8, bagging_freq=5, lambda_l1=0, lambda_l2=1, min_data_in_leaf=100,
  max_bin=255, num_boost_round=1000, early_stopping_rounds=100, seed=2026
- effective/predict num_threads=1（macOS LGBModel 强制）

## 切分与 purge
- Train 信号：2017-01-03 ~ 2020-12-01（成熟截止 2020-12-31）
- Valid 信号：2021-01-04 ~ 2021-12-01（成熟截止 2021-12-31）
- Train 样本数：276600
- Valid 样本数：66137

## 早停结果
- **best_iteration（冻结）**：`1`
- valid best：`{"metric": "l2", "best_index_0based": 0, "best_value": 0.014187131605942413, "n_evals": 101}`
- 训练耗时：8.9s
- hyperparam_fingerprint：`11813d69ebbbb1e244886a3487af90f48a170a3b8fb5b7c1096f008676bf319b`
- label_definition_hash：`a4e2a7f644bfbf38367282a08d7c891bbda8d41c30995c1f32a0d22593bd8af7`

## 约束事实
- Paper=NO，Live=NO
- 无搜参；Holdout/OOS 未参与调参
- Forward 未改：`True`
- trading_qualification：BLOCKED（requires_separate_audit）

## P1-A Gate：`PASS`

## 早停结果备注
- Valid l2 在 iteration=1 最优，随后 100 轮无改善 → early stopping 触发，**冻结 best_iteration=1**。
- 本包禁止搜参/改超参；该结果原样保留供 ChatGPT 裁决是否接受。
