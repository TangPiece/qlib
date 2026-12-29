#!/usr/bin/env python3
"""把三腿 2006-2026 长窗诊断写进模型训练控制台「历史训练结果」。

只读已落盘净值、成交和送转事件，不重跑诊断回测。
白马 / ETF / 小市值都来自本包长窗账本，不复用 2021 起点旧诊断净值。
本条是 DIAGNOSTIC_ONLY，不是正式 HIST，不是日频 PIT，不授权 Paper/Live。
不覆盖旧三腿诊断控制台条目。IC 四项不适用。不改 EP Forward，不改研究包。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

_EXAMPLES = Path(__file__).resolve().parent
if str(_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(_EXAMPLES))

import pit_turnover_audit_01 as base  # noqa: E402
from console_strategy_identity import stamp_payload  # noqa: E402
from triple_sleeve_list_holdings_named_v1 import (  # noqa: E402
    ETF_NAMES,
    name_asof,
)
from triple_sleeve_wh_etf_sc_hist_v1 import (  # noqa: E402
    load_etf_bars,
    load_panel,
)

OUT_DIR = _EXAMPLES / "console" / "data" / "runs"
PKG = _EXAMPLES / "factor_lab_output" / "TripleSleeve_WH_ETF_SC_2006_2026_DIAGNOSTIC_v1"
OLD_CONSOLE = {
    "100k": OUT_DIR / "TripleSleeve_SC_CURRENT_SNAPSHOT_DIAGNOSTIC_100k_positions.json",
    "200k": OUT_DIR / "TripleSleeve_SC_CURRENT_SNAPSHOT_DIAGNOSTIC_200k_positions.json",
}
SLEEVE_CN = {"whitehorse": "白马", "etf": "ETF", "smallcap": "小市值"}
IC_NA = "三腿混合宇宙（白马股票、ETF、月度成分小市值），截面 IC 不适用。"
# 长窗诊断包已公布组合数字。导出后卡片与期末权益必须对上。
PUBLISHED = {
    "100k": {
        "capital": 100000.0,
        "nav_end": 320225858.63398665,
        "annual_return": 0.49419645728558903,
        "annual_net_excess": 0.41898333397851006,
        "sharpe": 1.6788909543271253,
        "max_drawdown": -0.4482608911622007,
        "n_days": 5066,
    },
    "200k": {
        "capital": 200000.0,
        "nav_end": 646969493.007528,
        "annual_return": 0.4949493804351439,
        "annual_net_excess": 0.41973625712806495,
        "sharpe": 1.6782998068649213,
        "max_drawdown": -0.44827848807489223,
        "n_days": 5066,
    },
}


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


def _console_code(code: str) -> str:
    """股票统一成 SH601857；ETF 保持 159915.SZ。"""
    text = str(code).strip().upper()
    if text in ETF_NAMES:
        return text
    if "." in text:
        num, mkt = text.split(".", 1)
        if mkt in {"SH", "SZ"}:
            return f"{mkt}{num}"
    return text


def _count_day(dates: List[str], buy_date: Optional[str], today: str) -> Optional[int]:
    """买入日到当天的交易日数，含两端。"""
    if not buy_date or buy_date not in dates or today not in dates:
        return None
    return dates.index(today) - dates.index(buy_date) + 1


def _file_fingerprint(path: Path) -> Tuple[int, int]:
    """只读记录文件大小与修改时间，确认导出没有改写。"""
    st = path.stat()
    return int(st.st_size), int(st.st_mtime_ns)


def _read_nav(path: Path) -> pd.DataFrame:
    """读单腿或组合日净值。"""
    df = pd.read_csv(path)
    df["date"] = df["date"].astype(str)
    return df


def _read_trades(path: Path) -> pd.DataFrame:
    """读成交。日期保持字符串，便于和净值对齐。"""
    df = pd.read_csv(path)
    df["date"] = df["date"].astype(str)
    df["asset"] = df["asset"].map(_console_code)
    df["actual_shares"] = df["actual_shares"].fillna(0).astype(int)
    df["buy_value"] = df["buy_value"].fillna(0.0).astype(float)
    df["sell_value"] = df["sell_value"].fillna(0.0).astype(float)
    return df


def _read_ca_events(path: Path) -> List[dict]:
    """读送转事件。没有文件就当没有送转。"""
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw if isinstance(raw, list) else []


def _recon_sleeve_books(
    trades: pd.DataFrame,
    days: List[str],
    ca_events: List[dict],
) -> List[dict]:
    """按成交后剩余股数还原单腿逐日持仓。送转在当日成交前先调股数。"""
    grouped: Dict[str, List[dict]] = {}
    for rec in trades.to_dict(orient="records"):
        grouped.setdefault(str(rec["date"]), []).append(rec)
    ca_by_day: Dict[str, List[dict]] = {}
    for ev in ca_events:
        ca_by_day.setdefault(str(ev["date"]), []).append(ev)
    hold: Dict[str, int] = {}
    books: List[dict] = []
    for day in days:
        buys: List[dict] = []
        sells: List[dict] = []
        # 账本先处理送转再换仓；持仓页也按这个顺序，避免漏记送转后的零股。
        for ev in ca_by_day.get(day, []):
            code = _console_code(ev["asset"])
            if int(hold.get(code, 0)) > 0:
                hold[code] = int(ev["shares_after"])
        for rec in grouped.get(day, []):
            code = str(rec["asset"])
            prev = int(hold.get(code, 0))
            new = int(rec["actual_shares"])
            px = rec.get("raw_open")
            px = float(px) if px is not None and pd.notna(px) else None
            if new > prev:
                buys.append({"code": code, "shares": new - prev, "price": px})
                hold[code] = new
            elif new < prev:
                sells.append({"code": code, "shares": prev - new, "price": px})
                if new > 0:
                    hold[code] = new
                else:
                    hold.pop(code, None)
        books.append({"date": day, "shares": dict(hold), "buys": buys, "sells": sells})
    return books


def _last_valid_close(df: pd.DataFrame) -> pd.DataFrame:
    """停牌日收盘价记 0，估值沿用最近有效收盘，与长窗账本一致。"""
    marked = df.astype(float).copy()
    marked = marked.where(marked > 0.0)
    return marked.ffill()


def _load_closes(days: List[str], stock_codes: List[str]) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """只读加载白马/小市值未复权收盘价和 ETF 前复权收盘价。"""
    stock_close = pd.DataFrame(index=days)
    if stock_codes:
        panel = load_panel(days, stock_codes)
        if not panel.empty:
            stock_close = panel.pivot(index="日期", columns="qlib_code", values="收盘价")
            stock_close = stock_close.reindex(index=days, columns=stock_codes).astype(float)
            stock_close = _last_valid_close(stock_close)
    etf = load_etf_bars()
    etf_close = etf.pivot(index="trade_date", columns="ts_code", values="close")
    etf_close = _last_valid_close(etf_close.reindex(index=days).astype(float))
    return stock_close, etf_close


def _price_of(
    sleeve: str,
    code: str,
    day: str,
    stock_close: pd.DataFrame,
    etf_close: pd.DataFrame,
) -> Optional[float]:
    """取当日估值价。缺价或非正数就留空。"""
    table = etf_close if sleeve == "etf" else stock_close
    if day not in table.index or code not in table.columns:
        return None
    px = table.at[day, code]
    if px is None or not np.isfinite(px) or float(px) <= 0:
        return None
    return float(px)


def _mark_value(
    sleeve: str,
    shares: Dict[str, int],
    day: str,
    stock_close: pd.DataFrame,
    etf_close: pd.DataFrame,
) -> float:
    """按当日估值价计算持仓市值。缺价直接失败，避免静默少记。"""
    total = 0.0
    for code, sh in shares.items():
        px = _price_of(sleeve, code, day, stock_close, etf_close)
        if px is None:
            raise SystemExit(f"{day} {sleeve} {code} 缺少有效估值价")
        total += int(sh) * float(px)
    return total


def _item(
    *,
    sleeve: str,
    code: str,
    day: str,
    shares: int,
    price: Optional[float],
    account: float,
    buy_date: Optional[str],
    dates: List[str],
    action: str,
    buy_price: Optional[float] = None,
    sell_price: Optional[float] = None,
) -> dict:
    """组装持仓页一条持仓/买卖记录，名称带腿名以便跨腿辨认。"""
    raw_name = ETF_NAMES.get(code) or name_asof(
        f"{code[2:]}.{code[:2]}" if code[:2] in {"SH", "SZ"} else code,
        buy_date or day,
    )
    weight = None
    if price is not None and account:
        weight = shares * float(price) / float(account)
    ret = None
    if buy_price and sell_price:
        ret = float(sell_price) / float(buy_price) - 1.0
    return {
        "instrument": code,
        "name": f"{SLEEVE_CN[sleeve]} · {raw_name}".strip(" ·"),
        "sleeve": sleeve,
        "buy_date": buy_date,
        "amount": int(shares),
        "price": _num(price),
        "raw_price": _num(price),
        "weight": _num(weight),
        "count_day": _count_day(dates, buy_date, day),
        "action": action,
        "buy_price": _num(buy_price),
        "sell_price": _num(sell_price),
        "sell_raw_price": _num(sell_price),
        "return_rate": _num(ret),
    }


def _build_days(
    days: List[str],
    combo: pd.DataFrame,
    cash_by_day: Dict[str, float],
    sleeve_books: Dict[str, List[dict]],
    stock_close: pd.DataFrame,
    etf_close: pd.DataFrame,
) -> List[dict]:
    """把三腿持仓合成组合日账本。买入日记按腿+代码分开，避免跨腿覆盖。"""
    buy_dates: Dict[Tuple[str, str], str] = {}
    buy_prices: Dict[Tuple[str, str], float] = {}
    payload: List[dict] = []
    combo_eq = dict(zip(combo["date"].astype(str), combo["combo"].astype(float)))
    for i, day in enumerate(days):
        account = float(combo_eq[day])
        hold: List[dict] = []
        buys: List[dict] = []
        sells: List[dict] = []
        for sleeve, books in sleeve_books.items():
            book = books[i]
            for ev in book["sells"]:
                key = (sleeve, ev["code"])
                bdate = buy_dates.get(key)
                bpx = buy_prices.get(key)
                sells.append(
                    _item(
                        sleeve=sleeve,
                        code=ev["code"],
                        day=day,
                        shares=int(ev["shares"]),
                        price=ev.get("price"),
                        account=account,
                        buy_date=bdate,
                        dates=days,
                        action="sell",
                        buy_price=bpx,
                        sell_price=ev.get("price"),
                    )
                )
                if ev["code"] not in book["shares"]:
                    buy_dates.pop(key, None)
                    buy_prices.pop(key, None)
            bought = {(sleeve, ev["code"]) for ev in book["buys"]}
            for ev in book["buys"]:
                key = (sleeve, ev["code"])
                if key not in buy_dates:
                    buy_dates[key] = day
                    if ev.get("price"):
                        buy_prices[key] = float(ev["price"])
            for code in sorted(book["shares"]):
                key = (sleeve, code)
                px = _price_of(sleeve, code, day, stock_close, etf_close)
                item = _item(
                    sleeve=sleeve,
                    code=code,
                    day=day,
                    shares=int(book["shares"][code]),
                    price=px,
                    account=account,
                    buy_date=buy_dates.get(key),
                    dates=days,
                    action="buy" if key in bought else "hold",
                )
                hold.append(item)
                if key in bought:
                    buys.append(item)
        payload.append(
            {
                "date": day,
                "cash": float(cash_by_day[day]),
                "account_value": account,
                "n_hold": len(hold),
                "n_buy": len(buys),
                "n_sell": len(sells),
                "hold": hold,
                "buy": buys,
                "sell": sells,
                # 组合跨股票和 ETF，行业图留空，避免把 ETF 硬塞进申万。
                "industries": [],
            }
        )
    return payload


def _yearly_excess(combo: pd.Series, bench: pd.Series) -> dict:
    """按自然年给出相对沪深300的复合超额，供持仓页年表。"""
    rows = []
    for year in range(2006, 2027):
        part = combo[combo.index.year == year]
        if part.empty:
            continue
        prev_c = combo[combo.index < part.index[0]]
        prev_b = bench[bench.index < part.index[0]]
        c0 = float(prev_c.iloc[-1]) if len(prev_c) else float(part.iloc[0])
        c1 = float(part.iloc[-1])
        bpart = bench.reindex(part.index).dropna()
        if bpart.empty:
            continue
        b0 = float(prev_b.iloc[-1]) if len(prev_b) else float(bpart.iloc[0])
        b1 = float(bpart.iloc[-1])
        port = c1 / c0 - 1.0 if c0 > 0 else float("nan")
        bh = b1 / b0 - 1.0 if b0 > 0 else float("nan")
        excess = port - bh if np.isfinite(port) and np.isfinite(bh) else float("nan")
        n = int(len(part))
        ann = (c1 / c0) ** (252.0 / n) - 1.0 if c0 > 0 and n else float("nan")
        rows.append(
            {
                "year": int(year),
                "annualized_without_cost": _num(ann),
                "annualized_with_cost": _num(ann),
                "cum_excess_with_cost": _num(excess),
                "cum_excess_with_cost_compound": _num(excess),
                "n_days": n,
            }
        )
    return {"rows": rows}


def _metrics(combo: pd.Series, bench: pd.Series, published: dict) -> dict:
    """卡片数字用诊断包已公布值；回撤用账户净值高点回落。"""
    peak = combo.cummax()
    account_mdd = float((combo / peak - 1.0).min()) if len(combo) else float("nan")
    if abs(account_mdd - float(published["max_drawdown"])) > 1e-10:
        raise SystemExit(f"account MDD {account_mdd} != published {published['max_drawdown']}")
    rets = combo.pct_change().dropna()
    b = bench.reindex(combo.index)
    excess = rets - b.pct_change().reindex(rets.index)
    excess = excess.dropna()
    ir = None
    if len(excess) > 1 and float(excess.std(ddof=1)) > 0:
        ir = float(excess.mean() / excess.std(ddof=1) * np.sqrt(252.0))
    port = {
        "annualized_return": _num(published["annual_net_excess"]),
        "information_ratio": _num(ir),
        "max_drawdown": _num(published["max_drawdown"]),
        "mean": _num(float(rets.mean())) if len(rets) else None,
        "std": _num(float(rets.std(ddof=1))) if len(rets) > 1 else None,
    }
    return {
        "IC": None,
        "ICIR": None,
        "Rank IC": None,
        "Rank ICIR": None,
        "ic_na": IC_NA,
        "port": {
            "excess_return_with_cost": port,
            "excess_with_cost": port,
        },
        "drawdown_kind": "account",
        "metric_note": (
            "DIAGNOSTIC_ONLY：卡片超额年化用 2006 长窗诊断组合相对沪深300的已公布年化净超额；"
            "最大回撤为账户净值回撤。非正式 HIST，月度 last-asof 不是日频 PIT，ETF 为已上市扩张池。"
        ),
        "yearly": _yearly_excess(combo, bench),
        "account_annual_return": _num(published["annual_return"]),
        "account_sharpe": _num(published["sharpe"]),
    }


def _codes_on(days_payload: List[dict], day: str, sleeve: str) -> Tuple[str, ...]:
    """取出某日某腿持仓代码，转成 000001.SZ 以便核对。"""
    by_date = {row["date"]: row for row in days_payload}
    out = []
    for item in by_date[day]["hold"]:
        if item.get("sleeve") != sleeve:
            continue
        code = item["instrument"]
        if code[:2] in {"SH", "SZ"}:
            out.append(f"{code[2:]}.{code[:2]}")
        else:
            out.append(code)
    return tuple(sorted(out))


def _verify_spot_100k(days_payload: List[dict], sleeve_books: Dict[str, List[dict]], days: List[str]) -> None:
    """抽查长窗关键日：开局空仓、ETF 首笔、送转后股数、期末持仓。"""
    if _codes_on(days_payload, "2006-01-04", "whitehorse") != tuple():
        raise SystemExit("2006-01-04 白马应为空仓")
    if _codes_on(days_payload, "2006-01-04", "etf") != tuple():
        raise SystemExit("2006-01-04 ETF 应为空仓")
    if _codes_on(days_payload, "2006-01-04", "smallcap") != tuple():
        raise SystemExit("2006-01-04 小市值应为空仓")
    if "159915.SZ" not in _codes_on(days_payload, "2012-01-17", "etf"):
        raise SystemExit("2012-01-17 ETF 应持有 159915.SZ")
    idx = days.index("2013-06-07")
    if int(sleeve_books["smallcap"][idx]["shares"].get("SZ002058", 0)) != 30299:
        raise SystemExit("2013-06-07 小市值送转后 SZ002058 股数不是 30299")
    idx = days.index("2015-04-24")
    if int(sleeve_books["whitehorse"][idx]["shares"].get("SZ002294", 0)) != 2594:
        raise SystemExit("2015-04-24 白马送转后 SZ002294 股数不是 2594")
    if _codes_on(days_payload, "2026-11-12", "whitehorse") != ("002027.SZ",):
        raise SystemExit("2026-11-12 白马持仓与长窗账本不一致")


def _sleeve_cash_and_equity_check(
    *,
    tag: str,
    sleeve: str,
    days: List[str],
    books: List[dict],
    nav: pd.DataFrame,
    stock_close: pd.DataFrame,
    etf_close: pd.DataFrame,
    published_cash: Optional[pd.Series] = None,
) -> Dict[str, float]:
    """用持仓市值反推现金，并核对单腿权益。小市值现金必须对上诊断包。"""
    cash_by_day: Dict[str, float] = {}
    equity_col = "equity"
    for i, day in enumerate(days):
        mv = _mark_value(sleeve, books[i]["shares"], day, stock_close, etf_close)
        equity = float(nav.loc[nav["date"] == day, equity_col].iloc[0])
        cash = equity - mv
        if cash < -0.05:
            raise SystemExit(f"{tag} {day} {sleeve} 反推现金为负: {cash}")
        if published_cash is not None:
            file_cash = float(published_cash.loc[published_cash.index == day].iloc[0])
            if abs(cash - file_cash) > 0.05:
                raise SystemExit(f"{tag} {day} {sleeve} 现金 {cash} != 诊断包 {file_cash}")
        cash_by_day[day] = cash
        if abs((cash + mv) - equity) > 0.05:
            raise SystemExit(f"{tag} {day} {sleeve} 现金+市值对不上权益")
    return cash_by_day


def _export_one(tag: str) -> Path:
    """导出一档资金的 2006 长窗诊断组合持仓。"""
    published = PUBLISHED[tag]
    combo_df = _read_nav(PKG / f"nav_combo_diagnostic_{tag}.csv")
    days = [str(x) for x in combo_df["date"]]
    if len(days) != int(published["n_days"]):
        raise SystemExit(f"{tag} n_days {len(days)} != {published['n_days']}")
    if days[0] != "2006-01-04" or days[-1] != "2026-11-12":
        raise SystemExit(f"{tag} window {days[0]}~{days[-1]} unexpected")

    sleeve_books: Dict[str, List[dict]] = {}
    sleeve_nav: Dict[str, pd.DataFrame] = {}
    for sleeve in ("whitehorse", "etf", "smallcap"):
        trades = _read_trades(PKG / f"trades_{sleeve}_{tag}.csv")
        ca_events = _read_ca_events(PKG / f"ca_events_{sleeve}_{tag}.json")
        sleeve_books[sleeve] = _recon_sleeve_books(trades, days, ca_events)
        sleeve_nav[sleeve] = _read_nav(PKG / f"nav_{sleeve}_{tag}.csv")

    stock_codes = sorted(
        {
            code
            for books in (sleeve_books["whitehorse"], sleeve_books["smallcap"])
            for book in books
            for code in book["shares"]
        }
    )
    stock_close, etf_close = _load_closes(days, stock_codes)

    sc_nav = sleeve_nav["smallcap"]
    sc_cash = sc_nav.set_index("date")["cash"] if "cash" in sc_nav.columns else None
    cash_parts = {
        "whitehorse": _sleeve_cash_and_equity_check(
            tag=tag,
            sleeve="whitehorse",
            days=days,
            books=sleeve_books["whitehorse"],
            nav=sleeve_nav["whitehorse"],
            stock_close=stock_close,
            etf_close=etf_close,
        ),
        "etf": _sleeve_cash_and_equity_check(
            tag=tag,
            sleeve="etf",
            days=days,
            books=sleeve_books["etf"],
            nav=sleeve_nav["etf"],
            stock_close=stock_close,
            etf_close=etf_close,
        ),
        "smallcap": _sleeve_cash_and_equity_check(
            tag=tag,
            sleeve="smallcap",
            days=days,
            books=sleeve_books["smallcap"],
            nav=sleeve_nav["smallcap"],
            stock_close=stock_close,
            etf_close=etf_close,
            published_cash=sc_cash,
        ),
    }
    cash_by_day = {
        day: cash_parts["whitehorse"][day] + cash_parts["etf"][day] + cash_parts["smallcap"][day]
        for day in days
    }
    days_payload = _build_days(days, combo_df, cash_by_day, sleeve_books, stock_close, etf_close)

    first = float(days_payload[0]["account_value"])
    last = float(days_payload[-1]["account_value"])
    if abs(first - float(published["capital"])) > 0.05:
        raise SystemExit(f"{tag} start equity {first} != {published['capital']}")
    if abs(last - float(published["nav_end"])) > 0.05:
        raise SystemExit(f"{tag} last equity {last} != published {published['nav_end']}")
    if tag == "100k":
        _verify_spot_100k(days_payload, sleeve_books, days)
    if tag == "200k":
        idx = days.index("2013-06-07")
        if int(sleeve_books["smallcap"][idx]["shares"].get("SZ002058", 0)) != 61177:
            raise SystemExit("200k 2013-06-07 小市值送转后 SZ002058 股数不是 61177")

    combo = pd.Series(
        combo_df["combo"].astype(float).to_numpy(),
        index=pd.to_datetime(combo_df["date"]),
        name="nav",
    )
    bench = pd.Series(
        combo_df["hs300_norm"].astype(float).to_numpy(),
        index=pd.to_datetime(combo_df["date"]),
        name="hs300",
    )
    metrics = _metrics(combo, bench, published)
    exp_name = f"TripleSleeve_WH_ETF_SC_2006_2026_DIAGNOSTIC_{tag}"
    payload = {
        "exp_name": exp_name,
        "recorder_id": None,
        # 列表接口只扫 JSON 开头，身份字段必须靠前。
        "strategy_kind": "rule",
        "strategy_id": "triple_sleeve_2006_diagnostic",
        "diagnostic_only": True,
        "official_hist_verdict": "FAIL",
        "pit_399101": "FAIL",
        "monthly_asof": True,
        "daily_pit": False,
        "etf_rule": "expanding_listed_pool",
        "survivorship_bias": False,
        "start": days_payload[0]["date"],
        "end": days_payload[-1]["date"],
        "first_account_value": first,
        "last_account_value": last,
        "metrics": {k: v for k, v in metrics.items() if k != "yearly"},
        "yearly_excess": metrics["yearly"],
        "days": days_payload,
        "paper": False,
        "live": False,
    }
    stamp_payload(payload, exp_name)
    path = OUT_DIR / f"{exp_name}_positions.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    ewc = payload["metrics"]["port"]["excess_with_cost"]
    print(
        f"wrote {path.name} days={len(days_payload)} start={payload['start']} end={payload['end']} "
        f"final={payload['last_account_value']} excess={ewc['annualized_return']} "
        f"account_mdd={ewc['max_drawdown']}",
        flush=True,
    )
    return path


def main() -> None:
    """导出 2006 长窗诊断 10 万、20 万两条持仓；不改研究包、不改旧控制台条目、不改 Forward。"""
    before = base.snapshot_forward()
    watched = [
        PKG / "gate.json",
        PKG / "REPORT.md",
        PKG / "summary_100k.json",
        PKG / "summary_200k.json",
        OLD_CONSOLE["100k"],
        OLD_CONSOLE["200k"],
    ]
    fingerprints = {str(p): _file_fingerprint(p) for p in watched if p.is_file()}
    for tag in ("100k", "200k"):
        _export_one(tag)
    after = base.snapshot_forward()
    if before != after or not before:
        raise SystemExit("Forward 指纹变化或缺失，导出中止核对")
    for path in watched:
        if path.is_file() and _file_fingerprint(path) != fingerprints[str(path)]:
            raise SystemExit(f"研究包或旧控制台条目被改写: {path}")
    print("forward_unchanged=true diagnostic_only=true paper=false live=false", flush=True)


if __name__ == "__main__":
    main()
