# 【Cursor 执行完成回传】Quant_Model_Research_v2 — P1_Prediction_Quality_Audit

## 约束事实

- phase: P1_Prediction_Quality_Audit
- 裁决: **CONDITIONAL**
- Paper=NO，Live=NO
- Forward 未改: True
- 只读：未重训、未覆盖 preds/模型、未搜参、未回测、未进 P2/P3

## 关键数字

- ICIR 口径: mean(IC)/std(IC, ddof=1)*sqrt(252)；与原报告匹配=True
- IC/RankIC/n_days 全窗重算匹配=True
- V2_2026: pred_days=223, ic_days=202；原因=H20 成熟度截断（DATA_END），非失败
- P1A DE 一致性: CONDITIONAL

## 稳定性要点（非交易收益）

- Ridge: 各窗 IC 为正；2025 偏弱
- LightGBM: 2023 近 0；P1A best_iteration=1 按协议保留
- DoubleEnsemble: 2023/2025 弱/负；2024/2026 较强 → 跨年不稳

## 冻结提醒

- 不因弱年改参；Historical OOS ≠ 全新 OOS
- 冻结评价以已存 pred 为准（P1A 修复 pkl 若与 pred 非 bit 一致则 CONDITIONAL）
