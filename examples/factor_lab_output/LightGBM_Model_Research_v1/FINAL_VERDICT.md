# FINAL VERDICT — LightGBM_Model_Research_v1

**最终裁决：`FAILED_OOS_YEAR_STABILITY`**

- 模型质量：**NOT_ACCEPTED**
- 交易资格：**BLOCKED**
- P1 协议执行：PASS；Directed Audit：PASS；OOS Qualification：**FAIL**
- best_iteration=**1**（冻结，不重训）
- Paper/Live：NO/NO；P2/P3：**不授权**；COST_V1_CA：BLOCKED
- Forward 未改：`True`

## 根因摘要
OOS_YEAR_STABILITY FAIL：2023–2025 仅 2024 年 H21 IC 与 RankIC 双正；2023 双负、2025 RankIC 为负；ex-2026 合并微正构成合并掩盖。Directed Audit PASS 仅证实 best_iteration=1 为 Valid 过拟合早停的程序正确冻结，不构成模型质量验收。P2/P3 未授权。

## 补充诊断（只读）
ex-2026 分位差≈+0.0036 与 Top10−Bottom10≈−0.0050 符号相反，主要因为：(1) 分位用 mean(D9)−mean(D0) 且两列日期集合不同；(2) TopK 为固定 10 只的逐日差均值；(3) 预测离散弱、并列多，Top10 不等于整段最高分位桶。排序方向两边相同。非交易收益。

本归档不删除既有模型/预测/审计产物；不改超参、不重训、不进 P2/P3。
