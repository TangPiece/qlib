# 【Cursor 执行完成回传】Quant_Model_Research_v2 — P1_Freeze_DocAudit

## 裁决状态（约束事实）

- package: Quant_Model_Research_v2
- phase: P1_Freeze_DocAudit
- P1 Freeze Final: 有条件接受后的文档/证据补齐
- training_authorized: **false**（本轮未训练、未预测、未搜参、未回测）
- Paper=NO，Live=NO
- Forward / v1 / ALSTM / COST_V1：未改
- COST_V1_CA: BLOCKED；价格复权收益 ≠ 完整总收益
- holdout_parity_proven: **True**
- expanding_parity_proven: **True**
- p1a_parity_proven: **True**
- sample_parity_proven_extended: **True**

## 1. Fillna(0) 边界

- 仅 `fields_group=feature`，`fill_value=0`；**不填标签**
- 实现为 pandas `fillna`：**Inf 不会被当作 NaN 填掉**；审计中 Inf before=after
- 缺失统计（nan/zero/full_row）在 Fillna 前后均保留
- Holdout 2022 与 Expanding V2_2023…V2_2026 **同一 Handler 规则**

证据摘要：
```json
{
  "fillna_source_uses_pandas_fillna_only": true,
  "fields_group": "feature",
  "fill_value": 0,
  "labels_untouched_by_fillna": true,
  "inf_cells_before": 0,
  "inf_cells_after": 0,
  "inf_not_silently_treated_as_nan": true,
  "missing_stats_retained_in_reports": true,
  "note": "Fillna 仅 df[feature].fillna(0)；Inf 保留；标签靠 DropnaLabel 丢行，不被 0 填充"
}
```

## 2. LightGBM early_stopping_rounds=50

- 属性：**冻结协议参数**（非临时改动）
- 来源：P1 Manifest 落盘值 = LGBModel 源码默认 50
- P1-A：Train 2017–2020 + Valid 2021 早停 → `best_iteration`；Holdout 2022 只固定轮预测、不调参
- P1-B：每窗仅在 Fit-Train/Valid 上早停；**禁止用预测年 Historical OOS 早停或选模**
- P1-B Valid 日程：V2_Y 的 Valid=(Y-1) 年，Fit-Train=2017..(Y-2)，Predict=Y（不得用预测年及之后做 Valid）

```json
{
  "early_stopping_rounds": 50,
  "status": "frozen_protocol_parameter",
  "not_temporary": true,
  "source": "P1 Hyperparameter Manifest / LGBModel 源码默认；ChatGPT 有条件接受后维持",
  "p1a": {
    "fit_train": "2017-2020",
    "valid": "2021",
    "how_final_rounds_chosen": "LGBModel.fit 挂 early_stopping(50)，valid_sets 含 train+valid；lightgbm 4.x 按 Valid 指标停止；最终轮数 = booster.best_iteration（若未触发则接近 num_boost_round=1000）。该 best_iteration 在授权训练后写入 run meta，供 Holdout 固定轮预测。",
    "holdout_2022": "只预测：fit(num_boost_round=best_iteration) 或等价固定轮；禁止再早停/选模"
  },
  "p1b": {
    "per_window": "每窗仅在该窗 Fit-Train/Valid 上早停一次得到 best_iteration_w；预测年用固定轮预测；禁止用预测年 Historical OOS 早停或选模。",
    "valid_definition": "Valid = 训练窗最后一年；不得使用预测年及之后",
    "forbidden": "用预测年或其后数据做 early_stopping / 模型选择"
  }
}
```

## 3. DoubleEnsemble 源码语义

- epochs=28：epochs 传入 lgb.train(num_boost_round=self.epochs)，即**每个子模型**的 boosting 轮数，不是三模型合计总轮数。冻结 epochs=28 → 每个子模型最多 28 轮。
- SR/FS：子模型 k=0..num_models-1：训练后若非最后一个，用当前 ensemble 损失做 sample_reweight(SR) 与 feature_selection(FS)；最后一个子模型不再更新权重/特征。
- sample_ratios 五值：sample_targets 长度必须等于 bins_fs(=5)，不是 num_models。FS 将特征按 g_value 切成 bins_fs 箱，第 i 箱抽样比例 sample_targets[i]；与 3 个子模型无一一对应；每个需 FS 的子模型（前 num_models-1 个）都会跑一遍 FS。
- decay=0.5：decay=0.5 用于 SR：weight = 1/(decay**k_th * h_avg + 0.1)，k_th 为当前子模型序号（从 1 起）；衰减使后续轮对高 h 箱更敏感。
- Valid：fit 强制 prepare(['train','valid'])；每个子模型 lgb.train(valid_sets=[dtrain,dvalid]) 仅记录 evals；early_stopping_rounds=None 时不启用早停，轮数固定为 epochs。Valid 不用于按 Historical OOS/预测年选参。
- P1-B：P1-B 每窗 Valid 必须 ⊆ 训练窗且 end < 预测年起点；冻结：V2_Y 的 Valid = 训练窗最后一年（Y-1 年），Fit-Train = 2017..(Y-2)；预测年及之后数据不得进入 Valid/早停。

## 4. 样本一致性（扩展）

共享 Handler 下模拟 Ridge(整行 dropna) / LGB / DE 索引；预测段三模型均直接消费 DK_I 特征行。

```json
[
  {
    "block": "holdout_2022_predict",
    "identical": true,
    "n": 72600,
    "sha256_prefix": "f578ca33b9dc03b0",
    "purged": null
  },
  {
    "block": "V2_2023_train",
    "identical": true,
    "n": 422173,
    "sha256_prefix": "146caa7e2492ee2a",
    "purged": 6290
  },
  {
    "block": "V2_2024_train",
    "identical": true,
    "n": 494755,
    "sha256_prefix": "62a63d378ed20ea1",
    "purged": 6300
  },
  {
    "block": "V2_2025_train",
    "identical": true,
    "n": 567196,
    "sha256_prefix": "897bd6b9a575e8e7",
    "purged": 6280
  },
  {
    "block": "V2_2026_train",
    "identical": true,
    "n": 639753,
    "sha256_prefix": "caf8b0916e76c441",
    "purged": 6260
  },
  {
    "block": "p1a_train",
    "identical": true,
    "n": 276955,
    "sha256_prefix": "772995f4059c89ff",
    "purged": 6284
  },
  {
    "block": "p1a_valid",
    "identical": true,
    "n": 66435,
    "sha256_prefix": "29e851934405a89d",
    "purged": 6283
  }
]
```

## 5. H20 Purge（每窗可核对）

- exit_date = calendar[pos(signal_date) + 1 + 20]
- 若 exit_date > 该窗 maturity_cutoff（名义 train_end 之最后交易日）或越界 → purge，不进训练样本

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

## 6. 超参冻结要点（仍不授权训练）

- Ridge: alpha=1.0, fit_intercept=false, include_valid=false
- LGB/DE: num_threads=1（全平台）
- DE: num_models=3, epochs=28/子模型, SR/FS on, 保守树参, seed=2026
- 主标签 H20_B；诊断 H20_A；无 CSZScoreNorm(label)；无 H00300；Alpha158；CSI300 PIT
- 数据末日 2026-12-04；Historical OOS 2023–2026 非全新 OOS；2027+ 前瞻确认

## open_questions

- 仍等待显式 training authorization
- P1-B 在得到 best_iteration 后是否授权「2017..(Y-1) 全窗固定轮重拟合」需另行确认


---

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

