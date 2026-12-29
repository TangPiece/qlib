#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
只读校验 Earnings_Quality_Factor_Materialization_v1 核心产物哈希。

禁止覆盖 Materialization；本脚本仅读盘比对 sha256sums.json。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

OUT_DIR = Path(__file__).resolve().parent
MAT_DIR = (
    OUT_DIR.parent / "Earnings_Quality_Factor_Materialization_v1"
).resolve()

# 非核心漂移可容忍（与上游审计一致）
NON_CORE_TOLERATED = {"WORKER_RETURN.json", "_run_log.txt", "sha256sums.json"}


def file_sha256(path: Path) -> str:
    """计算文件 SHA256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    """执行哈希核验并写 materialization_hash_check.json。"""
    sums_path = MAT_DIR / "sha256sums.json"
    result: Dict[str, Any] = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "materialization_package": "Earnings_Quality_Factor_Materialization_v1",
        "materialization_dir": str(MAT_DIR),
        "sha256sums_present": sums_path.is_file(),
        "checked_files": 0,
        "core_file_count": 0,
        "core_mismatch_n": 0,
        "core_mismatches": [],
        "non_core_mismatches": [],
        "missing_files": [],
        "match": False,
        "audit_did_not_write_materialization": True,
        "note": "Core Materialization artifacts hash-checked read-only; non-core drift tolerated.",
    }
    if not sums_path.is_file():
        result["error"] = "sha256sums.json missing"
        (OUT_DIR / "materialization_hash_check.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    expected_raw = json.loads(sums_path.read_text(encoding="utf-8"))
    # 兼容：{"files":[{file,sha256},...]} / {"files":{name:hash}} / 扁平 map
    expected_map: Dict[str, str] = {}
    files_node = expected_raw.get("files") if isinstance(expected_raw, dict) else None
    if isinstance(files_node, list):
        for item in files_node:
            if isinstance(item, dict) and "file" in item and "sha256" in item:
                expected_map[item["file"]] = item["sha256"]
    elif isinstance(files_node, dict):
        expected_map = {k: v for k, v in files_node.items() if isinstance(v, str)}
    elif isinstance(expected_raw, dict):
        expected_map = {
            k: v for k, v in expected_raw.items() if isinstance(v, str) and len(v) == 64
        }

    core_mismatches: List[Dict[str, str]] = []
    non_core_mismatches: List[Dict[str, str]] = []
    missing: List[str] = []
    core_n = 0

    for rel, exp_hash in sorted(expected_map.items()):
        if rel in ("note", "generated_at_utc", "package"):
            continue
        path = MAT_DIR / rel
        result["checked_files"] += 1
        is_core = rel not in NON_CORE_TOLERATED
        if is_core:
            core_n += 1
        if not path.is_file():
            missing.append(rel)
            if is_core:
                core_mismatches.append({"file": rel, "expected": exp_hash, "got": None, "reason": "missing"})
            else:
                non_core_mismatches.append({"file": rel, "expected": exp_hash, "got": None, "reason": "missing"})
            continue
        got = file_sha256(path)
        if got != exp_hash:
            item = {"file": rel, "expected": exp_hash, "got": got}
            if is_core:
                core_mismatches.append(item)
            else:
                non_core_mismatches.append(item)

    result["core_file_count"] = core_n
    result["core_mismatch_n"] = len(core_mismatches)
    result["core_mismatches"] = core_mismatches
    result["non_core_mismatches"] = non_core_mismatches
    result["missing_files"] = missing
    result["match"] = len(core_mismatches) == 0 and len(missing) == 0 or (
        len(core_mismatches) == 0 and all(m in NON_CORE_TOLERATED for m in missing)
    )
    # 更严：核心无缺失无 mismatch
    result["match"] = len(core_mismatches) == 0

    out = OUT_DIR / "materialization_hash_check.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "match": result["match"],
                "core_mismatch_n": result["core_mismatch_n"],
                "checked_files": result["checked_files"],
                "wrote": str(out),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
