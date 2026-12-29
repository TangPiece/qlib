#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ETF-XS-MOM-RSI-002：按 DeepSeek 冻结规格执行月度截面动量+RSI 回测。

只做历史研究回测。Paper=NO，Live=NO。不改参数、不选参。
复用上一任务已锁定的代码标准化、宇宙静态过滤、分红、停牌与退市口径。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

import deepseek_etf_ma_cross_v1 as base

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_ETF_XS_MOM_RSI_v1")
WARMUP_START = "2013-01-02"
BT_START = "2015-01-05"
IS_END = "2019-12-31"
BT_END = "2025-12-31"
FIRST_SIGNAL = "2015-01-30"
FIRST_EXEC = "2015-02-02"
RSI_N = 14
RSI_MAX = 70.0
SKIP = 5
TOPN = 5


def wilder_rsi(closes: np.ndarray, n: int = 14) -> np.ndarray:
    """Wilder RSI：首值用前 n 日简单平均涨跌幅，其后递归平滑。"""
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


def month_end_dates(calendar: list[str], start: str, end: str) -> list[str]:
    """每个自然月最后一个 Qlib 交易日。"""
    last = {}
    for d in calendar:
        if d < start or d > end:
            continue
        last[d[:7]] = d
    return [last[k] for k in sorted(last)]


def compute_mom_rsi(panels, codes, mom_lb: int):
    """在每个 ETF 自身有效交易日上计算 MOM 与 RSI14。"""
    need = mom_lb + SKIP  # MOM120 需要 T-125，即至少 126 个有效收盘
    out = {}
    for code in codes:
        p = panels.get(code)
        if p is None:
            continue
        valid_idx = np.where(p["valid"] & np.isfinite(p["close_adj"]) & (p["close_adj"] > 0))[0]
        closes = p["close_adj"][valid_idx]
        rsi = wilder_rsi(closes, RSI_N)
        sig = {}
        for k, i in enumerate(valid_idx):
            d = p["date"][i]
            mom = np.nan
            if k >= need:
                c_skip = closes[k - SKIP]
                c_lb = closes[k - need]
                if c_lb > 0 and np.isfinite(c_skip) and np.isfinite(c_lb):
                    mom = float(c_skip / c_lb - 1.0)
            sig[d] = {
                "mom": mom,
                "rsi14": float(rsi[k]) if np.isfinite(rsi[k]) else np.nan,
                "close_adj": float(closes[k]),
            }
        out[code] = sig
    return out


def run_backtest(mom_lb, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, dump_detail):
    static_map = static.set_index("ts_code").to_dict(orient="index")
    tradable_codes = [c for c, rec in static_map.items() if not rec.get("static_exclude")]
    indicators = compute_mom_rsi(panels, tradable_codes, mom_lb)
    signal_days = set(month_end_dates(calendar, FIRST_SIGNAL, BT_END))
    # 2014-12-31 预热信号作废；2025-12-31 可计算信号但无下一交易日可执行
    exec_of = {}
    for d in sorted(signal_days):
        j = cal_idx[d] + 1
        if j < len(calendar) and calendar[j] <= BT_END:
            exec_of[calendar[j]] = d

    cash = base.INIT_CASH
    holdings = {}
    pending_sell = {}  # code -> signal_date
    last_close = {}
    nav_rows, trade_rows, pos_rows, reb_rows, sig_rows, uni_rows = [], [], [], [], [], []
    missing_div_flags = []
    trade_id = 0

    # 分红事件，口径与上一任务相同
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

    def equity_at_open(date):
        mv = 0.0
        for code, h in holdings.items():
            px = mark_price(code, date, prefer_open=True)
            if np.isfinite(px):
                mv += h["shares"] * px
        return cash + mv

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
            signal_date=signal_date,
            exec_date=date,
            code=code,
            name=static_map.get(code, {}).get("name", code),
            side="SELL",
            reason=reason,
            rank=h.get("rank", np.nan),
            mom120=h.get("mom", np.nan),
            rsi14=h.get("rsi14", np.nan),
            exec_open_unadj=px_raw,
            exec_price_with_slip=exec_price,
            shares=shares,
            amount=amount_exec,
            amount_exec=amount_exec,
            amount_unadj_open=shares * px_raw,
            commission=commission,
            slippage_cost=shares * abs(exec_price - px_raw),
            stamp_tax=0.0,
            cash_after=cash,
            blocked_flag=0,
            forced_exit=forced,
            end_exit=end_exit,
            holding_days=hold_days,
        )
        del holdings[code]
        pending_sell.pop(code, None)
        return True

    def try_open_price(code, date, side):
        """返回 (可成交, 开盘价)。涨跌停/停牌/无行则不可成交。"""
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
        scored = []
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
            if collect:
                uni_rows.append({
                    "date": date,
                    "code": code,
                    "listed_market_days": listed_days,
                    "amt60": a60,
                    "eligible": int(elig),
                    "exclude_reason": reason,
                })
            ind = (indicators.get(code) or {}).get(date, {})
            mom, rsi = ind.get("mom", np.nan), ind.get("rsi14", np.nan)
            target_action = "none"
            if elig and np.isfinite(mom) and np.isfinite(rsi) and mom > 0 and rsi < RSI_MAX:
                scored.append(( -mom, rsi, -(a60 if np.isfinite(a60) else -np.inf), code, mom, rsi, a60))
            if elig:
                eligible.append(code)
            if collect:
                sig_rows.append({
                    "date": date,
                    "code": code,
                    "mom120": mom,
                    "rsi14": rsi,
                    "amt60": a60,
                    "eligible": int(elig),
                    "target_rank": np.nan,
                    "target_action": target_action,
                })
        scored.sort()
        target = []
        rank_map = {}
        for rank, item in enumerate(scored[:TOPN], start=1):
            code = item[3]
            target.append(code)
            rank_map[code] = {
                "rank": rank,
                "mom": item[4],
                "rsi14": item[5],
                "amt60": item[6],
            }
        if collect:
            # 回填目标排名
            idx = {(r["date"], r["code"]): i for i, r in enumerate(sig_rows) if r["date"] == date}
            # 上面逐条 append，直接改最后一段更简单：重建当日
            for r in sig_rows:
                if r["date"] != date:
                    continue
                if r["code"] in rank_map:
                    r["target_rank"] = rank_map[r["code"]]["rank"]
                    r["target_action"] = "hold_or_buy"
                elif r["eligible"] == 1:
                    r["target_action"] = "not_selected"
        return target, rank_map

    # 预热 last_close
    for code, p in panels.items():
        for i, d in enumerate(p["date"]):
            if d > BT_START:
                break
            if base.is_valid_bar(p, i):
                last_close[code] = float(p["close"][i])

    hs0 = float(hs300.loc[BT_START])
    nav_rows.append({
        "date": BT_START, "nav": 1.0, "benchmark_nav": 1.0, "cash": cash, "market_value": 0.0,
        "holdings_count": 0, "gross_exposure": 0.0, "drawdown": 0.0, "dividend_cash": 0.0, "equity": cash,
    })
    peak_nav = 1.0
    bench_prev = 1.0
    target_today_exec = []
    rank_today = {}
    signal_for_exec = None

    bt_dates = [d for d in calendar if BT_START < d <= BT_END]
    for date in bt_dates:
        # 若今日是执行日，装入目标
        if date in exec_of:
            signal_for_exec = exec_of[date]
            target_today_exec, rank_today = screen_day(signal_for_exec, dump_detail)
            # 不在目标中的持仓进入待卖
            for code in list(holdings.keys()):
                if code not in target_today_exec:
                    pending_sell[code] = signal_for_exec

        # 先卖：待卖订单每日尝试，直到成交
        sold_today = set()
        for code in list(pending_sell.keys()):
            if code not in holdings:
                pending_sell.pop(code, None)
                continue
            ok, px = try_open_price(code, date, "SELL")
            if not ok:
                if dump_detail:
                    record_trade(
                        signal_date=pending_sell.get(code), exec_date=date, code=code,
                        name=static_map.get(code, {}).get("name", code), side="SELL", reason="sell_blocked",
                        rank=holdings[code].get("rank", np.nan), mom120=holdings[code].get("mom", np.nan),
                        rsi14=holdings[code].get("rsi14", np.nan), exec_open_unadj=px if px is not None else np.nan,
                        exec_price_with_slip=np.nan, shares=holdings[code]["shares"], amount=0.0, amount_exec=0.0,
                        amount_unadj_open=0.0, commission=0.0, slippage_cost=0.0, stamp_tax=0.0, cash_after=cash,
                        blocked_flag=1, forced_exit=0, end_exit=0, holding_days=np.nan,
                    )
                if dump_detail and date in exec_of:
                    reb_rows.append({
                        "signal_date": exec_of[date], "exec_date": date, "code": code, "target_weight": 0.0,
                        "rank": np.nan, "mom120": np.nan, "rsi14": np.nan, "action": "sell", "blocked_flag": 1,
                    })
                continue
            sell_shares(code, date, pending_sell.get(code), "rebalance_exit", px)
            sold_today.add(code)
            if dump_detail and date in exec_of:
                reb_rows.append({
                    "signal_date": exec_of[date], "exec_date": date, "code": code, "target_weight": 0.0,
                    "rank": np.nan, "mom120": np.nan, "rsi14": np.nan, "action": "sell", "blocked_flag": 0,
                })

        # 买入只在原定执行日进行，失败不顺延
        if date in exec_of:
            for code in target_today_exec:
                info = rank_today[code]
                if code in holdings:
                    if dump_detail:
                        reb_rows.append({
                            "signal_date": exec_of[date], "exec_date": date, "code": code, "target_weight": 0.2,
                            "rank": info["rank"], "mom120": info["mom"], "rsi14": info["rsi14"],
                            "action": "keep", "blocked_flag": 0,
                        })
                    continue
                if code in sold_today:
                    continue
                if len(holdings) >= TOPN:
                    break
                ok, px = try_open_price(code, date, "BUY")
                if not ok:
                    if dump_detail:
                        record_trade(
                            signal_date=exec_of[date], exec_date=date, code=code,
                            name=static_map.get(code, {}).get("name", code), side="BUY", reason="buy_blocked_or_invalid",
                            rank=info["rank"], mom120=info["mom"], rsi14=info["rsi14"],
                            exec_open_unadj=px if px is not None else np.nan, exec_price_with_slip=np.nan,
                            shares=0, amount=0.0, amount_exec=0.0, amount_unadj_open=0.0, commission=0.0,
                            slippage_cost=0.0, stamp_tax=0.0, cash_after=cash, blocked_flag=1,
                            forced_exit=0, end_exit=0, holding_days=np.nan,
                        )
                        reb_rows.append({
                            "signal_date": exec_of[date], "exec_date": date, "code": code, "target_weight": 0.2,
                            "rank": info["rank"], "mom120": info["mom"], "rsi14": info["rsi14"],
                            "action": "buy", "blocked_flag": 1,
                        })
                    continue
                equity = equity_at_open(date)
                target_amt = equity / TOPN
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
                    "shares": int(shares),
                    "entry_date": date,
                    "entry_price": exec_price,
                    "rank": info["rank"],
                    "mom": info["mom"],
                    "rsi14": info["rsi14"],
                }
                record_trade(
                    signal_date=exec_of[date], exec_date=date, code=code,
                    name=static_map.get(code, {}).get("name", code), side="BUY", reason="rebalance_entry",
                    rank=info["rank"], mom120=info["mom"], rsi14=info["rsi14"],
                    exec_open_unadj=px, exec_price_with_slip=exec_price, shares=int(shares),
                    amount=amt, amount_exec=amt, amount_unadj_open=shares * px, commission=comm,
                    slippage_cost=shares * abs(exec_price - px), stamp_tax=0.0, cash_after=cash,
                    blocked_flag=0, forced_exit=0, end_exit=0, holding_days=np.nan,
                )
                if dump_detail:
                    reb_rows.append({
                        "signal_date": exec_of[date], "exec_date": date, "code": code, "target_weight": 0.2,
                        "rank": info["rank"], "mom120": info["mom"], "rsi14": info["rsi14"],
                        "action": "buy", "blocked_flag": 0,
                    })

        # 收盘：更新价格、分红、退市强平、末日强平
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
                px = mark_price(code, date, prefer_open=False)
                if np.isfinite(px) and px > 0:
                    sell_shares(code, date, date, "end_exit", px, end_exit=1)

        mv = 0.0
        for code, h in holdings.items():
            px = last_close.get(code, np.nan)
            if np.isfinite(px):
                mv += h["shares"] * px
        equity = cash + mv
        nav = equity / base.INIT_CASH
        peak_nav = max(peak_nav, nav)
        if date in hs300.index:
            bench = float(hs300.loc[date]) / hs0
        else:
            bench = bench_prev
        bench_prev = bench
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
                })

    # 回测末日若为月末信号日，只记录信号与宇宙，不产生下一交易日成交
    if dump_detail and BT_END in signal_days:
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
        "rebalance": pd.DataFrame(reb_rows), "signals": pd.DataFrame(sig_rows),
        "universe": pd.DataFrame(uni_rows), "div_flags": pd.DataFrame(missing_div_flags),
        "adj_conflict": adj_conflict,
    }
    return metrics, detail


def judge_gate(main_metrics, diag_rows):
    oos, ins, full = main_metrics["out_sample"], main_metrics["in_sample"], main_metrics["full"]
    checks = {
        "oos_ann_return_ge_6pct": bool(oos["ann_return"] >= 0.06),
        "oos_max_drawdown_le_20pct": bool(oos["max_drawdown"] <= 0.20),
        "oos_sharpe_ge_0_7": bool(oos["sharpe"] >= 0.7),
        "oos_calmar_ge_0_3": bool(oos["calmar"] >= 0.3),
        "oos_excess_vs_hs300_ge_0": bool(oos["excess_return_vs_SH000300"] >= 0),
        "oos_round_trips_ge_20": bool(oos["round_trip_count"] >= 20),
        "is_ann_gt_0": bool(ins["ann_return"] > 0),
        "oos_ann_gt_0": bool(oos["ann_return"] > 0),
        "main_nav_end_gt_1": bool(full["nav_end"] > 1),
    }
    neigh_ok = 0
    for row in diag_rows:
        if row["param"] == "120_5_14_70_5":
            continue
        if row["oos_ann_return"] > 0 and row["oos_max_drawdown"] <= 0.25:
            neigh_ok += 1
    checks["neighborhood_at_least_1"] = neigh_ok >= 1
    passed = all(checks.values())
    return {
        "verdict": "历史回测合格" if passed else "不可用于交易",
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
    print("tradable_static", int((static["static_exclude"] == "").sum()))
    panels, first_valid, last_valid, cal_idx, _ = base.build_panels(unadj, adj, calendar, static)
    tradable_codes = static.loc[static["static_exclude"] == "", "ts_code"].tolist()
    print("AMT60...")
    amt60, valid_cnt = base.rolling_amt60(panels, calendar, cal_idx, tradable_codes)

    print("main 120...")
    main_metrics, detail = run_backtest(120, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, True)

    diag_rows = []
    for lb, tag in [(120, "120_5_14_70_5"), (100, "100_5_14_70_5"), (140, "140_5_14_70_5")]:
        print("diag", tag)
        m = main_metrics if lb == 120 else run_backtest(lb, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, False)[0]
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
    detail["rebalance"].to_csv(OUT_DIR / "rebalance.csv", index=False)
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
