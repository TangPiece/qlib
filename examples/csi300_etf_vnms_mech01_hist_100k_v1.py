#!/usr/bin/env python3
"""CSI300_ETF_VNMS_MECH01_HIST_100K_v1 的 100k 历史评估。

按已冻结 SPEC-510300-VNMS-MECH-01 与静态审计通过后的执行范围：
只跑 100k 的 B0/C1/C0/M1；M0 只引用已关闭 MECH-04 结果，不重跑。
不跑 200k，不搜参，不改 VNMS 与买卖规则。
评估窗 2015-01-05~2026-12-11 只作历史评估，不是独立 OOS。
Paper=NO，Live=NO，不改 EP Forward，不改写已关闭 ETF 包。
Native LEAN 无法吞入锁定前复权 parquet，使用专用 T+1/整手/费用账本。
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import csi300_etf_vnms_mech01_signals_v1 as sig  # noqa: E402
import pit_turnover_audit_01 as base  # noqa: E402

PACKAGE = "CSI300_ETF_VNMS_MECH01_HIST_100K_v1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
MECH04_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_MA_MECH04_2015_2026_FROZEN_V1"
AUDIT_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_VNMS_MECH01_STATIC_AUDIT_v1"
CODE = "510300.SH"
FULL_START, FULL_END = "2015-01-05", "2026-12-11"
CAPITAL = 100_000.0
ROUNDTRIP_STOP = 30
ETF_PATHS = (
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"),
)
QLIB_DATA = Path("/Users/900game/.qlib/qlib_data/cn_data")
LOCK_HASHES = {
    "ETF日线_2010-2025_快上车整理.parquet": "0274fadf5873e9d783384cb4e5782298ba2a6b3bc95f8dc28df97b30923f8fd4",
    "ETF日线_2026_快上车整理.parquet": "883dfb6c1047c6b41e4ceac34e0c44cdcb587a139877383c3493240696992c85",
}
CLOSED = {
    "v1": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V1",
    "v2": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V2",
    "ma560": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_C2_MA5_MA60_HIST_2017_2026_FROZEN_V1",
    "ma_filter": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_MA_FILTER_EXPLORATION_2017_2026_FROZEN_V1",
    "ma_div": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_MA_DIVERGENCE_SELL_2017_2026_FROZEN_V1",
    "mech04": MECH04_OUT,
}
CLOSED_GATE_HASH = {
    "v1": "fbaddb52667362b87bd33967d2ea5354f3ddb2192658561a3c5b5738166a3096",
    "v2": "6b4c86d9dcb8e2ea1cb35c80f3a3e45ebb6832d71efb4e970f0acfe3801891c1",
    "ma560": "e5c863d7ec00f3caa734087273f0704b38ca4fe0c1f6f308ea5bdb6242be84a3",
    "ma_filter": "001dd9de3255a827cc1c1c1581055de4c725ba5a1cca346dc6599019ffbb3746",
    "ma_div": "17257786b144f2f4f456281375bee1c9d8942301ad812009ebb8cae916d709c0",
    "mech04": "a9b3205ea2fbfbc81dc71922f7184b8cf33d4a29ffebf2cb222b8773aa171c63",
}
# 用于核对本账本与已关闭 MECH-04 的 B0/C1 是否同口径。
MECH04_B0_ANN = 0.02821041658500234
MECH04_C1_ANN = -0.00798330757980914
PERIODS = (
    ("2015-2016", "2015-01-05", "2016-12-30"),
    ("2017-2019", "2017-01-03", "2019-12-31"),
    ("2020-2022", "2020-01-02", "2022-12-30"),
    ("2023-2026", "2023-01-03", "2026-12-11"),
)
EVENT_HORIZONS = (5, 10, 20, 60)


def _sha256(path: Path) -> str:
    """分块计算文件哈希。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _jsonable(value):
    """把 numpy / 时间戳收成 JSON。"""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, pd.Series):
        return {str(pd.Timestamp(k).date()): _jsonable(v) for k, v in value.items()}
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


def _pct(value: Optional[float]) -> str:
    """把小数收益写成百分比文本。"""
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return "NA"
    return f"{value:.6f}"


def _calendar(start: str, end: str) -> List[pd.Timestamp]:
    """读取 Qlib 交易日历闭区间。"""
    days = [
        line.strip()
        for line in (QLIB_DATA / "calendars" / "day.txt").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return [pd.Timestamp(d) for d in days if start <= d <= end]


def _load_etf() -> pd.DataFrame:
    """读取 510300 前复权 OHLCV，不再除 Qlib factor。"""
    frames = []
    for path in ETF_PATHS:
        table = pq.read_table(
            path,
            columns=["ts_code", "trade_date", "pre_close", "open", "high", "low", "close", "vol"],
            filters=[("ts_code", "=", CODE)],
        )
        frames.append(table.to_pandas())
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["trade_date"].astype(str), format="%Y%m%d").dt.normalize()
    df = df.drop_duplicates(["date"], keep="last").set_index("date").sort_index()
    for col in ("pre_close", "open", "high", "low", "close", "vol"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def _round_tick(price: float) -> float:
    """ETF 价格按 0.001 元取整，用于涨跌停价。"""
    return round(price / sig.PRICE_TICK) * sig.PRICE_TICK


def _limit_flags(row: pd.Series) -> Tuple[bool, bool]:
    """开盘触及涨停不可买、触及跌停不可卖。"""
    pre = float(row["pre_close"]) if np.isfinite(row["pre_close"]) and row["pre_close"] > 0 else float("nan")
    op = float(row["open"]) if np.isfinite(row["open"]) else float("nan")
    if not (np.isfinite(pre) and np.isfinite(op) and op > 0):
        return True, True
    up = _round_tick(pre * (1.0 + sig.LIMIT_PCT))
    down = _round_tick(pre * (1.0 - sig.LIMIT_PCT))
    return op + 1e-12 >= up, op - 1e-12 <= down


def _tradable(row: Optional[pd.Series]) -> bool:
    """开收盘与成交量为正才视为可成交。"""
    if row is None:
        return False
    return bool(
        np.isfinite(row["open"])
        and np.isfinite(row["close"])
        and np.isfinite(row["vol"])
        and row["open"] > 0
        and row["close"] > 0
        and row["vol"] > 0
    )


def _fee(notional: float) -> float:
    """ETF 佣金：单边 0.03%，最低 5 元；无印花税。"""
    if notional <= 0:
        return 0.0
    return max(notional * sig.COMMISSION_RATE, sig.MIN_COMMISSION)


def _buy_lots(cash: float, raw_open: float) -> Tuple[int, float, float]:
    """按滑点后开盘价向下取整到 100 份，并预留佣金，保证现金不为负。"""
    px = raw_open * (1.0 + sig.SLIPPAGE)
    max_lots = int(cash / (px * sig.LOT)) if px > 0 else 0
    while max_lots > 0:
        qty = max_lots * sig.LOT
        notional = qty * px
        fee = _fee(notional)
        if notional + fee <= cash + 1e-9:
            return qty, px, fee
        max_lots -= 1
    return 0, px, 0.0


def _metrics(nav: pd.Series, capital: float) -> dict:
    """窗口复利年化、夏普、最大回撤。无风险利率 0。"""
    nav = nav.dropna()
    rets = nav.pct_change().iloc[1:]
    n_ret = int(len(rets))
    end_nav = float(nav.iloc[-1]) if len(nav) else float("nan")
    growth = end_nav / capital if capital > 0 else float("nan")
    ann = growth ** (252.0 / n_ret) - 1.0 if n_ret > 0 and growth > 0 else float("nan")
    std = float(rets.std(ddof=1)) if n_ret > 1 else float("nan")
    sharpe = float(rets.mean() / std * np.sqrt(252.0)) if std and np.isfinite(std) and std > 0 else float("nan")
    vol = float(std * np.sqrt(252.0)) if std and np.isfinite(std) else float("nan")
    peak = nav.cummax()
    dd = nav / peak - 1.0
    mdd = float(dd.min()) if len(nav) else float("nan")
    calmar = (ann / abs(mdd)) if np.isfinite(ann) and np.isfinite(mdd) and mdd < 0 else float("nan")
    return {
        "annual_return": None if not np.isfinite(ann) else float(ann),
        "sharpe": None if not np.isfinite(sharpe) else float(sharpe),
        "vol": None if not np.isfinite(vol) else float(vol),
        "max_drawdown": None if not np.isfinite(mdd) else float(mdd),
        "calmar": None if not np.isfinite(calmar) else float(calmar),
        "n_daily": n_ret,
        "start_nav": float(nav.iloc[0]) if len(nav) else None,
        "end_nav": None if not np.isfinite(end_nav) else end_nav,
        "final_over_capital": None if not np.isfinite(growth) else float(growth),
    }


def _yearly(nav: pd.Series) -> dict:
    """自然年收益，只报告。"""
    out = {}
    for year in range(2015, 2027):
        part = nav[nav.index.year == year]
        if part.empty:
            continue
        first = part.index[0]
        loc = nav.index.get_loc(first)
        start = float(nav.iloc[loc - 1]) if isinstance(loc, int) and loc > 0 else float(part.iloc[0])
        end = float(part.iloc[-1])
        out[str(year)] = None if start <= 0 else float(end / start - 1.0)
    return out


def _period_return(nav: pd.Series, start: str, end: str) -> Optional[float]:
    """已观察历史分段收益。起点用前一交易日净值，若无则用段内首日。"""
    part = nav[(nav.index >= pd.Timestamp(start)) & (nav.index <= pd.Timestamp(end))]
    if part.empty:
        return None
    first = part.index[0]
    loc = nav.index.get_loc(first)
    base_nav = float(nav.iloc[loc - 1]) if isinstance(loc, int) and loc > 0 else float(part.iloc[0])
    last = float(part.iloc[-1])
    if base_nav <= 0:
        return None
    return float(last / base_nav - 1.0)


def _run_b0(days: Sequence[pd.Timestamp], feat: pd.DataFrame) -> dict:
    """B0：评估窗首个可买交易日开盘买入，之后不卖出，期末按收盘估值。"""
    cash = float(CAPITAL)
    shares = 0
    bought = False
    nav_points = []
    trades = []
    orders = []
    commission_total = 0.0
    slippage_total = 0.0
    for ts in days:
        row = feat.loc[ts]
        limit_up, _limit_down = _limit_flags(row)
        if (not bought) and _tradable(row) and (not limit_up):
            qty, px, fee = _buy_lots(cash, float(row["open"]))
            if qty > 0:
                cash -= qty * px + fee
                shares = qty
                bought = True
                commission_total += fee
                slippage_total += qty * (px - float(row["open"]))
                trade = {
                    "date": str(ts.date()),
                    "side": "buy",
                    "qty": int(qty),
                    "raw_open": float(row["open"]),
                    "price": float(px),
                    "fee": float(fee),
                }
                trades.append(trade)
                orders.append({**trade, "status": "filled"})
        close = float(row["close"])
        nav_points.append((ts, cash + shares * close))
    nav = pd.Series({ts: v for ts, v in nav_points}).sort_index()
    return {
        "nav": nav,
        "trades": trades,
        "orders": orders,
        "decisions": [],
        "commission_total": float(commission_total),
        "slippage_total": float(slippage_total),
        "n_roundtrips": 0,
        "hold_ratio": 1.0 if shares > 0 else 0.0,
        "cash_ratio": 0.0 if shares > 0 else 1.0,
        "unfilled": 0,
        "n_signals": 0,
        "lot_violations": 0,
        "neg_cash_days": 0,
        "max_missing_run": 0,
        "window_end_unfilled": False,
        "final_shares": int(shares),
        "final_cash": float(cash),
    }


def _run_scheme(scheme: str, days: Sequence[pd.Timestamp], feat: pd.DataFrame) -> dict:
    """T 收盘评估、T+1 开盘执行。买入未成交作废；卖出未成交留仓复评。"""
    state = sig.SignalState(scheme)
    cash = float(CAPITAL)
    shares = 0
    pending: Optional[str] = None
    pending_signal_date: Optional[str] = None
    pending_reasons: List[str] = []
    decisions: List[dict] = []
    trades: List[dict] = []
    orders: List[dict] = []
    nav_points: List[Tuple[pd.Timestamp, float]] = []
    unfilled = 0
    n_signals = 0
    lot_violations = 0
    neg_cash_days = 0
    commission_total = 0.0
    slippage_total = 0.0
    hold_days = 0
    cash_days = 0
    max_missing_run = 0

    for i, ts in enumerate(days):
        row = feat.loc[ts] if ts in feat.index else None
        if pending is not None:
            limit_up, limit_down = _limit_flags(row) if row is not None else (True, True)
            can = _tradable(row)
            open_missing = row is None or (not np.isfinite(row["open"])) or float(row["open"]) <= 0
            if pending == "buy" and shares == 0:
                if (not can) or limit_up or open_missing:
                    unfilled += 1
                    orders.append(
                        {
                            "date": str(ts.date()),
                            "signal_date": pending_signal_date,
                            "side": "buy",
                            "status": "void_unfilled",
                        }
                    )
                    pending = None
                    pending_signal_date = None
                    pending_reasons = []
                else:
                    qty, px, fee = _buy_lots(cash, float(row["open"]))
                    if qty <= 0:
                        unfilled += 1
                        orders.append(
                            {
                                "date": str(ts.date()),
                                "signal_date": pending_signal_date,
                                "side": "buy",
                                "status": "void_unfilled",
                                "reason": "insufficient_cash_or_lot",
                            }
                        )
                    else:
                        cash -= qty * px + fee
                        shares = qty
                        commission_total += fee
                        slippage_total += qty * (px - float(row["open"]))
                        state.on_buy_fill()
                        trade = {
                            "date": str(ts.date()),
                            "signal_date": pending_signal_date,
                            "side": "buy",
                            "qty": int(qty),
                            "raw_open": float(row["open"]),
                            "price": float(px),
                            "fee": float(fee),
                            "reasons": list(pending_reasons),
                        }
                        trades.append(trade)
                        orders.append({**trade, "status": "filled"})
                    pending = None
                    pending_signal_date = None
                    pending_reasons = []
            elif pending == "sell" and shares > 0:
                if (not can) or limit_down or open_missing:
                    unfilled += 1
                    orders.append(
                        {
                            "date": str(ts.date()),
                            "signal_date": pending_signal_date,
                            "side": "sell",
                            "status": "unfilled_reeval",
                        }
                    )
                    pending = None
                    pending_signal_date = None
                    pending_reasons = []
                else:
                    px = float(row["open"]) * (1.0 - sig.SLIPPAGE)
                    qty = int(shares)
                    notional = qty * px
                    fee = _fee(notional)
                    cash += notional - fee
                    commission_total += fee
                    slippage_total += qty * (float(row["open"]) - px)
                    shares = 0
                    state.on_sell_fill()
                    trade = {
                        "date": str(ts.date()),
                        "signal_date": pending_signal_date,
                        "side": "sell",
                        "qty": int(qty),
                        "raw_open": float(row["open"]),
                        "price": float(px),
                        "fee": float(fee),
                        "reasons": list(pending_reasons),
                    }
                    trades.append(trade)
                    orders.append({**trade, "status": "filled"})
                    pending = None
                    pending_signal_date = None
                    pending_reasons = []
            else:
                pending = None
                pending_signal_date = None
                pending_reasons = []

        close = float(row["close"]) if row is not None and np.isfinite(row["close"]) and row["close"] > 0 else float("nan")
        equity = cash + (shares * close if np.isfinite(close) else 0.0)
        if cash < -0.01:
            neg_cash_days += 1
        if shares > 0 and shares % sig.LOT != 0:
            lot_violations += 1
        nav_points.append((ts, equity))
        if shares > 0:
            hold_days += 1
        else:
            cash_days += 1

        # 账本持仓与状态机对齐后再评估收盘信号。
        state.holding = shares > 0
        decision = state.step_close(row)
        max_missing_run = max(max_missing_run, int(decision["missing_run"]))
        generated = decision["generated"]
        if generated in ("buy", "sell"):
            n_signals += 1
            if i + 1 < len(days) and pending is None:
                pending = str(generated)
                pending_signal_date = str(ts.date())
                pending_reasons = list(decision["reasons"])
                orders.append(
                    {
                        "signal_date": pending_signal_date,
                        "side": pending,
                        "status": "queued",
                        "reasons": list(pending_reasons),
                    }
                )
        decisions.append(
            {
                "signal_date": str(ts.date()),
                "exec_date": str(days[i + 1].date()) if i + 1 < len(days) else None,
                "holding": bool(shares > 0),
                "shares": int(shares),
                "cash": float(cash),
                "equity": float(equity) if np.isfinite(equity) else None,
                **decision,
            }
        )

    nav = pd.Series({ts: v for ts, v in nav_points}).sort_index()
    n_buy = sum(1 for t in trades if t["side"] == "buy")
    n_sell = sum(1 for t in trades if t["side"] == "sell")
    return {
        "nav": nav,
        "decisions": decisions,
        "trades": trades,
        "orders": orders,
        "unfilled": unfilled,
        "n_signals": n_signals,
        "unfilled_ratio": None if n_signals <= 0 else float(unfilled / n_signals),
        "lot_violations": lot_violations,
        "neg_cash_days": neg_cash_days,
        "commission_total": float(commission_total),
        "slippage_total": float(slippage_total),
        "hold_ratio": float(hold_days / len(days)) if days else None,
        "cash_ratio": float(cash_days / len(days)) if days else None,
        "n_roundtrips": int(min(n_buy, n_sell)),
        "max_missing_run": int(max_missing_run),
        "window_end_unfilled": pending is not None,
        "final_shares": int(shares),
        "final_cash": float(cash),
    }


def _pack_result(name: str, result: dict) -> dict:
    """把账本结果收成 100k 指标包。"""
    met = _metrics(result["nav"], CAPITAL)
    sells = [t for t in result["trades"] if t.get("side") == "sell"]
    vnms_sells = [t for t in sells if "vnms_exhaustion" in t.get("reasons", [])]
    trend_sells = [t for t in sells if "trend_break" in t.get("reasons", []) or "ma_cross_down" in t.get("reasons", [])]
    packed = {
        **met,
        "n_trades": len(result["trades"]),
        "n_roundtrips": result["n_roundtrips"],
        "hold_ratio": result["hold_ratio"],
        "cash_ratio": result["cash_ratio"],
        "commission_total": result["commission_total"],
        "slippage_total": result["slippage_total"],
        "cost_total": float(result["commission_total"] + result["slippage_total"]),
        "unfilled": result["unfilled"],
        "n_signals": result["n_signals"],
        "lot_violations": result["lot_violations"],
        "neg_cash_days": result["neg_cash_days"],
        "max_missing_run": result["max_missing_run"],
        "window_end_unfilled": result["window_end_unfilled"],
        "n_vnms_sells": len(vnms_sells),
        "n_trend_sells": len(trend_sells),
        "yearly": _yearly(result["nav"]),
        "periods": {label: _period_return(result["nav"], start, end) for label, start, end in PERIODS},
        "scheme": name,
    }
    return packed


def _event_attribution(trades: List[dict], decisions: List[dict], feat: pd.DataFrame, days: Sequence[pd.Timestamp]) -> dict:
    """对 M1 偏离卖出做 5/10/20/60 日事件诊断，不用于选参。"""
    close = feat["close"]
    day_index = {str(ts.date()): i for i, ts in enumerate(days)}
    buy_dates = [t["date"] for t in trades if t["side"] == "buy"]
    events = []
    for trade in trades:
        reasons = trade.get("reasons", [])
        if trade.get("side") != "sell" or "vnms_exhaustion" not in reasons:
            continue
        fill = trade["date"]
        if fill not in day_index:
            continue
        i0 = day_index[fill]
        px0 = float(close.loc[pd.Timestamp(fill)])
        fwd = {}
        for h in EVENT_HORIZONS:
            if i0 + h < len(days):
                px1 = float(close.loc[days[i0 + h]])
                fwd[str(h)] = None if px0 <= 0 else float(px1 / px0 - 1.0)
            else:
                fwd[str(h)] = None
        later_buys = [d for d in buy_dates if d > fill]
        events.append(
            {
                "sell_fill_date": fill,
                "signal_date": trade.get("signal_date"),
                "reasons": reasons,
                "forward_close_return": fwd,
                "next_buy_date": later_buys[0] if later_buys else None,
            }
        )
    summary = {}
    for h in EVENT_HORIZONS:
        vals = [e["forward_close_return"][str(h)] for e in events if e["forward_close_return"][str(h)] is not None]
        summary[str(h)] = {
            "n": len(vals),
            "mean": None if not vals else float(np.mean(vals)),
            "n_up": int(sum(1 for v in vals if v > 0)),
            "n_down": int(sum(1 for v in vals if v < 0)),
            "n_flat": int(sum(1 for v in vals if v == 0)),
        }
    return {"n_events": len(events), "events": events, "summary": summary, "independent_oos": False}


def _g2_vs(m1: dict, ctrl: dict) -> dict:
    """按冻结筛选标准比较 M1 与对照。这不是统计显著性证明。"""
    ann_ok = m1["annual_return"] is not None and ctrl["annual_return"] is not None and m1["annual_return"] >= ctrl["annual_return"]
    mdd_ok = m1["max_drawdown"] is not None and ctrl["max_drawdown"] is not None and abs(m1["max_drawdown"]) <= abs(ctrl["max_drawdown"])
    sharpe_ok = m1["sharpe"] is not None and ctrl["sharpe"] is not None and m1["sharpe"] >= ctrl["sharpe"]
    improved = bool(
        (m1["annual_return"] or -np.inf) > (ctrl["annual_return"] or -np.inf)
        or abs(m1["max_drawdown"] or 0) < abs(ctrl["max_drawdown"] or 0)
        or (m1["sharpe"] or -np.inf) > (ctrl["sharpe"] or -np.inf)
    )
    return {
        "annual_not_worse": bool(ann_ok),
        "mdd_not_worse": bool(mdd_ok),
        "sharpe_not_worse": bool(sharpe_ok),
        "at_least_one_improvement": bool(improved),
        "pass": bool(ann_ok and mdd_ok and sharpe_ok and improved),
        "excess_annual_vs_ctrl": None
        if m1["annual_return"] is None or ctrl["annual_return"] is None
        else float(m1["annual_return"] - ctrl["annual_return"]),
    }


def main() -> None:
    """执行 100k 历史评估并落盘。不跑 200k。"""
    audit_gate = json.loads((AUDIT_OUT / "gate.json").read_text(encoding="utf-8"))
    if audit_gate.get("status") != "PASS":
        raise RuntimeError("静态审计未通过，禁止历史评估")
    OUT.mkdir(parents=True, exist_ok=True)
    forward_before = base.snapshot_forward()
    closed_before = {k: _sha256(v / "gate.json") for k, v in CLOSED.items()}

    data_reasons = []
    for path in ETF_PATHS:
        if _sha256(path) != LOCK_HASHES[path.name]:
            data_reasons.append(f"{path.name} 哈希与锁定不一致")
    etf = _load_etf()
    days = _calendar(FULL_START, FULL_END)
    missing = [str(ts.date()) for ts in days if ts not in etf.index]
    if missing:
        data_reasons.append(f"评估窗缺日 {len(missing)}")
    d0_pass = not data_reasons
    feat = sig.features(etf)

    results = {
        "B0": _run_b0(days, feat),
        "C1": _run_scheme("C1", days, feat),
        "C0": _run_scheme("C0", days, feat),
        "M1": _run_scheme("M1", days, feat),
    }
    packed = {name: _pack_result(name, results[name]) for name in results}

    # 落盘净值与成交，便于对账。
    for name, result in results.items():
        (OUT / f"{name}_100k_nav.json").write_text(
            json.dumps({"nav": _jsonable(result["nav"])}, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (OUT / f"{name}_100k_trades.json").write_text(
            json.dumps({"trades": _jsonable(result["trades"])}, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (OUT / f"{name}_100k_orders.json").write_text(
            json.dumps({"orders": _jsonable(result["orders"])}, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (OUT / f"{name}_decisions.json").write_text(
            json.dumps({"decisions": _jsonable(result["decisions"])}, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    m0 = json.loads((MECH04_OUT / "gate.json").read_text(encoding="utf-8"))
    events = _event_attribution(results["M1"]["trades"], results["M1"]["decisions"], feat, days)
    g2_c0 = _g2_vs(packed["M1"], packed["C0"])
    g2_c1 = _g2_vs(packed["M1"], packed["C1"])
    cost_attr = {
        "m1_commission": packed["M1"]["commission_total"],
        "c0_commission": packed["C0"]["commission_total"],
        "m1_slippage": packed["M1"]["slippage_total"],
        "c0_slippage": packed["C0"]["slippage_total"],
        "extra_commission_m1_minus_c0": float(packed["M1"]["commission_total"] - packed["C0"]["commission_total"]),
        "extra_slippage_m1_minus_c0": float(packed["M1"]["slippage_total"] - packed["C0"]["slippage_total"]),
        "extra_cost_m1_minus_c0": float(packed["M1"]["cost_total"] - packed["C0"]["cost_total"]),
        "extra_roundtrips_m1_minus_c0": int(packed["M1"]["n_roundtrips"] - packed["C0"]["n_roundtrips"]),
    }

    b0_match = packed["B0"]["annual_return"] is not None and abs(packed["B0"]["annual_return"] - MECH04_B0_ANN) < 1e-12
    c1_match = packed["C1"]["annual_return"] is not None and abs(packed["C1"]["annual_return"] - MECH04_C1_ANN) < 1e-12
    exec_clean = all(
        packed[name]["lot_violations"] == 0 and packed[name]["neg_cash_days"] == 0 for name in packed
    )
    roundtrip_stop = packed["M1"]["n_roundtrips"] > ROUNDTRIP_STOP
    closed_after = {k: _sha256(v / "gate.json") for k, v in CLOSED.items()}
    forward_after = base.snapshot_forward()
    closed_ok = closed_before == closed_after == CLOSED_GATE_HASH
    forward_ok = forward_before == forward_after

    checks = {
        "D0": d0_pass,
        "STATIC_AUDIT": True,
        "G0": d0_pass and exec_clean and b0_match and c1_match,
        "G2_M1_vs_C0": g2_c0["pass"],
        "G2_M1_vs_C1": g2_c1["pass"],
        "NO_STOP": not roundtrip_stop,
        "CLOSED_UNTOUCHED": closed_ok,
        "FORWARD": forward_ok,
        "NO_200K": True,
    }
    # 历史评估 Gate：G0 必须过；M1 增量主看 C0，同时要求对 C1 的预注册比较；回合超 30 则停止。
    status = "PASS" if checks["G0"] and checks["G2_M1_vs_C0"] and checks["G2_M1_vs_C1"] and checks["NO_STOP"] and closed_ok and forward_ok else "FAIL"

    summary = {
        "package": PACKAGE,
        "spec": "SPEC-510300-VNMS-MECH-01",
        "paper": False,
        "live": False,
        "capital": CAPITAL,
        "capital_200k_run": False,
        "window": [FULL_START, FULL_END],
        "independent_oos": False,
        "schemes_100k": packed,
        "m0_cited_from_mech04": {
            "annual_return": m0.get("m0_100k_annual_return"),
            "max_drawdown": m0.get("m0_100k_max_drawdown"),
            "sharpe": m0.get("m0_100k_sharpe"),
            "n_roundtrips": m0.get("m0_100k_n_roundtrips"),
            "rerun": False,
        },
        "g2_m1_vs_c0": g2_c0,
        "g2_m1_vs_c1": g2_c1,
        "event_attribution": events,
        "cost_attribution": cost_attr,
        "replay_checks": {"b0_match_mech04": b0_match, "c1_match_mech04": c1_match},
        "data_reasons": data_reasons,
    }
    (OUT / "summary.json").write_text(json.dumps(_jsonable(summary), ensure_ascii=False, indent=2), encoding="utf-8")

    gate = {
        "gate": PACKAGE,
        "spec": "SPEC-510300-VNMS-MECH-01",
        "status": status,
        "d0": "PASS" if d0_pass else "FAIL",
        "checks": checks,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "independent_oos": False,
        "g5": "NOT_MET",
        "strategy_run": True,
        "tradable": False,
        "primary_capital": 100000,
        "capital_200k_run": False,
        "m1_100k_annual_return": packed["M1"]["annual_return"],
        "m1_100k_max_drawdown": packed["M1"]["max_drawdown"],
        "m1_100k_sharpe": packed["M1"]["sharpe"],
        "m1_100k_n_roundtrips": packed["M1"]["n_roundtrips"],
        "c0_100k_annual_return": packed["C0"]["annual_return"],
        "c0_100k_max_drawdown": packed["C0"]["max_drawdown"],
        "c0_100k_sharpe": packed["C0"]["sharpe"],
        "c1_100k_annual_return": packed["C1"]["annual_return"],
        "b0_100k_annual_return": packed["B0"]["annual_return"],
        "stop_reasons": ["M1 完整买卖回合超过 30"] if roundtrip_stop else [],
        "note": "即使历史 Gate 通过，也只是历史候选，不是独立 OOS，不是实盘授权",
    }
    (OUT / "gate.json").write_text(json.dumps(_jsonable(gate), ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质",
        "- 100k 历史评估；200k 未跑",
        "- 只交易 510300.SH；M0 只引用 MECH-04，不重跑",
        "- 评估窗 2015-01-05~2026-12-11 不是独立 OOS",
        "- Paper=NO；Live=NO；Forward 未改" if forward_ok else "- Forward 指纹变化",
        f"- Gate: {status}",
        "",
        "## 100k 绝对结果",
    ]
    for name in ("M1", "C0", "C1", "B0"):
        p = packed[name]
        lines.append(
            f"- {name}: ann={_pct(p['annual_return'])} mdd={_pct(p['max_drawdown'])} sharpe={_pct(p['sharpe'])} "
            f"roundtrips={p['n_roundtrips']} hold={_pct(p['hold_ratio'])} cost={p['cost_total']:.2f} "
            f"vnms_sells={p['n_vnms_sells']} trend_sells={p['n_trend_sells']}"
        )
    lines += [
        f"- M0 引用: ann={_pct(m0.get('m0_100k_annual_return'))} mdd={_pct(m0.get('m0_100k_max_drawdown'))} "
        f"sharpe={_pct(m0.get('m0_100k_sharpe'))} roundtrips={m0.get('m0_100k_n_roundtrips')}",
        "",
        "## 增量比较",
        f"- M1 vs C0: {g2_c0}",
        f"- M1 vs C1: {g2_c1}",
        "",
        "## 成本归因 M1-C0",
        f"- extra_commission={cost_attr['extra_commission_m1_minus_c0']:.4f}",
        f"- extra_slippage={cost_attr['extra_slippage_m1_minus_c0']:.4f}",
        f"- extra_cost={cost_attr['extra_cost_m1_minus_c0']:.4f}",
        f"- extra_roundtrips={cost_attr['extra_roundtrips_m1_minus_c0']}",
        "",
        "## 偏离卖出事件",
        f"- n_events={events['n_events']}",
        f"- summary={events['summary']}",
        "",
        "## 分段收益（已观察历史，非独立 OOS）",
    ]
    for name in ("M1", "C0", "C1", "B0"):
        lines.append(f"- {name}: {packed[name]['periods']}")
    lines += [
        "",
        "## 对账",
        f"- B0 对齐 MECH-04: {b0_match}",
        f"- C1 对齐 MECH-04: {c1_match}",
        f"- 关闭包未改: {closed_ok}",
        f"- data_reasons={data_reasons}",
        f"- stop_reasons={gate['stop_reasons']}",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "checks": checks, "m1_roundtrips": packed["M1"]["n_roundtrips"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
