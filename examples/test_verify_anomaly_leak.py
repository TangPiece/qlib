#!/usr/bin/env python3
"""合成样例：确认收益-信号脱节规则的特异性。

不写 mlruns，只调用 verify_anomaly.screen。
低 IC + 虚高年化超额应触发；匹配量级的超额不应触发。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

_EXAMPLES = Path(__file__).resolve().parent
if str(_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(_EXAMPLES))

import verify_anomaly as va  # noqa: E402


def _empty_frames():
    """最小可用的 pred/label/IC，让 screen 走到完整路径。"""
    dates = pd.bdate_range("2024-01-02", periods=60)
    index = pd.MultiIndex.from_product([dates, ["SH600000", "SZ000001"]], names=["datetime", "instrument"])
    pred = pd.DataFrame({"score": np.linspace(-0.1, 0.1, len(index))}, index=index)
    label = pd.DataFrame({"label": np.linspace(-0.01, 0.01, len(index))}, index=index)
    ic_df = pd.DataFrame(
        {
            "date": dates,
            "ic": np.full(len(dates), 0.02),
            "rank_ic": np.full(len(dates), 0.02),
            "n": np.full(len(dates), 2),
        }
    )
    return pred, label, ic_df


def _base_kwargs(excess: float, ic: float, return_std: float = 0.01):
    pred, label, ic_df = _empty_frames()
    prediction = {
        "yearly": [
            {
                "year": 2024,
                "ic_mean": ic,
                "rank_ic_mean": ic,
                "n_days": 60,
            }
        ],
        "monthly": [],
    }
    ranking = {"quantile_by_year": []}
    holdings = {"summary": {"avg_n_hold": 10.0, "avg_max_weight": 0.12}, "status": "已计算"}
    portana = {
        "status": "已计算",
        "report_file": "synthetic",
        "cum_cost": 0.02,
        "n_days": 60,
        "blocks": {
            "benchmark": {
                "mean": 0.0001,
                "std": 0.01,
                "annualized_return": 0.02,
                "information_ratio": 0.1,
                "max_drawdown": -0.1,
            }
        },
        "yearly": [
            {
                "year": 2024,
                "annualized_return": excess + 0.02,
                "annualized_bench": 0.02,
                "annualized_excess_with_cost": excess,
                "return_std": return_std,
                "n_days": 60,
                "cum_cost": 0.01,
            }
        ],
    }
    context = {"topk": 10, "topk_source": "test", "label_horizon": 2, "label_horizon_parsed": True, "label_tail_dates": 3}
    thresholds = va.resolve_thresholds(context)
    return dict(
        pred=pred,
        label=label,
        ic_df=ic_df,
        prediction=prediction,
        ranking=ranking,
        holdings=holdings,
        holdings_daily=pd.DataFrame(columns=["date", "n_hold", "max_weight", "cash_ratio", "turnover"]),
        positions={},
        portana=portana,
        test_span=("2024-01-02", "2024-03-29"),
        dup_pred=0,
        dup_label=0,
        industry_path=None,
        strategy_context=context,
        thresholds=thresholds,
    )


def _has(result, code: str) -> bool:
    return any(row.get("flag_code") == code and row.get("severity") != "PASS" for row in result.get("_rows") or [])


def main() -> int:
    leak = va.screen(**_base_kwargs(excess=0.55, ic=0.02, return_std=0.01))
    normal = va.screen(**_base_kwargs(excess=0.03, ic=0.05, return_std=0.01))
    ok_leak = _has(leak, "RETURN_SIGNAL_DECOUPLING")
    ok_normal = not _has(normal, "RETURN_SIGNAL_DECOUPLING")
    print(f"leak_triggers={ok_leak} normal_clean={ok_normal}", flush=True)
    if not ok_leak:
        print("FAIL: synthetic leak did not trigger RETURN_SIGNAL_DECOUPLING", flush=True)
        return 1
    if not ok_normal:
        print("FAIL: matched excess incorrectly triggered RETURN_SIGNAL_DECOUPLING", flush=True)
        return 1
    print("PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
