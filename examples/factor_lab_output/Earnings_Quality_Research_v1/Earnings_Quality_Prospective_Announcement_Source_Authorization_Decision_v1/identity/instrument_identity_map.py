#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
主体身份映射（离线内存实现）。

对齐上游 INSTRUMENT_IDENTITY_MAPPING_DESIGN：append-only 代码映射、
resolve_identity、禁止不确定自动合并。不写生产库、不接因子计算。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Dict, List, Optional, Tuple
import uuid


class Exchange(str, Enum):
    SSE = "SSE"
    SZSE = "SZSE"
    BSE = "BSE"
    OTHER = "OTHER"


class ListingStatus(str, Enum):
    LISTED = "LISTED"
    DELISTED = "DELISTED"
    SUSPENDED = "SUSPENDED"
    RELISTED = "RELISTED"
    UNKNOWN = "UNKNOWN"


class ChangeReason(str, Enum):
    IPO = "IPO"
    CODE_CHANGE = "CODE_CHANGE"
    BOARD_TRANSFER = "BOARD_TRANSFER"
    DELIST = "DELIST"
    RELIST = "RELIST"
    OTHER = "OTHER"
    UNVERIFIED = "UNVERIFIED"


class Confidence(str, Enum):
    CONFIRMED = "CONFIRMED"
    UNVERIFIED = "UNVERIFIED"
    CONFLICT = "CONFLICT"


class ResolveFlag(str, Enum):
    OK = "OK"
    UNVERIFIED = "UNVERIFIED"
    CONFLICT = "CONFLICT"
    NOT_FOUND = "NOT_FOUND"


def _parse_date(value: date | str) -> date:
    """将 date 或 YYYY-MM-DD 转为 date。"""
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


@dataclass
class InstrumentIdentity:
    """法律/上市主体主表行。"""

    instrument_identity_id: str
    display_name: Optional[str] = None
    lei_or_org_id: Optional[str] = None
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    notes: Optional[str] = None
    schema_version: str = "instrument_identity_v1"


@dataclass
class InstrumentCodeMapRow:
    """代码映射行（append-only；关闭区间靠 valid_to，不物理改历史事件）。"""

    map_id: str
    instrument_identity_id: str
    instrument: str
    exchange: Exchange
    valid_from: date
    valid_to: Optional[date] = None
    listing_status: ListingStatus = ListingStatus.LISTED
    change_reason: ChangeReason = ChangeReason.UNVERIFIED
    evidence_event_id: Optional[str] = None
    evidence_url: Optional[str] = None
    evidence_hash: Optional[str] = None
    recorded_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    confidence: Confidence = Confidence.UNVERIFIED


@dataclass
class ResolveResult:
    """resolve_identity 返回值。"""

    instrument_identity_id: Optional[str]
    flag: ResolveFlag
    matched_map_ids: List[str] = field(default_factory=list)
    notes: Tuple[str, ...] = ()


class InstrumentIdentityStore:
    """
    内存身份映射仓库（离线测试/设计验证用）。

    禁止：自动合并不确定主体；改写历史 announcement.instrument。
    """

    def __init__(self) -> None:
        self.identities: Dict[str, InstrumentIdentity] = {}
        self.code_maps: List[InstrumentCodeMapRow] = []
        self.conflicts: List[Dict] = []

    @staticmethod
    def new_id(prefix: str = "iid") -> str:
        """生成稳定可读的 surrogate key（非生产 ULID 强制）。"""
        return f"{prefix}_{uuid.uuid4().hex[:16]}"

    def create_identity(
        self,
        display_name: Optional[str] = None,
        lei_or_org_id: Optional[str] = None,
        notes: Optional[str] = None,
        identity_id: Optional[str] = None,
    ) -> InstrumentIdentity:
        """首次入库某主体。"""
        iid = identity_id or self.new_id("iid")
        row = InstrumentIdentity(
            instrument_identity_id=iid,
            display_name=display_name,
            lei_or_org_id=lei_or_org_id,
            notes=notes,
        )
        self.identities[iid] = row
        return row

    def _intervals_overlap(
        self,
        a_from: date,
        a_to: Optional[date],
        b_from: date,
        b_to: Optional[date],
    ) -> bool:
        """判断两段 [from, to]（to=None 视为 +inf）是否重叠。"""
        a_end = a_to or date.max
        b_end = b_to or date.max
        return a_from <= b_end and b_from <= a_end

    def add_code_map(self, row: InstrumentCodeMapRow) -> InstrumentCodeMapRow:
        """
        追加映射行；若同 instrument 区间重叠且指向不同 identity → CONFLICT。
        不删除旧行。
        """
        for existing in self.code_maps:
            if existing.instrument != row.instrument:
                continue
            if not self._intervals_overlap(
                existing.valid_from,
                existing.valid_to,
                row.valid_from,
                row.valid_to,
            ):
                continue
            if existing.instrument_identity_id != row.instrument_identity_id:
                # 冲突：标记双方，禁止当作已解析身份
                existing.confidence = Confidence.CONFLICT
                row.confidence = Confidence.CONFLICT
                self.conflicts.append(
                    {
                        "instruments": [row.instrument],
                        "candidate_identity_ids": [
                            existing.instrument_identity_id,
                            row.instrument_identity_id,
                        ],
                        "status": "OPEN",
                        "map_ids": [existing.map_id, row.map_id],
                    }
                )
        self.code_maps.append(row)
        return row

    def register_ipo(
        self,
        instrument: str,
        exchange: Exchange,
        valid_from: date | str,
        display_name: Optional[str] = None,
        confidence: Confidence = Confidence.CONFIRMED,
    ) -> Tuple[InstrumentIdentity, InstrumentCodeMapRow]:
        """IPO：新建 identity + 首条代码映射。"""
        identity = self.create_identity(display_name=display_name)
        row = InstrumentCodeMapRow(
            map_id=self.new_id("map"),
            instrument_identity_id=identity.instrument_identity_id,
            instrument=instrument,
            exchange=exchange,
            valid_from=_parse_date(valid_from),
            listing_status=ListingStatus.LISTED,
            change_reason=ChangeReason.IPO,
            confidence=confidence,
        )
        self.add_code_map(row)
        return identity, row

    def apply_code_change(
        self,
        old_instrument: str,
        new_instrument: str,
        exchange: Exchange,
        change_date: date | str,
        evidence_event_id: Optional[str] = None,
        confidence: Confidence = Confidence.CONFIRMED,
        reason: ChangeReason = ChangeReason.CODE_CHANGE,
    ) -> InstrumentCodeMapRow:
        """
        代码变更：关闭旧码 valid_to，新码挂同一 identity。
        要求旧码在变更日可唯一解析；否则抛错（禁止盲合并）。
        """
        d = _parse_date(change_date)
        resolved = self.resolve_identity(old_instrument, d)
        if resolved.instrument_identity_id is None or resolved.flag != ResolveFlag.OK:
            raise ValueError(
                f"cannot apply code change: resolve({old_instrument}@{d})={resolved}"
            )
        # 关闭旧映射：追加关闭语义——将开放行写上 valid_to=变更日前一日
        # 为保持 append-only，这里允许就地填 valid_to（设计上等价于关闭区间，不改 instrument 字符串）
        day_before = date.fromordinal(d.toordinal() - 1)
        for row in self.code_maps:
            if (
                row.instrument == old_instrument
                and row.instrument_identity_id == resolved.instrument_identity_id
                and row.valid_to is None
                and row.valid_from <= d
            ):
                row.valid_to = day_before
        new_row = InstrumentCodeMapRow(
            map_id=self.new_id("map"),
            instrument_identity_id=resolved.instrument_identity_id,
            instrument=new_instrument,
            exchange=exchange,
            valid_from=d,
            listing_status=ListingStatus.LISTED,
            change_reason=reason,
            evidence_event_id=evidence_event_id,
            confidence=confidence,
        )
        self.add_code_map(new_row)
        return new_row

    def apply_delist(
        self,
        instrument: str,
        delist_date: date | str,
        confidence: Confidence = Confidence.CONFIRMED,
    ) -> InstrumentCodeMapRow:
        """退市：保留代码行，listing_status=DELISTED，关闭 valid_to。"""
        d = _parse_date(delist_date)
        resolved = self.resolve_identity(instrument, d)
        if resolved.instrument_identity_id is None:
            raise ValueError(f"delist requires resolvable identity for {instrument}")
        for row in self.code_maps:
            if (
                row.instrument == instrument
                and row.instrument_identity_id == resolved.instrument_identity_id
                and row.valid_to is None
            ):
                row.valid_to = d
                row.listing_status = ListingStatus.DELISTED
                row.change_reason = ChangeReason.DELIST
                row.confidence = confidence
                return row
        # 无开放行则追加一条已关闭的退市记录
        row = InstrumentCodeMapRow(
            map_id=self.new_id("map"),
            instrument_identity_id=resolved.instrument_identity_id,
            instrument=instrument,
            exchange=Exchange.OTHER,
            valid_from=d,
            valid_to=d,
            listing_status=ListingStatus.DELISTED,
            change_reason=ChangeReason.DELIST,
            confidence=confidence,
        )
        self.add_code_map(row)
        return row

    def apply_relist(
        self,
        new_instrument: str,
        exchange: Exchange,
        relist_date: date | str,
        prior_identity_id: Optional[str] = None,
        same_entity_confirmed: bool = False,
        display_name: Optional[str] = None,
    ) -> Tuple[InstrumentIdentity, InstrumentCodeMapRow, ResolveFlag]:
        """
        重新上市：仅当 same_entity_confirmed 才挂回 prior identity；
        否则新建 identity（禁止自动合并财务修订链）。
        """
        d = _parse_date(relist_date)
        if same_entity_confirmed and prior_identity_id:
            if prior_identity_id not in self.identities:
                raise ValueError("prior_identity_id unknown")
            identity = self.identities[prior_identity_id]
            flag = ResolveFlag.OK
        else:
            identity = self.create_identity(display_name=display_name)
            flag = ResolveFlag.UNVERIFIED
        row = InstrumentCodeMapRow(
            map_id=self.new_id("map"),
            instrument_identity_id=identity.instrument_identity_id,
            instrument=new_instrument,
            exchange=exchange,
            valid_from=d,
            listing_status=ListingStatus.RELISTED,
            change_reason=ChangeReason.RELIST,
            confidence=(
                Confidence.CONFIRMED if same_entity_confirmed else Confidence.UNVERIFIED
            ),
        )
        self.add_code_map(row)
        return identity, row, flag

    def resolve_identity(
        self, instrument: str, asof_date: date | str
    ) -> ResolveResult:
        """
        按 asof 解析 instrument → identity。

        规则：匹配 valid_from<=asof<=coalesce(valid_to,+inf)；
        唯一且非 CONFLICT → OK；否则 UNVERIFIED/CONFLICT/NOT_FOUND。
        """
        asof = _parse_date(asof_date)
        matched: List[InstrumentCodeMapRow] = []
        for row in self.code_maps:
            if row.instrument != instrument:
                continue
            end = row.valid_to or date.max
            if row.valid_from <= asof <= end:
                matched.append(row)
        if not matched:
            return ResolveResult(None, ResolveFlag.NOT_FOUND, [], ("no map row",))
        if any(m.confidence == Confidence.CONFLICT for m in matched):
            return ResolveResult(
                None,
                ResolveFlag.CONFLICT,
                [m.map_id for m in matched],
                ("conflict confidence on matched rows",),
            )
        ids = {m.instrument_identity_id for m in matched}
        if len(ids) > 1:
            return ResolveResult(
                None,
                ResolveFlag.CONFLICT,
                [m.map_id for m in matched],
                ("multiple identities for same instrument/asof",),
            )
        only = matched[0]
        if only.confidence == Confidence.UNVERIFIED:
            return ResolveResult(
                only.instrument_identity_id,
                ResolveFlag.UNVERIFIED,
                [m.map_id for m in matched],
                ("map confidence UNVERIFIED",),
            )
        return ResolveResult(
            only.instrument_identity_id,
            ResolveFlag.OK,
            [m.map_id for m in matched],
            (),
        )
