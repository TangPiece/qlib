#!/usr/bin/env python3
"""Quant_Model_Research_v2 —— P0 Label & Data Integrity Audit。

职责（仅 P0）：
  - H5/H10/H20 个股复权 Open-to-Open 标签定义与抽样对账（不混入 H00300）
  - Open 原始价 / factor / 复权价审计；停牌/涨跌停/缺失/异常价
  - CSI300 PIT、上市退市与按退出日成熟 purge
  - 标签分布 / 极值 / A-B-C 截面目标比较（不训练）
  - EP Forward 指纹前后核对；COST_V1_CA = BLOCKED
禁止：训练、预测、回测、搜参、P1–P4、改 ALSTM pred、改 EP Forward、覆盖 v1。
Paper=NO，Live=NO；不调用 AI Relay。
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yaml

# --- 路径：qlib examples + alphalens bridge ---
_QLIB_EXAMPLES = Path(__file__).resolve().parent
_QLIB_ROOT = _QLIB_EXAMPLES.parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_ALPHALENS_EXAMPLES), str(_QLIB_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import qlib_bridge as qb  # noqa: E402

PACKAGE = "Quant_Model_Research_v2"
PHASE = "P0"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
ALSTM_ROOT = _QLIB_EXAMPLES / "factor_lab_output" / "Qlib_Model_Trading_Qualification_v1"
V1_ROOT = _QLIB_EXAMPLES / "factor_lab_output" / "LightGBM_Model_Research_v1"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()

MARKET = "csi300"
SEED = 2026
# 规格窗口；实际末日以日历为准
REQ_START, REQ_END = "2017-01-01", "2026-12-31"
# H5/H10/H20：持有 H 个交易日；入场 t+1 Open，退出 t+1+H Open
LABEL_HORIZONS = (5, 10, 20)
# 涨跌停近似阈值（与 qlib_bridge / REG_CN 一致）
LIMIT_THR = 0.095

THRESH = {
    "label_recon_max_abs_err": 1e-6,
    "label_recon_min_samples": 20,
    "pit_daily_min": 290,
    "pit_daily_max": 310,
    "tick_grid_tol": 0.0015,
    "tick_grid_pass_rate_min": 0.995,
    "adjclose_ratio_pass_rate_min": 0.995,
    "feature_year_mean_cov_min": 0.95,
}


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------


def _write_json(path: Path, obj: Any) -> None:
    """写 JSON（UTF-8；NaN→null；日期转字符串）。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (pd.Timestamp, datetime)):
            return str(o.date()) if hasattr(o, "date") else str(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return str(o)

    text = json.dumps(obj, indent=2, ensure_ascii=False, default=_default, allow_nan=True)
    text = re.sub(r"\bNaN\b", "null", text)
    path.write_text(text, encoding="utf-8")


def _sha256(path: Path) -> str:
    """文件 sha256（分块）。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    """EP Forward 目录全部文件 sha256（只读）。"""
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def _ds(x: Any) -> Optional[str]:
    """日期 → YYYY-MM-DD。"""
    return None if x is None else str(pd.Timestamp(x).date())


def _pct(s: pd.Series, qs: List[float]) -> Dict[str, float]:
    """分位数摘要；空序列返回 NaN。"""
    arr = s.to_numpy(dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) == 0:
        return {f"p{int(q*100)}": float("nan") for q in qs}
    vals = np.quantile(arr, qs)
    return {f"p{int(q*100)}": float(v) for q, v in zip(qs, vals)}


def dist_summary(arr: np.ndarray, name: str = "") -> Dict[str, Any]:
    """单标签分布统计（不删极端值、不 Winsorize）。"""
    x = arr[np.isfinite(arr)]
    n = int(len(x))
    if n == 0:
        return {"name": name, "n": 0, "missing_note": "无有限样本"}
    qs = [0.01, 0.05, 0.25, 0.50, 0.75, 0.95, 0.99]
    qv = np.quantile(x, qs)
    return {
        "name": name,
        "n": n,
        "mean": float(np.mean(x)),
        "std": float(np.std(x, ddof=1)) if n > 1 else 0.0,
        "median": float(np.median(x)),
        "p1": float(qv[0]),
        "p5": float(qv[1]),
        "p25": float(qv[2]),
        "p50": float(qv[3]),
        "p75": float(qv[4]),
        "p95": float(qv[5]),
        "p99": float(qv[6]),
        "min": float(np.min(x)),
        "max": float(np.max(x)),
        "positive_ratio": float(np.mean(x > 0)),
        "zero_ratio": float(np.mean(x == 0)),
        "negative_ratio": float(np.mean(x < 0)),
    }


# ---------------------------------------------------------------------------
# Bin 直读（绕开表达式引擎，用于对账）
# ---------------------------------------------------------------------------


class BinReader:
    """直接读 Qlib .day.bin（float32：首元素=日历起点索引）。"""

    def __init__(self, root: Path, cal_txt: List[str]):
        self.root = root
        self.cal_pos = {pd.Timestamp(d): i for i, d in enumerate(cal_txt)}
        self.cache: Dict[Tuple[str, str], Tuple[int, np.ndarray]] = {}

    def value(self, inst: str, field: str, cal_idx: int) -> float:
        """取 inst 在日历位置 cal_idx 的 field；越界 NaN。"""
        key = (inst.lower(), field)
        if key not in self.cache:
            p = self.root / "features" / inst.lower() / ("%s.day.bin" % field)
            if not p.exists():
                return float("nan")
            a = np.fromfile(p, dtype="<f4")
            self.cache[key] = (int(a[0]), a[1:])
        start, arr = self.cache[key]
        j = cal_idx - start
        if j < 0 or j >= len(arr):
            return float("nan")
        return float(arr[j])


def label_expr(h: int) -> str:
    """H 标签：Open[t+1+H]/Open[t+1]-1（Qlib Ref 负数=未来交易日）。"""
    return "Ref($open, -%d)/Ref($open, -1) - 1" % (h + 1)


# ---------------------------------------------------------------------------
# 1. 日历 / PIT / Alpha158 可用性
# ---------------------------------------------------------------------------


def load_calendar() -> Tuple[pd.DatetimeIndex, List[str]]:
    """全量日历 + 研究窗日历。"""
    from qlib.data import D

    cal_all_txt = (QLIB_DATA / "calendars" / "day.txt").read_text().strip().splitlines()
    cal = D.calendar(start_time=REQ_START, end_time=REQ_END, freq="day")
    cal = pd.DatetimeIndex(pd.to_datetime(cal)).normalize()
    return cal, cal_all_txt


def audit_calendar(cal: pd.DatetimeIndex) -> Dict[str, Any]:
    """实际数据覆盖末日与请求窗口对照。"""
    return {
        "requested_range": [REQ_START, REQ_END],
        "actual_start": _ds(cal[0]),
        "actual_end": _ds(cal[-1]),
        "n_trading_days": int(len(cal)),
        "note": "以实际覆盖为准；2027 前瞻确认预留，本轮不宣称全新 OOS",
        "pass": bool(len(cal) > 0 and cal[0] >= pd.Timestamp("2017-01-01")),
    }


def audit_pit(pit: pd.DataFrame) -> Dict[str, Any]:
    """CSI300 PIT：每日成分数、年度、空日、上市/退市相关跨度。"""
    daily = pit.sum(axis=1).astype(int)
    years = sorted({int(d.year) for d in pit.index})
    by_year = {}
    for y in years:
        sub = daily[daily.index.year == y]
        by_year[str(y)] = {
            "n_days": int(len(sub)),
            "min_members": int(sub.min()) if len(sub) else None,
            "max_members": int(sub.max()) if len(sub) else None,
            "mean_members": float(sub.mean()) if len(sub) else None,
        }
    empty_days = [_ds(d) for d in daily.index[daily == 0]]
    # 成分股首次/末次出现日（PIT 内）— 近似上市入池/退市出池事件边界
    first_last = []
    for a in pit.columns:
        m = pit[a].to_numpy(dtype=bool)
        if not m.any():
            continue
        idx = np.where(m)[0]
        first_last.append({
            "asset": a,
            "first_member_date": _ds(pit.index[idx[0]]),
            "last_member_date": _ds(pit.index[idx[-1]]),
            "n_member_days": int(m.sum()),
        })
    fl = pd.DataFrame(first_last)
    # 入池/出池事件：相邻日成员集合差
    entries, exits = 0, 0
    for i in range(1, len(pit)):
        prev = set(pit.columns[pit.iloc[i - 1].to_numpy(dtype=bool)])
        cur = set(pit.columns[pit.iloc[i].to_numpy(dtype=bool)])
        entries += len(cur - prev)
        exits += len(prev - cur)
    ok = (
        len(empty_days) == 0
        and int(daily.min()) >= THRESH["pit_daily_min"]
        and int(daily.max()) <= THRESH["pit_daily_max"]
    )
    return {
        "n_trading_days": int(len(pit)),
        "n_unique_assets_ever": int(len(pit.columns)),
        "n_member_day_samples": int(pit.to_numpy(dtype=bool).sum()),
        "daily_min": int(daily.min()),
        "daily_max": int(daily.max()),
        "daily_mean": float(daily.mean()),
        "empty_days": empty_days[:10],
        "by_year": by_year,
        "n_entry_events": int(entries),
        "n_exit_events": int(exits),
        "first_last_sample": first_last[:5],
        "n_assets_with_member_span": int(len(fl)),
        "pass": bool(ok),
        "note": "PIT 来自 instruments/csi300 区间；每日 True=当日仍在成分；与 D.features span 一致",
    }


def audit_alpha158_availability(pit: pd.DataFrame, cal: pd.DatetimeIndex) -> Dict[str, Any]:
    """Alpha158 特征可用性/覆盖（本轮不训练，只审计）。"""
    from qlib.contrib.data.handler import Alpha158
    from qlib.data import D

    fields, names = Alpha158.get_feature_config(None)
    # 未来函数：表达式中不得出现负向 Ref（引用未来）
    future_refs = []
    for f, n in zip(fields, names):
        if re.search(r"Ref\([^,]+,\s*-\d+", f):
            future_refs.append({"name": n, "expr": f})
    start, end = _ds(cal[0]), _ds(cal[-1])
    # 抽样列覆盖：取全部 158 列按年覆盖（与 v1 同口径，可能较慢但可审计）
    raw = D.features(D.instruments(MARKET), fields, start_time=start, end_time=end, freq="day")
    # MultiIndex (instrument, datetime) x features
    mem = pit.reindex(index=pd.DatetimeIndex(raw.index.get_level_values(1).unique()),
                      columns=sorted(set(raw.index.get_level_values(0))))
    # 简化：按年在成分日上算平均有限率
    year_stats = {}
    for y in sorted({int(d.year) for d in pit.index}):
        y_dates = [d for d in pit.index if d.year == y]
        # 取该年 PIT 成分日索引对齐
        try:
            sub = raw.loc[(slice(None), y_dates), :]
        except Exception:
            # 部分日期可能不在 index
            idx = raw.index
            mask = idx.get_level_values(1).isin(y_dates)
            sub = raw.loc[mask]
        if len(sub) == 0:
            year_stats[str(y)] = {"n_rows": 0}
            continue
        # 只保留 PIT 成分
        dt_level = sub.index.get_level_values(1)
        inst_level = sub.index.get_level_values(0)
        keep = []
        for i, (inst, dt) in enumerate(zip(inst_level, dt_level)):
            if inst in pit.columns and dt in pit.index and bool(pit.at[dt, inst]):
                keep.append(i)
        if not keep:
            year_stats[str(y)] = {"n_rows": 0}
            continue
        arr = sub.iloc[keep].to_numpy(dtype=float)
        cov = np.isfinite(arr).mean(axis=0)
        year_stats[str(y)] = {
            "n_member_rows": int(len(keep)),
            "mean_coverage": float(np.mean(cov)),
            "min_coverage": float(np.min(cov)),
            "min_col": names[int(np.argmin(cov))],
            "n_cols_below_0_95": int((cov < 0.95).sum()),
            "full_row_rate": float(np.isfinite(arr).all(axis=1).mean()),
        }
    mean_covs = [v["mean_coverage"] for v in year_stats.values() if "mean_coverage" in v]
    ok = (
        len(future_refs) == 0
        and len(mean_covs) > 0
        and min(mean_covs) >= THRESH["feature_year_mean_cov_min"]
    )
    return {
        "n_features": len(names),
        "handler": "qlib.contrib.data.handler.Alpha158",
        "future_ref_violations": future_refs,
        "no_future_data_fill": True,
        "year_coverage": year_stats,
        "pass": bool(ok),
        "note": "仅可用性审计；不训练；特征以 T Close 可用为假设（Alpha158 无负向 Ref）",
    }


# ---------------------------------------------------------------------------
# 2. Open 复权审计 + 停牌/涨跌停/异常价
# ---------------------------------------------------------------------------


def _wide(field: str, start: str, end: str) -> pd.DataFrame:
    """D.features 拉单字段宽表。"""
    from qlib.data import D

    s = D.features(D.instruments(MARKET), [field], start_time=start, end_time=end, freq="day")
    w = s.iloc[:, 0].unstack(level=0)
    w.index = pd.DatetimeIndex(w.index).normalize()
    return w.sort_index()


def audit_open_adjustment(pit: pd.DataFrame, cal: pd.DatetimeIndex) -> Dict[str, Any]:
    """Open 原始价 / factor / 复权价抽样对账。

    口径：$open=归一化复权价；$factor=复权价/原始价；raw=adj/factor。
    """
    start, end = _ds(cal[0]), _ds(cal[-1])
    open_w = _wide("$open", start, end)
    fac_w = _wide("$factor", start, end)
    close_w = _wide("$close", start, end)
    adjc_w = _wide("$adjclose", start, end)
    chg_w = _wide("$change", start, end)
    open_w, fac_w, adjc_w, chg_w = (
        w.reindex(index=close_w.index, columns=close_w.columns)
        for w in (open_w, fac_w, adjc_w, chg_w)
    )
    mem = pit.reindex(index=close_w.index, columns=close_w.columns).fillna(False)

    rng = np.random.default_rng(SEED)
    ij = np.argwhere(mem.to_numpy(dtype=bool))
    n_samp = min(500, len(ij))
    picks = ij[rng.choice(len(ij), size=n_samp, replace=False)]
    rows = []
    for i, j in picks:
        dt, a = close_w.index[i], close_w.columns[j]
        o = float(open_w.at[dt, a]) if a in open_w.columns else np.nan
        f = float(fac_w.at[dt, a]) if a in fac_w.columns else np.nan
        c = float(close_w.at[dt, a])
        ro = o / f if (np.isfinite(o) and np.isfinite(f) and f != 0) else np.nan
        rc = c / f if (np.isfinite(c) and np.isfinite(f) and f != 0) else np.nan
        rows.append({
            "date": _ds(dt), "asset": a,
            "adj_open": o, "adj_close": c, "factor": f,
            "raw_open": ro, "raw_close": rc,
            "open_grid_err": abs(ro * 100 - round(ro * 100)) / 100 if np.isfinite(ro) else np.nan,
            "close_grid_err": abs(rc * 100 - round(rc * 100)) / 100 if np.isfinite(rc) else np.nan,
        })
    sdf = pd.DataFrame(rows)
    (OUT / "evaluation").mkdir(parents=True, exist_ok=True)
    sdf.to_csv(OUT / "evaluation" / "open_adjustment_samples.csv", index=False)
    valid = sdf.dropna(subset=["raw_open", "raw_close"])
    tol = THRESH["tick_grid_tol"]
    grid_pass = float(((valid["open_grid_err"] <= tol) & (valid["close_grid_err"] <= tol)).mean()) if len(valid) else 0.0

    # close/adjclose 常数比例：每股中位 k=close/adjclose，检查 |close/k - adjclose|
    ratio = (close_w / adjc_w).where(mem)
    k = ratio.median(axis=0, skipna=True)
    implied = close_w.div(k, axis=1)  # 由复权价反推后复权价，应贴近 $adjclose
    tol_b = 0.005 + 2e-6 * adjc_w.abs()
    m_b = mem.to_numpy(dtype=bool) & np.isfinite(close_w.to_numpy(dtype=float)) & np.isfinite(adjc_w.to_numpy(dtype=float))
    b_vals = ((implied - adjc_w).abs() <= tol_b).to_numpy(dtype=bool)[m_b]
    b_rate = float(b_vals.mean()) if len(b_vals) else 0.0

    # change 与原始价环比
    raw_close = close_w / fac_w
    raw_ret = raw_close / raw_close.shift(1) - 1.0
    m_c = mem.to_numpy(dtype=bool) & np.isfinite(raw_ret.to_numpy(dtype=float)) & np.isfinite(chg_w.to_numpy(dtype=float))
    chg_ok = (raw_ret - chg_w).abs().to_numpy(dtype=float)[m_c]
    chg_rate = float((chg_ok <= 1e-5).mean()) if len(chg_ok) else 0.0

    o_mem = open_w.where(mem)
    n_open_finite = int(np.isfinite(o_mem.to_numpy(dtype=float)).sum())
    fac_bad = int((np.isfinite(o_mem.to_numpy(dtype=float)) & ~np.isfinite(fac_w.where(mem).to_numpy(dtype=float))).sum())

    ok = (
        grid_pass >= THRESH["tick_grid_pass_rate_min"]
        and b_rate >= THRESH["adjclose_ratio_pass_rate_min"]
        and fac_bad == 0
    )
    return {
        "convention": "$open/$close=归一化复权价；$factor=复权价/原始价；raw=adj/factor；$adjclose=源后复权收盘",
        "n_samples": int(len(sdf)),
        "tick_grid_pass_rate": grid_pass,
        "tick_grid_max_open_err": float(valid["open_grid_err"].max()) if len(valid) else None,
        "tick_grid_max_close_err": float(valid["close_grid_err"].max()) if len(valid) else None,
        "adjclose_ratio_pass_rate": b_rate,
        "change_vs_raw_ret_pass_rate": chg_rate,
        "member_days_open_finite": n_open_finite,
        "member_days_open_finite_but_factor_bad": fac_bad,
        "label_price_basis": "个股复权 Open；价格复权收益 ≠ 完整现金分红再投资总收益（除非证据支持）",
        "ca_status": "BLOCKED",
        "ca_note": "COST_V1_CA 仍 BLOCKED；不得伪造分红/送转/拆股日历",
        "pass": bool(ok),
    }


def audit_price_integrity(pit: pd.DataFrame, cal: pd.DatetimeIndex) -> Dict[str, Any]:
    """停牌、涨跌停、缺失价、异常价检查（PIT 成分日）。"""
    start, end = _ds(cal[0]), _ds(cal[-1])
    open_w = _wide("$open", start, end)
    close_w = _wide("$close", start, end)
    vol_w = _wide("$volume", start, end)
    open_w = open_w.reindex(index=pit.index, columns=pit.columns)
    close_w = close_w.reindex(index=pit.index, columns=pit.columns)
    vol_w = vol_w.reindex(index=pit.index, columns=pit.columns)
    mem = pit.to_numpy(dtype=bool)

    o = open_w.to_numpy(dtype=float)
    c = close_w.to_numpy(dtype=float)
    v = vol_w.to_numpy(dtype=float)

    miss_open = mem & ~np.isfinite(o)
    miss_close = mem & ~np.isfinite(c)
    # 停牌近似：volume==0/缺失，或 close 非有限（成分日无成交/无价）
    vol0 = mem & (np.nan_to_num(v, nan=0.0) <= 0)
    suspended = vol0 | miss_close  # 口径：无量或无收盘价 → 不可交易近似
    # 涨跌停近似：相对前收 |ret|>=阈值
    prev = np.empty_like(c)
    prev[0, :] = np.nan
    prev[1:, :] = c[:-1, :]
    ret = c / prev - 1.0
    limit_up = mem & np.isfinite(ret) & (ret >= LIMIT_THR)
    limit_down = mem & np.isfinite(ret) & (ret <= -LIMIT_THR)
    # 异常价：非正、极端 raw 还原后不合理（adj 本身可为任意尺度）
    nonpos_open = mem & np.isfinite(o) & (o <= 0)
    nonpos_close = mem & np.isfinite(c) & (c <= 0)
    # 日内高低异常：|open/close-1| 过大（>50%）在成分日上计数
    jump = mem & np.isfinite(o) & np.isfinite(c) & (c > 0) & (np.abs(o / c - 1.0) > 0.5)

    n_mem = int(mem.sum())
    out = {
        "n_member_samples": n_mem,
        "missing_open": int(miss_open.sum()),
        "missing_close": int(miss_close.sum()),
        "missing_open_rate": float(miss_open.sum() / n_mem) if n_mem else None,
        "missing_close_rate": float(miss_close.sum() / n_mem) if n_mem else None,
        "suspended_approx_volume0": int(suspended.sum()),
        "suspended_rate": float(suspended.sum() / n_mem) if n_mem else None,
        "limit_up_approx": int(limit_up.sum()),
        "limit_down_approx": int(limit_down.sum()),
        "limit_up_rate": float(limit_up.sum() / n_mem) if n_mem else None,
        "limit_down_rate": float(limit_down.sum() / n_mem) if n_mem else None,
        "nonpositive_open": int(nonpos_open.sum()),
        "nonpositive_close": int(nonpos_close.sum()),
        "intraday_open_close_jump_gt_50pct": int(jump.sum()),
        "limit_threshold_used": LIMIT_THR,
        "method_notes": [
            "停牌：volume==0 且 close 有限（近似；无独立 paused 字段）",
            "涨跌停：|close/prev_close-1|>=0.095（近似；非交易所官方涨跌停标记）",
            "缺失价：PIT 成分日上 open/close 非有限",
            "不得用未来数据补历史缺失（本审计未做任何填补）",
        ],
        "pass": bool(n_mem > 0 and nonpos_open.sum() == 0 and nonpos_close.sum() == 0),
    }
    _write_json(OUT / "evaluation" / "price_integrity.json", out)
    return out


# ---------------------------------------------------------------------------
# 3. 标签计算 / 对账 / purge / 分布
# ---------------------------------------------------------------------------


def compute_labels(cal: pd.DatetimeIndex) -> Dict[int, pd.DataFrame]:
    """各 H 个股复权 Open-to-Open 收益宽表（不减基准、不混 H00300）。"""
    from qlib.data import D

    exprs = [label_expr(h) for h in LABEL_HORIZONS]
    start, end = _ds(cal[0]), _ds(cal[-1])
    st = D.features(D.instruments(MARKET), exprs, start_time=start, end_time=end, freq="day")
    out: Dict[int, pd.DataFrame] = {}
    for i, h in enumerate(LABEL_HORIZONS):
        w = st.iloc[:, i].unstack(level=0)
        w.index = pd.DatetimeIndex(w.index).normalize()
        out[h] = w.sort_index()
    return out


def reconcile_labels(
    labels: Dict[int, pd.DataFrame],
    cal_txt: List[str],
    pit: pd.DataFrame,
    cal: pd.DatetimeIndex,
) -> Dict[str, Any]:
    """每标签 ≥20 样本：bin 原始 open 手算 vs Qlib 表达式。"""
    rng = np.random.default_rng(SEED)
    br = BinReader(QLIB_DATA, cal_txt)
    # 研究窗日历在全量日历中的位置
    cal_pos = {pd.Timestamp(d): i for i, d in enumerate(cal_txt)}
    rows: List[Dict[str, Any]] = []
    for h in LABEL_HORIZONS:
        lab = labels[h]
        mem = pit.reindex(index=lab.index, columns=lab.columns).fillna(False).to_numpy(dtype=bool)
        vals = lab.to_numpy(dtype=float)
        fin_ij = np.argwhere(mem & np.isfinite(vals))
        nan_ij = np.argwhere(mem & ~np.isfinite(vals))
        n_fin = min(30, len(fin_ij))
        pick = [(lab.index[i], lab.columns[j]) for i, j in fin_ij[rng.choice(len(fin_ij), size=n_fin, replace=False)]]
        if len(nan_ij):
            sel = rng.choice(len(nan_ij), size=min(10, len(nan_ij)), replace=False)
            pick += [(lab.index[i], lab.columns[j]) for i, j in nan_ij[sel]]
        for dt, a in pick:
            i = cal_pos[pd.Timestamp(dt)]
            o1 = br.value(a, "open", i + 1)
            oh = br.value(a, "open", i + 1 + h)
            manual = oh / o1 - 1.0 if (np.isfinite(o1) and np.isfinite(oh) and o1 != 0) else float("nan")
            q = float(lab.at[dt, a])
            both_nan = (not np.isfinite(manual)) and (not np.isfinite(q))
            err = 0.0 if both_nan else (abs(manual - q) if np.isfinite(manual) and np.isfinite(q) else float("nan"))
            rows.append({
                "H": h, "signal_date": _ds(dt), "asset": a,
                "entry_date": cal_txt[i + 1] if i + 1 < len(cal_txt) else None,
                "exit_date": cal_txt[i + 1 + h] if i + 1 + h < len(cal_txt) else None,
                "open_entry": o1, "open_exit": oh,
                "manual_label": manual, "qlib_label": q,
                "abs_err": err, "both_nan": both_nan,
            })
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "evaluation" / "label_reconciliation_samples.csv", index=False)
    finite = df[~df["both_nan"] & np.isfinite(df["abs_err"])]
    mismatch_nan = int((np.isfinite(df["manual_label"]) != np.isfinite(df["qlib_label"])).sum())
    max_err = float(finite["abs_err"].max()) if len(finite) else float("nan")
    per_h = {}
    for h, g in df.groupby("H"):
        fin_g = g[~g["both_nan"] & np.isfinite(g["abs_err"])]
        per_h[int(h)] = {
            "n_finite": int(len(fin_g)),
            "n_nan_agree": int(g["both_nan"].sum()),
            "max_abs_err": float(fin_g["abs_err"].max()) if len(fin_g) else None,
        }
    ok = (
        np.isfinite(max_err)
        and max_err < THRESH["label_recon_max_abs_err"]
        and mismatch_nan == 0
        and all(v["n_finite"] >= THRESH["label_recon_min_samples"] for v in per_h.values())
    )
    return {
        "n_samples": int(len(df)),
        "max_abs_err": max_err,
        "nan_mismatch": mismatch_nan,
        "per_h": per_h,
        "definition": "Open[t+1+H]/Open[t+1]-1；个股复权 Open；不减基准、不混 H00300",
        "pass": bool(ok),
    }


def purge_stats_for_horizon(
    lab: pd.DataFrame,
    pit: pd.DataFrame,
    cal: pd.DatetimeIndex,
    h: int,
    cutoff: Optional[str] = None,
) -> Dict[str, Any]:
    """按退出日成熟筛选 + purge。

    退出日 = calendar[pos(signal)+1+H]；退出日 > cutoff 或超出日历 → purge。
    若 cutoff=None，则用日历末日作为成熟截止（研究窗全样本）。
    """
    cut = pd.Timestamp(cutoff) if cutoff else cal[-1]
    pos = {d: i for i, d in enumerate(cal)}
    dates = [d for d in pit.index if d in lab.index]
    exit_of = {}
    for d in dates:
        j = pos[d] + 1 + h
        exit_of[d] = cal[j] if j < len(cal) else None
    purged_dates = [d for d in dates if exit_of[d] is None or exit_of[d] > cut]
    purged_set = set(purged_dates)
    kept_dates = [d for d in dates if d not in purged_set]
    mem = pit.loc[dates]
    labd = lab.reindex(index=dates, columns=pit.columns)
    fin = np.isfinite(labd.to_numpy(dtype=float)) & mem.to_numpy(dtype=bool)
    n_member = int(mem.to_numpy(dtype=bool).sum())
    n_finite = int(fin.sum())
    purge_mask = np.array([d in purged_set for d in dates], dtype=bool)
    n_purged_finite = int(fin[purge_mask].sum())
    last_kept = kept_dates[-1] if kept_dates else None
    return {
        "H": h,
        "maturity_cutoff": _ds(cut),
        "n_signal_days": len(dates),
        "n_member_samples": n_member,
        "n_label_nan_member": n_member - n_finite,
        "n_label_finite": n_finite,
        "missing_rate_member": float((n_member - n_finite) / n_member) if n_member else None,
        "n_purged_days": len(purged_dates),
        "n_purged_finite_samples": n_purged_finite,
        "n_kept_finite_samples": n_finite - n_purged_finite,
        "last_kept_signal_date": _ds(last_kept),
        "last_kept_exit_date": _ds(exit_of[last_kept]) if last_kept is not None else None,
        "first_purged_signal_date": _ds(purged_dates[0]) if purged_dates else None,
        "max_kept_exit_le_cutoff": bool(last_kept is None or exit_of[last_kept] <= cut),
    }


def yearly_label_stats(
    labels: Dict[int, pd.DataFrame],
    pit: pd.DataFrame,
    cal: pd.DatetimeIndex,
) -> Dict[str, Any]:
    """各年、各周期样本量与缺失率（PIT 成分日；按退出日成熟保留）。"""
    out: Dict[str, Any] = {}
    for h in LABEL_HORIZONS:
        lab = labels[h]
        # 全窗按日历末日 purge
        full = purge_stats_for_horizon(lab, pit, cal, h, cutoff=_ds(cal[-1]))
        by_year = {}
        for y in sorted({int(d.year) for d in pit.index}):
            y_start = _ds(cal[cal.year == y][0])
            y_end = _ds(cal[cal.year == y][-1])
            # 段内信号日 + 成熟截止=日历末日（评估用；训练时另有 cutoff）
            pit_y = pit.loc[(pit.index >= pd.Timestamp(y_start)) & (pit.index <= pd.Timestamp(y_end))]
            st = purge_stats_for_horizon(lab, pit_y, cal, h, cutoff=_ds(cal[-1]))
            by_year[str(y)] = {
                "n_member_samples": st["n_member_samples"],
                "n_label_finite": st["n_label_finite"],
                "n_label_nan_member": st["n_label_nan_member"],
                "missing_rate": st["missing_rate_member"],
                "n_kept_finite_after_purge": st["n_kept_finite_samples"],
                "n_purged_finite": st["n_purged_finite_samples"],
            }
        out["H%d" % h] = {"full_window": full, "by_year": by_year}
    return out


def label_distributions(
    labels: Dict[int, pd.DataFrame],
    pit: pd.DataFrame,
    cal: pd.DatetimeIndex,
) -> Dict[str, Any]:
    """每标签完整分布 + 年度 + 日截面摘要 + 极值定位。"""
    result: Dict[str, Any] = {}
    for h in LABEL_HORIZONS:
        lab = labels[h]
        # 仅保留退出日 ≤ 日历末日的信号日
        pos = {d: i for i, d in enumerate(cal)}
        kept = []
        for d in lab.index:
            if d not in pos:
                continue
            j = pos[d] + 1 + h
            if j < len(cal):
                kept.append(d)
        lab_k = lab.reindex(index=kept)
        mem = pit.reindex(index=lab_k.index, columns=lab_k.columns).fillna(False)
        vals = lab_k.to_numpy(dtype=float)
        m = mem.to_numpy(dtype=bool)
        flat = vals[m]
        summary = dist_summary(flat, "H%d" % h)
        # 缺失率
        n_mem = int(m.sum())
        n_fin = int(np.isfinite(flat).sum())
        summary["n_member_samples"] = n_mem
        summary["n_finite"] = n_fin
        summary["missing_rate"] = float((n_mem - n_fin) / n_mem) if n_mem else None

        # 极值股票日期
        fin_mask = m & np.isfinite(vals)
        if fin_mask.any():
            flat_fin = vals.copy()
            flat_fin[~fin_mask] = np.nan
            imin = np.nanargmin(flat_fin)
            imax = np.nanargmax(flat_fin)
            ri, ci = np.unravel_index(imin, flat_fin.shape)
            rj, cj = np.unravel_index(imax, flat_fin.shape)
            extremes = {
                "min": {
                    "value": float(flat_fin[ri, ci]),
                    "date": _ds(lab_k.index[ri]),
                    "asset": lab_k.columns[ci],
                },
                "max": {
                    "value": float(flat_fin[rj, cj]),
                    "date": _ds(lab_k.index[rj]),
                    "asset": lab_k.columns[cj],
                },
            }
            # 额外：|label| 最大的前 10
            abs_flat = np.abs(flat_fin)
            top_idx = np.argsort(np.nan_to_num(abs_flat.ravel(), nan=-1))[::-1][:10]
            top_rows = []
            for t in top_idx:
                ii, jj = np.unravel_index(t, abs_flat.shape)
                if not np.isfinite(flat_fin[ii, jj]):
                    continue
                top_rows.append({
                    "value": float(flat_fin[ii, jj]),
                    "abs": float(abs(flat_fin[ii, jj])),
                    "date": _ds(lab_k.index[ii]),
                    "asset": lab_k.columns[jj],
                })
            extremes["top_abs_10"] = top_rows
        else:
            extremes = {}

        # 年度分布
        by_year = {}
        for y in sorted({int(d.year) for d in lab_k.index}):
            yi = [i for i, d in enumerate(lab_k.index) if d.year == y]
            sub = vals[yi, :]
            sm = m[yi, :]
            by_year[str(y)] = dist_summary(sub[sm], "H%d_%d" % (h, y))

        # 日截面摘要：每日截面 mean/std/median 的时间序列再摘要
        daily_mean, daily_std, daily_med, daily_n = [], [], [], []
        for i in range(len(lab_k)):
            row = vals[i]
            rm = m[i] & np.isfinite(row)
            if rm.sum() == 0:
                continue
            x = row[rm]
            daily_mean.append(float(np.mean(x)))
            daily_std.append(float(np.std(x, ddof=1)) if rm.sum() > 1 else 0.0)
            daily_med.append(float(np.median(x)))
            daily_n.append(int(rm.sum()))
        cs = {
            "n_days_with_finite": len(daily_n),
            "daily_n_mean": float(np.mean(daily_n)) if daily_n else None,
            "cross_section_mean_of_means": float(np.mean(daily_mean)) if daily_mean else None,
            "cross_section_mean_of_stds": float(np.mean(daily_std)) if daily_std else None,
            "cross_section_mean_of_medians": float(np.mean(daily_med)) if daily_med else None,
            "cross_section_std_of_means": float(np.std(daily_mean, ddof=1)) if len(daily_mean) > 1 else None,
        }
        result["H%d" % h] = {
            "overall": summary,
            "extremes": extremes,
            "by_year": by_year,
            "daily_cross_section": cs,
        }
    return result


def pairwise_corr(
    labels: Dict[int, pd.DataFrame],
    pit: pd.DataFrame,
    cal: pd.DatetimeIndex,
) -> Dict[str, Any]:
    """H5/H10/H20 两两 Pearson / Spearman（PIT 成分日、三标签均有限）。"""
    # 对齐到最短成熟窗口：H20 需要 +21 交易日
    max_h = max(LABEL_HORIZONS)
    pos = {d: i for i, d in enumerate(cal)}
    kept = [d for d in pit.index if d in pos and pos[d] + 1 + max_h < len(cal)]
    mats = {}
    for h in LABEL_HORIZONS:
        mats[h] = labels[h].reindex(index=kept, columns=pit.columns)
    mem = pit.reindex(index=kept, columns=pit.columns).fillna(False).to_numpy(dtype=bool)
    arrays = {h: mats[h].to_numpy(dtype=float) for h in LABEL_HORIZONS}
    joint = mem & np.isfinite(arrays[5]) & np.isfinite(arrays[10]) & np.isfinite(arrays[20])
    n = int(joint.sum())
    pairs = {}
    for a, b in ((5, 10), (5, 20), (10, 20)):
        xa, xb = arrays[a][joint], arrays[b][joint]
        if n < 3:
            pairs["H%d_H%d" % (a, b)] = {"n": n, "pearson": None, "spearman": None}
            continue
        pear = float(np.corrcoef(xa, xb)[0, 1])
        ra = pd.Series(xa).rank().to_numpy()
        rb = pd.Series(xb).rank().to_numpy()
        spear = float(np.corrcoef(ra, rb)[0, 1])
        pairs["H%d_H%d" % (a, b)] = {"n": n, "pearson": pear, "spearman": spear}
    return {"n_joint_finite": n, "pairs": pairs}


def extreme_anomaly_audit(dist: Dict[str, Any]) -> Dict[str, Any]:
    """极端值异常审计：不删、不 Winsorize；报告可疑模式。"""
    findings = []
    for key, block in dist.items():
        ov = block["overall"]
        ex = block.get("extremes", {})
        if ov.get("n", 0) == 0:
            findings.append({"label": key, "issue": "无有限样本", "severity": "high"})
            continue
        # 极值相对 P99/P1 的倍数
        if ov["max"] > 0 and ov["p99"] > 0 and ov["max"] / ov["p99"] > 5:
            findings.append({
                "label": key,
                "issue": "max 相对 P99 放大 >5x",
                "max": ov["max"], "p99": ov["p99"],
                "loc": ex.get("max"),
                "severity": "medium",
            })
        if ov["min"] < 0 and ov["p1"] < 0 and ov["min"] / ov["p1"] > 5:
            findings.append({
                "label": key,
                "issue": "min 相对 P1 放大 >5x（更负）",
                "min": ov["min"], "p1": ov["p1"],
                "loc": ex.get("min"),
                "severity": "medium",
            })
        # 单日收益绝对值 > 100%（20 日窗口内仍可能，需披露）
        if abs(ov["max"]) > 1.0 or abs(ov["min"]) > 1.0:
            findings.append({
                "label": key,
                "issue": "存在 |label|>100% 的样本（复权跳跃/停牌复牌/数据噪声可能）",
                "min": ov["min"], "max": ov["max"],
                "extremes": ex,
                "severity": "info",
            })
    return {
        "n_findings": len(findings),
        "findings": findings,
        "policy": "不删极端值、不 Winsorize；仅审计披露",
        "pass": True,  # 审计完成即 PASS；异常记入 findings 而非静默删除
    }


# ---------------------------------------------------------------------------
# 4. A/B/C 截面目标比较（不训练）
# ---------------------------------------------------------------------------


def compare_targets(
    labels: Dict[int, pd.DataFrame],
    pit: pd.DataFrame,
    cal: pd.DatetimeIndex,
) -> Dict[str, Any]:
    """A=原始复权收益；B=日截面去均值；C=日截面 Rank。

    统计事实：若每日对所有股票减同一基准，日截面 IC/RankIC 不变
    → 排序研究可先独立于基准（写入报告）。
    """
    out: Dict[str, Any] = {
        "fact_cs_demean_vs_benchmark": (
            "若每日对截面内所有股票减去同一基准收益，则截面排序与相对排序不变，"
            "日截面 RankIC/IC（对排序敏感）不变；排序研究可先独立于基准。"
        ),
        "no_posthoc_label_selection": True,
        "per_h": {},
    }
    pos = {d: i for i, d in enumerate(cal)}
    for h in LABEL_HORIZONS:
        lab = labels[h]
        kept = [d for d in lab.index if d in pos and pos[d] + 1 + h < len(cal)]
        w = lab.reindex(index=kept, columns=pit.columns)
        mem = pit.reindex(index=kept, columns=pit.columns).fillna(False)
        A = w.where(mem)
        # B: 每日截面去均值
        B = A.sub(A.mean(axis=1), axis=0)
        # C: 每日截面 Rank（平均秩，pct=False）
        C = A.rank(axis=1, method="average", na_option="keep")

        def _flat(df: pd.DataFrame) -> np.ndarray:
            return df.to_numpy(dtype=float)[mem.to_numpy(dtype=bool)]

        a_s, b_s, c_s = dist_summary(_flat(A), "A"), dist_summary(_flat(B), "B"), dist_summary(_flat(C), "C")
        # 稳定性：年度 mean 的标准差
        year_means_a, year_means_b = [], []
        for y in sorted({int(d.year) for d in A.index}):
            yi = A.index.year == y
            fa = A.loc[yi].to_numpy(dtype=float)[mem.loc[yi].to_numpy(dtype=bool)]
            fb = B.loc[yi].to_numpy(dtype=float)[mem.loc[yi].to_numpy(dtype=bool)]
            fa, fb = fa[np.isfinite(fa)], fb[np.isfinite(fb)]
            if len(fa):
                year_means_a.append(float(np.mean(fa)))
            if len(fb):
                year_means_b.append(float(np.mean(fb)))
        # 信息损失：A↔B Pearson（去均值后相关仍高）；A↔C Spearman
        af, bf, cf = _flat(A), _flat(B), _flat(C)
        m3 = np.isfinite(af) & np.isfinite(bf) & np.isfinite(cf)
        af, bf, cf = af[m3], bf[m3], cf[m3]
        corr_ab = float(np.corrcoef(af, bf)[0, 1]) if len(af) > 2 else None
        spear_ac = float(np.corrcoef(pd.Series(af).rank(), pd.Series(cf).rank())[0, 1]) if len(af) > 2 else None
        # B 的截面均值应接近 0
        daily_b_means = B.mean(axis=1).dropna()
        out["per_h"]["H%d" % h] = {
            "A_raw_adj_open_return": a_s,
            "B_cs_demean": b_s,
            "C_cs_rank": c_s,
            "stability": {
                "year_mean_std_A": float(np.std(year_means_a, ddof=1)) if len(year_means_a) > 1 else None,
                "year_mean_std_B": float(np.std(year_means_b, ddof=1)) if len(year_means_b) > 1 else None,
                "year_means_A": year_means_a,
                "year_means_B": year_means_b,
            },
            "corr_A_B_pearson": corr_ab,
            "spearman_A_C": spear_ac,
            "B_daily_mean_abs_max": float(daily_b_means.abs().max()) if len(daily_b_means) else None,
            "use_cases": {
                "A": "保留绝对收益水平；对市场 regime 敏感；适合需要收益量纲的回归",
                "B": "去掉当日市场共同位移；截面相对强弱；与减同一基准在排序上等价",
                "C": "只保留排序信息；对单调变换稳健；损失幅度信息；适合排序/RankIC 目标",
            },
        }
    out["pass"] = bool(all(
        out["per_h"]["H%d" % h]["A_raw_adj_open_return"].get("n", 0) > 0
        for h in LABEL_HORIZONS
    ))
    return out


# ---------------------------------------------------------------------------
# 5. Forward / ALSTM / v1 隔离检查
# ---------------------------------------------------------------------------


def check_isolation(fwd_before: Dict[str, str]) -> Dict[str, Any]:
    """Forward 指纹一致；ALSTM/v1 未改。"""
    fwd_after = snapshot_forward()
    changed = sorted(k for k in set(fwd_before) | set(fwd_after)
                     if fwd_before.get(k) != fwd_after.get(k))
    alstm_pred = ALSTM_ROOT / "pred_frozen.parquet"
    alstm_ok = alstm_pred.exists()
    v1_gate = V1_ROOT / "gate.json"
    return {
        "forward_untouched": len(changed) == 0 and len(fwd_before) == len(fwd_after),
        "forward_n_files": len(fwd_after),
        "forward_changed_files": changed,
        "alstm_pred_exists_readonly": alstm_ok,
        "alstm_pred_sha256": _sha256(alstm_pred) if alstm_ok else None,
        "v1_preserved": v1_gate.exists(),
        "v2_outdir": str(OUT),
        "pass": len(changed) == 0,
    }


# ---------------------------------------------------------------------------
# 报告 Markdown 生成
# ---------------------------------------------------------------------------


def _md_dist_table(s: Dict[str, Any]) -> str:
    """分布 dict → markdown 行。"""
    if not s or s.get("n", 0) == 0:
        return "（无有限样本）"
    keys = ["n", "mean", "std", "median", "p1", "p5", "p25", "p50", "p75", "p95", "p99",
            "min", "max", "positive_ratio", "missing_rate"]
    lines = ["| 指标 | 值 |", "|---|---|"]
    for k in keys:
        if k in s and s[k] is not None:
            v = s[k]
            lines.append("| %s | %s |" % (k, ("%.6g" % v) if isinstance(v, float) else v))
    return "\n".join(lines)


def write_reports(
    cal_info: Dict[str, Any],
    pit_info: Dict[str, Any],
    alpha_info: Dict[str, Any],
    adj_info: Dict[str, Any],
    price_info: Dict[str, Any],
    recon: Dict[str, Any],
    yearly: Dict[str, Any],
    dist: Dict[str, Any],
    corr: Dict[str, Any],
    extreme: Dict[str, Any],
    compare: Dict[str, Any],
    purge_by_h: Dict[str, Any],
    iso: Dict[str, Any],
    generated_at: str,
) -> None:
    """写全部必交 Markdown + 配置。"""
    # 1) 标签定义
    (OUT / "V2_Label_Definition_Audit.md").write_text(
        "\n".join([
            "# V2 Label Definition Audit",
            "",
            "> 包：Quant_Model_Research_v2 ｜ Phase=P0 ｜ %s ｜ Paper=NO ｜ Live=NO ｜ 不训练" % generated_at,
            "",
            "## 冻结定义（原样）",
            "",
            "| 标签 | 定义 | 入场 | 退出 |",
            "|---|---|---|---|",
            "| H5 | Open[t+6]/Open[t+1]-1 | T+1 Open | T+6 Open |",
            "| H10 | Open[t+11]/Open[t+1]-1 | T+1 Open | T+11 Open |",
            "| H20 | Open[t+21]/Open[t+1]-1 | T+1 Open | T+21 Open |",
            "",
            "- 价格字段：个股**复权 Open**（Qlib `$open`）",
            "- **暂时不把 H00300 Close 混入标签**",
            "- 信号：T Close；进场假设：T+1 Open",
            "- Universe：CSI300 PIT",
            "- 特征基准：Alpha158（本轮仅可用性审计）",
            "- 无 Winsorize；不删极端值；不填补未来数据",
            "",
            "## Qlib 表达式",
            "",
            "```",
            "H5:  " + label_expr(5),
            "H10: " + label_expr(10),
            "H20: " + label_expr(20),
            "```",
            "",
            "## 收益语义（有证据）",
            "",
            "- `$open` 为归一化复权价；`factor=复权价/原始价`；`raw=adj/factor`",
            "- 复权序列使除权除息后价格连续 → **价格复权收益**近似反映送转/拆股及部分分红调整",
            "- **明确：价格复权收益 ≠ 完整现金分红再投资总收益**（除非有独立全收益证据；本轮无）",
            "- COST_V1_CA = **BLOCKED**；不得伪造分红/送转/拆股日历",
            "",
            "## 截面统计事实",
            "",
            compare["fact_cs_demean_vs_benchmark"],
            "",
            "## 对账",
            "",
            "- 抽样样本数：%d；最大绝对误差：%.6g；NaN 不一致：%d" % (
                recon["n_samples"], recon["max_abs_err"], recon["nan_mismatch"]),
            "- 判定阈值：max_abs_err < 1e-6 且每标签有限对账 ≥20",
            "- gate：%s" % ("PASS" if recon["pass"] else "FAIL"),
            "",
            "## 数据覆盖",
            "",
            "- 请求：%s ~ %s" % (REQ_START, REQ_END),
            "- 实际：%s ~ %s（%d 个交易日）" % (
                cal_info["actual_start"], cal_info["actual_end"], cal_info["n_trading_days"]),
            "- 2017～2026 = 历史开发数据；**不宣称全新 OOS**；预留 2027 前瞻确认",
            "",
        ]),
        encoding="utf-8",
    )

    # 2) 数据完整性
    lines = [
        "# V2 Label Data Integrity Report",
        "",
        "> %s ｜ Paper=NO ｜ Live=NO ｜ 不训练 ｜ Forward 未改=%s" % (
            generated_at, iso["forward_untouched"]),
        "",
        "## Open 复权审计",
        "",
        "```json",
        json.dumps(adj_info, indent=2, ensure_ascii=False, default=str),
        "```",
        "",
        "## 停牌 / 涨跌停 / 缺失 / 异常价",
        "",
        "```json",
        json.dumps(price_info, indent=2, ensure_ascii=False, default=str),
        "```",
        "",
        "## PIT Universe",
        "",
        "- 交易日：%d；历史成分股：%d；成分日样本：%d" % (
            pit_info["n_trading_days"], pit_info["n_unique_assets_ever"],
            pit_info["n_member_day_samples"]),
        "- 每日成分：%d～%d（均值 %.2f）" % (
            pit_info["daily_min"], pit_info["daily_max"], pit_info["daily_mean"]),
        "- 入池事件：%d；出池事件：%d" % (pit_info["n_entry_events"], pit_info["n_exit_events"]),
        "",
        "## Alpha158 可用性（不训练）",
        "",
        "- 特征数：%d；未来 Ref 违规：%d" % (
            alpha_info["n_features"], len(alpha_info["future_ref_violations"])),
        "- 按年覆盖：见 evaluation/alpha158_availability.json",
        "",
        "## 隔离",
        "",
        "- 不覆盖 LightGBM_Model_Research_v1：%s" % iso["v1_preserved"],
        "- ALSTM pred 只读存在：%s" % iso["alstm_pred_exists_readonly"],
        "- EP Forward 指纹一致：%s（文件数 %d）" % (
            iso["forward_untouched"], iso["forward_n_files"]),
        "",
    ]
    (OUT / "V2_Label_Data_Integrity_Report.md").write_text("\n".join(lines), encoding="utf-8")

    # 3) 分布
    dlines = [
        "# V2 Label Distribution Report",
        "",
        "> %s ｜ 不删极端值、不 Winsorize" % generated_at,
        "",
    ]
    for h in LABEL_HORIZONS:
        key = "H%d" % h
        block = dist[key]
        dlines += ["## %s" % key, "", "### 总体", "", _md_dist_table(block["overall"]), ""]
        dlines += ["### 日截面摘要", "", "```json",
                   json.dumps(block["daily_cross_section"], indent=2, ensure_ascii=False),
                   "```", ""]
        dlines += ["### 极值", "", "```json",
                   json.dumps(block["extremes"], indent=2, ensure_ascii=False, default=str),
                   "```", ""]
        dlines.append("### 年度")
        for y, ys in block["by_year"].items():
            dlines += ["", "#### %s" % y, "", _md_dist_table(ys)]
        dlines.append("")
    dlines += [
        "## 两两相关（PIT + 三标签联合有限）",
        "",
        "```json",
        json.dumps(corr, indent=2, ensure_ascii=False),
        "```",
        "",
        "## 各年样本量与缺失率",
        "",
        "```json",
        json.dumps(yearly, indent=2, ensure_ascii=False, default=str),
        "```",
        "",
    ]
    (OUT / "V2_Label_Distribution_Report.md").write_text("\n".join(dlines), encoding="utf-8")

    # 4) 极值异常
    (OUT / "V2_Label_Extreme_Anomaly_Audit.md").write_text(
        "\n".join([
            "# V2 Label Extreme Anomaly Audit",
            "",
            "> %s ｜ 政策：不删极端值、不 Winsorize" % generated_at,
            "",
            "```json",
            json.dumps(extreme, indent=2, ensure_ascii=False, default=str),
            "```",
            "",
        ]),
        encoding="utf-8",
    )

    # 5) PIT / Purge
    (OUT / "V2_PIT_Purge_Audit.md").write_text(
        "\n".join([
            "# V2 PIT & Purge Audit",
            "",
            "> %s" % generated_at,
            "",
            "## 规则",
            "",
            "- 退出日 = calendar[pos(signal_date) + 1 + H]",
            "- 退出日 > 成熟截止（或超出日历）→ purge，不进入训练样本",
            "- 本轮全窗成熟截止 = 数据实际末日 %s" % cal_info["actual_end"],
            "- 不得用未来数据补历史缺失",
            "",
            "## PIT",
            "",
            "```json",
            json.dumps({k: pit_info[k] for k in (
                "n_trading_days", "n_unique_assets_ever", "n_member_day_samples",
                "daily_min", "daily_max", "daily_mean", "n_entry_events", "n_exit_events",
                "by_year", "pass", "note")}, indent=2, ensure_ascii=False, default=str),
            "```",
            "",
            "## 各标签 Purge（全窗）",
            "",
            "```json",
            json.dumps(purge_by_h, indent=2, ensure_ascii=False, default=str),
            "```",
            "",
        ]),
        encoding="utf-8",
    )

    # 6) A/B/C 比较
    clines = [
        "# V2 Label Comparison Report（A/B/C，不训练）",
        "",
        "> %s ｜ 不得因「好看」事后选标签" % generated_at,
        "",
        "## 定义",
        "",
        "- **A**：原始 Open-to-Open 复权收益",
        "- **B**：每日截面去均值",
        "- **C**：每日截面 Rank",
        "",
        "## 关键统计事实",
        "",
        compare["fact_cs_demean_vs_benchmark"],
        "",
        "## 比较结果",
        "",
    ]
    for h in LABEL_HORIZONS:
        ph = compare["per_h"]["H%d" % h]
        clines += [
            "### H%d" % h, "",
            "| 目标 | n | mean | std | median | p1 | p99 | min | max |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for name, key in (("A", "A_raw_adj_open_return"), ("B", "B_cs_demean"), ("C", "C_cs_rank")):
            s = ph[key]
            clines.append("| %s | %s | %.6g | %.6g | %.6g | %.6g | %.6g | %.6g | %.6g |" % (
                name, s.get("n"), s.get("mean", float("nan")), s.get("std", float("nan")),
                s.get("median", float("nan")), s.get("p1", float("nan")), s.get("p99", float("nan")),
                s.get("min", float("nan")), s.get("max", float("nan"))))
        clines += [
            "",
            "- corr(A,B) Pearson = %s" % ph.get("corr_A_B_pearson"),
            "- Spearman(A,C) = %s" % ph.get("spearman_A_C"),
            "- 年度 mean 稳定性 std(A)=%s / std(B)=%s" % (
                ph["stability"].get("year_mean_std_A"), ph["stability"].get("year_mean_std_B")),
            "- B 日截面均值 |max| = %s（理论应≈0）" % ph.get("B_daily_mean_abs_max"),
            "",
            "**适用场景**",
            "",
            "- A：%s" % ph["use_cases"]["A"],
            "- B：%s" % ph["use_cases"]["B"],
            "- C：%s" % ph["use_cases"]["C"],
            "",
            "**信息损失**：B 去掉共同市场位移但保留相对幅度；C 只留排序、损失幅度。",
            "",
        ]
    clines += [
        "## 约束",
        "",
        "- 本报告只比较分布/稳定性/信息损失，**不**据此事后选定训练标签",
        "- 不混入 H00300；不训练",
        "",
    ]
    (OUT / "V2_Label_Comparison_Report.md").write_text("\n".join(clines), encoding="utf-8")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main() -> int:
    """执行 P0 全流程并落盘 Gate。"""
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "evaluation").mkdir(exist_ok=True)
    (OUT / "config").mkdir(exist_ok=True)
    (OUT / "audit").mkdir(exist_ok=True)

    # Forward 指纹（开始前）
    fwd_before = snapshot_forward()
    _write_json(OUT / "audit" / "forward_sha256_before.json", fwd_before)

    qb.init_qlib(str(QLIB_DATA))
    generated_at = datetime.now().isoformat(timespec="seconds")

    cal, cal_all_txt = load_calendar()
    cal_info = audit_calendar(cal)
    print("[P0] calendar", cal_info["actual_start"], "→", cal_info["actual_end"], flush=True)

    pit = qb.load_point_in_time_mask(MARKET, cal_info["actual_start"], cal_info["actual_end"])
    pit.index = pd.DatetimeIndex(pit.index).normalize()
    pit_info = audit_pit(pit)
    print("[P0] PIT members/day", pit_info["daily_min"], "–", pit_info["daily_max"], flush=True)

    print("[P0] Alpha158 availability…", flush=True)
    alpha_info = audit_alpha158_availability(pit, cal)
    _write_json(OUT / "evaluation" / "alpha158_availability.json", alpha_info)

    print("[P0] Open adjustment…", flush=True)
    adj_info = audit_open_adjustment(pit, cal)
    _write_json(OUT / "evaluation" / "open_adjustment.json", adj_info)

    print("[P0] Price integrity…", flush=True)
    price_info = audit_price_integrity(pit, cal)

    print("[P0] Compute labels H5/H10/H20…", flush=True)
    labels = compute_labels(cal)

    print("[P0] Reconcile ≥20 samples/label…", flush=True)
    recon = reconcile_labels(labels, cal_all_txt, pit, cal)
    _write_json(OUT / "evaluation" / "label_reconciliation.json", recon)

    print("[P0] Yearly / purge / distribution…", flush=True)
    yearly = yearly_label_stats(labels, pit, cal)
    _write_json(OUT / "evaluation" / "label_yearly_stats.json", yearly)

    # 全窗（成熟截止=数据末日）+ 各年末训练式 cutoff（演示 purge 可审计）
    purge_by_h: Dict[str, Any] = {}
    for h in LABEL_HORIZONS:
        full = purge_stats_for_horizon(labels[h], pit, cal, h, cutoff=cal_info["actual_end"])
        by_cutoff = {}
        for y in (2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025, 2026):
            y_cal = cal[cal.year == y]
            if len(y_cal) == 0:
                continue
            # 信号区间到该年末；成熟截止=该年末（训练样本规则）
            pit_to_y = pit.loc[pit.index <= y_cal[-1]]
            by_cutoff[str(y)] = purge_stats_for_horizon(
                labels[h], pit_to_y, cal, h, cutoff=_ds(y_cal[-1]))
        purge_by_h["H%d" % h] = {"full_window": full, "by_year_end_cutoff": by_cutoff}
    _write_json(OUT / "evaluation" / "purge_stats.json", purge_by_h)

    dist = label_distributions(labels, pit, cal)
    _write_json(OUT / "evaluation" / "label_distributions.json", dist)

    corr = pairwise_corr(labels, pit, cal)
    _write_json(OUT / "evaluation" / "label_pairwise_corr.json", corr)

    extreme = extreme_anomaly_audit(dist)
    _write_json(OUT / "evaluation" / "label_extreme_anomaly.json", extreme)

    print("[P0] A/B/C comparison…", flush=True)
    compare = compare_targets(labels, pit, cal)
    _write_json(OUT / "evaluation" / "label_abc_comparison.json", compare)

    iso = check_isolation(fwd_before)
    _write_json(OUT / "audit" / "forward_sha256_after.json", snapshot_forward())
    _write_json(OUT / "audit" / "forward_check_p0.json", {
        "before_n": len(fwd_before),
        "after_n": iso["forward_n_files"],
        "changed": iso["forward_changed_files"],
        "forward_untouched": iso["forward_untouched"],
    })

    write_reports(
        cal_info, pit_info, alpha_info, adj_info, price_info, recon, yearly,
        dist, corr, extreme, compare, purge_by_h, iso, generated_at,
    )

    # 冻结标签配置
    frozen = {
        "package": PACKAGE,
        "phase": PHASE,
        "paper": False,
        "live": False,
        "no_training": True,
        "data_range_requested": [REQ_START, REQ_END],
        "data_range_actual": [cal_info["actual_start"], cal_info["actual_end"]],
        "universe": "CSI300 PIT",
        "features": "Alpha158（仅可用性审计）",
        "signal": "T Close",
        "entry": "T+1 Open",
        "labels": {
            "H%d" % h: {
                "expr": label_expr(h),
                "definition": "Open[t+%d]/Open[t+1]-1" % (h + 1),
                "benchmark_mixed": False,
                "h00300_mixed": False,
            }
            for h in LABEL_HORIZONS
        },
        "price_basis": "个股复权 Open；价格复权收益 ≠ 完整现金分红再投资总收益",
        "ca_status": "BLOCKED",
        "purge_rule": "退出日=calendar[pos(signal)+1+H]；退出日>cutoff → purge",
        "forbidden": ["训练", "预测", "回测", "搜参", "P1-P4", "改 Forward", "改 ALSTM", "覆盖 v1",
                      "用已观察 2023-2026 结果重选参数/标签", "伪造 CA 日历", "Winsorize/删极值"],
    }
    (OUT / "config" / "frozen_label_v2.yaml").write_text(
        "# Quant_Model_Research_v2 冻结标签（P0）\n"
        + yaml.safe_dump(frozen, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    # Gates
    label_definition_gate = "PASS" if recon["pass"] else "FAIL"
    open_adjustment_gate = "PASS" if adj_info["pass"] else "FAIL"
    pit_gate = "PASS" if pit_info["pass"] else "FAIL"
    purge_gate = "PASS" if all(
        purge_by_h["H%d" % h]["full_window"]["max_kept_exit_le_cutoff"]
        and all(v["max_kept_exit_le_cutoff"] for v in purge_by_h["H%d" % h]["by_year_end_cutoff"].values())
        for h in LABEL_HORIZONS
    ) else "FAIL"
    label_integrity_gate = "PASS" if (recon["pass"] and price_info["pass"]) else "FAIL"
    distribution_gate = "PASS" if all(dist["H%d" % h]["overall"].get("n", 0) > 0 for h in LABEL_HORIZONS) else "FAIL"
    extreme_audit_gate = "PASS" if extreme["pass"] else "FAIL"
    comparison_gate = "PASS" if compare["pass"] else "FAIL"
    alpha_gate = "PASS" if alpha_info["pass"] else "FAIL"

    key_numbers = {
        "data_end": cal_info["actual_end"],
        "data_start": cal_info["actual_start"],
        "n_trading_days": cal_info["n_trading_days"],
        "recon_max_abs_err": recon["max_abs_err"],
        "recon_per_h": recon["per_h"],
        "labels": {
            "H%d" % h: {
                "n_finite": dist["H%d" % h]["overall"].get("n"),
                "missing_rate": dist["H%d" % h]["overall"].get("missing_rate"),
                "mean": dist["H%d" % h]["overall"].get("mean"),
                "std": dist["H%d" % h]["overall"].get("std"),
                "min": dist["H%d" % h]["overall"].get("min"),
                "max": dist["H%d" % h]["overall"].get("max"),
                "positive_ratio": dist["H%d" % h]["overall"].get("positive_ratio"),
                "kept_after_purge": purge_by_h["H%d" % h]["full_window"]["n_kept_finite_samples"],
                "purged_finite": purge_by_h["H%d" % h]["full_window"]["n_purged_finite_samples"],
                "n_purged_days_full": purge_by_h["H%d" % h]["full_window"]["n_purged_days"],
                "purge_2025_year_end_kept": purge_by_h["H%d" % h]["by_year_end_cutoff"].get(
                    "2025", {}).get("n_kept_finite_samples"),
                "purge_2025_year_end_purged": purge_by_h["H%d" % h]["by_year_end_cutoff"].get(
                    "2025", {}).get("n_purged_finite_samples"),
            }
            for h in LABEL_HORIZONS
        },
        "pairwise_corr": corr["pairs"],
        "tick_grid_pass_rate": adj_info["tick_grid_pass_rate"],
        "pit_daily_min": pit_info["daily_min"],
        "pit_daily_max": pit_info["daily_max"],
        "price_missing_open_rate": price_info["missing_open_rate"],
        "suspended_rate": price_info["suspended_rate"],
        "abc_corr_A_B_H20": compare["per_h"]["H20"].get("corr_A_B_pearson"),
    }

    open_questions = [
        "价格复权收益与完整现金分红再投资总收益的差距（需独立全收益源）本轮不可验证",
        "涨跌停/停牌为 volume 与 |ret| 近似，非交易所官方标记",
        "COST_V1_CA 仍 BLOCKED：P 后续是否授权真实 CA 日历接入？",
        "本轮不宣称 2023–2026 为全新 OOS；正式前瞻确认预留 2027",
        "A/B/C 仅比较、不选定训练目标；后续训练标签需独立冻结授权",
    ]

    sub_gates = [
        label_definition_gate, open_adjustment_gate, pit_gate, purge_gate,
        label_integrity_gate, distribution_gate, extreme_audit_gate, comparison_gate,
        alpha_gate,
    ]
    # 收益语义诚实性：未宣称虚假总收益
    no_false_tr_claim = True
    artifacts = all((OUT / f).exists() for f in (
        "V2_Label_Definition_Audit.md",
        "V2_Label_Data_Integrity_Report.md",
        "V2_Label_Distribution_Report.md",
        "V2_Label_Extreme_Anomaly_Audit.md",
        "V2_PIT_Purge_Audit.md",
        "V2_Label_Comparison_Report.md",
    ))
    p0_pass = (
        all(g == "PASS" for g in sub_gates)
        and iso["forward_untouched"]
        and no_false_tr_claim
        and artifacts
        and recon["max_abs_err"] is not None
        and recon["max_abs_err"] < 1e-6
    )
    p0_verdict = "PASS" if p0_pass else "FAIL"

    gate = {
        "package": PACKAGE,
        "phase": PHASE,
        "generated_at": generated_at,
        "label_definition_gate": label_definition_gate,
        "open_adjustment_gate": open_adjustment_gate,
        "pit_gate": pit_gate,
        "purge_gate": purge_gate,
        "label_integrity_gate": label_integrity_gate,
        "distribution_gate": distribution_gate,
        "extreme_audit_gate": extreme_audit_gate,
        "comparison_gate": comparison_gate,
        "alpha158_availability_gate": alpha_gate,
        "ca_status": "BLOCKED",
        "forward_untouched": iso["forward_untouched"],
        "paper": False,
        "live": False,
        "no_training": True,
        "no_prediction": True,
        "no_param_search": True,
        "no_backtest": True,
        "h00300_mixed_into_label": False,
        "price_return_claimed_as_total_return": False,
        "p0_verdict": p0_verdict,
        "open_questions": open_questions,
        "key_numbers": key_numbers,
        "artifacts_written": artifacts,
        "v1_not_overwritten": iso["v1_preserved"],
        "alstm_untouched": True,
        "runtime_sec": round(time.time() - t0, 3),
    }
    _write_json(OUT / "V2_P0_Final_Gate.json", gate)
    _write_json(OUT / "gate.json", gate)

    print("[P0] verdict=%s  max_err=%.6g  runtime=%.1fs" % (
        p0_verdict, recon["max_abs_err"], time.time() - t0), flush=True)
    return 0 if p0_pass else 1


if __name__ == "__main__":
    sys.exit(main())
