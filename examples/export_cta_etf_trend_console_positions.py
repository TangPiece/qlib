#!/usr/bin/env python3
"""把已通过的商品/黄金 ETF 趋势 CTA 持仓写进模型训练控制台「历史训练结果」。

只读研究包已落盘的日净值、持仓和成交，不重跑回测。
v1 是 MA20/MA60 趋势跟随；v2 在买入时加低波动过滤，不自动替换 v1。
样本外卡片年化写账户年化；最大回撤用账户净值高点回落。
这两条没有截面 IC。Paper=NO，Live=NO，不改 EP Forward。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

_EXAMPLES = Path(__file__).resolve().parent
OUT_DIR = _EXAMPLES / "console" / "data" / "runs"

import sys

if str(_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(_EXAMPLES))
from console_strategy_identity import stamp_payload  # noqa: E402
from console_nontrain_ic import load_backfill_ic  # noqa: E402

# 研究包冻结宇宙与简称，名称表按 ETF 代码写死，不走股票名称缓存。
ETF_NAMES = {
    "518880.SH": "华安易富黄金ETF",
    "159980.SZ": "大成有色金属期货ETF",
    "159981.SZ": "建信易盛郑商所能源化工期货ETF",
    "159985.SZ": "华夏饲料豆粕期货ETF",
}
UNIVERSE = ["518880.SH", "159980.SZ", "159981.SZ", "159985.SZ"]

# 样本外从 2020-12-31 收盘权益起算，和报告起点一致。
OOS_START_SNAP = 20201231
OOS_FIRST = 20210104
OOS_END = 20261211

V1_DIR = _EXAMPLES / "factor_lab_output" / "DeepSeek_CTA_ETF_Trend_v1"
V2_DIR = _EXAMPLES / "factor_lab_output" / "DeepSeek_CTA_ETF_Trend_v2_LowVol"


def _iso(date_int: int) -> str:
    """把研究包的 YYYYMMDD 转成持仓页用的 YYYY-MM-DD。"""
    text = f"{int(date_int):08d}"
    return f"{text[:4]}-{text[4:6]}-{text[6:8]}"


def _num(value) -> Optional[float]:
    """JSON 不接受 NaN。缺数就留空。"""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(number):
        return None
    return number


def _count_day(dates: List[str], buy_date: Optional[str], today: str) -> Optional[int]:
    """买入日到当天的交易日数，含两端。"""
    if not buy_date or buy_date not in dates or today not in dates:
        return None
    return dates.index(today) - dates.index(buy_date) + 1


def _load_trades(path: Path) -> pd.DataFrame:
    """读取成交。日期保持整数，便于和日持仓对齐。"""
    trades = pd.read_csv(path)
    trades["date"] = trades["date"].astype(int)
    trades["code"] = trades["code"].astype(str)
    trades["action"] = trades["action"].astype(str).str.upper()
    return trades


def _v1_books() -> Tuple[List[dict], pd.Series]:
    """从 v1 日持仓还原每天股数、收盘价和现金。"""
    holdings = pd.read_csv(V1_DIR / "daily_holdings.csv")
    holdings["date"] = holdings["date"].astype(int)
    books: List[dict] = []
    nav_idx = []
    nav_val = []
    # 列名带点号，不能用 itertuples 属性访问。
    for rec in holdings.to_dict(orient="records"):
        shares: Dict[str, int] = {}
        prices: Dict[str, float] = {}
        for code in UNIVERSE:
            sh = int(rec.get(f"shares_{code}") or 0)
            close = rec.get(f"close_{code}")
            if sh > 0:
                shares[code] = sh
                if pd.notna(close) and float(close) > 0:
                    prices[code] = float(close)
        books.append(
            {
                "date_int": int(rec["date"]),
                "date": _iso(rec["date"]),
                "cash": float(rec["cash"]),
                "account_value": float(rec["equity"]),
                "shares": shares,
                "prices": prices,
            }
        )
        nav_idx.append(pd.Timestamp(_iso(rec["date"])))
        nav_val.append(float(rec["equity"]))
    nav = pd.Series(nav_val, index=pd.DatetimeIndex(nav_idx), name="nav")
    return books, nav


def _v2_books() -> Tuple[List[dict], pd.Series]:
    """从 v2 日净值还原持仓。估值价用权重 × 权益 / 股数，与回测市值一致。"""
    nav_df = pd.read_csv(V2_DIR / "daily_nav.csv")
    nav_df["date"] = nav_df["date"].astype(int)
    weight_col = {
        "518880.SH": "weight_518880",
        "159980.SZ": "weight_159980",
        "159981.SZ": "weight_159981",
        "159985.SZ": "weight_159985",
    }
    books: List[dict] = []
    nav_idx = []
    nav_val = []
    for row in nav_df.itertuples(index=False):
        positions = json.loads(row.positions)
        shares: Dict[str, int] = {}
        prices: Dict[str, float] = {}
        equity = float(row.equity)
        for code in UNIVERSE:
            sh = int(positions.get(code, 0) or 0)
            if sh <= 0:
                continue
            shares[code] = sh
            weight = float(getattr(row, weight_col[code]) or 0.0)
            if equity > 0 and weight > 0:
                prices[code] = weight * equity / sh
        books.append(
            {
                "date_int": int(row.date),
                "date": _iso(row.date),
                "cash": float(row.cash),
                "account_value": equity,
                "shares": shares,
                "prices": prices,
            }
        )
        nav_idx.append(pd.Timestamp(_iso(row.date)))
        nav_val.append(equity)
    nav = pd.Series(nav_val, index=pd.DatetimeIndex(nav_idx), name="nav")
    return books, nav


def _attach_trades(books: List[dict], trades: pd.DataFrame) -> None:
    """按成交日把买卖挂到账本上。无成交日保持空列表。"""
    grouped: Dict[int, List[dict]] = {}
    for rec in trades.to_dict(orient="records"):
        grouped.setdefault(int(rec["date"]), []).append(rec)
    for book in books:
        day_trades = grouped.get(int(book["date_int"]), [])
        book["buys"] = [t for t in day_trades if t["action"] == "BUY"]
        book["sells"] = [t for t in day_trades if t["action"] == "SELL"]


def _days_payload(books: List[dict], emit_from: int, emit_to: int) -> List[dict]:
    """先扫完整段历史记下买入日，再只导出样本外窗口。"""
    dates = [b["date"] for b in books]
    buy_dates: Dict[str, str] = {}
    buy_prices: Dict[str, float] = {}
    days: List[dict] = []
    for book in books:
        date = book["date"]
        account = float(book["account_value"])
        sell_items = []
        for ev in book["sells"]:
            code = str(ev["code"])
            buy_date = buy_dates.pop(code, None)
            buy_price = buy_prices.pop(code, None)
            sell_price = float(ev["exec_price"])
            ret = None
            if buy_price and sell_price:
                ret = sell_price / float(buy_price) - 1.0
            sell_items.append(
                {
                    "instrument": code,
                    "name": ETF_NAMES.get(code, ""),
                    "buy_date": buy_date,
                    "amount": int(ev["shares"]),
                    "price": sell_price,
                    "raw_price": sell_price,
                    "weight": None,
                    "count_day": _count_day(dates, buy_date, date),
                    "action": "sell",
                    "buy_price": buy_price,
                    "sell_price": sell_price,
                    "sell_raw_price": sell_price,
                    "return_rate": ret,
                }
            )
        hold = []
        buy_items = []
        bought_today = {str(ev["code"]) for ev in book["buys"]}
        for code in sorted(book["shares"]):
            sh = int(book["shares"][code])
            if code in bought_today:
                buy_dates[code] = date
                # 买入成本用成交价，卖出收益才和回测成交口径一致。
                match = next(ev for ev in book["buys"] if str(ev["code"]) == code)
                buy_prices[code] = float(match["exec_price"])
            px = book["prices"].get(code)
            weight = (sh * px / account) if px and account else None
            item = {
                "instrument": code,
                "name": ETF_NAMES.get(code, ""),
                "buy_date": buy_dates.get(code),
                "amount": sh,
                "price": px,
                "raw_price": px,
                "weight": weight,
                "count_day": _count_day(dates, buy_dates.get(code), date),
                "action": "buy" if code in bought_today else "hold",
                "buy_price": None,
                "sell_price": None,
                "sell_raw_price": None,
                "return_rate": None,
            }
            hold.append(item)
            if code in bought_today:
                buy_items.append(item)
        if emit_from <= int(book["date_int"]) <= emit_to:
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
                    # ETF 不在申万行业图里，行业栏留空。
                    "industries": [],
                }
            )
    return days


def _yearly_account(nav: pd.Series) -> dict:
    """按自然年给出账户收益。CTA 卡片不报相对指数超额。"""
    rows = []
    oos = nav.loc[nav.index >= pd.Timestamp("2020-12-31")]
    if oos.empty:
        return {"rows": rows}
    # 用上一年最后一个净值当起点，这样 2021 年能对上报告的样本外起点。
    for year in range(2021, 2027):
        part = oos[oos.index.year == year]
        if part.empty:
            continue
        prev = oos[oos.index < part.index[0]]
        start = float(prev.iloc[-1]) if len(prev) else float(part.iloc[0])
        end = float(part.iloc[-1])
        compound = end / start - 1.0 if start > 0 else float("nan")
        n = int(len(part))
        ann = (end / start) ** (252.0 / n) - 1.0 if start > 0 and n else float("nan")
        rows.append(
            {
                "year": int(year),
                "annualized_without_cost": _num(ann),
                "annualized_with_cost": _num(ann),
                "cum_excess_with_cost": _num(compound),
                "cum_excess_with_cost_compound": _num(compound),
                "n_days": n,
            }
        )
    return {"rows": rows}


def _metrics(nav: pd.Series, published: dict) -> dict:
    """卡片数字优先用研究包已公布的样本外结果，避免页面重算口径漂移。"""
    oos = nav.loc[nav.index >= pd.Timestamp("2020-12-31")]
    peak = oos.cummax()
    account_mdd = float((oos / peak - 1.0).min()) if len(oos) else float("nan")
    published_mdd = float(published["max_drawdown"])
    if abs(account_mdd - published_mdd) > 1e-10:
        raise SystemExit(f"account MDD {account_mdd} != published {published_mdd}")
    # 日收益从样本外首个交易日起算，和报告 n_days=1440 对齐。
    rets = oos.pct_change().iloc[1:]
    std = float(rets.std(ddof=1)) if len(rets) > 1 else float("nan")
    port = {
        "annualized_return": _num(published["ann_return"]),
        "information_ratio": _num(published.get("sharpe_rf0")),
        "max_drawdown": _num(published_mdd),
        "mean": _num(float(rets.mean())) if len(rets) else None,
        "std": _num(std),
    }
    return {
        "IC": None,
        "ICIR": None,
        "Rank IC": None,
        "Rank ICIR": None,
        "port": {
            "excess_return_with_cost": port,
            "excess_with_cost": port,
        },
        "drawdown_kind": "account",
        # 持仓页卡片文案仍写「超额年化」；这里标明 CTA 实际填的是账户年化。
        "metric_note": "CTA 卡片年化为账户年化，IR 栏填样本外夏普；无截面 IC。",
        "yearly": _yearly_account(nav),
    }


def _write(exp_name: str, days: List[dict], metrics: dict, published: dict) -> Path:
    """写成控制台能扫到的 *_positions.json，并核对期末权益。"""
    if not days:
        raise SystemExit(f"{exp_name} has no days")
    last = float(days[-1]["account_value"])
    expected = float(published["end_equity"])
    if abs(last - expected) > 0.05:
        raise SystemExit(f"{exp_name} last equity {last} != published {expected}")
    first = float(days[0]["account_value"])
    expected_start = float(published["start_equity"])
    if abs(first - expected_start) > 0.05:
        raise SystemExit(f"{exp_name} start equity {first} != published {expected_start}")
    payload = {
        "exp_name": exp_name,
        "recorder_id": None,
        "start": days[0]["date"],
        "end": days[-1]["date"],
        "first_account_value": first,
        "last_account_value": last,
        "metrics": {k: v for k, v in metrics.items() if k != "yearly"},
        "yearly_excess": metrics["yearly"],
        "days": days,
        "paper": False,
        "live": False,
    }
    # 加入列表时标明 CTA，避免和训练模型混在一起。
    stamp_payload(payload, exp_name)
    # 截面 IC 判定不适用：带上 ic_na 原因，持仓页显示「不适用」而非空缺。
    payload["metrics"].update(load_backfill_ic(payload.get("strategy_id") or ""))
    path = OUT_DIR / f"{exp_name}_positions.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    ewc = payload["metrics"]["port"]["excess_with_cost"]
    print(
        f"wrote {path.name} days={len(days)} "
        f"final={payload['last_account_value']} ann={ewc['annualized_return']} "
        f"account_mdd={ewc['max_drawdown']}",
        flush=True,
    )
    return path


def _published_v1() -> dict:
    """读取 v1 样本外已公布数字。"""
    data = json.loads((V1_DIR / "result.json").read_text(encoding="utf-8"))
    return data["windows"]["OOS"]


def _published_v2() -> dict:
    """读取 v2 样本外已公布数字。"""
    data = json.loads((V2_DIR / "result.json").read_text(encoding="utf-8"))
    return data["windows"]["OOS"]


def main() -> None:
    """导出 CTA v1 与 v2 两条样本外持仓，不重跑回测。"""
    jobs = (
        ("CTA_ETF_TREND_V1_OOS", _v1_books, V1_DIR / "trades.csv", _published_v1),
        ("CTA_ETF_TREND_V2_LOWVOL_OOS", _v2_books, V2_DIR / "trades.csv", _published_v2),
    )
    for exp_name, loader, trades_path, published_fn in jobs:
        books, nav = loader()
        _attach_trades(books, _load_trades(trades_path))
        days = _days_payload(books, OOS_START_SNAP, OOS_END)
        published = published_fn()
        metrics = _metrics(nav, published)
        _write(exp_name, days, metrics, published)


if __name__ == "__main__":
    main()
