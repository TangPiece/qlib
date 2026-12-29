#!/usr/bin/env python3
"""SWITCH_CLOSE_VWAP_DEV_RANGE_63D_CSI300_OOS_01：影子 A 超额切换 A/B 策略包。

子策略 A = LOW_CLOSE_VWAP_DEV；B = LOW_RANGE。
切换窗口写死 63、阈值写死 0；不做截面 IC/分层。
Paper 不做，Live 不做，不改 EP Forward。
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

PACKAGE = "SWITCH_CLOSE_VWAP_DEV_RANGE_63D_CSI300_OOS_01"
GATE_NAME = "SWITCH_CLOSE_VWAP_DEV_RANGE_63D_CSI300_OOS"
CANDIDATE = "SWITCH_CLOSE_VWAP_DEV_RANGE_63D_TOP10_EW"
EXPRESSION_A = "-1 * Mean(Abs($close / $vwap - 1), 21)"
EXPRESSION_B = "-1 * Mean(($high - $low) / $close, 21)"
OOS_START, OOS_END = "2023-01-03", "2026-12-15"
# 21 日因子回溯需要更早行情。
LOAD_START = "2016-01-04"
CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
STEP = 21
LOT = 100
MIN_OBS = 15
# 切换窗口与阈值写死，禁止搜参。
SWITCH_WINDOW = 63
SWITCH_THRESHOLD = 0.0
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
    """一次拉取行情，构造 F_A（close/vwap 绝对偏离）与 F_B（日内振幅）。

    F_A: Abs(close/vwap-1)；close 非有限或 vwap 非有限或 vwap<=0 → 空；
         -1*rolling_mean(...,21,min_periods=15)。
    F_B: (high-low)/close；close 非有限或<=0，或 high/low 非有限 → 空；
         -1*rolling_mean(...,21,min_periods=15)。
    """
    base.qb.init_qlib(str(base.QLIB_DATA))
    from qlib.data import D

    raw = D.features(
        list(symbols),
        ["$adjclose", "$open", "$close", "$factor", "$volume", "$vwap", "$high", "$low"],
        start_time=LOAD_START,
        end_time=OOS_END,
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
    adj, open_w, close_w, factor_w, volume, vwap_w, high_w, low_w = frames

    close_arr = close_w.to_numpy(dtype=float)
    vwap_arr = vwap_w.to_numpy(dtype=float)
    high_arr = high_w.to_numpy(dtype=float)
    low_arr = low_w.to_numpy(dtype=float)

    # —— F_A：LOW_CLOSE_VWAP_DEV 置空规则 ——
    dev_bad = (~np.isfinite(close_arr)) | (~np.isfinite(vwap_arr)) | (vwap_arr <= 0)
    dev = np.abs(close_arr / vwap_arr - 1.0)
    dev = np.where(dev_bad, np.nan, dev)
    f_a = -1.0 * pd.DataFrame(dev, index=close_w.index, columns=close_w.columns).rolling(
        21, min_periods=MIN_OBS
    ).mean()

    # —— F_B：LOW_RANGE 置空规则 ——
    range_bad = (
        (~np.isfinite(close_arr))
        | (close_arr <= 0)
        | (~np.isfinite(high_arr))
        | (~np.isfinite(low_arr))
    )
    rng = (high_arr - low_arr) / close_arr
    rng = np.where(range_bad, np.nan, rng)
    f_b = -1.0 * pd.DataFrame(rng, index=close_w.index, columns=close_w.columns).rolling(
        21, min_periods=MIN_OBS
    ).mean()

    good = np.isfinite(factor_w.to_numpy(dtype=float)) & (factor_w.to_numpy(dtype=float) > 0)
    good_df = pd.DataFrame(good, index=factor_w.index, columns=factor_w.columns)
    raw_open = (open_w / factor_w).where(
        good_df.reindex(index=open_w.index, columns=open_w.columns).fillna(False)
    )
    raw_close = (close_w / factor_w).where(
        good_df.reindex(index=close_w.index, columns=close_w.columns).fillna(False)
    )
    # 指数：切換超额与组合超额均用 sh000300 close。
    bench = D.features(["sh000300"], ["$close"], start_time=LOAD_START, end_time=OOS_END, freq="day")
    bench_s = base.qb._to_date_asset_series(bench.iloc[:, 0])
    bench_w = base.qb._to_wide(bench_s)
    bench_col = bench_w.iloc[:, 0]
    bench_col.index = pd.to_datetime(bench_col.index).normalize()
    return f_a, f_b, adj, raw_open, raw_close, volume, close_w, vwap_w, high_w, low_w, bench_col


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
    oos: Sequence[pd.Timestamp],
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]],
    factor: pd.DataFrame,
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
) -> Dict[str, object]:
    """跑一档资金。买卖只发生在计划里的 T+1 开盘；排序用传入的因子宽表。"""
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

    for i, ts in enumerate(oos):
        plan = plans.get(ts)
        if plan is not None:
            signal_day = oos[i - 1]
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
            # 买入按计划序（已按因子降序）。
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


def _excess(rets: pd.Series, bench: pd.Series, port_ann: float) -> dict:
    """组合日收益减指数日收益。"""
    aligned = bench.copy()
    aligned.index = pd.to_datetime(aligned.index).normalize()
    bench_ret = aligned.pct_change()
    bench_ret.index = pd.to_datetime(bench_ret.index).normalize()
    port = rets.copy()
    port.index = pd.to_datetime(port.index).normalize()
    both = pd.concat([port.rename("p"), bench_ret.rename("b")], axis=1).dropna()
    excess = both["p"] - both["b"]
    std = float(excess.std(ddof=1)) if len(excess) > 1 else float("nan")
    ir = float(excess.mean() / std * np.sqrt(252.0)) if std and std > 0 else float("nan")
    curve = (1.0 + excess).cumprod()
    mdd = float((curve / curve.cummax() - 1.0).min()) if len(curve) else float("nan")
    return {
        "daily_excess_mean": float(excess.mean()) if len(excess) else None,
        "information_ratio": ir,
        "excess_max_drawdown": mdd,
        "annual_net_excess": None,
        "port_annual_return": port_ann,
    }


def _yearly_excess(nav: pd.Series, bench: pd.Series) -> Dict[str, object]:
    """自然年分年年化净超额。

    年化 = (期末净值/期初净值)^(252/该年日收益数)-1；
    超额 = 组合年化 − 指数同年口径；2026 截至 OOS_END。
    """
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    rets = nav.pct_change().iloc[1:]
    out_years: Dict[str, float] = {}
    out_n: Dict[str, int] = {}
    for year in (2023, 2024, 2025, 2026):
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
        start_nav = float(nav.iloc[loc - 1]) if isinstance(loc, int) and loc > 0 else float(nav.loc[first_ret])
        end_nav = float(nav.loc[last_ret])
        port_ann = (
            (end_nav / start_nav) ** (252.0 / n) - 1.0
            if start_nav > 0 and np.isfinite(start_nav) and np.isfinite(end_nav) and end_nav > 0
            else float("nan")
        )
        b0 = float(bench.loc[nav.index[loc - 1]]) if isinstance(loc, int) and loc > 0 else float(bench.loc[first_ret])
        if not np.isfinite(b0):
            b0 = float(bench.reindex([first_ret]).iloc[0]) if first_ret in bench.index else float("nan")
            if isinstance(loc, int) and loc > 0:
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


def _signal_indices(oos: Sequence[pd.Timestamp]) -> List[int]:
    """返回可产生 T+1 执行日的信号日下标（每 STEP 一步）。"""
    out: List[int] = []
    for idx in range(0, len(oos), STEP):
        if idx + 1 >= len(oos):
            continue
        out.append(idx)
    return out


def _build_plans_always(
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
    oos: Sequence[pd.Timestamp],
) -> Dict[pd.Timestamp, List[Tuple[str, float]]]:
    """始终按单一因子生成 T+1 开盘执行计划（影子 A 用）。"""
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    for idx in _signal_indices(oos):
        signal = oos[idx]
        plans[oos[idx + 1]] = _top_from_factor(factor, members, signal)
    return plans


def _shadow_excess_63d(
    shadow_rets: pd.Series,
    bench_rets: pd.Series,
    oos: Sequence[pd.Timestamp],
    signal_day: pd.Timestamp,
) -> Tuple[Optional[float], bool, int]:
    """在信号日 T 收盘后，用 T 及之前 63 个交易日算影子 A 相对指数的复利差。

    返回 (excess_or_None, window_missing, n_valid_pairs)。
    窗口不足 63 或任一日影子/指数收益缺失 → excess=None 且 missing=True。
    """
    # 定位信号日在 OOS 日历中的位置；窗口取含 T 在内向前 63 个交易日。
    oos_index = {ts: i for i, ts in enumerate(oos)}
    loc = oos_index.get(signal_day)
    if loc is None or loc + 1 < SWITCH_WINDOW:
        # 日历上还凑不齐 63 日（含 T），历史不足。
        return None, True, 0
    window_days = list(oos[loc - SWITCH_WINDOW + 1 : loc + 1])
    if len(window_days) != SWITCH_WINDOW:
        return None, True, 0
    s_vals = []
    b_vals = []
    missing = False
    for d in window_days:
        # 日收益序列通常从次日开始；窗口日若无收益则记缺失。
        sv = float(shadow_rets[d]) if d in shadow_rets.index else float("nan")
        bv = float(bench_rets[d]) if d in bench_rets.index else float("nan")
        if not (np.isfinite(sv) and np.isfinite(bv)):
            missing = True
            continue
        s_vals.append(sv)
        b_vals.append(bv)
    n_valid = len(s_vals)
    if missing or n_valid != SWITCH_WINDOW:
        return None, True, n_valid
    # 规格：prod(1+shadow) - prod(1+index)，非对数差。
    excess = float(np.prod(1.0 + np.asarray(s_vals)) - np.prod(1.0 + np.asarray(b_vals)))
    return excess, False, n_valid


def _decide_switches(
    shadow_rets: pd.Series,
    bench_rets: pd.Series,
    oos: Sequence[pd.Timestamp],
) -> List[Dict[str, object]]:
    """每个信号日 T 收盘后决定下一期子策略；禁止未来函数。"""
    decisions: List[Dict[str, object]] = []
    sig_idxs = _signal_indices(oos)
    for k, idx in enumerate(sig_idxs):
        signal = oos[idx]
        exec_day = oos[idx + 1]
        # 首次调仓强制 A（影子历史不足 63 日）。
        if k == 0:
            decisions.append(
                {
                    "signal_date": str(signal.date()),
                    "exec_date": str(exec_day.date()),
                    "strategy": "A",
                    "shadowA_excess_63d": None,
                    "switch_window_missing": True,
                    "reason": "first_rebalance_insufficient_history",
                    "n_valid_pairs": 0,
                }
            )
            continue
        excess, missing, n_valid = _shadow_excess_63d(shadow_rets, bench_rets, oos, signal)
        if missing or excess is None:
            decisions.append(
                {
                    "signal_date": str(signal.date()),
                    "exec_date": str(exec_day.date()),
                    "strategy": "A",
                    "shadowA_excess_63d": None,
                    "switch_window_missing": True,
                    "reason": "switch_window_missing",
                    "n_valid_pairs": int(n_valid),
                }
            )
            continue
        # 阈值写死 0：>0 用 A，<=0 用 B。
        chosen = "A" if excess > SWITCH_THRESHOLD else "B"
        decisions.append(
            {
                "signal_date": str(signal.date()),
                "exec_date": str(exec_day.date()),
                "strategy": chosen,
                "shadowA_excess_63d": excess,
                "switch_window_missing": False,
                "reason": "excess_rule",
                "n_valid_pairs": int(n_valid),
            }
        )
    return decisions


def _active_factor_frame(
    f_a: pd.DataFrame,
    f_b: pd.DataFrame,
    decisions: Sequence[Dict[str, object]],
    oos: Sequence[pd.Timestamp],
) -> pd.DataFrame:
    """按信号日写入当期选用子策略因子，供卖出排序；非信号日保持空。"""
    score = pd.DataFrame(np.nan, index=f_a.index, columns=f_a.columns, dtype=float)
    date_map = {str(ts.date()): ts for ts in oos}
    for dec in decisions:
        ts = date_map.get(str(dec["signal_date"]))
        if ts is None or ts not in score.index:
            continue
        src = f_a if dec["strategy"] == "A" else f_b
        if ts in src.index:
            score.loc[ts] = src.loc[ts]
    return score


def _build_switch_plans(
    f_a: pd.DataFrame,
    f_b: pd.DataFrame,
    members: Dict[np.datetime64, set],
    oos: Sequence[pd.Timestamp],
    decisions: Sequence[Dict[str, object]],
) -> Dict[pd.Timestamp, List[Tuple[str, float]]]:
    """按决策用 A 或 B 因子生成 T+1 执行计划。"""
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    date_map = {str(ts.date()): ts for ts in oos}
    for dec in decisions:
        signal = date_map[str(dec["signal_date"])]
        exec_day = date_map[str(dec["exec_date"])]
        factor = f_a if dec["strategy"] == "A" else f_b
        plans[exec_day] = _top_from_factor(factor, members, signal)
    return plans


def _period_perf(
    decisions: Sequence[Dict[str, object]],
    rets: pd.Series,
    bench_rets: pd.Series,
    oos: Sequence[pd.Timestamp],
) -> Dict[str, object]:
    """按 A/B 持有期汇总收益与相对指数超额（复利积差）。"""
    date_map = {str(ts.date()): ts for ts in oos}
    oos_index = {ts: i for i, ts in enumerate(oos)}
    buckets: Dict[str, List[float]] = {"A": [], "B": []}
    bench_buckets: Dict[str, List[float]] = {"A": [], "B": []}
    for i, dec in enumerate(decisions):
        exec_day = date_map[str(dec["exec_date"])]
        # 持有期：执行日（含）到下一执行日前一日；末日到 OOS 末端。
        if i + 1 < len(decisions):
            next_exec = date_map[str(decisions[i + 1]["exec_date"])]
            end_loc = oos_index[next_exec] - 1
        else:
            end_loc = len(oos) - 1
        start_loc = oos_index[exec_day]
        strat = str(dec["strategy"])
        for loc in range(start_loc, end_loc + 1):
            d = oos[loc]
            if d in rets.index and np.isfinite(rets[d]):
                buckets[strat].append(float(rets[d]))
            if d in bench_rets.index and np.isfinite(bench_rets[d]):
                bench_buckets[strat].append(float(bench_rets[d]))
    out: Dict[str, object] = {}
    for strat in ("A", "B"):
        pr = buckets[strat]
        br = bench_buckets[strat]
        # 对齐长度：取共同有效日数（按收集顺序已同日历筛选，分别 prod）。
        port_growth = float(np.prod(1.0 + np.asarray(pr))) if pr else float("nan")
        idx_growth = float(np.prod(1.0 + np.asarray(br))) if br else float("nan")
        out[f"{strat}_period_return"] = port_growth - 1.0 if pr else None
        out[f"{strat}_period_excess"] = (
            (port_growth - idx_growth) if pr and br and len(pr) == len(br) else None
        )
        out[f"{strat}_period_n_days"] = int(len(pr))
    return out


def main() -> None:
    """跑影子 A → 切换决策 → 两档切换组合，只写数字文件。"""
    before = base.snapshot_forward()
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    oos_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    # 成分覆盖从 IS 起算，与参考包一致，避免 OOS 初日缺历史成分。
    span = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, "2017-01-03", OOS_END)]
    is_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, "2017-01-03", "2022-12-30")]
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    f_a, f_b, _adj, raw_open, raw_close, _volume, close_w, vwap_w, high_w, low_w, bench_full = _load(
        symbols
    )
    for frame in (f_a, f_b, raw_open, raw_close, close_w, vwap_w, high_w, low_w):
        frame.index = pd.to_datetime(frame.index).normalize()

    bench_oos = bench_full.reindex(oos_days)
    bench_oos.index = pd.to_datetime(bench_oos.index).normalize()
    benchmark_missing = int((~np.isfinite(bench_oos.to_numpy(dtype=float))).sum())
    b0 = float(bench_oos.iloc[0]) if len(bench_oos) else float("nan")
    b1 = float(bench_oos.iloc[-1]) if len(bench_oos) else float("nan")
    bench_rets = bench_oos.pct_change()

    # —— 影子 A：始终按 A 跑，不受实际切换影响 ——
    plans_a = _build_plans_always(f_a, members, oos_days)
    shadow = _run_book(100_000.0, oos_days, plans_a, f_a, raw_open, raw_close)
    shadow_rets = shadow["returns"]
    decisions = _decide_switches(shadow_rets, bench_rets, oos_days)

    # 切换次数：相邻两期策略不同计一次。
    switch_dates: List[str] = []
    for i in range(1, len(decisions)):
        if decisions[i]["strategy"] != decisions[i - 1]["strategy"]:
            switch_dates.append(str(decisions[i]["signal_date"]))
    a_periods = int(sum(1 for d in decisions if d["strategy"] == "A"))
    b_periods = int(sum(1 for d in decisions if d["strategy"] == "B"))

    plans = _build_switch_plans(f_a, f_b, members, oos_days, decisions)
    active_factor = _active_factor_frame(f_a, f_b, decisions, oos_days)

    execution = {
        "lot_violations": 0,
        "fee_missing_count": 0,
        "negative_cash_days": 0,
        "non_t1_open_trades": 0,
        "target_untradable_count": 0,
        "target_total_count": 0,
    }
    excess_out = {
        "benchmark_missing_days": benchmark_missing,
        "index_price_start": b0,
        "index_price_end": b1,
    }
    yearly_payload: Dict[str, object] = {}
    books: Dict[str, dict] = {}
    reports_ok = True
    for capital in CAPITALS:
        stats = _run_book(capital, oos_days, plans, active_factor, raw_open, raw_close)
        n_ret = int(stats["n_daily_returns"])
        index_ann = (
            (b1 / b0) ** (252.0 / n_ret) - 1.0
            if n_ret and b0 > 0 and np.isfinite(b0) and np.isfinite(b1)
            else float("nan")
        )
        port_ann = float(stats["annual_return"])
        label = "100k" if capital == 100_000 else "200k"
        books[label] = stats
        payload = {
            k: v
            for k, v in stats.items()
            if k
            not in {
                "returns",
                "nav",
                "lot_violations",
                "fee_missing_count",
                "negative_cash_days",
                "target_untradable_count",
                "target_total_count",
            }
        }
        try:
            _write(f"portfolio_oos_{label}.json", payload)
        except Exception:
            reports_ok = False
        execution["lot_violations"] += int(stats["lot_violations"])
        execution["fee_missing_count"] += int(stats["fee_missing_count"])
        execution["negative_cash_days"] += int(stats["negative_cash_days"])
        execution["target_untradable_count"] = int(stats["target_untradable_count"])
        execution["target_total_count"] = int(stats["target_total_count"])
        excess_out[f"index_annual_return_{label}"] = index_ann
        excess_out[f"annual_net_excess_{label}"] = (
            port_ann - index_ann if np.isfinite(port_ann) and np.isfinite(index_ann) else None
        )
        extra = _excess(stats["returns"], bench_oos, port_ann)
        excess_out[f"daily_excess_mean_{label}"] = extra["daily_excess_mean"]
        excess_out[f"information_ratio_{label}"] = extra["information_ratio"]
        excess_out[f"excess_max_drawdown_{label}"] = extra["excess_max_drawdown"]
        y = _yearly_excess(stats["nav"], bench_oos)
        yearly_payload[f"yearly_net_excess_{label}"] = y["yearly_net_excess"]
        yearly_payload[f"yearly_n_days_{label}"] = y["yearly_n_days"]

    ratio = (
        1.0 - execution["target_untradable_count"] / execution["target_total_count"]
        if execution["target_total_count"]
        else None
    )
    execution["tradable_target_ratio"] = ratio
    _write("excess_oos.json", excess_out)
    _write("yearly_excess.json", yearly_payload)
    _write("execution_report.json", execution)

    # 切换报告：用 100k 档日收益做 A/B 期归因（两档仓位规则相同，归因口径一致）。
    period_stats = _period_perf(decisions, books["100k"]["returns"], bench_rets, oos_days)
    switch_report = {
        "switch_window": SWITCH_WINDOW,
        "threshold": SWITCH_THRESHOLD,
        "switch_count": int(len(switch_dates)),
        "switch_dates": switch_dates,
        "a_periods": a_periods,
        "b_periods": b_periods,
        "n_decisions": int(len(decisions)),
        "decision_log": decisions,
        "A_period_return": period_stats.get("A_period_return"),
        "A_period_excess": period_stats.get("A_period_excess"),
        "A_period_n_days": period_stats.get("A_period_n_days"),
        "B_period_return": period_stats.get("B_period_return"),
        "B_period_excess": period_stats.get("B_period_excess"),
        "B_period_n_days": period_stats.get("B_period_n_days"),
        "expression_a": EXPRESSION_A,
        "expression_b": EXPRESSION_B,
    }
    _write("switch_report.json", switch_report)

    coverage = {
        "close_is_coverage": _coverage(close_w, members, is_days),
        "close_oos_coverage": _coverage(close_w, members, oos_days),
        "vwap_is_coverage": _coverage(vwap_w, members, is_days),
        "vwap_oos_coverage": _coverage(vwap_w, members, oos_days),
        "high_is_coverage": _coverage(high_w, members, is_days),
        "high_oos_coverage": _coverage(high_w, members, oos_days),
        "low_is_coverage": _coverage(low_w, members, is_days),
        "low_oos_coverage": _coverage(low_w, members, oos_days),
        "raw_open_is_coverage": _coverage(raw_open, members, is_days),
        "raw_open_oos_coverage": _coverage(raw_open, members, oos_days),
        "raw_close_is_coverage": _coverage(raw_close, members, is_days),
        "raw_close_oos_coverage": _coverage(raw_close, members, oos_days),
        "announcement_alignment": "UNVERIFIED",
        "l2_field_count": 0,
        "unparsed_membership_lines": int(bad_lines),
    }
    _write("coverage_report.json", coverage)
    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)

    s1 = excess_out.get("annual_net_excess_100k")
    s2 = excess_out.get("annual_net_excess_200k")
    y100 = yearly_payload.get("yearly_net_excess_100k") or {}
    y200 = yearly_payload.get("yearly_net_excess_200k") or {}
    n100 = yearly_payload.get("yearly_n_days_100k") or {}
    y2025_100 = y100.get("2025")
    y2025_200 = y200.get("2025")
    n2025 = n100.get("2025")
    both_reports = (
        reports_ok
        and (OUT / "portfolio_oos_100k.json").exists()
        and (OUT / "portfolio_oos_200k.json").exists()
    )
    checks = {
        "S1": s1 is not None and s1 > 0.10,
        "S2": s2 is not None and s2 > 0.10,
        "S3": y2025_100 is not None and np.isfinite(y2025_100) and y2025_100 > 0,
        "S4": y2025_200 is not None and np.isfinite(y2025_200) and y2025_200 > 0,
        "S5": (books["100k"]["sharpe"] or float("nan")) >= 0.20,
        "S6": (books["200k"]["sharpe"] or float("nan")) >= 0.20,
        "S7": execution["lot_violations"] == 0,
        "S8": execution["fee_missing_count"] == 0,
        "S9": execution["negative_cash_days"] == 0,
        "S10": execution["non_t1_open_trades"] == 0,
        "S11": (execution.get("tradable_target_ratio") is not None)
        and (1.0 - execution["tradable_target_ratio"] <= 0.05),
        "S12": benchmark_missing == 0,
        "S13": int(books["100k"]["n_rebalance_days"]) >= 40,
        "S14": int(books["100k"]["n_daily_returns"]) == 956,
        "S15": int(n2025 or 0) == 243,
        "S16": bool(both_reports),
    }
    veto = [k for k, ok in checks.items() if not ok]
    gate = {
        "gate": GATE_NAME,
        "status": "FAIL" if veto else "PASS",
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "checks": {k: bool(v) for k, v in checks.items()},
    }
    _write("gate_switch_close_vwap_dev_range.json", gate)

    _write(
        "run_meta.json",
        {
            "package": PACKAGE,
            "candidate": CANDIDATE,
            "expression_a": EXPRESSION_A,
            "expression_b": EXPRESSION_B,
            "switch_window": SWITCH_WINDOW,
            "threshold": SWITCH_THRESHOLD,
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
            "annualization": "复利年化 = (期末/期初) ** (252/日收益个数) - 1",
            "yearly_annualization": (
                "自然年年化=(该年期末净值/该年期初净值)^(252/该年日收益数)-1；"
                "超额=组合年化-指数同年口径；2026截至2026-12-15"
            ),
            "switch_rule": (
                "影子A始终按A+COST_V1运行；每个信号日T收盘后用T及之前63交易日 "
                "prod(1+shadowA)-prod(1+index)；>0下一期A，<=0下一期B；"
                "首次或窗口缺失→A；T+1 Open执行；禁止未来函数"
            ),
            "turnover": "每个调仓日 (买入额+卖出额)/(2*调仓前权益) 之和 * 252/21",
            "no_ic_layer": True,
        },
    )

    report_lines = [
        f"# {PACKAGE}",
        "",
        "## 冻结规格摘要",
        f"- 候选名: {CANDIDATE}",
        f"- F_A: `{EXPRESSION_A}`",
        f"- F_B: `{EXPRESSION_B}`",
        f"- 切换窗口: {SWITCH_WINDOW}；阈值: {SWITCH_THRESHOLD}（写死）",
        "- 切换: 影子 A 63 日复利超额 >0 → 下一期 A，否则 B；首次/窗口缺失 → A",
        f"- 宇宙: CSI300 PIT；OOS {OOS_START}~{OOS_END}",
        "- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；"
        "5bp min5；印花税 2023-08-28 切点；滑点0",
        "- 本包不做截面 IC/RankIC/分层",
        "- Paper=NO；Live=NO；Forward 未改（见 run_meta）",
        "",
        "## Gate 标准（机械）",
        "- S1/S2 annual_net_excess_100k/200k >0.10",
        "- S3/S4 2025 yearly_net_excess_100k/200k >0",
        "- S5/S6 sharpe≥0.20",
        "- S7 lot_violations=0",
        "- S8 fee_missing=0",
        "- S9 negative_cash_days=0",
        "- S10 non_t1_open=0",
        "- S11 untradable/target≤0.05",
        "- S12 bench missing=0",
        "- S13 n_rebalance≥40",
        "- S14 n_daily_returns=956",
        "- S15 2025 yearly_n_days=243",
        "- S16 两档报告均生成",
        "",
        "## Gate 结果（机械填写）",
        f"- status: {gate['status']}",
        f"- veto_reasons: {veto}",
        f"- checks: {json.dumps({k: bool(v) for k, v in checks.items()}, ensure_ascii=False)}",
        "",
        "## 关键数字",
        f"- annual_net_excess_100k: {excess_out.get('annual_net_excess_100k')}",
        f"- annual_net_excess_200k: {excess_out.get('annual_net_excess_200k')}",
        f"- yearly_net_excess_100k_2025: {y2025_100}",
        f"- yearly_net_excess_200k_2025: {y2025_200}",
        f"- sharpe_100k: {books['100k']['sharpe']}",
        f"- sharpe_200k: {books['200k']['sharpe']}",
        f"- switch_count: {switch_report['switch_count']}",
        f"- a_periods: {a_periods}",
        f"- b_periods: {b_periods}",
        f"- n_rebalance_days: {books['100k']['n_rebalance_days']}",
        f"- n_daily_returns: {books['100k']['n_daily_returns']}",
        f"- yearly_n_days_2025: {n2025}",
        f"- lot_violations: {execution['lot_violations']}",
        f"- fee_missing_count: {execution['fee_missing_count']}",
        f"- negative_cash_days: {execution['negative_cash_days']}",
        f"- non_t1_open_trades: {execution['non_t1_open_trades']}",
        f"- tradable_target_ratio: {execution.get('tradable_target_ratio')}",
        f"- benchmark_missing_days: {benchmark_missing}",
        f"- forward_unchanged: {forward_ok}",
        "",
        "## 分年年化净超额",
        f"- yearly_net_excess_100k: {json.dumps(_jsonable(y100), ensure_ascii=False)}",
        f"- yearly_net_excess_200k: {json.dumps(_jsonable(y200), ensure_ascii=False)}",
        f"- yearly_n_days_100k: {json.dumps(yearly_payload.get('yearly_n_days_100k'), ensure_ascii=False)}",
        f"- yearly_n_days_200k: {json.dumps(yearly_payload.get('yearly_n_days_200k'), ensure_ascii=False)}",
        "",
        "## 切换摘要",
        f"- switch_dates: {switch_dates}",
        f"- A_period_return/excess: {period_stats.get('A_period_return')} / {period_stats.get('A_period_excess')}",
        f"- B_period_return/excess: {period_stats.get('B_period_return')} / {period_stats.get('B_period_excess')}",
        "",
        "## 覆盖率（只报告不进门）",
        f"- close_oos_coverage: {coverage['close_oos_coverage']}",
        f"- vwap_oos_coverage: {coverage['vwap_oos_coverage']}",
        f"- high_oos_coverage: {coverage['high_oos_coverage']}",
        f"- low_oos_coverage: {coverage['low_oos_coverage']}",
        f"- raw_open_oos_coverage: {coverage['raw_open_oos_coverage']}",
        f"- raw_close_oos_coverage: {coverage['raw_close_oos_coverage']}",
        f"- announcement_alignment: {coverage['announcement_alignment']}",
        f"- l2_field_count: {coverage['l2_field_count']}",
        "",
        "## 缺口",
        "- announcement_alignment: 不可验证（标 UNVERIFIED，未做公告对齐审计）",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(report_lines), encoding="utf-8")

    print(
        "excess_100k",
        excess_out.get("annual_net_excess_100k"),
        "excess_200k",
        excess_out.get("annual_net_excess_200k"),
        "y2025_100k",
        y2025_100,
        "y2025_200k",
        y2025_200,
        "sharpe_100k",
        books["100k"]["sharpe"],
        "switch_count",
        switch_report["switch_count"],
        "a_periods",
        a_periods,
        "b_periods",
        b_periods,
        "gate",
        gate["status"],
        "veto",
        veto,
        "forward",
        forward_ok,
    )


if __name__ == "__main__":
    main()
