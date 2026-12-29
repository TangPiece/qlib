#!/usr/bin/env python3
"""CSI300_ETF_MA_MECH04_2015_2026_FROZEN_V1 策略回测。

D0 通过后按冻结规格 SPEC-510300-MA-MECH-04 回测 510300.SH。
主方案 M0，对照 C1-C7 只报告，即使优于 M0 也不得替换。
评估窗 2015-01-05~2026-12-11 整窗只作历史评估，不是独立 OOS。
使用“偏离”不是“背离”。禁止搜参，不得根据结果改阈值或窗口。
Paper=NO，Live=NO，不改 EP Forward。不改写已关闭 ETF 包。
Native LEAN 无法吞入锁定前复权 parquet；用专用 T+1/整手/费用账本。
ETF 前复权不再除 Qlib $factor。主判资金 100,000 元；200,000 元只报告。
"""

from __future__ import annotations

import hashlib
import json
import math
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

PACKAGE = "CSI300_ETF_MA_MECH04_2015_2026_FROZEN_V1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
CODE = "510300.SH"
FULL_START, FULL_END = "2015-01-05", "2026-12-11"
CAPITALS = (("100k", 100_000.0), ("200k", 200_000.0))
PRIMARY_CAPITAL = "100k"
LOT = 100
COMMISSION_RATE = 0.0003
MIN_COMMISSION = 5.0
SLIPPAGE = 0.0005
LIMIT_PCT = 0.10
PRICE_TICK = 0.001
COOLDOWN_DAYS = 5
Q_WINDOW = 756
Q_MIN = 504
MISSING_STOP = 20
UNFILLED_STOP = 0.10
TURNOVER_STOP = 15.0  # 年化换手 1500%
ROUNDTRIP_STOP = 30
ETF_PATHS = (
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"),
)
QLIB_DATA = Path("/Users/900game/.qlib/qlib_data/cn_data")
SCHEMES = ("M0", "C1", "C2", "C3", "C4", "C5", "C6", "C7")
CLOSED = {
    "v1": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V1",
    "v2": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V2",
    "ma560": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_C2_MA5_MA60_HIST_2017_2026_FROZEN_V1",
    "ma_filter": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_MA_FILTER_EXPLORATION_2017_2026_FROZEN_V1",
    "ma_div": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_MA_DIVERGENCE_SELL_2017_2026_FROZEN_V1",
}
OLD_SCRIPTS = (
    _QLIB_EXAMPLES / "csi300_etf_single_asset_trend_d0_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_single_asset_trend_hist_2017_2026_frozen_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_single_asset_trend_d0_v2.py",
    _QLIB_EXAMPLES / "csi300_etf_single_asset_trend_hist_2017_2026_frozen_v2.py",
    _QLIB_EXAMPLES / "csi300_etf_c2_ma5_ma60_d0_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_c2_ma5_ma60_hist_2017_2026_frozen_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_ma_filter_exploration_d0_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_ma_filter_exploration_2017_2026_frozen_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_ma_divergence_sell_d0_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_ma_divergence_sell_2017_2026_frozen_v1.py",
)
LOCK_FILES = ("gate.json", "REPORT.md", "d0_data_audit.json")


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
    """读取沪深300指数收盘，只作 B1 基准，不用于补 ETF 价格。"""
    import qlib
    from qlib.data import D

    qlib.init(provider_uri=str(QLIB_DATA), region="cn")
    raw = D.features(["sh000300"], ["$close"], start_time=start, end_time=end, freq="day")
    if isinstance(raw.index, pd.MultiIndex):
        raw = raw.droplevel(0)
    close = raw["$close"] if "$close" in raw.columns else raw.iloc[:, 0]
    close.index = pd.to_datetime(close.index).normalize()
    return close.astype(float).sort_index()


def _emp_quantile(values: Sequence[float], p: float) -> float:
    """经验分位数：窗口内数值升序，取第 ceil(p×n) 个值；不插值。"""
    arr = np.sort(np.asarray(list(values), dtype=float))
    n = int(len(arr))
    if n <= 0:
        return float("nan")
    k = int(math.ceil(p * n))
    k = min(max(k, 1), n)
    return float(arr[k - 1])


def _rolling_asof_tm1_quantile(series: pd.Series, p: float) -> Tuple[pd.Series, pd.Series]:
    """截至 T-1 的过去 756 个有效交易日经验分位数；有效样本不足 504 则记 NaN。"""
    values = series.astype(float)
    dates = list(values.index)
    q_out: List[float] = []
    n_out: List[int] = []
    # 有效交易日按偏离有限计；T 日分位数只用严格早于 T 的样本，不含当日。
    valid_dates = [ts for ts in dates if np.isfinite(values.loc[ts])]
    valid_vals = [float(values.loc[ts]) for ts in valid_dates]
    vi = 0
    for ts in dates:
        while vi < len(valid_dates) and valid_dates[vi] < ts:
            vi += 1
        end = vi  # 严格早于 T 的有效样本数
        start = max(0, end - Q_WINDOW)
        sample = valid_vals[start:end]
        n = len(sample)
        n_out.append(n)
        if n < Q_MIN:
            q_out.append(float("nan"))
        else:
            q_out.append(_emp_quantile(sample, p))
    return pd.Series(q_out, index=values.index), pd.Series(n_out, index=values.index)


def _features(etf: pd.DataFrame) -> pd.DataFrame:
    """T 收盘计算冻结特征；窗口不足保持 NaN，禁止前向填充与未来函数。"""
    close = etf["close"].astype(float)
    out = pd.DataFrame(index=etf.index)
    out["open"] = etf["open"]
    out["close"] = close
    out["pre_close"] = etf["pre_close"]
    out["vol"] = etf["vol"]
    for w in (5, 10, 20, 30, 50, 60, 90, 120, 200):
        out[f"ma{w}"] = close.rolling(w, min_periods=w).mean()
    out["ma20_prev"] = out["ma20"].shift(1)
    out["ma60_prev"] = out["ma60"].shift(1)
    out["ma30_prev"] = out["ma30"].shift(1)
    out["ma90_prev"] = out["ma90"].shift(1)
    out["ma60_lag5"] = out["ma60"].shift(5)
    out["ma60_lag20"] = out["ma60"].shift(20)
    out["ma120_lag20"] = out["ma120"].shift(20)
    out["ma200_lag20"] = out["ma200"].shift(20)
    out["close_prev"] = close.shift(1)
    out["ma120_prev"] = out["ma120"].shift(1)
    out["ma200_prev"] = out["ma200"].shift(1)
    out["ma10_prev"] = out["ma10"].shift(1)
    out["ma50_prev"] = out["ma50"].shift(1)
    # 偏离：均线相对 MA60 的百分比偏离，不是价格背离。
    out["dev20"] = (out["ma20"] - out["ma60"]) / out["ma60"] * 100.0
    out["dev5"] = (out["ma5"] - out["ma60"]) / out["ma60"] * 100.0
    q90_20, n20 = _rolling_asof_tm1_quantile(out["dev20"], 0.90)
    q10_5, n5 = _rolling_asof_tm1_quantile(out["dev5"], 0.10)
    q90_5, n5b = _rolling_asof_tm1_quantile(out["dev5"], 0.90)
    out["q90_dev20"] = q90_20
    out["n_dev20"] = n20
    out["q10_dev5"] = q10_5
    out["q90_dev5"] = q90_5
    out["n_dev5"] = n5
    out["n_dev5_q90"] = n5b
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


def _finite(row: Optional[pd.Series], cols: Sequence[str]) -> bool:
    """所需字段全部有限且价格为正。"""
    if row is None:
        return False
    for col in cols:
        if col not in row.index or (not np.isfinite(row[col])):
            return False
    if "close" in cols and float(row["close"]) <= 0:
        return False
    return True


def _scheme_ready(scheme: str, row: Optional[pd.Series], holding: bool) -> bool:
    """按方案与持仓状态检查当日信号所需字段。缺失则不生成新信号。"""
    if row is None:
        return False
    if not _finite(row, ("close", "open")):
        return False
    if scheme == "M0":
        need = ["close", "ma10", "ma20", "ma60", "ma60_lag5"]
        if holding:
            need += ["dev20"]
        return _finite(row, need)
    if scheme == "C1":
        return _finite(row, ("ma20", "ma60", "ma20_prev", "ma60_prev"))
    if scheme == "C2":
        return _finite(row, ("close", "close_prev", "ma120", "ma120_prev", "ma120_lag20"))
    if scheme == "C3":
        return _finite(row, ("ma10", "ma20", "ma60", "ma10_prev", "ma20_prev", "ma60_prev", "ma60_lag5"))
    if scheme == "C4":
        # 分位数样本不足 504 则 C4 不生成新信号。
        if (not np.isfinite(row.get("n_dev5", np.nan))) or int(row["n_dev5"]) < Q_MIN:
            return False
        return _finite(row, ("close", "ma5", "ma60", "ma120", "ma60_lag20", "dev5", "q10_dev5", "q90_dev5"))
    if scheme == "C5":
        return _finite(row, ("ma30", "ma90", "ma30_prev", "ma90_prev"))
    if scheme == "C6":
        return _finite(row, ("close", "close_prev", "ma200", "ma200_prev", "ma200_lag20"))
    if scheme == "C7":
        return _finite(row, ("ma50", "ma90", "ma200", "ma50_prev", "ma90_prev", "ma200_prev", "ma200_lag20"))
    raise ValueError(scheme)


def _buy_signal(scheme: str, row: pd.Series) -> bool:
    """空仓买入条件。冷却与持仓过滤在状态机外层处理。"""
    c = float(row["close"])
    if scheme == "M0":
        return (
            float(row["ma20"]) > float(row["ma60"])
            and float(row["ma60"]) >= float(row["ma60_lag5"])
            and c > float(row["ma60"])
        )
    if scheme == "C1":
        return float(row["ma20"]) > float(row["ma60"]) and float(row["ma20_prev"]) <= float(row["ma60_prev"])
    if scheme == "C2":
        return (
            c > float(row["ma120"])
            and float(row["close_prev"]) <= float(row["ma120_prev"])
            and float(row["ma120"]) >= float(row["ma120_lag20"])
        )
    if scheme == "C3":
        today = float(row["ma10"]) > float(row["ma20"]) > float(row["ma60"])
        prev = float(row["ma10_prev"]) > float(row["ma20_prev"]) > float(row["ma60_prev"])
        return today and (not prev) and float(row["ma60"]) >= float(row["ma60_lag5"])
    if scheme == "C4":
        return (
            float(row["ma60"]) >= float(row["ma60_lag20"])
            and float(row["dev5"]) <= float(row["q10_dev5"])
            and float(row["dev5"]) < 0
            and c > float(row["ma5"])
            and c > float(row["ma120"])
        )
    if scheme == "C5":
        return float(row["ma30"]) > float(row["ma90"]) and float(row["ma30_prev"]) <= float(row["ma90_prev"])
    if scheme == "C6":
        return (
            c > float(row["ma200"])
            and float(row["close_prev"]) <= float(row["ma200_prev"])
            and float(row["ma200"]) >= float(row["ma200_lag20"])
        )
    if scheme == "C7":
        today = float(row["ma50"]) > float(row["ma90"]) > float(row["ma200"])
        prev = float(row["ma50_prev"]) > float(row["ma90_prev"]) > float(row["ma200_prev"])
        return today and (not prev) and float(row["ma200"]) >= float(row["ma200_lag20"])
    raise ValueError(scheme)


def _sell_signal(scheme: str, row: pd.Series) -> Tuple[bool, str]:
    """持仓卖出条件。M0 偏离分支在分位数不足时不触发。"""
    c = float(row["close"])
    if scheme == "M0":
        trend_break = float(row["ma20"]) < float(row["ma60"])
        q_ok = np.isfinite(row.get("q90_dev20", np.nan)) and np.isfinite(row.get("n_dev20", np.nan)) and int(row["n_dev20"]) >= Q_MIN
        dev_exit = False
        if q_ok:
            dev_exit = (
                float(row["dev20"]) >= float(row["q90_dev20"])
                and float(row["dev20"]) > 0
                and c < float(row["ma10"])
            )
        if dev_exit:
            return True, "dev_take_profit"
        if trend_break:
            return True, "trend_break"
        return False, "hold"
    if scheme == "C1":
        hit = float(row["ma20"]) < float(row["ma60"])
        return hit, "ma_cross_down" if hit else "hold"
    if scheme == "C2":
        hit = c < float(row["ma120"])
        return hit, "close_below_ma120" if hit else "hold"
    if scheme == "C3":
        hit = float(row["ma10"]) < float(row["ma20"]) or float(row["ma20"]) < float(row["ma60"])
        return hit, "align_break" if hit else "hold"
    if scheme == "C4":
        q_ok = np.isfinite(row.get("q90_dev5", np.nan))
        dev_exit = False
        if q_ok:
            dev_exit = (
                float(row["dev5"]) >= float(row["q90_dev5"])
                and float(row["dev5"]) > 0
                and c < float(row["ma5"])
            )
        slope_break = float(row["ma60"]) < float(row["ma60_lag20"])
        below_ma120 = c < float(row["ma120"])
        if dev_exit:
            return True, "dev_take_profit"
        if slope_break:
            return True, "ma60_slope_break"
        if below_ma120:
            return True, "close_below_ma120"
        return False, "hold"
    if scheme == "C5":
        hit = float(row["ma30"]) < float(row["ma90"])
        return hit, "ma_cross_down" if hit else "hold"
    if scheme == "C6":
        hit = c < float(row["ma200"])
        return hit, "close_below_ma200" if hit else "hold"
    if scheme == "C7":
        hit = float(row["ma50"]) < float(row["ma90"]) or float(row["ma90"]) < float(row["ma200"])
        return hit, "align_break" if hit else "hold"
    raise ValueError(scheme)


def _run_scheme(
    scheme: str,
    capital: float,
    days: Sequence[pd.Timestamp],
    feat: pd.DataFrame,
) -> dict:
    """T 收盘评估、T+1 开盘执行。评估窗从现金起步，不执行窗外信号。

    买入无法成交：信号作废不追单。卖出无法成交：继续持仓，次日重新评估。
    卖出成交后 5 个交易日内不生成买入信号，从卖出成交日起算（含成交日）。
    """
    cash = float(capital)
    shares = 0
    pending: Optional[str] = None
    pending_signal_date: Optional[str] = None
    cooldown_left = 0
    decisions: List[dict] = []
    trades: List[dict] = []
    orders: List[dict] = []
    nav_points: List[Tuple[pd.Timestamp, float]] = []
    unfilled = 0
    n_signals = 0
    lot_violations = 0
    fee_missing = 0
    neg_cash_days = 0
    commission_total = 0.0
    slippage_total = 0.0
    missing_run = 0
    max_missing_run = 0
    stop_reasons: List[str] = []
    hold_days = 0
    cash_days = 0

    def _row(ts: pd.Timestamp) -> Optional[pd.Series]:
        if ts not in feat.index:
            return None
        return feat.loc[ts]

    for i, ts in enumerate(days):
        row = _row(ts)
        exec_info = {
            "date": str(ts.date()),
            "pending_before": pending,
            "filled": False,
            "blocked": False,
            "voided": False,
        }
        sold_today = False
        if pending is not None:
            limit_up, limit_down = _limit_flags(row) if row is not None else (True, True)
            can = _tradable(row)
            open_missing = row is None or (not np.isfinite(row["open"])) or float(row["open"]) <= 0
            if pending == "buy" and shares == 0:
                if (not can) or limit_up or open_missing:
                    # 买入信号作废，不追单。
                    unfilled += 1
                    exec_info["blocked"] = True
                    exec_info["voided"] = True
                    orders.append(
                        {
                            "date": str(ts.date()),
                            "signal_date": pending_signal_date,
                            "side": "buy",
                            "status": "void_unfilled",
                            "reason": "halt_or_limit_up_or_missing_open",
                        }
                    )
                    pending = None
                    pending_signal_date = None
                else:
                    qty, px, fee = _buy_lots(cash, float(row["open"]))
                    if qty <= 0:
                        unfilled += 1
                        exec_info["blocked"] = True
                        exec_info["voided"] = True
                        orders.append(
                            {
                                "date": str(ts.date()),
                                "signal_date": pending_signal_date,
                                "side": "buy",
                                "status": "void_lot_floor",
                            }
                        )
                        pending = None
                        pending_signal_date = None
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
                        pending_signal_date = None
            elif pending == "sell" and shares > 0:
                if (not can) or limit_down or open_missing:
                    # 卖出无法成交：继续持仓，挂单取消，当日收盘重新评估。
                    unfilled += 1
                    exec_info["blocked"] = True
                    orders.append(
                        {
                            "date": str(ts.date()),
                            "signal_date": pending_signal_date,
                            "side": "sell",
                            "status": "unfilled_reeval",
                            "reason": "halt_or_limit_down_or_missing_open",
                        }
                    )
                    pending = None
                    pending_signal_date = None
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
                    sold_today = True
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
                    pending_signal_date = None
            else:
                pending = None
                pending_signal_date = None

        if sold_today:
            # 从卖出成交日起算，含成交日，共 5 个交易日不生成买入信号。
            cooldown_left = COOLDOWN_DAYS

        close = float(row["close"]) if row is not None and np.isfinite(row["close"]) and row["close"] > 0 else float("nan")
        equity = cash + (shares * close if np.isfinite(close) else 0.0)
        if cash < -0.01:
            neg_cash_days += 1
        nav_points.append((ts, equity))
        if shares > 0:
            hold_days += 1
        else:
            cash_days += 1

        holding = shares > 0
        ready = _scheme_ready(scheme, row, holding)
        reason = "keep"
        generated = None
        missing = not ready
        if missing:
            missing_run += 1
            max_missing_run = max(max_missing_run, missing_run)
            reason = "missing_keep" if holding else "missing_flat"
            if missing_run >= MISSING_STOP:
                stop_reasons.append(f"连续 {missing_run} 个交易日无法计算有效信号")
        else:
            missing_run = 0
            if holding:
                hit, sell_reason = _sell_signal(scheme, row)
                if hit:
                    generated = "sell"
                    n_signals += 1
                    reason = sell_reason
                    if i + 1 < len(days) and pending is None:
                        pending = "sell"
                        pending_signal_date = str(ts.date())
                        orders.append({"signal_date": pending_signal_date, "side": "sell", "status": "queued"})
                    elif i + 1 >= len(days):
                        orders.append(
                            {
                                "date": str(ts.date()),
                                "signal_date": str(ts.date()),
                                "side": "sell",
                                "status": "window_end_unfilled",
                            }
                        )
                else:
                    reason = "hold"
            else:
                if cooldown_left > 0:
                    reason = "cooldown"
                elif _buy_signal(scheme, row):
                    generated = "buy"
                    n_signals += 1
                    reason = "enter"
                    if i + 1 < len(days) and pending is None:
                        pending = "buy"
                        pending_signal_date = str(ts.date())
                        orders.append({"signal_date": pending_signal_date, "side": "buy", "status": "queued"})
                    elif i + 1 >= len(days):
                        orders.append(
                            {
                                "date": str(ts.date()),
                                "signal_date": str(ts.date()),
                                "side": "buy",
                                "status": "window_end_unfilled",
                            }
                        )
                else:
                    reason = "flat"

        if cooldown_left > 0:
            cooldown_left -= 1

        log = {
            "signal_date": str(ts.date()),
            "exec_date": str(days[i + 1].date()) if i + 1 < len(days) else None,
            "in_window": True,
            "holding": bool(holding),
            "shares": int(shares),
            "cash": float(cash),
            "equity": float(equity) if np.isfinite(equity) else None,
            "ready": bool(ready),
            "missing": bool(missing),
            "reason": reason,
            "generated": generated,
            "queued": pending,
            "cooldown_left_after": int(cooldown_left),
            "close": None if row is None or not np.isfinite(row.get("close", np.nan)) else float(row["close"]),
            "exec": exec_info,
        }
        decisions.append(log)

        if n_signals > 0 and (unfilled / n_signals) > UNFILLED_STOP:
            stop_reasons.append(f"无法成交信号 {unfilled}/{n_signals} 超过总信号 10%")
            # 继续跑完以便完整报告，但标记停止。
            # 冻结规格要求触发停止；不中途改规则。

    nav = pd.Series({ts: v for ts, v in nav_points}).sort_index()
    n_buy = sum(1 for t in trades if t["side"] == "buy")
    n_sell = sum(1 for t in trades if t["side"] == "sell")
    roundtrips = min(n_buy, n_sell)
    return {
        "nav": nav,
        "decisions": decisions,
        "trades": trades,
        "orders": orders,
        "unfilled": unfilled,
        "n_signals": n_signals,
        "unfilled_ratio": None if n_signals <= 0 else float(unfilled / n_signals),
        "lot_violations": lot_violations,
        "fee_missing": fee_missing,
        "neg_cash_days": neg_cash_days,
        "final_shares": int(shares),
        "final_cash": float(cash),
        "commission_total": float(commission_total),
        "slippage_total": float(slippage_total),
        "hold_days": hold_days,
        "cash_days": cash_days,
        "hold_ratio": float(hold_days / len(days)) if days else None,
        "cash_ratio": float(cash_days / len(days)) if days else None,
        "n_roundtrips": int(roundtrips),
        "max_missing_run": int(max_missing_run),
        "stop_reasons": list(dict.fromkeys(stop_reasons)),
        "window_end_unfilled": pending is not None,
    }


def _run_b0(capital: float, days: Sequence[pd.Timestamp], feat: pd.DataFrame) -> dict:
    """B0：评估窗首个交易日开盘买入，之后不卖出、不补仓，期末按收盘估值，不扣期末卖出费用。"""
    cash = float(capital)
    shares = 0
    bought = False
    nav_points = []
    trades = []
    orders = []
    commission_total = 0.0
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
        elif not bought:
            orders.append(
                {
                    "date": str(ts.date()),
                    "side": "buy",
                    "status": "deferred_first_fill",
                    "reason": "halt_or_limit_up",
                }
            )
        close = float(row["close"])
        equity = cash + shares * close
        nav_points.append((ts, equity))
    nav = pd.Series({ts: v for ts, v in nav_points}).sort_index()
    return {
        "nav": nav,
        "trades": trades,
        "orders": orders,
        "decisions": [],
        "final_shares": int(shares),
        "final_cash": float(cash),
        "commission_total": float(commission_total),
        "n_trades": len(trades),
        "n_roundtrips": 0,
        "hold_days": int(sum(1 for ts in days if True)) if shares > 0 else 0,
        "cash_days": 0 if shares > 0 else len(days),
        "hold_ratio": 1.0 if shares > 0 else 0.0,
        "cash_ratio": 0.0 if shares > 0 else 1.0,
    }


def _metrics(nav: pd.Series, capital: float) -> dict:
    """窗口复利年化、夏普、最大回撤。无风险利率 0。年化分母用窗口内日收益数。"""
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


def _index_nav(index: pd.Series, days: Sequence[pd.Timestamp]) -> pd.Series:
    """B1 用窗口首日指数收盘归一到 10 万，无费用。"""
    px = index.reindex(days).astype(float)
    if px.isna().any():
        missing = [str(ts.date()) for ts in px[px.isna()].index]
        raise RuntimeError(f"B1 指数窗口缺日: {missing[:5]}")
    return px / float(px.iloc[0]) * 100_000.0


def _turnover_ann(trades: List[dict], nav: pd.Series, n_daily: int) -> Optional[float]:
    """年化双边换手：成交名义金额之和 / 平均净值 × 252 / 日收益数。"""
    if nav.empty or n_daily <= 0:
        return None
    notional = 0.0
    for tr in trades:
        qty = float(tr.get("qty") or 0)
        px = float(tr.get("price") or 0)
        notional += qty * px
    avg = float(nav.mean())
    if avg <= 0:
        return None
    period = notional / avg
    return float(period * 252.0 / n_daily)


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


def _lookahead_check(etf: pd.DataFrame, feat: pd.DataFrame) -> List[str]:
    """抽查均线与分位数不使用未来收盘。"""
    reasons = []
    close = etf["close"].astype(float)
    probes = [pd.Timestamp("2015-01-05"), pd.Timestamp("2018-06-01"), pd.Timestamp("2023-01-03"), pd.Timestamp("2026-12-11")]
    for ts in probes:
        if ts not in close.index:
            reasons.append(f"抽查日缺失 {ts.date()}")
            continue
        hist = close.loc[:ts]
        ma20 = float(hist.tail(20).mean()) if len(hist) >= 20 else float("nan")
        got = float(feat.loc[ts, "ma20"])
        if not (np.isfinite(ma20) and np.isfinite(got) and abs(ma20 - got) < 1e-10):
            reasons.append(f"{ts.date()} MA20 与截断重算不一致")
        # 分位数不得包含当日偏离。
        if ts in feat.index:
            prev = feat.index[feat.index < ts]
            if len(prev) == 0:
                continue
            sample = feat.loc[prev, "dev20"].dropna().astype(float)
            sample = sample.iloc[-Q_WINDOW:]
            if len(sample) >= Q_MIN:
                q = _emp_quantile(sample.tolist(), 0.90)
                got_q = float(feat.loc[ts, "q90_dev20"])
                if not (np.isfinite(got_q) and abs(q - got_q) < 1e-10):
                    reasons.append(f"{ts.date()} Q90 与截至 T-1 重算不一致")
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
    closed_before = {k: _pkg_hashes(v) for k, v in CLOSED.items()}
    old_before = {p.name: _sha256(p) for p in OLD_SCRIPTS if p.exists()}
    etf = _load_etf()
    feat = _features(etf)
    index = _load_index("2012-05-28", FULL_END)
    days = _calendar(FULL_START, FULL_END)
    idx_days = [pd.Timestamp(x).normalize() for x in index.index if days[0] <= pd.Timestamp(x).normalize() <= days[-1]]
    if [str(x.date()) for x in days] != [str(x.date()) for x in idx_days]:
        raise RuntimeError("评估窗 ETF 日历与 sh000300 未对齐")
    miss_etf = [str(ts.date()) for ts in days if ts not in feat.index]
    if miss_etf:
        raise RuntimeError(f"评估窗 ETF 缺日: {miss_etf[:5]}")

    lookahead_reasons = _lookahead_check(etf, feat)

    report = {
        "package": PACKAGE,
        "spec": "SPEC-510300-MA-MECH-04",
        "paper": False,
        "live": False,
        "d0": "PASS",
        "window": [FULL_START, FULL_END],
        "window_role": "historical_evaluation_not_independent_oos",
        "independent_oos": False,
        "primary_capital": 100000,
        "report_only_capital": 200000,
        "capital_note": "冻结规格未写初始资金。执行口径：主判 100,000 元；200,000 元只报告。",
        "execution_note": "信号按冻结规格在研究侧计算并落盘；执行按 T+1 开盘、整手、冻结 ETF 费用记账。原生 LEAN 数据路径未接入已锁定的外部前复权 510300。ETF 前复权不再除 Qlib $factor。",
        "start_note": "评估窗从现金起步；窗内首个信号日为 2015-01-05 收盘，首笔策略成交最早为下一交易日开盘。B0 按规格在评估窗首个交易日开盘买入。",
        "cooldown_note": "卖出成交后 5 个交易日内不生成买入信号，从卖出成交日起算，含成交日。",
        "schemes": {},
        "benchmarks": {},
        "lookahead_reasons": lookahead_reasons,
    }

    b1_nav = _index_nav(index, days)
    b1_met = _metrics(b1_nav, 100_000.0)
    report["benchmarks"]["B1"] = {
        **b1_met,
        "annual_turnover": 0.0,
        "n_roundtrips": 0,
        "n_trades": 0,
        "hold_ratio": 1.0,
        "cash_ratio": 0.0,
        "yearly": _yearly(b1_nav),
    }
    _write("B1_nav.json", {"nav": b1_nav})
    _write("B1_trades.json", {"trades": []})
    _write("B1_orders.json", {"orders": []})
    _write("B1_decisions.json", {"decisions": [{"note": "B1 为指数买入持有，只报告，无 ETF 成交"}]})

    report["benchmarks"]["B0"] = {}
    for label, capital in CAPITALS:
        b0 = _run_b0(capital, days, feat)
        met = _metrics(b0["nav"], capital)
        to = _turnover_ann(b0["trades"], b0["nav"], met["n_daily"])
        report["benchmarks"]["B0"][label] = {
            **met,
            "n_trades": b0["n_trades"],
            "n_roundtrips": 0,
            "annual_turnover": to,
            "hold_ratio": b0["hold_ratio"],
            "cash_ratio": b0["cash_ratio"],
            "commission_total": b0["commission_total"],
            "yearly": _yearly(b0["nav"]),
        }
        _write(f"B0_{label}_nav.json", {"nav": b0["nav"]})
        _write(f"B0_{label}_trades.json", {"trades": b0["trades"]})
        _write(f"B0_{label}_orders.json", {"orders": b0["orders"]})
        if label == "100k":
            _write("B0_decisions.json", {"decisions": [{"note": "B0 买入持有，首日开盘买入后不调仓"}]})

    stop_all: List[str] = []
    exec_issues: List[str] = []
    for scheme in SCHEMES:
        report["schemes"][scheme] = {}
        for label, capital in CAPITALS:
            book = _run_scheme(scheme, capital, days, feat)
            if book["lot_violations"] or book["fee_missing"] or book["neg_cash_days"]:
                exec_issues.append(
                    f"{scheme} {label} 整手/费用/现金违规 "
                    f"lot={book['lot_violations']} fee={book['fee_missing']} neg={book['neg_cash_days']}"
                )
            met = _metrics(book["nav"], capital)
            to = _turnover_ann(book["trades"], book["nav"], met["n_daily"])
            b0_ann = report["benchmarks"]["B0"][label]["annual_return"]
            b1_ann = report["benchmarks"]["B1"]["annual_return"]
            report["schemes"][scheme][label] = {
                **met,
                "n_trades": len(book["trades"]),
                "n_roundtrips": book["n_roundtrips"],
                "annual_turnover": to,
                "hold_ratio": book["hold_ratio"],
                "cash_ratio": book["cash_ratio"],
                "hold_days": book["hold_days"],
                "cash_days": book["cash_days"],
                "unfilled": book["unfilled"],
                "n_signals": book["n_signals"],
                "unfilled_ratio": book["unfilled_ratio"],
                "lot_violations": book["lot_violations"],
                "fee_missing": book["fee_missing"],
                "neg_cash_days": book["neg_cash_days"],
                "window_end_unfilled": book["window_end_unfilled"],
                "commission_total": book["commission_total"],
                "slippage_total": book["slippage_total"],
                "max_missing_run": book["max_missing_run"],
                "stop_reasons": book["stop_reasons"],
                "yearly": _yearly(book["nav"]),
                "excess_vs_b0": None
                if met["annual_return"] is None or b0_ann is None
                else float(met["annual_return"] - b0_ann),
                "excess_vs_b1": None
                if met["annual_return"] is None or b1_ann is None
                else float(met["annual_return"] - b1_ann),
            }
            _write(f"{scheme}_{label}_nav.json", {"nav": book["nav"]})
            _write(f"{scheme}_{label}_trades.json", {"trades": book["trades"]})
            _write(f"{scheme}_{label}_orders.json", {"orders": book["orders"]})
            if label == "100k":
                _write(f"{scheme}_decisions.json", {"decisions": book["decisions"]})
            if scheme == "M0" and label == "100k":
                stop_all.extend(book["stop_reasons"])

    m0 = report["schemes"]["M0"][PRIMARY_CAPITAL]
    b0 = report["benchmarks"]["B0"][PRIMARY_CAPITAL]
    b1 = report["benchmarks"]["B1"]
    g_p1 = (
        m0["annual_return"] is not None
        and b0["annual_return"] is not None
        and float(m0["annual_return"]) > float(b0["annual_return"])
    )
    g_p2 = (
        m0["max_drawdown"] is not None
        and b0["max_drawdown"] is not None
        and abs(float(m0["max_drawdown"])) < abs(float(b0["max_drawdown"]))
    )
    g_p3 = m0["sharpe"] is not None and b0["sharpe"] is not None and float(m0["sharpe"]) > float(b0["sharpe"])
    n_rt = int(m0["n_roundtrips"])
    g_p4 = 3 <= n_rt <= 30
    if m0["annual_turnover"] is not None and float(m0["annual_turnover"]) > TURNOVER_STOP:
        stop_all.append(f"M0 年化换手 {m0['annual_turnover']} > 1500%")
    if n_rt > ROUNDTRIP_STOP:
        stop_all.append(f"M0 完整买卖回合 {n_rt} > 30")
    if m0["unfilled_ratio"] is not None and float(m0["unfilled_ratio"]) > UNFILLED_STOP:
        stop_all.append(f"M0 无法成交信号比例 {m0['unfilled_ratio']} > 10%")
    if m0["max_missing_run"] >= MISSING_STOP:
        stop_all.append(f"M0 连续 {m0['max_missing_run']} 日无法计算有效信号")
    if lookahead_reasons:
        stop_all.append("未来函数检查失败")
    stop_all = list(dict.fromkeys(stop_all))
    stopped = bool(stop_all)

    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    closed_after = {k: _pkg_hashes(v) for k, v in CLOSED.items()}
    old_after = {p.name: _sha256(p) for p in OLD_SCRIPTS if p.exists()}
    untouched = {k: closed_before[k] == closed_after[k] and all(closed_before[k].values()) for k in CLOSED}
    old_ok = old_before == old_after
    checks = {
        "D0": True,
        "G-P1": bool(g_p1),
        "G-P2": bool(g_p2),
        "G-P3": bool(g_p3),
        "G-P4": bool(g_p4),
        "FORWARD": bool(forward_ok),
        "NO_STOP": (not stopped),
        "CLOSED_UNTOUCHED": all(untouched.values()) and old_ok,
        "NO_LOOKAHEAD": not lookahead_reasons,
        "EXEC_CLEAN": not exec_issues,
    }
    m0_pass = all(
        [
            checks["D0"],
            checks["G-P1"],
            checks["G-P2"],
            checks["G-P3"],
            checks["G-P4"],
            checks["FORWARD"],
            checks["NO_STOP"],
            checks["CLOSED_UNTOUCHED"],
            checks["NO_LOOKAHEAD"],
        ]
    )
    status = "HISTORICAL_CANDIDATE" if m0_pass else "FAIL"
    tradable = bool(m0_pass)
    report["gate"] = {
        "status": status,
        "checks": checks,
        "g5": "NOT_MET",
        "independent_oos": False,
        "tradable": tradable,
        "tradable_note": "可用于交易仅当 M0 通过数据门、绩效门且未触发停止条件。即使通过也只是历史候选，不是独立 OOS，不是实盘授权。",
        "stop_reasons": stop_all,
        "exec_issues": exec_issues,
        "primary": "M0_100k",
    }
    report["forward_unchanged"] = forward_ok
    report["closed_untouched"] = untouched
    report["old_scripts_untouched"] = old_ok
    report["checked_at"] = datetime.now().isoformat(timespec="seconds")
    _write("summary.json", report)
    _write(
        "closed_package_hashes_after.json",
        {
            "closed": closed_after,
            "old_scripts": old_after,
            "untouched": untouched,
            "old_scripts_untouched": old_ok,
        },
    )
    _write(
        "closed_package_hash_check.json",
        {
            "before": {"closed": closed_before, "old_scripts": old_before},
            "after": {"closed": closed_after, "old_scripts": old_after},
            "untouched": untouched,
            "old_scripts_untouched": old_ok,
            "forward_unchanged": forward_ok,
        },
    )

    gate = {
        "gate": PACKAGE,
        "spec": "SPEC-510300-MA-MECH-04",
        "status": status,
        "d0": "PASS",
        "checks": checks,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "independent_oos": False,
        "g5": "NOT_MET",
        "strategy_run": True,
        "tradable": tradable,
        "primary_capital": 100000,
        "report_only_capital": 200000,
        "m0_100k_annual_return": m0["annual_return"],
        "m0_100k_max_drawdown": m0["max_drawdown"],
        "m0_100k_sharpe": m0["sharpe"],
        "m0_100k_n_roundtrips": m0["n_roundtrips"],
        "m0_100k_annual_turnover": m0["annual_turnover"],
        "m0_100k_hold_ratio": m0["hold_ratio"],
        "b0_100k_annual_return": b0["annual_return"],
        "b0_100k_max_drawdown": b0["max_drawdown"],
        "b0_100k_sharpe": b0["sharpe"],
        "b1_annual_return": b1["annual_return"],
        "b1_max_drawdown": b1["max_drawdown"],
        "b1_sharpe": b1["sharpe"],
        "schemes_100k": {
            name: {
                "annual_return": report["schemes"][name]["100k"]["annual_return"],
                "max_drawdown": report["schemes"][name]["100k"]["max_drawdown"],
                "sharpe": report["schemes"][name]["100k"]["sharpe"],
                "n_roundtrips": report["schemes"][name]["100k"]["n_roundtrips"],
                "annual_turnover": report["schemes"][name]["100k"]["annual_turnover"],
                "hold_ratio": report["schemes"][name]["100k"]["hold_ratio"],
            }
            for name in SCHEMES
        },
        "stop_reasons": stop_all,
        "v1_untouched": untouched["v1"],
        "v2_untouched": untouched["v2"],
        "ma560_untouched": untouched["ma560"],
        "ma_filter_untouched": untouched["ma_filter"],
        "ma_div_untouched": untouched["ma_div"],
        "old_scripts_untouched": old_ok,
        "historical_candidate_note": "即使历史 Gate 通过，也只是历史候选，不是独立 OOS，不是实盘授权",
    }
    _write("gate.json", gate)

    def pct(v):
        return "NA" if v is None else f"{v:.6f}"

    lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质",
        "- 冻结规格 SPEC-510300-MA-MECH-04；1 主方案 M0 + 7 对照 C1-C7，不增删",
        "- 只交易 510300.SH；允许空仓现金，现金收益 0",
        "- 使用“偏离”不是“背离”；偏离只是机制之一",
        "- 评估窗 2015-01-05~2026-12-11 整窗只作历史评估，不宣称独立 OOS",
        "- 2023-01-03~2026-12-11 已被此前 510300 研究观察，不得写成独立 OOS",
        "- 冻结规格未写初始资金。执行口径：主判 100,000 元；200,000 元只报告",
        "- Paper=NO；Live=NO；Forward 未改" if forward_ok else "- Paper=NO；Live=NO；Forward 指纹异常",
        f"- Gate: {status} checks={checks}；G5=NOT_MET；independent_oos=false；tradable={tradable}",
        "- 即使通过也只是历史候选，不是独立 OOS，不是实盘授权",
        "",
        "## D0 数据门",
        f"- 前复权 510300 覆盖 {d0.get('first_date')} ~ {d0.get('last_date')}",
        f"- 冻结窗日历日数 {d0.get('calendar_n')}；有效交易日 {d0.get('valid_eval_n')}；缺失 {d0.get('missing_n')}",
        f"- 预热有效交易日 {d0.get('warmup_n')}；收盘缺失比例 {d0.get('close_missing_ratio')}",
        "",
        "## 冻结窗口与执行",
        f"- 评估窗 {FULL_START}~{FULL_END}",
        "- T 收盘信号，T+1 开盘成交；不补仓；卖出全部持仓",
        "- 买入无法成交则信号作废不追单；卖出无法成交则继续持仓，次日重新评估",
        "- 卖出成交后 5 个交易日内不生成买入信号，从卖出成交日起算（含成交日）",
        "- 整手 100；买价=开盘×(1+0.05%)；卖价=开盘×(1-0.05%)；佣金 0.03% 最低 5 元；无印花税",
        "- 涨跌停 LIMIT_PCT=0.10，PRICE_TICK=0.001",
        "- 经验分位数：升序第 ceil(p×n) 个值；窗口截至 T-1 过去 756 个有效交易日；样本不足 504 则对应规则不触发/不生成新信号",
        "- B0：评估窗首个交易日开盘买入，之后不卖出、不补仓，期末按收盘估值，不扣期末卖出费用",
        "- B1 沪深300 指数只报告",
        "- 评估窗从现金起步，不执行窗外信号",
        "- Native LEAN 无法吞入锁定前复权 parquet，使用专用账本；前复权不再除 Qlib $factor",
        "",
        "## 主方案 M0 100k vs B0",
        f"- M0 annual_return={pct(m0['annual_return'])} vol={pct(m0['vol'])} sharpe={pct(m0['sharpe'])} max_drawdown={pct(m0['max_drawdown'])} calmar={pct(m0['calmar'])}",
        f"- M0 annual_turnover={pct(m0['annual_turnover'])} roundtrips={m0['n_roundtrips']} hold_ratio={pct(m0['hold_ratio'])} cash_ratio={pct(m0['cash_ratio'])}",
        f"- B0 annual_return={pct(b0['annual_return'])} vol={pct(b0['vol'])} sharpe={pct(b0['sharpe'])} max_drawdown={pct(b0['max_drawdown'])} calmar={pct(b0['calmar'])}",
        f"- B1 annual_return={pct(b1['annual_return'])} vol={pct(b1['vol'])} sharpe={pct(b1['sharpe'])} max_drawdown={pct(b1['max_drawdown'])}",
        f"- G-P1 年化>B0: {g_p1}；G-P2 |MDD|<|B0|: {g_p2}；G-P3 夏普>B0: {g_p3}；G-P4 回合 3~30: {g_p4}",
        f"- M0 200k 只报告: ann={pct(report['schemes']['M0']['200k']['annual_return'])} mdd={pct(report['schemes']['M0']['200k']['max_drawdown'])} sharpe={pct(report['schemes']['M0']['200k']['sharpe'])}",
        f"- stop_reasons: {stop_all}",
        "",
        "## 全方案 100k / 200k",
    ]
    for scheme in SCHEMES:
        a = report["schemes"][scheme]["100k"]
        b = report["schemes"][scheme]["200k"]
        lines.append(
            f"- {scheme} 100k: ann={pct(a['annual_return'])} vol={pct(a['vol'])} sharpe={pct(a['sharpe'])} "
            f"mdd={pct(a['max_drawdown'])} calmar={pct(a['calmar'])} turnover={pct(a['annual_turnover'])} "
            f"roundtrips={a['n_roundtrips']} hold={pct(a['hold_ratio'])} cash={pct(a['cash_ratio'])} "
            f"signals={a['n_signals']} unfilled={a['unfilled']}"
        )
        lines.append(
            f"  {scheme} 200k 只报告: ann={pct(b['annual_return'])} mdd={pct(b['max_drawdown'])} "
            f"sharpe={pct(b['sharpe'])} roundtrips={b['n_roundtrips']} turnover={pct(b['annual_turnover'])}"
        )
    b0_200 = report["benchmarks"]["B0"]["200k"]
    lines.extend(
        [
            f"- B0 100k: ann={pct(b0['annual_return'])} vol={pct(b0['vol'])} sharpe={pct(b0['sharpe'])} mdd={pct(b0['max_drawdown'])} calmar={pct(b0['calmar'])} turnover={pct(b0['annual_turnover'])} roundtrips=0 hold={pct(b0['hold_ratio'])} cash={pct(b0['cash_ratio'])}",
            f"- B0 200k 只报告: ann={pct(b0_200['annual_return'])} mdd={pct(b0_200['max_drawdown'])} sharpe={pct(b0_200['sharpe'])}",
            f"- B1: ann={pct(b1['annual_return'])} vol={pct(b1['vol'])} sharpe={pct(b1['sharpe'])} mdd={pct(b1['max_drawdown'])} calmar={pct(b1['calmar'])} turnover=0 roundtrips=0 hold=1 cash=0",
            "",
            "## 缺口与边界",
            "- 对照只报告，即使优于 M0 也不得替换主方案",
            "- 本包不授权 Paper/Live，不改原股票 OOS，不改 EP Forward",
            "- G5/独立验证本轮 NOT_MET",
            f"- 已关闭包 untouched={untouched}；old_scripts_untouched={old_ok}",
            f"- lookahead_reasons={lookahead_reasons}；exec_issues={exec_issues}",
            "",
        ]
    )
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print("status", status, "checks", checks, "stop", stop_all, flush=True)
    print(
        "M0 100k",
        m0["annual_return"],
        "MDD",
        m0["max_drawdown"],
        "Sharpe",
        m0["sharpe"],
        "RT",
        m0["n_roundtrips"],
        "B0",
        b0["annual_return"],
        flush=True,
    )


if __name__ == "__main__":
    main()
