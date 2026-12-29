#!/usr/bin/env python3
"""MOM63_STOCK_510300_511010_CSI300_2017_2026_01。

冻结规则，禁止搜参：
- 研究窗 2017-01-03~2026-12-11。63 日动量只在这套交易日上回看。
- 信号日索引 < 63：三个动量都视为窗口不足，选 B，momentum_window_missing=true。
- 三个动量都有效时选最高者。数值完全相等才用优先级 B > E > S。
- S = 股票 LOW_CLOSE_VWAP_DEV Top10，每只 10%。E = 510300 100%。B = 511010 100%。
- 影子组合始终持有股票，只提供 mom_S，不计入实盘损益。
Paper=NO；Live=NO；不改 EP Forward；不读研究窗起点之前的行情来补窗口。
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import traceback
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

PACKAGE = "MOM63_STOCK_510300_511010_CSI300_2017_2026_01"
# 闸门名按冻结文本，不带包名末尾的 _01。
GATE_NAME = "MOM63_STOCK_510300_511010_CSI300_2017_2026"
RESEARCH_START, RESEARCH_END = "2017-01-03", "2026-12-11"
IS_START, IS_END = "2017-01-03", "2021-12-31"
OOS_START, OOS_END = "2022-01-04", "2026-12-11"
# 行情、指数、ETF、动量回看都从研究窗首日起。索引不够就选 B，不用更早的收盘补齐。
LOAD_START = RESEARCH_START
LOAD_START_YYYYMMDD = "20170103"
RESEARCH_END_YYYYMMDD = "20261211"
CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
STEP = 21
LOT = 100
FACTOR_WINDOW = 21
# 21 日窗口里有效偏离少于 15 则因子为空，不是必须凑满 21 个。
MIN_VALID_DEV = 15
# 交易日回看 63 根。写死，不搜窗口。
MOM_WINDOW = 63
# 本包 S8 至少 3 个牛市年两档同正。不要改回 4。
BULL_MIN_YEARS = 3
STOCK_WEIGHT = 0.10
ETF_CSI = "510300.SH"
ETF_BOND = "511010.SH"
ETF_CODES = (ETF_CSI, ETF_BOND)
ASSET_NAMES = ("S", "E", "B")
BULL_YEARS = (2017, 2019, 2020, 2024, 2025)
BEAR_GATE_YEARS = (2018, 2022)
YEAR_KEYS = [str(year) for year in range(2017, 2027)]
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
ETF_PARQUET_PATHS = (
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"),
)
# 不读 adj_factor，避免把前复权价再除一次。
ETF_COLUMNS = ("ts_code", "trade_date", "open", "close", "vol")
COMMISSION_RATE = 0.0005
MIN_COMMISSION = 5.0
EXPR = "-1*Mean(Abs($close/$vwap-1),21)"
BOOK_FIELDS = (
    "initial_total_asset",
    "final_total_asset",
    "total_daily_returns",
    "total_annual_return",
    "total_sharpe",
    "total_account_max_drawdown",
    "total_annual_turnover",
    "stock_commission",
    "etf_commission",
    "stock_stamp_tax",
    "total_lot_floor_count",
    "total_untradable_count",
    "total_cash_ratio_avg",
    "n_rebalance_days",
    "n_daily_returns",
)
EXCESS_FIELDS = (
    "research_index_annual_return",
    "research_annual_net_excess_100k",
    "research_annual_net_excess_200k",
    "oos_index_annual_return",
    "oos_annual_net_excess_100k",
    "oos_annual_net_excess_200k",
    "daily_excess_mean_100k",
    "daily_excess_mean_200k",
    "information_ratio_100k",
    "information_ratio_200k",
    "excess_max_drawdown_100k",
    "excess_max_drawdown_200k",
    "benchmark_missing_days",
    "research_net_excess_gt_010_100k",
    "research_net_excess_gt_010_200k",
)
CHECK_ORDER = [f"E{i}" for i in range(1, 5)] + [f"S{i}" for i in range(1, 24)]
FORWARD_ROOTS = (
    Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output"),
)
# 只拦日期和年份键。金额里碰巧出现的数字串不是研究窗之前的净值。
OLD_DATE_RE = re.compile(
    r"20(?:0[7-9]|1[0-6])-\d{2}-\d{2}|\"20(?:0[7-9]|1[0-6])\d{4}\"|\"(?:200[7-9]|201[0-6])\"\s*:"
)


def _jsonable(value):
    """把 numpy / NaN 收成 JSON。NaN 变成 null，必填字段由调用方再检查，不填 0。"""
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
    """只写本包目录。出现研究窗之前的日期就拒绝落盘。"""
    OUT.mkdir(parents=True, exist_ok=True)
    text = json.dumps(_jsonable(payload), ensure_ascii=False, indent=2)
    if OLD_DATE_RE.search(text):
        raise RuntimeError(f"{name} 含研究窗之前的日期，拒绝落盘")
    (OUT / name).write_text(text, encoding="utf-8")


def _sha256(path: Path) -> str:
    """分块哈希。只用来证明 Forward 文件没有被本脚本改写。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _forward_dirs() -> List[Path]:
    """EP Forward 与 FORWARD_OBSERVE_*。只列目录，不创建、不改内容。"""
    found: List[Path] = []
    ep_root = FORWARD_ROOTS[0]
    if ep_root.exists():
        found.append(ep_root)
    observe_root = FORWARD_ROOTS[1]
    if observe_root.exists():
        found.extend(sorted(p for p in observe_root.glob("FORWARD_OBSERVE_*") if p.is_dir()))
    return found


def snapshot_forward() -> Dict[str, str]:
    """读取 Forward 内容指纹。空结果视为不可验证，不能当成未修改。"""
    snaps: Dict[str, str] = {}
    for root in _forward_dirs():
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            snaps[str(path)] = _sha256(path)
    return snaps


def _finite(value: float) -> bool:
    """有限数。无穷大不当成可交易价格或可比较动量。"""
    try:
        return bool(np.isfinite(value))
    except (TypeError, ValueError):
        return False


def _price_at(wide: pd.DataFrame, ts: pd.Timestamp, code: str) -> float:
    """宽表取一只股票当天的值。没有就返回 NaN，不用别的股票填。"""
    col = code.lower()
    if ts not in wide.index or col not in wide.columns:
        return float("nan")
    try:
        return float(wide.at[ts, col])
    except (TypeError, ValueError, KeyError):
        return float("nan")


def _series_at(series: pd.Series, ts: pd.Timestamp) -> float:
    """序列取值。没有这一天就返回 NaN。"""
    if ts not in series.index:
        return float("nan")
    try:
        return float(series.at[ts])
    except (TypeError, ValueError, KeyError):
        return float("nan")


def _members_lower(members: Dict[np.datetime64, set], ts: pd.Timestamp) -> List[str]:
    """T 日 CSI300 成分转成小写，和行情列对齐。"""
    day = np.datetime64(str(ts.date()))
    return sorted(code.lower() for code in members.get(day, ()))


def _clip_from_research(frame: pd.DataFrame) -> Tuple[pd.DataFrame, int]:
    """丢掉研究窗起点之前的行。这些行不进入因子、动量或净值。"""
    frame = frame.copy()
    frame.index = pd.to_datetime(frame.index).normalize()
    early = frame.index < pd.Timestamp(LOAD_START)
    dropped = int(early.sum())
    if early.any():
        frame = frame.loc[~early]
    return frame.sort_index(), dropped


def _load_stocks(symbols: Sequence[str]):
    """拉 CSI300 的 open/close/factor/vwap，并做原始成交价。起点是研究窗首日。

    raw_open=$open/$factor，raw_close=$close/$factor。factor 非有限或 <=0 则该点为空。
    因子不在这里滚，等对齐研究窗交易日后再算，避免窗口吃到窗前的行。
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
    dropped = 0
    open_w, n = _clip_from_research(open_w)
    dropped += n
    close_w, n = _clip_from_research(close_w)
    dropped += n
    factor_w, n = _clip_from_research(factor_w)
    dropped += n
    vwap_w, n = _clip_from_research(vwap_w)
    dropped += n

    factor_arr = factor_w.to_numpy(dtype=float)
    good = np.isfinite(factor_arr) & (factor_arr > 0)
    good_df = pd.DataFrame(good, index=factor_w.index, columns=factor_w.columns)
    raw_open = (open_w / factor_w).where(good_df.reindex(index=open_w.index, columns=open_w.columns).fillna(False))
    raw_close = (close_w / factor_w).where(good_df.reindex(index=close_w.index, columns=close_w.columns).fillna(False))

    # 指数只作基准，不参与选 S/E/B。
    bench = D.features(
        ["sh000300"],
        ["$close"],
        start_time=LOAD_START,
        end_time=RESEARCH_END,
        freq="day",
    )
    bench_s = base.qb._to_date_asset_series(bench.iloc[:, 0])
    bench_w = base.qb._to_wide(bench_s)
    bench_col = bench_w.iloc[:, 0].to_frame("close")
    bench_col, n = _clip_from_research(bench_col)
    dropped += n
    bench_series = bench_col.iloc[:, 0]
    bench_series.index = pd.to_datetime(bench_series.index).normalize()
    return close_w, vwap_w, raw_open, raw_close, bench_series, dropped


def _align_frame(frame: pd.DataFrame, days: Sequence[pd.Timestamp]) -> pd.DataFrame:
    """把宽表行对齐到研究窗交易日。缺日留 NaN，不拿窗前的价格补。"""
    out = frame.copy()
    out.index = pd.to_datetime(out.index).normalize()
    out = out[~out.index.duplicated(keep="last")].sort_index()
    return out.reindex(pd.DatetimeIndex(days))


def _factor_frame(close_w: pd.DataFrame, vwap_w: pd.DataFrame) -> pd.DataFrame:
    """F = -Mean(Abs(close/vwap-1), 21)。close 或 vwap 无效、vwap<=0 的日子不进均值。

    窗口内有效 dev 少于 15 则分数为空。高分做多，所以取负号。
    """
    close_arr = close_w.to_numpy(dtype=float)
    vwap_arr = vwap_w.to_numpy(dtype=float)
    bad = (~np.isfinite(close_arr)) | (~np.isfinite(vwap_arr)) | (vwap_arr <= 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        dev = np.abs(close_arr / vwap_arr - 1.0)
    dev = np.where(bad, np.nan, dev)
    return -1.0 * pd.DataFrame(dev, index=close_w.index, columns=close_w.columns).rolling(
        FACTOR_WINDOW, min_periods=MIN_VALID_DEV
    ).mean()


def _load_etf() -> Tuple[Dict[str, Dict[str, pd.Series]], dict]:
    """只读 510300 与 511010 的前复权 open/close/vol。过滤研究窗，不读窗前的行。

    价格直接用 parquet 列，不再除 Qlib $factor，也不读 adj_factor。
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
                ("trade_date", "<=", RESEARCH_END_YYYYMMDD),
            ],
        )
        part = table.to_pandas()
        row_counts[path.name] = int(len(part))
        frames.append(part)
    df = pd.concat(frames, ignore_index=True)
    dates = df["trade_date"].astype(str)
    if not bool(dates.str.fullmatch(r"\d{8}").all()):
        raise RuntimeError("ETF trade_date 不是 YYYYMMDD")
    # 过滤器若失效就停。不把窗前日期写进异常文本。
    if bool((dates < LOAD_START_YYYYMMDD).any() or (dates > RESEARCH_END_YYYYMMDD).any()):
        raise RuntimeError("ETF 过滤失败，出现研究窗外的行")
    df["date"] = pd.to_datetime(dates, format="%Y%m%d").dt.normalize()
    duplicate_rows = int(df.duplicated(["ts_code", "date"]).sum())
    if duplicate_rows:
        df = df.drop_duplicates(["ts_code", "date"], keep="last")
    panels: Dict[str, Dict[str, pd.Series]] = {}
    for code in ETF_CODES:
        sub = df.loc[df["ts_code"] == code].set_index("date").sort_index()
        sub = sub[~sub.index.duplicated(keep="last")]
        panels[code] = {
            "open": pd.to_numeric(sub["open"], errors="coerce"),
            "close": pd.to_numeric(sub["close"], errors="coerce"),
            "vol": pd.to_numeric(sub["vol"], errors="coerce"),
        }
    meta = {
        "row_counts_by_file": row_counts,
        "duplicate_rows": duplicate_rows,
        "columns_read": list(ETF_COLUMNS),
        "trade_date_yyyymmdd": True,
        "frame": df,
    }
    return panels, meta


def _field_coverage(series: pd.Series, days: Sequence[pd.Timestamp]) -> float:
    """交易日上该字段有限值的比例。缺日留在分母里。"""
    aligned = series.reindex(list(days))
    values = pd.to_numeric(aligned, errors="coerce").to_numpy(dtype=float)
    if len(values) == 0:
        return float("nan")
    return float(np.isfinite(values).mean())


def _calendar_align(series: pd.Series, days: Sequence[pd.Timestamp]) -> Tuple[int, int]:
    """相对研究窗 Qlib 交易日的缺日和多出来的日期。不改日历。"""
    start = pd.Timestamp(RESEARCH_START)
    end = pd.Timestamp(RESEARCH_END)
    have = {pd.Timestamp(ts).normalize() for ts in series.index if start <= pd.Timestamp(ts).normalize() <= end}
    need = {pd.Timestamp(ts).normalize() for ts in days}
    return len(need - have), len(have - need)


def _t1_ratio(panel: Dict[str, pd.Series], exec_days: Sequence[pd.Timestamp]) -> float:
    """T+1 可成交：open、close、vol 都为正。分母是成交日。"""
    flags = []
    for ts in exec_days:
        op = _series_at(panel["open"], ts)
        cl = _series_at(panel["close"], ts)
        vol = _series_at(panel["vol"], ts)
        flags.append(bool(_finite(op) and op > 0 and _finite(cl) and cl > 0 and _finite(vol) and vol > 0))
    if not flags:
        return float("nan")
    return float(np.mean(flags))


def _coverage_member(
    wide: pd.DataFrame,
    days: Sequence[pd.Timestamp],
    members: Dict[np.datetime64, set],
) -> float:
    """成分股覆盖率 = 有效观测 / 成分股日次数。缺失列留在分母里。"""
    if wide is None or wide.empty or not days:
        return float("nan")
    sub = wide.reindex(list(days))
    values = sub.to_numpy(dtype=float)
    columns = {str(col): i for i, col in enumerate(sub.columns)}
    valid = np.isfinite(values)
    hit = 0
    total = 0
    for i, ts in enumerate(days):
        codes = _members_lower(members, ts)
        total += len(codes)
        idxs = [columns[code] for code in codes if code in columns]
        if idxs:
            hit += int(valid[i, idxs].sum())
    if total <= 0:
        return float("nan")
    return float(hit / total)


def _top_from_factor(
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
    ts: pd.Timestamp,
) -> List[Tuple[str, float]]:
    """信号日收盘后的 Top10。分数高的在前，并列时代码字典序升序。不足 10 只全取。"""
    rows: List[Tuple[str, float]] = []
    for code in _members_lower(members, ts):
        value = _price_at(factor, ts, code)
        if _finite(value):
            rows.append((code, float(value)))
    rows.sort(key=lambda item: (-item[1], item[0]))
    return rows[:TOPK]


def _signal_indices(calendar: Sequence[pd.Timestamp]) -> List[int]:
    """研究窗下标 0,21,42,... 里还能找到 T+1 的信号日。T+1 超出末日的不成交。"""
    out: List[int] = []
    for idx in range(0, len(calendar), STEP):
        if idx + 1 >= len(calendar):
            continue
        out.append(idx)
    return out


def _lookback_return(series: pd.Series, calendar: Sequence[pd.Timestamp], loc: int) -> Optional[float]:
    """close 或净值的 63 个交易日收益。索引 < 63 直接返回空，不使用负下标。

    T 与 T-63 都必须落在研究窗内，且两个值都是正的有限数。
    """
    if loc < MOM_WINDOW:
        return None
    day_t = calendar[loc]
    day_0 = calendar[loc - MOM_WINDOW]
    research_start = pd.Timestamp(RESEARCH_START)
    if day_0 < research_start or day_t < research_start:
        raise RuntimeError("63 日回看离开了研究窗")
    px_t = _series_at(series, day_t)
    px_0 = _series_at(series, day_0)
    if not (_finite(px_t) and px_t > 0 and _finite(px_0) and px_0 > 0):
        return None
    mom = float(px_t / px_0 - 1.0)
    if not _finite(mom):
        return None
    return mom


def _select_asset(mom_s: float, mom_e: float, mom_b: float) -> str:
    """三个有限动量里取最大。只有数值完全相等才让 B 高于 E、E 高于 S。

    比较只用 > 和 ==，不加 epsilon，也不把接近的数当成相等。
    """
    best_name = "S"
    best_mom = float(mom_s)
    mom_e = float(mom_e)
    mom_b = float(mom_b)
    # E 严格更高，或与 S 完全相等，都换成 E。
    if mom_e > best_mom or mom_e == best_mom:
        best_name = "E"
        best_mom = mom_e
    # B 严格更高，或与当前最佳完全相等，都换成 B。
    if mom_b > best_mom or mom_b == best_mom:
        best_name = "B"
    return best_name


def _resolve_choice(
    loc: int,
    mom_s: Optional[float],
    mom_e: Optional[float],
    mom_b: Optional[float],
) -> Tuple[str, bool, Optional[float], Optional[float], Optional[float]]:
    """给出一档资金的选择。窗口不足或任一动量非有限时选 B。

    索引 < 63 时三个动量都写成空，即使调用方传了数也不采用。
    """
    if loc < MOM_WINDOW:
        return "B", True, None, None, None
    cleaned: List[Optional[float]] = []
    complete = True
    for value in (mom_s, mom_e, mom_b):
        if value is None or not _finite(float(value)):
            cleaned.append(None)
            complete = False
        else:
            cleaned.append(float(value))
    if not complete:
        return "B", True, cleaned[0], cleaned[1], cleaned[2]
    asset = _select_asset(cleaned[0], cleaned[1], cleaned[2])
    return asset, False, cleaned[0], cleaned[1], cleaned[2]


def _weights_for(asset: str, top: Sequence[Tuple[str, float]]) -> Tuple[Dict[str, float], Dict[str, float]]:
    """选中资产的目标权重。股票每只 10%，不满 10 只也不把缺口改去买 ETF。"""
    weights: Dict[str, float] = {}
    scores: Dict[str, float] = {}
    if asset == "S":
        for code, score in list(top)[:TOPK]:
            weights[code] = STOCK_WEIGHT
            scores[code] = float(score)
    elif asset == "E":
        weights[ETF_CSI] = 1.0
    elif asset == "B":
        weights[ETF_BOND] = 1.0
    else:
        raise RuntimeError("未知资产")
    return weights, scores


def _assert_weights(asset: str, weights: Dict[str, float]) -> None:
    """选中资产的权重必须和冻结规则一致，防止把 50/40/10 或别的比例写进来。"""
    if asset == "S":
        if any(code in ETF_CODES for code in weights):
            raise RuntimeError("选中股票时不应再持有 ETF")
        if len(weights) > TOPK or any(abs(float(v) - STOCK_WEIGHT) > 1e-12 for v in weights.values()):
            raise RuntimeError("股票权重不是每只 10%")
    elif asset == "E":
        if set(weights) != {ETF_CSI} or abs(float(weights[ETF_CSI]) - 1.0) > 1e-12:
            raise RuntimeError("510300 权重不是 100%")
    elif asset == "B":
        if set(weights) != {ETF_BOND} or abs(float(weights[ETF_BOND]) - 1.0) > 1e-12:
            raise RuntimeError("511010 权重不是 100%")
    else:
        raise RuntimeError("未知资产")


def _build_shadow_plans(
    calendar: Sequence[pd.Timestamp],
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
) -> Dict[pd.Timestamp, dict]:
    """影子每个调仓日都按股票 Top10 下单，不管实盘当时选的是不是 S。"""
    plans: Dict[pd.Timestamp, dict] = {}
    for idx in _signal_indices(calendar):
        signal = calendar[idx]
        exec_day = calendar[idx + 1]
        top = _top_from_factor(factor, members, signal)
        weights, scores = _weights_for("S", top)
        _assert_weights("S", weights)
        plans[exec_day] = {
            "signal_ts": signal,
            "exec_ts": exec_day,
            "signal_loc": int(idx),
            "weights": weights,
            "scores": scores,
        }
    return plans


def _build_live_decisions(
    calendar: Sequence[pd.Timestamp],
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
    etf_close_csi: pd.Series,
    etf_close_bond: pd.Series,
    shadow_nav_100: pd.Series,
    shadow_nav_200: pd.Series,
) -> List[dict]:
    """T 收盘比较三资产 63 日动量。100k 用 100k 影子，200k 用 200k 影子。"""
    decisions: List[dict] = []
    for idx in _signal_indices(calendar):
        signal = calendar[idx]
        exec_day = calendar[idx + 1]
        top = _top_from_factor(factor, members, signal)
        # 索引不足时函数内部直接返回空，不会去取 T-63。
        mom_e_raw = _lookback_return(etf_close_csi, calendar, idx)
        mom_b_raw = _lookback_return(etf_close_bond, calendar, idx)
        mom_s_100_raw = _lookback_return(shadow_nav_100, calendar, idx)
        mom_s_200_raw = _lookback_return(shadow_nav_200, calendar, idx)
        asset_100, miss_100, mom_s_100, mom_e, mom_b = _resolve_choice(idx, mom_s_100_raw, mom_e_raw, mom_b_raw)
        asset_200, miss_200, mom_s_200, mom_e_200, mom_b_200 = _resolve_choice(
            idx, mom_s_200_raw, mom_e_raw, mom_b_raw
        )
        # E/B 两档共用同一条前复权收盘，解析后的空值必须一致。
        if mom_e != mom_e_200 or mom_b != mom_b_200:
            raise RuntimeError("两档 ETF 动量不一致")
        weights_100, scores_100 = _weights_for(asset_100, top)
        weights_200, scores_200 = _weights_for(asset_200, top)
        _assert_weights(asset_100, weights_100)
        _assert_weights(asset_200, weights_200)
        log = {
            "trade_date": str(signal.date()),
            "exec_date": str(exec_day.date()),
            "signal_loc": int(idx),
            "mom_S_63d": mom_s_100,
            "mom_E_63d": mom_e,
            "mom_B_63d": mom_b,
            "selected_asset": asset_100,
            "momentum_window_missing": bool(miss_100),
            # 200k 始终写出，方便核对两档是否分叉；选择不同时这是必填项。
            "mom_S_63d_200k": mom_s_200,
            "selected_asset_200k": asset_200,
            "momentum_window_missing_200k": bool(miss_200),
        }
        decisions.append(
            {
                "signal_ts": signal,
                "exec_ts": exec_day,
                "signal_loc": int(idx),
                "selected_asset": asset_100,
                "selected_asset_200k": asset_200,
                "weights": weights_100,
                "weights_200k": weights_200,
                "scores": scores_100,
                "scores_200k": scores_200,
                "log": log,
            }
        )
    return decisions


def _etf_cost(notional: float) -> Tuple[float, float, float]:
    """ETF 买卖费用：佣金 5bp 且最低 5 元，印花税固定为 0，滑点 0。"""
    if notional <= 0:
        return 0.0, 0.0, 0.0
    commission = max(COMMISSION_RATE * notional, MIN_COMMISSION)
    return commission, 0.0, commission


def _affordable_lots(cash: float, price: float, desired: int, ts: pd.Timestamp, is_etf: bool) -> int:
    """在目标整手之内，再按现金能覆盖的价款加买入佣金往下收。

    买不起就少买整手，不把这笔钱改派给别的标的。买侧没有印花税。
    """
    lots = int(desired)
    while lots >= LOT:
        notional = lots * price
        if is_etf:
            _comm, _stamp, total = _etf_cost(notional)
        else:
            _comm, _stamp, total, _hit = order_cost(ts, "buy", notional)
        if notional + total <= cash + 1e-8:
            return lots
        lots -= LOT
    return 0


def _run_book(
    capital: float,
    calendar: Sequence[pd.Timestamp],
    plans: Dict[pd.Timestamp, dict],
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
    etf: Dict[str, Dict[str, pd.Series]],
) -> dict:
    """跑一档资金。只在 T+1 开盘调到目标股数：先卖后买。

    调仓前权益 = 现金 + 可交易持仓×T+1 开盘 + 不可交易持仓×信号日最近收盘。
    目标股数 = floor(权益×权重 / (价格×100)) × 100。整手为 0 则 lot_floor，现金留下。
    影子和实盘都走这个函数，但账本各自独立，调用方不得把两边的成交加在一起。
    """
    cash = float(capital)
    shares: Dict[str, int] = {}
    last_close: Dict[str, float] = {}
    stock_lot = 0
    etf_lot = 0
    fee_missing = 0
    neg_cash_days = 0
    lot_floor_count = 0
    untradable_count = 0
    target_untradable = 0
    target_total = 0
    non_t1 = 0
    fallback_count = 0
    fallback_events: List[dict] = []
    stock_commission = 0.0
    etf_commission = 0.0
    stock_stamp = 0.0
    nav_points: List[Tuple[pd.Timestamp, float]] = []
    cash_ratios: List[Tuple[pd.Timestamp, float]] = []
    neg_days: List[pd.Timestamp] = []
    rebalance_rows: Dict[pd.Timestamp, dict] = {}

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
        """股票只要求原始开盘价为正。ETF 还要当日收盘和成交量都为正。"""
        op = px_open(ts, code)
        if is_etf(code):
            cl = px_close(ts, code)
            vol = _series_at(etf[code]["vol"], ts)
            ok = bool(_finite(op) and op > 0 and _finite(cl) and cl > 0 and _finite(vol) and vol > 0)
            return ok, op
        return bool(_finite(op) and op > 0), op

    def remember_fallback(ts: pd.Timestamp, code: str, kind: str) -> None:
        """缺失行情用了回退价时记一笔，避免静默把持仓估成 0。"""
        nonlocal fallback_count
        fallback_count += 1
        if len(fallback_events) < 30:
            fallback_events.append({"date": str(ts.date()), "code": code, "kind": kind})

    def mark_equity(ts: pd.Timestamp, use_open: bool, signal_day: Optional[pd.Timestamp]) -> float:
        """盯市。开盘调仓时，不可交易持仓用信号日收盘，再退到更早的最近收盘。"""
        invested = 0.0
        for code, sh in shares.items():
            if sh <= 0:
                continue
            if use_open:
                ok, op = tradable(ts, code)
                if ok:
                    invested += sh * op
                    continue
                px = px_close(signal_day, code) if signal_day is not None else float("nan")
                kind = "rebalance_signal_close"
                if not (_finite(px) and px > 0):
                    px = last_close.get(code, float("nan"))
                    kind = "rebalance_last_close"
                if _finite(px) and px > 0:
                    invested += sh * px
                    remember_fallback(ts, code, kind)
            else:
                px = px_close(ts, code)
                if _finite(px) and px > 0:
                    last_close[code] = px
                    invested += sh * px
                elif code in last_close:
                    invested += sh * last_close[code]
                    remember_fallback(ts, code, "eod_last_close")
        return cash + invested

    def apply_fee(ts: pd.Timestamp, code: str, side: str, notional: float) -> float:
        """记佣金和印花税。该收却没收到，或 ETF 被收了印花税，都算费用漏计。"""
        nonlocal fee_missing, stock_commission, etf_commission, stock_stamp
        if is_etf(code):
            comm, stamp, total = _etf_cost(notional)
            etf_commission += comm
            if stamp != 0:
                fee_missing += 1
        else:
            comm, stamp, total, _hit = order_cost(ts, side, notional)
            stock_commission += comm
            stock_stamp += stamp
            if side == "sell" and notional > 0 and stamp <= 0:
                fee_missing += 1
        if notional > 0 and comm <= 0:
            fee_missing += 1
        return total

    def bump_lot(code: str, day_stock: List[int], day_etf: List[int]) -> None:
        if is_etf(code):
            day_etf[0] += 1
        else:
            day_stock[0] += 1

    for i, ts in enumerate(calendar):
        plan = plans.get(ts)
        day_stock_lot = [0]
        day_etf_lot = [0]
        day_fee_before = fee_missing
        day_lot_floor = 0
        day_untradable = 0
        day_target_untradable = 0
        day_target_total = 0
        day_one_way = 0.0
        day_stock_comm_before = stock_commission
        day_etf_comm_before = etf_commission
        day_stamp_before = stock_stamp
        if plan is not None:
            signal_day = plan["signal_ts"]
            if i == 0 or calendar[i - 1] != signal_day:
                # 不是 T+1 开盘。只记违规，不成交。
                non_t1 += 1
            else:
                weights: Dict[str, float] = dict(plan["weights"])
                scores: Dict[str, float] = dict(plan["scores"])
                equity = mark_equity(ts, True, signal_day)
                target_shares: Dict[str, int] = {}
                frozen: Dict[str, int] = {}
                for code, weight in weights.items():
                    day_target_total += 1
                    target_total += 1
                    ok, op = tradable(ts, code)
                    if not ok:
                        # 不可买就跳过。已有持仓不可卖则继续持有，权重不转移。
                        day_target_untradable += 1
                        target_untradable += 1
                        day_untradable += 1
                        untradable_count += 1
                        held = int(shares.get(code, 0))
                        if held > 0:
                            frozen[code] = held
                        continue
                    desired, reason = lots_from_target(float(equity) * float(weight), op, lot_size=LOT)
                    if desired <= 0 or reason == "lot_floor":
                        day_lot_floor += 1
                        lot_floor_count += 1
                        target_shares[code] = 0
                    else:
                        target_shares[code] = int(desired)
                for code, sh in list(shares.items()):
                    if sh <= 0 or code in target_shares or code in frozen:
                        continue
                    ok, _op = tradable(ts, code)
                    if not ok:
                        day_untradable += 1
                        untradable_count += 1
                        frozen[code] = int(sh)
                    else:
                        target_shares[code] = 0

                buy_notional = 0.0
                sell_notional = 0.0
                # 先卖：退出目标的和超配的都在买之前减掉，腾出现金。
                for code in sorted(target_shares):
                    cur = int(shares.get(code, 0))
                    tgt = int(target_shares[code])
                    if cur <= tgt:
                        continue
                    sell_sh = ((cur - tgt) // LOT) * LOT
                    if (cur - tgt) % LOT != 0:
                        bump_lot(code, day_stock_lot, day_etf_lot)
                    if sell_sh <= 0:
                        continue
                    ok, op = tradable(ts, code)
                    if not ok:
                        day_untradable += 1
                        untradable_count += 1
                        continue
                    if sell_sh % LOT != 0:
                        bump_lot(code, day_stock_lot, day_etf_lot)
                    notional = sell_sh * op
                    total = apply_fee(ts, code, "sell", notional)
                    cash += notional - total
                    sell_notional += notional
                    shares[code] = cur - sell_sh
                    if shares[code] <= 0:
                        shares.pop(code, None)

                def buy_key(code: str) -> Tuple[float, float, str]:
                    # 权重大的先买。股票权重相同则分数高的先买，避免现金不够时顺序漂移。
                    score = scores.get(code, 0.0)
                    if not _finite(score):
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
                        day_untradable += 1
                        untradable_count += 1
                        continue
                    buy = _affordable_lots(cash, op, need, ts, is_etf(code))
                    if buy <= 0:
                        continue
                    if buy % LOT != 0:
                        bump_lot(code, day_stock_lot, day_etf_lot)
                    notional = buy * op
                    total = apply_fee(ts, code, "buy", notional)
                    cash -= notional + total
                    buy_notional += notional
                    shares[code] = cur + buy
                if equity > 0:
                    day_one_way = (buy_notional + sell_notional) / (2.0 * equity)
                stock_lot += day_stock_lot[0]
                etf_lot += day_etf_lot[0]
                rebalance_rows[ts] = {
                    "stock_commission": stock_commission - day_stock_comm_before,
                    "etf_commission": etf_commission - day_etf_comm_before,
                    "stock_stamp_tax": stock_stamp - day_stamp_before,
                    "lot_floor": day_lot_floor,
                    "untradable": day_untradable,
                    "target_untradable": day_target_untradable,
                    "target_total": day_target_total,
                    "one_way": day_one_way,
                    "stock_lot": day_stock_lot[0],
                    "etf_lot": day_etf_lot[0],
                    "fee_missing": fee_missing - day_fee_before,
                }
        equity_close = mark_equity(ts, False, None)
        if cash < -0.01:
            neg_cash_days += 1
            neg_days.append(ts)
        for code, sh in shares.items():
            if int(sh) % LOT != 0:
                if is_etf(code):
                    etf_lot += 1
                else:
                    stock_lot += 1
        nav_points.append((ts, equity_close))
        if equity_close > 0:
            cash_ratios.append((ts, cash / equity_close))

    nav = pd.Series({ts: v for ts, v in nav_points}).sort_index()
    rets = nav.pct_change().iloc[1:]
    return {
        "capital": float(capital),
        "nav": nav,
        "returns": rets,
        "cash_ratio": pd.Series({ts: v for ts, v in cash_ratios}).sort_index(),
        "neg_days": neg_days,
        "rebalance_rows": rebalance_rows,
        "stock_lot_violations": int(stock_lot),
        "etf_lot_violations": int(etf_lot),
        "fee_missing_count": int(fee_missing),
        "negative_cash_days": int(neg_cash_days),
        "non_t1_open_trades": int(non_t1),
        "target_untradable_count": int(target_untradable),
        "target_total_count": int(target_total),
        "lot_floor_count": int(lot_floor_count),
        "untradable_count": int(untradable_count),
        "stock_commission": float(stock_commission),
        "etf_commission": float(etf_commission),
        "stock_stamp_tax": float(stock_stamp),
        "fallback_events": fallback_events,
        "fallback_count": int(fallback_count),
    }


def _ann_return(start_nav: float, end_nav: float, n: int) -> Optional[float]:
    """复利年化 (期末/期初)^(252/日收益数)-1。期初或期末不是正数则空，不写成 0。"""
    if n <= 0 or not (_finite(start_nav) and _finite(end_nav) and start_nav > 0 and end_nav > 0):
        return None
    return float((end_nav / start_nav) ** (252.0 / n) - 1.0)


def _sharpe(rets: pd.Series) -> Optional[float]:
    """rf=0。标准差用样本标准差 ddof=1。"""
    clean = pd.to_numeric(rets, errors="coerce").to_numpy(dtype=float)
    if len(clean) < 2 or not bool(np.isfinite(clean).all()):
        return None
    std = float(np.std(clean, ddof=1))
    if not (std > 0 and _finite(std)):
        return None
    return float(np.mean(clean) / std * np.sqrt(252.0))


def _mdd(path: pd.Series) -> Optional[float]:
    """账户最大回撤 min(NAV_t / 截止 t 的最高净值 - 1)。路径里有缺失则空。"""
    if path is None or len(path) == 0:
        return None
    clean = path.astype(float)
    if not bool(np.isfinite(clean.to_numpy()).all()):
        return None
    peak = clean.cummax()
    return float((clean / peak - 1.0).min())


def _window_bounds(nav: pd.Series, rets: pd.Series, start: str, end: str) -> Optional[dict]:
    """切出窗口里的日收益，以及年化要用的期初净值（首个日收益的前一个净值）。"""
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)
    sub = rets.loc[(rets.index >= start_ts) & (rets.index <= end_ts)]
    if len(sub) == 0:
        return None
    first = sub.index[0]
    last = sub.index[-1]
    loc = nav.index.get_loc(first)
    if isinstance(loc, slice) or isinstance(loc, np.ndarray) or not isinstance(loc, (int, np.integer)):
        raise RuntimeError("净值索引无法唯一定位")
    loc = int(loc)
    if loc <= 0:
        start_nav = float(nav.iloc[0])
        start_day = nav.index[0]
    else:
        start_nav = float(nav.iloc[loc - 1])
        start_day = nav.index[loc - 1]
    end_nav = float(nav.loc[last])
    path = nav.loc[(nav.index >= start_day) & (nav.index <= last)]
    return {
        "returns": sub,
        "n": int(len(sub)),
        "start_nav": start_nav,
        "end_nav": end_nav,
        "start_day": start_day,
        "end_day": last,
        "path": path,
    }


def _index_ann(bench: pd.Series, start_day: pd.Timestamp, end_day: pd.Timestamp, n: int) -> Optional[float]:
    """指数用和组合相同的复利年化：同一对端点、同一个日收益个数。"""
    if start_day not in bench.index or end_day not in bench.index:
        return None
    b0 = float(bench.loc[start_day])
    b1 = float(bench.loc[end_day])
    return _ann_return(b0, b1, n)


def _book_payload(book: dict, start: str, end: str, n_rebalance: int) -> dict:
    """组装一档、一个窗口的报告字段。日收益全量写入。"""
    bounds = _window_bounds(book["nav"], book["returns"], start, end)
    if bounds is None:
        raise RuntimeError(f"窗口没有日收益 {start} {end}")
    rets = bounds["returns"]
    mask_days = (book["cash_ratio"].index >= pd.Timestamp(start)) & (book["cash_ratio"].index <= pd.Timestamp(end))
    cash_avg = float(book["cash_ratio"].loc[mask_days].mean()) if int(mask_days.sum()) else None
    rows = [row for ts, row in book["rebalance_rows"].items() if pd.Timestamp(start) <= ts <= pd.Timestamp(end)]
    one_way = float(sum(float(row["one_way"]) for row in rows))
    payload = {
        "initial_total_asset": bounds["start_nav"],
        "final_total_asset": bounds["end_nav"],
        "total_daily_returns": [float(v) for v in rets.tolist()],
        "total_annual_return": _ann_return(bounds["start_nav"], bounds["end_nav"], bounds["n"]),
        "total_sharpe": _sharpe(rets),
        "total_account_max_drawdown": _mdd(bounds["path"]),
        "total_annual_turnover": one_way * (252.0 / STEP),
        "stock_commission": float(sum(row["stock_commission"] for row in rows)),
        "etf_commission": float(sum(row["etf_commission"] for row in rows)),
        "stock_stamp_tax": float(sum(row["stock_stamp_tax"] for row in rows)),
        "total_lot_floor_count": int(sum(row["lot_floor"] for row in rows)),
        "total_untradable_count": int(sum(row["untradable"] for row in rows)),
        "total_cash_ratio_avg": cash_avg,
        "n_rebalance_days": int(n_rebalance),
        "n_daily_returns": int(bounds["n"]),
    }
    if payload["n_rebalance_days"] != len(rows):
        raise RuntimeError("调仓日计数和账本行数不一致")
    return payload


def _excess_stats(book: dict, bench: pd.Series, start: str, end: str) -> dict:
    """组合日超额、信息比率和超额净值回撤。年化净超额是两条年化相减。"""
    bounds = _window_bounds(book["nav"], book["returns"], start, end)
    if bounds is None:
        return {}
    port_ann = _ann_return(bounds["start_nav"], bounds["end_nav"], bounds["n"])
    idx_ann = _index_ann(bench, bounds["start_day"], bounds["end_day"], bounds["n"])
    bench_aligned = bench.reindex(book["nav"].index)
    idx_rets = bench_aligned.pct_change().iloc[1:]
    idx_sub = idx_rets.reindex(bounds["returns"].index)
    excess = bounds["returns"] - idx_sub
    excess_arr = excess.to_numpy(dtype=float)
    if len(excess_arr) and bool(np.isfinite(excess_arr).all()):
        excess_mean = float(np.mean(excess_arr))
        info = _sharpe(excess)
        growth = np.cumprod(1.0 + excess_arr)
        path = np.concatenate(([1.0], growth))
        peak = np.maximum.accumulate(path)
        excess_mdd = float(np.min(path / peak - 1.0))
    else:
        excess_mean = None
        info = None
        excess_mdd = None
    net_excess = None
    if port_ann is not None and idx_ann is not None:
        net_excess = float(port_ann - idx_ann)
    return {
        "annual_return": port_ann,
        "index_annual_return": idx_ann,
        "annual_net_excess": net_excess,
        "daily_excess_mean": excess_mean,
        "information_ratio": info,
        "excess_max_drawdown": excess_mdd,
        "sharpe": _sharpe(bounds["returns"]),
    }


def _yearly(nav: pd.Series, bench: pd.Series) -> Tuple[Dict[str, Optional[float]], Dict[str, int]]:
    """分年年化净超额。日收益按所在年份归集，2026 只到研究窗最后一天。"""
    rets = nav.pct_change().iloc[1:]
    excess_out: Dict[str, Optional[float]] = {}
    n_out: Dict[str, int] = {}
    for year in range(2017, 2027):
        sub = rets.loc[rets.index.year == year]
        n_out[str(year)] = int(len(sub))
        if len(sub) == 0:
            excess_out[str(year)] = None
            continue
        first = sub.index[0]
        last = sub.index[-1]
        loc = nav.index.get_loc(first)
        if not isinstance(loc, (int, np.integer)):
            raise RuntimeError("分年净值索引无法唯一定位")
        loc = int(loc)
        start_nav = float(nav.iloc[loc - 1]) if loc > 0 else float(nav.iloc[0])
        end_nav = float(nav.loc[last])
        start_day = nav.index[loc - 1] if loc > 0 else nav.index[0]
        port_ann = _ann_return(start_nav, end_nav, int(len(sub)))
        idx_ann = _index_ann(bench, start_day, last, int(len(sub)))
        if port_ann is None or idx_ann is None:
            excess_out[str(year)] = None
        else:
            excess_out[str(year)] = float(port_ann - idx_ann)
    return excess_out, n_out


def _period_returns(
    decisions: Sequence[dict],
    rets: pd.Series,
    calendar: Sequence[pd.Timestamp],
    asset_key: str,
) -> Dict[str, Optional[float]]:
    """某资产持仓期收益：该选择生效的 T+1 到下一次切换生效前，日收益复利减 1。

    多个不相邻区间放进同一个乘积。该档从未选中则返回空，不写成 0。
    """
    cal_index = {ts: i for i, ts in enumerate(calendar)}
    buckets: Dict[str, List[float]] = {name: [] for name in ASSET_NAMES}
    seen = set()
    for i, dec in enumerate(decisions):
        start_loc = cal_index[dec["exec_ts"]]
        if i + 1 < len(decisions):
            end_loc = cal_index[decisions[i + 1]["exec_ts"]] - 1
        else:
            end_loc = len(calendar) - 1
        state = dec[asset_key]
        if state not in buckets:
            raise RuntimeError("持仓期资产超出 S/E/B")
        for loc in range(start_loc, end_loc + 1):
            day = calendar[loc]
            if day in rets.index:
                value = float(rets.loc[day])
                buckets[state].append(value)
                seen.add(day)
    missing = [day for day in rets.index if day not in seen]
    if missing:
        raise RuntimeError(f"资产区间没有盖住 {len(missing)} 个日收益")
    out: Dict[str, Optional[float]] = {}
    for state, values in buckets.items():
        if not values:
            out[state] = None
            continue
        arr = np.asarray(values, dtype=float)
        if not bool(np.isfinite(arr).all()):
            out[state] = None
            continue
        out[state] = float(np.prod(1.0 + arr) - 1.0)
    return out


def _spells(decisions: Sequence[dict], asset_key: str) -> Tuple[Dict[str, int], List[str]]:
    """连续同一选择算一期。切换日用信号日，新选择从下一交易日开盘生效。"""
    counts = {name: 0 for name in ASSET_NAMES}
    if not decisions:
        return counts, []
    counts[decisions[0][asset_key]] += 1
    switches: List[str] = []
    for i in range(1, len(decisions)):
        current = decisions[i][asset_key]
        if current != decisions[i - 1][asset_key]:
            counts[current] += 1
            switches.append(decisions[i]["log"]["trade_date"])
    return counts, switches


def _select_counts(decisions: Sequence[dict], asset_key: str) -> Dict[str, int]:
    """选择次数按调仓日计数，不是按连续持有期计数。"""
    counts = {name: 0 for name in ASSET_NAMES}
    for dec in decisions:
        counts[dec[asset_key]] += 1
    return counts


def _log_consistent(decisions: Sequence[dict], calendar: Sequence[pd.Timestamp]) -> Tuple[bool, str]:
    """核对每条日志。窗口不足允许动量为 null；窗口足够时三个动量必须有限且选择符合规则。"""
    if not decisions:
        return False, "empty"
    cal_index = {ts: i for i, ts in enumerate(calendar)}
    required = (
        "trade_date",
        "mom_S_63d",
        "mom_E_63d",
        "mom_B_63d",
        "selected_asset",
        "momentum_window_missing",
        "mom_S_63d_200k",
        "selected_asset_200k",
        "momentum_window_missing_200k",
    )
    for dec in decisions:
        log = dec["log"]
        for key in required:
            if key not in log:
                return False, f"missing {key}"
        asset = log["selected_asset"]
        asset_200 = log["selected_asset_200k"]
        if asset not in ASSET_NAMES or asset_200 not in ASSET_NAMES:
            return False, "bad_asset"
        if type(log["momentum_window_missing"]) is not bool or type(log["momentum_window_missing_200k"]) is not bool:
            return False, "flag_type"
        signal = pd.Timestamp(log["trade_date"])
        if cal_index.get(signal) != int(dec["signal_loc"]):
            return False, "signal_loc"
        if cal_index.get(dec["exec_ts"]) != int(dec["signal_loc"]) + 1:
            return False, "exec"
        loc = int(dec["signal_loc"])
        if log["signal_loc"] != loc:
            return False, "signal_loc_field"
        ok, reason = _choice_matches(
            loc,
            log["mom_S_63d"],
            log["mom_E_63d"],
            log["mom_B_63d"],
            asset,
            bool(log["momentum_window_missing"]),
        )
        if not ok:
            return False, reason
        ok, reason = _choice_matches(
            loc,
            log["mom_S_63d_200k"],
            log["mom_E_63d"],
            log["mom_B_63d"],
            asset_200,
            bool(log["momentum_window_missing_200k"]),
        )
        if not ok:
            return False, "200k_" + reason
        _assert_weights(asset, dec["weights"])
        _assert_weights(asset_200, dec["weights_200k"])
    return True, "ok"


def _choice_matches(
    loc: int,
    mom_s,
    mom_e,
    mom_b,
    asset: str,
    missing: bool,
) -> Tuple[bool, str]:
    """单档选择是否服从冻结规则。窗口不足造成的 null 不算失败。"""
    if loc < MOM_WINDOW:
        if not missing or asset != "B":
            return False, "early_window"
        if mom_s is not None or mom_e is not None or mom_b is not None:
            return False, "early_mom_not_null"
        return True, "ok"
    values = (mom_s, mom_e, mom_b)
    finite_flags = []
    for value in values:
        if value is None:
            finite_flags.append(False)
        elif not _finite(float(value)):
            return False, "mom_not_finite_number"
        else:
            finite_flags.append(True)
    if missing:
        if asset != "B":
            return False, "missing_not_b"
        if all(finite_flags):
            return False, "missing_but_all_finite"
        return True, "ok"
    if not all(finite_flags):
        return False, "window_ready_mom_null"
    expect = _select_asset(float(mom_s), float(mom_e), float(mom_b))
    if asset != expect:
        return False, "pick"
    return True, "ok"


def _complete_book(payload: Optional[dict]) -> bool:
    """两档报告的必填字段都要有，且不能是 null。日收益数组不能截断。"""
    if not payload:
        return False
    for label in ("100k", "200k"):
        row = payload.get(label)
        if not isinstance(row, dict):
            return False
        for key in BOOK_FIELDS:
            if key not in row or row[key] is None:
                return False
            if isinstance(row[key], float) and not _finite(row[key]):
                return False
        rets = row["total_daily_returns"]
        if not isinstance(rets, list) or len(rets) != int(row["n_daily_returns"]):
            return False
        if any(not isinstance(v, (int, float)) or not _finite(float(v)) for v in rets):
            return False
    return True


def _gt(value, threshold: float) -> bool:
    return value is not None and _finite(float(value)) and float(value) > threshold


def _ge(value, threshold: float) -> bool:
    return value is not None and _finite(float(value)) and float(value) >= threshold


def _present(value) -> bool:
    """必填数字既不能缺，也不能是 NaN。布尔另算。"""
    if isinstance(value, bool):
        return True
    if isinstance(value, (int, float, np.floating, np.integer)):
        return bool(_finite(float(value)))
    return value is not None


def _check(ok: bool, value) -> dict:
    """Gate 单项：通过与否，加上实测值。测不到就写成不可验证。"""
    if isinstance(value, (np.floating,)):
        value = float(value)
    elif isinstance(value, (np.integer,)):
        value = int(value)
    if value is None or (isinstance(value, float) and not _finite(value)):
        return {"pass": False, "value": "不可验证"}
    return {"pass": bool(ok), "value": value}


def _fail_gate(message: str) -> None:
    """跑崩时也落一张 FAIL 门，避免目录里没有证据。"""
    payload = {
        "gate": GATE_NAME,
        "status": "FAIL",
        "veto_triggered": True,
        "veto_reasons": ["不可验证"],
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "checks": {"不可验证": {"pass": False, "value": message}},
        "paper": False,
        "live": False,
        "forward_unchanged": False,
        "used_2007_2016": False,
    }
    try:
        _write("gate_mom63_stock_etf_bond.json", payload)
    except Exception:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "gate_mom63_stock_etf_bond.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def _path_ann_sharpe(book: dict, start: str, end: str) -> Tuple[Optional[float], Optional[float]]:
    """影子自身日收益的年化与 Sharpe。公式和实盘相同，不减指数。"""
    bounds = _window_bounds(book["nav"], book["returns"], start, end)
    if bounds is None:
        return None, None
    return _ann_return(bounds["start_nav"], bounds["end_nav"], bounds["n"]), _sharpe(bounds["returns"])


def _book_exec_slice(book: dict) -> dict:
    """一档账本的执行计数。影子和实盘调用时分开，避免加总混账。"""
    total = int(book["target_total_count"])
    bad = int(book["target_untradable_count"])
    ratio = None if total <= 0 else float(bad / total)
    tradable = None if ratio is None else float(1.0 - ratio)
    return {
        "stock_lot_violations": int(book["stock_lot_violations"]),
        "etf_lot_violations": int(book["etf_lot_violations"]),
        "fee_missing_count": int(book["fee_missing_count"]),
        "negative_cash_days": int(book["negative_cash_days"]),
        "non_t1_open_trades": int(book["non_t1_open_trades"]),
        "target_untradable_count": bad,
        "target_total_count": total,
        "untradable_target_ratio": ratio,
        "tradable_target_ratio": tradable,
        "lot_floor_count": int(book["lot_floor_count"]),
        "fallback_count": int(book["fallback_count"]),
    }


def _build_report(context: dict) -> str:
    """本地报告。只写已发生的事实和冻结规则，不写下一步菜单。"""
    gate = context["gate"]
    y100 = context["yearly_100"]
    y200 = context["yearly_200"]
    n_days = context["yearly_n"]
    lines = [
        f"# {PACKAGE}",
        "",
        "## 冻结规格摘要",
        f"- 股票因子 `{EXPR}`。逐日 dev=Abs(close/vwap-1)；close 非有限、vwap 非有限或 vwap<=0 则 dev 为空；21 日窗口有效 dev 少于 15 则因子为空。高分做多。并列按小写股票代码字典序。",
        "- 三个互斥资产。S：Top10 每只目标权重 10%，合计最多 100%。不足 10 只全取，缺口现金保留，不补其他股票，也不改去买 ETF。E：510300.SH 100%。B：511010.SH 100%。",
        "- ETF 只用外部前复权 open/close/vol，未再除 Qlib $factor。可交易：open>0 且 close>0 且 vol>0。不可买则跳过并保留现金；不可卖则继续持有。",
        "- 影子组合只用于计算 S 的动量。100k 与 200k 各一条，从研究窗首日收盘的全现金开始，初始净值记为 1。影子始终按同一股票因子、同一调仓日、T 收盘信号、T+1 开盘成交、整手 100、lot_floor、COST_V1 运行，不管实盘选的是不是 S。影子损益不并入实盘。",
        "- 动量是交易日回看 63 根，不是自然日。mom_S 用该档影子在信号日 T 的收盘净值除以 T-63 收盘净值再减 1。mom_E、mom_B 用对应 ETF 前复权 close。不设动量阈值，窗口固定 63。",
        "- 信号日在研究窗交易日序列上的索引小于 63，或任一动量非有限：选 B，momentum_window_missing=true，三个动量允许为 null。索引 0、21、42 因此必须选 B。三个都有效时选最高者；只有数值完全相等才用优先级 B > E > S。不加 epsilon。",
        "- 不主动空仓。选中资产不可交易且没有其他可买目标时，现金保留。",
        f"- 研究窗 {RESEARCH_START} ~ {RESEARCH_END}。IS {IS_START} ~ {IS_END} 只报告。OOS {OOS_START} ~ {OOS_END}。统计截到 2026-12-11。",
        "- 调仓日为研究窗索引 0,21,42,...。T 收盘出信号，T+1 开盘成交。首次成交 2017-01-04。T+1 超出 2026-12-11 不成交。持有到 2026-12-11 收盘。先卖后买。",
        "- 股票 raw_open=$open/$factor，raw_close=$close/$factor。factor 非有限或 <=0 则该点不可成交。整手 100，一手不足则 lot_floor，不再分配。",
        "- 股票费用：佣金买卖 5bp 最低 5 元；印花税成交日早于 2023-08-28 为 0.001，之后 0.0005；滑点 0。ETF 佣金买卖 5bp 最低 5 元，印花税 0，滑点 0。",
        "- 调仓前总权益 = 现金 + 可交易持仓×T+1 开盘 + 不可交易持仓×T 日最近可用收盘。目标金额 = 调仓前总权益 × 目标权重。",
        "- 日终估值：股票 raw_close，ETF 前复权 close。缺失用最近可用价并标记。影子与实盘分开记账。",
        "- 63 日动量和 21 日因子都只用研究窗内 K 线。不为补齐窗口去读研究窗起点之前的价格。",
        "- 年化 = (期末/期初)^(252/日收益数)-1。年化净超额 = 实盘年化 − 指数同口径年化。Sharpe 与信息比率的标准差为 ddof=1，rf=0。",
        "- 单边换手只含实盘成交，不含影子成交。年化换手 = 窗口内各调仓日单边换手之和 × 252/21。",
        "- 组合日超额 = 实盘日收益 − 指数日收益。信息比率、日超额均值、超额最大回撤用研究窗口径。超额净值从 1 起乘。",
        "- 资产期收益 = 该资产被该档实盘选中且持仓生效日子的实盘日收益复利减 1。区间从该选择的 T+1 到下一次切换生效前。从未选中则为 null，不是 0。两档选择不同时按各自实盘路径计算。",
        "- sh000300 close 只作基准，不参与选资产。全窗年化净超额 >0.10 只报告，不参与停止。停止线是 >0.05。",
        f"- S8：牛市年 2017、2019、2020、2024、2025 中至少 {BULL_MIN_YEARS} 年两档同正。",
        "- S17 口径：100k 与 200k 的实盘目标不可交易次数/目标总次数分别都要 <=0.05。执行报告里的合计比率只作对照。影子目标不计入。",
        "- 有效调仓日 = 研究窗内存在 T+1 的信号日，含窗口不足但仍按 B 成交的日子。OOS 按成交日是否落在 OOS 计。",
        "- 公告日对齐 UNVERIFIED，不参与停止。禁止 l2_ / 财务 / asset_turnover。ETF 只做仓位工具，不算截面 IC。不用 LEAN。",
        "- used_2007_2016=false。Paper=NO。Live=NO。Forward 未改。",
        "",
        "## Gate 结论",
        f"- gate: {GATE_NAME}",
        f"- status: {gate['status']}",
        f"- veto_triggered: {gate['veto_triggered']}",
        f"- veto_reasons: {json.dumps(gate['veto_reasons'], ensure_ascii=False)}",
        f"- checked_at: {gate['checked_at']}",
        "",
        "## 关键数字",
        f"- 全窗年化净超额 100k/200k: {context['ex_r_100']} / {context['ex_r_200']}",
        f"- OOS 年化净超额 100k/200k: {context['ex_o_100']} / {context['ex_o_200']}",
        f"- 全窗是否 >0.10（只报告）100k/200k: {context['gt10_100']} / {context['gt10_200']}",
        f"- OOS 是否 >0.10（只报告）100k/200k: {context['oos_gt10_100']} / {context['oos_gt10_200']}",
        f"- 全窗 Sharpe 100k/200k: {context['sh_r_100']} / {context['sh_r_200']}",
        f"- OOS Sharpe 100k/200k: {context['sh_o_100']} / {context['sh_o_200']}",
        f"- 全窗指数年化 / OOS 指数年化: {context['idx_r']} / {context['idx_o']}",
        f"- 研究窗信息比率 100k/200k: {context['ir_100']} / {context['ir_200']}",
        f"- 研究窗日超额均值 100k/200k: {context['exmean_100']} / {context['exmean_200']}",
        f"- 研究窗超额最大回撤 100k/200k: {context['exmdd_100']} / {context['exmdd_200']}",
        f"- 全窗账户最大回撤 100k/200k: {context['mdd_r_100']} / {context['mdd_r_200']}",
        f"- OOS 账户最大回撤 100k/200k: {context['mdd_o_100']} / {context['mdd_o_200']}",
        f"- 牛市年两档同正年数: {context['bull_both']} / 5。同正年份: {context['bull_hit_years']}。停止要求至少 {BULL_MIN_YEARS} 年。",
        f"- 2018 100k/200k: {y100.get('2018')} / {y200.get('2018')}",
        f"- 2022 100k/200k: {y100.get('2022')} / {y200.get('2022')}",
        f"- 选择次数 S/E/B 100k: {context['sel_100']['S']} / {context['sel_100']['E']} / {context['sel_100']['B']}",
        f"- 选择次数 S/E/B 200k: {context['sel_200']['S']} / {context['sel_200']['E']} / {context['sel_200']['B']}",
        f"- 期数 S/E/B 100k: {context['spell_100']['S']} / {context['spell_100']['E']} / {context['spell_100']['B']}",
        f"- 期数 S/E/B 200k: {context['spell_200']['S']} / {context['spell_200']['E']} / {context['spell_200']['B']}",
        f"- 切换次数 100k/200k: {context['switch_count']} / {context['switch_count_200']}",
        f"- 两档选择是否分歧: {context['diverged']}。分歧调仓日数: {context['diverge_count']}",
        f"- 窗口不足的调仓日数 100k/200k: {context['missing_windows']} / {context['missing_windows_200']}。这些日子动量为 null 且 momentum_window_missing=true，不单独构成 S22 失败。",
        f"- 全窗调仓日 / OOS 调仓日: {context['n_reb']} / {context['n_reb_oos']}",
        f"- 影子全窗年化 100k/200k: {context['shadow_ann_r_100']} / {context['shadow_ann_r_200']}",
        f"- 影子 OOS 年化 100k/200k: {context['shadow_ann_o_100']} / {context['shadow_ann_o_200']}",
        f"- 影子全窗 Sharpe 100k/200k: {context['shadow_sh_r_100']} / {context['shadow_sh_r_200']}",
        f"- 影子 OOS Sharpe 100k/200k: {context['shadow_sh_o_100']} / {context['shadow_sh_o_200']}",
        f"- 影子期末单位净值 100k/200k: {context['shadow_nav_100']} / {context['shadow_nav_200']}。单位净值 = 影子资产 / 该档初始资金，起点为 1。",
        "",
        "## 分年年化净超额",
        "",
        "yearly_n_days 是该年日收益个数。2017 不含研究窗首日，因为首日没有前一日净值。2026 截至 2026-12-11。",
        "",
        "| 年 | n_days | 100k | 200k |",
        "| --- | ---: | ---: | ---: |",
    ]
    for year in YEAR_KEYS:
        lines.append(f"| {year} | {n_days.get(year)} | {y100.get(year)} | {y200.get(year)} |")
    lines.extend(
        [
            "",
            "## IS（只报告，不参与停止）",
            f"- IS 年化净超额 100k/200k: {context['is_100']} / {context['is_200']}",
            f"- IS Sharpe 100k/200k: {context['is_sh_100']} / {context['is_sh_200']}",
            "",
            "## 资产期收益",
            "- 期收益 = 该资产持仓日实盘日收益的复利减 1。区间从选择生效的 T+1 到下一次切换生效前；多个区间乘在一起。",
            f"- S 期数 100k/200k {context['spell_100']['S']} / {context['spell_200']['S']}，收益 100k/200k: {context['ret_s_100']} / {context['ret_s_200']}",
            f"- E 期数 100k/200k {context['spell_100']['E']} / {context['spell_200']['E']}，收益 100k/200k: {context['ret_e_100']} / {context['ret_e_200']}",
            f"- B 期数 100k/200k {context['spell_100']['B']} / {context['spell_200']['B']}，收益 100k/200k: {context['ret_b_100']} / {context['ret_b_200']}",
            "- 若某资产持仓日数为 0，期收益为 null。这不是 0% 收益；没有日收益可乘。",
            "- 影子不计入上述实盘期收益。",
            f"- 实盘估值回退次数 100k/200k: {context['fallback_100']} / {context['fallback_200']}。缺失收盘用最近可用价，样本写在执行报告。",
            "",
            "## 换手、费用、现金",
            f"- 全窗年化换手 100k/200k: {context['turn_r_100']} / {context['turn_r_200']}",
            f"- OOS 年化换手 100k/200k: {context['turn_o_100']} / {context['turn_o_200']}",
            f"- 全窗股票佣金 100k/200k: {context['comm_s_100']} / {context['comm_s_200']}",
            f"- 全窗 ETF 佣金 100k/200k: {context['comm_e_100']} / {context['comm_e_200']}",
            f"- 全窗股票印花税 100k/200k: {context['stamp_100']} / {context['stamp_200']}",
            f"- 全窗现金占比均值 100k/200k: {context['cash_100']} / {context['cash_200']}",
            f"- lot_floor 100k/200k: {context['floor_100']} / {context['floor_200']}",
            f"- 期末资产 100k/200k: {context['final_100']} / {context['final_200']}",
            f"- S17 实盘不可交易目标占比 100k/200k/合计: {context['s17_100']} / {context['s17_200']} / {context['s17_combined']}",
            "",
            "## 覆盖率",
            f"- stock_close 研究窗/OOS: {context['cov']['stock_close_coverage_research']} / {context['cov']['stock_close_coverage_oos']}",
            f"- stock_vwap 研究窗/OOS: {context['cov']['stock_vwap_coverage_research']} / {context['cov']['stock_vwap_coverage_oos']}",
            f"- stock_raw_open 研究窗/OOS: {context['cov']['stock_raw_open_coverage_research']} / {context['cov']['stock_raw_open_coverage_oos']}",
            f"- stock_raw_close 研究窗/OOS: {context['cov']['stock_raw_close_coverage_research']} / {context['cov']['stock_raw_close_coverage_oos']}",
            f"- announcement_alignment: {context['cov']['announcement_alignment']}",
            f"- unparsed_membership_lines: {context['cov']['unparsed_membership_lines']}",
            f"- l2_field_count: {context['cov']['l2_field_count']}",
            f"- used_2007_2016: {context['cov']['used_2007_2016']}",
            "",
            "## E/S 逐条",
        ]
    )
    for key in CHECK_ORDER:
        item = context["gate"]["checks"][key]
        lines.append(f"- {key}: pass={item['pass']} value={json.dumps(_jsonable(item['value']), ensure_ascii=False)}")
    lines.extend(
        [
            "",
            "## 约束",
            "- Paper=NO",
            "- Live=NO",
            f"- Forward 未改: {context['forward_unchanged']}",
            "- used_2007_2016=false",
            "- 影子净值只参与 mom_S，不计入实盘损益，也不与实盘持仓合并。",
            "- 63 日动量没有用研究窗起点之前的价格补齐。",
        ]
    )
    return "\n".join(lines) + "\n"


def _self_check(n_research_days: int, n_oos_days: int) -> None:
    """重新读 JSON，核对门、超额和分年是同一套数字，且没有研究窗之前的组合日期。"""
    gate = json.loads((OUT / "gate_mom63_stock_etf_bond.json").read_text(encoding="utf-8"))
    excess = json.loads((OUT / "mom63_excess.json").read_text(encoding="utf-8"))
    yearly = json.loads((OUT / "mom63_yearly_excess.json").read_text(encoding="utf-8"))
    research = json.loads((OUT / "mom63_report_research.json").read_text(encoding="utf-8"))
    oos = json.loads((OUT / "mom63_report_oos.json").read_text(encoding="utf-8"))
    data = json.loads((OUT / "mom63_data_report.json").read_text(encoding="utf-8"))
    rotation = json.loads((OUT / "mom63_rotation_report.json").read_text(encoding="utf-8"))
    meta = json.loads((OUT / "run_meta.json").read_text(encoding="utf-8"))
    if gate["gate"] != GATE_NAME:
        raise RuntimeError("gate 名称不对")
    if data["used_2007_2016"] is not False or meta["used_2007_2016"] is not False:
        raise RuntimeError("used_2007_2016 不是 false")
    if meta.get("load_start") != LOAD_START:
        raise RuntimeError("load_start 不是研究窗首日")
    if meta.get("s8_min_bull_years") != BULL_MIN_YEARS:
        raise RuntimeError("S8 最低年数不是 3")
    if meta.get("paper") is not False or meta.get("live") is not False:
        raise RuntimeError("paper/live 不是 false")
    pairs = {
        "S1": excess["research_annual_net_excess_100k"],
        "S2": excess["research_annual_net_excess_200k"],
        "S3": excess["oos_annual_net_excess_100k"],
        "S4": excess["oos_annual_net_excess_200k"],
    }
    for key, value in pairs.items():
        if gate["checks"][key]["value"] != value:
            raise RuntimeError(f"{key} 与 excess 文件不一致")
    for year in YEAR_KEYS:
        if year not in yearly["yearly_net_excess_100k"] or year not in yearly["yearly_n_days"]:
            raise RuntimeError("分年缺键")
        if year not in yearly["yearly_net_excess_200k"]:
            raise RuntimeError("分年 200k 缺键")
    if gate["checks"]["S5"]["value"]["100k"] != yearly["yearly_net_excess_100k"]["2018"]:
        raise RuntimeError("2018 与分年文件不一致")
    if gate["checks"]["S5"]["value"]["200k"] != yearly["yearly_net_excess_200k"]["2018"]:
        raise RuntimeError("2018 200k 与分年文件不一致")
    if gate["checks"]["S6"]["value"]["100k"] != yearly["yearly_net_excess_100k"]["2022"]:
        raise RuntimeError("2022 与分年文件不一致")
    if gate["checks"]["S6"]["value"]["200k"] != yearly["yearly_net_excess_200k"]["2022"]:
        raise RuntimeError("2022 200k 与分年文件不一致")
    if sum(int(yearly["yearly_n_days"][y]) for y in YEAR_KEYS) != research["100k"]["n_daily_returns"]:
        raise RuntimeError("分年交易日数加总不等于全窗日收益数")
    s8_value = gate["checks"]["S8"]["value"]
    if gate["checks"]["S8"]["pass"] != (isinstance(s8_value, int) and s8_value >= BULL_MIN_YEARS):
        raise RuntimeError("S8 不是至少 3 年")
    veto = [key for key, item in gate["checks"].items() if not item["pass"]]
    forward_note = "FORWARD_CHANGED" in gate["veto_reasons"]
    expect_status = "FAIL" if veto or forward_note else "PASS"
    if gate["status"] != expect_status or bool(gate["veto_triggered"]) != bool(gate["veto_reasons"]):
        raise RuntimeError("gate 状态和 veto 不一致")
    for label, other_excess in (
        ("100k", excess["research_annual_net_excess_100k"]),
        ("200k", excess["research_annual_net_excess_200k"]),
    ):
        row = research[label]
        ann = (row["final_total_asset"] / row["initial_total_asset"]) ** (252.0 / row["n_daily_returns"]) - 1.0
        if abs(ann - row["total_annual_return"]) > 1e-9:
            raise RuntimeError(f"{label} 年化公式对不上")
        net = row["total_annual_return"] - excess["research_index_annual_return"]
        if abs(net - other_excess) > 1e-9:
            raise RuntimeError(f"{label} 净超额对不上")
        if len(row["total_daily_returns"]) != row["n_daily_returns"]:
            raise RuntimeError("日收益数组长度不对")
    if len(research["100k"]["total_daily_returns"]) != n_research_days - 1:
        raise RuntimeError("研究窗日收益数不等于交易日数减 1")
    if len(oos["100k"]["total_daily_returns"]) != n_oos_days:
        raise RuntimeError("OOS 日收益数不等于 OOS 交易日数")
    if len(oos["200k"]["total_daily_returns"]) != n_oos_days:
        raise RuntimeError("OOS 200k 日收益数不等于 OOS 交易日数")
    logs = rotation["rotation_decision_log"]
    if len(logs) < 3:
        raise RuntimeError("调仓日志不足 3 条")
    for pos, loc in enumerate((0, 21, 42)):
        row = logs[pos]
        if row.get("signal_loc") != loc:
            raise RuntimeError("前三个调仓索引不是 0/21/42")
        if row["selected_asset"] != "B" or row["selected_asset_200k"] != "B":
            raise RuntimeError("前三个调仓日没有两档都选 B")
        if row["momentum_window_missing"] is not True or row["momentum_window_missing_200k"] is not True:
            raise RuntimeError("前三个调仓日窗口标志不是 true")
        for key in ("mom_S_63d", "mom_E_63d", "mom_B_63d", "mom_S_63d_200k"):
            if row[key] is not None:
                raise RuntimeError("窗口不足时动量不是 null")
    for row in logs:
        asset = row["selected_asset"]
        asset_200 = row["selected_asset_200k"]
        if asset not in ASSET_NAMES or asset_200 not in ASSET_NAMES:
            raise RuntimeError("selected_asset 超出 S/E/B")
        missing = row["momentum_window_missing"]
        if missing:
            # 仅因窗口不足为 null 不得单独判失败；这里只要求标志为真时选择是 B。
            if asset != "B":
                raise RuntimeError("窗口不足时 100k 没有选 B")
        else:
            for key in ("mom_S_63d", "mom_E_63d", "mom_B_63d"):
                if row[key] is None:
                    raise RuntimeError("窗口足够时动量为空")
        if row["momentum_window_missing_200k"]:
            if asset_200 != "B":
                raise RuntimeError("窗口不足时 200k 没有选 B")
        elif row["mom_S_63d_200k"] is None or row["mom_E_63d"] is None or row["mom_B_63d"] is None:
            raise RuntimeError("200k 窗口足够时动量为空")
    shadow_keys = (
        "shadow_stock_research_annual_return_100k",
        "shadow_stock_research_annual_return_200k",
        "shadow_stock_oos_annual_return_100k",
        "shadow_stock_oos_annual_return_200k",
        "shadow_stock_research_sharpe_100k",
        "shadow_stock_research_sharpe_200k",
        "shadow_stock_oos_sharpe_100k",
        "shadow_stock_oos_sharpe_200k",
    )
    for key in shadow_keys:
        if rotation.get(key) is None:
            raise RuntimeError(f"影子字段为空 {key}")
    names = (
        "mom63_report_research.json",
        "mom63_report_oos.json",
        "mom63_excess.json",
        "mom63_yearly_excess.json",
        "mom63_rotation_report.json",
        "mom63_execution_report.json",
        "mom63_data_report.json",
        "gate_mom63_stock_etf_bond.json",
        "run_meta.json",
    )
    for name in names:
        text = (OUT / name).read_text(encoding="utf-8")
        if OLD_DATE_RE.search(text):
            raise RuntimeError(f"{name} 含研究窗之前的日期")
    print("SELF_CHECK_OK", flush=True)


def main() -> None:
    """跑影子和两档实盘并落盘。不改规格，不搜参，不开下一包。"""
    before = snapshot_forward()
    if not before:
        raise RuntimeError("Forward 指纹为空，无法证明未改")
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    research_days = [pd.Timestamp(str(d)).normalize() for d in base.slice_days(calendar_np, RESEARCH_START, RESEARCH_END)]
    oos_days = [pd.Timestamp(str(d)).normalize() for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    if not research_days or str(research_days[0].date()) != RESEARCH_START:
        raise RuntimeError("研究窗首个交易日不是冻结起点")
    if len(research_days) < 2 or str(research_days[1].date()) != "2017-01-04":
        raise RuntimeError("首次成交日不是冻结的次日")
    if str(research_days[-1].date()) != RESEARCH_END:
        raise RuntimeError("研究窗最后一天不是冻结终点")
    if not oos_days or str(oos_days[0].date()) != OOS_START or str(oos_days[-1].date()) != OOS_END:
        raise RuntimeError("OOS 交易日边界与冻结窗口不一致")
    if len(research_days) <= MOM_WINDOW:
        raise RuntimeError("研究窗短于 63 个交易日")

    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in research_days])
    sizes = [len(members.get(np.datetime64(str(d.date())), ())) for d in research_days]
    if not sizes or min(sizes) < 100:
        raise RuntimeError("CSI300 PIT 成分日异常")
    symbols = sorted({code.lower() for day_members in members.values() for code in day_members})
    print(f"load stocks {len(symbols)}", flush=True)
    close_w, vwap_w, raw_open, raw_close, bench_full, dropped_early = _load_stocks(symbols)
    close_w = _align_frame(close_w, research_days)
    vwap_w = _align_frame(vwap_w, research_days)
    raw_open = _align_frame(raw_open, research_days)
    raw_close = _align_frame(raw_close, research_days)
    # 因子窗口只用研究窗交易日。索引 < 63 的动量另选 B，不往前补价格。
    factor = _factor_frame(close_w, vwap_w)
    bench = bench_full.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    bench = bench[~bench.index.duplicated(keep="last")]
    bench = bench.reindex(pd.DatetimeIndex(research_days))
    benchmark_missing = int((~np.isfinite(bench.to_numpy(dtype=float))).sum())
    used_2007_2016 = bool(dropped_early > 0)
    print("load etf", flush=True)
    etf, etf_meta = _load_etf()

    shadow_plans = _build_shadow_plans(research_days, factor, members)
    if not shadow_plans:
        raise RuntimeError("没有影子调仓日")
    shadow_books = {}
    for capital in CAPITALS:
        label = "100k" if int(capital) == 100_000 else "200k"
        print(f"run shadow {label}", flush=True)
        book = _run_book(capital, research_days, shadow_plans, raw_open, raw_close, etf)
        # 首日收盘仍是全现金，单位净值 = 1。绝对资产等于该档资金。
        if abs(float(book["nav"].iloc[0]) - capital) > 1e-6:
            raise RuntimeError("影子首日资产不等于该档资金")
        if book["nav"].index[0] != research_days[0]:
            raise RuntimeError("影子净值不是从研究窗首日收盘开始")
        if len(book["rebalance_rows"]) != len(shadow_plans):
            raise RuntimeError("影子调仓行数和信号日不一致")
        shadow_books[label] = book
    decisions = _build_live_decisions(
        research_days,
        factor,
        members,
        etf[ETF_CSI]["close"],
        etf[ETF_BOND]["close"],
        shadow_books["100k"]["nav"],
        shadow_books["200k"]["nav"],
    )
    if not decisions:
        raise RuntimeError("没有调仓日")
    if [dec["signal_loc"] for dec in decisions[:3]] != [0, 21, 42]:
        raise RuntimeError("前三个调仓索引不是 0/21/42")
    first = decisions[0]
    if first["selected_asset"] != "B" or first["selected_asset_200k"] != "B":
        raise RuntimeError("首个调仓日没有两档都选 B")
    if first["log"]["momentum_window_missing"] is not True:
        raise RuntimeError("首个调仓日窗口标志不是 true")
    if str(first["exec_ts"].date()) != "2017-01-04":
        raise RuntimeError("首次成交不是冻结的次日")
    plans_100 = {
        dec["exec_ts"]: {
            "signal_ts": dec["signal_ts"],
            "weights": dec["weights"],
            "scores": dec["scores"],
        }
        for dec in decisions
    }
    plans_200 = {
        dec["exec_ts"]: {
            "signal_ts": dec["signal_ts"],
            "weights": dec["weights_200k"],
            "scores": dec["scores_200k"],
        }
        for dec in decisions
    }
    logs = [dec["log"] for dec in decisions]
    oos_set = set(oos_days)
    n_reb = len(decisions)
    n_reb_oos = sum(1 for dec in decisions if dec["exec_ts"] in oos_set)
    missing_windows = sum(1 for row in logs if row["momentum_window_missing"])
    missing_windows_200 = sum(1 for row in logs if row["momentum_window_missing_200k"])
    log_ok, log_reason = _log_consistent(decisions, research_days)
    spell_100, switch_dates = _spells(decisions, "selected_asset")
    spell_200, switch_dates_200 = _spells(decisions, "selected_asset_200k")
    sel_100 = _select_counts(decisions, "selected_asset")
    sel_200 = _select_counts(decisions, "selected_asset_200k")
    diverge_count = sum(1 for dec in decisions if dec["selected_asset"] != dec["selected_asset_200k"])
    diverged = diverge_count > 0

    etf_report = {}
    coverages = []
    t1_ratios = []
    missing_all = []
    extra_all = []
    exec_days = [dec["exec_ts"] for dec in decisions]
    price_identity_ok = True
    raw_df = etf_meta["frame"]
    for code in ETF_CODES:
        panel = etf[code]
        open_c = _field_coverage(panel["open"], research_days)
        close_c = _field_coverage(panel["close"], research_days)
        vol_c = _field_coverage(panel["vol"], research_days)
        missing, extra = _calendar_align(panel["open"], research_days)
        t1 = _t1_ratio(panel, exec_days)
        key = "etf_" + code.split(".")[0]
        etf_report[key] = {
            "open_coverage": open_c,
            "close_coverage": close_c,
            "vol_coverage": vol_c,
            "t1_tradable_ratio": t1,
            "missing_calendar_days": int(missing),
            "extra_calendar_days": int(extra),
        }
        coverages.extend((open_c, close_c, vol_c))
        t1_ratios.append(t1)
        missing_all.append(missing)
        extra_all.append(extra)
        raw_sub = raw_df.loc[raw_df["ts_code"] == code, ["date", "open", "close"]].drop_duplicates("date").set_index("date").sort_index()
        for col in ("open", "close"):
            left = pd.to_numeric(raw_sub[col], errors="coerce")
            right = panel[col].reindex(left.index)
            diff = (left - right).abs().to_numpy(dtype=float)
            diff_max = float(np.nanmax(diff)) if len(diff) else float("nan")
            if not (_finite(diff_max) and diff_max < 1e-12):
                price_identity_ok = False
    divided_by_factor = False
    fields_ok = all(name in ETF_COLUMNS for name in ("ts_code", "trade_date", "open", "close", "vol"))
    e1_ok = all(_finite(v) and v >= 0.99 for v in coverages)
    e2_ok = all(v == 0 for v in missing_all) and all(v == 0 for v in extra_all)
    e3_ok = all(_finite(v) and v >= 0.99 for v in t1_ratios)
    e4_ok = bool(fields_ok and etf_meta["trade_date_yyyymmdd"] and price_identity_ok and not divided_by_factor)

    oos_day_list = [d for d in research_days if pd.Timestamp(OOS_START) <= d <= pd.Timestamp(OOS_END)]
    cov = {
        "stock_close_coverage_research": _coverage_member(close_w, research_days, members),
        "stock_close_coverage_oos": _coverage_member(close_w, oos_day_list, members),
        "stock_vwap_coverage_research": _coverage_member(vwap_w, research_days, members),
        "stock_vwap_coverage_oos": _coverage_member(vwap_w, oos_day_list, members),
        "stock_raw_open_coverage_research": _coverage_member(raw_open, research_days, members),
        "stock_raw_open_coverage_oos": _coverage_member(raw_open, oos_day_list, members),
        "stock_raw_close_coverage_research": _coverage_member(raw_close, research_days, members),
        "stock_raw_close_coverage_oos": _coverage_member(raw_close, oos_day_list, members),
        "announcement_alignment": "UNVERIFIED",
        "l2_field_count": 0,
        "unparsed_membership_lines": int(bad_lines),
        "used_2007_2016": bool(used_2007_2016),
    }

    research_report = {}
    oos_report = {}
    books = {}
    excess_by_label = {}
    yearly_by_label = {}
    yearly_n = None
    period_by_label = {}
    is_by_label = {}
    live_plans = {"100k": plans_100, "200k": plans_200}
    asset_keys = {"100k": "selected_asset", "200k": "selected_asset_200k"}
    for capital in CAPITALS:
        label = "100k" if int(capital) == 100_000 else "200k"
        print(f"run live {label}", flush=True)
        book = _run_book(capital, research_days, live_plans[label], raw_open, raw_close, etf)
        if abs(float(book["nav"].iloc[0]) - capital) > 1e-6:
            raise RuntimeError("实盘首日净值不等于期初资金")
        books[label] = book
        research_report[label] = _book_payload(book, RESEARCH_START, RESEARCH_END, n_reb)
        oos_report[label] = _book_payload(book, OOS_START, OOS_END, n_reb_oos)
        full_ex = _excess_stats(book, bench, RESEARCH_START, RESEARCH_END)
        oos_ex = _excess_stats(book, bench, OOS_START, OOS_END)
        is_ex = _excess_stats(book, bench, IS_START, IS_END)
        excess_by_label[label] = {"research": full_ex, "oos": oos_ex}
        is_by_label[label] = is_ex
        y_ex, y_n = _yearly(book["nav"], bench)
        yearly_by_label[label] = y_ex
        if yearly_n is None:
            yearly_n = y_n
        elif yearly_n != y_n:
            raise RuntimeError("两档分年交易日数不一致")
        period_by_label[label] = _period_returns(decisions, book["returns"], research_days, asset_keys[label])
        if full_ex.get("annual_return") is None or research_report[label]["total_annual_return"] is None:
            raise RuntimeError("全窗年化缺失")
        if abs(float(full_ex["annual_return"]) - float(research_report[label]["total_annual_return"])) > 1e-12:
            raise RuntimeError("超额所用组合年化与报告不一致")
        if oos_ex.get("annual_return") is None or oos_report[label]["total_annual_return"] is None:
            raise RuntimeError("OOS 年化缺失")
        if abs(float(oos_ex["annual_return"]) - float(oos_report[label]["total_annual_return"])) > 1e-12:
            raise RuntimeError("OOS 年化不一致")

    shadow_stats = {}
    for label, book in shadow_books.items():
        ann_r, sh_r = _path_ann_sharpe(book, RESEARCH_START, RESEARCH_END)
        ann_o, sh_o = _path_ann_sharpe(book, OOS_START, OOS_END)
        end_unit = float(book["nav"].iloc[-1] / book["capital"])
        shadow_stats[label] = {
            "research_annual_return": ann_r,
            "oos_annual_return": ann_o,
            "research_sharpe": sh_r,
            "oos_sharpe": sh_o,
            "end_unit_nav": end_unit,
        }
        exec_shadow = _book_exec_slice(book)
        # 影子账本若整手、费用或现金坏了，mom_S 不可用，不能当成实盘通过。
        if (
            exec_shadow["stock_lot_violations"]
            or exec_shadow["etf_lot_violations"]
            or exec_shadow["fee_missing_count"]
            or exec_shadow["negative_cash_days"]
            or exec_shadow["non_t1_open_trades"]
        ):
            raise RuntimeError(f"影子账本执行约束失败 {label}")
        if ann_r is None or ann_o is None or sh_r is None or sh_o is None:
            raise RuntimeError(f"影子年化或 Sharpe 缺失 {label}")

    ex_r_100 = excess_by_label["100k"]["research"]["annual_net_excess"]
    ex_r_200 = excess_by_label["200k"]["research"]["annual_net_excess"]
    ex_o_100 = excess_by_label["100k"]["oos"]["annual_net_excess"]
    ex_o_200 = excess_by_label["200k"]["oos"]["annual_net_excess"]
    idx_r = excess_by_label["100k"]["research"]["index_annual_return"]
    idx_o = excess_by_label["100k"]["oos"]["index_annual_return"]
    if idx_r is None or idx_o is None:
        raise RuntimeError("指数年化缺失")
    if abs(float(idx_r) - float(excess_by_label["200k"]["research"]["index_annual_return"])) > 1e-12:
        raise RuntimeError("两档研究窗指数年化不一致")
    if abs(float(idx_o) - float(excess_by_label["200k"]["oos"]["index_annual_return"])) > 1e-12:
        raise RuntimeError("两档 OOS 指数年化不一致")

    excess_payload = {
        "research_index_annual_return": idx_r,
        "research_annual_net_excess_100k": ex_r_100,
        "research_annual_net_excess_200k": ex_r_200,
        "oos_index_annual_return": idx_o,
        "oos_annual_net_excess_100k": ex_o_100,
        "oos_annual_net_excess_200k": ex_o_200,
        "daily_excess_mean_100k": excess_by_label["100k"]["research"]["daily_excess_mean"],
        "daily_excess_mean_200k": excess_by_label["200k"]["research"]["daily_excess_mean"],
        "information_ratio_100k": excess_by_label["100k"]["research"]["information_ratio"],
        "information_ratio_200k": excess_by_label["200k"]["research"]["information_ratio"],
        "excess_max_drawdown_100k": excess_by_label["100k"]["research"]["excess_max_drawdown"],
        "excess_max_drawdown_200k": excess_by_label["200k"]["research"]["excess_max_drawdown"],
        "benchmark_missing_days": int(benchmark_missing),
        "research_net_excess_gt_010_100k": bool(_gt(ex_r_100, 0.10)) if _present(ex_r_100) else None,
        "research_net_excess_gt_010_200k": bool(_gt(ex_r_200, 0.10)) if _present(ex_r_200) else None,
    }
    yearly_payload = {
        "yearly_net_excess_100k": yearly_by_label["100k"],
        "yearly_net_excess_200k": yearly_by_label["200k"],
        "yearly_n_days": yearly_n,
    }
    rotation_payload = {
        "s_periods": int(spell_100["S"]),
        "e_periods": int(spell_100["E"]),
        "b_periods": int(spell_100["B"]),
        "switch_count": int(len(switch_dates)),
        "switch_dates": switch_dates,
        "rotation_decision_log": logs,
        "s_period_return_100k": period_by_label["100k"]["S"],
        "e_period_return_100k": period_by_label["100k"]["E"],
        "b_period_return_100k": period_by_label["100k"]["B"],
        "s_period_return_200k": period_by_label["200k"]["S"],
        "e_period_return_200k": period_by_label["200k"]["E"],
        "b_period_return_200k": period_by_label["200k"]["B"],
        "shadow_stock_research_annual_return_100k": shadow_stats["100k"]["research_annual_return"],
        "shadow_stock_research_annual_return_200k": shadow_stats["200k"]["research_annual_return"],
        "shadow_stock_oos_annual_return_100k": shadow_stats["100k"]["oos_annual_return"],
        "shadow_stock_oos_annual_return_200k": shadow_stats["200k"]["oos_annual_return"],
        "shadow_stock_research_sharpe_100k": shadow_stats["100k"]["research_sharpe"],
        "shadow_stock_research_sharpe_200k": shadow_stats["200k"]["research_sharpe"],
        "shadow_stock_oos_sharpe_100k": shadow_stats["100k"]["oos_sharpe"],
        "shadow_stock_oos_sharpe_200k": shadow_stats["200k"]["oos_sharpe"],
        "shadow_end_unit_nav_100k": shadow_stats["100k"]["end_unit_nav"],
        "shadow_end_unit_nav_200k": shadow_stats["200k"]["end_unit_nav"],
        "s_select_count_100k": int(sel_100["S"]),
        "e_select_count_100k": int(sel_100["E"]),
        "b_select_count_100k": int(sel_100["B"]),
        "s_select_count_200k": int(sel_200["S"]),
        "e_select_count_200k": int(sel_200["E"]),
        "b_select_count_200k": int(sel_200["B"]),
        "selection_diverged": bool(diverged),
        "selection_diverge_count": int(diverge_count),
        "momentum_window_missing_count": int(missing_windows),
        "momentum_window_missing_count_200k": int(missing_windows_200),
    }
    # 两档选择不同时，期数和切换用 100k 字段，并另给 _200k。
    if diverged:
        rotation_payload["s_periods_200k"] = int(spell_200["S"])
        rotation_payload["e_periods_200k"] = int(spell_200["E"])
        rotation_payload["b_periods_200k"] = int(spell_200["B"])
        rotation_payload["switch_count_200k"] = int(len(switch_dates_200))
        rotation_payload["switch_dates_200k"] = switch_dates_200
    else:
        # 选择相同时期数也相同。仍然记下 200k，避免阅读时把“未写”当成缺失。
        rotation_payload["s_periods_200k"] = int(spell_200["S"])
        rotation_payload["e_periods_200k"] = int(spell_200["E"])
        rotation_payload["b_periods_200k"] = int(spell_200["B"])
        rotation_payload["switch_count_200k"] = int(len(switch_dates_200))
        rotation_payload["switch_dates_200k"] = switch_dates_200

    live_100 = _book_exec_slice(books["100k"])
    live_200 = _book_exec_slice(books["200k"])
    shadow_100 = _book_exec_slice(shadow_books["100k"])
    shadow_200 = _book_exec_slice(shadow_books["200k"])
    execution_payload = {
        "stock_lot_violations": int(live_100["stock_lot_violations"] + live_200["stock_lot_violations"]),
        "etf_lot_violations": int(live_100["etf_lot_violations"] + live_200["etf_lot_violations"]),
        "fee_missing_count": int(live_100["fee_missing_count"] + live_200["fee_missing_count"]),
        "negative_cash_days": int(live_100["negative_cash_days"] + live_200["negative_cash_days"]),
        "non_t1_open_trades": int(live_100["non_t1_open_trades"] + live_200["non_t1_open_trades"]),
        "target_untradable_count": int(live_100["target_untradable_count"] + live_200["target_untradable_count"]),
        "target_total_count": int(live_100["target_total_count"] + live_200["target_total_count"]),
        "tradable_target_ratio": None,
        "s17_rule": "两档实盘分别 target_untradable/target_total <= 0.05；顶层合计只含实盘，不含影子",
        "by_capital": {"100k": live_100, "200k": live_200},
        "shadow_not_in_live_totals": True,
        "shadow": {"100k": shadow_100, "200k": shadow_200},
        "valuation_fallback_count_100k": int(books["100k"]["fallback_count"]),
        "valuation_fallback_count_200k": int(books["200k"]["fallback_count"]),
        "valuation_fallback_sample": books["100k"]["fallback_events"] + books["200k"]["fallback_events"],
    }
    if execution_payload["target_total_count"] > 0:
        execution_payload["tradable_target_ratio"] = float(
            1.0 - execution_payload["target_untradable_count"] / execution_payload["target_total_count"]
        )
    data_payload = {
        **etf_report,
        **cov,
        "stock_rows_before_research_dropped": int(dropped_early),
        "price_identity_ok": bool(price_identity_ok),
        "divided_by_qlib_factor": False,
        "qlib_etf_features_used": False,
        "fundamentals_used": False,
        "asset_turnover_used": False,
        "etf_cross_section_ic": False,
    }

    y100 = yearly_by_label["100k"]
    y200 = yearly_by_label["200k"]
    bull_hit_years = [
        int(year)
        for year in BULL_YEARS
        if _gt(y100.get(str(year)), 0.0) and _gt(y200.get(str(year)), 0.0)
    ]
    bull_both = len(bull_hit_years)
    s5 = _ge(y100.get("2018"), -0.05) and _ge(y200.get("2018"), -0.05)
    s6 = _ge(y100.get("2022"), -0.05) and _ge(y200.get("2022"), -0.05)
    s7 = any(_gt(y100.get(str(year)), 0.0) and _gt(y200.get(str(year)), 0.0) for year in BEAR_GATE_YEARS)
    s8 = bull_both >= BULL_MIN_YEARS
    sh_r_100 = research_report["100k"]["total_sharpe"]
    sh_r_200 = research_report["200k"]["total_sharpe"]
    sh_o_100 = oos_report["100k"]["total_sharpe"]
    sh_o_200 = oos_report["200k"]["total_sharpe"]
    missing_evidence = []
    if not _complete_book(research_report):
        missing_evidence.append("research_report")
    if not _complete_book(oos_report):
        missing_evidence.append("oos_report")
    for key in EXCESS_FIELDS:
        if not _present(excess_payload.get(key)):
            missing_evidence.append(key)
    for year in YEAR_KEYS:
        if not _present(yearly_payload["yearly_net_excess_100k"].get(year)):
            missing_evidence.append(f"yearly_100k_{year}")
        if not _present(yearly_payload["yearly_net_excess_200k"].get(year)):
            missing_evidence.append(f"yearly_200k_{year}")
        if not _present(yearly_n.get(year) if yearly_n else None):
            missing_evidence.append(f"yearly_n_{year}")
    reports_ok = not missing_evidence
    ratio_100 = live_100["untradable_target_ratio"]
    ratio_200 = live_200["untradable_target_ratio"]
    combined_ratio = None
    if execution_payload["target_total_count"]:
        combined_ratio = execution_payload["target_untradable_count"] / execution_payload["target_total_count"]
    s17 = (
        ratio_100 is not None
        and ratio_200 is not None
        and ratio_100 <= 0.05
        and ratio_200 <= 0.05
    )
    s17_value = None
    if ratio_100 is not None and ratio_200 is not None and combined_ratio is not None:
        s17_value = {"100k": ratio_100, "200k": ratio_200, "combined": combined_ratio}
    s23 = (
        used_2007_2016 is False
        and data_payload["l2_field_count"] == 0
        and data_payload["fundamentals_used"] is False
        and data_payload["asset_turnover_used"] is False
        and data_payload["etf_cross_section_ic"] is False
        and divided_by_factor is False
        and "l2_" not in EXPR
        and "asset_turnover" not in EXPR
    )
    # 窗口不足导致的 null 已在 _log_consistent 里放行，不因此把 S22 打成失败。
    s22_ok = bool(log_ok)
    min_cov = float(np.min(coverages)) if coverages else None
    min_t1 = float(np.min(t1_ratios)) if t1_ratios else None
    checks = {
        "E1": _check(e1_ok, min_cov),
        "E2": _check(e2_ok, {"missing_max": int(max(missing_all) if missing_all else -1), "extra_max": int(max(extra_all) if extra_all else -1)}),
        "E3": _check(e3_ok, min_t1),
        "E4": _check(
            e4_ok,
            {
                "fields_ok": fields_ok,
                "trade_date_yyyymmdd": True,
                "divided_by_qlib_factor": False,
                "price_identity_ok": price_identity_ok,
            },
        ),
        "S1": _check(_gt(ex_r_100, 0.05), ex_r_100),
        "S2": _check(_gt(ex_r_200, 0.05), ex_r_200),
        "S3": _check(_gt(ex_o_100, 0.05), ex_o_100),
        "S4": _check(_gt(ex_o_200, 0.05), ex_o_200),
        "S5": _check(s5, {"100k": y100.get("2018"), "200k": y200.get("2018")}),
        "S6": _check(s6, {"100k": y100.get("2022"), "200k": y200.get("2022")}),
        "S7": _check(
            s7,
            {
                "2018": {"100k": y100.get("2018"), "200k": y200.get("2018")},
                "2022": {"100k": y100.get("2022"), "200k": y200.get("2022")},
            },
        ),
        "S8": _check(s8, bull_both),
        "S9": _check(_ge(sh_r_100, 0.20), sh_r_100),
        "S10": _check(_ge(sh_r_200, 0.20), sh_r_200),
        "S11": _check(_ge(sh_o_100, 0.20), sh_o_100),
        "S12": _check(_ge(sh_o_200, 0.20), sh_o_200),
        "S13": _check(
            execution_payload["stock_lot_violations"] + execution_payload["etf_lot_violations"] == 0,
            {"stock": execution_payload["stock_lot_violations"], "etf": execution_payload["etf_lot_violations"]},
        ),
        "S14": _check(execution_payload["fee_missing_count"] == 0, execution_payload["fee_missing_count"]),
        "S15": _check(execution_payload["negative_cash_days"] == 0, execution_payload["negative_cash_days"]),
        "S16": _check(execution_payload["non_t1_open_trades"] == 0, execution_payload["non_t1_open_trades"]),
        "S17": _check(s17, s17_value),
        "S18": _check(benchmark_missing == 0, benchmark_missing),
        "S19": _check(n_reb >= 100, n_reb),
        "S20": _check(n_reb_oos >= 40, n_reb_oos),
        # 缺报告字段时实测值写成不可验证，检查号进入 veto。明细留在 run_meta。
        "S21": _check(reports_ok, "complete" if reports_ok else None),
        "S22": _check(
            s22_ok,
            {
                "consistent": log_ok,
                "detail": log_reason,
                "n_logs": len(logs),
                "window_missing_null_mom": int(missing_windows),
                "selection_diverged": bool(diverged),
            },
        ),
        "S23": _check(
            s23,
            {
                "used_2007_2016": bool(used_2007_2016),
                "l2_field_count": 0,
                "fundamentals_used": False,
                "asset_turnover_used": False,
                "etf_cross_section_ic": False,
            },
        ),
    }
    after = snapshot_forward()
    forward_unchanged = bool(before) and before == after
    veto = [key for key in CHECK_ORDER if not checks[key]["pass"]]
    if not forward_unchanged:
        veto.append("FORWARD_CHANGED")
    gate = {
        "gate": GATE_NAME,
        "status": "FAIL" if veto else "PASS",
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "checks": checks,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_unchanged,
        "used_2007_2016": bool(used_2007_2016),
    }
    script_path = str(Path(__file__).resolve())
    run_meta = {
        "script": script_path,
        "command": f"/Users/900game/Desktop/ai/qlib/.venv/bin/python {script_path}",
        "package": PACKAGE,
        "research_window": f"{RESEARCH_START}~{RESEARCH_END}",
        "is_window": f"{IS_START}~{IS_END}",
        "oos_window": f"{OOS_START}~{OOS_END}",
        "expression": EXPR,
        "mom_window": MOM_WINDOW,
        "no_momentum_threshold": True,
        "tie_priority": "B>E>S",
        "etf_csi": ETF_CSI,
        "etf_bond": ETF_BOND,
        "stock_weight": STOCK_WEIGHT,
        "etf_weight_when_selected": 1.0,
        "topk": TOPK,
        "step": STEP,
        "min_valid_dev": MIN_VALID_DEV,
        "factor_window": FACTOR_WINDOW,
        "lot": LOT,
        "capitals": [100000, 200000],
        "shadow_books": [100000, 200000],
        "commission_rate": COMMISSION_RATE,
        "min_commission": MIN_COMMISSION,
        "stock_stamp_before_20230828": 0.001,
        "stock_stamp_after_20230828": 0.0005,
        "etf_stamp": 0.0,
        "slippage": 0.0,
        "load_start": LOAD_START,
        "s8_min_bull_years": BULL_MIN_YEARS,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_unchanged,
        "forward_file_count": len(before),
        "used_2007_2016": bool(used_2007_2016),
        "stock_rows_before_research_dropped": int(dropped_early),
        "no_search": True,
        "lean_used": False,
        "announcement_alignment": "UNVERIFIED",
        "shadow_excluded_from_live_pnl": True,
        "momentum_uses_research_window_only": True,
        "missing_evidence": missing_evidence,
    }
    context = {
        "gate": gate,
        "yearly_100": y100,
        "yearly_200": y200,
        "yearly_n": yearly_n,
        "ex_r_100": ex_r_100,
        "ex_r_200": ex_r_200,
        "ex_o_100": ex_o_100,
        "ex_o_200": ex_o_200,
        "gt10_100": excess_payload["research_net_excess_gt_010_100k"],
        "gt10_200": excess_payload["research_net_excess_gt_010_200k"],
        "oos_gt10_100": bool(_gt(ex_o_100, 0.10)),
        "oos_gt10_200": bool(_gt(ex_o_200, 0.10)),
        "fallback_100": int(books["100k"]["fallback_count"]),
        "fallback_200": int(books["200k"]["fallback_count"]),
        "sh_r_100": sh_r_100,
        "sh_r_200": sh_r_200,
        "sh_o_100": sh_o_100,
        "sh_o_200": sh_o_200,
        "idx_r": idx_r,
        "idx_o": idx_o,
        "ir_100": excess_payload["information_ratio_100k"],
        "ir_200": excess_payload["information_ratio_200k"],
        "exmean_100": excess_payload["daily_excess_mean_100k"],
        "exmean_200": excess_payload["daily_excess_mean_200k"],
        "exmdd_100": excess_payload["excess_max_drawdown_100k"],
        "exmdd_200": excess_payload["excess_max_drawdown_200k"],
        "mdd_r_100": research_report["100k"]["total_account_max_drawdown"],
        "mdd_r_200": research_report["200k"]["total_account_max_drawdown"],
        "mdd_o_100": oos_report["100k"]["total_account_max_drawdown"],
        "mdd_o_200": oos_report["200k"]["total_account_max_drawdown"],
        "bull_both": bull_both,
        "bull_hit_years": bull_hit_years,
        "sel_100": sel_100,
        "sel_200": sel_200,
        "spell_100": spell_100,
        "spell_200": spell_200,
        "switch_count": len(switch_dates),
        "switch_count_200": len(switch_dates_200),
        "diverged": diverged,
        "diverge_count": diverge_count,
        "n_reb": n_reb,
        "n_reb_oos": n_reb_oos,
        "missing_windows": missing_windows,
        "missing_windows_200": missing_windows_200,
        "shadow_ann_r_100": shadow_stats["100k"]["research_annual_return"],
        "shadow_ann_r_200": shadow_stats["200k"]["research_annual_return"],
        "shadow_ann_o_100": shadow_stats["100k"]["oos_annual_return"],
        "shadow_ann_o_200": shadow_stats["200k"]["oos_annual_return"],
        "shadow_sh_r_100": shadow_stats["100k"]["research_sharpe"],
        "shadow_sh_r_200": shadow_stats["200k"]["research_sharpe"],
        "shadow_sh_o_100": shadow_stats["100k"]["oos_sharpe"],
        "shadow_sh_o_200": shadow_stats["200k"]["oos_sharpe"],
        "shadow_nav_100": shadow_stats["100k"]["end_unit_nav"],
        "shadow_nav_200": shadow_stats["200k"]["end_unit_nav"],
        "is_100": is_by_label["100k"]["annual_net_excess"],
        "is_200": is_by_label["200k"]["annual_net_excess"],
        "is_sh_100": is_by_label["100k"]["sharpe"],
        "is_sh_200": is_by_label["200k"]["sharpe"],
        "ret_s_100": period_by_label["100k"]["S"],
        "ret_s_200": period_by_label["200k"]["S"],
        "ret_e_100": period_by_label["100k"]["E"],
        "ret_e_200": period_by_label["200k"]["E"],
        "ret_b_100": period_by_label["100k"]["B"],
        "ret_b_200": period_by_label["200k"]["B"],
        "turn_r_100": research_report["100k"]["total_annual_turnover"],
        "turn_r_200": research_report["200k"]["total_annual_turnover"],
        "turn_o_100": oos_report["100k"]["total_annual_turnover"],
        "turn_o_200": oos_report["200k"]["total_annual_turnover"],
        "comm_s_100": research_report["100k"]["stock_commission"],
        "comm_s_200": research_report["200k"]["stock_commission"],
        "comm_e_100": research_report["100k"]["etf_commission"],
        "comm_e_200": research_report["200k"]["etf_commission"],
        "stamp_100": research_report["100k"]["stock_stamp_tax"],
        "stamp_200": research_report["200k"]["stock_stamp_tax"],
        "cash_100": research_report["100k"]["total_cash_ratio_avg"],
        "cash_200": research_report["200k"]["total_cash_ratio_avg"],
        "floor_100": research_report["100k"]["total_lot_floor_count"],
        "floor_200": research_report["200k"]["total_lot_floor_count"],
        "final_100": research_report["100k"]["final_total_asset"],
        "final_200": research_report["200k"]["final_total_asset"],
        "s17_100": ratio_100,
        "s17_200": ratio_200,
        "s17_combined": combined_ratio,
        "cov": cov,
        "forward_unchanged": forward_unchanged,
    }
    _write("mom63_report_research.json", research_report)
    _write("mom63_report_oos.json", oos_report)
    _write("mom63_excess.json", excess_payload)
    _write("mom63_yearly_excess.json", yearly_payload)
    _write("mom63_rotation_report.json", rotation_payload)
    _write("mom63_execution_report.json", execution_payload)
    _write("mom63_data_report.json", data_payload)
    _write("run_meta.json", run_meta)
    _write("gate_mom63_stock_etf_bond.json", gate)
    (OUT / "REPORT.md").write_text(_build_report(context), encoding="utf-8")
    _self_check(len(research_days), len(oos_days))
    # 落盘后再对一次 Forward，避免写报告的过程中被别的进程改过却没记上。
    after_write = snapshot_forward()
    if after_write != before:
        raise RuntimeError("写盘后 Forward 指纹变化")
    print(
        json.dumps(
            {
                "status": gate["status"],
                "veto_reasons": gate["veto_reasons"],
                "research_excess": [ex_r_100, ex_r_200],
                "oos_excess": [ex_o_100, ex_o_200],
                "sharpe_research": [sh_r_100, sh_r_200],
                "sharpe_oos": [sh_o_100, sh_o_200],
                "bull_both": bull_both,
                "bull_hit_years": bull_hit_years,
                "y2018": [y100.get("2018"), y200.get("2018")],
                "y2022": [y100.get("2022"), y200.get("2022")],
                "select_100k": sel_100,
                "select_200k": sel_200,
                "spells_100k": spell_100,
                "spells_200k": spell_200,
                "switch": [len(switch_dates), len(switch_dates_200)],
                "missing_windows": [missing_windows, missing_windows_200],
                "shadow_research_annual": [
                    shadow_stats["100k"]["research_annual_return"],
                    shadow_stats["200k"]["research_annual_return"],
                ],
                "gt010": [
                    excess_payload["research_net_excess_gt_010_100k"],
                    excess_payload["research_net_excess_gt_010_200k"],
                ],
                "diverged": diverged,
                "diverge_count": diverge_count,
                "n_reb": [n_reb, n_reb_oos],
                "forward_unchanged": forward_unchanged,
                "used_2007_2016": bool(used_2007_2016),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        _fail_gate(traceback.format_exc().splitlines()[-1][:500])
        raise
