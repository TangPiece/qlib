#!/usr/bin/env python3
"""CSI300_ETF_MA_DIVERGENCE_SELL_2017_2026_FROZEN_V1 策略回测。

D0 通过后按冻结规格回测 510300.SH。
在已关闭探索包 M1 上只新增卖出背离；C0 与原 M1 同规格。
2017-2022 为历史探索窗，2023-2026 为已观察回顾窗，不是独立 OOS。
各窗从现金起步。不改写已关闭 ETF 包。Paper=NO，Live=NO，不改 EP Forward。
禁止搜参。不得根据结果改阈值或替换主方案。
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

PACKAGE = "CSI300_ETF_MA_DIVERGENCE_SELL_2017_2026_FROZEN_V1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
V1_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V1"
V2_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V2"
MA560_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_C2_MA5_MA60_HIST_2017_2026_FROZEN_V1"
MA_FILTER_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_MA_FILTER_EXPLORATION_2017_2026_FROZEN_V1"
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
# 卖后错过大涨诊断：后续 21 个交易日内最大涨幅阈值，不进入 Gate。
MISS_HORIZON = 21
MISS_RISE = 0.10
ETF_PATHS = (
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"),
)
QLIB_DATA = Path("/Users/900game/.qlib/qlib_data/cn_data")
SCHEMES = ("S1", "C0", "C1", "C2")
LOCK_FILES = ("gate.json", "REPORT.md", "d0_data_audit.json")
OLD_SCRIPTS = (
    _QLIB_EXAMPLES / "csi300_etf_ma_filter_exploration_d0_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_ma_filter_exploration_2017_2026_frozen_v1.py",
)
# 已关闭探索包 M1 已观察回顾窗 100k 对账锚点；只核对，不改规格。
C0_RECON_ANN = -0.011797
C0_RECON_MDD = -0.128462
C0_RECON_TOL = 5e-6


def _sha256(path: Path) -> str:
    """分块计算文件哈希，用于数据锁与已关闭包核验。"""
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


def _m1_ready(row: Optional[pd.Series]) -> bool:
    """原 M1 / C0 关键特征是否齐全。与已关闭探索包一致，不含 MA5。"""
    if row is None:
        return False
    cols = ("close", "ma20", "ma60", "ma200", "ma60_slope21", "spread_chg10", "high21")
    return all(np.isfinite(row[c]) for c in cols)


def _sell_ready(row: Optional[pd.Series]) -> bool:
    """卖出背离方案额外需要 MA5，用于确认与强趋势豁免。"""
    if not _m1_ready(row):
        return False
    return bool(np.isfinite(row["ma5"]))


def _feat_ready(scheme: str, row: Optional[pd.Series]) -> bool:
    """按方案检查当日信号所需字段。"""
    if scheme == "C0":
        return _m1_ready(row)
    return _sell_ready(row)


def _divergence(row: pd.Series) -> bool:
    """背离日 D_T：收盘创 T-20..T 新高，但 MA20-MA60 价差 10 日未扩张。"""
    return float(row["close"]) + 1e-12 >= float(row["high21"]) and float(row["spread_chg10"]) <= 0


def _enter_m1(row: pd.Series) -> bool:
    """开仓沿用原 M1：趋势确认且当前不是均线背离。"""
    return (
        float(row["close"]) > float(row["ma200"])
        and float(row["ma20"]) > float(row["ma60"])
        and float(row["ma60_slope21"]) > 0
        and (not _divergence(row))
    )


def _exit_m1(row: pd.Series, peak: Optional[float]) -> Tuple[bool, bool]:
    """原 M1 退出：趋势破坏或持仓回撤达到 10%。"""
    close = float(row["close"])
    trend_exit = (
        close < float(row["ma60"])
        or float(row["ma20"]) < float(row["ma60"])
        or float(row["ma60_slope21"]) <= 0
    )
    dd = 1.0 - close / peak if peak and peak > 0 else 0.0
    stop_hit = dd >= 0.10
    return trend_exit or stop_hit, stop_hit


def _drawdown(close: float, peak: Optional[float]) -> float:
    """持仓回撤 = 1 - close/PeakClose；峰值缺失时按 0 处理。"""
    if peak is None or peak <= 0:
        return 0.0
    return 1.0 - close / peak


def _h_exempt(row: pd.Series, peak: Optional[float]) -> bool:
    """强趋势豁免 H_T：多头排列、斜率向上、收盘在 MA20 上、回撤 < 8%。"""
    close = float(row["close"])
    return (
        float(row["ma5"]) > float(row["ma20"]) > float(row["ma60"]) > float(row["ma200"])
        and float(row["ma60_slope21"]) > 0
        and close > float(row["ma20"])
        and _drawdown(close, peak) < 0.08
    )


def _confirmed(row: pd.Series, cand_close: float) -> bool:
    """T+1 确认：收盘低于背离日，或 MA5 跌破 MA20。"""
    return float(row["close"]) < float(cand_close) or float(row["ma5"]) < float(row["ma20"])


class SignalState:
    """单方案信号状态机。只根据 T 收盘及此前信息更新目标仓位。"""

    def __init__(self, scheme: str) -> None:
        self.scheme = scheme
        self.target = 0
        self.holding = False
        self.peak: Optional[float] = None
        self.cooldown = 0
        # 背离卖出候选：观察一个交易日，候选本身不视为已卖出。
        self.candidate = False
        self.cand_close: Optional[float] = None

    def step(self, row: Optional[pd.Series], pending: bool) -> dict:
        """推进一个信号日。挂单未成交时信号不重算，但冷却仍按交易日递减。"""
        reason = "keep"
        dd_stop = False
        missing = not _feat_ready(self.scheme, row)
        diag = {
            "divergence": False,
            "h_exempt": False,
            "candidate": bool(self.candidate),
            "candidate_start": False,
            "candidate_cancel": False,
            "confirm_sell": False,
            "immediate_sell": False,
            "exempt": False,
        }
        if pending:
            if self.cooldown > 0:
                self.cooldown -= 1
            reason = "pending_keep"
        elif missing:
            # 缺失：不新开仓；已持仓保持上一有效目标。候选关键数据缺失则取消候选。
            if self.candidate:
                self.candidate = False
                self.cand_close = None
                diag["candidate_cancel"] = True
            self.target = 1 if self.holding else 0
            if self.cooldown > 0:
                self.cooldown -= 1
            reason = "missing_keep" if self.holding else "missing_flat"
        elif self.scheme == "C0":
            reason, dd_stop = self._step_c0(row)
        else:
            reason, dd_stop, diag = self._step_sell(row)
        close = None if row is None or not np.isfinite(row.get("close", np.nan)) else float(row["close"])
        # 背离日按 D_T 定义统计，空仓过滤日也计入；不改变目标仓位。
        d_flag = bool(row is not None and _m1_ready(row) and _divergence(row))
        return {
            "target": int(self.target),
            "reason": reason,
            "cooldown_left": int(self.cooldown),
            "dd_stop": bool(dd_stop),
            "holding": bool(self.holding),
            "peak": None if self.peak is None else float(self.peak),
            "close": close,
            "ma5": None if row is None or not np.isfinite(row.get("ma5", np.nan)) else float(row["ma5"]),
            "ma20": None if row is None or not np.isfinite(row.get("ma20", np.nan)) else float(row["ma20"]),
            "ma60": None if row is None or not np.isfinite(row.get("ma60", np.nan)) else float(row["ma60"]),
            "ma200": None if row is None or not np.isfinite(row.get("ma200", np.nan)) else float(row["ma200"]),
            "ma60_slope21": None
            if row is None or not np.isfinite(row.get("ma60_slope21", np.nan))
            else float(row["ma60_slope21"]),
            "spread_chg10": None
            if row is None or not np.isfinite(row.get("spread_chg10", np.nan))
            else float(row["spread_chg10"]),
            "divergence": d_flag,
            "h_exempt": bool(diag["h_exempt"]),
            "candidate": bool(self.candidate),
            "candidate_start": bool(diag["candidate_start"]),
            "candidate_cancel": bool(diag["candidate_cancel"]),
            "confirm_sell": bool(diag["confirm_sell"]),
            "immediate_sell": bool(diag["immediate_sell"]),
            "exempt": bool(diag["exempt"]),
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
            self.candidate = False
            self.cand_close = None
        self.target = int(new_target)

    def _step_c0(self, row: pd.Series) -> Tuple[str, bool]:
        """C0 = 原 M1：背离只禁止新开仓，持仓期不因背离卖出。"""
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
                    self.cooldown = 10
                return ("dd_stop" if stop_hit else "trend_exit"), bool(stop_hit)
            return "hold", False
        if _enter_m1(row):
            self._apply_target(1, close)
            return "enter", False
        self._apply_target(0, close)
        return ("divergence_block" if _divergence(row) else "flat"), False

    def _step_sell(self, row: pd.Series) -> Tuple[str, bool, dict]:
        """S1/C1/C2：开仓与原退出同 M1，持仓期按方案处理卖出背离。"""
        close = float(row["close"])
        diag = {
            "divergence": False,
            "h_exempt": False,
            "candidate": bool(self.candidate),
            "candidate_start": False,
            "candidate_cancel": False,
            "confirm_sell": False,
            "immediate_sell": False,
            "exempt": False,
        }
        use_exempt = self.scheme in ("S1", "C1")
        confirm_mode = self.scheme in ("S1", "C2")
        if self.cooldown > 0:
            self._apply_target(0, close)
            self.cooldown -= 1
            return "cooldown", False, diag
        if self.holding:
            self.peak = close if self.peak is None else max(self.peak, close)
            d_t = _divergence(row)
            h_t = _h_exempt(row, self.peak) if use_exempt else False
            diag["divergence"] = bool(d_t)
            diag["h_exempt"] = bool(h_t)
            should_exit, stop_hit = _exit_m1(row, self.peak)
            # 原退出优先于背离候选：同日触发则按原退出，不等确认。
            if should_exit:
                if self.candidate:
                    diag["candidate_cancel"] = True
                self._apply_target(0, close)
                if stop_hit:
                    self.cooldown = 10
                return ("dd_stop" if stop_hit else "trend_exit"), bool(stop_hit), diag
            if confirm_mode and self.candidate:
                # T+1：H_T 取消；确认且未触发原退出则目标改 0，下一开盘卖。
                if use_exempt and h_t:
                    self.candidate = False
                    self.cand_close = None
                    diag["candidate_cancel"] = True
                    diag["exempt"] = True
                    # 取消后若当日仍背离且再次不豁免，允许重新进入候选。
                elif self.cand_close is None or (not _sell_ready(row)):
                    self.candidate = False
                    self.cand_close = None
                    diag["candidate_cancel"] = True
                    return "candidate_missing_cancel", False, diag
                elif _confirmed(row, float(self.cand_close)):
                    self._apply_target(0, close)
                    diag["confirm_sell"] = True
                    return "confirm_sell", False, diag
                else:
                    self.candidate = False
                    self.cand_close = None
                    diag["candidate_cancel"] = True
            if d_t:
                if use_exempt and h_t:
                    diag["exempt"] = True
                    return "hold_exempt", False, diag
                if self.scheme == "C1":
                    self._apply_target(0, close)
                    diag["immediate_sell"] = True
                    return "immediate_sell", False, diag
                if confirm_mode and not self.candidate:
                    self.candidate = True
                    self.cand_close = close
                    diag["candidate_start"] = True
                    return "candidate_start", False, diag
            return "hold", False, diag
        if _enter_m1(row):
            self._apply_target(1, close)
            return "enter", False, diag
        self._apply_target(0, close)
        return ("divergence_block" if _divergence(row) else "flat"), False, diag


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

    # 窗口首日开盘执行预热末日信号，符合 T+1；窗口从现金起步。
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
        # 仅目标变化且当前无挂单时，下一开盘交易。候选观察日本身不改目标。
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
            elif (not pending_flag) and i + 1 >= len(days):
                desired = int(log["target"])
                held = 1 if shares > 0 else 0
                if desired != held:
                    # 窗口末确认卖出但执行日超出窗口：记录未成交，不补算。
                    log["window_end_unfilled"] = True
                    orders.append(
                        {
                            "date": str(ts.date()),
                            "signal_date": str(ts.date()),
                            "side": "buy" if desired == 1 else "sell",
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


def _monthly(nav: pd.Series) -> dict:
    """自然月收益，只报告。"""
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    out = {}
    grouped = nav.groupby([nav.index.year, nav.index.month])
    keys = list(grouped.groups.keys())
    for year, month in keys:
        part = grouped.get_group((year, month))
        first = part.index[0]
        loc = nav.index.get_loc(first)
        start = float(nav.iloc[loc - 1]) if isinstance(loc, int) and loc > 0 else float(part.iloc[0])
        end = float(part.iloc[-1])
        out[f"{year:04d}-{month:02d}"] = None if start <= 0 else float(end / start - 1.0)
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
    for name in LOCK_FILES:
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


def _diag_counts(decisions: List[dict]) -> dict:
    """统计窗口内背离日、候选、豁免、确认卖出；窗口外预热信号不计。"""
    n_div = n_hold_div = n_cand = n_exempt = n_confirm = n_imm = 0
    hold_reasons = {
        "hold",
        "hold_exempt",
        "candidate_start",
        "candidate_missing_cancel",
        "confirm_sell",
        "immediate_sell",
        "dd_stop",
        "trend_exit",
    }
    for item in decisions:
        if not item.get("in_window"):
            continue
        if item.get("divergence"):
            n_div += 1
            # 持仓期背离：卖出后 holding 可能已是 False，用 reason 辅助识别。
            if item.get("holding") or item.get("reason") in hold_reasons:
                n_hold_div += 1
        if item.get("candidate_start"):
            n_cand += 1
        if item.get("exempt"):
            n_exempt += 1
        if item.get("confirm_sell"):
            n_confirm += 1
        if item.get("immediate_sell"):
            n_imm += 1
    return {
        "divergence_days": n_div,
        "holding_divergence_days": n_hold_div,
        "candidate_starts": n_cand,
        "exempt_n": n_exempt,
        "confirm_sells": n_confirm,
        "immediate_sells": n_imm,
    }


def _missed_rallies(trades: List[dict], feat: pd.DataFrame) -> dict:
    """卖出成交后 21 个交易日内，前复权收盘相对成交价最大涨幅 >=10% 计一次。只诊断。"""
    dates = list(feat.index)
    loc = {ts: i for i, ts in enumerate(dates)}
    events = []
    n_sell = 0
    n_event = 0
    n_incomplete = 0
    for tr in trades:
        if tr.get("side") != "sell":
            continue
        n_sell += 1
        ts = pd.Timestamp(tr["date"])
        if ts not in loc:
            n_incomplete += 1
            continue
        i = loc[ts]
        fill = float(tr["price"])
        future = dates[i + 1 : i + 1 + MISS_HORIZON]
        if fill <= 0:
            n_incomplete += 1
            continue
        if len(future) < MISS_HORIZON:
            n_incomplete += 1
        if not future:
            events.append(
                {
                    "sell_date": str(ts.date()),
                    "fill_price": fill,
                    "max_rise": None,
                    "ret_21": None,
                    "event": False,
                    "horizon_n": 0,
                }
            )
            continue
        closes = [float(feat.loc[d, "close"]) for d in future if np.isfinite(feat.loc[d, "close"])]
        max_rise = (max(closes) / fill - 1.0) if closes else None
        last = closes[-1] if closes else None
        ret_h = (last / fill - 1.0) if last is not None else None
        event = bool(max_rise is not None and max_rise >= MISS_RISE)
        if event:
            n_event += 1
        events.append(
            {
                "sell_date": str(ts.date()),
                "fill_price": fill,
                "max_rise": max_rise,
                "ret_21": ret_h,
                "event": event,
                "horizon_n": len(future),
            }
        )
    rises = [e["max_rise"] for e in events if e["max_rise"] is not None]
    rets = [e["ret_21"] for e in events if e["ret_21"] is not None]
    return {
        "n_sells": n_sell,
        "n_events": n_event,
        "n_incomplete_horizon": n_incomplete,
        "max_rise_max": None if not rises else float(max(rises)),
        "max_rise_mean": None if not rises else float(np.mean(rises)),
        "ret_21_mean": None if not rets else float(np.mean(rets)),
        "events": events,
    }


def _turnover(trades: List[dict], nav: pd.Series) -> Optional[float]:
    """双边换手：成交名义金额之和 / 平均净值。"""
    if nav.empty:
        return None
    notional = 0.0
    for tr in trades:
        qty = float(tr.get("qty") or 0)
        px = float(tr.get("price") or 0)
        notional += qty * px
    avg = float(nav.mean())
    if avg <= 0:
        return None
    return notional / avg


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
    ma_filter_before = _pkg_hashes(MA_FILTER_OUT)
    old_before = {p.name: _sha256(p) for p in OLD_SCRIPTS}
    etf = _load_etf()
    feat = _features(etf)
    index = _load_index(WARMUP_START, FULL_END)

    windows = {
        "IS": _calendar(IS_START, IS_END),
        "OOS": _calendar(OOS_START, OOS_END),
        "FULL": _calendar(FULL_START, FULL_END),
    }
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
        "diagnostics": {},
    }

    for win_name, days in windows.items():
        b1_nav = _index_nav(index, days)
        report["benchmarks"][win_name] = {
            "B0": {},
            "B1": {**_metrics(b1_nav, 100_000.0), "yearly": _yearly(b1_nav), "monthly": _monthly(b1_nav)},
        }
        _write(f"B1_{win_name}_nav.json", {"nav": b1_nav})
        for label, capital in CAPITALS:
            b0 = _run_b0(capital, days, feat)
            report["benchmarks"][win_name]["B0"][label] = {
                **_metrics(b0["nav"], capital),
                "n_trades": b0["n_trades"],
                "commission_total": b0["commission_total"],
                "yearly": _yearly(b0["nav"]),
                "monthly": _monthly(b0["nav"]),
            }
            _write(f"B0_{win_name}_{label}_nav.json", {"nav": b0["nav"]})
            _write(f"B0_{win_name}_{label}_trades.json", {"trades": b0["trades"]})

    replay_all = True
    g1_reasons: List[str] = []
    for scheme in SCHEMES:
        report["schemes"][scheme] = {}
        report["replay_ok"][scheme] = {}
        report["diagnostics"][scheme] = {}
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
                diag = _diag_counts(book["decisions"])
                miss = _missed_rallies(book["trades"], feat)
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
                    "turnover": _turnover(book["trades"], book["nav"]),
                    "yearly": _yearly(book["nav"]),
                    "monthly": _monthly(book["nav"]),
                    "excess_vs_b0": None
                    if met["annual_return"] is None or b0_ann is None
                    else float(met["annual_return"] - b0_ann),
                    "excess_vs_b1": None
                    if met["annual_return"] is None or b1_ann is None
                    else float(met["annual_return"] - b1_ann),
                    "diagnostics": diag,
                    "missed_rally": {k: v for k, v in miss.items() if k != "events"},
                }
                _write(f"{scheme}_{win_name}_{label}_nav.json", {"nav": book["nav"]})
                _write(f"{scheme}_{win_name}_{label}_trades.json", {"trades": book["trades"]})
                _write(f"{scheme}_{win_name}_{label}_orders.json", {"orders": book["orders"]})
                if label == "100k":
                    _write(f"{scheme}_{win_name}_decisions.json", {"decisions": book["decisions"]})
                    _write(f"{scheme}_{win_name}_missed_rally.json", miss)
                    report["diagnostics"][scheme][win_name] = {**diag, "missed_rally": {k: v for k, v in miss.items() if k != "events"}}
            report["schemes"][scheme][win_name] = win_out
            report["replay_ok"][scheme][win_name] = replay_win

    s1 = report["schemes"]["S1"]["OOS"]["100k"]
    c0 = report["schemes"]["C0"]["OOS"]["100k"]
    b0 = report["benchmarks"]["OOS"]["B0"]["100k"]
    b1 = report["benchmarks"]["OOS"]["B1"]
    g1 = replay_all and not g1_reasons and report["schemes"]["S1"]["OOS"]["200k"]["lot_violations"] == 0
    g2 = int(s1["n_trades"]) >= 1 and int(s1["target_changes"]) >= 1
    g3 = (
        s1["annual_return"] is not None
        and b0["annual_return"] is not None
        and float(s1["annual_return"]) >= float(b0["annual_return"])
    )
    # 最大回撤为负值：S1 MDD >= B0 MDD 表示回撤没有更深。
    g4 = (
        s1["max_drawdown"] is not None
        and b0["max_drawdown"] is not None
        and float(s1["max_drawdown"]) >= float(b0["max_drawdown"])
    )
    c0_ann_ok = c0["annual_return"] is not None and abs(float(c0["annual_return"]) - C0_RECON_ANN) <= C0_RECON_TOL
    c0_mdd_ok = c0["max_drawdown"] is not None and abs(float(c0["max_drawdown"]) - C0_RECON_MDD) <= C0_RECON_TOL
    c0_recon = {
        "anchor_annual_return": C0_RECON_ANN,
        "anchor_max_drawdown": C0_RECON_MDD,
        "c0_annual_return": c0["annual_return"],
        "c0_max_drawdown": c0["max_drawdown"],
        "annual_close": bool(c0_ann_ok),
        "mdd_close": bool(c0_mdd_ok),
        "status": "MATCH" if (c0_ann_ok and c0_mdd_ok) else "GAP",
    }

    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    v1_after = _pkg_hashes(V1_OUT)
    v2_after = _pkg_hashes(V2_OUT)
    ma560_after = _pkg_hashes(MA560_OUT)
    ma_filter_after = _pkg_hashes(MA_FILTER_OUT)
    old_after = {p.name: _sha256(p) for p in OLD_SCRIPTS}
    v1_ok = v1_before == v1_after and all(v1_before.values())
    v2_ok = v2_before == v2_after and all(v2_before.values())
    ma560_ok = ma560_before == ma560_after and all(ma560_before.values())
    ma_filter_ok = ma_filter_before == ma_filter_after and all(ma_filter_before.values())
    old_ok = old_before == old_after
    if not v1_ok:
        g1_reasons.append("V1 包被改写")
        g1 = False
    if not v2_ok:
        g1_reasons.append("V2 包被改写")
        g1 = False
    if not ma560_ok:
        g1_reasons.append("MA5/MA60 包被改写")
        g1 = False
    if not ma_filter_ok:
        g1_reasons.append("MA_FILTER 探索包被改写")
        g1 = False
    if not old_ok:
        g1_reasons.append("旧探索脚本被改写")
        g1 = False
    checks = {
        "D0": True,
        "G1": bool(g1),
        "G2": bool(g2),
        "G3": bool(g3),
        "G4": bool(g4),
        "FORWARD": bool(forward_ok),
    }
    hist_pass = all(checks.values())
    status = "HISTORICAL_CANDIDATE" if hist_pass else "FAIL"
    report["gate"] = {
        "status": status,
        "checks": checks,
        "g5": "NOT_MET",
        "independent_oos": False,
        "primary": "S1_observed_review_100k",
        "g1_reasons": g1_reasons,
        "c0_recon": c0_recon,
    }
    report["forward_unchanged"] = forward_ok
    report["v1_untouched"] = v1_ok
    report["v2_untouched"] = v2_ok
    report["ma560_untouched"] = ma560_ok
    report["ma_filter_untouched"] = ma_filter_ok
    report["old_scripts_untouched"] = old_ok
    report["window_role"] = {
        "explore": [IS_START, IS_END],
        "observed_review": [OOS_START, OOS_END],
        "independent_oos": False,
    }
    report["checked_at"] = datetime.now().isoformat(timespec="seconds")
    _write("summary.json", report)
    _write(
        "closed_package_hashes_after.json",
        {
            "v1": v1_after,
            "v2": v2_after,
            "ma560": ma560_after,
            "ma_filter": ma_filter_after,
            "old_scripts": old_after,
            "v1_untouched": v1_ok,
            "v2_untouched": v2_ok,
            "ma560_untouched": ma560_ok,
            "ma_filter_untouched": ma_filter_ok,
            "old_scripts_untouched": old_ok,
        },
    )
    _write(
        "closed_package_hash_check.json",
        {
            "before": {
                "v1": v1_before,
                "v2": v2_before,
                "ma560": ma560_before,
                "ma_filter": ma_filter_before,
                "old_scripts": old_before,
            },
            "after": {
                "v1": v1_after,
                "v2": v2_after,
                "ma560": ma560_after,
                "ma_filter": ma_filter_after,
                "old_scripts": old_after,
            },
            "untouched": {
                "v1": v1_ok,
                "v2": v2_ok,
                "ma560": ma560_ok,
                "ma_filter": ma_filter_ok,
                "old_scripts": old_ok,
            },
        },
    )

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
        "ma_filter_untouched": ma_filter_ok,
        "g5": "NOT_MET",
        "independent_oos": False,
        "strategy_run": True,
        "s1_oos_100k_annual_return": s1["annual_return"],
        "s1_oos_100k_max_drawdown": s1["max_drawdown"],
        "s1_oos_100k_sharpe": s1["sharpe"],
        "s1_oos_100k_n_trades": s1["n_trades"],
        "s1_oos_100k_target_changes": s1["target_changes"],
        "c0_oos_100k_annual_return": c0["annual_return"],
        "c0_oos_100k_max_drawdown": c0["max_drawdown"],
        "b0_oos_100k_annual_return": b0["annual_return"],
        "b0_oos_100k_max_drawdown": b0["max_drawdown"],
        "b1_oos_annual_return": b1["annual_return"],
        "c0_recon": c0_recon,
        "g1_reasons": g1_reasons,
        "historical_candidate_note": "即使历史 Gate 通过，也只是已观察窗口的历史候选，不是独立 OOS 通过",
    }
    _write("gate.json", gate)

    def pct(v):
        return "NA" if v is None else f"{v:.6f}"

    s1_is = report["schemes"]["S1"]["IS"]["100k"]
    lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质",
        "- 在已关闭探索包 M1 上只新增卖出背离；事前注册 1 主 + 3 对照",
        "- 2023-01-03~2026-12-11 为已观察回顾窗，不是独立 OOS",
        "- 即使历史 Gate 通过，也只是历史候选，待独立验证",
        "- Paper=NO；Live=NO；Forward 未改" if forward_ok else "- Paper=NO；Live=NO；Forward 指纹异常",
        f"- Gate: {status} checks={checks}；G5=NOT_MET；independent_oos=false",
        "",
        "## D0 数据门",
        f"- 前复权 510300 覆盖 {d0.get('first_date')} ~ {d0.get('last_date')}",
        f"- 冻结窗日历日数 {d0.get('calendar_n')}；缺失 {d0.get('missing_n')}；可交易比例 {d0.get('tradable_ratio')}",
        "",
        "## 冻结窗口与执行",
        f"- 历史探索窗 {IS_START}~{IS_END}；已观察回顾窗 {OOS_START}~{OOS_END}；FULL {FULL_START}~{FULL_END}",
        "- 主方案 S1：原 M1 开仓/原退出 + 持仓期卖出背离（确认一日 + 强趋势豁免）",
        "- C0=原 M1 无卖出背离；C1=立即卖出；C2=确认卖出但无豁免",
        "- 只交易 510300.SH，允许现金，现金收益 0",
        "- T 收盘信号，T+1 开盘；确认信号在 T+1 收盘产生则 T+2 开盘执行",
        "- 整手 100；佣金 0.03% 最低 5 元；滑点 0.05%；无印花税",
        "- 窗口首日开盘执行窗口前一交易日收盘信号",
        "- G3/G4 只看已观察回顾窗 100k，不把该窗写成独立 OOS",
        "",
        "## 主方案 S1 已观察回顾窗 100k vs B0",
        f"- S1 annual_return={pct(s1['annual_return'])} max_drawdown={pct(s1['max_drawdown'])} sharpe={pct(s1['sharpe'])} trades={s1['n_trades']} target_changes={s1['target_changes']}",
        f"- B0 annual_return={pct(b0['annual_return'])} max_drawdown={pct(b0['max_drawdown'])}",
        f"- B1 annual_return={pct(b1['annual_return'])} max_drawdown={pct(b1['max_drawdown'])}",
        f"- S1 excess_vs_b0={pct(s1['excess_vs_b0'])} excess_vs_b1={pct(s1['excess_vs_b1'])}",
        f"- S1 探索窗 100k ann={pct(s1_is['annual_return'])} mdd={pct(s1_is['max_drawdown'])}",
        "",
        "## 对照与只报告项",
    ]
    for scheme in SCHEMES:
        oos = report["schemes"][scheme]["OOS"]["100k"]
        ins = report["schemes"][scheme]["IS"]["100k"]
        oos200 = report["schemes"][scheme]["OOS"]["200k"]
        diag_is = report["diagnostics"][scheme]["IS"]
        diag = report["diagnostics"][scheme]["OOS"]
        lines.append(
            f"- {scheme}: IS100k ann={pct(ins['annual_return'])} mdd={pct(ins['max_drawdown'])} "
            f"sharpe={pct(ins['sharpe'])} trades={ins['n_trades']}；"
            f"已观察回顾窗100k ann={pct(oos['annual_return'])} mdd={pct(oos['max_drawdown'])} "
            f"sharpe={pct(oos['sharpe'])} trades={oos['n_trades']} cash={pct(oos['cash_ratio_avg'])}；"
            f"已观察回顾窗200k ann={pct(oos200['annual_return'])}"
        )
        lines.append(
            f"  探索窗诊断: 背离日={diag_is['divergence_days']} 持仓背离日={diag_is['holding_divergence_days']} "
            f"候选={diag_is['candidate_starts']} 豁免={diag_is['exempt_n']} "
            f"确认卖出={diag_is['confirm_sells']} 立即卖出={diag_is['immediate_sells']} "
            f"错过大涨={diag_is['missed_rally']['n_events']} "
            f"卖后21日最大涨幅均值={pct(diag_is['missed_rally']['max_rise_mean'])} "
            f"卖后21日收益均值={pct(diag_is['missed_rally']['ret_21_mean'])}"
        )
        lines.append(
            f"  已观察回顾窗诊断: 背离日={diag['divergence_days']} 持仓背离日={diag['holding_divergence_days']} "
            f"候选={diag['candidate_starts']} 豁免={diag['exempt_n']} "
            f"确认卖出={diag['confirm_sells']} 立即卖出={diag['immediate_sells']} "
            f"错过大涨={diag['missed_rally']['n_events']} "
            f"卖后21日最大涨幅均值={pct(diag['missed_rally']['max_rise_mean'])} "
            f"卖后21日收益均值={pct(diag['missed_rally']['ret_21_mean'])}"
        )
    lines.extend(
        [
            f"- B0 已观察回顾窗100k ann={pct(b0['annual_return'])} mdd={pct(b0['max_drawdown'])}",
            f"- B1 已观察回顾窗 ann={pct(b1['annual_return'])} mdd={pct(b1['max_drawdown'])}",
            "",
            "## C0 与已关闭 M1 对账",
            f"- 锚点 已观察回顾窗100k ann≈{C0_RECON_ANN} mdd≈{C0_RECON_MDD}",
            f"- C0 已观察回顾窗100k ann={c0['annual_return']} mdd={c0['max_drawdown']}",
            f"- 对账状态: {c0_recon['status']}",
            "",
            "## 缺口与边界",
            "- 对照优于主方案也只报告，不替换主方案",
            "- 本包不授权 Paper/Live，不改原股票 OOS",
            "- G5 独立验证门本轮无法满足",
            f"- V1 untouched={v1_ok}；V2 untouched={v2_ok}；MA560 untouched={ma560_ok}；MA_FILTER untouched={ma_filter_ok}；replay_ok={replay_all}",
            "- 卖后错过大涨只作诊断，不回写信号，不进入 PASS/FAIL",
            "",
        ]
    )
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print("status", status, "checks", checks, "c0_recon", c0_recon["status"], flush=True)
    print(
        "S1 review 100k",
        s1["annual_return"],
        "C0",
        c0["annual_return"],
        "B0",
        b0["annual_return"],
        "MDD",
        s1["max_drawdown"],
        b0["max_drawdown"],
        "trades",
        s1["n_trades"],
        flush=True,
    )


if __name__ == "__main__":
    main()
