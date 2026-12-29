#!/usr/bin/env python3
"""给控制台「历史训练结果」里的非 Qlib 训练策略补 IC / ICIR / Rank IC / Rank ICIR。

口径与 LOW_* 研究包已落盘的 Alpha 一致，便于横向比较：
- 样本外 2023-01-03 ~ 2026-12-15，每个交易日 T 在当日 CSI300 PIT 成分上做截面；
- 未来收益 = adjclose(T+21) / adjclose(T) - 1，T+21 越过样本外末日的信号日不计入；
- 因子与未来收益均有限的股票少于 100 只的交易日不计入；
- IC = Pearson，Rank IC = Spearman，取日序列均值；ICIR = 均值 / 样本标准差（不年化）。

各策略只用自己的打分：
- LOW_VOL：-1 * Std(adjclose 日收益, 21)，与 ALPHA_LOW_VOL_21D_OOS_01 同表达式；
- 原 REGIME：按冻结决策日志，T 日取最近一个信号日（≤T）选中的子策略因子，A=LOW_CLOSE_VWAP_DEV，B=VWAP_MOM；
- EPDELTA REGIME：同一套切换，A=EP（PIT ∩ 未停牌 ∩ 有限），B=VWAP_MOM；
- CTA：每日截面只有 4 只 ETF，低于 100 只门槛，标「不适用」，不填数。

Gate 全过才回写 *_positions.json 的 metrics；任一不过只落证据、不改列表。
Paper=NO，Live=NO，不改 EP Forward，不碰训练模型 / mlruns / export_positions_view.py。
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd

_EXAMPLES = Path(__file__).resolve().parent
_BENCH = _EXAMPLES / "benchmarks" / "LightGBM"
for _p in (str(_EXAMPLES), str(_BENCH)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import alpha_low_vol_21d_oos_01 as alpha_lv  # noqa: E402
import console_nontrain_ic as cic  # noqa: E402
import low_close_vwap_dev_21d_csi300_oos_01 as cvd  # noqa: E402
import pit_turnover_audit_01 as base  # noqa: E402
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as regime  # noqa: E402
import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_oos_01 as epdelta  # noqa: E402
from console_strategy_brief import load_regime_decisions  # noqa: E402

OUT = cic.IC_JSON.parent
RUNS = _EXAMPLES / "console" / "data" / "runs"
HORIZON = 21
OOS_START, OOS_END = regime.OOS_START, regime.OOS_END
# 自检对照：已落盘的 Alpha 均值，用来证明本脚本截面口径没漂。
LOW_VOL_ALPHA = _EXAMPLES / "factor_lab_output" / "ALPHA_LOW_VOL_21D_OOS_01" / "alpha_report.json"
LOW_CVD_ALPHA = _EXAMPLES / "factor_lab_output" / "LOW_CLOSE_VWAP_DEV_21D_CSI300_OOS_01" / "alpha_oos.json"
TOL = 1e-9

DEFINITION = (
    "OOS 2023-01-03~2026-12-15 每日 CSI300 PIT 截面；未来收益 adjclose(T+21)/adjclose(T)-1；"
    "有效股票<100 的日不计；IC=Pearson、Rank IC=Spearman 的日均值；ICIR=均值/样本标准差（不年化）。"
    "切换策略按冻结决策日志逐日取当期子策略因子。"
)
CTA_NA = "CTA 每日截面仅 4 只 ETF（0/1 趋势信号），低于截面 IC 口径要求的 100 只，不适用；不填数。"

# exp_name → strategy_id；只回写这些文件，其余列表项一律不碰。
TARGETS: Dict[str, str] = {
    "LOW_VOL_21D_OOS_100k": "low_vol_21d",
    "LOW_VOL_21D_OOS_200k": "low_vol_21d",
    "REGIME_INDEX_MOM_VOLFILTER_63D_OOS_100k": "regime_index_mom_volfilter_63d",
    "REGIME_INDEX_MOM_VOLFILTER_63D_OOS_200k": "regime_index_mom_volfilter_63d",
    "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_OOS_100k": "regime_index_mom_volfilter_vwapmom_epdelta_63d",
    "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_OOS_200k": "regime_index_mom_volfilter_vwapmom_epdelta_63d",
    "CTA_ETF_TREND_V1_OOS": "cta_etf_trend_v1",
    "CTA_ETF_TREND_V2_LOWVOL_OOS": "cta_etf_trend_v2_lowvol",
}


def _num(value) -> object:
    """JSON 不收 NaN，非有限数记空。"""
    if value is None:
        return None
    value = float(value)
    return value if np.isfinite(value) else None


def _card(ic: pd.Series, ric: pd.Series) -> Dict[str, object]:
    """日 IC 序列 → 卡片四项 + 天数、标准差、NW t（lag=21）。"""
    s_ic = cvd._series_stats(ic)
    s_ric = cvd._series_stats(ric)

    def _ir(stats: Dict[str, float]):
        # 标准差为 0 或缺失时 ICIR 记空，不做替代。
        std = stats["std"]
        return stats["mean"] / std if np.isfinite(std) and std > 0 else float("nan")

    return {
        "IC": _num(s_ic["mean"]),
        "ICIR": _num(_ir(s_ic)),
        "Rank IC": _num(s_ric["mean"]),
        "Rank ICIR": _num(_ir(s_ric)),
        "ic_std": _num(s_ic["std"]),
        "rankic_std": _num(s_ric["std"]),
        "ic_nw_t": _num(s_ic["nw_t"]),
        "rankic_nw_t": _num(s_ric["nw_t"]),
        "n_days": int(s_ic["n_days"]),
        "rankic_n_days": int(s_ric["n_days"]),
    }


def _xs(factor: pd.DataFrame, adj, members, dates, calendar) -> Tuple[pd.Series, pd.Series]:
    """复用 LOW 包的截面函数，只取 IC / RankIC 日序列。"""
    ic, ric, _layers = cvd._cross_section(factor, adj, members, dates, calendar, HORIZON)
    return ic, ric


def _low_vol_series() -> Tuple[pd.Series, pd.Series]:
    """LOW_VOL 用其 Alpha 包自己的取数与截面函数（scipy 平均秩）重放 h=21，得到带日期的日序列。

    与 LOW 系截面函数在并列秩上有 1e-7 级差异，故不混用，保证 ICIR 严格对应原包定义。
    """
    calendar = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    oos_days = base.slice_days(calendar, base.OOS_START, base.OOS_END)
    records, _bad = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, oos_days)
    symbols = sorted({c.lower() for day in oos_days for c in members[day]})
    factor_w, _mom_w, adj_w, cal_idx = alpha_lv._load_panel(symbols)
    factor_w = factor_w.reindex(columns=symbols)
    adj_w = adj_w.reindex(columns=symbols)
    pos = {ts: i for i, ts in enumerate(cal_idx)}
    oos_end_ts = pd.Timestamp(base.OOS_END)
    future = adj_w.shift(-HORIZON) / adj_w - 1.0
    f_mat = factor_w.to_numpy(dtype=float)
    r_mat = future.to_numpy(dtype=float)
    ic_rows: Dict[pd.Timestamp, float] = {}
    ric_rows: Dict[pd.Timestamp, float] = {}
    for d in oos_days:
        ts = pd.Timestamp(str(d))
        i = pos.get(ts)
        # 与原包相同：T+21 越过样本外末日的信号日整日剔除。
        if i is None or i + HORIZON >= len(cal_idx) or cal_idx[i + HORIZON] > oos_end_ts:
            continue
        in_pit = np.fromiter((s.upper() in members[d] for s in symbols), dtype=bool, count=len(symbols))
        got = alpha_lv._day_pairs(f_mat[i], r_mat[i], in_pit)
        if got is None:
            continue
        ic_rows[ts], ric_rows[ts] = got[0], got[1]
    return pd.Series(ic_rows, dtype=float).sort_index(), pd.Series(ric_rows, dtype=float).sort_index()


def _regime_by_day(decisions: Sequence[Dict[str, object]], days: Sequence[pd.Timestamp]) -> Dict[pd.Timestamp, str]:
    """每个交易日取最近一个信号日（≤T）的选中子策略；首个信号日之前的日子不归属。"""
    ordered = sorted(
        ((pd.Timestamp(str(d["signal_date"])).normalize(), str(d["selected_strategy"])) for d in decisions),
        key=lambda item: item[0],
    )
    out: Dict[pd.Timestamp, str] = {}
    pos = -1
    for ts in days:
        while pos + 1 < len(ordered) and ordered[pos + 1][0] <= ts:
            pos += 1
        if pos >= 0:
            out[ts] = ordered[pos][1]
    return out


def _same_decisions(fresh: Sequence[Dict[str, object]], frozen: Sequence[Dict[str, object]]) -> bool:
    """重算的切换日历要和冻结决策日志逐条一致（信号日 + 选中臂）。"""
    def _key(rows):
        return [(str(r["signal_date"])[:10], str(r["selected_strategy"])) for r in rows]

    return bool(frozen) and _key(fresh) == _key(frozen)


def _switch_ic(
    arms: Dict[str, pd.DataFrame],
    regime_map: Dict[pd.Timestamp, str],
    adj,
    members,
    days,
    calendar,
) -> Tuple[Dict[str, object], pd.Series, pd.Series]:
    """按臂分别截面后拼成一条日序列；返回（卡片统计含分臂、IC 日序列、RankIC 日序列）。"""
    ic_parts: List[pd.Series] = []
    ric_parts: List[pd.Series] = []
    by_arm: Dict[str, object] = {}
    for arm, frame in arms.items():
        arm_days = [ts for ts in days if regime_map.get(ts) == arm]
        ic, ric = _xs(frame, adj, members, arm_days, calendar)
        ic_parts.append(ic)
        ric_parts.append(ric)
        by_arm[arm] = _card(ic, ric)
        by_arm[arm]["calendar_days"] = len(arm_days)
    ic_all = pd.concat(ic_parts).sort_index()
    ric_all = pd.concat(ric_parts).sort_index()
    out = _card(ic_all, ric_all)
    out["by_arm"] = by_arm
    return out, ic_all, ric_all


def _signal_day_only(ic: pd.Series, ric: pd.Series, decisions) -> Dict[str, object]:
    """只保留调仓信号日的子集，作为参考，不上卡片。"""
    sig = {pd.Timestamp(str(d["signal_date"])).normalize() for d in decisions}
    return _card(ic[ic.index.isin(sig)], ric[ric.index.isin(sig)])


def _ep_daily(ep_w: pd.DataFrame, pit: pd.DataFrame, not_susp: pd.DataFrame) -> pd.DataFrame:
    """逐日 EP 打分：PIT ∩ 未停牌 ∩ 有限，与 mt.eligible_universe 同条件，向量化展开到每天。"""
    pit_a = pit.reindex(index=ep_w.index, columns=ep_w.columns).fillna(False).astype(bool)
    ns_a = not_susp.reindex(index=ep_w.index, columns=ep_w.columns).fillna(False).astype(bool)
    return ep_w.where(pit_a & ns_a & np.isfinite(ep_w))


def _runs_fingerprint() -> Dict[str, str]:
    """非目标列表文件的 sha1，回写前后对比，证明训练模型条目未动。"""
    out: Dict[str, str] = {}
    targets = {f"{name}_positions.json" for name in TARGETS}
    for path in sorted(RUNS.glob("*.json")):
        if path.name in targets:
            continue
        out[path.name] = hashlib.sha1(path.read_bytes()).hexdigest()
    return out


def _apply(strategies: Dict[str, Dict[str, object]]) -> List[str]:
    """把四项写进目标 *_positions.json 的 metrics，其余字段与键序保持不动。"""
    written = []
    for exp_name, sid in TARGETS.items():
        path = RUNS / f"{exp_name}_positions.json"
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        payload = json.loads(text)
        # 身份核对：文件里登记的 strategy_id 必须与映射一致，防止写错策略。
        if payload.get("strategy_id") != sid:
            raise SystemExit(f"{path.name} strategy_id {payload.get('strategy_id')} != {sid}")
        metrics = payload.setdefault("metrics", {})
        row = strategies[sid]
        for key in cic.CARD_KEYS:
            metrics[key] = row.get(key)
        if row.get("ic_na"):
            metrics["ic_na"] = row["ic_na"]
            metrics.pop("ic_definition", None)
        else:
            metrics["ic_definition"] = DEFINITION
            metrics.pop("ic_na", None)
        # 原文件是紧凑 JSON 就保持紧凑；身份字段仍在开头，列表接口只扫前 8KB。
        indent = 2 if text.startswith("{\n") else None
        path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=indent), encoding="utf-8")
        written.append(path.name)
    return written


def main() -> None:
    """算 IC、跑自检 Gate；全过才回写列表文件。"""
    started = datetime.now().isoformat(timespec="seconds")
    before_fwd = base.snapshot_forward()
    before_runs = _runs_fingerprint()

    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    calendar = [pd.Timestamp(str(d)) for d in calendar_np]
    oos_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, regime.LOAD_START, OOS_END)]
    records, _bad = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in oos_days])
    symbols = sorted({c.lower() for day in members.values() for c in day})

    print("load regime factors", flush=True)
    f_a, f_b, adj, _ro, _rc, _vol, _cw, _vw, bench_full = regime._load(symbols)
    for frame in (f_a, f_b, adj):
        frame.index = pd.to_datetime(frame.index).normalize()

    strategies: Dict[str, Dict[str, object]] = {}
    checks: Dict[str, object] = {}

    # —— LOW_VOL：用原 Alpha 包函数重放日序列，先核对均值与已落盘一致 ——
    print("low_vol", flush=True)
    lv_ic, lv_ric = _low_vol_series()
    lv = _card(lv_ic, lv_ric)
    lv_ref = (json.loads(LOW_VOL_ALPHA.read_text(encoding="utf-8")).get("horizon_stats") or {}).get("21") or {}
    checks["low_vol_ref"] = {k: lv_ref.get(k) for k in ("ic_mean", "rankic_mean", "n_days")}
    g_lowvol = (
        lv["IC"] is not None
        and abs(lv["IC"] - float(lv_ref["ic_mean"])) < TOL
        and abs(lv["Rank IC"] - float(lv_ref["rankic_mean"])) < TOL
        and lv["n_days"] == int(lv_ref["n_days"])
    )
    strategies["low_vol_21d"] = lv

    # —— 管线自检：F_A 全样本外应复现 LOW_CLOSE_VWAP_DEV 已落盘的 IC / 标准差 ——
    print("close_vwap_dev self-check", flush=True)
    fa_ic, fa_ric = _xs(f_a, adj, members, oos_days, calendar)
    fa = _card(fa_ic, fa_ric)
    cvd_ref = json.loads(LOW_CVD_ALPHA.read_text(encoding="utf-8"))
    checks["close_vwap_dev_ref"] = {
        k: cvd_ref.get(k) for k in ("h21_ic_mean", "h21_ic_std", "h21_rankic_mean", "h21_rankic_std", "h21_ic_n_days")
    }
    checks["close_vwap_dev_recomputed"] = {k: fa[k] for k in ("IC", "ic_std", "Rank IC", "rankic_std", "n_days")}
    g_pipeline = (
        abs(fa["IC"] - float(cvd_ref["h21_ic_mean"])) < TOL
        and abs(fa["ic_std"] - float(cvd_ref["h21_ic_std"])) < TOL
        and abs(fa["Rank IC"] - float(cvd_ref["h21_rankic_mean"])) < TOL
        and abs(fa["rankic_std"] - float(cvd_ref["h21_rankic_std"])) < TOL
        and fa["n_days"] == int(cvd_ref["h21_ic_n_days"])
    )

    # —— 原 REGIME：冻结决策日志逐日切换 A=F_A / B=F_B ——
    print("regime original", flush=True)
    frozen_orig = load_regime_decisions("regime_index_mom_volfilter_63d")
    fresh_orig = regime._decide_regimes(bench_full, full_cal, oos_days)
    g_dec_orig = _same_decisions(fresh_orig, frozen_orig)
    map_orig = _regime_by_day(frozen_orig, oos_days)
    orig, orig_ic, orig_ric = _switch_ic({"A": f_a, "B": f_b}, map_orig, adj, members, oos_days, calendar)
    orig["signal_day_only"] = _signal_day_only(orig_ic, orig_ric, frozen_orig)
    strategies["regime_index_mom_volfilter_63d"] = orig

    # —— EPDELTA REGIME：同一切换，A=EP（PIT∩未停牌∩有限），B=F_B ——
    print("regime epdelta (EP panel)", flush=True)
    frozen_ep = load_regime_decisions("regime_index_mom_volfilter_vwapmom_epdelta_63d")
    g_dec_ep = _same_decisions(fresh_orig, frozen_ep)
    ep_w, pit, not_susp = epdelta._build_ep_panel(OOS_END)
    ep_daily = _ep_daily(ep_w, pit, not_susp)
    map_ep = _regime_by_day(frozen_ep, oos_days)
    epd, ep_ic, ep_ric = _switch_ic({"A": ep_daily, "B": f_b}, map_ep, adj, members, oos_days, calendar)
    epd["signal_day_only"] = _signal_day_only(ep_ic, ep_ric, frozen_ep)
    strategies["regime_index_mom_volfilter_vwapmom_epdelta_63d"] = epd

    # —— CTA：截面只有 4 只 ETF，按口径不适用 ——
    for sid in ("cta_etf_trend_v1", "cta_etf_trend_v2_lowvol"):
        strategies[sid] = {"ic_na": CTA_NA, "IC": None, "ICIR": None, "Rank IC": None, "Rank ICIR": None}

    min_days = min(int(strategies[s]["n_days"]) for s in ("low_vol_21d", "regime_index_mom_volfilter_63d",
                                                          "regime_index_mom_volfilter_vwapmom_epdelta_63d"))
    after_fwd = base.snapshot_forward()
    gates = {
        "G1_low_vol_mean_matches_alpha_pack": bool(g_lowvol),
        "G2_pipeline_reproduces_low_close_vwap_dev": bool(g_pipeline),
        "G3_regime_decisions_match_frozen_log": bool(g_dec_orig),
        "G4_epdelta_decisions_match_frozen_log": bool(g_dec_ep),
        "G5_n_days_ge_500": bool(min_days >= 500),
        "G6_all_card_values_finite": all(
            strategies[s][k] is not None
            for s in ("low_vol_21d", "regime_index_mom_volfilter_63d", "regime_index_mom_volfilter_vwapmom_epdelta_63d")
            for k in cic.CARD_KEYS
        ),
        "G7_forward_unchanged_before_apply": bool(before_fwd) and before_fwd == after_fwd,
    }
    passed = all(gates.values())

    OUT.mkdir(parents=True, exist_ok=True)
    payload = {
        "package": cic.PACKAGE,
        "definition": DEFINITION,
        "horizon": HORIZON,
        "oos": [OOS_START, OOS_END],
        "min_names": cvd.MIN_NAMES,
        "strategies": strategies,
        "checks": checks,
        "paper": False,
        "live": False,
    }
    (OUT / "ic_backfill.json").write_text(
        json.dumps(regime._jsonable(payload), ensure_ascii=False, indent=2), encoding="utf-8"
    )

    written: List[str] = []
    runs_unchanged = None
    fwd_final = None
    if passed:
        written = _apply(strategies)
        runs_unchanged = _runs_fingerprint() == before_runs
        fwd_final = base.snapshot_forward() == before_fwd
    gates["G8_non_target_runs_unchanged"] = runs_unchanged
    gates["G9_forward_unchanged_after_apply"] = fwd_final
    status = "PASS" if passed and runs_unchanged and fwd_final else "FAIL"
    gate = {
        "package": cic.PACKAGE,
        "status": status,
        "gates": gates,
        "written": written,
        "started": started,
        "finished": datetime.now().isoformat(timespec="seconds"),
        "paper": False,
        "live": False,
    }
    (OUT / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")
    _report(status, gates, strategies, checks, written)
    print(json.dumps(gate, ensure_ascii=False, indent=2), flush=True)
    if status != "PASS":
        raise SystemExit(1)


def _fmt(value) -> str:
    """报告里统一 4 位小数，空值写「不可验证」。"""
    return "不可验证" if value is None else f"{float(value):.4f}"


def _report(status, gates, strategies, checks, written) -> None:
    """写 REPORT.md：口径、Gate、各策略四项与分臂拆分。"""
    lines = [
        f"# {cic.PACKAGE}",
        "",
        f"- status: **{status}**",
        "- Paper=NO，Live=NO；EP Forward 未改；训练模型条目未改。",
        f"- 口径：{DEFINITION}",
        "",
        "## Gate",
        "",
    ]
    lines += [f"- {k}: {v}" for k, v in gates.items()]
    lines += ["", "## 结果", "", "| strategy_id | IC | ICIR | Rank IC | Rank ICIR | n_days |", "|---|---:|---:|---:|---:|---:|"]
    for sid, row in strategies.items():
        if row.get("ic_na"):
            lines.append(f"| {sid} | 不适用 | 不适用 | 不适用 | 不适用 | — |")
            continue
        lines.append(
            f"| {sid} | {_fmt(row['IC'])} | {_fmt(row['ICIR'])} | {_fmt(row['Rank IC'])} | "
            f"{_fmt(row['Rank ICIR'])} | {row['n_days']} |"
        )
    lines += ["", f"CTA：{CTA_NA}", "", "## 切换策略分臂", ""]
    for sid in ("regime_index_mom_volfilter_63d", "regime_index_mom_volfilter_vwapmom_epdelta_63d"):
        row = strategies[sid]
        for arm, sub in (row.get("by_arm") or {}).items():
            lines.append(
                f"- {sid} 臂{arm}: IC {_fmt(sub['IC'])}，ICIR {_fmt(sub['ICIR'])}，"
                f"Rank IC {_fmt(sub['Rank IC'])}，Rank ICIR {_fmt(sub['Rank ICIR'])}，有效日 {sub['n_days']}"
            )
        sig = row.get("signal_day_only") or {}
        lines.append(
            f"- {sid} 仅信号日（参考，不上卡片）: IC {_fmt(sig.get('IC'))}，Rank IC {_fmt(sig.get('Rank IC'))}，"
            f"有效日 {sig.get('n_days')}"
        )
    lines += ["", "## 自检", "", "```json", json.dumps(regime._jsonable(checks), ensure_ascii=False, indent=2), "```"]
    lines += ["", "## 回写文件", ""] + [f"- {name}" for name in written]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
