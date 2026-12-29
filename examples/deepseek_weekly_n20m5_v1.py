# -*- coding: utf-8 -*-
"""DeepSeek 冻结规格：周度（n=20, m=5）LightGBM 指数增强，开发集与最终验证集共用一份实现。

用法：
  python deepseek_weekly_n20m5_v1.py --mode dev --round 0 [--lam 0.5 --deadzone 0.0008 --budget 0.04 --train-window 750]
  python deepseek_weekly_n20m5_v1.py --mode final [同上参数，取最后一轮开发规格]
- dev：PIT 中证500，2017-01-03—2026-11-12，基准 中证500 价格指数；
- final：PIT 沪深300，2010-01-04—2016-12-30，基准 沪深300 价格指数（只跑一次）。
只有 λ、死区、买入预算、训练窗口四个变量可由开发轮次修改，其余全部冻结。
Paper=NO，Live=NO。不改 EP Forward。
"""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import os
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deepseek_csi1000_lgbm_n20m20_v1 as v1  # noqa: E402
import deepseek_csi1000_lgbm_n20m20_v2 as v2  # noqa: E402
import deepseek_csi1000_lgbm_n20m20_v3 as v3  # noqa: E402
import deepseek_csi500_holdout_2013_2016_v1 as hold  # noqa: E402

PKG = "DeepSeek_Weekly_N20M5_v1"
PKG_DIR = Path(__file__).resolve().parent / "factor_lab_output" / PKG

# 两段数据配置：成分文件、读取起点、训练样本起点、首个信号日、样本外起止、基准
MODES = {
    # 训练样本统一不早于 2007-04-02（财务 PIT 起点），保证长训练窗口可用全部历史
    "dev": dict(pool="csi500", load_start="2006-12-01", train_start="2007-04-02", first_signal="2016-12-30",
                oos_start="2017-01-03", oos_end="2026-11-12", bench="SH000905", bench_name="中证500 价格指数"),
    "final": dict(pool="csi300", load_start="2006-12-01", train_start="2007-04-02", first_signal="2009-12-31",
                  oos_start="2010-01-04", oos_end="2016-12-30", bench="SH000300", bench_name="沪深300 价格指数"),
}
N_LOOK, M_H, REBAL, RETRAIN = 20, 5, 5, 20
EXIT_OFF = 6  # 标签/前瞻：T+1 开盘 → T+6 开盘
MIN_TRAIN_DAYS = 500
VAL_FRAC, GAP = 0.10, 5
CASH_TARGET = 0.02
FEATURES = ["F1_REV20", "F2_TURN20", "F3_REVTURN5", "F4_VOL20", "F5_AMIHUD20", "F10_ROE", "F11_OCF_NP",
            "F13_REV5", "F14_TURN5"]
LGB_PARAMS = dict(n_estimators=1500, learning_rate=0.03, num_leaves=31, max_depth=6, min_child_samples=200,
                  subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_alpha=0.1, reg_lambda=1.0,
                  random_state=20250101, n_jobs=1, verbose=-1)
EARLY_STOP = 100
FEE_BUY = v1.COMM + v1.TRANSFER
G: dict = {}  # 多进程训练共享数组（fork 写时复制）


def load_intervals(pool: str, end: str) -> dict[str, list[tuple[str, str]]]:
    """读取 PIT 成分区间，只保留 end 前开始的区间并把终点截断到 end。"""
    out: dict[str, list[tuple[str, str]]] = {}
    for line in (v1.QLIB_ROOT / "instruments" / f"{pool}.txt").read_text().splitlines():
        p = line.strip().split("\t")
        if len(p) >= 3 and p[1] <= end:
            out.setdefault(p[0].upper(), []).append((p[1], min(p[2], end)))
    return out


def shift(m: np.ndarray, k: int) -> np.ndarray:
    """矩阵向下平移 k 行（取 T−k 的值），前 k 行置 NaN。"""
    return np.vstack([np.full((k, m.shape[1]), np.nan), m[:-k]])


def build_dataset(cfg: dict) -> dict:
    """读数据、算资格池、9 个特征、T+1→T+6 开盘前瞻与标签，返回矩阵与长表样本。"""
    full_cal = v1.load_full_calendar()
    dates = [d for d in full_cal if cfg["load_start"] <= d <= cfg["oos_end"]]
    date_pos = {d: i for i, d in enumerate(dates)}
    intervals = load_intervals(cfg["pool"], cfg["oos_end"])
    codes = sorted(intervals)
    code_pos = {c: i for i, c in enumerate(codes)}
    n_d, n_c = len(dates), len(codes)
    print(f"[data] dates={n_d} codes={n_c}", flush=True)

    panel = v1.load_panel(dates, codes)
    tm = lambda col, fill=np.nan: v1.to_matrix(panel, col, date_pos, code_pos, fill)  # noqa: E731
    open_, close, amount, turnover = tm("开盘价"), tm("收盘价"), tm("成交额(元)"), tm("换手率(%)")
    suspend = tm("停牌标记", 1.0)
    suspend = np.where(np.isfinite(suspend), suspend, 1.0)
    factor, mcap, lu, ld = tm("复权因子(后)"), tm("总市值(元)"), tm("涨停价"), tm("跌停价")
    ipo = pd.to_datetime(panel.dropna(subset=["首发上市日"]).groupby("qlib_code")["首发上市日"].first(),
                         errors="coerce").dt.strftime("%Y-%m-%d")

    member = np.zeros((n_d, n_c), dtype=bool)
    d_arr = np.array(dates)
    for code, spans in intervals.items():
        for s, e in spans:
            member[(d_arr >= s) & (d_arr <= e), code_pos[code]] = True
    full_arr = np.array(full_cal)
    ipo_gi = np.full(n_c, np.nan)
    for c, d in ipo.items():
        if isinstance(d, str) and c in code_pos:
            ipo_gi[code_pos[c]] = np.searchsorted(full_arr, d)
    listed_days = np.searchsorted(full_arr, d_arr)[:, None] - ipo_gi[None, :]
    st, _ = v1.build_st_matrix(codes, dates)

    valid = (suspend == 0) & (close > 0) & (factor > 0)
    adj = np.where(valid, close * factor, np.nan)
    adj_ff = pd.DataFrame(adj).ffill().to_numpy()
    adj_open = np.where(valid & (open_ > 0), open_ * factor, np.nan)
    amt_v = np.where(valid & np.isfinite(amount), amount, np.nan)
    liq = v1.rolling_mean(amt_v, N_LOOK, v1.MIN_VALID)
    mask, extra = hold.mask_fn(panel, date_pos, code_pos)
    elig = (member & (listed_days >= v1.LISTING_MIN) & (~st) & valid & np.isfinite(liq)
            & (liq >= v1.AMOUNT_MIN) & mask)

    # ---- 9 个特征（T 日收盘可得）----
    prev_ff = shift(adj_ff, 1)
    ret = np.where(valid, adj / prev_ff - 1.0, np.nan)
    turn_v = np.where(valid, turnover, np.nan)
    rev5 = -(adj / shift(adj_ff, 5) - 1.0)
    f1 = -(adj / shift(adj_ff, 20) - 1.0)
    f2 = v1.rolling_mean(turn_v, N_LOOK, v1.MIN_VALID)
    f3 = rev5 * turn_v
    f4 = pd.DataFrame(ret).rolling(N_LOOK, min_periods=v1.MIN_VALID).std(ddof=1).to_numpy() * math.sqrt(252.0)
    ill = np.where(valid & (amount > 0), np.abs(ret) / np.where(amount > 0, amount, 1.0), np.nan)
    f5 = np.log1p(v1.rolling_mean(ill, N_LOOK, v1.MIN_VALID) * 1e9)
    fund = {f: v1.load_bin_matrix(f, codes, full_cal, dates) for f in ["roe", "ocf_to_net_profit"]}
    f14 = v1.rolling_mean(turn_v, 5, 3)
    feats = [f1, f2, f3, f4, f5, fund["roe"], fund["ocf_to_net_profit"], rev5, f14]
    print("[data] features computed", flush=True)

    # 前瞻：fwd[t] = adj_open[t+6] / adj_open[t+1] − 1（任一开盘缺失即 NaN）
    fwd = np.full((n_d, n_c), np.nan)
    fwd[: n_d - EXIT_OFF] = adj_open[EXIT_OFF:] / adj_open[1: n_d - EXIT_OFF + 1] - 1.0

    c_start = date_pos[next(d for d in dates if d >= cfg["train_start"])]
    rows_d, rows_c, X_list, cov_rows = [], [], [], []
    pool_n = np.zeros(n_d, dtype=int)
    for di in range(c_start, n_d):
        idx = np.where(elig[di])[0]
        pool_n[di] = idx.size
        if idx.size == 0:
            continue
        raw = np.column_stack([f[di, idx] for f in feats])
        cov_rows.append({"date": dates[di], "pool": int(idx.size),
                         **{FEATURES[j]: float(np.isfinite(raw[:, j]).mean()) for j in range(len(FEATURES))}})
        X_list.append(v1.cs_process(raw).astype(np.float32))
        rows_d.append(np.full(idx.size, di, dtype=np.int32))
        rows_c.append(idx.astype(np.int32))
    rd, rc = np.concatenate(rows_d), np.concatenate(rows_c)
    X = np.vstack(X_list)
    # 标签：同日合格池内有效前瞻收益的百分位排名（缺失保持 NaN，训练时剔除）
    lab = pd.Series(fwd[rd, rc]).groupby(rd).rank(pct=True).to_numpy()
    print(f"[data] samples={len(rd)}", flush=True)
    return dict(dates=dates, codes=codes, date_pos=date_pos, open_=open_, close=close, suspend=suspend,
                factor=factor, mcap=mcap, fmcap=extra["fmcap"], ffm=extra["ffmcap"], limit_up=lu, limit_down=ld,
                elig=elig, pool_n=pool_n, fwd=fwd, rd=rd, rc=rc, X=X, lab=lab, c_start=c_start,
                coverage=pd.DataFrame(cov_rows))


def train_one(k: int) -> dict:
    """第 k 个重训日训练，预测 [重训日, 下一重训日) 全部交易日；窗口不足 500 交易日则不预测。"""
    import lightgbm as lgb

    tr_idx, tw = G["train_idx"], G["train_window"]
    tau = tr_idx[k]
    nxt = tr_idx[k + 1] if k + 1 < len(tr_idx) else len(G["dates"])
    rd, X, lab, pool_n = G["rd"], G["X"], G["lab"], G["pool_n"]
    lo = max(tau - (tw - 1), G["c_start"])
    hi = tau - EXIT_OFF  # 样本日 Ts 需满足 Ts+6 ≤ T
    base = {"k": k, "tau": tau, "rows": np.array([], dtype=int), "pred": np.array([]),
            "gain": np.zeros(len(FEATURES)), "window_days": int(tau - lo + 1)}
    if tau - lo + 1 < MIN_TRAIN_DAYS:
        return {**base, "skipped": True}
    cand = [d for d in range(lo, hi + 1) if pool_n[d] >= v1.MIN_POOL]
    n_val = max(1, int(math.ceil(VAL_FRAC * len(cand))))
    val_dates = cand[-n_val:]
    train_dates = [d for d in cand if d < val_dates[0] - GAP]
    tr_m = np.isin(rd, train_dates) & np.isfinite(lab)
    va_m = np.isin(rd, val_dates) & np.isfinite(lab)
    model = lgb.LGBMRegressor(**LGB_PARAMS)
    model.fit(X[tr_m], lab[tr_m], eval_set=[(X[va_m], lab[va_m])],
              callbacks=[lgb.early_stopping(EARLY_STOP, verbose=False)])
    pm = (rd >= tau) & (rd < nxt)
    return {**base, "skipped": False, "rows": np.where(pm)[0],
            "pred": model.predict(X[pm], num_iteration=model.best_iteration_),
            "gain": model.booster_.feature_importance(importance_type="gain"),
            "best_iter": int(model.best_iteration_ or 0), "n_train": int(tr_m.sum()), "n_val": int(va_m.sum()),
            "train_first": G["dates"][train_dates[0]], "train_last": G["dates"][train_dates[-1]],
            "val_first": G["dates"][val_dates[0]], "val_last": G["dates"][val_dates[-1]]}


def main() -> None:
    """解析参数 → 数据 → 训练 → 信号层 → 账本 → 指标 → 落盘。"""
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["dev", "final"], required=True)
    ap.add_argument("--round", type=int, default=0)
    ap.add_argument("--lam", type=float, default=0.5)
    ap.add_argument("--deadzone", type=float, default=0.0008)
    ap.add_argument("--budget", type=float, default=0.04)
    ap.add_argument("--train-window", type=int, default=750)
    args = ap.parse_args()
    cfg = MODES[args.mode]
    tag = f"dev_r{args.round}" if args.mode == "dev" else "final"
    out = PKG_DIR / tag
    if args.mode == "final" and (out / "gate.json").exists():
        raise SystemExit("最终验证只允许运行一次，已存在结果")
    out.mkdir(parents=True, exist_ok=True)
    fwd_before_path = Path(f"/tmp/forward_sha256_before_weekly_{tag}.json")
    if not fwd_before_path.exists():
        fwd_before_path.write_text(json.dumps(v1.snapshot_forward()))
    params = {"lambda": args.lam, "deadzone": args.deadzone, "budget": args.budget, "train_window": args.train_window}
    started = datetime.now().isoformat(timespec="seconds")

    ds = build_dataset(cfg)
    dates, codes, dpos = ds["dates"], ds["codes"], ds["date_pos"]
    n_d, n_c = len(dates), len(codes)
    elig, ffm, mcap, fwd = ds["elig"], ds["ffm"], ds["mcap"], ds["fwd"]
    cap_for_z = np.where(np.isfinite(mcap) & (mcap > 0), mcap, ds["fmcap"])
    ds["coverage"].to_csv(out / "feature_coverage_daily.csv", index=False)
    s0, oos1 = dpos[cfg["first_signal"]], dpos[cfg["oos_end"]]
    assert dates[-1] == cfg["oos_end"]
    sig_idx = list(range(s0, oos1 - EXIT_OFF + 1, REBAL))  # 最后一个信号日满足 T+6 ≤ 截止日
    sig_set = set(sig_idx)
    train_idx = list(range(s0, sig_idx[-1] + 1, RETRAIN))

    # ---------------- 训练（并行，每模型 n_jobs=1） ----------------
    G.update(dict(dates=dates, rd=ds["rd"], X=ds["X"], lab=ds["lab"], pool_n=ds["pool_n"], train_idx=train_idx,
                  train_window=args.train_window, c_start=ds["c_start"]))
    score = np.full(len(ds["rd"]), np.nan)
    train_meta = []
    with mp.get_context("fork").Pool(max(1, (os.cpu_count() or 2) - 2)) as pool:
        for res in pool.imap_unordered(train_one, range(len(train_idx))):
            if res["rows"].size:
                score[res["rows"]] = res["pred"]
            train_meta.append({k: (v.tolist() if isinstance(v, np.ndarray) else v)
                               for k, v in res.items() if k not in ("rows", "pred")})
            if len(train_meta) % 10 == 0 or len(train_meta) == len(train_idx):
                print(f"[train] {len(train_meta)}/{len(train_idx)}", flush=True)
    train_meta.sort(key=lambda x: x["k"])
    score_m = np.full((n_d, n_c), np.nan)
    score_m[ds["rd"], ds["rc"]] = score

    # ---------------- 信号层 ----------------
    ic_rows = []
    for di in range(s0, oos1 - EXIT_OFF + 1):
        idx = np.where(elig[di] & np.isfinite(score_m[di]))[0]
        if idx.size < v1.MIN_POOL:
            continue
        s, fr, lm = score_m[di, idx], fwd[di, idx], np.log(cap_for_z[di, idx])
        ok = np.isfinite(fr) & np.isfinite(lm)
        if ok.sum() < 30:
            continue
        A = np.column_stack([np.ones(ok.sum()), lm[ok]])
        beta, *_ = np.linalg.lstsq(A, s[ok], rcond=None)
        ic_rows.append({"date": dates[di], "n": int(ok.sum()),
                        "rank_ic_neutral": float(pd.Series(s[ok] - A @ beta).corr(pd.Series(fr[ok]), method="spearman")),
                        "rank_ic_raw": float(pd.Series(s[ok]).corr(pd.Series(fr[ok]), method="spearman"))})
    ic_df = pd.DataFrame(ic_rows)
    dec_rows = []
    for di in sig_idx:
        idx = np.where(elig[di] & np.isfinite(score_m[di]) & np.isfinite(fwd[di]))[0]
        if idx.size < v1.MIN_POOL:
            continue
        grp = pd.qcut(pd.Series(score_m[di, idx]).rank(method="first"), 10, labels=False).to_numpy()
        gm = pd.Series(fwd[di, idx]).groupby(grp).mean()
        dec_rows.append({"date": dates[di], **{f"G{i + 1}": float(gm.get(i, np.nan)) for i in range(10)},
                         "G10_minus_G1": float(gm.get(9, np.nan) - gm.get(0, np.nan))})
    dec_df = pd.DataFrame(dec_rows)
    v_ic = ic_df["rank_ic_neutral"].dropna().to_numpy()
    ls = dec_df["G10_minus_G1"].dropna().to_numpy()
    ann_f = math.sqrt(252.0 / M_H)
    s_full = {"S1_rank_ic_neutral_mean": float(v_ic.mean()),
              "S2_icir_x_sqrt_252_5": float(v_ic.mean() / v_ic.std(ddof=1) * ann_f),
              "S3_ic_positive_ratio": float(np.mean(v_ic > 0)),
              "S4_ls_mean_per_period": float(ls.mean()),
              "S5_ls_sharpe_sqrt_252_5": float(ls.mean() / ls.std(ddof=1) * ann_f),
              "S5_ls_sharpe_sqrt52_ref": float(ls.mean() / ls.std(ddof=1) * math.sqrt(52)),
              "ic_days": int(v_ic.size), "ls_periods": int(ls.size),
              "rank_ic_raw_mean": float(ic_df["rank_ic_raw"].mean())}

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
    period: dict | None = None
    trades, nav_rows, per_rows, as_rows, mcap_expo, reinv_rows, d11, period_buy = [], [], [], [], [], [], [], []
    buys_ratio = np.zeros(n_d)
    st = {k: 0 for k in ["new_build", "adj_trade", "deadzone_skip", "forced_sell_orders", "forced_sell_t1",
                         "forced_sell_delayed", "forced_sell_cancelled", "rebal_buy_filled", "rebal_sell_filled",
                         "untradable_skip", "lot_zero_skip", "budget_scaled_periods", "cash_scaled_periods",
                         "no_signal_dates", "ca_skip", "reinvest_trigger_periods", "reinvest_no_gap_periods"]}
    first_period_done = False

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

    def do_sell(di: int, ci: int, qty: float, tag_: str) -> None:
        """开盘卖出 qty 股（佣金、印花税、过户费、滑点）。"""
        nonlocal cash
        px = open_[di, ci] * (1 - v1.SLIP)
        notional = qty * px
        comm = max(v1.COMM * notional, v1.MIN_COMM)
        stamp = (v1.STAMP_OLD if dates[di] < v1.STAMP_CUTOFF else v1.STAMP_NEW) * notional
        tf = v1.TRANSFER * notional
        cash += notional - comm - stamp - tf
        shares[ci] = max(shares[ci] - qty, 0.0)
        trades.append({"date": dates[di], "code": codes[ci], "side": "SELL", "price": px, "shares": qty,
                       "amount": notional, "commission": comm, "stamp_tax": stamp, "transfer_fee": tf, "tag": tag_})

    prev_eq = v1.INIT_CASH
    for di in range(s0, oos1 + 1):
        d = dates[di]
        if di > s0:
            for ci in np.where(shares > 0)[0]:
                f0, f1 = fac_ff[di - 1, ci], fac_ff[di, ci]
                if np.isfinite(f0) and np.isfinite(f1) and f0 > 0:
                    shares[ci] *= f1 / f0
                else:
                    st["ca_skip"] += 1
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
                # 常规买单（新建仓 + 超死区加仓）：不可交易者当期跳过
                amt: dict[int, float] = {}
                tag_of: dict[int, str] = {}
                for o in [o for o in period["orders"] if o["side"] == "B"]:
                    ci = o["ci"]
                    if not can_trade(di, ci, "B"):
                        untrad += o["dw"]
                        st["untradable_skip"] += 1
                        continue
                    amt[ci] = o["amount"]
                    tag_of[ci] = o["tag"]
                # 现金再投资：只分配给被死区跳过的低配持仓（可交易者），按缺口比例、单只上限为缺口
                caps = {ci: g for ci, g in period["dz_gaps"] if can_trade(di, ci, "B") and g > 0}
                R = period["R"]
                alloc = hold.allocate_reinvest(R, caps) if R > 0 and caps else {}
                if R > 0 and not caps:
                    st["reinvest_no_gap_periods"] += 1
                for ci, a in alloc.items():
                    if a > 0:
                        amt[ci] = amt.get(ci, 0.0) + a
                        tag_of.setdefault(ci, "reinvest")
                tot = sum(amt.values())
                # ① 买入预算（首期豁免）② 可用现金 ③ 整手取整
                kb = 1.0
                if not period["first"] and tot > period["budget_amt"]:
                    kb = period["budget_amt"] / tot
                    st["budget_scaled_periods"] += 1
                need = tot * kb * (1 + FEE_BUY)
                kc = min(1.0, cash / need) if need > 0 else 1.0
                if kc < 1.0:
                    st["cash_scaled_periods"] += 1
                bought = {"new": 0.0, "adj": 0.0, "reinvest": 0.0}
                for ci, a in amt.items():
                    px = open_[di, ci] * (1 + v1.SLIP)
                    q = v3.buy_qty(codes[ci], a * kb * kc, px)
                    unit = 1 if v2.is_star(codes[ci]) else v1.LOT
                    while q > 0:
                        notional = q * px
                        if notional + max(v1.COMM * notional, v1.MIN_COMM) + v1.TRANSFER * notional <= cash + 1e-6:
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
                    # 再投资叠加在常规买单上时，按金额比例拆分归属（仅用于换手构成诊断）
                    frac_r = min(alloc.get(ci, 0.0) / a, 1.0) if a > 0 else 0.0
                    bought["reinvest"] += notional * frac_r
                    if tag_of[ci] != "reinvest":
                        bought[tag_of[ci]] += notional * (1 - frac_r)
                    trades.append({"date": d, "code": codes[ci], "side": "BUY", "price": px, "shares": q,
                                   "amount": notional, "commission": comm, "stamp_tax": 0.0, "transfer_fee": tf,
                                   "tag": tag_of[ci]})
                period_buy.append({"exec_date": d, "signal_date": period["date"], "first": period["first"],
                                   "buy_over_eq": buys_ratio[di], "k_budget": kb, "k_cash": kc,
                                   **{f"buy_{k}_over_eq": v / prev_eq for k, v in bought.items()}})
                reinv_rows.append({"date": d, "signal_date": period["date"], "c_T": period["c_T"],
                                   "R_over_eq": R / period["eq"], "sum_G_over_eq": sum(caps.values()) / period["eq"],
                                   "allocated_over_eq": sum(alloc.values()) / period["eq"],
                                   "allocated_after_scale_over_eq": sum(alloc.values()) * kb * kc / period["eq"]})
                fs_unt = float(mv_vec(di - 1, sorted(forced_sell)).sum()) / prev_eq if forced_sell else 0.0
                d11.append({"date": d, "untradable_weight": untrad + fs_unt})
                period = None

        held = np.where(shares > 0)[0]
        mvh = mv_vec(di, held)
        eq = cash + float(mvh.sum())
        nav_rows.append({"date": d, "equity": eq, "cash": cash, "n_holdings": int(held.size)})
        pool_i = np.where(elig[di] & np.isfinite(ffm[di]))[0]
        if pool_i.size and eq > 0:
            wb_full = np.zeros(n_c)
            wb_full[pool_i] = ffm[di, pool_i] / ffm[di, pool_i].sum()
            wa = np.zeros(n_c)
            wa[held] = mvh / eq
            as_rows.append({"date": d, "active_share": 0.5 * float(np.abs(wa - wb_full).sum()),
                            "cash_weight": cash / eq, "n_eligible": int(pool_i.size)})
            with np.errstate(divide="ignore"):
                lm = np.log(cap_for_z[di, held])
                lp = np.log(cap_for_z[di, pool_i])
            okm = np.isfinite(lm)
            if okm.any():
                ww = mvh[okm] / mvh[okm].sum()
                okp = np.isfinite(lp)
                mcap_expo.append({"date": d, "port_ln_mcap": float((ww * lm[okm]).sum()),
                                  "pool_ln_mcap": float(lp[okp].mean()),
                                  "bench_ln_mcap": float((wb_full[pool_i][okp] * lp[okp]).sum() / wb_full[pool_i][okp].sum())})
        prev_eq = eq

        if di in sig_set:
            idx = np.where(elig[di] & np.isfinite(score_m[di]) & np.isfinite(ffm[di]))[0]
            if idx.size < v1.MIN_POOL:
                st["no_signal_dates"] += 1
                continue
            wb = ffm[di, idx] / ffm[di, idx].sum()
            lncap = np.log(cap_for_z[di, idx])
            z_n = hold.neutral_z(score_m[di, idx], lncap)
            w = wb * np.exp(args.lam * z_n)
            w /= w.sum()
            w_raw = wb * np.exp(args.lam * hold.raw_z(score_m[di, idx]))
            w_raw /= w_raw.sum()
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
            orders, dz_gaps = [], []
            n_dz = n_new = n_adj = 0
            for ci, wt in wmap.items():
                wc = float(mv_vec(di, [ci])[0] / eq) if shares[ci] > 0 else 0.0
                if wc == 0.0 or ci in cancelled:
                    if wt - wc > 0:
                        orders.append({"ci": ci, "side": "B", "amount": (wt - wc) * eq, "dw": wt - wc, "tag": "new"})
                        n_new += 1
                    continue
                if abs(wt - wc) < args.deadzone:
                    n_dz += 1
                    if wt > wc:
                        dz_gaps.append((ci, (wt - wc) * eq))  # 被死区跳过的低配缺口，供现金再投资
                    continue
                n_adj += 1
                side = "B" if wt > wc else "S"
                orders.append({"ci": ci, "side": side, "amount": abs(wt - wc) * eq, "dw": abs(wt - wc), "tag": "adj"})
            is_first = not first_period_done
            first_period_done = True
            c_T = cash / eq
            R = 0.0 if is_first else max(0.0, c_T - CASH_TARGET) * eq  # 首期不适用再投资
            if R > 0:
                st["reinvest_trigger_periods"] += 1
            st["new_build"] += n_new
            st["adj_trade"] += n_adj
            st["deadzone_skip"] += n_dz
            period = {"orders": orders, "dz_gaps": dz_gaps, "R": R, "c_T": c_T, "eq": eq, "date": d,
                      "first": is_first, "budget_amt": args.budget * eq}
            lp = np.log(mcap[di, idx])
            okl = np.isfinite(lp)
            per_rows.append({"date": d, "eligible": int(idx.size), "held": int(held.size), "new_build": n_new,
                             "adj_trade": n_adj, "deadzone_skip": n_dz,
                             "deadzone_skip_ratio": n_dz / max(n_dz + n_adj, 1),
                             "forced_sell_pending": len(forced_sell), "c_T": c_T, "R_over_eq": R / eq,
                             "target_active_share": 0.5 * float(np.abs(w - wb).sum()),
                             "D13_target_expo_neutral_z": float(np.sum((w - wb)[okl] * lp[okl])),
                             "D13_target_expo_raw_z": float(np.sum((w_raw - wb)[okl] * lp[okl]))})

    nav_df = pd.DataFrame(nav_rows).set_index("date")
    nav_df["nav"] = nav_df["equity"] / v1.INIT_CASH
    bidx = v1.load_bin_matrix("close", [cfg["bench"]], v1.load_full_calendar(), dates)[:, 0]
    bser = pd.Series(bidx, index=dates).loc[nav_df.index]
    nav_df["benchmark_nav"] = bser / bser.iloc[0]
    nav_df["buy_ratio"] = pd.Series(buys_ratio, index=dates).loc[nav_df.index]
    rn = nav_df["nav"].pct_change().fillna(0) - nav_df["benchmark_nav"].pct_change().fillna(0)
    nav_df["neutral_nav"] = (1 + rn).cumprod()

    i0 = max(nav_df.index.get_indexer([cfg["oos_start"]])[0] - 1, 0)
    sub = nav_df.iloc[i0:]
    p_full = v1.portfolio_metrics(sub["nav"] / sub["nav"].iloc[0],
                                  sub["benchmark_nav"] / sub["benchmark_nav"].iloc[0], sub["buy_ratio"].iloc[1:])
    nn = sub["neutral_nav"] / sub["neutral_nav"].iloc[0]
    rr = nn.pct_change().iloc[1:].to_numpy()
    nvol = float(np.std(rr, ddof=1) * math.sqrt(252))
    nret = v1.ann(float(nn.iloc[-1]), len(nn) - 1)
    pb = pd.DataFrame(period_buy)
    p_full.update({"abs_sharpe": p_full.pop("P4_sharpe"), "abs_max_drawdown": p_full.pop("P5_max_drawdown"),
                   "neutral_annual_return": nret, "neutral_annual_vol": nvol,
                   "P4_neutral_sharpe": nret / nvol if nvol > 0 else float("nan"),
                   "P5_neutral_max_drawdown": v1.max_dd(nn.to_numpy()), "neutral_nav_end": float(nn.iloc[-1]),
                   "turnover_sum_over_years_ref": p_full.pop("P7_annual_one_side_turnover"),
                   # P7：剔除首期建仓后各期买入/期初权益均值 ×52；含首期值仅对照
                   "P7_mean_period_buy_x52": float(pb.loc[~pb["first"], "buy_over_eq"].mean() * 52),
                   "P7_incl_first_ref": float(pb["buy_over_eq"].mean() * 52)})
    gate_vals = {
        "S1_rank_ic_neutral_mean_ge_0.020": (s_full["S1_rank_ic_neutral_mean"], lambda x: x >= 0.020),
        "S2_icir_ge_0.30": (s_full["S2_icir_x_sqrt_252_5"], lambda x: x >= 0.30),
        "S3_ic_pos_ratio_ge_0.55": (s_full["S3_ic_positive_ratio"], lambda x: x >= 0.55),
        "S4_ls_mean_ge_0.0025": (s_full["S4_ls_mean_per_period"], lambda x: x >= 0.0025),
        "S5_ls_sharpe_ge_0.8": (s_full["S5_ls_sharpe_sqrt_252_5"], lambda x: x >= 0.8),
        "P1_annual_excess_ge_0.03": (p_full["P1_annual_excess"], lambda x: x >= 0.03),
        "P2_ir_ge_0.50": (p_full["P2_info_ratio"], lambda x: x >= 0.50),
        "P3_te_le_0.05": (p_full["P3_tracking_error"], lambda x: x <= 0.05),
        "P4_neutral_sharpe_ge_0.70": (p_full["P4_neutral_sharpe"], lambda x: x >= 0.70),
        "P5_neutral_mdd_le_0.20": (p_full["P5_neutral_max_drawdown"], lambda x: x <= 0.20),
        "P6_monthly_winrate_ge_0.55": (p_full["P6_monthly_excess_winrate"], lambda x: x >= 0.55),
        "P7_turnover_le_2.50": (p_full["P7_mean_period_buy_x52"], lambda x: x <= 2.50),
    }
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
        icy = ic_df[ic_df["date"].str[:4] == y]
        pby = pb[(pb["exec_date"].str[:4] == y) & (~pb["first"])]
        yr.append({"year": y, "port_return": pr, "bench_return": br, "excess_diff": pr - br, "neutral_return": nr,
                   "ic_neutral_mean": float(icy["rank_ic_neutral"].mean()) if len(icy) else float("nan"),
                   "D7_active_share_mean": float(a["active_share"].mean()),
                   "D10_cash_weight_mean": float(a["cash_weight"].mean()),
                   "D11_untradable_weight_mean": float(u["untradable_weight"].mean()) if len(u) else float("nan"),
                   "buy_turnover_x52": float(pby["buy_over_eq"].mean() * 52) if len(pby) else float("nan")})
    yr_df = pd.DataFrame(yr)
    used = [m for m in train_meta if not m.get("skipped")]
    gain = np.sum([np.array(m["gain"]) for m in used], axis=0)
    fi = pd.DataFrame({"feature": FEATURES, "gain_share": gain / gain.sum()}).sort_values("gain_share", ascending=False)
    t_df = pd.DataFrame(trades)
    sells = t_df[t_df["side"] == "SELL"].groupby("tag")["amount"].sum() if len(t_df) else pd.Series(dtype=float)
    pb_nf = pb[~pb["first"]]
    d15 = {"buy_per_period_mean_over_eq_excl_first": {k: float(pb_nf[f"buy_{k}_over_eq"].mean())
                                                      for k in ["adj", "new", "reinvest"]},
           "sell_amount_total": {k: float(v) for k, v in sells.items()},
           "buy_amount_total": {k: float(v) for k, v in t_df[t_df["side"] == "BUY"].groupby("tag")["amount"].sum().items()}}

    for name, df in [("nav_daily.csv", nav_df.reset_index()), ("trades.csv", t_df), ("rebalance_periods.csv", per_df),
                     ("period_buys.csv", pb), ("active_share_cash_daily.csv", as_df),
                     ("untradable_weight_by_period.csv", d11_df), ("reinvest_by_period.csv", reinv_df),
                     ("ic_daily.csv", ic_df), ("decile_returns_by_period.csv", dec_df), ("yearly.csv", yr_df),
                     ("feature_importance_gain.csv", fi), ("mcap_exposure_daily.csv", me_df),
                     ("train_log.csv", pd.DataFrame([{k: v for k, v in m.items() if k != "gain"} for m in train_meta]))]:
        df.to_csv(out / name, index=False)

    fwd_after = v1.snapshot_forward()
    fwd_before = json.loads(fwd_before_path.read_text())
    fwd_ok = fwd_before["root_sha256"] == fwd_after["root_sha256"]
    (out / "forward_check.json").write_text(json.dumps(
        {"before": fwd_before["root_sha256"], "after": fwd_after["root_sha256"], "unchanged": fwd_ok}, indent=2))
    gate = {
        "package": PKG, "mode": args.mode, "tag": tag, "params": params, "paper": "NO", "live": "NO",
        "forward_unchanged": fwd_ok, "verdict": verdict,
        "verdict_note": "开发集结果不作最终判定" if args.mode == "dev" else "最终独立判定",
        "gates": gates, "signal_full": s_full, "portfolio_full": p_full,
        "pool": cfg["pool"], "oos": [cfg["oos_start"], cfg["oos_end"]], "benchmark": cfg["bench_name"] + "（不含股息）",
        "n_signal_dates": len(sig_idx), "first_signal": dates[sig_idx[0]], "last_signal": dates[sig_idx[-1]],
        "n_models": len(train_idx), "n_models_skipped_lt500": int(sum(1 for m in train_meta if m.get("skipped"))),
        "best_iter_median": float(np.median([m["best_iter"] for m in used])),
        "first_train_window": {k: used[0].get(k) for k in ["train_first", "train_last", "val_first", "val_last"]},
        "D2_L2_sub": "NA（无 L2）", "D3_feature_gain_share": dict(zip(fi["feature"], fi["gain_share"].astype(float))),
        "D4_industry_exposure": "NA（无 PIT 行业字段）",
        "D5_mcap_expo_vs_pool_mean": float(me_df["D5_vs_pool_mean"].mean()),
        "D5_mcap_expo_vs_bench_weighted": float(me_df["D5_vs_bench_weighted"].mean()),
        "D6_execution": st,
        "D6_k_budget_mean_excl_first": float(pb_nf["k_budget"].mean()),
        "D6_k_cash_mean": float(pb["k_cash"].mean()),
        "D7_active_share_daily_mean": float(as_df["active_share"].iloc[1:].mean()),
        "D8_deadzone_skip_ratio_mean": float(per_df["deadzone_skip_ratio"].iloc[1:].mean()),
        "D9_eligible_mean": float(per_df["eligible"].mean()),
        "D9_avg_holdings": float(nav_df["n_holdings"].iloc[1:].mean()),
        "D10_cash_weight_daily_mean": float(as_df["cash_weight"].iloc[1:].mean()),
        "D11_untradable_weight_period_mean": float(d11_df["untradable_weight"].mean()),
        "D12_reinvest_trigger_periods": st["reinvest_trigger_periods"],
        "D12_R_mean_when_triggered": float(reinv_df.loc[reinv_df["R_over_eq"] > 0, "R_over_eq"].mean())
        if (reinv_df["R_over_eq"] > 0).any() else 0.0,
        "D12_allocated_after_scale_mean_when_triggered": float(
            reinv_df.loc[reinv_df["R_over_eq"] > 0, "allocated_after_scale_over_eq"].mean())
        if (reinv_df["R_over_eq"] > 0).any() else 0.0,
        "D13_target_expo_neutral_z_mean": float(per_df["D13_target_expo_neutral_z"].mean()),
        "D13_target_expo_raw_z_mean": float(per_df["D13_target_expo_raw_z"].mean()),
        "D14_target_active_share_mean": float(per_df["target_active_share"].mean()),
        "D15_turnover_composition": d15,
        "D16_modification_record": "见 REPORT.md",
        "D17_run_started": started, "spec_version": "DeepSeek_Weekly_N20M5_v1 FROZEN_SPEC + Q1–Q5",
    }
    (out / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2, default=float))
    print(json.dumps({k: gate[k] for k in ["tag", "params", "verdict", "gates", "signal_full", "portfolio_full"]},
                     ensure_ascii=False, indent=2, default=float))


if __name__ == "__main__":
    sys.exit(main())
