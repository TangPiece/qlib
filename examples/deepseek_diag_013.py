#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DIAG-013：只读诊断 S012 样本外稳健性。

不重跑策略、不调参、不生成交易。Paper=NO，Live=NO。
"""

from __future__ import annotations

import json
import math
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
import pandas as pd

import deepseek_etf_ma_cross_v1 as base
import deepseek_etf_dc_atr_v1 as dc

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_DIAG_013")
SRC = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_ETF_XS_TREND_VOLTARGET_v1")
BT_START, IS_END, BT_END = "2015-01-05", "2019-12-31", "2025-12-31"
INIT = 10_000_000.0
BOOT_B, BOOT_BLOCK, BOOT_SEED = 10000, 20, 20261220


def sample_of_year(year: int) -> str:
    return "in_sample" if year <= 2019 else "out_sample"


def daily_rets(nav: pd.Series, start: str, end: str):
    """区间日收益：start 次日到 end，首日相对 start。"""
    dates = [d for d in nav.index if start < d <= end]
    rets, prev = [], float(nav.loc[start])
    for d in dates:
        cur = float(nav.loc[d])
        rets.append(cur / prev - 1.0)
        prev = cur
    return dates, np.array(rets, dtype=float)


def path_metrics(rets: np.ndarray):
    """路径从净值 1 起算年化、夏普、最大回撤。"""
    n = len(rets)
    if n == 0:
        return np.nan, np.nan, np.nan, np.nan
    nav = np.cumprod(1.0 + rets)
    nav_end = float(nav[-1])
    ann = nav_end ** (252.0 / n) - 1.0 if nav_end > 0 else np.nan
    sharpe = float(np.mean(rets) / np.std(rets, ddof=1) * math.sqrt(252)) if n > 1 and np.std(rets, ddof=1) > 0 else np.nan
    peak, mdd = 1.0, 0.0
    for v in [1.0] + nav.tolist():
        peak = max(peak, v)
        mdd = max(mdd, 1.0 - v / peak if peak > 0 else 0.0)
    vol = float(np.std(rets, ddof=1) * math.sqrt(252)) if n > 1 else np.nan
    return ann, sharpe, mdd, vol


def year_mdd(nav: pd.Series, start_nav: float, dates: list[str]) -> float:
    peak, mdd = start_nav, 0.0
    path = [start_nav] + [float(nav.loc[d]) for d in dates]
    for v in path:
        peak = max(peak, v)
        mdd = max(mdd, 1.0 - v / peak if peak > 0 else 0.0)
    return mdd


def drawdown_span(nav: pd.Series, start: str, end: str):
    """从 start 净值起算峰值，定位最大回撤区间。"""
    dates = [start] + [d for d in nav.index if start < d <= end]
    peak_nav = float(nav.loc[start])
    peak_date = start
    best = {"peak_date": start, "trough_date": start, "recovery_date": start,
            "peak_nav": peak_nav, "trough_nav": peak_nav, "max_drawdown": 0.0}
    trough_nav = peak_nav
    trough_date = start
    cur_peak_date, cur_peak_nav = start, peak_nav
    for d in dates[1:]:
        v = float(nav.loc[d])
        if v >= cur_peak_nav:
            cur_peak_nav, cur_peak_date = v, d
            trough_nav, trough_date = v, d
        elif v < trough_nav:
            trough_nav, trough_date = v, d
        dd = 1.0 - trough_nav / cur_peak_nav if cur_peak_nav > 0 else 0.0
        if dd > best["max_drawdown"] + 1e-15:
            best = {
                "peak_date": cur_peak_date, "trough_date": trough_date, "recovery_date": "NA",
                "peak_nav": cur_peak_nav, "trough_nav": trough_nav, "max_drawdown": dd,
            }
    if best["max_drawdown"] == 0:
        return best
    rec = "NA"
    for d in dates:
        if d > best["trough_date"] and float(nav.loc[d]) >= best["peak_nav"]:
            rec = d
            break
    best["recovery_date"] = rec
    return best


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


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    missing = []
    daily = pd.read_csv(SRC / "daily_nav.csv")
    trades = pd.read_csv(SRC / "trades.csv")
    summary = pd.read_csv(SRC / "summary.csv")
    rebalance = pd.read_csv(SRC / "rebalance.csv")
    daily["date"] = daily["date"].astype(str)
    daily["equity"] = daily["cash"] + daily["market_value"]
    nav = daily.set_index("date")["nav"]
    equity = daily.set_index("date")["equity"]
    mismatch = float((daily["nav"] - daily["equity"] / INIT).abs().max())
    if mismatch > 1e-6:
        missing.append({"file": "daily_nav.csv", "field": "nav_equity_mismatch",
                        "missing_reason": f"max abs {mismatch}", "date_range": "2015-2025",
                        "impact": "净值与权益不一致，诊断仍用原 nav"})

    calendar = base.load_calendar()
    cal_idx = {d: i for i, d in enumerate(calendar)}
    hs300 = base.load_hs300_close(calendar)
    mkt, _ = dc.hs300_ma200(calendar, hs300)

    filled = trades[(trades["blocked_flag"] == 0) & (trades["amount_exec"] > 0) & (trades["side"].isin(["BUY", "SELL"]))].copy()
    filled["exec_date"] = filled["exec_date"].astype(str)
    if "stamp_tax" not in filled.columns:
        filled["stamp_tax"] = 0.0

    # 分年
    yearly = []
    year_ret, year_sharpe = {}, {}
    for year in range(2015, 2026):
        ydates = [d for d in nav.index if d.startswith(str(year))]
        if year == 2015:
            base_date = BT_START
            ret_dates = [d for d in ydates if d > BT_START]
        else:
            prev_dates = [d for d in nav.index if d.startswith(str(year - 1))]
            base_date = prev_dates[-1]
            ret_dates = ydates
        if not ydates:
            missing.append({"file": "daily_nav.csv", "field": "nav", "missing_reason": f"缺 {year} 年净值",
                            "date_range": str(year), "impact": "该年指标 NA"})
            continue
        end_d = ydates[-1]
        yret = float(nav.loc[end_d]) / float(nav.loc[base_date]) - 1.0
        rets = []
        prev = float(nav.loc[base_date])
        for d in ret_dates:
            cur = float(nav.loc[d])
            rets.append(cur / prev - 1.0)
            prev = cur
        r = np.array(rets, dtype=float)
        n = len(r)
        # 锁定：N<2 或 std=0 时波动与夏普记 NA
        std = float(np.std(r, ddof=1)) if n > 1 else np.nan
        vol = float(std * math.sqrt(252)) if n > 1 and std > 0 else np.nan
        sharpe = float(np.mean(r) / std * math.sqrt(252)) if n > 1 and np.isfinite(std) and std > 0 else np.nan
        mdd = year_mdd(nav, float(nav.loc[base_date]), ret_dates)
        tsub = filled[filled["exec_date"].str.startswith(str(year))]
        trade_count = int(len(tsub))
        eq_dates = [d for d in equity.index if d.startswith(str(year)) and BT_START <= d <= BT_END]
        mean_eq = float(equity.loc[eq_dates].mean()) if eq_dates else np.nan
        cost = float((tsub["commission"] + tsub["slippage_cost"] + tsub["stamp_tax"]).sum()) if trade_count else 0.0
        amt = float(tsub["amount_exec"].sum()) if trade_count else 0.0
        if trade_count == 0:
            turnover, total_to, cost_ratio = 0.0, 0.0, 0.0
        elif (not np.isfinite(mean_eq)) or mean_eq <= 0 or n == 0:
            turnover, total_to, cost_ratio = np.nan, np.nan, np.nan
            missing.append({"file": "daily_nav.csv", "field": "mean_daily_equity_year",
                            "missing_reason": f"{year} 平均权益无效", "date_range": str(year), "impact": "换手/成本占比 NA"})
        else:
            total_to = amt / (2.0 * mean_eq)
            turnover = total_to * 252.0 / n
            cost_ratio = cost / mean_eq
        yearly.append({
            "year": year, "sample": sample_of_year(year), "return": yret, "ann_vol": vol, "sharpe": sharpe,
            "max_drawdown": mdd, "trade_count": trade_count, "turnover": turnover, "cost_ratio": cost_ratio,
            "total_turnover_year": total_to, "mean_daily_equity_year": mean_eq,
        })
        year_ret[year] = yret
        year_sharpe[year] = sharpe

    # 剔除最佳年：只针对样本外
    oos_years = list(range(2020, 2026))
    best_ret_year = sorted(oos_years, key=lambda y: (-year_ret[y], y))[0]
    sharpe_years = [y for y in oos_years if np.isfinite(year_sharpe[y])]
    best_sh_year = sorted(sharpe_years, key=lambda y: (-year_sharpe[y], y))[0]
    oos_dates, oos_rets = daily_rets(nav, IS_END, BT_END)
    ex_rows = []
    for criterion, ex_year in (("highest_return", best_ret_year), ("highest_sharpe", best_sh_year)):
        keep = [r for d, r in zip(oos_dates, oos_rets) if not d.startswith(str(ex_year))]
        arr = np.array(keep, dtype=float)
        ann, sharpe, mdd, _ = path_metrics(arr)
        ex_rows.append({
            "sample": "out_sample", "criterion": criterion, "excluded_year": ex_year,
            "excluded_year_return": year_ret[ex_year], "excluded_year_sharpe": year_sharpe[ex_year],
            "remaining_ann_return": ann, "remaining_sharpe": sharpe, "remaining_max_drawdown": mdd,
        })

    # 成本敏感性：重放现金，不改股数/价格/日期
    div_map = daily.set_index("date")["dividend_cash"].to_dict()
    mv_map = daily.set_index("date")["market_value"].to_dict()
    trades_by_date = defaultdict(list)
    for r in filled.sort_values(["exec_date", "trade_id"]).itertuples(index=False):
        trades_by_date[r.exec_date].append(r)

    def replay(extra_rate):
        cash = INIT
        rows = []
        neg_days = 0
        extra_cost_by_date = {}
        for d in [x for x in calendar if BT_START <= x <= BT_END]:
            extra_today = 0.0
            if d > BT_START:
                for tr in trades_by_date.get(d, []):
                    extra = extra_rate * float(tr.amount_exec)
                    extra_today += extra
                    if tr.side == "BUY":
                        cash -= float(tr.amount_exec) + float(tr.commission) + extra
                    else:
                        cash += float(tr.amount_exec) - float(tr.commission) - float(tr.stamp_tax) - extra
                cash += float(div_map.get(d, 0.0) or 0.0)
            if cash < -1e-8:
                neg_days += 1
            eq = cash + float(mv_map[d])
            rows.append({"date": d, "cash": cash, "equity": eq, "nav": eq / INIT, "extra": extra_today})
            extra_cost_by_date[d] = extra_today
        return pd.DataFrame(rows), neg_days

    base_replay, _ = replay(0.0)
    recon_err = float((base_replay["nav"].to_numpy() - daily["nav"].to_numpy()).max())
    recon_err = max(recon_err, float((daily["nav"].to_numpy() - base_replay["nav"].to_numpy()).max()))
    if recon_err > 1e-6:
        missing.append({"file": "trades.csv", "field": "cash_replay",
                        "missing_reason": f"零额外成本重放与原净值最大偏差 {recon_err}",
                        "date_range": "2015-2025", "impact": "成本敏感性仍按重放净值计算"})

    cost_rows = []
    scenario_nav = {}
    for name, rate in (("base", 0.0), ("extra_0.05%", 0.0005), ("extra_0.10%", 0.0010)):
        rdf, neg_days = replay(rate)
        scenario_nav[name] = rdf.set_index("date")["nav"]
        extra_total_all = float(rdf["extra"].sum())
        for sample, start, end in (
            ("full", BT_START, BT_END),
            ("in_sample", BT_START, IS_END),
            ("out_sample", IS_END, BT_END),
        ):
            s_nav = rdf.set_index("date")["nav"]
            _, rets = daily_rets(s_nav, start, end)
            ann, sharpe, mdd, _ = path_metrics(rets)
            # path_metrics 的年化用路径终点/1；样本内外需相对区间起点净值
            nav_start = float(s_nav.loc[start])
            nav_end = float(s_nav.loc[end])
            n = len(rets)
            ann = (nav_end / nav_start) ** (252.0 / n) - 1.0 if n and nav_start > 0 else np.nan
            # 回撤按区间起点重算
            peak, mdd = nav_start, 0.0
            for d in [x for x in s_nav.index if start <= x <= end]:
                v = float(s_nav.loc[d])
                peak = max(peak, v)
                mdd = max(mdd, 1.0 - v / peak if peak > 0 else 0.0)
            sharpe = float(np.mean(rets) / np.std(rets, ddof=1) * math.sqrt(252)) if n > 1 and np.std(rets, ddof=1) > 0 else np.nan
            calmar = ann / mdd if mdd > 0 and np.isfinite(ann) else np.nan
            sub = rdf[(rdf["date"] > start) & (rdf["date"] <= end)] if sample != "full" else rdf[(rdf["date"] >= start) & (rdf["date"] <= end)]
            # 成本按成交日；full 含全部
            tsub = filled[(filled["exec_date"] > start) & (filled["exec_date"] <= end)] if sample != "full" else filled
            if sample == "full":
                tsub = filled[(filled["exec_date"] >= BT_START) & (filled["exec_date"] <= BT_END)]
            orig_cost = float((tsub["commission"] + tsub["slippage_cost"] + tsub["stamp_tax"]).sum())
            extra_cost = float(rdf.loc[rdf["date"].isin(tsub["exec_date"]), "extra"].sum()) if rate else 0.0
            # 上式会按成交日重复？ extra 已是当日合计，isin 去重日期
            extra_cost = float(rdf.loc[rdf["date"].isin(sorted(set(tsub["exec_date"]))), "extra"].sum()) if rate else 0.0
            cost_total = orig_cost + extra_cost
            eq_slice = rdf[(rdf["date"] >= start) & (rdf["date"] <= end)]
            mean_eq = float(eq_slice["equity"].mean())
            cost_ratio = cost_total / mean_eq if mean_eq > 0 else np.nan
            if mean_eq <= 0:
                missing.append({"file": "diag013_cost_sensitivity.csv", "field": "cost_ratio",
                                "missing_reason": f"{name} {sample} mean_daily_equity<=0",
                                "date_range": sample, "impact": "cost_ratio=NA"})
            neg_slice = int((eq_slice["cash"] < -1e-8).sum())
            cost_rows.append({
                "scenario": name, "sample": sample, "ann_return": ann, "max_drawdown": mdd, "sharpe": sharpe,
                "calmar": calmar, "cost_total": cost_total, "cost_ratio": cost_ratio, "nav_end": nav_end,
                "negative_cash_days": neg_slice, "negative_cash_flag": int(neg_slice > 0),
                "mean_daily_equity": mean_eq,
            })

    # bootstrap
    rng = np.random.default_rng(BOOT_SEED)
    n = len(oos_rets)
    n_starts = n - BOOT_BLOCK + 1
    boot = {"ann_return": [], "sharpe": [], "max_drawdown": []}
    for _ in range(BOOT_B):
        path = []
        while len(path) < n:
            st = int(rng.integers(0, n_starts))
            path.extend(oos_rets[st:st + BOOT_BLOCK].tolist())
        arr = np.array(path[:n], dtype=float)
        ann, sharpe, mdd, _ = path_metrics(arr)
        if np.isfinite(ann):
            boot["ann_return"].append(ann)
        if np.isfinite(sharpe):
            boot["sharpe"].append(sharpe)
        if np.isfinite(mdd):
            boot["max_drawdown"].append(mdd)
    boot_rows = []
    boot_q = {}
    for metric, vals in boot.items():
        a = np.array(vals, dtype=float)
        q = np.quantile(a, [0.05, 0.50, 0.95]) if len(a) else [np.nan, np.nan, np.nan]
        boot_q[metric] = q
        boot_rows.append({"metric": metric, "p05": float(q[0]), "p50": float(q[1]), "p95": float(q[2]),
                          "block": BOOT_BLOCK, "B": BOOT_B, "seed": BOOT_SEED, "n_valid": int(len(a))})

    # 市场状态
    daily = daily.copy()
    daily["strategy_daily_return"] = daily["nav"].pct_change()
    # 首日无收益；基准用原 benchmark_nav
    daily["bench_daily_return"] = daily["benchmark_nav"].pct_change()
    daily["mf"] = daily["date"].map(lambda d: mkt.get(d, np.nan))
    regime_rows = []
    for sample, start, end in (("full", BT_START, BT_END), ("in_sample", BT_START, IS_END), ("out_sample", IS_END, BT_END)):
        sub = daily[(daily["date"] > start) & (daily["date"] <= end)]
        for flag in (True, False):
            g = sub[sub["mf"] == flag]
            sd = g["strategy_daily_return"].dropna()
            sharpe = float(sd.mean() / sd.std(ddof=1) * math.sqrt(252)) if len(sd) > 1 and sd.std(ddof=1) > 0 else np.nan
            regime_rows.append({
                "sample": sample, "market_filter": flag, "days": int(len(g)),
                "mean_strategy_return": float(sd.mean()) if len(sd) else np.nan,
                "mean_bench_return": float(g["bench_daily_return"].mean()) if len(g) else np.nan,
                "sharpe": sharpe, "avg_holdings": float(g["holdings_count"].mean()) if len(g) else np.nan,
            })

    # 持有期
    opens = defaultdict(deque)
    rts = []
    for r in filled.sort_values(["exec_date", "trade_id"]).itertuples(index=False):
        if r.side == "BUY":
            opens[r.code].append(r)
        elif r.side == "SELL" and opens[r.code]:
            b = opens[r.code].popleft()
            gross = float(r.exec_open_unadj) / float(b.exec_open_unadj) - 1.0
            buy_cost = float(b.shares) * float(b.exec_price_with_slip) + float(b.commission)
            sell_net = float(r.shares) * float(r.exec_price_with_slip) - float(r.commission) - float(r.stamp_tax)
            net = (sell_net - buy_cost) / buy_cost if buy_cost else np.nan
            hd = cal_idx[r.exec_date] - cal_idx[b.exec_date]
            rts.append({"exit": r.exec_date, "holding_days": hd, "gross": gross, "net": net})
    rt = pd.DataFrame(rts)
    hold_rows = []
    if not rt.empty:
        rt["sample"] = rt["exit"].map(lambda d: "in_sample" if d <= IS_END else "out_sample")
        rt["bucket"] = rt["holding_days"].map(bucket)
        for sample in ("in_sample", "out_sample"):
            for bname, g in rt[rt["sample"] == sample].groupby("bucket"):
                wins = g.loc[g["net"] > 0, "net"]
                losses = g.loc[g["net"] < 0, "net"]
                pl = float(wins.mean() / abs(losses.mean())) if len(wins) and len(losses) else np.nan
                hold_rows.append({
                    "sample": sample, "holding_days_bucket": bname, "round_trips": int(len(g)),
                    "win_rate": float((g["net"] > 0).mean()), "avg_net_return": float(g["net"].mean()),
                    "avg_gross_return": float(g["gross"].mean()), "profit_loss_ratio": pl,
                })

    dd_rows = []
    for sample, start, end in (("full", BT_START, BT_END), ("in_sample", BT_START, IS_END), ("out_sample", IS_END, BT_END)):
        row = {"sample": sample}
        row.update(drawdown_span(nav, start, end))
        dd_rows.append(row)

    # summary + flags
    buy_n = int(rebalance.loc[rebalance["action"].astype(str).str.lower() == "buy", ["signal_date", "code"]].drop_duplicates().shape[0])
    oos_pos = sum(1 for y in oos_years if year_ret[y] > 0)
    ex_best = [r for r in ex_rows if r["criterion"] == "highest_return"][0]
    extra10 = [r for r in cost_rows if r["scenario"] == "extra_0.10%" and r["sample"] == "out_sample"][0]
    oos_dd = [r for r in dd_rows if r["sample"] == "out_sample"][0]
    oos_true = [r for r in regime_rows if r["sample"] == "out_sample" and r["market_filter"] is True][0]
    sharpe_p05 = float(boot_q["sharpe"][0])
    sharpe_p95 = float(boot_q["sharpe"][2])
    candidate_checks = {
        "oos_positive_years_ge_4": oos_pos >= 4,
        "ex_best_year_ann_gt_0_and_sharpe_ge_0.4": bool(ex_best["remaining_ann_return"] > 0 and ex_best["remaining_sharpe"] >= 0.4),
        "cost_extra_010_oos_ann_ge_3pct_and_mdd_le_30pct": bool(extra10["ann_return"] >= 0.03 and extra10["max_drawdown"] <= 0.30),
        "bootstrap_sharpe_p05_ge_0.3": bool(sharpe_p05 >= 0.3),
        "market_filter_true_mean_return_gt_0": bool(oos_true["mean_strategy_return"] > 0),
        "oos_mdd_recovered_by_2025_12_31": oos_dd["recovery_date"] != "NA" and str(oos_dd["recovery_date"]) <= BT_END,
    }
    candidate_keep = int(all(candidate_checks.values()))
    failed_c = [k for k, v in candidate_checks.items() if not v]
    candidate_reason = "全部满足" if candidate_keep else ("未满足:" + "|".join(failed_c))

    sum_rows = []
    for sample, start, end, years in (
        ("full", BT_START, BT_END, list(range(2015, 2026))),
        ("in_sample", BT_START, IS_END, list(range(2015, 2020))),
        ("out_sample", IS_END, BT_END, list(range(2020, 2026))),
    ):
        src = summary.loc[summary["period"] == sample].iloc[0]
        pos = sum(1 for y in years if year_ret.get(y, np.nan) > 0)
        ratio = pos / len(years)
        nret = int(src["N"])
        cost_ann = float(src["cost_ratio"]) * 252.0 / nret
        ann = float(src["ann_return"])
        gross_est = (1.0 + ann) * (1.0 + cost_ann) - 1.0
        flags = []
        checks = []
        if sample == "out_sample":
            checks.append(("oos_ann_lt_0", ann < 0))
        checks.extend([
            ("mdd_gt_25", float(src["max_drawdown"]) > 0.25),
            ("sharpe_lt_0.6", float(src["sharpe"]) < 0.6),
            ("cost_ratio_gt_5pct_ann", cost_ann > 0.05),
            ("signal_count_lt_20", buy_n < 20),
            ("positive_year_ratio_lt_0.5", ratio < 0.5),
            ("gross_return_negative", gross_est < 0),
            ("net_after_cost_negative", ann < 0),
            ("benchmark_excess_negative", float(src["excess_return_vs_SH000300"]) < 0),
        ])
        if sample == "out_sample":
            checks.extend([
                ("sharpe_ci_upper_lt_0.6", sharpe_p95 < 0.6),
                ("ex_best_year_sharpe_lt_0.4", float(ex_best["remaining_sharpe"]) < 0.4),
                ("cost_extra_010_ann_lt_3pct", float(extra10["ann_return"]) < 0.03),
            ])
        for name, failed in checks:
            if failed:
                flags.append(name)
        sum_rows.append({
            "sample": sample, "nav_start": float(src["nav_start"]), "nav_end": float(src["nav_end"]),
            "ann_return": ann, "max_drawdown": float(src["max_drawdown"]), "sharpe": float(src["sharpe"]),
            "calmar": float(src["calmar"]), "excess_return_vs_SH000300": float(src["excess_return_vs_SH000300"]),
            "positive_year_count": pos, "positive_year_ratio": ratio, "failure_flags": "|".join(flags),
            "candidate_keep": candidate_keep if sample == "out_sample" else np.nan,
            "candidate_reason": candidate_reason if sample == "out_sample" else np.nan,
        })

    pd.DataFrame(yearly).to_csv(OUT_DIR / "diag013_yearly.csv", index=False)
    pd.DataFrame(ex_rows).to_csv(OUT_DIR / "diag013_exbestyear.csv", index=False)
    pd.DataFrame(cost_rows).to_csv(OUT_DIR / "diag013_cost_sensitivity.csv", index=False)
    pd.DataFrame(boot_rows).to_csv(OUT_DIR / "diag013_bootstrap.csv", index=False)
    pd.DataFrame(regime_rows).to_csv(OUT_DIR / "diag013_regime.csv", index=False)
    pd.DataFrame(hold_rows).to_csv(OUT_DIR / "diag013_holding_bucket.csv", index=False)
    pd.DataFrame(dd_rows).to_csv(OUT_DIR / "diag013_drawdown.csv", index=False)
    pd.DataFrame(sum_rows).to_csv(OUT_DIR / "diag013_summary.csv", index=False)
    pd.DataFrame(missing if missing else [{"file": "", "field": "", "missing_reason": "", "date_range": "", "impact": ""}]).iloc[0:0].to_csv(OUT_DIR / "missing_fields.csv", index=False)
    if missing:
        pd.DataFrame(missing).to_csv(OUT_DIR / "missing_fields.csv", index=False)
    else:
        pd.DataFrame(columns=["file", "field", "missing_reason", "date_range", "impact"]).to_csv(OUT_DIR / "missing_fields.csv", index=False)
    meta = {
        "candidate_checks": candidate_checks, "candidate_keep": candidate_keep,
        "oos_positive_years": oos_pos, "buy_signal_count": buy_n,
        "recon_nav_max_abs_err": recon_err, "paper": "NO", "live": "NO",
        "s012_verdict_unchanged": "不可用于交易",
    }
    (OUT_DIR / "diag013_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(pd.DataFrame(yearly).to_string(index=False))
    print(pd.DataFrame(ex_rows).to_string(index=False))
    print(pd.DataFrame(cost_rows).to_string(index=False))
    print(pd.DataFrame(boot_rows).to_string(index=False))
    print(pd.DataFrame(dd_rows).to_string(index=False))
    print(pd.DataFrame(sum_rows).to_string(index=False))
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    print("wrote", OUT_DIR)


if __name__ == "__main__":
    main()
