#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
四源公告事件流只读探测（Source Identity Readiness）。

用途：核验巨潮 / 上交所 / 深交所 / 北交所的列表接口可达性、响应结构线索与原文 URL 迹象。
硬约束：
- 禁止写入生产公告账本 / 对象存储
- 禁止 Shadow / 生产采集入库
- 可达性 ≠ 生产可用性；未证实能力标 UNVERIFIED
"""

from __future__ import annotations

import hashlib
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

# 输出目录（本包）
OUT_DIR = Path(__file__).resolve().parent
EVIDENCE_DIR = OUT_DIR / "evidence"
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

# 只读探测：短超时、小采样，避免滥用
TIMEOUT_SEC = 20
SAMPLE_BYTES = 8192
USER_AGENT = (
    "Mozilla/5.0 (compatible; EQ-ReadinessProbe/1.0; research-read-only; "
    "+https://localhost/no-production-ingest)"
)

# 关闭证书校验失败时的硬崩（部分交易所 CDN 偶发）；探测仍记录异常
SSL_CTX = ssl.create_default_context()


def _utc_now() -> str:
    """返回 UTC ISO8601 时间戳。"""
    return datetime.now(timezone.utc).isoformat()


def _sha256_bytes(data: bytes) -> str:
    """计算字节 SHA256 hex。"""
    return hashlib.sha256(data).hexdigest()


def _http_request(
    url: str,
    *,
    method: str = "GET",
    data: Optional[bytes] = None,
    headers: Optional[Dict[str, str]] = None,
    probe_id: str,
    source: str,
) -> Dict[str, Any]:
    """
    执行单次只读 HTTP 请求并返回结构化证据。

    不落盘原文全文；仅采样前 SAMPLE_BYTES 与 hash。
    """
    hdrs = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    started = time.perf_counter()
    result: Dict[str, Any] = {
        "id": probe_id,
        "source": source,
        "url": url,
        "method": method,
        "probed_at_utc": _utc_now(),
        "mode": "READ_ONLY_EVENT_STREAM_PROBE",
        "production_ingest": False,
        "shadow_ingest": False,
        "ok": False,
    }
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEC, context=SSL_CTX) as resp:
            body = resp.read(SAMPLE_BYTES)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            result.update(
                {
                    "ok": True,
                    "http_status": getattr(resp, "status", None) or resp.getcode(),
                    "final_url": resp.geturl(),
                    "content_type": resp.headers.get("Content-Type"),
                    "bytes_sampled": len(body),
                    "body_sha256_sample": _sha256_bytes(body),
                    "elapsed_ms": elapsed_ms,
                    "body_preview_utf8": _safe_preview(body),
                }
            )
            # 尝试解析 JSON 结构线索（不完整 JSON 允许失败）
            ctype = (result.get("content_type") or "").lower()
            if "json" in ctype or body[:1] in (b"{", b"["):
                try:
                    text = body.decode("utf-8", errors="replace")
                    # 采样可能截断；仅在完整可解析时提取
                    parsed = json.loads(text)
                    result["json_parse"] = "OK_FULL_SAMPLE"
                    result["json_structure_hints"] = _json_hints(parsed)
                except json.JSONDecodeError:
                    result["json_parse"] = "TRUNCATED_OR_INVALID"
                    # 从截断文本中用正则提取字段名线索
                    result["json_field_name_hints"] = _regex_field_hints(
                        body.decode("utf-8", errors="replace")
                    )
    except urllib.error.HTTPError as e:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        err_body = b""
        try:
            err_body = e.read(SAMPLE_BYTES)
        except Exception:
            pass
        result.update(
            {
                "ok": False,
                "http_status": e.code,
                "error_type": "HTTPError",
                "error": f"HTTP Error {e.code}: {e.reason}",
                "elapsed_ms": elapsed_ms,
                "error_body_sha256_sample": _sha256_bytes(err_body) if err_body else None,
                "error_body_preview_utf8": _safe_preview(err_body) if err_body else None,
            }
        )
    except Exception as e:  # noqa: BLE001 — 探测需记录任意网络/SSL 失败
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        result.update(
            {
                "ok": False,
                "error_type": type(e).__name__,
                "error": str(e),
                "elapsed_ms": elapsed_ms,
            }
        )
    return result


def _safe_preview(body: bytes, limit: int = 400) -> str:
    """安全截取 UTF-8 预览，去掉控制字符。"""
    text = body.decode("utf-8", errors="replace")[:limit]
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)


def _json_hints(obj: Any, max_keys: int = 40) -> Dict[str, Any]:
    """从已解析 JSON 提取顶层/嵌套键名与列表长度线索。"""
    hints: Dict[str, Any] = {"top_type": type(obj).__name__}
    if isinstance(obj, dict):
        keys = list(obj.keys())[:max_keys]
        hints["top_keys"] = keys
        # 常见巨潮/交易所字段
        for k in ("announcements", "data", "result", "list", "rows", "total", "code", "msg"):
            if k in obj:
                v = obj[k]
                if isinstance(v, list):
                    hints[f"{k}_len"] = len(v)
                    if v and isinstance(v[0], dict):
                        hints[f"{k}_item0_keys"] = list(v[0].keys())[:max_keys]
                elif isinstance(v, dict):
                    hints[f"{k}_keys"] = list(v.keys())[:max_keys]
                else:
                    hints[f"{k}_type"] = type(v).__name__
                    hints[f"{k}_repr"] = repr(v)[:120]
    elif isinstance(obj, list):
        hints["list_len"] = len(obj)
        if obj and isinstance(obj[0], dict):
            hints["item0_keys"] = list(obj[0].keys())[:max_keys]
    return hints


def _regex_field_hints(text: str) -> List[str]:
    """从可能截断的 JSON 文本中用正则抓字段名线索。"""
    found = sorted(set(re.findall(r'"([A-Za-z_][A-Za-z0-9_]{1,40})"\s*:', text)))
    return found[:60]


def _html_hints(preview: str) -> Dict[str, Any]:
    """从 HTML 采样中提取 API/附件线索（非完整爬取）。"""
    hints: Dict[str, Any] = {}
    api_urls = re.findall(r'https?://[^"\'\s<>]+(?:api|query|list|announcement)[^"\'\s<>]*', preview, re.I)
    pdf_urls = re.findall(r'https?://[^"\'\s<>]+\.pdf[^"\'\s<>]*', preview, re.I)
    relative_apis = re.findall(r'["\'](/[^"\']*(?:query|list|announcement|disclosure)[^"\']*)["\']', preview, re.I)
    # 中文类别关键词出现情况（仅线索，非码表）
    keywords = ["定期报告", "业绩预告", "业绩快报", "更正", "补充", "撤回", "修订", "首发"]
    keyword_hits = [k for k in keywords if k in preview]
    hints["api_url_samples"] = api_urls[:10]
    hints["pdf_url_samples"] = pdf_urls[:10]
    hints["relative_path_samples"] = relative_apis[:15]
    hints["keyword_hits"] = keyword_hits
    return hints


def probe_cninfo() -> List[Dict[str, Any]]:
    """巨潮：首页 + hisAnnouncement/query POST（只读列表探测，不入库）。"""
    results: List[Dict[str, Any]] = []
    results.append(
        _http_request(
            "https://www.cninfo.com.cn/new/index",
            probe_id="CNINFO_HOME",
            source="CNINFO",
        )
    )
    # HEAD 上次失败；本轮改试最小 POST（常见公开查询契约）
    form = urllib.parse.urlencode(
        {
            "pageNum": "1",
            "pageSize": "1",
            "column": "szse",
            "tabName": "fulltext",
            "plate": "",
            "stock": "",
            "searchkey": "",
            "secid": "",
            "category": "category_ndbg_szsh;",  # 年报类别线索；仅为探测
            "trade": "",
            "seDate": "",
            "sortName": "",
            "sortType": "",
            "isHLtitle": "true",
        }
    ).encode("utf-8")
    post = _http_request(
        "https://www.cninfo.com.cn/new/hisAnnouncement/query",
        method="POST",
        data=form,
        headers={
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Referer": "https://www.cninfo.com.cn/new/commonUrl?url=disclosure/list/notice",
            "X-Requested-With": "XMLHttpRequest",
        },
        probe_id="CNINFO_HIS_ANNOUNCEMENT_QUERY_POST",
        source="CNINFO",
    )
    results.append(post)

    # 类别查询接口（若存在）— 失败则 UNVERIFIED
    results.append(
        _http_request(
            "https://www.cninfo.com.cn/new/data/szse_stock.json",
            probe_id="CNINFO_SZSE_STOCK_JSON",
            source="CNINFO",
        )
    )
    results.append(
        _http_request(
            "https://www.cninfo.com.cn/new/js/app/disclosure/listed/noticeSearch.js",
            probe_id="CNINFO_NOTICE_SEARCH_JS",
            source="CNINFO",
        )
    )
    return results


def probe_sse() -> List[Dict[str, Any]]:
    """上交所：披露页 + 常见公开 query 路径探测。"""
    results: List[Dict[str, Any]] = []
    results.append(
        _http_request(
            "https://www.sse.com.cn/",
            probe_id="SSE_HOME",
            source="SSE",
        )
    )
    results.append(
        _http_request(
            "https://www.sse.com.cn/disclosure/listedinfo/announcement/",
            probe_id="SSE_DISCLOSURE_PAGE",
            source="SSE",
        )
    )
    # 上交所常见 disclosure JSON（只读；参数极小）
    # 注意：URL/参数可能变更 → 失败仅记证据，不伪造成功
    today = datetime.now().strftime("%Y-%m-%d")
    sse_query = (
        "https://query.sse.com.cn/security/stock/queryCompanyBulletinNew.do"
        f"?jsonCallBack=jsonpCallback&isPagination=true&pageHelp.pageSize=1"
        f"&pageHelp.pageNo=1&pageHelp.beginPage=1&pageHelp.endPage=1"
        f"&productId=&securityCode=&reportType2=&reportType=ALL"
        f"&beginDate={today}&endDate={today}&_={int(time.time()*1000)}"
    )
    results.append(
        _http_request(
            sse_query,
            headers={"Referer": "https://www.sse.com.cn/"},
            probe_id="SSE_QUERY_COMPANY_BULLETIN",
            source="SSE",
        )
    )
    results.append(
        _http_request(
            "https://www.sse.com.cn/disclosure/listedinfo/announcement/c/searchindex.shtml",
            probe_id="SSE_SEARCHINDEX_SHTML",
            source="SSE",
        )
    )
    return results


def probe_szse() -> List[Dict[str, Any]]:
    """深交所：披露页 + 公开 disclosure API 探测。"""
    results: List[Dict[str, Any]] = []
    results.append(
        _http_request(
            "https://www.szse.cn/",
            probe_id="SZSE_HOME",
            source="SZSE",
        )
    )
    results.append(
        _http_request(
            "https://www.szse.cn/disclosure/listed/notice/index.html",
            probe_id="SZSE_DISCLOSURE_PAGE",
            source="SZSE",
        )
    )
    # 深交所常见列表接口（POST JSON）；失败则记录
    payload = json.dumps(
        {
            "seDate": ["", ""],
            "channelCode": ["listedNotice_disc"],
            "pageSize": 1,
            "pageNum": 1,
        }
    ).encode("utf-8")
    results.append(
        _http_request(
            "https://www.szse.cn/api/disc/announcement/annList",
            method="POST",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Referer": "https://www.szse.cn/disclosure/listed/notice/index.html",
            },
            probe_id="SZSE_ANN_LIST_API",
            source="SZSE",
        )
    )
    results.append(
        _http_request(
            "https://www.szse.cn/api/report/ShowReport/data"
            "?SHOWTYPE=JSON&CATALOGID=main_disc&TABKEY=tab1&PAGENO=1&PAGESIZE=1",
            probe_id="SZSE_SHOWREPORT_MAIN_DISC",
            source="SZSE",
        )
    )
    return results


def probe_bse() -> List[Dict[str, Any]]:
    """北交所：披露页 + 可能的公开接口探测。"""
    results: List[Dict[str, Any]] = []
    results.append(
        _http_request(
            "https://www.bse.cn/",
            probe_id="BSE_HOME",
            source="BSE",
        )
    )
    results.append(
        _http_request(
            "https://www.bse.cn/disclosure/announcement.html",
            probe_id="BSE_DISCLOSURE_PAGE",
            source="BSE",
        )
    )
    # 北交所公开 disclosure 接口候选（可能变更）
    results.append(
        _http_request(
            "https://www.bse.cn/info/announcement/index/announcement/announcement_list.html",
            probe_id="BSE_ANNOUNCEMENT_LIST_HTML",
            source="BSE",
        )
    )
    # 常见网关风格路径（失败=UNVERIFIED）
    results.append(
        _http_request(
            "https://www.bse.cn/nq/listedcompany.html",
            probe_id="BSE_LISTED_COMPANY_PAGE",
            source="BSE",
        )
    )
    return results


def enrich_html_hints(results: List[Dict[str, Any]]) -> None:
    """对 HTML 成功响附加结构线索。"""
    for r in results:
        ctype = (r.get("content_type") or "").lower()
        preview = r.get("body_preview_utf8") or ""
        if r.get("ok") and ("html" in ctype or "<html" in preview.lower() or "<!doctype" in preview.lower()):
            r["html_structure_hints"] = _html_hints(preview)


def assess_source(source: str, results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    按源汇总能力评估。

    取值：PASS / PARTIAL / FAIL / UNVERIFIED
    原则：可达 ≠ 事件流就绪。
    """
    by_id = {r["id"]: r for r in results if r.get("source") == source}
    home_ok = any(r.get("ok") for r in results if r.get("source") == source and "HOME" in r.get("id", ""))
    page_ok = any(
        r.get("ok")
        for r in results
        if r.get("source") == source and ("DISCLOSURE" in r.get("id", "") or "PAGE" in r.get("id", ""))
    )
    # 结构化列表接口：HTTP 成功且有 JSON/字段线索
    list_api_hits = []
    for r in results:
        if r.get("source") != source or not r.get("ok"):
            continue
        if r.get("json_parse") in ("OK_FULL_SAMPLE",) or r.get("json_field_name_hints") or r.get("json_structure_hints"):
            list_api_hits.append(r["id"])
        # JSONP / 非标准也可能算 PARTIAL
        preview = r.get("body_preview_utf8") or ""
        if "announcement" in preview.lower() or "公告" in preview:
            if "QUERY" in r["id"] or "API" in r["id"] or "ANN" in r["id"]:
                list_api_hits.append(r["id"])

    list_api_hits = sorted(set(list_api_hits))
    raw_file_hint = False
    for r in results:
        if r.get("source") != source:
            continue
        hints = r.get("html_structure_hints") or {}
        jhints = r.get("json_structure_hints") or {}
        fields = (r.get("json_field_name_hints") or []) + list(jhints.get("announcements_item0_keys", []) or [])
        fields += list(jhints.get("data_item0_keys", []) or [])
        blob = " ".join(fields).lower()
        if hints.get("pdf_url_samples") or "adjuncturl" in blob or "pdf" in blob or "attach" in blob:
            raw_file_hint = True

    type_coverage = "UNVERIFIED"
    # 仅当响应明确出现类别字段名时升为 PARTIAL
    for r in results:
        if r.get("source") != source or not r.get("ok"):
            continue
        fields = set(r.get("json_field_name_hints") or [])
        jh = r.get("json_structure_hints") or {}
        for k in ("announcements_item0_keys", "data_item0_keys", "item0_keys", "list_item0_keys"):
            fields.update(jh.get(k) or [])
        type_keys = {"category", "category_code", "secType", "announcementType", "bulletin_type", "reportType"}
        if fields & type_keys or any("category" in f.lower() or "type" in f.lower() for f in fields):
            type_coverage = "PARTIAL"
            break
        html_kw = (r.get("html_structure_hints") or {}).get("keyword_hits") or []
        if html_kw:
            type_coverage = "PARTIAL"

    event_stream = "UNVERIFIED"
    if list_api_hits:
        event_stream = "PARTIAL"  # 有列表响应线索，但仍非生产可用性
    elif home_ok or page_ok:
        event_stream = "FAIL"  # 页可达但无证实事件流接口
        # 用 FAIL 表示「本轮未证实事件流」；文档会说明 ≠ 永久不可用

    return {
        "source": source,
        "reachability": "PASS" if (home_ok or page_ok) else "FAIL",
        "list_or_query_endpoint": "PARTIAL" if list_api_hits else ("FAIL" if (home_ok or page_ok) else "UNVERIFIED"),
        "list_api_probe_ids_ok": list_api_hits,
        "announcement_type_coverage": type_coverage,
        "raw_file_retrieval_capability": "PARTIAL" if raw_file_hint else "UNVERIFIED",
        "reliable_event_stream": False,
        "production_usable": False,
        "probe_ids": sorted(by_id.keys()),
        "note": "Reachability/list response ≠ production event-stream readiness.",
    }


def main() -> None:
    """运行四源只读探测并落盘证据。"""
    all_results: List[Dict[str, Any]] = []
    all_results.extend(probe_cninfo())
    all_results.extend(probe_sse())
    all_results.extend(probe_szse())
    all_results.extend(probe_bse())
    enrich_html_hints(all_results)

    assessments = [
        assess_source("CNINFO", all_results),
        assess_source("SSE", all_results),
        assess_source("SZSE", all_results),
        assess_source("BSE", all_results),
    ]

    payload = {
        "package": "Earnings_Quality_Prospective_Announcement_Source_Identity_Readiness_v1",
        "probe_purpose": "source_event_stream_contract_verification",
        "production_collection_authorized": False,
        "shadow_collection_authorized": False,
        "production_ledger_write": False,
        "caveat": (
            "HTTP reachability or partial list response ≠ reliable production event stream; "
            "does not authorize Shadow/production ingest."
        ),
        "probed_at_utc": _utc_now(),
        "results": all_results,
        "assessments": assessments,
    }
    out_path = EVIDENCE_DIR / "source_event_stream_probe.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"wrote": str(out_path), "n_probes": len(all_results), "assessments": assessments}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
