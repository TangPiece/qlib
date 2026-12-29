#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
主体身份映射离线单元测试。

不连接生产库；不计算因子；不写公告账本。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

# 允许从包输出根目录导入 identity/
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from identity.instrument_identity_map import (
    ChangeReason,
    Confidence,
    Exchange,
    InstrumentCodeMapRow,
    InstrumentIdentityStore,
    ResolveFlag,
)


class TestInstrumentIdentityOffline(unittest.TestCase):
    """覆盖 IPO / 代码变更 / 退市 / 再上市 / 冲突 / resolve。"""

    def test_ipo_resolve_ok(self) -> None:
        """IPO 后 asof 落在有效区间应 OK。"""
        store = InstrumentIdentityStore()
        identity, _ = store.register_ipo(
            "SH600000", Exchange.SSE, "2005-04-08", display_name="浦发银行"
        )
        r = store.resolve_identity("SH600000", "2020-06-01")
        self.assertEqual(r.flag, ResolveFlag.OK)
        self.assertEqual(r.instrument_identity_id, identity.instrument_identity_id)

    def test_resolve_before_listing_not_found(self) -> None:
        """上市日前解析应 NOT_FOUND。"""
        store = InstrumentIdentityStore()
        store.register_ipo("SH600000", Exchange.SSE, "2005-04-08")
        r = store.resolve_identity("SH600000", "2005-04-07")
        self.assertEqual(r.flag, ResolveFlag.NOT_FOUND)
        self.assertIsNone(r.instrument_identity_id)

    def test_code_change_keeps_same_identity(self) -> None:
        """代码变更后新旧码挂同一 identity；旧码在关闭后不可解析。"""
        store = InstrumentIdentityStore()
        identity, _ = store.register_ipo("SZ000001", Exchange.SZSE, "2010-01-01")
        store.apply_code_change(
            "SZ000001",
            "SZ001001",
            Exchange.SZSE,
            "2015-06-01",
            evidence_event_id="evt_demo_1",
            reason=ChangeReason.CODE_CHANGE,
        )
        before = store.resolve_identity("SZ000001", "2015-05-31")
        after_old = store.resolve_identity("SZ000001", "2015-06-01")
        after_new = store.resolve_identity("SZ001001", "2015-06-01")
        self.assertEqual(before.flag, ResolveFlag.OK)
        self.assertEqual(before.instrument_identity_id, identity.instrument_identity_id)
        self.assertEqual(after_old.flag, ResolveFlag.NOT_FOUND)
        self.assertEqual(after_new.flag, ResolveFlag.OK)
        self.assertEqual(after_new.instrument_identity_id, identity.instrument_identity_id)

    def test_delist_preserves_identity(self) -> None:
        """退市关闭区间后，退市日仍可解析；之后 NOT_FOUND；identity 仍在库。"""
        store = InstrumentIdentityStore()
        identity, _ = store.register_ipo("SH600001", Exchange.SSE, "2005-01-01")
        store.apply_delist("SH600001", "2009-12-28")
        on_day = store.resolve_identity("SH600001", "2009-12-28")
        after = store.resolve_identity("SH600001", "2009-12-29")
        self.assertEqual(on_day.flag, ResolveFlag.OK)
        self.assertEqual(on_day.instrument_identity_id, identity.instrument_identity_id)
        self.assertEqual(after.flag, ResolveFlag.NOT_FOUND)
        self.assertIn(identity.instrument_identity_id, store.identities)

    def test_relist_without_confirmation_creates_new_identity(self) -> None:
        """再上市未确认同一主体 → 新 identity，禁止自动合并。"""
        store = InstrumentIdentityStore()
        old, _ = store.register_ipo("SH600999", Exchange.SSE, "2008-01-01")
        store.apply_delist("SH600999", "2012-01-01")
        new_id, _, flag = store.apply_relist(
            "SH601999",
            Exchange.SSE,
            "2018-01-01",
            prior_identity_id=old.instrument_identity_id,
            same_entity_confirmed=False,
        )
        self.assertEqual(flag, ResolveFlag.UNVERIFIED)
        self.assertNotEqual(new_id.instrument_identity_id, old.instrument_identity_id)
        r = store.resolve_identity("SH601999", "2019-01-01")
        self.assertEqual(r.flag, ResolveFlag.UNVERIFIED)
        self.assertEqual(r.instrument_identity_id, new_id.instrument_identity_id)

    def test_relist_with_confirmation_reuses_identity(self) -> None:
        """再上市经确认同一主体 → 挂回原 identity。"""
        store = InstrumentIdentityStore()
        old, _ = store.register_ipo("BJ830001", Exchange.BSE, "2021-11-15")
        store.apply_delist("BJ830001", "2023-01-01")
        new_id, _, flag = store.apply_relist(
            "BJ830002",
            Exchange.BSE,
            "2024-06-01",
            prior_identity_id=old.instrument_identity_id,
            same_entity_confirmed=True,
        )
        self.assertEqual(flag, ResolveFlag.OK)
        self.assertEqual(new_id.instrument_identity_id, old.instrument_identity_id)

    def test_overlapping_maps_mark_conflict(self) -> None:
        """同码重叠区间映射到不同 identity → CONFLICT，resolve 不得 OK。"""
        store = InstrumentIdentityStore()
        a = store.create_identity(display_name="A")
        b = store.create_identity(display_name="B")
        store.add_code_map(
            InstrumentCodeMapRow(
                map_id=store.new_id("map"),
                instrument_identity_id=a.instrument_identity_id,
                instrument="SH600123",
                exchange=Exchange.SSE,
                valid_from=_d("2010-01-01"),
                confidence=Confidence.CONFIRMED,
            )
        )
        store.add_code_map(
            InstrumentCodeMapRow(
                map_id=store.new_id("map"),
                instrument_identity_id=b.instrument_identity_id,
                instrument="SH600123",
                exchange=Exchange.SSE,
                valid_from=_d("2012-01-01"),
                confidence=Confidence.CONFIRMED,
            )
        )
        r = store.resolve_identity("SH600123", "2015-01-01")
        self.assertEqual(r.flag, ResolveFlag.CONFLICT)
        self.assertIsNone(r.instrument_identity_id)
        self.assertTrue(len(store.conflicts) >= 1)

    def test_unverified_orgid_seed_not_auto_confirmed(self) -> None:
        """CNINFO orgId 类线索仅作 UNVERIFIED 种子，不得当最终 CONFIRMED。"""
        store = InstrumentIdentityStore()
        identity = store.create_identity(lei_or_org_id="org_seed_demo", notes="cninfo orgId seed")
        store.add_code_map(
            InstrumentCodeMapRow(
                map_id=store.new_id("map"),
                instrument_identity_id=identity.instrument_identity_id,
                instrument="SZ000002",
                exchange=Exchange.SZSE,
                valid_from=_d("2010-01-01"),
                confidence=Confidence.UNVERIFIED,
                change_reason=ChangeReason.UNVERIFIED,
            )
        )
        r = store.resolve_identity("SZ000002", "2020-01-01")
        self.assertEqual(r.flag, ResolveFlag.UNVERIFIED)
        self.assertEqual(r.instrument_identity_id, identity.instrument_identity_id)

    def test_code_change_requires_resolvable_old(self) -> None:
        """旧码无法解析时禁止盲合并。"""
        store = InstrumentIdentityStore()
        with self.assertRaises(ValueError):
            store.apply_code_change(
                "SH699999", "SH699998", Exchange.SSE, "2020-01-01"
            )


def _d(s: str):
    """测试辅助：解析日期。"""
    from datetime import date

    return date.fromisoformat(s)


if __name__ == "__main__":
    unittest.main()
