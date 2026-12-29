# COST_V1_CA Test Report

- cost_v1_ca_verdict: **BLOCKED**
- synthetic_all_pass: `True`
- real_sample: `BLOCKED`
- forward_untouched: `True`

## 合成用例结果

| 用例 | PASS | 关键数字 |
|---|---|---|
| cash_dividend_entitlement | True | `{'sold_after_record_cash_in': 500.0, 'bought_after_record_cash_in': 0.0, 'expected': {'A': 500.0, 'B': 0.0}}` |
| ex_div_continuity | True | `{'equity_pre_ex': 10000.0, 'equity_ex_without_ca': 9500.0, 'equity_ex_with_ca': 10000.0, 'phantom_loss_without_ca': 500.0, 'continuity_gap_with_ca': 0.0, 'cash_in': 500.0}` |
| bonus_share_adjust | True | `{'shares_after': 2000, 'equity_pre': 20000.0, 'equity_ex': 20000.0, 'ca_fees': 0.0, 'continuity_gap': 0.0}` |
| split_adjust | True | `{'shares_after': 1000, 'equity_pre': 20100.0, 'equity_ex': 20100.0, 'continuity_gap': 0.0}` |
| costs_not_duplicated | True | `{'ca_fees': 0.0, 'trade_cost_ca_ledger': 9.9, 'trade_cost_cost_v1_only': 9.9, 'ca_cash_in': 200.0}` |
| cash_equity_continuity | True | `{'cash_before': 1000.0, 'cash_after': 1200.0, 'cash_delta': 200.0, 'equity_before': 4000.0, 'equity_after': 4000.0, 'equity_gap': 0.0}` |
| separate_ledgers | True | `{'n_trade_rows': 1, 'n_ca_share_rows': 1, 'n_ca_cash_rows': 0}` |

## 除息日无 CA vs 有 CA

- equity_pre_ex: `10000.0`
- equity_ex_without_ca: `9500.0`（虚假亏损 `500.0`）
- equity_ex_with_ca: `10000.0`（连续性缺口 `0.0`）
- cash_in: `500.0`

## 真实抽样

- status: **BLOCKED**
- reason: cn_data/features 仅有 dividend_yield / factor 等代理字段，缺少登记日/除权日/每股派息/送转比例事件表；不得用 factor 或 dividend_yield 静默伪造 CA 日历

## 产物

- `gate.json`
- `artifacts/pit_ca_data_probe.json`
- `artifacts/test_results.json`
- `artifacts/synthetic_ledger_*.csv`
- `artifacts/ex_div_continuity_reconciliation.csv`
- `artifacts/forward_sha256_before.json` / `after.json`

## Gate checks 摘要

- **pit_ca_calendar_available**: FAIL
- **synthetic_cash_dividend_entitlement**: PASS
- **synthetic_ex_div_continuity**: PASS
- **synthetic_bonus_split_share_adjust**: PASS
- **costs_not_duplicated**: PASS
- **cash_equity_continuity**: PASS
- **separate_trade_and_ca_ledgers**: PASS
- **real_sample_ca**: BLOCKED
- **forward_untouched**: PASS
- **frozen_cost_v1_untouched_by_design**: PASS
- **paper_live_off**: PASS
