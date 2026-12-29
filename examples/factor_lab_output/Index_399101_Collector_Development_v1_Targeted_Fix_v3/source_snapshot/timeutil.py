"""UTC / Asia/Shanghai 时间工具。证据时间一律 UTC ISO-8601。"""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")


def utc_now() -> datetime:
    """返回带时区的当前 UTC 时间。"""
    return datetime.now(timezone.utc)


def to_utc_iso(dt: datetime) -> str:
    """把时间格式化为 UTC ISO-8601，后缀使用 Z。"""
    if dt.tzinfo is None:
        raise ValueError("datetime must be timezone-aware")
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def utc_filename_stamp(dt: datetime) -> str:
    """文件名用 UTC 戳，去掉冒号，例如 20261228T083000Z。"""
    if dt.tzinfo is None:
        raise ValueError("datetime must be timezone-aware")
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def parse_utc_iso(value: str) -> datetime:
    """解析 UTC ISO-8601 字符串。"""
    text = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return dt.astimezone(timezone.utc)


def shanghai_hhmm(dt: datetime) -> str:
    """返回 Asia/Shanghai 的 HH:MM，供调度时刻判断。"""
    return dt.astimezone(SHANGHAI).strftime("%H:%M")
