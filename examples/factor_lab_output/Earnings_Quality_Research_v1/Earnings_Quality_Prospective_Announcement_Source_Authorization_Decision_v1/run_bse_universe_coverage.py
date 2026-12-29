#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
只读统计：研究宇宙 vs 北交所（BSE）成分覆盖。

用途：为「候选来源范围是否暂不含 BSE」提供量化事实；不写入生产账本、不采集公告。
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

OUT_DIR = Path(__file__).resolve().parent
EVIDENCE_DIR = OUT_DIR / "evidence"
# Qlib 本地 instruments（只读）
INSTR_DIR = Path.home() / ".qlib/qlib_data/cn_data/instruments"

# 与母项目 Materialization 对齐的主宇宙 + 对照宇宙
UNIVERSE_FILES = [
    "csi300.txt",
    "csi500.txt",
    "csi800.txt",
    "csi1000.txt",
    "csiall.txt",
    "all.txt",
]

ASOF_DATES = [
    "2020-12-31",
    "2021-12-31",
    "2022-12-31",
    "2023-12-31",
    "2024-12-31",
    "2025-12-08",
]


def exchange_of(instrument: str) -> str:
    """按 Qlib 前缀推断交易所；未知标 OTHER。"""
    prefix = instrument[:2].upper()
    if prefix == "SH":
        return "SSE"
    if prefix == "SZ":
        return "SZSE"
    if prefix == "BJ":
        return "BSE"
    return "OTHER"


def parse_instruments(path: Path) -> List[Tuple[str, Optional[str], Optional[str]]]:
    """解析 instruments 文件：instrument \\t start \\t end。"""
    rows: List[Tuple[str, Optional[str], Optional[str]]] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            inst = parts[0]
            start = parts[1] if len(parts) > 1 else None
            end = parts[2] if len(parts) > 2 else None
            rows.append((inst, start, end))
    return rows


def analyze_file(name: str, path: Path) -> Dict[str, Any]:
    """对单个宇宙文件做 ever/asof 覆盖统计。"""
    rows = parse_instruments(path)
    uniq = sorted({r[0] for r in rows})
    by_ex: Dict[str, set] = defaultdict(set)
    for inst in uniq:
        by_ex[exchange_of(inst)].add(inst)

    asof_stats: Dict[str, Any] = {}
    for asof in ASOF_DATES:
        members = set()
        for inst, start, end in rows:
            if start is None or end is None:
                continue
            if start <= asof <= end:
                members.add(inst)
        ex_counts: Dict[str, int] = defaultdict(int)
        for m in members:
            ex_counts[exchange_of(m)] += 1
        bse_n = int(ex_counts.get("BSE", 0))
        n = len(members)
        asof_stats[asof] = {
            "n_members": n,
            "by_exchange": dict(sorted(ex_counts.items())),
            "bse_n": bse_n,
            "bse_share": (bse_n / n) if n else 0.0,
            # 排除 BSE 后剩余成分数与相对损失
            "n_after_exclude_bse": n - bse_n,
            "coverage_loss_absolute": bse_n,
            "coverage_loss_share": (bse_n / n) if n else 0.0,
        }

    ever_bse = sorted(by_ex.get("BSE", []))
    return {
        "file": name,
        "instruments_path_basename": path.name,
        "n_rows": len(rows),
        "n_unique_instruments": len(uniq),
        "unique_by_exchange": {k: len(v) for k, v in sorted(by_ex.items())},
        "ever_bse_n": len(ever_bse),
        "ever_bse_instruments_sample": ever_bse[:30],
        "asof_membership": asof_stats,
    }


def main() -> None:
    """跑覆盖统计并落盘 evidence JSON。"""
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    results: Dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "package": "Earnings_Quality_Prospective_Announcement_Source_Authorization_Decision_v1",
        "instr_dir_exists": INSTR_DIR.is_dir(),
        "primary_research_universe_label": "CSI300_PIT_strict_historical_constituents",
        "note": (
            "Read-only Qlib instruments scan. "
            "Numbers describe coverage impact of excluding BSE from candidate collection scope; "
            "do NOT equate zero CSI300 BSE count with a global authorization to exclude BSE forever."
        ),
        "universes": {},
    }
    for fn in UNIVERSE_FILES:
        path = INSTR_DIR / fn
        if not path.is_file():
            results["universes"][fn] = {"error": "missing", "path_basename": fn}
            continue
        results["universes"][fn] = analyze_file(fn, path)

    # 主宇宙摘要：CSI300
    csi300 = results["universes"].get("csi300.txt", {})
    asof = csi300.get("asof_membership", {})
    results["csi300_summary"] = {
        "ever_bse_n": csi300.get("ever_bse_n"),
        "asof_bse_n": {k: v.get("bse_n") for k, v in asof.items()},
        "max_asof_coverage_loss_share": max(
            (v.get("coverage_loss_share", 0.0) for v in asof.values()), default=None
        ),
    }

    out = EVIDENCE_DIR / "bse_universe_coverage.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "wrote": str(out),
                "csi300_ever_bse_n": results["csi300_summary"].get("ever_bse_n"),
                "csi300_max_loss_share": results["csi300_summary"].get(
                    "max_asof_coverage_loss_share"
                ),
                "all_txt_2025_bse_share": (
                    results["universes"]
                    .get("all.txt", {})
                    .get("asof_membership", {})
                    .get("2025-12-08", {})
                    .get("bse_share")
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
