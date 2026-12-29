# Comparison Window Audit

- comparison_window_gate: **PASS**

## ALSTM pred（只读）

- exists: True
- pred_date_min/max: 2017-01-03 ~ 2026-11-11
- pred_rows: 717492
- pred_modified: False

## MOM12-1

- date_min/max: 2017-01-03 ~ 2026-12-02
- windows/capitals: ['IS', 'OOS'] / [100000.0, 200000.0]
- protocol_delta_rebalance_verified: False
- note: 已有 Regime_Strategy_Matrix_v1 MOM 日度权益（COST_V1）；是否与协议 §11 差额换仓/信号相位完全一致 → 本 Remediation 标不可验证；P3 若不符则同账本重算信号，不改策略定义

## 两套报告区间

1. **LightGBM Full OOS**：2023-01-03 ~ 2026-11-02 — 2023～最后成熟 Y21 标签对应信号日（退出日≤OOS_END）
2. **Common OOS**：2023-01-03 ~ 2026-11-11 — 三者共同有效交易/信号区间：≥2023-01-03 且 ≤ ALSTM pred 末日；MOM 覆盖至 2026-12-02，若协议不符则 P3 同账本重算后再比
   - limiting_factor: ALSTM pred_date_max=2026-11-11
   - label_eval_subwindow: {'start': '2023-01-03', 'end': '2026-11-02', 'note': '需成熟 Y21 的指标用此子窗（≈LightGBM Full OOS ∩ Common OOS）'}

## P3 回放约定（本阶段不执行）

- P3 将用同一 COST_V1 账本从 2023 起始重置资金回放 ALSTM pred（不重训、不改 pred）
- MOM12-1 若与协议不符则同账本按 BASELINE 表达式重算信号，不改策略定义
- 不重跑已 PASS 的 ALSTM 资格包
