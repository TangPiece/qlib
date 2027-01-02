#!/usr/bin/env python3
"""控制台“策略数据”卡片的后端逻辑。

- coverage_payload()：读取各数据集的实际日期范围，按文件修改时间缓存。
- 作为脚本运行时，按固定顺序串行执行白名单内的数据更新。
Paper=NO，Live=NO，不改 EP Forward。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

CONSOLE_DIR = Path(__file__).resolve().parent
EXAMPLES_DIR = CONSOLE_DIR.parent
REPO_ROOT = EXAMPLES_DIR.parent
DATA = REPO_ROOT / "data"
QLIB_DIR = Path("~/.qlib/qlib_data/cn_data").expanduser()

PANEL_ROOT = DATA / "A股数据" / "_parquet" / "daily"
DERIVED_ROOT = DATA / "A股数据" / "_parquet" / "derived" / "daily"
ETF_QFQ_DIR = DATA / "全市场ETF复权日线分时数据" / "ETF前复权" / "日线"
ETF_RAW_DIR = DATA / "全市场ETF复权日线分时数据" / "日线数据"
INDEX_DIR = DATA / "全市场指数-全量数据" / "index_parquet" / "daily"
COMPONENT_DIR = DATA / "全市场指数-全量数据" / "index_parquet" / "index_components_parquet"
FUND_STAGING = DATA / "fundamental_staging"
FUND_ROOT = FUND_STAGING / "factors" / "fund_cn" / "v1"
FUND_INSTRUMENTS = FUND_STAGING / "fund_cn_all_instruments.txt"
FUND_MARKER = FUND_STAGING / "fund_cn" / "_markers" / "factor_publish.json"
L2_ROOT = DATA / "level2_staging" / "factors" / "l2_daily" / "v1"

ETF_RE = re.compile(r"^ETF日线_\d{4}(-\d{4})?_快上车整理\.parquet$")
INDEX_RE = re.compile(r"^\d{4}\.parquet$")
DAY_RE = re.compile(r"^(\d{8})\.parquet$")

# 可更新数据集，顺序即执行顺序：Qlib 先更新，A 股行情、成分快照和基本面因子才能用上新日历
UPDATABLE = ("qlib", "astock", "etf", "index", "members", "fund", "l2")
ONE_CLICK = ("qlib", "astock", "etf", "index", "members", "fund")

_cache: Dict[str, Tuple[Tuple, Tuple[str, str]]] = {}
_cache_lock = threading.Lock()


def _iso(value: Any) -> str:
    """把字符串、日期或时间戳统一成 YYYY-MM-DD。"""
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    if re.fullmatch(r"\d{8}", text):
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        return text[:10]
    raise ValueError(f"无法识别的日期: {text}")


def _parquet_bounds(path: Path, column: str) -> Tuple[str, str]:
    """优先用行组统计取日期范围，缺少统计时才读取整列。"""
    pf = pq.ParquetFile(path)
    idx = pf.schema_arrow.get_field_index(column)
    if idx < 0:
        raise KeyError(f"{path.name} 缺少列 {column}")
    lows, highs = [], []
    for g in range(pf.metadata.num_row_groups):
        rg = pf.metadata.row_group(g)
        if rg.num_rows == 0:
            continue
        st = rg.column(idx).statistics
        if st is None or not st.has_min_max:
            mm = pc.min_max(pf.read(columns=[column])[column]).as_py()
            return _iso(mm["min"]), _iso(mm["max"])
        lows.append(_iso(st.min))
        highs.append(_iso(st.max))
    if not lows:
        raise ValueError(f"{path.name} 没有数据")
    return min(lows), max(highs)


def _files_bounds(files: List[Path], column: str) -> Tuple[str, str]:
    if not files:
        raise FileNotFoundError("未找到数据文件")
    bounds = [_parquet_bounds(f, column) for f in files]
    return min(b[0] for b in bounds), max(b[1] for b in bounds)


def _calendar() -> List[str]:
    return [ln.strip() for ln in (QLIB_DIR / "calendars" / "day.txt").read_text().splitlines() if ln.strip()]


def _daily_factor_files(root: Path) -> List[Path]:
    """只取 YYYYMMDD.parquet，忽略 .status.parquet 和月度合并文件。"""
    if not root.is_dir():
        raise FileNotFoundError(f"目录不存在: {root.name}")
    out = []
    for year in os.scandir(root):
        if not (year.is_dir() and year.name.isdigit()):
            continue
        for month in os.scandir(year.path):
            if not (month.is_dir() and month.name.isdigit()):
                continue
            out.extend(Path(f.path) for f in os.scandir(month.path) if DAY_RE.match(f.name))
    return out


def _factor_bounds(files: List[Path]) -> Tuple[str, str]:
    if not files:
        raise FileNotFoundError("未找到日频因子文件")
    days = [DAY_RE.match(f.name).group(1) for f in files]
    return _iso(min(days)), _iso(max(days))


def _csi300_bounds(path: Path) -> Tuple[str, str]:
    starts, ends = [], []
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 3:
            starts.append(_iso(parts[1]))
            ends.append(_iso(parts[2]))
    if not starts:
        raise ValueError("csi300.txt 没有成分区间")
    return min(starts), max(ends)


def _member_bounds(purchased: Path, increment: Path) -> Tuple[str, str]:
    """成分覆盖取购买快照和增量快照的并集。"""
    files = [p for p in (purchased, increment) if p.exists()]
    return _cached("members", files, lambda fs: _files_bounds(fs, "asof_date"))


def _index_component_bounds_any(paths: List[Path], index_code: str) -> Tuple[str, str]:
    """合并多个成分文件后，统计指定指数的快照日期。"""
    starts, ends = [], []
    for path in paths:
        try:
            start, end = _index_component_bounds(path, index_code)
        except ValueError:
            continue
        starts.append(start)
        ends.append(end)
    if not starts:
        raise ValueError(f"没有 {index_code} 的记录")
    return min(starts), max(ends)


def _index_component_bounds(path: Path, index_code: str = "399101.SZ") -> Tuple[str, str]:
    """只统计指定指数的快照日期。"""
    table = pq.read_table(path, columns=["asof_date"], filters=[("index_code", "==", index_code)], partitioning=None)
    if table.num_rows == 0:
        raise ValueError(f"没有 {index_code} 的记录")
    mm = pc.min_max(table["asof_date"]).as_py()
    return _iso(mm["min"]), _iso(mm["max"])


def _year_parts(root: Path) -> List[Path]:
    return sorted(root.glob("year=*/*.parquet"))


def _matching(directory: Path, pattern: re.Pattern) -> List[Path]:
    return sorted(p for p in directory.iterdir() if pattern.match(p.name))


def _signature(files: Iterable[Path]) -> Tuple:
    """文件名 + 修改时间 + 大小，任一变化即让缓存失效。"""
    sig = []
    for f in files:
        st = f.stat()
        sig.append((str(f), st.st_mtime_ns, st.st_size))
    return tuple(sorted(sig))


def _cached(key: str, files: List[Path], compute: Callable[[List[Path]], Tuple[str, str]]) -> Tuple[str, str]:
    sig = _signature(files)
    with _cache_lock:
        hit = _cache.get(key)
        if hit and hit[0] == sig:
            return hit[1]
    value = compute(files)
    with _cache_lock:
        _cache[key] = (sig, value)
    return value


def _etf_bounds() -> Tuple[str, str, str]:
    qfq = _cached("etf_qfq", _matching(ETF_QFQ_DIR, ETF_RE), lambda fs: _files_bounds(fs, "trade_date"))
    raw = _cached("etf_raw", _matching(ETF_RAW_DIR, ETF_RE), lambda fs: _files_bounds(fs, "trade_date"))
    extra = "" if qfq == raw else f"未复权为 {raw[0]} ~ {raw[1]}。"
    return qfq[0], qfq[1], extra


def _sources() -> List[Tuple[str, str, str, Callable[[], Tuple]]]:
    cal = QLIB_DIR / "calendars" / "day.txt"
    members = COMPONENT_DIR / "index_members.parquet"
    members_inc = DATA / "increment" / "normal" / "index_members_increment.parquet"
    weights = COMPONENT_DIR / "index_weights.parquet"
    pit_fail = "399101 日频 PIT 仍为 FAIL，只展示。"
    return [
        ("qlib", "Qlib 行情", "cn_data 交易日历，来自社区数据包。",
         lambda: _cached("qlib", [cal], lambda fs: (_calendar()[0], _calendar()[-1]))),
        ("astock", "A 股日频面板", "2026-11-12 之后来自 cn_data 换算，含新股和退市；新股股本和上市日留空，涨跌停价为派生。",
         lambda: _cached("astock", _year_parts(PANEL_ROOT), lambda fs: _files_bounds(fs, "日期"))),
        ("etf", "ETF 日线", "前复权与未复权一起更新；增量不含净值、份额和成交额。", _etf_bounds),
        ("index", "指数日线", "增量不含成交额；已停更的指数不补。",
         lambda: _cached("index", _matching(INDEX_DIR, INDEX_RE), lambda fs: _files_bounds(fs, "time"))),
        ("fund", "日频基本面因子", "补算到 Qlib 日历末日，并写入 cn_data。",
         lambda: _cached("fund", _daily_factor_files(FUND_ROOT), _factor_bounds)),
        ("l2", "L2 日频因子", "依赖本地 level2_raw 明细，不包含在一键更新中。",
         lambda: _cached("l2", _daily_factor_files(L2_ROOT), _factor_bounds)),
        ("members", "指数成分快照", "购买快照到 2026-12-11；之后只追加实际抓取日，不回填中间日期。",
         lambda: _member_bounds(members, members_inc)),
        ("csi300", "CSI300 成分快照", "回测读取本地快照，不再使用 cn_data 的 csi300.txt。",
         lambda: _cached("csi300", [p for p in (members, members_inc) if p.exists()],
                         lambda fs: _index_component_bounds_any(fs, "000300.SH"))),
        ("members_399101", "399101 成分快照", pit_fail,
         lambda: _cached("members_399101", [p for p in (members, members_inc) if p.exists()],
                         lambda fs: _index_component_bounds_any(fs, "399101.SZ"))),
        ("weights_399101", "399101 权重快照", pit_fail,
         lambda: _cached("weights_399101", [weights], lambda fs: _index_component_bounds(weights))),
        ("derived", "A 股衍生日频表", "暂无更新脚本，只展示。",
         lambda: _cached("derived", _year_parts(DERIVED_ROOT), lambda fs: _files_bounds(fs, "date"))),
    ]


def coverage_payload() -> Dict[str, Any]:
    """返回各数据集日期范围；单个数据集失败只记录在该行。"""
    rows = []
    for key, label, note, reader in _sources():
        row: Dict[str, Any] = {"id": key, "label": label, "note": note, "updatable": key in UPDATABLE,
                               "start": None, "end": None, "error": None}
        try:
            got = reader()
            row["start"], row["end"] = got[0], got[1]
            if len(got) > 2 and got[2]:
                row["note"] = got[2] + note
        except Exception as exc:  # noqa: BLE001
            row["error"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
    return {"datasets": rows, "one_click": list(ONE_CLICK),
            "checked_at": datetime.now().isoformat(timespec="seconds")}


# 详情页一次最多返回的行数，避免把整日全市场直接铺到页面上
ROW_LIMIT = 200
MEMBERS_PATH = COMPONENT_DIR / "index_members.parquet"
MEMBERS_INCREMENT = DATA / "increment" / "normal" / "index_members_increment.parquet"
WEIGHTS_PATH = COMPONENT_DIR / "index_weights.parquet"
# L2 列很多，详情页默认只展示成交、主动买卖、价差和深度
L2_PRIMARY = (
    "trade_date", "symbol", "l2_trade_count", "l2_trade_volume", "l2_trade_amount",
    "l2_active_buy_amount", "l2_active_sell_amount", "l2_spread_mean",
    "l2_relative_spread_mean", "l2_bid1_volume", "l2_ask1_volume",
    "l2_bid_depth5_mean", "l2_ask_depth5_mean",
)
ASTOCK_PRIMARY = (
    "qlib_code", "name_from_file", "日期", "开盘价", "最高价", "最低价", "收盘价",
    "成交量(股)", "成交额(元)", "换手率(%)", "停牌标记", "总股本(股)", "总市值(元)",
    "涨停价", "跌停价", "涨跌停状态", "首发上市日",
)
ETF_PRIMARY = (
    "ts_code", "trade_date", "open", "high", "low", "close", "vol", "amount",
    "unit_nav", "share", "adj_factor",
)
INDEX_PRIMARY = (
    "code", "name", "time", "open", "high", "low", "close", "volume", "money", "pct_chg",
)
FUND_PRIMARY = (
    "trading_date", "instrument_key", "pe_ttm", "pb", "ps_ttm", "roe", "roa",
    "revenue_yoy", "net_profit_yoy", "shares_source",
)
DERIVED_PRIMARY = (
    "qlib_code", "date", "RET_1D_RAW", "RET_21D", "VOLATILITY_21D",
    "TURNOVER_RATE", "TOTAL_MCAP", "FLOAT_MCAP",
)
_INDEX_CACHE: Dict[str, Tuple[Tuple, List[str]]] = {}


def _dataset_meta(dataset: str) -> Tuple[str, str, str, Callable[[], Tuple]]:
    """按覆盖表 id 取数据集定义。"""
    for item in _sources():
        if item[0] == dataset:
            return item
    raise ValueError(f"未知数据集: {dataset}")


def _coverage_row(dataset: str) -> Dict[str, Any]:
    """读取单个数据集的覆盖行，失败时把错误留给详情页展示。"""
    key, label, note, reader = _dataset_meta(dataset)
    row: Dict[str, Any] = {
        "id": key, "label": label, "note": note, "updatable": key in UPDATABLE,
        "start": None, "end": None, "error": None,
    }
    try:
        got = reader()
        row["start"], row["end"] = got[0], got[1]
        if len(got) > 2 and got[2]:
            row["note"] = got[2] + note
    except Exception as exc:  # noqa: BLE001
        row["error"] = f"{type(exc).__name__}: {exc}"
    return row


def _jsonable(value: Any) -> Any:
    """把日期、空值和 numpy 标量收成 JSON 可写值。"""
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return None
    if isinstance(value, (np.floating,)):
        number = float(value)
        return None if not np.isfinite(number) else number
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (datetime, date, pd.Timestamp)):
        return _iso(value)
    if pd.isna(value):
        return None
    return value


def _frame_rows(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """DataFrame 转成详情页表格行。"""
    rows = []
    for rec in df.to_dict("records"):
        rows.append({str(k): _jsonable(v) for k, v in rec.items()})
    return rows


def _limit(raw: Any) -> int:
    try:
        value = int(raw or ROW_LIMIT)
    except (TypeError, ValueError) as exc:
        raise ValueError("limit 必须是整数") from exc
    return max(1, min(value, ROW_LIMIT))


def _require_day(day: str) -> str:
    text = _iso(day)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise ValueError(f"无法识别的日期: {day}")
    return text


def _digits(code: str) -> str:
    digits = "".join(ch for ch in str(code) if ch.isdigit())
    return digits[-6:].zfill(6) if digits else ""


def _qlib_code(code: str) -> str:
    """把 600000 / 600000.SH / SH600000 收成 SH600000。"""
    text = str(code).strip().upper()
    if not text:
        return ""
    if text[:2] in {"SH", "SZ", "BJ"} and len(text) >= 8:
        return text[:2] + text[2:8]
    if text.endswith((".SH", ".SZ", ".BJ")):
        return text[-2:] + text[:6]
    digits = _digits(text)
    if not digits:
        raise ValueError(f"无法识别的代码: {code}")
    if digits.startswith(("5", "6", "9")):
        return "SH" + digits
    if digits.startswith(("4", "8")) or digits.startswith("92"):
        return "BJ" + digits
    return "SZ" + digits


def _dot_code(code: str) -> str:
    """把查询代码收成 000001.SZ。"""
    qlib_code = _qlib_code(code)
    return f"{qlib_code[2:]}.{qlib_code[:2]}" if qlib_code else ""


def _index_code(code: str) -> str:
    """指数代码收成 000300.SH / 399101.SZ。"""
    text = str(code).strip().upper()
    if not text:
        return ""
    if text.endswith((".SH", ".SZ")):
        return text
    digits = _digits(text)
    if digits.startswith("399") or digits.startswith("98"):
        return f"{digits}.SZ"
    return f"{digits}.SH"


def _read_filtered(path: Path, filters: Optional[List[Tuple]], columns: Optional[List[str]] = None) -> pd.DataFrame:
    """按过滤条件读 parquet，避免详情查询扫完整文件。"""
    if not path.exists():
        return pd.DataFrame()
    table = pq.read_table(path, columns=columns, filters=filters or None, partitioning=None)
    return table.to_pandas()


def _year_part_files(root: Path, year: int) -> List[Path]:
    folder = root / f"year={year}"
    return sorted(folder.glob("*.parquet")) if folder.is_dir() else []


def _concat(frames: List[pd.DataFrame]) -> pd.DataFrame:
    frames = [f for f in frames if f is not None and not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _cut(df: pd.DataFrame, limit: int) -> Tuple[pd.DataFrame, int]:
    total = int(len(df))
    if total > limit:
        df = df.head(limit)
    return df, total


def _member_indexes() -> List[str]:
    """成分表里出现过的指数代码。结果按文件签名缓存。"""
    files = [p for p in (MEMBERS_PATH, MEMBERS_INCREMENT) if p.exists()]
    sig = _signature(files)
    hit = _INDEX_CACHE.get("members")
    if hit and hit[0] == sig:
        return hit[1]
    codes = set()
    for path in files:
        col = pq.read_table(path, columns=["index_code"], partitioning=None)["index_code"].to_pandas()
        codes.update(col.astype(str).unique())
    out = sorted(codes)
    _INDEX_CACHE["members"] = (sig, out)
    return out


def _snapshot_asof(path: Path, index_code: str, day: str) -> Optional[str]:
    """某指数在 day 当天或之前最近一份快照日。"""
    if not path.exists():
        return None
    table = pq.read_table(path, columns=["asof_date"], filters=[("index_code", "==", index_code)], partitioning=None)
    if table.num_rows == 0:
        return None
    days = sorted({_iso(v) for v in table["asof_date"].to_pandas() if pd.notna(v)})
    prior = [d for d in days if d <= day]
    return prior[-1] if prior else None


def _load_member_snapshot(index_code: str, day: str) -> Tuple[Optional[str], pd.DataFrame]:
    """合并购买快照和增量快照，取 asof_date <= day 的最近一份。"""
    asofs = [d for d in (
        _snapshot_asof(MEMBERS_PATH, index_code, day),
        _snapshot_asof(MEMBERS_INCREMENT, index_code, day),
    ) if d]
    if not asofs:
        return None, pd.DataFrame(columns=["index_code", "asof_date", "code"])
    asof = max(asofs)
    frames = []
    for path in (MEMBERS_PATH, MEMBERS_INCREMENT):
        if not path.exists():
            continue
        # 购买文件是 date32，增量文件是字符串，按各自类型过滤后再统一日期
        raw = pq.read_table(path, columns=["index_code", "asof_date", "code"],
                            filters=[("index_code", "==", index_code)], partitioning=None).to_pandas()
        if raw.empty:
            continue
        raw["asof_date"] = raw["asof_date"].map(_iso)
        frames.append(raw[raw["asof_date"] == asof])
    out = _concat(frames)
    if not out.empty:
        out = out.drop_duplicates(["code"], keep="last").sort_values("code")
    return asof, out


def _load_weight_snapshot(index_code: str, day: str) -> Tuple[Optional[str], pd.DataFrame]:
    """权重只有购买文件，同样取 asof_date <= day 的最近一份。"""
    asof = _snapshot_asof(WEIGHTS_PATH, index_code, day)
    if not asof:
        return None, pd.DataFrame(columns=["asof_date", "index_code", "code", "weight", "source_date"])
    raw = pq.read_table(
        WEIGHTS_PATH,
        filters=[("index_code", "==", index_code)],
        partitioning=None,
    ).to_pandas()
    raw["asof_date"] = raw["asof_date"].map(_iso)
    out = raw[raw["asof_date"] == asof].sort_values("code")
    return asof, out


def _qlib_bin(symbol: str, field: str) -> Optional[Tuple[int, np.ndarray]]:
    path = QLIB_DIR / "features" / symbol.lower() / f"{field}.day.bin"
    if not path.exists():
        return None
    arr = np.fromfile(path, dtype="<f")
    if arr.size < 2:
        return None
    return int(arr[0]), arr[1:]


def _qlib_value(symbol: str, field: str, day: str, cal_index: Dict[str, int]) -> Optional[float]:
    got = _qlib_bin(symbol, field)
    if got is None or day not in cal_index:
        return None
    start, vals = got
    i = cal_index[day] - start
    if 0 <= i < len(vals) and np.isfinite(vals[i]):
        return float(vals[i])
    return None


def _qlib_instrument_count() -> int:
    path = QLIB_DIR / "instruments" / "all.txt"
    codes = set()
    for line in path.read_text().splitlines():
        parts = line.split("\t")
        if parts and parts[0].strip():
            codes.add(parts[0].strip().lower())
    return len(codes)


def _factor_file(root: Path, day: str) -> Path:
    stamp = day.replace("-", "")
    return root / stamp[:4] / stamp[:6] / f"{stamp}.parquet"


def _etf_file(source: str, day: str) -> Path:
    folder = ETF_QFQ_DIR if source != "raw" else ETF_RAW_DIR
    year = int(day[:4])
    yearly = folder / f"ETF日线_{year}_快上车整理.parquet"
    if yearly.exists():
        return yearly
    combined = folder / "ETF日线_2010-2025_快上车整理.parquet"
    if combined.exists() and 2010 <= year <= 2025:
        return combined
    raise FileNotFoundError(f"没有 {day} 的 ETF 文件")


def _latest_count(dataset: str, day: str, source: str = "qfq") -> Optional[int]:
    """统计指定日的行数或成分数，供详情页概况使用。"""
    try:
        payload = rows_payload(dataset, day=day, code="", limit=1, source=source,
                               index_code="000300.SH" if dataset == "members" else "")
        return int(payload.get("total") or 0)
    except Exception:  # noqa: BLE001
        return None


def detail_payload(dataset: str) -> Dict[str, Any]:
    """数据集详情概况。只读，不改任何行情或成分文件。"""
    row = _coverage_row(dataset)
    calendar = _calendar()
    qlib_end = calendar[-1]
    summary: Dict[str, Any] = {
        "qlib_calendar_end": qlib_end,
        "paper": "NO",
        "live": "NO",
    }
    if row.get("end") and row["end"] != qlib_end:
        summary["calendar_mismatch"] = f"本数据集末日 {row['end']}，Qlib 日历末日 {qlib_end}"
    if dataset == "qlib":
        summary["n_instruments"] = _qlib_instrument_count()
        summary["n_calendar_days"] = len(calendar)
        summary["query_hint"] = "请输入股票代码，例如 SH600000。不选代码时不扫描全市场。"
    elif dataset == "astock":
        summary["n_files"] = len(_year_parts(PANEL_ROOT))
        summary["latest_rows"] = _latest_count(dataset, row["end"]) if row.get("end") else None
        summary["query_hint"] = "代码示例 SH600000。新股可能没有股本和市值。"
    elif dataset == "etf":
        summary["n_files_qfq"] = len(_matching(ETF_QFQ_DIR, ETF_RE))
        summary["n_files_raw"] = len(_matching(ETF_RAW_DIR, ETF_RE))
        summary["latest_rows"] = _latest_count(dataset, row["end"]) if row.get("end") else None
        summary["query_hint"] = "代码示例 159915.SZ。可切换前复权或未复权。"
        summary["sources"] = ["qfq", "raw"]
    elif dataset == "index":
        summary["n_files"] = len(_matching(INDEX_DIR, INDEX_RE))
        summary["latest_rows"] = _latest_count(dataset, row["end"]) if row.get("end") else None
        summary["query_hint"] = "代码示例 000300.SH。"
    elif dataset == "fund":
        files = _daily_factor_files(FUND_ROOT)
        summary["n_files"] = len(files)
        summary["latest_rows"] = _latest_count(dataset, row["end"]) if row.get("end") else None
        summary["query_hint"] = "代码示例 600000、SH600000 或 CNStock:600000。"
    elif dataset == "l2":
        files = _daily_factor_files(L2_ROOT)
        summary["n_files"] = len(files)
        summary["latest_rows"] = _latest_count(dataset, row["end"]) if row.get("end") else None
        summary["query_hint"] = "代码示例 000001.SZ。默认只显示关键列。"
        summary["primary_columns"] = list(L2_PRIMARY)
    elif dataset == "derived":
        summary["n_files"] = len(_year_parts(DERIVED_ROOT))
        summary["latest_rows"] = _latest_count(dataset, row["end"]) if row.get("end") else None
        summary["query_hint"] = "代码示例 SH600000。衍生表没有自动更新。"
    elif dataset in {"members", "csi300", "members_399101", "weights_399101"}:
        fixed = {"csi300": "000300.SH", "members_399101": "399101.SZ", "weights_399101": "399101.SZ"}.get(dataset)
        summary["index_code"] = fixed
        summary["indexes"] = [fixed] if fixed else _member_indexes()
        summary["query_hint"] = "先选指数。若当日没有快照，显示该日及之前最近一份，并标出实际 asof。"
        if dataset == "members_399101" or dataset == "weights_399101":
            summary["pit_399101"] = "FAIL"
        if row.get("end"):
            probe_index = fixed or "000300.SH"
            payload = rows_payload(dataset, day=row["end"], index_code=probe_index, limit=1)
            summary["latest_rows"] = payload.get("total")
            summary["latest_asof"] = payload.get("asof_date")
    return {
        "dataset": row,
        "summary": summary,
        "paper": "NO",
        "live": "NO",
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }


def rows_payload(dataset: str, day: str = "", code: str = "", limit: Any = ROW_LIMIT,
                 source: str = "qfq", index_code: str = "") -> Dict[str, Any]:
    """按日期和代码查询详情行。必须带日期；成分查询必须带指数。"""
    meta = _coverage_row(dataset)
    if meta.get("error"):
        raise RuntimeError(meta["error"])
    query_day = _require_day(day or meta["end"])
    limit_n = _limit(limit)
    code = (code or "").strip()
    source = "raw" if str(source).lower() == "raw" else "qfq"
    extra: Dict[str, Any] = {}

    if dataset == "qlib":
        df, total, extra = _query_qlib(query_day, code)
    elif dataset == "astock":
        df, total = _query_panel(PANEL_ROOT, "日期", "qlib_code", query_day, code, ASTOCK_PRIMARY)
    elif dataset == "derived":
        df, total = _query_derived(query_day, code)
    elif dataset == "etf":
        df, total = _query_etf(query_day, code, source)
        extra["source"] = source
    elif dataset == "index":
        df, total = _query_index(query_day, code)
    elif dataset == "fund":
        df, total = _query_fund(query_day, code)
    elif dataset == "l2":
        df, total = _query_l2(query_day, code)
        extra["primary_columns"] = list(L2_PRIMARY)
    elif dataset in {"members", "csi300", "members_399101"}:
        df, total, extra = _query_members(dataset, query_day, code, index_code)
    elif dataset == "weights_399101":
        df, total, extra = _query_weights(query_day, code)
    else:
        raise ValueError(f"未知数据集: {dataset}")

    shown, _ = _cut(df, limit_n)
    columns = list(shown.columns) if not shown.empty else list(df.columns)
    primary = extra.get("primary_columns") or [c for c in columns]
    return {
        "dataset": dataset,
        "date": query_day,
        "code": code,
        "total": total,
        "returned": int(len(shown)),
        "limit": limit_n,
        "columns": columns,
        "primary_columns": primary,
        "rows": _frame_rows(shown),
        "paper": "NO",
        "live": "NO",
        **{k: v for k, v in extra.items() if k != "primary_columns"},
    }


def _query_panel(root: Path, date_col: str, code_col: str, day: str, code: str,
                 columns: Tuple[str, ...]) -> Tuple[pd.DataFrame, int]:
    """按年读取面板文件，只保留指定日。"""
    files = _year_part_files(root, int(day[:4]))
    if not files:
        raise FileNotFoundError(f"没有 {day[:4]} 年面板文件")
    filters: List[Tuple] = [(date_col, "==", day)]
    qlib_code = _qlib_code(code) if code else ""
    if qlib_code:
        filters.append((code_col, "==", qlib_code))
    frames = [_read_filtered(path, filters) for path in files]
    df = _concat(frames)
    if df.empty:
        return pd.DataFrame(columns=list(columns)), 0
    keep = [c for c in columns if c in df.columns]
    df = df[keep].sort_values(code_col)
    return df, int(len(df))


def _query_derived(day: str, code: str) -> Tuple[pd.DataFrame, int]:
    files = _year_part_files(DERIVED_ROOT, int(day[:4]))
    if not files:
        raise FileNotFoundError(f"没有 {day[:4]} 年衍生表")
    stamp = pd.Timestamp(day)
    filters: List[Tuple] = [("date", "==", stamp)]
    if code:
        filters.append(("qlib_code", "==", _qlib_code(code)))
    df = _concat([_read_filtered(path, filters) for path in files])
    if df.empty:
        # 个别文件可能把 date 存成字符串
        frames = []
        for path in files:
            raw = _read_filtered(path, [("qlib_code", "==", _qlib_code(code))] if code else None)
            if raw.empty:
                continue
            raw = raw[raw["date"].map(_iso) == day]
            frames.append(raw)
        df = _concat(frames)
    if df.empty:
        return pd.DataFrame(columns=list(DERIVED_PRIMARY)), 0
    keep = [c for c in DERIVED_PRIMARY if c in df.columns]
    extra = [c for c in df.columns if c not in keep]
    df = df[keep + extra].sort_values("qlib_code")
    return df, int(len(df))


def _query_etf(day: str, code: str, source: str) -> Tuple[pd.DataFrame, int]:
    path = _etf_file(source, day)
    stamp = day.replace("-", "")
    filters: List[Tuple] = [("trade_date", "==", stamp)]
    if code:
        filters.append(("ts_code", "==", _dot_code(code)))
    df = _read_filtered(path, filters)
    if df.empty:
        return pd.DataFrame(columns=list(ETF_PRIMARY)), 0
    keep = [c for c in ETF_PRIMARY if c in df.columns]
    extra = [c for c in df.columns if c not in keep]
    return df[keep + extra].sort_values("ts_code"), int(len(df))


def _query_index(day: str, code: str) -> Tuple[pd.DataFrame, int]:
    path = INDEX_DIR / f"{day[:4]}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"没有 {day[:4]} 年指数日线")
    raw = pq.read_table(path, partitioning=None).to_pandas()
    raw["time"] = raw["time"].map(_iso)
    df = raw[raw["time"] == day]
    if code:
        df = df[df["code"].astype(str) == _index_code(code)]
    if df.empty:
        return pd.DataFrame(columns=list(INDEX_PRIMARY)), 0
    keep = [c for c in INDEX_PRIMARY if c in df.columns]
    extra = [c for c in df.columns if c not in keep]
    return df[keep + extra].sort_values("code"), int(len(df))


def _query_fund(day: str, code: str) -> Tuple[pd.DataFrame, int]:
    path = _factor_file(FUND_ROOT, day)
    if not path.exists():
        raise FileNotFoundError(f"没有 {day} 的基本面因子")
    df = pq.read_table(path, partitioning=None).to_pandas()
    if code:
        key = code.strip()
        digits = _digits(key)
        wanted = {key, key.upper(), f"CNStock:{digits}"}
        df = df[df["instrument_key"].astype(str).isin(wanted)]
    keep = [c for c in FUND_PRIMARY if c in df.columns]
    extra = [c for c in df.columns if c not in keep]
    return df[keep + extra].sort_values("instrument_key"), int(len(df))


def _query_l2(day: str, code: str) -> Tuple[pd.DataFrame, int]:
    path = _factor_file(L2_ROOT, day)
    if not path.exists():
        raise FileNotFoundError(f"没有 {day} 的 L2 因子")
    df = pq.read_table(path, partitioning=None).to_pandas()
    if code:
        df = df[df["symbol"].astype(str) == _dot_code(code)]
    return df.sort_values("symbol"), int(len(df))


def _query_qlib(day: str, code: str) -> Tuple[pd.DataFrame, int, Dict[str, Any]]:
    """按代码读取 cn_data 的一根日 K，并换算成未复权口径。"""
    extra = {"n_instruments": _qlib_instrument_count()}
    columns = ["qlib_code", "日期", "开盘价", "最高价", "最低价", "收盘价", "成交量(股)", "成交额(元)", "factor"]
    if not code:
        extra["note"] = "未指定代码，不扫描全市场。"
        return pd.DataFrame(columns=columns), 0, extra
    symbol = _qlib_code(code)
    calendar = _calendar()
    cal_index = {d: i for i, d in enumerate(calendar)}
    factor = _qlib_value(symbol, "factor", day, cal_index)
    close = _qlib_value(symbol, "close", day, cal_index)
    if factor is None or close is None or factor <= 0:
        return pd.DataFrame(columns=columns), 0, extra
    def _scaled(field: str, scale) -> float:
        value = _qlib_value(symbol, field, day, cal_index)
        return np.nan if value is None else scale(value)

    row = {
        "qlib_code": symbol,
        "日期": day,
        "开盘价": _scaled("open", lambda v: v / factor),
        "最高价": _scaled("high", lambda v: v / factor),
        "最低价": _scaled("low", lambda v: v / factor),
        "收盘价": close / factor,
        "成交量(股)": _scaled("volume", lambda v: v * factor * 100.0),
        "成交额(元)": _scaled("amount", lambda v: v * 1000.0),
        "factor": factor,
    }
    extra["scaled_note"] = "价格、成交量和成交额已按 close/factor、volume*factor*100、amount*1000 换算。"
    return pd.DataFrame([row]), 1, extra


def _query_members(dataset: str, day: str, code: str, index_code: str) -> Tuple[pd.DataFrame, int, Dict[str, Any]]:
    fixed = {"csi300": "000300.SH", "members_399101": "399101.SZ"}.get(dataset)
    index = fixed or _index_code(index_code)
    if not index:
        raise ValueError("成分查询必须指定指数，例如 000300.SH")
    asof, df = _load_member_snapshot(index, day)
    extra = {
        "index_code": index,
        "asof_date": asof,
        "carried": bool(asof and asof != day),
    }
    if asof and asof != day:
        extra["note"] = f"{day} 没有快照，沿用 {asof}。"
    if df.empty:
        return pd.DataFrame(columns=["index_code", "asof_date", "code"]), 0, extra
    if code:
        wanted = _dot_code(code)
        df = df[df["code"].astype(str) == wanted]
    return df, int(len(df)), extra


def _query_weights(day: str, code: str) -> Tuple[pd.DataFrame, int, Dict[str, Any]]:
    asof, df = _load_weight_snapshot("399101.SZ", day)
    extra = {
        "index_code": "399101.SZ",
        "asof_date": asof,
        "carried": bool(asof and asof != day),
        "pit_399101": "FAIL",
    }
    if asof and asof != day:
        extra["note"] = f"{day} 没有权重快照，沿用 {asof}。"
    if df.empty:
        return pd.DataFrame(columns=["asof_date", "index_code", "code", "weight", "source_date"]), 0, extra
    if code:
        df = df[df["code"].astype(str) == _dot_code(code)]
    return df, int(len(df)), extra


def normalize_datasets(raw: Any) -> List[str]:
    """校验白名单并按固定顺序去重。"""
    if not isinstance(raw, list) or not raw:
        raise ValueError("datasets 需为非空列表")
    unknown = [d for d in raw if d not in UPDATABLE]
    if unknown:
        raise ValueError(f"不支持更新的数据集: {unknown}")
    return [d for d in UPDATABLE if d in raw]


def job_command(datasets: List[str]) -> List[str]:
    return [sys.executable, "-u", str(Path(__file__).resolve()), *normalize_datasets(datasets)]


# ---------------------------------------------------------------- 更新执行

def _run(cmd: List[str]) -> None:
    print("$ " + " ".join(cmd), flush=True)
    code = subprocess.run(cmd, cwd=str(REPO_ROOT)).returncode
    if code != 0:
        raise RuntimeError(f"命令失败（exit {code}）: {' '.join(cmd)}")


def _merge_fund_marker(before: Optional[Dict[str, Any]], start: str, end: str) -> List[str]:
    """compute 会用本次窗口覆盖发布标记，这里把历史失败日合并回去。"""
    after = json.loads(FUND_MARKER.read_text()) if FUND_MARKER.exists() else {}
    new_failed = list(after.get("failed_days") or [])
    if before:
        failed = sorted(set(before.get("failed_days") or []) | set(new_failed))
        merged = dict(before)
        merged.update({
            "status": "partial" if failed else "done",
            "days": len(_daily_factor_files(FUND_ROOT)),
            "failed_days": failed,
            "row_count": int(before.get("row_count") or 0) + int(after.get("row_count") or 0),
            "appended_after": start,
            "appended_end": end,
            "appended_days": int(after.get("days") or 0),
        })
        FUND_MARKER.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n")
    return new_failed


def update_fund() -> None:
    """补算当前末日之后到 Qlib 日历末日的基本面因子，再写入 cn_data。"""
    _, current = _factor_bounds(_daily_factor_files(FUND_ROOT))
    pending = [d for d in _calendar() if d > current]
    if not pending:
        print(f"[fund] 已到 {current}，Qlib 日历没有新的交易日，跳过", flush=True)
        return
    before = json.loads(FUND_MARKER.read_text()) if FUND_MARKER.exists() else None
    try:
        _run([sys.executable, "-m", "qlib.contrib.data.fund_cn", "compute",
              "--instruments-file", str(FUND_INSTRUMENTS),
              "--trade-start", pending[0], "--trade-end", pending[-1], "--no-r2"])
    except RuntimeError:
        if before:
            FUND_MARKER.write_text(json.dumps(before, ensure_ascii=False, indent=2) + "\n")
        # 中途已发布的日期也要写入 cn_data，否则下次会因已有文件而跳过
        if _factor_bounds(_daily_factor_files(FUND_ROOT))[1] > current:
            _run([sys.executable, str(REPO_ROOT / "scripts" / "dump_fund_cn.py"), "dump"])
        raise
    failed = _merge_fund_marker(before, current, pending[-1])
    if len(failed) < len(pending):
        _run([sys.executable, str(REPO_ROOT / "scripts" / "dump_fund_cn.py"), "dump"])
    if failed:
        raise RuntimeError(f"基本面因子质检失败 {len(failed)} 天: {failed[:5]}")


def run_updates(datasets: List[str]) -> int:
    """依次执行；某一步失败后停止，避免后续步骤基于过期数据继续。"""
    market = str(EXAMPLES_DIR / "update_strategy_market_data_v1.py")
    steps: Dict[str, Callable[[], None]] = {
        "qlib": lambda: _run([sys.executable, str(EXAMPLES_DIR / "benchmarks" / "LightGBM" / "update_cn_data_daily.py")]),
        "astock": lambda: _run([sys.executable, "-u", market, "--datasets", "astock"]),
        "etf": lambda: _run([sys.executable, "-u", market, "--datasets", "etf"]),
        "index": lambda: _run([sys.executable, "-u", market, "--datasets", "index"]),
        "members": lambda: _run([sys.executable, "-u", market, "--datasets", "members"]),
        "fund": update_fund,
        "l2": lambda: _run([sys.executable, "-m", "qlib.contrib.data.l2_daily", "all"]),
    }
    for i, name in enumerate(datasets, 1):
        print(f"\n===== [{i}/{len(datasets)}] {name} =====", flush=True)
        try:
            steps[name]()
        except Exception as exc:  # noqa: BLE001
            print(f"[{name}] 失败: {exc}", flush=True)
            return 1
    print("\n策略数据更新完成", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(run_updates(normalize_datasets(sys.argv[1:])))
