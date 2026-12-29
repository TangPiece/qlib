#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PIT effective_available_at 形式化实现（ChatGPT 本轮裁决公式）。

语义要点：
- effective_available_at = 研究截面可用时间（交易日收盘对齐），不是对官方发布时间的重新解释
- 原始 announcement_* / first_seen_at 字段禁止被本函数覆盖
- DATE_ONLY / TIMESTAMP_VERIFIED 均对齐到「第一个不早于 lower_bound 的交易日收盘」

交易日历：优先 Qlib D.calendar；不可用时退化为工作日近似并标记 calendar_source。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

# A 股常规收盘（不含特殊半日；半日标 UNVERIFIED / 需日历扩展）
CN_EXCHANGE_TZ = ZoneInfo("Asia/Shanghai")
CN_CLOSE_TIME = time(15, 0, 0)

# 官方时间质量枚举
QUALITY_TIMESTAMP_VERIFIED = "TIMESTAMP_VERIFIED"
QUALITY_DATE_ONLY = "DATE_ONLY"
QUALITY_UNVERIFIABLE = "UNVERIFIABLE"
QUALITY_ABSENT = "ABSENT"


@dataclass(frozen=True)
class PitComputeResult:
    """单次 effective_available_at 计算结果。"""

    effective_available_at: Optional[datetime]
    branch: str
    lower_bound: Optional[datetime]
    calendar_source: str
    notes: Tuple[str, ...]


def _as_aware_shanghai(dt: datetime) -> datetime:
    """将 datetime 规范为 Asia/Shanghai aware。"""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=CN_EXCHANGE_TZ)
    return dt.astimezone(CN_EXCHANGE_TZ)


def trading_day_close(d: date) -> datetime:
    """返回交易日 d 的规范收盘墙钟（上海时区）。"""
    return datetime.combine(d, CN_CLOSE_TIME, tzinfo=CN_EXCHANGE_TZ)


def load_qlib_trading_days(
    start: str = "2005-01-01",
    end: str = "2030-12-31",
) -> Tuple[List[date], str]:
    """
    加载交易日列表。

    返回 (days, calendar_source)。
    """
    try:
        import qlib  # type: ignore
        from qlib.constant import REG_CN  # type: ignore
        from qlib.data import D  # type: ignore
        from pathlib import Path

        # 未 init 时 D.calendar 不可用；用默认 cn_data 路径尝试
        provider = Path.home() / ".qlib" / "qlib_data" / "cn_data"
        if provider.exists():
            qlib.init(provider_uri=str(provider), region=REG_CN)
        cal = D.calendar(start_time=start, end_time=end, freq="day")
        days = [pd_ts_to_date(x) for x in cal]
        return days, "qlib.D.calendar"
    except Exception as e:  # noqa: BLE001
        # 无 Qlib 日历时：周一到周五近似（测试可注入显式日历）
        return [], f"UNAVAILABLE:{type(e).__name__}:{e}"


def pd_ts_to_date(x) -> date:
    """把 pandas/numpy 时间戳转为 date。"""
    if hasattr(x, "date") and not isinstance(x, date):
        try:
            return x.date()
        except Exception:
            pass
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    return datetime.fromisoformat(str(x)[:10]).date()


def weekday_fallback_calendar(start: date, end: date) -> List[date]:
    """工作日近似日历（仅 fallback；正式研究须用交易所日历）。"""
    out: List[date] = []
    cur = start
    while cur <= end:
        if cur.weekday() < 5:
            out.append(cur)
        cur += timedelta(days=1)
    return out


def next_trading_day(d: date, trading_days: Sequence[date]) -> Optional[date]:
    """返回严格晚于 d 的第一个交易日；若无则 None。"""
    for td in trading_days:
        if td > d:
            return td
    return None


def first_trading_close_not_before(
    lower_bound: datetime,
    trading_days: Sequence[date],
) -> Optional[datetime]:
    """
    形式化公共算子：

    first_trading_close_not_before(L) :=
      min { Close(T) | T 为交易日 且 Close(T) >= L }

    其中 Close(T) = 该交易日 15:00 Asia/Shanghai。
    """
    lb = _as_aware_shanghai(lower_bound)
    for td in trading_days:
        close_dt = trading_day_close(td)
        if close_dt >= lb:
            return close_dt
    return None


def compute_effective_available_at(
    *,
    official_time_quality: str,
    announcement_date: Optional[date],
    announcement_timestamp: Optional[datetime],
    first_seen_at: datetime,
    trading_days: Sequence[date],
    calendar_source: str,
    ingested_with_raw: bool = True,
) -> PitComputeResult:
    """
    按 ChatGPT 本轮公式计算 effective_available_at。

    DATE_ONLY:
      L = max(NextTradingClose(announcement_date), first_seen_at)
      effective_available_at = first_trading_close_not_before(L)

    TIMESTAMP_VERIFIED:
      L = max(announcement_timestamp, first_seen_at)
      effective_available_at = first_trading_close_not_before(L)

    UNVERIFIABLE / ABSENT:
      L = first_seen_at
      effective_available_at = first_trading_close_not_before(L)

    前置：无原文/未入库 → NULL（不可见）。
    """
    notes: List[str] = []
    if not ingested_with_raw:
        return PitComputeResult(
            effective_available_at=None,
            branch="NO_RAW_OR_NOT_INGESTED",
            lower_bound=None,
            calendar_source=calendar_source,
            notes=("effective_available_at=NULL when not INGESTED+OBSERVED_WITH_RAW",),
        )

    fs = _as_aware_shanghai(first_seen_at)

    if official_time_quality == QUALITY_TIMESTAMP_VERIFIED:
        if announcement_timestamp is None:
            return PitComputeResult(
                None,
                "TIMESTAMP_VERIFIED_MISSING_TS",
                None,
                calendar_source,
                ("TIMESTAMP_VERIFIED requires announcement_timestamp",),
            )
        off = _as_aware_shanghai(announcement_timestamp)
        # L = max(官方可信时间戳, first_seen_at)
        lower = max(off, fs)
        eaa = first_trading_close_not_before(lower, trading_days)
        notes.append("TIMESTAMP_VERIFIED: L=max(official_ts, first_seen_at); align to trading close")
        notes.append("effective_available_at is research as-of gate, not reinterpretation of official publish time")
        return PitComputeResult(eaa, QUALITY_TIMESTAMP_VERIFIED, lower, calendar_source, tuple(notes))

    if official_time_quality == QUALITY_DATE_ONLY:
        if announcement_date is None:
            return PitComputeResult(
                None,
                "DATE_ONLY_MISSING_DATE",
                None,
                calendar_source,
                ("DATE_ONLY requires announcement_date",),
            )
        nxt = next_trading_day(announcement_date, trading_days)
        if nxt is None:
            return PitComputeResult(
                None,
                "DATE_ONLY_NO_NEXT_TRADING_DAY",
                None,
                calendar_source,
                ("no next trading day after announcement_date in calendar",),
            )
        # NextTradingClose(announcement_date)：公告日之后下一交易日收盘
        next_close = trading_day_close(nxt)
        lower = max(next_close, fs)
        eaa = first_trading_close_not_before(lower, trading_days)
        notes.append("DATE_ONLY: forbid same-day close; L=max(NextTradingClose(D), first_seen_at)")
        notes.append("effective_available_at is research as-of gate, not reinterpretation of official date")
        return PitComputeResult(eaa, QUALITY_DATE_ONLY, lower, calendar_source, tuple(notes))

    # UNVERIFIABLE / ABSENT / 其他 → 仅观测下界，仍对齐收盘
    lower = fs
    eaa = first_trading_close_not_before(lower, trading_days)
    notes.append(f"{official_time_quality}: L=first_seen_at; align to trading close")
    return PitComputeResult(
        eaa,
        official_time_quality if official_time_quality in (QUALITY_UNVERIFIABLE, QUALITY_ABSENT) else "OTHER",
        lower,
        calendar_source,
        tuple(notes),
    )


def ensure_calendar(
    trading_days: Optional[Sequence[date]] = None,
    *,
    span_start: Optional[date] = None,
    span_end: Optional[date] = None,
) -> Tuple[List[date], str]:
    """获取可用交易日历；必要时工作日 fallback。"""
    if trading_days is not None and len(trading_days) > 0:
        return list(trading_days), "injected"
    days, src = load_qlib_trading_days()
    if days:
        return days, src
    # fallback
    s = span_start or date(2020, 1, 1)
    e = span_end or date(2026, 12, 31)
    return weekday_fallback_calendar(s, e), "weekday_fallback_UNVERIFIED_vs_exchange"
