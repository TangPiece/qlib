#!/usr/bin/env python3
"""REGMOM25_CSI300_TOP10_21D_v1：独立 25 日回归动量 Top10 / 21 日。

无 Regime、无 EP。阶段 Data → Alpha → Incremental → Trading，FAIL 不自动升级。
Paper=NO，Live=NO，不改 EP Forward，不搜参，不静默填补。
"""

from __future__ import annotations

import csv
import hashlib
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
_ALPHALENS_ROOT = Path("/Users/900game/Desktop/ai/alphalens")
for _p in (
    str(_QLIB_EXAMPLES),
    str(_ALPHALENS_EXAMPLES),
    str(_FACTOR_LAB),
    str(_ALPHALENS_ROOT),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
import qlib_bridge as qb  # noqa: E402
import regime_index_mom_volfilter_hist_2007_2016_01 as hist_engine  # noqa: E402
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as oos_engine  # noqa: E402
import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_hist_2006_2026_01 as ep_2006  # noqa: E402
import regmom25  # noqa: E402
from alphalens import performance as perf  # noqa: E402

EXPERIMENT_ID = "REGMOM25_CSI300_TOP10_21D_v1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / EXPERIMENT_ID
ORIG_ROOT = _QLIB_EXAMPLES / "factor_lab_output"
CAPITALS = (100_000.0, 200_000.0)
TOPK = 10
STEP = 21
HORIZONS = (10, 21, 42)
PRIMARY_H = 21
IS_START, IS_END = "2017-01-03", "2022-12-30"
OOS_START, OOS_END = "2023-01-03", "2026-12-15"
HIST2007_START, HIST2007_END = "2007-01-04", "2016-12-30"
HIST2006_START, HIST2006_END = "2006-03-14", "2026-12-15"
ORIG_SIGNAL_PKGS = {
    "W_2023_2026": "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01",
    "W_2007_2016": "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2007_2016_01",
    "W_2006_2026": "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2006_2026_01",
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
    """按指定列写出 CSV。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def _restore_hist_engine(hist_end: str) -> None:
    """恢复 hist 引擎窗口，避免 2006 模块导入副作用。"""
    hist_engine.LOAD_START = "2005-01-04"
    hist_engine.HIST_END = hist_end


def _lower_frames(*frames: pd.DataFrame) -> None:
    """宽表索引与列名对齐账本。"""
    for frame in frames:
        frame.index = pd.to_datetime(frame.index).normalize()
        frame.columns = [str(c).strip().lower() for c in frame.columns]


def _orig_fingerprint() -> dict:
    """原 EPDELTA 包指纹，用于确认未被改写。"""
    out = {}
    for pkg in ORIG_SIGNAL_PKGS.values():
        for name in ("REPORT.md", "gate.json"):
            path = ORIG_ROOT / pkg / name
            out[f"{pkg}/{name}"] = {
                "exists": path.exists(),
                "sha256": _sha256_file(path) if path.exists() else None,
                "mtime": path.stat().st_mtime if path.exists() else None,
            }
    return out


def _orig_signal_pairs(window_id: str) -> List[Tuple[str, str]]:
    """读取原包信号/执行日，独立实验网格必须对齐。"""
    pkg = ORIG_SIGNAL_PKGS[window_id]
    picks = json.loads((ORIG_ROOT / pkg / "signal_picks.json").read_text(encoding="utf-8")).get("picks") or []
    return [(str(p["signal_date"]), str(p["exec_date"])) for p in picks]


def _is_signal_pairs(days: Sequence[pd.Timestamp]) -> List[Tuple[str, str]]:
    """IS 无原 EPDELTA 包：窗首日起每 21 日一信号，且必须有 T+1。"""
    out = []
    for idx in range(0, len(days), STEP):
        if idx + 1 >= len(days):
            continue
        out.append((str(days[idx].date()), str(days[idx + 1].date())))
    return out


def _load_oos_like(end: str):
    """用 OOS 引擎加载 2016 起行情；结束日覆盖到 end。"""
    # oos_engine._load 写死 OOS_END；独立实验需要更长或 IS 切片时直接拉 features。
    qb.init_qlib()
    from qlib.data import D

    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    load_start = "2016-01-04"
    span_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, "2017-01-03", end)]
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span_days])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    raw = D.features(
        list(symbols),
        ["$adjclose", "$open", "$close", "$factor", "$vwap"],
        start_time=load_start,
        end_time=end,
        freq="day",
    )
    if raw is None or raw.empty:
        raise RuntimeError("D.features 未返回行情")
    frames = []
    for i in range(5):
        series = base.qb._to_date_asset_series(raw.iloc[:, i])
        series.index = pd.MultiIndex.from_arrays(
            [
                series.index.get_level_values("date"),
                series.index.get_level_values("asset").str.lower(),
            ],
            names=["date", "asset"],
        )
        frames.append(base.qb._to_wide(series))
    adj, open_w, close_w, factor_w, vwap_w = frames
    _lower_frames(adj, open_w, close_w, factor_w, vwap_w)
    good = np.isfinite(factor_w.to_numpy(dtype=float)) & (factor_w.to_numpy(dtype=float) > 0)
    good_df = pd.DataFrame(good, index=factor_w.index, columns=factor_w.columns)
    raw_open = (open_w / factor_w).where(good_df.reindex(index=open_w.index, columns=open_w.columns).fillna(False))
    raw_close = (close_w / factor_w).where(
        good_df.reindex(index=close_w.index, columns=close_w.columns).fillna(False)
    )
    bench = D.features(["sh000300"], ["$close"], start_time=load_start, end_time=end, freq="day")
    bench_s = base.qb._to_date_asset_series(bench.iloc[:, 0])
    bench_w = base.qb._to_wide(bench_s)
    bench_col = bench_w.iloc[:, 0]
    bench_col.index = pd.to_datetime(bench_col.index).normalize()
    return {
        "calendar_np": calendar_np,
        "members": members,
        "bad_lines": bad_lines,
        "adj": adj,
        "close_w": close_w,
        "vwap_w": vwap_w,
        "raw_open": raw_open,
        "raw_close": raw_close,
        "bench_full": bench_col,
        "load_start": load_start,
    }


def _load_hist(hist_end: str, span_start: str, window_start: str):
    """历史窗行情：hist_engine._load，结束日按本窗恢复。"""
    _restore_hist_engine(hist_end)
    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    hist_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, window_start, hist_end)]
    warm_end = str((pd.Timestamp(window_start) - pd.Timedelta(days=1)).date())
    warm_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, span_start, warm_end)]
    span = warm_days + hist_days
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, [np.datetime64(str(d.date())) for d in span])
    symbols = sorted({c.lower() for day in members.values() for c in day})
    _fa, f_b, adj, raw_open, raw_close, _vol, close_w, vwap_w, bench_full = hist_engine._load(symbols)
    _lower_frames(f_b, adj, raw_open, raw_close, close_w, vwap_w)
    bench_full.index = pd.to_datetime(bench_full.index).normalize()
    return {
        "calendar_np": calendar_np,
        "hist_days": hist_days,
        "members": members,
        "bad_lines": bad_lines,
        "adj": adj,
        "close_w": close_w,
        "vwap_w": vwap_w,
        "f_b": f_b,
        "raw_open": raw_open,
        "raw_close": raw_close,
        "bench_full": bench_full,
    }


def _mom12_1_panel(close_w: pd.DataFrame) -> pd.DataFrame:
    """BASELINE_V1 = MOM12-1：Ref($close,21)/Ref($close,252)-1。不足窗口保持 NaN。"""
    close = close_w.copy()
    close.index = pd.to_datetime(close.index).normalize()
    lag21 = close.shift(21)
    lag252 = close.shift(252)
    mom = lag21 / lag252 - 1.0
    bad = (~np.isfinite(lag21.to_numpy(dtype=float))) | (~np.isfinite(lag252.to_numpy(dtype=float))) | (
        lag252.to_numpy(dtype=float) <= 0
    )
    arr = mom.to_numpy(dtype=float)
    arr = np.where(bad, np.nan, arr)
    return pd.DataFrame(arr, index=close.index, columns=close.columns)


def _vwap_mom_panel(vwap_w: pd.DataFrame) -> pd.DataFrame:
    """原 VWAP_MOM：$vwap / Ref($vwap, 21) - 1。"""
    vwap = vwap_w.copy()
    vwap.index = pd.to_datetime(vwap.index).normalize()
    lag = vwap.shift(21)
    arr = vwap.to_numpy(dtype=float)
    lag_arr = lag.to_numpy(dtype=float)
    bad = (~np.isfinite(arr)) | (~np.isfinite(lag_arr)) | (lag_arr <= 0)
    mom = np.where(bad, np.nan, arr / lag_arr - 1.0)
    return pd.DataFrame(mom, index=vwap.index, columns=vwap.columns)


def _mask_pit(panel: pd.DataFrame, members: Dict[np.datetime64, set], dates: Sequence[pd.Timestamp]) -> pd.DataFrame:
    """非 PIT 成分置空，禁止用非成分分数。"""
    out = panel.copy()
    out.index = pd.to_datetime(out.index).normalize()
    for ts in dates:
        ts = pd.Timestamp(ts).normalize()
        if ts not in out.index:
            continue
        allowed = set(regmom25.members_lower(members, ts))
        for col in out.columns:
            if col not in allowed:
                out.at[ts, col] = np.nan
    return out


def _wide_to_factor_series(panel: pd.DataFrame, dates: Sequence[pd.Timestamp]) -> pd.Series:
    """宽表转 Alphalens (date, asset) Series；NaN 丢弃，不填补。"""
    sub = panel.reindex(index=[pd.Timestamp(d).normalize() for d in dates])
    stacked = sub.stack(future_stack=True)
    stacked.index = stacked.index.set_names(["date", "asset"])
    stacked = stacked.replace([np.inf, -np.inf], np.nan).dropna()
    return stacked.astype(float)


def _summarize_ic(series: pd.Series) -> dict:
    """IC 均值 / ICIR / 样本数。"""
    clean = series.dropna().astype(float)
    n = int(len(clean))
    mean = float(clean.mean()) if n else float("nan")
    std = float(clean.std(ddof=1)) if n > 1 else float("nan")
    icir = mean / std if np.isfinite(mean) and np.isfinite(std) and std > 0 else float("nan")
    return {
        "n": n,
        "mean": mean if np.isfinite(mean) else None,
        "icir": icir if np.isfinite(icir) else None,
        "hit_rate": float((clean > 0).mean()) if n else None,
    }


def _pearson_ic(factor_data: pd.DataFrame, period_col: str) -> pd.Series:
    """逐日 Pearson IC。"""
    def _corr(df: pd.DataFrame) -> float:
        if df[period_col].nunique() < 2 or df["factor"].nunique() < 2:
            return float("nan")
        return float(df["factor"].corr(df[period_col], method="pearson"))

    return factor_data.groupby(level=0, group_keys=False).apply(_corr)


def _eval_alphalens(
    factor_wide: pd.DataFrame,
    prices: pd.DataFrame,
    dates: Sequence[pd.Timestamp],
    label: str,
) -> dict:
    """Alphalens IC / Rank IC / 五分层。quantiles=5，periods=10/21/42。"""
    factor = _wide_to_factor_series(factor_wide, dates)
    px = prices.copy()
    px.index = pd.to_datetime(px.index).normalize()
    px.columns = [str(c).strip().lower() for c in px.columns]
    factor_data = qb.to_factor_data(
        factor,
        px,
        quantiles=5,
        periods=HORIZONS,
        max_loss=0.45,
    )
    rank_ic = perf.factor_information_coefficient(factor_data)
    qret, _std = perf.mean_return_by_quantile(factor_data, by_date=False, demeaned=False)
    out = {"label": label, "n_obs": int(len(factor_data)), "horizons": {}}
    layers = {}
    for h in HORIZONS:
        col = f"{h}D"
        if col not in rank_ic.columns:
            # 部分版本列名可能是整数。
            alt = [c for c in rank_ic.columns if str(c).replace("D", "") == str(h)]
            col = alt[0] if alt else col
        ric = rank_ic[col] if col in rank_ic.columns else pd.Series(dtype=float)
        pic = _pearson_ic(factor_data, col) if col in factor_data.columns else pd.Series(dtype=float)
        layer_col = col if col in qret.columns else None
        layer_vals = {}
        if layer_col is not None:
            for q, val in qret[layer_col].items():
                layer_vals[str(q)] = float(val) if np.isfinite(val) else None
        out["horizons"][str(h)] = {
            "rank_ic": _summarize_ic(ric),
            "pearson_ic": _summarize_ic(pic),
        }
        layers[str(h)] = layer_vals
    out["quantile_mean_return"] = layers
    return out


def _residual_rank_ic(
    y_wide: pd.DataFrame,
    x_wide: pd.DataFrame,
    prices: pd.DataFrame,
    dates: Sequence[pd.Timestamp],
    horizon: int = PRIMARY_H,
) -> dict:
    """逐日把 y 对 x 做截面 OLS 残差，再算残差 Rank IC。只报告，不设门槛。"""
    rows = []
    px = prices.copy()
    px.index = pd.to_datetime(px.index).normalize()
    date_list = [pd.Timestamp(d).normalize() for d in dates]
    # 远期收益：T 到 T+H 的 adjclose，与研究价格一致；缺数跳过。
    for i, ts in enumerate(date_list):
        # 用日历上 horizon 日后的价格；若 prices 已是入场价序列，这里直接用宽表 shift。
        pass
    # 改用 Alphalens 同源：先构造残差面板，再 to_factor_data。
    resid = pd.DataFrame(np.nan, index=y_wide.index, columns=y_wide.columns, dtype=float)
    common_cols = [c for c in y_wide.columns if c in x_wide.columns]
    for ts in date_list:
        if ts not in y_wide.index or ts not in x_wide.index:
            continue
        frame = pd.DataFrame({"y": y_wide.loc[ts, common_cols], "x": x_wide.loc[ts, common_cols]}).dropna()
        if len(frame) < 10:
            continue
        x = frame["x"].to_numpy(dtype=float)
        y = frame["y"].to_numpy(dtype=float)
        x_mean = float(np.mean(x))
        y_mean = float(np.mean(y))
        var_x = float(np.sum((x - x_mean) ** 2))
        if var_x <= 0:
            continue
        beta = float(np.sum((x - x_mean) * (y - y_mean)) / var_x)
        alpha = y_mean - beta * x_mean
        fitted = alpha + beta * x
        resid.loc[ts, frame.index] = y - fitted
    try:
        ev = _eval_alphalens(resid, prices, dates, "residual_vs_baseline")
        ric = ((ev.get("horizons") or {}).get(str(horizon)) or {}).get("rank_ic") or {}
        return {"status": "REPORTED", "rank_ic": ric, "eval": ev}
    except Exception as exc:  # 残差评估失败标不可验证，不填补
        return {"status": "UNVERIFIED", "reason": str(exc)}


def _plans_from_score(
    score: pd.DataFrame,
    members: Dict[np.datetime64, set],
    days: Sequence[pd.Timestamp],
    pairs: Sequence[Tuple[str, str]],
    tag: str,
) -> Tuple[Dict[pd.Timestamp, List[Tuple[str, float]]], List[dict]]:
    """每个信号日按分数取 Top10；不足则硬失败。"""
    date_map = {str(ts.date()): ts for ts in days}
    plans: Dict[pd.Timestamp, List[Tuple[str, float]]] = {}
    picks: List[dict] = []
    for signal_s, exec_s in pairs:
        if signal_s not in date_map or exec_s not in date_map:
            raise RuntimeError(f"{tag} 信号/执行日不在窗口内: {signal_s}->{exec_s}")
        signal = date_map[signal_s]
        exec_day = date_map[exec_s]
        if signal not in score.index:
            raise RuntimeError(f"{tag} {signal_s} 无分数截面")
        names = regmom25.members_lower(members, signal)
        top = regmom25.top_from_score(score.loc[signal], names, TOPK)
        if len(top) < TOPK:
            raise RuntimeError(f"{tag} {signal_s} 有效 Top{TOPK} 不足，实际 {len(top)}")
        plans[exec_day] = top
        picks.append(
            {
                "signal_date": signal_s,
                "exec_date": exec_s,
                "selected_strategy": "REGMOM25",
                "top10": [c for c, _v in top],
            }
        )
    return plans, picks


def _yearly_generic(nav: pd.Series, bench: pd.Series, years: Sequence[int]) -> Dict[str, object]:
    """自然年年化净超额。"""
    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index).normalize()
    rets = nav.pct_change().iloc[1:]
    out_years: Dict[str, Optional[float]] = {}
    out_n: Dict[str, int] = {}
    for year in years:
        mask = rets.index.year == year
        yr_rets = rets[mask]
        n = int(len(yr_rets))
        out_n[str(year)] = n
        if n <= 0:
            out_years[str(year)] = None
            continue
        first_ret = yr_rets.index[0]
        last_ret = yr_rets.index[-1]
        loc = nav.index.get_loc(first_ret)
        start_nav = float(nav.iloc[loc - 1]) if isinstance(loc, int) and loc > 0 else float(nav.loc[first_ret])
        end_nav = float(nav.loc[last_ret])
        port_ann = (
            (end_nav / start_nav) ** (252.0 / n) - 1.0
            if start_nav > 0 and np.isfinite(start_nav) and np.isfinite(end_nav) and end_nav > 0
            else float("nan")
        )
        if isinstance(loc, int) and loc > 0:
            prev = nav.index[loc - 1]
            b0 = float(bench.loc[prev]) if prev in bench.index else float("nan")
        else:
            b0 = float(bench.loc[first_ret]) if first_ret in bench.index else float("nan")
        b1 = float(bench.loc[last_ret]) if last_ret in bench.index else float("nan")
        idx_ann = (
            (b1 / b0) ** (252.0 / n) - 1.0
            if n and b0 > 0 and np.isfinite(b0) and np.isfinite(b1)
            else float("nan")
        )
        excess = port_ann - idx_ann if np.isfinite(port_ann) and np.isfinite(idx_ann) else float("nan")
        out_years[str(year)] = None if not np.isfinite(excess) else float(excess)
    return {"yearly_net_excess": out_years, "yearly_n_days": out_n}


def _run_trading_window(
    window_id: str,
    days: Sequence[pd.Timestamp],
    bench: pd.Series,
    plans: dict,
    score: pd.DataFrame,
    raw_open: pd.DataFrame,
    raw_close: pd.DataFrame,
    run_book,
    years: Sequence[int],
    forward_ok: bool,
) -> dict:
    """独立 Top10 两档资金回测。"""
    out = OUT / window_id
    out.mkdir(parents=True, exist_ok=True)
    b0 = float(bench.iloc[0]) if len(bench) else float("nan")
    b1 = float(bench.iloc[-1]) if len(bench) else float("nan")
    benchmark_missing = int((~np.isfinite(bench.to_numpy(dtype=float))).sum())
    summaries = {}
    yearly_payload: Dict[str, object] = {}
    execution = {
        "lot_violations": 0,
        "fee_missing_count": 0,
        "negative_cash_days": 0,
        "non_t1_open_trades": 0,
        "benchmark_missing_days": benchmark_missing,
        "target_untradable_count": 0,
        "target_total_count": 0,
    }
    for capital in CAPITALS:
        label = "100k" if capital == 100_000 else "200k"
        print(f"{window_id} standalone {label}", flush=True)
        stats = run_book(capital, days, plans, score, raw_open, raw_close, record_books=True)
        n_ret = int(stats["n_daily_returns"])
        index_ann = (
            (b1 / b0) ** (252.0 / n_ret) - 1.0
            if n_ret and b0 > 0 and np.isfinite(b0) and np.isfinite(b1)
            else float("nan")
        )
        port_ann = float(stats["annual_return"])
        annual_net_excess = (
            port_ann - index_ann if np.isfinite(port_ann) and np.isfinite(index_ann) else None
        )
        yearly = _yearly_generic(stats["nav"], bench, years)
        yearly_payload[f"yearly_net_excess_{label}"] = yearly["yearly_net_excess"]
        yearly_payload[f"yearly_n_days_{label}"] = yearly["yearly_n_days"]
        summary = {
            "experiment_id": EXPERIMENT_ID,
            "window_id": window_id,
            "capital": int(capital),
            "annual_net_excess": annual_net_excess,
            "annual_return": stats["annual_return"],
            "sharpe": stats["sharpe"],
            "account_max_drawdown": stats["account_max_drawdown"],
            "final_asset": stats["final_asset"],
            "index_annual_return": index_ann,
            "n_rebalance_days": stats["n_rebalance_days"],
            "n_daily_returns": n_ret,
            "lot_violations": stats["lot_violations"],
            "fee_missing_count": stats["fee_missing_count"],
            "negative_cash_days": stats["negative_cash_days"],
            "benchmark_missing_days": benchmark_missing,
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
        }
        summaries[label] = summary
        execution["lot_violations"] += int(stats["lot_violations"])
        execution["fee_missing_count"] += int(stats["fee_missing_count"])
        execution["negative_cash_days"] += int(stats["negative_cash_days"])
        execution["target_untradable_count"] = int(stats["target_untradable_count"])
        execution["target_total_count"] = int(stats["target_total_count"])
        _write_json(out / f"summary_{label}.json", summary)
        _write_json(
            out / f"portfolio_{label}.json",
            {k: v for k, v in stats.items() if k not in {"returns", "nav", "books"}},
        )
        nav = stats["nav"]
        rets = stats["returns"]
        rows = []
        for ts in days:
            rows.append(
                {
                    "date": str(ts.date()),
                    "nav": float(nav.loc[ts]) if ts in nav.index else None,
                    "daily_return": float(rets.loc[ts]) if ts in rets.index else None,
                    "benchmark_close": float(bench.loc[ts]) if ts in bench.index else None,
                }
            )
        _write_csv(out / f"daily_equity_{label}.csv", rows, ["date", "nav", "daily_return", "benchmark_close"])
    _write_json(out / "yearly_excess.json", yearly_payload)
    _write_json(out / "execution_report.json", execution)
    return {"window_id": window_id, "summaries": summaries, "execution": execution, "yearly": yearly_payload}


def _baseline_top_plans(
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
    days: Sequence[pd.Timestamp],
    pairs: Sequence[Tuple[str, str]],
    tag: str,
) -> Dict[pd.Timestamp, List[Tuple[str, float]]]:
    """基线因子同样 Top10，供组合超额差对照。不足则该对照记失败，不填补。"""
    date_map = {str(ts.date()): ts for ts in days}
    plans = {}
    for signal_s, exec_s in pairs:
        signal = date_map[signal_s]
        exec_day = date_map[exec_s]
        names = regmom25.members_lower(members, signal)
        row = factor.loc[signal] if signal in factor.index else pd.Series(dtype=float)
        top = regmom25.top_from_score(row, names, TOPK)
        if len(top) < TOPK:
            raise RuntimeError(f"{tag} {signal_s} 有效 Top{TOPK} 不足，实际 {len(top)}")
        plans[exec_day] = top
    return plans


def main() -> None:
    """按冻结阶段跑独立 REGMOM25。"""
    if not (OUT / "FROZEN_SPEC.md").exists():
        raise RuntimeError("必须先写 FROZEN_SPEC.md 再跑回测")
    before = base.snapshot_forward()
    orig_before = _orig_fingerprint()
    qb.init_qlib()

    blockers: List[str] = []
    data_status = "PASS"
    alpha_status = "UNVERIFIED"
    trading_status = "UNVERIFIED"

    # —— Data + 价格：IS/OOS 用 2016 起加载，结束日多留 Alphalens 缓冲 ——
    print("load IS/OOS prices", flush=True)
    # 多取到日历末日，供 H=42 远期收益；交易窗仍切到冻结末日。
    cal_all = [x.strip() for x in (base.QLIB_DATA / "calendars" / "day.txt").read_text().splitlines() if x.strip()]
    data_end = cal_all[-1]
    px_pack = _load_oos_like(data_end)
    calendar_np = px_pack["calendar_np"]
    is_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, IS_START, IS_END)]
    oos_days = [pd.Timestamp(str(d)) for d in base.slice_days(calendar_np, OOS_START, OOS_END)]
    alpha_days = is_days + oos_days
    print("build REGMOM25 panel IS/OOS", flush=True)
    score_all = regmom25.build_score_panel(px_pack["adj"], px_pack["members"], alpha_days)
    score_is = _mask_pit(score_all.reindex(is_days), px_pack["members"], is_days)
    score_oos = _mask_pit(score_all.reindex(oos_days), px_pack["members"], oos_days)
    cov_is = regmom25.coverage_stats(px_pack["adj"], score_is, px_pack["members"], is_days)
    cov_oos = regmom25.coverage_stats(px_pack["adj"], score_oos, px_pack["members"], oos_days)
    data_report = {
        "pit_source": "csi300.txt + build_membership",
        "price_field": "$adjclose",
        "unparsed_membership_lines": int(px_pack["bad_lines"]),
        "is_coverage": cov_is,
        "oos_coverage": cov_oos,
        "silent_fill": False,
        "is_window": [IS_START, IS_END],
        "oos_window": [OOS_START, OOS_END],
    }
    if int(px_pack["bad_lines"]) != 0:
        data_status = "FAIL"
        blockers.append("unparsed_membership_lines")
    if cov_is.get("adjclose_coverage") is None or cov_oos.get("adjclose_coverage") is None:
        data_status = "FAIL"
        blockers.append("coverage_missing")
    _write_json(OUT / "data_coverage.json", data_report)

    pit_gate = "PASS" if data_status == "PASS" else "FAIL"

    # Alphalens 入场价：T 对应 T+1 收盘，沿用 qlib_bridge 口径。
    adj_px = px_pack["adj"].copy()
    adj_px.index = pd.to_datetime(adj_px.index).normalize()
    adj_px.columns = [str(c).strip().lower() for c in adj_px.columns]
    entry_px = adj_px.shift(-1)

    ic_payload = {}
    layer_payload = {}
    persist = {}
    if data_status == "PASS":
        print("Alphalens IC IS/OOS", flush=True)
        try:
            ic_is = _eval_alphalens(score_is, entry_px, is_days, "IS")
            ic_oos = _eval_alphalens(score_oos, entry_px, oos_days, "OOS")
            ic_payload = {"IS": ic_is, "OOS": ic_oos, "primary_horizon": PRIMARY_H}
            layer_payload = {
                "IS": ic_is.get("quantile_mean_return"),
                "OOS": ic_oos.get("quantile_mean_return"),
            }
            oos_h = ic_oos["horizons"]
            signs = []
            for h in HORIZONS:
                ric = ((oos_h.get(str(h)) or {}).get("rank_ic") or {}).get("mean")
                signs.append(None if ric is None else (1 if ric > 0 else (-1 if ric < 0 else 0)))
            persist = {
                "oos_rank_ic_h21": ((oos_h.get("21") or {}).get("rank_ic") or {}).get("mean"),
                "oos_pearson_ic_h21": ((oos_h.get("21") or {}).get("pearson_ic") or {}).get("mean"),
                "signs_h10_h21_h42": signs,
            }
            oos_ic = persist["oos_rank_ic_h21"]
            same = 0
            if oos_ic is not None:
                target = 1 if oos_ic > 0 else (-1 if oos_ic < 0 else 0)
                same = sum(1 for s in signs if s == target and s != 0)
            persist_ok = (oos_ic is not None and oos_ic > 0) and same >= 2
            persistence_gate = "PASS" if persist_ok else "FAIL"
            alpha_status = persistence_gate
        except Exception as exc:
            persistence_gate = "FAIL"
            alpha_status = "FAIL"
            blockers.append(f"alphalens_failed:{exc}")
            ic_payload = {"error": str(exc)}
    else:
        persistence_gate = "FAIL"
        alpha_status = "FAIL"
        blockers.append("data_fail_blocks_alpha_upgrade")

    _write_json(OUT / "ic_layer.json", {"ic": ic_payload, "layers": layer_payload, "persistence": persist})

    # Incremental：始终报告，不据此改规格。
    print("incremental panels", flush=True)
    mom_panel = _mask_pit(_mom12_1_panel(px_pack["close_w"]), px_pack["members"], oos_days)
    vwap_panel = _mask_pit(_vwap_mom_panel(px_pack["vwap_w"]), px_pack["members"], oos_days)
    incr = {
        "baseline_v1": "MOM12-1 = Ref($close,21)/Ref($close,252)-1",
        "vwap_mom": "$vwap / Ref($vwap, 21) - 1",
        "incremental_gate_policy": "UNVERIFIED_unless_frozen_threshold",
    }
    try:
        incr["regmom25_oos"] = ((ic_payload.get("OOS") or {}).get("horizons") or {}).get("21")
        incr["mom12_1_oos"] = _eval_alphalens(mom_panel, entry_px, oos_days, "MOM12-1_OOS")
        incr["vwap_mom_oos"] = _eval_alphalens(vwap_panel, entry_px, oos_days, "VWAP_MOM_OOS")
        incr["residual_vs_mom12_1"] = _residual_rank_ic(score_oos, mom_panel, entry_px, oos_days, 21)
        r_reg = (((incr.get("regmom25_oos") or {}).get("rank_ic") or {}).get("mean"))
        r_m = ((((incr.get("mom12_1_oos") or {}).get("horizons") or {}).get("21") or {}).get("rank_ic") or {}).get("mean")
        r_v = ((((incr.get("vwap_mom_oos") or {}).get("horizons") or {}).get("21") or {}).get("rank_ic") or {}).get("mean")
        incr["delta_rank_ic_vs_mom12_1"] = None if r_reg is None or r_m is None else float(r_reg) - float(r_m)
        incr["delta_rank_ic_vs_vwap_mom"] = None if r_reg is None or r_v is None else float(r_reg) - float(r_v)
        incr["rank_ic_regmom25_oos_h21"] = r_reg
        incr["rank_ic_mom12_1_oos_h21"] = r_m
        incr["rank_ic_vwap_mom_oos_h21"] = r_v
    except Exception as exc:
        incr["status"] = "UNVERIFIED"
        incr["reason"] = str(exc)
    incremental_gate = "UNVERIFIED"

    # Trading：即使 Alpha FAIL 也要写交易数字。
    print("trading windows", flush=True)
    trade_results = {}
    after_data = base.snapshot_forward()
    forward_ok_mid = before == after_data and bool(before)

    # IS / OOS 交易用冻结窗内行情切片。
    def _slice_book_inputs(days):
        bench = px_pack["bench_full"].reindex(days)
        bench.index = pd.to_datetime(bench.index).normalize()
        return bench

    is_pairs = _is_signal_pairs(is_days)
    oos_pairs = _orig_signal_pairs("W_2023_2026")
    try:
        is_plans, is_picks = _plans_from_score(score_is, px_pack["members"], is_days, is_pairs, "IS")
        oos_plans, oos_picks = _plans_from_score(score_oos, px_pack["members"], oos_days, oos_pairs, "OOS")
        _write_json(OUT / "W_IS" / "signal_picks.json", {"picks": is_picks, "grid": "IS_START_STEP21"})
        _write_json(OUT / "W_2023_2026" / "signal_picks.json", {"picks": oos_picks, "grid": "orig_EPDELTA_OOS"})
        trade_results["W_IS"] = _run_trading_window(
            "W_IS",
            is_days,
            _slice_book_inputs(is_days),
            is_plans,
            score_is,
            px_pack["raw_open"],
            px_pack["raw_close"],
            oos_engine._run_book,
            tuple(range(2017, 2023)),
            forward_ok_mid,
        )
        trade_results["W_2023_2026"] = _run_trading_window(
            "W_2023_2026",
            oos_days,
            _slice_book_inputs(oos_days),
            oos_plans,
            score_oos,
            px_pack["raw_open"],
            px_pack["raw_close"],
            oos_engine._run_book,
            tuple(range(2023, 2027)),
            forward_ok_mid,
        )
        # 组合超额差：同一 OOS 网格跑两条基线 Top10。
        try:
            mom_plans = _baseline_top_plans(mom_panel, px_pack["members"], oos_days, oos_pairs, "MOM12-1")
            vwap_plans = _baseline_top_plans(vwap_panel, px_pack["members"], oos_days, oos_pairs, "VWAP_MOM")
            incr_trade = {}
            for tag, plans_b, factor_b in (
                ("MOM12-1", mom_plans, mom_panel),
                ("VWAP_MOM", vwap_plans, vwap_panel),
            ):
                cap_stats = {}
                bench = _slice_book_inputs(oos_days)
                b0 = float(bench.iloc[0])
                b1 = float(bench.iloc[-1])
                for capital, label in ((100_000.0, "100k"), (200_000.0, "200k")):
                    stats = oos_engine._run_book(
                        capital, oos_days, plans_b, factor_b, px_pack["raw_open"], px_pack["raw_close"]
                    )
                    n_ret = int(stats["n_daily_returns"])
                    index_ann = (b1 / b0) ** (252.0 / n_ret) - 1.0
                    port_ann = float(stats["annual_return"])
                    cap_stats[label] = {
                        "annual_net_excess": port_ann - index_ann,
                        "sharpe": stats["sharpe"],
                    }
                incr_trade[tag] = cap_stats
            incr["baseline_top10_oos"] = incr_trade
            oos_reg_100 = trade_results["W_2023_2026"]["summaries"]["100k"]["annual_net_excess"]
            incr["delta_oos_100k_excess_vs_mom12_1"] = (
                None
                if oos_reg_100 is None
                else float(oos_reg_100) - float(incr_trade["MOM12-1"]["100k"]["annual_net_excess"])
            )
            incr["delta_oos_100k_excess_vs_vwap_mom"] = (
                None
                if oos_reg_100 is None
                else float(oos_reg_100) - float(incr_trade["VWAP_MOM"]["100k"]["annual_net_excess"])
            )
        except Exception as exc:
            incr["baseline_top10_oos_status"] = "UNVERIFIED"
            incr["baseline_top10_oos_reason"] = str(exc)
    except Exception as exc:
        blockers.append(f"is_oos_trading_failed:{exc}")
        trading_status = "FAIL"

    # 历史对照窗
    try:
        print("load W_2007_2016", flush=True)
        p2007 = _load_hist(HIST2007_END, "2005-01-04", HIST2007_START)
        days_2007 = p2007["hist_days"]
        print("panel W_2007_2016", flush=True)
        score_2007 = _mask_pit(
            regmom25.build_score_panel(p2007["adj"], p2007["members"], days_2007),
            p2007["members"],
            days_2007,
        )
        pairs_2007 = _orig_signal_pairs("W_2007_2016")
        plans_2007, picks_2007 = _plans_from_score(
            score_2007, p2007["members"], days_2007, pairs_2007, "W_2007_2016"
        )
        _write_json(OUT / "W_2007_2016" / "signal_picks.json", {"picks": picks_2007})
        bench_2007 = p2007["bench_full"].reindex(days_2007)
        bench_2007.index = pd.to_datetime(bench_2007.index).normalize()
        trade_results["W_2007_2016"] = _run_trading_window(
            "W_2007_2016",
            days_2007,
            bench_2007,
            plans_2007,
            score_2007,
            p2007["raw_open"],
            p2007["raw_close"],
            ep_2006._run_book,
            tuple(range(2007, 2017)),
            forward_ok_mid,
        )
        _write_json(
            OUT / "W_2007_2016" / "coverage_report.json",
            regmom25.coverage_stats(p2007["adj"], score_2007, p2007["members"], days_2007),
        )
    except Exception as exc:
        blockers.append(f"hist_2007_failed:{exc}")
        trading_status = "FAIL"

    try:
        print("load W_2006_2026", flush=True)
        p2006 = _load_hist(HIST2006_END, "2005-01-04", HIST2006_START)
        days_2006 = p2006["hist_days"]
        print("panel W_2006_2026", flush=True)
        score_2006 = _mask_pit(
            regmom25.build_score_panel(p2006["adj"], p2006["members"], days_2006),
            p2006["members"],
            days_2006,
        )
        pairs_2006 = _orig_signal_pairs("W_2006_2026")
        plans_2006, picks_2006 = _plans_from_score(
            score_2006, p2006["members"], days_2006, pairs_2006, "W_2006_2026"
        )
        _write_json(OUT / "W_2006_2026" / "signal_picks.json", {"picks": picks_2006})
        bench_2006 = p2006["bench_full"].reindex(days_2006)
        bench_2006.index = pd.to_datetime(bench_2006.index).normalize()
        trade_results["W_2006_2026"] = _run_trading_window(
            "W_2006_2026",
            days_2006,
            bench_2006,
            plans_2006,
            score_2006,
            p2006["raw_open"],
            p2006["raw_close"],
            ep_2006._run_book,
            tuple(range(2006, 2027)),
            forward_ok_mid,
        )
        _write_json(
            OUT / "W_2006_2026" / "coverage_report.json",
            regmom25.coverage_stats(p2006["adj"], score_2006, p2006["members"], days_2006),
        )
    except Exception as exc:
        blockers.append(f"hist_2006_failed:{exc}")
        trading_status = "FAIL"

    _write_json(OUT / "incremental.json", incr)

    oos_tr = trade_results.get("W_2023_2026")
    trading_gate = "FAIL"
    capital_gate = "FAIL"
    if oos_tr is not None:
        s100 = oos_tr["summaries"]["100k"]
        s200 = oos_tr["summaries"]["200k"]
        capital_gate = "PASS" if s100 and s200 else "FAIL"
        exe_ok = all(
            int(oos_tr["execution"].get(k) or 0) == 0
            for k in (
                "lot_violations",
                "fee_missing_count",
                "negative_cash_days",
                "non_t1_open_trades",
                "benchmark_missing_days",
            )
        )
        t_ok = (
            s100.get("annual_net_excess") is not None
            and s100["annual_net_excess"] > 0
            and (s100.get("sharpe") or 0) > 0
            and s200.get("annual_net_excess") is not None
            and s200["annual_net_excess"] > 0
            and (s200.get("sharpe") or 0) > 0
            and exe_ok
        )
        trading_gate = "PASS" if t_ok else "FAIL"
        trading_status = trading_gate
    else:
        trading_status = "FAIL"

    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    orig_after = _orig_fingerprint()
    orig_unchanged = orig_before == orig_after

    # Alpha FAIL 时总裁决不得可升级。
    upgradeable = (
        pit_gate == "PASS"
        and alpha_status == "PASS"
        and trading_gate == "PASS"
        and capital_gate == "PASS"
        and forward_ok
        and orig_unchanged
        and not blockers
    )
    if alpha_status != "PASS":
        verdict = "NOT_UPGRADEABLE_ALPHA_FAIL"
    elif not upgradeable:
        verdict = "NOT_UPGRADEABLE"
    else:
        verdict = "CANDIDATE_NOT_AUTHORIZED"
    # 即使全过也不自动进入 Paper/Live，verdict 不用 upgradeable 字样以外再声明。
    if upgradeable:
        verdict = "RESEARCH_GATES_PASS_NOT_AUTHORIZED_FOR_PAPER_LIVE"

    gate = {
        "gate": EXPERIMENT_ID,
        "alpha_status": alpha_status,
        "trading_status": trading_status,
        "pit_gate": pit_gate,
        "persistence_gate": persistence_gate,
        "incremental_gate": incremental_gate,
        "trading_gate": trading_gate,
        "capital_gate": capital_gate,
        "verdict": verdict,
        "data_status": data_status,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "original_packages_unchanged": orig_unchanged,
        "blockers": blockers,
        "upgradeable": False if alpha_status != "PASS" else bool(upgradeable),
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "note": "Alpha FAIL 时交易数字仍落盘，但不得晋升。incremental_gate 无冻结阈值故 UNVERIFIED。",
    }
    if alpha_status != "PASS":
        gate["upgradeable"] = False
        if "UPGRADE" in str(gate["verdict"]).upper() and "NOT" not in str(gate["verdict"]).upper():
            gate["verdict"] = "NOT_UPGRADEABLE_ALPHA_FAIL"

    _write_json(OUT / "gate.json", gate)
    _write_json(
        OUT / "run_manifest.json",
        {
            "experiment_id": EXPERIMENT_ID,
            "paper": False,
            "live": False,
            "forward_unchanged": forward_ok,
            "code_sha256": {
                Path(__file__).name: _sha256_file(Path(__file__)),
                Path(regmom25.__file__).name: _sha256_file(Path(regmom25.__file__)),
            },
            "checked_at": datetime.now().isoformat(timespec="seconds"),
        },
    )

    def _fmt(v):
        if v is None:
            return "null"
        if isinstance(v, float):
            return f"{v:.6f}"
        return str(v)

    lines = [
        f"# {EXPERIMENT_ID}",
        "",
        "## 冻结规格",
        "- 独立 REGMOM25 Top10 EW；无 Regime、无 EP",
        "- CSI300 PIT；$adjclose；T Close / T+1 Open；21 日；COST_V1；100k/200k",
        "- OOS/HIST 网格对齐原 EPDELTA 信号日；IS 从 2017-01-03 起每 21 日",
        "- Paper=NO；Live=NO",
        f"- Forward 未改: {forward_ok}",
        f"- 原包未改: {orig_unchanged}",
        "",
        "## Gate",
        f"- data_status: {data_status}",
        f"- alpha_status: {alpha_status}",
        f"- pit_gate: {pit_gate}",
        f"- persistence_gate: {persistence_gate}",
        f"- incremental_gate: {incremental_gate}",
        f"- trading_gate: {trading_gate}",
        f"- capital_gate: {capital_gate}",
        f"- trading_status: {trading_status}",
        f"- verdict: {verdict}",
        f"- blockers: {blockers}",
        "",
        "## Alpha",
        f"- persistence: {json.dumps(_jsonable(persist), ensure_ascii=False)}",
        "",
        "## Incremental（只报告）",
        f"- rank_ic_regmom25_oos_h21: {_fmt(incr.get('rank_ic_regmom25_oos_h21'))}",
        f"- rank_ic_mom12_1_oos_h21: {_fmt(incr.get('rank_ic_mom12_1_oos_h21'))}",
        f"- rank_ic_vwap_mom_oos_h21: {_fmt(incr.get('rank_ic_vwap_mom_oos_h21'))}",
        f"- delta_rank_ic_vs_mom12_1: {_fmt(incr.get('delta_rank_ic_vs_mom12_1'))}",
        f"- delta_rank_ic_vs_vwap_mom: {_fmt(incr.get('delta_rank_ic_vs_vwap_mom'))}",
        f"- residual_vs_mom12_1: {json.dumps(_jsonable((incr.get('residual_vs_mom12_1') or {}).get('rank_ic')), ensure_ascii=False)}",
        "",
        "## Trading",
    ]
    for wid, item in trade_results.items():
        lines.append(f"### {wid}")
        for label, summary in item["summaries"].items():
            lines.append(
                f"- {label}: annual_net_excess={summary['annual_net_excess']}, "
                f"sharpe={summary['sharpe']}, mdd={summary['account_max_drawdown']}"
            )
        lines.append("")
    if alpha_status != "PASS":
        lines.append("## 晋升声明")
        lines.append("- Alpha FAIL：交易数字已落盘，总裁决不可升级，不得把 Trading 结果当作晋升依据。")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT} verdict={verdict} alpha={alpha_status} trading={trading_status}", flush=True)


if __name__ == "__main__":
    main()
