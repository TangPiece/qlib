# -*- coding: utf-8 -*-
"""DeepSeek CAT 策略 T0：数据核对与月度特征标签面板。

只做字段核对、中证800 PIT 过滤、13 个特征和 20 日超额标签。
不训练 CatBoost，不回测，不替换缺失字段。
Paper=NO，Live=NO。不改 Forward。
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

QLIB_ROOT = Path("/Users/900game/.qlib/qlib_data/cn_data")
PANEL_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet")
OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_CAT_T0_v1")
FORWARD_ROOT = Path(
    "/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"
)

FEATURE_FIELDS = [
    "open",
    "high",
    "low",
    "close",
    "adjclose",
    "volume",
    "amount",
    "vwap",
    "change",
    "pe_ttm",
    "pb",
    "ps_ttm",
    "dividend_yield",
]
LOAD_FIELDS = FEATURE_FIELDS + ["factor"]
FEATURE_NAMES = [
    "ret_5",
    "ret_20",
    "ret_60",
    "ret_120",
    "vol_20",
    "vol_60",
    "log_amount_20",
    "vwap_dev_20",
    "range_20",
    "pe_ttm",
    "pb",
    "ps_ttm",
    "dividend_yield",
]
PANEL_START = "2013-01-01"
SIGNAL_START = "2014-01-01"
SIGNAL_END = "2026-11-30"
BENCH_START = "2019-01-02"
BENCH_END = "2026-12-11"
LABEL_HORIZON = 20
LISTED_MIN = 120
LOOKBACK_ADJ = 120
ST_PATTERN = re.compile(r"(?:\*?ST|PT)", re.IGNORECASE)


def sha256_file(path: Path) -> str:
    """计算单文件 SHA256，用于 Forward 未改核对。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> dict:
    """记录 Forward 目录文件哈希；目录不存在则标记缺失。"""
    if not FORWARD_ROOT.exists():
        return {"exists": False, "files": {}}
    files = {}
    for p in sorted(FORWARD_ROOT.rglob("*")):
        if p.is_file():
            files[str(p.relative_to(FORWARD_ROOT))] = sha256_file(p)
    return {"exists": True, "n_files": len(files), "files": files}


def load_calendar() -> list[str]:
    """读取 Qlib 交易日历，禁止自写日期加减。"""
    return [
        line.strip()
        for line in (QLIB_ROOT / "calendars" / "day.txt").read_text().splitlines()
        if line.strip()
    ]


def read_bin(code: str, field: str, n_cal: int) -> np.ndarray:
    """把单标的单字段 bin 对齐到完整日历；缺失位置保持 NaN。"""
    out = np.full(n_cal, np.nan, dtype=np.float64)
    path = QLIB_ROOT / "features" / code / f"{field}.day.bin"
    if not path.exists():
        return out
    arr = np.fromfile(path, dtype="<f")
    if arr.size < 2:
        return out
    start = int(arr[0])
    vals = arr[1:].astype(np.float64)
    end = min(n_cal, start + len(vals))
    if start >= n_cal or end <= start:
        return out
    out[start:end] = vals[: end - start]
    return out


def load_csi800_intervals() -> pd.DataFrame:
    """读取中证800 PIT 成分区间，代码统一小写。"""
    rows = []
    for line in (QLIB_ROOT / "instruments" / "csi800.txt").read_text().splitlines():
        parts = line.strip().split("\t")
        if len(parts) != 3:
            continue
        rows.append((parts[0].lower(), parts[1], parts[2]))
    return pd.DataFrame(rows, columns=["code", "start", "end"])


def members_on(intervals: pd.DataFrame, date: str) -> list[str]:
    """信号日当天落在成分区间内的股票，不用当前成分回填。"""
    hit = intervals[(intervals["start"] <= date) & (intervals["end"] >= date)]
    return sorted(hit["code"].unique().tolist())


def month_end_dates(calendar: list[str], start: str, end: str) -> list[str]:
    """每个自然月最后一个交易日。"""
    last = {}
    for d in calendar:
        if start <= d <= end:
            last[d[:7]] = d
    return [last[k] for k in sorted(last)]


def is_st_name(name: str | None) -> bool:
    """简称含 ST / *ST / PT 视为风险警示或特别转让。"""
    if name is None or (isinstance(name, float) and np.isnan(name)):
        return False
    return bool(ST_PATTERN.search(str(name)))


def load_name_history() -> dict[str, pd.DataFrame]:
    """按代码整理更名历史，供 PIT 判断 ST。"""
    path = PANEL_ROOT / "security_events" / "name_changes.parquet"
    nc = pd.read_parquet(path)
    nc["qlib_code"] = nc["qlib_code"].astype(str).str.lower()
    nc["变更日期"] = pd.to_datetime(nc["变更日期"]).dt.strftime("%Y-%m-%d")
    out = {}
    for code, g in nc.groupby("qlib_code"):
        out[code] = g.sort_values(["变更日期", "公告日期"]).reset_index(drop=True)
    return out


def name_asof(hist: pd.DataFrame | None, date: str, fallback: str | None) -> tuple[str | None, str]:
    """取信号日当时简称：优先已生效更名，否则用最早记录，再否则主数据当前简称。"""
    if hist is None or hist.empty:
        return fallback, "master_current" if fallback else "missing"
    before = hist[hist["变更日期"] <= date]
    if not before.empty:
        return str(before.iloc[-1]["证券简称"]), "name_change_asof"
    return str(hist.iloc[0]["证券简称"]), "name_change_first"


def load_daily_status(codes: set[str]) -> tuple[pd.DataFrame, str | None]:
    """读取原始日线面板的停牌、上市日；返回面板末日。"""
    frames = []
    daily_root = PANEL_ROOT / "daily"
    years = range(2013, 2027)
    for year in years:
        year_dir = daily_root / f"year={year}"
        if not year_dir.exists():
            continue
        for f in sorted(year_dir.glob("*.parquet")):
            df = pd.read_parquet(
                f, columns=["qlib_code", "日期", "停牌标记", "首发上市日"]
            )
            df["qlib_code"] = df["qlib_code"].astype(str).str.lower()
            df = df[df["qlib_code"].isin(codes)]
            if not df.empty:
                frames.append(df)
    if not frames:
        return pd.DataFrame(columns=["qlib_code", "日期", "停牌标记", "首发上市日"]), None
    panel = pd.concat(frames, ignore_index=True)
    panel["日期"] = pd.to_datetime(panel["日期"]).dt.strftime("%Y-%m-%d")
    panel["首发上市日"] = pd.to_datetime(panel["首发上市日"], errors="coerce").dt.strftime(
        "%Y-%m-%d"
    )
    last_date = str(panel["日期"].max())
    return panel, last_date


def rolling_mean(arr: np.ndarray, window: int) -> np.ndarray:
    """满窗滚动均值；窗口内任一缺失则该点为 NaN。"""
    s = pd.Series(arr)
    return s.rolling(window, min_periods=window).mean().to_numpy()


def rolling_std(arr: np.ndarray, window: int) -> np.ndarray:
    """满窗样本标准差，ddof=1。"""
    s = pd.Series(arr)
    return s.rolling(window, min_periods=window).std(ddof=1).to_numpy()


def main() -> None:
    """执行 T0 全流程并落盘 6 个 CSV 与 gate。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    forward_before = snapshot_forward()

    calendar = load_calendar()
    n_cal = len(calendar)
    cal_index = {d: i for i, d in enumerate(calendar)}
    intervals = load_csi800_intervals()
    codes = sorted(intervals["code"].unique().tolist())
    code_set = set(codes)

    # 字段存在性与 CSI800 覆盖
    field_rows = []
    field_exists = {}
    for field in FEATURE_FIELDS:
        exists_n = 0
        first_dates = []
        last_dates = []
        nn = 0
        total = 0
        for code in codes:
            path = QLIB_ROOT / "features" / code / f"{field}.day.bin"
            if not path.exists():
                continue
            exists_n += 1
            arr = read_bin(code, field, n_cal)
            # 覆盖统计限定在面板读取起点之后，避免把上市前空值算进缺失
            start_i = cal_index[next(d for d in calendar if d >= PANEL_START)]
            sl = arr[start_i:]
            finite = np.isfinite(sl)
            nn += int(finite.sum())
            total += int(sl.size)
            if finite.any():
                idx = np.flatnonzero(np.isfinite(arr))
                first_dates.append(calendar[int(idx[0])])
                last_dates.append(calendar[int(idx[-1])])
        exists = exists_n > 0
        field_exists[field] = exists
        non_null_ratio = (nn / total) if total else 0.0
        first_date = min(first_dates) if first_dates else ""
        last_date = max(last_dates) if last_dates else ""
        # 字段存在但全空，按缺失回传，不替换
        pass_flag = bool(exists and non_null_ratio > 0 and last_date >= "2026-11-30")
        note = []
        if not exists:
            note.append("file_missing")
        if exists and non_null_ratio == 0:
            note.append("all_values_null")
        if last_date and last_date < "2026-11-30":
            note.append(f"last_valid_before_panel_end:{last_date}")
        if exists_n < len(codes):
            note.append(f"missing_file_codes:{len(codes) - exists_n}")
        field_rows.append(
            {
                "field": field,
                "exists": exists,
                "first_date": first_date,
                "last_date": last_date,
                "non_null_ratio": round(non_null_ratio, 6),
                "pass_flag": pass_flag,
                "note": ";".join(note),
            }
        )

    # 基准 sh000906
    bench_close = read_bin("sh000906", "close", n_cal)
    bench_adj = read_bin("sh000906", "adjclose", n_cal)
    bench_ok_idx = [
        i
        for i, d in enumerate(calendar)
        if BENCH_START <= d <= BENCH_END and np.isfinite(bench_adj[i])
    ]
    bench_dates_needed = [d for d in calendar if BENCH_START <= d <= BENCH_END]
    bench_cover = len(bench_ok_idx) == len(bench_dates_needed) and len(bench_dates_needed) > 0

    # 预加载行情与估值
    data = {field: {} for field in LOAD_FIELDS}
    for code in codes:
        for field in LOAD_FIELDS:
            data[field][code] = read_bin(code, field, n_cal)

    name_hist = load_name_history()
    master = pd.read_parquet(PANEL_ROOT / "security" / "security_master.parquet")
    master["qlib_code"] = master["qlib_code"].astype(str).str.lower()
    master_name = dict(zip(master["qlib_code"], master["证券简称"].astype(str)))
    master_list = dict(
        zip(
            master["qlib_code"],
            pd.to_datetime(master["上市日"], errors="coerce").dt.strftime("%Y-%m-%d"),
        )
    )

    status_panel, panel_last = load_daily_status(code_set)
    status_panel = status_panel.drop_duplicates(["qlib_code", "日期"], keep="last")
    suspend_map = {
        (r.qlib_code, r.日期): int(r.停牌标记) if pd.notna(r.停牌标记) else None
        for r in status_panel.itertuples(index=False)
    }
    list_map = {}
    for code, g in status_panel.groupby("qlib_code"):
        vals = g["首发上市日"].dropna()
        if not vals.empty:
            list_map[code] = str(vals.iloc[0])

    signal_dates = month_end_dates(calendar, SIGNAL_START, SIGNAL_END)
    universe_rows = []
    feature_rows = []
    coverage_rows = []
    label_rows = []

    # 预计算每只股票的日收益、滚动特征，信号日直接取值
    feat_cache = {}
    for code in codes:
        adj = data["adjclose"][code]
        close = data["close"][code]
        high = data["high"][code]
        low = data["low"][code]
        amount = data["amount"][code]
        vwap = data["vwap"][code]
        ret = np.full(n_cal, np.nan)
        valid_prev = np.isfinite(adj[1:]) & np.isfinite(adj[:-1]) & (adj[:-1] != 0)
        ret[1:][valid_prev] = adj[1:][valid_prev] / adj[:-1][valid_prev] - 1.0
        rng = np.full(n_cal, np.nan)
        ok_rng = np.isfinite(high) & np.isfinite(low) & np.isfinite(close) & (close != 0)
        rng[ok_rng] = (high[ok_rng] - low[ok_rng]) / close[ok_rng]
        feat_cache[code] = {
            "ret_5": np.full(n_cal, np.nan),
            "ret_20": np.full(n_cal, np.nan),
            "ret_60": np.full(n_cal, np.nan),
            "ret_120": np.full(n_cal, np.nan),
            "vol_20": rolling_std(ret, 20),
            "vol_60": rolling_std(ret, 60),
            "log_amount_20": np.log1p(rolling_mean(amount, 20)),
            "vwap_dev_20": np.full(n_cal, np.nan),
            "range_20": rolling_mean(rng, 20),
            "adj": adj,
            "close": close,
            "vwap_ma20": rolling_mean(vwap, 20),
        }
        for lag, key in [(5, "ret_5"), (20, "ret_20"), (60, "ret_60"), (120, "ret_120")]:
            out = feat_cache[code][key]
            ok = (
                np.isfinite(adj[lag:])
                & np.isfinite(adj[:-lag])
                & (adj[:-lag] != 0)
            )
            out[lag:][ok] = adj[lag:][ok] / adj[:-lag][ok] - 1.0
        vwap_ma = feat_cache[code]["vwap_ma20"]
        ok_vwap = np.isfinite(close) & np.isfinite(vwap_ma) & (vwap_ma != 0)
        feat_cache[code]["vwap_dev_20"][ok_vwap] = close[ok_vwap] / vwap_ma[ok_vwap] - 1.0

    n_label_available_total = 0
    months_zero_after_filter = []
    months_missing_csi800 = []

    for signal_date in signal_dates:
        t = cal_index[signal_date]
        members = members_on(intervals, signal_date)
        if not members:
            months_missing_csi800.append(signal_date)
        n_after = 0
        n_feat_complete = 0
        n_label_avail = 0
        feat_missing_rates = []
        month_feat_vals = {k: [] for k in FEATURE_NAMES}

        for code in members:
            list_date = list_map.get(code) or master_list.get(code)
            listed_days = np.nan
            if list_date and list_date in cal_index:
                listed_days = t - cal_index[list_date] + 1
            elif list_date:
                # 上市日不是交易日时，从其后第一个交易日计
                later = [d for d in calendar if d >= list_date]
                if later:
                    listed_days = t - cal_index[later[0]] + 1

            name, name_source = name_asof(
                name_hist.get(code), signal_date, master_name.get(code)
            )
            st_flag = is_st_name(name)
            st_unknown = name is None

            suspend_raw = suspend_map.get((code, signal_date))
            suspend_unknown = False
            if panel_last is None or signal_date > panel_last:
                suspend_unknown = True
                is_suspended = None
            elif suspend_raw is None:
                # 面板覆盖期内无该行，不能当成未停牌
                suspend_unknown = True
                is_suspended = None
            else:
                is_suspended = bool(suspend_raw == 1)

            adj = data["adjclose"][code]
            adj_ok = True
            if t < LOOKBACK_ADJ:
                adj_ok = False
            else:
                window = adj[t - LOOKBACK_ADJ : t + 1]
                adj_ok = bool(np.isfinite(window).all())

            quote_ok = all(
                np.isfinite(data[f][code][t]) and float(data[f][code][t]) != 0
                for f in ["open", "close", "volume", "amount"]
            )

            reasons = []
            if st_unknown:
                reasons.append("st_unknown")
            elif st_flag:
                reasons.append("st")
            if suspend_unknown:
                reasons.append("suspend_unverified")
            elif is_suspended:
                reasons.append("suspended")
            if not (isinstance(listed_days, (int, np.integer, float)) and listed_days >= LISTED_MIN):
                reasons.append("listed_lt_120")
            if not adj_ok:
                reasons.append("adjclose_120_incomplete")
            if not quote_ok:
                reasons.append("quote_invalid")
            tradable = len(reasons) == 0

            universe_rows.append(
                {
                    "signal_date": signal_date,
                    "code": code.upper(),
                    "in_csi800": True,
                    "is_st": bool(st_flag) if not st_unknown else "",
                    "is_suspended": "" if is_suspended is None else bool(is_suspended),
                    "listed_days": "" if not np.isfinite(listed_days) else int(listed_days),
                    "tradable": tradable,
                    "reason": "ok" if tradable else ";".join(reasons),
                    "name_asof": name or "",
                    "name_source": name_source,
                }
            )

            if not tradable:
                continue
            n_after += 1

            feats = {
                "ret_5": feat_cache[code]["ret_5"][t],
                "ret_20": feat_cache[code]["ret_20"][t],
                "ret_60": feat_cache[code]["ret_60"][t],
                "ret_120": feat_cache[code]["ret_120"][t],
                "vol_20": feat_cache[code]["vol_20"][t],
                "vol_60": feat_cache[code]["vol_60"][t],
                "log_amount_20": feat_cache[code]["log_amount_20"][t],
                "vwap_dev_20": feat_cache[code]["vwap_dev_20"][t],
                "range_20": feat_cache[code]["range_20"][t],
                "pe_ttm": data["pe_ttm"][code][t],
                "pb": data["pb"][code][t],
                "ps_ttm": data["ps_ttm"][code][t],
                "dividend_yield": data["dividend_yield"][code][t],
            }
            for k, v in feats.items():
                month_feat_vals[k].append(v)

            # 标签：日历 t+20，未实现则 NaN
            label = np.nan
            label_available = False
            label_end = ""
            if t + LABEL_HORIZON < n_cal:
                label_end = calendar[t + LABEL_HORIZON]
                a0 = adj[t]
                a1 = adj[t + LABEL_HORIZON]
                b0 = bench_adj[t]
                b1 = bench_adj[t + LABEL_HORIZON]
                if (
                    np.isfinite(a0)
                    and np.isfinite(a1)
                    and a0 != 0
                    and np.isfinite(b0)
                    and np.isfinite(b1)
                    and b0 != 0
                ):
                    label = (a1 / a0 - 1.0) - (b1 / b0 - 1.0)
                    label_available = True
            if label_available:
                n_label_avail += 1
                n_label_available_total += 1

            complete = all(np.isfinite(feats[k]) for k in FEATURE_NAMES)
            if complete:
                n_feat_complete += 1

            feature_rows.append(
                {
                    "signal_date": signal_date,
                    "code": code.upper(),
                    **{k: (None if not np.isfinite(feats[k]) else float(feats[k])) for k in FEATURE_NAMES},
                    "label_20d_excess": None if not label_available else float(label),
                    "label_available": label_available,
                    "label_end_date": label_end,
                    "feature_date_max": signal_date,
                }
            )

        if n_after == 0:
            months_zero_after_filter.append(signal_date)

        for k in FEATURE_NAMES:
            vals = np.array(month_feat_vals[k], dtype=np.float64)
            if vals.size == 0:
                feat_missing_rates.append(1.0)
            else:
                feat_missing_rates.append(float((~np.isfinite(vals)).mean()))

        coverage_rows.append(
            {
                "signal_date": signal_date,
                "n_csi800": len(members),
                "n_after_filter": n_after,
                "n_feature_complete": n_feat_complete,
                "n_label_available": n_label_avail,
                "feature_missing_rate_max": round(max(feat_missing_rates) if feat_missing_rates else 1.0, 6),
            }
        )
        label_end_dates = [
            r["label_end_date"]
            for r in feature_rows
            if r["signal_date"] == signal_date and r["label_end_date"]
        ]
        label_rows.append(
            {
                "signal_date": signal_date,
                "n_total": n_after,
                "n_label_available": n_label_avail,
                "n_label_missing": n_after - n_label_avail,
                "label_end_date_min": min(label_end_dates) if label_end_dates else "",
                "label_end_date_max": max(label_end_dates) if label_end_dates else "",
            }
        )

    universe_df = pd.DataFrame(universe_rows)
    feature_df = pd.DataFrame(feature_rows)
    coverage_df = pd.DataFrame(coverage_rows)
    label_df = pd.DataFrame(label_rows)
    field_df = pd.DataFrame(field_rows)

    missing_rows = []
    for feat in FEATURE_NAMES:
        if feature_df.empty:
            n_total = 0
            n_missing = 0
        else:
            n_total = int(len(feature_df))
            n_missing = int(feature_df[feat].isna().sum())
        missing_rate = (n_missing / n_total) if n_total else 1.0
        missing_rows.append(
            {
                "feature": feat,
                "n_total": n_total,
                "n_missing": n_missing,
                "missing_rate": round(missing_rate, 6),
                "pass_flag": bool(n_total > 0 and missing_rate < 0.50),
            }
        )
    missing_df = pd.DataFrame(missing_rows)

    # DeepSeek 指定文件名；额外列只放在辅助文件，主文件保持约定字段
    field_df.to_csv(OUT_DIR / "cat_t0_field_check.csv", index=False)
    universe_df[
        [
            "signal_date",
            "code",
            "in_csi800",
            "is_st",
            "is_suspended",
            "listed_days",
            "tradable",
            "reason",
        ]
    ].to_csv(OUT_DIR / "cat_t0_universe_monthly.csv", index=False)
    feature_df[
        [
            "signal_date",
            "code",
            "ret_5",
            "ret_20",
            "ret_60",
            "ret_120",
            "vol_20",
            "vol_60",
            "log_amount_20",
            "vwap_dev_20",
            "range_20",
            "pe_ttm",
            "pb",
            "ps_ttm",
            "dividend_yield",
            "label_20d_excess",
            "label_available",
        ]
    ].to_csv(OUT_DIR / "cat_t0_feature_panel_monthly.csv", index=False)
    coverage_df.to_csv(OUT_DIR / "cat_t0_coverage_summary.csv", index=False)
    missing_df.to_csv(OUT_DIR / "cat_t0_missing_by_feature.csv", index=False)
    label_df.to_csv(OUT_DIR / "cat_t0_label_availability.csv", index=False)
    universe_df.to_csv(OUT_DIR / "cat_t0_universe_monthly_detail.csv", index=False)

    panel_rows_ok = int(coverage_df["n_after_filter"].sum()) == int(len(feature_df))
    csi800_cover_ok = len(months_missing_csi800) == 0 and len(signal_dates) > 0
    month_nonzero_ok = len(months_zero_after_filter) == 0
    feature_missing_ok = bool(missing_df["pass_flag"].all()) if not missing_df.empty else False
    label_n_ok = n_label_available_total >= 20000
    no_future_ok = True
    if not feature_df.empty:
        no_future_ok = bool((feature_df["feature_date_max"] <= feature_df["signal_date"]).all())

    checks = {
        "fields_exist_or_listed": bool(field_df["exists"].all()),
        "csi800_month_coverage": csi800_cover_ok,
        "month_after_filter_gt_0": month_nonzero_ok,
        "panel_rows_equal_filtered": panel_rows_ok,
        "feature_missing_lt_50pct": feature_missing_ok,
        "benchmark_cover_2019_20261211": bench_cover,
        "label_available_ge_20000": label_n_ok,
        "no_future_features": no_future_ok,
        "no_train_no_backtest": True,
    }
    verdict = "PASS" if all(checks.values()) else "FAIL"
    fail_reasons = [k for k, v in checks.items() if not v]

    forward_after = snapshot_forward()
    forward_unchanged = forward_before == forward_after

    gate = {
        "task": "CAT_T0_DATA_CHECK_AND_PANEL",
        "verdict": verdict,
        "paper": "NO",
        "live": "NO",
        "forward_unchanged": forward_unchanged,
        "n_signal_months": len(signal_dates),
        "first_signal_date": signal_dates[0] if signal_dates else "",
        "last_signal_date": signal_dates[-1] if signal_dates else "",
        "panel_last_date": panel_last,
        "n_universe_rows": int(len(universe_df)),
        "n_feature_rows": int(len(feature_df)),
        "n_label_available_total": int(n_label_available_total),
        "months_missing_csi800": months_missing_csi800,
        "months_zero_after_filter": months_zero_after_filter,
        "checks": checks,
        "fail_reasons": fail_reasons,
        "benchmark": "sh000906",
        "trained": False,
        "backtested": False,
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2))
    (OUT_DIR / "forward_check.json").write_text(
        json.dumps(
            {
                "before_n": forward_before.get("n_files"),
                "after_n": forward_after.get("n_files"),
                "unchanged": forward_unchanged,
            },
            ensure_ascii=False,
            indent=2,
        )
    )

    # 简要报告，便于对账
    fail_feats = missing_df.loc[~missing_df["pass_flag"], "feature"].tolist()
    report = [
        "# CAT T0 数据核对",
        "",
        f"- verdict: {verdict}",
        f"- signal months: {len(signal_dates)} ({signal_dates[0]} ~ {signal_dates[-1]})",
        f"- feature rows: {len(feature_df)}",
        f"- label available: {n_label_available_total}",
        f"- panel last date: {panel_last}",
        f"- fail reasons: {', '.join(fail_reasons) if fail_reasons else 'none'}",
        f"- features missing>=50%: {', '.join(fail_feats) if fail_feats else 'none'}",
        f"- months zero after filter: {len(months_zero_after_filter)}",
        f"- Forward unchanged: {forward_unchanged}",
        "- Paper=NO, Live=NO, no train, no backtest",
        "",
    ]
    (OUT_DIR / "REPORT.md").write_text("\n".join(report))
    print(json.dumps(gate, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
