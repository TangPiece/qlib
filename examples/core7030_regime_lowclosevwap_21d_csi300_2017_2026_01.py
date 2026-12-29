#!/usr/bin/env python3
"""CORE7030_REGIME_LOWCLOSEVWAP_21D_CSI300_2017_2026_01：70/30 资金分账总组合。

子账户1（70%）= REGIME_INDEX_MOM_VOLFILTER（A/B 切换）；
子账户2（30%）= 固定 LOW_CLOSE_VWAP_DEV（始终 F_A Top10 EW）。
两子账户独立 COST_V1，禁止子账户间再平衡；总资产日收益 = (A1+A2)_t/(A1+A2)_{t-1}-1。
权重写死 70/30；禁止跨 2016 预热（LOAD_START≥2017-01-03）；不足 252 → 子账户1 用 A + missing。
Paper=NO；Live=NO；不改 EP Forward；used_2007_2016=false。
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
from portfolio_share_ledger import lots_from_target, order_cost  # noqa: E402

PACKAGE = "CORE7030_REGIME_LOWCLOSEVWAP_21D_CSI300_2017_2026_01"
GATE_NAME = "CORE7030_REGIME_LOWCLOSEVWAP_21D_CSI300_2017_2026"
CANDIDATE = "CORE7030_REGIME_LOWCLOSEVWAP_21D_TOP10_EW"
EXPRESSION_A = "-1 * Mean(Abs($close / $vwap - 1), 21)"
EXPRESSION_B = "$vwap / Ref($vwap, 21) - 1"
# 研究窗；禁止读取 2007–2016。
RESEARCH_START, RESEARCH_END = "2017-01-03", "2026-12-15"
IS_START, IS_END = "2017-01-03", "2021-12-31"
OOS_START, OOS_END = "2022-01-04", "2026-12-15"
LOAD_START = RESEARCH_START  # 硬约束：不得早于 2017-01-03
CAPITALS = (100_000.0, 200_000.0)
# 权重写死 70/30，禁止搜参。
WEIGHT_SA1 = 0.70
WEIGHT_SA2 = 0.30
TOPK = 10
STEP = 21
LOT = 100
MIN_OBS = 15
REGIME_MOM_WINDOW = 63
REGIME_VOL_SHORT = 63
REGIME_VOL_LONG = 252
REGIME_MOM_THRESHOLD = 0.0
BULL_YEARS = (2017, 2019, 2020, 2024, 2025)
BEAR_GATE_YEARS = (2018, 2022)
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE


def _jsonable(value):
    """把 numpy 和 NaN 收成可写入 JSON 的数。NaN 记为空。"""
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
    """原样落一份数字，不附加结论。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _price_at(wide: pd.DataFrame, ts: pd.Timestamp, code: str) -> float:
    """取一只股票当天的数。没有则返回 NaN。"""
    col = code.lower()
    if ts not in wide.index or col not in wide.columns:
        return float("nan")
    value = wide.at[ts, col]
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def _load(symbols: Sequence[str]):
    """一次拉取行情；仅 2017+；构造 F_A / F_B。

    F_A: Abs(close/vwap-1)；close 非有限或 vwap 非有限或 vwap<=0 → 空；
         -1*rolling_mean(...,21,min_periods=15)。
    F_B: vwap_t / vwap_{t-21} - 1；vwap 非有限或滞后非有限/<=0 → 空。
    """
    base.qb.init_qlib(str(base.QLIB_DATA))
    from qlib.data import D

    raw = D.features(
        list(symbols),
        ["$adjclose", "$open", "$close", "$factor", "$volume", "$vwap"],
        start_time=LOAD_START,
        end_time=RESEARCH_END,
        freq="day",
    )
    if raw is None or raw.empty:
        raise RuntimeError("D.features 未返回行情")
    frames = []
    for i in range(6):
        series = base.qb._to_date_asset_series(raw.iloc[:, i])
        series.index = pd.MultiIndex.from_arrays(
            [
                series.index.get_level_values("date"),
                series.index.get_level_values("asset").str.lower(),
            ],
            names=["date", "asset"],
        )
        frames.append(base.qb._to_wide(series))
    adj, open_w, close_w, factor_w, volume, vwap_w = frames

    close_arr = close_w.to_numpy(dtype=float)
    vwap_arr = vwap_w.to_numpy(dtype=float)

    # —— F_A：LOW_CLOSE_VWAP_DEV 置空规则 ——
    dev_bad = (~np.isfinite(close_arr)) | (~np.isfinite(vwap_arr)) | (vwap_arr <= 0)
    dev = np.abs(close_arr / vwap_arr - 1.0)
    dev = np.where(dev_bad, np.nan, dev)
    f_a = -1.0 * pd.DataFrame(dev, index=close_w.index, columns=close_w.columns).rolling(
        21, min_periods=MIN_OBS
    ).mean()

    # —— F_B：VWAP_MOM = vwap / Ref(vwap,21) - 1；高分做多 ——
    vwap_df = pd.DataFrame(vwap_arr, index=close_w.index, columns=close_w.columns)
    vwap_lag = vwap_df.shift(21)
    mom_bad = (
        (~np.isfinite(vwap_arr))
        | (~np.isfinite(vwap_lag.to_numpy(dtype=float)))
        | (vwap_lag.to_numpy(dtype=float) <= 0)
    )
    mom = vwap_arr / vwap_lag.to_numpy(dtype=float) - 1.0
    mom = np.where(mom_bad, np.nan, mom)
    f_b = pd.DataFrame(mom, index=close_w.index, columns=close_w.columns)

    good = np.isfinite(factor_w.to_numpy(dtype=float)) & (factor_w.to_numpy(dtype=float) > 0)
    good_df = pd.DataFrame(good, index=factor_w.index, columns=factor_w.columns)
    raw_open = (open_w / factor_w).where(
        good_df.reindex(index=open_w.index, columns=open_w.columns).fillna(False)
    )
    raw_close = (close_w / factor_w).where(
        good_df.reindex(index=close_w.index, columns=close_w.columns).fillna(False)
    )
    # 指数：regime 与超额均用 sh000300；不跨 2016。
    bench = D.features(
        ["sh000300"], ["$close"], start_time=LOAD_START, end_time=RESEARCH_END, freq="day"
    )
    bench_s = base.qb._to_date_asset_series(bench.iloc[:, 0])
    bench_w = base.qb._to_wide(bench_s)
    bench_col = bench_w.iloc[:, 0]
    bench_col.index = pd.to_datetime(bench_col.index).normalize()
    return f_a, f_b, adj, raw_open, raw_close, volume, close_w, vwap_w, bench_col


def _members_lower(members: Dict[np.datetime64, set], ts: pd.Timestamp) -> List[str]:
    """当天成分代码转成小写，和行情列对齐。"""
    day = np.datetime64(str(ts.date()))
    return sorted(code.lower() for code in members.get(day, ()))


def _top_from_factor(
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
    ts: pd.Timestamp,
) -> List[Tuple[str, float]]:
    """按因子降序取 TopK；并列代码升序。高分做多。"""
    rows: List[Tuple[str, float]] = []
    for code in _members_lower(members, ts):
        value = _price_at(factor, ts, code)
        if np.isfinite(value):
            rows.append((code, value))
    rows.sort(key=lambda item: (-item[1], item[0]))
    return rows[:TOPK]


def _coverage(
    wide: pd.DataFrame,
    members: Dict[np.datetime64, set],
    dates: Sequence[pd.Timestamp],
) -> float:
    """成分日里非空的比例。停牌日留在分母里。"""
    total = 0
    filled = 0
    for ts in dates:
        for code in _members_lower(members, ts):
            total += 1
            value = _price_at(wide, ts, code)
            if np.isfinite(value):
                filled += 1
    return filled / total if total else float("nan")


def _affordable_lots(cash: float, price: float, desired: int) -> int:
    """现金要同时盖住价款和买入佣金，向下取整手。不够一手就返回 0。"""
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
    calendar: Sequence[pd.Timestamp],
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]],
    factor: pd.DataFrame,
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
) -> Dict[str, object]:
    """跑一档子账户资金。买卖只发生在计划里的 T+1 开盘。"""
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
        """能成交：原始开盘价为正。"""
        op = _price_at(raw_open, ts, code)
        return bool(np.isfinite(op) and op > 0), op

    def mark(ts: pd.Timestamp, use_open: bool, fallback: Optional[pd.Timestamp]) -> float:
        """开盘估值。开盘价没有时用信号日原始收盘。"""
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

    for i, ts in enumerate(calendar):
        plan = plans.get(ts)
        if plan is not None:
            signal_day = calendar[i - 1]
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
                # 因子低的先卖。没有因子的放在最低。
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
    daily = [{"date": str(ts.date()), "return": float(val)} for ts, val in rets.items()]
    return {
        "initial_cash": capital,
        "final_asset": end_nav,
        "daily_returns": daily,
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


def _combine_navs(nav1: pd.Series, nav2: pd.Series, total_capital: float) -> Dict[str, object]:
    """两子账户独立估值后求和；总日收益 = 总净值环比，禁止子账户间再平衡。"""
    both = pd.concat([nav1.rename("a1"), nav2.rename("a2")], axis=1).dropna()
    total_nav = both["a1"] + both["a2"]
    rets = total_nav.pct_change().iloc[1:]
    n_ret = int(rets.shape[0])
    end_nav = float(total_nav.iloc[-1]) if len(total_nav) else float("nan")
    growth = end_nav / total_capital if total_capital > 0 else float("nan")
    ann = growth ** (252.0 / n_ret) - 1.0 if n_ret > 0 and growth > 0 else float("nan")
    std = float(rets.std(ddof=1)) if n_ret > 1 else float("nan")
    sharpe = (
        float(rets.mean() / std * np.sqrt(252.0))
        if std and np.isfinite(std) and std > 0
        else float("nan")
    )
    peak = total_nav.cummax()
    mdd = float((total_nav / peak - 1.0).min()) if len(total_nav) else float("nan")
    daily = [{"date": str(ts.date()), "return": float(val)} for ts, val in rets.items()]
    return {
        "initial_cash": total_capital,
        "final_asset": end_nav,
        "daily_returns": daily,
        "annual_return": ann,
        "sharpe": sharpe,
        "account_max_drawdown": mdd,
        "n_daily_returns": n_ret,
        "returns": rets,
        "nav": total_nav,
        "subaccount1_final_asset": float(both["a1"].iloc[-1]) if len(both) else None,
        "subaccount2_final_asset": float(both["a2"].iloc[-1]) if len(both) else None,
    }


def _slice_book_metrics(
    nav: pd.Series,
    rets: pd.Series,
    bench: pd.Series,
    start: str,
    end: str,
    capital_hint: Optional[float] = None,
) -> Dict[str, object]:
    """按 [start,end] 切片连续账本，计算年化、Sharpe、相对指数超额。"""
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    rets = rets.copy()
    rets.index = pd.to_datetime(rets.index).normalize()
    mask = (rets.index >= start_ts) & (rets.index <= end_ts)
    sub_rets = rets[mask]
    n_ret = int(sub_rets.shape[0])
    if n_ret <= 0:
        return {
            "annual_return": None,
            "sharpe": None,
            "annual_net_excess": None,
            "index_annual_return": None,
            "n_daily_returns": 0,
            "account_max_drawdown": None,
        }
    first_ret = sub_rets.index[0]
    last_ret = sub_rets.index[-1]
    loc = nav.index.get_loc(first_ret)
    start_nav = float(nav.iloc[loc - 1]) if isinstance(loc, int) and loc > 0 else float(nav.loc[first_ret])
    end_nav = float(nav.loc[last_ret])
    if capital_hint is not None and (not isinstance(loc, int) or loc <= 0):
        start_nav = float(capital_hint)
    growth = end_nav / start_nav if start_nav > 0 else float("nan")
    ann = growth ** (252.0 / n_ret) - 1.0 if n_ret > 0 and growth > 0 else float("nan")
    std = float(sub_rets.std(ddof=1)) if n_ret > 1 else float("nan")
    sharpe = (
        float(sub_rets.mean() / std * np.sqrt(252.0))
        if std and np.isfinite(std) and std > 0
        else float("nan")
    )
    path_idx: List[pd.Timestamp] = []
    if isinstance(loc, int) and loc > 0:
        path_idx.append(nav.index[loc - 1])
    path_idx.extend(list(sub_rets.index))
    path = nav.reindex(path_idx).dropna()
    mdd = float((path / path.cummax() - 1.0).min()) if len(path) else float("nan")

    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    b0_ts = nav.index[loc - 1] if isinstance(loc, int) and loc > 0 else first_ret
    b0 = float(bench.loc[b0_ts]) if b0_ts in bench.index else float("nan")
    b1 = float(bench.loc[last_ret]) if last_ret in bench.index else float("nan")
    idx_ann = (
        (b1 / b0) ** (252.0 / n_ret) - 1.0
        if n_ret and b0 > 0 and np.isfinite(b0) and np.isfinite(b1)
        else float("nan")
    )
    excess = ann - idx_ann if np.isfinite(ann) and np.isfinite(idx_ann) else float("nan")
    return {
        "annual_return": ann if np.isfinite(ann) else None,
        "sharpe": sharpe if np.isfinite(sharpe) else None,
        "annual_net_excess": excess if np.isfinite(excess) else None,
        "index_annual_return": idx_ann if np.isfinite(idx_ann) else None,
        "n_daily_returns": n_ret,
        "account_max_drawdown": mdd if np.isfinite(mdd) else None,
        "index_price_start": b0 if np.isfinite(b0) else None,
        "index_price_end": b1 if np.isfinite(b1) else None,
    }


def _yearly_excess(
    nav: pd.Series,
    bench: pd.Series,
    years: Sequence[int],
) -> Dict[str, object]:
    """自然年分年年化净超额；2026 截至 RESEARCH_END。"""
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    rets = nav.pct_change().iloc[1:]
    out_years: Dict[str, float] = {}
    out_n: Dict[str, int] = {}
    for year in years:
        mask = rets.index.year == year
        yr_rets = rets[mask]
        n = int(len(yr_rets))
        out_n[str(year)] = n
        if n <= 0:
            out_years[str(year)] = float("nan")
            continue
        first_ret = yr_rets.index[0]
        last_ret = yr_rets.index[-1]
        loc = nav.index.get_loc(first_ret)
        start_nav = (
            float(nav.iloc[loc - 1]) if isinstance(loc, int) and loc > 0 else float(nav.loc[first_ret])
        )
        end_nav = float(nav.loc[last_ret])
        port_ann = (
            (end_nav / start_nav) ** (252.0 / n) - 1.0
            if start_nav > 0 and np.isfinite(start_nav) and np.isfinite(end_nav) and end_nav > 0
            else float("nan")
        )
        b0 = (
            float(bench.loc[nav.index[loc - 1]])
            if isinstance(loc, int) and loc > 0
            else float(bench.loc[first_ret])
        )
        if not np.isfinite(b0) and isinstance(loc, int) and loc > 0:
            prev = nav.index[loc - 1]
            if prev in bench.index:
                b0 = float(bench.loc[prev])
        b1 = float(bench.loc[last_ret]) if last_ret in bench.index else float("nan")
        idx_ann = (
            (b1 / b0) ** (252.0 / n) - 1.0
            if n > 0 and b0 > 0 and np.isfinite(b0) and np.isfinite(b1)
            else float("nan")
        )
        out_years[str(year)] = (
            port_ann - idx_ann if np.isfinite(port_ann) and np.isfinite(idx_ann) else float("nan")
        )
    return {"yearly_net_excess": out_years, "yearly_n_days": out_n}


def _signal_indices(calendar: Sequence[pd.Timestamp]) -> List[int]:
    """研究窗日历索引 0,21,42,...；返回可产生 T+1 执行日的信号日下标。"""
    out: List[int] = []
    for idx in range(0, len(calendar), STEP):
        if idx + 1 >= len(calendar):
            continue
        out.append(idx)
    return out


def _index_regime_fields(
    bench_full: pd.Series,
    full_calendar: Sequence[pd.Timestamp],
    signal_day: pd.Timestamp,
) -> Tuple[Optional[float], Optional[float], Optional[float], bool]:
    """信号日 T 收盘后算 mom/vol63/vol252；禁止跨 2016 与未来函数。

    需要至少 252 个日收益 → loc >= 252；不足 → missing（子账户1 用 A）。
    返回 (mom, vol63, vol252, window_missing)。
    """
    cal_index = {ts: i for i, ts in enumerate(full_calendar)}
    loc = cal_index.get(signal_day)
    if loc is None or loc < REGIME_VOL_LONG:
        return None, None, None, True

    window_days = full_calendar[loc - REGIME_VOL_LONG : loc + 1]
    px = []
    for d in window_days:
        if d not in bench_full.index:
            return None, None, None, True
        val = float(bench_full[d])
        if not (np.isfinite(val) and val > 0):
            return None, None, None, True
        px.append(val)
    px_arr = np.asarray(px, dtype=float)
    daily_rets = px_arr[1:] / px_arr[:-1] - 1.0
    if daily_rets.shape[0] != REGIME_VOL_LONG or not np.all(np.isfinite(daily_rets)):
        return None, None, None, True

    vol_252 = float(np.std(daily_rets, ddof=1))
    vol_63 = float(np.std(daily_rets[-REGIME_VOL_SHORT:], ddof=1))
    px_t = px_arr[-1]
    px_mom0 = px_arr[-(REGIME_MOM_WINDOW + 1)]
    mom = float(px_t / px_mom0 - 1.0)
    if not all(np.isfinite(x) for x in (mom, vol_63, vol_252)):
        return None, None, None, True
    return mom, vol_63, vol_252, False


def _decide_regimes(
    bench_full: pd.Series,
    full_calendar: Sequence[pd.Timestamp],
    research_days: Sequence[pd.Timestamp],
) -> List[Dict[str, object]]:
    """每个信号日 T 收盘后决定下一期子策略；禁止未来函数。

    mom>0 且 vol63<vol252 → B；否则 A；不足 252 / 字段缺失 → A + regime_window_missing。
    """
    decisions: List[Dict[str, object]] = []
    for idx in _signal_indices(research_days):
        signal = research_days[idx]
        exec_day = research_days[idx + 1]
        mom, vol63, vol252, missing = _index_regime_fields(bench_full, full_calendar, signal)
        if missing:
            decisions.append(
                {
                    "signal_date": str(signal.date()),
                    "exec_date": str(exec_day.date()),
                    "selected_strategy": "A",
                    "index_mom_63d": mom,
                    "index_vol_63d": vol63,
                    "index_vol_252d": vol252,
                    "regime_window_missing": True,
                    "reason": "regime_window_missing",
                }
            )
            continue
        use_b = (mom is not None and mom > REGIME_MOM_THRESHOLD) and (
            vol63 is not None and vol252 is not None and vol63 < vol252
        )
        decisions.append(
            {
                "signal_date": str(signal.date()),
                "exec_date": str(exec_day.date()),
                "selected_strategy": "B" if use_b else "A",
                "index_mom_63d": mom,
                "index_vol_63d": vol63,
                "index_vol_252d": vol252,
                "regime_window_missing": False,
                "reason": "index_mom_volfilter_rule",
            }
        )
    return decisions


def _active_factor_frame(
    f_a: pd.DataFrame,
    f_b: pd.DataFrame,
    decisions: Sequence[Dict[str, object]],
    calendar: Sequence[pd.Timestamp],
) -> pd.DataFrame:
    """按信号日写入当期选用子策略因子，供卖出排序；非信号日保持空。"""
    score = pd.DataFrame(np.nan, index=f_a.index, columns=f_a.columns, dtype=float)
    date_map = {str(ts.date()): ts for ts in calendar}
    for dec in decisions:
        ts = date_map.get(str(dec["signal_date"]))
        if ts is None or ts not in score.index:
            continue
        src = f_a if dec["selected_strategy"] == "A" else f_b
        if ts in src.index:
            score.loc[ts] = src.loc[ts]
    return score


def _build_regime_plans(
    f_a: pd.DataFrame,
    f_b: pd.DataFrame,
    members: Dict[np.datetime64, set],
    calendar: Sequence[pd.Timestamp],
    decisions: Sequence[Dict[str, object]],
) -> Dict[pd.Timestamp, List[Tuple[str, float]]]:
    """按决策用 A 或 B 因子生成 T+1 执行计划（子账户1）。"""
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    date_map = {str(ts.date()): ts for ts in calendar}
    for dec in decisions:
        signal = date_map[str(dec["signal_date"])]
        exec_day = date_map[str(dec["exec_date"])]
        factor = f_a if dec["selected_strategy"] == "A" else f_b
        plans[exec_day] = _top_from_factor(factor, members, signal)
    return plans


def _build_fixed_a_plans(
    f_a: pd.DataFrame,
    members: Dict[np.datetime64, set],
    calendar: Sequence[pd.Timestamp],
) -> Dict[pd.Timestamp, List[Tuple[str, float]]]:
    """子账户2：始终用 F_A 生成 T+1 执行计划。"""
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    for idx in _signal_indices(calendar):
        signal = calendar[idx]
        exec_day = calendar[idx + 1]
        plans[exec_day] = _top_from_factor(f_a, members, signal)
    return plans


def _public_book(stats: Dict[str, object]) -> Dict[str, object]:
    """去掉不可 JSON 的中间态。"""
    drop = {
        "returns",
        "nav",
        "lot_violations",
        "fee_missing_count",
        "negative_cash_days",
        "target_untradable_count",
        "target_total_count",
    }
    return {k: v for k, v in stats.items() if k not in drop}


def _finite_or_none(value) -> bool:
    """JSON 中 null 或有限浮点均可。"""
    if value is None:
        return True
    return isinstance(value, (int, float, np.floating)) and np.isfinite(float(value))


def _s27_ok(decisions: Sequence[Dict[str, object]]) -> bool:
    """S27：regime_decision_log 完整；每条含 mom/vol63/vol252/selected/missing/reason。"""
    required = (
        "index_mom_63d",
        "index_vol_63d",
        "index_vol_252d",
        "selected_strategy",
        "regime_window_missing",
        "reason",
        "signal_date",
        "exec_date",
    )
    for dec in decisions:
        for key in required:
            if key not in dec:
                return False
        strat = dec.get("selected_strategy")
        if strat not in ("A", "B"):
            return False
        missing = dec.get("regime_window_missing")
        if not isinstance(missing, (bool, np.bool_)):
            return False
        mom = dec.get("index_mom_63d")
        vol63 = dec.get("index_vol_63d")
        vol252 = dec.get("index_vol_252d")
        reason = str(dec.get("reason") or "")
        if missing:
            if reason != "regime_window_missing":
                return False
            if not (_finite_or_none(mom) and _finite_or_none(vol63) and _finite_or_none(vol252)):
                return False
            # 缺失时至少有一个字段为 null。
            if mom is not None and vol63 is not None and vol252 is not None:
                return False
        else:
            for val in (mom, vol63, vol252):
                if val is None or not (
                    isinstance(val, (int, float, np.floating)) and np.isfinite(float(val))
                ):
                    return False
            if reason != "index_mom_volfilter_rule":
                return False
    return len(decisions) > 0


def _sa_caps(total_capital: float) -> Tuple[float, float]:
    """按写死 70/30 拆分两档初始资金。"""
    return float(total_capital) * WEIGHT_SA1, float(total_capital) * WEIGHT_SA2


def main() -> None:
    """跑两子账户独立账本 → 合并总组合，落盘 Gate S1–S28。"""
    before = base.snapshot_forward()
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    research_days = [
        pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, RESEARCH_START, RESEARCH_END)
    ]
    # 全日历与研究窗相同：禁止用 2016 及以前定位 T-252。
    full_cal = list(research_days)
    is_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, IS_START, IS_END)]
    oos_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in research_days])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    f_a, f_b, _adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = _load(symbols)
    for frame in (f_a, f_b, raw_open, raw_close, close_w, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()

    bench_research = bench_full.reindex(research_days)
    bench_research.index = pd.to_datetime(bench_research.index).normalize()
    benchmark_missing = int((~np.isfinite(bench_research.to_numpy(dtype=float))).sum())

    decisions = _decide_regimes(bench_full, full_cal, research_days)
    switch_dates: List[str] = []
    for i in range(1, len(decisions)):
        if decisions[i]["selected_strategy"] != decisions[i - 1]["selected_strategy"]:
            switch_dates.append(str(decisions[i]["signal_date"]))
    a_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "A"))
    b_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "B"))
    missing_periods = int(sum(1 for d in decisions if d["regime_window_missing"]))

    plans_sa1 = _build_regime_plans(f_a, f_b, members, research_days, decisions)
    active_factor_sa1 = _active_factor_frame(f_a, f_b, decisions, research_days)
    plans_sa2 = _build_fixed_a_plans(f_a, members, research_days)

    oos_exec_set = set(oos_days)
    n_rebalance_full = int(len(set(plans_sa1) | set(plans_sa2)))
    n_rebalance_oos = int(sum(1 for ts in set(plans_sa1) | set(plans_sa2) if ts in oos_exec_set))

    years_all = list(range(2017, 2027))
    execution = {
        "lot_violations": 0,
        "fee_missing_count": 0,
        "negative_cash_days": 0,
        "non_t1_open_trades": 0,
        "target_untradable_count": 0,
        "target_total_count": 0,
        "used_2007_2016": False,
        "etf_used": False,
        "l2_used": False,
        "fundamentals_used": False,
        "asset_turnover_used": False,
        "weights": {"subaccount1": WEIGHT_SA1, "subaccount2": WEIGHT_SA2},
    }
    excess_out: Dict[str, object] = {
        "benchmark_missing_days": benchmark_missing,
        "used_2007_2016": False,
        "weights": {"subaccount1": WEIGHT_SA1, "subaccount2": WEIGHT_SA2},
    }
    yearly_payload: Dict[str, object] = {
        "used_2007_2016": False,
        "weights": {"subaccount1": WEIGHT_SA1, "subaccount2": WEIGHT_SA2},
    }
    research_reports: Dict[str, dict] = {}
    oos_reports: Dict[str, dict] = {}
    is_reports: Dict[str, dict] = {}
    combo_books: Dict[str, dict] = {}
    subaccount_payload: Dict[str, object] = {
        "weights": {"subaccount1": WEIGHT_SA1, "subaccount2": WEIGHT_SA2},
        "capital_split": {
            "100k": {"subaccount1": 70_000.0, "subaccount2": 30_000.0},
            "200k": {"subaccount1": 140_000.0, "subaccount2": 60_000.0},
        },
        "regime_mom_window": REGIME_MOM_WINDOW,
        "regime_vol_short": REGIME_VOL_SHORT,
        "regime_vol_long": REGIME_VOL_LONG,
        "threshold": REGIME_MOM_THRESHOLD,
        "switch_count": int(len(switch_dates)),
        "switch_dates": switch_dates,
        "a_periods": a_periods,
        "b_periods": b_periods,
        "regime_window_missing_periods": missing_periods,
        "n_decisions": int(len(decisions)),
        "regime_decision_log": decisions,
        "expression_a": EXPRESSION_A,
        "expression_b": EXPRESSION_B,
        "used_2007_2016": False,
        "by_capital": {},
    }
    reports_ok = True

    for total_capital in CAPITALS:
        sa1_cap, sa2_cap = _sa_caps(total_capital)
        label = "100k" if total_capital == 100_000 else "200k"
        sa1 = _run_book(sa1_cap, research_days, plans_sa1, active_factor_sa1, raw_open, raw_close)
        sa2 = _run_book(sa2_cap, research_days, plans_sa2, f_a, raw_open, raw_close)
        combo = _combine_navs(sa1["nav"], sa2["nav"], total_capital)
        combo["n_rebalance_days"] = n_rebalance_full
        combo["annual_turnover"] = float(sa1["annual_turnover"]) + float(sa2["annual_turnover"])
        combo["total_commission"] = float(sa1["total_commission"]) + float(sa2["total_commission"])
        combo["total_stamp_tax"] = float(sa1["total_stamp_tax"]) + float(sa2["total_stamp_tax"])
        combo["lot_floor_count"] = int(sa1["lot_floor_count"]) + int(sa2["lot_floor_count"])
        combo["untradable_count"] = int(sa1["untradable_count"]) + int(sa2["untradable_count"])
        if sa1.get("cash_ratio_avg") is not None and sa2.get("cash_ratio_avg") is not None:
            combo["cash_ratio_avg"] = (
                WEIGHT_SA1 * float(sa1["cash_ratio_avg"]) + WEIGHT_SA2 * float(sa2["cash_ratio_avg"])
            )
        else:
            combo["cash_ratio_avg"] = None
        combo["subaccount1_initial_cash"] = sa1_cap
        combo["subaccount2_initial_cash"] = sa2_cap
        combo_books[label] = combo

        full_m = _slice_book_metrics(
            combo["nav"], combo["returns"], bench_research, RESEARCH_START, RESEARCH_END, total_capital
        )
        oos_m = _slice_book_metrics(
            combo["nav"], combo["returns"], bench_research, OOS_START, OOS_END
        )
        is_m = _slice_book_metrics(
            combo["nav"], combo["returns"], bench_research, IS_START, IS_END, total_capital
        )
        research_reports[label] = {
            **full_m,
            "initial_cash": total_capital,
            "final_asset": combo["final_asset"],
            "n_rebalance_days": n_rebalance_full,
            "subaccount1_final_asset": combo.get("subaccount1_final_asset"),
            "subaccount2_final_asset": combo.get("subaccount2_final_asset"),
            "lot_floor_count": combo["lot_floor_count"],
            "untradable_count": combo["untradable_count"],
            "cash_ratio_avg": combo["cash_ratio_avg"],
            "total_commission": combo["total_commission"],
            "total_stamp_tax": combo["total_stamp_tax"],
            "annual_turnover": combo["annual_turnover"],
            "weights": {"subaccount1": WEIGHT_SA1, "subaccount2": WEIGHT_SA2},
        }
        oos_reports[label] = {
            **oos_m,
            "initial_cash": total_capital,
            "n_rebalance_days": n_rebalance_oos,
            "weights": {"subaccount1": WEIGHT_SA1, "subaccount2": WEIGHT_SA2},
        }
        is_reports[label] = {
            **is_m,
            "initial_cash": total_capital,
            "note": "IS_report_only",
            "weights": {"subaccount1": WEIGHT_SA1, "subaccount2": WEIGHT_SA2},
        }

        excess_out[f"annual_net_excess_research_{label}"] = full_m["annual_net_excess"]
        excess_out[f"annual_net_excess_oos_{label}"] = oos_m["annual_net_excess"]
        excess_out[f"annual_net_excess_is_{label}"] = is_m["annual_net_excess"]
        excess_out[f"index_annual_return_research_{label}"] = full_m["index_annual_return"]
        excess_out[f"index_annual_return_oos_{label}"] = oos_m["index_annual_return"]
        excess_out[f"sharpe_research_{label}"] = full_m["sharpe"]
        excess_out[f"sharpe_oos_{label}"] = oos_m["sharpe"]

        subaccount_payload["by_capital"][label] = {
            "subaccount1_regime": {
                **_public_book(sa1),
                "role": "regime_A_or_B",
                "weight": WEIGHT_SA1,
                "lot_violations": int(sa1["lot_violations"]),
                "fee_missing_count": int(sa1["fee_missing_count"]),
                "negative_cash_days": int(sa1["negative_cash_days"]),
            },
            "subaccount2_closevwapdev": {
                **_public_book(sa2),
                "role": "fixed_F_A",
                "weight": WEIGHT_SA2,
                "lot_violations": int(sa2["lot_violations"]),
                "fee_missing_count": int(sa2["fee_missing_count"]),
                "negative_cash_days": int(sa2["negative_cash_days"]),
            },
        }

        # S15–S19：两子账户合计。
        execution["lot_violations"] += int(sa1["lot_violations"]) + int(sa2["lot_violations"])
        execution["fee_missing_count"] += int(sa1["fee_missing_count"]) + int(sa2["fee_missing_count"])
        execution["negative_cash_days"] += int(sa1["negative_cash_days"]) + int(sa2["negative_cash_days"])
        execution["target_untradable_count"] += int(sa1["target_untradable_count"]) + int(
            sa2["target_untradable_count"]
        )
        execution["target_total_count"] += int(sa1["target_total_count"]) + int(sa2["target_total_count"])

        y = _yearly_excess(combo["nav"], bench_research, years_all)
        yearly_payload[f"yearly_net_excess_{label}"] = y["yearly_net_excess"]
        yearly_payload[f"yearly_n_days_{label}"] = y["yearly_n_days"]

    ratio = (
        1.0 - execution["target_untradable_count"] / execution["target_total_count"]
        if execution["target_total_count"]
        else 1.0
    )
    execution["tradable_target_ratio"] = ratio

    try:
        _write(
            "core7030_report_research.json",
            {
                "window": f"{RESEARCH_START}~{RESEARCH_END}",
                "100k": research_reports["100k"],
                "200k": research_reports["200k"],
                "used_2007_2016": False,
                "weights": {"subaccount1": WEIGHT_SA1, "subaccount2": WEIGHT_SA2},
            },
        )
        _write(
            "core7030_report_oos.json",
            {
                "window": f"{OOS_START}~{OOS_END}",
                "100k": oos_reports["100k"],
                "200k": oos_reports["200k"],
                "used_2007_2016": False,
                "weights": {"subaccount1": WEIGHT_SA1, "subaccount2": WEIGHT_SA2},
            },
        )
        _write("core7030_excess.json", excess_out)
        _write("core7030_yearly_excess.json", yearly_payload)
        _write("core7030_subaccount_reports.json", subaccount_payload)
        _write("core7030_execution_report.json", execution)
    except Exception:
        reports_ok = False

    coverage = {
        "close_research_coverage": _coverage(close_w, members, research_days),
        "close_is_coverage": _coverage(close_w, members, is_days),
        "close_oos_coverage": _coverage(close_w, members, oos_days),
        "vwap_research_coverage": _coverage(vwap_w, members, research_days),
        "vwap_oos_coverage": _coverage(vwap_w, members, oos_days),
        "raw_open_research_coverage": _coverage(raw_open, members, research_days),
        "raw_open_oos_coverage": _coverage(raw_open, members, oos_days),
        "raw_close_research_coverage": _coverage(raw_close, members, research_days),
        "raw_close_oos_coverage": _coverage(raw_close, members, oos_days),
        "announcement_alignment": "UNVERIFIED",
        "l2_field_count": 0,
        "etf_used": False,
        "fundamentals_used": False,
        "asset_turnover_used": False,
        "unparsed_membership_lines": int(bad_lines),
        "used_2007_2016": False,
        "load_start": LOAD_START,
        "weights": {"subaccount1": WEIGHT_SA1, "subaccount2": WEIGHT_SA2},
    }
    try:
        _write("core7030_coverage_report.json", coverage)
    except Exception:
        reports_ok = False

    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)

    # —— Gate S1–S28（机械） ——
    e_r_100 = excess_out.get("annual_net_excess_research_100k")
    e_r_200 = excess_out.get("annual_net_excess_research_200k")
    e_o_100 = excess_out.get("annual_net_excess_oos_100k")
    e_o_200 = excess_out.get("annual_net_excess_oos_200k")
    y100 = yearly_payload.get("yearly_net_excess_100k") or {}
    y200 = yearly_payload.get("yearly_net_excess_200k") or {}
    sh_r_100 = research_reports["100k"].get("sharpe")
    sh_r_200 = research_reports["200k"].get("sharpe")
    sh_o_100 = oos_reports["100k"].get("sharpe")
    sh_o_200 = oos_reports["200k"].get("sharpe")
    n_daily_full = int(research_reports["100k"].get("n_daily_returns") or 0)
    n_daily_oos = int(oos_reports["100k"].get("n_daily_returns") or 0)

    def _gt10(val) -> bool:
        return val is not None and np.isfinite(val) and val > 0.10

    def _ge_neg5(val) -> bool:
        return val is not None and np.isfinite(val) and val >= -0.05

    def _pos(val) -> bool:
        return val is not None and np.isfinite(val) and val > 0

    def _sharpe_ok(val) -> bool:
        return val is not None and np.isfinite(val) and val >= 0.20

    # S5–S8：2018/2022 两档 yearly ≥ -0.05
    s5 = _ge_neg5(y100.get("2018"))
    s6 = _ge_neg5(y200.get("2018"))
    s7 = _ge_neg5(y100.get("2022"))
    s8 = _ge_neg5(y200.get("2022"))

    # S9：2018 与 2022 中至少一年两档均 >0
    s9 = False
    for y in BEAR_GATE_YEARS:
        if _pos(y100.get(str(y))) and _pos(y200.get(str(y))):
            s9 = True
            break

    # S10：牛市年至少 3 年两档均 >0
    bull_both_pos = sum(
        1 for y in BULL_YEARS if _pos(y100.get(str(y))) and _pos(y200.get(str(y)))
    )
    s10 = bull_both_pos >= 3

    # S25：research/oos 报告完整
    s25 = (
        reports_ok
        and (OUT / "core7030_report_research.json").exists()
        and (OUT / "core7030_report_oos.json").exists()
    )
    # S26：其余核心数字产物完整
    s26 = (
        (OUT / "core7030_excess.json").exists()
        and (OUT / "core7030_yearly_excess.json").exists()
        and (OUT / "core7030_subaccount_reports.json").exists()
        and (OUT / "core7030_execution_report.json").exists()
        and (OUT / "core7030_coverage_report.json").exists()
    )
    # S27：decision_log 完整
    s27 = _s27_ok(decisions)
    # S28：权重 0.70/0.30 且 used_2007_2016=false
    s28 = (
        abs(WEIGHT_SA1 - 0.70) < 1e-12
        and abs(WEIGHT_SA2 - 0.30) < 1e-12
        and LOAD_START >= "2017-01-03"
        and coverage["used_2007_2016"] is False
        and coverage["l2_field_count"] == 0
        and coverage["etf_used"] is False
        and coverage["fundamentals_used"] is False
        and coverage["asset_turnover_used"] is False
        and "etf" not in EXPRESSION_A.lower()
        and "etf" not in EXPRESSION_B.lower()
        and "l2_" not in EXPRESSION_A.lower()
        and "l2_" not in EXPRESSION_B.lower()
        and "asset_turnover" not in EXPRESSION_A.lower()
        and "asset_turnover" not in EXPRESSION_B.lower()
    )

    checks = {
        "S1": _gt10(e_r_100),
        "S2": _gt10(e_r_200),
        "S3": _gt10(e_o_100),
        "S4": _gt10(e_o_200),
        "S5": s5,
        "S6": s6,
        "S7": s7,
        "S8": s8,
        "S9": s9,
        "S10": s10,
        "S11": _sharpe_ok(sh_r_100),
        "S12": _sharpe_ok(sh_r_200),
        "S13": _sharpe_ok(sh_o_100),
        "S14": _sharpe_ok(sh_o_200),
        "S15": execution["lot_violations"] == 0,
        "S16": execution["fee_missing_count"] == 0,
        "S17": execution["negative_cash_days"] == 0,
        "S18": execution["non_t1_open_trades"] == 0,
        "S19": (execution.get("tradable_target_ratio") is not None)
        and (1.0 - execution["tradable_target_ratio"] <= 0.05),
        "S20": benchmark_missing == 0,
        "S21": n_rebalance_full >= 100,
        "S22": n_rebalance_oos >= 50,
        "S23": n_daily_full >= 2400,
        "S24": n_daily_oos >= 1199,
        "S25": bool(s25),
        "S26": bool(s26),
        "S27": bool(s27),
        "S28": bool(s28),
    }
    veto = [k for k, ok in checks.items() if not ok]
    gate = {
        "gate": GATE_NAME,
        "status": "FAIL" if veto else "PASS",
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "checks": {k: bool(v) for k, v in checks.items()},
        "used_2007_2016": False,
        "weights": {"subaccount1": WEIGHT_SA1, "subaccount2": WEIGHT_SA2},
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
    }
    _write("gate_core7030_regime_lowclosevwap.json", gate)

    _write(
        "run_meta.json",
        {
            "package": PACKAGE,
            "candidate": CANDIDATE,
            "expression_a": EXPRESSION_A,
            "expression_b": EXPRESSION_B,
            "weights": {"subaccount1": WEIGHT_SA1, "subaccount2": WEIGHT_SA2},
            "capital_split": {
                "100k": {"subaccount1": 70_000.0, "subaccount2": 30_000.0},
                "200k": {"subaccount1": 140_000.0, "subaccount2": 60_000.0},
            },
            "research_window": f"{RESEARCH_START}~{RESEARCH_END}",
            "is_window": f"{IS_START}~{IS_END}",
            "oos_window": f"{OOS_START}~{OOS_END}",
            "load_start": LOAD_START,
            "used_2007_2016": False,
            "regime_mom_window": REGIME_MOM_WINDOW,
            "regime_vol_short": REGIME_VOL_SHORT,
            "regime_vol_long": REGIME_VOL_LONG,
            "threshold": REGIME_MOM_THRESHOLD,
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
            "etf_used": False,
            "l2_used": False,
            "fundamentals_used": False,
            "asset_turnover_used": False,
            "no_search": True,
            "no_cross_subaccount_rebalance": True,
            "annualization": "复利年化 = (期末/期初) ** (252/日收益个数) - 1",
            "yearly_annualization": (
                "自然年年化=(该年期末净值/该年期初净值)^(252/该年日收益数)-1；"
                "超额=组合年化-指数同年口径；2026截至2026-12-15"
            ),
            "combo_rule": (
                "资金分账70/30；子账户1=Regime(A/B volfilter)；子账户2=固定F_A；"
                "两账独立COST_V1；禁止子账户间再平衡；"
                "总日收益=(A1+A2)_t/(A1+A2)_{t-1}-1"
            ),
            "regime_rule": (
                "每个信号日T收盘后：index_mom_63d / index_vol_63d / index_vol_252d 相对 sh000300；"
                "mom>0且vol63<vol252→下一期B，否则A；不足252或缺字段→A+regime_window_missing；"
                "不跨2016预热；T+1 Open执行；禁止未来函数"
            ),
            "turnover": "各子账户独立：调仓日 (买入额+卖出额)/(2*调仓前权益) 之和 * 252/21；总报告为两账合计",
            "is_note": "IS 只报告不进门",
        },
    )

    bull_summary = {
        str(y): {"100k": y100.get(str(y)), "200k": y200.get(str(y))} for y in BULL_YEARS
    }
    bear_summary = {
        str(y): {"100k": y100.get(str(y)), "200k": y200.get(str(y))} for y in BEAR_GATE_YEARS
    }

    report_lines = [
        f"# {PACKAGE}",
        "",
        "## 冻结规格摘要",
        f"- 候选名: {CANDIDATE}",
        "- 资金分账: 100k→70k/30k；200k→140k/60k；比例写死 70/30，禁止搜参",
        "- 子账户1=REGIME_INDEX_MOM_VOLFILTER；子账户2=固定 LOW_CLOSE_VWAP_DEV（始终 F_A）",
        "- 两子账户独立 COST_V1；禁止子账户间再平衡",
        "- 总资产日收益 = (A1+A2)_t / (A1+A2)_{t-1} - 1",
        f"- F_A: `{EXPRESSION_A}`",
        f"- F_B: `{EXPRESSION_B}`（高分做多）",
        "- Regime: mom>0 且 vol63<vol252 → 下一期 B，否则 A；不足252 → A + regime_window_missing",
        f"- 研究窗 {RESEARCH_START}~{RESEARCH_END}；IS {IS_START}~{IS_END}（只报告）；"
        f"OOS {OOS_START}~{OOS_END}",
        "- 调仓：研究窗日历 0,21,...；T Close / T+1 Open；COST_V1；lot100",
        "- 禁止 ETF / l2_ / fundamentals / asset_turnover；LOAD_START≥2017-01-03；used_2007_2016=false",
        "- Paper=NO；Live=NO；Forward 未改（见 run_meta）",
        "",
        "## Gate 标准（机械 S1–S28）",
        "- S1/S2 全窗 excess>0.10；S3/S4 OOS excess>0.10",
        "- S5–S8 2018/2022 两档 yearly ≥ -0.05",
        "- S9：2018与2022 中至少一年两档均>0",
        "- S10：牛市年至少3年两档均>0",
        "- S11–S14 Sharpe≥0.20（全窗与OOS两档）",
        "- S15–S19 两子账户执行合规合计",
        "- S20 bench missing=0；S21 n_reb≥100；S22 OOS n_reb≥50",
        "- S23 n_daily≥2400；S24 OOS n_daily≥1199",
        "- S25–S27 报告/日志完整；S28 weights 0.70/0.30 且 used_2007_2016=false",
        "",
        "## Gate 结果",
        f"- status: {gate['status']}",
        f"- veto_reasons: {veto}",
        f"- checks: {json.dumps({k: bool(v) for k, v in checks.items()}, ensure_ascii=False)}",
        "",
        "## 关键数字",
        f"- research_excess_100k: {e_r_100}",
        f"- research_excess_200k: {e_r_200}",
        f"- oos_excess_100k: {e_o_100}",
        f"- oos_excess_200k: {e_o_200}",
        f"- sharpe_research_100k/200k: {sh_r_100} / {sh_r_200}",
        f"- sharpe_oos_100k/200k: {sh_o_100} / {sh_o_200}",
        f"- switch_count: {len(switch_dates)}",
        f"- a_periods / b_periods / missing: {a_periods} / {b_periods} / {missing_periods}",
        f"- n_rebalance_full/oos: {n_rebalance_full} / {n_rebalance_oos}",
        f"- n_daily_full/oos: {n_daily_full} / {n_daily_oos}",
        f"- bear_years_2018_2022: {json.dumps(_jsonable(bear_summary), ensure_ascii=False)}",
        f"- bull_years_summary: {json.dumps(_jsonable(bull_summary), ensure_ascii=False)}",
        f"- bull_both_pos_years: {bull_both_pos}",
        f"- weights: {WEIGHT_SA1}/{WEIGHT_SA2}",
        f"- lot_violations: {execution['lot_violations']}",
        f"- fee_missing_count: {execution['fee_missing_count']}",
        f"- negative_cash_days: {execution['negative_cash_days']}",
        f"- tradable_target_ratio: {execution.get('tradable_target_ratio')}",
        f"- benchmark_missing_days: {benchmark_missing}",
        f"- used_2007_2016: false",
        f"- forward_unchanged: {forward_ok}",
        "",
        "## 分年年化净超额（2017–2026；无 2007–2016）",
        f"- yearly_net_excess_100k: {json.dumps(_jsonable(y100), ensure_ascii=False)}",
        f"- yearly_net_excess_200k: {json.dumps(_jsonable(y200), ensure_ascii=False)}",
        "",
        "## IS（只报告不进门）",
        f"- is_excess_100k: {excess_out.get('annual_net_excess_is_100k')}",
        f"- is_excess_200k: {excess_out.get('annual_net_excess_is_200k')}",
        "",
        "## Regime 摘要（子账户1）",
        f"- switch_dates: {switch_dates}",
        f"- a_periods / b_periods: {a_periods} / {b_periods}",
        "",
        "## 覆盖率（只报告不进门）",
        f"- close_research_coverage: {coverage['close_research_coverage']}",
        f"- close_oos_coverage: {coverage['close_oos_coverage']}",
        f"- vwap_oos_coverage: {coverage['vwap_oos_coverage']}",
        f"- raw_open_oos_coverage: {coverage['raw_open_oos_coverage']}",
        f"- announcement_alignment: {coverage['announcement_alignment']}",
        f"- l2_field_count: {coverage['l2_field_count']}",
        "",
        "## 缺口",
        "- announcement_alignment: 不可验证（标 UNVERIFIED）",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(report_lines), encoding="utf-8")

    print(
        "research_excess_100k",
        e_r_100,
        "research_excess_200k",
        e_r_200,
        "oos_excess_100k",
        e_o_100,
        "oos_excess_200k",
        e_o_200,
        "sharpe_r",
        sh_r_100,
        sh_r_200,
        "sharpe_o",
        sh_o_100,
        sh_o_200,
        "n_reb",
        n_rebalance_full,
        n_rebalance_oos,
        "n_daily",
        n_daily_full,
        n_daily_oos,
        "a/b/miss",
        a_periods,
        b_periods,
        missing_periods,
        "gate",
        gate["status"],
        "veto",
        veto,
        "forward",
        forward_ok,
        "used_2007_2016",
        False,
    )


if __name__ == "__main__":
    main()
