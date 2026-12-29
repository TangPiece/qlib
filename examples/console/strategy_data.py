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

# 可更新数据集，顺序即执行顺序：Qlib 先更新，A 股复权因子和基本面因子才能用上新日历
UPDATABLE = ("qlib", "astock", "etf", "index", "fund", "l2")
ONE_CLICK = ("qlib", "astock", "etf", "index", "fund")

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


def _index_component_bounds(path: Path, index_code: str = "399101.SZ") -> Tuple[str, str]:
    """只统计指定指数的快照日期。"""
    table = pq.read_table(path, columns=["asof_date"], filters=[("index_code", "==", index_code)])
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
    csi = QLIB_DIR / "instruments" / "csi300.txt"
    members = COMPONENT_DIR / "index_members.parquet"
    weights = COMPONENT_DIR / "index_weights.parquet"
    pit_fail = "399101 日频 PIT 仍为 FAIL，只展示。"
    return [
        ("qlib", "Qlib 行情", "cn_data 交易日历，来自社区数据包。",
         lambda: _cached("qlib", [cal], lambda fs: (_calendar()[0], _calendar()[-1]))),
        ("astock", "A 股日频面板", "2026-11-12 之后为增量：股本沿用，成交额为空，涨跌停价为派生。",
         lambda: _cached("astock", _year_parts(PANEL_ROOT), lambda fs: _files_bounds(fs, "日期"))),
        ("etf", "ETF 日线", "前复权与未复权一起更新；增量不含净值、份额和成交额。", _etf_bounds),
        ("index", "指数日线", "增量不含成交额；已停更的指数不补。",
         lambda: _cached("index", _matching(INDEX_DIR, INDEX_RE), lambda fs: _files_bounds(fs, "time"))),
        ("fund", "日频基本面因子", "补算到 Qlib 日历末日，并写入 cn_data。",
         lambda: _cached("fund", _daily_factor_files(FUND_ROOT), _factor_bounds)),
        ("l2", "L2 日频因子", "依赖本地 level2_raw 明细，不包含在一键更新中。",
         lambda: _cached("l2", _daily_factor_files(L2_ROOT), _factor_bounds)),
        ("csi300", "CSI300 成分区间", "随 Qlib 行情更新。",
         lambda: _cached("csi300", [csi], lambda fs: _csi300_bounds(csi))),
        ("members_399101", "399101 成分快照", pit_fail,
         lambda: _cached("members_399101", [members], lambda fs: _index_component_bounds(members))),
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
