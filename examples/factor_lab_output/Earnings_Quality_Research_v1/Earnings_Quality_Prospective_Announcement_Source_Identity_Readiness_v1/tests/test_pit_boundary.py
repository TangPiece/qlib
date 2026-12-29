#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pytest/unittest 入口：委托 run_pit_boundary_tests（不写生产账本）。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

# 包根加入 path，便于直接 python -m / pytest
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from run_pit_boundary_tests import run_cases  # noqa: E402


class TestPitBoundary(unittest.TestCase):
    """边界用例全部 PASS 才视为套件通过。"""

    def test_all_boundary_cases_pass(self) -> None:
        report = run_cases()
        failed = [c["name"] for c in report["cases"] if not c["pass"]]
        self.assertTrue(report["all_passed"], msg=f"failed={failed}")


if __name__ == "__main__":
    unittest.main()
