# 【Cursor 执行完成回传】Quant_Model_Research_v2 — 2027 协议规格补齐

## 本轮动作

- 仅更新协议 md+json、gate、本 RELAY
- 未接 2027、未预测、未训练、未回测、未进 P2
- 未改 P1 产物 / Forward；Paper=NO，Live=NO

## 状态

- ChatGPT 裁决：门槛数值全部接受、不再改数值；`CONDITIONAL_APPROVAL_PENDING_FINAL_SPECIFICATION`
- 协议 status = `PENDING_FINAL_FREEZE`（停等最终 FROZEN）
- prospective_2027_executed = false

## 门槛表（数值不变）

| 指标 | 门槛 |
|---|---|
| n_days 成熟有效 | ≥180 |
| Mean IC | ≥0.020 |
| Mean RankIC | ≥0.020 |
| ICIR | ≥0.50 |
| RankICIR | ≥0.50 |
| IC 正值日占比 | ≥50% |
| 月度 IC 稳定性 | ≥6 个有效月月度 IC 严格 >0 |

## 已补齐规格（5 项 + 裁决）

1. **ICIR/RankICIR**：mean/std(ddof=1)*sqrt(252)；仅成熟有效日；先每日横截面再时间序列；禁合并股票日整体相关；禁改年化系数
2. **月度**：有效月≥15日；月度IC=日IC算术平均；正月=严格>0；≥6正月；12月全报；有效月<6→`INSUFFICIENT_MONTHLY_SAMPLE`；稳定性只用IC
3. **日截面（复用P1）**：对齐dropna；按日；cs_n<5跳过；Pearson/Spearman；记录PIT数/有效预测/有效标签/参与IC数；禁事后删差日
4. **特征异常**：严格 P1 Fillna(0)+DropnaLabel；记填充量；Inf不静默变0；标签缺失/未成熟/特征异常分录；禁改Handler提覆盖
5. **工件复现**：模型引用+SHA256+配置/列序/输入/预测指纹+环境；失败→`FROZEN_MODEL_INTEGRITY_FAILURE`，禁临时重训
6. **裁决**：全过→`PROSPECTIVE_VALIDATION_PASS`；样本够但门槛未过→`PROSPECTIVE_VALIDATION_FAIL`；样本不足→`INSUFFICIENT_DATA`；完整性失败→`INTEGRITY_FAILURE`；PASS≠交易资格

## P1 日截面有效样本规则摘要

pred 与 H20_B 对齐后 dropna；按日分组；当日截面股票数 < 5 则该日不计入 IC；当日 Pearson=IC、Spearman=RankIC；仅有限值计入日度序列；禁止合并股票×日整体相关。

## 冻结模型

- P1 V2_2026 Ridge；Final Fit 至 2025；同一权重；SHA256=`9e9a8a83f6845276940629e682a6c37a299be2ee220d892632713927290bb15c`
