# -*- coding: utf-8 -*-
"""DeepSeek 冻结规格：中证1000 LightGBM 滚动选股（n=20, m=20），每 20 交易日调仓。

只按 DeepSeek 两轮问答后锁定的口径执行历史研究回测，不改窗口、TopK、超参、成本与门槛。
流程：读数据 → 计算 12 个特征 → 每个信号日滚动训练 LightGBM（多进程并行，每个模型 n_jobs=1）
→ 日频逐笔账本回测 → 信号层/组合层/诊断指标 → gate.json / REPORT.md。
Paper=NO，Live=NO。不改 EP Forward。
"""

from __future__ import annotations

import hashlib
import json
import math
import multiprocessing as mp
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

QLIB_ROOT = Path("/Users/900game/.qlib/qlib_data/cn_data")
PANEL_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet")
PKG = "DeepSeek_CSI1000_LGBM_N20M20_v1"
OUT_DIR = Path(__file__).resolve().parent / "factor_lab_output" / PKG
CACHE_DIR = OUT_DIR / "_cache"
FORWARD_ROOT = Path(
    "/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"
)
FORWARD_BEFORE = Path("/tmp/forward_sha256_before_csi1000_lgbm.json")

# ---- 冻结参数 ----
LOAD_START = "2013-06-03"  # 仅用于特征回看，早于成分起点
CSI1000_START = "2014-10-31"
PANEL_END = "2026-11-12"
FIRST_SIGNAL = "2016-12-30"
OOS_START, OOS_END = "2017-01-03", "2026-11-12"
L2_SUB_START = "2018-01-02"
N_LOOK = 20
M_HORIZON = 20
REBAL_STEP = 20
TRAIN_WINDOW = 1200
VAL_FRAC = 0.10
GAP = 20
LISTING_MIN = 250
AMOUNT_MIN = 2e7
MIN_VALID = 15
MIN_POOL = 100
TOPK = 100
TARGET_W = 0.01
BUY_DEADLINE = 5  # 顺延买入最晚 T+5
INIT_CASH = 1e8
LOT = 100
COMM = 0.00025
MIN_COMM = 5.0
TRANSFER = 0.00001
SLIP = 0.0004
STAMP_CUTOFF = "2023-08-28"
STAMP_OLD, STAMP_NEW = 0.001, 0.0005
FEATURES = ["F1_REV20", "F2_TURN20", "F3_REVTURN", "F4_VOL20", "F5_AMIHUD20",
            "F6_BIGNET5", "F7_OBI5", "F8_NEGSPREAD5", "F9_CANCEL5",
            "F10_ROE", "F11_OCF_NP", "F12_NEG_ACCRUALS"]
L2_FEATURES = ["F6_BIGNET5", "F7_OBI5", "F8_NEGSPREAD5", "F9_CANCEL5"]
LGB_PARAMS = dict(
    n_estimators=2000, learning_rate=0.02, num_leaves=31, max_depth=6,
    min_child_samples=200, subsample=0.8, colsample_bytree=0.8,
    reg_alpha=0.1, reg_lambda=1.0, random_state=20250101, n_jobs=1, verbose=-1,
)
EARLY_STOP = 100

# 多进程训练共享的全局数组（fork 后写时复制）
G: dict = {}


def sha256_file(path: Path) -> str:
    """计算单文件 sha256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> dict:
    """记录 EP Forward 目录全部文件哈希，用于核对未被改写。"""
    files = sorted(p for p in FORWARD_ROOT.rglob("*") if p.is_file())
    root_h = hashlib.sha256()
    for p in files:
        root_h.update(sha256_file(p).encode())
    return {"root": str(FORWARD_ROOT), "nfiles": len(files), "root_sha256": root_h.hexdigest()}


# ======================= 数据读取 =======================

def load_full_calendar() -> list[str]:
    """完整 Qlib 交易日历（用于上市天数计数）。"""
    return [x.strip() for x in (QLIB_ROOT / "calendars" / "day.txt").read_text().splitlines() if x.strip()]


def load_csi1000_intervals() -> dict[str, list[tuple[str, str]]]:
    """读取中证1000 PIT 调入调出区间。"""
    out: dict[str, list[tuple[str, str]]] = {}
    for line in (QLIB_ROOT / "instruments" / "csi1000.txt").read_text().splitlines():
        p = line.strip().split("\t")
        if len(p) >= 3:
            out.setdefault(p[0].upper(), []).append((p[1], p[2]))
    return out


def load_panel(dates: list[str], codes: list[str]) -> pd.DataFrame:
    """读取原始日线面板（未复权价格、成交额元、换手率%、停牌、后复权因子、总市值、涨跌停价、上市日）。"""
    cols = ["qlib_code", "日期", "开盘价", "收盘价", "成交额(元)", "换手率(%)", "停牌标记",
            "复权因子(后)", "总市值(元)", "涨停价", "跌停价", "首发上市日"]
    code_set, frames = set(codes), []
    for year in range(int(dates[0][:4]), int(dates[-1][:4]) + 1):
        ydir = PANEL_ROOT / "daily" / f"year={year}"
        for part in sorted(ydir.glob("*.parquet")):
            df = pd.read_parquet(part, columns=cols)
            df = df[df["qlib_code"].isin(code_set)]
            frames.append(df)
    panel = pd.concat(frames, ignore_index=True)
    panel["日期"] = pd.to_datetime(panel["日期"]).dt.strftime("%Y-%m-%d")
    panel = panel[(panel["日期"] >= dates[0]) & (panel["日期"] <= dates[-1])]
    return panel.drop_duplicates(["qlib_code", "日期"], keep="last")


def to_matrix(panel: pd.DataFrame, col: str, date_pos: dict, code_pos: dict, fill=np.nan) -> np.ndarray:
    """把长表某列铺成 (日期 × 代码) 矩阵。"""
    m = np.full((len(date_pos), len(code_pos)), fill, dtype=float)
    di = panel["日期"].map(date_pos).to_numpy()
    ci = panel["qlib_code"].map(code_pos).to_numpy()
    m[di, ci] = pd.to_numeric(panel[col], errors="coerce").to_numpy(dtype=float)
    return m


def load_bin_matrix(field: str, codes: list[str], full_cal: list[str], dates: list[str]) -> np.ndarray:
    """读取 Qlib 日频二进制字段并对齐到研究日期区间；缺文件即全 NaN。"""
    g0 = full_cal.index(dates[0])
    out = np.full((len(dates), len(codes)), np.nan, dtype=float)
    for ci, code in enumerate(codes):
        p = QLIB_ROOT / "features" / code.lower() / f"{field}.day.bin"
        if not p.exists():
            continue
        a = np.fromfile(p, dtype="<f4")
        if a.size < 2:
            continue
        s = int(a[0])
        v = a[1:].astype(float)
        # 二进制首元素是起始日历索引，换算到研究区间的行号
        lo = max(s, g0)
        hi = min(s + v.size, g0 + len(dates))
        if hi > lo:
            out[lo - g0: hi - g0, ci] = v[lo - s: hi - s]
    return out


def build_st_matrix(codes: list[str], dates: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """按 T 日还原 PIT 简称：公告日与变更日均 ≤T 才生效，取 (变更日, 公告日) 最大的一条。

    返回 (是否 ST/退市整理, 是否缺简称)。
    """
    df = pd.read_parquet(PANEL_ROOT / "security_events" / "name_changes.parquet")
    df["qlib_code"] = df["qlib_code"].astype(str).str.upper()
    df["chg"] = pd.to_datetime(df["变更日期"], errors="coerce").dt.strftime("%Y-%m-%d")
    df["ann"] = pd.to_datetime(df["公告日期"], errors="coerce").dt.strftime("%Y-%m-%d")
    df["ann"] = df["ann"].fillna(df["chg"])  # 缺公告日时以变更日为准
    df = df.dropna(subset=["chg"])
    df["eff"] = np.where(df["ann"] > df["chg"], df["ann"], df["chg"])
    st = np.zeros((len(dates), len(codes)), dtype=bool)
    miss = np.ones((len(dates), len(codes)), dtype=bool)
    d_arr = np.array(dates)
    grouped = {k: v for k, v in df.groupby("qlib_code")}
    for ci, code in enumerate(codes):
        g = grouped.get(code)
        if g is None:
            continue
        g = g.sort_values(["eff", "chg", "ann"])
        effs = g["eff"].to_numpy()
        keys = list(zip(g["chg"], g["ann"]))
        names = g["证券简称"].astype(str).to_numpy()
        # 按生效顺序累计“键最大”的记录，得到每个生效点上的当前简称
        best_name, best_key, cur = [], ("", ""), ""
        for k, nm in zip(keys, names):
            if k >= best_key:
                best_key, cur = k, nm
            best_name.append(cur)
        pos = np.searchsorted(effs, d_arr, side="right") - 1
        ok = pos >= 0
        nm_at = np.where(ok, np.array(best_name, dtype=object)[np.clip(pos, 0, None)], "")
        miss[:, ci] = ~ok
        st[:, ci] = np.array([("ST" in s.upper()) or ("退" in s) for s in nm_at])
    return st, miss


# ======================= 特征 =======================

def rolling_mean(m: np.ndarray, w: int, minp: int) -> np.ndarray:
    """按列滚动均值，NaN 不计数，有效观测 < minp 置 NaN。"""
    return pd.DataFrame(m).rolling(w, min_periods=minp).mean().to_numpy()


def cs_process(x: np.ndarray) -> np.ndarray:
    """单日截面处理：缺失→全池中位数，1%/99% 缩尾，z-score（全缺失或零方差→0）。"""
    out = np.empty_like(x)
    for j in range(x.shape[1]):
        col = x[:, j].copy()
        ok = np.isfinite(col)
        if ok.sum() == 0:
            out[:, j] = 0.0
            continue
        col[~ok] = np.median(col[ok])
        lo, hi = np.quantile(col, [0.01, 0.99])
        col = np.clip(col, lo, hi)
        sd = col.std()
        out[:, j] = 0.0 if sd <= 1e-12 else (col - col.mean()) / sd
    return out


def build_dataset(extra_mask_fn=None) -> dict:
    """读数据、算资格与特征、标签与前瞻收益，返回全部矩阵与长表样本。

    extra_mask_fn: 可选，签名 (panel, date_pos, code_pos) -> (bool 矩阵, 附加矩阵 dict)，
    用于后续版本在资格池上叠加过滤（v1 不传，行为不变）。
    """
    full_cal = load_full_calendar()
    dates = [d for d in full_cal if LOAD_START <= d <= PANEL_END]
    date_pos = {d: i for i, d in enumerate(dates)}
    intervals = load_csi1000_intervals()
    codes = sorted(intervals)
    code_pos = {c: i for i, c in enumerate(codes)}
    n_d, n_c = len(dates), len(codes)
    print(f"[data] dates={n_d} codes={n_c}", flush=True)

    panel = load_panel(dates, codes)
    open_ = to_matrix(panel, "开盘价", date_pos, code_pos)
    close = to_matrix(panel, "收盘价", date_pos, code_pos)
    amount = to_matrix(panel, "成交额(元)", date_pos, code_pos)
    turnover = to_matrix(panel, "换手率(%)", date_pos, code_pos)
    suspend = to_matrix(panel, "停牌标记", date_pos, code_pos, fill=1.0)
    suspend = np.where(np.isfinite(suspend), suspend, 1.0)
    factor = to_matrix(panel, "复权因子(后)", date_pos, code_pos)
    mcap = to_matrix(panel, "总市值(元)", date_pos, code_pos)
    limit_up = to_matrix(panel, "涨停价", date_pos, code_pos)
    limit_down = to_matrix(panel, "跌停价", date_pos, code_pos)
    ipo = (panel.dropna(subset=["首发上市日"]).groupby("qlib_code")["首发上市日"].first())
    ipo = pd.to_datetime(ipo, errors="coerce").dt.strftime("%Y-%m-%d")
    print("[data] panel loaded", flush=True)

    # 成分矩阵
    member = np.zeros((n_d, n_c), dtype=bool)
    d_arr = np.array(dates)
    for code, spans in intervals.items():
        ci = code_pos[code]
        for s, e in spans:
            member[(d_arr >= s) & (d_arr <= e), ci] = True

    # 上市天数：T 的全日历索引 − 上市日所在全日历索引
    full_arr = np.array(full_cal)
    g_idx = np.searchsorted(full_arr, d_arr)
    ipo_gi = np.full(n_c, np.nan)
    for c, d in ipo.items():
        if isinstance(d, str) and c in code_pos:
            ipo_gi[code_pos[c]] = np.searchsorted(full_arr, d)
    listed_days = g_idx[:, None] - ipo_gi[None, :]

    st, name_miss = build_st_matrix(codes, dates)
    print("[data] PIT names built", flush=True)

    valid = (suspend == 0) & (close > 0) & (factor > 0)
    adj = np.where(valid, close * factor, np.nan)
    adj_ff = pd.DataFrame(adj).ffill().to_numpy()
    adj_open = np.where(valid & (open_ > 0), open_ * factor, np.nan)
    amt_v = np.where(valid & np.isfinite(amount), amount, np.nan)
    liq = rolling_mean(amt_v, N_LOOK, MIN_VALID)

    elig = (member & (listed_days >= LISTING_MIN) & (~st) & valid
            & np.isfinite(liq) & (liq >= AMOUNT_MIN))
    extra = {}
    if extra_mask_fn is not None:
        mask, extra = extra_mask_fn(panel, date_pos, code_pos)
        elig = elig & mask

    # ---- 特征矩阵（T 日收盘后取值）----
    prev_ff = np.vstack([np.full((1, n_c), np.nan), adj_ff[:-1]])
    ret = np.where(valid, adj / prev_ff - 1.0, np.nan)
    sh = lambda m, k: np.vstack([np.full((k, n_c), np.nan), m[:-k]])  # noqa: E731  向下平移 k 日
    f1 = -(adj / sh(adj_ff, 20) - 1.0)
    turn_v = np.where(valid, turnover, np.nan)
    f2 = rolling_mean(turn_v, N_LOOK, MIN_VALID)
    f3 = -(adj / sh(adj_ff, 5) - 1.0) * turn_v
    f4 = pd.DataFrame(ret).rolling(N_LOOK, min_periods=MIN_VALID).std(ddof=1).to_numpy() * math.sqrt(252.0)
    ill = np.where(valid & (amount > 0), np.abs(ret) / (amount + 1e-8), np.nan)
    f5 = np.log1p(rolling_mean(ill, N_LOOK, MIN_VALID) * 1e9)

    l2 = {f: load_bin_matrix(f, codes, full_cal, dates) for f in [
        "l2_large_active_buy_amount", "l2_large_active_sell_amount", "l2_obi5_close",
        "l2_relative_spread_mean", "l2_bid_cancel_rate", "l2_ask_cancel_rate"]}
    bn = l2["l2_large_active_buy_amount"] - l2["l2_large_active_sell_amount"]
    # 成交额为 0 时当日项置 0；L2 缺失保持 NaN
    big_daily = np.where(np.isfinite(bn), np.where(amount > 0, bn / np.where(amount > 0, amount, 1.0), 0.0), np.nan)
    f6 = rolling_mean(big_daily, 5, 1)
    f7 = rolling_mean(l2["l2_obi5_close"], 5, 1)
    f8 = -rolling_mean(l2["l2_relative_spread_mean"], 5, 1)
    f9 = rolling_mean((l2["l2_bid_cancel_rate"] + l2["l2_ask_cancel_rate"]) / 2.0, 5, 1)
    fund = {f: load_bin_matrix(f, codes, full_cal, dates) for f in ["roe", "ocf_to_net_profit", "accruals_ratio"]}
    f10, f11, f12 = fund["roe"], fund["ocf_to_net_profit"], -fund["accruals_ratio"]
    feats = [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11, f12]
    print("[data] features computed", flush=True)

    # 标签/前瞻：T 收盘 → T+20 收盘（停牌取最近有效后复权收盘）
    fwd20 = np.full((n_d, n_c), np.nan)
    fwd20[:-M_HORIZON] = adj_ff[M_HORIZON:] / adj[:-M_HORIZON] - 1.0
    # S4 前瞻：T+1 开盘 → T+21 开盘；T+21 开盘不可得时用 T+20 最近有效收盘
    fwd_open = np.full((n_d, n_c), np.nan)
    ent = adj_open[1:n_d - 21]
    ext = np.where(np.isfinite(adj_open[21:n_d - 1]), adj_open[21:n_d - 1], adj_ff[20:n_d - 2])
    fwd_open[: n_d - 22] = ext / ent - 1.0

    # ---- 长表样本：每日资格池截面处理 ----
    c_start = date_pos[next(d for d in dates if d >= CSI1000_START)]
    rows_d, rows_c, X_list, cov_rows = [], [], [], []
    pool_n = np.zeros(n_d, dtype=int)
    for di in range(c_start, n_d):
        idx = np.where(elig[di])[0]
        pool_n[di] = idx.size
        if idx.size == 0:
            continue
        raw = np.column_stack([f[di, idx] for f in feats])
        cov_rows.append({"date": dates[di], "pool": int(idx.size),
                         **{FEATURES[j]: float(np.isfinite(raw[:, j]).mean()) for j in range(12)}})
        X_list.append(cs_process(raw).astype(np.float32))
        rows_d.append(np.full(idx.size, di, dtype=np.int32))
        rows_c.append(idx.astype(np.int32))
    rd = np.concatenate(rows_d)
    rc = np.concatenate(rows_c)
    X = np.vstack(X_list)
    y_raw = fwd20[rd, rc]
    # 标签：同日资格池内有效前瞻收益的百分位排名
    lab = pd.Series(y_raw).groupby(rd).rank(pct=True).to_numpy()
    print(f"[data] samples={len(rd)}", flush=True)

    return dict(dates=dates, codes=codes, date_pos=date_pos, open_=open_, close=close, suspend=suspend,
                factor=factor, mcap=mcap, limit_up=limit_up, limit_down=limit_down, valid=valid,
                adj_ff=adj_ff, fwd20=fwd20, fwd_open=fwd_open, elig=elig, pool_n=pool_n,
                rd=rd, rc=rc, X=X, lab=lab, coverage=pd.DataFrame(cov_rows),
                name_miss_cells=int((name_miss & member).sum()), adj_open=adj_open, extra=extra)


# ======================= 训练 =======================

def train_one(k: int) -> dict:
    """第 k 个信号日重训并预测到下一个信号日前一天；返回预测与特征重要性。"""
    import lightgbm as lgb

    sig = G["sig_idx"]
    tau = sig[k]
    nxt = sig[k + 1] if k + 1 < len(sig) else len(G["dates"])
    rd, X, lab, pool_n = G["rd"], G["X"], G["lab"], G["pool_n"]
    lo = max(tau - (TRAIN_WINDOW - 1), G["c_start"])
    hi = tau - M_HORIZON
    # 样本日期：标签已实现且当日池 ≥ 100
    cand = [d for d in range(lo, hi + 1) if pool_n[d] >= MIN_POOL]
    n_val = max(1, int(math.ceil(VAL_FRAC * len(cand))))
    val_dates = cand[-n_val:]
    val_start = val_dates[0]
    train_dates = [d for d in cand if d < val_start - GAP]
    tr_m = np.isin(rd, train_dates) & np.isfinite(lab)
    va_m = np.isin(rd, val_dates) & np.isfinite(lab)
    model = lgb.LGBMRegressor(**LGB_PARAMS)
    model.fit(X[tr_m], lab[tr_m], eval_set=[(X[va_m], lab[va_m])],
              callbacks=[lgb.early_stopping(EARLY_STOP, verbose=False)])
    pm = (rd >= tau) & (rd < nxt)
    pred = model.predict(X[pm], num_iteration=model.best_iteration_)
    gain = model.booster_.feature_importance(importance_type="gain")
    return {
        "k": k, "tau": tau, "rows": np.where(pm)[0], "pred": pred, "gain": gain,
        "best_iter": int(model.best_iteration_ or 0), "n_train": int(tr_m.sum()), "n_val": int(va_m.sum()),
        "train_first": G["dates"][train_dates[0]] if train_dates else None,
        "train_last": G["dates"][train_dates[-1]] if train_dates else None,
        "val_first": G["dates"][val_dates[0]], "val_last": G["dates"][val_dates[-1]],
    }


# ======================= 指标 =======================

def ann(nav_end: float, n_days: int) -> float:
    """复利年化。"""
    return float(nav_end ** (252.0 / n_days) - 1.0) if n_days > 0 and nav_end > 0 else float("nan")


def max_dd(nav: np.ndarray) -> float:
    """最大回撤（正数）。"""
    peak = np.maximum.accumulate(nav)
    return float(np.max(1.0 - nav / peak))


def portfolio_metrics(nav: pd.Series, bench: pd.Series, buys: pd.Series) -> dict:
    """组合层 P1–P7：nav/bench 为区间首日=1 的日净值，buys 为每日买入额/前收权益。"""
    n = len(nav) - 1
    r = nav.pct_change().iloc[1:].to_numpy()
    rb = bench.pct_change().iloc[1:].to_numpy()
    rel = float(nav.iloc[-1] / bench.iloc[-1])
    p1 = ann(rel, n)
    te = float(np.std(r - rb, ddof=1) * math.sqrt(252.0))
    a_ret = ann(float(nav.iloc[-1]), n)
    vol = float(np.std(r, ddof=1) * math.sqrt(252.0))
    # 区间基准日（首行）只作月收益的起点，不单独成月
    me = nav.iloc[1:].groupby(nav.index[1:].str[:7]).last()
    mb = bench.iloc[1:].groupby(bench.index[1:].str[:7]).last()
    # 月度收益：以上月末为基；首月以区间首日为基
    me_prev = pd.concat([pd.Series([nav.iloc[0]]), me.iloc[:-1]]).to_numpy()
    mb_prev = pd.concat([pd.Series([bench.iloc[0]]), mb.iloc[:-1]]).to_numpy()
    mret, mbret = me.to_numpy() / me_prev - 1.0, mb.to_numpy() / mb_prev - 1.0
    years = n / 252.0
    return {
        "n_days": int(n), "annual_return": a_ret, "benchmark_annual_return": ann(float(bench.iloc[-1]), n),
        "P1_annual_excess": p1, "P2_info_ratio": p1 / te if te > 0 else float("nan"),
        "P3_tracking_error": te, "P4_sharpe": a_ret / vol if vol > 0 else float("nan"),
        "P5_max_drawdown": max_dd(nav.to_numpy()), "P6_monthly_excess_winrate": float(np.mean(mret > mbret)),
        "P7_annual_one_side_turnover": float(buys.sum() / years) if years > 0 else float("nan"),
        "annual_vol": vol, "nav_end": float(nav.iloc[-1]), "benchmark_end": float(bench.iloc[-1]),
        "n_months": int(len(mret)),
    }


def signal_metrics(ic: pd.DataFrame, dec: pd.DataFrame) -> dict:
    """信号层 S1–S5：ic 为每日中性化 RankIC，dec 为每调仓期十分组收益。"""
    v = ic["rank_ic_neutral"].dropna().to_numpy()
    ls = dec["G10_minus_G1"].dropna().to_numpy()
    sd = float(np.std(v, ddof=1))
    lsd = float(np.std(ls, ddof=1))
    return {
        "S1_rank_ic_neutral_mean": float(v.mean()), "S2_icir_x_sqrt12": float(v.mean() / sd * math.sqrt(12)),
        "S3_ic_positive_ratio": float(np.mean(v > 0)), "S4_ls_mean_per_period": float(ls.mean()),
        "S5_ls_sharpe_sqrt12": float(ls.mean() / lsd * math.sqrt(12)),
        "S5_ls_sharpe_sqrt12_6": float(ls.mean() / lsd * math.sqrt(252.0 / 20)),
        "ic_days": int(v.size), "ls_periods": int(ls.size),
        "rank_ic_raw_mean": float(ic["rank_ic_raw"].dropna().mean()),
    }


# ======================= 主流程 =======================

def main() -> None:
    """数据 → 训练 → 回测 → 指标 → 落盘。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not FORWARD_BEFORE.exists():
        FORWARD_BEFORE.write_text(json.dumps(snapshot_forward()))

    ds = build_dataset()
    dates, codes = ds["dates"], ds["codes"]
    dpos = ds["date_pos"]
    n_d, n_c = len(dates), len(codes)
    ds["coverage"].to_csv(OUT_DIR / "feature_coverage_daily.csv", index=False)

    # 信号日：2016-12-30 起每 20 个交易日，需 T+1 在面板内
    s0 = dpos[FIRST_SIGNAL]
    sig_idx = [d for d in range(s0, n_d - 1, REBAL_STEP)]
    G.update(dict(dates=dates, rd=ds["rd"], X=ds["X"], lab=ds["lab"], pool_n=ds["pool_n"], sig_idx=sig_idx,
                  c_start=dpos[next(d for d in dates if d >= CSI1000_START)]))

    pred_path = CACHE_DIR / "predictions.npy"
    meta_path = CACHE_DIR / "train_meta.json"
    if pred_path.exists() and meta_path.exists():
        score = np.load(pred_path)
        train_meta = json.loads(meta_path.read_text())
    else:
        score = np.full(len(ds["rd"]), np.nan)
        train_meta = []
        nproc = max(1, (os.cpu_count() or 2) - 2)
        ctx = mp.get_context("fork")
        with ctx.Pool(nproc) as pool:
            for res in pool.imap_unordered(train_one, range(len(sig_idx))):
                score[res["rows"]] = res["pred"]
                train_meta.append({k: (v.tolist() if isinstance(v, np.ndarray) else v)
                                   for k, v in res.items() if k not in ("rows", "pred")})
                print(f"[train] {len(train_meta)}/{len(sig_idx)} tau={dates[res['tau']]} "
                      f"best_iter={res['best_iter']} n_train={res['n_train']}", flush=True)
        train_meta.sort(key=lambda x: x["k"])
        np.save(pred_path, score)
        meta_path.write_text(json.dumps(train_meta, ensure_ascii=False, indent=1))

    rd, rc = ds["rd"], ds["rc"]
    score_m = np.full((n_d, n_c), np.nan)
    score_m[rd, rc] = score

    # ---------------- 信号层：每日中性化 RankIC（仅 ln 总市值） ----------------
    ic_rows = []
    oos0, oos1 = dpos[OOS_START], dpos[OOS_END]
    for di in range(s0, oos1 + 1):
        idx = np.where(ds["elig"][di] & np.isfinite(score_m[di]))[0]
        if idx.size < MIN_POOL:
            continue
        s = score_m[di, idx]
        fr = ds["fwd20"][di, idx]
        lm = np.log(ds["mcap"][di, idx])
        ok = np.isfinite(fr) & np.isfinite(lm)
        if ok.sum() < 30:
            continue
        A = np.column_stack([np.ones(ok.sum()), lm[ok]])
        beta, *_ = np.linalg.lstsq(A, s[ok], rcond=None)
        resid = s[ok] - A @ beta
        ic_rows.append({"date": dates[di], "n": int(ok.sum()),
                        "rank_ic_neutral": float(pd.Series(resid).corr(pd.Series(fr[ok]), method="spearman")),
                        "rank_ic_raw": float(pd.Series(s[ok]).corr(pd.Series(fr[ok]), method="spearman"))})
    ic_df = pd.DataFrame(ic_rows)
    # 每日 IC 的样本外口径：信号日 ≥ 样本外首日前一个信号日（2016-12-30 的分数用于 2017-01-03 起持仓）
    ic_df = ic_df[ic_df["date"] >= FIRST_SIGNAL]

    dec_rows = []
    for di in sig_idx:
        idx = np.where(ds["elig"][di] & np.isfinite(score_m[di]) & np.isfinite(ds["fwd_open"][di]))[0]
        if idx.size < MIN_POOL:
            continue
        s, fr = score_m[di, idx], ds["fwd_open"][di, idx]
        grp = pd.qcut(pd.Series(s).rank(method="first"), 10, labels=False)
        gm = pd.Series(fr).groupby(grp.to_numpy()).mean()
        dec_rows.append({"date": dates[di], **{f"G{i + 1}": float(gm.get(i, np.nan)) for i in range(10)},
                         "G10_minus_G1": float(gm.get(9, np.nan) - gm.get(0, np.nan))})
    dec_df = pd.DataFrame(dec_rows)

    # ---------------- 日频逐笔账本 ----------------
    open_, close, suspend = ds["open_"], ds["close"], ds["suspend"]
    lu, ld = ds["limit_up"], ds["limit_down"]
    fac_ff = pd.DataFrame(np.where(ds["factor"] > 0, ds["factor"], np.nan)).ffill().to_numpy()
    close_ok = (suspend == 0) & (close > 0)
    last_close = pd.DataFrame(np.where(close_ok, close, np.nan)).ffill().to_numpy()
    sig_set = set(sig_idx)

    cash = INIT_CASH
    shares = np.zeros(n_c)
    pending_sell: set[int] = set()
    buy_orders: dict[int, dict] = {}  # ci -> {target, deadline, sig}
    trades, nav_rows, pos_rows = [], [], []
    stats = {"buy_orders": 0, "buy_filled_t1": 0, "buy_filled_delayed": 0, "buy_expired": 0,
             "buy_zero_after_cash_scale": 0, "sell_orders": 0, "sell_filled_t1": 0, "sell_filled_delayed": 0,
             "no_signal_dates": 0, "ca_skip": 0}
    buys_ratio = np.zeros(n_d)
    sell_first_day: dict[int, int] = {}
    mcap_expo = []

    def can_trade(di: int, ci: int, side: str) -> bool:
        """开盘可成交：未停牌、开盘价有效；买入需开盘 < 涨停，卖出需开盘 > 跌停。"""
        if suspend[di, ci] != 0 or not (open_[di, ci] > 0):
            return False
        if side == "B":
            return not (np.isfinite(lu[di, ci]) and open_[di, ci] >= lu[di, ci] - 1e-9)
        return not (np.isfinite(ld[di, ci]) and open_[di, ci] <= ld[di, ci] + 1e-9)

    def equity_at(di: int) -> float:
        """收盘估值：停牌/无价用最近有效收盘。"""
        held = np.where(shares > 0)[0]
        px = np.where(close_ok[di, held], close[di, held], last_close[di, held])
        return float(cash + np.nansum(shares[held] * px))

    prev_eq = INIT_CASH
    for di in range(s0, oos1 + 1):
        d = dates[di]
        if di > s0:
            # 开盘：除权除息按后复权因子比例调整股数
            for ci in np.where(shares > 0)[0]:
                f0, f1 = fac_ff[di - 1, ci], fac_ff[di, ci]
                if np.isfinite(f0) and np.isfinite(f1) and f0 > 0:
                    shares[ci] *= f1 / f0
                else:
                    stats["ca_skip"] += 1
            # 先卖
            for ci in sorted(pending_sell):
                if shares[ci] <= 0:
                    pending_sell.discard(ci)
                    continue
                if not can_trade(di, ci, "S"):
                    continue
                px = open_[di, ci] * (1 - SLIP)
                qty = shares[ci]
                notional = qty * px
                comm = max(COMM * notional, MIN_COMM)
                stamp = (STAMP_OLD if d < STAMP_CUTOFF else STAMP_NEW) * notional
                tf = TRANSFER * notional
                cash += notional - comm - stamp - tf
                shares[ci] = 0.0
                pending_sell.discard(ci)
                first = sell_first_day.pop(ci, di)
                stats["sell_filled_t1" if first == di else "sell_filled_delayed"] += 1
                trades.append({"date": d, "code": codes[ci], "side": "SELL", "price": px, "shares": qty,
                               "amount": notional, "commission": comm, "stamp_tax": stamp, "transfer_fee": tf})
            # 再买：当日可买的新进订单按目标金额比例共享现金
            due = [ci for ci, o in buy_orders.items() if di > o["sig"]]
            exe = [ci for ci in due if can_trade(di, ci, "B")]
            if exe:
                need = sum(buy_orders[ci]["target"] for ci in exe) * (1 + COMM + TRANSFER)
                scale = min(1.0, cash / need) if need > 0 else 0.0
                for ci in sorted(exe, key=lambda c: -buy_orders[c]["score"]):
                    o = buy_orders.pop(ci)
                    px = open_[di, ci] * (1 + SLIP)
                    qty = math.floor(o["target"] * scale / (px * (1 + COMM + TRANSFER)) / LOT) * LOT
                    while qty >= LOT:
                        notional = qty * px
                        fee = max(COMM * notional, MIN_COMM) + TRANSFER * notional
                        if cash + 1e-6 >= notional + fee:
                            break
                        qty -= LOT
                    if qty < LOT:
                        stats["buy_zero_after_cash_scale"] += 1
                        continue
                    notional = qty * px
                    comm = max(COMM * notional, MIN_COMM)
                    tf = TRANSFER * notional
                    cash -= notional + comm + tf
                    shares[ci] += qty
                    buys_ratio[di] += notional / prev_eq
                    stats["buy_filled_t1" if di == o["sig"] + 1 else "buy_filled_delayed"] += 1
                    trades.append({"date": d, "code": codes[ci], "side": "BUY", "price": px, "shares": qty,
                                   "amount": notional, "commission": comm, "stamp_tax": 0.0, "transfer_fee": tf})
            # 过期：超过 T+5 未成交剔除（同期其余新进订单同一截止日，释放金额留现金）
            for ci in [c for c, o in buy_orders.items() if di >= o["sig"] + BUY_DEADLINE]:
                buy_orders.pop(ci)
                stats["buy_expired"] += 1

        eq = equity_at(di)
        held = np.where(shares > 0)[0]
        nav_rows.append({"date": d, "equity": eq, "cash": cash, "n_holdings": int(held.size)})
        if held.size:
            px = np.where(close_ok[di, held], close[di, held], last_close[di, held])
            w = shares[held] * px / eq
            lm = np.log(ds["mcap"][di, held])
            pool = np.where(ds["elig"][di])[0]
            okm = np.isfinite(lm)
            if okm.any() and pool.size:
                pw = (w[okm] * lm[okm]).sum() / w[okm].sum()
                mcap_expo.append({"date": d, "port_ln_mcap": float(pw),
                                  "pool_ln_mcap": float(np.nanmean(np.log(ds["mcap"][di, pool])))})
            if di in sig_set:
                for ci, ww in zip(held, w):
                    pos_rows.append({"date": d, "code": codes[ci], "shares": shares[ci], "weight": float(ww)})
        prev_eq = eq

        # 收盘后：信号日生成次日指令
        if di in sig_set and di < oos1:
            idx = np.where(ds["elig"][di] & np.isfinite(score_m[di]))[0]
            if idx.size < MIN_POOL:
                stats["no_signal_dates"] += 1
                continue
            order = sorted(idx, key=lambda c: (-score_m[di, c], codes[c]))
            top = set(order[:TOPK])
            for ci in np.where(shares > 0)[0]:
                if ci in top:
                    pending_sell.discard(ci)
                    sell_first_day.pop(ci, None)
                elif ci not in pending_sell:
                    pending_sell.add(ci)
                    sell_first_day[ci] = di + 1
                    stats["sell_orders"] += 1
            for ci in top:
                if shares[ci] > 0 or ci in buy_orders:
                    continue
                buy_orders[ci] = {"target": eq * TARGET_W, "sig": di, "score": float(score_m[di, ci])}
                stats["buy_orders"] += 1

    nav_df = pd.DataFrame(nav_rows).set_index("date")
    nav_df["nav"] = nav_df["equity"] / INIT_CASH
    # 基准：中证1000 价格指数
    bidx = load_bin_matrix("close", ["SH000852"], load_full_calendar(), dates)[:, 0]
    bser = pd.Series(bidx, index=dates).loc[nav_df.index]
    nav_df["benchmark_nav"] = bser / bser.iloc[0]
    nav_df["buy_ratio"] = pd.Series(buys_ratio, index=dates).loc[nav_df.index]
    held_end = int((shares > 0).sum())
    stuck = [codes[c] for c in np.where(shares > 0)[0] if not close_ok[oos1, c]]

    def seg(start: str) -> dict:
        """从 start 所在日的前一交易日收盘起归一，计算组合指标。"""
        i0 = max(nav_df.index.get_indexer([start])[0] - 1, 0)
        sub = nav_df.iloc[i0:]
        return portfolio_metrics(sub["nav"] / sub["nav"].iloc[0], sub["benchmark_nav"] / sub["benchmark_nav"].iloc[0],
                                 sub["buy_ratio"].iloc[1:])

    p_full = seg(OOS_START)
    p_l2 = seg(L2_SUB_START)
    s_full = signal_metrics(ic_df, dec_df)
    s_l2 = signal_metrics(ic_df[ic_df["date"] >= L2_SUB_START], dec_df[dec_df["date"] >= L2_SUB_START])

    gates = {
        "S1_rank_ic_neutral_mean_ge_0.025": s_full["S1_rank_ic_neutral_mean"] >= 0.025,
        "S2_icir_ge_0.30": s_full["S2_icir_x_sqrt12"] >= 0.30,
        "S3_ic_pos_ratio_ge_0.55": s_full["S3_ic_positive_ratio"] >= 0.55,
        "S4_ls_mean_ge_0.01": s_full["S4_ls_mean_per_period"] >= 0.01,
        "S5_ls_sharpe_ge_0.8": s_full["S5_ls_sharpe_sqrt12"] >= 0.8,
        "P1_annual_excess_ge_0.05": p_full["P1_annual_excess"] >= 0.05,
        "P2_ir_ge_0.50": p_full["P2_info_ratio"] >= 0.50,
        "P3_te_le_0.0775": p_full["P3_tracking_error"] <= 0.0775,
        "P4_sharpe_ge_0.70": p_full["P4_sharpe"] >= 0.70,
        "P5_mdd_le_0.35": p_full["P5_max_drawdown"] <= 0.35,
        "P6_monthly_winrate_ge_0.55": p_full["P6_monthly_excess_winrate"] >= 0.55,
        "P7_turnover_le_2.50": p_full["P7_annual_one_side_turnover"] <= 2.50,
    }
    gates = {k: bool(v) for k, v in gates.items()}
    verdict = "PASS" if all(gates.values()) else "FAIL"

    # D1 分年度
    yr = []
    for y, g in nav_df.groupby(nav_df.index.str[:4]):
        i0 = nav_df.index.get_indexer([g.index[0]])[0]
        base = nav_df.iloc[max(i0 - 1, 0)]
        pr = float(g["nav"].iloc[-1] / base["nav"] - 1)
        br = float(g["benchmark_nav"].iloc[-1] / base["benchmark_nav"] - 1)
        yr.append({"year": y, "port_return": pr, "bench_return": br, "excess_diff": pr - br,
                   "excess_relative": (1 + pr) / (1 + br) - 1})
    yr_df = pd.DataFrame(yr)
    # D3 特征重要性（各次训练 gain 求和后占比）
    gain = np.sum([np.array(m["gain"]) for m in train_meta], axis=0)
    fi = pd.DataFrame({"feature": FEATURES, "gain_sum": gain, "gain_share": gain / gain.sum()}).sort_values(
        "gain_sum", ascending=False)
    me_df = pd.DataFrame(mcap_expo)
    d5 = float((me_df["port_ln_mcap"] - me_df["pool_ln_mcap"]).mean()) if len(me_df) else float("nan")
    d6 = {**stats,
          "buy_unfilled_first_day_ratio": 1 - stats["buy_filled_t1"] / max(stats["buy_orders"], 1),
          "buy_never_filled_ratio": (stats["buy_expired"] + stats["buy_zero_after_cash_scale"]) / max(stats["buy_orders"], 1),
          "sell_unfilled_first_day_ratio": 1 - stats["sell_filled_t1"] / max(stats["sell_orders"], 1)}
    cov = ds["coverage"]
    cov_oos = cov[cov["date"] >= OOS_START]
    cov_sum = {f: {"first_date_cov_gt_0": (cov.loc[cov[f] > 0, "date"].min() if (cov[f] > 0).any() else None),
                   "oos_mean_daily_coverage": float(cov_oos[f].mean())} for f in FEATURES}

    # ---------------- 落盘 ----------------
    nav_df.reset_index().to_csv(OUT_DIR / "nav_daily.csv", index=False)
    pd.DataFrame(trades).to_csv(OUT_DIR / "trades.csv", index=False)
    pd.DataFrame(pos_rows).to_csv(OUT_DIR / "positions_on_signal_dates.csv", index=False)
    ic_df.to_csv(OUT_DIR / "ic_daily.csv", index=False)
    dec_df.to_csv(OUT_DIR / "decile_returns_by_period.csv", index=False)
    yr_df.to_csv(OUT_DIR / "yearly_excess.csv", index=False)
    fi.to_csv(OUT_DIR / "feature_importance_gain.csv", index=False)
    me_df.to_csv(OUT_DIR / "mcap_exposure_daily.csv", index=False)
    pd.DataFrame([{k: v for k, v in m.items() if k != "gain"} for m in train_meta]).to_csv(
        OUT_DIR / "train_log.csv", index=False)

    fwd_after = snapshot_forward()
    fwd_before = json.loads(FORWARD_BEFORE.read_text())
    fwd_ok = fwd_before["root_sha256"] == fwd_after["root_sha256"]
    (OUT_DIR / "forward_check.json").write_text(json.dumps(
        {"before": fwd_before["root_sha256"], "after": fwd_after["root_sha256"], "unchanged": fwd_ok}, indent=2))

    gate = {
        "package": PKG, "paper": "NO", "live": "NO", "forward_unchanged": fwd_ok, "verdict": verdict,
        "tradable": verdict == "PASS", "gates": gates,
        "signal_full": s_full, "signal_l2_sub": s_l2, "portfolio_full": p_full, "portfolio_l2_sub": p_l2,
        "D3_top_feature_share": float(fi["gain_share"].iloc[0]), "D3_top_feature": fi["feature"].iloc[0],
        "D4_industry_exposure": "NA（无 PIT 行业字段，不可计算）",
        "D5_mcap_exposure_ln_vs_pool_mean": d5, "D6_execution": d6,
        "n_signal_dates": len(sig_idx), "n_models": len(train_meta),
        "best_iter_median": float(np.median([m["best_iter"] for m in train_meta])),
        "holdings_at_end": held_end, "stuck_untradable_at_end": stuck,
        "name_missing_member_cells": ds["name_miss_cells"], "feature_coverage": cov_sum,
        "benchmark": "中证1000 价格指数（不含股息，超额可能包含股息遗漏）",
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2, default=float))
    print(json.dumps(gate, ensure_ascii=False, indent=2, default=float))


if __name__ == "__main__":
    sys.exit(main())
