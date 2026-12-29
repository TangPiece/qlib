# Probability Metric Definitions v1

训练前冻结。禁止看到结果后改定义。本包不计算这些指标。

类别顺序固定：

- 市场：`UP, DOWN, FLAT`
- 个股绝对：`STOCK_UP, STOCK_DOWN, STOCK_FLAT`
- 个股相对：`RELATIVE_UP, RELATIVE_DOWN, RELATIVE_FLAT`

`K=3`。

## 概率保护

Laplace 平滑后，B0–B3 的类别概率满足：

```text
p_c = (n_c + 1) / (n + 3) >= 1 / (n + 3) > 0
```

评价前仍做统一数值保护，不改变排序：

```text
p_c <- max(p_c, 1e-15)
p_c <- p_c / sum_c p_c
```

禁止把保护后的非零 FLAT 概率解释为数据已经证明 FLAT 可预测。

市场 H=21 Train 保留样本：UP 570，DOWN 383，FLAT 0。  
平滑后 FLAT 概率来自加一先验，不是训练期观察到的 FLAT 频率。

## Log Loss

使用自然对数：

```text
LogLoss = - (1/N) * sum_i log(p_i, y_i)
```

越小越好。按样本等权；1D 主评价按股票-日等权。

## 多分类 Brier Score

```text
Brier = (1/N) * sum_i sum_c (p_i,c - 1[y_i = c])^2
```

取值范围 `[0, 2]`。越小越好。不使用二分类 Brier，也不先做 one-vs-rest 再平均后改定义。

## ECE

主 ECE 定义：对最大类概率做置信度校准。

- 分箱数：10
- 分箱方式：等宽，不是等频
- 箱边界：`[0.0, 0.1), [0.1, 0.2), ..., [0.9, 1.0]`
- 置信度：`conf_i = max_c p_i,c`
- 预测类：概率最大的类；并列时按上面固定类别顺序取最先者
- 准确率：预测类是否等于真实类

```text
ECE = sum_b (n_b / N) * |acc_b - conf_b|
```

空箱贡献为 0。  
逐类 ECE 只作诊断，不替代主 ECE，也不进入 G1。

1A 与 1D（D1、D2）使用同一主 ECE 定义。门槛均为 `ECE <= 0.10`。

## 评价样本

- 仅使用 Purging 后且标签非缺失的样本
- 缺失标签剔除并计数，禁止填补
- FLAT 类保留，不得删除
