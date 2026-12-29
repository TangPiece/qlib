#!/usr/bin/env python3
"""INCREMENTAL_LOW_VOL_21D_OOS_01：低波动相对 MOM12-1 的组合增量。

只新跑基线组合。低波动候选的净超额和 Sharpe 引用已通过的结果，不重算。
Paper=NO，Live=NO。不进入 Forward。
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
if str(_QLIB_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(_QLIB_EXAMPLES))

import pit_turnover_audit_01 as base  # noqa: E402
import portfolio_low_vol_21d_oos_01 as port  # noqa: E402

PACKAGE = "INCREMENTAL_LOW_VOL_21D_OOS_01"
BASELINE = "Ref($close,21)/Ref($close,252)-1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
# 已通过的候选结果。本文件不重新回测低波动组合。
CANDIDATE = {
    100_000.0: {"annual_net_excess": 0.0778931452385121, "sharpe": 0.7067165175795151},
    200_000.0: {"annual_net_excess": 0.07869702636335463, "sharpe": 0.6991743644675897},
}


def main() -> None:
    """生成 MOM12-1 快照、两档基线结果，以及相对候选的增量门。"""
    before = base.snapshot_forward()
    calendar = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    oos_days = base.slice_days(calendar, base.OOS_START, base.OOS_END)
    oos = [pd.Timestamp(str(d)) for d in oos_days]
    records, _bad = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, oos_days)
    symbols = sorted({c.lower() for day in oos_days for c in members[day]})
    factor, raw_open, raw_close, volume, bench = port._load(symbols, BASELINE)

    plans = {}
    snap_rows = []
    for idx in range(0, len(oos), port.STEP):
        if idx + 1 >= len(oos):
            continue
        signal = oos[idx]
        execute = oos[idx + 1]
        ranked = port._select(factor, members, signal)
        plans[execute] = [(code, value) for code, value, _rank, flag in ranked if flag]
        for code, value, rank, flag in ranked:
            snap_rows.append(
                {
                    "trade_date": str(signal.date()),
                    "instrument": code,
                    "factor_value": value,
                    "rank": rank,
                    "is_top10": bool(flag),
                    "target_weight": 0.10 if flag else 0.0,
                }
            )
    snap = pd.DataFrame(snap_rows)
    OUT.mkdir(parents=True, exist_ok=True)
    snap.to_csv(OUT / "baseline_signal_snapshot_oos.csv", index=False)

    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index)
    bench = bench.reindex(oos)
    bench_missing = int((~np.isfinite(bench.to_numpy(dtype=float))).sum())
    b0 = float(bench.iloc[0])
    b1 = float(bench.iloc[-1])

    baseline_reports = {}
    stats = {}
    for capital in port.CAPITALS:
        stats[capital] = port._run_one(capital, oos, plans, factor, raw_open, raw_close, volume)
        n_ret = int(stats[capital]["n_daily_returns"])
        bench_ann = (b1 / b0) ** (252.0 / n_ret) - 1.0
        ann = float(stats[capital]["annual_return"])
        payload = {
            "capital": capital,
            "annual_return": ann,
            "benchmark_annual_return": bench_ann,
            "annual_net_excess": ann - bench_ann,
            "sharpe": stats[capital]["sharpe"],
            "max_drawdown": stats[capital]["max_drawdown"],
            "turnover": stats[capital]["turnover"],
            "total_commission": stats[capital]["total_commission"],
            "total_stamp_tax": stats[capital]["total_stamp_tax"],
            "cash_ratio_avg": stats[capital]["cash_ratio_avg"],
            "lot_floor_count": stats[capital]["lot_floor_count"],
            "untradable_count": stats[capital]["untradable_count"],
            "n_rebalance_days": 46 if len(plans) == 46 else len(plans),
            "n_daily_returns": n_ret,
        }
        # 调仓日数以实际计划数为准，门要求等于 46。
        payload["n_rebalance_days"] = len(plans)
        baseline_reports[capital] = payload
        name = "baseline_portfolio_report_100k.json" if capital == 100_000 else "baseline_portfolio_report_200k.json"
        base._write_json(OUT / name, payload)

    ref = stats[100_000.0]
    compliance = {
        "t2_lot_violations": int(stats[100_000.0]["t2_lot_violations"] + stats[200_000.0]["t2_lot_violations"]),
        "t3_fee_violations": int(stats[100_000.0]["t3_fee_violations"] + stats[200_000.0]["t3_fee_violations"]),
        "t4_negative_cash_days": int(stats[100_000.0]["t4_negative_cash_days"] + stats[200_000.0]["t4_negative_cash_days"]),
        "t5_lot_floor_reallocation_violations": int(
            stats[100_000.0]["t5_lot_floor_reallocation_violations"] + stats[200_000.0]["t5_lot_floor_reallocation_violations"]
        ),
        "t6_future_trade_violations": int(
            stats[100_000.0]["t6_future_trade_violations"] + stats[200_000.0]["t6_future_trade_violations"]
        ),
    }
    increments = {}
    for capital, label in ((100_000.0, "100k"), (200_000.0, "200k")):
        cand_ex = CANDIDATE[capital]["annual_net_excess"]
        cand_sh = CANDIDATE[capital]["sharpe"]
        base_ex = float(baseline_reports[capital]["annual_net_excess"])
        base_sh = float(baseline_reports[capital]["sharpe"])
        increments[label] = {
            "candidate_annual_net_excess": cand_ex,
            "baseline_annual_net_excess": base_ex,
            "annual_net_excess_increment": cand_ex - base_ex,
            "candidate_sharpe": cand_sh,
            "baseline_sharpe": base_sh,
            "sharpe_increment": cand_sh - base_sh,
        }
    sharpe_sum = increments["100k"]["sharpe_increment"] + increments["200k"]["sharpe_increment"]
    incremental = {
        "100k": increments["100k"],
        "200k": increments["200k"],
        "sharpe_increment_sum": sharpe_sum,
        "n_rebalance_days_baseline": len(plans),
        "n_daily_returns_baseline": int(ref["n_daily_returns"]),
        "benchmark_missing_days": bench_missing,
        "execution_compliance": compliance,
        "candidate_recomputed": False,
    }
    base._write_json(OUT / "incremental_report.json", incremental)

    snap_ok = True
    if len(snap) == 0:
        snap_ok = False
    else:
        snap_ok = int((snap.groupby("trade_date")["is_top10"].sum() > 10).sum()) == 0
        snap_ok = snap_ok and int(((snap["is_top10"]) & (snap["target_weight"] != 0.10)).sum()) == 0
        snap_ok = snap_ok and int(((~snap["is_top10"]) & (snap["target_weight"] != 0.0)).sum()) == 0

    def _gt0(x: float) -> bool:
        return np.isfinite(x) and x > 0

    def _ge0(x: float) -> bool:
        return np.isfinite(x) and x >= 0

    checks = {
        "I1_excess_increment_100k_gt_0": _gt0(increments["100k"]["annual_net_excess_increment"]),
        "I2_excess_increment_200k_gt_0": _gt0(increments["200k"]["annual_net_excess_increment"]),
        "I3_sharpe_increment_100k_ge_0": _ge0(increments["100k"]["sharpe_increment"]),
        "I4_sharpe_increment_200k_ge_0": _ge0(increments["200k"]["sharpe_increment"]),
        "I5_sharpe_increment_sum_gt_0": _gt0(sharpe_sum),
        "I6_rebalance_days_eq_46": len(plans) == 46,
        "I7_daily_returns_eq_956": int(ref["n_daily_returns"]) == 956 and int(stats[200_000.0]["n_daily_returns"]) == 956,
        "I8_benchmark_missing_eq_0": bench_missing == 0,
        "I9_execution_compliance": all(v == 0 for v in compliance.values()),
        "snapshot_top10_weight": snap_ok,
    }
    veto = [name for name, ok in checks.items() if not ok]
    after = base.snapshot_forward()
    forward_untouched = before == after and bool(before)
    if not forward_untouched:
        veto.append("EP Forward 指纹发生变化或目录不可读")
    status = "FAIL" if veto else "PASS"
    gate = {
        "gate": "INCREMENTAL_OOS",
        "package": PACKAGE,
        "status": status,
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checks": checks,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "coverage_used_for_gate": False,
        "candidate_recomputed": False,
        "forward_status": "NOT_RUN",
    }
    base._write_json(OUT / "gate_incremental.json", gate)
    base._write_json(OUT / "gate.json", gate)
    (OUT / "REPORT.md").write_text(
        f"""# {PACKAGE}

## Gate
- status: {status}
- veto: {", ".join(veto) if veto else "无"}
- Paper: NO；Live: NO
- forward_untouched: {str(forward_untouched).lower()}
- 候选组合未重算

## 增量
- 10万 净超额增量: {increments["100k"]["annual_net_excess_increment"]}；Sharpe 增量: {increments["100k"]["sharpe_increment"]}
- 20万 净超额增量: {increments["200k"]["annual_net_excess_increment"]}；Sharpe 增量: {increments["200k"]["sharpe_increment"]}
- Sharpe 增量之和: {sharpe_sum}
- 基线 10万 净超额: {increments["100k"]["baseline_annual_net_excess"]}；Sharpe: {increments["100k"]["baseline_sharpe"]}
- 基线 20万 净超额: {increments["200k"]["baseline_annual_net_excess"]}；Sharpe: {increments["200k"]["baseline_sharpe"]}
- 调仓日: {len(plans)}；日收益: {ref["n_daily_returns"]}
""",
        encoding="utf-8",
    )
    print(status, increments["100k"]["annual_net_excess_increment"], increments["200k"]["annual_net_excess_increment"], sharpe_sum, veto)


if __name__ == "__main__":
    main()
