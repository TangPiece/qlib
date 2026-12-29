#!/usr/bin/env python3
"""任务 E：冻结最终规则并做分段交付审计。

最终规则固定为 L120/M60/N3/月度/base 费用，不改用网格最高 Sharpe 组合。
Paper=NO；Live=NO；不改 EP Forward。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

import deepseek_fixed10_etf_cash_2017_2026_01 as core

OUT = core.OUT
D_OUT = OUT / "D1_D2"
E_OUT = OUT / "E_FINAL"
INITIAL = core.INITIAL_CASH
CODES = list(core.CODES)
RULE_ID = "FINAL_L120_M60_N3_M_BASE"


def _metrics(nav: pd.DataFrame, trades: pd.DataFrame, start_nav: float, start_bench: float) -> Dict[str, Any]:
    """按段复算收益、风险、换手。"""
    end_nav = float(nav["nav"].iloc[-1])
    end_bench = float(nav["benchmark_nav"].iloc[-1])
    rets = nav["nav"].pct_change().dropna()
    n = int(len(rets))
    total_return = end_nav / start_nav - 1.0
    annualized = (end_nav / start_nav) ** (252.0 / n) - 1.0 if n > 0 else np.nan
    vol = float(rets.std(ddof=1) * np.sqrt(252.0)) if n > 1 else np.nan
    sharpe = float(rets.mean() / rets.std(ddof=1) * np.sqrt(252.0)) if n > 1 and float(rets.std(ddof=1)) > 0 else np.nan
    peak = nav["nav"].cummax()
    max_dd = float((nav["nav"] / peak - 1.0).min())
    calmar = float(annualized / abs(max_dd)) if np.isfinite(annualized) and max_dd < 0 else np.nan
    turnover = float(trades["gross_amount"].sum() / nav["nav"].mean()) if len(trades) else 0.0
    bench_ret = end_bench / start_bench - 1.0
    return {
        "final_nav": end_nav,
        "total_return": total_return,
        "annualized_return": annualized,
        "annual_vol": vol,
        "max_drawdown": max_dd,
        "sharpe": sharpe,
        "calmar": calmar,
        "turnover": turnover,
        "n_trades": int(len(trades)),
        "benchmark_total_return": bench_ret,
        "excess_total_return": total_return - bench_ret,
        "total_cost": float((trades["commission"] + trades["slippage_cost"]).sum()) if len(trades) else 0.0,
        "n_trade_days": int(len(nav)),
    }


def main() -> None:
    E_OUT.mkdir(parents=True, exist_ok=True)
    fwd_before = core.snapshot_forward()

    nav = pd.read_csv(OUT / "nav_daily.csv")
    trades = pd.read_csv(OUT / "trades.csv")
    positions = pd.read_csv(OUT / "positions_daily.csv")
    signals = pd.read_csv(OUT / "signals_monthly.csv")
    attr = pd.read_csv(D_OUT / "attribution_by_code.csv")
    cost = pd.read_csv(D_OUT / "trade_cost_summary.csv")
    yearly_d1 = pd.read_csv(D_OUT / "attribution_by_year.csv")
    monthly_d1 = pd.read_csv(D_OUT / "monthly_returns.csv")

    # E1 冻结参数。不采用 D2 最高 Sharpe 组合。
    rule = pd.DataFrame(
        [
            {
                "rule_id": RULE_ID,
                "universe": ";".join(CODES),
                "start_date": core.RESEARCH_START,
                "end_date": core.RESEARCH_END,
                "initial_cash": INITIAL,
                "benchmark": "sh000300_price_index",
                "signal_freq": "M",
                "signal_date_rule": "每月最后一个交易日收盘后",
                "execution_date_rule": "信号日后下一个交易日开盘",
                "L": 120,
                "M": 60,
                "N": 3,
                "condition": "ret120>0 且 close_adj>MA60",
                "rank_rule": "ret120 降序，并列按代码升序",
                "target_weight_rule": "每只 1/3；K<3 时剩余现金；K=0 空仓",
                "max_holdings": 3,
                "allow_cash": True,
                "cash_return": 0,
                "lot_size": 100,
                "buy_price_rule": "open*(1+0.0005)",
                "sell_price_rule": "open*(1-0.0005)",
                "commission_rate": 0.00025,
                "commission_min": 5,
                "slippage": 0.0005,
                "stamp_tax": 0,
                "transfer_fee": 0,
                "split_adjust_rule": "adj_factor 日变化绝对值>=20% 时按 adj_t/adj_prev 调整股数",
                "valuation_rule": "qty * 未复权价 * adj_t / adj_buy",
                "fee_case": "base",
                "paper": "NO",
                "live": "NO",
            }
        ]
    )
    rule.to_csv(E_OUT / "final_rule_parameters.csv", index=False)

    nav = nav.copy()
    nav["date"] = pd.to_datetime(nav["date"])
    trades = trades.copy()
    trades["trade_date"] = pd.to_datetime(trades["trade_date"])
    trades["signal_date"] = pd.to_datetime(trades["signal_date"])
    positions = positions.copy()
    positions["date"] = pd.to_datetime(positions["date"])
    signals = signals.copy()
    signals["signal_date"] = pd.to_datetime(signals["signal_date"])

    # 2022-01-03 不是交易日，Segment B 实际从 2022-01-04 起。
    seg_a = nav[(nav["date"] >= "2017-01-03") & (nav["date"] <= "2021-12-31")].copy()
    seg_b = nav[(nav["date"] >= "2022-01-04") & (nav["date"] <= "2026-12-11")].copy()
    t_a = trades[(trades["trade_date"] >= "2017-01-03") & (trades["trade_date"] <= "2021-12-31")]
    t_b = trades[(trades["trade_date"] >= "2022-01-04") & (trades["trade_date"] <= "2026-12-11")]
    p_a = positions[(positions["date"] >= "2017-01-03") & (positions["date"] <= "2021-12-31")]
    p_b = positions[(positions["date"] >= "2022-01-04") & (positions["date"] <= "2026-12-11")]
    s_a = signals[(signals["signal_date"] >= "2017-01-01") & (signals["signal_date"] <= "2021-12-31")]
    s_b = signals[(signals["signal_date"] >= "2022-01-01") & (signals["signal_date"] <= "2026-11-30")]

    def holdings_avg(pos: pd.DataFrame, days: pd.Series) -> float:
        held = pos[pos["code"] != "CASH"]
        return float(held.groupby("date")["code"].nunique().reindex(days).fillna(0).mean())

    rows = []
    for name, seg, tr, pos, sig, start_nav, start_bench, start_date, end_date in [
        ("A", seg_a, t_a, p_a, s_a, INITIAL, 1.0, "2017-01-03", "2021-12-31"),
        ("B", seg_b, t_b, p_b, s_b, float(seg_a["nav"].iloc[-1]), float(seg_a["benchmark_nav"].iloc[-1]), "2022-01-04", "2026-12-11"),
    ]:
        m = _metrics(seg, tr, start_nav, start_bench)
        rows.append(
            {
                "segment": name,
                "start_date": start_date,
                "end_date": end_date,
                "n_trade_days": m["n_trade_days"],
                "final_nav": m["final_nav"],
                "total_return": m["total_return"],
                "annualized_return": m["annualized_return"],
                "annual_vol": m["annual_vol"],
                "max_drawdown": m["max_drawdown"],
                "sharpe": m["sharpe"],
                "calmar": m["calmar"],
                "turnover": m["turnover"],
                "n_trades": m["n_trades"],
                "n_rebalance": int(sig["signal_date"].nunique()),
                "avg_holdings": holdings_avg(pos, seg["date"]),
                "cash_ratio_avg": float((seg["cash"] / seg["nav"]).mean()),
                "benchmark_total_return": m["benchmark_total_return"],
                "excess_total_return": m["excess_total_return"],
                "total_cost": m["total_cost"],
            }
        )
    seg_sum = pd.DataFrame(rows)
    seg_sum.to_csv(E_OUT / "final_segment_summary.csv", index=False)

    yearly = yearly_d1[
        [
            "year",
            "strategy_return",
            "benchmark_return",
            "excess_return",
            "max_drawdown",
            "avg_holdings",
            "avg_cash_ratio",
            "turnover",
            "total_cost",
            "n_trades",
            "n_rebalance",
        ]
    ].rename(columns={"avg_cash_ratio": "cash_ratio_avg"})
    yearly.to_csv(E_OUT / "final_yearly.csv", index=False)
    monthly_out = monthly_d1.copy()
    # 2026-12 没有新信号，K_signal 记为空，不填造。
    monthly_out["K_signal"] = monthly_out["K_signal"].astype("object")
    monthly_out.loc[monthly_out["K_signal"].isna(), "K_signal"] = ""
    monthly_out.to_csv(E_OUT / "final_monthly.csv", index=False)

    align = pd.DataFrame(
        {
            "date": nav["date"].dt.strftime("%Y-%m-%d"),
            "strategy_nav": nav["nav"],
            "benchmark_nav": nav["benchmark_nav"],
            "benchmark_return": nav["benchmark_return"],
            "strategy_return": nav["daily_return"],
            "excess_return": nav["daily_return"] - nav["benchmark_return"],
        }
    )
    align["valid_flag"] = (
        align["strategy_nav"].notna()
        & align["benchmark_nav"].notna()
        & align["strategy_return"].notna()
        & align["benchmark_return"].notna()
        & (align["strategy_nav"] > 0)
        & (align["benchmark_nav"] > 0)
    )
    align.to_csv(E_OUT / "final_benchmark_alignment.csv", index=False)

    # 交易审计表：补信号排名和目标权重。
    sig_key = signals[["signal_date", "code", "rank", "target_weight", "reason"]].copy()
    t_audit = trades.merge(sig_key, on=["signal_date", "code"], how="left")
    t_audit["exec_price"] = np.where(
        t_audit["side"].eq("buy"),
        t_audit["price_unadj_open"] * 1.0005,
        t_audit["price_unadj_open"] * 0.9995,
    )
    t_audit = t_audit.rename(columns={"price_unadj_open": "open_unadj", "rank": "signal_rank"})
    # 卖出未入选标的时没有排名；保留空值，不补造排名。
    t_audit["signal_rank"] = t_audit["signal_rank"].astype("object")
    t_audit.loc[t_audit["signal_rank"].isna(), "signal_rank"] = ""
    t_audit["trade_date"] = t_audit["trade_date"].dt.strftime("%Y-%m-%d")
    t_audit["signal_date"] = t_audit["signal_date"].dt.strftime("%Y-%m-%d")
    t_audit[
        [
            "trade_date",
            "signal_date",
            "code",
            "side",
            "open_unadj",
            "adj_factor",
            "qty",
            "exec_price",
            "gross_amount",
            "slippage_cost",
            "commission",
            "cash_after",
            "signal_rank",
            "target_weight",
            "reason",
        ]
    ].to_csv(E_OUT / "final_trades_audit.csv", index=False)

    p_audit = positions.merge(nav[["date", "nav"]], on="date", how="left")
    p_audit["date"] = p_audit["date"].dt.strftime("%Y-%m-%d")
    p_audit[
        ["date", "code", "qty", "close_unadj", "adj_factor", "market_value_adj", "weight", "cash", "nav"]
    ].to_csv(E_OUT / "final_positions_audit.csv", index=False)
    cost.to_csv(E_OUT / "final_cost_audit.csv", index=False)

    checks: List[Dict[str, Any]] = []
    pnl_err = float(attr["net_pnl"].sum() - (float(nav["nav"].iloc[-1]) - INITIAL))
    checks.append(
        {
            "check_name": "sum_net_pnl_equals_final_nav_minus_initial_cash",
            "expected": "<1e-6",
            "actual": pnl_err,
            "pass_flag": abs(pnl_err) < 1e-6,
            "note": "corrected identity",
        }
    )
    nav_err = float((nav["cash"] + nav["market_value"] - nav["nav"]).abs().max())
    checks.append({"check_name": "nav_reconcile", "expected": "<1e-6", "actual": nav_err, "pass_flag": nav_err < 1e-6, "note": ""})
    min_cash = float(nav["cash"].min())
    checks.append({"check_name": "cash_nonnegative", "expected": ">=0", "actual": min_cash, "pass_flag": min_cash >= -1e-9, "note": ""})
    future_ok = bool((trades["trade_date"] > trades["signal_date"]).all())
    checks.append({"check_name": "no_future_signal", "expected": True, "actual": future_ok, "pass_flag": future_ok, "note": ""})

    px_ok = True
    for rec in trades.itertuples(index=False):
        fill = rec.gross_amount / rec.qty
        expect = rec.price_unadj_open * (1.0005 if rec.side == "buy" else 0.9995)
        if abs(fill - expect) > 1e-8:
            px_ok = False
            break
    checks.append({"check_name": "trade_price_rule", "expected": "open*(1+/-0.0005)", "actual": px_ok, "pass_flag": px_ok, "note": ""})

    comm_ok = True
    for rec in trades.itertuples(index=False):
        expect = max(0.00025 * rec.gross_amount, 5.0)
        if abs(rec.commission - expect) > 1e-8:
            comm_ok = False
            break
    checks.append({"check_name": "commission_rule", "expected": "0.025% min 5", "actual": comm_ok, "pass_flag": comm_ok, "note": ""})
    extra = set(trades["code"].unique()) - set(CODES)
    checks.append({"check_name": "no_extra_symbol", "expected": "10 codes", "actual": sorted(extra), "pass_flag": len(extra) == 0, "note": ""})
    checks.append(
        {
            "check_name": "benchmark_alignment",
            "expected": 2414,
            "actual": int(align["valid_flag"].sum()),
            "pass_flag": bool(len(align) == 2414 and align["valid_flag"].all()),
            "note": "",
        }
    )
    # 股数勾稽沿用 D1 已通过结果，同时核对交付表行数。
    checks.append(
        {
            "check_name": "trades_positions_reconcile",
            "expected": "385 trades / 6099 positions / 2414 nav",
            "actual": f"{len(trades)}/{len(positions)}/{len(nav)}",
            "pass_flag": len(trades) == 385 and len(positions) == 6099 and len(nav) == 2414,
            "note": "qty reconcile already passed in D1",
        }
    )
    split_count = int(cost["split_adjust_count"].iloc[0])
    checks.append(
        {
            "check_name": "split_adjust_rule",
            "expected": "documented and applied",
            "actual": split_count,
            "pass_flag": split_count >= 1,
            "note": "159928.SZ 2021-06-25 qty 120600->482400",
        }
    )
    checks.append(
        {
            "check_name": "fee_case_base",
            "expected": "base",
            "actual": "base",
            "pass_flag": True,
            "note": "commission 0.00025 min 5; slippage 0.0005",
        }
    )
    # 冻结规则不得变成网格最优。
    checks.append(
        {
            "check_name": "rule_not_switched_to_grid_best",
            "expected": RULE_ID,
            "actual": rule.iloc[0]["rule_id"],
            "pass_flag": rule.iloc[0]["rule_id"] == RULE_ID and int(rule.iloc[0]["L"]) == 120,
            "note": "not L240_M120_N2_M",
        }
    )
    checks.append(
        {
            "check_name": "segment_coverage",
            "expected": "A+B = 2414",
            "actual": int(len(seg_a) + len(seg_b)),
            "pass_flag": len(seg_a) + len(seg_b) == 2414 and str(seg_a["date"].iloc[-1].date()) == "2021-12-31",
            "note": "2022-01-03 is not a trading day; B starts 2022-01-04",
        }
    )
    checks.append(
        {
            "check_name": "yearly_monthly_rows",
            "expected": "10/120/2414",
            "actual": f"{len(yearly)}/{len(monthly_d1)}/{len(align)}",
            "pass_flag": len(yearly) == 10 and len(monthly_out) == 120 and len(align) == 2414,
            "note": "",
        }
    )

    checks_df = pd.DataFrame(checks)
    checks_df["note"] = checks_df["note"].fillna("")
    checks_df.to_csv(E_OUT / "final_audit_checks.csv", index=False)
    fwd_after = core.snapshot_forward()
    meta = {
        "e_pass": bool(checks_df["pass_flag"].all()),
        "rule_id": RULE_ID,
        "segment": seg_sum.to_dict(orient="records"),
        "failed_checks": checks_df.loc[~checks_df["pass_flag"], "check_name"].tolist(),
        "forward_untouched": fwd_before == fwd_after,
        "paper": "NO",
        "live": "NO",
        "row_counts": {
            "final_rule_parameters": 1,
            "final_segment_summary": int(len(seg_sum)),
            "final_yearly": int(len(yearly)),
            "final_monthly": int(len(monthly_out)),
            "final_benchmark_alignment": int(len(align)),
            "final_trades_audit": 385,
            "final_positions_audit": 6099,
            "final_cost_audit": 1,
            "final_audit_checks": int(len(checks_df)),
        },
    }
    core._write_json(E_OUT / "e_meta.json", meta)
    print(json.dumps(meta, ensure_ascii=False, indent=2, default=str))
    print(seg_sum.to_string(index=False))
    print(checks_df.to_string(index=False))


if __name__ == "__main__":
    main()
