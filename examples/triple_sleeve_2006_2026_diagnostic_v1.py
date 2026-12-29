#!/usr/bin/env python3
"""TripleSleeve_WH_ETF_SC_2006_2026_DIAGNOSTIC_v1：2006 起三腿长窗非正式诊断。

只按已落盘 FROZEN_SPEC 执行。Paper=NO，Live=NO，不改 EP Forward，不搜参。
白马/小市值规则复用旧脚本函数；窗口与 ETF 扩张池只在本进程覆盖。
月度 399101 不是日频 PIT，不得升级正式 HIST。
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from portfolio_share_ledger import mark_equity, order_cost, rebalance_day_ledger  # noqa: E402
from triple_sleeve_wh_etf_sc_hist_v1 import (  # noqa: E402
    ETF_CODES,
    ETF_NAMES,
    FACTOR_ROOT,
    LOT,
    MOM_WIN,
    PIT_ROOT,
    build_st_mask,
    can_trade_stock,
    load_bin_series,
    load_calendar,
    load_csi300_mask,
    load_etf_bars,
    load_factor_day,
    load_panel,
    mom_score,
    month_end_dates,
    panel_wide,
    perf_stats,
    pick_white_horse,
    run_sleeve,
    sha256_file,
    slice_nav,
    snapshot_forward,
    stock_to_cn,
    temperature_series,
)
from triple_sleeve_sc_current_snapshot_diagnostic_v1 import (  # noqa: E402
    CASH_MONTHS,
    COOLDOWN_DAYS,
    MCAP_MAX,
    MCAP_MIN,
    STOP_LOSS,
    is_month_end_before_cash,
    latest_asof,
    load_monthly_snapshots,
    pick_smallcap,
    run_smallcap_sleeve,
)

PACKAGE = "TripleSleeve_WH_ETF_SC_2006_2026_DIAGNOSTIC_v1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
HIST_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "TripleSleeve_WH_ETF_SC_HIST_v1"
OLD_DIAG_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "TripleSleeve_SC_CURRENT_SNAPSHOT_DIAGNOSTIC_v1"

# 本包窗口只在本进程生效，不改旧脚本冻结常量。
REQUEST_START, REQUEST_END = "2006-01-04", "2026-12-24"
LOOKBACK_START = "2005-01-04"
OLD_DIAG_START = "2021-10-15"
CAPITALS = (100_000.0, 200_000.0)
W_WH, W_ETF, W_SC = 0.15, 0.35, 0.50
UNIVERSE_RULE = "monthly_399101_last_asof_not_daily_pit"
ETF_RULE = "expanding_listed_pool"
EXPECTED_PRE_ASOF = "2005-12-30"
# 后复权因子单日跳升达到该阈值视为送转；现金分红通常远小于此，保持 HIST 不入账口径。
BONUS_FACTOR_RATIO = 1.10
KEY_ARTIFACTS = (
    "FROZEN_SPEC.md",
    "REPORT.md",
    "gate.json",
    "nav_whitehorse_100k.csv",
    "nav_whitehorse_200k.csv",
    "nav_etf_100k.csv",
    "nav_etf_200k.csv",
    "nav_smallcap_100k.csv",
    "nav_smallcap_200k.csv",
    "nav_combo_diagnostic_100k.csv",
    "nav_combo_diagnostic_200k.csv",
    "etf_expansion_calendar.csv",
    "data_audit.json",
    "forward_sha256_before.json",
    "forward_sha256_after.json",
    "old_packages_sha256_before.json",
    "old_packages_sha256_after.json",
)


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
    """只写本包输出目录，禁止写旧包或 mlruns。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def sha256_file_local(path: Path) -> str:
    """分块计算文件 sha256。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_dir(root: Path) -> Dict[str, str]:
    """记录目录内全部文件指纹，供前后对账。"""
    if not root.exists():
        return {}
    return {
        str(p.relative_to(root)): sha256_file_local(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def snapshot_old_packages() -> Dict[str, Dict[str, str]]:
    """旧三腿包指纹；本实验不得改写这些目录。"""
    return {
        "TripleSleeve_WH_ETF_SC_HIST_v1": snapshot_dir(HIST_OUT),
        "TripleSleeve_SC_CURRENT_SNAPSHOT_DIAGNOSTIC_v1": snapshot_dir(OLD_DIAG_OUT),
    }


def factor_path(day: str) -> Path:
    """日频 PIT 因子文件路径。"""
    return FACTOR_ROOT / day[:4] / (day[:4] + day[5:7]) / f"{day.replace('-', '')}.parquet"


def list_factor_files() -> List[Path]:
    """列出全部已落盘日频因子文件。"""
    return sorted(FACTOR_ROOT.rglob("*.parquet"))


def load_deducted_profit_asof_fast(days: Sequence[str], codes: Sequence[str]) -> pd.DataFrame:
    """按 KT=交易日 07:00 UTC 取最新可见扣非净利润。语义对齐旧实现，仅加速循环。"""
    years = sorted({int(d[:4]) for d in days} | {int(d[:4]) - 1 for d in days})
    frames = []
    for year in years:
        path = PIT_ROOT / "by_year" / f"{year}.parquet"
        if path.exists():
            frames.append(pd.read_parquet(path))
    if not frames:
        pit = pd.read_parquet(PIT_ROOT / "metrics.parquet")
    else:
        pit = pd.concat(frames, ignore_index=True)
    pit = pit[pit["metric_code"].astype(str) == "net_profit_deducted"].copy()
    want = {stock_to_cn(c) for c in codes}
    pit = pit[pit["instrument_key"].isin(want)]
    pit["available_time"] = pd.to_datetime(pit["available_time"], utc=True)
    pit["report_period_end"] = pd.to_datetime(pit["report_period_end"])
    pit = pit.sort_values(["instrument_key", "available_time", "report_period_end", "revision"])
    grouped: Dict[str, pd.DataFrame] = {k: g.reset_index(drop=True) for k, g in pit.groupby("instrument_key")}
    rows = []
    for day in days:
        kt = datetime(int(day[:4]), int(day[5:7]), int(day[8:10]), 7, 0, tzinfo=timezone.utc)
        kt_ts = pd.Timestamp(kt)
        for code in codes:
            g = grouped.get(stock_to_cn(code))
            val = np.nan
            if g is not None and not g.empty:
                vis = g[g["available_time"] <= kt_ts]
                if not vis.empty:
                    last = vis.iloc[-1]
                    same = vis[vis["available_time"] == last["available_time"]]
                    same = same.sort_values(["report_period_end", "revision"])
                    val = float(same.iloc[-1]["value"])
            rows.append({"date": day, "qlib_code": code, "net_profit_deducted": val})
    return pd.DataFrame(rows)


def pick_etf_expanding(day: str, close_map: pd.DataFrame) -> Dict[str, Any]:
    """ETF 扩张池：仅当日有效收盘且满 25 日的已上市成员可排序；空集则现金。"""
    scores = []
    rankable = []
    for code in ETF_CODES:
        rec: Dict[str, Any] = {
            "code": code,
            "score": None,
            "rankable": False,
            "reason": "missing_col",
            "n_valid_closes": 0,
            "close_t": None,
        }
        if code not in close_map.columns:
            scores.append(rec)
            continue
        px = close_map.at[day, code] if day in close_map.index else np.nan
        try:
            px_f = float(px)
        except (TypeError, ValueError):
            px_f = float("nan")
        rec["close_t"] = None if not np.isfinite(px_f) else px_f
        hist = close_map[code].loc[:day].dropna()
        hist = hist[hist > 0]
        rec["n_valid_closes"] = int(len(hist))
        # 未上市或当日无有效前复权收盘：不排序，也不当作停牌填充。
        if not (np.isfinite(px_f) and px_f > 0):
            rec["reason"] = "no_valid_close_t"
            scores.append(rec)
            continue
        if len(hist) < MOM_WIN:
            rec["reason"] = "short_hist"
            scores.append(rec)
            continue
        sc = mom_score(hist.iloc[-MOM_WIN:].to_numpy())
        if not np.isfinite(sc):
            rec["reason"] = "invalid_score"
            scores.append(rec)
            continue
        rec["score"] = float(sc)
        rec["rankable"] = True
        rec["reason"] = "ok"
        scores.append(rec)
        rankable.append(rec)
    # 并列按代码升序；不因得分 <= 0 改空仓。
    rankable = sorted(rankable, key=lambda r: (-r["score"], r["code"]))
    target = rankable[0]["code"] if rankable else None
    return {
        "signal_date": day,
        "scores": scores,
        "n_rankable": len(rankable),
        "rankable_codes": [r["code"] for r in rankable],
        "target": target,
        "reason": "ok" if target else "empty_rankable_cash",
    }


def etf_trade_ok(day: str, code: str, etf_open: pd.DataFrame, etf_vol: pd.DataFrame) -> bool:
    """ETF 开盘可成交：有有效开盘价且成交量>0。未上市当日不可交易。"""
    op = float(etf_open.at[day, code]) if code in etf_open.columns and day in etf_open.index else np.nan
    vol = float(etf_vol.at[day, code]) if code in etf_vol.columns and day in etf_vol.index else np.nan
    return bool(np.isfinite(op) and op > 0 and np.isfinite(vol) and vol > 0)


def last_valid_close_mark(close_raw: pd.DataFrame) -> pd.DataFrame:
    """停牌日面板收盘价记 0，不能当作成交价或归零盯市。仅向前沿用最近有效收盘做持仓估值/止损观察。"""
    marked = close_raw.astype(float).copy()
    marked = marked.where(marked > 0.0)
    return marked.ffill()


def last_valid_factor(factor_raw: pd.DataFrame) -> pd.DataFrame:
    """停牌日复权因子也可能记 0，送转识别只沿用最近有效因子。"""
    marked = factor_raw.astype(float).copy()
    marked = marked.where(marked > 0.0)
    return marked.ffill()


def apply_bonus_shares(
    day: str,
    prev_day: Optional[str],
    shares: Dict[str, int],
    cost_px: Dict[str, float],
    factor_px: pd.DataFrame,
    events: List[Dict[str, Any]],
) -> None:
    """除权除息日开盘前：后复权因子跳升视为送转，按比例增加持股并下调成本。现金分红不入账。"""
    if prev_day is None:
        return
    for code, sh in list(shares.items()):
        if sh <= 0 or code not in factor_px.columns:
            continue
        if day not in factor_px.index or prev_day not in factor_px.index:
            continue
        prev_f = float(factor_px.at[prev_day, code])
        cur_f = float(factor_px.at[day, code])
        if not (np.isfinite(prev_f) and np.isfinite(cur_f) and prev_f > 0 and cur_f > 0):
            continue
        ratio = cur_f / prev_f
        if ratio < BONUS_FACTOR_RATIO:
            continue
        new_sh = int(round(sh * ratio))
        if new_sh <= sh:
            continue
        shares[code] = new_sh
        if code in cost_px and cost_px[code] > 0:
            cost_px[code] = float(cost_px[code]) / ratio
        events.append(
            {
                "date": day,
                "asset": code,
                "factor_ratio": float(ratio),
                "shares_before": int(sh),
                "shares_after": int(new_sh),
            }
        )


def sell_exit_odd_lots(
    *,
    name: str,
    day: str,
    targets: Sequence[str],
    cash: float,
    shares: Dict[str, int],
    open_px: pd.DataFrame,
    sell_ok: Dict[Tuple[str, str], bool],
    trades: List[Dict[str, Any]],
    cost_px: Dict[str, float],
) -> float:
    """退出标的时卖出送转留下的零股。共享账本只卖整手，零股卖不掉会把小市值清仓卡死。"""
    target_set = set(targets)
    for asset in list(shares.keys()):
        sh = int(shares.get(asset, 0))
        if sh <= 0 or asset in target_set:
            continue
        if not bool(sell_ok.get((day, asset), False)):
            continue
        op = float(open_px.at[day, asset]) if asset in open_px.columns and day in open_px.index else np.nan
        if not (np.isfinite(op) and op > 0):
            continue
        notional = sh * op
        comm, stamp, total, _ = order_cost(pd.Timestamp(day), "sell", notional)
        cash += notional - total
        shares.pop(asset, None)
        cost_px.pop(asset, None)
        trades.append(
            {
                "sleeve": name,
                "date": day,
                "asset": asset,
                "buy_value": 0.0,
                "sell_value": notional,
                "raw_open": op,
                "actual_shares": 0,
                "reason": "sold_odd_lot",
            }
        )
    return cash


def mark_open_px(day: str, codes: Iterable[str], open_mark: pd.DataFrame) -> Dict[str, float]:
    """开盘估值价：停牌 0 价已在 open_mark 中沿用最近有效开盘。"""
    out: Dict[str, float] = {}
    for code in codes:
        if code in open_mark.columns and day in open_mark.index:
            out[code] = float(open_mark.at[day, code])
        else:
            out[code] = float("nan")
    return out


def run_sleeve_long(
    *,
    name: str,
    capital: float,
    dates: Sequence[str],
    signal_targets: Dict[str, Optional[List[str]]],
    open_px: pd.DataFrame,
    close_px: pd.DataFrame,
    open_mark: pd.DataFrame,
    factor_px: Optional[pd.DataFrame],
    buy_ok: Dict[Tuple[str, str], bool],
    sell_ok: Dict[Tuple[str, str], bool],
    ca_events: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """长窗单腿账本：沿用 COST_V1 差额换仓，并处理停牌估值与送转股数。"""
    cash = float(capital)
    shares: Dict[str, int] = {}
    cost_px: Dict[str, float] = {}
    nav_rows = []
    trades = []
    positions = []
    pending: Optional[List[str]] = None
    identity_max = 0.0
    lot_floor = 0
    untradable = 0
    ca_events = ca_events if ca_events is not None else []

    date_list = list(dates)
    for i, day in enumerate(date_list):
        prev_day = date_list[i - 1] if i > 0 else None
        if factor_px is not None:
            apply_bonus_shares(day, prev_day, shares, cost_px, factor_px, ca_events)
        if pending is not None:
            targets = list(pending or [])
            held = set(shares) | set(targets)
            equity_before, _ = mark_equity(cash, shares, mark_open_px(day, held, open_mark))
            weights = {c: 1.0 / len(targets) for c in targets} if targets else {}
            raw_open = {
                c: float(open_px.at[day, c]) if c in open_px.columns and day in open_px.index else np.nan
                for c in held
            }
            can_buy = {c: bool(buy_ok.get((day, c), False)) for c in held}
            can_sell = {c: bool(sell_ok.get((day, c), False)) for c in held}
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
            cash = sell_exit_odd_lots(
                name=name,
                day=day,
                targets=targets,
                cash=cash,
                shares=shares,
                open_px=open_px,
                sell_ok=sell_ok,
                trades=trades,
                cost_px=cost_px,
            )
            pending = None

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
        if day in signal_targets:
            pending = signal_targets[day]

    nav = pd.DataFrame(nav_rows)
    return {
        "nav": nav,
        "trades": pd.DataFrame(trades),
        "positions": pd.DataFrame(positions),
        "identity_max_abs_err": identity_max,
        "lot_floor": lot_floor,
        "untradable": untradable,
        "cost_px_end": cost_px,
        "ca_events": ca_events,
    }


def run_smallcap_sleeve_long(
    *,
    name: str,
    capital: float,
    dates: Sequence[str],
    signal_targets: Dict[str, Optional[List[str]]],
    open_px: pd.DataFrame,
    close_px: pd.DataFrame,
    open_mark: pd.DataFrame,
    factor_px: pd.DataFrame,
    buy_ok: Dict[Tuple[str, str], bool],
    sell_ok: Dict[Tuple[str, str], bool],
    ca_events: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """长窗小市值账本：周二换仓、止损、冷静期，并处理停牌估值与送转。"""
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
    ca_events = ca_events if ca_events is not None else []

    date_list = list(dates)
    for i, day in enumerate(date_list):
        just_started_cooldown = False
        prev_day = date_list[i - 1] if i > 0 else None
        apply_bonus_shares(day, prev_day, shares, cost_px, factor_px, ca_events)
        if pending is not None or force_flat:
            targets = [] if force_flat else list(pending or [])
            held = set(shares) | set(targets)
            equity_before, _ = mark_equity(cash, shares, mark_open_px(day, held, open_mark))
            weights = {c: 1.0 / len(targets) for c in targets} if targets else {}
            raw_open = {
                c: float(open_px.at[day, c]) if c in open_px.columns and day in open_px.index else np.nan
                for c in held
            }
            can_buy = {c: bool(buy_ok.get((day, c), False)) for c in held}
            can_sell = {c: bool(sell_ok.get((day, c), False)) for c in held}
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
            cash = sell_exit_odd_lots(
                name=name,
                day=day,
                targets=targets,
                cash=cash,
                shares=shares,
                open_px=open_px,
                sell_ok=sell_ok,
                trades=trades,
                cost_px=cost_px,
            )
            pending = None
            still_holding = any(int(v) > 0 for v in shares.values())
            if force_flat:
                if still_holding:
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
        weekday = pd.Timestamp(day).weekday()
        month_end_cash = is_month_end_before_cash(date_list, i)
        in_cash_regime = month in CASH_MONTHS or cooldown_left > 0 or force_flat
        if month_end_cash:
            pending = []
            if any(int(v) > 0 for v in shares.values()):
                force_flat = True
                flatten_reason = flatten_reason or "cash_month"
        elif weekday == 1:
            pending = [] if in_cash_regime else list(signal_targets.get(day) or [])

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
        "ca_events": ca_events,
    }


def probe_etf_parquet_span() -> Dict[str, Optional[str]]:
    """读取 ETF 全日线文件自身起止，不被 5 只候选代码过滤。"""
    from triple_sleeve_wh_etf_sc_hist_v1 import ETF_PATHS

    mins = []
    maxs = []
    for path in ETF_PATHS:
        df = pd.read_parquet(path, columns=["trade_date"])
        dts = pd.to_datetime(df["trade_date"].astype(str))
        mins.append(str(dts.min().date()))
        maxs.append(str(dts.max().date()))
    return {"min": min(mins) if mins else None, "max": max(maxs) if maxs else None}


def series_on_dates(nav_df: pd.DataFrame, dates: Sequence[str]) -> pd.Series:
    """净值表对齐到给定交易日。"""
    s = nav_df.set_index("date")["equity"].astype(float)
    s.index = s.index.astype(str)
    return s.reindex(list(dates))


def stats_block(series: pd.Series, bench_nav: pd.Series, start: str, end: str) -> Dict[str, Any]:
    """截取区间后计算年化/回撤/Sharpe；区间不足则返回短样本。"""
    sliced = slice_nav(series, start, end)
    return perf_stats(sliced, bench_nav)


def fmt_pct(value: Optional[float]) -> str:
    """报告用小数，缺失写 NA。"""
    if value is None or not np.isfinite(value):
        return "NA"
    return f"{float(value):.6f}"


def artifacts_ok() -> Tuple[bool, List[str]]:
    """关键产物是否齐全。"""
    missing = [name for name in KEY_ARTIFACTS if not (OUT / name).exists()]
    return (len(missing) == 0), missing


def main() -> None:
    """执行长窗诊断：审计、三腿回测、分段报告、gate。"""
    OUT.mkdir(parents=True, exist_ok=True)
    if not (OUT / "FROZEN_SPEC.md").exists():
        raise RuntimeError("必须先落盘 FROZEN_SPEC.md 再跑回测")

    # 若包内已有启动前快照则沿用，避免重跑时把中途状态当成 before。
    fwd_before_path = OUT / "forward_sha256_before.json"
    old_before_path = OUT / "old_packages_sha256_before.json"
    if fwd_before_path.exists():
        fwd_before = json.loads(fwd_before_path.read_text(encoding="utf-8"))
    else:
        fwd_before = snapshot_forward()
        write_json("forward_sha256_before.json", fwd_before)
    if old_before_path.exists():
        old_before = json.loads(old_before_path.read_text(encoding="utf-8"))
    else:
        old_before = snapshot_old_packages()
        write_json("old_packages_sha256_before.json", old_before)

    calendar = load_calendar()
    cal_end = calendar[-1]
    req_in_cal = REQUEST_START in calendar
    lookback_cal = [d for d in calendar if LOOKBACK_START <= d <= cal_end]
    research_cal = [d for d in calendar if REQUEST_START <= d <= min(REQUEST_END, cal_end)]

    print("[audit] loading ETF / members / panel ends", flush=True)
    etf = load_etf_bars()
    etf_cov = {}
    for code in ETF_CODES:
        sub = etf[etf["ts_code"] == code]
        etf_cov[code] = {
            "name": ETF_NAMES.get(code),
            "rows": int(len(sub)),
            "min": None if sub.empty else str(sub["trade_date"].min()),
            "max": None if sub.empty else str(sub["trade_date"].max()),
        }
    etf_end = min((v["max"] for v in etf_cov.values() if v["max"]), default=None)
    etf_span = probe_etf_parquet_span()
    etf_file_start = etf_span.get("min")
    etf_candidate_start = str(etf["trade_date"].min()) if not etf.empty else None

    asofs, by_asof = load_monthly_snapshots()
    start_asof = latest_asof(asofs, REQUEST_START)
    if start_asof != EXPECTED_PRE_ASOF:
        raise RuntimeError(f"起点 asof 期望 {EXPECTED_PRE_ASOF}，实际 {start_asof}")

    # 面板末日：只探 2026，避免全市场扫描。
    panel_probe = load_panel(["2026-11-01", "2026-12-31"])
    panel_end = None if panel_probe.empty else str(panel_probe["日期"].max())
    panel_start_probe = load_panel(["2005-01-01", "2005-01-31"])
    panel_start = None if panel_start_probe.empty else str(panel_start_probe["日期"].min())

    factor_files = list_factor_files()
    factor_start = pd.to_datetime(factor_files[0].stem).strftime("%Y-%m-%d") if factor_files else None
    factor_end = pd.to_datetime(factor_files[-1].stem).strftime("%Y-%m-%d") if factor_files else None
    # 连续可用：从后往前找，记录 2005-2007 空洞，不填补。
    factor_first_contiguous = None
    if factor_files:
        stems = [pd.to_datetime(p.stem).strftime("%Y-%m-%d") for p in factor_files]
        # 2007-04-02 起连续日频文件；更早只有 2000 年初碎片。
        later = [d for d in stems if d >= "2007-01-01"]
        factor_first_contiguous = later[0] if later else None

    idx_close_full = load_bin_series("sh000300", "close", calendar)
    idx_valid = idx_close_full.replace(0, np.nan)
    qlib_end = str(idx_valid.last_valid_index())
    qlib_start = str(idx_valid.first_valid_index())

    csi_txt_rows = []
    csi_path = Path("/Users/900game/.qlib/qlib_data/cn_data/instruments/csi300.txt")
    for line in csi_path.read_text().splitlines():
        parts = line.strip().split("\t")
        if len(parts) >= 3:
            csi_txt_rows.append((parts[0].upper(), parts[1], parts[2]))
    csi_member_start = min(r[1] for r in csi_txt_rows) if csi_txt_rows else None

    # 实际末日取共同可用日；ETF/快照更晚也不能把 A 股面板缺口填上。
    ends = [d for d in [cal_end, panel_end, factor_end, etf_end, qlib_end] if d]
    actual_end = min(ends) if ends else None
    if not actual_end:
        raise RuntimeError("无法确定实际末日")
    trade_dates = [d for d in research_cal if d <= actual_end]
    lookback_dates = [d for d in lookback_cal if d <= actual_end]
    if not trade_dates or trade_dates[0] != REQUEST_START:
        raise RuntimeError(f"交易窗起点异常: {trade_dates[:3]}")

    full_month_ends = set(month_end_dates(calendar))
    pre_month_ends = [d for d in lookback_dates if d in full_month_ends and d < REQUEST_START]
    pre_signal_day = pre_month_ends[-1] if pre_month_ends else None
    month_ends = [d for d in lookback_dates if d in full_month_ends and pre_signal_day and d >= pre_signal_day]
    missing_factor_days = [d for d in month_ends if not factor_path(d).exists()]
    present_factor_days = [d for d in month_ends if factor_path(d).exists()]

    print("[load] CSI300 mask / whitehorse panel", flush=True)
    csi_mask = load_csi300_mask(lookback_dates)
    csi_codes = [c for c in csi_mask.columns if bool(csi_mask[c].any())]

    used_asofs = sorted(
        {latest_asof(asofs, day) for day in trade_dates if latest_asof(asofs, day) is not None}
    )
    if pre_signal_day:
        pre_asof = latest_asof(asofs, pre_signal_day)
        if pre_asof:
            used_asofs = sorted(set(used_asofs) | {pre_asof})
    sc_union = sorted({code for asof in used_asofs for code in by_asof[asof]})

    print(f"[load] panel lookback {lookback_dates[0]}~{lookback_dates[-1]} csi={len(csi_codes)} sc={len(sc_union)}", flush=True)
    panel_wh = load_panel(lookback_dates, csi_codes)
    panel_sc = load_panel(lookback_dates, sc_union)
    present_sc = sorted(set(panel_sc["qlib_code"].unique()) & set(sc_union)) if not panel_sc.empty else []
    missing_sc = sorted(set(sc_union) - set(present_sc))

    open_wh = panel_wide(panel_wh, "开盘价", lookback_dates, csi_codes).astype(float)
    close_wh = panel_wide(panel_wh, "收盘价", lookback_dates, csi_codes).astype(float)
    factor_adj = panel_wide(panel_wh, "复权因子(后)", lookback_dates, csi_codes).astype(float)
    close_adj = close_wh * factor_adj
    paused_wh = panel_wide(panel_wh, "停牌标记", lookback_dates, csi_codes).fillna(1).astype(float) > 0
    high_wh = panel_wide(panel_wh, "涨停价", lookback_dates, csi_codes).astype(float)
    low_wh = panel_wide(panel_wh, "跌停价", lookback_dates, csi_codes).astype(float)
    print("[mask] whitehorse ST", flush=True)
    st_wh = build_st_mask(csi_codes, lookback_dates)

    sc_codes = present_sc
    open_sc = panel_wide(panel_sc, "开盘价", lookback_dates, sc_codes).astype(float)
    close_sc = panel_wide(panel_sc, "收盘价", lookback_dates, sc_codes).astype(float)
    paused_sc = panel_wide(panel_sc, "停牌标记", lookback_dates, sc_codes).fillna(1).astype(float) != 0
    mcap_sc = panel_wide(panel_sc, "总市值(元)", lookback_dates, sc_codes).astype(float)
    high_sc = panel_wide(panel_sc, "涨停价", lookback_dates, sc_codes).astype(float)
    low_sc = panel_wide(panel_sc, "跌停价", lookback_dates, sc_codes).astype(float)
    limit_sc = panel_wide(panel_sc, "涨跌停状态", lookback_dates, sc_codes)
    listing_raw = panel_sc.groupby("qlib_code")["首发上市日"].first() if not panel_sc.empty else pd.Series(dtype=object)
    listing = {c: pd.to_datetime(listing_raw.get(c), errors="coerce") for c in sc_codes}
    print("[mask] smallcap ST", flush=True)
    st_sc = build_st_mask(sc_codes, lookback_dates)

    etf_open = etf.pivot(index="trade_date", columns="ts_code", values="open").reindex(lookback_dates)
    etf_close = etf.pivot(index="trade_date", columns="ts_code", values="close").reindex(lookback_dates)
    etf_vol = etf.pivot(index="trade_date", columns="ts_code", values="vol").reindex(lookback_dates)

    # 选股仍用原始收盘（停牌日本来不可选）；盯市/止损改用最近有效收盘，避免把 0 价当成暴跌。
    close_wh_mark = last_valid_close_mark(close_wh)
    close_sc_mark = last_valid_close_mark(close_sc)
    etf_close_mark = last_valid_close_mark(etf_close)
    open_wh_mark = last_valid_close_mark(open_wh)
    open_sc_mark = last_valid_close_mark(open_sc)
    etf_open_mark = last_valid_close_mark(etf_open)
    factor_wh = last_valid_factor(factor_adj)
    factor_sc = last_valid_factor(panel_wide(panel_sc, "复权因子(后)", lookback_dates, sc_codes).astype(float))
    n_wh_zero_close = int(((close_wh <= 0) & close_wh.notna()).sum().sum())
    n_sc_zero_close = int(((close_sc <= 0) & close_sc.notna()).sum().sum())

    # 白马因子覆盖：缺文件日记 0，不填补。
    factor_cov_rows = []
    for day in month_ends:
        members = [c for c in csi_codes if day in csi_mask.index and bool(csi_mask.at[day, c])]
        fac = load_factor_day(day)
        if fac.empty:
            factor_cov_rows.append(
                {"date": day, "n_members": len(members), "n_factor": 0, "coverage": 0.0, "file_exists": False}
            )
            continue
        have = set(fac["code6"])
        n_hit = sum(1 for c in members if c[-6:] in have)
        factor_cov_rows.append(
            {
                "date": day,
                "n_members": len(members),
                "n_factor": n_hit,
                "coverage": n_hit / len(members) if members else 0.0,
                "file_exists": True,
            }
        )
    factor_cov = pd.DataFrame(factor_cov_rows)
    factor_cov.to_csv(OUT / "audit_whitehorse_factor_coverage.csv", index=False)
    present_cov = factor_cov[factor_cov["file_exists"]]
    coverage_min_present = None if present_cov.empty else float(present_cov["coverage"].min())

    print("[signal] temperature / whitehorse", flush=True)
    temps = temperature_series(idx_close_full, lookback_dates)
    temps.to_csv(OUT / "whitehorse_temperature.csv", header=True)
    deducted = load_deducted_profit_asof_fast(month_ends, csi_codes)
    deducted.to_csv(OUT / "whitehorse_deducted_profit_asof.csv", index=False)

    wh_signals = []
    wh_targets: Dict[str, Optional[List[str]]] = {}
    for day in month_ends:
        members = [c for c in csi_codes if day in csi_mask.index and bool(csi_mask.at[day, c])]
        fac = load_factor_day(day)
        ded_day = deducted[deducted["date"] == day]
        pick = pick_white_horse(
            day,
            members,
            close_adj=close_adj,
            paused=paused_wh,
            st=st_wh,
            open_raw=open_wh,
            high_limit=high_wh,
            low_limit=low_wh,
            temperature=str(temps.loc[day]),
            factors=fac,
            deducted=ded_day,
        )
        pick["factor_file_exists"] = bool(factor_path(day).exists())
        wh_signals.append(pick)
        wh_targets[day] = [pick["target"]] if pick["target"] else []
    write_json("signals_whitehorse.json", wh_signals)
    pd.DataFrame(
        [
            {
                "signal_date": s["signal_date"],
                "temperature": s["temperature"],
                "n_members": s["n_members"],
                "n_eligible": s["n_eligible"],
                "target": s["target"],
                "reason": s["reason"],
                "factor_file_exists": s["factor_file_exists"],
            }
            for s in wh_signals
        ]
    ).to_csv(OUT / "signals_whitehorse.csv", index=False)

    print("[signal] ETF expanding pool", flush=True)
    etf_signals = []
    etf_targets: Dict[str, Optional[List[str]]] = {}
    etf_cal_rows = []
    first_rankable = {code: None for code in ETF_CODES}
    first_all5 = None
    cash_signal_days = 0
    for day in trade_dates:
        pick = pick_etf_expanding(day, etf_close)
        etf_signals.append(pick)
        etf_targets[day] = [pick["target"]] if pick["target"] else []
        if pick["n_rankable"] == 0:
            cash_signal_days += 1
        for item in pick["scores"]:
            code = item["code"]
            if item["rankable"] and first_rankable[code] is None:
                first_rankable[code] = day
        if first_all5 is None and pick["n_rankable"] == len(ETF_CODES):
            first_all5 = day
        etf_cal_rows.append(
            {
                "date": day,
                "n_rankable": pick["n_rankable"],
                "rankable_codes": ",".join(pick["rankable_codes"]),
                "target": pick["target"] or "",
                "reason": pick["reason"],
                "cash": int(pick["n_rankable"] == 0),
            }
        )
    etf_cal = pd.DataFrame(etf_cal_rows)
    etf_cal.to_csv(OUT / "etf_expansion_calendar.csv", index=False)
    pd.DataFrame(
        [{"signal_date": s["signal_date"], "target": s["target"], "n_rankable": s["n_rankable"], "reason": s["reason"]} for s in etf_signals]
    ).to_csv(OUT / "signals_etf.csv", index=False)
    write_json("signals_etf_last.json", etf_signals[-1] if etf_signals else {})
    etf_expansion = {
        "etf_rule": ETF_RULE,
        "candidate_codes": list(ETF_CODES),
        "verified_first_listed": {code: etf_cov[code]["min"] for code in ETF_CODES},
        "first_rankable": first_rankable,
        "first_all5_rankable": first_all5,
        "cash_signal_days": cash_signal_days,
        "n_trade_dates": len(trade_dates),
        "etf_file_start": etf_file_start,
        "etf_end": etf_end,
        "no_index_proxy": True,
        "no_code_replace": True,
    }
    write_json("etf_expansion_calendar.json", etf_expansion)

    print("[signal] smallcap monthly last-asof", flush=True)
    daily_picks = {}
    signal_rows = []
    asof_lookahead = []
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
            close_raw=close_sc,
            paused=paused_sc,
            st=st_sc,
            mcap=mcap_sc,
            high_limit=high_sc,
            low_limit=low_sc,
            limit_flag=limit_sc,
            listing=listing,
        )
        rec["asof_date"] = asof
        rec["n_missing_panel"] = int(sum(1 for c in universe if c not in present_sc))
        daily_picks[day] = rec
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
    uni_meta = {
        "index_code": "399101.SZ",
        "universe_rule": UNIVERSE_RULE,
        "daily_pit": False,
        "current_snapshot_fill": False,
        "start_asof": start_asof,
        "asof_min": asofs[0],
        "asof_max": asofs[-1],
        "n_asofs_file": len(asofs),
        "used_asofs": used_asofs,
        "n_used_asofs": len(used_asofs),
        "n_universe_by_asof": {asof: len(by_asof[asof]) for asof in used_asofs},
        "n_union": len(sc_union),
        "n_in_panel": len(present_sc),
        "n_missing_panel": len(missing_sc),
        "missing_panel_codes": missing_sc,
        "first_tuesday": first_tuesday,
        "first_tuesday_asof": daily_picks[first_tuesday]["asof_date"],
        "n_tuesday_signals": len(signal_rows),
        "all_tuesday_asof_le_signal": all(r["asof_date"] <= r["signal_date"] for r in signal_rows),
        "mcap_min": MCAP_MIN,
        "mcap_max": MCAP_MAX,
    }
    write_json("universe_audit.json", uni_meta)
    pd.DataFrame(signal_rows).to_csv(OUT / "signals_smallcap_tuesday.csv", index=False)
    write_json("signals_smallcap_last.json", daily_picks[trade_dates[-1]])

    data_audit = {
        "request_start": REQUEST_START,
        "request_end": REQUEST_END,
        "request_start_in_calendar": req_in_cal,
        "lookback_start": LOOKBACK_START,
        "pre_signal_day": pre_signal_day,
        "qlib_calendar_start": calendar[0],
        "qlib_calendar_end": cal_end,
        "qlib_index_start": qlib_start,
        "qlib_index_end": qlib_end,
        "panel_start_probe": panel_start,
        "panel_end": panel_end,
        "factor_file_start": factor_start,
        "factor_file_end": factor_end,
        "factor_first_contiguous": factor_first_contiguous,
        "factor_month_end_missing": missing_factor_days,
        "factor_month_end_present_first": present_factor_days[0] if present_factor_days else None,
        "whitehorse_factor_coverage_min_when_file_exists": coverage_min_present,
        "etf_file_start": etf_file_start,
        "etf_file_end": etf_span.get("max"),
        "etf_candidate_start": etf_candidate_start,
        "etf_end": etf_end,
        "etf_coverage": etf_cov,
        "pause_zero_close_cells_whitehorse": n_wh_zero_close,
        "pause_zero_close_cells_smallcap": n_sc_zero_close,
        "mark_uses_last_valid_close": True,
        "bonus_factor_ratio": BONUS_FACTOR_RATIO,
        "cash_dividend_credited": False,
        "csi300_membership_start": csi_member_start,
        "csi300_n_codes": len(csi_codes),
        "members_399101_start": asofs[0],
        "members_399101_end": asofs[-1],
        "members_399101_n_asofs": len(asofs),
        "actual_start": trade_dates[0],
        "actual_end": actual_end,
        "n_trade_dates": len(trade_dates),
        "no_fill_request_end": True,
        "no_substitute_399101": True,
        "no_etf_index_proxy": True,
        "minute_data_used": False,
    }
    write_json("data_audit.json", data_audit)

    bench = idx_close_full.reindex(trade_dates).astype(float)
    bench_nav = bench / float(bench.dropna().iloc[0])
    bench_nav.index = bench_nav.index.astype(str)

    # 白马账本从起点前月末跑起，使 2006-01-04 能执行上一信号；报告净值从请求起点截取。
    wh_run_dates = ([pre_signal_day] if pre_signal_day else []) + trade_dates
    print("[trade] flags", flush=True)
    buy_wh: Dict[Tuple[str, str], bool] = {}
    sell_wh: Dict[Tuple[str, str], bool] = {}
    for day in wh_run_dates:
        for code in csi_codes:
            buy_wh[(day, code)] = can_trade_stock(day, code, "buy", open_wh, high_wh, low_wh, paused_wh)
            sell_wh[(day, code)] = can_trade_stock(day, code, "sell", open_wh, high_wh, low_wh, paused_wh)
    buy_etf: Dict[Tuple[str, str], bool] = {}
    sell_etf: Dict[Tuple[str, str], bool] = {}
    for day in trade_dates:
        for code in ETF_CODES:
            ok = etf_trade_ok(day, code, etf_open, etf_vol)
            buy_etf[(day, code)] = ok
            sell_etf[(day, code)] = ok
    buy_sc: Dict[Tuple[str, str], bool] = {}
    sell_sc: Dict[Tuple[str, str], bool] = {}
    for day in trade_dates:
        for code in sc_codes:
            buy_sc[(day, code)] = can_trade_stock(day, code, "buy", open_sc, high_sc, low_sc, paused_sc)
            sell_sc[(day, code)] = can_trade_stock(day, code, "sell", open_sc, high_sc, low_sc, paused_sc)

    after_start = first_all5 or actual_end
    before_end_candidates = [d for d in trade_dates if first_all5 and d < first_all5]
    before_end = before_end_candidates[-1] if before_end_candidates else None
    segments = {
        "full": (trade_dates[0], actual_end),
        "before_all5": (trade_dates[0], before_end) if before_end else None,
        "after_all5": (after_start, actual_end) if first_all5 else None,
        "overlap_old_diag": (OLD_DIAG_START, actual_end),
    }

    results: Dict[str, Any] = {}
    identity_ok = True
    for capital in CAPITALS:
        tag = f"{int(capital / 1000)}k"
        print(f"[backtest] {tag}", flush=True)
        wh_ca: List[Dict[str, Any]] = []
        sc_ca: List[Dict[str, Any]] = []
        wh = run_sleeve_long(
            name="whitehorse",
            capital=capital * W_WH,
            dates=wh_run_dates,
            signal_targets=wh_targets,
            open_px=open_wh,
            close_px=close_wh_mark,
            open_mark=open_wh_mark,
            factor_px=factor_wh,
            buy_ok=buy_wh,
            sell_ok=sell_wh,
            ca_events=wh_ca,
        )
        etf_res = run_sleeve_long(
            name="etf",
            capital=capital * W_ETF,
            dates=trade_dates,
            signal_targets=etf_targets,
            open_px=etf_open,
            close_px=etf_close_mark,
            open_mark=etf_open_mark,
            factor_px=None,
            buy_ok=buy_etf,
            sell_ok=sell_etf,
        )
        sc = run_smallcap_sleeve_long(
            name="smallcap",
            capital=capital * W_SC,
            dates=trade_dates,
            signal_targets={d: daily_picks[d]["target"] for d in trade_dates},
            open_px=open_sc,
            close_px=close_sc_mark,
            open_mark=open_sc_mark,
            factor_px=factor_sc,
            buy_ok=buy_sc,
            sell_ok=sell_sc,
            ca_events=sc_ca,
        )
        write_json(f"ca_events_whitehorse_{tag}.json", wh_ca)
        write_json(f"ca_events_smallcap_{tag}.json", sc_ca)
        wh_nav = series_on_dates(wh["nav"], trade_dates)
        etf_nav = series_on_dates(etf_res["nav"], trade_dates)
        sc_nav = series_on_dates(sc["nav"], trade_dates)
        if wh_nav.isna().any() or etf_nav.isna().any() or sc_nav.isna().any():
            raise RuntimeError(f"{tag} 净值未能对齐交易窗")
        combo = (wh_nav + etf_nav + sc_nav).rename("combo")

        pd.DataFrame({"date": trade_dates, "equity": wh_nav.to_numpy(), "sleeve": "whitehorse"}).to_csv(
            OUT / f"nav_whitehorse_{tag}.csv", index=False
        )
        pd.DataFrame({"date": trade_dates, "equity": etf_nav.to_numpy(), "sleeve": "etf"}).to_csv(
            OUT / f"nav_etf_{tag}.csv", index=False
        )
        sc["nav"].to_csv(OUT / f"nav_smallcap_{tag}.csv", index=False)
        pd.DataFrame(
            {
                "date": trade_dates,
                "whitehorse": wh_nav.to_numpy(),
                "etf": etf_nav.to_numpy(),
                "smallcap": sc_nav.to_numpy(),
                "combo": combo.to_numpy(),
                "hs300_norm": bench_nav.to_numpy(),
            }
        ).to_csv(OUT / f"nav_combo_diagnostic_{tag}.csv", index=False)
        wh["trades"].to_csv(OUT / f"trades_whitehorse_{tag}.csv", index=False)
        etf_res["trades"].to_csv(OUT / f"trades_etf_{tag}.csv", index=False)
        sc["trades"].to_csv(OUT / f"trades_smallcap_{tag}.csv", index=False)

        def _seg_stats(series: pd.Series) -> Dict[str, Any]:
            out: Dict[str, Any] = {}
            for name, bounds in segments.items():
                if bounds is None:
                    out[name] = {"unavailable": True}
                    continue
                start, end = bounds
                out[name] = stats_block(series, bench_nav, start, end)
            return out

        sleeve_meta = {
            "whitehorse": {
                "identity_max_abs_err": wh["identity_max_abs_err"],
                "lot_floor": wh["lot_floor"],
                "untradable": wh["untradable"],
                "n_trades": int(len(wh["trades"])),
            },
            "etf": {
                "identity_max_abs_err": etf_res["identity_max_abs_err"],
                "lot_floor": etf_res["lot_floor"],
                "untradable": etf_res["untradable"],
                "n_trades": int(len(etf_res["trades"])),
                "n_days_flat": int((etf_res["nav"]["n_holdings"] == 0).sum()),
            },
            "smallcap": {
                "identity_max_abs_err": sc["identity_max_abs_err"],
                "lot_floor": sc["lot_floor"],
                "untradable": sc["untradable"],
                "n_trades": int(len(sc["trades"])),
                "n_stop": sc["n_stop"],
                "n_days_flat": int((sc["nav"]["n_holdings"] == 0).sum()),
            },
        }
        for meta in sleeve_meta.values():
            if float(meta["identity_max_abs_err"]) > 1e-6:
                identity_ok = False
        stats = {
            "capital": capital,
            "sleeves": sleeve_meta,
            "whitehorse": _seg_stats(wh_nav),
            "etf": _seg_stats(etf_nav),
            "smallcap": _seg_stats(sc_nav),
            "combo": _seg_stats(combo),
            "diagnostic_only": True,
        }
        write_json(f"summary_{tag}.json", stats)
        results[tag] = stats

    write_json("summary.json", results)

    fwd_after = snapshot_forward()
    write_json("forward_sha256_after.json", fwd_after)
    old_after = snapshot_old_packages()
    write_json("old_packages_sha256_after.json", old_after)
    forward_untouched = fwd_before == fwd_after and bool(fwd_before)
    old_untouched = old_before == old_after and bool(old_before)

    # 先写一份临时 REPORT/gate，再按产物齐全性终裁。
    def _line(tag: str, sleeve: str, seg: str) -> str:
        block = results[tag][sleeve].get(seg, {})
        return (
            f"- {sleeve} {seg} 年化 {fmt_pct(block.get('annual_return'))}，"
            f"最大回撤 {fmt_pct(block.get('max_drawdown'))}，Sharpe {fmt_pct(block.get('sharpe'))}"
        )

    report_lines = [
        f"# {PACKAGE}",
        "",
        "Paper=NO，Live=NO。本包是 2006 起三腿长窗非正式诊断。",
        "ETF 使用已上市扩张池；399101 为月度 last-asof，不是日频 PIT。",
        "不得升级正式 HIST，不得把诊断收益写成 Paper/Live 或官方 PIT 结论。",
        f"Forward 未改：{forward_untouched}。旧包未改：{old_untouched}。",
        "",
        "## 窗口与数据源",
        f"- 请求区间：{REQUEST_START} ~ {REQUEST_END}",
        f"- 实际区间：{trade_dates[0]} ~ {actual_end}",
        f"- Qlib 日历：{calendar[0]} ~ {cal_end}",
        f"- 沪深300 收盘：{qlib_start} ~ {qlib_end}",
        f"- A 股面板：探测起点 {panel_start}，末日 {panel_end}",
        f"- 日频因子文件：最早 {factor_start}，连续可用起点 {factor_first_contiguous}，末日 {factor_end}",
        f"- 白马月末缺因子文件（不填补，信号空仓）：{missing_factor_days}",
        f"- 有因子文件时白马覆盖率最低：{coverage_min_present}",
        f"- ETF 前复权：文件起点 {etf_file_start}，文件末日 {etf_span.get('max')}；五只候选最早上市 {etf_candidate_start}，候选末日 {etf_end}",
        f"- 停牌日面板收盘价记 0：白马宽表 {n_wh_zero_close} 格，小市值宽表 {n_sc_zero_close} 格。盯市与止损观察沿用最近有效收盘，不把 0 价写成收益。选股仍看原始价与停牌标记。",
        f"- 送转：后复权因子单日比 >= {BONUS_FACTOR_RATIO:.2f} 时调增持股并下调成本；现金分红不入账。买入仍用 100 股整手；退出时允许卖出送转零股，避免清仓卡死。",
        f"- CSI300 成分区间起点：{csi_member_start}",
        f"- 399101 月度快照：{asofs[0]} ~ {asofs[-1]}，{len(asofs)} 个 asof；起点 asof {start_asof}",
        f"- 小市值历史并集 {uni_meta['n_union']}，面板覆盖 {uni_meta['n_in_panel']}，缺失 {uni_meta['n_missing_panel']}（缺则当日不可选）",
        "",
        "## ETF 扩张池日历",
        f"- 规则：{ETF_RULE}；候选代码不变，未上市不排序、不用指数或其它代码代理",
    ]
    for code in ETF_CODES:
        report_lines.append(
            f"- {code} {ETF_NAMES.get(code)} 上市首日 {etf_cov[code]['min']}，首个可排序日 {first_rankable[code]}"
        )
    report_lines += [
        f"- 五只全部可排序首日：{first_all5}",
        f"- 可排序集合为空的现金信号日：{cash_signal_days}",
        "",
        "## 绩效（分段只报告，不选优）",
    ]
    for tag in ("100k", "200k"):
        report_lines.append(f"### {tag}")
        for sleeve in ("whitehorse", "etf", "smallcap", "combo"):
            for seg in ("full", "before_all5", "after_all5", "overlap_old_diag"):
                report_lines.append(_line(tag, sleeve, seg))
        report_lines.append("")
    report_lines += [
        "## 必须单独声明",
        "- 扩张池改变了原卡 ETF 规则：原 HIST 窗口内五只均已上市，本包在上市前持现金、按已上市子集排序。",
        "- 月度 399101 成分不是日频 PIT。",
        "- 重叠段从 2021-10-15 切片本包长窗净值，起点持仓承接 2006 以来路径，不是旧诊断当日空仓重启。",
        "- 不得升级正式 HIST，不得把 pit_399101 写成 PASS。",
        "- 不授权 Paper/Live。",
        f"- 生成时间 UTC：{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(report_lines), encoding="utf-8")

    ok_artifacts, missing_artifacts = artifacts_ok()
    # REPORT/gate 自身在终裁前写入；artifacts_ok 此时应只可能缺 gate.json。
    missing_except_gate = [n for n in missing_artifacts if n != "gate.json"]
    books_ok = bool(identity_ok)
    verdict = (
        "DIAGNOSTIC_ONLY"
        if books_ok and forward_untouched and old_untouched and not missing_except_gate
        else "FAIL"
    )
    gate = {
        "package": PACKAGE,
        "diagnostic_only": True,
        "pit_399101": "FAIL",
        "official_hist_verdict": "FAIL",
        "etf_rule": ETF_RULE,
        "universe": UNIVERSE_RULE,
        "daily_pit": False,
        "forward_untouched": bool(forward_untouched),
        "old_packages_untouched": bool(old_untouched),
        "ledger_identity_ok": bool(books_ok),
        "artifacts_ok": bool(ok_artifacts or (missing_artifacts == ["gate.json"])),
        "paper": "NO",
        "live": "NO",
        "request_start": REQUEST_START,
        "request_end": REQUEST_END,
        "actual_start": trade_dates[0],
        "actual_end": actual_end,
        "etf_first_rankable": first_rankable,
        "etf_first_all5_rankable": first_all5,
        "etf_cash_signal_days": cash_signal_days,
        "factor_month_end_missing": missing_factor_days,
        "verdict": verdict,
        "notes": [
            "非正式诊断，不得升级正式 HIST",
            "月度 399101 不是日频 PIT",
            "ETF 扩张池是相对原卡的唯一策略变更",
            "白马月末缺因子文件时该腿空仓，未静默填补",
            "请求末日之后的缺口未填补",
        ],
    }
    write_json("gate.json", gate)
    ok_artifacts, missing_artifacts = artifacts_ok()
    if not ok_artifacts:
        gate["artifacts_ok"] = False
        gate["missing_artifacts"] = missing_artifacts
        gate["verdict"] = "FAIL"
        write_json("gate.json", gate)
    print(json.dumps(_jsonable(gate), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
