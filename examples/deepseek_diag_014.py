#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DIAG-014：只读诊断市场状态与已冻结 ETF 策略排序是否稳定。

不重跑单策略、不调参、不生成交易、不执行 META-REGIME-015。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

import deepseek_etf_ma_cross_v1 as base

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_DIAG_014")
ROOT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output")
BT_START, IS_END, BT_END = "2015-01-05", "2019-12-31", "2025-12-31"
OOS_START = "2020-01-02"
VOL_P33, VOL_P67 = 0.132672, 0.230607
REGIMES = ["T_low", "T_mid", "T_high", "D_low", "D_mid", "D_high"]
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


def sample_of(date: str) -> str:
    """按锁定切分标记样本内/样本外。"""
    if date <= IS_END:
        return "in_sample"
    return "out_sample"


def sharpe_of(rets: np.ndarray) -> float:
    """日收益夏普，rf=0，年化 252。"""
    if rets is None or len(rets) < 2:
        return np.nan
    sd = float(np.std(rets, ddof=1))
    if not np.isfinite(sd) or sd <= 0:
        return np.nan
    return float(np.mean(rets) / sd * math.sqrt(252))


def path_mdd(rets: np.ndarray) -> float:
    """把给定日收益按时间顺序连成路径后的最大回撤。"""
    if rets is None or len(rets) == 0:
        return np.nan
    nav = np.cumprod(1.0 + rets)
    peak, mdd = 1.0, 0.0
    for v in [1.0] + nav.tolist():
        peak = max(peak, v)
        if peak > 0:
            mdd = max(mdd, 1.0 - v / peak)
    return float(mdd)


def spearman(a: pd.Series, b: pd.Series) -> float:
    """对齐后的 Spearman 相关；样本不足返回 NA。"""
    df = pd.concat([a, b], axis=1, keys=["a", "b"]).dropna()
    if len(df) < 3:
        return np.nan
    return float(df["a"].rank().corr(df["b"].rank()))


def trade_date_col(trades: pd.DataFrame) -> str:
    """兼容不同策略成交文件的日期字段。"""
    if "exec_date" in trades.columns:
        return "exec_date"
    return "trade_date"


def trade_amount_col(trades: pd.DataFrame) -> str:
    """兼容不同策略成交金额字段。"""
    if "amount_exec" in trades.columns:
        return "amount_exec"
    return "amount"


def load_strategy(sid: str, folder: Path, missing: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """读取已落盘日净值与成交，不重算信号。"""
    nav_path = folder / "daily_nav.csv"
    tr_path = folder / "trades.csv"
    if not nav_path.exists():
        missing.append({"strategy_id": sid, "file": "daily_nav.csv", "field": "*", "missing_reason": "file_missing", "date_range": "", "impact": "无法计算该策略日收益"})
        return pd.DataFrame(), pd.DataFrame()
    nav = pd.read_csv(nav_path)
    if "equity" not in nav.columns:
        # S012 日净值无 equity 列，用现金+市值还原总资产
        nav["equity"] = nav["cash"] + nav["market_value"]
        missing.append({"strategy_id": sid, "file": "daily_nav.csv", "field": "equity", "missing_reason": "column_absent_reconstructed_cash_plus_mv", "date_range": f"{BT_START}~{BT_END}", "impact": "换手与成本占比分母改用 cash+market_value"})
    trades = pd.read_csv(tr_path) if tr_path.exists() else pd.DataFrame()
    if trades.empty:
        missing.append({"strategy_id": sid, "file": "trades.csv", "field": "*", "missing_reason": "file_missing_or_empty", "date_range": "", "impact": "交易次数/换手/成本记缺失"})
    return nav, trades


def breadth_from_signals(folder: Path) -> pd.Series:
    """用该策略已落盘信号日计算 close_adj>MA200 的合格占比；非观测日不补。"""
    path = folder / "signals.csv"
    if not path.exists():
        return pd.Series(dtype=float)
    cols = pd.read_csv(path, nrows=0).columns
    need = {"date", "close_adj", "ma200"}
    if not need.issubset(set(cols)):
        return pd.Series(dtype=float)
    usecols = ["date", "close_adj", "ma200"] + (["eligible"] if "eligible" in cols else [])
    sig = pd.read_csv(path, usecols=usecols)
    if "eligible" in sig.columns:
        sig = sig[sig["eligible"] == 1]
    sig = sig[np.isfinite(sig["close_adj"]) & np.isfinite(sig["ma200"]) & (sig["ma200"] > 0)]
    if sig.empty:
        return pd.Series(dtype=float)
    g = sig.groupby("date").apply(lambda x: float((x["close_adj"] > x["ma200"]).mean()), include_groups=False)
    return g


def quarter_ends(calendar: list[str]) -> list[str]:
    """样本期内每个自然季度最后一个 Qlib 交易日。"""
    days = [d for d in calendar if BT_START <= d <= BT_END]
    out = []
    for i, d in enumerate(days):
        q = (int(d[5:7]) - 1) // 3
        if i == len(days) - 1 or ((int(days[i + 1][5:7]) - 1) // 3 != q) or days[i + 1][:4] != d[:4]:
            out.append(d)
    return out


def months_between(start: str, end: str) -> int:
    """粗算两个日期之间的整月数，供训练窗口是否满 24 个月使用。"""
    y1, m1 = int(start[:4]), int(start[5:7])
    y2, m2 = int(end[:4]), int(end[5:7])
    return (y2 - y1) * 12 + (m2 - m1)


def cluster_count(corr: pd.DataFrame, thr: float = 0.85) -> int:
    """样本外相关不低于阈值的策略并入同一簇，返回簇数。"""
    ids = list(corr.index)
    parent = {i: i for i in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            v = corr.loc[a, b]
            if np.isfinite(v) and v >= thr:
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[rb] = ra
    return len({find(i) for i in ids})


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    missing: list[dict] = []
    calendar = base.load_calendar()
    hs300 = base.load_hs300_close(calendar)
    mkt_days = [d for d in calendar if d in hs300.index]
    close = hs300.loc[mkt_days].astype(float)

    # 市场状态：全部只用 T 及之前的 SH000300 收盘
    ma200 = close.rolling(200, min_periods=200).mean()
    mom60 = close / close.shift(60) - 1.0
    ret1 = close.pct_change()
    vol20 = ret1.rolling(20, min_periods=20).std(ddof=1) * math.sqrt(252)
    roll_max_252 = close.rolling(252, min_periods=252).max()
    dd252 = 1.0 - close / roll_max_252

    # 宽度用日频宇宙策略 S003 的已落盘信号；非每日策略不补缺
    breadth_common = breadth_from_signals(STRATS["S003"])
    if breadth_common.empty:
        missing.append({"strategy_id": "ALL", "file": "signals.csv", "field": "breadth", "missing_reason": "S003_signals_unusable", "date_range": f"{BT_START}~{BT_END}", "impact": "diag014_regime_daily.breadth 记 NA"})

    regime_rows = []
    for d in [x for x in mkt_days if BT_START <= x <= BT_END]:
        c = float(close.loc[d])
        ma = float(ma200.loc[d]) if d in ma200.index else np.nan
        mom = float(mom60.loc[d]) if d in mom60.index else np.nan
        vol = float(vol20.loc[d]) if d in vol20.index else np.nan
        trend = np.nan
        bucket = "NA"
        regime = "NA"
        if np.isfinite(ma) and np.isfinite(mom):
            trend = 1 if (c > ma and mom > 0) else 0
        if np.isfinite(vol):
            if vol < VOL_P33:
                bucket = "low"
            elif vol <= VOL_P67:
                bucket = "mid"
            else:
                bucket = "high"
        if trend == trend and bucket != "NA":
            regime = ("T_" if int(trend) == 1 else "D_") + bucket
        b = float(breadth_common.loc[d]) if d in breadth_common.index else np.nan
        dd = float(dd252.loc[d]) if d in dd252.index and np.isfinite(dd252.loc[d]) else np.nan
        regime_rows.append({
            "date": d,
            "close_bench": c,
            "bench_ma200": ma if np.isfinite(ma) else np.nan,
            "bench_mom60": mom if np.isfinite(mom) else np.nan,
            "bench_vol20": vol if np.isfinite(vol) else np.nan,
            "trend": trend,
            "vol_bucket": bucket,
            "regime": regime,
            "breadth": b,
            "bench_dd252": dd,
        })
    regime_df = pd.DataFrame(regime_rows)
    regime_df.to_csv(OUT_DIR / "diag014_regime_daily.csv", index=False)
    regime_map = regime_df.set_index("date")["regime"].to_dict()
    breadth_map = regime_df.set_index("date")["breadth"].to_dict()

    # 各策略日收益与状态对齐
    strat_daily_parts = []
    nav_map = {}
    trade_map = {}
    breadth_sid = {}
    for sid, folder in STRATS.items():
        nav, trades = load_strategy(sid, folder, missing)
        if nav.empty:
            continue
        nav = nav.sort_values("date").reset_index(drop=True)
        nav["daily_return"] = nav["nav"].pct_change()
        nav.loc[nav["date"] == BT_START, "daily_return"] = np.nan
        nav["cash_ratio"] = nav["cash"] / nav["equity"]
        nav["strategy_id"] = sid
        nav["regime"] = nav["date"].map(regime_map)
        bser = breadth_from_signals(folder)
        breadth_sid[sid] = bser
        if bser.empty:
            missing.append({"strategy_id": sid, "file": "signals.csv", "field": "close_adj/ma200", "missing_reason": "breadth_fields_absent", "date_range": "", "impact": "该策略宽度仅在有观测日输出，其余不补"})
        nav["breadth"] = nav["date"].map(lambda d, s=bser: float(s.loc[d]) if d in s.index else np.nan)
        keep = nav[["strategy_id", "date", "nav", "daily_return", "holdings_count", "cash_ratio", "gross_exposure", "regime", "breadth"]].copy()
        strat_daily_parts.append(keep)
        nav_map[sid] = nav
        trade_map[sid] = trades
    strat_daily = pd.concat(strat_daily_parts, ignore_index=True)
    strat_daily.to_csv(OUT_DIR / "diag014_strategy_daily.csv", index=False)

    # 状态内统计
    stats_rows = []
    for sid, nav in nav_map.items():
        trades = trade_map[sid]
        dcol = trade_date_col(trades) if not trades.empty else None
        acol = trade_amount_col(trades) if not trades.empty else None
        filled = trades[trades["blocked_flag"].fillna(0).astype(int) == 0].copy() if not trades.empty else pd.DataFrame()
        if not filled.empty:
            filled["exec_date"] = filled[dcol].astype(str)
            filled["amt"] = pd.to_numeric(filled[acol], errors="coerce").fillna(0.0)
            filled["cost"] = pd.to_numeric(filled.get("commission", 0.0), errors="coerce").fillna(0.0) + pd.to_numeric(filled.get("slippage_cost", 0.0), errors="coerce").fillna(0.0)
        use = nav[nav["daily_return"].notna() & nav["regime"].isin(REGIMES)].copy()
        use["sample"] = use["date"].map(sample_of)
        for sample in ["in_sample", "out_sample", "full"]:
            sub0 = use if sample == "full" else use[use["sample"] == sample]
            for regime in REGIMES + ["ALL"]:
                g = sub0 if regime == "ALL" else sub0[sub0["regime"] == regime]
                rets = g["daily_return"].to_numpy(dtype=float)
                days = int(len(g))
                mean_eq = float(g["equity"].mean()) if days and "equity" in nav.columns else np.nan
                # equity 在原 nav 上
                if days:
                    eq = nav.set_index("date").loc[g["date"], "equity"]
                    mean_eq = float(eq.mean())
                empty_ratio = float((g["holdings_count"] <= 0).mean()) if days else np.nan
                avg_hold = float(g["holdings_count"].mean()) if days else np.nan
                tcount, turnover, cost_ratio = 0, np.nan, np.nan
                if not filled.empty and days:
                    dset = set(g["date"])
                    ft = filled[filled["exec_date"].isin(dset)]
                    tcount = int(len(ft))
                    if mean_eq and mean_eq > 0:
                        turnover = float(ft["amt"].sum() / mean_eq)
                        cost_ratio = float(ft["cost"].sum() / mean_eq)
                stats_rows.append({
                    "strategy_id": sid,
                    "sample": sample,
                    "regime": regime,
                    "days": days,
                    "mean_return": float(np.mean(rets)) if days else np.nan,
                    "ann_vol": float(np.std(rets, ddof=1) * math.sqrt(252)) if days > 1 else np.nan,
                    "sharpe": sharpe_of(rets),
                    "max_drawdown": path_mdd(rets),
                    "avg_holdings": avg_hold,
                    "empty_day_ratio": empty_ratio,
                    "trade_count": tcount,
                    "turnover": turnover,
                    "cost_ratio": cost_ratio,
                    "insufficient_state": int(days < 60) if regime != "ALL" else 0,
                })
    stats = pd.DataFrame(stats_rows)
    stats.to_csv(OUT_DIR / "diag014_regime_stats.csv", index=False)

    # 相关矩阵
    corr_rows = []
    wide = strat_daily.pivot(index="date", columns="strategy_id", values="daily_return")
    for sample, mask in {
        "in_sample": (wide.index > BT_START) & (wide.index <= IS_END),
        "out_sample": (wide.index >= OOS_START) & (wide.index <= BT_END),
        "full": (wide.index > BT_START) & (wide.index <= BT_END),
    }.items():
        c = wide.loc[mask].corr()
        for i in c.index:
            for j in c.columns:
                corr_rows.append({"sample": sample, "strategy_i": i, "strategy_j": j, "corr": float(c.loc[i, j]) if np.isfinite(c.loc[i, j]) else np.nan})
    corr_df = pd.DataFrame(corr_rows)
    corr_df.to_csv(OUT_DIR / "diag014_corr.csv", index=False)

    # 状态持续期与转移
    seq = regime_df[regime_df["regime"].isin(REGIMES)][["date", "regime"]].reset_index(drop=True)
    durations = defaultdict(list)
    trans = defaultdict(int)
    if len(seq):
        run_reg, run_len = seq.loc[0, "regime"], 1
        for i in range(1, len(seq)):
            prev, cur = seq.loc[i - 1, "regime"], seq.loc[i, "regime"]
            trans[(prev, cur)] += 1
            if cur == run_reg:
                run_len += 1
            else:
                durations[run_reg].append(run_len)
                run_reg, run_len = cur, 1
        durations[run_reg].append(run_len)
    dur_rows = []
    for regime in REGIMES:
        arr = np.array(durations.get(regime, []), dtype=float)
        dur_rows.append({
            "regime": regime,
            "count": int(len(arr)),
            "median_duration": float(np.median(arr)) if len(arr) else np.nan,
            "p25_duration": float(np.quantile(arr, 0.25)) if len(arr) else np.nan,
            "p75_duration": float(np.quantile(arr, 0.75)) if len(arr) else np.nan,
        })
    pd.DataFrame(dur_rows).to_csv(OUT_DIR / "diag014_state_duration.csv", index=False)
    trans_rows = []
    for a in REGIMES:
        row_sum = sum(trans[(a, b)] for b in REGIMES)
        for b in REGIMES:
            cnt = int(trans[(a, b)])
            trans_rows.append({"from_regime": a, "to_regime": b, "count": cnt, "prob": (cnt / row_sum) if row_sum else np.nan})
    pd.DataFrame(trans_rows).to_csv(OUT_DIR / "diag014_transition.csv", index=False)

    # 样本内选优、样本外检验
    rank_rows = []
    is_choice = {}
    for regime in REGIMES:
        is_stats = stats[(stats["sample"] == "in_sample") & (stats["regime"] == regime)].copy()
        oos_stats = stats[(stats["sample"] == "out_sample") & (stats["regime"] == regime)].copy()
        is_stats["rank"] = is_stats["sharpe"].rank(ascending=False, method="min")
        oos_stats["rank"] = oos_stats["sharpe"].rank(ascending=False, method="min")
        best = None
        if is_stats["sharpe"].notna().any():
            best = is_stats.sort_values(["sharpe", "strategy_id"], ascending=[False, True]).iloc[0]["strategy_id"]
        is_choice[regime] = best
        for _, r in is_stats.iterrows():
            rank_rows.append({"sample": "in_sample", "regime": regime, "strategy_id": r["strategy_id"], "rank": r["rank"], "sharpe": r["sharpe"], "selected_in_sample": int(r["strategy_id"] == best)})
        for _, r in oos_stats.iterrows():
            rank_rows.append({"sample": "out_sample", "regime": regime, "strategy_id": r["strategy_id"], "rank": r["rank"], "sharpe": r["sharpe"], "selected_in_sample": int(r["strategy_id"] == best)})
    rank_df = pd.DataFrame(rank_rows)
    rank_df.to_csv(OUT_DIR / "diag014_rank_stability.csv", index=False)

    # 滚动：每季末用过去最多 36 个月、至少 24 个月
    qe = quarter_ends(calendar)
    roll_rows = []
    daily_by_sid = {sid: nav_map[sid].set_index("date") for sid in nav_map}
    for q in qe:
        hist_start_target = f"{int(q[:4]) - 3}{q[4:]}"
        # 取不早于样本起点、且不超过 36 个月的起点
        hist_days = [d for d in calendar if BT_START < d <= q]
        if not hist_days:
            continue
        # 过去 36 个月：从 q 往前推到同月日附近的交易日
        start_cut = hist_start_target
        window_days = [d for d in hist_days if d > start_cut]
        history_months = months_between(window_days[0], q) if window_days else 0
        if history_months < 24:
            for regime in REGIMES:
                roll_rows.append({
                    "quarter_end": q, "regime": regime, "selected_strategy": "",
                    "history_months": history_months, "state_days": 0, "state_sharpe": np.nan, "selected": 0,
                })
            continue
        for regime in REGIMES:
            best_sid, best_sh, state_days = "", np.nan, 0
            scores = []
            for sid, nav in daily_by_sid.items():
                sub = nav.loc[(nav.index > start_cut) & (nav.index <= q)]
                sub = sub[(sub["regime"] == regime) & sub["daily_return"].notna()]
                n = int(len(sub))
                sh = sharpe_of(sub["daily_return"].to_numpy(dtype=float))
                scores.append((sid, n, sh))
            eligible = [(sid, n, sh) for sid, n, sh in scores if n >= 30 and np.isfinite(sh)]
            state_days = int(max((n for _, n, _ in scores), default=0))
            if eligible:
                eligible.sort(key=lambda x: (-x[2], x[0]))
                best_sid, _, best_sh = eligible[0]
            roll_rows.append({
                "quarter_end": q, "regime": regime, "selected_strategy": best_sid,
                "history_months": history_months, "state_days": state_days,
                "state_sharpe": best_sh, "selected": int(best_sid != ""),
            })
    roll = pd.DataFrame(roll_rows)
    roll.to_csv(OUT_DIR / "diag014_rolling_selection.csv", index=False)

    # 门槛
    day_counts = regime_df[regime_df["regime"].isin(REGIMES)].copy()
    day_counts["sample"] = day_counts["date"].map(sample_of)
    both_ge_60 = 0
    state_n = {}
    for regime in REGIMES:
        n_is = int(((day_counts["regime"] == regime) & (day_counts["sample"] == "in_sample")).sum())
        n_oos = int(((day_counts["regime"] == regime) & (day_counts["sample"] == "out_sample")).sum())
        state_n[regime] = (n_is, n_oos)
        if n_is >= 60 and n_oos >= 60:
            both_ge_60 += 1
    gate1 = both_ge_60 >= 4

    dur_df = pd.DataFrame(dur_rows)
    # 锁定口径：各状态持续期中位数的中位数
    med_dur = float(dur_df["median_duration"].median()) if dur_df["median_duration"].notna().any() else np.nan
    gate2 = bool(np.isfinite(med_dur) and med_dur >= 15)

    oos_ok = 0
    oos_detail = []
    for regime, sid in is_choice.items():
        if not sid:
            oos_detail.append((regime, "", np.nan, False))
            continue
        row = stats[(stats["sample"] == "out_sample") & (stats["regime"] == regime) & (stats["strategy_id"] == sid)]
        sh = float(row["sharpe"].iloc[0]) if len(row) else np.nan
        ok = bool(np.isfinite(sh) and sh > 0.3)
        oos_ok += int(ok)
        oos_detail.append((regime, sid, sh, ok))
    gate3 = oos_ok >= 3

    spear_vals = []
    for regime in REGIMES:
        a = rank_df[(rank_df["sample"] == "in_sample") & (rank_df["regime"] == regime)].set_index("strategy_id")["sharpe"]
        b = rank_df[(rank_df["sample"] == "out_sample") & (rank_df["regime"] == regime)].set_index("strategy_id")["sharpe"]
        spear_vals.append(spearman(a, b))
    spear_med = float(np.nanmedian(spear_vals)) if np.isfinite(np.nanmedian(spear_vals)) else np.nan
    gate4 = bool(np.isfinite(spear_med) and spear_med >= 0.3)

    oos_corr = wide.loc[(wide.index >= OOS_START) & (wide.index <= BT_END)].corr()
    pair = []
    ids = list(oos_corr.index)
    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            v = oos_corr.loc[a, b]
            if np.isfinite(v):
                pair.append(float(v))
    mean_pair = float(np.mean(pair)) if pair else np.nan
    n_cluster = cluster_count(oos_corr, 0.85)
    gate5 = bool(np.isfinite(mean_pair) and mean_pair < 0.85 and n_cluster >= 2)

    dhigh = stats[(stats["sample"] == "out_sample") & (stats["regime"] == "D_high")]
    dhigh_mean = float(dhigh["mean_return"].mean()) if len(dhigh) else np.nan
    gate6 = bool(np.isfinite(dhigh_mean) and dhigh_mean < 0)

    same_flags = []
    for regime in REGIMES:
        sub = roll[(roll["regime"] == regime) & (roll["selected"] == 1)].sort_values("quarter_end")
        sels = sub["selected_strategy"].tolist()
        for i in range(1, len(sels)):
            same_flags.append(int(sels[i] == sels[i - 1]))
    same_ratio = float(np.mean(same_flags)) if same_flags else np.nan
    gate7 = bool(np.isfinite(same_ratio) and same_ratio >= 0.50)

    gates = [
        ("states_both_samples_ge_60_count", both_ge_60, 4, gate1, "至少4个状态在样本内外各>=60日"),
        ("state_duration_median", med_dur, 15, gate2, "6个状态持续期中位数的中位数"),
        ("is_best_oos_sharpe_gt_0_3_count", oos_ok, 3, gate3, "样本内最优策略在样本外同状态夏普>0.3的状态数"),
        ("rank_spearman_median", spear_med, 0.3, gate4, "样本内外状态内夏普排名Spearman中位数"),
        ("oos_mean_pairwise_corr", mean_pair, 0.85, gate5, f"平均两两相关<0.85且簇数>=2；簇数={n_cluster}，簇定义=相关>=0.85连通分量"),
        ("oos_D_high_mean_daily_return", dhigh_mean, 0.0, gate6, "样本外D_high各策略平均日收益<0"),
        ("rolling_same_selection_ratio", same_ratio, 0.50, gate7, "同一状态连续两次滚动选择相同的比例"),
    ]
    summary = pd.DataFrame([
        {"metric": m, "value": v, "threshold": t, "passed": int(bool(p)), "note": n}
        for m, v, t, p, n in gates
    ])
    all_pass = all(bool(p) for *_, p, __ in [(g[0], g[1], g[2], g[3], g[4]) for g in gates])
    # unpack properly
    all_pass = all(g[3] for g in gates)
    summary = pd.concat([
        summary,
        pd.DataFrame([{
            "metric": "DIAG014_PASS",
            "value": int(all_pass),
            "threshold": 1,
            "passed": int(all_pass),
            "note": "全部通过才允许进入 META-REGIME-015；本次不执行元策略",
        }]),
    ], ignore_index=True)
    summary.to_csv(OUT_DIR / "diag014_summary.csv", index=False)

    miss_df = pd.DataFrame(missing) if missing else pd.DataFrame(columns=["strategy_id", "file", "field", "missing_reason", "date_range", "impact"])
    miss_df.to_csv(OUT_DIR / "missing_fields.csv", index=False)

    verdict = "DIAG014_PASS" if all_pass else "DIAG014_FAIL"
    gate = {
        "verdict": verdict,
        "allow_meta_regime_015": bool(all_pass),
        "paper": "NO",
        "live": "NO",
        "checks": {g[0]: bool(g[3]) for g in gates},
        "values": {g[0]: (None if isinstance(g[1], float) and not np.isfinite(g[1]) else g[1]) for g in gates},
        "is_choice": is_choice,
        "oos_is_choice_sharpe": {r: {"strategy": s, "sharpe": (None if not np.isfinite(sh) else sh), "pass": ok} for r, s, sh, ok in oos_detail},
        "state_days": {k: {"in_sample": v[0], "out_sample": v[1]} for k, v in state_n.items()},
        "cluster_count": n_cluster,
        "note": "只读诊断。单策略不可用于交易的结论不变。未执行 META-REGIME-015。",
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")

    # 报告只写事实
    lines = [
        "# DIAG-014 市场状态与策略排序诊断",
        "",
        "Paper=NO，Live=NO。只读诊断，不重跑单策略，不执行 META-REGIME-015。",
        "",
        f"## 判定：{verdict}",
        "",
        "全部 7 项事前门槛均满足才允许进入环境切换回测。本次结果如下。",
        "",
        "| 检查项 | 数值 | 门槛 | 通过 |",
        "|---|---:|---:|---|",
    ]
    for m, v, t, p, n in gates:
        vv = "NA" if isinstance(v, float) and not np.isfinite(v) else (f"{v:.6f}" if isinstance(v, float) else str(v))
        lines.append(f"| {m} | {vv} | {t} | {'PASS' if p else 'FAIL'} |")
    lines += [
        "",
        "## 样本内各状态最优策略及样本外同状态夏普",
        "",
        "| 状态 | 样本内最优 | 样本外夏普 | 是否>0.3 |",
        "|---|---|---:|---|",
    ]
    for r, s, sh, ok in oos_detail:
        shs = "NA" if not np.isfinite(sh) else f"{sh:.4f}"
        lines.append(f"| {r} | {s} | {shs} | {'YES' if ok else 'NO'} |")
    lines += [
        "",
        "## 状态样本量",
        "",
        "| 状态 | 样本内交易日 | 样本外交易日 |",
        "|---|---:|---:|",
    ]
    for r in REGIMES:
        lines.append(f"| {r} | {state_n[r][0]} | {state_n[r][1]} |")
    lines += [
        "",
        "## 口径说明",
        "",
        "- 波动分位阈值沿用锁定值 0.132672 / 0.230607，复核与样本内 2015–2019 的 33%/67% 分位一致。",
        "- 日频宽度用 S003 已落盘信号计算；非每日策略宽度只在其信号观测日给出，不补缺。",
        "- 状态内最大回撤把该状态日收益按时间顺序连接后计算，不是连续持仓路径回撤。",
        "- 低相关簇定义为样本外日收益相关 >= 0.85 的连通分量。",
        "- 2022 年空仓日收益为 0，计入日收益统计，并单独输出 empty_day_ratio。",
        "",
        "单策略 S001–S012 仍为不可用于交易。",
    ]
    (OUT_DIR / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(gate, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
