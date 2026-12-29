# -*- coding: utf-8 -*-
"""智谱冻结的「买卖价差代理」月频研究。

前十五条已经关闭，本脚本不改它们的参数。
股票池是中证800。信号是 Corwin–Schultz 高低价价差取负，做多价差更小的股票。
α 用修正后的原式，γ 进入 α；α < 0 记为 0。符号不翻转。
训练起点冻结为 2007-01-31。单因子，没有第二套权重。
Paper=NO，Live=NO。不改 Forward。

库内 high/low/open/close 已是连续复权价。未复权价 = 复权价 / factor，只用于涨跌停和 1 元过滤。
"""

from __future__ import annotations

import json
import sys
from bisect import bisect_left, bisect_right
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zhipu_fm_csi800_v1 as B
import zhipu_smr_csi800_v1 as H

DATA_ROOT = H.DATA_ROOT
OUT_DIR = Path(__file__).resolve().parent / "factor_lab_output" / "Zhipu_CSP_CSI800_v1"
# 信号窗口只看 20 个交易日。从 2005 年起切，是为了上市满 243 天的过滤，不把老股票算成次新。
SLICE_START, SLICE_END = "2005-01-04", "2026-12-15"
TRAIN_SIGNAL_START = "2007-01-31"
# 窗口 [T-19, T] 共 20 个交易日，相邻对最多 19 个。有效对少于此数则本期没有信号。
PAIR_WINDOW = 19
MIN_PAIRS = 12
# 分母 3 - 2√2。写成常数，避免每个元素重复开方。
CS_DENOM = 3.0 - 2.0 * np.sqrt(2.0)


def corwin_schultz_spread(high: np.ndarray, low: np.ndarray) -> np.ndarray:
    """用相邻两个交易日的最高、最低价估计买卖价差。结果记在后一天。

    β 是两日各自高低价对数区间的平方和。γ 是两日合并区间的对数平方。
    α 小于 0 时记 0。任一日最高价不大于最低价，或价格非正，该对作废。
    """
    t_len, n = high.shape
    h0, l0 = high[:-1], low[:-1]
    h1, l1 = high[1:], low[1:]
    pair_ok = (
        np.isfinite(h0) & np.isfinite(l0) & np.isfinite(h1) & np.isfinite(l1)
        & (h0 > l0) & (h1 > l1)
    )
    spread = np.full((t_len, n), np.nan, dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        beta = np.log(h0 / l0) ** 2 + np.log(h1 / l1) ** 2
        gamma = np.log(np.maximum(h0, h1) / np.minimum(l0, l1)) ** 2
        alpha = (np.sqrt(2.0 * beta) - np.sqrt(beta)) / CS_DENOM - np.sqrt(np.maximum(gamma, 0.0) / CS_DENOM)
        alpha = np.where(alpha < 0.0, 0.0, alpha)
        raw = 2.0 * (np.exp(alpha) - 1.0) / (1.0 + np.exp(alpha))
    # 布尔索引赋值不会写回视图，所以先在前 t-1 行上做成完整数组再贴回后一天。
    good = pair_ok & np.isfinite(raw)
    body = np.full(h1.shape, np.nan, dtype=np.float64)
    body[good] = raw[good]
    spread[1:] = body
    return spread


def monthly_factor(spread: np.ndarray, sigs: list[int]) -> np.ndarray:
    """信号日 T 上，对 [T-18, T] 这 19 个相邻对取价差均值再取负。

    这 19 对的两个端点都落在 [T-19, T] 里。有效对不足 12 个则记缺失。
    """
    finite = np.isfinite(spread)
    csum = np.cumsum(np.where(finite, spread, 0.0), axis=0)
    ccnt = np.cumsum(finite, axis=0)
    out = np.full((len(sigs), spread.shape[1]), np.nan, dtype=np.float64)
    for s, t in enumerate(sigs):
        if t < PAIR_WINDOW:
            continue
        # cumsum[t] 含 0..t，减去 t-19 处，剩下的是下标 t-18..t，正好 19 对。
        cnt = ccnt[t] - ccnt[t - PAIR_WINDOW]
        sm = csum[t] - csum[t - PAIR_WINDOW]
        good = cnt >= MIN_PAIRS
        out[s, good] = -sm[good] / cnt[good]
    return out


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
    adj_high = cube["high"].copy()
    adj_low = cube["low"].copy()
    for arr in (adj_open, adj_close, adj_high, adj_low):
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

    scan = B.month_end_indices(dates, TRAIN_SIGNAL_START)
    if not scan or dates[scan[0]] != TRAIN_SIGNAL_START:
        raise RuntimeError(f"冻结起点 {TRAIN_SIGNAL_START} 不是可成交的月末")
    n_first = int(member[scan[0]].sum())
    if n_first < B.MEMBER_MIN:
        raise RuntimeError(f"冻结起点成分只有 {n_first}，不足 {B.MEMBER_MIN}")
    sigs = scan
    print(f"冻结首个信号日 {TRAIN_SIGNAL_START} 成分 {n_first}", flush=True)

    print("高低价价差", flush=True)
    spread = corwin_schultz_spread(adj_high, adj_low)
    f_c = monthly_factor(spread, sigs)
    finite_f = int(np.isfinite(f_c).sum())
    cross_std = float(np.nanstd(f_c))
    print(f"价差因子覆盖 {finite_f} 横截面标准差 {cross_std}", flush=True)
    if finite_f == 0 or not np.isfinite(cross_std) or cross_std == 0.0:
        raise RuntimeError("价差因子没有横截面差异，不能排序")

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
    z = np.full((t_len, n), np.nan)
    reg_ok = np.zeros(t_len, dtype=bool)
    reg_n = np.zeros(t_len, dtype=np.int32)
    print("中性化", flush=True)
    for t in sigs:
        s = sig_pos[t]
        if n_filtered[t] < B.ELIGIBLE_MIN:
            continue
        cols = np.flatnonzero(filtered[t] & np.isfinite(f_c[s]) & np.isfinite(log_amt[t]) & np.isfinite(ret20[t]))
        reg_n[t] = int(cols.size)
        if cols.size < B.REG_MIN:
            continue
        # neutralize 内部加截距，对应规格里的 1 + log(amount_20d) + ret_20d。
        controls = np.column_stack([log_amt[t, cols], ret20[t, cols]])
        uz = H.rank_unit(H.neutralize(f_c[s, cols], controls))
        if not np.isfinite(uz).all():
            continue
        z[t, cols] = uz
        reg_ok[t] = True

    train = [t for t in sigs if B.in_span(dates[t], TRAIN_SIGNAL_START, B.TRAIN_END)]
    valid = [t for t in sigs if B.in_span(dates[t], B.VALID_START, B.VALID_END)]
    oos = [t for t in sigs if B.in_span(dates[t], B.OOS_START, B.OOS_END)]
    n_train_ok = int(reg_ok[train].sum()) if train else 0
    n_train_signals = len(train)
    print(f"信号 train/valid/oos {n_train_signals}/{len(valid)}/{len(oos)} 训练有效月 {n_train_ok}", flush=True)
    months_ok = n_train_ok >= B.MIN_TRAIN_MONTHS
    score = np.full((t_len, n), np.nan)
    if months_ok:
        for t in sigs:
            if reg_ok[t]:
                score[t] = z[t]
    ics, spreads = [], []
    for t in train:
        ics.append(H.spearman(z[t], fwd[t]))
        if months_ok:
            mask = np.isfinite(score[t]) & np.isfinite(fwd[t])
            if int(mask.sum()) >= 200:
                vals, fut = score[t][mask], fwd[t][mask]
                order = np.argsort(-vals, kind="mergesort")
                spreads.append(float(fut[order[:100]].mean() - fut[order[-100:]].mean()))
    ic_arr = np.array([x for x in ics if np.isfinite(x)], dtype=float)
    ic_mu = float(ic_arr.mean()) if ic_arr.size else float("nan")
    ic_sd = float(ic_arr.std(ddof=1)) if ic_arr.size > 1 else float("nan")
    icir = ic_mu / ic_sd if np.isfinite(ic_sd) and ic_sd > 0 else float("nan")
    spread_tb = float(np.mean(spreads)) if spreads else float("nan")
    print(f"IC={ic_mu} ICIR={icir} months={n_train_ok}", flush=True)
    gate1 = {
        "rank_ic": ic_mu,
        "rank_ic_pass": bool(np.isfinite(ic_mu) and ic_mu >= 0.02),
        "icir": icir,
        "icir_pass": bool(np.isfinite(icir) and icir >= 0.25),
        "top_bottom_spread": spread_tb,
        "top_bottom_pass": bool(np.isfinite(spread_tb) and spread_tb >= 0),
        "valid_months": n_train_ok,
        "valid_months_pass": months_ok,
        "train_month_ends": n_train_signals,
    }
    gate1["pass"] = bool(months_ok and gate1["rank_ic_pass"] and gate1["icir_pass"] and gate1["top_bottom_pass"])

    ffill_close = H.ffill_2d(adj_close)
    books = {}
    if months_ok:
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

    gate2 = gate_port(books.get("valid", {}).get("net")) if months_ok else {"pass": False}
    oos_stats = books.get("oos", {}).get("net")
    if not months_ok or not oos_stats:
        gate3 = {"status": "FAIL", "ann_excess": None}
    else:
        e = oos_stats["ann_excess"]
        status = "PASS" if np.isfinite(e) and e >= 0.04 else ("DECAY" if np.isfinite(e) and e >= 0 else "FAIL")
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

    pd.DataFrame(
        [{"date": dates[t], "ic": H.spearman(z[t], fwd[t]), "reg_n": int(reg_n[t]), "n_filtered": int(n_filtered[t])} for t in train]
    ).to_csv(OUT_DIR / "ic_train.csv", index=False)
    result = {
        "package": "Zhipu_CSP_CSI800_v1",
        "status": overall,
        "failed_at": failed_at,
        "paper": False,
        "live": False,
        "forward_modified": False,
        "universe": "csi800_pit",
        "benchmark": "csi800_sh000906",
        "train_signal_start": TRAIN_SIGNAL_START,
        "members_on_first_signal": n_first,
        "factor_coverage": finite_f,
        "factor_cross_std": cross_std,
        "alpha_formula": "(sqrt(2*beta)-sqrt(beta))/(3-2*sqrt(2)) - sqrt(gamma/(3-2*sqrt(2))); alpha<0 -> 0",
        "gate1": gate1,
        "gate2": gate2,
        "gate3": gate3,
        "books": books,
        "n_signals": {"train": len(train), "valid": len(valid), "oos": len(oos)},
        "reg_ok_signals": int(reg_ok[sigs].sum()),
        "execution_note": "月频开盘换仓，权重随复权价漂移。信号是 [T-19,T] 内有效相邻高低价价差的均值取负。有效对不足12则缺失。单因子，符号不翻转。过滤后不足500只跳过；回归样本再少于30只也跳过。",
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
        "# 买卖价差代理（中证800，月频）",
        "",
        "规划来源：智谱清言。已经关闭的十五条没有重跑，也没有改参数。",
        "α 使用修正后的公式，γ 进入 α；α < 0 记为 0。其余规格未改。",
        "Paper=NO，Live=NO。未改 Forward。",
        "",
        "## 冻结规格",
        "",
        f"- 股票池：中证800历史成分。基准：中证800指数。首个训练信号日：{result['train_signal_start']}，当日成分 {result['members_on_first_signal']} 只。",
        "- 信号：相邻两日最高、最低价的 Corwin–Schultz 价差，在信号日前 20 个交易日内取有效对均值再取负。有效对不足 12 个则剔除。符号不翻转。",
        "- 对对数 20 日成交额和 20 日收益做横截面残差（回归含截距），再按 2×平均秩/N−1 做成秩。不缩尾。过滤后不足 500 只的月份跳过。单因子，不再配第二套权重。",
        "- 月频。目标 100 只等权，已持有且仍在前 150 名则保留。可买不足 80 只则不调仓。买入 18bp，卖出 22bp。",
        "- 持有方式是月频换仓后随价格漂移。每一段从现金开始，段末计入一次卖出成本。",
        "",
        "## 门 1 训练集",
        "",
        f"- 状态：{'PASS' if g1['pass'] else 'FAIL'}",
        f"- rank IC：{fmt_num(g1['rank_ic'])}（阈值 ≥ 0.02，{'过' if g1['rank_ic_pass'] else '未过'}）",
        f"- ICIR：{fmt_num(g1['icir'])}（阈值 ≥ 0.25，{'过' if g1['icir_pass'] else '未过'}）",
        f"- 前 100 减后 100：{fmt_pct(g1['top_bottom_spread'])}（阈值 ≥ 0，{'过' if g1['top_bottom_pass'] else '未过'}）",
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
