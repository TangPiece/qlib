#!/usr/bin/env python3
"""Market_Stock_Direction_Phase1A_1D_Execution_Readiness_v1

只读检查 Phase 1A / 1D 现有标签与时间切分资格。
不训练、不计算 IC、不回测、不重生成标签、不改 Forward。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

PROJECT = "Market_Stock_Direction_TurningPoint_Research_v1"
PACKAGE = "Market_Stock_Direction_Phase1A_1D_Execution_Readiness_v1"
ROOT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output") / PROJECT
PARENT_LABELS = ROOT / "Direction_Label_And_Data_Qualification_v1" / "labels"
OUT = ROOT / PACKAGE
CAL_PATH = Path("/Users/900game/.qlib/qlib_data/cn_data/calendars/day.txt")
H_GRID = (1, 5, 10, 21, 42, 63)

TRAIN_START, TRAIN_END = "2017-01-03", "2020-12-31"
VALID_START, VALID_END = "2021-01-04", "2022-12-30"
OOS_START, OOS_END = "2023-01-03", "2026-12-17"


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


def load_calendar() -> List[str]:
    """读取交易日历。"""
    return [x.strip() for x in CAL_PATH.read_text(encoding="utf-8").splitlines() if x.strip()]


def period_of(day: str) -> str:
    """按冻结切分给信号日分期。"""
    if TRAIN_START <= day <= TRAIN_END:
        return "train"
    if VALID_START <= day <= VALID_END:
        return "valid"
    if OOS_START <= day <= OOS_END:
        return "oos"
    return "other"


def class_dist(series: pd.Series) -> Dict[str, Any]:
    """类别分布。"""
    vc = series.dropna().astype(str).value_counts()
    n = int(vc.sum())
    return {
        "n_labeled": n,
        "counts": {k: int(v) for k, v in vc.items()},
        "ratios": {k: (float(v) / n if n else None) for k, v in vc.items()},
    }


def audit_market(cal: List[str]) -> Dict[str, Any]:
    """市场方向标签只读资格。"""
    df = pd.read_parquet(PARENT_LABELS / "market_direction_labels.parquet")
    df["signal_date"] = df["signal_date"].astype(str)
    out: Dict[str, Any] = {"n_rows": int(len(df)), "horizons": {}}
    cal_index = {d: i for i, d in enumerate(cal)}
    for h in H_GRID:
        rec: Dict[str, Any] = {}
        mature = df[f"h{h}_mature"] == True  # noqa: E712
        labeled = df[f"h{h}_label"].notna()
        rec["n_mature"] = int(mature.sum())
        rec["n_labeled"] = int((mature & labeled).sum())
        rec["complete_rate"] = float((mature & labeled).sum() / mature.sum()) if mature.any() else None
        by_period = {}
        purge = {}
        for period, start, end, next_start in (
            ("train", TRAIN_START, TRAIN_END, VALID_START),
            ("valid", VALID_START, VALID_END, OOS_START),
            ("oos", OOS_START, OOS_END, None),
        ):
            sub = df[(df["signal_date"] >= start) & (df["signal_date"] <= end)].copy()
            # Purging：标签退出日不得进入下一期
            if next_start is not None:
                exit_dates = sub[f"h{h}_exit_date"].astype(str)
                cross = exit_dates >= next_start
                n_purged = int(cross.fillna(False).sum())
                keep = sub.loc[~cross.fillna(True)]
            else:
                n_purged = 0
                keep = sub
            labeled_keep = keep[keep[f"h{h}_label"].notna()]
            by_period[period] = {
                "n_signal": int(len(sub)),
                "n_purged": n_purged,
                "n_kept": int(len(keep)),
                "n_labeled_kept": int(len(labeled_keep)),
                "class_dist": class_dist(labeled_keep[f"h{h}_label"]),
            }
            # 边界日期：该期内最后一个未被 purge 的信号日
            purge[period] = {
                "next_period_start": next_start,
                "n_purged": n_purged,
                "last_kept_signal": None if keep.empty else str(keep["signal_date"].max()),
            }
        rec["by_period"] = by_period
        rec["purge"] = purge
        # 对齐：成熟样本的 exit 日应等于信号日后第 H 个交易日
        align_fail = 0
        for row in df.loc[mature].itertuples(index=False):
            d = str(row.signal_date)
            if d not in cal_index:
                align_fail += 1
                continue
            i = cal_index[d]
            if i + h >= len(cal) or str(getattr(row, f"h{h}_exit_date")) != cal[i + h]:
                align_fail += 1
        rec["align_fail"] = align_fail
        out["horizons"][str(h)] = rec
    return out


def audit_stock() -> Dict[str, Any]:
    """个股方向标签只读资格。"""
    df = pd.read_parquet(PARENT_LABELS / "stock_direction_labels.parquet")
    df["signal_date"] = df["signal_date"].astype(str)
    out: Dict[str, Any] = {"n_rows": int(len(df)), "horizons": {}}
    for h in H_GRID:
        rec: Dict[str, Any] = {}
        abs_col = f"h{h}_abs_label"
        rel_col = f"h{h}_rel_label"
        rec["n_abs_labeled"] = int(df[abs_col].notna().sum())
        rec["n_rel_labeled"] = int(df[rel_col].notna().sum())
        rec["abs_complete_rate"] = float(df[abs_col].notna().mean())
        rec["rel_complete_rate"] = float(df[rel_col].notna().mean())
        by_period = {}
        for period, start, end, next_start in (
            ("train", TRAIN_START, TRAIN_END, VALID_START),
            ("valid", VALID_START, VALID_END, OOS_START),
            ("oos", OOS_START, OOS_END, None),
        ):
            sub = df[(df["signal_date"] >= start) & (df["signal_date"] <= end)].copy()
            if next_start is not None:
                # 个股标签可用日与市场相同：T+H
                avail = sub[f"h{h}_label_available_date"].astype(str)
                cross = avail >= next_start
                n_purged = int(cross.fillna(False).sum())
                keep = sub.loc[~cross.fillna(True)]
            else:
                n_purged = 0
                keep = sub
            by_period[period] = {
                "n_rows": int(len(sub)),
                "n_purged": n_purged,
                "n_kept": int(len(keep)),
                "n_abs_labeled_kept": int(keep[abs_col].notna().sum()),
                "n_rel_labeled_kept": int(keep[rel_col].notna().sum()),
                "abs_class_dist": class_dist(keep[abs_col]),
                "rel_class_dist": class_dist(keep[rel_col]),
                "n_signal_days_kept": int(keep["signal_date"].nunique()),
                "n_instruments_kept": int(keep["instrument"].nunique()),
            }
        rec["by_period"] = by_period
        out["horizons"][str(h)] = rec
    return out


def main() -> None:
    """执行只读资格审查并落盘。"""
    OUT.mkdir(parents=True, exist_ok=True)
    cal = load_calendar()
    market = audit_market(cal)
    stock = audit_stock()
    payload = {
        "package": PACKAGE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "calendar_end": cal[-1],
        "splits": {
            "train": [TRAIN_START, TRAIN_END],
            "valid": [VALID_START, VALID_END],
            "oos": [OOS_START, OOS_END],
        },
        "market": market,
        "stock": stock,
        "paper": False,
        "live": False,
        "no_training": True,
        "no_ic": True,
        "no_backtest": True,
    }
    _write_json(OUT / "data_readiness_audit.json", payload)
    print(json.dumps({"ok": True, "out": str(OUT / "data_readiness_audit.json")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
