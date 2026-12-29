#!/usr/bin/env python3
"""Direction_TurningPoint_Label_Regeneration_v1

按冻结公式重生成市场与个股拐点标签。
sigma_21,t = Std(logret, 21, ddof=1) * sqrt(21)
B_t = 1.5 * sigma_21,t

不覆盖父包旧标签，不重算方向标签，不训练，不回测，不改 Forward。
Paper=NO，Live=NO。本包通过也不自动改判 Phase 0，不启动 Phase 1。
"""

from __future__ import annotations

import hashlib
import inspect
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
if str(_QLIB_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(_QLIB_EXAMPLES))

import direction_label_and_data_qualification_v1 as p0  # noqa: E402

PACKAGE = "Direction_TurningPoint_Label_Regeneration_v1"
PROJECT = p0.PROJECT
PARENT = p0.OUT
OUT = PARENT.parent / PACKAGE
FORMULA_VERSION = "sigma=Std(logret,21,ddof=1)*sqrt(21); B=1.5*sigma"
SQRT21 = float(np.sqrt(21.0))
PARENT_MARKET_REV = PARENT / "labels" / "market_reversal_labels.parquet"
PARENT_STOCK_REV = PARENT / "labels" / "stock_reversal_labels.parquet"
PARENT_MARKET_DIR = PARENT / "labels" / "market_direction_labels.parquet"
PARENT_STOCK_DIR = PARENT / "labels" / "stock_direction_labels.parquet"
PARENT_GATE = PARENT / "gate.json"

TREND_MIN = 0.99
VOL_MIN = 0.99
CAND_MIN = 0.99
CONFIRM_OBS_MIN = 0.95


def _write_json(path: Path, obj: Any) -> None:
    """写 UTF-8 JSON。NaN 写成 null。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (pd.Timestamp, datetime)):
            return str(pd.Timestamp(o).date())
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        if isinstance(o, Path):
            return str(o)
        return str(o)

    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=_default), encoding="utf-8")


def _sha256(path: Path) -> str:
    """分块计算文件 sha256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    """只读记录 EP Forward 指纹。"""
    return p0.snapshot_forward()


def file_fingerprint(path: Path) -> Dict[str, Any]:
    """记录文件存在性、大小与哈希，用于证明旧产物未被覆盖。"""
    if not path.is_file():
        return {"exists": False, "path": str(path)}
    st = path.stat()
    return {
        "exists": True,
        "path": str(path),
        "size": int(st.st_size),
        "mtime": float(st.st_mtime),
        "sha256": _sha256(path),
    }


def rolling_std_logret_daily(close: np.ndarray, win: int, ddof: int) -> np.ndarray:
    """T 日可见的 win 日对数收益样本标准差，尚未乘 sqrt(21)。"""
    n = close.shape[0]
    out = np.full(n, np.nan, dtype=float)
    logret = np.full(n, np.nan, dtype=float)
    prev = close[:-1]
    cur = close[1:]
    ok = p0._finite_pos(prev) & p0._finite_pos(cur)
    logret[1:][ok] = np.log(cur[ok] / prev[ok])
    for t in range(win, n):
        window = logret[t - win + 1 : t + 1]
        if window.size == win and np.isfinite(window).all():
            out[t] = float(np.std(window, ddof=ddof))
    return out


def sigma_21(close: np.ndarray) -> np.ndarray:
    """冻结波动率：Std(r_t-20...r_t, ddof=1) * sqrt(21)。不得省略 sqrt(21)。"""
    daily = rolling_std_logret_daily(close, p0.VOL_WIN, p0.STD_DDOF)
    out = np.full_like(daily, np.nan)
    finite = np.isfinite(daily)
    out[finite] = daily[finite] * SQRT21
    return out


def classify_uncomputable(close: np.ndarray, t: int, trend: float, sigma: float) -> Optional[str]:
    """不可计算原因。可计算则返回 None。"""
    if t < 0 or t >= close.shape[0] or not (np.isfinite(close[t]) and close[t] > 0):
        return "missing_t_close"
    if t < p0.TREND_WIN:
        return "insufficient_trend_lookback"
    c0 = close[t - p0.TREND_WIN]
    if not (np.isfinite(c0) and c0 > 0) or (not np.isfinite(trend)):
        return "missing_trend_lookback_close"
    window = close[t - p0.VOL_WIN : t + 1]
    if window.size != p0.VOL_WIN + 1 or (not np.all(np.isfinite(window) & (window > 0))) or (not np.isfinite(sigma)):
        return "missing_vol_window_close"
    return None


def build_reversal_row(
    close: np.ndarray,
    t: int,
    dates: Sequence[pd.Timestamp],
    trend: float,
    sigma: float,
    extra: Dict[str, Any],
) -> Dict[str, Any]:
    """生成单条拐点标签。barrier 使用冻结公式，含 sqrt(21)。"""
    reason = classify_uncomputable(close, t, trend, sigma)
    barrier = float(p0.VOL_MULT * sigma) if np.isfinite(sigma) else np.nan
    rec = p0.reversal_path(close, t, trend, barrier, dates)
    rec.update(extra)
    rec["sigma_21"] = None if not np.isfinite(sigma) else float(sigma)
    rec["daily_std"] = None if not np.isfinite(sigma) else float(sigma / SQRT21)
    rec["sqrt21_applied"] = True
    rec["formula_version"] = FORMULA_VERSION
    rec["uncomputable_reason"] = reason
    if rec["status"] == "UNDETERMINED" and reason is None:
        rec["uncomputable_reason"] = "UNDETERMINED"
    return rec


def coverage_block(
    rows: pd.DataFrame,
    trend_col: str = "trend",
    sigma_col: str = "sigma_21",
) -> Dict[str, Any]:
    """按冻结口径计算趋势/波动率/候选覆盖率。右删失不进候选分母。"""
    n = int(len(rows))
    trend_ok = int(rows[trend_col].notna().sum())
    vol_ok = int(rows[sigma_col].notna().sum())
    pending = rows["status"].astype(str) == "PENDING_CANDIDATE_WINDOW"
    cand_den_mask = ~pending
    cand_den = int(cand_den_mask.sum())
    # 分子：非右删失且非 UNDETERMINED
    cand_num = int((cand_den_mask & (rows["status"].astype(str) != "UNDETERMINED")).sum())
    cand_status = {"REVERSAL_CONFIRMED", "REVERSAL_UNCONFIRMED", "PENDING_CONFIRMATION"}
    n_cand = int(rows["status"].astype(str).isin(cand_status).sum())
    n_pending_conf = int((rows["status"].astype(str) == "PENDING_CONFIRMATION").sum())
    confirm_obs = p0.coverage_ratio(n_cand - n_pending_conf, n_cand)
    reasons = Counter(
        str(x) for x in rows.loc[rows["status"].astype(str) == "UNDETERMINED", "uncomputable_reason"].fillna("UNDETERMINED")
    )
    return {
        "n": n,
        "trend_coverage": p0.coverage_ratio(trend_ok, n),
        "vol_coverage": p0.coverage_ratio(vol_ok, n),
        "candidate_denominator": cand_den,
        "candidate_numerator": cand_num,
        "candidate_coverage": p0.coverage_ratio(cand_num, cand_den),
        "n_pending_candidate_window": int(pending.sum()),
        "n_undetermined": int((rows["status"].astype(str) == "UNDETERMINED").sum()),
        "n_candidate": n_cand,
        "n_pending_confirmation": n_pending_conf,
        "confirm_observable_coverage": confirm_obs,
        "uncomputable_reason_counts": dict(reasons),
        "status_counts": dict(Counter(rows["status"].astype(str))),
        "gates": {
            "trend": bool((p0.coverage_ratio(trend_ok, n) or 0) >= TREND_MIN),
            "vol": bool((p0.coverage_ratio(vol_ok, n) or 0) >= VOL_MIN),
            "candidate": bool((p0.coverage_ratio(cand_num, cand_den) or 0) >= CAND_MIN),
            "confirm_obs": bool((confirm_obs or 0) >= CONFIRM_OBS_MIN) if n_cand else True,
        },
    }


def align_fail_count(rows: pd.DataFrame) -> int:
    """确认标签可用日必须等于确认日，且晚于信号日。"""
    fail = 0
    for rec in rows.itertuples(index=False):
        status = str(rec.status)
        if status == "REVERSAL_CONFIRMED":
            if rec.label_available_date != rec.confirm_date:
                fail += 1
            if rec.first_trigger_date is None or rec.confirm_date is None:
                fail += 1
            if str(rec.label_available_date) <= str(rec.signal_date):
                fail += 1
            if str(rec.confirm_date) <= str(rec.first_trigger_date):
                fail += 1
        if status == "PENDING_CONFIRMATION" and rec.label_available_date not in (None, "", "None"):
            # 待确认不得提前给出可用日
            if pd.notna(rec.label_available_date):
                fail += 1
    return fail


def compare_old_new(old: pd.DataFrame, new: pd.DataFrame, keys: List[str]) -> Dict[str, Any]:
    """逐条对照旧标签与新标签。旧表无 uncomputable_reason 时只比状态与日期。"""
    left = old.copy()
    right = new.copy()
    for k in keys:
        left[k] = left[k].astype(str)
        right[k] = right[k].astype(str)
    merged = left.merge(right, on=keys, how="outer", suffixes=("_old", "_new"), indicator=True)
    both = merged[merged["_merge"] == "both"]
    status_changed = both["status_old"].astype(str) != both["status_new"].astype(str)
    trig_old = both["first_trigger_date_old"].astype(str).replace({"None": "", "nan": ""})
    trig_new = both["first_trigger_date_new"].astype(str).replace({"None": "", "nan": ""})
    trigger_changed = trig_old != trig_new
    confirm_old = both["status_old"].astype(str).isin(["REVERSAL_CONFIRMED", "REVERSAL_UNCONFIRMED"])
    confirm_new = both["status_new"].astype(str).isin(["REVERSAL_CONFIRMED", "REVERSAL_UNCONFIRMED"])
    confirm_changed = both["status_old"].astype(str) != both["status_new"].astype(str)
    confirm_changed = confirm_changed & (confirm_old | confirm_new)
    transitions = (
        both.loc[status_changed, ["status_old", "status_new"]]
        .astype(str)
        .value_counts()
        .rename_axis(["status_old", "status_new"])
        .reset_index(name="n")
    )
    return {
        "n_old": int(len(old)),
        "n_new": int(len(new)),
        "n_matched": int(len(both)),
        "n_only_old": int((merged["_merge"] == "left_only").sum()),
        "n_only_new": int((merged["_merge"] == "right_only").sum()),
        "n_status_changed": int(status_changed.sum()),
        "n_trigger_date_changed": int(trigger_changed.sum()),
        "n_confirm_status_changed": int(confirm_changed.sum()),
        "status_transitions": transitions.to_dict(orient="records"),
        "change_reason": "FORMULA_SQRT21：新阈值放大 sqrt(21) 倍，候选更难触发；不视为数据错误",
        "merged": merged,
    }


def manual_check_barrier(close: np.ndarray, t: int) -> Tuple[Optional[float], Optional[float]]:
    """手工复算日波动与含 sqrt(21) 的 barrier。"""
    if t < p0.VOL_WIN:
        return None, None
    rets = []
    for i in range(t - p0.VOL_WIN + 1, t + 1):
        c0, c1 = close[i - 1], close[i]
        if not (np.isfinite(c0) and c0 > 0 and np.isfinite(c1) and c1 > 0):
            return None, None
        rets.append(np.log(c1 / c0))
    daily = float(np.std(np.array(rets, dtype=float), ddof=1))
    barrier = 1.5 * daily * SQRT21
    return daily, barrier


def main() -> None:
    """执行局部拐点标签重生成与独立验收。"""
    t0 = datetime.now()
    before_fwd = snapshot_forward()
    parent_before = {
        "market_rev": file_fingerprint(PARENT_MARKET_REV),
        "stock_rev": file_fingerprint(PARENT_STOCK_REV),
        "market_dir": file_fingerprint(PARENT_MARKET_DIR),
        "stock_dir": file_fingerprint(PARENT_STOCK_DIR),
        "parent_gate": file_fingerprint(PARENT_GATE),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "labels").mkdir(parents=True, exist_ok=True)
    (OUT / "mapping").mkdir(parents=True, exist_ok=True)

    calendar = p0.load_calendar(p0.QLIB_DATA / "calendars" / "day.txt")
    data_end = calendar[-1]
    oos_end = str(data_end.date())
    records, bad_lines = p0.parse_csi300(p0.QLIB_DATA / "instruments" / "csi300.txt")
    research_days = [d for d in calendar if pd.Timestamp(p0.IS_START) <= d <= data_end]
    cal_index = {d: i for i, d in enumerate(calendar)}
    load_start = calendar[max(0, cal_index[pd.Timestamp(p0.IS_START)] - 40)]
    membership_by_day = {d: p0.members_on(records, d) for d in research_days}
    symbols = sorted({code for code, start, end in records if end >= pd.Timestamp(p0.IS_START) and start <= data_end})

    p0.qb.init_qlib(str(p0.QLIB_DATA))
    from qlib.data import D

    idx_df = D.features(
        [p0.BENCH],
        ["$close"],
        start_time=str(load_start.date()),
        end_time=oos_end,
        freq="day",
    )
    idx_df = idx_df.droplevel(0)
    idx_df.index = pd.DatetimeIndex(idx_df.index)
    full_days = [d for d in calendar if load_start <= d <= data_end]
    idx_df = idx_df.reindex(pd.DatetimeIndex(full_days))
    mkt_close = idx_df["$close"].to_numpy(dtype=float)

    stock = p0.load_price_panel(symbols, str(load_start.date()), oos_end)
    stock_close = stock["close"].reindex(pd.DatetimeIndex(full_days))
    dates = pd.DatetimeIndex(full_days)
    date_pos = {d: i for i, d in enumerate(dates)}
    close_cols = {c.lower(): c for c in stock_close.columns}

    # ----- 市场拐点 -----
    mkt_trend = p0.trend_21(mkt_close, p0.TREND_WIN)
    mkt_sigma = sigma_21(mkt_close)
    mkt_rows: List[Dict[str, Any]] = []
    for d in research_days:
        t = date_pos[d]
        rec = build_reversal_row(
            mkt_close,
            t,
            dates,
            mkt_trend[t],
            mkt_sigma[t],
            {"signal_date": str(d.date()), "instrument": p0.BENCH},
        )
        mkt_rows.append(rec)
    market_new = pd.DataFrame(mkt_rows)
    market_new.to_parquet(OUT / "labels" / "market_reversal_labels_v2.parquet", index=False)

    # ----- 个股拐点：全 PIT；覆盖率分母稍后用有效 T 收盘 -----
    close_np = {c.lower(): stock_close[c].to_numpy(dtype=float) for c in stock_close.columns}
    trend_cache = {k: p0.trend_21(v, p0.TREND_WIN) for k, v in close_np.items()}
    sigma_cache = {k: sigma_21(v) for k, v in close_np.items()}
    stock_rows: List[Dict[str, Any]] = []
    for d in research_days:
        t = date_pos[d]
        for code in membership_by_day[d]:
            key = code.lower()
            extra = {"signal_date": str(d.date()), "instrument": code}
            if key not in close_np:
                rec = {
                    **extra,
                    "trend": None,
                    "sigma_21": None,
                    "daily_std": None,
                    "barrier": None,
                    "status": "UNDETERMINED",
                    "candidate_direction": None,
                    "first_trigger_date": None,
                    "first_trigger_k": None,
                    "confirm_date": None,
                    "label_available_date": None,
                    "n_confirm_days_beyond": None,
                    "sqrt21_applied": True,
                    "formula_version": FORMULA_VERSION,
                    "uncomputable_reason": "missing_price_panel",
                    "valid_t_close": False,
                }
                stock_rows.append(rec)
                continue
            c_t = close_np[key][t]
            valid_t = bool(np.isfinite(c_t) and c_t > 0)
            rec = build_reversal_row(
                close_np[key],
                t,
                dates,
                trend_cache[key][t],
                sigma_cache[key][t],
                extra,
            )
            rec["valid_t_close"] = valid_t
            stock_rows.append(rec)
    stock_new = pd.DataFrame(stock_rows)
    stock_new.to_parquet(OUT / "labels" / "stock_reversal_labels_v2.parquet", index=False)

    # ----- R01 公式核验 -----
    src = Path(__file__).read_text(encoding="utf-8")
    code_has_sqrt = "SQRT21" in src and "daily[finite] * SQRT21" in src and "np.sqrt(21.0)" in src
    sample_mismatch = 0
    sample_n = 0
    # 市场全样本手工核对
    for rec in mkt_rows:
        t = date_pos[pd.Timestamp(rec["signal_date"])]
        daily, barrier = manual_check_barrier(mkt_close, t)
        sample_n += 1
        if rec["barrier"] is None and barrier is None:
            continue
        if rec["barrier"] is None or barrier is None or abs(float(rec["barrier"]) - float(barrier)) > 1e-12:
            sample_mismatch += 1
        if rec["sigma_21"] is not None and daily is not None:
            if abs(float(rec["sigma_21"]) - daily * SQRT21) > 1e-12:
                sample_mismatch += 1
    # 个股抽样 2000 条
    rng = np.random.default_rng(21)
    stock_idx = rng.choice(len(stock_new), size=min(2000, len(stock_new)), replace=False)
    stock_sample_mismatch = 0
    for i in stock_idx:
        rec = stock_new.iloc[int(i)]
        key = str(rec["instrument"]).lower()
        t = date_pos[pd.Timestamp(rec["signal_date"])]
        if key not in close_np:
            continue
        daily, barrier = manual_check_barrier(close_np[key], t)
        if pd.isna(rec["barrier"]) and barrier is None:
            continue
        if pd.isna(rec["barrier"]) or barrier is None or abs(float(rec["barrier"]) - float(barrier)) > 1e-10:
            stock_sample_mismatch += 1
    r01 = {
        "code_contains_sqrt21": bool(code_has_sqrt),
        "formula_version": FORMULA_VERSION,
        "sqrt21_value": SQRT21,
        "market_manual_checked": sample_n,
        "market_formula_mismatch": sample_mismatch,
        "stock_sample_checked": int(len(stock_idx)),
        "stock_formula_mismatch": stock_sample_mismatch,
        "all_new_rows_flag_sqrt21": bool(market_new["sqrt21_applied"].all() and stock_new["sqrt21_applied"].all()),
        "pass": bool(code_has_sqrt and sample_mismatch == 0 and stock_sample_mismatch == 0),
    }

    # ----- R02 / R03 覆盖率 -----
    stock_valid = stock_new[stock_new["valid_t_close"] == True].copy()  # noqa: E712
    market_cov = coverage_block(market_new)
    stock_cov = coverage_block(stock_valid)
    r02 = {
        "market_n": int(len(market_new)),
        "stock_n_all_pit": int(len(stock_new)),
        "stock_n_valid_t_close": int(len(stock_valid)),
        "market_status": market_cov["status_counts"],
        "stock_status_valid_t_close": stock_cov["status_counts"],
        "market_uncomputable_reasons": market_cov["uncomputable_reason_counts"],
        "stock_uncomputable_reasons": stock_cov["uncomputable_reason_counts"],
        "market_right_censor": market_cov["n_pending_candidate_window"],
        "stock_right_censor": stock_cov["n_pending_candidate_window"],
    }
    r03 = {"market": market_cov, "stock_valid_t_close": stock_cov}

    # ----- R04 时间对齐 -----
    market_align_fail = align_fail_count(market_new)
    stock_align_fail = align_fail_count(stock_new)
    r04 = {
        "market_align_fail": market_align_fail,
        "stock_align_fail": stock_align_fail,
        "pass": market_align_fail == 0 and stock_align_fail == 0,
    }

    # ----- R05 新旧差异 -----
    old_m = pd.read_parquet(PARENT_MARKET_REV)
    old_s = pd.read_parquet(PARENT_STOCK_REV)
    m_cmp = compare_old_new(old_m, market_new, ["signal_date"])
    s_cmp = compare_old_new(old_s, stock_new, ["signal_date", "instrument"])
    m_map = m_cmp.pop("merged")
    s_map = s_cmp.pop("merged")
    keep_cols_m = [
        c
        for c in m_map.columns
        if c.endswith("_old") or c.endswith("_new") or c in {"signal_date", "_merge"}
    ]
    m_map[keep_cols_m].to_parquet(OUT / "mapping" / "market_old_new_mapping.parquet", index=False)
    # 个股映射较大，只保留关键列
    s_keep = [
        "signal_date",
        "instrument",
        "_merge",
        "status_old",
        "status_new",
        "first_trigger_date_old",
        "first_trigger_date_new",
        "barrier_old",
        "barrier_new",
        "confirm_date_old",
        "confirm_date_new",
    ]
    s_map[[c for c in s_keep if c in s_map.columns]].to_parquet(
        OUT / "mapping" / "stock_old_new_mapping.parquet", index=False
    )
    r05 = {"market": m_cmp, "stock": s_cmp}

    # ----- R06 复现性：重读 + 市场全量重算 + 个股抽样重算 -----
    reload_m = pd.read_parquet(OUT / "labels" / "market_reversal_labels_v2.parquet")
    reload_s = pd.read_parquet(OUT / "labels" / "stock_reversal_labels_v2.parquet")
    reread_m_mismatch = int((reload_m["status"].astype(str) != market_new["status"].astype(str)).sum())
    reread_s_mismatch = int((reload_s["status"].astype(str) != stock_new["status"].astype(str)).sum())
    regen_m_mismatch = 0
    for rec in mkt_rows:
        t = date_pos[pd.Timestamp(rec["signal_date"])]
        rec2 = build_reversal_row(
            mkt_close,
            t,
            dates,
            mkt_trend[t],
            mkt_sigma[t],
            {"signal_date": rec["signal_date"], "instrument": p0.BENCH},
        )
        if rec2["status"] != rec["status"] or rec2["first_trigger_date"] != rec["first_trigger_date"]:
            regen_m_mismatch += 1
    regen_s_mismatch = 0
    for i in stock_idx:
        rec = stock_new.iloc[int(i)]
        key = str(rec["instrument"]).lower()
        t = date_pos[pd.Timestamp(rec["signal_date"])]
        if key not in close_np:
            continue
        rec2 = build_reversal_row(
            close_np[key],
            t,
            dates,
            trend_cache[key][t],
            sigma_cache[key][t],
            {"signal_date": rec["signal_date"], "instrument": rec["instrument"]},
        )
        if rec2["status"] != rec["status"]:
            regen_s_mismatch += 1
    r06 = {
        "reread_market_status_mismatch": reread_m_mismatch,
        "reread_stock_status_mismatch": reread_s_mismatch,
        "regen_market_mismatch": regen_m_mismatch,
        "regen_stock_sample_mismatch": regen_s_mismatch,
        "pass": reread_m_mismatch == 0 and reread_s_mismatch == 0 and regen_m_mismatch == 0 and regen_s_mismatch == 0,
    }

    parent_after = {
        "market_rev": file_fingerprint(PARENT_MARKET_REV),
        "stock_rev": file_fingerprint(PARENT_STOCK_REV),
        "market_dir": file_fingerprint(PARENT_MARKET_DIR),
        "stock_dir": file_fingerprint(PARENT_STOCK_DIR),
        "parent_gate": file_fingerprint(PARENT_GATE),
    }
    parent_untouched = parent_before == parent_after
    after_fwd = snapshot_forward()
    forward_untouched = before_fwd == after_fwd and len(before_fwd) > 0

    fail_reasons: List[str] = []
    cond_reasons: List[str] = []
    if not r01["pass"]:
        fail_reasons.append("公式核验失败或未包含 sqrt(21)")
    if not r04["pass"]:
        fail_reasons.append("时间戳对齐失败")
    if not r06["pass"]:
        fail_reasons.append("复现性不一致")
    if not parent_untouched:
        fail_reasons.append("父包旧标签或方向标签被改动")
    if not forward_untouched:
        fail_reasons.append("Forward 指纹变化")
    if m_cmp["n_only_old"] or m_cmp["n_only_new"] or s_cmp["n_only_old"] or s_cmp["n_only_new"]:
        fail_reasons.append("新旧标签无法一一映射")
    for name, cov in (("market", market_cov), ("stock", stock_cov)):
        for g, ok in cov["gates"].items():
            if not ok:
                cond_reasons.append(f"{name} {g} 覆盖率未达标")

    if fail_reasons:
        verdict = "FAIL"
    elif cond_reasons:
        verdict = "CONDITIONAL"
    else:
        verdict = "PASS"

    parent_gate_suggestion = "PASS" if verdict == "PASS" else "CONDITIONAL"
    # 本包即使 PASS 也只给建议，不改父包 Gate
    gate = {
        "package": PACKAGE,
        "project": PROJECT,
        "parent_package": p0.PACKAGE,
        "regeneration_authorized": True,
        "phase1_authorized": False,
        "phase1a_authorized": False,
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "parent_artifacts_untouched": parent_untouched,
        "formula_version": FORMULA_VERSION,
        "sqrt21_applied": True,
        "verdict": verdict,
        "parent_phase0_gate_unchanged": "CONDITIONAL",
        "parent_phase0_gate_suggestion": parent_gate_suggestion,
        "fail_reasons": fail_reasons,
        "conditional_reasons": cond_reasons,
        "r01": r01,
        "r02": r02,
        "r03": {
            "market_trend_coverage": market_cov["trend_coverage"],
            "market_vol_coverage": market_cov["vol_coverage"],
            "market_candidate_coverage": market_cov["candidate_coverage"],
            "stock_trend_coverage": stock_cov["trend_coverage"],
            "stock_vol_coverage": stock_cov["vol_coverage"],
            "stock_candidate_coverage": stock_cov["candidate_coverage"],
            "market_confirm_observable": market_cov["confirm_observable_coverage"],
            "stock_confirm_observable": stock_cov["confirm_observable_coverage"],
        },
        "r04": r04,
        "r05": {
            "market_n_status_changed": m_cmp["n_status_changed"],
            "stock_n_status_changed": s_cmp["n_status_changed"],
            "market_n_trigger_changed": m_cmp["n_trigger_date_changed"],
            "stock_n_trigger_changed": s_cmp["n_trigger_date_changed"],
        },
        "r06": r06,
        "n_market_new": int(len(market_new)),
        "n_stock_new": int(len(stock_new)),
        "n_stock_barrier": int(stock_new["barrier"].notna().sum()),
        "data_end": oos_end,
        "runtime_sec": (datetime.now() - t0).total_seconds(),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "parent_fingerprint_before": parent_before,
        "parent_fingerprint_after": parent_after,
    }
    _write_json(OUT / "gate.json", gate)
    _write_json(OUT / "r01_formula_audit.json", r01)
    _write_json(OUT / "r02_label_integrity.json", r02)
    _write_json(OUT / "r03_coverage.json", r03)
    _write_json(OUT / "r04_time_alignment.json", r04)
    _write_json(OUT / "r05_old_new_diff.json", r05)
    _write_json(OUT / "r06_reproducibility.json", r06)
    _write_json(
        OUT / "labels" / "reversal_label_schema_v2.json",
        {
            "formula_version": FORMULA_VERSION,
            "trend": "Close_t/Close_t-21 - 1",
            "sigma": "Std(logret,21,ddof=1)*sqrt(21)",
            "barrier": "1.5 * sigma",
            "candidate_horizon": 21,
            "confirm_window_after_trigger": 5,
            "confirm_need_days": 3,
        },
    )

    lines = [
        f"# {PACKAGE}",
        "",
        f"- 总 Gate：**{verdict}**",
        f"- 父包 Phase 0 当前仍为 CONDITIONAL；本包建议：{parent_gate_suggestion}",
        "- Phase 1 授权：false",
        "- Paper=NO；Live=NO",
        f"- Forward 未改：{str(forward_untouched).lower()}",
        f"- 父包旧标签/方向标签未改：{str(parent_untouched).lower()}",
        f"- 公式：`{FORMULA_VERSION}`",
        f"- 数据末日：{oos_end}",
        "",
        "## 新标签",
        "",
        f"- 市场新标签条数：{len(market_new)}",
        f"- 个股新标签条数：{len(stock_new)}；有效 T 收盘：{len(stock_valid)}；已计算 barrier：{int(stock_new['barrier'].notna().sum())}",
        "",
        "## R01 公式核验",
        "",
        f"- 代码含 sqrt(21)：{r01['code_contains_sqrt21']}",
        f"- 市场手工核对不一致：{r01['market_formula_mismatch']}",
        f"- 个股抽样不一致：{r01['stock_formula_mismatch']}",
        "",
        "## R03 覆盖率",
        "",
        f"- 市场趋势/波动/候选：{market_cov['trend_coverage']} / {market_cov['vol_coverage']} / {market_cov['candidate_coverage']}",
        f"- 个股趋势/波动/候选（有效 T 收盘，候选分母排除右删失）：{stock_cov['trend_coverage']} / {stock_cov['vol_coverage']} / {stock_cov['candidate_coverage']}",
        f"- 确认窗可观察 市场/个股：{market_cov['confirm_observable_coverage']} / {stock_cov['confirm_observable_coverage']}",
        f"- 右删失 市场/个股：{market_cov['n_pending_candidate_window']} / {stock_cov['n_pending_candidate_window']}",
        "",
        "## 状态分布",
        "",
        f"- 市场：{market_cov['status_counts']}",
        f"- 个股有效收盘：{stock_cov['status_counts']}",
        "",
        "## R05 新旧差异",
        "",
        f"- 市场状态变化：{m_cmp['n_status_changed']}；触发日变化：{m_cmp['n_trigger_date_changed']}",
        f"- 个股状态变化：{s_cmp['n_status_changed']}；触发日变化：{s_cmp['n_trigger_date_changed']}",
        f"- 变化原因：{m_cmp['change_reason']}",
        "",
        "## R04 / R06",
        "",
        f"- 时间对齐失败 市场/个股：{market_align_fail} / {stock_align_fail}",
        f"- 复现：{r06}",
        "",
        "## 失败 / 条件原因",
        "",
        f"- FAIL：{fail_reasons if fail_reasons else '无'}",
        f"- CONDITIONAL：{cond_reasons if cond_reasons else '无'}",
        "",
        "本包即使 PASS，也不得自行把父包 Phase 0 改判为 PASS，也不得启动 Phase 1。",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"verdict": verdict, "parent_suggestion": parent_gate_suggestion, "out": str(OUT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
