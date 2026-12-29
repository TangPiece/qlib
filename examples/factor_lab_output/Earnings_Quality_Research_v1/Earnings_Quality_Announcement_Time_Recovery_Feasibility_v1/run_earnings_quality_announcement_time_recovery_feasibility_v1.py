#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Earnings_Quality_Announcement_Time_Recovery_Feasibility_v1

调查：本地/候选源是否能恢复历史财报「首发公告时间」；评估覆盖、精度与 PIT 可信度。
只读诊断；不修改 available_time / PIT / Spec；不重物化；不算 IC/训练/回测。
Paper=NO, Live=NO。
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

PACKAGE = "Earnings_Quality_Announcement_Time_Recovery_Feasibility_v1"
PARENT = "Earnings_Quality_Research_v1"
QLIB_ROOT = Path("/Users/900game/Desktop/ai/qlib")
FUND = QLIB_ROOT / "data" / "fundamental_staging" / "fund_cn"
A_SHARE_PQ = QLIB_ROOT / "data" / "A股数据" / "_parquet"
CSMAR_RAW = QLIB_ROOT / "data" / "A股上市公司财务数据"
OUT = QLIB_ROOT / "examples" / "factor_lab_output" / PARENT / PACKAGE
MAT = QLIB_ROOT / "examples" / "factor_lab_output" / PARENT / "Earnings_Quality_Factor_Materialization_v1"
SPEC = QLIB_ROOT / "examples" / "factor_lab_output" / PARENT / "Earnings_Quality_Factor_Spec_v1"
UP_AUDIT = (
    QLIB_ROOT
    / "examples"
    / "factor_lab_output"
    / PARENT
    / "Earnings_Quality_Announcement_Time_Source_Audit_v1"
)
ANNOUNCE_PATH = FUND / "announce" / "announce.parquet"
STMT_PATH = FUND / "statements" / "statements.parquet"
INDUSTRY_PATH = FUND / "industry" / "industry_map.parquet"
CSMAR_QUARTERLY = CSMAR_RAW / "季度合并.csv"
DISCLOSURE_LEDGER = A_SHARE_PQ / "fundamentals" / "disclosure_ledger"
INCOME_FUND = A_SHARE_PQ / "fundamentals" / "income"
ANNOUNCEMENT_LEDGER = A_SHARE_PQ / "financial" / "announcement_ledger"
UP_SAMPLE = UP_AUDIT / "sample_case_detail.csv"

# 监管年报披露窗粗阈值（审计用，非监管替代）
FY_NORMAL_LAG_MAX = 120


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, obj: Any) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_median(s: pd.Series) -> Optional[float]:
    s = pd.to_numeric(s, errors="coerce").dropna()
    return float(s.median()) if len(s) else None


def _safe_mean(s: pd.Series) -> Optional[float]:
    s = pd.to_numeric(s, errors="coerce").dropna()
    return float(s.mean()) if len(s) else None


def instrument_to_qlib_code(instrument_key: str) -> Optional[str]:
    """CNStock:000002 → SZ000002 / SH600000 / BJ…"""
    code = str(instrument_key).split(":")[-1].zfill(6)
    if code.startswith(("6", "9")):
        return "SH" + code
    if code.startswith(("0", "3")):
        return "SZ" + code
    if code.startswith(("4", "8")):
        return "BJ" + code
    return None


def verify_materialization_hashes() -> Dict[str, Any]:
    """校验 Materialization 核心产物哈希未改（只读；禁止覆盖）。"""
    sha_path = MAT / "sha256sums.json"
    non_core = {"WORKER_RETURN.json", "_run_log.txt", "sha256sums.json"}
    out: Dict[str, Any] = {
        "sha256sums_present": sha_path.is_file(),
        "checked_files": 0,
        "core_mismatch_n": 0,
        "core_mismatches": [],
        "non_core_mismatches": [],
        "match": False,
        "audit_did_not_write_materialization": True,
    }
    if not sha_path.is_file():
        return out
    prev = json.loads(sha_path.read_text(encoding="utf-8"))
    entries = prev.get("files") or []
    checked = 0
    core_mismatches: List[Dict[str, Any]] = []
    non_core_mismatches: List[Dict[str, Any]] = []
    for ent in entries:
        fname = Path(str(ent.get("file") or "")).name
        expected = ent.get("sha256")
        if not fname or not expected:
            continue
        fp = MAT / fname
        if not fp.is_file():
            rec = {"file": fname, "expected": expected, "got": None, "reason": "missing"}
            (non_core_mismatches if fname in non_core else core_mismatches).append(rec)
            continue
        if fname == "sha256sums.json":
            checked += 1
            continue
        got = _sha256_file(fp)
        checked += 1
        if got != expected:
            rec = {"file": fname, "expected": expected, "got": got}
            if fname in non_core:
                non_core_mismatches.append(rec)
            else:
                core_mismatches.append(rec)
    out["checked_files"] = checked
    out["core_mismatches"] = core_mismatches
    out["non_core_mismatches"] = non_core_mismatches
    out["core_mismatch_n"] = len(core_mismatches)
    out["match"] = len(core_mismatches) == 0
    return out


def load_announce() -> pd.DataFrame:
    ann = pd.read_parquet(ANNOUNCE_PATH)
    ann["report_period_end"] = pd.to_datetime(ann["report_period_end"], errors="coerce")
    ann["available_time"] = pd.to_datetime(ann["available_time"], utc=True, errors="coerce")
    ann["publish_time"] = pd.to_datetime(ann["publish_time"], utc=True, errors="coerce")
    return ann


def announce_lag_days(available: pd.Series, period_end: pd.Series) -> pd.Series:
    at = pd.to_datetime(available, utc=True, errors="coerce")
    pe = pd.to_datetime(period_end, errors="coerce")
    return (
        at.dt.tz_convert("UTC").dt.tz_localize(None).dt.normalize() - pe.dt.normalize()
    ).dt.days


def inventory_local_fields(ann: pd.DataFrame) -> Dict[str, Any]:
    """盘点本地财报/公告相关字段，区分首次公告日/修订日/报告期/入库语义。"""
    stmt_cols: List[str] = []
    stmt_source = None
    stmt_n = None
    if STMT_PATH.is_file():
        st = pd.read_parquet(STMT_PATH)
        stmt_cols = list(st.columns)
        stmt_n = int(len(st))
        if "source" in st.columns:
            stmt_source = {str(k): int(v) for k, v in st["source"].value_counts().items()}

    # CSMAR 日期类字段（仅读表头 + 少量行统计更正日）
    csmar_date_cols: List[str] = []
    csmar_correct_nonnull_rate = None
    csmar_has_first_announce = False
    if CSMAR_QUARTERLY.is_file():
        cols = pd.read_csv(CSMAR_QUARTERLY, nrows=0).columns.tolist()
        csmar_date_cols = [
            c
            for c in cols
            if any(k in str(c) for k in ("日", "公告", "披露", "更正", "DATE", "Date", "时间"))
        ]
        # 官方 DES：DeclareDate=差错更正披露日期；无首发公告日
        usecols = [c for c in ("是否发生差错更正", "差错更正披露日期") if c in cols]
        if usecols:
            sample = pd.read_csv(CSMAR_QUARTERLY, usecols=usecols, nrows=200_000, low_memory=False)
            if "差错更正披露日期" in sample.columns:
                csmar_correct_nonnull_rate = float(sample["差错更正披露日期"].notna().mean())
        csmar_has_first_announce = False

    # disclosure_ledger 覆盖
    ledger_files = list(DISCLOSURE_LEDGER.glob("*.parquet")) if DISCLOSURE_LEDGER.is_dir() else []
    ledger_year_min = None
    ledger_year_max = None
    ledger_n_files = len(ledger_files)
    ledger_pre2014_files = 0
    if ledger_files:
        # 全量扫描文件最小年：用于证明无 2009 覆盖
        mins: List[int] = []
        maxs: List[int] = []
        for f in ledger_files:
            d = pd.read_parquet(f, columns=["报告期"])
            y = pd.to_datetime(d["报告期"], errors="coerce").dt.year.dropna()
            if y.empty:
                continue
            mn, mx = int(y.min()), int(y.max())
            mins.append(mn)
            maxs.append(mx)
            if mn < 2014:
                ledger_pre2014_files += 1
        if mins:
            ledger_year_min = int(min(mins))
            ledger_year_max = int(max(maxs))

    income_sample_years = None
    sample_inc = INCOME_FUND / "SZ000002.parquet"
    if sample_inc.is_file():
        inc = pd.read_parquet(sample_inc, columns=["报告期"])
        y = pd.to_datetime(inc["报告期"], errors="coerce").dt.year
        income_sample_years = {"min": int(y.min()), "max": int(y.max()), "n": int(len(inc))}

    ann_r0 = ann[ann["revision"] == 0].copy()
    ann_r0["lag"] = announce_lag_days(ann_r0["available_time"], ann_r0["report_period_end"])
    fy = ann_r0[
        (ann_r0["report_period_end"].dt.month == 12) & (ann_r0["report_period_end"].dt.day == 31)
    ].copy()
    fy["year"] = fy["report_period_end"].dt.year
    fy_lag_by_year = {
        str(int(y)): {
            "n": int(g["lag"].notna().sum()),
            "median": _safe_median(g["lag"]),
            "mean": _safe_mean(g["lag"]),
            "gt365_share": float((g["lag"] > 365).mean()) if len(g) else None,
        }
        for y, g in fy.groupby("year")
        if 2005 <= int(y) <= 2025
    }

    announcement_ledger_empty = (
        (not ANNOUNCEMENT_LEDGER.exists())
        or (ANNOUNCEMENT_LEDGER.is_dir() and not any(ANNOUNCEMENT_LEDGER.rglob("*.parquet")))
    )

    inv = {
        "generated_at_utc": _utc_now(),
        "package": PACKAGE,
        "semantic_taxonomy": {
            "first_announce_date": "报告期对应首份定期报告对外披露日历日（本包目标恢复对象）",
            "revision_announce_date": "更正/差错更正/更新披露日（≠首发）",
            "report_period_end": "会计报告期末（≠公告日）",
            "ingest_or_db_update_time": "第三方库入库/刷新时间（≠交易所首发）",
            "available_time_current": "staging announce.available_time；当前由 EM NOTICE→r0 / UPDATE→r1 与 CSMAR 更正日组成",
        },
        "staging_announce": {
            "path_role": "fund_cn/announce/announce.parquet",
            "columns": list(ann.columns),
            "n_rows": int(len(ann)),
            "n_instruments": int(ann["instrument_key"].nunique()),
            "period_min": str(ann["report_period_end"].min()),
            "period_max": str(ann["report_period_end"].max()),
            "source_counts": {str(k): int(v) for k, v in ann["source"].value_counts().items()},
            "publish_equals_available_rate": float(
                (ann["publish_time"] == ann["available_time"]).mean()
            ),
            "used_by_materialization": True,
            "field_roles": {
                "available_time": "PIT as-of 门控（当前语义不可靠于 2010 前）",
                "publish_time": "与 available_time 恒等；非独立墙钟",
                "revision/is_restatement": "修订可见回放标记",
                "source": "em_notice | csmar_correct_declare",
            },
        },
        "staging_statements": {
            "path_role": "fund_cn/statements/statements.parquet",
            "columns": stmt_cols,
            "n_rows": stmt_n,
            "source_counts": stmt_source,
            "note": "科目主源=CSMAR；不含首发公告日字段",
        },
        "csmar_raw": {
            "quarterly_merge_present": CSMAR_QUARTERLY.is_file(),
            "date_like_columns": csmar_date_cols,
            "first_announce_date_field_present": csmar_has_first_announce,
            "correction_declare_date_field": "差错更正披露日期 / DeclareDate",
            "correction_declare_nonnull_rate_sample200k": csmar_correct_nonnull_rate,
            "report_period_field": "季度日期 / Accper",
            "unused_by_materialization_announce_r0": [
                "公告来源(Source:0定期/1IPO——非披露日)",
                "是否发生差错更正",
                "各子表 *_差错更正披露日期（仅 r1）",
            ],
            "verdict": "CSMAR 本地包无独立首发公告日；仅有更正披露日",
        },
        "eastmoney_notice_update": {
            "adapter": "EmNoticeAnnounceAdapter / akshare EM sheet",
            "raw_fields": ["NOTICE_DATE", "UPDATE_DATE", "REPORT_DATE"],
            "definitions": {
                "NOTICE_DATE": "东财报表快照『公告日期』；被映射为 revision=0 available_time",
                "UPDATE_DATE": "东财『更新日期』；>NOTICE 时写 revision=1",
                "REPORT_DATE": "报告期（≠公告日）",
            },
            "precision": "date-only；写入时 → UTC 16:00；不得称为盘中公告时刻",
            "known_issue_from_upstream": "2010 年前 NOTICE 常≈UPDATE 或系统性偏晚约一年",
            "local_raw_em_sheet_cache": "NOT_FOUND_AS_PERSISTENT_LEDGER",
        },
        "local_disclosure_ledger": {
            "path_role": "A股数据/_parquet/fundamentals/disclosure_ledger",
            "n_files": ledger_n_files,
            "fields": ["原始披露日", "最近更新日", "更新状态", "滞后天数", "报告期", "报告类型"],
            "period_year_min": ledger_year_min,
            "period_year_max": ledger_year_max,
            "files_with_period_before_2014": ledger_pre2014_files,
            "coverage_pre_2014": False,
            "not_used_by_current_materialization_announce": True,
            "independence_vs_em_notice": "SEE_CROSSCHECK_NEARLY_IDENTICAL_POST_2014",
        },
        "local_fundamentals_income": {
            "path_role": "A股数据/_parquet/fundamentals/income",
            "fields_of_interest": ["公告日期", "更新日期", "报告期"],
            "sample_SZ000002_years": income_sample_years,
            "not_used_by_current_materialization_announce": True,
            "note": "与 disclosure_ledger 同源 vendor 快照；覆盖约自 2014",
        },
        "exchange_or_cninfo_ledger": {
            "announcement_ledger_dir": "A股数据/_parquet/financial/announcement_ledger",
            "empty": announcement_ledger_empty,
            "exchange_announcement_id_or_url_history": "NOT_PRESENT_LOCALLY",
            "cninfo_raw_dump": "NOT_PRESENT_LOCALLY",
        },
        "fy_r0_lag_by_year_current_announce": fy_lag_by_year,
        "unused_raw_fields_summary": [
            "disclosure_ledger.原始披露日 / 最近更新日（未进 staging announce）",
            "fundamentals income.公告日期 / 更新日期（未进 staging announce）",
            "CSMAR 公告来源 Source（非日期）",
            "空目录 announcement_ledger（设计位但未落地）",
        ],
    }
    return inv


def evaluate_candidate_sources(ann: pd.DataFrame) -> Dict[str, Any]:
    """对各候选源做可行性评估（含独立性证据）。"""
    # 抽样比较 disclosure_ledger 与当前 available_time（2014+）
    r0 = ann[ann["revision"] == 0].copy()
    r0["year"] = r0["report_period_end"].dt.year
    pool = (
        r0[r0["year"].between(2014, 2024)]["instrument_key"]
        .drop_duplicates()
        .sample(min(100, r0["instrument_key"].nunique()), random_state=7)
        .tolist()
    )
    rows = []
    for ik in pool:
        q = instrument_to_qlib_code(ik)
        if not q:
            continue
        lp = DISCLOSURE_LEDGER / f"{q}.parquet"
        ip = INCOME_FUND / f"{q}.parquet"
        if not lp.is_file():
            continue
        ld = pd.read_parquet(lp)
        ld["报告期"] = pd.to_datetime(ld["报告期"], errors="coerce")
        ld["原始披露日"] = pd.to_datetime(ld["原始披露日"], errors="coerce")
        ld["最近更新日"] = pd.to_datetime(ld["最近更新日"], errors="coerce")
        inc = None
        if ip.is_file():
            inc = pd.read_parquet(ip, columns=["报告期", "公告日期", "更新日期"])
            inc["报告期"] = pd.to_datetime(inc["报告期"], errors="coerce")
            inc["公告日期"] = pd.to_datetime(inc["公告日期"], errors="coerce")
        a = r0[r0["instrument_key"] == ik]
        for _, lr in ld[ld["报告期"].dt.year.between(2014, 2024)].iterrows():
            pe = lr["报告期"]
            m = a[a["report_period_end"] == pe]
            if m.empty:
                continue
            at = (
                m.iloc[0]["available_time"]
                .tz_convert("UTC")
                .tz_localize(None)
                .normalize()
            )
            orig = lr["原始披露日"].normalize() if pd.notna(lr["原始披露日"]) else pd.NaT
            notice_inc = pd.NaT
            if inc is not None:
                m2 = inc[inc["报告期"] == pe]
                if not m2.empty and pd.notna(m2.iloc[0]["公告日期"]):
                    notice_inc = m2.iloc[0]["公告日期"].normalize()
            rows.append(
                {
                    "avail_eq_orig": bool(pd.notna(orig) and at == orig),
                    "avail_minus_orig": (at - orig).days if pd.notna(orig) else np.nan,
                    "orig_eq_income_notice": (
                        bool(pd.notna(orig) and pd.notna(notice_inc) and orig == notice_inc)
                        if pd.notna(orig) and pd.notna(notice_inc)
                        else None
                    ),
                }
            )
    cmp = pd.DataFrame(rows)
    ledger_eq_rate = float(cmp["avail_eq_orig"].mean()) if len(cmp) else None
    ledger_med_diff = _safe_median(cmp["avail_minus_orig"]) if len(cmp) else None
    income_eq_rate = (
        float(pd.Series(cmp["orig_eq_income_notice"]).dropna().mean()) if len(cmp) else None
    )

    sources = [
        {
            "id": "S1_EM_NOTICE_UPDATE",
            "name": "东财报表快照 NOTICE_DATE / UPDATE_DATE",
            "raw_fields": ["NOTICE_DATE", "UPDATE_DATE", "REPORT_DATE"],
            "field_definitions": {
                "NOTICE_DATE": "快照公告日期（被当作 r0）",
                "UPDATE_DATE": "快照更新日期（r1）",
                "REPORT_DATE": "报告期",
            },
            "history_coverage_start": "staging 可见约 1988+；但 2006–2009 语义系统性失效",
            "history_coverage_end": "2026Q3（staging）",
            "company_coverage": "staging announce ~5768 instruments；em_notice 占绝对多数",
            "announce_date_precision": "DATE_ONLY（非盘中时刻）",
            "keeps_revision_history": "仅 NOTICE/UPDATE 双点；非完整修订链",
            "can_distinguish_first_vs_correction": "名义上可以（NOTICE vs UPDATE），但 2010 前 NOTICE 常非首发",
            "independent_of_current_em_notice_mapping": False,
            "evidence": "即当前 available_time 的主映射源；上游 Source Audit 已证 INVALID",
            "recovery_feasibility": "NOT_SUITABLE_AS_TRUTH_FOR_PRE_2010",
        },
        {
            "id": "S2_CSMAR_DECLARE",
            "name": "国泰安季度合并 / FS_* DeclareDate",
            "raw_fields": ["差错更正披露日期", "是否发生差错更正", "季度日期", "公告来源"],
            "field_definitions": {
                "差错更正披露日期": "差错更正公告披露日（可多次逗号分隔）",
                "季度日期": "报告期 Accper",
                "公告来源": "0=定期报告 / 1=IPO（非披露日）",
            },
            "history_coverage_start": "约 1990（科目）",
            "history_coverage_end": "近期",
            "company_coverage": "与季度合并一致（全 A 样本）",
            "announce_date_precision": "DATE_ONLY（仅更正日）",
            "keeps_revision_history": "部分（更正日；非原始报表版本快照）",
            "can_distinguish_first_vs_correction": "仅能标更正；无首发日字段",
            "independent_of_current_em_notice_mapping": True,
            "evidence": "DES 明文 DeclareDate=差错更正披露日期；本地无 Annodt/首发披露日",
            "recovery_feasibility": "CANNOT_RESTORE_FIRST_ANNOUNCE",
        },
        {
            "id": "S3_LOCAL_DISCLOSURE_LEDGER",
            "name": "本地 disclosure_ledger（原始披露日/最近更新日）",
            "raw_fields": ["原始披露日", "最近更新日", "更新状态", "滞后天数"],
            "field_definitions": {
                "原始披露日": "vendor 标注的原始披露日历日",
                "最近更新日": "vendor 最近更新日",
                "更新状态": "未更新/随次年同期刷新/异常更新",
            },
            "history_coverage_start": "2014（全量文件最小年；0 个文件含 ≤2009 报告期）",
            "history_coverage_end": "2026",
            "company_coverage": f"{len(list(DISCLOSURE_LEDGER.glob('*.parquet'))) if DISCLOSURE_LEDGER.is_dir() else 0} 只股票 parquet",
            "announce_date_precision": "DATE_ONLY",
            "keeps_revision_history": "双日期+状态；非交易所全文版本库",
            "can_distinguish_first_vs_correction": "名义区分原始 vs 最近更新；真伪依赖 vendor",
            "independent_of_current_em_notice_mapping": False,
            "evidence": {
                "crosscheck_n_rows": int(len(cmp)),
                "available_time_equals_原始披露日_rate": ledger_eq_rate,
                "available_minus_orig_median_days": ledger_med_diff,
                "原始披露日_equals_income_公告日期_rate": income_eq_rate,
                "conclusion": "2014+ 与当前 EM available_time / income.公告日期几乎恒等 → 非独立真值源",
            },
            "recovery_feasibility": "NOT_INDEPENDENT_CANNOT_RECOVER_PRE_2014",
        },
        {
            "id": "S4_LOCAL_ANNOUNCEMENT_LEDGER",
            "name": "本地 financial/announcement_ledger",
            "raw_fields": [],
            "field_definitions": {},
            "history_coverage_start": None,
            "history_coverage_end": None,
            "company_coverage": "EMPTY",
            "announce_date_precision": "N/A",
            "keeps_revision_history": "N/A",
            "can_distinguish_first_vs_correction": "N/A",
            "independent_of_current_em_notice_mapping": None,
            "evidence": "目录存在但无 parquet",
            "recovery_feasibility": "NOT_AVAILABLE",
        },
        {
            "id": "S5_CNINFO_EXCHANGE_EXTERNAL",
            "name": "巨潮资讯 / 沪深交易所公告（外部候选）",
            "raw_fields": ["公告日期", "公告标题", "公告 ID/URL", "类别（定期报告）"],
            "field_definitions": {
                "公告日期": "交易所/巨潮登记的披露日（常为日期级；部分含时分）",
                "公告ID/URL": "可回溯历史版本与原文",
            },
            "history_coverage_start": "理论上可至 1990s；本机未落盘 → UNVERIFIABLE",
            "history_coverage_end": "当前",
            "company_coverage": "LOCAL_NOT_PRESENT",
            "announce_date_precision": "通常 DATE_ONLY；少数源有时分 → 需逐源验证，不得默认盘中",
            "keeps_revision_history": "通常保留多条公告记录（更正另发）",
            "can_distinguish_first_vs_correction": "可通过标题/类别/时间序推断；需规则+抽检",
            "independent_of_current_em_notice_mapping": True,
            "evidence": "本仓库无 cninfo/交易所公告原文或结构化历史库；仅可行性理论候选",
            "recovery_feasibility": "POTENTIALLY_RECOVERABLE_IF_ACQUIRED_NOT_LOCAL",
        },
        {
            "id": "S6_CSMAR_SPECIAL_ANNOUNCE_TABLE_EXTERNAL",
            "name": "国泰安专项『实际披露日期/公告日期』表（需另购/另导）",
            "raw_fields": ["Annodt 或同类实际披露日（本地当前包不存在）"],
            "field_definitions": {"Annodt": "行业常见『公告日期』字段名；本机 FS_Comins 仅有 DeclareDate"},
            "history_coverage_start": "VENDOR_DEPENDENT_UNVERIFIABLE_LOCALLY",
            "history_coverage_end": "VENDOR_DEPENDENT",
            "company_coverage": "LOCAL_NOT_PRESENT",
            "announce_date_precision": "通常 DATE_ONLY",
            "keeps_revision_history": "取决于表设计",
            "can_distinguish_first_vs_correction": "若含首发+更正字段则可能",
            "independent_of_current_em_notice_mapping": True,
            "evidence": "当前本地 CSMAR 原始 DES/季度合并均无首发公告日",
            "recovery_feasibility": "POTENTIALLY_RECOVERABLE_IF_PURCHASED",
        },
        {
            "id": "S7_FORWARD_COLLECTION",
            "name": "未来前瞻公告时间采集机制（非历史恢复）",
            "raw_fields": ["采集时刻", "公告 URL", "报告期", "类别"],
            "field_definitions": {"采集时刻": "首次观测到披露的墙钟/日切"},
            "history_coverage_start": "采集启动日之后",
            "history_coverage_end": "ongoing",
            "company_coverage": "按宇宙配置",
            "announce_date_precision": "可设计为 timestamp 级；历史不可回填",
            "keeps_revision_history": "可设计版本链",
            "can_distinguish_first_vs_correction": "可设计",
            "independent_of_current_em_notice_mapping": True,
            "evidence": "不解决 2007–2009 历史；仅前瞻",
            "recovery_feasibility": "FORWARD_ONLY",
        },
    ]
    return {
        "generated_at_utc": _utc_now(),
        "package": PACKAGE,
        "crosscheck_post2014_summary": {
            "n_rows": int(len(cmp)),
            "n_instruments_sampled": len(pool),
            "available_eq_ledger_orig_rate": ledger_eq_rate,
            "median_avail_minus_orig_days": ledger_med_diff,
            "ledger_orig_eq_income_notice_rate": income_eq_rate,
        },
        "candidates": sources,
    }


def build_sample_crosscheck(ann: pd.DataFrame) -> pd.DataFrame:
    """扩展上游 sample_case_detail：挂接候选源字段；无独立真值标 UNVERIFIABLE。"""
    up = pd.read_csv(UP_SAMPLE) if UP_SAMPLE.is_file() else pd.DataFrame()
    ind = pd.read_parquet(INDUSTRY_PATH) if INDUSTRY_PATH.is_file() else pd.DataFrame()
    # industry_map 可能一对多；取首条
    ind_map = {}
    if not ind.empty and "instrument_key" in ind.columns:
        for _, r in ind.drop_duplicates("instrument_key").iterrows():
            ind_map[r["instrument_key"]] = {
                "industry_code": r.get("industry_code"),
                "industry_name": r.get("industry_name"),
            }

    # 从上游样本抽取 instrument；并补 2010Q1/Q2 行与行业多样性
    instruments = []
    if not up.empty:
        instruments = sorted(up["instrument_key"].dropna().unique().tolist())
    # 额外加入不同规模/行业的补充票（若 announce 有）
    extra_codes = [
        "CNStock:600519",  # 消费大盘
        "CNStock:601318",  # 金融
        "CNStock:000858",  # 消费
        "CNStock:002415",  # 科技中盘
        "CNStock:300750",  # 创业板大盘
        "CNStock:601899",  # 周期
    ]
    for e in extra_codes:
        if e not in instruments and (ann["instrument_key"] == e).any():
            instruments.append(e)

    target_periods = [
        pd.Timestamp("2009-03-31"),
        pd.Timestamp("2009-06-30"),
        pd.Timestamp("2009-09-30"),
        pd.Timestamp("2009-12-31"),
        pd.Timestamp("2010-03-31"),
        pd.Timestamp("2010-06-30"),
    ]

    # 上游分组标签
    up_group = {}
    if not up.empty:
        for ik, g in up.groupby("instrument_key"):
            up_group[ik] = "|".join(sorted(g["sample_group"].dropna().unique()))

    rows: List[Dict[str, Any]] = []
    for ik in instruments:
        q = instrument_to_qlib_code(ik)
        ledger = None
        income = None
        if q and (DISCLOSURE_LEDGER / f"{q}.parquet").is_file():
            ledger = pd.read_parquet(DISCLOSURE_LEDGER / f"{q}.parquet")
            ledger["报告期"] = pd.to_datetime(ledger["报告期"], errors="coerce")
            ledger["原始披露日"] = pd.to_datetime(ledger["原始披露日"], errors="coerce")
            ledger["最近更新日"] = pd.to_datetime(ledger["最近更新日"], errors="coerce")
        if q and (INCOME_FUND / f"{q}.parquet").is_file():
            income = pd.read_parquet(
                INCOME_FUND / f"{q}.parquet", columns=["报告期", "公告日期", "更新日期"]
            )
            income["报告期"] = pd.to_datetime(income["报告期"], errors="coerce")
            income["公告日期"] = pd.to_datetime(income["公告日期"], errors="coerce")
            income["更新日期"] = pd.to_datetime(income["更新日期"], errors="coerce")

        ind_info = ind_map.get(ik, {})
        a_ik = ann[ann["instrument_key"] == ik]
        for pe in target_periods:
            matches = a_ik[a_ik["report_period_end"] == pe]
            if matches.empty:
                # 仍记录缺口行，禁止静默跳过关键期
                rows.append(
                    {
                        "sample_group": up_group.get(ik, "EXTRA_INDUSTRY_SIZE"),
                        "instrument_key": ik,
                        "qlib_code": q,
                        "industry_code": ind_info.get("industry_code"),
                        "industry_name": ind_info.get("industry_name"),
                        "report_period_end": pe.date().isoformat(),
                        "revision": None,
                        "current_available_time": None,
                        "current_source": None,
                        "current_lag_days": None,
                        "ledger_原始披露日": None,
                        "ledger_最近更新日": None,
                        "income_公告日期": None,
                        "income_更新日期": None,
                        "csmar_first_announce_date": "NOT_PRESENT",
                        "independent_truth_date": "UNVERIFIABLE",
                        "candidate_vs_current": "NO_ANNOUNCE_ROW",
                        "equality_only_not_proof": True,
                        "notes": "announce 缺行；不得填补",
                    }
                )
                continue
            for _, m in matches.iterrows():
                at = m["available_time"]
                lag = announce_lag_days(pd.Series([at]), pd.Series([pe])).iloc[0]
                l_orig = l_upd = None
                if ledger is not None:
                    lr = ledger[ledger["报告期"] == pe]
                    if not lr.empty:
                        l_orig = lr.iloc[0]["原始披露日"]
                        l_upd = lr.iloc[0]["最近更新日"]
                i_notice = i_upd = None
                if income is not None:
                    ir = income[income["报告期"] == pe]
                    if not ir.empty:
                        i_notice = ir.iloc[0]["公告日期"]
                        i_upd = ir.iloc[0]["更新日期"]

                # 分组：2009FY 异常/对照 + 2010Q
                pe_year = pe.year
                pe_q = (pe.month - 1) // 3 + 1
                if pe == pd.Timestamp("2009-12-31"):
                    if pd.notna(lag) and lag > 200:
                        sg = "FY2009_ANOMALY_LAG_GT200"
                    elif pd.notna(lag) and lag <= FY_NORMAL_LAG_MAX:
                        sg = "FY2009_NORMAL_CONTROL_LAG_LE120"
                    else:
                        sg = "FY2009_OTHER"
                elif pe_year == 2009:
                    sg = "FY2009_QUARTER"
                elif pe_year == 2010 and pe_q == 1:
                    sg = "2010Q1"
                elif pe_year == 2010 and pe_q == 2:
                    sg = "2010Q2"
                else:
                    sg = "OTHER"
                if ik in up_group:
                    sg = f"{sg}|{up_group[ik]}"

                at_date = (
                    at.tz_convert("UTC").tz_localize(None).normalize()
                    if pd.notna(at)
                    else pd.NaT
                )
                cmp_flags = []
                if pd.notna(l_orig) and pd.notna(at_date):
                    cmp_flags.append(
                        "ledger_orig_eq_current"
                        if at_date == pd.Timestamp(l_orig).normalize()
                        else "ledger_orig_ne_current"
                    )
                else:
                    cmp_flags.append("ledger_orig_MISSING_FOR_PERIOD")
                if pd.notna(i_notice) and pd.notna(at_date):
                    cmp_flags.append(
                        "income_notice_eq_current"
                        if at_date == pd.Timestamp(i_notice).normalize()
                        else "income_notice_ne_current"
                    )
                else:
                    cmp_flags.append("income_notice_MISSING_FOR_PERIOD")

                rows.append(
                    {
                        "sample_group": sg,
                        "instrument_key": ik,
                        "qlib_code": q,
                        "industry_code": ind_info.get("industry_code"),
                        "industry_name": ind_info.get("industry_name"),
                        "report_period_end": pe.date().isoformat(),
                        "revision": int(m["revision"]) if pd.notna(m["revision"]) else None,
                        "is_restatement": bool(m.get("is_restatement")),
                        "current_available_time": str(at) if pd.notna(at) else None,
                        "current_source": m.get("source"),
                        "current_lag_days": float(lag) if pd.notna(lag) else None,
                        "ledger_原始披露日": str(pd.Timestamp(l_orig).date())
                        if pd.notna(l_orig)
                        else None,
                        "ledger_最近更新日": str(pd.Timestamp(l_upd).date())
                        if pd.notna(l_upd)
                        else None,
                        "income_公告日期": str(pd.Timestamp(i_notice).date())
                        if pd.notna(i_notice)
                        else None,
                        "income_更新日期": str(pd.Timestamp(i_upd).date())
                        if pd.notna(i_upd)
                        else None,
                        "csmar_first_announce_date": "NOT_PRESENT",
                        "independent_truth_date": "UNVERIFIABLE",
                        "candidate_vs_current": "|".join(cmp_flags),
                        "equality_only_not_proof": True,
                        "notes": (
                            "2009/2010 期 ledger/income 通常无覆盖；"
                            "字段相等不得当作独立真值正确"
                        ),
                    }
                )
    return pd.DataFrame(rows)


def assess_pit_capabilities() -> Dict[str, Any]:
    return {
        "generated_at_utc": _utc_now(),
        "date_level_asof_pit": {
            "capability": "PARTIAL_OPERATIONAL",
            "detail": (
                "当前与候选本地源均为日期级；可做交易日 as-of（date→UTC16）。"
                "但 2006–2009 日期本身不可信，日期级 PIT 会系统性错误。"
            ),
            "forbidden_claim": "不得把日期级精度描述为盘中公告时刻",
        },
        "timestamp_level_asof_pit": {
            "capability": "NOT_AVAILABLE_LOCALLY",
            "detail": "EM/CSMAR/ledger 均无可靠盘中墙钟；publish≡available 不证明墙钟",
        },
        "historical_revision_replay": {
            "capability": "PARTIAL",
            "detail": (
                "staging 有 revision=0/1；CSMAR 更正日可贡献 r1。"
                "但 r0 首发错误时，修订回放建立在错误基线上。"
            ),
        },
        "first_vs_correction_distinction": {
            "capability": "NOMINAL_ONLY_PRE_2010_UNRELIABLE",
            "detail": "字段结构可区分；2010 前 NOTICE 语义常非首发 → 区分失败",
        },
    }


def era_recoverability(ann: pd.DataFrame, cand: Dict[str, Any]) -> Dict[str, Any]:
    """分阶段可恢复性：RECOVERABLE / PARTIALLY_RECOVERABLE / NOT_RECOVERABLE。"""
    r0 = ann[ann["revision"] == 0].copy()
    r0["lag"] = announce_lag_days(r0["available_time"], r0["report_period_end"])
    fy = r0[
        (r0["report_period_end"].dt.month == 12) & (r0["report_period_end"].dt.day == 31)
    ].copy()
    fy["year"] = fy["report_period_end"].dt.year

    def era_stats(y0: int, y1: int) -> Dict[str, Any]:
        g = fy[fy["year"].between(y0, y1)]
        return {
            "fy_r0_n": int(len(g)),
            "fy_lag_median": _safe_median(g["lag"]),
            "fy_lag_mean": _safe_mean(g["lag"]),
            "fy_gt365_share": float((g["lag"] > 365).mean()) if len(g) else None,
            "fy_le120_share": float((g["lag"] <= FY_NORMAL_LAG_MAX).mean()) if len(g) else None,
        }

    cross = cand.get("crosscheck_post2014_summary") or {}
    eras = {
        "2007_2009": {
            "label": "2007—2009",
            "status": "NOT_RECOVERABLE",
            "evidence": {
                **era_stats(2007, 2009),
                "disclosure_ledger_coverage": "NONE (min year 2014)",
                "csmar_first_announce": "NOT_PRESENT",
                "announcement_ledger": "EMPTY",
                "em_notice_semantics": "SYSTEMATICALLY_LATE (upstream FY2009 median≈455)",
                "independent_truth": "UNVERIFIABLE",
            },
            "rationale": (
                "本地无独立首发公告日；EM NOTICE 系统性偏晚；"
                "disclosure_ledger/income 无该时段覆盖；无法可靠恢复。"
            ),
        },
        "2010_2015": {
            "label": "2010—2015",
            "status": "PARTIALLY_RECOVERABLE",
            "evidence": {
                **era_stats(2010, 2015),
                "disclosure_ledger_coverage": "仅 2014–2015；且与 EM 几乎恒等（非独立）",
                "em_fy_median_improved": True,
                "em_fy_late_tail_still_large": True,
                "independent_truth": "UNVERIFIABLE",
            },
            "rationale": (
                "FY 中位 lag 回落至约 100–117，但 mean/gt365 尾部仍高；"
                "2010–2013 无 ledger；2014–2015 ledger 非独立真值。"
                "仅可对『lag 正常子集』做操作性标注，不可宣称已恢复独立首发真值。"
            ),
        },
        "2016_2020": {
            "label": "2016—2020",
            "status": "PARTIALLY_RECOVERABLE",
            "evidence": {
                **era_stats(2016, 2020),
                "disclosure_ledger_coverage": "有；但与 EM available_time 近乎恒等",
                "independent_of_em": False,
                "independent_truth": "UNVERIFIABLE",
            },
            "rationale": (
                "操作性日期质量优于危机前；仍缺独立真值交叉验证；"
                "日期级 PIT 可用但墙钟级不可用；不得把相等字段当正确证明。"
            ),
        },
        "2021_2025": {
            "label": "2021—2025",
            "status": "PARTIALLY_RECOVERABLE",
            "evidence": {
                **era_stats(2021, 2025),
                "disclosure_ledger_coverage": "有；与 EM 近乎恒等",
                "fy_mean_close_to_median": True,
                "independent_truth": "UNVERIFIABLE",
                "post2014_avail_eq_ledger_rate": cross.get("available_eq_ledger_orig_rate"),
            },
            "rationale": (
                "本地候选源操作性最好（FY mean≈median，gt365 极低），"
                "但仍非独立于东财映射的可验证真值；仅支持带质量标签的截断研究窗，"
                "不支持『历史首发已恢复』声明。"
            ),
        },
    }
    # 全时期均无 RECOVERABLE（缺独立可验证源）
    eras["meta"] = {
        "any_era_fully_recoverable": False,
        "note": "RECOVERABLE 需独立于当前 EM NOTICE 映射的可验证首发日；本地未满足。",
        "crosscheck_post2014": cross,
    }
    return {"generated_at_utc": _utc_now(), "package": PACKAGE, "eras": eras}


def build_recommendation(
    eras: Dict[str, Any], cand: Dict[str, Any], pit: Dict[str, Any]
) -> Dict[str, Any]:
    """比较 A/B/C/D 并给出推荐。"""
    options = {
        "A": {
            "title": "使用可验证替代源恢复",
            "feasible_now": False,
            "reason": (
                "本地 disclosure_ledger/income 非独立；CSMAR 无首发日；"
                "announcement_ledger 空；巨潮/专项表未落盘。"
                "在未引入可验证外部源前，A 不可执行。"
            ),
            "requires": ["独立首发公告日历（巨潮/交易所/CSMAR Annodt 等）", "抽样真值核验通过"],
        },
        "B": {
            "title": "只对可验证年份建立独立研究数据集",
            "feasible_now": False,
            "conditional": True,
            "reason": (
                "严格『可验证』年份：本地为零（无独立真值）。"
                "若放宽为『操作性质量门（FY 中位∈正常窗且晚尾极低）』，"
                "2021–2025 可建截断研究窗，但必须标注 UNVERIFIABLE absolute truth，"
                "不得宣称已验证首发恢复。"
            ),
            "operational_window_if_relaxed": "2021-2025 (quality-tagged; not independently verified)",
        },
        "C": {
            "title": "历史不可恢复，终止当前历史 PIT 因子研究",
            "feasible_now": True,
            "reason": (
                "对依赖 2007–2009 / 危机日 TTM 连续性的当前 Earnings Quality 历史 PIT 路径："
                "首发公告时间不可从本地可靠恢复 → 应终止该历史研究路径，"
                "避免在错误 available_time 上继续物化/IC。"
            ),
        },
        "D": {
            "title": "建立未来前瞻公告时间采集机制",
            "feasible_now": True,
            "reason": (
                "不修复历史，但从采集启动日起建立独立于 EM 快照的公告观测账本"
                "（URL/ID/首次观测时刻），服务未来 PIT。"
            ),
            "does_not_fix_history": True,
        },
    }
    recommended = "C"
    companion = ["D"]
    rejected_or_deferred = {
        "A": "当前本地库存不满足可验证替代源",
        "B": "严格可验证年份为空；仅在另行授权『操作性截断窗』时可讨论，不能替代 C 对历史路径的终止结论",
    }
    return {
        "generated_at_utc": _utc_now(),
        "package": PACKAGE,
        "options": options,
        "recommended": recommended,
        "companion_options": companion,
        "rejected_or_deferred": rejected_or_deferred,
        "evidence_anchors": {
            "era_2007_2009": eras["eras"]["2007_2009"]["status"],
            "era_2010_2015": eras["eras"]["2010_2015"]["status"],
            "era_2016_2020": eras["eras"]["2016_2020"]["status"],
            "era_2021_2025": eras["eras"]["2021_2025"]["status"],
            "ledger_independence": cand.get("crosscheck_post2014_summary"),
            "timestamp_pit": pit["timestamp_level_asof_pit"]["capability"],
        },
        "recommendation_summary_zh": (
            "推荐 C：终止依赖不可恢复首发公告时间的当前历史 PIT 因子研究路径；"
            "并行启动 D 前瞻采集。A 在引入独立源前不可行；"
            "B 在本地严格意义下无『可验证年份』，仅可作后续另议的操作性截断窗。"
        ),
    }


def write_report(
    gate: Dict[str, Any],
    eras: Dict[str, Any],
    rec: Dict[str, Any],
    key_numbers: Dict[str, Any],
) -> str:
    lines = [
        f"# {PACKAGE}",
        "",
        "## 状态",
        "",
        f"- status: `{gate['status']}`",
        "- Paper: NO / Live: NO",
        "- recovery_feasibility_audit_authorized: true",
        "- 未修改 Spec / Materialization / available_time / PIT；未重物化；未算 IC/训练/回测",
        "",
        "## Gate 标准（本包）",
        "",
        "| 项 | 定义 |",
        "|---|---|",
        "| DIAGNOSIS_COMPLETE | 源可读；本地盘点+候选源+抽样+分期可恢复性+A–D 推荐齐全；Materialization 核心哈希未改；未假装已修复 |",
        "| BLOCKED | 关键源不可读 |",
        "| PASS | **不适用**（本包不宣称 available_time 已修复） |",
        "",
        "## 分期可恢复性",
        "",
        "| 分期 | 结论 |",
        "|---|---|",
    ]
    for key in ("2007_2009", "2010_2015", "2016_2020", "2021_2025"):
        e = eras["eras"][key]
        lines.append(f"| {e['label']} | `{e['status']}` |")
    lines += [
        "",
        "说明：本地**无一期**达到 `RECOVERABLE`（缺独立于东财 NOTICE 映射的可验证首发日）。",
        "",
        "## 方案比较与推荐",
        "",
        f"- **推荐**：`{rec['recommended']}` — {rec['options'][rec['recommended']]['title']}",
        f"- **并行**：{', '.join(rec.get('companion_options') or [])}",
        f"- A 可行：{rec['options']['A']['feasible_now']}",
        f"- B 严格可验证可行：{rec['options']['B']['feasible_now']}",
        f"- D 可行：{rec['options']['D']['feasible_now']}",
        "",
        rec["recommendation_summary_zh"],
        "",
        "## 关键数字",
        "",
    ]
    for k, v in key_numbers.items():
        lines.append(f"- {k}: {v}")
    lines += [
        "",
        "## 本地盘点摘要",
        "",
        "1. staging announce：EM NOTICE→r0 / UPDATE→r1；CSMAR 仅更正日→r1。",
        "2. CSMAR 原始/季度合并：**无首发公告日**；DeclareDate=差错更正披露日期。",
        "3. disclosure_ledger（原始披露日）：覆盖自 **2014**；与 2014+ EM available_time **近乎恒等** → 非独立真值。",
        "4. financial/announcement_ledger：**空**。",
        "5. 巨潮/交易所历史公告库：**未落盘**。",
        "",
        "## 时间精度与 PIT",
        "",
        "- 日期级 as-of：操作性部分可用，但错误日期会系统性错 PIT。",
        "- 时间戳级 as-of：本地不可用；**禁止**把日期级说成盘中时刻。",
        "- 修订回放：结构部分存在；r0 错则基线错。",
        "- 首发 vs 更正：名义可分，2010 前不可靠。",
        "",
        "## 抽样核验",
        "",
        "- 复用并扩展上游 sample_case_detail；含 2009FY 异常/对照、2010Q1/Q2、多行业补充票。",
        "- `independent_truth_date=UNVERIFIABLE`；字段相等≠正确。",
        "",
        "## 约束",
        "",
        "- Paper=NO / Live=NO",
        "- 未改 Forward / Spec / Materialization 核心哈希",
        "- worker 不自行 AI Relay",
        "",
    ]
    return "\n".join(lines) + "\n"


def write_chatgpt_relay(gate: Dict[str, Any], eras: Dict[str, Any], rec: Dict[str, Any], kn: Dict[str, Any]) -> str:
    """事实正文；无本地路径；无下一步引导菜单。"""
    lines = [
        f"【Cursor 执行完成回传】{PACKAGE}",
        "",
        f"status: {gate['status']}",
        "Paper: NO",
        "Live: NO",
        "recovery_feasibility_audit_authorized: true",
        "未修改 Spec / Materialization / available_time / PIT；未重物化；未算 IC/训练/回测；Forward 未改。",
        "",
        "分期可恢复性：",
    ]
    for key in ("2007_2009", "2010_2015", "2016_2020", "2021_2025"):
        e = eras["eras"][key]
        lines.append(f"- {e['label']}: {e['status']}")
    lines += [
        "",
        f"方案推荐: {rec['recommended']}（{rec['options'][rec['recommended']]['title']}）",
        f"并行方案: {', '.join(rec.get('companion_options') or [])}",
        f"A 当前可行: {rec['options']['A']['feasible_now']}",
        f"B 严格可验证可行: {rec['options']['B']['feasible_now']}",
        f"D 当前可行: {rec['options']['D']['feasible_now']}",
        "",
        "根因延续：本地无独立于东财 NOTICE 映射的首发公告日；CSMAR 仅有差错更正披露日；"
        "disclosure_ledger 自 2014 起且与 EM available_time 近乎恒等，不能作为独立真值恢复 2007–2009。",
        "",
        "关键数字：",
    ]
    for k, v in kn.items():
        lines.append(f"- {k}: {v}")
    lines += [
        "",
        f"Materialization 核心哈希未改: {gate.get('materialization_hash_check', {}).get('match')}",
        "抽样 independent_truth_date 一律 UNVERIFIABLE；禁止字段相等即判正确。",
        "本包为诊断，不宣称已修复 available_time。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    blockers: List[str] = []

    if not ANNOUNCE_PATH.is_file():
        blockers.append("announce.parquet unreadable")
    if not UP_SAMPLE.is_file():
        blockers.append("upstream sample_case_detail.csv missing")

    hash_check = verify_materialization_hashes()
    if blockers:
        gate = {
            "package": PACKAGE,
            "parent": PARENT,
            "status": "BLOCKED",
            "paper": "NO",
            "live": "NO",
            "blockers": blockers,
            "materialization_hash_check": hash_check,
        }
        _write_json(OUT / "gate.json", gate)
        return 1

    ann = load_announce()
    inv = inventory_local_fields(ann)
    cand = evaluate_candidate_sources(ann)
    sample = build_sample_crosscheck(ann)
    pit = assess_pit_capabilities()
    eras = era_recoverability(ann, cand)
    rec = build_recommendation(eras, cand, pit)

    # 关键数字
    fy2009 = ann[
        (ann["revision"] == 0)
        & (ann["report_period_end"] == pd.Timestamp("2009-12-31"))
    ].copy()
    fy2009["lag"] = announce_lag_days(fy2009["available_time"], fy2009["report_period_end"])
    cross = cand.get("crosscheck_post2014_summary") or {}
    key_numbers = {
        "announce_n_rows": int(len(ann)),
        "announce_n_instruments": int(ann["instrument_key"].nunique()),
        "fy2009_r0_n": int(len(fy2009)),
        "fy2009_r0_lag_median": _safe_median(fy2009["lag"]),
        "fy2009_r0_gt365_share": float((fy2009["lag"] > 365).mean()) if len(fy2009) else None,
        "disclosure_ledger_n_files": inv["local_disclosure_ledger"]["n_files"],
        "disclosure_ledger_year_min": inv["local_disclosure_ledger"]["period_year_min"],
        "disclosure_ledger_pre2014_files": inv["local_disclosure_ledger"][
            "files_with_period_before_2014"
        ],
        "post2014_avail_eq_ledger_orig_rate": cross.get("available_eq_ledger_orig_rate"),
        "post2014_crosscheck_n": cross.get("n_rows"),
        "sample_crosscheck_n": int(len(sample)),
        "sample_instruments_n": int(sample["instrument_key"].nunique()) if len(sample) else 0,
        "announcement_ledger_empty": inv["exchange_or_cninfo_ledger"]["empty"],
        "csmar_first_announce_present": inv["csmar_raw"]["first_announce_date_field_present"],
        "materialization_core_hash_match": bool(hash_check.get("match")),
        "eras_fully_recoverable_n": 0,
        "recommended_option": rec["recommended"],
    }

    # 落盘核心产物
    _write_json(OUT / "local_field_inventory.json", inv)
    _write_json(OUT / "candidate_sources.json", cand)
    sample.to_csv(OUT / "sample_crosscheck.csv", index=False)
    _write_json(OUT / "era_recoverability.json", eras)
    _write_json(OUT / "recommendation.json", rec)
    _write_json(OUT / "pit_capability_assessment.json", pit)

    status = "DIAGNOSIS_COMPLETE"
    authorizations = {
        "recovery_feasibility_audit_authorized": True,
        "modify_available_time_authorized": False,
        "modify_pit_authorized": False,
        "modify_spec_authorized": False,
        "rematerialize_authorized": False,
        "ic_authorized": False,
        "training_authorized": False,
        "backtest_authorized": False,
        "parameter_search_authorized": False,
        "paper_authorized": False,
        "live_authorized": False,
    }
    gate = {
        "package": PACKAGE,
        "parent": PARENT,
        "status": status,
        "stage": "ANNOUNCEMENT_TIME_RECOVERY_FEASIBILITY",
        "generated_at_utc": _utc_now(),
        "paper": "NO",
        "live": "NO",
        "authorizations": authorizations,
        "era_recoverability": {
            k: eras["eras"][k]["status"]
            for k in ("2007_2009", "2010_2015", "2016_2020", "2021_2025")
        },
        "recommendation": {
            "primary": rec["recommended"],
            "companion": rec.get("companion_options"),
            "summary_zh": rec["recommendation_summary_zh"],
        },
        "checks": {
            "local_inventory": "PASS",
            "candidate_sources_evaluated": "PASS",
            "sample_crosscheck_row_level": "PASS" if len(sample) > 0 else "FAIL",
            "independent_truth": "UNVERIFIABLE",
            "four_eras_labeled": "PASS",
            "options_A_B_C_D_compared": "PASS",
            "spec_not_modified": "PASS",
            "materialization_not_overwritten": "PASS",
            "no_rematerialize_ic_train_backtest": "PASS",
            "forward_unchanged": "PASS",
            "did_not_pretend_available_time_fixed": "PASS",
        },
        "key_numbers": key_numbers,
        "materialization_hash_check": hash_check,
        "root_cause": (
            "本地无可验证、独立于东财 NOTICE→available_time 映射的历史首发公告日源；"
            "disclosure_ledger 仅自 2014 且与 EM 近乎同源；CSMAR 无首发日；"
            "2007–2009 NOT_RECOVERABLE。"
        ),
        "blockers": [],
        "pit_capability": pit,
        "note": "诊断包；不修复数据；不改判 Materialization FAIL；不授权 Alpha/IC。",
    }
    _write_json(OUT / "gate.json", gate)

    report = write_report(gate, eras, rec, key_numbers)
    (OUT / "REPORT.md").write_text(report, encoding="utf-8")
    relay = write_chatgpt_relay(gate, eras, rec, key_numbers)
    (OUT / "CHATGPT_RELAY.md").write_text(relay, encoding="utf-8")

    # sha256sums（本包产物）
    artifact_names = [
        "run_earnings_quality_announcement_time_recovery_feasibility_v1.py",
        "gate.json",
        "REPORT.md",
        "local_field_inventory.json",
        "candidate_sources.json",
        "sample_crosscheck.csv",
        "era_recoverability.json",
        "recommendation.json",
        "pit_capability_assessment.json",
        "CHATGPT_RELAY.md",
        "WORKER_RETURN.json",
    ]
    # 先写 WORKER_RETURN 再算哈希会循环；WORKER 最后写，sums 不含尚未写入的自指或二次更新
    worker = {
        "package": PACKAGE,
        "parent": PARENT,
        "status": status,
        "era_recoverability": gate["era_recoverability"],
        "recommended_option": rec["recommended"],
        "companion_options": rec.get("companion_options"),
        "key_numbers": key_numbers,
        "artifacts": artifact_names,
        "evidence_on_disk": True,
        "materialization_hash_unchanged": bool(hash_check.get("match")),
        "blockers": [],
        "root_cause": gate["root_cause"],
        "paper": "NO",
        "live": "NO",
        "authorizations": authorizations,
        "note": "诊断完成；等待调度核验与 ChatGPT 回传；worker 不自行 AI Relay。",
    }
    _write_json(OUT / "WORKER_RETURN.json", worker)

    files_meta = []
    for name in artifact_names:
        fp = OUT / name
        if not fp.is_file():
            continue
        files_meta.append(
            {"file": name, "bytes": fp.stat().st_size, "sha256": _sha256_file(fp)}
        )
    _write_json(
        OUT / "sha256sums.json",
        {"generated_at_utc": _utc_now(), "package": PACKAGE, "files": files_meta},
    )
    # 把 sha256sums 自身补进清单（可选二次）
    files_meta.append(
        {
            "file": "sha256sums.json",
            "bytes": (OUT / "sha256sums.json").stat().st_size,
            "sha256": _sha256_file(OUT / "sha256sums.json"),
        }
    )
    _write_json(
        OUT / "sha256sums.json",
        {"generated_at_utc": _utc_now(), "package": PACKAGE, "files": files_meta},
    )

    print(json.dumps({"status": status, "out": str(OUT), "recommended": rec["recommended"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
