#!/usr/bin/env python3
"""REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D__MA50_200_CLOSE。

新实验：只把原策略的切换条件换成 sh000300 收盘均线。
- SMA50(T) > SMA200(T) 且 Close(T) > SMA200(T) → 下一期 B，否则 A
- 窗口不足或收盘缺失/非有限 → A，并记 fallback
- A/B、宇宙、21 日网格、COST_V1、三组回测窗口保持原口径
不覆盖原策略或其它实验结果。Paper=NO，Live=NO，不改 EP Forward，不搜参。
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
from portfolio_share_ledger import order_cost  # noqa: E402

EXPERIMENT_ID = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D__MA50_200_CLOSE"
SHORT_WINDOW = 50
LONG_WINDOW = 200
CAPITALS = (100_000.0, 200_000.0)
# 窗口日期写死。禁止读取可能被其它模块导入时改写的 HIST_END。
OOS_START, OOS_END = "2023-01-03", "2026-12-15"
OOS_LOAD_START = "2016-01-04"
HIST2007_START, HIST2007_END = "2007-01-04", "2016-12-30"
HIST2006_START, HIST2006_END = "2006-03-14", "2026-12-15"
HIST_LOAD_START = "2005-01-04"
OUT_ROOT = _QLIB_EXAMPLES / "factor_lab_output" / EXPERIMENT_ID
DMA_PARAMS = {
    "short_window": SHORT_WINDOW,
    "long_window": LONG_WINDOW,
    "ma_type": "SMA",
    "price": "sh000300_close",
    "rule": "ma50_gt_ma200_and_close_gt_ma200_to_B_else_A",
    "fallback": "A",
}

# 原策略同窗口对照数字，只读，不重跑原包。
BASELINE = {
    "W_2023_2026": {
        "switch_count": 12,
        "100k": {
            "annual_net_excess": 0.20418624634806481,
            "sharpe": 0.9340207863373369,
            "account_max_drawdown": -0.2104786265883909,
        },
        "200k": {
            "annual_net_excess": 0.18785957113818008,
            "sharpe": 0.8546734532025174,
            "account_max_drawdown": -0.22651018596533445,
        },
    },
    "W_2007_2016": {
        "switch_count": 25,
        "100k": {
            "annual_net_excess": -0.05584620334205004,
            "sharpe": 0.15644775989983997,
            "account_max_drawdown": -0.8450317654483916,
        },
        "200k": {
            "annual_net_excess": -0.06600611942569679,
            "sharpe": 0.13200229514916897,
            "account_max_drawdown": -0.8500229332956606,
        },
    },
    "W_2006_2026": {
        "switch_count": 59,
        "100k": {
            "annual_net_excess": -0.04261619437669628,
            "sharpe": 0.24169677951474738,
            "account_max_drawdown": -0.8224559525860329,
        },
        "200k": {
            "annual_net_excess": -0.03258785846356815,
            "sharpe": 0.27537231749412355,
            "account_max_drawdown": -0.8201976407451117,
        },
    },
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
    """计算文件指纹，供 run_manifest 记录代码版本。"""
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def _param_hash() -> str:
    """冻结 DMA 参数哈希；执行中不得改这些字段。"""
    blob = json.dumps(DMA_PARAMS, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _write_json(path: Path, payload: dict) -> None:
    """只写入本实验目录。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_jsonable(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def _write_csv(path: Path, rows: Sequence[dict], fieldnames: Sequence[str]) -> None:
    """按指定列写出 CSV；空表也保留表头。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def _restore_hist_engine(hist_end: str) -> None:
    """hist_2006 模块导入时会改写 hist_engine.HIST_END；每窗运行前恢复本窗结束日。"""
    hist_engine.LOAD_START = "2005-01-04"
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


def _sma_fields(
    bench_full: pd.Series,
    full_calendar: Sequence[pd.Timestamp],
    signal_day: pd.Timestamp,
) -> Tuple[Optional[float], Optional[float], Optional[float], bool, str, int]:
    """信号日 T 收盘后计算 SMA50/SMA200 与当日收盘。窗口右端含 T，禁止使用 T 之后数据。

    返回 (close, sma50, sma200, fallback, fallback_reason, available_history_len)。
    """
    signal = pd.Timestamp(signal_day).normalize()
    cal_index = {pd.Timestamp(ts).normalize(): i for i, ts in enumerate(full_calendar)}
    loc = cal_index.get(signal)
    available = int(loc + 1) if loc is not None else 0
    # SMA200 需要含 T 在内的 200 个交易日收盘。
    if loc is None or loc < LONG_WINDOW - 1:
        return None, None, None, True, "insufficient_history", available

    window_days = [pd.Timestamp(d).normalize() for d in full_calendar[loc - (LONG_WINDOW - 1) : loc + 1]]
    closes: List[float] = []
    bench = bench_full.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    for day in window_days:
        if day not in bench.index:
            return None, None, None, True, "missing_close", available
        value = float(bench.loc[day])
        if not (np.isfinite(value) and value > 0):
            return None, None, None, True, "non_finite_close", available
        closes.append(value)
    if len(closes) != LONG_WINDOW:
        return None, None, None, True, "insufficient_history", available
    close_t = float(closes[-1])
    sma200 = float(np.mean(closes))
    sma50 = float(np.mean(closes[-SHORT_WINDOW:]))
    if not (np.isfinite(close_t) and np.isfinite(sma50) and np.isfinite(sma200)):
        return None, None, None, True, "non_finite_sma", available
    return close_t, sma50, sma200, False, "", available


def _decide_dma(
    orig_decisions: Sequence[Dict[str, object]],
    bench_full: pd.Series,
    full_calendar: Sequence[pd.Timestamp],
) -> List[Dict[str, object]]:
    """沿用原信号/执行日网格，只替换 A/B 映射。原 mom/vol 仅作审计字段。"""
    decisions: List[Dict[str, object]] = []
    for orig in orig_decisions:
        signal = pd.Timestamp(str(orig["signal_date"])).normalize()
        close_t, sma50, sma200, fallback, reason, hist_len = _sma_fields(
            bench_full, full_calendar, signal
        )
        ma50_gt_ma200 = bool(
            (not fallback) and sma50 is not None and sma200 is not None and sma50 > sma200
        )
        close_gt_ma200 = bool(
            (not fallback) and close_t is not None and sma200 is not None and close_t > sma200
        )
        # 两条件同时成立才切 B；任一相等或不足都回 A。
        selected = "B" if (ma50_gt_ma200 and close_gt_ma200) else "A"
        if fallback:
            selected = "A"
            map_reason = "ma_fallback"
        elif sma50 == sma200 or close_t == sma200:
            selected = "A"
            map_reason = "ma_equal_to_A"
        else:
            map_reason = "ma50_ma200_close"
        decisions.append(
            {
                "signal_date": str(orig["signal_date"]),
                "exec_date": str(orig["exec_date"]),
                "selected_strategy": selected,
                "close": close_t,
                "sma50": sma50,
                "sma200": sma200,
                "ma50_gt_ma200": ma50_gt_ma200,
                "close_gt_ma200": close_gt_ma200,
                "fallback_flag": 1 if fallback else 0,
                "fallback_reason": reason if fallback else "",
                "available_history_len": hist_len,
                "index_mom_63d": orig.get("index_mom_63d"),
                "index_vol_63d": orig.get("index_vol_63d"),
                "index_vol_252d": orig.get("index_vol_252d"),
                "regime_window_missing": bool(fallback),
                "reason": map_reason,
            }
        )
    return decisions


def _switch_dates(decisions: Sequence[Dict[str, object]]) -> List[str]:
    """沿用原定义：相邻信号日子策略变化记一次切换，日期取后一日信号日。"""
    out: List[str] = []
    for i in range(1, len(decisions)):
        if decisions[i]["selected_strategy"] != decisions[i - 1]["selected_strategy"]:
            out.append(str(decisions[i]["signal_date"]))
    return out


def _active_by_day(
    decisions: Sequence[Dict[str, object]],
    days: Sequence[pd.Timestamp],
) -> Dict[str, str]:
    """执行日（含）到下一执行日前一日，标记当期子策略。"""
    date_map = {str(ts.date()): ts for ts in days}
    day_index = {ts: i for i, ts in enumerate(days)}
    active: Dict[str, str] = {}
    for i, dec in enumerate(decisions):
        exec_day = date_map[str(dec["exec_date"])]
        if i + 1 < len(decisions):
            next_exec = date_map[str(decisions[i + 1]["exec_date"])]
            end_loc = day_index[next_exec] - 1
        else:
            end_loc = len(days) - 1
        start_loc = day_index[exec_day]
        for loc in range(start_loc, end_loc + 1):
            active[str(days[loc].date())] = str(dec["selected_strategy"])
    if days:
        first = str(days[0].date())
        active.setdefault(first, str(decisions[0]["selected_strategy"]) if decisions else "")
    return active


def _signal_log_rows(decisions: Sequence[Dict[str, object]]) -> List[dict]:
    """DeepSeek 要求的调仓信号日志。"""
    rows = []
    for dec in decisions:
        rows.append(
            {
                "signal_date": dec["signal_date"],
                "trade_date": dec["exec_date"],
                "close": dec.get("close"),
                "ma50": dec.get("sma50"),
                "ma200": dec.get("sma200"),
                "ma50_gt_ma200": int(bool(dec.get("ma50_gt_ma200"))),
                "close_gt_ma200": int(bool(dec.get("close_gt_ma200"))),
                "assigned_substrategy": dec["selected_strategy"],
                "fallback_flag": int(dec.get("fallback_flag") or 0),
                "fallback_reason": dec.get("fallback_reason") or "",
                "available_history_len": dec.get("available_history_len"),
            }
        )
    return rows


def _equity_rows(
    stats: dict,
    bench: pd.Series,
    days: Sequence[pd.Timestamp],
    decisions: Sequence[Dict[str, object]],
) -> List[dict]:
    """日净值明细。首日无日收益。"""
    nav: pd.Series = stats["nav"]
    rets: pd.Series = stats["returns"]
    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    bench_rets = bench.pct_change()
    active = _active_by_day(decisions, days)
    rebalance_days = {str(dec["exec_date"]) for dec in decisions}
    rows = []
    for ts in days:
        key = str(ts.date())
        rows.append(
            {
                "date": key,
                "nav": float(nav.loc[ts]) if ts in nav.index else None,
                "daily_return": float(rets.loc[ts]) if ts in rets.index else None,
                "benchmark_close": float(bench.loc[ts]) if ts in bench.index else None,
                "benchmark_return": float(bench_rets.loc[ts]) if ts in bench_rets.index else None,
                "active_substrategy": active.get(key, ""),
                "rebalance_flag": 1 if key in rebalance_days else 0,
            }
        )
    return rows


def _trade_rows(
    books: Sequence[dict],
    decisions: Sequence[Dict[str, object]],
    raw_open: pd.DataFrame,
) -> List[dict]:
    """由持仓账本还原成交。卖出用账本记录的开盘价；买入用当日原始开盘价。"""
    exec_to_signal = {str(dec["exec_date"]): dec for dec in decisions}
    prev_shares: Dict[str, int] = {}
    rows: List[dict] = []
    for book in books:
        trade_date = str(book["date"])
        dec = exec_to_signal.get(trade_date)
        assigned = str(dec["selected_strategy"]) if dec else ""
        signal_date = str(dec["signal_date"]) if dec else ""
        ts = pd.Timestamp(trade_date)
        sold = {str(item["code"]).lower(): item for item in (book.get("sells") or [])}
        now_shares = {str(k).lower(): int(v) for k, v in (book.get("shares") or {}).items()}
        for code, item in sold.items():
            shares = int(item.get("amount") or 0)
            price = float(item.get("price") or float("nan"))
            notional = shares * price if np.isfinite(price) else 0.0
            _comm, _stamp, fee, _hit = order_cost(ts, "sell", notional) if notional > 0 else (0, 0, 0, False)
            rows.append(
                {
                    "signal_date": signal_date,
                    "trade_date": trade_date,
                    "assigned_substrategy": assigned,
                    "code": code,
                    "side": "sell",
                    "shares": shares,
                    "price": price if np.isfinite(price) else None,
                    "fee": float(fee),
                    "reason": "exit_not_in_top",
                }
            )
        for code, shares_now in now_shares.items():
            held_before = int(prev_shares.get(code, 0))
            bought = shares_now - held_before
            if bought <= 0:
                continue
            price = _price_at(raw_open, ts, code)
            notional = bought * price if np.isfinite(price) else 0.0
            _comm, _stamp, fee, _hit = order_cost(ts, "buy", notional) if notional > 0 else (0, 0, 0, False)
            rows.append(
                {
                    "signal_date": signal_date,
                    "trade_date": trade_date,
                    "assigned_substrategy": assigned,
                    "code": code,
                    "side": "buy",
                    "shares": int(bought),
                    "price": float(price) if np.isfinite(price) else None,
                    "fee": float(fee),
                    "reason": "enter_or_add",
                }
            )
        prev_shares = now_shares
    return rows


def _delta(new_value, old_value):
    """同窗口同资金档差值；缺数则空。"""
    if new_value is None or old_value is None:
        return None
    try:
        left = float(new_value)
        right = float(old_value)
    except (TypeError, ValueError):
        return None
    if not (np.isfinite(left) and np.isfinite(right)):
        return None
    return left - right


def _prepare_oos() -> dict:
    """OOS 窗：复用原加载，但决策和计划按 DMA 重算。"""
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    oos_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_LOAD_START, OOS_END)]
    span = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, "2017-01-03", OOS_END)]
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    _f_a_unused, f_b, _adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = oos_engine._load(
        symbols
    )
    for frame in (f_b, raw_open, raw_close, close_w, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()
        frame.columns = [str(c).strip().lower() for c in frame.columns]
    bench_full.index = pd.to_datetime(bench_full.index).normalize()
    orig = oos_engine._decide_regimes(bench_full, full_cal, oos_days)
    decisions = _decide_dma(orig, bench_full, full_cal)
    ep_w, pit, not_susp = ep_oos._build_ep_panel(OOS_END)
    plans, picks = ep_oos._build_plans(f_b, members, oos_days, decisions, ep_w, pit, not_susp)
    ep_scores = ep_oos._ep_score_frame(ep_w, pit, not_susp, decisions)
    active_factor = ep_oos._active_factor_frame(f_b, ep_scores, decisions, oos_days)
    bench = bench_full.reindex(oos_days)
    bench.index = pd.to_datetime(bench.index).normalize()
    return {
        "window_id": "W_2023_2026",
        "window_start": OOS_START,
        "window_end": OOS_END,
        "days": oos_days,
        "bench": bench,
        "bench_full": bench_full,
        "raw_open": raw_open,
        "raw_close": raw_close,
        "decisions": decisions,
        "plans": plans,
        "picks": picks,
        "active_factor": active_factor,
        "run_book": oos_engine._run_book,
        "yearly_fn": oos_engine._yearly_excess,
        "period_fn": oos_engine._period_perf,
        "excess_fn": oos_engine._excess,
        "bad_lines": bad_lines,
        "load_start": OOS_LOAD_START,
    }


def _prepare_2007() -> dict:
    """2007-2016 窗：恢复 hist 引擎结束日后再加载。日期一律用本文件冻结常量。"""
    _restore_hist_engine(HIST2007_END)
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    hist_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, HIST2007_START, HIST2007_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, HIST_LOAD_START, HIST2007_END)]
    warm_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, ep_2007.LOAD_START, "2006-12-29")]
    span = warm_days + hist_days
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    _f_a_unused, f_b, _adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = hist_engine._load(
        symbols
    )
    for frame in (f_b, raw_open, raw_close, close_w, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()
        frame.columns = [str(c).strip().lower() for c in frame.columns]
    bench_full.index = pd.to_datetime(bench_full.index).normalize()
    orig = hist_engine._decide_regimes(bench_full, full_cal, hist_days)
    decisions = _decide_dma(orig, bench_full, full_cal)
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
        "bench_full": bench_full,
        "raw_open": raw_open,
        "raw_close": raw_close,
        "decisions": decisions,
        "plans": plans,
        "picks": picks,
        "active_factor": active_factor,
        # hist_engine._run_book 不支持 record_books；成交明细改用同账本、带 books 导出的实现。
        "run_book": ep_2006._run_book,
        "yearly_fn": hist_engine._yearly_excess,
        "period_fn": hist_engine._period_perf,
        "excess_fn": hist_engine._excess,
        "bad_lines": bad_lines,
        "load_start": HIST_LOAD_START,
    }


def _prepare_2006() -> dict:
    """2006-2026 窗：hist 引擎结束日改回长窗末日。"""
    _restore_hist_engine(HIST2006_END)
    prepared = ep_2006.prepare_hist_inputs()
    orig = list(prepared["decisions"])
    decisions = _decide_dma(orig, prepared["bench_full"], prepared["full_cal"])
    plans, picks = ep_2006._build_plans(
        prepared["f_b"],
        prepared["members"],
        prepared["hist_days"],
        decisions,
        prepared["ep_w"],
        prepared["pit"],
        prepared["not_susp"],
    )
    ep_scores = ep_2006._ep_score_frame(prepared["ep_w"], prepared["pit"], prepared["not_susp"], decisions)
    active_factor = ep_2006._active_factor_frame(
        prepared["f_b"], ep_scores, decisions, prepared["hist_days"]
    )
    return {
        "window_id": "W_2006_2026",
        "window_start": HIST2006_START,
        "window_end": HIST2006_END,
        "days": prepared["hist_days"],
        "bench": prepared["bench_hist"],
        "bench_full": prepared["bench_full"],
        "raw_open": prepared["raw_open"],
        "raw_close": prepared["raw_close"],
        "decisions": decisions,
        "plans": plans,
        "picks": picks,
        "active_factor": active_factor,
        "run_book": ep_2006._run_book,
        "yearly_fn": ep_2006._yearly_excess,
        "period_fn": hist_engine._period_perf,
        "excess_fn": hist_engine._excess,
        "bad_lines": prepared["bad_lines"],
        "load_start": HIST_LOAD_START,
        "calendar_np": prepared["calendar_np"],
    }


def _run_window(prepared: dict, forward_ok: bool) -> dict:
    """跑一个窗口的两档资金，并落盘 DeepSeek 要求的结果文件。"""
    window_id = prepared["window_id"]
    out = OUT_ROOT / window_id
    out.mkdir(parents=True, exist_ok=True)
    days = prepared["days"]
    bench = prepared["bench"]
    decisions = prepared["decisions"]
    plans = prepared["plans"]
    switch_dates = _switch_dates(decisions)
    a_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "A"))
    b_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "B"))
    fallback_dates = [str(d["signal_date"]) for d in decisions if int(d.get("fallback_flag") or 0) == 1]
    if a_periods + b_periods != len(decisions):
        raise RuntimeError(f"{window_id} a_periods+b_periods != n_decisions")
    if len(plans) != len(decisions):
        raise RuntimeError(f"{window_id} 计划数与决策数不一致")
    if str(days[0].date()) != prepared["window_start"] or str(days[-1].date()) != prepared["window_end"]:
        raise RuntimeError(
            f"{window_id} 窗口首末日不符: {days[0].date()}~{days[-1].date()} "
            f"期望 {prepared['window_start']}~{prepared['window_end']}"
        )

    # 2006 窗额外核对 21 日网格仍对齐原锚定。
    if window_id == "W_2006_2026":
        grid_ok, grid_info = ep_2006._grid_aligned(prepared["calendar_np"], days, decisions)
        if not grid_ok:
            raise RuntimeError(f"2006 窗 21 日网格未对齐: {grid_info}")

    b0 = float(bench.iloc[0]) if len(bench) else float("nan")
    b1 = float(bench.iloc[-1]) if len(bench) else float("nan")
    bench_rets = bench.pct_change()
    benchmark_missing = int((~np.isfinite(bench.to_numpy(dtype=float))).sum())
    baseline = BASELINE[window_id]
    summaries = {}
    all_trades: List[dict] = []
    period_stats = None
    yearly_payload: Dict[str, object] = {}

    _write_csv(
        out / "rebalance_signal_log.csv",
        _signal_log_rows(decisions),
        [
            "signal_date",
            "trade_date",
            "close",
            "ma50",
            "ma200",
            "ma50_gt_ma200",
            "close_gt_ma200",
            "assigned_substrategy",
            "fallback_flag",
            "fallback_reason",
            "available_history_len",
        ],
    )

    for capital in CAPITALS:
        label = "100k" if capital == 100_000 else "200k"
        print(f"{window_id} run book {label}", flush=True)
        stats = prepared["run_book"](
            capital,
            days,
            plans,
            prepared["active_factor"],
            prepared["raw_open"],
            prepared["raw_close"],
            record_books=True,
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
        if period_stats is None:
            period_stats = prepared["period_fn"](decisions, stats["returns"], bench_rets, days)
        annual_net_excess = (
            port_ann - index_ann if np.isfinite(port_ann) and np.isfinite(index_ann) else None
        )
        base_cap = baseline[label]
        summary = {
            "experiment_id": EXPERIMENT_ID,
            "window_id": window_id,
            "window_start": prepared["window_start"],
            "window_end": prepared["window_end"],
            "capital": int(capital),
            "annual_net_excess": annual_net_excess,
            "annual_return": stats["annual_return"],
            "sharpe": stats["sharpe"],
            "account_max_drawdown": stats["account_max_drawdown"],
            "final_asset": stats["final_asset"],
            "index_annual_return": index_ann,
            "information_ratio": extra["information_ratio"],
            "excess_max_drawdown": extra["excess_max_drawdown"],
            "switch_count": int(len(switch_dates)),
            "a_periods": a_periods,
            "b_periods": b_periods,
            "n_rebalance_days": int(stats["n_rebalance_days"]),
            "n_daily_returns": n_ret,
            "A_period_return": period_stats.get("A_period_return"),
            "A_period_excess": period_stats.get("A_period_excess"),
            "B_period_return": period_stats.get("B_period_return"),
            "B_period_excess": period_stats.get("B_period_excess"),
            "yearly_net_excess": yearly["yearly_net_excess"],
            "switch_dates": switch_dates,
            "dma_params": DMA_PARAMS,
            "fallback_count": int(len(fallback_dates)),
            "fallback_dates": fallback_dates,
            "delta_annual_net_excess": _delta(annual_net_excess, base_cap["annual_net_excess"]),
            "delta_sharpe": _delta(stats["sharpe"], base_cap["sharpe"]),
            "delta_account_max_drawdown": _delta(
                stats["account_max_drawdown"], base_cap["account_max_drawdown"]
            ),
            "delta_switch_count": int(len(switch_dates)) - int(baseline["switch_count"]),
            "lot_violations": stats["lot_violations"],
            "fee_missing_count": stats["fee_missing_count"],
            "negative_cash_days": stats["negative_cash_days"],
            "benchmark_missing_days": benchmark_missing,
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
        }
        summaries[label] = summary
        _write_json(out / f"summary_{label}.json", summary)
        _write_json(
            out / f"portfolio_{label}.json",
            {k: v for k, v in stats.items() if k not in {"returns", "nav", "books"}},
        )
        _write_csv(
            out / f"daily_equity_{label}.csv",
            _equity_rows(stats, bench, days, decisions),
            [
                "date",
                "nav",
                "daily_return",
                "benchmark_close",
                "benchmark_return",
                "active_substrategy",
                "rebalance_flag",
            ],
        )
        trades = _trade_rows(stats.get("books") or [], decisions, prepared["raw_open"])
        for row in trades:
            row["capital"] = int(capital)
        all_trades.extend(trades)

    _write_csv(
        out / "rebalance_trades.csv",
        all_trades,
        [
            "capital",
            "signal_date",
            "trade_date",
            "assigned_substrategy",
            "code",
            "side",
            "shares",
            "price",
            "fee",
            "reason",
        ],
    )
    _write_json(out / "yearly_excess.json", yearly_payload)
    _write_json(
        out / "regime_report.json",
        {
            "experiment_id": EXPERIMENT_ID,
            "dma_params": DMA_PARAMS,
            "switch_count": int(len(switch_dates)),
            "switch_dates": switch_dates,
            "a_periods": a_periods,
            "b_periods": b_periods,
            "n_decisions": int(len(decisions)),
            "fallback_count": int(len(fallback_dates)),
            "fallback_dates": fallback_dates,
            "regime_decision_log": decisions,
            "A_period_return": None if period_stats is None else period_stats.get("A_period_return"),
            "A_period_excess": None if period_stats is None else period_stats.get("A_period_excess"),
            "B_period_return": None if period_stats is None else period_stats.get("B_period_return"),
            "B_period_excess": None if period_stats is None else period_stats.get("B_period_excess"),
            "regime_rule": "SMA50(T)>SMA200(T) 且 Close(T)>SMA200(T) → 下一期 B；否则 A；窗口不足或收盘缺失 → A",
        },
    )
    _write_json(out / "signal_picks.json", {"picks": prepared["picks"]})
    return {"window_id": window_id, "summaries": summaries, "yearly": yearly_payload}


def _write_manifest(windows: Sequence[str], forward_ok: bool) -> None:
    """记录数据与代码指纹，不写本地绝对路径到对外摘要以外的内部清单可以保留路径。"""
    calendar_path = base.QLIB_DATA / "calendars" / "day.txt"
    inst_path = base.QLIB_DATA / "instruments" / "csi300.txt"
    code_files = [
        Path(__file__),
        Path(ep_oos.__file__),
        Path(ep_2007.__file__),
        Path(ep_2006.__file__),
        Path(oos_engine.__file__),
        Path(hist_engine.__file__),
    ]
    payload = {
        "experiment_id": EXPERIMENT_ID,
        "dma_params": DMA_PARAMS,
        "param_hash": _param_hash(),
        "windows": list(windows),
        "capitals": [100000, 200000],
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "calendar_sha256": _sha256_file(calendar_path) if calendar_path.exists() else None,
        "csi300_instruments_sha256": _sha256_file(inst_path) if inst_path.exists() else None,
        "code_sha256": {p.name: _sha256_file(p) for p in code_files if p.exists()},
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }
    _write_json(OUT_ROOT / "run_manifest.json", payload)


def _write_report(results: Sequence[dict], forward_ok: bool) -> None:
    """内部报告：只写数字与冻结规格，不把本文件发给外部模型。"""
    lines = [
        f"# {EXPERIMENT_ID}",
        "",
        "## 冻结规格",
        "- 唯一变更：切换条件改为 sh000300 收盘 SMA50/SMA200 且收盘相对 SMA200",
        "- SMA50(T)>SMA200(T) 且 Close(T)>SMA200(T) → 下一期 B；否则 A；相等 → A",
        "- 窗口不足或收盘缺失/非有限 → A，记 fallback",
        "- A=EP_Qlib_Delta；B=VWAP_MOM；CSI300 PIT；T Close / T+1 Open；Top10 EW；21 日；COST_V1",
        "- Paper=NO；Live=NO",
        f"- Forward 未改: {forward_ok}",
        "",
        "## 结果",
    ]
    for item in results:
        lines.append(f"### {item['window_id']}")
        for label, summary in item["summaries"].items():
            lines.append(
                f"- {label}: annual_net_excess={summary['annual_net_excess']}, "
                f"sharpe={summary['sharpe']}, mdd={summary['account_max_drawdown']}, "
                f"switch_count={summary['switch_count']}, fallback={summary['fallback_count']}"
            )
        lines.append("")
    (OUT_ROOT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    """按冻结均线切换计划跑三组窗口。"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--window",
        choices=["W_2023_2026", "W_2007_2016", "W_2006_2026", "ALL"],
        default="ALL",
    )
    args = parser.parse_args()
    before = base.snapshot_forward()
    loaders = {
        "W_2023_2026": _prepare_oos,
        "W_2007_2016": _prepare_2007,
        "W_2006_2026": _prepare_2006,
    }
    selected = list(loaders) if args.window == "ALL" else [args.window]
    results = []
    for window_id in selected:
        print(f"prepare {window_id}", flush=True)
        prepared = loaders[window_id]()
        after_mid = base.snapshot_forward()
        forward_ok = before == after_mid and bool(before)
        results.append(_run_window(prepared, forward_ok))
    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    _write_manifest(selected, forward_ok)
    _write_report(results, forward_ok)
    gate = {
        "gate": EXPERIMENT_ID,
        "status": "PASS" if forward_ok else "FAIL",
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "windows": selected,
        "dma_params": DMA_PARAMS,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }
    # 交付完整性：三窗两档 summary 都在才算完成。
    missing = []
    for window_id in selected:
        for label in ("100k", "200k"):
            path = OUT_ROOT / window_id / f"summary_{label}.json"
            if not path.exists():
                missing.append(f"{window_id}/{label}")
        for name in ("rebalance_signal_log.csv", "daily_equity_100k.csv", "daily_equity_200k.csv", "rebalance_trades.csv"):
            if not (OUT_ROOT / window_id / name).exists():
                missing.append(f"{window_id}/{name}")
    if missing:
        gate["status"] = "FAIL"
        gate["missing"] = missing
    _write_json(OUT_ROOT / "gate.json", gate)
    print(f"wrote {OUT_ROOT} gate={gate['status']} forward_unchanged={forward_ok}", flush=True)


if __name__ == "__main__":
    main()
