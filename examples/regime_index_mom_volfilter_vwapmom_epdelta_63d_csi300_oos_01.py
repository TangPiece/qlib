#!/usr/bin/env python3
"""REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01。

新实验：沿用原 REGIME 的指数动量+波动过滤切换，只把子策略 A 换成 EP_Qlib_Delta。
- A = EP 分数 Top10 等权（PIT ∩ 未停牌 ∩ 有限 EP）
- B = 原 VWAP_MOM，公式不改
- Regime 规则、21 日信号网格、COST_V1 账本、OOS 窗口与原 REGIME 包对齐
不改原 REGIME / EP 实验，不写 mlruns，不加控制台列表。
Paper=NO，Live=NO，不改 EP Forward。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
_FACTOR_LAB = _ALPHALENS_EXAMPLES / "factor_lab"
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES), str(_FACTOR_LAB)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as regime  # noqa: E402
import fundamental_change_alpha as fca  # noqa: E402
import momentum_trading_qc_v1 as mt  # noqa: E402
import qlib_bridge as qb  # noqa: E402
import value_earnings_yield_v1 as ey  # noqa: E402
from qlib.contrib.data.fund_cn.compute import _build_asof_index  # noqa: E402
from qlib.contrib.data.fund_cn.ingest import read_pit_frame  # noqa: E402

PACKAGE = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01"
GATE_NAME = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS"
CANDIDATE = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_TOP10_EW"
# A 换成 EP Delta；B 仍是原 VWAP 动量。
EXPRESSION_A = "EP = NI_TTM / (shares * raw_close)；Top10 等权"
EXPRESSION_B = regime.EXPRESSION_B
OOS_START, OOS_END = regime.OOS_START, regime.OOS_END
LOAD_START = regime.LOAD_START
CAPITALS = regime.CAPITALS
TOPK = regime.TOPK
STEP = regime.STEP
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
BASELINE_OUT = regime.OUT


def _jsonable(value):
    """把 numpy / NaN 收成可写入 JSON 的数。"""
    return regime._jsonable(value)


def _write(name: str, payload: dict) -> None:
    """只往本实验目录落盘，不碰原 REGIME 包。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _lower_code(code: str) -> str:
    """账本和行情列统一用小写股票代码。"""
    return str(code).strip().lower()


def _build_ep_panel(end: str) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """现算 EP、CSI300 PIT 和未停牌掩码。结束日对齐原 REGIME OOS_END。"""
    qb.init_qlib()
    fetch_start = qb.extend_start(mt.IS_START, mt.WARMUP_BARS)
    years = fca._years_span(mt.IS_START, end, lookback=2)
    print("loading PIT years:", years, flush=True)
    pit_frame = read_pit_frame(years=years)
    pit_frame = pit_frame[pit_frame["metric_code"].isin([ey.NI_METRIC, ey.SHARES_METRIC])].copy()
    asof_index = _build_asof_index(pit_frame)
    print("prices", fetch_start, "->", end, flush=True)
    close_adj = qb.load_close_wide("csi300", fetch_start, end, extra_bars=5)
    close_adj.index = pd.to_datetime(close_adj.index)
    factor = mt.load_factor_wide("csi300", fetch_start, end, extra_bars=5)
    factor.index = pd.to_datetime(factor.index)
    factor = factor.reindex(index=close_adj.index, columns=close_adj.columns)
    close_raw = mt.to_raw_price(close_adj, factor)
    print("build EP panel", flush=True)
    ep_w, _, _ = ey.build_ep_panel(
        market="csi300",
        start=mt.IS_START,
        end=end,
        asof_index=asof_index,
        close_raw=close_raw,
    )
    ep_w.index = pd.to_datetime(ep_w.index).normalize()
    ep_w.columns = [_lower_code(c) for c in ep_w.columns]
    pit = qb.load_point_in_time_mask("csi300", mt.IS_START, end)
    pit.index = pd.to_datetime(pit.index).normalize()
    pit.columns = [_lower_code(c) for c in pit.columns]
    _, _, not_susp = qb.load_tradable_mask(
        "csi300",
        fetch_start,
        end,
        close_wide=close_adj.reindex(
            index=pit.index,
            columns=[c for c in close_adj.columns if _lower_code(c) in set(pit.columns)],
        ),
        limit_threshold=qb.DEFAULT_LIMIT_THRESHOLD,
    )
    not_susp.index = pd.to_datetime(not_susp.index).normalize()
    not_susp.columns = [_lower_code(c) for c in not_susp.columns]
    return ep_w, pit, not_susp


def _ep_top(
    ep_w: pd.DataFrame,
    pit: pd.DataFrame,
    not_susp: pd.DataFrame,
    ts: pd.Timestamp,
) -> List[Tuple[str, float]]:
    """EP Delta 自己的选股：可交易宇宙内 EP 降序 Top10，并列代码升序。"""
    sig = pd.Timestamp(ts).normalize()
    if sig not in ep_w.index or sig not in pit.index:
        raise RuntimeError(f"EP 在 {sig.date()} 没有分数截面")
    cols = [c for c in pit.columns if c in ep_w.columns]
    pit_row = pit.reindex(columns=cols).loc[sig].fillna(False)
    ns_row = (
        not_susp.reindex(index=pit.index, columns=cols).loc[sig].fillna(False)
        if sig in not_susp.index
        else pd.Series(False, index=cols)
    )
    score_row = ep_w.reindex(columns=cols).loc[sig]
    names = mt.eligible_universe(score_row, pit_row, ns_row)
    rows: List[Tuple[str, float]] = []
    for code in names:
        value = float(score_row.get(code, np.nan))
        if np.isfinite(value):
            rows.append((_lower_code(code), value))
    rows.sort(key=lambda item: (-item[1], item[0]))
    picked = rows[:TOPK]
    if len(picked) < TOPK:
        raise RuntimeError(f"EP 在 {sig.date()} 有效 Top{TOPK} 不足，实际 {len(picked)}")
    return picked


def _ep_score_frame(
    ep_w: pd.DataFrame,
    pit: pd.DataFrame,
    not_susp: pd.DataFrame,
    decisions: Sequence[Dict[str, object]],
) -> pd.DataFrame:
    """A 信号日写入 EP 分数，供账本按低分先卖。非 A 日保持空。"""
    cols = sorted({c for c in ep_w.columns})
    score = pd.DataFrame(np.nan, index=ep_w.index, columns=cols, dtype=float)
    for dec in decisions:
        if dec["selected_strategy"] != "A":
            continue
        ts = pd.Timestamp(str(dec["signal_date"])).normalize()
        picked_universe = _ep_top(ep_w, pit, not_susp, ts)
        # 卖出排序需要当日全部有效 EP，不只是 Top10。
        cols_u = [c for c in pit.columns if c in ep_w.columns]
        pit_row = pit.reindex(columns=cols_u).loc[ts].fillna(False)
        ns_row = (
            not_susp.reindex(index=pit.index, columns=cols_u).loc[ts].fillna(False)
            if ts in not_susp.index
            else pd.Series(False, index=cols_u)
        )
        names = mt.eligible_universe(ep_w.reindex(columns=cols_u).loc[ts], pit_row, ns_row)
        for code in names:
            value = float(ep_w.at[ts, code]) if code in ep_w.columns else float("nan")
            if np.isfinite(value) and code in score.columns:
                score.at[ts, code] = value
        # 调用 _ep_top 是为了在有效名单不足时直接失败，不静默凑数。
        del picked_universe
    return score


def _build_plans(
    f_b: pd.DataFrame,
    members: Dict[np.datetime64, set],
    oos: Sequence[pd.Timestamp],
    decisions: Sequence[Dict[str, object]],
    ep_w: pd.DataFrame,
    pit: pd.DataFrame,
    not_susp: pd.DataFrame,
) -> Tuple[Dict[pd.Timestamp, List[Tuple[str, float]]], List[dict]]:
    """A 日用 EP Top10，B 日用原 VWAP_MOM Top10。"""
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    date_map = {str(ts.date()): ts for ts in oos}
    picks: List[dict] = []
    for dec in decisions:
        signal = date_map[str(dec["signal_date"])]
        exec_day = date_map[str(dec["exec_date"])]
        if dec["selected_strategy"] == "A":
            top = _ep_top(ep_w, pit, not_susp, signal)
        else:
            top = regime._top_from_factor(f_b, members, signal)
            if len(top) < TOPK:
                raise RuntimeError(
                    f"B 在 {signal.date()} 有效 Top{TOPK} 不足，实际 {len(top)}"
                )
        plans[exec_day] = top
        picks.append(
            {
                "signal_date": str(dec["signal_date"]),
                "exec_date": str(dec["exec_date"]),
                "selected_strategy": dec["selected_strategy"],
                "top10": [code for code, _v in top],
            }
        )
    return plans, picks


def _active_factor_frame(
    f_b: pd.DataFrame,
    ep_scores: pd.DataFrame,
    decisions: Sequence[Dict[str, object]],
    oos: Sequence[pd.Timestamp],
) -> pd.DataFrame:
    """按信号日写入当期子策略分数，列名统一小写。"""
    cols = sorted(set(f_b.columns.str.lower()) | set(ep_scores.columns.str.lower()))
    score = pd.DataFrame(np.nan, index=f_b.index, columns=cols, dtype=float)
    date_map = {str(ts.date()): ts for ts in oos}
    f_b_l = f_b.copy()
    f_b_l.columns = [_lower_code(c) for c in f_b_l.columns]
    for dec in decisions:
        ts = date_map.get(str(dec["signal_date"]))
        if ts is None:
            continue
        src = ep_scores if dec["selected_strategy"] == "A" else f_b_l
        if ts not in src.index:
            continue
        for code, value in src.loc[ts].items():
            key = _lower_code(code)
            if key in score.columns and np.isfinite(value):
                score.at[ts, key] = float(value)
    return score


def _read_baseline_excess() -> dict:
    """读原 REGIME 包的超额，只作对照，不改原文件。"""
    path = BASELINE_OUT / "excess_oos.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def prepare_oos_inputs():
    """准备本实验 OOS 调仓计划与账本输入。导出持仓和研究包共用，不改规则。"""
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    oos_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, LOAD_START, OOS_END)]
    span = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, "2017-01-03", OOS_END)]
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    _f_a_unused, f_b, _adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = regime._load(
        symbols
    )
    for frame in (f_b, raw_open, raw_close, close_w, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()
        frame.columns = [_lower_code(c) for c in frame.columns]
    decisions = regime._decide_regimes(bench_full, full_cal, oos_days)
    ep_w, pit, not_susp = _build_ep_panel(OOS_END)
    plans, picks = _build_plans(f_b, members, oos_days, decisions, ep_w, pit, not_susp)
    ep_scores = _ep_score_frame(ep_w, pit, not_susp, decisions)
    active_factor = _active_factor_frame(f_b, ep_scores, decisions, oos_days)
    bench_oos = bench_full.reindex(oos_days)
    bench_oos.index = pd.to_datetime(bench_oos.index).normalize()
    return {
        "oos_days": oos_days,
        "full_cal": full_cal,
        "members": members,
        "bad_lines": bad_lines,
        "f_b": f_b,
        "raw_open": raw_open,
        "raw_close": raw_close,
        "close_w": close_w,
        "vwap_w": vwap_w,
        "bench_full": bench_full,
        "bench_oos": bench_oos,
        "decisions": decisions,
        "plans": plans,
        "picks": picks,
        "active_factor": active_factor,
    }


def main() -> None:
    """跑新实验：A=EP Delta，B 与切换规则保持原 REGIME。"""
    before = base.snapshot_forward()
    prepared = prepare_oos_inputs()
    oos_days = prepared["oos_days"]
    members = prepared["members"]
    bad_lines = prepared["bad_lines"]
    raw_open = prepared["raw_open"]
    raw_close = prepared["raw_close"]
    close_w = prepared["close_w"]
    vwap_w = prepared["vwap_w"]
    bench_oos = prepared["bench_oos"]
    decisions = prepared["decisions"]
    plans = prepared["plans"]
    picks = prepared["picks"]
    active_factor = prepared["active_factor"]
    benchmark_missing = int((~np.isfinite(bench_oos.to_numpy(dtype=float))).sum())
    b0 = float(bench_oos.iloc[0]) if len(bench_oos) else float("nan")
    b1 = float(bench_oos.iloc[-1]) if len(bench_oos) else float("nan")
    bench_rets = bench_oos.pct_change()

    # 切换日历必须与原 REGIME 包一致，只替换 A 的名单。
    switch_dates: List[str] = []
    for i in range(1, len(decisions)):
        if decisions[i]["selected_strategy"] != decisions[i - 1]["selected_strategy"]:
            switch_dates.append(str(decisions[i]["signal_date"]))
    a_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "A"))
    b_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "B"))

    execution = {
        "lot_violations": 0,
        "fee_missing_count": 0,
        "negative_cash_days": 0,
        "non_t1_open_trades": 0,
        "target_untradable_count": 0,
        "target_total_count": 0,
    }
    excess_out = {
        "benchmark_missing_days": benchmark_missing,
        "index_price_start": b0,
        "index_price_end": b1,
    }
    yearly_payload: Dict[str, object] = {}
    books: Dict[str, dict] = {}
    reports_ok = True
    for capital in CAPITALS:
        stats = regime._run_book(capital, oos_days, plans, active_factor, raw_open, raw_close)
        n_ret = int(stats["n_daily_returns"])
        index_ann = (
            (b1 / b0) ** (252.0 / n_ret) - 1.0
            if n_ret and b0 > 0 and np.isfinite(b0) and np.isfinite(b1)
            else float("nan")
        )
        port_ann = float(stats["annual_return"])
        label = "100k" if capital == 100_000 else "200k"
        books[label] = stats
        payload = {
            k: v
            for k, v in stats.items()
            if k
            not in {
                "returns",
                "nav",
                "lot_violations",
                "fee_missing_count",
                "negative_cash_days",
                "target_untradable_count",
                "target_total_count",
            }
        }
        try:
            _write(f"portfolio_oos_{label}.json", payload)
        except Exception:
            reports_ok = False
        execution["lot_violations"] += int(stats["lot_violations"])
        execution["fee_missing_count"] += int(stats["fee_missing_count"])
        execution["negative_cash_days"] += int(stats["negative_cash_days"])
        execution["target_untradable_count"] = int(stats["target_untradable_count"])
        execution["target_total_count"] = int(stats["target_total_count"])
        excess_out[f"index_annual_return_{label}"] = index_ann
        excess_out[f"annual_net_excess_{label}"] = (
            port_ann - index_ann if np.isfinite(port_ann) and np.isfinite(index_ann) else None
        )
        extra = regime._excess(stats["returns"], bench_oos, port_ann)
        excess_out[f"daily_excess_mean_{label}"] = extra["daily_excess_mean"]
        excess_out[f"information_ratio_{label}"] = extra["information_ratio"]
        excess_out[f"excess_max_drawdown_{label}"] = extra["excess_max_drawdown"]
        y = regime._yearly_excess(stats["nav"], bench_oos)
        yearly_payload[f"yearly_net_excess_{label}"] = y["yearly_net_excess"]
        yearly_payload[f"yearly_n_days_{label}"] = y["yearly_n_days"]

    ratio = (
        1.0 - execution["target_untradable_count"] / execution["target_total_count"]
        if execution["target_total_count"]
        else None
    )
    execution["tradable_target_ratio"] = ratio
    _write("excess_oos.json", excess_out)
    _write("yearly_excess.json", yearly_payload)
    _write("execution_report.json", execution)
    _write("signal_picks.json", {"picks": picks})

    period_stats = regime._period_perf(decisions, books["100k"]["returns"], bench_rets, oos_days)
    regime_report = {
        "regime_mom_window": regime.REGIME_MOM_WINDOW,
        "regime_vol_short": regime.REGIME_VOL_SHORT,
        "regime_vol_long": regime.REGIME_VOL_LONG,
        "mom_threshold": regime.REGIME_MOM_THRESHOLD,
        "switch_count": int(len(switch_dates)),
        "switch_dates": switch_dates,
        "a_periods": a_periods,
        "b_periods": b_periods,
        "n_decisions": int(len(decisions)),
        "regime_decision_log": decisions,
        "A_period_return": period_stats.get("A_period_return"),
        "A_period_excess": period_stats.get("A_period_excess"),
        "A_period_n_days": period_stats.get("A_period_n_days"),
        "B_period_return": period_stats.get("B_period_return"),
        "B_period_excess": period_stats.get("B_period_excess"),
        "B_period_n_days": period_stats.get("B_period_n_days"),
        "expression_a": EXPRESSION_A,
        "expression_b": EXPRESSION_B,
        "regime_rule": (
            "index_mom_63d>0 且 index_vol_63d<index_vol_252d → 下一期B；否则A；"
            "252日历史不足或字段非有限→A"
        ),
        "a_strategy": "EP_Qlib_Delta",
        "b_strategy": "VWAP_MOM",
    }
    _write("regime_report.json", regime_report)

    coverage = {
        "close_oos_coverage": regime._coverage(close_w, members, oos_days),
        "vwap_oos_coverage": regime._coverage(vwap_w, members, oos_days),
        "raw_open_oos_coverage": regime._coverage(raw_open, members, oos_days),
        "raw_close_oos_coverage": regime._coverage(raw_close, members, oos_days),
        "unparsed_membership_lines": int(bad_lines),
        "announcement_alignment": "UNVERIFIED",
    }
    _write("coverage_report.json", coverage)
    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)

    baseline = _read_baseline_excess()
    s1 = excess_out.get("annual_net_excess_100k")
    s2 = excess_out.get("annual_net_excess_200k")
    y100 = yearly_payload.get("yearly_net_excess_100k") or {}
    y200 = yearly_payload.get("yearly_net_excess_200k") or {}
    n100 = yearly_payload.get("yearly_n_days_100k") or {}
    y2025_100 = y100.get("2025")
    y2025_200 = y200.get("2025")
    n2025 = n100.get("2025")
    both_reports = (
        reports_ok
        and (OUT / "portfolio_oos_100k.json").exists()
        and (OUT / "portfolio_oos_200k.json").exists()
    )
    s17 = regime._s17_ok(decisions)
    # 与原 REGIME 包同一套机械门槛，便于对照；本包是替换 A 的试验，不自动取代原策略。
    checks = {
        "S1": s1 is not None and s1 > 0.10,
        "S2": s2 is not None and s2 > 0.10,
        "S3": y2025_100 is not None and np.isfinite(y2025_100) and y2025_100 > 0,
        "S4": y2025_200 is not None and np.isfinite(y2025_200) and y2025_200 > 0,
        "S5": (books["100k"]["sharpe"] or float("nan")) >= 0.20,
        "S6": (books["200k"]["sharpe"] or float("nan")) >= 0.20,
        "S7": execution["lot_violations"] == 0,
        "S8": execution["fee_missing_count"] == 0,
        "S9": execution["negative_cash_days"] == 0,
        "S10": execution["non_t1_open_trades"] == 0,
        "S11": (execution.get("tradable_target_ratio") is not None)
        and (1.0 - execution["tradable_target_ratio"] <= 0.05),
        "S12": benchmark_missing == 0,
        "S13": int(books["100k"]["n_rebalance_days"]) >= 40,
        "S14": int(books["100k"]["n_daily_returns"]) == 956,
        "S15": int(n2025 or 0) == 243,
        "S16": bool(both_reports),
        "S17": bool(s17),
        "S18": bool(forward_ok),
    }
    veto = [k for k, ok in checks.items() if not ok]
    gate = {
        "gate": GATE_NAME,
        "status": "FAIL" if veto else "PASS",
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "checks": {k: bool(v) for k, v in checks.items()},
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "baseline_package": "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        "annual_net_excess_100k": s1,
        "annual_net_excess_200k": s2,
        "baseline_annual_net_excess_100k": baseline.get("annual_net_excess_100k"),
        "baseline_annual_net_excess_200k": baseline.get("annual_net_excess_200k"),
    }
    _write("gate.json", gate)
    _write("gate_regime_index_mom_volfilter_epdelta.json", gate)

    _write(
        "run_meta.json",
        {
            "package": PACKAGE,
            "candidate": CANDIDATE,
            "expression_a": EXPRESSION_A,
            "expression_b": EXPRESSION_B,
            "a_strategy": "EP_Qlib_Delta",
            "b_strategy": "VWAP_MOM",
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
            "oos": [OOS_START, OOS_END],
            "note": "只替换 A；B、切换规则、账本与原 REGIME 包对齐。不写 mlruns，不加控制台。",
        },
    )

    def _fmt(val) -> str:
        if val is None or (isinstance(val, float) and not np.isfinite(val)):
            return "null"
        if isinstance(val, float):
            return f"{val:.6f}"
        return str(val)

    report_lines = [
        f"# {PACKAGE}",
        "",
        "## 冻结规格摘要",
        f"- 候选名: {CANDIDATE}",
        "- A: EP_Qlib_Delta（EP 分数 Top10 等权；宇宙=CSI300 PIT ∩ 未停牌 ∩ 有限 EP）",
        f"- B: `{EXPRESSION_B}`（与原 REGIME 包相同）",
        "- Regime: mom>0 且 vol63<vol252 → 下一期 B，否则 A；窗口缺失 → A",
        f"- 宇宙/窗口: CSI300 PIT；OOS {OOS_START}~{OOS_END}",
        "- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100",
        "- 执行账本复用原 REGIME 包；不写 mlruns；不加控制台列表",
        "- Paper=NO；Live=NO；Forward 未改（见 gate.forward_unchanged）",
        "",
        "## Gate 标准（机械，对齐原 REGIME 包）",
        "- S1/S2 annual_net_excess_100k/200k >0.10",
        "- S3/S4 2025 yearly_net_excess >0",
        "- S5/S6 sharpe≥0.20",
        "- S7–S12 执行与基准完整性",
        "- S13 n_rebalance≥40；S14 n_daily_returns=956；S15 2025 n_days=243",
        "- S16 两档报告均生成；S17 regime 决策字段完整；S18 Forward 未改",
        "",
        "## Gate 结果（机械填写）",
        f"- status: {gate['status']}",
        f"- veto_reasons: {veto}",
        f"- checks: {json.dumps(gate['checks'], ensure_ascii=False)}",
        "",
        "## 关键数字",
        f"- annual_net_excess_100k: {_fmt(s1)}",
        f"- annual_net_excess_200k: {_fmt(s2)}",
        f"- 原 REGIME annual_net_excess_100k: {_fmt(baseline.get('annual_net_excess_100k'))}",
        f"- 原 REGIME annual_net_excess_200k: {_fmt(baseline.get('annual_net_excess_200k'))}",
        f"- sharpe_100k: {_fmt(books['100k']['sharpe'])}",
        f"- sharpe_200k: {_fmt(books['200k']['sharpe'])}",
        f"- switch_count: {len(switch_dates)}",
        f"- a_periods: {a_periods}",
        f"- b_periods: {b_periods}",
        f"- n_rebalance_days: {books['100k']['n_rebalance_days']}",
        f"- n_daily_returns: {books['100k']['n_daily_returns']}",
        f"- A_period_return/excess: {_fmt(period_stats.get('A_period_return'))} / {_fmt(period_stats.get('A_period_excess'))}",
        f"- B_period_return/excess: {_fmt(period_stats.get('B_period_return'))} / {_fmt(period_stats.get('B_period_excess'))}",
        f"- yearly_net_excess_100k: {json.dumps(_jsonable(y100), ensure_ascii=False)}",
        f"- yearly_net_excess_200k: {json.dumps(_jsonable(y200), ensure_ascii=False)}",
        f"- forward_unchanged: {forward_ok}",
        "",
        "## 缺口",
        "- announcement_alignment: 不可验证（标 UNVERIFIED）",
        "- 本包是替换 A 的 OOS 试验，不自动取代原 REGIME，也不进入 Paper/Live",
    ]
    (OUT / "REPORT.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT} gate={gate['status']}", flush=True)


if __name__ == "__main__":
    main()
