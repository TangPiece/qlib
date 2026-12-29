# -*- coding: utf-8 -*-
"""DeepSeek 冻结规格：Alpha158 / Alpha360 / L2 三分支 LightGBM 融合，周度（n=60, m=5）全成分指数增强。

阶段（--stage）：
  screen —— 在最终验证池（过滤 1–4 后、未应用过滤 5）上按覆盖率筛选 L2 字段；只看覆盖率，不看收益
  build  —— 合格池、标签、Alpha158/Alpha360（Qlib 原生表达式引擎逐股计算）与 L2 特征缓存，含抽样一致性校验
  train  —— 三分支（M1=Alpha158+L2，M2=Alpha360+L2，M3=L2）滚动训练，保存逐行预测
  eval   —— 三分支截面排名融合 → 信号层 S1–S5 → 账本 → P1–P7 → gate.json
  all    —— build + train + eval（最终验证只允许运行一次）
开发集：PIT 中证1000，基准 中证1000 价格指数；最终验证：PIT 全A 剔除当日沪深300/中证500/中证1000 成分，自建基准。
Paper=NO，Live=NO。不改 EP Forward。
"""

from __future__ import annotations

import argparse
import json
import math
import resource
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deepseek_csi1000_lgbm_n20m20_v1 as v1  # noqa: E402
import deepseek_csi1000_lgbm_n20m20_v2 as v2  # noqa: E402
import deepseek_csi1000_lgbm_n20m20_v3 as v3  # noqa: E402
import deepseek_csi500_holdout_2013_2016_v1 as hold  # noqa: E402

PKG = "DeepSeek_A158_A360_L2_Weekly_v1"
PKG_DIR = Path(__file__).resolve().parent / "factor_lab_output" / PKG
CACHE_ROOT = PKG_DIR / "_cache"
SPEC_VERSION = "DeepSeek_A158_A360_L2_Weekly_v1 FROZEN_SPEC + Q1–Q6 + L2 变换分类冻结"
FWD_BEFORE = Path("/tmp/forward_sha256_before_a158_a360_l2.json")  # 首次 build 前的 EP Forward 哈希快照

LOAD_START = "2016-08-01"   # 流动性 20 日回看所需；L2 自 2017-01-03 起，Alpha 回看由 Qlib 引擎自行向前扩展
TRAIN_START = "2017-01-03"  # 训练样本起点（L2 可用起点）
FIRST_GRID = "2017-12-29"   # 调仓网格锚点：此后每 5 个交易日一个候选信号日
DATA_END = "2026-11-12"     # 只读取截至该日的数据
SCREEN_START = "2018-01-02"  # L2 字段筛选区间起点
AMOUNT_MIN = 3e7
LISTING_MIN, LIQ_WIN, LIQ_MINV = 250, 20, 15
MIN_POOL = 200
L2_MIN_FIELDS, L2_ROLL, L2_MINP = 30, 5, 3
L2_COV_ALL, L2_COV_YEAR = 0.70, 0.30
M_H, REBAL, RETRAIN, EXIT_OFF = 5, 5, 20, 6
MIN_TRAIN_DAYS, VAL_FRAC, GAP = 500, 0.10, 5
CASH_TARGET = 0.02
N_THREADS = 8
LGB_PARAMS = dict(n_estimators=1500, learning_rate=0.03, num_leaves=31, max_depth=6, min_child_samples=200,
                  subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_alpha=0.1, reg_lambda=1.0,
                  random_state=20250101, n_jobs=N_THREADS, deterministic=True, force_row_wise=True, verbose=-1)
EARLY_STOP = 100
FEE_BUY = v1.COMM + v1.TRANSFER
BRANCHES = {"M1": ["a158", "l2"], "M2": ["a360", "l2"], "M3": ["l2"]}

MODES = {
    # Q7 冻结：最终验证自建基准用后复权收盘（含股息全收益）；开发集主基准为不含股息的价格指数，仅作参考
    "dev": dict(bench="SH000852", bench_name="中证1000 价格指数（不含股息，与组合含分红口径不一致，仅作参考）"),
    "final": dict(bench="SELF", bench_name="自建合格池自由流通市值加权全收益基准（含股息，非官方指数）"),
}


def load_intervals(pool: str, end: str) -> dict[str, list[tuple[str, str]]]:
    """读取 PIT 区间文件（成分或上市区间），只保留 end 前开始的区间并把终点截断到 end。"""
    out: dict[str, list[tuple[str, str]]] = {}
    for line in (v1.QLIB_ROOT / "instruments" / f"{pool}.txt").read_text().splitlines():
        p = line.strip().split("\t")
        if len(p) >= 3 and p[1] <= end:
            out.setdefault(p[0].upper(), []).append((p[1], min(p[2], end)))
    return out


def member_matrix(intervals: dict, codes: list[str], dates: list[str]) -> np.ndarray:
    """区间 → (日期 × 代码) 布尔成员矩阵。"""
    code_pos = {c: i for i, c in enumerate(codes)}
    d_arr = np.array(dates)
    m = np.zeros((len(dates), len(codes)), dtype=bool)
    for code, spans in intervals.items():
        ci = code_pos.get(code)
        if ci is None:
            continue
        for s, e in spans:
            m[(d_arr >= s) & (d_arr <= e), ci] = True
    return m


def l2_all_fields() -> list[str]:
    """Qlib 特征目录中的全部 L2 日频字段名（以任一含 L2 的股票目录为准）。"""
    return sorted(p.name.replace(".day.bin", "") for p in (v1.QLIB_ROOT / "features" / "sh600000").glob("l2_*.day.bin"))


def build_universe(mode: str) -> dict:
    """构建过滤 1–4 后的基础合格矩阵（成员、上市≥250 日、非 ST、未停牌、20 日有效日均成交额≥3000 万、市值可得）。

    dev：PIT 中证1000 成分；final：PIT 全A（上市区间）剔除当日沪深300/中证500/中证1000 成分。
    北交所股票在原始日线面板中无数据（无收盘价），等同不合格，此处直接不纳入代码表。
    """
    full_cal = v1.load_full_calendar()
    dates = [d for d in full_cal if LOAD_START <= d <= DATA_END]
    date_pos = {d: i for i, d in enumerate(dates)}
    if mode == "dev":
        base_iv = load_intervals("csi1000", DATA_END)
    else:
        base_iv = load_intervals("all", DATA_END)
    codes = sorted(c for c, sp in base_iv.items() if not c.startswith("BJ") and any(e >= LOAD_START for _, e in sp))
    member = member_matrix(base_iv, codes, dates)
    if mode == "final":
        for pool in ["csi300", "csi500", "csi1000"]:
            member &= ~member_matrix(load_intervals(pool, DATA_END), codes, dates)
    code_pos = {c: i for i, c in enumerate(codes)}
    n_d, n_c = len(dates), len(codes)
    print(f"[universe] mode={mode} dates={n_d} codes={n_c}", flush=True)

    panel = v1.load_panel(dates, codes)
    tm = lambda col, fill=np.nan: v1.to_matrix(panel, col, date_pos, code_pos, fill)  # noqa: E731
    open_, close, amount = tm("开盘价"), tm("收盘价"), tm("成交额(元)")
    suspend = tm("停牌标记", 1.0)
    suspend = np.where(np.isfinite(suspend), suspend, 1.0)
    factor, mcap, lu, ld = tm("复权因子(后)"), tm("总市值(元)"), tm("涨停价"), tm("跌停价")
    ipo = pd.to_datetime(panel.dropna(subset=["首发上市日"]).groupby("qlib_code")["首发上市日"].first(),
                         errors="coerce").dt.strftime("%Y-%m-%d")
    full_arr = np.array(full_cal)
    ipo_gi = np.full(n_c, np.nan)
    for c, d in ipo.items():
        if isinstance(d, str) and c in code_pos:
            ipo_gi[code_pos[c]] = np.searchsorted(full_arr, d)
    listed_days = np.searchsorted(full_arr, np.array(dates))[:, None] - ipo_gi[None, :]
    st, _ = v1.build_st_matrix(codes, dates)
    valid = (suspend == 0) & (close > 0) & (factor > 0)
    amt_v = np.where(valid & np.isfinite(amount), amount, np.nan)
    liq = v1.rolling_mean(amt_v, LIQ_WIN, LIQ_MINV)
    cap_mask, extra = hold.mask_fn(panel, date_pos, code_pos)
    del panel
    elig_base = (member & (listed_days >= LISTING_MIN) & (~st) & valid & np.isfinite(liq) & (liq >= AMOUNT_MIN)
                 & cap_mask)
    cap_for_z = np.where(np.isfinite(mcap) & (mcap > 0), mcap, extra["fmcap"])
    return dict(full_cal=full_cal, dates=dates, date_pos=date_pos, codes=codes, member=member, open_=open_,
                close=close, suspend=suspend, factor=factor, mcap=mcap, cap_for_z=cap_for_z, ffm=extra["ffmcap"],
                limit_up=lu, limit_down=ld, valid=valid, elig_base=elig_base)


# ============================ screen ============================

def stage_screen() -> None:
    """在最终验证池（过滤 1–4）2018-01-02—2026-11-12 的“股票-日有收盘价”行上计算 L2 字段覆盖率并筛选。"""
    out = PKG_DIR / "l2_screen.json"
    if out.exists():
        raise SystemExit("L2 字段筛选已完成，冻结不重跑")
    PKG_DIR.mkdir(parents=True, exist_ok=True)
    U = build_universe("final")
    dates, codes = U["dates"], U["codes"]
    d_arr = np.array(dates)
    rows = U["elig_base"] & (d_arr >= SCREEN_START)[:, None]
    years = sorted({d[:4] for d in dates if d >= SCREEN_START})
    yr_rows = {y: rows & (np.char.startswith(d_arr, y))[:, None] for y in years}
    recs = []
    for j, f in enumerate(l2_all_fields()):
        m = v1.load_bin_matrix(f, codes, U["full_cal"], dates)
        fin = np.isfinite(m)
        rec = {"field": f, "coverage_all": float(fin[rows].mean())}
        for y in years:
            rec[f"cov_{y}"] = float(fin[yr_rows[y]].mean())
        # 取值分布仅用于确定 ln(1+x) 变换类别（是否存在负值），不涉及收益
        v = m[rows & fin]
        rec.update({"frac_negative": float((v < 0).mean()) if v.size else float("nan"),
                    "min": float(v.min()) if v.size else float("nan"),
                    "p50": float(np.median(v)) if v.size else float("nan"),
                    "max": float(v.max()) if v.size else float("nan")})
        rec["keep"] = bool(rec["coverage_all"] >= L2_COV_ALL and all(rec[f"cov_{y}"] >= L2_COV_YEAR for y in years))
        recs.append(rec)
        print(f"[screen] {j + 1:3d} {f} cov={rec['coverage_all']:.3f} keep={rec['keep']}", flush=True)
    df = pd.DataFrame(recs)
    df.to_csv(PKG_DIR / "l2_screen_coverage.csv", index=False)
    out.write_text(json.dumps({
        "pool": "final（全A 剔除沪深300/中证500/中证1000，过滤 1–4，未应用过滤 5）",
        "window": [SCREEN_START, DATA_END], "rule": "全区间覆盖率≥70% 且 2018—2026 每年≥30%",
        "n_rows": int(rows.sum()), "kept": df.loc[df["keep"], "field"].tolist(),
        "dropped": df.loc[~df["keep"], "field"].tolist(),
    }, ensure_ascii=False, indent=2))
    print(f"[screen] kept={int(df['keep'].sum())} dropped={int((~df['keep']).sum())} rows={int(rows.sum())}")


# ============================ build ============================

def l2_transform(m: np.ndarray, cls: str) -> np.ndarray:
    """L2 原始值变换：log1p=ln(1+x)（非负金额/量/笔数）；slog1p=sign(x)·ln(1+|x|)（可为负的金额/量/笔数差）；raw=原值。"""
    if cls == "log1p":
        return np.log1p(np.where(m >= 0, m, np.nan))
    if cls == "slog1p":
        return np.sign(m) * np.log1p(np.abs(m))
    return m


def cs_alpha(x: np.ndarray) -> np.ndarray:
    """Alpha 特征单日截面处理：非有限值视为缺失 → 同日合格池中位数填充 → 1%/99% 缩尾 → z-score（ddof=0）。

    整列缺失或零方差的列置 0。
    """
    x = x.astype(np.float64)
    x[~np.isfinite(x)] = np.nan
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            med = np.nanmedian(x, axis=0)
    bad = ~np.isfinite(med)
    r, c = np.where(np.isnan(x))
    x[r, c] = med[c]
    x[:, bad] = 0.0
    lo, hi = np.quantile(x, [0.01, 0.99], axis=0)
    x = np.clip(x, lo, hi)
    sd = x.std(axis=0)
    z = (x - x.mean(axis=0)) / np.where(sd > 1e-12, sd, 1.0)
    z[:, (sd <= 1e-12) | bad] = 0.0
    return z.astype(np.float32)


def cs_l2(x: np.ndarray, lncap: np.ndarray) -> np.ndarray:
    """L2 特征单日截面处理：中位数填充 → 1%/99% 缩尾 → 对 ln(总市值) OLS 取残差 → ddof=0 标准化。"""
    x = x.astype(np.float64)
    x[~np.isfinite(x)] = np.nan
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        med = np.nanmedian(x, axis=0)
    bad = ~np.isfinite(med)
    r, c = np.where(np.isnan(x))
    x[r, c] = med[c]
    x[:, bad] = 0.0
    lo, hi = np.quantile(x, [0.01, 0.99], axis=0)
    x = np.clip(x, lo, hi)
    A = np.column_stack([np.ones_like(lncap), lncap])
    beta, *_ = np.linalg.lstsq(A, x, rcond=None)
    res = x - A @ beta
    sd = res.std(axis=0)
    z = (res - res.mean(axis=0)) / np.where(sd > 1e-12, sd, 1.0)
    z[:, (sd <= 1e-12) | bad] = 0.0
    return z.astype(np.float32)


def alpha_fields(kind: str) -> tuple[list[str], list[str]]:
    """Qlib 原生 Alpha158 / Alpha360 表达式与列名。"""
    from qlib.contrib.data.loader import Alpha158DL, Alpha360DL
    return Alpha158DL.get_feature_config() if kind == "a158" else Alpha360DL.get_feature_config()


def _qlib_init() -> None:
    """子进程内初始化 Qlib（单进程表达式引擎，kernels=1，避免 macOS spawn 子进程反复创建）。"""
    import logging
    import qlib
    qlib.init(provider_uri=str(v1.QLIB_ROOT), region="cn", kernels=1, logging_level=logging.WARNING)


AW: dict = {}  # Alpha 分片计算的共享上下文（代码表、日期、样本行号矩阵、memmap 路径）


def _alpha_task(chunk: list[str]) -> int:
    """对一批股票用 Qlib 原生表达式计算 Alpha 特征，并写入共享 memmap 的对应样本行。"""
    from qlib.data import D
    fields, _ = alpha_fields(AW["kind"])
    df = D.features(chunk, fields, start_time=AW["start"], end_time=DATA_END, freq="day")
    if df.empty:
        return 0
    inst = df.index.get_level_values(0).str.upper()
    dt = df.index.get_level_values(1).strftime("%Y-%m-%d")
    ci = pd.Index(AW["codes"]).get_indexer(inst)
    di = pd.Index(AW["dates"]).get_indexer(dt)
    ok = (ci >= 0) & (di >= 0)
    p = np.full(len(df), -1, dtype=np.int64)
    p[ok] = AW["pos"][di[ok], ci[ok]]
    keep = p >= 0
    mm = np.load(AW["path"], mmap_mode="r+")
    mm[p[keep]] = df.to_numpy(dtype=np.float32)[keep]
    mm.flush()
    return int(keep.sum())


def alpha_check(kind: str, mm: np.ndarray, rd: np.ndarray, rc: np.ndarray, dates: list[str], codes: list[str],
                n_points: int = 1000) -> dict:
    """Q3 抽样校验：随机抽 n_points 个“股票-日-特征”格点，用 Qlib 原生引擎以不同起始日单独重算，比较最大绝对误差。"""
    from qlib.data import D
    _qlib_init()
    fields, names = alpha_fields(kind)
    rng = np.random.default_rng(20250101 + (0 if kind == "a158" else 1))
    rows = rng.integers(0, len(rd), n_points)
    cols = rng.integers(0, len(fields), n_points)
    errs, nan_mismatch, both_nan = [], 0, 0
    by_code: dict[int, list[int]] = {}
    for k, r in enumerate(rows):
        by_code.setdefault(int(rc[r]), []).append(k)
    for ci, ks in by_code.items():
        need = sorted({int(cols[k]) for k in ks})
        df = D.features([codes[ci]], [fields[j] for j in need], start_time="2016-01-04", end_time=DATA_END, freq="day")
        df.index = df.index.get_level_values(1).strftime("%Y-%m-%d")
        for k in ks:
            d = dates[rd[rows[k]]]
            native = float(df.at[d, fields[cols[k]]]) if d in df.index else float("nan")
            stored = float(mm[rows[k], cols[k]])
            if np.isnan(native) and np.isnan(stored):
                both_nan += 1
            elif np.isnan(native) or np.isnan(stored):
                nan_mismatch += 1
            else:
                errs.append(abs(native - stored))
    mx = float(max(errs)) if errs else 0.0
    return {"kind": kind, "n_points": n_points, "n_compared_finite": len(errs), "both_nan": both_nan,
            "nan_mismatch": nan_mismatch, "max_abs_err": mx, "pass": bool(mx < 1e-8 and nan_mismatch == 0),
            "recompute_start": "2016-01-04（与缓存计算起点不同）"}


def stage_build(mode: str) -> None:
    """构建模式缓存：合格池（含过滤 5）、样本行、标签、L2/Alpha158/Alpha360 处理后特征与账本所需矩阵。"""
    cdir = CACHE_ROOT / mode
    if (cdir / "meta.json").exists():
        print(f"[build] {mode} 缓存已存在，跳过", flush=True)
        return
    cdir.mkdir(parents=True, exist_ok=True)
    if not FWD_BEFORE.exists():
        FWD_BEFORE.write_text(json.dumps(v1.snapshot_forward()))
    t0 = time.time()
    scr = json.loads((PKG_DIR / "l2_screen.json").read_text())
    fields = scr["kept"]
    tf = json.loads((PKG_DIR / "l2_transform.json").read_text())["class"]
    U = build_universe(mode)
    dates, codes, date_pos = U["dates"], U["codes"], U["date_pos"]
    n_d, n_c, nf = len(dates), len(codes), len(fields)

    # ---- L2：变换 → 5 日滚动均值（有效观测≥3）→ 有效字段数 ----
    tmp_path = cdir / "_l2_rolled.npy"
    tmp = np.lib.format.open_memmap(tmp_path, mode="w+", dtype=np.float32, shape=(nf, n_d, n_c))
    cnt = np.zeros((n_d, n_c), dtype=np.int16)
    for j, f in enumerate(fields):
        m = l2_transform(v1.load_bin_matrix(f, codes, U["full_cal"], dates), tf[f])
        r = v1.rolling_mean(m, L2_ROLL, L2_MINP)
        tmp[j] = r.astype(np.float32)
        cnt += np.isfinite(r).astype(np.int16)
        if (j + 1) % 10 == 0:
            print(f"[build] L2 {j + 1}/{nf}", flush=True)
    tmp.flush()
    elig = U["elig_base"].copy()
    if mode == "final":
        elig &= cnt >= L2_MIN_FIELDS  # 过滤 5：仅最终验证池
    c_start = next(i for i, d in enumerate(dates) if d >= TRAIN_START)

    # ---- 样本行（按日期再按代码排序，日内连续）----
    row_start = np.zeros(n_d + 1, dtype=np.int64)
    rd_l, rc_l, tot = [], [], 0
    for di in range(n_d):
        row_start[di] = tot
        if di >= c_start:
            idx = np.where(elig[di])[0]
            rd_l.append(np.full(idx.size, di, dtype=np.int32))
            rc_l.append(idx.astype(np.int32))
            tot += idx.size
    row_start[n_d] = tot
    rd, rc = np.concatenate(rd_l), np.concatenate(rc_l)
    n_rows = int(tot)
    pos = np.full((n_d, n_c), -1, dtype=np.int64)
    pos[rd, rc] = np.arange(n_rows)
    pool_n = np.diff(row_start)
    print(f"[build] rows={n_rows} pool_mean(2018+)={pool_n[date_pos[SCREEN_START]:].mean():.1f}", flush=True)

    # ---- 标签：T+1 开盘 → T+6 开盘（后复权），同日合格池内百分位排名 ----
    adj_open = np.where(U["valid"] & (U["open_"] > 0), U["open_"] * U["factor"], np.nan)
    fwd = np.full((n_d, n_c), np.nan)
    fwd[: n_d - EXIT_OFF] = adj_open[EXIT_OFF:] / adj_open[1: n_d - EXIT_OFF + 1] - 1.0
    lab = pd.Series(fwd[rd, rc]).groupby(rd).rank(pct=True).to_numpy().astype(np.float32)

    # ---- L2 处理后特征 ----
    lncap = np.log(U["cap_for_z"][rd, rc])
    L2 = np.lib.format.open_memmap(cdir / "l2.npy", mode="w+", dtype=np.float32, shape=(n_rows, nf))
    for j in range(nf):
        L2[:, j] = tmp[j][rd, rc]
    for di in range(c_start, n_d):
        s, e = row_start[di], row_start[di + 1]
        if e > s:
            L2[s:e] = cs_l2(np.asarray(L2[s:e]), lncap[s:e])
    L2.flush()
    del tmp
    tmp_path.unlink()
    print(f"[build] L2 done {time.time() - t0:.0f}s", flush=True)

    # ---- Alpha158 / Alpha360：Qlib 原生表达式逐股计算 → 抽样一致性校验 → 截面处理 ----
    checks = {}
    used_codes = [codes[c] for c in np.unique(rc)]
    for kind in ["a158", "a360"]:
        fl, names = alpha_fields(kind)
        path = cdir / f"{kind}.npy"
        mm = np.lib.format.open_memmap(path, mode="w+", dtype=np.float32, shape=(n_rows, len(fl)))
        for s in range(0, n_rows, 500000):
            mm[s: s + 500000] = np.nan
        mm.flush()
        del mm
        AW.update(kind=kind, start=dates[c_start], codes=codes, dates=dates, pos=pos, path=str(path))
        chunks = [used_codes[i: i + 40] for i in range(0, len(used_codes), 40)]
        written = 0
        # 冻结口径：单进程引擎、按股票分片顺序执行，不并行多进程
        _qlib_init()
        for k, ch in enumerate(chunks):
            written += _alpha_task(ch)
            if (k + 1) % 20 == 0:
                print(f"[build] {kind} chunk {k + 1}/{len(chunks)} {time.time() - t0:.0f}s", flush=True)
        mm = np.load(path, mmap_mode="r+")
        checks[kind] = alpha_check(kind, mm, rd, rc, dates, codes)
        checks[kind]["rows_written"] = written
        print(f"[build] {kind} check {checks[kind]}", flush=True)
        for di in range(c_start, n_d):
            s, e = row_start[di], row_start[di + 1]
            if e > s:
                mm[s:e] = cs_alpha(np.asarray(mm[s:e]))
        mm.flush()
        del mm
        print(f"[build] {kind} done {time.time() - t0:.0f}s", flush=True)
    (cdir / "alpha_check.json").write_text(json.dumps(checks, ensure_ascii=False, indent=2))
    if not all(c["pass"] for c in checks.values()):
        raise SystemExit(f"Alpha 抽样校验未通过：{checks}")

    np.save(cdir / "rd.npy", rd)
    np.save(cdir / "rc.npy", rc)
    np.save(cdir / "row_start.npy", row_start)
    np.save(cdir / "lab.npy", lab)
    np.save(cdir / "fwd.npy", fwd.astype(np.float32))
    np.savez(cdir / "mats.npz", open_=U["open_"], close=U["close"], suspend=U["suspend"], factor=U["factor"],
             mcap=U["mcap"], cap_for_z=U["cap_for_z"], ffm=U["ffm"], limit_up=U["limit_up"],
             limit_down=U["limit_down"], elig=elig, elig_base=U["elig_base"], l2_cnt=cnt)
    meta = {"mode": mode, "dates": dates, "codes": codes, "c_start": c_start, "n_rows": n_rows,
            "l2_fields": fields, "a158_names": alpha_fields("a158")[1], "a360_names": alpha_fields("a360")[1],
            "build_seconds": time.time() - t0, "built_at": datetime.now().isoformat(timespec="seconds")}
    (cdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False))
    print(f"[build] {mode} 完成 {time.time() - t0:.0f}s", flush=True)


# ============================ train ============================

def load_cache(mode: str) -> dict:
    """读取模式缓存（特征为只读 memmap）。"""
    cdir = CACHE_ROOT / mode
    meta = json.loads((cdir / "meta.json").read_text())
    C = dict(meta=meta, cdir=cdir, rd=np.load(cdir / "rd.npy"), rc=np.load(cdir / "rc.npy"),
             row_start=np.load(cdir / "row_start.npy"), lab=np.load(cdir / "lab.npy"))
    for k in ["a158", "a360", "l2"]:
        C[k] = np.load(cdir / f"{k}.npy", mmap_mode="r")
    return C


def schedule(meta: dict, row_start: np.ndarray) -> tuple[int, list[int], list[int]]:
    """Q1：首个可行信号日 = 网格（2017-12-29 起每 5 日）上首个满足 训练可用交易日≥500 且 合格池≥200 的日子。

    返回 (s0, 信号日列表, 重训日列表)；最后信号日满足 T+6 ≤ 截止日；重训自 s0 起每 20 个交易日。
    """
    dates, c_start = meta["dates"], meta["c_start"]
    pool_n = np.diff(row_start)
    oos1 = len(dates) - 1
    g0 = dates.index(FIRST_GRID)
    grid = list(range(g0, oos1 - EXIT_OFF + 1, REBAL))
    s0 = next(g for g in grid if g - c_start + 1 >= MIN_TRAIN_DAYS and pool_n[g] >= MIN_POOL)
    sig = [g for g in grid if g >= s0]
    return s0, sig, list(range(s0, sig[-1] + 1, RETRAIN))


def branch_names(meta: dict, br: str) -> list[str]:
    """分支特征列名（Alpha 原生列名 + L2 字段名）。"""
    names = []
    for src in BRANCHES[br]:
        names += meta["a158_names"] if src == "a158" else meta["a360_names"] if src == "a360" else meta["l2_fields"]
    return names


def stage_train(mode: str, tw: int) -> None:
    """三分支依次滚动训练：窗口 tw 日（≥500）、每 20 日重训、验证集为末 10% 交易日并隔 5 日；预测 [重训日, 下一重训日)。"""
    import lightgbm as lgb
    C = load_cache(mode)
    meta, row_start, lab, rd = C["meta"], C["row_start"], C["lab"], C["rd"]
    dates, c_start = meta["dates"], meta["c_start"]
    n_d = len(dates)
    pool_n = np.diff(row_start)
    s0, sig, train_idx = schedule(meta, row_start)
    print(f"[train] {mode} tw={tw} s0={dates[s0]} models/branch={len(train_idx)}", flush=True)

    def take(days: list[int]) -> np.ndarray:
        """若干交易日对应的样本行号（行按日期连续存放）。"""
        return np.concatenate([np.arange(row_start[d], row_start[d + 1]) for d in days]) if days else np.array([], int)

    for br, srcs in BRANCHES.items():
        out_p = C["cdir"] / f"pred_{br}_tw{tw}.npy"
        if out_p.exists():
            print(f"[train] {br} 已存在，跳过", flush=True)
            continue
        pred = np.full(len(rd), np.nan, dtype=np.float32)
        logs, tb = [], time.time()
        for k, tau in enumerate(train_idx):
            nxt = train_idx[k + 1] if k + 1 < len(train_idx) else n_d
            lo = max(tau - (tw - 1), c_start)
            hi = tau - EXIT_OFF  # 样本日 Ts 需满足 Ts+6 ≤ 重训日
            if tau - lo + 1 < MIN_TRAIN_DAYS:
                logs.append({"k": k, "tau": dates[tau], "skipped": True})
                continue
            tm0 = time.time()
            cand = [d for d in range(lo, hi + 1) if pool_n[d] >= MIN_POOL]
            n_val = max(1, int(math.ceil(VAL_FRAC * len(cand))))
            val_d = cand[-n_val:]
            tr_d = [d for d in cand if d < val_d[0] - GAP]
            itr, iva = take(tr_d), take(val_d)
            itr, iva = itr[np.isfinite(lab[itr])], iva[np.isfinite(lab[iva])]
            Xtr = np.hstack([C[s][itr] for s in srcs])
            Xva = np.hstack([C[s][iva] for s in srcs])
            model = lgb.LGBMRegressor(**LGB_PARAMS)
            model.fit(Xtr, lab[itr], eval_set=[(Xva, lab[iva])],
                      callbacks=[lgb.early_stopping(EARLY_STOP, verbose=False)])
            del Xtr, Xva
            ip = np.arange(row_start[tau], row_start[nxt])
            if ip.size:
                pred[ip] = model.predict(np.hstack([C[s][ip] for s in srcs]),
                                         num_iteration=model.best_iteration_).astype(np.float32)
            logs.append({"k": k, "tau": dates[tau], "skipped": False, "best_iter": int(model.best_iteration_ or 0),
                         "n_train": int(itr.size), "n_val": int(iva.size), "train_first": dates[tr_d[0]],
                         "train_last": dates[tr_d[-1]], "val_first": dates[val_d[0]], "val_last": dates[val_d[-1]],
                         "window_days": int(tau - lo + 1), "seconds": round(time.time() - tm0, 1),
                         "gain": model.booster_.feature_importance(importance_type="gain").tolist()})
            print(f"[train] {br} {k + 1}/{len(train_idx)} {dates[tau]} it={logs[-1]['best_iter']} "
                  f"n={itr.size} {logs[-1]['seconds']}s", flush=True)
        np.save(out_p, pred)
        (C["cdir"] / f"trainlog_{br}_tw{tw}.json").write_text(json.dumps({
            "branch": br, "train_window": tw, "seconds_total": round(time.time() - tb, 1),
            "threads": N_THREADS, "deterministic": True, "force_row_wise": True,
            "maxrss_gb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e9, "logs": logs}, ensure_ascii=False))
        print(f"[train] {br} 完成 {time.time() - tb:.0f}s", flush=True)


# ============================ eval ============================

def to_mat(vec: np.ndarray, rd: np.ndarray, rc: np.ndarray, shape: tuple) -> np.ndarray:
    """样本行向量 → (日期 × 代码) 矩阵，非样本格为 NaN。"""
    m = np.full(shape, np.nan)
    m[rd, rc] = vec
    return m


def signal_layer(score_m: np.ndarray, fwd: np.ndarray, elig: np.ndarray, lncap_m: np.ndarray, s0: int,
                 last_sig_day: int, sig_idx: list[int], dates: list[str]) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """信号层 S1–S5：每日（s0..最后可实现日）ln 总市值中性化 RankIC；调仓日十分组 G10−G1（T+1 开盘→T+6 开盘，扣费前）。"""
    ic_rows = []
    for di in range(s0, last_sig_day + 1):
        idx = np.where(elig[di] & np.isfinite(score_m[di]))[0]
        if idx.size < MIN_POOL:
            continue
        s, fr, lm = score_m[di, idx], fwd[di, idx], lncap_m[di, idx]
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
        if idx.size < MIN_POOL:
            continue
        grp = pd.qcut(pd.Series(score_m[di, idx]).rank(method="first"), 10, labels=False).to_numpy()
        gm = pd.Series(fwd[di, idx]).groupby(grp).mean()
        dec_rows.append({"date": dates[di], **{f"G{i + 1}": float(gm.get(i, np.nan)) for i in range(10)},
                         "G10_minus_G1": float(gm.get(9, np.nan) - gm.get(0, np.nan))})
    dec_df = pd.DataFrame(dec_rows)
    v_ic = ic_df["rank_ic_neutral"].dropna().to_numpy()
    ls = dec_df["G10_minus_G1"].dropna().to_numpy()
    af = math.sqrt(252.0 / M_H)
    s = {"S1_rank_ic_neutral_mean": float(v_ic.mean()),
         "S2_icir_x_sqrt_252_5": float(v_ic.mean() / v_ic.std(ddof=1) * af),
         "S3_ic_positive_ratio": float(np.mean(v_ic > 0)),
         "S4_ls_mean_per_period": float(ls.mean()),
         "S5_ls_sharpe_sqrt_252_5": float(ls.mean() / ls.std(ddof=1) * af),
         "S5_ls_sharpe_sqrt52_ref": float(ls.mean() / ls.std(ddof=1) * math.sqrt(52)),
         "ic_days": int(v_ic.size), "ls_periods": int(ls.size), "rank_ic_raw_mean": float(ic_df["rank_ic_raw"].mean())}
    return s, ic_df, dec_df


def self_benchmark(mats: dict, s0: int, oos1: int, adjusted: bool) -> np.ndarray:
    """自建基准日净值：t 日收益 = Σ 前一日合格池自由流通市值权重 × 个股 t 日收益；停牌沿用最近有效收盘（收益 0）。"""
    close, factor, suspend = mats["close"], mats["factor"], mats["suspend"]
    ok = (suspend == 0) & (close > 0) & (factor > 0)
    px = np.where(ok, close * factor if adjusted else close, np.nan)
    px_ff = pd.DataFrame(px).ffill().to_numpy()
    elig, ffm = mats["elig"], mats["ffm"]
    nav = np.ones(oos1 - s0 + 1)
    for t in range(s0 + 1, oos1 + 1):
        idx = np.where(elig[t - 1] & np.isfinite(ffm[t - 1]) & np.isfinite(px_ff[t - 1]))[0]
        w = ffm[t - 1, idx] / ffm[t - 1, idx].sum()
        r = px_ff[t, idx] / px_ff[t - 1, idx] - 1.0
        nav[t - s0] = nav[t - s0 - 1] * (1.0 + float(np.nansum(w * r)))
    return nav


def stage_eval(mode: str, rnd: int, wts: list[float], lam: float, dz: float, tw: int, bench_adjusted: bool,
               d16: str) -> None:
    """融合 → 信号层 → 账本（无买入预算、死区仅对已有持仓、现金>2% 再投资）→ 指标 → gate.json。"""
    tag = "final" if mode == "final" else f"dev_r{rnd}"
    out = PKG_DIR / tag
    if mode == "final" and (out / "gate.json").exists():
        raise SystemExit("最终验证只允许运行一次，已存在结果")
    out.mkdir(parents=True, exist_ok=True)
    started = datetime.now().isoformat(timespec="seconds")
    C = load_cache(mode)
    meta, rd, rc, row_start = C["meta"], C["rd"], C["rc"], C["row_start"]
    dates, codes = meta["dates"], meta["codes"]
    n_d, n_c = len(dates), len(codes)
    mats = dict(np.load(C["cdir"] / "mats.npz"))
    elig, ffm, mcap, cap_for_z = mats["elig"], mats["ffm"], mats["mcap"], mats["cap_for_z"]
    fwd = np.load(C["cdir"] / "fwd.npy").astype(np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        lncap_m = np.log(cap_for_z)
    s0, sig_idx, train_idx = schedule(meta, row_start)
    oos1 = n_d - 1
    last_sig_day = oos1 - EXIT_OFF
    params = {"fusion_weights": wts, "lambda": lam, "deadzone": dz, "train_window": tw}

    # ---- 三分支截面百分位排名 → 融合 ----
    ranks = {}
    for br in BRANCHES:
        p = np.load(C["cdir"] / f"pred_{br}_tw{tw}.npy").astype(np.float64)
        ranks[br] = pd.Series(p).groupby(rd).rank(pct=True).to_numpy()
    fused = wts[0] * ranks["M1"] + wts[1] * ranks["M2"] + wts[2] * ranks["M3"]
    score_m = to_mat(fused, rd, rc, (n_d, n_c))
    s_full, ic_df, dec_df = signal_layer(score_m, fwd, elig, lncap_m, s0, last_sig_day, sig_idx, dates)
    d2 = {"fused": s_full}
    for br in BRANCHES:
        d2[br] = signal_layer(to_mat(ranks[br], rd, rc, (n_d, n_c)), fwd, elig, lncap_m, s0, last_sig_day,
                              sig_idx, dates)[0]
    print(f"[eval] signal S1={s_full['S1_rank_ic_neutral_mean']:.4f} S4={s_full['S4_ls_mean_per_period']:.4%}",
          flush=True)

    # ---------------- 账本 ----------------
    open_, close, suspend = mats["open_"], mats["close"], mats["suspend"]
    lu, ld = mats["limit_up"], mats["limit_down"]
    fac_ff = pd.DataFrame(np.where(mats["factor"] > 0, mats["factor"], np.nan)).ffill().to_numpy()
    close_ok = (suspend == 0) & (close > 0)
    last_close = pd.DataFrame(np.where(close_ok, close, np.nan)).ffill().to_numpy()
    sig_set = set(sig_idx)
    cash = v1.INIT_CASH
    shares = np.zeros(n_c)
    forced_sell: set[int] = set()
    forced_first: dict[int, int] = {}
    period: dict | None = None
    trades, nav_rows, per_rows, as_rows, mcap_expo, reinv_rows, d11, period_buy = [], [], [], [], [], [], [], []
    buys_ratio = np.zeros(n_d)
    st = {k: 0 for k in ["new_build", "adj_trade", "deadzone_skip", "forced_sell_orders", "forced_sell_t1",
                         "forced_sell_delayed", "forced_sell_cancelled", "rebal_buy_filled", "rebal_sell_filled",
                         "untradable_skip", "lot_zero_skip", "cash_scaled_periods", "no_signal_dates", "ca_skip",
                         "reinvest_trigger_periods", "reinvest_no_gap_periods"]}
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
            # 除权除息：按后复权因子比例调整持股数
            for ci in np.where(shares > 0)[0]:
                f0, f1 = fac_ff[di - 1, ci], fac_ff[di, ci]
                if np.isfinite(f0) and np.isfinite(f1) and f0 > 0:
                    shares[ci] *= f1 / f0
                else:
                    st["ca_skip"] += 1
            # 非合格强制清仓：跌停/停牌顺延至每个交易日继续尝试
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
                # 现金再投资：只分配给被死区跳过的低配持仓（可交易者），按剩余缺口比例、单只上限为缺口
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
                # 不设买入预算：买单总额超可用现金时全部买单按比例缩减一次 → 整手向下取整
                need = tot * (1 + FEE_BUY)
                kc = min(1.0, cash / need) if need > 0 else 1.0
                if kc < 1.0:
                    st["cash_scaled_periods"] += 1
                bought = {"new": 0.0, "adj": 0.0, "reinvest": 0.0}
                for ci, a in amt.items():
                    px = open_[di, ci] * (1 + v1.SLIP)
                    q = v3.buy_qty(codes[ci], a * kc, px)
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
                                   "buy_over_eq": buys_ratio[di], "k_cash": kc,
                                   **{f"buy_{k}_over_eq": v / prev_eq for k, v in bought.items()}})
                reinv_rows.append({"date": d, "signal_date": period["date"], "c_T": period["c_T"],
                                   "R_over_eq": R / period["eq"], "sum_G_over_eq": sum(caps.values()) / period["eq"],
                                   "allocated_over_eq": sum(alloc.values()) / period["eq"],
                                   "allocated_after_scale_over_eq": sum(alloc.values()) * kc / period["eq"]})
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
            lm, lp = lncap_m[di, held], lncap_m[di, pool_i]
            okm = np.isfinite(lm)
            if okm.any() and mvh[okm].sum() > 0:
                ww = mvh[okm] / mvh[okm].sum()
                okp = np.isfinite(lp)
                mcap_expo.append({"date": d, "port_ln_mcap": float((ww * lm[okm]).sum()),
                                  "pool_ln_mcap": float(lp[okp].mean()),
                                  "bench_ln_mcap": float((wb_full[pool_i][okp] * lp[okp]).sum()
                                                         / wb_full[pool_i][okp].sum())})
        prev_eq = eq

        if di in sig_set:
            idx = np.where(elig[di] & np.isfinite(score_m[di]) & np.isfinite(ffm[di]))[0]
            if idx.size < MIN_POOL:
                st["no_signal_dates"] += 1  # 合格池 <200：不生成新信号，沿用上期持仓
                continue
            wb = ffm[di, idx] / ffm[di, idx].sum()
            z_n = hold.neutral_z(score_m[di, idx], lncap_m[di, idx])
            w = wb * np.exp(lam * z_n)
            w /= w.sum()
            w_raw = wb * np.exp(lam * hold.raw_z(score_m[di, idx]))
            w_raw /= w_raw.sum()
            wmap = dict(zip(idx.tolist(), w.tolist()))
            cancelled = set()
            for ci in list(forced_sell):
                if ci in wmap:  # 重新合格：撤销强制卖单，按新建仓处理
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
                if abs(wt - wc) < dz:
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
            R = 0.0 if is_first else max(0.0, c_T - CASH_TARGET) * eq  # 首期无已有持仓，不适用再投资
            if R > 0:
                st["reinvest_trigger_periods"] += 1
            st["new_build"] += n_new
            st["adj_trade"] += n_adj
            st["deadzone_skip"] += n_dz
            period = {"orders": orders, "dz_gaps": dz_gaps, "R": R, "c_T": c_T, "eq": eq, "date": d,
                      "first": is_first}
            lp = lncap_m[di, idx]
            okl = np.isfinite(lp)
            per_rows.append({"date": d, "eligible": int(idx.size), "held": int(held.size), "new_build": n_new,
                             "adj_trade": n_adj, "deadzone_skip": n_dz,
                             "deadzone_skip_ratio": n_dz / max(n_dz + n_adj, 1),
                             "forced_sell_pending": len(forced_sell), "c_T": c_T, "R_over_eq": R / eq,
                             "target_active_share": 0.5 * float(np.abs(w - wb).sum()),
                             "D13_target_expo_neutral_z": float(np.sum((w - wb)[okl] * lp[okl])),
                             "D13_target_expo_raw_z": float(np.sum((w_raw - wb)[okl] * lp[okl]))})

    # ---------------- 基准与指标 ----------------
    nav_df = pd.DataFrame(nav_rows).set_index("date")
    nav_df["nav"] = nav_df["equity"] / v1.INIT_CASH
    self_nav = self_benchmark(mats, s0, oos1, bench_adjusted)
    nav_df["self_bench_nav"] = self_nav
    if mode == "final":
        nav_df["benchmark_nav"] = self_nav
    else:
        bidx = v1.load_bin_matrix("close", [MODES[mode]["bench"]], v1.load_full_calendar(), dates)[:, 0]
        bser = pd.Series(bidx, index=dates).loc[nav_df.index]
        nav_df["benchmark_nav"] = bser / bser.iloc[0]
    nav_df["buy_ratio"] = pd.Series(buys_ratio, index=dates).loc[nav_df.index]

    def port_block(bcol: str) -> dict:
        """以 bcol 为基准计算 P1–P7（P4/P5 用中性近似净值）。"""
        rn = nav_df["nav"].pct_change().fillna(0) - nav_df[bcol].pct_change().fillna(0)
        nn = (1 + rn).cumprod()
        p = v1.portfolio_metrics(nav_df["nav"], nav_df[bcol], nav_df["buy_ratio"].iloc[1:])
        rr = nn.pct_change().iloc[1:].to_numpy()
        nvol = float(np.std(rr, ddof=1) * math.sqrt(252))
        nret = v1.ann(float(nn.iloc[-1]), len(nn) - 1)
        pb_ = pd.DataFrame(period_buy)
        p.update({"abs_sharpe": p.pop("P4_sharpe"), "abs_max_drawdown": p.pop("P5_max_drawdown"),
                  "neutral_annual_return": nret, "neutral_annual_vol": nvol,
                  "P4_neutral_sharpe": nret / nvol if nvol > 0 else float("nan"),
                  "P5_neutral_max_drawdown": v1.max_dd(nn.to_numpy()), "neutral_nav_end": float(nn.iloc[-1]),
                  "turnover_sum_over_years_ref": p.pop("P7_annual_one_side_turnover"),
                  "P7_mean_period_buy_x52": float(pb_.loc[~pb_["first"], "buy_over_eq"].mean() * 52),
                  "P7_incl_first_ref": float(pb_["buy_over_eq"].mean() * 52)})
        return p, nn

    p_full, nn = port_block("benchmark_nav")
    nav_df["neutral_nav"] = nn
    p_self_ref = port_block("self_bench_nav")[0] if mode == "dev" else None
    gate_vals = {
        "S1_rank_ic_neutral_mean_ge_0.020": (s_full["S1_rank_ic_neutral_mean"], lambda x: x >= 0.020),
        "S2_icir_ge_0.30": (s_full["S2_icir_x_sqrt_252_5"], lambda x: x >= 0.30),
        "S3_ic_pos_ratio_ge_0.55": (s_full["S3_ic_positive_ratio"], lambda x: x >= 0.55),
        "S4_ls_mean_ge_0.0025": (s_full["S4_ls_mean_per_period"], lambda x: x >= 0.0025),
        "S5_ls_sharpe_ge_0.8": (s_full["S5_ls_sharpe_sqrt_252_5"], lambda x: x >= 0.8),
        "P1_annual_excess_ge_0.03": (p_full["P1_annual_excess"], lambda x: x >= 0.03),
        "P2_ir_ge_0.50": (p_full["P2_info_ratio"], lambda x: x >= 0.50),
        "P3_te_le_0.06": (p_full["P3_tracking_error"], lambda x: x <= 0.06),
        "P4_neutral_sharpe_ge_0.70": (p_full["P4_neutral_sharpe"], lambda x: x >= 0.70),
        "P5_neutral_mdd_le_0.20": (p_full["P5_neutral_max_drawdown"], lambda x: x <= 0.20),
        "P6_monthly_winrate_ge_0.55": (p_full["P6_monthly_excess_winrate"], lambda x: x >= 0.55),
        "P7_turnover_le_3.00": (p_full["P7_mean_period_buy_x52"], lambda x: x <= 3.00),
    }
    gates = {k: bool(np.isfinite(v) and f(v)) for k, (v, f) in gate_vals.items()}
    verdict = "PASS" if all(gates.values()) else "FAIL"

    # ---------------- 诊断 ----------------
    pb = pd.DataFrame(period_buy)
    as_df, d11_df, per_df = pd.DataFrame(as_rows), pd.DataFrame(d11), pd.DataFrame(per_rows)
    me_df, reinv_df = pd.DataFrame(mcap_expo), pd.DataFrame(reinv_rows)
    me_df["D5_vs_pool_mean"] = me_df["port_ln_mcap"] - me_df["pool_ln_mcap"]
    me_df["D5_vs_bench_weighted"] = me_df["port_ln_mcap"] - me_df["bench_ln_mcap"]
    yr = []
    for y, g in nav_df.iloc[1:].groupby(nav_df.index[1:].str[:4]):
        base = nav_df.iloc[nav_df.index.get_indexer([g.index[0]])[0] - 1]
        pr = float(g["nav"].iloc[-1] / base["nav"] - 1)
        br_ = float(g["benchmark_nav"].iloc[-1] / base["benchmark_nav"] - 1)
        nr = float(g["neutral_nav"].iloc[-1] / base["neutral_nav"] - 1)
        a = as_df[as_df["date"].str[:4] == y]
        u = d11_df[d11_df["date"].str[:4] == y] if len(d11_df) else d11_df
        icy = ic_df[ic_df["date"].str[:4] == y]
        dcy = dec_df[dec_df["date"].str[:4] == y]
        pby = pb[(pb["exec_date"].str[:4] == y) & (~pb["first"])]
        yr.append({"year": y, "port_return": pr, "bench_return": br_, "excess_diff": pr - br_, "neutral_return": nr,
                   "ic_neutral_mean": float(icy["rank_ic_neutral"].mean()) if len(icy) else float("nan"),
                   "ls_mean": float(dcy["G10_minus_G1"].mean()) if len(dcy) else float("nan"),
                   "D7_active_share_mean": float(a["active_share"].mean()),
                   "D10_cash_weight_mean": float(a["cash_weight"].mean()),
                   "D11_untradable_weight_mean": float(u["untradable_weight"].mean()) if len(u) else float("nan"),
                   "buy_turnover_x52": float(pby["buy_over_eq"].mean() * 52) if len(pby) else float("nan")})
    yr_df = pd.DataFrame(yr)
    d3, d19 = {}, {}
    for br in BRANCHES:
        tl = json.loads((C["cdir"] / f"trainlog_{br}_tw{tw}.json").read_text())
        used = [m for m in tl["logs"] if not m.get("skipped")]
        gain = np.sum([np.array(m["gain"]) for m in used], axis=0)
        fi = pd.DataFrame({"feature": branch_names(meta, br), "gain_share": gain / gain.sum()})
        fi = fi.sort_values("gain_share", ascending=False)
        fi.to_csv(out / f"feature_importance_{br}.csv", index=False)
        d3[br] = dict(zip(fi["feature"].head(20), fi["gain_share"].head(20).astype(float)))
        d19[br] = {"threads": tl["threads"], "deterministic": tl["deterministic"],
                   "force_row_wise": tl["force_row_wise"], "seconds_total": tl["seconds_total"],
                   "seconds_per_model_median": float(np.median([m["seconds"] for m in used])),
                   "maxrss_gb": tl["maxrss_gb"], "n_models": len(tl["logs"]),
                   "n_skipped": sum(1 for m in tl["logs"] if m.get("skipped")),
                   "best_iter_median": float(np.median([m["best_iter"] for m in used])),
                   "first_train_window": {k: used[0][k] for k in ["train_first", "train_last", "val_first",
                                                                  "val_last"]}}
    t_df = pd.DataFrame(trades)
    sells = t_df[t_df["side"] == "SELL"].groupby("tag")["amount"].sum() if len(t_df) else pd.Series(dtype=float)
    pb_nf = pb[~pb["first"]]
    d15 = {"buy_per_period_mean_over_eq_excl_first": {k: float(pb_nf[f"buy_{k}_over_eq"].mean())
                                                      for k in ["adj", "new", "reinvest"]},
           "sell_amount_total": {k: float(v) for k, v in sells.items()},
           "buy_amount_total": {k: float(v) for k, v in
                                t_df[t_df["side"] == "BUY"].groupby("tag")["amount"].sum().items()}}
    # D18：L2 字段与有效字段数分布（最终池口径：过滤 1–4 后的股票-日）
    scr = json.loads((PKG_DIR / "l2_screen.json").read_text())
    cnt, eb = mats["l2_cnt"], mats["elig_base"]
    d_arr = np.array(dates)
    cmask = eb & (d_arr >= dates[s0])[:, None]
    cv = cnt[cmask]
    d18 = {"kept_n": len(scr["kept"]), "dropped": scr["dropped"],
           "valid_field_count_quantiles": {q: float(np.quantile(cv, q)) for q in [0.0, 0.01, 0.05, 0.25, 0.5]},
           "share_rows_lt30": float((cv < L2_MIN_FIELDS).mean()),
           "coverage_table": "l2_screen_coverage.csv（包级）"}

    for name, df in [("nav_daily.csv", nav_df.reset_index()), ("trades.csv", t_df), ("rebalance_periods.csv", per_df),
                     ("period_buys.csv", pb), ("active_share_cash_daily.csv", as_df),
                     ("untradable_weight_by_period.csv", d11_df), ("reinvest_by_period.csv", reinv_df),
                     ("ic_daily.csv", ic_df), ("decile_returns_by_period.csv", dec_df), ("yearly.csv", yr_df),
                     ("mcap_exposure_daily.csv", me_df)]:
        df.to_csv(out / name, index=False)

    fwd_after = v1.snapshot_forward()
    fwd_before = json.loads(FWD_BEFORE.read_text())
    fwd_ok = fwd_before["root_sha256"] == fwd_after["root_sha256"]
    (out / "forward_check.json").write_text(json.dumps(
        {"before": fwd_before["root_sha256"], "after": fwd_after["root_sha256"], "unchanged": fwd_ok}, indent=2))
    gate = {
        "package": PKG, "mode": mode, "tag": tag, "params": params, "paper": "NO", "live": "NO",
        "forward_unchanged": fwd_ok, "verdict": verdict,
        "verdict_note": "开发集结果不作最终判定" if mode == "dev" else "最终独立判定",
        "gates": gates, "signal_full": s_full, "portfolio_full": p_full,
        "dev_ref_vs_self_benchmark": p_self_ref,
        "pool": "PIT 中证1000" if mode == "dev" else "PIT 全A 剔除当日沪深300/中证500/中证1000",
        "eval_window": [dates[s0 + 1], dates[oos1]], "first_signal": dates[s0], "last_signal": dates[sig_idx[-1]],
        "benchmark": MODES[mode]["bench_name"],
        "self_benchmark_price": "后复权收盘（含分红）" if bench_adjusted else "未复权收盘",
        "n_signal_dates": len(sig_idx), "n_retrain": len(train_idx),
        "D1_yearly": "yearly.csv", "D2_branch_signal": d2, "D3_top20_gain_share": d3,
        "D4_industry_exposure": "NA（无 PIT 行业字段）",
        "D5_mcap_expo_vs_pool_mean": float(me_df["D5_vs_pool_mean"].mean()),
        "D5_mcap_expo_vs_bench_weighted": float(me_df["D5_vs_bench_weighted"].mean()),
        "D6_execution": st, "D6_k_cash_mean": float(pb["k_cash"].mean()),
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
        "D15_turnover_composition": d15, "D16_modification_record": d16,
        "D17": {"run_started": started, "spec_version": SPEC_VERSION, "first_build_date": dates[s0 + 1],
                # 最终验证：附带运行前落盘的预注册记录（时间戳、冻结参数、规格 sha256），运行后不得修改
                "prereg": json.loads((PKG_DIR / "final_prereg.json").read_text())
                if mode == "final" and (PKG_DIR / "final_prereg.json").exists() else None},
        "D18_l2": d18, "D19_runtime": d19,
        "D19_alpha_check": json.loads((C["cdir"] / "alpha_check.json").read_text()),
        "D20_truncation": {"truncated_trades": 0, "truncated_cross_sections": 0,
                           "note": "最后信号日 T+6 开盘不晚于截止日；IC 只算到最后可实现日"},
    }
    (out / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2, default=float))
    print(json.dumps({k: gate[k] for k in ["tag", "params", "verdict", "gates", "signal_full", "portfolio_full"]},
                     ensure_ascii=False, indent=2, default=float))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["screen", "build", "train", "eval", "all"], required=True)
    ap.add_argument("--mode", choices=["dev", "final"])
    ap.add_argument("--train-window", type=int, default=1000)
    ap.add_argument("--round", type=int, default=0)
    ap.add_argument("--w", type=float, nargs=3, default=[0.4, 0.3, 0.3])
    ap.add_argument("--lam", type=float, default=0.5)
    ap.add_argument("--deadzone", type=float, default=0.0005)
    ap.add_argument("--bench-adjusted", type=int, choices=[0, 1], default=1)
    ap.add_argument("--d16", type=str, default="第 0 轮默认规格")
    a = ap.parse_args()
    if a.stage == "screen":
        stage_screen()
    elif a.stage == "build":
        stage_build(a.mode)
    elif a.stage == "train":
        stage_train(a.mode, a.train_window)
    elif a.stage == "eval":
        stage_eval(a.mode, a.round, a.w, a.lam, a.deadzone, a.train_window, bool(a.bench_adjusted), a.d16)
    elif a.stage == "all":
        if a.mode == "final" and (PKG_DIR / "final" / "gate.json").exists():
            raise SystemExit("最终验证只允许运行一次，已存在结果")
        stage_build(a.mode)
        stage_train(a.mode, a.train_window)
        stage_eval(a.mode, a.round, a.w, a.lam, a.deadzone, a.train_window, bool(a.bench_adjusted), a.d16)
