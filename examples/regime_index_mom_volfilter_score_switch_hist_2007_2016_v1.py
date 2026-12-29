#!/usr/bin/env python3
"""HIST：用冻结评分规则回看 2007-2016 的 R0/R1/R2/R3。

冻结交付面板从 2017 才开始，因此按 T6 同一冻结模型补出历史分数：
仅用 2005-2014 train 拟合 ridge_delay1_frozen，不改阈值、不搜参。
2007-2014 分数落在评分训练窗内，2015-2016 落在评分验证窗。
本包是历史窗审计，不是新的 OOS 确认。Paper=NO，Live=NO，不改 Forward。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
_FACTOR_LAB = _ALPHALENS_EXAMPLES / "factor_lab"
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES), str(_FACTOR_LAB)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as reg  # noqa: E402
import regime_index_mom_volfilter_score_switch_t8_v1 as t8  # noqa: E402
import stock_cs_direction_t3_v1 as t3  # noqa: E402

PACKAGE = "REGIME_INDEX_MOM_VOLFILTER_SCORE_SWITCH_HIST_2007_2016_v1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
CACHE = (
    _QLIB_EXAMPLES / "factor_lab_output" / "Stock_CS_Direction_T5_v1" / "t5_panel_cache.parquet"
)
FROZEN_PANEL = (
    _QLIB_EXAMPLES / "factor_lab_output" / "Stock_CS_Direction_T6_v1" / "frozen_signal_panel.parquet"
)
# 与既有 HIST_2007_2016 包对齐。
LOAD_START = "2005-01-04"
HIST_START, HIST_END = "2007-01-04", "2016-12-30"
VALID_START, VALID_END = "2015-01-05", "2016-12-30"
CAPITALS = (100_000.0, 200_000.0)
SLIPPAGES = (0.0, 0.0005, 0.0010)
ARMS = ("R0", "R1", "R2", "R3")
FEATURES = list(t3.FEATURES)
# 既有无评分 HIST 包的 R0 数字，只作对账参考。
HIST_R0_REF = {
    "100k": -0.08793883958720683,
    "200k": -0.08499991216662806,
}


def _jsonable(value):
    """把 numpy / NaN 收成可写 JSON 的值。"""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return number if np.isfinite(number) else None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    return value


def _slice_days(calendar_np, start: str, end: str) -> List[pd.Timestamp]:
    return [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, start, end)]


def _rebuild_frozen_scores() -> tuple[pd.DataFrame, Dict[str, object]]:
    """按 T6 冻结口径重放 ridge，不重新选择特征或训练窗。"""
    need_cols = ["qlib_code", "date", "split", "fwd_ret20_delay1"] + FEATURES
    panel = pd.read_parquet(CACHE, columns=need_cols)
    panel["date"] = pd.to_datetime(panel["date"]).dt.normalize()
    work = panel.loc[panel["fwd_ret20_delay1"].notna(), need_cols].copy()
    work["y_rel20_delay1"] = (
        work["fwd_ret20_delay1"] > work.groupby("date")["fwd_ret20_delay1"].transform("median")
    ).astype(int)
    train_mask = work["split"] == "train"
    ridge = Ridge(alpha=1.0, random_state=0)
    ridge.fit(
        work.loc[train_mask, FEATURES].to_numpy(),
        work.loc[train_mask, "y_rel20_delay1"].to_numpy(),
    )
    work["pred_score"] = ridge.predict(work[FEATURES].to_numpy())
    work["code"] = work["qlib_code"].astype(str).str.upper()
    # 与 T6 交付面板相同：按日 average pct rank。
    work["cross_section_pct"] = work.groupby("date")["pred_score"].rank(method="average", pct=True)

    frozen = pd.read_parquet(FROZEN_PANEL, columns=["date", "code", "pred_score", "cross_section_pct"])
    frozen["date"] = pd.to_datetime(frozen["date"]).dt.normalize()
    frozen["code"] = frozen["code"].astype(str).str.upper()
    overlap = work.loc[work["date"] >= pd.Timestamp("2017-01-03"), ["date", "code", "pred_score", "cross_section_pct"]]
    merged = overlap.merge(frozen, on=["date", "code"], suffixes=("_replay", "_frozen"), how="inner")
    score_diff = float(np.nanmax(np.abs(merged["pred_score_replay"] - merged["pred_score_frozen"]))) if len(merged) else np.nan
    pct_diff = (
        float(np.nanmax(np.abs(merged["cross_section_pct_replay"] - merged["cross_section_pct_frozen"])))
        if len(merged)
        else np.nan
    )
    qa = {
        "frozen_train_n": int(train_mask.sum()),
        "replay_2017_overlap_n": int(len(merged)),
        "frozen_panel_n": int(len(frozen)),
        "replay_score_max_abs_diff": score_diff,
        "replay_pct_max_abs_diff": pct_diff,
        "replay_aligned": int(
            np.isfinite(score_diff)
            and np.isfinite(pct_diff)
            and score_diff < 1e-10
            and pct_diff < 1e-10
            and len(merged) == len(frozen)
        ),
    }
    hist = work.loc[
        (work["date"] >= pd.Timestamp(HIST_START)) & (work["date"] <= pd.Timestamp(HIST_END)),
        ["date", "code", "pred_score", "cross_section_pct", "split"],
    ].copy()
    return hist, qa


def _run_segment(
    segment: str,
    days: List[pd.Timestamp],
    daily: pd.DataFrame,
    f_a: pd.DataFrame,
    f_b: pd.DataFrame,
    members,
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
    bench_full: pd.Series,
) -> tuple[list, list, list, list, list]:
    """在给定交易日子集上跑四臂账本。"""
    switch_rows = []
    perf_rows = []
    yearly_rows = []
    ab_rows = []
    cost_rows = []
    daily_use = daily[daily["date"].isin({str(d.date()) for d in days})].copy()
    bench_seg = bench_full.reindex(days)
    bench_rets = bench_seg.pct_change()
    years = list(range(int(str(days[0].year)), int(str(days[-1].year)) + 1))
    for arm in ARMS:
        decisions = t8._decisions_from_daily(daily_use, days, arm)
        switch_count, a_periods, b_periods, slog = t8._switch_stats(decisions)
        for rec in slog:
            rec = dict(rec)
            rec["arm"] = arm
            rec["segment"] = segment
            switch_rows.append(rec)
        plans = reg._build_regime_plans(f_a, f_b, members, days, decisions)
        active = reg._active_factor_frame(f_a, f_b, decisions, days)
        for capital in CAPITALS:
            cap_label = "100k" if capital == 100_000 else "200k"
            for slip in SLIPPAGES:
                stats = t8._run_book_slip(capital, days, plans, active, raw_open, raw_close, slip)
                idx_ann = t8._index_ann(bench_seg, int(stats["n_days"]))
                port_ann = float(stats["annual_return"])
                excess = port_ann - idx_ann if np.isfinite(port_ann) and np.isfinite(idx_ann) else np.nan
                cost_rows.append(
                    {
                        "arm": arm,
                        "capital": cap_label,
                        "segment": segment,
                        "slippage_bp": int(round(slip * 10000)),
                        "annual_net_excess": excess,
                        "sharpe": stats["sharpe"],
                        "max_drawdown": stats["max_drawdown"],
                    }
                )
                if slip != 0.0:
                    continue
                perf_rows.append(
                    {
                        "arm": arm,
                        "capital": cap_label,
                        "segment": segment,
                        "start": str(days[0].date()),
                        "end": str(days[-1].date()),
                        "n_days": stats["n_days"],
                        "n_rebalance": stats["n_rebalance"],
                        "annual_return": stats["annual_return"],
                        "annual_net_excess": excess,
                        "sharpe": stats["sharpe"],
                        "max_drawdown": stats["max_drawdown"],
                        "switch_count": switch_count,
                        "a_periods": a_periods,
                        "b_periods": b_periods,
                        "total_cost": stats["total_cost"],
                        "avg_turnover": stats["avg_turnover"],
                        "lot_violations": stats["lot_violations"],
                        "fee_missing": stats["fee_missing"],
                        "negative_cash_days": stats["negative_cash_days"],
                        "non_t1_open": 0,
                    }
                )
                ymap = t8._yearly(stats["nav"], bench_seg, years)
                year_switch = {y: 0 for y in years}
                year_a = {y: 0 for y in years}
                year_b = {y: 0 for y in years}
                prev_choice = None
                for dec in decisions:
                    y = int(str(dec["signal_date"])[:4])
                    if y not in year_a:
                        continue
                    if dec["selected_strategy"] == "A":
                        year_a[y] += 1
                    else:
                        year_b[y] += 1
                    if prev_choice is not None and dec["selected_strategy"] != prev_choice:
                        year_switch[y] += 1
                    prev_choice = dec["selected_strategy"]
                for y in years:
                    yearly_rows.append(
                        {
                            "arm": arm,
                            "capital": cap_label,
                            "year": y,
                            "segment": segment,
                            "net_excess": ymap[y]["net_excess"],
                            "sharpe": ymap[y]["sharpe"],
                            "switch_count": year_switch[y],
                            "a_periods": year_a[y],
                            "b_periods": year_b[y],
                        }
                    )
                period = reg._period_perf(decisions, stats["returns"], bench_rets, days)
                ab_rows.append(
                    {
                        "arm": arm,
                        "capital": cap_label,
                        "segment": segment,
                        "a_cum_return": period.get("A_period_return"),
                        "a_cum_excess": period.get("A_period_excess"),
                        "b_cum_return": period.get("B_period_return"),
                        "b_cum_excess": period.get("B_period_excess"),
                        "switch_count": switch_count,
                    }
                )
        print("done", segment, arm)
    return switch_rows, perf_rows, yearly_rows, ab_rows, cost_rows


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    before = base.snapshot_forward()
    print("rebuild frozen scores...")
    hist_scores, replay_qa = _rebuild_frozen_scores()
    if not replay_qa["replay_aligned"]:
        raise RuntimeError("冻结评分重放与 2017 交付面板不一致，停止历史窗回测")
    hist_scores.to_parquet(OUT / "hist_frozen_score_panel.parquet", index=False)

    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    full_cal = _slice_days(calendar_np, LOAD_START, HIST_END)
    hist_days = _slice_days(calendar_np, HIST_START, HIST_END)
    valid_days = _slice_days(calendar_np, VALID_START, VALID_END)
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in hist_days])
    symbols = sorted({c.lower() for day in members.values() for c in day})

    # 复用原因子构造；历史窗需要 2005 年起的 252 日指数窗口。
    reg.LOAD_START = LOAD_START
    reg.OOS_END = HIST_END
    f_a, f_b, _adj, raw_open, raw_close, _volume, _close_w, _vwap_w, bench_full = reg._load(symbols)
    for frame in (f_a, f_b, raw_open, raw_close):
        frame.index = pd.to_datetime(frame.index).normalize()
    bench_full.index = pd.to_datetime(bench_full.index).normalize()

    scores = t8._score_by_date(hist_scores.rename(columns={"pred_score": "pred_score"}))
    daily = t8._daily_rows(hist_days, members, scores, bench_full, full_cal)
    daily.to_csv(OUT / "regime_daily_score.csv", index=False)

    all_switch, all_perf, all_yearly, all_ab, all_cost = [], [], [], [], []
    for segment, days in (
        ("hist_2007_2016", hist_days),
        ("valid_2015_2016", valid_days),
    ):
        sw, pf, yr, ab, cs = _run_segment(
            segment, days, daily, f_a, f_b, members, raw_open, raw_close, bench_full
        )
        all_switch.extend(sw)
        all_perf.extend(pf)
        all_yearly.extend(yr)
        all_ab.extend(ab)
        all_cost.extend(cs)

    pd.DataFrame(all_switch).to_csv(OUT / "switch_log.csv", index=False)
    perf = pd.DataFrame(all_perf)
    yearly = pd.DataFrame(all_yearly)
    perf.to_csv(OUT / "backtest_performance.csv", index=False)
    yearly.to_csv(OUT / "yearly_performance.csv", index=False)
    pd.DataFrame(all_ab).to_csv(OUT / "ab_segment_summary.csv", index=False)
    pd.DataFrame(all_cost).to_csv(OUT / "cost_sensitivity.csv", index=False)

    s_max = float(np.nanmax(daily["S_median"].to_numpy(dtype=float)))
    s_ge = int((daily["S_median"] >= t8.S_THRESHOLD).sum())
    after = base.snapshot_forward()
    hist_perf = perf[perf["segment"] == "hist_2007_2016"]
    r0_100 = hist_perf[(hist_perf.arm == "R0") & (hist_perf.capital == "100k")].iloc[0]
    r0_200 = hist_perf[(hist_perf.arm == "R0") & (hist_perf.capital == "200k")].iloc[0]
    qa = {
        **replay_qa,
        "hist_trading_days": int(len(hist_days)),
        "hist_score_days": int(hist_scores["date"].nunique()),
        "daily_n": int(len(daily)),
        "s_median_max": s_max,
        "s_median_ge_0_5_days": s_ge,
        "score_missing_days": int((daily["score_missing"] == 1).sum()),
        "matched_n_mean": float(daily["matched_n"].mean()),
        "R0_hist_choice_B_days": int((daily["R0_choice"] == "B").sum()),
        "R1_hist_choice_B_days": int((daily["R1_choice"] == "B").sum()),
        "R2_hist_choice_B_days": int((daily["R2_choice"] == "B").sum()),
        "R3_hist_choice_B_days": int((daily["R3_choice"] == "B").sum()),
        "r0_100k_excess": float(r0_100["annual_net_excess"]),
        "r0_200k_excess": float(r0_200["annual_net_excess"]),
        "r0_100k_vs_hist_ref": float(r0_100["annual_net_excess"]) - HIST_R0_REF["100k"],
        "r0_200k_vs_hist_ref": float(r0_200["annual_net_excess"]) - HIST_R0_REF["200k"],
        "lot_violations": int(perf["lot_violations"].sum()),
        "fee_missing": int(perf["fee_missing"].sum()),
        "negative_cash_days": int(perf["negative_cash_days"].sum()),
        "unparsed_membership_lines": int(bad_lines),
        "used_future_data_for_switch": 0,
        "retrained_new_model": 0,
        "threshold_searched": 0,
        "score_in_sample_years": "2007-2014",
        "score_valid_years": "2015-2016",
        "forward_unchanged": int(before == after and bool(before)),
        "paper": "NO",
        "live": "NO",
        "note": "历史窗审计；非 OOS 资格重判",
    }
    pd.DataFrame({"item": list(qa.keys()), "value": [qa[k] for k in qa]}).to_csv(
        OUT / "hist_qa.csv", index=False
    )

    checks = {
        "replay_aligned": bool(replay_qa["replay_aligned"]),
        "perf_written": (OUT / "backtest_performance.csv").exists(),
        "no_threshold_search": True,
        "no_new_model": True,
        "execution_clean": qa["lot_violations"] == 0
        and qa["fee_missing"] == 0
        and qa["negative_cash_days"] == 0,
        "forward_unchanged": bool(qa["forward_unchanged"]),
        "paper_live_off": True,
    }
    status = "HIST_AUDIT_COMPLETE" if all(checks.values()) else "HIST_AUDIT_FAIL"
    gate = {
        "gate": "SCORE_SWITCH_HIST_2007_2016",
        "package": PACKAGE,
        "status": status,
        "oos_requalification": False,
        "note": "历史窗审计。2007-2014 评分属于训练窗内分数，不能当作新确认。",
        "checks": checks,
        "qa": qa,
        "checked_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "paper": False,
        "live": False,
        "forward_untouched": bool(qa["forward_unchanged"]),
    }
    (OUT / "gate.json").write_text(json.dumps(_jsonable(gate), ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "run_meta.json").write_text(
        json.dumps(
            _jsonable(
                {
                    "package": PACKAGE,
                    "paper": "NO",
                    "live": "NO",
                    "forward_untouched": bool(qa["forward_unchanged"]),
                    "window": {"start": HIST_START, "end": HIST_END, "load_start": LOAD_START},
                    "score": {
                        "model": "ridge_delay1_frozen",
                        "train": "2005-2014",
                        "threshold": 0.5,
                        "replayed_because_delivery_starts_2017": True,
                    },
                }
            ),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    report = [
        f"# {PACKAGE}",
        "",
        f"- status: {status}",
        "- 非 OOS 资格重判；仅历史窗审计。",
        "- 冻结交付面板从 2017 开始，本包按同一冻结模型补出 2007-2016 分数。",
        "- 2007-2014 分数属于评分训练窗；2015-2016 属于评分验证窗。",
        "- Paper=NO，Live=NO，Forward 未改。",
        "",
        "## 关键数字",
        "",
        f"- 冻结重放对齐: {replay_qa['replay_aligned']}",
        f"- S_median 最大: {s_max}；S>=0.5 天数: {s_ge}",
        f"- R1 选 B 日数: {qa['R1_hist_choice_B_days']}；R2 选 B 日数: {qa['R2_hist_choice_B_days']}",
        "",
        perf.to_string(index=False),
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(report), encoding="utf-8")
    print(perf.to_string(index=False))
    print("status", status)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
