#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ETF-XS-TREND-VOLTARGET-012：月度趋势截面 + 组合波动率目标。

只做历史研究回测。Paper=NO，Live=NO。不改参数、不选参。
宇宙与趋势筛选沿用已锁定月度口径；新增 VOL20 / VOL_SCALAR。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

import deepseek_etf_ma_cross_v1 as base
import deepseek_etf_dc_atr_v1 as dc
import deepseek_etf_xs_mom_rsi_v1 as mom
import deepseek_etf_xs_trend_lowvol_v1 as s005

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_ETF_XS_TREND_VOLTARGET_v1")
BT_START = "2015-01-05"
IS_END = "2019-12-31"
BT_END = "2025-12-31"
FIRST_SIGNAL = "2015-01-30"
FIRST_EXEC = "2015-02-02"
ATR_PCT_MAX = 0.05
TOPN = 5
VOL_WIN = 20
MAIN_VOL_TARGET = 0.12


def build_adj_close(panels):
    """按代码缓存有效日后复权收盘，供 VOL20 按市场日取值。"""
    out = {}
    for code, p in panels.items():
        rec = {}
        if p is None or "close_adj" not in p:
            out[code] = rec
            continue
        for i, d in enumerate(p["date"]):
            if base.is_valid_bar(p, i) and np.isfinite(p["close_adj"][i]) and p["close_adj"][i] > 0:
                rec[d] = float(p["close_adj"][i])
        out[code] = rec
    return out


def realized_vol20(target, signal_date, calendar, cal_idx, adj_close):
    """用 T 日目标组合固定回溯含 T 的 20 个市场日等权收益，计算年化波动。"""
    if len(target) < 2:
        return np.nan
    idx = cal_idx.get(signal_date)
    if idx is None or idx < VOL_WIN:
        return np.nan
    port = []
    for j in range(idx - VOL_WIN + 1, idx + 1):
        d = calendar[j]
        d_prev = calendar[j - 1]
        rs = []
        for code in target:
            px = adj_close.get(code, {})
            c1, c0 = px.get(d), px.get(d_prev)
            # 任一端无有效收盘则该 ETF 当日收益缺失，不填充
            if c1 is None or c0 is None or c0 <= 0:
                continue
            rs.append(c1 / c0 - 1.0)
        if len(rs) < 2:
            continue
        port.append(float(np.mean(rs)))
    if len(port) < VOL_WIN:
        return np.nan
    vol = float(np.std(np.array(port, dtype=float), ddof=1) * math.sqrt(252))
    return vol


def scalar_and_gross(target, mkt_on, vol20, vol_target):
    """按锁定规则给出 vol_scalar 与 target_gross_exposure。"""
    if (not mkt_on) or (not target):
        return 1.0, 0.0
    if (not np.isfinite(vol20)) or vol20 <= 0:
        return 1.0, 1.0
    scalar = min(1.0, vol_target / vol20)
    return float(scalar), float(scalar)


def run_backtest(vol_target, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, adj_close, dump_detail):
    """执行单组 VOL_TARGET 回测；dump_detail 仅主参数打开。"""
    static_map = static.set_index("ts_code").to_dict(orient="index")
    tradable_codes = [c for c, rec in static_map.items() if not rec.get("static_exclude")]
    indicators = s005.compute_indicators(panels, tradable_codes, 60)
    mkt, _ = dc.hs300_ma200(calendar, hs300)
    signal_days = set(mom.month_end_dates(calendar, FIRST_SIGNAL, BT_END))
    exec_of = {}
    for d in sorted(signal_days):
        j = cal_idx[d] + 1
        if j < len(calendar) and calendar[j] <= BT_END:
            exec_of[calendar[j]] = d

    cash = base.INIT_CASH
    holdings = {}
    pending_sell = {}
    last_close = {}
    nav_rows, trade_rows, pos_rows, sig_rows, uni_rows, reb_rows = [], [], [], [], [], []
    missing_div_flags = []
    vol20_missing = 0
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
            rank=h.get("rank", np.nan), mom60=h.get("mom60", np.nan), atr_pct=h.get("atr_pct", np.nan),
            amt60=h.get("amt60", np.nan), target_gross_exposure=h.get("target_gross", np.nan),
            vol_scalar=h.get("vol_scalar", np.nan), exec_open_unadj=px_raw, exec_price_with_slip=exec_price,
            shares=shares, amount=amount_exec, amount_exec=amount_exec, amount_unadj_open=shares * px_raw,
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
        mkt_on = bool(mkt.get(date, False))
        scored = []
        day_sig = []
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
            ma50 = ind.get("ma50", np.nan)
            ma200 = ind.get("ma200", np.nan)
            momv = ind.get("mom60", np.nan)
            atr14 = ind.get("atr14", np.nan)
            atr_pct = ind.get("atr_pct", np.nan)
            if (
                elig and mkt_on and np.isfinite(close_adj) and np.isfinite(ma50) and np.isfinite(ma200)
                and np.isfinite(momv) and np.isfinite(atr_pct)
                and close_adj > ma200 and ma50 > ma200 and momv > 0 and atr_pct <= ATR_PCT_MAX
            ):
                scored.append((-momv, atr_pct, -(a60 if np.isfinite(a60) else -np.inf), code, momv, atr_pct, a60))
            if collect:
                uni_rows.append({
                    "date": date, "code": code, "listed_market_days": listed_days,
                    "amt60": a60, "eligible": int(elig), "exclude_reason": reason,
                })
                row = {
                    "date": date, "code": code, "close_adj": close_adj, "ma50": ma50, "ma200": ma200,
                    "mom60": momv, "atr14": atr14, "atr_pct": atr_pct, "amt60": a60,
                    "market_filter": int(mkt_on), "eligible": int(elig),
                    "target_rank": np.nan, "target_action": "none",
                }
                sig_rows.append(row)
                day_sig.append(row)
        scored.sort()
        target, rank_map = [], {}
        for rank, item in enumerate(scored[:TOPN], start=1):
            code = item[3]
            target.append(code)
            rank_map[code] = {"rank": rank, "mom60": item[4], "atr_pct": item[5], "amt60": item[6]}
        if collect:
            for r in day_sig:
                if r["code"] in rank_map:
                    r["target_rank"] = rank_map[r["code"]]["rank"]
                    r["target_action"] = "hold_or_buy"
                elif r["eligible"] == 1:
                    r["target_action"] = "not_selected"
        vol20 = realized_vol20(target, date, calendar, cal_idx, adj_close)
        scalar, gross = scalar_and_gross(target, mkt_on, vol20, vol_target)
        return target, rank_map, mkt_on, vol20, scalar, gross

    for code, p in panels.items():
        for i, d in enumerate(p["date"]):
            if d > BT_START:
                break
            if base.is_valid_bar(p, i):
                last_close[code] = float(p["close"][i])

    hs0 = float(hs300.loc[BT_START])
    # 首个执行日前目标仓位为 0，波动与系数记 NA
    active_gross, active_vol, active_scalar = 0.0, np.nan, np.nan
    nav_rows.append({
        "date": BT_START, "nav": 1.0, "benchmark_nav": 1.0, "cash": cash, "market_value": 0.0,
        "holdings_count": 0, "gross_exposure": 0.0, "drawdown": 0.0, "dividend_cash": 0.0,
        "market_filter": int(bool(mkt.get(BT_START, False))), "equity": cash,
        "target_gross_exposure": active_gross, "realized_vol20": active_vol, "vol_scalar": active_scalar,
    })
    peak_nav = 1.0
    bench_prev = 1.0
    target_today, rank_today = [], {}
    equity_by_date = {BT_START: cash}
    signal_cache = {}

    for date in [d for d in calendar if BT_START < d <= BT_END]:
        if date in exec_of:
            sig_d = exec_of[date]
            target_today, rank_today, mkt_on, vol20, scalar, gross = screen_day(sig_d, dump_detail)
            signal_cache[sig_d] = (target_today, rank_today, mkt_on, vol20, scalar, gross)
            if dump_detail and target_today and (not np.isfinite(vol20)):
                vol20_missing += 1
            # 新目标从执行日开盘起生效
            active_gross, active_vol, active_scalar = gross, vol20, scalar
            for code in list(holdings.keys()):
                if code not in target_today:
                    pending_sell[code] = sig_d

        sold_today = set()
        blocked_sell = set()
        for code in list(pending_sell.keys()):
            if code not in holdings:
                pending_sell.pop(code, None)
                continue
            ok, px = try_open_price(code, date, "SELL")
            if not ok:
                blocked_sell.add(code)
                if dump_detail:
                    record_trade(
                        signal_date=pending_sell.get(code), exec_date=date, code=code,
                        name=static_map.get(code, {}).get("name", code), side="SELL", reason="sell_blocked",
                        rank=holdings[code].get("rank", np.nan), mom60=holdings[code].get("mom60", np.nan),
                        atr_pct=holdings[code].get("atr_pct", np.nan), amt60=holdings[code].get("amt60", np.nan),
                        target_gross_exposure=active_gross, vol_scalar=active_scalar,
                        exec_open_unadj=px if px is not None else np.nan, exec_price_with_slip=np.nan,
                        shares=holdings[code]["shares"], amount=0.0, amount_exec=0.0, amount_unadj_open=0.0,
                        commission=0.0, slippage_cost=0.0, stamp_tax=0.0, cash_after=cash,
                        blocked_flag=1, forced_exit=0, end_exit=0, holding_days=np.nan,
                    )
                continue
            sell_shares(code, date, pending_sell.get(code), "rebalance_exit", px)
            sold_today.add(code)

        blocked_buy = set()
        bought_today = set()
        if date in exec_of:
            sig_d = exec_of[date]
            # 单只目标金额 = 信号日收盘总资产 * VOL_SCALAR / 5
            target_amt = equity_by_date.get(sig_d, equity_close) * active_scalar / TOPN
            for code in target_today:
                info = rank_today[code]
                if code in holdings or code in sold_today:
                    continue
                if len(holdings) >= TOPN:
                    break
                ok, px = try_open_price(code, date, "BUY")
                if not ok:
                    blocked_buy.add(code)
                    if dump_detail:
                        record_trade(
                            signal_date=sig_d, exec_date=date, code=code,
                            name=static_map.get(code, {}).get("name", code), side="BUY", reason="buy_blocked_or_invalid",
                            rank=info["rank"], mom60=info["mom60"], atr_pct=info["atr_pct"], amt60=info["amt60"],
                            target_gross_exposure=active_gross, vol_scalar=active_scalar,
                            exec_open_unadj=px if px is not None else np.nan, exec_price_with_slip=np.nan,
                            shares=0, amount=0.0, amount_exec=0.0, amount_unadj_open=0.0,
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
                    "rank": info["rank"], "mom60": info["mom60"], "atr_pct": info["atr_pct"], "amt60": info["amt60"],
                    "target_gross": active_gross, "vol_scalar": active_scalar,
                }
                bought_today.add(code)
                record_trade(
                    signal_date=sig_d, exec_date=date, code=code,
                    name=static_map.get(code, {}).get("name", code), side="BUY", reason="rebalance_entry",
                    rank=info["rank"], mom60=info["mom60"], atr_pct=info["atr_pct"], amt60=info["amt60"],
                    target_gross_exposure=active_gross, vol_scalar=active_scalar,
                    exec_open_unadj=px, exec_price_with_slip=exec_price, shares=int(shares),
                    amount=amt, amount_exec=amt, amount_unadj_open=shares * px, commission=comm,
                    slippage_cost=shares * abs(exec_price - px), stamp_tax=0.0, cash_after=cash,
                    blocked_flag=0, forced_exit=0, end_exit=0, holding_days=np.nan,
                )

            if dump_detail:
                tw = (active_scalar / TOPN) if target_today else 0.0
                for code in target_today:
                    info = rank_today[code]
                    if code in blocked_buy:
                        action, blocked = "buy", 1
                    elif code in bought_today:
                        action, blocked = "buy", 0
                    else:
                        action, blocked = "hold", 0
                    reb_rows.append({
                        "signal_date": sig_d, "exec_date": date, "code": code, "target_weight": tw,
                        "rank": info["rank"], "mom60": info["mom60"], "atr_pct": info["atr_pct"], "amt60": info["amt60"],
                        "target_gross_exposure": active_gross, "realized_vol20": active_vol, "vol_scalar": active_scalar,
                        "action": action, "blocked_flag": blocked,
                    })
                for code in sorted(sold_today | blocked_sell):
                    reb_rows.append({
                        "signal_date": sig_d, "exec_date": date, "code": code, "target_weight": 0.0,
                        "rank": np.nan, "mom60": np.nan, "atr_pct": np.nan, "amt60": np.nan,
                        "target_gross_exposure": active_gross, "realized_vol20": active_vol, "vol_scalar": active_scalar,
                        "action": "sell", "blocked_flag": int(code in blocked_sell),
                    })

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
        equity_by_date[date] = equity
        nav = equity / base.INIT_CASH
        peak_nav = max(peak_nav, nav)
        bench = float(hs300.loc[date]) / hs0 if date in hs300.index else bench_prev
        bench_prev = bench
        nav_rows.append({
            "date": date, "nav": nav, "benchmark_nav": bench, "cash": cash, "market_value": mv,
            "holdings_count": len(holdings), "gross_exposure": mv / equity if equity else 0.0,
            "drawdown": 1.0 - nav / peak_nav if peak_nav > 0 else 0.0,
            "dividend_cash": dividend_cash, "market_filter": int(bool(mkt.get(date, False))), "equity": equity,
            "target_gross_exposure": active_gross, "realized_vol20": active_vol, "vol_scalar": active_scalar,
        })
        if dump_detail:
            for code, h in holdings.items():
                px = last_close.get(code, np.nan)
                mv_i = h["shares"] * px if np.isfinite(px) else np.nan
                pos_rows.append({
                    "date": date, "code": code, "shares": h["shares"], "close_unadj": px,
                    "market_value": mv_i, "weight": mv_i / equity if equity else np.nan,
                    "entry_date": h["entry_date"], "entry_price": h["entry_price"],
                })

    if dump_detail and BT_END in signal_days and BT_END not in signal_cache:
        screen_day(BT_END, True)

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
        "rebalance": pd.DataFrame(reb_rows),
        "div_flags": pd.DataFrame(missing_div_flags), "adj_conflict": adj_conflict,
        "vol20_missing": vol20_missing,
    }
    return metrics, detail


def judge_gate(main_metrics, diag_rows):
    """按事前门槛判定；邻域不参与选参。"""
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
        if abs(float(row["vol_target"]) - MAIN_VOL_TARGET) < 1e-12:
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
    print("attach adj ohlc...")
    dc.attach_adj_ohlc(panels, dc.load_adj_ohlc(set(calendar)))
    tradable_codes = static.loc[static["static_exclude"] == "", "ts_code"].tolist()
    print("AMT60...")
    amt60, valid_cnt = base.rolling_amt60(panels, calendar, cal_idx, tradable_codes)
    print("adj close cache...")
    adj_close = build_adj_close(panels)

    print("main 0.12...")
    main_metrics, detail = run_backtest(
        MAIN_VOL_TARGET, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, adj_close, True
    )
    diag_rows = []
    for vt in (0.12, 0.10, 0.15):
        print("diag", vt)
        m = main_metrics if abs(vt - MAIN_VOL_TARGET) < 1e-12 else run_backtest(
            vt, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, adj_close, False
        )[0]
        diag_rows.append({
            "param": f"50_200_60_14_0.05_5_{vt:.2f}_20",
            "vol_target": vt,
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
    extra.append({"field": "vol20_missing", "code": "*", "range": str(detail["vol20_missing"]),
                  "impact": "目标组合非空但 VOL20 缺失、VOL_SCALAR 取 1 的信号日数"})
    miss_df = pd.concat([miss_df, pd.DataFrame(extra)], ignore_index=True)

    trade_cols = [
        "trade_id", "signal_date", "exec_date", "code", "name", "side", "reason", "rank", "mom60", "atr_pct", "amt60",
        "target_gross_exposure", "vol_scalar", "exec_open_unadj", "exec_price_with_slip", "shares", "amount_exec",
        "commission", "slippage_cost", "cash_after", "blocked_flag", "forced_exit", "end_exit",
    ]
    nav_cols = [
        "date", "nav", "benchmark_nav", "cash", "market_value", "holdings_count", "gross_exposure", "drawdown",
        "dividend_cash", "market_filter", "target_gross_exposure", "realized_vol20", "vol_scalar",
    ]
    summary.to_csv(OUT_DIR / "summary.csv", index=False)
    daily[nav_cols].to_csv(OUT_DIR / "daily_nav.csv", index=False)
    detail["rebalance"].to_csv(OUT_DIR / "rebalance.csv", index=False)
    trades = detail["trades"]
    if trades.empty:
        pd.DataFrame(columns=trade_cols).to_csv(OUT_DIR / "trades.csv", index=False)
    else:
        trades[trade_cols].to_csv(OUT_DIR / "trades.csv", index=False)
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
