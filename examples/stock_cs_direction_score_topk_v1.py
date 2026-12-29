#!/usr/bin/env python3
"""冻结截面评分直接 TopK 回测。

规格事先写死，不重训、不按 OOS 选 TopK / H / 资金。
主结果：CSI300 PIT ∩ 冻结评分，pred_score 降序 Top10。
诊断：CSI300 Top20/Top50；评分原生全市场 Top10；滑点 5/10bp。
Paper=NO，Live=NO，不改 Forward。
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

PACKAGE = "Stock_CS_Direction_Score_TopK_v1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
SIGNAL_PANEL = (
    _QLIB_EXAMPLES / "factor_lab_output" / "Stock_CS_Direction_T6_v1" / "frozen_signal_panel.parquet"
)
LOAD_START = "2016-01-04"
SCORE_END = "2026-11-12"
IS_START, IS_END = "2017-01-03", "2022-12-30"
OOS_START, OOS_END = "2023-01-03", "2026-11-12"
CAPITALS = (100_000.0, 200_000.0)
STEP = 21
LOT = 100
MAIN_K = 10
DIAG_KS = (20, 50)
SLIPPAGES = (0.0, 0.0005, 0.0010)
BATCH = 400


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
    """读取冻结信号；代码保持大写，交易时再转小写。"""
    sig = pd.read_parquet(SIGNAL_PANEL, columns=["date", "code", "pred_score"])
    sig["date"] = pd.to_datetime(sig["date"]).dt.normalize()
    sig["code"] = sig["code"].astype(str).str.upper()
    sig = sig[np.isfinite(sig["pred_score"].to_numpy(dtype=float))].copy()
    return sig


def _score_by_date(sig: pd.DataFrame) -> Dict[pd.Timestamp, pd.DataFrame]:
    return {pd.Timestamp(dt): g for dt, g in sig.groupby("date", sort=True)}


def _to_qlib(code: str) -> str:
    """面板代码 SH600004 转成行情列 sh600004。"""
    return str(code).strip().lower()


def _rank_topk(day_scores: Optional[pd.DataFrame], allowed: Optional[set], topk: int) -> List[Tuple[str, float]]:
    """按 pred_score 降序取 TopK；并列时代码升序。allowed 为空表示评分原生全市场。"""
    if day_scores is None or day_scores.empty:
        return []
    sub = day_scores
    if allowed is not None:
        sub = sub[sub["code"].isin(allowed)]
    if sub.empty:
        return []
    ordered = sub.sort_values(["pred_score", "code"], ascending=[False, True], kind="mergesort")
    rows: List[Tuple[str, float]] = []
    for rec in ordered.itertuples(index=False):
        rows.append((_to_qlib(rec.code), float(rec.pred_score)))
        if len(rows) >= topk:
            break
    return rows


def _load_prices(symbols: Sequence[str]):
    """分批拉原始开收盘与复权因子，避免一次请求过多代码。"""
    base.qb.init_qlib(str(base.QLIB_DATA))
    from qlib.data import D

    raw_open_parts = []
    raw_close_parts = []
    factor_parts = []
    uniq = sorted({str(s).lower() for s in symbols})
    for i in range(0, len(uniq), BATCH):
        batch = uniq[i : i + BATCH]
        raw = D.features(
            batch,
            ["$open", "$close", "$factor"],
            start_time=LOAD_START,
            end_time=SCORE_END,
            freq="day",
        )
        if raw is None or raw.empty:
            continue
        frames = []
        for j in range(3):
            series = base.qb._to_date_asset_series(raw.iloc[:, j])
            series.index = pd.MultiIndex.from_arrays(
                [
                    series.index.get_level_values("date"),
                    series.index.get_level_values("asset").str.lower(),
                ],
                names=["date", "asset"],
            )
            frames.append(base.qb._to_wide(series))
        open_w, close_w, factor_w = frames
        good = np.isfinite(factor_w.to_numpy(dtype=float)) & (factor_w.to_numpy(dtype=float) > 0)
        good_df = pd.DataFrame(good, index=factor_w.index, columns=factor_w.columns)
        raw_open = (open_w / factor_w).where(
            good_df.reindex(index=open_w.index, columns=open_w.columns).fillna(False)
        )
        raw_close = (close_w / factor_w).where(
            good_df.reindex(index=close_w.index, columns=close_w.columns).fillna(False)
        )
        raw_open_parts.append(raw_open)
        raw_close_parts.append(raw_close)
        factor_parts.append(factor_w)
    if not raw_open_parts:
        raise RuntimeError("D.features 未返回行情")
    raw_open = pd.concat(raw_open_parts, axis=1)
    raw_close = pd.concat(raw_close_parts, axis=1)
    factor_w = pd.concat(factor_parts, axis=1)
    raw_open = raw_open.loc[:, ~raw_open.columns.duplicated()]
    raw_close = raw_close.loc[:, ~raw_close.columns.duplicated()]
    factor_w = factor_w.loc[:, ~factor_w.columns.duplicated()]
    for frame in (raw_open, raw_close, factor_w):
        frame.index = pd.to_datetime(frame.index).normalize()
    bench = D.features(["sh000300"], ["$close"], start_time=LOAD_START, end_time=SCORE_END, freq="day")
    bench_s = base.qb._to_date_asset_series(bench.iloc[:, 0])
    bench_w = base.qb._to_wide(bench_s)
    bench_col = bench_w.iloc[:, 0]
    bench_col.index = pd.to_datetime(bench_col.index).normalize()
    return raw_open, raw_close, factor_w, bench_col


def _score_wide(sig: pd.DataFrame, dates: Sequence[pd.Timestamp]) -> pd.DataFrame:
    """信号日评分宽表，供卖出排序；列名为小写行情代码。"""
    use = sig[sig["date"].isin(set(dates))].copy()
    use["asset"] = use["code"].map(_to_qlib)
    wide = use.pivot_table(index="date", columns="asset", values="pred_score", aggfunc="first")
    wide.index = pd.to_datetime(wide.index).normalize()
    return wide


def _build_plans(
    days: Sequence[pd.Timestamp],
    scores: Dict[pd.Timestamp, pd.DataFrame],
    members: Optional[Dict[np.datetime64, set]],
    topk: int,
) -> Tuple[Dict[pd.Timestamp, List[Tuple[str, float]]], List[dict]]:
    """T 收盘按评分取 TopK，T+1 开盘执行。评分整日缺失时不调仓、持仓延续，不回填分数。"""
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    logs: List[dict] = []
    for idx in reg._signal_indices(days):
        signal = days[idx]
        exec_day = days[idx + 1]
        allowed = None
        matched_n = 0
        if members is not None:
            day = np.datetime64(str(signal.date()))
            allowed = set(members.get(day, ()))
        day_scores = scores.get(signal)
        if day_scores is not None and not day_scores.empty:
            if allowed is None:
                matched_n = int(len(day_scores))
            else:
                matched_n = int(day_scores["code"].isin(allowed).sum())
        top = _rank_topk(day_scores, allowed, topk)
        skip_hold = int(len(top) == 0)
        if skip_hold == 0:
            plans[exec_day] = top
        logs.append(
            {
                "signal_date": str(signal.date()),
                "exec_date": str(exec_day.date()),
                "matched_n": matched_n,
                "selected_n": int(len(top)),
                "topk": int(topk),
                "skip_hold": skip_hold,
                "min_score": float(top[-1][1]) if top else np.nan,
                "max_score": float(top[0][1]) if top else np.nan,
                "selected_codes": ",".join(code for code, _v in top),
            }
        )
    return plans, logs


def _run_book_slip(
    capital: float,
    days: Sequence[pd.Timestamp],
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]],
    factor: pd.DataFrame,
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
    slippage: float,
    topk: int,
) -> Dict[str, object]:
    """差额换仓：T+1 开盘先卖后买；目标金额按当期 TopK 等权。滑点只改成交价。"""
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
            # 等权目标按预注册 TopK，不因当日可选不足而改写分母。
            target_value = equity / float(topk)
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
        "end_nav": end_nav,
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


def _excess_stats(rets: pd.Series, bench: pd.Series) -> Dict[str, float]:
    """日超额均值、IR、超额回撤。"""
    aligned = bench.copy()
    aligned.index = pd.to_datetime(aligned.index).normalize()
    bench_ret = aligned.pct_change()
    port = rets.copy()
    port.index = pd.to_datetime(port.index).normalize()
    both = pd.concat([port.rename("p"), bench_ret.rename("b")], axis=1).dropna()
    excess = both["p"] - both["b"]
    std = float(excess.std(ddof=1)) if len(excess) > 1 else float("nan")
    ir = float(excess.mean() / std * np.sqrt(252.0)) if std and std > 0 else float("nan")
    curve = (1.0 + excess).cumprod()
    mdd = float((curve / curve.cummax() - 1.0).min()) if len(curve) else float("nan")
    return {
        "information_ratio": ir,
        "excess_max_drawdown": mdd,
        "daily_excess_mean": float(excess.mean()) if len(excess) else float("nan"),
    }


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
            out[year] = {"net_excess": np.nan, "sharpe": np.nan, "annual_return": np.nan, "n": 0}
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
            "annual_return": port_ann,
            "n": n,
        }
    return out


def _rank_ic(sig: pd.DataFrame, raw_close: pd.DataFrame, days: Sequence[pd.Timestamp], members, horizon: int = 21) -> Dict[str, float]:
    """评分对随后 H 日原始收盘收益的日度 RankIC，只作诊断。"""
    day_set = list(days)
    ics = []
    for i, ts in enumerate(day_set):
        if i + horizon >= len(day_set):
            break
        fut = day_set[i + horizon]
        day_scores = sig[sig["date"] == ts]
        if members is not None:
            allowed = set(members.get(np.datetime64(str(ts.date())), ()))
            day_scores = day_scores[day_scores["code"].isin(allowed)]
        rows = []
        for rec in day_scores.itertuples(index=False):
            code = _to_qlib(rec.code)
            p0 = reg._price_at(raw_close, ts, code)
            p1 = reg._price_at(raw_close, fut, code)
            if np.isfinite(p0) and p0 > 0 and np.isfinite(p1) and p1 > 0 and np.isfinite(rec.pred_score):
                rows.append((float(rec.pred_score), float(p1 / p0 - 1.0)))
        if len(rows) < 10:
            continue
        score = pd.Series([r[0] for r in rows])
        ret = pd.Series([r[1] for r in rows])
        ic = float(score.corr(ret, method="spearman"))
        if np.isfinite(ic):
            ics.append(ic)
    arr = np.asarray(ics, dtype=float)
    if arr.size == 0:
        return {"n_days": 0, "mean_rank_ic": np.nan, "ic_positive_rate": np.nan, "icir": np.nan}
    std = float(arr.std(ddof=1)) if arr.size > 1 else float("nan")
    icir = float(arr.mean() / std) if std and np.isfinite(std) and std > 0 else float("nan")
    return {
        "n_days": int(arr.size),
        "mean_rank_ic": float(arr.mean()),
        "ic_positive_rate": float((arr > 0).mean()),
        "icir": icir,
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    before = base.snapshot_forward()
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    span_days = _slice_days(calendar_np, IS_START, SCORE_END)
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span_days])
    sig = _load_scores()
    scores = _score_by_date(sig)
    csi_symbols = sorted({c.lower() for day in members.values() for c in day})
    alla_symbols = sorted({_to_qlib(c) for c in sig["code"].unique()})
    # 全市场加载已覆盖 CSI300 可能缺评分的成分，账本共用同一套价格。
    load_symbols = sorted(set(csi_symbols) | set(alla_symbols))
    raw_open, raw_close, _factor_w, bench_full = _load_prices(load_symbols)

    signal_dates = sorted(set(sig["date"].tolist()))
    score_wide = _score_wide(sig, signal_dates)

    segments = {
        "is_2017_2022": _slice_days(calendar_np, IS_START, IS_END),
        "oos_2023_2026_1112": _slice_days(calendar_np, OOS_START, OOS_END),
    }
    arms = [
        {"arm": "CSI300_Top10", "universe": "csi300", "topk": 10, "role": "main"},
        {"arm": "CSI300_Top20", "universe": "csi300", "topk": 20, "role": "diag"},
        {"arm": "CSI300_Top50", "universe": "csi300", "topk": 50, "role": "diag"},
        {"arm": "ALLA_Top10", "universe": "alla", "topk": 10, "role": "diag_native"},
    ]

    perf_rows = []
    yearly_rows = []
    cost_rows = []
    plan_rows = []
    ic_rows = []

    for segment, days in segments.items():
        bench_seg = bench_full.reindex(days)
        years = list(range(int(days[0].year), int(days[-1].year) + 1))
        # RankIC 诊断：CSI300 与全市场各算一次。
        ic_csi = _rank_ic(sig, raw_close, days, members, horizon=21)
        ic_all = _rank_ic(sig, raw_close, days, None, horizon=21)
        ic_rows.append({"segment": segment, "universe": "csi300", **ic_csi})
        ic_rows.append({"segment": segment, "universe": "alla", **ic_all})
        for spec in arms:
            mem = members if spec["universe"] == "csi300" else None
            plans, logs = _build_plans(days, scores, mem, int(spec["topk"]))
            for rec in logs:
                rec = dict(rec)
                rec["arm"] = spec["arm"]
                rec["segment"] = segment
                rec["universe"] = spec["universe"]
                plan_rows.append(rec)
            slips = SLIPPAGES if spec["arm"] == "CSI300_Top10" else (0.0,)
            for capital in CAPITALS:
                cap_label = "100k" if capital == 100_000 else "200k"
                for slip in slips:
                    stats = _run_book_slip(
                        capital,
                        days,
                        plans,
                        score_wide,
                        raw_open,
                        raw_close,
                        slip,
                        int(spec["topk"]),
                    )
                    idx_ann = _index_ann(bench_seg, int(stats["n_days"]))
                    port_ann = float(stats["annual_return"])
                    excess = port_ann - idx_ann if np.isfinite(port_ann) and np.isfinite(idx_ann) else np.nan
                    extra = _excess_stats(stats["returns"], bench_seg)
                    cost_rows.append(
                        {
                            "arm": spec["arm"],
                            "role": spec["role"],
                            "capital": cap_label,
                            "segment": segment,
                            "slippage_bp": int(round(slip * 10000)),
                            "annual_return": port_ann,
                            "index_annual_return": idx_ann,
                            "annual_net_excess": excess,
                            "sharpe": stats["sharpe"],
                            "max_drawdown": stats["max_drawdown"],
                            "information_ratio": extra["information_ratio"],
                        }
                    )
                    if slip != 0.0:
                        continue
                    executed = [r for r in logs if int(r["skip_hold"]) == 0]
                    selected = [int(r["selected_n"]) for r in executed]
                    matched = [int(r["matched_n"]) for r in executed]
                    skip_n = int(sum(int(r["skip_hold"]) for r in logs))
                    perf_rows.append(
                        {
                            "arm": spec["arm"],
                            "role": spec["role"],
                            "universe": spec["universe"],
                            "topk": spec["topk"],
                            "capital": cap_label,
                            "segment": segment,
                            "start": str(days[0].date()),
                            "end": str(days[-1].date()),
                            "n_days": stats["n_days"],
                            "n_rebalance": stats["n_rebalance"],
                            "annual_return": port_ann,
                            "index_annual_return": idx_ann,
                            "annual_net_excess": excess,
                            "sharpe": stats["sharpe"],
                            "max_drawdown": stats["max_drawdown"],
                            "information_ratio": extra["information_ratio"],
                            "excess_max_drawdown": extra["excess_max_drawdown"],
                            "total_cost": stats["total_cost"],
                            "avg_turnover": stats["avg_turnover"],
                            "end_nav": stats["end_nav"],
                            "lot_violations": stats["lot_violations"],
                            "fee_missing": stats["fee_missing"],
                            "negative_cash_days": stats["negative_cash_days"],
                            "selected_n_min": min(selected) if selected else 0,
                            "selected_n_mean": float(np.mean(selected)) if selected else np.nan,
                            "matched_n_min": min(matched) if matched else 0,
                            "matched_n_mean": float(np.mean(matched)) if matched else np.nan,
                            "skip_hold_n": skip_n,
                        }
                    )
                    ymap = _yearly(stats["nav"], bench_seg, years)
                    for y in years:
                        yearly_rows.append(
                            {
                                "arm": spec["arm"],
                                "capital": cap_label,
                                "year": y,
                                "segment": segment,
                                "annual_return": ymap[y]["annual_return"],
                                "net_excess": ymap[y]["net_excess"],
                                "sharpe": ymap[y]["sharpe"],
                                "n": ymap[y]["n"],
                            }
                        )

    perf = pd.DataFrame(perf_rows)
    yearly = pd.DataFrame(yearly_rows)
    cost = pd.DataFrame(cost_rows)
    plans_df = pd.DataFrame(plan_rows)
    ic_df = pd.DataFrame(ic_rows)
    perf.to_csv(OUT / "backtest_performance.csv", index=False)
    yearly.to_csv(OUT / "yearly_performance.csv", index=False)
    cost.to_csv(OUT / "cost_sensitivity.csv", index=False)
    plans_df.to_csv(OUT / "rebalance_coverage.csv", index=False)
    ic_df.to_csv(OUT / "rankic_diag.csv", index=False)

    def _pick(arm: str, capital: str, segment: str) -> dict:
        hit = perf[(perf["arm"] == arm) & (perf["capital"] == capital) & (perf["segment"] == segment)]
        if hit.empty:
            return {}
        return hit.iloc[0].to_dict()

    main_oos_100 = _pick("CSI300_Top10", "100k", "oos_2023_2026_1112")
    main_oos_200 = _pick("CSI300_Top10", "200k", "oos_2023_2026_1112")
    oos_ex_100 = main_oos_100.get("annual_net_excess")
    oos_ex_200 = main_oos_200.get("annual_net_excess")
    oos_sh_100 = main_oos_100.get("sharpe")
    oos_sh_200 = main_oos_200.get("sharpe")
    trading_ok = bool(
        oos_ex_100 is not None
        and oos_ex_200 is not None
        and oos_sh_100 is not None
        and oos_sh_200 is not None
        and float(oos_ex_100) > 0
        and float(oos_ex_200) > 0
        and float(oos_sh_100) > 0
        and float(oos_sh_200) > 0
    )
    ic_oos_csi = ic_df[(ic_df["segment"] == "oos_2023_2026_1112") & (ic_df["universe"] == "csi300")]
    ic_ok = bool(not ic_oos_csi.empty and float(ic_oos_csi.iloc[0]["mean_rank_ic"]) > 0)
    after = base.snapshot_forward()
    forward_ok = before == after
    verdict = "TRIAL_OOS_POSITIVE" if trading_ok else "TRIAL_OOS_NOT_POSITIVE"
    gate = {
        "package": PACKAGE,
        "alpha_status": "FROZEN_SCORE_T6",
        "trading_status": "TRIAL_ONLY",
        "pit_gate": "PASS" if bad_lines == 0 else "FAIL",
        "persistence_gate": "DIAG_RANKIC_POSITIVE" if ic_ok else "DIAG_RANKIC_NOT_POSITIVE",
        "incremental_gate": "NOT_EVALUATED",
        "trading_gate": "PASS" if trading_ok else "FAIL",
        "capital_gate": "REPORTED",
        "verdict": verdict,
        "paper": "NO",
        "live": "NO",
        "forward_untouched": forward_ok,
        "spec": {
            "score": "ridge_delay1_frozen_pred_score",
            "rank": "pred_score_desc_code_asc",
            "main_universe": "CSI300_PIT_intersect_frozen_panel",
            "main_portfolio": "Top10_EW",
            "diag_only": ["CSI300_Top20", "CSI300_Top50", "ALLA_Top10", "slippage_5bp_10bp"],
            "cadence": 21,
            "signal": "T_close",
            "entry": "T+1_open",
            "cost": "COST_V1",
            "main_slippage": 0,
            "is": [IS_START, IS_END],
            "oos": [OOS_START, OOS_END],
            "score_end": SCORE_END,
            "no_2007_2016": True,
            "no_retrain": True,
            "no_oos_select": True,
            "score_missing_rebalance": "skip_hold_no_backfill",
            "frozen_panel_hole": ["2024-12-04", "2024-12-31"],
        },
        "main_oos": {"100k": _jsonable(main_oos_100), "200k": _jsonable(main_oos_200)},
        "csi300_parse_bad_lines": int(bad_lines),
        "loaded_symbols": int(len(load_symbols)),
        "score_rows": int(len(sig)),
    }
    (OUT / "gate.json").write_text(json.dumps(_jsonable(gate), ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "run_meta.json").write_text(
        json.dumps(
            {
                "package": PACKAGE,
                "paper": "NO",
                "live": "NO",
                "forward_untouched": forward_ok,
                "script": str(Path(__file__).name),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    lines = [
        f"# {PACKAGE}",
        "",
        "冻结评分直接 TopK 试跑。不重训，不按 OOS 选优。Paper=NO，Live=NO。",
        "",
        "## 冻结规格",
        "",
        "- 评分：T6 `ridge_delay1_frozen` 的 `pred_score`，高分=更可能在 delay1 的 20 日相对收益上超过截面中位数。",
        "- 排序：pred_score 降序，并列代码升序。",
        "- 主结果：CSI300 PIT ∩ 冻结评分，Top10 等权。",
        "- 诊断且不可选优：CSI300 Top20/Top50，评分原生全市场 Top10，滑点 5/10bp。",
        "- 调仓 21 日，T 收盘信号，T+1 开盘成交，COST_V1，主滑点 0。",
        f"- IS {IS_START}～{IS_END}；OOS {OOS_START}～{OOS_END}。不用 2007–2016。",
        "- 冻结面板缺 2024-12-04～2024-12-31；该窗内若碰到调仓日则 skip_hold，不回填评分。",
        "",
        "## Gate",
        "",
        f"- pit_gate: {gate['pit_gate']}",
        f"- persistence_gate: {gate['persistence_gate']}（仅 OOS CSI300 RankIC 诊断）",
        f"- trading_gate: {gate['trading_gate']}（主组合 OOS 100k/200k 净超额与 Sharpe 均 > 0）",
        f"- verdict: {verdict}",
        f"- Forward 未改: {forward_ok}",
        "",
        "## 主结果 OOS CSI300 Top10",
        "",
        f"- 100k 净超额 {oos_ex_100}，Sharpe {oos_sh_100}，回撤 {main_oos_100.get('max_drawdown')}",
        f"- 200k 净超额 {oos_ex_200}，Sharpe {oos_sh_200}，回撤 {main_oos_200.get('max_drawdown')}",
        "",
        "明细见 backtest_performance.csv / yearly_performance.csv。",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(_jsonable(gate), ensure_ascii=False, indent=2))
    print(perf.to_string(index=False))


if __name__ == "__main__":
    main()
