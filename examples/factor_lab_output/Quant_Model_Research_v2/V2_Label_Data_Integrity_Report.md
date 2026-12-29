# V2 Label Data Integrity Report

> 2026-12-08T21:25:23 ｜ Paper=NO ｜ Live=NO ｜ 不训练 ｜ Forward 未改=True

## Open 复权审计

```json
{
  "convention": "$open/$close=归一化复权价；$factor=复权价/原始价；raw=adj/factor；$adjclose=源后复权收盘",
  "n_samples": 500,
  "tick_grid_pass_rate": 1.0,
  "tick_grid_max_open_err": 0.00012474774033762514,
  "tick_grid_max_close_err": 1.688567717792466e-05,
  "adjclose_ratio_pass_rate": 1.0,
  "change_vs_raw_ret_pass_rate": 1.0,
  "member_days_open_finite": 715292,
  "member_days_open_finite_but_factor_bad": 0,
  "label_price_basis": "个股复权 Open；价格复权收益 ≠ 完整现金分红再投资总收益（除非证据支持）",
  "ca_status": "BLOCKED",
  "ca_note": "COST_V1_CA 仍 BLOCKED；不得伪造分红/送转/拆股日历",
  "pass": true
}
```

## 停牌 / 涨跌停 / 缺失 / 异常价

```json
{
  "n_member_samples": 722700,
  "missing_open": 7408,
  "missing_close": 7408,
  "missing_open_rate": 0.010250449702504497,
  "missing_close_rate": 0.010250449702504497,
  "suspended_approx_volume0": 7408,
  "suspended_rate": 0.010250449702504497,
  "limit_up_approx": 4461,
  "limit_down_approx": 2034,
  "limit_up_rate": 0.006172685761726858,
  "limit_down_rate": 0.0028144458281444584,
  "nonpositive_open": 0,
  "nonpositive_close": 0,
  "intraday_open_close_jump_gt_50pct": 0,
  "limit_threshold_used": 0.095,
  "method_notes": [
    "停牌：volume==0 且 close 有限（近似；无独立 paused 字段）",
    "涨跌停：|close/prev_close-1|>=0.095（近似；非交易所官方涨跌停标记）",
    "缺失价：PIT 成分日上 open/close 非有限",
    "不得用未来数据补历史缺失（本审计未做任何填补）"
  ],
  "pass": true
}
```

## PIT Universe

- 交易日：2409；历史成分股：607；成分日样本：722700
- 每日成分：300～300（均值 300.00）
- 入池事件：375；出池事件：375

## Alpha158 可用性（不训练）

- 特征数：158；未来 Ref 违规：0
- 按年覆盖：见 evaluation/alpha158_availability.json

## 隔离

- 不覆盖 LightGBM_Model_Research_v1：True
- ALSTM pred 只读存在：True
- EP Forward 指纹一致：True（文件数 90）
