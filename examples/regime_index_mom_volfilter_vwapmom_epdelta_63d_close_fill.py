#!/usr/bin/env python3
"""REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D__CLOSE_FILL。

诊断实验：原 EPDELTA 规则、名单、21 日网格都不改，只把成交从 T+1 Open 改成 T+1 Close。
对齐 LightGBM 的 deal_price=close：信号仍是 T 收盘，下一交易日收盘成交。
费用继续用 COST_V1，不改成 LightGBM 的 15bp 卖出成本。
不覆盖原 T+1 Open 包。Paper=NO，Live=NO，不改 EP Forward，不搜参。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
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
import regime_index_mom_volfilter_hist_2007_2016_01 as hist_engine  # noqa: E402
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as oos_engine  # noqa: E402
import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_hist_2006_2026_01 as ep_2006  # noqa: E402
import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_hist_2007_2016_01 as ep_2007  # noqa: E402
import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_oos_01 as ep_oos  # noqa: E402
from portfolio_share_ledger import lots_from_target, order_cost  # noqa: E402

EXPERIMENT_ID = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D__CLOSE_FILL"
CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
STEP = 21
LOT = 100
# 窗口日期写死，禁止读被其它模块导入改写的 HIST_END。
OOS_START, OOS_END = "2023-01-03", "2026-12-15"
OOS_LOAD_START = "2016-01-04"
HIST2007_START, HIST2007_END = "2007-01-04", "2016-12-30"
HIST2006_START, HIST2006_END = "2006-03-14", "2026-12-15"
HIST_LOAD_START = "2005-01-04"
OUT_ROOT = _QLIB_EXAMPLES / "factor_lab_output" / EXPERIMENT_ID
ORIG_PACKAGES = {
    "W_2023_2026": _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01",
    "W_2007_2016": _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2007_2016_01",
    "W_2006_2026": _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2006_2026_01",
}
FILL_SPEC = {
    "signal": "T Close",
    "execution": "T+1 Close",
    "deal_price": "raw_close",
    "align_to": "LightGBM deal_price=close with pred shift=1",
    "cost": "COST_V1",
    "unchanged": "A/B, CSI300 PIT, Top10 EW, 21d grid, 100k/200k, lot 100",
}


def _jsonable(value):
    """把 numpy / NaN 收成可写入 JSON 的数。"""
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
    if isinstance(value, pd.Timestamp):
        return str(value.date())
    return value


def _sha256_file(path: Path) -> str:
    """计算文件指纹。"""
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def _write_json(path: Path, payload: dict) -> None:
    """只写入本实验目录。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_jsonable(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def _write_csv(path: Path, rows: Sequence[dict], fieldnames: Sequence[str]) -> None:
    """按指定列写出 CSV。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def _restore_hist_engine(hist_end: str) -> None:
    """hist_2006 导入时会改写 hist_engine 日期；每窗运行前恢复。"""
    hist_engine.LOAD_START = HIST_LOAD_START
    hist_engine.HIST_END = hist_end


def _price_at(wide: pd.DataFrame, ts: pd.Timestamp, code: str) -> float:
    """取宽表某日某代码；缺失返回 NaN。"""
    col = str(code).strip().lower()
    if ts not in wide.index or col not in wide.columns:
        return float("nan")
    try:
        return float(wide.at[ts, col])
    except (TypeError, ValueError):
        return float("nan")


def _snapshot_orig_packages() -> Dict[str, str]:
    """只读记录原 T+1 Open 包指纹，确认本实验没有覆盖它们。"""
    out: Dict[str, str] = {}
    for window_id, root in ORIG_PACKAGES.items():
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_file():
                out[f"{window_id}/{path.relative_to(root)}"] = _sha256_file(path)
    return out


def _picks_match_original(window_id: str, picks: Sequence[dict]) -> Tuple[bool, int]:
    """名单必须与原 T+1 Open 包逐期一致，只允许改成交价。"""
    path = ORIG_PACKAGES[window_id] / "signal_picks.json"
    original = json.loads(path.read_text(encoding="utf-8")).get("picks") or []
    mismatch = 0
    if len(original) != len(picks):
        mismatch += abs(len(original) - len(picks))
    for left, right in zip(original, picks):
        if str(left.get("signal_date")) != str(right.get("signal_date")):
            mismatch += 1
            continue
        if str(left.get("exec_date")) != str(right.get("exec_date")):
            mismatch += 1
            continue
        if str(left.get("selected_strategy")) != str(right.get("selected_strategy")):
            mismatch += 1
            continue
        if [str(x).lower() for x in (left.get("top10") or [])] != [
            str(x).lower() for x in (right.get("top10") or [])
        ]:
            mismatch += 1
    return mismatch == 0, mismatch


def _run_book_close(
    capital: float,
    days: Sequence[pd.Timestamp],
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]],
    factor: pd.DataFrame,
    raw_close: pd.DataFrame,
) -> Dict[str, object]:
    """收盘成交账本。

    调仓日先按旧持仓计到当日收盘，再按当日原始收盘价卖出/买入。
    这样 T 收盘信号在 T+1 收盘成交，与 qlib deal_price=close 且 pred shift=1 对齐。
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
    close_fill_count = 0
    non_close_fill_count = 0

    def tradable(ts: pd.Timestamp, code: str) -> Tuple[bool, float]:
        """能成交：当日原始收盘价为正。"""
        px = _price_at(raw_close, ts, code)
        return bool(np.isfinite(px) and px > 0), px

    def mark_close(ts: pd.Timestamp) -> float:
        """按原始收盘估值；停牌沿用上一有效收盘。"""
        invested = 0.0
        for code, sh in shares.items():
            if sh <= 0:
                continue
            px = _price_at(raw_close, ts, code)
            if np.isfinite(px) and px > 0:
                last_close[code] = px
            elif code in last_close:
                px = last_close[code]
            if np.isfinite(px) and px > 0:
                invested += sh * px
        return cash + invested

    for i, ts in enumerate(days):
        day_buys: List[str] = []
        day_sells: List[Dict[str, object]] = []
        plan = plans.get(ts)
        if plan is not None:
            if i <= 0:
                raise RuntimeError(f"{ts.date()} 是窗口首日，不能作为 T+1 收盘成交日")
            signal_day = days[i - 1]
            top = plan
            top_set = {code for code, _v in top}
            target_total += len(top)
            target_untradable += sum(1 for code, _v in top if not tradable(ts, code)[0])
            # 先让旧持仓走到当日收盘，再用收盘权益做等权目标。
            equity = mark_close(ts)
            target_value = equity / TOPK
            buy_notional = 0.0
            sell_notional = 0.0
            held_codes = [c for c, sh in shares.items() if sh > 0 and c not in top_set]

            def exit_key(code: str) -> Tuple[float, str]:
                """因子低的先卖；没有因子的放在最低。"""
                value = _price_at(factor, signal_day, code)
                if not np.isfinite(value):
                    value = -1e300
                return (value, code)

            for code in sorted(held_codes, key=exit_key):
                ok, px = tradable(ts, code)
                sh = int(shares.get(code, 0))
                if sh <= 0:
                    continue
                if not ok:
                    untradable_count += 1
                    continue
                notional = sh * px
                comm, stamp, total, _hit = order_cost(ts, "sell", notional)
                if total <= 0 and notional > 0:
                    fee_missing += 1
                cash += notional - total
                commission_total += comm
                stamp_total += stamp
                sell_notional += notional
                shares[code] = 0
                close_fill_count += 1
                day_sells.append({"code": code, "amount": int(sh), "price": float(px)})
            for code, _value in top:
                ok, px = tradable(ts, code)
                if not ok:
                    untradable_count += 1
                    continue
                desired, reason = lots_from_target(target_value, px, lot_size=LOT)
                if desired <= 0 or reason == "lot_floor":
                    lot_floor_count += 1
                    continue
                held_before = int(shares.get(code, 0))
                need = desired - held_before
                if need <= 0:
                    continue
                buy = hist_engine._affordable_lots(cash, px, need)
                if buy <= 0:
                    continue
                if buy % LOT != 0:
                    lot_violations += 1
                notional = buy * px
                comm, stamp, total, _hit = order_cost(ts, "buy", notional)
                if total <= 0 and notional > 0:
                    fee_missing += 1
                cash -= notional + total
                commission_total += comm
                stamp_total += stamp
                buy_notional += notional
                shares[code] = held_before + buy
                close_fill_count += 1
                if held_before == 0:
                    day_buys.append(code)
            if equity > 0:
                one_way_sum += (buy_notional + sell_notional) / (2.0 * equity)
        equity_close = mark_close(ts)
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
        "books": books,
        "lot_violations": int(lot_violations),
        "fee_missing_count": int(fee_missing),
        "negative_cash_days": int(neg_cash_days),
        "target_untradable_count": int(target_untradable),
        "target_total_count": int(target_total),
        "close_fill_count": int(close_fill_count),
        "non_close_fill_count": int(non_close_fill_count),
    }


def _prepare_oos() -> dict:
    """OOS 窗：直接复用原 EPDELTA 名单与计划。"""
    prepared = ep_oos.prepare_oos_inputs()
    days = prepared["oos_days"]
    if str(days[0].date()) != OOS_START or str(days[-1].date()) != OOS_END:
        raise RuntimeError(f"OOS 窗口首末日不符: {days[0].date()}~{days[-1].date()}")
    return {
        "window_id": "W_2023_2026",
        "window_start": OOS_START,
        "window_end": OOS_END,
        "days": days,
        "bench": prepared["bench_oos"],
        "raw_close": prepared["raw_close"],
        "decisions": prepared["decisions"],
        "plans": prepared["plans"],
        "picks": prepared["picks"],
        "active_factor": prepared["active_factor"],
        "yearly_fn": oos_engine._yearly_excess,
        "excess_fn": oos_engine._excess,
    }


def _prepare_2007() -> dict:
    """2007-2016 窗：恢复 hist 引擎结束日后，按原规则重建名单。"""
    _restore_hist_engine(HIST2007_END)
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    hist_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, HIST2007_START, HIST2007_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, HIST_LOAD_START, HIST2007_END)]
    warm_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, HIST_LOAD_START, "2006-12-29")]
    span = warm_days + hist_days
    records, _bad = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    _f_a_unused, f_b, _adj, _raw_open, raw_close, _volume, close_w, vwap_w, bench_full = hist_engine._load(
        symbols
    )
    for frame in (f_b, raw_close, close_w, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()
        frame.columns = [str(c).strip().lower() for c in frame.columns]
    bench_full.index = pd.to_datetime(bench_full.index).normalize()
    decisions = hist_engine._decide_regimes(bench_full, full_cal, hist_days)
    ep_w, pit, not_susp = ep_2007._build_ep_panel(HIST2007_START, HIST2007_END)
    plans, picks = ep_2007._build_plans(f_b, members, hist_days, decisions, ep_w, pit, not_susp)
    ep_scores = ep_2007._ep_score_frame(ep_w, pit, not_susp, decisions)
    active_factor = ep_2007._active_factor_frame(f_b, ep_scores, decisions, hist_days)
    bench = bench_full.reindex(hist_days)
    bench.index = pd.to_datetime(bench.index).normalize()
    return {
        "window_id": "W_2007_2016",
        "window_start": HIST2007_START,
        "window_end": HIST2007_END,
        "days": hist_days,
        "bench": bench,
        "raw_close": raw_close,
        "decisions": decisions,
        "plans": plans,
        "picks": picks,
        "active_factor": active_factor,
        "yearly_fn": hist_engine._yearly_excess,
        "excess_fn": hist_engine._excess,
    }


def _prepare_2006() -> dict:
    """2006-2026 窗：恢复长窗末日后复用原 prepare。"""
    _restore_hist_engine(HIST2006_END)
    prepared = ep_2006.prepare_hist_inputs()
    days = prepared["hist_days"]
    if str(days[0].date()) != HIST2006_START or str(days[-1].date()) != HIST2006_END:
        raise RuntimeError(f"2006 窗口首末日不符: {days[0].date()}~{days[-1].date()}")
    grid_ok, grid_info = ep_2006._grid_aligned(prepared["calendar_np"], days, prepared["decisions"])
    if not grid_ok:
        raise RuntimeError(f"2006 窗 21 日网格未对齐: {grid_info}")
    return {
        "window_id": "W_2006_2026",
        "window_start": HIST2006_START,
        "window_end": HIST2006_END,
        "days": days,
        "bench": prepared["bench_hist"],
        "raw_close": prepared["raw_close"],
        "decisions": prepared["decisions"],
        "plans": prepared["plans"],
        "picks": prepared["picks"],
        "active_factor": prepared["active_factor"],
        "yearly_fn": ep_2006._yearly_excess,
        "excess_fn": hist_engine._excess,
    }


def _orig_open_summary(window_id: str) -> dict:
    """只读原 T+1 Open 包的超额，不重跑。"""
    root = ORIG_PACKAGES[window_id]
    if window_id == "W_2023_2026":
        excess = json.loads((root / "excess_oos.json").read_text(encoding="utf-8"))
        p100 = json.loads((root / "portfolio_oos_100k.json").read_text(encoding="utf-8"))
        p200 = json.loads((root / "portfolio_oos_200k.json").read_text(encoding="utf-8"))
    else:
        excess = json.loads((root / "excess_hist.json").read_text(encoding="utf-8"))
        p100 = json.loads((root / "portfolio_hist_100k.json").read_text(encoding="utf-8"))
        p200 = json.loads((root / "portfolio_hist_200k.json").read_text(encoding="utf-8"))
    return {
        "100k": {
            "annual_return": p100.get("annual_return"),
            "annual_net_excess": excess.get("annual_net_excess_100k"),
            "account_max_drawdown": p100.get("account_max_drawdown"),
        },
        "200k": {
            "annual_return": p200.get("annual_return"),
            "annual_net_excess": excess.get("annual_net_excess_200k"),
            "account_max_drawdown": p200.get("account_max_drawdown"),
        },
        "index_annual_return": excess.get("index_annual_return_100k"),
    }


def _trade_rows(books: Sequence[dict], decisions: Sequence[Dict[str, object]], raw_close: pd.DataFrame) -> List[dict]:
    """由持仓账本还原收盘成交。"""
    exec_to_signal = {str(dec["exec_date"]): dec for dec in decisions}
    prev_shares: Dict[str, int] = {}
    rows: List[dict] = []
    for book in books:
        trade_date = str(book["date"])
        dec = exec_to_signal.get(trade_date)
        ts = pd.Timestamp(trade_date)
        sold = {str(item["code"]).lower(): item for item in (book.get("sells") or [])}
        now_shares = {str(k).lower(): int(v) for k, v in (book.get("shares") or {}).items()}
        for code, item in sold.items():
            shares = int(item.get("amount") or 0)
            price = float(item.get("price") or float("nan"))
            close_px = _price_at(raw_close, ts, code)
            notional = shares * price if np.isfinite(price) else 0.0
            _comm, _stamp, fee, _hit = order_cost(ts, "sell", notional) if notional > 0 else (0, 0, 0, False)
            rows.append(
                {
                    "signal_date": str(dec["signal_date"]) if dec else "",
                    "trade_date": trade_date,
                    "code": code,
                    "side": "sell",
                    "shares": shares,
                    "price": price if np.isfinite(price) else None,
                    "raw_close": close_px if np.isfinite(close_px) else None,
                    "price_equals_close": bool(
                        np.isfinite(price) and np.isfinite(close_px) and abs(price - close_px) < 1e-10
                    ),
                    "fee": float(fee),
                }
            )
        for code, shares_now in now_shares.items():
            bought = shares_now - int(prev_shares.get(code, 0))
            if bought <= 0:
                continue
            price = _price_at(raw_close, ts, code)
            notional = bought * price if np.isfinite(price) else 0.0
            _comm, _stamp, fee, _hit = order_cost(ts, "buy", notional) if notional > 0 else (0, 0, 0, False)
            rows.append(
                {
                    "signal_date": str(dec["signal_date"]) if dec else "",
                    "trade_date": trade_date,
                    "code": code,
                    "side": "buy",
                    "shares": int(bought),
                    "price": float(price) if np.isfinite(price) else None,
                    "raw_close": float(price) if np.isfinite(price) else None,
                    "price_equals_close": bool(np.isfinite(price) and price > 0),
                    "fee": float(fee),
                }
            )
        prev_shares = now_shares
    return rows


def _run_window(prepared: dict) -> dict:
    """跑一个窗口的两档资金并落盘。"""
    window_id = prepared["window_id"]
    out = OUT_ROOT / window_id
    out.mkdir(parents=True, exist_ok=True)
    days = prepared["days"]
    bench = prepared["bench"]
    decisions = prepared["decisions"]
    plans = prepared["plans"]
    picks_ok, pick_mismatch = _picks_match_original(window_id, prepared["picks"])
    if not picks_ok:
        raise RuntimeError(f"{window_id} 名单与原 T+1 Open 包不一致: mismatch={pick_mismatch}")
    if str(days[0].date()) != prepared["window_start"] or str(days[-1].date()) != prepared["window_end"]:
        raise RuntimeError(
            f"{window_id} 窗口首末日不符: {days[0].date()}~{days[-1].date()}"
        )
    b0 = float(bench.iloc[0]) if len(bench) else float("nan")
    b1 = float(bench.iloc[-1]) if len(bench) else float("nan")
    orig = _orig_open_summary(window_id)
    summaries = {}
    yearly_payload: Dict[str, object] = {}
    all_trades: List[dict] = []
    non_close = 0
    for capital in CAPITALS:
        label = "100k" if capital == 100_000 else "200k"
        print(f"{window_id} close-fill book {label}", flush=True)
        stats = _run_book_close(
            capital, days, plans, prepared["active_factor"], prepared["raw_close"]
        )
        n_ret = int(stats["n_daily_returns"])
        index_ann = (
            (b1 / b0) ** (252.0 / n_ret) - 1.0
            if n_ret and b0 > 0 and np.isfinite(b0) and np.isfinite(b1)
            else float("nan")
        )
        port_ann = float(stats["annual_return"])
        extra = prepared["excess_fn"](stats["returns"], bench, port_ann)
        yearly = prepared["yearly_fn"](stats["nav"], bench)
        yearly_payload[f"yearly_net_excess_{label}"] = yearly["yearly_net_excess"]
        yearly_payload[f"yearly_n_days_{label}"] = yearly["yearly_n_days"]
        annual_net_excess = (
            port_ann - index_ann if np.isfinite(port_ann) and np.isfinite(index_ann) else None
        )
        trades = _trade_rows(stats["books"], decisions, prepared["raw_close"])
        bad_fill = sum(1 for row in trades if not row["price_equals_close"])
        non_close += bad_fill
        for row in trades:
            row["capital"] = int(capital)
        all_trades.extend(trades)
        summary = {
            "experiment_id": EXPERIMENT_ID,
            "window_id": window_id,
            "window_start": prepared["window_start"],
            "window_end": prepared["window_end"],
            "capital": int(capital),
            "fill": FILL_SPEC,
            "annual_return": stats["annual_return"],
            "annual_net_excess": annual_net_excess,
            "index_annual_return": index_ann,
            "sharpe": stats["sharpe"],
            "account_max_drawdown": stats["account_max_drawdown"],
            "final_asset": stats["final_asset"],
            "information_ratio": extra["information_ratio"],
            "excess_max_drawdown": extra["excess_max_drawdown"],
            "n_rebalance_days": stats["n_rebalance_days"],
            "n_daily_returns": n_ret,
            "lot_violations": stats["lot_violations"],
            "fee_missing_count": stats["fee_missing_count"],
            "negative_cash_days": stats["negative_cash_days"],
            "lot_floor_count": stats["lot_floor_count"],
            "untradable_count": stats["untradable_count"],
            "close_fill_count": stats["close_fill_count"],
            "non_close_fill_count": bad_fill,
            "open_baseline": orig[label],
            "delta_annual_net_excess_vs_open": (
                None
                if annual_net_excess is None or orig[label]["annual_net_excess"] is None
                else float(annual_net_excess) - float(orig[label]["annual_net_excess"])
            ),
            "paper": False,
            "live": False,
        }
        summaries[label] = summary
        payload = {k: v for k, v in stats.items() if k not in {"returns", "nav", "books"}}
        _write_json(out / f"portfolio_{label}.json", payload)
        _write_json(out / f"summary_{label}.json", summary)
        equity_rows = []
        nav = stats["nav"]
        rets = stats["returns"]
        bench_rets = bench.pct_change()
        for ts in days:
            key = str(ts.date())
            equity_rows.append(
                {
                    "date": key,
                    "nav": float(nav.loc[ts]) if ts in nav.index else None,
                    "daily_return": float(rets.loc[ts]) if ts in rets.index else None,
                    "benchmark_close": float(bench.loc[ts]) if ts in bench.index else None,
                    "benchmark_return": float(bench_rets.loc[ts]) if ts in bench_rets.index else None,
                }
            )
        _write_csv(
            out / f"daily_equity_{label}.csv",
            equity_rows,
            ["date", "nav", "daily_return", "benchmark_close", "benchmark_return"],
        )
    _write_csv(
        out / "rebalance_trades.csv",
        all_trades,
        [
            "capital",
            "signal_date",
            "trade_date",
            "code",
            "side",
            "shares",
            "price",
            "raw_close",
            "price_equals_close",
            "fee",
        ],
    )
    _write_json(out / "yearly_excess.json", yearly_payload)
    _write_json(out / "signal_picks.json", {"picks": prepared["picks"]})
    _write_json(
        out / "execution_report.json",
        {
            "fill": FILL_SPEC,
            "picks_match_original": picks_ok,
            "pick_mismatch": pick_mismatch,
            "non_close_fill_count": non_close,
            "n_trades": len(all_trades),
        },
    )
    return {
        "window_id": window_id,
        "summaries": summaries,
        "picks_match_original": picks_ok,
        "non_close_fill_count": non_close,
        "orig": orig,
    }


def _write_report(results: Sequence[dict], forward_ok: bool, orig_ok: bool) -> None:
    """内部报告：只写数字与冻结规格。"""
    lines = [
        f"# {EXPERIMENT_ID}",
        "",
        "## 冻结规格",
        "- 唯一变更：成交从 T+1 Open 改为 T+1 Close",
        "- 信号仍是 T Close；名单、切换、21 日网格与原 EPDELTA 包一致",
        "- 费用继续 COST_V1，不改 LightGBM 卖出 15bp",
        "- Paper=NO；Live=NO",
        f"- Forward 未改: {forward_ok}",
        f"- 原 T+1 Open 包未改: {orig_ok}",
        "",
        "## 结果",
    ]
    for item in results:
        lines.append(f"### {item['window_id']}")
        orig = item["orig"]
        lines.append(
            f"- 原 T+1 Open 100k 年化超额: {orig['100k']['annual_net_excess']}"
        )
        for label, summary in item["summaries"].items():
            lines.append(
                f"- 收盘成交 {label}: annual_return={summary['annual_return']}, "
                f"annual_net_excess={summary['annual_net_excess']}, "
                f"delta_vs_open={summary['delta_annual_net_excess_vs_open']}, "
                f"mdd={summary['account_max_drawdown']}"
            )
        lines.append("")
    (OUT_ROOT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    """按冻结口径跑三窗收盘成交诊断。"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--window",
        choices=["W_2023_2026", "W_2007_2016", "W_2006_2026", "ALL"],
        default="ALL",
    )
    args = parser.parse_args()
    before = base.snapshot_forward()
    orig_before = _snapshot_orig_packages()
    loaders = {
        "W_2023_2026": _prepare_oos,
        "W_2007_2016": _prepare_2007,
        "W_2006_2026": _prepare_2006,
    }
    selected = list(loaders) if args.window == "ALL" else [args.window]
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    _write_json(
        OUT_ROOT / "FROZEN_SPEC.json",
        {
            "experiment_id": EXPERIMENT_ID,
            "fill": FILL_SPEC,
            "windows": selected,
            "paper": False,
            "live": False,
        },
    )
    results = []
    for window_id in selected:
        print(f"prepare {window_id}", flush=True)
        prepared = loaders[window_id]()
        results.append(_run_window(prepared))
    after = base.snapshot_forward()
    orig_after = _snapshot_orig_packages()
    forward_ok = before == after and bool(before)
    orig_ok = orig_before == orig_after and bool(orig_before)
    _write_report(results, forward_ok, orig_ok)
    missing = []
    checks = {
        "forward_unchanged": forward_ok,
        "original_packages_unchanged": orig_ok,
        "picks_match_original": all(item["picks_match_original"] for item in results),
        "all_fills_at_close": all(item["non_close_fill_count"] == 0 for item in results),
        "lot_fee_cash_ok": True,
    }
    for item in results:
        for label, summary in item["summaries"].items():
            if (
                int(summary["lot_violations"]) != 0
                or int(summary["fee_missing_count"]) != 0
                or int(summary["negative_cash_days"]) != 0
            ):
                checks["lot_fee_cash_ok"] = False
    for window_id in selected:
        for label in ("100k", "200k"):
            if not (OUT_ROOT / window_id / f"summary_{label}.json").exists():
                missing.append(f"{window_id}/{label}")
    status = "PASS" if all(checks.values()) and not missing else "FAIL"
    gate = {
        "gate": EXPERIMENT_ID,
        "status": status,
        "diagnostic_only": True,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "original_packages_unchanged": orig_ok,
        "checks": checks,
        "missing": missing,
        "windows": selected,
        "fill": FILL_SPEC,
        "results": {
            item["window_id"]: {
                label: {
                    "annual_return": summary["annual_return"],
                    "annual_net_excess": summary["annual_net_excess"],
                    "delta_vs_open": summary["delta_annual_net_excess_vs_open"],
                }
                for label, summary in item["summaries"].items()
            }
            for item in results
        },
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }
    _write_json(OUT_ROOT / "gate.json", gate)
    _write_json(
        OUT_ROOT / "run_manifest.json",
        {
            "experiment_id": EXPERIMENT_ID,
            "code_sha256": _sha256_file(Path(__file__)),
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
            "original_packages_unchanged": orig_ok,
            "checked_at": datetime.now().isoformat(timespec="seconds"),
        },
    )
    print(f"wrote {OUT_ROOT} gate={status} forward_unchanged={forward_ok}", flush=True)


if __name__ == "__main__":
    main()
