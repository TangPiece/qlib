# Model Reproducibility Report

## 要求（冻结）
- 同环境、同配置、同线程（effective num_threads=1）可重复
- 逐位一致 **非必须**；记录数值容差

## P1-A 复现探针
- `{
  "best_iteration_run1": 1,
  "best_iteration_run2": 1,
  "best_iteration_match": true,
  "pred_corr": 0.9999999999999999,
  "pred_max_abs_diff": 0.0,
  "pred_mean_abs_diff": 0.0,
  "bitwise_identity_required": false,
  "tolerance_note": "同环境同配置同线程；逐位一致非必须",
  "n_compared": 72600
}`

## 环境
- seed=2026
- effective_num_threads=1 / predict_num_threads=1
- hyperparam_fingerprint=11813d69ebbbb1e244886a3487af90f48a170a3b8fb5b7c1096f008676bf319b
- label_definition_hash=a4e2a7f644bfbf38367282a08d7c891bbda8d41c30995c1f32a0d22593bd8af7
## P1-B
- 各年固定 num_boost_round=1，early_stopping=False
- 同环境同配置同线程可重复；逐位一致非必须
