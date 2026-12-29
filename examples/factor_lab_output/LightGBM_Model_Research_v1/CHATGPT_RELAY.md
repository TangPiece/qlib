【Cursor 执行完成回传】LightGBM_Model_Research_v1 — FINAL ARCHIVE

最终裁决：final_verdict = FAILED_OOS_YEAR_STABILITY
model_quality = NOT_ACCEPTED
trading_qualification = BLOCKED
p2_p3_authorized = false

| 层级 | 结果 |
|---|---|
| P1 Training Protocol | PASS |
| Directed Model Audit | PASS |
| OOS Prediction Qualification | FAIL |
| Model Quality | NOT_ACCEPTED |
| Trading Qualification | BLOCKED |
| COST_V1_CA | BLOCKED |
| forward_untouched | true |
| Paper / Live | NO / NO |

根因摘要
- 冻结门槛：2023–2025 至少 2 年 H21 IC 与 RankIC 双正
- 实际仅 2024 双正；2023 双负；2025 IC 正但 RankIC 负
- ex-2026 合并微正构成合并掩盖；2026 强表现不覆盖此前失败
- best_iteration=1 已证实为 Valid 过拟合早停的正确冻结，不构成质量验收

补充只读诊断（TopK vs 分位）
- 报告：分位差 ≈ +0.0036；Top10−Bottom10 ≈ −0.0050
- 排序方向两边均为高分=好，不是好坏弄反
- 分位口径 mean(D9)−mean(D0) 已精确复现 +0.00360644；D9 可用日仅 6、D0 可用日 714
- TopK 为固定 10 只的逐日差均值；弱离散/并列下 Top10≠整段最高分位桶
- 符号相反来自聚合口径 + 组宽 + 并列，非交易收益

归档约束已执行
- 全部 P1/模型/预测/审计产物保留，未删除、未覆盖历史结果
- 未改超参、未重训、未重预测、未交易回测
- 未进 P2/P3；未改 EP Forward；未改 ALSTM pred
- 候选标记 FAILED_OOS_YEAR_STABILITY；等待下一轮研究方向裁决
