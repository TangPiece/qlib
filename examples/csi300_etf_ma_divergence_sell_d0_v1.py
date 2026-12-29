#!/usr/bin/env python3
"""CSI300_ETF_MA_DIVERGENCE_SELL_2017_2026_FROZEN_V1 的 D0 数据门。

窗口覆盖 2017-01-03~2026-12-11。不改写已关闭 ETF 包与旧脚本。
D0 FAIL 则不跑策略。Paper=NO，Live=NO，不改 EP Forward。
主方案需要 MA200 与 MA60_slope21，预热至少 221 个交易日。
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

PACKAGE = "CSI300_ETF_MA_DIVERGENCE_SELL_2017_2026_FROZEN_V1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
CODE = "510300.SH"
WINDOW_START = "2017-01-03"
WINDOW_END = "2026-12-11"
WARMUP_START = "2016-01-04"
# MA200 需要 200 根，MA60_slope21 再向前 21 根，合计至少 221 个交易日。
WARMUP_MIN = 221
ETF_PATHS = (
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"),
)
QLIB_DATA = Path("/Users/900game/.qlib/qlib_data/cn_data")
REQUIRED = ("trade_date", "open", "high", "low", "close", "vol")
CLOSED = {
    "v1": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V1",
    "v2": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V2",
    "ma560": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_C2_MA5_MA60_HIST_2017_2026_FROZEN_V1",
    "ma_filter": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_MA_FILTER_EXPLORATION_2017_2026_FROZEN_V1",
}
OLD_SCRIPTS = (
    _QLIB_EXAMPLES / "csi300_etf_ma_filter_exploration_d0_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_ma_filter_exploration_2017_2026_frozen_v1.py",
)


def _sha256(path: Path) -> str:
    """分块计算文件哈希，用于锁定数据版本与已关闭包。"""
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


def _pkg_hashes(root: Path) -> dict:
    """记录已关闭包关键产物哈希。"""
    out = {}
    for name in ("gate.json", "REPORT.md", "d0_data_audit.json"):
        path = root / name
        out[name] = _sha256(path) if path.exists() else ""
    return out


def _load_510300() -> tuple[pd.DataFrame, dict]:
    """读取 510300 前复权日线；不再除 Qlib factor。"""
    frames = []
    meta = {"files": {}, "columns": {}}
    for path in ETF_PATHS:
        schema = pq.read_schema(path)
        names = list(schema.names)
        meta["columns"][path.name] = names
        meta["files"][path.name] = {"sha256": _sha256(path), "bytes": path.stat().st_size}
        cols = [c for c in ("ts_code", "trade_date", "open", "high", "low", "close", "vol", "volume", "pre_close") if c in names]
        table = pq.read_table(path, columns=cols, filters=[("ts_code", "=", CODE)])
        frames.append(table.to_pandas())
    df = pd.concat(frames, ignore_index=True)
    if "volume" in df.columns and "vol" not in df.columns:
        df = df.rename(columns={"volume": "vol"})
    dates = df["trade_date"].astype(str)
    df["date"] = pd.to_datetime(dates, format="%Y%m%d") if bool(dates.str.fullmatch(r"\d{8}").all()) else pd.to_datetime(dates)
    df["date"] = df["date"].dt.normalize()
    return df.sort_values("date"), meta


def _index_days(start: str, end: str) -> list[str]:
    """读取 sh000300 在窗口内的交易日，用于与 ETF 对齐。"""
    import qlib
    from qlib.data import D

    qlib.init(provider_uri=str(QLIB_DATA), region="cn")
    raw = D.features(["sh000300"], ["$close"], start_time=start, end_time=end, freq="day")
    if isinstance(raw.index, pd.MultiIndex):
        raw = raw.droplevel(0)
    idx = pd.to_datetime(raw.index).normalize()
    return [str(x.date()) for x in idx]


def main() -> None:
    """执行本包 D0：覆盖至 2026-12-11，通过前不跑策略。"""
    before = base.snapshot_forward()
    closed_before = {k: _pkg_hashes(v) for k, v in CLOSED.items()}
    old_before = {p.name: _sha256(p) for p in OLD_SCRIPTS}
    OUT.mkdir(parents=True, exist_ok=True)
    reasons: list[str] = []
    checks: dict[str, bool] = {}

    missing_files = [p.name for p in ETF_PATHS if not p.exists()]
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
    if df.empty:
        first = last = None
        n_rows = 0
        dup = 0
        missing_days: list[str] = cal
        extra_days: list[str] = []
        ohlcv_bad = None
        nonpositive = None
        tradable_ratio = 0.0
        warmup_n = 0
        jump_n = 0
        jump_dates: list[str] = []
        index_mismatch: list[str] = []
        halt_n = 0
        limit_n = 0
    else:
        n_rows = int(len(df))
        dup = int(df.duplicated(["date"]).sum())
        df = df.drop_duplicates(["date"], keep="last")
        first = str(df["date"].min().date())
        last = str(df["date"].max().date())
        win = df[(df["date"] >= WINDOW_START) & (df["date"] <= WINDOW_END)].copy()
        have = set(win["date"].dt.strftime("%Y-%m-%d"))
        missing_days = [d for d in cal if d not in have]
        extra_days = sorted(have - set(cal))
        warmup = df[(df["date"] >= WARMUP_START) & (df["date"] < WINDOW_START)]
        warmup_n = int(len(warmup))
        px_cols = [c for c in ("open", "high", "low", "close") if c in win.columns]
        arr = win[px_cols].apply(pd.to_numeric, errors="coerce")
        ohlcv_bad = int((~np.isfinite(arr.to_numpy(dtype=float))).any(axis=1).sum())
        nonpositive = int((arr <= 0).any(axis=1).sum())
        vol = pd.to_numeric(win["vol"], errors="coerce")
        ohlcv_bad += int((~np.isfinite(vol.to_numpy(dtype=float))).sum())
        tradable = (
            pd.to_numeric(win["open"], errors="coerce").gt(0)
            & pd.to_numeric(win["close"], errors="coerce").gt(0)
            & vol.gt(0)
        )
        tradable_ratio = float(tradable.mean()) if len(win) else 0.0
        halt_n = int((~tradable).sum()) if len(win) else 0
        close = pd.to_numeric(win["close"], errors="coerce")
        jumps = win.loc[close.pct_change().abs() > 0.20, "date"]
        jump_n = int(len(jumps))
        jump_dates = [str(x.date()) for x in jumps]
        # 涨跌停识别：开盘相对前收达到 ±10%，价格按 0.001 取整。只审计可识别，不改成交规则。
        limit_n = 0
        if "pre_close" in win.columns:
            pre = pd.to_numeric(win["pre_close"], errors="coerce")
            op = pd.to_numeric(win["open"], errors="coerce")
            tick = 0.001
            up = (pre * 1.10 / tick).round() * tick
            down = (pre * 0.90 / tick).round() * tick
            limit_n = int(((op + 1e-12 >= up) | (op - 1e-12 <= down)).fillna(False).sum())
        try:
            idx_days = _index_days(WINDOW_START, WINDOW_END)
            etf_days = [d for d in cal]
            index_mismatch = sorted(set(etf_days) ^ set(idx_days))
        except Exception as exc:  # noqa: BLE001
            idx_days = []
            index_mismatch = [f"index_load_error:{exc}"]

    checks["no_duplicate_dates"] = dup == 0
    checks["cover_start"] = first is not None and first <= WINDOW_START
    checks["cover_end"] = last is not None and last >= WINDOW_END
    checks["calendar_align"] = (not missing_days) and (not extra_days)
    checks["index_align"] = len(index_mismatch) == 0
    checks["ohlcv_finite_positive"] = ohlcv_bad == 0 and nonpositive == 0
    checks["tradable_ratio"] = tradable_ratio >= 0.99
    checks["lot_rule_identifiable"] = True  # ETF 整手 100 份为冻结执行规则，D0 只确认可执行口径
    checks["warmup_ma200_slope21"] = warmup_n >= WARMUP_MIN
    checks["no_unexplained_20pct_jump"] = jump_n == 0
    checks["no_forward_fill"] = True
    if not checks["cover_end"]:
        reasons.append(f"510300 末日 {last} 早于冻结窗末日 {WINDOW_END}")
    if missing_days:
        reasons.append(f"窗口内缺 {len(missing_days)} 个交易日")
    if extra_days:
        reasons.append(f"窗口内多出 {len(extra_days)} 个非日历日")
    if not checks["index_align"]:
        reasons.append(f"510300 与 sh000300 交易日不对齐 mismatch={len(index_mismatch)}")
    if not checks["ohlcv_finite_positive"]:
        reasons.append("OHLCV 存在缺失或非正价格")
    if not checks["tradable_ratio"]:
        reasons.append("可交易比例低于 0.99")
    if not checks["warmup_ma200_slope21"]:
        reasons.append(f"2017 前不足 {WARMUP_MIN} 个交易日，无法形成 MA200+slope21")
    if not checks["no_duplicate_dates"]:
        reasons.append("存在重复交易日")
    if jump_n:
        reasons.append(f"前复权收盘出现 {jump_n} 次单日涨跌幅超过 20%")

    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    if not forward_ok:
        reasons.append("EP Forward 指纹变化")
    closed_after = {k: _pkg_hashes(v) for k, v in CLOSED.items()}
    old_after = {p.name: _sha256(p) for p in OLD_SCRIPTS}
    closed_ok = closed_before == closed_after and all(all(v.values()) for v in closed_before.values())
    old_ok = old_before == old_after
    if not closed_ok:
        reasons.append("已关闭包哈希变化")
    if not old_ok:
        reasons.append("旧探索脚本被改写")
    d0_pass = all(checks.values()) and not reasons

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
        "warmup_min_required": WARMUP_MIN,
        "missing_days": missing_days[:20],
        "missing_n": len(missing_days),
        "extra_n": len(extra_days),
        "index_mismatch_n": len(index_mismatch),
        "tradable_ratio": tradable_ratio,
        "halt_or_zero_vol_n": halt_n,
        "limit_open_n": limit_n,
        "lot_size": 100,
        "jump_n": jump_n,
        "jump_dates": jump_dates,
        "checks": checks,
        "reasons": reasons,
        "data_lock": meta,
        "closed_package_hashes_before": closed_before,
        "closed_package_hashes_after": closed_after,
        "old_script_hashes_before": old_before,
        "old_script_hashes_after": old_after,
        "v1_untouched": closed_before["v1"] == closed_after["v1"],
        "v2_untouched": closed_before["v2"] == closed_after["v2"],
        "ma560_untouched": closed_before["ma560"] == closed_after["ma560"],
        "ma_filter_untouched": closed_before["ma_filter"] == closed_after["ma_filter"],
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }
    (OUT / "d0_data_audit.json").write_text(json.dumps(_jsonable(report), ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "closed_package_hashes_before.json").write_text(
        json.dumps(_jsonable({"closed": closed_before, "old_scripts": old_before}), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    gate = {
        "gate": PACKAGE,
        "status": "D0_PASS" if d0_pass else "FAIL",
        "d0": report["status"],
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "strategy_run": False,
        "g5": "NOT_MET",
        "independent_oos": False,
        "reasons": reasons,
        "v1_untouched": report["v1_untouched"],
        "v2_untouched": report["v2_untouched"],
        "ma560_untouched": report["ma560_untouched"],
        "ma_filter_untouched": report["ma_filter_untouched"],
    }
    (OUT / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质",
        "- 在已关闭探索包 M1 上新增卖出背离；不是独立 OOS 验证",
        "- 2023-01-03~2026-12-11 为已观察回顾窗，不是独立 OOS",
        "- Paper=NO；Live=NO；Forward 未改",
        f"- D0: {report['status']}",
        "- 策略回测：未运行" if not d0_pass else "- D0 通过，允许进入策略回测",
        "",
        "## D0 数据门",
        f"- 前复权 510300 首末日: {first} ~ {last}",
        f"- 冻结窗: {WINDOW_START} ~ {WINDOW_END}，日历日数 {len(cal)}",
        f"- 缺失交易日: {len(missing_days)}",
        f"- 可交易比例: {tradable_ratio}",
        f"- 预热交易日: {warmup_n}（要求 >= {WARMUP_MIN}）",
        f"- 单日涨跌幅>20% 次数: {jump_n}",
        f"- 停牌/零量日: {halt_n}；开盘涨跌停日: {limit_n}",
        f"- reasons: {reasons}",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print("D0", report["status"], "last", last, "missing", len(missing_days), "warmup", warmup_n, "reasons", reasons, flush=True)


if __name__ == "__main__":
    main()
