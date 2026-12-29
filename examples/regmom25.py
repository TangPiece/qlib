#!/usr/bin/env python3
"""REGMOM25 共享因子：25 日对数价格加权回归动量。

公式与 triple_sleeve_wh_etf_sc_hist_v1.mom_score 冻结一致。
不套用白马过滤。CSI300 PIT + Qlib $adjclose。Paper=NO，Live=NO。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
if str(_QLIB_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(_QLIB_EXAMPLES))

MOM_WIN = 25
ANN_DAYS = 250.0
TOPK = 10


def mom_score(closes: Sequence[float]) -> float:
    """25 日对数价格加权回归动量：年化收益 × R²。权重从 1 线性到 2。

    不足 25 日、非有限或价格 <=0 时返回 NaN，调用方不得入选。
    """
    y = np.asarray(closes, dtype=float)
    if y.size != MOM_WIN or (not np.all(np.isfinite(y))) or np.any(y <= 0):
        return float("nan")
    y = np.log(y)
    x = np.arange(MOM_WIN, dtype=float)
    w = np.linspace(1.0, 2.0, MOM_WIN)
    w = w / w.sum()
    x_bar = np.sum(w * x)
    y_bar = np.sum(w * y)
    var_x = np.sum(w * (x - x_bar) ** 2)
    if var_x <= 0:
        return float("nan")
    slope = np.sum(w * (x - x_bar) * (y - y_bar)) / var_x
    intercept = y_bar - slope * x_bar
    y_hat = intercept + slope * x
    ss_res = np.sum(w * (y - y_hat) ** 2)
    ss_tot = np.sum(w * (y - y_bar) ** 2)
    r2 = 0.0 if ss_tot <= 0 else max(0.0, 1.0 - ss_res / ss_tot)
    ann = float(np.exp(slope * ANN_DAYS) - 1.0)
    return ann * r2


def _scores_equal(left: float, right: float) -> bool:
    """有限值要求绝对差为 0；双方 NaN 视为相等。"""
    left_nan = not np.isfinite(left)
    right_nan = not np.isfinite(right)
    if left_nan or right_nan:
        return bool(left_nan and right_nan)
    return abs(float(left) - float(right)) == 0.0


def assert_matches_triple_sleeve(n_random: int = 32, seed: int = 20261227) -> None:
    """启动对账：随机 25 日序列必须与三腿 mom_score 完全一致。"""
    import triple_sleeve_wh_etf_sc_hist_v1 as triple  # noqa: WPS433

    rng = np.random.default_rng(seed)
    cases: List[np.ndarray] = []
    for _ in range(n_random):
        # 正价格随机游走，覆盖正常可算样本。
        shocks = rng.normal(0.0, 0.02, size=MOM_WIN)
        path = 10.0 * np.exp(np.cumsum(shocks))
        cases.append(path.astype(float))
    # 边界：含非正价格、含 NaN、长度不足。
    bad_neg = np.linspace(10.0, 12.0, MOM_WIN)
    bad_neg[7] = -1.0
    cases.append(bad_neg)
    bad_nan = np.linspace(10.0, 12.0, MOM_WIN)
    bad_nan[3] = np.nan
    cases.append(bad_nan)
    cases.append(np.linspace(10.0, 12.0, MOM_WIN - 1))
    for closes in cases:
        ours = mom_score(closes)
        theirs = triple.mom_score(closes)
        if not _scores_equal(ours, theirs):
            raise AssertionError(
                f"REGMOM25 与三腿 mom_score 不一致: ours={ours} theirs={theirs} closes={closes}"
            )


def _lower_code(code: str) -> str:
    """账本列名统一小写。"""
    return str(code).strip().lower()


def build_score_panel(
    adjclose: pd.DataFrame,
    members: Dict[np.datetime64, set],
    dates: Sequence[pd.Timestamp],
) -> pd.DataFrame:
    """按交易日滚动计算 CSI300 PIT 成分的 REGMOM25 分数。

    窗口右端含信号日 T，禁止使用 T 之后价格。非成分或不可算记 NaN，不填补。
    """
    adj = adjclose.copy()
    adj.index = pd.to_datetime(adj.index).normalize()
    adj.columns = [_lower_code(c) for c in adj.columns]
    adj = adj.sort_index()
    date_list = [pd.Timestamp(ts).normalize() for ts in dates]
    cols = sorted(adj.columns)
    score = pd.DataFrame(np.nan, index=pd.DatetimeIndex(date_list), columns=cols, dtype=float)
    cal = list(adj.index)
    loc_map = {pd.Timestamp(ts).normalize(): i for i, ts in enumerate(cal)}
    values = adj.to_numpy(dtype=float)
    col_index = {code: j for j, code in enumerate(cols)}
    for ts in date_list:
        loc = loc_map.get(ts)
        if loc is None or loc < MOM_WIN - 1:
            continue
        day_key = np.datetime64(str(ts.date()))
        names = members.get(day_key, set())
        window = values[loc - (MOM_WIN - 1) : loc + 1, :]
        if window.shape[0] != MOM_WIN:
            continue
        for raw in names:
            code = _lower_code(raw)
            j = col_index.get(code)
            if j is None:
                continue
            score.at[ts, code] = mom_score(window[:, j])
    return score


def top_from_score(
    score_row: pd.Series,
    names: Iterable[str],
    topk: int = TOPK,
) -> List[Tuple[str, float]]:
    """高分做多；并列代码升序。不足 topk 由调用方硬失败。"""
    rows: List[Tuple[str, float]] = []
    for raw in names:
        code = _lower_code(raw)
        value = float(score_row.get(code, np.nan)) if code in score_row.index else float("nan")
        if np.isfinite(value):
            rows.append((code, value))
    rows.sort(key=lambda item: (-item[1], item[0]))
    return rows[:topk]


def members_lower(members: Dict[np.datetime64, set], ts: pd.Timestamp) -> List[str]:
    """当天 PIT 成分转小写。"""
    day = np.datetime64(str(pd.Timestamp(ts).date()))
    return sorted(_lower_code(code) for code in members.get(day, ()))


def coverage_stats(
    adjclose: pd.DataFrame,
    score: pd.DataFrame,
    members: Dict[np.datetime64, set],
    dates: Sequence[pd.Timestamp],
) -> dict:
    """记录 PIT 成分日的 adjclose / 25 日可算覆盖，不填补。"""
    adj = adjclose.copy()
    adj.index = pd.to_datetime(adj.index).normalize()
    adj.columns = [_lower_code(c) for c in adj.columns]
    total = 0
    adj_ok = 0
    score_ok = 0
    days_lt_10 = 0
    for ts in dates:
        ts = pd.Timestamp(ts).normalize()
        names = members_lower(members, ts)
        n_valid = 0
        for code in names:
            total += 1
            if ts in adj.index and code in adj.columns and np.isfinite(float(adj.at[ts, code])):
                adj_ok += 1
            value = float("nan")
            if ts in score.index and code in score.columns:
                value = float(score.at[ts, code])
            if np.isfinite(value):
                score_ok += 1
                n_valid += 1
        if n_valid < TOPK:
            days_lt_10 += 1
    return {
        "n_member_days": int(total),
        "adjclose_coverage": (adj_ok / total) if total else None,
        "score_coverage": (score_ok / total) if total else None,
        "n_dates": int(len(list(dates))),
        "n_dates_valid_lt_10": int(days_lt_10),
        "silent_fill": False,
    }


# 导入即对账，防止公式漂移。
assert_matches_triple_sleeve()
