"""StateStore：持久化当日次数、最终状态、暂停与窗口信息，重启后不得清零。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from .isolation_guard import IsolationGuard


DEFAULT_STATE = {
    "status": "NOT_AUTHORIZED",
    "paused": False,
    "pause_reason": None,
    "current_trade_date": None,
    "attempt_no": 0,
    "consecutive_no_success": 0,
    "last_success_n_codes": None,
    "last_success_trade_date": None,
    "day_final": {},
    "day_success_snapshot": {},
    "day_unresolved_tx": {},
    "fired_slots": {},
    "same_day_hashes": {},
    "window": None,
    "resume_events": [],
    "attempts": [],
}

KNOWN_PAUSE_REASONS = {"DISK_WRITE_FAILED", "CONSECUTIVE_FAIL_3"}
KNOWN_STATUS = {
    "NOT_AUTHORIZED",
    "WAIT_SESSION",
    "REQUESTING",
    "RETRY_WAIT",
    "SUCCESS_CAPTURED",
    "DAY_FAILED",
    "DAY_ANOMALY",
    "DUPLICATE",
    "PAUSED",
    "INCOMPLETE",
    "BLOCKED_CALENDAR_COVERAGE",
    "STATE_CORRUPT",
    "TX_CORRUPT",
}
REQUIRED_STATE_FIELDS = (
    "status",
    "paused",
    "pause_reason",
    "current_trade_date",
    "attempt_no",
    "consecutive_no_success",
    "day_final",
    "day_success_snapshot",
    "day_unresolved_tx",
    "fired_slots",
    "same_day_hashes",
    "resume_events",
    "attempts",
)


def _is_strict_int(value: Any) -> bool:
    """拒绝 bool，避免 True/False 被当成 1/0。"""
    return isinstance(value, int) and not isinstance(value, bool)


class StateStore:
    """状态文件只允许写在 capture 根内的 state.json。"""

    def __init__(self, guard: IsolationGuard, capture_root: Path):
        self.guard = guard
        self.capture_root = Path(capture_root)
        self.path = self.capture_root / "state.json"
        self.state = dict(DEFAULT_STATE)
        self.state["day_final"] = {}
        self.state["day_success_snapshot"] = {}
        self.state["day_unresolved_tx"] = {}
        self.state["fired_slots"] = {}
        self.state["same_day_hashes"] = {}
        self.state["resume_events"] = []
        self.state["attempts"] = []
        self.raw_loaded = None
        self.load_error = None
        self.pause_reason_present = False
        self.migrated_from_legacy = False

    def _mark_corrupt(self, reason: str) -> dict:
        """损坏状态只改内存，不覆盖原始文件。"""
        self.load_error = f"STATE_CORRUPT:{reason}"
        self.state["status"] = "STATE_CORRUPT"
        self.state["paused"] = True
        self.state["pause_reason"] = "STATE_CORRUPT"
        self.pause_reason_present = True
        return self.state

    def _validate_loaded(self, loaded: dict) -> Optional[str]:
        """严格校验必要字段与类型。缺失或类型错误不得用默认值放行。"""
        missing = [k for k in REQUIRED_STATE_FIELDS if k not in loaded]
        if missing:
            return f"MISSING_FIELDS:{missing}"
        if not isinstance(loaded["paused"], bool):
            return "PAUSED_TYPE"
        if not isinstance(loaded["status"], str) or loaded["status"] not in KNOWN_STATUS:
            return "STATUS_INVALID"
        if loaded["current_trade_date"] is not None and not isinstance(loaded["current_trade_date"], str):
            return "TRADE_DATE_TYPE"
        if not _is_strict_int(loaded["attempt_no"]) or loaded["attempt_no"] < 0:
            return "ATTEMPT_NO_INVALID"
        if not _is_strict_int(loaded["consecutive_no_success"]) or loaded["consecutive_no_success"] < 0:
            return "CONSECUTIVE_NO_SUCCESS_INVALID"
        for key in ("day_final", "day_success_snapshot", "day_unresolved_tx", "fired_slots", "same_day_hashes"):
            if not isinstance(loaded[key], dict):
                return f"{key.upper()}_TYPE"
        for key in ("resume_events", "attempts"):
            if not isinstance(loaded[key], list):
                return f"{key.upper()}_TYPE"
        pause_reason = loaded["pause_reason"]
        if pause_reason is not None and not isinstance(pause_reason, str):
            return "PAUSE_REASON_TYPE"
        return None

    def load(self) -> dict:
        """从磁盘恢复状态；损坏或无法解析时进入阻断，不得自动恢复。"""
        self.load_error = None
        self.migrated_from_legacy = False
        if not self.guard.exists_nofollow(self.path):
            return self.state
        try:
            raw = self.guard.read_bytes(self.path)
            if raw.strip() == b"":
                return self._mark_corrupt("EMPTY_FILE")
            loaded = json.loads(raw.decode("utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("state root must be object")
        except Exception as exc:
            return self._mark_corrupt(str(exc))
        self.raw_loaded = dict(loaded)
        self.pause_reason_present = "pause_reason" in loaded
        reason = self._validate_loaded(loaded)
        if reason:
            # 旧文件缺字段也不得默认为未暂停。
            if not self.pause_reason_present:
                self.migrated_from_legacy = True
            return self._mark_corrupt(reason)
        merged = dict(DEFAULT_STATE)
        merged.update(loaded)
        merged["day_final"] = dict(loaded.get("day_final") or {})
        merged["day_success_snapshot"] = dict(loaded.get("day_success_snapshot") or {})
        merged["day_unresolved_tx"] = dict(loaded.get("day_unresolved_tx") or {})
        merged["fired_slots"] = dict(loaded.get("fired_slots") or {})
        merged["same_day_hashes"] = dict(loaded.get("same_day_hashes") or {})
        merged["resume_events"] = list(loaded.get("resume_events") or [])
        merged["attempts"] = list(loaded.get("attempts") or [])
        self.state = merged
        return self.state

    def save(self) -> Path:
        """把当前状态写回磁盘。损坏状态下禁止覆盖原始证据。"""
        if self.load_error:
            raise RuntimeError(self.load_error)
        payload = json.dumps(self.state, ensure_ascii=False, indent=2).encode("utf-8")
        return self.guard.write_state_bytes(self.path, payload)

    def get(self, key: str, default: Any = None) -> Any:
        return self.state.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.state[key] = value

    def day_final(self, trade_date: str) -> Optional[str]:
        return self.state["day_final"].get(trade_date)

    def set_day_final(self, trade_date: str, status: str) -> None:
        previous = self.state["day_final"].get(trade_date)
        # 已失败日期不得改写成成功。
        if previous in {"DAY_FAILED", "DAY_ANOMALY", "DUPLICATE"} and status == "SUCCESS_CAPTURED":
            raise RuntimeError("DAY_FAILED cannot be rewritten to SUCCESS_CAPTURED")
        # 已成功快照不得被其他不完整事务追溯降级。
        if previous == "SUCCESS_CAPTURED" and status != "SUCCESS_CAPTURED":
            return
        self.state["day_final"][trade_date] = status

    def fired(self, trade_date: str, slot: str) -> Optional[dict]:
        return (self.state["fired_slots"].get(trade_date) or {}).get(slot)

    def mark_fired(self, trade_date: str, slot: str, record: dict) -> None:
        self.state["fired_slots"].setdefault(trade_date, {})
        self.state["fired_slots"][trade_date][slot] = record

    def reset_for_new_trade_date(self, trade_date: str) -> None:
        """跨交易日重置当日请求次数，不改写历史最终状态。"""
        self.state["current_trade_date"] = trade_date
        self.state["attempt_no"] = 0

    def unresolved(self, trade_date: str) -> list:
        return list((self.state.get("day_unresolved_tx") or {}).get(trade_date) or [])

    def set_unresolved(self, trade_date: str, capture_ids: list) -> None:
        mapping = dict(self.state.get("day_unresolved_tx") or {})
        mapping[trade_date] = list(capture_ids)
        self.state["day_unresolved_tx"] = mapping

    def success_snapshot(self, trade_date: str) -> Optional[str]:
        return (self.state.get("day_success_snapshot") or {}).get(trade_date)

    def set_success_snapshot(self, trade_date: str, capture_id: str) -> None:
        mapping = dict(self.state.get("day_success_snapshot") or {})
        mapping[trade_date] = capture_id
        self.state["day_success_snapshot"] = mapping
