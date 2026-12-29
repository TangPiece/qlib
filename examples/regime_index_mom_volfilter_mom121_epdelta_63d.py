#!/usr/bin/env python3
"""REGIME_INDEX_MOM_VOLFILTER_MOM121_EPDELTA_63D_v1。

只把原 EPDELTA 的子策略 B 换成协议 BASELINE_V1 的 MOM12-1 Top10。
A、Regime、21 日网格、COST_V1 账本沿用原包。不覆盖原 EPDELTA / REGMOM25。
Paper=NO，Live=NO，不改 EP Forward，不搜参，不写 mlruns，不静默填补分数。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
_FACTOR_LAB = _ALPHALENS_EXAMPLES / "factor_lab"
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES), str(_FACTOR_LAB)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
import qlib_bridge as qb  # noqa: E402
import regime_index_mom_volfilter_hist_2007_2016_01 as hist_engine  # noqa: E402
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as oos_engine  # noqa: E402
import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_hist_2006_2026_01 as ep_2006  # noqa: E402
import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_hist_2007_2016_01 as ep_2007  # noqa: E402
import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_oos_01 as ep_oos  # noqa: E402
from portfolio_share_ledger import order_cost  # noqa: E402

EXPERIMENT_ID = "REGIME_INDEX_MOM_VOLFILTER_MOM121_EPDELTA_63D_v1"
# 冻结 MOM12-1：与协议 BASELINE_V1 / qlib_bridge.MOMENTUM_FACTORS 同一表达式。
MOM121_NAME = "MOM12-1"
MOM121_EXPR = "Ref($close, 21) / Ref($close, 252) - 1"
MOM121_WARMUP = 252
CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
OOS_START, OOS_END = "2023-01-03", "2026-12-15"
OOS_LOAD_START = "2016-01-04"
HIST2007_START, HIST2007_END = "2007-01-04", "2016-12-30"
HIST2006_START, HIST2006_END = "2006-03-14", "2026-12-15"
HIST_LOAD_START = "2005-01-04"
OUT_ROOT = _QLIB_EXAMPLES / "factor_lab_output" / EXPERIMENT_ID
ORIG_ROOT = _QLIB_EXAMPLES / "factor_lab_output"
ORIG_PKGS = {
    "W_2023_2026": "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01",
    "W_2007_2016": "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2007_2016_01",
    "W_2006_2026": "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2006_2026_01",
}
# REGMOM25 替换-B 包只作只读对照，禁止改写。
REGMOM25_PKG = "REGIME_INDEX_MOM_VOLFILTER_REGMOM25_EPDELTA_63D_v1"
BASELINE = {
    "W_2023_2026": {
        "100k": {
            "annual_net_excess": 0.20418624634806481,
            "sharpe": 0.9340207863373369,
            "account_max_drawdown": -0.2104786265883909,
        },
        "200k": {
            "annual_net_excess": 0.18785957113818008,
            "sharpe": 0.8546734532025174,
            "account_max_drawdown": -0.22651018596533445,
        },
    },
    "W_2007_2016": {
        "100k": {
            "annual_net_excess": -0.05584620334205004,
            "sharpe": 0.15644775989983997,
            "account_max_drawdown": -0.8450317654483916,
        },
        "200k": {
            "annual_net_excess": -0.06600611942569679,
            "sharpe": 0.13200229514916897,
            "account_max_drawdown": -0.8500229332956606,
        },
    },
    "W_2006_2026": {
        "100k": {
            "annual_net_excess": -0.04261619437669628,
            "sharpe": 0.24169677951474738,
            "account_max_drawdown": -0.8224559525860329,
        },
        "200k": {
            "annual_net_excess": -0.03258785846356815,
            "sharpe": 0.27537231749412355,
            "account_max_drawdown": -0.8201976407451117,
        },
    },
}


def _jsonable(value):
    """把 numpy / NaN 收成可写入 JSON 的数。"""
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
    if isinstance(value, pd.Timestamp):
        return str(value.date())
    return value


def _sha256_file(path: Path) -> str:
    """计算文件指纹。"""
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def _write_json(path: Path, payload) -> None:
    """只写入本实验目录。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_jsonable(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def _write_csv(path: Path, rows: Sequence[dict], fieldnames: Sequence[str]) -> None:
    """按指定列写出 CSV；空表也保留表头。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def _restore_hist_engine(hist_end: str) -> None:
    """hist_2006 导入会改写 hist_engine.HIST_END；每窗运行前恢复本窗结束日。"""
    hist_engine.LOAD_START = "2005-01-04"
    hist_engine.HIST_END = hist_end


def _price_at(wide: pd.DataFrame, ts: pd.Timestamp, code: str) -> float:
    """取宽表某日某代码；缺失返回 NaN。"""
    col = str(code).strip().lower()
    if ts not in wide.index or col not in wide.columns:
        return float("nan")
    try:
        return float(wide.at[ts, col])
    except (TypeError, ValueError):
        return float("nan")


def _read_json(path: Path) -> dict:
    """只读原包，不改写。"""
    return json.loads(path.read_text(encoding="utf-8"))


def _orig_files(window_id: str) -> Tuple[List[dict], List[dict]]:
    """读取对应原 EPDELTA 包的决策日志与选股，作为网格与 A 名单对照。"""
    pkg = ORIG_PKGS[window_id]
    regime = _read_json(ORIG_ROOT / pkg / "regime_report.json")
    picks = _read_json(ORIG_ROOT / pkg / "signal_picks.json").get("picks") or []
    decisions = list(regime.get("regime_decision_log") or [])
    if not decisions or not picks:
        raise RuntimeError(f"原包 {pkg} 缺少 regime_decision_log 或 signal_picks")
    return decisions, picks


def _pkg_fingerprint(pkg_names: Sequence[str]) -> dict:
    """记录指定包 REPORT.md / gate.json 的 sha256 与 mtime，跑完后再比。"""
    out = {}
    for pkg in pkg_names:
        for name in ("REPORT.md", "gate.json"):
            path = ORIG_ROOT / pkg / name
            out[f"{pkg}/{name}"] = {
                "exists": path.exists(),
                "sha256": _sha256_file(path) if path.exists() else None,
                "mtime": path.stat().st_mtime if path.exists() else None,
            }
    return out


def _orig_fingerprint() -> dict:
    """原 EPDELTA 三窗包指纹。"""
    return _pkg_fingerprint(list(ORIG_PKGS.values()))


def _regmom25_fingerprint() -> dict:
    """REGMOM25 替换-B 包指纹，本实验不得改写。"""
    return _pkg_fingerprint([REGMOM25_PKG])


def _switch_dates(decisions: Sequence[Dict[str, object]]) -> List[str]:
    """相邻信号日子策略变化记一次切换。"""
    out: List[str] = []
    for i in range(1, len(decisions)):
        if decisions[i]["selected_strategy"] != decisions[i - 1]["selected_strategy"]:
            out.append(str(decisions[i]["signal_date"]))
    return out


def _active_by_day(
    decisions: Sequence[Dict[str, object]],
    days: Sequence[pd.Timestamp],
) -> Dict[str, str]:
    """执行日（含）到下一执行日前一日，标记当期子策略。"""
    date_map = {str(ts.date()): ts for ts in days}
    day_index = {ts: i for i, ts in enumerate(days)}
    active: Dict[str, str] = {}
    for i, dec in enumerate(decisions):
        exec_day = date_map[str(dec["exec_date"])]
        if i + 1 < len(decisions):
            next_exec = date_map[str(decisions[i + 1]["exec_date"])]
            end_loc = day_index[next_exec] - 1
        else:
            end_loc = len(days) - 1
        start_loc = day_index[exec_day]
        for loc in range(start_loc, end_loc + 1):
            active[str(days[loc].date())] = str(dec["selected_strategy"])
    if days:
        first = str(days[0].date())
        active.setdefault(first, str(decisions[0]["selected_strategy"]) if decisions else "")
    return active


def _equity_rows(
    stats: dict,
    bench: pd.Series,
    days: Sequence[pd.Timestamp],
    decisions: Sequence[Dict[str, object]],
) -> List[dict]:
    """日净值明细。首日无日收益。"""
    nav: pd.Series = stats["nav"]
    rets: pd.Series = stats["returns"]
    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    bench_rets = bench.pct_change()
    active = _active_by_day(decisions, days)
    rebalance_days = {str(dec["exec_date"]) for dec in decisions}
    rows = []
    for ts in days:
        key = str(ts.date())
        rows.append(
            {
                "date": key,
                "nav": float(nav.loc[ts]) if ts in nav.index else None,
                "daily_return": float(rets.loc[ts]) if ts in rets.index else None,
                "benchmark_close": float(bench.loc[ts]) if ts in bench.index else None,
                "benchmark_return": float(bench_rets.loc[ts]) if ts in bench_rets.index else None,
                "active_substrategy": active.get(key, ""),
                "rebalance_flag": 1 if key in rebalance_days else 0,
            }
        )
    return rows


def _trade_rows(
    books: Sequence[dict],
    decisions: Sequence[Dict[str, object]],
    raw_open: pd.DataFrame,
) -> List[dict]:
    """由持仓账本还原成交。卖出用账本记录的开盘价；买入用当日原始开盘价。"""
    exec_to_signal = {str(dec["exec_date"]): dec for dec in decisions}
    prev_shares: Dict[str, int] = {}
    rows: List[dict] = []
    for book in books:
        trade_date = str(book["date"])
        dec = exec_to_signal.get(trade_date)
        assigned = str(dec["selected_strategy"]) if dec else ""
        signal_date = str(dec["signal_date"]) if dec else ""
        ts = pd.Timestamp(trade_date)
        sold = {str(item["code"]).lower(): item for item in (book.get("sells") or [])}
        now_shares = {str(k).lower(): int(v) for k, v in (book.get("shares") or {}).items()}
        for code, item in sold.items():
            shares = int(item.get("amount") or 0)
            price = float(item.get("price") or float("nan"))
            notional = shares * price if np.isfinite(price) else 0.0
            _comm, _stamp, fee, _hit = order_cost(ts, "sell", notional) if notional > 0 else (0, 0, 0, False)
            rows.append(
                {
                    "signal_date": signal_date,
                    "trade_date": trade_date,
                    "assigned_substrategy": assigned,
                    "code": code,
                    "side": "sell",
                    "shares": shares,
                    "price": price if np.isfinite(price) else None,
                    "fee": float(fee),
                    "reason": "exit_not_in_top",
                }
            )
        for code, shares_now in now_shares.items():
            held_before = int(prev_shares.get(code, 0))
            bought = shares_now - held_before
            if bought <= 0:
                continue
            price = _price_at(raw_open, ts, code)
            notional = bought * price if np.isfinite(price) else 0.0
            _comm, _stamp, fee, _hit = order_cost(ts, "buy", notional) if notional > 0 else (0, 0, 0, False)
            rows.append(
                {
                    "signal_date": signal_date,
                    "trade_date": trade_date,
                    "assigned_substrategy": assigned,
                    "code": code,
                    "side": "buy",
                    "shares": int(bought),
                    "price": float(price) if np.isfinite(price) else None,
                    "fee": float(fee),
                    "reason": "enter_or_add",
                }
            )
        prev_shares = now_shares
    return rows


def _delta(new_value, old_value):
    """同窗口同资金档差值；缺数则空。"""
    if new_value is None or old_value is None:
        return None
    try:
        left = float(new_value)
        right = float(old_value)
    except (TypeError, ValueError):
        return None
    if not (np.isfinite(left) and np.isfinite(right)):
        return None
    return left - right


def _lower_frames(*frames: pd.DataFrame) -> None:
    """行情宽表索引与列名对齐账本。"""
    for frame in frames:
        frame.index = pd.to_datetime(frame.index).normalize()
        frame.columns = [str(c).strip().lower() for c in frame.columns]


def _assert_decisions_match(window_id: str, rebuilt: Sequence[dict], orig: Sequence[dict]) -> None:
    """切换日历必须与原包逐期一致；本实验不重造网格。"""
    if len(rebuilt) != len(orig):
        raise RuntimeError(f"{window_id} 决策条数与原包不一致: {len(rebuilt)} vs {len(orig)}")
    for left, right in zip(rebuilt, orig):
        for key in ("signal_date", "exec_date", "selected_strategy"):
            if str(left.get(key)) != str(right.get(key)):
                raise RuntimeError(
                    f"{window_id} 决策字段 {key} 与原包不一致: {left.get(key)} vs {right.get(key)}"
                )


def _lower_code(code: str) -> str:
    """账本列名统一小写。"""
    return str(code).strip().lower()


def _members_lower(members: Dict[np.datetime64, set], ts: pd.Timestamp) -> List[str]:
    """当天 PIT 成分转小写。"""
    day = np.datetime64(str(pd.Timestamp(ts).date()))
    return sorted(_lower_code(code) for code in members.get(day, ()))


def _top_from_score(
    score_row: pd.Series,
    names: Iterable[str],
    topk: int = TOPK,
) -> List[Tuple[str, float]]:
    """MOM12-1 高分做多；并列代码升序。不足 topk 由调用方硬失败。"""
    rows: List[Tuple[str, float]] = []
    for raw in names:
        code = _lower_code(raw)
        value = float(score_row.get(code, np.nan)) if code in score_row.index else float("nan")
        if np.isfinite(value):
            rows.append((code, value))
    rows.sort(key=lambda item: (-item[1], item[0]))
    return rows[:topk]


def _n_finite_scores(score_row: pd.Series, names: Iterable[str]) -> int:
    """统计 PIT 成员中有限 MOM12-1 分数个数；不填补。"""
    n_valid = 0
    for raw in names:
        code = _lower_code(raw)
        value = float(score_row.get(code, np.nan)) if code in score_row.index else float("nan")
        if np.isfinite(value):
            n_valid += 1
    return n_valid


def _assert_mom121_expr() -> None:
    """启动对账：实验室 MOM12-1 表达式必须等于冻结 BASELINE_V1。"""
    actual = qb.MOMENTUM_FACTORS.get(MOM121_NAME)
    if actual != MOM121_EXPR:
        raise RuntimeError(
            f"qlib_bridge.MOMENTUM_FACTORS[{MOM121_NAME}]={actual!r} 与冻结 {MOM121_EXPR!r} 不一致"
        )


def _load_mom121_panel(window_id: str, start: str, end: str) -> Tuple[pd.DataFrame, dict]:
    """按实验室基线拉 MOM12-1 宽表。

    start/end 为窗口信号覆盖区间；warmup_bars=252 向前取数，保证首个信号日
    可计算 Ref($close, 252)。缺分保持 NaN，禁止填补。
    """
    _assert_mom121_expr()
    base.qb.init_qlib(str(base.QLIB_DATA))
    fetch_start = qb.extend_start(start, MOM121_WARMUP)
    print(
        f"{window_id} load MOM12-1 start={start} end={end} fetch_start={fetch_start} warmup={MOM121_WARMUP}",
        flush=True,
    )
    series = qb.load_momentum_factor(
        MOM121_NAME,
        market="csi300",
        start=start,
        end=end,
        warmup_bars=MOM121_WARMUP,
    )
    wide = qb._to_wide(series)
    wide.index = pd.to_datetime(wide.index).normalize()
    wide.columns = [_lower_code(c) for c in wide.columns]
    meta = {
        "factor": MOM121_NAME,
        "expression": MOM121_EXPR,
        "market": "csi300",
        "start": start,
        "end": end,
        "fetch_start": fetch_start,
        "warmup_bars": MOM121_WARMUP,
        "n_dates": int(len(wide.index)),
        "n_assets": int(len(wide.columns)),
        "silent_fill": False,
    }
    return wide, meta


def _coverage_stats(
    score: pd.DataFrame,
    members: Dict[np.datetime64, set],
    dates: Sequence[pd.Timestamp],
    load_meta: dict,
) -> dict:
    """记录 PIT 成分日 MOM12-1 可算覆盖，不填补。"""
    total = 0
    score_ok = 0
    days_lt_10 = 0
    for ts in dates:
        ts = pd.Timestamp(ts).normalize()
        names = _members_lower(members, ts)
        n_valid = 0
        for code in names:
            total += 1
            value = float("nan")
            if ts in score.index and code in score.columns:
                value = float(score.at[ts, code])
            if np.isfinite(value):
                score_ok += 1
                n_valid += 1
        if n_valid < TOPK:
            days_lt_10 += 1
    return {
        "n_member_days": int(total),
        "score_coverage": (score_ok / total) if total else None,
        "n_dates": int(len(list(dates))),
        "n_dates_valid_lt_10": int(days_lt_10),
        "silent_fill": False,
        "factor": MOM121_NAME,
        "expression": MOM121_EXPR,
        "load": load_meta,
    }


def _b_name_diff(picks: Sequence[dict], orig_picks: Sequence[dict]) -> dict:
    """统计 B 日 Top10 相对原 VWAP_MOM 名单的差异；A 日不计入。"""
    orig_by_sig = {str(p["signal_date"]): p for p in orig_picks}
    diffs = []
    n_b = 0
    n_diff = 0
    for pick in picks:
        if str(pick.get("selected_strategy")) != "B":
            continue
        n_b += 1
        signal_s = str(pick["signal_date"])
        orig = orig_by_sig.get(signal_s) or {}
        new_names = [str(c).strip().lower() for c in (pick.get("top10") or [])]
        old_names = [str(c).strip().lower() for c in (orig.get("top10") or [])]
        if new_names != old_names:
            n_diff += 1
            diffs.append(
                {
                    "signal_date": signal_s,
                    "new_top10": new_names,
                    "original_top10": old_names,
                    "n_overlap": int(len(set(new_names) & set(old_names))),
                }
            )
    return {
        "b_periods": int(n_b),
        "b_day_name_diff_count": int(n_diff),
        "b_day_name_diffs": diffs,
    }


def _build_plans_replace_b(
    window_id: str,
    decisions: Sequence[dict],
    orig_picks: Sequence[dict],
    days: Sequence[pd.Timestamp],
    members: Dict[np.datetime64, set],
    score: pd.DataFrame,
    ep_w: pd.DataFrame,
    pit: pd.DataFrame,
    not_susp: pd.DataFrame,
    ep_top_fn,
) -> Tuple[Dict[pd.Timestamp, List[Tuple[str, float]]], List[dict], dict]:
    """A 日沿用 EP Top10 并核对原名单；B 日按 MOM12-1 重选。不足 10 个有限分数硬失败。"""
    date_map = {str(ts.date()): ts for ts in days}
    orig_by_sig = {str(p["signal_date"]): p for p in orig_picks}
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    picks: List[dict] = []
    a_mismatch = []
    b_short = []
    for dec in decisions:
        signal_s = str(dec["signal_date"])
        exec_s = str(dec["exec_date"])
        signal = date_map[signal_s]
        exec_day = date_map[exec_s]
        orig = orig_by_sig.get(signal_s)
        if orig is None:
            raise RuntimeError(f"{window_id} 原包缺少信号日 {signal_s}")
        if str(orig.get("selected_strategy")) != str(dec["selected_strategy"]):
            raise RuntimeError(f"{window_id} {signal_s} 原 picks 与决策子策略不一致")
        if dec["selected_strategy"] == "A":
            top = ep_top_fn(ep_w, pit, not_susp, signal)
            names = [code for code, _v in top]
            orig_names = [str(c).strip().lower() for c in (orig.get("top10") or [])]
            if names != orig_names:
                a_mismatch.append(
                    {"signal_date": signal_s, "rebuilt": names, "original": orig_names}
                )
        else:
            if signal not in score.index:
                raise RuntimeError(f"{window_id} MOM12-1 在 {signal_s} 没有分数截面")
            names_u = _members_lower(members, signal)
            n_finite = _n_finite_scores(score.loc[signal], names_u)
            if n_finite < TOPK:
                b_short.append({"signal_date": signal_s, "n_valid": n_finite})
                raise RuntimeError(
                    f"{window_id} B 日 {signal_s} CSI300 PIT 有限 MOM12-1 分数不足 {TOPK}，实际 {n_finite}"
                )
            top = _top_from_score(score.loc[signal], names_u, TOPK)
            if len(top) < TOPK:
                b_short.append({"signal_date": signal_s, "n_valid": len(top)})
                raise RuntimeError(
                    f"{window_id} B 日 {signal_s} MOM12-1 有效 Top{TOPK} 不足，实际 {len(top)}"
                )
        plans[exec_day] = top
        picks.append(
            {
                "signal_date": signal_s,
                "exec_date": exec_s,
                "selected_strategy": dec["selected_strategy"],
                "top10": [code for code, _v in top],
            }
        )
    b_diff = _b_name_diff(picks, orig_picks)
    audit = {
        "a_name_mismatch_count": int(len(a_mismatch)),
        "a_name_mismatches": a_mismatch,
        "b_short_count": int(len(b_short)),
        "a_names_match": len(a_mismatch) == 0,
        "b_day_name_diff_count": b_diff["b_day_name_diff_count"],
        "b_periods": b_diff["b_periods"],
        "b_day_name_diffs": b_diff["b_day_name_diffs"],
    }
    if a_mismatch:
        raise RuntimeError(f"{window_id} A 日名单与原包不一致，共 {len(a_mismatch)} 期")
    return plans, picks, audit


def _active_factor_frame(
    score_b: pd.DataFrame,
    ep_scores: pd.DataFrame,
    decisions: Sequence[dict],
    days: Sequence[pd.Timestamp],
) -> pd.DataFrame:
    """信号日写入当期子策略分数，供账本按低分先卖。"""
    cols = sorted(set(score_b.columns.str.lower()) | set(ep_scores.columns.str.lower()))
    score = pd.DataFrame(np.nan, index=score_b.index.union(ep_scores.index), columns=cols, dtype=float)
    date_map = {str(ts.date()): ts for ts in days}
    b_l = score_b.copy()
    b_l.columns = [str(c).strip().lower() for c in b_l.columns]
    ep_l = ep_scores.copy()
    ep_l.columns = [str(c).strip().lower() for c in ep_l.columns]
    for dec in decisions:
        ts = date_map.get(str(dec["signal_date"]))
        if ts is None:
            continue
        src = ep_l if dec["selected_strategy"] == "A" else b_l
        if ts not in src.index:
            continue
        for code, value in src.loc[ts].items():
            key = str(code).strip().lower()
            if key in score.columns and np.isfinite(value):
                score.at[ts, key] = float(value)
    return score


def _prepare_oos() -> dict:
    """OOS 窗：复用原加载与 EP 面板；网格取原包决策日志。B 分数改 MOM12-1。"""
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    oos_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_LOAD_START, OOS_END)]
    span = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, "2017-01-03", OOS_END)]
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    _f_a_unused, f_b, adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = oos_engine._load(
        symbols
    )
    _lower_frames(f_b, adj, raw_open, raw_close, close_w, vwap_w)
    bench_full.index = pd.to_datetime(bench_full.index).normalize()
    orig_dec, orig_picks = _orig_files("W_2023_2026")
    rebuilt = oos_engine._decide_regimes(bench_full, full_cal, oos_days)
    _assert_decisions_match("W_2023_2026", rebuilt, orig_dec)
    decisions = orig_dec
    print("W_2023_2026 build MOM12-1 panel", flush=True)
    score, load_meta = _load_mom121_panel("W_2023_2026", OOS_START, OOS_END)
    ep_w, pit, not_susp = ep_oos._build_ep_panel(OOS_END)
    plans, picks, audit = _build_plans_replace_b(
        "W_2023_2026",
        decisions,
        orig_picks,
        oos_days,
        members,
        score,
        ep_w,
        pit,
        not_susp,
        ep_oos._ep_top,
    )
    ep_scores = ep_oos._ep_score_frame(ep_w, pit, not_susp, decisions)
    active_factor = _active_factor_frame(score, ep_scores, decisions, oos_days)
    bench = bench_full.reindex(oos_days)
    bench.index = pd.to_datetime(bench.index).normalize()
    return {
        "window_id": "W_2023_2026",
        "window_start": OOS_START,
        "window_end": OOS_END,
        "days": oos_days,
        "bench": bench,
        "raw_open": raw_open,
        "raw_close": raw_close,
        "decisions": decisions,
        "plans": plans,
        "picks": picks,
        "active_factor": active_factor,
        "run_book": oos_engine._run_book,
        "yearly_fn": oos_engine._yearly_excess,
        "period_fn": oos_engine._period_perf,
        "excess_fn": oos_engine._excess,
        "s17_fn": oos_engine._s17_ok,
        "bad_lines": bad_lines,
        "audit": audit,
        "coverage": _coverage_stats(score, members, oos_days, load_meta),
        "orig_picks": orig_picks,
    }


def _prepare_2007() -> dict:
    """2007-2016 窗：恢复 hist 引擎结束日后再加载。B 分数改 MOM12-1。"""
    _restore_hist_engine(HIST2007_END)
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    hist_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, HIST2007_START, HIST2007_END)]
    full_cal = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, HIST_LOAD_START, HIST2007_END)]
    warm_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, ep_2007.LOAD_START, "2006-12-29")]
    span = warm_days + hist_days
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    _f_a_unused, f_b, adj, raw_open, raw_close, _volume, close_w, vwap_w, bench_full = hist_engine._load(
        symbols
    )
    _lower_frames(f_b, adj, raw_open, raw_close, close_w, vwap_w)
    bench_full.index = pd.to_datetime(bench_full.index).normalize()
    orig_dec, orig_picks = _orig_files("W_2007_2016")
    rebuilt = hist_engine._decide_regimes(bench_full, full_cal, hist_days)
    _assert_decisions_match("W_2007_2016", rebuilt, orig_dec)
    decisions = orig_dec
    print("W_2007_2016 build MOM12-1 panel", flush=True)
    score, load_meta = _load_mom121_panel("W_2007_2016", HIST2007_START, HIST2007_END)
    ep_w, pit, not_susp = ep_2007._build_ep_panel(HIST2007_START, HIST2007_END)
    plans, picks, audit = _build_plans_replace_b(
        "W_2007_2016",
        decisions,
        orig_picks,
        hist_days,
        members,
        score,
        ep_w,
        pit,
        not_susp,
        ep_2007._ep_top,
    )
    ep_scores = ep_2007._ep_score_frame(ep_w, pit, not_susp, decisions)
    active_factor = _active_factor_frame(score, ep_scores, decisions, hist_days)
    bench = bench_full.reindex(hist_days)
    bench.index = pd.to_datetime(bench.index).normalize()
    return {
        "window_id": "W_2007_2016",
        "window_start": HIST2007_START,
        "window_end": HIST2007_END,
        "days": hist_days,
        "bench": bench,
        "raw_open": raw_open,
        "raw_close": raw_close,
        "decisions": decisions,
        "plans": plans,
        "picks": picks,
        "active_factor": active_factor,
        "run_book": ep_2006._run_book,
        "yearly_fn": hist_engine._yearly_excess,
        "period_fn": hist_engine._period_perf,
        "excess_fn": hist_engine._excess,
        "s17_fn": oos_engine._s17_ok,
        "bad_lines": bad_lines,
        "audit": audit,
        "coverage": _coverage_stats(score, members, hist_days, load_meta),
        "orig_picks": orig_picks,
    }


def _prepare_2006() -> dict:
    """2006-2026 窗：hist 引擎结束日改回长窗末日。B 分数改 MOM12-1。"""
    _restore_hist_engine(HIST2006_END)
    prepared = ep_2006.prepare_hist_inputs()
    orig_dec, orig_picks = _orig_files("W_2006_2026")
    rebuilt = list(prepared["decisions"])
    _assert_decisions_match("W_2006_2026", rebuilt, orig_dec)
    decisions = orig_dec
    print("W_2006_2026 build MOM12-1 panel", flush=True)
    # 首信号日 2006-03-14 需要 Ref($close,252)；load_momentum_factor 自带 252 日预热。
    score, load_meta = _load_mom121_panel("W_2006_2026", HIST2006_START, HIST2006_END)
    plans, picks, audit = _build_plans_replace_b(
        "W_2006_2026",
        decisions,
        orig_picks,
        prepared["hist_days"],
        prepared["members"],
        score,
        prepared["ep_w"],
        prepared["pit"],
        prepared["not_susp"],
        ep_2006._ep_top,
    )
    ep_scores = ep_2006._ep_score_frame(
        prepared["ep_w"], prepared["pit"], prepared["not_susp"], decisions
    )
    active_factor = _active_factor_frame(score, ep_scores, decisions, prepared["hist_days"])
    return {
        "window_id": "W_2006_2026",
        "window_start": HIST2006_START,
        "window_end": HIST2006_END,
        "days": prepared["hist_days"],
        "bench": prepared["bench_hist"],
        "raw_open": prepared["raw_open"],
        "raw_close": prepared["raw_close"],
        "decisions": decisions,
        "plans": plans,
        "picks": picks,
        "active_factor": active_factor,
        "run_book": ep_2006._run_book,
        "yearly_fn": ep_2006._yearly_excess,
        "period_fn": hist_engine._period_perf,
        "excess_fn": hist_engine._excess,
        "s17_fn": oos_engine._s17_ok,
        "bad_lines": prepared["bad_lines"],
        "audit": audit,
        "coverage": _coverage_stats(score, prepared["members"], prepared["hist_days"], load_meta),
        "orig_picks": orig_picks,
        "calendar_np": prepared["calendar_np"],
    }


def _switch_calendar_match(decisions: Sequence[dict], orig_picks: Sequence[dict]) -> bool:
    """切换日历：原 picks 的 selected_strategy 序列必须一致。"""
    if len(decisions) != len(orig_picks):
        return False
    for dec, pick in zip(decisions, orig_picks):
        if str(dec["signal_date"]) != str(pick["signal_date"]):
            return False
        if str(dec["exec_date"]) != str(pick["exec_date"]):
            return False
        if str(dec["selected_strategy"]) != str(pick["selected_strategy"]):
            return False
    return True


def _run_window(prepared: dict, forward_ok: bool) -> dict:
    """跑一个窗口的两档资金并落盘。"""
    window_id = prepared["window_id"]
    out = OUT_ROOT / window_id
    out.mkdir(parents=True, exist_ok=True)
    days = prepared["days"]
    bench = prepared["bench"]
    decisions = prepared["decisions"]
    plans = prepared["plans"]
    switch_dates = _switch_dates(decisions)
    a_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "A"))
    b_periods = int(sum(1 for d in decisions if d["selected_strategy"] == "B"))
    if a_periods + b_periods != len(decisions):
        raise RuntimeError(f"{window_id} a_periods+b_periods != n_decisions")
    if len(plans) != len(decisions):
        raise RuntimeError(f"{window_id} 计划数与决策数不一致")
    if str(days[0].date()) != prepared["window_start"] or str(days[-1].date()) != prepared["window_end"]:
        raise RuntimeError(
            f"{window_id} 窗口首末日不符: {days[0].date()}~{days[-1].date()} "
            f"期望 {prepared['window_start']}~{prepared['window_end']}"
        )
    if window_id == "W_2006_2026":
        grid_ok, grid_info = ep_2006._grid_aligned(prepared["calendar_np"], days, decisions)
        if not grid_ok:
            raise RuntimeError(f"2006 窗 21 日网格未对齐: {grid_info}")

    calendar_ok = _switch_calendar_match(decisions, prepared["orig_picks"])
    b0 = float(bench.iloc[0]) if len(bench) else float("nan")
    b1 = float(bench.iloc[-1]) if len(bench) else float("nan")
    bench_rets = bench.pct_change()
    benchmark_missing = int((~np.isfinite(bench.to_numpy(dtype=float))).sum())
    baseline = BASELINE[window_id]
    summaries = {}
    all_trades: List[dict] = []
    period_stats = None
    yearly_payload: Dict[str, object] = {}
    execution = {
        "lot_violations": 0,
        "fee_missing_count": 0,
        "negative_cash_days": 0,
        "non_t1_open_trades": 0,
        "target_untradable_count": 0,
        "target_total_count": 0,
        "benchmark_missing_days": benchmark_missing,
    }
    books_by_cap = {}

    for capital in CAPITALS:
        label = "100k" if capital == 100_000 else "200k"
        print(f"{window_id} run book {label}", flush=True)
        stats = prepared["run_book"](
            capital,
            days,
            plans,
            prepared["active_factor"],
            prepared["raw_open"],
            prepared["raw_close"],
            record_books=True,
        )
        books_by_cap[label] = stats
        n_ret = int(stats["n_daily_returns"])
        index_ann = (
            (b1 / b0) ** (252.0 / n_ret) - 1.0
            if n_ret and b0 > 0 and np.isfinite(b0) and np.isfinite(b1)
            else float("nan")
        )
        port_ann = float(stats["annual_return"])
        extra = prepared["excess_fn"](stats["returns"], bench, port_ann)
        yearly = prepared["yearly_fn"](stats["nav"], bench)
        yearly_payload[f"yearly_net_excess_{label}"] = yearly["yearly_net_excess"]
        yearly_payload[f"yearly_n_days_{label}"] = yearly["yearly_n_days"]
        if period_stats is None:
            period_stats = prepared["period_fn"](decisions, stats["returns"], bench_rets, days)
        annual_net_excess = (
            port_ann - index_ann if np.isfinite(port_ann) and np.isfinite(index_ann) else None
        )
        base_cap = baseline[label]
        summary = {
            "experiment_id": EXPERIMENT_ID,
            "window_id": window_id,
            "window_start": prepared["window_start"],
            "window_end": prepared["window_end"],
            "capital": int(capital),
            "annual_net_excess": annual_net_excess,
            "annual_return": stats["annual_return"],
            "sharpe": stats["sharpe"],
            "account_max_drawdown": stats["account_max_drawdown"],
            "final_asset": stats["final_asset"],
            "index_annual_return": index_ann,
            "information_ratio": extra["information_ratio"],
            "excess_max_drawdown": extra["excess_max_drawdown"],
            "switch_count": int(len(switch_dates)),
            "a_periods": a_periods,
            "b_periods": b_periods,
            "n_rebalance_days": int(stats["n_rebalance_days"]),
            "n_daily_returns": n_ret,
            "A_period_return": period_stats.get("A_period_return"),
            "A_period_excess": period_stats.get("A_period_excess"),
            "B_period_return": period_stats.get("B_period_return"),
            "B_period_excess": period_stats.get("B_period_excess"),
            "yearly_net_excess": yearly["yearly_net_excess"],
            "switch_dates": switch_dates,
            "delta_annual_net_excess": _delta(annual_net_excess, base_cap["annual_net_excess"]),
            "delta_sharpe": _delta(stats["sharpe"], base_cap["sharpe"]),
            "delta_account_max_drawdown": _delta(
                stats["account_max_drawdown"], base_cap["account_max_drawdown"]
            ),
            "lot_violations": stats["lot_violations"],
            "fee_missing_count": stats["fee_missing_count"],
            "negative_cash_days": stats["negative_cash_days"],
            "benchmark_missing_days": benchmark_missing,
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
        }
        summaries[label] = summary
        _write_json(out / f"summary_{label}.json", summary)
        _write_json(
            out / f"portfolio_{label}.json",
            {k: v for k, v in stats.items() if k not in {"returns", "nav", "books"}},
        )
        _write_csv(
            out / f"daily_equity_{label}.csv",
            _equity_rows(stats, bench, days, decisions),
            [
                "date",
                "nav",
                "daily_return",
                "benchmark_close",
                "benchmark_return",
                "active_substrategy",
                "rebalance_flag",
            ],
        )
        trades = _trade_rows(stats.get("books") or [], decisions, prepared["raw_open"])
        for row in trades:
            row["capital"] = int(capital)
        all_trades.extend(trades)
        execution["lot_violations"] += int(stats["lot_violations"])
        execution["fee_missing_count"] += int(stats["fee_missing_count"])
        execution["negative_cash_days"] += int(stats["negative_cash_days"])
        execution["target_untradable_count"] = int(stats["target_untradable_count"])
        execution["target_total_count"] = int(stats["target_total_count"])

    ratio = (
        1.0 - execution["target_untradable_count"] / execution["target_total_count"]
        if execution["target_total_count"]
        else None
    )
    execution["tradable_target_ratio"] = ratio
    _write_csv(
        out / "rebalance_trades.csv",
        all_trades,
        [
            "capital",
            "signal_date",
            "trade_date",
            "assigned_substrategy",
            "code",
            "side",
            "shares",
            "price",
            "fee",
            "reason",
        ],
    )
    _write_json(out / "yearly_excess.json", yearly_payload)
    _write_json(out / "execution_report.json", execution)
    _write_json(
        out / "regime_report.json",
        {
            "experiment_id": EXPERIMENT_ID,
            "switch_count": int(len(switch_dates)),
            "switch_dates": switch_dates,
            "a_periods": a_periods,
            "b_periods": b_periods,
            "n_decisions": int(len(decisions)),
            "regime_decision_log": decisions,
            "A_period_return": None if period_stats is None else period_stats.get("A_period_return"),
            "A_period_excess": None if period_stats is None else period_stats.get("A_period_excess"),
            "B_period_return": None if period_stats is None else period_stats.get("B_period_return"),
            "B_period_excess": None if period_stats is None else period_stats.get("B_period_excess"),
            "regime_rule": "index_mom_63d>0 且 index_vol_63d<index_vol_252d → 下一期B；否则A；窗口缺失→A",
            "a_strategy": "EP_Qlib_Delta",
            "b_strategy": "MOM12-1",
            "b_expression": MOM121_EXPR,
            "switch_calendar_matches_original": calendar_ok,
            "a_names_match_original": bool(prepared["audit"]["a_names_match"]),
            "b_day_name_diff_count": prepared["audit"].get("b_day_name_diff_count"),
        },
    )
    _write_json(out / "signal_picks.json", {"picks": prepared["picks"]})
    _write_json(out / "coverage_report.json", prepared["coverage"])
    _write_json(out / "a_name_audit.json", prepared["audit"])
    return {
        "window_id": window_id,
        "summaries": summaries,
        "yearly": yearly_payload,
        "execution": execution,
        "calendar_ok": calendar_ok,
        "a_names_match": bool(prepared["audit"]["a_names_match"]),
        "a_name_mismatch_count": int(prepared["audit"]["a_name_mismatch_count"]),
        "b_day_name_diff_count": int(prepared["audit"].get("b_day_name_diff_count") or 0),
        "s17": bool(prepared["s17_fn"](decisions)),
        "books": books_by_cap,
        "n_days": int(len(days)),
        "period_stats": period_stats,
    }


def _s_checks_oos(result: dict, forward_ok: bool) -> dict:
    """按原 EPDELTA 机械填写 S1–S18；不授权替换原策略。"""
    s100 = result["summaries"]["100k"]
    s200 = result["summaries"]["200k"]
    y100 = result["yearly"].get("yearly_net_excess_100k") or {}
    y200 = result["yearly"].get("yearly_net_excess_200k") or {}
    n100 = result["yearly"].get("yearly_n_days_100k") or {}
    execution = result["execution"]
    both_reports = (OUT_ROOT / "W_2023_2026" / "portfolio_100k.json").exists() and (
        OUT_ROOT / "W_2023_2026" / "portfolio_200k.json"
    ).exists()
    tradable = execution.get("tradable_target_ratio")
    checks = {
        "S1": s100.get("annual_net_excess") is not None and s100["annual_net_excess"] > 0.10,
        "S2": s200.get("annual_net_excess") is not None and s200["annual_net_excess"] > 0.10,
        "S3": y100.get("2025") is not None and np.isfinite(y100.get("2025")) and y100.get("2025") > 0,
        "S4": y200.get("2025") is not None and np.isfinite(y200.get("2025")) and y200.get("2025") > 0,
        "S5": (s100.get("sharpe") or float("nan")) >= 0.20,
        "S6": (s200.get("sharpe") or float("nan")) >= 0.20,
        "S7": execution["lot_violations"] == 0,
        "S8": execution["fee_missing_count"] == 0,
        "S9": execution["negative_cash_days"] == 0,
        "S10": execution["non_t1_open_trades"] == 0,
        "S11": (tradable is not None) and (1.0 - tradable <= 0.05),
        "S12": execution["benchmark_missing_days"] == 0,
        "S13": int(s100.get("n_rebalance_days") or 0) >= 40,
        "S14": int(s100.get("n_daily_returns") or 0) == 956,
        "S15": int(n100.get("2025") or 0) == 243,
        "S16": bool(both_reports),
        "S17": bool(result["s17"]),
        "S18": bool(forward_ok),
    }
    veto = [k for k, ok in checks.items() if not ok]
    return {
        "checks": {k: bool(v) for k, v in checks.items()},
        "status": "FAIL" if veto else "PASS",
        "veto_reasons": veto,
        "note": "机械填写原 EPDELTA S1–S18；即使全过也不授权替换原策略",
    }


def _delivery_ok(
    results: Sequence[dict],
    forward_ok: bool,
    orig_unchanged: bool,
    regmom25_unchanged: bool,
) -> Tuple[bool, List[str]]:
    """交付门：三窗两档、执行完整性、A 名单/切换日历、Forward、原包与 REGMOM25 未改。"""
    reasons: List[str] = []
    if not forward_ok:
        reasons.append("forward_changed_or_empty")
    if not orig_unchanged:
        reasons.append("original_packages_modified")
    if not regmom25_unchanged:
        reasons.append("regmom25_packages_modified")
    needed = {"W_2023_2026", "W_2007_2016", "W_2006_2026"}
    got = {item["window_id"] for item in results}
    if got != needed:
        reasons.append(f"windows_incomplete:{sorted(got)}")
    for item in results:
        wid = item["window_id"]
        if not item["calendar_ok"]:
            reasons.append(f"{wid}_switch_calendar_mismatch")
        if not item["a_names_match"]:
            reasons.append(f"{wid}_a_names_mismatch")
        exe = item["execution"]
        for key in (
            "lot_violations",
            "fee_missing_count",
            "negative_cash_days",
            "non_t1_open_trades",
            "benchmark_missing_days",
        ):
            if int(exe.get(key) or 0) != 0:
                reasons.append(f"{wid}_{key}={exe.get(key)}")
        for label in ("100k", "200k"):
            if not (OUT_ROOT / wid / f"summary_{label}.json").exists():
                reasons.append(f"{wid}/summary_{label}.json missing")
        for name in (
            "portfolio_100k.json",
            "portfolio_200k.json",
            "daily_equity_100k.csv",
            "daily_equity_200k.csv",
            "rebalance_trades.csv",
            "yearly_excess.json",
            "signal_picks.json",
            "regime_report.json",
            "execution_report.json",
            "a_name_audit.json",
            "coverage_report.json",
        ):
            if not (OUT_ROOT / wid / name).exists():
                reasons.append(f"{wid}/{name} missing")
    return (len(reasons) == 0), reasons


def _read_only_contrast(results: Sequence[dict]) -> dict:
    """只读对照原 EPDELTA 与已完成 REGMOM25 包的 100k 年化净超额；不重跑。"""
    out = {"vs_original_epdelta": {}, "vs_regmom25": {}}
    for item in results:
        wid = item["window_id"]
        s100 = item["summaries"]["100k"]
        out["vs_original_epdelta"][wid] = {
            "annual_net_excess_100k": s100.get("annual_net_excess"),
            "original_annual_net_excess_100k": BASELINE[wid]["100k"]["annual_net_excess"],
            "delta": s100.get("delta_annual_net_excess"),
            "B_period_return": s100.get("B_period_return"),
            "B_period_excess": s100.get("B_period_excess"),
        }
        reg_path = ORIG_ROOT / REGMOM25_PKG / wid / "summary_100k.json"
        if reg_path.exists():
            other = _read_json(reg_path)
            out["vs_regmom25"][wid] = {
                "regmom25_annual_net_excess_100k": other.get("annual_net_excess"),
                "delta_vs_regmom25_100k": _delta(
                    s100.get("annual_net_excess"), other.get("annual_net_excess")
                ),
            }
    return out


def _write_manifest(
    windows: Sequence[str],
    forward_ok: bool,
    orig_fp: dict,
    regmom_fp: dict,
) -> None:
    """记录数据与代码指纹。"""
    calendar_path = base.QLIB_DATA / "calendars" / "day.txt"
    inst_path = base.QLIB_DATA / "instruments" / "csi300.txt"
    code_files = [
        Path(__file__),
        Path(qb.__file__),
        Path(ep_oos.__file__),
        Path(ep_2007.__file__),
        Path(ep_2006.__file__),
        Path(oos_engine.__file__),
        Path(hist_engine.__file__),
    ]
    payload = {
        "experiment_id": EXPERIMENT_ID,
        "windows": list(windows),
        "capitals": [100000, 200000],
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "original_fingerprint_before": orig_fp,
        "regmom25_fingerprint_before": regmom_fp,
        "calendar_sha256": _sha256_file(calendar_path) if calendar_path.exists() else None,
        "csi300_instruments_sha256": _sha256_file(inst_path) if inst_path.exists() else None,
        "code_sha256": {p.name: _sha256_file(p) for p in code_files if p.exists()},
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "b_strategy": "MOM12-1",
        "b_expression": MOM121_EXPR,
        "a_strategy": "EP_Qlib_Delta",
    }
    _write_json(OUT_ROOT / "run_manifest.json", payload)


def _write_report(results: Sequence[dict], gate: dict) -> None:
    """内部报告：数字与冻结规格。HIST PASS 只表示交付合规。"""
    lines = [
        f"# {EXPERIMENT_ID}",
        "",
        "## 冻结规格",
        "- 唯一变更：B 从 VWAP_MOM 换成 MOM12-1 Top10",
        f"- MOM12-1 = `{MOM121_EXPR}`（协议 BASELINE_V1）",
        "- A=EP_Qlib_Delta；Regime 仍为 mom63>0 且 vol63<vol252 → B，否则 A",
        "- 调仓日复用原包 regime_decision_log；A 名单必须与原包一致",
        "- CSI300 PIT；T Close / T+1 Open；Top10 EW；21 日；COST_V1；100k/200k",
        "- Paper=NO；Live=NO",
        f"- Forward 未改: {gate.get('forward_unchanged')}",
        f"- 原 EPDELTA 包未改: {gate.get('original_packages_unchanged')}",
        f"- REGMOM25 包未改: {gate.get('regmom25_packages_unchanged')}",
        "",
        "## 交付 Gate",
        f"- status: {gate.get('status')}",
        f"- veto_reasons: {gate.get('veto_reasons')}",
        "",
        "## OOS 机械 S1–S18（不授权替换原策略）",
        f"- s_status: {(gate.get('oos_s1_s18') or {}).get('status')}",
        f"- checks: {json.dumps((gate.get('oos_s1_s18') or {}).get('checks'), ensure_ascii=False)}",
        "- 本包是替换 B 的试验，即使 S1–S18 全过也不授权替换原 EPDELTA，也不进入 Paper/Live",
        "",
        "## HIST 窗声明",
        "- W_2007_2016 / W_2006_2026 的 PASS 只表示交付合规，不是 OOS 资格重判",
        "",
        "## 结果",
    ]
    contrast = gate.get("read_only_contrast") or {}
    for item in results:
        lines.append(f"### {item['window_id']}")
        for label, summary in item["summaries"].items():
            lines.append(
                f"- {label}: annual_net_excess={summary['annual_net_excess']}, "
                f"sharpe={summary['sharpe']}, mdd={summary['account_max_drawdown']}, "
                f"switch_count={summary['switch_count']}, a_periods={summary['a_periods']}, "
                f"b_periods={summary['b_periods']}, "
                f"delta_vs_original={summary['delta_annual_net_excess']}"
            )
        lines.append(
            f"- A mismatch count={item.get('a_name_mismatch_count')}; "
            f"B-day name diff vs original={item.get('b_day_name_diff_count')}"
        )
        s100 = item["summaries"]["100k"]
        lines.append(
            f"- B_period_return={s100.get('B_period_return')}, "
            f"B_period_excess={s100.get('B_period_excess')}"
        )
        reg = (contrast.get("vs_regmom25") or {}).get(item["window_id"]) or {}
        if reg:
            lines.append(
                f"- 只读对照 REGMOM25 100k annual_net_excess="
                f"{reg.get('regmom25_annual_net_excess_100k')}, "
                f"delta={reg.get('delta_vs_regmom25_100k')}"
            )
        lines.append("")
    (OUT_ROOT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    """按冻结计划跑三组窗口。"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--window",
        choices=["W_2023_2026", "W_2007_2016", "W_2006_2026", "ALL"],
        default="ALL",
    )
    args = parser.parse_args()
    if not (OUT_ROOT / "FROZEN_SPEC.md").exists():
        raise RuntimeError("必须先写 FROZEN_SPEC.md 再跑回测")
    before = base.snapshot_forward()
    orig_before = _orig_fingerprint()
    reg_before = _regmom25_fingerprint()
    loaders = {
        "W_2023_2026": _prepare_oos,
        "W_2007_2016": _prepare_2007,
        "W_2006_2026": _prepare_2006,
    }
    selected = list(loaders) if args.window == "ALL" else [args.window]
    results = []
    for window_id in selected:
        print(f"prepare {window_id}", flush=True)
        prepared = loaders[window_id]()
        after_mid = base.snapshot_forward()
        forward_ok = before == after_mid and bool(before)
        results.append(_run_window(prepared, forward_ok))
    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    orig_after = _orig_fingerprint()
    orig_unchanged = orig_before == orig_after and all(
        v.get("exists") for v in orig_before.values()
    )
    reg_after = _regmom25_fingerprint()
    regmom25_unchanged = reg_before == reg_after and all(
        v.get("exists") for v in reg_before.values()
    )
    delivery, reasons = _delivery_ok(results, forward_ok, orig_unchanged, regmom25_unchanged)
    oos_item = next((r for r in results if r["window_id"] == "W_2023_2026"), None)
    oos_s = _s_checks_oos(oos_item, forward_ok) if oos_item else None
    contrast = _read_only_contrast(results)
    gate = {
        "gate": EXPERIMENT_ID,
        "status": "PASS" if delivery else "FAIL",
        "veto_reasons": reasons,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "original_packages_unchanged": orig_unchanged,
        "regmom25_packages_unchanged": regmom25_unchanged,
        "windows": selected,
        "oos_s1_s18": oos_s,
        "does_not_authorize_replacement": True,
        "hist_pass_means_delivery_only": True,
        "a_name_mismatch_counts": {
            item["window_id"]: item["a_name_mismatch_count"] for item in results
        },
        "b_day_name_diff_counts": {
            item["window_id"]: item["b_day_name_diff_count"] for item in results
        },
        "read_only_contrast": contrast,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }
    _write_manifest(selected, forward_ok, orig_before, reg_before)
    _write_json(OUT_ROOT / "gate.json", gate)
    _write_report(results, gate)
    print(f"wrote {OUT_ROOT} gate={gate['status']} forward_unchanged={forward_ok}", flush=True)


if __name__ == "__main__":
    main()
