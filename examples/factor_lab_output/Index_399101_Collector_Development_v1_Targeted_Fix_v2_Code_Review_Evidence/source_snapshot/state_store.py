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

    def load(self) -> dict:
        """从磁盘恢复状态；损坏或无法解析时进入阻断，不得自动恢复。"""
        self.load_error = None
        if not self.path.exists():
            return self.state
        try:
            raw = self.guard.read_bytes(self.path)
            loaded = json.loads(raw.decode("utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("state root must be object")
        except Exception as exc:
            self.load_error = f"STATE_CORRUPT:{exc}"
            self.state["status"] = "STATE_CORRUPT"
            self.state["paused"] = True
            self.state["pause_reason"] = "STATE_CORRUPT"
            self.pause_reason_present = True
            return self.state
        self.raw_loaded = dict(loaded)
        self.pause_reason_present = "pause_reason" in loaded
        merged = dict(DEFAULT_STATE)
        merged.update(loaded)
        merged["day_final"] = dict(loaded.get("day_final") or {})
        merged["day_success_snapshot"] = dict(loaded.get("day_success_snapshot") or {})
        merged["day_unresolved_tx"] = dict(loaded.get("day_unresolved_tx") or {})
        merged["fired_slots"] = dict(loaded.get("fired_slots") or {})
        merged["same_day_hashes"] = dict(loaded.get("same_day_hashes") or {})
        merged["resume_events"] = list(loaded.get("resume_events") or [])
        merged["attempts"] = list(loaded.get("attempts") or [])
        # 旧状态缺少 pause_reason 时保持缺失语义，不得用默认 null 绕过检查。
        if not self.pause_reason_present:
            merged["pause_reason"] = None
            self.migrated_from_legacy = True
        self.state = merged
        return self.state

    def save(self) -> Path:
        """把当前状态写回磁盘。"""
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
