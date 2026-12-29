#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""智谱任务3/4：S005/S008/S003 只读稳固性诊断。

不改单策略参数。3.4 仅改滑点执行假设并写到独立目录。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output")
OUT = ROOT / "Zhipu_REGIME_SELECT_DIAG_v1"
S005 = ROOT / "DeepSeek_ETF_XS_TREND_LOWVOL_v1"
S008 = ROOT / "DeepSeek_ETF_QUARTER_TREND_v1"
S003 = ROOT / "DeepSeek_ETF_DC_ATR_v1"
ETF_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据")
BT_START, IS_END, BT_END = "2015-01-05", "2019-12-31", "2025-12-31"
OOS_START = "2020-01-02"


def ymd(x) -> str:
    ts = pd.to_datetime(str(x), errors="coerce")
    if pd.isna(ts):
        s = str(x).replace("-", "")[:8]
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 else str(x)
    return ts.strftime("%Y-%m-%d")


def pair_round_trips(trades: pd.DataFrame) -> pd.DataFrame:
    """同一代码 FIFO 配对往返，净盈亏扣佣金。"""
    filled = trades.copy()
    if "blocked_flag" in filled.columns:
        filled = filled[(filled["blocked_flag"].fillna(0).astype(int) == 0) & (filled["shares"].fillna(0) > 0)]
    date_col = "trade_date" if "trade_date" in filled.columns else "exec_date"
    filled["date"] = filled[date_col].map(ymd)
    rows = []
    opens = defaultdict(list)
    sort_cols = ["date"] + (["trade_id"] if "trade_id" in filled.columns else [])
    for r in filled.sort_values(sort_cols).itertuples(index=False):
        if r.side == "BUY":
            opens[r.code].append(r)
        elif r.side == "SELL" and opens[r.code]:
            b = opens[r.code].pop(0)
            buy_cost = float(b.shares) * float(b.exec_price_with_slip) + float(b.commission)
            sell_net = float(r.shares) * float(r.exec_price_with_slip) - float(r.commission) - float(getattr(r, "stamp_tax", 0.0) or 0.0)
            pnl = sell_net - buy_cost
            hold = getattr(r, "holding_days", np.nan)
            rows.append(
                {
                    "code": r.code,
                    "entry_date": b.date,
                    "exit_date": r.date,
                    "pnl": pnl,
                    "rt_return": pnl / buy_cost if buy_cost else np.nan,
                    "holding_days": hold,
                }
            )
    return pd.DataFrame(rows)


def yearly_nav_returns(nav: pd.DataFrame) -> dict:
    nav = nav.copy()
    nav["date"] = nav["date"].map(ymd)
    s = nav.set_index("date")["nav"].astype(float)
    out = {}
    years = sorted({d[:4] for d in s.index})
    prev = BT_START
    for y in years:
        yd = [d for d in s.index if d.startswith(y)]
        if not yd:
            continue
        last = yd[-1]
        if prev in s.index and last in s.index:
            out[y] = float(s.loc[last] / s.loc[prev] - 1.0)
        prev = last
    return out


def load_adj_close() -> pd.DataFrame:
    parts = []
    for fn in ["ETF日线_2010-2025_快上车整理.parquet", "ETF日线_2026_快上车整理.parquet"]:
        df = pd.read_parquet(ETF_ROOT / "ETF后复权/日线" / fn, columns=["ts_code", "trade_date", "close"])
        parts.append(df)
    adj = pd.concat(parts, ignore_index=True)
    adj["date"] = adj["trade_date"].map(ymd)
    return adj


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    trades = pd.read_csv(S005 / "trades.csv")
    nav = pd.read_csv(S005 / "daily_nav.csv")
    nav["date"] = nav["date"].map(ymd)
    pos = pd.read_csv(S005 / "positions.csv")
    pos["date"] = pos["date"].map(ymd)
    rts = pair_round_trips(trades)

    wins = rts[rts["pnl"] > 0]
    losses = rts[rts["pnl"] < 0]
    total_net = float(rts["pnl"].sum())
    total_profit = float(wins["pnl"].sum()) if len(wins) else 0.0
    total_loss = float(losses["pnl"].sum()) if len(losses) else 0.0
    top5_win = float(wins.nlargest(5, "pnl")["pnl"].sum()) if len(wins) else 0.0
    top5_loss = float(losses.nsmallest(5, "pnl")["pnl"].sum()) if len(losses) else 0.0
    t31 = {
        "round_trips": int(len(rts)),
        "win_rate": float((rts["pnl"] > 0).mean()) if len(rts) else np.nan,
        "avg_win": float(wins["pnl"].mean()) if len(wins) else np.nan,
        "avg_loss": float(losses["pnl"].mean()) if len(losses) else np.nan,
        "payoff_ratio": float(wins["pnl"].mean() / abs(losses["pnl"].mean())) if len(wins) and len(losses) else np.nan,
        "total_net_pnl": total_net,
        "top5_win_pnl": top5_win,
        "top5_win_share_of_total_net": (top5_win / total_net) if total_net else np.nan,
        "top5_loss_pnl": top5_loss,
        "top5_loss_share_of_total_loss": (top5_loss / total_loss) if total_loss else np.nan,
        "avg_holding_days": float(rts["holding_days"].mean()) if len(rts) and rts["holding_days"].notna().any() else np.nan,
    }

    # 3.2 持仓只数分布
    nav["year"] = nav["date"].str.slice(0, 4)
    rows_32 = []
    for y, g in nav.groupby("year"):
        rec = {"year": y, "days": int(len(g)), "empty_ratio": float((g["holdings_count"] == 0).mean())}
        for k in range(0, 6):
            rec[f"days_hold_{k}"] = int((g["holdings_count"] == k).sum())
        rows_32.append(rec)
    df32 = pd.DataFrame(rows_32)
    empty_ratio_full = float((nav["holdings_count"] == 0).mean())

    # 3.3 入场前 20 日收益
    adj = load_adj_close()
    buys = trades.copy()
    if "blocked_flag" in buys.columns:
        buys = buys[(buys["blocked_flag"].fillna(0).astype(int) == 0) & (buys["side"] == "BUY") & (buys["shares"] > 0)]
    date_col = "trade_date" if "trade_date" in buys.columns else "exec_date"
    buys["date"] = buys[date_col].map(ymd)
    prets = []
    for r in buys.itertuples(index=False):
        s = adj[adj["ts_code"] == r.code].sort_values("date")
        hist = s[s["date"] < r.date]
        if len(hist) < 21:
            continue
        c1 = float(hist.iloc[-1]["close"])
        c0 = float(hist.iloc[-21]["close"])
        if c0 > 0 and c1 > 0:
            prets.append(c1 / c0 - 1.0)
    prets = np.array(prets, dtype=float)
    t33 = {
        "n_buys_with_20d": int(len(prets)),
        "median": float(np.median(prets)) if len(prets) else np.nan,
        "p25": float(np.quantile(prets, 0.25)) if len(prets) else np.nan,
        "p75": float(np.quantile(prets, 0.75)) if len(prets) else np.nan,
        "share_gt_15pct": float((prets > 0.15).mean()) if len(prets) else np.nan,
    }

    yearly = yearly_nav_returns(nav)
    pos_years = [y for y, v in yearly.items() if v > 0]
    oos_years = {y: v for y, v in yearly.items() if y >= "2020"}
    oos_pos = [y for y, v in oos_years.items() if v > 0]
    oos_neg = [y for y, v in oos_years.items() if v < 0]

    # 月度调仓重合度：用每月最后持仓代码集合
    nav["month"] = nav["date"].str.slice(0, 7)
    month_holds = {}
    for m, g in nav.groupby("month"):
        last = g.iloc[-1]["date"]
        codes = set(pos.loc[pos["date"] == last, "code"].astype(str))
        month_holds[m] = codes
    months = sorted(month_holds)
    rows_35 = []
    for y in sorted({m[:4] for m in months}):
        ym = [m for m in months if m.startswith(y)]
        jacs = []
        rebals = 0
        for i, m in enumerate(ym):
            if i == 0:
                continue
            a, b = month_holds[ym[i - 1]], month_holds[m]
            if a or b:
                rebals += 1
                jacs.append(len(a & b) / len(a | b) if (a | b) else 1.0)
        rows_35.append(
            {
                "year": y,
                "year_return": yearly.get(y, np.nan),
                "positive": int(yearly.get(y, 0) > 0),
                "rebalance_pairs": rebals,
                "jaccard_mean": float(np.mean(jacs)) if jacs else np.nan,
            }
        )
    df35 = pd.DataFrame(rows_35)

    # 3.6 每年末持仓
    rows_36 = []
    for y, g in nav.groupby("year"):
        last = g.iloc[-1]["date"]
        p = pos[pos["date"] == last]
        if p.empty:
            rows_36.append({"year": y, "date": last, "n_holdings": 0, "top_weight": 0.0, "top_code": ""})
        else:
            i = p["weight"].astype(float).idxmax()
            rows_36.append(
                {
                    "year": y,
                    "date": last,
                    "n_holdings": int(len(p)),
                    "top_weight": float(p.loc[i, "weight"]),
                    "top_code": str(p.loc[i, "code"]),
                }
            )
    df36 = pd.DataFrame(rows_36)

    # 4.1 S008 季度
    nav8 = pd.read_csv(S008 / "daily_nav.csv")
    nav8["date"] = nav8["date"].map(ymd)
    nav8["quarter"] = pd.to_datetime(nav8["date"]).dt.to_period("Q").astype(str)
    qrows = []
    prev_nav = 1.0
    prev_date = BT_START
    s8 = nav8.set_index("date")
    for q, g in nav8.groupby("quarter"):
        last = g.iloc[-1]["date"]
        ret = float(s8.loc[last, "nav"] / prev_nav - 1.0)
        empty_days = int((g["holdings_count"] == 0).sum())
        qrows.append(
            {
                "quarter": q,
                "end_date": last,
                "quarter_return": ret,
                "empty_days": empty_days,
                "days": int(len(g)),
                "held_any": int((g["holdings_count"] > 0).any()),
            }
        )
        prev_nav = float(s8.loc[last, "nav"])
        prev_date = last
    df41 = pd.DataFrame(qrows)
    oos_q = df41[df41["end_date"] >= OOS_START]
    oos_pos_q = oos_q[oos_q["quarter_return"] > 0]

    # 4.2 S003 年度持仓天数
    nav3 = pd.read_csv(S003 / "daily_nav.csv")
    nav3["date"] = nav3["date"].map(ymd)
    y3 = yearly_nav_returns(nav3)
    rows_42 = []
    nav3["year"] = nav3["date"].str.slice(0, 4)
    for y, g in nav3.groupby("year"):
        rows_42.append(
            {
                "year": y,
                "year_return": y3.get(y, np.nan),
                "holding_days": int((g["holdings_count"] > 0).sum()),
                "empty_days": int((g["holdings_count"] == 0).sum()),
            }
        )
    df42 = pd.DataFrame(rows_42)

    df32.to_csv(OUT / "task3_2_holdings_by_year.csv", index=False)
    df35.to_csv(OUT / "task3_5_yearly.csv", index=False)
    df36.to_csv(OUT / "task3_6_yearend.csv", index=False)
    df41.to_csv(OUT / "task4_1_s008_quarter.csv", index=False)
    df42.to_csv(OUT / "task4_2_s003_year.csv", index=False)
    rts.to_csv(OUT / "task3_1_round_trips.csv", index=False)

    payload = {
        "paper": "NO",
        "live": "NO",
        "task3_1": t31,
        "task3_2_empty_ratio_full": empty_ratio_full,
        "task3_3": t33,
        "task3_5_positive_years": pos_years,
        "task3_5_oos_positive_years": oos_pos,
        "task3_5_oos_negative_years": oos_neg,
        "task3_5_yearly": yearly,
        "task4_1_oos_positive_quarters": int(len(oos_pos_q)),
        "task4_1_oos_quarters": int(len(oos_q)),
        "task4_1_oos_positive_quarter_list": oos_pos_q["quarter"].tolist(),
        "task4_2_yearly": y3,
        "task3_4": "pending",
    }
    (OUT / "task34_partial.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=float))
    print(df32.to_string(index=False))
    print(df35.to_string(index=False))
    print(df36.to_string(index=False))
    print(df42.to_string(index=False))


if __name__ == "__main__":
    main()
