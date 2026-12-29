# -*- coding: utf-8 -*-
"""智谱冻结的「估值水平」月频研究。

前二十四条已经关闭，本脚本不改它们的参数。
股票池是中证800。因子 A 是 T-63 的 1/pe_ttm（仅 pe_ttm>0），因子 B 是 T-63 的 1/pb（仅 pb>0）。
训练起点是成分不少于 700、且这两个字段在 T-63 同时非缺失且均大于 0 的比例不低于 80% 的最早月末。
权重按训练段 rank IC 冻结到 0.05 一档，并限制在 0.05 到 0.95。两个 IC 都不为正则不建组合。
符号不翻转。门 2 / 门 3 年化超额线为 10%。Paper=NO，Live=NO。不改 Forward。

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
import zhipu_fm_csi800_v1 as B
import zhipu_smr_csi800_v1 as H

DATA_ROOT = H.DATA_ROOT
OUT_DIR = Path(__file__).resolve().parent / "factor_lab_output" / "Zhipu_VALUE_CSI800_v1"
SLICE_START, SLICE_END = "2005-01-04", "2026-12-15"
SCAN_START = "2007-01-31"
COVERAGE_MIN = 0.80
LAG = 63
ANN_LINE = 0.10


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
    n = len(codes)
    t_len = len(dates)
    print(f"中证800窗口内代码 {n}", flush=True)
    member = np.zeros((t_len, n), dtype=bool)
    for j, code in enumerate(codes):
        for start, end in spans[code]:
            i0, i1 = bisect_left(dates, start), bisect_right(dates, end)
            if i0 < i1:
                member[i0:i1, j] = True

    fields = ["open", "high", "low", "close", "volume", "amount", "factor", "pe_ttm", "pb"]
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
    pe_all = cube["pe_ttm"]
    pb_all = cube["pb"]
    finite_pe = int(np.isfinite(pe_all).sum())
    finite_pb = int(np.isfinite(pb_all).sum())
    print(f"pe_ttm 非缺失 {finite_pe} pb 非缺失 {finite_pb}", flush=True)
    if finite_pe == 0 or finite_pb == 0:
        raise RuntimeError("pe_ttm 或 pb 全是缺失，这条字段规则无法执行")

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

    scan = B.month_end_indices(dates, SCAN_START)
    print("滞后市盈率与市净率", flush=True)
    pe_lag = B.lag_field(pe_all, traded, scan, LAG)
    pb_lag = B.lag_field(pb_all, traded, scan, LAG)
    train_signal_date = None
    n_first = 0
    coverage = float("nan")
    for s, t in enumerate(scan):
        if dates[t] > B.TRAIN_END:
            break
        mem = member[t]
        n_mem = int(mem.sum())
        if n_mem < B.MEMBER_MIN:
            continue
        # 覆盖分母是当日成分；分子要求 pe_ttm 与 pb 在 T-63 同时有值且都大于 0。
        both = np.isfinite(pe_lag[s]) & (pe_lag[s] > 0) & np.isfinite(pb_lag[s]) & (pb_lag[s] > 0)
        hit = int(both[mem].sum())
        cov = hit / n_mem
        if cov >= COVERAGE_MIN:
            train_signal_date = dates[t]
            n_first = n_mem
            coverage = cov
            break
    if train_signal_date is None:
        freeze = {
            "train_signal_start": None,
            "rule": "成分不少于700且 pe_ttm、pb 在 T-63 同时非缺失且均大于0的比例不低于80%的最早月末。训练终点前没有这样的日子。",
            "coverage_min": COVERAGE_MIN,
        }
        (OUT_DIR / "frozen_train_start.json").write_text(json.dumps(freeze, ensure_ascii=False, indent=2), encoding="utf-8")
        raise RuntimeError("训练终点前没有任何月末同时满足成分数和 80% 双字段覆盖")
    sigs = [t for t in scan if dates[t] >= train_signal_date]
    if not sigs or dates[sigs[0]] != train_signal_date:
        raise RuntimeError(f"信号起点不是冻结日 {train_signal_date}")
    freeze = {
        "train_signal_start": train_signal_date,
        "members_on_first_signal": n_first,
        "both_coverage_on_first_signal": coverage,
        "rule": "成分不少于700，且当日成分中 pe_ttm 与 pb 在自身第63个成交日前同时非缺失且均大于0的比例不低于80%的最早月末",
    }
    (OUT_DIR / "frozen_train_start.json").write_text(json.dumps(freeze, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"冻结首个信号日 {train_signal_date} 成分 {n_first} 双字段覆盖 {coverage:.3f}", flush=True)

    pe_by_t = {t: pe_lag[s] for s, t in enumerate(scan)}
    pb_by_t = {t: pb_lag[s] for s, t in enumerate(scan)}
    f_a = np.full((len(sigs), n), np.nan)
    f_b = np.full((len(sigs), n), np.nan)
    for s, t in enumerate(sigs):
        araw, braw = pe_by_t[t], pb_by_t[t]
        # EP = 1/PE，BP = 1/PB。亏损或非正估值不进入信号。不因 IC 为负而翻符号。
        good_a = np.isfinite(araw) & (araw > 0)
        good_b = np.isfinite(braw) & (braw > 0)
        f_a[s, good_a] = 1.0 / araw[good_a]
        f_b[s, good_b] = 1.0 / braw[good_b]
    print(f"EP覆盖 {int(np.isfinite(f_a).sum())} BP覆盖 {int(np.isfinite(f_b).sum())}", flush=True)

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
        # 合成分数要用两边的秩，所以回归样本取两个字段都有值的股票。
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

    train = [t for t in sigs if B.in_span(dates[t], train_signal_date, B.TRAIN_END)]
    valid = [t for t in sigs if B.in_span(dates[t], B.VALID_START, B.VALID_END)]
    oos = [t for t in sigs if B.in_span(dates[t], B.OOS_START, B.OOS_END)]
    n_train_ok = int(reg_ok[train].sum()) if train else 0
    print(f"信号 train/valid/oos {len(train)}/{len(valid)}/{len(oos)} 训练有效月 {n_train_ok}", flush=True)
    months_ok = n_train_ok >= B.MIN_TRAIN_MONTHS

    def mean_ic(z):
        vals = [H.spearman(z[t], fwd[t]) for t in train]
        arr = np.array([x for x in vals if np.isfinite(x)], dtype=float)
        if arr.size == 0:
            return float("nan")
        return float(arr.mean())

    ic_a = mean_ic(z_a)
    ic_b = mean_ic(z_b)
    weight_ok = bool(months_ok and np.isfinite(ic_a) and np.isfinite(ic_b) and (max(ic_a, 0.0) + max(ic_b, 0.0)) > 0)
    if weight_ok:
        w_raw = max(ic_a, 0.0) / (max(ic_a, 0.0) + max(ic_b, 0.0))
        # 一半向上取整到 0.05，再卡在 0.05 到 0.95。不用银行家舍入。
        w_a = round(math.floor(w_raw / 0.05 + 0.5) * 0.05, 2)
        w_a = float(min(0.95, max(0.05, w_a)))
        w_b = round(1.0 - w_a, 2)
    else:
        w_raw = w_a = w_b = float("nan")
    print(f"IC_A={ic_a} IC_B={ic_b} w=({w_a},{w_b})", flush=True)

    score = np.full((t_len, n), np.nan)
    if weight_ok:
        for t in sigs:
            if reg_ok[t]:
                score[t] = w_a * z_a[t] + w_b * z_b[t]
    ics, spreads = [], []
    for t in train:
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
    single_vals = [x for x in (ic_a, ic_b) if np.isfinite(x)]
    print(f"IC={ic_mu} ICIR={icir} months={n_train_ok}", flush=True)
    gate1 = {
        "rank_ic": ic_mu,
        "rank_ic_pass": bool(np.isfinite(ic_mu) and ic_mu >= 0.02),
        "icir": icir,
        "icir_pass": bool(np.isfinite(icir) and icir >= 0.25),
        "top_bottom_spread": spread,
        "top_bottom_pass": bool(np.isfinite(spread) and spread >= 0),
        "max_single_ic": float(max(single_vals)) if single_vals else float("nan"),
        "single_ic_pass": bool(np.isfinite(ic_a) and np.isfinite(ic_b) and max(ic_a, ic_b) >= 0.015),
        "valid_months": n_train_ok,
        "valid_months_pass": months_ok,
        "weight_rule_pass": weight_ok,
        "ic_a": ic_a,
        "ic_b": ic_b,
        "w_raw": w_raw,
        "w_a": w_a,
        "w_b": w_b,
        "train_month_ends": len(train),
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
            "ann_excess_pass": bool(np.isfinite(stats["ann_excess"]) and stats["ann_excess"] >= ANN_LINE),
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
        status = "PASS" if np.isfinite(e) and e >= ANN_LINE else ("DECAY" if np.isfinite(e) and e >= 0 else "FAIL")
        gate3 = {
            "status": status,
            "ann_excess": e,
            "ann_line": ANN_LINE,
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

    pd.DataFrame(
        [
            {
                "date": dates[t],
                "ic_a": H.spearman(z_a[t], fwd[t]),
                "ic_b": H.spearman(z_b[t], fwd[t]),
                "ic": H.spearman(score[t], fwd[t]) if weight_ok else None,
                "reg_n": int(reg_n[t]),
                "n_filtered": int(n_filtered[t]),
            }
            for t in train
        ]
    ).to_csv(OUT_DIR / "ic_train.csv", index=False)
    result = {
        "package": "Zhipu_VALUE_CSI800_v1",
        "status": overall,
        "failed_at": failed_at,
        "paper": False,
        "live": False,
        "forward_modified": False,
        "universe": "csi800_pit",
        "benchmark": "csi800_sh000906",
        "train_signal_start": train_signal_date,
        "members_on_first_signal": n_first,
        "both_coverage_on_first_signal": coverage,
        "gate1": gate1,
        "gate2": gate2,
        "gate3": gate3,
        "books": books,
        "n_signals": {"train": len(train), "valid": len(valid), "oos": len(oos)},
        "reg_ok_signals": int(reg_ok[sigs].sum()),
        "execution_note": "月频开盘换仓，权重随复权价漂移。信号是 T-63 的 1/pe_ttm 与 1/pb（均要求大于0）。分别中性化后按训练段 rank IC 配权。符号不翻转。年化超额线 10%。两个训练 IC 都不为正则不建组合。",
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
    lines = [
        "# 估值水平（中证800，月频）",
        "",
        "规划来源：智谱清言。已经关闭的二十四条没有重跑，也没有改参数。",
        "年化超额线为 10%。Paper=NO，Live=NO。未改 Forward。",
        "",
        "## 冻结规格",
        "",
        f"- 股票池：中证800历史成分。基准：中证800指数。冻结的首个训练信号日：{result['train_signal_start']}，当日成分 {result['members_on_first_signal']} 只，pe_ttm 与 pb 同时大于 0 的覆盖 {result['both_coverage_on_first_signal'] * 100:.1f}%。",
        "- 因子 A：该股票往前第 63 个成交日的 1/pe_ttm（仅 pe_ttm>0）。因子 B：同一天的 1/pb（仅 pb>0）。符号不翻转。",
        f"- 训练段 rank IC：EP {fmt_num(g1.get('ic_a'))}，BP {fmt_num(g1.get('ic_b'))}。权重 {fmt_num(g1.get('w_a'))} / {fmt_num(g1.get('w_b'))}。",
        "- 两个因子分别对对数 20 日成交额和 20 日收益做横截面残差，再做成秩。不缩尾。过滤后不足 500 只的月份跳过。",
        "- 月频。目标 100 只等权，已持有且仍在前 150 名则保留。可买不足 80 只则不调仓。买入 18bp，卖出 22bp。",
        "- 持有方式是月频换仓后随价格漂移。每一段从现金开始，段末计入一次卖出成本。",
        "",
        "## 门 1 训练集",
        "",
        f"- 状态：{'PASS' if g1['pass'] else 'FAIL'}",
        f"- 合成 rank IC：{fmt_num(g1['rank_ic'])}（阈值 ≥ 0.02，{'过' if g1['rank_ic_pass'] else '未过'}）",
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
            f"- 年化超额：{fmt_pct(g2['ann_excess'])}（阈值 ≥ 10%，{'过' if g2['ann_excess_pass'] else '未过'}）",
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
