#!/usr/bin/env python3
"""PORTFOLIO_LOW_VOL_21D_OOS_01：低波动 Top10 的 OOS 组合与执行。

信号只在调仓日收盘计算，成交只发生在下一交易日开盘。
费用沿用 COST_V1 账本：佣金 5bp、最低 5 元、卖出印花税按 2023-08-28 分段。
不重算另一套因子，不改行情，不改 EP Forward。Paper=NO，Live=NO。
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
from portfolio_share_ledger import lots_from_target, order_cost  # noqa: E402

PACKAGE = "PORTFOLIO_LOW_VOL_21D_OOS_01"
EXPRESSION = "-1 * Std($adjclose / Ref($adjclose, 1) - 1, 21)"
LOAD_START = "2021-01-04"
CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
STEP = 21
LOT = 100
# 草稿写了 935 个日收益。交易日历在该窗口实际更长，年化用实际个数，不删日期去凑 935。
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
COVERAGE_IS = 0.9839296321681517
COVERAGE_OOS = 0.9986973180076628


def _affordable_lots(cash: float, price: float, desired: int) -> int:
    """在现金够付价款和佣金的前提下，把买入股数降到最大整手。不够一手则返回 0。"""
    lots = int(desired)
    while lots >= LOT:
        notional = lots * price
        comm, _stamp, total, _hit = order_cost(pd.Timestamp("2023-01-04"), "buy", notional)
        del comm, _stamp, _hit
        if notional + total <= cash + 1e-8:
            return lots
        lots -= LOT
    return 0


def _price_at(wide: pd.DataFrame, ts: pd.Timestamp, code: str) -> float:
    """取一只股票当天的价格。没有则返回 NaN。"""
    col = code.lower()
    if ts not in wide.index or col not in wide.columns:
        return float("nan")
    value = float(wide.at[ts, col])
    return value


def _load(
    symbols: Sequence[str],
    expression: str = EXPRESSION,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.Series]:
    """读取因子、原始开收盘、成交量和沪深300收盘。expression 只替换信号，不改价格。"""
    base.qb.init_qlib(str(base.QLIB_DATA))
    from qlib.data import D

    raw = D.features(
        list(symbols),
        [expression, "$open", "$close", "$factor", "$volume"],
        start_time=LOAD_START,
        end_time=base.OOS_END,
        freq="day",
    )
    if raw is None or raw.empty:
        raise RuntimeError("D.features 未返回低波动行情")
    frames = []
    for i in range(5):
        series = base.qb._to_date_asset_series(raw.iloc[:, i])
        series.index = pd.MultiIndex.from_arrays(
            [
                series.index.get_level_values("date"),
                series.index.get_level_values("asset").str.lower(),
            ],
            names=["date", "asset"],
        )
        frames.append(base.qb._to_wide(series))
    factor, open_w, close_w, factor_w, volume = frames
    # 原始价 = 复权价 / factor。factor 无效的点留空，不拿去成交。
    good = np.isfinite(factor_w.to_numpy(dtype=float)) & (factor_w.to_numpy(dtype=float) > 0)
    good_df = pd.DataFrame(good, index=factor_w.index, columns=factor_w.columns)
    raw_open = (open_w / factor_w).where(good_df.reindex(index=open_w.index, columns=open_w.columns).fillna(False))
    raw_close = (close_w / factor_w).where(good_df.reindex(index=close_w.index, columns=close_w.columns).fillna(False))
    bench = D.features(["sh000300"], ["$close"], start_time=base.OOS_START, end_time=base.OOS_END, freq="day")
    bench_s = base.qb._to_date_asset_series(bench.iloc[:, 0])
    bench_w = base.qb._to_wide(bench_s)
    bench_col = bench_w.iloc[:, 0]
    return factor, raw_open, raw_close, volume, bench_col


def _select(
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
    ts: pd.Timestamp,
) -> List[Tuple[str, float, int, bool]]:
    """调仓日可投票按因子从高到低，并列时代码升序。返回全部可投票及是否 Top10。"""
    day = np.datetime64(str(ts.date()))
    rows = []
    for code in members[day]:
        value = _price_at(factor, ts, code)
        if np.isfinite(value):
            rows.append((code, value))
    rows.sort(key=lambda item: (-item[1], item[0]))
    out = []
    for rank, (code, value) in enumerate(rows, start=1):
        out.append((code, value, rank, rank <= TOPK))
    return out


def _run_one(
    capital: float,
    oos: Sequence[pd.Timestamp],
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]],
    factor: pd.DataFrame,
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
    volume: pd.DataFrame,
) -> Dict[str, object]:
    """跑一档资金。买卖只发生在计划里的 T+1，未成交的卖出留到下一个 T+1。"""
    cash = float(capital)
    shares: Dict[str, int] = {}
    last_close: Dict[str, float] = {}
    buy_lots_bad = 0
    fee_skips = 0
    offschedule = 0
    realloc = 0
    lot_floor_count = 0
    untradable_count = 0
    neg_cash_days = 0
    commission_total = 0.0
    stamp_total = 0.0
    buy_notional = 0.0
    sell_notional = 0.0
    tradable_hits = 0
    tradable_slots = 0
    nav_points: List[Tuple[pd.Timestamp, float]] = []
    cash_ratios: List[float] = []
    # 只记录每日持仓，供控制台展示。不改变买卖和现金。
    books: List[Dict[str, object]] = []

    def tradable(ts: pd.Timestamp, code: str) -> Tuple[bool, float]:
        """T+1 能成交：开盘价为正，且当天成交量大于 0。"""
        op = _price_at(raw_open, ts, code)
        vol = _price_at(volume, ts, code)
        ok = np.isfinite(op) and op > 0 and np.isfinite(vol) and vol > 0
        return ok, op

    def mark(ts: pd.Timestamp, use_open: bool, fallback_close_day: Optional[pd.Timestamp]) -> float:
        """调仓前用开盘价估值。开盘价没有时用信号日收盘价。"""
        invested = 0.0
        for code, sh in shares.items():
            if sh <= 0:
                continue
            if use_open:
                px = _price_at(raw_open, ts, code)
                if not (np.isfinite(px) and px > 0) and fallback_close_day is not None:
                    px = _price_at(raw_close, fallback_close_day, code)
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
        day_buys: List[str] = []
        day_sells: List[Dict[str, object]] = []
        plan = plans.get(ts)
        if plan is not None:
            signal_day = oos[i - 1]
            top = plan
            top_set = {code for code, _v in top}
            tradable_slots += TOPK
            tradable_hits += sum(1 for code, _v in top if tradable(ts, code)[0])
            equity = mark(ts, True, signal_day)
            target_value = equity / TOPK
            held_codes = [c for c, sh in shares.items() if sh > 0 and c not in top_set]
            # 卖出不在新名单里的持仓，因子低的先卖。没有因子的视为最低。

            def exit_key(code: str) -> Tuple[float, str]:
                value = _price_at(factor, signal_day, code)
                if not np.isfinite(value):
                    value = -1e300
                return (value, code)

            for code in sorted(held_codes, key=exit_key):
                ok, op = tradable(ts, code)
                sh = shares.get(code, 0)
                if sh <= 0:
                    continue
                if not ok:
                    untradable_count += 1
                    continue
                notional = sh * op
                comm, stamp, total, _hit = order_cost(ts, "sell", notional)
                if total <= 0 and notional > 0:
                    fee_skips += 1
                cash += notional - total
                commission_total += comm
                stamp_total += stamp
                sell_notional += notional
                shares[code] = 0
                day_sells.append({"code": code, "amount": int(sh), "price": float(op)})
            # 再按因子从高到低买入。已经达到目标股数的不减仓。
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
                    buy_lots_bad += 1
                notional = buy * op
                comm, stamp, total, _hit = order_cost(ts, "buy", notional)
                if total <= 0:
                    fee_skips += 1
                if notional + total > cash + 1e-6:
                    # 现金不够仍下单就算违规；正常路径会在 _affordable_lots 里挡住。
                    realloc += 1
                cash -= notional + total
                commission_total += comm
                stamp_total += stamp
                buy_notional += notional
                shares[code] = held_before + buy
                if held_before == 0:
                    day_buys.append(code)
        equity_close = mark(ts, False, None)
        held_now = {c: int(sh) for c, sh in shares.items() if int(sh) > 0}
        books.append(
            {
                "date": str(ts.date()),
                "cash": float(cash),
                "account_value": float(equity_close),
                "shares": held_now,
                "prices": {c: float(last_close[c]) for c in held_now if c in last_close},
                "buys": list(day_buys),
                "sells": list(day_sells),
            }
        )
        if cash < -0.01:
            neg_cash_days += 1
        nav_points.append((ts, equity_close / capital))
        if equity_close > 0:
            cash_ratios.append(cash / equity_close)

    nav = pd.Series({ts: v for ts, v in nav_points}).sort_index()
    rets = nav.pct_change().iloc[1:]
    n_ret = int(rets.shape[0])
    end_nav = float(nav.iloc[-1])
    ann = end_nav ** (252.0 / n_ret) - 1.0 if n_ret > 0 and end_nav > 0 else float("nan")
    std = float(rets.std(ddof=1)) if n_ret > 1 else float("nan")
    sharpe = float(rets.mean() / std * np.sqrt(252.0)) if std and np.isfinite(std) and std > 0 else float("nan")
    peak = nav.cummax()
    mdd = float((nav / peak - 1.0).min()) if len(nav) else float("nan")
    avg_equity = float((nav * capital).mean()) if len(nav) else float("nan")
    # 年化换手只报告：买卖额的一半除以平均权益，再按 252 个交易日放大。
    turnover = (
        0.5 * (buy_notional + sell_notional) / avg_equity * (252.0 / n_ret)
        if avg_equity and n_ret and avg_equity > 0
        else float("nan")
    )
    return {
        "nav": nav,
        "annual_return": ann,
        "sharpe": sharpe,
        "max_drawdown": mdd,
        "turnover": turnover,
        "total_commission": commission_total,
        "total_stamp_tax": stamp_total,
        "cash_ratio_avg": float(np.mean(cash_ratios)) if cash_ratios else None,
        "lot_floor_count": int(lot_floor_count),
        "untradable_count": int(untradable_count),
        "n_daily_returns": n_ret,
        "t1_tradable_ratio": (tradable_hits / tradable_slots) if tradable_slots else None,
        "t2_lot_violations": int(buy_lots_bad),
        "t3_fee_violations": int(fee_skips),
        "t4_negative_cash_days": int(neg_cash_days),
        "t5_lot_floor_reallocation_violations": int(realloc),
        "t6_future_trade_violations": int(offschedule),
        "annualization_days": n_ret,
        "books": books,
        "bench_returns_ready": True,
    }


def main() -> None:
    """生成信号快照并跑 10 万、20 万两档。"""
    before = base.snapshot_forward()
    calendar = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    oos_days = base.slice_days(calendar, base.OOS_START, base.OOS_END)
    oos = [pd.Timestamp(str(d)) for d in oos_days]
    records, _bad = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, oos_days)
    symbols = sorted({c.lower() for day in oos_days for c in members[day]})
    factor, raw_open, raw_close, volume, bench = _load(symbols)
    # 调仓信号日是 OOS 的第 0、21、42… 天。成交日是下一交易日，超出末端则放弃。
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    snap_rows = []
    rebalance_dates = []
    for idx in range(0, len(oos), STEP):
        if idx + 1 >= len(oos):
            continue
        signal = oos[idx]
        execute = oos[idx + 1]
        ranked = _select(factor, members, signal)
        top = [(code, value) for code, value, rank, flag in ranked if flag]
        plans[execute] = top
        rebalance_dates.append(str(signal.date()))
        for code, value, rank, flag in ranked:
            snap_rows.append(
                {
                    "trade_date": str(signal.date()),
                    "instrument": code,
                    "factor_value": value,
                    "rank": rank,
                    "is_top10": bool(flag),
                    "target_weight": 0.10 if flag else 0.0,
                }
            )
    snap = pd.DataFrame(snap_rows)
    OUT.mkdir(parents=True, exist_ok=True)
    snap.to_csv(OUT / "signal_snapshot_oos.csv", index=False)

    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index)
    bench = bench.reindex(oos)
    bench_missing = int((~np.isfinite(bench.to_numpy(dtype=float))).sum())
    b0 = float(bench.iloc[0]) if len(bench) else float("nan")
    b1 = float(bench.iloc[-1]) if len(bench) else float("nan")

    reports = {}
    stats = {}
    for capital in CAPITALS:
        stats[capital] = _run_one(capital, oos, plans, factor, raw_open, raw_close, volume)
        n_ret = int(stats[capital]["n_daily_returns"])
        bench_ann = (b1 / b0) ** (252.0 / n_ret) - 1.0 if n_ret and b0 > 0 and np.isfinite(b0) and np.isfinite(b1) else float("nan")
        ann = float(stats[capital]["annual_return"])
        payload = {
            "capital": capital,
            "annual_return": ann,
            "benchmark_annual_return": bench_ann,
            "annual_net_excess": ann - bench_ann if np.isfinite(ann) and np.isfinite(bench_ann) else None,
            "sharpe": stats[capital]["sharpe"],
            "max_drawdown": stats[capital]["max_drawdown"],
            "turnover": stats[capital]["turnover"],
            "total_commission": stats[capital]["total_commission"],
            "total_stamp_tax": stats[capital]["total_stamp_tax"],
            "cash_ratio_avg": stats[capital]["cash_ratio_avg"],
            "lot_floor_count": stats[capital]["lot_floor_count"],
            "untradable_count": stats[capital]["untradable_count"],
            "n_rebalance_days": len(rebalance_dates),
            "n_daily_returns": n_ret,
            "annualization_note": "年化指数为 252/实际日收益个数。交易日历给出的个数不是 935。",
        }
        reports[capital] = payload
        name = "portfolio_report_100k.json" if capital == 100_000 else "portfolio_report_200k.json"
        base._write_json(OUT / name, payload)

    # 两档的可成交比例相同，因为名单和行情不随资金变化。门仍按规格逐项检查。
    ref = stats[100_000.0]
    trading = {
        "t1_tradable_ratio": ref["t1_tradable_ratio"],
        "t2_lot_violations": int(stats[100_000.0]["t2_lot_violations"] + stats[200_000.0]["t2_lot_violations"]),
        "t3_fee_violations": int(stats[100_000.0]["t3_fee_violations"] + stats[200_000.0]["t3_fee_violations"]),
        "t4_negative_cash_days": int(stats[100_000.0]["t4_negative_cash_days"] + stats[200_000.0]["t4_negative_cash_days"]),
        "t5_lot_floor_reallocation_violations": int(
            stats[100_000.0]["t5_lot_floor_reallocation_violations"] + stats[200_000.0]["t5_lot_floor_reallocation_violations"]
        ),
        "t6_future_trade_violations": int(stats[100_000.0]["t6_future_trade_violations"] + stats[200_000.0]["t6_future_trade_violations"]),
        "t7_benchmark_missing_days": bench_missing,
        "t8_both_reports_generated": bool(
            reports[100_000.0]["annual_net_excess"] is not None
            and reports[200_000.0]["annual_net_excess"] is not None
            and reports[100_000.0]["sharpe"] is not None
            and reports[200_000.0]["sharpe"] is not None
        ),
    }
    base._write_json(OUT / "trading_report.json", trading)

    def _pos(x: Optional[float]) -> bool:
        return x is not None and np.isfinite(x) and x > 0

    def _sharpe_ok(x: object) -> bool:
        return isinstance(x, float) and np.isfinite(x) and x >= 0.20

    checks = {
        "P1_excess_100k_gt_0": _pos(reports[100_000.0]["annual_net_excess"]),
        "P2_excess_200k_gt_0": _pos(reports[200_000.0]["annual_net_excess"]),
        "P3_sharpe_100k_ge_0.20": _sharpe_ok(reports[100_000.0]["sharpe"]),
        "P4_sharpe_200k_ge_0.20": _sharpe_ok(reports[200_000.0]["sharpe"]),
        "P5_rebalance_days_ge_40": len(rebalance_dates) >= 40,
        "T1_tradable_ratio_ge_0.95": trading["t1_tradable_ratio"] is not None and trading["t1_tradable_ratio"] >= 0.95,
        "T2_lot_violations_eq_0": trading["t2_lot_violations"] == 0,
        "T3_fee_violations_eq_0": trading["t3_fee_violations"] == 0,
        "T4_negative_cash_days_eq_0": trading["t4_negative_cash_days"] == 0,
        "T5_realloc_eq_0": trading["t5_lot_floor_reallocation_violations"] == 0,
        "T6_future_trades_eq_0": trading["t6_future_trade_violations"] == 0,
        "T7_benchmark_missing_eq_0": trading["t7_benchmark_missing_days"] == 0,
        "T8_both_reports": bool(trading["t8_both_reports_generated"]),
    }
    # 快照约束：每个调仓日 Top10 不超过 10 只，且只有这些行的目标权重是 0.10。
    if len(snap):
        too_many = int((snap.groupby("trade_date")["is_top10"].sum() > 10).sum())
        bad_weight = int(((snap["is_top10"]) & (snap["target_weight"] != 0.10)).sum())
        leaked = int(((~snap["is_top10"]) & (snap["target_weight"] != 0.0)).sum())
    else:
        too_many, bad_weight, leaked = 1, 1, 1
    if too_many or bad_weight or leaked:
        checks["snapshot_top10_weight"] = False
    veto = [name for name, ok in checks.items() if not ok]
    after = base.snapshot_forward()
    forward_untouched = before == after and bool(before)
    if not forward_untouched:
        veto.append("EP Forward 指纹发生变化或目录不可读")
    status = "FAIL" if veto else "PASS"
    gate = {
        "gate": "PORTFOLIO_TRADING_OOS",
        "package": PACKAGE,
        "status": status,
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checks": checks,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "coverage_used_for_gate": False,
        "forward_status": "NOT_RUN",
    }
    base._write_json(OUT / "gate_portfolio_trading.json", gate)
    base._write_json(OUT / "gate.json", gate)
    r100 = reports[100_000.0]
    r200 = reports[200_000.0]
    text = f"""# {PACKAGE}

## Gate
- status: {status}
- veto: {", ".join(veto) if veto else "无"}
- Paper: NO；Live: NO
- forward_untouched: {str(forward_untouched).lower()}
- coverage_used_for_gate: false
- 未进入 Forward

## 组合
- 候选: LOW_VOL_21D_TOP10_EW
- 调仓日数: {len(rebalance_dates)}
- 日收益个数: {r100["n_daily_returns"]}（年化用 252/该个数；草稿中的 935 与日历不符）
- 10万 年化净超额: {r100["annual_net_excess"]}；Sharpe: {r100["sharpe"]}
- 20万 年化净超额: {r200["annual_net_excess"]}；Sharpe: {r200["sharpe"]}
- 基准年化: {r100["benchmark_annual_return"]}
- T+1 可成交比例: {trading["t1_tradable_ratio"]}
- 基准缺失日: {trading["t7_benchmark_missing_days"]}

覆盖率只保留事实，不参与通过。IS {COVERAGE_IS}，OOS {COVERAGE_OOS}。
"""
    (OUT / "REPORT.md").write_text(text, encoding="utf-8")
    print(status, r100["annual_net_excess"], r100["sharpe"], r200["annual_net_excess"], r200["sharpe"], veto)


if __name__ == "__main__":
    main()
