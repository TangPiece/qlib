#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ETF-MACD-ADX-ATR-010：日频 MACD 金叉 + ADX + ATR 回测。

只做历史研究回测。Paper=NO，Live=NO。不改参数、不选参。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

import deepseek_etf_ma_cross_v1 as base
import deepseek_etf_dc_atr_v1 as dc
import deepseek_etf_xs_trend_lowvol_v1 as tv

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_ETF_MACD_ADX_ATR_v1")
BT_START = "2015-01-05"
FIRST_TRADE = "2015-01-06"
IS_END = "2019-12-31"
BT_END = "2025-12-31"
EMA_FAST, EMA_SLOW, DEA_N = 12, 26, 9
ADX_N, ATR_N = 14, 14
MA60, MA200 = 60, 200
ATR_PCT_MAX = 0.05
MIN_HOLD, MAX_HOLD_DAYS = 3, 20
TOPN = 5
ATR_MULT = 3.0


def ema_from_first(x, n):
    """EMA：首值取首个有效值，alpha=2/(n+1)。"""
    out = np.full(len(x), np.nan)
    if len(x) == 0:
        return out
    alpha = 2.0 / (n + 1.0)
    out[0] = float(x[0])
    for i in range(1, len(x)):
        out[i] = alpha * float(x[i]) + (1.0 - alpha) * out[i - 1]
    return out


def wilder_smooth(x, n):
    """Wilder 平滑：首值用前 n 个有效值简单平均，序列从索引 1 起算。"""
    out = np.full(len(x), np.nan)
    if len(x) <= n:
        return out
    window = x[1:n + 1]
    if np.isfinite(window).sum() < n:
        return out
    out[n] = float(np.mean(window))
    for i in range(n + 1, len(x)):
        if not np.isfinite(x[i]) or not np.isfinite(out[i - 1]):
            continue
        out[i] = (out[i - 1] * (n - 1) + float(x[i])) / n
    return out


def compute_indicators(panels, codes):
    """计算 MACD、ADX/DI、ATR、MA。DM 与 ATR 使用同一 Wilder 平滑口径。"""
    out = {}
    for code in codes:
        p = panels.get(code)
        if p is None or "high_adj" not in p:
            continue
        valid_idx = np.where(
            p["valid"] & np.isfinite(p["close_adj"]) & (p["close_adj"] > 0)
            & np.isfinite(p["high_adj"]) & np.isfinite(p["low_adj"])
        )[0]
        if len(valid_idx) == 0:
            continue
        closes = p["close_adj"][valid_idx]
        highs = p["high_adj"][valid_idx]
        lows = p["low_adj"][valid_idx]
        ema12 = ema_from_first(closes, EMA_FAST)
        ema26 = ema_from_first(closes, EMA_SLOW)
        dif = ema12 - ema26
        dea = ema_from_first(dif, DEA_N)
        hist = 2.0 * (dif - dea)
        ma60 = tv.sma(closes, MA60)
        ma200 = tv.sma(closes, MA200)
        atr = dc.wilder_atr(highs, lows, closes, ATR_N)
        plus_dm = np.full(len(closes), np.nan)
        minus_dm = np.full(len(closes), np.nan)
        for i in range(1, len(closes)):
            up = highs[i] - highs[i - 1]
            down = lows[i - 1] - lows[i]
            plus_dm[i] = up if (up > down and up > 0) else 0.0
            minus_dm[i] = down if (down > up and down > 0) else 0.0
        sm_plus = wilder_smooth(plus_dm, ADX_N)
        sm_minus = wilder_smooth(minus_dm, ADX_N)
        plus_di = np.full(len(closes), np.nan)
        minus_di = np.full(len(closes), np.nan)
        dx = np.full(len(closes), np.nan)
        for i in range(len(closes)):
            if np.isfinite(atr[i]) and atr[i] > 0 and np.isfinite(sm_plus[i]) and np.isfinite(sm_minus[i]):
                plus_di[i] = 100.0 * sm_plus[i] / atr[i]
                minus_di[i] = 100.0 * sm_minus[i] / atr[i]
                den = plus_di[i] + minus_di[i]
                dx[i] = 0.0 if den == 0 else 100.0 * abs(plus_di[i] - minus_di[i]) / den
        adx = np.full(len(closes), np.nan)
        # ADX 首值：DX 首次可得之后的前 14 个 DX 简单平均
        dx_idx = np.where(np.isfinite(dx))[0]
        if len(dx_idx) >= ADX_N:
            start = int(dx_idx[0])
            first = start + ADX_N - 1
            if first < len(closes) and np.isfinite(dx[start:first + 1]).all():
                adx[first] = float(np.mean(dx[start:first + 1]))
                for i in range(first + 1, len(closes)):
                    if np.isfinite(dx[i]) and np.isfinite(adx[i - 1]):
                        adx[i] = (adx[i - 1] * (ADX_N - 1) + dx[i]) / ADX_N
        sig = {}
        for k, i in enumerate(valid_idx):
            golden = death = 0
            if k >= 1 and np.isfinite(dif[k]) and np.isfinite(dea[k]) and np.isfinite(dif[k - 1]) and np.isfinite(dea[k - 1]):
                if dif[k] > dea[k] and dif[k - 1] <= dea[k - 1]:
                    golden = 1
                if dif[k] < dea[k] and dif[k - 1] >= dea[k - 1]:
                    death = 1
            atr_pct = float(atr[k] / closes[k]) if np.isfinite(atr[k]) and closes[k] > 0 else np.nan
            sig[p["date"][i]] = {
                "close_adj": float(closes[k]),
                "dif": float(dif[k]), "dea": float(dea[k]), "hist": float(hist[k]),
                "golden_cross": golden, "death_cross": death,
                "adx14": float(adx[k]) if np.isfinite(adx[k]) else np.nan,
                "plus_di": float(plus_di[k]) if np.isfinite(plus_di[k]) else np.nan,
                "minus_di": float(minus_di[k]) if np.isfinite(minus_di[k]) else np.nan,
                "atr14": float(atr[k]) if np.isfinite(atr[k]) else np.nan,
                "atr_pct": atr_pct,
                "ma60": float(ma60[k]) if np.isfinite(ma60[k]) else np.nan,
                "ma200": float(ma200[k]) if np.isfinite(ma200[k]) else np.nan,
            }
        out[code] = sig
    return out


def run_backtest(adx_th, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, dump_detail):
    static_map = static.set_index("ts_code").to_dict(orient="index")
    tradable_codes = [c for c, rec in static_map.items() if not rec.get("static_exclude")]
    indicators = compute_indicators(panels, tradable_codes)
    mkt, _ = dc.hs300_ma200(calendar, hs300)

    cash = base.INIT_CASH
    holdings, pending_sell, last_close = {}, {}, {}
    nav_rows, trade_rows, pos_rows, sig_rows, uni_rows = [], [], [], [], []
    missing_div_flags = []
    trade_id = 0
    equity_by_date = {BT_START: cash}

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

    def hold_days(entry, date):
        return cal_idx[date] - cal_idx[entry]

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
        record_trade(
            signal_date=signal_date, exec_date=date, code=code,
            name=static_map.get(code, {}).get("name", code), side="SELL", reason=reason,
            rank=h.get("rank", np.nan), adx14=h.get("adx14", np.nan), plus_di=h.get("plus_di", np.nan),
            minus_di=h.get("minus_di", np.nan), atr_pct=h.get("atr_pct", np.nan), hist=h.get("hist", np.nan),
            holding_days=hold_days(h["entry_date"], date),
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

    def screen_close(date, collect):
        """收盘后筛选宇宙、买入候选和持仓卖出信号。"""
        mkt_on = bool(mkt.get(date, False))
        buy_cands, sell_now = [], {}
        for code, rec in static_map.items():
            reason = rec.get("static_exclude") or ""
            p = panels.get(code)
            listed_days = base.listed_market_days(first_valid.get(code), date, cal_idx)
            a60 = amt60.get(code, {}).get(date, np.nan)
            vcnt = valid_cnt.get(code, {}).get(date, 0)
            t_valid = bool(p is not None and date in p["imap"] and base.is_valid_bar(p, p["imap"][date]))
            if t_valid:
                last_close[code] = float(p["close"][p["imap"][date]])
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
            ind = (indicators.get(code) or {}).get(date, {})
            buy_sig = sell_sig = 0
            if (
                elig and mkt_on and ind.get("golden_cross") == 1
                and np.isfinite(ind.get("adx14", np.nan)) and ind["adx14"] > adx_th
                and np.isfinite(ind.get("plus_di", np.nan)) and np.isfinite(ind.get("minus_di", np.nan))
                and ind["plus_di"] > ind["minus_di"]
                and np.isfinite(ind.get("close_adj", np.nan)) and np.isfinite(ind.get("ma200", np.nan))
                and ind["close_adj"] > ind["ma200"]
                and np.isfinite(ind.get("atr_pct", np.nan)) and ind["atr_pct"] <= ATR_PCT_MAX
                and code not in holdings
            ):
                buy_sig = 1
                buy_cands.append((
                    -ind["adx14"], ind["atr_pct"], -(a60 if np.isfinite(a60) else -np.inf), code,
                    ind["adx14"], ind["plus_di"], ind["minus_di"], ind["atr_pct"], ind["hist"], a60,
                ))
            if code in holdings and t_valid:
                h = holdings[code]
                c = ind.get("close_adj", np.nan)
                if np.isfinite(c):
                    prev_h = h.get("highest_close", np.nan)
                    h["highest_close"] = c if not np.isfinite(prev_h) else max(prev_h, c)
                hd = hold_days(h["entry_date"], date)
                reasons = []
                if hd >= MIN_HOLD:
                    if ind.get("death_cross") == 1:
                        reasons.append("macd_death")
                    if np.isfinite(c) and np.isfinite(ind.get("ma60", np.nan)) and c < ind["ma60"]:
                        reasons.append("below_ma60")
                    atr = ind.get("atr14", np.nan)
                    if np.isfinite(c) and np.isfinite(atr) and np.isfinite(h.get("highest_close", np.nan)):
                        if c <= h["highest_close"] - ATR_MULT * atr:
                            reasons.append("atr_trail")
                    if hd >= MAX_HOLD_DAYS:
                        reasons.append("max_hold")
                    if np.isfinite(a60) and a60 < base.AMT_TH:
                        reasons.append("amt60_exit")
                if reasons:
                    sell_sig = 1
                    sell_now[code] = "|".join(reasons)
            if collect:
                uni_rows.append({
                    "date": date, "code": code, "listed_market_days": listed_days,
                    "amt60": a60, "eligible": int(elig), "exclude_reason": reason,
                })
                if elig or code in holdings or buy_sig or sell_sig:
                    sig_rows.append({
                        "date": date, "code": code, "close_adj": ind.get("close_adj", np.nan),
                        "dif": ind.get("dif", np.nan), "dea": ind.get("dea", np.nan), "hist": ind.get("hist", np.nan),
                        "golden_cross": ind.get("golden_cross", 0), "death_cross": ind.get("death_cross", 0),
                        "adx14": ind.get("adx14", np.nan), "plus_di": ind.get("plus_di", np.nan),
                        "minus_di": ind.get("minus_di", np.nan), "atr14": ind.get("atr14", np.nan),
                        "atr_pct": ind.get("atr_pct", np.nan), "ma60": ind.get("ma60", np.nan),
                        "ma200": ind.get("ma200", np.nan), "amt60": a60, "market_filter": int(mkt_on),
                        "eligible": int(elig), "buy_signal": buy_sig, "sell_signal": sell_sig,
                    })
        buy_cands.sort()
        ranked = []
        for rank, item in enumerate(buy_cands, start=1):
            ranked.append({
                "code": item[3], "rank": rank, "adx14": item[4], "plus_di": item[5],
                "minus_di": item[6], "atr_pct": item[7], "hist": item[8], "amt60": item[9],
            })
        return ranked, sell_now, mkt_on

    for code, p in panels.items():
        for i, d in enumerate(p["date"]):
            if d > BT_START:
                break
            if base.is_valid_bar(p, i):
                last_close[code] = float(p["close"][i])

    hs0 = float(hs300.loc[BT_START])
    # 2015-01-05 收盘计算信号，当日不交易
    ranked, sell_now, mkt_on = screen_close(BT_START, dump_detail)
    pending_buys = ranked
    pending_buy_sig = BT_START
    nav_rows.append({
        "date": BT_START, "nav": 1.0, "benchmark_nav": 1.0, "cash": cash, "market_value": 0.0,
        "holdings_count": 0, "gross_exposure": 0.0, "drawdown": 0.0, "dividend_cash": 0.0,
        "market_filter": int(mkt_on), "equity": cash,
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
                        rank=holdings[code].get("rank", np.nan), adx14=holdings[code].get("adx14", np.nan),
                        plus_di=holdings[code].get("plus_di", np.nan), minus_di=holdings[code].get("minus_di", np.nan),
                        atr_pct=holdings[code].get("atr_pct", np.nan), hist=holdings[code].get("hist", np.nan),
                        holding_days=np.nan, exec_open_unadj=px if px is not None else np.nan,
                        exec_price_with_slip=np.nan, shares=holdings[code]["shares"], amount=0.0, amount_exec=0.0,
                        amount_unadj_open=0.0, commission=0.0, slippage_cost=0.0, stamp_tax=0.0, cash_after=cash,
                        blocked_flag=1, forced_exit=0, end_exit=0,
                    )
                continue
            sell_shares(code, date, sig_d, reason, px)
            sold_today.add(code)

        # 买入只执行上一信号日候选，失败不顺延
        target_amt = equity_by_date.get(pending_buy_sig, cash) / TOPN
        for info in pending_buys:
            code = info["code"]
            if code in holdings or code in sold_today or len(holdings) >= TOPN:
                continue
            ok, px = try_open_price(code, date, "BUY")
            if not ok:
                if dump_detail:
                    record_trade(
                        signal_date=pending_buy_sig, exec_date=date, code=code,
                        name=static_map.get(code, {}).get("name", code), side="BUY", reason="buy_blocked_or_invalid",
                        rank=info["rank"], adx14=info["adx14"], plus_di=info["plus_di"], minus_di=info["minus_di"],
                        atr_pct=info["atr_pct"], hist=info["hist"], holding_days=np.nan,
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
                "rank": info["rank"], "adx14": info["adx14"], "plus_di": info["plus_di"],
                "minus_di": info["minus_di"], "atr_pct": info["atr_pct"], "hist": info["hist"],
                "highest_close": np.nan,
            }
            record_trade(
                signal_date=pending_buy_sig, exec_date=date, code=code,
                name=static_map.get(code, {}).get("name", code), side="BUY", reason="macd_entry",
                rank=info["rank"], adx14=info["adx14"], plus_di=info["plus_di"], minus_di=info["minus_di"],
                atr_pct=info["atr_pct"], hist=info["hist"], holding_days=0,
                exec_open_unadj=px, exec_price_with_slip=exec_price, shares=int(shares),
                amount=amt, amount_exec=amt, amount_unadj_open=shares * px, commission=comm,
                slippage_cost=shares * abs(exec_price - px), stamp_tax=0.0, cash_after=cash,
                blocked_flag=0, forced_exit=0, end_exit=0,
            )
        pending_buys = []

        dividend_cash = 0.0
        for code, p in panels.items():
            if date in p["imap"] and base.is_valid_bar(p, p["imap"][date]):
                last_close[code] = float(p["close"][p["imap"][date]])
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

        ranked, sell_now, mkt_on = screen_close(date, dump_detail)
        for code, reason in sell_now.items():
            pending_sell[code] = (date, reason)
        # 市场过滤只限制新开仓；已有待卖不因过滤撤销
        pending_buys = ranked if date < BT_END else []
        pending_buy_sig = date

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
    neigh_ok = sum(
        1 for row in diag_rows
        if row["param"] != "12_26_9_14_20_200_60_14_0.05_3_20_5"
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

    print("main adx20...")
    main_metrics, detail = run_backtest(20.0, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, True)
    diag_rows = []
    for th, tag in [
        (20.0, "12_26_9_14_20_200_60_14_0.05_3_20_5"),
        (18.0, "12_26_9_14_18_200_60_14_0.05_3_20_5"),
        (22.0, "12_26_9_14_22_200_60_14_0.05_3_20_5"),
    ]:
        print("diag", tag)
        m = main_metrics if th == 20.0 else run_backtest(th, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, False)[0]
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
        {"field": "dm_smooth", "code": "*", "range": "ADX14",
         "impact": "+DM/-DM 按与 ATR 相同的 Wilder 平滑；规格未另给平滑公式"},
    ]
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
    print(pd.DataFrame(diag_rows).to_string(index=False))
    print(json.dumps(gate, ensure_ascii=False, indent=2))
    print("wrote", OUT_DIR)


if __name__ == "__main__":
    main()
