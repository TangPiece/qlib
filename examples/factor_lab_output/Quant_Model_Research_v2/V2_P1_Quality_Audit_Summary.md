# V2_P1_Quality_Audit_Summary

## 裁决：`CONDITIONAL`

仅允许 PASS / CONDITIONAL / FAIL。本审计为 READ_ONLY。

## 关键结论

1. **ICIR 口径**：确认 `mean/std(ddof=1)*sqrt(252)`；与原报告一致（match=True）。
2. **IC 重算**：5×3 全匹配=True。
3. **V2_2026 天数**：预测 223 日、IC 有效 202 日 → H20 成熟度截断（DATA_END=2026-12-04），非失败。
4. **P1A DE 一致性**：`CONDITIONAL` — saved pred/metrics self-consistent; repaired de_model.pkl may differ from pred-producing model (original train used DEnsembleModel; repair used SafeDEnsembleModel). Do not treat repaired pkl as bit-identical source of frozen preds.
5. **稳定性**：
   - Ridge：各窗 IC 均为正；Historical OOS 中 2024/2026 相对更强，2025 偏弱但仍为正。
   - LightGBM：P1A best_iteration=1 仍给出正 Holdout IC；2023 接近 0；2024/2026 为正；2025 RankIC 弱。
   - DoubleEnsemble：2023/2025 IC 为负或接近 0；2024/2026 较强；跨年不稳定，不可因单年改参。

## 约束
- Paper=NO，Live=NO
- 未重训、未重写 preds、未搜参、未回测
- 未进 P2/P3；不授权因弱年改参

## 交付清单
- V2_P1_Prediction_Integrity_Audit.md
- V2_P1_IC_Recalculation_Audit.md
- V2_P1_Prediction_Distribution_Audit.md
- V2_P1_Yearly_Monthly_Stability.md
- V2_P1_CrossSection_Contribution_Audit.md
- V2_P1_Artifact_Consistency_Audit.md
- V2_P1_Quality_Audit_Summary.md

## 弱 IC 窗（保留，不删）

- V2_2023/DoubleEnsemble ic_mean=-0.0020
- V2_2025/DoubleEnsemble ic_mean=-0.0063
