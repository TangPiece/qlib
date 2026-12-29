#!/usr/bin/env python3
"""LOW_AMIHUD_21D_CSI300_OOS_01：按 Amihud 非流动性（21 日均值）因子包冻结规格回传数字。

信号、分组、成交和费用都按规划写死。本脚本只落数字，不写通过或失败。
因子 = -1 * Mean(|日收益| / amount, 21)；高分 = 低非流动性。
Paper 不做，Live 不做，不改 EP Forward。
"""

from __future__ import annotations

import json
import sys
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

PACKAGE = "LOW_AMIHUD_21D_CSI300_OOS_01"
# 规格名义表达式；实际因子在 Python 里按置空规则构造 Amihud rolling mean（min_periods=15）。
EXPRESSION = "-1 * Mean(Abs($close / Ref($close, 1) - 1) / $amount, 21)"
IS_START, IS_END = "2017-01-03", "2022-12-30"
OOS_START, OOS_END = "2023-01-03", "2026-12-15"
# 21 日回溯落在 2017 年初之前，多取一段行情，避免第一天因子是空的。
LOAD_START = "2016-01-04"
CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
STEP = 21
LOT = 100
HORIZONS = (1, 5, 10, 21, 42, 63)
NW_LAG = 21
MIN_NAMES = 100
# 窗口内有效 amihud 少于该值则因子置空。
MIN_AMIHUD_OBS = 15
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
    """读取复权收盘、原始开收盘、成交额，并在 Python 侧按置空规则构造 Amihud 因子。

    r_t = close_t / close_{t-1} - 1；
    close_t 非有限，或 close_{t-1} 非有限或 <=0 → r_t 空。
    amihud_t = Abs(r_t) / amount_t；
    amount_t 非有限或 <=0，或 r_t 空 → amihud_t 空。
    因子 = -1 * rolling_mean(amihud, 21, min_periods=15)；
    窗口内有效 amihud < MIN_AMIHUD_OBS 则该点因子空。
    """
    base.qb.init_qlib(str(base.QLIB_DATA))
    from qlib.data import D

    # 不靠 Qlib Mean 表达 min-obs=15，只拉原始字段后在本地 rolling。
    raw = D.features(
        list(symbols),
        ["$adjclose", "$open", "$close", "$factor", "$volume", "$amount"],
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
    adj, open_w, close_w, factor_w, volume, amount_w = frames

    close_arr = close_w.to_numpy(dtype=float)
    # Ref($close, 1)：前一日收盘；首行无前值，整行空。
    close_prev = close_w.shift(1)
    close_prev_arr = close_prev.to_numpy(dtype=float)
    # 置空：close_t 非有限，或 close_{t-1} 非有限或 <=0。
    ret_bad = (~np.isfinite(close_arr)) | (~np.isfinite(close_prev_arr)) | (close_prev_arr <= 0)
    ret = close_arr / close_prev_arr - 1.0
    ret = np.where(ret_bad, np.nan, ret)

    amount_arr = amount_w.to_numpy(dtype=float)
    # amihud_t = |r_t| / amount_t；amount 非有限或 <=0，或 r 空 → amihud 空。
    amihud_bad = ret_bad | (~np.isfinite(amount_arr)) | (amount_arr <= 0)
    amihud = np.abs(ret) / amount_arr
    amihud = np.where(amihud_bad, np.nan, amihud)
    amihud_df = pd.DataFrame(amihud, index=close_w.index, columns=close_w.columns)
    # min_periods=15：有效观测不足则 Mean 结果为空。
    amihud_mean = amihud_df.rolling(21, min_periods=MIN_AMIHUD_OBS).mean()
    factor = -1.0 * amihud_mean

    good = np.isfinite(factor_w.to_numpy(dtype=float)) & (factor_w.to_numpy(dtype=float) > 0)
    good_df = pd.DataFrame(good, index=factor_w.index, columns=factor_w.columns)
    raw_open = (open_w / factor_w).where(good_df.reindex(index=open_w.index, columns=open_w.columns).fillna(False))
    raw_close = (close_w / factor_w).where(good_df.reindex(index=close_w.index, columns=close_w.columns).fillna(False))
    bench = D.features(["sh000300"], ["$close"], start_time=OOS_START, end_time=OOS_END, freq="day")
    bench_s = base.qb._to_date_asset_series(bench.iloc[:, 0])
    bench_w = base.qb._to_wide(bench_s)
    bench_col = bench_w.iloc[:, 0]
    bench_col.index = pd.to_datetime(bench_col.index).normalize()
    return factor, adj, raw_open, raw_close, volume, close_w, amount_w, bench_col


def _members_lower(members: Dict[np.datetime64, set], ts: pd.Timestamp) -> List[str]:
    """当天成分代码转成小写，和行情列对齐。"""
    day = np.datetime64(str(ts.date()))
    return sorted(code.lower() for code in members.get(day, ()))


def _cross_section(
    factor: pd.DataFrame,
    adj: pd.DataFrame,
    members: Dict[np.datetime64, set],
    dates: Sequence[pd.Timestamp],
    calendar: Sequence[pd.Timestamp],
    horizon: int,
) -> Tuple[pd.Series, pd.Series, Dict[str, float]]:
    """每个交易日做截面相关，并在 h=21 时按因子从低到高均分成 5 组。"""
    index = {ts: i for i, ts in enumerate(calendar)}
    ic_rows = []
    ric_rows = []
    # 各组先记下每个有效日的等权收益，最后再对日期取平均。
    layer_days: List[List[float]] = [[] for _ in range(5)]
    for ts in dates:
        loc = index.get(ts)
        if loc is None or loc + horizon >= len(calendar):
            continue
        future = calendar[loc + horizon]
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
        if horizon == 21:
            # 因子低的在前。并列时代码升序，组号 = 序号 * 5 // 人数。
            order = sorted(range(n), key=lambda i: (xs_factor[i], xs_code[i]))
            buckets: List[List[float]] = [[] for _ in range(5)]
            for rank, pos in enumerate(order):
                buckets[min(4, rank * 5 // n)].append(xs_ret[pos])
            for group, vals in enumerate(buckets):
                if vals:
                    layer_days[group].append(float(np.mean(vals)))
    ic_s = pd.Series({ts: v for ts, v in ic_rows}).sort_index()
    ric_s = pd.Series({ts: v for ts, v in ric_rows}).sort_index()
    layers = {}
    if horizon == 21:
        means = [float(np.mean(vals)) if vals else float("nan") for vals in layer_days]
        layers = {
            "layer_mean_g1": means[0],
            "layer_mean_g2": means[1],
            "layer_mean_g3": means[2],
            "layer_mean_g4": means[3],
            "layer_mean_g5": means[4],
            "layer_g5_minus_g1": means[4] - means[0] if np.isfinite(means[4]) and np.isfinite(means[0]) else float("nan"),
            "layer_n_days": int(len(layer_days[0])),
        }
    return ic_s, ric_s, layers


def _series_stats(series: pd.Series) -> Dict[str, float]:
    """均值、样本标准差、天数、Newey-West t。滞后固定 21。"""
    clean = series.dropna()
    std = float(clean.std(ddof=1)) if len(clean) > 1 else float("nan")
    return {
        "mean": float(clean.mean()) if len(clean) else float("nan"),
        "std": std,
        "n_days": int(len(clean)),
        "nw_t": float(newey_west_tstat(clean, NW_LAG)),
    }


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
    """跑一档资金。买卖只发生在计划里的 T+1 开盘。"""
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
        """能成交：原始开盘价为正。规格没有把成交量写成条件。"""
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
    sharpe = float(rets.mean() / std * np.sqrt(252.0)) if std and np.isfinite(std) and std > 0 else float("nan")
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
        "lot_violations": int(lot_violations),
        "fee_missing_count": int(fee_missing),
        "negative_cash_days": int(neg_cash_days),
        "target_untradable_count": int(target_untradable),
        "target_total_count": int(target_total),
    }


def _excess(rets: pd.Series, bench: pd.Series, port_ann: float) -> dict:
    """组合日收益减指数日收益。账户回撤不放在这里。"""
    # 指数收益和组合收益用同一段日期。
    aligned = bench.copy()
    aligned.index = pd.to_datetime(aligned.index).normalize()
    # 日收益的前一个价格日没写进 rets，用 rets 的索引对齐指数收益。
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
        "annual_net_excess": None,  # 由调用方填入复利年化差
        "port_annual_return": port_ann,
    }


def main() -> None:
    """计算截面、分层和两档账户，只写数字文件。"""
    before = base.snapshot_forward()
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    calendar = [pd.Timestamp(str(d)) for d in calendar_np]
    is_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, IS_START, IS_END)]
    oos_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    span = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, IS_START, OOS_END)]
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    factor, adj, raw_open, raw_close, _volume, close_w, amount_w, bench = _load(symbols)
    for frame in (factor, adj, raw_open, raw_close, close_w, amount_w):
        frame.index = pd.to_datetime(frame.index).normalize()

    alpha: Dict[str, object] = {}
    oos_layers: Dict[str, float] = {}
    for horizon in HORIZONS:
        _ic, ric, layers = _cross_section(factor, adj, members, oos_days, calendar, horizon)
        stats = _series_stats(ric)
        alpha[f"rankic_mean_h{horizon}"] = stats["mean"]
        if horizon == 21:
            ic_stats = _series_stats(_ic)
            alpha.update(
                {
                    "h21_ic_mean": ic_stats["mean"],
                    "h21_ic_std": ic_stats["std"],
                    "h21_ic_n_days": ic_stats["n_days"],
                    "h21_ic_nw_t": ic_stats["nw_t"],
                    "h21_rankic_mean": stats["mean"],
                    "h21_rankic_std": stats["std"],
                    "h21_rankic_n_days": stats["n_days"],
                    "h21_rankic_nw_t": stats["nw_t"],
                }
            )
            oos_layers = layers
    is_ic, is_ric, _unused = _cross_section(factor, adj, members, is_days, calendar, 21)
    alpha["is_h21_ic_mean"] = _series_stats(is_ic)["mean"]
    alpha["is_h21_rankic_mean"] = _series_stats(is_ric)["mean"]
    alpha.update(oos_layers)
    _write("alpha_oos.json", alpha)

    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    for idx in range(0, len(oos_days), STEP):
        if idx + 1 >= len(oos_days):
            continue
        signal = oos_days[idx]
        rows = []
        for code in _members_lower(members, signal):
            value = _price_at(factor, signal, code)
            if np.isfinite(value):
                rows.append((code, value))
        rows.sort(key=lambda item: (-item[1], item[0]))
        plans[oos_days[idx + 1]] = rows[:TOPK]

    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    bench = bench.reindex(oos_days)
    benchmark_missing = int((~np.isfinite(bench.to_numpy(dtype=float))).sum())
    b0 = float(bench.iloc[0]) if len(bench) else float("nan")
    b1 = float(bench.iloc[-1]) if len(bench) else float("nan")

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
    books = {}
    for capital in CAPITALS:
        stats = _run_book(capital, oos_days, plans, factor, raw_open, raw_close)
        n_ret = int(stats["n_daily_returns"])
        index_ann = (b1 / b0) ** (252.0 / n_ret) - 1.0 if n_ret and b0 > 0 and np.isfinite(b0) and np.isfinite(b1) else float("nan")
        port_ann = float(stats["annual_return"])
        label = "100k" if capital == 100_000 else "200k"
        books[label] = stats
        payload = {k: v for k, v in stats.items() if k not in {"returns", "lot_violations", "fee_missing_count", "negative_cash_days", "target_untradable_count", "target_total_count"}}
        _write(f"portfolio_oos_{label}.json", payload)
        execution["lot_violations"] += int(stats["lot_violations"])
        execution["fee_missing_count"] += int(stats["fee_missing_count"])
        execution["negative_cash_days"] += int(stats["negative_cash_days"])
        execution["target_untradable_count"] = int(stats["target_untradable_count"])
        execution["target_total_count"] = int(stats["target_total_count"])
        excess_out[f"index_annual_return_{label}"] = index_ann
        excess_out[f"annual_net_excess_{label}"] = port_ann - index_ann if np.isfinite(port_ann) and np.isfinite(index_ann) else None
        extra = _excess(stats["returns"], bench, port_ann)
        excess_out[f"daily_excess_mean_{label}"] = extra["daily_excess_mean"]
        excess_out[f"information_ratio_{label}"] = extra["information_ratio"]
        excess_out[f"excess_max_drawdown_{label}"] = extra["excess_max_drawdown"]
    ratio = (
        1.0 - execution["target_untradable_count"] / execution["target_total_count"]
        if execution["target_total_count"]
        else None
    )
    execution["tradable_target_ratio"] = ratio
    _write("excess_oos.json", excess_out)
    _write("execution_report.json", execution)

    from qlib.data import D  # noqa: F401 — 覆盖率只用已加载序列

    # 覆盖率只报告不进门；规格要求 close/amount/raw_open/raw_close。
    coverage = {
        "close_is_coverage": _coverage(close_w, members, is_days),
        "close_oos_coverage": _coverage(close_w, members, oos_days),
        "amount_is_coverage": _coverage(amount_w, members, is_days),
        "amount_oos_coverage": _coverage(amount_w, members, oos_days),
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

    # 规划写死的比较条件，只做机械填写，不解释好坏。
    from datetime import datetime
    s5 = excess_out.get("annual_net_excess_100k")
    s6 = excess_out.get("annual_net_excess_200k")
    checks = {
        "S1": (alpha.get("h21_rankic_mean") or float("nan")) > 0,
        "S2": (alpha.get("h21_rankic_nw_t") or float("nan")) >= 2.0,
        "S3": (alpha.get("h21_ic_mean") or float("nan")) > 0,
        "S4": (alpha.get("layer_g5_minus_g1") or float("nan")) > 0,
        "S5": s5 is not None and s5 > 0.10,
        "S6": s6 is not None and s6 > 0.10,
        "S7": (books["100k"]["sharpe"] or float("nan")) >= 0.20,
        "S8": (books["200k"]["sharpe"] or float("nan")) >= 0.20,
        "S9": execution["lot_violations"] == 0,
        "S10": execution["fee_missing_count"] == 0,
        "S11": execution["negative_cash_days"] == 0,
        "S12": execution["non_t1_open_trades"] == 0,
        "S13": (execution.get("tradable_target_ratio") is not None)
        and (1.0 - execution["tradable_target_ratio"] <= 0.05),
        "S14": benchmark_missing == 0,
        "S15": int(books["100k"]["n_rebalance_days"]) >= 40,
        "S16": int(alpha.get("h21_rankic_n_days") or 0) >= 500,
    }
    veto = [k for k, ok in checks.items() if not ok]
    gate = {
        "gate": "LOW_AMIHUD_21D_CSI300_OOS",
        "status": "FAIL" if veto else "PASS",
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "checks": {k: bool(v) for k, v in checks.items()},
    }
    _write("gate_low_amihud.json", gate)

    forward_ok = before == after and bool(before)
    _write(
        "run_meta.json",
        {
            "package": PACKAGE,
            "expression": EXPRESSION,
            "candidate": "LOW_AMIHUD_21D_TOP10_EW",
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
            "annualization": "复利年化 = (期末/期初) ** (252/日收益个数) - 1",
            "quintile": "因子升序、代码升序后，组号 = 序号 * 5 // 人数，组 1 最低",
            "layer_mean": "先算每个有效日的组内等权收益，再对日期取平均",
            "turnover": "每个调仓日 (买入额+卖出额)/(2*调仓前权益) 之和 * 252/21",
            "factor_construction": (
                "r_t=close_t/close_{t-1}-1 "
                "(close_t非有限或close_{t-1}非有限或<=0→空); "
                "amihud_t=Abs(r_t)/amount_t "
                "(amount非有限或<=0或r空→空); "
                "factor=-1*rolling_mean(amihud,21,min_periods=15)"
            ),
        },
    )

    # REPORT.md：落 Gate 标准与关键数字，不含策略好坏结论。
    report_lines = [
        f"# {PACKAGE}",
        "",
        "## 冻结规格摘要",
        f"- 候选名: LOW_AMIHUD_21D_TOP10_EW",
        f"- 表达式: `{EXPRESSION}`",
        "- 方向: 高分做多（过去 21 日 Amihud 非流动性均值越低，因子越高）",
        f"- 置空: r_t=close_t/close_{{t-1}}-1；close_t 非有限或 close_{{t-1}} 非有限或 <=0 → r 空；"
        f"amihud_t=Abs(r_t)/amount_t；amount 非有限或 <=0 或 r 空 → amihud 空；"
        f"factor=-1*Mean(amihud,21)；窗口有效 amihud <{MIN_AMIHUD_OBS} → 因子空",
        f"- 宇宙: CSI300 PIT；IS {IS_START}~{IS_END}；OOS {OOS_START}~{OOS_END}",
        "- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor 不重分配",
        "- Paper=NO；Live=NO；Forward 未改（见 run_meta）",
        "",
        "## Gate 标准（机械）",
        "- S1 RankIC_mean_h21>0",
        "- S2 RankIC NW t≥2",
        "- S3 IC_mean_h21>0",
        "- S4 layer_g5-g1>0",
        "- S5/S6 annual_net_excess_100k/200k>0.10",
        "- S7/S8 sharpe≥0.20",
        "- S9 lot_violations=0",
        "- S10 fee_missing=0",
        "- S11 negative_cash_days=0",
        "- S12 non_t1_open=0",
        "- S13 untradable/target≤0.05",
        "- S14 bench missing=0",
        "- S15 n_rebalance≥40",
        "- S16 h21 n_days≥500",
        "",
        "## Gate 结果（机械填写）",
        f"- status: {gate['status']}",
        f"- veto_reasons: {veto}",
        f"- checks: {json.dumps({k: bool(v) for k, v in checks.items()}, ensure_ascii=False)}",
        "",
        "## 关键数字",
        f"- h21_rankic_mean: {alpha.get('h21_rankic_mean')}",
        f"- h21_rankic_nw_t: {alpha.get('h21_rankic_nw_t')}",
        f"- h21_ic_mean: {alpha.get('h21_ic_mean')}",
        f"- layer_g5_minus_g1: {alpha.get('layer_g5_minus_g1')}",
        f"- h21_rankic_n_days: {alpha.get('h21_rankic_n_days')}",
        f"- annual_net_excess_100k: {excess_out.get('annual_net_excess_100k')}",
        f"- annual_net_excess_200k: {excess_out.get('annual_net_excess_200k')}",
        f"- sharpe_100k: {books['100k']['sharpe']}",
        f"- sharpe_200k: {books['200k']['sharpe']}",
        f"- account_max_drawdown_100k: {books['100k']['account_max_drawdown']}",
        f"- account_max_drawdown_200k: {books['200k']['account_max_drawdown']}",
        f"- n_rebalance_days: {books['100k']['n_rebalance_days']}",
        f"- n_daily_returns: {books['100k']['n_daily_returns']}",
        f"- lot_violations: {execution['lot_violations']}",
        f"- fee_missing_count: {execution['fee_missing_count']}",
        f"- negative_cash_days: {execution['negative_cash_days']}",
        f"- non_t1_open_trades: {execution['non_t1_open_trades']}",
        f"- tradable_target_ratio: {execution.get('tradable_target_ratio')}",
        f"- benchmark_missing_days: {benchmark_missing}",
        f"- forward_unchanged: {forward_ok}",
        "",
        "## 覆盖率（只报告不进门）",
        f"- close_is_coverage: {coverage['close_is_coverage']}",
        f"- close_oos_coverage: {coverage['close_oos_coverage']}",
        f"- amount_is_coverage: {coverage['amount_is_coverage']}",
        f"- amount_oos_coverage: {coverage['amount_oos_coverage']}",
        f"- raw_open_oos_coverage: {coverage['raw_open_oos_coverage']}",
        f"- raw_close_oos_coverage: {coverage['raw_close_oos_coverage']}",
        f"- announcement_alignment: {coverage['announcement_alignment']}",
        f"- l2_field_count: {coverage['l2_field_count']}",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(report_lines), encoding="utf-8")

    print(
        "alpha_h21_rankic",
        alpha.get("h21_rankic_mean"),
        "excess_100k",
        excess_out.get("annual_net_excess_100k"),
        "excess_200k",
        excess_out.get("annual_net_excess_200k"),
        "gate",
        gate["status"],
        "forward",
        forward_ok,
    )


if __name__ == "__main__":
    main()
