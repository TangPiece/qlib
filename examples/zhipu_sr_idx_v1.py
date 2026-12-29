# -*- coding: utf-8 -*-
"""智谱冻结的「沪深300 / 中证500」相对动量轮动。

前六个方向都是个股横截面，已经关闭，本脚本不改它们。
这里只在两条指数之间月频切换。基准是中证800。
Paper=NO，Live=NO。不改 Forward。

库内指数开盘和收盘按一个常数因子缩放，收益与公布指数一致。轮动直接用这个收益。
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zhipu_smr_csi800_v1 as H

DATA_ROOT = H.DATA_ROOT
OUT_DIR = Path(__file__).resolve().parent / "factor_lab_output" / "Zhipu_SR_IDX_v1"

TRAIN_END = "2016-12-30"
VALID_START, VALID_END = "2017-01-03", "2021-12-31"
OOS_START, OOS_END = "2022-01-04", "2026-12-15"
SLICE_START, SLICE_END = "2005-01-04", "2026-12-15"

# 切换一次 = 卖出 20bp + 买入 15bp。第一次从现金买入只有买入腿。
SWITCH_COST = 0.0035
ENTRY_COST = 0.0015
LOOKBACK = 120
BAND = 0.01
MIN_TRAIN_MONTHS = 100


def month_end_indices(dates: list[str]) -> list[int]:
    """每个自然月的最后交易日，且下一天仍在日历内，才能在次月开盘切换。"""
    last = {}
    for i, ds in enumerate(dates):
        if ds > OOS_END or i + 1 >= len(dates):
            continue
        last[ds[:7]] = i
    return sorted(last.values())


def in_span(ds: str, start: str, end: str) -> bool:
    return start <= ds <= end


def choose_initial(spread: float) -> str:
    """首个信号日持有 120 日相对收益更高的指数。完全相等时持有沪深300。"""
    return "csi500" if spread > 0 else "csi300"


def next_holding(held: str, spread: float) -> str:
    """1% 迟滞带内不切换。带外切到相对更强的那条指数。"""
    if held == "csi500" and spread >= -BAND:
        return held
    if held == "csi300" and spread <= BAND:
        return held
    return choose_initial(spread)


def summarize_excess(daily: pd.DataFrame, n_switches: int) -> dict:
    """日超额算术差、252 日年化、Sharpe 无风险利率为 0。年均切换按交易日/252 计年。"""
    if daily.empty:
        return {"n_days": 0}
    r = daily["r_ex"].to_numpy(dtype=float)
    mean = float(np.mean(r))
    std = float(np.std(r, ddof=1)) if len(r) > 1 else float("nan")
    nev = np.cumprod(1.0 + r)
    peak = np.maximum.accumulate(nev)
    mdd = float(-(nev / peak - 1.0).min())
    years = len(r) / 252.0
    yearly = {}
    tmp = daily.copy()
    tmp["year"] = tmp["date"].str.slice(0, 4)
    for year, g in tmp.groupby("year"):
        yearly[year] = float(g["r_ex"].mean() * 252.0)
    return {
        "n_days": int(len(r)),
        "start": daily["date"].iloc[0],
        "end": daily["date"].iloc[-1],
        "ann_excess": mean * 252.0,
        "excess_sharpe": mean / std * math.sqrt(252.0) if std and np.isfinite(std) and std > 0 else float("nan"),
        "mdd": mdd,
        "n_switches": int(n_switches),
        "switches_per_year": n_switches / years if years > 0 else float("nan"),
        "nav_end": float(np.prod(1.0 + daily["r_p"].to_numpy(dtype=float))),
        "yearly_ann_excess": yearly,
    }


def load_index(code: str, origin: int, length: int) -> tuple[np.ndarray, np.ndarray]:
    """读取指数开盘和收盘。因子是常数缩放，收益不用再除。"""
    base = DATA_ROOT / "features" / code
    opened, _ = H.read_bin_aligned(base / "open.day.bin", origin, length)
    closed, _ = H.read_bin_aligned(base / "close.day.bin", origin, length)
    for arr in (opened, closed):
        arr[~(np.isfinite(arr) & (arr > 0))] = np.nan
    return opened, closed


def main() -> None:
    H.self_test()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    full_cal = H.load_calendar()
    cal_pos = {d: i for i, d in enumerate(full_cal)}
    dates = [d for d in full_cal if SLICE_START <= d <= SLICE_END]
    origin = cal_pos[dates[0]]
    t_len = len(dates)
    print(f"日历 {dates[0]} ~ {dates[-1]} n={t_len}", flush=True)
    open300, close300 = load_index("sh000300", origin, t_len)
    open500, close500 = load_index("sh000905", origin, t_len)
    _open800, close800 = load_index("sh000906", origin, t_len)
    px = {
        "csi300": (open300, close300),
        "csi500": (open500, close500),
    }

    # 120 日收益要用到 T-120。两条指数从 2005-01-04 起才有行情，更早的月末不能当训练起点。
    candidate = month_end_indices(dates)
    first_t = None
    for t in candidate:
        if t < LOOKBACK or dates[t] > TRAIN_END:
            continue
        ok = all(np.isfinite(series[t]) and np.isfinite(series[t - LOOKBACK]) for series in (close300, close500))
        if ok:
            first_t = t
            break
    if first_t is None:
        raise RuntimeError("训练窗口内没有能计算 120 日相对动量的月末")
    train_signal_date = dates[first_t]
    freeze = {
        "train_signal_start": train_signal_date,
        "lookback_date": dates[first_t - LOOKBACK],
        "rule": "两条指数在信号日和往前第120个交易日都有收盘的最早月末，且不晚于2016-12-30",
    }
    (OUT_DIR / "frozen_train_start.json").write_text(json.dumps(freeze, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"冻结首个信号日 {train_signal_date} 回看至 {dates[first_t - LOOKBACK]}", flush=True)

    sigs = [t for t in candidate if t >= first_t]
    held = None
    decisions = {}
    n_signal_ok = 0
    for t in sigs:
        c300_now, c300_far = close300[t], close300[t - LOOKBACK]
        c500_now, c500_far = close500[t], close500[t - LOOKBACK]
        if not all(np.isfinite(x) and x > 0 for x in (c300_now, c300_far, c500_now, c500_far)):
            decisions[t] = {"skip": True, "held": held, "spread": None}
            continue
        spread = (c500_now / c500_far - 1.0) - (c300_now / c300_far - 1.0)
        n_signal_ok += 1
        if held is None:
            held = choose_initial(spread)
        else:
            held = next_holding(held, spread)
        decisions[t] = {"skip": False, "held": held, "spread": float(spread)}

    train = [t for t in sigs if in_span(dates[t], train_signal_date, TRAIN_END)]
    valid = [t for t in sigs if in_span(dates[t], VALID_START, VALID_END)]
    oos = [t for t in sigs if in_span(dates[t], OOS_START, OOS_END)]
    n_train_ok = sum(1 for t in train if not decisions[t]["skip"])
    print(f"信号 train/valid/oos {len(train)}/{len(valid)}/{len(oos)} 训练有效月 {n_train_ok}", flush=True)

    def run_path(charge_cost: bool) -> pd.DataFrame:
        """从首个执行日连续持有。迟滞状态不在训练、验证、样本外之间清零。"""
        rows = []
        holding = None
        exec_of = {t + 1: t for t in decisions if t + 1 < t_len}
        for d in range(sigs[0] + 1, t_len):
            switched = False
            entry = False
            if d in exec_of and not decisions[exec_of[d]]["skip"]:
                target = decisions[exec_of[d]]["held"]
                if holding is None:
                    op = px[target][0][d]
                    cl = px[target][1][d]
                    if np.isfinite(op) and op > 0 and np.isfinite(cl) and cl > 0:
                        r_p = cl / op - 1.0 - (ENTRY_COST if charge_cost else 0.0)
                        holding = target
                        entry = True
                    else:
                        r_p = 0.0
                elif target != holding:
                    old = holding
                    op_old, cl_old_prev = px[old][0][d], px[old][1][d - 1]
                    op_new, cl_new = px[target][0][d], px[target][1][d]
                    prices = (op_old, cl_old_prev, op_new, cl_new)
                    if all(np.isfinite(x) and x > 0 for x in prices):
                        # 开盘卖出原指数，开盘买入新指数，35bp 记在当天。
                        r_p = (op_old / cl_old_prev - 1.0) + (cl_new / op_new - 1.0)
                        if charge_cost:
                            r_p -= SWITCH_COST
                        holding = target
                        switched = True
                    else:
                        r_p = 0.0
                else:
                    prev, now = px[holding][1][d - 1], px[holding][1][d]
                    r_p = now / prev - 1.0 if np.isfinite(prev) and prev > 0 and np.isfinite(now) else 0.0
            elif holding is not None:
                prev, now = px[holding][1][d - 1], px[holding][1][d]
                r_p = now / prev - 1.0 if np.isfinite(prev) and prev > 0 and np.isfinite(now) else 0.0
            else:
                r_p = 0.0
            bprev, bnow = close800[d - 1], close800[d]
            r_b = bnow / bprev - 1.0 if np.isfinite(bprev) and bprev > 0 and np.isfinite(bnow) else 0.0
            rows.append(
                {
                    "date": dates[d],
                    "r_p": r_p,
                    "r_b": r_b,
                    "r_ex": r_p - r_b,
                    "holding": holding,
                    "switched": switched,
                    "entry": entry,
                }
            )
        return pd.DataFrame(rows)

    net = run_path(True)
    gross = run_path(False)
    parts = [("train", train, valid), ("valid", valid, oos), ("oos", oos, [])]
    books = {}
    for name, sig_list, nxt in parts:
        d0 = dates[sig_list[0] + 1]
        d1 = dates[nxt[0] + 1] if nxt else None
        mask = net["date"] >= d0 if d1 is None else (net["date"] >= d0) & (net["date"] < d1)
        net_seg = net.loc[mask].copy()
        gross_seg = gross.loc[mask].copy()
        print(f"回测 {name} {net_seg['date'].iloc[0]} ~ {net_seg['date'].iloc[-1]}", flush=True)
        books[name] = {
            "net": summarize_excess(net_seg, int(net_seg["switched"].sum())),
            "gross": summarize_excess(gross_seg, int(gross_seg["switched"].sum())),
        }
        net_seg.to_csv(OUT_DIR / f"nav_{name}.csv", index=False)

    def gate_train(stats, n_months: int) -> dict:
        if not stats or stats.get("n_days", 0) == 0:
            return {"pass": False, "valid_months": n_months, "valid_months_pass": n_months >= MIN_TRAIN_MONTHS}
        flags = {
            "ann_excess": stats["ann_excess"],
            "ann_excess_pass": bool(np.isfinite(stats["ann_excess"]) and stats["ann_excess"] >= 0.03),
            "excess_sharpe": stats["excess_sharpe"],
            "excess_sharpe_pass": bool(np.isfinite(stats["excess_sharpe"]) and stats["excess_sharpe"] >= 0.5),
            "switches_per_year": stats["switches_per_year"],
            "switches_pass": bool(np.isfinite(stats["switches_per_year"]) and stats["switches_per_year"] <= 6),
            "valid_months": n_months,
            "valid_months_pass": n_months >= MIN_TRAIN_MONTHS,
        }
        flags["pass"] = all(flags[k] for k in ("ann_excess_pass", "excess_sharpe_pass", "switches_pass", "valid_months_pass"))
        return flags

    def gate_valid(stats) -> dict:
        if not stats or stats.get("n_days", 0) == 0:
            return {"pass": False}
        yearly = stats.get("yearly_ann_excess", {})
        neg_years = [y for y, v in yearly.items() if "2017" <= y <= "2021" and np.isfinite(v) and v < 0]
        flags = {
            "ann_excess": stats["ann_excess"],
            "ann_excess_pass": bool(np.isfinite(stats["ann_excess"]) and stats["ann_excess"] >= 0.04),
            "excess_sharpe": stats["excess_sharpe"],
            "excess_sharpe_pass": bool(np.isfinite(stats["excess_sharpe"]) and stats["excess_sharpe"] >= 0.6),
            "switches_per_year": stats["switches_per_year"],
            "switches_pass": bool(np.isfinite(stats["switches_per_year"]) and stats["switches_per_year"] <= 6),
            "mdd": stats["mdd"],
            "mdd_pass": bool(np.isfinite(stats["mdd"]) and stats["mdd"] <= 0.12),
            "negative_years": neg_years,
            "negative_year_pass": len(neg_years) <= 1,
            "yearly_ann_excess": {k: v for k, v in yearly.items() if "2017" <= k <= "2021"},
        }
        flags["pass"] = all(
            flags[k] for k in ("ann_excess_pass", "excess_sharpe_pass", "switches_pass", "mdd_pass", "negative_year_pass")
        )
        return flags

    gate1 = gate_train(books["train"]["net"], n_train_ok)
    gate2 = gate_valid(books["valid"]["net"])
    oos_stats = books["oos"]["net"]
    e = oos_stats["ann_excess"]
    if np.isfinite(e) and e >= 0.04:
        g3_status = "PASS"
    elif np.isfinite(e) and e >= 0:
        g3_status = "DECAY"
    else:
        g3_status = "FAIL"
    gate3 = {
        "status": g3_status,
        "ann_excess": e,
        "excess_sharpe": oos_stats["excess_sharpe"],
        "mdd": oos_stats["mdd"],
        "switches_per_year": oos_stats["switches_per_year"],
    }
    if not gate1["pass"]:
        overall, failed_at = "FAIL", "gate1"
    elif not gate2.get("pass"):
        overall, failed_at = "FAIL", "gate2"
    else:
        overall, failed_at = gate3["status"], (None if gate3["status"] == "PASS" else "gate3")

    signal_rows = []
    for t in sigs:
        dec = decisions[t]
        signal_rows.append(
            {
                "date": dates[t],
                "skip": dec["skip"],
                "held": dec["held"],
                "spread": dec["spread"],
            }
        )
    pd.DataFrame(signal_rows).to_csv(OUT_DIR / "signals.csv", index=False)
    result = {
        "package": "Zhipu_SR_IDX_v1",
        "status": overall,
        "failed_at": failed_at,
        "paper": False,
        "live": False,
        "forward_modified": False,
        "universe": "csi300_vs_csi500_index",
        "benchmark": "csi800_sh000906",
        "train_signal_start": train_signal_date,
        "lookback_date": dates[first_t - LOOKBACK],
        "gate1": gate1,
        "gate2": gate2,
        "gate3": gate3,
        "books": books,
        "n_signals": {"train": len(train), "valid": len(valid), "oos": len(oos), "computable": n_signal_ok},
        "execution_note": "月频开盘切换。非切换日持有指数收盘到收盘。切换日为原指数隔夜到开盘，加上新指数开盘到收盘，再扣 35bp。第一次建仓只扣买入 15bp。迟滞状态跨段保留，段末不强制卖出。指数价格是常数缩放后的序列，收益与公布指数一致。",
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(H.json_ready(result), ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(result)
    print("STATUS", overall, failed_at, flush=True)


def fmt_pct(x):
    if not isinstance(x, (int, float)) or not np.isfinite(x):
        return "不可计算"
    return f"{x * 100:.2f}%"


def fmt_num(x):
    if not isinstance(x, (int, float)) or not np.isfinite(x):
        return "不可计算"
    return f"{x:.3f}"


def write_report(result: dict) -> None:
    """把闸门对照写成报告。不过线的数字保持原样，不改阈值。"""
    g1, g2, g3 = result["gate1"], result["gate2"], result["gate3"]
    lines = [
        "# 大小盘相对动量轮动（沪深300 / 中证500）",
        "",
        "规划来源：智谱清言。已经关闭的六个个股方向没有重跑，也没有改参数。",
        "Paper=NO，Live=NO。未改 Forward。",
        "",
        "## 冻结规格",
        "",
        f"- 交易标的：沪深300指数、中证500指数。基准：中证800指数。冻结的首个训练信号日：{result['train_signal_start']}，120 日回看起点 {result['lookback_date']}。",
        "- 两条指数从 2005-01-04 起才有完整日行情。120 日相对收益在这之前算不出来，所以训练起点不是 2005 年 4 月，而是第一个窗口完整的月末。",
        "- 信号：中证500过去 120 个交易日收益，减去沪深300同期收益。每月最后交易日计算，下月第一个交易日开盘执行。",
        "- 迟滞：持有中证500时，相对收益不低于 -1% 就不换；持有沪深300时，相对收益不高于 +1% 就不换。带外切到更强的一边。首日若两者相等，持有沪深300。",
        "- 任一时刻满仓其中一条指数。指数不能直接买卖，这里按指数收益记账，报告里保持这个限制。",
        "- 成本：指数之间切换一次 35bp。第一次从现金买入只计 15bp。持有期间不再扣成本。",
        "- 非切换日用持有指数的收盘到收盘。切换日用原指数隔夜到开盘，加上新指数开盘到收盘。",
        "- 超额为组合日收益减中证800日收益，年化 252，Sharpe 无风险利率为 0。年均切换次数 = 段内切换次数 / (段内交易日 / 252)。",
        "- 迟滞状态从训练连续带到验证和样本外。每一段的回撤只在本段超额净值上计算，段末不强制卖出。",
        "",
        "## 门 1 训练集",
        "",
        f"- 状态：{'PASS' if g1.get('pass') else 'FAIL'}",
        f"- 年化超额：{fmt_pct(g1.get('ann_excess'))}（阈值 ≥ 3%，{'过' if g1.get('ann_excess_pass') else '未过'}）",
        f"- 超额 Sharpe：{fmt_num(g1.get('excess_sharpe'))}（阈值 ≥ 0.5，{'过' if g1.get('excess_sharpe_pass') else '未过'}）",
        f"- 年均切换：{fmt_num(g1.get('switches_per_year'))}（阈值 ≤ 6，{'过' if g1.get('switches_pass') else '未过'}）",
        f"- 训练有效月数：{g1.get('valid_months')}（阈值 ≥ 100，{'过' if g1.get('valid_months_pass') else '未过'}）",
        "",
        "## 门 2 验证集",
        "",
    ]
    if "ann_excess" in g2:
        lines += [
            f"- 状态：{'PASS' if g2['pass'] else 'FAIL'}",
            f"- 年化超额：{fmt_pct(g2['ann_excess'])}（阈值 ≥ 4%，{'过' if g2['ann_excess_pass'] else '未过'}）",
            f"- 超额 Sharpe：{fmt_num(g2['excess_sharpe'])}（阈值 ≥ 0.6，{'过' if g2['excess_sharpe_pass'] else '未过'}）",
            f"- 年均切换：{fmt_num(g2['switches_per_year'])}（阈值 ≤ 6，{'过' if g2['switches_pass'] else '未过'}）",
            f"- 超额回撤：{fmt_pct(g2['mdd'])}（阈值 ≤ 12%，{'过' if g2['mdd_pass'] else '未过'}）",
            f"- 年化超额为负的年份：{', '.join(g2.get('negative_years') or ['无'])}（允许不超过 1 年，{'过' if g2['negative_year_pass'] else '未过'}）",
        ]
        for year, val in sorted(g2.get("yearly_ann_excess", {}).items()):
            lines.append(f"  - {year}：{fmt_pct(val)}")
    else:
        lines.append("- 未形成组合。")
    lines += [
        "",
        "## 门 3 样本外",
        "",
        f"- 状态：{g3.get('status')}",
        f"- 年化超额：{fmt_pct(g3.get('ann_excess'))}",
        f"- 超额 Sharpe：{fmt_num(g3.get('excess_sharpe'))}",
        f"- 超额回撤：{fmt_pct(g3.get('mdd'))}",
        f"- 年均切换：{fmt_num(g3.get('switches_per_year'))}",
        "",
        "## 零成本对照",
        "",
    ]
    for name, title in (("train", "训练段"), ("valid", "验证段"), ("oos", "样本外")):
        book = result["books"].get(name)
        if not book:
            continue
        lines.append(
            f"- {title}：扣成本年化超额 {fmt_pct(book['net']['ann_excess'])}，零成本 {fmt_pct(book['gross']['ann_excess'])}，"
            f"扣成本 Sharpe {fmt_num(book['net']['excess_sharpe'])}，回撤 {fmt_pct(book['net']['mdd'])}，"
            f"年均切换 {fmt_num(book['net']['switches_per_year'])}。"
        )
    lines += [
        "",
        "## 结论",
        "",
        f"总状态：**{result['status']}**。",
        "这是指数收益记账，不是可以下单的股票或 ETF 持仓。",
        "",
    ]
    (OUT_DIR / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
