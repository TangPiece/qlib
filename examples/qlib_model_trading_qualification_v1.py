#!/usr/bin/env python3
"""Qlib_Model_Trading_Qualification_v1

冻结实验 ALSTM_alpha158_20w_10n1_20261123 的 pred 交易资格审计：
不重训、不搜参；协议 Top10 EW / 21D / T+1 Open / COST_V1 / 100k+200k。
产物写在 qlib/examples/factor_lab_output/（不写 alphalens）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import sys
import warnings
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import yaml

# --- 路径：本脚本在 qlib/examples；协议账本在 alphalens/examples ---
_QLIB_EXAMPLES = Path(__file__).resolve().parent
_QLIB_ROOT = _QLIB_EXAMPLES.parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (_ALPHALENS_EXAMPLES, str(_QLIB_ROOT)):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import qlib_bridge as qb  # noqa: E402
import momentum_trading_qc_v1 as mt  # noqa: E402
import momentum_trading_qc_v1_2 as mt2  # noqa: E402
from factor_lab.metrics_neutral import build_industry_panel  # noqa: E402
from portfolio_share_ledger import (  # noqa: E402
    LOT_SIZE,
    mark_equity,
    rebalance_day_ledger,
)

PACKAGE = "Qlib_Model_Trading_Qualification_v1"
EXPERIMENT = "ALSTM_alpha158_20w_10n1_20261123"
EXP_ID = "375100760174924813"
RUN_ID = "52cd221f9890451fb8ab427fefac64a6"
PRED_CUTOFF = "2026-11-11"
INDEX_CODE = "SH000300"
CAPITALS = (100_000.0, 200_000.0)
HORIZONS = (1, 5, 10, 21, 42, 63)
PERSIST_H = (10, 21, 42)
PRIMARY_H = 21
FEATURE_COLS_20 = [
    "RESI5",
    "WVMA5",
    "RSQR5",
    "KLEN",
    "RSQR10",
    "CORR5",
    "CORD5",
    "CORR10",
    "ROC60",
    "RESI10",
    "VSTD5",
    "RSQR60",
    "CORR60",
    "WVMA60",
    "STD5",
    "RSQR20",
    "CORD60",
    "CORD10",
    "CORR20",
    "KLOW",
]

RECORDER_DIR = _QLIB_ROOT / "mlruns" / EXP_ID / RUN_ID
PRED_PATH = RECORDER_DIR / "artifacts" / "pred.pkl"
LABEL_PATH = RECORDER_DIR / "artifacts" / "label.pkl"
YAML_PATH = (
    _QLIB_EXAMPLES / "benchmarks" / "ALSTM" / "workflow_config_alstm_Alpha158_20w_10n1.yaml"
)
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
OUT_ROOT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE


def parse_args() -> argparse.Namespace:
    """命令行。"""
    p = argparse.ArgumentParser(description=PACKAGE)
    p.add_argument("--out_dir", default=str(OUT_ROOT))
    p.add_argument("--market", default=mt.MARKET)
    return p.parse_args()


def _write_json(path: Path, obj: Any) -> None:
    """写 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )


def _fmt(v: Any, nd: int = 4) -> str:
    """数值格式化。"""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v) if v is not None else ""
    if not np.isfinite(x):
        return "nan"
    return ("%." + str(nd) + "f") % x


def _file_sha256(path: Path) -> Optional[str]:
    """文件 sha256；缺失返回 None。"""
    if not path.exists() or not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward(root: Path) -> Dict[str, Any]:
    """Forward 关键文件指纹（只读）。"""
    keys = [
        "forward_gate.json",
        "REPORT.md",
        "forward_signal_log.csv",
        "forward_execution_log.csv",
        "forward_reconciliation.csv",
    ]
    files: Dict[str, Any] = {}
    for rel in keys:
        p = root / rel
        files[rel] = {
            "exists": p.exists(),
            "mtime": p.stat().st_mtime if p.exists() else None,
            "sha256": _file_sha256(p),
            "size": p.stat().st_size if p.exists() else None,
        }
    return {
        "root": str(root),
        "files": files,
        "status": "OK" if root.exists() else "MISSING_ROOT",
    }


def assert_forward_untouched(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    """对比前后指纹，确认未改 Forward。"""
    changed: List[str] = []
    for rel, meta_b in before.get("files", {}).items():
        meta_a = after.get("files", {}).get(rel, {})
        if meta_b.get("sha256") != meta_a.get("sha256") or meta_b.get("mtime") != meta_a.get(
            "mtime"
        ):
            changed.append(rel)
    return {
        "forward_untouched": len(changed) == 0,
        "changed_files": changed,
        "before": before,
        "after": after,
    }


def load_and_freeze_pred(pred_path: Path, cutoff: str) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """加载 pred.pkl 并截断到 cutoff（含当日）。"""
    raw = pd.read_pickle(pred_path)
    if isinstance(raw, pd.Series):
        raw = raw.to_frame("score")
    if "score" not in raw.columns:
        raw = raw.rename(columns={raw.columns[0]: "score"})
    idx = raw.index
    if not isinstance(idx, pd.MultiIndex):
        raise RuntimeError("pred index must be MultiIndex (datetime, instrument)")
    dates = pd.to_datetime(idx.get_level_values(0))
    cut = pd.Timestamp(cutoff)
    mask = dates <= cut
    frozen = raw.loc[mask].copy()
    # 标准化 MultiIndex，避免 live 扩展后的 dtype/名称不一致
    frozen.index = pd.MultiIndex.from_arrays(
        [
            pd.to_datetime(frozen.index.get_level_values(0)),
            frozen.index.get_level_values(1).astype(str),
        ],
        names=["datetime", "instrument"],
    )
    meta = {
        "pred_path": str(pred_path),
        "raw_n_rows": int(len(raw)),
        "frozen_n_rows": int(len(frozen)),
        "raw_date_min": str(pd.to_datetime(raw.index.get_level_values(0).min()).date()),
        "raw_date_max": str(pd.to_datetime(raw.index.get_level_values(0).max()).date()),
        "frozen_date_min": str(pd.to_datetime(frozen.index.get_level_values(0).min()).date()),
        "frozen_date_max": str(pd.to_datetime(frozen.index.get_level_values(0).max()).date()),
        "cutoff": cutoff,
        "n_truncated_live_rows": int((~mask).sum()),
    }
    return frozen, meta


def pred_to_wide(pred: pd.DataFrame) -> pd.DataFrame:
    """(datetime, instrument) score → 宽表。"""
    s = pred["score"]
    wide = s.unstack("instrument")
    wide.index = pd.to_datetime(wide.index)
    return wide.sort_index()


def select_score_top10(
    score_row: pd.Series,
    pit_row: pd.Series,
    not_suspended: pd.Series,
) -> pd.Series:
    """截面分数降序 Top10，目标权重各 10%。"""
    names = mt.eligible_universe(score_row, pit_row, not_suspended)
    if len(names) == 0:
        return pd.Series(dtype=float)
    scores = score_row.reindex(names).astype(float)
    n = min(mt.TOP_K, int(len(scores)))
    picked = scores.nlargest(n)
    return pd.Series(mt.TARGET_W, index=picked.index, dtype=float)


def daily_ic_series(
    score_wide: pd.DataFrame,
    ret_wide: pd.DataFrame,
    *,
    method: str = "pearson",
) -> pd.Series:
    """日度截面 IC。"""
    dates = score_wide.index.intersection(ret_wide.index)
    out: Dict[pd.Timestamp, float] = {}
    for dt in dates:
        a = score_wide.loc[dt]
        b = ret_wide.loc[dt]
        tmp = pd.DataFrame({"s": a, "r": b}).replace([np.inf, -np.inf], np.nan).dropna()
        if len(tmp) < 30:
            continue
        out[pd.Timestamp(dt)] = float(tmp["s"].corr(tmp["r"], method=method))
    return pd.Series(out, dtype=float).sort_index()


def ic_block(series: pd.Series) -> Dict[str, Any]:
    """IC 序列摘要。"""
    s = series.dropna().astype(float)
    n = int(len(s))
    mean = float(s.mean()) if n else float("nan")
    std = float(s.std(ddof=1)) if n > 1 else float("nan")
    return {
        "n": n,
        "ic_mean": mean,
        "icir": (mean / std) if std and std > 0 else float("nan"),
        "hit_rate": float((s > 0).mean()) if n else float("nan"),
    }


def slice_series(s: pd.Series, start: str, end: str) -> pd.Series:
    """按日期切片。"""
    lo, hi = pd.Timestamp(start), pd.Timestamp(end)
    return s[(s.index >= lo) & (s.index <= hi)]


def forward_return_wide(close: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """H 日前瞻收益 close[t+H]/close[t]-1。"""
    return close.shift(-horizon) / close - 1.0


def label_to_wide(label_path: Path) -> pd.DataFrame:
    """label.pkl → 宽表。"""
    lab = pd.read_pickle(label_path)
    if isinstance(lab, pd.Series):
        lab = lab.to_frame("label")
    col = lab.columns[0]
    wide = lab[col].unstack("instrument")
    wide.index = pd.to_datetime(wide.index)
    return wide.sort_index()


def replay_topk_equity(
    *,
    tag: str,
    start: str,
    end: str,
    close_raw: pd.DataFrame,
    open_raw: pd.DataFrame,
    pit: pd.DataFrame,
    score_wide: pd.DataFrame,
    can_buy: pd.DataFrame,
    can_sell: pd.DataFrame,
    not_susp: pd.DataFrame,
    capital: float,
) -> Tuple[pd.DataFrame, Dict[str, Any], Dict[pd.Timestamp, List[str]]]:
    """COST_V1 Top10 差额换仓；返回日账、摘要、信号日持仓列表。"""
    start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end)
    dates = close_raw.index.intersection(pit.index)
    dates = dates[(dates >= start_ts) & (dates <= end_ts)].sort_values()
    date_list = list(dates)
    holds: Dict[pd.Timestamp, List[str]] = {}
    if len(date_list) < mt.REBALANCE_BARS + 2:
        return pd.DataFrame(), {"window": tag, "n_days": 0, "capital": capital}, holds

    # 信号相位：从全局日历 2017-01-03 起每 21 日，再截到本窗
    full_cal = close_raw.index.intersection(pit.index)
    full_cal = full_cal[full_cal >= pd.Timestamp(mt.IS_START)].sort_values()
    global_signals = list(full_cal[:: mt.REBALANCE_BARS])
    signal_dates = [d for d in global_signals if start_ts <= d <= end_ts]

    pos = {dt: i for i, dt in enumerate(date_list)}
    trade_plan: Dict[pd.Timestamp, pd.Timestamp] = {}
    for sig in signal_dates:
        if sig not in pos:
            continue
        i = pos[sig]
        if i + 1 >= len(date_list):
            continue
        trade_plan[date_list[i + 1]] = sig

    target_by_signal: Dict[pd.Timestamp, pd.Series] = {}
    for sig in signal_dates:
        sc = score_wide.loc[sig] if sig in score_wide.index else pd.Series(dtype=float)
        pit_row = pit.loc[sig] if sig in pit.index else pd.Series(dtype=bool)
        ns = (
            not_susp.loc[sig]
            if sig in not_susp.index
            else pd.Series(True, index=pit_row.index)
        )
        tgt = select_score_top10(sc, pit_row, ns)
        target_by_signal[sig] = tgt
        holds[pd.Timestamp(sig)] = [str(x) for x in tgt.index.tolist()]

    cash = float(capital)
    shares: Dict[str, int] = {}
    prev_equity = float(capital)
    daily_rows: List[Dict[str, Any]] = []
    lot_floor_n = 0
    skip_buy_n = 0

    for dt in date_list:
        px_close = close_raw.loc[dt]
        px_open = open_raw.loc[dt] if dt in open_raw.index else px_close
        close_map = mt2.series_to_dict(px_close)
        day_buy = 0.0
        day_sell = 0.0
        day_comm = 0.0
        day_stamp = 0.0
        is_rebal = dt in trade_plan
        total_cost = 0.0

        if is_rebal:
            sig = trade_plan[dt]
            tgt_w = target_by_signal.get(sig, pd.Series(dtype=float))
            if sig in close_raw.index:
                eq_sig, _ = mark_equity(cash, shares, mt2.series_to_dict(close_raw.loc[sig]))
            else:
                eq_sig, _ = mark_equity(cash, shares, close_map)
            open_map = mt2.series_to_dict(px_open)
            cb = mt2.bool_series_to_dict(
                can_buy.loc[dt] if dt in can_buy.index else pd.Series(dtype=bool)
            )
            cs = mt2.bool_series_to_dict(
                can_sell.loc[dt] if dt in can_sell.index else pd.Series(dtype=bool)
            )
            tw = {str(k): float(v) for k, v in tgt_w.items()}
            rows, day, cash, shares = rebalance_day_ledger(
                rebalance_id="ALSTM_%s_%s" % (tag, dt.strftime("%Y%m%d")),
                equity=float(eq_sig),
                cash=cash,
                shares=shares,
                target_weights=tw,
                raw_open=open_map,
                dt=dt,
                lot_size=LOT_SIZE,
                can_buy=cb,
                can_sell=cs,
                apply_cost=True,
            )
            for r in rows:
                reason = str(r.get("reason", "") or r.get("lot_reason", "") or "")
                if "lot_floor" in reason:
                    lot_floor_n += 1
                if r.get("side") == "buy" and int(r.get("shares", 0) or 0) == 0:
                    skip_buy_n += 1
            day_buy = float(day.get("buy_value", 0))
            day_sell = float(day.get("sell_value", 0))
            day_comm = float(day.get("buy_cost", 0))
            day_stamp = float(day.get("sell_cost", 0))
            total_cost = day_comm + day_stamp

        equity, invested = mark_equity(cash, shares, close_map)
        day_ret = equity / prev_equity - 1.0 if prev_equity > 0 else 0.0
        prev_equity = equity
        turnover = 0.5 * (day_buy + day_sell) / equity if equity > 0 and is_rebal else 0.0
        daily_rows.append(
            {
                "date": dt,
                "window": tag,
                "capital": capital,
                "ret": day_ret,
                "equity": equity,
                "cash": cash,
                "invested": invested,
                "util": invested / equity if equity > 0 else 0.0,
                "n_holdings": int(sum(1 for v in shares.values() if v > 0)),
                "is_rebalance": bool(is_rebal),
                "turnover": turnover,
                "total_cost": total_cost if is_rebal else 0.0,
                "holdings": ",".join(sorted(k for k, v in shares.items() if v > 0)),
            }
        )

    daily = pd.DataFrame(daily_rows)
    rets = daily.set_index("date")["ret"]
    equity = daily.set_index("date")["equity"]
    met = mt2.perf_from_rets(rets, equity, capital)
    met.update(
        {
            "window": tag,
            "capital": capital,
            "construction": "Top10_EW_COST_V1_lot_T1Open_21D",
            "mean_util": float(daily["util"].mean()) if len(daily) else float("nan"),
            "total_cost": float(daily["total_cost"].sum()) if len(daily) else 0.0,
            "n_rebalances": int(daily["is_rebalance"].sum()) if len(daily) else 0,
            "n_signal_dates": int(len(signal_dates)),
            "lot_floor_events": int(lot_floor_n),
            "skip_buy_events": int(skip_buy_n),
        }
    )
    return daily, met, holds


def attach_excess(daily: pd.DataFrame, bench_ret: pd.Series) -> pd.DataFrame:
    """附加基准收益与超额。"""
    d = daily.copy()
    if d.empty:
        return d
    b = bench_ret.reindex(pd.to_datetime(d["date"])).astype(float)
    d["bench_ret"] = b.values
    d["excess_ret"] = d["ret"].astype(float) - d["bench_ret"].fillna(0.0)
    return d


def excess_metrics(daily: pd.DataFrame) -> Dict[str, float]:
    """超额年化与 Sharpe。"""
    if daily.empty or "excess_ret" not in daily.columns:
        return {
            "excess_ann": float("nan"),
            "excess_sharpe": float("nan"),
            "n_days": 0,
        }
    ex = daily.set_index("date")["excess_ret"].astype(float).dropna()
    if len(ex) == 0:
        return {"excess_ann": float("nan"), "excess_sharpe": float("nan"), "n_days": 0}
    mu = float(ex.mean())
    sigma = float(ex.std(ddof=1))
    return {
        "excess_ann": float((1.0 + mu) ** 252 - 1.0),
        "excess_sharpe": (
            (mu / sigma) * np.sqrt(252)
            if sigma and np.isfinite(sigma) and sigma > 0
            else float("nan")
        ),
        "n_days": int(len(ex)),
    }


def yearly_excess_table(daily: pd.DataFrame) -> pd.DataFrame:
    """分年超额与组合收益。"""
    if daily.empty:
        return pd.DataFrame()
    d = daily.set_index("date")
    rows = []
    for y, g in d.groupby(d.index.year):
        rets = g["ret"].astype(float)
        ex = g["excess_ret"].astype(float) if "excess_ret" in g.columns else rets * np.nan
        rows.append(
            {
                "year": int(y),
                "n_days": int(len(g)),
                "port_total": float((1.0 + rets).prod() - 1.0),
                "excess_total": float((1.0 + ex).prod() - 1.0) if ex.notna().any() else float("nan"),
                "excess_ann": float((1.0 + float(ex.mean())) ** 252 - 1.0)
                if len(ex.dropna())
                else float("nan"),
                "port_ann": float((1.0 + float(rets.mean())) ** 252 - 1.0),
            }
        )
    return pd.DataFrame(rows)


def export_snapshots(
    *,
    score_wide: pd.DataFrame,
    pit: pd.DataFrame,
    not_susp: pd.DataFrame,
    close_adj: pd.DataFrame,
    out_dir: Path,
    data_end: str,
) -> Dict[str, Any]:
    """导出 IS/OOS signal snapshot jsonl。"""
    sig_dir = out_dir / "signals"
    sig_dir.mkdir(parents=True, exist_ok=True)
    full_cal = close_adj.index.intersection(pit.index)
    full_cal = full_cal[full_cal >= pd.Timestamp(mt.IS_START)].sort_values()
    global_signals = list(full_cal[:: mt.REBALANCE_BARS])

    def _one(tag: str, start: str, end: str, path: Path) -> int:
        lo, hi = pd.Timestamp(start), pd.Timestamp(end)
        lines: List[str] = []
        for sig in global_signals:
            if not (lo <= sig <= hi):
                continue
            # entry = next calendar day in full_cal
            idx = full_cal.get_indexer([sig])[0]
            if idx < 0 or idx + 1 >= len(full_cal):
                continue
            entry = full_cal[idx + 1]
            exit_i = min(idx + PRIMARY_H, len(full_cal) - 1)
            exit_dt = full_cal[exit_i]
            sc = score_wide.loc[sig] if sig in score_wide.index else pd.Series(dtype=float)
            pit_row = pit.loc[sig] if sig in pit.index else pd.Series(dtype=bool)
            ns = not_susp.loc[sig] if sig in not_susp.index else pd.Series(True, index=pit_row.index)
            tgt = select_score_top10(sc, pit_row, ns)
            tw = {str(a): float(w) for a, w in tgt.items() if float(w) > 0}
            row = {
                "window": tag,
                "signal_date": str(pd.Timestamp(sig).date()),
                "entry_date": str(pd.Timestamp(entry).date()),
                "exit_date": str(pd.Timestamp(exit_dt).date()),
                "horizon": PRIMARY_H,
                "targets": tw,
                "top10": list(tw.keys()),
            }
            lines.append(json.dumps(row, ensure_ascii=False))
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return len(lines)

    n_is = _one("IS", mt.IS_START, mt.IS_END, sig_dir / "alstm_targets_is.jsonl")
    n_oos = _one("OOS", mt.OOS_START, data_end, sig_dir / "alstm_targets_oos.jsonl")
    meta = {
        "package": PACKAGE,
        "experiment": EXPERIMENT,
        "run_id": RUN_ID,
        "topk": mt.TOP_K,
        "rebalance_days": mt.REBALANCE_BARS,
        "horizon": PRIMARY_H,
        "pred_cutoff": PRED_CUTOFF,
        "protocol": "COST_V1",
        "n_is_events": n_is,
        "n_oos_events": n_oos,
        "data_end": data_end,
    }
    _write_json(sig_dir / "alstm_targets_meta.json", meta)
    return meta


def industry_hold_attribution(
    holds: Dict[pd.Timestamp, List[str]],
    industry: pd.DataFrame,
    pit: pd.DataFrame,
    start: str,
    end: str,
) -> pd.DataFrame:
    """信号日持仓行业权重 vs 宇宙权重。"""
    lo, hi = pd.Timestamp(start), pd.Timestamp(end)
    rows: List[Dict[str, Any]] = []
    for dt, names in holds.items():
        if not (lo <= dt <= hi):
            continue
        if dt not in industry.index or dt not in pit.index:
            continue
        mask = pit.loc[dt].fillna(False).astype(bool)
        univ_ind = industry.loc[dt].where(mask).dropna()
        if len(univ_ind) < 30 or len(names) == 0:
            continue
        port = pd.Series(names)
        port_ind = industry.loc[dt].reindex(names).dropna()
        univ_w = univ_ind.value_counts(normalize=True)
        port_w = port_ind.value_counts(normalize=True)
        codes = sorted(set(univ_w.index) | set(port_w.index))
        for code in codes:
            rows.append(
                {
                    "date": dt,
                    "industry_code": str(code),
                    "port_weight": float(port_w.get(code, 0.0)),
                    "univ_weight": float(univ_w.get(code, 0.0)),
                    "active_weight": float(port_w.get(code, 0.0) - univ_w.get(code, 0.0)),
                }
            )
    return pd.DataFrame(rows)


def y2026_concentration(
    daily: pd.DataFrame,
    holds: Dict[pd.Timestamp, List[str]],
    industry: pd.DataFrame,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """2026 股票出现频次与行业集中度。"""
    lo, hi = pd.Timestamp("2026-01-01"), pd.Timestamp("2026-12-31")
    counts: Dict[str, int] = {}
    ind_counts: Dict[str, int] = {}
    n_sig = 0
    for dt, names in holds.items():
        if not (lo <= dt <= hi):
            continue
        n_sig += 1
        for a in names:
            counts[a] = counts.get(a, 0) + 1
            if dt in industry.index and a in industry.columns:
                code = industry.loc[dt, a]
                if pd.notna(code):
                    ind_counts[str(code)] = ind_counts.get(str(code), 0) + 1
    stock_df = (
        pd.DataFrame([{"instrument": k, "n_appear": v} for k, v in counts.items()])
        .sort_values("n_appear", ascending=False)
        if counts
        else pd.DataFrame(columns=["instrument", "n_appear"])
    )
    if len(stock_df):
        stock_df["share_of_slot"] = stock_df["n_appear"] / float(stock_df["n_appear"].sum())
        stock_df["cum_share"] = stock_df["share_of_slot"].cumsum()
    ind_df = (
        pd.DataFrame([{"industry_code": k, "n_slot": v} for k, v in ind_counts.items()])
        .sort_values("n_slot", ascending=False)
        if ind_counts
        else pd.DataFrame(columns=["industry_code", "n_slot"])
    )
    # 2026 日超额贡献近似：持仓等权日收益（用 holdings 列）
    d2026 = daily[(daily["date"] >= lo) & (daily["date"] <= hi)].copy() if len(daily) else daily
    summary = {
        "n_signal_dates_2026": n_sig,
        "n_unique_names": int(len(stock_df)),
        "top5_stock_cum_share": float(stock_df["cum_share"].iloc[4])
        if len(stock_df) >= 5
        else float(stock_df["cum_share"].iloc[-1])
        if len(stock_df)
        else float("nan"),
        "top3_industry_slot_share": float(
            ind_df["n_slot"].head(3).sum() / ind_df["n_slot"].sum()
        )
        if len(ind_df)
        else float("nan"),
        "n_days_2026_ledger": int(len(d2026)),
        "excess_ann_2026": float("nan"),
        "excess_total_2026": float("nan"),
    }
    if len(d2026) and "excess_ret" in d2026.columns:
        ex = d2026["excess_ret"].astype(float)
        summary["excess_ann_2026"] = float((1.0 + float(ex.mean())) ** 252 - 1.0)
        summary["excess_total_2026"] = float((1.0 + ex).prod() - 1.0)
    # 合并股票与行业到一张诊断表（股票主表）
    stock_df["kind"] = "stock"
    return stock_df, {"summary": summary, "industry_top": ind_df.head(15).to_dict(orient="records")}


def build_integrity(
    *,
    yaml_path: Path,
    pred_meta: Dict[str, Any],
    forward_check: Dict[str, Any],
) -> Dict[str, Any]:
    """Model Integrity 检查。"""
    cfg = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    handler = cfg.get("data_handler_config", {})
    label = handler.get("label", [])
    cols = []
    for proc in handler.get("infer_processors", []) or []:
        if proc.get("class") == "FilterCol":
            cols = list(proc.get("kwargs", {}).get("col_list", []) or [])
    model = cfg.get("task", {}).get("model", {})
    port = cfg.get("port_analysis_config", {})
    strat = port.get("strategy", {}).get("kwargs", {})
    segments = cfg.get("task", {}).get("dataset", {}).get("kwargs", {}).get("segments", {})
    checks = {
        "yaml_exists": yaml_path.exists(),
        "model_class": model.get("class"),
        "d_feat": model.get("kwargs", {}).get("d_feat"),
        "d_feat_ok": model.get("kwargs", {}).get("d_feat") == 20,
        "feature_n": len(cols),
        "feature_n_ok": len(cols) == 20 and cols == FEATURE_COLS_20,
        "label": label,
        "label_ok": label == ["Ref($close, -2) / Ref($close, -1) - 1"]
        or label == ["Ref($close, -2)/Ref($close, -1) - 1"],
        "segments": segments,
        "topk": strat.get("topk"),
        "n_drop": strat.get("n_drop"),
        "deal_price": port.get("backtest", {}).get("exchange_kwargs", {}).get("deal_price"),
        "account": port.get("backtest", {}).get("account"),
        "pred_meta": pred_meta,
        "forward_untouched": bool(forward_check.get("forward_untouched")),
        "no_retrain": True,
        "no_param_search": True,
    }
    # label 字符串空格差异容忍
    lab0 = str(label[0]).replace(" ", "") if label else ""
    checks["label_ok"] = lab0 == "Ref($close,-2)/Ref($close,-1)-1"
    ok = (
        checks["yaml_exists"]
        and checks["d_feat_ok"]
        and checks["feature_n_ok"]
        and checks["label_ok"]
        and checks["forward_untouched"]
        and pred_meta.get("frozen_date_max") == PRED_CUTOFF
    )
    checks["integrity_gate"] = "PASS" if ok else "FAIL"
    return checks


def decide_gates(
    *,
    integrity: Dict[str, Any],
    pit_ok: bool,
    persist: Dict[str, Any],
    exec_by_cap: Dict[float, Dict[str, Any]],
    y2026_ok: bool,
    oos_ex2026: Dict[str, Any],
) -> Dict[str, Any]:
    """按冻结规则打 Gate。"""
    integrity_gate = integrity.get("integrity_gate", "FAIL")
    pit_gate = "PASS" if pit_ok else "FAIL"
    persistence_gate = persist.get("persistence_gate", "FAIL")

    def _cap_pass(cap: float) -> bool:
        m = exec_by_cap.get(cap, {})
        return float(m.get("oos_excess_ann", -1)) > 0 and float(m.get("oos_excess_sharpe", -1)) > 0

    trading_pass = _cap_pass(100_000.0)  # 主披露档；capital_gate 要求双档
    capital_pass = all(_cap_pass(c) for c in CAPITALS)
    trading_gate = "PASS" if trading_pass and capital_pass else ("PASS" if trading_pass else "FAIL")
    # 协议：trading 看 Top10 OOS；capital 要求双档都过 → trading_gate 与 capital 对齐为双档
    trading_gate = "PASS" if capital_pass else "FAIL"
    capital_gate = "PASS" if capital_pass else "FAIL"
    y2026_audit = "COMPLETE" if y2026_ok else "INCOMPLETE"

    main_ok = (
        integrity_gate == "PASS"
        and pit_gate == "PASS"
        and persistence_gate == "PASS"
        and trading_gate == "PASS"
        and capital_gate == "PASS"
        and y2026_audit == "COMPLETE"
    )
    if main_ok:
        verdict = "QUALIFIED_FOR_NEXT_REVIEW"
        reason = "主 Gate 全 PASS 且 2026 审计完成；不授权 Paper/Live"
    elif trading_gate == "FAIL" or capital_gate == "FAIL":
        verdict = "FAIL"
        reason = "trading/capital Gate FAIL（OOS Net Excess 或 Sharpe 未同时为正，或双资金未齐）"
    else:
        verdict = "FAIL"
        reason = "integrity/pit/persistence/y2026 未全部满足"

    return {
        "package": PACKAGE,
        "experiment": EXPERIMENT,
        "run_id": RUN_ID,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "verdict": verdict,
        "reason": reason,
        "integrity_gate": integrity_gate,
        "pit_gate": pit_gate,
        "persistence_gate": persistence_gate,
        "trading_gate": trading_gate,
        "capital_gate": capital_gate,
        "y2026_audit": y2026_audit,
        "incremental_gate": "OUT_OF_SCOPE",
        "execution_note": "CONDITIONAL_UNVERIFIED",
        "execution_note_detail": "开盘集合竞价容量/真实冲击不可严格验证（与 EP Trading Gate 同类）",
        "paper": False,
        "live": False,
        "paper_authorized": False,
        "live_authorized": False,
        "forward_untouched": bool(integrity.get("forward_untouched")),
        "no_retrain": True,
        "no_param_search": True,
        "protocol": "COST_V1",
        "oos_net_excess_ann_100k": exec_by_cap.get(100_000.0, {}).get("oos_excess_ann"),
        "oos_net_excess_ann_200k": exec_by_cap.get(200_000.0, {}).get("oos_excess_ann"),
        "oos_sharpe_100k": exec_by_cap.get(100_000.0, {}).get("oos_excess_sharpe"),
        "oos_sharpe_200k": exec_by_cap.get(200_000.0, {}).get("oos_excess_sharpe"),
        "oos_ex_2026_net_excess_ann": oos_ex2026.get("excess_ann"),
        "ic_oos": persist.get("ic_oos"),
        "rank_ic_oos": persist.get("rank_ic_oos"),
        "artifacts_written": True,
    }


def write_report(
    out_root: Path,
    gate: Dict[str, Any],
    provenance: Dict[str, Any],
    integrity: Dict[str, Any],
    ic_rows: List[Dict[str, Any]],
    exec_summaries: List[Dict[str, Any]],
    y2026_summary: Dict[str, Any],
    snap_meta: Dict[str, Any],
) -> None:
    """写 REPORT.md。"""
    lines = [
        f"# {PACKAGE}",
        "",
        f"**生成时间**：{gate.get('generated_at')}",
        "",
        f"**Verdict**：`{gate.get('verdict')}`",
        "",
        f"> {gate.get('reason')}",
        "",
        "Paper=NO，Live=NO。原 Qlib PortAna（日频 TopkDropout + close）**不是**本包交易资格。",
        "",
        "## 1. Frozen 对象与协议差异",
        "",
        f"- 实验：`{EXPERIMENT}` / run `{RUN_ID}`",
        f"- pred 截止：`{PRED_CUTOFF}`（live 扩展不进 Gate）",
        "- 原 PortAna：TopkDropout(topk=10,n_drop=1)、deal_price=close、account=200k、日频",
        "- 本包 Gate：Top10 EW、21D、T+1 Open、COST_V1、lot=100、100k+200k",
        "",
        "## 2. Provenance / Integrity",
        "",
        "```json",
        json.dumps(provenance, ensure_ascii=False, indent=2, default=str),
        "```",
        "",
        f"- integrity_gate=`{integrity.get('integrity_gate')}`",
        f"- forward_untouched=`{integrity.get('forward_untouched')}`",
        f"- d_feat/features/label OK=`{integrity.get('d_feat_ok')}` / `{integrity.get('feature_n_ok')}` / `{integrity.get('label_ok')}`",
        "",
        "## 3. Prediction Quality",
        "",
        "| Slice | Horizon | IC | RankIC | ICIR | n |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in ic_rows:
        lines.append(
            "| {slice} | {h} | {ic} | {ric} | {icir} | {n} |".format(
                slice=r.get("slice"),
                h=r.get("horizon"),
                ic=_fmt(r.get("ic_mean")),
                ric=_fmt(r.get("rank_ic_mean")),
                icir=_fmt(r.get("icir")),
                n=r.get("n"),
            )
        )
    lines.extend(
        [
            "",
            f"- persistence_gate=`{gate.get('persistence_gate')}`",
            f"- ic_oos=`{_fmt(gate.get('ic_oos'))}` rank_ic_oos=`{_fmt(gate.get('rank_ic_oos'))}`",
            "",
            "## 4. Portfolio Conversion",
            "",
            f"- IS events=`{snap_meta.get('n_is_events')}` OOS events=`{snap_meta.get('n_oos_events')}`",
            "- Snapshot：`signals/alstm_targets_{is,oos}.jsonl`",
            "",
            "## 5. Execution（协议账本）",
            "",
            "| Capital | Window | ExcessAnn | ExcessSharpe | AnnRet | Sharpe | n_days | n_rebal |",
            "|---:|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in exec_summaries:
        lines.append(
            "| {c:.0f} | {w} | {ea} | {es} | {ar} | {sh} | {n} | {nr} |".format(
                c=float(r.get("capital", 0)),
                w=r.get("window"),
                ea=_fmt(r.get("excess_ann")),
                es=_fmt(r.get("excess_sharpe")),
                ar=_fmt(r.get("ann_return")),
                sh=_fmt(r.get("sharpe")),
                n=r.get("n_days"),
                nr=r.get("n_rebalances"),
            )
        )
    lines.extend(
        [
            "",
            f"- trading_gate=`{gate.get('trading_gate')}` capital_gate=`{gate.get('capital_gate')}`",
            f"- OOS excess 100k/200k=`{_fmt(gate.get('oos_net_excess_ann_100k'))}` / `{_fmt(gate.get('oos_net_excess_ann_200k'))}`",
            f"- OOS_ex_2026 excess_ann=`{_fmt(gate.get('oos_ex_2026_net_excess_ann'))}`",
            "",
            "## 6. Attribution / 2026",
            "",
            "```json",
            json.dumps(y2026_summary, ensure_ascii=False, indent=2, default=str),
            "```",
            "",
            f"- y2026_audit=`{gate.get('y2026_audit')}`",
            "- 2026 部分年化不可外推为全年；禁止为抬 2026 改模型。",
            "",
            "## 7. 不可推导",
            "",
            "- 不可实盘 / 不开 Paper/Live",
            "- 不可把原 close PortAna 当作 trading_gate",
            "- 不可因 2026 突出而搜参或重训",
            "- incremental_gate=OUT_OF_SCOPE（未做相对 EP 增量）",
            "",
            "## 8. gate.json",
            "",
            "```json",
            json.dumps(gate, ensure_ascii=False, indent=2, default=str),
            "```",
            "",
        ]
    )
    (out_root / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    """入口。"""
    warnings.filterwarnings("ignore", category=FutureWarning)
    args = parse_args()
    out_root = Path(args.out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    forward_before = snapshot_forward(FORWARD_ROOT)

    print("freeze pred…")
    pred_frozen, pred_meta = load_and_freeze_pred(PRED_PATH, PRED_CUTOFF)
    # 存 parquet（失败则 pkl）
    try:
        pred_frozen.to_parquet(out_root / "pred_frozen.parquet")
    except Exception:
        pred_frozen.to_pickle(out_root / "pred_frozen.pkl")

    score_wide = pred_to_wide(pred_frozen)
    print("pred frozen", score_wide.shape, score_wide.index.min(), "->", score_wide.index.max())

    qb.init_qlib()
    data_end = mt.resolve_data_end()
    # Gate 评价窗终点：min(日历末日, pred 截止)
    gate_end = min(pd.Timestamp(data_end), pd.Timestamp(PRED_CUTOFF)).strftime("%Y-%m-%d")
    fetch_start = qb.extend_start(mt.IS_START, mt.WARMUP_BARS)

    print("load prices / PIT / tradable…", fetch_start, "->", gate_end)
    close_adj = qb.load_close_wide(args.market, fetch_start, gate_end, extra_bars=30)
    close_adj.index = pd.to_datetime(close_adj.index)
    open_adj_raw = qb.load_open_wide(args.market, fetch_start, gate_end, extra_bars=30)
    open_adj_raw.index = pd.to_datetime(open_adj_raw.index)
    open_adj_raw = open_adj_raw.reindex(index=close_adj.index, columns=close_adj.columns)
    open_finite = open_adj_raw.notna() & np.isfinite(open_adj_raw)
    factor = mt.load_factor_wide(args.market, fetch_start, gate_end, extra_bars=30)
    factor.index = pd.to_datetime(factor.index)
    factor = factor.reindex(index=close_adj.index, columns=close_adj.columns)
    close_raw = mt.to_raw_price(close_adj, factor)
    open_raw = mt.to_raw_price(open_adj_raw.where(open_finite), factor)

    pit = qb.load_point_in_time_mask(args.market, mt.IS_START, gate_end)
    pit.index = pd.to_datetime(pit.index)
    can_buy, can_sell, not_susp = qb.load_tradable_mask(
        args.market,
        fetch_start,
        gate_end,
        close_wide=close_adj,
        limit_threshold=qb.DEFAULT_LIMIT_THRESHOLD,
    )
    can_buy.index = pd.to_datetime(can_buy.index)
    can_sell.index = pd.to_datetime(can_sell.index)
    not_susp.index = pd.to_datetime(not_susp.index)

    # 对齐列
    cols = [c for c in pit.columns if c in score_wide.columns and c in close_raw.columns]
    pit = pit.reindex(columns=cols).fillna(False)
    score_wide = score_wide.reindex(columns=cols)
    close_raw = close_raw.reindex(columns=cols)
    open_raw = open_raw.reindex(columns=cols)
    close_adj = close_adj.reindex(columns=cols)
    can_buy = can_buy.reindex(columns=cols)
    can_sell = can_sell.reindex(columns=cols)
    not_susp = not_susp.reindex(columns=cols)

    pit_ok = bool(pit.to_numpy().any()) and len(cols) > 100

    idx_close = mt2.load_index_close(INDEX_CODE, fetch_start, gate_end)
    bench_ret = idx_close.pct_change()

    # --- Integrity ---
    forward_after_probe = snapshot_forward(FORWARD_ROOT)
    forward_check = assert_forward_untouched(forward_before, forward_after_probe)
    integrity = build_integrity(
        yaml_path=YAML_PATH, pred_meta=pred_meta, forward_check=forward_check
    )
    _write_json(out_root / "integrity.json", integrity)

    provenance = {
        "package": PACKAGE,
        "experiment": EXPERIMENT,
        "exp_id": EXP_ID,
        "run_id": RUN_ID,
        "yaml": str(YAML_PATH),
        "pred_path": str(PRED_PATH),
        "pred_cutoff": PRED_CUTOFF,
        "gate_end": gate_end,
        "data_end_calendar": data_end,
        "is": [mt.IS_START, mt.IS_END],
        "oos": [mt.OOS_START, gate_end],
        "protocol": "COST_V1",
        "capitals": list(CAPITALS),
        "pred_meta": pred_meta,
        "n_instruments_aligned": len(cols),
        "paper": False,
        "live": False,
    }
    _write_json(out_root / "data_provenance.json", provenance)

    # --- Prediction Quality ---
    print("IC / RankIC…")
    label_wide = label_to_wide(LABEL_PATH) if LABEL_PATH.exists() else None
    if label_wide is not None:
        label_wide = label_wide.reindex(index=score_wide.index, columns=cols)

    ic_rows: List[Dict[str, Any]] = []
    ic_csv_rows: List[Dict[str, Any]] = []

    def _eval_slice(name: str, start: str, end: str, ret_w: pd.DataFrame, h: int) -> Dict[str, Any]:
        sc = score_wide.loc[
            (score_wide.index >= pd.Timestamp(start)) & (score_wide.index <= pd.Timestamp(end))
        ]
        rw = ret_w.reindex(index=sc.index, columns=cols)
        ic = daily_ic_series(sc, rw, method="pearson")
        ric = daily_ic_series(sc, rw, method="spearman")
        b_ic = ic_block(ic)
        b_ric = ic_block(ric)
        row = {
            "slice": name,
            "horizon": h,
            "ic_mean": b_ic["ic_mean"],
            "rank_ic_mean": b_ric["ic_mean"],
            "icir": b_ic["icir"],
            "rank_icir": b_ric["icir"],
            "n": b_ic["n"],
            "hit_rate": b_ic["hit_rate"],
        }
        return row

    # label-aligned (约等于训练标签)
    if label_wide is not None:
        for name, start, end in [
            ("IS", mt.IS_START, mt.IS_END),
            ("OOS", mt.OOS_START, gate_end),
            ("OOS_ex_2026", mt.OOS_START, "2025-12-31"),
            ("Y2026", "2026-01-01", gate_end),
        ]:
            row = _eval_slice(name, start, end, label_wide, h=1)
            row["ret_def"] = "label_pkl"
            ic_rows.append(row)
            ic_csv_rows.append(row)

    # H 网格：用复权收盘前瞻收益
    h_ic_oos: Dict[int, float] = {}
    for h in HORIZONS:
        ret_h = forward_return_wide(close_adj, h)
        for name, start, end in [
            ("IS", mt.IS_START, mt.IS_END),
            ("OOS", mt.OOS_START, gate_end),
            ("OOS_ex_2026", mt.OOS_START, "2025-12-31"),
            ("Y2026", "2026-01-01", gate_end),
        ]:
            row = _eval_slice(name, start, end, ret_h, h=h)
            row["ret_def"] = "close_fwd_%dd" % h
            ic_rows.append(row)
            ic_csv_rows.append(row)
            if name == "OOS":
                h_ic_oos[h] = float(row["ic_mean"]) if np.isfinite(row["ic_mean"]) else float("nan")

    # 分年 IC（label）
    yearly_ic_rows: List[Dict[str, Any]] = []
    if label_wide is not None:
        for y in range(2017, 2027):
            start, end = f"{y}-01-01", f"{y}-12-31"
            if y == 2026:
                end = gate_end
            row = _eval_slice(f"Y{y}", start, end, label_wide, h=1)
            row["ret_def"] = "label_pkl"
            yearly_ic_rows.append(row)

    pd.DataFrame(ic_csv_rows).to_csv(out_root / "pred_quality_ic.csv", index=False)
    pd.DataFrame(yearly_ic_rows).to_csv(out_root / "pred_quality_yearly.csv", index=False)

    # persistence：OOS IC>0 且 H in {10,21,42} 至少两个为正
    oos_label_ic = next(
        (r["ic_mean"] for r in ic_rows if r["slice"] == "OOS" and r.get("ret_def") == "label_pkl"),
        float("nan"),
    )
    oos_label_ric = next(
        (
            r["rank_ic_mean"]
            for r in ic_rows
            if r["slice"] == "OOS" and r.get("ret_def") == "label_pkl"
        ),
        float("nan"),
    )
    pos_h = [h for h in PERSIST_H if np.isfinite(h_ic_oos.get(h, np.nan)) and h_ic_oos[h] > 0]
    persistence = {
        "ic_oos": oos_label_ic,
        "rank_ic_oos": oos_label_ric,
        "h_ic_oos": {str(k): v for k, v in h_ic_oos.items()},
        "persist_positive_h": pos_h,
        "persistence_gate": (
            "PASS"
            if (np.isfinite(oos_label_ic) and oos_label_ic > 0 and len(pos_h) >= 2)
            else "FAIL"
        ),
    }

    # --- Snapshots ---
    print("export snapshots…")
    snap_meta = export_snapshots(
        score_wide=score_wide,
        pit=pit,
        not_susp=not_susp,
        close_adj=close_adj,
        out_dir=out_root,
        data_end=gate_end,
    )

    # --- Execution ledgers ---
    print("run ledgers…")
    exec_summaries: List[Dict[str, Any]] = []
    exec_by_cap: Dict[float, Dict[str, Any]] = {}
    holds_200k: Dict[pd.Timestamp, List[str]] = {}
    daily_200k_oos = pd.DataFrame()

    for capital in CAPITALS:
        # 连续跑 IS+OOS 全段，再切片（避免 OOS 冷启动失真：从 IS 起点连续）
        daily_all, met_all, holds_all = replay_topk_equity(
            tag="FULL",
            start=mt.IS_START,
            end=gate_end,
            close_raw=close_raw,
            open_raw=open_raw,
            pit=pit,
            score_wide=score_wide,
            can_buy=can_buy,
            can_sell=can_sell,
            not_susp=not_susp,
            capital=capital,
        )
        daily_all = attach_excess(daily_all, bench_ret)
        # 存 parquet
        cap_tag = "100k" if capital == 100_000.0 else "200k"
        try:
            daily_all.to_parquet(out_root / ("ledger_%s.parquet" % cap_tag), index=False)
        except Exception:
            daily_all.to_pickle(out_root / ("ledger_%s.pkl" % cap_tag))

        yearly = yearly_excess_table(daily_all)
        yearly.to_csv(out_root / ("yearly_excess_%s.csv" % cap_tag), index=False)

        for win, start, end in [
            ("IS", mt.IS_START, mt.IS_END),
            ("OOS", mt.OOS_START, gate_end),
            ("OOS_ex_2026", mt.OOS_START, "2025-12-31"),
            ("Y2026", "2026-01-01", gate_end),
        ]:
            sub = daily_all[
                (daily_all["date"] >= pd.Timestamp(start))
                & (daily_all["date"] <= pd.Timestamp(end))
            ].copy()
            if sub.empty:
                continue
            # 切片内相对重置绩效
            rets = sub.set_index("date")["ret"].astype(float)
            eq = float(capital) * (1.0 + rets).cumprod()
            met = mt2.perf_from_rets(rets, eq, capital)
            exm = excess_metrics(sub)
            row = {
                "capital": capital,
                "window": win,
                "ann_return": met.get("ann_return"),
                "sharpe": met.get("sharpe"),
                "max_drawdown": met.get("max_drawdown"),
                "excess_ann": exm.get("excess_ann"),
                "excess_sharpe": exm.get("excess_sharpe"),
                "n_days": int(len(sub)),
                "n_rebalances": int(sub["is_rebalance"].sum()),
                "mean_util": float(sub["util"].mean()),
                "total_cost": float(sub["total_cost"].sum()),
                "lot_floor_events": met_all.get("lot_floor_events"),
                "skip_buy_events": met_all.get("skip_buy_events"),
            }
            exec_summaries.append(row)
            if win == "OOS":
                exec_by_cap[capital] = {
                    "oos_excess_ann": exm.get("excess_ann"),
                    "oos_excess_sharpe": exm.get("excess_sharpe"),
                    "oos_ann_return": met.get("ann_return"),
                    "oos_sharpe": met.get("sharpe"),
                }
            if capital == 200_000.0 and win == "OOS":
                daily_200k_oos = sub
        if capital == 200_000.0:
            holds_200k = holds_all

    oos_ex2026_row = next(
        (
            r
            for r in exec_summaries
            if r["capital"] == 200_000.0 and r["window"] == "OOS_ex_2026"
        ),
        {},
    )
    pd.DataFrame(exec_summaries).to_csv(out_root / "execution_summary.csv", index=False)

    # --- Attribution / 2026 ---
    print("attribution / 2026…")
    try:
        industry = build_industry_panel(pit)
        industry.index = pd.to_datetime(industry.index)
    except Exception as e:
        industry = pd.DataFrame(index=pit.index, columns=pit.columns)
        print("industry panel unavailable:", e)

    attr = industry_hold_attribution(
        holds_200k, industry, pit, mt.IS_START, gate_end
    )
    if len(attr):
        # 聚合切片均值 active_weight abs
        agg_rows = []
        for name, start, end in [
            ("IS", mt.IS_START, mt.IS_END),
            ("OOS", mt.OOS_START, gate_end),
            ("Y2026", "2026-01-01", gate_end),
        ]:
            part = attr[
                (attr["date"] >= pd.Timestamp(start)) & (attr["date"] <= pd.Timestamp(end))
            ]
            if part.empty:
                continue
            g = (
                part.groupby("industry_code")["active_weight"]
                .mean()
                .sort_values(key=lambda s: s.abs(), ascending=False)
                .head(15)
            )
            for code, val in g.items():
                agg_rows.append(
                    {"slice": name, "industry_code": code, "mean_active_weight": float(val)}
                )
        pd.DataFrame(agg_rows).to_csv(out_root / "attribution_industry.csv", index=False)
    else:
        pd.DataFrame(columns=["slice", "industry_code", "mean_active_weight"]).to_csv(
            out_root / "attribution_industry.csv", index=False
        )

    # 用 200k full daily 做 2026
    daily_200k_full = pd.read_pickle(out_root / "ledger_200k.pkl") if (
        out_root / "ledger_200k.pkl"
    ).exists() else None
    if daily_200k_full is None and (out_root / "ledger_200k.parquet").exists():
        daily_200k_full = pd.read_parquet(out_root / "ledger_200k.parquet")
    if daily_200k_full is None:
        daily_200k_full = pd.DataFrame()

    conc_df, y2026_pack = y2026_concentration(daily_200k_full, holds_200k, industry)
    conc_df.to_csv(out_root / "y2026_concentration.csv", index=False)
    y2026_ok = bool(y2026_pack.get("summary", {}).get("n_signal_dates_2026", 0) > 0) or bool(
        len(daily_200k_full)
    )
    _write_json(out_root / "y2026_audit.json", y2026_pack)

    # Forward 终检
    forward_after = snapshot_forward(FORWARD_ROOT)
    forward_final = assert_forward_untouched(forward_before, forward_after)
    integrity["forward_untouched"] = bool(forward_final.get("forward_untouched"))
    if not integrity["forward_untouched"]:
        integrity["integrity_gate"] = "FAIL"
    _write_json(out_root / "forward_check.json", forward_final)
    _write_json(out_root / "integrity.json", integrity)

    gate = decide_gates(
        integrity=integrity,
        pit_ok=pit_ok,
        persist=persistence,
        exec_by_cap=exec_by_cap,
        y2026_ok=y2026_ok,
        oos_ex2026={"excess_ann": oos_ex2026_row.get("excess_ann")},
    )
    _write_json(out_root / "gate.json", gate)
    write_report(
        out_root,
        gate,
        provenance,
        integrity,
        [r for r in ic_rows if r.get("ret_def") in ("label_pkl", "close_fwd_1d", "close_fwd_21d")],
        exec_summaries,
        y2026_pack.get("summary", {}),
        snap_meta,
    )
    print("DONE", gate.get("verdict"), "->", out_root)


if __name__ == "__main__":
    main()
