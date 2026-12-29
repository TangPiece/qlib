#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""智谱锁定口径的市场状态诊断（任务1 + M5 质量）。

只读已落盘策略净值与原始行情，不重跑单策略、不改参数。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

QLIB_CAL = Path("/Users/900game/.qlib/qlib_data/cn_data/calendars/day.txt")
QLIB_FEAT = Path("/Users/900game/.qlib/qlib_data/cn_data/features")
CSI300 = Path("/Users/900game/.qlib/qlib_data/cn_data/instruments/csi300.txt")
ETF_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据")
ROOT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output")
OUT_DIR = ROOT / "Zhipu_REGIME_SELECT_DIAG_v1"

STRATS = {
    "S001": ROOT / "DeepSeek_ETF_MA_Cross_v1",
    "S002": ROOT / "DeepSeek_ETF_XS_MOM_RSI_v1",
    "S003": ROOT / "DeepSeek_ETF_DC_ATR_v1",
    "S004": ROOT / "DeepSeek_ETF_BB_RSI2_v1",
    "S005": ROOT / "DeepSeek_ETF_XS_TREND_LOWVOL_v1",
    "S006": ROOT / "DeepSeek_ETF_REGIME_TREND_v1",
    "S007": ROOT / "DeepSeek_ETF_XS_RISKADJ_MOM_v1",
    "S008": ROOT / "DeepSeek_ETF_QUARTER_TREND_v1",
    "S009": ROOT / "DeepSeek_ETF_BROAD_TREND_LOWVOL_v1",
    "S010": ROOT / "DeepSeek_ETF_MACD_ADX_ATR_v1",
    "S012": ROOT / "DeepSeek_ETF_XS_TREND_VOLTARGET_v1",
}

IS_START, IS_END = "2015-01-05", "2019-12-31"
BT_END = "2025-12-31"


def load_calendar() -> list[str]:
    """读取 Qlib A 股交易日历。"""
    return [ln.strip() for ln in QLIB_CAL.read_text().splitlines() if ln.strip()]


def read_bin(code: str, field: str, calendar: list[str]) -> pd.Series:
    """把 Qlib day.bin 对齐到交易日历，缺失记 NaN。"""
    path = QLIB_FEAT / code.lower() / f"{field}.day.bin"
    arr = np.fromfile(path, dtype="<f4")
    start = int(arr[0])
    vals = arr[1:]
    idx, data = [], []
    for i, v in enumerate(vals):
        di = start + i
        if 0 <= di < len(calendar):
            idx.append(calendar[di])
            data.append(float(v) if np.isfinite(v) else np.nan)
    return pd.Series(data, index=idx, name=field)


def wilder_atr(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder ATR：首值用前 n 个 TR 的简单平均，其后递推，含当日。"""
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            (high - low).abs(),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr = pd.Series(np.nan, index=tr.index, dtype=float)
    if len(tr) < n:
        return atr
    first = float(tr.iloc[:n].mean())
    atr.iloc[n - 1] = first
    for i in range(n, len(tr)):
        prev = atr.iloc[i - 1]
        atr.iloc[i] = (prev * (n - 1) + float(tr.iloc[i])) / n
    return atr


def rolling_percentile_last(series: pd.Series, window: int, q: float) -> pd.Series:
    """滚动窗口经验分位，含当日，线性插值。"""
    vals = series.to_numpy(float)
    out = np.full(len(vals), np.nan)
    for i in range(window - 1, len(vals)):
        w = vals[i - window + 1 : i + 1]
        if np.isfinite(w).sum() < window:
            continue
        out[i] = float(np.quantile(w, q, method="linear"))
    return pd.Series(out, index=series.index)


def parse_csi300(path: Path) -> list[tuple[str, str, str]]:
    """解析 CSI300 PIT 成分区间。"""
    recs = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) != 3:
            continue
        recs.append((parts[0].strip().upper(), parts[1], parts[2]))
    return recs


def members_on(recs: list[tuple[str, str, str]], day: str) -> list[str]:
    """T 日生效的 CSI300 成分。"""
    return sorted({code for code, start, end in recs if start <= day <= end})


def load_eligible_union() -> pd.DataFrame:
    """各策略当日 eligible==1 代码的并集，用作 M6 宇宙。"""
    frames = []
    for sid, folder in STRATS.items():
        u = pd.read_csv(folder / "universe.csv", usecols=["date", "code", "eligible"])
        u = u.loc[u["eligible"] == 1, ["date", "code"]].copy()
        u["strategy_id"] = sid
        frames.append(u)
    all_u = pd.concat(frames, ignore_index=True)
    union = all_u.drop_duplicates(["date", "code"])
    return union


def load_etf_amount() -> pd.DataFrame:
    """读取 ETF 未复权日成交额；amount 源字段为千元。"""
    parts = []
    for fn in ["ETF日线_2010-2025_快上车整理.parquet", "ETF日线_2026_快上车整理.parquet"]:
        df = pd.read_parquet(ETF_ROOT / "日线数据" / fn, columns=["ts_code", "trade_date", "amount"])
        parts.append(df)
    raw = pd.concat(parts, ignore_index=True)
    raw["date"] = pd.to_datetime(raw["trade_date"].astype(str), format="%Y%m%d", errors="coerce")
    # 兼容已是日期字符串的情况
    bad = raw["date"].isna()
    if bad.any():
        raw.loc[bad, "date"] = pd.to_datetime(raw.loc[bad, "trade_date"], errors="coerce")
    raw["date"] = raw["date"].dt.strftime("%Y-%m-%d")
    raw["amount"] = pd.to_numeric(raw["amount"], errors="coerce")
    return raw.dropna(subset=["date", "ts_code"])


def compute_m5(calendar: list[str]) -> pd.DataFrame:
    """按锁定口径构造 CSI300 PIT 成分 pe_ttm 中位数及其 1200 日稳健 z。"""
    recs = parse_csi300(CSI300)
    codes = sorted({c for c, _, _ in recs})
    pe_map = {}
    for code in codes:
        path = QLIB_FEAT / code.lower() / "pe_ttm.day.bin"
        if path.exists():
            pe_map[code] = read_bin(code, "pe_ttm", calendar)
    rows = []
    last_valid_pe = np.nan
    last_valid_i = None
    cal_idx = {d: i for i, d in enumerate(calendar)}
    pe_hist = []
    for d in calendar:
        if d < "2010-01-04" or d > BT_END:
            continue
        mems = members_on(recs, d)
        vals = []
        for code in mems:
            s = pe_map.get(code)
            if s is None or d not in s.index:
                continue
            v = s.loc[d]
            if np.isfinite(v) and v > 0:
                vals.append(float(v))
        n_valid = len(vals)
        raw_pe = float(np.median(vals)) if n_valid >= 200 else np.nan
        pe_used = raw_pe
        source = "raw"
        if not np.isfinite(raw_pe):
            # 不足 200 只时最多沿用 10 个交易日
            if last_valid_i is not None and (cal_idx[d] - last_valid_i) <= 10 and np.isfinite(last_valid_pe):
                pe_used = last_valid_pe
                source = "carry"
            else:
                pe_used = np.nan
                source = "missing"
        else:
            last_valid_pe = raw_pe
            last_valid_i = cal_idx[d]
        pe_hist.append(pe_used)
        z = np.nan
        if len(pe_hist) >= 1200 and np.isfinite(pe_used):
            window = np.array(pe_hist[-1200:], dtype=float)
            if np.isfinite(window).sum() == 1200:
                base = float(np.median(window))
                mad = float(np.median(np.abs(window - base)))
                if mad > 0:
                    z = (pe_used - base) / (1.4826 * mad)
        rows.append(
            {
                "date": d,
                "n_members": len(mems),
                "n_valid_pe": n_valid,
                "pe_raw": raw_pe,
                "pe_used": pe_used,
                "pe_source": source,
                "m5_z": z,
            }
        )
    return pd.DataFrame(rows)


def classify_state(row: pd.Series, use_m5: bool) -> tuple[str, str]:
    """按锁定优先级给出互斥状态与指令。诊断阶段默认 M5 关闭。"""
    m4 = bool(row["m4_trigger"])
    m6 = row["m6"]
    m6_hot = bool(np.isfinite(m6) and m6 > 1.2)
    if m4 or m6_hot:
        return "C", "CASH"
    m2 = row["m2"]
    m5 = row["m5_z"] if use_m5 else np.nan
    m5_ok = bool(use_m5 and np.isfinite(m5))
    if np.isfinite(m2) and m2 < -0.05:
        if m5_ok and m5 < -1.0:
            return "D", "S005"
        return "D", "CASH"
    m1 = int(row["m1"]) if np.isfinite(row["m1"]) else 0
    if m1 == 1 and np.isfinite(m2) and m2 > 0.05:
        if np.isfinite(row["m3"]) and row["m3"] > 0.25:
            return "A", "S008"
        return "A", "S005"
    # 兜底 B
    if m5_ok and m5 > 1.0:
        return "B", "S012"
    if m5_ok and m5 < -1.0:
        return "B", "S005"
    if np.isfinite(row["m3"]) and row["m3"] > 0.25:
        return "B", "S012"
    return "B", "S005"


def period_metrics(nav: pd.Series, start: str, end: str) -> dict:
    """与既有单策略一致：用 start 收盘净值到 end 的区间指标。"""
    nav = nav.sort_index()
    dates = [d for d in nav.index if start < d <= end]
    nav_start = float(nav.loc[start])
    nav_end = float(nav.loc[end])
    rets = []
    prev = nav_start
    for d in dates:
        cur = float(nav.loc[d])
        rets.append(cur / prev - 1.0)
        prev = cur
    r = np.array(rets, dtype=float)
    n = len(r)
    ann = (nav_end / nav_start) ** (252.0 / n) - 1.0 if n > 0 and nav_start > 0 else np.nan
    sharpe = float((np.mean(r) / np.std(r, ddof=1)) * np.sqrt(252)) if n > 1 and np.std(r, ddof=1) > 0 else np.nan
    path = [nav_start] + [float(nav.loc[d]) for d in dates]
    peak = path[0]
    mdd = 0.0
    for v in path:
        peak = max(peak, v)
        dd = 1.0 - v / peak if peak > 0 else 0.0
        mdd = max(mdd, dd)
    return {"ann_return": ann, "sharpe": sharpe, "max_drawdown": mdd, "nav_start": nav_start, "nav_end": nav_end, "N": n}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    calendar = load_calendar()
    print("load HS300...")
    close = read_bin("sh000300", "close", calendar)
    high = read_bin("sh000300", "high", calendar)
    low = read_bin("sh000300", "low", calendar)
    hs = pd.DataFrame({"close": close, "high": high, "low": low}).dropna()
    hs["ma20"] = hs["close"].rolling(20, min_periods=20).mean()
    hs["ma60"] = hs["close"].rolling(60, min_periods=60).mean()
    hs["ma200"] = hs["close"].rolling(200, min_periods=200).mean()
    hs["m1"] = ((hs["close"] > hs["ma20"]) & (hs["ma20"] > hs["ma60"])).astype(int)
    hs["m2"] = (hs["close"] - hs["ma200"]) / hs["ma200"]
    logret = np.log(hs["close"] / hs["close"].shift(1))
    hs["m3"] = logret.rolling(20, min_periods=20).std(ddof=1) * np.sqrt(252)
    hs["atr14"] = wilder_atr(hs["high"], hs["low"], hs["close"], 14)
    hs["atr80"] = rolling_percentile_last(hs["atr14"], 252, 0.80)
    hs["m4_trigger"] = hs["atr14"] > hs["atr80"]

    print("load eligible union and ETF amount...")
    union = load_eligible_union()
    amt = load_etf_amount()
    merged = union.merge(amt, left_on=["date", "code"], right_on=["date", "ts_code"], how="left")
    daily_amt = merged.groupby("date", as_index=True)["amount"].sum(min_count=1).sort_index()
    # 对齐到 HS300 交易日；无合格标的日记 0
    amt_aln = daily_amt.reindex(hs.index).fillna(0.0)
    m6 = amt_aln.rolling(5, min_periods=5).mean() / amt_aln.rolling(60, min_periods=60).mean()
    hs["m6"] = m6
    hs["union_n"] = union.groupby("date")["code"].nunique().reindex(hs.index).fillna(0).astype(int)

    print("compute M5 quality...")
    m5 = compute_m5(calendar)
    hs = hs.join(m5.set_index("date")[["m5_z", "pe_used", "n_valid_pe", "pe_source"]], how="left")

    rows = []
    for d, row in hs.iterrows():
        if d < IS_START or d > BT_END:
            continue
        st_off, cmd_off = classify_state(row, use_m5=False)
        st_on, cmd_on = classify_state(row, use_m5=True)
        rows.append(
            {
                "date": d,
                "m1": row["m1"],
                "m2": row["m2"],
                "m3": row["m3"],
                "atr14": row["atr14"],
                "atr80": row["atr80"],
                "m4_trigger": int(bool(row["m4_trigger"])) if pd.notna(row["m4_trigger"]) else np.nan,
                "m6": row["m6"],
                "union_n": row["union_n"],
                "m5_z": row["m5_z"],
                "state_m5off": st_off,
                "cmd_m5off": cmd_off,
                "state_m5on": st_on,
                "cmd_m5on": cmd_on,
            }
        )
    regime = pd.DataFrame(rows)
    regime.to_csv(OUT_DIR / "regime_daily.csv", index=False)

    print("task1 matrix...")
    # 状态 T 配对 T+1 策略日收益；样本内标签日落在 2015-01-05~2019-12-30
    cal_bt = [d for d in calendar if IS_START <= d <= IS_END]
    next_map = {cal_bt[i]: cal_bt[i + 1] for i in range(len(cal_bt) - 1)}
    navs = {}
    for sid, folder in STRATS.items():
        nav = pd.read_csv(folder / "daily_nav.csv")
        nav["date"] = nav["date"].astype(str)
        navs[sid] = nav.set_index("date")["nav"].astype(float)

    matrix_rows = []
    pair_rows = []
    for sid, nav in navs.items():
        recs = []
        for t, t1 in next_map.items():
            st = regime.loc[regime["date"] == t, "state_m5off"]
            if st.empty or t not in nav.index or t1 not in nav.index:
                continue
            ret = float(nav.loc[t1] / nav.loc[t] - 1.0)
            recs.append({"strategy_id": sid, "label_date": t, "return_date": t1, "state": st.iloc[0], "ret": ret})
        pair = pd.DataFrame(recs)
        pair_rows.append(pair)
        for state in ["A", "B", "C", "D"]:
            sub = pair[pair["state"] == state]
            matrix_rows.append(
                {
                    "strategy_id": sid,
                    "state": state,
                    "n_days": int(len(sub)),
                    "mean_daily_return_pct": float(sub["ret"].mean() * 100) if len(sub) else np.nan,
                    "win_rate_pct": float((sub["ret"] > 0).mean() * 100) if len(sub) else np.nan,
                }
            )
    matrix = pd.DataFrame(matrix_rows)
    matrix.to_csv(OUT_DIR / "task1_state_strategy_matrix.csv", index=False)
    pd.concat(pair_rows, ignore_index=True).to_csv(OUT_DIR / "task1_pairs.csv", index=False)

    # 样本内状态天数
    is_reg = regime[(regime["date"] >= IS_START) & (regime["date"] <= IS_END)]
    state_days = is_reg["state_m5off"].value_counts().to_dict()

    # M5 质量：样本内 missing 与 |dz|>3
    m5_is = m5[(m5["date"] >= IS_START) & (m5["date"] <= IS_END)].copy()
    missing_ratio = float(m5_is["m5_z"].isna().mean())
    z = m5_is["m5_z"].to_numpy(float)
    dz = np.abs(np.diff(z))
    jump_ratio = float(np.nanmean(dz > 3)) if len(dz) else np.nan
    m5_enable = bool(missing_ratio <= 0.20 and (jump_ratio < 0.005 if np.isfinite(jump_ratio) else False))

    s005 = period_metrics(navs["S005"], IS_START, IS_END)
    s008 = period_metrics(navs["S008"], IS_START, IS_END)

    meta = {
        "paper": "NO",
        "live": "NO",
        "m6_universe": "strategy_eligible_union",
        "m5_enable_by_locked_rule": m5_enable,
        "m5_is_missing_ratio": missing_ratio,
        "m5_is_jump_ratio": jump_ratio,
        "is_state_days_m5off": state_days,
        "s005_in_sample": s005,
        "s008_in_sample": s008,
        "task2_status": "pending_holding_replay",
        "note": "任务1按 M5 关闭口径。任务2需持仓重放，尚未执行。",
    }
    (OUT_DIR / "diag_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    m5.to_csv(OUT_DIR / "m5_daily.csv", index=False)

    print(matrix.to_string(index=False))
    print(json.dumps(meta, ensure_ascii=False, indent=2, default=float))
    print("wrote", OUT_DIR)


if __name__ == "__main__":
    main()
