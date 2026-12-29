#!/usr/bin/env python3
"""把三腿持仓区间列成带股票名称的清单，供核对。

名称取持仓开始日可见简称；ETF 用冻结中文名。
本地清单：白马/ETF 来自 HIST 100k，小市值来自月度成分 as-of 诊断 100k。
原 CSV 清单：由用户提供的成交记录还原。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path("/Users/900game/Desktop/ai/qlib")
OUT = ROOT / "examples/factor_lab_output/TripleSleeve_SC_CURRENT_SNAPSHOT_DIAGNOSTIC_v1"
HIST = ROOT / "examples/factor_lab_output/TripleSleeve_WH_ETF_SC_HIST_v1"
ORIG_TRADES = OUT / "user_csv_trades_compact.csv"

ETF_NAMES = {
    "513100.SH": "纳指ETF",
    "159915.SZ": "创业板ETF",
    "513520.SH": "日经ETF",
    "511010.SH": "五年国债ETF",
    "518880.SH": "黄金ETF",
}


def qlib_to_ex(code: str) -> str:
    """SH600000 → 600000.SH。"""
    code = str(code)
    if code[:2] in ("SH", "SZ"):
        return f"{code[2:]}.{code[:2]}"
    return code


def qlib_from_ex(code: str) -> str:
    """600000.SH → SH600000。"""
    if "." in code:
        num, mkt = code.split(".")
        return f"{mkt}{num}"
    return code


def load_name_maps():
    """加载当前简称与历史更名记录。"""
    sm = pd.read_parquet(
        ROOT / "data/A股数据/_parquet/security/security_master.parquet",
        columns=["qlib_code", "证券简称"],
    )
    sm["qlib_code"] = sm["qlib_code"].astype(str).str.upper()
    cur = dict(zip(sm["qlib_code"], sm["证券简称"].astype(str)))
    nc = pd.read_parquet(ROOT / "data/A股数据/_parquet/security_events/name_changes.parquet")
    nc["qlib_code"] = nc["qlib_code"].astype(str).str.upper()
    nc["chg"] = pd.to_datetime(nc["变更日期"], errors="coerce").dt.strftime("%Y-%m-%d")
    nc["ann"] = pd.to_datetime(nc["公告日期"], errors="coerce").dt.strftime("%Y-%m-%d")
    nc["ann"] = nc["ann"].fillna(nc["chg"])
    nc = nc.dropna(subset=["chg"])
    nc["eff"] = np.where(nc["ann"] > nc["chg"], nc["ann"], nc["chg"])
    hist = {}
    for code, g in nc.groupby("qlib_code"):
        g = g.sort_values(["eff", "chg", "ann"])
        hist[code] = list(zip(g["eff"].astype(str).tolist(), g["证券简称"].astype(str).tolist()))
    return cur, hist


CUR_NAME, NAME_HIST = load_name_maps()


def name_asof(code: str, day: str) -> str:
    """持仓开始日可见简称；ETF 用固定中文名。"""
    if code in ETF_NAMES:
        return ETF_NAMES[code]
    q = qlib_from_ex(code)
    nm = None
    for eff, name in NAME_HIST.get(q, []):
        if eff <= day:
            nm = name
        else:
            break
    return nm or CUR_NAME.get(q, "")


def fmt_holds(codes, day: str) -> str:
    """把持仓代码格式化成 代码 名称。"""
    if not codes:
        return "空仓"
    return "；".join(f"{c} {name_asof(c, day)}".strip() for c in codes)


def periods_from_daily(daily):
    """把逐日持仓收成连续区间。"""
    rows = []
    start, cur = daily[0]
    prev = start
    for day, holds in daily[1:]:
        if holds != cur:
            rows.append((start, prev, cur))
            start, cur = day, holds
        prev = day
    rows.append((start, prev, cur))
    return rows


def recon_local_trades(path: Path, code_fn, days):
    """按成交后剩余股数还原逐日持仓。"""
    df = pd.read_csv(path)
    hold = {}
    by_day = {}
    for _, row in df.sort_values("date").iterrows():
        code = code_fn(row.asset)
        shares = int(row.actual_shares)
        if shares > 0:
            hold[code] = shares
        else:
            hold.pop(code, None)
        by_day[str(row.date)] = tuple(sorted(hold))
    cur = tuple()
    daily = []
    for day in days:
        if day in by_day:
            cur = by_day[day]
        daily.append((day, cur))
    return daily


def sleeve_of_orig(code: str) -> str:
    """原 CSV 分腿：ETF 固定池；002027 按成交特征归白马；其余 002/003 归小市值。"""
    if code in ETF_NAMES:
        return "etf"
    if code == "002027.SZ":
        return "whitehorse"
    if code.startswith("002") or code.startswith("003"):
        return "smallcap"
    return "whitehorse"


def orig_daily(days):
    """用原 CSV 成交还原三腿逐日持仓；CSV 末日之后不再外推。"""
    trades = pd.read_csv(ORIG_TRADES)
    trades["date"] = trades["date"].astype(str)
    hold = {"whitehorse": set(), "etf": set(), "smallcap": set()}
    by_day = {}
    for day, g in trades.groupby("date", sort=True):
        for _, row in g.iterrows():
            sleeve = sleeve_of_orig(row.code)
            if row.side == "BUY":
                hold[sleeve].add(row.code)
            else:
                hold[sleeve].discard(row.code)
        by_day[day] = {k: tuple(sorted(v)) for k, v in hold.items()}
    last_orig = max(by_day)
    out = {k: [] for k in hold}
    cur = {k: tuple() for k in hold}
    for day in days:
        if day > last_orig:
            break
        if day in by_day:
            cur = by_day[day]
        for sleeve in out:
            out[sleeve].append((day, cur[sleeve]))
    return out, last_orig


def to_frame(source: str, sleeve: str, periods) -> pd.DataFrame:
    """区间转表，并附带名称。"""
    rows = []
    sleeve_cn = {"whitehorse": "白马", "etf": "ETF", "smallcap": "小市值"}[sleeve]
    for start, end, holds in periods:
        rows.append(
            {
                "source": source,
                "sleeve": sleeve_cn,
                "start": start,
                "end": end,
                "n_holdings": len(holds),
                "codes": ",".join(holds),
                "holdings": fmt_holds(holds, start),
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    """生成本地与原 CSV 的带名称持仓区间表。"""
    nav = pd.read_csv(HIST / "nav_etf_100k.csv")
    days = [str(x) for x in nav.date]
    local = {
        "whitehorse": periods_from_daily(
            recon_local_trades(HIST / "trades_whitehorse_100k.csv", qlib_to_ex, days)
        ),
        "etf": periods_from_daily(
            recon_local_trades(HIST / "trades_etf_100k.csv", lambda x: x, days)
        ),
        "smallcap": periods_from_daily(
            [
                (
                    day,
                    tuple(
                        sorted(
                            qlib_to_ex(x)
                            for x in pd.read_csv(OUT / "positions_smallcap_100k.csv")
                            .query("date == @day")
                            .asset
                        )
                    )
                    if day
                    in set(pd.read_csv(OUT / "positions_smallcap_100k.csv").date.astype(str))
                    else tuple(),
                )
                for day in days
            ]
        ),
    }
    # 小市值逐日持仓改用一次性读取，避免按日过滤太慢
    pos = pd.read_csv(OUT / "positions_smallcap_100k.csv")
    sc_map = (
        pos.groupby(pos.date.astype(str))["asset"]
        .apply(lambda s: tuple(sorted(qlib_to_ex(x) for x in s)))
        .to_dict()
    )
    local["smallcap"] = periods_from_daily([(day, sc_map.get(day, tuple())) for day in days])

    frames = [
        to_frame("本地回测", sleeve, local[sleeve])
        for sleeve in ("whitehorse", "etf", "smallcap")
    ]
    local_df = pd.concat(frames, ignore_index=True)
    local_df.to_csv(OUT / "holdings_named_local_100k.csv", index=False)

    if ORIG_TRADES.exists():
        orig, last_orig = orig_daily(days)
        orig_frames = [
            to_frame("原CSV", sleeve, periods_from_daily(orig[sleeve]))
            for sleeve in ("whitehorse", "etf", "smallcap")
        ]
        orig_df = pd.concat(orig_frames, ignore_index=True)
        orig_df.to_csv(OUT / "holdings_named_original_csv.csv", index=False)
        print("orig last", last_orig, "rows", len(orig_df))
    print("local rows", len(local_df))
    print(local_df.groupby("sleeve").size().to_string())


if __name__ == "__main__":
    main()
