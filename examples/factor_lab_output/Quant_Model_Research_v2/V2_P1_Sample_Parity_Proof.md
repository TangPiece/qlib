# V2 P1 Sample Parity Proof（DocAudit 扩展）

**extended_proven = True**

- holdout_2022_predict: True
- expanding V2_2023..2026 train: True
- p1a train/valid: True

## 各块指纹与计数

```json
{
  "holdout_2022_predict": {
    "name": "holdout_2022_predict",
    "n_ridge": 72600,
    "n_lgb": 72600,
    "n_de": 72600,
    "index_sha256_ridge": "f578ca33b9dc03b0e21656e33c9193b9068fad5023e4b3f1996ef1304569f75a",
    "index_sha256_lgb": "f578ca33b9dc03b0e21656e33c9193b9068fad5023e4b3f1996ef1304569f75a",
    "index_sha256_de": "f578ca33b9dc03b0e21656e33c9193b9068fad5023e4b3f1996ef1304569f75a",
    "identical": true,
    "feature_stats_after_fillna": {
      "n_rows": 72600,
      "n_cols": 158,
      "nan_rate": 0.0,
      "inf_rate": 0.0,
      "zero_rate": 0.008031087631202706
    }
  },
  "V2_2023_train": {
    "name": "V2_2023_train",
    "n_ridge": 422173,
    "n_lgb": 422173,
    "n_de": 422173,
    "index_sha256_ridge": "146caa7e2492ee2a8fea1a8a38f583fd289f033cc41e66e8640b46cf8fa6c053",
    "index_sha256_lgb": "146caa7e2492ee2a8fea1a8a38f583fd289f033cc41e66e8640b46cf8fa6c053",
    "index_sha256_de": "146caa7e2492ee2a8fea1a8a38f583fd289f033cc41e66e8640b46cf8fa6c053",
    "identical": true,
    "purge": {
      "maturity_cutoff": "2022-12-30",
      "n_before": 428463,
      "n_after": 422173,
      "n_purged": 6290,
      "n_oob_exit": 0,
      "purge_rate": 0.014680380803009829
    },
    "n_incomplete_feature_rows_after_fillna": 0,
    "train_end": "2022-12-31",
    "predict_span": [
      "2023-01-01",
      "2023-12-31"
    ],
    "h20b_daily_mean_abs_max": 1.8851469718583758e-08
  },
  "V2_2024_train": {
    "name": "V2_2024_train",
    "n_ridge": 494755,
    "n_lgb": 494755,
    "n_de": 494755,
    "index_sha256_ridge": "62a63d378ed20ea1c9e731e55a65bbdfaec1cae2c480f6e0150042f1b8eb0a51",
    "index_sha256_lgb": "62a63d378ed20ea1c9e731e55a65bbdfaec1cae2c480f6e0150042f1b8eb0a51",
    "index_sha256_de": "62a63d378ed20ea1c9e731e55a65bbdfaec1cae2c480f6e0150042f1b8eb0a51",
    "identical": true,
    "purge": {
      "maturity_cutoff": "2023-12-29",
      "n_before": 501055,
      "n_after": 494755,
      "n_purged": 6300,
      "n_oob_exit": 0,
      "purge_rate": 0.012573469978345691
    },
    "n_incomplete_feature_rows_after_fillna": 0,
    "train_end": "2023-12-31",
    "predict_span": [
      "2024-01-01",
      "2024-12-31"
    ],
    "h20b_daily_mean_abs_max": 1.8851469718583758e-08
  },
  "V2_2025_train": {
    "name": "V2_2025_train",
    "n_ridge": 567196,
    "n_lgb": 567196,
    "n_de": 567196,
    "index_sha256_ridge": "897bd6b9a575e8e7adf32667e5c6e69f382164ba4f6ac3c120b0d5cb20403523",
    "index_sha256_lgb": "897bd6b9a575e8e7adf32667e5c6e69f382164ba4f6ac3c120b0d5cb20403523",
    "index_sha256_de": "897bd6b9a575e8e7adf32667e5c6e69f382164ba4f6ac3c120b0d5cb20403523",
    "identical": true,
    "purge": {
      "maturity_cutoff": "2024-12-31",
      "n_before": 573476,
      "n_after": 567196,
      "n_purged": 6280,
      "n_oob_exit": 0,
      "purge_rate": 0.010950763414685183
    },
    "n_incomplete_feature_rows_after_fillna": 0,
    "train_end": "2024-12-31",
    "predict_span": [
      "2025-01-01",
      "2025-12-31"
    ],
    "h20b_daily_mean_abs_max": 1.8851469718583758e-08
  },
  "V2_2026_train": {
    "name": "V2_2026_train",
    "n_ridge": 639753,
    "n_lgb": 639753,
    "n_de": 639753,
    "index_sha256_ridge": "caf8b0916e76c441cb14bd5dbe764ae571f8adf85f1d84e5e4acbc03546973db",
    "index_sha256_lgb": "caf8b0916e76c441cb14bd5dbe764ae571f8adf85f1d84e5e4acbc03546973db",
    "index_sha256_de": "caf8b0916e76c441cb14bd5dbe764ae571f8adf85f1d84e5e4acbc03546973db",
    "identical": true,
    "purge": {
      "maturity_cutoff": "2025-12-31",
      "n_before": 646013,
      "n_after": 639753,
      "n_purged": 6260,
      "n_oob_exit": 0,
      "purge_rate": 0.009690207472605041
    },
    "n_incomplete_feature_rows_after_fillna": 0,
    "train_end": "2025-12-31",
    "predict_span": [
      "2026-01-01",
      "2026-12-04"
    ],
    "h20b_daily_mean_abs_max": 1.8851469718583758e-08
  },
  "p1a_train": {
    "name": "p1a_train",
    "n_ridge": 276955,
    "n_lgb": 276955,
    "n_de": 276955,
    "index_sha256_ridge": "772995f4059c89ff32d237344731b4fa2cef1fe64bb23f216d4f251f062524e3",
    "index_sha256_lgb": "772995f4059c89ff32d237344731b4fa2cef1fe64bb23f216d4f251f062524e3",
    "index_sha256_de": "772995f4059c89ff32d237344731b4fa2cef1fe64bb23f216d4f251f062524e3",
    "identical": true,
    "purge": {
      "maturity_cutoff": "2020-12-31",
      "n_before": 283239,
      "n_after": 276955,
      "n_purged": 6284,
      "n_oob_exit": 0,
      "purge_rate": 0.022186210232347948
    }
  },
  "p1a_valid": {
    "name": "p1a_valid",
    "n_ridge": 66435,
    "n_lgb": 66435,
    "n_de": 66435,
    "index_sha256_ridge": "29e851934405a89d55f726713d4b3c1337b62eb39797a85477d6ad7a9a6cc9ef",
    "index_sha256_lgb": "29e851934405a89d55f726713d4b3c1337b62eb39797a85477d6ad7a9a6cc9ef",
    "index_sha256_de": "29e851934405a89d55f726713d4b3c1337b62eb39797a85477d6ad7a9a6cc9ef",
    "identical": true,
    "purge": {
      "maturity_cutoff": "2021-12-31",
      "n_before": 72718,
      "n_after": 66435,
      "n_purged": 6283,
      "n_oob_exit": 0,
      "purge_rate": 0.08640226628895184
    }
  }
}
```

## H20 Purge（每窗）

规则：exit_date = calendar[pos(signal)+1+20]；exit_date > 窗 maturity_cutoff 或越界 → purge。

```json
{
  "V2_2023": {
    "maturity_cutoff": "2022-12-30",
    "n_before": 428463,
    "n_after": 422173,
    "n_purged": 6290,
    "n_oob_exit": 0,
    "purge_rate": 0.014680380803009829
  },
  "V2_2024": {
    "maturity_cutoff": "2023-12-29",
    "n_before": 501055,
    "n_after": 494755,
    "n_purged": 6300,
    "n_oob_exit": 0,
    "purge_rate": 0.012573469978345691
  },
  "V2_2025": {
    "maturity_cutoff": "2024-12-31",
    "n_before": 573476,
    "n_after": 567196,
    "n_purged": 6280,
    "n_oob_exit": 0,
    "purge_rate": 0.010950763414685183
  },
  "V2_2026": {
    "maturity_cutoff": "2025-12-31",
    "n_before": 646013,
    "n_after": 639753,
    "n_purged": 6260,
    "n_oob_exit": 0,
    "purge_rate": 0.009690207472605041
  }
}
```
