#!/usr/bin/env python3
"""TripleSleeve_2006_2026_Return_Attribution_Audit_v1：只读账本做股票级收益归因。

不重跑三腿回测，不改诊断包，不改 EP Forward。Paper=NO，Live=NO。
归因口径以已落盘 FROZEN_SPEC 为准。
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_EXAMPLES = Path(__file__).resolve().parent
if str(_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(_EXAMPLES))

from triple_sleeve_list_holdings_named_v1 import ETF_NAMES, name_asof  # noqa: E402
from triple_sleeve_wh_etf_sc_hist_v1 import (  # noqa: E402
    load_etf_bars,
    load_panel,
    snapshot_forward,
)

PACKAGE = "TripleSleeve_2006_2026_Return_Attribution_Audit_v1"
PARENT = "TripleSleeve_WH_ETF_SC_2006_2026_DIAGNOSTIC_v1"
OUT = _EXAMPLES / "factor_lab_output" / PACKAGE
PARENT_OUT = _EXAMPLES / "factor_lab_output" / PARENT
SLEEVES = ("whitehorse", "etf", "smallcap")
FOCUS_YEARS = (2015, 2022, 2024)
CAPITALS = (("100k", 100000.0), ("200k", 200000.0))
SLEEVE_START = {
    "100k": {"whitehorse": 15000.0, "etf": 35000.0, "smallcap": 50000.0},
    "200k": {"whitehorse": 30000.0, "etf": 70000.0, "smallcap": 100000.0},
}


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
    return value


def write_json(name: str, payload: Any) -> None:
    """写出审计 JSON。"""
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )


def sha256_file(path: Path) -> str:
    """计算文件 SHA256。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_dir(path: Path) -> Dict[str, str]:
    """记录目录内文件指纹，确认审计没有改写诊断包。"""
    out: Dict[str, str] = {}
    if not path.exists():
        return out
    for file in sorted(path.rglob("*")):
        if file.is_file():
            out[str(file.relative_to(path))] = sha256_file(file)
    return out


def console_code(code: str) -> str:
    """股票统一成 SH601857；ETF 保持 159915.SZ。"""
    text = str(code).strip().upper()
    if text in ETF_NAMES:
        return text
    if "." in text:
        num, mkt = text.split(".", 1)
        if mkt in {"SH", "SZ"}:
            return f"{mkt}{num}"
    return text


def display_name(code: str, day: str) -> str:
    """持仓开始日可见简称。"""
    if code in ETF_NAMES:
        return ETF_NAMES[code]
    raw = f"{code[2:]}.{code[:2]}" if code[:2] in {"SH", "SZ"} else code
    return name_asof(raw, day) or ""


def last_valid_close(df: pd.DataFrame) -> pd.DataFrame:
    """停牌日收盘价记 0 时，估值沿用最近有效收盘。"""
    marked = df.astype(float).copy()
    marked = marked.where(marked > 0.0)
    return marked.ffill()


def read_trades(path: Path) -> pd.DataFrame:
    """读成交。"""
    df = pd.read_csv(path)
    df["date"] = df["date"].astype(str)
    df["asset"] = df["asset"].map(console_code)
    df["actual_shares"] = df["actual_shares"].fillna(0).astype(int)
    df["buy_value"] = df["buy_value"].fillna(0.0).astype(float)
    df["sell_value"] = df["sell_value"].fillna(0.0).astype(float)
    return df


def read_ca(path: Path) -> List[dict]:
    """读送转事件。"""
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw if isinstance(raw, list) else []


def recon_books(trades: pd.DataFrame, days: List[str], ca_events: List[dict]) -> List[dict]:
    """按成交后剩余股数还原逐日持仓；送转在当日成交前调整。"""
    grouped: Dict[str, List[dict]] = {}
    for rec in trades.to_dict(orient="records"):
        grouped.setdefault(str(rec["date"]), []).append(rec)
    ca_by_day: Dict[str, List[dict]] = {}
    for ev in ca_events:
        ca_by_day.setdefault(str(ev["date"]), []).append(ev)
    hold: Dict[str, int] = {}
    books: List[dict] = []
    for day in days:
        buys: Dict[str, float] = {}
        sells: Dict[str, float] = {}
        for ev in ca_by_day.get(day, []):
            code = console_code(ev["asset"])
            if int(hold.get(code, 0)) > 0:
                hold[code] = int(ev["shares_after"])
        for rec in grouped.get(day, []):
            code = str(rec["asset"])
            prev = int(hold.get(code, 0))
            new = int(rec["actual_shares"])
            if new > prev:
                buys[code] = buys.get(code, 0.0) + float(rec["buy_value"])
                hold[code] = new
            elif new < prev:
                sells[code] = sells.get(code, 0.0) + float(rec["sell_value"])
                if new > 0:
                    hold[code] = new
                else:
                    hold.pop(code, None)
        books.append({"date": day, "shares": dict(hold), "buys": buys, "sells": sells})
    return books


def load_marks(days: List[str], stock_codes: List[str]) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """加载估值价，以及停牌/涨跌停标记。ETF 无涨跌停字段则留空表。"""
    stock_close = pd.DataFrame(index=days)
    paused = pd.DataFrame(index=days)
    limit = pd.DataFrame(index=days)
    raw_close = pd.DataFrame(index=days)
    if stock_codes:
        panel = load_panel(days, stock_codes)
        if not panel.empty:
            raw_close = panel.pivot(index="日期", columns="qlib_code", values="收盘价")
            raw_close = raw_close.reindex(index=days, columns=stock_codes).astype(float)
            stock_close = last_valid_close(raw_close)
            paused = panel.pivot(index="日期", columns="qlib_code", values="停牌标记")
            paused = paused.reindex(index=days, columns=stock_codes)
            limit = panel.pivot(index="日期", columns="qlib_code", values="涨跌停状态")
            limit = limit.reindex(index=days, columns=stock_codes)
    etf = load_etf_bars()
    etf_close = last_valid_close(etf.pivot(index="trade_date", columns="ts_code", values="close").reindex(index=days).astype(float))
    return stock_close, etf_close, paused, limit, raw_close


def price_of(sleeve: str, code: str, day: str, stock_close: pd.DataFrame, etf_close: pd.DataFrame) -> Optional[float]:
    """取当日估值价。"""
    table = etf_close if sleeve == "etf" else stock_close
    if day not in table.index or code not in table.columns:
        return None
    px = table.at[day, code]
    if px is None or not np.isfinite(px) or float(px) <= 0:
        return None
    return float(px)


def flag_true(table: pd.DataFrame, day: str, code: str) -> Optional[bool]:
    """读布尔/数值标记；缺字段返回 None。"""
    if table.empty or day not in table.index or code not in table.columns:
        return None
    val = table.at[day, code]
    if val is None or (isinstance(val, float) and not np.isfinite(val)):
        return None
    try:
        return bool(float(val) != 0.0)
    except (TypeError, ValueError):
        return None


def limit_flag(table: pd.DataFrame, day: str, code: str) -> Optional[bool]:
    """涨跌停只认 1=涨停、-1=跌停。状态 9 是停牌无报价，不算涨跌停。"""
    if table.empty or day not in table.index or code not in table.columns:
        return None
    val = table.at[day, code]
    if val is None or (isinstance(val, float) and not np.isfinite(val)):
        return None
    try:
        status = float(val)
    except (TypeError, ValueError):
        return None
    if status in (1.0, -1.0):
        return True
    if status in (0.0, 9.0):
        return False
    return None


def attribute_sleeve(
    *,
    tag: str,
    sleeve: str,
    days: List[str],
    books: List[dict],
    nav: pd.DataFrame,
    stock_close: pd.DataFrame,
    etf_close: pd.DataFrame,
    paused: pd.DataFrame,
    limit: pd.DataFrame,
    raw_close: pd.DataFrame,
    ca_events: List[dict],
) -> Dict[str, Any]:
    """计算单腿逐日单票贡献，并核对市值+现金与权益。"""
    nav = nav.set_index("date")
    equity = nav["equity"].astype(float)
    start_cap = float(SLEEVE_START[tag][sleeve])
    name_pnl: Dict[str, float] = {}
    year_name_pnl: Dict[int, Dict[str, float]] = {}
    daily_rows: List[dict] = []
    halt_pnl = 0.0
    limit_pnl = 0.0
    delist_pnl = 0.0
    halt_days = 0
    limit_days = 0
    delist_days = 0
    halt_unverified = 0
    limit_unverified = 0
    identity_max = 0.0
    invested_max = 0.0
    cash_neg_min = 0.0
    prev_shares: Dict[str, int] = {}
    prev_mv: Dict[str, float] = {}
    first_buy: Dict[str, str] = {}
    hold_spans: Dict[str, List[Tuple[str, str]]] = {}
    span_start: Dict[str, str] = {}
    ca_day_pnl = 0.0
    ca_days = {(str(ev["date"]), console_code(ev["asset"])) for ev in ca_events}

    for i, day in enumerate(days):
        book = books[i]
        shares = book["shares"]
        codes = set(prev_shares) | set(shares) | set(book["buys"]) | set(book["sells"])
        day_name_pnl = 0.0
        mv_sum = 0.0
        year = int(day[:4])
        year_name_pnl.setdefault(year, {})
        for code in codes:
            px = price_of(sleeve, code, day, stock_close, etf_close)
            sh = int(shares.get(code, 0))
            if sh > 0 and px is None:
                raise RuntimeError(f"{tag} {sleeve} {day} {code} 缺少估值价")
            mv = float(sh) * float(px) if sh > 0 and px is not None else 0.0
            mv_sum += mv
            prev = float(prev_mv.get(code, 0.0))
            buy = float(book["buys"].get(code, 0.0))
            sell = float(book["sells"].get(code, 0.0))
            pnl = mv - prev - buy + sell
            if abs(pnl) > 0 or sh > 0 or prev > 0:
                name_pnl[code] = name_pnl.get(code, 0.0) + pnl
                year_name_pnl[year][code] = year_name_pnl[year].get(code, 0.0) + pnl
                day_name_pnl += pnl
            if buy > 0 and code not in first_buy:
                first_buy[code] = day
            held_prev = int(prev_shares.get(code, 0)) > 0
            held_now = sh > 0
            if held_now and code not in span_start:
                span_start[code] = day
            if held_prev and not held_now and code in span_start:
                hold_spans.setdefault(code, []).append((span_start.pop(code), days[i - 1] if i else day))
            if held_now or held_prev:
                raw = None
                if sleeve != "etf" and not raw_close.empty and day in raw_close.index and code in raw_close.columns:
                    raw_val = raw_close.at[day, code]
                    raw = float(raw_val) if pd.notna(raw_val) else None
                halt_flag = flag_true(paused, day, code) if sleeve != "etf" else None
                if sleeve != "etf" and raw is not None and raw <= 0:
                    halt_flag = True
                if halt_flag is None and sleeve != "etf":
                    halt_unverified += 1
                elif halt_flag:
                    halt_pnl += pnl
                    halt_days += 1
                day_limit = limit_flag(limit, day, code) if sleeve != "etf" else None
                if day_limit is None and sleeve != "etf":
                    limit_unverified += 1
                elif day_limit:
                    limit_pnl += pnl
                    limit_days += 1
                nm = display_name(code, day)
                if "退市" in str(nm):
                    delist_pnl += pnl
                    delist_days += 1
            if (day, code) in ca_days:
                ca_day_pnl += pnl
            prev_mv[code] = mv
        # 现金用权益减市值反推。小市值另与账本 invested/cash 对账。
        eq = float(equity.loc[day])
        cash = eq - mv_sum
        identity_max = max(identity_max, abs((cash + mv_sum) - eq))
        cash_neg_min = min(cash_neg_min, cash)
        if sleeve == "smallcap" and "invested" in nav.columns:
            invested_max = max(invested_max, abs(mv_sum - float(nav.at[day, "invested"])))
            identity_max = max(identity_max, abs(cash - float(nav.at[day, "cash"])))
        daily_rows.append(
            {
                "date": day,
                "equity": eq,
                "cash": cash,
                "invested": mv_sum,
                "name_pnl": day_name_pnl,
            }
        )
        prev_shares = dict(shares)

    for code, start in span_start.items():
        hold_spans.setdefault(code, []).append((start, days[-1]))

    end_eq = float(equity.iloc[-1])
    total_pnl = end_eq - start_cap
    name_sum = float(sum(name_pnl.values()))
    residual = total_pnl - name_sum
    pos_sum = float(sum(v for v in name_pnl.values() if v > 0))
    ranked = sorted(name_pnl.items(), key=lambda kv: kv[1], reverse=True)
    top10 = ranked[:10]
    top10_pnl = float(sum(v for _, v in top10))
    rows = []
    for code, pnl in ranked:
        rows.append(
            {
                "code": code,
                "name": display_name(code, first_buy.get(code, days[0])),
                "pnl": pnl,
                "share_of_sleeve_pnl": (pnl / total_pnl) if total_pnl else None,
                "first_buy": first_buy.get(code),
                "n_spans": len(hold_spans.get(code, [])),
            }
        )
    year_focus = {}
    for year in FOCUS_YEARS:
        ymap = year_name_pnl.get(year, {})
        y_ranked = sorted(ymap.items(), key=lambda kv: kv[1], reverse=True)
        y_pos = float(sum(v for v in ymap.values() if v > 0))
        # 当年腿收益用相邻年末权益差。
        year_days = [d for d in days if d.startswith(str(year))]
        if not year_days:
            continue
        prev_days = [d for d in days if d < year_days[0]]
        eq0 = float(equity.loc[prev_days[-1]]) if prev_days else start_cap
        eq1 = float(equity.loc[year_days[-1]])
        y_top = y_ranked[:10]
        year_focus[str(year)] = {
            "sleeve_pnl": eq1 - eq0,
            "sleeve_return": (eq1 / eq0 - 1.0) if eq0 else None,
            "top10": [
                {
                    "code": code,
                    "name": display_name(code, year_days[0]),
                    "pnl": pnl,
                    "share_of_year_positive": (pnl / y_pos) if y_pos else None,
                }
                for code, pnl in y_top
            ],
            "top10_pnl": float(sum(v for _, v in y_top)),
            "top10_share_of_year_positive": (float(sum(v for _, v in y_top)) / y_pos) if y_pos else None,
            "n_names": len(ymap),
        }

    return {
        "tag": tag,
        "sleeve": sleeve,
        "start_capital": start_cap,
        "end_equity": end_eq,
        "total_pnl": total_pnl,
        "name_pnl_sum": name_sum,
        "cost_residual": residual,
        "positive_pnl_sum": pos_sum,
        "top10_pnl": top10_pnl,
        "top10_share_of_sleeve_pnl": (top10_pnl / total_pnl) if total_pnl else None,
        "top10_share_of_positive": (top10_pnl / pos_sum) if pos_sum else None,
        "n_names": len(name_pnl),
        "identity_max_abs": identity_max,
        "invested_max_abs": invested_max,
        "cash_min": cash_neg_min,
        "halt_pnl": halt_pnl,
        "halt_name_days": halt_days,
        "halt_unverified_name_days": halt_unverified,
        "limit_pnl": limit_pnl,
        "limit_name_days": limit_days,
        "limit_unverified_name_days": limit_unverified,
        "delist_pnl": delist_pnl,
        "delist_name_days": delist_days,
        "ca_event_count": len(ca_events),
        "ca_day_pnl": ca_day_pnl,
        "rows": rows,
        "year_focus": year_focus,
        "end_holdings": books[-1]["shares"],
        "first_buy": first_buy,
        "hold_spans": {k: v for k, v in hold_spans.items()},
        "daily": daily_rows,
    }


def fmt_pct(value: Optional[float]) -> str:
    """报告用百分比。"""
    if value is None or not np.isfinite(value):
        return "NA"
    return f"{value * 100:.2f}%"


def fmt_num(value: Optional[float]) -> str:
    """报告用金额。"""
    if value is None or not np.isfinite(value):
        return "NA"
    return f"{value:,.2f}"


def write_report(results: Dict[str, Any], gate: Dict[str, Any]) -> None:
    """写归因审计报告。"""
    lines = [
        f"# {PACKAGE}",
        "",
        "Paper=NO，Live=NO。本包只读诊断账本做股票级收益贡献归因，不重跑回测。",
        "结果仍属非正式诊断，不得升级正式 HIST，不得把 pit_399101 写成 PASS。",
        f"Forward 未改：{gate['forward_untouched']}。诊断包未改：{gate['parent_package_untouched']}。",
        "",
        "## 口径",
        "- 单票日贡献 = 期末市值 − 上日市值 − 买入名义金额 + 卖出名义金额",
        "- 成本残差 = 腿权益变动 − 各票贡献合计，不摊回个股",
        "- 累计盈利 = 腿期末权益 − 期初资金",
        "- 主报告 100k；200k 只对照",
        "",
    ]
    for tag in ("100k", "200k"):
        lines.append(f"## {tag}")
        for sleeve in SLEEVES:
            rec = results[tag][sleeve]
            lines.append(
                f"### {sleeve} 总 pnl {fmt_num(rec['total_pnl'])}，"
                f"前10合计 {fmt_num(rec['top10_pnl'])}，"
                f"占腿总 pnl {fmt_pct(rec['top10_share_of_sleeve_pnl'])}，"
                f"占正贡献 {fmt_pct(rec['top10_share_of_positive'])}，"
                f"标的数 {rec['n_names']}，成本残差 {fmt_num(rec['cost_residual'])}"
            )
            lines.append("- 前 10：")
            for row in rec["rows"][:10]:
                lines.append(
                    f"  - {row['code']} {row['name']} pnl {fmt_num(row['pnl'])}，"
                    f"占腿总 pnl {fmt_pct(row['share_of_sleeve_pnl'])}，首次买入 {row['first_buy']}"
                )
            if sleeve == "smallcap":
                for year, yrec in rec["year_focus"].items():
                    lines.append(
                        f"- {year} 小市值年收益 {fmt_pct(yrec['sleeve_return'])}，"
                        f"年 pnl {fmt_num(yrec['sleeve_pnl'])}，"
                        f"前10占当年正贡献 {fmt_pct(yrec['top10_share_of_year_positive'])}"
                    )
                    for row in yrec["top10"][:5]:
                        lines.append(
                            f"  - {row['code']} {row['name']} pnl {fmt_num(row['pnl'])}，"
                            f"占当年正贡献 {fmt_pct(row['share_of_year_positive'])}"
                        )
                lines.append("- 期末持仓形成过程：")
                for code, shares in rec["end_holdings"].items():
                    spans = rec["hold_spans"].get(code, [])
                    span_txt = "；".join(f"{a}~{b}" for a, b in spans[-3:])
                    pnl = next((r["pnl"] for r in rec["rows"] if r["code"] == code), None)
                    lines.append(
                        f"  - {code} {display_name(code, '2026-11-12')} 期末 {shares} 股，"
                        f"首次买入 {rec['first_buy'].get(code)}，全样本 pnl {fmt_num(pnl)}，近段 {span_txt}"
                    )
            lines.append(
                f"- 停牌相关 pnl {fmt_num(rec['halt_pnl'])} / 名称日 {rec['halt_name_days']}；"
                f"涨跌停相关 pnl {fmt_num(rec['limit_pnl'])} / 名称日 {rec['limit_name_days']}；"
                f"退市名称 pnl {fmt_num(rec['delist_pnl'])} / 名称日 {rec['delist_name_days']}"
            )
            lines.append(
                f"- 送转事件 {rec['ca_event_count']} 次，事件日相关 pnl {fmt_num(rec['ca_day_pnl'])}"
            )
            lines.append("")
        combo_rec = results[tag]["combo"]
        lines.append(
            f"### combo 总 pnl {fmt_num(combo_rec['total_pnl'])}，"
            f"前10合计 {fmt_num(combo_rec['top10_pnl'])}，"
            f"占组合总 pnl {fmt_pct(combo_rec['top10_share_of_combo_pnl'])}，"
            f"占正贡献 {fmt_pct(combo_rec['top10_share_of_positive'])}"
        )
        for row in combo_rec["top10"]:
            lines.append(
                f"- {row['key']} pnl {fmt_num(row['pnl'])}，占组合总 pnl {fmt_pct(row['share_of_combo_pnl'])}"
            )
        lines.append("")
    lines.extend(
        [
            "## 必须单独声明",
            "- 本包不重跑、不改诊断规则。",
            "- 月度 399101 不是日频 PIT。",
            "- 不得升级正式 HIST，不得把 pit_399101 写成 PASS。",
            "- 不授权 Paper/Live。",
            f"- 生成时间 UTC：{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
            "",
        ]
    )
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    """执行只读归因审计。"""
    if not (OUT / "FROZEN_SPEC.md").exists():
        raise RuntimeError("必须先落盘 FROZEN_SPEC.md 再跑审计")
    OUT.mkdir(parents=True, exist_ok=True)
    forward_before = snapshot_forward()
    parent_before = snapshot_dir(PARENT_OUT)
    write_json("forward_sha256_before.json", forward_before)
    write_json("parent_sha256_before.json", parent_before)

    results: Dict[str, Any] = {}
    identity_ok = True
    for tag, _capital in CAPITALS:
        combo = pd.read_csv(PARENT_OUT / f"nav_combo_diagnostic_{tag}.csv")
        days = [str(x) for x in combo["date"]]
        sleeve_books = {}
        sleeve_nav = {}
        sleeve_ca = {}
        stock_codes = set()
        for sleeve in SLEEVES:
            trades = read_trades(PARENT_OUT / f"trades_{sleeve}_{tag}.csv")
            ca_events = read_ca(PARENT_OUT / f"ca_events_{sleeve}_{tag}.json")
            books = recon_books(trades, days, ca_events)
            sleeve_books[sleeve] = books
            sleeve_ca[sleeve] = ca_events
            sleeve_nav[sleeve] = pd.read_csv(PARENT_OUT / f"nav_{sleeve}_{tag}.csv")
            if sleeve != "etf":
                for book in books:
                    stock_codes.update(book["shares"])
                stock_codes.update(trades["asset"].tolist())
        stock_close, etf_close, paused, limit, raw_close = load_marks(days, sorted(stock_codes))
        results[tag] = {}
        for sleeve in SLEEVES:
            rec = attribute_sleeve(
                tag=tag,
                sleeve=sleeve,
                days=days,
                books=sleeve_books[sleeve],
                nav=sleeve_nav[sleeve],
                stock_close=stock_close,
                etf_close=etf_close,
                paused=paused,
                limit=limit,
                raw_close=raw_close,
                ca_events=sleeve_ca[sleeve],
            )
            # 小市值必须对上账本 invested；白马/ETF 要求还原市值不超过权益。
            if rec["identity_max_abs"] > 0.05 or rec["cash_min"] < -0.05:
                identity_ok = False
            if sleeve == "smallcap" and rec["invested_max_abs"] > 0.05:
                identity_ok = False
            results[tag][sleeve] = rec
            pd.DataFrame(rec["rows"]).to_csv(OUT / f"attribution_{sleeve}_{tag}.csv", index=False)
            write_json(
                f"year_focus_{sleeve}_{tag}.json",
                rec["year_focus"],
            )
        # 组合贡献=三腿贡献之和；三腿独立、不再平衡。
        combo_map: Dict[str, float] = {}
        for sleeve in SLEEVES:
            for row in results[tag][sleeve]["rows"]:
                key = f"{sleeve}:{row['code']}"
                combo_map[key] = combo_map.get(key, 0.0) + float(row["pnl"])
        combo_nav_end = float(combo["combo"].iloc[-1])
        combo_start = float(CAPITALS[0][1] if tag == "100k" else CAPITALS[1][1])
        combo_total = combo_nav_end - combo_start
        combo_ranked = sorted(combo_map.items(), key=lambda kv: kv[1], reverse=True)
        combo_top10 = combo_ranked[:10]
        combo_pos = float(sum(v for v in combo_map.values() if v > 0))
        combo_rec = {
            "total_pnl": combo_total,
            "name_pnl_sum": float(sum(combo_map.values())),
            "top10_pnl": float(sum(v for _, v in combo_top10)),
            "top10_share_of_combo_pnl": (float(sum(v for _, v in combo_top10)) / combo_total) if combo_total else None,
            "top10_share_of_positive": (float(sum(v for _, v in combo_top10)) / combo_pos) if combo_pos else None,
            "top10": [
                {"key": key, "pnl": pnl, "share_of_combo_pnl": (pnl / combo_total) if combo_total else None}
                for key, pnl in combo_top10
            ],
        }
        # 组合净值三腿列必须对上单腿权益。
        for sleeve in SLEEVES:
            merged = combo.merge(sleeve_nav[sleeve][["date", "equity"]], on="date", suffixes=("", "_nav"))
            if float((merged[sleeve] - merged["equity"]).abs().max()) > 0.05:
                identity_ok = False
        results[tag]["combo"] = combo_rec
        write_json(f"combo_attribution_{tag}.json", combo_rec)

    parent_after = snapshot_dir(PARENT_OUT)
    forward_after = snapshot_forward()
    write_json("parent_sha256_after.json", parent_after)
    write_json("forward_sha256_after.json", forward_after)
    parent_untouched = parent_before == parent_after and bool(parent_before)
    forward_untouched = forward_before == forward_after and bool(forward_before)

    artifacts_ok = all(
        (OUT / name).is_file()
        for name in (
            "FROZEN_SPEC.md",
            "attribution_smallcap_100k.csv",
            "attribution_whitehorse_100k.csv",
            "attribution_etf_100k.csv",
        )
    )
    verdict = "AUDIT_COMPLETE" if identity_ok and artifacts_ok and parent_untouched and forward_untouched else "FAIL"
    gate = {
        "package": PACKAGE,
        "parent_package": PARENT,
        "verdict": verdict,
        "diagnostic_only": True,
        "pit_399101": "FAIL",
        "official_hist_verdict": "FAIL",
        "rerun_backtest": False,
        "parent_package_untouched": parent_untouched,
        "forward_untouched": forward_untouched,
        "identity_ok": identity_ok,
        "artifacts_ok": artifacts_ok,
        "paper": "NO",
        "live": "NO",
        "actual_start": "2006-01-04",
        "actual_end": "2026-11-12",
        "smallcap_100k_top10_share_of_sleeve_pnl": results["100k"]["smallcap"]["top10_share_of_sleeve_pnl"],
        "smallcap_100k_top10_share_of_positive": results["100k"]["smallcap"]["top10_share_of_positive"],
        "combo_100k_top10_share_of_combo_pnl": results["100k"]["combo"]["top10_share_of_combo_pnl"],
        "smallcap_100k_invested_max_abs": results["100k"]["smallcap"]["invested_max_abs"],
        "notes": [
            "只读归因，不重跑回测",
            "非正式诊断，不得升级正式 HIST",
            "月度 399101 不是日频 PIT",
        ],
    }
    write_json("gate.json", gate)
    summary = {
        tag: {
            **{
                sleeve: {
                    k: results[tag][sleeve][k]
                    for k in results[tag][sleeve]
                    if k not in {"rows", "daily", "hold_spans", "first_buy"}
                }
                for sleeve in SLEEVES
            },
            "combo": results[tag]["combo"],
        }
        for tag in ("100k", "200k")
    }
    write_json("summary.json", summary)
    write_report(results, gate)
    identity_payload = {
        tag: {
            sleeve: {
                "identity_max_abs": results[tag][sleeve]["identity_max_abs"],
                "invested_max_abs": results[tag][sleeve]["invested_max_abs"],
                "cash_min": results[tag][sleeve]["cash_min"],
                "cost_residual": results[tag][sleeve]["cost_residual"],
            }
            for sleeve in SLEEVES
        }
        for tag in ("100k", "200k")
    }
    write_json("identity_check.json", identity_payload)
    artifacts_ok = all(
        (OUT / name).is_file()
        for name in (
            "FROZEN_SPEC.md",
            "REPORT.md",
            "gate.json",
            "attribution_smallcap_100k.csv",
            "attribution_whitehorse_100k.csv",
            "attribution_etf_100k.csv",
            "identity_check.json",
        )
    )
    if not artifacts_ok:
        gate["artifacts_ok"] = False
        gate["verdict"] = "FAIL"
        write_json("gate.json", gate)
    print(
        f"verdict={verdict} identity_ok={identity_ok} parent_untouched={parent_untouched} "
        f"forward_untouched={forward_untouched}",
        flush=True,
    )
    sc = results["100k"]["smallcap"]
    print(
        f"smallcap_100k total_pnl={sc['total_pnl']:.2f} top10_share={sc['top10_share_of_sleeve_pnl']} "
        f"top10_pos_share={sc['top10_share_of_positive']}",
        flush=True,
    )


if __name__ == "__main__":
    main()
