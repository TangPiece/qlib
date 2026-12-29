# 【Cursor 执行完成回传】Quant_Model_Research_v2 — P1_Training_Protocol_Closure

## 约束事实

- phase: P1_Training_Protocol_Closure
- training_authorized: **false**
- final_fit_protocol_closed: **true**
- final_fit_parity_proven: **True**
- Paper=NO，Live=NO；未训练 / 未预测 / 未搜参 / 未回测
- Forward / LightGBM v1 / ALSTM / COST_V1：未改

## P1-A Final Fit 规则（已闭合）

1. Fit-Train 2017–2020；Validation 2021（LGB 早停）
2. Final Fit 2017–2021 成熟样本 + H20 purge（三模型共用）
3. Holdout 2022 只预测评价，不进早停/选模/调参

## P1-B Final Fit 日程（已闭合）

| 窗 | Fit-Train | Validation | Final Fit | Predict |
|---|---|---|---|---|
| V2_2023 | 2017–2021 | 2022 | 2017–2022 | 2023 |
| V2_2024 | 2017–2022 | 2023 | 2017–2023 | 2024 |
| V2_2025 | 2017–2023 | 2024 | 2017–2024 | 2025 |
| V2_2026 | 2017–2024 | 2025 | 2017–2025 | 2026 |

## Final Fit 样本证据

```json
[
  {
    "window": "P1A",
    "n": 349674,
    "purged": 6283,
    "identical": true,
    "cutoff": "2021-12-31"
  },
  {
    "window": "V2_2023",
    "n": 422173,
    "purged": 6290,
    "identical": true,
    "cutoff": "2022-12-30"
  },
  {
    "window": "V2_2024",
    "n": 494755,
    "purged": 6300,
    "identical": true,
    "cutoff": "2023-12-29"
  },
  {
    "window": "V2_2025",
    "n": 567196,
    "purged": 6280,
    "identical": true,
    "cutoff": "2024-12-31"
  },
  {
    "window": "V2_2026",
    "n": 639753,
    "purged": 6260,
    "identical": true,
    "cutoff": "2025-12-31"
  }
]
```

## 模型 Final Fit 行为

- Ridge：Final Fit 直接拟合；alpha=1.0；无早停
- LightGBM：Valid 早停得 best_iteration；Final Fit 固定轮且禁止再早停；early_stopping_rounds=50 为冻结协议参数
- DoubleEnsemble：Final Fit 上 epochs=28/子模型；SR/FS 仅用 Final Fit 训练数据；
  isolation_verified=True；Valid 仅 eval，不更新 SR/FS

## 时间隔离

- 预测年及之后数据不进训练 / 验证 / 早停 / SR / FS
- seed=2026；训轮协议已写入 Manifest

## open_questions

- 仍等待显式 training authorization 后方可实拟合
