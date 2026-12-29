#!/usr/bin/env python3
"""只读复算包 E 各方案逐年数据。

复用 AB_SWITCH_VALIDATION 已落盘决策，不改冻结规则、不重跑 OOS、不改 Forward。
Paper=NO，Live=NO。2006 为非完整自然年；2023-2026 切片不与冻结 OOS 混用。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
_FACTOR_LAB = _ALPHALENS_EXAMPLES / "factor_lab"
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES), str(_FACTOR_LAB)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
import ab_switch_validation_hist_2006_2022_frozen_v1 as val  # noqa: E402
import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_hist_2006_2026_01 as epd  # noqa: E402

OUT = val.OUT
HIST_REPORT = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2006_2026_01"
    / "REPORT.md"
)


def _hist_s0_yearly_100k() -> dict:
    """只读提取已完成 EPDELTA HIST 包的 100k 分年超额，用于核对 S0。"""
    text = HIST_REPORT.read_text(encoding="utf-8")
    line = text.split("yearly_net_excess_100k: ", 1)[1].splitlines()[0]
    return json.loads(line)


def _yearly_block(nav: pd.Series, bench: pd.Series) -> dict:
    """按 HIST 包同一口径计算分年年化、指数年化、净超额与日收益数。"""
    yearly = epd._yearly_excess(nav, bench)
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    rets = nav.pct_change().iloc[1:]
    port = {}
    idx = {}
    start_nav = {}
    end_nav = {}
    for year in epd.HIST_YEARS:
        mask = rets.index.year == year
        yr_rets = rets[mask]
        n = int(len(yr_rets))
        key = str(year)
        if n <= 0:
            port[key] = None
            idx[key] = None
            continue
        first_ret = yr_rets.index[0]
        last_ret = yr_rets.index[-1]
        loc = nav.index.get_loc(first_ret)
        start = float(nav.iloc[loc - 1]) if isinstance(loc, int) and loc > 0 else float(nav.loc[first_ret])
        end = float(nav.loc[last_ret])
        start_nav[key] = start
        end_nav[key] = end
        pann = (end / start) ** (252.0 / n) - 1.0 if start > 0 and end > 0 else float("nan")
        b0 = float(bench.loc[nav.index[loc - 1]]) if isinstance(loc, int) and loc > 0 else float(bench.loc[first_ret])
        b1 = float(bench.loc[last_ret]) if last_ret in bench.index else float("nan")
        iann = (b1 / b0) ** (252.0 / n) - 1.0 if b0 > 0 and np.isfinite(b1) else float("nan")
        port[key] = None if not np.isfinite(pann) else float(pann)
        idx[key] = None if not np.isfinite(iann) else float(iann)
    return {
        "yearly_net_excess": {
            k: (None if not np.isfinite(v) else float(v)) for k, v in yearly["yearly_net_excess"].items()
        },
        "yearly_n_days": yearly["yearly_n_days"],
        "yearly_port_ann": port,
        "yearly_index_ann": idx,
        "yearly_start_nav": start_nav,
        "yearly_end_nav": end_nav,
    }


def main() -> None:
    """加载包 E 行情与 EP 面板，按已落盘决策复跑账本并落盘逐年诊断。"""
    before = base.snapshot_forward()
    print("load E bundle / EP panel", flush=True)
    bundle = val._load_price_bundle(val.E_START)
    ep_w, pit, not_susp = epd._build_ep_panel(val.E_START, val.PATH_END)
    hist_days = bundle["hist_days"]
    bench = bundle["bench_hist"]

    def e_a_top(ts):
        """包 E 的 A：EP Top10。"""
        return epd._ep_top(ep_w, pit, not_susp, ts)

    def e_b_top(ts):
        """包 E 的 B：VWAP_MOM Top10。"""
        return val.hist._top_from_factor(bundle["f_b"], bundle["members"], ts)

    out = {
        "package": "E",
        "a_strategy": "EP_Qlib_Delta",
        "note": "只读复算；复用 AB_SWITCH 已落盘决策；非 OOS 资格重判；2006 非完整自然年；2023-2026 不与冻结 OOS 混用",
        "paper": False,
        "live": False,
        "schemes": {},
    }

    for scheme in val.SCHEMES:
        print("run", scheme, flush=True)
        decisions = json.loads((OUT / f"E_{scheme}_decisions.json").read_text(encoding="utf-8"))["decisions"]
        plans = val._plans_from_decisions(decisions, hist_days, e_a_top, e_b_top)
        active = val._active_factor(decisions, hist_days, ep_w, bundle["f_b"])
        yearly_ab = {}
        for dec in decisions:
            year = dec["signal_date"][:4]
            yearly_ab.setdefault(year, {"A": 0, "B": 0, "new_b": 0})
            yearly_ab[year][dec["selected_strategy"]] += 1
            if dec["new_b_entry"]:
                yearly_ab[year]["new_b"] += 1
        scheme_out = {"yearly_ab": yearly_ab, "books": {}}
        for capital, label in ((100_000.0, "100k"), (200_000.0, "200k")):
            stats = epd._run_book(capital, hist_days, plans, active, bundle["raw_open"], bundle["raw_close"])
            yb = _yearly_block(stats["nav"], bench)
            main = val._ann_excess(val._slice_nav(stats["nav"], val.E_START, val.MAIN_END), bench)
            full = val._ann_excess(stats["nav"], bench)
            scheme_out["books"][label] = {
                **yb,
                "main_excess": main.get("annual_net_excess"),
                "full_excess": full.get("annual_net_excess"),
                "final_asset": float(stats["nav"].iloc[-1]),
                "lot_violations": int(stats["lot_violations"]),
                "fee_missing_count": int(stats["fee_missing_count"]),
                "negative_cash_days": int(stats["negative_cash_days"]),
            }
            print(label, "main", main.get("annual_net_excess"), "final", float(stats["nav"].iloc[-1]), flush=True)
        out["schemes"][scheme] = scheme_out

    hist_years = _hist_s0_yearly_100k()
    s0 = out["schemes"]["S0"]["books"]["100k"]["yearly_net_excess"]
    mismatch = []
    for year, expected in hist_years.items():
        got = s0[year]
        if got is None or abs(float(got) - float(expected)) > 1e-12:
            mismatch.append((year, got, expected))
    out["s0_vs_hist_yearly_mismatch"] = mismatch
    print("S0 vs HIST yearly mismatch", mismatch if mismatch else "NONE", flush=True)

    after = base.snapshot_forward()
    out["forward_unchanged"] = before == after and bool(before)
    print("forward_unchanged", out["forward_unchanged"], flush=True)

    # 只追加只读诊断，不改 gate.json / REPORT.md / summary.json。
    diag = OUT / "E_yearly_readonly.json"
    diag.write_text(json.dumps(val._jsonable(out), ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", diag, flush=True)
    print("YEAR", *val.SCHEMES, flush=True)
    for year in range(2006, 2027):
        row = [str(year)]
        for scheme in val.SCHEMES:
            value = out["schemes"][scheme]["books"]["100k"]["yearly_net_excess"][str(year)]
            row.append("NA" if value is None else f"{value:.4f}")
        print(*row, flush=True)


if __name__ == "__main__":
    main()
