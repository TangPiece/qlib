# Qlib_Model_Trading_Qualification_v1

**生成时间**：2026-12-04T00:39:04

**Verdict**：`QUALIFIED_FOR_NEXT_REVIEW`

> 主 Gate 全 PASS 且 2026 审计完成；不授权 Paper/Live

Paper=NO，Live=NO。原 Qlib PortAna（日频 TopkDropout + close）**不是**本包交易资格。

## 1. Frozen 对象与协议差异

- 实验：`ALSTM_alpha158_20w_10n1_20261123` / run `52cd221f9890451fb8ab427fefac64a6`
- pred 截止：`2026-11-11`（live 扩展不进 Gate）
- 原 PortAna：TopkDropout(topk=10,n_drop=1)、deal_price=close、account=200k、日频
- 本包 Gate：Top10 EW、21D、T+1 Open、COST_V1、lot=100、100k+200k

## 2. Provenance / Integrity

```json
{
  "package": "Qlib_Model_Trading_Qualification_v1",
  "experiment": "ALSTM_alpha158_20w_10n1_20261123",
  "exp_id": "375100760174924813",
  "run_id": "52cd221f9890451fb8ab427fefac64a6",
  "yaml": "/Users/900game/Desktop/ai/qlib/examples/benchmarks/ALSTM/workflow_config_alstm_Alpha158_20w_10n1.yaml",
  "pred_path": "/Users/900game/Desktop/ai/qlib/mlruns/375100760174924813/52cd221f9890451fb8ab427fefac64a6/artifacts/pred.pkl",
  "pred_cutoff": "2026-11-11",
  "gate_end": "2026-11-11",
  "data_end_calendar": "2026-12-02",
  "is": [
    "2017-01-03",
    "2022-12-30"
  ],
  "oos": [
    "2023-01-03",
    "2026-11-11"
  ],
  "protocol": "COST_V1",
  "capitals": [
    100000.0,
    200000.0
  ],
  "pred_meta": {
    "pred_path": "/Users/900game/Desktop/ai/qlib/mlruns/375100760174924813/52cd221f9890451fb8ab427fefac64a6/artifacts/pred.pkl",
    "raw_n_rows": 721992,
    "frozen_n_rows": 717492,
    "raw_date_min": "2017-01-03",
    "raw_date_max": "2026-12-02",
    "frozen_date_min": "2017-01-03",
    "frozen_date_max": "2026-11-11",
    "cutoff": "2026-11-11",
    "n_truncated_live_rows": 4500
  },
  "n_instruments_aligned": 607,
  "paper": false,
  "live": false
}
```

- integrity_gate=`PASS`
- forward_untouched=`True`
- d_feat/features/label OK=`True` / `True` / `True`

## 3. Prediction Quality

| Slice | Horizon | IC | RankIC | ICIR | n |
|---|---:|---:|---:|---:|---:|
| IS | 1 | 0.0364 | 0.0454 | 0.2907 | 1459 |
| OOS | 1 | 0.0192 | 0.0330 | 0.1240 | 933 |
| OOS_ex_2026 | 1 | 0.0172 | 0.0316 | 0.1129 | 727 |
| Y2026 | 1 | 0.0263 | 0.0381 | 0.1608 | 206 |
| IS | 1 | 0.0504 | 0.0642 | 0.3957 | 1459 |
| OOS | 1 | 0.0319 | 0.0495 | 0.2031 | 933 |
| OOS_ex_2026 | 1 | 0.0332 | 0.0514 | 0.2165 | 727 |
| Y2026 | 1 | 0.0272 | 0.0426 | 0.1607 | 206 |
| IS | 21 | 0.0549 | 0.0649 | 0.4261 | 1459 |
| OOS | 21 | 0.0389 | 0.0563 | 0.2486 | 927 |
| OOS_ex_2026 | 21 | 0.0318 | 0.0423 | 0.2091 | 727 |
| Y2026 | 21 | 0.0647 | 0.1069 | 0.3823 | 200 |

- persistence_gate=`PASS`
- ic_oos=`0.0192` rank_ic_oos=`0.0330`

## 4. Portfolio Conversion

- IS events=`70` OOS events=`44`
- Snapshot：`signals/alstm_targets_{is,oos}.jsonl`

## 5. Execution（协议账本）

| Capital | Window | ExcessAnn | ExcessSharpe | AnnRet | Sharpe | n_days | n_rebal |
|---:|---|---:|---:|---:|---:|---:|---:|
| 100000 | IS | -0.0557 | -0.2453 | -0.0114 | -0.0437 | 1459 | 70 |
| 100000 | OOS | 0.0462 | 0.3581 | 0.0769 | 0.5216 | 933 | 44 |
| 100000 | OOS_ex_2026 | 0.0005 | 0.0043 | 0.0800 | 0.5380 | 727 | 35 |
| 100000 | Y2026 | 0.2246 | 1.3328 | 0.0661 | 0.4610 | 206 | 9 |
| 200000 | IS | -0.0266 | -0.1021 | 0.0190 | 0.0616 | 1459 | 70 |
| 200000 | OOS | 0.0285 | 0.2240 | 0.0587 | 0.3487 | 933 | 44 |
| 200000 | OOS_ex_2026 | -0.0189 | -0.1623 | 0.0590 | 0.3533 | 727 | 35 |
| 200000 | Y2026 | 0.2149 | 1.3089 | 0.0577 | 0.3326 | 206 | 9 |

- trading_gate=`PASS` capital_gate=`PASS`
- OOS excess 100k/200k=`0.0462` / `0.0285`
- OOS_ex_2026 excess_ann=`-0.0189`

## 6. Attribution / 2026

```json
{
  "n_signal_dates_2026": 9,
  "n_unique_names": 78,
  "top5_stock_cum_share": 0.13333333333333333,
  "top3_industry_slot_share": 0.37777777777777777,
  "n_days_2026_ledger": 206,
  "excess_ann_2026": 0.21491425024318778,
  "excess_total_2026": 0.1619994531566813
}
```

- y2026_audit=`COMPLETE`
- 2026 部分年化不可外推为全年；禁止为抬 2026 改模型。

## 7. 不可推导

- 不可实盘 / 不开 Paper/Live
- 不可把原 close PortAna 当作 trading_gate
- 不可因 2026 突出而搜参或重训
- incremental_gate=OUT_OF_SCOPE（未做相对 EP 增量）

## 8. gate.json

```json
{
  "package": "Qlib_Model_Trading_Qualification_v1",
  "experiment": "ALSTM_alpha158_20w_10n1_20261123",
  "run_id": "52cd221f9890451fb8ab427fefac64a6",
  "generated_at": "2026-12-04T00:39:04",
  "verdict": "QUALIFIED_FOR_NEXT_REVIEW",
  "reason": "主 Gate 全 PASS 且 2026 审计完成；不授权 Paper/Live",
  "integrity_gate": "PASS",
  "pit_gate": "PASS",
  "persistence_gate": "PASS",
  "trading_gate": "PASS",
  "capital_gate": "PASS",
  "y2026_audit": "COMPLETE",
  "incremental_gate": "OUT_OF_SCOPE",
  "execution_note": "CONDITIONAL_UNVERIFIED",
  "execution_note_detail": "开盘集合竞价容量/真实冲击不可严格验证（与 EP Trading Gate 同类）",
  "paper": false,
  "live": false,
  "paper_authorized": false,
  "live_authorized": false,
  "forward_untouched": true,
  "no_retrain": true,
  "no_param_search": true,
  "protocol": "COST_V1",
  "oos_net_excess_ann_100k": 0.0461749937742868,
  "oos_net_excess_ann_200k": 0.028489316414130217,
  "oos_sharpe_100k": 0.3580706451634695,
  "oos_sharpe_200k": 0.22404677937796075,
  "oos_ex_2026_net_excess_ann": -0.01894932851758535,
  "ic_oos": 0.019200837202869848,
  "rank_ic_oos": 0.033035720916848865,
  "artifacts_written": true
}
```
