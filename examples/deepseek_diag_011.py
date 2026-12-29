#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DIAG-011：只读诊断已完成的 10 轮 ETF 回测。

不重跑策略、不调参、不生成交易。Paper=NO，Live=NO。
"""

from __future__ import annotations

import json
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
import pandas as pd

import deepseek_etf_ma_cross_v1 as base

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_DIAG_011")
ROOT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output")
HS_OPEN = Path("/Users/900game/.qlib/qlib_data/cn_data/features/sh000300/open.day.bin")
BT_START, IS_END, BT_END = "2015-01-05", "2019-12-31", "2025-12-31"
KS = (1, 5, 10, 20, 60)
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
}
FREQ = {
    "S001": "daily", "S002": "monthly", "S003": "daily", "S004": "daily", "S005": "monthly",
    "S006": "weekly", "S007": "monthly", "S008": "quarterly", "S009": "monthly", "S010": "daily",
}


def norm(x) -> str:
    if pd.isna(x):
        return ""
    return str(x).strip().lower()


def load_hs_open(calendar):
    arr = np.fromfile(HS_OPEN, dtype="<f4")
    start = int(arr[0])
    vals = arr[1:]
    out = {}
    for i, v in enumerate(vals):
        di = start + i
        if 0 <= di < len(calendar) and np.isfinite(v) and v > 0:
            out[calendar[di]] = float(v)
    return out


def sample_of(date: str) -> str:
    if date <= IS_END:
        return "in_sample"
    return "out_sample"


def extract_buys(sid, folder, missing):
    """按锁定口径提取新增买入信号，同一 signal_date+code 去重。"""
    if sid == "S001":
        sig = pd.read_csv(folder / "signals.csv")
        if "signal_action" not in sig.columns or "eligible" not in sig.columns:
            missing.append({"strategy_id": sid, "file": "signals.csv", "field": "signal_action/eligible",
                            "missing_reason": "主口径字段缺失", "date_range": "", "impact": "无法提取买入信号"})
            return pd.DataFrame(columns=["signal_date", "code"])
        m = (sig["signal_action"].map(norm) == "buy") & (sig["eligible"] == 1)
        out = sig.loc[m, ["date", "code"]].rename(columns={"date": "signal_date"})
        return out.drop_duplicates(["signal_date", "code"])
    if sid in {"S002", "S007", "S008", "S009"}:
        reb = pd.read_csv(folder / "rebalance.csv")
        if "action" not in reb.columns:
            missing.append({"strategy_id": sid, "file": "rebalance.csv", "field": "action",
                            "missing_reason": "主口径字段缺失", "date_range": "", "impact": "无法提取买入信号"})
            return pd.DataFrame(columns=["signal_date", "code"])
        act = reb["action"].map(norm)
        m = act.isin(["buy", "new_buy"])
        out = reb.loc[m, ["signal_date", "code"]]
        return out.drop_duplicates(["signal_date", "code"])
    if sid in {"S003", "S004", "S010"}:
        sig = pd.read_csv(folder / "signals.csv")
        if "buy_signal" not in sig.columns:
            missing.append({"strategy_id": sid, "file": "signals.csv", "field": "buy_signal",
                            "missing_reason": "主口径字段缺失", "date_range": "", "impact": "无法提取买入信号"})
            return pd.DataFrame(columns=["signal_date", "code"])
        flag = sig["buy_signal"].map(lambda x: norm(x) in {"1", "true", "1.0"})
        out = sig.loc[flag, ["date", "code"]].rename(columns={"date": "signal_date"})
        return out.drop_duplicates(["signal_date", "code"])
    # S005/S006：signals 只有 hold_or_buy，改用已成交 BUY 的 signal_date+code
    # 锁定口径：S005/S006 用 trades 的 side==BUY 去重，不过滤 blocked
    trades = pd.read_csv(folder / "trades.csv")
    side = trades["side"].map(norm)
    m = side == "buy"
    date_col = "signal_date"
    out = trades.loc[m, [date_col, "code"]]
    return out.drop_duplicates(["signal_date", "code"])


def year_stats(daily, period):
    """自然年收益。2015 基期 2015-01-05；2020 基期 2019-12-31。"""
    nav = daily.set_index("date")["nav"]
    years = list(range(2015, 2026)) if period == "full" else (list(range(2015, 2020)) if period == "in_sample" else list(range(2020, 2026)))
    pos, missing_years = 0, []
    for y in years:
        in_year = [d for d in nav.index if d.startswith(str(y)) and BT_START <= d <= BT_END]
        if not in_year:
            missing_years.append(y)
            continue
        end_d = in_year[-1]
        if y == 2015:
            base_nav = float(nav.loc[BT_START]) if BT_START in nav.index else np.nan
        else:
            prev = [d for d in nav.index if d.startswith(str(y - 1))]
            base_nav = float(nav.loc[prev[-1]]) if prev else np.nan
        if not np.isfinite(base_nav) or base_nav <= 0:
            missing_years.append(y)
            continue
        yr = float(nav.loc[end_d]) / base_nav - 1.0
        if yr > 0:
            pos += 1
    denom = len(years) - len(missing_years)
    ratio = pos / denom if denom else np.nan
    return pos, ratio, missing_years, len(years)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    missing = []
    print("load market...")
    calendar = base.load_calendar()
    cal_idx = {d: i for i, d in enumerate(calendar)}
    hs_close = base.load_hs300_close(calendar)
    hs_open = load_hs_open(calendar)
    # MA200 与 20 日波动
    closes, dates = [], []
    for d in calendar:
        if d in hs_close.index:
            dates.append(d)
            closes.append(float(hs_close.loc[d]))
    closes = np.array(closes, dtype=float)
    ma = np.full(len(closes), np.nan)
    if len(closes) >= 200:
        csum = np.cumsum(closes)
        ma[199:] = (csum[199:] - np.concatenate([[0.0], csum[:-200]])) / 200.0
    mkt = {}
    for i, d in enumerate(dates):
        mkt[d] = bool(closes[i] > ma[i]) if np.isfinite(ma[i]) else np.nan
    bench_ret = {}
    prev = None
    for d in dates:
        if prev is None:
            bench_ret[d] = np.nan
        else:
            bench_ret[d] = float(hs_close.loc[d]) / float(hs_close.loc[prev]) - 1.0
        prev = d
    vol20 = {}
    for i, d in enumerate(dates):
        if i < 20:
            vol20[d] = np.nan
            continue
        window = [bench_ret[dates[j]] for j in range(i - 19, i + 1)]
        vol20[d] = float(np.std(window, ddof=1) * np.sqrt(252)) if np.isfinite(window).all() else np.nan
    is_vol = [vol20[d] for d in dates if BT_START <= d <= IS_END and np.isfinite(vol20.get(d, np.nan))]
    q33, q67 = float(np.quantile(is_vol, 0.33)), float(np.quantile(is_vol, 0.67))

    def vol_bucket(d):
        v = vol20.get(d, np.nan)
        if not np.isfinite(v):
            return "NA"
        if v <= q33:
            return "low"
        if v <= q67:
            return "mid"
        return "high"

    print("load bars...")
    miss_load = []
    unadj, adj = base.load_bars(set(calendar), miss_load)
    merged = unadj.merge(adj, on=["ts_code", "date"], how="left")
    # 代码 -> 日期索引行情
    bars = {}
    for code, g in merged.groupby("ts_code", sort=False):
        g = g.sort_values("date")
        rec = {}
        for r in g.itertuples(index=False):
            valid = (
                np.isfinite(r.vol) and r.vol > 0 and np.isfinite(r.open) and r.open > 0
                and np.isfinite(r.high) and r.high > 0 and np.isfinite(r.close) and r.close > 0
            )
            rec[r.date] = {
                "open": float(r.open) if np.isfinite(r.open) else np.nan,
                "close": float(r.close) if np.isfinite(r.close) else np.nan,
                "adj": float(r.adj_factor) if np.isfinite(r.adj_factor) else np.nan,
                "valid": bool(valid),
            }
        bars[code] = rec

    def fwd_one(code, t, k):
        """返回入场/出场与缺失原因。T+k 按市场交易日，不顺延。"""
        if t not in cal_idx:
            return {"blocked_no_entry": 1, "forward_missing": 1, "missing_reason": "out_of_range"}
        i = cal_idx[t]
        if i + 1 >= len(calendar) or calendar[i + 1] > BT_END:
            return {"blocked_no_entry": 1, "forward_missing": 1, "missing_reason": "out_of_range",
                    "entry_date": calendar[i + 1] if i + 1 < len(calendar) else ""}
        entry_d = calendar[i + 1]
        b = bars.get(code, {}).get(entry_d)
        if b is None or (not b["valid"]) or (not np.isfinite(b["open"])) or b["open"] <= 0 or (not np.isfinite(b["adj"])) or b["adj"] <= 0:
            return {"blocked_no_entry": 1, "forward_missing": 1, "missing_reason": "no_valid_entry", "entry_date": entry_d}
        entry_adj = b["open"] * b["adj"]
        if i + k >= len(calendar) or calendar[i + k] > BT_END:
            return {"blocked_no_entry": 0, "forward_missing": 1, "missing_reason": "out_of_range",
                    "entry_date": entry_d, "entry_adj": entry_adj}
        exit_d = calendar[i + k]
        e = bars.get(code, {}).get(exit_d)
        if e is None or (not e["valid"]) or (not np.isfinite(e["close"])) or e["close"] <= 0 or (not np.isfinite(e["adj"])) or e["adj"] <= 0:
            return {"blocked_no_entry": 0, "forward_missing": 1, "missing_reason": "no_valid_exit",
                    "entry_date": entry_d, "exit_date": exit_d, "entry_adj": entry_adj}
        exit_adj = e["close"] * e["adj"]
        gross = exit_adj / entry_adj - 1.0
        net = (1.0 + gross) * (1.0 - 0.0013) * (1.0 - 0.0013) - 1.0
        # 基准同区间：T+1 开盘到 T+k 收盘
        bo, bc = hs_open.get(entry_d), float(hs_close.loc[exit_d]) if exit_d in hs_close.index else np.nan
        bench = bc / bo - 1.0 if np.isfinite(bo) and bo > 0 and np.isfinite(bc) else np.nan
        return {
            "blocked_no_entry": 0, "forward_missing": 0, "missing_reason": "",
            "entry_date": entry_d, "exit_date": exit_d, "entry_adj": entry_adj, "exit_adj": exit_adj,
            "gross_return": gross, "net_return": net, "bench_return": bench,
        }

    # 预计算宇宙等权前瞻，按策略日期集合
    summary_rows, uni_rows, fwd_sum, fwd_det = [], [], [], []
    cost_rows, hold_rows, regime_rows, regime_sum, flag_rows = [], [], [], [], []
    s001_cons_rows = []

    for sid, folder in STRATS.items():
        print("diag", sid)
        summary = pd.read_csv(folder / "summary.csv")
        daily = pd.read_csv(folder / "daily_nav.csv")
        trades = pd.read_csv(folder / "trades.csv")
        universe = pd.read_csv(folder / "universe.csv")
        buys = extract_buys(sid, folder, missing)
        buys["signal_date"] = buys["signal_date"].astype(str)
        buys = buys[(buys["signal_date"] >= BT_START) & (buys["signal_date"] <= BT_END)]

        if sid == "S001":
            sig = pd.read_csv(folder / "signals.csv")
            main_buy = (sig["signal_action"].map(norm) == "buy") & (sig["eligible"] == 1)
            alt = (sig["cross_type"].map(norm) == "golden") & (sig["eligible"] == 1)
            cons = sig.loc[main_buy | alt, ["date", "code", "cross_type", "signal_action", "eligible"]].copy()
            cons["main_buy"] = ((cons["signal_action"].map(norm) == "buy") & (cons["eligible"] == 1)).astype(int)
            cons["alt_golden_buy"] = ((cons["cross_type"].map(norm) == "golden") & (cons["eligible"] == 1)).astype(int)
            cons["consistent"] = (cons["main_buy"] == cons["alt_golden_buy"]).astype(int)
            cons = cons.rename(columns={"date": "signal_date"})
            s001_cons_rows = cons
            n_bad = int((cons["consistent"] == 0).sum())
            missing.append({"strategy_id": "S001", "file": "diag_s001_signal_consistency.csv", "field": "consistent",
                            "missing_reason": f"consistent==0 行数 {n_bad}", "date_range": "2015-2025",
                            "impact": "仅核对，不改变买入主口径"})

        # 策略汇总
        for period in ["full", "in_sample", "out_sample"]:
            row = summary.loc[summary["period"] == period].iloc[0]
            pos, ratio, miss_y, _ = year_stats(daily, period)
            for y in miss_y:
                missing.append({"strategy_id": sid, "file": "daily_nav.csv", "field": "nav",
                                "missing_reason": f"{period} 缺 {y} 年净值", "date_range": str(y), "impact": "该年不计入正收益年份分母"})
            n = float(row["N"]) if pd.notna(row["N"]) else np.nan
            ann = float(row["ann_return"]) if pd.notna(row["ann_return"]) else np.nan
            cr = float(row["cost_ratio"]) if pd.notna(row["cost_ratio"]) else np.nan
            if np.isfinite(n) and n > 0 and np.isfinite(ann) and np.isfinite(cr):
                cost_ann = cr * 252.0 / n
                gross_est = (1.0 + ann) * (1.0 + cost_ann) - 1.0
            else:
                cost_ann, gross_est = np.nan, np.nan
                missing.append({"strategy_id": sid, "file": "summary.csv", "field": "gross_return_est",
                                "missing_reason": "ann_return/cost_ratio/N 缺失或 N<=0", "date_range": period, "impact": "gross_return_est=NA"})
            # 买入信号数按 period
            if period == "full":
                sig_n = int(len(buys))
            elif period == "in_sample":
                sig_n = int((buys["signal_date"] <= IS_END).sum())
            else:
                sig_n = int((buys["signal_date"] > IS_END).sum())
            flags = []
            # oos_ann_lt_0 只评估样本外年化；样本内/全样本不适用则记 NA
            oos_failed = None if period != "out_sample" else (bool(ann < 0) if np.isfinite(ann) else None)
            checks = [
                ("oos_ann_lt_0", ann if period == "out_sample" else np.nan, 0.0, oos_failed),
                ("mdd_gt_25", float(row["max_drawdown"]), 0.25, bool(float(row["max_drawdown"]) > 0.25)),
                ("sharpe_lt_0.6", float(row["sharpe"]), 0.6, bool(float(row["sharpe"]) < 0.6)),
                ("cost_ratio_gt_5pct_ann", cost_ann, 0.05, bool(cost_ann > 0.05) if np.isfinite(cost_ann) else None),
                ("signal_count_lt_20", sig_n, 20, bool(sig_n < 20)),
                ("positive_year_ratio_lt_0.5", ratio, 0.5, bool(ratio < 0.5) if np.isfinite(ratio) else None),
                ("gross_return_negative", gross_est, 0.0, bool(gross_est < 0) if np.isfinite(gross_est) else None),
                ("net_after_cost_negative", ann, 0.0, bool(ann < 0) if np.isfinite(ann) else None),
                ("benchmark_excess_negative", float(row["excess_return_vs_SH000300"]), 0.0,
                 bool(float(row["excess_return_vs_SH000300"]) < 0)),
            ]
            for flag, value, thr, failed in checks:
                # passed：未触发失败条件
                if failed is None:
                    passed = np.nan
                elif flag in {"mdd_gt_25", "cost_ratio_gt_5pct_ann", "signal_count_lt_20", "positive_year_ratio_lt_0.5",
                              "oos_ann_lt_0", "sharpe_lt_0.6", "gross_return_negative", "net_after_cost_negative",
                              "benchmark_excess_negative"}:
                    passed = int(not failed)
                else:
                    passed = int(not failed)
                if failed:
                    flags.append(flag)
                flag_rows.append({"strategy_id": sid, "period": period, "flag": flag, "value": value,
                                  "threshold": thr, "passed": passed})
            summary_rows.append({
                "strategy_id": sid, "period": period, "nav_start": row["nav_start"], "nav_end": row["nav_end"],
                "ann_return": ann, "max_drawdown": row["max_drawdown"], "sharpe": row["sharpe"], "calmar": row["calmar"],
                "trade_count": row["trade_count"], "round_trip_count": row["round_trip_count"],
                "avg_holding_days": row["avg_holding_days"], "turnover": row["turnover"],
                "total_turnover": row["total_turnover"], "cost_ratio": cr,
                "excess_return_vs_SH000300": row["excess_return_vs_SH000300"],
                "positive_year_count": pos, "positive_year_ratio": ratio, "gross_return_est": gross_est,
                "failure_flags": "|".join(flags),
            })

        # 宇宙月度
        universe["date"] = universe["date"].astype(str)
        universe["month"] = universe["date"].str.slice(0, 7)
        has_broad = "broad_based" in universe.columns
        for month, g in universe.groupby("month"):
            obs_days = g["date"].nunique()
            elig_by_day = g.groupby("date")["eligible"].sum()
            total_eligible = float(elig_by_day.mean()) if len(elig_by_day) else np.nan
            if has_broad:
                broad_by_day = g.assign(be=((g["eligible"] == 1) & (g["broad_based"] == 1)).astype(int)).groupby("date")["be"].sum()
                broad_eligible = float(broad_by_day.mean())
                nonbroad = total_eligible - broad_eligible
            else:
                broad_eligible, nonbroad = np.nan, np.nan
            elig_amt = g.loc[g["eligible"] == 1, "amt60"]
            reasons = g.loc[g["eligible"] == 0, "exclude_reason"].fillna("").astype(str)
            reasons = reasons[reasons.str.strip() != ""]
            top = reasons.value_counts().index.tolist()
            uni_rows.append({
                "strategy_id": sid, "month": month, "total_eligible": total_eligible,
                "broad_eligible": broad_eligible, "nonbroad_eligible": nonbroad,
                "median_amt60": float(elig_amt.median()) if len(elig_amt) else np.nan,
                "p25_amt60": float(elig_amt.quantile(0.25)) if len(elig_amt) else np.nan,
                "p75_amt60": float(elig_amt.quantile(0.75)) if len(elig_amt) else np.nan,
                "top_exclude_reason_1": top[0] if len(top) > 0 else "NA",
                "top_exclude_reason_2": top[1] if len(top) > 1 else "NA",
                "top_exclude_reason_3": top[2] if len(top) > 2 else "NA",
                "universe_obs_days": int(obs_days), "coverage_freq": FREQ[sid],
            })

        # 宇宙等权：该策略每个信号日的合格代码
        elig_map = universe.loc[universe["eligible"] == 1].groupby("date")["code"].apply(list).to_dict()
        uni_cache = {}

        def universe_avg(t, k):
            key = (t, k)
            if key in uni_cache:
                return uni_cache[key]
            codes = elig_map.get(t, [])
            vals = []
            for c in codes:
                r = fwd_one(c, t, k)
                if r.get("blocked_no_entry") == 0 and r.get("forward_missing") == 0:
                    vals.append(r["gross_return"])
            uni_cache[key] = float(np.mean(vals)) if vals else np.nan
            return uni_cache[key]

        for rec in buys.itertuples(index=False):
            t, code = str(rec.signal_date), rec.code
            for k in KS:
                r = fwd_one(code, t, k)
                uavg = universe_avg(t, k) if r.get("blocked_no_entry") == 0 else np.nan
                gross = r.get("gross_return", np.nan)
                fwd_det.append({
                    "strategy_id": sid, "signal_date": t, "code": code, "sample": sample_of(t), "year": t[:4], "k": k,
                    "entry_date": r.get("entry_date", ""), "exit_date": r.get("exit_date", ""),
                    "entry_adj": r.get("entry_adj", np.nan), "exit_adj": r.get("exit_adj", np.nan),
                    "gross_return": gross, "net_return": r.get("net_return", np.nan),
                    "universe_avg_return": uavg, "bench_return": r.get("bench_return", np.nan),
                    "excess_vs_universe": (gross - uavg) if np.isfinite(gross) and np.isfinite(uavg) else np.nan,
                    "excess_vs_bench": (gross - r["bench_return"]) if np.isfinite(gross) and np.isfinite(r.get("bench_return", np.nan)) else np.nan,
                    "blocked_no_entry": r.get("blocked_no_entry", 1),
                    "forward_missing": r.get("forward_missing", 1),
                    "missing_reason": r.get("missing_reason", ""),
                })

        det = pd.DataFrame([x for x in fwd_det if x["strategy_id"] == sid])
        ok = det[(det["blocked_no_entry"] == 0) & (det["forward_missing"] == 0)]
        for (sample, year, k), g in det.groupby(["sample", "year", "k"]):
            gg = ok[(ok["sample"] == sample) & (ok["year"] == year) & (ok["k"] == k)]
            blocked_n = int(((det["sample"] == sample) & (det["year"] == year) & (det["k"] == k) & (det["blocked_no_entry"] == 1)).sum())
            fwd_sum.append({
                "strategy_id": sid, "sample": sample, "year": year, "k": int(k),
                "signal_count": int(len(gg)), "blocked_no_entry_count": blocked_n,
                "mean_gross": float(gg["gross_return"].mean()) if len(gg) else np.nan,
                "median_gross": float(gg["gross_return"].median()) if len(gg) else np.nan,
                "win_rate_gross": float((gg["gross_return"] > 0).mean()) if len(gg) else np.nan,
                "mean_net": float(gg["net_return"].mean()) if len(gg) else np.nan,
                "median_net": float(gg["net_return"].median()) if len(gg) else np.nan,
                "win_rate_net": float((gg["net_return"] > 0).mean()) if len(gg) else np.nan,
                "mean_excess_universe": float(gg["excess_vs_universe"].mean()) if len(gg) else np.nan,
                "mean_excess_bench": float(gg["excess_vs_bench"].mean()) if len(gg) else np.nan,
                "p10": float(gg["gross_return"].quantile(0.10)) if len(gg) else np.nan,
                "p90": float(gg["gross_return"].quantile(0.90)) if len(gg) else np.nan,
            })

        # 成本按年
        t = trades.copy()
        date_col = "exec_date" if "exec_date" in t.columns else "trade_date"
        t[date_col] = t[date_col].astype(str)
        if "blocked_flag" in t.columns:
            t = t[t["blocked_flag"] == 0]
        t = t[(t[date_col] >= "2015-01-06") & (t[date_col] <= BT_END)]
        daily["date"] = daily["date"].astype(str)
        for year, g in t.groupby(t[date_col].str.slice(0, 4)):
            sample = "in_sample" if year <= "2019" else "out_sample"
            buy_amt = float(g.loc[g["side"].map(norm) == "buy", "amount_exec"].sum()) if "amount_exec" in g.columns else float(g.loc[g["side"].map(norm) == "buy", "amount"].sum())
            sell_amt = float(g.loc[g["side"].map(norm) == "sell", "amount_exec"].sum()) if "amount_exec" in g.columns else float(g.loc[g["side"].map(norm) == "sell", "amount"].sum())
            cost_total = float((g["commission"] + g["slippage_cost"] + g["stamp_tax"]).sum())
            nav_mean = float(daily.loc[daily["date"].str.startswith(str(year)), "nav"].mean())
            # nav 是净值，平均权益 = nav * 初始资金；成本比率用成本/平均权益
            equity_mean = nav_mean * base.INIT_CASH if np.isfinite(nav_mean) else np.nan
            cost_rows.append({
                "strategy_id": sid, "sample": sample, "year": year, "trade_count": int(len(g)),
                "buy_amount": buy_amt, "sell_amount": sell_amt,
                "commission": float(g["commission"].sum()), "slippage_cost": float(g["slippage_cost"].sum()),
                "stamp_tax": float(g["stamp_tax"].sum()) if "stamp_tax" in g.columns else 0.0,
                "cost_total": cost_total,
                "cost_ratio_to_nav": cost_total / equity_mean if equity_mean and equity_mean > 0 else np.nan,
            })

        # 持有期分箱
        filled = trades.copy()
        if "blocked_flag" in filled.columns:
            filled = filled[filled["blocked_flag"] == 0]
        dcol = "exec_date" if "exec_date" in filled.columns else "trade_date"
        filled[dcol] = filled[dcol].astype(str)
        filled = filled.sort_values([dcol, "trade_id"] if "trade_id" in filled.columns else [dcol])
        opens = defaultdict(deque)
        rts = []
        for r in filled.itertuples(index=False):
            side = norm(r.side)
            if side == "buy":
                opens[r.code].append(r)
            elif side == "sell" and opens[r.code]:
                b = opens[r.code].popleft()
                buy_px = float(b.exec_open_unadj) if pd.notna(b.exec_open_unadj) else np.nan
                sell_px = float(r.exec_open_unadj) if pd.notna(r.exec_open_unadj) else np.nan
                gross = sell_px / buy_px - 1.0 if np.isfinite(buy_px) and buy_px > 0 and np.isfinite(sell_px) else np.nan
                buy_cost = float(b.shares) * float(b.exec_price_with_slip) + float(b.commission)
                sell_net = float(r.shares) * float(r.exec_price_with_slip) - float(r.commission) - float(getattr(r, "stamp_tax", 0) or 0)
                net = (sell_net - buy_cost) / buy_cost if buy_cost else np.nan
                hd = getattr(r, "holding_days", np.nan)
                if not np.isfinite(hd):
                    hd = cal_idx.get(getattr(r, dcol), np.nan) - cal_idx.get(getattr(b, dcol), np.nan)
                rts.append({"exit": getattr(r, dcol), "holding_days": hd, "gross": gross, "net": net})
        rt = pd.DataFrame(rts)

        def bucket(hd):
            if not np.isfinite(hd):
                return "NA"
            if hd <= 3:
                return "1-3"
            if hd <= 5:
                return "4-5"
            if hd <= 10:
                return "6-10"
            if hd <= 20:
                return "11-20"
            if hd <= 60:
                return "21-60"
            return "60+"

        if not rt.empty:
            rt["sample"] = rt["exit"].map(sample_of)
            rt["bucket"] = rt["holding_days"].map(bucket)
            for (sample, bucket_name), g in rt.groupby(["sample", "bucket"]):
                wins = g.loc[g["net"] > 0, "net"]
                losses = g.loc[g["net"] < 0, "net"]
                pl = float(wins.mean() / abs(losses.mean())) if len(wins) and len(losses) else np.nan
                hold_rows.append({
                    "strategy_id": sid, "sample": sample, "holding_days_bucket": bucket_name,
                    "round_trips": int(len(g)), "win_rate": float((g["net"] > 0).mean()),
                    "avg_net_return": float(g["net"].mean()), "avg_gross_return": float(g["gross"].mean()),
                    "profit_loss_ratio": pl,
                })

        # 市场环境
        daily = daily.sort_values("date")
        prev_nav, prev_b = None, None
        local_reg = []
        for r in daily.itertuples(index=False):
            d = str(r.date)
            sret = np.nan if prev_nav is None else float(r.nav) / prev_nav - 1.0
            bret = np.nan if prev_b is None else float(r.benchmark_nav) / prev_b - 1.0
            mf = mkt.get(d, np.nan)
            row = {
                "strategy_id": sid, "date": d,
                "market_filter": mf if mf == mf else np.nan,
                "strategy_market_filter": getattr(r, "market_filter", np.nan) if hasattr(r, "market_filter") else np.nan,
                "bench_above_ma200": mf if mf == mf else np.nan,
                "bench_vol20_bucket": vol_bucket(d),
                "strategy_daily_return": sret, "bench_daily_return": bret,
                "holdings_count": r.holdings_count,
            }
            # daily_nav 若无 market_filter，strategy_market_filter 记 NA
            if "market_filter" not in daily.columns:
                row["strategy_market_filter"] = np.nan
            regime_rows.append(row)
            local_reg.append(row)
            prev_nav, prev_b = float(r.nav), float(r.benchmark_nav)
        rdf = pd.DataFrame(local_reg)
        rdf["sample"] = rdf["date"].map(lambda d: "in_sample" if d <= IS_END else "out_sample")
        use = rdf[rdf["strategy_daily_return"].notna()]
        for keys, g in use.groupby(["sample", "market_filter", "bench_above_ma200", "bench_vol20_bucket"], dropna=False):
            sample, mf, ba, vb = keys
            sd = g["strategy_daily_return"]
            sharpe = float(sd.mean() / sd.std(ddof=1) * np.sqrt(252)) if len(sd) > 1 and sd.std(ddof=1) > 0 else np.nan
            regime_sum.append({
                "strategy_id": sid, "sample": sample, "market_filter": mf, "bench_above_ma200": ba,
                "bench_vol20_bucket": vb, "days": int(len(g)),
                "mean_strategy_return": float(sd.mean()), "mean_bench_return": float(g["bench_daily_return"].mean()),
                "hit_rate": float((sd > 0).mean()), "sharpe": sharpe,
            })

    pd.DataFrame(summary_rows).to_csv(OUT_DIR / "diag_strategy_summary.csv", index=False)
    pd.DataFrame(uni_rows).to_csv(OUT_DIR / "diag_universe_by_month.csv", index=False)
    pd.DataFrame(fwd_sum).to_csv(OUT_DIR / "diag_forward_summary.csv", index=False)
    pd.DataFrame(fwd_det).to_csv(OUT_DIR / "diag_forward_detail.csv", index=False)
    pd.DataFrame(cost_rows).to_csv(OUT_DIR / "diag_cost_by_year.csv", index=False)
    pd.DataFrame(hold_rows).to_csv(OUT_DIR / "diag_holding_bucket.csv", index=False)
    pd.DataFrame(regime_rows).to_csv(OUT_DIR / "diag_regime.csv", index=False)
    pd.DataFrame(regime_sum).to_csv(OUT_DIR / "diag_regime_summary.csv", index=False)
    pd.DataFrame(flag_rows).to_csv(OUT_DIR / "diag_failure_flags.csv", index=False)
    pd.DataFrame(missing).to_csv(OUT_DIR / "missing_fields.csv", index=False)
    if len(s001_cons_rows):
        s001_cons_rows.to_csv(OUT_DIR / "diag_s001_signal_consistency.csv", index=False)
    meta = {"vol20_q33": q33, "vol20_q67": q67, "paper": "NO", "live": "NO"}
    (OUT_DIR / "diag_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("wrote", OUT_DIR)
    print(pd.DataFrame(summary_rows).loc[lambda x: x.period == "out_sample",
          ["strategy_id", "ann_return", "max_drawdown", "sharpe", "gross_return_est", "failure_flags"]].to_string(index=False))


if __name__ == "__main__":
    main()
