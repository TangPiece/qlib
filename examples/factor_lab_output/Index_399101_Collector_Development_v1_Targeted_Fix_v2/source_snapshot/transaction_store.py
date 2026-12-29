"""按 capture_id 持久化采集事务状态。终态一经确定不得被 recover 改写。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .isolation_guard import IsolationGuard
from .timeutil import to_utc_iso, utc_now

# 允许的事务状态。名称与审查要求对齐。
TX_STATES = {
    "REQUEST_STARTED",
    "RAW_TEMP_WRITTEN",
    "RAW_COMMITTED",
    "MANIFEST_COMMITTED",
    "PARSED_COMMITTED",
    "SUCCESS_CAPTURED",
    "INCOMPLETE",
    "HASH_MISMATCH",
    "CLEANUP_PENDING",
    "CLEANUP_COMPLETED",
    "DAY_FAILED",
}

TERMINAL_TX = {"SUCCESS_CAPTURED", "INCOMPLETE", "HASH_MISMATCH", "DAY_FAILED", "CLEANUP_COMPLETED"}
UNRESOLVED_TX = {
    "REQUEST_STARTED",
    "RAW_TEMP_WRITTEN",
    "RAW_COMMITTED",
    "MANIFEST_COMMITTED",
    "PARSED_COMMITTED",
    "INCOMPLETE",
    "HASH_MISMATCH",
}


class TransactionStore:
    """事务日志只追加，不覆盖已提交终态。"""

    def __init__(self, guard: IsolationGuard, capture_root: Path):
        self.guard = guard
        self.capture_root = Path(capture_root)

    def log_path(self, trade_date: str, capture_id: str) -> Path:
        return self.capture_root / "transactions" / trade_date / f"{capture_id}.jsonl"

    def record(self, trade_date: str, capture_id: str, status: str, extra: Optional[dict] = None) -> dict:
        """追加一条事务状态。已确定终态不得被后续非清理状态改写。"""
        if status not in TX_STATES:
            raise ValueError(f"unknown tx status: {status}")
        current = self.latest(trade_date, capture_id)
        if current and current.get("status") in {"SUCCESS_CAPTURED", "INCOMPLETE", "HASH_MISMATCH", "DAY_FAILED"}:
            if status not in {"CLEANUP_PENDING", "CLEANUP_COMPLETED"} and status != current.get("status"):
                # 已确定终态只允许清理子状态，不允许改写成其他结果。
                return current
        event = {
            "event_ts": to_utc_iso(utc_now()),
            "trade_date": trade_date,
            "capture_id": capture_id,
            "status": status,
        }
        if extra:
            event.update(extra)
        self.guard.append_bytes(
            self.log_path(trade_date, capture_id),
            (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8"),
        )
        return event

    def latest(self, trade_date: str, capture_id: str) -> Optional[dict]:
        path = self.log_path(trade_date, capture_id)
        if not path.exists():
            return None
        lines = [ln for ln in self.guard.read_bytes(path).decode("utf-8").splitlines() if ln.strip()]
        if not lines:
            return None
        return json.loads(lines[-1])

    def list_capture_ids(self, trade_date: str) -> list:
        directory = self.capture_root / "transactions" / trade_date
        if not directory.exists():
            return []
        return sorted(p.stem for p in directory.glob("*.jsonl"))

    def unresolved_ids(self, trade_date: str) -> list:
        ids = []
        for capture_id in self.list_capture_ids(trade_date):
            latest = self.latest(trade_date, capture_id)
            if latest and latest.get("status") in UNRESOLVED_TX and latest.get("status") != "SUCCESS_CAPTURED":
                # CLEANUP_PENDING 对已成功事务不算未解决采集事务。
                if latest.get("status") == "CLEANUP_PENDING":
                    continue
                ids.append(capture_id)
        return ids

    def success_ids(self, trade_date: str) -> list:
        ids = []
        for capture_id in self.list_capture_ids(trade_date):
            latest = self.latest(trade_date, capture_id)
            if latest and latest.get("status") in {"SUCCESS_CAPTURED", "CLEANUP_PENDING", "CLEANUP_COMPLETED"}:
                # 成功后的清理状态仍视为成功事务。
                history = self.history(trade_date, capture_id)
                if any(item.get("status") == "SUCCESS_CAPTURED" for item in history):
                    ids.append(capture_id)
        return ids

    def history(self, trade_date: str, capture_id: str) -> list:
        path = self.log_path(trade_date, capture_id)
        if not path.exists():
            return []
        lines = [ln for ln in self.guard.read_bytes(path).decode("utf-8").splitlines() if ln.strip()]
        return [json.loads(ln) for ln in lines]
