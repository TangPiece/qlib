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
    "fired_slots": {},
    "same_day_hashes": {},
    "window": None,
    "resume_events": [],
    "attempts": [],
}


class StateStore:
    """状态文件只允许写在 capture 根内的 state.json。"""

    def __init__(self, guard: IsolationGuard, capture_root: Path):
        self.guard = guard
        self.capture_root = Path(capture_root)
        self.path = self.capture_root / "state.json"
        self.state = dict(DEFAULT_STATE)
        self.state["day_final"] = {}
        self.state["fired_slots"] = {}
        self.state["same_day_hashes"] = {}
        self.state["resume_events"] = []
        self.state["attempts"] = []

    def load(self) -> dict:
        """从磁盘恢复状态；文件不存在则保持默认。"""
        if self.path.exists():
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            merged = dict(DEFAULT_STATE)
            merged.update(loaded)
            merged["day_final"] = dict(loaded.get("day_final") or {})
            merged["fired_slots"] = dict(loaded.get("fired_slots") or {})
            merged["same_day_hashes"] = dict(loaded.get("same_day_hashes") or {})
            merged["resume_events"] = list(loaded.get("resume_events") or [])
            merged["attempts"] = list(loaded.get("attempts") or [])
            self.state = merged
        return self.state

    def save(self) -> Path:
        """把当前状态写回磁盘。"""
        payload = json.dumps(self.state, ensure_ascii=False, indent=2).encode("utf-8")
        return self.guard.write_state_bytes(self.path, payload)

    def get(self, key: str, default: Any = None) -> Any:
        return self.state.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.state[key] = value

    def day_final(self, trade_date: str) -> Optional[str]:
        return self.state["day_final"].get(trade_date)

    def set_day_final(self, trade_date: str, status: str) -> None:
        # 已失败日期不得改写成成功。
        previous = self.state["day_final"].get(trade_date)
        if previous in {"DAY_FAILED", "DAY_ANOMALY", "DUPLICATE"} and status == "SUCCESS_CAPTURED":
            raise RuntimeError("DAY_FAILED cannot be rewritten to SUCCESS_CAPTURED")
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
