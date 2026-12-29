# V2 P1 Label Construction Audit（H20_B）

> 仅规格冻结草案；本轮不构造全量训练矩阵、不训练

## 主标签

- 主训练标签：**H20_B**
- 诊断保留：**H20_A**
- 辅助持续性（不训练）：H5, H10

## 定义

- H20_A：Open[t+21]/Open[t+1]-1（个股复权 Open-to-Open）
- H20_B：H20_A − 当日 CSI300 PIT 截面上有限 H20_A 的股票截面均值
- 表达式参考：`Ref($open, -21)/Ref($open, -1) - 1（与 P0 frozen_label_v2 一致）`

## 规则

- 每日独立：只用当日 PIT 可用且标签成熟的股票及其有限标签
- 截面均值不得使用未来日期或其他日股票
- 只在标签成熟后构造训练样本；未成熟 → purge
- 无 Winsorize；不删有效极端收益
- 不混入 H00300 / 指数收益进标签
- 价格复权收益；不宣称完整总收益；COST_V1_CA=BLOCKED

## 函数签名

```python
def build_h20_b(h20_a: pd.DataFrame, pit_mask: pd.DataFrame, calendar: pd.DatetimeIndex, maturity_cutoff: pd.Timestamp) -> Tuple[pd.DataFrame, pd.DataFrame]:
    # h20_a/pit_mask: index=datetime, columns=instrument
    # 返回 (H20_B, H20_A_kept_for_diag)
```

## 伪代码

```text
kept_days = [d for d in h20_a.index if exit_date(d,H=20) <= maturity_cutoff]
A = h20_a.reindex(kept_days).where(pit_mask.reindex(kept_days).fillna(False))
n_stocks_t = A.notna().sum(axis=1)  # 当日有效股票数
mu_t = A.mean(axis=1, skipna=True)  # 仅有限值；n_stocks_t==0 → NaN
B = A.sub(mu_t, axis=0)
assert B.mean(axis=1).abs().max() < 1e-6  # 浮点容差（有限截面）
return B, A
```

## 边界

```json
{
  "n_stocks_t == 0": "该日无训练样本；B 全 NaN",
  "n_stocks_t == 1": "B=0（单点去均值）；保留，不删极值",
  "部分缺失": "均值只对有限值；缺失股票不进均值也不进训练（与 PIT∩成熟∩有限标签交集）",
  "停牌/无 Open": "标签 NaN → 不进截面均值、不进训练"
}
```

## Handler 提示

可在 Alpha158 label 配置中放 H20_A 表达式，再在自定义 Processor/样本构造层做 PIT 截面去均值；勿把未来截面统计写进表达式。

## 收益语义

- 价格复权收益；不宣称完整总收益
- COST_V1_CA = BLOCKED
