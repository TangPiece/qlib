#!/usr/bin/env python3
"""SPEC-510300-VNMS-MECH-01 的特征与信号状态机。

只计算 T 收盘可得信号，不跑账本、不计算净值、不生成绩效。
波动率严格截至 T-1。Paper=NO，Live=NO。
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

# 冻结参数：禁止搜参。
MA_FAST = 10
MA_MID = 20
MA_SLOW = 60
VOL_WINDOW = 20
VNMS_THRESHOLD = 1.0
COOLDOWN_DAYS = 5  # 卖出成交日为第 1 日，第 5 日仍禁止买入
MISSING_STOP = 20
LOT = 100
COMMISSION_RATE = 0.0003
MIN_COMMISSION = 5.0
SLIPPAGE = 0.0005
LIMIT_PCT = 0.10
PRICE_TICK = 0.001


def features(etf: pd.DataFrame) -> pd.DataFrame:
    """计算均线、对数偏离和 T-1 波动率标准化 VNMS。窗口不足保持缺失。"""
    close = etf["close"].astype(float)
    out = pd.DataFrame(index=etf.index)
    out["open"] = etf["open"].astype(float)
    out["close"] = close
    out["pre_close"] = etf["pre_close"].astype(float)
    out["vol"] = etf["vol"].astype(float)
    out["ma10"] = close.rolling(MA_FAST, min_periods=MA_FAST).mean()
    out["ma20"] = close.rolling(MA_MID, min_periods=MA_MID).mean()
    out["ma60"] = close.rolling(MA_SLOW, min_periods=MA_SLOW).mean()
    out["ma60_lag5"] = out["ma60"].shift(5)
    out["ma20_prev"] = out["ma20"].shift(1)
    out["ma60_prev"] = out["ma60"].shift(1)
    out["close_prev"] = close.shift(1)
    out["log_ret"] = np.log(close / close.shift(1))
    # 波动率窗口是 T-20..T-1 的 20 个对数收益，不含当日。
    out["sigma20_tm1"] = out["log_ret"].shift(1).rolling(VOL_WINDOW, min_periods=VOL_WINDOW).std(ddof=1)
    spread = np.log(out["ma20"] / out["ma60"])
    scale = out["sigma20_tm1"] * np.sqrt(VOL_WINDOW)
    vnms = spread / scale
    vnms = vnms.where(np.isfinite(vnms) & (out["sigma20_tm1"] > 0) & (out["ma20"] > 0) & (out["ma60"] > 0))
    out["spread"] = spread
    out["vnms"] = vnms
    out["vnms_lag1"] = vnms.shift(1)
    out["vnms_lag2"] = vnms.shift(2)
    return out


def _finite(row: Optional[pd.Series], cols: Sequence[str]) -> bool:
    """所需字段全部有限。"""
    if row is None:
        return False
    for col in cols:
        if col not in row.index or (not np.isfinite(row[col])):
            return False
    return True


def buy_ready(row: Optional[pd.Series], reentry: bool) -> bool:
    """首次开仓与再入场所需字段是否齐全。"""
    cols = ["close", "ma20", "ma60", "ma60_lag5"]
    if reentry:
        cols += ["close_prev", "ma60_prev"]
    return _finite(row, cols)


def sell_ready(row: Optional[pd.Series], scheme: str) -> bool:
    """卖出评估所需字段。C0 不依赖 VNMS。"""
    if scheme == "C0":
        return _finite(row, ["close", "ma20", "ma60"])
    return _finite(row, ["close", "ma10", "ma20", "ma60"])


def first_entry(row: pd.Series) -> bool:
    """尚未发生卖出成交时的首次开仓条件。"""
    return (
        float(row["ma20"]) > float(row["ma60"])
        and float(row["ma60"]) >= float(row["ma60_lag5"])
        and float(row["close"]) > float(row["ma60"])
    )


def reentry(row: pd.Series) -> bool:
    """卖出并结束冷却后的再入场：额外要求连续两日收盘站上 MA60。"""
    return first_entry(row) and float(row["close_prev"]) > float(row["ma60_prev"])


def vnms_exhaustion(row: pd.Series) -> bool:
    """偏离衰竭：VNMS 过阈值、连续两日下降，且收盘跌破 MA10。"""
    if not _finite(row, ["vnms", "vnms_lag1", "vnms_lag2", "close", "ma10"]):
        return False
    return (
        float(row["vnms"]) >= VNMS_THRESHOLD
        and float(row["vnms"]) < float(row["vnms_lag1"]) < float(row["vnms_lag2"])
        and float(row["close"]) < float(row["ma10"])
    )


def trend_break(row: pd.Series) -> bool:
    """中期趋势破坏：MA20 跌破 MA60。"""
    return float(row["ma20"]) < float(row["ma60"])


def sell_reasons(scheme: str, row: pd.Series) -> List[str]:
    """返回当日触发的卖出原因。同日可同时保留两个原因，但只对应一笔卖出。"""
    reasons: List[str] = []
    if scheme == "M1" and vnms_exhaustion(row):
        reasons.append("vnms_exhaustion")
    if trend_break(row):
        reasons.append("trend_break")
    if scheme == "C1":
        return ["ma_cross_down"] if trend_break(row) else []
    return reasons


class SignalState:
    """M1/C0/C1 信号状态机。只根据收盘信息更新目标，不模拟成交净值。"""

    def __init__(self, scheme: str) -> None:
        if scheme not in ("M1", "C0", "C1"):
            raise ValueError(scheme)
        self.scheme = scheme
        self.holding = False
        self.sold_once = False
        self.cooldown_left = 0
        self.missing_run = 0

    def on_sell_fill(self) -> None:
        """卖出成交后进入冷却：成交日计为第 1 日。"""
        self.holding = False
        self.sold_once = True
        self.cooldown_left = COOLDOWN_DAYS

    def on_buy_fill(self) -> None:
        """买入成交后转为持仓。"""
        self.holding = True

    def step_close(self, row: Optional[pd.Series]) -> Dict[str, object]:
        """收盘评估信号。冷却计数在评估之后递减，保证第 5 日仍不可买。"""
        generated = None
        reasons: List[str] = []
        ready = False
        if self.holding:
            ready = sell_ready(row, self.scheme)
        else:
            ready = buy_ready(row, self.sold_once) if self.scheme != "C1" else _finite(
                row, ["ma20", "ma60", "ma20_prev", "ma60_prev"]
            )
        if not ready:
            self.missing_run += 1
            action = "missing_keep" if self.holding else "missing_flat"
        else:
            self.missing_run = 0
            if self.holding:
                reasons = sell_reasons(self.scheme, row)  # type: ignore[arg-type]
                if reasons:
                    generated = "sell"
                    action = "+".join(reasons)
                else:
                    action = "hold"
            elif self.cooldown_left > 0:
                action = "cooldown"
            elif self.scheme == "C1":
                golden = float(row["ma20"]) > float(row["ma60"]) and float(row["ma20_prev"]) <= float(row["ma60_prev"])
                if golden:
                    generated = "buy"
                    action = "enter"
                else:
                    action = "flat"
            elif (not self.sold_once and first_entry(row)) or (self.sold_once and reentry(row)):  # type: ignore[arg-type]
                generated = "buy"
                action = "reenter" if self.sold_once else "enter"
            else:
                action = "flat"
        if self.cooldown_left > 0:
            self.cooldown_left -= 1
        return {
            "ready": bool(ready),
            "generated": generated,
            "reasons": reasons,
            "action": action,
            "cooldown_left_after": int(self.cooldown_left),
            "holding": bool(self.holding),
            "sold_once": bool(self.sold_once),
            "missing_run": int(self.missing_run),
        }


def walk_signals(scheme: str, feat: pd.DataFrame, days: Sequence[pd.Timestamp]) -> List[dict]:
    """按“信号次日必成交”走状态机，只审计信号与冷却，不计算净值。"""
    state = SignalState(scheme)
    pending: Optional[str] = None
    logs: List[dict] = []
    for i, ts in enumerate(days):
        fill = None
        if pending == "sell" and state.holding:
            state.on_sell_fill()
            fill = "sell"
            pending = None
        elif pending == "buy" and (not state.holding):
            state.on_buy_fill()
            fill = "buy"
            pending = None
        row = feat.loc[ts] if ts in feat.index else None
        decision = state.step_close(row)
        if decision["generated"] in ("buy", "sell") and i + 1 < len(days) and pending is None:
            pending = str(decision["generated"])
        logs.append(
            {
                "signal_date": str(ts.date()),
                "fill_before_close": fill,
                **decision,
            }
        )
    return logs
