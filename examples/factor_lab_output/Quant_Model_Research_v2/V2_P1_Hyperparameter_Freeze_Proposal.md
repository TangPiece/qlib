# V2 P1 Hyperparameter Freeze Proposal

> **待 ChatGPT 批准后方可训练** ｜ training_authorized=false ｜ 禁止 Optuna/网格/按 Historical OOS 调参

- Gate：**PASS** — 草案完整且标明来源与待批准；不等于授权训练

## Ridge

- class: `LinearModel`
- module: `qlib.contrib.model.linear`

### kwargs

```json
{
  "estimator": "ridge",
  "alpha": 1.0,
  "fit_intercept": false,
  "include_valid": false
}
```

### 来源

- 源码默认：LinearModel(estimator='ols', alpha=0.0, fit_intercept=False, include_valid=False) @ linear.py
- 官方 yaml examples/benchmarks/Linear/workflow_config_linear_Alpha158.yaml 使用 estimator=ols（无 ridge 专用 yaml）
- 本草案：estimator=ridge 以满足 V2 三模型范围；alpha=1.0 取 sklearn Ridge 常用保守起点（非 OOS 搜索）
- include_valid=False：Valid 仅早停/选择协议留给树模型；Ridge 不吞 Valid 进训练

## LightGBM

- class: `LGBModel`
- module: `qlib.contrib.model.gbdt`

### kwargs

```json
{
  "loss": "mse",
  "learning_rate": 0.05,
  "num_leaves": 31,
  "max_depth": -1,
  "feature_fraction": 0.8,
  "bagging_fraction": 0.8,
  "bagging_freq": 5,
  "lambda_l1": 0.0,
  "lambda_l2": 1.0,
  "min_data_in_leaf": 100,
  "max_bin": 255,
  "num_boost_round": 1000,
  "early_stopping_rounds": 50,
  "seed": 2026,
  "num_threads": 1
}
```

### 来源

- LGBModel 源码默认：loss=mse, early_stopping_rounds=50, num_boost_round=1000 @ gbdt.py
- 树结构保守值对齐仓库已接受的 LightGBM_Model_Research_v1 冻结集（非本包 Historical OOS 搜索）
- early_stopping_rounds 用源码默认 50（v1 曾用 100；本草案跟源码默认，待批准）
- 官方 workflow_config_lightgbm_Alpha158.yaml 含 learning_rate=0.2/num_leaves=210 等，数值呈历史调参痕迹 → 本草案不采用，仅作对照
- num_threads=1：darwin 既有裁决 + 跨平台可复现

### 明确拒绝

- 不得使用 Optuna/网格/随机搜索
- 不得按 Historical OOS 2023–2026 调参
- 不照搬官方 Alpha158 yaml 中疑似搜参后的小数超参作为 V2 冻结

### num_threads 策略

```json
{
  "requested": 1,
  "effective_expected_darwin": 1,
  "note": "直接冻结 1，避免 requested=-1 与 effective=1 文档歧义；与 LGBModel darwin 强制一致"
}
```

## DoubleEnsemble

- class: `DEnsembleModel`
- module: `qlib.contrib.model.double_ensemble`

### kwargs

```json
{
  "base_model": "gbm",
  "loss": "mse",
  "num_models": 3,
  "enable_sr": true,
  "enable_fs": true,
  "alpha1": 1.0,
  "alpha2": 1.0,
  "bins_sr": 10,
  "bins_fs": 5,
  "decay": 0.5,
  "sample_ratios": [
    0.8,
    0.7,
    0.6,
    0.5,
    0.4
  ],
  "sub_weights": [
    1,
    1,
    1
  ],
  "epochs": 28,
  "early_stopping_rounds": null,
  "colsample_bytree": 0.8,
  "learning_rate": 0.05,
  "subsample": 0.8,
  "lambda_l1": 0.0,
  "lambda_l2": 1.0,
  "max_depth": -1,
  "num_leaves": 31,
  "num_threads": 1,
  "verbosity": -1,
  "seed": 2026
}
```

### 来源

- 集成结构取官方 examples/benchmarks/DoubleEnsemble/workflow_config_doubleensemble_Alpha158.yaml：num_models=3, enable_sr/fs, bins, decay=0.5, sample_ratios, epochs=28
- 子树 boosting 超参与本草案 LightGBM 保守集对齐（非官方 yaml 的 0.8879/210 等）
- 源码默认 num_models=6/epochs=100；官方 Alpha158 yaml 更小更稳 → 取 yaml 结构 + 保守树参
- num_threads=1：弥补 DEnsembleModel 无 darwin 强制的缺口

## 共享约束

```json
{
  "universe": "CSI300 PIT",
  "features": "Alpha158",
  "label": "H20_B",
  "same_dataset_handler_split_filter_metrics": true,
  "excluded_models": [
    "XGB",
    "CatBoost",
    "MLP",
    "GRU",
    "LSTM"
  ]
}
```

## 批准状态

- pending_chatgpt_approval = true（三模型皆是）
- 本文件不构成训练授权
