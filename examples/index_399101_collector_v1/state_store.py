"""StateStore：持久化当日次数、最终状态、暂停与窗口信息，重启后不得清零。"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from .constants import MAX_ATTEMPTS_PER_DAY
from .isolation_guard import IsolationGuard

# 交易日必须是真实日历日，禁止 2026-13-40 这类格式。
_TRADE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# 日终状态只允许采集器实际写入的枚举。
DAY_FINAL_VALUES = {"SUCCESS_CAPTURED", "DAY_FAILED", "DAY_ANOMALY", "DUPLICATE", "PAUSED", "INCOMPLETE"}
# paused=true 时只允许这些阻断状态，不得处于正常运行态。
PAUSED_COMPATIBLE_STATUS = {"PAUSED", "STATE_CORRUPT", "TX_CORRUPT"}
# 连续无成功日达到 3 即暂停，状态文件不得超过该上限。
MAX_CONSECUTIVE_NO_SUCCESS = 3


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


def _is_trade_date(value: Any) -> bool:
    """校验 YYYY-MM-DD 且为真实存在的日历日。"""
    if not isinstance(value, str) or not _TRADE_DATE_RE.match(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except ValueError:
        return False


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
        trade_date = loaded["current_trade_date"]
        if trade_date is not None and not _is_trade_date(trade_date):
            return "TRADE_DATE_INVALID"
        if not _is_strict_int(loaded["attempt_no"]) or loaded["attempt_no"] < 0 or loaded["attempt_no"] > MAX_ATTEMPTS_PER_DAY:
            return "ATTEMPT_NO_INVALID"
        if (
            not _is_strict_int(loaded["consecutive_no_success"])
            or loaded["consecutive_no_success"] < 0
            or loaded["consecutive_no_success"] > MAX_CONSECUTIVE_NO_SUCCESS
        ):
            return "CONSECUTIVE_NO_SUCCESS_INVALID"
        for key in ("day_final", "day_success_snapshot", "day_unresolved_tx", "fired_slots", "same_day_hashes"):
            if not isinstance(loaded[key], dict):
                return f"{key.upper()}_TYPE"
        day_final_reason = self._validate_day_final(loaded["day_final"])
        if day_final_reason:
            return day_final_reason
        snap_reason = self._validate_day_success_snapshot(loaded["day_success_snapshot"])
        if snap_reason:
            return snap_reason
        unresolved_reason = self._validate_day_unresolved(loaded["day_unresolved_tx"])
        if unresolved_reason:
            return unresolved_reason
        fired_reason = self._validate_fired_slots(loaded["fired_slots"])
        if fired_reason:
            return fired_reason
        hash_reason = self._validate_same_day_hashes(loaded["same_day_hashes"])
        if hash_reason:
            return hash_reason
        for key in ("resume_events", "attempts"):
            if not isinstance(loaded[key], list):
                return f"{key.upper()}_TYPE"
        pause_reason = loaded["pause_reason"]
        if pause_reason is not None and not isinstance(pause_reason, str):
            return "PAUSE_REASON_TYPE"
        paused = loaded["paused"]
        status = loaded["status"]
        if paused and status not in PAUSED_COMPATIBLE_STATUS:
            return "PAUSED_STATUS_INCONSISTENT"
        if (not paused) and status == "PAUSED":
            return "PAUSED_STATUS_INCONSISTENT"
        # STATE_CORRUPT / TX_CORRUPT 无论 paused 真假都必须阻断；paused=false 的损坏组合直接判损坏。
        if (not paused) and status in {"STATE_CORRUPT", "TX_CORRUPT"}:
            return "CORRUPT_STATUS_UNPAUSED"
        return None

    def _validate_day_final(self, mapping: dict) -> Optional[str]:
        """day_final 键必须是交易日，值必须是已知日终状态。"""
        for key, value in mapping.items():
            if not _is_trade_date(key):
                return "DAY_FINAL_KEY_INVALID"
            if not isinstance(value, str) or value not in DAY_FINAL_VALUES:
                return "DAY_FINAL_VALUE_INVALID"
        return None

    def _validate_day_success_snapshot(self, mapping: dict) -> Optional[str]:
        for key, value in mapping.items():
            if not _is_trade_date(key) or not isinstance(value, str) or not value:
                return "DAY_SUCCESS_SNAPSHOT_INVALID"
        return None

    def _validate_day_unresolved(self, mapping: dict) -> Optional[str]:
        for key, value in mapping.items():
            if not _is_trade_date(key) or not isinstance(value, list) or any(not isinstance(item, str) for item in value):
                return "DAY_UNRESOLVED_TX_INVALID"
        return None

    def _validate_fired_slots(self, mapping: dict) -> Optional[str]:
        for key, value in mapping.items():
            if not _is_trade_date(key) or not isinstance(value, dict):
                return "FIRED_SLOTS_INVALID"
            for slot, record in value.items():
                if not isinstance(slot, str) or not isinstance(record, dict):
                    return "FIRED_SLOTS_INVALID"
        return None

    def _validate_same_day_hashes(self, mapping: dict) -> Optional[str]:
        for key, value in mapping.items():
            if not _is_trade_date(key) or not isinstance(value, list) or any(not isinstance(item, str) for item in value):
                return "SAME_DAY_HASHES_INVALID"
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

    def corrupt_blocked(self) -> bool:
        """损坏状态或损坏事务状态一律阻断，不依赖 paused 位。"""
        if self.load_error:
            return True
        return self.state.get("status") in {"STATE_CORRUPT", "TX_CORRUPT"}

    def save(self) -> Path:
        """把当前状态写回磁盘。损坏状态下禁止覆盖原始证据。"""
        if self.load_error:
            raise RuntimeError(self.load_error)
        if self.state.get("status") in {"STATE_CORRUPT", "TX_CORRUPT"}:
            raise RuntimeError("STATE_CORRUPT:refuse_overwrite")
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
