#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
对已冻结的商品/黄金 ETF 趋势策略做诊断。

不改信号参数、宇宙、区间和成交时点。
成本压力测试只用于风险披露，不回头选参。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

import deepseek_cta_etf_trend_v1 as bt

OUT_DIR = bt.OUT_DIR
OOS_START, OOS_END = bt.OOS_START, bt.OOS_END
UNIVERSE = bt.UNIVERSE


def _load_outputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """读取已落盘净值/成交，以及未复权日线成交额。"""
    nav = pd.read_csv(OUT_DIR / "daily_nav.csv")
    trades = pd.read_csv(OUT_DIR / "trades.csv")
    nav["date"] = nav["date"].astype(str)
    trades["date"] = trades["date"].astype(str)
    raw, _, _ = bt.load_panel()
    raw["trade_date"] = raw["trade_date"].astype(str)
    return nav, trades, raw


def mdd_raw(nav: pd.DataFrame) -> dict:
    """计算样本外原始精度最大回撤。"""
    prev = nav[nav["date"] < OOS_START]
    oos = nav[(nav["date"] >= OOS_START) & (nav["date"] <= OOS_END)].copy()
    start_equity = float(prev["equity"].iloc[-1])
    eq = oos.set_index("date")["equity"].astype(float)
    # 回撤从窗口内权益路径计算，与主回测一致
    peak = eq.cummax()
    dd = eq / peak - 1.0
    end = str(dd.idxmin())
    start = str(eq.loc[:end].idxmax())
    return {
        "oos_start_equity": start_equity,
        "mdd_raw": float(dd.min()),
        "mdd_start": start,
        "mdd_end": end,
        "peak_equity": float(eq.loc[start]),
        "trough_equity": float(eq.loc[end]),
    }


def dump_mdd_window(nav: pd.DataFrame, trades: pd.DataFrame) -> pd.DataFrame:
    """导出最大回撤区间的成交与当日收盘持仓。"""
    window_nav = nav[(nav["date"] >= "20211019") & (nav["date"] <= "20211231")][
        ["date", "equity", "cash", "position_value", "positions", "signals"]
    ]
    window_nav.to_csv(OUT_DIR / "diag_mdd_window_nav.csv", index=False)
    t = trades[(trades["date"] >= "20211019") & (trades["date"] <= "20211231")].copy()
    # 把当日收盘持仓并到成交行，便于核对回撤来源
    pos_map = window_nav.set_index("date")["positions"].to_dict()
    t["positions"] = t["date"].map(pos_map)
    t.to_csv(OUT_DIR / "diag_mdd_window_trades.csv", index=False)
    return t


def fill_feasibility(trades: pd.DataFrame, raw: pd.DataFrame) -> dict:
    """计算样本外每笔成交额占当日该标的成交额的比例。"""
    oos = trades[(trades["date"] >= OOS_START) & (trades["date"] <= OOS_END)].copy()
    mkt = raw[["ts_code", "trade_date", "amount"]].copy()
    mkt = mkt.rename(columns={"amount": "mkt_amount_raw"})
    mkt["mkt_amount_yuan"] = mkt["mkt_amount_raw"] * bt.AMOUNT_TO_YUAN
    merged = oos.merge(
        mkt,
        left_on=["code", "date"],
        right_on=["ts_code", "trade_date"],
        how="left",
    )
    merged["participation"] = merged["amount"] / merged["mkt_amount_yuan"]
    merged[
        ["date", "code", "action", "amount", "mkt_amount_yuan", "participation"]
    ].to_csv(OUT_DIR / "diag_oos_participation.csv", index=False)
    p = merged["participation"]
    return {
        "n": int(len(merged)),
        "missing_mkt_amount": int(merged["mkt_amount_yuan"].isna().sum()),
        "max": float(p.max()),
        "median": float(p.median()),
        "p95": float(p.quantile(0.95)),
        "mean": float(p.mean()),
    }


def exposure(nav: pd.DataFrame) -> dict:
    """统计样本外持仓个数、单标的权重和现金比例。"""
    oos = nav[(nav["date"] >= OOS_START) & (nav["date"] <= OOS_END)].copy()
    rows = []
    max_w = 0.0
    max_w_date = ""
    max_w_code = ""
    for rec in oos.itertuples(index=False):
        positions = json.loads(rec.positions)
        # 日净值文件没有逐标的收盘价，权重用持仓市值无法直接拆。
        # 这里先记录持仓个数和现金比例；单标的权重在下面用交易日收盘价重算。
        n_held = sum(1 for v in positions.values() if v > 0)
        cash_ratio = float(rec.cash) / float(rec.equity) if rec.equity else 1.0
        rows.append(
            {
                "date": rec.date,
                "equity": rec.equity,
                "cash": rec.cash,
                "position_value": rec.position_value,
                "n_held": n_held,
                "cash_ratio": cash_ratio,
            }
        )
    expo = pd.DataFrame(rows)
    return expo


def exposure_with_weights(nav: pd.DataFrame, raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """用未复权收盘价把样本外每日权重拆到标的。"""
    oos = nav[(nav["date"] >= OOS_START) & (nav["date"] <= OOS_END)].copy()
    px = raw.pivot(index="trade_date", columns="ts_code", values="close")
    rows = []
    for rec in oos.itertuples(index=False):
        positions = json.loads(rec.positions)
        row = {
            "date": rec.date,
            "equity": float(rec.equity),
            "cash": float(rec.cash),
            "position_value": float(rec.position_value),
            "n_held": int(sum(1 for v in positions.values() if v > 0)),
            "cash_ratio": float(rec.cash) / float(rec.equity) if rec.equity else 1.0,
        }
        for code in UNIVERSE:
            shares = int(positions.get(code, 0))
            price = float(px.loc[rec.date, code]) if rec.date in px.index and pd.notna(px.loc[rec.date, code]) else 0.0
            mv = shares * price
            row[f"w_{code}"] = mv / float(rec.equity) if rec.equity else 0.0
            row[f"mv_{code}"] = mv
        rows.append(row)
    expo = pd.DataFrame(rows)
    expo.to_csv(OUT_DIR / "diag_oos_exposure.csv", index=False)
    weight_cols = [f"w_{c}" for c in UNIVERSE]
    stacked = expo[weight_cols]
    max_w = float(stacked.max().max())
    max_pos = stacked.stack().idxmax()
    return expo, {
        "max_single_weight": max_w,
        "max_single_weight_date": str(max_pos[0] and expo.loc[max_pos[0], "date"]),
        "max_single_weight_code": str(max_pos[1]).replace("w_", ""),
        "avg_n_held": float(expo["n_held"].mean()),
        "mean_cash_ratio": float(expo["cash_ratio"].mean()),
        "max_n_held": int(expo["n_held"].max()),
        "pct_days_flat": float((expo["n_held"] == 0).mean()),
    }


def run_cost_stress() -> pd.DataFrame:
    """在冻结信号下分别提高滑点或佣金，只报告样本外指标。"""
    raw, hfq, calendar = bt.load_panel()
    scenarios = [
        ("baseline", 0.0005, 0.0001),
        ("slip_0.10pct", 0.0010, 0.0001),
        ("slip_0.20pct", 0.0020, 0.0001),
        ("commission_0.02pct", 0.0005, 0.0002),
        ("commission_0.03pct", 0.0005, 0.0003),
    ]
    rows = []
    orig_slip, orig_comm = bt.SLIPPAGE, bt.COMMISSION_RATE
    try:
        for name, slip, comm in scenarios:
            bt.SLIPPAGE = slip
            bt.COMMISSION_RATE = comm
            nav, trades = bt.run_backtest(raw, hfq, calendar)
            oos = bt._perf(nav, trades, OOS_START, OOS_END)
            rows.append(
                {
                    "scenario": name,
                    "slippage": slip,
                    "commission": comm,
                    "oos_ann_return": oos["ann_return"],
                    "oos_sharpe": oos["sharpe_rf0"],
                    "oos_max_drawdown": oos["max_drawdown"],
                    "oos_trade_count": oos["trade_count"],
                    "oos_total_return": oos["total_return"],
                    "oos_end_equity": oos["end_equity"],
                }
            )
    finally:
        bt.SLIPPAGE = orig_slip
        bt.COMMISSION_RATE = orig_comm
    df = pd.DataFrame(rows)
    df.to_csv(OUT_DIR / "diag_cost_stress.csv", index=False)
    return df


def main() -> None:
    nav, trades, raw = _load_outputs()
    mdd = mdd_raw(nav)
    mdd_trades = dump_mdd_window(nav, trades)
    part = fill_feasibility(trades, raw)
    expo, expo_sum = exposure_with_weights(nav, raw)
    # 修正 max_single_weight 的日期：stack idxmax 第一维是行号
    weight_cols = [f"w_{c}" for c in UNIVERSE]
    stacked = expo[weight_cols]
    idx = stacked.stack().idxmax()
    expo_sum["max_single_weight_date"] = str(expo.loc[idx[0], "date"])
    expo_sum["max_single_weight_code"] = str(idx[1]).replace("w_", "")
    stress = run_cost_stress()

    oos_nav = nav[(nav["date"] >= OOS_START) & (nav["date"] <= OOS_END)][
        ["date", "equity", "cash", "position_value", "positions", "signals"]
    ]
    oos_nav.to_csv(OUT_DIR / "oos_daily_nav.csv", index=False)
    oos_tr = trades[(trades["date"] >= OOS_START) & (trades["date"] <= OOS_END)]
    oos_tr.to_csv(OUT_DIR / "oos_trades.csv", index=False)
    last20 = oos_nav[oos_nav["date"] >= "20260101"].tail(20)
    last20.to_csv(OUT_DIR / "diag_last20_nav.csv", index=False)

    result = {
        "paper": "NO",
        "live": "NO",
        "mdd": mdd,
        "mdd_window_trade_count": int(len(mdd_trades)),
        "participation": part,
        "exposure": expo_sum,
        "cost_stress": stress.to_dict(orient="records"),
    }
    (OUT_DIR / "diag.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("MDD_TRADES")
    print(mdd_trades.to_string(index=False) if len(mdd_trades) else "NONE")
    print("MDD_NAV")
    print(
        nav[(nav["date"] >= "20211019") & (nav["date"] <= "20211231")][
            ["date", "equity", "cash", "position_value", "positions", "signals"]
        ].to_string(index=False)
    )
    print("LAST20")
    print(last20.to_string(index=False))
    print("STRESS")
    print(stress.to_string(index=False))


if __name__ == "__main__":
    main()
