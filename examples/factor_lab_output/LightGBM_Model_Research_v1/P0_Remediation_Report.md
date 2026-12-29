# P0 Remediation Report — LightGBM_Model_Research_v1

- generated_at: 2026-12-08T10:27:08
- phase: `P0_Remediation`
- p0_verdict: **FAIL**
- paper/live: `False` / `False`
- forward_untouched: `True`

## 子 Gate

| Gate | Status |
|---|---|
| interface_gate | PASS |
| dividend_benchmark_gate | BLOCKED |
| comparison_window_gate | PASS |
| prior_p0_gates_accepted | {'pit_gate': 'PASS', 'feature_coverage_gate': 'PASS', 'adjustment_gate': 'PASS', 'label_integrity_gate': 'PASS', 'leakage_gate': 'PASS', 'split_gate': 'PASS', 'ledger_readiness_gate': 'PASS', 'comparison_readiness_gate': 'PASS', 'accepted_without_rerun': True, 'note': '不重跑已 PASS 八项整套审计；仅引用既有产物'} |

## 1. Interface

- 保留冻结超参其余项；写入 execution（requested=-1, effective=1, predict=1）
- 属环境适配非搜参；复核 **PASS**

## 2. 股息口径（强制阻塞）

- 本地合格 CSI300 全收益指数：**不存在**
- gate: **BLOCKED**
- 禁止自行替换；候选见 `dividend_benchmark_audit.md`
- **本项未解决 → p0_verdict 不得 PASS，不得进 P1**

## 3. 训练协议冻结

- Train 2017–2020；Valid 2021；Holdout 2022（早停模型直接预测、不重训、不调参）
- Early stop 一次 → 固定 best_iteration
- 2023–2026 expanding：成熟标签重训 + 固定轮数 + 不再早停
- 2023 可用 2022 成熟样本，不可用其表现调参

## 4. 标签

- 保留原始 Y21；无 CSZScoreNorm(label)；无 Winsorize
- 分布 n=706108 mean=0.000936 std=0.100209 P1=-0.207547 P50=-0.008674 P99=0.320542 min=-0.726179 max=2.388127
- 明细：`evaluation/label_distribution_summary.json`

## 5. 比较区间

- LightGBM Full OOS: 2023-01-03 ~ 2026-11-02
- Common OOS: 2023-01-03 ~ 2026-11-11（受 ALSTM pred≤2026-11-11 约束）

## Open Questions

- 股息基准：本地无 CSI300 全收益指数；候选 A 导入官方全收益 / B 保留价格指数并文档化偏差 / C 成分合成（禁止静默）——等裁决
- 价格指数 vs 全收益收益差异诊断：不可验证（缺全收益序列）
- MOM12-1 与协议 §11 差额换仓/信号相位一致性：不可验证；P3 必要时同账本重算
- Common OOS 受 ALSTM pred 截止 2026-11-11 约束；LightGBM Full OOS 可更长

## 产物

- `P0_Remediation_Report.md`
- `updated_frozen_config.yaml` / `config/frozen_config.yaml`
- `interface_compatibility_report.md`
- `dividend_benchmark_audit.md`
- `comparison_window_audit.md`
- `updated_final_gate.json` / `gate.json`
- `evaluation/label_distribution_summary.json`
- `config/training_protocol.json`
- `audit/forward_check_remediation.json`
