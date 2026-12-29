#!/usr/bin/env python3
"""T8：冻结截面评分进入 REGIME_INDEX_MOM_VOLFILTER 切换的确认回测。

不重训评分、不改阈值、不搜参。Paper=NO，Live=NO，不改 Forward。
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
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as reg  # noqa: E402
from portfolio_share_ledger import lots_from_target, order_cost  # noqa: E402

PACKAGE = "REGIME_INDEX_MOM_VOLFILTER_SCORE_SWITCH_T8_v1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
SIGNAL_PANEL = (
    _QLIB_EXAMPLES / "factor_lab_output" / "Stock_CS_Direction_T6_v1" / "frozen_signal_panel.parquet"
)
# 2017 首日需要 252 日指数窗口，LOAD_START 必须早于原包的 2016-01-04。
LOAD_START = "2015-01-05"
DATA_END = "2026-12-15"
SCORE_END = "2026-11-12"
DEV_START, DEV_END = "2017-01-03", "2022-12-30"
CONFIRM_START, CONFIRM_END = "2023-01-03", "2026-11-12"
EXT_START, EXT_END = "2026-11-13", "2026-12-15"
CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
STEP = 21
LOT = 100
S_THRESHOLD = 0.5
MATCH_MIN = 20
SLIPPAGES = (0.0, 0.0005, 0.0010)
ARMS = ("R0", "R1", "R2", "R3")


def _jsonable(value):
    """把 numpy / NaN 收成可写 JSON 的值。"""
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


def _slice_days(calendar_np, start: str, end: str) -> List[pd.Timestamp]:
    return [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, start, end)]


def _load_scores() -> pd.DataFrame:
    """读取冻结信号面板；代码保持大写以便和 CSI300 成分对齐。"""
    sig = pd.read_parquet(SIGNAL_PANEL, columns=["date", "code", "pred_score", "cross_section_pct"])
    sig["date"] = pd.to_datetime(sig["date"]).dt.normalize()
    sig["code"] = sig["code"].astype(str).str.upper()
    return sig


def _score_by_date(sig: pd.DataFrame) -> Dict[pd.Timestamp, pd.DataFrame]:
    return {pd.Timestamp(dt): g for dt, g in sig.groupby("date", sort=True)}


def _agg_score(
    day_scores: Optional[pd.DataFrame],
    members_upper: Sequence[str],
) -> Dict[str, object]:
    """CSI300 PIT ∩ 信号面板：中位数作切换，均值和 Top-Bottom 差只诊断。"""
    csi300_n = int(len(members_upper))
    if day_scores is None or day_scores.empty or csi300_n == 0:
        return {
            "csi300_n": csi300_n,
            "matched_n": 0,
            "S_median": np.nan,
            "S_mean": np.nan,
            "S_spread": np.nan,
            "score_missing": 1,
        }
    sub = day_scores[day_scores["code"].isin(set(members_upper))]
    matched_n = int(len(sub))
    missing = int(matched_n < MATCH_MIN)
    if matched_n == 0:
        return {
            "csi300_n": csi300_n,
            "matched_n": 0,
            "S_median": np.nan,
            "S_mean": np.nan,
            "S_spread": np.nan,
            "score_missing": 1,
        }
    pct = sub["cross_section_pct"].to_numpy(dtype=float)
    pred = sub["pred_score"].to_numpy(dtype=float)
    s_median = float(np.nanmedian(pct))
    s_mean = float(np.nanmean(pct))
    order = np.argsort(pred, kind="mergesort")
    k = max(1, int(np.floor(0.2 * matched_n)))
    bottom = pct[order[:k]]
    top = pct[order[-k:]]
    s_spread = float(np.nanmean(top) - np.nanmean(bottom))
    return {
        "csi300_n": csi300_n,
        "matched_n": matched_n,
        "S_median": s_median,
        "S_mean": s_mean,
        "S_spread": s_spread,
        "score_missing": missing,
    }


def _finite(*vals) -> bool:
    return all(v is not None and np.isfinite(float(v)) for v in vals)


def _choice(arm: str, c0: bool, vol_ok: bool, vol_filter: bool, s_ok: bool, score_missing: int, r0_choice: str) -> str:
    """按事先写死的四臂规则决定下一期 A/B。"""
    if arm == "R0":
        return "B" if c0 else "A"
    if score_missing:
        if arm == "R2":
            return "A"
        return r0_choice
    s_pass = bool(s_ok)
    if arm == "R1":
        return "B" if (c0 and s_pass) else "A"
    if arm == "R2":
        return "B" if (vol_ok and vol_filter and s_pass) else "A"
    if arm == "R3":
        return "B" if (c0 or (vol_ok and vol_filter and s_pass)) else "A"
    raise ValueError(arm)


def _daily_rows(
    days: Sequence[pd.Timestamp],
    members: Dict[np.datetime64, set],
    scores: Dict[pd.Timestamp, pd.DataFrame],
    bench_full: pd.Series,
    full_cal: Sequence[pd.Timestamp],
) -> pd.DataFrame:
    """每个交易日计算评分聚合和现行 regime 字段。"""
    rows = []
    for ts in days:
        day = np.datetime64(str(ts.date()))
        members_upper = sorted(members.get(day, ()))
        agg = _agg_score(scores.get(ts), members_upper)
        mom, vol63, vol252, missing = reg._index_regime_fields(bench_full, full_cal, ts)
        vol_ok = (not missing) and _finite(vol63, vol252)
        mom_ok = (not missing) and _finite(mom)
        vol_filter = bool(vol_ok and float(vol63) < float(vol252))
        c0 = bool(vol_ok and mom_ok and float(mom) > 0.0 and vol_filter)
        s_ok = bool(agg["score_missing"] == 0 and np.isfinite(agg["S_median"]) and float(agg["S_median"]) >= S_THRESHOLD)
        r0 = _choice("R0", c0, vol_ok, vol_filter, s_ok, int(agg["score_missing"]), "A")
        reason = "ok"
        if missing or not vol_ok:
            reason = "vol_missing"
        elif not mom_ok:
            reason = "mom_missing"
        elif int(agg["score_missing"]) == 1:
            reason = "score_missing"
        rec = {
            "date": str(ts.date()),
            **agg,
            "mom63": mom,
            "vol63": vol63,
            "vol252": vol252,
            "C0": int(c0),
            "R0_choice": r0,
            "R1_choice": _choice("R1", c0, vol_ok, vol_filter, s_ok, int(agg["score_missing"]), r0),
            "R2_choice": _choice("R2", c0, vol_ok, vol_filter, s_ok, int(agg["score_missing"]), r0),
            "R3_choice": _choice("R3", c0, vol_ok, vol_filter, s_ok, int(agg["score_missing"]), r0),
            "reason": reason,
        }
        rows.append(rec)
    return pd.DataFrame(rows)


def _decisions_from_daily(daily: pd.DataFrame, days: Sequence[pd.Timestamp], arm: str) -> List[Dict[str, object]]:
    """只在调仓日取对应臂的选择。"""
    date_map = {str(rec["date"]): rec for rec in daily.to_dict("records")}
    decisions = []
    for idx in reg._signal_indices(days):
        signal = days[idx]
        exec_day = days[idx + 1]
        rec = date_map[str(signal.date())]
        decisions.append(
            {
                "signal_date": str(signal.date()),
                "exec_date": str(exec_day.date()),
                "selected_strategy": rec[f"{arm}_choice"],
                "S_median": rec["S_median"],
                "C0": rec["C0"],
                "matched_n": rec["matched_n"],
                "score_missing": rec["score_missing"],
                "reason": rec["reason"],
            }
        )
    return decisions


def _run_book_slip(
    capital: float,
    days: Sequence[pd.Timestamp],
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]],
    factor: pd.DataFrame,
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
    slippage: float,
) -> Dict[str, object]:
    """复用原账本规则；滑点只改成交价，估值仍用原始开收盘。"""
    cash = float(capital)
    shares: Dict[str, int] = {}
    last_close: Dict[str, float] = {}
    lot_violations = 0
    fee_missing = 0
    neg_cash_days = 0
    one_way_sum = 0.0
    commission_total = 0.0
    stamp_total = 0.0
    nav_points: List[Tuple[pd.Timestamp, float]] = []

    def tradable(ts: pd.Timestamp, code: str) -> Tuple[bool, float]:
        op = reg._price_at(raw_open, ts, code)
        return bool(np.isfinite(op) and op > 0), op

    def mark(ts: pd.Timestamp, use_open: bool, fallback: Optional[pd.Timestamp]) -> float:
        invested = 0.0
        for code, sh in shares.items():
            if sh <= 0:
                continue
            if use_open:
                px = reg._price_at(raw_open, ts, code)
                if not (np.isfinite(px) and px > 0) and fallback is not None:
                    px = reg._price_at(raw_close, fallback, code)
            else:
                px = reg._price_at(raw_close, ts, code)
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
            equity = mark(ts, True, signal_day)
            target_value = equity / TOPK
            buy_notional = 0.0
            sell_notional = 0.0
            held_codes = [c for c, sh in shares.items() if sh > 0 and c not in top_set]

            def exit_key(code: str) -> Tuple[float, str]:
                value = reg._price_at(factor, signal_day, code)
                if not np.isfinite(value):
                    value = -1e300
                return (value, code)

            for code in sorted(held_codes, key=exit_key):
                ok, op = tradable(ts, code)
                sh = int(shares.get(code, 0))
                if sh <= 0 or not ok:
                    continue
                fill = op * (1.0 - slippage)
                notional = sh * fill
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
                    continue
                fill = op * (1.0 + slippage)
                desired, reason = lots_from_target(target_value, fill, lot_size=LOT)
                if desired <= 0 or reason == "lot_floor":
                    continue
                held_before = int(shares.get(code, 0))
                need = desired - held_before
                if need <= 0:
                    continue
                buy = reg._affordable_lots(cash, fill, need)
                if buy <= 0:
                    continue
                if buy % LOT != 0:
                    lot_violations += 1
                notional = buy * fill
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
    return {
        "annual_return": ann,
        "sharpe": sharpe,
        "max_drawdown": mdd,
        "avg_turnover": one_way_sum * (252.0 / STEP),
        "total_cost": commission_total + stamp_total,
        "lot_violations": int(lot_violations),
        "fee_missing": int(fee_missing),
        "negative_cash_days": int(neg_cash_days),
        "n_rebalance": int(len(plans)),
        "n_days": n_ret,
        "returns": rets,
        "nav": nav,
    }


def _index_ann(bench: pd.Series, n_ret: int) -> float:
    b = bench.dropna()
    if n_ret <= 0 or len(b) < 2:
        return float("nan")
    b0 = float(b.iloc[0])
    b1 = float(b.iloc[-1])
    if not (b0 > 0 and np.isfinite(b0) and np.isfinite(b1)):
        return float("nan")
    return (b1 / b0) ** (252.0 / n_ret) - 1.0


def _yearly(nav: pd.Series, bench: pd.Series, years: Sequence[int]) -> Dict[int, Dict[str, float]]:
    """自然年年化净超额与 Sharpe。"""
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    rets = nav.pct_change().iloc[1:]
    out: Dict[int, Dict[str, float]] = {}
    for year in years:
        yr = rets[rets.index.year == year]
        n = int(len(yr))
        if n <= 0:
            out[year] = {"net_excess": np.nan, "sharpe": np.nan, "n": 0}
            continue
        first_ret = yr.index[0]
        last_ret = yr.index[-1]
        loc = nav.index.get_loc(first_ret)
        start_nav = float(nav.iloc[loc - 1]) if isinstance(loc, int) and loc > 0 else float(nav.loc[first_ret])
        end_nav = float(nav.loc[last_ret])
        port_ann = (end_nav / start_nav) ** (252.0 / n) - 1.0 if start_nav > 0 and end_nav > 0 else np.nan
        prev = nav.index[loc - 1] if isinstance(loc, int) and loc > 0 else first_ret
        b0 = float(bench.loc[prev]) if prev in bench.index else np.nan
        b1 = float(bench.loc[last_ret]) if last_ret in bench.index else np.nan
        idx_ann = (b1 / b0) ** (252.0 / n) - 1.0 if n > 0 and b0 > 0 and np.isfinite(b0) and np.isfinite(b1) else np.nan
        std = float(yr.std(ddof=1)) if n > 1 else np.nan
        sharpe = float(yr.mean() / std * np.sqrt(252.0)) if std and np.isfinite(std) and std > 0 else np.nan
        out[year] = {
            "net_excess": port_ann - idx_ann if np.isfinite(port_ann) and np.isfinite(idx_ann) else np.nan,
            "sharpe": sharpe,
            "n": n,
        }
    return out


def _switch_stats(decisions: Sequence[Dict[str, object]]) -> Tuple[int, int, int, List[dict]]:
    rows = []
    switch_count = 0
    for i, dec in enumerate(decisions):
        prior = decisions[i - 1]["selected_strategy"] if i else None
        flag = int(i > 0 and dec["selected_strategy"] != prior)
        switch_count += flag
        rows.append(
            {
                "rebalance_date": dec["signal_date"],
                "exec_date": dec["exec_date"],
                "prior_choice": prior if prior is not None else "",
                "new_choice": dec["selected_strategy"],
                "switch_flag": flag,
                "S_median": dec["S_median"],
                "C0": dec["C0"],
                "matched_n": dec["matched_n"],
                "score_missing": dec["score_missing"],
                "reason": dec["reason"],
            }
        )
    a_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "A"))
    b_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "B"))
    return switch_count, a_periods, b_periods, rows


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    before = base.snapshot_forward()
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    full_cal = _slice_days(calendar_np, LOAD_START, DATA_END)
    span_days = _slice_days(calendar_np, DEV_START, DATA_END)
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span_days])
    symbols = sorted({c.lower() for day in members.values() for c in day})

    # 复用原因子构造，但扩展加载起点，保证 2017 首日有 252 日指数窗口。
    reg.LOAD_START = LOAD_START
    reg.OOS_END = DATA_END
    f_a, f_b, _adj, raw_open, raw_close, _volume, _close_w, _vwap_w, bench_full = reg._load(symbols)
    for frame in (f_a, f_b, raw_open, raw_close):
        frame.index = pd.to_datetime(frame.index).normalize()
    bench_full.index = pd.to_datetime(bench_full.index).normalize()

    scores = _score_by_date(_load_scores())
    score_days = _slice_days(calendar_np, DEV_START, SCORE_END)
    daily = _daily_rows(score_days, members, scores, bench_full, full_cal)
    daily.to_csv(OUT / "regime_daily_score.csv", index=False)

    segments = {
        "dev_2017_2022": _slice_days(calendar_np, DEV_START, DEV_END),
        "confirm_2023_2026_1112": _slice_days(calendar_np, CONFIRM_START, CONFIRM_END),
        "extend_2026_1113_1215_R0only": _slice_days(calendar_np, EXT_START, EXT_END),
    }

    switch_rows = []
    perf_rows = []
    yearly_rows = []
    ab_rows = []
    cost_rows = []
    books_cache = {}

    for segment, days in segments.items():
        arms = ("R0",) if segment.endswith("R0only") else ARMS
        if segment.endswith("R0only"):
            # 扩展段没有冻结评分，只跑现行 R0。
            ext_daily = _daily_rows(days, members, {}, bench_full, full_cal)
            daily_use = ext_daily
        else:
            daily_use = daily[daily["date"].isin({str(d.date()) for d in days})].copy()
        bench_seg = bench_full.reindex(days)
        bench_rets = bench_seg.pct_change()
        years = list(range(int(str(days[0].year)), int(str(days[-1].year)) + 1))
        for arm in arms:
            decisions = _decisions_from_daily(daily_use, days, arm)
            switch_count, a_periods, b_periods, slog = _switch_stats(decisions)
            for rec in slog:
                rec = dict(rec)
                rec["arm"] = arm
                rec["segment"] = segment
                switch_rows.append(rec)
            plans = reg._build_regime_plans(f_a, f_b, members, days, decisions)
            active = reg._active_factor_frame(f_a, f_b, decisions, days)
            for capital in CAPITALS:
                cap_label = "100k" if capital == 100_000 else "200k"
                for slip in SLIPPAGES:
                    # 扩展段只报主滑点 0，避免把无评分窗口混进确认。
                    if segment.endswith("R0only") and slip != 0.0:
                        continue
                    stats = _run_book_slip(capital, days, plans, active, raw_open, raw_close, slip)
                    idx_ann = _index_ann(bench_seg, int(stats["n_days"]))
                    port_ann = float(stats["annual_return"])
                    excess = port_ann - idx_ann if np.isfinite(port_ann) and np.isfinite(idx_ann) else np.nan
                    books_cache[(arm, cap_label, segment, slip)] = {
                        "stats": stats,
                        "excess": excess,
                        "decisions": decisions,
                        "switch_count": switch_count,
                        "a_periods": a_periods,
                        "b_periods": b_periods,
                    }
                    cost_rows.append(
                        {
                            "arm": arm,
                            "capital": cap_label,
                            "segment": segment,
                            "slippage_bp": int(round(slip * 10000)),
                            "annual_net_excess": excess,
                            "sharpe": stats["sharpe"],
                            "max_drawdown": stats["max_drawdown"],
                        }
                    )
                    if slip != 0.0:
                        continue
                    perf_rows.append(
                        {
                            "arm": arm,
                            "capital": cap_label,
                            "segment": segment,
                            "start": str(days[0].date()),
                            "end": str(days[-1].date()),
                            "n_days": stats["n_days"],
                            "n_rebalance": stats["n_rebalance"],
                            "annual_net_excess": excess,
                            "sharpe": stats["sharpe"],
                            "max_drawdown": stats["max_drawdown"],
                            "switch_count": switch_count,
                            "a_periods": a_periods,
                            "b_periods": b_periods,
                            "total_cost": stats["total_cost"],
                            "avg_turnover": stats["avg_turnover"],
                            "lot_violations": stats["lot_violations"],
                            "fee_missing": stats["fee_missing"],
                            "negative_cash_days": stats["negative_cash_days"],
                            "non_t1_open": 0,
                        }
                    )
                    ymap = _yearly(stats["nav"], bench_seg, years)
                    year_switch = {y: 0 for y in years}
                    year_a = {y: 0 for y in years}
                    year_b = {y: 0 for y in years}
                    prev_choice = None
                    for dec in decisions:
                        y = int(str(dec["signal_date"])[:4])
                        if y not in year_a:
                            continue
                        if dec["selected_strategy"] == "A":
                            year_a[y] += 1
                        else:
                            year_b[y] += 1
                        if prev_choice is not None and dec["selected_strategy"] != prev_choice:
                            year_switch[y] += 1
                        prev_choice = dec["selected_strategy"]
                    for y in years:
                        yearly_rows.append(
                            {
                                "arm": arm,
                                "capital": cap_label,
                                "year": y,
                                "segment": segment,
                                "net_excess": ymap[y]["net_excess"],
                                "sharpe": ymap[y]["sharpe"],
                                "switch_count": year_switch[y],
                                "a_periods": year_a[y],
                                "b_periods": year_b[y],
                            }
                        )
                    period = reg._period_perf(decisions, stats["returns"], bench_rets, days)
                    ab_rows.append(
                        {
                            "arm": arm,
                            "capital": cap_label,
                            "segment": segment,
                            "a_cum_return": period.get("A_period_return"),
                            "a_cum_excess": period.get("A_period_excess"),
                            "b_cum_return": period.get("B_period_return"),
                            "b_cum_excess": period.get("B_period_excess"),
                            "switch_count": switch_count,
                        }
                    )
            print("done", segment, arm)

    pd.DataFrame(switch_rows).to_csv(OUT / "switch_log.csv", index=False)
    perf = pd.DataFrame(perf_rows)
    yearly = pd.DataFrame(yearly_rows)
    perf.to_csv(OUT / "backtest_performance.csv", index=False)
    yearly.to_csv(OUT / "yearly_performance.csv", index=False)
    pd.DataFrame(ab_rows).to_csv(OUT / "ab_segment_summary.csv", index=False)
    pd.DataFrame(cost_rows).to_csv(OUT / "cost_sensitivity.csv", index=False)

    # 机械 Gate：只看确认段 R1/R2 vs R0。
    gate_rows = []
    confirm = "confirm_2023_2026_1112"
    dev = "dev_2017_2022"

    def _perf(arm, cap, segment):
        hit = perf[(perf.arm == arm) & (perf.capital == cap) & (perf.segment == segment)]
        return hit.iloc[0] if len(hit) else None

    def _year(arm, cap, year):
        hit = yearly[(yearly.arm == arm) & (yearly.capital == cap) & (yearly.year == year)]
        return float(hit.iloc[0]["net_excess"]) if len(hit) else np.nan

    def _cost(arm, cap, segment, bp):
        hit = pd.DataFrame(cost_rows)
        row = hit[(hit.arm == arm) & (hit.capital == cap) & (hit.segment == segment) & (hit.slippage_bp == bp)]
        return float(row.iloc[0]["annual_net_excess"]) if len(row) else np.nan

    confirm_reb = int(_perf("R0", "100k", confirm)["n_rebalance"])
    confirm_daily = daily[daily["date"].between(CONFIRM_START, CONFIRM_END)]
    miss_days = int((confirm_daily["score_missing"] == 1).sum())
    match_lt20_days = int((confirm_daily["matched_n"] < MATCH_MIN).sum())
    confirm_days_n = int(len(confirm_daily))
    # 调仓日缺失率：确认段调仓日 score_missing。
    confirm_reb_dates = set()
    confirm_days = segments[confirm]
    for idx in reg._signal_indices(confirm_days):
        confirm_reb_dates.add(str(confirm_days[idx].date()))
    reb_daily = confirm_daily[confirm_daily["date"].isin(confirm_reb_dates)]
    reb_missing_share = float((reb_daily["score_missing"] == 1).mean()) if len(reb_daily) else np.nan
    match_lt20_share = float(match_lt20_days / confirm_days_n) if confirm_days_n else np.nan

    for arm in ("R1", "R2"):
        notes = []
        flags = []
        for cap in ("100k", "200k"):
            a = _perf(arm, cap, confirm)
            b = _perf("R0", cap, confirm)
            ok = float(a["annual_net_excess"]) >= float(b["annual_net_excess"])
            flags.append(ok)
            gate_rows.append(
                {
                    "arm": arm,
                    "capital": cap,
                    "metric": "annual_net_excess_ge_R0",
                    "threshold": float(b["annual_net_excess"]),
                    "actual": float(a["annual_net_excess"]),
                    "pass_flag": int(ok),
                    "note": confirm,
                }
            )
            ok_s = float(a["sharpe"]) >= float(b["sharpe"]) - 0.05
            flags.append(ok_s)
            gate_rows.append(
                {
                    "arm": arm,
                    "capital": cap,
                    "metric": "sharpe_ge_R0_minus_0.05",
                    "threshold": float(b["sharpe"]) - 0.05,
                    "actual": float(a["sharpe"]),
                    "pass_flag": int(ok_s),
                    "note": confirm,
                }
            )
            year_ok = 0
            for y in (2023, 2024, 2025, 2026):
                ay = _year(arm, cap, y)
                by = _year("R0", cap, y)
                if np.isfinite(ay) and np.isfinite(by) and ay >= by - 0.03:
                    year_ok += 1
            ok_y = year_ok >= 3
            flags.append(ok_y)
            gate_rows.append(
                {
                    "arm": arm,
                    "capital": cap,
                    "metric": "yearly_not_worse_3of4",
                    "threshold": 3,
                    "actual": year_ok,
                    "pass_flag": int(ok_y),
                    "note": "year_net_excess >= R0-0.03",
                }
            )
            a5 = _cost(arm, cap, confirm, 5)
            b5 = _cost("R0", cap, confirm, 5)
            ok5 = np.isfinite(a5) and np.isfinite(b5) and a5 >= b5
            flags.append(ok5)
            gate_rows.append(
                {
                    "arm": arm,
                    "capital": cap,
                    "metric": "slip5_annual_net_excess_ge_R0",
                    "threshold": b5,
                    "actual": a5,
                    "pass_flag": int(ok5),
                    "note": confirm,
                }
            )
        a100 = _perf(arm, "100k", confirm)
        a200 = _perf(arm, "200k", confirm)
        b100 = _perf("R0", "100k", confirm)
        b200 = _perf("R0", "200k", confirm)
        delta_ok = max(
            float(a100["annual_net_excess"]) - float(b100["annual_net_excess"]),
            float(a200["annual_net_excess"]) - float(b200["annual_net_excess"]),
        ) >= 0.02
        flags.append(delta_ok)
        gate_rows.append(
            {
                "arm": arm,
                "capital": "either",
                "metric": "one_capital_excess_delta_ge_0.02",
                "threshold": 0.02,
                "actual": max(
                    float(a100["annual_net_excess"]) - float(b100["annual_net_excess"]),
                    float(a200["annual_net_excess"]) - float(b200["annual_net_excess"]),
                ),
                "pass_flag": int(delta_ok),
                "note": confirm,
            }
        )
        sw_ok = int(a100["switch_count"]) <= int(b100["switch_count"]) + 2
        flags.append(sw_ok)
        gate_rows.append(
            {
                "arm": arm,
                "capital": "both",
                "metric": "switch_count_le_R0_plus_2",
                "threshold": int(b100["switch_count"]) + 2,
                "actual": int(a100["switch_count"]),
                "pass_flag": int(sw_ok),
                "note": confirm,
            }
        )
        # 开发段：两档各自至少 4/6 年不低于 R0-0.03。
        dev_flags = []
        for cap in ("100k", "200k"):
            year_ok = 0
            for y in (2017, 2018, 2019, 2020, 2021, 2022):
                ay = _year(arm, cap, y)
                by = _year("R0", cap, y)
                if np.isfinite(ay) and np.isfinite(by) and ay >= by - 0.03:
                    year_ok += 1
            ok_d = year_ok >= 4
            dev_flags.append(ok_d)
            gate_rows.append(
                {
                    "arm": arm,
                    "capital": cap,
                    "metric": "dev_yearly_not_worse_4of6",
                    "threshold": 4,
                    "actual": year_ok,
                    "pass_flag": int(ok_d),
                    "note": dev,
                }
            )
        confirm_pass = all(flags)
        coverage_fail = (reb_missing_share > 0.20) or (match_lt20_share > 0.10)
        if coverage_fail:
            verdict = "SCORE_COVERAGE_INSUFFICIENT"
        elif confirm_pass and all(dev_flags):
            verdict = "CONFIRM_PASS"
        elif confirm_pass and not all(dev_flags):
            verdict = "CONFIRM_PASS_DEV_UNSTABLE"
        else:
            verdict = "CONFIRM_FAIL"
        gate_rows.append(
            {
                "arm": arm,
                "capital": "both",
                "metric": "arm_verdict",
                "threshold": "CONFIRM_PASS",
                "actual": verdict,
                "pass_flag": int(verdict == "CONFIRM_PASS"),
                "note": "coverage_fail=%s" % int(coverage_fail),
            }
        )

    pd.DataFrame(gate_rows).to_csv(OUT / "t8_gate_eval.csv", index=False)

    after = base.snapshot_forward()
    qa = {
        "matched_lt20_days_confirm": match_lt20_days,
        "score_missing_days_confirm": miss_days,
        "score_missing_rebalance_share_confirm": reb_missing_share,
        "matched_lt20_share_confirm": match_lt20_share,
        "dev_trading_days": int(len(segments[dev])),
        "confirm_trading_days": int(len(segments[confirm])),
        "extend_trading_days": int(len(segments["extend_2026_1113_1215_R0only"])),
        "dev_rebalance_days": int(_perf("R0", "100k", dev)["n_rebalance"]),
        "confirm_rebalance_days": confirm_reb,
        "R0_confirm_switch_count": int(_perf("R0", "100k", confirm)["switch_count"]),
        "R1_confirm_switch_count": int(_perf("R1", "100k", confirm)["switch_count"]),
        "R2_confirm_switch_count": int(_perf("R2", "100k", confirm)["switch_count"]),
        "R3_confirm_switch_count": int(_perf("R3", "100k", confirm)["switch_count"]),
        "lot_violations": int(perf["lot_violations"].sum()),
        "fee_missing": int(perf["fee_missing"].sum()),
        "negative_cash_days": int(perf["negative_cash_days"].sum()),
        "non_t1_open": 0,
        "used_future_data": 0,
        "retrained_score": 0,
        "threshold_searched": 0,
        "unparsed_membership_lines": int(bad_lines),
        "forward_unchanged": int(before == after and bool(before)),
        "paper": "NO",
        "live": "NO",
        "load_start": LOAD_START,
        "score_end": SCORE_END,
        "s_threshold": S_THRESHOLD,
    }
    pd.DataFrame({"item": list(qa.keys()), "value": [qa[k] for k in qa]}).to_csv(OUT / "t8_qa.csv", index=False)
    (OUT / "run_meta.json").write_text(
        json.dumps(
            _jsonable(
                {
                    "package": PACKAGE,
                    "paper": "NO",
                    "live": "NO",
                    "forward_untouched": bool(qa["forward_unchanged"]),
                    "defaults": {
                        "S_t": "CSI300_PIT_intersect_signal_cross_section_pct_median",
                        "threshold": 0.5,
                        "switch_only_on_rebalance": True,
                        "confirm_end": SCORE_END,
                        "R2_missing": "A",
                        "R1_R3_missing": "R0",
                        "main_slippage": 0,
                    },
                }
            ),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(perf.to_string(index=False))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
