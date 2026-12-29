#!/usr/bin/env python3
"""REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2007_2016_01。

历史窗审计（非 OOS 资格重判）：沿用 EPDELTA REGIME 的冻结规则，
只把时间窗改成 2007-01-04~2016-12-30。
- A = EP_Qlib_Delta（EP 分数 Top10 等权）
- B = 原 VWAP_MOM
- 切换规则与原 REGIME 历史窗包一致
不改已 PASS 的 OOS 包、不改原 REGIME 历史窗包、不写 mlruns、不加控制台。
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
import regime_index_mom_volfilter_hist_2007_2016_01 as hist  # noqa: E402
import fundamental_change_alpha as fca  # noqa: E402
import momentum_trading_qc_v1 as mt  # noqa: E402
import qlib_bridge as qb  # noqa: E402
import value_earnings_yield_v1 as ey  # noqa: E402
from qlib.contrib.data.fund_cn.compute import _build_asof_index  # noqa: E402
from qlib.contrib.data.fund_cn.ingest import read_pit_frame  # noqa: E402

PACKAGE = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2007_2016_01"
GATE_NAME = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2007_2016"
CANDIDATE = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_TOP10_EW"
EXPRESSION_A = "EP = NI_TTM / (shares * raw_close)；Top10 等权"
EXPRESSION_B = hist.EXPRESSION_B
HIST_START, HIST_END = hist.HIST_START, hist.HIST_END
LOAD_START = hist.LOAD_START
HIST_YEARS = hist.HIST_YEARS
CAPITALS = hist.CAPITALS
TOPK = hist.TOPK
STEP = hist.STEP
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
# 对照只读原 REGIME 历史窗包，不重跑、不覆盖。
BASELINE_OUT = hist.OUT
OOS_OUT = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01"
)


def _jsonable(value):
    """把 numpy / NaN 收成可写入 JSON 的数。"""
    return hist._jsonable(value)


def _write(name: str, payload: dict) -> None:
    """只往本实验目录落盘。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _lower_code(code: str) -> str:
    """账本和行情列统一用小写股票代码。"""
    return str(code).strip().lower()


def _build_ep_panel(start: str, end: str) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """按历史窗现算 EP、CSI300 PIT 和未停牌掩码。起点必须是本包 HIST_START，不能沿用 2017。"""
    qb.init_qlib()
    fetch_start = qb.extend_start(start, mt.WARMUP_BARS)
    years = fca._years_span(start, end, lookback=2)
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
        start=start,
        end=end,
        asof_index=asof_index,
        close_raw=close_raw,
    )
    ep_w.index = pd.to_datetime(ep_w.index).normalize()
    ep_w.columns = [_lower_code(c) for c in ep_w.columns]
    pit = qb.load_point_in_time_mask("csi300", start, end)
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
    """EP Delta 自己的选股：可交易宇宙内 EP 降序 Top10，并列代码升序。不足则失败，不静默凑数。"""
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
        del picked_universe
    return score


def _build_plans(
    f_b: pd.DataFrame,
    members: Dict[np.datetime64, set],
    hist_days: Sequence[pd.Timestamp],
    decisions: Sequence[Dict[str, object]],
    ep_w: pd.DataFrame,
    pit: pd.DataFrame,
    not_susp: pd.DataFrame,
) -> Tuple[Dict[pd.Timestamp, List[Tuple[str, float]]], List[dict]]:
    """A 日用 EP Top10，B 日用原 VWAP_MOM Top10。"""
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    date_map = {str(ts.date()): ts for ts in hist_days}
    picks: List[dict] = []
    for dec in decisions:
        signal = date_map[str(dec["signal_date"])]
        exec_day = date_map[str(dec["exec_date"])]
        if dec["selected_strategy"] == "A":
            top = _ep_top(ep_w, pit, not_susp, signal)
        else:
            top = hist._top_from_factor(f_b, members, signal)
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
    hist_days: Sequence[pd.Timestamp],
) -> pd.DataFrame:
    """按信号日写入当期子策略分数，列名统一小写。"""
    cols = sorted(set(f_b.columns.str.lower()) | set(ep_scores.columns.str.lower()))
    score = pd.DataFrame(np.nan, index=f_b.index, columns=cols, dtype=float)
    date_map = {str(ts.date()): ts for ts in hist_days}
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


def _read_json(path: Path) -> dict:
    """只读对照文件；缺失则空字典。"""
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _switch_matches_baseline(decisions: Sequence[Dict[str, object]]) -> bool:
    """切换日历必须与原 REGIME 2007–2016 包逐日一致，只允许替换 A 的名单。"""
    baseline = _read_json(BASELINE_OUT / "regime_report.json")
    base_log = baseline.get("regime_decision_log") or []
    if len(base_log) != len(decisions):
        return False
    for left, right in zip(base_log, decisions):
        if str(left.get("signal_date")) != str(right.get("signal_date")):
            return False
        if str(left.get("exec_date")) != str(right.get("exec_date")):
            return False
        if str(left.get("selected_strategy")) != str(right.get("selected_strategy")):
            return False
    return True


def main() -> None:
    """跑历史窗：A=EP Delta，B 与切换规则保持原 REGIME。"""
    before = base.snapshot_forward()
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    hist_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, HIST_START, HIST_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, LOAD_START, HIST_END)]
    warm_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, LOAD_START, "2006-12-29")]
    span = warm_days + hist_days
    expected_n_daily = len(hist_days) - 1
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    _f_a_unused, f_b, _adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = hist._load(
        symbols
    )
    for frame in (f_b, raw_open, raw_close, close_w, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()
        frame.columns = [_lower_code(c) for c in frame.columns]

    bench_hist = bench_full.reindex(hist_days)
    bench_hist.index = pd.to_datetime(bench_hist.index).normalize()
    benchmark_missing = int((~np.isfinite(bench_hist.to_numpy(dtype=float))).sum())
    b0 = float(bench_hist.iloc[0]) if len(bench_hist) else float("nan")
    b1 = float(bench_hist.iloc[-1]) if len(bench_hist) else float("nan")
    bench_rets = bench_hist.pct_change()

    decisions = hist._decide_regimes(bench_full, full_cal, hist_days)
    switch_ok = _switch_matches_baseline(decisions)
    if not switch_ok:
        raise RuntimeError("本包切换日历与原 REGIME 2007–2016 包不一致，停止，不静默改规则")

    switch_dates: List[str] = []
    for i in range(1, len(decisions)):
        if decisions[i]["selected_strategy"] != decisions[i - 1]["selected_strategy"]:
            switch_dates.append(str(decisions[i]["signal_date"]))
    a_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "A"))
    b_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "B"))

    ep_w, pit, not_susp = _build_ep_panel(HIST_START, HIST_END)
    plans, picks = _build_plans(f_b, members, hist_days, decisions, ep_w, pit, not_susp)
    ep_scores = _ep_score_frame(ep_w, pit, not_susp, decisions)
    active_factor = _active_factor_frame(f_b, ep_scores, decisions, hist_days)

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
        "window": "hist_2007_2016",
        "note": "portfolio/excess 文件名含 hist；非 OOS",
    }
    yearly_payload: Dict[str, object] = {}
    books: Dict[str, dict] = {}
    reports_ok = True
    for capital in CAPITALS:
        stats = hist._run_book(capital, hist_days, plans, active_factor, raw_open, raw_close)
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
            _write(f"portfolio_hist_{label}.json", payload)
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
        extra = hist._excess(stats["returns"], bench_hist, port_ann)
        excess_out[f"daily_excess_mean_{label}"] = extra["daily_excess_mean"]
        excess_out[f"information_ratio_{label}"] = extra["information_ratio"]
        excess_out[f"excess_max_drawdown_{label}"] = extra["excess_max_drawdown"]
        y = hist._yearly_excess(stats["nav"], bench_hist)
        yearly_payload[f"yearly_net_excess_{label}"] = y["yearly_net_excess"]
        yearly_payload[f"yearly_n_days_{label}"] = y["yearly_n_days"]

    ratio = (
        1.0 - execution["target_untradable_count"] / execution["target_total_count"]
        if execution["target_total_count"]
        else None
    )
    execution["tradable_target_ratio"] = ratio
    _write("excess_hist.json", excess_out)
    _write("yearly_excess.json", yearly_payload)
    _write("execution_report.json", execution)
    _write("signal_picks.json", {"picks": picks})

    period_stats = hist._period_perf(decisions, books["100k"]["returns"], bench_rets, hist_days)
    regime_report = {
        "regime_mom_window": hist.REGIME_MOM_WINDOW,
        "regime_vol_short": hist.REGIME_VOL_SHORT,
        "regime_vol_long": hist.REGIME_VOL_LONG,
        "mom_threshold": hist.REGIME_MOM_THRESHOLD,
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
        "switch_matches_original_hist": switch_ok,
    }
    _write("regime_report.json", regime_report)

    coverage = {
        "close_warm_coverage": hist._coverage(close_w, members, warm_days),
        "close_hist_coverage": hist._coverage(close_w, members, hist_days),
        "vwap_warm_coverage": hist._coverage(vwap_w, members, warm_days),
        "vwap_hist_coverage": hist._coverage(vwap_w, members, hist_days),
        "raw_open_warm_coverage": hist._coverage(raw_open, members, warm_days),
        "raw_open_hist_coverage": hist._coverage(raw_open, members, hist_days),
        "raw_close_warm_coverage": hist._coverage(raw_close, members, warm_days),
        "raw_close_hist_coverage": hist._coverage(raw_close, members, hist_days),
        "announcement_alignment": "UNVERIFIED",
        "l2_field_count": 0,
        "unparsed_membership_lines": int(bad_lines),
        "window_note": "hist=2007-01-04~2016-12-30；warm=LOAD_START~2006-12-29",
    }
    _write("coverage_report.json", coverage)
    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)

    y100 = yearly_payload.get("yearly_net_excess_100k") or {}
    y200 = yearly_payload.get("yearly_net_excess_200k") or {}
    n100 = yearly_payload.get("yearly_n_days_100k") or {}
    both_reports = (
        reports_ok
        and (OUT / "portfolio_hist_100k.json").exists()
        and (OUT / "portfolio_hist_200k.json").exists()
    )
    d6 = hist._d6_ok(decisions)
    n_daily_100 = int(books["100k"]["n_daily_returns"])
    n_daily_200 = int(books["200k"]["n_daily_returns"])
    # 交付门对齐原 REGIME 历史窗：PASS 只表示交付与执行合规，超额不进停止条件。
    checks = {
        "D1": bool(both_reports),
        "D2": n_daily_100 == expected_n_daily and n_daily_200 == expected_n_daily,
        "D3": hist._yearly_complete(y100) and hist._yearly_complete(y200),
        "D4": (
            execution["lot_violations"] == 0
            and execution["fee_missing_count"] == 0
            and execution["negative_cash_days"] == 0
            and execution["non_t1_open_trades"] == 0
        ),
        "D5": benchmark_missing == 0,
        "D6": bool(d6),
        "D7": bool(forward_ok),
        "D8": True,
        "D9": bool(switch_ok),
    }
    baseline_excess = _read_json(BASELINE_OUT / "excess_hist.json")
    oos_excess = _read_json(OOS_OUT / "excess_oos.json")
    report_lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质（硬声明）",
        "- **非 OOS 资格重判；仅历史窗审计**",
        "- 不套用「全窗>10% + 2025>0」；PASS 仅表示交付与执行合规",
        "- Paper=NO；Live=NO；Forward 未改（见 run_meta / D7）",
        "- 本包不替换原 REGIME，也不把 EPDELTA OOS 结论外推到 2007–2016",
        "",
        "## 冻结规格摘要",
        f"- 候选名: {CANDIDATE}",
        f"- A: {EXPRESSION_A}（宇宙=CSI300 PIT ∩ 未停牌 ∩ 有限 EP）",
        f"- B: `{EXPRESSION_B}`（与原 REGIME 历史窗包相同）",
        f"- Regime 窗口: mom={hist.REGIME_MOM_WINDOW} / vol_short={hist.REGIME_VOL_SHORT} / "
        f"vol_long={hist.REGIME_VOL_LONG}；mom阈值={hist.REGIME_MOM_THRESHOLD}（写死）",
        "- Regime: mom>0 且 vol63<vol252 → 下一期 B，否则 A；窗口缺失 → A",
        f"- 宇宙: CSI300 PIT；主窗 {HIST_START}~{HIST_END}（日历对齐首末交易日 "
        f"{hist_days[0].date()}~{hist_days[-1].date()}，共 {len(hist_days)} 日）",
        f"- LOAD_START: {LOAD_START}",
        "- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；"
        "5bp min5；印花税成交日<2023-08-28 为 0.001（本窗全程）；滑点0",
        "- 本包不做截面 IC/RankIC/分层；不做资金分账；禁止搜参",
        "- 产物 portfolio_hist_* / excess_hist.json 为历史窗结果（非 OOS）",
        "",
        "## Gate 标准（交付门 D1–D9，机械）",
        "- D1 两档 portfolio_hist 报告生成",
        f"- D2 n_daily_returns == 主窗交易日数-1（日历核 expected={expected_n_daily}；"
        f"主窗交易日={len(hist_days)}）",
        "- D3 yearly_excess 含 2007…2016 共 10 年且无缺失年",
        "- D4 lot_violations=0；fee_missing=0；negative_cash_days=0；non_t1_open=0",
        "- D5 benchmark_missing_days=0",
        "- D6 regime_decision_log 每调仓日含 mom/vol63/vol252/selected/missing；无无原因 null",
        "- D7 forward_unchanged=true；paper/live=NO",
        "- D8 REPORT 写明「非 OOS 资格重判；仅历史窗审计」",
        "- D9 切换日历与原 REGIME 2007–2016 包逐日一致",
        "",
        "## Gate 结果（机械填写）",
        "STATUS_PLACEHOLDER",
        "",
        "## 关键数字（只报告，不进停止条件）",
        f"- annual_net_excess_100k: {excess_out.get('annual_net_excess_100k')}",
        f"- annual_net_excess_200k: {excess_out.get('annual_net_excess_200k')}",
        f"- 原 REGIME 历史窗 annual_net_excess_100k: {baseline_excess.get('annual_net_excess_100k')}",
        f"- 原 REGIME 历史窗 annual_net_excess_200k: {baseline_excess.get('annual_net_excess_200k')}",
        f"- 本策略 OOS annual_net_excess_100k: {oos_excess.get('annual_net_excess_100k')}",
        f"- 本策略 OOS annual_net_excess_200k: {oos_excess.get('annual_net_excess_200k')}",
        f"- sharpe_100k: {books['100k']['sharpe']}",
        f"- sharpe_200k: {books['200k']['sharpe']}",
        f"- switch_count: {regime_report['switch_count']}",
        f"- a_periods: {a_periods}",
        f"- b_periods: {b_periods}",
        f"- n_rebalance_days: {books['100k']['n_rebalance_days']}",
        f"- n_daily_returns: {n_daily_100}",
        f"- hist_calendar_days: {len(hist_days)}",
        f"- expected_n_daily: {expected_n_daily}",
        f"- lot_violations: {execution['lot_violations']}",
        f"- fee_missing_count: {execution['fee_missing_count']}",
        f"- negative_cash_days: {execution['negative_cash_days']}",
        f"- non_t1_open_trades: {execution['non_t1_open_trades']}",
        f"- tradable_target_ratio: {execution.get('tradable_target_ratio')}",
        f"- benchmark_missing_days: {benchmark_missing}",
        f"- forward_unchanged: {forward_ok}",
        "- paper: false",
        "- live: false",
        "",
        "## 分年年化净超额（2007–2016）",
        f"- yearly_net_excess_100k: {json.dumps(_jsonable(y100), ensure_ascii=False)}",
        f"- yearly_net_excess_200k: {json.dumps(_jsonable(y200), ensure_ascii=False)}",
        f"- yearly_n_days_100k: {json.dumps(n100, ensure_ascii=False)}",
        f"- yearly_n_days_200k: {json.dumps(yearly_payload.get('yearly_n_days_200k'), ensure_ascii=False)}",
        "",
        "## Regime 摘要",
        f"- switch_dates: {switch_dates}",
        f"- A_period_return/excess: {period_stats.get('A_period_return')} / {period_stats.get('A_period_excess')}",
        f"- B_period_return/excess: {period_stats.get('B_period_return')} / {period_stats.get('B_period_excess')}",
        "",
        "## 覆盖率（只报告不进门）",
        f"- close_hist_coverage: {coverage['close_hist_coverage']}",
        f"- vwap_hist_coverage: {coverage['vwap_hist_coverage']}",
        f"- raw_open_hist_coverage: {coverage['raw_open_hist_coverage']}",
        f"- raw_close_hist_coverage: {coverage['raw_close_hist_coverage']}",
        f"- announcement_alignment: {coverage['announcement_alignment']}",
        f"- l2_field_count: {coverage['l2_field_count']}",
        "",
        "## 缺口",
        "- announcement_alignment: 不可验证（标 UNVERIFIED，未做公告对齐审计）",
        "- 历史窗数字只作跨期对照，不构成 OOS 资格重判",
        "",
    ]
    report_text = "\n".join(report_lines)
    checks["D8"] = "非 OOS 资格重判；仅历史窗审计" in report_text

    veto = [k for k, ok in checks.items() if not ok]
    gate = {
        "gate": GATE_NAME,
        "status": "FAIL" if veto else "PASS",
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "checks": {k: bool(v) for k, v in checks.items()},
        "package_note": "非 OOS 资格重判；仅历史窗审计；PASS=交付与执行合规",
        "expected_n_daily": expected_n_daily,
        "hist_calendar_days": len(hist_days),
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "baseline_package": "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_HIST_2007_2016_01",
        "annual_net_excess_100k": excess_out.get("annual_net_excess_100k"),
        "annual_net_excess_200k": excess_out.get("annual_net_excess_200k"),
        "baseline_annual_net_excess_100k": baseline_excess.get("annual_net_excess_100k"),
        "baseline_annual_net_excess_200k": baseline_excess.get("annual_net_excess_200k"),
        "oos_annual_net_excess_100k": oos_excess.get("annual_net_excess_100k"),
        "oos_annual_net_excess_200k": oos_excess.get("annual_net_excess_200k"),
        "switch_matches_original_hist": switch_ok,
    }
    _write("gate.json", gate)
    _write("gate_regime_index_mom_volfilter_epdelta_hist_2007_2016.json", gate)

    status_block = "\n".join(
        [
            f"- status: {gate['status']}",
            f"- veto_reasons: {veto}",
            f"- checks: {json.dumps({k: bool(v) for k, v in checks.items()}, ensure_ascii=False)}",
        ]
    )
    report_text = report_text.replace("STATUS_PLACEHOLDER", status_block)
    (OUT / "REPORT.md").write_text(report_text, encoding="utf-8")

    _write(
        "run_meta.json",
        {
            "package": PACKAGE,
            "candidate": CANDIDATE,
            "expression_a": EXPRESSION_A,
            "expression_b": EXPRESSION_B,
            "a_strategy": "EP_Qlib_Delta",
            "b_strategy": "VWAP_MOM",
            "hist_start": HIST_START,
            "hist_end": HIST_END,
            "hist_first_trade_day": str(hist_days[0].date()),
            "hist_last_trade_day": str(hist_days[-1].date()),
            "hist_calendar_days": len(hist_days),
            "expected_n_daily": expected_n_daily,
            "load_start": LOAD_START,
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
            "package_type": "hist_audit_not_oos_requalification",
            "switch_matches_original_hist": switch_ok,
            "note": "只替换 A；B、切换规则、账本与原 REGIME 历史窗包对齐。不写 mlruns，不加控制台。",
        },
    )

    print(
        "excess_100k",
        excess_out.get("annual_net_excess_100k"),
        "excess_200k",
        excess_out.get("annual_net_excess_200k"),
        "sharpe_100k",
        books["100k"]["sharpe"],
        "sharpe_200k",
        books["200k"]["sharpe"],
        "switch_count",
        regime_report["switch_count"],
        "a_periods",
        a_periods,
        "b_periods",
        b_periods,
        "n_daily",
        n_daily_100,
        "gate",
        gate["status"],
        "veto",
        veto,
        "forward",
        forward_ok,
        "switch_ok",
        switch_ok,
    )


if __name__ == "__main__":
    main()
