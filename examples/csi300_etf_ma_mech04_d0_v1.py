#!/usr/bin/env python3
"""CSI300_ETF_MA_MECH04_2015_2026_FROZEN_V1 的 D0 数据门。

冻结规格 SPEC-510300-MA-MECH-04。评估窗 2015-01-05~2026-12-11。
若 2015-01-05 不是交易日则 D0 FAIL，不得自行改窗口。
D0 FAIL 则不跑策略。Paper=NO，Live=NO，不改 EP Forward。
不改写已关闭 ETF 包与旧脚本。禁止指数补价、前向填充、插值。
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

PACKAGE = "CSI300_ETF_MA_MECH04_2015_2026_FROZEN_V1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
CODE = "510300.SH"
WINDOW_START = "2015-01-05"
WINDOW_END = "2026-12-11"
# G-D2：评估窗开始前至少 504 个有效交易日，供均线与分位数预热。
WARMUP_MIN = 504
Q_WINDOW = 756
Q_MIN = 504
ETF_PATHS = (
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"),
)
QLIB_DATA = Path("/Users/900game/.qlib/qlib_data/cn_data")
REQUIRED = ("trade_date", "open", "high", "low", "close", "vol")
# 本包全部候选所需均线窗口。
MA_WINDOWS = (5, 10, 20, 30, 50, 60, 90, 120, 200)
CLOSED = {
    "v1": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V1",
    "v2": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V2",
    "ma560": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_C2_MA5_MA60_HIST_2017_2026_FROZEN_V1",
    "ma_filter": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_MA_FILTER_EXPLORATION_2017_2026_FROZEN_V1",
    "ma_div": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_MA_DIVERGENCE_SELL_2017_2026_FROZEN_V1",
}
OLD_SCRIPTS = (
    _QLIB_EXAMPLES / "csi300_etf_single_asset_trend_d0_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_single_asset_trend_hist_2017_2026_frozen_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_single_asset_trend_d0_v2.py",
    _QLIB_EXAMPLES / "csi300_etf_single_asset_trend_hist_2017_2026_frozen_v2.py",
    _QLIB_EXAMPLES / "csi300_etf_c2_ma5_ma60_d0_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_c2_ma5_ma60_hist_2017_2026_frozen_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_ma_filter_exploration_d0_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_ma_filter_exploration_2017_2026_frozen_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_ma_divergence_sell_d0_v1.py",
    _QLIB_EXAMPLES / "csi300_etf_ma_divergence_sell_2017_2026_frozen_v1.py",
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


def _full_calendar() -> list[str]:
    """完整交易日历，用于判断窗口起点是否为交易日。"""
    return [
        line.strip()
        for line in (QLIB_DATA / "calendars" / "day.txt").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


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
    """读取 sh000300 在窗口内的交易日，用于与 ETF 对齐；不对 ETF 补价。"""
    import qlib
    from qlib.data import D

    qlib.init(provider_uri=str(QLIB_DATA), region="cn")
    raw = D.features(["sh000300"], ["$close"], start_time=start, end_time=end, freq="day")
    if isinstance(raw.index, pd.MultiIndex):
        raw = raw.droplevel(0)
    idx = pd.to_datetime(raw.index).normalize()
    return [str(x.date()) for x in idx]


def _max_consecutive_missing(cal: list[str], missing: set[str]) -> int:
    """统计日历上连续缺失交易日的最大长度。"""
    run = best = 0
    for day in cal:
        if day in missing:
            run += 1
            best = max(best, run)
        else:
            run = 0
    return best


def _emp_quantile(values: np.ndarray, p: float) -> float:
    """经验分位数：升序第 ceil(p×n) 个值，不插值。"""
    arr = np.sort(values.astype(float))
    n = int(len(arr))
    if n <= 0:
        return float("nan")
    k = int(np.ceil(p * n))
    k = min(max(k, 1), n)
    return float(arr[k - 1])


def main() -> None:
    """执行本包 D0：覆盖至 2026-12-11，通过前不跑策略。"""
    before = base.snapshot_forward()
    closed_before = {k: _pkg_hashes(v) for k, v in CLOSED.items()}
    old_before = {p.name: _sha256(p) for p in OLD_SCRIPTS if p.exists()}
    OUT.mkdir(parents=True, exist_ok=True)
    reasons: list[str] = []
    checks: dict[str, bool] = {}

    cal_all = _full_calendar()
    start_is_trading = WINDOW_START in cal_all
    checks["window_start_is_trading_day"] = start_is_trading
    if not start_is_trading:
        reasons.append(f"{WINDOW_START} 不是交易日，D0 FAIL，不得自行改窗口")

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
    ma_nonfinite = None
    q_min_n = None
    q_ready_days = None
    close_missing_ratio = None
    consec_missing = None
    valid_eval_n = 0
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
        close_missing_n = len(cal)
        close_missing_ratio = 1.0
        consec_missing = len(cal)
        ma_nonfinite = {f"ma{w}": None for w in MA_WINDOWS}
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
        warmup = df[df["date"] < WINDOW_START]
        # 有效交易日：收盘有限且为正。
        warmup_close = pd.to_numeric(warmup["close"], errors="coerce")
        warmup_n = int((np.isfinite(warmup_close) & (warmup_close > 0)).sum())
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
        valid_close = np.isfinite(close.to_numpy(dtype=float)) & (close.to_numpy(dtype=float) > 0)
        valid_eval_n = int(valid_close.sum())
        # 收盘缺失：日历日无记录，或记录但收盘非有限/非正。
        close_by_day = {
            str(d.date()): float(c) if np.isfinite(c) else float("nan")
            for d, c in zip(win["date"], close)
        }
        close_missing_days = []
        for day in cal:
            val = close_by_day.get(day)
            if val is None or (not np.isfinite(val)) or val <= 0:
                close_missing_days.append(day)
        close_missing_n = len(close_missing_days)
        close_missing_ratio = float(close_missing_n / len(cal)) if cal else 1.0
        consec_missing = _max_consecutive_missing(cal, set(close_missing_days))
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
            index_mismatch = sorted(set(cal) ^ set(idx_days))
        except Exception as exc:  # noqa: BLE001
            idx_days = []
            index_mismatch = [f"index_load_error:{exc}"]

        # 必要均线：用截至当日收盘的简单移动平均，禁止前向填充。
        series = df.set_index("date")["close"].astype(float).sort_index()
        eval_idx = pd.to_datetime(cal)
        ma_nonfinite = {}
        ma_map = {}
        for w in MA_WINDOWS:
            ma = series.rolling(w, min_periods=w).mean()
            ma_map[w] = ma
            part = ma.reindex(eval_idx)
            ma_nonfinite[f"ma{w}"] = int((~np.isfinite(part.to_numpy(dtype=float))).sum())
        # 分位数所需偏离：评估窗内 DEV 必须有限；窗口截至 T-1 的有效样本在回测侧按 504 门槛处理。
        ma20 = ma_map[20]
        ma60 = ma_map[60]
        ma5 = ma_map[5]
        dev20 = (ma20 - ma60) / ma60 * 100.0
        dev5 = (ma5 - ma60) / ma60 * 100.0
        ma_nonfinite["dev20"] = int((~np.isfinite(dev20.reindex(eval_idx).to_numpy(dtype=float))).sum())
        ma_nonfinite["dev5"] = int((~np.isfinite(dev5.reindex(eval_idx).to_numpy(dtype=float))).sum())
        # 统计评估窗首日截至 T-1 的偏离有效样本，确认预热足够计算分位数。
        dates_all = list(series.index)
        loc = {ts: i for i, ts in enumerate(dates_all)}
        first_eval = pd.Timestamp(WINDOW_START)
        q_counts = []
        if first_eval in loc:
            i0 = loc[first_eval]
            hist_idx = dates_all[max(0, i0 - Q_WINDOW) : i0]
            d20_hist = [float(dev20.loc[ts]) for ts in hist_idx if ts in dev20.index and np.isfinite(dev20.loc[ts])]
            d5_hist = [float(dev5.loc[ts]) for ts in hist_idx if ts in dev5.index and np.isfinite(dev5.loc[ts])]
            q_min_n = min(len(d20_hist), len(d5_hist))
            q_counts = [len(d20_hist), len(d5_hist)]
        q_ready_days = 0
        for ts in eval_idx:
            if ts not in loc:
                continue
            i = loc[ts]
            hist_idx = dates_all[max(0, i - Q_WINDOW) : i]
            n20 = sum(1 for d in hist_idx if d in dev20.index and np.isfinite(dev20.loc[d]))
            n5 = sum(1 for d in hist_idx if d in dev5.index and np.isfinite(dev5.loc[d]))
            if n20 >= Q_MIN and n5 >= Q_MIN:
                q_ready_days += 1

    checks["no_duplicate_dates"] = dup == 0
    checks["cover_start"] = first is not None and first <= WINDOW_START
    checks["cover_end"] = last is not None and last >= WINDOW_END
    checks["calendar_align"] = (not missing_days) and (not extra_days)
    checks["index_align"] = len(index_mismatch) == 0
    checks["ohlcv_finite_positive"] = ohlcv_bad == 0 and nonpositive == 0
    checks["tradable_ratio"] = tradable_ratio >= 0.99
    checks["lot_rule_identifiable"] = True  # ETF 整手 100 份为冻结执行规则
    checks["no_unexplained_20pct_jump"] = jump_n == 0
    checks["no_forward_fill"] = True
    checks["no_index_fill"] = True
    checks["no_other_etf_synth"] = True
    checks["no_lookahead"] = True
    # G-D1~G-D5
    checks["G-D1"] = valid_eval_n >= 1000
    checks["G-D2"] = warmup_n >= WARMUP_MIN
    checks["G-D3"] = (
        close_missing_ratio is not None
        and close_missing_ratio <= 0.02
        and consec_missing is not None
        and consec_missing < 5
    )
    ma_ok = ma_nonfinite is not None and all(v == 0 for v in ma_nonfinite.values())
    q_ok = q_min_n is not None and q_min_n >= Q_MIN and q_ready_days == len(cal)
    checks["G-D4"] = bool(checks["ohlcv_finite_positive"] and ma_ok and q_ok)
    checks["G-D5"] = True  # 本脚本只读锁定 parquet 与 Qlib 日历/指数日历，不用指数或其它 ETF 补 510300 价格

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
    if not checks["G-D1"]:
        reasons.append(f"评估窗有效交易日 {valid_eval_n} < 1000")
    if not checks["G-D2"]:
        reasons.append(f"{WINDOW_START} 之前有效交易日 {warmup_n} < {WARMUP_MIN}")
    if not checks["G-D3"]:
        reasons.append(
            f"评估窗收盘缺失比例 {close_missing_ratio} 或连续缺失 {consec_missing} 超过冻结阈值"
        )
    if not checks["G-D4"]:
        reasons.append(f"必要均线/偏离存在非有限值或分位数样本不足: ma={ma_nonfinite} q_min_n={q_min_n}")
    if not checks["no_duplicate_dates"]:
        reasons.append("存在重复交易日")
    if jump_n:
        reasons.append(f"前复权收盘出现 {jump_n} 次单日涨跌幅超过 20%")

    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    if not forward_ok:
        reasons.append("EP Forward 指纹变化")
    closed_after = {k: _pkg_hashes(v) for k, v in CLOSED.items()}
    old_after = {p.name: _sha256(p) for p in OLD_SCRIPTS if p.exists()}
    closed_ok = closed_before == closed_after and all(all(v.values()) for v in closed_before.values())
    old_ok = old_before == old_after
    if not closed_ok:
        reasons.append("已关闭包哈希变化")
    if not old_ok:
        reasons.append("旧脚本被改写")
    d0_pass = all(checks.values()) and not reasons

    report = {
        "package": PACKAGE,
        "spec": "SPEC-510300-MA-MECH-04",
        "gate": "D0",
        "status": "PASS" if d0_pass else "FAIL",
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "code": CODE,
        "adjust": "qfq",
        "divided_by_qlib_factor": False,
        "window": [WINDOW_START, WINDOW_END],
        "window_start_is_trading_day": start_is_trading,
        "calendar_n": len(cal),
        "valid_eval_n": valid_eval_n,
        "first_date": first,
        "last_date": last,
        "n_rows_all": n_rows,
        "warmup_n": warmup_n,
        "warmup_min_required": WARMUP_MIN,
        "missing_days": missing_days[:20],
        "missing_n": len(missing_days),
        "extra_n": len(extra_days),
        "close_missing_n": close_missing_n,
        "close_missing_ratio": close_missing_ratio,
        "consec_missing_max": consec_missing,
        "index_mismatch_n": len(index_mismatch),
        "tradable_ratio": tradable_ratio,
        "halt_or_zero_vol_n": halt_n,
        "limit_open_n": limit_n,
        "lot_size": 100,
        "jump_n": jump_n,
        "jump_dates": jump_dates,
        "ma_nonfinite": ma_nonfinite,
        "quantile_first_eval_samples": q_min_n,
        "quantile_ready_days": q_ready_days,
        "quantile_window": Q_WINDOW,
        "quantile_min_samples": Q_MIN,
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
        "ma_div_untouched": closed_before["ma_div"] == closed_after["ma_div"],
        "old_scripts_untouched": old_ok,
        "independent_oos": False,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }
    (OUT / "d0_data_audit.json").write_text(json.dumps(_jsonable(report), ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "closed_package_hashes_before.json").write_text(
        json.dumps(
            _jsonable({"closed": closed_before, "old_scripts": old_before, "forward_n": len(before)}),
            ensure_ascii=False,
            indent=2,
        ),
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
        "ma_div_untouched": report["ma_div_untouched"],
        "old_scripts_untouched": old_ok,
    }
    (OUT / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质",
        "- 冻结规格 SPEC-510300-MA-MECH-04；只交易 510300.SH",
        "- 评估窗 2015-01-05~2026-12-11 整窗只作历史评估，不是独立 OOS",
        "- 2023-01-03~2026-12-11 已被此前 510300 研究观察，不得写成独立 OOS",
        "- Paper=NO；Live=NO；Forward 未改" if forward_ok else "- Paper=NO；Live=NO；Forward 指纹异常",
        f"- D0: {report['status']}",
        "- 策略回测：未运行" if not d0_pass else "- D0 通过，允许进入策略回测",
        "",
        "## D0 数据门",
        f"- 窗口起点是否交易日: {start_is_trading}",
        f"- 前复权 510300 首末日: {first} ~ {last}",
        f"- 冻结窗: {WINDOW_START} ~ {WINDOW_END}，日历日数 {len(cal)}，有效交易日 {valid_eval_n}",
        f"- 缺失交易日: {len(missing_days)}；收盘缺失比例 {close_missing_ratio}；连续缺失最大 {consec_missing}",
        f"- 可交易比例: {tradable_ratio}",
        f"- 预热有效交易日: {warmup_n}（要求 >= {WARMUP_MIN}）",
        f"- 单日涨跌幅>20% 次数: {jump_n}",
        f"- 停牌/零量日: {halt_n}；开盘涨跌停日: {limit_n}",
        f"- 均线/偏离非有限计数: {ma_nonfinite}",
        f"- 评估窗首日分位数有效样本: {q_min_n}；分位数就绪日: {q_ready_days}",
        f"- checks: {checks}",
        f"- reasons: {reasons}",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print("D0", report["status"], "last", last, "missing", len(missing_days), "warmup", warmup_n, "reasons", reasons, flush=True)


if __name__ == "__main__":
    main()
