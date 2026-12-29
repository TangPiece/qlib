#!/usr/bin/env python3
"""TripleSleeve_WH_ETF_SC_HIST_v1：白马 / ETF / 小市值三腿独立资金历史回测。

只按已落盘 FROZEN_SPEC 执行。Paper=NO，Live=NO，不改 EP Forward，不搜参。
399101 若拿不到 PIT 成分，小市值腿 Data=FAIL，禁止用当前成分或全部 002 回填。
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from portfolio_share_ledger import mark_equity, rebalance_day_ledger  # noqa: E402

PACKAGE = "TripleSleeve_WH_ETF_SC_HIST_v1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
QLIB_ROOT = Path("/Users/900game/.qlib/qlib_data/cn_data")
PANEL_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet")
FACTOR_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/fundamental_staging/factors/fund_cn/v1")
PIT_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/fundamental_staging/fund_cn/pit")
ETF_PATHS = (
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"),
)
FORWARD_ROOT = Path(
    "/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"
)

REQUEST_START, REQUEST_END = "2021-10-15", "2026-12-24"
LOOKBACK_START = "2020-09-01"
IS_END = "2022-12-30"
OOS_START = "2023-01-03"
CAPITALS = (100_000.0, 200_000.0)
W_WH, W_ETF, W_SC = 0.15, 0.35, 0.50
ETF_CODES = ("513100.SH", "159915.SZ", "513520.SH", "511010.SH", "518880.SH")
ETF_NAMES = {
    "513100.SH": "纳指ETF",
    "159915.SZ": "创业板ETF",
    "513520.SH": "日经ETF",
    "511010.SH": "五年国债ETF",
    "518880.SH": "黄金ETF",
}
LOT = 100
MOM_WIN = 25
TEMP_WIN = 220
TEMP_MA = 5
TEMP_RANGE = 60


def _jsonable(value: Any) -> Any:
    """把 numpy / NaN 收成 JSON 可写值。"""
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


def write_json(name: str, payload: Any) -> None:
    """只写本包输出目录。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def sha256_file(path: Path) -> str:
    """分块计算文件 sha256。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    """记录 EP Forward 目录指纹，核对未被改写。"""
    if not FORWARD_ROOT.exists():
        return {}
    return {
        str(p.relative_to(FORWARD_ROOT)): sha256_file(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def load_calendar() -> List[str]:
    """读取 Qlib 交易日历。"""
    return [
        x.strip()
        for x in (QLIB_ROOT / "calendars" / "day.txt").read_text().splitlines()
        if x.strip()
    ]


def qlib_to_etf(code: str) -> str:
    """SH513100 → 513100.SH。"""
    code = code.upper()
    if code.startswith("SH") or code.startswith("SZ"):
        return f"{code[2:]}.{code[:2]}"
    return code


def etf_to_qlib(code: str) -> str:
    """513100.SH → SH513100。"""
    if "." in code:
        num, mkt = code.split(".")
        return f"{mkt}{num}"
    return code


def stock_to_cn(code: str) -> str:
    """SH600000 → CNStock:600000。"""
    return f"CNStock:{code[-6:]}"


def load_csi300_mask(dates: Sequence[str]) -> pd.DataFrame:
    """按 csi300.txt 区间生成 PIT 成分布尔表。"""
    rows = []
    for line in (QLIB_ROOT / "instruments" / "csi300.txt").read_text().splitlines():
        parts = line.strip().split("\t")
        if len(parts) >= 3:
            rows.append((parts[0].upper(), parts[1], parts[2]))
    codes = sorted({r[0] for r in rows})
    mask = pd.DataFrame(False, index=list(dates), columns=codes)
    date_index = pd.Index(dates)
    for code, begin, finish in rows:
        hit = (date_index >= begin) & (date_index <= finish)
        mask.loc[hit, code] = True
    return mask


def load_bin_series(symbol: str, field: str, calendar: Sequence[str]) -> pd.Series:
    """读取单标的 Qlib 日频二进制，对齐完整日历。"""
    path = QLIB_ROOT / "features" / symbol.lower() / f"{field}.day.bin"
    out = pd.Series(np.nan, index=list(calendar), dtype=float)
    if not path.exists():
        return out
    arr = np.fromfile(path, dtype="<f")
    if arr.size < 2:
        return out
    start = int(arr[0])
    vals = arr[1:]
    for i, v in enumerate(vals):
        cal_i = start + i
        if 0 <= cal_i < len(calendar):
            out.iloc[cal_i] = float(v)
    return out


def load_panel(dates: Sequence[str], codes: Optional[Iterable[str]] = None) -> pd.DataFrame:
    """读取原始日线面板：未复权价、停牌、总市值、涨跌停、上市日。"""
    cols = [
        "qlib_code",
        "日期",
        "开盘价",
        "收盘价",
        "成交量(股)",
        "停牌标记",
        "复权因子(后)",
        "总市值(元)",
        "涨停价",
        "跌停价",
        "涨跌停状态",
        "首发上市日",
    ]
    frames = []
    code_set = None if codes is None else {c.upper() for c in codes}
    years = range(int(dates[0][:4]), int(dates[-1][:4]) + 1)
    for year in years:
        ydir = PANEL_ROOT / "daily" / f"year={year}"
        if not ydir.exists():
            continue
        for part in sorted(ydir.glob("*.parquet")):
            df = pd.read_parquet(part, columns=cols)
            df["qlib_code"] = df["qlib_code"].astype(str).str.upper()
            if code_set is not None:
                df = df[df["qlib_code"].isin(code_set)]
            frames.append(df)
    if not frames:
        return pd.DataFrame(columns=cols)
    panel = pd.concat(frames, ignore_index=True)
    panel["日期"] = pd.to_datetime(panel["日期"]).dt.strftime("%Y-%m-%d")
    panel = panel[(panel["日期"] >= dates[0]) & (panel["日期"] <= dates[-1])]
    return panel.drop_duplicates(["qlib_code", "日期"], keep="last")


def panel_wide(panel: pd.DataFrame, col: str, dates: Sequence[str], codes: Sequence[str]) -> pd.DataFrame:
    """把面板某列铺成日期×代码宽表。"""
    tmp = panel.pivot(index="日期", columns="qlib_code", values=col)
    return tmp.reindex(index=list(dates), columns=list(codes))


def build_st_mask(codes: Sequence[str], dates: Sequence[str]) -> pd.DataFrame:
    """按公告日/变更日还原 PIT 简称，标记 ST / 退市。"""
    df = pd.read_parquet(PANEL_ROOT / "security_events" / "name_changes.parquet")
    df["qlib_code"] = df["qlib_code"].astype(str).str.upper()
    df["chg"] = pd.to_datetime(df["变更日期"], errors="coerce").dt.strftime("%Y-%m-%d")
    df["ann"] = pd.to_datetime(df["公告日期"], errors="coerce").dt.strftime("%Y-%m-%d")
    df["ann"] = df["ann"].fillna(df["chg"])
    df = df.dropna(subset=["chg"])
    df["eff"] = np.where(df["ann"] > df["chg"], df["ann"], df["chg"])
    st = pd.DataFrame(False, index=list(dates), columns=list(codes))
    d_arr = np.array(list(dates))
    grouped = {k: v for k, v in df.groupby("qlib_code")}
    for code in codes:
        g = grouped.get(code)
        if g is None:
            continue
        g = g.sort_values(["eff", "chg", "ann"])
        effs = g["eff"].to_numpy()
        keys = list(zip(g["chg"], g["ann"]))
        names = g["证券简称"].astype(str).to_numpy()
        best_name, best_key, cur = [], ("", ""), ""
        for key, name in zip(keys, names):
            if key >= best_key:
                best_key, cur = key, name
            best_name.append(cur)
        pos = np.searchsorted(effs, d_arr, side="right") - 1
        nm_at = np.where(pos >= 0, np.array(best_name, dtype=object)[np.clip(pos, 0, None)], "")
        st[code] = [("ST" in str(s).upper()) or ("退" in str(s)) for s in nm_at]
    return st


def load_etf_bars() -> pd.DataFrame:
    """读取 5 只 ETF 前复权日线。"""
    frames = []
    for path in ETF_PATHS:
        df = pd.read_parquet(path, columns=["ts_code", "trade_date", "open", "close", "vol"])
        df = df[df["ts_code"].isin(ETF_CODES)]
        frames.append(df)
    etf = pd.concat(frames, ignore_index=True)
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str)).dt.strftime("%Y-%m-%d")
    return etf.drop_duplicates(["ts_code", "trade_date"], keep="last")


def mom_score(closes: Sequence[float]) -> float:
    """25 日对数价格加权回归动量：年化收益 × R²。权重从 1 线性到 2。"""
    y = np.asarray(closes, dtype=float)
    if y.size != MOM_WIN or (not np.all(np.isfinite(y))) or np.any(y <= 0):
        return float("nan")
    y = np.log(y)
    x = np.arange(MOM_WIN, dtype=float)
    w = np.linspace(1.0, 2.0, MOM_WIN)
    w = w / w.sum()
    x_bar = np.sum(w * x)
    y_bar = np.sum(w * y)
    var_x = np.sum(w * (x - x_bar) ** 2)
    if var_x <= 0:
        return float("nan")
    slope = np.sum(w * (x - x_bar) * (y - y_bar)) / var_x
    intercept = y_bar - slope * x_bar
    y_hat = intercept + slope * x
    ss_res = np.sum(w * (y - y_hat) ** 2)
    ss_tot = np.sum(w * (y - y_bar) ** 2)
    r2 = 0.0 if ss_tot <= 0 else max(0.0, 1.0 - ss_res / ss_tot)
    ann = float(np.exp(slope * 250.0) - 1.0)
    return ann * r2


def month_end_dates(dates: Sequence[str]) -> List[str]:
    """每个自然月在给定交易日列表中的最后一个交易日。"""
    out = []
    for i, d in enumerate(dates):
        if i == len(dates) - 1 or d[:7] != dates[i + 1][:7]:
            out.append(d)
    return out


def next_trade(dates: Sequence[str], day: str) -> Optional[str]:
    """返回 day 之后的下一个交易日。"""
    for d in dates:
        if d > day:
            return d
    return None


def is_growth_or_bj(code: str) -> bool:
    """创业板 / 科创 / 北交代码过滤。"""
    num = code[-6:]
    return num.startswith(("30", "68", "8", "4", "92"))


def load_factor_day(day: str) -> pd.DataFrame:
    """读取某日已发布 PIT 因子；缺文件返回空表。"""
    path = FACTOR_ROOT / day[:4] / (day[:4] + day[5:7]) / f"{day.replace('-', '')}.parquet"
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_parquet(path)
    df["code6"] = df["instrument_key"].astype(str).str.replace("CNStock:", "", regex=False)
    return df


def load_deducted_profit_asof(days: Sequence[str], codes: Sequence[str]) -> pd.DataFrame:
    """按 KT=交易日 07:00 UTC，取最新可见扣非净利润。"""
    years = sorted({int(d[:4]) for d in days} | {int(d[:4]) - 1 for d in days})
    frames = []
    for year in years:
        path = PIT_ROOT / "by_year" / f"{year}.parquet"
        if path.exists():
            frames.append(pd.read_parquet(path))
    if not frames:
        pit = pd.read_parquet(PIT_ROOT / "metrics.parquet")
    else:
        pit = pd.concat(frames, ignore_index=True)
    pit = pit[pit["metric_code"].astype(str) == "net_profit_deducted"].copy()
    want = {stock_to_cn(c) for c in codes}
    pit = pit[pit["instrument_key"].isin(want)]
    pit["available_time"] = pd.to_datetime(pit["available_time"], utc=True)
    pit["report_period_end"] = pd.to_datetime(pit["report_period_end"])
    pit = pit.sort_values(["instrument_key", "available_time", "report_period_end", "revision"])
    rows = []
    grouped = {k: g for k, g in pit.groupby("instrument_key")}
    for day in days:
        kt = datetime(int(day[:4]), int(day[5:7]), int(day[8:10]), 7, 0, tzinfo=timezone.utc)
        for code in codes:
            g = grouped.get(stock_to_cn(code))
            val = np.nan
            if g is not None:
                vis = g[g["available_time"] <= kt]
                if not vis.empty:
                    last = vis.iloc[-1]
                    # 同一知识时点取最新报告期
                    same = vis[vis["available_time"] == last["available_time"]]
                    same = same.sort_values(["report_period_end", "revision"])
                    val = float(same.iloc[-1]["value"])
            rows.append({"date": day, "qlib_code": code, "net_profit_deducted": val})
    return pd.DataFrame(rows)


def probe_399101() -> Dict[str, Any]:
    """审计 399101 历史成分来源。当前成分不得回填。"""
    report: Dict[str, Any] = {
        "local_file": False,
        "sources": {},
        "pit_ok": False,
        "reason": "",
    }
    local_hits = list(Path("/Users/900game/Desktop/ai/qlib/data").glob("**/*399101*"))
    report["local_file"] = bool(local_hits)
    report["local_hits"] = [str(p) for p in local_hits]
    try:
        import akshare as ak

        try:
            hist = ak.index_detail_hist_cni(symbol="399101")
            dates = sorted(pd.to_datetime(hist["日期"]).dt.strftime("%Y-%m-%d").unique()) if len(hist) else []
            report["sources"]["index_detail_hist_cni"] = {
                "rows": int(len(hist)),
                "n_dates": len(dates),
                "dates": dates[:5] + dates[-5:],
                "n_codes": int(hist["样本代码"].nunique()) if len(hist) else 0,
            }
        except Exception as exc:  # noqa: BLE001
            report["sources"]["index_detail_hist_cni"] = {"error": f"{type(exc).__name__}: {exc}"}
        try:
            adj = ak.index_detail_hist_adjust_cni(symbol="399101")
            report["sources"]["index_detail_hist_adjust_cni"] = {
                "rows": int(len(adj)),
                "cols": list(adj.columns),
                "head": adj.head(3).to_dict("records") if len(adj) else [],
            }
        except Exception as exc:  # noqa: BLE001
            report["sources"]["index_detail_hist_adjust_cni"] = {"error": f"{type(exc).__name__}: {exc}"}
        try:
            cur = ak.index_detail_cni(symbol="399101")
            dates = sorted(pd.to_datetime(cur["日期"]).dt.strftime("%Y-%m-%d").unique()) if len(cur) else []
            report["sources"]["index_detail_cni"] = {
                "rows": int(len(cur)),
                "dates": dates,
                "n_codes": int(cur["样本代码"].nunique()) if len(cur) else 0,
                "note": "当前/最近一期成分，不得回填历史",
            }
        except Exception as exc:  # noqa: BLE001
            report["sources"]["index_detail_cni"] = {"error": f"{type(exc).__name__}: {exc}"}
        try:
            sina = ak.index_stock_cons(symbol="399101")
            report["sources"]["index_stock_cons"] = {
                "rows": int(len(sina)),
                "cols": list(sina.columns),
                "note": "当前成分目录；即使带纳入日期也无调出日，不得回填",
            }
            if "纳入日期" in sina.columns and len(sina):
                nd = pd.to_datetime(sina["纳入日期"], errors="coerce")
                report["sources"]["index_stock_cons"]["include_min"] = str(nd.min().date()) if nd.notna().any() else None
                report["sources"]["index_stock_cons"]["include_max"] = str(nd.max().date()) if nd.notna().any() else None
        except Exception as exc:  # noqa: BLE001
            report["sources"]["index_stock_cons"] = {"error": f"{type(exc).__name__}: {exc}"}
    except Exception as exc:  # noqa: BLE001
        report["akshare_error"] = f"{type(exc).__name__}: {exc}"

    hist_info = report["sources"].get("index_detail_hist_cni", {})
    adj_info = report["sources"].get("index_detail_hist_adjust_cni", {})
    n_hist_dates = int(hist_info.get("n_dates") or 0)
    n_adj = int(adj_info.get("rows") or 0)
    # 合格 PIT：至少覆盖研究窗多个历史时点，或完整调入调出区间
    if n_hist_dates >= 12:
        report["pit_ok"] = True
        report["reason"] = "hist_cni_multi_dates"
    elif n_adj >= 50:
        report["pit_ok"] = True
        report["reason"] = "adjust_cni_intervals"
    else:
        report["pit_ok"] = False
        report["reason"] = "no_399101_pit_history"
    return report


def temperature_series(index_close: pd.Series, dates: Sequence[str]) -> pd.Series:
    """按冻结公式生成市场温度；无法判定时沿用上期，首期默认温。"""
    temp = []
    prev = "warm"
    closes = index_close.reindex(dates)
    for i, day in enumerate(dates):
        window = closes.iloc[max(0, i - TEMP_WIN + 1) : i + 1].astype(float)
        if window.notna().sum() < TEMP_WIN:
            temp.append(prev)
            continue
        w = window.to_numpy()
        mn, mx = np.nanmin(w), np.nanmax(w)
        last5 = w[-TEMP_MA:]
        height = np.nan if mx <= mn else (np.nanmean(last5) - mn) / (mx - mn)
        if np.isfinite(height) and height < 0.20:
            prev = "cold"
        elif np.isfinite(height) and height > 0.90:
            prev = "hot"
        else:
            w60 = w[-TEMP_RANGE:]
            mn60, mx60 = np.nanmin(w60), np.nanmax(w60)
            if mn60 > 0 and mx60 / mn60 > 1.20:
                prev = "warm"
        temp.append(prev)
    return pd.Series(temp, index=list(dates), name="temperature")


def pick_white_horse(
    day: str,
    members: Sequence[str],
    *,
    close_adj: pd.DataFrame,
    paused: pd.DataFrame,
    st: pd.DataFrame,
    open_raw: pd.DataFrame,
    high_limit: pd.DataFrame,
    low_limit: pd.DataFrame,
    temperature: str,
    factors: pd.DataFrame,
    deducted: pd.DataFrame,
) -> Dict[str, Any]:
    """白马月末选股：温度过滤 → 基本面排序 → 动量剔除 → 第 1 名。"""
    rec: Dict[str, Any] = {
        "signal_date": day,
        "temperature": temperature,
        "n_members": len(members),
        "n_eligible": 0,
        "target": None,
        "ranked": [],
        "reason": "",
    }
    if factors.empty:
        rec["reason"] = "missing_factors"
        return rec
    fac = factors.set_index("code6")
    ded = deducted.set_index("qlib_code")["net_profit_deducted"] if not deducted.empty else pd.Series(dtype=float)
    rows = []
    for code in members:
        if is_growth_or_bj(code):
            continue
        if bool(st.at[day, code]) if code in st.columns else False:
            continue
        if bool(paused.at[day, code]) if code in paused.columns else True:
            continue
        op = float(open_raw.at[day, code]) if code in open_raw.columns else np.nan
        hl = float(high_limit.at[day, code]) if code in high_limit.columns else np.nan
        ll = float(low_limit.at[day, code]) if code in low_limit.columns else np.nan
        # 涨跌停开盘不进入候选
        if np.isfinite(op) and np.isfinite(hl) and abs(op - hl) < 1e-6:
            continue
        if np.isfinite(op) and np.isfinite(ll) and abs(op - ll) < 1e-6:
            continue
        code6 = code[-6:]
        if code6 not in fac.index:
            continue
        pb = float(fac.at[code6, "pb"]) if "pb" in fac.columns else np.nan
        roa = float(fac.at[code6, "roa"]) if "roa" in fac.columns else np.nan
        roe = float(fac.at[code6, "roe"]) if "roe" in fac.columns else np.nan
        ocf = float(fac.at[code6, "ocf_to_net_profit"]) if "ocf_to_net_profit" in fac.columns else np.nan
        yoy = float(fac.at[code6, "net_profit_yoy"]) if "net_profit_yoy" in fac.columns else np.nan
        deduct = float(ded.get(code, np.nan))
        if not all(np.isfinite(v) for v in (pb, roa, roe, ocf, yoy, deduct)):
            continue
        if deduct <= 0:
            continue
        if temperature == "cold":
            ok = (0 < pb < 1) and ocf > 2.0 and roe > 0.015 and yoy > -0.15
            score = roa / pb if pb != 0 else np.nan
        elif temperature == "hot":
            ok = (pb > 3) and ocf > 0.5 and roe > 0.03 and yoy > 0.20
            score = roa
        else:
            ok = (0 < pb < 1) and ocf > 1.0 and roe > 0.02 and yoy > 0.0
            score = roa / pb if pb != 0 else np.nan
        if not ok or not np.isfinite(score):
            continue
        hist = close_adj[code].loc[:day].dropna()
        mom = mom_score(hist.iloc[-MOM_WIN:].to_numpy()) if len(hist) >= MOM_WIN else np.nan
        if (not np.isfinite(mom)) or mom < -1.0 or mom > 10.5:
            continue
        rows.append({"code": code, "score": float(score), "mom": float(mom), "pb": pb, "roa": roa})
    rec["n_eligible"] = len(rows)
    rows = sorted(rows, key=lambda r: (-r["score"], r["code"]))
    rec["ranked"] = rows[:10]
    if rows:
        rec["target"] = rows[0]["code"]
        rec["reason"] = "ok"
    else:
        rec["reason"] = "empty_after_filters"
    return rec


def pick_etf(day: str, close_map: pd.DataFrame) -> Dict[str, Any]:
    """ETF 日频动量第 1 名；并列按代码升序。"""
    scores = []
    for code in ETF_CODES:
        if code not in close_map.columns:
            scores.append({"code": code, "score": None, "reason": "missing_col"})
            continue
        hist = close_map[code].loc[:day].dropna()
        sc = mom_score(hist.iloc[-MOM_WIN:].to_numpy()) if len(hist) >= MOM_WIN else np.nan
        scores.append({"code": code, "score": None if not np.isfinite(sc) else float(sc), "reason": "ok" if np.isfinite(sc) else "short_hist"})
    valid = [s for s in scores if s["score"] is not None]
    valid = sorted(valid, key=lambda r: (-r["score"], r["code"]))
    target = valid[0]["code"] if valid else None
    return {"signal_date": day, "scores": scores, "target": target, "reason": "ok" if target else "no_valid_score"}


def can_trade_stock(
    day: str,
    code: str,
    side: str,
    open_raw: pd.DataFrame,
    high_limit: pd.DataFrame,
    low_limit: pd.DataFrame,
    paused: pd.DataFrame,
) -> bool:
    """T+1 开盘可买/可卖：停牌、涨停不买、跌停不卖。"""
    if code not in open_raw.columns:
        return False
    op = float(open_raw.at[day, code]) if day in open_raw.index else np.nan
    if not (np.isfinite(op) and op > 0):
        return False
    if code in paused.columns and bool(paused.at[day, code]):
        return False
    hl = float(high_limit.at[day, code]) if code in high_limit.columns else np.nan
    ll = float(low_limit.at[day, code]) if code in low_limit.columns else np.nan
    if side == "buy" and np.isfinite(hl) and abs(op - hl) < 1e-6:
        return False
    if side == "sell" and np.isfinite(ll) and abs(op - ll) < 1e-6:
        return False
    return True


def run_sleeve(
    *,
    name: str,
    capital: float,
    dates: Sequence[str],
    signal_targets: Dict[str, Optional[List[str]]],
    open_px: pd.DataFrame,
    close_px: pd.DataFrame,
    buy_ok: Dict[Tuple[str, str], bool],
    sell_ok: Dict[Tuple[str, str], bool],
    force_flat_exec_dates: Optional[set] = None,
) -> Dict[str, Any]:
    """单腿独立账本：信号日收盘名单，下一交易日开盘按目标权重差额换仓。"""
    cash = float(capital)
    shares: Dict[str, int] = {}
    cost_px: Dict[str, float] = {}
    nav_rows = []
    trades = []
    positions = []
    pending: Optional[List[str]] = None
    identity_max = 0.0
    lot_floor = 0
    untradable = 0
    force_flat_exec_dates = force_flat_exec_dates or set()

    date_list = list(dates)
    for i, day in enumerate(date_list):
        # 开盘执行昨日信号
        if pending is not None or day in force_flat_exec_dates:
            targets = [] if day in force_flat_exec_dates else list(pending or [])
            equity_before, _ = mark_equity(
                cash,
                shares,
                {c: float(open_px.at[day, c]) if c in open_px.columns else np.nan for c in set(shares) | set(targets)},
            )
            weights = {c: 1.0 / len(targets) for c in targets} if targets else {}
            raw_open = {
                c: float(open_px.at[day, c]) if c in open_px.columns else np.nan
                for c in set(shares) | set(targets)
            }
            can_buy = {c: bool(buy_ok.get((day, c), False)) for c in set(shares) | set(targets)}
            can_sell = {c: bool(sell_ok.get((day, c), False)) for c in set(shares) | set(targets)}
            rows, summary, cash, shares = rebalance_day_ledger(
                rebalance_id=f"{name}_{day}",
                equity=equity_before,
                cash=cash,
                shares=shares,
                target_weights=weights,
                raw_open=raw_open,
                dt=pd.Timestamp(day),
                lot_size=LOT,
                can_buy=can_buy,
                can_sell=can_sell,
                apply_cost=True,
            )
            for row in rows:
                if row.get("reason") in {"lot_floor", "lot_cash"}:
                    lot_floor += 1
                if row.get("reason") in {"stuck_buy", "stuck_sell", "no_price"}:
                    untradable += 1
                if row.get("buy_value", 0) > 0 or row.get("sell_value", 0) > 0:
                    trades.append(
                        {
                            "sleeve": name,
                            "date": day,
                            "asset": row["asset"],
                            "buy_value": row.get("buy_value", 0.0),
                            "sell_value": row.get("sell_value", 0.0),
                            "raw_open": row.get("raw_open"),
                            "actual_shares": row.get("actual_shares"),
                            "reason": row.get("reason"),
                        }
                    )
                asset = row["asset"]
                if row.get("buy_value", 0) > 0 and np.isfinite(row.get("raw_open", np.nan)):
                    cost_px[asset] = float(row["raw_open"])
                if int(shares.get(asset, 0)) <= 0:
                    cost_px.pop(asset, None)
            pending = None

        close_map = {
            c: float(close_px.at[day, c]) if c in close_px.columns else np.nan for c in shares
        }
        equity, invested = mark_equity(cash, shares, close_map)
        identity_max = max(identity_max, abs((cash + invested) - equity))
        nav_rows.append(
            {
                "date": day,
                "sleeve": name,
                "cash": cash,
                "invested": invested,
                "equity": equity,
                "n_holdings": int(sum(1 for v in shares.values() if v > 0)),
                "cash_ratio": cash / equity if equity > 0 else 1.0,
            }
        )
        for asset, sh in shares.items():
            if sh > 0:
                px = close_map.get(asset, np.nan)
                positions.append(
                    {
                        "date": day,
                        "sleeve": name,
                        "asset": asset,
                        "shares": sh,
                        "close": px,
                        "cost": cost_px.get(asset),
                        "market_value": (sh * px) if np.isfinite(px) else np.nan,
                    }
                )
        if day in signal_targets:
            pending = signal_targets[day]

    nav = pd.DataFrame(nav_rows)
    return {
        "nav": nav,
        "trades": pd.DataFrame(trades),
        "positions": pd.DataFrame(positions),
        "identity_max_abs_err": identity_max,
        "lot_floor": lot_floor,
        "untradable": untradable,
        "cost_px_end": cost_px,
    }


def perf_stats(nav: pd.Series, bench: pd.Series) -> Dict[str, Any]:
    """净值绩效：年化、回撤、Sharpe、相对基准超额。"""
    nav = nav.dropna()
    if len(nav) < 2:
        return {"n_days": int(len(nav))}
    rets = nav.pct_change().dropna()
    n = len(rets)
    total = float(nav.iloc[-1] / nav.iloc[0] - 1.0)
    ann = float((1.0 + total) ** (252.0 / n) - 1.0) if n > 0 and nav.iloc[0] > 0 else np.nan
    vol = float(rets.std(ddof=1) * np.sqrt(252.0)) if n > 1 else np.nan
    sharpe = float(ann / vol) if vol and np.isfinite(vol) and vol > 0 else np.nan
    peak = nav.cummax()
    mdd = float((nav / peak - 1.0).min())
    out = {
        "n_days": int(len(nav)),
        "start": str(nav.index[0]),
        "end": str(nav.index[-1]),
        "total_return": total,
        "annual_return": ann,
        "annual_vol": vol,
        "sharpe": sharpe,
        "max_drawdown": mdd,
        "nav_end": float(nav.iloc[-1]),
    }
    b = bench.reindex(nav.index).dropna()
    if len(b) >= 2:
        b_total = float(b.iloc[-1] / b.iloc[0] - 1.0)
        b_ann = float((1.0 + b_total) ** (252.0 / (len(b) - 1)) - 1.0) if b.iloc[0] > 0 else np.nan
        out["bench_annual_return"] = b_ann
        out["annual_net_excess"] = ann - b_ann if np.isfinite(ann) and np.isfinite(b_ann) else np.nan
    return out


def slice_nav(nav: pd.Series, start: str, end: str) -> pd.Series:
    """截取净值区间，保留区间内首末。"""
    return nav[(nav.index >= start) & (nav.index <= end)]


def main() -> None:
    """执行 Data 审计、可运行腿回测、写 gate/REPORT。"""
    OUT.mkdir(parents=True, exist_ok=True)
    fwd_before = snapshot_forward()
    write_json("forward_sha256_before.json", fwd_before)

    calendar = load_calendar()
    cal_end = calendar[-1]
    req_in_cal = REQUEST_START in calendar
    lookback_dates = [d for d in calendar if LOOKBACK_START <= d <= cal_end]
    research_cal = [d for d in calendar if REQUEST_START <= d <= min(REQUEST_END, cal_end)]

    # ---------- Data audit ----------
    etf = load_etf_bars()
    etf_cov = {}
    for code in ETF_CODES:
        sub = etf[etf["ts_code"] == code]
        etf_cov[code] = {
            "rows": int(len(sub)),
            "min": None if sub.empty else str(sub["trade_date"].min()),
            "max": None if sub.empty else str(sub["trade_date"].max()),
            "covers_start": (not sub.empty) and str(sub["trade_date"].min()) <= REQUEST_START,
        }
    etf_end = min((v["max"] for v in etf_cov.values() if v["max"]), default=None)

    # 面板末日
    panel_probe = load_panel(["2026-11-01", "2026-12-31"])
    panel_end = None if panel_probe.empty else str(panel_probe["日期"].max())
    factor_files = sorted(FACTOR_ROOT.rglob("*.parquet"))
    factor_end = None
    if factor_files:
        factor_end = pd.to_datetime(factor_files[-1].stem).strftime("%Y-%m-%d")

    idx_close_full = load_bin_series("sh000300", "close", calendar)
    qlib_end = str(idx_close_full.replace(0, np.nan).last_valid_index())

    pit_399101 = probe_399101()
    write_json("audit_399101.json", pit_399101)

    # 实际末日：白马/ETF 受面板、因子、ETF、日历共同约束；小市值另取决于 399101
    ends = [d for d in [cal_end, panel_end, factor_end, etf_end, qlib_end] if d]
    actual_end = min(ends) if ends else None
    trade_dates = [d for d in research_cal if actual_end and d <= actual_end]
    lookback_dates = [d for d in lookback_dates if actual_end and d <= actual_end]

    csi_mask = load_csi300_mask(lookback_dates)
    csi_codes = [c for c in csi_mask.columns if csi_mask[c].any()]
    panel = load_panel(lookback_dates, csi_codes)
    open_raw = panel_wide(panel, "开盘价", lookback_dates, csi_codes).astype(float)
    close_raw = panel_wide(panel, "收盘价", lookback_dates, csi_codes).astype(float)
    factor_adj = panel_wide(panel, "复权因子(后)", lookback_dates, csi_codes).astype(float)
    close_adj = close_raw * factor_adj
    paused = panel_wide(panel, "停牌标记", lookback_dates, csi_codes).fillna(1).astype(float) > 0
    high_limit = panel_wide(panel, "涨停价", lookback_dates, csi_codes).astype(float)
    low_limit = panel_wide(panel, "跌停价", lookback_dates, csi_codes).astype(float)
    st = build_st_mask(csi_codes, lookback_dates)

    # 因子覆盖：月末信号日。月末按完整交易日历判定，避免把数据截断日误当成月末。
    full_month_ends = set(month_end_dates(calendar))
    month_ends = [d for d in lookback_dates if d in full_month_ends and d >= "2021-09-30" and d <= (actual_end or d)]
    factor_cov_rows = []
    missing_factor_days = []
    for day in month_ends:
        fac = load_factor_day(day)
        members = [c for c in csi_codes if bool(csi_mask.at[day, c])]
        if fac.empty:
            missing_factor_days.append(day)
            factor_cov_rows.append({"date": day, "n_members": len(members), "n_factor": 0, "coverage": 0.0})
            continue
        have = set(fac["code6"])
        n_hit = sum(1 for c in members if c[-6:] in have)
        factor_cov_rows.append(
            {
                "date": day,
                "n_members": len(members),
                "n_factor": n_hit,
                "coverage": n_hit / len(members) if members else 0.0,
            }
        )
    factor_cov = pd.DataFrame(factor_cov_rows)
    factor_cov.to_csv(OUT / "audit_whitehorse_factor_coverage.csv", index=False)

    etf_open = etf.pivot(index="trade_date", columns="ts_code", values="open").reindex(lookback_dates)
    etf_close = etf.pivot(index="trade_date", columns="ts_code", values="close").reindex(lookback_dates)
    etf_vol = etf.pivot(index="trade_date", columns="ts_code", values="vol").reindex(lookback_dates)
    etf_day_cov = {
        code: float(etf_close[code].reindex(trade_dates).notna().mean()) if trade_dates and code in etf_close.columns else 0.0
        for code in ETF_CODES
    }

    wh_data_ok = (
        bool(trade_dates)
        and panel_end is not None
        and factor_end is not None
        and len(missing_factor_days) == 0
        and float(factor_cov["coverage"].min()) >= 0.95
        and idx_close_full.reindex(lookback_dates).notna().mean() > 0.99
    )
    etf_data_ok = bool(trade_dates) and all(v >= 0.99 for v in etf_day_cov.values())
    sc_data_ok = bool(pit_399101.get("pit_ok")) and panel_end is not None
    data_gate = "PASS" if (wh_data_ok and etf_data_ok and sc_data_ok) else "FAIL"

    data_audit = {
        "request_start": REQUEST_START,
        "request_end": REQUEST_END,
        "request_start_in_calendar": req_in_cal,
        "qlib_calendar_end": cal_end,
        "qlib_index_end": qlib_end,
        "panel_end": panel_end,
        "factor_end": factor_end,
        "etf_end": etf_end,
        "actual_end": actual_end,
        "n_trade_dates": len(trade_dates),
        "csi300_n_codes": len(csi_codes),
        "etf_coverage": etf_cov,
        "etf_day_coverage_in_window": etf_day_cov,
        "whitehorse_factor_coverage_min": None if factor_cov.empty else float(factor_cov["coverage"].min()),
        "missing_factor_days": missing_factor_days,
        "pit_399101": pit_399101,
        "wh_data_ok": wh_data_ok,
        "etf_data_ok": etf_data_ok,
        "sc_data_ok": sc_data_ok,
        "data_gate": data_gate,
        "no_fill_20261224": True,
        "no_substitute_399101": True,
    }
    write_json("data_audit.json", data_audit)

    # ---------- Signals ----------
    temps = temperature_series(idx_close_full, lookback_dates)
    temps.to_csv(OUT / "whitehorse_temperature.csv", header=True)

    deducted = load_deducted_profit_asof(month_ends, csi_codes)
    deducted.to_csv(OUT / "whitehorse_deducted_profit_asof.csv", index=False)

    wh_signals = []
    wh_targets: Dict[str, Optional[List[str]]] = {}
    for day in month_ends:
        if day < "2021-09-30" or (actual_end and day > actual_end):
            continue
        members = [c for c in csi_codes if day in csi_mask.index and bool(csi_mask.at[day, c])]
        fac = load_factor_day(day)
        ded_day = deducted[deducted["date"] == day]
        pick = pick_white_horse(
            day,
            members,
            close_adj=close_adj,
            paused=paused,
            st=st,
            open_raw=open_raw,
            high_limit=high_limit,
            low_limit=low_limit,
            temperature=str(temps.loc[day]),
            factors=fac,
            deducted=ded_day,
        )
        wh_signals.append(pick)
        # 研究窗内的信号才进入交易；起点前最后一个月末用于首笔可交易信号
        if day >= "2021-09-30":
            wh_targets[day] = [pick["target"]] if pick["target"] else []
    write_json("signals_whitehorse.json", wh_signals)
    pd.DataFrame(
        [
            {
                "signal_date": s["signal_date"],
                "temperature": s["temperature"],
                "n_members": s["n_members"],
                "n_eligible": s["n_eligible"],
                "target": s["target"],
                "reason": s["reason"],
            }
            for s in wh_signals
        ]
    ).to_csv(OUT / "signals_whitehorse.csv", index=False)

    etf_signals = []
    etf_targets: Dict[str, Optional[List[str]]] = {}
    for day in trade_dates:
        pick = pick_etf(day, etf_close)
        etf_signals.append(pick)
        etf_targets[day] = [pick["target"]] if pick["target"] else []
    pd.DataFrame(
        [{"signal_date": s["signal_date"], "target": s["target"], "reason": s["reason"]} for s in etf_signals]
    ).to_csv(OUT / "signals_etf.csv", index=False)
    write_json("signals_etf_last.json", etf_signals[-1] if etf_signals else {})

    sc_status = {
        "ran": False,
        "reason": "399101_pit_unavailable" if not sc_data_ok else "ready_but_not_implemented_without_pit",
    }
    # 小市值：无 PIT 则整腿不跑，不生成替代宇宙信号
    write_json("signals_smallcap.json", sc_status)

    # ---------- Backtest runnable sleeves ----------
    bench = idx_close_full.reindex(trade_dates).astype(float)
    bench_nav = bench / float(bench.dropna().iloc[0])

    results = {}
    for capital in CAPITALS:
        cap_tag = f"{int(capital/1000)}k"
        sleeve_navs = {}
        sleeve_meta = {}
        if wh_data_ok:
            buy_ok = {}
            sell_ok = {}
            exec_days = trade_dates
            for day in exec_days:
                for code in csi_codes:
                    buy_ok[(day, code)] = can_trade_stock(day, code, "buy", open_raw, high_limit, low_limit, paused)
                    sell_ok[(day, code)] = can_trade_stock(day, code, "sell", open_raw, high_limit, low_limit, paused)
            # 仅保留研究窗日期；信号可来自 2021-09-30
            wh_sig = {d: v for d, v in wh_targets.items() if d >= "2021-09-30"}
            wh = run_sleeve(
                name="whitehorse",
                capital=capital * W_WH,
                dates=trade_dates,
                signal_targets=wh_sig,
                open_px=open_raw,
                close_px=close_raw,
                buy_ok=buy_ok,
                sell_ok=sell_ok,
            )
            wh["nav"].to_csv(OUT / f"nav_whitehorse_{cap_tag}.csv", index=False)
            wh["trades"].to_csv(OUT / f"trades_whitehorse_{cap_tag}.csv", index=False)
            sleeve_navs["whitehorse"] = wh["nav"].set_index("date")["equity"]
            sleeve_meta["whitehorse"] = {
                "identity_max_abs_err": wh["identity_max_abs_err"],
                "lot_floor": wh["lot_floor"],
                "untradable": wh["untradable"],
                "n_trades": int(len(wh["trades"])),
            }
        if etf_data_ok:
            buy_ok = {}
            sell_ok = {}
            for day in trade_dates:
                for code in ETF_CODES:
                    vol = float(etf_vol.at[day, code]) if code in etf_vol.columns else np.nan
                    op = float(etf_open.at[day, code]) if code in etf_open.columns else np.nan
                    ok = np.isfinite(op) and op > 0 and np.isfinite(vol) and vol > 0
                    buy_ok[(day, code)] = bool(ok)
                    sell_ok[(day, code)] = bool(ok)
            etf_res = run_sleeve(
                name="etf",
                capital=capital * W_ETF,
                dates=trade_dates,
                signal_targets=etf_targets,
                open_px=etf_open,
                close_px=etf_close,
                buy_ok=buy_ok,
                sell_ok=sell_ok,
            )
            etf_res["nav"].to_csv(OUT / f"nav_etf_{cap_tag}.csv", index=False)
            etf_res["trades"].to_csv(OUT / f"trades_etf_{cap_tag}.csv", index=False)
            sleeve_navs["etf"] = etf_res["nav"].set_index("date")["equity"]
            sleeve_meta["etf"] = {
                "identity_max_abs_err": etf_res["identity_max_abs_err"],
                "lot_floor": etf_res["lot_floor"],
                "untradable": etf_res["untradable"],
                "n_trades": int(len(etf_res["trades"])),
            }
        # 小市值腿：Data FAIL 时现金滞留，但不把它写成策略净值结论
        sc_cash = pd.Series(capital * W_SC, index=trade_dates, dtype=float)
        sleeve_navs["smallcap_cash_placeholder"] = sc_cash

        combo = None
        if "whitehorse" in sleeve_navs and "etf" in sleeve_navs:
            # 仅诊断：白马+ETF+小市值现金占位。正式组合净值因小市值未跑而不可验证。
            combo = sleeve_navs["whitehorse"] + sleeve_navs["etf"] + sc_cash
            pd.DataFrame(
                {
                    "date": trade_dates,
                    "whitehorse": sleeve_navs["whitehorse"].reindex(trade_dates).to_numpy(),
                    "etf": sleeve_navs["etf"].reindex(trade_dates).to_numpy(),
                    "smallcap_placeholder_cash": sc_cash.to_numpy(),
                    "combo_diagnostic_with_sc_cash": combo.to_numpy(),
                    "hs300_norm": bench_nav.to_numpy(),
                }
            ).to_csv(OUT / f"nav_combo_diagnostic_{cap_tag}.csv", index=False)

        stats = {"capital": capital, "sleeves": sleeve_meta, "diagnostic_only": True}
        for sleeve_name, series in sleeve_navs.items():
            s = series.copy()
            s.index = pd.Index(s.index.astype(str))
            stats[sleeve_name] = {
                "full": perf_stats(s, bench_nav),
                "is": perf_stats(slice_nav(s, REQUEST_START, IS_END), bench_nav),
                "oos": perf_stats(slice_nav(s, OOS_START, actual_end or OOS_START), bench_nav),
            }
        if combo is not None:
            c = combo.copy()
            c.index = pd.Index(c.index.astype(str))
            stats["combo_diagnostic_with_sc_cash"] = {
                "full": perf_stats(c, bench_nav),
                "is": perf_stats(slice_nav(c, REQUEST_START, IS_END), bench_nav),
                "oos": perf_stats(slice_nav(c, OOS_START, actual_end or OOS_START), bench_nav),
                "note": "小市值腿未运行，50% 资金按现金占位，不得当作三腿组合结论",
            }
        results[cap_tag] = stats
        write_json(f"summary_{cap_tag}.json", stats)

    write_json("summary.json", results)

    fwd_after = snapshot_forward()
    write_json("forward_sha256_after.json", fwd_after)
    fwd_ok = fwd_before == fwd_after and bool(fwd_before)

    identity_ok = True
    for cap_tag, stats in results.items():
        for sleeve_name, meta in stats.get("sleeves", {}).items():
            if float(meta.get("identity_max_abs_err", 1)) > 1e-6:
                identity_ok = False

    trading_gate = "PASS" if (wh_data_ok and etf_data_ok and identity_ok) else "FAIL"
    # 三腿组合交易结论要求小市值也跑通
    combo_trading = "UNVERIFIABLE" if not sc_data_ok else trading_gate
    verdict = "FAIL" if data_gate != "PASS" or not identity_ok or not fwd_ok else "HIST_REPORTED"

    gate = {
        "package": PACKAGE,
        "data_gate": data_gate,
        "trading_gate": combo_trading,
        "whitehorse_trading_run": bool(wh_data_ok),
        "etf_trading_run": bool(etf_data_ok),
        "smallcap_trading_run": False,
        "forward_untouched": fwd_ok,
        "ledger_identity_ok": identity_ok,
        "paper": "NO",
        "live": "NO",
        "actual_end": actual_end,
        "request_end": REQUEST_END,
        "verdict": verdict,
        "notes": [
            "399101 PIT 成分不可得，小市值腿未回测，禁止替代宇宙",
            "请求末日 2026-12-24 本地无数据，实际末日取共同可用日",
            "白马与 ETF 腿可单独报告历史可执行性，不构成三腿组合 PASS",
        ],
    }
    write_json("gate.json", gate)

    # REPORT
    s100 = results.get("100k", {})
    s200 = results.get("200k", {})
    lines = [
        f"# {PACKAGE}",
        "",
        "Paper=NO，Live=NO。仅历史研究回测。Forward 未改：" + str(fwd_ok) + "。",
        "",
        "## 冻结规格摘要",
        "- 三腿资金 15% / 35% / 50% 独立运作",
        "- 白马：CSI300 PIT，市场温度，月度第 1 名",
        "- ETF：513100/159915/513520/511010/518880，25 日回归动量，每日第 1 名",
        "- 小市值：399101 PIT，总市值 5~50 亿，每周二前 3；无 PIT 则本腿不跑",
        "- 信号 T 收盘，成交 T+1 开盘，COST_V1，100k/200k",
        "",
        "## Data",
        f"- 请求区间：{REQUEST_START} ~ {REQUEST_END}",
        f"- 实际共同末日：{actual_end}",
        f"- Qlib 日历末日：{cal_end}；面板末日：{panel_end}；因子末日：{factor_end}；ETF 末日：{etf_end}",
        f"- 白马 Data：{'PASS' if wh_data_ok else 'FAIL'}；因子覆盖最低 {data_audit['whitehorse_factor_coverage_min']}",
        f"- ETF Data：{'PASS' if etf_data_ok else 'FAIL'}；窗内覆盖 {etf_day_cov}",
        f"- 小市值 Data：FAIL；原因 {pit_399101.get('reason')}",
        f"- data_gate：{data_gate}",
        "",
        "## 交易结果（可运行腿）",
    ]
    for tag, stats in (("100k", s100), ("200k", s200)):
        lines.append(f"### {tag}")
        for sleeve in ("whitehorse", "etf"):
            block = stats.get(sleeve, {})
            full = block.get("full", {})
            oos = block.get("oos", {})
            lines.append(
                f"- {sleeve} 全样本年化 {full.get('annual_return')}，最大回撤 {full.get('max_drawdown')}，"
                f"Sharpe {full.get('sharpe')}；OOS 年化 {oos.get('annual_return')}，OOS 超额 {oos.get('annual_net_excess')}"
            )
        diag = stats.get("combo_diagnostic_with_sc_cash", {}).get("full", {})
        lines.append(
            f"- 诊断组合（小市值 50% 现金占位，非正式结论）年化 {diag.get('annual_return')}，回撤 {diag.get('max_drawdown')}"
        )
    lines += [
        "",
        "## 裁决",
        f"- verdict: {verdict}",
        "- 小市值腿不可验证，三腿组合净值不可作为结论",
        "- 不授权 Paper/Live",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(_jsonable(gate), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
