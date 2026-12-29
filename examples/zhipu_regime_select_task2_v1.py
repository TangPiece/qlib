#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""智谱任务2：样本内框架持仓重放（M5 关闭）。

周度选择策略后，按被选策略已落盘成交与持仓做缩放重放。
不改单策略参数。Paper=NO，Live=NO。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

ETF_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据")
ROOT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output")
DIAG = ROOT / "Zhipu_REGIME_SELECT_DIAG_v1"
OUT_DIR = DIAG

STRATS = {
    "S001": ROOT / "DeepSeek_ETF_MA_Cross_v1",
    "S002": ROOT / "DeepSeek_ETF_XS_MOM_RSI_v1",
    "S003": ROOT / "DeepSeek_ETF_DC_ATR_v1",
    "S004": ROOT / "DeepSeek_ETF_BB_RSI2_v1",
    "S005": ROOT / "DeepSeek_ETF_XS_TREND_LOWVOL_v1",
    "S006": ROOT / "DeepSeek_ETF_REGIME_TREND_v1",
    "S007": ROOT / "DeepSeek_ETF_XS_RISKADJ_MOM_v1",
    "S008": ROOT / "DeepSeek_ETF_QUARTER_TREND_v1",
    "S009": ROOT / "DeepSeek_ETF_BROAD_TREND_LOWVOL_v1",
    "S010": ROOT / "DeepSeek_ETF_MACD_ADX_ATR_v1",
    "S012": ROOT / "DeepSeek_ETF_XS_TREND_VOLTARGET_v1",
}

INIT_CASH = 10_000_000.0
LOT = 100
COMM_RATE = 0.0003
COMM_MIN = 5.0
SLIP = 0.001
IS_START, IS_END = "2015-01-05", "2019-12-31"


def ymd(x) -> str:
    ts = pd.to_datetime(str(x), errors="coerce")
    if pd.isna(ts):
        s = str(x).replace("-", "")[:8]
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 else ""
    return ts.strftime("%Y-%m-%d")


def load_bars() -> pd.DataFrame:
    parts = []
    for fn in ["ETF日线_2010-2025_快上车整理.parquet", "ETF日线_2026_快上车整理.parquet"]:
        df = pd.read_parquet(
            ETF_ROOT / "日线数据" / fn,
            columns=["ts_code", "trade_date", "open", "close", "vol"],
        )
        parts.append(df)
    raw = pd.concat(parts, ignore_index=True)
    raw["date"] = raw["trade_date"].map(ymd)
    return raw


def load_strategy_books() -> dict:
    """读取各策略日净值、收盘持仓与有效成交。"""
    books = {}
    for sid, folder in STRATS.items():
        nav = pd.read_csv(folder / "daily_nav.csv")
        nav["date"] = nav["date"].map(ymd)
        nav = nav.set_index("date")
        pos = pd.read_csv(folder / "positions.csv")
        pos["date"] = pos["date"].map(ymd)
        trades = pd.read_csv(folder / "trades.csv")
        date_col = "trade_date" if "trade_date" in trades.columns else "exec_date"
        trades["date"] = trades[date_col].map(ymd)
        if "blocked_flag" in trades.columns:
            trades = trades[trades["blocked_flag"].fillna(0).astype(int) == 0]
        trades = trades[trades["shares"].fillna(0) > 0]
        books[sid] = {"nav": nav, "pos": pos, "trades": trades}
    return books


def period_metrics(nav: pd.Series, start: str, end: str) -> dict:
    nav = nav.sort_index()
    dates = [d for d in nav.index if start < d <= end]
    nav_start = float(nav.loc[start])
    nav_end = float(nav.loc[end])
    rets = []
    prev = nav_start
    for d in dates:
        cur = float(nav.loc[d])
        rets.append(cur / prev - 1.0)
        prev = cur
    r = np.array(rets, dtype=float)
    n = len(r)
    ann = (nav_end / nav_start) ** (252.0 / n) - 1.0 if n > 0 and nav_start > 0 else np.nan
    sharpe = float((np.mean(r) / np.std(r, ddof=1)) * np.sqrt(252)) if n > 1 and np.std(r, ddof=1) > 0 else np.nan
    path = [nav_start] + [float(nav.loc[d]) for d in dates]
    peak = path[0]
    mdd = 0.0
    for v in path:
        peak = max(peak, v)
        mdd = max(mdd, 1.0 - v / peak if peak > 0 else 0.0)
    yearly = {}
    # 日历年：上一年末到当年末
    years = sorted({d[:4] for d in nav.index if start <= d <= end})
    prev_d = start
    for y in years:
        yd = [d for d in nav.index if d.startswith(y) and d <= end]
        if not yd:
            continue
        last = yd[-1]
        yearly[y] = float(nav.loc[last] / nav.loc[prev_d] - 1.0)
        prev_d = last
    return {
        "ann_return": ann,
        "sharpe": sharpe,
        "max_drawdown": mdd,
        "nav_start": nav_start,
        "nav_end": nav_end,
        "N": n,
        "yearly": yearly,
    }


def commission(amount: float) -> float:
    return max(amount * COMM_RATE, COMM_MIN) if amount > 0 else 0.0


def main() -> None:
    regime = pd.read_csv(DIAG / "regime_daily.csv")
    regime["date"] = regime["date"].map(ymd)
    cmd_map = dict(zip(regime["date"], regime["cmd_m5off"]))
    calendar = [d for d in regime["date"].tolist() if IS_START <= d <= IS_END]
    # 每周最后一个交易日为判断日
    week_last = {}
    for d in calendar:
        week_last[pd.Timestamp(d).strftime("%G-%V")] = d
    judge_days = set(week_last.values())
    exec_of = {}
    for i, d in enumerate(calendar[:-1]):
        if d in judge_days:
            exec_of[calendar[i + 1]] = d

    print("load books and bars...")
    books = load_strategy_books()
    bars = load_bars()
    bars = bars[bars["date"].isin(set(calendar) | {IS_START})]
    bar_ix = bars.set_index(["ts_code", "date"])

    def px(code, date, field):
        key = (code, date)
        if key not in bar_ix.index:
            return np.nan
        row = bar_ix.loc[key]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[0]
        v = float(row[field]) if pd.notna(row[field]) else np.nan
        vol = float(row["vol"]) if pd.notna(row["vol"]) else 0.0
        if field == "open" and (not np.isfinite(v) or v <= 0 or vol <= 0):
            return np.nan
        return v

    cash = INIT_CASH
    holdings = {}  # code -> shares
    last_close = {}
    selected = "CASH"
    nav_rows = []
    trade_rows = []

    def equity_close(date):
        mv = 0.0
        for code, sh in holdings.items():
            c = px(code, date, "close")
            if np.isfinite(c) and c > 0:
                last_close[code] = c
            p = last_close.get(code, np.nan)
            if np.isfinite(p):
                mv += sh * p
        return cash + mv, mv

    def sell_all(date, reason):
        nonlocal cash
        for code in list(holdings.keys()):
            op = px(code, date, "open")
            if not np.isfinite(op):
                continue
            sh = holdings[code]
            exec_px = op * (1.0 - SLIP)
            amt = sh * exec_px
            comm = commission(amt)
            cash += amt - comm
            trade_rows.append(
                {
                    "date": date,
                    "code": code,
                    "side": "SELL",
                    "shares": sh,
                    "reason": reason,
                    "selected": selected,
                }
            )
            del holdings[code]

    def buy_targets(date, targets, reason):
        """targets: code -> target shares。先卖后买由调用方保证。"""
        nonlocal cash
        equity_open = cash
        for code, sh in holdings.items():
            op = px(code, date, "open")
            p = op if np.isfinite(op) else last_close.get(code, np.nan)
            if np.isfinite(p):
                equity_open += sh * p
        # 先处理需要减仓的
        for code, tgt in list(targets.items()):
            cur = holdings.get(code, 0)
            if tgt < cur:
                op = px(code, date, "open")
                if not np.isfinite(op):
                    continue
                sh = cur - tgt
                exec_px = op * (1.0 - SLIP)
                amt = sh * exec_px
                comm = commission(amt)
                cash += amt - comm
                if tgt <= 0:
                    holdings.pop(code, None)
                else:
                    holdings[code] = tgt
                trade_rows.append(
                    {"date": date, "code": code, "side": "SELL", "shares": sh, "reason": reason, "selected": selected}
                )
        for code, tgt in targets.items():
            cur = holdings.get(code, 0)
            if tgt <= cur:
                continue
            op = px(code, date, "open")
            if not np.isfinite(op):
                continue
            need = tgt - cur
            exec_px = op * (1.0 + SLIP)
            # 现金约束下向下取整手
            max_sh = math.floor(cash / (exec_px * LOT)) * LOT
            sh = min(need, max_sh)
            while sh >= LOT:
                amt = sh * exec_px
                comm = commission(amt)
                if amt + comm <= cash + 1e-9:
                    break
                sh -= LOT
            if sh < LOT:
                continue
            amt = sh * exec_px
            comm = commission(amt)
            cash -= amt + comm
            holdings[code] = cur + sh
            trade_rows.append(
                {"date": date, "code": code, "side": "BUY", "shares": sh, "reason": reason, "selected": selected}
            )

    def target_from_positions(sid, date, equity):
        pos = books[sid]["pos"]
        sub = pos[pos["date"] == date]
        nav = books[sid]["nav"]
        if date not in nav.index or sub.empty:
            return {}
        # S012 日净值文件没有 equity 列，用 nav * 初始资金还原
        y_eq = float(nav.loc[date, "equity"]) if "equity" in nav.columns else float(nav.loc[date, "nav"]) * INIT_CASH
        scale = equity / y_eq if y_eq > 0 else 0.0
        out = {}
        for r in sub.itertuples(index=False):
            sh = int(math.floor(float(r.shares) * scale / LOT) * LOT)
            if sh >= LOT:
                out[r.code] = sh
        return out

    # 2015-01-05 收盘净值=1，空仓
    nav_rows.append({"date": IS_START, "nav": 1.0, "cash": cash, "equity": cash, "selected": "CASH", "cmd": "CASH"})

    for date in calendar[1:]:
        # 开盘：若今日是执行日，按上一判断日指令切换
        if date in exec_of:
            t = exec_of[date]
            new_cmd = cmd_map.get(t, "CASH")
            # 无论指令是否变化，执行日都按该指令对齐目标持仓
            sell_all(date, "weekly_switch_or_align")
            selected = new_cmd
            if selected != "CASH":
                eq = cash
                targets = target_from_positions(selected, t, eq)
                buy_targets(date, targets, "adopt_selected_positions")
        elif selected != "CASH":
            # 非切换日：按被选策略当日成交给缩放重放
            y_nav = books[selected]["nav"]
            prev = calendar[calendar.index(date) - 1]
            if prev in y_nav.index:
                y_eq_prev = float(y_nav.loc[prev, "equity"]) if "equity" in y_nav.columns else float(y_nav.loc[prev, "nav"]) * INIT_CASH  # 无 equity 列时用净值还原
                fw_eq_prev, _ = equity_close(prev)
                scale = fw_eq_prev / y_eq_prev if y_eq_prev > 0 else 0.0
                tr = books[selected]["trades"]
                day_tr = tr[tr["date"] == date]
                # 先卖后买
                for side in ["SELL", "BUY"]:
                    sub = day_tr[day_tr["side"] == side]
                    for r in sub.itertuples(index=False):
                        code = r.code
                        raw_sh = int(math.floor(float(r.shares) * scale / LOT) * LOT)
                        if side == "SELL":
                            have = holdings.get(code, 0)
                            sh = min(have, max(raw_sh, 0))
                            # 若原策略卖出后该代码空仓，则清掉框架对应持仓
                            pos_today = books[selected]["pos"]
                            still = pos_today[(pos_today["date"] == date) & (pos_today["code"] == code)]
                            if still.empty:
                                sh = have
                            if sh < LOT:
                                continue
                            op = px(code, date, "open")
                            if not np.isfinite(op):
                                continue
                            exec_px = op * (1.0 - SLIP)
                            amt = sh * exec_px
                            comm = commission(amt)
                            cash += amt - comm
                            left = have - sh
                            if left >= LOT:
                                holdings[code] = left
                            else:
                                holdings.pop(code, None)
                            trade_rows.append(
                                {
                                    "date": date,
                                    "code": code,
                                    "side": "SELL",
                                    "shares": sh,
                                    "reason": "follow_selected",
                                    "selected": selected,
                                }
                            )
                        else:
                            if raw_sh < LOT:
                                continue
                            op = px(code, date, "open")
                            if not np.isfinite(op):
                                continue
                            exec_px = op * (1.0 + SLIP)
                            sh = raw_sh
                            while sh >= LOT:
                                amt = sh * exec_px
                                comm = commission(amt)
                                if amt + comm <= cash + 1e-9:
                                    break
                                sh -= LOT
                            if sh < LOT:
                                continue
                            amt = sh * exec_px
                            comm = commission(amt)
                            cash -= amt + comm
                            holdings[code] = holdings.get(code, 0) + sh
                            trade_rows.append(
                                {
                                    "date": date,
                                    "code": code,
                                    "side": "BUY",
                                    "shares": sh,
                                    "reason": "follow_selected",
                                    "selected": selected,
                                }
                            )

        eq, mv = equity_close(date)
        nav_rows.append(
            {
                "date": date,
                "nav": eq / INIT_CASH,
                "cash": cash,
                "equity": eq,
                "market_value": mv,
                "selected": selected,
                "cmd": selected,
                "holdings_count": len(holdings),
            }
        )

    daily = pd.DataFrame(nav_rows)
    trades = pd.DataFrame(trade_rows)
    nav = daily.set_index("date")["nav"]
    metrics = period_metrics(nav, IS_START, IS_END)
    daily.to_csv(OUT_DIR / "task2_daily_nav.csv", index=False)
    trades.to_csv(OUT_DIR / "task2_trades.csv", index=False)
    (OUT_DIR / "task2_metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=False, indent=2, default=float))
    print("trades", len(trades), "end_nav", float(nav.iloc[-1]), "cash_min", float(daily.cash.min()))
    print("selected counts\n", daily.selected.value_counts().to_string())


if __name__ == "__main__":
    main()
