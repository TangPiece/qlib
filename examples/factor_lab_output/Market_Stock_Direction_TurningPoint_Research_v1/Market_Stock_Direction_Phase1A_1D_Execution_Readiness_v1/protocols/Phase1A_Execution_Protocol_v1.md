# Phase 1A Execution Protocol v1

状态：详细协议已冻结；执行未授权。

## 任务

对每个 `H ∈ {1,5,10,21,42,63}` 独立预测 CSI300 的 `P(UP), P(DOWN), P(FLAT)`。  
主期限：`H=21`。其余期限必须报告，但不得用单一非主期限宣布成功。

标签：Phase 0 正式市场方向标签。

## 概率映射（只允许用 Train 拟合）

三类：`K=3`。一律加性平滑：

```text
p_c = (n_c + 1) / (n + K)
```

禁止零概率。验证期与 OOS 不得重估映射。

- B0：Train 全样本类别频率
- B1：按 `Trend_21 = Close_t/Close_{t-21}-1` 的符号分组  
  - `UP_MOM`：Trend_21 > 0  
  - `DOWN_MOM`：Trend_21 < 0  
  - `FLAT_MOM`：Trend_21 = 0 或不可计算 → 回退 B0  
  组内样本 `< 30` 时回退 B0
- B2：按冻结 MA 状态分组  
  - Bull：`Close > MA200 AND MA50 > MA200`  
  - Bear：`Close < MA200 AND MA50 < MA200`  
  - Sideways：其余  
  MA 预热不足回退 B0；禁止搜索窗口。组内样本 `< 30` 时回退 B0

预测时只用 T Close 及以前信息。

## 评价

主指标：Log Loss、Brier Score、Calibration Error（ECE，10 个等宽概率箱，按预测最大类概率）  
辅助：Accuracy、Balanced Accuracy、Macro F1、MCC、ROC-AUC、PR-AUC

必须报告 Train / Validation / OOS 的总体与分年度结果。OOS 只作历史证据。
