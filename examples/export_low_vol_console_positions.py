#!/usr/bin/env python3
"""把低波动和动量基线的样本外持仓写进模型训练控制台列表。

控制台历史只认 examples/console/data/runs/*_positions.json。
每个策略、每档资金各一行，因为持仓页是一条账户曲线。
不改已有实验文件，不改 EP Forward。Paper=NO，Live=NO。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

_EXAMPLES = Path(__file__).resolve().parent
_BENCH = _EXAMPLES / "benchmarks" / "LightGBM"
for _p in (str(_EXAMPLES), str(_BENCH)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import portfolio_low_vol_21d_oos_01 as port  # noqa: E402
import pit_turnover_audit_01 as base  # noqa: E402
from export_positions_view import (  # noqa: E402
    DEFAULT_INDUSTRY_MAP,
    NAME_MAP_PATH,
    aggregate_industries,
    load_industry_intervals,
    load_or_build_name_map,
)
from console_strategy_identity import stamp_payload  # noqa: E402
from console_nontrain_ic import load_backfill_ic  # noqa: E402

OUT_DIR = _EXAMPLES / "console" / "data" / "runs"
ALPHA_REPORT = _EXAMPLES / "factor_lab_output" / "ALPHA_LOW_VOL_21D_OOS_01" / "alpha_report.json"
# 低波动的 21 日截面 IC，写到持仓页卡片。动量基线没有单独的 Alpha 包。
LOW_VOL_EXPR = port.EXPRESSION
MOM_EXPR = "Ref($close,21)/Ref($close,252)-1"


def _inst(code: str) -> str:
    """控制台名称表用 SZ000001 这种大写代码。"""
    return str(code).strip().upper()


def _count_day(dates: List[str], buy_date: str, today: str) -> int:
    """买入日到当天的交易日数，含两端。"""
    if buy_date not in dates or today not in dates:
        return 1
    return dates.index(today) - dates.index(buy_date) + 1


def _days_payload(
    books: List[dict],
    name_map: Dict[str, str],
    intervals,
) -> List[dict]:
    """把账本变成持仓页要的 hold / buy / sell。"""
    dates = [b["date"] for b in books]
    buy_dates: Dict[str, str] = {}
    buy_prices: Dict[str, float] = {}
    days: List[dict] = []
    for book in books:
        date = book["date"]
        account = float(book["account_value"])
        shares: Dict[str, int] = book["shares"]
        prices: Dict[str, float] = book["prices"]
        sell_items = []
        for ev in book["sells"]:
            code = _inst(ev["code"])
            raw_code = ev["code"]
            buy_date = buy_dates.pop(raw_code, None)
            buy_price = buy_prices.pop(raw_code, None)
            sell_price = float(ev["price"])
            ret = None
            if buy_price and sell_price:
                ret = sell_price / float(buy_price) - 1.0
            sell_items.append(
                {
                    "instrument": code,
                    "name": name_map.get(code, ""),
                    "buy_date": buy_date,
                    "amount": int(ev["amount"]),
                    "price": sell_price,
                    "raw_price": sell_price,
                    "weight": None,
                    "count_day": _count_day(dates, buy_date, date) if buy_date else None,
                    "action": "sell",
                    "buy_price": buy_price,
                    "sell_price": sell_price,
                    "sell_raw_price": sell_price,
                    "return_rate": ret,
                }
            )
        hold = []
        buy_items = []
        for code in sorted(shares):
            sh = int(shares[code])
            if code in book["buys"]:
                buy_dates[code] = date
                if code in prices:
                    buy_prices[code] = float(prices[code])
            px = prices.get(code)
            weight = (sh * px / account) if px and account else None
            shown = _inst(code)
            item = {
                "instrument": shown,
                "name": name_map.get(shown, ""),
                "buy_date": buy_dates.get(code),
                "amount": sh,
                "price": px,
                "raw_price": px,
                "weight": weight,
                "count_day": _count_day(dates, buy_dates.get(code, date), date),
                "action": "buy" if code in book["buys"] else "hold",
                "buy_price": None,
                "sell_price": None,
                "sell_raw_price": None,
                "return_rate": None,
            }
            hold.append(item)
            if code in book["buys"]:
                buy_items.append(item)
        days.append(
            {
                "date": date,
                "cash": float(book["cash"]),
                "account_value": account,
                "n_hold": len(hold),
                "n_buy": len(buy_items),
                "n_sell": len(sell_items),
                "hold": hold,
                "buy": buy_items,
                "sell": sell_items,
                "industries": aggregate_industries(hold, date, intervals),
            }
        )
    return days


def _yearly(excess: pd.Series) -> dict:
    """按自然年给出含成本超额。净值里已经扣过费用。"""
    rows = []
    if excess.empty:
        return {"rows": rows}
    for year, part in excess.groupby(excess.index.year):
        part = part.dropna()
        if part.empty:
            continue
        compound = float((1.0 + part).prod() - 1.0)
        ann = float((1.0 + compound) ** (252.0 / len(part)) - 1.0) if len(part) else None
        def _num(value: float):
            if value is None or not np.isfinite(value):
                return None
            return float(value)

        rows.append(
            {
                "year": int(year),
                "annualized_without_cost": _num(ann),
                "annualized_with_cost": _num(ann),
                "cum_excess_with_cost": _num(compound),
                "cum_excess_with_cost_compound": _num(compound),
                "n_days": int(len(part)),
            }
        )
    return {"rows": rows}


def _metrics(stats: dict, bench: pd.Series, ic: Dict[str, float]) -> dict:
    """持仓页顶部卡片。超额年化沿用这次实验的复利口径，不是日均乘 238。"""
    nav = stats["nav"].copy()
    nav.index = pd.to_datetime(nav.index).normalize()
    prices = bench.copy()
    prices.index = pd.to_datetime(prices.index).normalize()
    prices = prices.reindex(nav.index)
    port_ret = nav.pct_change().iloc[1:]
    # 基准是收盘价，先对齐到净值日期再算日收益。
    bench_ret = prices.pct_change().iloc[1:]
    excess = (port_ret - bench_ret).dropna()
    n = int(len(port_ret))
    end_nav = float(nav.iloc[-1])
    b0 = float(prices.iloc[0]) if len(prices) else float("nan")
    b1 = float(prices.iloc[-1]) if len(prices) else float("nan")
    port_ann = end_nav ** (252.0 / n) - 1.0 if n and end_nav > 0 else float("nan")
    bench_ann = (b1 / b0) ** (252.0 / n) - 1.0 if n and b0 > 0 else float("nan")
    excess_ann = port_ann - bench_ann
    std = float(excess.std(ddof=1)) if len(excess) > 1 else float("nan")
    ir = float(excess.mean() / std * np.sqrt(252.0)) if std and std > 0 else float("nan")
    cum = (1.0 + excess).cumprod()
    mdd = float((cum / cum.cummax() - 1.0).min()) if len(cum) else float("nan")

    def _num(value: float):
        """JSON 不接受 NaN。缺数就留空。"""
        if value is None or not np.isfinite(value):
            return None
        return float(value)

    port = {
        "annualized_return": _num(excess_ann),
        "information_ratio": _num(ir),
        "max_drawdown": _num(mdd),
        "mean": _num(float(excess.mean())) if len(excess) else None,
        "std": _num(std),
    }
    return {
        "IC": ic.get("IC"),
        "ICIR": ic.get("ICIR"),
        "Rank IC": ic.get("Rank IC"),
        "Rank ICIR": ic.get("Rank ICIR"),
        "port": {
            "excess_return_with_cost": port,
            "excess_with_cost": port,
        },
        "yearly": _yearly(excess),
    }


def _low_vol_ic() -> Dict[str, float]:
    """读取已经算过的 21 日 IC，不重新做截面。"""
    if not ALPHA_REPORT.is_file():
        return {}
    data = json.loads(ALPHA_REPORT.read_text(encoding="utf-8"))
    h21 = (data.get("horizon_stats") or {}).get("21") or {}
    # Alpha 包只存了均值和 Newey-West t，没有 ICIR。卡片只填均值，避免把 t 值当成 IR。
    return {
        "IC": h21.get("ic_mean"),
        "Rank IC": h21.get("rankic_mean"),
    }


def _prepare(expression: str):
    """拉一次行情和调仓计划。expression 只决定选哪套信号。"""
    calendar = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    oos_days = base.slice_days(calendar, base.OOS_START, base.OOS_END)
    oos = [pd.Timestamp(str(d)) for d in oos_days]
    records, _bad = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, oos_days)
    symbols = sorted({c.lower() for day in oos_days for c in members[day]})
    factor, raw_open, raw_close, volume, bench = port._load(symbols, expression)
    plans = {}
    for idx in range(0, len(oos), port.STEP):
        if idx + 1 >= len(oos):
            continue
        ranked = port._select(factor, members, oos[idx])
        plans[oos[idx + 1]] = [(code, value) for code, value, _rank, flag in ranked if flag]
    bench = bench.copy()
    bench.index = pd.to_datetime(bench.index)
    return oos, plans, factor, raw_open, raw_close, volume, bench


def _write(exp_name: str, stats: dict, bench: pd.Series, ic: Dict[str, float], days: List[dict]) -> Path:
    """写成控制台能扫到的 *_positions.json。"""
    metrics = _metrics(stats, bench, ic)
    payload = {
        "exp_name": exp_name,
        "recorder_id": None,
        "start": days[0]["date"] if days else "",
        "end": days[-1]["date"] if days else "",
        "first_account_value": days[0]["account_value"] if days else None,
        "last_account_value": days[-1]["account_value"] if days else None,
        "metrics": {k: v for k, v in metrics.items() if k != "yearly"},
        "yearly_excess": metrics["yearly"],
        "days": days,
        "paper": False,
        "live": False,
    }
    # 加入列表时标明规则策略，避免和训练模型混在一起。
    stamp_payload(payload, exp_name)
    # Alpha 包没存标准差；ICIR 两项取回填结果（均值已核对与 Alpha 包一致）。MOM12-1 未登记则不变。
    payload["metrics"].update(load_backfill_ic(payload.get("strategy_id") or ""))
    path = OUT_DIR / f"{exp_name}_positions.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    excess = payload["metrics"]["port"]["excess_with_cost"]["annualized_return"]
    print(
        f"wrote {path.name} days={len(days)} "
        f"ann={stats['annual_return']} excess={excess} sharpe={stats['sharpe']}",
        flush=True,
    )
    return path


def main() -> None:
    """导出低波动与 MOM12-1 的 10 万、20 万四条持仓。"""
    name_map = load_or_build_name_map(NAME_MAP_PATH)
    intervals = load_industry_intervals(DEFAULT_INDUSTRY_MAP)
    low_ic = _low_vol_ic()
    jobs = (
        ("LOW_VOL_21D_OOS_100k", LOW_VOL_EXPR, 100_000.0, low_ic),
        ("LOW_VOL_21D_OOS_200k", LOW_VOL_EXPR, 200_000.0, low_ic),
        ("MOM12_1_OOS_100k", MOM_EXPR, 100_000.0, {}),
        ("MOM12_1_OOS_200k", MOM_EXPR, 200_000.0, {}),
    )
    # 同一表达式的两档资金共用行情，避免重复读盘。
    cache = {}
    for exp_name, expression, capital, ic in jobs:
        if expression not in cache:
            cache[expression] = _prepare(expression)
        oos, plans, factor, raw_open, raw_close, volume, bench = cache[expression]
        stats = port._run_one(capital, oos, plans, factor, raw_open, raw_close, volume)
        days = _days_payload(stats["books"], name_map, intervals)
        _write(exp_name, stats, bench, ic, days)


if __name__ == "__main__":
    main()
