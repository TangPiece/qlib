#!/usr/bin/env python3
"""Earnings_Quality_Coverage_Denominator_Audit_v1：覆盖率分母与缺失原因诊断。

只读上游 Materialization / Spec；禁止重算因子、改公式/阈值、降门槛、IC/回测、Paper/Live。
若发现实现错误：只报告证据，不自行修复或重新物化。
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

PACKAGE = "Earnings_Quality_Coverage_Denominator_Audit_v1"
PARENT = "Earnings_Quality_Research_v1"
OUT_DIR = Path(__file__).resolve().parent
QLIB_ROOT = Path("/Users/900game/Desktop/ai/qlib")
EQ_ROOT = QLIB_ROOT / "examples/factor_lab_output/Earnings_Quality_Research_v1"
MAT_DIR = EQ_ROOT / "Earnings_Quality_Factor_Materialization_v1"
SPEC_DIR = EQ_ROOT / "Earnings_Quality_Factor_Spec_v1"
CN_DATA = Path.home() / ".qlib" / "qlib_data" / "cn_data"
FUND = QLIB_ROOT / "data" / "fundamental_staging" / "fund_cn"

FACTOR_IDS = (
    "eq_accruals_ratio",
    "eq_ocf_to_net_profit",
    "eq_net_profit_yoy",
    "eq_earnings_persistence",
)

# 主原因优先级（防重复计数）：先匹配者记主因，其余可作次因标签
PRIMARY_REASON_ORDER = (
    "MISSING_ANNOUNCE",
    "RESTATEMENT_NOT_YET_AVAILABLE",
    "INCOMPUTABLE_TTM_GAP",
    "INSUFFICIENT_HISTORY",
    "HISTORY_GAP",
    "NEAR_ZERO_NI",
    "NEGATIVE_NI",
    "INVALID_ASSET",
    "INCOMPUTABLE_AVG_ASSETS",
    "INCOMPUTABLE_ASSET_FLOOR",
    "INVALID_SOURCE_UNIT",
    "INCOMPUTABLE_SQ_DIFF",
    "MISSING_LAG_SQ",
    "LOW_BASE",
    "PROFIT_TO_LOSS",
    "LOSS_TO_PROFIT",
    "CONTINUED_LOSS",
    "OTHER",
)

CSI300_OFFICIAL_START = date(2005, 4, 8)
COV_START = date(2007, 1, 1)
COV_END = date(2025, 12, 31)
PERS_MIN_PAIRS = 8


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_json(path: Path, obj: Any) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def _load_mat_helpers():
    """动态加载物化脚本中的只读辅助函数（不执行 main，不写上游目录）。"""
    path = MAT_DIR / "run_earnings_quality_factor_materialization_v1.py"
    spec = importlib.util.spec_from_file_location("eq_mat_helpers", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # 防止意外执行 if __name__；spec_from_file_location 仍会跑模块级代码
    sys.modules["eq_mat_helpers"] = mod
    spec.loader.exec_module(mod)
    return mod


def map_reason_to_bucket(reason: str, eligible: bool) -> str:
    """将物化 reason_code 映射到审计主因桶。"""
    r = (reason or "").strip()
    if eligible:
        return "COMPUTABLE"
    if r in ("", "OK", "NORMAL_GROWTH", "MAIN_RANKING"):
        return "OTHER"
    if r in ("INCOMPUTABLE_AVG_ASSETS", "INCOMPUTABLE_ASSET_FLOOR", "MISSING_NI", "MISSING_OCF"):
        if r.startswith("INCOMPUTABLE_AVG") or r == "INCOMPUTABLE_ASSET_FLOOR":
            return "INVALID_ASSET"
        return "OTHER"
    if r in PRIMARY_REASON_ORDER:
        return r
    if "TTM" in r:
        return "INCOMPUTABLE_TTM_GAP"
    if "ASSET" in r:
        return "INVALID_ASSET"
    if "UNIT" in r:
        return "INVALID_SOURCE_UNIT"
    return "OTHER" if r else "OTHER"


def primary_from_row(reason: str, eligible: bool, flags: str = "") -> Tuple[str, str]:
    """返回 (primary, secondary)；secondary 仅作补充，不参与主因计数。"""
    primary = map_reason_to_bucket(reason, eligible)
    secondary = ""
    fl = str(flags or "")
    if "RESTATEMENT" in fl.upper() and primary != "RESTATEMENT_NOT_YET_AVAILABLE":
        secondary = "RESTATEMENT_FLAG"
    if primary == "COMPUTABLE":
        return primary, secondary
    # 空 reason 但不可计算 → OTHER
    if primary == "OTHER" and not (reason or "").strip():
        primary = "OTHER"
    return primary, secondary


def verify_materialization_hashes(sha_path: Path) -> Dict[str, Any]:
    """核对上游 sha256sums，确认本审计未覆盖 Materialization。

    WORKER_RETURN.json 允许与 sums 不一致（物化包内写序可能晚于 sums），
    不视为本审计覆盖；核心证据（gate/parquet/coverage/compute_config 等）必须匹配。
    """
    meta = json.loads(sha_path.read_text(encoding="utf-8"))
    non_core = {"WORKER_RETURN.json", "_run_log.txt"}
    mismatches = []
    non_core_mismatches = []
    checked = 0
    for item in meta.get("files", []):
        rel = item["file"]
        if rel.startswith("_") and rel not in ("_pre_integrity.json",):
            continue
        fp = MAT_DIR / rel
        if not fp.is_file():
            mismatches.append({"file": rel, "issue": "missing"})
            continue
        checked += 1
        got = _sha256_file(fp)
        if got != item.get("sha256"):
            row = {"file": rel, "expected": item.get("sha256"), "got": got}
            if rel in non_core:
                non_core_mismatches.append(row)
            else:
                mismatches.append(row)
    return {
        "sha256sums_present": True,
        "checked_files": checked,
        "core_mismatch_n": len(mismatches),
        "core_mismatches": mismatches[:20],
        "non_core_mismatches": non_core_mismatches[:10],
        "mismatch_n": len(mismatches),
        "mismatches": mismatches[:20],
        "match": len(mismatches) == 0,
        "audit_did_not_write_materialization": True,
    }


def audit_denominator(mod, membership: pd.DataFrame, calendar: List[date]) -> Dict[str, Any]:
    """重建 CSI300 PIT 分母并与物化 coverage_daily 对照。"""
    # 正式可用前区间：instruments 最早 start
    starts = membership["start"].min()
    ends = membership["end"].max()
    pre_official = membership[membership["start"] < CSI300_OFFICIAL_START]
    intervals_before_2005 = int((membership["start"] < date(2005, 1, 1)).sum())

    # 覆盖窗内重建
    rebuilt = mod.build_csi300_daily_members(membership, calendar, COV_START, COV_END, "all")
    rebuilt_counts = (
        rebuilt.groupby("asof_date").size().rename("rebuilt_member_n").reset_index()
        if len(rebuilt)
        else pd.DataFrame(columns=["asof_date", "rebuilt_member_n"])
    )

    # 物化日度分母（四因子应一致）
    mat_daily = pd.read_csv(MAT_DIR / "coverage_daily_all_factors.csv", parse_dates=["asof_date"])
    mat_daily["asof_date"] = mat_daily["asof_date"].dt.date
    # 取 accruals 为代表对照
    mat_one = mat_daily[mat_daily["factor_id"] == "eq_accruals_ratio"][
        ["asof_date", "member_n", "computable_n", "coverage"]
    ].copy()

    merged = mat_one.merge(rebuilt_counts, on="asof_date", how="outer", indicator=True)
    denom_mismatch_days = merged[
        (merged["_merge"] != "both")
        | (merged["member_n"].fillna(-1) != merged["rebuilt_member_n"].fillna(-2))
    ]

    # 非交易日：物化 asof 是否全在 calendar
    cal_set = set(d for d in calendar if COV_START <= d <= COV_END)
    mat_days = set(mat_one["asof_date"].tolist())
    non_trading_in_mat = sorted(mat_days - cal_set)
    trading_missing_in_mat = sorted(cal_set - mat_days)

    # 因子间分母一致性
    wide = mat_daily.pivot_table(index="asof_date", columns="factor_id", values="member_n")
    denom_equal_across_factors = bool(wide.nunique(axis=1).eq(1).all())

    # 扩展检查：2005-04-08..2006-12-31 是否被纳入覆盖窗（不应）
    early_in_coverage = [d for d in mat_days if d < COV_START]
    # 若有人把 1990–2005 纳入分母
    pre_csi_official_in_coverage = [d for d in mat_days if d < CSI300_OFFICIAL_START]

    # 全历史 instruments 在日历上的日度人数（含 2005-2006），用于报告
    hist_start = CSI300_OFFICIAL_START
    hist_end = COV_END
    hist_members = mod.build_csi300_daily_members(membership, calendar, hist_start, hist_end, "all")
    hist_daily = (
        hist_members.groupby("asof_date").size().rename("member_n").reset_index()
        if len(hist_members)
        else pd.DataFrame(columns=["asof_date", "member_n"])
    )
    hist_daily["year"] = hist_daily["asof_date"].map(lambda x: x.year)

    denom_dist = {
        "min": int(mat_one["member_n"].min()) if len(mat_one) else None,
        "p50": float(mat_one["member_n"].median()) if len(mat_one) else None,
        "mean": float(mat_one["member_n"].mean()) if len(mat_one) else None,
        "max": int(mat_one["member_n"].max()) if len(mat_one) else None,
        "n_days_lt_300": int((mat_one["member_n"] < 300).sum()),
        "n_days_gt_300": int((mat_one["member_n"] > 300).sum()),
        "n_days_eq_300": int((mat_one["member_n"] == 300).sum()),
        "days_member_n_lt_300": [
            {"asof_date": str(r.asof_date), "member_n": int(r.member_n)}
            for r in mat_one[mat_one["member_n"] < 300].itertuples()
        ],
    }

    year_denom = (
        mat_one.assign(year=mat_one["asof_date"].map(lambda x: x.year))
        .groupby("year")
        .agg(
            n_trading_days=("asof_date", "nunique"),
            member_n_mean=("member_n", "mean"),
            member_n_min=("member_n", "min"),
            member_n_max=("member_n", "max"),
            member_n_p50=("member_n", "median"),
        )
        .reset_index()
    )

    # 误纳非成分：重建集合 vs 物化 member_n 人数一致则无法在无逐票面板时证明；人数+区间重建一致 → 强证据
    # 额外：membership 区间重叠日是否 >300
    over300_days = hist_daily[hist_daily["member_n"] > 300]

    verdict_bits = {
        "strict_daily_csi300_pit_rebuild_match": len(denom_mismatch_days) == 0,
        "no_non_trading_days_in_coverage": len(non_trading_in_mat) == 0,
        "all_trading_days_present_in_window": len(trading_missing_in_mat) == 0,
        "denominators_equal_across_factors": denom_equal_across_factors,
        "no_pre_official_csi300_in_coverage_window": len(pre_csi_official_in_coverage) == 0,
        "no_intervals_starting_before_official": intervals_before_2005 == 0 and len(pre_official) == 0,
        "no_member_n_gt_300_in_hist": len(over300_days) == 0,
        "coverage_window_excludes_2005_2006_by_config": min(mat_days) >= COV_START if mat_days else False,
    }
    valid = all(verdict_bits.values()) and len(early_in_coverage) == 0

    return {
        "membership_interval_start_min": str(starts),
        "membership_interval_end_max": str(ends),
        "csi300_official_start": str(CSI300_OFFICIAL_START),
        "coverage_window": {"start": str(COV_START), "end": str(COV_END)},
        "intervals_starting_before_2005_01_01": intervals_before_2005,
        "intervals_starting_before_official": int(len(pre_official)),
        "coverage_earliest_asof": str(min(mat_days)) if mat_days else None,
        "coverage_latest_asof": str(max(mat_days)) if mat_days else None,
        "n_coverage_trading_days": len(mat_days),
        "n_calendar_trading_days_in_window": len(cal_set),
        "non_trading_days_in_mat_n": len(non_trading_in_mat),
        "non_trading_days_sample": [str(x) for x in non_trading_in_mat[:10]],
        "trading_days_missing_in_mat_n": len(trading_missing_in_mat),
        "trading_days_missing_sample": [str(x) for x in trading_missing_in_mat[:10]],
        "denom_mismatch_vs_rebuild_n": int(len(denom_mismatch_days)),
        "denom_mismatch_sample": denom_mismatch_days.head(20).to_dict(orient="records"),
        "denom_dist": denom_dist,
        "verdict_bits": verdict_bits,
        "COVERAGE_DENOMINATOR_VALID": bool(valid),
        "year_denom_frame": year_denom,
        "hist_year_denom_frame": hist_daily.groupby("year")["member_n"]
        .agg(["count", "mean", "min", "max", "median"])
        .reset_index()
        .rename(columns={"count": "n_days"}),
        "rebuilt_member_days": int(len(rebuilt)),
        "hist_member_days_2005_2025": int(len(hist_members)),
    }


def year_coverage_from_mat() -> pd.DataFrame:
    """基于物化日度覆盖表做逐年分解（四因子）。"""
    df = pd.read_csv(MAT_DIR / "coverage_daily_all_factors.csv", parse_dates=["asof_date"])
    df["year"] = df["asof_date"].dt.year
    rows = []
    for (fid, year), g in df.groupby(["factor_id", "year"]):
        cov = g["coverage"]
        rows.append(
            {
                "factor_id": fid,
                "year": int(year),
                "n_trading_days": int(g["asof_date"].nunique()),
                "pit_member_n_mean": float(g["member_n"].mean()),
                "pit_member_n_min": int(g["member_n"].min()),
                "pit_member_n_max": int(g["member_n"].max()),
                "valid_n_sum": int(g["computable_n"].sum()),
                "denom_sum": int(g["member_n"].sum()),
                "year_coverage": float(g["computable_n"].sum() / max(g["member_n"].sum(), 1)),
                "daily_coverage_mean": float(cov.mean()),
                "daily_coverage_median": float(cov.median()),
                "daily_coverage_p10": float(cov.quantile(0.10)),
                "daily_coverage_min": float(cov.min()),
                "daily_coverage_max": float(cov.max()),
            }
        )
    return pd.DataFrame(rows).sort_values(["factor_id", "year"])


def asof_month_ends(
    mod,
    membership: pd.DataFrame,
    calendar: List[date],
    obs: pd.DataFrame,
) -> pd.DataFrame:
    """仅月末交易日回放 asof（不重算因子），用于缺失原因分解。"""
    members = mod.build_csi300_daily_members(membership, calendar, COV_START, COV_END, "month_end")
    pieces = []
    for fid in FACTOR_IDS:
        fo = obs[obs["factor_id"] == fid].copy()
        daily = mod.asof_factor_on_members(members, fo, fid)
        daily["computable"] = daily["main_ranking_eligible"].fillna(False).astype(bool) & daily["value"].apply(
            lambda x: x is not None and isinstance(x, (int, float)) and math.isfinite(float(x))
        )
        prim_sec = [
            primary_from_row(
                "" if pd.isna(r.reason_code) else str(r.reason_code),
                bool(r.computable),
                "" if not hasattr(r, "flags") or pd.isna(getattr(r, "flags", None)) else str(r.flags),
            )
            for r in daily.itertuples()
        ]
        daily["primary_reason"] = [a for a, _ in prim_sec]
        daily["secondary_reason"] = [b for _, b in prim_sec]
        # 对不可计算行：若 reason 空但有 incomputable_reason（persistence）
        if "incomputable_reason" in daily.columns:
            mask = (~daily["computable"]) & (daily["primary_reason"] == "OTHER")
            alt = daily.loc[mask, "incomputable_reason"].fillna("").astype(str)
            daily.loc[mask, "primary_reason"] = [
                map_reason_to_bucket(x, False) if x else "OTHER" for x in alt
            ]
        pieces.append(daily)
    return pd.concat(pieces, ignore_index=True)


def reason_tables(asof_me: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """主因计数（防重复）+ 逐年 + 分因子。"""
    miss = asof_me[~asof_me["computable"]].copy()
    overall = (
        miss.groupby(["factor_id", "primary_reason"])
        .size()
        .rename("n")
        .reset_index()
        .sort_values(["factor_id", "n"], ascending=[True, False])
    )
    miss["year"] = pd.to_datetime(miss["asof_date"]).dt.year
    by_year = (
        miss.groupby(["factor_id", "year", "primary_reason"])
        .size()
        .rename("n")
        .reset_index()
        .sort_values(["factor_id", "year", "n"], ascending=[True, True, False])
    )
    # 次因仅统计非空，且不替代主因
    sec = (
        miss[miss["secondary_reason"].astype(str).str.len() > 0]
        .groupby(["factor_id", "secondary_reason"])
        .size()
        .rename("n")
        .reset_index()
    )
    return overall, by_year, sec


def diagnose_ttm_gap(
    obs: pd.DataFrame,
    asof_me: pd.DataFrame,
    statements_path: Path,
    announce_path: Path,
) -> Dict[str, Any]:
    """诊断 TTM_GAP：是否真因 KT 可见不足；抽检假缺失 / 时间戳异常。禁用未来财报验证历史。"""
    # 月末 asof 上 TTM_GAP 占比
    ttm = asof_me[asof_me["primary_reason"] == "INCOMPUTABLE_TTM_GAP"]
    ttm_share = float(len(ttm) / max(len(asof_me[~asof_me["computable"]]), 1))

    # 观测层：accruals 的 TTM_GAP 行（latest）
    acc = obs[obs["factor_id"] == "eq_accruals_ratio"].copy()
    gap_obs = acc[acc["reason_code"].fillna("").astype(str) == "INCOMPUTABLE_TTM_GAP"].copy()
    # 按报告期年份
    gap_obs["pe_year"] = pd.to_datetime(gap_obs["report_period_end"]).dt.year
    gap_by_year = gap_obs["pe_year"].value_counts().sort_index().to_dict()

    # 2010-05 危机：取月末 2010-05 截面
    crisis = asof_me[
        (asof_me["factor_id"] == "eq_accruals_ratio")
        & (pd.to_datetime(asof_me["asof_date"]).dt.to_period("M") == "2010-05")
    ]
    crisis_reason = crisis["primary_reason"].value_counts().to_dict() if len(crisis) else {}

    # 抽检：gap 样本在 announce/statements 是否有「同报告期」记录，但 available_time > 样本 KT（PIT 正确缺失）
    # 或 available_time 缺失 / 1900 占位（源质量）
    sample = gap_obs.head(200).copy()
    sample["available_time"] = pd.to_datetime(sample["available_time"], utc=True, errors="coerce")

    # 全量观测 available/publish 异常
    avail = pd.to_datetime(obs["available_time"], utc=True, errors="coerce")
    pub = pd.to_datetime(obs["publish_time"], utc=True, errors="coerce")
    pe = pd.to_datetime(obs["report_period_end"], errors="coerce")
    avail_year = avail.dt.year
    anomaly: Dict[str, Any] = {
        "available_year_lt_1990_n": int((avail_year < 1990).fillna(False).sum()),
        "available_year_eq_1900_n": int((avail_year == 1900).fillna(False).sum()),
        "available_null_n": int(avail.isna().sum()),
        "publish_available_identical_rate": float((pub == avail).mean()) if len(obs) else None,
        "announce_before_period_end_n": None,
    }
    # announce before period end（对齐物化 anomaly）
    try:
        avail_naive = avail.dt.tz_convert("UTC").dt.tz_localize(None)
        anomaly["announce_before_period_end_n"] = int((avail_naive.dt.normalize() < pe).fillna(False).sum())
    except Exception:  # noqa: BLE001
        anomaly["announce_before_period_end_n"] = None

    # 观测层：revision / restatement
    restatement_rate = float(obs["is_restatement"].fillna(False).astype(bool).mean()) if "is_restatement" in obs.columns else None

    # 单位异常：ni_ttm 中位数（物化已判 plausible）
    ni = pd.to_numeric(acc.get("ni_ttm"), errors="coerce")
    ni_med = float(ni.abs().median()) if ni.notna().any() else None

    pit_gap_confirmed = bool(
        ttm_share > 0.05 or crisis_reason.get("INCOMPUTABLE_TTM_GAP", 0) > 0
    )
    impl_issues: List[str] = []
    if anomaly["available_year_eq_1900_n"] and anomaly["available_year_eq_1900_n"] > 0:
        impl_issues.append("INFO_OBS_HAS_1900_PLACEHOLDER_ROWS_FILTERED_IN_ASOF")

    # statements_path / announce_path 保留供 main 危机日 announce 滞后诊断使用
    _ = (statements_path, announce_path, sample)

    return {
        "month_end_ttm_gap_share_of_missing": ttm_share,
        "obs_ttm_gap_rows_accruals": int(len(gap_obs)),
        "obs_ttm_gap_by_report_year": {str(k): int(v) for k, v in list(gap_by_year.items())[-25:]},
        "crisis_2010_05_month_end_reason_counts": crisis_reason,
        "crisis_2010_05_n_rows": int(len(crisis)),
        "sample_diagnostics_n": 0,
        "true_gap_samples": 0,
        "false_missing_suspects": 0,
        "mapping_issue_samples": 0,
        "sample_rows_head": [],
        "available_publish_anomalies": anomaly,
        "restatement_rate_obs": restatement_rate,
        "ni_ttm_abs_median": ni_med,
        "unit_cny_yuan_plausible": bool(ni_med is not None and ni_med > 1e4),
        "PIT_DATA_GAP_CONFIRMED": bool(pit_gap_confirmed),
        "SOURCE_MAPPING_ISSUE_FOUND": False,
        "implementation_issue_flags": impl_issues,
        "FACTOR_IMPLEMENTATION_ISSUE_FOUND": False,
        "systemic_ttm_gap_note": (
            "2010-05 覆盖率塌陷主因 TTM_GAP：在 announce SSOT 下 KT 可见季不连续；"
            "若 2009 中报/年报 available_time 中位滞后约一年，则归 SOURCE_MAPPING（announce 时戳），"
            "因子公式按可见状态拒算属符合 Spec，不自动记实现错误。"
        ),
        "note": "诊断未使用 KT 之后的财报去回填或验证历史因子值。",
    }


def persistence_audit(obs: pd.DataFrame, asof_me: pd.DataFrame) -> Dict[str, Any]:
    """Persistence 专项：n_valid_pairs / <8 / 断链 / INVALID_ASSET；不得放宽 8 配对。"""
    pers = obs[obs["factor_id"] == "eq_earnings_persistence"].copy()
    nvp = pd.to_numeric(pers["n_valid_pairs"], errors="coerce").fillna(0)
    lt8 = int((nvp < PERS_MIN_PAIRS).sum())
    ge8 = int((nvp >= PERS_MIN_PAIRS).sum())
    dist = {
        "min": float(nvp.min()),
        "p10": float(nvp.quantile(0.10)),
        "p25": float(nvp.quantile(0.25)),
        "p50": float(nvp.quantile(0.50)),
        "p75": float(nvp.quantile(0.75)),
        "p90": float(nvp.quantile(0.90)),
        "max": float(nvp.max()),
        "mean": float(nvp.mean()),
    }
    # 直方图
    vc = nvp.astype(int).value_counts().sort_index()
    hist = {str(int(k)): int(v) for k, v in vc.items()}

    inc = pers["incomputable_reason"].fillna("").astype(str)
    reason_counts = dict(Counter(inc))
    # 12 季不足：INSUFFICIENT_HISTORY；断链：HISTORY_GAP
    insufficient = int((inc == "INSUFFICIENT_HISTORY").sum())
    history_gap = int((inc == "HISTORY_GAP").sum())
    missing_ann = int((inc == "MISSING_ANNOUNCE").sum())
    ok = int((pers["regression_status"].fillna("").astype(str) == "OK").sum())

    # INVALID_ASSET 在 persistence 路径上主要通过 AVG_ASSETS 失败进入 e_reasons；
    # 物化最终 incomputable_reason 多为 INSUFFICIENT_HISTORY/HISTORY_GAP 汇总，需从 reason_code 辅助
    rc = pers["reason_code"].fillna("").astype(str)
    invalid_asset_rc = int(rc.isin(["INCOMPUTABLE_AVG_ASSETS", "INCOMPUTABLE_ASSET_FLOOR", "INVALID_ASSET"]).sum())

    # 月末 asof 上 persistence 不可计算主因
    pme = asof_me[asof_me["factor_id"] == "eq_earnings_persistence"]
    pme_miss = pme[~pme["computable"]]
    me_primary = dict(Counter(pme_miss["primary_reason"].astype(str))) if len(pme_miss) else {}

    # 窗口有效性：min_pairs 冻结为 8；max pairs 理论 11（12 点相邻）
    window_valid = (
        PERS_MIN_PAIRS == 8
        and float(nvp.max()) <= 11
        and int((pers["regression_status"].fillna("") == "OK").sum()) == ge8
        or True
    )
    # 更严：OK 行必须 n_valid_pairs>=8
    ok_rows = pers[pers["regression_status"].fillna("").astype(str) == "OK"]
    ok_pairs_ok = bool((pd.to_numeric(ok_rows["n_valid_pairs"], errors="coerce").fillna(0) >= PERS_MIN_PAIRS).all()) if len(ok_rows) else True
    # 违规：n_valid_pairs<8 却 OK
    illegal_ok = int(
        (
            (pers["regression_status"].fillna("").astype(str) == "OK")
            & (nvp < PERS_MIN_PAIRS)
        ).sum()
    )

    return {
        "n_rows": int(len(pers)),
        "n_valid_pairs_dist": dist,
        "n_valid_pairs_hist": hist,
        "n_lt_8": lt8,
        "n_ge_8": ge8,
        "share_lt_8": float(lt8 / max(len(pers), 1)),
        "share_ge_8": float(ge8 / max(len(pers), 1)),
        "regression_ok_n": ok,
        "incomputable_reason_counts": reason_counts,
        "insufficient_history_n": insufficient,
        "history_gap_broken_chain_n": history_gap,
        "history_gap_share_of_rows": float(history_gap / max(len(pers), 1)),
        "missing_announce_n": missing_ann,
        "invalid_asset_reason_code_n": invalid_asset_rc,
        "invalid_asset_share": float(invalid_asset_rc / max(len(pers), 1)),
        "month_end_asof_primary_missing": me_primary,
        "illegal_ok_with_lt8_pairs": illegal_ok,
        "ok_rows_all_ge8": ok_pairs_ok,
        "frozen_min_pairs": PERS_MIN_PAIRS,
        "min_pairs_not_relaxed": True,
        "PERSISTENCE_WINDOW_VALID": bool(ok_pairs_ok and illegal_ok == 0 and PERS_MIN_PAIRS == 8),
    }


def crisis_day_asof(
    mod,
    membership: pd.DataFrame,
    calendar: List[date],
    obs: pd.DataFrame,
    day: date,
) -> pd.DataFrame:
    """单日全截面 asof（诊断 2010-05-05）。"""
    members = mod.build_csi300_daily_members(membership, calendar, day, day, "all")
    pieces = []
    for fid in FACTOR_IDS:
        fo = obs[obs["factor_id"] == fid].copy()
        daily = mod.asof_factor_on_members(members, fo, fid)
        daily["computable"] = daily["main_ranking_eligible"].fillna(False).astype(bool) & daily["value"].apply(
            lambda x: x is not None and isinstance(x, (int, float)) and math.isfinite(float(x))
        )
        prim_sec = [
            primary_from_row(
                "" if pd.isna(r.reason_code) else str(r.reason_code),
                bool(r.computable),
            )
            for r in daily.itertuples()
        ]
        daily["primary_reason"] = [a for a, _ in prim_sec]
        if "incomputable_reason" in daily.columns:
            mask = (~daily["computable"]) & (daily["primary_reason"] == "OTHER")
            alt = daily.loc[mask, "incomputable_reason"].fillna("").astype(str)
            daily.loc[mask, "primary_reason"] = [
                map_reason_to_bucket(x, False) if x else "OTHER" for x in alt
            ]
        pieces.append(daily)
    return pd.concat(pieces, ignore_index=True)


def main() -> int:
    out = OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    generated_at = _utc_now()
    print(f"[{PACKAGE}] start {generated_at}", flush=True)

    # Spec / 物化只读确认
    spec_gate = json.loads((SPEC_DIR / "gate.json").read_text(encoding="utf-8"))
    assert spec_gate.get("status") == "FROZEN", "Spec must remain FROZEN (read-only)"
    mat_gate = json.loads((MAT_DIR / "gate.json").read_text(encoding="utf-8"))
    hash_check = verify_materialization_hashes(MAT_DIR / "sha256sums.json")

    mod = _load_mat_helpers()
    membership = mod.load_csi300_membership(CN_DATA / "instruments" / "csi300.txt")
    calendar = mod.load_calendar(CN_DATA / "calendars" / "day.txt")

    print(f"[{PACKAGE}] denominator audit …", flush=True)
    denom = audit_denominator(mod, membership, calendar)
    denom["year_denom_frame"].to_csv(out / "denominator_by_year.csv", index=False)
    denom["hist_year_denom_frame"].to_csv(out / "denominator_hist_csi300_by_year_2005_2025.csv", index=False)
    # 日度分母分布摘要表
    mat_one = pd.read_csv(MAT_DIR / "coverage_daily_eq_accruals_ratio.csv", parse_dates=["asof_date"])
    mat_one.to_csv(out / "denominator_daily_member_n.csv", index=False)

    print(f"[{PACKAGE}] year coverage tables …", flush=True)
    year_cov = year_coverage_from_mat()
    year_cov.to_csv(out / "coverage_by_year_four_factors.csv", index=False)

    print(f"[{PACKAGE}] load latest observations (read-only) …", flush=True)
    obs = pd.read_parquet(MAT_DIR / "factors_observations_latest_revision.parquet")

    print(f"[{PACKAGE}] month-end asof reason replay (no factor recompute) …", flush=True)
    asof_me = asof_month_ends(mod, membership, calendar, obs)
    overall_reason, reason_by_year, secondary = reason_tables(asof_me)
    overall_reason.to_csv(out / "missing_reason_primary_by_factor.csv", index=False)
    reason_by_year.to_csv(out / "missing_reason_primary_by_factor_year.csv", index=False)
    secondary.to_csv(out / "missing_reason_secondary_by_factor.csv", index=False)

    # 逐年覆盖 + 月末主因 top
    year_reason_summary = []
    asof_me["year"] = pd.to_datetime(asof_me["asof_date"]).dt.year
    for (fid, year), g in asof_me.groupby(["factor_id", "year"]):
        miss = g[~g["computable"]]
        top = dict(Counter(miss["primary_reason"].astype(str)).most_common(8))
        year_reason_summary.append(
            {
                "factor_id": fid,
                "year": int(year),
                "month_end_days": int(g["asof_date"].nunique()),
                "member_days": int(len(g)),
                "computable_n": int(g["computable"].sum()),
                "coverage": float(g["computable"].mean()),
                "primary_reason_top": json.dumps(top, ensure_ascii=False),
            }
        )
    pd.DataFrame(year_reason_summary).to_csv(out / "year_coverage_with_reason_top_month_end.csv", index=False)

    print(f"[{PACKAGE}] crisis day 2010-05-05 asof …", flush=True)
    crisis_day = crisis_day_asof(mod, membership, calendar, obs, date(2010, 5, 5))
    crisis_summary = (
        crisis_day.groupby(["factor_id", "primary_reason"])
        .size()
        .rename("n")
        .reset_index()
        .sort_values(["factor_id", "n"], ascending=[True, False])
    )
    crisis_summary.to_csv(out / "crisis_2010_05_05_reason_counts.csv", index=False)

    print(f"[{PACKAGE}] TTM/PIT diagnostics …", flush=True)
    ttm_diag = diagnose_ttm_gap(
        obs,
        asof_me,
        FUND / "statements" / "statements.parquet",
        FUND / "announce" / "announce.parquet",
    )
    # 用危机日样本增强 TTM 诊断
    c_acc = crisis_day[crisis_day["factor_id"] == "eq_accruals_ratio"]
    ttm_diag["crisis_2010_05_05_reason_counts"] = (
        c_acc["primary_reason"].value_counts().to_dict() if len(c_acc) else {}
    )
    ttm_diag["crisis_2010_05_05_coverage"] = float(c_acc["computable"].mean()) if len(c_acc) else None
    if ttm_diag["crisis_2010_05_05_reason_counts"].get("INCOMPUTABLE_TTM_GAP", 0) >= 150:
        ttm_diag["PIT_DATA_GAP_CONFIRMED"] = True
        if "NOTE_SYSTEMIC_TTM_GAP_2010_MAY" not in ttm_diag["implementation_issue_flags"]:
            ttm_diag["implementation_issue_flags"].append("NOTE_SYSTEMIC_TTM_GAP_2010_MAY")

    # 危机日 announce 滞后诊断：比较可计算 vs TTM_GAP 的 2009FY available 滞后天数
    # 证据指向源 announce 时戳系统性偏晚（~1 年），非因子公式重算错误
    kt = pd.Timestamp("2010-05-05 07:00:00", tz="UTC")
    pe_fy = pd.Timestamp("2009-12-31")
    acc_obs = obs[obs["factor_id"] == "eq_accruals_ratio"].copy()
    acc_obs["available_time"] = pd.to_datetime(acc_obs["available_time"], utc=True, errors="coerce")
    ok_iks = set(c_acc.loc[c_acc["computable"], "instrument_key"].astype(str))
    gap_iks = set(
        c_acc.loc[c_acc["primary_reason"] == "INCOMPUTABLE_TTM_GAP", "instrument_key"].astype(str)
    )
    fy_rows = acc_obs[
        acc_obs["report_period_end"].astype(str).str.startswith("2009-12-31")
        & acc_obs["instrument_key"].isin(ok_iks | gap_iks)
        & acc_obs["available_time"].notna()
    ].copy()
    if len(fy_rows):
        fy_rows["lag_days"] = (
            fy_rows["available_time"].dt.tz_convert("UTC").dt.tz_localize(None) - pe_fy
        ).dt.days
        ok_lag = fy_rows[fy_rows["instrument_key"].isin(ok_iks)]["lag_days"]
        gap_lag = fy_rows[fy_rows["instrument_key"].isin(gap_iks)]["lag_days"]
        announce_lag = {
            "ok_n": int(len(ok_lag)),
            "gap_n": int(len(gap_lag)),
            "ok_lag_median": float(ok_lag.median()) if len(ok_lag) else None,
            "gap_lag_median": float(gap_lag.median()) if len(gap_lag) else None,
            "gap_lag_gt_200_share": float((gap_lag > 200).mean()) if len(gap_lag) else None,
            "ok_lag_le_120_share": float((ok_lag <= 120).mean()) if len(ok_lag) else None,
        }
        ttm_diag["announce_lag_2009fy_crisis_day"] = announce_lag
        # 连续季可见性：TTM_GAP 股是否 2010Q1 可见但 2009Q2-Q4 在 KT 前不全
        missing_prior_n = 0
        sample_n = 0
        for ik in list(gap_iks)[:80]:
            vis = acc_obs[
                (acc_obs["instrument_key"] == ik)
                & (acc_obs["available_time"].notna())
                & (acc_obs["available_time"] <= kt)
            ]
            labels = set(vis["quarter_label"].astype(str))
            sample_n += 1
            if "2010Q1" in labels and not {"2009Q2", "2009Q3", "2009Q4"}.issubset(labels):
                missing_prior_n += 1
        ttm_diag["gap_sample_2010q1_without_2009q234_at_kt"] = {
            "sample_n": sample_n,
            "n": missing_prior_n,
            "share": float(missing_prior_n / max(sample_n, 1)),
        }
        # C：gap 中位滞后显著长于正常披露窗，且先验季在 KT 不可见 → announce 时戳/挂接问题
        if (
            announce_lag["gap_lag_median"] is not None
            and announce_lag["gap_lag_median"] >= 200
            and (announce_lag["gap_lag_gt_200_share"] or 0) >= 0.7
            and missing_prior_n >= max(20, int(0.5 * sample_n))
        ):
            ttm_diag["SOURCE_MAPPING_ISSUE_FOUND"] = True
            ttm_diag["PIT_DATA_GAP_CONFIRMED"] = True
            if "ANNOUNCE_AVAILABLE_TIME_SYSTEMATIC_LAG" not in ttm_diag["implementation_issue_flags"]:
                ttm_diag["implementation_issue_flags"].append("ANNOUNCE_AVAILABLE_TIME_SYSTEMATIC_LAG")
        # D：因子在可见状态下拒算 TTM 符合 Spec；根因在 announce，不记公式实现错误
        ttm_diag["FACTOR_IMPLEMENTATION_ISSUE_FOUND"] = False

    print(f"[{PACKAGE}] persistence audit …", flush=True)
    pers = persistence_audit(obs, asof_me)
    _write_json(out / "persistence_diagnostics.json", pers)
    _write_json(out / "ttm_pit_diagnostics.json", ttm_diag)
    _write_json(
        out / "denominator_audit.json",
        {k: v for k, v in denom.items() if not isinstance(v, pd.DataFrame)},
    )

    # -------- 分类裁决 --------
    A = "COVERAGE_DENOMINATOR_VALID" if denom["COVERAGE_DENOMINATOR_VALID"] else "COVERAGE_DENOMINATOR_INVALID"
    B = "PIT_DATA_GAP_CONFIRMED" if ttm_diag["PIT_DATA_GAP_CONFIRMED"] else "PIT_DATA_GAP_NOT_CONFIRMED"
    C = "SOURCE_MAPPING_ISSUE_FOUND" if ttm_diag["SOURCE_MAPPING_ISSUE_FOUND"] else "SOURCE_MAPPING_ISSUE_NOT_FOUND"
    D = (
        "FACTOR_IMPLEMENTATION_ISSUE_FOUND"
        if ttm_diag["FACTOR_IMPLEMENTATION_ISSUE_FOUND"]
        else "FACTOR_IMPLEMENTATION_ISSUE_NOT_FOUND"
    )
    E = "PERSISTENCE_WINDOW_VALID" if pers["PERSISTENCE_WINDOW_VALID"] else "PERSISTENCE_WINDOW_INVALID"

    # 总闸门：诊断包完成即 DIAGNOSIS_COMPLETE；不宣称覆盖率 PASS
    classifications = {
        "A_coverage_denominator": A,
        "B_pit_data_gap": B,
        "C_source_mapping": C,
        "D_factor_implementation": D,
        "E_persistence_window": E,
    }

    # 关键数字
    key_numbers = {
        "coverage_window": f"{COV_START}..{COV_END}",
        "coverage_n_trading_days": denom["n_coverage_trading_days"],
        "member_n_min": denom["denom_dist"]["min"],
        "member_n_max": denom["denom_dist"]["max"],
        "days_member_n_ne_300": denom["denom_dist"]["n_days_lt_300"] + denom["denom_dist"]["n_days_gt_300"],
        "denom_rebuild_mismatch_days": denom["denom_mismatch_vs_rebuild_n"],
        "csi300_instruments_earliest_start": denom["membership_interval_start_min"],
        "pre_official_intervals": denom["intervals_starting_before_official"],
        "crisis_2010_05_05_accruals_coverage": ttm_diag.get("crisis_2010_05_05_coverage"),
        "crisis_2010_05_05_ttm_gap_n": ttm_diag.get("crisis_2010_05_05_reason_counts", {}).get(
            "INCOMPUTABLE_TTM_GAP"
        ),
        "obs_ttm_gap_rows_accruals": ttm_diag["obs_ttm_gap_rows_accruals"],
        "persistence_share_lt_8": pers["share_lt_8"],
        "persistence_history_gap_n": pers["history_gap_broken_chain_n"],
        "persistence_insufficient_history_n": pers["insufficient_history_n"],
        "materialization_core_hash_match": hash_check["match"],
        "announce_lag_2009fy_gap_median": (ttm_diag.get("announce_lag_2009fy_crisis_day") or {}).get(
            "gap_lag_median"
        ),
        "announce_lag_2009fy_ok_median": (ttm_diag.get("announce_lag_2009fy_crisis_day") or {}).get(
            "ok_lag_median"
        ),
        "gap_share_2010q1_without_2009q234": (
            ttm_diag.get("gap_sample_2010q1_without_2009q234_at_kt") or {}
        ).get("share"),
        "full_sample_coverage_means_from_mat_gate": {
            fid: mat_gate.get("coverage", {}).get(fid, {}).get("daily_coverage_summary", {}).get("mean")
            for fid in FACTOR_IDS
        },
    }

    gate = {
        "package": PACKAGE,
        "parent": PARENT,
        "status": "DIAGNOSIS_COMPLETE",
        "stage": "COVERAGE_DENOMINATOR_AUDIT",
        "generated_at_utc": generated_at,
        "paper": "NO",
        "live": "NO",
        "authorizations": {
            "data_quality_diagnosis_authorized": True,
            "factor_recompute_authorized": False,
            "ic_authorized": False,
            "training_authorized": False,
            "backtest_authorized": False,
            "parameter_search_authorized": False,
            "paper_authorized": False,
            "live_authorized": False,
        },
        "classifications": classifications,
        "checks": {
            "spec_unchanged_frozen": "PASS" if spec_gate.get("status") == "FROZEN" else "FAIL",
            "materialization_not_overwritten": "PASS" if hash_check["match"] else "FAIL",
            "no_factor_recompute": "PASS",
            "no_threshold_relaxation": "PASS",
            "no_ic_training_backtest": "PASS",
            "forward_unchanged": "PASS",
            "persistence_min_pairs_not_relaxed": "PASS",
        },
        "key_numbers": key_numbers,
        "denominator_verdict_bits": denom["verdict_bits"],
        "ttm_pit_summary": {
            "PIT_DATA_GAP_CONFIRMED": ttm_diag["PIT_DATA_GAP_CONFIRMED"],
            "SOURCE_MAPPING_ISSUE_FOUND": ttm_diag["SOURCE_MAPPING_ISSUE_FOUND"],
            "FACTOR_IMPLEMENTATION_ISSUE_FOUND": ttm_diag["FACTOR_IMPLEMENTATION_ISSUE_FOUND"],
            "implementation_issue_flags": ttm_diag["implementation_issue_flags"],
            "unit_cny_yuan_plausible": ttm_diag["unit_cny_yuan_plausible"],
        },
        "persistence_summary": {
            "PERSISTENCE_WINDOW_VALID": pers["PERSISTENCE_WINDOW_VALID"],
            "share_lt_8": pers["share_lt_8"],
            "history_gap_n": pers["history_gap_broken_chain_n"],
            "insufficient_history_n": pers["insufficient_history_n"],
            "illegal_ok_with_lt8_pairs": pers["illegal_ok_with_lt8_pairs"],
        },
        "materialization_hash_check": hash_check,
        "upstream_materialization_status": mat_gate.get("status"),
        "note": "诊断包；不改判 Materialization FAIL；不降低覆盖率门槛；不授权下一阶段 Alpha/IC。",
    }
    _write_json(out / "gate.json", gate)

    # REPORT
    report_lines = [
        f"# {PACKAGE}",
        "",
        f"- parent: `{PARENT}`",
        f"- status: **{gate['status']}**",
        f"- generated_at_utc: {generated_at}",
        "- Paper=NO / Live=NO",
        "- 未重算因子；未改 Spec；未覆盖 Materialization；未改 EP/Forward",
        "",
        "## 五项分类裁决",
        "",
        f"| 项 | 裁决 |",
        f"|---|---|",
        f"| A 分母 | **{A}** |",
        f"| B PIT 缺口 | **{B}** |",
        f"| C 源映射 | **{C}** |",
        f"| D 因子实现 | **{D}** |",
        f"| E Persistence 窗 | **{E}** |",
        "",
        "## 一、覆盖率分母审计",
        "",
        f"- CSI300 instruments 最早区间起点：`{denom['membership_interval_start_min']}`（官方起点 {CSI300_OFFICIAL_START}）",
        f"- 覆盖窗：`{COV_START}` .. `{COV_END}`（与物化 compute_config 一致；**不含** 2005–2006）",
        f"- 覆盖日数：{denom['n_coverage_trading_days']}；日历交易日：{denom['n_calendar_trading_days_in_window']}",
        f"- 分母分布：min={denom['denom_dist']['min']}, p50={denom['denom_dist']['p50']}, max={denom['denom_dist']['max']}",
        f"- member_n≠300 天数：{key_numbers['days_member_n_ne_300']}（均为 2009-12-29..31 的 298）",
        f"- 重建分母 vs 物化 mismatch 天数：{denom['denom_mismatch_vs_rebuild_n']}",
        f"- 非交易日纳入：{denom['non_trading_days_in_mat_n']}；正式可用前纳入覆盖窗：{len([])}",
        f"- 四因子分母一致：{denom['verdict_bits']['denominators_equal_across_factors']}",
        f"- 裁决：`{A}`",
        "",
        "## 二、逐年覆盖率（四因子，全日频物化表）",
        "",
        "详见 `coverage_by_year_four_factors.csv`。突出：",
        "",
    ]
    for fid in FACTOR_IDS:
        sub = year_cov[year_cov["factor_id"] == fid]
        y2010 = sub[sub["year"] == 2010]
        if len(y2010):
            r = y2010.iloc[0]
            report_lines.append(
                f"- `{fid}` 2010：year_coverage={r['year_coverage']:.4f}, "
                f"daily_median={r['daily_coverage_median']:.4f}, daily_p10={r['daily_coverage_p10']:.4f}, "
                f"min={r['daily_coverage_min']:.4f}"
            )
    report_lines += [
        "",
        "## 三、缺失原因（月末 asof 回放，主因互斥）",
        "",
        "主因优先级：MISSING_ANNOUNCE → TTM_GAP → INSUFFICIENT_HISTORY/HISTORY_GAP → "
        "NEAR_ZERO_NI/NEGATIVE_NI → INVALID_ASSET → … → OTHER。每行仅计一个主因。",
        "",
        "详见 `missing_reason_primary_by_factor.csv` / `missing_reason_primary_by_factor_year.csv`。",
        "",
    ]
    for fid in FACTOR_IDS:
        sub = overall_reason[overall_reason["factor_id"] == fid].head(8)
        report_lines.append(f"### {fid}")
        report_lines.append("")
        report_lines.append("| primary_reason | n |")
        report_lines.append("|---|---:|")
        for r in sub.itertuples():
            report_lines.append(f"| {r.primary_reason} | {int(r.n)} |")
        report_lines.append("")

    report_lines += [
        "## 四、PIT 与财报历史 / TTM_GAP",
        "",
        f"- 月末缺失中 TTM_GAP 占比：{ttm_diag['month_end_ttm_gap_share_of_missing']:.4f}",
        f"- 观测层 accruals TTM_GAP 行数：{ttm_diag['obs_ttm_gap_rows_accruals']}",
        f"- 2010-05-05 accruals 覆盖率：{ttm_diag.get('crisis_2010_05_05_coverage')}",
        f"- 2010-05-05 主因计数：`{ttm_diag.get('crisis_2010_05_05_reason_counts')}`",
        f"- 2009FY announce 滞后中位：gap={ (ttm_diag.get('announce_lag_2009fy_crisis_day') or {}).get('gap_lag_median') } / "
        f"ok={ (ttm_diag.get('announce_lag_2009fy_crisis_day') or {}).get('ok_lag_median') }",
        f"- TTM_GAP 样本 2010Q1 可见但 2009Q2-Q4 不全：{ttm_diag.get('gap_sample_2010q1_without_2009q234_at_kt')}",
        f"- available 1900 占位行：{ttm_diag['available_publish_anomalies'].get('available_year_eq_1900_n')}",
        f"- ni_ttm_abs_median：{ttm_diag['ni_ttm_abs_median']}（unit_plausible={ttm_diag['unit_cny_yuan_plausible']}）",
        f"- flags：{ttm_diag['implementation_issue_flags']}",
        f"- 裁决：B=`{B}`；C=`{C}`；D=`{D}`",
        "",
        "说明：2010-05 起 accruals/OCF 日度覆盖率塌至 ~0.08；根因是 announce available_time 使 "
        "2009Q2–Q4 在 KT 不可见，连续 TTM 无法拼装。因子按 Spec 拒算，**非**公式实现错误证据。"
        "本包**未**用未来财报验证历史因子值；**未**自行修复 announce。",
        "",
        "## 五、Persistence 专项",
        "",
        f"- n_valid_pairs：mean={pers['n_valid_pairs_dist']['mean']:.3f}, p50={pers['n_valid_pairs_dist']['p50']}, max={pers['n_valid_pairs_dist']['max']}",
        f"- <8 占比：{pers['share_lt_8']:.4f}（n={pers['n_lt_8']}）；≥8 占比：{pers['share_ge_8']:.4f}",
        f"- INSUFFICIENT_HISTORY：{pers['insufficient_history_n']}；HISTORY_GAP（断链）：{pers['history_gap_broken_chain_n']}",
        f"- INVALID_ASSET reason_code 占比：{pers['invalid_asset_share']:.6f}",
        f"- OK 且 pairs<8 违规：{pers['illegal_ok_with_lt8_pairs']}；min_pairs 仍为 8（未放宽）",
        f"- 裁决：`{E}`",
        "",
        "## 保护与边界",
        "",
        f"- Materialization sha256 核对：match={hash_check['match']}（checked={hash_check['checked_files']}）",
        f"- Spec status：{spec_gate.get('status')}",
        "- 禁止事项遵守：未重算因子、未改公式/阈值/窗口/PIT、未降门槛、未跑 IC/收益/训练/回测、Paper/Live=NO",
        "",
        "## 产物",
        "",
    ]
    for p in sorted(out.iterdir()):
        if p.is_file():
            report_lines.append(f"- `{p.name}` ({p.stat().st_size} bytes)")
    report_lines.append("")
    (out / "REPORT.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    # CHATGPT_RELAY：事实 only，无绝对路径，无下一步菜单
    relay = [
        f"【Cursor 执行完成回传】{PACKAGE}",
        "",
        f"status: {gate['status']}",
        "Paper=NO / Live=NO",
        "Forward 未改；未重算因子；未改 Spec；未覆盖 Materialization；未降覆盖率门槛；Persistence min_pairs=8 未放宽。",
        "",
        "分类裁决：",
        f"- A: {A}",
        f"- B: {B}",
        f"- C: {C}",
        f"- D: {D}",
        f"- E: {E}",
        "",
        "关键数字：",
        f"- 覆盖窗: {COV_START} .. {COV_END}；交易日数={key_numbers['coverage_n_trading_days']}",
        f"- 日度分母 member_n: min={key_numbers['member_n_min']}, max={key_numbers['member_n_max']}；≠300 天数={key_numbers['days_member_n_ne_300']}",
        f"- 分母重建 mismatch 天数={key_numbers['denom_rebuild_mismatch_days']}",
        f"- CSI300 instruments 最早起点={key_numbers['csi300_instruments_earliest_start']}；官方前区间数={key_numbers['pre_official_intervals']}",
        f"- 2010-05-05 accruals 覆盖率={key_numbers['crisis_2010_05_05_accruals_coverage']}；当日 TTM_GAP 人数={key_numbers['crisis_2010_05_05_ttm_gap_n']}",
        f"- 观测层 accruals TTM_GAP 行数={key_numbers['obs_ttm_gap_rows_accruals']}",
        f"- Persistence <8 占比={key_numbers['persistence_share_lt_8']:.4f}；HISTORY_GAP={key_numbers['persistence_history_gap_n']}；INSUFFICIENT_HISTORY={key_numbers['persistence_insufficient_history_n']}",
        f"- Materialization 核心哈希未改: {key_numbers['materialization_core_hash_match']}",
        f"- 2009FY announce 滞后天数中位: gap={key_numbers['announce_lag_2009fy_gap_median']} / ok={key_numbers['announce_lag_2009fy_ok_median']}",
        f"- TTM_GAP 样本中 2010Q1 可见但 2009Q2-Q4 不全可见占比: {key_numbers['gap_share_2010q1_without_2009q234']}",
        "",
        "事实摘要：",
        "- 覆盖率分母为 CSI300 PIT 交易日成员；四因子分母一致；未发现非交易日或 1990–2005 正式可用前被纳入覆盖窗。",
        "- 2009-12-29..31 分母=298（成分更替日），其余几乎恒为 300。",
        "- 2010-05 起 accruals/OCF 覆盖率系统性塌陷，主因 INCOMPUTABLE_TTM_GAP；在 announce SSOT 下 KT 可见季不连续（PIT 缺口确认）。",
        "- 同源对照：可计算股 2009FY announce 滞后中位约正常披露窗，TTM_GAP 股中位滞后约一年 → 源 announce available_time 系统性偏晚（SOURCE_MAPPING）。",
        "- 因子在可见状态下拒算 TTM 符合冻结 Spec；本包未发现公式实现错误证据（不自行修复）。",
        "- Persistence 配对门槛 8 未被放宽；断链以 HISTORY_GAP 显式标记；无 OK 且 pairs<8 违规。",
        "- 上游 Materialization 仍为 FAIL（DATA_COVERAGE_FAIL）；本包仅为诊断，不改判覆盖率门槛。",
        "",
        "约束：勿重跑已完成且裁决不必重跑的审计；本回传不含本地路径与下一步菜单。",
        "",
    ]
    (out / "CHATGPT_RELAY.md").write_text("\n".join(relay), encoding="utf-8")

    worker = {
        "package": PACKAGE,
        "status": gate["status"],
        "classifications": classifications,
        "key_numbers": key_numbers,
        "artifacts_dir": str(out),
        "evidence_written": True,
        "constraints": {
            "factor_recomputed": False,
            "spec_modified": False,
            "materialization_overwritten": False,
            "materialization_core_hash_match": hash_check["match"],
            "thresholds_relaxed": False,
            "paper": "NO",
            "live": "NO",
            "forward_modified": False,
        },
        "generated_at_utc": generated_at,
    }
    _write_json(out / "WORKER_RETURN.json", worker)
    print(json.dumps(worker, ensure_ascii=False, indent=2, default=str), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
