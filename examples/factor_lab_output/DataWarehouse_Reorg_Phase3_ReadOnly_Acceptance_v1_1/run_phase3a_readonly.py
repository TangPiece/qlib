#!/usr/bin/env python3
"""Phase 3A 只读验收。

只扫描、对账、输出报告。禁止改数据仓、Registry、别名、脚本、Qlib bin、Forward。
发现差异只记录，不修复。
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import pyarrow.parquet as pq

DATA = Path("/Users/900game/Desktop/ai/qlib/data")
PHASE1 = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DataWarehouse_Reorg_Phase1_Spec_v1")
PHASE2 = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DataWarehouse_Reorg_Phase2_Migration_v1")
OUT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DataWarehouse_Reorg_Phase3_ReadOnly_Acceptance_v1_1")
FWD = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1")
CN = Path("/Users/900game/.qlib/qlib_data/cn_data")
EXAMPLES = Path("/Users/900game/Desktop/ai/qlib/examples")
CONSOLE = EXAMPLES / "console"

# 数据集验收清单：路径用 Phase 2 实际落点，不用 Phase 1 计划路径
DATASETS = [
    {"dataset_id": "astock_daily", "actual_path": "bars/stock/1d/base", "legacy_alias": "A股数据/_parquet/daily", "data_layer": "base", "date_col": "日期", "source": "purchased_unadjusted_panel", "adjustment_method": "unadjusted_plus_backward_factor", "pit_status": "NOT_APPLICABLE_BAR", "purchased_end": "2026-11-12", "update_method": "increment_after_purchased_end_ohlcv_only", "schema_version": "astock_daily_v1"},
    {"dataset_id": "astock_derived_daily", "actual_path": "derived/astock_daily", "legacy_alias": "A股数据/_parquet/derived/daily", "data_layer": "derived", "date_col": None, "source": "derived_from_astock_daily", "adjustment_method": "derived", "pit_status": "DERIVED_NOT_RAW", "purchased_end": "2026-11-12", "update_method": "rebuild_from_base_not_this_phase", "schema_version": "astock_derived_daily_v1"},
    {"dataset_id": "astock_adj_close_backward", "actual_path": "derived/astock_adj_close_backward", "legacy_alias": "A股数据/_parquet/derived/daily_extra/ADJ_CLOSE_BACKWARD", "data_layer": "derived", "date_col": None, "source": "derived_from_astock_daily", "adjustment_method": "hfq_close", "pit_status": "DERIVED_NOT_RAW", "purchased_end": "2026-11-12", "update_method": "rebuild_from_base_not_this_phase", "schema_version": "astock_adj_close_backward_v1"},
    {"dataset_id": "security_master", "actual_path": "instruments/stock/security/security_master.parquet", "legacy_alias": "A股数据/_parquet/security/security_master.parquet", "data_layer": "base", "date_col": None, "source": "purchased_security_master", "adjustment_method": "none", "pit_status": "CURRENT_MASTER_NOT_HISTORICAL_NAME_PIT", "purchased_end": "2026-10-22", "update_method": "unavailable_auto", "schema_version": "security_master_v1"},
    {"dataset_id": "name_changes", "actual_path": "instruments/stock/security_events/name_changes.parquet", "legacy_alias": "A股数据/_parquet/security_events/name_changes.parquet", "data_layer": "base", "date_col": None, "source": "purchased_name_changes", "adjustment_method": "none", "pit_status": "EVENT_TABLE_NOT_FULL_NAME_PIT_REFRESH", "purchased_end": "2026-10-29", "update_method": "unavailable_auto", "schema_version": "name_changes_v1"},
    {"dataset_id": "astock_statements", "actual_path": "fundamentals/statements", "legacy_alias": "A股数据/_parquet/fundamentals", "data_layer": "base", "date_col": None, "source": "purchased_per_stock_statements", "adjustment_method": "none", "pit_status": "STATEMENT_FILES_NOT_PIT_LONG_TABLE", "purchased_end": None, "update_method": "unavailable_auto", "schema_version": "astock_statements_v1"},
    {"dataset_id": "etf_raw_daily", "actual_path": "bars/etf/1d/base/raw", "legacy_alias": "全市场ETF复权日线分时数据/日线数据", "data_layer": "base", "date_col": "trade_date", "source": "purchased_unadjusted_ohlc", "adjustment_method": "raw", "pit_status": "NOT_APPLICABLE_BAR", "purchased_end": "2026-12-11", "update_method": "increment_after_purchased_end_ohlc", "schema_version": "etf_raw_daily_v1"},
    {"dataset_id": "etf_qfq_daily", "actual_path": "bars/etf/1d/base/qfq_purchased", "legacy_alias": "全市场ETF复权日线分时数据/ETF前复权/日线", "data_layer": "base", "date_col": "trade_date", "source": "purchased_materialized_copy", "adjustment_method": "qfq", "pit_status": "QFQ_DEPENDS_ON_ASOF_2026-12-11", "purchased_end": "2026-12-11", "update_method": "keep_purchased_copy_no_dedup_this_phase", "schema_version": "etf_qfq_daily_v1", "adjustment_asof_date": "2026-12-11"},
    {"dataset_id": "etf_hfq_daily", "actual_path": "bars/etf/1d/base/hfq_purchased", "legacy_alias": "全市场ETF复权日线分时数据/ETF后复权/日线", "data_layer": "base", "date_col": "trade_date", "source": "purchased_materialized_copy", "adjustment_method": "hfq", "pit_status": "HFQ_VERSION_LOCKED_TO_PURCHASED", "purchased_end": "2026-12-11", "update_method": "keep_purchased_copy_no_dedup_this_phase", "schema_version": "etf_hfq_daily_v1", "adjustment_asof_date": "2026-12-11"},
    {"dataset_id": "etf_adj_factor", "actual_path": "bars/etf/1d/base/adj_factor", "legacy_alias": "全市场ETF复权日线分时数据/复权因子数据", "data_layer": "base", "date_col": None, "source": "standalone_table_through_20261023", "adjustment_method": "adj_factor", "pit_status": "NOT_APPLICABLE", "purchased_end": "2026-10-23", "update_method": "unavailable_auto_after_standalone_end", "schema_version": "etf_adj_factor_v1"},
    {"dataset_id": "etf_nav_share_scale", "actual_path": "bars/etf/nav/base", "legacy_alias": "全市场ETF复权日线分时数据/IOPV", "data_layer": "base", "date_col": None, "source": "standalone_nav_share_table", "adjustment_method": "none", "pit_status": "NOT_APPLICABLE", "purchased_end": "2026-11-09", "update_method": "unavailable_auto", "schema_version": "etf_nav_share_scale_v1"},
    {"dataset_id": "etf_auction_parquet", "actual_path": "bars/etf/auction/base", "legacy_alias": "全市场ETF复权日线分时数据/集合竞价", "data_layer": "base", "date_col": None, "source": "purchased_auction_parquet", "adjustment_method": "none", "pit_status": "NOT_APPLICABLE", "purchased_end": "2026-11-30", "update_method": "unavailable_auto", "schema_version": "etf_auction_parquet_v1"},
    {"dataset_id": "etf_auction_csv_archive", "actual_path": "archive/auction_csv/按交易日", "legacy_alias": "全市场ETF复权日线分时数据/集合竞价/按交易日", "data_layer": "archive", "date_col": None, "source": "purchased_auction_csv", "adjustment_method": "none", "pit_status": "ARCHIVE_ONLY", "purchased_end": "2026-12-11", "update_method": "archive_only", "schema_version": "etf_auction_csv_v1"},
    {"dataset_id": "index_daily", "actual_path": "bars/index/1d/base", "legacy_alias": "全市场指数-全量数据/index_parquet/daily", "data_layer": "base", "date_col": "time", "source": "purchased_index_daily", "adjustment_method": "none", "pit_status": "NOT_APPLICABLE_BAR", "purchased_end": "2026-12-25", "update_method": "increment_only_if_later_complete_session", "schema_version": "index_daily_v1"},
    {"dataset_id": "index_members", "actual_path": "instruments/index_members/index_members.parquet", "legacy_alias": "全市场指数-全量数据/index_parquet/index_components_parquet/index_members.parquet", "data_layer": "base", "date_col": "asof_date", "source": "purchased_monthly_asof_members", "adjustment_method": "none", "pit_status": "MONTHLY_ASOF_NO_PUBLISH_TIME", "purchased_end": "2026-12-11", "update_method": "unavailable_auto", "schema_version": "index_members_v1"},
    {"dataset_id": "index_weights", "actual_path": "instruments/index_weights/index_weights.parquet", "legacy_alias": "全市场指数-全量数据/index_parquet/index_components_parquet/index_weights.parquet", "data_layer": "base", "date_col": "asof_date", "source": "purchased_weight_snapshots", "adjustment_method": "none", "pit_status": "SNAPSHOT_WITH_SOURCE_DATE_NOT_FULL_PIT", "purchased_end": "2026-12-11", "update_method": "unavailable_auto", "schema_version": "index_weights_v1"},
    {"dataset_id": "fund_factors_daily", "actual_path": "factors/fund_daily/base", "legacy_alias": "fundamental_staging/factors/fund_cn/v1", "data_layer": "base", "date_col": None, "source": "derived_daily_factors_parquet", "adjustment_method": "none", "pit_status": "FILE_EXISTS_NOT_EQUAL_COMPLETE_OR_PIT", "purchased_end": "2026-11-13", "update_method": "not_in_round1", "schema_version": "fund_factors_daily_v1"},
    {"dataset_id": "fund_pit", "actual_path": "fundamentals/pit", "legacy_alias": "fundamental_staging/fund_cn/pit", "data_layer": "base", "date_col": None, "source": "pit_long_table_available_time", "adjustment_method": "none", "pit_status": "PIT_LONG_TABLE_INHERITED", "purchased_end": None, "update_method": "not_in_round1", "schema_version": "fund_pit_v1"},
    {"dataset_id": "fund_statements_sidecar", "actual_path": "fundamentals/pit/sidecar/statements", "legacy_alias": "fundamental_staging/fund_cn/statements", "data_layer": "base", "date_col": None, "source": "purchased_fund_statements_sidecar", "adjustment_method": "none", "pit_status": "SIDECAR_NOT_PIT_AUTHORITY", "purchased_end": None, "update_method": "not_in_round1", "schema_version": "fund_statements_sidecar_v1"},
    {"dataset_id": "l2_daily_factors", "actual_path": "factors/l2_daily/base", "legacy_alias": "level2_staging/factors/l2_daily/v1", "data_layer": "base", "date_col": None, "source": "purchased_or_built_daily_factor_parquet", "adjustment_method": "none", "pit_status": "RAW_MISSING_NOT_REBUILDABLE", "purchased_end": "2026-12-23", "update_method": "not_in_round1", "schema_version": "l2_daily_factors_v1"},
    {"dataset_id": "csmar", "actual_path": "fundamentals/csmar_raw", "legacy_alias": "A股上市公司财务数据", "data_layer": "raw", "date_col": None, "source": "purchased_csmar_raw_and_wide_table", "adjustment_method": "none", "pit_status": "RAW_PURCHASED_NOT_AUTO_EQUIVALENT", "purchased_end": None, "update_method": "unavailable_auto", "schema_version": "csmar_v1"},
    {"dataset_id": "power_yearbook", "actual_path": "archive/yearbook", "legacy_alias": "中国电力年鉴", "data_layer": "archive", "date_col": None, "source": "purchased_yearbook", "adjustment_method": "none", "pit_status": "ARCHIVE_ONLY", "purchased_end": None, "update_method": "archive_only", "schema_version": "power_yearbook_v1"},
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def dump(name: str, obj: Any) -> None:
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def registry_fingerprint() -> Dict[str, str]:
    root = DATA / "registry"
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = sha256_file(p)
    return out


def fingerprint_now() -> Dict[str, Any]:
    before = json.loads((PHASE1 / "research_asset_fingerprints.json").read_text(encoding="utf-8"))
    packages = []
    for item in before["packages"]:
        d = EXAMPLES / "factor_lab_output" / item["package"]
        files = {}
        for fn in ["gate.json", "REPORT.md", "FROZEN_SPEC.md", "summary.json"]:
            p = d / fn
            if p.exists():
                files[fn] = sha256_file(p)
        packages.append({"package": item["package"], "families": item["families"], "key_files": files})
    readers = []
    for item in before["hardcoded_readers"]:
        p = EXAMPLES / item["script"]
        readers.append({"script": item["script"], "sha256": sha256_file(p), "data_paths": item["data_paths"]})
    engine = {}
    for rel in ["calendars/day.txt", "instruments/all.txt", "instruments/csi300.txt"]:
        p = CN / rel
        engine[rel] = {"bytes": p.stat().st_size, "sha256": sha256_file(p)}
    market = {}
    for rel in ["server.py", "positions_view.html"]:
        p = CONSOLE / rel
        market[rel] = {"bytes": p.stat().st_size, "sha256": sha256_file(p)}
    fwd = {str(p.relative_to(FWD)): sha256_file(p) for p in sorted(FWD.rglob("*")) if p.is_file()}
    return {
        "packages": packages,
        "hardcoded_readers": readers,
        "qlib_engine_fingerprint": engine,
        "market_watch": market,
        "forward": fwd,
        "registry": registry_fingerprint(),
    }


def list_files(path: Path) -> List[Path]:
    if not path.exists():
        return []
    if path.is_file() or path.is_symlink() and path.is_file():
        return [path]
    files = []
    for dp, dns, fns in os.walk(path, followlinks=True):
        for fn in fns:
            if fn.startswith("."):
                continue
            files.append(Path(dp) / fn)
    return files


def parquet_meta(path: Path) -> Dict[str, Any]:
    pf = pq.ParquetFile(path)
    schema = pf.schema_arrow
    return {
        "num_rows": pf.metadata.num_rows,
        "fields": list(schema.names),
    }


def norm_date(v: Any) -> Optional[str]:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).replace("-", "").replace("/", "")[:8]
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    s2 = str(v)[:10]
    return s2


def date_span(path: Path, col: str) -> Tuple[Optional[str], Optional[str], int]:
    files = [path] if path.is_file() else [p for p in list_files(path) if p.suffix == ".parquet"]
    dmin = None
    dmax = None
    rows = 0
    for p in files:
        try:
            names = pq.ParquetFile(p).schema_arrow.names
        except Exception:
            continue
        if col not in names:
            continue
        df = pd.read_parquet(p, columns=[col])
        rows += len(df)
        if df.empty:
            continue
        vals = df[col].map(norm_date).dropna()
        if vals.empty:
            continue
        mn, mx = vals.min(), vals.max()
        dmin = mn if dmin is None or mn < dmin else dmin
        dmax = mx if dmax is None or mx > dmax else dmax
    return dmin, dmax, rows


def resolve_alias(old_rel: str, executed_new: str) -> Dict[str, Any]:
    old = DATA / old_rel
    rec: Dict[str, Any] = {
        "legacy_alias": old_rel,
        "exists": old.exists() or old.is_symlink(),
        "is_symlink": old.is_symlink(),
        "is_dir": old.is_dir(),
        "is_file": old.is_file(),
    }
    if executed_new == "COMPOSITE_AUCTION":
        rec["alias_type"] = "composite"
        children = []
        ok = old.is_dir() and not old.is_symlink()
        if ok:
            for child in sorted(old.iterdir()):
                item = {
                    "name": child.name,
                    "is_symlink": child.is_symlink(),
                    "exists": child.exists(),
                    "resolved": str(child.resolve().relative_to(DATA)) if child.exists() else None,
                }
                children.append(item)
                if not child.exists():
                    ok = False
        rec["children"] = children
        rec["resolved_target"] = "COMPOSITE_AUCTION"
        rec["readable"] = ok
        rec["verify_status"] = "PASS" if ok else "FAIL"
        return rec

    rec["alias_type"] = "file" if (DATA / executed_new).is_file() else "directory"
    if not (old.exists() or old.is_symlink()):
        rec["resolved_target"] = None
        rec["readable"] = False
        rec["verify_status"] = "FAIL"
        rec["reason"] = "legacy alias missing"
        return rec
    try:
        resolved = old.resolve()
        rec["resolved_target"] = str(resolved.relative_to(DATA))
    except Exception as exc:
        rec["resolved_target"] = None
        rec["readable"] = False
        rec["verify_status"] = "FAIL"
        rec["reason"] = str(exc)
        return rec
    expected = (DATA / executed_new).resolve()
    rec["readable"] = old.exists()
    rec["points_to_executed_target"] = resolved == expected
    rec["verify_status"] = "PASS" if rec["readable"] and rec["points_to_executed_target"] else "FAIL"
    return rec


def scan_dataset(spec: Dict[str, Any]) -> Dict[str, Any]:
    path = DATA / spec["actual_path"]
    rec = dict(spec)
    rec["exists"] = path.exists()
    files = list_files(path) if path.exists() else []
    rec["file_count"] = len(files)
    rec["bytes"] = int(sum(p.stat().st_size for p in files)) if files else 0
    parquet_files = [p for p in files if p.suffix == ".parquet"]
    rec["parquet_count"] = len(parquet_files)
    fields = None
    rows = 0
    meta_fail = []
    for i, p in enumerate(parquet_files, 1):
        try:
            meta = parquet_meta(p)
        except Exception as exc:
            meta_fail.append({"file": str(p.relative_to(DATA)), "reason": str(exc)})
            continue
        rows += meta["num_rows"]
        if fields is None:
            fields = meta["fields"]
        elif spec["dataset_id"] in {"astock_daily", "etf_raw_daily", "etf_qfq_daily", "etf_hfq_daily", "index_daily"} and meta["fields"] != fields:
            meta_fail.append({"file": str(p.relative_to(DATA)), "reason": "schema_mismatch", "fields": meta["fields"]})
        if i % 2000 == 0:
            print(f"  meta {spec['dataset_id']} {i}/{len(parquet_files)}", flush=True)
    rec["row_count"] = rows if parquet_files else None
    rec["fields"] = fields
    rec["meta_fail"] = meta_fail[:20]
    rec["meta_fail_count"] = len(meta_fail)
    dmin = dmax = None
    if spec.get("date_col") and path.exists():
        print(f"  dates {spec['dataset_id']}", flush=True)
        dmin, dmax, date_rows = date_span(path, spec["date_col"])
        rec["date_rows_read"] = date_rows
    elif spec["dataset_id"] in {"fund_factors_daily", "l2_daily_factors"} and path.exists():
        # 日频因子按文件名日期覆盖，避免把全部因子列读入内存
        dates = []
        for p in parquet_files:
            stem = p.stem
            if len(stem) == 8 and stem.isdigit():
                dates.append(norm_date(stem))
        dates = [d for d in dates if d]
        dmin = min(dates) if dates else None
        dmax = max(dates) if dates else None
        rec["coverage_method"] = "filename_date"
    rec["available_start"] = dmin
    rec["available_end"] = dmax
    rec["limitations"] = []
    if spec["dataset_id"] == "index_members":
        rec["limitations"].append("无公布日/available_time")
    if spec["dataset_id"] == "l2_daily_factors":
        rec["limitations"].append("level2_raw 缺失，不可从本地 raw 重建")
    if spec["dataset_id"] == "fund_factors_daily":
        rec["limitations"].append("文件存在不等于完整或 PIT 合格")
    if spec["dataset_id"] == "etf_qfq_daily":
        rec["limitations"].append("前复权依赖 asof 2026-12-11")
    rec["checksum"] = "phase1_file_inventory_sha256_manifest"
    rec["path_ok"] = bool(path.exists() and (rec["file_count"] > 0 or spec["dataset_id"] == "power_yearbook"))
    return rec


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    print("STATE BASELINE", flush=True)
    fp_before = fingerprint_now()
    dump("fingerprint_before.json", fp_before)

    phase2_state = json.loads((PHASE2 / "transaction_state.json").read_text(encoding="utf-8"))
    phase2_gate = json.loads((PHASE2 / "gate.json").read_text(encoding="utf-8"))
    planned = {a["old"]: a["new"] for a in json.loads((PHASE1 / "path_aliases.json").read_text(encoding="utf-8"))["aliases"]}
    executed = json.loads((PHASE2 / "alias_switch.json").read_text(encoding="utf-8"))
    registry_aliases = {a["old"]: a["new"] for a in json.loads((DATA / "registry/path_aliases.json").read_text(encoding="utf-8"))["aliases"]}

    g01 = {
        "phase2_state": phase2_state.get("state"),
        "phase2_gate_status": phase2_gate.get("status"),
        "copied_files": phase2_state.get("copied_files"),
        "forward_files": len(fp_before["forward"]),
        "registry_files": len(fp_before["registry"]),
        "packages": len(fp_before["packages"]),
        "readers": len(fp_before["hardcoded_readers"]),
    }
    g01["pass"] = (
        g01["phase2_state"] == "COMMITTED"
        and g01["phase2_gate_status"] == "COMMITTED"
        and g01["copied_files"] == 47585
        and g01["forward_files"] == 90
        and g01["packages"] == 67
        and g01["readers"] == 37
    )
    dump("g01_baseline.json", g01)

    print("STATE MAP_SCAN", flush=True)
    map_rows = list(csv.DictReader((PHASE1 / "migration_file_map.csv").open(encoding="utf-8")))
    missing_new = []
    present = 0
    for r in map_rows:
        p = DATA / r["new_relpath"]
        if p.exists() and p.is_file() and not p.is_symlink():
            present += 1
        else:
            missing_new.append(r["new_relpath"])
    g02 = {
        "manifest_files": len(map_rows),
        "new_physical_present": present,
        "missing_count": len(missing_new),
        "missing_sample": missing_new[:20],
        "pass": len(map_rows) == 47585 and len(missing_new) == 0,
    }
    dump("g02_path_file_map.json", g02)

    print("STATE ALIAS", flush=True)
    alias_rows = []
    alias_fail = []
    registry_diff = []
    for item in executed:
        planned_path = planned.get(item["old"])
        actual_path = item["new"]
        resolved = resolve_alias(item["old"], actual_path)
        row = {
            "legacy_alias": item["old"],
            "planned_path": planned_path,
            "actual_path": actual_path,
            "archive_original": item["archive"],
            "archive_exists": (DATA / item["archive"]).exists(),
            "registry_recorded_path": registry_aliases.get(item["old"]),
            **resolved,
        }
        alias_rows.append(row)
        if row["verify_status"] != "PASS" or not row["archive_exists"]:
            alias_fail.append(row["legacy_alias"])
        if planned_path != actual_path or registry_aliases.get(item["old"]) != actual_path:
            registry_diff.append({
                "legacy_alias": item["old"],
                "planned_path": planned_path,
                "actual_path": actual_path,
                "registry_recorded_path": registry_aliases.get(item["old"]),
                "note": "记录差异，不修复",
            })
    g03 = {
        "alias_count": len(alias_rows),
        "fail": alias_fail,
        "pass": len(alias_fail) == 0 and len(alias_rows) == 23,
    }
    dump("alias_reconciliation.json", alias_rows)
    dump("g03_alias_check.json", g03)

    print("STATE DATASETS", flush=True)
    dataset_rows = []
    g04_fail = []
    expected_end = {
        "astock_daily": "2026-11-12",
        "etf_raw_daily": "2026-12-11",
        "etf_qfq_daily": "2026-12-11",
        "etf_hfq_daily": "2026-12-11",
        "index_daily": "2026-12-25",
        "index_members": "2026-12-11",
        "index_weights": "2026-12-11",
        "fund_factors_daily": "2026-11-13",
        "l2_daily_factors": "2026-12-23",
    }
    expected_fields = {
        "astock_daily": json.loads((PHASE1 / "schema_registry.json").read_text(encoding="utf-8"))["astock_daily_fields"],
        "etf_raw_daily": json.loads((PHASE1 / "schema_registry.json").read_text(encoding="utf-8"))["etf_raw_fields"],
        "index_members": ["asof_date", "index_code", "code"],
        "index_weights": ["asof_date", "index_code", "code", "source_date", "weight"],
    }
    for spec in DATASETS:
        print(f"dataset {spec['dataset_id']}", flush=True)
        rec = scan_dataset(spec)
        exp_end = expected_end.get(spec["dataset_id"])
        if not rec["path_ok"]:
            g04_fail.append({"dataset_id": spec["dataset_id"], "reason": "path_missing_or_empty"})
        if rec["meta_fail_count"]:
            g04_fail.append({"dataset_id": spec["dataset_id"], "reason": "parquet_meta_fail", "n": rec["meta_fail_count"]})
        if exp_end and rec.get("available_end") != exp_end:
            g04_fail.append({"dataset_id": spec["dataset_id"], "reason": "available_end", "got": rec.get("available_end"), "expected": exp_end})
        exp_fields = expected_fields.get(spec["dataset_id"])
        if exp_fields and rec.get("fields") != exp_fields:
            g04_fail.append({"dataset_id": spec["dataset_id"], "reason": "fields", "got": rec.get("fields")})
        dataset_rows.append(rec)
    dump("dataset_acceptance.json", dataset_rows)
    g04 = {"dataset_count": len(dataset_rows), "fail": g04_fail, "pass": len(g04_fail) == 0}
    dump("g04_dataset_check.json", g04)

    print("STATE SOURCE_PIT", flush=True)
    source = json.loads((PHASE1 / "source_registry.json").read_text(encoding="utf-8"))
    coverage = json.loads((PHASE1 / "coverage_registry.json").read_text(encoding="utf-8"))
    unavailable = json.loads((DATA / "registry/unavailable.json").read_text(encoding="utf-8"))
    g05_fail = []
    for rec in dataset_rows:
        if rec["data_layer"] not in {"raw", "base", "increment", "derived", "archive"}:
            g05_fail.append({"dataset_id": rec["dataset_id"], "reason": "bad_layer"})
        if rec["data_layer"] == "derived" and rec["source"] == "purchased_unadjusted_panel":
            g05_fail.append({"dataset_id": rec["dataset_id"], "reason": "derived_marked_raw"})
    g05 = {
        "source_registry_loaded": bool(source.get("sources")),
        "fail": g05_fail,
        "pass": len(g05_fail) == 0,
        "note": "派生与原始分列；ETF qfq/hfq 记为购买物化副本，不去重",
    }
    dump("g05_source_layer.json", g05)

    # 399101 只复核既有 FAIL，不改判
    mem = pd.read_parquet(DATA / "instruments/index_members/index_members.parquet", columns=["asof_date", "index_code"])
    m399 = mem[mem["index_code"].astype(str).str.contains("399101")]
    last_asof = str(m399["asof_date"].max())[:10]
    last_n = int((m399["asof_date"] == m399["asof_date"].max()).sum())
    members_fields = list(pq.ParquetFile(DATA / "instruments/index_members/index_members.parquet").schema_arrow.names)
    pit = {
        "index_399101_daily_pit": "FAIL",
        "asof": last_asof,
        "n": last_n,
        "index_members_fields": members_fields,
        "has_publish_time": "publish_time" in members_fields,
        "has_available_time": "available_time" in members_fields,
        "upgraded": False,
        "coverage_inherited": coverage["datasets"]["index_399101_members"],
    }
    g06 = {
        "pass": pit["index_399101_daily_pit"] == "FAIL" and last_asof == "2026-12-11" and last_n == 956 and not pit["has_publish_time"] and not pit["has_available_time"],
        "pit": pit,
    }
    dump("g06_pit_status.json", g06)

    unavail_ids = [x["id"] for x in unavailable.get("items", [])]
    required_unavail = [
        "index_399101_daily_pit",
        "l2_raw_and_tick_archive",
        "astock_increment_total_share",
        "csmar_835_wide_table_equivalent",
    ]
    missing_unavail = [x for x in required_unavail if x not in unavail_ids]
    l2_raw = DATA / "level2_raw"
    l2_raw_files = [p.name for p in l2_raw.iterdir()] if l2_raw.exists() else []
    g07 = {
        "unavailable_count": len(unavail_ids),
        "missing_required": missing_unavail,
        "l2_raw_entries": l2_raw_files,
        "pass": not missing_unavail and unavailable.get("items") is not None,
    }
    dump("g07_unavailable.json", {"gate": g07, "unavailable": unavailable})

    print("STATE FINGERPRINT_AFTER", flush=True)
    fp_after = fingerprint_now()
    dump("fingerprint_after.json", fp_after)
    readers_ok = True
    reader_fail = []
    for item in fp_after["hardcoded_readers"]:
        for path in item["data_paths"]:
            if not Path(path).exists():
                readers_ok = False
                reader_fail.append({"script": item["script"], "path": path})
    g08 = {
        "research_equal": fp_after["packages"] == fp_before["packages"],
        "readers_equal": fp_after["hardcoded_readers"] == fp_before["hardcoded_readers"],
        "engine_equal": fp_after["qlib_engine_fingerprint"] == fp_before["qlib_engine_fingerprint"],
        "market_equal": fp_after["market_watch"] == fp_before["market_watch"],
        "forward_equal": fp_after["forward"] == fp_before["forward"],
        "registry_equal": fp_after["registry"] == fp_before["registry"],
        "pass": False,
    }
    g08["pass"] = all([g08["research_equal"], g08["readers_equal"], g08["engine_equal"], g08["market_equal"], g08["forward_equal"], g08["registry_equal"]])
    dump("g08_fingerprint.json", g08)

    cal_end = [x.strip() for x in (CN / "calendars/day.txt").read_text().splitlines() if x.strip()][-1]
    g09 = {
        "reader_fail": reader_fail,
        "reader_fail_count": len(reader_fail),
        "calendar_end": cal_end,
        "scripts_unchanged": g08["readers_equal"],
        "engine_unchanged": g08["engine_equal"],
        "pass": readers_ok and cal_end == "2026-12-25" and g08["readers_equal"] and g08["engine_equal"],
    }
    dump("g09_readers_engine.json", g09)

    fwd_before = json.loads((PHASE2 / "forward_sha256_before.json").read_text(encoding="utf-8"))
    fwd_mismatch = [k for k, v in fwd_before.items() if fp_after["forward"].get(k) != v]
    g10 = {
        "forward_files": len(fp_after["forward"]),
        "mismatch": fwd_mismatch,
        "pass": len(fp_after["forward"]) == 90 and not fwd_mismatch and len(fwd_before) == 90,
    }
    dump("g10_forward.json", g10)

    inc_files = []
    for dp, dns, fns in os.walk(DATA):
        rel = str(Path(dp).relative_to(DATA))
        if "/increment/" in ("/" + rel + "/") or rel.endswith("/increment"):
            for fn in fns:
                if not fn.startswith("."):
                    inc_files.append(str((Path(dp) / fn).relative_to(DATA)))
    backup_files = [str(p.relative_to(DATA)) for p in (DATA / "backup").rglob("*") if p.is_file() and not p.name.startswith(".")]
    g11 = {
        "increment_files": inc_files,
        "backup_files": backup_files,
        "pass": not inc_files and not backup_files,
    }
    dump("g11_scope.json", g11)

    # 关键读取复核
    qfq_hist = sha256_file(DATA / "bars/etf/1d/base/qfq_purchased/ETF日线_2010-2025_快上车整理.parquet")
    qfq_2026 = sha256_file(DATA / "bars/etf/1d/base/qfq_purchased/ETF日线_2026_快上车整理.parquet")
    key_reads = {
        "etf_qfq_hist": qfq_hist,
        "etf_qfq_2026": qfq_2026,
        "etf_qfq_lock_ok": qfq_hist == "0274fadf5873e9d783384cb4e5782298ba2a6b3bc95f8dc28df97b30923f8fd4" and qfq_2026 == "883dfb6c1047c6b41e4ceac34e0c44cdcb587a139877383c3493240696992c85",
        "legacy_astock_alias_readable": (DATA / "A股数据/_parquet/daily").exists(),
    }
    dump("key_reads.json", key_reads)

    dump("registry_diff.json", {
        "policy": "只记录差异，不修改 Registry",
        "diffs": registry_diff,
        "current_registry_is_phase1_copy": True,
        "datasets_json_incomplete_fields": True,
    })

    gates = {
        "P3-G01": "PASS" if g01["pass"] else "FAIL",
        "P3-G02": "PASS" if g02["pass"] else "FAIL",
        "P3-G03": "PASS" if g03["pass"] else "FAIL",
        "P3-G04": "PASS" if g04["pass"] else "FAIL",
        "P3-G05": "PASS" if g05["pass"] else "FAIL",
        "P3-G06": "PASS" if g06["pass"] else "FAIL",
        "P3-G07": "PASS" if g07["pass"] else "FAIL",
        "P3-G08": "PASS" if g08["pass"] else "FAIL",
        "P3-G09": "PASS" if g09["pass"] else "FAIL",
        "P3-G10": "PASS" if g10["pass"] else "FAIL",
        "P3-G11": "PASS" if g11["pass"] else "FAIL",
    }
    overall = all(v == "PASS" for v in gates.values()) and key_reads["etf_qfq_lock_ok"]
    summary = {
        "generated_at": now_iso(),
        "gates": gates,
        "overall": "PASS" if overall else "FAIL",
        "registry_diff_count": len(registry_diff),
        "g04_fail": g04_fail,
        "alias_fail": alias_fail,
        "key_reads": key_reads,
        "paper": "NO",
        "live": "NO",
        "forward_untouched": g10["pass"],
        "registry_untouched": g08["registry_equal"],
        "phase3b_started": False,
    }
    dump("acceptance_summary.json", summary)
    print("SUMMARY", json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
