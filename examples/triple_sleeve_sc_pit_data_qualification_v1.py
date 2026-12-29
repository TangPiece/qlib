#!/usr/bin/env python3
"""TripleSleeve_SC_PIT_DATA_QUALIFICATION_v1：399101 小市值腿数据资格审计。

只调查历史 PIT 成分能否还原，以及过滤字段是否当时可得。
禁止回测、禁止用当前成分或全部 002 回填。Paper=NO，Live=NO，不改 Forward。
"""

from __future__ import annotations

import hashlib
import json
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import requests

PACKAGE = "TripleSleeve_SC_PIT_DATA_QUALIFICATION_v1"
OUT = Path(__file__).resolve().parent / "factor_lab_output" / PACKAGE
EVIDENCE = OUT / "evidence"
QLIB_ROOT = Path("/Users/900game/.qlib/qlib_data/cn_data")
PANEL_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet")
FORWARD_ROOT = Path(
    "/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"
)
REQUEST_START, REQUEST_END = "2021-10-15", "2026-12-24"
UA = {"User-Agent": "Mozilla/5.0"}
SME_MERGE_DAY = "2021-04-06"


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
    """把审计结果落到包目录。"""
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def sha256_dir(root: Path) -> Dict[str, str]:
    """计算目录内全部文件哈希，用于核对 Forward 未改。"""
    out: Dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            out[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def qlib_calendar() -> List[str]:
    """读取 Qlib 交易日历。"""
    lines = (QLIB_ROOT / "calendars" / "day.txt").read_text(encoding="utf-8").splitlines()
    return [x.strip() for x in lines if x.strip()]


def load_security_master() -> pd.DataFrame:
    """读取证券主表：上市日、退市日、板块、上市状态。"""
    df = pd.read_parquet(PANEL_ROOT / "security" / "security_master.parquet")
    df["code6"] = df["code6"].astype(str).str.zfill(6)
    df["qlib_code"] = df["qlib_code"].astype(str).str.upper()
    return df


def original_sme_mask(code6: pd.Series) -> pd.Series:
    """原中小板代码段：002001-002999 与 003000-004999。"""
    c = code6.astype(str).str.zfill(6)
    return c.str.match(r"^00[23]\d{3}$")


def download_cni_latest() -> Dict[str, Any]:
    """下载国证最新历史样本表。该接口目前只给单日快照。"""
    url = "https://www.cnindex.com.cn/sample-detail/download-history"
    info: Dict[str, Any] = {"url": url, "ok": False}
    try:
        resp = requests.get(url, params={"indexcode": "399101"}, headers=UA, timeout=40)
        info["http"] = int(resp.status_code)
        info["bytes"] = int(len(resp.content))
        path = EVIDENCE / "cni_399101_cons_latest.xlsx"
        path.write_bytes(resp.content)
        df = pd.read_excel(BytesIO(resp.content))
        df["样本代码"] = df["样本代码"].astype(str).str.zfill(6)
        dates = sorted(pd.to_datetime(df["日期"]).dt.strftime("%Y-%m-%d").unique())
        info.update(
            {
                "ok": True,
                "rows": int(len(df)),
                "n_codes": int(df["样本代码"].nunique()),
                "dates": dates,
                "n_dates": len(dates),
                "prefix": df["样本代码"].str[:3].value_counts().to_dict(),
                "n_002": int(df["样本代码"].str.startswith("002").sum()),
                "n_003": int(df["样本代码"].str.startswith("003").sum()),
            }
        )
        df.to_csv(EVIDENCE / "cni_399101_cons_latest.csv", index=False)
    except Exception as exc:  # noqa: BLE001
        info["error"] = f"{type(exc).__name__}: {exc}"
    return info


def download_cni_adjustment() -> Dict[str, Any]:
    """下载国证历史调样。残缺表不得当作完整进出记录。"""
    url = "https://www.cnindex.com.cn/sample-detail/download-adjustment"
    info: Dict[str, Any] = {"url": url, "ok": False}
    try:
        resp = requests.get(url, params={"indexcode": "399101"}, headers=UA, timeout=40)
        info["http"] = int(resp.status_code)
        info["bytes"] = int(len(resp.content))
        path = EVIDENCE / "cni_399101_adjustment.xlsx"
        path.write_bytes(resp.content)
        if resp.status_code != 200 or not resp.content.startswith(b"PK"):
            info["error"] = "not_xlsx"
            return info
        df = pd.read_excel(BytesIO(resp.content))
        if "样本代码" in df.columns:
            # 国证表可能把 002505 读成 2505，资格对照前补齐 6 位
            df["样本代码"] = df["样本代码"].astype(str).str.replace(r"\.0$", "", regex=True).str.zfill(6)
        info.update(
            {
                "ok": True,
                "rows": int(len(df)),
                "cols": list(map(str, df.columns)),
                "records": df.head(20).astype(str).to_dict("records"),
            }
        )
        df.to_csv(EVIDENCE / "cni_399101_adjustment.csv", index=False)
    except Exception as exc:  # noqa: BLE001
        info["error"] = f"{type(exc).__name__}: {exc}"
    return info


def probe_cni_dated_history() -> Dict[str, Any]:
    """探测带日期参数的国证历史样本下载是否可用。"""
    probes = [
        "https://www.cnindex.com.cn/sample-detail/download-history?indexcode=399101&date=2021-10-15",
        "https://www.cnindex.com.cn/sample-detail/detail?indexcode=399101&date=2021-10-15",
        "http://www.cnindex.com.cn/sample-detail/download-history?indexcode=399101&startDate=2021-10-15&endDate=2021-10-15",
    ]
    out = []
    for url in probes:
        item: Dict[str, Any] = {"url": url}
        try:
            resp = requests.get(url, headers=UA, timeout=30)
            item["http"] = int(resp.status_code)
            item["bytes"] = int(len(resp.content))
            item["content_type"] = resp.headers.get("Content-Type")
            if resp.status_code == 200 and resp.content.startswith(b"PK"):
                df = pd.read_excel(BytesIO(resp.content))
                dates = []
                if "日期" in df.columns:
                    dates = sorted(pd.to_datetime(df["日期"]).dt.strftime("%Y-%m-%d").unique())
                item["n_dates"] = len(dates)
                item["dates"] = dates[:8]
                item["rows"] = int(len(df))
            elif resp.status_code == 200 and "json" in str(resp.headers.get("Content-Type") or ""):
                payload = resp.json()
                (EVIDENCE / "cni_399101_detail_probe.json").write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                rows = ((payload.get("data") or {}).get("rows") or []) if isinstance(payload, dict) else []
                date_strs = sorted({str(r.get("dateStr")) for r in rows if isinstance(r, dict)})
                item["json_total"] = (payload.get("data") or {}).get("total") if isinstance(payload, dict) else None
                item["json_n_rows"] = len(rows)
                item["json_dateStr"] = date_strs
                item["note"] = "带历史 date 参数仍返回当前页样本，不能当作 PIT"
        except Exception as exc:  # noqa: BLE001
            item["error"] = f"{type(exc).__name__}: {exc}"
        out.append(item)
    return {"probes": out}


def scrape_sina_history() -> Dict[str, Any]:
    """抓取新浪历史成分页。完整 PIT 需要纳入日和剔除日。"""
    url = "https://vip.stock.finance.sina.com.cn/corp/go.php/vII_HistoryComponent/indexid/399101.phtml"
    info: Dict[str, Any] = {"url": url, "ok": False}
    try:
        resp = requests.get(url, headers=UA, timeout=30)
        resp.encoding = "gb2312"
        tables = pd.read_html(StringIO(resp.text))
        picked = None
        for table in tables:
            cols = [str(c) for c in table.columns]
            flat = table.astype(str)
            if any("纳入日期" in c for c in cols) or flat.apply(lambda s: s.str.contains("纳入日期")).any().any():
                picked = table
                break
        if picked is None and tables:
            picked = max(tables, key=lambda t: t.shape[0] * t.shape[1])
        if picked is None:
            info["error"] = "no_table"
            return info
        # 页面表头可能在首行
        if "纳入日期" not in [str(c) for c in picked.columns]:
            header = [str(x) for x in picked.iloc[0].tolist()]
            body = picked.iloc[1:].copy()
            body.columns = header
            picked = body
        picked = picked.dropna(how="all")
        picked = picked.loc[:, [c for c in picked.columns if str(c) not in {"nan", "None", ""}]]
        info.update(
            {
                "ok": True,
                "rows": int(len(picked)),
                "cols": [str(c) for c in picked.columns],
                "records": picked.head(10).astype(str).to_dict("records"),
            }
        )
        picked.to_csv(EVIDENCE / "sina_399101_history.csv", index=False)
    except Exception as exc:  # noqa: BLE001
        info["error"] = f"{type(exc).__name__}: {exc}"
    return info


def scrape_sina_newest() -> Dict[str, Any]:
    """抓取新浪最新成分。只用于核对比对，不得回填历史。"""
    info: Dict[str, Any] = {"ok": False, "pages": []}
    frames = []
    try:
        import akshare as ak

        df = ak.index_stock_cons(symbol="399101")
        info["akshare_rows"] = int(len(df))
        info["akshare_cols"] = list(map(str, df.columns))
        if len(df):
            df.to_csv(EVIDENCE / "sina_399101_newest.csv", index=False)
            codes = df["品种代码"].astype(str).str.zfill(6)
            uniq = codes.drop_duplicates()
            info.update(
                {
                    "ok": True,
                    "n_rows": int(len(df)),
                    "n_codes": int(uniq.nunique()),
                    "n_duplicate_rows": int(len(df) - uniq.nunique()),
                    "n_002": int(uniq.str.startswith("002").sum()),
                    "n_003": int(uniq.str.startswith("003").sum()),
                    "include_min": str(pd.to_datetime(df["纳入日期"], errors="coerce").min().date())
                    if "纳入日期" in df.columns
                    else None,
                    "include_max": str(pd.to_datetime(df["纳入日期"], errors="coerce").max().date())
                    if "纳入日期" in df.columns
                    else None,
                    "has_exclude_date": "剔除日期" in df.columns,
                }
            )
            frames.append(df)
    except Exception as exc:  # noqa: BLE001
        info["akshare_error"] = f"{type(exc).__name__}: {exc}"
    return info


def probe_akshare_cni() -> Dict[str, Any]:
    """复核上一包已探测的 akshare 国证接口，确认仍无多日历史。"""
    out: Dict[str, Any] = {}
    try:
        import akshare as ak

        try:
            hist = ak.index_detail_hist_cni(symbol="399101")
            dates = sorted(pd.to_datetime(hist["日期"]).dt.strftime("%Y-%m-%d").unique()) if len(hist) else []
            out["index_detail_hist_cni"] = {
                "rows": int(len(hist)),
                "n_dates": len(dates),
                "dates": dates,
                "n_codes": int(hist["样本代码"].nunique()) if len(hist) else 0,
            }
        except Exception as exc:  # noqa: BLE001
            out["index_detail_hist_cni"] = {"error": f"{type(exc).__name__}: {exc}"}
        try:
            adj = ak.index_detail_hist_adjust_cni(symbol="399101")
            out["index_detail_hist_adjust_cni"] = {
                "rows": int(len(adj)),
                "cols": list(map(str, adj.columns)),
                "records": adj.head(5).astype(str).to_dict("records") if len(adj) else [],
            }
        except Exception as exc:  # noqa: BLE001
            out["index_detail_hist_adjust_cni"] = {"error": f"{type(exc).__name__}: {exc}"}
    except Exception as exc:  # noqa: BLE001
        out["akshare_error"] = f"{type(exc).__name__}: {exc}"
    return out


def local_index_files() -> Dict[str, Any]:
    """搜索本地是否已有 399101 成分文件。"""
    roots = [
        Path("/Users/900game/Desktop/ai/qlib/data"),
        Path("/Users/900game/.qlib/qlib_data/cn_data/instruments"),
    ]
    hits = []
    for root in roots:
        if not root.exists():
            continue
        for path in root.rglob("*"):
            name = path.name.lower()
            if path.is_file() and ("399101" in name or "中小综" in path.name or "sme" in name):
                hits.append(str(path))
    instruments = sorted(p.name for p in (QLIB_ROOT / "instruments").glob("*.txt"))
    return {
        "hits": hits,
        "qlib_instruments": instruments,
        "has_399101_instrument": "399101.txt" in instruments,
    }


def panel_end_date() -> Optional[str]:
    """读取日线面板实际末日。"""
    years = sorted((PANEL_ROOT / "daily").glob("year=*"))
    if not years:
        return None
    last = years[-1]
    parts = sorted(last.glob("*.parquet"))
    if not parts:
        return None
    mx = None
    for part in parts:
        s = pd.read_parquet(part, columns=["日期"])["日期"]
        cur = str(pd.to_datetime(s).max().date())
        mx = cur if mx is None else max(mx, cur)
    return mx


def load_sme_panel(dates: Sequence[str], codes: Sequence[str]) -> pd.DataFrame:
    """读取原中小板候选代码在资格窗内的行情与过滤字段。"""
    cols = [
        "qlib_code",
        "日期",
        "开盘价",
        "收盘价",
        "成交量(股)",
        "停牌标记",
        "总市值(元)",
        "涨停价",
        "跌停价",
        "涨跌停状态",
        "首发上市日",
    ]
    frames = []
    code_set = {c.upper() for c in codes}
    years = range(int(dates[0][:4]), int(dates[-1][:4]) + 1)
    for year in years:
        ydir = PANEL_ROOT / "daily" / f"year={year}"
        if not ydir.exists():
            continue
        for part in sorted(ydir.glob("*.parquet")):
            df = pd.read_parquet(part, columns=cols)
            df["qlib_code"] = df["qlib_code"].astype(str).str.upper()
            df = df[df["qlib_code"].isin(code_set)]
            if not df.empty:
                frames.append(df)
    if not frames:
        return pd.DataFrame(columns=cols)
    panel = pd.concat(frames, ignore_index=True)
    panel["日期"] = pd.to_datetime(panel["日期"]).dt.strftime("%Y-%m-%d")
    panel = panel[(panel["日期"] >= dates[0]) & (panel["日期"] <= dates[-1])]
    return panel.drop_duplicates(["qlib_code", "日期"], keep="last")


def build_st_flags(codes: Sequence[str], dates: Sequence[str]) -> pd.DataFrame:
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


def delist_arrangement_coverage(master: pd.DataFrame) -> Dict[str, Any]:
    """审计退市整理期起点是否可从简称变更还原。官方剔除日不是退市日。"""
    nc = pd.read_parquet(PANEL_ROOT / "security_events" / "name_changes.parquet")
    nc["qlib_code"] = nc["qlib_code"].astype(str).str.upper()
    nc["chg"] = pd.to_datetime(nc["变更日期"], errors="coerce")
    sme = master[original_sme_mask(master["code6"])].copy()
    delisted = sme[sme["退市日"].notna() & (sme["退市日"].astype(str) >= REQUEST_START)]
    rows = []
    for rec in delisted.itertuples(index=False):
        g = nc[nc["qlib_code"] == rec.qlib_code].sort_values("chg")
        arrange = g[g["证券简称"].astype(str).str.contains("退", na=False)]
        first_arrange = None if arrange.empty else str(arrange["chg"].min().date())
        rows.append(
            {
                "qlib_code": rec.qlib_code,
                "name": rec.证券简称,
                "list_date": rec.上市日,
                "delist_date": rec.退市日,
                "first_name_with_tui": first_arrange,
                "has_arrangement_proxy": first_arrange is not None,
            }
        )
    tab = pd.DataFrame(rows)
    if not tab.empty:
        tab.to_csv(OUT / "delist_arrangement_proxy.csv", index=False)
    n = int(len(tab))
    n_proxy = int(tab["has_arrangement_proxy"].sum()) if n else 0
    return {
        "n_sme_delist_since_request_start": n,
        "n_with_name_tui_proxy": n_proxy,
        "proxy_coverage": (n_proxy / n) if n else None,
        "note": "简称含退只能作诊断代理，不能替代交易所退市整理期首日官方名单",
    }


def snapshot_crosscheck(master: pd.DataFrame, latest_csv: Path) -> Dict[str, Any]:
    """用最近一期官方快照核对比对：全部 002 是否等于 399101。"""
    if not latest_csv.exists():
        return {"ok": False, "reason": "missing_latest_snapshot"}
    snap = pd.read_csv(latest_csv, dtype={"样本代码": str})
    snap["样本代码"] = snap["样本代码"].astype(str).str.zfill(6)
    snap_codes = set(snap["样本代码"])
    sme = master[original_sme_mask(master["code6"])].copy()
    listed_now = set(sme.loc[sme["上市状态"] == "存续", "code6"])
    all_002_listed = set(sme.loc[(sme["上市状态"] == "存续") & sme["code6"].str.startswith("002"), "code6"])
    all_003_listed = set(sme.loc[(sme["上市状态"] == "存续") & sme["code6"].str.startswith("003"), "code6"])
    return {
        "ok": True,
        "snapshot_n": len(snap_codes),
        "snapshot_002": int(sum(c.startswith("002") for c in snap_codes)),
        "snapshot_003": int(sum(c.startswith("003") for c in snap_codes)),
        "listed_002_n": len(all_002_listed),
        "listed_003_n": len(all_003_listed),
        "listed_sme_n": len(listed_now),
        "snapshot_minus_listed_sme": sorted(snap_codes - listed_now)[:20],
        "listed_sme_minus_snapshot": sorted(listed_now - snap_codes)[:20],
        "n_snapshot_minus_listed_sme": len(snap_codes - listed_now),
        "n_listed_sme_minus_snapshot": len(listed_now - snap_codes),
        "listed_sme_minus_snapshot_detail": sme.loc[
            sme["code6"].isin(sorted(listed_now - snap_codes)),
            ["code6", "证券简称", "上市日", "退市日", "上市状态"],
        ].astype(str).to_dict("records"),
        "all_002_equals_snapshot": all_002_listed == snap_codes,
        "note": "即使最近一期接近存续原中小板名单，也不能把当前名单回填到 2021-2026 历史",
    }


def tuesday_filter_audit(panel: pd.DataFrame, dates: Sequence[str], codes: Sequence[str]) -> Dict[str, Any]:
    """在资格窗周二审计市值、停牌、涨跌停、上市日覆盖。"""
    tuesdays = [d for d in dates if pd.Timestamp(d).weekday() == 1]
    if panel.empty:
        return {"n_tuesdays": len(tuesdays), "panel_empty": True}
    sub = panel[panel["日期"].isin(tuesdays)].copy()
    sub["mcap"] = pd.to_numeric(sub["总市值(元)"], errors="coerce")
    sub["list_date"] = pd.to_datetime(sub["首发上市日"], errors="coerce")
    # 当日有行情的原中小板股票
    day_stats = []
    for day, g in sub.groupby("日期"):
        n = int(len(g))
        day_stats.append(
            {
                "date": day,
                "n_rows": n,
                "mcap_missing": int(g["mcap"].isna().sum()),
                "list_date_missing": int(g["list_date"].isna().sum()),
                "suspend_missing": int(pd.to_numeric(g["停牌标记"], errors="coerce").isna().sum()),
                "limit_missing": int(pd.to_numeric(g["涨跌停状态"], errors="coerce").isna().sum()),
                "n_mcap_5_50yi": int(((g["mcap"] >= 5e8) & (g["mcap"] <= 5e9)).sum()),
            }
        )
    stats = pd.DataFrame(day_stats)
    stats.to_csv(OUT / "tuesday_filter_coverage.csv", index=False)
    st = build_st_mask_coverage(codes, tuesdays)
    return {
        "n_tuesdays": len(tuesdays),
        "tuesday_first": tuesdays[0] if tuesdays else None,
        "tuesday_last": tuesdays[-1] if tuesdays else None,
        "mean_rows": float(stats["n_rows"].mean()) if len(stats) else None,
        "mcap_missing_total": int(stats["mcap_missing"].sum()) if len(stats) else None,
        "list_date_missing_total": int(stats["list_date_missing"].sum()) if len(stats) else None,
        "suspend_missing_total": int(stats["suspend_missing"].sum()) if len(stats) else None,
        "limit_missing_total": int(stats["limit_missing"].sum()) if len(stats) else None,
        "min_mcap_5_50yi": int(stats["n_mcap_5_50yi"].min()) if len(stats) else None,
        "max_mcap_5_50yi": int(stats["n_mcap_5_50yi"].max()) if len(stats) else None,
        "st_name_changes": st,
        "note": "过滤字段覆盖不能替代 399101 PIT 成分",
    }


def build_st_mask_coverage(codes: Sequence[str], dates: Sequence[str]) -> Dict[str, Any]:
    """统计简称变更表对原中小板代码的覆盖。"""
    nc = pd.read_parquet(PANEL_ROOT / "security_events" / "name_changes.parquet")
    nc["qlib_code"] = nc["qlib_code"].astype(str).str.upper()
    have = set(nc["qlib_code"])
    codes_u = [c.upper() for c in codes]
    missing = [c for c in codes_u if c not in have]
    return {
        "n_codes": len(codes_u),
        "n_with_name_changes": len(codes_u) - len(missing),
        "n_missing_name_changes": len(missing),
        "missing_sample": missing[:20],
        "n_audit_dates": len(dates),
    }


def methodology_facts() -> Dict[str, Any]:
    """记录已下载的官方编制方案要点。"""
    pdf = EVIDENCE / "gz_399101_methodology.pdf"
    return {
        "pdf_exists": pdf.exists(),
        "pdf_bytes": int(pdf.stat().st_size) if pdf.exists() else 0,
        "index_code": "399101",
        "sample_space": "深圳证券交易所原中小企业板上市的全部股票",
        "selection": "选取选样空间内所有股票作为指数样本股",
        "new_list_rule": "上市后第十一个交易日纳入",
        "delist_rule": "进入退市整理期的第一个交易日起剔除",
        "periodic_reconstitution": False,
        "sme_merge_day": SME_MERGE_DAY,
        "reconstruction_authorized_this_package": False,
        "why_not_all_002": "当前官方快照含 003 代码段；全部 002 既漏 003，又含已退市幸存者偏差风险",
    }


def main() -> None:
    """执行资格审计并写 gate / REPORT。"""
    OUT.mkdir(parents=True, exist_ok=True)
    EVIDENCE.mkdir(parents=True, exist_ok=True)

    calendar = qlib_calendar()
    cal_end = calendar[-1]
    panel_end = panel_end_date()
    actual_end = min(x for x in [cal_end, panel_end, REQUEST_END] if x)
    research_dates = [d for d in calendar if REQUEST_START <= d <= actual_end]

    master = load_security_master()
    sme = master[original_sme_mask(master["code6"])].copy()
    sme_codes = sorted(sme["qlib_code"].unique())

    local = local_index_files()
    cni_latest = download_cni_latest()
    cni_adj = download_cni_adjustment()
    cni_dated = probe_cni_dated_history()
    sina_hist = scrape_sina_history()
    sina_new = scrape_sina_newest()
    ak_cni = probe_akshare_cni()
    method = methodology_facts()
    snap = snapshot_crosscheck(master, EVIDENCE / "cni_399101_cons_latest.csv")
    delist = delist_arrangement_coverage(master)

    panel = load_sme_panel(research_dates, sme_codes)
    panel_cov = {
        "panel_rows": int(len(panel)),
        "panel_codes": int(panel["qlib_code"].nunique()) if len(panel) else 0,
        "panel_min": None if panel.empty else str(panel["日期"].min()),
        "panel_max": None if panel.empty else str(panel["日期"].max()),
        "sme_master_n": int(len(sme)),
        "sme_listed_n": int((sme["上市状态"] == "存续").sum()),
        "sme_delisted_n": int((sme["上市状态"] == "已退市").sum()),
        "sme_unknown_list_date_n": int((sme["上市日"].astype(str) == "2999-12-31").sum()),
        "sme_listed_after_merge": int(
            ((sme["上市日"].astype(str) > SME_MERGE_DAY) & (sme["上市日"].astype(str) != "2999-12-31")).sum()
        ),
    }
    filters = tuesday_filter_audit(panel, research_dates, sme_codes)

    n_hist_dates = int(cni_latest.get("n_dates") or 0)
    n_adj = int(cni_adj.get("rows") or 0)
    sina_hist_rows = int(sina_hist.get("rows") or 0)
    dated_multi = any(int(p.get("n_dates") or 0) >= 2 for p in cni_dated.get("probes", []))

    # 合格 PIT：研究窗内多日官方成分，或完整可追溯进出区间。单日快照/残缺调样不够。
    pit_ok = bool(
        local.get("has_399101_instrument")
        or n_hist_dates >= 12
        or dated_multi
        or (n_adj >= 50)
        or (sina_hist_rows >= 50)
    )
    pit_reason = "official_history_available" if pit_ok else "no_399101_pit_history"

    filter_ok = bool(
        filters.get("mcap_missing_total") == 0
        and filters.get("list_date_missing_total") == 0
        and filters.get("suspend_missing_total") == 0
        and filters.get("limit_missing_total") == 0
        and (filters.get("st_name_changes") or {}).get("n_missing_name_changes") == 0
    )

    fwd_after = sha256_dir(FORWARD_ROOT)
    write_json("forward_sha256_after.json", fwd_after)
    before = json.loads((OUT / "forward_sha256_before.json").read_text(encoding="utf-8"))
    fwd_ok = before == fwd_after

    audit = {
        "request_start": REQUEST_START,
        "request_end": REQUEST_END,
        "qlib_calendar_end": cal_end,
        "panel_end": panel_end,
        "actual_end": actual_end,
        "n_trade_dates": len(research_dates),
        "local": local,
        "methodology": method,
        "cni_latest": cni_latest,
        "cni_adjustment": cni_adj,
        "cni_dated": cni_dated,
        "sina_history": sina_hist,
        "sina_newest": sina_new,
        "akshare_cni": ak_cni,
        "snapshot_crosscheck": snap,
        "delist_arrangement": delist,
        "panel_coverage": panel_cov,
        "tuesday_filters": filters,
        "pit_ok": pit_ok,
        "pit_reason": pit_reason,
        "filter_fields_complete": filter_ok,
        "reconstruction_authorized": False,
        "smallcap_backtest": "NOT_AUTHORIZED",
        "no_substitute_399101": True,
        "no_fill_20261224": True,
    }
    write_json("data_qualification.json", audit)

    data_gate = "PASS" if pit_ok else "FAIL"
    verdict = "FAIL" if data_gate != "PASS" or not fwd_ok else "DATA_QUALIFIED"
    gate = {
        "package": PACKAGE,
        "data_gate": data_gate,
        "pit_399101": "PASS" if pit_ok else "FAIL",
        "filter_fields": "PASS" if filter_ok else "PARTIAL",
        "reconstruction_authorized": False,
        "smallcap_backtest": "NOT_AUTHORIZED",
        "trading_gate": "NOT_RUN",
        "forward_untouched": fwd_ok,
        "paper": "NO",
        "live": "NO",
        "actual_end": actual_end,
        "request_end": REQUEST_END,
        "verdict": verdict,
        "notes": [
            "本包只做 399101 PIT 数据资格审计，不回测",
            "当前成分、单日快照、残缺调样不得回填历史",
            "全部 002 不是 399101，因官方快照含 003",
            "方法重建未授权",
        ],
    }
    write_json("gate.json", gate)

    report = f"""# TripleSleeve_SC_PIT_DATA_QUALIFICATION_v1

Paper=NO，Live=NO。只做数据资格审计，不回测。Forward 未改：{fwd_ok}。

## 冻结规格摘要
- 宇宙必须是 399101 PIT 成分，禁止全部 002 / 中证1000 / 当前成分回填
- 本包不授权方法重建，不跑小市值交易
- 请求区间：{REQUEST_START} ~ {REQUEST_END}
- 资格窗实际末日：{actual_end}

## 官方口径
- 样本空间：原中小企业板全部股票
- 新股：上市后第十一个交易日纳入
- 退市：进入退市整理期首日起剔除
- 当前国证快照日期：{(cni_latest.get('dates') or [None])[0]}；成分 {cni_latest.get('n_codes')} 只，其中 002={cni_latest.get('n_002')}，003={cni_latest.get('n_003')}

## PIT 来源审计
- 本地 399101 文件：{local.get('hits')}；Qlib instruments 含 399101：{local.get('has_399101_instrument')}
- 国证历史样本交易日数：{cni_latest.get('n_dates')}
- 国证调样行数：{cni_adj.get('rows')}
- 带日期参数的国证历史下载能否给出多日：{dated_multi}
- 新浪历史成分行数：{sina_hist.get('rows')}
- 新浪最新成分行数/去重只数：{sina_new.get('n_rows')} / {sina_new.get('n_codes')}；有剔除日：{sina_new.get('has_exclude_date')}
- 国证 detail 接口即使带历史 date，仍只返回当前页样本
- pit_399101：{'PASS' if pit_ok else 'FAIL'}；原因 {pit_reason}

## 快照交叉
- 快照是否等于当前全部 002：{snap.get('all_002_equals_snapshot')}
- 当前存续原中小板 {snap.get('listed_sme_n')}；快照 {snap.get('snapshot_n')}
- 存续名单相对快照多/少：{snap.get('n_listed_sme_minus_snapshot')} / {snap.get('n_snapshot_minus_listed_sme')}
- 存续但不在 2026-11-30 快照：{snap.get('listed_sme_minus_snapshot')}

## 过滤字段
- 周二数：{filters.get('n_tuesdays')}
- 市值缺失合计：{filters.get('mcap_missing_total')}
- 上市日缺失合计：{filters.get('list_date_missing_total')}
- 停牌缺失合计：{filters.get('suspend_missing_total')}
- 涨跌停缺失合计：{filters.get('limit_missing_total')}
- 简称变更缺失代码数：{(filters.get('st_name_changes') or {}).get('n_missing_name_changes')}
- 研究窗后退市原中小板：{delist.get('n_sme_delist_since_request_start')}；简称含退代理覆盖：{delist.get('n_with_name_tui_proxy')}

## 裁决
- verdict: {verdict}
- reconstruction_authorized: false
- smallcap_backtest: NOT_AUTHORIZED
- 不授权 Paper/Live
"""
    (OUT / "REPORT.md").write_text(report, encoding="utf-8")
    print(json.dumps({"verdict": verdict, "pit_ok": pit_ok, "actual_end": actual_end, "fwd_ok": fwd_ok}, ensure_ascii=False))


if __name__ == "__main__":
    main()
