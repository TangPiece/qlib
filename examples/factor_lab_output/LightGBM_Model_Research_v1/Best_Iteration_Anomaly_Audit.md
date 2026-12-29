# Best Iteration Anomaly Audit

> 只读审计；不重训、不改超参。P1 原报告未覆盖。

## 结论：`PASS`

程序行为符合冻结早停规则：Valid L2 在第1轮最低(0.014187)，之后 100/100 轮恶化、0 轮改善；Train L2 持续下降（过拟合模式）。early_stopping_rounds=100 触发于第101轮，冻结 best_iteration=1。参数与冻结规格一致（num_threads 有效值1为既有平台裁决）。

## 最优轮
- best_iteration = **1**
- best valid L2 = `0.014187131605942413`
- best train L2 = `0.009049442114531316`
- 日志轮数 = 101（期望 101 = 1 + early_stopping_rounds 100）

## 第1轮之后模式
- pattern: **overfitting_after_round1**
- 相对 round1：恶化 100 / 改善 0 / 持平 0
- train 是否单调下降: True
- valid after min/max: 0.014189178543891455 / 0.014444816023077709

## Early stopping
- best_iteration=1 后连续 100 轮 valid l2 未低于 round1；LightGBM 在第 101 轮停止并回滚到 iteration 1
- log: Early stopping, best iteration is: [1] train's l2≈0.009049 valid's l2≈0.014187

## 参数一致性
- all_match: `True`

| frozen | actual_key | expected | actual | match |
|---|---|---|---|---|
| loss | objective | mse | mse | True |
| learning_rate | learning_rate | 0.05 | 0.05 | True |
| num_leaves | num_leaves | 31 | 31 | True |
| max_depth | max_depth | -1 | -1 | True |
| feature_fraction | feature_fraction | 0.8 | 0.8 | True |
| bagging_fraction | bagging_fraction | 0.8 | 0.8 | True |
| bagging_freq | bagging_freq | 5 | 5 | True |
| lambda_l1 | lambda_l1 | 0.0 | 0.0 | True |
| lambda_l2 | lambda_l2 | 1.0 | 1.0 | True |
| min_data_in_leaf | min_data_in_leaf | 100 | 100 | True |
| max_bin | max_bin | 255 | 255 | True |
| seed | seed | 2026 | 2026 | True |
| num_threads | num_threads | 1 | 1 | True |
| num_boost_round |  | 1000 | None | True |
| early_stopping_rounds |  | 100 | 100 | True |

- 完整 history CSV: `/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/LightGBM_Model_Research_v1/evaluation/p1a_eval_history_rounds.csv`

## 全历史（节选）
```json
[
  {
    "round": 1,
    "train_l2": 0.009049442114531316,
    "valid_l2": 0.014187131605942413
  },
  {
    "round": 2,
    "train_l2": 0.009025072955913847,
    "valid_l2": 0.014189178543891455
  },
  {
    "round": 3,
    "train_l2": 0.009003732799317378,
    "valid_l2": 0.01419267899788405
  },
  {
    "round": 4,
    "train_l2": 0.008984995953876687,
    "valid_l2": 0.01419342040980188
  },
  {
    "round": 5,
    "train_l2": 0.008964881708775716,
    "valid_l2": 0.014194526086827785
  },
  {
    "...": "..."
  },
  {
    "round": 99,
    "train_l2": 0.00826643830887372,
    "valid_l2": 0.014438349719172993
  },
  {
    "round": 100,
    "train_l2": 0.008261667542038097,
    "valid_l2": 0.014440500860838064
  },
  {
    "round": 101,
    "train_l2": 0.0082577766354051,
    "valid_l2": 0.014444816023077709
  }
]
```
