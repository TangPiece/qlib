#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PIT effective_available_at 边界用例测试（dry-run / 可执行单元）。

覆盖：非交易日、收盘后、盘中观察、补采晚于公告日、DATE_ONLY 禁止当日收盘、
TIMESTAMP_VERIFIED 对齐收盘等。

不写入生产账本；不修改 Spec / Materialization / available_time。
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List

from pit_effective_available_at import (
    QUALITY_DATE_ONLY,
    QUALITY_TIMESTAMP_VERIFIED,
    QUALITY_UNVERIFIABLE,
    CN_EXCHANGE_TZ,
    compute_effective_available_at,
    ensure_calendar,
    trading_day_close,
)

OUT_DIR = Path(__file__).resolve().parent
EVIDENCE_DIR = OUT_DIR / "evidence"
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)


def _dt(y: int, m: int, d: int, hh: int, mm: int = 0, ss: int = 0) -> datetime:
    """构造上海时区墙钟。"""
    return datetime(y, m, d, hh, mm, ss, tzinfo=CN_EXCHANGE_TZ)


def build_mini_calendar() -> List[date]:
    """
    注入迷你交易日历（含周末缺口），保证测试可复现、不依赖运行日。

    2024-03-08(五), 11(一), 12(二), 13(三), 14(四), 15(五), 18(一), 19(二)
    （09–10 为周末非交易日）
    """
    return [
        date(2024, 3, 8),
        date(2024, 3, 11),
        date(2024, 3, 12),
        date(2024, 3, 13),
        date(2024, 3, 14),
        date(2024, 3, 15),
        date(2024, 3, 18),
        date(2024, 3, 19),
    ]


def run_cases() -> Dict[str, Any]:
    """执行全部边界用例并返回结构化结果。"""
    cal = build_mini_calendar()
    cases: List[Dict[str, Any]] = []

    def add(name: str, expected_eaa: datetime | None, **kwargs) -> None:
        """运行单用例并对照期望。"""
        result = compute_effective_available_at(trading_days=cal, calendar_source="injected_mini", **kwargs)
        got = result.effective_available_at
        ok = got == expected_eaa
        cases.append(
            {
                "name": name,
                "pass": ok,
                "expected_effective_available_at": expected_eaa.isoformat() if expected_eaa else None,
                "got_effective_available_at": got.isoformat() if got else None,
                "branch": result.branch,
                "lower_bound": result.lower_bound.isoformat() if result.lower_bound else None,
                "notes": list(result.notes),
                "inputs": {
                    "official_time_quality": kwargs.get("official_time_quality"),
                    "announcement_date": str(kwargs.get("announcement_date")),
                    "announcement_timestamp": (
                        kwargs["announcement_timestamp"].isoformat()
                        if kwargs.get("announcement_timestamp")
                        else None
                    ),
                    "first_seen_at": kwargs["first_seen_at"].isoformat(),
                    "ingested_with_raw": kwargs.get("ingested_with_raw", True),
                },
            }
        )

    # 1) DATE_ONLY：公告日为交易日，同日盘中已观察 → 不可用当日收盘，应对齐下一交易日收盘
    # D=2024-03-12, NextTradingClose=2024-03-13 15:00; fs=03-12 10:00 → L=03-13 15:00 → eaa=03-13 15:00
    add(
        "DATE_ONLY_intraday_same_day_observe_forbid_same_day_close",
        trading_day_close(date(2024, 3, 13)),
        official_time_quality=QUALITY_DATE_ONLY,
        announcement_date=date(2024, 3, 12),
        announcement_timestamp=None,
        first_seen_at=_dt(2024, 3, 12, 10, 0),
    )

    # 2) DATE_ONLY：公告日为周五，周末观察 → NextTradingClose=周一收盘；fs 在周六
    # D=2024-03-08(五), Next=03-11 15:00; fs=03-09 12:00 → L=max → 03-11 15:00 → eaa=03-11 15:00
    add(
        "DATE_ONLY_announce_friday_observe_saturday_non_trading",
        trading_day_close(date(2024, 3, 11)),
        official_time_quality=QUALITY_DATE_ONLY,
        announcement_date=date(2024, 3, 8),
        announcement_timestamp=None,
        first_seen_at=_dt(2024, 3, 9, 12, 0),
    )

    # 3) DATE_ONLY：补采远晚于公告日 → 由 first_seen 主导
    # D=2024-03-08, NextClose=03-11 15:00; fs=03-15 16:30 → L=03-15 16:30 → eaa=03-18 15:00
    add(
        "DATE_ONLY_late_backfill_after_announce",
        trading_day_close(date(2024, 3, 18)),
        official_time_quality=QUALITY_DATE_ONLY,
        announcement_date=date(2024, 3, 8),
        announcement_timestamp=None,
        first_seen_at=_dt(2024, 3, 15, 16, 30),
    )

    # 4) DATE_ONLY：收盘后同日观察 → 仍禁止当日收盘
    # D=03-12, NextClose=03-13 15:00; fs=03-12 16:00 → L=03-13 15:00 → eaa=03-13 15:00
    add(
        "DATE_ONLY_after_close_same_day_still_next_close",
        trading_day_close(date(2024, 3, 13)),
        official_time_quality=QUALITY_DATE_ONLY,
        announcement_date=date(2024, 3, 12),
        announcement_timestamp=None,
        first_seen_at=_dt(2024, 3, 12, 16, 0),
    )

    # 5) TIMESTAMP_VERIFIED：盘中官方时间 + 盘中观察 → 对齐当日收盘（若 L<=当日收盘）
    # off=03-12 10:05, fs=03-12 10:10 → L=10:10 → eaa=03-12 15:00
    add(
        "TIMESTAMP_VERIFIED_intraday_align_same_day_close",
        trading_day_close(date(2024, 3, 12)),
        official_time_quality=QUALITY_TIMESTAMP_VERIFIED,
        announcement_date=date(2024, 3, 12),
        announcement_timestamp=_dt(2024, 3, 12, 10, 5),
        first_seen_at=_dt(2024, 3, 12, 10, 10),
    )

    # 6) TIMESTAMP_VERIFIED：收盘后官方时间 → 对齐下一交易日收盘
    # off=03-12 16:00, fs=03-12 16:05 → L=16:05 → eaa=03-13 15:00
    add(
        "TIMESTAMP_VERIFIED_after_close_align_next_trading_close",
        trading_day_close(date(2024, 3, 13)),
        official_time_quality=QUALITY_TIMESTAMP_VERIFIED,
        announcement_date=date(2024, 3, 12),
        announcement_timestamp=_dt(2024, 3, 12, 16, 0),
        first_seen_at=_dt(2024, 3, 12, 16, 5),
    )

    # 7) TIMESTAMP_VERIFIED：补采晚于官方时间 → max(off, fs)=fs，收盘后对齐下一交易日
    # off=03-08 09:00, fs=03-14 16:00 → L=03-14 16:00 → eaa=03-15 15:00
    add(
        "TIMESTAMP_VERIFIED_late_observe_dominates",
        trading_day_close(date(2024, 3, 15)),
        official_time_quality=QUALITY_TIMESTAMP_VERIFIED,
        announcement_date=date(2024, 3, 8),
        announcement_timestamp=_dt(2024, 3, 8, 9, 0),
        first_seen_at=_dt(2024, 3, 14, 16, 0),
    )

    # 8) TIMESTAMP_VERIFIED：非交易日观察 → 对齐随后交易日收盘
    # off=03-09 10:00(六), fs=03-09 10:30 → L=10:30 → eaa=03-11 15:00
    add(
        "TIMESTAMP_VERIFIED_observe_on_weekend",
        trading_day_close(date(2024, 3, 11)),
        official_time_quality=QUALITY_TIMESTAMP_VERIFIED,
        announcement_date=date(2024, 3, 9),
        announcement_timestamp=_dt(2024, 3, 9, 10, 0),
        first_seen_at=_dt(2024, 3, 9, 10, 30),
    )

    # 9) UNVERIFIABLE：仅 first_seen，盘中 → 当日收盘
    add(
        "UNVERIFIABLE_intraday_align_close",
        trading_day_close(date(2024, 3, 12)),
        official_time_quality=QUALITY_UNVERIFIABLE,
        announcement_date=None,
        announcement_timestamp=None,
        first_seen_at=_dt(2024, 3, 12, 11, 0),
    )

    # 10) 无原文 → NULL
    add(
        "NO_RAW_returns_null",
        None,
        official_time_quality=QUALITY_DATE_ONLY,
        announcement_date=date(2024, 3, 12),
        announcement_timestamp=None,
        first_seen_at=_dt(2024, 3, 12, 10, 0),
        ingested_with_raw=False,
    )

    # 额外：用 Qlib 日历做一次烟雾（不计入硬失败，若不可用则 SKIP）
    qlib_smoke: Dict[str, Any]
    days, src = ensure_calendar(span_start=date(2024, 3, 1), span_end=date(2024, 3, 31))
    if src.startswith("qlib"):
        r = compute_effective_available_at(
            official_time_quality=QUALITY_DATE_ONLY,
            announcement_date=date(2024, 3, 12),
            announcement_timestamp=None,
            first_seen_at=_dt(2024, 3, 12, 10, 0),
            trading_days=days,
            calendar_source=src,
        )
        qlib_smoke = {
            "status": "RAN",
            "calendar_source": src,
            "n_days_loaded": len(days),
            "effective_available_at": r.effective_available_at.isoformat() if r.effective_available_at else None,
            "branch": r.branch,
        }
    else:
        qlib_smoke = {"status": "SKIP_OR_FALLBACK", "calendar_source": src, "n_days_loaded": len(days)}

    n_pass = sum(1 for c in cases if c["pass"])
    n_fail = sum(1 for c in cases if not c["pass"])
    return {
        "package": "Earnings_Quality_Prospective_Announcement_Source_Identity_Readiness_v1",
        "test_suite": "pit_effective_available_at_boundary",
        "calendar_injected": [d.isoformat() for d in cal],
        "n_cases": len(cases),
        "n_pass": n_pass,
        "n_fail": n_fail,
        "all_passed": n_fail == 0,
        "cases": cases,
        "qlib_calendar_smoke": qlib_smoke,
        "production_collection_authorized": False,
        "shadow_collection_authorized": False,
    }


def main() -> int:
    """运行边界测试并落盘。"""
    report = run_cases()
    out = EVIDENCE_DIR / "pit_boundary_test_results.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("n_cases", "n_pass", "n_fail", "all_passed", "qlib_calendar_smoke")}, ensure_ascii=False, indent=2))
    print(f"wrote={out}")
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
