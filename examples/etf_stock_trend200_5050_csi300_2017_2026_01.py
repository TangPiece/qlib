#!/usr/bin/env python3
"""ETF_STOCK_TREND200_5050_CSI300_2017_2026_01：沪深300 200 日趋势 + 50/50 股票/ETF。

规则写死，禁止搜参：
- index_mom_200d = sh000300_close(T) / sh000300_close(T-200) - 1
- mom>0 → 风险开启：每只股票目标权重 5%（Top10，最多 10 只）+ 510300.SH 50%
- 否则防御：511010.SH = 100%
- 指数或因子都不得使用 2017-01-03 之前的数据；不足 200 个交易日 → 防御且 regime_window_missing
- 股票成交价 raw=$open/$factor；两只 ETF 只用前复权 parquet 的 open/close，不再除 Qlib $factor
Paper=NO；Live=NO；不改 EP Forward。
"""

from __future__ import annotations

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
_FACTOR_LAB = _ALPHALENS_EXAMPLES / "factor_lab"
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES), str(_FACTOR_LAB)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
from portfolio_share_ledger import lots_from_target, order_cost  # noqa: E402

PACKAGE = "ETF_STOCK_TREND200_5050_CSI300_2017_2026_01"
GATE_NAME = "ETF_STOCK_TREND200_5050_CSI300_2017_2026"
CANDIDATE = "ETF_STOCK_TREND200_5050_TOP10_PLUS_510300"
# 股票因子写死。高分做多；不满 21 个有效样本则为空。
EXPRESSION = "-1*Mean(Abs($close/$vwap-1),21)"
RESEARCH_START, RESEARCH_END = "2017-01-03", "2026-12-11"
IS_START, IS_END = "2017-01-03", "2021-12-31"
OOS_START, OOS_END = "2022-01-04", "2026-12-11"
# 硬约束：行情、指数、ETF 都从这一天起读，不读 2016 及以前。
LOAD_START = RESEARCH_START
LOAD_START_YYYYMMDD = "20170103"
CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
STEP = 21
LOT = 100
FACTOR_WINDOW = 21
REGIME_MOM_WINDOW = 200
# 总组合口径。10 只 × 5% + 50% ETF = 100%；不够 10 只时剩余留现金，不重分配。
STOCK_WEIGHT = 0.05
ETF_RISK_WEIGHT = 0.50
ETF_DEF_WEIGHT = 1.0
ETF_CSI = "510300.SH"
ETF_BOND = "511010.SH"
ETF_CODES = (ETF_CSI, ETF_BOND)
BULL_YEARS = (2017, 2019, 2020, 2024, 2025)
BEAR_GATE_YEARS = (2018, 2022)
STATES = ("RISK_ON", "DEFENSIVE")
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
# 只读这两份前复权日线。禁止改走 Qlib ETF features。
ETF_PARQUET_PATHS = (
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"),
)
# 只读成交和估值需要的列。不读 adj_factor，避免再除一次。
ETF_COLUMNS = ("ts_code", "trade_date", "open", "close", "vol")
COMMISSION_RATE = 0.0005
MIN_COMMISSION = 5.0


def _jsonable(value):
    """把 numpy / NaN 收成可写入 JSON 的值。NaN 记为空，避免非法 JSON。"""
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


def _write(name: str, payload: dict) -> None:
    """落一份 JSON。只写本包输出目录。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _price_at(wide: pd.DataFrame, ts: pd.Timestamp, code: str) -> float:
    """取宽表里一只股票当天的数。没有则返回 NaN。"""
    col = code.lower()
    if ts not in wide.index or col not in wide.columns:
        return float("nan")
    value = wide.at[ts, col]
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def _series_at(series: pd.Series, ts: pd.Timestamp) -> float:
    """取 ETF 序列当天的数。没有则返回 NaN。"""
    if ts not in series.index:
        return float("nan")
    try:
        return float(series.at[ts])
    except (TypeError, ValueError):
        return float("nan")


def _pos_index(index: pd.DatetimeIndex, ts: pd.Timestamp) -> int:
    """把标签定位成整数行号。重复索引取第一行。"""
    loc = index.get_loc(ts)
    if isinstance(loc, slice):
        return int(loc.start)
    if isinstance(loc, np.ndarray):
        return int(loc[0])
    return int(loc)


def _members_lower(members: Dict[np.datetime64, set], ts: pd.Timestamp) -> List[str]:
    """当天 CSI300 成分转成小写，和行情列对齐。"""
    day = np.datetime64(str(ts.date()))
    return sorted(code.lower() for code in members.get(day, ()))


def _clip_early(frame: pd.DataFrame, early_counter: Dict[str, int], label: str) -> pd.DataFrame:
    """丢掉加载起点之前的行。只计数，不把那些日期写进报告。"""
    frame = frame.copy()
    frame.index = pd.to_datetime(frame.index).normalize()
    early = frame.index < pd.Timestamp(LOAD_START)
    early_counter[label] = int(early.sum())
    if early.any():
        frame = frame.loc[~early]
    return frame.sort_index()


def _load_stocks(symbols: Sequence[str], early_counter: Dict[str, int]):
    """拉取 CSI300 股票行情并构造 F。起点就是研究窗首日，不跨到更早。

    因子：Abs(close/vwap-1) 的 21 日均值再取负。close 或 vwap 无效、vwap<=0 的日子置空。
    成交价：raw_open=$open/$factor，raw_close=$close/$factor。factor 无效则成交价为空。
    """
    base.qb.init_qlib(str(base.QLIB_DATA))
    from qlib.data import D

    raw = D.features(
        list(symbols),
        ["$open", "$close", "$factor", "$vwap"],
        start_time=LOAD_START,
        end_time=RESEARCH_END,
        freq="day",
    )
    if raw is None or raw.empty:
        raise RuntimeError("D.features 未返回股票行情")
    frames = []
    for i in range(4):
        series = base.qb._to_date_asset_series(raw.iloc[:, i])
        series.index = pd.MultiIndex.from_arrays(
            [
                series.index.get_level_values("date"),
                series.index.get_level_values("asset").str.lower(),
            ],
            names=["date", "asset"],
        )
        frames.append(base.qb._to_wide(series))
    open_w, close_w, factor_w, vwap_w = frames
    open_w = _clip_early(open_w, early_counter, "stock_open_early_rows")
    close_w = _clip_early(close_w, early_counter, "stock_close_early_rows")
    factor_w = _clip_early(factor_w, early_counter, "stock_factor_early_rows")
    vwap_w = _clip_early(vwap_w, early_counter, "stock_vwap_early_rows")

    close_arr = close_w.to_numpy(dtype=float)
    vwap_arr = vwap_w.to_numpy(dtype=float)
    # 无效偏离不参与均值。窗口不满 21 日则分数为空，与 Mean(...,21) 一致。
    dev_bad = (~np.isfinite(close_arr)) | (~np.isfinite(vwap_arr)) | (vwap_arr <= 0)
    dev = np.abs(close_arr / vwap_arr - 1.0)
    dev = np.where(dev_bad, np.nan, dev)
    factor = -1.0 * pd.DataFrame(dev, index=close_w.index, columns=close_w.columns).rolling(
        FACTOR_WINDOW, min_periods=FACTOR_WINDOW
    ).mean()

    good = np.isfinite(factor_w.to_numpy(dtype=float)) & (factor_w.to_numpy(dtype=float) > 0)
    good_df = pd.DataFrame(good, index=factor_w.index, columns=factor_w.columns)
    raw_open = (open_w / factor_w).where(
        good_df.reindex(index=open_w.index, columns=open_w.columns).fillna(False)
    )
    raw_close = (close_w / factor_w).where(
        good_df.reindex(index=close_w.index, columns=close_w.columns).fillna(False)
    )

    # 指数同样只从研究窗首日加载。200 日动量用研究窗内的 T 与 T-200，不用更早的收盘。
    bench = D.features(
        ["sh000300"], ["$close"], start_time=LOAD_START, end_time=RESEARCH_END, freq="day"
    )
    bench_s = base.qb._to_date_asset_series(bench.iloc[:, 0])
    bench_w = base.qb._to_wide(bench_s)
    bench_col = bench_w.iloc[:, 0]
    bench_frame = bench_col.to_frame("close")
    bench_frame = _clip_early(bench_frame, early_counter, "index_early_rows")
    bench_col = bench_frame.iloc[:, 0]
    bench_col.index = pd.to_datetime(bench_col.index).normalize()
    return factor, raw_open, raw_close, bench_col


def _load_etf(early_counter: Dict[str, int]) -> Tuple[pd.DataFrame, Dict[str, Dict[str, pd.Series]]]:
    """只读两只 ETF 的前复权 open/close/vol。过滤掉研究窗起点之前的行，且不打印那些日期。

    返回原始表（仅研究窗内）和按代码分开的序列。价格直接使用 parquet 列，不除任何 factor。
    """
    frames = []
    row_counts = {}
    for path in ETF_PARQUET_PATHS:
        table = pq.read_table(
            path,
            columns=list(ETF_COLUMNS),
            filters=[
                ("ts_code", "in", list(ETF_CODES)),
                ("trade_date", ">=", LOAD_START_YYYYMMDD),
                ("trade_date", "<=", "20261211"),
            ],
        )
        part = table.to_pandas()
        row_counts[path.name] = int(len(part))
        frames.append(part)
    df = pd.concat(frames, ignore_index=True)
    # 过滤器若失效，立刻停。不把更早的日期写进异常信息。
    if (df["trade_date"].astype(str) < LOAD_START_YYYYMMDD).any():
        early_counter["etf_early_rows"] = int((df["trade_date"].astype(str) < LOAD_START_YYYYMMDD).sum())
        raise RuntimeError("ETF 过滤失败，出现研究窗起点之前的行")
    early_counter["etf_early_rows"] = 0
    df["date"] = pd.to_datetime(df["trade_date"].astype(str), format="%Y%m%d")
    duplicate_rows = int(df.duplicated(["ts_code", "date"]).sum())
    if duplicate_rows:
        df = df.drop_duplicates(["ts_code", "date"], keep="last")
    panels: Dict[str, Dict[str, pd.Series]] = {}
    for code in ETF_CODES:
        sub = df.loc[df["ts_code"] == code].set_index("date").sort_index()
        panels[code] = {
            "open": pd.to_numeric(sub["open"], errors="coerce"),
            "close": pd.to_numeric(sub["close"], errors="coerce"),
            "vol": pd.to_numeric(sub["vol"], errors="coerce"),
        }
    df.attrs["row_counts_by_file"] = row_counts
    df.attrs["duplicate_rows"] = duplicate_rows
    return df, panels


def _field_coverage(series: pd.Series, days: Sequence[pd.Timestamp]) -> float:
    """研究窗交易日里该字段有限值的比例。缺日留在分母里。"""
    aligned = series.reindex(list(days))
    values = pd.to_numeric(aligned, errors="coerce").to_numpy(dtype=float)
    if len(values) == 0:
        return float("nan")
    return float(np.isfinite(values).mean())


def _calendar_align(series: pd.Series, days: Sequence[pd.Timestamp]) -> Tuple[int, int]:
    """相对研究窗 Qlib 交易日的缺日和多出来的日期。不改日历。"""
    have = set(pd.to_datetime(series.index).normalize())
    need = set(pd.to_datetime(list(days)).normalize())
    return len(need - have), len(have - need)


def _top_from_factor(
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
    ts: pd.Timestamp,
) -> List[Tuple[str, float]]:
    """信号日收盘后的 Top10。分数高的在前，并列时代码升序。"""
    rows: List[Tuple[str, float]] = []
    for code in _members_lower(members, ts):
        value = _price_at(factor, ts, code)
        if np.isfinite(value):
            rows.append((code, float(value)))
    rows.sort(key=lambda item: (-item[1], item[0]))
    return rows[:TOPK]


def _signal_indices(calendar: Sequence[pd.Timestamp]) -> List[int]:
    """研究窗下标 0,21,42,... 里，还能找到 T+1 的信号日。"""
    out: List[int] = []
    for idx in range(0, len(calendar), STEP):
        if idx + 1 >= len(calendar):
            continue
        out.append(idx)
    return out


def _mom_200(bench: pd.Series, calendar: Sequence[pd.Timestamp], loc: int) -> Tuple[Optional[float], bool, Optional[str]]:
    """用研究窗内第 loc 日和 loc-200 日的指数收盘算动量。

    loc<200，或两端价格不是正的有限数 → mom 为空且 missing。
    返回 (mom, missing, base_date)。base_date 只在窗口够长时给出，且必然落在研究窗内。
    """
    if loc < REGIME_MOM_WINDOW:
        return None, True, None
    day_t = calendar[loc]
    day_0 = calendar[loc - REGIME_MOM_WINDOW]
    px_t = float(bench[day_t]) if day_t in bench.index else float("nan")
    px_0 = float(bench[day_0]) if day_0 in bench.index else float("nan")
    if not (np.isfinite(px_t) and px_t > 0 and np.isfinite(px_0) and px_0 > 0):
        return None, True, str(day_0.date())
    mom = float(px_t / px_0 - 1.0)
    if not np.isfinite(mom):
        return None, True, str(day_0.date())
    return mom, False, str(day_0.date())


def _targets(state: str, top: Sequence[Tuple[str, float]]) -> Tuple[Dict[str, float], Dict[str, float]]:
    """把状态写成目标权重。股票每只 5%，风险开启时 510300 为 50%，防御时 511010 为 100%。"""
    weights: Dict[str, float] = {}
    scores: Dict[str, float] = {}
    if state == "RISK_ON":
        for code, score in list(top)[:TOPK]:
            weights[code] = STOCK_WEIGHT
            scores[code] = float(score)
        weights[ETF_CSI] = ETF_RISK_WEIGHT
    else:
        weights[ETF_BOND] = ETF_DEF_WEIGHT
    return weights, scores


def _decide(
    bench: pd.Series,
    calendar: Sequence[pd.Timestamp],
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
) -> List[Dict[str, object]]:
    """每个信号日收盘后决定下一期。mom>0 才风险开启，其余包括窗口不足都是防御。"""
    decisions: List[Dict[str, object]] = []
    for idx in _signal_indices(calendar):
        signal = calendar[idx]
        exec_day = calendar[idx + 1]
        mom, missing, base_date = _mom_200(bench, calendar, idx)
        if missing or mom is None or not (mom > 0):
            state = "DEFENSIVE"
            reason = "regime_window_missing" if missing or mom is None else "defensive_mom_not_positive"
            top: List[Tuple[str, float]] = []
        else:
            state = "RISK_ON"
            reason = "risk_on_mom_gt_0"
            top = _top_from_factor(factor, members, signal)
        weights, scores = _targets(state, top)
        decisions.append(
            {
                "signal_date": str(signal.date()),
                "exec_date": str(exec_day.date()),
                "signal_loc": int(idx),
                "lookback_base_date": base_date,
                "index_mom_200d": mom,
                "regime_window_missing": bool(missing or mom is None),
                "selected_strategy": state,
                "reason": reason,
                "top10": [{"code": code, "score": score, "weight": STOCK_WEIGHT} for code, score in top],
                "weights": weights,
                "scores": scores,
                "weight_sum": float(sum(weights.values())),
            }
        )
    return decisions


def _etf_order_sell(notional: float) -> Tuple[float, float, float]:
    """ETF 卖出费用：佣金 5bp 且最低 5 元，印花税固定为 0。"""
    if notional <= 0:
        return 0.0, 0.0, 0.0
    fee = max(COMMISSION_RATE * notional, MIN_COMMISSION)
    return fee, 0.0, fee


def _affordable_lots(cash: float, price: float, desired: int, ts: pd.Timestamp) -> int:
    """买入股数向下取整手，现金要同时盖住价款和买入佣金。买侧无印花税。"""
    lots = int(desired)
    while lots >= LOT:
        notional = lots * price
        _comm, _stamp, total, _hit = order_cost(ts, "buy", notional)
        if notional + total <= cash + 1e-8:
            return lots
        lots -= LOT
    return 0


def _run_book(
    capital: float,
    calendar: Sequence[pd.Timestamp],
    plans: Dict[pd.Timestamp, Dict[str, object]],
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
    etf: Dict[str, Dict[str, pd.Series]],
    exec_dates: set,
) -> Dict[str, object]:
    """跑一档资金。只在 T+1 开盘调到目标股数：先卖超额，再买不足；不可成交则跳过并继续持有。"""
    cash = float(capital)
    shares: Dict[str, int] = {}
    last_close: Dict[str, float] = {}
    lot_violations = 0
    fee_missing = 0
    neg_cash_days = 0
    lot_floor_count = 0
    untradable_count = 0
    target_untradable = 0
    target_total = 0
    non_t1 = 0
    commission_total = 0.0
    stamp_total = 0.0
    etf_stamp_total = 0.0
    one_way_sum = 0.0
    cash_ratios: List[float] = []
    nav_points: List[Tuple[pd.Timestamp, float]] = []

    def is_etf(code: str) -> bool:
        return code in ETF_CODES

    def px_open(ts: pd.Timestamp, code: str) -> float:
        if is_etf(code):
            return _series_at(etf[code]["open"], ts)
        return _price_at(raw_open, ts, code)

    def px_close(ts: pd.Timestamp, code: str) -> float:
        if is_etf(code):
            return _series_at(etf[code]["close"], ts)
        return _price_at(raw_close, ts, code)

    def tradable(ts: pd.Timestamp, code: str) -> Tuple[bool, float]:
        """股票看原始开盘价为正。ETF 还要求当日收盘和成交量都为正，和 E3 同一口径。"""
        op = px_open(ts, code)
        if is_etf(code):
            cl = px_close(ts, code)
            vol = _series_at(etf[code]["vol"], ts)
            ok = bool(
                np.isfinite(op) and op > 0 and np.isfinite(cl) and cl > 0 and np.isfinite(vol) and vol > 0
            )
            return ok, op
        return bool(np.isfinite(op) and op > 0), op

    def mark(ts: pd.Timestamp, use_open: bool, fallback: Optional[pd.Timestamp]) -> float:
        """盯市。开盘价没有时回退到信号日收盘，再回退到最近收盘，避免把已成交持仓估成 0。"""
        invested = 0.0
        for code, sh in shares.items():
            if sh <= 0:
                continue
            if use_open:
                px = px_open(ts, code)
                if not (np.isfinite(px) and px > 0) and fallback is not None:
                    px = px_close(fallback, code)
                if not (np.isfinite(px) and px > 0) and code in last_close:
                    px = last_close[code]
            else:
                px = px_close(ts, code)
                if np.isfinite(px) and px > 0:
                    last_close[code] = px
                elif code in last_close:
                    px = last_close[code]
                else:
                    px = px_open(ts, code)
                    if np.isfinite(px) and px > 0:
                        last_close[code] = px
            if np.isfinite(px) and px > 0:
                invested += sh * px
        return cash + invested

    for i, ts in enumerate(calendar):
        plan = plans.get(ts)
        if plan is not None:
            # 研究窗第 0 天只产生信号，不能在当天开盘成交。
            if i == 0 or ts not in exec_dates:
                non_t1 += 1
                equity_close = mark(ts, False, None)
                if cash < -0.01:
                    neg_cash_days += 1
                nav_points.append((ts, equity_close))
                continue
            signal_day = calendar[i - 1]
            weights: Dict[str, float] = dict(plan["weights"])
            scores: Dict[str, float] = dict(plan["scores"])
            equity = mark(ts, True, signal_day)
            target_shares: Dict[str, int] = {}
            for code, weight in weights.items():
                target_total += 1
                ok, op = tradable(ts, code)
                if not ok:
                    target_untradable += 1
                    untradable_count += 1
                    # 不可成交：不买卖，继续持有已有股数。
                    target_shares[code] = int(shares.get(code, 0))
                    continue
                desired, reason = lots_from_target(float(equity) * float(weight), op, lot_size=LOT)
                if desired <= 0 or reason == "lot_floor":
                    lot_floor_count += 1
                    target_shares[code] = 0
                else:
                    target_shares[code] = int(desired)
            for code, sh in list(shares.items()):
                if sh > 0 and code not in target_shares:
                    ok, _op = tradable(ts, code)
                    if not ok:
                        untradable_count += 1
                        target_shares[code] = int(sh)
                    else:
                        target_shares[code] = 0

            buy_notional = 0.0
            sell_notional = 0.0
            # 先卖：退出和减仓。代码序只为了结果稳定，卖完才买。
            for code in sorted(target_shares):
                cur = int(shares.get(code, 0))
                tgt = int(target_shares[code])
                if cur <= tgt:
                    continue
                sell_sh = ((cur - tgt) // LOT) * LOT
                if sell_sh <= 0:
                    continue
                ok, op = tradable(ts, code)
                if not ok:
                    untradable_count += 1
                    continue
                if sell_sh % LOT != 0:
                    lot_violations += 1
                notional = sell_sh * op
                if code in ETF_CODES:
                    comm, stamp, total = _etf_order_sell(notional)
                    etf_stamp_total += stamp
                else:
                    comm, stamp, total, _hit = order_cost(ts, "sell", notional)
                if total <= 0 and notional > 0:
                    fee_missing += 1
                cash += notional - total
                commission_total += comm
                stamp_total += stamp
                sell_notional += notional
                shares[code] = cur - sell_sh
                if shares[code] <= 0:
                    shares.pop(code, None)

            def buy_key(code: str) -> Tuple[float, float, str]:
                # 权重大的先买。同权重按因子从高到低，再按代码升序。
                score = scores.get(code, 0.0)
                if not np.isfinite(score):
                    score = -1e300
                return (-float(weights.get(code, 0.0)), -float(score), code)

            for code in sorted(target_shares, key=buy_key):
                cur = int(shares.get(code, 0))
                tgt = int(target_shares[code])
                if tgt <= cur:
                    continue
                need = ((tgt - cur) // LOT) * LOT
                if need <= 0:
                    continue
                ok, op = tradable(ts, code)
                if not ok:
                    untradable_count += 1
                    continue
                buy = _affordable_lots(cash, op, need, ts)
                if buy <= 0:
                    continue
                if buy % LOT != 0:
                    lot_violations += 1
                notional = buy * op
                comm, stamp, total, _hit = order_cost(ts, "buy", notional)
                if code in ETF_CODES and stamp != 0:
                    etf_stamp_total += stamp
                if total <= 0 and notional > 0:
                    fee_missing += 1
                cash -= notional + total
                commission_total += comm
                stamp_total += stamp
                buy_notional += notional
                shares[code] = cur + buy
            if equity > 0:
                one_way_sum += (buy_notional + sell_notional) / (2.0 * equity)
        equity_close = mark(ts, False, None)
        if cash < -0.01:
            neg_cash_days += 1
        for sh in shares.values():
            if int(sh) % LOT != 0:
                lot_violations += 1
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
    return {
        "initial_cash": capital,
        "final_asset": end_nav,
        "annual_return": ann,
        "sharpe": sharpe,
        "account_max_drawdown": mdd,
        "annual_turnover": one_way_sum * (252.0 / STEP),
        "total_commission": commission_total,
        "total_stamp_tax": stamp_total,
        "etf_stamp_tax": etf_stamp_total,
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
        "non_t1_open_trades": int(non_t1),
        "target_untradable_count": int(target_untradable),
        "target_total_count": int(target_total),
    }


def _slice_book_metrics(
    nav: pd.Series,
    rets: pd.Series,
    bench: pd.Series,
    start: str,
    end: str,
    capital_hint: Optional[float] = None,
) -> Dict[str, object]:
    """按闭区间切片。年化超额 = 组合复利年化 - 沪深300同期复利年化。"""
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    rets = rets.copy()
    rets.index = pd.to_datetime(rets.index).normalize()
    mask = (rets.index >= start_ts) & (rets.index <= end_ts)
    sub_rets = rets[mask]
    n_ret = int(sub_rets.shape[0])
    if n_ret <= 0:
        return {
            "annual_return": None,
            "sharpe": None,
            "annual_net_excess": None,
            "index_annual_return": None,
            "n_daily_returns": 0,
            "account_max_drawdown": None,
        }
    first_ret = sub_rets.index[0]
    last_ret = sub_rets.index[-1]
    loc = _pos_index(nav.index, first_ret)
    start_nav = float(nav.iloc[loc - 1]) if loc > 0 else float(nav.loc[first_ret])
    end_nav = float(nav.loc[last_ret])
    if capital_hint is not None and loc <= 0:
        start_nav = float(capital_hint)
    growth = end_nav / start_nav if start_nav > 0 else float("nan")
    ann = growth ** (252.0 / n_ret) - 1.0 if n_ret > 0 and growth > 0 else float("nan")
    std = float(sub_rets.std(ddof=1)) if n_ret > 1 else float("nan")
    sharpe = (
        float(sub_rets.mean() / std * np.sqrt(252.0))
        if std and np.isfinite(std) and std > 0
        else float("nan")
    )
    path_idx: List[pd.Timestamp] = []
    if loc > 0:
        path_idx.append(nav.index[loc - 1])
    path_idx.extend(list(sub_rets.index))
    path = nav.reindex(path_idx).dropna()
    mdd = float((path / path.cummax() - 1.0).min()) if len(path) else float("nan")

    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    b0_ts = nav.index[loc - 1] if loc > 0 else first_ret
    b0 = float(bench.loc[b0_ts]) if b0_ts in bench.index else float("nan")
    b1 = float(bench.loc[last_ret]) if last_ret in bench.index else float("nan")
    idx_ann = (
        (b1 / b0) ** (252.0 / n_ret) - 1.0
        if n_ret and b0 > 0 and np.isfinite(b0) and np.isfinite(b1)
        else float("nan")
    )
    excess = ann - idx_ann if np.isfinite(ann) and np.isfinite(idx_ann) else float("nan")
    return {
        "annual_return": ann if np.isfinite(ann) else None,
        "sharpe": sharpe if np.isfinite(sharpe) else None,
        "annual_net_excess": excess if np.isfinite(excess) else None,
        "index_annual_return": idx_ann if np.isfinite(idx_ann) else None,
        "n_daily_returns": n_ret,
        "account_max_drawdown": mdd if np.isfinite(mdd) else None,
        "index_price_start": b0 if np.isfinite(b0) else None,
        "index_price_end": b1 if np.isfinite(b1) else None,
    }


def _yearly_excess(nav: pd.Series, bench: pd.Series, years: Sequence[int]) -> Dict[str, object]:
    """自然年年化净超额。2026 只到研究窗最后一天。年份从 2017 起。"""
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    rets = nav.pct_change().iloc[1:]
    out_years: Dict[str, float] = {}
    out_n: Dict[str, int] = {}
    for year in years:
        if year < 2017:
            continue
        yr_rets = rets[rets.index.year == year]
        n = int(len(yr_rets))
        out_n[str(year)] = n
        if n <= 0:
            out_years[str(year)] = float("nan")
            continue
        first_ret = yr_rets.index[0]
        last_ret = yr_rets.index[-1]
        loc = _pos_index(nav.index, first_ret)
        start_nav = float(nav.iloc[loc - 1]) if loc > 0 else float(nav.loc[first_ret])
        end_nav = float(nav.loc[last_ret])
        port_ann = (
            (end_nav / start_nav) ** (252.0 / n) - 1.0
            if start_nav > 0 and np.isfinite(start_nav) and np.isfinite(end_nav) and end_nav > 0
            else float("nan")
        )
        b0_ts = nav.index[loc - 1] if loc > 0 else first_ret
        b0 = float(bench.loc[b0_ts]) if b0_ts in bench.index else float("nan")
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


def _period_perf(decisions: Sequence[Dict[str, object]], rets: pd.Series, calendar: Sequence[pd.Timestamp]) -> Dict[str, object]:
    """按持有期把日收益归到风险开启或防御。执行日当天的收益算进新状态。"""
    date_map = {str(ts.date()): ts for ts in calendar}
    day_index = {ts: i for i, ts in enumerate(calendar)}
    buckets: Dict[str, List[float]] = {s: [] for s in STATES}
    for i, dec in enumerate(decisions):
        exec_day = date_map[str(dec["exec_date"])]
        if i + 1 < len(decisions):
            next_exec = date_map[str(decisions[i + 1]["exec_date"])]
            end_loc = day_index[next_exec] - 1
        else:
            end_loc = len(calendar) - 1
        start_loc = day_index[exec_day]
        state = str(dec["selected_strategy"])
        for loc in range(start_loc, end_loc + 1):
            day = calendar[loc]
            if day in rets.index and np.isfinite(rets[day]):
                buckets[state].append(float(rets[day]))
    out: Dict[str, object] = {}
    for state in STATES:
        values = buckets[state]
        growth = float(np.prod(1.0 + np.asarray(values))) if values else float("nan")
        out[f"{state}_holding_return"] = growth - 1.0 if values else None
        out[f"{state}_holding_days"] = int(len(values))
    return out


def _log_ok(decisions: Sequence[Dict[str, object]], calendar: Sequence[pd.Timestamp]) -> bool:
    """决策日志要能逐条对上 200 日规则：窗口不足必为防御，mom>0 才是风险开启。"""
    if not decisions:
        return False
    required = (
        "signal_date",
        "exec_date",
        "index_mom_200d",
        "regime_window_missing",
        "selected_strategy",
        "reason",
        "signal_loc",
    )
    cal_index = {ts: i for i, ts in enumerate(calendar)}
    for dec in decisions:
        for key in required:
            if key not in dec:
                return False
        state = dec["selected_strategy"]
        if state not in STATES:
            return False
        missing = dec["regime_window_missing"]
        if not isinstance(missing, (bool, np.bool_)):
            return False
        loc = int(dec["signal_loc"])
        signal = pd.Timestamp(str(dec["signal_date"]))
        exec_day = pd.Timestamp(str(dec["exec_date"]))
        if cal_index.get(signal) != loc or cal_index.get(exec_day) != loc + 1:
            return False
        mom = dec["index_mom_200d"]
        reason = str(dec["reason"])
        if missing:
            if state != "DEFENSIVE" or reason != "regime_window_missing" or mom is not None:
                return False
            if loc >= REGIME_MOM_WINDOW and dec.get("lookback_base_date") is None:
                return False
        else:
            if mom is None or not np.isfinite(float(mom)):
                return False
            if loc < REGIME_MOM_WINDOW:
                return False
            base = dec.get("lookback_base_date")
            if base is None or str(base) < LOAD_START:
                return False
            if float(mom) > 0:
                if state != "RISK_ON" or reason != "risk_on_mom_gt_0":
                    return False
            else:
                if state != "DEFENSIVE" or reason != "defensive_mom_not_positive":
                    return False
        weight_sum = float(dec["weight_sum"])
        if state == "DEFENSIVE" and abs(weight_sum - 1.0) > 1e-12:
            return False
        if state == "RISK_ON":
            weights = dec["weights"]
            if abs(float(weights.get(ETF_CSI, 0.0)) - ETF_RISK_WEIGHT) > 1e-12:
                return False
            stock_weights = [float(v) for k, v in weights.items() if k not in ETF_CODES]
            if len(stock_weights) > TOPK or any(abs(v - STOCK_WEIGHT) > 1e-12 for v in stock_weights):
                return False
    return True


def _public_book(stats: dict) -> dict:
    """去掉不能直接写入 JSON 的序列。"""
    skip = {
        "returns",
        "nav",
        "lot_violations",
        "fee_missing_count",
        "negative_cash_days",
        "non_t1_open_trades",
        "target_untradable_count",
        "target_total_count",
    }
    return {k: v for k, v in stats.items() if k not in skip}


def _t1_ratio(panel: Dict[str, pd.Series], exec_days: Sequence[pd.Timestamp]) -> Dict[str, object]:
    """T+1 可成交：开盘、收盘、成交量都为正。分母是策略的执行日，不改日历。"""
    flags = []
    for ts in exec_days:
        op = _series_at(panel["open"], ts)
        cl = _series_at(panel["close"], ts)
        vol = _series_at(panel["vol"], ts)
        flags.append(bool(np.isfinite(op) and op > 0 and np.isfinite(cl) and cl > 0 and np.isfinite(vol) and vol > 0))
    arr = np.asarray(flags, dtype=bool)
    return {
        "signal_days": int(arr.size),
        "tradable_days": int(arr.sum()) if arr.size else 0,
        "t1_tradable_ratio": float(arr.mean()) if arr.size else float("nan"),
    }


def main() -> None:
    """跑 200 日趋势切换，落两档账本和 E1–E4 / S1–S23。不改 Forward，不读 2016 及以前。"""
    before = base.snapshot_forward()
    early_counter: Dict[str, int] = {}
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    research_days = [
        pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, RESEARCH_START, RESEARCH_END)
    ]
    is_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, IS_START, IS_END)]
    oos_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    if not research_days or str(research_days[0].date()) != RESEARCH_START:
        raise RuntimeError("研究窗首个交易日不是规格里的起点")
    if len(research_days) < 2 or str(research_days[1].date()) != "2017-01-04":
        raise RuntimeError("首个成交日不是 2017-01-04")

    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in research_days])
    symbols = sorted({code.lower() for day in members.values() for code in day})
    print(f"load stocks {len(symbols)} symbols", flush=True)
    factor, raw_open, raw_close, bench_full = _load_stocks(symbols, early_counter)
    for frame in (factor, raw_open, raw_close):
        frame.index = pd.to_datetime(frame.index).normalize()
    print("load etf", flush=True)
    etf_frame, etf = _load_etf(early_counter)

    bench_research = bench_full.reindex(research_days)
    bench_research.index = pd.to_datetime(bench_research.index).normalize()
    benchmark_missing = int((~np.isfinite(bench_research.to_numpy(dtype=float))).sum())

    decisions = _decide(bench_full, research_days, factor, members)
    plans: Dict[pd.Timestamp, Dict[str, object]] = {}
    for dec in decisions:
        plans[pd.Timestamp(dec["exec_date"])] = dec
    exec_dates = set(plans)
    state_counts = {state: int(sum(1 for d in decisions if d["selected_strategy"] == state)) for state in STATES}
    missing_periods = int(sum(1 for d in decisions if d["regime_window_missing"]))
    switch_dates: List[str] = []
    for i in range(1, len(decisions)):
        if decisions[i]["selected_strategy"] != decisions[i - 1]["selected_strategy"]:
            switch_dates.append(str(decisions[i]["signal_date"]))

    oos_exec_set = set(oos_days)
    n_rebalance_full = int(len(plans))
    n_rebalance_oos = int(sum(1 for ts in plans if ts in oos_exec_set))
    first_exec = str(research_days[1].date())

    data_by_etf = {}
    coverages = []
    t1_ratios = []
    missing_all = []
    extra_all = []
    for code in ETF_CODES:
        panel = etf[code]
        cov = {name: _field_coverage(panel[name], research_days) for name in ("open", "close", "vol")}
        missing, extra = _calendar_align(panel["open"], research_days)
        t1 = _t1_ratio(panel, list(plans))
        data_by_etf[code] = {
            "n_rows": int(panel["open"].shape[0]),
            "missing_calendar_days": int(missing),
            "extra_calendar_days": int(extra),
            "coverage_research": cov,
            "t1_tradable": t1,
            "first_date": str(panel["open"].index.min().date()) if len(panel["open"]) else None,
            "last_date": str(panel["open"].index.max().date()) if len(panel["open"]) else None,
        }
        coverages.extend(cov.values())
        t1_ratios.append(t1["t1_tradable_ratio"])
        missing_all.append(missing)
        extra_all.append(extra)

    # 价格恒等：用到的 open 就是 parquet 列本身，没有再缩放。
    price_identity_ok = True
    for code in ETF_CODES:
        raw_sub = etf_frame.loc[etf_frame["ts_code"] == code, ["date", "open", "close"]]
        raw_sub = raw_sub.drop_duplicates("date").set_index("date").sort_index()
        for col in ("open", "close"):
            left = pd.to_numeric(raw_sub[col], errors="coerce")
            right = etf[code][col].reindex(left.index)
            diff = (left - right).abs()
            if not bool(np.nanmax(diff.to_numpy(dtype=float)) == 0 or np.nanmax(diff.to_numpy(dtype=float)) < 1e-12):
                price_identity_ok = False
    divided_by_qlib_factor = False
    qlib_etf_features_used = False
    fields_ok = all(name in ETF_COLUMNS for name in ("open", "close", "vol"))
    e1 = all(np.isfinite(v) and v >= 0.99 for v in coverages)
    e2 = all(v == 0 for v in missing_all) and all(v == 0 for v in extra_all)
    e3 = all(np.isfinite(v) and v >= 0.99 for v in t1_ratios)
    e4 = bool(fields_ok and price_identity_ok and not divided_by_qlib_factor and not qlib_etf_features_used)

    years_all = list(range(2017, 2027))
    execution = {
        "lot_violations": 0,
        "fee_missing_count": 0,
        "negative_cash_days": 0,
        "non_t1_open_trades": 0,
        "target_untradable_count": 0,
        "target_total_count": 0,
        "etf_stamp_tax": 0.0,
        "by_capital": {},
    }
    research_reports: Dict[str, dict] = {}
    oos_reports: Dict[str, dict] = {}
    is_reports: Dict[str, dict] = {}
    books: Dict[str, dict] = {}
    excess_out: Dict[str, object] = {
        "benchmark": "sh000300",
        "benchmark_missing_days": benchmark_missing,
        "used_2007_2016": False,
        "annualization": "(期末/期初)**(252/日收益个数)-1；超额=组合年化-指数年化",
    }
    yearly_payload: Dict[str, object] = {"used_2007_2016": False, "benchmark": "sh000300"}
    reports_ok = True

    for capital in CAPITALS:
        print(f"run book {int(capital)}", flush=True)
        stats = _run_book(capital, research_days, plans, raw_open, raw_close, etf, exec_dates)
        label = "100k" if int(capital) == 100_000 else "200k"
        books[label] = stats
        full_m = _slice_book_metrics(
            stats["nav"], stats["returns"], bench_research, RESEARCH_START, RESEARCH_END, capital
        )
        oos_m = _slice_book_metrics(stats["nav"], stats["returns"], bench_research, OOS_START, OOS_END)
        is_m = _slice_book_metrics(
            stats["nav"], stats["returns"], bench_research, IS_START, IS_END, capital
        )
        research_reports[label] = {
            **full_m,
            "initial_cash": capital,
            "final_asset": stats["final_asset"],
            "n_rebalance_days": n_rebalance_full,
            "lot_floor_count": stats["lot_floor_count"],
            "untradable_count": stats["untradable_count"],
            "cash_ratio_avg": stats["cash_ratio_avg"],
            "total_commission": stats["total_commission"],
            "total_stamp_tax": stats["total_stamp_tax"],
            "etf_stamp_tax": stats["etf_stamp_tax"],
            "annual_turnover": stats["annual_turnover"],
            "account_max_drawdown_full_path": stats["account_max_drawdown"],
        }
        oos_reports[label] = {
            **oos_m,
            "initial_cash": capital,
            "n_rebalance_days": n_rebalance_oos,
        }
        is_reports[label] = {**is_m, "initial_cash": capital, "note": "IS_report_only"}
        excess_out[f"annual_net_excess_research_{label}"] = full_m["annual_net_excess"]
        excess_out[f"annual_net_excess_oos_{label}"] = oos_m["annual_net_excess"]
        excess_out[f"annual_net_excess_is_{label}"] = is_m["annual_net_excess"]
        excess_out[f"index_annual_return_research_{label}"] = full_m["index_annual_return"]
        excess_out[f"index_annual_return_oos_{label}"] = oos_m["index_annual_return"]
        excess_out[f"sharpe_research_{label}"] = full_m["sharpe"]
        excess_out[f"sharpe_oos_{label}"] = oos_m["sharpe"]
        yearly = _yearly_excess(stats["nav"], bench_research, years_all)
        yearly_payload[f"yearly_net_excess_{label}"] = yearly["yearly_net_excess"]
        yearly_payload[f"yearly_n_days_{label}"] = yearly["yearly_n_days"]
        execution["lot_violations"] += int(stats["lot_violations"])
        execution["fee_missing_count"] += int(stats["fee_missing_count"])
        execution["negative_cash_days"] += int(stats["negative_cash_days"])
        execution["non_t1_open_trades"] += int(stats["non_t1_open_trades"])
        execution["target_untradable_count"] += int(stats["target_untradable_count"])
        execution["target_total_count"] += int(stats["target_total_count"])
        execution["etf_stamp_tax"] += float(stats["etf_stamp_tax"])
        execution["by_capital"][label] = {
            "lot_violations": int(stats["lot_violations"]),
            "fee_missing_count": int(stats["fee_missing_count"]),
            "negative_cash_days": int(stats["negative_cash_days"]),
            "non_t1_open_trades": int(stats["non_t1_open_trades"]),
            "lot_floor_count": int(stats["lot_floor_count"]),
            "untradable_count": int(stats["untradable_count"]),
            "target_untradable_count": int(stats["target_untradable_count"]),
            "target_total_count": int(stats["target_total_count"]),
            "total_commission": stats["total_commission"],
            "total_stamp_tax": stats["total_stamp_tax"],
            "etf_stamp_tax": stats["etf_stamp_tax"],
            "final_asset": stats["final_asset"],
            "cash_ratio_avg": stats["cash_ratio_avg"],
            "annual_turnover": stats["annual_turnover"],
        }
        try:
            _write(f"portfolio_research_{label}.json", _public_book(stats))
        except Exception:
            reports_ok = False

    ratio = (
        1.0 - execution["target_untradable_count"] / execution["target_total_count"]
        if execution["target_total_count"]
        else None
    )
    execution["tradable_target_ratio"] = ratio
    execution["sell_then_buy"] = True
    execution["etf_stamp_always_zero"] = execution["etf_stamp_tax"] == 0
    # ETF 卖出若被收了印花税，记进费用缺失，避免静默通过。
    if execution["etf_stamp_tax"] != 0:
        execution["fee_missing_count"] += 1

    research_payload = {
        "window": f"{RESEARCH_START}~{RESEARCH_END}",
        "benchmark": "sh000300",
        "100k": research_reports.get("100k"),
        "200k": research_reports.get("200k"),
        "is_report_only": {
            "window": f"{IS_START}~{IS_END}",
            "note": "IS 只报告，不进门",
            "100k": is_reports.get("100k"),
            "200k": is_reports.get("200k"),
        },
        "used_2007_2016": False,
    }
    oos_payload = {
        "window": f"{OOS_START}~{OOS_END}",
        "benchmark": "sh000300",
        "100k": oos_reports.get("100k"),
        "200k": oos_reports.get("200k"),
        "used_2007_2016": False,
    }
    # 日志给审计用。权重和分数留在决策里，报告正文不再重复贴整张持仓。
    regime_payload = {
        "rule": (
            "index_mom_200d=sh000300_close(T)/sh000300_close(T-200)-1；"
            "T-200 只在研究窗交易日上回溯；不足 200 日或价格无效 → DEFENSIVE + regime_window_missing；"
            "mom>0 → RISK_ON，否则 DEFENSIVE"
        ),
        "risk_on_periods": state_counts["RISK_ON"],
        "defensive_periods": state_counts["DEFENSIVE"],
        "regime_window_missing_periods": missing_periods,
        "switch_count": len(switch_dates),
        "switch_dates": switch_dates,
        "n_rebalance_days": n_rebalance_full,
        "n_rebalance_oos": n_rebalance_oos,
        "first_exec": first_exec,
        "hold_to": RESEARCH_END,
        "period_perf_100k": _period_perf(decisions, books["100k"]["returns"], research_days) if "100k" in books else {},
        "period_perf_200k": _period_perf(decisions, books["200k"]["returns"], research_days) if "200k" in books else {},
        "decisions": decisions,
        "used_2007_2016": False,
    }
    data_payload = {
        "etf_price_source": "parquet_forward_adjusted_open_close",
        "columns_read": list(ETF_COLUMNS),
        "qlib_etf_features_used": qlib_etf_features_used,
        "divided_by_qlib_factor": divided_by_qlib_factor,
        "divided_by_parquet_adj_factor": False,
        "price_identity_ok": price_identity_ok,
        "fields_open_close_vol_exist": fields_ok,
        "row_counts_by_file": etf_frame.attrs.get("row_counts_by_file"),
        "duplicate_rows_dropped": etf_frame.attrs.get("duplicate_rows"),
        "research_calendar_days": len(research_days),
        "etf": data_by_etf,
        "benchmark_missing_days": benchmark_missing,
        "early_rows_dropped": early_counter,
        "unparsed_membership_lines": int(bad_lines),
        "announcement_alignment": "UNVERIFIED",
        "l2_field_count": 0,
        "fundamentals_used": False,
        "asset_turnover_used": False,
        "load_start": LOAD_START,
        "used_2007_2016": False,
    }
    try:
        _write("etf_stock_report_research.json", research_payload)
        _write("etf_stock_report_oos.json", oos_payload)
        _write("etf_stock_excess.json", excess_out)
        _write("etf_stock_yearly_excess.json", yearly_payload)
        _write("etf_stock_regime_report.json", regime_payload)
        _write("etf_stock_execution_report.json", execution)
        _write("etf_stock_data_report.json", data_payload)
    except Exception:
        reports_ok = False

    y100 = yearly_payload.get("yearly_net_excess_100k") or {}
    y200 = yearly_payload.get("yearly_net_excess_200k") or {}
    e_r_100 = excess_out.get("annual_net_excess_research_100k")
    e_r_200 = excess_out.get("annual_net_excess_research_200k")
    e_o_100 = excess_out.get("annual_net_excess_oos_100k")
    e_o_200 = excess_out.get("annual_net_excess_oos_200k")
    sh_r_100 = research_reports["100k"].get("sharpe")
    sh_r_200 = research_reports["200k"].get("sharpe")
    sh_o_100 = oos_reports["100k"].get("sharpe")
    sh_o_200 = oos_reports["200k"].get("sharpe")

    def _gt10(val) -> bool:
        return val is not None and np.isfinite(val) and val > 0.10

    def _ge_neg5(val) -> bool:
        return val is not None and np.isfinite(val) and val >= -0.05

    def _pos(val) -> bool:
        return val is not None and np.isfinite(val) and val > 0

    def _sharpe_ok(val) -> bool:
        return val is not None and np.isfinite(val) and val >= 0.20

    s5 = _ge_neg5(y100.get("2018")) and _ge_neg5(y200.get("2018"))
    s6 = _ge_neg5(y100.get("2022")) and _ge_neg5(y200.get("2022"))
    s7 = any(_pos(y100.get(str(y))) and _pos(y200.get(str(y))) for y in BEAR_GATE_YEARS)
    bull_both_pos = sum(1 for y in BULL_YEARS if _pos(y100.get(str(y))) and _pos(y200.get(str(y))))
    s8 = bull_both_pos >= 3
    early_rows = int(sum(int(v) for v in early_counter.values()))
    used_2007_2016 = early_rows > 0
    s22 = _log_ok(decisions, research_days)
    s23 = (
        (not used_2007_2016)
        and LOAD_START >= "2017-01-03"
        and data_payload["l2_field_count"] == 0
        and data_payload["fundamentals_used"] is False
        and data_payload["asset_turnover_used"] is False
        and "l2_" not in EXPRESSION.lower()
        and "asset_turnover" not in EXPRESSION.lower()
        and divided_by_qlib_factor is False
        and qlib_etf_features_used is False
    )
    required_reports = (
        "etf_stock_report_research.json",
        "etf_stock_report_oos.json",
        "etf_stock_excess.json",
        "etf_stock_yearly_excess.json",
        "etf_stock_regime_report.json",
        "etf_stock_execution_report.json",
        "etf_stock_data_report.json",
    )
    s21 = bool(
        reports_ok
        and all((OUT / name).exists() for name in required_reports)
        and research_reports.get("100k") is not None
        and research_reports.get("200k") is not None
        and oos_reports.get("100k") is not None
        and oos_reports.get("200k") is not None
        and all(k in excess_out for k in (
            "annual_net_excess_research_100k",
            "annual_net_excess_research_200k",
            "annual_net_excess_oos_100k",
            "annual_net_excess_oos_200k",
        ))
        and all(str(y) in (y100 or {}) for y in years_all)
        and all(str(y) in (y200 or {}) for y in years_all)
    )
    tradable_ok = ratio is not None and (1.0 - float(ratio) <= 0.05)
    checks = {
        "E1": bool(e1),
        "E2": bool(e2),
        "E3": bool(e3),
        "E4": bool(e4),
        "S1": _gt10(e_r_100),
        "S2": _gt10(e_r_200),
        "S3": _gt10(e_o_100),
        "S4": _gt10(e_o_200),
        "S5": bool(s5),
        "S6": bool(s6),
        "S7": bool(s7),
        "S8": bool(s8),
        "S9": _sharpe_ok(sh_r_100),
        "S10": _sharpe_ok(sh_r_200),
        "S11": _sharpe_ok(sh_o_100),
        "S12": _sharpe_ok(sh_o_200),
        "S13": execution["lot_violations"] == 0,
        "S14": execution["fee_missing_count"] == 0,
        "S15": execution["negative_cash_days"] == 0,
        "S16": execution["non_t1_open_trades"] == 0,
        "S17": bool(tradable_ok),
        "S18": benchmark_missing == 0,
        "S19": n_rebalance_full >= 100,
        "S20": n_rebalance_oos >= 40,
        "S21": bool(s21),
        "S22": bool(s22),
        "S23": bool(s23),
    }
    veto = [key for key, ok in checks.items() if not ok]
    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    gate = {
        "gate": GATE_NAME,
        "status": "FAIL" if veto else "PASS",
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "checks": {k: bool(v) for k, v in checks.items()},
        "definitions": {
            "E1": "两只ETF研究窗 open/close/vol 有限覆盖均>=0.99",
            "E2": "相对研究窗Qlib交易日 missing_calendar_days=0 且 extra=0",
            "E3": "两只ETF在T+1执行日 open>0,close>0,vol>0 的比例均>=0.99",
            "E4": "open/close/vol 存在，价格与 parquet 列一致，未再除 Qlib $factor",
            "S1": "全窗 100k 年化净超额>0.10",
            "S2": "全窗 200k 年化净超额>0.10",
            "S3": "OOS 100k 年化净超额>0.10",
            "S4": "OOS 200k 年化净超额>0.10",
            "S5": "2018 年两档年化净超额均>=-0.05",
            "S6": "2022 年两档年化净超额均>=-0.05",
            "S7": "2018 与 2022 至少一年两档均>0",
            "S8": "牛市年至少 3 年两档均>0",
            "S9": "全窗 100k Sharpe>=0.20",
            "S10": "全窗 200k Sharpe>=0.20",
            "S11": "OOS 100k Sharpe>=0.20",
            "S12": "OOS 200k Sharpe>=0.20",
            "S13": "lot_violations==0",
            "S14": "fee_missing_count==0",
            "S15": "negative_cash_days==0",
            "S16": "non_t1_open_trades==0",
            "S17": "目标不可成交比例<=5%",
            "S18": "benchmark_missing_days==0",
            "S19": "全窗 n_rebalance>=100",
            "S20": "OOS n_rebalance>=40",
            "S21": "七份研究 JSON 字段齐全",
            "S22": "decision_log 与 200 日规则一致",
            "S23": "used_2007_2016=false 且未再除 Qlib $factor，无 l2/财务/asset_turnover",
        },
        "used_2007_2016": False if not used_2007_2016 else True,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
    }
    _write("gate_etf_stock_trend200_5050.json", gate)

    bull_summary = {str(y): {"100k": y100.get(str(y)), "200k": y200.get(str(y))} for y in BULL_YEARS}
    bear_summary = {str(y): {"100k": y100.get(str(y)), "200k": y200.get(str(y))} for y in BEAR_GATE_YEARS}
    run_meta = {
        "package": PACKAGE,
        "candidate": CANDIDATE,
        "expression": EXPRESSION,
        "regime_mom_window": REGIME_MOM_WINDOW,
        "stock_weight": STOCK_WEIGHT,
        "etf_risk_on": {ETF_CSI: ETF_RISK_WEIGHT},
        "etf_defensive": {ETF_BOND: ETF_DEF_WEIGHT},
        "research_window": f"{RESEARCH_START}~{RESEARCH_END}",
        "is_window": f"{IS_START}~{IS_END}",
        "oos_window": f"{OOS_START}~{OOS_END}",
        "load_start": LOAD_START,
        "used_2007_2016": bool(used_2007_2016),
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "qlib_etf_features_used": False,
        "divided_by_qlib_factor": False,
        "l2_used": False,
        "fundamentals_used": False,
        "asset_turnover_used": False,
        "no_search": True,
        "no_cross_section_ic_on_etf": True,
        "annualization": "复利年化=(期末/期初)**(252/日收益个数)-1；超额=组合年化-sh000300同年口径",
        "yearly_annualization": "自然年年化=(该年期末净值/该年期初净值)^(252/该年日收益数)-1；2026截至2026-12-11",
        "cost": "股票 COST_V1（佣金5bp最低5元，卖出印花税2023-08-28前0.001否则0.0005，滑点0）；ETF 佣金5bp最低5元，印花税0，滑点0",
        "execution": "研究窗索引0,21,42,... 的 T 收盘出信号，T+1 开盘成交；先卖后买；lot 100；不足一手 lot_floor 且不重分配",
        "first_exec": first_exec,
        "hold_to": RESEARCH_END,
        "is_note": "IS 只报告不进门",
        "benchmark": "sh000300",
    }
    _write("run_meta.json", run_meta)

    report_lines = [
        f"# {PACKAGE}",
        "",
        "## 冻结规格摘要",
        f"- 候选名: {CANDIDATE}",
        f"- 股票因子: `{EXPRESSION}`；高分做多；并列代码升序；最多 10 只，每只权重 5%",
        "- 风险开启: 50% 股票 + 50% 510300.SH；防御: 100% 511010.SH",
        "- Regime: index_mom_200d=sh000300_close(T)/sh000300_close(T-200)-1；>0 风险开启，否则防御",
        "- 指数 200 日只在研究窗交易日上回溯；不足 200 日或价格无效 → 防御 + regime_window_missing",
        f"- 研究窗 {RESEARCH_START}~{RESEARCH_END}；IS {IS_START}~{IS_END}（只报告）；OOS {OOS_START}~{OOS_END}（进门）",
        "- 调仓：研究窗索引 0,21,42,...；T Close / T+1 Open；首成 2017-01-04；持有至 2026-12-11",
        "- 股票 raw_open=$open/$factor；ETF 用前复权 parquet open/close，未再除 Qlib $factor",
        "- 股票费用 COST_V1；ETF 佣金 5bp 最低 5 元，印花税 0，滑点 0；lot 100；lot_floor；先卖后买",
        "- 资金 100k 与 200k。超额基准是 sh000300，不是 510300 本身",
        "- 禁止 l2_ / 财务 / asset_turnover；不在 ETF 上算截面 IC；used_2007_2016=false",
        "- Paper=NO；Live=NO；Forward 未改（见 run_meta）",
        "",
        "## Gate 标准（机械 E1–E4 与 S1–S23）",
        "- E1 两只 ETF 的 open/close/vol 研究窗有限覆盖均>=0.99",
        "- E2 相对研究窗 Qlib 交易日 missing=0 且 extra=0",
        "- E3 两只 ETF 在 T+1 执行日 open>0、close>0、vol>0 的比例均>=0.99",
        "- E4 字段存在，成交价与 parquet open/close 一致，未再除 Qlib $factor",
        "- S1/S2 全窗年化净超额>0.10；S3/S4 OOS 年化净超额>0.10",
        "- S5 2018 两档>=-0.05；S6 2022 两档>=-0.05",
        "- S7 2018 与 2022 至少一年两档均>0",
        "- S8 牛市年 {2017,2019,2020,2024,2025} 至少 3 年两档均>0",
        "- S9–S12 全窗与 OOS 的两档 Sharpe>=0.20",
        "- S13 lot_violations=0；S14 fee_missing=0；S15 negative_cash=0",
        "- S16 non_t1_open_trades=0；S17 目标不可成交比例<=5%；S18 benchmark_missing=0",
        "- S19 全窗 n_rebalance>=100；S20 OOS n_rebalance>=40",
        "- S21 七份研究 JSON 完整；S22 决策日志与规则一致；S23 used_2007_2016=false",
        "",
        "## Gate 结果",
        f"- status: {gate['status']}",
        f"- veto_reasons: {veto}",
        f"- checks: {json.dumps({k: bool(v) for k, v in checks.items()}, ensure_ascii=False)}",
        "",
        "## 关键数字",
        f"- research_excess_100k: {e_r_100}",
        f"- research_excess_200k: {e_r_200}",
        f"- oos_excess_100k: {e_o_100}",
        f"- oos_excess_200k: {e_o_200}",
        f"- sharpe_research_100k/200k: {sh_r_100} / {sh_r_200}",
        f"- sharpe_oos_100k/200k: {sh_o_100} / {sh_o_200}",
        f"- risk_on_periods / defensive_periods / missing: {state_counts['RISK_ON']} / {state_counts['DEFENSIVE']} / {missing_periods}",
        f"- switch_count: {len(switch_dates)}",
        f"- n_rebalance_full/oos: {n_rebalance_full} / {n_rebalance_oos}",
        f"- n_daily_full/oos: {research_reports['100k'].get('n_daily_returns')} / {oos_reports['100k'].get('n_daily_returns')}",
        f"- bear_years_2018_2022: {json.dumps(_jsonable(bear_summary), ensure_ascii=False)}",
        f"- bull_years_summary: {json.dumps(_jsonable(bull_summary), ensure_ascii=False)}",
        f"- bull_both_pos_years: {bull_both_pos}",
        f"- lot_violations: {execution['lot_violations']}",
        f"- fee_missing_count: {execution['fee_missing_count']}",
        f"- negative_cash_days: {execution['negative_cash_days']}",
        f"- non_t1_open_trades: {execution['non_t1_open_trades']}",
        f"- tradable_target_ratio: {execution['tradable_target_ratio']}",
        f"- benchmark_missing_days: {benchmark_missing}",
        f"- etf_stamp_tax: {execution['etf_stamp_tax']}",
        f"- used_2007_2016: {bool(used_2007_2016)}",
        f"- forward_unchanged: {forward_ok}",
        "",
        "## 分年年化净超额（2017–2026；无 2007–2016）",
        f"- yearly_net_excess_100k: {json.dumps(_jsonable(y100), ensure_ascii=False)}",
        f"- yearly_net_excess_200k: {json.dumps(_jsonable(y200), ensure_ascii=False)}",
        "",
        "## IS（只报告不进门）",
        f"- is_excess_100k: {is_reports['100k'].get('annual_net_excess')}",
        f"- is_excess_200k: {is_reports['200k'].get('annual_net_excess')}",
        "",
        "## ETF 数据",
        f"- E1/E2/E3/E4: {bool(e1)} / {bool(e2)} / {bool(e3)} / {bool(e4)}",
        f"- divided_by_qlib_factor: {divided_by_qlib_factor}",
        f"- price_identity_ok: {price_identity_ok}",
    ]
    for code in ETF_CODES:
        info = data_by_etf[code]
        report_lines.append(
            f"- {code}: missing={info['missing_calendar_days']} extra={info['extra_calendar_days']} "
            f"cov={json.dumps(_jsonable(info['coverage_research']), ensure_ascii=False)} "
            f"t1={info['t1_tradable']['t1_tradable_ratio']}"
        )
    report_lines.extend(
        [
            "",
            "## 执行摘要",
            f"- lot_floor_100k/200k: {execution['by_capital']['100k']['lot_floor_count']} / {execution['by_capital']['200k']['lot_floor_count']}",
            f"- final_asset_100k/200k: {books['100k']['final_asset']} / {books['200k']['final_asset']}",
            f"- cash_ratio_avg_100k/200k: {books['100k']['cash_ratio_avg']} / {books['200k']['cash_ratio_avg']}",
            "",
            "## 缺口",
            "- announcement_alignment: 不可验证（标 UNVERIFIED）",
        ]
    )
    (OUT / "REPORT.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": gate["status"],
                "veto_reasons": veto,
                "research_excess": [e_r_100, e_r_200],
                "oos_excess": [e_o_100, e_o_200],
                "risk_on": state_counts["RISK_ON"],
                "defensive": state_counts["DEFENSIVE"],
                "missing": missing_periods,
                "n_reb": [n_rebalance_full, n_rebalance_oos],
                "forward_unchanged": forward_ok,
                "used_2007_2016": bool(used_2007_2016),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
