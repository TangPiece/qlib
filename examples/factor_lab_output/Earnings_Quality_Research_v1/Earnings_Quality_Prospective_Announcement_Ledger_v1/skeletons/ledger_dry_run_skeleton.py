#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
前瞻公告账本 — dry-run 接口骨架（不得写入生产账本）。

用途：演示时间语义分离、修订链接与 hash 校验的纯函数形状。
默认 mode=DRY_RUN；production_collection_authorized=false 时拒绝生产写入。
本文件不执行网络采集、不落盘生产数据。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Optional


class OfficialTimeQuality(str, Enum):
    """官方时间可验证性标签（禁止日期冒充时间戳）。"""

    TIMESTAMP_VERIFIED = "TIMESTAMP_VERIFIED"
    DATE_ONLY = "DATE_ONLY"
    UNVERIFIABLE = "UNVERIFIABLE"
    ABSENT = "ABSENT"


class IngestionStatus(str, Enum):
    PENDING = "PENDING"
    INGESTED = "INGESTED"
    DUPLICATE = "DUPLICATE"
    CONFLICT = "CONFLICT"
    FAILED = "FAILED"
    QUARANTINED = "QUARANTINED"


@dataclass
class AnnouncementEventDraft:
    """候选事件草稿：五类时间分列，禁止混成 available_time。"""

    instrument: str
    report_period: date
    announcement_type: str
    source: str
    announcement_date: Optional[date]
    announcement_timestamp: Optional[datetime]
    first_seen_at: datetime
    captured_at: datetime
    source_document_id: str
    document_hash: str
    revision_of: Optional[str]
    ingestion_status: IngestionStatus
    official_time_quality: OfficialTimeQuality
    raw_bytes: bytes = field(repr=False, default=b"")


def sha256_hex(data: bytes) -> str:
    """计算原始文档 SHA256（小写 hex）。"""
    return hashlib.sha256(data).hexdigest()


def assert_time_semantics(draft: AnnouncementEventDraft) -> None:
    """
    护栏：日期级不得冒充时间戳级；报告期/入库时间不得充当官方首发。
    违规即抛错，供单元测试 T-TS-* 使用。
    """
    if draft.official_time_quality == OfficialTimeQuality.DATE_ONLY:
        if draft.announcement_timestamp is not None:
            raise ValueError("DATE_ONLY 禁止填写 announcement_timestamp")
    if draft.official_time_quality == OfficialTimeQuality.UNVERIFIABLE:
        # 不可验证时允许官方字段为空，禁止假装 VERIFIED
        pass
    if draft.announcement_timestamp is not None:
        if draft.announcement_timestamp.tzinfo is None:
            raise ValueError("announcement_timestamp 必须带时区")
    if draft.first_seen_at.tzinfo is None or draft.captured_at.tzinfo is None:
        raise ValueError("first_seen_at / captured_at 必须带时区")
    # 禁止用报告期推断首见
    if draft.first_seen_at.date() == draft.report_period and draft.announcement_date is None:
        # 仅作可疑提示场景的钩子；严格产品规则在采集器中配置
        pass


def verify_document_hash(draft: AnnouncementEventDraft) -> None:
    """event.document_hash 必须等于 raw_bytes 的 SHA256。"""
    if not draft.raw_bytes:
        raise ValueError("INGESTED/校验路径需要原始字节")
    digest = sha256_hex(draft.raw_bytes)
    if digest != draft.document_hash:
        raise ValueError("HASH_MISMATCH")


def revision_first_seen_ok(prior_first_seen: datetime, new_first_seen: datetime) -> bool:
    """修订链 first_seen_at 必须单调不减。"""
    return new_first_seen >= prior_first_seen


def pit_visible(
    first_seen_at: datetime,
    kt: datetime,
    status: IngestionStatus,
    has_raw: bool,
    observation_with_raw: bool,
) -> bool:
    """前瞻可见谓词（与 PIT_PROTOCOL 一致的最小实现）。"""
    if status != IngestionStatus.INGESTED:
        return False
    if not (has_raw and observation_with_raw):
        return False
    return first_seen_at <= kt


class LedgerWriterGuard:
    """写入闸门：未授权生产时只允许 DRY_RUN。"""

    def __init__(self, production_collection_authorized: bool = False) -> None:
        self.production_collection_authorized = production_collection_authorized

    def write(self, mode: str, draft: AnnouncementEventDraft) -> str:
        """
        mode=DRY_RUN → 返回校验通过说明，不落盘。
        mode=PRODUCTION → 仅当授权为 true；本仓库默认拒绝。
        """
        assert_time_semantics(draft)
        if draft.raw_bytes:
            verify_document_hash(draft)
        if mode == "PRODUCTION":
            if not self.production_collection_authorized:
                raise PermissionError("AUTH_PRODUCTION_DENIED: production_collection_authorized=false")
            raise RuntimeError("生产写入未在本设计包实现")
        if mode != "DRY_RUN":
            raise ValueError(f"未知 mode={mode}")
        return "DRY_RUN_OK"


def _self_check() -> None:
    """本地自检：不访问网络、不写生产。"""
    raw = b"%PDF-fake-announcement-for-dry-run"
    now = datetime.now(timezone.utc)
    draft = AnnouncementEventDraft(
        instrument="SH600000",
        report_period=date(2026, 3, 31),
        announcement_type="PERIODIC_REPORT",
        source="CNINFO",
        announcement_date=date(2026, 4, 20),
        announcement_timestamp=None,  # DATE_ONLY：禁止伪造墙钟
        first_seen_at=now,
        captured_at=now,
        source_document_id="doc_demo_1",
        document_hash=sha256_hex(raw),
        revision_of=None,
        ingestion_status=IngestionStatus.INGESTED,
        official_time_quality=OfficialTimeQuality.DATE_ONLY,
        raw_bytes=raw,
    )
    guard = LedgerWriterGuard(production_collection_authorized=False)
    assert guard.write("DRY_RUN", draft) == "DRY_RUN_OK"
    try:
        guard.write("PRODUCTION", draft)
        raise AssertionError("应拒绝生产写入")
    except PermissionError:
        pass
    assert pit_visible(now, now, IngestionStatus.INGESTED, True, True)
    print("ledger_dry_run_skeleton self_check OK")


if __name__ == "__main__":
    _self_check()
