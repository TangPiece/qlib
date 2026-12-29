# -*- coding: utf-8 -*-
"""智谱冻结的「盈利趋势」月频研究。

前七个方向已经关闭，本脚本不改它们的参数。
股票池是中证800。信号是 ROE 和毛利率相对 63 个成交日前的变化，不是这两个字段的水平值。
训练起点是成分数第一次不少于 700 的月末，算出后冻结。
Paper=NO，Live=NO。不改 Forward。

库内 open/close 已是连续复权价。未复权价 = 复权价 / factor，只用于涨跌停和 1 元过滤。
"""

from __future__ import annotations

import json
import math
import sys
from bisect import bisect_left, bisect_right
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zhipu_smr_csi800_v1 as H  # 复用已核对过的日历读取、滚动统计和换仓记账

DATA_ROOT = H.DATA_ROOT
OUT_DIR = Path(__file__).resolve().parent / "factor_lab_output" / "Zhipu_FM_CSI800_v1"

# 训练终点固定。起点等成分数第一次达到 700 后再冻结，不把空仓月份算进训练。
TRAIN_END = "2016-12-30"
VALID_START, VALID_END = "2017-01-03", "2021-12-31"
OOS_START, OOS_END = "2022-01-04", "2026-12-15"
# 2009 年起切片，让 2011 年 8 月之前有足够成交日，避免把老股票误判成次新。
SLICE_START, SLICE_END = "2005-01-04", "2026-12-15"

BUY_COST = 0.0018
SELL_COST = 0.0022
FWD_STEPS = 21
FWD_MAX_GAP = 35
# 过滤后不足 500 只就跳过。回归样本再少于 30 只时残差没有横截面含义，同样跳过。
ELIGIBLE_MIN = 500
REG_MIN = 30
HOLD_MIN = 80
HOLD_MAX = 100
BUFFER_RANK = 150
LISTING_DAYS = 243
MIN_TRAIN_MONTHS = 60
MEMBER_MIN = 700
WINDOW = 20
MIN_WINDOW = 15
# 63 个成交日大约一个季度，126 个成交日是再往前一个季度。
LAG_NEAR = 63
LAG_FAR = 126


def month_end_indices(dates: list[str], start: str) -> list[int]:
    """每个自然月的最后交易日，且下一天仍在日历内，才能在次月开盘成交。"""
    last = {}
    for i, ds in enumerate(dates):
        if ds < start or ds > OOS_END or i + 1 >= len(dates):
            continue
        last[ds[:7]] = i
    return sorted(last.values())


def in_span(ds: str, start: str, end: str) -> bool:
    return start <= ds <= end


def rank01(values: np.ndarray) -> np.ndarray:
    """升序秩归一化到 [0, 1]。并列取平均秩。只有一只股票时记 0.5。"""
    n = len(values)
    if n <= 1:
        return np.full(n, 0.5)
    ranks = pd.Series(values).rank(method="average").to_numpy()
    return (ranks - 1.0) / (n - 1.0)


def lag_field(values: np.ndarray, tradable: np.ndarray, sigs: list[int], lag: int) -> np.ndarray:
    """在每只股票自己的成交日上，取信号日往前第 lag 个成交日的字段值。"""
    out = np.full((len(sigs), values.shape[1]), np.nan, dtype=np.float64)
    sig_arr = np.asarray(sigs)
    for j in range(values.shape[1]):
        vidx = np.flatnonzero(tradable[:, j])
        if vidx.size <= lag:
            continue
        pos = np.searchsorted(vidx, sig_arr, side="right") - 1
        ok = pos >= lag
        if not np.any(ok):
            continue
        src = vidx[pos[ok] - lag]
        out[np.flatnonzero(ok), j] = values[src, j]
    return out


def build_targets(sigs, dates, codes, member, score, amount20, volume, raw_close, limit_up, limit_down, bad3, age_ok, reg_ok):
    """月频建仓。缓冲到前 150 名，可买不足 80 只则跳过并维持上期。"""
    code_ix = {c: j for j, c in enumerate(codes)}
    held: set[str] = set()
    out = {}
    for t in sigs:
        if not reg_ok[t]:
            out[t] = {"skip": True, "reason": "eligible<500", "target": sorted(held)}
            continue
        mem = member[t]
        amt = amount20[t]
        mem_amt = amt[mem & np.isfinite(amt)]
        thr = float(np.nanpercentile(mem_amt, 10)) if mem_amt.size else np.inf
        eligible = []
        sc = score[t]
        for j, code in enumerate(codes):
            if not mem[j] or not np.isfinite(sc[j]) or not age_ok[t, j] or bad3[t, j]:
                continue
            px = raw_close[t, j]
            if not np.isfinite(px) or px < 1.0:
                continue
            if (not np.isfinite(amt[j])) or amt[j] <= thr:
                continue
            eligible.append(j)
        if not eligible:
            out[t] = {"skip": True, "reason": "no_eligible", "target": sorted(held)}
            continue
        order = np.argsort(-sc[np.array(eligible)], kind="mergesort")
        rank = {eligible[k]: r + 1 for r, k in enumerate(order)}
        ranked_codes = [codes[eligible[k]] for k in order]
        forced = []
        for code in held:
            j = code_ix[code]
            vol = volume[t, j]
            # 跌停或当日无成交都不能卖，持仓顺延到下一次真正成交。
            halted = (not np.isfinite(vol)) or vol <= 0
            if limit_down[t, j] or halted:
                forced.append(code)
        forced_set = set(forced)
        kept = list(forced)
        for code in held:
            if code in forced_set:
                continue
            rnk = rank.get(code_ix[code])
            if rnk is not None and rnk <= BUFFER_RANK:
                kept.append(code)
        kept_set = set(kept)
        for code in ranked_codes:
            if len(kept) >= HOLD_MAX:
                break
            if code in kept_set:
                continue
            if limit_up[t, code_ix[code]]:
                continue
            kept.append(code)
            kept_set.add(code)
        if len(forced) >= HOLD_MAX:
            kept = list(forced)
        if len(kept) < HOLD_MIN:
            out[t] = {"skip": True, "reason": "tradable<80", "target": sorted(held), "n_candidate": len(kept)}
            continue
        held = set(kept)
        out[t] = {"skip": False, "reason": "rebalance", "target": kept, "n": len(kept)}
    return out


def run_book(day_start, day_end, decisions, dates, codes, adj_open, adj_close, volume, ffill_close, bench, charge_cost):
    """从现金跑一段月频组合。段末按收盘计入一次卖出成本，仓位不带入下一段。"""
    ix = {c: j for j, c in enumerate(codes)}
    weights = {}
    cash_w = 1.0
    nav = 1.0
    exec_of = {t + 1: t for t in decisions if t + 1 < len(dates)}
    rows = []
    turns = []
    last_day = day_end - 1
    for d in range(day_start, day_end):
        nav_before = nav
        mult_open = {}
        for code in weights:
            j = ix[code]
            prev = ffill_close[d - 1, j] if d else np.nan
            px, vol = adj_open[d, j], volume[d, j]
            if H.tradable_open(vol, px) and np.isfinite(prev) and prev > 0:
                mult_open[code] = px / prev
            else:
                mult_open[code] = 1.0
        weights, cash_w, g_open = H.apply_growth(weights, cash_w, mult_open)
        nav *= g_open
        sell_w = buy_w = 0.0
        traded = False
        if d in exec_of:
            dec = decisions[exec_of[d]]
            if not dec.get("skip"):
                prev_codes = set(weights)
                filled = []
                for code in dec["target"]:
                    j = ix[code]
                    can = H.tradable_open(volume[d, j], adj_open[d, j])
                    if code in prev_codes and not can:
                        filled.append(code)
                    elif can:
                        filled.append(code)
                if len(filled) >= HOLD_MIN:
                    traded = True
                    w_old = dict(weights)
                    w_new = {c: 1.0 / len(filled) for c in filled}
                    for code, w in w_old.items():
                        sell_w += max(w - w_new.get(code, 0.0), 0.0)
                    for code, w in w_new.items():
                        buy_w += max(w - w_old.get(code, 0.0), 0.0)
                    nav *= 1.0 - ((SELL_COST * sell_w + BUY_COST * buy_w) if charge_cost else 0.0)
                    weights = w_new
                    cash_w = 0.0
            turns.append(
                {
                    "date": dates[d],
                    "signal_date": dates[exec_of[d]],
                    "sell_turnover": sell_w,
                    "buy_turnover": buy_w,
                    "traded": traded,
                    "n": len(weights),
                    "reason": decisions[exec_of[d]].get("reason"),
                }
            )
        mult_close = {}
        for code in list(weights):
            j = ix[code]
            op, cl, vol = adj_open[d, j], adj_close[d, j], volume[d, j]
            prev = ffill_close[d - 1, j] if d else np.nan
            if H.tradable_open(vol, op) and np.isfinite(cl) and cl > 0 and op > 0:
                mult_close[code] = cl / op
            elif (not H.tradable_open(vol, op)) and np.isfinite(prev) and prev > 0 and np.isfinite(cl) and cl > 0:
                mult_close[code] = cl / prev
            else:
                mult_close[code] = 1.0
        weights, cash_w, g_close = H.apply_growth(weights, cash_w, mult_close)
        nav *= g_close
        if d == last_day and charge_cost:
            nav *= 1.0 - SELL_COST * sum(weights.values())
        bprev = bench[d - 1] if d else np.nan
        bnow = bench[d]
        r_b = bnow / bprev - 1.0 if np.isfinite(bprev) and bprev > 0 and np.isfinite(bnow) and bnow > 0 else 0.0
        rows.append({"date": dates[d], "r_p": nav / nav_before - 1.0, "r_b": r_b, "r_ex": nav / nav_before - 1.0 - r_b, "nav": nav, "n": len(weights)})
    return {"daily": pd.DataFrame(rows), "turns": pd.DataFrame(turns)}


def summarize_excess(daily: pd.DataFrame, turns: pd.DataFrame) -> dict:
    """日超额算术差、252 日年化、Sharpe 无风险利率为 0。"""
    if daily.empty:
        return {"n_days": 0}
    r = daily["r_ex"].to_numpy(dtype=float)
    mean = float(np.mean(r))
    std = float(np.std(r, ddof=1)) if len(r) > 1 else float("nan")
    nev = np.cumprod(1.0 + r)
    peak = np.maximum.accumulate(nev)
    mdd = float(-(nev / peak - 1.0).min())
    sell_mean = float(turns["sell_turnover"].mean()) if len(turns) else float("nan")
    yearly = {}
    tmp = daily.copy()
    tmp["year"] = tmp["date"].str.slice(0, 4)
    for year, g in tmp.groupby("year"):
        yearly[year] = float(g["r_ex"].mean() * 252.0)
    return {
        "n_days": int(len(r)),
        "start": daily["date"].iloc[0],
        "end": daily["date"].iloc[-1],
        "ann_excess": mean * 252.0,
        "excess_sharpe": mean / std * math.sqrt(252.0) if std and np.isfinite(std) and std > 0 else float("nan"),
        "mdd": mdd,
        "sell_turnover_mean": sell_mean,
        "n_rebalance": int(len(turns)),
        "nav_end": float(daily["nav"].iloc[-1]),
        "yearly_ann_excess": yearly,
    }


def ic_stats(sig_idx, z_a, z_b, fwd, score):
    """训练段用的秩 IC，以及前 100 与后 100 的标签收益差。"""
    ics_a, ics_b, ics_s, spreads = [], [], [], []
    for t in sig_idx:
        ics_a.append(H.spearman(z_a[t], fwd[t]))
        ics_b.append(H.spearman(z_b[t], fwd[t]))
        if score is not None:
            ics_s.append(H.spearman(score[t], fwd[t]))
            mask = np.isfinite(score[t]) & np.isfinite(fwd[t])
            if int(mask.sum()) >= 200:
                vals, fut = score[t][mask], fwd[t][mask]
                order = np.argsort(-vals, kind="mergesort")
                spreads.append(float(fut[order[:100]].mean() - fut[order[-100:]].mean()))

    def pack(xs):
        arr = np.array([x for x in xs if np.isfinite(x)], dtype=float)
        if arr.size == 0:
            return float("nan"), 0, float("nan")
        mu = float(arr.mean())
        sd = float(arr.std(ddof=1)) if arr.size > 1 else float("nan")
        return mu, int(arr.size), (mu / sd if np.isfinite(sd) and sd > 0 else float("nan"))

    a_mu, a_n, _ = pack(ics_a)
    b_mu, b_n, _ = pack(ics_b)
    s_mu, s_n, s_ir = pack(ics_s)
    sp = np.array(spreads, dtype=float)
    return {
        "ic_a": a_mu,
        "ic_b": b_mu,
        "ic_a_n": a_n,
        "ic_b_n": b_n,
        "ic_score": s_mu,
        "ic_score_n": s_n,
        "icir_score": s_ir,
        "top_bottom_spread": float(sp.mean()) if sp.size else float("nan"),
        "top_bottom_n": int(sp.size),
    }


def json_ready(obj):
    return H.json_ready(obj)


def main() -> None:
    H.self_test()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    full_cal = H.load_calendar()
    cal_pos = {d: i for i, d in enumerate(full_cal)}
    dates = [d for d in full_cal if SLICE_START <= d <= SLICE_END]
    origin = cal_pos[dates[0]]
    print(f"日历 {dates[0]} ~ {dates[-1]} n={len(dates)}", flush=True)
    spans = {}
    for line in (DATA_ROOT / "instruments" / "csi800.txt").read_text().splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        code, start, end = parts[0].lower(), parts[1], parts[2]
        if end < SLICE_START or start > SLICE_END:
            continue
        spans.setdefault(code, []).append((start, end))
    codes = sorted(spans)
    print(f"中证800窗口内代码 {len(codes)}", flush=True)
    t_len, n = len(dates), len(codes)
    member = np.zeros((t_len, n), dtype=bool)
    for j, code in enumerate(codes):
        for start, end in spans[code]:
            i0, i1 = bisect_left(dates, start), bisect_right(dates, end)
            if i0 < i1:
                member[i0:i1, j] = True

    # 规格要求先冻结训练起点：最早一个成分数不少于 700、且不晚于训练终点的月末。
    candidate_sigs = month_end_indices(dates, "2007-01-01")
    first_t = None
    for t in candidate_sigs:
        if int(member[t].sum()) >= MEMBER_MIN and dates[t] <= TRAIN_END:
            first_t = t
            break
    if first_t is None:
        raise RuntimeError("训练窗口内没有成分数达到 700 的月末")
    train_signal_date = dates[first_t]
    n_first = int(member[first_t].sum())
    freeze = {
        "train_signal_start": train_signal_date,
        "members_on_first_signal": n_first,
        "rule": "最早一个中证800成分数不少于700的月末交易日，且不晚于2016-12-30",
    }
    (OUT_DIR / "frozen_train_start.json").write_text(json.dumps(freeze, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"冻结首个信号日 {train_signal_date} 成分 {n_first}", flush=True)
    sigs = month_end_indices(dates, train_signal_date)
    if not sigs or dates[sigs[0]] != train_signal_date:
        raise RuntimeError(f"首个信号日与冻结日期不一致：{dates[sigs[0]] if sigs else '无'}")
    print(f"月信号 {len(sigs)} {dates[sigs[0]]} ~ {dates[sigs[-1]]}", flush=True)

    fields = ["open", "high", "low", "close", "volume", "amount", "factor", "roe", "gross_margin"]
    cube = {name: np.full((t_len, n), np.nan) for name in fields}
    for j, code in enumerate(codes):
        if j % 400 == 0:
            print(f"读取 {j}/{n}", flush=True)
        base = DATA_ROOT / "features" / code
        for name in fields:
            arr, _start = H.read_bin_aligned(base / f"{name}.day.bin", origin, t_len)
            cube[name][:, j] = arr
    bench, _ = H.read_bin_aligned(DATA_ROOT / "features" / "sh000906" / "close.day.bin", origin, t_len)
    if not np.isfinite(bench).any():
        raise RuntimeError("中证800指数 sh000906 没有收盘价")

    # 复权价直接用库内 OHLC。factor 只还原未复权价。
    factor = cube["factor"].copy()
    factor[~(np.isfinite(factor) & (factor > 0))] = np.nan
    adj_open = cube["open"].copy()
    adj_close = cube["close"].copy()
    for arr in (adj_open, adj_close):
        arr[~(np.isfinite(arr) & (arr > 0))] = np.nan
    raw_close = cube["close"] / factor
    raw_high = cube["high"] / factor
    raw_low = cube["low"] / factor
    volume = cube["volume"]
    amount = cube["amount"]
    roe = cube["roe"]
    gross_margin = cube["gross_margin"]
    del cube

    amount20, _ = H.rolling_mean_count(amount, WINDOW, MIN_WINDOW)
    ret20 = np.full((t_len, n), np.nan)
    ret20[WINDOW:] = adj_close[WINDOW:] / adj_close[:-WINDOW] - 1.0
    log_amt = np.where(np.isfinite(amount20) & (amount20 > 0), np.log(amount20), np.nan)
    tradable = np.isfinite(volume) & (volume > 0)
    age_ok = np.cumsum(tradable, axis=0) >= LISTING_DAYS
    # 4/8 开头和北交所按 30% 保留。中证800历史成分里通常没有这些代码。
    amps = H.limit_amps(codes, dates)
    raw_ret = np.full((t_len, n), np.nan)
    raw_ret[1:] = raw_close[1:] / raw_close[:-1] - 1.0
    limit_up = (np.round(raw_close, 2) == np.round(raw_high, 2)) & np.isfinite(raw_ret) & (raw_ret >= 0.97 * amps)
    limit_down = (np.round(raw_close, 2) == np.round(raw_low, 2)) & np.isfinite(raw_ret) & (raw_ret <= -0.97 * amps)
    bad = ~tradable
    bad3 = bad.copy()
    bad3[1:] &= bad[:-1]
    bad3[2:] &= bad[:-2]
    bad3[:2] = True

    print("滞后 ROE 和毛利率", flush=True)
    roe_near = lag_field(roe, tradable, sigs, LAG_NEAR)
    roe_far = lag_field(roe, tradable, sigs, LAG_FAR)
    gm_near = lag_field(gross_margin, tradable, sigs, LAG_NEAR)
    gm_far = lag_field(gross_margin, tradable, sigs, LAG_FAR)
    # 两端都有数才算趋势。缺任何一端，这只股票本期没有该因子。
    d_roe = np.where(np.isfinite(roe_near) & np.isfinite(roe_far), roe_near - roe_far, np.nan)
    d_gm = np.where(np.isfinite(gm_near) & np.isfinite(gm_far), gm_near - gm_far, np.nan)
    f_a = np.full((len(sigs), n), np.nan)
    f_b = np.full((len(sigs), n), np.nan)
    sig_pos = {t: s for s, t in enumerate(sigs)}
    for s, t in enumerate(sigs):
        idx_a = np.flatnonzero(member[t] & np.isfinite(d_roe[s]))
        idx_b = np.flatnonzero(member[t] & np.isfinite(d_gm[s]))
        if idx_a.size >= 2:
            f_a[s, idx_a] = rank01(d_roe[s, idx_a])
        if idx_b.size >= 2:
            f_b[s, idx_b] = rank01(d_gm[s, idx_b])
    print(f"趋势覆盖 ROE {int(np.isfinite(f_a).sum())} 毛利率 {int(np.isfinite(f_b).sum())}", flush=True)

    # 过滤只在信号日上做。后 10% 成交额按当日成分股计算。
    filtered = np.zeros((t_len, n), dtype=bool)
    n_filtered = np.zeros(t_len, dtype=np.int32)
    for t in sigs:
        amt = amount20[t]
        mem_amt = amt[member[t] & np.isfinite(amt)]
        thr = float(np.nanpercentile(mem_amt, 10)) if mem_amt.size else np.inf
        px = raw_close[t]
        ok = member[t] & age_ok[t] & ~bad3[t] & np.isfinite(px) & (px >= 1.0) & np.isfinite(amt) & (amt > thr)
        filtered[t] = ok
        n_filtered[t] = int(ok.sum())
    print(f"首个信号日过滤后 {int(n_filtered[sigs[0]])} 只", flush=True)

    fwd = np.full((t_len, n), np.nan)
    valid_open = np.isfinite(adj_open) & (adj_open > 0) & tradable
    # T+1 是信号日之后第 1 个成交日，T+21 是第 21 个，下标要减 1。开盘价用库内复权 open。
    for j in range(n):
        vidx = np.flatnonzero(valid_open[:, j])
        if vidx.size <= FWD_STEPS:
            continue
        pos = np.searchsorted(vidx, np.asarray(sigs), side="right")
        end = pos + FWD_STEPS - 1
        ok = (pos < vidx.size) & (end < vidx.size)
        if not np.any(ok):
            continue
        i1 = vidx[pos[ok]]
        i21 = vidx[end[ok]]
        sig_ok = np.asarray(sigs)[ok]
        keep = (i21 - sig_ok) <= FWD_MAX_GAP
        i1, i21, sig_ok = i1[keep], i21[keep], sig_ok[keep]
        p1 = adj_open[i1, j]
        p21 = adj_open[i21, j]
        good = np.isfinite(p1) & (p1 > 0) & np.isfinite(p21)
        fwd[sig_ok[good], j] = p21[good] / p1[good] - 1.0

    zP = np.full((t_len, n), np.nan)
    zC = np.full((t_len, n), np.nan)
    reg_ok = np.zeros(t_len, dtype=bool)
    reg_n = np.zeros(t_len, dtype=np.int32)
    print("中性化", flush=True)
    for t in sigs:
        s = sig_pos[t]
        if n_filtered[t] < ELIGIBLE_MIN:
            continue
        cols = np.flatnonzero(
            filtered[t] & np.isfinite(f_a[s]) & np.isfinite(f_b[s]) & np.isfinite(log_amt[t]) & np.isfinite(ret20[t])
        )
        reg_n[t] = int(cols.size)
        if cols.size < REG_MIN:
            continue
        controls = np.column_stack([log_amt[t, cols], ret20[t, cols]])
        u_a = H.rank_unit(H.neutralize(f_a[s, cols], controls))
        u_b = H.rank_unit(H.neutralize(f_b[s, cols], controls))
        if not (np.isfinite(u_a).all() and np.isfinite(u_b).all()):
            continue
        zP[t, cols] = u_a
        zC[t, cols] = u_b
        reg_ok[t] = True

    train = [t for t in sigs if in_span(dates[t], train_signal_date, TRAIN_END)]
    valid = [t for t in sigs if in_span(dates[t], VALID_START, VALID_END)]
    oos = [t for t in sigs if in_span(dates[t], OOS_START, OOS_END)]
    n_train_ok = int(reg_ok[train].sum()) if train else 0
    print(
        f"信号 train/valid/oos {len(train)}/{len(valid)}/{len(oos)} 回归可用 {int(reg_ok[sigs].sum())} 训练有效月 {n_train_ok}",
        flush=True,
    )
    raw_ic = ic_stats(train, zP, zC, fwd, None)
    ic_a, ic_b = raw_ic["ic_a"], raw_ic["ic_b"]
    months_ok = n_train_ok >= MIN_TRAIN_MONTHS
    weight_ok = bool(months_ok and np.isfinite(ic_a) and np.isfinite(ic_b) and (max(ic_a, 0.0) + max(ic_b, 0.0)) > 0)
    if weight_ok:
        w_raw = max(ic_a, 0.0) / (max(ic_a, 0.0) + max(ic_b, 0.0))
        # 0.5 向上取整到 0.05，再限制在 0.05 到 0.95，避免合成因子退化成单因子。
        w_a = math.floor(w_raw / 0.05 + 0.5) * 0.05
        w_a = float(min(0.95, max(0.05, w_a)))
        w_b = float(1.0 - w_a)
    else:
        w_raw = w_a = w_b = float("nan")
    print(f"IC_A={ic_a} IC_B={ic_b} w=({w_a},{w_b})", flush=True)
    score = np.full((t_len, n), np.nan)
    if weight_ok:
        for t in sigs:
            if reg_ok[t]:
                score[t] = w_a * zP[t] + w_b * zC[t]
    train_ic = ic_stats(train, zP, zC, fwd, score if weight_ok else None)
    single_vals = [x for x in (ic_a, ic_b) if np.isfinite(x)]
    gate1 = {
        "rank_ic": train_ic["ic_score"],
        "rank_ic_pass": bool(np.isfinite(train_ic["ic_score"]) and train_ic["ic_score"] >= 0.02),
        "icir": train_ic["icir_score"],
        "icir_pass": bool(np.isfinite(train_ic["icir_score"]) and train_ic["icir_score"] >= 0.25),
        "top_bottom_spread": train_ic["top_bottom_spread"],
        "top_bottom_pass": bool(np.isfinite(train_ic["top_bottom_spread"]) and train_ic["top_bottom_spread"] >= 0),
        "max_single_ic": float(max(single_vals)) if single_vals else float("nan"),
        "single_ic_pass": bool(np.isfinite(ic_a) and np.isfinite(ic_b) and max(ic_a, ic_b) >= 0.015),
        "valid_months": n_train_ok,
        "valid_months_pass": months_ok,
        "weight_rule_pass": bool(np.isfinite(ic_a) and np.isfinite(ic_b) and (max(ic_a, 0.0) + max(ic_b, 0.0)) > 0),
    }
    gate1["pass"] = bool(
        weight_ok
        and gate1["rank_ic_pass"]
        and gate1["icir_pass"]
        and gate1["top_bottom_pass"]
        and gate1["single_ic_pass"]
        and gate1["valid_months_pass"]
    )

    ffill_close = H.ffill_2d(adj_close)
    books = {}
    if weight_ok:
        parts = [("train", train, valid), ("valid", valid, oos), ("oos", oos, [])]
        for name, sig_list, nxt in parts:
            if not sig_list:
                continue
            decisions = build_targets(
                sig_list, dates, codes, member, score, amount20, volume, raw_close, limit_up, limit_down, bad3, age_ok, reg_ok
            )
            d0 = sig_list[0] + 1
            d1 = (nxt[0] + 1) if nxt else len(dates)
            print(f"回测 {name} {dates[d0]} ~ {dates[d1 - 1]}", flush=True)
            net = run_book(d0, d1, decisions, dates, codes, adj_open, adj_close, volume, ffill_close, bench, True)
            gross = run_book(d0, d1, decisions, dates, codes, adj_open, adj_close, volume, ffill_close, bench, False)
            books[name] = {
                "net": summarize_excess(net["daily"], net["turns"]),
                "gross": summarize_excess(gross["daily"], gross["turns"]),
                "daily": net["daily"],
                "turns": net["turns"],
            }
            net["daily"].to_csv(OUT_DIR / f"nav_{name}.csv", index=False)
            net["turns"].to_csv(OUT_DIR / f"turns_{name}.csv", index=False)

    def gate_port(stats):
        if not stats or stats.get("n_days", 0) == 0:
            return {"pass": False}
        yearly = stats.get("yearly_ann_excess", {})
        neg_years = [y for y, v in yearly.items() if y >= "2017" and y <= "2021" and np.isfinite(v) and v < 0]
        flags = {
            "ann_excess": stats["ann_excess"],
            "ann_excess_pass": bool(np.isfinite(stats["ann_excess"]) and stats["ann_excess"] >= 0.04),
            "excess_sharpe": stats["excess_sharpe"],
            "excess_sharpe_pass": bool(np.isfinite(stats["excess_sharpe"]) and stats["excess_sharpe"] >= 0.6),
            "sell_turnover_mean": stats["sell_turnover_mean"],
            "sell_turnover_pass": bool(np.isfinite(stats["sell_turnover_mean"]) and stats["sell_turnover_mean"] <= 0.25),
            "mdd": stats["mdd"],
            "mdd_pass": bool(np.isfinite(stats["mdd"]) and stats["mdd"] <= 0.12),
            "negative_years": neg_years,
            "negative_year_pass": len(neg_years) <= 1,
            "yearly_ann_excess": {k: v for k, v in yearly.items() if "2017" <= k <= "2021"},
        }
        flags["pass"] = all(
            flags[k]
            for k in ("ann_excess_pass", "excess_sharpe_pass", "sell_turnover_pass", "mdd_pass", "negative_year_pass")
        )
        return flags

    gate2 = gate_port(books.get("valid", {}).get("net")) if weight_ok else {"pass": False}
    oos_stats = books.get("oos", {}).get("net")
    if not weight_ok or not oos_stats:
        gate3 = {"status": "FAIL", "ann_excess": None}
    else:
        e = oos_stats["ann_excess"]
        if np.isfinite(e) and e >= 0.04:
            status = "PASS"
        elif np.isfinite(e) and e >= 0:
            status = "DECAY"
        else:
            status = "FAIL"
        gate3 = {
            "status": status,
            "ann_excess": e,
            "excess_sharpe": oos_stats["excess_sharpe"],
            "mdd": oos_stats["mdd"],
            "sell_turnover_mean": oos_stats["sell_turnover_mean"],
        }
    if not gate1["pass"]:
        overall, failed_at = "FAIL", "gate1"
    elif not gate2.get("pass"):
        overall, failed_at = "FAIL", "gate2"
    else:
        overall, failed_at = gate3["status"], (None if gate3["status"] == "PASS" else "gate3")

    ic_rows = []
    for t in train:
        ic_rows.append(
            {
                "date": dates[t],
                "ic_a": H.spearman(zP[t], fwd[t]),
                "ic_b": H.spearman(zC[t], fwd[t]),
                "ic_score": H.spearman(score[t], fwd[t]) if weight_ok else None,
                "reg_n": int(reg_n[t]),
                "n_filtered": int(n_filtered[t]),
            }
        )
    pd.DataFrame(ic_rows).to_csv(OUT_DIR / "ic_train.csv", index=False)
    result = {
        "package": "Zhipu_FM_CSI800_v1",
        "status": overall,
        "failed_at": failed_at,
        "paper": False,
        "live": False,
        "forward_modified": False,
        "universe": "csi800_pit",
        "benchmark": "csi800_sh000906",
        "train_signal_start": train_signal_date,
        "members_on_first_signal": n_first,
        "weights": {"ic_a": ic_a, "ic_b": ic_b, "w_raw": w_raw, "w_a": w_a, "w_b": w_b},
        "gate1": gate1,
        "gate1_detail": train_ic,
        "gate2": gate2,
        "gate3": gate3,
        "books": {k: {"net": v["net"], "gross": v["gross"]} for k, v in books.items()},
        "n_signals": {"train": len(train), "valid": len(valid), "oos": len(oos)},
        "reg_ok_signals": int(reg_ok[sigs].sum()),
        "execution_note": "月频开盘换仓，权重随复权价漂移。ROE 趋势是该股票往前第 63 个成交日的 ROE 减去第 126 个成交日的 ROE，再在成分内做成 0 到 1 的秩。毛利率同样处理。任一端缺失则该股票没有这项趋势。标签终点距信号日超过 35 个交易日则作废。",
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(json_ready(result), ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(result)
    print("STATUS", overall, failed_at, flush=True)


def fmt_pct(x):
    if not isinstance(x, (int, float)) or not np.isfinite(x):
        return "不可计算"
    return f"{x * 100:.2f}%"


def fmt_num(x):
    if not isinstance(x, (int, float)) or not np.isfinite(x):
        return "不可计算"
    return f"{x:.3f}"


def write_report(result: dict) -> None:
    """把闸门对照写成报告。不过线的数字保持原样，不改阈值。"""
    g1, g2, g3 = result["gate1"], result["gate2"], result["gate3"]
    w = result["weights"]
    lines = [
        "# 盈利趋势（中证800，月频）",
        "",
        "规划来源：智谱清言。已经关闭的七个方向没有重跑，也没有改参数。",
        "Paper=NO，Live=NO。未改 Forward。",
        "",
        "## 冻结规格",
        "",
        f"- 股票池：中证800历史成分。基准：中证800指数。冻结的首个训练信号日：{result['train_signal_start']}，当日成分 {result['members_on_first_signal']} 只。规则是成分数第一次不少于 700 的月末。",
        "- ROE 趋势：该股票往前第 63 个成交日的 ROE，减去往前第 126 个成交日的 ROE，再在当日成分里做成 0 到 1 的秩。任一端缺失则本期没有这项。",
        "- 毛利率趋势：毛利率按同样的两个时点做差，再做成 0 到 1 的秩。任一端缺失则本期没有这项。",
        "- 两个因子分别对对数 20 日成交额、20 日收益做横截面残差，再按 2×平均秩/N−1 做成秩。不缩尾。过滤后不足 500 只的月份跳过，不计入训练有效月。",
        f"- 训练段权重：w_A={fmt_num(w['w_a'])}，w_B={fmt_num(w['w_b'])}。IC_A={fmt_num(w['ic_a'])}，IC_B={fmt_num(w['ic_b'])}。权重按 0.05 四舍五入，并限制在 0.05 到 0.95。",
        "- 月频。每月最后交易日算信号，下月第一个交易日开盘换仓。目标 100 只等权，已持有且仍在前 150 名则保留。可买不足 80 只则不调仓。",
        "- 过滤：自身成交日不足 243 天、连续 3 日无成交、未复权收盘价低于 1 元、20 日成交额处于成分股后 10%。跌停或当日无成交的持仓不卖。4/8 开头按 30% 涨跌停保留。",
        "- 标签：库内复权开盘，信号日后第 1 个有效交易日到第 21 个。终点距信号日超过 35 个交易日则作废。",
        "- 成本：买入 18bp，卖出 22bp。超额为组合日收益减指数日收益，年化 252，Sharpe 无风险利率为 0。",
        "- 持有方式是月频换仓后随价格漂移，不是每天把权重再平衡回等权。每一段从现金开始，段末计入一次卖出成本。",
        "",
        "## 门 1 训练集",
        "",
        f"- 状态：{'PASS' if g1['pass'] else 'FAIL'}",
        f"- 合成因子 rank IC：{fmt_num(g1['rank_ic'])}（阈值 ≥ 0.02，{'过' if g1['rank_ic_pass'] else '未过'}）",
        f"- ICIR：{fmt_num(g1['icir'])}（阈值 ≥ 0.25，{'过' if g1['icir_pass'] else '未过'}）",
        f"- 前 100 减后 100：{fmt_pct(g1['top_bottom_spread'])}（阈值 ≥ 0，{'过' if g1['top_bottom_pass'] else '未过'}）",
        f"- 单因子 IC 较大者：{fmt_num(g1['max_single_ic'])}（阈值 ≥ 0.015，{'过' if g1['single_ic_pass'] else '未过'}）",
        f"- 训练有效月数：{g1['valid_months']}（阈值 ≥ 60，{'过' if g1['valid_months_pass'] else '未过'}）",
        f"- 两因子至少有一个 IC 为正：{'过' if g1['weight_rule_pass'] else '未过'}",
        "",
        "## 门 2 验证集",
        "",
    ]
    if "ann_excess" in g2:
        lines += [
            f"- 状态：{'PASS' if g2['pass'] else 'FAIL'}",
            f"- 年化超额：{fmt_pct(g2['ann_excess'])}（阈值 ≥ 4%，{'过' if g2['ann_excess_pass'] else '未过'}）",
            f"- 超额 Sharpe：{fmt_num(g2['excess_sharpe'])}（阈值 ≥ 0.6，{'过' if g2['excess_sharpe_pass'] else '未过'}）",
            f"- 月卖出换手：{fmt_pct(g2['sell_turnover_mean'])}（阈值 ≤ 25%，{'过' if g2['sell_turnover_pass'] else '未过'}）",
            f"- 超额回撤：{fmt_pct(g2['mdd'])}（阈值 ≤ 12%，{'过' if g2['mdd_pass'] else '未过'}）",
            f"- 年化超额为负的年份：{', '.join(g2.get('negative_years') or ['无'])}（允许不超过 1 年，{'过' if g2['negative_year_pass'] else '未过'}）",
        ]
        for year, val in sorted(g2.get("yearly_ann_excess", {}).items()):
            lines.append(f"  - {year}：{fmt_pct(val)}")
    else:
        lines.append("- 未形成组合。")
    lines += [
        "",
        "## 门 3 样本外",
        "",
        f"- 状态：{g3.get('status')}",
        f"- 年化超额：{fmt_pct(g3.get('ann_excess'))}",
    ]
    if g3.get("excess_sharpe") is not None:
        lines.append(f"- 超额 Sharpe：{fmt_num(g3.get('excess_sharpe'))}")
        lines.append(f"- 超额回撤：{fmt_pct(g3.get('mdd'))}")
        lines.append(f"- 月卖出换手：{fmt_pct(g3.get('sell_turnover_mean'))}")
    lines += ["", "## 零成本对照", ""]
    for name, title in (("train", "训练段"), ("valid", "验证段"), ("oos", "样本外")):
        book = result["books"].get(name)
        if not book:
            continue
        lines.append(
            f"- {title}：扣成本年化超额 {fmt_pct(book['net']['ann_excess'])}，零成本 {fmt_pct(book['gross']['ann_excess'])}，"
            f"扣成本 Sharpe {fmt_num(book['net']['excess_sharpe'])}，回撤 {fmt_pct(book['net']['mdd'])}。"
        )
    lines += ["", "## 结论", "", f"总状态：**{result['status']}**。", ""]
    (OUT_DIR / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
