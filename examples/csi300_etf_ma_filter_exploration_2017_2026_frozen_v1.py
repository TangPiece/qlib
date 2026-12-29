#!/usr/bin/env python3
"""CSI300_ETF_MA_FILTER_EXPLORATION_2017_2026_FROZEN_V1 策略回测。

D0 通过后按冻结规格回测 510300.SH。
2017-2022 为历史探索窗，2023-2026 为已观察回顾窗，不是独立 OOS。
各窗从现金起步。不改写已关闭 ETF 包。Paper=NO，Live=NO，不改 EP Forward。
禁止搜参。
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

import pit_turnover_audit_01 as base  # noqa: E402

PACKAGE = "CSI300_ETF_MA_FILTER_EXPLORATION_2017_2026_FROZEN_V1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
V1_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V1"
V2_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V2"
MA560_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_C2_MA5_MA60_HIST_2017_2026_FROZEN_V1"
CODE = "510300.SH"
FULL_START, FULL_END = "2017-01-03", "2026-12-11"
IS_START, IS_END = "2017-01-03", "2022-12-30"
OOS_START, OOS_END = "2023-01-03", "2026-12-11"
WARMUP_START = "2016-01-04"
CAPITALS = (("100k", 100_000.0), ("200k", 200_000.0))
LOT = 100
COMMISSION_RATE = 0.0003
MIN_COMMISSION = 5.0
SLIPPAGE = 0.0005
LIMIT_PCT = 0.10
PRICE_TICK = 0.001
ETF_PATHS = (
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"),
)
QLIB_DATA = Path("/Users/900game/.qlib/qlib_data/cn_data")
SCHEMES = ("M1", "C1", "C2", "C3")
V1_LOCK_FILES = ("gate.json", "REPORT.md", "d0_data_audit.json")


def _sha256(path: Path) -> str:
    """分块计算文件哈希，用于数据锁与 V1 未改写核验。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _jsonable(value):
    """把 numpy / NaN / 时间戳收成 JSON。"""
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


def _write(name: str, payload) -> None:
    """只写本包目录。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(_jsonable(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def _calendar(start: str, end: str) -> List[pd.Timestamp]:
    """读取 Qlib 交易日历闭区间。"""
    days = [
        line.strip()
        for line in (QLIB_DATA / "calendars" / "day.txt").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return [pd.Timestamp(d) for d in days if start <= d <= end]


def _prev_trading_day(day: pd.Timestamp) -> pd.Timestamp:
    """窗口首日前一个交易日，用于 T+1 开盘执行预热末日信号。"""
    cal = _calendar("2016-01-04", str(day.date()))
    before = [d for d in cal if d < day]
    if not before:
        raise RuntimeError(f"找不到 {day.date()} 之前的交易日")
    return before[-1]


def _load_etf() -> pd.DataFrame:
    """读取 510300 前复权 OHLCV；不再除 Qlib factor。"""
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


def _load_index(start: str, end: str) -> pd.Series:
    """读取沪深300指数收盘，只作 B1 基准。"""
    import qlib
    from qlib.data import D

    qlib.init(provider_uri=str(QLIB_DATA), region="cn")
    raw = D.features(["sh000300"], ["$close"], start_time=start, end_time=end, freq="day")
    if isinstance(raw.index, pd.MultiIndex):
        raw = raw.droplevel(0)
    close = raw["$close"] if "$close" in raw.columns else raw.iloc[:, 0]
    close.index = pd.to_datetime(close.index).normalize()
    return close.astype(float).sort_index()


def _features(etf: pd.DataFrame) -> pd.DataFrame:
    """T 收盘计算冻结特征；窗口不足保持 NaN，禁止前向填充。"""
    close = etf["close"]
    out = pd.DataFrame(index=etf.index)
    out["open"] = etf["open"]
    out["close"] = close
    out["pre_close"] = etf["pre_close"]
    out["vol"] = etf["vol"]
    out["ma5"] = close.rolling(5, min_periods=5).mean()
    out["ma20"] = close.rolling(20, min_periods=20).mean()
    out["ma50"] = close.rolling(50, min_periods=50).mean()
    out["ma60"] = close.rolling(60, min_periods=60).mean()
    out["ma200"] = close.rolling(200, min_periods=200).mean()
    out["ma60_slope21"] = out["ma60"] - out["ma60"].shift(21)
    out["spread"] = out["ma20"] - out["ma60"]
    out["spread_chg10"] = out["spread"] - out["spread"].shift(10)
    # T-20..T 共 21 根收盘的最高价，含当日，不是未来高点。
    out["high21"] = close.rolling(21, min_periods=21).max()
    return out


def _round_tick(price: float) -> float:
    """ETF 价格按 0.001 元取整，用于涨跌停价。"""
    return round(price / PRICE_TICK) * PRICE_TICK


def _limit_flags(row: pd.Series) -> Tuple[bool, bool]:
    """开盘触及涨停不可买、触及跌停不可卖。"""
    pre = float(row["pre_close"]) if np.isfinite(row["pre_close"]) and row["pre_close"] > 0 else float("nan")
    op = float(row["open"]) if np.isfinite(row["open"]) else float("nan")
    if not (np.isfinite(pre) and np.isfinite(op) and op > 0):
        return True, True
    up = _round_tick(pre * (1.0 + LIMIT_PCT))
    down = _round_tick(pre * (1.0 - LIMIT_PCT))
    return op + 1e-12 >= up, op - 1e-12 <= down


def _tradable(row: pd.Series) -> bool:
    """开收盘与成交量为正才视为可成交。"""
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
    return max(notional * COMMISSION_RATE, MIN_COMMISSION)


def _buy_lots(cash: float, raw_open: float) -> Tuple[int, float, float]:
    """按滑点后开盘价向下取整到 100 份，并预留佣金，保证现金不为负。"""
    px = raw_open * (1.0 + SLIPPAGE)
    max_lots = int(cash / (px * LOT)) if px > 0 else 0
    while max_lots > 0:
        qty = max_lots * LOT
        notional = qty * px
        fee = _fee(notional)
        if notional + fee <= cash + 1e-9:
            return qty, px, fee
        max_lots -= 1
    return 0, px, 0.0


def _feat_ready(scheme: str, row: Optional[pd.Series]) -> bool:
    """方案所需关键特征是否齐全。"""
    if row is None:
        return False
    if scheme == "M1":
        cols = ("close", "ma20", "ma60", "ma200", "ma60_slope21", "spread_chg10", "high21")
    elif scheme == "C1":
        cols = ("close", "ma20", "ma60", "ma200")
    elif scheme == "C2":
        cols = ("ma5", "ma60")
    else:
        cols = ("close", "ma50", "ma200")
    return all(np.isfinite(row[c]) for c in cols)


def _divergence(row: pd.Series) -> bool:
    """均线背离：收盘创 T-20..T 新高，但 MA20-MA60 价差 10 日未扩张。"""
    return float(row["close"]) + 1e-12 >= float(row["high21"]) and float(row["spread_chg10"]) <= 0


def _enter_m1(row: pd.Series) -> bool:
    """M1 新开仓条件：趋势确认且当前不是均线背离。"""
    return (
        float(row["close"]) > float(row["ma200"])
        and float(row["ma20"]) > float(row["ma60"])
        and float(row["ma60_slope21"]) > 0
        and (not _divergence(row))
    )


def _exit_m1(row: pd.Series, peak: Optional[float]) -> Tuple[bool, bool]:
    """M1 退出：趋势破坏或持仓回撤达到 10%。背离本身不强制退出。"""
    close = float(row["close"])
    trend_exit = (
        close < float(row["ma60"])
        or float(row["ma20"]) < float(row["ma60"])
        or float(row["ma60_slope21"]) <= 0
    )
    dd = 1.0 - close / peak if peak and peak > 0 else 0.0
    stop_hit = dd >= 0.10
    return trend_exit or stop_hit, stop_hit


class SignalState:
    """单方案信号状态机。只根据 T 收盘及此前信息更新目标仓位。"""

    def __init__(self, scheme: str) -> None:
        self.scheme = scheme
        self.target = 0
        self.holding = False
        self.peak: Optional[float] = None
        self.cooldown = 0

    def step(self, row: Optional[pd.Series], pending: bool) -> dict:
        """推进一个信号日。挂单未成交时信号不重算，但冷却仍按交易日递减。"""
        reason = "keep"
        dd_stop = False
        missing = not _feat_ready(self.scheme, row)
        if pending:
            # 未成交订单保持原目标；冷却仍走交易日。
            if self.cooldown > 0:
                self.cooldown -= 1
            reason = "pending_keep"
        elif missing:
            # 缺失：不新开仓；已持仓保持上一有效目标。
            self.target = 1 if self.holding else 0
            if self.cooldown > 0:
                self.cooldown -= 1
            reason = "missing_keep" if self.holding else "missing_flat"
        elif self.scheme == "M1":
            reason, dd_stop = self._step_m1(row)
        elif self.scheme == "C1":
            new_target = 1 if float(row["close"]) > float(row["ma200"]) and float(row["ma20"]) > float(row["ma60"]) else 0
            self._apply_target(new_target, float(row["close"]))
            reason = "c1"
        elif self.scheme == "C2":
            new_target = 1 if float(row["ma5"]) > float(row["ma60"]) else 0
            self._apply_target(new_target, float(row["close"]))
            reason = "c2"
        else:
            new_target = (
                1 if float(row["ma50"]) > float(row["ma200"]) and float(row["close"]) > float(row["ma200"]) else 0
            )
            self._apply_target(new_target, float(row["close"]))
            reason = "c3"
        return {
            "target": int(self.target),
            "reason": reason,
            "cooldown_left": int(self.cooldown),
            "dd_stop": bool(dd_stop),
            "holding": bool(self.holding),
            "peak": None if self.peak is None else float(self.peak),
            "close": None if row is None or not np.isfinite(row.get("close", np.nan)) else float(row["close"]),
            "ma5": None if row is None or not np.isfinite(row.get("ma5", np.nan)) else float(row["ma5"]),
            "ma20": None if row is None or not np.isfinite(row.get("ma20", np.nan)) else float(row["ma20"]),
            "ma50": None if row is None or not np.isfinite(row.get("ma50", np.nan)) else float(row["ma50"]),
            "ma60": None if row is None or not np.isfinite(row.get("ma60", np.nan)) else float(row["ma60"]),
            "ma200": None if row is None or not np.isfinite(row.get("ma200", np.nan)) else float(row["ma200"]),
            "ma60_slope21": None
            if row is None or not np.isfinite(row.get("ma60_slope21", np.nan))
            else float(row["ma60_slope21"]),
            "spread_chg10": None
            if row is None or not np.isfinite(row.get("spread_chg10", np.nan))
            else float(row["spread_chg10"]),
            "divergence": bool(row is not None and _feat_ready("M1", row) and _divergence(row)),
            "missing": bool(missing),
            "pending": bool(pending),
        }

    def _apply_target(self, new_target: int, close: float) -> None:
        """更新目标与持仓峰值；买入信号当日先记峰值，实际持仓从成交后生效。"""
        if new_target == 1:
            if not self.holding:
                self.peak = close
            else:
                self.peak = close if self.peak is None else max(self.peak, close)
            self.holding = True
        else:
            self.holding = False
            self.peak = None
        self.target = int(new_target)

    def _step_m1(self, row: pd.Series) -> Tuple[str, bool]:
        """M1：进入与退出条件分开；背离只禁止新开仓。"""
        close = float(row["close"])
        if self.cooldown > 0:
            self._apply_target(0, close)
            self.cooldown -= 1
            return "cooldown", False
        if self.holding:
            self.peak = close if self.peak is None else max(self.peak, close)
            should_exit, stop_hit = _exit_m1(row, self.peak)
            if should_exit:
                self._apply_target(0, close)
                if stop_hit:
                    # 回撤止损触发后冷却 10 个交易日；若同时趋势退出，仍按止损冷却。
                    self.cooldown = 10
                return ("dd_stop" if stop_hit else "trend_exit"), bool(stop_hit)
            return "hold", False
        if _enter_m1(row):
            self._apply_target(1, close)
            return "enter", False
        self._apply_target(0, close)
        return ("divergence_block" if _divergence(row) else "flat"), False


def _run_scheme(
    scheme: str,
    capital: float,
    days: Sequence[pd.Timestamp],
    feat: pd.DataFrame,
    pre_signal_day: pd.Timestamp,
) -> dict:
    """T 收盘评估、T+1 开盘执行。窗口末日只估值，窗外不成交。"""
    cash = float(capital)
    shares = 0
    pending: Optional[str] = None
    pending_signal_date: Optional[str] = None
    state = SignalState(scheme)
    decisions: List[dict] = []
    trades: List[dict] = []
    orders: List[dict] = []
    nav_points: List[Tuple[pd.Timestamp, float]] = []
    cash_ratios: List[float] = []
    unfilled = 0
    lot_violations = 0
    fee_missing = 0
    neg_cash_days = 0
    target_changes = 0
    last_logged_target = 0
    commission_total = 0.0
    slippage_total = 0.0

    def _row(ts: pd.Timestamp) -> Optional[pd.Series]:
        if ts not in feat.index:
            return None
        return feat.loc[ts]

    # 窗口首日开盘执行预热末日信号，符合 T+1。
    pre_row = _row(pre_signal_day)
    pre_log = state.step(pre_row, pending=False)
    pre_log["signal_date"] = str(pre_signal_day.date())
    pre_log["exec_date"] = str(days[0].date())
    pre_log["in_window"] = False
    decisions.append(pre_log)
    last_logged_target = int(pre_log["target"])
    if pre_log["target"] == 1:
        pending = "buy"
        pending_signal_date = str(pre_signal_day.date())
        orders.append(
            {
                "signal_date": pending_signal_date,
                "side": "buy",
                "status": "queued",
            }
        )

    for i, ts in enumerate(days):
        row = _row(ts)
        exec_info = {
            "date": str(ts.date()),
            "pending_before": pending,
            "filled": False,
            "blocked": False,
        }
        if pending is not None and row is not None:
            limit_up, limit_down = _limit_flags(row)
            can = _tradable(row)
            if pending == "buy" and shares == 0:
                if (not can) or limit_up:
                    unfilled += 1
                    exec_info["blocked"] = True
                    orders.append(
                        {
                            "date": str(ts.date()),
                            "signal_date": pending_signal_date,
                            "side": "buy",
                            "status": "deferred",
                            "reason": "halt_or_limit_up",
                        }
                    )
                else:
                    qty, px, fee = _buy_lots(cash, float(row["open"]))
                    if qty <= 0:
                        unfilled += 1
                        exec_info["blocked"] = True
                        orders.append(
                            {
                                "date": str(ts.date()),
                                "signal_date": pending_signal_date,
                                "side": "buy",
                                "status": "lot_floor",
                            }
                        )
                        pending = None
                    else:
                        if qty % LOT != 0:
                            lot_violations += 1
                        if fee <= 0:
                            fee_missing += 1
                        notional = qty * px
                        cash -= notional + fee
                        shares = qty
                        commission_total += fee
                        slippage_total += qty * (px - float(row["open"]))
                        pending = None
                        exec_info["filled"] = True
                        trade = {
                            "date": str(ts.date()),
                            "signal_date": pending_signal_date,
                            "side": "buy",
                            "qty": int(qty),
                            "raw_open": float(row["open"]),
                            "price": float(px),
                            "fee": float(fee),
                        }
                        trades.append(trade)
                        orders.append({**trade, "status": "filled"})
            elif pending == "sell" and shares > 0:
                if (not can) or limit_down:
                    unfilled += 1
                    exec_info["blocked"] = True
                    orders.append(
                        {
                            "date": str(ts.date()),
                            "signal_date": pending_signal_date,
                            "side": "sell",
                            "status": "deferred",
                            "reason": "halt_or_limit_down",
                        }
                    )
                else:
                    px = float(row["open"]) * (1.0 - SLIPPAGE)
                    qty = int(shares)
                    notional = qty * px
                    fee = _fee(notional)
                    if fee <= 0:
                        fee_missing += 1
                    cash += notional - fee
                    commission_total += fee
                    slippage_total += qty * (float(row["open"]) - px)
                    shares = 0
                    pending = None
                    exec_info["filled"] = True
                    trade = {
                        "date": str(ts.date()),
                        "signal_date": pending_signal_date,
                        "side": "sell",
                        "qty": int(qty),
                        "raw_open": float(row["open"]),
                        "price": float(px),
                        "fee": float(fee),
                    }
                    trades.append(trade)
                    orders.append({**trade, "status": "filled"})
            else:
                pending = None

        close = float(row["close"]) if row is not None and np.isfinite(row["close"]) and row["close"] > 0 else float("nan")
        equity = cash + (shares * close if np.isfinite(close) else 0.0)
        if cash < -0.01:
            neg_cash_days += 1
        nav_points.append((ts, equity))
        if equity > 0:
            cash_ratios.append(cash / equity)

        pending_flag = pending is not None
        log = state.step(row, pending=pending_flag)
        log["signal_date"] = str(ts.date())
        log["in_window"] = True
        log["exec"] = exec_info
        if int(log["target"]) != last_logged_target:
            target_changes += 1
        last_logged_target = int(log["target"])
        # 仅目标变化且当前无挂单时，下一开盘交易。
        if (not pending_flag) and i + 1 < len(days):
            desired = int(log["target"])
            held = 1 if shares > 0 else 0
            if desired != held:
                pending = "buy" if desired == 1 else "sell"
                pending_signal_date = str(ts.date())
                orders.append(
                    {
                        "signal_date": pending_signal_date,
                        "side": pending,
                        "status": "queued",
                    }
                )
                log["queued"] = pending
            else:
                log["queued"] = None
        else:
            log["queued"] = None
            if pending_flag and i + 1 >= len(days):
                log["window_end_unfilled"] = True
                orders.append(
                    {
                        "date": str(ts.date()),
                        "signal_date": pending_signal_date,
                        "side": pending,
                        "status": "window_end_unfilled",
                    }
                )
        log["exec_date"] = str(days[i + 1].date()) if i + 1 < len(days) else None
        decisions.append(log)

    nav = pd.Series({ts: v for ts, v in nav_points}).sort_index()
    return {
        "nav": nav,
        "decisions": decisions,
        "trades": trades,
        "orders": orders,
        "unfilled": unfilled,
        "lot_violations": lot_violations,
        "fee_missing": fee_missing,
        "neg_cash_days": neg_cash_days,
        "target_changes": target_changes,
        "final_shares": int(shares),
        "final_cash": float(cash),
        "commission_total": float(commission_total),
        "slippage_total": float(slippage_total),
        "cash_ratio_avg": float(np.mean(cash_ratios)) if cash_ratios else None,
        "window_end_unfilled": pending is not None,
    }


def _run_b0(capital: float, days: Sequence[pd.Timestamp], feat: pd.DataFrame) -> dict:
    """B0：窗口内首个可交易且非涨停开盘买入，末日收盘卖出。"""
    cash = float(capital)
    shares = 0
    bought = False
    nav_points = []
    trades = []
    commission_total = 0.0
    for i, ts in enumerate(days):
        row = feat.loc[ts]
        limit_up, _limit_down = _limit_flags(row)
        if (not bought) and _tradable(row) and (not limit_up):
            qty, px, fee = _buy_lots(cash, float(row["open"]))
            if qty > 0:
                cash -= qty * px + fee
                shares = qty
                bought = True
                commission_total += fee
                trades.append(
                    {
                        "date": str(ts.date()),
                        "side": "buy",
                        "qty": int(qty),
                        "raw_open": float(row["open"]),
                        "price": float(px),
                        "fee": float(fee),
                    }
                )
        close = float(row["close"])
        if i == len(days) - 1 and shares > 0:
            px = close * (1.0 - SLIPPAGE)
            notional = shares * px
            fee = _fee(notional)
            cash += notional - fee
            commission_total += fee
            trades.append(
                {
                    "date": str(ts.date()),
                    "side": "sell",
                    "qty": int(shares),
                    "raw_close": close,
                    "price": float(px),
                    "fee": float(fee),
                }
            )
            shares = 0
            equity = cash
        else:
            equity = cash + shares * close
        nav_points.append((ts, equity))
    nav = pd.Series({ts: v for ts, v in nav_points}).sort_index()
    return {
        "nav": nav,
        "trades": trades,
        "final_shares": int(shares),
        "final_cash": float(cash),
        "commission_total": float(commission_total),
        "n_trades": len(trades),
    }


def _metrics(nav: pd.Series, capital: float) -> dict:
    """窗口复利年化、夏普、最大回撤。年化分母用窗口内日收益数。"""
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
    # 最长回撤持续交易日数，只报告。
    dur = cur = 0
    for val in dd.tolist():
        if val < 0:
            cur += 1
            dur = max(dur, cur)
        else:
            cur = 0
    calmar = (ann / abs(mdd)) if np.isfinite(ann) and np.isfinite(mdd) and mdd < 0 else float("nan")
    return {
        "annual_return": None if not np.isfinite(ann) else float(ann),
        "sharpe": None if not np.isfinite(sharpe) else float(sharpe),
        "vol": None if not np.isfinite(vol) else float(vol),
        "max_drawdown": None if not np.isfinite(mdd) else float(mdd),
        "calmar": None if not np.isfinite(calmar) else float(calmar),
        "dd_duration": int(dur),
        "n_daily": n_ret,
        "start_nav": float(nav.iloc[0]) if len(nav) else None,
        "end_nav": None if not np.isfinite(end_nav) else end_nav,
        "final_over_capital": None if not np.isfinite(growth) else float(growth),
    }


def _yearly(nav: pd.Series) -> dict:
    """自然年收益，只报告。"""
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    out = {}
    for year in range(2017, 2027):
        part = nav[nav.index.year == year]
        if part.empty:
            continue
        first = part.index[0]
        loc = nav.index.get_loc(first)
        start = float(nav.iloc[loc - 1]) if isinstance(loc, int) and loc > 0 else float(part.iloc[0])
        end = float(part.iloc[-1])
        out[str(year)] = None if start <= 0 else float(end / start - 1.0)
    return out


def _index_nav(index: pd.Series, days: Sequence[pd.Timestamp]) -> pd.Series:
    """B1 用窗口首日指数收盘归一到 10 万，无费用。"""
    px = index.reindex(days).astype(float)
    if px.isna().any():
        missing = [str(ts.date()) for ts in px[px.isna()].index]
        raise RuntimeError(f"B1 指数窗口缺日: {missing[:5]}")
    return px / float(px.iloc[0]) * 100_000.0


def _replay_ok(scheme: str, feat: pd.DataFrame, decisions: List[dict]) -> bool:
    """用决策日志重放信号状态机，核对目标仓位可重放。"""
    state = SignalState(scheme)
    for item in decisions:
        ts = pd.Timestamp(item["signal_date"])
        row = feat.loc[ts] if ts in feat.index else None
        log = state.step(row, pending=bool(item.get("pending")))
        if int(log["target"]) != int(item["target"]):
            return False
    return True


def _pkg_hashes(root: Path) -> Dict[str, str]:
    """记录已关闭包关键产物哈希，确认本轮不改写。"""
    out = {}
    for name in V1_LOCK_FILES:
        path = root / name
        out[name] = _sha256(path) if path.exists() else ""
    return out


def _verify_data_lock(d0: dict) -> List[str]:
    """回测前核对 D0 锁定的数据哈希，禁止静默换源。"""
    reasons = []
    locked = d0.get("data_lock", {}).get("files", {})
    for path in ETF_PATHS:
        expect = locked.get(path.name, {}).get("sha256")
        actual = _sha256(path)
        if expect != actual:
            reasons.append(f"{path.name} 哈希与 D0 锁定不一致")
    return reasons


def main() -> None:
    """D0 已通过后执行本包回测并写 Gate。"""
    d0 = json.loads((OUT / "d0_data_audit.json").read_text(encoding="utf-8"))
    if d0.get("status") != "PASS":
        raise RuntimeError("D0 未通过，禁止回测")
    lock_reasons = _verify_data_lock(d0)
    if lock_reasons:
        raise RuntimeError("数据锁失效: " + "; ".join(lock_reasons))

    before = base.snapshot_forward()
    v1_before = _pkg_hashes(V1_OUT)
    v2_before = _pkg_hashes(V2_OUT)
    ma560_before = _pkg_hashes(MA560_OUT)
    etf = _load_etf()
    feat = _features(etf)
    index = _load_index(WARMUP_START, FULL_END)

    windows = {
        "IS": _calendar(IS_START, IS_END),
        "OOS": _calendar(OOS_START, OOS_END),
        "FULL": _calendar(FULL_START, FULL_END),
    }
    # 交易日须与指数对齐，缺日则停止，不用指数补 ETF。
    for name, days in windows.items():
        idx_days = [pd.Timestamp(x).normalize() for x in index.index if days[0] <= pd.Timestamp(x).normalize() <= days[-1]]
        if [str(x.date()) for x in days] != [str(x.date()) for x in idx_days]:
            raise RuntimeError(f"{name} 窗口 ETF 日历与 sh000300 未对齐")
        miss_etf = [str(ts.date()) for ts in days if ts not in feat.index]
        if miss_etf:
            raise RuntimeError(f"{name} 窗口 ETF 缺日: {miss_etf[:5]}")

    report = {
        "package": PACKAGE,
        "paper": False,
        "live": False,
        "d0": "PASS",
        "windows": {
            "IS": [IS_START, IS_END],
            "OOS": [OOS_START, OOS_END],
            "FULL": [FULL_START, FULL_END],
        },
        "execution_note": "信号在研究侧按冻结规格计算并落盘；执行按 T+1 开盘、整手、冻结 ETF 费用记账。原生 LEAN 数据路径未接入已锁定的外部前复权 510300。",
        "schemes": {},
        "benchmarks": {},
        "replay_ok": {},
    }

    for win_name, days in windows.items():
        b1_nav = _index_nav(index, days)
        report["benchmarks"][win_name] = {
            "B0": {},
            "B1": {**_metrics(b1_nav, 100_000.0), "yearly": _yearly(b1_nav)},
        }
        _write(f"B1_{win_name}_nav.json", {"nav": b1_nav})
        for label, capital in CAPITALS:
            b0 = _run_b0(capital, days, feat)
            report["benchmarks"][win_name]["B0"][label] = {
                **_metrics(b0["nav"], capital),
                "n_trades": b0["n_trades"],
                "commission_total": b0["commission_total"],
                "yearly": _yearly(b0["nav"]),
            }
            _write(f"B0_{win_name}_{label}_nav.json", {"nav": b0["nav"]})
            _write(f"B0_{win_name}_{label}_trades.json", {"trades": b0["trades"]})

    replay_all = True
    g1_reasons: List[str] = []
    for scheme in SCHEMES:
        report["schemes"][scheme] = {}
        report["replay_ok"][scheme] = {}
        for win_name, days in windows.items():
            pre_day = _prev_trading_day(days[0])
            win_out = {}
            replay_win = {}
            for label, capital in CAPITALS:
                book = _run_scheme(scheme, capital, days, feat, pre_day)
                ok = _replay_ok(scheme, feat, book["decisions"])
                replay_win[label] = ok
                if not ok:
                    replay_all = False
                    g1_reasons.append(f"{scheme} {win_name} {label} 决策日志不可重放")
                if book["lot_violations"] or book["fee_missing"] or book["neg_cash_days"]:
                    g1_reasons.append(
                        f"{scheme} {win_name} {label} 整手/费用/现金违规 "
                        f"lot={book['lot_violations']} fee={book['fee_missing']} neg={book['neg_cash_days']}"
                    )
                met = _metrics(book["nav"], capital)
                b0_ann = report["benchmarks"][win_name]["B0"][label]["annual_return"]
                b1_ann = report["benchmarks"][win_name]["B1"]["annual_return"]
                win_out[label] = {
                    **met,
                    "n_trades": len(book["trades"]),
                    "unfilled": book["unfilled"],
                    "lot_violations": book["lot_violations"],
                    "fee_missing": book["fee_missing"],
                    "neg_cash_days": book["neg_cash_days"],
                    "target_changes": book["target_changes"],
                    "window_end_unfilled": book["window_end_unfilled"],
                    "commission_total": book["commission_total"],
                    "slippage_total": book["slippage_total"],
                    "cash_ratio_avg": book["cash_ratio_avg"],
                    "yearly": _yearly(book["nav"]),
                    "excess_vs_b0": None
                    if met["annual_return"] is None or b0_ann is None
                    else float(met["annual_return"] - b0_ann),
                    "excess_vs_b1": None
                    if met["annual_return"] is None or b1_ann is None
                    else float(met["annual_return"] - b1_ann),
                }
                _write(f"{scheme}_{win_name}_{label}_nav.json", {"nav": book["nav"]})
                _write(f"{scheme}_{win_name}_{label}_trades.json", {"trades": book["trades"]})
                _write(f"{scheme}_{win_name}_{label}_orders.json", {"orders": book["orders"]})
                if label == "100k":
                    _write(f"{scheme}_{win_name}_decisions.json", {"decisions": book["decisions"]})
            report["schemes"][scheme][win_name] = win_out
            report["replay_ok"][scheme][win_name] = replay_win

    m1 = report["schemes"]["M1"]["OOS"]["100k"]
    b0 = report["benchmarks"]["OOS"]["B0"]["100k"]
    b1 = report["benchmarks"]["OOS"]["B1"]
    g1 = replay_all and not g1_reasons and report["schemes"]["M1"]["OOS"]["200k"]["lot_violations"] == 0
    # G2：OOS 至少成交一次且订单可追溯；非买入持有若从不交易则 FAIL。
    g2 = int(m1["n_trades"]) >= 1 and int(m1["target_changes"]) + int(m1["n_trades"]) >= 1
    g3 = (
        m1["annual_return"] is not None
        and b0["annual_return"] is not None
        and float(m1["annual_return"]) >= float(b0["annual_return"])
    )
    # 最大回撤为负值：不高于 B0 表示 M1 回撤没有更深。
    g4 = (
        m1["max_drawdown"] is not None
        and b0["max_drawdown"] is not None
        and float(m1["max_drawdown"]) >= float(b0["max_drawdown"])
    )
    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    v1_after = _pkg_hashes(V1_OUT)
    v2_after = _pkg_hashes(V2_OUT)
    ma560_after = _pkg_hashes(MA560_OUT)
    v1_ok = v1_before == v1_after and all(v1_before.values())
    v2_ok = v2_before == v2_after and all(v2_before.values())
    ma560_ok = ma560_before == ma560_after and all(ma560_before.values())
    if not v1_ok:
        g1_reasons.append("V1 FAIL 包被改写")
        g1 = False
    if not v2_ok:
        g1_reasons.append("V2 FAIL 包被改写")
        g1 = False
    if not ma560_ok:
        g1_reasons.append("MA5/MA60 包被改写")
        g1 = False
    checks = {
        "D0": True,
        "G1": bool(g1),
        "G2": bool(g2),
        "G3": bool(g3),
        "G4": bool(g4),
        "FORWARD": bool(forward_ok),
    }
    # G5 本轮无法满足：已观察窗不能写成独立 OOS。
    hist_pass = all(checks.values())
    status = "HISTORICAL_CANDIDATE" if hist_pass else "FAIL"
    report["gate"] = {
        "status": status,
        "checks": checks,
        "g5": "NOT_MET",
        "independent_oos": False,
        "primary": "M1_observed_review_100k",
        "g1_reasons": g1_reasons,
    }
    report["forward_unchanged"] = forward_ok
    report["v1_untouched"] = v1_ok
    report["v2_untouched"] = v2_ok
    report["ma560_untouched"] = ma560_ok
    report["window_role"] = {
        "explore": [IS_START, IS_END],
        "observed_review": [OOS_START, OOS_END],
        "independent_oos": False,
    }
    report["checked_at"] = datetime.now().isoformat(timespec="seconds")
    _write("summary.json", report)

    gate = {
        "gate": PACKAGE,
        "status": status,
        "d0": "PASS",
        "checks": checks,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "v1_untouched": v1_ok,
        "v2_untouched": v2_ok,
        "ma560_untouched": ma560_ok,
        "g5": "NOT_MET",
        "independent_oos": False,
        "strategy_run": True,
        "m1_oos_100k_annual_return": m1["annual_return"],
        "b0_oos_100k_annual_return": b0["annual_return"],
        "b1_oos_annual_return": b1["annual_return"],
        "m1_oos_100k_max_drawdown": m1["max_drawdown"],
        "b0_oos_100k_max_drawdown": b0["max_drawdown"],
        "m1_oos_100k_sharpe": m1["sharpe"],
        "m1_oos_100k_target_changes": m1["target_changes"],
        "m1_oos_100k_n_trades": m1["n_trades"],
        "g1_reasons": g1_reasons,
    }
    _write("gate.json", gate)

    def pct(v):
        return "NA" if v is None else f"{v:.6f}"

    lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质",
        "- 历史探索包；已关闭 ETF 包未改写",
        "- 2023-01-03~2026-12-11 为已观察回顾窗，不是独立 OOS",
        "- 即使历史 Gate 通过，也只是历史候选，待独立验证",
        "- Paper=NO；Live=NO；Forward 未改" if forward_ok else "- Paper=NO；Live=NO；Forward 指纹异常",
        f"- Gate: {status} checks={checks}；G5=NOT_MET",
        "",
        "## D0 数据门",
        f"- 前复权 510300 覆盖 {d0.get('first_date')} ~ {d0.get('last_date')}",
        f"- 冻结窗日历日数 {d0.get('calendar_n')}；缺失 {d0.get('missing_n')}；可交易比例 {d0.get('tradable_ratio')}",
        "",
        "## 冻结窗口与执行",
        f"- 历史探索窗 {IS_START}~{IS_END}；已观察回顾窗 {OOS_START}~{OOS_END}；FULL {FULL_START}~{FULL_END}",
        "- 主方案 M1：MA20/MA60 + MA200 + 均线背离过滤 + 10% 回撤止损",
        "- 只交易 510300.SH，允许现金，现金收益 0",
        "- T 收盘信号，T+1 开盘；整手 100；佣金 0.03% 最低 5 元；滑点 0.05%；无印花税",
        "- 窗口首日开盘执行窗口前一交易日收盘信号",
        "",
        "## 主方案 M1 已观察回顾窗 100k vs B0",
        f"- M1 annual_return={pct(m1['annual_return'])} max_drawdown={pct(m1['max_drawdown'])} sharpe={pct(m1['sharpe'])} trades={m1['n_trades']} target_changes={m1['target_changes']}",
        f"- B0 annual_return={pct(b0['annual_return'])} max_drawdown={pct(b0['max_drawdown'])}",
        f"- B1 annual_return={pct(b1['annual_return'])} max_drawdown={pct(b1['max_drawdown'])}",
        f"- M1 excess_vs_b0={pct(m1['excess_vs_b0'])} excess_vs_b1={pct(m1['excess_vs_b1'])}",
        "",
        "## 对照与只报告项",
    ]
    for scheme in SCHEMES:
        oos = report["schemes"][scheme]["OOS"]["100k"]
        ins = report["schemes"][scheme]["IS"]["100k"]
        oos200 = report["schemes"][scheme]["OOS"]["200k"]
        lines.append(
            f"- {scheme}: IS100k ann={pct(ins['annual_return'])}；"
            f"OOS100k ann={pct(oos['annual_return'])} mdd={pct(oos['max_drawdown'])} "
            f"sharpe={pct(oos['sharpe'])} trades={oos['n_trades']} cash={pct(oos['cash_ratio_avg'])}；"
            f"OOS200k ann={pct(oos200['annual_return'])}"
        )
    lines.extend(
        [
            f"- B0 OOS100k ann={pct(b0['annual_return'])} mdd={pct(b0['max_drawdown'])}",
            f"- B1 OOS ann={pct(b1['annual_return'])} mdd={pct(b1['max_drawdown'])}",
            "",
            "## 缺口与边界",
            "- 对照优于主方案也只报告，不替换主方案",
            "- 本包不授权 Paper/Live，不改原股票 OOS",
            "- G5 独立验证门本轮无法满足",
            f"- V1 untouched={v1_ok}；V2 untouched={v2_ok}；MA560 untouched={ma560_ok}；replay_ok={replay_all}",
            "",
        ]
    )
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print("status", status, "checks", checks, flush=True)
    print(
        "M1 OOS 100k",
        m1["annual_return"],
        "B0",
        b0["annual_return"],
        "MDD",
        m1["max_drawdown"],
        b0["max_drawdown"],
        "trades",
        m1["n_trades"],
        flush=True,
    )


if __name__ == "__main__":
    main()
