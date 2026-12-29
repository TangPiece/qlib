# -*- coding: utf-8 -*-
"""智谱冻结的「长期反转 × 量能萎缩」月频研究。

前八个方向已经关闭，本脚本不改它们的参数。
股票池是中证800。长期反转用跳过最近 252 个成交日、再往前到第 1008 个成交日的收益取负。
量能萎缩是最近 20 日成交额均值，除以再往前 230 日成交额均值，然后取负。
窗口里最多只有 756 个日收益，原定 800 无法执行，有效天数门槛已改为 600。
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
import zhipu_fm_csi800_v1 as B
import zhipu_smr_csi800_v1 as H

DATA_ROOT = H.DATA_ROOT
OUT_DIR = Path(__file__).resolve().parent / "factor_lab_output" / "Zhipu_LTR_CSI800_v1"

TRAIN_END = B.TRAIN_END
VALID_START, VALID_END = B.VALID_START, B.VALID_END
OOS_START, OOS_END = B.OOS_START, B.OOS_END
# 2007 年 1 月的信号要往前数 1008 个成交日，切片必须早于 2005 年。
SLICE_START, SLICE_END = "2000-01-04", "2026-12-15"
MEMBER_MIN = 700
NEAR = 252
FAR = 1008
# 原规格写 800，但 [T-1008, T-252] 最多 756 个日收益。智谱把门槛改成 600。
MIN_RET = 600
DEN_START = 249
DEN_END = 20
DEN_MIN = 230
NUM_LEN = 20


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

    candidate = B.month_end_indices(dates, "2007-01-01")
    first_t = None
    for t in candidate:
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
        "min_valid_returns": MIN_RET,
        "rule": "成分数不少于700的最早月末。长期反转有效日收益门槛由800改为600，因为窗口最多756个日收益。",
    }
    (OUT_DIR / "frozen_train_start.json").write_text(json.dumps(freeze, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"冻结首个信号日 {train_signal_date} 成分 {n_first}", flush=True)
    sigs = B.month_end_indices(dates, train_signal_date)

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

    amount20, _ = H.rolling_mean_count(amount, NUM_LEN, 15)
    ret20 = np.full((t_len, n), np.nan)
    ret20[NUM_LEN:] = adj_close[NUM_LEN:] / adj_close[:-NUM_LEN] - 1.0
    log_amt = np.where(np.isfinite(amount20) & (amount20 > 0), np.log(amount20), np.nan)
    daily_ret = np.full((t_len, n), np.nan)
    daily_ret[1:] = adj_close[1:] / adj_close[:-1] - 1.0
    tradable = np.isfinite(volume) & (volume > 0) & np.isfinite(adj_close)
    age_ok = np.cumsum(np.isfinite(volume) & (volume > 0), axis=0) >= B.LISTING_DAYS
    amps = H.limit_amps(codes, dates)
    raw_ret = np.full((t_len, n), np.nan)
    raw_ret[1:] = raw_close[1:] / raw_close[:-1] - 1.0
    limit_up = (np.round(raw_close, 2) == np.round(raw_high, 2)) & np.isfinite(raw_ret) & (raw_ret >= 0.97 * amps)
    limit_down = (np.round(raw_close, 2) == np.round(raw_low, 2)) & np.isfinite(raw_ret) & (raw_ret <= -0.97 * amps)
    bad = ~(np.isfinite(volume) & (volume > 0))
    bad3 = bad.copy()
    bad3[1:] &= bad[:-1]
    bad3[2:] &= bad[:-2]
    bad3[:2] = True

    print("计算长期反转和量能萎缩", flush=True)
    f_a = np.full((len(sigs), n), np.nan)
    f_b = np.full((len(sigs), n), np.nan)
    sig_arr = np.asarray(sigs)
    for j in range(n):
        vidx = np.flatnonzero(tradable[:, j])
        if vidx.size <= FAR:
            continue
        pos = np.searchsorted(vidx, sig_arr, side="right") - 1
        ok = np.flatnonzero(pos >= FAR)
        for s in ok:
            far_i = int(vidx[pos[s] - FAR])
            near_i = int(vidx[pos[s] - NEAR])
            # 两端之间的日收益个数。窗口长度决定了最多 756 个。
            ret_cnt = int(np.isfinite(daily_ret[far_i + 1 : near_i + 1, j]).sum())
            if ret_cnt < MIN_RET:
                continue
            far_px = adj_close[far_i, j]
            near_px = adj_close[near_i, j]
            if far_px > 0 and near_px > 0:
                f_a[s, j] = -(near_px / far_px - 1.0)
    for s, t in enumerate(sigs):
        if t < DEN_START:
            continue
        num = amount[t - NUM_LEN + 1 : t + 1]
        den = amount[t - DEN_START : t - DEN_END + 1]
        num_ok = np.isfinite(num) & (num > 0)
        den_ok = np.isfinite(den) & (den > 0)
        den_cnt = den_ok.sum(axis=0)
        num_cnt = num_ok.sum(axis=0)
        den_sum = np.where(den_ok, den, 0.0).sum(axis=0)
        num_sum = np.where(num_ok, num, 0.0).sum(axis=0)
        good = (den_cnt >= DEN_MIN) & (den_sum > 0) & (num_cnt > 0)
        f_b[s, good] = -(num_sum[good] / num_cnt[good]) / (den_sum[good] / den_cnt[good])
    print(f"覆盖 反转 {int(np.isfinite(f_a).sum())} 量能 {int(np.isfinite(f_b).sum())}", flush=True)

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
    for j in range(n):
        vidx = np.flatnonzero(valid_open[:, j])
        if vidx.size <= B.FWD_STEPS:
            continue
        pos = np.searchsorted(vidx, sig_arr, side="right")
        end = pos + B.FWD_STEPS - 1
        ok = (pos < vidx.size) & (end < vidx.size)
        if not np.any(ok):
            continue
        i1 = vidx[pos[ok]]
        i21 = vidx[end[ok]]
        sig_ok = sig_arr[ok]
        keep = (i21 - sig_ok) <= B.FWD_MAX_GAP
        i1, i21, sig_ok = i1[keep], i21[keep], sig_ok[keep]
        p1 = adj_open[i1, j]
        p21 = adj_open[i21, j]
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

    train = [t for t in sigs if B.in_span(dates[t], train_signal_date, TRAIN_END)]
    valid = [t for t in sigs if B.in_span(dates[t], VALID_START, VALID_END)]
    oos = [t for t in sigs if B.in_span(dates[t], OOS_START, OOS_END)]
    n_train_ok = int(reg_ok[train].sum()) if train else 0
    print(f"信号 train/valid/oos {len(train)}/{len(valid)}/{len(oos)} 训练有效月 {n_train_ok}", flush=True)
    raw_ic = B.ic_stats(train, z_a, z_b, fwd, None)
    ic_a, ic_b = raw_ic["ic_a"], raw_ic["ic_b"]
    months_ok = n_train_ok >= B.MIN_TRAIN_MONTHS
    weight_ok = bool(months_ok and np.isfinite(ic_a) and np.isfinite(ic_b) and (max(ic_a, 0.0) + max(ic_b, 0.0)) > 0)
    if weight_ok:
        w_raw = max(ic_a, 0.0) / (max(ic_a, 0.0) + max(ic_b, 0.0))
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
                score[t] = w_a * z_a[t] + w_b * z_b[t]
    train_ic = B.ic_stats(train, z_a, z_b, fwd, score if weight_ok else None)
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
        weight_ok and gate1["rank_ic_pass"] and gate1["icir_pass"] and gate1["top_bottom_pass"] and gate1["single_ic_pass"] and gate1["valid_months_pass"]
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

    rows = []
    for t in train:
        s = sig_pos[t]
        rows.append({"date": dates[t], "ic_a": H.spearman(z_a[t], fwd[t]), "ic_b": H.spearman(z_b[t], fwd[t]), "ic_score": H.spearman(score[t], fwd[t]) if weight_ok else None, "reg_n": int(reg_n[t]), "n_filtered": int(n_filtered[t])})
    pd.DataFrame(rows).to_csv(OUT_DIR / "ic_train.csv", index=False)
    result = {
        "package": "Zhipu_LTR_CSI800_v1",
        "status": overall,
        "failed_at": failed_at,
        "paper": False,
        "live": False,
        "forward_modified": False,
        "universe": "csi800_pit",
        "benchmark": "csi800_sh000906",
        "train_signal_start": train_signal_date,
        "members_on_first_signal": n_first,
        "min_valid_returns": MIN_RET,
        "weights": {"ic_a": ic_a, "ic_b": ic_b, "w_raw": w_raw, "w_a": w_a, "w_b": w_b},
        "gate1": gate1,
        "gate2": gate2,
        "gate3": gate3,
        "books": books,
        "n_signals": {"train": len(train), "valid": len(valid), "oos": len(oos)},
        "reg_ok_signals": int(reg_ok[sigs].sum()),
        "execution_note": "月频开盘换仓，权重随复权价漂移。长期反转是该股票第252个成交日前收盘除以第1008个成交日前收盘再取负，中间有效日收益少于600则缺失。量能是近20日成交额均值除以再往前230日均值再取负，分母有效天不足230或为0则缺失。原定800个有效日收益超过窗口上限756，已按后续冻结改为600。",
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
        "# 长期反转 × 量能萎缩（中证800，月频）",
        "",
        "规划来源：智谱清言。已经关闭的八个方向没有重跑，也没有改参数。",
        "Paper=NO，Live=NO。未改 Forward。",
        "",
        "## 冻结规格",
        "",
        f"- 股票池：中证800历史成分。基准：中证800指数。冻结的首个训练信号日：{result['train_signal_start']}，当日成分 {result['members_on_first_signal']} 只。",
        "- 长期反转：该股票往前第 252 个成交日的复权收盘，除以往前第 1008 个成交日的复权收盘，再取负。",
        f"- 这两点之间的有效日收益少于 {result['min_valid_returns']} 则缺失。原规格写 800，但这段窗口最多只有 756 个日收益，后来改成 600。",
        "- 量能萎缩：最近 20 日成交额均值，除以再往前 230 日成交额均值，再取负。分母有效天不足 230 或为 0 则缺失。",
        "- 两个因子分别对对数 20 日成交额、20 日收益做横截面残差，再按 2×平均秩/N−1 做成秩。不缩尾。过滤后不足 500 只的月份跳过。",
        f"- 训练段权重：w_A={fmt_num(w['w_a'])}，w_B={fmt_num(w['w_b'])}。IC_A={fmt_num(w['ic_a'])}，IC_B={fmt_num(w['ic_b'])}。权重按 0.05 四舍五入，并限制在 0.05 到 0.95。",
        "- 月频。目标 100 只等权，已持有且仍在前 150 名则保留。可买不足 80 只则不调仓。买入 18bp，卖出 22bp。",
        "- 持有方式是月频换仓后随价格漂移。每一段从现金开始，段末计入一次卖出成本。",
        "",
        "## 门 1 训练集",
        "",
        f"- 状态：{'PASS' if g1['pass'] else 'FAIL'}",
        f"- 合成因子 rank IC：{fmt_num(g1['rank_ic'])}（阈值 ≥ 0.02，{'过' if g1['rank_ic_pass'] else '未过'}）",
        f"- ICIR：{fmt_num(g1['icir'])}（阈值 ≥ 0.25，{'过' if g1['icir_pass'] else '未过'}）",
        f"- 前 100 减后 100：{fmt_pct(g1['top_bottom_spread'])}（阈值 ≥ 0，{'过' if g1['top_bottom_pass'] else '未过'}）",
        f"- 单因子 IC 较大者：{fmt_num(g1['max_single_ic'])}（阈值 ≥ 0.015，{'过' if g1['single_ic_pass'] else '未过'}）",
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
    lines += ["", "## 门 3 样本外", "", f"- 状态：{g3.get('status')}", f"- 年化超额：{fmt_pct(g3.get('ann_excess'))}", ""]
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
