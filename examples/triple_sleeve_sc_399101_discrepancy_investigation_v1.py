#!/usr/bin/env python3
"""399101 差异调查：解释重建多余代码、占位上市日与退市整理期首日。

只做事实核对，不回测、不写正式 PIT、不改 Qlib instruments。
Paper=NO，Live=NO。退市日与简称含退不得冒充退市整理期首日。
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import io

import pandas as pd
import pyarrow.parquet as pq

PACKAGE = "TripleSleeve_SC_399101_DISCREPANCY_INVESTIGATION_v1"
OUT = Path(__file__).resolve().parent / "factor_lab_output" / PACKAGE
EVIDENCE = OUT / "evidence"
PANEL_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet")
MEMBERS_PATH = Path(
    "/Users/900game/Desktop/ai/qlib/data/全市场指数-全量数据/"
    "index_parquet/index_components_parquet/index_members.parquet"
)
CNI_LATEST = Path(
    "/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/"
    "TripleSleeve_SC_PIT_DATA_QUALIFICATION_v1/evidence/cni_399101_cons_latest.csv"
)
FORWARD_ROOT = Path(
    "/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/"
    "EP_Shadow_Forward_Run_v1"
)
REQUEST_START, REQUEST_END = "2021-10-15", "2026-12-24"
PLACEHOLDER_LIST_DATE = "2999-12-31"
SME_MERGE_DAY = "2021-04-06"
MODULE_A = ["003041", "003042", "003043"]
MODULE_B = ["002257", "002525", "002710", "002720"]
UA = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json,text/plain,*/*",
    "Referer": "https://data.eastmoney.com/",
}


def _jsonable(value: Any) -> Any:
    """把 numpy / NaN / 时间戳收成 JSON 可写值。"""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, pd.Timestamp):
        return None if pd.isna(value) else str(value.date())
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            return str(value)
    return value


def write_json(name: str, payload: Any) -> None:
    """把研究结果写成 JSON。"""
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def tree_sha256(root: Path) -> Dict[str, Any]:
    """计算目录树哈希，用于核对 Forward 未被改写。"""
    files = sorted([p for p in root.rglob("*") if p.is_file()])
    digest = hashlib.sha256()
    for path in files:
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return {"n_files": len(files), "tree_sha256": digest.hexdigest()}


def http_get(url: str, timeout: int = 25, retries: int = 4) -> bytes:
    """拉取公开网页或公告接口；短暂断连时重试，不把失败当成无公告。"""
    last_exc: Optional[Exception] = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:
            last_exc = exc
            time.sleep(0.6 * (attempt + 1))
    raise last_exc  # type: ignore[misc]


def http_post(url: str, payload: Dict[str, str], timeout: int = 25) -> bytes:
    """以表单提交公告检索。"""
    body = urllib.parse.urlencode(payload).encode()
    headers = {
        **UA,
        "Content-Type": "application/x-www-form-urlencoded",
        "Origin": "http://www.cninfo.com.cn",
        "Referer": "http://www.cninfo.com.cn/",
    }
    req = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def original_sme_mask(code6: pd.Series) -> pd.Series:
    """原中小板代码段：002 与 003。代码段落在样本空间内不等于一定入选。"""
    c = code6.astype(str).str.zfill(6)
    return c.str.match(r"^00[23]\d{3}$")


def load_members() -> pd.DataFrame:
    """读取 399101 月度成分快照；只作观测对照。"""
    members = pd.read_parquet(MEMBERS_PATH)
    members = members[members["index_code"].astype(str).str.contains("399101")].copy()
    members["code6"] = members["code"].astype(str).str.replace(".SZ", "", regex=False).str[-6:]
    members["asof_date"] = pd.to_datetime(members["asof_date"])
    return members


def daily_span(codes: List[str]) -> Dict[str, Dict[str, Any]]:
    """从日线面板读取目标代码的首末交易日；没有行情即视为从未挂牌的本地证据。"""
    wanted = set(codes)
    rows: List[pd.DataFrame] = []
    daily_root = PANEL_ROOT / "daily"
    for year_dir in sorted(daily_root.glob("year=*")):
        for path in year_dir.glob("*.parquet"):
            table = pq.ParquetFile(path).read(columns=["code6", "日期"])
            frame = table.to_pandas()
            frame["code6"] = frame["code6"].astype(str).str.zfill(6)
            sub = frame[frame["code6"].isin(wanted)]
            if len(sub):
                rows.append(sub)
    out: Dict[str, Dict[str, Any]] = {
        code: {"n_daily": 0, "first": None, "last": None} for code in codes
    }
    if not rows:
        return out
    daily = pd.concat(rows, ignore_index=True)
    daily["日期"] = pd.to_datetime(daily["日期"])
    grouped = daily.groupby("code6")["日期"]
    for code, series in grouped:
        out[str(code)] = {
            "n_daily": int(series.shape[0]),
            "first": str(series.min().date()),
            "last": str(series.max().date()),
        }
    return out


def compact_text(text: str) -> str:
    """去掉公告换行和空格，避免日期或‘整理期’被拆行后无法识别。"""
    return re.sub(r"\s+", "", text or "")


def parse_cn_date(text: str) -> Optional[str]:
    """从公告正文提取 YYYY-MM-DD；允许年月日之间有空格。"""
    match = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)
    if not match:
        match = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", compact_text(text))
    if not match:
        return None
    year, month, day = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    return f"{year:04d}-{month:02d}-{day:02d}"


def extract_arrangement_start(text: str) -> Optional[str]:
    """只从整理期公告正文提取首日，不把公告发布日当成整理期首日。"""
    compact = compact_text(text)
    patterns = [
        r"进入退市整理期的起始日[为：:]*([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)",
        r"股票于([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)进入退市整理期",
        r"自([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)起进入退市整理期",
        r"([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)起进入退市整理期",
        r"将于([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)进入退市整理期",
        r"将于([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)起进入退市整理期",
    ]
    for pattern in patterns:
        match = re.search(pattern, compact)
        if match:
            return parse_cn_date(match.group(1))
    return None


def has_no_arrangement_period(text: str) -> bool:
    """识别交易类退市或主动终止上市的‘不设/不进入退市整理期’表述。"""
    compact = compact_text(text)
    return ("不设退市整理期" in compact) or ("不进入退市整理期" in compact)


def extract_delist_or_board_date(text: str) -> Optional[str]:
    """提取官方终止上市或摘牌日；仅用于无整理期情形的单独记录。"""
    compact = compact_text(text)
    patterns = [
        r"摘牌日期[：:]*([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)",
        r"于([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)起终止上市",
        r"自([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)起终止上市",
        r"股票将于([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)起终止上市",
        r"将于([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)终止上市并摘牌",
        r"将于([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)起终止上市并摘牌",
        r"于([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)终止上市并摘牌",
        r"股票将于([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)摘牌",
        r"于([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)摘牌",
        r"将在([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)被深圳证券交易所摘牌",
        r"将于([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)被深圳证券交易所摘牌",
        r"([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)被深圳证券交易所摘牌",
    ]
    for pattern in patterns:
        match = re.search(pattern, compact)
        if match:
            return parse_cn_date(match.group(1))
    return None


def eastmoney_announcements(code6: str, max_pages: int = 40) -> List[Dict[str, Any]]:
    """分页读取东方财富转载的上市公司公告标题。"""
    items: List[Dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        url = (
            "https://np-anotice-stock.eastmoney.com/api/security/ann"
            f"?sr=-1&page_size=50&page_index={page}&ann_type=A"
            f"&client_source=web&stock_list={code6}"
        )
        try:
            payload = json.loads(http_get(url))
        except Exception as exc:
            items.append({"error": f"list_fail:{type(exc).__name__}:{exc}"})
            break
        page_items = ((payload.get("data") or {}).get("list")) or []
        if not page_items:
            break
        items.extend(page_items)
        titles = " ".join(str(x.get("title") or "") for x in page_items)
        # 找到整理期或终止上市标题后仍继续翻页，避免只拿到更晚的摘牌公告
        if ("进入退市整理期交易的公告" in titles) or ("股票终止上市的公告" in titles) or (
            "终止上市并摘牌" in titles
        ):
            # 再多取一页，降低漏掉同周公告的概率
            if page < max_pages:
                try:
                    nxt = json.loads(
                        http_get(
                            "https://np-anotice-stock.eastmoney.com/api/security/ann"
                            f"?sr=-1&page_size=50&page_index={page+1}&ann_type=A"
                            f"&client_source=web&stock_list={code6}"
                        )
                    )
                    items.extend(((nxt.get("data") or {}).get("list")) or [])
                except Exception:
                    pass
            break
        time.sleep(0.12)
    return items


def pdf_text(data: bytes) -> str:
    """从公告 PDF 抽取文本；抽不出字时返回空串，不臆造日期。"""
    try:
        import fitz  # PyMuPDF，用于读取巨潮/东财公告 PDF
    except Exception:
        return ""
    doc = fitz.open(stream=data, filetype="pdf")
    return "\n".join(page.get_text() for page in doc)


def eastmoney_content(art_code: str) -> str:
    """读取公告正文；正文接口被断开时改下 PDF。"""
    url = (
        "https://np-cnotice-stock.eastmoney.com/api/content/ann"
        f"?art_code={art_code}&client_source=web&page_index=1"
    )
    try:
        payload = json.loads(http_get(url, retries=2))
        data = payload.get("data") or {}
        text = str(data.get("notice_content") or "")
        if text.strip():
            return text
    except Exception:
        pass
    pdf_url = f"https://pdf.dfcfw.com/pdf/H2_{art_code}_1.pdf"
    return pdf_text(http_get(pdf_url, retries=3))


def cninfo_pdf_text(adjunct_url: str) -> str:
    """下载巨潮公告 PDF 并抽取文本。"""
    url = "http://static.cninfo.com.cn/" + str(adjunct_url).lstrip("/")
    return pdf_text(http_get(url, retries=3))


def cninfo_org_map() -> Dict[str, str]:
    """读取巨潮深市代码到 orgId 的映射。"""
    raw = json.loads(http_get("http://www.cninfo.com.cn/new/data/szse_stock.json"))
    return {str(x["code"]).zfill(6): str(x["orgId"]) for x in raw.get("stockList") or []}


def cninfo_search(code6: str, org_id: str, keyword: str) -> List[Dict[str, Any]]:
    """在巨潮按代码和关键词检索公告标题。"""
    payload = {
        "stock": f"{code6},{org_id}",
        "searchkey": keyword,
        "pageNum": "1",
        "pageSize": "50",
        "column": "szse",
        "tabName": "fulltext",
        "plate": "sz",
        "seDate": "",
        "sortName": "",
        "sortType": "",
        "isHLtitle": "true",
    }
    data = json.loads(http_post("http://www.cninfo.com.cn/new/hisAnnouncement/query", payload))
    return data.get("announcements") or []


def pick_title(items: List[Dict[str, Any]], needles: List[str]) -> Optional[Dict[str, Any]]:
    """按标题关键词挑选最贴近整理期或终止上市的公告。"""
    ranked: List[Tuple[int, Dict[str, Any]]] = []
    for item in items:
        title = re.sub(r"<[^>]+>", "", str(item.get("title") or item.get("announcementTitle") or ""))
        score = 0
        for idx, needle in enumerate(needles):
            if needle in title:
                score = max(score, 100 - idx)
        # 风险提示、可能终止、停牌过渡公告不能压过正式整理期/摘牌公告
        if any(bad in title for bad in ["风险提示", "可能被终止", "连续停牌直至", "暂缓"]):
            score -= 40
        if score:
            ranked.append((score, item))
    if not ranked:
        return None
    ranked.sort(key=lambda x: x[0], reverse=True)
    return ranked[0][1]


def investigate_module_a(master: pd.DataFrame, members: pd.DataFrame, daily: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """核对三只合并后首批主板新股是否属于 399101 原中小板样本空间。"""
    cni = pd.read_csv(CNI_LATEST)
    cni_codes = set(cni.iloc[:, 1].astype(str).str.zfill(6))
    member_codes = set(members["code6"])
    rows = []
    for code in MODULE_A + ["003040", "003816"]:
        rec = master[master["code6"] == code]
        info = rec.iloc[0].to_dict() if len(rec) else {}
        asofs = members.loc[members["code6"] == code, "asof_date"]
        rows.append(
            {
                "code6": code,
                "name": info.get("证券简称"),
                "list_date": str(info.get("上市日")) if info else None,
                "status": info.get("上市状态"),
                "board_local": info.get("板块"),
                "in_any_399101_snapshot": bool(len(asofs)),
                "n_snapshot_asof": int(asofs.nunique()) if len(asofs) else 0,
                "first_snapshot": str(asofs.min().date()) if len(asofs) else None,
                "last_snapshot": str(asofs.max().date()) if len(asofs) else None,
                "in_cni_latest": code in cni_codes,
                "daily": daily.get(code),
                "listed_on_or_after_merge": str(info.get("上市日")) >= SME_MERGE_DAY if info else None,
            }
        )
    extras_never_in_index = all(not row["in_any_399101_snapshot"] for row in rows if row["code6"] in MODULE_A)
    extras_listed_on_merge = all(row["list_date"] == SME_MERGE_DAY for row in rows if row["code6"] in MODULE_A)
    control_in_index = all(
        row["in_any_399101_snapshot"] and row["in_cni_latest"]
        for row in rows
        if row["code6"] in {"003040", "003816"}
    )
    explained = extras_never_in_index and extras_listed_on_merge and control_in_index
    frame = pd.DataFrame(rows)
    frame.to_csv(OUT / "module_a_003.csv", index=False)
    return {
        "rows": rows,
        "n_member_003": int(members.loc[members["code6"].str.startswith("003"), "code6"].nunique()),
        "explained": explained,
        "note": "合并日及之后新上市的深市主板股票不属于原中小板样本空间；代码段落在 003 不等于入选 399101",
    }


def investigate_module_b(master: pd.DataFrame, members: pd.DataFrame, daily: Dict[str, Dict[str, Any]], mapping_codes: set) -> Dict[str, Any]:
    """核对四只占位上市日证券是否从未挂牌，禁止把 2999-12-31 写成真实上市日。"""
    member_codes = set(members["code6"])
    # 公开可追溯结论：只记录已检索到的公告事实，缺终止文件的保持 PARTIAL
    official = {
        "002257": {
            "name": "立立电子",
            "event": "证监会 2009-04-03 撤销 IPO 核准，未挂牌上市",
            "official_level": "cancelled_before_listing",
        },
        "002525": {
            "name": "胜景山河",
            "event": "证监会 2011-04-08 撤销 IPO 核准，深交所撤销上市决定，未挂牌上市",
            "official_level": "cancelled_before_listing",
        },
        "002710": {
            "name": "慈铭体检",
            "event": "2014-01-13 暂缓发行后未独立挂牌；终止发行正式文件本包未取到",
            "official_level": "suspended_ipo_never_listed_local",
        },
        "002720": {
            "name": "宏良股份",
            "event": "2014-01-18 暂缓发行后未挂牌；终止发行正式文件本包未取到",
            "official_level": "suspended_ipo_never_listed_local",
        },
    }
    rows = []
    for code in MODULE_B:
        rec = master[master["code6"] == code]
        info = rec.iloc[0].to_dict() if len(rec) else {}
        list_raw = str(info.get("上市日"))
        row = {
            "code6": code,
            "name": info.get("证券简称"),
            "status": info.get("上市状态"),
            "list_date_raw": list_raw,
            "placeholder": list_raw.startswith(PLACEHOLDER_LIST_DATE),
            "in_code_mapping": code in mapping_codes,
            "n_daily": daily.get(code, {}).get("n_daily", 0),
            "in_any_399101_snapshot": code in member_codes,
            "never_listed_local": daily.get(code, {}).get("n_daily", 0) == 0 and code not in mapping_codes,
            **official[code],
        }
        rows.append(row)
    frame = pd.DataFrame(rows)
    frame.to_csv(OUT / "module_b_placeholder.csv", index=False)
    all_never_listed = all(r["never_listed_local"] and (not r["in_any_399101_snapshot"]) and r["placeholder"] for r in rows)
    official_complete = all(r["official_level"] == "cancelled_before_listing" for r in rows)
    if all_never_listed and official_complete:
        status = "PASS"
    elif all_never_listed:
        status = "PARTIAL"
    else:
        status = "FAIL"
    return {"rows": rows, "status": status, "placeholder_not_filled": True}


def last_member_and_tui(code: str, members: pd.DataFrame, names: pd.DataFrame) -> Dict[str, Any]:
    """记录快照最后出现日与简称含退日期，仅作诊断，不升格为官方整理期首日。"""
    asofs = members.loc[members["code6"] == code, "asof_date"]
    name_rows = names[names["code6"] == code].copy()
    tui_dates = []
    if len(name_rows):
        name_rows["变更日期"] = pd.to_datetime(name_rows["变更日期"], errors="coerce")
        hit = name_rows[name_rows["证券简称"].astype(str).str.contains("退", na=False)]
        tui_dates = [str(x.date()) for x in hit["变更日期"].dropna().sort_values()]
    return {
        "last_snapshot": str(asofs.max().date()) if len(asofs) else None,
        "first_snapshot": str(asofs.min().date()) if len(asofs) else None,
        "n_snapshot_asof": int(asofs.nunique()) if len(asofs) else 0,
        "tui_name_dates": tui_dates,
        "first_tui_name_date": tui_dates[0] if tui_dates else None,
    }


def investigate_one_delist(code: str, org_map: Dict[str, str]) -> Dict[str, Any]:
    """为单只退市股查找官方整理期首日；找不到就标不可验证。"""
    result: Dict[str, Any] = {
        "code6": code,
        "arrangement_start": None,
        "no_arrangement_period": False,
        "official_exit_date": None,
        "source": None,
        "title": None,
        "art_code": None,
        "cninfo_title": None,
        "cninfo_url": None,
        "status": "UNVERIFIABLE",
        "error": None,
    }
    texts: List[str] = []
    items: List[Dict[str, Any]] = []
    try:
        items = eastmoney_announcements(code)
        if items and items[0].get("error"):
            result["error"] = items[0]["error"]
            items = []
    except Exception as exc:
        result["error"] = f"list_fail:{type(exc).__name__}:{exc}"
        items = []
    needles = [
        "进入退市整理期交易的公告",
        "进入退市整理期交易的第一次风险提示公告",
        "股票终止上市的公告",
        "终止上市并摘牌",
        "不进入退市整理期",
        "不设退市整理期",
    ]
    chosen = pick_title(items, needles) if items else None
    if chosen and chosen.get("art_code"):
        try:
            em_text = eastmoney_content(str(chosen["art_code"]))
            if em_text.strip():
                texts.append(em_text)
                result["source"] = "eastmoney_notice"
                result["title"] = chosen.get("title")
                result["art_code"] = chosen.get("art_code")
                result["notice_date"] = chosen.get("notice_date")
        except Exception as exc:
            result["error"] = f"content_fail:{type(exc).__name__}:{exc}"
    extra_needles = ["终止上市并摘牌的公告", "关于公司股票终止上市并摘牌", "股票终止上市的公告"]
    for needle in extra_needles:
        extra = pick_title(items, [needle]) if items else None
        if extra and extra.get("art_code") and extra.get("art_code") != result.get("art_code"):
            try:
                extra_text = eastmoney_content(str(extra["art_code"]))
                if extra_text.strip():
                    texts.append(extra_text)
                    result.setdefault("extra_titles", []).append(extra.get("title"))
            except Exception as exc:
                result["extra_error"] = f"{type(exc).__name__}:{exc}"
    org_id = org_map.get(code)
    if org_id:
        try:
            cn_hits: List[Dict[str, Any]] = []
            for keyword in ["退市整理期", "终止上市", "摘牌"]:
                cn_hits.extend(cninfo_search(code, org_id, keyword))
                time.sleep(0.12)
            # 去重
            seen = set()
            uniq = []
            for hit in cn_hits:
                key = hit.get("adjunctUrl") or hit.get("announcementTitle")
                if key in seen:
                    continue
                seen.add(key)
                uniq.append(hit)
            cn_pick = pick_title(
                uniq,
                ["进入退市整理期交易的公告", "终止上市的公告", "终止上市并摘牌", "摘牌", "终止上市"],
            )
            if cn_pick:
                result["cninfo_title"] = cn_pick.get("announcementTitle")
                adjunct = cn_pick.get("adjunctUrl")
                if adjunct:
                    result["cninfo_url"] = "http://static.cninfo.com.cn/" + str(adjunct).lstrip("/")
                    cn_text = cninfo_pdf_text(str(adjunct))
                    if cn_text.strip():
                        texts.append(cn_text)
                        result["source"] = "cninfo_pdf"
            # 无整理期时再取摘牌公告
            board_pick = pick_title(uniq, ["终止上市并摘牌", "终止上市暨摘牌", "股票摘牌", "摘牌的公告"])
            if board_pick and board_pick.get("adjunctUrl"):
                board_text = cninfo_pdf_text(str(board_pick.get("adjunctUrl")))
                if board_text.strip():
                    texts.append(board_text)
                    (EVIDENCE / f"{code}_board_excerpt.txt").write_text(board_text[:4000], encoding="utf-8")
                    result["board_title"] = board_pick.get("announcementTitle")
            # 吸收合并等情形的‘不进入退市整理期’可能只出现在前期提示公告
            if not any(has_no_arrangement_period(t) or extract_arrangement_start(t) for t in texts):
                for hit in uniq:
                    title = re.sub(r"<[^>]+>", "", str(hit.get("announcementTitle") or ""))
                    if any(k in title for k in ["不进入退市整理期", "换股实施", "受理公司股票终止上市", "可能被终止上市"]):
                        extra_text = cninfo_pdf_text(str(hit.get("adjunctUrl")))
                        if extra_text.strip():
                            texts.append(extra_text)
                            if has_no_arrangement_period(extra_text):
                                break
        except Exception as exc:
            result["cninfo_error"] = f"{type(exc).__name__}:{exc}"
    # 若本轮网络失败，回退到已落盘摘录，避免把已核对公告冲掉
    excerpt_path = EVIDENCE / f"{code}_notice_excerpt.txt"
    if (not texts) and excerpt_path.exists():
        texts.append(excerpt_path.read_text(encoding="utf-8"))
        result["source"] = result.get("source") or "cached_excerpt"
    text = "\n".join(texts)
    if text:
        excerpt_path = EVIDENCE / f"{code}_notice_excerpt.txt"
        excerpt_path.write_text(text[:4000], encoding="utf-8")
        start = extract_arrangement_start(text)
        if start:
            result["arrangement_start"] = start
            result["status"] = "OFFICIAL_ARRANGEMENT_START"
        elif has_no_arrangement_period(text):
            result["no_arrangement_period"] = True
            result["official_exit_date"] = extract_delist_or_board_date(text)
            # 决定公告若只写“十五个交易日内摘牌”，继续找摘牌公告，不把退市日填进去
            if not result["official_exit_date"]:
                board = pick_title(items, ["终止上市并摘牌", "股票摘牌", "终止上市暨摘牌"])
                if board and board.get("art_code"):
                    try:
                        board_text = eastmoney_content(str(board["art_code"]))
                        (EVIDENCE / f"{code}_board_excerpt.txt").write_text(
                            board_text[:4000], encoding="utf-8"
                        )
                        result["board_title"] = board.get("title")
                        result["official_exit_date"] = extract_delist_or_board_date(board_text)
                    except Exception as exc:
                        result["board_error"] = f"{type(exc).__name__}:{exc}"
            if result["official_exit_date"]:
                result["status"] = "NO_ARRANGEMENT_OFFICIAL_EXIT"
            else:
                result["status"] = "NO_ARRANGEMENT_EXIT_DATE_UNVERIFIABLE"
        else:
            result["status"] = "ANNOUNCEMENT_FOUND_DATE_UNPARSED"
    return result


def investigate_module_c(
    master: pd.DataFrame, members: pd.DataFrame, names: pd.DataFrame
) -> Dict[str, Any]:
    """逐只查找 54 只已退市原中小板的官方整理期首日。"""
    delisted = master[original_sme_mask(master["code6"]) & master["退市日"].notna()].copy()
    delisted = delisted.sort_values(["退市日", "code6"])
    org_map = {}
    try:
        org_map = cninfo_org_map()
        (EVIDENCE / "cninfo_org_map_n.txt").write_text(str(len(org_map)), encoding="utf-8")
    except Exception as exc:
        (EVIDENCE / "cninfo_org_map_error.txt").write_text(str(exc), encoding="utf-8")
    rows = []
    for rec in delisted.itertuples(index=False):
        code = str(rec.code6).zfill(6)
        found = investigate_one_delist(code, org_map)
        diag = last_member_and_tui(code, members, names)
        row = {
            "code6": code,
            "name": rec.证券简称,
            "list_date": str(rec.上市日),
            "delist_date": str(rec.退市日),
            **diag,
            **found,
            "tui_equals_arrangement": (
                found.get("arrangement_start") is not None
                and diag.get("first_tui_name_date") == found.get("arrangement_start")
            ),
            "delist_equals_arrangement": found.get("arrangement_start") == str(rec.退市日),
        }
        rows.append(row)
        time.sleep(0.15)
        print(f"C {code} {row['status']} start={row.get('arrangement_start')} exit={row.get('official_exit_date')}", flush=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(OUT / "module_c_delist.csv", index=False)
    n = len(rows)
    n_official = sum(r["status"] == "OFFICIAL_ARRANGEMENT_START" for r in rows)
    n_no_arr = sum(r["status"] == "NO_ARRANGEMENT_OFFICIAL_EXIT" for r in rows)
    n_ok = n_official + n_no_arr
    status = "PASS" if n_ok == n and n == 54 else "FAIL"
    return {
        "n_delisted_sme": n,
        "n_official_arrangement_start": n_official,
        "n_no_arrangement_official_exit": n_no_arr,
        "n_resolved": n_ok,
        "coverage": (n_ok / n) if n else 0.0,
        "status": status,
        "rows": rows,
        "note": "退市日与简称含退只保留为诊断列，不填补官方日期",
    }


def write_report(payload: Dict[str, Any], gate: Dict[str, Any]) -> None:
    """写出中文调查报告。"""
    a = payload["module_a"]
    b = payload["module_b"]
    c = payload["module_c"]
    lines = [
        f"# {PACKAGE}",
        "",
        "Paper=NO，Live=NO。只做差异调查，不回测，不写正式 PIT。Forward 未改："
        + str(gate["forward_untouched"])
        + "。",
        "",
        "## 冻结规格摘要",
        "- 目标：解释规则重建与 399101 快照的三类已知差异",
        "- 不重跑资格审计，不重跑规则重建，不开小市值回测",
        "- 快照只作观测对照，禁止 last-asof 前向填充",
        f"- 请求区间：{REQUEST_START} ~ {REQUEST_END}",
        "",
        "## A. 003041 / 003042 / 003043",
        f"- 解释成立：{a['explained']}",
        f"- 399101 历史快照中的 003 只数：{a['n_member_003']}",
        f"- 说明：{a['note']}",
    ]
    for row in a["rows"]:
        lines.append(
            f"- {row['code6']} {row['name']} 上市日 {row['list_date']}；"
            f"进入任一快照={row['in_any_399101_snapshot']}；国证最新快照={row['in_cni_latest']}"
        )
    lines += [
        "",
        "## B. 四只占位上市日证券",
        f"- 模块结论：{b['status']}",
        "- 占位日未填成真实上市日：True",
    ]
    for row in b["rows"]:
        lines.append(
            f"- {row['code6']} {row['name']} 主数据上市日 {row['list_date_raw']}；"
            f"日线行数 {row['n_daily']}；进入 399101={row['in_any_399101_snapshot']}；{row['event']}"
        )
    lines += [
        "",
        "## C. 54 只已退市原中小板",
        f"- 官方整理期首日：{c['n_official_arrangement_start']} / {c['n_delisted_sme']}",
        f"- 官方确认无整理期且有终止/摘牌日：{c['n_no_arrangement_official_exit']}",
        f"- 已分辨：{c['n_resolved']} / {c['n_delisted_sme']}；覆盖率 {c['coverage']:.4f}",
        f"- 模块结论：{c['status']}",
        "- 未分辨代码："
        + ",".join(r["code6"] for r in c["rows"] if r["status"] not in {"OFFICIAL_ARRANGEMENT_START", "NO_ARRANGEMENT_OFFICIAL_EXIT"}),
        "",
        "## 裁决",
        f"- module_a_003: {gate['module_a_003']}",
        f"- module_b_placeholder: {gate['module_b_placeholder']}",
        f"- module_c_delist_official: {gate['module_c_delist_official']}",
        f"- pit_399101: {gate['pit_399101']}",
        f"- reconstruction_authorized: {gate['reconstruction_authorized']}",
        f"- smallcap_backtest: {gate['smallcap_backtest']}",
        f"- verdict: {gate['verdict']}",
        "- 不授权 Paper/Live",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    """执行冻结后的差异调查并落盘 Gate。"""
    OUT.mkdir(parents=True, exist_ok=True)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    forward_before = tree_sha256(FORWARD_ROOT)
    write_json("forward_hash_before.json", forward_before)

    master = pd.read_parquet(PANEL_ROOT / "security" / "security_master.parquet")
    master["code6"] = master["code6"].astype(str).str.zfill(6)
    names = pd.read_parquet(PANEL_ROOT / "security_events" / "name_changes.parquet")
    names["code6"] = names["code6"].astype(str).str.zfill(6)
    mapping = pd.read_parquet(PANEL_ROOT / "metadata" / "code_mapping.parquet")
    mapping_codes = set(mapping["code6"].astype(str).str.zfill(6))
    members = load_members()
    daily = daily_span(MODULE_A + MODULE_B + ["003040", "003816"])

    module_a = investigate_module_a(master, members, daily)
    module_b = investigate_module_b(master, members, daily, mapping_codes)
    module_c = investigate_module_c(master, members, names)

    forward_after = tree_sha256(FORWARD_ROOT)
    write_json("forward_hash_after.json", forward_after)
    forward_untouched = forward_before == forward_after

    gate = {
        "package": PACKAGE,
        "module_a_003": "PASS" if module_a["explained"] else "FAIL",
        "module_b_placeholder": module_b["status"],
        "module_c_delist_official": module_c["status"],
        "pit_399101": "FAIL",
        "reconstruction_authorized": False,
        "smallcap_backtest": "NOT_AUTHORIZED",
        "forward_untouched": forward_untouched,
        "paper": "NO",
        "live": "NO",
        "notes": [
            "本包只做差异调查，不重跑规则重建，不回测",
            "月度快照不得前向填成日频 PIT",
            "退市日与简称含退不得冒充退市整理期首日",
            "占位上市日不得填成真实上市日",
        ],
    }
    # 调查包即使解释了部分差异，也不能把 399101 升格为 PIT
    core_fail = any(
        gate[k] != "PASS" for k in ["module_a_003", "module_b_placeholder", "module_c_delist_official"]
    )
    gate["verdict"] = "FAIL" if core_fail or gate["pit_399101"] != "PASS" else "PASS"

    payload = {
        "request_start": REQUEST_START,
        "request_end": REQUEST_END,
        "sme_merge_day": SME_MERGE_DAY,
        "module_a": module_a,
        "module_b": {k: v for k, v in module_b.items() if k != "rows"} | {"n": len(module_b["rows"])},
        "module_c": {k: v for k, v in module_c.items() if k != "rows"}
        | {
            "unresolved": [
                r["code6"]
                for r in module_c["rows"]
                if r["status"] not in {"OFFICIAL_ARRANGEMENT_START", "NO_ARRANGEMENT_OFFICIAL_EXIT"}
            ]
        },
        "forward_before": forward_before,
        "forward_after": forward_after,
    }
    write_json("discrepancy_investigation.json", payload)
    write_json("gate.json", gate)
    write_report({"module_a": module_a, "module_b": module_b, "module_c": module_c}, gate)
    print(json.dumps(gate, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
