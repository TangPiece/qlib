#!/usr/bin/env python3
"""CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V1 的 D0 数据门。

只审计 510300.SH 外部前复权日线，不跑策略、不算收益。
覆盖不足 2026-12-15 则 FAIL 并停止，不改窗口、不用指数补 ETF 价格。
Paper=NO，Live=NO，不改 EP Forward。
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402

PACKAGE = "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
CODE = "510300.SH"
WINDOW_START = "2017-01-03"
WINDOW_END = "2026-12-15"
WARMUP_START = "2016-01-04"
ETF_PATHS = (
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"),
)
QLIB_DATA = Path("/Users/900game/.qlib/qlib_data/cn_data")
REQUIRED = ("trade_date", "open", "high", "low", "close", "vol")


def _sha256(path: Path) -> str:
    """分块计算文件哈希，用于锁定数据版本。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _jsonable(value):
    """把 numpy / 时间戳收成可写入 JSON 的值。"""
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


def _calendar(start: str, end: str) -> list[str]:
    """读取交易日历并截取闭区间。"""
    days = [
        line.strip()
        for line in (QLIB_DATA / "calendars" / "day.txt").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return [d for d in days if start <= d <= end]


def _load_510300() -> tuple[pd.DataFrame, dict]:
    """读取 510300 前复权日线。列名按源文件实际字段映射。"""
    frames = []
    meta = {"files": {}, "columns": {}}
    for path in ETF_PATHS:
        schema = pq.read_schema(path)
        names = list(schema.names)
        meta["columns"][path.name] = names
        meta["files"][path.name] = {
            "sha256": _sha256(path),
            "bytes": path.stat().st_size,
        }
        cols = [c for c in ("ts_code", "trade_date", "open", "high", "low", "close", "vol", "volume") if c in names]
        table = pq.read_table(path, columns=cols, filters=[("ts_code", "=", CODE)])
        frames.append(table.to_pandas())
    df = pd.concat(frames, ignore_index=True)
    if "volume" in df.columns and "vol" not in df.columns:
        df = df.rename(columns={"volume": "vol"})
    dates = df["trade_date"].astype(str)
    if bool(dates.str.fullmatch(r"\d{8}").all()):
        df["date"] = pd.to_datetime(dates, format="%Y%m%d")
    else:
        df["date"] = pd.to_datetime(dates)
    df["date"] = df["date"].dt.normalize()
    df = df.sort_values("date")
    return df, meta


def main() -> None:
    """执行 D0：字段、覆盖、对齐、价格完整性、可交易性与版本锁定。"""
    before = base.snapshot_forward()
    OUT.mkdir(parents=True, exist_ok=True)
    reasons: list[str] = []
    checks: dict[str, bool] = {}

    missing_files = [str(p) for p in ETF_PATHS if not p.exists()]
    checks["files_exist"] = not missing_files
    if missing_files:
        reasons.append("前复权日线文件缺失")

    df, meta = _load_510300() if not missing_files else (pd.DataFrame(), {"files": {}, "columns": {}})
    have_cols = set()
    for names in meta.get("columns", {}).values():
        have_cols.update(names)
    field_ok = all(col in have_cols or (col == "vol" and "volume" in have_cols) for col in REQUIRED)
    checks["fields"] = field_ok
    if not field_ok:
        reasons.append("缺少 date/open/high/low/close/volume 之一")

    cal = _calendar(WINDOW_START, WINDOW_END)
    warmup_cal = _calendar(WARMUP_START, "2017-01-02")
    if df.empty:
        first = last = None
        n_rows = 0
        dup = 0
        missing_days = cal
        extra_days = []
        ohlcv_bad = None
        nonpositive = None
        tradable_ratio = 0.0
        warmup_n = 0
    else:
        df = df.drop_duplicates(["date"], keep="last")
        n_rows = int(len(df))
        dup = int(df.duplicated(["date"]).sum())
        first = str(df["date"].min().date())
        last = str(df["date"].max().date())
        win = df[(df["date"] >= WINDOW_START) & (df["date"] <= WINDOW_END)].copy()
        have = set(win["date"].dt.strftime("%Y-%m-%d"))
        missing_days = [d for d in cal if d not in have]
        extra_days = sorted(have - set(cal))
        warmup = df[(df["date"] >= WARMUP_START) & (df["date"] < WINDOW_START)]
        warmup_n = int(len(warmup))
        px_cols = [c for c in ("open", "high", "low", "close") if c in win.columns]
        vol_col = "vol" if "vol" in win.columns else None
        ohlcv_bad = 0
        nonpositive = 0
        if px_cols:
            arr = win[px_cols].apply(pd.to_numeric, errors="coerce")
            ohlcv_bad = int((~np.isfinite(arr.to_numpy(dtype=float))).any(axis=1).sum())
            nonpositive = int((arr <= 0).any(axis=1).sum())
        if vol_col:
            vol = pd.to_numeric(win[vol_col], errors="coerce")
            ohlcv_bad += int((~np.isfinite(vol.to_numpy(dtype=float))).sum())
        tradable = (
            pd.to_numeric(win["open"], errors="coerce").gt(0)
            & pd.to_numeric(win["close"], errors="coerce").gt(0)
            & pd.to_numeric(win[vol_col], errors="coerce").gt(0)
            if vol_col and "open" in win.columns and "close" in win.columns
            else pd.Series(False, index=win.index)
        )
        tradable_ratio = float(tradable.mean()) if len(win) else 0.0

    checks["no_duplicate_dates"] = dup == 0
    checks["cover_start"] = first is not None and first <= WINDOW_START
    checks["cover_end"] = last is not None and last >= WINDOW_END
    checks["calendar_align"] = (not missing_days) and (not extra_days)
    checks["ohlcv_finite_positive"] = ohlcv_bad == 0 and nonpositive == 0
    checks["tradable_ratio"] = tradable_ratio >= 0.99
    checks["warmup_ma200"] = warmup_n >= 200
    if not checks["cover_end"]:
        reasons.append(f"510300 末日 {last} 早于冻结窗末日 {WINDOW_END}")
    if missing_days:
        reasons.append(f"窗口内缺 {len(missing_days)} 个交易日")
    if extra_days:
        reasons.append(f"窗口内多出 {len(extra_days)} 个非日历日")
    if not checks["ohlcv_finite_positive"]:
        reasons.append("OHLCV 存在缺失或非正价格")
    if not checks["tradable_ratio"]:
        reasons.append("可交易比例低于 0.99")
    if not checks["warmup_ma200"]:
        reasons.append("2017 前不足 200 个交易日，无法形成 MA200")
    if not checks["no_duplicate_dates"]:
        reasons.append("存在重复交易日")

    # 前复权跳变：单日绝对收益超过 20% 记为待解释，不自动当未来函数。
    jump_n = 0
    jump_dates: list[str] = []
    if not df.empty and "close" in df.columns:
        win = df[(df["date"] >= WINDOW_START) & (df["date"] <= WINDOW_END)].copy()
        close = pd.to_numeric(win["close"], errors="coerce")
        ret = close.pct_change()
        jumps = win.loc[ret.abs() > 0.20, "date"]
        jump_n = int(len(jumps))
        jump_dates = [str(x.date()) for x in jumps]
    checks["no_unexplained_20pct_jump"] = jump_n == 0
    if jump_n:
        reasons.append(f"前复权收盘出现 {jump_n} 次单日涨跌幅超过 20%")

    d0_pass = all(checks.values()) and not reasons
    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    if not forward_ok:
        d0_pass = False
        reasons.append("EP Forward 指纹变化")

    report = {
        "package": PACKAGE,
        "gate": "D0",
        "status": "PASS" if d0_pass else "FAIL",
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "code": CODE,
        "adjust": "qfq",
        "divided_by_qlib_factor": False,
        "window": [WINDOW_START, WINDOW_END],
        "calendar_n": len(cal),
        "first_date": first,
        "last_date": last,
        "n_rows_all": n_rows,
        "warmup_n": warmup_n,
        "missing_days": missing_days[:20],
        "missing_n": len(missing_days),
        "extra_n": len(extra_days),
        "tradable_ratio": tradable_ratio,
        "jump_n": jump_n,
        "jump_dates": jump_dates,
        "checks": checks,
        "reasons": reasons,
        "data_lock": meta,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "note": "D0 FAIL 则不运行策略回测。不改窗口，不用指数补 ETF 价格。",
    }
    (OUT / "d0_data_audit.json").write_text(
        json.dumps(_jsonable(report), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    gate = {
        "gate": PACKAGE,
        "status": "FAIL" if not d0_pass else "D0_PASS",
        "d0": report["status"],
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "strategy_run": False,
        "reasons": reasons,
    }
    (OUT / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质",
        "- 只做 510300.SH 单一资产趋势研究，允许现金",
        "- Paper=NO；Live=NO；Forward 未改",
        f"- D0: {report['status']}",
        "- 策略回测：未运行" if not d0_pass else "- D0 通过，允许进入策略回测",
        "",
        "## D0 数据门",
        f"- 前复权 510300 首末日: {first} ~ {last}",
        f"- 冻结窗: {WINDOW_START} ~ {WINDOW_END}，日历日数 {len(cal)}",
        f"- 缺失交易日: {len(missing_days)}",
        f"- 可交易比例: {tradable_ratio}",
        f"- 预热交易日: {warmup_n}",
        f"- 单日涨跌幅>20% 次数: {jump_n}",
        f"- reasons: {reasons}",
        "",
        "## 停止说明",
        "- 覆盖不足冻结窗末日则停止，不改窗口，不用指数补 ETF 价格。",
        "- 本包不授权 Paper/Live，不改已冻结股票 OOS。",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print("D0", report["status"], "last", last, "missing", len(missing_days), "reasons", reasons, flush=True)


if __name__ == "__main__":
    main()
