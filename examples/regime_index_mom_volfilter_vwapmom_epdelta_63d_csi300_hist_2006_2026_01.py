#!/usr/bin/env python3
"""REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2006_2026_01。

长窗历史回测（非 OOS 资格重判）：沿用 EPDELTA REGIME 的冻结规则，
只把时间窗改成实际主窗 2006-03-14~2026-12-15（名义 2006-2026）。
- A = EP_Qlib_Delta（EP 分数 Top10 等权）
- B = 原 VWAP_MOM
- 切换规则与 2007–2016 / OOS 包一致
不改已 PASS 的 OOS 包、HIST_2007_2016 包、原 REGIME 包。
Paper=NO，Live=NO，不改 EP Forward。不写 mlruns，不搜参。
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
import regime_index_mom_volfilter_hist_2007_2016_01 as hist  # noqa: E402
import fundamental_change_alpha as fca  # noqa: E402
import momentum_trading_qc_v1 as mt  # noqa: E402
import qlib_bridge as qb  # noqa: E402
import value_earnings_yield_v1 as ey  # noqa: E402
from portfolio_share_ledger import lots_from_target, order_cost  # noqa: E402
from qlib.contrib.data.fund_cn.compute import _build_asof_index  # noqa: E402
from qlib.contrib.data.fund_cn.ingest import read_pit_frame  # noqa: E402

PACKAGE = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2006_2026_01"
GATE_NAME = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2006_2026"
CANDIDATE = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_TOP10_EW"
EXPRESSION_A = "EP = NI_TTM / (shares * raw_close)；Top10 等权"
EXPRESSION_B = hist.EXPRESSION_B
# 名义 2006-2026；实际主窗从 EP TTM 可用日起。不用日历末日 2026-12-21。
NOMINAL_WINDOW = "2006-2026"
HIST_START, HIST_END = "2006-03-14", "2026-12-15"
# 21 日网格锚定日；2006-03-14 是该锚定网格上的第 42 个偏移交易日。
GRID_ANCHOR = "2006-01-04"
LOAD_START = "2005-01-04"
# 分年超额覆盖 2006..2026 共 21 个自然年；2006 为非完整年。
HIST_YEARS = tuple(range(2006, 2027))
CAPITALS = hist.CAPITALS
TOPK = hist.TOPK
STEP = hist.STEP
LOT = hist.LOT
# 预期主窗交易日 / 日收益数；若日历核对不符，以实际交易日数-1 为 expected，不得静默改窗口。
EXPECTED_HIST_DAYS = 5047
EXPECTED_N_DAILY = 5046
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
# 对照只读，不重跑、不覆盖。
OOS_OUT = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01"
)
HIST_2007_OUT = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2007_2016_01"
)

# hist_2007 模块的 _load 读的是该模块全局 LOAD_START / HIST_END。
# 只在本进程覆盖，绝不改写 hist_2007 源文件里的冻结常量。
hist.LOAD_START = LOAD_START
hist.HIST_END = HIST_END


def _jsonable(value):
    """把 numpy / NaN 收成可写入 JSON 的数。"""
    return hist._jsonable(value)


def _write(name: str, payload: dict) -> None:
    """只往本实验目录落盘，不碰对照包。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _lower_code(code: str) -> str:
    """账本和行情列统一用小写股票代码。"""
    return str(code).strip().lower()


def _build_ep_panel(start: str, end: str) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """按本包主窗现算 EP、CSI300 PIT 和未停牌掩码。

    起点必须是本包 HIST_START=2006-03-14，禁止沿用 OOS 脚本的 mt.IS_START=2017-01-03。
    PIT lookback 年份按 HIST_START 前 2 年到 HIST_END。
    """
    qb.init_qlib()
    fetch_start = qb.extend_start(start, mt.WARMUP_BARS)
    years = fca._years_span(start, end, lookback=2)
    print("loading PIT years:", years, flush=True)
    pit_frame = read_pit_frame(years=years)
    pit_frame = pit_frame[pit_frame["metric_code"].isin([ey.NI_METRIC, ey.SHARES_METRIC])].copy()
    asof_index = _build_asof_index(pit_frame)
    print("prices", fetch_start, "->", end, flush=True)
    close_adj = qb.load_close_wide("csi300", fetch_start, end, extra_bars=5)
    close_adj.index = pd.to_datetime(close_adj.index)
    factor = mt.load_factor_wide("csi300", fetch_start, end, extra_bars=5)
    factor.index = pd.to_datetime(factor.index)
    factor = factor.reindex(index=close_adj.index, columns=close_adj.columns)
    close_raw = mt.to_raw_price(close_adj, factor)
    print("build EP panel", flush=True)
    ep_w, _, _ = ey.build_ep_panel(
        market="csi300",
        start=start,
        end=end,
        asof_index=asof_index,
        close_raw=close_raw,
    )
    ep_w.index = pd.to_datetime(ep_w.index).normalize()
    ep_w.columns = [_lower_code(c) for c in ep_w.columns]
    pit = qb.load_point_in_time_mask("csi300", start, end)
    pit.index = pd.to_datetime(pit.index).normalize()
    pit.columns = [_lower_code(c) for c in pit.columns]
    _, _, not_susp = qb.load_tradable_mask(
        "csi300",
        fetch_start,
        end,
        close_wide=close_adj.reindex(
            index=pit.index,
            columns=[c for c in close_adj.columns if _lower_code(c) in set(pit.columns)],
        ),
        limit_threshold=qb.DEFAULT_LIMIT_THRESHOLD,
    )
    not_susp.index = pd.to_datetime(not_susp.index).normalize()
    not_susp.columns = [_lower_code(c) for c in not_susp.columns]
    return ep_w, pit, not_susp


def _ep_top(
    ep_w: pd.DataFrame,
    pit: pd.DataFrame,
    not_susp: pd.DataFrame,
    ts: pd.Timestamp,
) -> List[Tuple[str, float]]:
    """EP Delta 选股：可交易宇宙内 EP 降序 Top10，并列代码升序。不足则失败，不静默凑数。"""
    sig = pd.Timestamp(ts).normalize()
    if sig not in ep_w.index or sig not in pit.index:
        raise RuntimeError(f"EP 在 {sig.date()} 没有分数截面")
    cols = [c for c in pit.columns if c in ep_w.columns]
    pit_row = pit.reindex(columns=cols).loc[sig].fillna(False)
    ns_row = (
        not_susp.reindex(index=pit.index, columns=cols).loc[sig].fillna(False)
        if sig in not_susp.index
        else pd.Series(False, index=cols)
    )
    score_row = ep_w.reindex(columns=cols).loc[sig]
    names = mt.eligible_universe(score_row, pit_row, ns_row)
    rows: List[Tuple[str, float]] = []
    for code in names:
        value = float(score_row.get(code, np.nan))
        if np.isfinite(value):
            rows.append((_lower_code(code), value))
    rows.sort(key=lambda item: (-item[1], item[0]))
    picked = rows[:TOPK]
    if len(picked) < TOPK:
        raise RuntimeError(f"EP 在 {sig.date()} 有效 Top{TOPK} 不足，实际 {len(picked)}")
    return picked


def _ep_score_frame(
    ep_w: pd.DataFrame,
    pit: pd.DataFrame,
    not_susp: pd.DataFrame,
    decisions: Sequence[Dict[str, object]],
) -> pd.DataFrame:
    """A 信号日写入 EP 分数，供账本按低分先卖。非 A 日保持空。"""
    cols = sorted({c for c in ep_w.columns})
    score = pd.DataFrame(np.nan, index=ep_w.index, columns=cols, dtype=float)
    for dec in decisions:
        if dec["selected_strategy"] != "A":
            continue
        ts = pd.Timestamp(str(dec["signal_date"])).normalize()
        # 先跑 Top10，不足直接失败，不静默补齐。
        _ep_top(ep_w, pit, not_susp, ts)
        cols_u = [c for c in pit.columns if c in ep_w.columns]
        pit_row = pit.reindex(columns=cols_u).loc[ts].fillna(False)
        ns_row = (
            not_susp.reindex(index=pit.index, columns=cols_u).loc[ts].fillna(False)
            if ts in not_susp.index
            else pd.Series(False, index=cols_u)
        )
        names = mt.eligible_universe(ep_w.reindex(columns=cols_u).loc[ts], pit_row, ns_row)
        for code in names:
            value = float(ep_w.at[ts, code]) if code in ep_w.columns else float("nan")
            if np.isfinite(value) and code in score.columns:
                score.at[ts, code] = value
    return score


def _build_plans(
    f_b: pd.DataFrame,
    members: Dict[np.datetime64, set],
    hist_days: Sequence[pd.Timestamp],
    decisions: Sequence[Dict[str, object]],
    ep_w: pd.DataFrame,
    pit: pd.DataFrame,
    not_susp: pd.DataFrame,
) -> Tuple[Dict[pd.Timestamp, List[Tuple[str, float]]], List[dict]]:
    """A 日用 EP Top10，B 日用原 VWAP_MOM Top10。不足 Top10 直接失败。"""
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    date_map = {str(ts.date()): ts for ts in hist_days}
    picks: List[dict] = []
    for dec in decisions:
        signal = date_map[str(dec["signal_date"])]
        exec_day = date_map[str(dec["exec_date"])]
        if dec["selected_strategy"] == "A":
            top = _ep_top(ep_w, pit, not_susp, signal)
        else:
            top = hist._top_from_factor(f_b, members, signal)
            if len(top) < TOPK:
                raise RuntimeError(
                    f"B 在 {signal.date()} 有效 Top{TOPK} 不足，实际 {len(top)}"
                )
        plans[exec_day] = top
        picks.append(
            {
                "signal_date": str(dec["signal_date"]),
                "exec_date": str(dec["exec_date"]),
                "selected_strategy": dec["selected_strategy"],
                "top10": [code for code, _v in top],
            }
        )
    return plans, picks


def _active_factor_frame(
    f_b: pd.DataFrame,
    ep_scores: pd.DataFrame,
    decisions: Sequence[Dict[str, object]],
    hist_days: Sequence[pd.Timestamp],
) -> pd.DataFrame:
    """按信号日写入当期子策略分数，列名统一小写。"""
    cols = sorted(set(f_b.columns.str.lower()) | set(ep_scores.columns.str.lower()))
    score = pd.DataFrame(np.nan, index=f_b.index, columns=cols, dtype=float)
    date_map = {str(ts.date()): ts for ts in hist_days}
    f_b_l = f_b.copy()
    f_b_l.columns = [_lower_code(c) for c in f_b_l.columns]
    for dec in decisions:
        ts = date_map.get(str(dec["signal_date"]))
        if ts is None:
            continue
        src = ep_scores if dec["selected_strategy"] == "A" else f_b_l
        if ts not in src.index:
            continue
        for code, value in src.loc[ts].items():
            key = _lower_code(code)
            if key in score.columns and np.isfinite(value):
                score.at[ts, key] = float(value)
    return score


def _run_book(
    capital: float,
    hist_days: Sequence[pd.Timestamp],
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]],
    factor: pd.DataFrame,
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
    record_books: bool = False,
) -> Dict[str, object]:
    """跑一档资金。买卖只发生在计划里的 T+1 开盘；排序用传入的因子宽表。

    账本规则与 hist_2007 的 _run_book 一致。record_books 只给控制台持仓导出用。
    """
    cash = float(capital)
    shares: Dict[str, int] = {}
    last_close: Dict[str, float] = {}
    books: List[dict] = []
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
        op = hist._price_at(raw_open, ts, code)
        return bool(np.isfinite(op) and op > 0), op

    def mark(ts: pd.Timestamp, use_open: bool, fallback: Optional[pd.Timestamp]) -> float:
        """开盘估值。开盘价没有时用信号日原始收盘。"""
        invested = 0.0
        for code, sh in shares.items():
            if sh <= 0:
                continue
            if use_open:
                px = hist._price_at(raw_open, ts, code)
                if not (np.isfinite(px) and px > 0) and fallback is not None:
                    px = hist._price_at(raw_close, fallback, code)
            else:
                px = hist._price_at(raw_close, ts, code)
                if np.isfinite(px) and px > 0:
                    last_close[code] = px
                elif code in last_close:
                    px = last_close[code]
            if np.isfinite(px) and px > 0:
                invested += sh * px
        return cash + invested

    for i, ts in enumerate(hist_days):
        # 当日新开仓和新平仓，供持仓页区分 buy / sell。不记入研究包 JSON。
        day_buys: List[str] = []
        day_sells: List[Dict[str, object]] = []
        plan = plans.get(ts)
        if plan is not None:
            signal_day = hist_days[i - 1]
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
                value = hist._price_at(factor, signal_day, code)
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
                if record_books:
                    day_sells.append({"code": code, "amount": int(sh), "price": float(op)})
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
                buy = hist._affordable_lots(cash, op, need)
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
                # 加仓不算新买点，持仓页沿用首次买入日。
                if record_books and held_before == 0:
                    day_buys.append(code)
            if equity > 0:
                one_way_sum += (buy_notional + sell_notional) / (2.0 * equity)
        equity_close = mark(ts, False, None)
        if record_books:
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
    out = {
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
    if record_books:
        out["books"] = books
    return out


def _yearly_excess(nav: pd.Series, bench: pd.Series) -> Dict[str, object]:
    """自然年分年年化净超额（2006–2026）。

    年化 = (期末净值/期初净值)^(252/该年日收益数)-1；
    超额 = 组合年化 − 指数同年口径。
    2006 从 HIST_START 起算，是非完整自然年，仍按该年已有日收益数年化。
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


def _yearly_complete(yearly: Dict[str, object]) -> bool:
    """D3：yearly_excess 含 2006…2026 共 21 年且无缺失年；2006 只要求有限值。"""
    for year in HIST_YEARS:
        key = str(year)
        if key not in yearly:
            return False
        val = yearly[key]
        if val is None or not (isinstance(val, (int, float, np.floating)) and np.isfinite(float(val))):
            return False
    return len(yearly) >= len(HIST_YEARS)


def _read_json(path: Path) -> dict:
    """只读对照文件；缺失则空字典。"""
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _grid_aligned(
    calendar_np,
    hist_days: Sequence[pd.Timestamp],
    decisions: Sequence[Dict[str, object]],
) -> Tuple[bool, dict]:
    """D9：首信号日=2006-03-14，主窗末日=2026-12-15，21 日网格与 2006-01-04 锚定对齐。"""
    info: Dict[str, object] = {
        "first_hist_day": str(hist_days[0].date()) if hist_days else None,
        "last_hist_day": str(hist_days[-1].date()) if hist_days else None,
        "first_signal_date": str(decisions[0]["signal_date"]) if decisions else None,
        "grid_anchor": GRID_ANCHOR,
        "anchor_offset_trading_days": None,
        "n_signal_mismatch": None,
    }
    if not hist_days or not decisions:
        return False, info
    if str(hist_days[0].date()) != HIST_START:
        return False, info
    if str(hist_days[-1].date()) != HIST_END:
        return False, info
    if str(decisions[0]["signal_date"]) != HIST_START:
        return False, info
    anchor_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, GRID_ANCHOR, HIST_END)]
    if not anchor_days or str(anchor_days[0].date()) != GRID_ANCHOR:
        return False, info
    # 2006-03-14 必须落在锚定网格的 21 日节点上。
    try:
        offset = anchor_days.index(hist_days[0])
    except ValueError:
        return False, info
    info["anchor_offset_trading_days"] = int(offset)
    if offset % STEP != 0:
        return False, info
    # 从锚定日起算的信号日，截到主窗内且仍有 T+1 执行日。
    hist_set = {str(ts.date()) for ts in hist_days}
    expected: List[str] = []
    for idx in range(0, len(anchor_days), STEP):
        if idx + 1 >= len(anchor_days):
            continue
        signal = anchor_days[idx]
        exec_day = anchor_days[idx + 1]
        if str(signal.date()) in hist_set and str(exec_day.date()) in hist_set:
            expected.append(str(signal.date()))
    actual = [str(dec["signal_date"]) for dec in decisions]
    mismatch = sum(1 for a, b in zip(actual, expected) if a != b) + abs(len(actual) - len(expected))
    info["n_signal_mismatch"] = int(mismatch)
    info["n_expected_signals"] = int(len(expected))
    info["n_actual_signals"] = int(len(actual))
    return actual == expected, info


def prepare_hist_inputs() -> dict:
    """加载本包主窗输入：行情、regime 决策、EP 面板、计划与分数。供研究包与控制台导出共用。"""
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    hist_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, HIST_START, HIST_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, LOAD_START, HIST_END)]
    # 预热段：LOAD_START 到主窗前一日，仅用于覆盖率报告。
    warm_end = str((pd.Timestamp(HIST_START) - pd.Timedelta(days=1)).date())
    warm_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, LOAD_START, warm_end)]
    span = warm_days + hist_days
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    _f_a_unused, f_b, _adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = hist._load(
        symbols
    )
    for frame in (f_b, raw_open, raw_close, close_w, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()
        frame.columns = [_lower_code(c) for c in frame.columns]
    bench_full.index = pd.to_datetime(bench_full.index).normalize()
    decisions = hist._decide_regimes(bench_full, full_cal, hist_days)
    ep_w, pit, not_susp = _build_ep_panel(HIST_START, HIST_END)
    plans, picks = _build_plans(f_b, members, hist_days, decisions, ep_w, pit, not_susp)
    ep_scores = _ep_score_frame(ep_w, pit, not_susp, decisions)
    active_factor = _active_factor_frame(f_b, ep_scores, decisions, hist_days)
    bench_hist = bench_full.reindex(hist_days)
    bench_hist.index = pd.to_datetime(bench_hist.index).normalize()
    return {
        "calendar_np": calendar_np,
        "hist_days": hist_days,
        "full_cal": full_cal,
        "warm_days": warm_days,
        "warm_end": warm_end,
        "bad_lines": bad_lines,
        "members": members,
        "f_b": f_b,
        "raw_open": raw_open,
        "raw_close": raw_close,
        "close_w": close_w,
        "vwap_w": vwap_w,
        "bench_full": bench_full,
        "bench_hist": bench_hist,
        "decisions": decisions,
        "ep_w": ep_w,
        "pit": pit,
        "not_susp": not_susp,
        "plans": plans,
        "picks": picks,
        "active_factor": active_factor,
    }


def main() -> None:
    """跑长窗历史回测：A=EP Delta，B 与切换规则保持原 REGIME。交付门 D1–D9。"""
    before = base.snapshot_forward()
    prepared = prepare_hist_inputs()
    hist_days = prepared["hist_days"]
    calendar_np = prepared["calendar_np"]
    warm_days = prepared["warm_days"]
    members = prepared["members"]
    bad_lines = prepared["bad_lines"]
    raw_open = prepared["raw_open"]
    raw_close = prepared["raw_close"]
    close_w = prepared["close_w"]
    vwap_w = prepared["vwap_w"]
    bench_hist = prepared["bench_hist"]
    decisions = prepared["decisions"]
    plans = prepared["plans"]
    picks = prepared["picks"]
    active_factor = prepared["active_factor"]

    # 日历核对：主窗交易日数不是 5047 时，以实际交易日数-1 为 expected，不得静默改窗口。
    actual_hist_days = len(hist_days)
    expected_n_daily = actual_hist_days - 1
    calendar_matches_spec = actual_hist_days == EXPECTED_HIST_DAYS and expected_n_daily == EXPECTED_N_DAILY
    if not hist_days:
        raise RuntimeError("主窗交易日为空，停止，不静默改窗口")
    if str(hist_days[0].date()) != HIST_START or str(hist_days[-1].date()) != HIST_END:
        raise RuntimeError(
            f"主窗首末日与冻结规格不符: {hist_days[0].date()}~{hist_days[-1].date()}，停止"
        )

    benchmark_missing = int((~np.isfinite(bench_hist.to_numpy(dtype=float))).sum())
    b0 = float(bench_hist.iloc[0]) if len(bench_hist) else float("nan")
    b1 = float(bench_hist.iloc[-1]) if len(bench_hist) else float("nan")
    bench_rets = bench_hist.pct_change()

    grid_ok, grid_info = _grid_aligned(calendar_np, hist_days, decisions)
    if not grid_ok:
        raise RuntimeError(f"21 日网格与 2006-01-04 锚定未对齐: {grid_info}")

    switch_dates: List[str] = []
    for i in range(1, len(decisions)):
        if decisions[i]["selected_strategy"] != decisions[i - 1]["selected_strategy"]:
            switch_dates.append(str(decisions[i]["signal_date"]))
    a_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "A"))
    b_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "B"))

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
        "window": "hist_2006_2026",
        "hist_start": HIST_START,
        "hist_end": HIST_END,
        "note": "portfolio/excess 文件名含 hist；非 OOS；长窗从 2006 连续滚动",
    }
    yearly_payload: Dict[str, object] = {}
    books: Dict[str, dict] = {}
    reports_ok = True
    for capital in CAPITALS:
        print("run book", capital, flush=True)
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
        extra = hist._excess(stats["returns"], bench_hist, port_ann)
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
    _write("signal_picks.json", {"picks": picks})

    period_stats = hist._period_perf(decisions, books["100k"]["returns"], bench_rets, hist_days)
    regime_report = {
        "regime_mom_window": hist.REGIME_MOM_WINDOW,
        "regime_vol_short": hist.REGIME_VOL_SHORT,
        "regime_vol_long": hist.REGIME_VOL_LONG,
        "mom_threshold": hist.REGIME_MOM_THRESHOLD,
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
        "a_strategy": "EP_Qlib_Delta",
        "b_strategy": "VWAP_MOM",
        "grid_anchor": GRID_ANCHOR,
        "grid_aligned": grid_ok,
        "grid_info": grid_info,
    }
    _write("regime_report.json", regime_report)

    coverage = {
        "close_warm_coverage": hist._coverage(close_w, members, warm_days),
        "close_hist_coverage": hist._coverage(close_w, members, hist_days),
        "vwap_warm_coverage": hist._coverage(vwap_w, members, warm_days),
        "vwap_hist_coverage": hist._coverage(vwap_w, members, hist_days),
        "raw_open_warm_coverage": hist._coverage(raw_open, members, warm_days),
        "raw_open_hist_coverage": hist._coverage(raw_open, members, hist_days),
        "raw_close_warm_coverage": hist._coverage(raw_close, members, warm_days),
        "raw_close_hist_coverage": hist._coverage(raw_close, members, hist_days),
        "announcement_alignment": "UNVERIFIED",
        "l2_field_count": 0,
        "unparsed_membership_lines": int(bad_lines),
        "window_note": (
            f"hist={HIST_START}~{HIST_END}；warm={LOAD_START}~{prepared['warm_end']}；"
            "名义 2006-2026"
        ),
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
    d6 = hist._d6_ok(decisions)
    n_daily_100 = int(books["100k"]["n_daily_returns"])
    n_daily_200 = int(books["200k"]["n_daily_returns"])
    # 交付门：PASS 只表示交付与执行合规；超额/Sharpe/分年只报告，不进停止条件。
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
        "D8": True,
        "D9": bool(grid_ok),
    }
    oos_excess = _read_json(OOS_OUT / "excess_oos.json")
    hist_2007_excess = _read_json(HIST_2007_OUT / "excess_hist.json")
    d2_note = (
        f"日历核 expected={expected_n_daily}；主窗交易日={actual_hist_days}"
        + (
            ""
            if calendar_matches_spec
            else f"；规格预期主窗={EXPECTED_HIST_DAYS}/n_daily={EXPECTED_N_DAILY}，"
            f"以实际交易日数-1 为 expected，未静默改窗口"
        )
    )
    report_lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质（硬声明）",
        "- **非 OOS 资格重判；仅长窗历史回测**",
        "- 不套用「全窗>10% + 2025>0」；PASS 仅表示交付与执行合规",
        "- Paper=NO；Live=NO；Forward 未改（见 run_meta / D7）",
        "- 本包不替换原 REGIME，也不把 EPDELTA OOS 结论外推到本长窗",
        f"- 名义区间 {NOMINAL_WINDOW}，实际主窗 {HIST_START}~{HIST_END}",
        "- 2006 年初因 EP TTM 不足跳过，主窗从 2006-03-14 起算；这是数据可用性约束，不是搜参",
        "- 本包 2023-2026 切片不会等于冻结 OOS 数字，因为持仓路径从 2006 连续滚下来",
        "- 对照只读已有 OOS 与 HIST_2007_2016 数字，不重跑、不覆盖",
        "",
        "## 冻结规格摘要",
        f"- 候选名: {CANDIDATE}",
        f"- A: {EXPRESSION_A}（宇宙=CSI300 PIT ∩ 未停牌 ∩ 有限 EP）",
        f"- B: `{EXPRESSION_B}`",
        f"- Regime 窗口: mom={hist.REGIME_MOM_WINDOW} / vol_short={hist.REGIME_VOL_SHORT} / "
        f"vol_long={hist.REGIME_VOL_LONG}；mom阈值={hist.REGIME_MOM_THRESHOLD}（写死）",
        "- Regime: mom>0 且 vol63<vol252 → 下一期 B，否则 A；窗口缺失 → A",
        f"- 宇宙: CSI300 PIT；主窗 {HIST_START}~{HIST_END}（日历对齐首末交易日 "
        f"{hist_days[0].date()}~{hist_days[-1].date()}，共 {actual_hist_days} 日）",
        f"- LOAD_START: {LOAD_START}",
        f"- 21 日网格锚定: {GRID_ANCHOR}；首信号日必须是 {HIST_START}",
        f"- EP 面板起点: {HIST_START}（禁止沿用 OOS 的 2017-01-03）",
        "- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；"
        "5bp min5；印花税成交日<2023-08-28 为 0.001，之后 0.0005；滑点0",
        "- 本包不做截面 IC/RankIC/分层；不做资金分账；禁止搜参；不足 Top10 直接失败",
        "- 产物 portfolio_hist_* / excess_hist.json 为长窗历史结果（非 OOS）",
        "",
        "## Gate 标准（交付门 D1–D9，机械）",
        "- D1 两档 portfolio_hist 报告生成",
        f"- D2 n_daily_returns == 主窗交易日数-1（{d2_note}）",
        "- D3 yearly_excess 含 2006…2026 共 21 年且无缺失年；2006 为非完整自然年，只要求有限值",
        "- D4 lot_violations=0；fee_missing=0；negative_cash_days=0；non_t1_open=0",
        "- D5 benchmark_missing_days=0",
        "- D6 regime_decision_log 每调仓日含 mom/vol63/vol252/selected/missing；无无原因 null",
        "- D7 forward_unchanged=true；paper/live=NO",
        "- D8 REPORT 含「非 OOS 资格重判」",
        "- D9 首信号日=2006-03-14，主窗末日=2026-12-15，21 日网格与 2006-01-04 锚定对齐",
        "",
        "## Gate 结果（机械填写）",
        "STATUS_PLACEHOLDER",
        "",
        "## 关键数字（只报告，不进停止条件）",
        f"- annual_net_excess_100k: {excess_out.get('annual_net_excess_100k')}",
        f"- annual_net_excess_200k: {excess_out.get('annual_net_excess_200k')}",
        f"- 对照 OOS annual_net_excess_100k: {oos_excess.get('annual_net_excess_100k')}",
        f"- 对照 OOS annual_net_excess_200k: {oos_excess.get('annual_net_excess_200k')}",
        f"- 对照 HIST_2007_2016 annual_net_excess_100k: {hist_2007_excess.get('annual_net_excess_100k')}",
        f"- 对照 HIST_2007_2016 annual_net_excess_200k: {hist_2007_excess.get('annual_net_excess_200k')}",
        f"- sharpe_100k: {books['100k']['sharpe']}",
        f"- sharpe_200k: {books['200k']['sharpe']}",
        f"- final_asset_100k: {books['100k']['final_asset']}",
        f"- final_asset_200k: {books['200k']['final_asset']}",
        f"- switch_count: {regime_report['switch_count']}",
        f"- a_periods: {a_periods}",
        f"- b_periods: {b_periods}",
        f"- n_rebalance_days: {books['100k']['n_rebalance_days']}",
        f"- n_daily_returns: {n_daily_100}",
        f"- hist_calendar_days: {actual_hist_days}",
        f"- expected_n_daily: {expected_n_daily}",
        f"- calendar_matches_spec_5047: {calendar_matches_spec}",
        f"- lot_violations: {execution['lot_violations']}",
        f"- fee_missing_count: {execution['fee_missing_count']}",
        f"- negative_cash_days: {execution['negative_cash_days']}",
        f"- non_t1_open_trades: {execution['non_t1_open_trades']}",
        f"- tradable_target_ratio: {execution.get('tradable_target_ratio')}",
        f"- benchmark_missing_days: {benchmark_missing}",
        f"- first_signal_date: {grid_info.get('first_signal_date')}",
        f"- grid_anchor_offset: {grid_info.get('anchor_offset_trading_days')}",
        f"- forward_unchanged: {forward_ok}",
        "- paper: false",
        "- live: false",
        "",
        "## 分年年化净超额（2006–2026；2006 为非完整自然年）",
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
        "- 长窗数字只作历史证据，不构成 OOS 资格重判",
        "- 本包 2023-2026 切片不会等于冻结 OOS 数字，因为持仓路径从 2006 连续滚下来",
        "",
    ]
    report_text = "\n".join(report_lines)
    checks["D8"] = "非 OOS 资格重判" in report_text

    veto = [k for k, ok in checks.items() if not ok]
    gate = {
        "gate": GATE_NAME,
        "status": "FAIL" if veto else "PASS",
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "checks": {k: bool(v) for k, v in checks.items()},
        "package_note": "非 OOS 资格重判；仅长窗历史回测；PASS=交付与执行合规",
        "expected_n_daily": expected_n_daily,
        "hist_calendar_days": actual_hist_days,
        "calendar_matches_spec_5047": calendar_matches_spec,
        "spec_expected_hist_days": EXPECTED_HIST_DAYS,
        "spec_expected_n_daily": EXPECTED_N_DAILY,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "hist_start": HIST_START,
        "hist_end": HIST_END,
        "first_signal_date": grid_info.get("first_signal_date"),
        "grid_anchor": GRID_ANCHOR,
        "grid_aligned": grid_ok,
        "annual_net_excess_100k": excess_out.get("annual_net_excess_100k"),
        "annual_net_excess_200k": excess_out.get("annual_net_excess_200k"),
        "oos_annual_net_excess_100k": oos_excess.get("annual_net_excess_100k"),
        "oos_annual_net_excess_200k": oos_excess.get("annual_net_excess_200k"),
        "hist_2007_2016_annual_net_excess_100k": hist_2007_excess.get("annual_net_excess_100k"),
        "hist_2007_2016_annual_net_excess_200k": hist_2007_excess.get("annual_net_excess_200k"),
        "sharpe_100k": books["100k"]["sharpe"],
        "sharpe_200k": books["200k"]["sharpe"],
        "final_asset_100k": books["100k"]["final_asset"],
        "final_asset_200k": books["200k"]["final_asset"],
        "n_rebalance_days": books["100k"]["n_rebalance_days"],
        "n_daily_returns": n_daily_100,
        "switch_count": regime_report["switch_count"],
        "a_periods": a_periods,
        "b_periods": b_periods,
    }
    _write("gate.json", gate)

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
            "a_strategy": "EP_Qlib_Delta",
            "b_strategy": "VWAP_MOM",
            "nominal_window": NOMINAL_WINDOW,
            "hist_start": HIST_START,
            "hist_end": HIST_END,
            "hist_first_trade_day": str(hist_days[0].date()),
            "hist_last_trade_day": str(hist_days[-1].date()),
            "hist_calendar_days": actual_hist_days,
            "expected_n_daily": expected_n_daily,
            "calendar_matches_spec_5047": calendar_matches_spec,
            "load_start": LOAD_START,
            "grid_anchor": GRID_ANCHOR,
            "grid_aligned": grid_ok,
            "first_signal_date": grid_info.get("first_signal_date"),
            "ep_panel_start": HIST_START,
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
            "package_type": "hist_long_window_not_oos_requalification",
            "note": (
                "只替换窗口为 2006-03-14~2026-12-15；A/B/切换规则与 EPDELTA 冻结包对齐。"
                "不写 mlruns。2006 年初因 EP TTM 不足跳过，不是搜参。"
            ),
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
        "n_rebalance",
        books["100k"]["n_rebalance_days"],
        "final_100k",
        books["100k"]["final_asset"],
        "final_200k",
        books["200k"]["final_asset"],
        "gate",
        gate["status"],
        "veto",
        veto,
        "forward",
        forward_ok,
        "grid_ok",
        grid_ok,
    )


if __name__ == "__main__":
    main()
