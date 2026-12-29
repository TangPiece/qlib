# -*- coding: utf-8 -*-
"""智谱冻结的「下行防御」月频研究。

前十三个方向已经关闭，本脚本不改它们的参数。
股票池是中证800。因子 A 是指数下跌日上的下行 Beta 取负。
因子 B 是这些下跌日上个股相对指数的平均收益，不取负。
|D| 的门槛已由智谱从不可能达到的 200 改成 60。协方差和方差除以 |D|，不是 |D|-1。
训练起点冻结为 2007-01-31。两套权重只在训练段按 IC 冻结一次。
Paper=NO，Live=NO。不改 Forward。

库内 open/close 已是连续复权价。指数收盘直接用库内价格，收益与公布指数一致。
未复权价 = 复权价 / factor，只用于涨跌停和 1 元过滤。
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
import zhipu_fm_csi800_v1 as B
import zhipu_smr_csi800_v1 as H

DATA_ROOT = H.DATA_ROOT
OUT_DIR = Path(__file__).resolve().parent / "factor_lab_output" / "Zhipu_DNB_CSI800_v1"
SLICE_START, SLICE_END = "2005-01-04", "2026-12-15"
TRAIN_SIGNAL_DATE = "2007-01-31"
WIN = 252
MIN_DOWN = 60


def round_weight(raw: float) -> float:
    """把权重收到 0.05 的格子上，正好落在半格时向上，再限制在 0.05 到 0.95。"""
    stepped = math.floor(raw / 0.05 + 0.5) * 0.05
    return float(min(0.95, max(0.05, stepped)))


def main() -> None:
    H.self_test()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    full_cal = H.load_calendar()
    cal_pos = {d: i for i, d in enumerate(full_cal)}
    if TRAIN_SIGNAL_DATE not in cal_pos:
        raise RuntimeError(f"日历里没有冻结起点 {TRAIN_SIGNAL_DATE}")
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
    n = len(codes)
    t_len = len(dates)
    print(f"中证800窗口内代码 {n}", flush=True)
    member = np.zeros((t_len, n), dtype=bool)
    for j, code in enumerate(codes):
        for start, end in spans[code]:
            i0, i1 = bisect_left(dates, start), bisect_right(dates, end)
            if i0 < i1:
                member[i0:i1, j] = True
    sigs = B.month_end_indices(dates, TRAIN_SIGNAL_DATE)
    if not sigs or dates[sigs[0]] != TRAIN_SIGNAL_DATE:
        raise RuntimeError(f"首个信号日不是 {TRAIN_SIGNAL_DATE}")
    n_first = int(member[sigs[0]].sum())
    freeze = {
        "train_signal_start": TRAIN_SIGNAL_DATE,
        "members_on_first_signal": n_first,
        "min_down_days": MIN_DOWN,
        "rule": "中证800成分不少于700的最早月末，已确认为2007-01-31。下跌日样本门槛由200改为60，因为252个交易日里指数下跌最多148天。",
    }
    (OUT_DIR / "frozen_train_start.json").write_text(json.dumps(freeze, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"冻结首个信号日 {TRAIN_SIGNAL_DATE} 成分 {n_first}", flush=True)
    if n_first < 700:
        raise RuntimeError(f"冻结日成分只有 {n_first}")

    fields = ["open", "high", "low", "close", "volume", "amount", "factor"]
    cube = {name: np.full((t_len, n), np.nan) for name in fields}
    for j, code in enumerate(codes):
        if j % 400 == 0:
            print(f"读取 {j}/{n}", flush=True)
        base = DATA_ROOT / "features" / code
        for name in fields:
            arr, _ = H.read_bin_aligned(base / f"{name}.day.bin", origin, t_len)
            cube[name][:, j] = arr
    bench, _ = H.read_bin_aligned(DATA_ROOT / "features" / "sh000906" / "close.day.bin", origin, t_len)
    if not np.isfinite(bench).any():
        raise RuntimeError("中证800指数 sh000906 没有收盘价")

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
    del cube

    amount20, _ = H.rolling_mean_count(amount, 20, 15)
    ret20 = np.full((t_len, n), np.nan)
    ret20[20:] = adj_close[20:] / adj_close[:-20] - 1.0
    log_amt = np.where(np.isfinite(amount20) & (amount20 > 0), np.log(amount20), np.nan)
    traded = np.isfinite(volume) & (volume > 0)
    age_ok = np.cumsum(traded, axis=0) >= B.LISTING_DAYS
    amps = H.limit_amps(codes, dates)
    raw_ret = np.full((t_len, n), np.nan)
    raw_ret[1:] = raw_close[1:] / raw_close[:-1] - 1.0
    limit_up = (np.round(raw_close, 2) == np.round(raw_high, 2)) & np.isfinite(raw_ret) & (raw_ret >= 0.97 * amps)
    limit_down = (np.round(raw_close, 2) == np.round(raw_low, 2)) & np.isfinite(raw_ret) & (raw_ret <= -0.97 * amps)
    bad3 = ~traded
    bad3[1:] &= ~traded[:-1]
    bad3[2:] &= ~traded[:-2]
    bad3[:2] = True
    adj_ret = np.full((t_len, n), np.nan)
    adj_ret[1:] = adj_close[1:] / adj_close[:-1] - 1.0
    mret = np.full(t_len, np.nan)
    mret[1:] = bench[1:] / bench[:-1] - 1.0

    print("计算下行 Beta 和下跌日相对收益", flush=True)
    f_a = np.full((len(sigs), n), np.nan)
    f_b = np.full((len(sigs), n), np.nan)
    for s, t in enumerate(sigs):
        if t < WIN - 1:
            continue
        ri = adj_ret[t - WIN + 1 : t + 1]
        rm = mret[t - WIN + 1 : t + 1]
        # D：指数下跌，且这只股票当天收益算得出来。停牌导致的缺失不拿别的日子填。
        valid = (np.isfinite(rm) & (rm < 0))[:, None] & np.isfinite(ri)
        cnt = valid.sum(axis=0).astype(np.float64)
        ri_m = np.where(valid, ri, 0.0)
        rm_m = np.where(valid, rm[:, None], 0.0)
        sum_i = ri_m.sum(axis=0)
        sum_m = rm_m.sum(axis=0)
        sum_im = (ri_m * rm_m).sum(axis=0)
        sum_m2 = (rm_m * rm_m).sum(axis=0)
        ok = cnt >= MIN_DOWN
        if not np.any(ok):
            continue
        mean_i = np.full(n, np.nan)
        mean_m = np.full(n, np.nan)
        mean_i[ok] = sum_i[ok] / cnt[ok]
        mean_m[ok] = sum_m[ok] / cnt[ok]
        # 总体协方差和方差，除数是下跌日个数本身。
        cov = np.full(n, np.nan)
        var = np.full(n, np.nan)
        cov[ok] = sum_im[ok] / cnt[ok] - mean_i[ok] * mean_m[ok]
        var[ok] = sum_m2[ok] / cnt[ok] - mean_m[ok] * mean_m[ok]
        usable = ok & np.isfinite(var) & (var > 0) & np.isfinite(cov)
        f_a[s, usable] = -(cov[usable] / var[usable])
        both = ok & np.isfinite(mean_i) & np.isfinite(mean_m)
        f_b[s, both] = mean_i[both] - mean_m[both]
    print(f"覆盖 A {int(np.isfinite(f_a).sum())} B {int(np.isfinite(f_b).sum())}", flush=True)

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

    fwd = np.full((t_len, n), np.nan)
    valid_open = np.isfinite(adj_open) & (adj_open > 0) & traded
    sig_arr = np.asarray(sigs)
    for j in range(n):
        vidx = np.flatnonzero(valid_open[:, j])
        if vidx.size <= B.FWD_STEPS:
            continue
        pos = np.searchsorted(vidx, sig_arr, side="right")
        end = pos + B.FWD_STEPS - 1
        ok = (pos < vidx.size) & (end < vidx.size)
        if not np.any(ok):
            continue
        i1, i21 = vidx[pos[ok]], vidx[end[ok]]
        sig_ok = sig_arr[ok]
        keep = (i21 - sig_ok) <= B.FWD_MAX_GAP
        i1, i21, sig_ok = i1[keep], i21[keep], sig_ok[keep]
        p1, p21 = adj_open[i1, j], adj_open[i21, j]
        good = np.isfinite(p1) & (p1 > 0) & np.isfinite(p21)
        fwd[sig_ok[good], j] = p21[good] / p1[good] - 1.0

    sig_pos = {t: s for s, t in enumerate(sigs)}
    z_a = np.full((t_len, n), np.nan)
    z_b = np.full((t_len, n), np.nan)
    reg_ok = np.zeros(t_len, dtype=bool)
    reg_n = np.zeros(t_len, dtype=np.int32)
    print("中性化", flush=True)
    for t in sigs:
        s = sig_pos[t]
        if n_filtered[t] < B.ELIGIBLE_MIN:
            continue
        cols = np.flatnonzero(
            filtered[t] & np.isfinite(f_a[s]) & np.isfinite(f_b[s]) & np.isfinite(log_amt[t]) & np.isfinite(ret20[t])
        )
        reg_n[t] = int(cols.size)
        if cols.size < B.REG_MIN:
            continue
        controls = np.column_stack([log_amt[t, cols], ret20[t, cols]])
        ua = H.rank_unit(H.neutralize(f_a[s, cols], controls))
        ub = H.rank_unit(H.neutralize(f_b[s, cols], controls))
        if not (np.isfinite(ua).all() and np.isfinite(ub).all()):
            continue
        z_a[t, cols] = ua
        z_b[t, cols] = ub
        reg_ok[t] = True

    train = [t for t in sigs if B.in_span(dates[t], TRAIN_SIGNAL_DATE, B.TRAIN_END)]
    valid = [t for t in sigs if B.in_span(dates[t], B.VALID_START, B.VALID_END)]
    oos = [t for t in sigs if B.in_span(dates[t], B.OOS_START, B.OOS_END)]
    n_train_ok = int(reg_ok[train].sum()) if train else 0
    ic_a_list, ic_b_list = [], []
    for t in train:
        if not reg_ok[t]:
            continue
        ic_a_list.append(H.spearman(z_a[t], fwd[t]))
        ic_b_list.append(H.spearman(z_b[t], fwd[t]))
    ic_a_arr = np.array([x for x in ic_a_list if np.isfinite(x)], dtype=float)
    ic_b_arr = np.array([x for x in ic_b_list if np.isfinite(x)], dtype=float)
    ic_a = float(ic_a_arr.mean()) if ic_a_arr.size else float("nan")
    ic_b = float(ic_b_arr.mean()) if ic_b_arr.size else float("nan")
    months_ok = n_train_ok >= B.MIN_TRAIN_MONTHS
    weight_ok = bool(months_ok and np.isfinite(ic_a) and np.isfinite(ic_b) and (max(ic_a, 0.0) + max(ic_b, 0.0)) > 0)
    if weight_ok:
        w_raw = max(ic_a, 0.0) / (max(ic_a, 0.0) + max(ic_b, 0.0))
        w_a = round_weight(w_raw)
        w_b = float(1.0 - w_a)
    else:
        w_raw = w_a = w_b = float("nan")
    print(f"信号 train/valid/oos {len(train)}/{len(valid)}/{len(oos)} 训练有效月 {n_train_ok}", flush=True)
    print(f"IC_A={ic_a} IC_B={ic_b} w=({w_a},{w_b})", flush=True)
    score = np.full((t_len, n), np.nan)
    if weight_ok:
        for t in sigs:
            if reg_ok[t]:
                score[t] = w_a * z_a[t] + w_b * z_b[t]
    ics, spreads = [], []
    for t in train:
        if not reg_ok[t]:
            continue
        ics.append(H.spearman(score[t], fwd[t]) if weight_ok else float("nan"))
        if weight_ok:
            mask = np.isfinite(score[t]) & np.isfinite(fwd[t])
            if int(mask.sum()) >= 200:
                vals, fut = score[t][mask], fwd[t][mask]
                order = np.argsort(-vals, kind="mergesort")
                spreads.append(float(fut[order[:100]].mean() - fut[order[-100:]].mean()))
    ic_arr = np.array([x for x in ics if np.isfinite(x)], dtype=float)
    ic_mu = float(ic_arr.mean()) if ic_arr.size else float("nan")
    ic_sd = float(ic_arr.std(ddof=1)) if ic_arr.size > 1 else float("nan")
    icir = ic_mu / ic_sd if np.isfinite(ic_sd) and ic_sd > 0 else float("nan")
    spread = float(np.mean(spreads)) if spreads else float("nan")
    single = max([x for x in (ic_a, ic_b) if np.isfinite(x)], default=float("nan"))
    gate1 = {
        "rank_ic": ic_mu,
        "rank_ic_pass": bool(np.isfinite(ic_mu) and ic_mu >= 0.02),
        "icir": icir,
        "icir_pass": bool(np.isfinite(icir) and icir >= 0.25),
        "top_bottom_spread": spread,
        "top_bottom_pass": bool(np.isfinite(spread) and spread >= 0),
        "max_single_ic": single,
        "single_ic_pass": bool(np.isfinite(ic_a) and np.isfinite(ic_b) and max(ic_a, ic_b) >= 0.015),
        "valid_months": n_train_ok,
        "valid_months_pass": months_ok,
        "weight_rule_pass": weight_ok,
    }
    gate1["pass"] = bool(
        weight_ok and gate1["rank_ic_pass"] and gate1["icir_pass"] and gate1["top_bottom_pass"] and gate1["single_ic_pass"]
    )

    ffill_close = H.ffill_2d(adj_close)
    books = {}
    if weight_ok:
        parts = [("train", train, valid), ("valid", valid, oos), ("oos", oos, [])]
        for name, sig_list, nxt in parts:
            decisions = B.build_targets(
                sig_list, dates, codes, member, score, amount20, volume, raw_close, limit_up, limit_down, bad3, age_ok, reg_ok
            )
            d0 = sig_list[0] + 1
            d1 = (nxt[0] + 1) if nxt else len(dates)
            print(f"回测 {name} {dates[d0]} ~ {dates[d1 - 1]}", flush=True)
            net = B.run_book(d0, d1, decisions, dates, codes, adj_open, adj_close, volume, ffill_close, bench, True)
            gross = B.run_book(d0, d1, decisions, dates, codes, adj_open, adj_close, volume, ffill_close, bench, False)
            books[name] = {"net": B.summarize_excess(net["daily"], net["turns"]), "gross": B.summarize_excess(gross["daily"], gross["turns"])}
            net["daily"].to_csv(OUT_DIR / f"nav_{name}.csv", index=False)
            net["turns"].to_csv(OUT_DIR / f"turns_{name}.csv", index=False)

    def gate_port(stats):
        if not stats or stats.get("n_days", 0) == 0:
            return {"pass": False}
        yearly = stats.get("yearly_ann_excess", {})
        neg_years = [y for y, v in yearly.items() if "2017" <= y <= "2021" and np.isfinite(v) and v < 0]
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
        flags["pass"] = all(flags[k] for k in ("ann_excess_pass", "excess_sharpe_pass", "sell_turnover_pass", "mdd_pass", "negative_year_pass"))
        return flags

    gate2 = gate_port(books.get("valid", {}).get("net")) if weight_ok else {"pass": False}
    oos_stats = books.get("oos", {}).get("net")
    if not weight_ok or not oos_stats:
        gate3 = {"status": "FAIL", "ann_excess": None}
    else:
        e = oos_stats["ann_excess"]
        status = "PASS" if np.isfinite(e) and e >= 0.04 else ("DECAY" if np.isfinite(e) and e >= 0 else "FAIL")
        gate3 = {"status": status, "ann_excess": e, "excess_sharpe": oos_stats["excess_sharpe"], "mdd": oos_stats["mdd"], "sell_turnover_mean": oos_stats["sell_turnover_mean"]}
    if not gate1["pass"]:
        overall, failed_at = "FAIL", "gate1"
    elif not gate2.get("pass"):
        overall, failed_at = "FAIL", "gate2"
    else:
        overall, failed_at = gate3["status"], (None if gate3["status"] == "PASS" else "gate3")

    pd.DataFrame(
        [
            {
                "date": dates[t],
                "ic_a": H.spearman(z_a[t], fwd[t]),
                "ic_b": H.spearman(z_b[t], fwd[t]),
                "ic_score": H.spearman(score[t], fwd[t]) if weight_ok else None,
                "reg_n": int(reg_n[t]),
                "n_filtered": int(n_filtered[t]),
            }
            for t in train
        ]
    ).to_csv(OUT_DIR / "ic_train.csv", index=False)
    result = {
        "package": "Zhipu_DNB_CSI800_v1",
        "status": overall,
        "failed_at": failed_at,
        "paper": False,
        "live": False,
        "forward_modified": False,
        "universe": "csi800_pit",
        "benchmark": "csi800_sh000906",
        "train_signal_start": TRAIN_SIGNAL_DATE,
        "members_on_first_signal": n_first,
        "min_down_days": MIN_DOWN,
        "weights": {"ic_a": ic_a, "ic_b": ic_b, "w_raw": w_raw, "w_a": w_a, "w_b": w_b},
        "gate1": gate1,
        "gate2": gate2,
        "gate3": gate3,
        "books": books,
        "n_signals": {"train": len(train), "valid": len(valid), "oos": len(oos)},
        "reg_ok_signals": int(reg_ok[sigs].sum()),
        "execution_note": "月频开盘换仓，权重随复权价漂移。D 是最近252个交易日里指数下跌且个股收益可算的日子。因子A是该集合上总体协方差除以总体方差再取负。因子B是个股收益减指数收益的平均，不取负。下跌日少于60或指数方差为0则缺失。",
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(H.json_ready(result), ensure_ascii=False, indent=2), encoding="utf-8")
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
        "# 下行防御（中证800，月频）",
        "",
        "规划来源：智谱清言。已经关闭的十三个方向没有重跑，也没有改参数。",
        "Paper=NO，Live=NO。未改 Forward。",
        "",
        "## 冻结规格",
        "",
        f"- 股票池：中证800历史成分。基准：中证800指数。冻结的首个训练信号日：{result['train_signal_start']}，当日成分 {result['members_on_first_signal']} 只。",
        "- 集合 D：最近 252 个交易日里，指数收益小于 0、且这只股票当天收益算得出来的日子。",
        f"- 下跌日少于 {result['min_down_days']} 天，或指数收益方差为 0，则这只股票本期剔除。原门槛 200 在指数上从未出现，最多只有 148 个下跌日，所以改成 60。",
        "- 因子 A：D 上的总体协方差除以总体方差，再取负。除数是下跌日个数。",
        "- 因子 B：D 上个股收益减指数收益的平均值，不取负。",
        "- 对对数 20 日成交额和 20 日收益做横截面残差，再按 2×平均秩/N−1 做成秩。不缩尾。过滤后不足 500 只的月份跳过。",
        f"- 训练段 IC：A {fmt_num(w['ic_a'])}，B {fmt_num(w['ic_b'])}。冻结权重 A {fmt_num(w['w_a'])}，B {fmt_num(w['w_b'])}。两个都不为正时不建组合。",
        "- 月频。目标 100 只等权，已持有且仍在前 150 名则保留。可买不足 80 只则不调仓。买入 18bp，卖出 22bp。",
        "- 持有方式是月频换仓后随价格漂移。每一段从现金开始，段末计入一次卖出成本。",
        "",
        "## 门 1 训练集",
        "",
        f"- 状态：{'PASS' if g1['pass'] else 'FAIL'}",
        f"- rank IC：{fmt_num(g1['rank_ic'])}（阈值 ≥ 0.02，{'过' if g1['rank_ic_pass'] else '未过'}）",
        f"- ICIR：{fmt_num(g1['icir'])}（阈值 ≥ 0.25，{'过' if g1['icir_pass'] else '未过'}）",
        f"- 前 100 减后 100：{fmt_pct(g1['top_bottom_spread'])}（阈值 ≥ 0，{'过' if g1['top_bottom_pass'] else '未过'}）",
        f"- 较强单因子 IC：{fmt_num(g1['max_single_ic'])}（阈值 ≥ 0.015，{'过' if g1['single_ic_pass'] else '未过'}）",
        f"- 训练有效月数：{g1['valid_months']}（阈值 ≥ 60，{'过' if g1['valid_months_pass'] else '未过'}）",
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
    lines += ["", "## 门 3 样本外", "", f"- 状态：{g3.get('status')}", f"- 年化超额：{fmt_pct(g3.get('ann_excess'))}"]
    if g3.get("excess_sharpe") is not None:
        lines += [
            f"- 超额 Sharpe：{fmt_num(g3.get('excess_sharpe'))}",
            f"- 超额回撤：{fmt_pct(g3.get('mdd'))}",
            f"- 月卖出换手：{fmt_pct(g3.get('sell_turnover_mean'))}",
        ]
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
