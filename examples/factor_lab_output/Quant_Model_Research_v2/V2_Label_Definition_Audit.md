# V2 Label Definition Audit

> 包：Quant_Model_Research_v2 ｜ Phase=P0 ｜ 2026-12-08T21:25:23 ｜ Paper=NO ｜ Live=NO ｜ 不训练

## 冻结定义（原样）

| 标签 | 定义 | 入场 | 退出 |
|---|---|---|---|
| H5 | Open[t+6]/Open[t+1]-1 | T+1 Open | T+6 Open |
| H10 | Open[t+11]/Open[t+1]-1 | T+1 Open | T+11 Open |
| H20 | Open[t+21]/Open[t+1]-1 | T+1 Open | T+21 Open |

- 价格字段：个股**复权 Open**（Qlib `$open`）
- **暂时不把 H00300 Close 混入标签**
- 信号：T Close；进场假设：T+1 Open
- Universe：CSI300 PIT
- 特征基准：Alpha158（本轮仅可用性审计）
- 无 Winsorize；不删极端值；不填补未来数据

## Qlib 表达式

```
H5:  Ref($open, -6)/Ref($open, -1) - 1
H10: Ref($open, -11)/Ref($open, -1) - 1
H20: Ref($open, -21)/Ref($open, -1) - 1
```

## 收益语义（有证据）

- `$open` 为归一化复权价；`factor=复权价/原始价`；`raw=adj/factor`
- 复权序列使除权除息后价格连续 → **价格复权收益**近似反映送转/拆股及部分分红调整
- **明确：价格复权收益 ≠ 完整现金分红再投资总收益**（除非有独立全收益证据；本轮无）
- COST_V1_CA = **BLOCKED**；不得伪造分红/送转/拆股日历

## 截面统计事实

若每日对截面内所有股票减去同一基准收益，则截面排序与相对排序不变，日截面 RankIC/IC（对排序敏感）不变；排序研究可先独立于基准。

## 对账

- 抽样样本数：120；最大绝对误差：5.93516e-08；NaN 不一致：0
- 判定阈值：max_abs_err < 1e-6 且每标签有限对账 ≥20
- gate：PASS

## 数据覆盖

- 请求：2017-01-01 ~ 2026-12-31
- 实际：2017-01-03 ~ 2026-12-04（2409 个交易日）
- 2017～2026 = 历史开发数据；**不宣称全新 OOS**；预留 2027 前瞻确认
