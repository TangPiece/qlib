#!/usr/bin/env python3
"""AB_SWITCH_VALIDATION_HIST_2006_2022_FROZEN_V1。

事前注册 S0–S5，两套 A 独立验证。主窗 2006~2022 做交付门；
2007/2015 与 2023-2026 只作描述。不改冻结 REGIME/EPDELTA 包，不重跑 OOS。
Paper=NO，Live=NO，不改 EP Forward。禁止搜参。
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
import regime_index_mom_volfilter_hist_2007_2016_01 as hist  # noqa: E402
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as oos  # noqa: E402
import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_hist_2006_2026_01 as epd  # noqa: E402

PACKAGE = "AB_SWITCH_VALIDATION_HIST_2006_2022_FROZEN_V1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
LOAD_START = "2005-01-04"
PATH_END = "2026-12-15"
MAIN_END = "2022-12-30"
GATE_EVENT_END = "2022-09-30"
R_START = "2006-01-04"
E_START = "2006-03-14"
STEP = 21
TOPK = 10
CAPITALS = (100_000.0, 200_000.0)
SCHEMES = ("S0", "S1", "S2", "S3", "S4", "S5")
# 只在本进程覆盖加载窗，不改冻结源文件。
hist.LOAD_START = LOAD_START
hist.HIST_END = PATH_END
oos.LOAD_START = LOAD_START
oos.OOS_END = PATH_END
epd.hist.LOAD_START = LOAD_START
epd.hist.HIST_END = PATH_END


def _jsonable(value):
    """把 numpy / NaN 收成可写入 JSON 的数。"""
    return hist._jsonable(value)


def _write(name: str, payload) -> None:
    """只往本实验目录落盘。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _finite(value) -> bool:
    """是否为有限数值。"""
    try:
        return bool(np.isfinite(float(value)))
    except (TypeError, ValueError):
        return False


def _signal_indices(days: Sequence[pd.Timestamp]) -> List[int]:
    """每 21 日取信号日，且必须有 T+1。"""
    out: List[int] = []
    for idx in range(0, len(days), STEP):
        if idx + 1 >= len(days):
            continue
        out.append(idx)
    return out


def _index_features(
    bench: pd.Series,
    full_cal: Sequence[pd.Timestamp],
    signal: pd.Timestamp,
) -> Dict[str, object]:
    """在信号日 T 计算冻结计划所需指数特征；窗口不足则 D=0。"""
    cal_index = {ts: i for i, ts in enumerate(full_cal)}
    loc = cal_index.get(pd.Timestamp(signal).normalize())
    empty = {
        "D": 0,
        "R252": None,
        "R63": None,
        "P21": None,
        "dR63": None,
        "Vratio": None,
        "vol63": None,
        "vol252": None,
        "new_high_accel": False,
        "close": None,
    }
    if loc is None or loc < 252:
        return empty
    window_days = full_cal[loc - 252 : loc + 1]
    px = []
    for day in window_days:
        if day not in bench.index:
            return empty
        val = float(bench[day])
        if not (np.isfinite(val) and val > 0):
            return empty
        px.append(val)
    px_arr = np.asarray(px, dtype=float)
    rets = px_arr[1:] / px_arr[:-1] - 1.0
    if rets.shape[0] != 252 or not np.all(np.isfinite(rets)):
        return empty
    close_t = float(px_arr[-1])
    r252 = float(close_t / px_arr[0] - 1.0)
    r63 = float(close_t / px_arr[-(63 + 1)] - 1.0)
    p21 = float(close_t / px_arr[-(21 + 1)] - 1.0)
    # ΔR63 = R63(T) - R63(T-21)，T-21 的 R63 用再往前 63 日价格。
    r63_lag = float(px_arr[-(21 + 1)] / px_arr[-(21 + 63 + 1)] - 1.0)
    d_r63 = float(r63 - r63_lag)
    vol252 = float(np.std(rets, ddof=1))
    vol63 = float(np.std(rets[-63:], ddof=1))
    if not all(_finite(x) for x in (r252, r63, p21, d_r63, vol252, vol63)) or vol252 <= 0:
        return empty
    high_252 = float(np.max(px_arr))
    new_high_accel = bool(close_t >= high_252 - 1e-12 and d_r63 > 0)
    return {
        "D": 1,
        "R252": r252,
        "R63": r63,
        "P21": p21,
        "dR63": d_r63,
        "Vratio": float(vol63 / vol252),
        "vol63": vol63,
        "vol252": vol252,
        "new_high_accel": new_high_accel,
        "close": close_t,
    }


def _s0_select(feat: Dict[str, object]) -> str:
    """S0：沿用冻结规则 mom>0 且 vol63<vol252 → B。"""
    if int(feat["D"]) != 1:
        return "A"
    if float(feat["R63"]) > 0 and float(feat["Vratio"]) < 1:
        return "B"
    return "A"


def _enter_exit(scheme: str, feat: Dict[str, object]) -> Tuple[bool, bool]:
    """返回 (可进入B, 应退出B)。S0 不走状态机。"""
    d_ok = int(feat["D"]) == 1
    r252 = feat["R252"]
    r63 = feat["R63"]
    p21 = feat["P21"]
    d_r63 = feat["dR63"]
    vratio = feat["Vratio"]
    accel = bool(feat["new_high_accel"])
    if scheme == "S1":
        enter = (
            d_ok
            and float(r252) > 0
            and float(r63) > 0
            and float(d_r63) >= 0
            and float(p21) >= 0
            and float(vratio) >= 1
            and (not accel)
        )
        exit_b = (
            (not d_ok)
            or float(r252) <= 0
            or float(r63) <= 0
            or float(d_r63) < 0
            or float(p21) < 0
            or float(vratio) < 1
        )
        return enter, exit_b
    if scheme == "S2":
        enter = d_ok and float(r252) > 0 and float(r63) > 0 and float(d_r63) >= 0 and float(vratio) >= 1
        exit_b = (not d_ok) or float(r63) <= 0 or float(vratio) < 1
        return enter, exit_b
    if scheme == "S3":
        enter = d_ok and float(r252) > 0 and float(r63) > 0 and float(vratio) >= 1
        exit_b = (not d_ok) or float(r63) <= 0 or float(vratio) < 1
        return enter, exit_b
    if scheme == "S4":
        enter = (
            d_ok
            and float(r252) > 0
            and float(d_r63) >= 0
            and float(p21) >= 0
            and float(vratio) >= 1
        )
        exit_b = (
            (not d_ok)
            or float(r252) <= 0
            or float(d_r63) < 0
            or float(p21) < 0
            or float(vratio) < 1
        )
        return enter, exit_b
    if scheme == "S5":
        enter = (
            d_ok
            and float(r252) > 0
            and float(r63) > 0
            and float(vratio) >= 1
            and (not accel)
        )
        exit_b = (not d_ok) or float(r63) <= 0 or float(vratio) < 1
        return enter, exit_b
    raise ValueError(scheme)


def _decide_scheme(
    scheme: str,
    feats: Sequence[Dict[str, object]],
    signal_dates: Sequence[str],
    exec_dates: Sequence[str],
) -> List[dict]:
    """按冻结方案生成逐期决策。S0 每期重算；其余走状态机。"""
    decisions: List[dict] = []
    state = "A"
    cooldown_left = 0
    has_cooldown = scheme in ("S1", "S5")
    for feat, signal, exec_day in zip(feats, signal_dates, exec_dates):
        prev = state
        if scheme == "S0":
            selected = _s0_select(feat)
            cooldown_applied = False
        else:
            enter, exit_b = _enter_exit(scheme, feat)
            cooldown_applied = False
            if has_cooldown and cooldown_left > 0:
                selected = "A"
                cooldown_left -= 1
                cooldown_applied = True
            elif state == "B":
                selected = "A" if exit_b else "B"
                if selected == "A" and has_cooldown:
                    cooldown_left = 1
            else:
                selected = "B" if enter else "A"
        new_b = prev == "A" and selected == "B"
        decisions.append(
            {
                "scheme": scheme,
                "signal_date": signal,
                "exec_date": exec_day,
                "selected_strategy": selected,
                "prev_strategy": prev,
                "new_b_entry": bool(new_b),
                "cooldown_applied": bool(cooldown_applied),
                "D": int(feat["D"]),
                "R252": feat["R252"],
                "R63": feat["R63"],
                "P21": feat["P21"],
                "dR63": feat["dR63"],
                "Vratio": feat["Vratio"],
                "new_high_accel": bool(feat["new_high_accel"]),
            }
        )
        state = selected
    return decisions


def _g4_violations(scheme: str, decisions: Sequence[dict]) -> int:
    """G4：方案自身禁止条件下新开 B 的次数。"""
    n = 0
    for dec in decisions:
        if not dec["new_b_entry"]:
            continue
        if scheme == "S0":
            if int(dec["D"]) != 1 or not (float(dec["R63"]) > 0 and float(dec["Vratio"]) < 1):
                n += 1
            continue
        enter, _exit_b = _enter_exit(scheme, dec)
        if (not enter) or bool(dec["cooldown_applied"]):
            n += 1
        if scheme in ("S1", "S5") and (
            (dec["Vratio"] is not None and float(dec["Vratio"]) < 1) or bool(dec["new_high_accel"])
        ):
            n += 1
    return n


def _forward_path(
    bench: pd.Series,
    full_cal: Sequence[pd.Timestamp],
    signal: pd.Timestamp,
    horizon: int,
) -> Optional[pd.Series]:
    """取 T 到 T+horizon 的指数收盘；不足则 None。仅用于事后诊断标签。"""
    cal_index = {ts: i for i, ts in enumerate(full_cal)}
    loc = cal_index.get(pd.Timestamp(signal).normalize())
    if loc is None or loc + horizon >= len(full_cal):
        return None
    days = full_cal[loc : loc + horizon + 1]
    vals = []
    for day in days:
        if day not in bench.index or not _finite(bench[day]) or float(bench[day]) <= 0:
            return None
        vals.append(float(bench[day]))
    return pd.Series(vals, index=days)


def _late_catch_label(path: pd.Series) -> Tuple[bool, float]:
    """事后标签：T 到 T+63 最大回撤是否 >=15%。不回写信号。"""
    start = float(path.iloc[0])
    mdd = 1.0 - float(path.min()) / start
    return bool(mdd >= 0.15), float(mdd)


def _immediate_catch(bench: pd.Series, full_cal: Sequence[pd.Timestamp], signal: pd.Timestamp) -> Optional[float]:
    """即时接盘诊断：T+1 到 T+21 的收盘路径收益。缺数据则空。"""
    path = _forward_path(bench, full_cal, signal, 21)
    if path is None:
        return None
    # 规格写 T+1 Open ~ T+21 收盘；此处用可得的收盘路径作只报告诊断。
    return float(path.iloc[-1] / path.iloc[0] - 1.0)


def _plans_from_decisions(
    decisions: Sequence[dict],
    hist_days: Sequence[pd.Timestamp],
    a_top_fn,
    b_top_fn,
) -> Dict[pd.Timestamp, List[Tuple[str, float]]]:
    """按决策生成 T+1 执行计划。"""
    date_map = {str(ts.date()): ts for ts in hist_days}
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    for dec in decisions:
        signal = date_map[str(dec["signal_date"])]
        exec_day = date_map[str(dec["exec_date"])]
        top = a_top_fn(signal) if dec["selected_strategy"] == "A" else b_top_fn(signal)
        if len(top) < TOPK:
            raise RuntimeError(
                f"{dec['scheme']} {dec['selected_strategy']} 在 {signal.date()} Top{TOPK} 不足: {len(top)}"
            )
        plans[exec_day] = top
    return plans


def _active_factor(
    decisions: Sequence[dict],
    hist_days: Sequence[pd.Timestamp],
    f_a: pd.DataFrame,
    f_b: pd.DataFrame,
) -> pd.DataFrame:
    """信号日写入当期子策略分数，供卖出排序。"""
    cols = sorted(set(map(str, f_a.columns)) | set(map(str, f_b.columns)))
    score = pd.DataFrame(np.nan, index=f_a.index.union(f_b.index), columns=cols, dtype=float)
    date_map = {str(ts.date()): ts for ts in hist_days}
    for dec in decisions:
        ts = date_map[str(dec["signal_date"])]
        src = f_a if dec["selected_strategy"] == "A" else f_b
        if ts not in src.index:
            continue
        for code, value in src.loc[ts].items():
            key = str(code).lower()
            if key in score.columns and _finite(value):
                score.at[ts, key] = float(value)
    return score


def _slice_nav(nav: pd.Series, start: str, end: str) -> pd.Series:
    """截取窗口净值。"""
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    return nav[(nav.index >= pd.Timestamp(start)) & (nav.index <= pd.Timestamp(end))]


def _ann_excess(nav: pd.Series, bench: pd.Series) -> Dict[str, Optional[float]]:
    """窗口复利年化及相对指数超额。"""
    nav = nav.dropna()
    if len(nav) < 2:
        return {"annual_return": None, "annual_net_excess": None, "n_daily": 0, "final_asset": None}
    rets = nav.pct_change().iloc[1:]
    n = int(len(rets))
    growth = float(nav.iloc[-1] / nav.iloc[0])
    port_ann = growth ** (252.0 / n) - 1.0 if n > 0 and growth > 0 else float("nan")
    b = bench.reindex(nav.index)
    if b.isna().any() or float(b.iloc[0]) <= 0:
        idx_ann = float("nan")
    else:
        idx_ann = (float(b.iloc[-1]) / float(b.iloc[0])) ** (252.0 / n) - 1.0
    excess = port_ann - idx_ann if _finite(port_ann) and _finite(idx_ann) else None
    return {
        "annual_return": None if not _finite(port_ann) else float(port_ann),
        "index_annual_return": None if not _finite(idx_ann) else float(idx_ann),
        "annual_net_excess": excess,
        "n_daily": n,
        "final_asset": float(nav.iloc[-1]),
        "start_asset": float(nav.iloc[0]),
    }


def _event_stats(
    decisions: Sequence[dict],
    bench: pd.Series,
    full_cal: Sequence[pd.Timestamp],
    event_end: str,
    window_start: Optional[str] = None,
    window_end: Optional[str] = None,
    complete_only: bool = True,
) -> Dict[str, object]:
    """统计新开 B 与末段接盘。complete_only 时只用 T<=event_end 且 T+63 完整的事件。"""
    new_b = 0
    late = 0
    immediate = 0
    incomplete = 0
    details = []
    for dec in decisions:
        if not dec["new_b_entry"]:
            continue
        signal = str(dec["signal_date"])
        if window_start and signal < window_start:
            continue
        if window_end and signal > window_end:
            continue
        path = _forward_path(bench, full_cal, pd.Timestamp(signal), 63)
        if path is None:
            incomplete += 1
            if complete_only:
                continue
        if complete_only and signal > event_end:
            incomplete += 1
            continue
        new_b += 1
        bull = dec["R252"] is not None and float(dec["R252"]) > 0
        late_flag = False
        mdd = None
        if path is not None:
            late_flag, mdd = _late_catch_label(path)
            late_flag = bool(bull and late_flag)
            if late_flag:
                late += 1
        imm = _immediate_catch(bench, full_cal, pd.Timestamp(signal))
        imm_flag = bool(imm is not None and imm <= -0.08)
        if imm_flag:
            immediate += 1
        details.append(
            {
                "signal_date": signal,
                "R252": dec["R252"],
                "bull_background": bull,
                "late_catch": late_flag,
                "mdd_63": mdd,
                "ret_21": imm,
                "immediate_catch": imm_flag,
            }
        )
    ratio = (late / new_b) if new_b else 0.0
    return {
        "new_b_events": new_b,
        "late_catch_events": late,
        "late_catch_ratio": ratio,
        "immediate_catch_events": immediate,
        "incomplete_events": incomplete,
        "events": details,
    }


def _run_scheme_books(
    package_id: str,
    scheme: str,
    decisions: Sequence[dict],
    hist_days: Sequence[pd.Timestamp],
    a_top_fn,
    b_top_fn,
    f_a: pd.DataFrame,
    f_b: pd.DataFrame,
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
    bench_hist: pd.Series,
    run_book_fn,
    main_start: str,
) -> Dict[str, object]:
    """跑某一方案的 100k/200k，并截主窗与切片。"""
    plans = _plans_from_decisions(decisions, hist_days, a_top_fn, b_top_fn)
    active = _active_factor(decisions, hist_days, f_a, f_b)
    books = {}
    execution = {
        "lot_violations": 0,
        "fee_missing_count": 0,
        "negative_cash_days": 0,
        "non_t1_open_trades": 0,
    }
    for capital in CAPITALS:
        label = "100k" if capital == 100_000 else "200k"
        stats = run_book_fn(capital, hist_days, plans, active, raw_open, raw_close)
        nav = stats["nav"]
        main = _ann_excess(_slice_nav(nav, main_start, MAIN_END), bench_hist)
        slice_2326 = _ann_excess(_slice_nav(nav, "2023-01-03", PATH_END), bench_hist)
        books[label] = {
            "main": main,
            "slice_2023_2026": slice_2326,
            "sharpe_fullpath": stats.get("sharpe"),
            "n_rebalance_days": stats.get("n_rebalance_days"),
            "lot_violations": stats.get("lot_violations"),
            "fee_missing_count": stats.get("fee_missing_count"),
            "negative_cash_days": stats.get("negative_cash_days"),
        }
        execution["lot_violations"] += int(stats["lot_violations"])
        execution["fee_missing_count"] += int(stats["fee_missing_count"])
        execution["negative_cash_days"] += int(stats["negative_cash_days"])
        _write(
            f"{package_id}_{scheme}_portfolio_main_{label}.json",
            {"package": package_id, "scheme": scheme, "capital": label, **main},
        )
    a_n = sum(1 for d in decisions if d["selected_strategy"] == "A")
    b_n = sum(1 for d in decisions if d["selected_strategy"] == "B")
    cooldown_n = sum(1 for d in decisions if d["cooldown_applied"])
    return {
        "books": books,
        "execution": execution,
        "a_periods": a_n,
        "b_periods": b_n,
        "cooldown_triggers": cooldown_n,
        "n_decisions": len(decisions),
    }


def _load_price_bundle(start: str):
    """加载 A/B 共用行情、成分、指数。"""
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    hist_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, start, PATH_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, LOAD_START, PATH_END)]
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in hist_days])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    f_a, f_b, _adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = hist._load(symbols)
    for frame in (f_a, f_b, raw_open, raw_close, close_w, vwap_w):
        frame.index = pd.to_datetime(frame.index).normalize()
        frame.columns = [str(c).lower() for c in frame.columns]
    bench_full.index = pd.to_datetime(bench_full.index).normalize()
    bench_hist = bench_full.reindex(hist_days)
    bench_hist.index = pd.to_datetime(bench_hist.index).normalize()
    return {
        "hist_days": hist_days,
        "full_cal": full_cal,
        "members": members,
        "bad_lines": bad_lines,
        "f_a_cvd": f_a,
        "f_b": f_b,
        "raw_open": raw_open,
        "raw_close": raw_close,
        "bench_full": bench_full,
        "bench_hist": bench_hist,
    }


def main() -> None:
    """执行冻结验证：R/E 两包 × S0–S5。"""
    before = base.snapshot_forward()
    print("load R bundle", flush=True)
    bundle_r = _load_price_bundle(R_START)
    print("load E bundle / EP panel", flush=True)
    bundle_e = _load_price_bundle(E_START)
    ep_w, pit, not_susp = epd._build_ep_panel(E_START, PATH_END)

    def r_a_top(ts):
        return hist._top_from_factor(bundle_r["f_a_cvd"], bundle_r["members"], ts)

    def r_b_top(ts):
        return hist._top_from_factor(bundle_r["f_b"], bundle_r["members"], ts)

    def e_a_top(ts):
        return epd._ep_top(ep_w, pit, not_susp, ts)

    def e_b_top(ts):
        return hist._top_from_factor(bundle_e["f_b"], bundle_e["members"], ts)

    packages = {
        "R": {
            "bundle": bundle_r,
            "start": R_START,
            "a_name": "LOW_CLOSE_VWAP_DEV",
            "a_top": r_a_top,
            "b_top": r_b_top,
            "f_a": bundle_r["f_a_cvd"],
            "run_book": oos._run_book,
        },
        "E": {
            "bundle": bundle_e,
            "start": E_START,
            "a_name": "EP_Qlib_Delta",
            "a_top": e_a_top,
            "b_top": e_b_top,
            "f_a": ep_w,
            "run_book": lambda capital, days, plans, factor, raw_open, raw_close: epd._run_book(
                capital, days, plans, factor, raw_open, raw_close
            ),
        },
    }

    after = None
    report = {
        "package": PACKAGE,
        "package_note": "历史验证，非 OOS 资格重判；PASS 只表示满足本实验设计目标",
        "paper": False,
        "live": False,
        "packages": {},
    }
    all_pass = True
    for pkg_id, cfg in packages.items():
        bundle = cfg["bundle"]
        hist_days = bundle["hist_days"]
        sig_idx = _signal_indices(hist_days)
        signal_dates = [str(hist_days[i].date()) for i in sig_idx]
        exec_dates = [str(hist_days[i + 1].date()) for i in sig_idx]
        feats = [
            _index_features(bundle["bench_full"], bundle["full_cal"], hist_days[i]) for i in sig_idx
        ]
        pkg_out = {"a_strategy": cfg["a_name"], "start": cfg["start"], "schemes": {}}
        s0_events = None
        for scheme in SCHEMES:
            print("run", pkg_id, scheme, flush=True)
            decisions = _decide_scheme(scheme, feats, signal_dates, exec_dates)
            _write(f"{pkg_id}_{scheme}_decisions.json", {"decisions": decisions})
            books = _run_scheme_books(
                pkg_id,
                scheme,
                decisions,
                hist_days,
                cfg["a_top"],
                cfg["b_top"],
                cfg["f_a"],
                bundle["f_b"],
                bundle["raw_open"],
                bundle["raw_close"],
                bundle["bench_hist"],
                cfg["run_book"],
                cfg["start"],
            )
            events = _event_stats(
                decisions,
                bundle["bench_full"],
                bundle["full_cal"],
                GATE_EVENT_END,
                window_start=cfg["start"],
                window_end=MAIN_END,
                complete_only=True,
            )
            diag_2007 = _event_stats(
                decisions,
                bundle["bench_full"],
                bundle["full_cal"],
                "2008-03-31",
                window_start="2006-10-01",
                window_end="2008-03-31",
                complete_only=False,
            )
            diag_2015 = _event_stats(
                decisions,
                bundle["bench_full"],
                bundle["full_cal"],
                "2016-03-31",
                window_start="2014-10-01",
                window_end="2016-03-31",
                complete_only=False,
            )
            if scheme == "S0":
                s0_events = events
            g1 = (
                books["execution"]["lot_violations"] == 0
                and books["execution"]["fee_missing_count"] == 0
                and books["execution"]["negative_cash_days"] == 0
            )
            g4_n = _g4_violations(scheme, decisions)
            g4 = g4_n == 0
            if scheme == "S0":
                g2 = True
                g3 = True
            else:
                s0_late = int(s0_events["late_catch_events"])
                s0_ratio = float(s0_events["late_catch_ratio"])
                g2 = int(events["late_catch_events"]) <= s0_late
                if s0_late == 0:
                    g2 = int(events["late_catch_events"]) == 0
                g3 = float(events["late_catch_ratio"]) <= s0_ratio + 1e-15
            checks = {"G1": bool(g1), "G2": bool(g2), "G3": bool(g3), "G4": bool(g4)}
            status = "PASS" if all(checks.values()) else "FAIL"
            if status != "PASS":
                all_pass = False
            pkg_out["schemes"][scheme] = {
                "status": status,
                "checks": checks,
                "g4_violations": g4_n,
                "events_main_gate": {
                    k: events[k]
                    for k in (
                        "new_b_events",
                        "late_catch_events",
                        "late_catch_ratio",
                        "immediate_catch_events",
                        "incomplete_events",
                    )
                },
                "diag_2007": {
                    k: diag_2007[k]
                    for k in ("new_b_events", "late_catch_events", "late_catch_ratio")
                },
                "diag_2015": {
                    k: diag_2015[k]
                    for k in ("new_b_events", "late_catch_events", "late_catch_ratio")
                },
                "a_periods": books["a_periods"],
                "b_periods": books["b_periods"],
                "cooldown_triggers": books["cooldown_triggers"],
                "main_100k": books["books"]["100k"]["main"],
                "main_200k": books["books"]["200k"]["main"],
                "slice_2023_2026_100k": books["books"]["100k"]["slice_2023_2026"],
                "slice_2023_2026_200k": books["books"]["200k"]["slice_2023_2026"],
            }
        report["packages"][pkg_id] = pkg_out

    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    report["forward_unchanged"] = forward_ok
    if not forward_ok:
        all_pass = False
    report["status"] = "PASS" if all_pass else "FAIL"
    report["checked_at"] = datetime.now().isoformat(timespec="seconds")
    _write("summary.json", report)

    # 机械写 REPORT，数字只来自 summary。
    lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质",
        "- 历史验证，非 OOS 资格重判",
        "- 多方案事前注册，不是搜参，不选最优改规则",
        "- Paper=NO；Live=NO；Forward 未改",
        f"- forward_unchanged: {forward_ok}",
        f"- overall_status: {report['status']}",
        "",
        "## 冻结规格摘要",
        "- B 固定 VWAP_MOM",
        "- 包 R：A=LOW_CLOSE_VWAP_DEV，主窗 2006-01-04~2022-12-30",
        "- 包 E：A=EP_Qlib_Delta，主窗 2006-03-14~2022-12-30",
        "- 方案 S0–S5 事前注册；S0 为当前冻结规则对照",
        "- 主门只计 T<=2022-09-30 的完整新开 B 事件",
        "- 末段接盘标签：R252>0 且随后 63 日指数最大回撤>=15%；只诊断，不回写信号",
        "",
        "## 分方案结果",
    ]
    for pkg_id, pkg in report["packages"].items():
        lines.append(f"### 包 {pkg_id} / A={pkg['a_strategy']}")
        for scheme, row in pkg["schemes"].items():
            ev = row["events_main_gate"]
            lines.append(
                f"- {scheme}: {row['status']} checks={row['checks']} "
                f"late={ev['late_catch_events']}/{ev['new_b_events']} "
                f"ratio={ev['late_catch_ratio']} "
                f"main_excess_100k={row['main_100k']['annual_net_excess']} "
                f"main_excess_200k={row['main_200k']['annual_net_excess']} "
                f"B_periods={row['b_periods']}"
            )
        lines.append("")
    lines.extend(
        [
            "## 缺口",
            "- 即时接盘诊断用收盘路径近似，只报告不进门",
            "- 2023-2026 切片不与冻结 OOS 混用",
            "- 本包不授权 Paper/Live，不替换原 REGIME / EPDELTA",
            "",
        ]
    )
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    gate = {
        "gate": PACKAGE,
        "status": report["status"],
        "forward_unchanged": forward_ok,
        "paper": False,
        "live": False,
        "packages": {
            pkg_id: {
                scheme: {
                    "status": row["status"],
                    "checks": row["checks"],
                    "late_catch_events": row["events_main_gate"]["late_catch_events"],
                    "new_b_events": row["events_main_gate"]["new_b_events"],
                    "late_catch_ratio": row["events_main_gate"]["late_catch_ratio"],
                    "main_excess_100k": row["main_100k"]["annual_net_excess"],
                    "main_excess_200k": row["main_200k"]["annual_net_excess"],
                }
                for scheme, row in pkg["schemes"].items()
            }
            for pkg_id, pkg in report["packages"].items()
        },
    }
    _write("gate.json", gate)
    print("status", report["status"], "forward", forward_ok, flush=True)
    for pkg_id, pkg in report["packages"].items():
        for scheme, row in pkg["schemes"].items():
            print(
                pkg_id,
                scheme,
                row["status"],
                "late",
                row["events_main_gate"]["late_catch_events"],
                "/",
                row["events_main_gate"]["new_b_events"],
                "excess100",
                row["main_100k"]["annual_net_excess"],
                flush=True,
            )


if __name__ == "__main__":
    main()
