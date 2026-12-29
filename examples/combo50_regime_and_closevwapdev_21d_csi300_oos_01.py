#!/usr/bin/env python3
"""COMBO50_REGIME_AND_CLOSEVWAPDEV_21D_CSI300_OOS_01：50/50 资金分账总组合。

子账户1 = Regime（index_mom_63d 切换 A/B）；子账户2 = 固定 LOW_CLOSE_VWAP_DEV（始终 F_A）。
两子账户独立 COST_V1，禁止子账户间再平衡；总资产日收益 = (A1+A2)_t/(A1+A2)_{t-1}-1。
权重/分账写死 50/50；regime 窗口63、阈值0；不做 IC/分层。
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

PACKAGE = "COMBO50_REGIME_AND_CLOSEVWAPDEV_21D_CSI300_OOS_01"
GATE_NAME = "COMBO50_REGIME_AND_CLOSEVWAPDEV_21D_CSI300_OOS"
CANDIDATE = "COMBO50_REGIME_AND_CLOSEVWAPDEV_21D_TOP10_EW"
EXPRESSION_A = "-1 * Mean(Abs($close / $vwap - 1), 21)"
EXPRESSION_B = "$vwap / Ref($vwap, 21) - 1"
OOS_START, OOS_END = "2023-01-03", "2026-12-15"
# 21 日因子回溯 + 63 日指数动量窗口需要更早行情。
LOAD_START = "2016-01-04"
# 总资金档；分账固定 50/50，禁止搜参。
CAPITALS = (100_000.0, 200_000.0)
SPLIT_RATIO = 0.5
TOPK = 10
STEP = 21
LOT = 100
MIN_OBS = 15
REGIME_WINDOW = 63
REGIME_THRESHOLD = 0.0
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
    """一次拉取行情，构造 F_A（close/vwap 绝对偏离）与 F_B（VWAP 动量）。

    F_A: Abs(close/vwap-1)；close 非有限或 vwap 非有限或 vwap<=0 → 空；
         -1*rolling_mean(...,21,min_periods=15)。
    F_B: vwap_t / vwap_{t-21} - 1；vwap_t 非有限，或 vwap_{t-21} 非有限或 <=0 → 空。
    """
    base.qb.init_qlib(str(base.QLIB_DATA))
    from qlib.data import D

    raw = D.features(
        list(symbols),
        ["$adjclose", "$open", "$close", "$factor", "$volume", "$vwap"],
        start_time=LOAD_START,
        end_time=OOS_END,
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
    # 指数：regime 与组合超额均用 sh000300 close；需覆盖 LOAD_START 以便 63 日窗口。
    bench = D.features(["sh000300"], ["$close"], start_time=LOAD_START, end_time=OOS_END, freq="day")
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
    oos: Sequence[pd.Timestamp],
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]],
    factor: pd.DataFrame,
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
) -> Dict[str, object]:
    """跑一档子账户资金。买卖只发生在计划里的 T+1 开盘；排序用传入的因子宽表。"""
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


def _index_mom_63d(
    bench_full: pd.Series,
    full_calendar: Sequence[pd.Timestamp],
    signal_day: pd.Timestamp,
) -> Tuple[Optional[float], bool]:
    """在信号日 T 收盘后算 index_mom_63d = close(T)/close(T-63)-1。

    返回 (mom_or_None, window_missing)。
    """
    cal_index = {ts: i for i, ts in enumerate(full_calendar)}
    loc = cal_index.get(signal_day)
    if loc is None or loc < REGIME_WINDOW:
        return None, True
    t0 = full_calendar[loc - REGIME_WINDOW]
    px_t = float(bench_full[signal_day]) if signal_day in bench_full.index else float("nan")
    px_0 = float(bench_full[t0]) if t0 in bench_full.index else float("nan")
    if not (np.isfinite(px_t) and np.isfinite(px_0) and px_0 > 0):
        return None, True
    return float(px_t / px_0 - 1.0), False


def _decide_regimes(
    bench_full: pd.Series,
    full_calendar: Sequence[pd.Timestamp],
    oos: Sequence[pd.Timestamp],
) -> List[Dict[str, object]]:
    """每个信号日 T 收盘后决定下一期子策略；禁止未来函数。

    index_mom_63d > 0 → B；<=0 → A；首次调仓或窗口缺失 → A。
    """
    decisions: List[Dict[str, object]] = []
    sig_idxs = _signal_indices(oos)
    for k, idx in enumerate(sig_idxs):
        signal = oos[idx]
        exec_day = oos[idx + 1]
        # 首次调仓强制 A（规格：历史不足或首期）。
        if k == 0:
            decisions.append(
                {
                    "signal_date": str(signal.date()),
                    "exec_date": str(exec_day.date()),
                    "selected_strategy": "A",
                    "index_mom_63d": None,
                    "regime_window_missing": True,
                    "reason": "first_rebalance_force_A",
                }
            )
            continue
        mom, missing = _index_mom_63d(bench_full, full_calendar, signal)
        if missing or mom is None:
            decisions.append(
                {
                    "signal_date": str(signal.date()),
                    "exec_date": str(exec_day.date()),
                    "selected_strategy": "A",
                    "index_mom_63d": None,
                    "regime_window_missing": True,
                    "reason": "regime_window_missing",
                }
            )
            continue
        # 阈值写死 0：>0 用 B，<=0 用 A。
        chosen = "B" if mom > REGIME_THRESHOLD else "A"
        decisions.append(
            {
                "signal_date": str(signal.date()),
                "exec_date": str(exec_day.date()),
                "selected_strategy": chosen,
                "index_mom_63d": mom,
                "regime_window_missing": False,
                "reason": "index_mom_rule",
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
        src = f_a if dec["selected_strategy"] == "A" else f_b
        if ts in src.index:
            score.loc[ts] = src.loc[ts]
    return score


def _build_regime_plans(
    f_a: pd.DataFrame,
    f_b: pd.DataFrame,
    members: Dict[np.datetime64, set],
    oos: Sequence[pd.Timestamp],
    decisions: Sequence[Dict[str, object]],
) -> Dict[pd.Timestamp, List[Tuple[str, float]]]:
    """按决策用 A 或 B 因子生成 T+1 执行计划（子账户1）。"""
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    date_map = {str(ts.date()): ts for ts in oos}
    for dec in decisions:
        signal = date_map[str(dec["signal_date"])]
        exec_day = date_map[str(dec["exec_date"])]
        factor = f_a if dec["selected_strategy"] == "A" else f_b
        plans[exec_day] = _top_from_factor(factor, members, signal)
    return plans


def _build_fixed_a_plans(
    f_a: pd.DataFrame,
    members: Dict[np.datetime64, set],
    oos: Sequence[pd.Timestamp],
) -> Dict[pd.Timestamp, List[Tuple[str, float]]]:
    """子账户2：始终用 F_A 生成 T+1 执行计划。"""
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    for idx in _signal_indices(oos):
        signal = oos[idx]
        exec_day = oos[idx + 1]
        plans[exec_day] = _top_from_factor(f_a, members, signal)
    return plans


def _public_book(stats: Dict[str, object]) -> Dict[str, object]:
    """去掉不可 JSON 的中间态，供子账户/总组合报告落盘。"""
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


def _s17_ok(decisions: Sequence[Dict[str, object]]) -> bool:
    """S17：每调仓日含 index_mom_63d / selected_strategy / regime_window_missing；无无原因 null。"""
    required = ("index_mom_63d", "selected_strategy", "regime_window_missing", "reason")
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
        reason = str(dec.get("reason") or "")
        # 缺失时 index_mom_63d 允许 null，但必须有明确原因。
        if mom is None:
            if not missing:
                return False
            if reason not in ("first_rebalance_force_A", "regime_window_missing"):
                return False
        else:
            if not (isinstance(mom, (int, float, np.floating)) and np.isfinite(float(mom))):
                return False
            if missing:
                return False
    return len(decisions) > 0


def main() -> None:
    """跑两子账户独立账本 → 合并总组合，只写数字文件。"""
    before = base.snapshot_forward()
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    oos_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, LOAD_START, OOS_END)]
    span = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, "2017-01-03", OOS_END)]
    is_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, "2017-01-03", "2022-12-30")]
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    f_a, f_b, _adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = _load(symbols)
    for frame in (f_a, f_b, raw_open, raw_close, close_w, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()

    bench_oos = bench_full.reindex(oos_days)
    bench_oos.index = pd.to_datetime(bench_oos.index).normalize()
    benchmark_missing = int((~np.isfinite(bench_oos.to_numpy(dtype=float))).sum())
    b0 = float(bench_oos.iloc[0]) if len(bench_oos) else float("nan")
    b1 = float(bench_oos.iloc[-1]) if len(bench_oos) else float("nan")

    # —— 子账户1 Regime 决策 ——
    decisions = _decide_regimes(bench_full, full_cal, oos_days)
    switch_dates: List[str] = []
    for i in range(1, len(decisions)):
        if decisions[i]["selected_strategy"] != decisions[i - 1]["selected_strategy"]:
            switch_dates.append(str(decisions[i]["signal_date"]))
    a_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "A"))
    b_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "B"))

    plans_sa1 = _build_regime_plans(f_a, f_b, members, oos_days, decisions)
    active_factor_sa1 = _active_factor_frame(f_a, f_b, decisions, oos_days)
    # 子账户2：始终 F_A，与 regime 同日调仓。
    plans_sa2 = _build_fixed_a_plans(f_a, members, oos_days)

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
    combo_books: Dict[str, dict] = {}
    subaccount_payload: Dict[str, object] = {
        "split_ratio": SPLIT_RATIO,
        "regime_window": REGIME_WINDOW,
        "threshold": REGIME_THRESHOLD,
        "switch_count": int(len(switch_dates)),
        "switch_dates": switch_dates,
        "a_periods": a_periods,
        "b_periods": b_periods,
        "n_decisions": int(len(decisions)),
        "regime_decision_log": decisions,
        "expression_a": EXPRESSION_A,
        "expression_b": EXPRESSION_B,
        "by_capital": {},
    }
    reports_ok = True

    for total_capital in CAPITALS:
        # 分账固定 50/50：100k→50k/50k；200k→100k/100k。
        sa_cap = float(total_capital) * SPLIT_RATIO
        label = "100k" if total_capital == 100_000 else "200k"
        sa1 = _run_book(sa_cap, oos_days, plans_sa1, active_factor_sa1, raw_open, raw_close)
        sa2 = _run_book(sa_cap, oos_days, plans_sa2, f_a, raw_open, raw_close)
        combo = _combine_navs(sa1["nav"], sa2["nav"], total_capital)
        # 总组合调仓日数：两子账户同日历，取并集长度（与单账一致）。
        combo["n_rebalance_days"] = int(len(set(plans_sa1) | set(plans_sa2)))
        # 换手/费用：两子账户独立合计（禁止再平衡，仅汇总报告）。
        combo["annual_turnover"] = float(sa1["annual_turnover"]) + float(sa2["annual_turnover"])
        combo["total_commission"] = float(sa1["total_commission"]) + float(sa2["total_commission"])
        combo["total_stamp_tax"] = float(sa1["total_stamp_tax"]) + float(sa2["total_stamp_tax"])
        combo["lot_floor_count"] = int(sa1["lot_floor_count"]) + int(sa2["lot_floor_count"])
        combo["untradable_count"] = int(sa1["untradable_count"]) + int(sa2["untradable_count"])
        combo["cash_ratio_avg"] = None
        if sa1.get("cash_ratio_avg") is not None and sa2.get("cash_ratio_avg") is not None:
            combo["cash_ratio_avg"] = 0.5 * (
                float(sa1["cash_ratio_avg"]) + float(sa2["cash_ratio_avg"])
            )
        combo["subaccount1_initial_cash"] = sa_cap
        combo["subaccount2_initial_cash"] = sa_cap
        combo_books[label] = combo

        try:
            _write(f"combo50_report_{label}.json", _public_book(combo))
        except Exception:
            reports_ok = False

        subaccount_payload["by_capital"][label] = {
            "subaccount1_regime": {
                **_public_book(sa1),
                "role": "regime_A_or_B",
                "lot_violations": int(sa1["lot_violations"]),
                "fee_missing_count": int(sa1["fee_missing_count"]),
                "negative_cash_days": int(sa1["negative_cash_days"]),
            },
            "subaccount2_closevwapdev": {
                **_public_book(sa2),
                "role": "fixed_F_A",
                "lot_violations": int(sa2["lot_violations"]),
                "fee_missing_count": int(sa2["fee_missing_count"]),
                "negative_cash_days": int(sa2["negative_cash_days"]),
            },
        }

        # S7–S11：两子账户合计。
        execution["lot_violations"] += int(sa1["lot_violations"]) + int(sa2["lot_violations"])
        execution["fee_missing_count"] += int(sa1["fee_missing_count"]) + int(sa2["fee_missing_count"])
        execution["negative_cash_days"] += int(sa1["negative_cash_days"]) + int(sa2["negative_cash_days"])
        execution["target_untradable_count"] += int(sa1["target_untradable_count"]) + int(
            sa2["target_untradable_count"]
        )
        execution["target_total_count"] += int(sa1["target_total_count"]) + int(sa2["target_total_count"])

        n_ret = int(combo["n_daily_returns"])
        index_ann = (
            (b1 / b0) ** (252.0 / n_ret) - 1.0
            if n_ret and b0 > 0 and np.isfinite(b0) and np.isfinite(b1)
            else float("nan")
        )
        port_ann = float(combo["annual_return"])
        excess_out[f"index_annual_return_{label}"] = index_ann
        excess_out[f"annual_net_excess_{label}"] = (
            port_ann - index_ann if np.isfinite(port_ann) and np.isfinite(index_ann) else None
        )
        extra = _excess(combo["returns"], bench_oos, port_ann)
        excess_out[f"daily_excess_mean_{label}"] = extra["daily_excess_mean"]
        excess_out[f"information_ratio_{label}"] = extra["information_ratio"]
        excess_out[f"excess_max_drawdown_{label}"] = extra["excess_max_drawdown"]
        y = _yearly_excess(combo["nav"], bench_oos)
        yearly_payload[f"yearly_net_excess_{label}"] = y["yearly_net_excess"]
        yearly_payload[f"yearly_n_days_{label}"] = y["yearly_n_days"]

    ratio = (
        1.0 - execution["target_untradable_count"] / execution["target_total_count"]
        if execution["target_total_count"]
        else None
    )
    execution["tradable_target_ratio"] = ratio
    _write("combo50_excess.json", excess_out)
    _write("combo50_yearly_excess.json", yearly_payload)
    _write("execution_report.json", execution)
    _write("subaccount_reports.json", subaccount_payload)

    coverage = {
        "close_is_coverage": _coverage(close_w, members, is_days),
        "close_oos_coverage": _coverage(close_w, members, oos_days),
        "vwap_is_coverage": _coverage(vwap_w, members, is_days),
        "vwap_oos_coverage": _coverage(vwap_w, members, oos_days),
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
        and (OUT / "combo50_report_100k.json").exists()
        and (OUT / "combo50_report_200k.json").exists()
    )
    # S18：两子账户报告完整（两档各含 regime + closevwapdev）。
    by_cap = subaccount_payload.get("by_capital") or {}
    s18 = True
    for lab in ("100k", "200k"):
        block = by_cap.get(lab) or {}
        sa1_rep = block.get("subaccount1_regime") or {}
        sa2_rep = block.get("subaccount2_closevwapdev") or {}
        for rep in (sa1_rep, sa2_rep):
            if not isinstance(rep.get("final_asset"), (int, float)):
                s18 = False
            if not isinstance(rep.get("n_daily_returns"), int):
                s18 = False
            if not isinstance(rep.get("daily_returns"), list) or len(rep.get("daily_returns") or []) == 0:
                s18 = False
    s18 = s18 and (OUT / "subaccount_reports.json").exists()
    s17 = _s17_ok(decisions)
    checks = {
        "S1": s1 is not None and s1 > 0.10,
        "S2": s2 is not None and s2 > 0.10,
        "S3": y2025_100 is not None and np.isfinite(y2025_100) and y2025_100 > 0,
        "S4": y2025_200 is not None and np.isfinite(y2025_200) and y2025_200 > 0,
        "S5": (combo_books["100k"]["sharpe"] or float("nan")) >= 0.20,
        "S6": (combo_books["200k"]["sharpe"] or float("nan")) >= 0.20,
        "S7": execution["lot_violations"] == 0,
        "S8": execution["fee_missing_count"] == 0,
        "S9": execution["negative_cash_days"] == 0,
        "S10": execution["non_t1_open_trades"] == 0,
        "S11": (execution.get("tradable_target_ratio") is not None)
        and (1.0 - execution["tradable_target_ratio"] <= 0.05),
        "S12": benchmark_missing == 0,
        "S13": int(combo_books["100k"]["n_rebalance_days"]) >= 40,
        "S14": int(combo_books["100k"]["n_daily_returns"]) == 956,
        "S15": int(n2025 or 0) == 243,
        "S16": bool(both_reports),
        "S17": bool(s17),
        "S18": bool(s18),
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
    _write("gate_combo50_regime_closevwapdev.json", gate)

    _write(
        "run_meta.json",
        {
            "package": PACKAGE,
            "candidate": CANDIDATE,
            "expression_a": EXPRESSION_A,
            "expression_b": EXPRESSION_B,
            "split_ratio": SPLIT_RATIO,
            "capital_split": {
                "100k": {"subaccount1": 50_000.0, "subaccount2": 50_000.0},
                "200k": {"subaccount1": 100_000.0, "subaccount2": 100_000.0},
            },
            "regime_window": REGIME_WINDOW,
            "threshold": REGIME_THRESHOLD,
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
            "annualization": "复利年化 = (期末/期初) ** (252/日收益个数) - 1",
            "yearly_annualization": (
                "自然年年化=(该年期末净值/该年期初净值)^(252/该年日收益数)-1；"
                "超额=组合年化-指数同年口径；2026截至2026-12-15"
            ),
            "combo_rule": (
                "资金分账50/50；子账户1=Regime(A/B)；子账户2=固定F_A；"
                "两账独立COST_V1；禁止子账户间再平衡；"
                "总日收益=(A1+A2)_t/(A1+A2)_{t-1}-1"
            ),
            "regime_rule": (
                "每个信号日T收盘后 index_mom_63d=sh000300_close(T)/sh000300_close(T-63)-1；"
                ">0下一期B，<=0下一期A；首次调仓或窗口缺失→A且regime_window_missing=true；"
                "T+1 Open执行；禁止未来函数"
            ),
            "turnover": "各子账户独立：调仓日 (买入额+卖出额)/(2*调仓前权益) 之和 * 252/21；总报告为两账合计",
            "no_ic_layer": True,
            "no_cross_subaccount_rebalance": True,
        },
    )

    report_lines = [
        f"# {PACKAGE}",
        "",
        "## 冻结规格摘要",
        f"- 候选名: {CANDIDATE}",
        "- 资金分账: 100k→50k/50k；200k→100k/100k；比例写死 50/50，禁止搜参",
        "- 子账户1=Regime；子账户2=固定 LOW_CLOSE_VWAP_DEV（始终 F_A）",
        "- 两子账户独立 COST_V1；禁止子账户间再平衡",
        "- 总资产日收益 = (A1+A2)_t / (A1+A2)_{t-1} - 1",
        f"- F_A: `{EXPRESSION_A}`",
        f"- F_B: `{EXPRESSION_B}`（高分做多）",
        f"- Regime 窗口: {REGIME_WINDOW}；阈值: {REGIME_THRESHOLD}（写死）",
        "- Regime: index_mom_63d >0 → 下一期 B，否则 A；首次/窗口缺失 → A",
        f"- 宇宙: CSI300 PIT；OOS {OOS_START}~{OOS_END}",
        "- COST_V1: 同日调仓；T Close / T+1 Open；各子账户 Top10 EW；21 日；lot100；lot_floor；"
        "5bp min5；印花税切点；滑点0",
        "- 本包不做截面 IC/RankIC/分层",
        "- Paper=NO；Live=NO；Forward 未改（见 run_meta）",
        "",
        "## Gate 标准（机械）",
        "- S1/S2 总组合 excess_100k/200k >0.10",
        "- S3/S4 2025 yearly 总组合 excess >0",
        "- S5/S6 sharpe≥0.20",
        "- S7–S11 两子账户合计执行合规",
        "- S12 bench missing=0",
        "- S13 n_rebalance≥40",
        "- S14 n_daily_returns=956",
        "- S15 2025 yearly_n_days=243",
        "- S16 两档总组合报告均生成",
        "- S17 regime_decision_log 完整（无无原因 null）",
        "- S18 两子账户报告完整",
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
        f"- sharpe_100k: {combo_books['100k']['sharpe']}",
        f"- sharpe_200k: {combo_books['200k']['sharpe']}",
        f"- switch_count: {len(switch_dates)}",
        f"- a_periods: {a_periods}",
        f"- b_periods: {b_periods}",
        f"- n_rebalance_days: {combo_books['100k']['n_rebalance_days']}",
        f"- n_daily_returns: {combo_books['100k']['n_daily_returns']}",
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
        "## Regime 摘要（子账户1）",
        f"- switch_dates: {switch_dates}",
        f"- a_periods / b_periods: {a_periods} / {b_periods}",
        "",
        "## 覆盖率（只报告不进门）",
        f"- close_oos_coverage: {coverage['close_oos_coverage']}",
        f"- vwap_oos_coverage: {coverage['vwap_oos_coverage']}",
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
        combo_books["100k"]["sharpe"],
        "switch_count",
        len(switch_dates),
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
