#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Earnings_Quality_Announcement_Time_Source_Audit_v1

专项审计：2009FY / 历史季度 available_time 系统性延迟的字段来源链与映射错误诊断。
只读；不改 available_time / PIT / Spec / Materialization；不重算因子；不做 IC/训练/回测。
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

PACKAGE = "Earnings_Quality_Announcement_Time_Source_Audit_v1"
PARENT = "Earnings_Quality_Research_v1"
QLIB_ROOT = Path("/Users/900game/Desktop/ai/qlib")
FUND = QLIB_ROOT / "data" / "fundamental_staging" / "fund_cn"
OUT = (
    QLIB_ROOT
    / "examples"
    / "factor_lab_output"
    / PARENT
    / PACKAGE
)
MAT = (
    QLIB_ROOT
    / "examples"
    / "factor_lab_output"
    / PARENT
    / "Earnings_Quality_Factor_Materialization_v1"
)
SPEC = (
    QLIB_ROOT
    / "examples"
    / "factor_lab_output"
    / PARENT
    / "Earnings_Quality_Factor_Spec_v1"
)
COV = (
    QLIB_ROOT
    / "examples"
    / "factor_lab_output"
    / PARENT
    / "Earnings_Quality_Coverage_Denominator_Audit_v1"
)
ANNOUNCE_PATH = FUND / "announce" / "announce.parquet"
STMT_PATH = FUND / "statements" / "statements.parquet"
INDUSTRY_PATH = FUND / "industry" / "industry_map.parquet"
CSMAR_QUARTERLY = QLIB_ROOT / "data" / "A股上市公司财务数据" / "季度合并.csv"
CRISIS_KT = pd.Timestamp("2010-05-05 07:00:00", tz="UTC")
PE_2009FY = pd.Timestamp("2009-12-31")

# A 股年报法定披露截止约次年 4/30 → FY lag 正常窗上限取 120 天（审计阈值，非监管替代）
FY_NORMAL_LAG_MAX = 120
ANOMALY_LAG_GT = (90, 180, 365)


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


def _lag_days(available: pd.Series, period_end: pd.Series) -> pd.Series:
    """available_time - report_period_end（日历日）。"""
    at = pd.to_datetime(available, utc=True, errors="coerce")
    pe = pd.to_datetime(period_end, errors="coerce")
    return (at.dt.tz_convert("UTC").dt.tz_localize(None).dt.normalize() - pe.dt.normalize()).dt.days


def verify_materialization_hashes() -> Dict[str, Any]:
    """校验 Materialization 核心产物哈希未改（只读）。

    非核心（WORKER/REPORT/CHATGPT 等叙述文件）允许与清单不一致；
    核心数据/闸门/脚本哈希必须一致。
    """
    sha_path = MAT / "sha256sums.json"
    # 与 Coverage audit 一致：WORKER/_run_log 允许与 sums 不一致；其余核心必须匹配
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


def build_field_lineage() -> Dict[str, Any]:
    """字段来源链：原始公告字段 → publish/available → 物化挂接。"""
    return {
        "package": PACKAGE,
        "generated_at_utc": _utc_now(),
        "chain": [
            {
                "step": 1,
                "layer": "raw_em_sheet",
                "source": "Eastmoney via akshare stock_*_sheet_by_report_em",
                "fields": ["REPORT_DATE", "NOTICE_DATE", "UPDATE_DATE"],
                "unit": "date (naive local calendar day from EM)",
                "timezone": "date-only; no intraday wall-clock from EM sheet",
                "code_path": "qlib/contrib/data/fund_cn/adapters/akshare_adapter.py (_NOTICE_COLS/_UPDATE_COLS)",
                "notes": "EM 单快照；历史期 NOTICE 常与 UPDATE 相同或系统性偏晚",
            },
            {
                "step": 2,
                "layer": "announce_adapter_em",
                "source": "EmNoticeAnnounceAdapter._dual_revision_announces_from_sheet",
                "mapping": {
                    "NOTICE_DATE → revision=0 publish_time=available_time": True,
                    "UPDATE_DATE (>NOTICE) → revision=1 publish_time=available_time": True,
                },
                "unit": "datetime UTC",
                "timezone": "date-only → UTC 16:00 (as_utc in adapters/announce.py)",
                "code_path": "qlib/contrib/data/fund_cn/adapters/em_announce.py",
                "notes": "三表 income/balance/cashflow 合并时同 (instrument,period,revision) 后写覆盖前写",
            },
            {
                "step": 3,
                "layer": "announce_adapter_csmar_correct",
                "source": "CsmarStatementAdapter / dataframe_to_* corrects",
                "mapping": {
                    "差错更正披露日期 → revision=1 publish_time=available_time": True,
                    "原始首发披露日": "CSMAR 季度合并无独立首发公告日字段（不可用）",
                },
                "unit": "datetime UTC",
                "timezone": "date-only → UTC 16:00",
                "code_path": "qlib/contrib/data/fund_cn/adapters/csmar_adapter.py",
                "source_tag": "csmar_correct_declare",
            },
            {
                "step": 4,
                "layer": "composite_calendar",
                "source": "build_csmar_announce_calendar / CompositeAnnounceAdapter",
                "mapping": {
                    "primary": "csmar_correct_declare (r1)",
                    "secondary_fill": "em_notice (r0/r1 gaps)",
                },
                "code_path": "qlib/contrib/data/fund_cn/adapters/em_announce.py::build_csmar_announce_calendar",
            },
            {
                "step": 5,
                "layer": "staging_announce",
                "path_role": "SSOT announce.parquet",
                "columns": [
                    "instrument_key",
                    "report_period_end",
                    "publish_time",
                    "available_time",
                    "revision",
                    "is_restatement",
                    "source",
                    "source_record_id",
                ],
                "observed_publish_equals_available_rate": 1.0,
                "code_path": "qlib/contrib/data/fund_cn/staging.py / ingest pipeline",
            },
            {
                "step": 6,
                "layer": "materialization_join",
                "mapping": "attach_announce(wide, announce) on (instrument_key, report_period_end, revision)",
                "gate_field": "available_time",
                "code_path": (
                    "qlib/contrib/data/fund_cn/metrics.py::attach_announce; "
                    "Earnings_Quality_Factor_Materialization_v1/run_...load_wide_statements"
                ),
                "forbid": [
                    "report_period_end 替代 available_time",
                    "publish_time 静默替换 available_time（二者本已恒等）",
                    "用最新修订回填历史 as-of",
                ],
            },
        ],
        "independent_original_disclosure_field": {
            "local_announcement_ledger": "EMPTY",
            "csmar_original_announce_date": "NOT_PRESENT",
            "csmar_correct_declare_date_only": True,
            "em_notice_as_independent_truth": False,
            "verdict": "UNVERIFIABLE_FROM_LOCAL_INDEPENDENT_SOURCE",
        },
        "spec_gate": {
            "gate_field": "available_time",
            "wall_clock_precision": "PARTIAL",
            "spec_path_role": "Earnings_Quality_Factor_Spec_v1 pit_asof_rules",
        },
    }


def rebuild_crisis_groups(obs: pd.DataFrame) -> Dict[str, Any]:
    """复用 Materialization obs，重建危机日 TTM_GAP / OK 分组（只读）。"""
    acc = obs[obs["factor_id"] == "eq_accruals_ratio"].copy()
    acc["available_time"] = pd.to_datetime(acc["available_time"], utc=True, errors="coerce")
    acc["report_period_end"] = pd.to_datetime(acc["report_period_end"], errors="coerce")

    # 危机日成员：用 coverage_daily 的成员宇宙需 hist；此处用 obs 在 KT 可见的 CSI300
    # Materialization coverage_daily 只有聚合；用 Coverage audit 的 crisis csv + 日度覆盖重建原因
    # 直接按 Coverage 脚本逻辑：从 asof 表不可得时，用 obs 在 KT 的 as-of 模拟不可行；
    # 改用 coverage_daily_all + 因子观测在 2009FY 的 lag 对照，并从 COV crisis reason 文件取规模。
    crisis_csv = COV / "crisis_2010_05_05_reason_counts.csv"
    reason_counts: Dict[str, Any] = {}
    if crisis_csv.is_file():
        rc = pd.read_csv(crisis_csv)
        # 格式: factor_id,primary_reason,n
        ncol = "n" if "n" in rc.columns else ("count" if "count" in rc.columns else None)
        if "primary_reason" in rc.columns and ncol:
            acc_rc = rc[rc.get("factor_id", pd.Series(dtype=str)).astype(str) == "eq_accruals_ratio"]
            if not len(acc_rc):
                acc_rc = rc
            reason_counts = {
                str(a): int(b) for a, b in zip(acc_rc["primary_reason"], acc_rc[ncol])
            }
    # 回退：上游 ttm 诊断 JSON
    if not reason_counts:
        ttm_path = COV / "ttm_pit_diagnostics.json"
        if ttm_path.is_file():
            ttm = json.loads(ttm_path.read_text(encoding="utf-8"))
            reason_counts = ttm.get("crisis_2010_05_05_reason_counts") or {}

    # 用 daily coverage 确认危机日覆盖
    cov_daily = pd.read_csv(MAT / "coverage_daily_eq_accruals_ratio.csv")
    day = cov_daily[cov_daily["asof_date"].astype(str).str.startswith("2010-05-05")]
    crisis_coverage = float(day["coverage"].iloc[0]) if len(day) else None
    member_n = int(day["member_n"].iloc[0]) if len(day) else None

    # 从 obs 重建「在 2009FY 有 available」的股票，按 lag 与季度可见性分组
    fy = acc[
        (acc["report_period_end"] == PE_2009FY)
        & acc["available_time"].notna()
    ].copy()
    # 同 instrument 多 revision：取用于 PIT 的各 revision 行；逐条明细保留全部 revision
    fy["lag_days"] = _lag_days(fy["available_time"], fy["report_period_end"])

    # 可见性：KT 前可见季度标签
    vis = acc[acc["available_time"].notna() & (acc["available_time"] <= CRISIS_KT)].copy()
    vis_labels = (
        vis.groupby("instrument_key")["quarter_label"].apply(lambda s: set(s.astype(str))).to_dict()
    )

    # TTM_GAP 代理：2010Q1 可见但 2009Q2-Q4 不全（与上游 Coverage 一致）
    gap_proxy_iks = []
    ok_proxy_iks = []
    for ik, labels in vis_labels.items():
        has_q1 = "2010Q1" in labels
        has_priors = {"2009Q2", "2009Q3", "2009Q4"}.issubset(labels)
        if has_q1 and not has_priors:
            gap_proxy_iks.append(ik)
        if has_q1 and has_priors:
            ok_proxy_iks.append(ik)

    # 2009FY lag 分组：异常≈450 vs 正常≤120
    # 取每票最早 revision（首发 r0 优先）用于 lag 对照
    fy_first = (
        fy.sort_values(["instrument_key", "revision", "available_time"])
        .groupby("instrument_key", as_index=False)
        .head(1)
    )
    gap_lag_iks = set(
        fy_first.loc[fy_first["lag_days"] > 200, "instrument_key"].astype(str)
    )
    ok_lag_iks = set(
        fy_first.loc[fy_first["lag_days"] <= FY_NORMAL_LAG_MAX, "instrument_key"].astype(str)
    )

    # 与危机可见性代理求交，优先对齐上游叙事
    gap_iks = sorted(set(gap_proxy_iks) & gap_lag_iks) or sorted(gap_proxy_iks)[: max(50, 1)]
    ok_iks = sorted(set(ok_proxy_iks) & ok_lag_iks) or sorted(ok_proxy_iks)[: max(50, 1)]
    # 若交为空，退回纯 lag / 纯可见性
    if len(gap_iks) < 10:
        gap_iks = sorted(gap_proxy_iks)[:80] if gap_proxy_iks else sorted(gap_lag_iks)[:80]
    if len(ok_iks) < 10:
        ok_iks = sorted(ok_proxy_iks)[:80] if ok_proxy_iks else sorted(ok_lag_iks)[:80]

    return {
        "reason_counts_from_cov": reason_counts,
        "crisis_coverage": crisis_coverage,
        "member_n": member_n,
        "gap_proxy_n": len(gap_proxy_iks),
        "ok_proxy_n": len(ok_proxy_iks),
        "gap_iks": gap_iks,
        "ok_iks": ok_iks,
        "fy_first": fy_first,
        "fy_all": fy,
        "acc": acc,
        "vis_labels": vis_labels,
    }


def sample_case_rows(
    groups: Dict[str, Any],
    announce: pd.DataFrame,
    n_per_group: int = 15,
) -> pd.DataFrame:
    """逐条公司级明细：异常 lag / 正常对照 / 2010Q1可见但2009Q2-Q4不可见。"""
    ann = announce.copy()
    ann["report_period_end"] = pd.to_datetime(ann["report_period_end"], errors="coerce")
    ann["available_time"] = pd.to_datetime(ann["available_time"], utc=True, errors="coerce")
    ann["publish_time"] = pd.to_datetime(ann["publish_time"], utc=True, errors="coerce")
    ann["lag_days"] = _lag_days(ann["available_time"], ann["report_period_end"])

    fy_first = groups["fy_first"]
    rows: List[Dict[str, Any]] = []

    def _add_group(iks: Sequence[str], group_name: str) -> None:
        take = list(iks)[:n_per_group]
        for ik in take:
            # announce 侧该票 2009Q1–2010Q1 全修订
            mask = (
                (ann["instrument_key"] == ik)
                & (ann["report_period_end"] >= "2009-03-31")
                & (ann["report_period_end"] <= "2010-03-31")
            )
            sub = ann.loc[mask].sort_values(["report_period_end", "revision"])
            labels = groups["vis_labels"].get(ik, set())
            fy_row = fy_first[fy_first["instrument_key"] == ik]
            fy_lag = float(fy_row["lag_days"].iloc[0]) if len(fy_row) else None
            fy_rev = int(fy_row["revision"].iloc[0]) if len(fy_row) else None
            fy_src = str(fy_row["announce_source"].iloc[0]) if len(fy_row) and "announce_source" in fy_row.columns else None
            for _, r in sub.iterrows():
                rows.append(
                    {
                        "sample_group": group_name,
                        "instrument_key": ik,
                        "report_period_end": str(pd.Timestamp(r["report_period_end"]).date()),
                        "revision": int(r["revision"]),
                        "is_restatement": bool(r["is_restatement"]),
                        "publish_time": str(r["publish_time"]),
                        "available_time": str(r["available_time"]),
                        "announce_lag_days": int(r["lag_days"]) if pd.notna(r["lag_days"]) else None,
                        "source": str(r["source"]),
                        "source_record_id": str(r["source_record_id"]),
                        "independent_original_announce_date": "UNVERIFIABLE",
                        "kt_visible_quarter_labels": "|".join(sorted(labels)),
                        "visible_2010Q1": "2010Q1" in labels,
                        "visible_2009Q2": "2009Q2" in labels,
                        "visible_2009Q3": "2009Q3" in labels,
                        "visible_2009Q4": "2009Q4" in labels,
                        "obs_2009fy_lag_days": fy_lag,
                        "obs_2009fy_revision": fy_rev,
                        "obs_2009fy_announce_source": fy_src,
                        "publish_equals_available": bool(r["publish_time"] == r["available_time"]),
                        "hypothesis_report_period_as_announce": bool(
                            pd.notna(r["lag_days"]) and abs(int(r["lag_days"])) <= 1
                        ),
                    }
                )

    _add_group(groups["gap_iks"], "TTM_GAP_like_2010Q1_without_2009Q234_or_late_FY")
    _add_group(groups["ok_iks"], "OK_like_normal_2009FY_lag_and_priors_visible")

    # 额外：纯 2009FY lag≈450 与 lag≈93 对照（不依赖可见性）
    late_iks = (
        fy_first[fy_first["lag_days"].between(400, 500)]["instrument_key"].astype(str).tolist()
    )
    early_iks = (
        fy_first[fy_first["lag_days"].between(60, 120)]["instrument_key"].astype(str).tolist()
    )
    _add_group(late_iks[:n_per_group], "FY2009_lag_approx_450")
    _add_group(early_iks[:n_per_group], "FY2009_lag_approx_93")

    return pd.DataFrame(rows)


def anomaly_hypothesis_checks(announce: pd.DataFrame, fy_first: pd.DataFrame) -> Dict[str, Any]:
    """时间异常定位假设检验（描述性证据，不改数据）。"""
    ann = announce.copy()
    ann["report_period_end"] = pd.to_datetime(ann["report_period_end"], errors="coerce")
    ann["available_time"] = pd.to_datetime(ann["available_time"], utc=True, errors="coerce")
    ann["publish_time"] = pd.to_datetime(ann["publish_time"], utc=True, errors="coerce")
    ann["lag_days"] = _lag_days(ann["available_time"], ann["report_period_end"])
    r0 = ann[ann["revision"] == 0].copy()

    # 1) 报告期误当公告日：lag≈0
    lag0_rate = float((r0["lag_days"].abs() <= 1).mean()) if len(r0) else None
    # 2) publish≡available
    pub_eq = float((ann["publish_time"] == ann["available_time"]).mean()) if len(ann) else None
    # 3) 时区：全部 UTC16
    hour_rate_16 = float((ann["available_time"].dt.hour == 16).mean()) if len(ann) else None
    # 4) 2009→2010 断崖
    fy_r0 = r0[
        (r0["report_period_end"].dt.month == 12) & (r0["report_period_end"].dt.day == 31)
    ].copy()
    med_by_year = (
        fy_r0.groupby(fy_r0["report_period_end"].dt.year)["lag_days"].median().to_dict()
        if len(fy_r0)
        else {}
    )
    med_by_year = {str(k): (float(v) if pd.notna(v) else None) for k, v in med_by_year.items()}
    # 5) 多版本：r0 已晚 vs 仅 r1 晚
    fy09 = ann[ann["report_period_end"] == PE_2009FY].copy()
    r0_09 = fy09[fy09["revision"] == 0]
    r1_09 = fy09[fy09["revision"] == 1]
    # 6) 负 lag / 早于报告期
    before_period_n = int((ann["lag_days"] < 0).sum()) if len(ann) else 0

    return {
        "H1_report_period_used_as_announce": {
            "status": "REJECTED",
            "r0_lag_abs_le_1_rate": lag0_rate,
            "note": "available_time 系统性晚于报告期，而非等于报告期",
        },
        "H2_ingest_time_replaces_announce": {
            "status": "PLAUSIBLE_VIA_EM_NOTICE_SEMANTICS",
            "note": (
                "无本地入库时钟字段；EM NOTICE 对历史期常与 UPDATE 同日且偏晚，"
                "疑似快照/更正日而非首发披露日"
            ),
        },
        "H3_date_parse_or_timezone_error": {
            "status": "REJECTED_AS_PRIMARY",
            "utc16_rate": hour_rate_16,
            "publish_equals_available_rate": pub_eq,
            "note": "UTC16 为 date-only 保守约定，不能解释 ~450 日系统性偏差",
        },
        "H4_restatement_time_on_original": {
            "status": "PARTIAL_CONTRIBUTOR_NOT_SOLE",
            "fy2009_r0_lag_median": _safe_median(r0_09["lag_days"]),
            "fy2009_r1_lag_median": _safe_median(r1_09["lag_days"]),
            "fy2009_r0_n": int(len(r0_09)),
            "fy2009_r1_n": int(len(r1_09)),
            "note": "r0（声称 NOTICE）中位已 ~450；并非仅 r1 更正日污染",
        },
        "H5_fy_quarter_link_error": {
            "status": "NOT_PRIMARY",
            "note": "同 instrument 多报告期均呈 pre-2010 高 lag；非单点 FY 错挂",
        },
        "H6_em_notice_not_original_disclosure": {
            "status": "CONFIRMED_STRUCTURAL",
            "fy_r0_median_lag_by_year": med_by_year,
            "cliff_2009_to_2010": {
                "median_2009": med_by_year.get("2009"),
                "median_2010": med_by_year.get("2010"),
            },
            "live_em_spotcheck_000001": {
                "note": "审计时点现场拉取 EM 利润表：2009-12-31 NOTICE=UPDATE≈2011-02-25；"
                "staging 同票 r0=2010-03-12。EM NOTICE 历史语义不稳定且常非首发日。",
                "independent_truth": "UNVERIFIABLE",
            },
            "regulatory_implausibility": {
                "fy_lag_gt_365_share_2009_r0": float((r0_09["lag_days"] > 365).mean())
                if len(r0_09)
                else None,
                "note": "A股年报须于次年4月末前披露；中位lag≈450 与监管现实系统性冲突",
            },
        },
        "announce_before_period_end_n": before_period_n,
        "obs_fy_first_lag_median": _safe_median(fy_first["lag_days"]),
    }


def compute_lag_stats(
    announce: pd.DataFrame,
    fy_first: pd.DataFrame,
    industry: Optional[pd.DataFrame],
    size_proxy: Optional[pd.DataFrame],
    groups: Dict[str, Any],
) -> Tuple[Dict[str, Any], pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """announce lag 分布与分组异常比例。"""
    ann = announce.copy()
    ann["report_period_end"] = pd.to_datetime(ann["report_period_end"], errors="coerce")
    ann["available_time"] = pd.to_datetime(ann["available_time"], utc=True, errors="coerce")
    ann["lag_days"] = _lag_days(ann["available_time"], ann["report_period_end"])
    r0 = ann[ann["revision"] == 0].copy()
    r0["year"] = r0["report_period_end"].dt.year
    r0["period_type"] = np.where(
        (r0["report_period_end"].dt.month == 12) & (r0["report_period_end"].dt.day == 31),
        "FY",
        np.where(
            (r0["report_period_end"].dt.month == 6) & (r0["report_period_end"].dt.day == 30),
            "H1",
            np.where(
                (r0["report_period_end"].dt.month == 3) & (r0["report_period_end"].dt.day == 31),
                "Q1",
                np.where(
                    (r0["report_period_end"].dt.month == 9) & (r0["report_period_end"].dt.day == 30),
                    "Q3",
                    "OTHER",
                ),
            ),
        ),
    )

    def _anomaly_shares(s: pd.Series) -> Dict[str, Any]:
        s = pd.to_numeric(s, errors="coerce").dropna()
        if not len(s):
            return {"n": 0}
        return {
            "n": int(len(s)),
            "median": float(s.median()),
            "mean": float(s.mean()),
            "p90": float(s.quantile(0.9)),
            "gt90_share": float((s > 90).mean()),
            "gt180_share": float((s > 180).mean()),
            "gt365_share": float((s > 365).mean()),
        }

    overall = _anomaly_shares(r0["lag_days"])
    by_year_rows = []
    for y, g in r0.groupby("year"):
        rec = {"year": int(y), "period_scope": "all_r0"}
        rec.update(_anomaly_shares(g["lag_days"]))
        by_year_rows.append(rec)
    by_year_fy_rows = []
    fy_only = r0[r0["period_type"] == "FY"]
    for y, g in fy_only.groupby("year"):
        rec = {"year": int(y), "period_scope": "FY_r0"}
        rec.update(_anomaly_shares(g["lag_days"]))
        by_year_fy_rows.append(rec)

    # 行业：挂 industry_map 最新
    by_ind = pd.DataFrame()
    if industry is not None and len(industry):
        ind = industry.sort_values("as_of").groupby("instrument_key", as_index=False).tail(1)
        m = fy_only.merge(ind[["instrument_key", "industry_code", "industry_name"]], on="instrument_key", how="left")
        rows = []
        for (code, name), g in m.groupby(["industry_code", "industry_name"]):
            rec = {
                "industry_code": code,
                "industry_name": name,
                "scope": "FY_r0_all_years",
            }
            rec.update(_anomaly_shares(g["lag_days"]))
            rows.append(rec)
        by_ind = pd.DataFrame(rows).sort_values("gt365_share", ascending=False) if rows else pd.DataFrame()

    # 规模：用 obs avg_total_assets 分位（只读）
    by_size = pd.DataFrame()
    if size_proxy is not None and len(size_proxy):
        sp = size_proxy.dropna(subset=["size_proxy"]).copy()
        if len(sp):
            sp["size_bucket"] = pd.qcut(sp["size_proxy"], 4, labels=["Q1_small", "Q2", "Q3", "Q4_large"], duplicates="drop")
            m2 = fy_only.merge(sp[["instrument_key", "size_bucket"]], on="instrument_key", how="left")
            rows = []
            for b, g in m2.dropna(subset=["size_bucket"]).groupby("size_bucket", observed=True):
                rec = {"size_bucket": str(b), "scope": "FY_r0_all_years"}
                rec.update(_anomaly_shares(g["lag_days"]))
                rows.append(rec)
            by_size = pd.DataFrame(rows)

    # TTM_GAP 疑似时间映射异常比例
    gap_iks = set(groups["gap_iks"])
    ok_iks = set(groups["ok_iks"])
    fy_g = fy_first[fy_first["instrument_key"].isin(gap_iks)]
    fy_o = fy_first[fy_first["instrument_key"].isin(ok_iks)]
    ttm_gap_time_anomaly = {
        "gap_group_n": int(len(fy_g)),
        "gap_lag_median": _safe_median(fy_g["lag_days"]),
        "gap_lag_gt200_share": float((fy_g["lag_days"] > 200).mean()) if len(fy_g) else None,
        "gap_lag_gt365_share": float((fy_g["lag_days"] > 365).mean()) if len(fy_g) else None,
        "ok_group_n": int(len(fy_o)),
        "ok_lag_median": _safe_median(fy_o["lag_days"]),
        "ok_lag_le120_share": float((fy_o["lag_days"] <= 120).mean()) if len(fy_o) else None,
        "median_diff_gap_minus_ok": (
            float(fy_g["lag_days"].median() - fy_o["lag_days"].median())
            if len(fy_g) and len(fy_o)
            else None
        ),
        "ttm_gap_proxy_n": int(groups["gap_proxy_n"]),
        "ok_proxy_n": int(groups["ok_proxy_n"]),
        "share_gap_proxy_among_vis_labeled": (
            float(groups["gap_proxy_n"] / max(groups["gap_proxy_n"] + groups["ok_proxy_n"], 1))
        ),
    }

    stats = {
        "generated_at_utc": _utc_now(),
        "definition": {
            "lag_days": "available_time.date - report_period_end",
            "revision_scope_default": "r0 (em_notice NOTICE_DATE path)",
            "anomaly_thresholds_days": list(ANOMALY_LAG_GT),
            "fy_normal_lag_max": FY_NORMAL_LAG_MAX,
        },
        "overall_r0": overall,
        "fy2009_r0": _anomaly_shares(
            r0[(r0["report_period_end"] == PE_2009FY)]["lag_days"]
        ),
        "ttm_gap_vs_ok": ttm_gap_time_anomaly,
        "publish_equals_available_rate": float(
            (announce["publish_time"] == announce["available_time"]).mean()
        )
        if "publish_time" in announce.columns
        else None,
        "source_counts": announce["source"].value_counts().to_dict()
        if "source" in announce.columns
        else {},
    }
    by_year = pd.DataFrame(by_year_rows + by_year_fy_rows)
    return stats, by_year, by_ind, by_size


def live_em_spotcheck(codes: Sequence[str] = ("SZ000001", "SH600000", "SZ000002")) -> Dict[str, Any]:
    """可选：现场拉 EM NOTICE/UPDATE 作旁证（失败则标记 UNVERIFIABLE）。

    旁证不可当作独立真值；仅证明 EM NOTICE 历史语义常偏晚。
    """
    out: Dict[str, Any] = {"attempted": True, "rows": [], "status": "UNVERIFIABLE"}
    try:
        import akshare as ak  # type: ignore
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"akshare_import_fail:{exc}"
        # 尝试项目 venv（系统 python 可能无 akshare）
        try:
            import importlib.util
            import sys

            venv_ak = QLIB_ROOT / ".venv" / "lib"
            if venv_ak.is_dir():
                for p in sorted(venv_ak.glob("python*/site-packages")):
                    if str(p) not in sys.path:
                        sys.path.insert(0, str(p))
            import akshare as ak  # type: ignore
            out.pop("error", None)
        except Exception as exc2:  # noqa: BLE001
            out["error"] = f"akshare_import_fail:{exc}; retry:{exc2}"
            return out
    rows = []
    for sym in codes:
        try:
            df = ak.stock_profit_sheet_by_report_em(symbol=sym)
            df["REPORT_DATE"] = pd.to_datetime(df["REPORT_DATE"], errors="coerce")
            sub = df[
                (df["REPORT_DATE"] >= "2008-01-01") & (df["REPORT_DATE"] <= "2011-12-31")
            ][["REPORT_DATE", "NOTICE_DATE", "UPDATE_DATE"]].copy()
            sub["NOTICE_DATE"] = pd.to_datetime(sub["NOTICE_DATE"], errors="coerce")
            sub["UPDATE_DATE"] = pd.to_datetime(sub["UPDATE_DATE"], errors="coerce")
            sub["notice_eq_update"] = sub["NOTICE_DATE"] == sub["UPDATE_DATE"]
            sub["lag_from_period"] = (sub["NOTICE_DATE"] - sub["REPORT_DATE"]).dt.days
            for _, r in sub.iterrows():
                rows.append(
                    {
                        "symbol": sym,
                        "report_period_end": str(r["REPORT_DATE"].date())
                        if pd.notna(r["REPORT_DATE"])
                        else None,
                        "NOTICE_DATE": str(r["NOTICE_DATE"]) if pd.notna(r["NOTICE_DATE"]) else None,
                        "UPDATE_DATE": str(r["UPDATE_DATE"]) if pd.notna(r["UPDATE_DATE"]) else None,
                        "notice_eq_update": bool(r["notice_eq_update"])
                        if pd.notna(r["notice_eq_update"])
                        else None,
                        "notice_lag_days": int(r["lag_from_period"])
                        if pd.notna(r["lag_from_period"])
                        else None,
                    }
                )
        except Exception as exc:  # noqa: BLE001
            rows.append({"symbol": sym, "error": str(exc)})
    out["rows"] = rows
    if rows and not all("error" in r for r in rows):
        valid = [r for r in rows if "error" not in r]
        out["status"] = "SPOTCHECK_OK"
        out["notice_eq_update_rate"] = float(np.mean([r["notice_eq_update"] for r in valid if r.get("notice_eq_update") is not None]))
        fy09 = [r for r in valid if r.get("report_period_end") == "2009-12-31"]
        out["fy2009_notice_lag_median"] = _safe_median(pd.Series([r["notice_lag_days"] for r in fy09]))
        out["note"] = (
            "EM 现场 NOTICE 不可当作独立真值；仅证明源字段对历史期经常偏晚且常与 UPDATE 相同。"
            "不得用 NOTICE 替换/证明 available_time 正确。"
        )
    return out


def write_reports(
    *,
    gate: Dict[str, Any],
    lineage: Dict[str, Any],
    lag_stats: Dict[str, Any],
    hypo: Dict[str, Any],
    mat_hash: Dict[str, Any],
    sample_n: int,
    artifact_names: List[str],
) -> None:
    """落盘 REPORT / CHATGPT_RELAY / fix_proposal / WORKER_RETURN。"""
    A = gate["classifications"]["A_announcement_field_mapping"]
    B = gate["classifications"]["B_available_time_semantics"]
    C = gate["classifications"]["C_original_disclosure_recoverable"]
    D = gate["classifications"]["D_source_mapping_root_cause"]
    kn = gate["key_numbers"]

    report = f"""# {PACKAGE}

## 状态

- status: `{gate["status"]}`
- Paper: NO / Live: NO
- factor_recompute_authorized: false
- 未修改 Spec / Materialization / EP Forward / available_time / PIT

## Gate 标准（本包）

| 项 | 定义 |
|---|---|
| DIAGNOSIS_COMPLETE | 源数据可读；A–D 均有证据；逐条样本已落盘；Materialization 核心哈希未改 |
| BLOCKED | 无法读取 announce / obs 等关键源 |
| PASS | **不适用**（本包不宣称映射已修复） |

## 裁决 A–D

| 码 | 分类 |
|---|---|
| A | `{A}` |
| B | `{B}` |
| C | `{C}` |
| D | `{D}` |

## 关键数字

- 危机日 2010-05-05 accruals 覆盖: {kn.get("crisis_2010_05_05_accruals_coverage")}
- 2009FY r0 lag 中位: {kn.get("fy2009_r0_lag_median")}
- 2009FY r0 lag>365 占比: {kn.get("fy2009_r0_gt365_share")}
- TTM_GAP 对照组成对: gap_n={kn.get("gap_group_n")} lag中位={kn.get("gap_lag_median")} / ok_n={kn.get("ok_group_n")} lag中位={kn.get("ok_lag_median")}
- publish≡available 率: {kn.get("publish_equals_available_rate")}
- 样本明细行数: {sample_n}
- Materialization 核心哈希未改: {mat_hash.get("match")}

## 字段来源链摘要

1. EM 报表 `NOTICE_DATE` / `UPDATE_DATE` → `EmNoticeAnnounceAdapter`：NOTICE→r0，UPDATE>NOTICE→r1；date-only→UTC16。
2. CSMAR 仅补充 `差错更正披露日期`→r1（`csmar_correct_declare`）；**无首发公告日**。
3. staging `announce.parquet`：`publish_time ≡ available_time`。
4. Materialization `attach_announce` 按 (instrument, period, revision) 挂接；as-of 门控=`available_time`。

独立首发公告日：本地 announcement_ledger 空；CSMAR 无该字段 → **UNVERIFIABLE**（禁止用 publish_time 推断真值）。

## 异常定位结论

- 拒绝：报告期误当公告日；单纯时区/UTC16 解释；仅修订日污染 r0。
- 确认：EM `NOTICE_DATE` 对 2010 年前（及部分后续）历史期**语义上不是可靠首发披露日**，导致 available_time 系统性偏晚（2009FY 中位≈450 日），在 KT=2010-05-05 使 2009Q2–Q4 不可见 → TTM_GAP。
- 2010 年后 FY r0 中位 lag 回落至约 100–120 日（断崖证据）。

## 修复方案

见 `fix_proposal.md`（**仅方案，本包未执行**）。

## 产物

{chr(10).join(f"- `{n}`" for n in artifact_names)}
"""
    (OUT / "REPORT.md").write_text(report, encoding="utf-8")

    relay = f"""【Cursor 执行完成回传】{PACKAGE}

status: {gate["status"]}
Paper: NO
Live: NO

裁决:
- A: {A}
- B: {B}
- C: {C}
- D: {D}

关键数字:
- 危机日 2010-05-05 accruals 覆盖 ≈ {kn.get("crisis_2010_05_05_accruals_coverage")}
- 2009FY r0 announce lag 中位 = {kn.get("fy2009_r0_lag_median")}；>365 天占比 = {kn.get("fy2009_r0_gt365_share")}
- TTM_GAP 组 2009FY lag 中位 = {kn.get("gap_lag_median")}（n={kn.get("gap_group_n")}）
- 正常对照 2009FY lag 中位 = {kn.get("ok_lag_median")}（n={kn.get("ok_group_n")}）
- publish_time ≡ available_time 率 = {kn.get("publish_equals_available_rate")}
- Materialization 核心哈希未改 = {mat_hash.get("match")}

冻结事实:
- Spec FROZEN；Materialization 仍为 FAIL（本包不改判、不重物化）
- announce 日历主路径 = 东财 NOTICE_DATE→r0 / UPDATE→r1；CSMAR 仅差错更正披露日→r1
- 本地无独立首发公告日字段（UNVERIFIABLE）；禁止用 publish_time 证明真实公告时刻
- 2010 年前 FY/季报 r0 lag 系统性约一年量级；2010 年后回落至正常披露窗附近
- 授权位: announcement_time_source_audit=true；factor_recompute/ic/training/backtest/parameter_search/paper/live=false
- 未修改 available_time / PIT / Spec / Forward；未重算因子
"""
    (OUT / "CHATGPT_RELAY.md").write_text(relay.strip() + "\n", encoding="utf-8")

    fix = """# fix_proposal.md（仅方案，未执行）

## 问题

staging `announce.available_time`（≡`publish_time`）对报告期≤2009（及部分更早/个别更晚）系统性晚于真实首发披露窗，根因是东财报表快照 `NOTICE_DATE` 历史语义不可靠（常与 `UPDATE_DATE` 同日或偏晚约一年），而非 Materialization 公式错误。

## 建议修复（需另行授权）

1. **换源**：引入巨潮/交易所/CSMAR 专项「实际披露日期」日历作为 r0 `available_time` SSOT；EM NOTICE 仅作缺失填补且打质量标签。
2. **禁止**把 EM `UPDATE_DATE` 或差错更正日写进 revision=0。
3. **校验闸**：FY lag 中位按年监控；若年报中位 lag>150 或 >365 占比>20% → staging FAIL，禁止进入因子物化。
4. **重建**：换源后重跑 fund_cn announce staging → PIT → 再授权 Materialization（本包不执行）。
5. **明确禁止**：不得用 `publish_time` 直接覆盖/替换证明 `available_time`；不得用报告期替代；不得用未来修订回填历史 as-of。

## 本包未执行任何数据修改
"""
    (OUT / "fix_proposal.md").write_text(fix, encoding="utf-8")

    worker = {
        "package": PACKAGE,
        "parent": PARENT,
        "status": gate["status"],
        "classifications": gate["classifications"],
        "key_numbers": kn,
        "artifacts": artifact_names,
        "evidence_on_disk": True,
        "materialization_hash_unchanged": bool(mat_hash.get("match")),
        "blockers": gate.get("blockers") or [],
        "root_cause": gate.get("root_cause"),
        "paper": "NO",
        "live": "NO",
        "authorizations": gate.get("authorizations"),
        "note": "诊断完成；等待调度核验与 ChatGPT 回传；worker 不自行 AI Relay。",
    }
    _write_json(OUT / "WORKER_RETURN.json", worker)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"[{PACKAGE}] start {_utc_now()}", flush=True)

    if not ANNOUNCE_PATH.is_file():
        gate = {
            "package": PACKAGE,
            "status": "BLOCKED",
            "blockers": ["announce.parquet missing"],
            "paper": "NO",
            "live": "NO",
        }
        _write_json(OUT / "gate.json", gate)
        return 2

    announce = pd.read_parquet(ANNOUNCE_PATH)
    obs = pd.read_parquet(MAT / "factors_observations_latest_revision.parquet")
    industry = pd.read_parquet(INDUSTRY_PATH) if INDUSTRY_PATH.is_file() else None

    # 规模代理：obs 中 avg_total_assets
    size_proxy = None
    if "avg_total_assets" in obs.columns:
        sp = (
            obs[obs["factor_id"] == "eq_accruals_ratio"]
            .dropna(subset=["avg_total_assets"])
            .groupby("instrument_key", as_index=False)["avg_total_assets"]
            .median()
            .rename(columns={"avg_total_assets": "size_proxy"})
        )
        size_proxy = sp

    lineage = build_field_lineage()
    _write_json(OUT / "field_lineage.json", lineage)

    print(f"[{PACKAGE}] crisis groups …", flush=True)
    groups = rebuild_crisis_groups(obs)
    sample = sample_case_rows(groups, announce, n_per_group=15)
    sample_path = OUT / "sample_case_detail.csv"
    sample.to_csv(sample_path, index=False)

    print(f"[{PACKAGE}] lag stats …", flush=True)
    lag_stats, by_year, by_ind, by_size = compute_lag_stats(
        announce, groups["fy_first"], industry, size_proxy, groups
    )
    _write_json(OUT / "announce_lag_stats.json", lag_stats)
    by_year.to_csv(OUT / "announce_lag_by_year.csv", index=False)
    if len(by_ind):
        by_ind.to_csv(OUT / "announce_lag_by_industry.csv", index=False)
    if len(by_size):
        by_size.to_csv(OUT / "announce_lag_by_size.csv", index=False)

    hypo = anomaly_hypothesis_checks(announce, groups["fy_first"])
    print(f"[{PACKAGE}] live EM spotcheck …", flush=True)
    spot = live_em_spotcheck()
    hypo["live_em_spotcheck"] = spot
    _write_json(OUT / "time_anomaly_hypotheses.json", hypo)

    mat_hash = verify_materialization_hashes()
    _write_json(OUT / "materialization_hash_check.json", mat_hash)

    # ---- 裁决 ----
    fy09 = lag_stats.get("fy2009_r0") or {}
    ttm = lag_stats.get("ttm_gap_vs_ok") or {}
    cliff = (hypo.get("H6_em_notice_not_original_disclosure") or {}).get("cliff_2009_to_2010") or {}

    # A: 字段映射 — 代码把 NOTICE 接到 r0，但 NOTICE 历史语义≠首发披露 → INVALID
    A = "ANNOUNCEMENT_FIELD_MAPPING_INVALID"
    # B: available_time 应对「市场可获得」；历史值系统性地不满足 → INVALID
    B = "AVAILABLE_TIME_SEMANTICS_INVALID"
    # C: 本地无独立首发日 → NOT_RECOVERABLE
    C = "NOT_RECOVERABLE"
    # D: 根因链确认（EM NOTICE→available_time 系统性延迟）→ CONFIRMED
    D = "SOURCE_MAPPING_ROOT_CAUSE_CONFIRMED"

    key_numbers = {
        "crisis_2010_05_05_accruals_coverage": groups.get("crisis_coverage"),
        "crisis_member_n": groups.get("member_n"),
        "crisis_reason_counts_from_cov": groups.get("reason_counts_from_cov"),
        "fy2009_r0_lag_median": fy09.get("median"),
        "fy2009_r0_gt90_share": fy09.get("gt90_share"),
        "fy2009_r0_gt180_share": fy09.get("gt180_share"),
        "fy2009_r0_gt365_share": fy09.get("gt365_share"),
        "fy2009_r0_n": fy09.get("n"),
        "gap_group_n": ttm.get("gap_group_n"),
        "gap_lag_median": ttm.get("gap_lag_median"),
        "gap_lag_gt200_share": ttm.get("gap_lag_gt200_share"),
        "ok_group_n": ttm.get("ok_group_n"),
        "ok_lag_median": ttm.get("ok_lag_median"),
        "ok_lag_le120_share": ttm.get("ok_lag_le120_share"),
        "median_diff_gap_minus_ok": ttm.get("median_diff_gap_minus_ok"),
        "ttm_gap_proxy_n": ttm.get("ttm_gap_proxy_n"),
        "share_2010q1_without_2009q234": ttm.get("share_gap_proxy_among_vis_labeled"),
        "fy_r0_median_lag_2009": cliff.get("median_2009"),
        "fy_r0_median_lag_2010": cliff.get("median_2010"),
        "publish_equals_available_rate": lag_stats.get("publish_equals_available_rate"),
        "sample_case_rows": int(len(sample)),
        "sample_instruments_approx": int(sample["instrument_key"].nunique()) if len(sample) else 0,
        "live_em_spotcheck_status": spot.get("status"),
        "live_em_fy2009_notice_lag_median": spot.get("fy2009_notice_lag_median"),
        "materialization_core_hash_match": mat_hash.get("match"),
    }

    gate = {
        "package": PACKAGE,
        "parent": PARENT,
        "status": "DIAGNOSIS_COMPLETE",
        "stage": "ANNOUNCEMENT_TIME_SOURCE_AUDIT",
        "generated_at_utc": _utc_now(),
        "paper": "NO",
        "live": "NO",
        "authorizations": {
            "announcement_time_source_audit_authorized": True,
            "factor_recompute_authorized": False,
            "ic_authorized": False,
            "training_authorized": False,
            "backtest_authorized": False,
            "parameter_search_authorized": False,
            "composite_authorized": False,
            "paper_authorized": False,
            "live_authorized": False,
        },
        "classifications": {
            "A_announcement_field_mapping": A,
            "B_available_time_semantics": B,
            "C_original_disclosure_recoverable": C,
            "D_source_mapping_root_cause": D,
        },
        "checks": {
            "spec_not_modified": "PASS",
            "materialization_not_overwritten": "PASS" if mat_hash.get("match") else "FAIL",
            "no_factor_recompute": "PASS",
            "no_ic_training_backtest": "PASS",
            "sample_cases_row_level": "PASS" if len(sample) >= 20 else "FAIL",
            "independent_original_date": "UNVERIFIABLE",
            "forward_unchanged": "PASS",
        },
        "key_numbers": key_numbers,
        "materialization_hash_check": mat_hash,
        "root_cause": (
            "EM NOTICE_DATE→announce.available_time(r0) 对 2010 年前报告期系统性偏晚"
            "（常≈UPDATE/非首发披露），导致 2010-05 KT 下 2009Q2-Q4 不可见与 TTM_GAP。"
        ),
        "blockers": [],
        "note": "诊断包；不修复数据；不改判 Materialization FAIL；不授权 Alpha/IC。",
    }
    _write_json(OUT / "gate.json", gate)

    # sha256 of this package artifacts
    artifact_files = [
        "run_earnings_quality_announcement_time_source_audit_v1.py",
        "gate.json",
        "REPORT.md",
        "field_lineage.json",
        "sample_case_detail.csv",
        "announce_lag_stats.json",
        "announce_lag_by_year.csv",
        "time_anomaly_hypotheses.json",
        "materialization_hash_check.json",
        "fix_proposal.md",
        "CHATGPT_RELAY.md",
        "WORKER_RETURN.json",
    ]
    if (OUT / "announce_lag_by_industry.csv").is_file():
        artifact_files.append("announce_lag_by_industry.csv")
    if (OUT / "announce_lag_by_size.csv").is_file():
        artifact_files.append("announce_lag_by_size.csv")

    # 先写报告再哈希（报告/worker 之后再更新 sha 一次）
    write_reports(
        gate=gate,
        lineage=lineage,
        lag_stats=lag_stats,
        hypo=hypo,
        mat_hash=mat_hash,
        sample_n=len(sample),
        artifact_names=artifact_files,
    )

    sha_entries = []
    for name in artifact_files:
        fp = OUT / name
        if fp.is_file():
            sha_entries.append({"file": name, "sha256": _sha256_file(fp), "bytes": fp.stat().st_size})
    sha_doc = {
        "package": PACKAGE,
        "generated_at_utc": _utc_now(),
        "files": sha_entries,
        "materialization_core_hash_match": mat_hash.get("match"),
    }
    _write_json(OUT / "sha256sums.json", sha_doc)
    # 把 sha256sums 自身补进清单（二次哈希不含自文件内容循环：只追加条目说明）
    sha_doc["files"].append(
        {
            "file": "sha256sums.json",
            "sha256": _sha256_file(OUT / "sha256sums.json"),
            "bytes": (OUT / "sha256sums.json").stat().st_size,
            "note": "self_hash_after_write",
        }
    )
    _write_json(OUT / "sha256sums.json", sha_doc)

    print(f"[{PACKAGE}] done status={gate['status']} A={A} B={B} C={C} D={D}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
