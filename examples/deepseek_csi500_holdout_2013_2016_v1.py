# -*- coding: utf-8 -*-
"""DeepSeek 预注册独立验证：中证500 PIT 成分，样本外 2013-01-04—2016-12-30，无 L2 特征，组合层冻结为 v4。

复用 v1 的数据/特征/训练流水线（通过替换成分来源与日期常量），只读取截至 2016-12-30 的数据：
- 特征 7 个：F1–F5、F10、F11（2017 年前无 L2，删 F6–F9；F12 全空删除）；
- 组合：w^b·exp(0.9z)，z 为缩尾后对 ln(总市值) 中性化残差的 ddof=0 标准化；已有持仓 0.03% 死区；
- 现金再投资（DeepSeek Q1 定义）：R=max(0,c_T−2%)×权益，按剩余目标缺口 G_i 比例分配、单只上限 G_i，
  与常规买单合并后按 W3 一次 pro-rata 缩减；
- S4 退出顺延窗口截断至 2016-12-30。
本次为一次性最终判定，FAIL 不调参重跑。Paper=NO，Live=NO。不改 EP Forward。
"""

from __future__ import annotations

import json
import math
import multiprocessing as mp
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deepseek_csi1000_lgbm_n20m20_v1 as v1  # noqa: E402
import deepseek_csi1000_lgbm_n20m20_v2 as v2  # noqa: E402
import deepseek_csi1000_lgbm_n20m20_v3 as v3  # noqa: E402

PKG = "DeepSeek_CSI500_Holdout_2013_2016_v1"
OUT_DIR = Path(__file__).resolve().parent / "factor_lab_output" / PKG
CACHE_DIR = OUT_DIR / "_cache"
FORWARD_BEFORE = Path("/tmp/forward_sha256_before_csi500_holdout.json")

# ---- 冻结参数 ----
LOAD_START = "2006-12-01"  # 仅用于特征回看（20 日窗口），早于训练起点
TRAIN_START = "2007-04-02"  # 训练样本不早于此日
FIRST_SIGNAL = "2012-12-31"
OOS_START, OOS_END = "2013-01-04", "2016-12-30"
BENCH = "SH000905"  # 中证500 价格指数
LAMBDA = 0.9
DEADZONE = 0.0003
CASH_TARGET = 0.02
FEAT_IDX = [0, 1, 2, 3, 4, 9, 10]  # v1.FEATURES 中的 F1–F5、F10、F11
FEATURES = [v1.FEATURES[i] for i in FEAT_IDX]
FEE_BUY = v1.COMM + v1.TRANSFER


def load_csi500_intervals() -> dict[str, list[tuple[str, str]]]:
    """读取中证500 PIT 调入调出区间，只保留 2016-12-30 前开始的区间，并把区间终点截断到该日。"""
    out: dict[str, list[tuple[str, str]]] = {}
    for line in (v1.QLIB_ROOT / "instruments" / "csi500.txt").read_text().splitlines():
        p = line.strip().split("\t")
        if len(p) >= 3 and p[1] <= OOS_END:
            out.setdefault(p[0].upper(), []).append((p[1], min(p[2], OOS_END)))
    return out


def mask_fn(panel: pd.DataFrame, date_pos: dict, code_pos: dict):
    """资格附加条件：自由流通市值（缺失用流通市值）可得，且总市值/流通市值不同时缺失。

    返回 (bool 矩阵, {"ffmcap", "fmcap", "ffmcap_fallback_cells"})；fmcap 供 z 中性化时替代缺失的总市值。
    """
    mask, extra = v2.ffmcap_mask(panel, date_pos, code_pos)
    cols = ["qlib_code", "日期", "流通市值(元)"]
    dates = sorted(date_pos, key=date_pos.get)
    code_set, frames = set(code_pos), []
    for year in range(int(dates[0][:4]), int(dates[-1][:4]) + 1):
        for part in sorted((v1.PANEL_ROOT / "daily" / f"year={year}").glob("*.parquet")):
            df = pd.read_parquet(part, columns=cols)
            frames.append(df[df["qlib_code"].isin(code_set)])
    p = pd.concat(frames, ignore_index=True)
    p["日期"] = pd.to_datetime(p["日期"]).dt.strftime("%Y-%m-%d")
    p = p[p["日期"].isin(date_pos)].drop_duplicates(["qlib_code", "日期"], keep="last")
    fmc = v1.to_matrix(p, "流通市值(元)", date_pos, code_pos)
    mcap = v1.to_matrix(panel, "总市值(元)", date_pos, code_pos)
    cap_ok = (np.isfinite(mcap) & (mcap > 0)) | (np.isfinite(fmc) & (fmc > 0))
    extra["fmcap"] = fmc
    return mask & cap_ok, extra


def neutral_z(s: np.ndarray, lncap: np.ndarray) -> np.ndarray:
    """v4 组合 z：1%/99% 缩尾 → 对 ln(总市值) 截面 OLS 取残差 → ddof=0 标准化（零方差→0）。"""
    lo, hi = np.quantile(s, [0.01, 0.99])
    sc = np.clip(s, lo, hi)
    A = np.column_stack([np.ones_like(sc), lncap])
    beta, *_ = np.linalg.lstsq(A, sc, rcond=None)
    r = sc - A @ beta
    sd = r.std()
    return np.zeros_like(r) if sd <= 1e-12 else (r - r.mean()) / sd


def raw_z(s: np.ndarray) -> np.ndarray:
    """未中性化 z（v3 口径），仅用于 D13 中性化前后市值暴露对照。"""
    lo, hi = np.quantile(s, [0.01, 0.99])
    sc = np.clip(s, lo, hi)
    sd = sc.std()
    return np.zeros_like(sc) if sd <= 1e-12 else (sc - sc.mean()) / sd


def tilt(wb: np.ndarray, z: np.ndarray) -> np.ndarray:
    """目标权重 w = w^b·exp(λz) 归一。"""
    w = wb * np.exp(LAMBDA * z)
    return w / w.sum()


def allocate_reinvest(R: float, caps: dict[int, float]) -> dict[int, float]:
    """按 G_i/ΣG 比例分配 R，单只上限 G_i；有剩余则对未满者按同一比例迭代分配，直到 R 用完或全部满额。"""
    alloc = {c: 0.0 for c in caps}
    rem = R
    active = [c for c, g in caps.items() if g > 1e-9]
    while rem > 1e-6 and active:
        tot = sum(caps[c] for c in active)
        used = 0.0
        for c in active:
            add = min(rem * caps[c] / tot, caps[c] - alloc[c])
            alloc[c] += add
            used += add
        rem -= used
        active = [c for c in active if caps[c] - alloc[c] > 1e-9]
        if used <= 1e-9:
            break
    return alloc


def main() -> None:
    """数据 → 训练 → 信号层 → v4 账本 → 指标 → 落盘。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not FORWARD_BEFORE.exists():
        FORWARD_BEFORE.write_text(json.dumps(v1.snapshot_forward()))

    # 替换 v1 的成分来源与日期常量：build_dataset 在调用时读取这些模块级名字
    v1.load_csi1000_intervals = load_csi500_intervals
    v1.LOAD_START, v1.PANEL_END, v1.CSI1000_START = LOAD_START, OOS_END, TRAIN_START
    ds = v1.build_dataset(extra_mask_fn=mask_fn)
    dates, codes, dpos = ds["dates"], ds["codes"], ds["date_pos"]
    assert dates[-1] == OOS_END and FIRST_SIGNAL in dpos and OOS_START in dpos
    n_d, n_c = len(dates), len(codes)
    ffm, fmc, elig = ds["extra"]["ffmcap"], ds["extra"]["fmcap"], ds["elig"]
    mcap = ds["mcap"]
    # z 中性化用的市值：总市值缺失时用流通市值
    cap_for_z = np.where(np.isfinite(mcap) & (mcap > 0), mcap, fmc)
    cov = ds["coverage"][["date", "pool"] + FEATURES]
    cov.to_csv(OUT_DIR / "feature_coverage_daily.csv", index=False)

    s0, oos1 = dpos[FIRST_SIGNAL], dpos[OOS_END]
    # 信号日：每 20 个交易日，且 T+21 开盘 ≤ 2016-12-30
    sig_idx = list(range(s0, oos1 - 21 + 1, v1.REBAL_STEP))
    sig_set = set(sig_idx)

    # ---------------- 训练（复用 v1.train_one；最后一个模型预测至数据末日） ----------------
    v1.LGB_PARAMS = {**v1.LGB_PARAMS, "subsample_freq": 1}
    v1.G.update(dict(dates=dates, rd=ds["rd"], X=np.ascontiguousarray(ds["X"][:, FEAT_IDX]), lab=ds["lab"],
                     pool_n=ds["pool_n"], sig_idx=sig_idx, c_start=dpos[next(d for d in dates if d >= TRAIN_START)]))
    pred_path, meta_path = CACHE_DIR / "predictions.npy", CACHE_DIR / "train_meta.json"
    if pred_path.exists() and meta_path.exists():
        score = np.load(pred_path)
        train_meta = json.loads(meta_path.read_text())
    else:
        score = np.full(len(ds["rd"]), np.nan)
        train_meta = []
        with mp.get_context("fork").Pool(max(1, (os.cpu_count() or 2) - 2)) as pool:
            for res in pool.imap_unordered(v1.train_one, range(len(sig_idx))):
                score[res["rows"]] = res["pred"]
                train_meta.append({k: (v.tolist() if isinstance(v, np.ndarray) else v)
                                   for k, v in res.items() if k not in ("rows", "pred")})
                print(f"[train] {len(train_meta)}/{len(sig_idx)} tau={dates[res['tau']]} "
                      f"best_iter={res['best_iter']} n_train={res['n_train']}", flush=True)
        train_meta.sort(key=lambda x: x["k"])
        np.save(pred_path, score)
        meta_path.write_text(json.dumps(train_meta, ensure_ascii=False, indent=1))
    score_m = np.full((n_d, n_c), np.nan)
    score_m[ds["rd"], ds["rc"]] = score

    # ---------------- 信号层 ----------------
    ic_rows, ic_excluded_t20_beyond_end = [], 0
    for di in range(s0, oos1 + 1):
        idx = np.where(elig[di] & np.isfinite(score_m[di]))[0]
        if idx.size < v1.MIN_POOL:
            continue
        if di + v1.M_HORIZON > oos1:  # T+20 超出 2016-12-30 的截面不纳入 S1–S3
            ic_excluded_t20_beyond_end += 1
            continue
        s, fr, lm = score_m[di, idx], ds["fwd20"][di, idx], np.log(mcap[di, idx])
        ok = np.isfinite(fr) & np.isfinite(lm)
        if ok.sum() < 30:
            continue
        A = np.column_stack([np.ones(ok.sum()), lm[ok]])
        beta, *_ = np.linalg.lstsq(A, s[ok], rcond=None)
        ic_rows.append({"date": dates[di], "n": int(ok.sum()),
                        "rank_ic_neutral": float(pd.Series(s[ok] - A @ beta).corr(pd.Series(fr[ok]), method="spearman")),
                        "rank_ic_raw": float(pd.Series(s[ok]).corr(pd.Series(fr[ok]), method="spearman"))})
    ic_df = pd.DataFrame(ic_rows)

    # S4 前瞻：T+1 开盘进；T+21 开盘出，不可得顺延至 T+25（截断至数据末日）首个可得开盘，仍不可得用窗口末日最近有效收盘
    adj_open, adj_ff = ds["adj_open"], ds["adj_ff"]
    dec_rows, s4_truncated = [], 0
    for di in sig_idx:
        hi = min(di + 25, oos1)
        ext = adj_ff[hi].copy()
        any_open = np.zeros(n_c, dtype=bool)
        for k in range(hi, di + 20, -1):  # 倒序覆盖，最终保留最早可得开盘
            o = adj_open[k]
            ext = np.where(np.isfinite(o), o, ext)
            any_open |= np.isfinite(o)
        fo = ext / adj_open[di + 1] - 1.0
        idx = np.where(elig[di] & np.isfinite(score_m[di]) & np.isfinite(fo))[0]
        if di + 25 > oos1:  # 顺延窗口被截断且 T+21..窗口末均无可得开盘的笔数
            s4_truncated += int((~any_open[idx]).sum())
        if idx.size < v1.MIN_POOL:
            continue
        grp = pd.qcut(pd.Series(score_m[di, idx]).rank(method="first"), 10, labels=False).to_numpy()
        gm = pd.Series(fo[idx]).groupby(grp).mean()
        dec_rows.append({"date": dates[di], **{f"G{i + 1}": float(gm.get(i, np.nan)) for i in range(10)},
                         "G10_minus_G1": float(gm.get(9, np.nan) - gm.get(0, np.nan))})
    dec_df = pd.DataFrame(dec_rows)

    # ---------------- 账本 ----------------
    open_, close, suspend = ds["open_"], ds["close"], ds["suspend"]
    lu, ld = ds["limit_up"], ds["limit_down"]
    fac_ff = pd.DataFrame(np.where(ds["factor"] > 0, ds["factor"], np.nan)).ffill().to_numpy()
    close_ok = (suspend == 0) & (close > 0)
    last_close = pd.DataFrame(np.where(close_ok, close, np.nan)).ffill().to_numpy()
    cash = v1.INIT_CASH
    shares = np.zeros(n_c)
    forced_sell: set[int] = set()
    forced_first: dict[int, int] = {}
    period: dict | None = None  # 当期待执行指令（仅在信号日次日执行一次）
    trades, nav_rows, per_rows, as_rows, mcap_expo, pos_rows, reinv_rows, d11 = [], [], [], [], [], [], [], []
    buys_ratio = np.zeros(n_d)
    st = {k: 0 for k in ["new_build", "adj_trade", "deadzone_skip", "forced_sell_orders", "forced_sell_t1",
                         "forced_sell_delayed", "forced_sell_cancelled", "rebal_buy_filled", "rebal_sell_filled",
                         "untradable_skip", "lot_zero_skip", "cash_scaled_periods", "no_signal_dates", "ca_skip",
                         "reinvest_trigger_periods", "reinvest_no_gap_periods"]}

    def can_trade(di: int, ci: int, side: str) -> bool:
        """开盘可成交：未停牌、开盘价有效；买入需开盘 < 涨停，卖出需开盘 > 跌停。"""
        if suspend[di, ci] != 0 or not (open_[di, ci] > 0):
            return False
        if side == "B":
            return not (np.isfinite(lu[di, ci]) and open_[di, ci] >= lu[di, ci] - 1e-9)
        return not (np.isfinite(ld[di, ci]) and open_[di, ci] <= ld[di, ci] + 1e-9)

    def mv_vec(di: int, cis) -> np.ndarray:
        """收盘市值向量，停牌用最近有效收盘。"""
        cis = np.asarray(cis, dtype=int)
        px = np.where(close_ok[di, cis], close[di, cis], last_close[di, cis])
        return shares[cis] * np.nan_to_num(px)

    def do_sell(di: int, ci: int, qty: float, tag: str) -> None:
        """开盘卖出 qty 股（含佣金、印花税、过户费、滑点）。"""
        nonlocal cash
        px = open_[di, ci] * (1 - v1.SLIP)
        notional = qty * px
        comm = max(v1.COMM * notional, v1.MIN_COMM)
        stamp = (v1.STAMP_OLD if dates[di] < v1.STAMP_CUTOFF else v1.STAMP_NEW) * notional
        tf = v1.TRANSFER * notional
        cash += notional - comm - stamp - tf
        shares[ci] = max(shares[ci] - qty, 0.0)
        trades.append({"date": dates[di], "code": codes[ci], "side": "SELL", "price": px, "shares": qty,
                       "amount": notional, "commission": comm, "stamp_tax": stamp, "transfer_fee": tf, "tag": tag})

    prev_eq = v1.INIT_CASH
    for di in range(s0, oos1 + 1):
        d = dates[di]
        if di > s0:
            # 除权除息：按后复权因子比例调整股数
            for ci in np.where(shares > 0)[0]:
                f0, f1 = fac_ff[di - 1, ci], fac_ff[di, ci]
                if np.isfinite(f0) and np.isfinite(f1) and f0 > 0:
                    shares[ci] *= f1 / f0
                else:
                    st["ca_skip"] += 1
            # 强制清仓（跌停顺延）
            for ci in sorted(forced_sell):
                if shares[ci] <= 0:
                    forced_sell.discard(ci)
                    continue
                if can_trade(di, ci, "S"):
                    first = forced_first.pop(ci, di)
                    do_sell(di, ci, shares[ci], "forced")
                    forced_sell.discard(ci)
                    st["forced_sell_t1" if first == di else "forced_sell_delayed"] += 1
            if period is not None:
                untrad = 0.0
                # 先卖：常规减仓
                for o in [o for o in period["orders"] if o["side"] == "S"]:
                    ci = o["ci"]
                    if not can_trade(di, ci, "S"):
                        untrad += o["dw"]
                        st["untradable_skip"] += 1
                        continue
                    q = v3.sell_qty(codes[ci], o["amount"], open_[di, ci], shares[ci])
                    if q <= 0:
                        st["lot_zero_skip"] += 1
                        continue
                    do_sell(di, ci, q, "rebal")
                    st["rebal_sell_filled"] += 1
                # 常规买单：可交易者按整手向下取整得到 B0_i（金额口径与 buy_qty 一致，含费率）
                b0: dict[int, float] = {}
                tag_of: dict[int, str] = {}
                for o in [o for o in period["orders"] if o["side"] == "B"]:
                    ci = o["ci"]
                    if not can_trade(di, ci, "B"):
                        untrad += o["dw"]
                        st["untradable_skip"] += 1
                        continue
                    px = open_[di, ci] * (1 + v1.SLIP)
                    q0 = v3.buy_qty(codes[ci], o["amount"], px)
                    b0[ci] = q0 * px * (1 + FEE_BUY)
                    tag_of[ci] = o["tag"]
                # 剩余目标缺口 G_i（不可交易者为 0），R 按 G 比例分配、单只上限 G_i
                caps = {}
                for ci, gap in period["gaps"]:
                    if can_trade(di, ci, "B"):
                        g = max(0.0, gap - b0.get(ci, 0.0))
                        if g > 0:
                            caps[ci] = g
                R = period["R"]
                alloc = allocate_reinvest(R, caps) if R > 0 and caps else {}
                if R > 0 and not caps:
                    st["reinvest_no_gap_periods"] += 1
                total = {ci: b0.get(ci, 0.0) + alloc.get(ci, 0.0) for ci in set(b0) | set(alloc)}
                need = sum(total.values()) * (1 + FEE_BUY)
                kf = min(1.0, cash / need) if need > 0 else 1.0
                if kf < 1.0:
                    st["cash_scaled_periods"] += 1
                # 按常规订单顺序执行，再投资独有的股票排在其后（顺序仅影响现金不足时的末尾取整）
                order_seq = [ci for ci in b0] + sorted(c for c in alloc if c not in b0)
                bought_reinv = 0.0
                for ci in order_seq:
                    amt = total[ci] * kf
                    if amt <= 0:
                        continue
                    px = open_[di, ci] * (1 + v1.SLIP)
                    q = v3.buy_qty(codes[ci], amt * (1 + 1e-10), px)  # 极小放大抵消浮点误差，避免 B0 回算少一手
                    unit = 1 if v2.is_star(codes[ci]) else v1.LOT
                    while q > 0:
                        notional = q * px
                        fee = max(v1.COMM * notional, v1.MIN_COMM) + v1.TRANSFER * notional
                        if notional + fee <= cash + 1e-6:
                            break
                        q -= unit
                        if v2.is_star(codes[ci]) and q < 200:
                            q = 0
                    if q <= 0:
                        st["lot_zero_skip"] += 1
                        continue
                    notional = q * px
                    comm = max(v1.COMM * notional, v1.MIN_COMM)
                    tf = v1.TRANSFER * notional
                    cash -= notional + comm + tf
                    shares[ci] += q
                    buys_ratio[di] += notional / prev_eq
                    st["rebal_buy_filled"] += 1
                    if alloc.get(ci, 0.0) > 0:
                        bought_reinv += alloc[ci] * kf
                    trades.append({"date": d, "code": codes[ci], "side": "BUY", "price": px, "shares": q,
                                   "amount": notional, "commission": comm, "stamp_tax": 0.0, "transfer_fee": tf,
                                   "tag": tag_of.get(ci, "reinvest_only")})
                reinv_rows.append({"date": d, "signal_date": period["date"], "c_T": period["c_T"],
                                   "R_over_eq": R / period["eq"], "sum_G_over_eq": sum(caps.values()) / period["eq"],
                                   "allocated_over_eq": sum(alloc.values()) / period["eq"],
                                   "allocated_after_scale_over_eq": bought_reinv / period["eq"],
                                   "n_gap_stocks": len(caps), "k_cash_scale": kf})
                fs_unt = float(mv_vec(di - 1, sorted(forced_sell)).sum()) / prev_eq if forced_sell else 0.0
                d11.append({"date": d, "untradable_weight": untrad + fs_unt})
                period = None

        held = np.where(shares > 0)[0]
        mvh = mv_vec(di, held)
        eq = cash + float(mvh.sum())
        nav_rows.append({"date": d, "equity": eq, "cash": cash, "n_holdings": int(held.size)})
        # D7 主动份额与 D5 市值暴露（日频）
        pool = np.where(elig[di] & np.isfinite(ffm[di]))[0]
        if pool.size and eq > 0:
            wb_full = np.zeros(n_c)
            wb_full[pool] = ffm[di, pool] / ffm[di, pool].sum()
            wa = np.zeros(n_c)
            wa[held] = mvh / eq
            as_rows.append({"date": d, "active_share": 0.5 * float(np.abs(wa - wb_full).sum()),
                            "cash_weight": cash / eq, "n_eligible": int(pool.size)})
            lm = np.log(mcap[di, held])
            okm = np.isfinite(lm)
            if okm.any():
                ww = mvh[okm] / mvh[okm].sum()
                lp = np.log(mcap[di, pool])
                mcap_expo.append({"date": d, "port_ln_mcap": float((ww * lm[okm]).sum()),
                                  "pool_ln_mcap": float(np.nanmean(lp)),
                                  "bench_ln_mcap": float(np.nansum(wb_full[pool] * lp))})
        prev_eq = eq

        if di in sig_set:
            idx = np.where(elig[di] & np.isfinite(score_m[di]) & np.isfinite(ffm[di]))[0]
            if idx.size < v1.MIN_POOL:
                st["no_signal_dates"] += 1
                continue
            for c in held:
                pos_rows.append({"date": d, "code": codes[c], "shares": shares[c],
                                 "weight": float(mv_vec(di, [c])[0] / eq)})
            wb = ffm[di, idx] / ffm[di, idx].sum()
            lncap = np.log(cap_for_z[di, idx])
            w = tilt(wb, neutral_z(score_m[di, idx], lncap))
            w_raw = tilt(wb, raw_z(score_m[di, idx]))
            wmap = dict(zip(idx.tolist(), w.tolist()))
            cancelled = set()
            for ci in list(forced_sell):
                if ci in wmap:
                    forced_sell.discard(ci)
                    forced_first.pop(ci, None)
                    cancelled.add(ci)
                    st["forced_sell_cancelled"] += 1
            for ci in held:
                if ci not in wmap and ci not in forced_sell:
                    forced_sell.add(ci)
                    forced_first[ci] = di + 1
                    st["forced_sell_orders"] += 1
            orders, gaps = [], []
            n_dz = n_new = n_adj = 0
            for ci, wt in wmap.items():
                wc = float(mv_vec(di, [ci])[0] / eq) if shares[ci] > 0 else 0.0
                if wt > wc:
                    gaps.append((ci, (wt - wc) * eq))  # 目标缺口（金额），用于再投资剩余缺口 G_i
                if wc == 0.0 or ci in cancelled:
                    if wt - wc > 0:
                        orders.append({"ci": ci, "side": "B", "amount": (wt - wc) * eq, "dw": wt - wc, "tag": "new"})
                        n_new += 1
                    continue
                if abs(wt - wc) < DEADZONE:
                    n_dz += 1
                    continue
                n_adj += 1
                side = "B" if wt > wc else "S"
                orders.append({"ci": ci, "side": side, "amount": abs(wt - wc) * eq, "dw": abs(wt - wc), "tag": "adj"})
            c_T = cash / eq
            R = max(0.0, c_T - CASH_TARGET) * eq
            if R > 0:
                st["reinvest_trigger_periods"] += 1
            st["new_build"] += n_new
            st["adj_trade"] += n_adj
            st["deadzone_skip"] += n_dz
            period = {"orders": orders, "gaps": gaps, "R": R, "c_T": c_T, "eq": eq, "date": d}
            lp = np.log(mcap[di, idx])
            okl = np.isfinite(lp)
            per_rows.append({"date": d, "eligible": int(idx.size), "held": int(held.size), "new_build": n_new,
                             "adj_trade": n_adj, "deadzone_skip": n_dz,
                             "deadzone_skip_ratio": n_dz / max(n_dz + n_adj, 1),
                             "forced_sell_pending": len(forced_sell), "c_T": c_T, "R_over_eq": R / eq,
                             "target_active_share": 0.5 * float(np.abs(w - wb).sum()),
                             "target_active_share_raw_z": 0.5 * float(np.abs(w_raw - wb).sum()),
                             # D13：目标组合相对基准的 ln 总市值暴露，中性化 z vs 未中性化 z
                             "D13_target_mcap_expo_vs_bench_neutral_z": float(np.sum((w - wb)[okl] * lp[okl])),
                             "D13_target_mcap_expo_vs_bench_raw_z": float(np.sum((w_raw - wb)[okl] * lp[okl]))})

    nav_df = pd.DataFrame(nav_rows).set_index("date")
    nav_df["nav"] = nav_df["equity"] / v1.INIT_CASH
    bidx = v1.load_bin_matrix("close", [BENCH], v1.load_full_calendar(), dates)[:, 0]
    bser = pd.Series(bidx, index=dates).loc[nav_df.index]
    nav_df["benchmark_nav"] = bser / bser.iloc[0]
    nav_df["buy_ratio"] = pd.Series(buys_ratio, index=dates).loc[nav_df.index]
    rn = nav_df["nav"].pct_change().fillna(0) - nav_df["benchmark_nav"].pct_change().fillna(0)
    nav_df["neutral_nav"] = (1 + rn).cumprod()

    # 区间指标：首行为 2012-12-31（建仓前基准日），绝对口径 + 市场中性近似 P4/P5
    i0 = max(nav_df.index.get_indexer([OOS_START])[0] - 1, 0)
    sub = nav_df.iloc[i0:]
    p_full = v1.portfolio_metrics(sub["nav"] / sub["nav"].iloc[0],
                                  sub["benchmark_nav"] / sub["benchmark_nav"].iloc[0], sub["buy_ratio"].iloc[1:])
    nn = sub["neutral_nav"] / sub["neutral_nav"].iloc[0]
    rr = nn.pct_change().iloc[1:].to_numpy()
    nvol = float(np.std(rr, ddof=1) * math.sqrt(252))
    nret = v1.ann(float(nn.iloc[-1]), len(nn) - 1)
    p_full.update({"abs_sharpe": p_full.pop("P4_sharpe"), "abs_max_drawdown": p_full.pop("P5_max_drawdown"),
                   "neutral_annual_return": nret, "neutral_annual_vol": nvol,
                   "P4_neutral_sharpe": nret / nvol if nvol > 0 else float("nan"),
                   "P5_neutral_max_drawdown": v1.max_dd(nn.to_numpy()), "neutral_nav_end": float(nn.iloc[-1])})
    s_full = v1.signal_metrics(ic_df, dec_df)
    gate_vals = {
        "S1_rank_ic_neutral_mean_ge_0.025": (s_full["S1_rank_ic_neutral_mean"], lambda x: x >= 0.025),
        "S2_icir_ge_0.30": (s_full["S2_icir_x_sqrt12"], lambda x: x >= 0.30),
        "S3_ic_pos_ratio_ge_0.55": (s_full["S3_ic_positive_ratio"], lambda x: x >= 0.55),
        "S4_ls_mean_ge_0.01": (s_full["S4_ls_mean_per_period"], lambda x: x >= 0.01),
        "S5_ls_sharpe_sqrt12_6_ge_0.8": (s_full["S5_ls_sharpe_sqrt12_6"], lambda x: x >= 0.8),
        "P1_annual_excess_ge_0.05": (p_full["P1_annual_excess"], lambda x: x >= 0.05),
        "P2_ir_ge_0.50": (p_full["P2_info_ratio"], lambda x: x >= 0.50),
        "P3_te_le_0.0775": (p_full["P3_tracking_error"], lambda x: x <= 0.0775),
        "P4_neutral_sharpe_ge_0.70": (p_full["P4_neutral_sharpe"], lambda x: x >= 0.70),
        "P5_neutral_mdd_le_0.35": (p_full["P5_neutral_max_drawdown"], lambda x: x <= 0.35),
        "P6_monthly_winrate_ge_0.55": (p_full["P6_monthly_excess_winrate"], lambda x: x >= 0.55),
        "P7_turnover_le_2.50": (p_full["P7_annual_one_side_turnover"], lambda x: x <= 2.50),
    }
    # 不可计算（NaN）的门槛一律判 FAIL
    gates = {k: bool(np.isfinite(v) and f(v)) for k, (v, f) in gate_vals.items()}
    verdict = "PASS" if all(gates.values()) else "FAIL"

    as_df, d11_df, per_df = pd.DataFrame(as_rows), pd.DataFrame(d11), pd.DataFrame(per_rows)
    me_df, reinv_df = pd.DataFrame(mcap_expo), pd.DataFrame(reinv_rows)
    me_df["D5_vs_pool_mean"] = me_df["port_ln_mcap"] - me_df["pool_ln_mcap"]
    me_df["D5_vs_bench_weighted"] = me_df["port_ln_mcap"] - me_df["bench_ln_mcap"]
    yr = []
    for y, g in nav_df.iloc[1:].groupby(nav_df.index[1:].str[:4]):
        base = nav_df.iloc[nav_df.index.get_indexer([g.index[0]])[0] - 1]
        pr = float(g["nav"].iloc[-1] / base["nav"] - 1)
        br = float(g["benchmark_nav"].iloc[-1] / base["benchmark_nav"] - 1)
        nr = float(g["neutral_nav"].iloc[-1] / base["neutral_nav"] - 1)
        a = as_df[as_df["date"].str[:4] == y]
        u = d11_df[d11_df["date"].str[:4] == y] if len(d11_df) else d11_df
        m = me_df[me_df["date"].str[:4] == y]
        pp = per_df[per_df["date"].str[:4] == y]
        rv = reinv_df[reinv_df["signal_date"].str[:4] == y] if len(reinv_df) else reinv_df
        yr.append({"year": y, "port_return": pr, "bench_return": br, "excess_diff": pr - br, "neutral_return": nr,
                   "D5_vs_pool_mean": float(m["D5_vs_pool_mean"].mean()),
                   "D5_vs_bench_weighted": float(m["D5_vs_bench_weighted"].mean()),
                   "D7_active_share_mean": float(a["active_share"].mean()),
                   "D10_cash_weight_mean": float(a["cash_weight"].mean()),
                   "D11_untradable_weight_mean": float(u["untradable_weight"].mean()) if len(u) else float("nan"),
                   "D12_reinvest_trigger_periods": int((pp["R_over_eq"] > 0).sum()),
                   "D12_reinvest_allocated_mean": float(rv["allocated_over_eq"].mean()) if len(rv) else float("nan"),
                   "D13_target_expo_neutral_z": float(pp["D13_target_mcap_expo_vs_bench_neutral_z"].mean()),
                   "D13_target_expo_raw_z": float(pp["D13_target_mcap_expo_vs_bench_raw_z"].mean()),
                   "D14_target_active_share_mean": float(pp["target_active_share"].mean())})
    yr_df = pd.DataFrame(yr)
    gain = np.sum([np.array(m["gain"]) for m in train_meta], axis=0)
    fi = pd.DataFrame({"feature": FEATURES, "gain_sum": gain, "gain_share": gain / gain.sum()}).sort_values(
        "gain_sum", ascending=False)

    nav_df.reset_index().to_csv(OUT_DIR / "nav_daily.csv", index=False)
    pd.DataFrame(trades).to_csv(OUT_DIR / "trades.csv", index=False)
    pd.DataFrame(pos_rows).to_csv(OUT_DIR / "positions_on_signal_dates.csv", index=False)
    per_df.to_csv(OUT_DIR / "rebalance_periods.csv", index=False)
    as_df.to_csv(OUT_DIR / "active_share_cash_daily.csv", index=False)
    d11_df.to_csv(OUT_DIR / "untradable_weight_by_period.csv", index=False)
    reinv_df.to_csv(OUT_DIR / "reinvest_by_period.csv", index=False)
    ic_df.to_csv(OUT_DIR / "ic_daily.csv", index=False)
    dec_df.to_csv(OUT_DIR / "decile_returns_by_period.csv", index=False)
    yr_df.to_csv(OUT_DIR / "yearly.csv", index=False)
    fi.to_csv(OUT_DIR / "feature_importance_gain.csv", index=False)
    me_df.to_csv(OUT_DIR / "mcap_exposure_daily.csv", index=False)
    pd.DataFrame([{k: v for k, v in m.items() if k != "gain"} for m in train_meta]).to_csv(
        OUT_DIR / "train_log.csv", index=False)

    fwd_after = v1.snapshot_forward()
    fwd_before = json.loads(FORWARD_BEFORE.read_text())
    fwd_ok = fwd_before["root_sha256"] == fwd_after["root_sha256"]
    (OUT_DIR / "forward_check.json").write_text(json.dumps(
        {"before": fwd_before["root_sha256"], "after": fwd_after["root_sha256"], "unchanged": fwd_ok}, indent=2))
    gate = {
        "package": PKG, "paper": "NO", "live": "NO", "forward_unchanged": fwd_ok, "verdict": verdict,
        "tradable": verdict == "PASS", "gates": gates, "signal_full": s_full, "portfolio_full": p_full,
        "data_end": dates[-1], "first_signal": FIRST_SIGNAL, "last_signal": dates[sig_idx[-1]],
        "n_signal_dates": len(sig_idx), "n_models": len(train_meta),
        "best_iter_median": float(np.median([m["best_iter"] for m in train_meta])),
        "first_train_window": {k: train_meta[0][k] for k in ["train_first", "train_last", "val_first", "val_last"]},
        "S1_S3_cross_sections_excluded_t20_beyond_end": ic_excluded_t20_beyond_end,
        "S1_S3_cross_sections_truncated": 0,
        "S4_exit_truncated_count": s4_truncated,
        "D2_L2_sub": "NA（无 L2）",
        "D3_feature_gain_share": dict(zip(fi["feature"], fi["gain_share"].astype(float))),
        "D4_industry_exposure": "NA（无 PIT 行业字段，不可计算）",
        "D5_mcap_expo_vs_pool_mean": float(me_df["D5_vs_pool_mean"].mean()),
        "D5_mcap_expo_vs_bench_weighted": float(me_df["D5_vs_bench_weighted"].mean()),
        "D6_execution": st,
        "D7_active_share_daily_mean": float(as_df["active_share"].iloc[1:].mean()),
        "D8_deadzone_skip_ratio_mean": float(per_df["deadzone_skip_ratio"].iloc[1:].mean()),
        "D8_deadzone_skip_total_existing": st["deadzone_skip"], "D8_adj_trade_total_existing": st["adj_trade"],
        "D8_new_build_total_not_subject": st["new_build"],
        "D9_eligible_mean": float(per_df["eligible"].mean()),
        "D9_avg_holdings": float(nav_df["n_holdings"].iloc[1:].mean()),
        "D10_cash_weight_daily_mean": float(as_df["cash_weight"].iloc[1:].mean()),
        "D11_untradable_weight_period_mean": float(d11_df["untradable_weight"].mean()) if len(d11_df) else float("nan"),
        "D12_reinvest_trigger_periods": st["reinvest_trigger_periods"],
        "D12_reinvest_R_mean_when_triggered": float(reinv_df.loc[reinv_df["R_over_eq"] > 0, "R_over_eq"].mean())
        if (reinv_df["R_over_eq"] > 0).any() else 0.0,
        "D12_reinvest_allocated_mean_when_triggered": float(
            reinv_df.loc[reinv_df["R_over_eq"] > 0, "allocated_over_eq"].mean()) if (reinv_df["R_over_eq"] > 0).any() else 0.0,
        "D13_target_expo_vs_bench_neutral_z_mean": float(per_df["D13_target_mcap_expo_vs_bench_neutral_z"].mean()),
        "D13_target_expo_vs_bench_raw_z_mean": float(per_df["D13_target_mcap_expo_vs_bench_raw_z"].mean()),
        "D14_target_active_share_mean": float(per_df["target_active_share"].mean()),
        "D14_actual_active_share_D7_mean": float(as_df["active_share"].iloc[1:].mean()),
        "cash_scaled_periods": st["cash_scaled_periods"],
        "benchmark": "中证500 价格指数（不含股息，超额可能包含股息遗漏）；w^b 为自由流通市值近似权重，非官方调整市值权重",
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2, default=float))
    print(json.dumps({k: gate[k] for k in ["verdict", "gates", "signal_full", "portfolio_full"]},
                     ensure_ascii=False, indent=2, default=float))


if __name__ == "__main__":
    sys.exit(main())
