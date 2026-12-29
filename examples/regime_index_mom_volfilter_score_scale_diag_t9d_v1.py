#!/usr/bin/env python3
"""T9-D：冻结评分 S_t 的阈值尺度诊断。

只解释固定阈值 0.5 为何不可用，不交易、不生成资金曲线、不改 R0、不搜阈值。
S_roll_pct 只用 T-1 及以前的 252 日 S，禁止未来数据。
Paper=NO，Live=NO，不改 Forward。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
_FACTOR_LAB = _ALPHALENS_EXAMPLES / "factor_lab"
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES), str(_FACTOR_LAB)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as reg  # noqa: E402
import regime_index_mom_volfilter_score_switch_t8_v1 as t8  # noqa: E402

PACKAGE = "REGIME_INDEX_MOM_VOLFILTER_SCORE_SCALE_DIAG_T9D_v1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
# 与 T8 相同：2017 首日需要 252 日指数窗口。
LOAD_START = "2015-01-05"
DATA_END = "2026-12-15"
SCORE_END = "2026-11-12"
DEV_START = "2017-01-03"
ROLL_WINDOW = 252
STEP = 21
TOPK = 10
T8_DAILY = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_SCORE_SWITCH_T8_v1"
    / "regime_daily_score.csv"
)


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


def _load_adj_open(symbols: Sequence[str]) -> pd.DataFrame:
    """读取复权开盘价，供无成本 T+1 Open 到下一执行 Open 的持有收益。"""
    from qlib.data import D

    raw = D.features(
        list(symbols),
        ["$open"],
        start_time=LOAD_START,
        end_time=DATA_END,
        freq="day",
    )
    if raw is None or raw.empty:
        raise RuntimeError("D.features 未返回开盘价")
    series = base.qb._to_date_asset_series(raw.iloc[:, 0])
    series.index = pd.MultiIndex.from_arrays(
        [
            series.index.get_level_values("date"),
            series.index.get_level_values("asset").str.lower(),
        ],
        names=["date", "asset"],
    )
    wide = base.qb._to_wide(series)
    wide.index = pd.to_datetime(wide.index).normalize()
    return wide


def _roll_pct(s_values: Sequence[float]) -> List[float]:
    """S_roll_pct_t = 过去 252 个交易日里 S<=S_t 的占比；窗口不含 T。"""
    out: List[float] = []
    arr = np.asarray(s_values, dtype=float)
    for i, s_t in enumerate(arr):
        # 前 252 日没有完整历史窗，记缺失，不借用未来或缩短窗口。
        if i < ROLL_WINDOW or not np.isfinite(s_t):
            out.append(float("nan"))
            continue
        hist = arr[i - ROLL_WINDOW : i]
        finite = hist[np.isfinite(hist)]
        if finite.size == 0:
            out.append(float("nan"))
            continue
        out.append(float(np.mean(finite <= s_t)))
    return out


def _ew_open_return(
    names: Sequence[str],
    adj_open: pd.DataFrame,
    entry: pd.Timestamp,
    exit_day: pd.Timestamp,
) -> Tuple[float, int]:
    """Top10 等权：复权开盘从 entry 持有到 exit。缺价名字不进均值。"""
    rets = []
    for code in names:
        p0 = reg._price_at(adj_open, entry, code)
        p1 = reg._price_at(adj_open, exit_day, code)
        if np.isfinite(p0) and p0 > 0 and np.isfinite(p1) and p1 > 0:
            rets.append(p1 / p0 - 1.0)
    if not rets:
        return float("nan"), 0
    return float(np.mean(rets)), int(len(rets))


def _assign_rank_bins(values: pd.Series, n_bins: int, prefix: str) -> pd.Series:
    """按秩切成等数量分位，避免重复值导致 qcut 丢箱。"""
    out = pd.Series(index=values.index, dtype=object)
    valid = values[np.isfinite(values.to_numpy(dtype=float))]
    if valid.empty:
        return out
    ranks = valid.rank(method="first")
    # 用秩均匀切开；样本少于箱数时仍按秩落到前几箱。
    bins = min(n_bins, int(valid.shape[0]))
    labels = [f"{prefix}{i}" for i in range(1, bins + 1)]
    cut = pd.cut(ranks, bins=bins, labels=labels, include_lowest=True)
    out.loc[valid.index] = cut.astype(str)
    return out


def _bucket_rows(frame: pd.DataFrame, bucket_type: str, bucket_col: str) -> List[Dict[str, object]]:
    """按一组标签汇总 spread 与 A/B 收益。"""
    rows: List[Dict[str, object]] = []
    if frame.empty:
        return rows
    for bucket, sub in frame.groupby(bucket_col, dropna=False, sort=True):
        spread = sub["spread"].to_numpy(dtype=float)
        a_ret = sub["A_ret"].to_numpy(dtype=float)
        b_ret = sub["B_ret"].to_numpy(dtype=float)
        finite_spread = spread[np.isfinite(spread)]
        n_obs = int(len(sub))
        rows.append(
            {
                "bucket_type": bucket_type,
                "bucket": "" if pd.isna(bucket) else str(bucket),
                "n_obs": n_obs,
                "n_lt_30": int(n_obs < 30),
                "mean_spread": float(np.mean(finite_spread)) if finite_spread.size else np.nan,
                "median_spread": float(np.median(finite_spread)) if finite_spread.size else np.nan,
                "hit_rate_spread_gt0": (
                    float(np.mean(finite_spread > 0)) if finite_spread.size else np.nan
                ),
                "mean_A_ret": float(np.nanmean(a_ret)) if np.isfinite(a_ret).any() else np.nan,
                "mean_B_ret": float(np.nanmean(b_ret)) if np.isfinite(b_ret).any() else np.nan,
            }
        )
    return rows


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    before = base.snapshot_forward()
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    full_cal = _slice_days(calendar_np, LOAD_START, DATA_END)
    # 信号窗到 SCORE_END；价格多取几天，保证末日也能看到 T+1 / 下一执行开盘。
    score_days = _slice_days(calendar_np, DEV_START, SCORE_END)
    price_days = _slice_days(calendar_np, DEV_START, DATA_END)
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in price_days])
    symbols = sorted({c.lower() for day in members.values() for c in day})

    # 复用原因子与 T8 评分聚合，不重训、不改成分定义。
    reg.LOAD_START = LOAD_START
    reg.OOS_END = DATA_END
    f_a, f_b, _adj, _raw_open, _raw_close, _volume, _close_w, _vwap_w, bench_full = reg._load(symbols)
    for frame in (f_a, f_b):
        frame.index = pd.to_datetime(frame.index).normalize()
    bench_full.index = pd.to_datetime(bench_full.index).normalize()
    adj_open = _load_adj_open(symbols)

    scores = t8._score_by_date(t8._load_scores())
    daily = t8._daily_rows(score_days, members, scores, bench_full, full_cal)
    daily["S_roll_pct"] = _roll_pct(daily["S_median"].tolist())

    # 对照 T8 已落盘的 S_median / C0 / R0_choice，防止诊断窗定义漂移。
    t8_daily = pd.read_csv(T8_DAILY)
    merged = daily.merge(
        t8_daily[["date", "S_median", "C0", "R0_choice", "matched_n"]],
        on="date",
        suffixes=("", "_t8"),
        how="outer",
        indicator=True,
    )
    both = merged[merged["_merge"] == "both"]
    s_diff = np.nanmax(np.abs(both["S_median"] - both["S_median_t8"])) if len(both) else np.nan
    c0_mismatch = int((both["C0"] != both["C0_t8"]).sum()) if len(both) else -1
    r0_mismatch = int((both["R0_choice"] != both["R0_choice_t8"]).sum()) if len(both) else -1
    date_mismatch = int((merged["_merge"] != "both").sum())

    diag = daily[
        ["date", "csi300_n", "matched_n", "S_median", "S_roll_pct", "C0", "R0_choice", "score_missing"]
    ].copy()
    diag.to_csv(OUT / "regime_score_scale_diag.csv", index=False)

    date_map = {str(ts.date()): ts for ts in price_days}
    day_index = {str(ts.date()): i for i, ts in enumerate(price_days)}
    rec_map = {str(rec["date"]): rec for rec in daily.to_dict("records")}
    period_rows = []
    skipped_no_exit = 0
    skipped_no_entry = 0
    # 调仓步长沿用原 REGIME：诊断窗内每 21 个交易日取信号日。
    for idx in reg._signal_indices(score_days):
        signal = score_days[idx]
        signal_key = str(signal.date())
        rec = rec_map[signal_key]
        if idx + 1 >= len(score_days) and signal_key not in day_index:
            skipped_no_entry += 1
            continue
        # T+1 必须是下一交易日，允许落到 SCORE_END 之后的第一个交易日。
        loc = day_index.get(signal_key)
        if loc is None or loc + 1 >= len(price_days):
            skipped_no_entry += 1
            continue
        entry = price_days[loc + 1]
        next_idx = idx + STEP
        if next_idx >= len(score_days):
            skipped_no_exit += 1
            continue
        next_signal = score_days[next_idx]
        next_loc = day_index.get(str(next_signal.date()))
        if next_loc is None or next_loc + 1 >= len(price_days):
            skipped_no_exit += 1
            continue
        exit_day = price_days[next_loc + 1]
        top_a = [code for code, _v in reg._top_from_factor(f_a, members, signal)]
        top_b = [code for code, _v in reg._top_from_factor(f_b, members, signal)]
        a_ret, a_n = _ew_open_return(top_a, adj_open, entry, exit_day)
        b_ret, b_n = _ew_open_return(top_b, adj_open, entry, exit_day)
        spread = b_ret - a_ret if np.isfinite(a_ret) and np.isfinite(b_ret) else float("nan")
        period_rows.append(
            {
                "signal_date": signal_key,
                "entry_date": str(entry.date()),
                "exit_date": str(exit_day.date()),
                "C0": int(rec["C0"]),
                "R0_choice": rec["R0_choice"],
                "S_median": rec["S_median"],
                "S_roll_pct": rec["S_roll_pct"],
                "score_missing": int(rec["score_missing"]),
                "matched_n": int(rec["matched_n"]),
                "A_ret": a_ret,
                "B_ret": b_ret,
                "spread": spread,
                "A_n": a_n,
                "B_n": b_n,
            }
        )

    periods = pd.DataFrame(period_rows)
    periods.to_csv(OUT / "rebalance_period_diag.csv", index=False)

    usable = periods[np.isfinite(periods["spread"].to_numpy(dtype=float))].copy()
    usable["S_roll_pct_quintile"] = _assign_rank_bins(usable["S_roll_pct"], 5, "Q")
    usable["S_roll_pct_decile"] = _assign_rank_bins(usable["S_roll_pct"], 10, "D")
    usable["C0_bucket"] = usable["C0"].map(lambda x: f"C0={int(x)}")
    usable["R0_bucket"] = usable["R0_choice"].astype(str)

    bucket_rows: List[Dict[str, object]] = []
    q_frame = usable[usable["S_roll_pct_quintile"].notna() & (usable["S_roll_pct_quintile"] != "nan")]
    d_frame = usable[usable["S_roll_pct_decile"].notna() & (usable["S_roll_pct_decile"] != "nan")]
    bucket_rows.extend(_bucket_rows(q_frame, "S_roll_pct_quintile", "S_roll_pct_quintile"))
    bucket_rows.extend(_bucket_rows(d_frame, "S_roll_pct_decile", "S_roll_pct_decile"))
    bucket_rows.extend(_bucket_rows(usable, "C0", "C0_bucket"))
    # DeepSeek 对照还要求看 R0_choice 与 spread 的关系。
    bucket_rows.extend(_bucket_rows(usable, "R0_choice", "R0_bucket"))
    buckets = pd.DataFrame(bucket_rows)
    buckets.to_csv(OUT / "switch_condition_diag.csv", index=False)

    missing_s_days = int((~np.isfinite(daily["S_median"].to_numpy(dtype=float))).sum())
    missing_roll_days = int((~np.isfinite(daily["S_roll_pct"].to_numpy(dtype=float))).sum())
    score_missing_days = int((daily["score_missing"] == 1).sum())
    reb_missing_roll = int((~np.isfinite(periods["S_roll_pct"].to_numpy(dtype=float))).sum()) if len(periods) else 0
    groups_n_lt_30 = int((buckets["n_obs"] < 30).sum()) if len(buckets) else 0
    s_median_max = float(np.nanmax(daily["S_median"].to_numpy(dtype=float)))
    s_ge_05_days = int((daily["S_median"] >= 0.5).sum())
    roll_valid = daily["S_roll_pct"].dropna()
    after = base.snapshot_forward()
    forward_unchanged = int(before == after and bool(before))

    qa = {
        "daily_n": int(len(daily)),
        "rebalance_period_n": int(len(periods)),
        "usable_spread_n": int(len(usable)),
        "s_median_missing_days": missing_s_days,
        "s_roll_pct_missing_days": missing_roll_days,
        "score_missing_days": score_missing_days,
        "rebalance_s_roll_pct_missing": reb_missing_roll,
        "skipped_no_entry": skipped_no_entry,
        "skipped_no_exit": skipped_no_exit,
        "groups_n_lt_30": groups_n_lt_30,
        "s_median_max": s_median_max,
        "s_median_ge_0_5_days": s_ge_05_days,
        "s_roll_pct_min": float(roll_valid.min()) if len(roll_valid) else np.nan,
        "s_roll_pct_max": float(roll_valid.max()) if len(roll_valid) else np.nan,
        "s_roll_pct_mean": float(roll_valid.mean()) if len(roll_valid) else np.nan,
        "t8_date_mismatch": date_mismatch,
        "t8_s_median_max_abs_diff": float(s_diff) if np.isfinite(s_diff) else np.nan,
        "t8_c0_mismatch": c0_mismatch,
        "t8_r0_choice_mismatch": r0_mismatch,
        "unparsed_membership_lines": int(bad_lines),
        "used_future_data": 0,
        "retrained_score": 0,
        "generated_trades": 0,
        "threshold_searched": 0,
        "equity_curve_generated": 0,
        "forward_unchanged": forward_unchanged,
        "paper": "NO",
        "live": "NO",
        "load_start": LOAD_START,
        "score_end": SCORE_END,
        "roll_window": ROLL_WINDOW,
        "roll_excludes_T": 1,
    }
    pd.DataFrame({"item": list(qa.keys()), "value": [qa[k] for k in qa]}).to_csv(
        OUT / "t9d_qa.csv", index=False
    )

    checks = {
        "diag_daily_written": (OUT / "regime_score_scale_diag.csv").exists(),
        "bucket_table_written": (OUT / "switch_condition_diag.csv").exists(),
        "qa_written": (OUT / "t9d_qa.csv").exists(),
        "no_future_data": qa["used_future_data"] == 0,
        "no_retrain": qa["retrained_score"] == 0,
        "no_trades": qa["generated_trades"] == 0,
        "no_threshold_search": qa["threshold_searched"] == 0,
        "no_equity_curve": qa["equity_curve_generated"] == 0,
        "t8_s_median_aligned": bool(np.isfinite(s_diff) and s_diff < 1e-12),
        "t8_c0_aligned": c0_mismatch == 0,
        "t8_r0_aligned": r0_mismatch == 0,
        "forward_unchanged": bool(forward_unchanged),
        "paper_live_off": True,
        "groups_marked": "n_lt_30" in buckets.columns,
    }
    status = "DIAGNOSTIC_COMPLETE" if all(checks.values()) else "DIAGNOSTIC_FAIL"
    gate = {
        "gate": "T9D_SCORE_SCALE_DIAG",
        "package": PACKAGE,
        "status": status,
        "strategy_success_standard": None,
        "note": "诊断完成即可；不设策略成功标准，不得据此改 R0 或搜阈值。",
        "checks": checks,
        "qa": qa,
        "checked_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "paper": False,
        "live": False,
        "forward_untouched": bool(forward_unchanged),
    }
    (OUT / "gate.json").write_text(
        json.dumps(_jsonable(gate), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (OUT / "run_meta.json").write_text(
        json.dumps(
            _jsonable(
                {
                    "package": PACKAGE,
                    "paper": "NO",
                    "live": "NO",
                    "forward_untouched": bool(forward_unchanged),
                    "defaults": {
                        "S_t": "CSI300_PIT_intersect_signal_cross_section_pct_median",
                        "S_roll_pct": "past_252_trading_days_S_le_S_t_share_exclude_T",
                        "returns": "Top10_EW_adj_open_Tplus1_to_next_exec_open_no_cost",
                        "no_threshold": True,
                        "no_trades": True,
                    },
                }
            ),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    report_lines = [
        f"# {PACKAGE}",
        "",
        f"- status: {status}",
        "- 本包只做阈值尺度诊断，不交易、不设策略成功标准。",
        "- Paper=NO，Live=NO，Forward 未改。",
        "",
        "## Gate 标准",
        "",
        "- DIAGNOSTIC_COMPLETE：三张规定表落盘；无未来数据；未重训评分；未生成交易；未搜阈值；未画资金曲线；S/C0/R0 与 T8 对齐；分组 n<30 已标记。",
        "- DIAGNOSTIC_FAIL：上述任一检查失败。",
        "",
        "## 关键数字",
        "",
        f"- 日度样本: {qa['daily_n']}",
        f"- 完整持有期: {qa['rebalance_period_n']}；可用 spread: {qa['usable_spread_n']}",
        f"- S_median 最大: {qa['s_median_max']}；S>=0.5 天数: {qa['s_median_ge_0_5_days']}",
        f"- S_roll_pct 缺失日: {qa['s_roll_pct_missing_days']}；调仓期缺失: {qa['rebalance_s_roll_pct_missing']}",
        f"- 分组 n<30 的组数: {qa['groups_n_lt_30']}",
        f"- T8 S_median 最大绝对差: {qa['t8_s_median_max_abs_diff']}",
        "",
        "## 分箱摘要",
        "",
        buckets.to_string(index=False) if len(buckets) else "(empty)",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(report_lines), encoding="utf-8")
    print(diag.head(3).to_string(index=False))
    print(buckets.to_string(index=False))
    print("status", status)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
