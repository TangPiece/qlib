# Interface Compatibility Report — LightGBM_Model_Research_v1

- phase: `P0_Remediation`
- interface_gate: **PASS**
- platform: `darwin` / `macOS-26.5.2-arm64-arm-64bit`
- lightgbm: `4.7.0`

## Execution（ChatGPT 裁决环境适配）

```yaml
execution:
  requested_num_threads: -1
  effective_num_threads: 1
  predict_num_threads: 1
  reason: Local Qlib macOS compatibility constraint. Single-thread execution enforced
    by Qlib.
  reproducibility:
    same_environment: required
    same_config: required
    bitwise_identity: not_required
    numerical_tolerance: documented
```

## 结论

- 冻结超参其余 14 项原样传入：True
- `num_threads` 请求值 `-1`，有效训练/预测线程 `1`（Qlib LGBModel darwin 强制）
- 属环境适配非搜参；`bitwise_identity: not_required`
- 复核后 `interface_gate=PASS`

## 逐项

| hyperparam | frozen | effective | passed_as_is |
|---|---:|---:|---|
| loss | mse | mse | True |
| learning_rate | 0.05 | 0.05 | True |
| num_leaves | 31 | 31 | True |
| max_depth | -1 | -1 | True |
| feature_fraction | 0.8 | 0.8 | True |
| bagging_fraction | 0.8 | 0.8 | True |
| bagging_freq | 5 | 5 | True |
| lambda_l1 | 0.0 | 0.0 | True |
| lambda_l2 | 1.0 | 1.0 | True |
| min_data_in_leaf | 100 | 100 | True |
| max_bin | 255 | 255 | True |
| num_boost_round | 1000 | 1000 | True |
| early_stopping_rounds | 100 | 100 | True |
| seed | 2026 | 2026 | True |
| num_threads | -1 | 1 | False |

生成时间: 2026-12-08T10:27:08
