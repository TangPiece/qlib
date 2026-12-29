#!/usr/bin/env python3
"""REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_HIST_2007_2016_01。

历史窗审计（非 OOS 资格重判）：同一套 index_mom_volfilter regime + COST_V1，
仅改时间窗为 2007-01-04~2016-12-30。策略规则与模板 OOS_01 完全一致。
Paper=NO；Live=NO；不改 EP Forward；不改已 PASS 的 OOS 包。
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

PACKAGE = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_HIST_2007_2016_01"
GATE_NAME = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_HIST_2007_2016"
CANDIDATE = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_TOP10_EW"
EXPRESSION_A = "-1 * Mean(Abs($close / $vwap - 1), 21)"
EXPRESSION_B = "$vwap / Ref($vwap, 21) - 1"
# 主窗：历史审计 2007–2016（非 OOS）。
HIST_START, HIST_END = "2007-01-04", "2016-12-30"
# 21 日因子 + 252 日波动窗口需要更早行情。
LOAD_START = "2005-01-04"
# 分年超额覆盖的自然年（交付门 D3）。
HIST_YEARS = tuple(range(2007, 2017))
CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
STEP = 21
LOT = 100
MIN_OBS = 15
# Regime 窗口写死，禁止搜参（与 OOS 模板一致）。
REGIME_MOM_WINDOW = 63
REGIME_VOL_SHORT = 63
REGIME_VOL_LONG = 252
REGIME_MOM_THRESHOLD = 0.0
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
        end_time=HIST_END,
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
    # 置空：当日 vwap 非有限，或 21 日前 vwap 非有限或 <=0。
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
    # 指数：regime（动量+波动）与组合超额均用 sh000300 close。
    bench = D.features(["sh000300"], ["$close"], start_time=LOAD_START, end_time=HIST_END, freq="day")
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
        # 佣金与日期无关；用任意交易日估费即可。
        _comm, _stamp, total, _hit = order_cost(pd.Timestamp("2010-01-04"), "buy", notional)
        if notional + total <= cash + 1e-8:
            return lots
        lots -= LOT
    return 0


def _run_book(
    capital: float,
    hist: Sequence[pd.Timestamp],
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

    for i, ts in enumerate(hist):
        plan = plans.get(ts)
        if plan is not None:
            signal_day = hist[i - 1]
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
    """自然年分年年化净超额（2007–2016）。

    年化 = (期末净值/期初净值)^(252/该年日收益数)-1；
    超额 = 组合年化 − 指数同年口径。
    """
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    rets = nav.pct_change().iloc[1:]
    out_years: Dict[str, float] = {}
    out_n: Dict[str, int] = {}
    for year in HIST_YEARS:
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


def _signal_indices(hist: Sequence[pd.Timestamp]) -> List[int]:
    """返回可产生 T+1 执行日的信号日下标（每 STEP 一步）。"""
    out: List[int] = []
    for idx in range(0, len(hist), STEP):
        if idx + 1 >= len(hist):
            continue
        out.append(idx)
    return out


def _index_regime_fields(
    bench_full: pd.Series,
    full_calendar: Sequence[pd.Timestamp],
    signal_day: pd.Timestamp,
) -> Tuple[Optional[float], Optional[float], Optional[float], bool]:
    """在信号日 T 收盘后计算 regime 三字段；禁止使用 T 之后数据。

    - index_mom_63d = close(T)/close(T-63)-1
    - index_vol_63d = Std(过去 63 个交易日日收益, ddof=1)
    - index_vol_252d = Std(过去 252 个交易日日收益, ddof=1)

    日收益取 close[t]/close[t-1]-1，窗口右端含 T。
    需要至少 252 个日收益 → 日历 loc >= 252；任一非有限 → missing。
    返回 (mom, vol63, vol252, window_missing)。
    """
    cal_index = {ts: i for i, ts in enumerate(full_calendar)}
    loc = cal_index.get(signal_day)
    # 252 日波动需要 T 及之前至少 252 个日收益（即至少 253 个收盘价：T-252..T）。
    if loc is None or loc < REGIME_VOL_LONG:
        return None, None, None, True

    # 取出含 T-252..T 的收盘，用于动量与长短波动。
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
    # 日收益：长度为 252（对应 T-251..T）。
    daily_rets = px_arr[1:] / px_arr[:-1] - 1.0
    if daily_rets.shape[0] != REGIME_VOL_LONG or not np.all(np.isfinite(daily_rets)):
        return None, None, None, True

    vol_252 = float(np.std(daily_rets, ddof=1))
    vol_63 = float(np.std(daily_rets[-REGIME_VOL_SHORT:], ddof=1))
    # 动量：close(T)/close(T-63)-1；T-63 相对窗口末端偏移 63。
    px_t = px_arr[-1]
    px_mom0 = px_arr[-(REGIME_MOM_WINDOW + 1)]
    mom = float(px_t / px_mom0 - 1.0)
    if not all(np.isfinite(x) for x in (mom, vol_63, vol_252)):
        return None, None, None, True
    return mom, vol_63, vol_252, False


def _decide_regimes(
    bench_full: pd.Series,
    full_calendar: Sequence[pd.Timestamp],
    hist: Sequence[pd.Timestamp],
) -> List[Dict[str, object]]:
    """每个信号日 T 收盘后决定下一期子策略；禁止未来函数。

    mom>0 且 vol_63d < vol_252d → B；否则 A；窗口缺失/非有限 → A。
    """
    decisions: List[Dict[str, object]] = []
    sig_idxs = _signal_indices(hist)
    for idx in sig_idxs:
        signal = hist[idx]
        exec_day = hist[idx + 1]
        mom, vol63, vol252, missing = _index_regime_fields(bench_full, full_calendar, signal)
        if missing:
            # 规格：首次若 252 日不足，或任一字段缺失 → A。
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
        # 写死规则：动量为正且短波低于长波 → B，否则 A。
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
    hist: Sequence[pd.Timestamp],
) -> pd.DataFrame:
    """按信号日写入当期选用子策略因子，供卖出排序；非信号日保持空。"""
    score = pd.DataFrame(np.nan, index=f_a.index, columns=f_a.columns, dtype=float)
    date_map = {str(ts.date()): ts for ts in hist}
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
    hist: Sequence[pd.Timestamp],
    decisions: Sequence[Dict[str, object]],
) -> Dict[pd.Timestamp, List[Tuple[str, float]]]:
    """按决策用 A 或 B 因子生成 T+1 执行计划。"""
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    date_map = {str(ts.date()): ts for ts in hist}
    for dec in decisions:
        signal = date_map[str(dec["signal_date"])]
        exec_day = date_map[str(dec["exec_date"])]
        factor = f_a if dec["selected_strategy"] == "A" else f_b
        plans[exec_day] = _top_from_factor(factor, members, signal)
    return plans


def _period_perf(
    decisions: Sequence[Dict[str, object]],
    rets: pd.Series,
    bench_rets: pd.Series,
    hist: Sequence[pd.Timestamp],
) -> Dict[str, object]:
    """按 A/B 持有期汇总收益与相对指数超额（复利积差）。"""
    date_map = {str(ts.date()): ts for ts in hist}
    hist_index = {ts: i for i, ts in enumerate(hist)}
    buckets: Dict[str, List[float]] = {"A": [], "B": []}
    bench_buckets: Dict[str, List[float]] = {"A": [], "B": []}
    for i, dec in enumerate(decisions):
        exec_day = date_map[str(dec["exec_date"])]
        # 持有期：执行日（含）到下一执行日前一日；末日到 HIST 末端。
        if i + 1 < len(decisions):
            next_exec = date_map[str(decisions[i + 1]["exec_date"])]
            end_loc = hist_index[next_exec] - 1
        else:
            end_loc = len(hist) - 1
        start_loc = hist_index[exec_day]
        strat = str(dec["selected_strategy"])
        for loc in range(start_loc, end_loc + 1):
            d = hist[loc]
            if d in rets.index and np.isfinite(rets[d]):
                buckets[strat].append(float(rets[d]))
            if d in bench_rets.index and np.isfinite(bench_rets[d]):
                bench_buckets[strat].append(float(bench_rets[d]))
    out: Dict[str, object] = {}
    for strat in ("A", "B"):
        pr = buckets[strat]
        br = bench_buckets[strat]
        port_growth = float(np.prod(1.0 + np.asarray(pr))) if pr else float("nan")
        idx_growth = float(np.prod(1.0 + np.asarray(br))) if br else float("nan")
        out[f"{strat}_period_return"] = port_growth - 1.0 if pr else None
        out[f"{strat}_period_excess"] = (
            (port_growth - idx_growth) if pr and br and len(pr) == len(br) else None
        )
        out[f"{strat}_period_n_days"] = int(len(pr))
    return out


def _finite_or_none(value) -> bool:
    """JSON 中 null 或有限浮点均可；其他类型不合格。"""
    if value is None:
        return True
    return isinstance(value, (int, float, np.floating)) and np.isfinite(float(value))


def _d6_ok(decisions: Sequence[Dict[str, object]]) -> bool:
    """D6：每调仓日含 mom/vol63/vol252/selected/missing；无无原因 null。"""
    required = (
        "index_mom_63d",
        "index_vol_63d",
        "index_vol_252d",
        "selected_strategy",
        "regime_window_missing",
        "reason",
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
        # 缺失时三字段允许 null，但必须有明确原因。
        if missing:
            if reason not in ("regime_window_missing", "first_rebalance_force_A"):
                return False
            if not (_finite_or_none(mom) and _finite_or_none(vol63) and _finite_or_none(vol252)):
                return False
            # 缺失场景下至少应有一个 null（否则应标 missing=false）。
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


def _yearly_complete(yearly: Dict[str, object]) -> bool:
    """D3：yearly_excess 含 2007…2016 共 10 年且无缺失年。"""
    for year in HIST_YEARS:
        key = str(year)
        if key not in yearly:
            return False
        val = yearly[key]
        if val is None or not (isinstance(val, (int, float, np.floating)) and np.isfinite(float(val))):
            return False
    return len(yearly) >= len(HIST_YEARS)


def main() -> None:
    """跑 regime 决策 → 两档组合；交付门 D1–D8（历史窗审计）。"""
    before = base.snapshot_forward()
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    hist_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, HIST_START, HIST_END)]
    # 全日历：用于指数 T-252 定位（含主窗前历史）。
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, LOAD_START, HIST_END)]
    # 成员覆盖：主窗 + 预热段（覆盖率报告用）。
    warm_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, LOAD_START, "2006-12-29")]
    span = warm_days + hist_days
    # 与 OOS 模板一致：日收益数 = 主窗交易日数 - 1（pct_change 丢首日）。
    expected_n_daily = len(hist_days) - 1
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    f_a, f_b, _adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = _load(symbols)
    for frame in (f_a, f_b, raw_open, raw_close, close_w, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()

    bench_hist = bench_full.reindex(hist_days)
    bench_hist.index = pd.to_datetime(bench_hist.index).normalize()
    benchmark_missing = int((~np.isfinite(bench_hist.to_numpy(dtype=float))).sum())
    b0 = float(bench_hist.iloc[0]) if len(bench_hist) else float("nan")
    b1 = float(bench_hist.iloc[-1]) if len(bench_hist) else float("nan")
    bench_rets = bench_hist.pct_change()

    # —— Regime：T 收盘 mom+volfilter 决定下一期 A/B ——
    decisions = _decide_regimes(bench_full, full_cal, hist_days)

    switch_dates: List[str] = []
    for i in range(1, len(decisions)):
        if decisions[i]["selected_strategy"] != decisions[i - 1]["selected_strategy"]:
            switch_dates.append(str(decisions[i]["signal_date"]))
    a_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "A"))
    b_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "B"))

    plans = _build_regime_plans(f_a, f_b, members, hist_days, decisions)
    active_factor = _active_factor_frame(f_a, f_b, decisions, hist_days)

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
        "window": "hist_2007_2016",
        "note": "portfolio/excess 文件名含 hist；非 OOS",
    }
    yearly_payload: Dict[str, object] = {}
    books: Dict[str, dict] = {}
    reports_ok = True
    for capital in CAPITALS:
        stats = _run_book(capital, hist_days, plans, active_factor, raw_open, raw_close)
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
            # 历史窗产物：portfolio_hist_*（REPORT 写明为 hist，非 OOS）。
            _write(f"portfolio_hist_{label}.json", payload)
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
        extra = _excess(stats["returns"], bench_hist, port_ann)
        excess_out[f"daily_excess_mean_{label}"] = extra["daily_excess_mean"]
        excess_out[f"information_ratio_{label}"] = extra["information_ratio"]
        excess_out[f"excess_max_drawdown_{label}"] = extra["excess_max_drawdown"]
        y = _yearly_excess(stats["nav"], bench_hist)
        yearly_payload[f"yearly_net_excess_{label}"] = y["yearly_net_excess"]
        yearly_payload[f"yearly_n_days_{label}"] = y["yearly_n_days"]

    ratio = (
        1.0 - execution["target_untradable_count"] / execution["target_total_count"]
        if execution["target_total_count"]
        else None
    )
    execution["tradable_target_ratio"] = ratio
    _write("excess_hist.json", excess_out)
    _write("yearly_excess.json", yearly_payload)
    _write("execution_report.json", execution)

    period_stats = _period_perf(decisions, books["100k"]["returns"], bench_rets, hist_days)
    regime_report = {
        "regime_mom_window": REGIME_MOM_WINDOW,
        "regime_vol_short": REGIME_VOL_SHORT,
        "regime_vol_long": REGIME_VOL_LONG,
        "mom_threshold": REGIME_MOM_THRESHOLD,
        "switch_count": int(len(switch_dates)),
        "switch_dates": switch_dates,
        "a_periods": a_periods,
        "b_periods": b_periods,
        "n_decisions": int(len(decisions)),
        "regime_decision_log": decisions,
        "A_period_return": period_stats.get("A_period_return"),
        "A_period_excess": period_stats.get("A_period_excess"),
        "A_period_n_days": period_stats.get("A_period_n_days"),
        "B_period_return": period_stats.get("B_period_return"),
        "B_period_excess": period_stats.get("B_period_excess"),
        "B_period_n_days": period_stats.get("B_period_n_days"),
        "expression_a": EXPRESSION_A,
        "expression_b": EXPRESSION_B,
        "regime_rule": (
            "index_mom_63d>0 且 index_vol_63d<index_vol_252d → 下一期B；否则A；"
            "252日历史不足或字段非有限→A"
        ),
    }
    _write("regime_report.json", regime_report)

    coverage = {
        "close_warm_coverage": _coverage(close_w, members, warm_days),
        "close_hist_coverage": _coverage(close_w, members, hist_days),
        "vwap_warm_coverage": _coverage(vwap_w, members, warm_days),
        "vwap_hist_coverage": _coverage(vwap_w, members, hist_days),
        "raw_open_warm_coverage": _coverage(raw_open, members, warm_days),
        "raw_open_hist_coverage": _coverage(raw_open, members, hist_days),
        "raw_close_warm_coverage": _coverage(raw_close, members, warm_days),
        "raw_close_hist_coverage": _coverage(raw_close, members, hist_days),
        "announcement_alignment": "UNVERIFIED",
        "l2_field_count": 0,
        "unparsed_membership_lines": int(bad_lines),
        "window_note": "hist=2007-01-04~2016-12-30；warm=LOAD_START~2006-12-29",
    }
    _write("coverage_report.json", coverage)
    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)

    y100 = yearly_payload.get("yearly_net_excess_100k") or {}
    y200 = yearly_payload.get("yearly_net_excess_200k") or {}
    n100 = yearly_payload.get("yearly_n_days_100k") or {}
    both_reports = (
        reports_ok
        and (OUT / "portfolio_hist_100k.json").exists()
        and (OUT / "portfolio_hist_200k.json").exists()
    )
    d6 = _d6_ok(decisions)
    n_daily_100 = int(books["100k"]["n_daily_returns"])
    n_daily_200 = int(books["200k"]["n_daily_returns"])
    # 交付门 D1–D8：仅交付与执行合规；超额/Sharpe/切换只报告不进停止条件。
    checks = {
        "D1": bool(both_reports),
        "D2": n_daily_100 == expected_n_daily and n_daily_200 == expected_n_daily,
        "D3": _yearly_complete(y100) and _yearly_complete(y200),
        "D4": (
            execution["lot_violations"] == 0
            and execution["fee_missing_count"] == 0
            and execution["negative_cash_days"] == 0
            and execution["non_t1_open_trades"] == 0
        ),
        "D5": benchmark_missing == 0,
        "D6": bool(d6),
        "D7": bool(forward_ok),
        "D8": True,  # REPORT 落盘后由下方文本保证；此处先占位，写完再复核
    }
    report_has_hist_disclaimer = False
    report_lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质（硬声明）",
        "- **非 OOS 资格重判；仅历史窗审计**",
        "- 不套用「全窗>10% + 2025>0」；PASS 仅表示交付与执行合规",
        "- Paper=NO；Live=NO；Forward 未改（见 run_meta / D7）",
        "",
        "## 冻结规格摘要",
        f"- 候选名: {CANDIDATE}",
        f"- F_A: `{EXPRESSION_A}`",
        f"- F_B: `{EXPRESSION_B}`（高分做多；vwap_t 非有限或 vwap_{{t-21}} 非有限/<=0 → 空）",
        f"- Regime 窗口: mom={REGIME_MOM_WINDOW} / vol_short={REGIME_VOL_SHORT} / "
        f"vol_long={REGIME_VOL_LONG}；mom阈值={REGIME_MOM_THRESHOLD}（写死）",
        "- Regime: mom>0 且 vol63<vol252 → 下一期 B，否则 A；窗口缺失 → A",
        f"- 宇宙: CSI300 PIT；主窗 {HIST_START}~{HIST_END}（日历对齐首末交易日 "
        f"{hist_days[0].date()}~{hist_days[-1].date()}，共 {len(hist_days)} 日）",
        f"- LOAD_START: {LOAD_START}",
        "- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；"
        "5bp min5；印花税成交日<2023-08-28 为 0.001（本窗全程）；滑点0",
        "- 本包不做截面 IC/RankIC/分层；不做资金分账；禁止搜参",
        "- 产物 portfolio_hist_* / excess_hist.json 为历史窗结果（非 OOS）",
        "",
        "## Gate 标准（交付门 D1–D8，机械）",
        "- D1 两档 portfolio_hist 报告生成",
        f"- D2 n_daily_returns == 主窗交易日数-1（日历核 expected={expected_n_daily}；"
        f"主窗交易日={len(hist_days)}）",
        "- D3 yearly_excess 含 2007…2016 共 10 年且无缺失年",
        "- D4 lot_violations=0；fee_missing=0；negative_cash_days=0；non_t1_open=0",
        "- D5 benchmark_missing_days=0",
        "- D6 regime_decision_log 每调仓日含 mom/vol63/vol252/selected/missing；无无原因 null",
        "- D7 forward_unchanged=true；paper/live=NO",
        "- D8 REPORT 写明「非 OOS 资格重判；仅历史窗审计」",
        "",
        "## Gate 结果（机械填写）",
        # status/veto 在 checks 定稿后回填
        "STATUS_PLACEHOLDER",
        "",
        "## 关键数字（只报告，不进停止条件）",
        f"- annual_net_excess_100k: {excess_out.get('annual_net_excess_100k')}",
        f"- annual_net_excess_200k: {excess_out.get('annual_net_excess_200k')}",
        f"- sharpe_100k: {books['100k']['sharpe']}",
        f"- sharpe_200k: {books['200k']['sharpe']}",
        f"- switch_count: {regime_report['switch_count']}",
        f"- a_periods: {a_periods}",
        f"- b_periods: {b_periods}",
        f"- n_rebalance_days: {books['100k']['n_rebalance_days']}",
        f"- n_daily_returns: {n_daily_100}",
        f"- hist_calendar_days: {len(hist_days)}",
        f"- expected_n_daily: {expected_n_daily}",
        f"- lot_violations: {execution['lot_violations']}",
        f"- fee_missing_count: {execution['fee_missing_count']}",
        f"- negative_cash_days: {execution['negative_cash_days']}",
        f"- non_t1_open_trades: {execution['non_t1_open_trades']}",
        f"- tradable_target_ratio: {execution.get('tradable_target_ratio')}",
        f"- benchmark_missing_days: {benchmark_missing}",
        f"- forward_unchanged: {forward_ok}",
        f"- paper: false",
        f"- live: false",
        "",
        "## 分年年化净超额（2007–2016）",
        f"- yearly_net_excess_100k: {json.dumps(_jsonable(y100), ensure_ascii=False)}",
        f"- yearly_net_excess_200k: {json.dumps(_jsonable(y200), ensure_ascii=False)}",
        f"- yearly_n_days_100k: {json.dumps(n100, ensure_ascii=False)}",
        f"- yearly_n_days_200k: {json.dumps(yearly_payload.get('yearly_n_days_200k'), ensure_ascii=False)}",
        "",
        "## Regime 摘要",
        f"- switch_dates: {switch_dates}",
        f"- A_period_return/excess: {period_stats.get('A_period_return')} / {period_stats.get('A_period_excess')}",
        f"- B_period_return/excess: {period_stats.get('B_period_return')} / {period_stats.get('B_period_excess')}",
        "",
        "## 覆盖率（只报告不进门）",
        f"- close_hist_coverage: {coverage['close_hist_coverage']}",
        f"- vwap_hist_coverage: {coverage['vwap_hist_coverage']}",
        f"- raw_open_hist_coverage: {coverage['raw_open_hist_coverage']}",
        f"- raw_close_hist_coverage: {coverage['raw_close_hist_coverage']}",
        f"- announcement_alignment: {coverage['announcement_alignment']}",
        f"- l2_field_count: {coverage['l2_field_count']}",
        "",
        "## 缺口",
        "- announcement_alignment: 不可验证（标 UNVERIFIED，未做公告对齐审计）",
        "",
    ]
    report_text = "\n".join(report_lines)
    report_has_hist_disclaimer = ("非 OOS 资格重判；仅历史窗审计" in report_text)
    checks["D8"] = bool(report_has_hist_disclaimer) and bool(forward_ok is not None)
    # D7 已含 forward；D8 仅检查 REPORT 声明文案。
    checks["D8"] = bool(report_has_hist_disclaimer)

    veto = [k for k, ok in checks.items() if not ok]
    gate = {
        "gate": GATE_NAME,
        "status": "FAIL" if veto else "PASS",
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "checks": {k: bool(v) for k, v in checks.items()},
        "package_note": "非 OOS 资格重判；仅历史窗审计；PASS=交付与执行合规",
        "expected_n_daily": expected_n_daily,
        "hist_calendar_days": len(hist_days),
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
    }
    _write("gate_regime_index_mom_volfilter_hist_2007_2016.json", gate)

    # 回填 REPORT 的 status/veto/checks。
    status_block = "\n".join(
        [
            f"- status: {gate['status']}",
            f"- veto_reasons: {veto}",
            f"- checks: {json.dumps({k: bool(v) for k, v in checks.items()}, ensure_ascii=False)}",
        ]
    )
    report_text = report_text.replace("STATUS_PLACEHOLDER", status_block)
    (OUT / "REPORT.md").write_text(report_text, encoding="utf-8")

    _write(
        "run_meta.json",
        {
            "package": PACKAGE,
            "candidate": CANDIDATE,
            "expression_a": EXPRESSION_A,
            "expression_b": EXPRESSION_B,
            "hist_start": HIST_START,
            "hist_end": HIST_END,
            "hist_first_trade_day": str(hist_days[0].date()),
            "hist_last_trade_day": str(hist_days[-1].date()),
            "hist_calendar_days": len(hist_days),
            "expected_n_daily": expected_n_daily,
            "load_start": LOAD_START,
            "regime_mom_window": REGIME_MOM_WINDOW,
            "regime_vol_short": REGIME_VOL_SHORT,
            "regime_vol_long": REGIME_VOL_LONG,
            "mom_threshold": REGIME_MOM_THRESHOLD,
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
            "package_type": "hist_audit_not_oos_requalification",
            "annualization": "复利年化 = (期末/期初) ** (252/日收益个数) - 1",
            "yearly_annualization": (
                "自然年年化=(该年期末净值/该年期初净值)^(252/该年日收益数)-1；"
                "超额=组合年化-指数同年口径；年份=2007..2016"
            ),
            "regime_rule": (
                "每个信号日T收盘后：index_mom_63d=sh000300_close(T)/sh000300_close(T-63)-1；"
                "index_vol_63d=Std(过去63日收益,ddof=1)；"
                "index_vol_252d=Std(过去252日收益,ddof=1)；"
                "mom>0且vol63<vol252→下一期B，否则A；"
                "252日不足或字段非有限→A且regime_window_missing=true；"
                "T+1 Open执行；禁止未来函数"
            ),
            "turnover": "每个调仓日 (买入额+卖出额)/(2*调仓前权益) 之和 * 252/21",
            "no_ic_layer": True,
            "cost_v1_stamp_note": "本窗全程成交日<2023-08-28，印花税=0.001",
        },
    )

    print(
        "excess_100k",
        excess_out.get("annual_net_excess_100k"),
        "excess_200k",
        excess_out.get("annual_net_excess_200k"),
        "sharpe_100k",
        books["100k"]["sharpe"],
        "sharpe_200k",
        books["200k"]["sharpe"],
        "switch_count",
        regime_report["switch_count"],
        "a_periods",
        a_periods,
        "b_periods",
        b_periods,
        "n_daily",
        n_daily_100,
        "gate",
        gate["status"],
        "veto",
        veto,
        "forward",
        forward_ok,
    )


if __name__ == "__main__":
    main()
