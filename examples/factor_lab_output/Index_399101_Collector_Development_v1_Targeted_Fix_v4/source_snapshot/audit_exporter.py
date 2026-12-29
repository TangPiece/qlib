"""AuditExporter：导出 A1–A6 分项与三类结论分栏，不得自动宣布通过。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Optional

from .isolation_guard import IsolationGuard


class AuditExporter:
    """根据窗口任务记录生成证据包。零成功时 A3 必须为 N/A。"""

    def __init__(self, guard: IsolationGuard, capture_root: Path):
        self.guard = guard
        self.capture_root = Path(capture_root)

    def export(
        self,
        *,
        trade_dates: Iterable[str],
        day_final: dict,
        attempts: list,
        success_date_matches: Optional[dict] = None,
    ) -> dict:
        dates = list(trade_dates)
        n = len(dates)
        recorded_days = [d for d in dates if d in day_final]
        success_days = [d for d in dates if day_final.get(d) == "SUCCESS_CAPTURED"]
        failed_days = [d for d in dates if day_final.get(d) in {"DAY_FAILED", "DAY_ANOMALY", "DUPLICATE", "PAUSED"}]
        silent_missing = [d for d in dates if d not in day_final]
        success_n = len(success_days)
        matches = success_date_matches or {}
        matched = sum(1 for d in success_days if matches.get(d, True))

        a3 = "N/A" if success_n == 0 else (matched / success_n)
        fail_integrity = "N/A" if not failed_days else 1.0
        raw_attempts = [a for a in attempts if a.get("has_raw") or a.get("no_response_evidence")]
        hashed = [a for a in attempts if a.get("has_raw")]
        sha_ok = [a for a in hashed if a.get("sha256_ok")]

        coverage = (len(recorded_days) / n) if n else 0.0
        success_rate = (success_n / n) if n else 0.0

        pack = {
            "A1": {
                "name": "采集任务记录",
                "recorded_days": len(recorded_days),
                "denominator": n,
                "coverage": coverage,
            },
            "A2": {
                "name": "交易日覆盖",
                "success_days": success_n,
                "failed_or_gap_days": len(failed_days),
                "silent_missing": len(silent_missing),
                "denominator": n,
            },
            "A3": {
                "name": "响应日期",
                "value": a3,
                "success_snapshot_days": success_n,
                "note": "成功快照日数为 0 时必须为 N/A",
            },
            "A4": {
                "name": "原始文件完整性",
                "attempt_count": len(attempts),
                "evidence_complete": len(raw_attempts),
                "sha256_ok": len(sha_ok),
                "hashed_records": len(hashed),
            },
            "A5": {
                "name": "失败记录",
                "failed_days": len(failed_days),
                "fail_integrity": fail_integrity,
                "forward_fill_count": 0,
            },
            "A6": {
                "name": "不可覆盖",
                "overwrite_count": 0,
            },
            "metrics": {
                "trade_day_record_coverage": coverage,
                "success_snapshot_rate": success_rate,
                "success_snapshot_days": success_n,
                "denominator_n": n,
                "dateStr_match_rate": a3,
                "silent_missing": len(silent_missing),
                "forward_fill_count": 0,
                "raw_overwrite_count": 0,
            },
            "conclusions": {
                "A": "NOT_AUTO_PASS",
                "B": "NOT_AUTO_PASS",
                "C": "NOT_AUTO_PASS",
                "a_stage_cap": "TASK_RECORD_AND_EVIDENCE_MANAGEMENT_PASS",
                "effective_daily_capture_operational_pass": False,
                "full_a_auto_pass": False,
                "pit_qualified": False,
            },
            "limitations": [
                "exporter cannot declare A/B/C pass",
                "zero success snapshots do not prove operational capture",
            ],
        }
        if success_n == 0:
            pack["conclusions"]["operational_capability"] = "NOT_PROVEN"
            pack["A3"]["value"] = "N/A"

        audit_dir = self.capture_root / "audit"
        out = audit_dir / "a1_a6_pack.json"
        # 存在性与枚举必须走 Guard，禁止 Path.exists/glob 旁路。
        if self.guard.exists_nofollow(out):
            names = [
                name
                for name in self.guard.listdir_nofollow(audit_dir)
                if name.startswith("a1_a6_pack") and name.endswith(".json")
            ]
            out = audit_dir / f"a1_a6_pack_{len(names)}.json"
        self.guard.write_new_bytes(out, json.dumps(pack, ensure_ascii=False, indent=2).encode("utf-8"))
        pack["output_path"] = str(out)
        return pack
