# Phase 1C Market Turning Point Protocol v1

状态：协议冻结；执行未授权。

## 目标

预测潜在市场拐点事件，并评价提前量。

正式标签：TurningPoint_Label_v2

```text
Trend_t,21 = Close_t / Close_t-21 - 1
sigma_21,t = Std(logret[t-20:t], ddof=1) * sqrt(21)
B_t = 1.5 * sigma_21,t
```

必须保留：候选触发时间、确认时间、标签可用时间、是否最终确认、预测时点是否已能观察相关信息。

## 基线

- B0：历史拐点发生频率
- B1：单纯趋势衰减基线
- B2：趋势衰减 + 波动率基线

B1/B2 的具体衰减定义必须在 1C 执行前冻结，本包不计算。

## 泄漏禁令

不得把确认后的标签提前放到候选发生日或 T 日作为特征。  
事后确认标签不能直接当作实时可预测事件。

## 额外指标

Precision、Recall、PR-AUC、False Alarm Rate、平均/中位提前预警天数、漏报率、事件覆盖率。

不得仅靠 Accuracy 判断拐点质量。
