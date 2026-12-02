#!/usr/bin/env python3
"""Forward journal → lean_compat 执行层 overlay（只读 journal，不改 gate/meta）。

产出写到 ``EP_Shadow_Forward_Run_v1/lean_run/``：
  - signals/ep_targets_forward.jsonl + meta
  - equity_{100k,200k}.csv / orders_{100k,200k}.csv
  - book_daily_{100k,200k}.json（逐日实际持仓）
  - lean_metrics.json

供 ``export_ep_forward_view`` 合并进观察 JSON。
"""

from __future__ import annotations

import json
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pandas as pd

CONSOLE_DIR = Path(__file__).absolute().resolve().parent
REPO_ROOT = CONSOLE_DIR.parents[1]
ALPHALENS_EXAMPLES = REPO_ROOT.parent / "alphalens" / "alphalens" / "examples"
FACTOR_LAB = ALPHALENS_EXAMPLES / "factor_lab_output"
DEFAULT_JOURNAL_ROOT = FACTOR_LAB / "EP_Shadow_Forward_Run_v1"
BASELINE_BARS = FACTOR_LAB / "EP_Lean_Baseline_A_Repro_v1" / "bars" / "cn_equity"
HORIZON = 21
CAPITALS = (100_000.0, 200_000.0)

# 复用 Baseline 离线引擎（与 EpBaselineASnapshotAlgorithm 同语义）
if str(ALPHALENS_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(ALPHALENS_EXAMPLES))
import ep_lean_baseline_a_engine_v1 as lean_eng  # noqa: E402


def _load_json(path: Path) -> Any:
    """读 JSON；缺失返回 None。"""
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, obj: Any) -> None:
    """写 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _next_trading_day(day: str, cal: Optional[pd.DatetimeIndex] = None) -> Optional[str]:
    """下一交易日；可传入已加载日历避免反复 init。"""
    if not day:
        return None
    sig = pd.Timestamp(day).normalize()
    if cal is None:
        try:
            import qlib
            from qlib.constant import REG_CN
            from qlib.data import D

            qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region=REG_CN)
            cal = pd.DatetimeIndex(D.calendar(start_time=sig, end_time=None, freq="day", future=True))
        except Exception as exc:  # noqa: BLE001
            print(f"warn: calendar failed ({exc})", flush=True)
            return None
    for ts in cal:
        t = pd.Timestamp(ts).normalize()
        if t > sig:
            return t.strftime("%Y-%m-%d")
    return None


def _trading_calendar(start: str, end: str) -> pd.DatetimeIndex:
    """加载 [start, end] 交易日历（含 future 以便 T+H 未落地时仍可推 exit）。"""
    import qlib
    from qlib.constant import REG_CN
    from qlib.data import D

    qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region=REG_CN)
    # 向后多取一段供 horizon
    cal = D.calendar(start_time=start, end_time=None, freq="day", future=True)
    return pd.DatetimeIndex([pd.Timestamp(x).normalize() for x in cal])


def _exit_date_for_signal(signal_date: str, cal: pd.DatetimeIndex, horizon: int = HORIZON) -> Optional[str]:
    """exit = 信号日在日历上的 index + horizon（与 hz.build_events 一致）。"""
    sig = pd.Timestamp(signal_date).normalize()
    pos = {pd.Timestamp(d).normalize(): i for i, d in enumerate(cal)}
    i = pos.get(sig)
    if i is None:
        # 信号日不在日历：落到 ≤sig 的最近日
        prev = [d for d in cal if d <= sig]
        if not prev:
            return None
        i = pos[prev[-1]]
    i_exit = i + int(horizon)
    if i_exit >= len(cal):
        return None
    return pd.Timestamp(cal[i_exit]).strftime("%Y-%m-%d")


def _targets_from_day_dir(ddir: Path) -> Dict[str, float]:
    """从 target_positions / top10 取目标权重。"""
    tp = _load_json(ddir / "target_positions.json") or {}
    raw = tp.get("targets") if isinstance(tp, dict) else None
    if isinstance(raw, dict) and raw:
        return {str(k): float(v) for k, v in raw.items()}
    top = _load_json(ddir / "top10.json") or {}
    holdings = top.get("holdings") if isinstance(top, dict) else None
    out: Dict[str, float] = {}
    for h in holdings or []:
        if not isinstance(h, dict):
            continue
        a = str(h.get("asset") or "")
        w = h.get("weight")
        if a and isinstance(w, (int, float)) and math.isfinite(float(w)):
            out[a] = float(w)
    return out


def build_forward_events(journal_root: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    """只读 journal：每个唯一 signal_date 一条 LEAN event。

    返回 (events, assets)。持仓日继承的 signal_date 也会建 event（覆盖首日前已生效信号）。
    """
    journal_dir = journal_root / "forward_journal"
    if not journal_dir.is_dir():
        return [], []

    day_dirs = sorted(p for p in journal_dir.iterdir() if p.is_dir())
    # signal_date → (targets, source_day)
    by_sig: Dict[str, Dict[str, Any]] = {}
    for ddir in day_dirs:
        signal = _load_json(ddir / "signal.json") or {}
        sig = str(signal.get("signal_date") or "")
        if not sig:
            continue
        targets = _targets_from_day_dir(ddir)
        if not targets:
            continue
        # 信号日优先覆盖；持仓日仅在尚未收录时写入
        is_sig = bool(signal.get("is_signal_day"))
        if sig not in by_sig or is_sig:
            by_sig[sig] = {
                "signal_date": sig,
                "targets": targets,
                "top10": list(targets.keys()),
                "blocked": bool(signal.get("signal_blocked")) if is_sig else False,
            }

    if not by_sig:
        return [], []

    sigs = sorted(by_sig.keys())
    cal = _trading_calendar(sigs[0], sigs[-1])
    events: List[Dict[str, Any]] = []
    assets: List[str] = []
    for sig in sigs:
        info = by_sig[sig]
        if info.get("blocked"):
            continue
        entry = _next_trading_day(sig, cal)
        exit_d = _exit_date_for_signal(sig, cal, HORIZON)
        if not entry or not exit_d:
            print(f"warn: skip signal {sig}: entry={entry} exit={exit_d}", flush=True)
            continue
        targets = info["targets"]
        events.append(
            {
                "window": "FORWARD",
                "signal_date": sig,
                "entry_date": entry,
                "exit_date": exit_d,
                "horizon": HORIZON,
                "targets": targets,
                "top10": list(targets.keys()),
            }
        )
        assets.extend(targets.keys())

    # 按 entry_date 排序；同日只留一条（引擎 entry_map 覆盖）
    events.sort(key=lambda e: (e["entry_date"], e["signal_date"]))
    uniq_assets = sorted(set(assets))
    return events, uniq_assets


def _copy_or_link_bar(src: Path, dst: Path) -> bool:
    """复制 bar CSV；已存在则跳过。"""
    if dst.is_file():
        return True
    if not src.is_file():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(src.read_bytes())
    return True


def _fetch_missing_bars_qlib(assets: Sequence[str], bars_dir: Path, start: str, end: str) -> List[str]:
    """用 qlib 为缺票写 raw OHLCV CSV；返回仍缺失列表。"""
    missing = [a for a in assets if not (bars_dir / f"{a}.csv").is_file()]
    if not missing:
        return []
    try:
        import numpy as np
        import qlib
        from qlib.constant import REG_CN
        from qlib.data import D

        qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region=REG_CN)
        # 多取缓冲
        panel = D.features(
            list(missing),
            ["$open", "$close", "$factor"],
            start_time=start,
            end_time=end,
        )
        if panel is None or getattr(panel, "empty", True):
            return missing
        reset = panel.reset_index()
        cols = list(reset.columns)
        inst_col = "instrument" if "instrument" in cols else cols[0]
        dt_col = "datetime" if "datetime" in cols else cols[1]
        reset[dt_col] = pd.to_datetime(reset[dt_col])
        still: List[str] = []
        for asset, g in reset.groupby(inst_col):
            a = str(asset)
            g = g.sort_values(dt_col)
            rows = []
            for _, r in g.iterrows():
                fac = float(r["$factor"]) if "$factor" in g.columns and pd.notna(r["$factor"]) else 1.0
                if not (math.isfinite(fac) and fac > 0):
                    fac = 1.0
                o_adj = float(r["$open"]) if pd.notna(r["$open"]) else float("nan")
                c_adj = float(r["$close"]) if pd.notna(r["$close"]) else float("nan")
                if not (math.isfinite(o_adj) and o_adj > 0 and math.isfinite(c_adj) and c_adj > 0):
                    continue
                o = o_adj / fac
                c = c_adj / fac
                rows.append(
                    {
                        "Date": pd.Timestamp(r[dt_col]).strftime("%Y-%m-%d"),
                        "Open": o,
                        "High": max(o, c),
                        "Low": min(o, c),
                        "Close": c,
                        "Volume": 0.0,
                    }
                )
            if not rows:
                still.append(a)
                continue
            out = bars_dir / f"{a}.csv"
            out.parent.mkdir(parents=True, exist_ok=True)
            pd.DataFrame(rows).to_csv(out, index=False)
        for a in missing:
            if not (bars_dir / f"{a}.csv").is_file():
                still.append(a)
        return sorted(set(still))
    except Exception as exc:  # noqa: BLE001
        print(f"warn: qlib bar fetch failed ({exc})", flush=True)
        return missing


def ensure_bars(
    assets: Sequence[str],
    lean_run: Path,
    events: Sequence[Dict[str, Any]],
    *,
    extra_end: str = "",
) -> Path:
    """组装 lean_run/bars/cn_equity：先拷 Baseline，再按需补齐/延长到 exit。"""
    bars_dir = lean_run / "bars" / "cn_equity"
    bars_dir.mkdir(parents=True, exist_ok=True)
    for a in assets:
        src = BASELINE_BARS / f"{a}.csv"
        _copy_or_link_bar(src, bars_dir / f"{a}.csv")
    start = min(e["signal_date"] for e in events) if events else "2026-01-01"
    end = max(e["exit_date"] for e in events) if events else "2026-12-31"
    if extra_end and extra_end > end:
        end = extra_end
    # 若已有 CSV 末日 < end，强制用 qlib 重拉该标的以覆盖 exit/观察日
    need_refresh: List[str] = []
    for a in assets:
        p = bars_dir / f"{a}.csv"
        if not p.is_file():
            need_refresh.append(a)
            continue
        try:
            last = str(pd.read_csv(p, usecols=["Date"])["Date"].iloc[-1])
            if last < end:
                need_refresh.append(a)
        except Exception:  # noqa: BLE001
            need_refresh.append(a)
    if need_refresh:
        # 删旧文件再拉，避免半截行情
        for a in need_refresh:
            p = bars_dir / f"{a}.csv"
            if p.is_file():
                p.unlink()
        still = _fetch_missing_bars_qlib(need_refresh, bars_dir, start, end)
        if still:
            print(f"warn: bars still missing: {still}", flush=True)
    still2 = [a for a in assets if not (bars_dir / f"{a}.csv").is_file()]
    if still2:
        print(f"warn: bars absent: {still2}", flush=True)
    return bars_dir


def rebuild_daily_book(
    orders: pd.DataFrame,
    equity_daily: pd.DataFrame,
    *,
    capital: float,
    close_w: Optional[pd.DataFrame] = None,
) -> Dict[str, Dict[str, Any]]:
    """由 orders + equity 日历重建逐日实际持仓。

    返回 date → {entry_date, exit_date, equity, cash, util, holdings: [...]}
    权重优先用当日 close 盯市；util 用 (equity-cash)/equity。
    """
    book: Dict[str, Dict[str, Any]] = {}
    if equity_daily is None or equity_daily.empty:
        return book

    holdings: Dict[str, int] = {}
    # 每只股票自己的买入日；不再用整本一个 entry_date 覆盖
    entry_by: Dict[str, str] = {}
    entry_date = ""
    exit_date = ""

    orders_by_day: Dict[str, List[Dict[str, Any]]] = {}
    if orders is not None and not orders.empty:
        for _, r in orders.iterrows():
            d = str(r.get("date") or "")
            if not d:
                continue
            orders_by_day.setdefault(d, []).append(r.to_dict())

    def _position_after(order: Dict[str, Any]) -> Optional[int]:
        """连续换仓订单带 position_after；旧全平订单没有该字段。"""
        if "position_after" not in order:
            return None
        raw = order.get("position_after")
        if raw is None or (isinstance(raw, float) and pd.isna(raw)):
            return None
        return int(raw)

    for _, erow in equity_daily.iterrows():
        d = str(erow.get("date") or "")
        if not d:
            continue
        day_orders = orders_by_day.get(d) or []
        # 先卖后买，与成交顺序一致；部分卖出不能把整只仓删掉
        sells = [o for o in day_orders if str(o.get("side") or "").lower() == "sell"]
        buys = [o for o in day_orders if str(o.get("side") or "").lower() == "buy"]
        for o in sells:
            a = str(o.get("asset") or "")
            if not a:
                continue
            pa = _position_after(o)
            if pa is None:
                holdings.pop(a, None)
                entry_by.pop(a, None)
                continue
            if pa <= 0:
                holdings.pop(a, None)
                entry_by.pop(a, None)
            else:
                holdings[a] = pa
                ent = str(o.get("entry_date") or "")
                if ent and ent.lower() != "nan":
                    entry_by[a] = ent
        for o in buys:
            a = str(o.get("asset") or "")
            sh = int(o.get("shares") or 0)
            if not a or sh <= 0:
                continue
            prev = int(holdings.get(a, 0))
            pa = _position_after(o)
            holdings[a] = pa if pa is not None else sh
            ent = str(o.get("entry_date") or "")
            if ent.lower() == "nan":
                ent = ""
            # 新开仓才采用订单上的买入日；续持沿用已有买入日
            if prev <= 0:
                entry_by[a] = ent or d
            elif a not in entry_by:
                entry_by[a] = ent or d
            entry_date = entry_by[a]
            exit_date = str(o.get("exit_date") or exit_date or "")
        if bool(erow.get("is_exit")) and not any(_position_after(o) is not None for o in day_orders):
            # 仅旧事件全平：退出日收盘后空仓
            holdings = {}
            entry_by = {}
            entry_date = ""
            exit_date = ""

        eq = float(erow.get("equity") or capital)
        cash = float(erow.get("cash") or 0.0)
        util = ((eq - cash) / eq) if eq > 0 else 0.0

        ts = pd.Timestamp(d)
        hold_rows = []
        for a, sh in sorted(holdings.items()):
            if sh <= 0:
                continue
            px = float("nan")
            if close_w is not None and ts in close_w.index and a in close_w.columns:
                try:
                    px = float(close_w.loc[ts, a])
                except Exception:  # noqa: BLE001
                    px = float("nan")
            if not (math.isfinite(px) and px > 0):
                for o in buys:
                    if str(o.get("asset")) == a and isinstance(o.get("price"), (int, float)):
                        px = float(o["price"])
                        break
            mv = sh * px if math.isfinite(px) and px > 0 else 0.0
            hold_rows.append(
                {
                    "asset": a,
                    "lots": sh,
                    "price": px if math.isfinite(px) and px > 0 else None,
                    "market_value": mv,
                    "weight": (mv / eq) if eq > 0 else 0.0,
                    "entry_date": str(entry_by.get(a) or ""),
                    "exit_date": exit_date,
                }
            )

        book[d] = {
            "date": d,
            "equity": eq,
            "cash": cash,
            "util": util,
            "n_holdings": len(hold_rows),
            "is_entry": bool(erow.get("is_entry")),
            "is_exit": bool(erow.get("is_exit")),
            "entry_date": min(entry_by.values()) if entry_by else "",
            "exit_date": exit_date,
            "holdings": hold_rows,
        }

    return book


def run_forward_lean_overlay(journal_root: Path) -> Dict[str, Any]:
    """构建事件、补 bars、跑 100k/200k、写 lean_run 并返回 overlay 摘要。"""
    lean_run = journal_root / "lean_run"
    lean_run.mkdir(parents=True, exist_ok=True)
    sig_dir = lean_run / "signals"
    sig_dir.mkdir(parents=True, exist_ok=True)

    events, assets = build_forward_events(journal_root)
    jsonl = sig_dir / "ep_targets_forward.jsonl"
    with jsonl.open("w", encoding="utf-8") as f:
        for ev in events:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")

    meta = {
        "package": "EP_Shadow_Forward_Run_v1",
        "kind": "forward_lean_signals",
        "engine": "lean_compat_continuous_rebalance_v1",
        "horizon": HORIZON,
        "capitals": list(CAPITALS),
        "n_events": len(events),
        "n_assets": len(assets),
        "assets": assets,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "note": "Read-only from forward_journal; does not modify journal/gate",
        "paper": False,
        "live": False,
    }
    _write_json(sig_dir / "ep_targets_meta.json", meta)
    (sig_dir / "assets.txt").write_text("\n".join(assets) + ("\n" if assets else ""), encoding="utf-8")

    if not events:
        summary = {
            "ok": False,
            "error": "no_forward_events",
            "lean_run_dir": str(lean_run),
            "engine": "lean_compat_continuous_rebalance_v1",
            "books": {},
            "orders_by_date": {},
            "equity_by_date": {},
        }
        _write_json(lean_run / "lean_metrics.json", summary)
        return summary

    # 观察窗末日也要有价，否则 exit/持仓日账本断层
    journal_dir = journal_root / "forward_journal"
    journal_last = ""
    if journal_dir.is_dir():
        days = sorted(p.name for p in journal_dir.iterdir() if p.is_dir() and len(p.name) == 10)
        journal_last = days[-1] if days else ""
    bars_dir = ensure_bars(assets, lean_run, events, extra_end=journal_last)
    open_w, close_w = lean_eng.load_bar_panel(bars_dir, assets)
    print("forward lean bars", open_w.shape, close_w.shape, "events", len(events), flush=True)

    books: Dict[str, Dict[str, Any]] = {}
    orders_by_date: Dict[str, List[Dict[str, Any]]] = {}
    equity_by_cap: Dict[str, Dict[str, Any]] = {}
    metrics: Dict[str, Any] = {}

    for cap in CAPITALS:
        tag = f"{int(cap // 1000)}k"
        # 连续换仓：重叠标的不先卖光再买回。不改 journal。
        daily, orders, met = lean_eng.run_continuous_rebalance(
            events=events,
            open_w=open_w,
            close_w=close_w,
            capital=float(cap),
            tag="FORWARD",
        )
        met.pop("rebalance_audit", None)
        daily.to_csv(lean_run / f"equity_{tag}.csv", index=False)
        orders.to_csv(lean_run / f"orders_{tag}.csv", index=False)
        metrics[tag] = met
        book = rebuild_daily_book(orders, daily, capital=float(cap), close_w=close_w)
        books[tag] = book
        _write_json(lean_run / f"book_daily_{tag}.json", book)

        for _, r in daily.iterrows():
            d = str(r.get("date") or "")
            equity_by_cap.setdefault(d, {})[tag] = {
                "equity": float(r["equity"]) if pd.notna(r.get("equity")) else None,
                "cash": float(r["cash"]) if pd.notna(r.get("cash")) else None,
                "util": (book.get(d) or {}).get("util"),
                "is_entry": bool(r.get("is_entry")),
                "is_exit": bool(r.get("is_exit")),
                "n_holdings": int(r.get("n_holdings") or 0),
            }

        def _clean_date_field(v: Any, fallback: str = "") -> str:
            """订单行日期字段：滤掉 nan/None。"""
            if v is None or (isinstance(v, float) and pd.isna(v)):
                return fallback
            s = str(v).strip()
            return fallback if (not s or s.lower() == "nan") else s

        exit_to_ev = {str(e["exit_date"]): e for e in events}
        entry_to_ev = {str(e["entry_date"]): e for e in events}
        if orders is not None and not orders.empty:
            for _, r in orders.iterrows():
                d = str(r.get("date") or "")
                side = str(r.get("side") or "").lower()
                ev = entry_to_ev.get(d) if side == "buy" else exit_to_ev.get(d) if side == "sell" else None
                fb_sig = str((ev or {}).get("signal_date") or "")
                fb_ent = str((ev or {}).get("entry_date") or "")
                fb_exd = str((ev or {}).get("exit_date") or "")
                sh = int(r.get("shares") or 0)
                row = {
                    "capital": float(cap),
                    "asset": str(r.get("asset") or ""),
                    "side": str(r.get("side") or "").upper(),
                    "planned_lots": sh,
                    "filled_lots": sh,
                    "raw_exec_price": float(r["price"]) if pd.notna(r.get("price")) else None,
                    "fee": float(r["fee"]) if pd.notna(r.get("fee")) else None,
                    "reason": str(r.get("reason") or ""),
                    "unfilled_reason": "",
                    "target_weight": None,
                    "signal_date": _clean_date_field(r.get("signal_date"), fb_sig),
                    "entry_date": _clean_date_field(r.get("entry_date"), fb_ent),
                    "exit_date": _clean_date_field(r.get("exit_date"), fb_exd),
                }
                orders_by_date.setdefault(d, []).append(row)

    summary = {
        "ok": True,
        "package": "EP_Shadow_Forward_Run_v1",
        "engine": "lean_compat_continuous_rebalance_v1",
        "lean_run_dir": str(lean_run),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "n_events": len(events),
        "metrics": metrics,
        "paper": False,
        "live": False,
    }
    _write_json(lean_run / "lean_metrics.json", summary)

    return {
        "ok": True,
        "engine": "lean_compat_continuous_rebalance_v1",
        "lean_run_dir": str(lean_run),
        "books": books,
        "orders_by_date": orders_by_date,
        "equity_by_date": equity_by_cap,
        "events": events,
        "metrics": metrics,
    }


def _book_asof(books: Dict[str, Dict[str, Any]], date: str) -> Dict[str, Any]:
    """取 ≤date 的最近一日账本（行情未覆盖 exit 时向前填充持仓）。"""
    if not books or not date:
        return {}
    if date in books:
        return books[date]
    prev = [k for k in books if k <= date]
    if not prev:
        return {}
    return books[max(prev)]


def merge_lean_into_days(days: List[Dict[str, Any]], overlay: Dict[str, Any]) -> None:
    """就地用 lean overlay 覆盖每日 execution / actual 权重 / util。"""
    if not overlay or not overlay.get("ok"):
        return
    books_100 = (overlay.get("books") or {}).get("100k") or {}
    books_200 = (overlay.get("books") or {}).get("200k") or {}
    orders_by_date = overlay.get("orders_by_date") or {}
    equity_by_date = overlay.get("equity_by_date") or {}

    for day in days:
        d = str(day.get("date") or "")
        b100 = _book_asof(books_100, d)
        b200 = _book_asof(books_200, d)
        eq = equity_by_date.get(d) or equity_by_date.get(b100.get("date") or "") or {}

        # 执行：LEAN 真实买卖
        day["execution"] = list(orders_by_date.get(d) or [])
        ok_n = sum(1 for e in day["execution"] if str(e.get("reason") or "") in ("ok", "exit", "lot_cash_partial", "lot_floor_partial"))
        # 无失败理由或 exit 视为完成
        halt_n = 0
        for e in day["execution"]:
            reason = str(e.get("reason") or "")
            if reason in ("lot_floor", "lot_cash", "bad_price"):
                halt_n += 1
        day["exec_ok_n"] = max(0, len(day["execution"]) - halt_n)
        day["exec_halt_n"] = halt_n

        lean_hold = {str(h["asset"]): h for h in (b100.get("holdings") or [])}
        lean_flat = int(b100.get("n_holdings") or 0) == 0
        # 空仓日：目标买入日统一为当前信号的 T+1（避免沿用已结束持有期）
        pending_entry = ""
        if lean_flat and day.get("signal_date"):
            pending_entry = _next_trading_day(str(day.get("signal_date") or "")) or ""
        for h in day.get("holdings") or []:
            a = str(h.get("asset") or "")
            lh = lean_hold.get(a)
            if lh:
                h["actual_lots"] = lh.get("lots")
                h["actual_weight_100k"] = lh.get("weight")
                if lh.get("entry_date"):
                    h["entry_date"] = lh["entry_date"]
            else:
                # 目标在、账本无：尚未 T+1 成交或已清仓
                h["actual_lots"] = 0
                h["actual_weight_100k"] = 0.0
                if pending_entry:
                    h["entry_date"] = pending_entry

        if b100.get("util") is not None:
            day["util_100k"] = b100["util"]
        if b200.get("util") is not None:
            day["util_200k"] = b200["util"]
        if eq.get("100k"):
            day["lean_equity_100k"] = eq["100k"].get("equity")
        if eq.get("200k"):
            day["lean_equity_200k"] = eq["200k"].get("equity")
        day["lean_n_hold"] = b100.get("n_holdings")
        day["lean_entry_date"] = b100.get("entry_date") or ""
        day["lean_exit_date"] = b100.get("exit_date") or ""
        day["lean_rebalance"] = bool(b100.get("is_entry"))
        day["execution_engine"] = "lean_compat_continuous_rebalance_v1"

        # 对账行：用 LEAN util 刷新（保留 journal explain 作参考）
        recon = day.get("reconciliation") or []
        for r in recon:
            cap = r.get("capital")
            if isinstance(cap, (int, float)) and abs(float(cap) - 100000) < 1e-6 and b100.get("util") is not None:
                r["util"] = b100["util"]
                r["explain"] = (str(r.get("explain") or "") + " | lean_compat").strip(" |")
            if isinstance(cap, (int, float)) and abs(float(cap) - 200000) < 1e-6 and b200.get("util") is not None:
                r["util"] = b200["util"]
                r["explain"] = (str(r.get("explain") or "") + " | lean_compat").strip(" |")


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_JOURNAL_ROOT
    out = run_forward_lean_overlay(root)
    print("overlay ok=", out.get("ok"), "events", len(out.get("events") or []), "->", out.get("lean_run_dir"))
