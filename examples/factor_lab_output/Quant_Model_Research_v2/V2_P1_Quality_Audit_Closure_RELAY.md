# 【Cursor 执行完成回传】Quant_Model_Research_v2 — P1_Quality_Audit_Closure

## 约束事实

- ChatGPT 正式裁决：P1 预测质量 = **CONDITIONAL**（有条件通过）
- phase: P1_Quality_Audit_Closure
- p1_prediction_quality_verdict: CONDITIONAL（保持）
- Paper=NO，Live=NO；Forward 未改
- 只读收尾：未重训、未重预测、未覆盖历史产物、未搜参、未回测、未进 P2/P3

## 已确认 PASS 项

- IC/ICIR 重算 PASS（ddof=1×√252，5×3 全匹配）
- V2_2026 成熟度截断 PASS（pred_days=223，ic_days=202）

## CONDITIONAL 项（P1A DE）

- 冻结 pred/指标为 SSOT；修复 pkl 非 bit 同源（corr≈0.982）
- pred sha256=`f6817969339e6522e4766bc54609b9a736422bccdf2540300f43bb6a18e9d15e`
- repaired de_model sha256=`4fdd30e9a3850993ba9c03ca3ac62c062a3dcc5d75820725372fee94d5f73076`
- 禁止用修复模型重生成预测替换；禁止为一致而重训

## 供最终判断的充实事实

### 预测分布
- 全模型 collapse_days=0；Ridge unique≈1；LGB 多窗 unique 极低（浅轮/离散）但仍无塌缩；DE unique 高

### Ridge 月度（差月保留）
- 2022：仅 8 月微负
- 2023：2/3/10 月弱；年 IC 仍正
- 2024：8–10 月深负，3/5/6 月强；年 IC≈0.078
- 2025：6–8 月连续弱；年 IC≈0.018（最弱年，不改参）
- 2026：10 月弱；成熟子集 n_days=202

### 横截面 / 行业
- 行业数据：**可得**（SW L1 PIT）；未静默填补
- Ridge Top−Bottom spread：2022/2024/2026≈+0.027~+0.030；2025≈0
- Ridge |pred| Top10 份额≈0.11–0.13；行业 HHI≈0.06–0.08
- 行业内 IC 均值多数窗为正但年际波动大

### 模型角色
- Ridge=第一优先研究候选；LGB 保留不淘汰；DE 增量未证明；三模型结果全部保留

## 完整收尾包

- 文件名：`V2_P1_Quality_Audit_Closure_Pack.md`（含完整分布表、Ridge 全月度表、行业分组与哈希）

## 冻结提醒

- 不因弱年改参；不进 P2 除非另裁决；Historical OOS ≠ 全新 OOS

