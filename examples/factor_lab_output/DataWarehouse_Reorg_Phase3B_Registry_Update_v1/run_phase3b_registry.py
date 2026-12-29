#!/usr/bin/env python3
"""Phase 3B：只更新 Registry 登记文件。

允许改 datasets / path_aliases 及 source、coverage、unavailable 等必要登记元数据。
禁止改数据文件、别名实际指向、研究脚本、Qlib bin、Forward。
任一闸门失败则回滚 Registry 快照，不改数据文件。
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

DATA = Path("/Users/900game/Desktop/ai/qlib/data")
REG = DATA / "registry"
PHASE1 = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DataWarehouse_Reorg_Phase1_Spec_v1")
PHASE2 = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DataWarehouse_Reorg_Phase2_Migration_v1")
PHASE3A = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DataWarehouse_Reorg_Phase3_ReadOnly_Acceptance_v1_1")
OUT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DataWarehouse_Reorg_Phase3B_Registry_Update_v1")
SNAP_BEFORE = OUT / "registry_snapshot_before"
SNAP_AFTER = OUT / "registry_snapshot_after"
STAGE = OUT / "registry_stage"
FWD = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1")
CN = Path("/Users/900game/.qlib/qlib_data/cn_data")
EXAMPLES = Path("/Users/900game/Desktop/ai/qlib/examples")
CONSOLE = EXAMPLES / "console"

REQUIRED_FIELDS = [
    "dataset_id",
    "dataset_path",
    "source",
    "data_layer",
    "purchased_end",
    "available_end",
    "verified_end",
    "update_method",
    "adjustment_method",
    "pit_status",
    "data_status",
    "schema_version",
    "checksum",
    "limitations",
]

# 授权范围内的登记文件；其余 registry 文件必须保持原 SHA256
WRITABLE = [
    "datasets.json",
    "path_aliases.json",
    "source_registry.json",
    "coverage_registry.json",
    "unavailable.json",
]

FOUR_DIFFS = {
    "A股数据/_parquet/security/security_master.parquet": "instruments/stock/security/security_master.parquet",
    "A股数据/_parquet/security_events/name_changes.parquet": "instruments/stock/security_events/name_changes.parquet",
    "全市场ETF复权日线分时数据/集合竞价": "COMPOSITE_AUCTION",
    "fundamental_staging/fund_cn/statements": "fundamentals/pit/sidecar/statements",
}

QFQ_HIST = "0274fadf5873e9d783384cb4e5782298ba2a6b3bc95f8dc28df97b30923f8fd4"
QFQ_2026 = "883dfb6c1047c6b41e4ceac34e0c44cdcb587a139877383c3493240696992c85"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def dump(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def registry_hashes(root: Path = REG) -> Dict[str, str]:
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = sha256_file(p)
    return out


def copy_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def restore_registry(src: Path) -> None:
    """用快照覆盖 Registry。只替换登记目录内容，不触碰数据文件。"""
    for p in list(REG.rglob("*")):
        if p.is_file():
            rel = p.relative_to(REG)
            if not (src / rel).exists():
                p.unlink()
    for p in src.rglob("*"):
        if p.is_file():
            dest = REG / p.relative_to(src)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest)


def unverified(value: Any) -> Any:
    return "不可验证" if value in (None, "", []) else value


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
        return rec
    resolved = old.resolve()
    rec["resolved_target"] = str(resolved.relative_to(DATA))
    expected = (DATA / executed_new).resolve()
    rec["readable"] = old.exists()
    rec["points_to_executed_target"] = resolved == expected
    rec["verify_status"] = "PASS" if rec["readable"] and rec["points_to_executed_target"] else "FAIL"
    return rec


def alias_resolve_map() -> Dict[str, Any]:
    executed = load_json(PHASE2 / "alias_switch.json")
    return {item["old"]: resolve_alias(item["old"], item["new"]) for item in executed}


def data_stat_fingerprint() -> Dict[str, Any]:
    """记录 Registry 以外数据文件的路径/大小/mtime，用于证明数据内容未改。"""
    files = {}
    for dp, dns, fns in os.walk(DATA, followlinks=False):
        rel_dir = Path(dp).relative_to(DATA)
        if rel_dir.parts and rel_dir.parts[0] == "registry":
            dns[:] = []
            continue
        dns[:] = [d for d in dns if not (rel_dir == Path(".") and d == "registry")]
        for fn in fns:
            if fn.startswith("."):
                continue
            p = Path(dp) / fn
            st = p.lstat()
            files[str(p.relative_to(DATA))] = {
                "size": st.st_size,
                "mtime_ns": st.st_mtime_ns,
                "is_symlink": p.is_symlink(),
            }
    digest = hashlib.sha256(
        json.dumps(files, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return {"file_count": len(files), "sha256": digest, "files": files}


def research_fingerprint() -> Dict[str, Any]:
    before = load_json(PHASE1 / "research_asset_fingerprints.json")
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
    }


def key_reads() -> Dict[str, Any]:
    qfq_hist = sha256_file(DATA / "bars/etf/1d/base/qfq_purchased/ETF日线_2010-2025_快上车整理.parquet")
    qfq_2026 = sha256_file(DATA / "bars/etf/1d/base/qfq_purchased/ETF日线_2026_快上车整理.parquet")
    return {
        "etf_qfq_hist": qfq_hist,
        "etf_qfq_2026": qfq_2026,
        "etf_qfq_lock_ok": qfq_hist == QFQ_HIST and qfq_2026 == QFQ_2026,
    }


def authority_level(ds_id: str, data_layer: str) -> str:
    if ds_id in {"astock_derived_daily", "astock_adj_close_backward"}:
        return "DERIVED"
    if ds_id in {"etf_qfq_daily", "etf_hfq_daily"}:
        return "PURCHASED_MATERIALIZED"
    if ds_id == "etf_auction_parquet":
        return "PRIMARY"
    if ds_id in {"etf_auction_csv_archive", "power_yearbook"}:
        return "ARCHIVE"
    if ds_id == "csmar":
        return "PRIMARY_RAW"
    if ds_id == "fund_statements_sidecar":
        return "SIDECAR_NOT_PIT_AUTHORITY"
    if data_layer == "derived":
        return "DERIVED"
    if data_layer == "archive":
        return "ARCHIVE"
    if data_layer == "raw":
        return "PRIMARY_RAW"
    return "PRIMARY"


def build_datasets() -> Dict[str, Any]:
    accepted = load_json(PHASE3A / "dataset_acceptance.json")
    if len(accepted) != 22:
        raise RuntimeError(f"Phase 3A dataset count {len(accepted)}")
    rows = []
    for rec in accepted:
        ds_id = rec["dataset_id"]
        available_start = rec.get("available_start")
        available_end = rec.get("available_end")
        coverage_method = rec.get("coverage_method")
        if ds_id == "fund_pit":
            available_start = rec.get("available_time_start") or available_start
            available_end = rec.get("available_time_end") or available_end
            coverage_method = rec.get("coverage_method") or "available_time"
        # 3A 已扫描出的末日可作为 verified_end；未扫描不得用 purchased_end 冒充
        verified_end = available_end if available_end else "不可验证"
        limitations = list(rec.get("limitations") or [])
        if not limitations:
            limitations = ["无新增限制；既有 PIT / 资格状态不因登记改变"]
        data_status = "ARCHIVE" if rec.get("data_layer") == "archive" else ("EXISTS" if rec.get("path_ok") else "MISSING")
        row: Dict[str, Any] = {
            "dataset_id": ds_id,
            "id": ds_id,
            "dataset_path": rec["actual_path"],
            "target": rec["actual_path"],
            "legacy_alias": rec.get("legacy_alias"),
            "source": rec.get("source"),
            "data_layer": rec.get("data_layer"),
            "authority_level": authority_level(ds_id, rec.get("data_layer")),
            "purchased_end": unverified(rec.get("purchased_end")),
            "available_start": unverified(available_start),
            "available_end": unverified(available_end),
            "verified_end": verified_end,
            "verified_end_source": "phase3a_readonly_acceptance" if available_end else "不可验证",
            "update_method": rec.get("update_method"),
            "adjustment_method": rec.get("adjustment_method"),
            "pit_status": rec.get("pit_status"),
            "data_status": data_status,
            "schema_version": rec.get("schema_version"),
            "checksum": rec.get("checksum") or "phase1_file_inventory_sha256_manifest",
            "row_count": rec.get("row_count") if rec.get("row_count") is not None else "不可验证",
            "file_count": rec.get("file_count"),
            "limitations": limitations,
        }
        if coverage_method:
            row["coverage_method"] = coverage_method
        if rec.get("adjustment_asof_date"):
            row["adjustment_asof_date"] = rec["adjustment_asof_date"]
        if ds_id == "etf_qfq_daily":
            row["adjustment_factor_version"] = "purchased_daily_embedded_adj_factor"
            row["adjustment_formula_version"] = "raw * adj_factor / code_last_adj_factor"
            row["limitations"] = ["前复权依赖 asof 2026-12-11", "不同截止日的前复权序列不得视为同一版本"]
        if ds_id == "etf_hfq_daily":
            row["adjustment_factor_version"] = "purchased_daily_embedded_adj_factor"
            row["adjustment_formula_version"] = "raw * adj_factor"
            row["limitations"] = ["后复权版本锁定购买物化副本；本阶段不去重"]
        if ds_id == "etf_auction_parquet":
            row["related_objects"] = {
                "yearly_parquet": {
                    "authority_level": "PRIMARY",
                    "available_end": "2026-11-30",
                    "verified_end": "2026-11-30",
                    "row_count": 3335108,
                    "parquet_count": 17,
                },
                "parquet_cache": {
                    "authority_level": "DERIVED_CACHE",
                    "path": "bars/etf/auction/base/_parquet_cache/etf_auction_2026_快上车整理.parquet",
                    "available_end": "2026-12-11",
                    "verified_end": "2026-12-11",
                    "row_count": 470130,
                    "note": "日期更新不得升级为权威源",
                },
                "csv_archive": {
                    "authority_level": "ARCHIVE",
                    "dataset_id": "etf_auction_csv_archive",
                    "available_end": "2026-12-11",
                },
            }
            row["limitations"] = [
                "_parquet_cache 末日 2026-12-11，不是 parquet 权威源",
                "权威年文件、cache、CSV 必须分开使用",
                "不得按最新日期选择权威源",
            ]
            row["row_count"] = 3335108
        if ds_id == "etf_auction_csv_archive":
            row["authority_level"] = "ARCHIVE"
            row["limitations"] = ["仅归档，不覆盖 parquet 权威年文件"]
        if ds_id == "index_members":
            row["index_399101_daily_pit"] = "FAIL"
            row["limitations"] = [
                "无公布日/available_time",
                "不得补造 publish_time / available_time",
                "399101 日频 PIT 继续 FAIL；末日 asof 2026-12-11 / 956",
            ]
        if ds_id == "index_weights":
            row["limitations"] = ["与成分分开登记；source_date 不等于完整 PIT"]
        if ds_id == "fund_factors_daily":
            row["limitations"] = ["文件存在不等于完整或 PIT 合格"]
        if ds_id == "l2_daily_factors":
            row["limitations"] = ["level2_raw 缺失，不可从本地 raw 重建"]
        if ds_id == "security_master":
            row["limitations"] = ["当前主数据，不是历史简称 PIT"]
        if ds_id == "name_changes":
            row["limitations"] = ["事件表，不是完整历史简称 PIT 刷新"]
        if ds_id == "astock_statements":
            row["limitations"] = ["按股票报表文件，不是 PIT 长表"]
        if ds_id == "fund_pit":
            row["limitations"] = ["PIT 长表继承既有 available_time；本阶段不补造时间字段"]
        if ds_id == "fund_statements_sidecar":
            row["limitations"] = ["sidecar 不是 PIT 权威源"]
        if ds_id == "csmar":
            row["limitations"] = ["购买原始/宽表，不自动等价为研究 PIT"]
        rows.append(row)
    return {
        "warehouse_role": "research_parquet_ssot",
        "qlib_bin_role": "engine_read_layer_outside_this_tree",
        "registry_role": "asset_catalog_not_qualification_certificate",
        "updated_by": "DataWarehouse_Reorg_Phase3B_Registry_Update_v1",
        "updated_at": now_iso(),
        "datasets": rows,
    }


def build_aliases() -> Dict[str, Any]:
    planned = {a["old"]: a for a in load_json(PHASE1 / "path_aliases.json")["aliases"]}
    executed = load_json(PHASE2 / "alias_switch.json")
    resolved = alias_resolve_map()
    aliases = []
    for item in executed:
        old = item["old"]
        plan = planned.get(old, {})
        actual = item["new"]
        rec = {
            "old": old,
            "new": actual,
            "legacy_alias": old,
            "planned_path": plan.get("new"),
            "actual_path": actual,
            "alias_type": resolved[old].get("alias_type"),
            "resolved_target": resolved[old]["resolved_target"],
            "archive_original": item["archive"],
            "verify_status": resolved[old]["verify_status"],
        }
        if plan.get("readers"):
            rec["readers"] = plan["readers"]
        if actual == "COMPOSITE_AUCTION":
            rec["authority_split"] = {
                "yearly_parquet": "PRIMARY",
                "parquet_cache": "DERIVED_CACHE",
                "csv_archive": "ARCHIVE",
            }
            rec["resolved_children"] = resolved[old].get("children")
        aliases.append(rec)
    old_policy = load_json(REG / "path_aliases.json")
    return {
        "policy": old_policy.get("policy"),
        "mapping_basis": "phase2_actual_resolved_target",
        "aliases": aliases,
        "engine_paths_unchanged": old_policy.get("engine_paths_unchanged"),
        "read_test_required_after_migration": old_policy.get("read_test_required_after_migration"),
        "updated_by": "DataWarehouse_Reorg_Phase3B_Registry_Update_v1",
        "updated_at": now_iso(),
    }


def build_source() -> Dict[str, Any]:
    src = load_json(REG / "source_registry.json")
    src["sources"]["etf_auction"] = {
        "authority": "yearly_parquet",
        "authority_level": "PRIMARY",
        "parquet_cache": "DERIVED_CACHE",
        "csv": "ARCHIVE",
        "yearly_parquet_end": "2026-11-30",
        "parquet_cache_end": "2026-12-11",
        "csv_end": "2026-12-11",
        "note": "cache 与 CSV 不得替代权威年文件；不得按最新日期选择权威源",
    }
    src["updated_by"] = "DataWarehouse_Reorg_Phase3B_Registry_Update_v1"
    src["updated_at"] = now_iso()
    return src


def build_coverage() -> Dict[str, Any]:
    cov = load_json(REG / "coverage_registry.json")
    accepted = {r["dataset_id"]: r for r in load_json(PHASE3A / "dataset_acceptance.json")}
    for ds_id, rec in accepted.items():
        slot = cov["datasets"].setdefault(ds_id, {})
        start = rec.get("available_start")
        end = rec.get("available_end")
        if ds_id == "fund_pit":
            start = rec.get("available_time_start") or start
            end = rec.get("available_time_end") or end
        if start:
            slot["available_start"] = start
        if end:
            slot["available_end"] = end
            slot["verified_end"] = end
            slot["verified_end_source"] = "phase3a_readonly_acceptance"
        else:
            slot["available_end"] = "不可验证"
            slot["verified_end"] = "不可验证"
    cov["datasets"]["etf_auction_parquet"]["available_end"] = "2026-11-30"
    cov["datasets"]["etf_auction_parquet"]["verified_end"] = "2026-11-30"
    cov["datasets"]["etf_auction_parquet_cache"] = {
        "available_end": "2026-12-11",
        "verified_end": "2026-12-11",
        "authority_level": "DERIVED_CACHE",
        "row_count": 470130,
        "note": "非权威源",
    }
    # 不得升级 399101
    cov["datasets"]["index_399101_members"]["daily_pit"] = "FAIL"
    cov["updated_by"] = "DataWarehouse_Reorg_Phase3B_Registry_Update_v1"
    cov["updated_at"] = now_iso()
    return cov


def build_unavailable() -> Dict[str, Any]:
    una = load_json(REG / "unavailable.json")
    ids = {x["id"] for x in una.get("items", [])}
    if "etf_auction_parquet_cache_not_authority" not in ids:
        una["items"].append({
            "id": "etf_auction_parquet_cache_not_authority",
            "status": "not_authority",
            "note": "_parquet_cache 末日 2026-12-11，权威年文件末日仍为 2026-11-30；不得按最新日期升级权威源",
        })
    if "index_members_no_publish_available_time" not in ids:
        una["items"].append({
            "id": "index_members_no_publish_available_time",
            "status": "missing_fields",
            "note": "成分表无 publish_time / available_time；禁止补造",
        })
    for item in una["items"]:
        if item["id"] == "index_399101_daily_pit":
            item["status"] = "FAIL"
    una["updated_by"] = "DataWarehouse_Reorg_Phase3B_Registry_Update_v1"
    una["updated_at"] = now_iso()
    return una


def dataset_field_diff(before: Dict[str, Any], after: Dict[str, Any]) -> List[Dict[str, Any]]:
    diffs: List[Dict[str, Any]] = []
    before_rows = {r.get("id") or r.get("dataset_id"): r for r in before.get("datasets", [])}
    after_rows = {r["dataset_id"]: r for r in after.get("datasets", [])}
    diffs.append({
        "path": "datasets.count",
        "before": len(before.get("datasets", [])),
        "after": len(after.get("datasets", [])),
    })
    for ds_id in sorted(set(before_rows) | set(after_rows)):
        b = before_rows.get(ds_id, {})
        a = after_rows.get(ds_id, {})
        keys = set(b) | set(a)
        if not b:
            diffs.append({"path": f"datasets.{ds_id}", "before": "__MISSING__", "after": "NEW_RECORD"})
        for k in sorted(keys):
            if b.get(k, "__MISSING__") != a.get(k, "__MISSING__"):
                diffs.append({
                    "path": f"datasets.{ds_id}.{k}",
                    "before": b.get(k, "__MISSING__"),
                    "after": a.get(k, "__MISSING__"),
                })
    return diffs


def alias_field_diff(before: Dict[str, Any], after: Dict[str, Any]) -> List[Dict[str, Any]]:
    diffs: List[Dict[str, Any]] = []
    before_rows = {r["old"]: r for r in before.get("aliases", [])}
    after_rows = {r["legacy_alias"]: r for r in after.get("aliases", [])}
    for old in sorted(set(before_rows) | set(after_rows)):
        b = before_rows.get(old, {})
        a = after_rows.get(old, {})
        if b.get("new") != a.get("actual_path"):
            diffs.append({
                "path": f"path_aliases.{old}.recorded_path",
                "before": b.get("new"),
                "after": a.get("actual_path"),
            })
        for k in ["planned_path", "actual_path", "resolved_target", "alias_type", "legacy_alias"]:
            if a.get(k) is not None and b.get(k, "__MISSING__") != a.get(k):
                diffs.append({
                    "path": f"path_aliases.{old}.{k}",
                    "before": b.get(k, "__MISSING__"),
                    "after": a.get(k),
                })
    return diffs


def mapping_check() -> Tuple[bool, List[Any]]:
    accepted_ids = {r["dataset_id"] for r in load_json(PHASE3A / "dataset_acceptance.json")}
    datasets = load_json(REG / "datasets.json")
    aliases = load_json(REG / "path_aliases.json")
    executed = {x["old"]: x["new"] for x in load_json(PHASE2 / "alias_switch.json")}
    fails = []
    rows = datasets.get("datasets", [])
    if {r.get("dataset_id") for r in rows} != accepted_ids:
        fails.append("dataset_id_set_mismatch")
    by_old = {a["legacy_alias"]: a for a in aliases.get("aliases", [])}
    if set(by_old) != set(executed):
        fails.append("alias_set_mismatch")
    for old, actual in executed.items():
        rec = by_old.get(old) or {}
        if rec.get("actual_path") != actual or rec.get("new") != actual:
            fails.append({"legacy_alias": old, "expected": actual, "got": rec.get("actual_path")})
        live = resolve_alias(old, actual)
        if live.get("verify_status") != "PASS" or live.get("resolved_target") != rec.get("resolved_target"):
            fails.append({"legacy_alias": old, "live_resolve": live.get("resolved_target"), "registry": rec.get("resolved_target")})
    for old, actual in FOUR_DIFFS.items():
        rec = by_old.get(old) or {}
        if rec.get("actual_path") != actual or rec.get("planned_path") == actual and old != "全市场ETF复权日线分时数据/集合竞价":
            # 四项必须登记为实际路径；planned 可保留 Phase 1 计划值
            if rec.get("actual_path") != actual:
                fails.append({"four_diff": old, "got": rec})
        if rec.get("actual_path") != actual:
            fails.append({"four_diff_actual": old, "got": rec.get("actual_path")})
    for row in rows:
        p = DATA / row["dataset_path"]
        if not p.exists():
            fails.append({"dataset_path_missing": row["dataset_id"], "path": row["dataset_path"]})
    return len(fails) == 0, fails


def completeness_check() -> Tuple[bool, List[Any]]:
    datasets = load_json(REG / "datasets.json")
    fails = []
    rows = datasets.get("datasets", [])
    if len(rows) != 22:
        fails.append({"dataset_count": len(rows)})
    for row in rows:
        missing = [f for f in REQUIRED_FIELDS if f not in row or row[f] in (None, "")]
        if missing:
            fails.append({"dataset_id": row.get("dataset_id"), "missing": missing})
        if not isinstance(row.get("limitations"), list) or not row.get("limitations"):
            fails.append({"dataset_id": row.get("dataset_id"), "reason": "limitations_blank"})
        if row.get("dataset_id") == "etf_qfq_daily" and row.get("adjustment_asof_date") != "2026-12-11":
            fails.append("qfq_asof")
        if row.get("dataset_id") == "etf_hfq_daily" and row.get("adjustment_asof_date") != "2026-12-11":
            fails.append("hfq_asof")
        if row.get("dataset_id") == "etf_auction_parquet":
            rel = row.get("related_objects") or {}
            if (rel.get("yearly_parquet") or {}).get("authority_level") != "PRIMARY":
                fails.append("auction_primary")
            if (rel.get("yearly_parquet") or {}).get("available_end") != "2026-11-30":
                fails.append("auction_primary_end")
            if (rel.get("parquet_cache") or {}).get("authority_level") != "DERIVED_CACHE":
                fails.append("auction_cache")
            if (rel.get("csv_archive") or {}).get("authority_level") != "ARCHIVE":
                fails.append("auction_csv")
        if row.get("dataset_id") == "index_members":
            if row.get("index_399101_daily_pit") != "FAIL":
                fails.append("399101_upgraded")
            if row.get("pit_status") != "MONTHLY_ASOF_NO_PUBLISH_TIME":
                fails.append("members_pit_changed")
    return len(fails) == 0, fails


def json_parse_check() -> Tuple[bool, List[str]]:
    fails = []
    for name in WRITABLE:
        try:
            load_json(REG / name)
        except Exception as exc:
            fails.append(f"{name}: {exc}")
    return len(fails) == 0, fails


def scope_side_effects() -> Dict[str, Any]:
    inc_files = []
    for dp, dns, fns in os.walk(DATA):
        rel = str(Path(dp).relative_to(DATA))
        if "/increment/" in ("/" + rel + "/") or rel.endswith("/increment") or rel.endswith("increment"):
            inc_files.extend(str((Path(dp) / fn).relative_to(DATA)) for fn in fns if not fn.startswith("."))
    backup_root = DATA / "backup"
    backup_files = []
    if backup_root.exists():
        backup_files = [str(p.relative_to(DATA)) for p in backup_root.rglob("*") if p.is_file() and not p.name.startswith(".")]
    map_rows = list(csv.DictReader((PHASE1 / "migration_file_map.csv").open(encoding="utf-8")))
    missing = [r["new_relpath"] for r in map_rows if not ((DATA / r["new_relpath"]).exists() and (DATA / r["new_relpath"]).is_file())]
    return {
        "increment_files": inc_files,
        "backup_files": backup_files,
        "manifest_files": len(map_rows),
        "missing_new_files": missing[:20],
        "missing_count": len(missing),
    }


def evaluate_gates(
    alias_before: Dict[str, Any],
    fp_before: Dict[str, Any],
    hashes_before: Dict[str, str],
    data_before: Dict[str, Any],
    key_before: Dict[str, Any],
) -> Dict[str, Any]:
    phase3a = load_json(PHASE3A / "gate.json")
    json_ok, json_fail = json_parse_check()
    complete_ok, complete_fail = completeness_check()
    map_ok, map_fail = mapping_check()
    alias_after = alias_resolve_map()
    alias_changed = json.dumps(alias_after, sort_keys=True) != json.dumps(alias_before, sort_keys=True)
    fp_after = research_fingerprint()
    research_changed = json.dumps(fp_after, sort_keys=True) != json.dumps(fp_before, sort_keys=True)
    hashes_after = registry_hashes()
    unexpected = []
    for rel, hx in hashes_before.items():
        if rel not in WRITABLE and hashes_after.get(rel) != hx:
            unexpected.append(rel)
    for rel in hashes_after:
        if rel not in hashes_before and rel not in WRITABLE:
            unexpected.append(rel)
    data_after = data_stat_fingerprint()
    data_changed = data_after["sha256"] != data_before["sha256"] or data_after["file_count"] != data_before["file_count"]
    key_after = key_reads()
    coverage = load_json(REG / "coverage_registry.json")
    unavailable = load_json(REG / "unavailable.json")
    source = load_json(REG / "source_registry.json")
    pit_ok = coverage.get("datasets", {}).get("index_399101_members", {}).get("daily_pit") == "FAIL"
    una_ok = any(x.get("id") == "index_399101_daily_pit" and x.get("status") == "FAIL" for x in unavailable.get("items", []))
    auction_src = source.get("sources", {}).get("etf_auction", {})
    auction_ok = (
        auction_src.get("authority_level") == "PRIMARY"
        and auction_src.get("parquet_cache") == "DERIVED_CACHE"
        and auction_src.get("csv") == "ARCHIVE"
    )
    side = scope_side_effects()
    g07_ok = (
        SNAP_BEFORE.exists()
        and (OUT / "registry_sha256_before.json").exists()
        and (OUT / "field_diff.json").exists()
        and (OUT / "registry_sha256_after.json").exists()
    )
    gates = {
        "P3B-G01": "PASS" if phase3a.get("overall") == "PASS" and phase3a.get("phase3a_frozen") else "FAIL",
        "P3B-G02": "PASS" if (not alias_changed and not unexpected and not data_changed and key_after["etf_qfq_lock_ok"] and key_before["etf_qfq_lock_ok"]) else "FAIL",
        "P3B-G03": "PASS" if map_ok else "FAIL",
        "P3B-G04": "PASS" if complete_ok else "FAIL",
        "P3B-G05": "PASS" if auction_ok and complete_ok else "FAIL",
        "P3B-G06": "PASS" if pit_ok and una_ok else "FAIL",
        "P3B-G07": "PASS" if g07_ok else "FAIL",
        "P3B-G08": "PASS" if (not research_changed and len(fp_after["forward"]) == 90) else "FAIL",
        "P3B-G09": "PASS" if (not side["increment_files"] and not side["backup_files"] and side["missing_count"] == 0 and side["manifest_files"] == 47585) else "FAIL",
    }
    return {
        "gates": gates,
        "json_ok": json_ok,
        "json_fail": json_fail,
        "complete_fail": complete_fail,
        "map_fail": map_fail,
        "alias_changed": alias_changed,
        "unexpected_registry_changes": unexpected,
        "data_changed": data_changed,
        "research_changed": research_changed,
        "hashes_after": hashes_after,
        "fingerprint_after": fp_after,
        "alias_after": alias_after,
        "data_after": {"file_count": data_after["file_count"], "sha256": data_after["sha256"]},
        "key_after": key_after,
        "side": side,
        "json_parse_pass": json_ok,
    }


def rollback_drill(hashes_before: Dict[str, str], hashes_after: Dict[str, str]) -> Dict[str, Any]:
    """先恢复快照核对原哈希，再写回更新后的 Registry，证明可回滚。"""
    copy_tree(REG, SNAP_AFTER)
    restore_registry(SNAP_BEFORE)
    restored = registry_hashes()
    restore_ok = restored == hashes_before
    restore_registry(SNAP_AFTER)
    reapplied = registry_hashes()
    reapply_ok = reapplied == hashes_after
    return {
        "restore_ok": restore_ok,
        "reapply_ok": reapply_ok,
        "pass": restore_ok and reapply_ok,
        "restored_datasets_sha256": restored.get("datasets.json"),
        "reapplied_datasets_sha256": reapplied.get("datasets.json"),
    }


def write_fail_artifacts(reason: Any) -> None:
    dump(OUT / "rollback.json", {"reason": reason, "at": now_iso(), "restored": True})


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    print("STATE BASELINE", flush=True)
    phase3a = load_json(PHASE3A / "gate.json")
    if phase3a.get("overall") != "PASS" or not phase3a.get("phase3a_frozen"):
        raise SystemExit("Phase 3A not PASS/FROZEN")

    hashes_before = registry_hashes()
    dump(OUT / "registry_sha256_before.json", hashes_before)
    copy_tree(REG, SNAP_BEFORE)

    alias_before = alias_resolve_map()
    dump(OUT / "alias_resolve_before.json", alias_before)
    fp_before = research_fingerprint()
    dump(OUT / "fingerprint_before.json", fp_before)
    data_before = data_stat_fingerprint()
    dump(OUT / "data_stat_before.json", {"file_count": data_before["file_count"], "sha256": data_before["sha256"]})
    key_before = key_reads()
    dump(OUT / "key_reads_before.json", key_before)

    before_datasets = load_json(REG / "datasets.json")
    before_aliases = load_json(REG / "path_aliases.json")
    before_source = load_json(REG / "source_registry.json")
    before_coverage = load_json(REG / "coverage_registry.json")
    before_unavailable = load_json(REG / "unavailable.json")

    print("STATE DRAFT", flush=True)
    STAGE.mkdir(parents=True, exist_ok=True)
    staged = {
        "datasets.json": build_datasets(),
        "path_aliases.json": build_aliases(),
        "source_registry.json": build_source(),
        "coverage_registry.json": build_coverage(),
        "unavailable.json": build_unavailable(),
    }
    for name, obj in staged.items():
        dump(STAGE / name, obj)
        load_json(STAGE / name)

    diffs = []
    diffs.extend(dataset_field_diff(before_datasets, staged["datasets.json"]))
    diffs.extend(alias_field_diff(before_aliases, staged["path_aliases.json"]))
    diffs.append({
        "path": "source_registry.etf_auction",
        "before": before_source.get("sources", {}).get("etf_auction"),
        "after": staged["source_registry.json"]["sources"]["etf_auction"],
    })
    diffs.append({
        "path": "coverage_registry.index_399101_members.daily_pit",
        "before": before_coverage.get("datasets", {}).get("index_399101_members", {}).get("daily_pit"),
        "after": staged["coverage_registry.json"]["datasets"]["index_399101_members"]["daily_pit"],
    })
    diffs.append({
        "path": "unavailable.index_399101_daily_pit.status",
        "before": next(x["status"] for x in before_unavailable["items"] if x["id"] == "index_399101_daily_pit"),
        "after": next(x["status"] for x in staged["unavailable.json"]["items"] if x["id"] == "index_399101_daily_pit"),
    })
    dump(OUT / "field_diff.json", diffs)

    print("STATE WRITE", flush=True)
    try:
        for name in WRITABLE:
            shutil.copy2(STAGE / name, REG / name)
        hashes_after_write = registry_hashes()
        dump(OUT / "registry_sha256_after.json", hashes_after_write)
        result = evaluate_gates(alias_before, fp_before, hashes_before, data_before, key_before)
        dump(OUT / "gate_eval.json", {k: v for k, v in result.items() if k not in {"fingerprint_after", "alias_after"}})
        if any(v != "PASS" for v in result["gates"].values()) or not result["json_parse_pass"]:
            raise RuntimeError(json.dumps({
                "gates": result["gates"],
                "json_fail": result["json_fail"],
                "complete_fail": result["complete_fail"],
                "map_fail": result["map_fail"],
                "unexpected": result["unexpected_registry_changes"],
                "alias_changed": result["alias_changed"],
                "data_changed": result["data_changed"],
            }, ensure_ascii=False))
        print("STATE ROLLBACK_DRILL", flush=True)
        drill = rollback_drill(hashes_before, hashes_after_write)
        dump(OUT / "rollback_check.json", drill)
        if not drill["pass"]:
            raise RuntimeError(json.dumps(drill, ensure_ascii=False))
        # 回滚演练后再次确认闸门
        result2 = evaluate_gates(alias_before, fp_before, hashes_before, data_before, key_before)
        if any(v != "PASS" for v in result2["gates"].values()):
            raise RuntimeError(json.dumps(result2["gates"], ensure_ascii=False))
    except Exception as exc:
        restore_registry(SNAP_BEFORE)
        after = registry_hashes()
        dump(OUT / "registry_sha256_after_rollback.json", after)
        write_fail_artifacts(str(exc))
        restored_ok = after == hashes_before
        dump(OUT / "gate.json", {
            "package": "DataWarehouse_Reorg_Phase3B_Registry_Update_v1",
            "phase": "PHASE3B_REGISTRY_WRITE",
            "status": "PHASE3B_ROLLED_BACK",
            "overall": "FAIL",
            "registry_restored": restored_ok,
            "paper": "NO",
            "live": "NO",
            "forward_untouched": True,
            "phase4_started": False,
        })
        raise SystemExit(f"ROLLBACK: {exc}")

    hashes_after = registry_hashes()
    dump(OUT / "registry_sha256_after.json", hashes_after)
    dump(OUT / "alias_resolve_after.json", result2["alias_after"])
    dump(OUT / "fingerprint_after.json", result2["fingerprint_after"])
    dump(OUT / "data_stat_after.json", result2["data_after"])
    dump(OUT / "key_reads_after.json", result2["key_after"])
    dump(OUT / "json_parse_check.json", {"pass": result2["json_parse_pass"], "fail": result2["json_fail"]})
    dump(OUT / "completeness_check.json", {"pass": result2["gates"]["P3B-G04"] == "PASS", "fail": result2["complete_fail"]})
    dump(OUT / "path_mapping_check.json", {"pass": result2["gates"]["P3B-G03"] == "PASS", "fail": result2["map_fail"]})
    dump(OUT / "gate_results.json", result2["gates"])
    dump(OUT / "execution_summary.json", {
        "status": "PHASE3B_REGISTRY_UPDATED",
        "gates": result2["gates"],
        "overall": "PASS",
        "dataset_count": 22,
        "alias_count": 23,
        "writable_files": WRITABLE,
        "field_diff_count": len(diffs),
        "rollback_drill": drill,
        "sha256_before": {
            "datasets.json": hashes_before["datasets.json"],
            "path_aliases.json": hashes_before["path_aliases.json"],
        },
        "sha256_after": {
            "datasets.json": hashes_after["datasets.json"],
            "path_aliases.json": hashes_after["path_aliases.json"],
        },
        "paper": "NO",
        "live": "NO",
        "forward_untouched": True,
        "phase4_started": False,
        "at": now_iso(),
    })
    dump(OUT / "gate.json", {
        "package": "DataWarehouse_Reorg_Phase3B_Registry_Update_v1",
        "phase": "PHASE3B_REGISTRY_WRITE",
        "status": "PHASE3B_REGISTRY_UPDATED",
        "phase3a_status": "PASS",
        "phase3a_frozen": True,
        "phase3b_specification_frozen": True,
        "phase3b_registry_write": True,
        "disk_write": "AUTHORIZED_REGISTRY_ONLY",
        "registry_write": "AUTHORIZED",
        "increment_authorized": False,
        "dedup_authorized": False,
        "backup_authorized": False,
        "paper": "NO",
        "live": "NO",
        "forward_untouched": True,
        "registry_modified": True,
        "data_files_modified": False,
        "alias_targets_changed": False,
        "overall": "PASS",
        "gates": result2["gates"],
        "hard_gates": {
            "P3B-G01": result2["gates"]["P3B-G01"],
            "P3B-G02": result2["gates"]["P3B-G02"],
            "P3B-G06": result2["gates"]["P3B-G06"],
            "P3B-G08": result2["gates"]["P3B-G08"],
        },
        "dataset_count": 22,
        "alias_count": 23,
        "index_399101_daily_pit": "FAIL",
        "auction_primary_end": "2026-11-30",
        "auction_cache_end": "2026-12-11",
        "auction_csv_end": "2026-12-11",
        "forward_files": 90,
        "phase4_started": False,
        "rollback_drill_pass": True,
    })
    print("PHASE3B_PASS", json.dumps(result2["gates"], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
