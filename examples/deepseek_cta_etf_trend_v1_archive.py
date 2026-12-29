#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
冻结 CTA 策略的归档与一致性复核。

只复算、不调参。Paper=NO，Live=NO。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

import deepseek_cta_etf_trend_v1 as bt

OUT = bt.OUT_DIR
UNIVERSE = bt.UNIVERSE
OOS_START, OOS_END = bt.OOS_START, bt.OOS_END


def sha256(path: Path) -> str:
    """计算文件 SHA256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def file_summary(path: Path, date_col: str = "date") -> dict:
    """汇总行数、日期范围、缺失和重复。"""
    df = pd.read_csv(path)
    miss = {c: int(df[c].isna().sum()) for c in df.columns}
    dup_date = int(df[date_col].duplicated().sum()) if date_col in df.columns else None
    return {
        "file": path.name,
        "rows": int(len(df)),
        "cols": list(df.columns),
        "date_min": str(df[date_col].min()) if date_col in df.columns else None,
        "date_max": str(df[date_col].max()) if date_col in df.columns else None,
        "missing": miss,
        "dup_dates": dup_date,
        "sha256": sha256(path),
    }


def main() -> None:
    nav = pd.read_csv(OUT / "daily_nav.csv")
    trades = pd.read_csv(OUT / "trades.csv")
    expo = pd.read_csv(OUT / "diag_oos_exposure.csv")
    part = pd.read_csv(OUT / "diag_oos_participation.csv")
    stress = pd.read_csv(OUT / "diag_cost_stress.csv")
    nav["date"] = nav["date"].astype(str)
    trades["date"] = trades["date"].astype(str)
    expo["date"] = expo["date"].astype(str)
    part["date"] = part["date"].astype(str)

    oos_nav = nav[(nav["date"] >= OOS_START) & (nav["date"] <= OOS_END)].copy()
    oos_expo = expo.copy()
    a = oos_nav.merge(
        oos_expo[
            [
                "date",
                "n_held",
                "cash_ratio",
                "w_518880.SH",
                "w_159980.SZ",
                "w_159981.SZ",
                "w_159985.SZ",
            ]
        ],
        on="date",
        how="left",
    )
    a = a.rename(
        columns={
            "n_held": "n_positions",
            "w_518880.SH": "weight_518880",
            "w_159980.SZ": "weight_159980",
            "w_159981.SZ": "weight_159981",
            "w_159985.SZ": "weight_159985",
        }
    )
    a_cols = [
        "date",
        "equity",
        "cash",
        "position_value",
        "positions",
        "signals",
        "weight_518880",
        "weight_159980",
        "weight_159981",
        "weight_159985",
        "n_positions",
        "cash_ratio",
    ]
    a = a[a_cols]
    a_path = OUT / "archive_oos_daily_nav.csv"
    a.to_csv(a_path, index=False)

    oos_tr = trades[(trades["date"] >= OOS_START) & (trades["date"] <= OOS_END)].copy()
    b = oos_tr.merge(
        part[["date", "code", "mkt_amount_yuan", "participation"]],
        on=["date", "code"],
        how="left",
    )
    b = b.rename(columns={"mkt_amount_yuan": "market_amount"})
    b_cols = [
        "date",
        "code",
        "signal",
        "action",
        "open",
        "exec_price",
        "shares",
        "amount",
        "commission",
        "slippage_cost",
        "cash_after",
        "equity_after",
        "market_amount",
        "participation",
    ]
    b = b[b_cols]
    b_path = OUT / "archive_oos_trades.csv"
    b.to_csv(b_path, index=False)

    c = a[(a["date"] >= "20211019") & (a["date"] <= "20211231")][
        [
            "date",
            "equity",
            "cash",
            "position_value",
            "positions",
            "signals",
            "weight_518880",
            "weight_159980",
            "weight_159981",
            "weight_159985",
        ]
    ]
    c_path = OUT / "archive_mdd_window.csv"
    c.to_csv(c_path, index=False)

    # 指标复算：直接调用主回测绩效函数，避免两套公式
    nav_full = pd.read_csv(OUT / "daily_nav.csv")
    trades_full = pd.read_csv(OUT / "trades.csv")
    # _perf 需要 positions_detail / close_detail；从 daily_nav 重建
    raw, _, _ = bt.load_panel()
    raw["trade_date"] = raw["trade_date"].astype(str)
    px = raw.pivot(index="trade_date", columns="ts_code", values="close")
    nav_full["date"] = nav_full["date"].astype(str)
    trades_full["date"] = trades_full["date"].astype(str)
    nav_full["positions_detail"] = nav_full["positions"]
    close_detail = []
    for d in nav_full["date"]:
        close_detail.append(
            json.dumps(
                {code: (None if d not in px.index or pd.isna(px.loc[d, code]) else float(px.loc[d, code])) for code in UNIVERSE},
                ensure_ascii=False,
            )
        )
    nav_full["close_detail"] = close_detail
    oos_perf = bt._perf(nav_full, trades_full, OOS_START, OOS_END)

    # 校验
    eq_err = float((a["cash"] + a["position_value"] - a["equity"]).abs().max())
    checks = {
        "A_rows": int(len(a)) == 1440,
        "A_date_range": str(a["date"].min()) == "20210104" and str(a["date"].max()) == "20261211",
        "A_cash_plus_pos": eq_err < 0.01,
        "A_no_dup_dates": int(a["date"].duplicated().sum()) == 0,
        "A_first_equity": abs(float(nav[nav["date"] < OOS_START]["equity"].iloc[-1]) - 1305679.32) < 0.01,
        "A_last_equity": abs(float(a["equity"].iloc[-1]) - 2264797.36) < 0.01,
        "B_rows": int(len(b)) == 95,
        "B_buy_sell": int((b["action"] == "BUY").sum()) == 46 and int((b["action"] == "SELL").sum()) == 49,
        "B_commission": abs(float(b["commission"].sum()) - 4066.88) < 0.01,
        "B_slippage": abs(float(b["slippage_cost"].sum()) - 20334.88) < 0.01,
        "B_no_dup_key": int(b.duplicated(["date", "code", "action"]).sum()) == 0,
        "B_part_max": abs(float(b["participation"].max()) - 0.05833529568481254) < 1e-12,
        "C_peak": abs(float(c["equity"].iloc[0]) - 1764913.0789605305) < 1e-6,
        "C_trough": abs(float(c["equity"].iloc[-1]) - 1412105.4748754809) < 1e-6,
        "D_ann": abs(oos_perf["ann_return"] - 0.101181) < 5e-7,
        "D_sharpe": abs(oos_perf["sharpe_rf0"] - 0.845343) < 5e-7,
        "D_mdd": abs(oos_perf["max_drawdown"] - (-0.19990083834204486)) < 1e-15,
        "D_trades": int(oos_perf["trade_count"]) == 95,
        "D_win_rate": abs(oos_perf["win_rate"] - 0.530612) < 5e-7,
        "D_payoff": abs(oos_perf["payoff_ratio"] - 3.7795) < 5e-5,
    }

    # MDD 原始值用窗口路径再算一遍
    eq = c.set_index("date")["equity"].astype(float)
    # 回撤窗口从峰值日开始，cummax 即峰值
    mdd_win = float((eq / eq.cummax() - 1.0).min())
    checks["C_mdd_raw"] = abs(mdd_win - (-0.19990083834204486)) < 1e-15

    d_path = OUT / "archive_oos_metrics.json"
    d_obj = {
        "ann_return": oos_perf["ann_return"],
        "sharpe_rf0": oos_perf["sharpe_rf0"],
        "max_drawdown": oos_perf["max_drawdown"],
        "trade_count": oos_perf["trade_count"],
        "win_rate": oos_perf["win_rate"],
        "payoff_ratio": oos_perf["payoff_ratio"],
        "closed_trades": oos_perf["closed_trades"],
        "total_return": oos_perf["total_return"],
        "end_equity": oos_perf["end_equity"],
        "start_equity": oos_perf["start_equity"],
    }
    d_path.write_text(json.dumps(d_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    e_path = OUT / "archive_cost_stress.csv"
    stress.to_csv(e_path, index=False)

    summaries = [
        file_summary(a_path),
        file_summary(b_path),
        file_summary(c_path),
        {
            "file": d_path.name,
            "sha256": sha256(d_path),
            "rows": 1,
        },
        file_summary(e_path, date_col="scenario"),
    ]

    all_pass = all(checks.values())
    result = {
        "paper": "NO",
        "live": "NO",
        "archive_status": "归档一致" if all_pass else "归档不一致",
        "eq_identity_max_abs_err": eq_err,
        "mdd_window_raw": mdd_win,
        "checks": checks,
        "metrics": d_obj,
        "files": summaries,
        "stress": stress.to_dict(orient="records"),
        "A_head": a.head(3).to_dict(orient="records"),
        "A_tail": a.tail(3).to_dict(orient="records"),
        "B_head": b.head(3).to_dict(orient="records"),
        "B_tail": b.tail(3).to_dict(orient="records"),
    }
    (OUT / "archive_check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    failed = [k for k, v in checks.items() if not v]
    print("FAILED", failed)
    print("OOS_PERF", json.dumps(d_obj, ensure_ascii=False))
    print("B_commission", float(b["commission"].sum()), "B_slip", float(b["slippage_cost"].sum()))
    print("first_oos_prev_equity", float(nav[nav["date"] < OOS_START]["equity"].iloc[-1]))
    print("A_first_day_equity", float(a["equity"].iloc[0]), "A_last", float(a["equity"].iloc[-1]))


if __name__ == "__main__":
    main()
