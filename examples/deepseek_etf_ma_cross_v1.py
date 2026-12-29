#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ETF-MA20-60-001：按 DeepSeek 冻结规格执行 MA 金叉/死叉回测。

只做历史研究回测。Paper=NO，Live=NO。不改参数、不选参。
"""

from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# 路径与冻结常量
# ---------------------------------------------------------------------------
QLIB_CAL = Path("/Users/900game/.qlib/qlib_data/cn_data/calendars/day.txt")
QLIB_HS300_CLOSE = Path("/Users/900game/.qlib/qlib_data/cn_data/features/sh000300/close.day.bin")
ETF_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据")
OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_ETF_MA_Cross_v1")

INIT_CASH = 10_000_000.0
MAX_HOLD = 5
LOT = 100
COMM_RATE = 0.0003
COMM_MIN = 5.0
SLIP = 0.001
AMT_TH = 50_000.0  # 千元，对应 5000 万元
LISTED_MIN = 250
AMT_WINDOW = 60
AMT_MIN_VALID = 40

WARMUP_START = "2014-01-02"
BT_START = "2015-01-05"  # 当日收盘净值=1，不交易
FIRST_TRADE = "2015-01-06"
IS_END = "2019-12-31"
OOS_START = "2020-01-02"
BT_END = "2025-12-31"

EXCLUDE_WORDS = [
    "债", "货币", "黄金", "白银", "商品", "原油", "豆粕", "有色", "能源化工",
    "纳指", "标普", "恒生", "日经", "德国", "法国", "美国", "港股", "分级",
]
LIMIT20_WORDS = ["科创", "创业板", "双创", "科创50", "创业板指"]
GRADED_RE = re.compile(r"^150\d{3}\.(SZ|SH)$")
CODE_BANG_RE = re.compile(r"^(?P<head>[^.!]+)(?:!\d+)?(?P<ex>\.(?:SH|SZ|BJ))$", re.I)


def ymd_to_iso(x) -> str:
    """把 YYYYMMDD / Timestamp 统一成 YYYY-MM-DD。"""
    if pd.isna(x):
        return ""
    if isinstance(x, (int, np.integer)):
        s = f"{int(x):08d}"
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    ts = pd.to_datetime(x, errors="coerce")
    if pd.isna(ts):
        s = str(x).replace("-", "")[:8]
        if len(s) == 8 and s.isdigit():
            return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
        return ""
    return ts.strftime("%Y-%m-%d")


def ymd_series_to_iso(s: pd.Series) -> pd.Series:
    """向量化日期转换，避免对百万行逐条调用 to_datetime。"""
    if np.issubdtype(s.dtype, np.number):
        ss = s.fillna(0).astype(np.int64).astype(str).str.zfill(8)
        return ss.str.slice(0, 4) + "-" + ss.str.slice(4, 6) + "-" + ss.str.slice(6, 8)
    ss = s.astype(str).str.replace("-", "", regex=False).str.slice(0, 8)
    return ss.str.slice(0, 4) + "-" + ss.str.slice(4, 6) + "-" + ss.str.slice(6, 8)


def standardize_code(code: str) -> str | None:
    """去掉 ! 及其后数字后缀，保留交易所后缀。无法识别则返回 None。"""
    if code is None or (isinstance(code, float) and math.isnan(code)):
        return None
    s = str(code).strip().upper()
    m = CODE_BANG_RE.match(s)
    if m:
        return f"{m.group('head')}{m.group('ex').upper()}"
    if re.match(r"^\d{6}\.(SH|SZ|BJ)$", s):
        return s
    return None


def norm_text(x) -> str:
    """名称清洗：去空格、全半角统一、英文小写。"""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return ""
    s = str(x).strip()
    if not s or s.lower() == "nan":
        return ""
    out = []
    for ch in s:
        o = ord(ch)
        if o == 0x3000:
            out.append(" ")
        elif 0xFF01 <= o <= 0xFF5E:
            out.append(chr(o - 0xFEE0))
        else:
            out.append(ch)
    s = "".join(out).replace(" ", "").replace("\u3000", "")
    return s.lower()


def hit_any(texts, words) -> bool:
    blob = "".join(texts)
    return any(w.lower() in blob for w in words)


def load_calendar() -> list[str]:
    return [ln.strip() for ln in QLIB_CAL.read_text().splitlines() if ln.strip()]


def load_hs300_close(calendar: list[str]) -> pd.Series:
    """读取 Qlib SH000300 收盘价，按交易日历对齐。收益用比值，不依赖绝对点位缩放。"""
    arr = np.fromfile(QLIB_HS300_CLOSE, dtype="<f4")
    start = int(arr[0])
    vals = arr[1:]
    idx = []
    data = []
    for i, v in enumerate(vals):
        di = start + i
        if 0 <= di < len(calendar) and np.isfinite(v) and v > 0:
            idx.append(calendar[di])
            data.append(float(v))
    return pd.Series(data, index=idx, name="hs300_close")


def load_master() -> tuple[pd.DataFrame, list[dict]]:
    """合并上市清单、退市清单、名称一览，得到标准化主数据。"""
    missing = []
    listed = pd.read_csv(ETF_ROOT / "基础信息/ETF清单_仅上市中_快上车整理.csv")
    delisted = pd.read_csv(ETF_ROOT / "基础信息/ETF清单_已退市_快上车整理.csv")
    names = pd.read_csv(ETF_ROOT / "基础信息/ETF清单_名称一览_快上车整理.csv")
    full = pd.read_parquet(ETF_ROOT / "基础信息/ETF清单_快上车整理.parquet")

    def prep(df, src):
        df = df.copy()
        df["src"] = src
        df["ts_code_raw"] = df["ts_code"]
        df["ts_code"] = df["ts_code"].map(standardize_code)
        bad = df["ts_code"].isna()
        for raw in df.loc[bad, "ts_code_raw"].astype(str).unique():
            missing.append({"field": "ts_code", "code": raw, "range": src, "impact": "无法标准化，排除"})
        return df.loc[~bad].copy()

    listed = prep(listed, "listed")
    delisted = prep(delisted, "delisted")
    names = prep(names, "names")
    full = prep(full, "full")

    # 名称一览同一代码多条：取 list_date 最大
    names["list_date_num"] = pd.to_numeric(names.get("list_date"), errors="coerce")
    names = names.sort_values(["ts_code", "list_date_num"], ascending=[True, False])
    names_dup = names["ts_code"].duplicated(keep=False)
    conflict_codes = set(names.loc[names_dup, "ts_code"])
    names_u = names.drop_duplicates("ts_code", keep="first")

    rows = {}

    def upsert(code, **kwargs):
        rec = rows.setdefault(code, {
            "ts_code": code,
            "etf_type": None,
            "cname": None,
            "csname": None,
            "extname": None,
            "index_name": None,
            "index_code": None,
            "list_date": None,
            "list_status": None,
            "master_conflict": 0,
        })
        for k, v in kwargs.items():
            if k not in rec:
                rec[k] = v
                continue
            if rec[k] in (None, "", np.nan) and v not in (None, "", np.nan) and not (isinstance(v, float) and math.isnan(v)):
                rec[k] = v

    # 1) 当前上市清单优先
    for r in listed.itertuples(index=False):
        upsert(
            r.ts_code,
            etf_type=getattr(r, "etf_type", None),
            cname=getattr(r, "cname", None),
            csname=getattr(r, "csname", None),
            extname=getattr(r, "extname", None),
            index_name=getattr(r, "index_name", None),
            index_code=getattr(r, "index_code", None),
            list_date=ymd_to_iso(getattr(r, "list_date", None)),
            list_status="L",
        )
    # 全量清单补 etf_type / 名称
    for r in full.itertuples(index=False):
        upsert(
            r.ts_code,
            etf_type=getattr(r, "etf_type", None),
            cname=getattr(r, "cname", None),
            csname=getattr(r, "csname", None),
            extname=getattr(r, "extname", None),
            index_name=getattr(r, "index_name", None),
            index_code=getattr(r, "index_code", None),
            list_date=ymd_to_iso(getattr(r, "list_date", None)),
            list_status=getattr(r, "list_status", None),
        )
    # 退市清单
    for r in delisted.itertuples(index=False):
        upsert(
            r.ts_code,
            etf_type=getattr(r, "etf_type", None),
            cname=getattr(r, "cname", None),
            csname=getattr(r, "csname", None),
            list_date=ymd_to_iso(getattr(r, "list_date", None)),
            list_status="D",
        )
    # 名称一览补 extname / index_name
    for r in names_u.itertuples(index=False):
        upsert(
            r.ts_code,
            cname=getattr(r, "cname", None),
            csname=getattr(r, "csname", None),
            extname=getattr(r, "extname", None),
            index_name=getattr(r, "index_name", None),
            index_code=getattr(r, "index_code", None),
            etf_type=getattr(r, "etf_type", None),
            list_date=ymd_to_iso(getattr(r, "list_date", None)),
            list_status=getattr(r, "list_status", None),
            master_conflict=1 if r.ts_code in conflict_codes else 0,
        )

    master = pd.DataFrame(rows.values())
    return master, missing


def load_bars(calendar_set: set[str], missing: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """加载未复权与后复权日线，标准化代码，剔除日历外日期。"""
    usecols_u = ["ts_code", "trade_date", "pre_close", "open", "high", "low", "close", "vol", "amount"]
    usecols_a = ["ts_code", "trade_date", "close", "adj_factor"]
    u_parts, a_parts = [], []
    for fn in ["ETF日线_2010-2025_快上车整理.parquet", "ETF日线_2026_快上车整理.parquet"]:
        # 退市识别截止 2025-12-31，但为完整性仍读入后按回测末日裁剪
        up = ETF_ROOT / "日线数据" / fn
        ap = ETF_ROOT / "ETF后复权/日线" / fn
        u = pd.read_parquet(up, columns=usecols_u)
        a = pd.read_parquet(ap, columns=usecols_a)
        u_parts.append(u)
        a_parts.append(a)
    unadj = pd.concat(u_parts, ignore_index=True)
    adj = pd.concat(a_parts, ignore_index=True)

    for df, label in ((unadj, "unadj"), (adj, "adj")):
        raw_codes = df["ts_code"].astype(str)
        df["ts_code_raw"] = raw_codes
        uniq = pd.Index(raw_codes.unique())
        cmap = {c: standardize_code(c) for c in uniq}
        df["ts_code"] = raw_codes.map(cmap)
        bad = df["ts_code"].isna()
        if bad.any():
            for raw in df.loc[bad, "ts_code_raw"].unique()[:50]:
                missing.append({"field": "ts_code", "code": raw, "range": label, "impact": "日线代码无法标准化，剔除"})
        df.drop(df.index[bad], inplace=True)
        df["date"] = ymd_series_to_iso(df["trade_date"])
        off = ~df["date"].isin(calendar_set)
        if off.any():
            missing.append({
                "field": "trade_date",
                "code": "*",
                "range": f"{label}:{int(off.sum())} rows",
                "impact": "ETF 日线日期不在 Qlib A 股日历，剔除",
            })
            df.drop(df.index[off], inplace=True)
        df.drop(columns=["trade_date", "ts_code_raw"], inplace=True)

    # 保留 2026 日线仅用于判定 2025-12-31 之后是否恢复交易，避免把临时缺日误判退市
    unadj = unadj.copy()
    adj = adj.copy()
    # 同一标准化代码同一天若冲突，保留最后一条
    unadj = unadj.drop_duplicates(["ts_code", "date"], keep="last")
    adj = adj.drop_duplicates(["ts_code", "date"], keep="last")
    adj = adj.rename(columns={"close": "close_adj"})
    return unadj, adj


def classify_static(master: pd.DataFrame, bar_codes: set[str]) -> pd.DataFrame:
    """静态宇宙属性：类型、名称排除、分级、20% 涨跌幅识别。"""
    recs = []
    master_codes = set(master["ts_code"])
    all_codes = sorted(master_codes | bar_codes)
    m = master.set_index("ts_code")
    for code in all_codes:
        rec = {
            "ts_code": code,
            "name": "",
            "etf_type": None,
            "list_status": None,
            "list_date": None,
            "static_exclude": "",
            "limit20": 0,
            "limit_rule": "9.5",
            "limit_rule_conflict": 0,
            "master_conflict": 0,
        }
        if code not in master_codes:
            rec["static_exclude"] = "not_in_etf_master"
            recs.append(rec)
            continue
        r = m.loc[code]
        rec["etf_type"] = r["etf_type"]
        rec["list_status"] = r["list_status"]
        rec["list_date"] = r["list_date"]
        rec["master_conflict"] = int(r.get("master_conflict") or 0)
        names = [norm_text(r.get("cname")), norm_text(r.get("csname")), norm_text(r.get("extname"))]
        rec["name"] = r.get("csname") or r.get("extname") or r.get("cname") or code
        if GRADED_RE.match(code) or hit_any(names, ["分级"]):
            rec["static_exclude"] = "graded_fund"
            recs.append(rec)
            continue
        et = r.get("etf_type")
        if et != "纯境内":
            rec["static_exclude"] = "missing_etf_type" if (et is None or str(et).strip() == "" or str(et) == "nan") else "not_domestic"
            recs.append(rec)
            continue
        if not any(names):
            rec["static_exclude"] = "missing_name"
            recs.append(rec)
            continue
        if hit_any(names, EXCLUDE_WORDS):
            rec["static_exclude"] = "name_exclude"
            recs.append(rec)
            continue
        idx_name = norm_text(r.get("index_name"))
        hit20 = hit_any(names + [idx_name], LIMIT20_WORDS)
        if hit20:
            rec["limit20"] = 1
            rec["limit_rule"] = "19.5"
        else:
            rec["limit20"] = 0
            rec["limit_rule"] = "conservative_9.5" if not idx_name else "9.5"
        recs.append(rec)
    return pd.DataFrame(recs)


def build_panels(unadj: pd.DataFrame, adj: pd.DataFrame, calendar: list[str], static: pd.DataFrame):
    """构建按代码的日频字典，供回测循环使用。"""
    cal_idx = {d: i for i, d in enumerate(calendar)}
    merged = unadj.merge(adj, on=["ts_code", "date"], how="left")
    # 独立复权因子表兜底
    fac = pd.read_parquet(ETF_ROOT / "复权因子数据/ETF复权因子_快上车整理.parquet")
    fac_codes = fac["ts_code"].astype(str)
    fac_map = {c: standardize_code(c) for c in fac_codes.unique()}
    fac["ts_code"] = fac_codes.map(fac_map)
    fac["date"] = ymd_series_to_iso(fac["trade_date"])
    fac = fac.dropna(subset=["ts_code", "date"]).drop_duplicates(["ts_code", "date"], keep="last")
    merged = merged.merge(fac[["ts_code", "date", "adj_factor"]].rename(columns={"adj_factor": "adj_factor_tbl"}),
                          on=["ts_code", "date"], how="left")
    merged["adj_factor"] = merged["adj_factor"].where(merged["adj_factor"].notna(), merged["adj_factor_tbl"])
    # 后复权收盘优先用后复权日线 close；缺失则未复权*因子
    need_fill = merged["close_adj"].isna() & merged["close"].notna() & merged["adj_factor"].notna()
    merged.loc[need_fill, "close_adj"] = merged.loc[need_fill, "close"] * merged.loc[need_fill, "adj_factor"]

    static_map = static.set_index("ts_code").to_dict(orient="index")
    panels = {}
    last_valid = {}
    first_valid = {}
    for code, g in merged.groupby("ts_code", sort=False):
        g = g.sort_values("date")
        dates = g["date"].tolist()
        rec = {
            "date": dates,
            "open": g["open"].to_numpy(float),
            "high": g["high"].to_numpy(float),
            "low": g["low"].to_numpy(float),
            "close": g["close"].to_numpy(float),
            "pre_close": g["pre_close"].to_numpy(float),
            "vol": g["vol"].to_numpy(float),
            "amount": g["amount"].to_numpy(float),
            "close_adj": g["close_adj"].to_numpy(float),
            "adj_factor": g["adj_factor"].to_numpy(float),
        }
        rec["imap"] = {d: i for i, d in enumerate(dates)}
        valid = (
            np.isfinite(rec["vol"]) & (rec["vol"] > 0)
            & np.isfinite(rec["open"]) & (rec["open"] > 0)
            & np.isfinite(rec["high"]) & (rec["high"] > 0)
            & np.isfinite(rec["close"]) & (rec["close"] > 0)
        )
        rec["valid"] = valid
        panels[code] = rec
        if valid.any():
            vd = [dates[i] for i, v in enumerate(valid) if v]
            first_valid[code] = vd[0]
            last_valid[code] = vd[-1]
    return panels, first_valid, last_valid, cal_idx, merged


def is_valid_bar(p, i) -> bool:
    return bool(p["valid"][i])


def is_halt_bar(p, i) -> bool:
    """停牌：vol=0 或 open<=0 或 high<=0。"""
    vol, op, hi = p["vol"][i], p["open"][i], p["high"][i]
    if not np.isfinite(vol) or vol == 0:
        return True
    if not np.isfinite(op) or op <= 0:
        return True
    if not np.isfinite(hi) or hi <= 0:
        return True
    return False


def compute_ma_signals(panels, codes, short_n, long_n):
    """在每个 ETF 自身有效交易日上计算 MA 与金叉/死叉。"""
    out = {}
    for code in codes:
        p = panels.get(code)
        if p is None:
            continue
        valid_idx = np.where(p["valid"] & np.isfinite(p["close_adj"]) & (p["close_adj"] > 0))[0]
        n = len(valid_idx)
        ma_s = np.full(n, np.nan)
        ma_l = np.full(n, np.nan)
        closes = p["close_adj"][valid_idx]
        if n >= short_n:
            csum = np.cumsum(closes)
            ma_s[short_n - 1:] = (csum[short_n - 1:] - np.concatenate([[0.0], csum[:-short_n]])) / short_n
        if n >= long_n:
            csum = np.cumsum(closes)
            ma_l[long_n - 1:] = (csum[long_n - 1:] - np.concatenate([[0.0], csum[:-long_n]])) / long_n
        # 映射回日历日期
        sig = {}
        for k, i in enumerate(valid_idx):
            d = p["date"][i]
            cross = "none"
            action = "none"
            if k >= 1 and np.isfinite(ma_s[k]) and np.isfinite(ma_l[k]) and np.isfinite(ma_s[k - 1]) and np.isfinite(ma_l[k - 1]):
                if ma_s[k] > ma_l[k] and ma_s[k - 1] <= ma_l[k - 1]:
                    cross = "golden"
                    action = "buy"
                elif ma_s[k] < ma_l[k] and ma_s[k - 1] >= ma_l[k - 1]:
                    cross = "death"
                    action = "sell"
            sig[d] = {
                "ma_short": float(ma_s[k]) if np.isfinite(ma_s[k]) else np.nan,
                "ma_long": float(ma_l[k]) if np.isfinite(ma_l[k]) else np.nan,
                "cross": cross,
                "action": action,
                "close_adj": float(p["close_adj"][i]),
            }
        out[code] = sig
    return out


def rolling_amt60(panels, calendar, cal_idx, codes):
    """AMT60：含 T 的过去 60 个市场交易日，缺失/停牌 amount=0，分母 60。"""
    # 为每个代码准备 calendar 对齐的 amount 与 valid 计数
    result = {code: {} for code in codes}
    valid_cnt = {code: {} for code in codes}
    ncal = len(calendar)
    date_to_j = {d: i for i, d in enumerate(calendar)}
    for code in codes:
        p = panels.get(code)
        amt_arr = np.zeros(ncal, dtype=float)
        vld_arr = np.zeros(ncal, dtype=np.int16)
        if p is not None:
            for i, d in enumerate(p["date"]):
                j = date_to_j.get(d)
                if j is None:
                    continue
                halted = is_halt_bar(p, i)
                amt_arr[j] = 0.0 if halted or (not np.isfinite(p["amount"][i])) else float(p["amount"][i])
                vld_arr[j] = 0 if halted or (not is_valid_bar(p, i)) else 1
        camt = np.cumsum(amt_arr)
        cvld = np.cumsum(vld_arr)
        # 仅回测需要的日期写入 dict，降低内存
        for t, d in enumerate(calendar):
            if d < BT_START or d > BT_END:
                continue
            if t < AMT_WINDOW - 1:
                continue
            s_amt = camt[t] - camt[t - AMT_WINDOW]
            s_vld = int(cvld[t] - cvld[t - AMT_WINDOW])
            result[code][d] = float(s_amt / AMT_WINDOW)
            valid_cnt[code][d] = s_vld
    return result, valid_cnt


def listed_market_days(first_date, t, cal_idx) -> int:
    if not first_date or first_date not in cal_idx or t not in cal_idx:
        return 0
    if cal_idx[t] < cal_idx[first_date]:
        return 0
    return cal_idx[t] - cal_idx[first_date] + 1


def limit_threshold(static_map, code) -> float:
    rec = static_map.get(code) or {}
    return 0.195 if rec.get("limit20") == 1 else 0.095


def max_affordable_shares(cash, exec_price) -> int:
    """在现金约束下计算可买整手数，含佣金。"""
    if cash < COMM_MIN or exec_price <= 0:
        return 0
    # 先按无最低佣金估算
    # cash >= shares*px + max(shares*px*rate, 5)
    # 若佣金按比例：shares*px*(1+rate) <= cash
    raw = math.floor(cash / (exec_price * (1.0 + COMM_RATE)) / LOT) * LOT
    while raw >= LOT:
        amt = raw * exec_price
        comm = max(amt * COMM_RATE, COMM_MIN)
        if amt + comm <= cash + 1e-9:
            return int(raw)
        raw -= LOT
    return 0


def period_metrics(nav: pd.Series, bench: pd.Series, start: str, end: str, trades: pd.DataFrame, daily: pd.DataFrame):
    """按冻结公式计算区间指标。nav/bench 为连续净值。"""
    nav = nav.sort_index()
    bench = bench.sort_index()
    # 日收益：从 start 的下一交易日到 end；调用方传入 nav_start 日期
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
    vol = float(np.std(r, ddof=1) * math.sqrt(252)) if n > 1 else np.nan
    sharpe = float((np.mean(r) / np.std(r, ddof=1)) * math.sqrt(252)) if n > 1 and np.std(r, ddof=1) > 0 else np.nan
    # 回撤：running max 从 nav_start 起
    path = [nav_start] + [float(nav.loc[d]) for d in dates]
    peak = path[0]
    mdd = 0.0
    for v in path:
        peak = max(peak, v)
        dd = 1.0 - v / peak if peak > 0 else 0.0
        mdd = max(mdd, dd)
    calmar = (ann / mdd) if mdd > 0 and np.isfinite(ann) else np.nan

    b0 = float(bench.loc[start])
    b1 = float(bench.loc[end])
    b_ann = (b1 / b0) ** (252.0 / n) - 1.0 if n > 0 and b0 > 0 else np.nan
    excess = ann - b_ann if np.isfinite(ann) and np.isfinite(b_ann) else np.nan

    # 交易切片：成交日落在 (start, end]
    if trades is None or trades.empty:
        tsub = pd.DataFrame()
    else:
        filled = trades[(trades["blocked_flag"] == 0) & (trades["amount"] > 0)].copy()
        tsub = filled[(filled["trade_date"] > start) & (filled["trade_date"] <= end)].copy()
    trade_count = int(len(tsub))
    # 往返：FIFO，按完整买卖配对，exit 日落在区间
    filled_all = trades[(trades["blocked_flag"] == 0) & (trades["amount"] > 0)].copy() if trades is not None and not trades.empty else trades
    rts = pair_round_trips(filled_all)
    if rts.empty:
        rts_p = rts
    else:
        rts_p = rts[(rts["exit_date"] > start) & (rts["exit_date"] <= end)]
    round_trip_count = int(len(rts_p))
    if round_trip_count:
        win_rate = float((rts_p["rt_return"] > 0).mean())
        wins = rts_p.loc[rts_p["rt_return"] > 0, "rt_return"]
        losses = rts_p.loc[rts_p["rt_return"] < 0, "rt_return"]
        pl = float(wins.mean() / abs(losses.mean())) if len(wins) and len(losses) else np.nan
        avg_hold = float(rts_p["holding_days"].mean())
    else:
        win_rate, pl, avg_hold = np.nan, np.nan, np.nan

    dsub = daily[(daily["date"] > start) & (daily["date"] <= end)]
    mean_nav_cash = float((dsub["nav"] * INIT_CASH).mean()) if len(dsub) else np.nan
    # daily.nav 已是归一化净值；成交金额用 trades.amount（含滑点执行金额）
    trade_amount = float(tsub["amount"].sum()) if trade_count else 0.0
    # 规格：trade_amount 为成交金额不含费用。这里 amount 存 shares*open，更贴近“不含费用/滑点”
    if trade_count and "amount_unadj_open" in tsub.columns:
        trade_amount = float(tsub["amount_unadj_open"].sum())
    total_turnover = trade_amount / (2.0 * mean_nav_cash) if mean_nav_cash and mean_nav_cash > 0 else np.nan
    turnover = total_turnover * (252.0 / n) if n and np.isfinite(total_turnover) else np.nan
    cost_total = float((tsub["commission"] + tsub["slippage_cost"] + tsub["stamp_tax"]).sum()) if trade_count else 0.0
    cost_ratio = cost_total / mean_nav_cash if mean_nav_cash and mean_nav_cash > 0 else np.nan

    return {
        "start": start,
        "end": end,
        "nav_start": nav_start,
        "nav_end": nav_end,
        "N": n,
        "ann_return": ann,
        "max_drawdown": mdd,
        "sharpe": sharpe,
        "calmar": calmar,
        "ann_vol": vol,
        "turnover": turnover,
        "total_turnover": total_turnover,
        "trade_count": trade_count,
        "round_trip_count": round_trip_count,
        "win_rate": win_rate,
        "profit_loss_ratio": pl,
        "avg_holding_days": avg_hold,
        "cost_total": cost_total,
        "cost_ratio": cost_ratio,
        "bench_ann_return": b_ann,
        "excess_return_vs_SH000300": excess,
    }


def pair_round_trips(trades: pd.DataFrame) -> pd.DataFrame:
    """同一代码 FIFO 配对往返。不加仓规格下通常一开一平。"""
    if trades is None or trades.empty:
        return pd.DataFrame()
    rows = []
    opens = defaultdict(list)
    t = trades.sort_values(["trade_date", "trade_id"])
    for r in t.itertuples(index=False):
        if r.side == "BUY":
            opens[r.code].append(r)
        elif r.side == "SELL":
            if not opens[r.code]:
                continue
            b = opens[r.code].pop(0)
            buy_cost = float(b.shares) * float(b.exec_price_with_slip) + float(b.commission)
            sell_net = float(r.shares) * float(r.exec_price_with_slip) - float(r.commission) - float(r.stamp_tax)
            rt_ret = (sell_net - buy_cost) / buy_cost if buy_cost else np.nan
            rows.append({
                "code": r.code,
                "entry_date": b.trade_date,
                "exit_date": r.trade_date,
                "shares": r.shares,
                "buy_cost": buy_cost,
                "sell_net": sell_net,
                "rt_return": rt_ret,
                "holding_days": r.holding_days if hasattr(r, "holding_days") else np.nan,
                "reason": r.reason,
            })
    return pd.DataFrame(rows)


def run_backtest(
    short_n,
    long_n,
    calendar,
    cal_idx,
    panels,
    first_valid,
    last_valid,
    static,
    amt60,
    valid_cnt,
    hs300,
    bt_dates,
    dump_detail: bool,
):
    """执行一次完整回测。dump_detail=True 时输出主规格明细。"""
    static_map = static.set_index("ts_code").to_dict(orient="index")
    tradable_codes = [c for c, rec in static_map.items() if not rec.get("static_exclude")]
    signals = compute_ma_signals(panels, tradable_codes, short_n, long_n)

    cash = INIT_CASH
    holdings = {}  # code -> dict
    pending_sell = {}  # code -> signal_date
    last_close = {}  # code -> last valid unadj close
    nav_rows = []
    trade_rows = []
    pos_rows = []
    sig_rows = []
    uni_rows = []
    missing_div_flags = []
    trade_id = 0
    sold_today_block_rebuy = set()

    # 预计算分红事件
    div_events = {}  # (code, date) -> (div_per_share, missing, ambiguous)
    adj_conflict = 0
    for code in tradable_codes:
        p = panels.get(code)
        if p is None:
            continue
        prev_i = None
        for i, d in enumerate(p["date"]):
            if not is_valid_bar(p, i):
                continue
            f = p["adj_factor"][i]
            c_adj = p["close_adj"][i]
            c = p["close"][i]
            if np.isfinite(c_adj) and np.isfinite(c) and c > 0 and np.isfinite(f) and f > 0:
                rel = abs(c_adj - c * f) / max(abs(c_adj), 1e-12)
                if rel > 1e-6:
                    adj_conflict += 1
            if prev_i is None:
                prev_i = i
                continue
            f0 = p["adj_factor"][prev_i]
            p_prev = p["close"][prev_i]
            prev_i_keep = prev_i
            prev_i = i
            if not (np.isfinite(f) and np.isfinite(f0) and f0 > 0 and np.isfinite(p_prev) and p_prev > 0):
                div_events[(code, d)] = (0.0, 1, 0)
                continue
            ratio = f / f0
            if abs(ratio - 1.0) <= 1e-12:
                continue
            if ratio > 1.0:
                div = p_prev * (1.0 - 1.0 / ratio)
                frac = div / p_prev
                if 0 < frac <= 0.10:
                    div_events[(code, d)] = (float(div), 0, 0)
                else:
                    div_events[(code, d)] = (0.0, 1, 1)
            else:
                div_events[(code, d)] = (0.0, 1, 1)

    def mark_price(code, date, prefer_open=False):
        p = panels.get(code)
        if p is None:
            return last_close.get(code, np.nan)
        i = p["imap"].get(date)
        if i is None:
            return last_close.get(code, np.nan)
        if prefer_open and np.isfinite(p["open"][i]) and p["open"][i] > 0:
            return float(p["open"][i])
        if np.isfinite(p["close"][i]) and p["close"][i] > 0:
            return float(p["close"][i])
        return last_close.get(code, np.nan)

    def equity_at_open(date):
        mv = 0.0
        for code, h in holdings.items():
            px = mark_price(code, date, prefer_open=True)
            if np.isfinite(px):
                mv += h["shares"] * px
        return cash + mv, mv

    def record_trade(**kwargs):
        nonlocal trade_id
        trade_id += 1
        kwargs["trade_id"] = trade_id
        trade_rows.append(kwargs)

    def sell_shares(code, date, signal_date, reason, px_open, forced=0, end_exit=0, use_close=False):
        nonlocal cash
        h = holdings.get(code)
        if not h:
            return False
        shares = h["shares"]
        if use_close:
            exec_price = px_open * (1.0 - SLIP)
            raw_px = px_open
        else:
            exec_price = px_open * (1.0 - SLIP)
            raw_px = px_open
        amount_exec = shares * exec_price
        commission = max(amount_exec * COMM_RATE, COMM_MIN)
        slip_cost = shares * abs(exec_price - raw_px)
        cash += amount_exec - commission
        hold_days = cal_idx[date] - cal_idx[h["entry_date"]]  # 含买不含卖：差即 count-1
        record_trade(
            signal_date=signal_date,
            trade_date=date,
            code=code,
            name=static_map.get(code, {}).get("name", code),
            side="SELL",
            reason=reason,
            signal_close_adj=h.get("signal_close_adj", np.nan),
            exec_open_unadj=raw_px,
            exec_price_with_slip=exec_price,
            shares=shares,
            amount=amount_exec,
            amount_unadj_open=shares * raw_px,
            commission=commission,
            slippage_cost=slip_cost,
            stamp_tax=0.0,
            cash_after=cash,
            blocked_flag=0,
            forced_exit=forced,
            end_exit=end_exit,
            holding_days=hold_days,
        )
        del holdings[code]
        pending_sell.pop(code, None)
        return True

    # 2015-01-05 收盘：空仓，净值=1
    # 先把 last_close 预热到 BT_START
    for code, p in panels.items():
        for i, d in enumerate(p["date"]):
            if d > BT_START:
                break
            if is_valid_bar(p, i):
                last_close[code] = float(p["close"][i])

    # 生成 BT_START 当日信号，供 01-06 交易
    def universe_and_signals(date, collect):
        eligible = []
        for code, rec in static_map.items():
            reason = rec.get("static_exclude") or ""
            p = panels.get(code)
            listed_days = listed_market_days(first_valid.get(code), date, cal_idx)
            a60 = amt60.get(code, {}).get(date, np.nan)
            vcnt = valid_cnt.get(code, {}).get(date, 0)
            t_valid = False
            amount_t = np.nan
            if p is not None and date in p["imap"]:
                i = p["imap"][date]
                t_valid = is_valid_bar(p, i)
                amount_t = float(p["amount"][i]) if np.isfinite(p["amount"][i]) else np.nan
                if t_valid:
                    last_close[code] = float(p["close"][i])
            if not reason:
                if listed_days < LISTED_MIN:
                    reason = "listed_lt_250"
                elif vcnt < AMT_MIN_VALID:
                    reason = "insufficient_valid_days"
                elif not (np.isfinite(a60) and a60 >= AMT_TH):
                    reason = "amt60_lt_threshold"
                elif not t_valid:
                    reason = "t_invalid"
            elig = reason == ""
            if elig:
                eligible.append(code)
            if collect:
                uni_rows.append({
                    "date": date,
                    "code": code,
                    "listed_days": listed_days,
                    "amt60": a60,
                    "eligible": int(elig),
                    "exclude_reason": reason,
                })
            sig = (signals.get(code) or {}).get(date)
            if collect and (elig or (sig and sig["action"] != "none") or code in holdings or code in pending_sell):
                sig_rows.append({
                    "date": date,
                    "code": code,
                    "ma20": None if short_n != 20 else (sig["ma_short"] if sig else np.nan),
                    "ma60": None if long_n != 60 else (sig["ma_long"] if sig else np.nan),
                    "ma_short": sig["ma_short"] if sig else np.nan,
                    "ma_long": sig["ma_long"] if sig else np.nan,
                    "cross_type": sig["cross"] if sig else "none",
                    "amt60": a60,
                    "eligible": int(elig),
                    "signal_action": (sig["action"] if (sig and elig) else "none"),
                })
        return eligible

    # 预热至 BT_START 前只更新 last_close；BT_START 当天生成信号
    prev_eligible_signals_buy = []
    prev_death = set()
    eligible_today = universe_and_signals(BT_START, dump_detail)
    # 仅合格标的的信号进入交易
    prev_eligible_signals_buy = []
    prev_death = set()
    for code in eligible_today:
        sig = (signals.get(code) or {}).get(BT_START)
        if not sig:
            continue
        if sig["action"] == "buy":
            prev_eligible_signals_buy.append(code)
        elif sig["action"] == "sell":
            prev_death.add(code)

    bench_nav = {}
    hs0 = float(hs300.loc[BT_START])
    bench_nav[BT_START] = 1.0
    nav_rows.append({
        "date": BT_START,
        "nav": 1.0,
        "benchmark_nav": 1.0,
        "cash": cash,
        "market_value": 0.0,
        "holdings_count": 0,
        "gross_exposure": 0.0,
        "drawdown": 0.0,
        "dividend_cash": 0.0,
        "equity": cash,
    })
    peak_nav = 1.0

    trade_dates = [d for d in bt_dates if d >= FIRST_TRADE]
    for date in trade_dates:
        sold_today_block_rebuy = set()
        # 更新 last_close 用不到开盘；开盘先交易
        # 1) 新死叉信号在昨日合格宇宙产生，今日尝试卖
        signal_date_yday = calendar[cal_idx[date] - 1]
        for code in list(holdings.keys()):
            if code in prev_death:
                pending_sell[code] = pending_sell.get(code, signal_date_yday)

        # 2) 先卖
        for code in list(pending_sell.keys()):
            if code not in holdings:
                pending_sell.pop(code, None)
                continue
            p = panels.get(code)
            blocked = True
            px = None
            pre = None
            if p is not None and date in p["imap"]:
                i = p["imap"][date]
                if not is_halt_bar(p, i) and np.isfinite(p["open"][i]) and p["open"][i] > 0:
                    px = float(p["open"][i])
                    pre = float(p["pre_close"][i]) if np.isfinite(p["pre_close"][i]) and p["pre_close"][i] > 0 else last_close.get(code)
                    thr = limit_threshold(static_map, code)
                    if pre and pre > 0 and (px / pre - 1.0) <= -thr:
                        blocked = True
                    else:
                        blocked = False
            if blocked:
                if dump_detail:
                    record_trade(
                        signal_date=pending_sell.get(code),
                        trade_date=date,
                        code=code,
                        name=static_map.get(code, {}).get("name", code),
                        side="SELL",
                        reason="sell_blocked",
                        signal_close_adj=holdings[code].get("signal_close_adj", np.nan),
                        exec_open_unadj=px if px is not None else np.nan,
                        exec_price_with_slip=np.nan,
                        shares=holdings[code]["shares"],
                        amount=0.0,
                        amount_unadj_open=0.0,
                        commission=0.0,
                        slippage_cost=0.0,
                        stamp_tax=0.0,
                        cash_after=cash,
                        blocked_flag=1,
                        forced_exit=0,
                        end_exit=0,
                        holding_days=np.nan,
                    )
                continue
            sell_shares(code, date, pending_sell.get(code), "death_cross", px)
            sold_today_block_rebuy.add(code)

        # 3) 再买：候选=昨日金叉且昨日合格
        equity, _ = equity_at_open(date)
        slots = MAX_HOLD - len(holdings)
        cands = []
        for code in prev_eligible_signals_buy:
            if code in holdings or code in sold_today_block_rebuy:
                continue
            # 买入失败不顺延，故只看今日能否成交
            p = panels.get(code)
            ok = False
            px = None
            if p is not None and date in p["imap"]:
                i = p["imap"][date]
                if (not is_halt_bar(p, i)) and np.isfinite(p["open"][i]) and p["open"][i] > 0:
                    px = float(p["open"][i])
                    pre = float(p["pre_close"][i]) if np.isfinite(p["pre_close"][i]) and p["pre_close"][i] > 0 else last_close.get(code)
                    thr = limit_threshold(static_map, code)
                    if pre and pre > 0 and (px / pre - 1.0) >= thr:
                        ok = False
                    else:
                        ok = True
            if not ok:
                if dump_detail:
                    record_trade(
                        signal_date=calendar[cal_idx[date] - 1],
                        trade_date=date,
                        code=code,
                        name=static_map.get(code, {}).get("name", code),
                        side="BUY",
                        reason="buy_blocked_or_invalid",
                        signal_close_adj=(signals.get(code) or {}).get(calendar[cal_idx[date] - 1], {}).get("close_adj", np.nan),
                        exec_open_unadj=px if px is not None else np.nan,
                        exec_price_with_slip=np.nan,
                        shares=0,
                        amount=0.0,
                        amount_unadj_open=0.0,
                        commission=0.0,
                        slippage_cost=0.0,
                        stamp_tax=0.0,
                        cash_after=cash,
                        blocked_flag=1,
                        forced_exit=0,
                        end_exit=0,
                        holding_days=np.nan,
                    )
                continue
            a60 = amt60.get(code, {}).get(calendar[cal_idx[date] - 1], -np.inf)
            # T 日 amount 用信号日
            sig_date = calendar[cal_idx[date] - 1]
            amt_t = np.nan
            if p is not None and sig_date in p["imap"]:
                amt_t = float(p["amount"][p["imap"][sig_date]])
            cands.append((-(a60 if np.isfinite(a60) else -np.inf), -(amt_t if np.isfinite(amt_t) else -np.inf), code, px))
        cands.sort()
        for _, __, code, px in cands:
            if slots <= 0:
                break
            equity, _ = equity_at_open(date)
            target = equity / MAX_HOLD
            exec_price = px * (1.0 + SLIP)
            # 目标金额按可用现金与目标取小
            budget = min(target, cash)
            shares = math.floor(budget / (exec_price * LOT)) * LOT
            # 现金必须覆盖佣金
            while shares >= LOT:
                amt = shares * exec_price
                comm = max(amt * COMM_RATE, COMM_MIN)
                if amt + comm <= cash + 1e-9:
                    break
                shares -= LOT
            if shares < LOT:
                # 再用最大可买
                shares = max_affordable_shares(min(cash, target + COMM_MIN), exec_price)
            if shares < LOT:
                continue
            amt = shares * exec_price
            comm = max(amt * COMM_RATE, COMM_MIN)
            if amt + comm > cash + 1e-9:
                continue
            cash -= amt + comm
            sig_date = calendar[cal_idx[date] - 1]
            sig = (signals.get(code) or {}).get(sig_date, {})
            holdings[code] = {
                "shares": int(shares),
                "entry_date": date,
                "entry_price": exec_price,
                "signal_close_adj": sig.get("close_adj", np.nan),
            }
            record_trade(
                signal_date=sig_date,
                trade_date=date,
                code=code,
                name=static_map.get(code, {}).get("name", code),
                side="BUY",
                reason="golden_cross",
                signal_close_adj=sig.get("close_adj", np.nan),
                exec_open_unadj=px,
                exec_price_with_slip=exec_price,
                shares=int(shares),
                amount=amt,
                amount_unadj_open=shares * px,
                commission=comm,
                slippage_cost=shares * abs(exec_price - px),
                stamp_tax=0.0,
                cash_after=cash,
                blocked_flag=0,
                forced_exit=0,
                end_exit=0,
                holding_days=np.nan,
            )
            slots -= 1

        # 4) 收盘估值、分红、退市强平
        dividend_cash = 0.0
        for code, p in panels.items():
            if date in p["imap"] and is_valid_bar(p, p["imap"][date]):
                last_close[code] = float(p["close"][p["imap"][date]])

        for code in list(holdings.keys()):
            ev = div_events.get((code, date))
            if ev:
                div, miss, amb = ev
                if div > 0 and holdings[code]["entry_date"] < date:
                    cash_div = holdings[code]["shares"] * div
                    cash += cash_div
                    dividend_cash += cash_div
                elif miss:
                    missing_div_flags.append({"date": date, "code": code, "dividend_missing": 1, "corporate_action_ambiguous": amb})

        # 退市/消失：在最后有效交易日收盘强平。last_valid 用含 2026 的全样本，避免把跨年缺日误判退市。
        for code in list(holdings.keys()):
            lv = last_valid.get(code)
            st = static_map.get(code, {}).get("list_status")
            no_future_to_end = lv is not None and lv == date and lv <= BT_END and (
                last_valid.get(code) is None or last_valid.get(code) <= BT_END
            ) and date < BT_END
            # 若全样本最后有效日仍 <= BT_END，且当日即最后有效日，则之后到回测末日无有效日线
            disappeared = lv is not None and lv == date and lv <= BT_END and date < BT_END
            if disappeared or (st == "D" and lv == date):
                px = last_close.get(code)
                if np.isfinite(px) and px > 0:
                    sell_shares(code, date, date, "forced_exit", px, forced=1, use_close=True)

        # 末日强平
        if date == BT_END:
            for code in list(holdings.keys()):
                px = mark_price(code, date, prefer_open=False)
                if np.isfinite(px) and px > 0:
                    sell_shares(code, date, date, "end_exit", px, end_exit=1, use_close=True)

        mv = 0.0
        for code, h in holdings.items():
            px = last_close.get(code, np.nan)
            if np.isfinite(px):
                mv += h["shares"] * px
        equity = cash + mv
        nav = equity / INIT_CASH
        peak_nav = max(peak_nav, nav)
        dd = 1.0 - nav / peak_nav if peak_nav > 0 else 0.0
        if date in hs300.index:
            bench_nav[date] = float(hs300.loc[date]) / hs0
        else:
            # 基准缺失则沿用前值
            bench_nav[date] = bench_nav[calendar[cal_idx[date] - 1]]
        nav_rows.append({
            "date": date,
            "nav": nav,
            "benchmark_nav": bench_nav[date],
            "cash": cash,
            "market_value": mv,
            "holdings_count": len(holdings),
            "gross_exposure": mv / equity if equity else 0.0,
            "drawdown": dd,
            "dividend_cash": dividend_cash,
            "equity": equity,
        })
        if dump_detail:
            for code, h in holdings.items():
                px = last_close.get(code, np.nan)
                mv_i = h["shares"] * px if np.isfinite(px) else np.nan
                pos_rows.append({
                    "date": date,
                    "code": code,
                    "shares": h["shares"],
                    "close_unadj": px,
                    "market_value": mv_i,
                    "weight": mv_i / equity if equity else np.nan,
                    "entry_date": h["entry_date"],
                    "entry_price": h["entry_price"],
                })

        # 5) 收盘后生成次日信号
        eligible_today = universe_and_signals(date, dump_detail)
        prev_eligible_signals_buy = []
        prev_death = set()
        for code in eligible_today:
            sig = (signals.get(code) or {}).get(date)
            if not sig:
                continue
            if sig["action"] == "buy":
                prev_eligible_signals_buy.append(code)
            elif sig["action"] == "sell":
                prev_death.add(code)

    daily = pd.DataFrame(nav_rows)
    trades = pd.DataFrame(trade_rows)
    nav_s = daily.set_index("date")["nav"]
    bench_s = daily.set_index("date")["benchmark_nav"]
    metrics = {
        "full": period_metrics(nav_s, bench_s, BT_START, BT_END, trades, daily),
        "in_sample": period_metrics(nav_s, bench_s, BT_START, IS_END, trades, daily),
        "out_sample": period_metrics(nav_s, bench_s, IS_END, BT_END, trades, daily),
    }
    detail = {
        "daily": daily,
        "trades": trades,
        "positions": pd.DataFrame(pos_rows),
        "signals": pd.DataFrame(sig_rows),
        "universe": pd.DataFrame(uni_rows),
        "div_flags": pd.DataFrame(missing_div_flags),
        "adj_conflict": adj_conflict,
    }
    return metrics, detail


def judge_gate(main_metrics, diag_rows) -> dict:
    """按事前门槛判定，不改门槛。"""
    oos = main_metrics["out_sample"]
    ins = main_metrics["in_sample"]
    full = main_metrics["full"]
    checks = {
        "oos_ann_return_ge_6pct": bool(oos["ann_return"] >= 0.06),
        "oos_max_drawdown_le_20pct": bool(oos["max_drawdown"] <= 0.20),
        "oos_sharpe_ge_0_7": bool(oos["sharpe"] >= 0.7),
        "oos_calmar_ge_0_3": bool(oos["calmar"] >= 0.3),
        "oos_excess_vs_hs300_ge_0": bool(oos["excess_return_vs_SH000300"] >= 0),
        "oos_round_trips_ge_20": bool(oos["round_trip_count"] >= 20),
        "is_ann_gt_0": bool(ins["ann_return"] > 0),
        "oos_ann_gt_0": bool(oos["ann_return"] > 0),
        "main_nav_end_gt_1": bool(full["nav_end"] > 1),
    }
    neigh_ok = 0
    for row in diag_rows:
        if row["param"] == "20_60":
            continue
        if row["oos_ann_return"] > 0 and row["oos_max_drawdown"] <= 0.25:
            neigh_ok += 1
    checks["neighborhood_at_least_2"] = neigh_ok >= 2
    passed = all(checks.values())
    return {
        "verdict": "历史回测合格" if passed else "不可用于交易",
        "checks": checks,
        "neighborhood_pass_count": neigh_ok,
        "paper": "NO",
        "live": "NO",
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    missing = []
    print("load calendar/master/bars...")
    calendar_all = load_calendar()
    calendar_set = set(calendar_all)
    hs300 = load_hs300_close(calendar_all)
    master, miss_m = load_master()
    missing.extend(miss_m)
    unadj, adj = load_bars(calendar_set, missing)
    bar_codes = set(unadj["ts_code"].unique())
    static = classify_static(master, bar_codes)
    print("codes unadj", unadj["ts_code"].nunique(), "static", len(static), "tradable_static", int((static["static_exclude"] == "").sum()))

    print("build panels...")
    panels, first_valid, last_valid, cal_idx, merged = build_panels(unadj, adj, calendar_all, static)
    calendar = [d for d in calendar_all if WARMUP_START <= d <= BT_END]
    # AMT60 需要 T 前 59 日，calendar 从 warmup 开始足够；listed 250 日需更早 first_valid，cal_idx 用全日历

    tradable_codes = static.loc[static["static_exclude"] == "", "ts_code"].tolist()
    print("compute AMT60...")
    amt60, valid_cnt = rolling_amt60(panels, calendar_all, cal_idx, tradable_codes)

    bt_dates = [d for d in calendar_all if BT_START <= d <= BT_END]
    print("run main 20/60...")
    main_metrics, detail = run_backtest(
        20, 60, calendar_all, cal_idx, panels, first_valid, last_valid,
        static, amt60, valid_cnt, hs300, bt_dates, dump_detail=True,
    )

    diag_rows = []
    for a, b in [(20, 60), (15, 45), (30, 90)]:
        print(f"run diag {a}/{b}...")
        if (a, b) == (20, 60):
            m = main_metrics
        else:
            m, _ = run_backtest(
                a, b, calendar_all, cal_idx, panels, first_valid, last_valid,
                static, amt60, valid_cnt, hs300, bt_dates, dump_detail=False,
            )
        diag_rows.append({
            "param": f"{a}_{b}",
            "is_ann_return": m["in_sample"]["ann_return"],
            "is_max_drawdown": m["in_sample"]["max_drawdown"],
            "is_sharpe": m["in_sample"]["sharpe"],
            "is_calmar": m["in_sample"]["calmar"],
            "is_trade_count": m["in_sample"]["trade_count"],
            "oos_ann_return": m["out_sample"]["ann_return"],
            "oos_max_drawdown": m["out_sample"]["max_drawdown"],
            "oos_sharpe": m["out_sample"]["sharpe"],
            "oos_calmar": m["out_sample"]["calmar"],
            "oos_trade_count": m["out_sample"]["trade_count"],
        })

    gate = judge_gate(main_metrics, diag_rows)

    # summary
    sum_rows = []
    for period, key in [("full", "full"), ("in_sample", "in_sample"), ("out_sample", "out_sample")]:
        row = {"period": period}
        row.update(main_metrics[key])
        sum_rows.append(row)
    summary = pd.DataFrame(sum_rows)

    # monthly
    daily = detail["daily"].copy()
    daily["month"] = daily["date"].str.slice(0, 7)
    mret = []
    prev_s, prev_b = 1.0, 1.0
    for month, g in daily.groupby("month"):
        last = g.iloc[-1]
        mret.append({
            "month": month,
            "strategy_return": float(last["nav"] / prev_s - 1.0),
            "benchmark_return": float(last["benchmark_nav"] / prev_b - 1.0),
        })
        prev_s, prev_b = float(last["nav"]), float(last["benchmark_nav"])
    monthly = pd.DataFrame(mret)

    miss_df = pd.DataFrame(missing)
    if detail["adj_conflict"]:
        miss_df = pd.concat([miss_df, pd.DataFrame([{
            "field": "adj_factor_conflict",
            "code": "*",
            "range": str(detail["adj_conflict"]),
            "impact": "后复权收盘与未复权*因子相对误差>1e-6 的行数；信号仍用后复权收盘",
        }])], ignore_index=True)
    if not detail["div_flags"].empty:
        miss_df = pd.concat([miss_df, pd.DataFrame([{
            "field": "dividend_missing",
            "code": "*",
            "range": str(len(detail["div_flags"])),
            "impact": "持仓日因子跳变但未计入分红的次数",
        }])], ignore_index=True)

    summary.to_csv(OUT_DIR / "summary.csv", index=False)
    daily.drop(columns=["month"], errors="ignore").to_csv(OUT_DIR / "daily_nav.csv", index=False)
    detail["trades"].to_csv(OUT_DIR / "trades.csv", index=False)
    detail["positions"].to_csv(OUT_DIR / "positions.csv", index=False)
    detail["signals"].to_csv(OUT_DIR / "signals.csv", index=False)
    detail["universe"].to_csv(OUT_DIR / "universe.csv", index=False)
    monthly.to_csv(OUT_DIR / "monthly_returns.csv", index=False)
    pd.DataFrame(diag_rows).to_csv(OUT_DIR / "param_diag.csv", index=False)
    miss_df.to_csv(OUT_DIR / "missing_fields.csv", index=False)
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "metrics.json").write_text(json.dumps(main_metrics, ensure_ascii=False, indent=2, default=float), encoding="utf-8")

    # 审计：cash + mv = equity
    audit_err = float((daily["cash"] + daily["market_value"] - daily["equity"]).abs().max())
    print("AUDIT max |cash+mv-equity|", audit_err)
    print(summary.to_string(index=False))
    print(json.dumps(gate, ensure_ascii=False, indent=2))
    print("wrote", OUT_DIR)


if __name__ == "__main__":
    main()
