#!/usr/bin/env python3
"""本地指数成分快照读取。

购买的 index_members 只读；之后的快照来自增量文件。
交易日使用 asof_date <= 当日的最近一份快照，不把更晚的名单提前。
Paper=NO，Live=NO。
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
MEMBERS_PATH = REPO / "data" / "instruments" / "index_members" / "index_members.parquet"
INCREMENT_PATH = REPO / "data" / "increment" / "normal" / "index_members_increment.parquet"
CSI300_INDEX = "000300.SH"


def to_qlib_code(code: str) -> str:
    """000001.SZ / SZ000001 → SZ000001。"""
    text = str(code).strip().upper()
    if text.endswith((".SH", ".SZ", ".BJ")):
        return text[-2:] + text[:6]
    if text[:2] in {"SH", "SZ", "BJ"} and len(text) >= 8:
        return text[:2] + text[2:8]
    raise ValueError(f"无法识别的成分代码: {code}")


def to_member_code(code: str) -> str:
    """SZ000001 → 000001.SZ。"""
    text = to_qlib_code(code)
    return f"{text[2:]}.{text[:2]}"


def _read_members(path: Path, index_code: str) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=["index_code", "asof_date", "code"])
    df = pd.read_parquet(path, columns=["index_code", "asof_date", "code"])
    df = df[df["index_code"].astype(str) == index_code].copy()
    df["asof_date"] = pd.to_datetime(df["asof_date"].astype(str)).dt.strftime("%Y-%m-%d")
    df["code"] = df["code"].astype(str)
    return df


def load_index_snapshots(index_code: str = CSI300_INDEX) -> pd.DataFrame:
    """合并购买快照和增量快照。同一天以增量覆盖，历史购买日不会被改写。"""
    base = _read_members(MEMBERS_PATH, index_code)
    inc = _read_members(INCREMENT_PATH, index_code)
    if inc.empty:
        out = base
    elif base.empty:
        out = inc
    else:
        replaced = set(inc["asof_date"])
        out = pd.concat([base[~base["asof_date"].isin(replaced)], inc], ignore_index=True)
    if out.empty:
        raise RuntimeError(f"本地没有 {index_code} 的成分快照")
    return out.drop_duplicates(["asof_date", "code"], keep="last")


def snapshot_bounds(index_code: str = CSI300_INDEX) -> Tuple[str, str]:
    """返回该指数快照的最早和最晚 asof_date。"""
    df = load_index_snapshots(index_code)
    return str(df["asof_date"].min()), str(df["asof_date"].max())


def members_on(day: str, snapshots: Optional[pd.DataFrame] = None, index_code: str = CSI300_INDEX) -> List[str]:
    """某一天的成分：取 asof_date <= day 的最近快照。"""
    df = load_index_snapshots(index_code) if snapshots is None else snapshots
    eligible = df[df["asof_date"] <= day]
    if eligible.empty:
        return []
    asof = eligible["asof_date"].max()
    codes = eligible.loc[eligible["asof_date"] == asof, "code"]
    return sorted({to_qlib_code(c) for c in codes})


def membership_by_day(
    dates: Sequence[str],
    index_code: str = CSI300_INDEX,
) -> Dict[str, set]:
    """按日给出成分集合。"""
    snapshots = load_index_snapshots(index_code)
    asofs = sorted(snapshots["asof_date"].unique())
    grouped = {d: set(members_on(d, snapshots, index_code)) for d in asofs}
    out: Dict[str, set] = {}
    for day in dates:
        prior = [d for d in asofs if d <= day]
        out[day] = set(grouped[prior[-1]]) if prior else set()
    return out


def membership_intervals(index_code: str = CSI300_INDEX) -> List[Tuple[str, np.datetime64, np.datetime64]]:
    """把快照收成闭区间，供原有 build_membership 使用。

    最后一份快照延续到 9999-12-31，表示之后沿用最近名单，而不是提前使用未来名单。
    """
    snapshots = load_index_snapshots(index_code)
    asofs = sorted(snapshots["asof_date"].unique())
    by_asof = {
        d: sorted({to_qlib_code(c) for c in snapshots.loc[snapshots["asof_date"] == d, "code"]})
        for d in asofs
    }
    records: List[Tuple[str, np.datetime64, np.datetime64]] = []
    for i, asof in enumerate(asofs):
        start = np.datetime64(asof, "D")
        if i + 1 < len(asofs):
            end = np.datetime64(asofs[i + 1], "D") - np.timedelta64(1, "D")
        else:
            end = np.datetime64("9999-12-31", "D")
        for code in by_asof[asof]:
            records.append((code, start, end))
    return records


def membership_mask(dates: Sequence[str], index_code: str = CSI300_INDEX) -> pd.DataFrame:
    """日期 × 股票布尔表。"""
    by_day = membership_by_day(dates, index_code)
    codes = sorted({c for members in by_day.values() for c in members})
    mask = pd.DataFrame(False, index=list(dates), columns=codes)
    for day, members in by_day.items():
        if members:
            mask.loc[day, list(members)] = True
    return mask
