#!/usr/bin/env python3
"""STOCK_CASH_MOM126_VOL21_MOM126_RANGE_CSI300_2017_2026_02：股票三状态，现金无 ETF。

冻结规则（禁止搜参，禁止改阈值）：
- 与上一包唯一实质差异：强趋势选股从 F_MOM42 改为 F_MOM126。空仓、防御、窗口、阈值、费用、调仓频率不变。
- 强趋势：三个 regime 字段都有效且 index_mom_126d > 0 → F_MOM126 Top10。
- 防御：其余情况，含窗口不足 → F_RANGE Top10，regime_window_missing 仅在字段无效时为真。
- 空仓：三个字段都有效且 mom126 < -0.05 且 vol21 > vol252。窗口不足不得因部分字段像空仓就空仓。
- 因子与指数只使用 2017-01-03 及以后的交易日，不用 Qlib Ref 表达式，避免读到窗前价格。
- 禁止 ETF / parquet / l2_ / 财务 / asset_turnover；Paper=NO；Live=NO；不改 Forward。
"""

from __future__ import annotations

import builtins
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_ALPHALENS_EXAMPLES), str(_QLIB_EXAMPLES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
from portfolio_share_ledger import lots_from_target, order_cost  # noqa: E402

PACKAGE = "STOCK_CASH_MOM126_VOL21_MOM126_RANGE_CSI300_2017_2026_02"
GATE_NAME = "STOCK_CASH_MOM126_VOL21_MOM126_RANGE_CSI300_2017_2026_02"
SCRIPT_PATH = _QLIB_EXAMPLES / "stock_cash_mom126_vol21_mom126_range_csi300_2017_2026_02.py"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
QLIB_DATA = Path("/Users/900game/.qlib/qlib_data/cn_data")
PYTHON = Path("/Users/900game/Desktop/ai/qlib/.venv/bin/python")
COMMAND = f"{PYTHON} {SCRIPT_PATH}"

# 研究窗与样本切分。IS 只写进 REPORT，不进 Gate。
RESEARCH_START, RESEARCH_END = "2017-01-03", "2026-12-15"
IS_START, IS_END = "2017-01-03", "2021-12-31"
OOS_START, OOS_END = "2022-01-04", "2026-12-15"
LOAD_START = RESEARCH_START  # 硬约束：价格从这一天开始读

CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
STEP = 21
LOT = 100
MIN_OBS = 15
MOM_FACTOR_WINDOW = 126  # 强趋势选股回看 126 个交易日；regime 的 mom126 窗口另计，不共用这个常数做空仓判断
RANGE_WINDOW = 21
# Regime 阈值与窗口写死。
REGIME_MOM_WINDOW = 126
REGIME_VOL_SHORT = 21
REGIME_VOL_LONG = 252
CASH_MOM_THRESHOLD = -0.05
STRONG_MOM_THRESHOLD = 0.0
BULL_YEARS = (2017, 2019, 2020, 2024, 2025)
BEAR_GATE_YEARS = (2018, 2022)
STATES = ("strong_trend", "defensive", "cash")
EXPRESSION_MOM = "$close/Ref($close,126)-1"
EXPRESSION_RANGE = "-1*Mean(($high-$low)/$close,21)"
# 只拉这些原始字段。不请求 l2_、财务、asset_turnover，也不请求 ETF。
PRICE_FIELDS = ["$open", "$close", "$high", "$low", "$factor"]
INDEX_CODE = "sh000300"
STAMP_CUTOFF = pd.Timestamp("2023-08-28")
COMMISSION_RATE = 0.0005
MIN_COMMISSION = 5.0
FORWARD_ROOTS = (
    Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output"),
)
# 只拦日期和年份键。金额里碰巧出现的数字串不是研究窗之前的净值。
OLD_DATE_RE = re.compile(
    r"20(?:0[7-9]|1[0-6])-\d{2}-\d{2}|\"20(?:0[7-9]|1[0-6])\d{4}\"|\"(?:200[7-9]|201[0-6])\"\s*:"
)
BOOK_FIELDS = (
    "initial_cash",
    "final_asset",
    "daily_returns",
    "annual_return",
    "sharpe",
    "account_max_drawdown",
    "annual_turnover",
    "total_commission",
    "total_stamp_tax",
    "lot_floor_count",
    "untradable_count",
    "cash_ratio_avg",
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
YEAR_KEYS = [str(year) for year in range(2017, 2027)]
# 运行期记录：若有代码路径去读 parquet，留在这里给 S25。
PARQUET_OPENS: List[str] = []


def _install_parquet_guard() -> None:
    """拦住 ETF / 任意 parquet 读取。Qlib 行情走 .bin，本包不应打开 parquet。"""
    real_open = builtins.open

    def guarded(file, *args, **kwargs):
        name = str(getattr(file, "name", file))
        lower = name.lower()
        if ".parquet" in lower:
            PARQUET_OPENS.append(name)
            raise RuntimeError("本包禁止读取 parquet: " + name)
        return real_open(file, *args, **kwargs)

    builtins.open = guarded

    def _blocked_read_parquet(*args, **kwargs):
        target = args[0] if args else kwargs.get("path", "")
        PARQUET_OPENS.append(str(target))
        raise RuntimeError("本包禁止 read_parquet: " + str(target))

    pd.read_parquet = _blocked_read_parquet  # type: ignore[method-assign]


def _ts(value) -> pd.Timestamp:
    """统一成无时区的日期，避免信号日和行情索引对不上。"""
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is not None:
        stamp = stamp.tz_localize(None)
    return stamp.normalize()


def _jsonable(value):
    """把 numpy / NaN 收成 JSON。NaN 变成 null，由调用方决定这是不是缺证据。"""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return number if np.isfinite(number) else None
    if isinstance(value, pd.Timestamp):
        return str(value.date())
    return value


def _write(name: str, payload: dict) -> None:
    """只写本包目录。出现研究窗之前的日期就拒绝落盘。"""
    OUT.mkdir(parents=True, exist_ok=True)
    text = json.dumps(_jsonable(payload), ensure_ascii=False, indent=2, allow_nan=False)
    if OLD_DATE_RE.search(text):
        raise RuntimeError(f"{name} 含研究窗之前的日期或年份键，拒绝落盘")
    (OUT / name).write_text(text, encoding="utf-8")


def _sha256(path: Path) -> str:
    """分块哈希。只用来证明 Forward 文件没有被本脚本改写。"""
    import hashlib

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


def _finite(value) -> bool:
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


def _field_wide(column: pd.Series) -> pd.DataFrame:
    """Qlib 长表转日期×股票。代码小写，重复日期保留最后一条。"""
    series = base.qb._to_date_asset_series(column)
    dates = pd.to_datetime(series.index.get_level_values("date"))
    if getattr(dates, "tz", None) is not None:
        dates = dates.tz_localize(None)
    dates = pd.DatetimeIndex(dates).normalize()
    assets = series.index.get_level_values("asset").astype(str).str.lower()
    flat = pd.Series(
        series.to_numpy(),
        index=pd.MultiIndex.from_arrays([dates, assets], names=["date", "asset"]),
    )
    flat = flat[~flat.index.duplicated(keep="last")]
    wide = flat.unstack("asset").sort_index()
    wide.index = pd.DatetimeIndex(pd.to_datetime(wide.index)).normalize()
    if wide.index.has_duplicates:
        raise RuntimeError("行情日期索引重复")
    if len(wide.index) and wide.index.min() < _ts(LOAD_START):
        raise RuntimeError("读到了研究窗之前的价格")
    return wide


def _mom126_array(close: np.ndarray) -> np.ndarray:
    """F_MOM126。close_t 非有限，或 126 个交易日前 close 非有限或 <=0，则该点为空。

    回看是数组下标，不是自然日。调用方必须先把价格排到研究窗交易日上，
    这样 i<126 没有窗内起点，因子保持空，不会借到 2017-01-03 之前的价格。
    """
    out = np.full(close.shape, np.nan, dtype=float)
    if close.shape[0] <= MOM_FACTOR_WINDOW:
        return out
    lag = close[:-MOM_FACTOR_WINDOW]
    now = close[MOM_FACTOR_WINDOW:]
    good = np.isfinite(now) & np.isfinite(lag) & (lag > 0)
    # where 掩码之外不参与除法，避免 close<=0 的自检样本刷出除零警告。
    slot = np.full(now.shape, np.nan, dtype=float)
    np.divide(now, lag, out=slot, where=good)
    slot[good] -= 1.0
    out[MOM_FACTOR_WINDOW:] = slot
    return out


def _range_array(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    """F_RANGE = -1 * 过去 21 日 (high-low)/close 的均值。有效样本少于 15 则为空。

    当日 close 非有限或 <=0，或 high/low 非有限，则该日 range 为空，不参与均值。
    """
    bad = (~np.isfinite(close)) | (close <= 0) | (~np.isfinite(high)) | (~np.isfinite(low))
    span = np.where(bad, np.nan, (high - low) / close)
    frame = pd.DataFrame(span)
    # min_periods=15：窗口里有效 range 不足就保持 NaN，不把缺口当成 0。
    mean = frame.rolling(RANGE_WINDOW, min_periods=MIN_OBS).mean()
    return (-1.0 * mean.to_numpy(dtype=float)).reshape(close.shape)


def _regime_at(closes: np.ndarray, i: int) -> dict:
    """信号日索引 i 的三字段与状态。只使用 closes[0:i+1]，closes[0] 是研究窗首日。

    三个字段都有效且 mom126 < -0.05 且 vol21 > vol252 → cash。
    否则三个字段都有效且 mom126 > 0 → strong_trend。
    否则 defensive。i < 252 或任一字段算不出时，必须 defensive 且 regime_window_missing。
    """
    def px_ok(j: int) -> bool:
        if j < 0 or j >= closes.shape[0]:
            return False
        value = float(closes[j])
        return bool(np.isfinite(value) and value > 0)

    mom = None
    if i >= REGIME_MOM_WINDOW and px_ok(i) and px_ok(i - REGIME_MOM_WINDOW):
        mom_v = float(closes[i] / closes[i - REGIME_MOM_WINDOW] - 1.0)
        if np.isfinite(mom_v):
            mom = mom_v

    def vol(n: int) -> Optional[float]:
        # 以 i 为末端的 n 个日收益：需要 closes[i-n] ... closes[i]。
        if i < n:
            return None
        window = closes[i - n : i + 1]
        if window.shape[0] != n + 1:
            return None
        if not np.all(np.isfinite(window) & (window > 0)):
            return None
        rets = window[1:] / window[:-1] - 1.0
        if rets.shape[0] != n or not np.all(np.isfinite(rets)):
            return None
        return float(np.std(rets, ddof=1))

    vol21 = vol(REGIME_VOL_SHORT)
    vol252 = vol(REGIME_VOL_LONG)
    all_ok = mom is not None and vol21 is not None and vol252 is not None
    if not all_ok:
        # 含 i<252。这里不能因为 mom 已经 < -0.05 就空仓。
        state = "defensive"
        missing = True
    elif mom < CASH_MOM_THRESHOLD and vol21 > vol252:
        state = "cash"
        missing = False
    elif mom > STRONG_MOM_THRESHOLD:
        state = "strong_trend"
        missing = False
    else:
        state = "defensive"
        missing = False
    return {
        "index_mom_126d": mom,
        "index_vol_21d": vol21,
        "index_vol_252d": vol252,
        "selected_state": state,
        "regime_window_missing": missing,
    }


def _assert_frozen_rules() -> None:
    """用人造价格核对冻结分支，防止把旧包的 mom63 / -0.10 / 窗口不足可空仓抄进来。"""
    flat = np.full(400, 100.0)
    at300 = _regime_at(flat, 300)
    if at300["selected_state"] != "defensive" or at300["regime_window_missing"] is not False:
        raise RuntimeError("平坦指数在窗口足够时应为防御且 missing=false")
    if abs(float(at300["index_mom_126d"])) > 1e-12 or abs(float(at300["index_vol_21d"])) > 1e-12:
        raise RuntimeError("平坦指数的动量或波动不为 0")

    crash = np.full(400, 100.0)
    crash[300] = 80.0
    cash = _regime_at(crash, 300)
    if not (
        cash["index_mom_126d"] < CASH_MOM_THRESHOLD
        and cash["index_vol_21d"] > cash["index_vol_252d"]
        and cash["selected_state"] == "cash"
        and cash["regime_window_missing"] is False
    ):
        raise RuntimeError("窗口足够且满足空仓条件时没有进入 cash")

    early = np.full(400, 100.0)
    early[200] = 80.0
    blocked = _regime_at(early, 200)
    if blocked["index_vol_252d"] is not None or blocked["selected_state"] != "defensive":
        raise RuntimeError("i<252 时不得空仓")
    if blocked["regime_window_missing"] is not True or not (blocked["index_mom_126d"] < CASH_MOM_THRESHOLD):
        raise RuntimeError("窗口不足时应保留可算的 mom，并强制防御")

    up = np.full(400, 100.0)
    up[300] = 130.0
    strong = _regime_at(up, 300)
    if not (
        strong["index_mom_126d"] > 0
        and strong["index_vol_21d"] > strong["index_vol_252d"]
        and strong["selected_state"] == "strong_trend"
    ):
        raise RuntimeError("mom>0 时即使短波动更高也应是 strong_trend")

    # 96/100-1 = -0.04，没有跨过严格小于 -0.05 的空仓线。
    edge = np.full(400, 100.0)
    edge[300] = 96.0
    tied = _regime_at(edge, 300)
    if not (float(tied["index_mom_126d"]) > CASH_MOM_THRESHOLD) or tied["selected_state"] != "defensive":
        raise RuntimeError("mom 未严格小于 -0.05 时不能空仓")

    young = _regime_at(np.full(400, 100.0), 20)
    if young["index_vol_21d"] is not None or young["index_mom_126d"] is not None:
        raise RuntimeError("i<21 不应算出 vol21 或 mom126")
    vol_ready = _regime_at(np.full(400, 100.0), 21)
    if vol_ready["index_vol_21d"] != 0.0 or vol_ready["index_mom_126d"] is not None:
        raise RuntimeError("i=21 应有 vol21，但仍没有 mom126")

    hole = np.full(400, 100.0)
    hole[300] = 80.0
    hole[100] = np.nan
    broken = _regime_at(hole, 300)
    if broken["index_vol_252d"] is not None or broken["selected_state"] != "defensive":
        raise RuntimeError("252 窗口里有无效价格时必须防御")
    if broken["regime_window_missing"] is not True or broken["index_mom_126d"] is None:
        raise RuntimeError("端点有效时 mom 仍应保留，缺失标记必须为真")

    mom_close = np.full(130, 2.0)
    mom_close[0] = 0.0
    mom = _mom126_array(mom_close)
    if np.isfinite(mom[126]):
        raise RuntimeError("126 日前 close<=0 时动量必须为空")
    mom_close = np.full(130, 2.0)
    mom_close[126] = np.nan
    if np.isfinite(_mom126_array(mom_close)[126]):
        raise RuntimeError("close_t 非有限时动量必须为空")
    mom_close = np.full(130, 2.0)
    got = _mom126_array(mom_close)
    # i<126 整段必须为空；i=126 才用到序列起点。平坦价格的合法动量是 0。
    if abs(float(got[126]) - 0.0) > 1e-12 or np.isfinite(got[:126]).any():
        raise RuntimeError("动量回看 126 个交易日的边界不对")

    high = np.full(21, 1.2)
    low = np.full(21, 1.0)
    close = np.full(21, 1.0)
    close[:7] = np.nan
    ranged = _range_array(high, low, close)
    if np.isfinite(ranged[-1]):
        raise RuntimeError("有效 range 只有 14 个时因子必须为空")
    close2 = np.full(21, 1.0)
    close2[:6] = np.nan
    ranged_ok = _range_array(high, low, close2)
    # 15 个有效日的 (high-low)/close = 0.2，因子 = -0.2。
    if not np.isfinite(ranged_ok[-1]) or abs(float(ranged_ok[-1]) + 0.2) > 1e-12:
        raise RuntimeError("15 个有效 range 的均值因子不正确")

    rows = [("sh600001", 1.0), ("sh600000", 1.0), ("sz000002", 2.0)]
    rows.sort(key=lambda item: (-item[1], item[0]))
    if [code for code, _v in rows] != ["sz000002", "sh600000", "sh600001"]:
        raise RuntimeError("Top 并列没有按代码升序")


def _members_lower(members: Dict[np.datetime64, set], ts: pd.Timestamp) -> List[str]:
    """当天成分代码转成小写，和行情列对齐。"""
    day = np.datetime64(str(ts.date()))
    return sorted(code.lower() for code in members.get(day, ()))


def _top_from_factor(
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
    ts: pd.Timestamp,
) -> List[Tuple[str, float]]:
    """因子降序取 Top10。并列按代码字典序升序。不足 10 只就全取，调用方不重新分配权重。"""
    rows: List[Tuple[str, float]] = []
    for code in _members_lower(members, ts):
        value = _price_at(factor, ts, code)
        if np.isfinite(value):
            rows.append((code, float(value)))
    rows.sort(key=lambda item: (-item[1], item[0]))
    return rows[:TOPK]


def _coverage(
    wide: pd.DataFrame,
    members: Dict[np.datetime64, set],
    dates: Sequence[pd.Timestamp],
) -> float:
    """成分日里价格非空的比例。停牌或缺价留在分母里。"""
    total = 0
    filled = 0
    for ts in dates:
        for code in _members_lower(members, ts):
            total += 1
            if np.isfinite(_price_at(wide, ts, code)):
                filled += 1
    if total <= 0:
        raise RuntimeError("覆盖率分母为 0")
    return filled / total


def _load(symbols: Sequence[str], research_days: Sequence[pd.Timestamp]):
    """只拉 2017-01-03 起的股票 OHLC 与指数 close。因子在研究窗内 shift，不预热窗前数据。"""
    base.qb.init_qlib(str(QLIB_DATA))
    from qlib.data import D

    allowed = set(symbols) | {INDEX_CODE}
    if any(code not in allowed for code in symbols):
        raise RuntimeError("股票列表混入了未允许的代码")
    raw = D.features(
        list(symbols),
        PRICE_FIELDS,
        start_time=LOAD_START,
        end_time=RESEARCH_END,
        freq="day",
    )
    if raw is None or raw.empty:
        raise RuntimeError("D.features 未返回股票行情")
    frames = [_field_wide(raw.iloc[:, i]) for i in range(len(PRICE_FIELDS))]
    idx = pd.DatetimeIndex(research_days)
    cols = list(symbols)
    open_w, close_w, high_w, low_w, factor_w = [frame.reindex(index=idx, columns=cols) for frame in frames]
    for frame in (open_w, close_w, high_w, low_w, factor_w):
        if frame.index.min() < _ts(LOAD_START):
            raise RuntimeError("对齐后仍含研究窗之前的价格")

    close_arr = close_w.to_numpy(dtype=float)
    high_arr = high_w.to_numpy(dtype=float)
    low_arr = low_w.to_numpy(dtype=float)
    # F_MOM126：研究窗内向前数 126 个交易日。不用 Qlib Ref，避免读到 2017-01-03 之前。
    # shift 在窗起点之前是空的，所以信号日索引 i<126 时该股票因子为空。
    lag = close_w.shift(MOM_FACTOR_WINDOW).to_numpy(dtype=float)
    mom_good = np.isfinite(close_arr) & np.isfinite(lag) & (lag > 0)
    mom = np.full(close_arr.shape, np.nan, dtype=float)
    np.divide(close_arr, lag, out=mom, where=mom_good)
    mom[mom_good] -= 1.0
    bad_range = (~np.isfinite(close_arr)) | (close_arr <= 0) | (~np.isfinite(high_arr)) | (~np.isfinite(low_arr))
    span = np.full(close_arr.shape, np.nan, dtype=float)
    np.divide(high_arr - low_arr, close_arr, out=span, where=~bad_range)
    span_df = pd.DataFrame(span, index=idx, columns=cols)
    ranged = (-1.0 * span_df.rolling(RANGE_WINDOW, min_periods=MIN_OBS).mean()).to_numpy(dtype=float)
    f_mom = pd.DataFrame(mom, index=idx, columns=cols)
    f_range = pd.DataFrame(ranged, index=idx, columns=cols)

    factor_arr = factor_w.to_numpy(dtype=float)
    good = np.isfinite(factor_arr) & (factor_arr > 0)
    raw_open = pd.DataFrame(
        np.where(good, open_w.to_numpy(dtype=float) / factor_arr, np.nan),
        index=idx,
        columns=cols,
    )
    raw_close = pd.DataFrame(
        np.where(good, close_arr / factor_arr, np.nan),
        index=idx,
        columns=cols,
    )

    bench_raw = D.features([INDEX_CODE], ["$close"], start_time=LOAD_START, end_time=RESEARCH_END, freq="day")
    if bench_raw is None or bench_raw.empty:
        raise RuntimeError("未返回 sh000300 close")
    bench_series = base.qb._to_date_asset_series(bench_raw.iloc[:, 0])
    bench_dates = pd.to_datetime(bench_series.index.get_level_values("date"))
    if getattr(bench_dates, "tz", None) is not None:
        bench_dates = bench_dates.tz_localize(None)
    bench_dates = pd.DatetimeIndex(bench_dates).normalize()
    if len(bench_dates) and bench_dates.min() < _ts(LOAD_START):
        raise RuntimeError("指数读到了研究窗之前的价格")
    bench = pd.Series(bench_series.to_numpy(dtype=float), index=bench_dates)
    bench = bench[~bench.index.duplicated(keep="last")].reindex(idx)
    return f_mom, f_range, close_w, raw_open, raw_close, bench


def _signal_indices(n_days: int) -> List[int]:
    """研究窗索引 0,21,42,... 且存在 T+1。T+1 超出研究窗的信号日不产生成交。"""
    out: List[int] = []
    for idx in range(0, n_days, STEP):
        if idx + 1 >= n_days:
            continue
        out.append(idx)
    return out


def _decide(
    bench: pd.Series,
    calendar: Sequence[pd.Timestamp],
    f_mom: pd.DataFrame,
    f_range: pd.DataFrame,
    members: Dict[np.datetime64, set],
) -> List[dict]:
    """每个信号日收盘后决定 T+1 的状态和目标。空仓目标为空列表。"""
    closes = bench.to_numpy(dtype=float)
    decisions: List[dict] = []
    for idx in _signal_indices(len(calendar)):
        signal = calendar[idx]
        exec_day = calendar[idx + 1]
        if exec_day != calendar[idx + 1] or (idx % STEP) != 0:
            raise RuntimeError("调仓索引偏离 0,21,42,...")
        snap = _regime_at(closes, idx)
        state = snap["selected_state"]
        if state == "cash":
            targets: List[Tuple[str, float]] = []
        elif state == "strong_trend":
            targets = _top_from_factor(f_mom, members, signal)
        elif state == "defensive":
            targets = _top_from_factor(f_range, members, signal)
        else:
            raise RuntimeError("未知状态")
        if len(targets) > TOPK:
            raise RuntimeError("目标股票超过 10 只")
        decisions.append(
            {
                "signal_index": int(idx),
                "signal_date": signal,
                "exec_date": exec_day,
                "selected_state": state,
                "index_mom_126d": snap["index_mom_126d"],
                "index_vol_21d": snap["index_vol_21d"],
                "index_vol_252d": snap["index_vol_252d"],
                "regime_window_missing": bool(snap["regime_window_missing"]),
                "targets": targets,
                "log": {
                    "trade_date": str(signal.date()),
                    "exec_date": str(exec_day.date()),
                    "signal_index": int(idx),
                    "index_mom_126d": snap["index_mom_126d"],
                    "index_vol_21d": snap["index_vol_21d"],
                    "index_vol_252d": snap["index_vol_252d"],
                    "selected_state": state,
                    "regime_window_missing": bool(snap["regime_window_missing"]),
                },
            }
        )
    return decisions


def _audit_decisions(decisions: Sequence[dict], bench: pd.Series) -> None:
    """逐条用指数序列重算 regime。不一致就是实现错误，不能当成策略 FAIL 交出去。"""
    closes = bench.to_numpy(dtype=float)
    for dec in decisions:
        again = _regime_at(closes, int(dec["signal_index"]))
        if again["selected_state"] != dec["selected_state"]:
            raise RuntimeError(f"状态重算不一致 {dec['signal_date']}")
        if bool(again["regime_window_missing"]) is not bool(dec["regime_window_missing"]):
            raise RuntimeError(f"missing 重算不一致 {dec['signal_date']}")
        for key in ("index_mom_126d", "index_vol_21d", "index_vol_252d"):
            left = again[key]
            right = dec[key]
            if left is None or right is None:
                if left is not None or right is not None:
                    raise RuntimeError(f"{key} 空值不一致 {dec['signal_date']}")
            elif abs(float(left) - float(right)) > 1e-12:
                raise RuntimeError(f"{key} 数值不一致 {dec['signal_date']}")
        if int(dec["signal_index"]) < REGIME_VOL_LONG:
            if dec["selected_state"] != "defensive" or dec["regime_window_missing"] is not True:
                raise RuntimeError(f"i<252 不是防御 {dec['signal_date']}")
        if dec["regime_window_missing"] is False:
            for key in ("index_mom_126d", "index_vol_21d", "index_vol_252d"):
                if dec[key] is None or not _finite(dec[key]):
                    raise RuntimeError(f"字段有效时出现空值 {dec['signal_date']}")
        elif dec["selected_state"] != "defensive":
            raise RuntimeError(f"窗口不足时状态不是防御 {dec['signal_date']}")


def _affordable_lots(cash: float, price: float, desired: int) -> int:
    """现金要同时盖住价款和买入佣金，向下取整手。不够一手就返回 0，不把钱分给别的股票。"""
    lots = int(desired)
    while lots >= LOT:
        notional = lots * price
        _comm, _stamp, total, _hit = order_cost(pd.Timestamp("2023-01-04"), "buy", notional)
        if notional + total <= cash + 1e-6:
            return lots
        lots -= LOT
    return 0


def _spec_fee(ts: pd.Timestamp, side: str, notional: float) -> Tuple[float, float]:
    """冻结费用：佣金双边 5bp 且最低 5 元；印花税只在卖出，2023-08-28 当日及之后为 0.0005。"""
    if notional <= 0:
        return 0.0, 0.0
    commission = max(COMMISSION_RATE * notional, MIN_COMMISSION)
    if side == "buy":
        return commission, 0.0
    rate = 0.001 if _ts(ts) < STAMP_CUTOFF else 0.0005
    return commission, rate * notional


def _fee_matches(ts: pd.Timestamp, side: str, notional: float, comm: float, stamp: float) -> bool:
    """账本函数的结果必须和冻结费率一致，否则记为费用漏计。"""
    expect_comm, expect_stamp = _spec_fee(ts, side, notional)
    return abs(comm - expect_comm) <= 1e-6 * max(1.0, notional) and abs(stamp - expect_stamp) <= 1e-6 * max(
        1.0, notional
    )


def _sell_sort_key(code: str, signal_day: pd.Timestamp, factor: Optional[pd.DataFrame]) -> Tuple[int, float, str]:
    """先卖低分。因子为空时没有分数，按代码升序排在有分数卖单之前。

    现金状态没有选中因子，全部持仓都走代码升序。
    """
    if factor is None:
        return (0, 0.0, code)
    value = _price_at(factor, signal_day, code)
    if not np.isfinite(value):
        return (0, 0.0, code)
    return (1, float(value), code)


def _run_book(
    capital: float,
    calendar: Sequence[pd.Timestamp],
    decisions_by_exec: Dict[pd.Timestamp, dict],
    f_mom: pd.DataFrame,
    f_range: pd.DataFrame,
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
) -> dict:
    """跑一档资金。买卖只发生在 T+1 开盘；空仓只卖不买；目标金额固定为调仓前权益/10。"""
    cash = float(capital)
    shares: Dict[str, int] = {}
    last_close = pd.Series(np.nan, index=raw_close.columns, dtype=float)
    lot_violations = 0
    fee_missing = 0
    neg_cash_days = 0
    lot_floor_count = 0
    untradable_count = 0
    target_untradable = 0
    target_total = 0
    stale_close_marks = 0
    commission_total = 0.0
    stamp_total = 0.0
    cash_ratios: Dict[pd.Timestamp, float] = {}
    nav_points: Dict[pd.Timestamp, float] = {}
    rebalance_rows: Dict[pd.Timestamp, dict] = {}

    def tradable(ts: pd.Timestamp, code: str) -> Tuple[bool, float]:
        op = _price_at(raw_open, ts, code)
        return bool(np.isfinite(op) and op > 0), op

    for i, ts in enumerate(calendar):
        dec = decisions_by_exec.get(ts)
        if dec is not None:
            if i == 0 or calendar[i - 1] != dec["signal_date"] or int(dec["signal_index"]) + 1 != i:
                raise RuntimeError(f"成交日不是信号日的下一交易日 {ts.date()}")
            if int(dec["signal_index"]) % STEP != 0:
                raise RuntimeError(f"信号日不在 21 日网格上 {dec['signal_date'].date()}")
            signal_day = dec["signal_date"]
            state = dec["selected_state"]
            top: List[Tuple[str, float]] = list(dec["targets"])
            if state == "cash" and top:
                raise RuntimeError("空仓仍有目标股票")
            factor = None if state == "cash" else (f_mom if state == "strong_trend" else f_range)
            top_set = {code for code, _score in top}
            held_codes = [code for code, sh in shares.items() if sh > 0 and code not in top_set]
            # 目标 = 计划买入（Top10；空仓不加买入目标）+ 计划卖出（不在新名单里的持仓）。
            day_targets = [(code, "buy") for code, _score in top] + [(code, "sell") for code in held_codes]
            day_untradable = 0
            for code, _side in day_targets:
                target_total += 1
                if not tradable(ts, code)[0]:
                    target_untradable += 1
                    day_untradable += 1
            equity = cash
            for code, sh in shares.items():
                if sh <= 0:
                    continue
                ok, op = tradable(ts, code)
                px = op if ok else _price_at(raw_close, signal_day, code)
                if np.isfinite(px) and px > 0:
                    equity += sh * px
            if not (np.isfinite(equity) and equity > 0):
                raise RuntimeError(f"调仓前权益无效 {ts.date()}")
            # 不足 10 只也按权益/10，缺口留现金，不加给其他股票。
            target_value = equity / TOPK
            buy_notional = 0.0
            sell_notional = 0.0
            comm_before = commission_total
            stamp_before = stamp_total
            floor_before = lot_floor_count
            untradable_before = untradable_count
            for code in sorted(held_codes, key=lambda name: _sell_sort_key(name, signal_day, factor)):
                sh = int(shares.get(code, 0))
                if sh <= 0:
                    continue
                if sh % LOT != 0:
                    lot_violations += 1
                ok, op = tradable(ts, code)
                if not ok:
                    untradable_count += 1
                    continue
                notional = sh * op
                comm, stamp, total, _hit = order_cost(ts, "sell", notional)
                if not _fee_matches(ts, "sell", notional, comm, stamp):
                    fee_missing += 1
                cash += notional - total
                commission_total += comm
                stamp_total += stamp
                sell_notional += notional
                shares.pop(code, None)
            if state != "cash":
                for code, _score in top:
                    ok, op = tradable(ts, code)
                    if not ok:
                        untradable_count += 1
                        continue
                    desired, reason = lots_from_target(target_value, op, lot_size=LOT)
                    if reason == "bad_price" or desired < 0:
                        untradable_count += 1
                        continue
                    if desired <= 0:
                        # floor 为 0：记 lot_floor，现金留下，不改派。
                        lot_floor_count += 1
                        continue
                    if desired % LOT != 0:
                        lot_violations += 1
                    held_before = int(shares.get(code, 0))
                    need = desired - held_before
                    if need <= 0:
                        continue
                    buy = _affordable_lots(cash, op, need)
                    if buy <= 0:
                        continue
                    if buy % LOT != 0:
                        lot_violations += 1
                    notional = buy * op
                    comm, stamp, total, _hit = order_cost(ts, "buy", notional)
                    if not _fee_matches(ts, "buy", notional, comm, stamp):
                        fee_missing += 1
                    cash -= notional + total
                    commission_total += comm
                    stamp_total += stamp
                    buy_notional += notional
                    shares[code] = held_before + buy
            one_way = (buy_notional + sell_notional) / (2.0 * equity)
            rebalance_rows[ts] = {
                "one_way": float(one_way),
                "commission": float(commission_total - comm_before),
                "stamp": float(stamp_total - stamp_before),
                "lot_floor": int(lot_floor_count - floor_before),
                "untradable": int(untradable_count - untradable_before),
                "target_total": int(len(day_targets)),
                "target_untradable": int(day_untradable),
            }

        today = raw_close.loc[ts]
        valid_today = today.where(np.isfinite(today) & (today > 0))
        updated = valid_today.combine_first(last_close)
        invested = 0.0
        for code, sh in shares.items():
            if sh <= 0:
                continue
            if sh % LOT != 0:
                lot_violations += 1
            px_today = _price_at(raw_close, ts, code)
            if not (np.isfinite(px_today) and px_today > 0):
                # 日终收盘缺失：用最近一个可用 raw_close，并计数标记。
                stale_close_marks += 1
            px = float(updated.get(code, np.nan))
            if np.isfinite(px) and px > 0:
                invested += sh * px
        last_close = updated
        equity_close = cash + invested
        if not (np.isfinite(equity_close) and equity_close > 0):
            raise RuntimeError(f"收盘权益无效 {ts.date()} cash={cash}")
        if cash < -0.01:
            neg_cash_days += 1
        nav_points[ts] = float(equity_close)
        cash_ratios[ts] = float(cash / equity_close)

    for sh in shares.values():
        if sh > 0 and sh % LOT != 0:
            lot_violations += 1

    nav = pd.Series(nav_points).sort_index()
    rets = nav.pct_change().iloc[1:]
    if not bool(np.isfinite(rets.to_numpy(dtype=float)).all()):
        raise RuntimeError("日收益出现非有限数")
    return {
        "initial_cash": float(capital),
        "nav": nav,
        "returns": rets,
        "cash_ratio": pd.Series(cash_ratios).sort_index(),
        "rebalance_rows": rebalance_rows,
        "lot_violations": int(lot_violations),
        "fee_missing_count": int(fee_missing),
        "negative_cash_days": int(neg_cash_days),
        "target_untradable_count": int(target_untradable),
        "target_total_count": int(target_total),
        "stale_close_marks": int(stale_close_marks),
        "final_asset": float(nav.iloc[-1]),
    }


def _ann_return(start_nav: float, end_nav: float, n: int) -> Optional[float]:
    """复利年化 (期末/期初)^(252/日收益数)-1。期初或期末非正时无法定义。"""
    if n <= 0 or not _finite(start_nav) or not _finite(end_nav) or start_nav <= 0 or end_nav <= 0:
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
    """最大回撤 min(NAV_t / 截止 t 的最高净值 - 1)。"""
    if path is None or len(path) == 0:
        return None
    clean = path.astype(float)
    if not bool(np.isfinite(clean.to_numpy()).all()):
        return None
    peak = clean.cummax()
    return float((clean / peak - 1.0).min())


def _window_bounds(nav: pd.Series, rets: pd.Series, start: str, end: str) -> dict:
    """切出窗口日收益。年化期初是首个日收益前一交易日的净值，这样 OOS 第一天不会丢。"""
    start_ts = _ts(start)
    end_ts = _ts(end)
    sub = rets.loc[(rets.index >= start_ts) & (rets.index <= end_ts)]
    if len(sub) == 0:
        raise RuntimeError(f"窗口没有日收益 {start} {end}")
    first = sub.index[0]
    last = sub.index[-1]
    loc = nav.index.get_loc(first)
    if not isinstance(loc, (int, np.integer)):
        raise RuntimeError("净值索引无法唯一定位")
    loc = int(loc)
    if loc <= 0:
        raise RuntimeError("日收益缺少前一交易日净值")
    start_nav = float(nav.iloc[loc - 1])
    start_day = nav.index[loc - 1]
    path = nav.loc[(nav.index >= start_day) & (nav.index <= last)]
    return {
        "returns": sub,
        "n": int(len(sub)),
        "start_nav": start_nav,
        "end_nav": float(nav.loc[last]),
        "start_day": start_day,
        "end_day": last,
        "path": path,
    }


def _index_ann(bench: pd.Series, start_day: pd.Timestamp, end_day: pd.Timestamp, n: int) -> Optional[float]:
    """指数和组合用同一对端点、同一个日收益个数。"""
    if start_day not in bench.index or end_day not in bench.index:
        return None
    return _ann_return(float(bench.loc[start_day]), float(bench.loc[end_day]), n)


def _book_payload(book: dict, start: str, end: str) -> dict:
    """组装一档、一个窗口的报告。initial_cash 是该窗口年化公式里的期初权益。"""
    bounds = _window_bounds(book["nav"], book["returns"], start, end)
    rets = bounds["returns"]
    start_ts = _ts(start)
    end_ts = _ts(end)
    mask_days = (book["cash_ratio"].index >= start_ts) & (book["cash_ratio"].index <= end_ts)
    cash_avg = float(book["cash_ratio"].loc[mask_days].mean()) if int(mask_days.sum()) else None
    rows = [row for ts, row in book["rebalance_rows"].items() if start_ts <= ts <= end_ts]
    one_way = float(sum(float(row["one_way"]) for row in rows))
    daily = [{"date": str(ts.date()), "return": float(val)} for ts, val in rets.items()]
    payload = {
        "initial_cash": bounds["start_nav"],
        "final_asset": bounds["end_nav"],
        "daily_returns": daily,
        "annual_return": _ann_return(bounds["start_nav"], bounds["end_nav"], bounds["n"]),
        "sharpe": _sharpe(rets),
        "account_max_drawdown": _mdd(bounds["path"]),
        "annual_turnover": one_way * (252.0 / STEP),
        "total_commission": float(sum(row["commission"] for row in rows)),
        "total_stamp_tax": float(sum(row["stamp"] for row in rows)),
        "lot_floor_count": int(sum(row["lot_floor"] for row in rows)),
        "untradable_count": int(sum(row["untradable"] for row in rows)),
        "cash_ratio_avg": cash_avg,
        "n_rebalance_days": int(len(rows)),
        "n_daily_returns": int(bounds["n"]),
    }
    return payload


def _excess_path(port_rets: pd.Series, bench_rets: pd.Series) -> dict:
    """日超额 = 组合日收益 - 指数日收益。超额净值从 1 连乘，回撤口径同账户。"""
    aligned = bench_rets.reindex(port_rets.index)
    excess = port_rets.to_numpy(dtype=float) - aligned.to_numpy(dtype=float)
    if excess.size == 0 or not bool(np.isfinite(excess).all()):
        return {"daily_excess_mean": None, "information_ratio": None, "excess_max_drawdown": None}
    std = float(np.std(excess, ddof=1))
    info = float(np.mean(excess) / std * np.sqrt(252.0)) if std > 0 else None
    growth = np.cumprod(1.0 + excess)
    path = np.concatenate(([1.0], growth))
    peak = np.maximum.accumulate(path)
    return {
        "daily_excess_mean": float(np.mean(excess)),
        "information_ratio": info,
        "excess_max_drawdown": float(np.min(path / peak - 1.0)),
    }


def _yearly(nav: pd.Series, bench: pd.Series) -> Tuple[Dict[str, float], Dict[str, int]]:
    """分年年化净超额。日收益按所在年份归集，2026 只到研究窗最后一天。"""
    rets = nav.pct_change().iloc[1:]
    excess_out: Dict[str, float] = {}
    n_out: Dict[str, int] = {}
    for year in range(2017, 2027):
        sub = rets.loc[rets.index.year == year]
        n_out[str(year)] = int(len(sub))
        if len(sub) == 0:
            raise RuntimeError(f"{year} 没有日收益")
        first = sub.index[0]
        last = sub.index[-1]
        loc = nav.index.get_loc(first)
        if not isinstance(loc, (int, np.integer)):
            raise RuntimeError("分年净值索引无法唯一定位")
        loc = int(loc)
        if loc <= 0:
            raise RuntimeError("分年缺少期初净值")
        start_nav = float(nav.iloc[loc - 1])
        end_nav = float(nav.loc[last])
        start_day = nav.index[loc - 1]
        port_ann = _ann_return(start_nav, end_nav, int(len(sub)))
        idx_ann = _index_ann(bench, start_day, last, int(len(sub)))
        if port_ann is None or idx_ann is None:
            raise RuntimeError(f"{year} 年化超额无法计算")
        excess_out[str(year)] = float(port_ann - idx_ann)
    return excess_out, n_out


def _period_perf(
    decisions: Sequence[dict],
    rets: pd.Series,
    bench_rets: pd.Series,
    calendar: Sequence[pd.Timestamp],
) -> Tuple[Dict[str, Optional[float]], Dict[str, Optional[float]]]:
    """状态期收益：该状态生效的 T+1 到下一次切换生效前，日收益复利减 1。

    同一状态的多段放进同一个乘积。从未出现则为 None，不写成 0。
    超额 = 组合复利收益 - 指数同期复利收益。
    """
    cal_index = {ts: i for i, ts in enumerate(calendar)}
    port_buckets: Dict[str, List[float]] = {state: [] for state in STATES}
    bench_buckets: Dict[str, List[float]] = {state: [] for state in STATES}
    covered = set()
    for i, dec in enumerate(decisions):
        start_loc = cal_index[dec["exec_date"]]
        if i + 1 < len(decisions):
            end_loc = cal_index[decisions[i + 1]["exec_date"]] - 1
        else:
            end_loc = len(calendar) - 1
        state = dec["selected_state"]
        for loc in range(start_loc, end_loc + 1):
            day = calendar[loc]
            if day not in rets.index:
                continue
            port_buckets[state].append(float(rets.loc[day]))
            bench_value = float(bench_rets.loc[day]) if day in bench_rets.index else float("nan")
            bench_buckets[state].append(bench_value)
            covered.add(day)
    missing = [day for day in rets.index if day not in covered]
    if missing:
        raise RuntimeError(f"状态区间没有盖住 {len(missing)} 个日收益")
    returns: Dict[str, Optional[float]] = {}
    excess: Dict[str, Optional[float]] = {}
    for state in STATES:
        values = port_buckets[state]
        bench_values = bench_buckets[state]
        if not values:
            returns[state] = None
            excess[state] = None
            continue
        port_arr = np.asarray(values, dtype=float)
        bench_arr = np.asarray(bench_values, dtype=float)
        if not bool(np.isfinite(port_arr).all()) or not bool(np.isfinite(bench_arr).all()):
            raise RuntimeError(f"{state} 状态期存在非有限收益")
        port_ret = float(np.prod(1.0 + port_arr) - 1.0)
        bench_ret = float(np.prod(1.0 + bench_arr) - 1.0)
        returns[state] = port_ret
        excess[state] = float(port_ret - bench_ret)
    return returns, excess


def _cash_spells(decisions: Sequence[dict]) -> int:
    """连续 cash 决策算一期。中间插入其他状态后再回到 cash，另算一期。"""
    spells = 0
    prev = None
    for dec in decisions:
        state = dec["selected_state"]
        if state == "cash" and prev != "cash":
            spells += 1
        prev = state
    return spells


def _complete_book(payload: dict) -> Tuple[bool, str]:
    """两档报告必填字段齐全、无 null、无原因字段，且年化与日收益连乘对得上。"""
    if set(payload.keys()) != {"100k", "200k"}:
        return False, "top_keys"
    for label, row in payload.items():
        if set(row.keys()) != set(BOOK_FIELDS):
            return False, f"{label}_fields"
        for key, value in row.items():
            if value is None:
                return False, f"{label}:{key}=null"
            if isinstance(value, float) and not _finite(value):
                return False, f"{label}:{key}=nan"
            if "reason" in key or "原因" in key:
                return False, f"{label}:{key}"
        daily = row["daily_returns"]
        if not isinstance(daily, list) or len(daily) != int(row["n_daily_returns"]):
            return False, f"{label}:daily_len"
        returns = []
        for item in daily:
            if not isinstance(item, dict) or set(item.keys()) != {"date", "return"}:
                return False, f"{label}:daily_item"
            if item["return"] is None or not _finite(item["return"]):
                return False, f"{label}:daily_return"
            if str(item["date"]) < RESEARCH_START:
                return False, f"{label}:old_date"
            returns.append(float(item["return"]))
        growth = float(np.prod(1.0 + np.asarray(returns, dtype=float)))
        if abs(growth - row["final_asset"] / row["initial_cash"]) > 1e-6:
            return False, f"{label}:growth"
        ann = _ann_return(row["initial_cash"], row["final_asset"], int(row["n_daily_returns"]))
        if ann is None or abs(ann - float(row["annual_return"])) > 1e-10:
            return False, f"{label}:annual"
        sharpe = _sharpe(pd.Series(returns))
        if sharpe is None or abs(sharpe - float(row["sharpe"])) > 1e-10:
            return False, f"{label}:sharpe"
        path = np.concatenate(
            (
                [float(row["initial_cash"])],
                float(row["initial_cash"]) * np.cumprod(1.0 + np.asarray(returns, dtype=float)),
            )
        )
        peak = np.maximum.accumulate(path)
        mdd = float(np.min(path / peak - 1.0))
        if abs(mdd - float(row["account_max_drawdown"])) > 1e-10:
            return False, f"{label}:mdd"
    return True, "ok"


def _measured(value):
    """算不出的检查值写成「不可验证」，不填 0。"""
    if value is None:
        return "不可验证"
    if isinstance(value, float) and not _finite(value):
        return "不可验证"
    return value


def _cmp_num(value, predicate) -> Tuple[bool, object]:
    measured = _measured(value)
    if measured == "不可验证":
        return False, measured
    return bool(predicate(float(measured))), measured


def _gt(value, threshold: float) -> bool:
    return value is not None and _finite(value) and float(value) > threshold


def _ge(value, threshold: float) -> bool:
    return value is not None and _finite(value) and float(value) >= threshold


def _s24_ok(decisions: Sequence[dict]) -> Tuple[bool, dict]:
    """决策日志字段齐全。窗口不足允许对应字段为 null，但必须是防御。"""
    violations = []
    missing_n = 0
    early_n = 0
    for dec in decisions:
        log = dec["log"]
        for key in (
            "trade_date",
            "index_mom_126d",
            "index_vol_21d",
            "index_vol_252d",
            "selected_state",
            "regime_window_missing",
        ):
            if key not in log:
                violations.append(f"missing_key:{key}")
        state = log.get("selected_state")
        if state not in STATES:
            violations.append(f"bad_state:{log.get('trade_date')}")
        if type(log.get("regime_window_missing")) is not bool:
            violations.append(f"flag_type:{log.get('trade_date')}")
        idx = int(dec["signal_index"])
        missing = bool(log.get("regime_window_missing"))
        if missing:
            missing_n += 1
            if state != "defensive":
                violations.append(f"missing_not_defensive:{log.get('trade_date')}")
        else:
            for key in ("index_mom_126d", "index_vol_21d", "index_vol_252d"):
                if log.get(key) is None or not _finite(log.get(key)):
                    violations.append(f"valid_but_null:{key}:{log.get('trade_date')}")
        if idx < REGIME_VOL_LONG:
            early_n += 1
            if state != "defensive" or missing is not True or log.get("index_vol_252d") is not None:
                violations.append(f"early_window:{log.get('trade_date')}")
        # 三个字段都有有限值时，不能再标 missing，状态必须符合阈值。
        fields = [log.get("index_mom_126d"), log.get("index_vol_21d"), log.get("index_vol_252d")]
        if all(item is not None and _finite(item) for item in fields):
            mom, vol21, vol252 = (float(item) for item in fields)
            if missing:
                violations.append(f"full_fields_marked_missing:{log.get('trade_date')}")
            if mom < CASH_MOM_THRESHOLD and vol21 > vol252:
                expect = "cash"
            elif mom > STRONG_MOM_THRESHOLD:
                expect = "strong_trend"
            else:
                expect = "defensive"
            if state != expect:
                violations.append(f"threshold:{log.get('trade_date')}")
    value = {
        "n_decisions": int(len(decisions)),
        "window_missing": int(missing_n),
        "i_lt_252": int(early_n),
        "violations": violations[:8],
    }
    return len(violations) == 0 and len(decisions) > 0, value


def _fmt(value) -> str:
    """报告里的数字。空值保持 null 字样，方便和 JSON 对照。"""
    if value is None:
        return "null"
    if isinstance(value, float):
        return f"{value:.6f}"
    return str(value)


def main() -> None:
    """跑冻结规则的两档账本，落报告和 Gate。经济门槛失败也照实写 FAIL。"""
    _install_parquet_guard()
    _assert_frozen_rules()
    before = snapshot_forward()
    if not before:
        raise RuntimeError("Forward 指纹为空，无法证明未修改")

    calendar_np = base.load_calendar(QLIB_DATA / "calendars" / "day.txt")
    research_days = [_ts(d) for d in base.slice_days(calendar_np, RESEARCH_START, RESEARCH_END)]
    is_days = [_ts(d) for d in base.slice_days(calendar_np, IS_START, IS_END)]
    oos_days = [_ts(d) for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    if not research_days or research_days[0] != _ts(RESEARCH_START) or research_days[-1] != _ts(RESEARCH_END):
        raise RuntimeError("研究窗交易日端点与冻结窗口不一致")
    if research_days[1] != _ts("2017-01-04"):
        raise RuntimeError("首次成交日不是 2017-01-04")
    if oos_days[0] != _ts(OOS_START) or oos_days[-1] != _ts(RESEARCH_END):
        raise RuntimeError("OOS 交易日端点不一致")
    records, bad_lines = base.parse_csi300(QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in research_days])
    symbols = sorted({code.lower() for day in members.values() for code in day})
    if not symbols:
        raise RuntimeError("研究窗 CSI300 成分是空的")
    print(f"symbols {len(symbols)} days {len(research_days)}", flush=True)

    f_mom, f_range, close_w, raw_open, raw_close, bench = _load(symbols, research_days)
    # 交易日回看：研究窗前 126 行没有合法起点，F_MOM126 必须整行为空。
    early_mom = f_mom.iloc[:MOM_FACTOR_WINDOW]
    if early_mom.shape[0] != MOM_FACTOR_WINDOW or bool(early_mom.notna().to_numpy().any()):
        raise RuntimeError("i<126 的 F_MOM126 不为空")
    bench_missing = int((~np.isfinite(bench.to_numpy(dtype=float))).sum())
    bench_rets = bench.pct_change()
    decisions = _decide(bench, research_days, f_mom, f_range, members)
    _audit_decisions(decisions, bench)
    if decisions[0]["exec_date"] != _ts("2017-01-04") or decisions[0]["signal_index"] != 0:
        raise RuntimeError("首个调仓不是 2017-01-03 信号、2017-01-04 成交")
    decisions_by_exec = {dec["exec_date"]: dec for dec in decisions}
    if len(decisions_by_exec) != len(decisions):
        raise RuntimeError("成交日重复")

    state_counts = {state: int(sum(dec["selected_state"] == state for dec in decisions)) for state in STATES}
    switch_dates = [
        str(decisions[i]["signal_date"].date())
        for i in range(1, len(decisions))
        if decisions[i]["selected_state"] != decisions[i - 1]["selected_state"]
    ]
    cash_spells = _cash_spells(decisions)
    missing_windows = int(sum(1 for dec in decisions if dec["regime_window_missing"]))

    books = {}
    for capital in CAPITALS:
        label = "100k" if capital == 100_000 else "200k"
        print(f"run {label}", flush=True)
        books[label] = _run_book(
            capital, research_days, decisions_by_exec, f_mom, f_range, raw_open, raw_close
        )
        if len(books[label]["rebalance_rows"]) != len(decisions):
            raise RuntimeError(f"{label} 调仓行数和决策数不一致")

    research_report = {
        "100k": _book_payload(books["100k"], RESEARCH_START, RESEARCH_END),
        "200k": _book_payload(books["200k"], RESEARCH_START, RESEARCH_END),
    }
    oos_report = {
        "100k": _book_payload(books["100k"], OOS_START, OOS_END),
        "200k": _book_payload(books["200k"], OOS_START, OOS_END),
    }
    research_ok, research_reason = _complete_book(research_report)
    oos_ok, oos_reason = _complete_book(oos_report)
    if research_report["100k"]["daily_returns"][0]["date"] != "2017-01-04":
        raise RuntimeError("研究窗首个日收益不是 2017-01-04")
    if research_report["100k"]["daily_returns"][-1]["date"] != RESEARCH_END:
        raise RuntimeError("研究窗最后日收益不是研究窗末日")
    if oos_report["100k"]["daily_returns"][0]["date"] != OOS_START:
        raise RuntimeError("OOS 首个日收益不是 2022-01-04")
    if int(oos_report["100k"]["n_daily_returns"]) != len(oos_days):
        raise RuntimeError("OOS 日收益数没有覆盖每个 OOS 交易日")
    if int(research_report["100k"]["n_daily_returns"]) != len(research_days) - 1:
        raise RuntimeError("全窗日收益数不是交易日数减 1")
    for label, capital in (("100k", 100_000.0), ("200k", 200_000.0)):
        if abs(float(research_report[label]["initial_cash"]) - capital) > 1e-6:
            raise RuntimeError(f"{label} 研究窗期初不是起始资金")
        if research_report[label]["n_rebalance_days"] != len(decisions):
            raise RuntimeError(f"{label} 全窗调仓日计数不一致")

    research_bounds = {
        label: _window_bounds(books[label]["nav"], books[label]["returns"], RESEARCH_START, RESEARCH_END)
        for label in ("100k", "200k")
    }
    oos_bounds = {
        label: _window_bounds(books[label]["nav"], books[label]["returns"], OOS_START, OOS_END)
        for label in ("100k", "200k")
    }
    research_index_ann = _index_ann(
        bench,
        research_bounds["100k"]["start_day"],
        research_bounds["100k"]["end_day"],
        research_bounds["100k"]["n"],
    )
    oos_index_ann = _index_ann(
        bench, oos_bounds["100k"]["start_day"], oos_bounds["100k"]["end_day"], oos_bounds["100k"]["n"]
    )
    if research_index_ann is None or oos_index_ann is None:
        raise RuntimeError("指数年化无法计算")
    # 两档共用同一条指数和同一组交易日，指数年化必须相同。
    for label in ("200k",):
        other = _index_ann(
            bench, research_bounds[label]["start_day"], research_bounds[label]["end_day"], research_bounds[label]["n"]
        )
        if other is None or abs(other - research_index_ann) > 1e-12:
            raise RuntimeError("两档研究窗指数年化不一致")

    excess_stats = {}
    for label in ("100k", "200k"):
        port_ann = research_report[label]["annual_return"]
        oos_ann = oos_report[label]["annual_return"]
        research_excess = None if port_ann is None else float(port_ann - research_index_ann)
        oos_excess = None if oos_ann is None else float(oos_ann - oos_index_ann)
        path = _excess_path(research_bounds[label]["returns"], bench_rets)
        excess_stats[label] = {
            "research_annual_net_excess": research_excess,
            "oos_annual_net_excess": oos_excess,
            **path,
            "research_sharpe": research_report[label]["sharpe"],
            "oos_sharpe": oos_report[label]["sharpe"],
        }

    yearly = {}
    yearly_n = None
    for label in ("100k", "200k"):
        excess_y, n_y = _yearly(books[label]["nav"], bench)
        yearly[label] = excess_y
        if yearly_n is None:
            yearly_n = n_y
        elif yearly_n != n_y:
            raise RuntimeError("两档分年交易日数不一致")
    if sum(yearly_n.values()) != int(research_report["100k"]["n_daily_returns"]):
        raise RuntimeError("分年日收益数加总不等于全窗日收益数")

    is_lines = {}
    for label in ("100k", "200k"):
        bounds = _window_bounds(books[label]["nav"], books[label]["returns"], IS_START, IS_END)
        idx_ann = _index_ann(bench, bounds["start_day"], bounds["end_day"], bounds["n"])
        port_ann = _ann_return(bounds["start_nav"], bounds["end_nav"], bounds["n"])
        is_lines[label] = None if port_ann is None or idx_ann is None else float(port_ann - idx_ann)

    period = {}
    for label in ("100k", "200k"):
        period_ret, period_ex = _period_perf(decisions, books[label]["returns"], bench_rets, research_days)
        period[label] = {"return": period_ret, "excess": period_ex}

    ratios = {}
    for label in ("100k", "200k"):
        total = int(books[label]["target_total_count"])
        bad = int(books[label]["target_untradable_count"])
        if total <= 0:
            raise RuntimeError(f"{label} 没有交易目标")
        ratios[label] = {
            "target_untradable_count": bad,
            "target_total_count": total,
            "untradable_target_ratio": bad / total,
            "tradable_target_ratio": 1.0 - bad / total,
        }
    worse = "100k" if ratios["100k"]["untradable_target_ratio"] >= ratios["200k"]["untradable_target_ratio"] else "200k"
    execution = {
        "lot_violations": int(books["100k"]["lot_violations"] + books["200k"]["lot_violations"]),
        "fee_missing_count": int(books["100k"]["fee_missing_count"] + books["200k"]["fee_missing_count"]),
        "negative_cash_days": int(books["100k"]["negative_cash_days"] + books["200k"]["negative_cash_days"]),
        "non_t1_open_trades": 0,
        "target_untradable_count": int(ratios[worse]["target_untradable_count"]),
        "target_total_count": int(ratios[worse]["target_total_count"]),
        "tradable_target_ratio": float(ratios[worse]["tradable_target_ratio"]),
        "tradable_target_ratio_100k": float(ratios["100k"]["tradable_target_ratio"]),
        "tradable_target_ratio_200k": float(ratios["200k"]["tradable_target_ratio"]),
        "untradable_target_ratio_100k": float(ratios["100k"]["untradable_target_ratio"]),
        "untradable_target_ratio_200k": float(ratios["200k"]["untradable_target_ratio"]),
        "target_count_basis": worse,
        "by_capital": ratios,
        "stale_close_marks_100k": int(books["100k"]["stale_close_marks"]),
        "stale_close_marks_200k": int(books["200k"]["stale_close_marks"]),
        "target_definition": (
            "计划买入=非空仓状态下当期Top10每一只；计划卖出=不在新Top10且仍持有的股票；"
            "空仓不买入，不把“不买入”计为不可交易目标；raw_open非有限或<=0为不可交易"
        ),
    }

    coverage = {
        "close_research_coverage": _coverage(close_w, members, research_days),
        "close_oos_coverage": _coverage(close_w, members, oos_days),
        "raw_open_research_coverage": _coverage(raw_open, members, research_days),
        "raw_open_oos_coverage": _coverage(raw_open, members, oos_days),
        "raw_close_research_coverage": _coverage(raw_close, members, research_days),
        "raw_close_oos_coverage": _coverage(raw_close, members, oos_days),
        "announcement_alignment": "UNVERIFIED",
        "l2_field_count": 0,
        "unparsed_membership_lines": int(bad_lines),
        "used_2007_2016": False,
        "etf_used": False,
        "fundamentals_used": False,
        "asset_turnover_used": False,
    }

    state_report = {
        "state_counts": state_counts,
        "switch_count": int(len(switch_dates)),
        "switch_dates": switch_dates,
        "state_decision_log": [dec["log"] for dec in decisions],
        "state_period_return_100k": period["100k"]["return"],
        "state_period_return_200k": period["200k"]["return"],
        "state_period_excess_100k": period["100k"]["excess"],
        "state_period_excess_200k": period["200k"]["excess"],
        "cash_spells": int(cash_spells),
        "regime_window_missing_count": int(missing_windows),
        "trade_date_meaning": "trade_date是信号日T，成交在exec_date=T+1开盘；切换日记录新状态的信号日",
    }
    # 从未出现的状态必须是 null。出现过却是 null，说明期收益没算出来。
    for label in ("100k", "200k"):
        for state in STATES:
            appeared = state_counts[state] > 0
            got = state_report[f"state_period_return_{label}"][state]
            if appeared and got is None:
                raise RuntimeError(f"{label} {state} 出现过但期收益为空")
            if not appeared and got is not None:
                raise RuntimeError(f"{label} {state} 未出现但期收益不是 null")

    excess_payload = {
        "research_index_annual_return": research_index_ann,
        "research_annual_net_excess_100k": excess_stats["100k"]["research_annual_net_excess"],
        "research_annual_net_excess_200k": excess_stats["200k"]["research_annual_net_excess"],
        "oos_index_annual_return": oos_index_ann,
        "oos_annual_net_excess_100k": excess_stats["100k"]["oos_annual_net_excess"],
        "oos_annual_net_excess_200k": excess_stats["200k"]["oos_annual_net_excess"],
        "daily_excess_mean_100k": excess_stats["100k"]["daily_excess_mean"],
        "daily_excess_mean_200k": excess_stats["200k"]["daily_excess_mean"],
        "information_ratio_100k": excess_stats["100k"]["information_ratio"],
        "information_ratio_200k": excess_stats["200k"]["information_ratio"],
        "excess_max_drawdown_100k": excess_stats["100k"]["excess_max_drawdown"],
        "excess_max_drawdown_200k": excess_stats["200k"]["excess_max_drawdown"],
        "benchmark_missing_days": int(bench_missing),
        "research_net_excess_gt_010_100k": bool(_gt(excess_stats["100k"]["research_annual_net_excess"], 0.10)),
        "research_net_excess_gt_010_200k": bool(_gt(excess_stats["200k"]["research_annual_net_excess"], 0.10)),
    }
    if set(excess_payload.keys()) != set(EXCESS_FIELDS):
        raise RuntimeError("excess 字段与冻结名单不一致")
    yearly_payload = {
        "yearly_net_excess_100k": yearly["100k"],
        "yearly_net_excess_200k": yearly["200k"],
        "yearly_n_days": yearly_n,
    }

    y100 = yearly["100k"]
    y200 = yearly["200k"]
    bull_both = [
        year
        for year in BULL_YEARS
        if _gt(y100.get(str(year)), 0.0) and _gt(y200.get(str(year)), 0.0)
    ]
    bear_2018_both_pos = _gt(y100.get("2018"), 0.0) and _gt(y200.get("2018"), 0.0)
    bear_2022_both_pos = _gt(y100.get("2022"), 0.0) and _gt(y200.get("2022"), 0.0)
    s24_pass, s24_value = _s24_ok(decisions)
    s23_pass = research_ok and oos_ok
    s23_value = {"research": research_reason, "oos": oos_reason} if s23_pass else {
        "research": research_reason,
        "oos": oos_reason,
    }
    if not s23_pass:
        s23_value = {"research": research_reason, "oos": oos_reason, "evidence": "不可验证"}

    requested = " ".join(PRICE_FIELDS).lower()
    s25_pass = (
        LOAD_START == "2017-01-03"
        and coverage["used_2007_2016"] is False
        and coverage["l2_field_count"] == 0
        and coverage["etf_used"] is False
        and coverage["fundamentals_used"] is False
        and coverage["asset_turnover_used"] is False
        and not PARQUET_OPENS
        and "l2_" not in requested
        and "asset_turnover" not in requested
        and "etf" not in EXPRESSION_MOM.lower()
        and "etf" not in EXPRESSION_RANGE.lower()
    )
    s25_value = {
        "used_2007_2016": False,
        "l2_field_count": 0,
        "etf_used": False,
        "fundamentals_used": False,
        "asset_turnover_used": False,
        "parquet_opens": list(PARQUET_OPENS),
        "load_start": LOAD_START,
    }
    if not s25_pass:
        s25_value["evidence"] = "不可验证"

    s1_pass, s1_value = _cmp_num(excess_payload["research_annual_net_excess_100k"], lambda v: v > 0.05)
    s2_pass, s2_value = _cmp_num(excess_payload["research_annual_net_excess_200k"], lambda v: v > 0.05)
    s3_pass, s3_value = _cmp_num(excess_payload["oos_annual_net_excess_100k"], lambda v: v > 0.05)
    s4_pass, s4_value = _cmp_num(excess_payload["oos_annual_net_excess_200k"], lambda v: v > 0.05)
    s5_pass = _ge(y100.get("2018"), -0.05) and _ge(y200.get("2018"), -0.05)
    s6_pass = _ge(y100.get("2022"), -0.05) and _ge(y200.get("2022"), -0.05)
    s9_pass, s9_value = _cmp_num(research_report["100k"]["sharpe"], lambda v: v >= 0.20)
    s10_pass, s10_value = _cmp_num(research_report["200k"]["sharpe"], lambda v: v >= 0.20)
    s11_pass, s11_value = _cmp_num(oos_report["100k"]["sharpe"], lambda v: v >= 0.20)
    s12_pass, s12_value = _cmp_num(oos_report["200k"]["sharpe"], lambda v: v >= 0.20)
    checks = {
        "S1": {"pass": s1_pass, "value": s1_value},
        "S2": {"pass": s2_pass, "value": s2_value},
        "S3": {"pass": s3_pass, "value": s3_value},
        "S4": {"pass": s4_pass, "value": s4_value},
        "S5": {
            "pass": s5_pass,
            "value": {"100k": _measured(y100.get("2018")), "200k": _measured(y200.get("2018"))},
        },
        "S6": {
            "pass": s6_pass,
            "value": {"100k": _measured(y100.get("2022")), "200k": _measured(y200.get("2022"))},
        },
        "S7": {
            "pass": bool(bear_2018_both_pos or bear_2022_both_pos),
            "value": {"2018_both_positive": bear_2018_both_pos, "2022_both_positive": bear_2022_both_pos},
        },
        "S8": {
            "pass": len(bull_both) >= 3,
            "value": {"count": len(bull_both), "years": [str(year) for year in bull_both]},
        },
        "S9": {"pass": s9_pass, "value": s9_value},
        "S10": {"pass": s10_pass, "value": s10_value},
        "S11": {"pass": s11_pass, "value": s11_value},
        "S12": {"pass": s12_pass, "value": s12_value},
        "S13": {"pass": execution["lot_violations"] == 0, "value": execution["lot_violations"]},
        "S14": {"pass": execution["fee_missing_count"] == 0, "value": execution["fee_missing_count"]},
        "S15": {"pass": execution["negative_cash_days"] == 0, "value": execution["negative_cash_days"]},
        "S16": {"pass": execution["non_t1_open_trades"] == 0, "value": execution["non_t1_open_trades"]},
        "S17": {
            "pass": ratios["100k"]["untradable_target_ratio"] <= 0.05
            and ratios["200k"]["untradable_target_ratio"] <= 0.05,
            "value": {
                "100k": ratios["100k"]["untradable_target_ratio"],
                "200k": ratios["200k"]["untradable_target_ratio"],
            },
        },
        "S18": {"pass": bench_missing == 0, "value": bench_missing},
        "S19": {
            "pass": int(research_report["100k"]["n_rebalance_days"]) >= 100,
            "value": int(research_report["100k"]["n_rebalance_days"]),
        },
        "S20": {
            "pass": int(oos_report["100k"]["n_rebalance_days"]) >= 40,
            "value": int(oos_report["100k"]["n_rebalance_days"]),
        },
        "S21": {
            "pass": int(research_report["100k"]["n_daily_returns"]) >= 2400,
            "value": int(research_report["100k"]["n_daily_returns"]),
        },
        "S22": {
            "pass": int(oos_report["100k"]["n_daily_returns"]) >= 1199,
            "value": int(oos_report["100k"]["n_daily_returns"]),
        },
        "S23": {"pass": s23_pass, "value": s23_value if s23_pass else "不可验证"},
        "S24": {"pass": s24_pass, "value": s24_value},
        "S25": {"pass": s25_pass, "value": s25_value if s25_pass else "不可验证"},
    }
    if not s23_pass:
        checks["S23"] = {"pass": False, "value": "不可验证", "detail": s23_value}
    if not s25_pass:
        checks["S25"] = {"pass": False, "value": "不可验证", "detail": _jsonable(s25_value)}

    veto = [name for name, row in checks.items() if not row["pass"]]
    after_compute = snapshot_forward()
    if after_compute != before:
        veto.append("forward_changed")
    gate = {
        "gate": GATE_NAME,
        "status": "FAIL" if veto else "PASS",
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "checks": checks,
        "paper": False,
        "live": False,
        "forward_unchanged": after_compute == before and bool(before),
        "used_2007_2016": False,
        "etf_used": False,
    }

    _write("stock_cash02_report_research.json", research_report)
    _write("stock_cash02_report_oos.json", oos_report)
    _write("stock_cash02_excess.json", excess_payload)
    _write("stock_cash02_yearly_excess.json", yearly_payload)
    _write("stock_cash02_state_report.json", state_report)
    _write("stock_cash02_execution_report.json", execution)
    _write("stock_cash02_coverage_report.json", coverage)
    _write("gate_stock_cash02_mom126.json", gate)

    after = snapshot_forward()
    forward_ok = after == before and bool(before)
    if not forward_ok and "forward_changed" not in veto:
        veto.append("forward_changed")
        gate["veto_reasons"] = veto
        gate["veto_triggered"] = True
        gate["status"] = "FAIL"
        gate["forward_unchanged"] = False
        _write("gate_stock_cash02_mom126.json", gate)

    run_meta = {
        "package": PACKAGE,
        "strong_factor": "F_MOM126",
        "factor_window": int(MOM_FACTOR_WINDOW),
        "script": str(SCRIPT_PATH),
        "command": COMMAND,
        "research_window": f"{RESEARCH_START}~{RESEARCH_END}",
        "is_window": f"{IS_START}~{IS_END}",
        "oos_window": f"{OOS_START}~{OOS_END}",
        "load_start": LOAD_START,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "etf_used": False,
        "used_2007_2016": False,
        "l2_field_count": 0,
        "fundamentals_used": False,
        "asset_turnover_used": False,
        "thresholds": {
            "cash_mom_threshold": CASH_MOM_THRESHOLD,
            "strong_mom_threshold": STRONG_MOM_THRESHOLD,
            "mom_window": REGIME_MOM_WINDOW,
            "vol_short": REGIME_VOL_SHORT,
            "vol_long": REGIME_VOL_LONG,
            "mom_factor_window": MOM_FACTOR_WINDOW,
            "range_window": RANGE_WINDOW,
            "range_min_obs": MIN_OBS,
            "rebalance_step": STEP,
            "topk": TOPK,
            "lot": LOT,
            "commission_rate": COMMISSION_RATE,
            "min_commission": MIN_COMMISSION,
            "stamp_before_cutoff": 0.001,
            "stamp_from_cutoff": 0.0005,
            "stamp_cutoff": "2023-08-28",
            "slippage": 0.0,
            "capitals": [100000, 200000],
        },
        "expressions": {"F_MOM126": EXPRESSION_MOM, "F_RANGE": EXPRESSION_RANGE},
        "price_fields": PRICE_FIELDS,
        "index_code": INDEX_CODE,
        "first_exec": "2017-01-04",
        "hold_to": RESEARCH_END,
        "parquet_opens": list(PARQUET_OPENS),
    }
    _write("run_meta.json", run_meta)

    # 落盘后再读回，确认 Gate、超额和分年是同一套数字。
    disk_gate = json.loads((OUT / "gate_stock_cash02_mom126.json").read_text(encoding="utf-8"))
    disk_excess = json.loads((OUT / "stock_cash02_excess.json").read_text(encoding="utf-8"))
    disk_yearly = json.loads((OUT / "stock_cash02_yearly_excess.json").read_text(encoding="utf-8"))
    disk_state = json.loads((OUT / "stock_cash02_state_report.json").read_text(encoding="utf-8"))
    pairs = (
        (disk_gate["checks"]["S1"]["value"], disk_excess["research_annual_net_excess_100k"]),
        (disk_gate["checks"]["S2"]["value"], disk_excess["research_annual_net_excess_200k"]),
        (disk_gate["checks"]["S3"]["value"], disk_excess["oos_annual_net_excess_100k"]),
        (disk_gate["checks"]["S4"]["value"], disk_excess["oos_annual_net_excess_200k"]),
        (disk_gate["checks"]["S5"]["value"]["100k"], disk_yearly["yearly_net_excess_100k"]["2018"]),
        (disk_gate["checks"]["S5"]["value"]["200k"], disk_yearly["yearly_net_excess_200k"]["2018"]),
        (disk_gate["checks"]["S6"]["value"]["100k"], disk_yearly["yearly_net_excess_100k"]["2022"]),
        (disk_gate["checks"]["S6"]["value"]["200k"], disk_yearly["yearly_net_excess_200k"]["2022"]),
        (disk_gate["checks"]["S9"]["value"], research_report["100k"]["sharpe"]),
        (disk_gate["checks"]["S11"]["value"], oos_report["100k"]["sharpe"]),
    )
    for left, right in pairs:
        if isinstance(left, str) or isinstance(right, str):
            if left != right:
                raise RuntimeError("Gate 与超额/分年读回不一致")
        elif abs(float(left) - float(right)) > 1e-12:
            raise RuntimeError("Gate 与超额/分年读回不一致")
    for row in disk_state["state_decision_log"]:
        if int(row["signal_index"]) < 252 and (
            row["selected_state"] != "defensive" or row["regime_window_missing"] is not True
        ):
            raise RuntimeError("读回的 i<252 决策不是防御")
    blob = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(OUT.glob("*.json"))
    )
    if OLD_DATE_RE.search(blob):
        raise RuntimeError("落盘 JSON 含研究窗之前的日期")
    if "510300" in blob or "511010" in blob or ".parquet" in blob:
        raise RuntimeError("落盘 JSON 出现 ETF 或 parquet 痕迹")

    cash_note = (
        "空仓状态没有出现，state_period_return 与 state_period_excess 的 cash 为 null，不是 0。"
        if state_counts["cash"] == 0
        else f"空仓出现 {state_counts['cash']} 个调仓日、{cash_spells} 期。"
    )
    yearly_rows = []
    for year in YEAR_KEYS:
        yearly_rows.append(
            f"- {year}: 100k {_fmt(y100[year])} / 200k {_fmt(y200[year])} / n_days {yearly_n[year]}"
        )
    check_lines = [
        f"- {name}: pass={str(row['pass']).lower()} value={json.dumps(_jsonable(row.get('value')), ensure_ascii=False)}"
        for name, row in checks.items()
    ]
    report_lines = [
        f"# {PACKAGE}",
        "",
        "## 规格",
        f"- F_MOM126: `{EXPRESSION_MOM}`。close_t 非有限，或 126 个交易日前 close 非有限或<=0，因子为空。i<126 不用窗前价格。高分做多。",
        f"- F_RANGE: `{EXPRESSION_RANGE}`。当日 close 非有限或<=0，或 high/low 非有限，则该日 range 为空；21 日窗口有效值少于 15，因子为空。高分做多。",
        "- Regime：index_mom_126d = close(i)/close(i-126)-1；index_vol_21d / index_vol_252d 为以 T 为末端的 21/252 个日收益样本标准差 ddof=1。",
        f"- 三个字段都有效且 mom126 < {CASH_MOM_THRESHOLD} 且 vol21 > vol252：cash。T+1 卖出可卖持仓，不买入。",
        "- 否则三个字段都有效且 mom126 > 0：strong_trend，F_MOM126 Top10。",
        "- 否则 defensive，F_RANGE Top10。i<252 或任一字段非有限：defensive 且 regime_window_missing=true，不得因部分字段像空仓就空仓。",
        f"- 研究窗 {RESEARCH_START}~{RESEARCH_END}。IS {IS_START}~{IS_END} 只报告。OOS {OOS_START}~{OOS_END}。",
        "- 调仓索引 0,21,42,...。T Close 信号，T+1 Open 成交。首次成交 2017-01-04。持有到 2026-12-15 收盘。",
        "- 目标金额 = 调仓前权益/10。不足 10 只不把权重加给其他股票。整手 100，floor 为 0 则 lot_floor。",
        "- 卖出：不在新 Top10 的持仓，选中因子升序；因子为空按代码升序并先卖。买入：因子降序。",
        "- 费用：佣金买卖 5bp 最低 5 元；印花税成交日早于 2023-08-28 为 0.001，当日及之后 0.0005；滑点 0。",
        "- 股票池为 csi300.txt 的 T 日 PIT。指数为 sh000300 close。价格从 2017-01-03 起读，因子用窗内 shift。",
        "- E 不适用，因为本包无 ETF，不读取 ETF parquet。",
        "- Paper=NO。Live=NO。Forward 未改。used_2007_2016=false。",
        "- 公告日 UNVERIFIED，不参与停止。",
        "",
        "## Gate",
        f"- gate: {GATE_NAME}",
        f"- status: {gate['status']}",
        f"- veto_triggered: {str(gate['veto_triggered']).lower()}",
        f"- veto_reasons: {json.dumps(gate['veto_reasons'], ensure_ascii=False)}",
        f"- forward_unchanged: {str(forward_ok).lower()}",
        *check_lines,
        "",
        "## 关键数字",
        f"- research_index_annual_return: {_fmt(research_index_ann)}",
        f"- research_annual_net_excess_100k: {_fmt(excess_payload['research_annual_net_excess_100k'])}",
        f"- research_annual_net_excess_200k: {_fmt(excess_payload['research_annual_net_excess_200k'])}",
        f"- oos_index_annual_return: {_fmt(oos_index_ann)}",
        f"- oos_annual_net_excess_100k: {_fmt(excess_payload['oos_annual_net_excess_100k'])}",
        f"- oos_annual_net_excess_200k: {_fmt(excess_payload['oos_annual_net_excess_200k'])}",
        f"- sharpe_research_100k: {_fmt(research_report['100k']['sharpe'])}",
        f"- sharpe_research_200k: {_fmt(research_report['200k']['sharpe'])}",
        f"- sharpe_oos_100k: {_fmt(oos_report['100k']['sharpe'])}",
        f"- sharpe_oos_200k: {_fmt(oos_report['200k']['sharpe'])}",
        f"- research_net_excess_gt_010_100k: {str(excess_payload['research_net_excess_gt_010_100k']).lower()}",
        f"- research_net_excess_gt_010_200k: {str(excess_payload['research_net_excess_gt_010_200k']).lower()}",
        f"- daily_excess_mean_100k: {_fmt(excess_payload['daily_excess_mean_100k'])}",
        f"- daily_excess_mean_200k: {_fmt(excess_payload['daily_excess_mean_200k'])}",
        f"- information_ratio_100k: {_fmt(excess_payload['information_ratio_100k'])}",
        f"- information_ratio_200k: {_fmt(excess_payload['information_ratio_200k'])}",
        f"- excess_max_drawdown_100k: {_fmt(excess_payload['excess_max_drawdown_100k'])}",
        f"- excess_max_drawdown_200k: {_fmt(excess_payload['excess_max_drawdown_200k'])}",
        f"- final_asset_100k: {_fmt(research_report['100k']['final_asset'])}",
        f"- final_asset_200k: {_fmt(research_report['200k']['final_asset'])}",
        f"- annual_turnover_100k: {_fmt(research_report['100k']['annual_turnover'])}",
        f"- annual_turnover_200k: {_fmt(research_report['200k']['annual_turnover'])}",
        f"- account_max_drawdown_100k: {_fmt(research_report['100k']['account_max_drawdown'])}",
        f"- account_max_drawdown_200k: {_fmt(research_report['200k']['account_max_drawdown'])}",
        f"- n_rebalance_full: {research_report['100k']['n_rebalance_days']}",
        f"- n_rebalance_oos: {oos_report['100k']['n_rebalance_days']}",
        f"- n_daily_returns_full: {research_report['100k']['n_daily_returns']}",
        f"- n_daily_returns_oos: {oos_report['100k']['n_daily_returns']}",
        f"- benchmark_missing_days: {bench_missing}",
        f"- lot_violations: {execution['lot_violations']}",
        f"- fee_missing_count: {execution['fee_missing_count']}",
        f"- negative_cash_days: {execution['negative_cash_days']}",
        f"- non_t1_open_trades: {execution['non_t1_open_trades']}",
        (
            "- 目标不可交易占比口径：计划买入是非空仓 Top10 的每一只，计划卖出是不在新 Top10 的持仓；"
            "空仓的“不买入”不计入。两档都要 <=0.05。"
            f" 100k={ratios['100k']['untradable_target_ratio']:.6f}"
            f" ({ratios['100k']['target_untradable_count']}/{ratios['100k']['target_total_count']})，"
            f"200k={ratios['200k']['untradable_target_ratio']:.6f}"
            f" ({ratios['200k']['target_untradable_count']}/{ratios['200k']['target_total_count']})。"
        ),
        f"- OOS initial_cash 是 OOS 首个日收益前的账户权益。100k={_fmt(oos_report['100k']['initial_cash'])}，200k={_fmt(oos_report['200k']['initial_cash'])}。",
        "",
        "## 分年净超额",
        *yearly_rows,
        f"- 牛市年两档同正: {len(bull_both)} 年，年份 {', '.join(str(year) for year in bull_both) if bull_both else '无'}",
        f"- 2018: 100k {_fmt(y100['2018'])} / 200k {_fmt(y200['2018'])}",
        f"- 2022: 100k {_fmt(y100['2022'])} / 200k {_fmt(y200['2022'])}",
        "",
        "## 三状态",
        f"- state_counts: strong_trend {state_counts['strong_trend']}，defensive {state_counts['defensive']}，cash {state_counts['cash']}",
        f"- switch_count: {len(switch_dates)}",
        f"- 空仓期数: {cash_spells}",
        f"- 窗口不足调仓日: {missing_windows}",
        cash_note,
        f"- strong_trend 期收益 100k/200k: {_fmt(period['100k']['return']['strong_trend'])} / {_fmt(period['200k']['return']['strong_trend'])}",
        f"- defensive 期收益 100k/200k: {_fmt(period['100k']['return']['defensive'])} / {_fmt(period['200k']['return']['defensive'])}",
        f"- cash 期收益 100k/200k: {_fmt(period['100k']['return']['cash'])} / {_fmt(period['200k']['return']['cash'])}",
        f"- strong_trend 期超额 100k/200k: {_fmt(period['100k']['excess']['strong_trend'])} / {_fmt(period['200k']['excess']['strong_trend'])}",
        f"- defensive 期超额 100k/200k: {_fmt(period['100k']['excess']['defensive'])} / {_fmt(period['200k']['excess']['defensive'])}",
        f"- cash 期超额 100k/200k: {_fmt(period['100k']['excess']['cash'])} / {_fmt(period['200k']['excess']['cash'])}",
        "",
        "## IS（只报告，不参与 Gate）",
        f"- is_annual_net_excess_100k: {_fmt(is_lines['100k'])}",
        f"- is_annual_net_excess_200k: {_fmt(is_lines['200k'])}",
        "",
        "## 覆盖与限制",
        f"- close_research_coverage: {_fmt(coverage['close_research_coverage'])}",
        f"- close_oos_coverage: {_fmt(coverage['close_oos_coverage'])}",
        f"- raw_open_research_coverage: {_fmt(coverage['raw_open_research_coverage'])}",
        f"- raw_open_oos_coverage: {_fmt(coverage['raw_open_oos_coverage'])}",
        f"- raw_close_research_coverage: {_fmt(coverage['raw_close_research_coverage'])}",
        f"- raw_close_oos_coverage: {_fmt(coverage['raw_close_oos_coverage'])}",
        "- announcement_alignment: UNVERIFIED",
        "- l2_field_count: 0",
        f"- unparsed_membership_lines: {bad_lines}",
        "- etf_used: false",
        "- used_2007_2016: false",
        "- Paper=NO",
        "- Live=NO",
        f"- Forward 未改: {str(forward_ok).lower()}",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    if not forward_ok:
        raise RuntimeError("写出报告后 Forward 指纹变化")

    print(
        json.dumps(
            {
                "status": gate["status"],
                "veto": gate["veto_reasons"],
                "research_excess_100k": excess_payload["research_annual_net_excess_100k"],
                "research_excess_200k": excess_payload["research_annual_net_excess_200k"],
                "oos_excess_100k": excess_payload["oos_annual_net_excess_100k"],
                "oos_excess_200k": excess_payload["oos_annual_net_excess_200k"],
                "sharpe_research_100k": research_report["100k"]["sharpe"],
                "sharpe_research_200k": research_report["200k"]["sharpe"],
                "sharpe_oos_100k": oos_report["100k"]["sharpe"],
                "sharpe_oos_200k": oos_report["200k"]["sharpe"],
                "state_counts": state_counts,
                "switch_count": len(switch_dates),
                "cash_spells": cash_spells,
                "window_missing": missing_windows,
                "gt_010": [
                    excess_payload["research_net_excess_gt_010_100k"],
                    excess_payload["research_net_excess_gt_010_200k"],
                ],
                "n_daily_full": research_report["100k"]["n_daily_returns"],
                "n_daily_oos": oos_report["100k"]["n_daily_returns"],
                "bull_both": [str(year) for year in bull_both],
                "y2018": [y100["2018"], y200["2018"]],
                "y2022": [y100["2022"], y200["2022"]],
                "forward_unchanged": forward_ok,
                "parquet_opens": PARQUET_OPENS,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
