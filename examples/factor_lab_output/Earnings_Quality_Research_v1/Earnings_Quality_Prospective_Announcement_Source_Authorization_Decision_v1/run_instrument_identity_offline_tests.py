#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
运行主体身份映射离线单元测试，并落盘 JSON 结果。

不写生产账本；不接因子/IC/回测。
"""

from __future__ import annotations

import json
import sys
import unittest
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
EVIDENCE_DIR = OUT_DIR / "evidence"
TEST_MOD = "tests.test_instrument_identity_offline"


def main() -> int:
    """发现并执行离线测试，写 evidence/instrument_identity_offline_test_results.json。"""
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    if str(OUT_DIR) not in sys.path:
        sys.path.insert(0, str(OUT_DIR))

    loader = unittest.TestLoader()
    suite = loader.loadTestsFromName(TEST_MOD)
    stream = StringIO()
    runner = unittest.TextTestRunner(stream=stream, verbosity=2)
    result = runner.run(suite)

    cases = []
    # TextTestRunner 不直接给逐用例结构化结果；从 result 汇总
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "package": "Earnings_Quality_Prospective_Announcement_Source_Authorization_Decision_v1",
        "test_module": TEST_MOD,
        "n_tests_run": result.testsRun,
        "n_failures": len(result.failures),
        "n_errors": len(result.errors),
        "n_skipped": len(result.skipped) if hasattr(result, "skipped") else 0,
        "was_successful": result.wasSuccessful(),
        "failures": [
            {"test": str(t), "detail": d[:2000]} for t, d in result.failures
        ],
        "errors": [{"test": str(t), "detail": d[:2000]} for t, d in result.errors],
        "runner_output": stream.getvalue(),
        "constraints": {
            "production_ledger_write": False,
            "factor_calculation": False,
            "shadow_collection": False,
            "offline_only": True,
        },
        "cases_note": cases,
    }
    out = EVIDENCE_DIR / "instrument_identity_offline_test_results.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "was_successful": payload["was_successful"],
                "n_tests_run": payload["n_tests_run"],
                "n_failures": payload["n_failures"],
                "n_errors": payload["n_errors"],
                "wrote": str(out),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
