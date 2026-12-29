# -*- coding: utf-8 -*-
"""智谱冻结的「大单聪明钱反转」周频研究。

只读本机 Qlib A 股日频库，按 2026-12-16 两轮规划执行：
中证800 历史成分、大单净流入 5 日均值 + 5 日反转、训练段冻结权重、
验证段与样本外各只跑一次。Paper=NO，Live=NO。

组合收益按周频真实持有：信号日收盘后决策，下一交易日开盘换仓，
持仓权重随复权价格漂移。这与「期内每日再平衡等权」的近似不同，
否则周频换手和开盘成交无法同时成立。
"""

from __future__ import annotations

import json
import math
from bisect import bisect_left, bisect_right
from pathlib import Path

import numpy as np
import pandas as pd

# 数据与产出位置。研究包证据放在 factor_lab_output，不改 Forward。
DATA_ROOT = Path.home() / ".qlib" / "qlib_data" / "cn_data"
OUT_DIR = (
    Path(__file__).resolve().parent
    / "factor_lab_output"
    / "Zhipu_SMR_CSI800_v1"
)

# 样本切分（信号日，含端点）
TRAIN_START, TRAIN_END = "2017-01-03", "2021-12-31"
VALID_START, VALID_END = "2022-01-01", "2023-12-31"
OOS_START, OOS_END = "2024-01-02", "2026-12-15"
# 行情切片要覆盖训练前的 20 日窗口
SLICE_START = "2016-01-04"
SLICE_END = "2026-12-15"

BUY_COST = 0.0015
SELL_COST = 0.0020
# 第 6 个有效交易日若离信号日太远，不再当作 5 日标签
FWD_MAX_GAP = 15
REG_MIN = 300
HOLD_MIN = 60
HOLD_MAX = 100
BUFFER_RANK = 150


def rolling_mean_count(a: np.ndarray, window: int, min_count: int) -> tuple[np.ndarray, np.ndarray]:
    """沿时间轴做跳过缺失值的滚动均值。

    a 形状 (T, N)。窗口含当日，向后看 window 根。有效根数不足 min_count 则为 NaN。
    """
    finite = np.isfinite(a)
    filled = np.where(finite, a, 0.0)
    c = np.cumsum(filled, axis=0)
    k = np.cumsum(finite.astype(np.float64), axis=0)
    c_pad = np.vstack([np.zeros((1, a.shape[1])), c])
    k_pad = np.vstack([np.zeros((1, a.shape[1])), k])
    s = c_pad[window:] - c_pad[:-window]
    n = k_pad[window:] - k_pad[:-window]
    out_s = np.full(a.shape, np.nan, dtype=np.float64)
    out_n = np.zeros(a.shape, dtype=np.float64)
    out_s[window - 1 :] = s
    out_n[window - 1 :] = n
    mean = out_s / np.where(out_n > 0, out_n, np.nan)
    mean[out_n < min_count] = np.nan
    return mean, out_n


def ffill_2d(a: np.ndarray) -> np.ndarray:
    """沿时间轴向前填充。开头连续缺失保持 NaN。"""
    finite = np.isfinite(a)
    idx = np.where(finite, np.arange(a.shape[0])[:, None], 0)
    np.maximum.accumulate(idx, axis=0, out=idx)
    cols = np.arange(a.shape[1])[None, :]
    out = a[idx, cols]
    seen = np.maximum.accumulate(finite, axis=0)
    out = np.where(seen, out, np.nan)
    return out


def read_bin_aligned(path: Path, cal_start: int, length: int) -> tuple[np.ndarray, int]:
    """读取 Qlib 日频 bin，对齐到切片日历。

    文件第一个 float32 是全历史日历上的起始下标，其后是数据。
    返回 (切片上的数组, 全历史起始下标)。文件不存在时起始下标为 -1。
    """
    out = np.full(length, np.nan, dtype=np.float64)
    if not path.exists():
        return out, -1
    raw = np.fromfile(path, dtype="<f4")
    if raw.size < 2:
        return out, -1
    start = int(raw[0])
    data = raw[1:].astype(np.float64)
    src_from = max(0, cal_start - start)
    dst_from = max(0, start - cal_start)
    n = min(data.size - src_from, length - dst_from)
    if n > 0 and src_from < data.size:
        out[dst_from : dst_from + n] = data[src_from : src_from + n]
    return out, start


def limit_amps(codes: list[str], dates: list[str]) -> np.ndarray:
    """按代码和日期给出涨跌停幅度。

    创业板 2020-08-24 起为 20%，此前 10%；科创板 20%；
    北交所及 4/8 开头 30%；其余主板 10%。
    """
    amps = np.full((len(dates), len(codes)), 0.10, dtype=np.float64)
    cut = next(i for i, d in enumerate(dates) if d >= "2020-08-24")
    for j, code in enumerate(codes):
        body = code[2:]
        if body.startswith("300") or body.startswith("301"):
            amps[cut:, j] = 0.20
        elif body.startswith("688"):
            amps[:, j] = 0.20
        elif code.startswith("bj") or body.startswith("4") or body.startswith("8"):
            amps[:, j] = 0.30
    return amps


def rank_unit(values: np.ndarray) -> np.ndarray:
    """把有限值变成 [-1, 1] 的横截面秩。缺失保持 NaN。最大值为 +1。"""
    out = np.full(values.shape, np.nan, dtype=np.float64)
    mask = np.isfinite(values)
    n = int(mask.sum())
    if n == 0:
        return out
    ranks = pd.Series(values[mask]).rank(method="average").to_numpy()
    out[mask] = 2.0 * ranks / n - 1.0
    return out


def spearman(a: np.ndarray, b: np.ndarray, min_n: int = 30) -> float:
    """两列同时有效的秩相关。样本过少或无波动时返回 NaN。"""
    mask = np.isfinite(a) & np.isfinite(b)
    if int(mask.sum()) < min_n:
        return float("nan")
    ra = pd.Series(a[mask]).rank(method="average").to_numpy()
    rb = pd.Series(b[mask]).rank(method="average").to_numpy()
    if np.std(ra) == 0 or np.std(rb) == 0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


def neutralize(y: np.ndarray, controls: np.ndarray) -> np.ndarray:
    """横截面 OLS 残差。controls 不含截距，函数内部加截距。不缩尾。

    解释变量先做横截面标准化，只为避免成交额量纲把解撑爆。
    标准化不改变残差，因为只是解释变量的可逆线性变换。
    """
    x = np.asarray(controls, dtype=np.float64).copy()
    mu = np.nanmean(x, axis=0)
    sd = np.nanstd(x, axis=0)
    sd = np.where(sd < 1e-12, 1.0, sd)
    x = (x - mu) / sd
    x = np.column_stack([np.ones(len(y)), x])
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    resid = y - x @ beta
    resid[~np.isfinite(resid)] = np.nan
    return resid


def self_test() -> None:
    """滚动均值和前向填充的最小自检，避免后面整段回测踩空。"""
    a = np.array([[1.0], [2.0], [np.nan], [4.0], [5.0]])
    mean, cnt = rolling_mean_count(a, 3, 2)
    assert abs(mean[2, 0] - 1.5) < 1e-9, mean[2, 0]
    assert abs(mean[3, 0] - 3.0) < 1e-9, mean[3, 0]
    assert abs(mean[4, 0] - 4.5) < 1e-9, mean[4, 0]
    assert cnt[1, 0] == 0
    filled = ffill_2d(np.array([[np.nan, 1.0], [2.0, np.nan], [np.nan, np.nan]]))
    assert np.isnan(filled[0, 0])
    assert filled[1, 0] == 2.0 and filled[2, 0] == 2.0
    assert filled[1, 1] == 1.0 and filled[2, 1] == 1.0


def load_calendar() -> list[str]:
    text = (DATA_ROOT / "calendars" / "day.txt").read_text().splitlines()
    return [x.strip() for x in text if x.strip()]


def load_membership(dates: list[str]) -> dict[str, list[tuple[str, str]]]:
    """读取中证800历史成分区间。代码用小写，与特征目录一致。"""
    out: dict[str, list[tuple[str, str]]] = {}
    raw = (DATA_ROOT / "instruments" / "csi800.txt").read_text().splitlines()
    for line in raw:
        parts = line.split()
        if len(parts) < 3:
            continue
        code, start, end = parts[0].lower(), parts[1], parts[2]
        if end < SLICE_START or start > SLICE_END:
            continue
        out.setdefault(code, []).append((start, end))
    # 只保留切片内确实出现过的股票
    kept = {}
    for code, spans in out.items():
        if any(not (e < dates[0] or s > dates[-1]) for s, e in spans):
            kept[code] = spans
    return kept


def week_end_indices(dates: list[str]) -> list[int]:
    """每个 ISO 周的最后一个交易日，且落在全样本内，并且还有下一交易日可成交。"""
    buckets: dict[tuple[int, int], int] = {}
    for i, ds in enumerate(dates):
        if ds < TRAIN_START or ds > OOS_END:
            continue
        if i + 1 >= len(dates):
            continue
        iso = dt_isocalendar(ds)
        buckets[iso] = i  # 顺序扫描，后者覆盖，得到该周最后交易日
    return sorted(buckets.values())


def dt_isocalendar(ds: str) -> tuple[int, int]:
    y, m, d = int(ds[0:4]), int(ds[5:7]), int(ds[8:10])
    iso = __import__("datetime").date(y, m, d).isocalendar()
    return int(iso[0]), int(iso[1])


def in_span(ds: str, start: str, end: str) -> bool:
    return start <= ds <= end


def apply_growth(
    weights: dict[str, float], cash_w: float, mult: dict[str, float]
) -> tuple[dict[str, float], float, float]:
    """按乘数把权重从上一时点拖到下一时点。返回新权重、现金权重、净值乘数。"""
    growth = cash_w
    grown: dict[str, float] = {}
    for code, w in weights.items():
        m = mult.get(code, 1.0)
        growth += w * m
        grown[code] = w * m
    if not np.isfinite(growth) or growth <= 0:
        raise RuntimeError("组合净值乘数异常")
    out = {c: v / growth for c, v in grown.items() if v > 0}
    return out, cash_w / growth, float(growth)


def tradable_open(vol: float, px: float) -> bool:
    return np.isfinite(vol) and vol > 0 and np.isfinite(px) and px > 0


def build_targets(
    sigs: list[int],
    dates: list[str],
    codes: list[str],
    member: np.ndarray,
    score: np.ndarray,
    amount20: np.ndarray,
    volume: np.ndarray,
    limit_up: np.ndarray,
    limit_down: np.ndarray,
    bad3: np.ndarray,
    age_ok: np.ndarray,
    reg_ok: np.ndarray,
) -> dict[int, dict]:
    """段内独立建仓。缓冲名次只在本段已持有的决策组合上生效。"""
    code_ix = {c: j for j, c in enumerate(codes)}
    held: set[str] = set()
    out: dict[int, dict] = {}
    for t in sigs:
        if not reg_ok[t]:
            out[t] = {"skip": True, "reason": "regression_n<300", "target": sorted(held)}
            continue
        mem = member[t]
        amt = amount20[t]
        mem_amt = amt[mem & np.isfinite(amt)]
        if mem_amt.size == 0:
            thr = np.inf
        else:
            thr = float(np.nanpercentile(mem_amt, 10))
        eligible = []
        sc = score[t]
        for j, code in enumerate(codes):
            if not mem[j] or not np.isfinite(sc[j]) or not age_ok[t, j] or bad3[t, j]:
                continue
            if (not np.isfinite(amt[j])) or amt[j] <= thr:
                continue
            eligible.append(j)
        if len(eligible) == 0:
            out[t] = {"skip": True, "reason": "no_eligible", "target": sorted(held)}
            continue
        elig_scores = np.array([sc[j] for j in eligible])
        order = np.argsort(-elig_scores, kind="mergesort")
        rank = {eligible[k]: r + 1 for r, k in enumerate(order)}
        ranked_codes = [codes[eligible[k]] for k in order]

        forced = []
        for code in held:
            j = code_ix[code]
            vol = volume[t, j]
            halted = (not np.isfinite(vol)) or vol <= 0
            if limit_down[t, j] or halted:
                forced.append(code)
        forced_set = set(forced)
        kept = list(forced)
        for code in held:
            if code in forced_set:
                continue
            j = code_ix[code]
            rnk = rank.get(j)
            if rnk is not None and rnk <= BUFFER_RANK:
                kept.append(code)
        kept_set = set(kept)
        for code in ranked_codes:
            if len(kept) >= HOLD_MAX:
                break
            if code in kept_set:
                continue
            j = code_ix[code]
            if limit_up[t, j]:
                continue
            kept.append(code)
            kept_set.add(code)
        if len(forced) >= HOLD_MAX:
            kept = list(forced)
        if len(kept) < HOLD_MIN:
            out[t] = {"skip": True, "reason": "tradable<60", "target": sorted(held), "n_candidate": len(kept)}
            continue
        held = set(kept)
        out[t] = {"skip": False, "reason": "rebalance", "target": kept, "n": len(kept)}
    return out


def run_book(
    day_start: int,
    day_end: int,
    decisions: dict[int, dict],
    dates: list[str],
    codes: list[str],
    adj_open: np.ndarray,
    adj_close: np.ndarray,
    volume: np.ndarray,
    ffill_close: np.ndarray,
    bench_close: np.ndarray,
    charge_cost: bool,
) -> dict:
    """从现金开始跑一段周频组合。day_end 为排他上界。

    最后一天收盘后按卖出成本一次性了结，避免把仓位带进下一段。
    """
    ix = {c: j for j, c in enumerate(codes)}
    weights: dict[str, float] = {}
    cash_w = 1.0
    nav = 1.0
    nav_gross = 1.0
    # 零成本账本单独走，避免成本开关把两套净值缠在一起
    # 这里只记一套；调用方用 charge_cost 各跑一次
    exec_of = {}
    for t, dec in decisions.items():
        if t + 1 < len(dates):
            exec_of[t + 1] = t
    rows = []
    turnovers = []
    last_day = day_end - 1
    for d in range(day_start, day_end):
        nav_before = nav
        # 先走到开盘，供换仓使用。不可成交的持仓价格保持不变。
        mult_open = {}
        for code in weights:
            j = ix[code]
            prev = ffill_close[d - 1, j] if d > 0 else np.nan
            px = adj_open[d, j]
            vol = volume[d, j]
            if tradable_open(vol, px) and np.isfinite(prev) and prev > 0:
                mult_open[code] = px / prev
            else:
                mult_open[code] = 1.0
        weights, cash_w, g_open = apply_growth(weights, cash_w, mult_open)
        nav *= g_open

        sell_w = 0.0
        buy_w = 0.0
        traded = False
        if d in exec_of:
            dec = decisions[exec_of[d]]
            if dec.get("skip"):
                traded = False
            else:
                prev_codes = set(weights)
                filled = []
                for code in dec["target"]:
                    j = ix[code]
                    can = tradable_open(volume[d, j], adj_open[d, j])
                    if code in prev_codes and not can:
                        filled.append(code)
                    elif can:
                        filled.append(code)
                if len(filled) < HOLD_MIN and weights:
                    traded = False
                elif len(filled) < HOLD_MIN:
                    traded = False
                else:
                    traded = True
                    w_old = dict(weights)
                    w_new = {c: 1.0 / len(filled) for c in filled}
                    for code, w in w_old.items():
                        sell_w += max(w - w_new.get(code, 0.0), 0.0)
                    for code, w in w_new.items():
                        buy_w += max(w - w_old.get(code, 0.0), 0.0)
                    cost = (SELL_COST * sell_w + BUY_COST * buy_w) if charge_cost else 0.0
                    nav *= 1.0 - cost
                    weights = w_new
                    cash_w = 0.0
            turnovers.append(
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

        # 开盘到收盘。当日没有开盘成交价的持仓，改记全日收盘收益。
        mult_close = {}
        for code in list(weights):
            j = ix[code]
            op = adj_open[d, j]
            cl = adj_close[d, j]
            vol = volume[d, j]
            prev = ffill_close[d - 1, j] if d > 0 else np.nan
            if tradable_open(vol, op) and np.isfinite(cl) and cl > 0 and op > 0:
                mult_close[code] = cl / op
            elif np.isfinite(prev) and prev > 0 and np.isfinite(cl) and cl > 0:
                # 开盘不可用时，全日收益还没记过（开盘乘数是 1）
                if not tradable_open(vol, op):
                    mult_close[code] = cl / prev
                else:
                    mult_close[code] = 1.0
            else:
                mult_close[code] = 1.0
        weights, cash_w, g_close = apply_growth(weights, cash_w, mult_close)
        nav *= g_close

        if d == last_day and charge_cost:
            invested = sum(weights.values())
            nav *= 1.0 - SELL_COST * invested

        bprev = bench_close[d - 1] if d > 0 else np.nan
        bnow = bench_close[d]
        if np.isfinite(bprev) and bprev > 0 and np.isfinite(bnow) and bnow > 0:
            r_b = bnow / bprev - 1.0
        else:
            r_b = 0.0
        r_p = nav / nav_before - 1.0
        rows.append(
            {
                "date": dates[d],
                "r_p": r_p,
                "r_b": r_b,
                "r_ex": r_p - r_b,
                "nav": nav,
                "n": len(weights),
            }
        )
        nav_gross = nav  # 占位，真实零成本由第二次调用给出
    rets = pd.DataFrame(rows)
    return {"nav_end": nav, "daily": rets, "turns": pd.DataFrame(turnovers), "nav_gross_unused": nav_gross}


def summarize_excess(daily: pd.DataFrame, turns: pd.DataFrame) -> dict:
    """按冻结口径汇总超额：算术日超额、252 日年化、Sharpe 无风险利率为 0。"""
    if daily.empty:
        return {"n_days": 0}
    r = daily["r_ex"].to_numpy(dtype=float)
    mean = float(np.mean(r))
    std = float(np.std(r, ddof=1)) if len(r) > 1 else float("nan")
    nev = np.cumprod(1.0 + r)
    peak = np.maximum.accumulate(nev)
    dd = nev / peak - 1.0
    mdd = float(-np.min(dd))  # 正数，0.12 表示回撤 12%
    # 单边换手：只统计实际发生卖出的调仓；跳过的周卖出为 0，一并计入均值
    if turns.empty:
        sell_mean = float("nan")
        n_reb = 0
    else:
        sell_mean = float(turns["sell_turnover"].mean())
        n_reb = int(len(turns))
    return {
        "n_days": int(len(r)),
        "start": daily["date"].iloc[0],
        "end": daily["date"].iloc[-1],
        "ann_excess": mean * 252.0,
        "excess_sharpe": (mean / std * math.sqrt(252.0)) if std and np.isfinite(std) and std > 0 else float("nan"),
        "mdd": mdd,
        "sell_turnover_mean": sell_mean,
        "n_rebalance": n_reb,
        "nav_end": float(daily["nav"].iloc[-1]),
    }


def ic_block(sig_idx: list[int], dates: list[str], z: np.ndarray, fwd: np.ndarray, score: np.ndarray | None) -> dict:
    """计算一段信号日上的秩 IC，以及前 100 与后 100 的未来收益差。"""
    ics_a, ics_b, ics_s, spreads = [], [], [], []
    for t in sig_idx:
        if z is None:
            continue
        ics_a.append(spearman(z["A"][t], fwd[t]))
        ics_b.append(spearman(z["B"][t], fwd[t]))
        if score is not None:
            ics_s.append(spearman(score[t], fwd[t]))
            mask = np.isfinite(score[t]) & np.isfinite(fwd[t])
            n = int(mask.sum())
            if n >= 200:
                vals = score[t][mask]
                fut = fwd[t][mask]
                order = np.argsort(-vals, kind="mergesort")
                top = float(np.mean(fut[order[:100]]))
                bot = float(np.mean(fut[order[-100:]]))
                spreads.append(top - bot)
    def _mean(xs):
        arr = np.array([x for x in xs if np.isfinite(x)], dtype=float)
        if arr.size == 0:
            return float("nan"), 0, float("nan")
        mu = float(arr.mean())
        sd = float(arr.std(ddof=1)) if arr.size > 1 else float("nan")
        icir = mu / sd if np.isfinite(sd) and sd > 0 else float("nan")
        return mu, int(arr.size), icir

    a_mu, a_n, a_ir = _mean(ics_a)
    b_mu, b_n, b_ir = _mean(ics_b)
    s_mu, s_n, s_ir = _mean(ics_s)
    sp = np.array(spreads, dtype=float)
    return {
        "ic_a": a_mu,
        "ic_b": b_mu,
        "ic_a_n": a_n,
        "ic_b_n": b_n,
        "ic_score": s_mu,
        "ic_score_n": s_n,
        "icir_score": s_ir,
        "icir_a": a_ir,
        "icir_b": b_ir,
        "top_bottom_spread": float(sp.mean()) if sp.size else float("nan"),
        "top_bottom_n": int(sp.size),
        "ic_score_series": [
            {"date": dates[t], "ic": ics_s[k]}
            for k, t in enumerate(sig_idx)
            if score is not None and k < len(ics_s)
        ],
    }


def json_ready(obj):
    """把 NaN 转成 None，便于写入 JSON。"""
    if isinstance(obj, dict):
        return {k: json_ready(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [json_ready(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        return None if not np.isfinite(v) else v
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return obj


def main() -> None:
    self_test()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    full_cal = load_calendar()
    cal_pos = {d: i for i, d in enumerate(full_cal)}
    dates = [d for d in full_cal if SLICE_START <= d <= SLICE_END]
    slice_origin = cal_pos[dates[0]]
    print(f"日历切片 {dates[0]} ~ {dates[-1]} 共 {len(dates)} 天", flush=True)

    spans = load_membership(dates)
    codes = sorted(spans)
    print(f"中证800窗口内出现过的代码 {len(codes)}", flush=True)
    t_len, n = len(dates), len(codes)
    member = np.zeros((t_len, n), dtype=bool)
    for j, code in enumerate(codes):
        for start, end in spans[code]:
            i0 = bisect_left(dates, start)
            i1 = bisect_right(dates, end)
            if i0 < i1:
                member[i0:i1, j] = True

    fields = ["open", "high", "low", "close", "volume", "amount", "factor", "adjclose", "l2_large_net_buy_amount_ratio"]
    cube = {name: np.full((t_len, n), np.nan, dtype=np.float64) for name in fields}
    list_start = np.full(n, -1, dtype=np.int64)
    for j, code in enumerate(codes):
        base = DATA_ROOT / "features" / code
        if j % 400 == 0:
            print(f"读取行情 {j}/{n}", flush=True)
        for name in fields:
            arr, start = read_bin_aligned(base / f"{name}.day.bin", slice_origin, t_len)
            cube[name][:, j] = arr
            if name == "close":
                list_start[j] = start
    bench, _ = read_bin_aligned(DATA_ROOT / "features" / "sh000906" / "close.day.bin", slice_origin, t_len)
    if not np.isfinite(bench).any():
        raise RuntimeError("中证800指数 sh000906 没有收盘价")

    # 库内 open/high/low/close 已是同一套连续复权价（除权日收益连续）。
    # adjclose 只是 close 的常数倍，收益与 close 相同。
    # factor 用来还原未复权价：未复权价 = 复权价 / factor。涨跌停必须用未复权价。
    factor = cube["factor"].copy()
    factor[~(np.isfinite(factor) & (factor > 0))] = np.nan
    adj_open = cube["open"].copy()
    adj_close = cube["close"].copy()
    for arr in (adj_open, adj_close):
        arr[~(np.isfinite(arr) & (arr > 0))] = np.nan
    mode = "stored_ohlc_already_adjusted"
    err_mul, err_div = None, None
    print("复权约定：OHLC 直接作为复权价，未复权价 = OHLC / factor", flush=True)

    close = cube["close"]
    high = cube["high"]
    low = cube["low"]
    volume = cube["volume"]
    amount = cube["amount"]
    l2 = cube["l2_large_net_buy_amount_ratio"]

    fA, _ = rolling_mean_count(l2, 5, 3)
    ret5 = np.full((t_len, n), np.nan)
    ret5[5:] = adj_close[5:] / adj_close[:-5] - 1.0
    fB = -ret5
    amount20, _ = rolling_mean_count(amount, 20, 15)
    ret20 = np.full((t_len, n), np.nan)
    ret20[20:] = adj_close[20:] / adj_close[:-20] - 1.0
    daily_ret = np.full((t_len, n), np.nan)
    daily_ret[1:] = adj_close[1:] / adj_close[:-1] - 1.0
    # 波动用 20 个日收益的样本标准差。均值和二阶矩都跳过缺失。
    ret_mean, ret_cnt = rolling_mean_count(daily_ret, 20, 15)
    ret_sq, _ = rolling_mean_count(np.where(np.isfinite(daily_ret), daily_ret ** 2, np.nan), 20, 15)
    var = ret_sq - ret_mean ** 2
    # 样本方差系数只在有效根数大于 1 时计算，避免 0 除警告把方差写成 inf
    sample_scale = np.ones_like(ret_cnt)
    np.divide(ret_cnt, np.maximum(ret_cnt - 1.0, 1.0), out=sample_scale, where=ret_cnt > 1)
    var = np.where(ret_cnt > 1, var * sample_scale, np.nan)
    var[var < 0] = 0.0
    vol20 = np.sqrt(var)
    log_amt = np.where(np.isfinite(amount20) & (amount20 > 0), np.log(amount20), np.nan)

    global_idx = slice_origin + np.arange(t_len)
    age_days = global_idx[:, None] - list_start[None, :]
    age_ok = (list_start[None, :] >= 0) & (age_days >= 119)
    young = (list_start[None, :] >= 0) & (age_days >= 0) & (age_days < 20)

    amps = limit_amps(codes, dates)
    # 涨跌停用未复权价。复权价在除权日是连续的，不能拿来和涨跌停幅度比。
    raw_close = close / factor
    raw_high = high / factor
    raw_low = low / factor
    raw_ret = np.full((t_len, n), np.nan)
    raw_ret[1:] = raw_close[1:] / raw_close[:-1] - 1.0
    raw_ret[~(np.isfinite(raw_close) & (raw_close > 0))] = np.nan
    same_high = np.round(raw_close, 2) == np.round(raw_high, 2)
    same_low = np.round(raw_close, 2) == np.round(raw_low, 2)
    limit_up = same_high & np.isfinite(raw_ret) & (raw_ret >= 0.97 * amps)
    limit_down = same_low & np.isfinite(raw_ret) & (raw_ret <= -0.97 * amps)
    limit_up[young] = False
    limit_down[young] = False

    bad = ~np.isfinite(volume) | (volume <= 0)
    bad3 = bad.copy()
    bad3[1:] &= bad[:-1]
    bad3[2:] &= bad[:-2]
    bad3[:2] = True

    # 未来收益：该股票随后第 1 个和第 6 个有效交易日的复权开盘
    print("计算未来开盘收益", flush=True)
    fwd = np.full((t_len, n), np.nan)
    valid_px = np.isfinite(adj_open) & np.isfinite(volume) & (volume > 0) & (adj_open > 0)
    sigs = week_end_indices(dates)
    print(f"周信号 {len(sigs)} 个 {dates[sigs[0]]} ~ {dates[sigs[-1]]}", flush=True)
    for j in range(n):
        vidx = np.flatnonzero(valid_px[:, j])
        if vidx.size < 6:
            continue
        for t in sigs:
            k = int(np.searchsorted(vidx, t, side="right"))
            if k + 5 >= vidx.size:
                continue
            i1 = int(vidx[k])
            i6 = int(vidx[k + 5])
            if i6 - t > FWD_MAX_GAP:
                continue
            p1 = adj_open[i1, j]
            p6 = adj_open[i6, j]
            if p1 > 0 and np.isfinite(p6):
                fwd[t, j] = p6 / p1 - 1.0

    zA = np.full((t_len, n), np.nan)
    zB = np.full((t_len, n), np.nan)
    reg_ok = np.zeros(t_len, dtype=bool)
    reg_n = np.zeros(t_len, dtype=np.int32)
    print("横截面中性化", flush=True)
    for t in sigs:
        cols = []
        for j in range(n):
            if not member[t, j]:
                continue
            if not (
                np.isfinite(fA[t, j])
                and np.isfinite(fB[t, j])
                and np.isfinite(log_amt[t, j])
                and np.isfinite(ret20[t, j])
                and np.isfinite(vol20[t, j])
            ):
                continue
            cols.append(j)
        reg_n[t] = len(cols)
        if len(cols) < REG_MIN:
            continue
        idx = np.array(cols)
        controls = np.column_stack([log_amt[t, idx], ret20[t, idx], vol20[t, idx]])
        rA = neutralize(fA[t, idx], controls)
        rB = neutralize(fB[t, idx], controls)
        uA = rank_unit(rA)
        uB = rank_unit(rB)
        zA[t, idx] = uA
        zB[t, idx] = uB
        reg_ok[t] = True

    train_sigs = [t for t in sigs if in_span(dates[t], TRAIN_START, TRAIN_END)]
    valid_sigs = [t for t in sigs if in_span(dates[t], VALID_START, VALID_END)]
    oos_sigs = [t for t in sigs if in_span(dates[t], OOS_START, OOS_END)]
    print(f"信号数 train/valid/oos {len(train_sigs)}/{len(valid_sigs)}/{len(oos_sigs)}", flush=True)

    # 权重只在训练段冻结。因子用中性化后的秩，和最终打分用的是同一套。
    ic_train_raw = ic_block(train_sigs, dates, {"A": zA, "B": zB}, fwd, score=None)
    ic_a = ic_train_raw["ic_a"]
    ic_b = ic_train_raw["ic_b"]
    weight_rule_pass = bool(np.isfinite(ic_a) and np.isfinite(ic_b) and (ic_a + ic_b) > 0 and (ic_a > 0 or ic_b > 0))
    if weight_rule_pass:
        denom = max(ic_a, 0.0) + max(ic_b, 0.0)
        w_raw = max(ic_a, 0.0) / denom
        # 四舍五入到 0.05，另一项用 1 减，保证和为 1
        w_a = math.floor(w_raw / 0.05 + 0.5) * 0.05
        w_a = float(min(1.0, max(0.0, w_a)))
        w_b = float(1.0 - w_a)
    else:
        w_raw, w_a, w_b = float("nan"), float("nan"), float("nan")
    print(f"IC_A={ic_a} IC_B={ic_b} w=({w_a},{w_b}) weight_rule={weight_rule_pass}", flush=True)

    score = np.full((t_len, n), np.nan)
    if weight_rule_pass:
        for t in sigs:
            if not reg_ok[t]:
                continue
            score[t] = w_a * zA[t] + w_b * zB[t]

    train_ic = ic_block(train_sigs, dates, {"A": zA, "B": zB}, fwd, score if weight_rule_pass else None)
    gate1 = {
        "rank_ic": train_ic["ic_score"],
        "rank_ic_pass": bool(np.isfinite(train_ic["ic_score"]) and train_ic["ic_score"] >= 0.02),
        "icir": train_ic["icir_score"],
        "icir_pass": bool(np.isfinite(train_ic["icir_score"]) and train_ic["icir_score"] >= 0.25),
        "top_bottom_spread": train_ic["top_bottom_spread"],
        "top_bottom_pass": bool(np.isfinite(train_ic["top_bottom_spread"]) and train_ic["top_bottom_spread"] >= 0),
        "max_single_ic": float(np.nanmax([ic_a, ic_b])),
        "single_ic_pass": bool(np.isfinite(ic_a) and np.isfinite(ic_b) and max(ic_a, ic_b) >= 0.015),
        "weight_rule_pass": weight_rule_pass,
    }
    gate1["pass"] = bool(
        weight_rule_pass
        and gate1["rank_ic_pass"]
        and gate1["icir_pass"]
        and gate1["top_bottom_pass"]
        and gate1["single_ic_pass"]
    )

    ffill_close = ffill_2d(adj_close)

    def segment_days(sig_list: list[int], following: list[int]) -> tuple[int, int]:
        start = sig_list[0] + 1
        if following:
            end = following[0] + 1  # 下一段开盘成交日当天不计入本段
        else:
            end = len(dates)
        return start, end

    books = {}
    if weight_rule_pass:
        parts = [
            ("train", train_sigs, valid_sigs),
            ("valid", valid_sigs, oos_sigs),
            ("oos", oos_sigs, []),
        ]
        for name, sig_list, nxt in parts:
            if not sig_list:
                continue
            decisions = build_targets(
                sig_list, dates, codes, member, score, amount20, volume, limit_up, limit_down, bad3, age_ok, reg_ok
            )
            d0, d1 = segment_days(sig_list, nxt)
            print(f"回测 {name} {dates[d0]} ~ {dates[d1 - 1]}", flush=True)
            net = run_book(d0, d1, decisions, dates, codes, adj_open, adj_close, volume, ffill_close, bench, True)
            gross = run_book(d0, d1, decisions, dates, codes, adj_open, adj_close, volume, ffill_close, bench, False)
            stats = summarize_excess(net["daily"], net["turns"])
            stats_g = summarize_excess(gross["daily"], gross["turns"])
            books[name] = {"net": stats, "gross": stats_g, "daily": net["daily"], "turns": net["turns"]}
            net["daily"].to_csv(OUT_DIR / f"nav_{name}.csv", index=False)
            net["turns"].to_csv(OUT_DIR / f"turns_{name}.csv", index=False)

    def gate_port(stats: dict, need_excess: float, need_sharpe: float, need_turn: float, need_mdd: float) -> dict:
        if not stats or stats.get("n_days", 0) == 0:
            return {"pass": False, "reason": "no_book"}
        flags = {
            "ann_excess": stats["ann_excess"],
            "ann_excess_pass": bool(np.isfinite(stats["ann_excess"]) and stats["ann_excess"] >= need_excess),
            "excess_sharpe": stats["excess_sharpe"],
            "excess_sharpe_pass": bool(np.isfinite(stats["excess_sharpe"]) and stats["excess_sharpe"] >= need_sharpe),
            "sell_turnover_mean": stats["sell_turnover_mean"],
            "sell_turnover_pass": bool(np.isfinite(stats["sell_turnover_mean"]) and stats["sell_turnover_mean"] <= need_turn),
            "mdd": stats["mdd"],
            "mdd_pass": bool(np.isfinite(stats["mdd"]) and stats["mdd"] <= need_mdd),
        }
        flags["pass"] = bool(
            flags["ann_excess_pass"] and flags["excess_sharpe_pass"] and flags["sell_turnover_pass"] and flags["mdd_pass"]
        )
        return flags

    gate2 = gate_port(books.get("valid", {}).get("net"), 0.05, 0.8, 0.40, 0.12) if weight_rule_pass else {"pass": False}
    oos_stats = books.get("oos", {}).get("net")
    if not weight_rule_pass or not oos_stats:
        gate3 = {"status": "FAIL", "ann_excess": None}
    else:
        e = oos_stats["ann_excess"]
        if np.isfinite(e) and e >= 0.04:
            status = "PASS"
        elif np.isfinite(e) and e >= 0:
            status = "DECAY"
        else:
            status = "FAIL"
        gate3 = {"status": status, "ann_excess": e, "excess_sharpe": oos_stats["excess_sharpe"], "mdd": oos_stats["mdd"]}

    if not gate1["pass"]:
        overall = "FAIL"
        failed_at = "gate1"
    elif not gate2.get("pass"):
        overall = "FAIL"
        failed_at = "gate2"
    else:
        overall = gate3["status"]
        failed_at = None if overall == "PASS" else "gate3"

    # 训练段 IC 序列落盘
    ic_rows = []
    for t in train_sigs:
        ic_rows.append(
            {
                "date": dates[t],
                "segment": "train",
                "ic_a": spearman(zA[t], fwd[t]),
                "ic_b": spearman(zB[t], fwd[t]),
                "ic_score": spearman(score[t], fwd[t]) if weight_rule_pass else None,
                "reg_n": int(reg_n[t]),
            }
        )
    pd.DataFrame(ic_rows).to_csv(OUT_DIR / "ic_train.csv", index=False)

    result = {
        "package": "Zhipu_SMR_CSI800_v1",
        "status": overall,
        "failed_at": failed_at,
        "paper": False,
        "live": False,
        "forward_modified": False,
        "universe": "csi800_pit",
        "benchmark": "csi800_sh000906",
        "factor_mode": mode,
        "weights": {"ic_a": ic_a, "ic_b": ic_b, "w_raw": w_raw, "w_a": w_a, "w_b": w_b},
        "gate1": gate1,
        "gate1_detail": {k: v for k, v in train_ic.items() if k != "ic_score_series"},
        "gate2": gate2,
        "gate3": gate3,
        "books": {k: {"net": v["net"], "gross": v["gross"]} for k, v in books.items()},
        "n_signals": {"train": len(train_sigs), "valid": len(valid_sigs), "oos": len(oos_sigs)},
        "reg_ok_signals": int(sum(reg_ok[t] for t in sigs)),
        "execution_note": "周频开盘换仓，权重随复权价漂移；段末按收盘计入一次卖出成本。未使用每日再平衡近似。",
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(json_ready(result), ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "frozen_weights.json").write_text(
        json.dumps(json_ready(result["weights"]), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_report(result)
    print("STATUS", overall, "failed_at", failed_at, flush=True)


def fmt_pct(x) -> str:
    if x is None or not isinstance(x, (int, float)) or not np.isfinite(x):
        return "不可计算"
    return f"{x * 100:.2f}%"


def fmt_num(x) -> str:
    if x is None or not isinstance(x, (int, float)) or not np.isfinite(x):
        return "不可计算"
    return f"{x:.3f}"


def write_report(result: dict) -> None:
    """把闸门数字写成可读报告。结论只复述冻结阈值的对照结果。"""
    g1, g2, g3 = result["gate1"], result["gate2"], result["gate3"]
    w = result["weights"]
    lines = [
        "# 大单聪明钱反转（中证800，周频）",
        "",
        "规划来源：智谱清言。本次只使用行情和大单净流入字段，不用基本面。",
        "Paper=NO，Live=NO。未改 Forward。",
        "",
        "## 冻结规格",
        "",
        "- 股票池：中证800历史成分。基准：中证800指数。",
        "- 因子 A：`l2_large_net_buy_amount_ratio` 过去 5 个交易日均值，至少 3 日有效。",
        "- 因子 B：过去 5 个交易日复权收盘收益取负。",
        "- 每个信号日对因子做横截面回归，解释变量为对数 20 日均成交额、20 日收益、20 日波动。不缩尾。有效样本少于 300 则跳过该周。",
        "- 残差做成 [-1, 1] 秩。训练段 2017-01-03 至 2021-12-31 的秩 IC 决定权重，四舍五入到 0.05，之后不再改。",
        f"- 冻结权重：w_A={fmt_num(w['w_a'])}，w_B={fmt_num(w['w_b'])}。训练 IC_A={fmt_num(w['ic_a'])}，IC_B={fmt_num(w['ic_b'])}。",
        "- 周频，信号日为当周最后交易日，下一交易日开盘换仓。持仓不超过 100 只，已持有且仍在前 150 名则保留。等权。可成交不足 60 只则不调仓。",
        "- 过滤：上市不足 120 个交易日、连续 3 日无成交、当日成交额处于成分股后 10%。涨停不买，跌停不卖。",
        "- 标签：复权开盘价。库内 open/close 已是连续复权价，直接使用；涨跌停改用未复权价（复权价 / factor）。",
        "- 标签区间是信号日后第 1 个有效交易日到第 6 个有效交易日。间隔超过 15 个交易日则该标签作废。",
        "- 成本：买入 15bp，卖出 20bp。超额为组合日收益减指数日收益，年化按 252，Sharpe 无风险利率为 0。",
        "- 执行口径：周频持有、权重随价格漂移，不是期内每日再平衡。每一段从现金重新开始，段末按收盘计入一次卖出成本。",
        "",
        "## 门 1 训练集因子",
        "",
        f"- 状态：{'PASS' if g1['pass'] else 'FAIL'}",
        f"- 合成因子 rank IC 均值：{fmt_num(g1['rank_ic'])}（阈值 ≥ 0.02，{'过' if g1['rank_ic_pass'] else '未过'}）",
        f"- ICIR：{fmt_num(g1['icir'])}（阈值 ≥ 0.25，{'过' if g1['icir_pass'] else '未过'}）",
        f"- 前 100 减后 100 的标签收益：{fmt_pct(g1['top_bottom_spread'])}（阈值 ≥ 0，{'过' if g1['top_bottom_pass'] else '未过'}）",
        f"- 单因子 IC 较大者：{fmt_num(g1['max_single_ic'])}（阈值 ≥ 0.015，{'过' if g1['single_ic_pass'] else '未过'}）",
        f"- 权重规则（两因子 IC 之和为正）：{'过' if g1['weight_rule_pass'] else '未过'}",
        "",
        "## 门 2 验证集 2022-2023",
        "",
    ]
    if "ann_excess" in g2:
        lines += [
            f"- 状态：{'PASS' if g2['pass'] else 'FAIL'}",
            f"- 年化超额（扣成本）：{fmt_pct(g2['ann_excess'])}（阈值 ≥ 5%，{'过' if g2['ann_excess_pass'] else '未过'}）",
            f"- 超额 Sharpe：{fmt_num(g2['excess_sharpe'])}（阈值 ≥ 0.8，{'过' if g2['excess_sharpe_pass'] else '未过'}）",
            f"- 周卖出换手均值：{fmt_pct(g2['sell_turnover_mean'])}（阈值 ≤ 40%，{'过' if g2['sell_turnover_pass'] else '未过'}）",
            f"- 超额净值最大回撤：{fmt_pct(g2['mdd'])}（阈值 ≤ 12%，{'过' if g2['mdd_pass'] else '未过'}）",
        ]
    else:
        lines.append("- 未形成可评估组合。")
    lines += ["", "## 门 3 样本外 2024-01-02 至 2026-12-15", ""]
    lines.append(f"- 状态：{g3.get('status')}")
    lines.append(f"- 年化超额（扣成本）：{fmt_pct(g3.get('ann_excess'))}")
    if g3.get("excess_sharpe") is not None:
        lines.append(f"- 超额 Sharpe：{fmt_num(g3.get('excess_sharpe'))}")
        lines.append(f"- 超额净值最大回撤：{fmt_pct(g3.get('mdd'))}")
    lines += [
        "",
        "## 对照",
        "",
        "零成本净值只作成本敏感度对照，不参与过门。",
        "",
    ]
    for name, title in (("train", "训练段"), ("valid", "验证段"), ("oos", "样本外")):
        book = result["books"].get(name)
        if not book:
            continue
        lines.append(
            f"- {title}：扣成本年化超额 {fmt_pct(book['net']['ann_excess'])}，"
            f"零成本年化超额 {fmt_pct(book['gross']['ann_excess'])}，"
            f"扣成本超额 Sharpe {fmt_num(book['net']['excess_sharpe'])}，"
            f"最大回撤 {fmt_pct(book['net']['mdd'])}。"
        )
    lines += [
        "",
        "## 结论",
        "",
        f"总状态：**{result['status']}**。",
        "权重和过滤规则没有在验证段或样本外重估。",
        "",
    ]
    (OUT_DIR / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
