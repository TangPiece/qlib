#!/usr/bin/env python3
"""Market_Stock_Direction_Phase1A_1D_Protocol_Clarification_v1

只读核验：个股完整率分母、缺失原因、Purging 边界、共享市场标签跨期污染。
不训练、不拟合 B0-B3、不计算预测指标、不算 IC、不回测、不改标签、不改 Forward。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

PROJECT = "Market_Stock_Direction_TurningPoint_Research_v1"
PACKAGE = "Market_Stock_Direction_Phase1A_1D_Protocol_Clarification_v1"
ROOT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output") / PROJECT
PARENT_LABELS = ROOT / "Direction_Label_And_Data_Qualification_v1" / "labels"
OUT = ROOT / PACKAGE
CAL_PATH = Path("/Users/900game/.qlib/qlib_data/cn_data/calendars/day.txt")
FORWARD_ROOT = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1")
H_GRID = (1, 5, 10, 21, 42, 63)

TRAIN_START, TRAIN_END = "2017-01-03", "2020-12-31"
VALID_START, VALID_END = "2021-01-04", "2022-12-30"
OOS_START, OOS_END = "2023-01-03", "2026-12-17"
PIT_CELLS = 725400
PIT_MISSING_T_CLOSE = 7408


def _write_json(path: Path, obj: Any) -> None:
    """写 UTF-8 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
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
    """只读记录 EP Forward 目录指纹。"""
    if not FORWARD_ROOT.exists():
        return {}
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def snapshot_parent_labels() -> Dict[str, str]:
    """只读记录父包方向标签指纹，用于确认本包未改标签。"""
    names = (
        "market_direction_labels.parquet",
        "stock_direction_labels.parquet",
        "label_validation_report.json",
    )
    return {name: _sha256(PARENT_LABELS / name) for name in names}


def load_calendar() -> List[str]:
    """读取交易日历。"""
    return [x.strip() for x in CAL_PATH.read_text(encoding="utf-8").splitlines() if x.strip()]


def _as_date_str(value: Any) -> Optional[str]:
    """把标签日期规范成 YYYY-MM-DD；缺失返回 None。"""
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return None
    text = str(value)
    if text in {"None", "nan", "NaT", "<NA>", ""}:
        return None
    return text[:10]


def period_bounds(period: str) -> tuple[str, str, Optional[str]]:
    """返回分期闭区间与下一期起始日。"""
    if period == "train":
        return TRAIN_START, TRAIN_END, VALID_START
    if period == "valid":
        return VALID_START, VALID_END, OOS_START
    return OOS_START, OOS_END, None


def classify_stock_missing(df: pd.DataFrame, h: int, cal_index: Dict[str, int], cal: List[str]) -> Dict[str, Any]:
    """按到期、价格缺失、相对收益缺失分解个股 H 标签缺失。"""
    abs_col = f"h{h}_abs_label"
    rel_col = f"h{h}_rel_label"
    ret_col = f"h{h}_ret"
    avail_col = f"h{h}_label_available_date"
    n = int(len(df))
    mature_flags = []
    avail_mismatch = 0
    for d, avail in zip(df["signal_date"].astype(str), df[avail_col]):
        i = cal_index.get(d)
        if i is None:
            mature_flags.append(False)
            continue
        mature = (i + 1 < len(cal)) and (i + h < len(cal))
        mature_flags.append(mature)
        avail_s = _as_date_str(avail)
        expected = cal[i + h] if mature else None
        if mature and avail_s != expected:
            avail_mismatch += 1
        if (not mature) and avail_s is not None:
            avail_mismatch += 1
    mature = pd.Series(mature_flags, index=df.index)
    abs_ok = df[abs_col].notna()
    rel_ok = df[rel_col].notna()
    ret_ok = df[ret_col].notna() if ret_col in df.columns else abs_ok
    # 未到期右删失：日历尾部无法形成 T+H
    immature = ~mature
    # 到期但绝对收益不可算：通常是 T+1 Open 或 T+H Close 缺失
    mature_abs_missing = mature & ~abs_ok
    # 绝对方向已标注但相对方向缺失
    abs_ok_rel_missing = abs_ok & ~rel_ok
    abs_missing_rel_ok = ~abs_ok & rel_ok
    return {
        "n_rows_valid_t_close": n,
        "n_mature": int(mature.sum()),
        "n_immature_right_censor": int(immature.sum()),
        "n_abs_labeled": int(abs_ok.sum()),
        "n_rel_labeled": int(rel_ok.sum()),
        "n_abs_missing_all_rows": int((~abs_ok).sum()),
        "n_rel_missing_all_rows": int((~rel_ok).sum()),
        "n_mature_abs_missing": int(mature_abs_missing.sum()),
        "n_immature_and_abs_missing": int((immature & ~abs_ok).sum()),
        "n_abs_ok_rel_missing": int(abs_ok_rel_missing.sum()),
        "n_abs_missing_rel_ok": int(abs_missing_rel_ok.sum()),
        "n_ret_missing": int((~ret_ok).sum()),
        "avail_date_mismatch": avail_mismatch,
        "abs_complete_rate_all_valid_t_close": float(abs_ok.mean()) if n else None,
        "abs_complete_rate_mature_valid_t_close": float((mature & abs_ok).sum() / mature.sum()) if mature.any() else None,
        "rel_complete_rate_all_valid_t_close": float(rel_ok.mean()) if n else None,
        "rel_complete_rate_mature_valid_t_close": float((mature & rel_ok).sum() / mature.sum()) if mature.any() else None,
        "abs_rel_labeled_equal": bool(int(abs_ok.sum()) == int(rel_ok.sum()) and int((abs_ok != rel_ok).sum()) == 0),
    }


def coverage_denominators(stock: pd.DataFrame, market: pd.DataFrame, cal: List[str], h: int) -> Dict[str, Any]:
    """同时给出 PIT、T 日有效收盘、到期样本三种分母。"""
    cal_index = {d: i for i, d in enumerate(cal)}
    stock_cls = classify_stock_missing(stock, h, cal_index, cal)
    # 市场标签用于判断成熟日；个股 parquet 仅含 T 日有效收盘
    m = market.copy()
    m["signal_date"] = m["signal_date"].astype(str)
    mature_mkt = m[f"h{h}_mature"] == True  # noqa: E712
    n_mature_days = int(mature_mkt.sum())
    n_all_days = int(len(m))
    n_immature_days = n_all_days - n_mature_days
    # PIT 每日 300；右删失按交易日计数，不依赖个股是否有 T 收盘
    pit_immature = n_immature_days * 300
    pit_mature = PIT_CELLS - pit_immature
    n_abs = stock_cls["n_abs_labeled"]
    n_rel = stock_cls["n_rel_labeled"]
    valid_t = int(len(stock))
    return {
        "horizon": h,
        "pit_cells_all_days": PIT_CELLS,
        "pit_missing_t_close_all_days": PIT_MISSING_T_CLOSE,
        "valid_t_close_all_days": valid_t,
        "n_signal_days": n_all_days,
        "n_mature_days": n_mature_days,
        "n_immature_days": n_immature_days,
        "pit_cells_mature": pit_mature,
        "pit_cells_immature": pit_immature,
        "stock": stock_cls,
        "rates": {
            "readiness_abs_over_valid_t_close_all_days": n_abs / valid_t if valid_t else None,
            "phase0_abs_over_mature_valid_t_close": n_abs / stock_cls["n_mature"] if stock_cls["n_mature"] else None,
            "abs_over_pit_all_days": n_abs / PIT_CELLS,
            "abs_over_pit_mature": n_abs / pit_mature if pit_mature else None,
            "rel_over_valid_t_close_all_days": n_rel / valid_t if valid_t else None,
            "rel_over_mature_valid_t_close": n_rel / stock_cls["n_mature"] if stock_cls["n_mature"] else None,
        },
        "missing_counts": {
            "abs_missing_among_valid_t_close_all_days": valid_t - n_abs,
            "abs_missing_among_mature_valid_t_close": stock_cls["n_mature_abs_missing"],
            "abs_missing_due_to_right_censor": stock_cls["n_immature_and_abs_missing"],
            "abs_missing_among_pit_all_days": PIT_CELLS - n_abs,
            "t_close_missing_not_in_stock_parquet": PIT_MISSING_T_CLOSE,
        },
        "phase0_h21_reference": {
            "abs_num": 708884,
            "abs_den_mature_valid_t_close": 711692,
            "abs_complete_rate": 0.9960544730023662,
        }
        if h == 21
        else None,
    }


def verify_market_purge(market: pd.DataFrame, cal: List[str], h: int) -> Dict[str, Any]:
    """核验市场标签各 H 的 Purging 边界。"""
    cal_index = {d: i for i, d in enumerate(cal)}
    df = market.copy()
    df["signal_date"] = df["signal_date"].astype(str)
    out: Dict[str, Any] = {"horizon": h, "periods": {}, "align_fail": 0, "leak_hits": 0}
    mature = df[f"h{h}_mature"] == True  # noqa: E712
    for row in df.loc[mature].itertuples(index=False):
        d = str(row.signal_date)
        i = cal_index.get(d)
        if i is None or i + h >= len(cal) or str(getattr(row, f"h{h}_exit_date")) != cal[i + h]:
            out["align_fail"] += 1
    for period in ("train", "valid", "oos"):
        start, end, next_start = period_bounds(period)
        sub = df[(df["signal_date"] >= start) & (df["signal_date"] <= end)].copy()
        exit_dates = sub[f"h{h}_exit_date"].map(_as_date_str)
        if next_start is not None:
            # 无 exit_date 的未成熟样本视为跨期，必须剔除
            cross = exit_dates.isna() | (exit_dates >= next_start)
            keep = sub.loc[~cross]
            purged = sub.loc[cross]
        else:
            keep = sub
            purged = sub.iloc[0:0]
            cross = pd.Series(False, index=sub.index)
        keep_exit = keep[f"h{h}_exit_date"].map(_as_date_str)
        leak = 0
        if next_start is not None and len(keep):
            leak = int((keep_exit.isna() | (keep_exit >= next_start)).sum())
        last_kept_signal = None if keep.empty else str(keep["signal_date"].max())
        last_kept_exit = None if keep.empty else _as_date_str(keep.loc[keep["signal_date"].idxmax(), f"h{h}_exit_date"])
        first_purged_signal = None if purged.empty else str(purged["signal_date"].min())
        first_purged_exit = None if purged.empty else _as_date_str(purged.loc[purged["signal_date"].idxmin(), f"h{h}_exit_date"])
        # 训练/验证最后保留样本的标签窗口必须严格早于下一期起始日
        last_kept_exit_before_next = None
        if next_start is not None:
            last_kept_exit_before_next = bool(last_kept_exit is not None and last_kept_exit < next_start)
        out["periods"][period] = {
            "n_signal": int(len(sub)),
            "n_purged": int(cross.sum()) if next_start is not None else 0,
            "n_kept": int(len(keep)),
            "n_labeled_kept": int(keep[f"h{h}_label"].notna().sum()),
            "last_kept_signal": last_kept_signal,
            "last_kept_exit": last_kept_exit,
            "first_purged_signal": first_purged_signal,
            "first_purged_exit": first_purged_exit,
            "next_period_start": next_start,
            "last_kept_exit_strictly_before_next": last_kept_exit_before_next,
            "kept_leak_hits": leak,
            "expected_purge_if_complete_calendar": h if next_start is not None else 0,
        }
        out["leak_hits"] += leak
    return out


def verify_stock_purge(stock: pd.DataFrame, market: pd.DataFrame, cal: List[str], h: int) -> Dict[str, Any]:
    """核验个股面板 Purging，以及与市场共享标签是否同日进出。"""
    cal_index = {d: i for i, d in enumerate(cal)}
    df = stock.copy()
    df["signal_date"] = df["signal_date"].astype(str)
    mkt = market.copy()
    mkt["signal_date"] = mkt["signal_date"].astype(str)
    mkt_exit = dict(zip(mkt["signal_date"], mkt[f"h{h}_exit_date"].map(_as_date_str)))
    out: Dict[str, Any] = {"horizon": h, "periods": {}, "shared_market_label": {}, "leak_hits": 0}
    # 同一信号日，个股可用日应等于市场 exit 日
    date_mismatch_days = 0
    date_mismatch_rows = 0
    compared_days = 0
    for d, g in df.groupby("signal_date"):
        i = cal_index.get(str(d))
        mature = i is not None and (i + 1 < len(cal)) and (i + h < len(cal))
        if not mature:
            continue
        compared_days += 1
        expected = cal[i + h]
        m_exit = mkt_exit.get(str(d))
        stock_avails = g[f"h{h}_label_available_date"].map(_as_date_str)
        bad = int((stock_avails != expected).sum())
        if m_exit != expected or bad:
            date_mismatch_days += 1
            date_mismatch_rows += bad + (0 if m_exit == expected else 1)
    out["shared_market_label"] = {
        "compared_mature_days": compared_days,
        "date_mismatch_days": date_mismatch_days,
        "date_mismatch_rows": date_mismatch_rows,
        "rule": "个股相对方向使用当日市场收益；市场标签跨期时该日全部个股一并 purge",
    }
    abs_col = f"h{h}_abs_label"
    rel_col = f"h{h}_rel_label"
    avail_col = f"h{h}_label_available_date"
    for period in ("train", "valid", "oos"):
        start, end, next_start = period_bounds(period)
        sub = df[(df["signal_date"] >= start) & (df["signal_date"] <= end)].copy()
        avail = sub[avail_col].map(_as_date_str)
        if next_start is not None:
            cross = avail.isna() | (avail >= next_start)
            keep = sub.loc[~cross]
            purged = sub.loc[cross]
        else:
            keep = sub
            purged = sub.iloc[0:0]
            cross = pd.Series(False, index=sub.index)
        keep_avail = keep[avail_col].map(_as_date_str)
        leak = 0
        if next_start is not None and len(keep):
            leak = int((keep_avail.isna() | (keep_avail >= next_start)).sum())
        last_kept_signal = None if keep.empty else str(keep["signal_date"].max())
        last_kept_avail = None
        if last_kept_signal is not None:
            last_kept_avail = _as_date_str(keep.loc[keep["signal_date"] == last_kept_signal, avail_col].iloc[0])
        # purge 先于缺失剔除：保留行中仍可能有缺失标签
        n_abs_missing_kept = int(keep[abs_col].isna().sum())
        n_rel_missing_kept = int(keep[rel_col].isna().sum())
        n_purged_and_abs_missing = int(purged[abs_col].isna().sum()) if len(purged) else 0
        # 跨期污染：保留样本的可用日不得进入下一期
        last_kept_before_next = None
        if next_start is not None:
            last_kept_before_next = bool(last_kept_avail is not None and last_kept_avail < next_start)
        # 同一信号日是否部分股票被 purge、部分保留
        mixed_days = 0
        if next_start is not None:
            tmp = sub.assign(_cross=cross.values, _day=sub["signal_date"].astype(str))
            mixed_days = int(tmp.groupby("_day")["_cross"].nunique().gt(1).sum())
        out["periods"][period] = {
            "n_rows": int(len(sub)),
            "n_purged": int(cross.sum()) if next_start is not None else 0,
            "n_kept": int(len(keep)),
            "n_abs_labeled_kept": int(keep[abs_col].notna().sum()),
            "n_rel_labeled_kept": int(keep[rel_col].notna().sum()),
            "n_abs_missing_kept": n_abs_missing_kept,
            "n_rel_missing_kept": n_rel_missing_kept,
            "n_purged_and_abs_missing": n_purged_and_abs_missing,
            "n_signal_days_kept": int(keep["signal_date"].nunique()) if len(keep) else 0,
            "n_signal_days_purged": int(purged["signal_date"].nunique()) if len(purged) else 0,
            "last_kept_signal": last_kept_signal,
            "last_kept_available_date": last_kept_avail,
            "next_period_start": next_start,
            "last_kept_available_strictly_before_next": last_kept_before_next,
            "kept_leak_hits": leak,
            "mixed_purge_days": mixed_days,
        }
        out["leak_hits"] += leak
    return out


def yearly_class_counts(market: pd.DataFrame, stock: pd.DataFrame, h: int) -> Dict[str, Any]:
    """只统计标签类别样本数，不拟合概率、不计算预测指标。"""
    m = market.copy()
    m["signal_date"] = m["signal_date"].astype(str)
    s = stock.copy()
    s["signal_date"] = s["signal_date"].astype(str)
    out: Dict[str, Any] = {"horizon": h, "market_valid_years": {}, "stock_valid_years": {}}
    start, end, next_start = period_bounds("valid")
    msub = m[(m["signal_date"] >= start) & (m["signal_date"] <= end)].copy()
    m_exit = msub[f"h{h}_exit_date"].map(_as_date_str)
    mkeep = msub.loc[~(m_exit.isna() | (m_exit >= next_start))]
    for year, g in mkeep.groupby(mkeep["signal_date"].str[:4]):
        vc = g[f"h{h}_label"].dropna().astype(str).value_counts()
        out["market_valid_years"][str(year)] = {
            "n_labeled": int(vc.sum()),
            "counts": {k: int(v) for k, v in vc.items()},
        }
    ssub = s[(s["signal_date"] >= start) & (s["signal_date"] <= end)].copy()
    savail = ssub[f"h{h}_label_available_date"].map(_as_date_str)
    skeep = ssub.loc[~(savail.isna() | (savail >= next_start))]
    for year, g in skeep.groupby(skeep["signal_date"].str[:4]):
        abs_vc = g[f"h{h}_abs_label"].dropna().astype(str).value_counts()
        rel_vc = g[f"h{h}_rel_label"].dropna().astype(str).value_counts()
        out["stock_valid_years"][str(year)] = {
            "n_abs_labeled": int(abs_vc.sum()),
            "abs_counts": {k: int(v) for k, v in abs_vc.items()},
            "n_rel_labeled": int(rel_vc.sum()),
            "rel_counts": {k: int(v) for k, v in rel_vc.items()},
        }
    return out


def main() -> None:
    """执行只读澄清核验并落盘。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audits").mkdir(parents=True, exist_ok=True)
    forward_before = snapshot_forward()
    labels_before = snapshot_parent_labels()
    cal = load_calendar()
    market = pd.read_parquet(PARENT_LABELS / "market_direction_labels.parquet")
    stock = pd.read_parquet(PARENT_LABELS / "stock_direction_labels.parquet")
    market["signal_date"] = market["signal_date"].astype(str)
    stock["signal_date"] = stock["signal_date"].astype(str)

    coverage = {str(h): coverage_denominators(stock, market, cal, h) for h in H_GRID}
    market_purge = {str(h): verify_market_purge(market, cal, h) for h in H_GRID}
    stock_purge = {str(h): verify_stock_purge(stock, market, cal, h) for h in H_GRID}
    yearly = yearly_class_counts(market, stock, 21)

    h21 = coverage["21"]
    reconcilation_ok = (
        h21["stock"]["n_abs_labeled"] == 708884
        and h21["stock"]["n_mature"] == 711692
        and h21["valid_t_close_all_days"] == 717992
        and h21["stock"]["n_abs_missing_all_rows"] == 9108
        and abs(h21["rates"]["readiness_abs_over_valid_t_close_all_days"] - 0.9873146218899375) < 1e-12
        and abs(h21["rates"]["phase0_abs_over_mature_valid_t_close"] - 0.9960544730023662) < 1e-12
        and h21["stock"]["abs_rel_labeled_equal"] is True
        and h21["stock"]["avail_date_mismatch"] == 0
    )
    purge_ok = all(market_purge[str(h)]["leak_hits"] == 0 and market_purge[str(h)]["align_fail"] == 0 for h in H_GRID)
    purge_ok = purge_ok and all(stock_purge[str(h)]["leak_hits"] == 0 for h in H_GRID)
    purge_ok = purge_ok and all(stock_purge[str(h)]["shared_market_label"]["date_mismatch_days"] == 0 for h in H_GRID)
    purge_ok = purge_ok and all(
        stock_purge[str(h)]["periods"][p]["mixed_purge_days"] == 0 for h in H_GRID for p in ("train", "valid")
    )
    for h in H_GRID:
        for p in ("train", "valid"):
            mp = market_purge[str(h)]["periods"][p]
            sp = stock_purge[str(h)]["periods"][p]
            purge_ok = purge_ok and mp["last_kept_exit_strictly_before_next"] is True
            purge_ok = purge_ok and sp["last_kept_available_strictly_before_next"] is True
            purge_ok = purge_ok and mp["n_purged"] == h
            purge_ok = purge_ok and sp["n_signal_days_purged"] == h

    labels_after = snapshot_parent_labels()
    forward_after = snapshot_forward()
    payload = {
        "package": PACKAGE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "calendar_end": cal[-1],
        "paper": False,
        "live": False,
        "no_training": True,
        "no_baseline_fit": True,
        "no_prediction_metrics": True,
        "no_ic": True,
        "no_backtest": True,
        "coverage_denominators": coverage,
        "market_purge": market_purge,
        "stock_purge": stock_purge,
        "yearly_h21_class_counts_no_metrics": yearly,
        "reconciliation_h21_ok": reconcilation_ok,
        "purge_boundary_ok": purge_ok,
        "parent_labels_untouched": labels_before == labels_after,
        "forward_untouched": forward_before == forward_after and len(forward_before) > 0,
        "parent_label_sha256": labels_after,
        "forward_n_files": len(forward_after),
    }
    _write_json(OUT / "audits" / "coverage_denominator_audit.json", coverage)
    _write_json(OUT / "audits" / "purge_boundary_audit.json", {"market": market_purge, "stock": stock_purge})
    _write_json(OUT / "audits" / "yearly_h21_class_counts.json", yearly)
    _write_json(OUT / "audits" / "clarification_audit.json", payload)
    print(
        json.dumps(
            {
                "ok": True,
                "reconciliation_h21_ok": reconcilation_ok,
                "purge_boundary_ok": purge_ok,
                "parent_labels_untouched": payload["parent_labels_untouched"],
                "forward_untouched": payload["forward_untouched"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
