"""只读交易日历。禁止自写日期加减或更新日历文件。"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional


class CalendarReader:
    """读取本地日历文件，判断交易日与覆盖范围。"""

    def __init__(self, calendar_path: Path):
        self.calendar_path = Path(calendar_path)
        self._days = None

    def _load(self) -> list:
        if self._days is None:
            if not self.calendar_path.exists():
                raise FileNotFoundError(f"calendar unreadable: {self.calendar_path}")
            days = [line.strip() for line in self.calendar_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            if not days:
                raise ValueError("calendar empty")
            self._days = days
        return self._days

    def inspect(self, target_date: str, required_end: Optional[str] = None) -> dict:
        """返回 is_trade_day / calendar_end / coverage_ok。"""
        days = self._load()
        calendar_end = days[-1]
        is_trade_day = target_date in set(days)
        coverage_ok = target_date <= calendar_end
        if required_end:
            coverage_ok = coverage_ok and calendar_end >= required_end
        return {
            "is_trade_day": is_trade_day,
            "calendar_end": calendar_end,
            "coverage_ok": coverage_ok,
            "calendar_path": str(self.calendar_path),
        }

    def previous_trade_day(self, target_date: str) -> Optional[str]:
        """返回日历中目标日前一个交易日；不存在则空。"""
        days = self._load()
        prev = [d for d in days if d < target_date]
        return prev[-1] if prev else None

    def next_trade_day(self, target_date: str) -> Optional[str]:
        """返回日历中目标日后一个交易日；不存在则空。"""
        days = self._load()
        nxt = [d for d in days if d > target_date]
        return nxt[0] if nxt else None

    def trade_days(self) -> Iterable[str]:
        return list(self._load())
