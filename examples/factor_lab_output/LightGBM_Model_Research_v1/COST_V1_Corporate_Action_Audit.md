# COST_V1 Corporate Action Audit

- corporate_action_audit_gate: **CONDITIONAL**
- same_total_return_as_H00300: `False`

## 结论

COST_V1 正确处理佣金/印花税/整手，但不处理现金分红与股本公司行为；持仓总收益不含持有期现金分红 → 与 H00300 全收益不同口径；已文档化修正方案，待裁决；本阶段不改冻结账本代码/产物

## 检查项

- **cash_dividend_credited_to_cash**: present=`False` — portfolio_share_ledger 无分红入账逻辑；现金仅因买卖与费用变化
- **bonus_share_or_stock_dividend_adjusts_shares**: present=`False` — 持仓 shares 字典仅在买卖时增减，无送股/转增自动调整
- **split_consolidates_shares**: present=`False` — 无拆股/合股处理
- **mark_to_market_uses_raw_price**: present=`True` — mark_equity / rebalance 使用 raw_open；协议 raw=adj/factor
- **holding_period_total_return_includes_cash_dividend**: present=`False` — 两日间权益变化来自 raw 价格变动与调仓成本；除息日 raw 下跌但现金不增加 → 持有期总收益不含现金分红

## 修正方案（提案 only，未实施）

```json
{
  "id": "CA_FIX_V1_proposal_only",
  "do_not_apply_now": true,
  "summary": "在冻结 COST_V1 账本之上增加可选公司行为层（须独立裁决后改版，不得静默改 COST_V1 标签）",
  "steps": [
    "引入 PIT 公司行为日历（现金分红、送转、拆合股），来源与 H00300 官方口径可追溯",
    "除息日：持仓股数不变，cash += shares * cash_dividend_per_share（税前/税后税率需冻结）",
    "送转/拆股除权日：shares 按比例调整，使市值连续；与 raw 价格除权对齐",
    "日终盯市仍用 raw；总收益 = 价格盈亏 + 现金分红 − 费用",
    "新版本号（如 COST_V1_CA）与旧 COST_V1 产物并存；禁止覆盖已冻结实验账本",
    "P3 与 H00300 比较时启用含分红总收益账本，否则超额口径不一致"
  ],
  "until_then": "不得宣称交易收益与 H00300 全收益同口径；交易超额报告须标注「组合未计入现金分红」"
}
```

## 禁止

- 本阶段不得擅自修改已冻结 `portfolio_share_ledger.py` / COST_V1 产物
- 在启用含分红账本前，不得宣称交易收益与 H00300 同口径
