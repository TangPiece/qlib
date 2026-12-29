#!/usr/bin/env python3
"""把 REGIME_INDEX_MOM_VOLFILTER 样本外持仓写进模型训练控制台「历史训练结果」。

规则与 OOS 研究包相同：指数 63 日动量为正且 63 日波动低于 252 日波动时用 VWAP 动量，
否则用收盘偏离均价。最大回撤卡片用账户净值高点回落。
IC 四项取自 CONSOLE_NONTRAIN_IC_BACKFILL_01（按冻结决策日志逐日取当期子策略因子）。
Paper=NO，Live=NO，不改 EP Forward，不重写研究包 JSON。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

_EXAMPLES = Path(__file__).resolve().parent
_BENCH = _EXAMPLES / "benchmarks" / "LightGBM"
for _p in (str(_EXAMPLES), str(_BENCH)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import export_low_close_vwap_dev_console_positions as cvd_exp  # noqa: E402
import pit_turnover_audit_01 as base  # noqa: E402
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as regime  # noqa: E402
from export_positions_view import (  # noqa: E402
    DEFAULT_INDUSTRY_MAP,
    NAME_MAP_PATH,
    load_industry_intervals,
    load_or_build_name_map,
)
from console_strategy_identity import stamp_payload  # noqa: E402
from console_nontrain_ic import load_backfill_ic  # noqa: E402

OUT_DIR = _EXAMPLES / "console" / "data" / "runs"
# 只用来核对导出净值，不回写。
PUBLISHED = (
    _EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01"
)


def _prepare():
    """按研究包同样的窗和成分准备两套因子与调仓计划。"""
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    oos_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, regime.OOS_START, regime.OOS_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, regime.LOAD_START, regime.OOS_END)]
    # 因子要覆盖 2017 起的信号日，成分也按这段 PIT 取。
    span = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, "2017-01-03", regime.OOS_END)]
    records, _bad = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    f_a, f_b, _adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = regime._load(symbols)
    for frame in (f_a, f_b, raw_open, raw_close, close_w, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()
    decisions = regime._decide_regimes(bench_full, full_cal, oos_days)
    plans = regime._build_regime_plans(f_a, f_b, members, oos_days, decisions)
    active = regime._active_factor_frame(f_a, f_b, decisions, oos_days)
    bench = bench_full.reindex(oos_days)
    bench.index = pd.to_datetime(bench.index).normalize()
    return oos_days, plans, active, raw_open, raw_close, bench


def _write(exp_name: str, stats: dict, bench: pd.Series, days: List[dict]) -> Path:
    """写成控制台能扫到的 *_positions.json。净值先换成相对期初，卡片年化才和复利公式一致。"""
    shown = dict(stats)
    shown["nav"] = stats["nav"] / float(stats["initial_cash"])
    metrics = cvd_exp._metrics_account_mdd(shown, bench, {})
    payload = {
        "exp_name": exp_name,
        "recorder_id": None,
        "start": days[0]["date"] if days else "",
        "end": days[-1]["date"] if days else "",
        "first_account_value": days[0]["account_value"] if days else None,
        "last_account_value": days[-1]["account_value"] if days else None,
        "metrics": {k: v for k, v in metrics.items() if k != "yearly"},
        "yearly_excess": metrics["yearly"],
        "days": days,
        "paper": False,
        "live": False,
    }
    # 加入列表时标明规则策略，避免和训练模型混在一起。
    stamp_payload(payload, exp_name)
    # 重导时带上已回填的 IC 四项；证据缺失则保持空，不现场估算。
    payload["metrics"].update(load_backfill_ic(payload.get("strategy_id") or ""))
    path = OUT_DIR / f"{exp_name}_positions.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    ewc = payload["metrics"]["port"]["excess_with_cost"]
    print(
        f"wrote {path.name} days={len(days)} "
        f"final={payload['last_account_value']} excess={ewc['annualized_return']} "
        f"account_mdd={ewc['max_drawdown']}",
        flush=True,
    )
    return path


def main() -> None:
    """导出波动过滤 regime 的 10 万、20 万两条样本外持仓。"""
    name_map = load_or_build_name_map(NAME_MAP_PATH)
    intervals = load_industry_intervals(DEFAULT_INDUSTRY_MAP)
    oos, plans, factor, raw_open, raw_close, bench = _prepare()
    published = {}
    for label in ("100k", "200k"):
        path = PUBLISHED / f"portfolio_oos_{label}.json"
        if path.is_file():
            published[label] = json.loads(path.read_text(encoding="utf-8"))["final_asset"]
    for capital, tag in ((100_000.0, "100k"), (200_000.0, "200k")):
        stats = regime._run_book(
            capital, oos, plans, factor, raw_open, raw_close, record_books=True
        )
        expected = published.get(tag)
        if expected is not None and abs(float(stats["final_asset"]) - float(expected)) > 0.05:
            raise SystemExit(
                f"{tag} final {stats['final_asset']} != published {expected}"
            )
        days = cvd_exp.exp._days_payload(stats["books"], name_map, intervals)
        _write(f"REGIME_INDEX_MOM_VOLFILTER_63D_OOS_{tag}", stats, bench, days)


if __name__ == "__main__":
    main()
