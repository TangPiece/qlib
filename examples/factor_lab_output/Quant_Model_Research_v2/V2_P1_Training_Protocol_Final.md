# V2 P1 Training Protocol Final（Protocol Closure）

> training_authorized=false；Final Fit 规则已闭合；本轮不执行训练

## P1-A

1. **Fit-Train** 2017–2020；**Validation** 2021（LGB 早停定 `best_iteration`）
2. **Final Fit**：2017–2021 全部成熟样本（三模型共用），执行 H20 maturity purge
3. **Holdout 2022**：只预测与评价；不进早停 / 训轮选择 / 特征筛选 / 调参 / 选模

### 模型行为（P1-A）

- **Ridge**：alpha=1.0，fit_intercept=false；直接在 Final Fit 成熟样本拟合（无早停）
- **LightGBM**：Fit-Train/Valid 早停（`early_stopping_rounds=50` 冻结协议参数）→ `best_iteration`；
  Final Fit 以固定 `best_iteration` 重拟合；**Final Fit 禁止再早停**
- **DoubleEnsemble**：num_models=3，epochs=28；在 Final Fit 上训练；
  Validation 不参与最终模型 SR/FS 权重更新（见源码隔离）

## P1-B（前一年验证 → Final Fit → 预测下一年）

| 模型 | Fit-Train | Validation | Final Fit | Prediction |
|---|---|---|---|---|
| V2_2023 | 2017–2021 | 2022 | 2017–2022 | 2023 |
| V2_2024 | 2017–2022 | 2023 | 2017–2023 | 2024 |
| V2_2025 | 2017–2023 | 2024 | 2017–2024 | 2025 |
| V2_2026 | 2017–2024 | 2025 | 2017–2025 | 2026 |

- Validation = Y-1 年；Final Fit = 2017..(Y-1)；Predict = Y
- Fit-Train = 早停用子集 = 2017..(Y-2)
- **每个 Final Fit 必须重新执行该窗 H20 maturity purge**
- **禁止**用预测年及之后数据做训练 / 验证 / 早停 / SR / FS

### LightGBM（P1-B）

- 每窗 Fit-Train/Valid 早停一次 → `best_iteration_w`
- Final Fit：`num_boost_round=best_iteration_w`，**关闭早停**
- 预测年只用固定轮预测与评价

### DoubleEnsemble（P1-B / Final Fit）

- 隔离结论：isolation_verified=True
- Final Fit：df_train=Final Fit 成熟样本；df_valid=该窗 Validation 年（仍 < 预测年）仅作 eval 占位/日志；SR/FS 权重与特征选择只依赖 df_train（=Final Fit），不依赖 Valid 标签更新权重。
- Valid 用途：train_submodel 将 df_valid 放入 lgb.train(valid_sets=[dtrain,dvalid]) 仅记录 evals；early_stopping_rounds=None 时不早停；SR/FS 不读取 valid。

## Validation ↔ Final Fit 时间关系

```json
[
  {
    "model_window": "P1A",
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
    "relation": "Validation 2021 ⊂ Final Fit 末日年；Final Fit end 2021-12-31 < Predict 2022-01-01；Fit-Train 为早停子集，止于 Validation 前一年末"
  },
  {
    "model_window": "V2_2023",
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
    "relation": "Validation 2022 ⊂ Final Fit 末日年；Final Fit end 2022-12-31 < Predict 2023-01-01；Fit-Train 为早停子集，止于 Validation 前一年末"
  },
  {
    "model_window": "V2_2024",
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
    "relation": "Validation 2023 ⊂ Final Fit 末日年；Final Fit end 2023-12-31 < Predict 2024-01-01；Fit-Train 为早停子集，止于 Validation 前一年末"
  },
  {
    "model_window": "V2_2025",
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
    "relation": "Validation 2024 ⊂ Final Fit 末日年；Final Fit end 2024-12-31 < Predict 2025-01-01；Fit-Train 为早停子集，止于 Validation 前一年末"
  },
  {
    "model_window": "V2_2026",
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
    "relation": "Validation 2025 ⊂ Final Fit 末日年；Final Fit end 2025-12-31 < Predict 2026-01-01；Fit-Train 为早停子集，止于 Validation 前一年末"
  }
]
```

## 训轮与 seed 冻结

```json
{
  "seed": 2026,
  "lgb_early_stopping_rounds": 50,
  "lgb_num_boost_round_cap": 1000,
  "lgb_final_fit": "num_boost_round=best_iteration from Fit-Train/Valid; early_stopping disabled",
  "de_epochs_per_submodel": 28,
  "de_early_stopping_rounds": null,
  "ridge": "no rounds; closed-form Ridge"
}
```

## 统一评价（非交易收益）

日截面 IC/RankIC、ICIR、正日占比、年度、月度、预测分布、分位单调、Top10/Bottom10；
命名：IS_Holdout_2022 / Historical_OOS_2023_2026 / Forward_Confirm_2027plus
