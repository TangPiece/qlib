# V2 P1 Final Fit Parity Proof

**final_fit_parity_proven = True**

## 证明项

1. 每个 Final Fit 窗执行 H20 maturity purge 并记录计数
2. Fillna(0)+DropnaLabel 后三模型样本索引指纹一致
3. Validation / Final Fit / Predict 时间关系表可核对
4. 预测年及之后信号不进 Final Fit
5. seed / 训轮协议写入 Manifest
6. 各窗 n + config_hash 落盘

## 汇总

```json
[
  {
    "window": "P1A",
    "n": 349674,
    "purged": 6283,
    "cutoff": "2021-12-31",
    "identical": true,
    "index_sha256": "ef9f5f8d1169d553c7e3321b65e2af39108e6ba1396fc336c3371ef2b669a683",
    "config_hash": "f489ca16c131ae76116e39280bbc9ac268ab323bafcfe618b7542d9baac07f83",
    "no_predict_year": true
  },
  {
    "window": "V2_2023",
    "n": 422173,
    "purged": 6290,
    "cutoff": "2022-12-30",
    "identical": true,
    "index_sha256": "146caa7e2492ee2a8fea1a8a38f583fd289f033cc41e66e8640b46cf8fa6c053",
    "config_hash": "246563cf4e3b81d297023f74fd633f1cb8f25bd182eb0208f26d3dfd95605b42",
    "no_predict_year": true
  },
  {
    "window": "V2_2024",
    "n": 494755,
    "purged": 6300,
    "cutoff": "2023-12-29",
    "identical": true,
    "index_sha256": "62a63d378ed20ea1c9e731e55a65bbdfaec1cae2c480f6e0150042f1b8eb0a51",
    "config_hash": "e36e30986b90bc38b3dc3a3724e917e16dc839417582df2e32e9d51ae380f4ec",
    "no_predict_year": true
  },
  {
    "window": "V2_2025",
    "n": 567196,
    "purged": 6280,
    "cutoff": "2024-12-31",
    "identical": true,
    "index_sha256": "897bd6b9a575e8e7adf32667e5c6e69f382164ba4f6ac3c120b0d5cb20403523",
    "config_hash": "0a62957dbd4d81e5c1f44332abd0d057126607d33fc5b052a97caaa1521bf672",
    "no_predict_year": true
  },
  {
    "window": "V2_2026",
    "n": 639753,
    "purged": 6260,
    "cutoff": "2025-12-31",
    "identical": true,
    "index_sha256": "caf8b0916e76c441cb14bd5dbe764ae571f8adf85f1d84e5e4acbc03546973db",
    "config_hash": "d5bf5f7fb876926a4b85591f1fc1b6bf6cc17463e3d6caaa3984f7c1edebd8cd",
    "no_predict_year": true
  }
]
```

## 分窗明细

```json
{
  "P1A": {
    "name": "P1A",
    "fit_train": [
      "2017-01-01",
      "2020-12-31"
    ],
    "validation": [
      "2021-01-01",
      "2021-12-31"
    ],
    "final_fit": [
      "2017-01-01",
      "2021-12-31"
    ],
    "predict": [
      "2022-01-01",
      "2022-12-31"
    ],
    "n": 349674,
    "n_ridge": 349674,
    "n_lgb": 349674,
    "n_de": 349674,
    "identical": true,
    "index_sha256": "ef9f5f8d1169d553c7e3321b65e2af39108e6ba1396fc336c3371ef2b669a683",
    "purge": {
      "maturity_cutoff": "2021-12-31",
      "n_before": 355957,
      "n_after": 349674,
      "n_purged": 6283,
      "n_oob_exit": 0,
      "purge_rate": 0.017651008408318982
    },
    "max_signal_date": "2021-12-02",
    "predict_start": "2022-01-01",
    "no_predict_year_in_final_fit_signals": true,
    "validation_before_predict": true,
    "final_fit_end_before_predict": true,
    "exit_dates_le_cutoff_spotcheck": true,
    "config_hash": "f489ca16c131ae76116e39280bbc9ac268ab323bafcfe618b7542d9baac07f83"
  },
  "V2_2023": {
    "name": "V2_2023",
    "fit_train": [
      "2017-01-01",
      "2021-12-31"
    ],
    "validation": [
      "2022-01-01",
      "2022-12-31"
    ],
    "final_fit": [
      "2017-01-01",
      "2022-12-31"
    ],
    "predict": [
      "2023-01-01",
      "2023-12-31"
    ],
    "n": 422173,
    "n_ridge": 422173,
    "n_lgb": 422173,
    "n_de": 422173,
    "identical": true,
    "index_sha256": "146caa7e2492ee2a8fea1a8a38f583fd289f033cc41e66e8640b46cf8fa6c053",
    "purge": {
      "maturity_cutoff": "2022-12-30",
      "n_before": 428463,
      "n_after": 422173,
      "n_purged": 6290,
      "n_oob_exit": 0,
      "purge_rate": 0.014680380803009829
    },
    "max_signal_date": "2022-12-01",
    "predict_start": "2023-01-01",
    "no_predict_year_in_final_fit_signals": true,
    "validation_before_predict": true,
    "final_fit_end_before_predict": true,
    "exit_dates_le_cutoff_spotcheck": true,
    "config_hash": "246563cf4e3b81d297023f74fd633f1cb8f25bd182eb0208f26d3dfd95605b42"
  },
  "V2_2024": {
    "name": "V2_2024",
    "fit_train": [
      "2017-01-01",
      "2022-12-31"
    ],
    "validation": [
      "2023-01-01",
      "2023-12-31"
    ],
    "final_fit": [
      "2017-01-01",
      "2023-12-31"
    ],
    "predict": [
      "2024-01-01",
      "2024-12-31"
    ],
    "n": 494755,
    "n_ridge": 494755,
    "n_lgb": 494755,
    "n_de": 494755,
    "identical": true,
    "index_sha256": "62a63d378ed20ea1c9e731e55a65bbdfaec1cae2c480f6e0150042f1b8eb0a51",
    "purge": {
      "maturity_cutoff": "2023-12-29",
      "n_before": 501055,
      "n_after": 494755,
      "n_purged": 6300,
      "n_oob_exit": 0,
      "purge_rate": 0.012573469978345691
    },
    "max_signal_date": "2023-11-30",
    "predict_start": "2024-01-01",
    "no_predict_year_in_final_fit_signals": true,
    "validation_before_predict": true,
    "final_fit_end_before_predict": true,
    "exit_dates_le_cutoff_spotcheck": true,
    "config_hash": "e36e30986b90bc38b3dc3a3724e917e16dc839417582df2e32e9d51ae380f4ec"
  },
  "V2_2025": {
    "name": "V2_2025",
    "fit_train": [
      "2017-01-01",
      "2023-12-31"
    ],
    "validation": [
      "2024-01-01",
      "2024-12-31"
    ],
    "final_fit": [
      "2017-01-01",
      "2024-12-31"
    ],
    "predict": [
      "2025-01-01",
      "2025-12-31"
    ],
    "n": 567196,
    "n_ridge": 567196,
    "n_lgb": 567196,
    "n_de": 567196,
    "identical": true,
    "index_sha256": "897bd6b9a575e8e7adf32667e5c6e69f382164ba4f6ac3c120b0d5cb20403523",
    "purge": {
      "maturity_cutoff": "2024-12-31",
      "n_before": 573476,
      "n_after": 567196,
      "n_purged": 6280,
      "n_oob_exit": 0,
      "purge_rate": 0.010950763414685183
    },
    "max_signal_date": "2024-12-02",
    "predict_start": "2025-01-01",
    "no_predict_year_in_final_fit_signals": true,
    "validation_before_predict": true,
    "final_fit_end_before_predict": true,
    "exit_dates_le_cutoff_spotcheck": true,
    "config_hash": "0a62957dbd4d81e5c1f44332abd0d057126607d33fc5b052a97caaa1521bf672"
  },
  "V2_2026": {
    "name": "V2_2026",
    "fit_train": [
      "2017-01-01",
      "2024-12-31"
    ],
    "validation": [
      "2025-01-01",
      "2025-12-31"
    ],
    "final_fit": [
      "2017-01-01",
      "2025-12-31"
    ],
    "predict": [
      "2026-01-01",
      "2026-12-04"
    ],
    "n": 639753,
    "n_ridge": 639753,
    "n_lgb": 639753,
    "n_de": 639753,
    "identical": true,
    "index_sha256": "caf8b0916e76c441cb14bd5dbe764ae571f8adf85f1d84e5e4acbc03546973db",
    "purge": {
      "maturity_cutoff": "2025-12-31",
      "n_before": 646013,
      "n_after": 639753,
      "n_purged": 6260,
      "n_oob_exit": 0,
      "purge_rate": 0.009690207472605041
    },
    "max_signal_date": "2025-12-02",
    "predict_start": "2026-01-01",
    "no_predict_year_in_final_fit_signals": true,
    "validation_before_predict": true,
    "final_fit_end_before_predict": true,
    "exit_dates_le_cutoff_spotcheck": true,
    "config_hash": "d5bf5f7fb876926a4b85591f1fc1b6bf6cc17463e3d6caaa3984f7c1edebd8cd"
  }
}
```

## DE Valid ↔ SR/FS 隔离

```json
{
  "source_file": "qlib/contrib/model/double_ensemble.py",
  "sr_fs_inputs": "loss_curve/pred 来自 df_train；feature_selection(df_train, ...)；sample_reweight 无 valid",
  "sr_called_with_train_only": true,
  "fs_called_with_train_only": true,
  "loss_curve_from_train": true,
  "valid_usage_in_fit": "train_submodel 将 df_valid 放入 lgb.train(valid_sets=[dtrain,dvalid]) 仅记录 evals；early_stopping_rounds=None 时不早停；SR/FS 不读取 valid。",
  "final_fit_protocol": "Final Fit：df_train=Final Fit 成熟样本；df_valid=该窗 Validation 年（仍 < 预测年）仅作 eval 占位/日志；SR/FS 权重与特征选择只依赖 df_train（=Final Fit），不依赖 Valid 标签更新权重。",
  "no_predict_year_in_sr_fs": true,
  "isolation_verified": true
}
```
