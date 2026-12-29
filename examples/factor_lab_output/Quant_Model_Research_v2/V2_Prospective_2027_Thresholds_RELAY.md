# 【Cursor 执行完成回传】Quant_Model_Research_v2 — 2027 协议门槛写入

## 本轮动作

- 仅更新 `Quant_Model_2027_Prospective_Validation_Protocol_v1`（md+json）与 `gate.json`
- 未接 2027 数据；未预测；未训练；未回测；未进 P2/P3
- 未改 P1 模型/preds；未改 Forward；未改 v1/ALSTM/COST_V1
- Paper=NO，Live=NO

## 协议状态

- status = `THRESHOLDS_WRITTEN_PENDING_FINAL_REVIEW`
- prospective_2027_executed = false

## 冻结模型

- 固定 **P1 V2_2026 Ridge**；Final Fit 至 2025；2027 用同一权重，不重训不更新
- 检验：训练截至 2025 的固定 Ridge 对 2027 新数据的横截面预测能力（严格前瞻）
- 模型老化是观察现象；禁止中途重训消除
- 指纹：`9e9a8a83f6845276940629e682a6c37a299be2ee220d892632713927290bb15c`

## 正式评价门槛（预注册）

| 指标 | 门槛 |
|---|---|
| n_days 成熟有效 | ≥180 |
| Mean IC | ≥0.020 |
| Mean RankIC | ≥0.020 |
| ICIR | ≥0.50 |
| RankICIR | ≥0.50 |
| IC 正值日占比 | ≥50% |
| 月度 IC 稳定性 | 至少 6 个有效月份为正 |

月度约束：每月 ≥15 个成熟有效交易日才纳入；必须报告每月 IC/RankIC/有效天数；禁止只展示年度汇总。

门槛 = 前瞻最低接受标准，≠ 交易资格。

## 评价时间

- **2028 年初之后**，且纳入评价的全部 H20 标签均已成熟
- 2027 末信号的 H20 不在 2027 年内成熟
- 未成熟标签不作失败/零收益样本
- 正式评价须报告：信号日期范围、标签成熟日期范围、有效交易日数、排除日期

## 补充冻结约束摘要

- 权重不可覆盖；Alpha158 列名顺序一致；CSI300 PIT（禁止现成分替代历史）
- P1 Shared Handler；score=Ridge.predict(X)
- 缺失/Inf/停牌必须记录；不得静默填补或删异常日
- H20_B + 成熟过滤；保存每日预测、输入指纹、模型指纹、评价结果
- 禁止据 2027 中间结果改模型/特征/标签/阈值
- **预测与评价分离**：生成预测时不读未来标签；成熟后由独立评价程序读标签
- COST_V1_CA=BLOCKED；Forward 不改

## 待 ChatGPT

- 最终审阅并冻结本协议（门槛已写入）
