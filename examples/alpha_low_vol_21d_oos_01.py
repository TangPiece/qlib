#!/usr/bin/env python3
"""ALPHA_LOW_VOL_21D_OOS_01：低波动候选的 OOS Alpha 闸。

只算横截面 IC / RankIC 与相对 MOM12-1 的增量。
不建组合，不跑回测。覆盖率只保留为已测事实，不参与通过。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy.stats import rankdata

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
from factor_lab.metrics_hac import newey_west_tstat  # noqa: E402

PACKAGE = "ALPHA_LOW_VOL_21D_OOS_01"
CANDIDATE = "LOW_VOL_21D_TOP10_EW"
EXPRESSION = "-1 * Std($adjclose / Ref($adjclose, 1) - 1, 21)"
BASELINE = "Ref($close,21)/Ref($close,252)-1"
# 动量要回看 252 个交易日，取数起点早于 OOS，统计时再裁回 OOS。
LOAD_START = "2021-01-04"
HORIZONS = (1, 5, 10, 21, 42, 63)
PRIMARY_H = 21
PERSIST_H = (10, 21, 42)
NW_LAG = 21
MIN_NAMES = 100
MIN_DAYS = 500
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
# 上一包已测，本包不重算。
COVERAGE_IS = 0.9839296321681517
COVERAGE_OOS = 0.9986973180076628


def _pearson(x: np.ndarray, y: np.ndarray) -> float:
    """两条等长序列的 Pearson 相关。方差为 0 时返回 NaN，该日不计入有效日。"""
    x = x - x.mean()
    y = y - y.mean()
    den = float(np.sqrt(np.dot(x, x) * np.dot(y, y)))
    if den == 0.0 or not np.isfinite(den):
        return float("nan")
    return float(np.dot(x, y) / den)


def _spearman(x: np.ndarray, y: np.ndarray) -> float:
    """Spearman：平均秩后再做 Pearson。并列取平均秩。"""
    return _pearson(rankdata(x, method="average"), rankdata(y, method="average"))


def _load_panel(symbols: Sequence[str]) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DatetimeIndex]:
    """拉取候选、基线和后复权收盘。索引对齐到交易日历，便于用行位移表示 T+h。"""
    base.qb.init_qlib(str(base.QLIB_DATA))
    from qlib.data import D

    raw = D.features(
        list(symbols),
        [EXPRESSION, BASELINE, "$adjclose"],
        start_time=LOAD_START,
        end_time=base.OOS_END,
        freq="day",
    )
    if raw is None or raw.empty:
        raise RuntimeError("D.features 未返回低波动或基线")
    frames = []
    for i in range(3):
        series = base.qb._to_date_asset_series(raw.iloc[:, i])
        series.index = pd.MultiIndex.from_arrays(
            [
                series.index.get_level_values("date"),
                series.index.get_level_values("asset").str.lower(),
            ],
            names=["date", "asset"],
        )
        frames.append(base.qb._to_wide(series))
    calendar = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    cal_idx = pd.to_datetime(
        [str(d) for d in calendar if np.datetime64(LOAD_START, "D") <= d <= np.datetime64(base.OOS_END, "D")]
    )
    aligned = [f.reindex(cal_idx) for f in frames]
    return aligned[0], aligned[1], aligned[2], pd.DatetimeIndex(cal_idx)


def _day_pairs(
    factor: np.ndarray,
    future: np.ndarray,
    names: np.ndarray,
) -> Optional[Tuple[float, float, int]]:
    """一个截面的 IC、RankIC 和股票数。不足 100 只或相关非有限则返回 None。"""
    ok = np.isfinite(factor) & np.isfinite(future) & names
    n = int(ok.sum())
    if n < MIN_NAMES:
        return None
    ic = _pearson(factor[ok], future[ok])
    ric = _spearman(factor[ok], future[ok])
    if not np.isfinite(ic) or not np.isfinite(ric):
        return None
    return ic, ric, n


def _summarize(ic: List[float], rankic: List[float]) -> Dict[str, float]:
    """均值与 Newey-West t。lag 固定为 21，不随 horizon 改。"""
    ic_s = pd.Series(ic, dtype=float)
    rk_s = pd.Series(rankic, dtype=float)
    return {
        "n_days": int(len(ic_s)),
        "ic_mean": float(ic_s.mean()) if len(ic_s) else None,
        "ic_t": float(newey_west_tstat(ic_s, NW_LAG)) if len(ic_s) else None,
        "rankic_mean": float(rk_s.mean()) if len(rk_s) else None,
        "rankic_t": float(newey_west_tstat(rk_s, NW_LAG)) if len(rk_s) else None,
    }


def main() -> None:
    """计算 OOS Alpha 闸并落盘。不写回行情，不改历史数据闸。"""
    before = base.snapshot_forward()
    calendar = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    oos_days = base.slice_days(calendar, base.OOS_START, base.OOS_END)
    records, _bad = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, oos_days)
    symbols = sorted({c.lower() for day in oos_days for c in members[day]})
    factor_w, mom_w, adj_w, cal_idx = _load_panel(symbols)
    # 列对齐到全体曾入选代码。缺列视为空，该股票当日不进截面。
    factor_w = factor_w.reindex(columns=symbols)
    mom_w = mom_w.reindex(columns=symbols)
    adj_w = adj_w.reindex(columns=symbols)
    pos = {ts: i for i, ts in enumerate(cal_idx)}
    oos_ts = [pd.Timestamp(str(d)) for d in oos_days if pd.Timestamp(str(d)) in pos]
    oos_end_ts = pd.Timestamp(base.OOS_END)

    horizon_stats: Dict[str, Dict[str, float]] = {}
    primary_ic: List[float] = []
    primary_rank: List[float] = []
    for h in HORIZONS:
        # T+h 超出 OOS 末端的信号日整日剔除，不截断、不前向填充。
        future = adj_w.shift(-h) / adj_w - 1.0
        f_mat = factor_w.to_numpy(dtype=float)
        r_mat = future.to_numpy(dtype=float)
        ics: List[float] = []
        rics: List[float] = []
        for ts in oos_ts:
            i = pos[ts]
            if i + h >= len(cal_idx) or cal_idx[i + h] > oos_end_ts:
                continue
            # 成分文件是大写代码，行情列是小写。
            in_pit = np.fromiter(
                (s.upper() in members[np.datetime64(str(ts.date()))] for s in symbols),
                dtype=bool,
                count=len(symbols),
            )
            got = _day_pairs(f_mat[i], r_mat[i], in_pit)
            if got is None:
                continue
            ics.append(got[0])
            rics.append(got[1])
        horizon_stats[str(h)] = _summarize(ics, rics)

    # 增量只在 h=21 的共同截面上算：候选、基线、未来收益三者都有限。
    h = PRIMARY_H
    future = adj_w.shift(-h) / adj_w - 1.0
    f_mat = factor_w.to_numpy(dtype=float)
    m_mat = mom_w.to_numpy(dtype=float)
    r_mat = future.to_numpy(dtype=float)
    delta_ic: List[float] = []
    delta_rank: List[float] = []
    for ts in oos_ts:
        i = pos[ts]
        if i + h >= len(cal_idx) or cal_idx[i + h] > oos_end_ts:
            continue
        in_pit = np.array(
            [s.upper() in members[np.datetime64(str(ts.date()))] for s in symbols],
            dtype=bool,
        )
        ok = in_pit & np.isfinite(f_mat[i]) & np.isfinite(m_mat[i]) & np.isfinite(r_mat[i])
        n = int(ok.sum())
        if n < MIN_NAMES:
            continue
        fv, mv, rv = f_mat[i, ok], m_mat[i, ok], r_mat[i, ok]
        ic_c, ic_b = _pearson(fv, rv), _pearson(mv, rv)
        rk_c, rk_b = _spearman(fv, rv), _spearman(mv, rv)
        if not all(np.isfinite(v) for v in (ic_c, ic_b, rk_c, rk_b)):
            continue
        delta_ic.append(ic_c - ic_b)
        delta_rank.append(rk_c - rk_b)

    d_ic = pd.Series(delta_ic, dtype=float)
    d_rk = pd.Series(delta_rank, dtype=float)
    incremental = {
        "n_days_common": int(len(d_ic)),
        "delta_ic_mean": float(d_ic.mean()) if len(d_ic) else None,
        "delta_rankic_mean": float(d_rk.mean()) if len(d_rk) else None,
        "delta_rankic_t": float(newey_west_tstat(d_rk, NW_LAG)) if len(d_rk) else None,
    }

    h21 = horizon_stats[str(PRIMARY_H)]
    directions = {}
    for ph in PERSIST_H:
        st = horizon_stats[str(ph)]
        directions[ph] = (
            st["ic_mean"] is not None
            and st["rankic_mean"] is not None
            and st["ic_mean"] > 0
            and st["rankic_mean"] > 0
        )
    # h=21 必须同向，且 {10,21,42} 里至少两个同向。
    persist_ok = bool(directions[21] and sum(1 for v in directions.values() if v) >= 2)

    checks = {
        "A1_ic_mean_h21_gt_0": h21["ic_mean"] is not None and h21["ic_mean"] > 0,
        "A2_rankic_mean_h21_gt_0": h21["rankic_mean"] is not None and h21["rankic_mean"] > 0,
        "A3_rankic_t_h21_ge_2": h21["rankic_t"] is not None and np.isfinite(h21["rankic_t"]) and h21["rankic_t"] >= 2.0,
        "A4_n_days_h21_ge_500": h21["n_days"] >= MIN_DAYS,
        "A5_persistence": persist_ok,
        "A6_delta_rankic": (
            incremental["delta_rankic_mean"] is not None
            and incremental["delta_rankic_t"] is not None
            and incremental["delta_rankic_mean"] > 0
            and np.isfinite(incremental["delta_rankic_t"])
            and incremental["delta_rankic_t"] >= 1.5
        ),
        "A7_delta_ic_mean_gt_0": incremental["delta_ic_mean"] is not None and incremental["delta_ic_mean"] > 0,
        "A8_n_days_common_ge_500": incremental["n_days_common"] >= MIN_DAYS,
    }
    veto = [name for name, ok in checks.items() if not ok]
    after = base.snapshot_forward()
    forward_untouched = before == after and bool(before)
    if not forward_untouched:
        veto.append("EP Forward 指纹发生变化或目录不可读")
    status = "FAIL" if veto else "PASS"
    checked_at = datetime.now().isoformat(timespec="seconds")

    report = {
        "package": PACKAGE,
        "candidate": CANDIDATE,
        "expression": EXPRESSION,
        "baseline": BASELINE,
        "direction": "高分做多",
        "return_definition": "Ret(T,h)=$adjclose(T+h)/$adjclose(T)-1",
        "nw_lag": NW_LAG,
        "min_names": MIN_NAMES,
        "horizon_stats": horizon_stats,
        "persistence_positive": {str(k): bool(v) for k, v in directions.items()},
        "incremental_h21": incremental,
        "coverage_fact": {"is": COVERAGE_IS, "oos": COVERAGE_OOS},
        "execution_price_coverage_fact": {"is": COVERAGE_IS, "oos": COVERAGE_OOS},
        "coverage_used_for_gate": False,
        "announcement_alignment": "UNVERIFIED",
        "announcement_alignment_used_for_gate": False,
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "low_amount_included": False,
    }
    gate = {
        "gate": "ALPHA_OOS",
        "package": PACKAGE,
        "status": status,
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checks": checks,
        "checked_at": checked_at,
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "coverage_used_for_gate": False,
        "portfolio_status": "NOT_RUN",
        "trading_status": "NOT_RUN",
    }
    base._write_json(OUT / "alpha_report.json", report)
    base._write_json(OUT / "alpha_gate.json", gate)
    base._write_json(OUT / "gate.json", gate)
    note = """# Alpha 统计方法

- 候选在每个 OOS 交易日 T 用收盘后的 `-1 * Std($adjclose / Ref($adjclose, 1) - 1, 21)`。
- 未来收益 `Ret(T,h) = $adjclose(T+h) / $adjclose(T) - 1`。T+h 按交易日历向后数 h 个交易日。
- T+h 晚于 2026-12-15 的信号日整日不进入该 horizon，不截断，不前向填充。
- 当日成分只取 `start<=T<=end`。因子和未来收益都有限的股票才进入截面。少于 100 只的交易日不计算、不计入有效日。相关结果非有限的交易日同样不计入。
- IC 是 Pearson，RankIC 是 Spearman（平均秩）。
- 均值的 t 使用已有的 Newey-West 实现，lag 固定为 21。Bartlett 权重为 `1 - k/(L+1)`。
- 增量在同一共同截面上分别算候选和 MOM12-1，再做逐日差。基线表达式为 `Ref($close,21)/Ref($close,252)-1`。
- 覆盖率不参与本包通过。IS 不设门，也不计算。
- 本包不构建 Top10，不计算费用和净超额。
"""
    (OUT / "alpha_method_note.md").write_text(note, encoding="utf-8")
    lines = [
        f"# {PACKAGE}",
        "",
        "## Gate",
        f"- status: {status}",
        "- gate: ALPHA_OOS",
        f"- veto: {', '.join(veto) if veto else '无'}",
        "- Paper: NO；Live: NO",
        f"- forward_untouched: {str(forward_untouched).lower()}",
        "- coverage_used_for_gate: false",
        "",
        "## 候选",
        f"- {CANDIDATE}",
        f"- `{EXPRESSION}`",
        "- 高分做多。LOW_AMOUNT 本包未做。",
        "",
        "## h=21",
        f"- n_days: {h21['n_days']}",
        f"- ic_mean: {h21['ic_mean']}",
        f"- ic_t: {h21['ic_t']}",
        f"- rankic_mean: {h21['rankic_mean']}",
        f"- rankic_t: {h21['rankic_t']}",
        f"- delta_ic_mean: {incremental['delta_ic_mean']}",
        f"- delta_rankic_mean: {incremental['delta_rankic_mean']}",
        f"- delta_rankic_t: {incremental['delta_rankic_t']}",
        f"- n_days_common: {incremental['n_days_common']}",
        "",
        "## 持续性（IC 与 RankIC 同时为正）",
    ]
    for ph in PERSIST_H:
        lines.append(f"- H={ph}: {directions[ph]}")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(status, h21, incremental, directions, veto)


if __name__ == "__main__":
    main()
