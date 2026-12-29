"""Alerter：追加告警日志。告警不得触发补数、回填或自动恢复。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .isolation_guard import IsolationGuard
from .timeutil import to_utc_iso, utc_now


REQUIRED_ALERT_TYPES = {
    "PRIMARY_FAIL",
    "RETRY_EXHAUSTED",
    "DATE_MISMATCH",
    "SCHEMA_CHANGE",
    "SHA256_FAIL",
    "CLOCK_ANOMALY",
    "CONSECUTIVE_FAIL_3",
    "CALENDAR_MISSING",
    "PATH_DENIED",
    "INCOMPLETE_FILE",
    "DUPLICATE",
}


class Alerter:
    """所有告警写入 capture 根内 alert_log.jsonl。"""

    def __init__(self, guard: IsolationGuard, capture_root: Path):
        self.guard = guard
        self.capture_root = Path(capture_root)
        self.path = self.capture_root / "logs" / "alert_log.jsonl"

    def alert(
        self,
        *,
        alert_type: str,
        target_trade_date: str,
        capture_id: str = "",
        severity: str = "ERROR",
        message: str = "",
        evidence_ref: str = "",
    ) -> dict:
        """追加一条告警；不改变名单、不自动恢复、不回填。"""
        record = {
            "event_ts": to_utc_iso(utc_now()),
            "alert_type": alert_type,
            "target_trade_date": target_trade_date,
            "capture_id": capture_id,
            "severity": severity,
            "message": message,
            "evidence_ref": evidence_ref,
            "authorizes_backfill": False,
            "authorizes_auto_resume": False,
        }
        self.guard.append_bytes(self.path, (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
        return record
