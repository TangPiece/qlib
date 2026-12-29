#!/usr/bin/env python3
"""ETF_MOM126_STOCK20_CSI300_2017_2026_01：126 日 ETF 动量 + 股票 20%。

规则写死，禁止搜参：
- 五只 ETF 前复权 close 的 126 个交易日动量，最高且 >0 才风险开启
- 风险开启：胜出 ETF 80% + CSI300 Top10 各 2%（可不足 10 只，现金不补）
- 否则防御：100% 511010.SH，不持股票、不持其他 ETF
- 股票因子 F = -Mean(Abs(close/vwap-1), 21)，窗口内有效偏离少于 15 则分数为空
- 调仓索引 0,21,42,...；T 收盘出信号，T+1 开盘成交
Paper=NO；Live=NO；不改 EP Forward，不在 ETF 上算截面 IC。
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

PACKAGE = "ETF_MOM126_STOCK20_CSI300_2017_2026_01"
GATE_NAME = "ETF_MOM126_STOCK20_CSI300_2017_2026"
RESEARCH_START, RESEARCH_END = "2017-01-03", "2026-12-11"
IS_START, IS_END = "2017-01-03", "2021-12-31"
OOS_START, OOS_END = "2022-01-04", "2026-12-11"
# 股票和指数只从研究窗首日读。ETF 另有一段回看，见 ETF_LOOKBACK_START_YYYYMMDD。
LOAD_START = RESEARCH_START
# 126 根交易日大约落到 2016 年中。从 2016-01-01 起读，才能覆盖首个调仓日；不读 2010–2015。
# 这段价格只参与 mom_126，不写成 2007–2016 组合收益。
ETF_LOOKBACK_START_YYYYMMDD = "20160101"
RESEARCH_END_YYYYMMDD = "20261211"
CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
STEP = 21
LOT = 100
FACTOR_WINDOW = 21
# 冻结：21 日窗口里有效偏离少于 15 才让因子为空，不是必须凑满 21 个。
MIN_VALID_DEV = 15
MOM_WINDOW = 126
# 动量阈值写死为 0。最高动量 <=0 与全部非有效都走防御。
MOM_THRESHOLD = 0.0
STOCK_WEIGHT = 0.02
ETF_RISK_WEIGHT = 0.80
ETF_DEF_WEIGHT = 1.0
ETF_CODES = ("510300.SH", "510500.SH", "510880.SH", "518880.SH", "511010.SH")
ETF_BOND = "511010.SH"
MOM_KEYS = {
    "510300.SH": "mom_126_510300",
    "510500.SH": "mom_126_510500",
    "510880.SH": "mom_126_510880",
    "518880.SH": "mom_126_518880",
    "511010.SH": "mom_126_511010",
}
VALID_KEYS = {
    "510300.SH": "mom_valid_510300",
    "510500.SH": "mom_valid_510500",
    "510880.SH": "mom_valid_510880",
    "518880.SH": "mom_valid_518880",
    "511010.SH": "mom_valid_511010",
}
BULL_YEARS = (2017, 2019, 2020, 2024, 2025)
BEAR_GATE_YEARS = (2018, 2022)
YEAR_KEYS = [str(y) for y in range(2017, 2027)]
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
ETF_PARQUET_PATHS = (
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"),
)
# 不读 adj_factor，避免把前复权价再除一次。
ETF_COLUMNS = ("ts_code", "trade_date", "open", "close", "vol")
COMMISSION_RATE = 0.0005
MIN_COMMISSION = 5.0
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
# 只读指纹。脚本不写这些目录。
FORWARD_ROOTS = (
    Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output"),
)
# 只拦日期和年份键。资产金额里碰巧出现的数字串不是 2007–2016 组合净值。
OLD_DATE_RE = re.compile(
    r"20(?:0[7-9]|1[0-6])-\d{2}-\d{2}|\"20(?:0[7-9]|1[0-6])\d{4}\"|\"(?:200[7-9]|201[0-6])\"\s*:"
)
EXPR = "-1*Mean(Abs($close/$vwap-1),21)"


def _jsonable(value):
    """把 numpy / NaN 收成 JSON 值。NaN 变成 null，调用方再检查必填字段不得为 null。"""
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
    """只写本包输出目录。"""
    OUT.mkdir(parents=True, exist_ok=True)
    text = json.dumps(_jsonable(payload), ensure_ascii=False, indent=2)
    if OLD_DATE_RE.search(text):
        raise RuntimeError(f"{name} 含 2007–2016 日期，拒绝落盘")
    (OUT / name).write_text(text, encoding="utf-8")


def _sha256(path: Path) -> str:
    """分块哈希，用来确认 Forward 文件内容没有被本脚本改写。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _forward_dirs() -> List[Path]:
    """EP Forward 与全部 FORWARD_OBSERVE_*。只列目录，不创建。"""
    found: List[Path] = []
    for root in FORWARD_ROOTS:
        if not root.exists():
            continue
        if root.name.startswith("FORWARD") or root.name.startswith("EP_"):
            found.append(root)
            continue
        found.extend(sorted(p for p in root.glob("FORWARD_OBSERVE_*") if p.is_dir()))
    # 去重并保持稳定顺序
    uniq = []
    seen = set()
    for path in found:
        key = str(path.resolve())
        if key not in seen:
            seen.add(key)
            uniq.append(path)
    return uniq


def snapshot_forward() -> Dict[str, str]:
    """读取 Forward / FORWARD_OBSERVE 的内容指纹。空结果视为不可验证。"""
    snaps: Dict[str, str] = {}
    for root in _forward_dirs():
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            snaps[str(path)] = _sha256(path)
    return snaps


def _finite(value: float) -> bool:
    """有限数。用于价格和收益，无穷大不当成可交易或可排名。"""
    return bool(np.isfinite(value))


def _price_at(wide: pd.DataFrame, ts: pd.Timestamp, code: str) -> float:
    """宽表取一只股票当天的值。缺失返回 NaN，不拿别的股票填。"""
    col = code.lower()
    if ts not in wide.index or col not in wide.columns:
        return float("nan")
    try:
        return float(wide.at[ts, col])
    except (TypeError, ValueError, KeyError):
        return float("nan")


def _series_at(series: pd.Series, ts: pd.Timestamp) -> float:
    """ETF 序列取值。没有这一天就返回 NaN。"""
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
    """丢掉研究窗起点之前的股票/指数行。这些行不参与因子和净值。"""
    frame = frame.copy()
    frame.index = pd.to_datetime(frame.index).normalize()
    early = frame.index < pd.Timestamp(LOAD_START)
    dropped = int(early.sum())
    if early.any():
        frame = frame.loc[~early]
    return frame.sort_index(), dropped


def _load_stocks(symbols: Sequence[str]) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.Series, int]:
    """拉 CSI300 股票的 open/close/factor/vwap，并构造 F 与原始成交价。

    起点是 2017-01-03。因子不用研究窗之前的行情。
    dev 在 close 或 vwap 无效、或 vwap<=0 时为空。
    21 日均值至少要 15 个有效 dev，否则 F 为空。高分做多，所以取负号。
    raw_open/raw_close = 价格 / $factor；factor 非有限或 <=0 则成交价为空。
    返回 close、vwap、factor、raw_open、raw_close、指数收盘、被丢弃的过早行数。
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

    close_arr = close_w.to_numpy(dtype=float)
    vwap_arr = vwap_w.to_numpy(dtype=float)
    bad = (~np.isfinite(close_arr)) | (~np.isfinite(vwap_arr)) | (vwap_arr <= 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        dev = np.abs(close_arr / vwap_arr - 1.0)
    dev = np.where(bad, np.nan, dev)
    factor = -1.0 * pd.DataFrame(dev, index=close_w.index, columns=close_w.columns).rolling(
        FACTOR_WINDOW, min_periods=MIN_VALID_DEV
    ).mean()

    factor_arr = factor_w.to_numpy(dtype=float)
    good = np.isfinite(factor_arr) & (factor_arr > 0)
    good_df = pd.DataFrame(good, index=factor_w.index, columns=factor_w.columns)
    raw_open = (open_w / factor_w).where(good_df.reindex(index=open_w.index, columns=open_w.columns).fillna(False))
    raw_close = (close_w / factor_w).where(good_df.reindex(index=close_w.index, columns=close_w.columns).fillna(False))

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
    return close_w, vwap_w, factor, raw_open, raw_close, bench_series, dropped


def _load_etf() -> Tuple[Dict[str, Dict[str, pd.Series]], Dict[str, pd.Series], dict]:
    """读取五只 ETF 的前复权 open/close/vol。

    研究窗之前、2016-01-01 之后的 close 只放进动量序列。
    成交面板裁到研究窗，避免把回看日期当成额外交易日。
    返回 (成交面板, 动量 close, 审计信息)。
    """
    frames = []
    row_counts = {}
    for path in ETF_PARQUET_PATHS:
        table = pq.read_table(
            path,
            columns=list(ETF_COLUMNS),
            filters=[
                ("ts_code", "in", list(ETF_CODES)),
                ("trade_date", ">=", ETF_LOOKBACK_START_YYYYMMDD),
                ("trade_date", "<=", RESEARCH_END_YYYYMMDD),
            ],
        )
        part = table.to_pandas()
        row_counts[path.name] = int(len(part))
        frames.append(part)
    df = pd.concat(frames, ignore_index=True)
    if (df["trade_date"].astype(str) < ETF_LOOKBACK_START_YYYYMMDD).any():
        raise RuntimeError("ETF 过滤失败，读到了回看起点之前的行")
    dates = df["trade_date"].astype(str)
    if not bool(dates.str.fullmatch(r"\d{8}").all()):
        raise RuntimeError("ETF trade_date 不是 YYYYMMDD")
    df["date"] = pd.to_datetime(dates, format="%Y%m%d").dt.normalize()
    duplicate_rows = int(df.duplicated(["ts_code", "date"]).sum())
    if duplicate_rows:
        df = df.drop_duplicates(["ts_code", "date"], keep="last")
    research_start = pd.Timestamp(RESEARCH_START)
    research_end = pd.Timestamp(RESEARCH_END)
    trade_panels: Dict[str, Dict[str, pd.Series]] = {}
    mom_close: Dict[str, pd.Series] = {}
    for code in ETF_CODES:
        sub = df.loc[df["ts_code"] == code].set_index("date").sort_index()
        for col in ("open", "close", "vol"):
            sub[col] = pd.to_numeric(sub[col], errors="coerce")
        mom_close[code] = sub["close"].copy()
        # 成交和覆盖率只看研究窗。回看 bar 留在 mom_close。
        view = sub.loc[(sub.index >= research_start) & (sub.index <= research_end)]
        trade_panels[code] = {
            "open": view["open"].copy(),
            "close": view["close"].copy(),
            "vol": view["vol"].copy(),
        }
    meta = {
        "row_counts_by_file": row_counts,
        "duplicate_rows": duplicate_rows,
        "columns_read": list(ETF_COLUMNS),
        "trade_date_yyyymmdd": True,
    }
    return trade_panels, mom_close, meta


def _field_coverage(series: pd.Series, days: Sequence[pd.Timestamp]) -> float:
    """研究窗交易日上该字段的有限值比例。缺日留在分母里，记为未覆盖。"""
    aligned = series.reindex(list(days))
    values = pd.to_numeric(aligned, errors="coerce").to_numpy(dtype=float)
    if len(values) == 0:
        return float("nan")
    return float(np.isfinite(values).mean())


def _calendar_align(series: pd.Series, days: Sequence[pd.Timestamp]) -> Tuple[int, int]:
    """只比较研究窗内的日期。窗前的动量回看日不算 extra。"""
    start = pd.Timestamp(RESEARCH_START)
    end = pd.Timestamp(RESEARCH_END)
    have = {pd.Timestamp(ts).normalize() for ts in series.index if start <= pd.Timestamp(ts).normalize() <= end}
    need = {pd.Timestamp(ts).normalize() for ts in days}
    return len(need - have), len(have - need)


def _t1_ratio(panel: Dict[str, pd.Series], exec_days: Sequence[pd.Timestamp]) -> float:
    """T+1 可成交：open、close、vol 都为正。分母是成交日，不是自然日。"""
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
    """成分股覆盖率 = 有效观测数 / 成分股日次数。缺失列算未覆盖，不从分母剔除。"""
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


def _top_stocks(
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
    ts: pd.Timestamp,
) -> List[Tuple[str, float]]:
    """T 日收盘后的 Top10。分数高的在前；并列时小写代码字典序升序。

    可投票不足 10 只就全取，调用方不把权重摊给其他股票。
    """
    rows: List[Tuple[str, float]] = []
    for code in _members_lower(members, ts):
        value = _price_at(factor, ts, code)
        if _finite(value):
            rows.append((code, float(value)))
    rows.sort(key=lambda item: (-item[1], item[0]))
    return rows[:TOPK]


def _signal_indices(calendar: Sequence[pd.Timestamp]) -> List[int]:
    """研究窗下标 0,21,42,... 里还能找到 T+1 的信号日。越窗的不成交。"""
    out = []
    n = len(calendar)
    for idx in range(0, n, STEP):
        if idx + 1 < n:
            out.append(idx)
    return out


def _mom_one(close: pd.Series, day_t: pd.Timestamp, day_lag: pd.Timestamp) -> Optional[float]:
    """一只 ETF 的 126 日动量。任一端价格非有限或 <=0 则非有效，返回 None。

    <=0 不当成可比较的涨跌：除零会变成无穷，负价格没有可交易含义。
    """
    px_t = _series_at(close, day_t)
    px_0 = _series_at(close, day_lag)
    if not (_finite(px_t) and px_t > 0 and _finite(px_0) and px_0 > 0):
        return None
    mom = float(px_t / px_0 - 1.0)
    if not _finite(mom):
        return None
    return mom


def _decide(
    calendar: Sequence[pd.Timestamp],
    pre_dates: Sequence[pd.Timestamp],
    mom_close: Dict[str, pd.Series],
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
) -> List[dict]:
    """每个信号日决定下一持仓期。

    交易日序列 = 研究窗前的共同 ETF 交易日 + 研究窗 Qlib 交易日。
    T-126 是这条序列上往前数 126 根，不是自然日减 126。
    历史不足 126 根：防御，regime_window_missing=true，五只动量都标非有效。
    有效动量里最高者 >0：风险开启，该 ETF 80%，股票各 2%。
    最高 <=0 或没有有效动量：防御，只持有 511010。
    """
    extended = list(pre_dates) + list(calendar)
    decisions = []
    for loc in _signal_indices(calendar):
        signal = calendar[loc]
        exec_day = calendar[loc + 1]
        pos = len(pre_dates) + loc
        window_missing = pos < MOM_WINDOW
        moms: Dict[str, Optional[float]] = {}
        if window_missing:
            for code in ETF_CODES:
                moms[code] = None
            top_code = None
            top_mom = None
            state = "defensive"
        else:
            day_lag = extended[pos - MOM_WINDOW]
            for code in ETF_CODES:
                moms[code] = _mom_one(mom_close[code], signal, day_lag)
            valid = [(code, mom) for code, mom in moms.items() if mom is not None]
            valid.sort(key=lambda item: (-item[1], item[0]))
            if not valid or not (valid[0][1] > MOM_THRESHOLD):
                state = "defensive"
                top_code = valid[0][0] if valid else None
                top_mom = valid[0][1] if valid else None
            else:
                state = "risk_on"
                top_code, top_mom = valid[0]
        weights: Dict[str, float] = {}
        scores: Dict[str, float] = {}
        stock_codes: List[str] = []
        if state == "risk_on":
            # 股票和胜出 ETF 同一天调。不足 10 只时剩余权重留现金。
            top = _top_stocks(factor, members, signal)
            for code, score in top:
                weights[code] = STOCK_WEIGHT
                scores[code] = float(score)
                stock_codes.append(code)
            weights[str(top_code)] = ETF_RISK_WEIGHT
        else:
            # 防御不持股票，也不把仓位改到动量最高的那只风险 ETF。
            weights[ETF_BOND] = ETF_DEF_WEIGHT
        if state == "defensive":
            if list(weights.keys()) != [ETF_BOND] or abs(weights[ETF_BOND] - 1.0) > 1e-12:
                raise RuntimeError("防御权重不是 100% 511010")
        else:
            if abs(weights.get(str(top_code), 0.0) - ETF_RISK_WEIGHT) > 1e-12:
                raise RuntimeError("风险开启 ETF 权重不是 80%")
            stock_w = {k: v for k, v in weights.items() if k not in ETF_CODES}
            if len(stock_w) > TOPK or any(abs(v - STOCK_WEIGHT) > 1e-12 for v in stock_w.values()):
                raise RuntimeError("股票权重偏离每只 2%")
            for code in ETF_CODES:
                if code != top_code and code in weights:
                    raise RuntimeError("风险开启持有了第二只 ETF")
        log = {
            "trade_date": str(signal.date()),
            "exec_date": str(exec_day.date()),
            "bars_before_signal": int(pos),
            "selected_state": state,
            "regime_window_missing": bool(window_missing),
            "top_etf": top_code,
            "top_mom": top_mom,
            "n_stocks": int(len(stock_codes)),
            "stock_codes": list(stock_codes),
        }
        for code in ETF_CODES:
            mom = moms[code]
            log[MOM_KEYS[code]] = mom
            log[VALID_KEYS[code]] = mom is not None
        decisions.append(
            {
                "signal_ts": signal,
                "exec_ts": exec_day,
                "signal_loc": int(loc),
                "weights": weights,
                "scores": scores,
                "log": log,
            }
        )
    return decisions


def _etf_cost(notional: float) -> Tuple[float, float, float]:
    """ETF 单边费用。佣金 5bp 且不低于 5 元，印花税固定 0，滑点 0。

    买卖同一公式。印花税必须是 0，不能复用股票卖出印花税。
    """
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
    """跑一档资金。只在计划里的 T+1 开盘成交：先卖后买。

    调仓前权益 = 现金 + 可交易持仓×T+1 开盘 + 不可交易持仓×T 日最近收盘。
    目标股数 = floor(权益×权重 / (开盘价×100)) × 100。整手为 0 则记 lot_floor，现金留下。
    返回净值、日收益，以及按成交日切开的费用和违规计数。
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
    cash_constrained = 0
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
        """缺失行情用了回退价时记一笔，避免静默把持仓估成 0 或估成旧价而不留痕。"""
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
                    # last_close 存的是单价，要乘持仓股数，不能把单价当成市值。
                    invested += sh * last_close[code]
                    remember_fallback(ts, code, "eod_last_close")
                else:
                    op = px_open(ts, code)
                    if _finite(op) and op > 0:
                        last_close[code] = op
                        invested += sh * op
                        remember_fallback(ts, code, "eod_open_proxy")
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

    for i, ts in enumerate(calendar):
        plan = plans.get(ts)
        day_stock_lot = 0
        day_etf_lot = 0
        day_fee_missing_before = fee_missing
        day_lot_floor = 0
        day_untradable = 0
        day_target_untradable = 0
        day_target_total = 0
        day_one_way = 0.0
        day_stock_comm_before = stock_commission
        day_etf_comm_before = etf_commission
        day_stamp_before = stock_stamp
        if plan is not None:
            if i == 0:
                # 研究窗第 0 天只能出信号，不能成交。计划不应落在这一天。
                non_t1 += 1
            signal_day = plan["signal_ts"]
            if i == 0 or calendar[i - 1] != signal_day:
                non_t1 += 1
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
                    # 一手都买不起。权重不转移，目标股数就是 0。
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
            # 先卖：退出和减仓都在买之前完成，否则现金不够会把目标买少。
            for code in sorted(target_shares):
                cur = int(shares.get(code, 0))
                tgt = int(target_shares[code])
                if cur <= tgt:
                    continue
                sell_sh = ((cur - tgt) // LOT) * LOT
                if (cur - tgt) % LOT != 0:
                    if is_etf(code):
                        day_etf_lot += 1
                        etf_lot += 1
                    else:
                        day_stock_lot += 1
                        stock_lot += 1
                if sell_sh <= 0:
                    continue
                ok, op = tradable(ts, code)
                if not ok:
                    day_untradable += 1
                    untradable_count += 1
                    continue
                if sell_sh % LOT != 0:
                    if is_etf(code):
                        day_etf_lot += 1
                        etf_lot += 1
                    else:
                        day_stock_lot += 1
                        stock_lot += 1
                notional = sell_sh * op
                total = apply_fee(ts, code, "sell", notional)
                cash += notional - total
                sell_notional += notional
                shares[code] = cur - sell_sh
                if shares[code] <= 0:
                    shares.pop(code, None)

            def buy_key(code: str) -> Tuple[float, float, str]:
                # 权重大的先买，避免 80% 的 ETF 被小股票佣金挤掉。同分再按代码升序。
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
                    if need > 0:
                        cash_constrained += 1
                    continue
                if buy < need:
                    cash_constrained += 1
                if buy % LOT != 0:
                    if is_etf(code):
                        day_etf_lot += 1
                        etf_lot += 1
                    else:
                        day_stock_lot += 1
                        stock_lot += 1
                notional = buy * op
                total = apply_fee(ts, code, "buy", notional)
                cash -= notional + total
                buy_notional += notional
                shares[code] = cur + buy
            if equity > 0:
                day_one_way = (buy_notional + sell_notional) / (2.0 * equity)
            rebalance_rows[ts] = {
                "stock_commission": stock_commission - day_stock_comm_before,
                "etf_commission": etf_commission - day_etf_comm_before,
                "stock_stamp_tax": stock_stamp - day_stamp_before,
                "lot_floor": day_lot_floor,
                "untradable": day_untradable,
                "target_untradable": day_target_untradable,
                "target_total": day_target_total,
                "one_way": day_one_way,
                "stock_lot": day_stock_lot,
                "etf_lot": day_etf_lot,
                "fee_missing": fee_missing - day_fee_missing_before,
            }
        equity_close = mark_equity(ts, False, None)
        day_neg = cash < -0.01
        if day_neg:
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
        "cash_constrained_buy_count": int(cash_constrained),
        "stock_commission": float(stock_commission),
        "etf_commission": float(etf_commission),
        "stock_stamp_tax": float(stock_stamp),
        "fallback_events": fallback_events,
        "fallback_count": int(fallback_count),
    }


def _ann_return(start_nav: float, end_nav: float, n: int) -> Optional[float]:
    """复利年化 (期末/期初)^(252/日收益数)-1。期初或期末不是正数则空。"""
    if n <= 0 or not (_finite(start_nav) and _finite(end_nav) and start_nav > 0 and end_nav > 0):
        return None
    return float((end_nav / start_nav) ** (252.0 / n) - 1.0)


def _sharpe(rets: pd.Series) -> Optional[float]:
    """rf=0 的 Sharpe。标准差用样本标准差 ddof=1。"""
    if len(rets) < 2:
        return None
    std = float(rets.std(ddof=1))
    if not (std > 0 and _finite(std)):
        return None
    return float(rets.mean() / std * np.sqrt(252.0))


def _mdd(path: pd.Series) -> Optional[float]:
    """账户最大回撤 min(NAV_t / 截止 t 的最高净值 - 1)。"""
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
    loc = int(nav.index.get_loc(first))
    if isinstance(loc, slice) or not isinstance(loc, (int, np.integer)):
        raise RuntimeError("净值索引无法唯一定位")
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
    """指数用和组合相同的复利年化，不走日超额再复利。"""
    if start_day not in bench.index or end_day not in bench.index:
        return None
    b0 = float(bench.loc[start_day])
    b1 = float(bench.loc[end_day])
    return _ann_return(b0, b1, n)


def _book_payload(
    book: dict,
    bench: pd.Series,
    start: str,
    end: str,
    n_rebalance: int,
) -> dict:
    """组装一档、一个窗口的报告字段。日收益全量写入，不截断。"""
    bounds = _window_bounds(book["nav"], book["returns"], start, end)
    if bounds is None:
        raise RuntimeError(f"窗口没有日收益 {start} {end}")
    rets = bounds["returns"]
    start_day = bounds["start_day"]
    end_day = bounds["end_day"]
    # 现金占比按窗口内每个日终计算。期初前一天不属于这个窗口。
    mask_days = (book["cash_ratio"].index >= pd.Timestamp(start)) & (book["cash_ratio"].index <= pd.Timestamp(end))
    cash_avg = float(book["cash_ratio"].loc[mask_days].mean()) if int(mask_days.sum()) else None
    # 成交日必须落在窗口内。年化用的期初日前一天不是调仓日。
    rows = [row for ts, row in book["rebalance_rows"].items() if pd.Timestamp(start) <= ts <= pd.Timestamp(end)]
    one_way = float(sum(float(row["one_way"]) for row in rows))
    neg = sum(1 for ts in book["neg_days"] if pd.Timestamp(start) <= ts <= pd.Timestamp(end))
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
    if neg != sum(1 for ts in book["neg_days"] if pd.Timestamp(start) <= ts <= pd.Timestamp(end)):
        raise RuntimeError("负现金计数不一致")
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
    excess_mean = float(excess.mean()) if len(excess) else None
    info = _sharpe(excess) if excess_mean is not None else None
    # 超额净值从 1 起乘。把起点放进路径，回撤才能相对持有期起点计算。
    if len(excess) and bool(np.isfinite(excess.to_numpy(dtype=float)).all()):
        growth = np.cumprod(1.0 + excess.to_numpy(dtype=float))
        path = np.concatenate(([1.0], growth))
        peak = np.maximum.accumulate(path)
        excess_mdd = float(np.min(path / peak - 1.0))
    else:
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
    """分年年化净超额。日收益按日期所在年份归集，2026 只到研究窗最后一天。"""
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
        loc = int(nav.index.get_loc(first))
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


def _period_returns(decisions: Sequence[dict], rets: pd.Series, calendar: Sequence[pd.Timestamp]) -> Dict[str, Optional[float]]:
    """状态持仓期收益：该状态生效的 T+1 到下一次切换生效前，日收益复利减 1。

    多个不相邻区间放进同一个乘积。区间必须盖住全部日收益，否则说明归类漏了日期。
    """
    cal_index = {ts: i for i, ts in enumerate(calendar)}
    buckets: Dict[str, List[float]] = {"risk_on": [], "defensive": []}
    seen = set()
    for i, dec in enumerate(decisions):
        start_loc = cal_index[dec["exec_ts"]]
        if i + 1 < len(decisions):
            end_loc = cal_index[decisions[i + 1]["exec_ts"]] - 1
        else:
            end_loc = len(calendar) - 1
        state = dec["log"]["selected_state"]
        for loc in range(start_loc, end_loc + 1):
            day = calendar[loc]
            if day in rets.index:
                buckets[state].append(float(rets.loc[day]))
                seen.add(day)
    missing = [day for day in rets.index if day not in seen]
    if missing:
        raise RuntimeError(f"状态区间没有盖住 {len(missing)} 个日收益")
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


def _spells(logs: Sequence[dict]) -> Tuple[int, int, List[str]]:
    """连续同状态算一期。切换日用信号日，新状态从下一交易日开盘生效。"""
    if not logs:
        return 0, 0, []
    counts = {"risk_on": 0, "defensive": 0}
    counts[logs[0]["selected_state"]] += 1
    switches: List[str] = []
    for i in range(1, len(logs)):
        if logs[i]["selected_state"] != logs[i - 1]["selected_state"]:
            counts[logs[i]["selected_state"]] += 1
            switches.append(logs[i]["trade_date"])
    return counts["risk_on"], counts["defensive"], switches


def _log_consistent(logs: Sequence[dict]) -> Tuple[bool, str]:
    """用日志里的五只动量重算状态，核对是否严格执行 126 日规则。"""
    if not logs:
        return False, "empty"
    for row in logs:
        for key in (
            "trade_date",
            "mom_126_510300",
            "mom_126_510500",
            "mom_126_510880",
            "mom_126_518880",
            "mom_126_511010",
            "top_etf",
            "top_mom",
            "selected_state",
            "regime_window_missing",
        ):
            if key not in row:
                return False, f"missing {key}"
        if "reason" in row:
            return False, "reason_field"
        state = row["selected_state"]
        if state not in ("risk_on", "defensive"):
            return False, "bad_state"
        if not isinstance(row["regime_window_missing"], bool):
            return False, "missing_flag_type"
        pairs = []
        for code in ETF_CODES:
            val = row[MOM_KEYS[code]]
            flag = row[VALID_KEYS[code]]
            if flag:
                if val is None or not _finite(float(val)):
                    return False, "valid_without_mom"
                pairs.append((code, float(val)))
            elif val is not None:
                return False, "invalid_mom_not_null"
        bars = int(row["bars_before_signal"])
        if bool(row["regime_window_missing"]) != (bars < MOM_WINDOW):
            return False, "window_flag"
        if row["regime_window_missing"]:
            if state != "defensive" or pairs or row["top_etf"] is not None or row["top_mom"] is not None:
                return False, "window_missing_state"
            continue
        if not pairs:
            if state != "defensive" or row["top_etf"] is not None or row["top_mom"] is not None:
                return False, "all_invalid"
            continue
        pairs.sort(key=lambda item: (-item[1], item[0]))
        top_code, top_mom = pairs[0]
        if row["top_etf"] != top_code or row["top_mom"] is None or abs(float(row["top_mom"]) - top_mom) > 1e-12:
            return False, "top_mismatch"
        expect = "risk_on" if top_mom > MOM_THRESHOLD else "defensive"
        if state != expect:
            return False, "state_mismatch"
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


def _check(ok: bool, value) -> dict:
    """Gate 单项：通过与否，加上实测值。测不到就写成不可验证。"""
    return {"pass": bool(ok), "value": value if value is not None else "不可验证"}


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
    }
    try:
        _write("gate_etf_mom126_stock20.json", payload)
    except Exception:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "gate_etf_mom126_stock20.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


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
        f"- 股票因子 `{EXPR}`。逐日 dev=Abs(close/vwap-1)；close 非有限、vwap 非有限或 vwap<=0 则 dev 为空；21 日窗口有效 dev 少于 15 则因子为空。高分做多。",
        "- Top10 等权，每只目标权重 2%，合计最多 20%。并列按小写股票代码字典序升序。不足 10 只全取，剩余现金不补其他股票。",
        "- ETF 池：510300.SH、510500.SH、510880.SH、518880.SH、511010.SH。只用外部前复权 open/close/vol，未再除 Qlib $factor。",
        "- 可交易：ETF 当日 open>0 且 close>0 且 vol>0。不可买则跳过并保留现金；已有持仓不可卖则持有到下一可卖日。",
        "- mom_126 = 前复权 close(T)/close(T-126)-1。T-126 在交易日序列上回看 126 根 K，不用自然日减 126。价格非有限或 <=0 则该只动量非有效。",
        "- 有效动量最高且 >0：风险开启，该 ETF 80% + 股票 20%。最高 <=0 或全部非有效：防御，100% 511010.SH。阈值 0、窗口 126、池 5 只、权重 80/20 均写死。",
        "- 若历史不足 126 个交易日：防御，regime_window_missing=true。本包不主动空仓；国债 ETF 也不可交易且没有其他可买目标时才留现金。",
        f"- 研究窗 {RESEARCH_START} ~ {RESEARCH_END}。IS {IS_START} ~ {IS_END} 只报告。OOS {OOS_START} ~ {OOS_END}。统计截到 2026-12-11。",
        "- 调仓日为研究窗索引 0,21,42,...。T 收盘计算信号和状态，T+1 开盘成交。首次成交 2017-01-04。T+1 超出 2026-12-11 的不成交。最后一笔持仓持有到 2026-12-11 收盘。",
        "- 股票 raw_open=$open/$factor，raw_close=$close/$factor。factor 非有限或 <=0 则该点不可成交。整手 100，一手不足则 lot_floor。",
        "- 股票费用 COST_V1：佣金买卖 5bp 最低 5 元；印花税成交日早于 2023-08-28 为 0.001，之后 0.0005；滑点 0。ETF 佣金买卖各 5bp 最低 5 元，印花税 0，滑点 0。",
        "- 年化 = (期末/期初)^(252/日收益数)-1。年化净超额 = 组合年化 − 指数同口径年化。Sharpe 与信息比率的标准差为 ddof=1，rf=0。",
        "- 单边换手 = (买入成交额+卖出成交额)/(2×调仓前总权益)。年化换手 = 窗口内各调仓日单边换手之和 × 252/21。",
        "- 状态期收益 = 该状态持仓日的组合日收益复利减 1。持仓日从该状态生效的 T+1 起到下一次切换生效前一天，多个区间放在同一个乘积里。",
        "- 2016 年 ETF 前复权收盘仅用于动量窗口回看，未输出 2007–2016 组合指标。used_2007_2016=false。",
        "- 禁止 l2_ / 财务 / asset_turnover。ETF 只做仓位工具，不算截面 IC。公告日对齐 UNVERIFIED。",
        "- Paper=NO。Live=NO。Forward 未改。",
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
        f"- 全窗是否 >0.10 100k/200k: {context['gt10_100']} / {context['gt10_200']}",
        f"- OOS 是否 >0.10 100k/200k: {context['oos_gt10_100']} / {context['oos_gt10_200']}",
        f"- 全窗 Sharpe 100k/200k: {context['sh_r_100']} / {context['sh_r_200']}",
        f"- OOS Sharpe 100k/200k: {context['sh_o_100']} / {context['sh_o_200']}",
        f"- 全窗指数年化 / OOS 指数年化: {context['idx_r']} / {context['idx_o']}",
        f"- 研究窗信息比率 100k/200k: {context['ir_100']} / {context['ir_200']}",
        f"- 研究窗日超额均值 100k/200k: {context['exmean_100']} / {context['exmean_200']}",
        f"- 研究窗超额最大回撤 100k/200k: {context['exmdd_100']} / {context['exmdd_200']}",
        f"- 全窗账户最大回撤 100k/200k: {context['mdd_r_100']} / {context['mdd_r_200']}",
        f"- OOS 账户最大回撤 100k/200k: {context['mdd_o_100']} / {context['mdd_o_200']}",
        f"- 牛市年两档同正年数: {context['bull_both']}",
        f"- 2018 100k/200k: {y100.get('2018')} / {y200.get('2018')}",
        f"- 2022 100k/200k: {y100.get('2022')} / {y200.get('2022')}",
        f"- risk_on 期数 / defensive 期数 / 切换次数: {context['risk_on_periods']} / {context['defensive_periods']} / {context['switch_count']}",
        f"- 全窗调仓日 / OOS 调仓日: {context['n_reb']} / {context['n_reb_oos']}",
        f"- regime_window_missing 调仓日数: {context['missing_windows']}",
        f"- 动量非有效用 JSON null 表示的日志行数: {context['null_mom_rows']}。S22 不因此失败，同时有 mom_valid_*=false。",
        "",
        "## 分年年化净超额",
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
            "## 状态期收益（只报告）",
            "- 期收益 = 该状态持仓日组合日收益的复利减 1。区间从状态生效的 T+1 到下一次切换生效前；多个区间乘在一起。",
            f"- risk_on 期数 {context['risk_on_periods']}，收益 100k/200k: {context['risk_ret_100']} / {context['risk_ret_200']}",
            f"- defensive 期数 {context['defensive_periods']}，收益 100k/200k: {context['def_ret_100']} / {context['def_ret_200']}",
            "- 若某状态持仓日数为 0，期收益为 null。这不是 0% 收益，也不是缺算；没有日收益可乘。",
            f"- 估值回退次数 100k/200k: {context['fallback_100']} / {context['fallback_200']}。缺失收盘用最近可用价，样本写在执行报告。",
            "",
            "## 换手、费用、现金（只报告）",
            f"- 全窗年化换手 100k/200k: {context['turn_r_100']} / {context['turn_r_200']}",
            f"- OOS 年化换手 100k/200k: {context['turn_o_100']} / {context['turn_o_200']}",
            f"- 全窗股票佣金 100k/200k: {context['comm_s_100']} / {context['comm_s_200']}",
            f"- 全窗 ETF 佣金 100k/200k: {context['comm_e_100']} / {context['comm_e_200']}",
            f"- 全窗股票印花税 100k/200k: {context['stamp_100']} / {context['stamp_200']}",
            f"- 全窗现金占比均值 100k/200k: {context['cash_100']} / {context['cash_200']}",
            f"- lot_floor 100k/200k: {context['floor_100']} / {context['floor_200']}",
            f"- 期末资产 100k/200k: {context['final_100']} / {context['final_200']}",
            "",
            "## 覆盖率（只报告）",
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
    for key in list(context["gate"]["checks"].keys()):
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
            "- 2016 年 ETF 前复权收盘仅用于动量窗口回看，未输出 2007–2016 组合指标。",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    """跑两档回测并落盘。不改规格，不搜参，不开下一包。"""
    before = snapshot_forward()
    if not before:
        raise RuntimeError("Forward 指纹为空，无法证明未改")
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    research_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, RESEARCH_START, RESEARCH_END)]
    oos_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    if not research_days or str(research_days[0].date()) != RESEARCH_START:
        raise RuntimeError("研究窗首个交易日不是 2017-01-03")
    if len(research_days) < 2 or str(research_days[1].date()) != "2017-01-04":
        raise RuntimeError("首次成交日不是 2017-01-04")
    if str(research_days[-1].date()) != RESEARCH_END:
        raise RuntimeError("研究窗最后一天不是 2026-12-11")

    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in research_days])
    symbols = sorted({code.lower() for day_members in members.values() for code in day_members})
    print(f"load stocks {len(symbols)}", flush=True)
    close_w, vwap_w, factor, raw_open, raw_close, bench_full, dropped_early = _load_stocks(symbols)
    for frame in (close_w, vwap_w, factor, raw_open, raw_close):
        frame.index = pd.to_datetime(frame.index).normalize()
    print("load etf", flush=True)
    etf, mom_close, etf_meta = _load_etf()

    pre_sets = []
    for code in ETF_CODES:
        idx = pd.to_datetime(mom_close[code].index).normalize()
        pre_sets.append(set(idx[idx < pd.Timestamp(RESEARCH_START)]))
    pre_dates = sorted(set.intersection(*pre_sets))
    extended = list(pre_dates) + list(research_days)
    if len(extended) < 2 or any(extended[i] >= extended[i + 1] for i in range(len(extended) - 1)):
        raise RuntimeError("动量交易日序列没有严格递增")
    print(f"etf lookback bars before research {len(pre_dates)}", flush=True)
    bench = bench_full.reindex(research_days)
    bench.index = pd.to_datetime(bench.index).normalize()
    benchmark_missing = int((~np.isfinite(bench.to_numpy(dtype=float))).sum())

    decisions = _decide(research_days, pre_dates, mom_close, factor, members)
    plans = {dec["exec_ts"]: dec for dec in decisions}
    logs = [dec["log"] for dec in decisions]
    oos_set = set(oos_days)
    n_reb = len(plans)
    n_reb_oos = sum(1 for ts in plans if ts in oos_set)
    missing_windows = sum(1 for row in logs if row["regime_window_missing"])
    null_mom_rows = sum(
        1
        for row in logs
        if any(row[MOM_KEYS[code]] is None for code in ETF_CODES)
    )
    log_ok, log_reason = _log_consistent(logs)
    risk_on_periods, defensive_periods, switch_dates = _spells(logs)

    etf_coverage = {}
    coverages = []
    t1_ratios = []
    missing_all = []
    extra_all = []
    exec_days = list(plans.keys())
    price_identity_ok = True
    for code in ETF_CODES:
        panel = etf[code]
        open_c = _field_coverage(panel["open"], research_days)
        close_c = _field_coverage(panel["close"], research_days)
        vol_c = _field_coverage(panel["vol"], research_days)
        missing, extra = _calendar_align(panel["open"], research_days)
        t1 = _t1_ratio(panel, exec_days)
        etf_coverage[code] = {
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
        # 成交面板就是 parquet 数值，没有再缩放。和动量 close 在研究窗上对一下。
        left = panel["close"]
        right = mom_close[code].reindex(left.index)
        diff = (left - right).abs()
        if len(diff) == 0 or not bool(np.nanmax(diff.to_numpy(dtype=float)) < 1e-12):
            price_identity_ok = False
    divided_by_factor = False
    fields_ok = all(name in ETF_COLUMNS for name in ("ts_code", "trade_date", "open", "close", "vol"))
    e1_ok = all(_finite(v) and v >= 0.99 for v in coverages)
    e2_ok = all(v == 0 for v in missing_all) and all(v == 0 for v in extra_all)
    e3_ok = all(_finite(v) and v >= 0.99 for v in t1_ratios)
    e4_ok = bool(fields_ok and etf_meta["trade_date_yyyymmdd"] and price_identity_ok and not divided_by_factor)

    is_days = [d for d in research_days if pd.Timestamp(IS_START) <= d <= pd.Timestamp(IS_END)]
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
        "used_2007_2016": False,
    }

    research_report = {}
    oos_report = {}
    books = {}
    excess_by_label = {}
    yearly_by_label = {}
    yearly_n = None
    period_by_label = {}
    is_by_label = {}
    for capital in CAPITALS:
        label = "100k" if int(capital) == 100_000 else "200k"
        print(f"run {label}", flush=True)
        book = _run_book(capital, research_days, plans, raw_open, raw_close, etf)
        if abs(float(book["nav"].iloc[0]) - capital) > 1e-6:
            raise RuntimeError("首日净值不等于期初资金")
        books[label] = book
        research_report[label] = _book_payload(book, bench, RESEARCH_START, RESEARCH_END, n_reb)
        oos_report[label] = _book_payload(book, bench, OOS_START, OOS_END, n_reb_oos)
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
        period_by_label[label] = _period_returns(decisions, book["returns"], research_days)
        # 全窗年化必须等于报告里的组合年化，避免超额和账本各算各的。
        if abs(float(full_ex["annual_return"]) - float(research_report[label]["total_annual_return"])) > 1e-12:
            raise RuntimeError("超额所用组合年化与报告不一致")
        if abs(float(oos_ex["annual_return"]) - float(oos_report[label]["total_annual_return"])) > 1e-12:
            raise RuntimeError("OOS 年化不一致")

    ex_r_100 = excess_by_label["100k"]["research"]["annual_net_excess"]
    ex_r_200 = excess_by_label["200k"]["research"]["annual_net_excess"]
    ex_o_100 = excess_by_label["100k"]["oos"]["annual_net_excess"]
    ex_o_200 = excess_by_label["200k"]["oos"]["annual_net_excess"]
    idx_r = excess_by_label["100k"]["research"]["index_annual_return"]
    idx_o = excess_by_label["100k"]["oos"]["index_annual_return"]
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
        "research_net_excess_gt_010_100k": bool(_gt(ex_r_100, 0.10)),
        "research_net_excess_gt_010_200k": bool(_gt(ex_r_200, 0.10)),
    }
    yearly_payload = {
        "yearly_net_excess_100k": yearly_by_label["100k"],
        "yearly_net_excess_200k": yearly_by_label["200k"],
        "yearly_n_days": yearly_n,
    }
    rotation_payload = {
        "risk_on_periods": int(risk_on_periods),
        "defensive_periods": int(defensive_periods),
        "switch_count": int(len(switch_dates)),
        "switch_dates": switch_dates,
        "rotation_decision_log": logs,
        "risk_on_period_return_100k": period_by_label["100k"]["risk_on"],
        "risk_on_period_return_200k": period_by_label["200k"]["risk_on"],
        "defensive_period_return_100k": period_by_label["100k"]["defensive"],
        "defensive_period_return_200k": period_by_label["200k"]["defensive"],
    }
    execution_payload = {
        "stock_lot_violations": int(sum(books[k]["stock_lot_violations"] for k in books)),
        "etf_lot_violations": int(sum(books[k]["etf_lot_violations"] for k in books)),
        "fee_missing_count": int(sum(books[k]["fee_missing_count"] for k in books)),
        "negative_cash_days": int(sum(books[k]["negative_cash_days"] for k in books)),
        "non_t1_open_trades": int(sum(books[k]["non_t1_open_trades"] for k in books)),
        "target_untradable_count": int(sum(books[k]["target_untradable_count"] for k in books)),
        "target_total_count": int(sum(books[k]["target_total_count"] for k in books)),
        "tradable_target_ratio": None,
        "cash_constrained_buy_count": int(sum(books[k]["cash_constrained_buy_count"] for k in books)),
        "valuation_fallback_count_100k": int(books["100k"]["fallback_count"]),
        "valuation_fallback_count_200k": int(books["200k"]["fallback_count"]),
        "valuation_fallback_sample": books["100k"]["fallback_events"] + books["200k"]["fallback_events"],
    }
    if execution_payload["target_total_count"] > 0:
        execution_payload["tradable_target_ratio"] = float(
            1.0 - execution_payload["target_untradable_count"] / execution_payload["target_total_count"]
        )
    data_payload = {
        "etf_coverage": etf_coverage,
        **cov,
        "lookback_bars_before_first_signal": int(len(pre_dates)),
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
    bull_both = sum(1 for year in BULL_YEARS if _gt(y100.get(str(year)), 0.0) and _gt(y200.get(str(year)), 0.0))
    s5 = _ge(y100.get("2018"), -0.05) and _ge(y200.get("2018"), -0.05)
    s6 = _ge(y100.get("2022"), -0.05) and _ge(y200.get("2022"), -0.05)
    s7 = any(_gt(y100.get(str(year)), 0.0) and _gt(y200.get(str(year)), 0.0) for year in BEAR_GATE_YEARS)
    s8 = bull_both >= 4
    sh_r_100 = research_report["100k"]["total_sharpe"]
    sh_r_200 = research_report["200k"]["total_sharpe"]
    sh_o_100 = oos_report["100k"]["total_sharpe"]
    sh_o_200 = oos_report["200k"]["total_sharpe"]
    def _present(value) -> bool:
        """必填数字既不能缺，也不能是 NaN。布尔和字符串另算。"""
        if isinstance(value, bool):
            return True
        if isinstance(value, (int, float, np.floating)):
            return bool(_finite(float(value)))
        return value is not None

    reports_ok = _complete_book(research_report) and _complete_book(oos_report)
    for key in EXCESS_FIELDS:
        if not _present(excess_payload.get(key)):
            reports_ok = False
    if any(not _present(yearly_payload["yearly_net_excess_100k"].get(y)) for y in YEAR_KEYS):
        reports_ok = False
    if any(not _present(yearly_payload["yearly_net_excess_200k"].get(y)) for y in YEAR_KEYS):
        reports_ok = False
    if any(not _present(yearly_n.get(y)) for y in YEAR_KEYS):
        reports_ok = False
    untradable_ratio = None
    if execution_payload["target_total_count"]:
        untradable_ratio = execution_payload["target_untradable_count"] / execution_payload["target_total_count"]
    s17 = untradable_ratio is not None and untradable_ratio <= 0.05
    s23 = (
        data_payload["used_2007_2016"] is False
        and data_payload["l2_field_count"] == 0
        and data_payload["fundamentals_used"] is False
        and data_payload["asset_turnover_used"] is False
        and data_payload["etf_cross_section_ic"] is False
        and divided_by_factor is False
        and "l2_" not in EXPR
        and "asset_turnover" not in EXPR
    )
    min_cov = float(np.min(coverages)) if coverages else None
    min_t1 = float(np.min(t1_ratios)) if t1_ratios else None
    checks = {
        "E1": _check(e1_ok, min_cov),
        "E2": _check(e2_ok, {"missing_max": int(max(missing_all) if missing_all else -1), "extra_max": int(max(extra_all) if extra_all else -1)}),
        "E3": _check(e3_ok, min_t1),
        "E4": _check(e4_ok, {"fields_ok": fields_ok, "trade_date_yyyymmdd": True, "divided_by_qlib_factor": False, "price_identity_ok": price_identity_ok}),
        "S1": _check(_gt(ex_r_100, 0.05), ex_r_100),
        "S2": _check(_gt(ex_r_200, 0.05), ex_r_200),
        "S3": _check(_gt(ex_o_100, 0.05), ex_o_100),
        "S4": _check(_gt(ex_o_200, 0.05), ex_o_200),
        "S5": _check(s5, {"100k": y100.get("2018"), "200k": y200.get("2018")}),
        "S6": _check(s6, {"100k": y100.get("2022"), "200k": y200.get("2022")}),
        "S7": _check(s7, {"2018": {"100k": y100.get("2018"), "200k": y200.get("2018")}, "2022": {"100k": y100.get("2022"), "200k": y200.get("2022")}}),
        "S8": _check(s8, bull_both),
        "S9": _check(_ge(sh_r_100, 0.20), sh_r_100),
        "S10": _check(_ge(sh_r_200, 0.20), sh_r_200),
        "S11": _check(_ge(sh_o_100, 0.20), sh_o_100),
        "S12": _check(_ge(sh_o_200, 0.20), sh_o_200),
        "S13": _check(execution_payload["stock_lot_violations"] + execution_payload["etf_lot_violations"] == 0, {"stock": execution_payload["stock_lot_violations"], "etf": execution_payload["etf_lot_violations"]}),
        "S14": _check(execution_payload["fee_missing_count"] == 0, execution_payload["fee_missing_count"]),
        "S15": _check(execution_payload["negative_cash_days"] == 0, execution_payload["negative_cash_days"]),
        "S16": _check(execution_payload["non_t1_open_trades"] == 0, execution_payload["non_t1_open_trades"]),
        "S17": _check(s17, untradable_ratio if untradable_ratio is not None else "不可验证"),
        "S18": _check(benchmark_missing == 0, benchmark_missing),
        "S19": _check(n_reb >= 100, n_reb),
        "S20": _check(n_reb_oos >= 40, n_reb_oos),
        "S21": _check(reports_ok, reports_ok),
        "S22": _check(log_ok, {"consistent": log_ok, "detail": log_reason, "n_logs": len(logs), "null_mom_rows": null_mom_rows}),
        "S23": _check(s23, {"used_2007_2016": False, "l2_field_count": 0, "fundamentals_used": False, "asset_turnover_used": False, "etf_cross_section_ic": False}),
    }
    for key, item in checks.items():
        value = item["value"]
        if value is None or (isinstance(value, float) and not _finite(value)):
            item["value"] = "不可验证"
            item["pass"] = False
    veto = [key for key, item in checks.items() if not item["pass"]]
    after = snapshot_forward()
    forward_unchanged = bool(before) and before == after
    gate = {
        "gate": GATE_NAME,
        "status": "FAIL" if veto or not forward_unchanged else "PASS",
        "veto_triggered": bool(veto) or not forward_unchanged,
        "veto_reasons": veto if forward_unchanged else veto + ["FORWARD_CHANGED"],
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "checks": checks,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_unchanged,
        "used_2007_2016": False,
    }
    # Forward 被改不是 E/S 代码。若发生，不能假装 PASS。
    if not forward_unchanged and "FORWARD_CHANGED" not in gate["veto_reasons"]:
        gate["veto_reasons"].append("FORWARD_CHANGED")

    run_meta = {
        "script": str(Path(__file__).resolve()),
        "command": f"{sys.executable} {Path(__file__).resolve()}",
        "package": PACKAGE,
        "research_window": f"{RESEARCH_START}~{RESEARCH_END}",
        "is_window": f"{IS_START}~{IS_END}",
        "oos_window": f"{OOS_START}~{OOS_END}",
        "expression": EXPR,
        "mom_window": MOM_WINDOW,
        "mom_threshold": MOM_THRESHOLD,
        "etf_pool": list(ETF_CODES),
        "etf_risk_weight": ETF_RISK_WEIGHT,
        "stock_weight": STOCK_WEIGHT,
        "topk": TOPK,
        "step": STEP,
        "min_valid_dev": MIN_VALID_DEV,
        "factor_window": FACTOR_WINDOW,
        "lot": LOT,
        "capitals": [100000, 200000],
        "commission_rate": COMMISSION_RATE,
        "min_commission": MIN_COMMISSION,
        "stock_stamp_before_20230828": 0.001,
        "stock_stamp_after_20230828": 0.0005,
        "etf_stamp": 0.0,
        "slippage": 0.0,
        "lookback_bars_before_first_signal": int(len(pre_dates)),
        "paper": False,
        "live": False,
        "forward_unchanged": forward_unchanged,
        "forward_file_count": len(before),
        "used_2007_2016": False,
        "no_search": True,
        "lean_used": False,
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
        "risk_on_periods": risk_on_periods,
        "defensive_periods": defensive_periods,
        "switch_count": len(switch_dates),
        "n_reb": n_reb,
        "n_reb_oos": n_reb_oos,
        "missing_windows": missing_windows,
        "null_mom_rows": null_mom_rows,
        "is_100": is_by_label["100k"]["annual_net_excess"],
        "is_200": is_by_label["200k"]["annual_net_excess"],
        "is_sh_100": is_by_label["100k"]["sharpe"],
        "is_sh_200": is_by_label["200k"]["sharpe"],
        "risk_ret_100": period_by_label["100k"]["risk_on"],
        "risk_ret_200": period_by_label["200k"]["risk_on"],
        "def_ret_100": period_by_label["100k"]["defensive"],
        "def_ret_200": period_by_label["200k"]["defensive"],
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
        "cov": cov,
        "forward_unchanged": forward_unchanged,
    }
    _write("etf_mom126_report_research.json", research_report)
    _write("etf_mom126_report_oos.json", oos_report)
    _write("etf_mom126_excess.json", excess_payload)
    _write("etf_mom126_yearly_excess.json", yearly_payload)
    _write("etf_mom126_rotation_report.json", rotation_payload)
    _write("etf_mom126_execution_report.json", execution_payload)
    _write("etf_mom126_data_report.json", data_payload)
    _write("run_meta.json", run_meta)
    _write("gate_etf_mom126_stock20.json", gate)
    (OUT / "REPORT.md").write_text(_build_report(context), encoding="utf-8")
    _self_check(len(is_days), len(oos_days))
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
                "y2018": [y100.get("2018"), y200.get("2018")],
                "y2022": [y100.get("2022"), y200.get("2022")],
                "risk_on_periods": risk_on_periods,
                "defensive_periods": defensive_periods,
                "n_reb": [n_reb, n_reb_oos],
                "gt010": [excess_payload["research_net_excess_gt_010_100k"], excess_payload["research_net_excess_gt_010_200k"]],
                "forward_unchanged": forward_unchanged,
                "used_2007_2016": False,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


def _self_check(n_is_days: int, n_oos_days: int) -> None:
    """重新读入 JSON，核对门、超额和分年是同一套数字，且没有 2007–2016 组合日期。"""
    gate = json.loads((OUT / "gate_etf_mom126_stock20.json").read_text(encoding="utf-8"))
    excess = json.loads((OUT / "etf_mom126_excess.json").read_text(encoding="utf-8"))
    yearly = json.loads((OUT / "etf_mom126_yearly_excess.json").read_text(encoding="utf-8"))
    research = json.loads((OUT / "etf_mom126_report_research.json").read_text(encoding="utf-8"))
    oos = json.loads((OUT / "etf_mom126_report_oos.json").read_text(encoding="utf-8"))
    data = json.loads((OUT / "etf_mom126_data_report.json").read_text(encoding="utf-8"))
    if gate["gate"] != GATE_NAME:
        raise RuntimeError("gate 名称不对")
    if data["used_2007_2016"] is not False:
        raise RuntimeError("used_2007_2016 不是 false")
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
    if gate["checks"]["S5"]["value"]["100k"] != yearly["yearly_net_excess_100k"]["2018"]:
        raise RuntimeError("2018 与分年文件不一致")
    if gate["checks"]["S6"]["value"]["100k"] != yearly["yearly_net_excess_100k"]["2022"]:
        raise RuntimeError("2022 与分年文件不一致")
    veto = [key for key, item in gate["checks"].items() if not item["pass"]]
    forward_note = "FORWARD_CHANGED" in gate["veto_reasons"]
    expect = "FAIL" if veto or forward_note else "PASS"
    if gate["status"] != expect or gate["veto_triggered"] != bool(gate["veto_reasons"]):
        raise RuntimeError("gate 状态和 veto 不一致")
    for label, report, other_excess in (
        ("100k", research, excess["research_annual_net_excess_100k"]),
        ("200k", research, excess["research_annual_net_excess_200k"]),
    ):
        row = report[label]
        ann = (row["final_total_asset"] / row["initial_total_asset"]) ** (252.0 / row["n_daily_returns"]) - 1.0
        if abs(ann - row["total_annual_return"]) > 1e-9:
            raise RuntimeError(f"{label} 年化公式对不上")
        net = row["total_annual_return"] - excess["research_index_annual_return"]
        if abs(net - other_excess) > 1e-9:
            raise RuntimeError(f"{label} 净超额对不上")
        if len(row["total_daily_returns"]) != row["n_daily_returns"]:
            raise RuntimeError("日收益数组长度不对")
    if len(oos["100k"]["total_daily_returns"]) != n_oos_days:
        raise RuntimeError("OOS 日收益数不等于 OOS 交易日数")
    if len(research["100k"]["total_daily_returns"]) + 1 <= n_is_days:
        raise RuntimeError("研究窗日收益数异常")
    for name in (
        "etf_mom126_report_research.json",
        "etf_mom126_report_oos.json",
        "etf_mom126_excess.json",
        "etf_mom126_yearly_excess.json",
        "etf_mom126_rotation_report.json",
        "etf_mom126_execution_report.json",
        "etf_mom126_data_report.json",
        "gate_etf_mom126_stock20.json",
        "run_meta.json",
    ):
        text = (OUT / name).read_text(encoding="utf-8")
        if OLD_DATE_RE.search(text):
            raise RuntimeError(f"{name} 含 2007–2016 日期")
    print("SELF_CHECK_OK", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        _fail_gate(traceback.format_exc().splitlines()[-1])
        raise
