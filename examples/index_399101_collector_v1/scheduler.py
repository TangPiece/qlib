"""Scheduler：按交易日固定时刻触发，成功后停请求，重启不重置次数。"""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional

from .constants import MAX_ATTEMPTS_PER_DAY, SCHEDULE_SLOTS, SLOT_ATTEMPT
from .timeutil import SHANGHAI, shanghai_hhmm


class Scheduler:
    """只做状态判断与触发决策，不直接写文件。实际采集由 Collector 执行。"""

    def __init__(self, collector):
        self.collector = collector

    def slot_of(self, now: datetime) -> Optional[str]:
        hhmm = shanghai_hhmm(now)
        return hhmm if hhmm in SCHEDULE_SLOTS else None

    def missed_slots_before(self, now: datetime) -> list:
        """返回当前时刻之前已经错过、且尚未记录的固定时刻。"""
        hhmm = shanghai_hhmm(now)
        missed = []
        for slot in SCHEDULE_SLOTS:
            if hhmm > slot:
                missed.append(slot)
        return missed

    def should_request(self, trade_date: str, slot: str) -> dict:
        """判断该时刻是否允许发请求。"""
        state = self.collector.state
        # 损坏状态必须独立阻断，不能只看 paused。
        if getattr(state, "load_error", None):
            return {"allow": False, "reason": "STATE_CORRUPT"}
        if state.get("status") in {"STATE_CORRUPT", "TX_CORRUPT"}:
            return {"allow": False, "reason": state.get("status")}
        if state.get("paused"):
            return {"allow": False, "reason": "PAUSED"}
        day_final = state.day_final(trade_date)
        if day_final == "SUCCESS_CAPTURED":
            return {"allow": False, "reason": "ALREADY_SUCCESS"}
        if day_final in {"DAY_FAILED", "DAY_ANOMALY", "DUPLICATE"}:
            return {"allow": False, "reason": "DAY_ALREADY_FINAL"}
        # 同日存在未解决不完整事务时，后续 slot 不得当作正常可重试请求。
        if state.unresolved(trade_date) and not state.success_snapshot(trade_date):
            return {"allow": False, "reason": "UNRESOLVED_TX"}
        if state.fired(trade_date, slot):
            return {"allow": False, "reason": "IDEMPOTENT_SKIP"}
        attempt_no = int(state.get("attempt_no") or 0)
        if attempt_no >= MAX_ATTEMPTS_PER_DAY:
            return {"allow": False, "reason": "MAX_ATTEMPTS"}
        expected_attempt = SLOT_ATTEMPT[slot]
        # 错过前序时刻后，仍允许在后续固定时刻重试，但 attempt_no 以已消耗次数为准。
        if attempt_no >= expected_attempt:
            return {"allow": False, "reason": "IDEMPOTENT_SKIP"}
        return {"allow": True, "reason": "OK", "attempt_no": attempt_no + 1}
