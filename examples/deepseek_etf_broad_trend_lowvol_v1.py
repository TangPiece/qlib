#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ETF-BROAD-TREND-LOWVOL-009：宽基月度趋势 + 每日止损回测。

只做历史研究回测。Paper=NO，Live=NO。不改参数、不选参。
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

import deepseek_etf_ma_cross_v1 as base
import deepseek_etf_dc_atr_v1 as dc
import deepseek_etf_xs_mom_rsi_v1 as mom
import deepseek_etf_xs_trend_lowvol_v1 as tv

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_ETF_BROAD_TREND_LOWVOL_v1")
BT_START = "2015-01-05"
FIRST_SIGNAL = "2015-01-30"
IS_END = "2019-12-31"
BT_END = "2025-12-31"
MA60, MA200 = 60, 200
ATR_N, ATR_PCT_MAX, ATR_MULT = 20, 0.04, 3.0
RSI_N, RSI_MAX = 14, 75.0
TOPN = 3
AMT_TH = 100_000.0  # 千元
INDEX_RE = re.compile(r"沪深300|上证50|中证500|中证800|中证A500|深证100")
NAME_RE = re.compile(r"沪深300|300ETF|上证50|50ETF|中证500|500ETF|中证800|800ETF|中证A500|A500ETF|深证100|深100")


def clean_text(x) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return ""
    return str(x).replace(" ", "").replace("\u3000", "")


def is_broad(index_name, names) -> int:
    """宽基：index_name 命中，或名称字段命中。任一来源命中即纳入。"""
    idx = clean_text(index_name)
    if idx and INDEX_RE.search(idx):
        return 1
    blob = "".join(clean_text(n) for n in names)
    if blob and NAME_RE.search(blob):
        return 1
    return 0


def compute_indicators(panels, codes, mom_lb):
    """按自身有效交易日计算 MA60/MA200、MOM、ATR20、RSI14。"""
    out = {}
    for code in codes:
        p = panels.get(code)
        if p is None or "high_adj" not in p:
            continue
        valid_idx = np.where(
            p["valid"] & np.isfinite(p["close_adj"]) & (p["close_adj"] > 0)
            & np.isfinite(p["high_adj"]) & np.isfinite(p["low_adj"])
        )[0]
        closes = p["close_adj"][valid_idx]
        highs = p["high_adj"][valid_idx]
        lows = p["low_adj"][valid_idx]
        ma60 = tv.sma(closes, MA60)
        ma200 = tv.sma(closes, MA200)
        rsi = dc.wilder_rsi(closes, RSI_N)
        atr = dc.wilder_atr(highs, lows, closes, ATR_N)
        sig = {}
        for k, i in enumerate(valid_idx):
            momv = np.nan
            if k >= mom_lb and closes[k - mom_lb] > 0:
                momv = float(closes[k] / closes[k - mom_lb] - 1.0)
            atr_pct = float(atr[k] / closes[k]) if np.isfinite(atr[k]) and closes[k] > 0 else np.nan
            sig[p["date"][i]] = {
                "close_adj": float(closes[k]),
                "ma60": float(ma60[k]) if np.isfinite(ma60[k]) else np.nan,
                "ma200": float(ma200[k]) if np.isfinite(ma200[k]) else np.nan,
                "mom120": momv,
                "atr20": float(atr[k]) if np.isfinite(atr[k]) else np.nan,
                "atr_pct": atr_pct,
                "rsi14": float(rsi[k]) if np.isfinite(rsi[k]) else np.nan,
            }
        out[code] = sig
    return out


def run_backtest(mom_lb, calendar, cal_idx, panels, first_valid, last_valid, static, master, amt60, valid_cnt, hs300, dump_detail):
    static_map = static.set_index("ts_code").to_dict(orient="index")
    master_map = master.set_index("ts_code").to_dict(orient="index")
    for code, rec in static_map.items():
        m = master_map.get(code, {})
        rec["index_name"] = m.get("index_name")
        rec["names"] = [m.get("cname"), m.get("csname"), m.get("extname")]
        rec["broad_based"] = is_broad(rec["index_name"], rec["names"])
    tradable_codes = [c for c, rec in static_map.items() if not rec.get("static_exclude")]
    indicators = compute_indicators(panels, tradable_codes, mom_lb)
    mkt, _ = dc.hs300_ma200(calendar, hs300)
    signal_days = set(mom.month_end_dates(calendar, FIRST_SIGNAL, BT_END))
    exec_of, next_of = {}, {}
    for d in sorted(signal_days):
        j = cal_idx[d] + 1
        if j < len(calendar):
            next_of[d] = calendar[j]
            if calendar[j] <= BT_END:
                exec_of[calendar[j]] = d

    cash = base.INIT_CASH
    holdings, pending_sell, last_close = {}, {}, {}
    nav_rows, trade_rows, pos_rows, reb_rows, sig_rows, uni_rows = [], [], [], [], [], []
    missing_div_flags = []
    trade_id = 0
    equity_close = base.INIT_CASH
    equity_by_date = {BT_START: cash}
    monthly_target, monthly_rank, pending_monthly_sig = [], {}, None

    div_events, adj_conflict = {}, 0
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

    def sell_shares(code, date, signal_date, reason, px_raw, forced=0, end_exit=0):
        nonlocal cash
        h = holdings.get(code)
        if not h:
            return False
        shares = h["shares"]
        exec_price = px_raw * (1.0 - base.SLIP)
        amount_exec = shares * exec_price
        commission = max(amount_exec * base.COMM_RATE, base.COMM_MIN)
        cash += amount_exec - commission
        hold_days = cal_idx[date] - cal_idx[h["entry_date"]]
        record_trade(
            signal_date=signal_date, exec_date=date, code=code,
            name=static_map.get(code, {}).get("name", code), side="SELL", reason=reason,
            rank=h.get("rank", np.nan), mom120=h.get("mom120", np.nan), atr_pct=h.get("atr_pct", np.nan),
            rsi14=h.get("rsi14", np.nan), amt60=h.get("amt60", np.nan),
            exec_open_unadj=px_raw, exec_price_with_slip=exec_price, shares=shares,
            amount=amount_exec, amount_exec=amount_exec, amount_unadj_open=shares * px_raw,
            commission=commission, slippage_cost=shares * abs(exec_price - px_raw), stamp_tax=0.0,
            cash_after=cash, blocked_flag=0, forced_exit=forced, end_exit=end_exit, holding_days=hold_days,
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

    def screen_universe(date, collect):
        elig_map = {}
        for code, rec in static_map.items():
            reason = rec.get("static_exclude") or ""
            broad = int(rec.get("broad_based") or 0)
            p = panels.get(code)
            listed_days = base.listed_market_days(first_valid.get(code), date, cal_idx)
            a60 = amt60.get(code, {}).get(date, np.nan)
            vcnt = valid_cnt.get(code, {}).get(date, 0)
            t_valid = bool(p is not None and date in p["imap"] and base.is_valid_bar(p, p["imap"][date]))
            if not reason:
                if not broad:
                    reason = "not_broad_based"
                elif listed_days < base.LISTED_MIN:
                    reason = "listed_lt_250"
                elif vcnt < base.AMT_MIN_VALID:
                    reason = "insufficient_valid_days"
                elif not (np.isfinite(a60) and a60 >= AMT_TH):
                    reason = "amt60_lt_threshold"
                elif not t_valid:
                    reason = "t_invalid"
            elig = reason == ""
            elig_map[code] = (elig, a60, listed_days, reason, broad)
            if collect:
                uni_rows.append({
                    "date": date, "code": code, "listed_market_days": listed_days, "amt60": a60,
                    "broad_based": broad, "index_name": rec.get("index_name"),
                    "eligible": int(elig), "exclude_reason": reason,
                })
        return elig_map

    def monthly_target_of(date, elig_map):
        mkt_on = bool(mkt.get(date, False))
        scored = []
        if mkt_on:
            for code, (elig, a60, _, _, _) in elig_map.items():
                if not elig:
                    continue
                ind = (indicators.get(code) or {}).get(date, {})
                c, ma60, ma200 = ind.get("close_adj", np.nan), ind.get("ma60", np.nan), ind.get("ma200", np.nan)
                momv, rsi, atr_pct = ind.get("mom120", np.nan), ind.get("rsi14", np.nan), ind.get("atr_pct", np.nan)
                if (
                    np.isfinite(c) and np.isfinite(ma60) and np.isfinite(ma200) and np.isfinite(momv)
                    and np.isfinite(rsi) and np.isfinite(atr_pct)
                    and c > ma200 and ma60 > ma200 and momv > 0 and rsi < RSI_MAX and atr_pct <= ATR_PCT_MAX
                ):
                    scored.append((-momv, atr_pct, -float(a60), code, momv, atr_pct, rsi, float(a60)))
        scored.sort()
        target, rank_map = [], {}
        for rank, item in enumerate(scored[:TOPN], start=1):
            target.append(item[3])
            rank_map[item[3]] = {"rank": rank, "mom120": item[4], "atr_pct": item[5], "rsi14": item[6], "amt60": item[7]}
        return target, rank_map, mkt_on

    def update_stops(date):
        stops = {}
        for code, h in holdings.items():
            p = panels.get(code)
            t_valid = bool(p is not None and date in p["imap"] and base.is_valid_bar(p, p["imap"][date]))
            ind = (indicators.get(code) or {}).get(date, {})
            c, ma60, atr = ind.get("close_adj", np.nan), ind.get("ma60", np.nan), ind.get("atr20", np.nan)
            if t_valid and np.isfinite(c):
                prev_h = h.get("highest_close", np.nan)
                h["highest_close"] = c if not np.isfinite(prev_h) else max(prev_h, c)
            reasons = []
            if t_valid and np.isfinite(c) and np.isfinite(ma60) and c < ma60:
                reasons.append("below_ma60")
            if t_valid and np.isfinite(c) and np.isfinite(atr) and np.isfinite(h.get("highest_close", np.nan)):
                if c <= h["highest_close"] - ATR_MULT * atr:
                    reasons.append("atr_trail")
            if reasons:
                stops[code] = "|".join(reasons)
        return stops

    def dump_signal(date, code, elig, a60, broad, rank, action, stop_sig, mkt_on):
        ind = (indicators.get(code) or {}).get(date, {})
        sig_rows.append({
            "date": date, "code": code, "close_adj": ind.get("close_adj", np.nan),
            "ma60": ind.get("ma60", np.nan), "ma200": ind.get("ma200", np.nan),
            "mom120": ind.get("mom120", np.nan), "atr20": ind.get("atr20", np.nan),
            "atr_pct": ind.get("atr_pct", np.nan), "rsi14": ind.get("rsi14", np.nan),
            "amt60": a60, "market_filter": int(mkt_on), "broad_based": int(broad),
            "eligible": int(elig), "target_rank": rank, "target_action": action, "stop_signal": int(stop_sig),
        })

    def refresh_last_close(date):
        for code, p in panels.items():
            if date in p["imap"] and base.is_valid_bar(p, p["imap"][date]):
                last_close[code] = float(p["close"][p["imap"][date]])

    for code, p in panels.items():
        for i, d in enumerate(p["date"]):
            if d > BT_START:
                break
            if base.is_valid_bar(p, i):
                last_close[code] = float(p["close"][i])

    hs0 = float(hs300.loc[BT_START])
    refresh_last_close(BT_START)
    nav_rows.append({
        "date": BT_START, "nav": 1.0, "benchmark_nav": 1.0, "cash": cash, "market_value": 0.0,
        "holdings_count": 0, "gross_exposure": 0.0, "drawdown": 0.0, "dividend_cash": 0.0,
        "market_filter": int(bool(mkt.get(BT_START, False))), "equity": cash,
    })
    peak_nav, bench_prev = 1.0, 1.0

    for date in [d for d in calendar if BT_START < d <= BT_END]:
        sold_today = set()
        for code in list(pending_sell.keys()):
            if code not in holdings:
                pending_sell.pop(code, None)
                continue
            ok, px = try_open_price(code, date, "SELL")
            sig_d, reason = pending_sell[code]
            if not ok:
                if dump_detail:
                    record_trade(
                        signal_date=sig_d, exec_date=date, code=code,
                        name=static_map.get(code, {}).get("name", code), side="SELL", reason="sell_blocked",
                        rank=holdings[code].get("rank", np.nan), mom120=holdings[code].get("mom120", np.nan),
                        atr_pct=holdings[code].get("atr_pct", np.nan), rsi14=holdings[code].get("rsi14", np.nan),
                        amt60=holdings[code].get("amt60", np.nan),
                        exec_open_unadj=px if px is not None else np.nan, exec_price_with_slip=np.nan,
                        shares=holdings[code]["shares"], amount=0.0, amount_exec=0.0, amount_unadj_open=0.0,
                        commission=0.0, slippage_cost=0.0, stamp_tax=0.0, cash_after=cash,
                        blocked_flag=1, forced_exit=0, end_exit=0, holding_days=np.nan,
                    )
                continue
            sell_shares(code, date, sig_d, reason, px)
            sold_today.add(code)
            if dump_detail and date in exec_of and reason == "monthly_exit":
                reb_rows.append({
                    "signal_date": exec_of[date], "exec_date": date, "code": code, "target_weight": 0.0,
                    "rank": np.nan, "mom120": np.nan, "atr_pct": np.nan, "rsi14": np.nan, "amt60": np.nan,
                    "action": "sell", "blocked_flag": 0,
                })

        if date in exec_of and pending_monthly_sig == exec_of[date]:
            sig_d = pending_monthly_sig
            target_amt = equity_by_date.get(sig_d, equity_close) / TOPN
            for code in monthly_target:
                info = monthly_rank[code]
                if code in holdings:
                    if dump_detail:
                        reb_rows.append({
                            "signal_date": sig_d, "exec_date": date, "code": code, "target_weight": 1.0 / TOPN,
                            "rank": info["rank"], "mom120": info["mom120"], "atr_pct": info["atr_pct"],
                            "rsi14": info["rsi14"], "amt60": info["amt60"], "action": "keep", "blocked_flag": 0,
                        })
                    continue
                if code in sold_today or len(holdings) >= TOPN:
                    continue
                ok, px = try_open_price(code, date, "BUY")
                if not ok:
                    if dump_detail:
                        record_trade(
                            signal_date=sig_d, exec_date=date, code=code,
                            name=static_map.get(code, {}).get("name", code), side="BUY", reason="buy_blocked_or_invalid",
                            rank=info["rank"], mom120=info["mom120"], atr_pct=info["atr_pct"], rsi14=info["rsi14"],
                            amt60=info["amt60"], exec_open_unadj=px if px is not None else np.nan,
                            exec_price_with_slip=np.nan, shares=0, amount=0.0, amount_exec=0.0, amount_unadj_open=0.0,
                            commission=0.0, slippage_cost=0.0, stamp_tax=0.0, cash_after=cash,
                            blocked_flag=1, forced_exit=0, end_exit=0, holding_days=np.nan,
                        )
                        reb_rows.append({
                            "signal_date": sig_d, "exec_date": date, "code": code, "target_weight": 1.0 / TOPN,
                            "rank": info["rank"], "mom120": info["mom120"], "atr_pct": info["atr_pct"],
                            "rsi14": info["rsi14"], "amt60": info["amt60"], "action": "buy", "blocked_flag": 1,
                        })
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
                    "rank": info["rank"], "mom120": info["mom120"], "atr_pct": info["atr_pct"],
                    "rsi14": info["rsi14"], "amt60": info["amt60"], "highest_close": np.nan,
                }
                record_trade(
                    signal_date=sig_d, exec_date=date, code=code,
                    name=static_map.get(code, {}).get("name", code), side="BUY", reason="monthly_entry",
                    rank=info["rank"], mom120=info["mom120"], atr_pct=info["atr_pct"], rsi14=info["rsi14"],
                    amt60=info["amt60"], exec_open_unadj=px, exec_price_with_slip=exec_price, shares=int(shares),
                    amount=amt, amount_exec=amt, amount_unadj_open=shares * px, commission=comm,
                    slippage_cost=shares * abs(exec_price - px), stamp_tax=0.0, cash_after=cash,
                    blocked_flag=0, forced_exit=0, end_exit=0, holding_days=np.nan,
                )
                if dump_detail:
                    reb_rows.append({
                        "signal_date": sig_d, "exec_date": date, "code": code, "target_weight": 1.0 / TOPN,
                        "rank": info["rank"], "mom120": info["mom120"], "atr_pct": info["atr_pct"],
                        "rsi14": info["rsi14"], "amt60": info["amt60"], "action": "buy", "blocked_flag": 0,
                    })

        dividend_cash = 0.0
        refresh_last_close(date)
        for code in list(holdings.keys()):
            ev = div_events.get((code, date))
            if ev:
                div, miss, amb = ev
                if div > 0 and holdings[code]["entry_date"] < date:
                    cash += holdings[code]["shares"] * div
                    dividend_cash += holdings[code]["shares"] * div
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

        stops = update_stops(date)
        mkt_on = bool(mkt.get(date, False))
        target, rank_map, elig_map = [], {}, {}
        if date in signal_days:
            elig_map = screen_universe(date, dump_detail)
            target, rank_map, mkt_on = monthly_target_of(date, elig_map)
            monthly_target, monthly_rank, pending_monthly_sig = target, rank_map, date
            for code in list(holdings.keys()):
                if code in stops:
                    pending_sell[code] = (date, "stop:" + stops[code])
                elif code not in target and code not in pending_sell:
                    pending_sell[code] = (date, "monthly_exit")
        else:
            for code, reason in stops.items():
                pending_sell[code] = (date, "stop:" + reason)

        if dump_detail:
            dumped = set()
            if date in signal_days:
                for code, (elig, a60, _, _, broad) in elig_map.items():
                    if not (elig or broad or code in holdings or code in rank_map or code in stops):
                        continue
                    if code in rank_map:
                        action, rank = "hold_or_buy", rank_map[code]["rank"]
                    elif elig:
                        action, rank = "not_selected", np.nan
                    else:
                        action, rank = "none", np.nan
                    dump_signal(date, code, elig, a60, broad, rank, action, code in stops, mkt_on)
                    dumped.add(code)
            for code in list(dict.fromkeys(list(holdings.keys()) + list(stops.keys()))):
                if code in dumped:
                    continue
                rec = static_map.get(code, {})
                dump_signal(date, code, 0, amt60.get(code, {}).get(date, np.nan), rec.get("broad_based", 0),
                            np.nan, "none", code in stops, mkt_on)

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
        equity_by_date[date] = equity
        nav = equity / base.INIT_CASH
        peak_nav = max(peak_nav, nav)
        bench = float(hs300.loc[date]) / hs0 if date in hs300.index else bench_prev
        bench_prev = bench
        nav_rows.append({
            "date": date, "nav": nav, "benchmark_nav": bench, "cash": cash, "market_value": mv,
            "holdings_count": len(holdings), "gross_exposure": mv / equity if equity else 0.0,
            "drawdown": 1.0 - nav / peak_nav if peak_nav > 0 else 0.0,
            "dividend_cash": dividend_cash, "market_filter": int(mkt_on), "equity": equity,
        })
        if dump_detail:
            for code, h in holdings.items():
                px = last_close.get(code, np.nan)
                mv_i = h["shares"] * px if np.isfinite(px) else np.nan
                pos_rows.append({
                    "date": date, "code": code, "shares": h["shares"], "close_unadj": px,
                    "market_value": mv_i, "weight": mv_i / equity if equity else np.nan,
                    "entry_date": h["entry_date"], "entry_price": h["entry_price"],
                    "highest_close_since_entry": h.get("highest_close", np.nan),
                })

    if dump_detail and BT_END in signal_days:
        for code in monthly_target:
            info = monthly_rank[code]
            reb_rows.append({
                "signal_date": BT_END, "exec_date": next_of.get(BT_END, ""), "code": code,
                "target_weight": 1.0 / TOPN, "rank": info["rank"], "mom120": info["mom120"],
                "atr_pct": info["atr_pct"], "rsi14": info["rsi14"], "amt60": info["amt60"],
                "action": "signal_outside_backtest", "blocked_flag": 0,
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
        "rebalance": pd.DataFrame(reb_rows), "signals": pd.DataFrame(sig_rows),
        "universe": pd.DataFrame(uni_rows), "div_flags": pd.DataFrame(missing_div_flags),
        "adj_conflict": adj_conflict,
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
    neigh_ok = sum(
        1 for row in diag_rows
        if row["param"] != "60_200_120_20_14_75_0.04_3_3.0_3"
        and row["oos_ann_return"] > 0 and row["oos_max_drawdown"] <= 0.30
    )
    checks["neighborhood_at_least_1"] = neigh_ok >= 1
    return {
        "verdict": "历史回测合格" if all(checks.values()) else "不可用于交易",
        "checks": checks, "neighborhood_pass_count": neigh_ok, "paper": "NO", "live": "NO",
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
    print("attach adj ohlc...")
    dc.attach_adj_ohlc(panels, dc.load_adj_ohlc(set(calendar)))
    tradable_codes = static.loc[static["static_exclude"] == "", "ts_code"].tolist()
    print("AMT60...")
    amt60, valid_cnt = base.rolling_amt60(panels, calendar, cal_idx, tradable_codes)

    print("main 120...")
    main_metrics, detail = run_backtest(120, calendar, cal_idx, panels, first_valid, last_valid, static, master, amt60, valid_cnt, hs300, True)
    diag_rows = []
    for lb, tag in [
        (120, "60_200_120_20_14_75_0.04_3_3.0_3"),
        (100, "60_200_100_20_14_75_0.04_3_3.0_3"),
        (140, "60_200_140_20_14_75_0.04_3_3.0_3"),
    ]:
        print("diag", tag)
        m = main_metrics if lb == 120 else run_backtest(lb, calendar, cal_idx, panels, first_valid, last_valid, static, master, amt60, valid_cnt, hs300, False)[0]
        diag_rows.append({
            "param": tag,
            "is_ann_return": m["in_sample"]["ann_return"], "is_max_drawdown": m["in_sample"]["max_drawdown"],
            "is_sharpe": m["in_sample"]["sharpe"], "is_calmar": m["in_sample"]["calmar"],
            "is_trade_count": m["in_sample"]["trade_count"],
            "oos_ann_return": m["out_sample"]["ann_return"], "oos_max_drawdown": m["out_sample"]["max_drawdown"],
            "oos_sharpe": m["out_sample"]["sharpe"], "oos_calmar": m["out_sample"]["calmar"],
            "oos_trade_count": m["out_sample"]["trade_count"],
        })
    gate = judge_gate(main_metrics, diag_rows)
    summary = pd.DataFrame([{"period": p, **main_metrics[p]} for p in ["full", "in_sample", "out_sample"]])
    daily = detail["daily"].copy()
    daily["month"] = daily["date"].str.slice(0, 7)
    mret, prev_s, prev_b = [], 1.0, 1.0
    for month, g in daily.groupby("month"):
        last = g.iloc[-1]
        mret.append({"month": month, "strategy_return": float(last["nav"] / prev_s - 1.0),
                     "benchmark_return": float(last["benchmark_nav"] / prev_b - 1.0)})
        prev_s, prev_b = float(last["nav"]), float(last["benchmark_nav"])
    miss_df = pd.DataFrame(missing)
    extra = [
        {"field": "master_conflict", "code": "*", "range": str(int(static["master_conflict"].fillna(0).sum())),
         "impact": "名称一览同一标准化代码多条的代码数；已按 list_date 最大保留"},
        {"field": "adj_factor_conflict", "code": "*", "range": str(int(detail["adj_conflict"])),
         "impact": "后复权收盘与未复权*因子相对误差>1e-6 的行数；信号仍用后复权收盘"},
        {"field": "dividend_missing", "code": "*", "range": str(0 if detail["div_flags"].empty else len(detail["div_flags"])),
         "impact": "持仓日因子跳变但未计入分红的次数"},
    ]
    miss_df = pd.concat([miss_df, pd.DataFrame(extra)], ignore_index=True)
    summary.to_csv(OUT_DIR / "summary.csv", index=False)
    daily.drop(columns=["month"], errors="ignore").to_csv(OUT_DIR / "daily_nav.csv", index=False)
    detail["rebalance"].to_csv(OUT_DIR / "rebalance.csv", index=False)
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
    print(pd.DataFrame(diag_rows).to_string(index=False))
    print(json.dumps(gate, ensure_ascii=False, indent=2))
    print("wrote", OUT_DIR)


if __name__ == "__main__":
    main()
