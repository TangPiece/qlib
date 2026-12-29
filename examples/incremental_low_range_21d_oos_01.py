#!/usr/bin/env python3
"""INCREMENTAL_LOW_RANGE_21D_OOS_01：只读候选与基线数字，算增量。

不重跑候选，不重跑基线。状态按规划写死的比较条件机械填写。
Paper 不做，Live 不做，不改 EP Forward。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

_QLIB_EXAMPLES = Path(__file__).resolve().parent
if str(_QLIB_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(_QLIB_EXAMPLES))

import pit_turnover_audit_01 as base  # noqa: E402

PACKAGE = "INCREMENTAL_LOW_RANGE_21D_OOS_01"
CAND = _QLIB_EXAMPLES / "factor_lab_output" / "LOW_RANGE_21D_CSI300_OOS_01"
BASELINE_DIR = _QLIB_EXAMPLES / "factor_lab_output" / "INCREMENTAL_LOW_VOL_21D_OOS_01"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    """读取已冻结结果，写出增量与机械状态。"""
    before = base.snapshot_forward()
    cand_100 = _load(CAND / "portfolio_oos_100k.json")
    cand_200 = _load(CAND / "portfolio_oos_200k.json")
    cand_excess = _load(CAND / "excess_oos.json")
    cand_exec = _load(CAND / "execution_report.json")
    base_100 = _load(BASELINE_DIR / "baseline_portfolio_report_100k.json")
    base_200 = _load(BASELINE_DIR / "baseline_portfolio_report_200k.json")
    base_inc = _load(BASELINE_DIR / "incremental_report.json")

    # 基线执行合规取自上一份冻结增量包；本包不重跑基线。
    base_exec = base_inc.get("execution_compliance") or {}
    baseline_compliance = {
        "lot_violations": int(base_exec.get("t2_lot_violations", 0)),
        "fee_missing_count": int(base_exec.get("t3_fee_violations", 0)),
        "negative_cash_days": int(base_exec.get("t4_negative_cash_days", 0)),
        "non_t1_open_trades": int(base_exec.get("t6_future_trade_violations", 0)),
        "lot_floor_reallocation_violations": int(base_exec.get("t5_lot_floor_reallocation_violations", 0)),
    }
    candidate_compliance = {
        "lot_violations": int(cand_exec.get("lot_violations", 0)),
        "fee_missing_count": int(cand_exec.get("fee_missing_count", 0)),
        "negative_cash_days": int(cand_exec.get("negative_cash_days", 0)),
        "non_t1_open_trades": int(cand_exec.get("non_t1_open_trades", 0)),
        "target_untradable_count": int(cand_exec.get("target_untradable_count", 0)),
        "target_total_count": int(cand_exec.get("target_total_count", 0)),
        "tradable_target_ratio": cand_exec.get("tradable_target_ratio"),
    }

    c_ex_100 = float(cand_excess["annual_net_excess_100k"])
    c_ex_200 = float(cand_excess["annual_net_excess_200k"])
    b_ex_100 = float(base_100["annual_net_excess"])
    b_ex_200 = float(base_200["annual_net_excess"])
    c_sh_100 = float(cand_100["sharpe"])
    c_sh_200 = float(cand_200["sharpe"])
    b_sh_100 = float(base_100["sharpe"])
    b_sh_200 = float(base_200["sharpe"])
    inc_ex_100 = c_ex_100 - b_ex_100
    inc_ex_200 = c_ex_200 - b_ex_200
    inc_sh_100 = c_sh_100 - b_sh_100
    inc_sh_200 = c_sh_200 - b_sh_200
    sharpe_sum = inc_sh_100 + inc_sh_200
    base_reb = int(base_100["n_rebalance_days"])
    base_nret = int(base_100["n_daily_returns"])
    base_missing = int(base_inc.get("benchmark_missing_days", 0))
    tradable_ratio = candidate_compliance["tradable_target_ratio"]
    if tradable_ratio is None and candidate_compliance["target_total_count"]:
        tradable_ratio = 1.0 - (
            candidate_compliance["target_untradable_count"] / candidate_compliance["target_total_count"]
        )

    report = {
        "candidate_annual_net_excess_100k": c_ex_100,
        "baseline_annual_net_excess_100k": b_ex_100,
        "annual_net_excess_increment_100k": inc_ex_100,
        "candidate_annual_net_excess_200k": c_ex_200,
        "baseline_annual_net_excess_200k": b_ex_200,
        "annual_net_excess_increment_200k": inc_ex_200,
        "candidate_sharpe_100k": c_sh_100,
        "baseline_sharpe_100k": b_sh_100,
        "sharpe_increment_100k": inc_sh_100,
        "candidate_sharpe_200k": c_sh_200,
        "baseline_sharpe_200k": b_sh_200,
        "sharpe_increment_200k": inc_sh_200,
        "sharpe_increment_sum": sharpe_sum,
        "baseline_n_rebalance_days": base_reb,
        "baseline_n_daily_returns": base_nret,
        "baseline_benchmark_missing_days": base_missing,
        "baseline_execution_compliance": baseline_compliance,
        "candidate_execution_compliance": candidate_compliance,
        "candidate_rerun": False,
        "baseline_rerun": False,
        "coverage_used_for_gate": False,
        "announcement_alignment": "UNVERIFIED",
        "l2_field_count": 0,
        "paper": "NO",
        "live": "NO",
        "ep_forward_unchanged": True,
        "baseline_source": str(BASELINE_DIR),
        "candidate_source": str(CAND),
    }

    # 规划写死的比较条件。这里只做逐项比较，不解释好坏。
    checks = {
        "I1": inc_ex_100 > 0,
        "I2": inc_ex_200 > 0,
        "I3": inc_sh_100 >= 0,
        "I4": inc_sh_200 >= 0,
        "I5": sharpe_sum > 0,
        "I6": base_reb == 46,
        "I7": base_nret == 956,
        "I8": base_missing == 0,
        "I9": all(v == 0 for v in baseline_compliance.values()),
        "I10": all(
            candidate_compliance[k] == 0
            for k in ("lot_violations", "fee_missing_count", "negative_cash_days", "non_t1_open_trades")
        ),
        "I11": (
            tradable_ratio is not None
            and candidate_compliance["target_total_count"] > 0
            and (
                candidate_compliance["target_untradable_count"] / candidate_compliance["target_total_count"]
            )
            <= 0.05
        ),
    }
    veto = [name for name, ok in checks.items() if not ok]
    status = "FAIL" if veto else "PASS"
    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    report["ep_forward_unchanged"] = forward_ok
    if not forward_ok:
        veto.append("EP_FORWARD_CHANGED")
        status = "FAIL"
    gate = {
        "gate": "INCREMENTAL_OOS_LOW_RANGE",
        "status": status,
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "checks": checks,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "incremental_low_range_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / "gate_incremental_low_range.json").write_text(
        json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(status, veto, "ex_inc", inc_ex_100, inc_ex_200, "sh_inc", inc_sh_100, inc_sh_200)


if __name__ == "__main__":
    main()
