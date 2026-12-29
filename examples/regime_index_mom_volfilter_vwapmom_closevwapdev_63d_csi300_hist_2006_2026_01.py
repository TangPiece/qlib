#!/usr/bin/env python3
"""REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_HIST_2006_2026_01。

长窗历史回测（非 OOS 资格重判）：沿用原 REGIME 冻结规则，
只把时间窗改成 2006-01-04~2026-12-15。
- A = LOW_CLOSE_VWAP_DEV
- B = VWAP_MOM
- 切换规则与 OOS / HIST_2007_2016 包一致
不改已 PASS 的原 REGIME OOS 包、HIST_2007_2016 包、EPDELTA 包。
Paper=NO，Live=NO，不改 EP Forward。不写 mlruns，不搜参。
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
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as oos  # noqa: E402

PACKAGE = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_HIST_2006_2026_01"
GATE_NAME = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_HIST_2006_2026"
CANDIDATE = "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_TOP10_EW"
EXPRESSION_A = hist.EXPRESSION_A
EXPRESSION_B = hist.EXPRESSION_B
# 名义 2006-2026；用户确认从 2006-01-04 起。不用日历末日 2026-12-21。
NOMINAL_WINDOW = "2006-2026"
HIST_START, HIST_END = "2006-01-04", "2026-12-15"
GRID_ANCHOR = "2006-01-04"
LOAD_START = "2005-01-04"
# 分年超额覆盖 2006..2026 共 21 个自然年。
HIST_YEARS = tuple(range(2006, 2027))
CAPITALS = hist.CAPITALS
TOPK = hist.TOPK
STEP = hist.STEP
LOT = hist.LOT
# 预期主窗交易日 / 日收益数；若日历核对不符，以实际交易日数-1 为 expected，不得静默改窗口。
EXPECTED_HIST_DAYS = 5089
EXPECTED_N_DAILY = 5088
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
# 对照只读，不重跑、不覆盖。
OOS_OUT = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01"
)
HIST_2007_OUT = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_HIST_2007_2016_01"
)

# hist_2007 / OOS 模块的 _load 读的是各自全局 LOAD_START / 结束日。
# 只在本进程覆盖，绝不改写冻结源文件里的常量。
hist.LOAD_START = LOAD_START
hist.HIST_END = HIST_END
oos.LOAD_START = LOAD_START
oos.OOS_END = HIST_END


def _jsonable(value):
    """把 numpy / NaN 收成可写入 JSON 的数。"""
    return hist._jsonable(value)


def _write(name: str, payload: dict) -> None:
    """只往本实验目录落盘，不碰对照包。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _lower_code(code: str) -> str:
    """账本和行情列统一用小写股票代码。"""
    return str(code).strip().lower()


def _yearly_excess(nav: pd.Series, bench: pd.Series) -> Dict[str, object]:
    """自然年分年年化净超额（2006–2026）。

    年化 = (期末净值/期初净值)^(252/该年日收益数)-1；
    超额 = 组合年化 − 指数同年口径。
    """
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    rets = nav.pct_change().iloc[1:]
    out_years: Dict[str, float] = {}
    out_n: Dict[str, int] = {}
    for year in HIST_YEARS:
        mask = rets.index.year == year
        yr_rets = rets[mask]
        n = int(len(yr_rets))
        out_n[str(year)] = n
        if n <= 0:
            out_years[str(year)] = float("nan")
            continue
        first_ret = yr_rets.index[0]
        last_ret = yr_rets.index[-1]
        loc = nav.index.get_loc(first_ret)
        start_nav = float(nav.iloc[loc - 1]) if isinstance(loc, int) and loc > 0 else float(nav.loc[first_ret])
        end_nav = float(nav.loc[last_ret])
        port_ann = (
            (end_nav / start_nav) ** (252.0 / n) - 1.0
            if start_nav > 0 and np.isfinite(start_nav) and np.isfinite(end_nav) and end_nav > 0
            else float("nan")
        )
        b0 = float(bench.loc[nav.index[loc - 1]]) if isinstance(loc, int) and loc > 0 else float(bench.loc[first_ret])
        if not np.isfinite(b0):
            b0 = float(bench.reindex([first_ret]).iloc[0]) if first_ret in bench.index else float("nan")
            if isinstance(loc, int) and loc > 0:
                prev = nav.index[loc - 1]
                if prev in bench.index:
                    b0 = float(bench.loc[prev])
        b1 = float(bench.loc[last_ret]) if last_ret in bench.index else float("nan")
        idx_ann = (
            (b1 / b0) ** (252.0 / n) - 1.0
            if n > 0 and b0 > 0 and np.isfinite(b0) and np.isfinite(b1)
            else float("nan")
        )
        out_years[str(year)] = (
            port_ann - idx_ann if np.isfinite(port_ann) and np.isfinite(idx_ann) else float("nan")
        )
    return {"yearly_net_excess": out_years, "yearly_n_days": out_n}


def _yearly_complete(yearly: Dict[str, object]) -> bool:
    """D3：yearly_excess 含 2006…2026 共 21 年且无缺失年。"""
    for year in HIST_YEARS:
        key = str(year)
        if key not in yearly:
            return False
        val = yearly[key]
        if val is None or not (isinstance(val, (int, float, np.floating)) and np.isfinite(float(val))):
            return False
    return len(yearly) >= len(HIST_YEARS)


def _read_json(path: Path) -> dict:
    """只读对照文件；缺失则空字典。"""
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _grid_aligned(
    calendar_np,
    hist_days: Sequence[pd.Timestamp],
    decisions: Sequence[Dict[str, object]],
) -> Tuple[bool, dict]:
    """D9：首信号日=2006-01-04，主窗末日=2026-12-15，21 日网格与 2006-01-04 锚定对齐。"""
    info: Dict[str, object] = {
        "first_hist_day": str(hist_days[0].date()) if hist_days else None,
        "last_hist_day": str(hist_days[-1].date()) if hist_days else None,
        "first_signal_date": str(decisions[0]["signal_date"]) if decisions else None,
        "grid_anchor": GRID_ANCHOR,
        "anchor_offset_trading_days": None,
        "n_signal_mismatch": None,
    }
    if not hist_days or not decisions:
        return False, info
    if str(hist_days[0].date()) != HIST_START:
        return False, info
    if str(hist_days[-1].date()) != HIST_END:
        return False, info
    if str(decisions[0]["signal_date"]) != HIST_START:
        return False, info
    anchor_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, GRID_ANCHOR, HIST_END)]
    if not anchor_days or str(anchor_days[0].date()) != GRID_ANCHOR:
        return False, info
    try:
        offset = anchor_days.index(hist_days[0])
    except ValueError:
        return False, info
    info["anchor_offset_trading_days"] = int(offset)
    if offset % STEP != 0:
        return False, info
    hist_set = {str(ts.date()) for ts in hist_days}
    expected: List[str] = []
    for idx in range(0, len(anchor_days), STEP):
        if idx + 1 >= len(anchor_days):
            continue
        signal = anchor_days[idx]
        exec_day = anchor_days[idx + 1]
        if str(signal.date()) in hist_set and str(exec_day.date()) in hist_set:
            expected.append(str(signal.date()))
    actual = [str(dec["signal_date"]) for dec in decisions]
    mismatch = sum(1 for a, b in zip(actual, expected) if a != b) + abs(len(actual) - len(expected))
    info["n_signal_mismatch"] = int(mismatch)
    info["n_expected_signals"] = int(len(expected))
    info["n_actual_signals"] = int(len(actual))
    return actual == expected, info


def _picks_from_plans(
    decisions: Sequence[Dict[str, object]],
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]],
    hist_days: Sequence[pd.Timestamp],
) -> List[dict]:
    """把执行计划收成信号日 Top10，供 signal_picks 落盘。"""
    date_map = {str(ts.date()): ts for ts in hist_days}
    picks: List[dict] = []
    for dec in decisions:
        exec_day = date_map[str(dec["exec_date"])]
        top = plans.get(exec_day) or []
        picks.append(
            {
                "signal_date": str(dec["signal_date"]),
                "exec_date": str(dec["exec_date"]),
                "selected_strategy": dec["selected_strategy"],
                "top10": [code for code, _v in top],
            }
        )
    return picks


def prepare_hist_inputs() -> dict:
    """加载本包主窗输入：行情、regime 决策、A/B 计划与分数。供研究包与控制台导出共用。"""
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    hist_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, HIST_START, HIST_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, LOAD_START, HIST_END)]
    # 预热段：LOAD_START 到主窗前一日，仅用于覆盖率报告。
    warm_end = str((pd.Timestamp(HIST_START) - pd.Timedelta(days=1)).date())
    warm_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, LOAD_START, warm_end)]
    span = warm_days + hist_days
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    f_a, f_b, _adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = hist._load(symbols)
    for frame in (f_a, f_b, raw_open, raw_close, close_w, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()
        frame.columns = [_lower_code(c) for c in frame.columns]
    bench_full.index = pd.to_datetime(bench_full.index).normalize()
    decisions = hist._decide_regimes(bench_full, full_cal, hist_days)
    plans = hist._build_regime_plans(f_a, f_b, members, hist_days, decisions)
    picks = _picks_from_plans(decisions, plans, hist_days)
    active_factor = hist._active_factor_frame(f_a, f_b, decisions, hist_days)
    active_factor.columns = [_lower_code(c) for c in active_factor.columns]
    bench_hist = bench_full.reindex(hist_days)
    bench_hist.index = pd.to_datetime(bench_hist.index).normalize()
    return {
        "calendar_np": calendar_np,
        "hist_days": hist_days,
        "full_cal": full_cal,
        "warm_days": warm_days,
        "warm_end": warm_end,
        "bad_lines": bad_lines,
        "members": members,
        "f_a": f_a,
        "f_b": f_b,
        "raw_open": raw_open,
        "raw_close": raw_close,
        "close_w": close_w,
        "vwap_w": vwap_w,
        "bench_full": bench_full,
        "bench_hist": bench_hist,
        "decisions": decisions,
        "plans": plans,
        "picks": picks,
        "active_factor": active_factor,
    }


def main() -> None:
    """跑长窗历史回测：A=LOW_CLOSE_VWAP_DEV，B=VWAP_MOM。交付门 D1–D9。"""
    before = base.snapshot_forward()
    prepared = prepare_hist_inputs()
    hist_days = prepared["hist_days"]
    calendar_np = prepared["calendar_np"]
    warm_days = prepared["warm_days"]
    members = prepared["members"]
    bad_lines = prepared["bad_lines"]
    raw_open = prepared["raw_open"]
    raw_close = prepared["raw_close"]
    close_w = prepared["close_w"]
    vwap_w = prepared["vwap_w"]
    bench_hist = prepared["bench_hist"]
    decisions = prepared["decisions"]
    plans = prepared["plans"]
    picks = prepared["picks"]
    active_factor = prepared["active_factor"]

    actual_hist_days = len(hist_days)
    expected_n_daily = actual_hist_days - 1
    calendar_matches_spec = actual_hist_days == EXPECTED_HIST_DAYS and expected_n_daily == EXPECTED_N_DAILY
    if not hist_days:
        raise RuntimeError("主窗交易日为空，停止，不静默改窗口")
    if str(hist_days[0].date()) != HIST_START or str(hist_days[-1].date()) != HIST_END:
        raise RuntimeError(
            f"主窗首末日与冻结规格不符: {hist_days[0].date()}~{hist_days[-1].date()}，停止"
        )

    # 冻结规则：2006-01-04 的 252 日波动窗口不足，首期必须是 A 且 missing=true。
    first = decisions[0]
    if not (
        first.get("regime_window_missing") is True
        and first.get("selected_strategy") == "A"
        and str(first.get("reason")) == "regime_window_missing"
    ):
        raise RuntimeError(f"首期未按 252 日不足走 A: {first}")

    benchmark_missing = int((~np.isfinite(bench_hist.to_numpy(dtype=float))).sum())
    b0 = float(bench_hist.iloc[0]) if len(bench_hist) else float("nan")
    b1 = float(bench_hist.iloc[-1]) if len(bench_hist) else float("nan")
    bench_rets = bench_hist.pct_change()

    grid_ok, grid_info = _grid_aligned(calendar_np, hist_days, decisions)
    if not grid_ok:
        raise RuntimeError(f"21 日网格与 2006-01-04 锚定未对齐: {grid_info}")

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
        "window": "hist_2006_2026",
        "hist_start": HIST_START,
        "hist_end": HIST_END,
        "note": "portfolio/excess 文件名含 hist；非 OOS；长窗从 2006 连续滚动",
    }
    yearly_payload: Dict[str, object] = {}
    books: Dict[str, dict] = {}
    reports_ok = True
    for capital in CAPITALS:
        print("run book", capital, flush=True)
        stats = oos._run_book(capital, hist_days, plans, active_factor, raw_open, raw_close)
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
        y = _yearly_excess(stats["nav"], bench_hist)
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
        "a_strategy": "LOW_CLOSE_VWAP_DEV",
        "b_strategy": "VWAP_MOM",
        "grid_anchor": GRID_ANCHOR,
        "grid_aligned": grid_ok,
        "grid_info": grid_info,
        "first_signal_regime_window_missing": True,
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
        "window_note": (
            f"hist={HIST_START}~{HIST_END}；warm={LOAD_START}~{prepared['warm_end']}；"
            "名义 2006-2026"
        ),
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
    checks = {
        "D1": bool(both_reports),
        "D2": n_daily_100 == expected_n_daily and n_daily_200 == expected_n_daily,
        "D3": _yearly_complete(y100) and _yearly_complete(y200),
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
        "D9": bool(grid_ok),
    }
    oos_excess = _read_json(OOS_OUT / "excess_oos.json")
    hist_2007_excess = _read_json(HIST_2007_OUT / "excess_hist.json")
    d2_note = (
        f"日历核 expected={expected_n_daily}；主窗交易日={actual_hist_days}"
        + (
            ""
            if calendar_matches_spec
            else f"；规格预期主窗={EXPECTED_HIST_DAYS}/n_daily={EXPECTED_N_DAILY}，"
            f"以实际交易日数-1 为 expected，未静默改窗口"
        )
    )
    report_lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质（硬声明）",
        "- **非 OOS 资格重判；仅长窗历史回测**",
        "- 不套用「全窗>10% + 2025>0」；PASS 仅表示交付与执行合规",
        "- Paper=NO；Live=NO；Forward 未改（见 run_meta / D7）",
        "- 本包不替换已冻结的原 REGIME OOS，也不把 OOS 结论外推到本长窗",
        f"- 名义区间 {NOMINAL_WINDOW}，实际主窗 {HIST_START}~{HIST_END}",
        "- 2006-01-04 的 252 日波动窗口不足，首期按冻结规则走 A；这是窗口约束，不是搜参",
        "- 本包 2023-2026 切片不会等于冻结 OOS 数字，因为持仓路径从 2006 连续滚下来",
        "- 对照只读已有 OOS 与 HIST_2007_2016 数字，不重跑、不覆盖",
        "",
        "## 冻结规格摘要",
        f"- 候选名: {CANDIDATE}",
        f"- A: `{EXPRESSION_A}`",
        f"- B: `{EXPRESSION_B}`",
        f"- Regime 窗口: mom={hist.REGIME_MOM_WINDOW} / vol_short={hist.REGIME_VOL_SHORT} / "
        f"vol_long={hist.REGIME_VOL_LONG}；mom阈值={hist.REGIME_MOM_THRESHOLD}（写死）",
        "- Regime: mom>0 且 vol63<vol252 → 下一期 B，否则 A；窗口缺失 → A",
        f"- 宇宙: CSI300 PIT；主窗 {HIST_START}~{HIST_END}（日历对齐首末交易日 "
        f"{hist_days[0].date()}~{hist_days[-1].date()}，共 {actual_hist_days} 日）",
        f"- LOAD_START: {LOAD_START}",
        f"- 21 日网格锚定: {GRID_ANCHOR}；首信号日必须是 {HIST_START}",
        "- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100；lot_floor；"
        "5bp min5；印花税成交日<2023-08-28 为 0.001，之后 0.0005；滑点0",
        "- 本包不做截面 IC/RankIC/分层；不做资金分账；禁止搜参",
        "- 产物 portfolio_hist_* / excess_hist.json 为长窗历史结果（非 OOS）",
        "",
        "## Gate 标准（交付门 D1–D9，机械）",
        "- D1 两档 portfolio_hist 报告生成",
        f"- D2 n_daily_returns == 主窗交易日数-1（{d2_note}）",
        "- D3 yearly_excess 含 2006…2026 共 21 年且无缺失年",
        "- D4 lot_violations=0；fee_missing=0；negative_cash_days=0；non_t1_open=0",
        "- D5 benchmark_missing_days=0",
        "- D6 regime_decision_log 每调仓日含 mom/vol63/vol252/selected/missing；无无原因 null",
        "- D7 forward_unchanged=true；paper/live=NO",
        "- D8 REPORT 含「非 OOS 资格重判」",
        "- D9 首信号日=2006-01-04，主窗末日=2026-12-15，21 日网格与 2006-01-04 锚定对齐",
        "",
        "## Gate 结果（机械填写）",
        "STATUS_PLACEHOLDER",
        "",
        "## 关键数字（只报告，不进停止条件）",
        f"- annual_net_excess_100k: {excess_out.get('annual_net_excess_100k')}",
        f"- annual_net_excess_200k: {excess_out.get('annual_net_excess_200k')}",
        f"- 对照 OOS annual_net_excess_100k: {oos_excess.get('annual_net_excess_100k')}",
        f"- 对照 OOS annual_net_excess_200k: {oos_excess.get('annual_net_excess_200k')}",
        f"- 对照 HIST_2007_2016 annual_net_excess_100k: {hist_2007_excess.get('annual_net_excess_100k')}",
        f"- 对照 HIST_2007_2016 annual_net_excess_200k: {hist_2007_excess.get('annual_net_excess_200k')}",
        f"- sharpe_100k: {books['100k']['sharpe']}",
        f"- sharpe_200k: {books['200k']['sharpe']}",
        f"- final_asset_100k: {books['100k']['final_asset']}",
        f"- final_asset_200k: {books['200k']['final_asset']}",
        f"- switch_count: {regime_report['switch_count']}",
        f"- a_periods: {a_periods}",
        f"- b_periods: {b_periods}",
        f"- n_rebalance_days: {books['100k']['n_rebalance_days']}",
        f"- n_daily_returns: {n_daily_100}",
        f"- hist_calendar_days: {actual_hist_days}",
        f"- expected_n_daily: {expected_n_daily}",
        f"- calendar_matches_spec_5089: {calendar_matches_spec}",
        f"- lot_violations: {execution['lot_violations']}",
        f"- fee_missing_count: {execution['fee_missing_count']}",
        f"- negative_cash_days: {execution['negative_cash_days']}",
        f"- non_t1_open_trades: {execution['non_t1_open_trades']}",
        f"- tradable_target_ratio: {execution.get('tradable_target_ratio')}",
        f"- benchmark_missing_days: {benchmark_missing}",
        f"- first_signal_date: {grid_info.get('first_signal_date')}",
        f"- grid_anchor_offset: {grid_info.get('anchor_offset_trading_days')}",
        f"- forward_unchanged: {forward_ok}",
        "- paper: false",
        "- live: false",
        "",
        "## 分年年化净超额（2006–2026）",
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
        "- 长窗数字只作历史证据，不构成 OOS 资格重判",
        "- 本包 2023-2026 切片不会等于冻结 OOS 数字，因为持仓路径从 2006 连续滚下来",
        "",
    ]
    report_text = "\n".join(report_lines)
    checks["D8"] = "非 OOS 资格重判" in report_text

    veto = [k for k, ok in checks.items() if not ok]
    gate = {
        "gate": GATE_NAME,
        "status": "FAIL" if veto else "PASS",
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "checks": {k: bool(v) for k, v in checks.items()},
        "package_note": "非 OOS 资格重判；仅长窗历史回测；PASS=交付与执行合规",
        "expected_n_daily": expected_n_daily,
        "hist_calendar_days": actual_hist_days,
        "calendar_matches_spec_5089": calendar_matches_spec,
        "spec_expected_hist_days": EXPECTED_HIST_DAYS,
        "spec_expected_n_daily": EXPECTED_N_DAILY,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "hist_start": HIST_START,
        "hist_end": HIST_END,
        "first_signal_date": grid_info.get("first_signal_date"),
        "grid_anchor": GRID_ANCHOR,
        "grid_aligned": grid_ok,
        "annual_net_excess_100k": excess_out.get("annual_net_excess_100k"),
        "annual_net_excess_200k": excess_out.get("annual_net_excess_200k"),
        "oos_annual_net_excess_100k": oos_excess.get("annual_net_excess_100k"),
        "oos_annual_net_excess_200k": oos_excess.get("annual_net_excess_200k"),
        "hist_2007_2016_annual_net_excess_100k": hist_2007_excess.get("annual_net_excess_100k"),
        "hist_2007_2016_annual_net_excess_200k": hist_2007_excess.get("annual_net_excess_200k"),
        "sharpe_100k": books["100k"]["sharpe"],
        "sharpe_200k": books["200k"]["sharpe"],
        "final_asset_100k": books["100k"]["final_asset"],
        "final_asset_200k": books["200k"]["final_asset"],
        "n_rebalance_days": books["100k"]["n_rebalance_days"],
        "n_daily_returns": n_daily_100,
        "switch_count": regime_report["switch_count"],
        "a_periods": a_periods,
        "b_periods": b_periods,
    }
    _write("gate.json", gate)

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
            "a_strategy": "LOW_CLOSE_VWAP_DEV",
            "b_strategy": "VWAP_MOM",
            "nominal_window": NOMINAL_WINDOW,
            "hist_start": HIST_START,
            "hist_end": HIST_END,
            "hist_first_trade_day": str(hist_days[0].date()),
            "hist_last_trade_day": str(hist_days[-1].date()),
            "hist_calendar_days": actual_hist_days,
            "expected_n_daily": expected_n_daily,
            "calendar_matches_spec_5089": calendar_matches_spec,
            "load_start": LOAD_START,
            "grid_anchor": GRID_ANCHOR,
            "grid_aligned": grid_ok,
            "first_signal_date": grid_info.get("first_signal_date"),
            "first_signal_regime_window_missing": True,
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
            "package_type": "hist_long_window_not_oos_requalification",
            "note": (
                "只替换窗口为 2006-01-04~2026-12-15；A/B/切换规则与原 REGIME 冻结包对齐。"
                "不写 mlruns。2006-01-04 因 252 日波动不足首期走 A，不是搜参。"
            ),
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
        "n_rebalance",
        books["100k"]["n_rebalance_days"],
        "final_100k",
        books["100k"]["final_asset"],
        "final_200k",
        books["200k"]["final_asset"],
        "gate",
        gate["status"],
        "veto",
        veto,
        "forward",
        forward_ok,
        "grid_ok",
        grid_ok,
    )


if __name__ == "__main__":
    main()
