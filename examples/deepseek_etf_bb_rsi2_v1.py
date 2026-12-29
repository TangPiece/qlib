#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ETF-BB-RSI2-REV-004：布林下轨 + RSI2 均值回归回测。

只做历史研究回测。Paper=NO，Live=NO。不改参数、不选参。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

import deepseek_etf_ma_cross_v1 as base

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_ETF_BB_RSI2_v1")
BT_START = "2015-01-05"
FIRST_TRADE = "2015-01-06"
IS_END = "2019-12-31"
BT_END = "2025-12-31"
MA_N = 200
RSI_N = 2
RSI_BUY = 10.0
RSI_SELL = 70.0
MIN_HOLD = 3
MAX_HOLD_DAYS = 10
TOPN = 5
BB_K = 2.0


def wilder_rsi2(closes: np.ndarray) -> np.ndarray:
    """Wilder RSI(2)：首值用前 2 日简单平均涨跌幅。"""
    n = RSI_N
    out = np.full(len(closes), np.nan)
    if len(closes) < n + 1:
        return out
    delta = np.diff(closes)
    gains = np.clip(delta, 0.0, None)
    losses = np.clip(-delta, 0.0, None)
    avg_gain = float(gains[:n].mean())
    avg_loss = float(losses[:n].mean())

    def _rsi(ag, al):
        if al == 0 and ag == 0:
            return 100.0
        if al == 0:
            return 100.0
        if ag == 0 and al > 0:
            return 0.0
        return 100.0 * ag / (ag + al)

    out[n] = _rsi(avg_gain, avg_loss)
    for i in range(n, len(delta)):
        avg_gain = (avg_gain * (n - 1) + float(gains[i])) / n
        avg_loss = (avg_loss * (n - 1) + float(losses[i])) / n
        out[i + 1] = _rsi(avg_gain, avg_loss)
    return out


def compute_indicators(panels, codes, bb_n):
    out = {}
    for code in codes:
        p = panels.get(code)
        if p is None:
            continue
        valid_idx = np.where(p["valid"] & np.isfinite(p["close_adj"]) & (p["close_adj"] > 0))[0]
        closes = p["close_adj"][valid_idx]
        rsi = wilder_rsi2(closes)
        ma = np.full(len(closes), np.nan)
        mid = np.full(len(closes), np.nan)
        std = np.full(len(closes), np.nan)
        if len(closes) >= MA_N:
            csum = np.cumsum(closes)
            ma[MA_N - 1:] = (csum[MA_N - 1:] - np.concatenate([[0.0], csum[:-MA_N]])) / MA_N
        for k in range(bb_n - 1, len(closes)):
            w = closes[k - bb_n + 1:k + 1]
            mid[k] = float(np.mean(w))
            std[k] = float(np.std(w, ddof=1))
        sig = {}
        for k, i in enumerate(valid_idx):
            lower = mid[k] - BB_K * std[k] if np.isfinite(mid[k]) and np.isfinite(std[k]) else np.nan
            upper = mid[k] + BB_K * std[k] if np.isfinite(mid[k]) and np.isfinite(std[k]) else np.nan
            sig[p["date"][i]] = {
                "close_adj": float(closes[k]),
                "ma200": float(ma[k]) if np.isfinite(ma[k]) else np.nan,
                "mid20": float(mid[k]) if np.isfinite(mid[k]) else np.nan,
                "std20": float(std[k]) if np.isfinite(std[k]) else np.nan,
                "lower20": float(lower) if np.isfinite(lower) else np.nan,
                "upper20": float(upper) if np.isfinite(upper) else np.nan,
                "rsi2": float(rsi[k]) if np.isfinite(rsi[k]) else np.nan,
            }
        out[code] = sig
    return out


def run_backtest(bb_n, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, dump_detail):
    static_map = static.set_index("ts_code").to_dict(orient="index")
    tradable_codes = [c for c, rec in static_map.items() if not rec.get("static_exclude")]
    indicators = compute_indicators(panels, tradable_codes, bb_n)

    cash = base.INIT_CASH
    holdings = {}
    pending_sell = {}
    last_close = {}
    nav_rows, trade_rows, pos_rows, sig_rows, uni_rows = [], [], [], [], []
    missing_div_flags = []
    trade_id = 0
    equity_close = base.INIT_CASH

    div_events = {}
    adj_conflict = 0
    for code in tradable_codes:
        p = panels.get(code)
        if p is None:
            continue
        prev_i = None
        for i, d in enumerate(p["date"]):
            if not base.is_valid_bar(p, i):
                continue
            f, c_adj, c = p["adj_factor"][i], p["close_adj"][i], p["close"][i]
            if np.isfinite(c_adj) and np.isfinite(c) and c > 0 and np.isfinite(f) and f > 0:
                if abs(c_adj - c * f) / max(abs(c_adj), 1e-12) > 1e-6:
                    adj_conflict += 1
            if prev_i is None:
                prev_i = i
                continue
            f0, p_prev = p["adj_factor"][prev_i], p["close"][prev_i]
            prev_i = i
            if not (np.isfinite(f) and np.isfinite(f0) and f0 > 0 and np.isfinite(p_prev) and p_prev > 0):
                div_events[(code, d)] = (0.0, 1, 0)
                continue
            ratio = f / f0
            if abs(ratio - 1.0) <= 1e-12:
                continue
            if ratio > 1.0:
                div = p_prev * (1.0 - 1.0 / ratio)
                frac = div / p_prev
                div_events[(code, d)] = (float(div), 0, 0) if 0 < frac <= 0.10 else (0.0, 1, 1)
            else:
                div_events[(code, d)] = (0.0, 1, 1)

    def mark_price(code, date):
        p = panels.get(code)
        if p is None:
            return last_close.get(code, np.nan)
        i = p["imap"].get(date)
        if i is None:
            return last_close.get(code, np.nan)
        if np.isfinite(p["close"][i]) and p["close"][i] > 0:
            return float(p["close"][i])
        return last_close.get(code, np.nan)

    def record_trade(**kwargs):
        nonlocal trade_id
        trade_id += 1
        kwargs["trade_id"] = trade_id
        kwargs["trade_date"] = kwargs.get("exec_date")
        trade_rows.append(kwargs)

    def hold_days(entry_date, t):
        return cal_idx[t] - cal_idx[entry_date]

    def sell_shares(code, date, signal_date, reason, px_raw, forced=0, end_exit=0, hd=np.nan):
        nonlocal cash
        h = holdings.get(code)
        if not h:
            return False
        shares = h["shares"]
        exec_price = px_raw * (1.0 - base.SLIP)
        amount_exec = shares * exec_price
        commission = max(amount_exec * base.COMM_RATE, base.COMM_MIN)
        cash += amount_exec - commission
        record_trade(
            signal_date=signal_date, exec_date=date, code=code,
            name=static_map.get(code, {}).get("name", code), side="SELL", reason=reason,
            rank=h.get("rank", np.nan), rsi2=h.get("rsi2", np.nan), lower20=h.get("lower20", np.nan),
            upper20=h.get("upper20", np.nan), ma200=h.get("ma200", np.nan), holding_days=hd if np.isfinite(hd) else hold_days(h["entry_date"], date),
            exec_open_unadj=px_raw, exec_price_with_slip=exec_price, shares=shares,
            amount=amount_exec, amount_exec=amount_exec, amount_unadj_open=shares * px_raw,
            commission=commission, slippage_cost=shares * abs(exec_price - px_raw), stamp_tax=0.0,
            cash_after=cash, blocked_flag=0, forced_exit=forced, end_exit=end_exit,
        )
        del holdings[code]
        pending_sell.pop(code, None)
        return True

    def try_open_price(code, date, side):
        p = panels.get(code)
        if p is None or date not in p["imap"]:
            return False, None
        i = p["imap"][date]
        if base.is_halt_bar(p, i) or (not np.isfinite(p["open"][i])) or p["open"][i] <= 0:
            return False, None
        px = float(p["open"][i])
        pre = float(p["pre_close"][i]) if np.isfinite(p["pre_close"][i]) and p["pre_close"][i] > 0 else last_close.get(code)
        thr = base.limit_threshold(static_map, code)
        if pre and pre > 0:
            ret = px / pre - 1.0
            if side == "BUY" and ret >= thr:
                return False, px
            if side == "SELL" and ret <= -thr:
                return False, px
        return True, px

    def screen_day(date, collect):
        buy_cands = []
        sell_now = {}
        for code, rec in static_map.items():
            reason = rec.get("static_exclude") or ""
            p = panels.get(code)
            listed_days = base.listed_market_days(first_valid.get(code), date, cal_idx)
            a60 = amt60.get(code, {}).get(date, np.nan)
            vcnt = valid_cnt.get(code, {}).get(date, 0)
            t_valid = False
            if p is not None and date in p["imap"]:
                i = p["imap"][date]
                t_valid = base.is_valid_bar(p, i)
                if t_valid:
                    last_close[code] = float(p["close"][i])
            if not reason:
                if listed_days < base.LISTED_MIN:
                    reason = "listed_lt_250"
                elif vcnt < base.AMT_MIN_VALID:
                    reason = "insufficient_valid_days"
                elif not (np.isfinite(a60) and a60 >= base.AMT_TH):
                    reason = "amt60_lt_threshold"
                elif not t_valid:
                    reason = "t_invalid"
            elig = reason == ""
            ind = (indicators.get(code) or {}).get(date, {})
            close_adj = ind.get("close_adj", np.nan)
            ma200 = ind.get("ma200", np.nan)
            mid = ind.get("mid20", np.nan)
            std = ind.get("std20", np.nan)
            lower = ind.get("lower20", np.nan)
            upper = ind.get("upper20", np.nan)
            rsi = ind.get("rsi2", np.nan)
            buy_sig = 0
            sell_sig = 0
            if elig and np.isfinite(close_adj) and np.isfinite(lower) and np.isfinite(rsi) and np.isfinite(ma200):
                if close_adj <= lower and rsi < RSI_BUY and close_adj > ma200:
                    buy_sig = 1
                    dist = close_adj / lower - 1.0 if lower != 0 else np.inf
                    buy_cands.append((rsi, dist, -(a60 if np.isfinite(a60) else -np.inf), code, rsi, lower, upper, ma200))
            if code in holdings:
                hd = hold_days(holdings[code]["entry_date"], date)
                reasons = []
                if hd >= MIN_HOLD:
                    if np.isfinite(rsi) and rsi > RSI_SELL:
                        reasons.append("rsi2_gt_70")
                    if np.isfinite(close_adj) and np.isfinite(upper) and close_adj >= upper:
                        reasons.append("close_ge_upper")
                    if hd >= MAX_HOLD_DAYS:
                        reasons.append("max_hold_10")
                if reasons:
                    sell_sig = 1
                    sell_now[code] = ("|".join(reasons), hd)
            if collect:
                uni_rows.append({
                    "date": date, "code": code, "listed_market_days": listed_days,
                    "amt60": a60, "eligible": int(elig), "exclude_reason": reason,
                })
                if elig or code in holdings or buy_sig or sell_sig:
                    sig_rows.append({
                        "date": date, "code": code, "close_adj": close_adj, "ma200": ma200,
                        "mid20": mid, "std20": std, "lower20": lower, "upper20": upper,
                        "rsi2": rsi, "amt60": a60, "eligible": int(elig),
                        "buy_signal": buy_sig, "sell_signal": sell_sig,
                    })
        buy_cands.sort()
        ranked = []
        for rank, item in enumerate(buy_cands, start=1):
            ranked.append({
                "code": item[3], "rank": rank, "rsi2": item[4], "lower20": item[5],
                "upper20": item[6], "ma200": item[7],
            })
        return ranked, sell_now

    for code, p in panels.items():
        for i, d in enumerate(p["date"]):
            if d > BT_START:
                break
            if base.is_valid_bar(p, i):
                last_close[code] = float(p["close"][i])

    hs0 = float(hs300.loc[BT_START])
    ranked_next, sell_next = screen_day(BT_START, dump_detail)
    nav_rows.append({
        "date": BT_START, "nav": 1.0, "benchmark_nav": 1.0, "cash": cash, "market_value": 0.0,
        "holdings_count": 0, "gross_exposure": 0.0, "drawdown": 0.0, "dividend_cash": 0.0, "equity": cash,
    })
    peak_nav = 1.0
    bench_prev = 1.0

    for date in [d for d in calendar if FIRST_TRADE <= d <= BT_END]:
        signal_date = calendar[cal_idx[date] - 1]
        for code, (reason, hd) in sell_next.items():
            if code in holdings:
                pending_sell[code] = (signal_date, reason, hd)

        sold_today = set()
        for code in list(pending_sell.keys()):
            if code not in holdings:
                pending_sell.pop(code, None)
                continue
            ok, px = try_open_price(code, date, "SELL")
            sig_d, reason, hd = pending_sell[code]
            if not ok:
                if dump_detail:
                    record_trade(
                        signal_date=sig_d, exec_date=date, code=code,
                        name=static_map.get(code, {}).get("name", code), side="SELL", reason="sell_blocked",
                        rank=holdings[code].get("rank", np.nan), rsi2=holdings[code].get("rsi2", np.nan),
                        lower20=holdings[code].get("lower20", np.nan), upper20=holdings[code].get("upper20", np.nan),
                        ma200=holdings[code].get("ma200", np.nan), holding_days=hd,
                        exec_open_unadj=px if px is not None else np.nan, exec_price_with_slip=np.nan,
                        shares=holdings[code]["shares"], amount=0.0, amount_exec=0.0, amount_unadj_open=0.0,
                        commission=0.0, slippage_cost=0.0, stamp_tax=0.0, cash_after=cash,
                        blocked_flag=1, forced_exit=0, end_exit=0,
                    )
                continue
            sell_shares(code, date, sig_d, reason, px, hd=hd)
            sold_today.add(code)

        target_amt = equity_close / TOPN
        for item in ranked_next:
            code = item["code"]
            if code in holdings or code in sold_today:
                continue
            if len(holdings) >= TOPN:
                break
            ok, px = try_open_price(code, date, "BUY")
            if not ok:
                if dump_detail:
                    record_trade(
                        signal_date=signal_date, exec_date=date, code=code,
                        name=static_map.get(code, {}).get("name", code), side="BUY", reason="buy_blocked_or_invalid",
                        rank=item["rank"], rsi2=item["rsi2"], lower20=item["lower20"], upper20=item["upper20"],
                        ma200=item["ma200"], holding_days=0,
                        exec_open_unadj=px if px is not None else np.nan, exec_price_with_slip=np.nan,
                        shares=0, amount=0.0, amount_exec=0.0, amount_unadj_open=0.0,
                        commission=0.0, slippage_cost=0.0, stamp_tax=0.0, cash_after=cash,
                        blocked_flag=1, forced_exit=0, end_exit=0,
                    )
                continue
            exec_price = px * (1.0 + base.SLIP)
            budget = min(target_amt, cash)
            shares = math.floor(budget / (exec_price * base.LOT)) * base.LOT
            while shares >= base.LOT:
                amt = shares * exec_price
                comm = max(amt * base.COMM_RATE, base.COMM_MIN)
                if amt + comm <= cash + 1e-9:
                    break
                shares -= base.LOT
            if shares < base.LOT:
                continue
            amt = shares * exec_price
            comm = max(amt * base.COMM_RATE, base.COMM_MIN)
            cash -= amt + comm
            holdings[code] = {
                "shares": int(shares), "entry_date": date, "entry_price": exec_price,
                "rank": item["rank"], "rsi2": item["rsi2"], "lower20": item["lower20"],
                "upper20": item["upper20"], "ma200": item["ma200"],
            }
            record_trade(
                signal_date=signal_date, exec_date=date, code=code,
                name=static_map.get(code, {}).get("name", code), side="BUY", reason="bb_rsi2_entry",
                rank=item["rank"], rsi2=item["rsi2"], lower20=item["lower20"], upper20=item["upper20"],
                ma200=item["ma200"], holding_days=0,
                exec_open_unadj=px, exec_price_with_slip=exec_price, shares=int(shares),
                amount=amt, amount_exec=amt, amount_unadj_open=shares * px, commission=comm,
                slippage_cost=shares * abs(exec_price - px), stamp_tax=0.0, cash_after=cash,
                blocked_flag=0, forced_exit=0, end_exit=0,
            )

        dividend_cash = 0.0
        for code, p in panels.items():
            if date in p["imap"] and base.is_valid_bar(p, p["imap"][date]):
                last_close[code] = float(p["close"][p["imap"][date]])
        for code in list(holdings.keys()):
            ev = div_events.get((code, date))
            if ev:
                div, miss, amb = ev
                if div > 0 and holdings[code]["entry_date"] < date:
                    cash_div = holdings[code]["shares"] * div
                    cash += cash_div
                    dividend_cash += cash_div
                elif miss:
                    missing_div_flags.append({"date": date, "code": code, "dividend_missing": 1, "corporate_action_ambiguous": amb})
        for code in list(holdings.keys()):
            lv = last_valid.get(code)
            st = static_map.get(code, {}).get("list_status")
            disappeared = lv is not None and lv == date and lv <= BT_END and date < BT_END
            if disappeared or (st == "D" and lv == date):
                px = last_close.get(code)
                if np.isfinite(px) and px > 0:
                    sell_shares(code, date, date, "forced_exit", px, forced=1)
        if date == BT_END:
            for code in list(holdings.keys()):
                px = mark_price(code, date)
                if np.isfinite(px) and px > 0:
                    sell_shares(code, date, date, "end_exit", px, end_exit=1)

        mv = 0.0
        for code, h in holdings.items():
            px = last_close.get(code, np.nan)
            if np.isfinite(px):
                mv += h["shares"] * px
        equity = cash + mv
        equity_close = equity
        nav = equity / base.INIT_CASH
        peak_nav = max(peak_nav, nav)
        bench = float(hs300.loc[date]) / hs0 if date in hs300.index else bench_prev
        bench_prev = bench
        ranked_next, sell_next = screen_day(date, dump_detail)
        nav_rows.append({
            "date": date, "nav": nav, "benchmark_nav": bench, "cash": cash, "market_value": mv,
            "holdings_count": len(holdings), "gross_exposure": mv / equity if equity else 0.0,
            "drawdown": 1.0 - nav / peak_nav if peak_nav > 0 else 0.0,
            "dividend_cash": dividend_cash, "equity": equity,
        })
        if dump_detail:
            for code, h in holdings.items():
                px = last_close.get(code, np.nan)
                mv_i = h["shares"] * px if np.isfinite(px) else np.nan
                pos_rows.append({
                    "date": date, "code": code, "shares": h["shares"], "close_unadj": px,
                    "market_value": mv_i, "weight": mv_i / equity if equity else np.nan,
                    "entry_date": h["entry_date"], "entry_price": h["entry_price"],
                    "holding_days": hold_days(h["entry_date"], date),
                })

    daily = pd.DataFrame(nav_rows)
    trades = pd.DataFrame(trade_rows)
    nav_s = daily.set_index("date")["nav"]
    bench_s = daily.set_index("date")["benchmark_nav"]
    metrics = {
        "full": base.period_metrics(nav_s, bench_s, BT_START, BT_END, trades, daily),
        "in_sample": base.period_metrics(nav_s, bench_s, BT_START, IS_END, trades, daily),
        "out_sample": base.period_metrics(nav_s, bench_s, IS_END, BT_END, trades, daily),
    }
    detail = {
        "daily": daily, "trades": trades, "positions": pd.DataFrame(pos_rows),
        "signals": pd.DataFrame(sig_rows), "universe": pd.DataFrame(uni_rows),
        "div_flags": pd.DataFrame(missing_div_flags), "adj_conflict": adj_conflict,
    }
    return metrics, detail


def judge_gate(main_metrics, diag_rows):
    oos, ins, full = main_metrics["out_sample"], main_metrics["in_sample"], main_metrics["full"]
    checks = {
        "oos_ann_return_ge_5pct": bool(oos["ann_return"] >= 0.05),
        "oos_max_drawdown_le_25pct": bool(oos["max_drawdown"] <= 0.25),
        "oos_sharpe_ge_0_6": bool(oos["sharpe"] >= 0.6),
        "oos_calmar_ge_0_25": bool(oos["calmar"] >= 0.25),
        "oos_excess_vs_hs300_ge_0": bool(oos["excess_return_vs_SH000300"] >= 0),
        "oos_round_trips_ge_20": bool(oos["round_trip_count"] >= 20),
        "is_ann_gt_0": bool(ins["ann_return"] > 0),
        "oos_ann_gt_0": bool(oos["ann_return"] > 0),
        "main_nav_end_gt_1": bool(full["nav_end"] > 1),
    }
    neigh_ok = 0
    for row in diag_rows:
        if row["param"] == "20_2_10_70_200_3_10_5":
            continue
        if row["oos_ann_return"] > 0 and row["oos_max_drawdown"] <= 0.30:
            neigh_ok += 1
    checks["neighborhood_at_least_1"] = neigh_ok >= 1
    return {
        "verdict": "历史回测合格" if all(checks.values()) else "不可用于交易",
        "checks": checks,
        "neighborhood_pass_count": neigh_ok,
        "paper": "NO",
        "live": "NO",
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    missing = []
    print("load...")
    calendar = base.load_calendar()
    hs300 = base.load_hs300_close(calendar)
    master, miss_m = base.load_master()
    missing.extend(miss_m)
    unadj, adj = base.load_bars(set(calendar), missing)
    static = base.classify_static(master, set(unadj["ts_code"].unique()))
    panels, first_valid, last_valid, cal_idx, _ = base.build_panels(unadj, adj, calendar, static)
    tradable_codes = static.loc[static["static_exclude"] == "", "ts_code"].tolist()
    print("AMT60...")
    amt60, valid_cnt = base.rolling_amt60(panels, calendar, cal_idx, tradable_codes)

    print("main 20...")
    main_metrics, detail = run_backtest(20, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, True)
    diag_rows = []
    for n, tag in [(20, "20_2_10_70_200_3_10_5"), (18, "18_2_10_70_200_3_10_5"), (22, "22_2_10_70_200_3_10_5")]:
        print("diag", tag)
        m = main_metrics if n == 20 else run_backtest(n, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, False)[0]
        diag_rows.append({
            "param": tag,
            "is_ann_return": m["in_sample"]["ann_return"],
            "is_max_drawdown": m["in_sample"]["max_drawdown"],
            "is_sharpe": m["in_sample"]["sharpe"],
            "is_calmar": m["in_sample"]["calmar"],
            "is_trade_count": m["in_sample"]["trade_count"],
            "oos_ann_return": m["out_sample"]["ann_return"],
            "oos_max_drawdown": m["out_sample"]["max_drawdown"],
            "oos_sharpe": m["out_sample"]["sharpe"],
            "oos_calmar": m["out_sample"]["calmar"],
            "oos_trade_count": m["out_sample"]["trade_count"],
        })
    gate = judge_gate(main_metrics, diag_rows)
    sum_rows = []
    for period in ["full", "in_sample", "out_sample"]:
        row = {"period": period}
        row.update(main_metrics[period])
        sum_rows.append(row)
    summary = pd.DataFrame(sum_rows)
    daily = detail["daily"].copy()
    daily["month"] = daily["date"].str.slice(0, 7)
    mret, prev_s, prev_b = [], 1.0, 1.0
    for month, g in daily.groupby("month"):
        last = g.iloc[-1]
        mret.append({"month": month, "strategy_return": float(last["nav"] / prev_s - 1.0),
                     "benchmark_return": float(last["benchmark_nav"] / prev_b - 1.0)})
        prev_s, prev_b = float(last["nav"]), float(last["benchmark_nav"])
    miss_df = pd.DataFrame(missing)
    extra = []
    if detail["adj_conflict"]:
        extra.append({"field": "adj_factor_conflict", "code": "*", "range": str(detail["adj_conflict"]),
                      "impact": "后复权收盘与未复权*因子相对误差>1e-6 的行数；信号仍用后复权收盘"})
    if not detail["div_flags"].empty:
        extra.append({"field": "dividend_missing", "code": "*", "range": str(len(detail["div_flags"])),
                      "impact": "持仓日因子跳变但未计入分红的次数"})
    if extra:
        miss_df = pd.concat([miss_df, pd.DataFrame(extra)], ignore_index=True)
    summary.to_csv(OUT_DIR / "summary.csv", index=False)
    daily.drop(columns=["month"], errors="ignore").to_csv(OUT_DIR / "daily_nav.csv", index=False)
    detail["trades"].to_csv(OUT_DIR / "trades.csv", index=False)
    detail["positions"].to_csv(OUT_DIR / "positions.csv", index=False)
    detail["signals"].to_csv(OUT_DIR / "signals.csv", index=False)
    detail["universe"].to_csv(OUT_DIR / "universe.csv", index=False)
    pd.DataFrame(mret).to_csv(OUT_DIR / "monthly_returns.csv", index=False)
    pd.DataFrame(diag_rows).to_csv(OUT_DIR / "param_diag.csv", index=False)
    miss_df.to_csv(OUT_DIR / "missing_fields.csv", index=False)
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "metrics.json").write_text(json.dumps(main_metrics, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    err = float((daily["cash"] + daily["market_value"] - daily["equity"]).abs().max())
    print("AUDIT", err)
    print(summary.to_string(index=False))
    print(json.dumps(gate, ensure_ascii=False, indent=2))
    print("wrote", OUT_DIR)


if __name__ == "__main__":
    main()
