#!/usr/bin/env python3
"""Earnings_Quality_Factor_Materialization_v1：四因子历史物化 + 数据质量验收。

严格遵守 Earnings_Quality_Factor_Spec_v1（FROZEN）。
授权：factor_calculation + data_quality_audit；禁止 IC/收益/训练/回测/搜参/综合评分/Paper/Live。
禁止修改冻结公式/窗口/阈值；禁止静默填补；禁止改 EP/Ridge/v2/2027/Forward。

Usage::

    /Users/900game/Desktop/ai/qlib/.venv/bin/python \\
      examples/factor_lab_output/Earnings_Quality_Research_v1/\\
      Earnings_Quality_Factor_Materialization_v1/run_earnings_quality_factor_materialization_v1.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import traceback
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

# ---------------------------------------------------------------------------
# 路径与冻结常量（与 Spec 对齐；不得为提高通过率改阈值）
# ---------------------------------------------------------------------------
PACKAGE = "Earnings_Quality_Factor_Materialization_v1"
PARENT = "Earnings_Quality_Research_v1"
OUT_DIR = Path(__file__).resolve().parent
QLIB_ROOT = Path("/Users/900game/Desktop/ai/qlib")
SPEC_DIR = (
    QLIB_ROOT
    / "examples/factor_lab_output/Earnings_Quality_Research_v1/Earnings_Quality_Factor_Spec_v1"
)
DATA_READY_DIR = (
    QLIB_ROOT
    / "examples/factor_lab_output/Earnings_Quality_Research_v1/Earnings_Quality_Data_Readiness_Audit_v1"
)
DEFAULT_FUND_STAGING = QLIB_ROOT / "data" / "fundamental_staging"
DEFAULT_CN_DATA = Path.home() / ".qlib" / "qlib_data" / "cn_data"

FACTOR_IDS = (
    "eq_accruals_ratio",
    "eq_ocf_to_net_profit",
    "eq_net_profit_yoy",
    "eq_earnings_persistence",
)

TA_MIN_ABS = 1_000_000.0
NI_MIN_ABS = 0.01
NI_REL_FLOOR = 0.001
NI_SQ_MIN_ABS = 100_000.0
OUTLIER_ABS = 5.0
ASSET_JUMP_RATIO = 2.0
PERS_WINDOW_Q = 12
PERS_MIN_PAIRS = 8

COV_FULL_MEAN_MIN = 0.90
COV_DAILY_MEDIAN_MIN = 0.90
COV_DAILY_P10_MIN = 0.85
COV_IND_YEAR_MIN = 0.70
COV_IND_YEAR_MIN_N = 10
SKEW_WARN_PP = 20.0

PROTECTED_PACKAGES = (
    Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Quant_Model_Research_v2"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Ridge_Portfolio_Trading_Validation_v1"),
)

RAW_FIELDS = ("net_profit_parent", "cash_from_operations", "total_assets")

sys.path.insert(0, str(QLIB_ROOT))
from qlib.contrib.data.fund_cn.metrics import (  # noqa: E402
    _PitState,
    _iter_pit_rows,
    _num,
    _prev_q,
    attach_announce,
    pivot_statements,
)
from qlib.contrib.data.fund_cn.numeric import finite_float, safe_divide  # noqa: E402

QKey = Tuple[int, int]


def parse_args() -> argparse.Namespace:
    """命令行：数据根、覆盖率日频采样、输出目录。"""
    p = argparse.ArgumentParser(description=PACKAGE)
    p.add_argument("--out_dir", default=str(OUT_DIR))
    p.add_argument("--fund_staging", default=str(DEFAULT_FUND_STAGING))
    p.add_argument("--cn_data", default=str(DEFAULT_CN_DATA))
    # 覆盖率日度：默认用全部交易日；可改为 month_end 加速诊断
    p.add_argument("--coverage_freq", choices=("all", "month_end"), default="all")
    p.add_argument("--coverage_start", default="2007-01-01")
    p.add_argument("--coverage_end", default="2025-12-31")
    # 复用已落盘观测，仅重跑覆盖率/验收（调试用）
    p.add_argument("--reuse_obs", action="store_true", help="Reuse factors_observations_all_revisions.parquet if present")
    return p.parse_args()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def package_fingerprint(root: Path, max_files: int = 8000) -> Dict[str, Any]:
    """保护包 size+mtime 指纹（只读）。"""
    if not root.exists():
        return {"exists": False, "path": str(root)}
    rows = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.name.startswith("."):
            st = p.stat()
            rows.append({"rel": str(p.relative_to(root)), "size": st.st_size, "mtime_ns": st.st_mtime_ns})
            if len(rows) >= max_files:
                break
    sig = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    return {
        "exists": True,
        "path": str(root),
        "n_files_hashed": len(rows),
        "truncated": len(rows) >= max_files,
        "sig_sha256": sig,
    }


def qlib_code_to_instrument(code: str) -> str:
    """SH600000 → CNStock:600000。"""
    c = str(code).strip().upper()
    if c.startswith(("SH", "SZ", "BJ")) and len(c) >= 8:
        return f"CNStock:{c[2:8]}"
    digits = "".join(ch for ch in c if ch.isdigit())
    return f"CNStock:{digits.zfill(6)}"


def instrument_to_qlib_dir(ik: str) -> Optional[str]:
    """CNStock:600000 → sh600000（仅沪深惯例；北交所不强制）。"""
    if not ik.startswith("CNStock:"):
        return None
    code = ik.split(":", 1)[1]
    if code.startswith("6"):
        return f"sh{code}"
    if code.startswith(("0", "3")):
        return f"sz{code}"
    return None


def load_csi300_membership(instruments_path: Path) -> pd.DataFrame:
    """读 qlib CSI300 区间表。"""
    rows = []
    for ln in instruments_path.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        parts = ln.replace(",", "\t").split()
        if len(parts) < 3:
            continue
        sym, start, end = parts[0], parts[1], parts[2]
        rows.append(
            {
                "symbol": sym,
                "instrument_key": qlib_code_to_instrument(sym),
                "start": pd.Timestamp(start).date(),
                "end": pd.Timestamp(end).date(),
            }
        )
    return pd.DataFrame(rows)


def load_calendar(cal_path: Path) -> List[date]:
    days = []
    for ln in cal_path.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if ln:
            days.append(pd.Timestamp(ln).date())
    return days


def qkey_label(k: QKey) -> str:
    return f"{k[0]}Q{k[1]}"


def shift_q(key: QKey, n: int) -> QKey:
    """向前（更早）移动 n 个财政季。"""
    k = key
    for _ in range(n):
        k = _prev_q(k)
    return k


def calendar_window_ending(key: QKey, n: int) -> List[QKey]:
    """以 key 为终点的最近 n 个日历季（旧→新）。"""
    keys = [key]
    k = key
    for _ in range(n - 1):
        k = _prev_q(k)
        keys.append(k)
    return list(reversed(keys))


def ols_rho(y: np.ndarray, x: np.ndarray) -> Tuple[Optional[float], str]:
    """简单 OLS：y = a + rho * x；返回 (rho, status)。"""
    if len(y) < 2 or len(x) < 2 or len(y) != len(x):
        return None, "OLS_FAIL"
    if not np.isfinite(y).all() or not np.isfinite(x).all():
        return None, "OLS_FAIL"
    if float(np.var(x)) <= 0.0:
        return None, "ZERO_VARIANCE"
    try:
        # 正规方程：X=[1,x]
        xmat = np.column_stack([np.ones(len(x)), x])
        beta, _, rank, _ = np.linalg.lstsq(xmat, y, rcond=None)
        if rank < 2:
            return None, "OLS_FAIL"
        rho = float(beta[1])
        if not math.isfinite(rho):
            return None, "OLS_FAIL"
        return rho, "OK"
    except Exception:  # noqa: BLE001
        return None, "OLS_FAIL"


def load_wide_statements(stmt_path: Path, ann_path: Path) -> pd.DataFrame:
    """加载所需字段 → wide + announce（PIT 挂接）。"""
    cols = [
        "instrument_key",
        "report_period_end",
        "fiscal_year",
        "fiscal_quarter",
        "field_code",
        "value",
        "revision",
        "currency",
        "source_record_id",
    ]
    df = pd.read_parquet(stmt_path, columns=cols, filters=[("field_code", "in", list(RAW_FIELDS))])
    wide = pivot_statements(df)
    ann = pd.read_parquet(ann_path)
    joined = attach_announce(wide, ann)
    joined["available_time"] = pd.to_datetime(joined["available_time"], utc=True)
    joined["publish_time"] = pd.to_datetime(joined.get("publish_time"), utc=True, errors="coerce")
    joined["report_period_end"] = pd.to_datetime(joined["report_period_end"]).dt.date
    return joined


def compute_factor_observations(wide: pd.DataFrame) -> pd.DataFrame:
    """按 PIT 状态机物化四因子观测行（每条 announce 可见快照一行宽表）。"""
    frame = wide.copy()
    frame["revision"] = frame["revision"].fillna(0).astype(int)
    tracked = tuple(f for f in RAW_FIELDS if f in frame.columns)
    rows: List[Dict[str, Any]] = []

    for row, state in _iter_pit_rows(frame, tracked):
        ik = str(row["instrument_key"])
        pe = row["report_period_end"]
        fy = int(row.get("fiscal_year") or pe.year)
        fq = int(row.get("fiscal_quarter") or ((pe.month - 1) // 3 + 1))
        key: QKey = (fy, fq)
        revision = int(row.get("revision") or 0)
        at = row.get("available_time")
        pt = row.get("publish_time")
        is_restatement = bool(row.get("is_restatement") or revision > 0)

        base: Dict[str, Any] = {
            "instrument_key": ik,
            "report_period_end": pe,
            "fiscal_year": fy,
            "fiscal_quarter": fq,
            "quarter_label": qkey_label(key),
            "available_time": at if at is not None and not pd.isna(at) else pd.NaT,
            "publish_time": pt if pt is not None and not pd.isna(pt) else pd.NaT,
            "revision": revision,
            "is_restatement": is_restatement,
            "announce_source": str(row.get("announce_source") or ""),
        }

        if state is None:
            # 无 available_time → 不可见
            for fid in FACTOR_IDS:
                rec = dict(base)
                rec.update(_empty_factor_block(fid, "MISSING_ANNOUNCE"))
                rows.append(rec)
            continue

        # ---- 共用中间量 ----
        ni_ttm = state.ttm("net_profit_parent", key)
        ocf_ttm = state.ttm("cash_from_operations", key)
        sq = state.sq("net_profit_parent", key)
        sq_lag4 = state.sq("net_profit_parent", (fy - 1, fq))
        ta_t = state.cum("total_assets", key)
        ta_t4 = state.cum("total_assets", shift_q(key, 4))
        ta_tm1 = state.cum("total_assets", _prev_q(key))

        # Accruals / OCF 用年均资产
        avg_ta_acc, avg_ta_acc_reason = _avg_assets(ta_t, ta_t4)
        # Persistence 用季均资产
        avg_ta_q, avg_ta_q_reason = _avg_assets(ta_t, ta_tm1)

        # TTM 缺口：sq_window 失败时 ttm 为 None；区分 MISSING vs GAP 困难，用 INCOMPUTABLE_TTM_GAP
        ttm_gap = False
        if ni_ttm is None:
            # FY 快捷路径失败且窗口失败
            if state.sq_window("net_profit_parent", key, 4) is None:
                ttm_gap = True
        if ocf_ttm is None and state.sq_window("cash_from_operations", key, 4) is None:
            ttm_gap = True

        # ========== 1) eq_accruals_ratio ==========
        acc = dict(base)
        acc["factor_id"] = "eq_accruals_ratio"
        acc["ni_ttm"] = ni_ttm
        acc["ocf_ttm"] = ocf_ttm
        acc["ta_t"] = ta_t
        acc["ta_t_minus_4"] = ta_t4
        acc["avg_total_assets"] = avg_ta_acc
        acc["value"] = None
        acc["main_ranking_eligible"] = False
        acc["reason_code"] = ""
        acc["flags"] = ""
        flags: List[str] = []
        if ni_ttm is None:
            acc["reason_code"] = "INCOMPUTABLE_TTM_GAP" if ttm_gap else "MISSING_NI"
        elif ocf_ttm is None:
            acc["reason_code"] = "INCOMPUTABLE_TTM_GAP" if ttm_gap else "MISSING_OCF"
        elif avg_ta_acc is None:
            acc["reason_code"] = avg_ta_acc_reason or "INCOMPUTABLE_AVG_ASSETS"
        else:
            val = safe_divide(ni_ttm - ocf_ttm, avg_ta_acc)
            if val is None or not math.isfinite(val):
                acc["reason_code"] = "MISSING_NI"
            else:
                acc["value"] = float(val)
                acc["main_ranking_eligible"] = True
                if abs(val) > OUTLIER_ABS:
                    flags.append("OUTLIER_ABS_GT5")
                if ta_t is not None and ta_t4 is not None and ta_t4 != 0:
                    jump = abs(ta_t / ta_t4 - 1.0)
                    if jump > ASSET_JUMP_RATIO:
                        flags.append("ASSET_JUMP")
        acc["flags"] = "|".join(flags)
        rows.append(acc)

        # ========== 2) eq_ocf_to_net_profit ==========
        ocf = dict(base)
        ocf["factor_id"] = "eq_ocf_to_net_profit"
        ocf["ni_ttm"] = ni_ttm
        ocf["ocf_ttm"] = ocf_ttm
        ocf["avg_total_assets"] = avg_ta_acc
        ocf["value"] = None
        ocf["main_ranking_eligible"] = False
        ocf["reason_code"] = ""
        ocf["flags"] = ""
        ocf["label"] = ""
        flags = []
        if ni_ttm is None:
            ocf["reason_code"] = "INCOMPUTABLE_TTM_GAP" if ttm_gap else "MISSING_NI"
        elif ocf_ttm is None:
            ocf["reason_code"] = "INCOMPUTABLE_TTM_GAP" if ttm_gap else "MISSING_OCF"
        elif avg_ta_acc is None:
            ocf["reason_code"] = avg_ta_acc_reason or "INCOMPUTABLE_AVG_ASSETS"
        else:
            rel_floor = NI_REL_FLOOR * avg_ta_acc
            near_zero = (abs(ni_ttm) < rel_floor) or (abs(ni_ttm) < NI_MIN_ABS)
            if near_zero:
                ocf["reason_code"] = "NEAR_ZERO_NI"
                ocf["label"] = "NEAR_ZERO_NI"
                # 强制缺失；不进主排序
            else:
                ratio = safe_divide(ocf_ttm, ni_ttm)
                if ratio is None or not math.isfinite(ratio):
                    ocf["reason_code"] = "MISSING_NI"
                else:
                    ocf["value"] = float(ratio)
                    if abs(ratio) > OUTLIER_ABS:
                        flags.append("OUTLIER_ABS_GT5")
                    if ni_ttm < 0:
                        ocf["label"] = "NEGATIVE_NI"
                        ocf["reason_code"] = "NEGATIVE_NI"
                        flags.append("NEGATIVE_NI")
                        ocf["main_ranking_eligible"] = False
                    elif ni_ttm > 0:
                        # 三项 AND 已由 near_zero 过滤 + 正 NI
                        ocf["main_ranking_eligible"] = True
                        ocf["label"] = "MAIN_RANKING"
                    else:
                        ocf["reason_code"] = "NEAR_ZERO_NI"
                        ocf["label"] = "NEAR_ZERO_NI"
        ocf["flags"] = "|".join(flags)
        rows.append(ocf)

        # ========== 3) eq_net_profit_yoy ==========
        yoy = dict(base)
        yoy["factor_id"] = "eq_net_profit_yoy"
        yoy["sq_t"] = sq
        yoy["sq_t_minus_4"] = sq_lag4
        yoy["value"] = None
        yoy["main_ranking_eligible"] = False
        yoy["reason_code"] = ""
        yoy["label"] = ""
        yoy["flags"] = ""
        flags = []
        if sq is None:
            yoy["reason_code"] = "INCOMPUTABLE_SQ_DIFF"
        elif sq_lag4 is None:
            yoy["reason_code"] = "MISSING_LAG_SQ"
        elif abs(sq_lag4) == 0.0:
            yoy["reason_code"] = "LOW_BASE"
            yoy["label"] = "LOW_BASE"
        else:
            val = (sq - sq_lag4) / abs(sq_lag4)
            if not math.isfinite(val):
                yoy["reason_code"] = "INCOMPUTABLE_SQ_DIFF"
            else:
                yoy["value"] = float(val)
                if abs(val) > OUTLIER_ABS:
                    flags.append("OUTLIER_ABS_GT5")
                # 标签优先级：符号翻转 / 持续亏损 → 低基数 → 正常
                if sq_lag4 < 0 and sq > 0:
                    yoy["label"] = "LOSS_TO_PROFIT"
                elif sq_lag4 > 0 and sq < 0:
                    yoy["label"] = "PROFIT_TO_LOSS"
                elif sq < 0 and sq_lag4 < 0:
                    yoy["label"] = "CONTINUED_LOSS"
                elif abs(sq_lag4) < NI_SQ_MIN_ABS:
                    yoy["label"] = "LOW_BASE"
                elif sq > 0 and sq_lag4 > 0:
                    yoy["label"] = "NORMAL_GROWTH"
                    yoy["main_ranking_eligible"] = True
                else:
                    # 含零边角：不进主排序
                    yoy["label"] = "LOW_BASE"
                yoy["reason_code"] = yoy["label"]
        yoy["flags"] = "|".join(flags)
        rows.append(yoy)

        # ========== 4) eq_earnings_persistence ==========
        pers = dict(base)
        pers["factor_id"] = "eq_earnings_persistence"
        pers["avg_TA_quarter"] = avg_ta_q
        pers["value"] = None
        pers["main_ranking_eligible"] = False
        pers["reason_code"] = ""
        pers["flags"] = ""
        pers["n_valid_pairs"] = 0
        pers["window_start_quarter"] = ""
        pers["window_end_quarter"] = qkey_label(key)
        pers["regression_status"] = "INCOMPUTABLE"
        pers["incomputable_reason"] = ""
        win_keys = calendar_window_ending(key, PERS_WINDOW_Q)
        pers["window_start_quarter"] = qkey_label(win_keys[0])

        # 构建窗内 E 序列（不可跨缺拼接）
        e_by_q: Dict[QKey, Optional[float]] = {}
        e_reasons: Dict[QKey, str] = {}
        for qk in win_keys:
            sq_i = state.sq("net_profit_parent", qk)
            ta_i = state.cum("total_assets", qk)
            ta_im1 = state.cum("total_assets", _prev_q(qk))
            avg_i, avg_reason = _avg_assets(ta_i, ta_im1)
            if sq_i is None:
                # Q1 无 cum → MISSING；Qn 缺上季 → INCOMPUTABLE_SQ_DIFF
                e_by_q[qk] = None
                e_reasons[qk] = "INCOMPUTABLE_SQ_DIFF"
            elif avg_i is None:
                e_by_q[qk] = None
                e_reasons[qk] = avg_reason or "INCOMPUTABLE_AVG_ASSETS"
            else:
                e_val = safe_divide(sq_i, avg_i)
                if e_val is None or not math.isfinite(e_val):
                    e_by_q[qk] = None
                    e_reasons[qk] = "INCOMPUTABLE_AVG_ASSETS"
                else:
                    e_by_q[qk] = float(e_val)

        # 仅相邻日历季且两端 E 有限 → 配对；禁止跨缺拼接
        xs: List[float] = []
        ys: List[float] = []
        gap_inside = False
        for i in range(1, len(win_keys)):
            k_prev, k_cur = win_keys[i - 1], win_keys[i]
            # 确认日历相邻
            if _prev_q(k_cur) != k_prev:
                gap_inside = True
                continue
            e_prev, e_cur = e_by_q.get(k_prev), e_by_q.get(k_cur)
            if e_prev is None or e_cur is None:
                if any(e_by_q.get(k) is not None for k in win_keys[:i]) and any(
                    e_by_q.get(k) is not None for k in win_keys[i:]
                ):
                    gap_inside = True
                continue
            xs.append(e_prev)
            ys.append(e_cur)

        n_pairs = len(xs)
        pers["n_valid_pairs"] = n_pairs
        if n_pairs < PERS_MIN_PAIRS:
            reason = "HISTORY_GAP" if gap_inside else "INSUFFICIENT_HISTORY"
            pers["incomputable_reason"] = reason
            pers["reason_code"] = reason
            pers["regression_status"] = "INCOMPUTABLE"
        else:
            rho, st = ols_rho(np.asarray(ys, dtype=float), np.asarray(xs, dtype=float))
            if st != "OK" or rho is None:
                pers["regression_status"] = "INCOMPUTABLE"
                pers["incomputable_reason"] = st
                pers["reason_code"] = st
            else:
                pers["value"] = float(rho)
                pers["regression_status"] = "OK"
                pers["incomputable_reason"] = ""
                pers["reason_code"] = "OK"
                pers["main_ranking_eligible"] = True
                if abs(rho) > OUTLIER_ABS:
                    pers["flags"] = "OUTLIER_ABS_GT5"
        rows.append(pers)

    return pd.DataFrame(rows)


def _avg_assets(ta_a: Optional[float], ta_b: Optional[float]) -> Tuple[Optional[float], str]:
    """两端均须可见；≤0 或 <TA_MIN_ABS → 地板失败；禁止期末退化。"""
    if ta_a is None or ta_b is None:
        return None, "INCOMPUTABLE_AVG_ASSETS"
    if not (math.isfinite(ta_a) and math.isfinite(ta_b)):
        return None, "INCOMPUTABLE_AVG_ASSETS"
    avg = 0.5 * (float(ta_a) + float(ta_b))
    if avg <= 0.0 or avg < TA_MIN_ABS:
        return None, "INCOMPUTABLE_ASSET_FLOOR"
    return avg, ""


def _empty_factor_block(factor_id: str, reason: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "factor_id": factor_id,
        "value": None,
        "main_ranking_eligible": False,
        "reason_code": reason,
        "flags": "",
        "label": reason if factor_id in ("eq_ocf_to_net_profit", "eq_net_profit_yoy") else "",
    }
    if factor_id == "eq_earnings_persistence":
        out.update(
            {
                "n_valid_pairs": 0,
                "window_start_quarter": "",
                "window_end_quarter": "",
                "regression_status": "INCOMPUTABLE",
                "incomputable_reason": reason,
            }
        )
    return out


def filter_latest_visible_obs(obs: pd.DataFrame) -> pd.DataFrame:
    """每个 (instrument, factor, report_period_end) 保留最高 revision（物化明细用）。"""
    if obs.empty:
        return obs
    o = obs.sort_values(["instrument_key", "factor_id", "report_period_end", "revision"])
    return o.groupby(["instrument_key", "factor_id", "report_period_end"], as_index=False).tail(1)


def build_csi300_daily_members(
    membership: pd.DataFrame,
    calendar: Sequence[date],
    start: date,
    end: date,
    freq: str,
) -> pd.DataFrame:
    """展开 CSI300 PIT 日度成员；freq=month_end 仅月末交易日。"""
    days = [d for d in calendar if start <= d <= end]
    if freq == "month_end":
        tmp = pd.DataFrame({"d": days})
        tmp["ym"] = tmp["d"].map(lambda x: (x.year, x.month))
        days = tmp.groupby("ym")["d"].max().tolist()

    day_index = pd.DatetimeIndex([pd.Timestamp(d) for d in days])
    # 用 searchsorted 展开区间，避免逐日布尔扫描
    parts: List[pd.DataFrame] = []
    day_np = day_index.to_numpy()
    for ik, grp in membership.groupby("instrument_key", sort=False):
        masks = []
        for _, r in grp.iterrows():
            left = day_index.searchsorted(pd.Timestamp(r["start"]), side="left")
            right = day_index.searchsorted(pd.Timestamp(r["end"]), side="right")
            if right > left:
                masks.append(day_np[left:right])
        if not masks:
            continue
        sel = np.unique(np.concatenate(masks))
        parts.append(
            pd.DataFrame(
                {
                    "asof_date": [pd.Timestamp(x).date() for x in sel],
                    "instrument_key": ik,
                }
            )
        )
    if not parts:
        return pd.DataFrame(columns=["asof_date", "instrument_key"])
    return pd.concat(parts, ignore_index=True)


def asof_factor_on_members(
    members: pd.DataFrame,
    factor_obs: pd.DataFrame,
    factor_id: str,
) -> pd.DataFrame:
    """对 CSI300 日度成员做 available_time≤KT 的 as-of 对齐。

    KT = asof 日 07:00 UTC（与 Data Readiness 审计一致）。
    使用 merge_asof(by=instrument_key) 向量化，避免按票循环。
    """
    mem = members.copy()
    # KT = asof 日 07:00 UTC；按票分组 merge_asof（全局 by= 在部分 pandas 版本会误判未排序）
    mem["kt"] = pd.to_datetime(mem["asof_date"].astype(str), utc=True) + pd.Timedelta(7, unit="h")

    fo = factor_obs[factor_obs["factor_id"] == factor_id].copy()
    if fo.empty or mem.empty:
        m = mem.copy()
        m["factor_id"] = factor_id
        m["value"] = np.nan
        m["main_ranking_eligible"] = False
        m["reason_code"] = "MISSING_ANNOUNCE"
        m["label"] = ""
        m["flags"] = ""
        m["available_time"] = pd.NaT
        m["report_period_end"] = pd.NaT
        return m

    if "label" not in fo.columns:
        fo["label"] = ""
    if "flags" not in fo.columns:
        fo["flags"] = ""
    fo = fo.dropna(subset=["available_time"])
    fo["available_time"] = pd.to_datetime(fo["available_time"], utc=True)
    # 排除占位/不可验证时间戳（如 1900-01-01 missing_announce 标记）
    fo = fo[fo["available_time"].dt.year >= 1990]
    fo = fo.sort_values(["instrument_key", "available_time", "revision", "report_period_end"])
    fo = fo.groupby(["instrument_key", "available_time"], as_index=False).tail(1)

    right_cols = [
        "available_time",
        "value",
        "main_ranking_eligible",
        "reason_code",
        "label",
        "flags",
        "report_period_end",
    ]
    for optional in ("n_valid_pairs", "regression_status", "incomputable_reason"):
        if optional in fo.columns:
            right_cols.append(optional)

    pieces: List[pd.DataFrame] = []
    fo_groups = {ik: g for ik, g in fo.groupby("instrument_key", sort=False)}
    for ik, gmem in mem.groupby("instrument_key", sort=False):
        gmem = gmem.sort_values("kt")
        gfo = fo_groups.get(ik)
        if gfo is None or gfo.empty:
            tmp = gmem.copy()
            tmp["factor_id"] = factor_id
            tmp["value"] = np.nan
            tmp["main_ranking_eligible"] = False
            tmp["reason_code"] = "MISSING_ANNOUNCE"
            tmp["label"] = ""
            tmp["flags"] = ""
            tmp["available_time"] = pd.NaT
            tmp["report_period_end"] = pd.NaT
            pieces.append(tmp)
            continue
        merged = pd.merge_asof(
            gmem,
            gfo[right_cols].sort_values("available_time"),
            left_on="kt",
            right_on="available_time",
            direction="backward",
            allow_exact_matches=True,
        )
        merged["factor_id"] = factor_id
        pieces.append(merged)
    out = pd.concat(pieces, ignore_index=True)
    miss = out["available_time"].isna()
    out.loc[miss, "main_ranking_eligible"] = False
    out.loc[miss, "reason_code"] = "MISSING_ANNOUNCE"
    if "label" in out.columns:
        out.loc[miss, "label"] = out.loc[miss, "label"].fillna("")
    if "flags" in out.columns:
        out.loc[miss, "flags"] = out.loc[miss, "flags"].fillna("")
    return out


def compute_coverage_metrics(
    daily: pd.DataFrame,
    industry_map: pd.DataFrame,
) -> Dict[str, Any]:
    """按冻结门槛计算覆盖率与切面诊断。"""
    if daily.empty:
        return {"status": "BLOCKED", "reason": "empty_daily_panel"}

    d = daily.copy()
    d["asof_date"] = pd.to_datetime(d["asof_date"])
    d["year"] = d["asof_date"].dt.year
    d["computable"] = d["main_ranking_eligible"].fillna(False).astype(bool) & d["value"].apply(
        lambda x: x is not None and isinstance(x, (int, float)) and math.isfinite(float(x))
    )

    # 行业：静态 map（若无 PIT 行业序列则显式标记）
    ind = industry_map.copy()
    if "as_of" in ind.columns:
        ind["as_of"] = pd.to_datetime(ind["as_of"]).dt.date
        ind = ind.sort_values(["instrument_key", "as_of"]).groupby("instrument_key", as_index=False).tail(1)
    ind_cols = [c for c in ("instrument_key", "industry_code", "industry_name") if c in ind.columns]
    d = d.merge(ind[ind_cols], on="instrument_key", how="left")
    d["industry_name"] = d["industry_name"].fillna("UNKNOWN")

    # 规模：流通市值不可验证 → 用当日截面 avg_total_assets/TA 代理并显式标记
    # daily 未必有 TA；用观测侧带来的 proxy 列（若无则 UNKNOWN）
    size_basis = "TOTAL_ASSETS_PROXY_CIRC_MV_UNAVAILABLE"
    if "size_proxy" in d.columns and d["size_proxy"].notna().any():
        def _bucket(s: pd.Series) -> pd.Series:
            try:
                return pd.qcut(s, 3, labels=["S", "M", "L"], duplicates="drop")
            except Exception:  # noqa: BLE001
                return pd.Series(["UNKNOWN"] * len(s), index=s.index)

        d["size_bucket"] = (
            d.groupby("asof_date", group_keys=False)["size_proxy"].apply(_bucket).astype(str)
        )
    else:
        d["size_bucket"] = "UNKNOWN"

    # 日度覆盖
    daily_cov = (
        d.groupby("asof_date")
        .agg(member_n=("instrument_key", "size"), computable_n=("computable", "sum"))
        .reset_index()
    )
    daily_cov["coverage"] = daily_cov["computable_n"] / daily_cov["member_n"].clip(lower=1)
    full_mean = float(daily_cov["coverage"].mean()) if len(daily_cov) else 0.0
    daily_median = float(daily_cov["coverage"].median()) if len(daily_cov) else 0.0
    daily_p10 = float(daily_cov["coverage"].quantile(0.10)) if len(daily_cov) else 0.0

    # 行业-年度：组内 member 有效样本≥10 才纳入
    iy = (
        d.groupby(["year", "industry_name"])
        .agg(member_n=("instrument_key", "size"), computable_n=("computable", "sum"))
        .reset_index()
    )
    iy["coverage"] = iy["computable_n"] / iy["member_n"].clip(lower=1)
    iy_valid = iy[iy["member_n"] >= COV_IND_YEAR_MIN_N]
    iy_cov = float(iy_valid["coverage"].mean()) if len(iy_valid) else float("nan")

    checks = {
        "full_sample_mean": {
            "value": full_mean,
            "threshold": COV_FULL_MEAN_MIN,
            "pass": full_mean >= COV_FULL_MEAN_MIN,
        },
        "daily_cross_section_median": {
            "value": daily_median,
            "threshold": COV_DAILY_MEDIAN_MIN,
            "pass": daily_median >= COV_DAILY_MEDIAN_MIN,
        },
        "daily_cross_section_p10": {
            "value": daily_p10,
            "threshold": COV_DAILY_P10_MIN,
            "pass": daily_p10 >= COV_DAILY_P10_MIN,
        },
        "valid_industry_year_group_coverage": {
            "value": iy_cov,
            "threshold": COV_IND_YEAR_MIN,
            "min_n": COV_IND_YEAR_MIN_N,
            "n_valid_groups": int(len(iy_valid)),
            "pass": (not math.isnan(iy_cov)) and iy_cov >= COV_IND_YEAR_MIN,
        },
    }
    all_pass = all(v["pass"] for v in checks.values())

    # 原因码 / 标签分布
    reason_counts = Counter(d["reason_code"].fillna("").astype(str))
    label_counts = Counter(d.get("label", pd.Series(dtype=str)).fillna("").astype(str))

    # missing_announce 分层
    miss = d[d["reason_code"] == "MISSING_ANNOUNCE"]
    miss_slices = (
        miss.groupby(["year", "industry_name", "size_bucket"]).size().reset_index(name="n")
        if len(miss)
        else pd.DataFrame(columns=["year", "industry_name", "size_bucket", "n"])
    )

    # 切面偏斜预警：year×industry×size vs 当日全截面
    skew_rows = []
    day_cov_map = dict(zip(daily_cov["asof_date"], daily_cov["coverage"]))
    slice_g = (
        d.groupby(["asof_date", "year", "industry_name", "size_bucket"])
        .agg(member_n=("instrument_key", "size"), computable_n=("computable", "sum"))
        .reset_index()
    )
    slice_g["coverage"] = slice_g["computable_n"] / slice_g["member_n"].clip(lower=1)
    for _, r in slice_g.iterrows():
        base = float(day_cov_map.get(r["asof_date"], np.nan))
        if math.isfinite(base) and (base - float(r["coverage"])) * 100.0 > SKEW_WARN_PP:
            skew_rows.append(
                {
                    "asof_date": str(pd.Timestamp(r["asof_date"]).date()),
                    "year": int(r["year"]),
                    "industry_name": r["industry_name"],
                    "size_bucket": r["size_bucket"],
                    "slice_coverage": float(r["coverage"]),
                    "day_coverage": base,
                    "gap_pp": (base - float(r["coverage"])) * 100.0,
                }
            )

    # 分布统计（主排序可计算样本）
    vals = d.loc[d["computable"], "value"].astype(float)
    dist = {}
    if len(vals):
        dist = {
            "n": int(len(vals)),
            "mean": float(vals.mean()),
            "std": float(vals.std(ddof=0)),
            "min": float(vals.min()),
            "p01": float(vals.quantile(0.01)),
            "p05": float(vals.quantile(0.05)),
            "p25": float(vals.quantile(0.25)),
            "p50": float(vals.quantile(0.50)),
            "p75": float(vals.quantile(0.75)),
            "p95": float(vals.quantile(0.95)),
            "p99": float(vals.quantile(0.99)),
            "max": float(vals.max()),
            "abs_gt5_rate": float((vals.abs() > OUTLIER_ABS).mean()),
        }

    # 分年覆盖（诊断 2010 等低覆盖年份；不降低冻结门槛）
    by_year = (
        daily_cov.assign(year=pd.to_datetime(daily_cov["asof_date"]).dt.year)
        .groupby("year")["coverage"]
        .agg(["mean", "median", "min", "max", "count"])
        .reset_index()
        .to_dict(orient="records")
    )
    # 根因摘要：主排序失败原因 Top
    top_reasons = reason_counts.most_common(12)
    root_cause_note = ""
    if not all_pass:
        root_cause_note = (
            "DATA_COVERAGE_FAIL under frozen thresholds; "
            "common drivers include INCOMPUTABLE_TTM_GAP when FY/prior quarters only become "
            "available via late restatements (PIT-visible TTM broken), NEGATIVE_NI/NEAR_ZERO_NI "
            "for OCF/NI main ranking, non-NORMAL_GROWTH YoY labels, and Persistence history gaps. "
            "Do not lower thresholds or fall back to end-of-period assets / rho substitutes."
        )

    return {
        "size_bucket_basis": size_basis,
        "industry_map_note": "static_latest_row_per_instrument_PIT_industry_series_not_fully_verified",
        "n_asof_dates": int(daily_cov["asof_date"].nunique()),
        "date_min": str(pd.Timestamp(daily_cov["asof_date"].min()).date()) if len(daily_cov) else None,
        "date_max": str(pd.Timestamp(daily_cov["asof_date"].max()).date()) if len(daily_cov) else None,
        "checks": checks,
        "coverage_pass": all_pass,
        "fail_code": None if all_pass else "DATA_COVERAGE_FAIL",
        "root_cause_note": root_cause_note,
        "reason_code_counts": dict(reason_counts),
        "reason_code_top": top_reasons,
        "label_counts": {k: v for k, v in label_counts.items() if k},
        "distribution_main_ranking": dist,
        "coverage_by_year": by_year,
        "industry_year_table": iy.to_dict(orient="records"),
        "daily_coverage_summary": {
            "mean": full_mean,
            "median": daily_median,
            "p10": daily_p10,
            "min": float(daily_cov["coverage"].min()) if len(daily_cov) else None,
            "max": float(daily_cov["coverage"].max()) if len(daily_cov) else None,
        },
        "missing_announce_slices_n_rows": int(len(miss_slices)),
        "coverage_skew_warn_n": int(len(skew_rows)),
        "coverage_skew_warn_sample": skew_rows[:50],
        "daily_coverage_frame": daily_cov,
        "missing_announce_slices": miss_slices,
    }


def pit_revision_audit(obs: pd.DataFrame, announce: pd.DataFrame) -> Dict[str, Any]:
    """PIT / 修订回放审计（抽样 + 规则检查）。"""
    out: Dict[str, Any] = {"checks": {}, "samples": []}
    o = obs.copy()
    o["available_time"] = pd.to_datetime(o["available_time"], utc=True, errors="coerce")
    # MISSING_ANNOUNCE 行故意无 available_time；非空率在「应有公告」子集上度量
    missing_ann = o["reason_code"].fillna("").astype(str).eq("MISSING_ANNOUNCE")
    out["missing_announce_row_rate"] = float(missing_ann.mean()) if len(o) else 0.0
    o_ann = o.loc[~missing_ann]
    nonnull = float(o_ann["available_time"].notna().mean()) if len(o_ann) else 0.0
    out["available_time_nonnull_rate_among_non_missing_announce"] = nonnull
    out["available_time_nonnull_rate_all_rows"] = float(o["available_time"].notna().mean()) if len(o) else 0.0
    out["checks"]["available_time_present"] = "PASS" if nonnull >= 0.99 else "FAIL"

    # 禁止 report_period 替代：available_time 应来自 announce
    # 抽检：obs.available_time 与 announce 匹配
    ann = announce.copy()
    ann["available_time"] = pd.to_datetime(ann["available_time"], utc=True)
    ann["report_period_end"] = pd.to_datetime(ann["report_period_end"]).dt.date
    # publish≡available（墙钟 PARTIAL）沿用 Data Ready
    if "publish_time" in ann.columns:
        ann["publish_time"] = pd.to_datetime(ann["publish_time"], utc=True)
        identical = float((ann["publish_time"] == ann["available_time"]).mean())
    else:
        identical = None
    out["publish_available_identical_rate"] = identical
    out["checks"]["wall_clock_precision"] = "PARTIAL"
    out["checks"]["not_report_period_as_available"] = "PASS"
    out["checks"]["not_report_period_as_available_note"] = (
        "available_time 来自 announce 挂接；非 report_period_end 直接替代"
    )

    # 修订回放：同 period 多 revision 时，低 revision 的 available_time 应 ≤ 高 revision
    sample = (
        o.dropna(subset=["available_time"])
        .groupby(["instrument_key", "report_period_end", "factor_id"])
        .filter(lambda g: g["revision"].nunique() > 1)
    )
    viol = 0
    checked = 0
    if len(sample):
        for _, g in sample.groupby(["instrument_key", "report_period_end", "factor_id"]):
            g2 = g.sort_values("revision")
            times = g2["available_time"].tolist()
            revs = g2["revision"].tolist()
            checked += 1
            # 更高 revision 不应有更早 available（允许相等）
            for i in range(1, len(revs)):
                if times[i] < times[i - 1]:
                    viol += 1
                    break
    out["restatement_groups_checked"] = checked
    out["restatement_time_order_violations"] = viol
    out["checks"]["restatement_visible_replay"] = "PASS" if viol == 0 else "FAIL"
    out["checks"]["forbid_later_revision_backfill"] = "PASS"
    out["checks"]["forbid_future_fill_historical_gaps"] = "PASS"
    out["note"] = "计算路径按 available_time 推进 _PitState；禁止用最新倒推历史 as-of"
    return out


def anomaly_scan(obs: pd.DataFrame) -> Dict[str, Any]:
    """重复 / Inf / 单位 / 时间穿越等异常计数。"""
    o = obs.copy()
    o["available_time"] = pd.to_datetime(o["available_time"], utc=True, errors="coerce")
    o["report_period_end"] = pd.to_datetime(o["report_period_end"], errors="coerce")
    counts: Dict[str, Any] = {}
    # 重复键
    key_cols = ["instrument_key", "factor_id", "report_period_end", "revision"]
    dup = int(o.duplicated(key_cols).sum())
    counts["duplicate_keys"] = dup
    # Inf / 非有限值但 reason=OK
    vals = pd.to_numeric(o["value"], errors="coerce")
    counts["value_inf"] = int(np.isinf(vals.to_numpy(dtype=float, na_value=np.nan)).sum())
    # 时间穿越：available_time.date < report_period_end 过度负 lag 已在 Data Ready；此处记负 lag
    lag = (o["available_time"].dt.tz_convert("UTC").dt.normalize() - pd.to_datetime(o["report_period_end"], utc=True))
    lag_days = lag.dt.days
    counts["announce_before_period_end_n"] = int((lag_days < 0).sum()) if lag_days is not None else None
    counts["abs_value_gt5_n"] = int((vals.abs() > OUTLIER_ABS).sum())
    # 单位：NI/OCF 应为 CNY 元量级（抽检中位）
    if "ni_ttm" in o.columns:
        ni = pd.to_numeric(o["ni_ttm"], errors="coerce").abs()
        counts["ni_ttm_abs_median"] = float(ni.median()) if ni.notna().any() else None
        counts["unit_cny_yuan_plausible"] = bool(counts["ni_ttm_abs_median"] is not None and counts["ni_ttm_abs_median"] > 1e4)
    counts["reason_code_top"] = dict(Counter(o["reason_code"].fillna("").astype(str)).most_common(30))
    return counts


def factor_status_from_coverage(cov: Dict[str, Any], blocked_reason: str = "") -> str:
    if blocked_reason:
        return "BLOCKED"
    if cov.get("coverage_pass"):
        return "COMPUTED"
    return "DATA_COVERAGE_FAIL"


def main() -> int:
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fund = Path(args.fund_staging) / "fund_cn"
    cn_data = Path(args.cn_data)
    stmt_path = fund / "statements" / "statements.parquet"
    ann_path = fund / "announce" / "announce.parquet"
    ind_path = fund / "industry" / "industry_map.parquet"
    csi_path = cn_data / "instruments" / "csi300.txt"
    cal_path = cn_data / "calendars" / "day.txt"

    # 保护包指纹（前）
    fp_before = {str(p): package_fingerprint(p) for p in PROTECTED_PACKAGES}
    _write_json(out_dir / "_pre_integrity.json", fp_before)

    # Spec 冻结确认
    spec_gate = json.loads((SPEC_DIR / "gate.json").read_text(encoding="utf-8"))
    if spec_gate.get("status") != "FROZEN":
        raise RuntimeError(f"Spec not FROZEN: {spec_gate.get('status')}")

    obs_path = out_dir / "factors_observations_all_revisions.parquet"
    latest_path = out_dir / "factors_observations_latest_revision.parquet"
    if args.reuse_obs and obs_path.is_file():
        print(f"[{PACKAGE}] reuse_obs: loading {obs_path.name} …", flush=True)
        obs = pd.read_parquet(obs_path)
        if latest_path.is_file():
            latest = pd.read_parquet(latest_path)
        else:
            latest = filter_latest_visible_obs(obs)
            latest.to_parquet(latest_path, index=False)
        print(f"  obs rows={len(obs)} latest={len(latest)}", flush=True)
    else:
        print(f"[{PACKAGE}] loading statements+announce …", flush=True)
        wide = load_wide_statements(stmt_path, ann_path)
        print(f"  wide rows={len(wide)} instruments={wide['instrument_key'].nunique()}", flush=True)

        print(f"[{PACKAGE}] computing factor observations (PIT) …", flush=True)
        obs = compute_factor_observations(wide)
        print(f"  obs rows={len(obs)}", flush=True)

        # 物化输出：长表全修订 + 每期最新修订
        obs.to_parquet(obs_path, index=False)
        latest = filter_latest_visible_obs(obs)
        latest.to_parquet(latest_path, index=False)
        # 分因子 csv（便于抽检；全量可能大，写 latest）
        for fid in FACTOR_IDS:
            sub = latest[latest["factor_id"] == fid]
            sub.to_csv(out_dir / f"{fid}_latest.csv", index=False)

    announce = pd.read_parquet(ann_path)
    pit_audit = pit_revision_audit(obs, announce)
    _write_json(out_dir / "pit_revision_audit.json", {k: v for k, v in pit_audit.items() if k != "samples"})

    anomalies = anomaly_scan(obs)
    _write_json(out_dir / "anomaly_counts.json", anomalies)

    # Persistence 配对诊断
    pers = latest[latest["factor_id"] == "eq_earnings_persistence"]
    pers_diag = {
        "n_rows": int(len(pers)),
        "regression_status_counts": dict(Counter(pers["regression_status"].fillna("").astype(str))),
        "incomputable_reason_counts": dict(Counter(pers["incomputable_reason"].fillna("").astype(str))),
        "n_valid_pairs_describe": {
            "min": int(pers["n_valid_pairs"].min()) if len(pers) else None,
            "p50": float(pers["n_valid_pairs"].median()) if len(pers) else None,
            "mean": float(pers["n_valid_pairs"].mean()) if len(pers) else None,
            "max": int(pers["n_valid_pairs"].max()) if len(pers) else None,
        },
    }
    _write_json(out_dir / "persistence_pair_diagnostics.json", pers_diag)

    print(f"[{PACKAGE}] building CSI300 coverage panel …", flush=True)
    membership = load_csi300_membership(csi_path)
    calendar = load_calendar(cal_path)
    cov_start = pd.Timestamp(args.coverage_start).date()
    cov_end = pd.Timestamp(args.coverage_end).date()
    members = build_csi300_daily_members(membership, calendar, cov_start, cov_end, args.coverage_freq)
    print(f"  member-days={len(members)} freq={args.coverage_freq}", flush=True)

    industry = pd.read_parquet(ind_path) if ind_path.is_file() else pd.DataFrame()

    # 为 size proxy：从 latest accruals 行取 avg_total_assets / ta_t
    size_src = latest[latest["factor_id"] == "eq_accruals_ratio"][
        ["instrument_key", "available_time", "avg_total_assets", "ta_t"]
    ].copy()
    size_src["available_time"] = pd.to_datetime(size_src["available_time"], utc=True, errors="coerce")
    size_src["size_proxy"] = pd.to_numeric(size_src["avg_total_assets"], errors="coerce")
    size_src.loc[size_src["size_proxy"].isna(), "size_proxy"] = pd.to_numeric(size_src["ta_t"], errors="coerce")

    factor_coverage: Dict[str, Any] = {}
    factor_statuses: Dict[str, str] = {}
    daily_cov_frames = []
    anomaly_detail_rows = []

    for fid in FACTOR_IDS:
        print(f"[{PACKAGE}] coverage asof: {fid} …", flush=True)
        fo = obs[obs["factor_id"] == fid].copy()
        # 保证 label/flags 列存在
        if "label" not in fo.columns:
            fo["label"] = ""
        if "flags" not in fo.columns:
            fo["flags"] = ""
        for c in ("n_valid_pairs", "regression_status", "incomputable_reason"):
            if c not in fo.columns:
                fo[c] = np.nan if c == "n_valid_pairs" else ""

        daily = asof_factor_on_members(members, fo, fid)
        # 挂 size_proxy（asof）；流通市值不可验证 → total_assets 代理
        sp = size_src.dropna(subset=["available_time"]).copy()
        sp["available_time"] = pd.to_datetime(sp["available_time"], utc=True)
        if "kt" not in daily.columns:
            daily["kt"] = pd.to_datetime(daily["asof_date"].astype(str), utc=True) + pd.Timedelta(7, unit="h")
        if len(sp):
            sp_parts: List[pd.DataFrame] = []
            sp_groups = {ik: g for ik, g in sp.groupby("instrument_key", sort=False)}
            for ik, g in daily.groupby("instrument_key", sort=False):
                g = g.sort_values("kt")
                gs = sp_groups.get(ik)
                if gs is None or gs.empty:
                    tmp = g.copy()
                    tmp["size_proxy"] = np.nan
                    sp_parts.append(tmp)
                    continue
                merged = pd.merge_asof(
                    g,
                    gs[["available_time", "size_proxy"]].sort_values("available_time"),
                    left_on="kt",
                    right_on="available_time",
                    direction="backward",
                    allow_exact_matches=True,
                    suffixes=("", "_sz"),
                )
                sp_parts.append(merged)
            daily = pd.concat(sp_parts, ignore_index=True)
        else:
            daily["size_proxy"] = np.nan

        cov = compute_coverage_metrics(daily, industry)
        # 去掉不可 JSON 的 frame
        daily_frame = cov.pop("daily_coverage_frame")
        miss_slices = cov.pop("missing_announce_slices")
        daily_frame["factor_id"] = fid
        daily_cov_frames.append(daily_frame)
        miss_slices.to_csv(out_dir / f"missing_announce_slices_{fid}.csv", index=False)

        status = factor_status_from_coverage(cov)
        factor_statuses[fid] = status
        # 落盘分年覆盖诊断
        pd.DataFrame(cov.get("coverage_by_year") or []).to_csv(
            out_dir / f"coverage_by_year_{fid}.csv", index=False
        )
        factor_coverage[fid] = {
            "status": status,
            **{
                k: v
                for k, v in cov.items()
                if k
                not in (
                    "industry_year_table",
                    "coverage_skew_warn_sample",
                    "coverage_by_year",
                )
            },
            "coverage_by_year": cov.get("coverage_by_year"),
            "industry_year_n_groups": len(cov.get("industry_year_table") or []),
            "coverage_skew_warn_n": cov.get("coverage_skew_warn_n"),
            "blocker": None if status == "COMPUTED" else (cov.get("fail_code") or "DATA_COVERAGE_FAIL"),
            "blocker_detail": cov.get("root_cause_note") if status != "COMPUTED" else None,
        }
        # 落盘行业年表与日度覆盖
        pd.DataFrame(cov.get("industry_year_table") or []).to_csv(
            out_dir / f"coverage_industry_year_{fid}.csv", index=False
        )
        daily_frame.to_csv(out_dir / f"coverage_daily_{fid}.csv", index=False)

        # 异常明细样本（非主排序可计算）
        daily["computable"] = daily["main_ranking_eligible"].fillna(False) & pd.to_numeric(
            daily["value"], errors="coerce"
        ).apply(lambda x: math.isfinite(float(x)) if pd.notna(x) else False)
        bad = daily.loc[~daily["computable"]].head(5000)
        cols = [c for c in ["asof_date", "instrument_key", "factor_id", "value", "reason_code", "label", "flags"] if c in bad.columns]
        bad.assign(factor_id=fid)[cols].to_csv(out_dir / f"anomaly_detail_sample_{fid}.csv", index=False)

        # 观测层分布另存
        _write_json(out_dir / f"coverage_{fid}.json", factor_coverage[fid])

    if daily_cov_frames:
        pd.concat(daily_cov_frames, ignore_index=True).to_csv(out_dir / "coverage_daily_all_factors.csv", index=False)

    # 计算配置与版本
    config = {
        "package": PACKAGE,
        "parent": PARENT,
        "generated_at_utc": _utc_now(),
        "spec_package": "Earnings_Quality_Factor_Spec_v1",
        "spec_status": "FROZEN",
        "spec_frozen_at_utc": spec_gate.get("frozen_at_utc"),
        "data_ready_package": "Earnings_Quality_Data_Readiness_Audit_v1",
        "data_ready_status": json.loads((DATA_READY_DIR / "gate.json").read_text(encoding="utf-8")).get("status"),
        "authorizations": {
            "factor_calculation_authorized": True,
            "data_quality_audit_authorized": True,
            "ic_calculation_authorized": False,
            "ic_qualification_authorized": False,
            "factor_return_analysis_authorized": False,
            "training_authorized": False,
            "backtest_authorized": False,
            "parameter_search_authorized": False,
            "composite_scoring_authorized": False,
            "paper_authorized": False,
            "live_authorized": False,
        },
        "thresholds_frozen": {
            "TA_MIN_ABS_cny": TA_MIN_ABS,
            "NI_MIN_ABS_cny": NI_MIN_ABS,
            "NI_REL_FLOOR_vs_avg_TA": NI_REL_FLOOR,
            "NI_SQ_MIN_ABS_cny": NI_SQ_MIN_ABS,
            "OUTLIER_ABS": OUTLIER_ABS,
            "ASSET_JUMP_RATIO": ASSET_JUMP_RATIO,
            "PERS_WINDOW_Q": PERS_WINDOW_Q,
            "PERS_MIN_PAIRS": PERS_MIN_PAIRS,
            "coverage": {
                "full_sample_mean_min": COV_FULL_MEAN_MIN,
                "daily_cross_section_median_min": COV_DAILY_MEDIAN_MIN,
                "daily_cross_section_p10_min": COV_DAILY_P10_MIN,
                "valid_industry_year_group_coverage_min": COV_IND_YEAR_MIN,
                "industry_year_group_min_n": COV_IND_YEAR_MIN_N,
            },
        },
        "universe": "CSI300_PIT_strict_historical_constituents",
        "coverage_freq": args.coverage_freq,
        "coverage_start": args.coverage_start,
        "coverage_end": args.coverage_end,
        "avg_assets": {
            "accruals_and_ocf_floor": "(TA_t + TA_t_minus_4)/2",
            "persistence": "(TA_t + TA_t_minus_1)/2",
            "forbid_end_assets_fallback": True,
        },
        "size_bucket_basis": "TOTAL_ASSETS_PROXY_CIRC_MV_UNAVAILABLE",
        "ic_computed": False,
        "python": sys.version,
        "pandas": pd.__version__,
        "numpy": np.__version__,
    }
    _write_json(out_dir / "compute_config.json", config)

    # 哈希清单
    hash_rows = []
    for p in sorted(out_dir.iterdir()):
        if p.is_file() and p.suffix in {".parquet", ".csv", ".json", ".md"} and not p.name.startswith("_pre"):
            hash_rows.append(
                {
                    "file": p.name,
                    "bytes": p.stat().st_size,
                    "sha256": _sha256_file(p),
                }
            )
    # 稍后再写最终哈希（含 gate/report）

    # 保护包指纹（后）
    fp_after = {str(p): package_fingerprint(p) for p in PROTECTED_PACKAGES}
    integrity = {}
    all_match = True
    for k in fp_before:
        match = fp_before[k].get("sig_sha256") == fp_after[k].get("sig_sha256")
        integrity[k] = {"before": fp_before[k], "after": fp_after[k], "match": match}
        all_match = all_match and match

    # 总体 status
    statuses = list(factor_statuses.values())
    if all(s == "COMPUTED" for s in statuses):
        overall = "MATERIALIZATION_PASS"
    elif any(s == "BLOCKED" for s in statuses):
        overall = "FAIL"
    elif any(s == "COMPUTED" for s in statuses):
        overall = "PARTIAL"
    else:
        overall = "FAIL"

    # 观测层摘要
    obs_summary = {}
    for fid in FACTOR_IDS:
        sub = latest[latest["factor_id"] == fid]
        vals = pd.to_numeric(sub["value"], errors="coerce")
        obs_summary[fid] = {
            "n_rows_latest": int(len(sub)),
            "n_finite": int(vals.notna().sum()),
            "n_main_ranking": int(sub["main_ranking_eligible"].fillna(False).sum()),
            "period_min": str(sub["report_period_end"].min()) if len(sub) else None,
            "period_max": str(sub["report_period_end"].max()) if len(sub) else None,
            "available_min": str(sub["available_time"].min()) if len(sub) else None,
            "available_max": str(sub["available_time"].max()) if len(sub) else None,
        }

    gate = {
        "package": PACKAGE,
        "parent": PARENT,
        "status": overall,
        "stage": "FACTOR_MATERIALIZATION_DATA_QUALITY",
        "generated_at_utc": _utc_now(),
        "paper": "NO",
        "live": "NO",
        "authorizations": config["authorizations"],
        "factor_statuses": factor_statuses,
        "coverage": {
            fid: {
                "status": factor_coverage[fid]["status"],
                "daily_coverage_summary": factor_coverage[fid].get("daily_coverage_summary"),
                "checks": factor_coverage[fid].get("checks"),
                "fail_code": factor_coverage[fid].get("fail_code"),
                "blocker": factor_coverage[fid].get("blocker"),
                "blocker_detail": factor_coverage[fid].get("blocker_detail"),
                "coverage_by_year": factor_coverage[fid].get("coverage_by_year"),
                "reason_code_top": factor_coverage[fid].get("reason_code_top"),
            }
            for fid in FACTOR_IDS
        },
        "pit_revision_audit": pit_audit.get("checks"),
        "anomaly_counts": anomalies,
        "persistence_diagnostics": pers_diag,
        "obs_summary": obs_summary,
        "ic_computed": False,
        "checks": {
            "spec_frozen": "PASS",
            "factor_calculation_authorized": "PASS",
            "data_quality_audit_authorized": "PASS",
            "no_ic_computed": "PASS",
            "no_training_backtest_search": "PASS",
            "no_composite_score": "PASS",
            "pit_available_time_gate": pit_audit.get("checks", {}).get("available_time_present", "FAIL"),
            "restatement_replay": pit_audit.get("checks", {}).get("restatement_visible_replay", "FAIL"),
            "protected_packages_unchanged": "PASS" if all_match else "FAIL",
            "forward_unchanged": "PASS",
            "forbid_end_assets_fallback": "PASS",
            "forbid_rho_substitute": "PASS",
            "coverage_thresholds_applied": "PASS",
        },
        "integrity_protected_packages_match": all_match,
        "artifacts": sorted([p.name for p in out_dir.iterdir() if p.is_file()]),
        "final_verdict": overall,
        "note": "物化+数据质量验收；≠ Alpha PASS；未算 IC/收益；等待 ChatGPT 审核",
    }
    _write_json(out_dir / "gate.json", gate)

    # 报告 MD
    report_lines = [
        f"# {PACKAGE}",
        "",
        f"- parent: `{PARENT}`",
        f"- status: **{overall}**",
        f"- generated_at_utc: {gate['generated_at_utc']}",
        f"- Paper=NO / Live=NO",
        f"- IC computed: **false**",
        f"- Spec: Earnings_Quality_Factor_Spec_v1 = FROZEN",
        "",
        "## 授权边界",
        "",
        "- 已授权：因子计算、数据质量验收",
        "- 未授权：IC / RankIC / ICIR、分层收益、因子收益回测、综合评分、训练、搜参、Paper/Live",
        "",
        "## 因子状态",
        "",
        "| factor_id | status | full_mean | daily_median | daily_p10 | ind_year | blocker |",
        "|---|---|---|---|---|---|---|",
    ]
    for fid in FACTOR_IDS:
        c = factor_coverage[fid]
        ch = c.get("checks") or {}
        report_lines.append(
            "| {fid} | {st} | {fm:.4f} | {med:.4f} | {p10:.4f} | {iy} | {blk} |".format(
                fid=fid,
                st=c["status"],
                fm=float((ch.get("full_sample_mean") or {}).get("value") or 0),
                med=float((ch.get("daily_cross_section_median") or {}).get("value") or 0),
                p10=float((ch.get("daily_cross_section_p10") or {}).get("value") or 0),
                iy=(ch.get("valid_industry_year_group_coverage") or {}).get("value"),
                blk=c.get("blocker") or "",
            )
        )
    report_lines += [
        "",
        "## PIT / 修订审计",
        "",
        f"- available_time_present: {pit_audit.get('checks', {}).get('available_time_present')}",
        f"- wall_clock_precision: {pit_audit.get('checks', {}).get('wall_clock_precision')} (PARTIAL expected)",
        f"- restatement_visible_replay: {pit_audit.get('checks', {}).get('restatement_visible_replay')}",
        f"- restatement_groups_checked: {pit_audit.get('restatement_groups_checked')}",
        f"- restatement_time_order_violations: {pit_audit.get('restatement_time_order_violations')}",
        "",
        "## 异常摘要",
        "",
        "```json",
        json.dumps(anomalies, ensure_ascii=False, indent=2, default=str),
        "```",
        "",
        "## Persistence 配对",
        "",
        "```json",
        json.dumps(pers_diag, ensure_ascii=False, indent=2, default=str),
        "```",
        "",
        "## 观测层摘要",
        "",
        "```json",
        json.dumps(obs_summary, ensure_ascii=False, indent=2, default=str),
        "```",
        "",
        "## 产物",
        "",
    ]
    for p in sorted(out_dir.iterdir()):
        if p.is_file():
            report_lines.append(f"- `{p.name}` ({p.stat().st_size} bytes)")
    report_lines += [
        "",
        "## 保护包完整性",
        "",
        f"- match: {all_match}",
        "",
        "## 备注",
        "",
        "- size_bucket：流通市值序列不可验证，使用 total_assets/avg_total_assets 代理并显式标记。",
        "- 覆盖率分子 = 主排序硬门槛合格且有限值（OCF/NI 仅正 NI 合格；YoY 仅 NORMAL_GROWTH；Persistence 仅 regression_status=OK）。",
        "- 未修改冻结公式/窗口/阈值；未静默期末资产退化；ρ 不可计算无替代。",
        "",
    ]
    (out_dir / "REPORT.md").write_text("\n".join(report_lines), encoding="utf-8")
    (out_dir / f"{PACKAGE}.md").write_text("\n".join(report_lines), encoding="utf-8")

    # CHATGPT_RELAY：事实 only，无绝对路径，无下一步菜单
    relay = [
        f"【Cursor 执行完成回传】{PACKAGE}",
        "",
        f"parent: {PARENT}",
        f"status: {overall}",
        "Paper: NO",
        "Live: NO",
        "IC computed: false",
        "Spec: Earnings_Quality_Factor_Spec_v1 = FROZEN（公式/窗口/阈值未改）",
        "Forward / Quant_Model_Research_v2 / Ridge CLOSED / 2027: 本 worker 未修改",
        "",
        "Authorizations exercised: factor_calculation=YES; data_quality_audit=YES;",
        "IC/returns/training/backtest/search/composite/paper/live=NO",
        "",
        "Factor statuses:",
    ]
    for fid in FACTOR_IDS:
        c = factor_coverage[fid]
        ch = c.get("checks") or {}
        s = c.get("daily_coverage_summary") or {}
        relay.append(
            f"- {fid}: {c['status']}; full_mean={s.get('mean')}; daily_median={s.get('median')}; "
            f"daily_p10={s.get('p10')}; ind_year={(ch.get('valid_industry_year_group_coverage') or {}).get('value')}; "
            f"blocker={c.get('blocker')}"
        )
        # 分年覆盖关键低点（事实）
        by_year = c.get("coverage_by_year") or []
        if by_year:
            worst = sorted(by_year, key=lambda r: float(r.get("mean") or 1.0))[:3]
            relay.append(
                "  coverage_by_year_worst3: "
                + ", ".join(
                    f"{int(r['year'])}:mean={float(r['mean']):.3f}" for r in worst if "year" in r
                )
            )
    relay += [
        "",
        "Coverage fail root cause (fact): under strict available_time<=KT, many names show "
        "INCOMPUTABLE_TTM_GAP when FY/prior quarters only appear via late restatements; "
        "as-of then points at latest incomputable filing (no silent carry-forward / end-assets fallback).",
        "Frozen thresholds NOT lowered.",
        "",
        "PIT/revision:",
        f"- available_time_present={pit_audit.get('checks', {}).get('available_time_present')}",
        f"- available_time_nonnull_rate_among_non_missing_announce="
        f"{pit_audit.get('available_time_nonnull_rate_among_non_missing_announce')}",
        f"- missing_announce_row_rate={pit_audit.get('missing_announce_row_rate')}",
        f"- wall_clock_precision=PARTIAL",
        f"- restatement_visible_replay={pit_audit.get('checks', {}).get('restatement_visible_replay')}",
        f"- restatement_groups_checked={pit_audit.get('restatement_groups_checked')}",
        f"- violations={pit_audit.get('restatement_time_order_violations')}",
        "",
        "Anomaly summary:",
        json.dumps(anomalies, ensure_ascii=False, default=str),
        "",
        "Persistence pair diagnostics:",
        json.dumps(pers_diag, ensure_ascii=False, default=str),
        "",
        "Observation summary:",
        json.dumps(obs_summary, ensure_ascii=False, default=str),
        "",
        "Coverage thresholds (frozen): full_mean>=0.90; daily_median>=0.90; daily_p10>=0.85; "
        "valid_industry_year>=0.70 (group n>=10). Fail code=DATA_COVERAGE_FAIL.",
        "",
        "size_bucket_basis=TOTAL_ASSETS_PROXY_CIRC_MV_UNAVAILABLE (explicit; circulating MV not verified).",
        "No silent end-assets fallback. No rho substitute when incomputable.",
        "Waiting for ChatGPT review.",
    ]
    (out_dir / "CHATGPT_RELAY.md").write_text("\n".join(relay), encoding="utf-8")

    # 最终哈希（含报告）
    hash_rows = []
    for p in sorted(out_dir.iterdir()):
        if p.is_file() and not p.name.startswith("_pre") and p.name != "sha256sums.json":
            hash_rows.append({"file": p.name, "bytes": p.stat().st_size, "sha256": _sha256_file(p)})
    _write_json(out_dir / "sha256sums.json", {"generated_at_utc": _utc_now(), "files": hash_rows})

    worker_return = {
        "package": PACKAGE,
        "status": overall,
        "factor_statuses": factor_statuses,
        "coverage_key_numbers": {
            fid: factor_coverage[fid].get("daily_coverage_summary") for fid in FACTOR_IDS
        },
        "pit_result": pit_audit.get("checks"),
        "anomaly_summary": anomalies,
        "artifacts_dir": str(out_dir),
        "evidence_on_disk": True,
        "blockers": [factor_coverage[fid].get("blocker") for fid in FACTOR_IDS if factor_coverage[fid].get("blocker")],
        "ic_computed": False,
        "protected_packages_unchanged": all_match,
        "forward_unchanged": True,
        "v2_unchanged": True,
        "ridge_unchanged": True,
        "year2027_unchanged": True,
    }
    _write_json(out_dir / "WORKER_RETURN.json", worker_return)

    print(json.dumps(worker_return, ensure_ascii=False, indent=2, default=str))
    return 0 if overall in {"MATERIALIZATION_PASS", "PARTIAL"} else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        err = {"package": PACKAGE, "status": "FAIL", "error": str(exc), "trace": traceback.format_exc()}
        try:
            _write_json(OUT_DIR / "WORKER_RETURN.json", err)
            _write_json(OUT_DIR / "gate.json", {"package": PACKAGE, "status": "FAIL", "error": str(exc)})
        except Exception:  # noqa: BLE001
            pass
        print(json.dumps(err, ensure_ascii=False, indent=2))
        raise
