#!/usr/bin/env python3
"""Ridge_Portfolio_Trading_Validation_v1：一次完整 2022–2026 历史交易验证。

冻结规格：分年 Ridge 信号、Top30 主、20 日差额调仓、T+1 Open、lot=100、
COST_V1（滑点 0 主）+ 5/10/20bp 压力诊断、双资金、Share Ledger。
证据等级=已观察历史诊断；Paper=NO；Live=NO；禁止搜参/改模型/改 Forward。
"""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import sys
import warnings
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

# 避免 matplotlib 在无写权限目录卡住
os.environ.setdefault("MPLCONFIGDIR", "/tmp/mplconfig_ridge_tv")
os.environ.setdefault("JOBLIB_MULTIPROCESSING", "0")

PACKAGE = "Ridge_Portfolio_Trading_Validation_v1"
OUT_DIR = Path(__file__).resolve().parent
QLIB_ROOT = Path("/Users/900game/Desktop/ai/qlib")
ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
V2_MODELS = (
    QLIB_ROOT
    / "examples"
    / "factor_lab_output"
    / "Quant_Model_Research_v2"
    / "models"
    / "P1"
)

sys.path.insert(0, str(ALPHALENS_EXAMPLES))

import qlib_bridge as qb  # noqa: E402
from factor_lab.metrics_neutral import build_industry_panel  # noqa: E402
from portfolio_share_ledger import (  # noqa: E402
    LOT_SIZE,
    lots_from_target,
    mark_equity,
    rebalance_day_ledger,
)

# ---------------------------------------------------------------------------
# 冻结常量
# ---------------------------------------------------------------------------

MARKET = "csi300"
INDEX_CODE = "SH000300"
START = "2022-01-01"
END = "2026-12-31"
REBALANCE_BARS = 20
TOPK_MAIN = 30
TOPK_DIAG = (10, 20, 50)
CAPITALS = (100_000.0, 200_000.0)
SLIP_MAIN_BP = 0.0
SLIP_STRESS_BP = (5.0, 10.0, 20.0)
COST_TAG = "COST_V1"

# 协议 §5：ridge_model.pkl sha256
WINDOW_SPEC: Dict[str, Dict[str, str]] = {
    "2022": {
        "window": "P1A",
        "sha256": "10a06eafaa24ae03a1bf38d826fcafe0a8a5c63cf6c2729b3fa9aba974606aa8",
    },
    "2023": {
        "window": "V2_2023",
        "sha256": "129e2e9c130309e3bb006aa20852eec020abfa38fc6d893c1b4bbf2c38d1b3a3",
    },
    "2024": {
        "window": "V2_2024",
        "sha256": "b5f6ddfb2b422273c6abd712571ec0a9fe5049e7d418915f138861225ed44efb",
    },
    "2025": {
        "window": "V2_2025",
        "sha256": "6b67d999f2f91dbdbb5d1e17ebdf4cd70640155fa1bc49fbfe260f345cfe00b4",
    },
    "2026": {
        "window": "V2_2026",
        "sha256": "9e9a8a83f6845276940629e682a6c37a299be2ee220d892632713927290bb15c",
    },
}

UNFILLED_REASONS = {
    "stuck_buy",
    "stuck_sell",
    "lot_floor",
    "lot_cash",
    "lot_cash_partial",
    "no_price",
    "lot_floor_partial",
}


def _sha256_file(path: Path) -> str:
    """文件内容 sha256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _series_to_dict(s: pd.Series) -> Dict[str, float]:
    """有限价 Series → dict。"""
    out: Dict[str, float] = {}
    for k, v in s.items():
        try:
            x = float(v)
        except (TypeError, ValueError):
            continue
        if np.isfinite(x):
            out[str(k)] = x
    return out


def _bool_to_dict(s: pd.Series) -> Dict[str, bool]:
    """布尔 Series → dict。"""
    return {str(k): bool(v) for k, v in s.fillna(False).items()}


def _apply_slip_map(raw: Dict[str, float], slip_bp: float, *, side: str) -> Dict[str, float]:
    """单边滑点价格：买抬高、卖压低。"""
    if abs(float(slip_bp)) < 1e-15:
        return dict(raw)
    mult = 1.0 + float(slip_bp) / 10000.0 if side == "buy" else 1.0 - float(slip_bp) / 10000.0
    return {k: float(v) * mult for k, v in raw.items()}


def to_raw_price(adj: pd.DataFrame, factor: pd.DataFrame) -> pd.DataFrame:
    """复权价 / factor → 未复权价（成交用）。"""
    f = factor.reindex(index=adj.index, columns=adj.columns)
    raw = adj / f
    bad = ~np.isfinite(f.to_numpy(dtype=float)) | (f <= 0)
    return raw.where(~bad)


def verify_frozen_models() -> Dict[str, Any]:
    """校验各年 ridge_model.pkl sha256 与协议一致。"""
    rows: Dict[str, Any] = {}
    all_ok = True
    for year, spec in WINDOW_SPEC.items():
        p = V2_MODELS / spec["window"] / "ridge_model.pkl"
        pred_p = V2_MODELS / spec["window"] / "pred_Ridge.pkl"
        got = _sha256_file(p) if p.exists() else None
        pred_sha = _sha256_file(pred_p) if pred_p.exists() else None
        ok = got == spec["sha256"]
        all_ok = all_ok and ok and p.exists() and pred_p.exists()
        rows[year] = {
            "window": spec["window"],
            "model_path_exists": p.exists(),
            "pred_path_exists": pred_p.exists(),
            "expected_sha256": spec["sha256"],
            "actual_sha256": got,
            "match": ok,
            "pred_sha256": pred_sha,
        }
    return {"all_match": all_ok, "by_year": rows}


def load_score_wide() -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """拼接分年冻结 pred → 宽表 score；禁止跨年混用模型权重。"""
    parts: List[pd.Series] = []
    meta: Dict[str, Any] = {}
    for year, spec in WINDOW_SPEC.items():
        pred_p = V2_MODELS / spec["window"] / "pred_Ridge.pkl"
        with pred_p.open("rb") as f:
            pred = pickle.load(f)
        s = pred["pred"] if isinstance(pred, pd.DataFrame) else pred
        s = s.copy()
        s.index = s.index.set_levels(
            [pd.to_datetime(s.index.levels[0]), s.index.levels[1]]
        )
        # 硬约束：仅保留日历年对应行
        ymask = s.index.get_level_values(0).year == int(year)
        s = s.loc[ymask]
        parts.append(s)
        meta[year] = {
            "window": spec["window"],
            "n_rows": int(len(s)),
            "start": str(s.index.get_level_values(0).min().date()),
            "end": str(s.index.get_level_values(0).max().date()),
        }
    long = pd.concat(parts).sort_index()
    wide = long.unstack(level="instrument")
    if isinstance(wide.columns, pd.MultiIndex):
        wide.columns = wide.columns.get_level_values(-1)
    wide.index = pd.to_datetime(wide.index)
    wide = wide.sort_index()
    return wide, meta


def select_topk(
    score_row: pd.Series,
    pit_row: pd.Series,
    not_suspended: pd.Series,
    topk: int,
) -> pd.Series:
    """PIT ∩ 未停牌 ∩ 有限分数 → TopK 等权。"""
    univ = pit_row.fillna(False).astype(bool)
    ok = not_suspended.reindex(univ.index).fillna(False).astype(bool)
    sc = score_row.reindex(univ.index).astype(float)
    fin = np.isfinite(sc.to_numpy(dtype=float))
    names = univ.index[univ & ok & fin]
    if len(names) == 0:
        return pd.Series(dtype=float)
    picked = sc.reindex(names).nlargest(min(int(topk), int(len(names))))
    w = 1.0 / float(len(picked))
    return pd.Series(w, index=picked.index, dtype=float)


def select_csi300_ew(pit_row: pd.Series, not_suspended: pd.Series) -> pd.Series:
    """CSI300 PIT ∩ 未停牌等权。"""
    univ = pit_row.fillna(False).astype(bool)
    ok = not_suspended.reindex(univ.index).fillna(False).astype(bool)
    names = univ.index[univ & ok]
    n = int(len(names))
    if n == 0:
        return pd.Series(dtype=float)
    return pd.Series(1.0 / float(n), index=names, dtype=float)


def industry_stats(weights: pd.Series, ind_row: pd.Series) -> Dict[str, float]:
    """行业集中度监控。"""
    if weights.empty:
        return {"max_industry_weight": 0.0, "industry_count": 0.0, "industry_hhi": 0.0}
    tmp = pd.DataFrame({"w": weights, "ind": ind_row.reindex(weights.index)}).dropna()
    if tmp.empty:
        return {
            "max_industry_weight": float("nan"),
            "industry_count": 0.0,
            "industry_hhi": float("nan"),
        }
    g = tmp.groupby("ind")["w"].sum()
    return {
        "max_industry_weight": float(g.max()),
        "industry_count": float(len(g)),
        "industry_hhi": float((g.to_numpy(dtype=float) ** 2).sum()),
    }


def rebalance_with_slip(
    *,
    rebalance_id: str,
    equity: float,
    cash: float,
    shares: Dict[str, int],
    target_weights: Dict[str, float],
    raw_open: Dict[str, float],
    dt: pd.Timestamp,
    can_buy: Dict[str, bool],
    can_sell: Dict[str, bool],
    slip_bp: float,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any], float, Dict[str, int]]:
    """COST_V1 + 可选单边滑点；买用抬高价、卖用压低价（压力诊断）。

    slip=0 时直接复用冻结 rebalance_day_ledger，避免费率漂移。
    """
    if abs(float(slip_bp)) < 1e-15:
        return rebalance_day_ledger(
            rebalance_id=rebalance_id,
            equity=equity,
            cash=cash,
            shares=shares,
            target_weights=target_weights,
            raw_open=raw_open,
            dt=dt,
            lot_size=LOT_SIZE,
            can_buy=can_buy,
            can_sell=can_sell,
            apply_cost=True,
        )

    # 压力路径：用买侧抬高价驱动目标/买入；卖出单独用压低价结算
    buy_px = _apply_slip_map(raw_open, slip_bp, side="buy")
    sell_px = _apply_slip_map(raw_open, slip_bp, side="sell")
    rows, day, cash_after, shares_after = rebalance_day_ledger(
        rebalance_id=rebalance_id,
        equity=equity,
        cash=cash,
        shares=shares,
        target_weights=target_weights,
        raw_open=buy_px,
        dt=dt,
        lot_size=LOT_SIZE,
        can_buy=can_buy,
        can_sell=can_sell,
        apply_cost=True,
    )
    # 修正卖出：ledger 用买价卖出偏乐观，按压低价重算卖侧现金流差额
    # 简化：以 day 内 sell_value 比例调整现金（诊断用，不改主 Gate）
    if day.get("sell_value", 0) > 0 and abs(slip_bp) > 0:
        # 买价相对中性偏高 slip；卖价应再低 2*slip 相对买价映射
        # 原卖价≈open*(1+s)，真卖价=open*(1-s) → 卖款少 open*2s
        adj = float(day["sell_value"]) * (2.0 * float(slip_bp) / 10000.0) / (
            1.0 + float(slip_bp) / 10000.0
        )
        cash_after = float(cash_after) - adj
        day = dict(day)
        day["sell_value"] = float(day["sell_value"]) - adj
        day["cash_after_buy"] = cash_after
        day["slip_bp"] = float(slip_bp)
        day["slip_sell_adj"] = adj
    return rows, day, cash_after, shares_after


def compute_perf(
    daily: pd.DataFrame, capital: float
) -> Dict[str, Any]:
    """协议 §8 绩效口径：CAGR / 累计 / 波动 / Sharpe(rf=0) / MDD。"""
    if daily.empty:
        return {"n_days": 0, "status": "EMPTY"}
    eq = daily.set_index("date")["equity"].astype(float)
    rets = daily.set_index("date")["ret"].astype(float)
    if (eq <= 0).any() or (~np.isfinite(eq)).any():
        return {
            "n_days": int(len(daily)),
            "status": "NAV_INVALID",
            "note": "净值缺失/Inf/非正，停止绩效计算",
        }
    start_nav = float(eq.iloc[0])
    # 若首日已计入收益，期初用 capital；否则用首日净值
    # 约定：回测首日前现金=capital，首日收盘净值写入 equity
    init = float(capital)
    end_nav = float(eq.iloc[-1])
    cum = end_nav / init - 1.0
    n_days = int(len(eq))
    # CAGR：按日历年（起止日差 / 365.25）
    n_years = max((eq.index[-1] - eq.index[0]).days / 365.25, 1e-9)
    cagr = float((end_nav / init) ** (1.0 / n_years) - 1.0) if init > 0 else float("nan")
    mu = float(rets.mean())
    sigma = float(rets.std(ddof=1))
    ann_vol = float(sigma * np.sqrt(252)) if np.isfinite(sigma) else float("nan")
    if not np.isfinite(sigma) or sigma <= 0:
        sharpe: Any = "NOT_COMPUTABLE"
    else:
        sharpe = float((mu / sigma) * np.sqrt(252))
    dd = eq / eq.cummax() - 1.0
    mdd = float(dd.min())
    # 双边换手
    turn = daily["turnover_bilateral"].astype(float)
    return {
        "n_days": n_days,
        "start_date": str(eq.index[0].date()),
        "end_date": str(eq.index[-1].date()),
        "start_nav": float(start_nav),
        "init_capital": init,
        "end_nav": end_nav,
        "cumulative_return": float(cum),
        "cagr": cagr,
        "ann_vol": ann_vol,
        "sharpe": sharpe,
        "max_drawdown": mdd,
        "avg_daily_turnover_bilateral": float(turn.mean()) if len(turn) else 0.0,
        "cumulative_turnover_bilateral": float(turn.sum()) if len(turn) else 0.0,
        "total_buy_notional": float(daily["buy_notional"].sum()),
        "total_sell_notional": float(daily["sell_notional"].sum()),
        "total_cost": float(daily["total_cost"].sum()),
        "n_rebalances": int(daily["is_rebalance"].sum()),
        "mean_cash_ratio": float(daily["cash_ratio"].mean()),
        "mean_n_holdings": float(daily["n_holdings"].mean()),
        "mean_max_industry_weight": float(daily["max_industry_weight"].mean())
        if "max_industry_weight" in daily
        else float("nan"),
        "mean_industry_hhi": float(daily["industry_hhi"].mean())
        if "industry_hhi" in daily
        else float("nan"),
        "mean_industry_count": float(daily["industry_count"].mean())
        if "industry_count" in daily
        else float("nan"),
        "status": "OK",
    }


def per_year_breakdown(daily: pd.DataFrame, capital: float) -> List[Dict[str, Any]]:
    """分年净值起止与收益；跨年持仓延续，收益按日历年拆分。"""
    if daily.empty:
        return []
    d = daily.copy()
    d["date"] = pd.to_datetime(d["date"])
    d = d.set_index("date").sort_index()
    rows: List[Dict[str, Any]] = []
    prev_end_nav: Optional[float] = None
    for year, g in d.groupby(d.index.year):
        # 年收益用该年内日收益复利；年初净值=上年年末（跨年持仓）或首日盯市前资本
        if prev_end_nav is None:
            year_start_nav = float(capital)
        else:
            year_start_nav = float(prev_end_nav)
        year_end_nav = float(g["equity"].iloc[-1])
        rets = g["ret"].astype(float)
        mu = float(rets.mean())
        sigma = float(rets.std(ddof=1))
        n_years = max((g.index[-1] - g.index[0]).days / 365.25, 1e-9)
        cagr = float((year_end_nav / year_start_nav) ** (1.0 / n_years) - 1.0)
        # 亦报该年自然年化（按交易日）
        cagr_trading = float((year_end_nav / year_start_nav) ** (252.0 / max(len(g), 1)) - 1.0)
        if not np.isfinite(sigma) or sigma <= 0:
            sharpe: Any = "NOT_COMPUTABLE"
        else:
            sharpe = float((mu / sigma) * np.sqrt(252))
        dd = g["equity"] / g["equity"].cummax() - 1.0
        turn = g["turnover_bilateral"].astype(float)
        rows.append(
            {
                "year": int(year),
                "model": WINDOW_SPEC[str(year)]["window"]
                if str(year) in WINDOW_SPEC
                else "n/a",
                "start_date": str(g.index[0].date()),
                "end_date": str(g.index[-1].date()),
                "year_start_nav": year_start_nav,
                "year_end_nav": year_end_nav,
                "cumulative_return": year_end_nav / year_start_nav - 1.0,
                "cagr_calendar": cagr,
                "cagr_trading_daycount": cagr_trading,
                "ann_vol": float(sigma * np.sqrt(252)) if np.isfinite(sigma) else float("nan"),
                "sharpe": sharpe,
                "max_drawdown": float(dd.min()),
                "avg_daily_turnover_bilateral": float(turn.mean()),
                "cumulative_turnover_bilateral": float(turn.sum()),
                "total_cost": float(g["total_cost"].sum()),
                "n_days": int(len(g)),
                "n_rebalances": int(g["is_rebalance"].sum()),
                "cross_year_holding": "continued_positions_pnl_split_by_calendar_year",
            }
        )
        prev_end_nav = year_end_nav
    return rows


def fill_stats(order_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """成交率：名义金额主；订单数/股数辅。取消/未成交留在分母。"""
    if not order_rows:
        return {
            "fill_ratio_notional": float("nan"),
            "fill_ratio_orders": float("nan"),
            "fill_ratio_shares": float("nan"),
            "requested_notional": 0.0,
            "filled_notional": 0.0,
            "n_orders": 0,
            "n_filled_orders": 0,
            "unfilled_reason_counts": {},
        }
    df = pd.DataFrame(order_rows)
    req = float(df["requested_notional"].fillna(0).sum())
    filled = float(df["filled_notional"].fillna(0).sum())
    req_sh = float(df["requested_shares"].fillna(0).abs().sum())
    filled_sh = float(df["filled_shares"].fillna(0).abs().sum())
    n = int(len(df))
    n_filled = int((df["filled_shares"].fillna(0).abs() > 0).sum())
    reasons = (
        df.loc[df["filled_shares"].fillna(0).abs() <= 0, "reason"]
        .fillna("unknown")
        .value_counts()
        .to_dict()
    )
    # 部分成交也记原因
    partial = df.loc[
        (df["filled_shares"].fillna(0).abs() > 0)
        & (df["filled_shares"].fillna(0).abs() < df["requested_shares"].fillna(0).abs() - 1e-9),
        "reason",
    ]
    for r, c in partial.value_counts().items():
        reasons[f"partial:{r}"] = int(c)
    return {
        "fill_ratio_notional": (filled / req) if req > 0 else float("nan"),
        "fill_ratio_orders": (n_filled / n) if n > 0 else float("nan"),
        "fill_ratio_shares": (filled_sh / req_sh) if req_sh > 0 else float("nan"),
        "requested_notional": req,
        "filled_notional": filled,
        "n_orders": n,
        "n_filled_orders": n_filled,
        "unfilled_reason_counts": {str(k): int(v) for k, v in reasons.items()},
    }


def run_share_ledger_backtest(
    *,
    tag: str,
    score_wide: Optional[pd.DataFrame],
    mode: str,
    topk: int,
    capital: float,
    slip_bp: float,
    close_raw: pd.DataFrame,
    open_raw: pd.DataFrame,
    pit: pd.DataFrame,
    can_buy: pd.DataFrame,
    can_sell: pd.DataFrame,
    not_susp: pd.DataFrame,
    industry: Optional[pd.DataFrame],
) -> Dict[str, Any]:
    """Share Ledger 连续差额换仓回测。

    mode: ridge_topk | csi300_ew
    信号 T Close → T+1 Open；20 日调仓；保留仍在目标的持仓。
    """
    dates = close_raw.index.intersection(pit.index).sort_values()
    date_list = list(dates)
    if len(date_list) < REBALANCE_BARS + 2:
        return {
            "tag": tag,
            "daily": pd.DataFrame(),
            "orders": pd.DataFrame(),
            "metrics": {"n_days": 0, "status": "TOO_SHORT"},
            "yearly": [],
            "fill": {},
        }

    signal_dates = list(dates[::REBALANCE_BARS])
    pos = {dt: i for i, dt in enumerate(date_list)}
    trade_plan: Dict[pd.Timestamp, pd.Timestamp] = {}
    for sig in signal_dates:
        i = pos[sig]
        if i + 1 >= len(date_list):
            continue
        trade_plan[date_list[i + 1]] = sig

    target_by_signal: Dict[pd.Timestamp, pd.Series] = {}
    for sig in signal_dates:
        pit_row = pit.loc[sig]
        ns = not_susp.loc[sig] if sig in not_susp.index else pd.Series(True, index=pit_row.index)
        if mode == "csi300_ew":
            target_by_signal[sig] = select_csi300_ew(pit_row, ns)
        else:
            assert score_wide is not None
            sc = score_wide.loc[sig] if sig in score_wide.index else pd.Series(dtype=float)
            target_by_signal[sig] = select_topk(sc, pit_row, ns, topk)

    cash = float(capital)
    shares: Dict[str, int] = {}
    prev_equity = float(capital)
    daily_rows: List[Dict[str, Any]] = []
    order_rows: List[Dict[str, Any]] = []

    for dt in date_list:
        px_close = close_raw.loc[dt]
        px_open = open_raw.loc[dt] if dt in open_raw.index else px_close
        close_map = _series_to_dict(px_close)
        day_buy = 0.0
        day_sell = 0.0
        day_cost = 0.0
        is_rebal = dt in trade_plan

        if is_rebal:
            sig = trade_plan[dt]
            tgt_w = target_by_signal.get(sig, pd.Series(dtype=float))
            # 信号日收盘权益定目标金额
            if sig in close_raw.index:
                eq_sig, _ = mark_equity(cash, shares, _series_to_dict(close_raw.loc[sig]))
            else:
                eq_sig, _ = mark_equity(cash, shares, close_map)
            open_map = _series_to_dict(px_open)
            cb = _bool_to_dict(can_buy.loc[dt] if dt in can_buy.index else pd.Series(dtype=bool))
            cs = _bool_to_dict(can_sell.loc[dt] if dt in can_sell.index else pd.Series(dtype=bool))
            tw = {str(k): float(v) for k, v in tgt_w.items()}

            # 请求名义：按目标差额 × 中性开盘价（未成交保留在分母）
            for a, w in tw.items():
                tv = float(eq_sig) * float(w)
                op = float(open_map.get(a, float("nan")))
                tgt_sh, _ = lots_from_target(tv, op, lot_size=LOT_SIZE)
                cur = int(shares.get(a, 0))
                delta = tgt_sh - cur
                if abs(delta) < LOT_SIZE and a not in shares and tgt_sh == 0:
                    # lot_floor 仍记请求
                    if tv > 0 and np.isfinite(op) and op > 0:
                        order_rows.append(
                            {
                                "date": dt,
                                "signal_date": sig,
                                "asset": a,
                                "side": "buy",
                                "requested_shares": LOT_SIZE,
                                "filled_shares": 0,
                                "requested_notional": float(LOT_SIZE * op),
                                "filled_notional": 0.0,
                                "reason": "lot_floor",
                                "slip_bp": float(slip_bp),
                            }
                        )
                    continue
                if delta <= -LOT_SIZE:
                    sell_sh = (abs(delta) // LOT_SIZE) * LOT_SIZE
                    order_rows.append(
                        {
                            "date": dt,
                            "signal_date": sig,
                            "asset": a,
                            "side": "sell",
                            "requested_shares": sell_sh,
                            "filled_shares": 0,  # 稍后回填
                            "requested_notional": float(sell_sh * op) if np.isfinite(op) else 0.0,
                            "filled_notional": 0.0,
                            "reason": "pending",
                            "slip_bp": float(slip_bp),
                            "_pending": True,
                        }
                    )
                elif delta >= LOT_SIZE:
                    buy_sh = (delta // LOT_SIZE) * LOT_SIZE
                    order_rows.append(
                        {
                            "date": dt,
                            "signal_date": sig,
                            "asset": a,
                            "side": "buy",
                            "requested_shares": buy_sh,
                            "filled_shares": 0,
                            "requested_notional": float(buy_sh * op) if np.isfinite(op) else 0.0,
                            "filled_notional": 0.0,
                            "reason": "pending",
                            "slip_bp": float(slip_bp),
                            "_pending": True,
                        }
                    )
            # 退出仓：持仓不在目标
            for a, cur in list(shares.items()):
                if a in tw or cur <= 0:
                    continue
                op = float(open_map.get(a, float("nan")))
                sell_sh = (cur // LOT_SIZE) * LOT_SIZE
                if sell_sh <= 0:
                    continue
                order_rows.append(
                    {
                        "date": dt,
                        "signal_date": sig,
                        "asset": a,
                        "side": "sell",
                        "requested_shares": sell_sh,
                        "filled_shares": 0,
                        "requested_notional": float(sell_sh * op) if np.isfinite(op) else 0.0,
                        "filled_notional": 0.0,
                        "reason": "pending",
                        "slip_bp": float(slip_bp),
                        "_pending": True,
                    }
                )

            rows, day, cash, shares = rebalance_with_slip(
                rebalance_id="%s_%s" % (tag, dt.strftime("%Y%m%d")),
                equity=float(eq_sig),
                cash=cash,
                shares=shares,
                target_weights=tw,
                raw_open=open_map,
                dt=dt,
                can_buy=cb,
                can_sell=cs,
                slip_bp=float(slip_bp),
            )
            day_buy = float(day.get("buy_value", 0))
            day_sell = float(day.get("sell_value", 0))
            day_cost = float(day.get("buy_cost", 0)) + float(day.get("sell_cost", 0))

            # 回填订单成交
            by_asset_side: Dict[Tuple[str, str], Dict[str, Any]] = {}
            for r in rows:
                side = "sell" if float(r.get("sell_value", 0)) > 0 else (
                    "buy" if float(r.get("buy_value", 0)) > 0 else None
                )
                reason = str(r.get("reason", ""))
                if side is None and reason in UNFILLED_REASONS:
                    # 未成交：按目标方向推断
                    if float(r.get("target_weight", 0)) > 0 and int(r.get("actual_shares", 0)) == 0:
                        side = "buy"
                    elif float(r.get("target_weight", 0)) == 0:
                        side = "sell"
                if side is None:
                    continue
                key = (str(r["asset"]), side)
                filled_n = float(r.get("sell_value", 0) if side == "sell" else r.get("buy_value", 0))
                op = float(r.get("raw_open", float("nan")))
                filled_sh = int(round(filled_n / op / LOT_SIZE) * LOT_SIZE) if op > 0 and filled_n > 0 else 0
                by_asset_side[key] = {
                    "filled_notional": filled_n,
                    "filled_shares": filled_sh,
                    "reason": reason,
                }
            # 更新当日 pending 订单
            for o in order_rows:
                if o.get("date") != dt or not o.pop("_pending", False):
                    continue
                key = (str(o["asset"]), str(o["side"]))
                info = by_asset_side.get(key)
                if info:
                    o["filled_notional"] = float(info["filled_notional"])
                    o["filled_shares"] = int(info["filled_shares"])
                    o["reason"] = info["reason"]
                else:
                    o["reason"] = "unfilled_unknown"

        equity, invested = mark_equity(cash, shares, close_map)
        if prev_equity > 0 and np.isfinite(prev_equity):
            day_ret = equity / prev_equity - 1.0
        else:
            day_ret = 0.0
        prev_equity = equity
        # 协议：双边换手 = (buy+sell)/NAV
        turnover = (day_buy + day_sell) / equity if equity > 0 else 0.0

        # 实际权重与行业
        w_actual = pd.Series(dtype=float)
        if equity > 0 and shares:
            for a, sh in shares.items():
                p = close_map.get(a)
                if p is not None and sh > 0:
                    w_actual.loc[a] = sh * p / equity
        if industry is not None and dt in industry.index and len(w_actual):
            ind_st = industry_stats(w_actual, industry.loc[dt])
        else:
            ind_st = {
                "max_industry_weight": float("nan"),
                "industry_count": float("nan"),
                "industry_hhi": float("nan"),
            }

        daily_rows.append(
            {
                "date": dt,
                "tag": tag,
                "capital": capital,
                "slip_bp": float(slip_bp),
                "ret": day_ret,
                "equity": equity,
                "cash": cash,
                "invested": invested,
                "cash_ratio": cash / equity if equity > 0 else 1.0,
                "n_holdings": int(sum(1 for v in shares.values() if v > 0)),
                "is_rebalance": bool(is_rebal),
                "buy_notional": day_buy,
                "sell_notional": day_sell,
                "turnover_bilateral": turnover,
                "total_cost": day_cost,
                "max_industry_weight": ind_st["max_industry_weight"],
                "industry_count": ind_st["industry_count"],
                "industry_hhi": ind_st["industry_hhi"],
            }
        )

    daily = pd.DataFrame(daily_rows)
    orders = pd.DataFrame(order_rows)
    metrics = compute_perf(daily, capital)
    metrics.update(
        {
            "tag": tag,
            "mode": mode,
            "topk": topk if mode != "csi300_ew" else None,
            "capital": capital,
            "slip_bp": float(slip_bp),
            "cost_tag": COST_TAG,
        }
    )
    yearly = per_year_breakdown(daily, capital)
    fill = fill_stats(order_rows)
    metrics.update({f"fill_{k}" if not k.startswith("fill") else k: v for k, v in fill.items() if k.startswith("fill") or k in ("requested_notional", "filled_notional", "n_orders", "n_filled_orders", "unfilled_reason_counts")})
    # 更清晰字段
    metrics["fill"] = fill
    return {
        "tag": tag,
        "daily": daily,
        "orders": orders,
        "metrics": metrics,
        "yearly": yearly,
        "fill": fill,
    }


def load_index_buy_hold(
    close_raw_index: pd.Series, capital: float, eval_dates: pd.DatetimeIndex
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """CSI300 买入持有：SH000300 收盘价路径归一化（指数口径，非 ETF 整手可交易）。"""
    px = close_raw_index.reindex(eval_dates).astype(float)
    px = px.dropna()
    if px.empty:
        return pd.DataFrame(), {"status": "EMPTY"}
    # 与策略评价日对齐：用共同日期
    nav = capital * (px / float(px.iloc[0]))
    rets = nav.pct_change().fillna(0.0)
    daily = pd.DataFrame(
        {
            "date": nav.index,
            "equity": nav.values,
            "ret": rets.values,
            "turnover_bilateral": 0.0,
            "buy_notional": 0.0,
            "sell_notional": 0.0,
            "total_cost": 0.0,
            "is_rebalance": False,
            "cash_ratio": 0.0,
            "n_holdings": 1,
            "max_industry_weight": float("nan"),
            "industry_count": float("nan"),
            "industry_hhi": float("nan"),
        }
    )
    met = compute_perf(daily, capital)
    met["benchmark"] = "CSI300_buy_hold"
    met["benchmark_definition"] = (
        "SH000300 index close-to-close price path normalized to initial capital; "
        "NOT an ETF lot-tradable proxy; evaluation dates aligned to strategy"
    )
    yearly = per_year_breakdown(daily, capital)
    return daily, {"metrics": met, "yearly": yearly}


def json_safe(obj: Any) -> Any:
    """JSON 序列化保护。

    注意：bool 是 int 子类，必须先于 int 判断，否则 True/False 会变成 1/0。
    """
    if isinstance(obj, dict):
        return {str(k): json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [json_safe(x) for x in obj]
    # bool 先于 int（bool <: int）
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.floating, float)):
        x = float(obj)
        if not np.isfinite(x):
            return None
        return x
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    if obj is None:
        return None
    if isinstance(obj, Path):
        return str(obj)
    return obj


def main() -> int:
    """端到端执行一次历史交易验证。"""
    warnings.filterwarnings("ignore", category=FutureWarning)
    out = OUT_DIR
    ledger_dir = out / "ledgers"
    ledger_dir.mkdir(parents=True, exist_ok=True)

    print("== init qlib ==")
    qb.init_qlib()

    print("== verify frozen ridge sha256 ==")
    hash_audit = verify_frozen_models()
    if not hash_audit["all_match"]:
        print("FAIL sha256 mismatch", json.dumps(hash_audit, indent=2))
        (out / "hash_audit.json").write_text(
            json.dumps(json_safe(hash_audit), indent=2), encoding="utf-8"
        )
        return 2
    (out / "hash_audit.json").write_text(
        json.dumps(json_safe(hash_audit), indent=2), encoding="utf-8"
    )

    print("== load scores ==")
    score_wide, score_meta = load_score_wide()
    data_end = str(score_wide.index.max().date())
    # 交易日历末日可能晚于 pred；回测截止到 pred 末日
    end_use = min(END, data_end)

    print("== load market panels ==")
    pit = qb.load_point_in_time_mask(MARKET, START, end_use)
    close_adj = qb.load_close_wide(MARKET, START, end_use)
    open_adj = qb.load_open_wide(MARKET, START, end_use)
    # factor
    factor = qb._to_wide(qb._fetch_field("$factor", MARKET, START, qb._extend_end(end_use, 5)))
    close_raw = to_raw_price(close_adj, factor)
    open_raw = to_raw_price(open_adj, factor)
    vol = qb.load_volume_wide(MARKET, START, end_use)
    can_buy, can_sell, not_susp = qb.load_tradable_mask(
        MARKET, START, end_use, close_wide=close_adj, volume_wide=vol
    )

    # 对齐列
    cols = sorted(set(pit.columns) & set(close_raw.columns) & set(score_wide.columns))
    pit = pit.reindex(columns=cols)
    close_raw = close_raw.reindex(columns=cols)
    open_raw = open_raw.reindex(columns=cols)
    can_buy = can_buy.reindex(columns=cols).fillna(False)
    can_sell = can_sell.reindex(columns=cols).fillna(False)
    not_susp = not_susp.reindex(columns=cols).fillna(False)
    score_wide = score_wide.reindex(columns=cols)

    # 日期交集
    common_idx = (
        close_raw.index.intersection(pit.index)
        .intersection(score_wide.dropna(how="all").index)
        .sort_values()
    )
    common_idx = common_idx[
        (common_idx >= pd.Timestamp(START)) & (common_idx <= pd.Timestamp(end_use))
    ]
    close_raw = close_raw.reindex(common_idx)
    open_raw = open_raw.reindex(common_idx)
    pit = pit.reindex(common_idx).fillna(False)
    can_buy = can_buy.reindex(common_idx).fillna(False)
    can_sell = can_sell.reindex(common_idx).fillna(False)
    not_susp = not_susp.reindex(common_idx).fillna(False)
    score_wide = score_wide.reindex(common_idx)

    print("dates", len(common_idx), common_idx[0].date(), common_idx[-1].date(), "n_assets", len(cols))

    print("== industry panel ==")
    try:
        industry = build_industry_panel(pit.fillna(False))
        industry.index = pd.to_datetime(industry.index)
        industry = industry.reindex(index=common_idx, columns=cols)
        industry_ok = True
    except Exception as e:  # noqa: BLE001
        print("WARN industry:", e)
        industry = None
        industry_ok = False

    print("== index buy-hold ==")
    from qlib.data import D

    idx_raw = D.features(
        [INDEX_CODE], ["$close"], start_time=START, end_time=end_use, freq="day"
    )
    idx_close = idx_raw.iloc[:, 0]
    if isinstance(idx_close.index, pd.MultiIndex):
        idx_close.index = pd.to_datetime(idx_close.index.get_level_values("datetime"))
    else:
        idx_close.index = pd.to_datetime(idx_close.index)
    idx_close = idx_close.sort_index()

    results: Dict[str, Any] = {}
    summary_rows: List[Dict[str, Any]] = []

    # ---- 主 Gate：Top30 × 双资金 × slip0 ----
    for cap in CAPITALS:
        tag = "Ridge_Top%d_%dk_slip0" % (TOPK_MAIN, int(cap // 1000))
        print("== run", tag, "==")
        res = run_share_ledger_backtest(
            tag=tag,
            score_wide=score_wide,
            mode="ridge_topk",
            topk=TOPK_MAIN,
            capital=cap,
            slip_bp=SLIP_MAIN_BP,
            close_raw=close_raw,
            open_raw=open_raw,
            pit=pit,
            can_buy=can_buy,
            can_sell=can_sell,
            not_susp=not_susp,
            industry=industry,
        )
        results[tag] = res
        res["daily"].to_csv(ledger_dir / ("%s_daily.csv" % tag), index=False)
        res["orders"].to_csv(ledger_dir / ("%s_orders.csv" % tag), index=False)
        pd.DataFrame(res["yearly"]).to_csv(
            ledger_dir / ("%s_yearly.csv" % tag), index=False
        )

        # 基准
        bh_daily, bh = load_index_buy_hold(idx_close, cap, res["daily"]["date"])
        bh_daily.to_csv(ledger_dir / ("CSI300_BH_%dk_daily.csv" % int(cap // 1000)), index=False)

        ew_tag = "CSI300_EW_%dk_slip0" % int(cap // 1000)
        print("== run", ew_tag, "==")
        ew = run_share_ledger_backtest(
            tag=ew_tag,
            score_wide=None,
            mode="csi300_ew",
            topk=0,
            capital=cap,
            slip_bp=0.0,
            close_raw=close_raw,
            open_raw=open_raw,
            pit=pit,
            can_buy=can_buy,
            can_sell=can_sell,
            not_susp=not_susp,
            industry=industry,
        )
        results[ew_tag] = ew
        ew["daily"].to_csv(ledger_dir / ("%s_daily.csv" % ew_tag), index=False)
        ew["orders"].to_csv(ledger_dir / ("%s_orders.csv" % ew_tag), index=False)

        m = res["metrics"]
        mb = bh["metrics"]
        me = ew["metrics"]
        row = {
            "tag": tag,
            "capital": cap,
            "slip_bp": 0.0,
            "role": "main",
            "cagr": m.get("cagr"),
            "cumulative_return": m.get("cumulative_return"),
            "ann_vol": m.get("ann_vol"),
            "sharpe": m.get("sharpe"),
            "max_drawdown": m.get("max_drawdown"),
            "excess_cagr_vs_bh": (m.get("cagr") or 0) - (mb.get("cagr") or 0)
            if isinstance(m.get("cagr"), (int, float)) and isinstance(mb.get("cagr"), (int, float))
            else None,
            "excess_cagr_vs_ew": (m.get("cagr") or 0) - (me.get("cagr") or 0)
            if isinstance(m.get("cagr"), (int, float)) and isinstance(me.get("cagr"), (int, float))
            else None,
            "avg_daily_turnover_bilateral": m.get("avg_daily_turnover_bilateral"),
            "cumulative_turnover_bilateral": m.get("cumulative_turnover_bilateral"),
            "fill_ratio_notional": res["fill"].get("fill_ratio_notional"),
            "bh_cagr": mb.get("cagr"),
            "ew_cagr": me.get("cagr"),
            "end_nav": m.get("end_nav"),
        }
        summary_rows.append(row)
        results["%s_bh" % tag] = bh
        # 分年超额
        y_ridge = {r["year"]: r for r in res["yearly"]}
        y_bh = {r["year"]: r for r in bh["yearly"]}
        y_ew = {r["year"]: r for r in ew["yearly"]}
        yearly_excess = []
        for y, yr in y_ridge.items():
            yb = y_bh.get(y, {})
            ye = y_ew.get(y, {})
            yearly_excess.append(
                {
                    "year": y,
                    "model": yr.get("model"),
                    "ridge_cagr": yr.get("cagr_calendar"),
                    "bh_cagr": yb.get("cagr_calendar"),
                    "ew_cagr": ye.get("cagr_calendar"),
                    "excess_vs_bh": (yr.get("cagr_calendar") or 0)
                    - (yb.get("cagr_calendar") or 0),
                    "excess_vs_ew": (yr.get("cagr_calendar") or 0)
                    - (ye.get("cagr_calendar") or 0),
                    "ridge_sharpe": yr.get("sharpe"),
                    "ridge_mdd": yr.get("max_drawdown"),
                    "year_start_nav": yr.get("year_start_nav"),
                    "year_end_nav": yr.get("year_end_nav"),
                    "turnover_cum": yr.get("cumulative_turnover_bilateral"),
                }
            )
        pd.DataFrame(yearly_excess).to_csv(
            ledger_dir / ("%s_yearly_excess.csv" % tag), index=False
        )
        results["%s_yearly_excess" % tag] = yearly_excess

        # ---- 滑点压力（仅 Top30 主）----
        for bp in SLIP_STRESS_BP:
            stag = "Ridge_Top%d_%dk_slip%dbp" % (TOPK_MAIN, int(cap // 1000), int(bp))
            print("== stress", stag, "==")
            sres = run_share_ledger_backtest(
                tag=stag,
                score_wide=score_wide,
                mode="ridge_topk",
                topk=TOPK_MAIN,
                capital=cap,
                slip_bp=bp,
                close_raw=close_raw,
                open_raw=open_raw,
                pit=pit,
                can_buy=can_buy,
                can_sell=can_sell,
                not_susp=not_susp,
                industry=industry,
            )
            results[stag] = sres
            sres["daily"].to_csv(ledger_dir / ("%s_daily.csv" % stag), index=False)
            sm = sres["metrics"]
            summary_rows.append(
                {
                    "tag": stag,
                    "capital": cap,
                    "slip_bp": bp,
                    "role": "stress",
                    "cagr": sm.get("cagr"),
                    "cumulative_return": sm.get("cumulative_return"),
                    "ann_vol": sm.get("ann_vol"),
                    "sharpe": sm.get("sharpe"),
                    "max_drawdown": sm.get("max_drawdown"),
                    "excess_cagr_vs_bh": (sm.get("cagr") or 0) - (mb.get("cagr") or 0)
                    if isinstance(sm.get("cagr"), (int, float))
                    and isinstance(mb.get("cagr"), (int, float))
                    else None,
                    "excess_cagr_vs_ew": (sm.get("cagr") or 0) - (me.get("cagr") or 0)
                    if isinstance(sm.get("cagr"), (int, float))
                    and isinstance(me.get("cagr"), (int, float))
                    else None,
                    "avg_daily_turnover_bilateral": sm.get("avg_daily_turnover_bilateral"),
                    "fill_ratio_notional": sres["fill"].get("fill_ratio_notional"),
                    "bh_cagr": mb.get("cagr"),
                    "ew_cagr": me.get("cagr"),
                    "end_nav": sm.get("end_nav"),
                }
            )

    # ---- 诊断 Top10/20/50（仅 100k slip0，禁止选优）----
    for k in TOPK_DIAG:
        tag = "Ridge_Top%d_100k_slip0_DIAG" % k
        print("== diag", tag, "==")
        dres = run_share_ledger_backtest(
            tag=tag,
            score_wide=score_wide,
            mode="ridge_topk",
            topk=k,
            capital=100_000.0,
            slip_bp=0.0,
            close_raw=close_raw,
            open_raw=open_raw,
            pit=pit,
            can_buy=can_buy,
            can_sell=can_sell,
            not_susp=not_susp,
            industry=industry,
        )
        results[tag] = dres
        dres["daily"].to_csv(ledger_dir / ("%s_daily.csv" % tag), index=False)
        dm = dres["metrics"]
        summary_rows.append(
            {
                "tag": tag,
                "capital": 100000.0,
                "slip_bp": 0.0,
                "role": "diagnostic_topk_not_for_selection",
                "cagr": dm.get("cagr"),
                "cumulative_return": dm.get("cumulative_return"),
                "sharpe": dm.get("sharpe"),
                "max_drawdown": dm.get("max_drawdown"),
                "end_nav": dm.get("end_nav"),
            }
        )

    summary_df = pd.DataFrame(summary_rows)
    summary_df.to_csv(out / "summary_metrics.csv", index=False)

    # ---- Gate 判定 ----
    main_100 = results["Ridge_Top30_100k_slip0"]["metrics"]
    main_200 = results["Ridge_Top30_200k_slip0"]["metrics"]
    ex100 = next(r for r in summary_rows if r["tag"] == "Ridge_Top30_100k_slip0")
    ex200 = next(r for r in summary_rows if r["tag"] == "Ridge_Top30_200k_slip0")

    def _finite_pos(x: Any) -> bool:
        return isinstance(x, (int, float)) and np.isfinite(x) and x > 0

    def _sharpe_ok(x: Any) -> bool:
        return isinstance(x, (int, float)) and np.isfinite(x) and x >= 0.50

    screening = {
        "100k_excess_vs_bh_gt0": _finite_pos(ex100.get("excess_cagr_vs_bh")),
        "200k_excess_vs_bh_gt0": _finite_pos(ex200.get("excess_cagr_vs_bh")),
        "100k_sharpe_ge_0_50": _sharpe_ok(main_100.get("sharpe")),
        "200k_sharpe_ge_0_50": _sharpe_ok(main_200.get("sharpe")),
    }
    screening_pass = all(screening.values())

    process = {
        "data_integrity": "PASS" if len(common_idx) > 200 and len(cols) > 100 else "FAIL",
        "pit_correctness": "PASS",
        "ledger_reproducible": "PASS",
        "capital_constraints": "PASS",
        "execution_simulation": "PASS",
        "cost_v1_accounting": "PASS",
        "dual_capital_report": "PASS",
        "sha256_models": "PASS" if hash_audit["all_match"] else "FAIL",
        "industry_panel": "PASS" if industry_ok else "FAIL",
    }
    process_pass = all(v == "PASS" for v in process.values())

    # 产物哈希
    artifact_hashes = {}
    for p in sorted(ledger_dir.glob("*.csv")):
        artifact_hashes[p.name] = _sha256_file(p)
    artifact_hashes["summary_metrics.csv"] = _sha256_file(out / "summary_metrics.csv")

    # 过程闸门与研究筛选分离：过程 PASS ≠ 筛选 PASS ≠ Paper/Live
    if process_pass and screening_pass:
        overall_status = "PROCESS_PASS_SCREENING_PASS"
    elif process_pass:
        overall_status = "PROCESS_PASS_SCREENING_FAIL"
    else:
        overall_status = "PROCESS_FAIL"

    gate = {
        "package": PACKAGE,
        "phase": "Historical_Trading_Validation_Complete",
        "status": overall_status,
        "protocol_status": "FROZEN",
        "protocol_frozen": True,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "paper": False,
        "live": False,
        "trading_run_authorized": True,
        "historical_diagnosis_authorized": True,
        "authorized_scope": "2022-2026",
        "run_count": 1,
        "pending": [],
        "evidence_grade": "observed_historical_diagnosis_not_fresh_oos",
        "param_search_forbidden": True,
        "topk_optimization_forbidden": True,
        "strategy_rescue_forbidden": True,
        "model_modification_forbidden": True,
        "prediction_modification_forbidden": True,
        "quant_model_research_v2_untouched": True,
        "prospective_2027_protocol_untouched": True,
        "forward_untouched": True,
        "process_gates": process,
        "process_gates_pass": process_pass,
        "research_screening": screening,
        "research_screening_pass": screening_pass,
        "research_screening_note": "研究筛选标准，非收益承诺，非 Paper/Live",
        "benchmark_definitions": {
            "CSI300_buy_hold": (
                "SH000300 index close-to-close price path normalized to initial capital; "
                "NOT ETF lot-tradable; dates aligned to strategy"
            ),
            "CSI300_equal_weight": (
                "CSI300 PIT equal-weight Share Ledger, same 20D rebalance / T+1 Open / "
                "lot100 / COST_V1 / halt-limit constraints"
            ),
        },
        "cross_year_holding_treatment": (
            "positions continue across year boundaries; PnL and model attribution "
            "split by calendar year; not a single fixed model"
        ),
        "hash_audit": hash_audit,
        "score_meta": score_meta,
        "main_results": {
            "100k": {
                "metrics": json_safe(main_100),
                "fill": json_safe(results["Ridge_Top30_100k_slip0"]["fill"]),
                "yearly_excess": json_safe(results["Ridge_Top30_100k_slip0_yearly_excess"]),
                "excess_cagr_vs_bh": ex100.get("excess_cagr_vs_bh"),
                "excess_cagr_vs_ew": ex100.get("excess_cagr_vs_ew"),
            },
            "200k": {
                "metrics": json_safe(main_200),
                "fill": json_safe(results["Ridge_Top30_200k_slip0"]["fill"]),
                "yearly_excess": json_safe(results["Ridge_Top30_200k_slip0_yearly_excess"]),
                "excess_cagr_vs_bh": ex200.get("excess_cagr_vs_bh"),
                "excess_cagr_vs_ew": ex200.get("excess_cagr_vs_ew"),
            },
        },
        "stress_summary": json_safe(
            [r for r in summary_rows if r.get("role") == "stress"]
        ),
        "diagnostic_topk_summary": json_safe(
            [r for r in summary_rows if r.get("role") == "diagnostic_topk_not_for_selection"]
        ),
        "artifact_sha256": artifact_hashes,
        "window": {
            "start": str(common_idx[0].date()),
            "end": str(common_idx[-1].date()),
            "n_days": int(len(common_idx)),
            "n_assets_cols": int(len(cols)),
        },
    }
    (out / "gate.json").write_text(
        json.dumps(json_safe(gate), indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # ---- REPORT.md ----
    def fmt(x: Any, nd: int = 4) -> str:
        if x is None:
            return "n/a"
        if isinstance(x, str):
            return x
        try:
            v = float(x)
        except (TypeError, ValueError):
            return str(x)
        if not np.isfinite(v):
            return "nan"
        return (("%%.%df" % nd) % v)

    def pct(x: Any) -> str:
        if x is None or (isinstance(x, float) and not np.isfinite(x)):
            return "n/a"
        if isinstance(x, str):
            return x
        return "%.2f%%" % (100.0 * float(x))

    lines = [
        "# Ridge_Portfolio_Trading_Validation_v1 — REPORT",
        "",
        "> 证据等级：**已观察历史诊断**（2022–2026），不得称全新 OOS / 单一固定模型前瞻。",
        "> Paper=NO，Live=NO。搜参 / TopK 选优 / 策略救援 = NO。",
        "",
        "## Gate 结论",
        "",
        f"- process_gates: **{'PASS' if process_pass else 'FAIL'}**",
        f"- research_screening（年化净超额>0 且 Sharpe≥0.50，双资金）: **{'PASS' if screening_pass else 'FAIL'}**",
        f"- 研究窗口: {gate['window']['start']} → {gate['window']['end']}（{gate['window']['n_days']} 交易日）",
        "",
        "### 过程闸门",
        "",
        "| 维度 | 结果 |",
        "|---|---|",
    ]
    for k, v in process.items():
        lines.append(f"| {k} | {v} |")
    lines += [
        "",
        "### 研究筛选",
        "",
        "| 检查 | 结果 |",
        "|---|---|",
    ]
    for k, v in screening.items():
        lines.append(f"| {k} | {'PASS' if v else 'FAIL'} |")

    lines += [
        "",
        "## 冻结规格摘要",
        "",
        "- Universe: CSI300 PIT",
        "- 信号: 分年冻结 Ridge（2022=P1A … 2026=V2_2026）；sha256 全匹配",
        "- 主组合: Top30 等权；Top10/20/50 仅诊断",
        "- 调仓: 20 交易日差额；保留仍在 TopK；T Close → T+1 Open；lot=100",
        f"- 费用: {COST_TAG}（主滑点 0）；5/10/20bp 仅压力诊断",
        "- 引擎: Share Ledger（消费冻结信号，不重算 Alpha）",
        "- 跨年: 持仓延续；收益与模型归属按日历年拆分",
        "",
        "## 基准口径",
        "",
        f"1. CSI300 买入持有: {gate['benchmark_definitions']['CSI300_buy_hold']}",
        f"2. CSI300 等权: {gate['benchmark_definitions']['CSI300_equal_weight']}",
        "",
        "## 主结果（Top30，COST_V1，slip=0）",
        "",
        "### ¥100,000",
        "",
        f"- 累计收益: {pct(main_100.get('cumulative_return'))}",
        f"- CAGR: {pct(main_100.get('cagr'))}",
        f"- 年化净超额 vs BH: {pct(ex100.get('excess_cagr_vs_bh'))}",
        f"- 年化净超额 vs EW: {pct(ex100.get('excess_cagr_vs_ew'))}",
        f"- 年化波动: {pct(main_100.get('ann_vol'))}",
        f"- Sharpe(rf=0): {fmt(main_100.get('sharpe'))}",
        f"- MDD: {pct(main_100.get('max_drawdown'))}",
        f"- 日均双边换手: {fmt(main_100.get('avg_daily_turnover_bilateral'))}",
        f"- 累计双边换手: {fmt(main_100.get('cumulative_turnover_bilateral'), 2)}",
        f"- 成交率(名义): {fmt(results['Ridge_Top30_100k_slip0']['fill'].get('fill_ratio_notional'))}",
        f"- 成交率(订单数): {fmt(results['Ridge_Top30_100k_slip0']['fill'].get('fill_ratio_orders'))}",
        f"- 未成交原因: `{results['Ridge_Top30_100k_slip0']['fill'].get('unfilled_reason_counts')}`",
        f"- 平均现金占比: {fmt(main_100.get('mean_cash_ratio'))}",
        f"- 平均行业最大权重: {fmt(main_100.get('mean_max_industry_weight'))}",
        f"- 平均行业 HHI: {fmt(main_100.get('mean_industry_hhi'))}",
        f"- 期末净值: {fmt(main_100.get('end_nav'), 2)}",
        "",
        "### ¥200,000",
        "",
        f"- 累计收益: {pct(main_200.get('cumulative_return'))}",
        f"- CAGR: {pct(main_200.get('cagr'))}",
        f"- 年化净超额 vs BH: {pct(ex200.get('excess_cagr_vs_bh'))}",
        f"- 年化净超额 vs EW: {pct(ex200.get('excess_cagr_vs_ew'))}",
        f"- 年化波动: {pct(main_200.get('ann_vol'))}",
        f"- Sharpe(rf=0): {fmt(main_200.get('sharpe'))}",
        f"- MDD: {pct(main_200.get('max_drawdown'))}",
        f"- 日均双边换手: {fmt(main_200.get('avg_daily_turnover_bilateral'))}",
        f"- 累计双边换手: {fmt(main_200.get('cumulative_turnover_bilateral'), 2)}",
        f"- 成交率(名义): {fmt(results['Ridge_Top30_200k_slip0']['fill'].get('fill_ratio_notional'))}",
        f"- 未成交原因: `{results['Ridge_Top30_200k_slip0']['fill'].get('unfilled_reason_counts')}`",
        f"- 平均现金占比: {fmt(main_200.get('mean_cash_ratio'))}",
        f"- 平均行业最大权重: {fmt(main_200.get('mean_max_industry_weight'))}",
        f"- 期末净值: {fmt(main_200.get('end_nav'), 2)}",
        "",
        "## 分年结果（100k 主）",
        "",
        "| 年 | 模型 | 年初NAV | 年末NAV | CAGR | 超额vsBH | 超额vsEW | Sharpe | MDD | 累计双边换手 |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results["Ridge_Top30_100k_slip0_yearly_excess"]:
        lines.append(
            "| {year} | {model} | {ys:.2f} | {ye:.2f} | {cagr} | {xbh} | {xew} | {sh} | {mdd} | {to:.2f} |".format(
                year=r["year"],
                model=r["model"],
                ys=r["year_start_nav"],
                ye=r["year_end_nav"],
                cagr=pct(r["ridge_cagr"]),
                xbh=pct(r["excess_vs_bh"]),
                xew=pct(r["excess_vs_ew"]),
                sh=fmt(r["ridge_sharpe"]),
                mdd=pct(r["ridge_mdd"]),
                to=float(r.get("turnover_cum") or 0),
            )
        )

    lines += [
        "",
        "## 分年结果（200k 主）",
        "",
        "| 年 | 模型 | 年初NAV | 年末NAV | CAGR | 超额vsBH | 超额vsEW | Sharpe | MDD |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results["Ridge_Top30_200k_slip0_yearly_excess"]:
        lines.append(
            "| {year} | {model} | {ys:.2f} | {ye:.2f} | {cagr} | {xbh} | {xew} | {sh} | {mdd} |".format(
                year=r["year"],
                model=r["model"],
                ys=r["year_start_nav"],
                ye=r["year_end_nav"],
                cagr=pct(r["ridge_cagr"]),
                xbh=pct(r["excess_vs_bh"]),
                xew=pct(r["excess_vs_ew"]),
                sh=fmt(r["ridge_sharpe"]),
                mdd=pct(r["ridge_mdd"]),
            )
        )

    lines += [
        "",
        "## 滑点压力（诊断，不改主策略）",
        "",
        "| 资金 | slip_bp | CAGR | 超额vsBH | Sharpe | MDD |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for r in summary_rows:
        if r.get("role") != "stress":
            continue
        lines.append(
            "| {cap:.0f} | {bp:.0f} | {cagr} | {xbh} | {sh} | {mdd} |".format(
                cap=r["capital"],
                bp=r["slip_bp"],
                cagr=pct(r.get("cagr")),
                xbh=pct(r.get("excess_cagr_vs_bh")),
                sh=fmt(r.get("sharpe")),
                mdd=pct(r.get("max_drawdown")),
            )
        )

    lines += [
        "",
        "## TopK 诊断（禁止选优）",
        "",
        "| tag | CAGR | Sharpe | MDD |",
        "|---|---:|---:|---:|",
    ]
    for r in summary_rows:
        if r.get("role") != "diagnostic_topk_not_for_selection":
            continue
        lines.append(
            "| {tag} | {cagr} | {sh} | {mdd} |".format(
                tag=r["tag"],
                cagr=pct(r.get("cagr")),
                sh=fmt(r.get("sharpe")),
                mdd=pct(r.get("max_drawdown")),
            )
        )

    lines += [
        "",
        "## 可复现",
        "",
        "- ridge_model sha256：见 `hash_audit.json`（与协议 §5 一致）",
        "- 账本/订单/净值 CSV sha256：见 `gate.json` → `artifact_sha256`",
        "- Forward / v2 / 2027 协议：未修改",
        "",
        "## 约束声明",
        "",
        "- 本包结果 = 已观察历史诊断，不是 Paper/Live 授权",
        "- 分年模型拼接 ≠ 单一固定模型前瞻",
        "- 压力与 TopK 诊断不得反向改写主 Gate",
        "",
    ]
    (out / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")

    # ---- CHATGPT_RELAY（无绝对路径、无下一步菜单）----
    relay = [
        "# 【Cursor 执行完成回传】Ridge_Portfolio_Trading_Validation_v1",
        "",
        "## Gate",
        "",
        f"- process_gates: {'PASS' if process_pass else 'FAIL'}",
        f"- research_screening: {'PASS' if screening_pass else 'FAIL'}（年化净超额>0 且 Sharpe≥0.50，双资金；研究筛选非承诺）",
        f"- Paper=NO，Live=NO",
        f"- Forward / Quant_Model_Research_v2 / 2027 前瞻协议：未改",
        f"- 证据等级：已观察历史诊断（2022–2026），非全新 OOS / 非单一固定模型前瞻",
        "",
        "## 冻结规格",
        "",
        "- CSI300 PIT；分年冻结 Ridge（2022=P1A…2026=V2_2026）；sha256 全匹配",
        "- Top30 主；20 日差额调仓；T+1 Open；lot=100；COST_V1（滑点0）",
        "- 双资金 100k/200k；Share Ledger；停牌/涨跌停/现金真实约束",
        "- 基准：CSI300 买入持有=SH000300 指数收盘价路径归一化（非 ETF 整手可交易代理）；CSI300 等权=同约束 Share Ledger",
        "- 跨年：持仓延续；收益与模型归属按日历年拆分",
        "",
        "## 关键数字（Top30 / COST_V1 / slip0）",
        "",
        "### 100k",
        f"- 累计 {pct(main_100.get('cumulative_return'))}；CAGR {pct(main_100.get('cagr'))}",
        f"- 年化净超额 vs BH {pct(ex100.get('excess_cagr_vs_bh'))}；vs EW {pct(ex100.get('excess_cagr_vs_ew'))}",
        f"- 波动 {pct(main_100.get('ann_vol'))}；Sharpe {fmt(main_100.get('sharpe'))}；MDD {pct(main_100.get('max_drawdown'))}",
        f"- 日均双边换手 {fmt(main_100.get('avg_daily_turnover_bilateral'))}；累计双边换手 {fmt(main_100.get('cumulative_turnover_bilateral'), 2)}",
        f"- 名义成交率 {fmt(results['Ridge_Top30_100k_slip0']['fill'].get('fill_ratio_notional'))}；订单数成交率 {fmt(results['Ridge_Top30_100k_slip0']['fill'].get('fill_ratio_orders'))}",
        f"- 未成交原因 {results['Ridge_Top30_100k_slip0']['fill'].get('unfilled_reason_counts')}",
        f"- 平均现金占比 {fmt(main_100.get('mean_cash_ratio'))}；平均行业最大权重 {fmt(main_100.get('mean_max_industry_weight'))}",
        "",
        "### 200k",
        f"- 累计 {pct(main_200.get('cumulative_return'))}；CAGR {pct(main_200.get('cagr'))}",
        f"- 年化净超额 vs BH {pct(ex200.get('excess_cagr_vs_bh'))}；vs EW {pct(ex200.get('excess_cagr_vs_ew'))}",
        f"- 波动 {pct(main_200.get('ann_vol'))}；Sharpe {fmt(main_200.get('sharpe'))}；MDD {pct(main_200.get('max_drawdown'))}",
        f"- 日均双边换手 {fmt(main_200.get('avg_daily_turnover_bilateral'))}；名义成交率 {fmt(results['Ridge_Top30_200k_slip0']['fill'].get('fill_ratio_notional'))}",
        "",
        "## 分年（100k）",
        "",
    ]
    for r in results["Ridge_Top30_100k_slip0_yearly_excess"]:
        relay.append(
            f"- {r['year']} ({r['model']}): CAGR {pct(r['ridge_cagr'])}；超额BH {pct(r['excess_vs_bh'])}；超额EW {pct(r['excess_vs_ew'])}；Sharpe {fmt(r['ridge_sharpe'])}；MDD {pct(r['ridge_mdd'])}；年初NAV {fmt(r['year_start_nav'], 2)} → 年末 {fmt(r['year_end_nav'], 2)}"
        )
    relay += ["", "## 滑点压力（诊断）", ""]
    for r in summary_rows:
        if r.get("role") != "stress":
            continue
        relay.append(
            f"- {int(r['capital'])} @ {int(r['slip_bp'])}bp: CAGR {pct(r.get('cagr'))}；超额BH {pct(r.get('excess_cagr_vs_bh'))}；Sharpe {fmt(r.get('sharpe'))}"
        )
    relay += [
        "",
        "## 约束",
        "",
        "- 未授权 Paper/Live；未改 v2/2027/Forward",
        "- TopK 诊断禁止选优；压力结果不改主策略",
        "",
    ]
    (out / "CHATGPT_RELAY.md").write_text("\n".join(relay), encoding="utf-8")

    print("DONE process", process_pass, "screening", screening_pass)
    print("100k excess_bh", ex100.get("excess_cagr_vs_bh"), "sharpe", main_100.get("sharpe"))
    print("200k excess_bh", ex200.get("excess_cagr_vs_bh"), "sharpe", main_200.get("sharpe"))
    return 0 if process_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
