#!/usr/bin/env python3
"""把 LOW_CLOSE_VWAP_DEV 样本外持仓写进模型训练控制台「历史训练结果」。

因子与研究包一致：Abs(close/vwap-1) 的 21 日均值（min_periods=15）后取负。
最大回撤卡片用账户净值高点回落；IC / Rank IC / ICIR 来自已落盘 Alpha。
Paper=NO，Live=NO，不改 EP Forward。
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

# 复用低波动导出的日结构与账户 MDD 指标写法。
import export_low_vol_console_positions as exp  # noqa: E402
import low_close_vwap_dev_21d_csi300_oos_01 as cvd  # noqa: E402
import pit_turnover_audit_01 as base  # noqa: E402
import portfolio_low_vol_21d_oos_01 as port  # noqa: E402
from export_positions_view import (  # noqa: E402
    DEFAULT_INDUSTRY_MAP,
    NAME_MAP_PATH,
    load_industry_intervals,
    load_or_build_name_map,
)
from console_strategy_identity import stamp_payload  # noqa: E402

OUT_DIR = _EXAMPLES / "console" / "data" / "runs"
ALPHA_REPORT = (
    _EXAMPLES / "factor_lab_output" / "LOW_CLOSE_VWAP_DEV_21D_CSI300_OOS_01" / "alpha_oos.json"
)


def _close_vwap_dev_ic() -> Dict[str, float]:
    """读取已算过的 21 日 IC；ICIR = 均值 / 标准差，不年化。"""
    if not ALPHA_REPORT.is_file():
        return {}
    data = json.loads(ALPHA_REPORT.read_text(encoding="utf-8"))
    ic = data.get("h21_ic_mean")
    ic_std = data.get("h21_ic_std")
    ric = data.get("h21_rankic_mean")
    ric_std = data.get("h21_rankic_std")
    out: Dict[str, float] = {"IC": ic, "Rank IC": ric}
    if ic is not None and ic_std and np.isfinite(ic_std) and ic_std > 0:
        out["ICIR"] = float(ic) / float(ic_std)
    if ric is not None and ric_std and np.isfinite(ric_std) and ric_std > 0:
        out["Rank ICIR"] = float(ric) / float(ric_std)
    return out


def _metrics_account_mdd(stats: dict, bench: pd.Series, ic: Dict[str, float]) -> dict:
    """超额年化仍报净超额；最大回撤改成账户净值 MDD。"""
    base_metrics = exp._metrics(stats, bench, ic)
    nav = stats["nav"].copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    peak = nav.cummax()
    account_mdd = float((nav / peak - 1.0).min()) if len(nav) else float("nan")

    def _num(value: float):
        if value is None or not np.isfinite(value):
            return None
        return float(value)

    port_block = dict(base_metrics["port"]["excess_with_cost"])
    port_block["max_drawdown"] = _num(account_mdd)
    base_metrics["port"]["excess_with_cost"] = port_block
    base_metrics["port"]["excess_return_with_cost"] = port_block
    # 持仓页据此改成「账户净值最大回撤」文案。
    base_metrics["drawdown_kind"] = "account"
    return base_metrics


def _prepare_close_vwap_dev():
    """用研究包同一套 close/vwap 偏离因子拉行情，并生成 21 日调仓计划。"""
    calendar = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    oos_days = base.slice_days(calendar, base.OOS_START, base.OOS_END)
    oos = [pd.Timestamp(str(d)) for d in oos_days]
    records, _bad = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, oos_days)
    symbols = sorted({c.lower() for day in oos_days for c in members[day]})
    # cvd._load 返回 factor, adj, raw_open, raw_close, volume, close_w, vwap_w, bench
    factor, _adj, raw_open, raw_close, volume, _close, _vwap, bench = cvd._load(symbols)
    plans = {}
    for idx in range(0, len(oos), port.STEP):
        if idx + 1 >= len(oos):
            continue
        ranked = port._select(factor, members, oos[idx])
        plans[oos[idx + 1]] = [(code, value) for code, value, _rank, flag in ranked if flag]
    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index)
    return oos, plans, factor, raw_open, raw_close, volume, bench


def _write(exp_name: str, stats: dict, bench: pd.Series, ic: Dict[str, float], days: List[dict]) -> Path:
    """写成控制台能扫到的 *_positions.json。"""
    metrics = _metrics_account_mdd(stats, bench, ic)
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
    """导出 LOW_CLOSE_VWAP_DEV 10 万、20 万两条持仓。"""
    name_map = load_or_build_name_map(NAME_MAP_PATH)
    intervals = load_industry_intervals(DEFAULT_INDUSTRY_MAP)
    ic = _close_vwap_dev_ic()
    oos, plans, factor, raw_open, raw_close, volume, bench = _prepare_close_vwap_dev()
    for capital, tag in ((100_000.0, "100k"), (200_000.0, "200k")):
        stats = port._run_one(capital, oos, plans, factor, raw_open, raw_close, volume)
        days = exp._days_payload(stats["books"], name_map, intervals)
        _write(f"LOW_CLOSE_VWAP_DEV_21D_OOS_{tag}", stats, bench, ic, days)


if __name__ == "__main__":
    main()
