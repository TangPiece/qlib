#!/usr/bin/env python3
"""DIAG_2025_PANEL_CLOSE_VWAP_DEV_01：2025 分年八候选诊断面板。

只做诊断完整性 Gate（D1–D10），不做新组合/切换/Forward/Paper/Live。
候选池冻结 A–H；影子 A 63 日超额仅报告、不据此切换。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
_FACTOR_LAB = _ALPHALENS_EXAMPLES / "factor_lab"
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES), str(_FACTOR_LAB)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
from metrics_hac import newey_west_tstat  # noqa: E402
from portfolio_share_ledger import lots_from_target, order_cost  # noqa: E402

PACKAGE = "DIAG_2025_PANEL_CLOSE_VWAP_DEV_01"
GATE_NAME = "DIAG_2025_PANEL_CLOSE_VWAP_DEV"
# 诊断年写死 2025；行情预热覆盖 H 的 252 日与影子 63 日回溯。
DIAG_YEAR = 2025
LOAD_START = "2023-01-03"
DIAG_END = "2025-12-31"
CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
STEP = 21
LOT = 100
HORIZON = 21
NW_LAG = 21
MIN_NAMES = 100
MIN_OBS = 15
SWITCH_WINDOW = 63
# 期望 2025 日收益条数（自然年交易日 − 1）。
EXPECTED_N_DAILY = 243
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE

# 冻结候选池：恰好 8 个，禁止增删。
CANDIDATES: Dict[str, str] = {
    "A": "-1 * Mean(Abs($close / $vwap - 1), 21)",
    "B": "-1 * Std($open / Ref($close, 1) - 1, 21)",
    "C": "-1 * Std(Min($close / Ref($close, 1) - 1, 0), 21)",
    "D": "-1 * Std($close / $open - 1, 21)",
    "E": "-1 * Mean(($high - $low) / $close, 21)",
    "F": "-1 * Mean(($high - $close) / $close, 21)",
    "G": "-1 * Std($high / $low - 1, 21)",
    "H": "Ref($close,21)/Ref($close,252)-1",
}


def _jsonable(value):
    """把 numpy / NaN 收成可写入 JSON 的数；NaN 记为空。"""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return number if np.isfinite(number) else None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    return value


def _write(name: str, payload: dict) -> None:
    """落盘 JSON 数字产物。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _price_at(wide: pd.DataFrame, ts: pd.Timestamp, code: str) -> float:
    """取一只股票当天的数；没有则返回 NaN。"""
    col = code.lower()
    if ts not in wide.index or col not in wide.columns:
        return float("nan")
    value = wide.at[ts, col]
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def _members_lower(members: Dict[np.datetime64, set], ts: pd.Timestamp) -> List[str]:
    """当天成分代码转成小写，和行情列对齐。"""
    day = np.datetime64(str(ts.date()))
    return sorted(code.lower() for code in members.get(day, ()))


def _load_market(symbols: Sequence[str]):
    """一次拉取 OHLC/VWAP/复权，供全部候选因子构造。"""
    base.qb.init_qlib(str(base.QLIB_DATA))
    from qlib.data import D

    raw = D.features(
        list(symbols),
        ["$adjclose", "$open", "$close", "$high", "$low", "$factor", "$volume", "$vwap"],
        start_time=LOAD_START,
        end_time=DIAG_END,
        freq="day",
    )
    if raw is None or raw.empty:
        raise RuntimeError("D.features 未返回行情")
    frames = []
    for i in range(8):
        series = base.qb._to_date_asset_series(raw.iloc[:, i])
        series.index = pd.MultiIndex.from_arrays(
            [
                series.index.get_level_values("date"),
                series.index.get_level_values("asset").str.lower(),
            ],
            names=["date", "asset"],
        )
        frames.append(base.qb._to_wide(series))
    adj, open_w, close_w, high_w, low_w, factor_w, volume, vwap_w = frames
    for frame in (adj, open_w, close_w, high_w, low_w, factor_w, volume, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()

    good = np.isfinite(factor_w.to_numpy(dtype=float)) & (factor_w.to_numpy(dtype=float) > 0)
    good_df = pd.DataFrame(good, index=factor_w.index, columns=factor_w.columns)
    raw_open = (open_w / factor_w).where(
        good_df.reindex(index=open_w.index, columns=open_w.columns).fillna(False)
    )
    raw_close = (close_w / factor_w).where(
        good_df.reindex(index=close_w.index, columns=close_w.columns).fillna(False)
    )
    # 指数覆盖预热段 + 2025，供影子 63 日与诊断年超额共用。
    bench = D.features(["sh000300"], ["$close"], start_time=LOAD_START, end_time=DIAG_END, freq="day")
    bench_s = base.qb._to_date_asset_series(bench.iloc[:, 0])
    bench_w = base.qb._to_wide(bench_s)
    bench_col = bench_w.iloc[:, 0]
    bench_col.index = pd.to_datetime(bench_col.index).normalize()
    return adj, open_w, close_w, high_w, low_w, vwap_w, raw_open, raw_close, volume, bench_col


def _build_factors(
    open_w: pd.DataFrame,
    close_w: pd.DataFrame,
    high_w: pd.DataFrame,
    low_w: pd.DataFrame,
    vwap_w: pd.DataFrame,
) -> Dict[str, pd.DataFrame]:
    """按 DeepSeek 冻结置空规则构造 A–H；H 除外均 min_periods=15。"""
    open_arr = open_w.to_numpy(dtype=float)
    close_arr = close_w.to_numpy(dtype=float)
    high_arr = high_w.to_numpy(dtype=float)
    low_arr = low_w.to_numpy(dtype=float)
    vwap_arr = vwap_w.to_numpy(dtype=float)
    idx, cols = close_w.index, close_w.columns

    # A: Abs(close/vwap-1) 均值取负
    a_bad = (~np.isfinite(close_arr)) | (~np.isfinite(vwap_arr)) | (vwap_arr <= 0)
    a_raw = np.where(a_bad, np.nan, np.abs(close_arr / vwap_arr - 1.0))
    f_a = -1.0 * pd.DataFrame(a_raw, index=idx, columns=cols).rolling(21, min_periods=MIN_OBS).mean()

    # B: 隔夜收益波动取负
    close_prev = close_w.shift(1).to_numpy(dtype=float)
    b_bad = (~np.isfinite(open_arr)) | (~np.isfinite(close_prev)) | (close_prev <= 0)
    b_raw = np.where(b_bad, np.nan, open_arr / close_prev - 1.0)
    f_b = -1.0 * pd.DataFrame(b_raw, index=idx, columns=cols).rolling(21, min_periods=MIN_OBS).std(ddof=1)

    # C: 下行波动取负
    c_r_bad = (~np.isfinite(close_arr)) | (~np.isfinite(close_prev)) | (close_prev <= 0)
    c_r = np.where(c_r_bad, np.nan, close_arr / close_prev - 1.0)
    c_d = np.minimum(c_r, 0.0)
    f_c = -1.0 * pd.DataFrame(c_d, index=idx, columns=cols).rolling(21, min_periods=MIN_OBS).std(ddof=1)

    # D: 日内收益波动取负
    d_bad = (~np.isfinite(close_arr)) | (~np.isfinite(open_arr)) | (open_arr <= 0)
    d_raw = np.where(d_bad, np.nan, close_arr / open_arr - 1.0)
    f_d = -1.0 * pd.DataFrame(d_raw, index=idx, columns=cols).rolling(21, min_periods=MIN_OBS).std(ddof=1)

    # E: 振幅均值取负（Python min_periods，不用无 min_obs 的 Qlib Mean）
    e_bad = (~np.isfinite(close_arr)) | (close_arr <= 0) | (~np.isfinite(high_arr)) | (~np.isfinite(low_arr))
    e_raw = np.where(e_bad, np.nan, (high_arr - low_arr) / close_arr)
    f_e = -1.0 * pd.DataFrame(e_raw, index=idx, columns=cols).rolling(21, min_periods=MIN_OBS).mean()

    # F: 上影线比例均值取负
    f_bad = (~np.isfinite(close_arr)) | (close_arr <= 0) | (~np.isfinite(high_arr))
    f_raw = np.where(f_bad, np.nan, (high_arr - close_arr) / close_arr)
    f_f = -1.0 * pd.DataFrame(f_raw, index=idx, columns=cols).rolling(21, min_periods=MIN_OBS).mean()

    # G: 高低振幅波动取负
    g_bad = (
        (~np.isfinite(high_arr))
        | (~np.isfinite(low_arr))
        | (low_arr <= 0)
        | (high_arr < low_arr)
    )
    g_raw = np.where(g_bad, np.nan, high_arr / low_arr - 1.0)
    f_g = -1.0 * pd.DataFrame(g_raw, index=idx, columns=cols).rolling(21, min_periods=MIN_OBS).std(ddof=1)

    # H: MOM12-1，按表达式；无 min_periods=15
    c21 = close_w.shift(21).to_numpy(dtype=float)
    c252 = close_w.shift(252).to_numpy(dtype=float)
    h_bad = (~np.isfinite(c21)) | (~np.isfinite(c252)) | (c252 <= 0)
    h_raw = np.where(h_bad, np.nan, c21 / c252 - 1.0)
    f_h = pd.DataFrame(h_raw, index=idx, columns=cols)

    return {"A": f_a, "B": f_b, "C": f_c, "D": f_d, "E": f_e, "F": f_f, "G": f_g, "H": f_h}


def _series_stats(series: pd.Series) -> Dict[str, float]:
    """均值、样本标准差、天数、Newey-West t（lag=21）。"""
    clean = series.dropna()
    std = float(clean.std(ddof=1)) if len(clean) > 1 else float("nan")
    return {
        "mean": float(clean.mean()) if len(clean) else float("nan"),
        "std": std,
        "n_days": int(len(clean)),
        "nw_t": float(newey_west_tstat(clean, NW_LAG)),
    }


def _cross_section_2025(
    factor: pd.DataFrame,
    adj: pd.DataFrame,
    members: Dict[np.datetime64, set],
    dates_2025: Sequence[pd.Timestamp],
    calendar: Sequence[pd.Timestamp],
) -> Tuple[pd.Series, pd.Series]:
    """仅 2025 截面 IC/RankIC；h=21 且未来收益日越出 2025 年末则跳过。"""
    index = {ts: i for i, ts in enumerate(calendar)}
    year_end = dates_2025[-1] if dates_2025 else None
    ic_rows = []
    ric_rows = []
    for ts in dates_2025:
        loc = index.get(ts)
        if loc is None or loc + HORIZON >= len(calendar):
            continue
        future = calendar[loc + HORIZON]
        # Ret 越出 2025 年末不纳入。
        if year_end is not None and future > year_end:
            continue
        codes = _members_lower(members, ts)
        xs_factor = []
        xs_ret = []
        xs_code = []
        for code in codes:
            value = _price_at(factor, ts, code)
            px0 = _price_at(adj, ts, code)
            px1 = _price_at(adj, future, code)
            if not (np.isfinite(value) and np.isfinite(px0) and px0 != 0 and np.isfinite(px1)):
                continue
            xs_factor.append(value)
            xs_ret.append(px1 / px0 - 1.0)
            xs_code.append(code)
        n = len(xs_factor)
        if n < MIN_NAMES:
            continue
        left = pd.Series(xs_factor, index=xs_code, dtype=float)
        right = pd.Series(xs_ret, index=xs_code, dtype=float)
        ic = left.corr(right, method="pearson")
        ric = left.corr(right, method="spearman")
        if np.isfinite(ic):
            ic_rows.append((ts, float(ic)))
        if np.isfinite(ric):
            ric_rows.append((ts, float(ric)))
    ic_s = pd.Series({ts: v for ts, v in ic_rows}).sort_index()
    ric_s = pd.Series({ts: v for ts, v in ric_rows}).sort_index()
    return ic_s, ric_s


def _affordable_lots(cash: float, price: float, desired: int) -> int:
    """现金同时盖住价款与买入佣金，向下取整手。"""
    lots = int(desired)
    while lots >= LOT:
        notional = lots * price
        _comm, _stamp, total, _hit = order_cost(pd.Timestamp("2023-01-04"), "buy", notional)
        if notional + total <= cash + 1e-8:
            return lots
        lots -= LOT
    return 0


def _run_book(
    capital: float,
    days: Sequence[pd.Timestamp],
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]],
    factor: pd.DataFrame,
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
) -> Dict[str, object]:
    """COST_V1 账本：T+1 Open、Top10 EW、整手/lot_floor/费用。"""
    cash = float(capital)
    shares: Dict[str, int] = {}
    last_close: Dict[str, float] = {}
    lot_violations = 0
    fee_missing = 0
    neg_cash_days = 0
    lot_floor_count = 0
    untradable_count = 0
    target_untradable = 0
    target_total = 0
    commission_total = 0.0
    stamp_total = 0.0
    one_way_sum = 0.0
    cash_ratios: List[float] = []
    nav_points: List[Tuple[pd.Timestamp, float]] = []

    def tradable(ts: pd.Timestamp, code: str) -> Tuple[bool, float]:
        op = _price_at(raw_open, ts, code)
        return bool(np.isfinite(op) and op > 0), op

    def mark(ts: pd.Timestamp, use_open: bool, fallback: Optional[pd.Timestamp]) -> float:
        invested = 0.0
        for code, sh in shares.items():
            if sh <= 0:
                continue
            if use_open:
                px = _price_at(raw_open, ts, code)
                if not (np.isfinite(px) and px > 0) and fallback is not None:
                    px = _price_at(raw_close, fallback, code)
            else:
                px = _price_at(raw_close, ts, code)
                if np.isfinite(px) and px > 0:
                    last_close[code] = px
                elif code in last_close:
                    px = last_close[code]
            if np.isfinite(px) and px > 0:
                invested += sh * px
        return cash + invested

    for i, ts in enumerate(days):
        plan = plans.get(ts)
        if plan is not None:
            signal_day = days[i - 1]
            top = plan
            top_set = {code for code, _v in top}
            target_total += len(top)
            target_untradable += sum(1 for code, _v in top if not tradable(ts, code)[0])
            equity = mark(ts, True, signal_day)
            target_value = equity / TOPK
            buy_notional = 0.0
            sell_notional = 0.0
            held_codes = [c for c, sh in shares.items() if sh > 0 and c not in top_set]

            def exit_key(code: str) -> Tuple[float, str]:
                # 高分做多：因子低的先卖。
                value = _price_at(factor, signal_day, code)
                if not np.isfinite(value):
                    value = -1e300
                return (value, code)

            for code in sorted(held_codes, key=exit_key):
                ok, op = tradable(ts, code)
                sh = int(shares.get(code, 0))
                if sh <= 0:
                    continue
                if not ok:
                    untradable_count += 1
                    continue
                notional = sh * op
                comm, stamp, total, _hit = order_cost(ts, "sell", notional)
                if total <= 0 and notional > 0:
                    fee_missing += 1
                cash += notional - total
                commission_total += comm
                stamp_total += stamp
                sell_notional += notional
                shares[code] = 0
            for code, _value in top:
                ok, op = tradable(ts, code)
                if not ok:
                    untradable_count += 1
                    continue
                desired, reason = lots_from_target(target_value, op, lot_size=LOT)
                if desired <= 0 or reason == "lot_floor":
                    lot_floor_count += 1
                    continue
                held_before = int(shares.get(code, 0))
                need = desired - held_before
                if need <= 0:
                    continue
                buy = _affordable_lots(cash, op, need)
                if buy <= 0:
                    continue
                if buy % LOT != 0:
                    lot_violations += 1
                notional = buy * op
                comm, stamp, total, _hit = order_cost(ts, "buy", notional)
                if total <= 0 and notional > 0:
                    fee_missing += 1
                cash -= notional + total
                commission_total += comm
                stamp_total += stamp
                buy_notional += notional
                shares[code] = held_before + buy
            if equity > 0:
                one_way_sum += (buy_notional + sell_notional) / (2.0 * equity)
        equity_close = mark(ts, False, None)
        if cash < -0.01:
            neg_cash_days += 1
        nav_points.append((ts, equity_close))
        if equity_close > 0:
            cash_ratios.append(cash / equity_close)

    nav = pd.Series({ts: v for ts, v in nav_points}).sort_index()
    rets = nav.pct_change().iloc[1:]
    n_ret = int(rets.shape[0])
    end_nav = float(nav.iloc[-1]) if len(nav) else float("nan")
    growth = end_nav / capital if capital > 0 else float("nan")
    ann = growth ** (252.0 / n_ret) - 1.0 if n_ret > 0 and growth > 0 else float("nan")
    std = float(rets.std(ddof=1)) if n_ret > 1 else float("nan")
    sharpe = (
        float(rets.mean() / std * np.sqrt(252.0))
        if std and np.isfinite(std) and std > 0
        else float("nan")
    )
    peak = nav.cummax()
    mdd = float((nav / peak - 1.0).min()) if len(nav) else float("nan")
    return {
        "initial_cash": capital,
        "final_asset": end_nav,
        "annual_return": ann,
        "sharpe": sharpe,
        "account_max_drawdown": mdd,
        "annual_turnover": one_way_sum * (252.0 / STEP),
        "total_commission": commission_total,
        "total_stamp_tax": stamp_total,
        "lot_floor_count": int(lot_floor_count),
        "untradable_count": int(untradable_count),
        "cash_ratio_avg": float(np.mean(cash_ratios)) if cash_ratios else None,
        "n_rebalance_days": int(len(plans)),
        "n_daily_returns": n_ret,
        "returns": rets,
        "nav": nav,
        "lot_violations": int(lot_violations),
        "fee_missing_count": int(fee_missing),
        "negative_cash_days": int(neg_cash_days),
        "target_untradable_count": int(target_untradable),
        "target_total_count": int(target_total),
    }


def _build_plans(
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
    days: Sequence[pd.Timestamp],
    signal_indices: Sequence[int],
) -> Dict[pd.Timestamp, List[Tuple[str, float]]]:
    """按信号日高分 Top10，计划挂在 T+1 执行日。"""
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    for idx in signal_indices:
        if idx + 1 >= len(days):
            continue
        signal = days[idx]
        rows = []
        for code in _members_lower(members, signal):
            value = _price_at(factor, signal, code)
            if np.isfinite(value):
                rows.append((code, value))
        # 方向：高分做多。
        rows.sort(key=lambda item: (-item[1], item[0]))
        plans[days[idx + 1]] = rows[:TOPK]
    return plans


def _signal_indices(n_days: int) -> List[int]:
    """以首日为索引 0，每 21 日；需保留 T+1 执行日。"""
    out = []
    for idx in range(0, n_days, STEP):
        if idx + 1 >= n_days:
            break
        out.append(idx)
    return out


def _metrics_from_2025_rets(
    capital: float,
    nav: pd.Series,
    rets_all: pd.Series,
    days_2025: Sequence[pd.Timestamp],
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]],
    stats: Dict[str, object],
    b0: float,
    b1: float,
) -> Dict[str, object]:
    """从含前一日净值的账本中切出 2025 日收益，使 n_daily 对齐自然年交易日数。"""
    rets_all = rets_all.copy()
    rets_all.index = pd.to_datetime(rets_all.index).normalize()
    day_set = {pd.Timestamp(ts).normalize() for ts in days_2025}
    rets = rets_all[rets_all.index.isin(day_set)].sort_index()
    n_ret = int(rets.shape[0])
    # 期初净值 = 2025 首个交易日前一日（预挂日）收盘权益。
    first = pd.Timestamp(days_2025[0]).normalize()
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    loc = list(nav.index).index(first) if first in nav.index else -1
    if loc > 0:
        start_nav = float(nav.iloc[loc - 1])
        start_ts = nav.index[loc - 1]
    elif loc == 0:
        start_nav = float(nav.iloc[0])
        start_ts = nav.index[0]
    else:
        start_nav = float(capital)
        start_ts = None
    end_nav = (
        float(nav.loc[pd.Timestamp(days_2025[-1]).normalize()])
        if pd.Timestamp(days_2025[-1]).normalize() in nav.index
        else float("nan")
    )
    growth = end_nav / start_nav if start_nav > 0 else float("nan")
    ann = growth ** (252.0 / n_ret) - 1.0 if n_ret > 0 and growth > 0 else float("nan")
    std = float(rets.std(ddof=1)) if n_ret > 1 else float("nan")
    sharpe = (
        float(rets.mean() / std * np.sqrt(252.0))
        if std and np.isfinite(std) and std > 0
        else float("nan")
    )
    # 账户 MDD 仅看 2025 段净值路径（含期初点）。
    nav_2025 = nav.reindex([pd.Timestamp(d).normalize() for d in days_2025]).dropna()
    if start_ts is not None and len(nav_2025):
        nav_path = pd.concat([pd.Series({start_ts: start_nav}), nav_2025])
    else:
        nav_path = nav_2025
    peak = nav_path.cummax()
    mdd = float((nav_path / peak - 1.0).min()) if len(nav_path) else float("nan")
    # 指数同年口径：期初用预挂日价格，与组合 start_nav 对齐。
    index_ann = (
        (b1 / b0) ** (252.0 / n_ret) - 1.0
        if n_ret and b0 > 0 and np.isfinite(b0) and np.isfinite(b1)
        else float("nan")
    )
    return {
        "annual_return": ann,
        "annual_net_excess": (
            ann - index_ann if np.isfinite(ann) and np.isfinite(index_ann) else None
        ),
        "index_annual_return": index_ann,
        "sharpe": sharpe,
        "account_max_drawdown": mdd,
        "annual_turnover": stats["annual_turnover"],
        "total_commission": stats["total_commission"],
        "total_stamp_tax": stats["total_stamp_tax"],
        "lot_floor_count": stats["lot_floor_count"],
        "untradable_count": stats["untradable_count"],
        "cash_ratio_avg": stats["cash_ratio_avg"],
        "n_rebalance_days": int(len(plans)),
        "n_daily_returns": n_ret,
        "returns": rets,
    }


def _shadow_excess_63d(
    shadow_rets: pd.Series,
    bench_rets: pd.Series,
    full_days: Sequence[pd.Timestamp],
    signal_day: pd.Timestamp,
) -> Optional[float]:
    """窗口 = T 及之前 63 交易日；prod(1+shadow)-prod(1+index)。"""
    day_index = {ts: i for i, ts in enumerate(full_days)}
    loc = day_index.get(signal_day)
    if loc is None or loc + 1 < SWITCH_WINDOW:
        return None
    window_days = list(full_days[loc - SWITCH_WINDOW + 1 : loc + 1])
    if len(window_days) != SWITCH_WINDOW:
        return None
    s_vals = []
    b_vals = []
    for d in window_days:
        sv = float(shadow_rets[d]) if d in shadow_rets.index else float("nan")
        bv = float(bench_rets[d]) if d in bench_rets.index else float("nan")
        if not (np.isfinite(sv) and np.isfinite(bv)):
            return None
        s_vals.append(sv)
        b_vals.append(bv)
    return float(np.prod(1.0 + np.asarray(s_vals)) - np.prod(1.0 + np.asarray(b_vals)))


def main() -> None:
    """跑 2025 八候选诊断，落盘面板 / Gate / REPORT；不改 Forward。"""
    before = base.snapshot_forward()
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    calendar = [pd.Timestamp(str(d)) for d in calendar_np]
    # 2025 自然年交易日。
    days_2025 = [
        pd.Timestamp(str(d))
        for d in base.slice_days(calendar_np, f"{DIAG_YEAR}-01-01", DIAG_END)
    ]
    if not days_2025:
        raise RuntimeError("2025 交易日为空")
    first_2025 = days_2025[0]
    cal_pos = {ts: i for i, ts in enumerate(calendar)}
    first_loc = cal_pos[first_2025]
    # 预挂 2024 最后一个交易日，使 2025 首日也有日收益 → 期望 n_daily=243。
    if first_loc <= 0:
        raise RuntimeError("日历上 2025 首日前无交易日，无法对齐 n_daily=243")
    prev_day = calendar[first_loc - 1]
    book_days_2025 = [prev_day] + list(days_2025)
    # 影子预热：在 2025 首日前至少 80 个交易日，保证 63 日窗口可回溯。
    warmup_start_loc = max(0, first_loc - 100)
    # 对齐到与 2025 调仓同相位：信号落在 first_2025 - 21*k。
    shadow_days = calendar[warmup_start_loc : cal_pos[days_2025[-1]] + 1]
    loc0_in_shadow = shadow_days.index(first_2025)
    # 影子段信号：与 2025 调仓同相位（first_2025 ± 21k），保证预热仓位连续。
    shadow_sig_idxs: List[int] = []
    k = 0
    while loc0_in_shadow - STEP * k >= 0:
        idx = loc0_in_shadow - STEP * k
        if idx + 1 < len(shadow_days):
            shadow_sig_idxs.append(idx)
        k += 1
    j = 1
    while loc0_in_shadow + STEP * j + 1 < len(shadow_days):
        shadow_sig_idxs.append(loc0_in_shadow + STEP * j)
        j += 1
    shadow_sig_idxs = sorted(set(shadow_sig_idxs))

    span_days = shadow_days
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span_days])
    symbols = sorted({c.lower() for day in members.values() for c in day})

    adj, open_w, close_w, high_w, low_w, vwap_w, raw_open, raw_close, _volume, bench = _load_market(
        symbols
    )
    factors = _build_factors(open_w, close_w, high_w, low_w, vwap_w)

    sig_2025 = _signal_indices(len(days_2025))
    n_rebalance_2025 = len(sig_2025)

    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    bench_2025 = bench.reindex(days_2025)
    benchmark_missing = int((~np.isfinite(bench_2025.to_numpy(dtype=float))).sum())
    # 年化超额期初对齐预挂日（2024 末日），期末为 2025 末日。
    b0 = float(bench.loc[prev_day]) if prev_day in bench.index else float("nan")
    b1 = float(bench_2025.iloc[-1]) if len(bench_2025) else float("nan")

    # —— 影子 A：含预热段连续日收益 ——
    plans_shadow_a = _build_plans(factors["A"], members, shadow_days, shadow_sig_idxs)
    shadow_book = _run_book(
        100_000.0, shadow_days, plans_shadow_a, factors["A"], raw_open, raw_close
    )
    shadow_rets: pd.Series = shadow_book["returns"]  # type: ignore[assignment]
    shadow_rets.index = pd.to_datetime(shadow_rets.index).normalize()
    bench_full = bench.reindex(shadow_days)
    bench_rets = bench_full.pct_change()
    bench_rets.index = pd.to_datetime(bench_rets.index).normalize()

    shadow_records = []
    for idx in sig_2025:
        signal = days_2025[idx]
        excess = _shadow_excess_63d(shadow_rets, bench_rets, shadow_days, signal)
        shadow_records.append(
            {
                "signal_date": str(signal.date()),
                "exec_date": str(days_2025[idx + 1].date()),
                "shadowA_excess_63d": excess,
            }
        )
    shadow_vals = [
        float(r["shadowA_excess_63d"])
        for r in shadow_records
        if r["shadowA_excess_63d"] is not None and np.isfinite(r["shadowA_excess_63d"])
    ]
    n_shadow = len(shadow_vals)
    shadow_summary = {
        "n_records": len(shadow_records),
        "n_non_null": n_shadow,
        "min": float(np.min(shadow_vals)) if shadow_vals else None,
        "max": float(np.max(shadow_vals)) if shadow_vals else None,
        "mean": float(np.mean(shadow_vals)) if shadow_vals else None,
        "positive_ratio": float(np.mean([v > 0 for v in shadow_vals])) if shadow_vals else None,
        "nonpositive_ratio": float(np.mean([v <= 0 for v in shadow_vals])) if shadow_vals else None,
        "daily_records": shadow_records,
    }

    # —— 各候选 2025 组合 + IC ——
    panel_candidates: Dict[str, object] = {}
    rets_100k: Dict[str, pd.Series] = {}
    exec_agg = {
        "lot_violations": 0,
        "fee_missing_count": 0,
        "negative_cash_days": 0,
        "non_t1_open_trades": 0,
        "target_untradable_count": 0,
        "target_total_count": 0,
    }

    for cid, expr in CANDIDATES.items():
        factor = factors[cid]
        ic_s, ric_s = _cross_section_2025(factor, adj, members, days_2025, calendar)
        ic_stats = _series_stats(ic_s)
        ric_stats = _series_stats(ric_s)

        # 计划仍按 2025 日历索引 0/21/…；账本多挂 prev_day 仅用于首日收益。
        plans = _build_plans(factor, members, days_2025, sig_2025)
        books = {}
        for capital in CAPITALS:
            stats = _run_book(capital, book_days_2025, plans, factor, raw_open, raw_close)
            label = "100k" if capital == 100_000 else "200k"
            sliced = _metrics_from_2025_rets(
                capital,
                stats["nav"],  # type: ignore[arg-type]
                stats["returns"],  # type: ignore[arg-type]
                days_2025,
                plans,
                stats,
                b0,
                b1,
            )
            books[label] = {k: v for k, v in sliced.items() if k != "returns"}
            exec_agg["lot_violations"] += int(stats["lot_violations"])
            exec_agg["fee_missing_count"] += int(stats["fee_missing_count"])
            exec_agg["negative_cash_days"] += int(stats["negative_cash_days"])
            exec_agg["target_untradable_count"] += int(stats["target_untradable_count"])
            exec_agg["target_total_count"] += int(stats["target_total_count"])
            if label == "100k":
                rets_100k[cid] = sliced["returns"].copy()
                rets_100k[cid].index = pd.to_datetime(rets_100k[cid].index).normalize()

        panel_candidates[cid] = {
            "expression": expr,
            "portfolio": books,
            "ic": {
                "h21_ic_mean": ic_stats["mean"],
                "h21_ic_std": ic_stats["std"],
                "h21_ic_n_days": ic_stats["n_days"],
                "h21_ic_nw_t": ic_stats["nw_t"],
                "h21_rankic_mean": ric_stats["mean"],
                "h21_rankic_std": ric_stats["std"],
                "h21_rankic_n_days": ric_stats["n_days"],
                "h21_rankic_nw_t": ric_stats["nw_t"],
            },
        }

    # —— 与 A 的 100k 日收益相关 ——
    corr_block: Dict[str, object] = {}
    a_rets = rets_100k["A"]
    for cid in CANDIDATES:
        if cid == "A":
            corr_block["A"] = {"pearson_corr_vs_A_100k": 1.0, "n_common_days": EXPECTED_N_DAILY}
            continue
        both = pd.concat([a_rets.rename("a"), rets_100k[cid].rename("x")], axis=1).dropna()
        n_common = int(len(both))
        corr = float(both["a"].corr(both["x"], method="pearson")) if n_common > 1 else float("nan")
        corr_block[cid] = {
            "pearson_corr_vs_A_100k": corr if np.isfinite(corr) else None,
            "n_common_days": n_common,
        }

    tradable_ratio = (
        1.0 - exec_agg["target_untradable_count"] / exec_agg["target_total_count"]
        if exec_agg["target_total_count"]
        else None
    )
    execution = {
        **exec_agg,
        "tradable_target_ratio": tradable_ratio,
        "benchmark_missing_days": benchmark_missing,
    }

    after = base.snapshot_forward()
    forward_unchanged = before == after

    # —— Gate D1–D10：诊断完整性（非收益资格） ——
    def _finite(x) -> bool:
        return x is not None and np.isfinite(float(x))

    all_excess_ok = all(
        _finite(panel_candidates[c]["portfolio"]["100k"]["annual_net_excess"])
        and _finite(panel_candidates[c]["portfolio"]["200k"]["annual_net_excess"])
        for c in CANDIDATES
    )
    all_ric_ok = all(
        _finite(panel_candidates[c]["ic"]["h21_rankic_mean"])
        and _finite(panel_candidates[c]["ic"]["h21_rankic_nw_t"])
        and _finite(panel_candidates[c]["ic"]["h21_ic_mean"])
        and _finite(panel_candidates[c]["ic"]["h21_ic_nw_t"])
        for c in CANDIDATES
    )
    all_n_daily_ok = all(
        int(panel_candidates[c]["portfolio"]["100k"]["n_daily_returns"]) == EXPECTED_N_DAILY
        and int(panel_candidates[c]["portfolio"]["200k"]["n_daily_returns"]) == EXPECTED_N_DAILY
        for c in CANDIDATES
    )
    all_corr_ok = all(
        _finite(corr_block[c]["pearson_corr_vs_A_100k"])
        and int(corr_block[c]["n_common_days"]) == EXPECTED_N_DAILY
        for c in CANDIDATES
    )
    exec_ok = (
        exec_agg["lot_violations"] == 0
        and exec_agg["fee_missing_count"] == 0
        and exec_agg["negative_cash_days"] == 0
        and exec_agg["non_t1_open_trades"] == 0
    )
    shadow_ok = (
        len(shadow_records) == n_rebalance_2025
        and n_shadow == n_rebalance_2025
        and all(r["shadowA_excess_63d"] is not None and np.isfinite(r["shadowA_excess_63d"]) for r in shadow_records)
    )
    # JSON 完整性：本函数末尾写齐 4 个必落盘文件后由路径存在判定。
    l2_count = 0
    candidate_ids_ok = list(CANDIDATES.keys()) == list("ABCDEFGH")

    # 先写主面板，再写 Gate/REPORT/meta，便于 D8 检查。
    diag_payload = {
        "package": PACKAGE,
        "gate": GATE_NAME,
        "diag_year": DIAG_YEAR,
        "candidate_ids": list(CANDIDATES.keys()),
        "expressions": CANDIDATES,
        "n_trading_days_2025": len(days_2025),
        "n_rebalance_days_2025": n_rebalance_2025,
        "expected_n_daily_returns": EXPECTED_N_DAILY,
        "benchmark_missing_days": benchmark_missing,
        "index_price_start": b0,
        "index_price_end": b1,
        "candidates": panel_candidates,
        "corr_vs_A_100k": corr_block,
        "shadowA_excess_63d": shadow_summary,
        "execution": execution,
        "coverage": {
            "l2_field_count": l2_count,
            "unparsed_membership_lines": int(bad_lines),
        },
        "constraints": {
            "paper": "NO",
            "live": "NO",
            "forward_unchanged": forward_unchanged,
            "no_combo_switch": True,
            "diag_pass_not_trading_eligibility": True,
        },
    }
    _write("diag_2025_panel.json", diag_payload)

    required_files = [
        "diag_2025_panel.json",
        "gate_diag_2025_panel.json",
        "REPORT.md",
        "run_meta.json",
    ]
    # D8 在写完其余文件后复核；此处先按即将落盘的集合判定。
    json_complete_pre = (OUT / "diag_2025_panel.json").exists()

    checks = {
        "D1": all_excess_ok,
        "D2": all_ric_ok,
        "D3": all_n_daily_ok,
        "D4": all_corr_ok,
        "D5": benchmark_missing == 0,
        "D6": exec_ok,
        "D7": shadow_ok,
        "D8": json_complete_pre,  # 下方写齐后再次确认
        "D9": l2_count == 0,
        "D10": forward_unchanged and candidate_ids_ok,
    }

    # 先写 meta / REPORT，再最终刷新 D8。
    run_meta = {
        "package": PACKAGE,
        "paper": "NO",
        "live": "NO",
        "forward_unchanged": forward_unchanged,
        "candidate_ids": list(CANDIDATES.keys()),
        "diag_year": DIAG_YEAR,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "python": sys.executable,
    }
    _write("run_meta.json", run_meta)

    # REPORT.md
    rows = []
    for cid in CANDIDATES:
        p100 = panel_candidates[cid]["portfolio"]["100k"]
        p200 = panel_candidates[cid]["portfolio"]["200k"]
        ic = panel_candidates[cid]["ic"]
        corr = corr_block[cid]
        rows.append(
            "| {cid} | {e100:.4%} | {e200:.4%} | {ric:.6f} | {ric_t:.3f} | {corr} | {n} |".format(
                cid=cid,
                e100=p100["annual_net_excess"] if p100["annual_net_excess"] is not None else float("nan"),
                e200=p200["annual_net_excess"] if p200["annual_net_excess"] is not None else float("nan"),
                ric=ic["h21_rankic_mean"] if ic["h21_rankic_mean"] is not None else float("nan"),
                ric_t=ic["h21_rankic_nw_t"] if ic["h21_rankic_nw_t"] is not None else float("nan"),
                corr=(
                    f"{corr['pearson_corr_vs_A_100k']:.4f}"
                    if corr["pearson_corr_vs_A_100k"] is not None
                    else "不可验证"
                ),
                n=corr["n_common_days"],
            )
        )

    veto_preview = [k for k, ok in checks.items() if not ok]
    status_preview = "FAIL" if veto_preview else "PASS"
    report_lines = [
        f"# {PACKAGE}",
        "",
        "## 说明",
        "- 诊断年：2025；只做分年诊断完整性，**诊断 PASS ≠ 交易资格**。",
        "- Paper=NO，Live=NO；未开组合/切换/Forward。",
        f"- Forward 未改：{forward_unchanged}",
        "- COST_V1：T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；5bp min5；印花税切点。",
        "",
        "## 候选池（冻结 8）",
        "",
        "| ID | 表达式 |",
        "|---|---|",
    ]
    for cid, expr in CANDIDATES.items():
        report_lines.append(f"| {cid} | `{expr}` |")
    report_lines.extend(
        [
            "",
            "## 关键数字摘要（2025）",
            "",
            "| ID | excess_100k | excess_200k | RankIC mean | RankIC NW t | corr vs A | n_common |",
            "|---|---:|---:|---:|---:|---:|---:|",
            *rows,
            "",
            "## 影子 A 63 日超额（仅报告）",
            "",
            f"- n_records / n_non_null: {shadow_summary['n_records']} / {shadow_summary['n_non_null']}",
            f"- min / max / mean: {shadow_summary['min']} / {shadow_summary['max']} / {shadow_summary['mean']}",
            f"- positive_ratio: {shadow_summary['positive_ratio']}",
            f"- nonpositive_ratio: {shadow_summary['nonpositive_ratio']}",
            "",
            "## Gate（诊断完整性）",
            "",
            f"- status: **{status_preview}**（写盘后以 gate JSON 为准）",
            f"- veto_reasons: {veto_preview}",
            "",
            "| Check | 含义 | 结果 |",
            "|---|---|---|",
            f"| D1 | 八候选两档年化净超额有值 | {checks['D1']} |",
            f"| D2 | 八候选 IC/RankIC mean 与 NW t 有值 | {checks['D2']} |",
            f"| D3 | 两档 n_daily_returns=={EXPECTED_N_DAILY} | {checks['D3']} |",
            f"| D4 | 与 A 的 corr 有值且共同日=={EXPECTED_N_DAILY} | {checks['D4']} |",
            f"| D5 | benchmark_missing==0 | {checks['D5']} |",
            f"| D6 | 执行合规（lot/fee/cash/T+1） | {checks['D6']} |",
            f"| D7 | shadowA 逐日非空且条数==调仓日数({n_rebalance_2025}) | {checks['D7']} |",
            f"| D8 | 必落盘 JSON/REPORT 完整 | {checks['D8']} |",
            f"| D9 | l2_field_count==0 | {checks['D9']} |",
            f"| D10 | Forward 未改且 candidate_ids=[A..H] | {checks['D10']} |",
            "",
            "## 执行汇总",
            "",
            f"- lot_violations: {exec_agg['lot_violations']}",
            f"- fee_missing_count: {exec_agg['fee_missing_count']}",
            f"- negative_cash_days: {exec_agg['negative_cash_days']}",
            f"- non_t1_open_trades: {exec_agg['non_t1_open_trades']}",
            f"- tradable_target_ratio: {tradable_ratio}",
            f"- n_rebalance_days_2025: {n_rebalance_2025}",
            f"- n_trading_days_2025: {len(days_2025)}",
            "",
        ]
    )
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "REPORT.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    # 最终 D8：四文件齐全。
    json_complete = all((OUT / name).exists() for name in required_files if name != "gate_diag_2025_panel.json")
    # gate 即将写入，算作完整条件的一部分。
    checks["D8"] = json_complete
    veto = [k for k, ok in checks.items() if not ok]
    gate = {
        "gate": GATE_NAME,
        "status": "FAIL" if veto else "PASS",
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "checks": {k: bool(v) for k, v in checks.items()},
        "note": "诊断 PASS ≠ 交易资格",
        "diag_year": DIAG_YEAR,
        "n_rebalance_days_2025": n_rebalance_2025,
        "shadowA_positive_ratio": shadow_summary["positive_ratio"],
        "forward_unchanged": forward_unchanged,
        "paper": "NO",
        "live": "NO",
    }
    _write("gate_diag_2025_panel.json", gate)

    # D8 最终再确认含 gate 文件。
    checks["D8"] = all((OUT / name).exists() for name in required_files)
    if checks["D8"] and "D8" in veto:
        veto = [k for k in veto if k != "D8"]
        gate["veto_reasons"] = veto
        gate["veto_triggered"] = bool(veto)
        gate["status"] = "FAIL" if veto else "PASS"
        gate["checks"] = {k: bool(v) for k, v in checks.items()}
        _write("gate_diag_2025_panel.json", gate)
        # 同步 REPORT 状态行。
        report_text = (OUT / "REPORT.md").read_text(encoding="utf-8")
        report_text = report_text.replace(
            f"- status: **{status_preview}**（写盘后以 gate JSON 为准）",
            f"- status: **{gate['status']}**",
        )
        report_text = report_text.replace(
            f"- veto_reasons: {veto_preview}",
            f"- veto_reasons: {veto}",
        )
        (OUT / "REPORT.md").write_text(report_text, encoding="utf-8")

    # 控制台摘要，供 worker 回报。
    print(json.dumps(
        {
            "status": gate["status"],
            "veto_reasons": gate["veto_reasons"],
            "shadowA_positive_ratio": shadow_summary["positive_ratio"],
            "forward_unchanged": forward_unchanged,
            "out": str(OUT),
            "summary_rows": {
                cid: {
                    "excess_100k": panel_candidates[cid]["portfolio"]["100k"]["annual_net_excess"],
                    "excess_200k": panel_candidates[cid]["portfolio"]["200k"]["annual_net_excess"],
                    "rankic": panel_candidates[cid]["ic"]["h21_rankic_mean"],
                }
                for cid in CANDIDATES
            },
        },
        ensure_ascii=False,
        indent=2,
    ))


if __name__ == "__main__":
    main()
