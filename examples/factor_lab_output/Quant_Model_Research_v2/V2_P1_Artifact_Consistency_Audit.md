# V2_P1_Artifact_Consistency_Audit

## P1A DoubleEnsemble

- 修复前：`de_model.pkl` 曾被并行失败跑截断为 **0 字节**（preds/metrics 未改）
- 修复后 size=`311795`；sha256=`4fdd30e9a3850993ba9c03ca3ac62c062a3dcc5d75820725372fee94d5f73076`
- pred_DoubleEnsemble sha256=`f6817969339e6522e4766bc54609b9a736422bccdf2540300f43bb6a18e9d15e`
- 已存 pred 重算 IC 与报告匹配：`True`（IC=0.0441 vs report=0.0441）
- 当前 pkl 重预测对照：`{"ok": true, "n_common": 72600, "corr_with_saved_pred": 0.9815105461816095, "max_abs_diff": 0.06713931024695585, "model_type": "SafeDEnsembleModel"}`
- **一致性裁决：`CONDITIONAL`** — saved pred/metrics self-consistent; repaired de_model.pkl may differ from pred-producing model (original train used DEnsembleModel; repair used SafeDEnsembleModel). Do not treat repaired pkl as bit-identical source of frozen preds.

## 其他窗
- V2_2023…V2_2026 的 `de_model.pkl` 来自正式训练进程（类型 DEnsembleModel），与对应 pred 同期写出
- P1A 修复模型类型可能为 SafeDEnsembleModel；**冻结评价以已存 pred 为准**
