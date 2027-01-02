#!/usr/bin/env python3
"""TripleSleeve_SC_CURRENT_SNAPSHOT_DIAGNOSTIC_v1：399101 月度历史成分 last-asof 诊断回测。

仅供粗看数字。Paper=NO，Live=NO，不改 EP Forward，不搜参。
目录名保留 CURRENT_SNAPSHOT 以免打断已有路径；宇宙已改为月度 as-of，不是日频 PIT，
不得写成正式 HIST 结论。旧 2026-11-30 当前快照静态回填结果已被本轮覆盖。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from portfolio_share_ledger import mark_equity, rebalance_day_ledger  # noqa: E402
from triple_sleeve_wh_etf_sc_hist_v1 import (  # noqa: E402
    IS_END,
    LOT,
    OOS_START,
    REQUEST_END,
    REQUEST_START,
    build_st_mask,
    can_trade_stock,
    load_bin_series,
    load_calendar,
    load_panel,
    panel_wide,
    perf_stats,
    sha256_file,
    slice_nav,
    snapshot_forward,
)

PACKAGE = "TripleSleeve_SC_CURRENT_SNAPSHOT_DIAGNOSTIC_v1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
HIST_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "TripleSleeve_WH_ETF_SC_HIST_v1"
# 月度成分主路径；目录名虽含 CURRENT_SNAPSHOT，本轮不再读国证当前快照。
MEMBERS_PATH = Path(
    "/Users/900game/Desktop/ai/qlib/data/全市场指数-全量数据/"
    "index_parquet/index_components_parquet/index_members.parquet"
)
LOOKBACK_START = "2020-09-01"
CAPITALS = (100_000.0, 200_000.0)
W_WH, W_ETF, W_SC = 0.15, 0.35, 0.50
MCAP_MIN, MCAP_MAX = 5.0e8, 5.0e9
LISTING_DAYS = 365
STOP_LOSS = -0.20
COOLDOWN_DAYS = 20
CASH_MONTHS = {1, 4}
UNIVERSE_RULE = "monthly_399101_last_asof_not_daily_pit"
FIRST_ASOF_ON_OR_BEFORE_START = "2021-09-30"


def _jsonable(value: Any) -> Any:
    """把 numpy / NaN 收成 JSON 可写值。"""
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


def write_json(name: str, payload: Any) -> None:
    """只写本包输出目录。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def code6_from_member(code: str) -> str:
    """把月度成分代码收成 6 位。"""
    text = str(code)
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits[-6:].zfill(6)


def load_monthly_snapshots() -> Tuple[List[str], Dict[str, List[str]]]:
    """读取 399101 成分快照，合并购买记录和之后的实际抓取日。

    交易日仍按 asof_date <= 当日取最近一份，不把当日名单回填到中间日期。
    月度/当日快照不能把 399101 日频 PIT 改成 PASS。
    """
    from local_index_members import load_index_snapshots, to_qlib_code

    members = load_index_snapshots("399101.SZ")
    if members.empty:
        raise RuntimeError("index_members 中没有 399101.SZ")
    members = members.copy()
    members["asof_date"] = pd.to_datetime(members["asof_date"]).dt.strftime("%Y-%m-%d")
    members["qlib_code"] = members["code"].map(to_qlib_code)
    by_asof: Dict[str, List[str]] = {}
    for asof, group in members.groupby("asof_date", sort=True):
        by_asof[str(asof)] = sorted(set(group["qlib_code"].astype(str)))
    asofs = sorted(by_asof)
    return asofs, by_asof


def latest_asof(asofs: Sequence[str], day: str) -> Optional[str]:
    """信号日只用 asof_date <= T 的最近一张月度快照，禁止偷看未来。"""
    hit = [a for a in asofs if a <= day]
    return hit[-1] if hit else None


def _limit_blocked(day: str, code: str, close_raw: pd.DataFrame, high_limit: pd.DataFrame, low_limit: pd.DataFrame, limit_flag: pd.DataFrame) -> bool:
    """信号日涨跌停不可买：优先用涨跌停状态，否则用收盘价贴涨跌停价。"""
    if code in limit_flag.columns:
        flag = limit_flag.at[day, code]
        try:
            if pd.notna(flag) and float(flag) != 0.0:
                return True
        except (TypeError, ValueError):
            text = str(flag)
            if text not in {"", "0", "0.0", "nan", "None"}:
                return True
    close = float(close_raw.at[day, code]) if code in close_raw.columns else np.nan
    hl = float(high_limit.at[day, code]) if code in high_limit.columns else np.nan
    ll = float(low_limit.at[day, code]) if code in low_limit.columns else np.nan
    if np.isfinite(close) and np.isfinite(hl) and abs(close - hl) < 1e-6:
        return True
    if np.isfinite(close) and np.isfinite(ll) and abs(close - ll) < 1e-6:
        return True
    return False


def pick_smallcap(
    day: str,
    universe: Sequence[str],
    *,
    close_raw: pd.DataFrame,
    paused: pd.DataFrame,
    st: pd.DataFrame,
    mcap: pd.DataFrame,
    high_limit: pd.DataFrame,
    low_limit: pd.DataFrame,
    limit_flag: pd.DataFrame,
    listing: Dict[str, pd.Timestamp],
) -> Dict[str, Any]:
    """小市值周二选股：过滤后按总市值升序取前 3。缺面板成分视为当日不可选。"""
    rec: Dict[str, Any] = {
        "signal_date": day,
        "n_universe": len(universe),
        "n_eligible": 0,
        "target": [],
        "reason": "",
    }
    day_ts = pd.Timestamp(day)
    rows = []
    for code in universe:
        # 缺面板时 st/paused 无该列：ST 不判真，停牌默认 True，从而不可选且不补名单。
        if bool(st.at[day, code]) if code in st.columns else False:
            continue
        if bool(paused.at[day, code]) if code in paused.columns else True:
            continue
        listed = listing.get(code)
        if listed is None or pd.isna(listed):
            continue
        if (day_ts - listed).days < LISTING_DAYS:
            continue
        if _limit_blocked(day, code, close_raw, high_limit, low_limit, limit_flag):
            continue
        cap = float(mcap.at[day, code]) if code in mcap.columns else np.nan
        if not (np.isfinite(cap) and MCAP_MIN <= cap <= MCAP_MAX):
            continue
        px = float(close_raw.at[day, code]) if code in close_raw.columns else np.nan
        if not (np.isfinite(px) and px > 0):
            continue
        rows.append({"code": code, "mcap": cap})
    rec["n_eligible"] = len(rows)
    rows = sorted(rows, key=lambda r: (r["mcap"], r["code"]))
    rec["ranked"] = rows[:10]
    rec["target"] = [r["code"] for r in rows[:3]]
    rec["reason"] = "ok" if rec["target"] else "empty_after_filters"
    return rec


def is_month_end_before_cash(dates: Sequence[str], i: int) -> bool:
    """若下一交易日进入 1/4 月，则当日收盘应发出空仓。"""
    if i + 1 >= len(dates):
        return False
    cur_m = int(dates[i][5:7])
    nxt_m = int(dates[i + 1][5:7])
    return nxt_m in CASH_MONTHS and cur_m != nxt_m


def run_smallcap_sleeve(
    *,
    name: str,
    capital: float,
    dates: Sequence[str],
    signal_targets: Dict[str, Optional[List[str]]],
    open_px: pd.DataFrame,
    close_px: pd.DataFrame,
    buy_ok: Dict[Tuple[str, str], bool],
    sell_ok: Dict[Tuple[str, str], bool],
) -> Dict[str, Any]:
    """小市值独立账本：周二换仓 + 止损清仓 + 冷静期。"""
    cash = float(capital)
    shares: Dict[str, int] = {}
    cost_px: Dict[str, float] = {}
    nav_rows = []
    trades = []
    positions = []
    pending: Optional[List[str]] = None
    force_flat = False
    flatten_reason: Optional[str] = None
    cooldown_left = 0
    just_started_cooldown = False
    identity_max = 0.0
    lot_floor = 0
    untradable = 0
    n_stop = 0
    stop_events = []

    date_list = list(dates)
    for i, day in enumerate(date_list):
        just_started_cooldown = False
        # 开盘执行：昨日信号，或止损/空仓月清仓；卖不掉则连续尝试
        if pending is not None or force_flat:
            targets = [] if force_flat else list(pending or [])
            equity_before, _ = mark_equity(
                cash,
                shares,
                {c: float(open_px.at[day, c]) if c in open_px.columns else np.nan for c in set(shares) | set(targets)},
            )
            weights = {c: 1.0 / len(targets) for c in targets} if targets else {}
            raw_open = {
                c: float(open_px.at[day, c]) if c in open_px.columns else np.nan
                for c in set(shares) | set(targets)
            }
            can_buy = {c: bool(buy_ok.get((day, c), False)) for c in set(shares) | set(targets)}
            can_sell = {c: bool(sell_ok.get((day, c), False)) for c in set(shares) | set(targets)}
            rows, summary, cash, shares = rebalance_day_ledger(
                rebalance_id=f"{name}_{day}",
                equity=equity_before,
                cash=cash,
                shares=shares,
                target_weights=weights,
                raw_open=raw_open,
                dt=pd.Timestamp(day),
                lot_size=LOT,
                can_buy=can_buy,
                can_sell=can_sell,
                apply_cost=True,
            )
            for row in rows:
                if row.get("reason") in {"lot_floor", "lot_cash"}:
                    lot_floor += 1
                if row.get("reason") in {"stuck_buy", "stuck_sell", "no_price"}:
                    untradable += 1
                if row.get("buy_value", 0) > 0 or row.get("sell_value", 0) > 0:
                    trades.append(
                        {
                            "sleeve": name,
                            "date": day,
                            "asset": row["asset"],
                            "buy_value": row.get("buy_value", 0.0),
                            "sell_value": row.get("sell_value", 0.0),
                            "raw_open": row.get("raw_open"),
                            "actual_shares": row.get("actual_shares"),
                            "reason": row.get("reason"),
                        }
                    )
                asset = row["asset"]
                if row.get("buy_value", 0) > 0 and np.isfinite(row.get("raw_open", np.nan)):
                    cost_px[asset] = float(row["raw_open"])
                if int(shares.get(asset, 0)) <= 0:
                    cost_px.pop(asset, None)
            pending = None
            still_holding = any(int(v) > 0 for v in shares.values())
            if force_flat:
                if still_holding:
                    # 跌停/停牌卖不掉时继续清仓，冷静期等真正空仓后再起算
                    force_flat = True
                else:
                    if flatten_reason == "stop":
                        cooldown_left = COOLDOWN_DAYS
                        just_started_cooldown = True
                        if stop_events:
                            stop_events[-1]["exec_date"] = day
                    force_flat = False
                    flatten_reason = None

        close_map = {
            c: float(close_px.at[day, c]) if c in close_px.columns else np.nan for c in shares
        }
        equity, invested = mark_equity(cash, shares, close_map)
        identity_max = max(identity_max, abs((cash + invested) - equity))
        nav_rows.append(
            {
                "date": day,
                "sleeve": name,
                "cash": cash,
                "invested": invested,
                "equity": equity,
                "n_holdings": int(sum(1 for v in shares.values() if v > 0)),
                "cash_ratio": cash / equity if equity > 0 else 1.0,
                "cooldown_left": cooldown_left,
            }
        )
        for asset, sh in shares.items():
            if sh > 0:
                px = close_map.get(asset, np.nan)
                positions.append(
                    {
                        "date": day,
                        "sleeve": name,
                        "asset": asset,
                        "shares": sh,
                        "close": px,
                        "cost": cost_px.get(asset),
                        "market_value": (sh * px) if np.isfinite(px) else np.nan,
                    }
                )

        month = int(day[5:7])
        weekday = pd.Timestamp(day).weekday()  # 周一=0，周二=1
        month_end_cash = is_month_end_before_cash(date_list, i)
        in_cash_regime = month in CASH_MONTHS or cooldown_left > 0 or force_flat
        # 周二信号；1/4 月或冷静期发空仓。止损优先于当日新开仓。
        if month_end_cash:
            pending = []
            if any(int(v) > 0 for v in shares.values()):
                force_flat = True
                flatten_reason = flatten_reason or "cash_month"
        elif weekday == 1:
            pending = [] if in_cash_regime else list(signal_targets.get(day) or [])

        # 收盘检查止损；触发则下一开盘清仓
        stop_hit = False
        for asset, sh in list(shares.items()):
            if sh <= 0:
                continue
            px = close_map.get(asset, np.nan)
            cost = cost_px.get(asset)
            if cost and np.isfinite(px) and cost > 0 and (px / cost - 1.0) <= STOP_LOSS:
                stop_hit = True
                break
        if stop_hit and any(int(v) > 0 for v in shares.values()):
            force_flat = True
            flatten_reason = "stop"
            pending = []
            n_stop += 1
            stop_events.append({"signal_date": day, "reason": "stop_loss_20pct"})

        # 清仓成交日当天不起算递减；其后每个交易日减 1，满 20 日后 cooldown=0
        if cooldown_left > 0 and not just_started_cooldown:
            cooldown_left -= 1

    nav = pd.DataFrame(nav_rows)
    return {
        "nav": nav,
        "trades": pd.DataFrame(trades),
        "positions": pd.DataFrame(positions),
        "identity_max_abs_err": identity_max,
        "lot_floor": lot_floor,
        "untradable": untradable,
        "n_stop": n_stop,
        "stop_events": stop_events,
        "cost_px_end": cost_px,
    }


def load_hist_nav(kind: str, capital: float) -> pd.Series:
    """复用 HIST 已实现白马/ETF 净值，不重跑该包。"""
    tag = f"{int(capital / 1000)}k"
    path = HIST_OUT / f"nav_{kind}_{tag}.csv"
    df = pd.read_csv(path)
    s = df.set_index("date")["equity"].astype(float)
    s.index = s.index.astype(str)
    return s


def main() -> None:
    """执行月度 as-of 诊断回测并写 gate/REPORT。"""
    OUT.mkdir(parents=True, exist_ok=True)
    fwd_before = snapshot_forward()
    write_json("forward_sha256_before.json", fwd_before)

    asofs, by_asof = load_monthly_snapshots()
    start_asof = latest_asof(asofs, REQUEST_START)
    if start_asof != FIRST_ASOF_ON_OR_BEFORE_START:
        raise RuntimeError(f"起点 asof 期望 {FIRST_ASOF_ON_OR_BEFORE_START}，实际 {start_asof}")

    calendar = load_calendar()
    # 面板从回看日起读，交易窗末日取面板与日历交集
    panel_dates_probe = [d for d in calendar if LOOKBACK_START <= d <= REQUEST_END]
    # 先按起点 asof 到请求末日覆盖的历史成分取并集，避免只加载当前名单。
    request_asofs = [a for a in asofs if start_asof <= a <= REQUEST_END]
    union_codes = sorted({code for asof in request_asofs for code in by_asof[asof]})
    panel = load_panel(panel_dates_probe, codes=union_codes)
    panel_end = str(panel["日期"].max()) if not panel.empty else None
    trade_dates = [d for d in calendar if REQUEST_START <= d <= min(REQUEST_END, panel_end or REQUEST_START)]
    lookback_dates = [d for d in calendar if LOOKBACK_START <= d <= (panel_end or REQUEST_START)]
    if not trade_dates:
        raise RuntimeError("无可用交易日")

    # 实际交易窗内可能用到的 asof：起点快照 + 窗内新快照，且 asof 不得超过实际末日。
    used_asofs = sorted(
        {
            latest_asof(asofs, day)
            for day in trade_dates
            if latest_asof(asofs, day) is not None
        }
    )
    if not used_asofs:
        raise RuntimeError("交易窗内没有可用月度 asof")
    universe_union = sorted({code for asof in used_asofs for code in by_asof[asof]})
    present_codes = sorted(set(panel["qlib_code"].unique()) & set(universe_union))
    missing_codes = sorted(set(universe_union) - set(present_codes))
    missing_by_asof = {
        asof: sorted(set(by_asof[asof]) - set(present_codes))
        for asof in used_asofs
    }
    n_universe_by_asof = {asof: len(by_asof[asof]) for asof in used_asofs}

    uni_meta = {
        "members_path": str(MEMBERS_PATH),
        "members_increment": "data/increment/normal/index_members_increment.parquet",
        "index_code": "399101.SZ",
        "universe_rule": UNIVERSE_RULE,
        "daily_pit": False,
        "current_snapshot_fill": False,
        "overwrote_static_2026_11_30": True,
        "start_asof": start_asof,
        "used_asofs": used_asofs,
        "n_used_asofs": len(used_asofs),
        "n_universe_by_asof": n_universe_by_asof,
        "n_universe_min": int(min(n_universe_by_asof.values())),
        "n_universe_max": int(max(n_universe_by_asof.values())),
        "n_union": len(universe_union),
        "n_in_panel": len(present_codes),
        "n_missing_panel": len(missing_codes),
        "missing_panel_codes": missing_codes,
        "missing_panel_by_asof": {k: v for k, v in missing_by_asof.items() if v},
        "panel_end": panel_end,
        "actual_end": trade_dates[-1],
        "n_trade_days": len(trade_dates),
    }

    codes = present_codes
    open_raw = panel_wide(panel, "开盘价", lookback_dates, codes).astype(float)
    close_raw = panel_wide(panel, "收盘价", lookback_dates, codes).astype(float)
    paused = panel_wide(panel, "停牌标记", lookback_dates, codes).fillna(1).astype(float) != 0
    mcap = panel_wide(panel, "总市值(元)", lookback_dates, codes).astype(float)
    high_limit = panel_wide(panel, "涨停价", lookback_dates, codes).astype(float)
    low_limit = panel_wide(panel, "跌停价", lookback_dates, codes).astype(float)
    limit_flag = panel_wide(panel, "涨跌停状态", lookback_dates, codes)
    listing_raw = panel.groupby("qlib_code")["首发上市日"].first()
    listing = {c: pd.to_datetime(listing_raw.get(c), errors="coerce") for c in codes}
    st = build_st_mask(codes, lookback_dates)

    # 预生成每个交易日的候选；真正换仓只在周二取用。宇宙按当日 last-asof 动态切换。
    daily_picks = {}
    signal_rows = []
    asof_lookahead = []
    n_universe_seen = []
    for day in trade_dates:
        asof = latest_asof(asofs, day)
        if asof is None:
            raise RuntimeError(f"{day} 之前没有 399101 月度快照")
        if asof > day:
            asof_lookahead.append({"signal_date": day, "asof_date": asof})
        universe = by_asof[asof]
        rec = pick_smallcap(
            day,
            universe,
            close_raw=close_raw,
            paused=paused,
            st=st,
            mcap=mcap,
            high_limit=high_limit,
            low_limit=low_limit,
            limit_flag=limit_flag,
            listing=listing,
        )
        rec["asof_date"] = asof
        rec["n_missing_panel"] = int(sum(1 for c in universe if c not in present_codes))
        daily_picks[day] = rec
        n_universe_seen.append(rec["n_universe"])
        if pd.Timestamp(day).weekday() == 1:
            signal_rows.append(
                {
                    "signal_date": day,
                    "asof_date": asof,
                    "n_universe": rec["n_universe"],
                    "n_missing_panel": rec["n_missing_panel"],
                    "n_eligible": rec["n_eligible"],
                    "target": ",".join(rec["target"]),
                    "reason": rec["reason"],
                    "month": int(day[5:7]),
                }
            )
    if asof_lookahead:
        raise RuntimeError(f"出现未来快照: {asof_lookahead[:3]}")
    first_tuesday = next(d for d in trade_dates if pd.Timestamp(d).weekday() == 1)
    first_tuesday_asof = daily_picks[first_tuesday]["asof_date"]
    if first_tuesday != "2021-10-19" or first_tuesday_asof != FIRST_ASOF_ON_OR_BEFORE_START:
        raise RuntimeError(
            f"首个周二 asof 异常: {first_tuesday} -> {first_tuesday_asof}"
        )
    uni_meta.update(
        {
            "first_tuesday": first_tuesday,
            "first_tuesday_asof": first_tuesday_asof,
            "n_tuesday_signals": len(signal_rows),
            "tuesday_n_universe_min": int(min(r["n_universe"] for r in signal_rows)),
            "tuesday_n_universe_max": int(max(r["n_universe"] for r in signal_rows)),
            "tuesday_n_universe_nunique": int(len({r["n_universe"] for r in signal_rows})),
            "all_tuesday_asof_le_signal": all(r["asof_date"] <= r["signal_date"] for r in signal_rows),
        }
    )
    write_json("universe_audit.json", uni_meta)
    pd.DataFrame(signal_rows).to_csv(OUT / "signals_smallcap_tuesday.csv", index=False)
    write_json("signals_smallcap_last.json", daily_picks[trade_dates[-1]])

    # 可交易表覆盖历史并集，确保持仓调出指数后仍能卖出。
    buy_ok: Dict[Tuple[str, str], bool] = {}
    sell_ok: Dict[Tuple[str, str], bool] = {}
    for day in trade_dates:
        for code in codes:
            buy_ok[(day, code)] = can_trade_stock(day, code, "buy", open_raw, high_limit, low_limit, paused)
            sell_ok[(day, code)] = can_trade_stock(day, code, "sell", open_raw, high_limit, low_limit, paused)

    idx_close_full = load_bin_series("sh000300", "close", calendar)
    bench = idx_close_full.reindex(trade_dates).astype(float)
    bench_nav = bench / float(bench.dropna().iloc[0])

    summaries = {}
    combo_payloads = {}
    for capital in CAPITALS:
        tag = f"{int(capital / 1000)}k"
        sc_cap = capital * W_SC
        sc_targets = {d: daily_picks[d]["target"] for d in trade_dates}
        sc = run_smallcap_sleeve(
            name="smallcap",
            capital=sc_cap,
            dates=trade_dates,
            signal_targets=sc_targets,
            open_px=open_raw,
            close_px=close_raw,
            buy_ok=buy_ok,
            sell_ok=sell_ok,
        )
        sc["nav"].to_csv(OUT / f"nav_smallcap_{tag}.csv", index=False)
        sc["trades"].to_csv(OUT / f"trades_smallcap_{tag}.csv", index=False)
        if not sc["positions"].empty:
            sc["positions"].to_csv(OUT / f"positions_smallcap_{tag}.csv", index=False)

        wh = load_hist_nav("whitehorse", capital).reindex(trade_dates)
        etf = load_hist_nav("etf", capital).reindex(trade_dates)
        sc_eq = sc["nav"].set_index("date")["equity"].astype(float)
        sc_eq.index = sc_eq.index.astype(str)
        combo = (wh + etf + sc_eq).rename("combo")
        combo_df = pd.DataFrame(
            {
                "date": trade_dates,
                "whitehorse": wh.to_numpy(),
                "etf": etf.to_numpy(),
                "smallcap": sc_eq.reindex(trade_dates).to_numpy(),
                "combo": combo.reindex(trade_dates).to_numpy(),
                "hs300_norm": bench_nav.to_numpy(),
            }
        )
        combo_df.to_csv(OUT / f"nav_combo_diagnostic_{tag}.csv", index=False)

        def _stats(series: pd.Series) -> Dict[str, Any]:
            series = series.copy()
            series.index = series.index.astype(str)
            return {
                "full": perf_stats(series, bench_nav),
                "is": perf_stats(slice_nav(series, REQUEST_START, IS_END), bench_nav),
                "oos": perf_stats(slice_nav(series, OOS_START, trade_dates[-1]), bench_nav),
            }

        sleeve_summary = {
            "capital": capital,
            "smallcap_capital": sc_cap,
            "smallcap": {
                **_stats(sc_eq),
                "identity_max_abs_err": sc["identity_max_abs_err"],
                "lot_floor": sc["lot_floor"],
                "untradable": sc["untradable"],
                "n_trades": int(len(sc["trades"])),
                "n_stop": sc["n_stop"],
                "mean_n_holdings": float(sc["nav"]["n_holdings"].mean()),
                "mean_cash_ratio": float(sc["nav"]["cash_ratio"].mean()),
                "n_days_flat": int((sc["nav"]["n_holdings"] == 0).sum()),
            },
            "combo_diagnostic": _stats(combo),
            "whitehorse_reused": _stats(wh),
            "etf_reused": _stats(etf),
            "stop_events": sc["stop_events"],
        }
        write_json(f"summary_{tag}.json", sleeve_summary)
        summaries[tag] = sleeve_summary
        combo_payloads[tag] = combo_df

    # 白马/ETF 复用净值必须与 HIST 同日对齐，禁止本包改写这两腿。
    hist_match = True
    for capital in CAPITALS:
        tag = f"{int(capital / 1000)}k"
        for kind in ("whitehorse", "etf"):
            reused = load_hist_nav(kind, capital).reindex(trade_dates)
            combo_df = combo_payloads[tag]
            if not np.allclose(reused.to_numpy(), combo_df[kind].to_numpy(), equal_nan=False):
                hist_match = False

    fwd_after = snapshot_forward()
    write_json("forward_sha256_after.json", fwd_after)
    forward_untouched = fwd_before == fwd_after

    sc100 = summaries["100k"]["smallcap"]
    ledger_ok = (
        sc100["identity_max_abs_err"] < 1e-6
        and summaries["200k"]["smallcap"]["identity_max_abs_err"] < 1e-6
        and len(sc100["full"]) > 0
    )
    asof_ok = bool(uni_meta["all_tuesday_asof_le_signal"]) and uni_meta["tuesday_n_universe_nunique"] > 1
    gate = {
        "package": PACKAGE,
        "diagnostic_only": True,
        "pit_399101": "FAIL",
        "official_hist_verdict": "FAIL",
        "universe": UNIVERSE_RULE,
        "daily_pit": False,
        "current_snapshot_fill": False,
        "overwrote_static_2026_11_30": True,
        "asof_no_lookahead": bool(uni_meta["all_tuesday_asof_le_signal"]),
        "smallcap_diagnostic_run": bool(ledger_ok),
        "ledger_identity_ok": bool(ledger_ok),
        "hist_wh_etf_reused_match": bool(hist_match),
        "forward_untouched": bool(forward_untouched),
        "paper": "NO",
        "live": "NO",
        "actual_end": trade_dates[-1],
        "request_end": REQUEST_END,
        "notes": [
            "非正式诊断，月度 last-asof 不是日频 PIT",
            "不得当作 399101 PIT 或正式 HIST 结论",
            "白马/ETF 复用 HIST 净值，本包未重跑这两腿",
            "请求末日之后的缺口未填补",
            "旧 2026-11-30 当前快照静态回填结果已被本轮覆盖",
        ],
        "verdict": (
            "DIAGNOSTIC_ONLY"
            if ledger_ok and forward_untouched and asof_ok and hist_match
            else "FAIL"
        ),
    }
    write_json("gate.json", gate)

    def _pct(x: Optional[float]) -> str:
        return "NA" if x is None or not np.isfinite(x) else f"{x:.4f}"

    lines = [
        f"# {PACKAGE}",
        "",
        "Paper=NO，Live=NO。本包是 399101 月度历史成分 last-asof 诊断，不是日频 PIT，不是正式 HIST。Forward 未改："
        + str(forward_untouched)
        + "。",
        "",
        "## 宇宙与窗口",
        f"- 宇宙规则：信号日 T 使用 asof_date <= T 的最近一张月度快照；不是当前成分静态回填",
        f"- 起点 asof：{uni_meta['start_asof']}；首个周二 {uni_meta['first_tuesday']} 使用 {uni_meta['first_tuesday_asof']}",
        f"- 实际用到 asof 张数：{uni_meta['n_used_asofs']}；宇宙只数 {uni_meta['n_universe_min']} ~ {uni_meta['n_universe_max']}",
        f"- 历史并集 {uni_meta['n_union']}；面板覆盖 {uni_meta['n_in_panel']} / 缺失 {uni_meta['n_missing_panel']}",
        f"- 请求区间：{REQUEST_START} ~ {REQUEST_END}",
        f"- 实际末日：{trade_dates[-1]}（面板末日 {panel_end}）",
        "- 目录名保留 CURRENT_SNAPSHOT；旧静态快照结果已被本轮覆盖",
        "",
        "## 小市值诊断结果",
    ]
    for tag, cap in (("100k", 100000.0), ("200k", 200000.0)):
        sc = summaries[tag]["smallcap"]
        combo = summaries[tag]["combo_diagnostic"]["full"]
        lines += [
            f"### {tag}（小市值资金 {cap * W_SC:.0f}）",
            f"- 小市值全样本年化 {_pct(sc['full'].get('annual_return'))}，回撤 {_pct(sc['full'].get('max_drawdown'))}，Sharpe {_pct(sc['full'].get('sharpe'))}；OOS 年化 {_pct(sc['oos'].get('annual_return'))}",
            f"- 成交 {sc['n_trades']}，止损 {sc['n_stop']}，空仓日 {sc['n_days_flat']}，平均现金占比 {_pct(sc['mean_cash_ratio'])}",
            f"- 诊断组合（15/35/50）年化 {_pct(combo.get('annual_return'))}，回撤 {_pct(combo.get('max_drawdown'))}，Sharpe {_pct(combo.get('sharpe'))}",
            "",
        ]
    lines += [
        "## 裁决",
        f"- pit_399101: FAIL",
        f"- official_hist_verdict: FAIL",
        f"- verdict: {gate['verdict']}",
        "- 不授权 Paper/Live，不升级正式三腿 HIST",
        f"- 生成时间 UTC：{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    write_json(
        "summary.json",
        {
            "universe": uni_meta,
            "gate": gate,
            "summaries": {
                k: {"smallcap": v["smallcap"], "combo": v["combo_diagnostic"]}
                for k, v in summaries.items()
            },
        },
    )
    print(
        json.dumps(
            _jsonable(
                {
                    "gate": gate,
                    "universe": {
                        k: uni_meta[k]
                        for k in (
                            "universe_rule",
                            "start_asof",
                            "first_tuesday_asof",
                            "n_used_asofs",
                            "n_universe_min",
                            "n_universe_max",
                            "n_union",
                            "n_in_panel",
                            "n_missing_panel",
                            "tuesday_n_universe_nunique",
                            "actual_end",
                        )
                    },
                    "100k": summaries["100k"]["smallcap"]["full"],
                    "combo100": summaries["100k"]["combo_diagnostic"]["full"],
                    "combo200": summaries["200k"]["combo_diagnostic"]["full"],
                    "combo100_end": float(combo_payloads["100k"]["combo"].iloc[-1]),
                    "combo200_end": float(combo_payloads["200k"]["combo"].iloc[-1]),
                }
            ),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
