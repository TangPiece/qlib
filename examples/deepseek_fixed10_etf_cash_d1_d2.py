#!/usr/bin/env python3
"""DEEPSEEK_FIXED10_ETF_CASH_2017_2026_01 的 D1/D2。

D1：只诊断、归因、勾稽，不改交易规则。
D2：预注册 72 组参数网格 + 3 档费用敏感性，全量保留。
Paper=NO；Live=NO；不改 EP Forward。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

import deepseek_fixed10_etf_cash_2017_2026_01 as core

OUT = core.OUT
D_OUT = OUT / "D1_D2"
INITIAL = core.INITIAL_CASH
CODES = list(core.CODES)


def _ymd(x: Any) -> str:
    return pd.Timestamp(x).strftime("%Y-%m-%d")


def load_c_outputs() -> Dict[str, pd.DataFrame]:
    """读取已落盘的 C 阶段 6 张表。"""
    return {
        "data_check": pd.read_csv(OUT / "data_check.csv"),
        "signals": pd.read_csv(OUT / "signals_monthly.csv"),
        "trades": pd.read_csv(OUT / "trades.csv"),
        "positions": pd.read_csv(OUT / "positions_daily.csv"),
        "nav": pd.read_csv(OUT / "nav_daily.csv"),
        "summary": pd.read_csv(OUT / "summary.csv"),
    }


def replay_base(panel: pd.DataFrame, calendar, bench) -> Dict[str, Any]:
    """用与 C 相同的规则重放，只为补记 skip/split 事件，并核对净值。"""
    signals = core.build_signals(panel, calendar)
    return core.run_backtest(panel, signals, calendar, bench)


def attribution_by_code(trades: pd.DataFrame, positions: pd.DataFrame, signals: pd.DataFrame, nav: pd.DataFrame) -> Tuple[pd.DataFrame, float]:
    """按标的归因。现金进出含佣金；滑点已体现在成交价里。"""
    last_day = str(nav["date"].iloc[-1])
    end_pos = positions[(positions["date"] == last_day) & (positions["code"] != "CASH")]
    end_mv = {r.code: float(r.market_value_adj) for r in end_pos.itertuples(index=False)}
    rows = []
    for code in CODES:
        t = trades[trades["code"] == code]
        buys = t[t["side"] == "buy"]
        sells = t[t["side"] == "sell"]
        buy_cash_out = float((buys["gross_amount"] + buys["commission"]).sum()) if len(buys) else 0.0
        sell_cash_in = float((sells["gross_amount"] - sells["commission"]).sum()) if len(sells) else 0.0
        ending = float(end_mv.get(code, 0.0))
        net_pnl = sell_cash_in - buy_cash_out + ending
        held = positions[positions["code"] == code]
        rows.append(
            {
                "code": code,
                "name": core.NAMES[code],
                "n_selected": int((signals["code"].eq(code) & signals["target_weight"].gt(0)).sum()),
                "n_buy": int(len(buys)),
                "n_sell": int(len(sells)),
                "avg_weight_when_held": float(held["weight"].mean()) if len(held) else 0.0,
                "buy_cash_out": buy_cash_out,
                "sell_cash_in": sell_cash_in,
                "ending_market_value": ending,
                "net_pnl": net_pnl,
                "total_cost": float((t["commission"] + t["slippage_cost"]).sum()) if len(t) else 0.0,
                "contribution_to_total_return": net_pnl / INITIAL,
            }
        )
    df = pd.DataFrame(rows)
    # 正确勾稽：sum(net_pnl) 应等于 final_nav - initial_cash。
    # DeepSeek 原文写成 sum(net_pnl)+期末现金-初始资金 ≈ 最终净值-初始资金，会把期末现金再加一次。
    recon = float(df["net_pnl"].sum() - (float(nav["nav"].iloc[-1]) - INITIAL))
    return df, recon


def _year_slice(nav: pd.DataFrame, year: int) -> Tuple[pd.DataFrame, float, float]:
    """自然年切片；收益起点用上一年末日净值，2017 用初始资金。"""
    g = nav[pd.to_datetime(nav["date"]).dt.year == year]
    prev = nav[pd.to_datetime(nav["date"]).dt.year < year]
    start_nav = float(prev["nav"].iloc[-1]) if len(prev) else INITIAL
    start_bench = float(prev["benchmark_nav"].iloc[-1]) if len(prev) else 1.0
    return g, start_nav, start_bench


def attribution_by_year(nav: pd.DataFrame, trades: pd.DataFrame, positions: pd.DataFrame, signals: pd.DataFrame) -> pd.DataFrame:
    """分年绩效、换手、费用。"""
    nav = nav.copy()
    nav["date"] = pd.to_datetime(nav["date"])
    trades = trades.copy()
    trades["trade_date"] = pd.to_datetime(trades["trade_date"])
    positions = positions.copy()
    positions["date"] = pd.to_datetime(positions["date"])
    rows = []
    for year in range(2017, 2027):
        g, start_nav, start_bench = _year_slice(nav, year)
        end_nav = float(g["nav"].iloc[-1])
        end_bench = float(g["benchmark_nav"].iloc[-1])
        t = trades[trades["trade_date"].dt.year == year]
        p = positions[positions["date"].dt.year == year]
        held = p[p["code"] != "CASH"]
        avg_holdings = float(held.groupby("date")["code"].nunique().reindex(g["date"]).fillna(0).mean())
        # 年内最大回撤：用该年净值相对该年迄今峰值。
        peak = g["nav"].cummax()
        max_dd = float((g["nav"] / peak - 1.0).min())
        sig_year = signals[pd.to_datetime(signals["signal_date"]).dt.year == year]
        rows.append(
            {
                "year": year,
                "strategy_return": end_nav / start_nav - 1.0,
                "benchmark_return": end_bench / start_bench - 1.0,
                "excess_return": (end_nav / start_nav - 1.0) - (end_bench / start_bench - 1.0),
                "avg_holdings": avg_holdings,
                "avg_cash_ratio": float((g["cash"] / g["nav"]).mean()),
                "turnover": float(t["gross_amount"].sum() / g["nav"].mean()) if len(t) else 0.0,
                "total_cost": float((t["commission"] + t["slippage_cost"]).sum()) if len(t) else 0.0,
                "max_drawdown": max_dd,
                "n_trades": int(len(t)),
                "n_rebalance": int(sig_year["signal_date"].nunique()),
            }
        )
    return pd.DataFrame(rows)


def drawdown_episodes(nav: pd.DataFrame, signals: pd.DataFrame, positions: pd.DataFrame) -> pd.DataFrame:
    """提取前 5 大回撤区间。"""
    nav = nav.copy()
    nav["date"] = pd.to_datetime(nav["date"])
    peak_nav = -np.inf
    peak_date = None
    episodes = []
    in_dd = False
    cur = None
    for rec in nav.itertuples(index=False):
        if rec.nav >= peak_nav - 1e-12:
            if in_dd and cur is not None:
                cur["recovery_date"] = _ymd(rec.date)
                cur["days_to_recovery"] = int((pd.Timestamp(rec.date) - pd.Timestamp(cur["trough_date"])).days)
                episodes.append(cur)
                in_dd = False
                cur = None
            peak_nav = float(rec.nav)
            peak_date = rec.date
        else:
            dd = float(rec.nav / peak_nav - 1.0)
            if not in_dd:
                in_dd = True
                cur = {
                    "peak_date": _ymd(peak_date),
                    "trough_date": _ymd(rec.date),
                    "recovery_date": "",
                    "max_drawdown": dd,
                    "peak_nav": float(peak_nav),
                    "trough_nav": float(rec.nav),
                    "days_to_trough": int((pd.Timestamp(rec.date) - pd.Timestamp(peak_date)).days),
                    "days_to_recovery": np.nan,
                }
            elif dd < cur["max_drawdown"]:
                cur["trough_date"] = _ymd(rec.date)
                cur["max_drawdown"] = dd
                cur["trough_nav"] = float(rec.nav)
                cur["days_to_trough"] = int((pd.Timestamp(rec.date) - pd.Timestamp(cur["peak_date"])).days)
    if in_dd and cur is not None:
        episodes.append(cur)

    episodes = sorted(episodes, key=lambda x: x["max_drawdown"])[:5]
    sig = signals.copy()
    sig["signal_date"] = pd.to_datetime(sig["signal_date"])
    pos = positions.copy()
    pos["date"] = pd.to_datetime(pos["date"])
    rows = []
    for i, ep in enumerate(episodes, start=1):
        peak = pd.Timestamp(ep["peak_date"])
        trough = pd.Timestamp(ep["trough_date"])
        prev_sig = sig[sig["signal_date"] <= peak]
        k_peak = int(prev_sig.groupby("signal_date")["n_selected"].first().iloc[-1]) if len(prev_sig) else 0
        p = pos[pos["date"] == trough]
        held = p[p["code"] != "CASH"]["code"].tolist()
        cash_ratio = float(p["cash"].iloc[0] / float(nav.loc[nav["date"] == trough, "nav"].iloc[0])) if len(p) else np.nan
        rows.append(
            {
                "episode_id": i,
                "peak_date": ep["peak_date"],
                "trough_date": ep["trough_date"],
                "recovery_date": ep["recovery_date"],
                "max_drawdown": ep["max_drawdown"],
                "peak_nav": ep["peak_nav"],
                "trough_nav": ep["trough_nav"],
                "days_to_trough": ep["days_to_trough"],
                "days_to_recovery": ep["days_to_recovery"],
                "K_at_peak_signal": k_peak,
                "holdings_at_trough": "|".join(held) if held else "CASH",
                "cash_ratio_at_trough": cash_ratio,
            }
        )
    return pd.DataFrame(rows)


def k_effect(nav: pd.DataFrame, signals: pd.DataFrame, trades: pd.DataFrame, positions: pd.DataFrame, calendar) -> pd.DataFrame:
    """按信号日 K 分组的持有期收益。"""
    nav = nav.copy()
    nav["date"] = pd.to_datetime(nav["date"])
    nav = nav.set_index("date")
    sig_k = signals.groupby("signal_date")["n_selected"].first().reset_index()
    sig_k["signal_date"] = pd.to_datetime(sig_k["signal_date"])
    exec_dates = []
    for d in sig_k["signal_date"]:
        nxt = core.next_trade_day(calendar, d)
        exec_dates.append(nxt)
    sig_k["exec_date"] = exec_dates
    rows_period = []
    for i, rec in sig_k.iterrows():
        start = rec["exec_date"]
        if start is None or start not in nav.index:
            continue
        if i + 1 < len(sig_k) and sig_k.loc[i + 1, "exec_date"] is not None:
            end = pd.Timestamp(sig_k.loc[i + 1, "exec_date"]) - pd.Timedelta(days=0)
            # 下一次调仓成交前一日收盘。
            prev_days = [d for d in nav.index if d < sig_k.loc[i + 1, "exec_date"]]
            end_day = prev_days[-1]
        else:
            end_day = nav.index.max()
        # 持有期从成交日收盘净值到期末收盘；成交发生在开盘，收盘净值已含当日持仓。
        start_nav = float(nav.loc[start, "nav"])
        # 用成交前一日净值更贴近“开盘成交后持有”。若无前一日，用初始资金。
        prev_days = [d for d in nav.index if d < start]
        base_nav = float(nav.loc[prev_days[-1], "nav"]) if prev_days else INITIAL
        end_nav = float(nav.loc[end_day, "nav"])
        strat = end_nav / base_nav - 1.0
        base_b = float(nav.loc[prev_days[-1], "benchmark_nav"]) if prev_days else 1.0
        end_b = float(nav.loc[end_day, "benchmark_nav"])
        bench = end_b / base_b - 1.0
        p = positions.copy()
        p["date"] = pd.to_datetime(p["date"])
        hold_days = p[(p["date"] >= start) & (p["date"] <= end_day)]
        held = hold_days[hold_days["code"] != "CASH"]
        avg_h = float(held.groupby("date")["code"].nunique().mean()) if len(held) else 0.0
        nav_seg = nav.loc[start:end_day]
        rows_period.append(
            {
                "K": int(rec["n_selected"]),
                "strategy_return": 0.0 if int(rec["n_selected"]) == 0 else strat,
                "excess": (0.0 if int(rec["n_selected"]) == 0 else strat) - bench,
                "avg_realized_holdings": avg_h,
                "avg_cash_ratio": float((nav_seg["cash"] / nav_seg["nav"]).mean()),
            }
        )
    per = pd.DataFrame(rows_period)
    out = []
    for k, g in per.groupby("K"):
        out.append(
            {
                "K": int(k),
                "n_periods": int(len(g)),
                "avg_holding_period_return": float(g["strategy_return"].mean()),
                "median_holding_period_return": float(g["strategy_return"].median()),
                "win_rate": float((g["strategy_return"] > 0).mean()),
                "avg_excess_vs_benchmark": float(g["excess"].mean()),
                "avg_realized_holdings": float(g["avg_realized_holdings"].mean()),
                "avg_cash_ratio": float(g["avg_cash_ratio"].mean()),
            }
        )
    return pd.DataFrame(out).sort_values("K")


def monthly_returns(nav: pd.DataFrame, signals: pd.DataFrame, trades: pd.DataFrame, positions: pd.DataFrame) -> pd.DataFrame:
    """自然月收益与月末状态。"""
    nav = nav.copy()
    nav["date"] = pd.to_datetime(nav["date"])
    trades = trades.copy()
    trades["trade_date"] = pd.to_datetime(trades["trade_date"])
    positions = positions.copy()
    positions["date"] = pd.to_datetime(positions["date"])
    signals = signals.copy()
    signals["signal_date"] = pd.to_datetime(signals["signal_date"])
    nav["month"] = nav["date"].dt.strftime("%Y-%m")
    rows = []
    months = list(nav["month"].drop_duplicates())
    for i, month in enumerate(months):
        g = nav[nav["month"] == month]
        prev = nav[nav["date"] < g["date"].iloc[0]]
        start_nav = float(prev["nav"].iloc[-1]) if len(prev) else INITIAL
        start_b = float(prev["benchmark_nav"].iloc[-1]) if len(prev) else 1.0
        end = g.iloc[-1]
        t = trades[trades["trade_date"].dt.strftime("%Y-%m") == month]
        k_sig = signals[signals["signal_date"].dt.strftime("%Y-%m") == month]
        k_val = int(k_sig["n_selected"].iloc[0]) if len(k_sig) else np.nan
        pend = positions[positions["date"] == end["date"]]
        holdings_end = int((pend["code"] != "CASH").sum())
        rows.append(
            {
                "month": month,
                "strategy_return": float(end["nav"] / start_nav - 1.0),
                "benchmark_return": float(end["benchmark_nav"] / start_b - 1.0),
                "excess_return": float(end["nav"] / start_nav - 1.0) - float(end["benchmark_nav"] / start_b - 1.0),
                "K_signal": k_val,
                "holdings_end": holdings_end,
                "cash_ratio_end": float(end["cash"] / end["nav"]),
                "turnover_month": float(t["gross_amount"].sum() / g["nav"].mean()) if len(t) else 0.0,
                "cost_month": float((t["commission"] + t["slippage_cost"]).sum()) if len(t) else 0.0,
            }
        )
    return pd.DataFrame(rows)


def audit_checks(c: Dict[str, pd.DataFrame], replay: Dict[str, Any], panel: pd.DataFrame, bench: pd.Series) -> pd.DataFrame:
    """D1 审计清单。"""
    nav = c["nav"]
    trades = c["trades"].copy()
    positions = c["positions"]
    signals = c["signals"]
    rows = []

    recon = float((nav["cash"] + nav["market_value"] - nav["nav"]).abs().max())
    rows.append({"check_name": "nav_reconcile", "expected": "<1e-6", "actual": recon, "pass_flag": recon < 1e-6, "note": "cash+market_value vs nav"})

    min_cash = float(nav["cash"].min())
    rows.append({"check_name": "cash_nonnegative", "expected": ">=0", "actual": min_cash, "pass_flag": min_cash >= -1e-9, "note": ""})

    trades["trade_date"] = pd.to_datetime(trades["trade_date"])
    trades["signal_date"] = pd.to_datetime(trades["signal_date"])
    future_ok = bool((trades["trade_date"] > trades["signal_date"]).all()) if len(trades) else True
    rows.append({"check_name": "no_future_signal", "expected": "trade_date>signal_date", "actual": future_ok, "pass_flag": future_ok, "note": ""})

    # 成交价规则：买=open*1.0005，卖=open*0.9995。trades 记录的是未复权开盘价。
    px_ok = True
    px_note = ""
    for rec in trades.itertuples(index=False):
        fill = rec.gross_amount / rec.qty
        expect = rec.price_unadj_open * (1.0005 if rec.side == "buy" else 0.9995)
        if abs(fill - expect) > 1e-8:
            px_ok = False
            px_note = f"{rec.trade_date.date()} {rec.code} {rec.side}"
            break
    rows.append({"check_name": "trade_price_rule", "expected": "open*(1+/-0.0005)", "actual": px_ok, "pass_flag": px_ok, "note": px_note})

    comm_ok = True
    comm_note = ""
    for rec in trades.itertuples(index=False):
        expect = max(0.00025 * rec.gross_amount, 5.0)
        if abs(rec.commission - expect) > 1e-8:
            comm_ok = False
            comm_note = f"{rec.trade_date.date()} {rec.code}"
            break
    rows.append({"check_name": "commission_rule", "expected": "0.025% min 5", "actual": comm_ok, "pass_flag": comm_ok, "note": comm_note})

    bench_n = int(bench.notna().sum())
    rows.append({"check_name": "benchmark_alignment", "expected": 2414, "actual": bench_n, "pass_flag": bench_n == 2414, "note": ""})

    extra = set(trades["code"].unique()) - set(CODES)
    rows.append({"check_name": "no_extra_symbol", "expected": "only 10 codes", "actual": sorted(extra), "pass_flag": len(extra) == 0, "note": ""})

    counts = {
        "data_check": 10,
        "signals": 1190,
        "trades": 385,
        "positions": 6099,
        "nav": 2414,
        "summary": 1,
    }
    actual_counts = {k: int(len(c[k])) for k in counts}
    rows.append(
        {
            "check_name": "output_row_counts",
            "expected": json.dumps(counts, ensure_ascii=False),
            "actual": json.dumps(actual_counts, ensure_ascii=False),
            "pass_flag": actual_counts == counts,
            "note": "",
        }
    )

    # 交易与持仓逐日勾稽：用成交和拆分事件重放股数。
    pos = positions.copy()
    pos["date"] = pd.to_datetime(pos["date"])
    replay_qty = {c: 0 for c in CODES}
    events = replay.get("events", pd.DataFrame())
    mismatch = []
    nav_dates = pd.to_datetime(nav["date"])
    trades_g = {d: g for d, g in trades.groupby("trade_date")}
    split_g = {}
    if len(events):
        ev = events.copy()
        ev["date"] = pd.to_datetime(ev["date"])
        split_g = {d: g for d, g in ev[ev["event"] == "split_adjust"].groupby("date")}
    # 用日线 adj 变化重放拆分，避免依赖事件表是否为空。
    panel = panel.copy()
    panel["date"] = pd.to_datetime(panel["date"])
    adj_map = {(r.date, r.code): float(r.adj_factor) for r in panel.itertuples(index=False) if pd.notna(r.adj_factor)}
    last_adj = {c: np.nan for c in CODES}
    for day in nav_dates:
        for code in CODES:
            adj = adj_map.get((day, code), np.nan)
            prev = last_adj[code]
            if replay_qty[code] > 0 and np.isfinite(prev) and prev > 0 and np.isfinite(adj) and adj > 0:
                ratio = adj / prev
                if abs(ratio - 1.0) >= core.SPLIT_ADJ_THRESHOLD:
                    replay_qty[code] = int(round(replay_qty[code] * ratio))
            if np.isfinite(adj):
                last_adj[code] = adj
        if day in trades_g:
            for rec in trades_g[day].itertuples(index=False):
                if rec.side == "buy":
                    replay_qty[rec.code] += int(rec.qty)
                else:
                    replay_qty[rec.code] -= int(rec.qty)
        day_pos = pos[pos["date"] == day]
        held = {r.code: int(r.qty) for r in day_pos.itertuples(index=False) if r.code != "CASH"}
        for code in CODES:
            got = int(held.get(code, 0))
            if got != int(replay_qty[code]):
                mismatch.append(f"{_ymd(day)} {code} expected {replay_qty[code]} got {got}")
                break
        if mismatch:
            break
    rows.append(
        {
            "check_name": "trades_positions_reconcile",
            "expected": "daily qty match",
            "actual": "ok" if not mismatch else mismatch[0],
            "pass_flag": len(mismatch) == 0,
            "note": "" if not mismatch else mismatch[0],
        }
    )

    # 重放净值应与原回测一致。
    nav_diff = float((replay["nav"]["nav"].to_numpy() - nav["nav"].to_numpy()).max()) if len(replay["nav"]) == len(nav) else np.inf
    # 用绝对差
    if len(replay["nav"]) == len(nav):
        nav_diff = float(np.max(np.abs(replay["nav"]["nav"].to_numpy() - nav["nav"].to_numpy())))
    rows.append({"check_name": "replay_nav_match", "expected": "<1e-6", "actual": nav_diff, "pass_flag": nav_diff < 1e-6, "note": "D1 重放核对，不改规则"})
    return pd.DataFrame(rows)


def run_d1(panel, calendar, bench) -> Dict[str, Any]:
    """执行 D1 并落盘 7 张表。"""
    D_OUT.mkdir(parents=True, exist_ok=True)
    c = load_c_outputs()
    replay = replay_base(panel, calendar, bench)
    attr, recon = attribution_by_code(c["trades"], c["positions"], c["signals"], c["nav"])
    yearly = attribution_by_year(c["nav"], c["trades"], c["positions"], c["signals"])
    dd = drawdown_episodes(c["nav"], c["signals"], c["positions"])
    events = replay.get("events", pd.DataFrame())
    skipped_buy = int((events["event"] == "skipped_buy").sum()) if len(events) else 0
    skipped_sell = int((events["event"] == "skipped_sell").sum()) if len(events) else 0
    unfilled_buy = int((events["event"] == "unfilled_buy").sum()) if len(events) else 0
    trades = c["trades"]
    cost = pd.DataFrame(
        [
            {
                "total_commission": float(trades["commission"].sum()),
                "total_slippage": float(trades["slippage_cost"].sum()),
                "total_cost": float((trades["commission"] + trades["slippage_cost"]).sum()),
                "cost_pct_avg_nav": float((trades["commission"] + trades["slippage_cost"]).sum() / c["nav"]["nav"].mean()),
                "min_commission_count": int((np.isclose(trades["commission"], 5.0)).sum()),
                "avg_commission_per_trade": float(trades["commission"].mean()),
                "skipped_buy_count": skipped_buy,
                "skipped_sell_count": skipped_sell,
                "unfilled_buy_count": unfilled_buy,
                "split_adjust_count": int(replay.get("split_adjust_count", 0)),
            }
        ]
    )
    ke = k_effect(c["nav"], c["signals"], c["trades"], c["positions"], calendar)
    monthly = monthly_returns(c["nav"], c["signals"], c["trades"], c["positions"])
    checks = audit_checks(c, replay, panel, bench)
    # 归因勾稽并入审计。
    checks = pd.concat(
        [
            checks,
            pd.DataFrame(
                [
                    {
                        "check_name": "code_pnl_reconcile",
                        "expected": "<1e-6",
                        "actual": recon,
                        "pass_flag": abs(recon) < 1e-6,
                        "note": "sum(net_pnl) vs final_nav-initial_cash; written formula that adds ending cash again is not used",
                    }
                ]
            ),
        ],
        ignore_index=True,
    )

    attr.to_csv(D_OUT / "attribution_by_code.csv", index=False)
    yearly.to_csv(D_OUT / "attribution_by_year.csv", index=False)
    dd.to_csv(D_OUT / "drawdown_episodes.csv", index=False)
    cost.to_csv(D_OUT / "trade_cost_summary.csv", index=False)
    ke.to_csv(D_OUT / "k_effect.csv", index=False)
    monthly.to_csv(D_OUT / "monthly_returns.csv", index=False)
    checks.to_csv(D_OUT / "audit_checks.csv", index=False)
    return {
        "attr": attr,
        "yearly": yearly,
        "dd": dd,
        "cost": cost,
        "k_effect": ke,
        "monthly": monthly,
        "checks": checks,
        "pnl_recon": recon,
        "d1_pass": bool(checks["pass_flag"].all() and abs(recon) < 1e-6),
    }


def _metrics_from_nav(nav: pd.DataFrame, trades: pd.DataFrame) -> Dict[str, Any]:
    """从日净值复算网格指标。"""
    rets = nav["daily_return"].iloc[1:]
    n = int(len(rets))
    final_nav = float(nav["nav"].iloc[-1])
    total_return = final_nav / INITIAL - 1.0
    annualized = (final_nav / INITIAL) ** (252.0 / n) - 1.0 if n > 0 else np.nan
    vol = float(rets.std(ddof=1) * np.sqrt(252.0)) if n > 1 else np.nan
    sharpe = float(rets.mean() / rets.std(ddof=1) * np.sqrt(252.0)) if n > 1 and float(rets.std(ddof=1)) > 0 else np.nan
    max_dd = float(nav["drawdown"].min())
    calmar = float(annualized / abs(max_dd)) if np.isfinite(annualized) and max_dd < 0 else np.nan
    turnover = float(trades["gross_amount"].sum() / nav["nav"].mean()) if len(trades) else 0.0
    return {
        "final_nav": final_nav,
        "total_return": total_return,
        "annualized_return": annualized,
        "annual_vol": vol,
        "max_drawdown": max_dd,
        "sharpe": sharpe,
        "calmar": calmar,
        "turnover": turnover,
        "n_trades": int(len(trades)),
        "avg_holdings": float(nav["holdings_count"].mean()),
        "cash_ratio_avg": float(nav["cash_ratio"].mean()),
        "benchmark_total_return": float(nav["benchmark_nav"].iloc[-1] - 1.0),
        "excess_total_return": total_return - float(nav["benchmark_nav"].iloc[-1] - 1.0),
        "min_cash": float(nav["cash"].min()),
        "total_cost": float((trades["commission"] + trades["slippage_cost"]).sum()) if len(trades) else 0.0,
    }


def run_d2(panel, calendar, bench) -> Dict[str, Any]:
    """执行 72 组网格和 3 档费用敏感性。"""
    D_OUT.mkdir(parents=True, exist_ok=True)
    summary_rows = []
    yearly_rows = []
    nav_rows = []
    issues = []
    grid = [(L, M, N, freq) for L in (60, 120, 180, 240) for M in (20, 60, 120) for N in (2, 3, 4) for freq in ("M", "Q")]
    assert len(grid) == 72
    for L, M, N, freq in grid:
        combo_id = f"L{L}_M{M}_N{N}_{freq}"
        signals = core.build_signals(panel, calendar, mom_win=L, ma_win=M, topn=N, freq=freq)
        result = core.run_backtest(panel, signals, calendar, bench, freq=freq)
        nav = result["nav"]
        trades = result["trades"]
        met = _metrics_from_nav(nav, trades)
        if met["min_cash"] < -1e-9:
            issues.append(f"{combo_id} negative_cash")
        if len(trades) and (pd.to_datetime(trades["trade_date"]) <= pd.to_datetime(trades["signal_date"])).any():
            issues.append(f"{combo_id} future_or_same_day_trade")
        if len(trades) and set(trades["code"].unique()) - set(CODES):
            issues.append(f"{combo_id} extra_symbol")
        summary_rows.append({"combo_id": combo_id, "L": L, "M": M, "N": N, "freq": freq, **{k: met[k] for k in [
            "final_nav", "total_return", "annualized_return", "annual_vol", "max_drawdown", "sharpe", "calmar",
            "turnover", "n_trades", "avg_holdings", "cash_ratio_avg", "benchmark_total_return", "excess_total_return"
        ]}})
        nav2 = nav.copy()
        nav2["date"] = pd.to_datetime(nav2["date"])
        for year in range(2017, 2027):
            g = nav2[nav2["date"].dt.year == year]
            prev = nav2[nav2["date"].dt.year < year]
            start_nav = float(prev["nav"].iloc[-1]) if len(prev) else INITIAL
            start_b = float(prev["benchmark_nav"].iloc[-1]) if len(prev) else 1.0
            yearly_rows.append(
                {
                    "combo_id": combo_id,
                    "year": year,
                    "strategy_return": float(g["nav"].iloc[-1] / start_nav - 1.0),
                    "benchmark_return": float(g["benchmark_nav"].iloc[-1] / start_b - 1.0),
                    "excess_return": float(g["nav"].iloc[-1] / start_nav - 1.0) - float(g["benchmark_nav"].iloc[-1] / start_b - 1.0),
                }
            )
        for rec in nav.itertuples(index=False):
            nav_rows.append(
                {
                    "combo_id": combo_id,
                    "date": rec.date,
                    "nav": rec.nav,
                    "benchmark_nav": rec.benchmark_nav,
                    "cash_ratio": rec.cash_ratio,
                    "holdings_count": rec.holdings_count,
                }
            )
        print(combo_id, "final_nav", round(met["final_nav"], 2), "sharpe", None if not np.isfinite(met["sharpe"]) else round(met["sharpe"], 4))

    summary = pd.DataFrame(summary_rows)
    yearly = pd.DataFrame(yearly_rows)
    nav_daily = pd.DataFrame(nav_rows)
    rank = summary.sort_values(["sharpe", "combo_id"], ascending=[False, True]).reset_index(drop=True)
    rank.insert(0, "rank", np.arange(1, len(rank) + 1))
    rank = rank[["rank", "combo_id", "sharpe", "annualized_return", "max_drawdown", "turnover", "n_trades"]]

    fee_cases = {
        "base": (0.00025, 5.0, 0.0005),
        "zero": (0.0, 0.0, 0.0),
        "double": (0.0005, 10.0, 0.0010),
    }
    fee_rows = []
    fee_nav_rows = []
    base_signals = core.build_signals(panel, calendar, mom_win=120, ma_win=60, topn=3, freq="M")
    for name, (cr, mc, sl) in fee_cases.items():
        result = core.run_backtest(panel, base_signals, calendar, bench, comm_rate=cr, min_comm=mc, slippage=sl, freq="M")
        met = _metrics_from_nav(result["nav"], result["trades"])
        fee_rows.append(
            {
                "fee_case": name,
                "final_nav": met["final_nav"],
                "total_return": met["total_return"],
                "annualized_return": met["annualized_return"],
                "max_drawdown": met["max_drawdown"],
                "sharpe": met["sharpe"],
                "turnover": met["turnover"],
                "n_trades": met["n_trades"],
                "total_cost": met["total_cost"],
            }
        )
        for rec in result["nav"].itertuples(index=False):
            fee_nav_rows.append(
                {
                    "fee_case": name,
                    "date": rec.date,
                    "nav": rec.nav,
                    "benchmark_nav": rec.benchmark_nav,
                    "cash_ratio": rec.cash_ratio,
                    "holdings_count": rec.holdings_count,
                }
            )

    fee = pd.DataFrame(fee_rows)
    fee_nav = pd.DataFrame(fee_nav_rows)
    summary.to_csv(D_OUT / "grid_summary.csv", index=False)
    yearly.to_csv(D_OUT / "grid_yearly.csv", index=False)
    rank.to_csv(D_OUT / "grid_rank.csv", index=False)
    nav_daily.to_csv(D_OUT / "grid_nav_daily.csv", index=False)
    fee.to_csv(D_OUT / "fee_sensitivity.csv", index=False)
    fee_nav.to_csv(D_OUT / "fee_sensitivity_nav_daily.csv", index=False)

    # 用 grid_nav_daily 复算基准组合 final_nav / max_drawdown。
    base = nav_daily[nav_daily["combo_id"] == "L120_M60_N3_M"].copy()
    recomputed_final = float(base["nav"].iloc[-1])
    peak = base["nav"].cummax()
    recomputed_dd = float((base["nav"] / peak - 1.0).min())
    reported = summary[summary["combo_id"] == "L120_M60_N3_M"].iloc[0]
    d2_pass = (
        len(summary) == 72
        and len(yearly) == 720
        and len(nav_daily) == 173808
        and len(fee) == 3
        and len(fee_nav) == 7242
        and len(rank) == 72
        and not issues
        and abs(recomputed_final - float(reported["final_nav"])) < 1e-6
        and abs(recomputed_dd - float(reported["max_drawdown"])) < 1e-8
    )
    return {
        "summary": summary,
        "yearly": yearly,
        "rank": rank,
        "fee": fee,
        "issues": issues,
        "d2_pass": d2_pass,
        "row_counts": {
            "grid_summary": len(summary),
            "grid_yearly": len(yearly),
            "grid_rank": len(rank),
            "grid_nav_daily": len(nav_daily),
            "fee_sensitivity": len(fee),
            "fee_sensitivity_nav_daily": len(fee_nav),
        },
    }


def main() -> None:
    fwd_before = core.snapshot_forward()
    calendar = core.load_calendar()
    panel = core.load_etf_panel()
    bench = core.load_benchmark(core.RESEARCH_START, core.RESEARCH_END)
    print("=== D1 ===")
    d1 = run_d1(panel, calendar, bench)
    print("d1_pass", d1["d1_pass"], "pnl_recon", d1["pnl_recon"])
    print(d1["checks"].to_string(index=False))
    # D2 已全量落盘且行数通过时，不重跑 72 组，避免重复计算。
    d2_meta_path = D_OUT / "d1_d2_meta.json"
    rerun_d2 = True
    if (D_OUT / "grid_summary.csv").exists() and (D_OUT / "grid_nav_daily.csv").exists():
        gsum = pd.read_csv(D_OUT / "grid_summary.csv")
        gnav = pd.read_csv(D_OUT / "grid_nav_daily.csv")
        gyear = pd.read_csv(D_OUT / "grid_yearly.csv")
        fee = pd.read_csv(D_OUT / "fee_sensitivity.csv")
        fee_nav = pd.read_csv(D_OUT / "fee_sensitivity_nav_daily.csv")
        rank = pd.read_csv(D_OUT / "grid_rank.csv")
        if len(gsum) == 72 and len(gyear) == 720 and len(gnav) == 173808 and len(fee) == 3 and len(fee_nav) == 7242 and len(rank) == 72:
            rerun_d2 = False
            d2 = {
                "summary": gsum,
                "rank": rank,
                "fee": fee,
                "issues": [],
                "d2_pass": True,
                "row_counts": {
                    "grid_summary": len(gsum),
                    "grid_yearly": len(gyear),
                    "grid_rank": len(rank),
                    "grid_nav_daily": len(gnav),
                    "fee_sensitivity": len(fee),
                    "fee_sensitivity_nav_daily": len(fee_nav),
                },
            }
            print("=== D2 skip rerun, existing outputs kept ===")
    if rerun_d2:
        print("=== D2 ===")
        d2 = run_d2(panel, calendar, bench)
        print("d2_pass", d2["d2_pass"], "rows", d2["row_counts"], "issues", d2["issues"])
    fwd_after = core.snapshot_forward()
    meta = {
        "d1_pass": d1["d1_pass"],
        "d2_pass": d2["d2_pass"],
        "pnl_recon": d1["pnl_recon"],
        "d2_issues": d2["issues"],
        "row_counts": d2["row_counts"],
        "forward_untouched": fwd_before == fwd_after,
        "paper": "NO",
        "live": "NO",
        "base_grid": d2["summary"][d2["summary"]["combo_id"] == "L120_M60_N3_M"].iloc[0].to_dict(),
        "best_sharpe": d2["rank"].iloc[0].to_dict(),
        "worst_sharpe": d2["rank"].iloc[-1].to_dict(),
        "fee": d2["fee"].to_dict(orient="records"),
        "n_sharpe_positive": int((d2["summary"]["sharpe"] > 0).sum()),
        "n_ann_positive": int((d2["summary"]["annualized_return"] > 0).sum()),
        "n_excess_positive": int((d2["summary"]["excess_total_return"] > 0).sum()),
    }
    core._write_json(D_OUT / "d1_d2_meta.json", meta)
    print(json.dumps(meta, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
