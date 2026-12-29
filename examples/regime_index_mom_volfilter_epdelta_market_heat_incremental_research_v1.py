#!/usr/bin/env python3
"""REGIME_INDEX_MOM_VOLFILTER_EPDELTA_MARKET_HEAT_INCREMENTAL_RESEARCH_v1。

只研究白马冻结的市场冷热，能否解释 EPDELTA 的 A/B 条件收益。
不替换原 Regime，不跑冷热切换账本，不改原包，不搜阈值。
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
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_hist_2006_2026_01 as epdelta  # noqa: E402

PACKAGE = "REGIME_INDEX_MOM_VOLFILTER_EPDELTA_MARKET_HEAT_INCREMENTAL_RESEARCH_v1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
EXAMPLES = _QLIB_EXAMPLES / "factor_lab_output"
ORIG = {
    "W_2023_2026": EXAMPLES / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01",
    "W_2007_2016": EXAMPLES / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2007_2016_01",
    "W_2006_2026": EXAMPLES / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2006_2026_01",
}
WINDOWS = {
    "W_2023_2026": ("2023-01-03", "2026-12-15"),
    "W_2007_2016": ("2007-01-04", "2016-12-30"),
    "W_2006_2026": ("2006-03-14", "2026-12-15"),
}
PUBLISHED_EXCESS_100K = {
    "W_2023_2026": 0.20418624634806481,
    "W_2007_2016": -0.05584620334205004,
    "W_2006_2026": -0.04261619437669628,
}
TEMP_WIN, TEMP_MA, TEMP_RANGE = 220, 5, 60
LOW_SAMPLE = 8
CAPITALS = epdelta.CAPITALS
TOPK = epdelta.TOPK


def _jsonable(value):
    """把 numpy / NaN 收成可写入 JSON 的数。"""
    return epdelta._jsonable(value)


def _write(name: str, payload) -> None:
    """只往本实验目录落盘。"""
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    if isinstance(payload, pd.DataFrame):
        payload.to_csv(path, index=False)
        return
    path.write_text(json.dumps(_jsonable(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def temperature_frame(index_close: pd.Series, dates: Sequence[str]) -> pd.DataFrame:
    """按白马冻结公式生成日频温度；窗口不足记 warmup_fallback。"""
    rows = []
    prev = "warm"
    closes = index_close.copy()
    closes.index = pd.to_datetime(closes.index).normalize()
    series = closes.reindex(pd.to_datetime(list(dates)))
    for i, day in enumerate(dates):
        window = series.iloc[max(0, i - TEMP_WIN + 1) : i + 1].astype(float)
        n_ok = int(window.notna().sum())
        height = np.nan
        warmup = n_ok < TEMP_WIN
        if not warmup:
            w = window.to_numpy()
            mn, mx = np.nanmin(w), np.nanmax(w)
            last5 = w[-TEMP_MA:]
            height = np.nan if mx <= mn else (np.nanmean(last5) - mn) / (mx - mn)
            if np.isfinite(height) and height < 0.20:
                prev = "cold"
            elif np.isfinite(height) and height > 0.90:
                prev = "hot"
            else:
                w60 = w[-TEMP_RANGE:]
                mn60, mx60 = np.nanmin(w60), np.nanmax(w60)
                if mn60 > 0 and mx60 / mn60 > 1.20:
                    prev = "warm"
        rows.append(
            {
                "date": day,
                "temperature": prev,
                "height": None if not np.isfinite(height) else float(height),
                "warmup_fallback": bool(warmup),
                "n_window": n_ok,
            }
        )
    return pd.DataFrame(rows)


def _load_orig_decisions(window: str) -> List[dict]:
    """只读原包调仓决策，不改原文件。"""
    payload = json.loads((ORIG[window] / "regime_report.json").read_text(encoding="utf-8"))
    return list(payload["regime_decision_log"])


def _load_orig_picks(window: str) -> Dict[str, dict]:
    """原包已选 Top10，按信号日索引。"""
    payload = json.loads((ORIG[window] / "signal_picks.json").read_text(encoding="utf-8"))
    picks = payload["picks"] if isinstance(payload, dict) else payload
    return {str(x["signal_date"]): x for x in picks}


def _score_on_signal(frame: pd.DataFrame, ts: pd.Timestamp) -> pd.Series:
    """取信号日截面分数，列名小写。"""
    if ts not in frame.index:
        return pd.Series(dtype=float)
    row = frame.loc[ts]
    row.index = [epdelta._lower_code(c) for c in row.index]
    return row


def _build_ab_maps(prepared: dict, decisions: Sequence[dict]) -> Tuple[dict, dict, dict, dict]:
    """每个原调仓日同时生成 A/B Top10 与分数，不足 Top10 直接失败。"""
    hist_days = prepared["hist_days"]
    date_map = {str(ts.date()): ts for ts in hist_days}
    a_plans, b_plans, a_scores, b_scores = {}, {}, {}, {}
    f_b = prepared["f_b"]
    for dec in decisions:
        sig = date_map[str(dec["signal_date"])]
        exe = date_map[str(dec["exec_date"])]
        a_top = epdelta._ep_top(prepared["ep_w"], prepared["pit"], prepared["not_susp"], sig)
        b_top = epdelta.hist._top_from_factor(f_b, prepared["members"], sig)
        if len(a_top) < TOPK:
            raise RuntimeError(f"A 在 {sig.date()} Top{TOPK} 不足: {len(a_top)}")
        if len(b_top) < TOPK:
            raise RuntimeError(f"B 在 {sig.date()} Top{TOPK} 不足: {len(b_top)}")
        a_plans[exe] = a_top
        b_plans[exe] = b_top
        a_scores[str(dec["signal_date"])] = _score_on_signal(prepared["ep_w"], sig)
        b_scores[str(dec["signal_date"])] = _score_on_signal(f_b, sig)
    return a_plans, b_plans, a_scores, b_scores


def _factor_frame(hist_days: Sequence[pd.Timestamp], scores: Dict[str, pd.Series]) -> pd.DataFrame:
    """把信号日分数写成账本用宽表。"""
    cols = sorted({c for row in scores.values() for c in row.index})
    out = pd.DataFrame(np.nan, index=pd.DatetimeIndex(hist_days), columns=cols, dtype=float)
    for day, row in scores.items():
        ts = pd.Timestamp(day)
        if ts not in out.index:
            continue
        for code, value in row.items():
            if code in out.columns and np.isfinite(value):
                out.at[ts, code] = float(value)
    return out


def _slice_days(all_days: Sequence[pd.Timestamp], start: str, end: str) -> List[pd.Timestamp]:
    """切出窗口交易日。"""
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    return [ts for ts in all_days if s <= ts <= e]


def _period_return(nav: pd.Series, days: Sequence[pd.Timestamp], exec_day: pd.Timestamp, next_exec) -> float:
    """执行日（含）到下一执行日前一日的复合收益。"""
    idx = {ts: i for i, ts in enumerate(days)}
    start = idx[exec_day]
    end = idx[next_exec] - 1 if next_exec is not None else len(days) - 1
    if start <= 0:
        base_nav = float(nav.iloc[0])
    else:
        base_nav = float(nav.iloc[start - 1])
    end_nav = float(nav.iloc[end])
    if base_nav <= 0 or not np.isfinite(base_nav) or not np.isfinite(end_nav):
        return float("nan")
    return end_nav / base_nav - 1.0


def _period_bench(bench: pd.Series, days: Sequence[pd.Timestamp], exec_day: pd.Timestamp, next_exec) -> float:
    """同一持有期的沪深300复合收益。"""
    return _period_return(bench.reindex(days), days, exec_day, next_exec)


def _summarize_book(stats: dict, bench: pd.Series, days: Sequence[pd.Timestamp]) -> dict:
    """从账本结果提取年化、超额、回撤。"""
    n_ret = int(stats["n_daily_returns"])
    b = bench.reindex(days).astype(float)
    b0, b1 = float(b.iloc[0]), float(b.iloc[-1])
    index_ann = (b1 / b0) ** (252.0 / n_ret) - 1.0 if n_ret and b0 > 0 else float("nan")
    port_ann = float(stats["annual_return"])
    return {
        "annual_return": port_ann,
        "annual_net_excess": port_ann - index_ann if np.isfinite(port_ann) and np.isfinite(index_ann) else None,
        "sharpe": float(stats["sharpe"]),
        "max_drawdown": float(stats["account_max_drawdown"]),
        "final_asset": float(stats["final_asset"]),
        "n_daily_returns": n_ret,
        "lot_violations": int(stats["lot_violations"]),
        "fee_missing_count": int(stats["fee_missing_count"]),
        "negative_cash_days": int(stats["negative_cash_days"]),
    }


def _cell_stats(rows: List[dict], key: str) -> dict:
    """一组调仓期的均值/中位数；样本不足标 LOW_SAMPLE。"""
    vals = [float(r[key]) for r in rows if r.get(key) is not None and np.isfinite(r[key])]
    n = len(rows)
    return {
        "n_periods": n,
        "n_days": int(sum(int(r["n_days"]) for r in rows)),
        "mean": float(np.mean(vals)) if vals else None,
        "median": float(np.median(vals)) if vals else None,
        "low_sample": n < LOW_SAMPLE,
    }


def main() -> None:
    """跑三窗 ORIG/A/B 账本，并按冷热汇总条件收益。"""
    before = base.snapshot_forward()
    print("prepare EPDELTA inputs", flush=True)
    prepared = epdelta.prepare_hist_inputs()
    all_days = prepared["hist_days"]
    bench_full = prepared["bench_full"]
    cal_dates = [str(ts.date()) for ts in prepared["full_cal"]]
    temp_df = temperature_frame(bench_full, cal_dates)
    temp_map = dict(zip(temp_df["date"], temp_df["temperature"]))
    warm_map = dict(zip(temp_df["date"], temp_df["warmup_fallback"]))
    _write("temperature_daily.csv", temp_df)

    window_out = {}
    period_rows = []
    pick_mismatch = 0
    warmup_on_signal = 0
    repro = {}

    for window, (start, end) in WINDOWS.items():
        print("window", window, flush=True)
        decisions = _load_orig_decisions(window)
        orig_picks = _load_orig_picks(window)
        days = _slice_days(all_days, start, end)
        if str(days[0].date()) != start or str(days[-1].date()) != end:
            raise RuntimeError(f"{window} 交易日与冻结窗口不符: {days[0].date()}~{days[-1].date()}")
        a_plans, b_plans, a_scores, b_scores = _build_ab_maps(prepared, decisions)
        orig_plans = {}
        orig_scores = {}
        date_map = {str(ts.date()): ts for ts in days}
        for dec in decisions:
            sig = str(dec["signal_date"])
            exe = date_map[str(dec["exec_date"])]
            if warm_map.get(sig, True):
                warmup_on_signal += 1
            selected = str(dec["selected_strategy"])
            a_codes = [c for c, _ in a_plans[exe]]
            b_codes = [c for c, _ in b_plans[exe]]
            orig_top = list(orig_picks[sig]["top10"])
            got = a_codes if selected == "A" else b_codes
            if got != orig_top:
                pick_mismatch += 1
            orig_plans[exe] = a_plans[exe] if selected == "A" else b_plans[exe]
            orig_scores[sig] = a_scores[sig] if selected == "A" else b_scores[sig]

        factors = {
            "ORIG": _factor_frame(days, orig_scores),
            "ALWAYS_A": _factor_frame(days, {str(d["signal_date"]): a_scores[str(d["signal_date"])] for d in decisions}),
            "ALWAYS_B": _factor_frame(days, {str(d["signal_date"]): b_scores[str(d["signal_date"])] for d in decisions}),
        }
        plans = {"ORIG": orig_plans, "ALWAYS_A": a_plans, "ALWAYS_B": b_plans}
        books = {}
        for capital in CAPITALS:
            label = "100k" if capital == 100_000 else "200k"
            for name in ("ORIG", "ALWAYS_A", "ALWAYS_B"):
                print("run", window, name, label, flush=True)
                stats = epdelta._run_book(
                    capital,
                    days,
                    plans[name],
                    factors[name],
                    prepared["raw_open"],
                    prepared["raw_close"],
                )
                books[(name, label)] = stats
                _write(
                    f"{window}_{name}_{label}.json",
                    {
                        k: v
                        for k, v in stats.items()
                        if k not in {"returns", "nav"}
                    },
                )

        bench = prepared["bench_full"]
        summary = {
            name: {
                lab: _summarize_book(books[(name, lab)], bench, days)
                for lab in ("100k", "200k")
            }
            for name in ("ORIG", "ALWAYS_A", "ALWAYS_B")
        }
        published = PUBLISHED_EXCESS_100K[window]
        got_ex = summary["ORIG"]["100k"]["annual_net_excess"]
        repro[window] = {
            "published_annual_net_excess_100k": published,
            "reproduced_annual_net_excess_100k": got_ex,
            "abs_diff": None if got_ex is None else abs(float(got_ex) - published),
            "match": bool(got_ex is not None and abs(float(got_ex) - published) <= 1e-6),
        }

        nav_a = books[("ALWAYS_A", "100k")]["nav"]
        nav_b = books[("ALWAYS_B", "100k")]["nav"]
        nav_o = books[("ORIG", "100k")]["nav"]
        for i, dec in enumerate(decisions):
            exe = date_map[str(dec["exec_date"])]
            nxt = date_map[str(decisions[i + 1]["exec_date"])] if i + 1 < len(decisions) else None
            a_ret = _period_return(nav_a, days, exe, nxt)
            b_ret = _period_return(nav_b, days, exe, nxt)
            o_ret = _period_return(nav_o, days, exe, nxt)
            bmk = _period_bench(bench, days, exe, nxt)
            idx = {ts: j for j, ts in enumerate(days)}
            start_i = idx[exe]
            end_i = idx[nxt] - 1 if nxt is not None else len(days) - 1
            n_days = max(0, end_i - start_i + 1)
            # 首日若无前一日净值，n_days 仍按持有交易日计。
            row = {
                "window": window,
                "signal_date": str(dec["signal_date"]),
                "exec_date": str(dec["exec_date"]),
                "temperature": temp_map.get(str(dec["signal_date"])),
                "orig_selected": str(dec["selected_strategy"]),
                "n_days": n_days,
                "a_return": a_ret,
                "b_return": b_ret,
                "orig_return": o_ret,
                "bench_return": bmk,
                "b_minus_a": None if not (np.isfinite(a_ret) and np.isfinite(b_ret)) else float(b_ret - a_ret),
                "a_excess": None if not (np.isfinite(a_ret) and np.isfinite(bmk)) else float(a_ret - bmk),
                "b_excess": None if not (np.isfinite(b_ret) and np.isfinite(bmk)) else float(b_ret - bmk),
            }
            period_rows.append(row)

        cells = {}
        win_rows = [r for r in period_rows if r["window"] == window]
        for temp in ("cold", "warm", "hot"):
            sub = [r for r in win_rows if r["temperature"] == temp]
            cells[temp] = {
                "a_return": _cell_stats(sub, "a_return"),
                "b_return": _cell_stats(sub, "b_return"),
                "b_minus_a": _cell_stats(sub, "b_minus_a"),
                "a_excess": _cell_stats(sub, "a_excess"),
                "b_excess": _cell_stats(sub, "b_excess"),
                "orig_a": int(sum(1 for r in sub if r["orig_selected"] == "A")),
                "orig_b": int(sum(1 for r in sub if r["orig_selected"] == "B")),
            }
        window_out[window] = {
            "start": start,
            "end": end,
            "n_decisions": len(decisions),
            "books": summary,
            "cells": cells,
            "repro": repro[window],
        }

    period_df = pd.DataFrame(period_rows)
    _write("period_returns.csv", period_df)
    _write("window_summary.json", window_out)

    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)

    def _mean_ba(window: str, temp: str):
        cell = window_out[window]["cells"][temp]["b_minus_a"]
        return cell["mean"], cell["low_sample"], cell["n_periods"]

    oos_hot, oos_hot_low, oos_hot_n = _mean_ba("W_2023_2026", "hot")
    oos_cold, oos_cold_low, oos_cold_n = _mean_ba("W_2023_2026", "cold")
    h_hot, h_hot_low, h_hot_n = _mean_ba("W_2007_2016", "hot")
    h_cold, h_cold_low, h_cold_n = _mean_ba("W_2007_2016", "cold")
    low_any = any([oos_hot_low, oos_cold_low, h_hot_low, h_cold_low])
    if low_any or None in (oos_hot, oos_cold, h_hot, h_cold):
        incremental = "NOT_PROVEN"
    elif (oos_hot > oos_cold) and (oos_hot > 0) and (h_hot > h_cold):
        incremental = "PASS"
    else:
        incremental = "FAIL"

    d_ok = (
        all(repro[w]["match"] for w in WINDOWS)
        and pick_mismatch == 0
        and warmup_on_signal == 0
        and forward_ok
    )
    verdict = "DIAGNOSTIC_COMPLETE" if d_ok else "FAIL"
    gate = {
        "package": PACKAGE,
        "verdict": verdict,
        "delivery_gate": "PASS" if d_ok else "FAIL",
        "incremental_gate": incremental,
        "does_not_authorize_strategy_switching": True,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "pick_mismatch": pick_mismatch,
        "warmup_on_signal": warmup_on_signal,
        "repro": repro,
        "incremental_inputs": {
            "oos_hot_mean_b_minus_a": oos_hot,
            "oos_cold_mean_b_minus_a": oos_cold,
            "oos_hot_n": oos_hot_n,
            "oos_cold_n": oos_cold_n,
            "hist2007_hot_mean_b_minus_a": h_hot,
            "hist2007_cold_mean_b_minus_a": h_cold,
            "hist2007_hot_n": h_hot_n,
            "hist2007_cold_n": h_cold_n,
        },
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }
    _write("gate.json", gate)

    lines = [
        f"# {PACKAGE}",
        "",
        "## 冻结规格",
        "- 只研究市场冷热对 EPDELTA A/B 条件收益的增量信息",
        "- 不替换原 Regime，不跑冷/温=A、热=B 切换账本",
        "- A=EP_Qlib_Delta，B=VWAP_MOM，T Close / T+1 Open，21 日，COST_V1",
        "- 温度公式沿用白马冻结口径，阈值不改",
        "- Paper=NO；Live=NO",
        f"- Forward 未改: {forward_ok}",
        "",
        "## Gate",
        f"- verdict: {verdict}",
        f"- delivery_gate: {gate['delivery_gate']}",
        f"- incremental_gate: {incremental}",
        f"- pick_mismatch: {pick_mismatch}",
        f"- warmup_on_signal: {warmup_on_signal}",
        "",
    ]
    for window in WINDOWS:
        info = window_out[window]
        lines.append(f"## {window}")
        lines.append(
            f"- ORIG 100k annual_net_excess: {info['books']['ORIG']['100k']['annual_net_excess']}；"
            f"复现差: {info['repro']['abs_diff']}"
        )
        lines.append(
            f"- ALWAYS_A 100k annual_net_excess: {info['books']['ALWAYS_A']['100k']['annual_net_excess']}"
        )
        lines.append(
            f"- ALWAYS_B 100k annual_net_excess: {info['books']['ALWAYS_B']['100k']['annual_net_excess']}"
        )
        for temp in ("cold", "warm", "hot"):
            cell = info["cells"][temp]
            ba = cell["b_minus_a"]
            flag = " LOW_SAMPLE" if ba["low_sample"] else ""
            lines.append(
                f"- {temp}: n={ba['n_periods']}{flag}；"
                f"A mean={cell['a_return']['mean']}；B mean={cell['b_return']['mean']}；"
                f"B-A mean={ba['mean']}；orig A/B={cell['orig_a']}/{cell['orig_b']}"
            )
        lines.append("")
    lines.extend(
        [
            "## 约束",
            "- 本包不授权策略切换",
            "- 历史窗结果不能外推为 OOS 资格",
            "- 不把任何数字写成实盘承诺",
            "",
        ]
    )
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(_jsonable(gate), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
