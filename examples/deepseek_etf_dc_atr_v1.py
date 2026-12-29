#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ETF-DC-ATR-003：Donchian 突破 + MA200 + ATR 跟踪止损回测。

只做历史研究回测。Paper=NO，Live=NO。不改参数、不选参。
宇宙、成本、分红、停牌、退市口径沿用前序已锁定规则。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

import deepseek_etf_ma_cross_v1 as base

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_ETF_DC_ATR_v1")
BT_START = "2015-01-05"
FIRST_TRADE = "2015-01-06"
IS_END = "2019-12-31"
BT_END = "2025-12-31"
MA_N = 200
DC_LOW_N = 10
ATR_N = 14
RSI_N = 14
RSI_MAX = 75.0
ATR_MULT = 3.0
TOPN = 5


def load_adj_ohlc(calendar_set):
    """加载后复权 OHLC，供指标计算。"""
    parts = []
    for fn in ["ETF日线_2010-2025_快上车整理.parquet", "ETF日线_2026_快上车整理.parquet"]:
        df = pd.read_parquet(
            base.ETF_ROOT / "ETF后复权/日线" / fn,
            columns=["ts_code", "trade_date", "open", "high", "low", "close"],
        )
        parts.append(df)
    adj = pd.concat(parts, ignore_index=True)
    raw = adj["ts_code"].astype(str)
    cmap = {c: base.standardize_code(c) for c in raw.unique()}
    adj["ts_code"] = raw.map(cmap)
    adj = adj.dropna(subset=["ts_code"])
    adj["date"] = base.ymd_series_to_iso(adj["trade_date"])
    adj = adj[adj["date"].isin(calendar_set)].copy()
    adj = adj.drop_duplicates(["ts_code", "date"], keep="last")
    return adj.rename(columns={"open": "open_adj", "high": "high_adj", "low": "low_adj", "close": "close_adj_ohlc"})


def attach_adj_ohlc(panels, adj):
    """把后复权高低收写入已有 panel。"""
    for code, g in adj.groupby("ts_code", sort=False):
        p = panels.get(code)
        if p is None:
            continue
        g = g.set_index("date")
        n = len(p["date"])
        hi = np.full(n, np.nan)
        lo = np.full(n, np.nan)
        cl = np.full(n, np.nan)
        for i, d in enumerate(p["date"]):
            if d in g.index:
                row = g.loc[d]
                if isinstance(row, pd.DataFrame):
                    row = row.iloc[-1]
                hi[i] = float(row["high_adj"]) if np.isfinite(row["high_adj"]) else np.nan
                lo[i] = float(row["low_adj"]) if np.isfinite(row["low_adj"]) else np.nan
                cl[i] = float(row["close_adj_ohlc"]) if np.isfinite(row["close_adj_ohlc"]) else np.nan
        p["high_adj"] = hi
        p["low_adj"] = lo
        # 指标收盘优先用后复权 OHLC 的 close，缺失则沿用已有 close_adj
        merged_close = np.where(np.isfinite(cl) & (cl > 0), cl, p["close_adj"])
        p["close_adj"] = merged_close
    return panels


def wilder_rsi(closes, n=14):
    out = np.full(len(closes), np.nan)
    if len(closes) < n + 1:
        return out
    delta = np.diff(closes)
    gains = np.clip(delta, 0.0, None)
    losses = np.clip(-delta, 0.0, None)
    avg_gain = float(gains[:n].mean())
    avg_loss = float(losses[:n].mean())
    out[n] = 100.0 if avg_loss == 0 else 100.0 * avg_gain / (avg_gain + avg_loss)
    for i in range(n, len(delta)):
        avg_gain = (avg_gain * (n - 1) + float(gains[i])) / n
        avg_loss = (avg_loss * (n - 1) + float(losses[i])) / n
        out[i + 1] = 100.0 if avg_loss == 0 else 100.0 * avg_gain / (avg_gain + avg_loss)
    return out


def wilder_atr(high, low, close, n=14):
    """ATR：TR 用前一日后复权收盘；首值前 n 个 TR 简单平均。"""
    m = len(close)
    atr = np.full(m, np.nan)
    if m < n + 1:
        return atr
    tr = np.full(m, np.nan)
    for i in range(1, m):
        if not (np.isfinite(high[i]) and np.isfinite(low[i]) and np.isfinite(close[i]) and np.isfinite(close[i - 1])):
            continue
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
    # 前 n 个有效 TR：索引 1..n
    window = tr[1:n + 1]
    if np.isfinite(window).sum() < n:
        return atr
    atr[n] = float(np.mean(window))
    for i in range(n + 1, m):
        if not np.isfinite(tr[i]) or not np.isfinite(atr[i - 1]):
            continue
        atr[i] = (atr[i - 1] * (n - 1) + tr[i]) / n
    return atr


def compute_indicators(panels, codes, dc_high_n):
    out = {}
    for code in codes:
        p = panels.get(code)
        if p is None or "high_adj" not in p:
            continue
        valid_idx = np.where(
            p["valid"]
            & np.isfinite(p["close_adj"]) & (p["close_adj"] > 0)
            & np.isfinite(p["high_adj"]) & np.isfinite(p["low_adj"])
        )[0]
        closes = p["close_adj"][valid_idx]
        highs = p["high_adj"][valid_idx]
        lows = p["low_adj"][valid_idx]
        rsi = wilder_rsi(closes, RSI_N)
        atr = wilder_atr(highs, lows, closes, ATR_N)
        ma = np.full(len(closes), np.nan)
        if len(closes) >= MA_N:
            csum = np.cumsum(closes)
            ma[MA_N - 1:] = (csum[MA_N - 1:] - np.concatenate([[0.0], csum[:-MA_N]])) / MA_N
        sig = {}
        for k, i in enumerate(valid_idx):
            dch = np.nan
            dcl = np.nan
            if k >= dc_high_n:
                dch = float(np.max(highs[k - dc_high_n:k]))
            if k >= DC_LOW_N:
                dcl = float(np.min(lows[k - DC_LOW_N:k]))
            sig[p["date"][i]] = {
                "close_adj": float(closes[k]),
                "ma200": float(ma[k]) if np.isfinite(ma[k]) else np.nan,
                "donchian_high20": dch,
                "donchian_low10": dcl,
                "rsi14": float(rsi[k]) if np.isfinite(rsi[k]) else np.nan,
                "atr14": float(atr[k]) if np.isfinite(atr[k]) else np.nan,
            }
        out[code] = sig
    return out


def hs300_ma200(calendar, hs300):
    """SH000300 的 200 个市场交易日均线与市场过滤。"""
    closes = []
    dates = []
    for d in calendar:
        if d in hs300.index:
            dates.append(d)
            closes.append(float(hs300.loc[d]))
    closes = np.array(closes, dtype=float)
    ma = np.full(len(closes), np.nan)
    if len(closes) >= MA_N:
        csum = np.cumsum(closes)
        ma[MA_N - 1:] = (csum[MA_N - 1:] - np.concatenate([[0.0], csum[:-MA_N]])) / MA_N
    mkt = {}
    close_map = {}
    for i, d in enumerate(dates):
        close_map[d] = closes[i]
        if np.isfinite(ma[i]):
            mkt[d] = bool(closes[i] > ma[i])
        else:
            mkt[d] = False
    return mkt, close_map


def run_backtest(dc_high_n, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, dump_detail):
    static_map = static.set_index("ts_code").to_dict(orient="index")
    tradable_codes = [c for c, rec in static_map.items() if not rec.get("static_exclude")]
    indicators = compute_indicators(panels, tradable_codes, dc_high_n)
    mkt, _ = hs300_ma200(calendar, hs300)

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

    def mark_price(code, date, prefer_open=False):
        p = panels.get(code)
        if p is None:
            return last_close.get(code, np.nan)
        i = p["imap"].get(date)
        if i is None:
            return last_close.get(code, np.nan)
        if prefer_open and np.isfinite(p["open"][i]) and p["open"][i] > 0:
            return float(p["open"][i])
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
            rank=h.get("rank", np.nan), breakout=h.get("breakout", np.nan),
            rsi14=h.get("rsi14", np.nan), atr14=h.get("atr14", np.nan), amt60=h.get("amt60", np.nan),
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

    def screen_day(date, collect):
        eligible = []
        buy_cands = []
        sell_now = {}
        mkt_on = bool(mkt.get(date, False))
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
            liq_ok = np.isfinite(a60) and a60 >= base.AMT_TH
            if not reason:
                if listed_days < base.LISTED_MIN:
                    reason = "listed_lt_250"
                elif vcnt < base.AMT_MIN_VALID:
                    reason = "insufficient_valid_days"
                elif not liq_ok:
                    reason = "amt60_lt_threshold"
                elif not t_valid:
                    reason = "t_invalid"
            elig = reason == ""
            if elig:
                eligible.append(code)
            ind = (indicators.get(code) or {}).get(date, {})
            close_adj = ind.get("close_adj", np.nan)
            ma200 = ind.get("ma200", np.nan)
            dch = ind.get("donchian_high20", np.nan)
            dcl = ind.get("donchian_low10", np.nan)
            rsi = ind.get("rsi14", np.nan)
            atr = ind.get("atr14", np.nan)
            buy_sig = 0
            sell_sig = 0
            sell_reason = ""
            if elig and mkt_on and np.isfinite(close_adj) and np.isfinite(dch) and np.isfinite(ma200) and np.isfinite(rsi):
                if close_adj > dch and close_adj > ma200 and rsi < RSI_MAX:
                    buy_sig = 1
                    brk = close_adj / dch - 1.0
                    atr_pct = (atr / close_adj) if np.isfinite(atr) and close_adj > 0 else np.inf
                    buy_cands.append((-brk, atr_pct, -(a60 if np.isfinite(a60) else -np.inf), code, brk, rsi, atr, a60))
            if code in holdings:
                h = holdings[code]
                if t_valid and np.isfinite(close_adj):
                    h["highest_close"] = max(h.get("highest_close", close_adj), close_adj)
                reasons = []
                if np.isfinite(close_adj) and np.isfinite(dcl) and close_adj < dcl:
                    reasons.append("donchian_low10")
                if np.isfinite(close_adj) and np.isfinite(ma200) and close_adj < ma200:
                    reasons.append("below_ma200")
                if np.isfinite(close_adj) and np.isfinite(atr) and np.isfinite(h.get("highest_close", np.nan)):
                    if close_adj <= h["highest_close"] - ATR_MULT * atr:
                        reasons.append("atr_trail")
                if not liq_ok:
                    reasons.append("amt60_fail")
                if reasons:
                    sell_sig = 1
                    sell_reason = "|".join(reasons)
                    sell_now[code] = sell_reason
            if collect:
                uni_rows.append({
                    "date": date, "code": code, "listed_market_days": listed_days,
                    "amt60": a60, "eligible": int(elig), "exclude_reason": reason,
                })
                if elig or code in holdings or buy_sig or sell_sig:
                    sig_rows.append({
                        "date": date, "code": code, "close_adj": close_adj, "ma200": ma200,
                        "donchian_high20": dch, "donchian_low10": dcl, "rsi14": rsi, "atr14": atr,
                        "amt60": a60, "market_filter": int(mkt_on), "eligible": int(elig),
                        "buy_signal": buy_sig, "sell_signal": sell_sig,
                    })
        buy_cands.sort()
        ranked = []
        for rank, item in enumerate(buy_cands, start=1):
            ranked.append({
                "code": item[3], "rank": rank, "breakout": item[4], "rsi14": item[5],
                "atr14": item[6], "amt60": item[7],
            })
        return ranked, sell_now, mkt_on

    for code, p in panels.items():
        for i, d in enumerate(p["date"]):
            if d > BT_START:
                break
            if base.is_valid_bar(p, i):
                last_close[code] = float(p["close"][i])

    hs0 = float(hs300.loc[BT_START])
    ranked_next, sell_next, mkt_start = screen_day(BT_START, dump_detail)
    nav_rows.append({
        "date": BT_START, "nav": 1.0, "benchmark_nav": 1.0, "cash": cash, "market_value": 0.0,
        "holdings_count": 0, "gross_exposure": 0.0, "drawdown": 0.0, "dividend_cash": 0.0,
        "market_filter": int(mkt_start), "equity": cash,
    })
    peak_nav = 1.0
    bench_prev = 1.0
    equity_close = cash

    for date in [d for d in calendar if FIRST_TRADE <= d <= BT_END]:
        signal_date = calendar[cal_idx[date] - 1]
        # 昨日卖出信号进入待卖
        for code, reason in sell_next.items():
            if code in holdings:
                pending_sell[code] = (signal_date, reason)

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
                        rank=holdings[code].get("rank", np.nan), breakout=holdings[code].get("breakout", np.nan),
                        rsi14=holdings[code].get("rsi14", np.nan), atr14=holdings[code].get("atr14", np.nan),
                        amt60=holdings[code].get("amt60", np.nan),
                        exec_open_unadj=px if px is not None else np.nan, exec_price_with_slip=np.nan,
                        shares=holdings[code]["shares"], amount=0.0, amount_exec=0.0, amount_unadj_open=0.0,
                        commission=0.0, slippage_cost=0.0, stamp_tax=0.0, cash_after=cash,
                        blocked_flag=1, forced_exit=0, end_exit=0, holding_days=np.nan,
                    )
                continue
            sell_shares(code, date, sig_d, reason, px)
            sold_today.add(code)

        # 买入：目标金额用信号日收盘总资产 / 5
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
                        rank=item["rank"], breakout=item["breakout"], rsi14=item["rsi14"], atr14=item["atr14"],
                        amt60=item["amt60"], exec_open_unadj=px if px is not None else np.nan,
                        exec_price_with_slip=np.nan, shares=0, amount=0.0, amount_exec=0.0, amount_unadj_open=0.0,
                        commission=0.0, slippage_cost=0.0, stamp_tax=0.0, cash_after=cash,
                        blocked_flag=1, forced_exit=0, end_exit=0, holding_days=np.nan,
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
                "rank": item["rank"], "breakout": item["breakout"], "rsi14": item["rsi14"],
                "atr14": item["atr14"], "amt60": item["amt60"], "highest_close": np.nan,
            }
            record_trade(
                signal_date=signal_date, exec_date=date, code=code,
                name=static_map.get(code, {}).get("name", code), side="BUY", reason="breakout_entry",
                rank=item["rank"], breakout=item["breakout"], rsi14=item["rsi14"], atr14=item["atr14"],
                amt60=item["amt60"], exec_open_unadj=px, exec_price_with_slip=exec_price, shares=int(shares),
                amount=amt, amount_exec=amt, amount_unadj_open=shares * px, commission=comm,
                slippage_cost=shares * abs(exec_price - px), stamp_tax=0.0, cash_after=cash,
                blocked_flag=0, forced_exit=0, end_exit=0, holding_days=np.nan,
            )

        dividend_cash = 0.0
        for code, p in panels.items():
            if date in p["imap"] and base.is_valid_bar(p, p["imap"][date]):
                last_close[code] = float(p["close"][p["imap"][date]])
        for code in list(holdings.keys()):
            ev = div_events.get((code, date))
            if ev:
                div, miss, amb = ev
                if div > 0 and holdings[code]["entry_date"] <= date:
                    # 入场日计入最高收盘；分红要求 entry_date < d，沿用前任务：除权日开盘卖出仍获得，故买入日当天若除权且未卖？买入在开盘，若 entry_date==d 且 d 为除权日，规格：d 日买入不获得
                    pass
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
                px = mark_price(code, date, prefer_open=False)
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
        ranked_next, sell_next, mkt_on = screen_day(date, dump_detail)
        # 入场日收盘计入最高价
        for code, h in holdings.items():
            ind = (indicators.get(code) or {}).get(date)
            if ind and np.isfinite(ind["close_adj"]):
                prev_h = h.get("highest_close", np.nan)
                h["highest_close"] = ind["close_adj"] if not np.isfinite(prev_h) else max(prev_h, ind["close_adj"])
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
        if row["param"] == "20_10_200_3.0_14_75_5":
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
    unadj, adj_close = base.load_bars(set(calendar), missing)
    static = base.classify_static(master, set(unadj["ts_code"].unique()))
    panels, first_valid, last_valid, cal_idx, _ = base.build_panels(unadj, adj_close, calendar, static)
    print("attach adj ohlc...")
    adj_ohlc = load_adj_ohlc(set(calendar))
    attach_adj_ohlc(panels, adj_ohlc)
    tradable_codes = static.loc[static["static_exclude"] == "", "ts_code"].tolist()
    print("AMT60...")
    amt60, valid_cnt = base.rolling_amt60(panels, calendar, cal_idx, tradable_codes)

    print("main 20...")
    main_metrics, detail = run_backtest(20, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, True)
    diag_rows = []
    for n, tag in [(20, "20_10_200_3.0_14_75_5"), (15, "15_10_200_3.0_14_75_5"), (25, "25_10_200_3.0_14_75_5")]:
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
