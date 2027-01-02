#!/usr/bin/env python3
"""把三腿及其他日频策略依赖的行情增量补到最近完整交易日。

可反复运行：每次从各数据集当前末日之后追加，不改写购买历史。
Paper=NO，Live=NO，不改 EP Forward。
A 股行情从 cn_data 换算，并纳入新上市和已退市股票。
ETF / 指数日线仍用新浪日 K（ETF 对账口径等于仓库前复权文件）。
已有股票的股本、上市日沿用购买末日值；新股这两项留空。
涨跌停价按板块规则由前收盘价推算，属于派生字段。
指数成分快照单独追加，不改写 2026-12-11 及以前的购买记录。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "data"
# 运行产物与一次性更新包 Strategy_Market_Data_Update_v1 分开，避免覆盖既有记录
RUN_ROOT = Path(__file__).resolve().parent / "factor_lab_output" / "Strategy_Market_Data_Update_runs"
PANEL_ROOT = DATA / "A股数据" / "_parquet" / "daily"
ETF_QFQ_DIR = DATA / "全市场ETF复权日线分时数据" / "ETF前复权" / "日线"
ETF_RAW_DIR = DATA / "全市场ETF复权日线分时数据" / "日线数据"
INDEX_DIR = DATA / "全市场指数-全量数据" / "index_parquet" / "daily"
QLIB_DIR = Path.home() / ".qlib" / "qlib_data" / "cn_data"
NAME_CHANGES = DATA / "A股数据" / "_parquet" / "security_events" / "name_changes.parquet"
INCREMENT_ROOT = DATA / "increment"
INCREMENT_DIR = INCREMENT_ROOT / "normal"
BACKUP_DIR = INCREMENT_ROOT / "backup"

ASTOCK_PURCHASED_END = "2026-11-12"
ETF_PURCHASED_END = "2026-12-11"
INDEX_PURCHASED_END = "2026-12-25"
FIRST_YEAR = 2026
INCREMENT_PART = "part-increment.parquet"

# 收盘后留出半小时，之前运行不写入当天 K 线
CLOSE_CUTOFF = (15, 30)
# 下载失败比例上限。失败标的若被跳过会在仓库留下永久缺口，因此默认不允许失败
MAX_ERROR_RATIO = 0.0
CN_TZ = timezone(timedelta(hours=8))
# 0.2%：在 2026 年购买数据上，该阈值识别出的复权次数与仓库记录最接近
FACTOR_JUMP = 0.002

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
SINA_KLINE = (
    "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
    "?symbol={symbol}&scale=240&ma=no&datalen={datalen}"
)
ETF_FILE_RE = re.compile(r"^ETF日线_(\d{4})_快上车整理\.parquet$")
INDEX_FILE_RE = re.compile(r"^(\d{4})\.parquet$")

CACHE: Optional[Path] = None


def log(msg: str) -> None:
    print(msg, flush=True)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def http_get(url: str, retries: int = 5, timeout: int = 20) -> bytes:
    """带重试的 GET。用 curl 并限制总时长，避免本机代理下偶发卡死。"""
    last = ""
    for attempt in range(1, retries + 1):
        try:
            proc = subprocess.run(
                ["curl", "-fsSL", "--max-time", str(timeout), "--connect-timeout", "10",
                 "-A", UA, "-e", "https://finance.sina.com.cn", url],
                check=False, capture_output=True, timeout=timeout + 10,
            )
            if proc.returncode == 0 and proc.stdout:
                return proc.stdout
            last = f"curl exit {proc.returncode}: {proc.stderr.decode('utf-8', errors='replace')[:200]}"
        except (OSError, subprocess.SubprocessError) as exc:
            last = str(exc)
        time.sleep(min(2 * attempt, 8))
    raise RuntimeError(f"GET failed after {retries}: {url} ({last})")


def qlib_calendar() -> List[str]:
    path = QLIB_DIR / "calendars" / "day.txt"
    return [ln.strip() for ln in path.read_text().splitlines() if ln.strip()]


def to_sina_symbol(code: str) -> str:
    """SH600000 / 000300.SH / 159915.SZ → sh600000 / sh000300 / sz159915。"""
    text = str(code).strip().upper()
    if text.endswith((".SH", ".SZ", ".BJ")):
        return text[-2:].lower() + text[:6]
    if text[:2] in {"SH", "SZ", "BJ"}:
        return text[:2].lower() + text[2:]
    raise ValueError(f"unsupported code: {code}")


def fetch_sina_kline(code: str, cache_group: str, datalen: int) -> List[Dict[str, Any]]:
    """读取新浪日 K。缓存只在本次运行内复用，下次运行会重新拉取。"""
    symbol = to_sina_symbol(code)
    cache_path = CACHE / cache_group / f"{symbol}_{datalen}.json" if CACHE else None
    if cache_path and cache_path.exists():
        return json.loads(cache_path.read_text())
    text = http_get(SINA_KLINE.format(symbol=symbol, datalen=datalen)).decode("utf-8", errors="replace").strip()
    rows = [] if text in ("", "null") else json.loads(text)
    if not isinstance(rows, list):
        raise RuntimeError(f"unexpected sina payload for {symbol}: {text[:120]}")
    # A 股即使停牌也会返回历史 K 线；空响应视为下载失败，不能当成停牌
    if not rows and cache_group == "sina_astock":
        raise RuntimeError(f"empty sina kline for {symbol}")
    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(rows, ensure_ascii=False))
    return rows


def kline_len(since: str) -> int:
    """按距今天数估算需要拉取的 K 线根数，保证覆盖对账日。"""
    days = (datetime.now(CN_TZ).date() - datetime.strptime(since, "%Y-%m-%d").date()).days
    n = max(20, int(days * 0.75) + 15)
    if n > 1023:
        raise RuntimeError(f"距 {since} 过久，超出新浪日 K 单次可拉取范围")
    return n


def fetch_many(codes: Sequence[str], group: str, datalen: int, workers: int, label: str) -> Dict[str, List[Dict[str, Any]]]:
    """并发拉取；失败的标的再补拉一轮，仍超过阈值则中止，不写盘。"""
    fetched: Dict[str, List[Dict[str, Any]]] = {}

    def run(batch: Sequence[str], n_workers: int) -> Dict[str, str]:
        errors: Dict[str, str] = {}
        with ThreadPoolExecutor(max_workers=max(1, n_workers)) as pool:
            futs = {pool.submit(fetch_sina_kline, c, group, datalen): c for c in batch}
            for done, fut in enumerate(as_completed(futs), 1):
                code = futs[fut]
                try:
                    fetched[code] = fut.result()
                except Exception as exc:  # noqa: BLE001
                    errors[code] = f"{type(exc).__name__}: {exc}"
                if done % 500 == 0 or done == len(batch):
                    log(f"  {label} {done}/{len(batch)} errors={len(errors)}")
        return errors

    log(f"{label} fetch {len(codes)} symbols via sina, workers={workers}")
    errors = run(codes, workers)
    if errors:
        log(f"{label} retry {len(errors)} failed symbols")
        errors = run(sorted(errors), 2)
    if errors and len(errors) / max(1, len(codes)) > MAX_ERROR_RATIO:
        sample = dict(list(errors.items())[:5])
        raise RuntimeError(f"{label} 下载失败 {len(errors)} 只，未写入任何数据：{sample}")
    return fetched


def bars_by_day(rows: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, float]]:
    """把新浪 K 线整理成 日期 → 数值字典。"""
    out: Dict[str, Dict[str, float]] = {}
    for r in rows or []:
        if isinstance(r, dict) and r.get("day"):
            out[str(r["day"])] = {k: float(r[k]) for k in ("open", "high", "low", "close", "volume")}
    return out


def ohlc_ok(b: Dict[str, float]) -> bool:
    o, h, l, c = b["open"], b["high"], b["low"], b["close"]
    if not all(np.isfinite(v) and v > 0 for v in (o, h, l, c)):
        return False
    return h >= max(o, c, l) and l <= min(o, c, h) and b["volume"] >= 0


def target_end_date(requested: str = "", now: Optional[datetime] = None) -> str:
    """更新上限：请求日与最近一个已收盘日取较早者。"""
    now = now or datetime.now(CN_TZ)
    day = now.date()
    if (now.hour, now.minute) < CLOSE_CUTOFF:
        day -= timedelta(days=1)
    limit = day.isoformat()
    return min(requested, limit) if requested else limit


def iso_dates(series: pd.Series) -> pd.Series:
    """统一成 YYYY-MM-DD 字符串。"""
    return pd.to_datetime(series.astype(str)).dt.strftime("%Y-%m-%d")


def new_trading_days(ref_bars: Dict[str, Any], current_end: str, end_date: str) -> List[str]:
    """用参考标的的 K 线日期确定新增交易日；Qlib 日历里有而参考标的没有时报错。"""
    days = sorted(d for d in ref_bars if current_end < d <= end_date)
    missing = [d for d in qlib_calendar() if current_end < d <= end_date and d not in ref_bars]
    if missing:
        raise RuntimeError(f"参考标的缺少交易日 {missing[:5]}，未写入数据")
    return days


def check_overlap(label: str, bar: Optional[Dict[str, float]], close: float, volume: float,
                  vol_scale: float = 1.0, close_tol: float = 1e-3, vol_tol: float = 5.0) -> None:
    """用当前末日核对价格和成交量单位，对不上就停。"""
    if bar is None:
        raise RuntimeError(f"{label} 缺少对账日 K 线")
    if abs(bar["close"] - close) > close_tol or abs(bar["volume"] / vol_scale - volume) > vol_tol:
        raise RuntimeError(f"{label} 对账失败：sina close={bar['close']} vol={bar['volume']}，仓库 close={close} vol={volume}")


def nullable_schema(schema: pa.Schema) -> pa.Schema:
    """保留原字段类型，但允许空值，因为新浪日 K 没有成交额等字段。"""
    return pa.schema([f.with_nullable(True) for f in schema], metadata=schema.metadata)


def to_table(df: pd.DataFrame, schema: pa.Schema) -> pa.Table:
    """按原文件 schema 生成 Arrow 表，保持列顺序和字段类型。"""
    schema = nullable_schema(schema)
    cols = []
    for field in schema:
        s = df[field.name] if field.name in df.columns else pd.Series([None] * len(df), index=df.index)
        t = field.type
        if pa.types.is_integer(t):
            num = pd.to_numeric(s, errors="coerce")
            # 新股股本留空；其余整型列仍不允许空值
            if num.isna().any() and field.name not in {"总股本(股)", "流通股本(股)", "自由流通股本(股)"}:
                raise RuntimeError(f"整型列 {field.name} 出现空值")
            cols.append(pa.array(num.round().astype("Int64").to_numpy(), type=t, from_pandas=True))
        elif pa.types.is_floating(t):
            cols.append(pa.array(pd.to_numeric(s, errors="coerce").to_numpy(dtype="float64"), type=t, from_pandas=True))
        elif pa.types.is_timestamp(t):
            cols.append(pa.array(pd.to_datetime(s).to_numpy(), type=pa.timestamp("ns")).cast(t))
        elif pa.types.is_string(t) or pa.types.is_large_string(t):
            cols.append(pa.array([None if pd.isna(v) else str(v) for v in s], type=t))
        else:
            cols.append(pa.array(s, type=t, from_pandas=True))
    return pa.Table.from_arrays(cols, schema=schema)


def backup_file(path: Path, tag: str) -> None:
    """每个文件只在备份目录保留最近一份。"""
    if not path.exists():
        return
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, BACKUP_DIR / f"{tag}__{path.name}.bak")


def write_table(table: pa.Table, path: Path, tag: Optional[str] = None) -> None:
    """先写临时文件再原子替换，避免中途失败留下半个文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    if tag:
        backup_file(path, tag)
    tmp = path.with_name(path.name + ".tmp")
    pq.write_table(table, tmp)
    os.replace(tmp, path)


def merge_increment(name: str, df: pd.DataFrame, schema: pa.Schema, keys: List[str]) -> None:
    """把本次新增行并入增量留档，保留此前的增量。"""
    path = INCREMENT_DIR / name
    if path.exists():
        df = pd.concat([pd.read_parquet(path), df], ignore_index=True)
    df = df.drop_duplicates(keys, keep="last")
    write_table(to_table(df, schema), path)


def migrate_legacy_backups() -> None:
    """把旧脚本留在数据目录里的 .bak 文件移到备份目录，作为首次更新前的原件保存。"""
    for d, tag in ((ETF_QFQ_DIR, "etf_qfq"), (ETF_RAW_DIR, "etf_raw"), (INDEX_DIR, "index")):
        for bak in sorted(d.glob("*.parquet.bak_*")):
            dest = BACKUP_DIR / "original" / f"{tag}__{bak.name}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                shutil.move(str(bak), str(dest))


# ---------------------------------------------------------------- A 股

def read_qlib_bin(symbol: str, field: str) -> Optional[Tuple[int, np.ndarray]]:
    path = QLIB_DIR / "features" / symbol.lower() / f"{field}.day.bin"
    if not path.exists():
        return None
    arr = np.fromfile(path, dtype="<f")
    if arr.size < 2:
        return None
    return int(arr[0]), arr[1:]


def limit_ratio(qlib_code: str) -> float:
    """按板块还原涨跌停幅度。仓库 2026-11-12 实测 ST 股与同板块普通股幅度一致。"""
    num = qlib_code[-6:]
    if num.startswith(("300", "301", "302", "688", "689")):
        return 0.20
    if qlib_code.startswith("BJ") or num.startswith(("8", "4", "92")):
        return 0.30
    return 0.10


def round_price(v: np.ndarray) -> np.ndarray:
    return np.floor(v * 100.0 + 0.5 + 1e-6) / 100.0


def latest_names(codes: Sequence[str]) -> Dict[str, str]:
    if not NAME_CHANGES.exists():
        return {}
    df = pd.read_parquet(NAME_CHANGES)
    df["qlib_code"] = df["qlib_code"].astype(str).str.upper()
    df = df[df["qlib_code"].isin(set(codes))].copy()
    df["chg"] = pd.to_datetime(df["变更日期"], errors="coerce")
    last = df.dropna(subset=["chg"]).sort_values(["qlib_code", "chg"]).groupby("qlib_code").tail(1)
    return dict(zip(last["qlib_code"], last["证券简称"].astype(str)))


def panel_years() -> List[int]:
    return sorted(int(p.name[5:]) for p in PANEL_ROOT.glob("year=*") if p.name[5:].isdigit() and int(p.name[5:]) >= FIRST_YEAR)


def load_purchased_base() -> Tuple[pd.DataFrame, Dict[str, Tuple[str, float]], pa.Schema]:
    """读取购买末日快照，以及每只股票最近一个有效复权因子。"""
    parts = sorted(p for p in (PANEL_ROOT / f"year={FIRST_YEAR}").glob("*.parquet") if p.name != INCREMENT_PART)
    schema = pq.read_schema(parts[0])
    panel = pd.concat([pd.read_parquet(p) for p in parts], ignore_index=True)
    panel["日期"] = iso_dates(panel["日期"])
    panel["qlib_code"] = panel["qlib_code"].astype(str).str.upper()
    base = panel[panel["日期"] == ASTOCK_PURCHASED_END].drop_duplicates("qlib_code", keep="last")
    valid = panel[(panel["复权因子(后)"] > 0) & panel["qlib_code"].isin(base["qlib_code"])].sort_values("日期")
    last_valid = valid.groupby("qlib_code").tail(1)
    factors = {c: (d, float(f)) for c, d, f in zip(last_valid["qlib_code"], last_valid["日期"], last_valid["复权因子(后)"])}
    return base.set_index("qlib_code", drop=False), factors, schema


def load_increment() -> pd.DataFrame:
    frames = []
    for year in panel_years():
        part = PANEL_ROOT / f"year={year}" / INCREMENT_PART
        if part.exists():
            df = pd.read_parquet(part)
            df["日期"] = iso_dates(df["日期"])
            frames.append(df)
    if not frames:
        return pd.DataFrame()
    inc = pd.concat(frames, ignore_index=True)
    return inc[inc["日期"] > ASTOCK_PURCHASED_END]


def derive_astock(inc: pd.DataFrame, base: pd.DataFrame, factors: Dict[str, Tuple[str, float]]) -> pd.DataFrame:
    """由原始 OHLCV 重算增量行的派生字段。

    每次对全部增量重算，Qlib 日历延长后，此前沿用的复权因子会自动补上。
    """
    calendar = qlib_calendar()
    cal_index = {d: i for i, d in enumerate(calendar)}
    inc = inc.sort_values(["qlib_code", "日期"]).reset_index(drop=True)
    codes = inc["qlib_code"]
    inc["code6"] = codes.str[-6:]
    for col in ("总股本(股)", "流通股本(股)", "自由流通股本(股)", "首发上市日"):
        # 新股不在购买快照里，股本和上市日保持空
        inc[col] = codes.map(base[col]) if col in base.columns else np.nan

    close = inc["收盘价"].astype(float)
    prev = close.groupby(codes).shift(1)
    known_prev = codes.map(base["收盘价"]) if "收盘价" in base.columns else pd.Series(np.nan, index=inc.index)
    prev = prev.fillna(known_prev.astype(float))
    # 新股首日没有前收盘，涨跌停暂按当日收盘推导
    prev = prev.fillna(close)
    inc["前收盘价"] = prev

    vol = inc["成交量(股)"].astype(float)
    free = inc["自由流通股本(股)"].astype(float)
    # 仓库换手率以自由流通股本为分母
    inc["换手率(%)"] = np.where(free > 0, vol / free.where(free > 0, 1) * 100.0, np.nan)
    inc["成交额(元)"] = np.where(inc["停牌标记"].astype(int) == 1, 0.0, np.nan)
    inc["总市值(元)"] = close * inc["总股本(股)"].astype(float)
    inc["流通市值(元)"] = close * inc["流通股本(股)"].astype(float)

    ratio = codes.map({c: limit_ratio(c) for c in codes.unique()}).astype(float)
    up = round_price(prev.to_numpy() * (1.0 + ratio.to_numpy()))
    down = round_price(prev.to_numpy() * (1.0 - ratio.to_numpy()))
    paused = inc["停牌标记"].astype(int).to_numpy() == 1
    # 与仓库购买末日的停牌行一致：停牌日涨跌停价等于前收盘
    inc["涨停价"] = np.where(paused, prev, up)
    inc["跌停价"] = np.where(paused, prev, down)
    c = close.to_numpy()
    inc["涨跌停状态"] = np.where(paused, 0, np.where(c >= up - 1e-6, 1, np.where(c <= down + 1e-6, -1, 0)))

    # 后复权因子：仓库基准值 × Qlib factor 相对变化；Qlib 没有的日期沿用上一日
    adj = np.full(len(inc), np.nan)
    dates = inc["日期"].to_numpy()
    for code, idx in inc.groupby("qlib_code", sort=False).indices.items():
        if code not in factors:
            # 新股没有购买复权因子，改用 cn_data 的 adjclose / 未复权收盘
            for i in idx:
                raw = float(close.iloc[i])
                adj_close = _qlib_value(code, "adjclose", str(dates[i]), cal_index)
                adj[i] = (adj_close / raw) if raw and np.isfinite(adj_close) and adj_close > 0 else np.nan
            continue
        base_day, base_f = factors[code]
        got = read_qlib_bin(code, "factor")
        series = None
        if got is not None and base_day in cal_index:
            start, vals = got
            i0 = cal_index[base_day] - start
            if 0 <= i0 < len(vals) and np.isfinite(vals[i0]) and vals[i0] > 0:
                series = (start, vals, float(vals[i0]))
        current = base_f
        anchor = series[2] if series is not None else 0.0
        for i in idx:
            if series is not None and dates[i] in cal_index:
                start, vals, q0 = series
                j = cal_index[dates[i]] - start
                if 0 <= j < len(vals) and np.isfinite(vals[j]) and vals[j] > 0:
                    q = float(vals[j])
                    # Qlib factor 有日常浮点抖动，只在明显跳变时才调整复权因子
                    if abs(q / anchor - 1.0) > FACTOR_JUMP:
                        anchor = q
                        current = base_f * q / q0
            adj[i] = current
    inc["复权因子(后)"] = adj
    inc["year"] = inc["日期"].str[:4].astype(int)
    return inc


def read_table(path: Path) -> pa.Table:
    """按单文件读取，避免 year=YYYY 目录被当成分区列而与文件内的 year 冲突。"""
    return pq.ParquetFile(path).read()


def write_if_changed(table: pa.Table, path: Path, tag: Optional[str] = None) -> bool:
    """内容不变时不重写，避免无新增的运行覆盖掉上一份备份。"""
    if path.exists():
        old = read_table(path)
        if old.schema.equals(table.schema) and old.equals(table):
            return False
    write_table(table, path, tag=tag)
    return True


def save_astock_increment(inc: pd.DataFrame, schema: pa.Schema) -> None:
    for year, part in inc.groupby("year"):
        write_if_changed(to_table(part, schema), PANEL_ROOT / f"year={year}" / INCREMENT_PART, tag=f"astock_{year}")
    write_if_changed(to_table(inc, schema), INCREMENT_DIR / "astock_daily_increment.parquet")


def _qlib_value(code: str, field: str, day: str, cal_index: Dict[str, int]) -> float:
    """读取 cn_data 某日字段；没有该日则返回 nan。"""
    got = read_qlib_bin(code, field)
    if got is None or day not in cal_index:
        return float("nan")
    start, vals = got
    i = cal_index[day] - start
    if 0 <= i < len(vals) and np.isfinite(vals[i]):
        return float(vals[i])
    return float("nan")


def _is_stock_symbol(symbol: str) -> bool:
    """区分股票和指数。指数代码不进入 A 股面板。"""
    text = symbol.lower()
    if len(text) < 8:
        return False
    market, num = text[:2], text[2:]
    if market == "sh":
        return num.startswith(("60", "68"))
    if market == "sz":
        return num.startswith(("00", "30"))
    if market == "bj":
        return num.startswith(("4", "8", "92"))
    return False


def _stock_spans() -> Dict[str, List[Tuple[str, str]]]:
    """cn_data 股票代码及其上市区间。"""
    path = QLIB_DIR / "instruments" / "all.txt"
    spans: Dict[str, List[Tuple[str, str]]] = {}
    for line in path.read_text().splitlines():
        parts = line.split("\t")
        if len(parts) < 3 or not _is_stock_symbol(parts[0]):
            continue
        code = parts[0][:2].upper() + parts[0][2:]
        spans.setdefault(code, []).append((parts[1], parts[2]))
    return spans


def _active_on(spans: Sequence[Tuple[str, str]], day: str) -> bool:
    return any(start <= day <= end for start, end in spans)


def _converted_bar(code: str, day: str, cal_index: Dict[str, int]) -> Optional[Dict[str, float]]:
    """把 cn_data 的缩放价量换算成仓库未复权口径。"""
    factor = _qlib_value(code, "factor", day, cal_index)
    close = _qlib_value(code, "close", day, cal_index)
    if not (np.isfinite(factor) and factor > 0 and np.isfinite(close) and close > 0):
        return None
    bar = {
        "open": _qlib_value(code, "open", day, cal_index) / factor,
        "high": _qlib_value(code, "high", day, cal_index) / factor,
        "low": _qlib_value(code, "low", day, cal_index) / factor,
        "close": close / factor,
        "volume": _qlib_value(code, "volume", day, cal_index) * factor * 100.0,
        "amount": _qlib_value(code, "amount", day, cal_index) * 1000.0,
    }
    if not all(np.isfinite(bar[k]) for k in ("open", "high", "low", "close", "volume")):
        return None
    return bar


def update_astock(end_date: str, workers: int) -> Dict[str, Any]:
    """用 cn_data 重算购买日之后的 A 股增量，并纳入新股和退市股。"""
    del workers
    base, factors, schema = load_purchased_base()
    inc = load_increment()
    current_end = inc["日期"].max() if not inc.empty else ASTOCK_PURCHASED_END
    calendar = qlib_calendar()
    cal_index = {d: i for i, d in enumerate(calendar)}
    cal_end = calendar[-1]
    target = min(end_date, cal_end)
    status: Dict[str, Any] = {"dataset": "astock_daily", "previous_end": current_end, "target_end": end_date,
                              "source": "cn_data", "qlib_calendar_end": cal_end}

    # 对账购买末日，确认换算口径没有漂
    ref = _converted_bar("SH600000", ASTOCK_PURCHASED_END, cal_index)
    if ref is None:
        raise RuntimeError("cn_data 缺少 SH600000 在购买末日的行情，未写入数据")
    check_overlap("SH600000", {"close": ref["close"], "volume": ref["volume"]},
                  float(base.at["SH600000", "收盘价"]), float(base.at["SH600000", "成交量(股)"]),
                  close_tol=1e-3, vol_tol=5.0)

    days = [d for d in calendar if ASTOCK_PURCHASED_END < d <= target]
    spans = _stock_spans()
    # 已有股票继续更新；cn_data 中购买日之后才出现的股票作为新股加入
    codes = sorted(set(base.index) | {c for c, ss in spans.items() if any(start > ASTOCK_PURCHASED_END for start, _ in ss)})
    names = latest_names(codes)
    rows: List[Dict[str, Any]] = []
    bad = 0
    new_codes = sorted(set(codes) - set(base.index))
    for code in codes:
        code_spans = spans.get(code, [])
        last_close = float(base.at[code, "收盘价"]) if code in base.index else float("nan")
        name = names.get(code) or (str(base.at[code, "name_from_file"]) if code in base.index else "")
        for day in days:
            if code_spans and not _active_on(code_spans, day):
                continue  # 退市或尚未上市的日期不补行
            if not code_spans and code not in base.index:
                continue
            bar = _converted_bar(code, day, cal_index)
            rec = {"qlib_code": code, "name_from_file": name, "日期": day}
            if bar is None or bar["volume"] <= 0:
                if not np.isfinite(last_close):
                    continue
                rec.update({"开盘价": last_close, "最高价": last_close, "最低价": last_close, "收盘价": last_close,
                            "成交量(股)": 0, "停牌标记": 1, "成交额(元)": 0.0})
            else:
                ohlc = {"open": bar["open"], "high": bar["high"], "low": bar["low"], "close": bar["close"], "volume": bar["volume"]}
                if not ohlc_ok(ohlc):
                    bad += 1
                    continue
                rec.update({"开盘价": bar["open"], "最高价": bar["high"], "最低价": bar["low"], "收盘价": bar["close"],
                            "成交量(股)": int(round(bar["volume"])), "停牌标记": 0,
                            "成交额(元)": bar["amount"] if np.isfinite(bar["amount"]) else np.nan})
                last_close = bar["close"]
            rows.append(rec)

    rebuilt = pd.DataFrame(rows)
    if not rebuilt.empty:
        rebuilt = derive_astock(rebuilt.drop_duplicates(["qlib_code", "日期"], keep="first"), base, factors)
        # 成交额以 cn_data 换算结果为准，覆盖派生阶段留下的空值
        amount = pd.DataFrame(rows)[["qlib_code", "日期", "成交额(元)"]]
        rebuilt = rebuilt.drop(columns=["成交额(元)"]).merge(amount, on=["qlib_code", "日期"], how="left")
        save_astock_increment(rebuilt, schema)
    dropped = [] if inc.empty else sorted(set(inc["日期"]) - set(days))
    status.update({
        "new_days": days,
        "n_new_rows": len(rows),
        "n_suspend_rows": int(sum(r["停牌标记"] for r in rows)),
        "n_bad_ohlc": bad,
        "n_codes": len(codes),
        "n_new_codes": len(new_codes),
        "new_codes": new_codes[:20],
        "dropped_days_after_calendar": dropped,
        "new_end": rebuilt["日期"].max() if not rebuilt.empty else ASTOCK_PURCHASED_END,
        "factor_qlib_end": cal_end,
        "share_capital_policy": "CARRY_FORWARD_LAST_PURCHASED_NEW_LISTING_NULL",
        "adjust_factor_policy": "WAREHOUSE_SCALE_TIMES_QLIB_FACTOR_RATIO_OR_CN_DATA",
        "limit_price_policy": "DERIVED_FROM_BOARD_RULES",
        "amount_policy": "FROM_QLIB_AMOUNT_X1000",
    })
    return status


MEMBERS_PURCHASED_END = "2026-12-11"
MEMBERS_INCREMENT = INCREMENT_DIR / "index_members_increment.parquet"


def _member_code(raw: str, exchange: str = "") -> Optional[str]:
    """把成分代码规范成 000001.SZ。"""
    text = str(raw).strip().upper()
    if text.endswith((".SH", ".SZ", ".BJ")):
        return text
    digits = "".join(ch for ch in text if ch.isdigit()).zfill(6)
    if len(digits) != 6:
        return None
    if "上海" in exchange or digits.startswith(("5", "6", "9")):
        return f"{digits}.SH"
    if "北京" in exchange or digits.startswith(("4", "8", "92")):
        return f"{digits}.BJ"
    return f"{digits}.SZ"


def fetch_index_members(index_code: str) -> Tuple[List[str], str]:
    """抓取指数当前成分。只代表抓取当日，不能回填历史。"""
    import akshare as ak

    symbol = index_code.split(".")[0]
    errors = []
    try:
        df = ak.index_stock_cons_csindex(symbol=symbol)
        codes = [_member_code(c, str(e)) for c, e in zip(df["成分券代码"], df["交易所"])]
        got = sorted({c for c in codes if c})
        if got:
            return got, "csindex"
    except Exception as exc:  # noqa: BLE001
        errors.append(f"csindex:{type(exc).__name__}")
    try:
        df = ak.index_stock_cons(symbol=symbol)
        codes = [_member_code(c) for c in df["品种代码"]]
        got = sorted({c for c in codes if c})
        if got:
            return got, "sina_cons"
    except Exception as exc:  # noqa: BLE001
        errors.append(f"cons:{type(exc).__name__}")
    raise RuntimeError("; ".join(errors) or "empty constituents")


def update_members(end_date: str, workers: int) -> Dict[str, Any]:
    """为本地已有指数追加当日成分快照。取不到的指数保留上一份并记入报告。"""
    del workers, end_date
    purchased = pd.read_parquet(DATA / "instruments" / "index_members" / "index_members.parquet",
                                columns=["index_code", "asof_date", "code"])
    indexes = sorted(purchased["index_code"].astype(str).unique())
    asof = datetime.now(CN_TZ).date().isoformat()
    if MEMBERS_INCREMENT.exists():
        old = pd.read_parquet(MEMBERS_INCREMENT)
    else:
        old = pd.DataFrame(columns=["index_code", "asof_date", "code"])
    rows = []
    failed = {}
    sources = {}
    log(f"members fetch {len(indexes)} indexes, asof={asof}")
    for i, index_code in enumerate(indexes, 1):
        try:
            codes, source = fetch_index_members(index_code)
            sources[source] = sources.get(source, 0) + 1
            rows.extend({"index_code": index_code, "asof_date": asof, "code": code} for code in codes)
        except Exception as exc:  # noqa: BLE001
            failed[index_code] = str(exc)[:180]
        if i % 50 == 0 or i == len(indexes):
            log(f"  members {i}/{len(indexes)} failed={len(failed)}")
    add = pd.DataFrame(rows)
    if not old.empty:
        old = old[old["asof_date"].astype(str) != asof]
    merged = pd.concat([old, add], ignore_index=True) if not add.empty else old
    if not merged.empty:
        INCREMENT_DIR.mkdir(parents=True, exist_ok=True)
        merged.to_parquet(MEMBERS_INCREMENT, index=False)
    csi = add[add["index_code"] == "000300.SH"] if not add.empty else add
    status = {
        "dataset": "index_members",
        "previous_end": MEMBERS_PURCHASED_END,
        "new_end": asof if not add.empty else MEMBERS_PURCHASED_END,
        "n_new_rows": int(len(add)),
        "n_indexes": len(indexes),
        "n_failed": len(failed),
        "failed_indexes": dict(list(failed.items())[:30]),
        "sources": sources,
        "csi300_n": int(csi["code"].nunique()) if not csi.empty else 0,
        "weight_policy": "UNCHANGED_NO_SOURCE",
        "pit_399101": "FAIL",
        "backfill": False,
    }
    if csi.empty:
        raise RuntimeError("CSI300 当日成分未取到，未把其他指数快照当作成功")
    return status


# ---------------------------------------------------------------- ETF

def yearly_files(directory: Path, pattern: re.Pattern) -> Dict[int, Path]:
    out = {}
    for p in directory.iterdir():
        m = pattern.match(p.name)
        if m and int(m.group(1)) >= FIRST_YEAR:
            out[int(m.group(1))] = p
    return dict(sorted(out.items()))


def append_yearly(files: Dict[int, Path], add: pd.DataFrame, date_col: str, keys: List[str],
                  schema: pa.Schema, name_for_year, tag: str) -> None:
    """按年份把新增行并入对应年度文件，已有行保持不变。"""
    schema = nullable_schema(schema)
    years = iso_dates(add[date_col]).str[:4].astype(int)
    for year, part in add.groupby(years):
        path = files.get(int(year)) or name_for_year(int(year))
        new_table = to_table(part, schema)
        if path.exists():
            old = read_table(path)
            if not old.schema.equals(schema):
                old = to_table(old.to_pandas(), schema)
            existing = set(zip(*(old[k].to_pylist() for k in keys)))
            mask = [k not in existing for k in zip(*(new_table[k].to_pylist() for k in keys))]
            new_table = pa.concat_tables([old.replace_schema_metadata(schema.metadata),
                                          new_table.filter(pa.array(mask, type=pa.bool_()))])
        write_table(new_table, path, tag=tag)


def fetch_since(last: pd.DataFrame, current_end: str) -> str:
    """拉取起点覆盖当前末日，并给近期缺过行情的标的留出补齐窗口。"""
    floor = (pd.Timestamp(current_end) - pd.Timedelta(days=60)).strftime("%Y-%m-%d")
    return max(floor, min(current_end, last["d"].min()))


def load_yearly(files: Dict[int, Path]) -> pd.DataFrame:
    return pd.concat([pd.read_parquet(p) for p in files.values()], ignore_index=True)


def etf_name(directory: Path):
    return lambda year: directory / f"ETF日线_{year}_快上车整理.parquet"


def update_etf(end_date: str, workers: int) -> Dict[str, Any]:
    qfq_files = yearly_files(ETF_QFQ_DIR, ETF_FILE_RE)
    raw_files = yearly_files(ETF_RAW_DIR, ETF_FILE_RE)
    qfq_schema = pq.read_schema(qfq_files[FIRST_YEAR])
    raw_schema = pq.read_schema(raw_files[FIRST_YEAR])
    qfq = load_yearly(qfq_files)
    qfq["d"] = iso_dates(qfq["trade_date"])
    current_end = qfq["d"].max()
    raw_end = iso_dates(pd.read_parquet(list(raw_files.values())[-1], columns=["trade_date"])["trade_date"]).max()
    if raw_end != current_end:
        raise RuntimeError(f"ETF 前复权末日 {current_end} 与未复权末日 {raw_end} 不一致，请先检查")
    status: Dict[str, Any] = {"dataset": "etf_daily", "previous_end": current_end, "target_end": end_date,
                              "n_new_rows": 0, "new_end": current_end}
    if end_date <= current_end:
        return status

    # 以购买末日及之后出现过的 ETF 为全集，避免某天缺行情的 ETF 之后被永久漏掉
    recent = qfq[qfq["d"] >= ETF_PURCHASED_END].sort_values("d")
    last = recent.groupby("ts_code").tail(1).set_index("ts_code")
    datalen = kline_len(fetch_since(last, current_end))
    ref = bars_by_day(fetch_sina_kline("159915.SZ", "sina_etf", datalen))
    r = last.loc["159915.SZ"]
    check_overlap("159915.SZ", ref.get(r["d"]), float(r["close"]), float(r["vol"]), vol_scale=100.0)
    days = new_trading_days(ref, current_end, end_date)
    if not days:
        return status

    fetched = fetch_many(sorted(last.index), "sina_etf", datalen, workers, "ETF")
    rows: List[Dict[str, Any]] = []
    for code, klines in fetched.items():
        info = last.loc[code]
        prev = float(info["close"])
        bars = bars_by_day(klines)
        # 拉取窗口没接上该 ETF 的末日时跳过，避免写入断开的序列
        if not bars or min(bars) > info["d"]:
            continue
        for day, b in sorted(bars.items()):
            if day <= info["d"] or day > end_date or not ohlc_ok(b):
                continue
            rows.append({
                "ts_code": code, "trade_date": day.replace("-", ""),
                "pre_close": prev, "open": b["open"], "high": b["high"], "low": b["low"], "close": b["close"],
                "change": b["close"] - prev, "pct_chg": (b["close"] / prev - 1.0) * 100.0,
                # 新浪 ETF 成交量是份，仓库单位为手
                "vol": b["volume"] / 100.0,
                "adj_factor": info["adj_factor"],
            })
            prev = b["close"]
    add = pd.DataFrame(rows)
    if add.empty:
        return status
    keys = ["ts_code", "trade_date"]
    append_yearly(qfq_files, add, "trade_date", keys, qfq_schema, etf_name(ETF_QFQ_DIR), "etf_qfq")
    append_yearly(raw_files, add, "trade_date", keys, raw_schema, etf_name(ETF_RAW_DIR), "etf_raw")
    merge_increment("etf_qfq_daily_increment.parquet", add, qfq_schema, keys)
    merge_increment("etf_raw_daily_increment.parquet", add, raw_schema, keys)
    status.update({"new_days": days, "n_new_rows": len(add), "new_end": iso_dates(add["trade_date"]).max(),
                   "nav_share_policy": "LEFT_NULL_NOT_IN_KLINE", "adj_factor_policy": "CARRY_FORWARD"})
    return status


# ---------------------------------------------------------------- 指数

def index_schema(files: Dict[int, Path]) -> pa.Schema:
    """指数 schema 以上一年的原始文件为准，修正旧脚本改动过的时间精度。"""
    prev = INDEX_DIR / f"{FIRST_YEAR - 1}.parquet"
    return pq.read_schema(prev if prev.exists() else files[FIRST_YEAR])


def update_index(end_date: str, workers: int) -> Dict[str, Any]:
    files = yearly_files(INDEX_DIR, INDEX_FILE_RE)
    schema = nullable_schema(index_schema(files))
    # 旧脚本把 2026 年文件的时间精度改成了 ns，这里恢复成原类型
    for path in files.values():
        if not pq.read_schema(path).equals(schema):
            write_table(to_table(pd.read_parquet(path), schema), path, tag="index")
    idx = load_yearly(files)
    idx["d"] = iso_dates(idx["time"])
    current_end = idx["d"].max()
    status: Dict[str, Any] = {"dataset": "index_daily", "previous_end": current_end, "target_end": end_date,
                              "n_new_rows": 0, "new_end": current_end}
    if end_date <= current_end:
        return status
    recent = idx[idx["d"] >= INDEX_PURCHASED_END].sort_values("d")
    last = recent.groupby("code").tail(1).set_index("code")
    datalen = kline_len(fetch_since(last, current_end))
    ref = bars_by_day(fetch_sina_kline("000300.SH", "sina_index", datalen))
    r = last.loc["000300.SH"]
    check_overlap("000300.SH", ref.get(r["d"]), float(r["close"]), float(r["volume"]), vol_tol=1.0)
    days = new_trading_days(ref, current_end, end_date)
    if not days:
        return status

    fetched = fetch_many(sorted(last.index), "sina_index", datalen, workers, "Index")
    rows: List[Dict[str, Any]] = []
    for code, klines in fetched.items():
        info = last.loc[code]
        prev = float(info["close"])
        bars = bars_by_day(klines)
        # 拉取窗口没接上该指数的末日时跳过，避免写入断开的序列
        if not bars or min(bars) > info["d"]:
            continue
        for day, b in sorted(bars.items()):
            if day <= info["d"] or day > end_date or not ohlc_ok(b):
                continue
            c = b["close"]
            rows.append({
                "code": code, "time": pd.Timestamp(day), "open": b["open"], "high": b["high"], "low": b["low"],
                "close": c, "volume": b["volume"], "money": np.nan, "pre_close": prev, "change": c - prev,
                "pct_chg": (c / prev - 1.0) * 100.0, "amplitude": (b["high"] - b["low"]) / prev * 100.0,
                "name": info["name"],
            })
            prev = c
    add = pd.DataFrame(rows)
    if add.empty:
        return status
    keys = ["code", "time"]
    append_yearly(files, add, "time", keys, schema, lambda y: INDEX_DIR / f"{y}.parquet", "index")
    merge_increment("index_daily_increment.parquet", add, schema, keys)
    status.update({"new_days": days, "n_new_rows": len(add), "new_end": iso_dates(add["time"]).max(),
                   "money_policy": "LEFT_NULL_SINA_KLINE_HAS_NO_AMOUNT"})
    return status


UPDATERS = {"astock": update_astock, "etf": update_etf, "index": update_index, "members": update_members}


def main() -> None:
    global CACHE
    parser = argparse.ArgumentParser(description="增量追加策略所需的 A 股 / ETF / 指数日线")
    parser.add_argument("--end-date", default="")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--datasets", default="astock,etf,index", help="逗号分隔：astock,etf,index,members")
    args = parser.parse_args()
    datasets = [d.strip() for d in args.datasets.split(",") if d.strip()]
    unknown = [d for d in datasets if d not in UPDATERS]
    if unknown or not datasets:
        parser.error(f"未知数据集: {unknown}")

    run_id = datetime.now(CN_TZ).strftime("%Y%m%d_%H%M%S_%f")
    run_dir = RUN_ROOT / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    CACHE = run_dir / "cache"
    end_date = target_end_date(args.end_date)
    log(f"target end date: {end_date}")
    migrate_legacy_backups()

    report: Dict[str, Any] = {"run_id": run_id, "started_at": utc_now(), "end_date": end_date,
                              "paper": "NO", "live": "NO", "forward": "UNTOUCHED",
                              "qlib_calendar_end": qlib_calendar()[-1]}
    code = 0
    try:
        for name in datasets:
            result = UPDATERS[name](end_date, args.workers)
            report[name] = result
            log(f"[{name}] {result['previous_end']} -> {result['new_end']}，新增 {result['n_new_rows']} 行")
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        log(f"ERROR: {exc}")
        code = 1
    finally:
        report["finished_at"] = utc_now()
        (run_dir / "update_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n")
        shutil.rmtree(CACHE, ignore_errors=True)
    sys.exit(code)


if __name__ == "__main__":
    main()
