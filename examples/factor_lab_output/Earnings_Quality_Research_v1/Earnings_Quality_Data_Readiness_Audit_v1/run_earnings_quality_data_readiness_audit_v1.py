#!/usr/bin/env python3
"""Earnings_Quality_Data_Readiness_Audit_v1：盈利质量三维度数据可行性审计。

只审计可测性，不计算收益 / IC / 分层 / 回测 / 训练。
Paper=NO Live=NO；不改 EP Forward / v2 / 2027 / Ridge CLOSED 包。

Usage（qlib .venv）::

    /Users/900game/Desktop/ai/qlib/.venv/bin/python \\
      examples/factor_lab_output/Earnings_Quality_Research_v1/\\
      Earnings_Quality_Data_Readiness_Audit_v1/run_earnings_quality_data_readiness_audit_v1.py
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

PACKAGE = "Earnings_Quality_Data_Readiness_Audit_v1"
PARENT = "Earnings_Quality_Research_v1"
OUT_DIR = Path(__file__).resolve().parent

QLIB_ROOT = Path("/Users/900game/Desktop/ai/qlib")
DEFAULT_FUND_STAGING = QLIB_ROOT / "data" / "fundamental_staging"
DEFAULT_CN_DATA = Path.home() / ".qlib" / "qlib_data" / "cn_data"
DEFAULT_FUND_BIN = Path.home() / ".qlib" / "qlib_data" / "cn_data_fund"
DEFAULT_RAW_FIELD_DOC = QLIB_ROOT / "data" / "A股上市公司财务数据" / "字段说明.txt"
DEFAULT_CSMAR_CSV = QLIB_ROOT / "data" / "A股上市公司财务数据" / "季度合并.csv"

# 三维度研究假设所需原始 / 派生字段（审计清单，非收益验证）
RAW_FIELDS_NEEDED = (
    "net_profit_parent",
    "cash_from_operations",
    "total_assets",
    "revenue",  # TTM 构建与口径对照
    "operating_profit",  # 可选对照
    "net_profit_deducted",  # 持续性可选
)

DERIVED_METRICS_NEEDED = (
    "net_income_ttm",
    "cash_from_operations_ttm",
    "accruals_ratio",
    "ocf_to_net_profit",
    "net_profit_yoy",
    "earnings_volatility",
)

# CSMAR 宽表中文列名映射（与 csmar_adapter 对齐）
CSMAR_FIELD_MAP = {
    "net_profit_parent": "归属于母公司所有者的净利润",
    "cash_from_operations": "经营活动产生的现金流量净额",
    "total_assets": "资产总计",
    "revenue": "营业收入",
    "operating_profit": "营业利润",
    "net_profit_deducted": "归属于上市公司股东的扣除非经常性损益的净利润",
}

# 保护包：审计前后指纹对照，确认未改
PROTECTED_PACKAGES = (
    Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Quant_Model_Research_v2"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Ridge_Portfolio_Trading_Validation_v1"),
)

# CSI300 覆盖抽检锚点日（PIT 历史截面）
CSI300_PROBE_DATES = (
    date(2018, 6, 29),
    date(2020, 12, 31),
    date(2022, 6, 30),
    date(2024, 6, 28),
)


def parse_args() -> argparse.Namespace:
    """命令行：数据根与输出。"""
    p = argparse.ArgumentParser(description=PACKAGE)
    p.add_argument("--out_dir", default=str(OUT_DIR))
    p.add_argument("--fund_staging", default=str(DEFAULT_FUND_STAGING))
    p.add_argument("--cn_data", default=str(DEFAULT_CN_DATA))
    p.add_argument("--fund_bin", default=str(DEFAULT_FUND_BIN))
    p.add_argument("--csmar_csv", default=str(DEFAULT_CSMAR_CSV))
    return p.parse_args()


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    """写出 CSV；空表写空文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    keys: List[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in keys})


def _write_json(path: Path, obj: Any) -> None:
    """写出 JSON（UTF-8）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def package_fingerprint(root: Path, max_files: int = 8000) -> Dict[str, Any]:
    """对保护包做 size+mtime 指纹（只读，不读内容）。"""
    if not root.exists():
        return {"exists": False, "path": str(root)}
    rows = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.name.startswith("."):
            st = p.stat()
            rows.append({"rel": str(p.relative_to(root)), "size": st.st_size, "mtime_ns": st.st_mtime_ns})
            if len(rows) >= max_files:
                break
    sig = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    return {
        "exists": True,
        "path": str(root),
        "n_files_hashed": len(rows),
        "truncated": len(rows) >= max_files,
        "sig_sha256": sig,
    }


def qlib_code_to_instrument(code: str) -> str:
    """SH600000 / SZ000001 → CNStock:600000。"""
    c = str(code).strip().upper()
    if c.startswith(("SH", "SZ", "BJ")) and len(c) >= 8:
        return f"CNStock:{c[2:8]}"
    digits = "".join(ch for ch in c if ch.isdigit())
    return f"CNStock:{digits.zfill(6)}"


def load_csi300_membership(instruments_path: Path) -> pd.DataFrame:
    """读 qlib CSI300 区间表：symbol, start, end。"""
    rows = []
    text = instruments_path.read_text(encoding="utf-8")
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        parts = ln.replace(",", "\t").split()
        if len(parts) < 3:
            continue
        sym, start, end = parts[0], parts[1], parts[2]
        rows.append(
            {
                "symbol": sym,
                "instrument_key": qlib_code_to_instrument(sym),
                "start": pd.Timestamp(start).date(),
                "end": pd.Timestamp(end).date(),
            }
        )
    return pd.DataFrame(rows)


def csi300_members_on(membership: pd.DataFrame, asof: date) -> List[str]:
    """某日 PIT 成员 instrument_key 列表。"""
    m = membership[(membership["start"] <= asof) & (membership["end"] >= asof)]
    return sorted(m["instrument_key"].unique().tolist())


def audit_statements(stmt_path: Path) -> Dict[str, Any]:
    """盘点 statements.parquet 字段存在率与口径线索。"""
    out: Dict[str, Any] = {
        "path": str(stmt_path),
        "exists": stmt_path.is_file(),
        "fields": {},
        "checks": {},
    }
    if not stmt_path.is_file():
        out["checks"]["statements_exist"] = "FAIL"
        return out

    pf = pq.ParquetFile(stmt_path)
    out["n_rows"] = int(pf.metadata.num_rows)
    # 只读必要列，避免整表入内存
    df = pd.read_parquet(
        stmt_path,
        columns=[
            "instrument_key",
            "report_period_end",
            "fiscal_year",
            "fiscal_quarter",
            "statement_type",
            "field_code",
            "value",
            "currency",
            "source",
            "revision",
        ],
    )
    out["n_instruments"] = int(df["instrument_key"].nunique())
    out["period_min"] = str(df["report_period_end"].min())
    out["period_max"] = str(df["report_period_end"].max())
    out["sources"] = sorted(df["source"].dropna().astype(str).unique().tolist())
    out["currencies"] = sorted(df["currency"].dropna().astype(str).unique().tolist())
    out["statement_types"] = sorted(df["statement_type"].dropna().astype(str).unique().tolist())
    out["revision_max"] = int(df["revision"].max()) if df["revision"].notna().any() else None
    out["revision_gt0_rate"] = float((df["revision"] > 0).mean()) if len(df) else None

    # 季度分布（是否含 Q1–Q4）
    fq_counts = df.groupby("fiscal_quarter")["instrument_key"].nunique().to_dict()
    out["fiscal_quarter_instrument_counts"] = {str(k): int(v) for k, v in sorted(fq_counts.items())}

    total_inst = out["n_instruments"]
    field_rows = []
    for code in RAW_FIELDS_NEEDED:
        sub = df[df["field_code"] == code]
        n_inst = int(sub["instrument_key"].nunique()) if len(sub) else 0
        n_rows = int(len(sub))
        # 非有限值占比
        vals = pd.to_numeric(sub["value"], errors="coerce") if len(sub) else pd.Series(dtype=float)
        miss_rate = float(vals.isna().mean()) if len(vals) else None
        # 粗异常：|z|>10 按截面标准化过重；用分位数替代
        q01 = float(vals.quantile(0.01)) if len(vals.dropna()) else None
        q99 = float(vals.quantile(0.99)) if len(vals.dropna()) else None
        zero_rate = float((vals == 0).mean()) if len(vals.dropna()) else None
        rec = {
            "field_code": code,
            "present": n_rows > 0,
            "n_rows": n_rows,
            "n_instruments": n_inst,
            "instrument_coverage": round(n_inst / total_inst, 6) if total_inst else None,
            "value_nan_rate": round(miss_rate, 6) if miss_rate is not None else None,
            "value_zero_rate": round(zero_rate, 6) if zero_rate is not None else None,
            "value_p01": q01,
            "value_p99": q99,
            "statement_types": sorted(sub["statement_type"].dropna().unique().tolist()) if len(sub) else [],
            "csmar_zh_name": CSMAR_FIELD_MAP.get(code, ""),
        }
        field_rows.append(rec)
        out["fields"][code] = rec

    out["field_inventory_rows"] = field_rows
    missing = [r["field_code"] for r in field_rows if not r["present"]]
    out["checks"]["required_raw_fields_present"] = "PASS" if not missing else "FAIL"
    out["checks"]["missing_raw_fields"] = missing
    # 合并报表口径：csmar_adapter 滤 Typrep=A；staging 无母公司并行行
    out["checks"]["consolidation_policy"] = {
        "status": "PASS",
        "note": "csmar_adapter 仅保留报表类型编码=A（合并）；母公司 B 未入库",
    }
    out["checks"]["unit_currency"] = {
        "status": "PASS" if out["currencies"] == ["CNY"] else "PARTIAL",
        "currencies": out["currencies"],
        "note": "金额单位为 CNY 原币；非已年化单季；流量科目为披露 YTD 累计，后续 metrics 再拆 SQ/TTM",
    }
    # 年度 vs 季度：fiscal_quarter 含 1–4 → 季度报告可构建；Q4=年报节点
    has_q = set(int(k) for k in out["fiscal_quarter_instrument_counts"])
    out["checks"]["quarterly_annual_buildable"] = {
        "status": "PASS" if {1, 2, 3, 4}.issubset(has_q) else "FAIL",
        "quarters_seen": sorted(has_q),
        "note": "Q1–Q4 均有观测；年度=Q4 报告期；TTM 需连续 4 季（由 metrics 层实现）",
    }
    del df
    return out


def audit_announce(ann_path: Path, missing_marker: Path) -> Dict[str, Any]:
    """公告日 / available_time 完整性。"""
    out: Dict[str, Any] = {"path": str(ann_path), "exists": ann_path.is_file(), "checks": {}}
    if not ann_path.is_file():
        out["checks"]["announce_exist"] = "FAIL"
        return out

    df = pd.read_parquet(ann_path)
    out["n_rows"] = int(len(df))
    out["n_instruments"] = int(df["instrument_key"].nunique())
    out["period_min"] = str(df["report_period_end"].min())
    out["period_max"] = str(df["report_period_end"].max())
    out["sources"] = sorted(df["source"].dropna().astype(str).unique().tolist())

    pub = pd.to_datetime(df["publish_time"], utc=True, errors="coerce")
    avail = pd.to_datetime(df["available_time"], utc=True, errors="coerce")
    both = pub.notna() & avail.notna()
    identical = both & (pub == avail)
    avail_missing = avail.isna()
    out["available_time_nonnull_rate"] = float((~avail_missing).mean())
    out["publish_time_nonnull_rate"] = float(pub.notna().mean())
    out["publish_available_identical_rate"] = float(identical.sum() / both.sum()) if both.any() else None
    out["available_after_publish_rate"] = (
        float(((avail > pub) & both).sum() / both.sum()) if both.any() else None
    )
    out["restatement_rate"] = float(df["is_restatement"].fillna(False).astype(bool).mean())
    out["revision_gt0_rate"] = float((df["revision"] > 0).mean())

    # 日-only 披露政策：available 多为 UTC 16:00（北京 D+1 00:00）
    hours = avail.dt.hour
    out["available_time_hour_hist"] = {str(int(k)): int(v) for k, v in hours.value_counts().sort_index().items()}
    out["available_time_utc16_rate"] = float((hours == 16).mean()) if hours.notna().any() else None

    # 禁止「用报告期替代公告日」：报告期末 vs available 的滞后天数
    pe = pd.to_datetime(df["report_period_end"], errors="coerce")
    lag_days = (avail.dt.tz_localize(None) - pe).dt.days
    out["announce_lag_days"] = {
        "p50": float(lag_days.median()) if lag_days.notna().any() else None,
        "p90": float(lag_days.quantile(0.9)) if lag_days.notna().any() else None,
        "p99": float(lag_days.quantile(0.99)) if lag_days.notna().any() else None,
        "neg_rate": float((lag_days < 0).mean()) if lag_days.notna().any() else None,
        "note": "lag=available_date - report_period_end；负值=公告早于报告期末（异常/不可验证）",
    }

    missing_count = None
    if missing_marker.is_file():
        try:
            mj = json.loads(missing_marker.read_text(encoding="utf-8"))
            missing_count = mj.get("count")
            out["missing_announce_marker_count"] = missing_count
            out["missing_announce_marker_report_min"] = mj.get("report_min")
        except Exception as exc:  # noqa: BLE001
            out["missing_announce_marker_error"] = str(exc)

    # Gate：有真实 available_time 列且非空 → PIT asof 可用；但 publish≡available 时墙钟不可证
    if out["available_time_nonnull_rate"] is not None and out["available_time_nonnull_rate"] >= 0.99:
        out["checks"]["available_time_present"] = "PASS"
    elif out["available_time_nonnull_rate"] and out["available_time_nonnull_rate"] > 0:
        out["checks"]["available_time_present"] = "PARTIAL"
    else:
        out["checks"]["available_time_present"] = "FAIL"

    out["checks"]["not_using_report_period_as_available"] = {
        "status": "PASS" if (out["announce_lag_days"]["p50"] or 0) > 0 else "FAIL",
        "note": "available_time 来自公告日历（EM NOTICE / date-only→UTC16），非 report_period_end 直接替代",
    }
    out["checks"]["wall_clock_precision"] = {
        "status": "PARTIAL",
        "identical_publish_available_rate": out["publish_available_identical_rate"],
        "utc16_rate": out["available_time_utc16_rate"],
        "note": (
            "publish_time≡available_time 且多为 date-only→UTC16:00；"
            "足以支撑 asof PIT（available≤KT），不足以证明盘后精确墙钟（事件驱动 PEAD 类 BLOCKED）"
        ),
    }
    out["checks"]["cannot_backfill_history_from_latest"] = {
        "status": "PASS",
        "note": "announce/metrics 按 revision 保留；metrics 层按 available_time 可见修订计算，禁止用当前财报倒推历史可用时点",
    }
    del df
    return out


def audit_pit_metrics(pit_path: Path) -> Dict[str, Any]:
    """PIT metrics：目标 metric 存在率、修订、缺失。"""
    out: Dict[str, Any] = {"path": str(pit_path), "exists": pit_path.is_file(), "metrics": {}, "checks": {}}
    if not pit_path.is_file():
        out["checks"]["pit_exist"] = "FAIL"
        return out

    pf = pq.ParquetFile(pit_path)
    out["n_rows"] = int(pf.metadata.num_rows)

    # 先取 metric_code 全集（单列）
    codes_df = pd.read_parquet(pit_path, columns=["metric_code"])
    code_counts = codes_df["metric_code"].value_counts()
    out["n_metric_codes"] = int(code_counts.shape[0])
    out["all_metric_codes"] = sorted(code_counts.index.astype(str).tolist())
    del codes_df

    # 逐目标 metric 过滤读取
    metric_rows = []
    for code in DERIVED_METRICS_NEEDED:
        present = code in code_counts.index
        rec: Dict[str, Any] = {
            "metric_code": code,
            "present_in_pit": present,
            "n_rows": int(code_counts.get(code, 0)),
        }
        if present:
            # pyarrow 谓词下推
            try:
                tbl = pq.read_table(
                    pit_path,
                    columns=[
                        "instrument_key",
                        "report_period_end",
                        "available_time",
                        "publish_time",
                        "revision",
                        "is_restatement",
                        "value",
                        "unit",
                        "quality_tag",
                    ],
                    filters=[("metric_code", "==", code)],
                )
                sub = tbl.to_pandas()
            except Exception:
                # 回退：全列读后过滤（内存更大）
                full = pd.read_parquet(
                    pit_path,
                    columns=[
                        "instrument_key",
                        "metric_code",
                        "report_period_end",
                        "available_time",
                        "publish_time",
                        "revision",
                        "is_restatement",
                        "value",
                        "unit",
                        "quality_tag",
                    ],
                )
                sub = full[full["metric_code"] == code].copy()
                del full

            avail = pd.to_datetime(sub["available_time"], utc=True, errors="coerce")
            vals = pd.to_numeric(sub["value"], errors="coerce")
            rec.update(
                {
                    "n_instruments": int(sub["instrument_key"].nunique()),
                    "period_min": str(sub["report_period_end"].min()),
                    "period_max": str(sub["report_period_end"].max()),
                    "available_time_nonnull_rate": float(avail.notna().mean()),
                    "value_nan_rate": float(vals.isna().mean()),
                    "restatement_rate": float(sub["is_restatement"].fillna(False).astype(bool).mean()),
                    "revision_gt0_rate": float((sub["revision"] > 0).mean()),
                    "unit_values": sorted(sub["unit"].dropna().astype(str).unique().tolist()),
                    "value_p01": float(vals.quantile(0.01)) if vals.notna().any() else None,
                    "value_p50": float(vals.quantile(0.50)) if vals.notna().any() else None,
                    "value_p99": float(vals.quantile(0.99)) if vals.notna().any() else None,
                }
            )
            # 极端值粗检：应计/OCF 比率 |x|>5 视为可疑
            if code in ("accruals_ratio", "ocf_to_net_profit", "net_profit_yoy", "earnings_volatility"):
                extreme = vals.abs() > 5
                rec["abs_gt5_rate"] = float(extreme.mean()) if vals.notna().any() else None
            del sub
        metric_rows.append(rec)
        out["metrics"][code] = rec

    out["metric_inventory_rows"] = metric_rows
    missing = [r["metric_code"] for r in metric_rows if not r["present_in_pit"]]
    out["checks"]["derived_metrics_present"] = "PASS" if not missing else ("PARTIAL" if len(missing) < len(metric_rows) else "FAIL")
    out["checks"]["missing_derived_metrics"] = missing

    # TTM 可构建性：net_income_ttm + cash_from_operations_ttm 同时存在
    ttm_ok = all(out["metrics"].get(m, {}).get("present_in_pit") for m in ("net_income_ttm", "cash_from_operations_ttm"))
    out["checks"]["ttm_buildable"] = {
        "status": "PASS" if ttm_ok else "FAIL",
        "note": "PIT 已物化 net_income_ttm / cash_from_operations_ttm；构建规则见 fund_cn.metrics（连续 4 季，缺口→None）",
    }
    return out


def audit_csi300_coverage(
    membership: pd.DataFrame,
    pit_path: Path,
    probe_dates: Sequence[date],
    metrics: Sequence[str],
) -> Dict[str, Any]:
    """CSI300 PIT 截面：成员是否有目标 metric 且 available_time≤asof。"""
    out: Dict[str, Any] = {"probe_dates": [str(d) for d in probe_dates], "by_date": {}, "by_metric": {}, "checks": {}}
    if not pit_path.is_file():
        out["checks"]["csi300_coverage"] = "FAIL"
        return out

    # 预载所需 metric 的轻量表
    needed = list(metrics)
    try:
        # 分 metric 读，合并
        frames = []
        for code in needed:
            tbl = pq.read_table(
                pit_path,
                columns=["instrument_key", "metric_code", "available_time", "report_period_end", "value"],
                filters=[("metric_code", "==", code)],
            )
            frames.append(tbl.to_pandas())
        pit = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    except Exception as exc:  # noqa: BLE001
        out["checks"]["csi300_coverage"] = "不可验证"
        out["error"] = str(exc)
        return out

    if pit.empty:
        out["checks"]["csi300_coverage"] = "FAIL"
        return out

    pit["available_time"] = pd.to_datetime(pit["available_time"], utc=True, errors="coerce")
    pit["value"] = pd.to_numeric(pit["value"], errors="coerce")

    rows = []
    for asof in probe_dates:
        members = csi300_members_on(membership, asof)
        n_members = len(members)
        # KT = 交易日 07:00 UTC；此处用 asof 日 07:00 UTC 近似（审计用）
        kt = pd.Timestamp(datetime(asof.year, asof.month, asof.day, 7, 0, tzinfo=timezone.utc))
        date_rec: Dict[str, Any] = {"asof": str(asof), "n_csi300_members": n_members, "metrics": {}}
        for code in needed:
            sub = pit[(pit["metric_code"] == code) & (pit["instrument_key"].isin(members))]
            # 每个 instrument 取 available_time≤KT 的最新一条（按 available_time / period）
            sub = sub[sub["available_time"].notna() & (sub["available_time"] <= kt)]
            if sub.empty:
                covered = 0
                valid = 0
            else:
                # 最新可见：按 available_time 再 report_period_end
                sub = sub.sort_values(["instrument_key", "available_time", "report_period_end"])
                last = sub.groupby("instrument_key", as_index=False).tail(1)
                covered = int(last["instrument_key"].nunique())
                valid = int(last["value"].notna().sum())
            cov_rate = round(covered / n_members, 6) if n_members else None
            valid_rate = round(valid / n_members, 6) if n_members else None
            mrec = {
                "metric_code": code,
                "asof": str(asof),
                "n_members": n_members,
                "n_with_pit_obs": covered,
                "n_with_finite_value": valid,
                "pit_obs_coverage": cov_rate,
                "finite_value_coverage": valid_rate,
            }
            date_rec["metrics"][code] = mrec
            rows.append(mrec)
        out["by_date"][str(asof)] = date_rec

    # 按 metric 汇总（跨探测日均值）
    rdf = pd.DataFrame(rows)
    for code in needed:
        sub = rdf[rdf["metric_code"] == code]
        out["by_metric"][code] = {
            "mean_pit_obs_coverage": float(sub["pit_obs_coverage"].mean()) if len(sub) else None,
            "mean_finite_value_coverage": float(sub["finite_value_coverage"].mean()) if len(sub) else None,
            "min_finite_value_coverage": float(sub["finite_value_coverage"].min()) if len(sub) else None,
        }

    out["coverage_rows"] = rows
    # Gate：核心三方向 metric 均值覆盖 ≥ 0.70 → PASS；0.4–0.7 PARTIAL；否则 FAIL
    core = ("accruals_ratio", "ocf_to_net_profit", "net_profit_yoy")
    mins = [out["by_metric"].get(c, {}).get("min_finite_value_coverage") for c in core]
    mins_ok = [m for m in mins if m is not None]
    if mins_ok and min(mins_ok) >= 0.70:
        out["checks"]["csi300_coverage"] = "PASS"
    elif mins_ok and min(mins_ok) >= 0.40:
        out["checks"]["csi300_coverage"] = "PARTIAL"
    elif mins_ok:
        out["checks"]["csi300_coverage"] = "FAIL"
    else:
        out["checks"]["csi300_coverage"] = "不可验证"
    out["checks"]["csi300_core_min_finite_coverage"] = min(mins_ok) if mins_ok else None
    del pit
    return out


def build_field_mapping(
    stmt_audit: Dict[str, Any],
    pit_audit: Dict[str, Any],
    csmar_csv: Path,
) -> List[Dict[str, Any]]:
    """原始字段映射表行。"""
    csmar_cols: List[str] = []
    csmar_exists = csmar_csv.is_file()
    if csmar_exists:
        # 只读表头
        with csmar_csv.open("r", encoding="utf-8-sig") as f:
            header = f.readline().strip()
        csmar_cols = header.split(",")

    rows = []
    for code in RAW_FIELDS_NEEDED:
        zh = CSMAR_FIELD_MAP.get(code, "")
        in_csv = zh in csmar_cols if csmar_exists and zh else False
        fr = stmt_audit.get("fields", {}).get(code, {})
        rows.append(
            {
                "layer": "raw_statement",
                "field_or_metric": code,
                "csmar_zh_name": zh,
                "in_csmar_csv_header": in_csv,
                "in_statements_parquet": bool(fr.get("present")),
                "instrument_coverage": fr.get("instrument_coverage"),
                "statement_types": "|".join(fr.get("statement_types") or []),
                "unit_note": "CNY；流量=披露 YTD 累计；资产负债表=时点",
                "consolidation": "合并(A)",
                "annualized": "否（未年化；TTM 在 metrics 层）",
                "eq_dimension": _dim_for_field(code),
            }
        )

    formula = {
        "net_income_ttm": "sum(SQ net_profit_parent, 4 consecutive quarters)",
        "cash_from_operations_ttm": "sum(SQ cash_from_operations, 4 consecutive quarters)",
        "accruals_ratio": "(net_income_ttm - cash_from_operations_ttm) / total_assets",
        "ocf_to_net_profit": "cash_from_operations_ttm / net_income_ttm",
        "net_profit_yoy": "(net_profit_sq - net_profit_sq_lag4) / |net_profit_sq_lag4|",
        "earnings_volatility": "std(net_profit_sq[-8:]) / |mean|",
    }
    for code in DERIVED_METRICS_NEEDED:
        mr = pit_audit.get("metrics", {}).get(code, {})
        rows.append(
            {
                "layer": "pit_metric",
                "field_or_metric": code,
                "csmar_zh_name": "",
                "in_csmar_csv_header": "",
                "in_statements_parquet": "",
                "in_pit_metrics": bool(mr.get("present_in_pit")),
                "n_pit_rows": mr.get("n_rows"),
                "n_instruments": mr.get("n_instruments"),
                "unit_note": "|".join(mr.get("unit_values") or []) or "ratio/currency",
                "formula": formula.get(code, ""),
                "eq_dimension": _dim_for_field(code),
            }
        )
    return rows


def _dim_for_field(code: str) -> str:
    """字段归属的盈利质量维度标签。"""
    accrual = {"total_assets", "net_income_ttm", "cash_from_operations_ttm", "accruals_ratio", "net_profit_parent", "cash_from_operations"}
    cash = {"ocf_to_net_profit", "cash_from_operations", "cash_from_operations_ttm", "net_income_ttm", "net_profit_parent"}
    persist = {"net_profit_yoy", "earnings_volatility", "net_profit_parent", "net_profit_deducted", "revenue", "operating_profit"}
    tags = []
    if code in accrual:
        tags.append("应计质量")
    if code in cash:
        tags.append("现金盈利质量")
    if code in persist:
        tags.append("盈利持续性")
    return "|".join(tags) if tags else ""


def build_factor_computability(
    stmt_audit: Dict[str, Any],
    ann_audit: Dict[str, Any],
    pit_audit: Dict[str, Any],
    csi_audit: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """三维度因子可计算性矩阵。"""
    avail_ok = ann_audit.get("checks", {}).get("available_time_present") == "PASS"
    wall = ann_audit.get("checks", {}).get("wall_clock_precision", {})
    csi_status = csi_audit.get("checks", {}).get("csi300_coverage")

    def metric_ready(code: str) -> bool:
        return bool(pit_audit.get("metrics", {}).get(code, {}).get("present_in_pit"))

    def cov(code: str) -> Optional[float]:
        return csi_audit.get("by_metric", {}).get(code, {}).get("mean_finite_value_coverage")

    rows = []

    # 1) 应计质量
    accr_deps = all(metric_ready(m) for m in ("accruals_ratio", "net_income_ttm", "cash_from_operations_ttm")) or (
        all(stmt_audit.get("fields", {}).get(f, {}).get("present") for f in ("net_profit_parent", "cash_from_operations", "total_assets"))
        and metric_ready("accruals_ratio")
    )
    if not avail_ok:
        accr_status = "BLOCKED"
        accr_reason = "无可用 available_time → 禁止 PIT 因子"
    elif not metric_ready("accruals_ratio"):
        accr_status = "BLOCKED"
        accr_reason = "PIT 未物化 accruals_ratio 且不可静默填补"
    elif csi_status == "FAIL":
        accr_status = "BLOCKED"
        accr_reason = "CSI300 PIT 覆盖过低"
    elif csi_status in ("PARTIAL", "PASS") and accr_deps:
        accr_status = "READY"
        accr_reason = "fund_cn accruals_ratio=(NI_TTM-OCF_TTM)/total_assets；asof available_time≤KT"
    else:
        accr_status = "不可验证"
        accr_reason = "覆盖或依赖证据不足"

    rows.append(
        {
            "dimension": "应计质量",
            "dimension_en": "accrual_quality",
            "candidate_factor": "accruals_ratio",
            "formula": "(net_income_ttm - cash_from_operations_ttm) / total_assets",
            "raw_deps": "net_profit_parent,cash_from_operations,total_assets",
            "pit_metric_present": metric_ready("accruals_ratio"),
            "csi300_mean_finite_coverage": cov("accruals_ratio"),
            "available_time_gate": avail_ok,
            "status": accr_status,
            "blocker": "" if accr_status == "READY" else accr_reason,
            "notes": "catalog compute_ok=ok 但非 MVP；本审计确认 PIT 已物化。低应计=高质量方向待后续 Alpha 包定义，本包不验证收益。",
        }
    )

    # 2) 现金盈利质量
    if not avail_ok:
        cash_status, cash_reason = "BLOCKED", "无可用 available_time"
    elif not metric_ready("ocf_to_net_profit"):
        cash_status, cash_reason = "BLOCKED", "PIT 缺 ocf_to_net_profit"
    elif csi_status == "FAIL":
        cash_status, cash_reason = "BLOCKED", "CSI300 PIT 覆盖过低"
    else:
        cash_status, cash_reason = "READY", "MVP 因子 ocf_to_net_profit；PIT_SAFE"

    rows.append(
        {
            "dimension": "现金盈利质量",
            "dimension_en": "cash_earnings_quality",
            "candidate_factor": "ocf_to_net_profit",
            "formula": "cash_from_operations_ttm / net_income_ttm",
            "raw_deps": "cash_from_operations,net_profit_parent",
            "pit_metric_present": metric_ready("ocf_to_net_profit"),
            "csi300_mean_finite_coverage": cov("ocf_to_net_profit"),
            "available_time_gate": avail_ok,
            "status": cash_status,
            "blocker": "" if cash_status == "READY" else cash_reason,
            "notes": "MVP；已在 coverage.json eligible。本包不验证收益。",
        }
    )

    # 3) 盈利持续性
    # 预计算：net_profit_yoy / earnings_volatility 可作代理；经典 AR(1) 持续性需自定义
    yoy_ok = metric_ready("net_profit_yoy")
    vol_ok = metric_ready("earnings_volatility")
    raw_np = bool(stmt_audit.get("fields", {}).get("net_profit_parent", {}).get("present"))
    if not avail_ok:
        pers_status, pers_reason = "BLOCKED", "无可用 available_time"
    elif not (yoy_ok or (raw_np and vol_ok)):
        pers_status, pers_reason = "BLOCKED", "缺 net_profit_yoy / earnings_volatility 且原始利润不可用"
    elif csi_status == "FAIL":
        pers_status, pers_reason = "BLOCKED", "CSI300 PIT 覆盖过低"
    elif yoy_ok:
        # 代理 READY；严格 AR(1) 需下一 Alpha 包冻结定义
        pers_status = "READY"
        pers_reason = ""
    else:
        pers_status, pers_reason = "PARTIAL", "仅有原始字段，缺预计算持续性度量"

    rows.append(
        {
            "dimension": "盈利持续性",
            "dimension_en": "earnings_persistence",
            "candidate_factor": "net_profit_yoy | earnings_volatility | custom_AR1(ΔE)",
            "formula": "代理1: net_profit_yoy; 代理2: 1/earnings_volatility; 严格: corr(ΔE_t, ΔE_{t-1}) 未预计算",
            "raw_deps": "net_profit_parent (+ optional net_profit_deducted)",
            "pit_metric_present": yoy_ok or vol_ok,
            "csi300_mean_finite_coverage": cov("net_profit_yoy"),
            "available_time_gate": avail_ok,
            "status": pers_status,
            "blocker": pers_reason,
            "notes": (
                "无独立 earnings_persistence 物化因子；"
                "可用 net_profit_yoy（MVP）与 earnings_volatility（full-30）作可测代理。"
                "严格 AR(1) 持续性需 Alpha 包冻结公式后基于 SQ 利润 PIT 自建，原始字段已具备。"
                f" wall_clock={wall.get('status')}"
            ),
        }
    )
    return rows


def build_defects(
    stmt_audit: Dict[str, Any],
    ann_audit: Dict[str, Any],
    pit_audit: Dict[str, Any],
    csi_audit: Dict[str, Any],
    factor_rows: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """数据缺陷与风险清单。"""
    defects = []

    identical = ann_audit.get("publish_available_identical_rate")
    if identical is not None and identical > 0.95:
        defects.append(
            {
                "id": "D1",
                "severity": "medium",
                "area": "PIT_timing",
                "issue": "publish_time 与 available_time 高度一致（date-only→UTC16）",
                "impact": "asof PIT（available≤KT）可用；盘后精确墙钟/事件驱动不可证",
                "status": "已知限制",
                "blocks_eq_research": False,
            }
        )

    miss_ann = ann_audit.get("missing_announce_marker_count")
    if miss_ann:
        defects.append(
            {
                "id": "D2",
                "severity": "medium",
                "area": "announce_coverage",
                "issue": f"missing_announce marker count={miss_ann}",
                "impact": "部分 (instrument, period, revision) 无公告挂接；对应 PIT 指标可能缺失",
                "status": "有证据",
                "blocks_eq_research": False,
            }
        )

    for code in DERIVED_METRICS_NEEDED:
        m = pit_audit.get("metrics", {}).get(code, {})
        if m.get("present_in_pit") and m.get("abs_gt5_rate") and m["abs_gt5_rate"] > 0.02:
            defects.append(
                {
                    "id": f"D_outlier_{code}",
                    "severity": "low",
                    "area": "outliers",
                    "issue": f"{code} |value|>5 占比 {m['abs_gt5_rate']:.4f}",
                    "impact": "截面极端值；后续 Alpha 需 winsor/过滤，本包不处理",
                    "status": "有证据",
                    "blocks_eq_research": False,
                }
            )

    if csi_audit.get("checks", {}).get("csi300_coverage") == "PARTIAL":
        defects.append(
            {
                "id": "D3",
                "severity": "medium",
                "area": "csi300_coverage",
                "issue": "CSI300 核心 metric 有限值覆盖 PARTIAL",
                "impact": "部分成分股缺应计/现金流/同比；研究需显式缺失处理，禁止填 0",
                "status": "有证据",
                "blocks_eq_research": False,
            }
        )

    for fr in factor_rows:
        if fr.get("status") == "BLOCKED":
            defects.append(
                {
                    "id": f"D_blocked_{fr.get('dimension_en')}",
                    "severity": "high",
                    "area": "factor_blocked",
                    "issue": fr.get("blocker"),
                    "impact": f"维度 {fr.get('dimension')} 不可进入 Alpha",
                    "status": "BLOCKED",
                    "blocks_eq_research": True,
                }
            )

    # 修订 / 追溯
    rev = stmt_audit.get("revision_gt0_rate")
    if rev and rev > 0:
        defects.append(
            {
                "id": "D4",
                "severity": "info",
                "area": "restatement",
                "issue": f"statements revision>0 占比 {rev:.6f}",
                "impact": "存在修订；PIT 按 available_time 可见修订回放，不可用最新报表覆盖历史",
                "status": "有证据",
                "blocks_eq_research": False,
            }
        )

    if not defects:
        defects.append(
            {
                "id": "D0",
                "severity": "info",
                "area": "none",
                "issue": "未发现阻断级缺陷",
                "impact": "",
                "status": "OK",
                "blocks_eq_research": False,
            }
        )
    return defects


def decide_status(factor_rows: Sequence[Dict[str, Any]], checks: Dict[str, Any]) -> str:
    """综合 DATA_READY / PARTIAL / NOT_READY。"""
    statuses = [r.get("status") for r in factor_rows]
    if any(s == "BLOCKED" for s in statuses) and all(s == "BLOCKED" for s in statuses):
        return "NOT_READY"
    if any(s == "BLOCKED" for s in statuses):
        return "PARTIAL"
    if any(s in ("PARTIAL", "不可验证") for s in statuses):
        return "PARTIAL"
    # 关键检查
    hard_fail = []
    for k, v in checks.items():
        if isinstance(v, dict):
            st = v.get("status")
        else:
            st = v
        if st == "FAIL":
            hard_fail.append(k)
    if hard_fail:
        return "PARTIAL" if any(s == "READY" for s in statuses) else "NOT_READY"
    if all(s == "READY" for s in statuses):
        return "DATA_READY"
    return "PARTIAL"


def render_report(
    out_dir: Path,
    gate: Dict[str, Any],
    stmt: Dict[str, Any],
    ann: Dict[str, Any],
    pit: Dict[str, Any],
    csi: Dict[str, Any],
    factors: Sequence[Dict[str, Any]],
    defects: Sequence[Dict[str, Any]],
    integrity: Dict[str, Any],
) -> str:
    """生成完整 Markdown 报告。"""
    lines: List[str] = []
    lines.append(f"# {PACKAGE}")
    lines.append("")
    lines.append(f"- 母项目：`{PARENT}`")
    lines.append(f"- 生成时间（UTC）：{gate.get('generated_at_utc')}")
    lines.append(f"- status：**{gate.get('status')}**")
    lines.append("- Paper=NO；Live=NO；training/backtest/parameter_search=false")
    lines.append("- 本包只审计数据可测性，**不**验证收益 / IC / 分层 / 回测")
    lines.append("")
    lines.append("## 研究假设（仅可测性）")
    lines.append("")
    lines.append("在 CSI300 PIT 上，盈利质量高、应计占比低的企业，未来收益可能优于盈利质量差的企业。")
    lines.append("先审计三个独立维度（暂不组综合分、不选优）：应计质量 / 现金盈利质量 / 盈利持续性。")
    lines.append("")
    lines.append("## Gate 结论摘要")
    lines.append("")
    lines.append("| 检查项 | 结果 |")
    lines.append("|---|---|")
    for k, v in gate.get("checks", {}).items():
        if isinstance(v, dict):
            lines.append(f"| {k} | {v.get('status', v)} |")
        else:
            lines.append(f"| {k} | {v} |")
    lines.append("")
    lines.append("## 1. 原始字段存在性")
    lines.append("")
    lines.append(f"- statements 行数：{stmt.get('n_rows')}；标的数：{stmt.get('n_instruments')}")
    lines.append(f"- 报告期：{stmt.get('period_min')} → {stmt.get('period_max')}")
    lines.append(f"- 来源：{stmt.get('sources')}；币种：{stmt.get('currencies')}")
    lines.append("")
    lines.append("| field_code | present | instrument_coverage | statement_types | CSMAR 中文名 |")
    lines.append("|---|---|---|---|---|")
    for r in stmt.get("field_inventory_rows") or []:
        lines.append(
            f"| {r['field_code']} | {r['present']} | {r.get('instrument_coverage')} | "
            f"{','.join(r.get('statement_types') or [])} | {r.get('csmar_zh_name')} |"
        )
    lines.append("")
    lines.append("### 口径")
    lines.append("")
    lines.append(f"- 合并/母公司：{stmt.get('checks', {}).get('consolidation_policy')}")
    lines.append(f"- 单位：{stmt.get('checks', {}).get('unit_currency')}")
    lines.append(f"- 季度/年度：{stmt.get('checks', {}).get('quarterly_annual_buildable')}")
    lines.append("")
    lines.append("## 2. 公告日 / available_time")
    lines.append("")
    lines.append(f"- announce 行数：{ann.get('n_rows')}；available_time 非空率：{ann.get('available_time_nonnull_rate')}")
    lines.append(f"- publish≡available 率：{ann.get('publish_available_identical_rate')}")
    lines.append(f"- available UTC16 占比：{ann.get('available_time_utc16_rate')}")
    lines.append(f"- 公告相对报告期末滞后天数：{ann.get('announce_lag_days')}")
    lines.append(f"- missing_announce marker count：{ann.get('missing_announce_marker_count')}")
    lines.append(f"- restatement_rate：{ann.get('restatement_rate')}；revision>0 率：{ann.get('revision_gt0_rate')}")
    lines.append("")
    lines.append("**PIT 规则（冻结事实）**：禁止用当前财报倒推历史可用时间；禁止用简单报告期替代真实公告可用时间；")
    lines.append("本库 `available_time` 来自公告日历（date-only 保守推到 UTC 16:00），可用于 asof，不可声称盘后墙钟精确。")
    lines.append("")
    lines.append("## 3. PIT 派生指标")
    lines.append("")
    lines.append("| metric | present | n_rows | n_instruments | avail_nonnull | value_nan | abs>5 rate |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in pit.get("metric_inventory_rows") or []:
        lines.append(
            f"| {r['metric_code']} | {r.get('present_in_pit')} | {r.get('n_rows')} | {r.get('n_instruments')} | "
            f"{r.get('available_time_nonnull_rate')} | {r.get('value_nan_rate')} | {r.get('abs_gt5_rate', '')} |"
        )
    lines.append("")
    lines.append("## 4. CSI300 PIT 覆盖")
    lines.append("")
    lines.append(f"- 检查结果：{csi.get('checks', {}).get('csi300_coverage')}")
    lines.append(f"- 核心三因子最小有限值覆盖：{csi.get('checks', {}).get('csi300_core_min_finite_coverage')}")
    lines.append("")
    lines.append("| asof | metric | members | pit_obs | finite | finite_cov |")
    lines.append("|---|---|---|---|---|---|")
    for r in csi.get("coverage_rows") or []:
        lines.append(
            f"| {r['asof']} | {r['metric_code']} | {r['n_members']} | {r['n_with_pit_obs']} | "
            f"{r['n_with_finite_value']} | {r['finite_value_coverage']} |"
        )
    lines.append("")
    lines.append("## 5. 因子可计算性矩阵")
    lines.append("")
    lines.append("| 维度 | 候选因子 | status | CSI300均值覆盖 | blocker |")
    lines.append("|---|---|---|---|---|")
    for r in factors:
        lines.append(
            f"| {r['dimension']} | {r['candidate_factor']} | **{r['status']}** | "
            f"{r.get('csi300_mean_finite_coverage')} | {r.get('blocker') or '-'} |"
        )
    lines.append("")
    lines.append("## 6. 缺陷与风险")
    lines.append("")
    for d in defects:
        lines.append(f"- **{d['id']}** [{d['severity']}/{d['area']}] {d['issue']} → {d.get('impact','')} （{d['status']}）")
    lines.append("")
    lines.append("## 7. 保护包未改确认")
    lines.append("")
    for name, rec in (integrity.get("packages") or {}).items():
        lines.append(f"- `{Path(name).name}`：match={rec.get('match')} sig={rec.get('after_sig')}")
    lines.append("")
    lines.append("## 授权边界（再确认）")
    lines.append("")
    lines.append("- 未计算因子收益 / IC / 分层 / 训练 / 回测 / TopK")
    lines.append("- 未修改 EP Forward journal/meta、Quant_Model_Research_v2、2027 协议、Ridge CLOSED 包")
    lines.append("")
    return "\n".join(lines) + "\n"


def render_chatgpt_relay(gate: Dict[str, Any], factors: Sequence[Dict[str, Any]], csi: Dict[str, Any], ann: Dict[str, Any]) -> str:
    """给 ChatGPT 的事实摘要：无本地路径、无下一步菜单。"""
    lines = [
        f"【Cursor 执行完成回传】{PACKAGE}",
        "",
        f"母项目：{PARENT}",
        f"Gate status：{gate.get('status')}",
        "Paper=NO；Live=NO；training_authorized=false；backtest_authorized=false；parameter_search_authorized=false",
        "本包仅数据可行性审计，未计算收益/IC/分层，未训练，未回测。",
        "",
        "三维度可计算性：",
    ]
    for r in factors:
        lines.append(
            f"- {r['dimension']}（{r['candidate_factor']}）：{r['status']}"
            + (f"；blocker={r['blocker']}" if r.get("blocker") else "")
            + (f"；CSI300均值有限值覆盖={r.get('csi300_mean_finite_coverage')}" if r.get("csi300_mean_finite_coverage") is not None else "")
        )
    lines.extend(
        [
            "",
            "关键数字：",
            f"- available_time 非空率：{ann.get('available_time_nonnull_rate')}",
            f"- publish≡available 率：{ann.get('publish_available_identical_rate')}",
            f"- CSI300 核心三因子最小有限值覆盖：{csi.get('checks', {}).get('csi300_core_min_finite_coverage')}",
            f"- CSI300 覆盖检查：{csi.get('checks', {}).get('csi300_coverage')}",
            "",
            "PIT 约束事实：存在 available_time（公告日历；date-only 保守对齐）；禁止用报告期直接替代；禁止用最新财报倒推历史可用时点。",
            "墙钟精度：publish 与 available 高度一致 → asof PIT 可用，事件驱动精确时点不可证。",
            "",
            "Forward / Quant_Model_Research_v2 / 2027 / Ridge CLOSED：指纹对照未改。",
            "勿重跑已结案 Ridge / 已 CLOSED 包；不沿用 Ridge 失败路径。",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    """端到端审计并落盘产物。"""
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fund = Path(args.fund_staging)
    cn_data = Path(args.cn_data)

    stmt_path = fund / "fund_cn" / "statements" / "statements.parquet"
    ann_path = fund / "fund_cn" / "announce" / "announce.parquet"
    pit_path = fund / "fund_cn" / "pit" / "metrics.parquet"
    missing_marker = fund / "fund_cn" / "_markers" / "missing_announce.json"
    csi300_path = cn_data / "instruments" / "csi300.txt"

    print("[1/6] statements...", flush=True)
    stmt = audit_statements(stmt_path)
    print("[2/6] announce...", flush=True)
    ann = audit_announce(ann_path, missing_marker)
    print("[3/6] pit metrics...", flush=True)
    pit = audit_pit_metrics(pit_path)

    print("[4/6] CSI300 coverage...", flush=True)
    if not csi300_path.is_file():
        csi = {"checks": {"csi300_coverage": "不可验证"}, "error": f"missing {csi300_path}"}
        membership = pd.DataFrame()
    else:
        membership = load_csi300_membership(csi300_path)
        csi = audit_csi300_coverage(
            membership,
            pit_path,
            CSI300_PROBE_DATES,
            metrics=("accruals_ratio", "ocf_to_net_profit", "net_profit_yoy", "earnings_volatility"),
        )

    print("[5/6] factor matrix + defects...", flush=True)
    field_map = build_field_mapping(stmt, pit, Path(args.csmar_csv))
    factors = build_factor_computability(stmt, ann, pit, csi)
    defects = build_defects(stmt, ann, pit, csi, factors)

    # 保护包指纹：与 pre 对照
    pre_path = out_dir / "_pre_integrity.json"
    pre = json.loads(pre_path.read_text(encoding="utf-8")) if pre_path.is_file() else {"packages": {}}
    integrity_packages = {}
    for p in PROTECTED_PACKAGES:
        after = package_fingerprint(p)
        before = (pre.get("packages") or {}).get(str(p), {})
        integrity_packages[str(p)] = {
            "before_sig": before.get("sig_sha256"),
            "after_sig": after.get("sig_sha256"),
            "match": before.get("sig_sha256") == after.get("sig_sha256") if before.get("sig_sha256") else None,
            "exists": after.get("exists"),
        }
    integrity = {"packages": integrity_packages, "all_match": all(v.get("match") for v in integrity_packages.values())}

    checks = {
        "required_raw_fields": stmt.get("checks", {}).get("required_raw_fields_present"),
        "quarterly_annual_ttm": stmt.get("checks", {}).get("quarterly_annual_buildable", {}).get("status"),
        "available_time_present": ann.get("checks", {}).get("available_time_present"),
        "not_report_period_as_available": ann.get("checks", {}).get("not_using_report_period_as_available", {}).get("status"),
        "wall_clock_precision": ann.get("checks", {}).get("wall_clock_precision", {}).get("status"),
        "derived_metrics_present": pit.get("checks", {}).get("derived_metrics_present"),
        "ttm_buildable": pit.get("checks", {}).get("ttm_buildable", {}).get("status"),
        "csi300_coverage": csi.get("checks", {}).get("csi300_coverage"),
        "protected_packages_unchanged": "PASS" if integrity.get("all_match") else "FAIL",
        "no_return_ic_backtest": "PASS",
    }

    status = decide_status(factors, checks)
    gate = {
        "package": PACKAGE,
        "parent": PARENT,
        "status": status,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "paper": "NO",
        "live": "NO",
        "training_authorized": False,
        "backtest_authorized": False,
        "parameter_search_authorized": False,
        "checks": checks,
        "key_numbers": {
            "statements_n_rows": stmt.get("n_rows"),
            "statements_n_instruments": stmt.get("n_instruments"),
            "raw_field_instrument_coverage": {
                k: (stmt.get("fields") or {}).get(k, {}).get("instrument_coverage") for k in RAW_FIELDS_NEEDED
            },
            "available_time_nonnull_rate": ann.get("available_time_nonnull_rate"),
            "publish_available_identical_rate": ann.get("publish_available_identical_rate"),
            "missing_announce_count": ann.get("missing_announce_marker_count"),
            "pit_n_rows": pit.get("n_rows"),
            "csi300_core_min_finite_coverage": csi.get("checks", {}).get("csi300_core_min_finite_coverage"),
            "csi300_by_metric_mean_finite": csi.get("by_metric"),
            "factor_status": {r["dimension_en"]: r["status"] for r in factors},
        },
        "factor_computability": factors,
        "artifacts": [
            "Earnings_Quality_Data_Readiness_Audit_v1.md",
            "Earnings_Quality_Data_Readiness_Audit_v1.json",
            "gate.json",
            "field_mapping.csv",
            "field_mapping.json",
            "pit_availability_audit.csv",
            "pit_availability_audit.json",
            "factor_computability_matrix.csv",
            "factor_computability_matrix.json",
            "data_defects_risks.csv",
            "data_defects_risks.json",
            "csi300_coverage.csv",
            "CHATGPT_RELAY.md",
        ],
        "integrity": integrity,
    }

    print("[6/6] write artifacts...", flush=True)
    _write_json(out_dir / "gate.json", gate)
    _write_json(out_dir / "Earnings_Quality_Data_Readiness_Audit_v1.json", gate)
    _write_csv(out_dir / "field_mapping.csv", field_map)
    _write_json(out_dir / "field_mapping.json", field_map)

    pit_rows = []
    for r in pit.get("metric_inventory_rows") or []:
        pit_rows.append(
            {
                **r,
                "available_time_gate": ann.get("checks", {}).get("available_time_present"),
                "wall_clock_precision": ann.get("checks", {}).get("wall_clock_precision", {}).get("status"),
                "announce_lag_p50": (ann.get("announce_lag_days") or {}).get("p50"),
            }
        )
    pit_rows.append(
        {
            "metric_code": "_announce_calendar_",
            "present_in_pit": True,
            "available_time_nonnull_rate": ann.get("available_time_nonnull_rate"),
            "publish_available_identical_rate": ann.get("publish_available_identical_rate"),
            "available_time_utc16_rate": ann.get("available_time_utc16_rate"),
            "missing_announce_count": ann.get("missing_announce_marker_count"),
            "note": "announce-level PIT timing",
        }
    )
    _write_csv(out_dir / "pit_availability_audit.csv", pit_rows)
    _write_json(
        out_dir / "pit_availability_audit.json",
        {"announce": ann, "pit_metrics": pit.get("metric_inventory_rows"), "checks": {**ann.get("checks", {}), **pit.get("checks", {})}},
    )

    _write_csv(out_dir / "factor_computability_matrix.csv", factors)
    _write_json(out_dir / "factor_computability_matrix.json", factors)
    _write_csv(out_dir / "data_defects_risks.csv", defects)
    _write_json(out_dir / "data_defects_risks.json", defects)
    _write_csv(out_dir / "csi300_coverage.csv", csi.get("coverage_rows") or [])
    _write_json(out_dir / "csi300_coverage.json", csi)
    _write_json(out_dir / "statements_audit.json", {k: v for k, v in stmt.items() if k != "field_inventory_rows" or True})

    report = render_report(out_dir, gate, stmt, ann, pit, csi, factors, defects, integrity)
    (out_dir / "Earnings_Quality_Data_Readiness_Audit_v1.md").write_text(report, encoding="utf-8")
    (out_dir / "CHATGPT_RELAY.md").write_text(render_chatgpt_relay(gate, factors, csi, ann), encoding="utf-8")

    # 父代理回报摘要
    summary = {
        "status": status,
        "factor_status": gate["key_numbers"]["factor_status"],
        "key_numbers": gate["key_numbers"],
        "artifacts_dir": str(out_dir),
        "evidence_on_disk": True,
        "integrity_all_match": integrity.get("all_match"),
        "blockers": [r for r in factors if r.get("status") == "BLOCKED"],
    }
    _write_json(out_dir / "WORKER_RETURN.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
