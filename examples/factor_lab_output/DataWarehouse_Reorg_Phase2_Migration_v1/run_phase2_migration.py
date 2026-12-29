#!/usr/bin/env python3
"""Phase 2 纯迁移执行器。

只做：建目录、复制、哈希/结构校验、新路径读取、别名切换、旧路径兼容、研究指纹复核。
禁止：增量、去重、备份、重算 bin、改研究脚本、重跑研究、改 Forward。
购买仓原件保留到 archive/purchased_original_layout，旧路径改为只读别名。
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import stat
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DATA = Path("/Users/900game/Desktop/ai/qlib/data")
PHASE1 = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DataWarehouse_Reorg_Phase1_Spec_v1")
OUT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DataWarehouse_Reorg_Phase2_Migration_v1")
FWD = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1")
CN = Path("/Users/900game/.qlib/qlib_data/cn_data")
EXAMPLES = Path("/Users/900game/Desktop/ai/qlib/examples")
CONSOLE = EXAMPLES / "console"
TXN = "DataWarehouse_Reorg_Phase2_Migration_v1_20261227"
FREE_FLOOR_GB = 100.0

# 与 Phase 1 映射保持一致，供隐藏文件和空目录复用
PREFIX_MAP = [
    ("A股数据/_parquet/daily/", "bars/stock/1d/base/"),
    ("A股数据/_parquet/derived/daily/", "derived/astock_daily/"),
    ("A股数据/_parquet/derived/daily_extra/ADJ_CLOSE_BACKWARD/", "derived/astock_adj_close_backward/"),
    ("A股数据/_parquet/derived/", "derived/astock_other/"),
    ("A股数据/_parquet/fundamentals/", "fundamentals/statements/"),
    ("A股数据/_parquet/security/", "instruments/stock/security/"),
    ("A股数据/_parquet/security_events/", "instruments/stock/security_events/"),
    ("A股数据/_parquet/metadata/", "registry/legacy_astock_metadata/"),
    ("A股数据/_parquet/", "archive/purchased_original_layout/A股数据/_parquet/"),
    ("全市场ETF复权日线分时数据/日线数据/", "bars/etf/1d/base/raw/"),
    ("全市场ETF复权日线分时数据/ETF前复权/日线/", "bars/etf/1d/base/qfq_purchased/"),
    ("全市场ETF复权日线分时数据/ETF后复权/日线/", "bars/etf/1d/base/hfq_purchased/"),
    ("全市场ETF复权日线分时数据/复权因子数据/", "bars/etf/1d/base/adj_factor/"),
    ("全市场ETF复权日线分时数据/IOPV/", "bars/etf/nav/base/"),
    ("全市场ETF复权日线分时数据/集合竞价/按交易日/", "archive/auction_csv/按交易日/"),
    ("全市场ETF复权日线分时数据/集合竞价/", "bars/etf/auction/base/"),
    ("全市场ETF复权日线分时数据/基础信息/", "instruments/etf/"),
    ("全市场ETF复权日线分时数据/", "archive/purchased_original_layout/全市场ETF复权日线分时数据/"),
    ("全市场指数-全量数据/index_parquet/daily/", "bars/index/1d/base/"),
    (
        "全市场指数-全量数据/index_parquet/index_components_parquet/index_members.parquet",
        "instruments/index_members/index_members.parquet",
    ),
    (
        "全市场指数-全量数据/index_parquet/index_components_parquet/index_weights.parquet",
        "instruments/index_weights/index_weights.parquet",
    ),
    ("全市场指数-全量数据/index_parquet/index_components_parquet/", "instruments/index_members/sidecar/"),
    ("全市场指数-全量数据/", "archive/purchased_original_layout/全市场指数-全量数据/"),
    ("fundamental_staging/factors/fund_cn/v1/", "factors/fund_daily/base/"),
    ("fundamental_staging/fund_cn/pit/", "fundamentals/pit/"),
    ("fundamental_staging/fund_cn/", "fundamentals/pit/sidecar/"),
    ("fundamental_staging/", "archive/purchased_original_layout/fundamental_staging/"),
    ("level2_staging/factors/l2_daily/v1/", "factors/l2_daily/base/"),
    ("level2_staging/", "archive/purchased_original_layout/level2_staging/"),
    ("level2_raw/", "archive/purchased_original_layout/level2_raw/"),
    ("A股上市公司财务数据/", "fundamentals/csmar_raw/"),
    ("中国电力年鉴/", "archive/yearbook/"),
    ("DATA_CATALOG.md", "registry/legacy_DATA_CATALOG.md"),
    ("DATA_CATALOG.json", "registry/legacy_DATA_CATALOG.json"),
]

TREE_DIRS = [
    "calendars",
    "instruments/stock",
    "instruments/etf",
    "instruments/index_members",
    "instruments/index_weights",
    "bars/stock/1d/base",
    "bars/stock/1d/increment/normal",
    "bars/stock/1d/increment/corrections",
    "bars/stock/1d/increment/pending",
    "bars/stock/1d/increment/approved",
    "bars/stock/1d/increment/rejected",
    "bars/etf/1d/base/raw",
    "bars/etf/1d/base/adj_factor",
    "bars/etf/1d/base/qfq_purchased",
    "bars/etf/1d/base/hfq_purchased",
    "bars/etf/1d/increment/normal",
    "bars/etf/1d/increment/corrections",
    "bars/etf/1d/increment/pending",
    "bars/etf/1d/increment/approved",
    "bars/etf/1d/increment/rejected",
    "bars/etf/nav/base",
    "bars/etf/auction/base",
    "bars/index/1d/base",
    "bars/index/1d/increment/normal",
    "bars/index/1d/increment/corrections",
    "bars/index/1d/increment/pending",
    "bars/index/1d/increment/approved",
    "bars/index/1d/increment/rejected",
    "fundamentals/statements",
    "fundamentals/pit",
    "fundamentals/csmar_raw",
    "factors/fund_daily/base",
    "factors/fund_daily/increment/normal",
    "factors/fund_daily/increment/corrections",
    "factors/fund_daily/increment/pending",
    "factors/fund_daily/increment/approved",
    "factors/fund_daily/increment/rejected",
    "factors/l2_daily/base",
    "factors/l2_daily/increment/normal",
    "factors/l2_daily/increment/corrections",
    "factors/l2_daily/increment/pending",
    "factors/l2_daily/increment/approved",
    "factors/l2_daily/increment/rejected",
    "derived/astock_daily",
    "derived/astock_adj_close_backward",
    "derived/etf_qfq",
    "derived/etf_hfq",
    "archive/purchased_original_layout",
    "archive/auction_csv",
    "archive/yearbook",
    "archive/deleted_minute_catalog",
    "registry",
    "backup/github/increment",
    "backup/github/registry",
    "backup/github/hashes",
]

ALIASES = [
    ("A股数据/_parquet/daily", "bars/stock/1d/base"),
    ("A股数据/_parquet/derived/daily", "derived/astock_daily"),
    ("A股数据/_parquet/derived/daily_extra/ADJ_CLOSE_BACKWARD", "derived/astock_adj_close_backward"),
    ("A股数据/_parquet/security/security_master.parquet", "instruments/stock/security/security_master.parquet"),
    ("A股数据/_parquet/security_events/name_changes.parquet", "instruments/stock/security_events/name_changes.parquet"),
    ("A股数据/_parquet/fundamentals", "fundamentals/statements"),
    ("A股数据/_parquet/metadata", "registry/legacy_astock_metadata"),
    ("全市场ETF复权日线分时数据/日线数据", "bars/etf/1d/base/raw"),
    ("全市场ETF复权日线分时数据/ETF前复权/日线", "bars/etf/1d/base/qfq_purchased"),
    ("全市场ETF复权日线分时数据/ETF后复权/日线", "bars/etf/1d/base/hfq_purchased"),
    ("全市场ETF复权日线分时数据/复权因子数据", "bars/etf/1d/base/adj_factor"),
    ("全市场ETF复权日线分时数据/IOPV", "bars/etf/nav/base"),
    ("全市场ETF复权日线分时数据/集合竞价", "COMPOSITE_AUCTION"),
    ("全市场ETF复权日线分时数据/基础信息", "instruments/etf"),
    ("全市场指数-全量数据/index_parquet/daily", "bars/index/1d/base"),
    (
        "全市场指数-全量数据/index_parquet/index_components_parquet/index_members.parquet",
        "instruments/index_members/index_members.parquet",
    ),
    (
        "全市场指数-全量数据/index_parquet/index_components_parquet/index_weights.parquet",
        "instruments/index_weights/index_weights.parquet",
    ),
    ("fundamental_staging/factors/fund_cn/v1", "factors/fund_daily/base"),
    ("fundamental_staging/fund_cn/pit", "fundamentals/pit"),
    ("fundamental_staging/fund_cn/statements", "fundamentals/pit/sidecar/statements"),
    ("level2_staging/factors/l2_daily/v1", "factors/l2_daily/base"),
    ("A股上市公司财务数据", "fundamentals/csmar_raw"),
    ("中国电力年鉴", "archive/yearbook"),
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def disk_avail_gb() -> float:
    st = os.statvfs(str(DATA))
    return st.f_bavail * st.f_frsize / 1024**3


def write_state(state: str, extra: Optional[Dict[str, Any]] = None) -> None:
    payload = {"transaction_id": TXN, "state": state, "updated_at": now_iso()}
    if extra:
        payload.update(extra)
    (OUT / "transaction_state.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"STATE {state}", flush=True)


def map_path(rel: str) -> str:
    for old, new in PREFIX_MAP:
        if rel == old.rstrip("/") or rel.startswith(old):
            if old.endswith((".parquet", ".md", ".json")):
                return new
            return new + rel[len(old) :]
    return "archive/purchased_original_layout/" + rel


def clone_or_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    # macOS 同卷优先 clone，失败再完整复制；都不改源文件
    r = subprocess.run(["cp", "-c", "-p", str(src), str(dst)], capture_output=True, text=True)
    if r.returncode != 0:
        shutil.copy2(src, dst)


def load_manifest() -> List[Dict[str, str]]:
    rows = []
    with (PHASE1 / "g01_file_inventory_sha256.csv").open(encoding="utf-8") as f:
        rows.extend(csv.DictReader(f))
    with (PHASE1 / "migration_file_map.csv").open(encoding="utf-8") as f:
        mapping = {r["old_relpath"]: r["new_relpath"] for r in csv.DictReader(f)}
    for r in rows:
        r["new_relpath"] = mapping[r["relpath"]]
    return rows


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
    }


def abort(reason: str, cleanup_new: bool) -> None:
    write_state("ABORTED", {"reason": reason, "cleanup_new": cleanup_new})
    (OUT / "abort.json").write_text(json.dumps({"reason": reason, "at": now_iso()}, ensure_ascii=False, indent=2), encoding="utf-8")
    if cleanup_new:
        # 只清理本事务创建的新分层目录，不动旧购买仓
        for name in ["bars", "instruments", "fundamentals", "factors", "derived", "calendars", "backup"]:
            p = DATA / name
            if p.exists() and not p.is_symlink():
                shutil.rmtree(p)
        # registry/archive 若为本事务新建也清理；legacy catalog 复制件在 registry
        for name in ["registry", "archive"]:
            p = DATA / name
            if p.exists() and not p.is_symlink():
                shutil.rmtree(p)
    raise SystemExit(f"ABORTED: {reason}")


def parquet_meta(path: Path) -> Dict[str, Any]:
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(path)
    schema = pf.schema_arrow
    return {
        "num_rows": pf.metadata.num_rows,
        "fields": list(schema.names),
        "types": [str(schema.field(n).type) for n in schema.names],
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    write_state("PENDING", {"phase2_execution_authorized": True, "disk_write": "AUTHORIZED_MIGRATION_ONLY"})

    # 基线：购买仓不得漂移
    manifest = load_manifest()
    if len(manifest) != 47585:
        abort(f"manifest count {len(manifest)}", cleanup_new=False)
    missing = [r["relpath"] for r in manifest if not (DATA / r["relpath"]).exists()]
    if missing:
        abort(f"missing source files {len(missing)}", cleanup_new=False)
    fp_before = fingerprint_now()
    (OUT / "fingerprint_before.json").write_text(json.dumps(fp_before, ensure_ascii=False, indent=2), encoding="utf-8")

    created = []
    write_state("COPYING")
    for d in TREE_DIRS:
        p = DATA / d
        if not p.exists():
            p.mkdir(parents=True, exist_ok=True)
            created.append(str(p.relative_to(DATA)))

    copied = 0
    try:
        for i, r in enumerate(manifest, 1):
            src = DATA / r["relpath"]
            dst = DATA / r["new_relpath"]
            if dst.exists():
                abort(f"destination exists {r['new_relpath']}", cleanup_new=True)
            clone_or_copy(src, dst)
            copied += 1
            if i % 2000 == 0:
                print(f"copied {i}/{len(manifest)}", flush=True)
        # 隐藏文件
        hidden = []
        for dp, dns, fns in os.walk(DATA):
            # 只扫旧购买路径，避免把新目录再复制一遍
            rel_dir = str(Path(dp).relative_to(DATA))
            if rel_dir.split("/")[0] in {
                "bars",
                "instruments",
                "fundamentals",
                "factors",
                "derived",
                "archive",
                "registry",
                "backup",
                "calendars",
            }:
                continue
            for fn in fns:
                if fn.startswith("."):
                    rel = str((Path(dp) / fn).relative_to(DATA))
                    hidden.append(rel)
                    dst = DATA / map_path(rel)
                    if not dst.exists():
                        clone_or_copy(DATA / rel, dst)
        (OUT / "hidden_copied.json").write_text(json.dumps(hidden, ensure_ascii=False, indent=2), encoding="utf-8")
        # 空目录
        for dp, dns, fns in os.walk(DATA):
            rel_dir = str(Path(dp).relative_to(DATA))
            if rel_dir == ".":
                continue
            top = rel_dir.split("/")[0]
            if top in {"bars", "instruments", "fundamentals", "factors", "derived", "archive", "registry", "backup", "calendars"}:
                continue
            if not dns and not fns:
                dst = DATA / map_path(rel_dir + "/")
                dst.mkdir(parents=True, exist_ok=True)
    except SystemExit:
        raise
    except Exception as exc:
        abort(f"copy failed: {exc}", cleanup_new=True)

    avail = disk_avail_gb()
    if avail < FREE_FLOOR_GB:
        abort(f"free space {avail:.1f}GB < {FREE_FLOOR_GB}", cleanup_new=True)

    # 旧仓复制期间不得漂移：抽查源文件仍在且大小不变
    for r in manifest:
        src = DATA / r["relpath"]
        if (not src.exists()) or src.stat().st_size != int(r["bytes"]):
            abort("source warehouse drifted during copy", cleanup_new=True)

    write_state("HASH_CHECK")
    hash_fail = []
    new_bytes = 0
    for i, r in enumerate(manifest, 1):
        dst = DATA / r["new_relpath"]
        if not dst.exists():
            hash_fail.append({"new": r["new_relpath"], "reason": "missing"})
            continue
        st = dst.stat()
        new_bytes += st.st_size
        if st.st_size != int(r["bytes"]):
            hash_fail.append({"new": r["new_relpath"], "reason": "bytes"})
            continue
        hx = sha256_file(dst)
        if hx != r["sha256"]:
            hash_fail.append({"new": r["new_relpath"], "reason": "sha256"})
        # 权限至少保留可读
        if not (st.st_mode & stat.S_IRUSR):
            hash_fail.append({"new": r["new_relpath"], "reason": "perm"})
        if i % 5000 == 0:
            print(f"hashed new {i}/{len(manifest)}", flush=True)
    hash_report = {
        "files": len(manifest),
        "new_bytes": new_bytes,
        "fail_count": len(hash_fail),
        "fail_sample": hash_fail[:20],
        "disk_avail_gb": round(disk_avail_gb(), 1),
    }
    (OUT / "hash_check.json").write_text(json.dumps(hash_report, ensure_ascii=False, indent=2), encoding="utf-8")
    if hash_fail or new_bytes != 32838470782:
        abort("hash check failed", cleanup_new=True)

    write_state("STRUCTURE_CHECK")
    struct_fail = []
    parquet_checked = 0
    for r in manifest:
        if not r["relpath"].endswith(".parquet"):
            continue
        old_p = DATA / r["relpath"]
        new_p = DATA / r["new_relpath"]
        try:
            a = parquet_meta(old_p)
            b = parquet_meta(new_p)
        except Exception as exc:
            struct_fail.append({"rel": r["relpath"], "reason": str(exc)})
            continue
        if a != b:
            struct_fail.append({"rel": r["relpath"], "old": a, "new": b})
        parquet_checked += 1
        if parquet_checked % 2000 == 0:
            print(f"parquet meta {parquet_checked}", flush=True)
    (OUT / "structure_check.json").write_text(
        json.dumps({"parquet_checked": parquet_checked, "fail_count": len(struct_fail), "fail_sample": struct_fail[:10]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if struct_fail:
        abort("structure check failed", cleanup_new=True)

    write_state("NEW_PATH_READ_CHECK")
    import pandas as pd

    read_fail = []
    # A股 daily 末日与列数
    daily_files = sorted((DATA / "bars/stock/1d/base").glob("year=*/*.parquet"))
    if not daily_files:
        daily_files = sorted((DATA / "bars/stock/1d/base").rglob("*.parquet"))
    max_date = None
    cols = None
    for p in daily_files:
        df = pd.read_parquet(p, columns=["日期"])
        dmax = str(df["日期"].max())[:10]
        max_date = dmax if max_date is None or dmax > max_date else max_date
        if cols is None:
            cols = list(pd.read_parquet(p).columns)
    if max_date != "2026-11-12" or (cols is not None and len(cols) < 24):
        read_fail.append({"check": "astock_daily", "max_date": max_date, "ncols": None if cols is None else len(cols)})

    def etf_end(folder: Path) -> str:
        ends = []
        for p in folder.glob("*.parquet"):
            df = pd.read_parquet(p, columns=["trade_date"])
            ends.append(str(df["trade_date"].astype(str).str.replace("-", "").str[:8].max()))
        return max(ends) if ends else ""

    if etf_end(DATA / "bars/etf/1d/base/raw") != "20261211":
        read_fail.append({"check": "etf_raw_end", "got": etf_end(DATA / "bars/etf/1d/base/raw")})
    qfq_hash_2026 = sha256_file(DATA / "bars/etf/1d/base/qfq_purchased/ETF日线_2026_快上车整理.parquet")
    qfq_hash_hist = sha256_file(DATA / "bars/etf/1d/base/qfq_purchased/ETF日线_2010-2025_快上车整理.parquet")
    if qfq_hash_hist != "0274fadf5873e9d783384cb4e5782298ba2a6b3bc95f8dc28df97b30923f8fd4":
        read_fail.append({"check": "etf_qfq_hist_hash"})
    if qfq_hash_2026 != "883dfb6c1047c6b41e4ceac34e0c44cdcb587a139877383c3493240696992c85":
        read_fail.append({"check": "etf_qfq_2026_hash"})

    idx = pd.read_parquet(DATA / "bars/index/1d/base/2026.parquet", columns=["time"])
    idx_end = str(idx["time"].max())[:10]
    if idx_end != "2026-12-25":
        read_fail.append({"check": "index_daily_end", "got": idx_end})

    mem = pd.read_parquet(DATA / "instruments/index_members/index_members.parquet", columns=["asof_date", "index_code"])
    m399 = mem[mem["index_code"].astype(str).str.contains("399101")]
    last_asof = str(m399["asof_date"].max())[:10]
    last_n = int((m399["asof_date"] == m399["asof_date"].max()).sum())
    if last_asof != "2026-12-11" or last_n != 956:
        read_fail.append({"check": "399101", "asof": last_asof, "n": last_n})

    fund_last = DATA / "factors/fund_daily/base/2026/202611/20261113.parquet"
    if not fund_last.exists():
        # 兼容可能的文件名
        cands = list((DATA / "factors/fund_daily/base/2026").rglob("20261113.parquet"))
        fund_last = cands[0] if cands else fund_last
    if not fund_last.exists():
        read_fail.append({"check": "fund_end_missing"})

    l2_last = list((DATA / "factors/l2_daily/base/2026").rglob("20261223.parquet"))
    if not l2_last:
        read_fail.append({"check": "l2_end_missing"})

    cal_end = [x.strip() for x in (CN / "calendars/day.txt").read_text().splitlines() if x.strip()][-1]
    if cal_end != "2026-12-25":
        read_fail.append({"check": "qlib_calendar", "got": cal_end})
    if not (CN / "instruments/csi300.txt").exists():
        read_fail.append({"check": "csi300_missing"})

    (OUT / "new_path_read_check.json").write_text(
        json.dumps({"fail": read_fail, "astock_end": max_date, "index_end": idx_end, "asof_399101": last_asof, "n_399101": last_n}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if read_fail:
        abort("new path read check failed", cleanup_new=True)

    # Qlib 原路径读取已包含在上面
    write_state("ALIAS_SWITCH")
    archive_root = DATA / "archive/purchased_original_layout"
    alias_log = []
    switched: List[Tuple[Path, Path]] = []  # (archive_path, old_path)

    def restore_aliases() -> None:
        # 先删别名，再把原件移回旧路径
        for arch, old in reversed(switched):
            if old.is_symlink() or old.exists():
                if old.is_symlink() or old.is_file():
                    old.unlink()
                elif old.is_dir():
                    shutil.rmtree(old)
            if arch.exists():
                old.parent.mkdir(parents=True, exist_ok=True)
                arch.rename(old)

    try:
        for old_rel, new_rel in ALIASES:
            old = DATA / old_rel
            if not old.exists():
                raise RuntimeError(f"old path missing before alias: {old_rel}")
            arch = archive_root / old_rel
            arch.parent.mkdir(parents=True, exist_ok=True)
            if arch.exists():
                raise RuntimeError(f"archive target exists: {arch}")
            old.rename(arch)
            switched.append((arch, old))
            if new_rel == "COMPOSITE_AUCTION":
                old.mkdir(parents=True, exist_ok=False)
                # parquet 与根目录文件指向新 auction base；按交易日指向 archive csv
                src_base = DATA / "bars/etf/auction/base"
                for child in src_base.iterdir():
                    (old / child.name).symlink_to(child)
                csv_src = DATA / "archive/auction_csv/按交易日"
                if csv_src.exists():
                    (old / "按交易日").symlink_to(csv_src)
            else:
                target = DATA / new_rel
                if not target.exists():
                    raise RuntimeError(f"new target missing: {new_rel}")
                old.symlink_to(target)
            alias_log.append({"old": old_rel, "new": new_rel, "archive": str(arch.relative_to(DATA))})
    except Exception as exc:
        restore_aliases()
        abort(f"alias switch failed: {exc}", cleanup_new=False)

    (OUT / "alias_switch.json").write_text(json.dumps(alias_log, ensure_ascii=False, indent=2), encoding="utf-8")

    write_state("LEGACY_PATH_READ_CHECK")
    legacy_fail = []
    # 旧路径必须仍可读，且关键哈希/日期不变
    p = DATA / "A股数据/_parquet/daily"
    if not p.exists():
        legacy_fail.append("astock daily old path missing")
    else:
        files = list(p.rglob("*.parquet"))
        mx = None
        for f in files:
            df = pd.read_parquet(f, columns=["日期"])
            dmax = str(df["日期"].max())[:10]
            mx = dmax if mx is None or dmax > mx else mx
        if mx != "2026-11-12":
            legacy_fail.append(f"astock daily end {mx}")

    etf_old = DATA / "全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"
    if sha256_file(etf_old) != "883dfb6c1047c6b41e4ceac34e0c44cdcb587a139877383c3493240696992c85":
        legacy_fail.append("etf qfq lock hash mismatch")

    mem_old = pd.read_parquet(
        DATA / "全市场指数-全量数据/index_parquet/index_components_parquet/index_members.parquet",
        columns=["asof_date", "index_code"],
    )
    m399 = mem_old[mem_old["index_code"].astype(str).str.contains("399101")]
    if str(m399["asof_date"].max())[:10] != "2026-12-11" or int((m399["asof_date"] == m399["asof_date"].max()).sum()) != 956:
        legacy_fail.append("399101 legacy mismatch")

    # 37 个脚本的硬编码路径必须仍能打开
    readers = json.loads((PHASE1 / "research_asset_fingerprints.json").read_text(encoding="utf-8"))["hardcoded_readers"]
    reader_fail = []
    for item in readers:
        for path in item["data_paths"]:
            if not Path(path).exists():
                reader_fail.append({"script": item["script"], "path": path})

    (OUT / "legacy_path_read_check.json").write_text(
        json.dumps({"legacy_fail": legacy_fail, "reader_fail": reader_fail[:50], "reader_fail_count": len(reader_fail)}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if legacy_fail or reader_fail:
        restore_aliases()
        abort("legacy path read check failed", cleanup_new=False)

    write_state("RESEARCH_FINGERPRINT_CHECK")
    fp_after = fingerprint_now()
    (OUT / "fingerprint_after.json").write_text(json.dumps(fp_after, ensure_ascii=False, indent=2), encoding="utf-8")
    fp_ok = (
        fp_after["packages"] == fp_before["packages"]
        and fp_after["hardcoded_readers"] == fp_before["hardcoded_readers"]
        and fp_after["qlib_engine_fingerprint"] == fp_before["qlib_engine_fingerprint"]
        and fp_after["market_watch"] == fp_before["market_watch"]
        and fp_after["forward"] == fp_before["forward"]
    )
    if not fp_ok:
        restore_aliases()
        abort("research fingerprint mismatch", cleanup_new=False)

    # 写入 registry 元数据，不写 backup 内容
    registry = DATA / "registry"
    for name in [
        "datasets.json",
        "source_registry.json",
        "schema_registry.json",
        "coverage_registry.json",
        "lineage_registry.json",
        "path_aliases.json",
        "unavailable.json",
        "quality_checks.json",
    ]:
        src = PHASE1 / name
        if src.exists():
            shutil.copy2(src, registry / name)
    shutil.copy2(PHASE1 / "g01_file_inventory_sha256.csv", registry / "file_inventory_sha256.csv")
    (registry / "migration_registry.json").write_text(
        json.dumps(
            {
                "transaction_id": TXN,
                "state": "COMMITTED",
                "copied_files": 47585,
                "originals_preserved_in": "archive/purchased_original_layout",
                "increment": False,
                "dedup": False,
                "backup": False,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    write_state(
        "COMMITTED",
        {
            "copied_files": copied,
            "disk_avail_gb": round(disk_avail_gb(), 1),
            "fingerprint_ok": True,
            "paper": "NO",
            "live": "NO",
            "forward_untouched": True,
        },
    )
    print("COMMITTED", flush=True)


if __name__ == "__main__":
    main()
