#!/usr/bin/env python3
"""把 EP Forward journal / Ops 演练持仓导出成控制台专用 JSON（只读源数据）。

写出：
- ``EP_Shadow_Forward_view.json``（Forward 观察）
- ``EP_Ops_Rehearsal_view.json``（锚点前 Ops Rehearsal 逐日持仓）

文件名故意不是 ``*_positions.json``，避免混入训练历史列表。

Usage (from qlib repo root)::

    .venv/bin/python examples/console/export_ep_forward_view.py
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

CONSOLE_DIR = Path(__file__).absolute().resolve().parent
REPO_ROOT = CONSOLE_DIR.parents[1]
FACTOR_LAB = (
    REPO_ROOT.parent
    / "alphalens"
    / "alphalens"
    / "examples"
    / "factor_lab_output"
)
DEFAULT_OUT = CONSOLE_DIR / "data" / "runs" / "EP_Shadow_Forward_view.json"
DEFAULT_REHEARSAL_OUT = CONSOLE_DIR / "data" / "runs" / "EP_Ops_Rehearsal_view.json"
DEFAULT_JOURNAL_ROOT = FACTOR_LAB / "EP_Shadow_Forward_Run_v1"
DEFAULT_OPS_ROOT = FACTOR_LAB / "EP_Shadow_Paper_Operational_Readiness_v1"
NAME_MAP_PATH = CONSOLE_DIR / "data" / "ref" / "stock_name_map.json"


def parse_args() -> argparse.Namespace:
    """命令行：Forward journal / Ops 演练根目录与输出路径。"""
    p = argparse.ArgumentParser(description="Export EP Forward + Ops Rehearsal for console view")
    p.add_argument("--journal-root", default=str(DEFAULT_JOURNAL_ROOT))
    p.add_argument("--out", default=str(DEFAULT_OUT))
    p.add_argument("--ops-root", default=str(DEFAULT_OPS_ROOT))
    p.add_argument("--rehearsal-out", default=str(DEFAULT_REHEARSAL_OUT))
    return p.parse_args()


def _load_json(path: Path) -> Any:
    """读 JSON；缺失则返回 None。"""
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _load_name_map() -> Dict[str, str]:
    """股票代码 → 名称；缺失时返回空表。"""
    raw = _load_json(NAME_MAP_PATH)
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items()}
    return {}


def _read_recon(path: Path) -> List[Dict[str, Any]]:
    """读当日 reconciliation.csv（完整两档资金以 journal 为准）。"""
    if not path.is_file():
        return []
    rows: List[Dict[str, Any]] = []
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            capital = row.get("capital")
            try:
                cap_f = float(capital) if capital not in (None, "") else float("nan")
            except ValueError:
                cap_f = float("nan")
            util = row.get("util")
            try:
                util_f = float(util) if util not in (None, "") else float("nan")
            except ValueError:
                util_f = float("nan")
            drift_raw = str(row.get("drift_flag") or "").strip().lower()
            rows.append(
                {
                    "capital": cap_f,
                    "util": util_f,
                    "abs_weight_diff_sum": _to_float(row.get("abs_weight_diff_sum")),
                    "drift_flag": drift_raw in ("true", "1", "yes"),
                    "explain": str(row.get("explain") or ""),
                }
            )
    return rows


def _to_float(v: Any) -> Optional[float]:
    """宽松转 float。"""
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _is_finite(v: Any) -> bool:
    """是否为有限数值。"""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _exec_rows(raw: Any) -> List[Dict[str, Any]]:
    """归一化 execution_simulation.json。"""
    if isinstance(raw, dict):
        rows = raw.get("rows") or raw.get("items") or []
    elif isinstance(raw, list):
        rows = raw
    else:
        rows = []
    out: List[Dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        out.append(
            {
                "capital": _to_float(r.get("capital")),
                "asset": str(r.get("asset") or ""),
                "side": str(r.get("side") or ""),
                "target_weight": _to_float(r.get("target_weight")),
                "planned_lots": r.get("planned_lots"),
                "filled_lots": r.get("filled_lots"),
                "unfilled_lots": r.get("unfilled_lots"),
                "raw_exec_price": _to_float(r.get("raw_exec_price")),
                "fee": _to_float(r.get("fee")),
                "reason": str(r.get("reason") or ""),
                "unfilled_reason": str(r.get("unfilled_reason") or ""),
            }
        )
    return out


def _recon_by_capital(recon: List[Dict[str, Any]], capital: float) -> Optional[Dict[str, Any]]:
    """按资金档位取对账行。"""
    for row in recon:
        if _is_finite(row.get("capital")) and abs(float(row["capital"]) - capital) < 1e-6:
            return row
    return None


def _industry_summary(holdings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """按持仓权重聚合行业占比。"""
    agg: Dict[str, Dict[str, Any]] = {}
    for h in holdings:
        code = str(h.get("industry_code") or "")
        name = str(h.get("industry_name") or "") or "未知"
        key = code or name
        slot = agg.setdefault(
            key,
            {"industry_code": code, "industry_name": name, "weight": 0.0, "n": 0},
        )
        w = h.get("weight")
        if _is_finite(w):
            slot["weight"] += float(w)
        slot["n"] += 1
    rows = list(agg.values())
    rows.sort(key=lambda r: (-float(r["weight"]), str(r["industry_name"])))
    return rows


def _asset_set(holdings: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """asset → 持仓行。"""
    out: Dict[str, Dict[str, Any]] = {}
    for h in holdings:
        asset = str(h.get("asset") or "")
        if asset:
            out[asset] = h
    return out


def _turnover(
    prev_holdings: List[Dict[str, Any]],
    cur_holdings: List[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """相对前一日持仓集合差：新进 / 退出（首日为空）。"""
    prev = _asset_set(prev_holdings)
    cur = _asset_set(cur_holdings)
    entered = [
        {
            "asset": a,
            "name": cur[a].get("name") or "",
            "weight": cur[a].get("weight"),
            "industry_name": cur[a].get("industry_name") or "",
            # 新进：用当日持仓上的买入参考日（信号日）
            "entry_date": str(cur[a].get("entry_date") or ""),
        }
        for a in sorted(set(cur) - set(prev))
    ]
    exited = [
        {
            "asset": a,
            "name": prev[a].get("name") or "",
            "weight": prev[a].get("weight"),
            "industry_name": prev[a].get("industry_name") or "",
            # 退出：沿用前日持仓记录的买入日
            "entry_date": str(prev[a].get("entry_date") or ""),
        }
        for a in sorted(set(prev) - set(cur))
    ]
    return {"entered": entered, "exited": exited}


def _carry_entry_dates(
    holdings: List[Dict[str, Any]],
    last_entry: Dict[str, str],
    *,
    fallback: str,
    csv_entry: bool = False,
) -> None:
    """按标的连续持有写入 entry_date，并更新 last_entry。

    - 已在 last_entry：沿用（再平衡日也不齐跳）
    - 新进：用 fallback；若 csv_entry=True 则优先用行上已有 entry_date
    - 当日结束后：last_entry 仅保留仍在仓标的
    """
    today_assets: List[str] = []
    for h in holdings:
        asset = str(h.get("asset") or "")
        if not asset:
            continue
        today_assets.append(asset)
        if asset in last_entry and last_entry[asset]:
            h["entry_date"] = last_entry[asset]
        else:
            # 新进：演练可沿用 CSV 首日；Forward 用 signal_date/观察日
            raw = str(h.get("entry_date") or "") if csv_entry else ""
            h["entry_date"] = raw or fallback
        last_entry[asset] = str(h.get("entry_date") or "")
    # 出仓标的从链上清除，下次再进视为新买入
    keep = set(today_assets)
    for a in list(last_entry):
        if a not in keep:
            del last_entry[a]


def _attach_forward_entry_dates(
    holdings: List[Dict[str, Any]],
    last_entry: Dict[str, str],
    *,
    signal_date: str,
    date: str,
) -> None:
    """Forward 持仓就地写入 entry_date：连续持有沿用，新进记 signal_date（缺省观察日）。"""
    _carry_entry_dates(
        holdings,
        last_entry,
        fallback=str(signal_date or date or ""),
        csv_entry=False,
    )


def _price_on_or_after(series: "pd.Series", day: str) -> Optional[float]:
    """取 day 当日或之后第一个有效收盘价。"""
    import pandas as pd

    if series is None or series.empty or not day:
        return None
    idx = pd.to_datetime(series.index)
    ser = pd.Series(series.to_numpy(dtype=float), index=idx).sort_index()
    ts = pd.Timestamp(day)
    sub = ser.loc[ser.index >= ts]
    sub = sub[sub.notna() & (sub > 0)]
    if sub.empty:
        return None
    return float(sub.iloc[0])


def _price_on_or_before(series: "pd.Series", day: str) -> Optional[float]:
    """取 day 当日或之前最后一个有效收盘价。"""
    import pandas as pd

    if series is None or series.empty or not day:
        return None
    idx = pd.to_datetime(series.index)
    ser = pd.Series(series.to_numpy(dtype=float), index=idx).sort_index()
    ts = pd.Timestamp(day)
    sub = ser.loc[ser.index <= ts]
    sub = sub[sub.notna() & (sub > 0)]
    if sub.empty:
        return None
    return float(sub.iloc[-1])


def _attach_exit_returns(days: List[Dict[str, Any]]) -> None:
    """为退出行补持有期收益率：adj close[退出日] / adj close[买入日] - 1。

    买入日用 entry_date（信号日参考）；退出日用观察日 date。
    缺价则 ret=None，不阻断导出。
    """
    pairs: List[tuple[str, str, str]] = []  # asset, entry, exit
    for day in days:
        exit_day = str(day.get("date") or "")
        for row in day.get("exited") or []:
            asset = str(row.get("asset") or "")
            entry = str(row.get("entry_date") or "")
            if asset and entry and exit_day:
                pairs.append((asset, entry, exit_day))
    if not pairs:
        return

    assets = sorted({a for a, _, _ in pairs})
    start = min(e for _, e, _ in pairs)
    end = max(x for _, _, x in pairs)
    close_by: Dict[str, Any] = {}
    try:
        import pandas as pd
        import qlib
        from qlib.constant import REG_CN
        from qlib.data import D

        qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region=REG_CN)
        panel = D.features(assets, ["$close"], start_time=start, end_time=end)
        if panel is not None and not getattr(panel, "empty", True):
            reset = panel.reset_index()
            cols = list(reset.columns)
            inst_col = "instrument" if "instrument" in cols else cols[0]
            dt_col = "datetime" if "datetime" in cols else ("date" if "date" in cols else cols[1])
            val_col = "$close" if "$close" in cols else cols[-1]
            reset[dt_col] = pd.to_datetime(reset[dt_col])
            for asset, g in reset.groupby(inst_col):
                close_by[str(asset)] = g.set_index(dt_col)[val_col].sort_index()
    except Exception as exc:  # noqa: BLE001 — 控制台导出允许降级
        print(f"warn: exit returns skipped ({exc})", flush=True)
        return

    for day in days:
        exit_day = str(day.get("date") or "")
        for row in day.get("exited") or []:
            asset = str(row.get("asset") or "")
            entry = str(row.get("entry_date") or "")
            ser = close_by.get(asset)
            px0 = _price_on_or_after(ser, entry) if ser is not None else None
            px1 = _price_on_or_before(ser, exit_day) if ser is not None else None
            if px0 is not None and px1 is not None and px0 > 0:
                row["ret"] = float(px1 / px0 - 1.0)
                row["entry_px"] = px0
                row["exit_px"] = px1
            else:
                row["ret"] = None
                row["entry_px"] = px0
                row["exit_px"] = px1


def _enrich_day(day: Dict[str, Any], prev: Optional[Dict[str, Any]]) -> None:
    """就地补日级汇总字段（util/drift/进出/行业）。"""
    holdings = day.get("holdings") or []
    recon = day.get("reconciliation") or []
    execution = day.get("execution") or []
    r100 = _recon_by_capital(recon, 100000.0)
    r200 = _recon_by_capital(recon, 200000.0)
    day["n_hold"] = len(holdings)
    day["industry_summary"] = _industry_summary(holdings)
    day["util_100k"] = r100.get("util") if r100 else None
    day["util_200k"] = r200.get("util") if r200 else None
    day["drift_100k"] = bool(r100.get("drift_flag")) if r100 else False
    day["drift_200k"] = bool(r200.get("drift_flag")) if r200 else False
    ok_n = sum(1 for e in execution if str(e.get("reason") or "") == "ok")
    halt_n = len(execution) - ok_n
    day["exec_ok_n"] = ok_n
    day["exec_halt_n"] = halt_n
    # 首个观察日无前日，进出留空，避免把全仓误标为「新进」
    if prev is None:
        day["entered"] = []
        day["exited"] = []
    else:
        turn = _turnover(prev.get("holdings") or [], holdings)
        day["entered"] = turn["entered"]
        day["exited"] = turn["exited"]


def _build_summary(days: List[Dict[str, Any]], gate: Dict[str, Any]) -> Dict[str, Any]:
    """根级观察摘要（非 IC/净值）。"""
    n_signal = sum(1 for d in days if d.get("is_signal_day"))
    n_holding = len(days) - n_signal
    util100 = [float(d["util_100k"]) for d in days if _is_finite(d.get("util_100k"))]
    util200 = [float(d["util_200k"]) for d in days if _is_finite(d.get("util_200k"))]
    ok = sum(int(d.get("exec_ok_n") or 0) for d in days)
    halt = sum(int(d.get("exec_halt_n") or 0) for d in days)
    total_exec = ok + halt
    return {
        "progress": gate.get("progress"),
        "n_days": len(days),
        "n_signal_days": n_signal,
        "n_holding_days": n_holding,
        "n_drift_days_100k": sum(1 for d in days if d.get("drift_100k")),
        "n_drift_days_200k": sum(1 for d in days if d.get("drift_200k")),
        "avg_util_100k": (sum(util100) / len(util100)) if util100 else None,
        "avg_util_200k": (sum(util200) / len(util200)) if util200 else None,
        "exec_ok_rate": (ok / total_exec) if total_exec else None,
    }


def _truthy(v: Any) -> bool:
    """CSV 布尔宽松解析。"""
    return str(v or "").strip().lower() in ("true", "1", "yes")


def _read_ops_recon_by_date(path: Path) -> Dict[str, Dict[str, Any]]:
    """读 Ops daily_reconciliation.csv → date 索引。"""
    out: Dict[str, Dict[str, Any]] = {}
    if not path.is_file():
        return out
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            date = str(row.get("date") or "").strip()
            if not date:
                continue
            out[date] = {
                "drift_flag": _truthy(row.get("drift_flag")),
                "abs_weight_diff_sum": _to_float(row.get("abs_weight_diff_sum")),
                "explain": str(row.get("explain") or ""),
                "n_target": row.get("n_target"),
                "n_held": row.get("n_held"),
            }
    return out


def export_rehearsal(ops_root: Path, out_path: Path) -> Dict[str, Any]:
    """只读 Ops Readiness 的 position_log + recon，写出演练 JSON。不写源目录。"""
    log_path = ops_root / "daily_position_log.csv"
    if not log_path.is_file():
        raise FileNotFoundError(f"ops position log missing: {log_path}")
    names = _load_name_map()
    recon_by_date = _read_ops_recon_by_date(ops_root / "daily_reconciliation.csv")

    by_date: "OrderedDict[str, List[Dict[str, str]]]" = OrderedDict()
    with log_path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            date = str(row.get("date") or "").strip()
            if not date:
                continue
            by_date.setdefault(date, []).append(row)

    days: List[Dict[str, Any]] = []
    # 按标的连续持有追踪买入日，覆盖 CSV 再平衡整包齐跳
    last_entry: Dict[str, str] = {}
    for date, rows in by_date.items():
        head = rows[0]
        holdings: List[Dict[str, Any]] = []
        for r in rows:
            asset = str(r.get("asset") or "").strip()
            if not asset:
                continue
            actual_w = _to_float(r.get("actual_weight"))
            holdings.append(
                {
                    "asset": asset,
                    "name": names.get(asset, ""),
                    "target_weight": _to_float(r.get("target_weight")),
                    "actual_weight": actual_w,
                    # 供通用进出差集复用 weight 字段
                    "weight": actual_w,
                    "actual_lots": _to_float(r.get("actual_lots")),
                    "mark_price": _to_float(r.get("mark_price")),
                    "entry_date": str(r.get("entry_date") or ""),
                    "exit_date": str(r.get("exit_date") or ""),
                    "in_position": _truthy(r.get("in_position")),
                }
            )
        # 连续持仓沿用 last_entry；新进优先 CSV entry_date
        _carry_entry_dates(
            holdings,
            last_entry,
            fallback=str(date),
            csv_entry=True,
        )
        recon = recon_by_date.get(date) or {}
        day: Dict[str, Any] = {
            "date": date,
            "signal_date": str(head.get("signal_date") or ""),
            "equity": _to_float(head.get("equity")),
            "util": _to_float(head.get("util")),
            "n_hold": len(holdings),
            "record_class": str(head.get("record_class") or "HISTORICAL_OPS_REHEARSAL"),
            "drift_flag": bool(recon.get("drift_flag")),
            "abs_weight_diff_sum": recon.get("abs_weight_diff_sum"),
            "explain": str(recon.get("explain") or ""),
            "holdings": holdings,
        }
        if not days:
            day["entered"] = []
            day["exited"] = []
        else:
            turn = _turnover(days[-1].get("holdings") or [], holdings)
            day["entered"] = turn["entered"]
            day["exited"] = turn["exited"]
        days.append(day)

    # 演练退出行同样补持有期收益率
    _attach_exit_returns(days)

    utils = [float(d["util"]) for d in days if _is_finite(d.get("util"))]
    payload = {
        "package": "EP_Shadow_Paper_Operational_Readiness_v1",
        "kind": "ops_rehearsal",
        "note": "HISTORICAL_OPS_REHEARSAL / 锚点前演练 · 非 Forward；只读 Ops CSV",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "ops_root": str(ops_root),
        "summary": {
            "n_days": len(days),
            "start": days[0]["date"] if days else None,
            "end": days[-1]["date"] if days else None,
            "first_equity": days[0].get("equity") if days else None,
            "last_equity": days[-1].get("equity") if days else None,
            "avg_util": (sum(utils) / len(utils)) if utils else None,
            "n_drift_days": sum(1 for d in days if d.get("drift_flag")),
        },
        "n_days": len(days),
        "latest_date": days[-1]["date"] if days else None,
        "days": days,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # 体积较大：紧凑 JSON，不加 indent
    out_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return payload


def export(journal_root: Path, out_path: Path) -> Dict[str, Any]:
    """扫描 journal 日目录并写出控制台 JSON。不写 journal。"""
    if not journal_root.is_dir():
        raise FileNotFoundError(f"journal root missing: {journal_root}")
    gate = _load_json(journal_root / "forward_gate.json") or {}
    names = _load_name_map()
    journal_dir = journal_root / "forward_journal"
    day_dirs = sorted(
        [p for p in journal_dir.iterdir() if p.is_dir()] if journal_dir.is_dir() else []
    )
    days: List[Dict[str, Any]] = []
    # 跨日 last_entry：仅新进赋 signal_date，避免空字段导致再平衡齐跳
    last_entry: Dict[str, str] = {}
    for ddir in day_dirs:
        meta = _load_json(ddir / "meta.json") or {}
        signal = _load_json(ddir / "signal.json") or {}
        top = _load_json(ddir / "top10.json") or {}
        holdings_raw = top.get("holdings") if isinstance(top, dict) else None
        holdings: List[Dict[str, Any]] = []
        for h in holdings_raw or []:
            if not isinstance(h, dict):
                continue
            asset = str(h.get("asset") or "")
            holdings.append(
                {
                    "rank": h.get("rank"),
                    "asset": asset,
                    "name": names.get(asset, ""),
                    "weight": _to_float(h.get("weight")),
                    "ep_raw": _to_float(h.get("ep_raw")),
                    "industry_code": str(h.get("industry_code") or ""),
                    "industry_name": str(h.get("industry_name") or ""),
                    "mapping_status": str(h.get("mapping_status") or ""),
                    "mapping_note": str(h.get("mapping_note") or ""),
                }
            )
        recon = _read_recon(ddir / "reconciliation.csv")
        exec_sim = _exec_rows(_load_json(ddir / "execution_simulation.json"))
        date = str(meta.get("date") or ddir.name)
        signal_date = str(signal.get("signal_date") or "")
        # 先写 entry_date，再算进出，退出行才能带出买入日
        _attach_forward_entry_dates(
            holdings,
            last_entry,
            signal_date=signal_date,
            date=date,
        )
        day = {
            "date": date,
            "status": str(meta.get("status") or ""),
            "fail_reason": str(meta.get("fail_reason") or ""),
            "record_class": str(meta.get("record_class") or ""),
            "paper": bool(meta.get("paper")),
            "is_signal_day": bool(signal.get("is_signal_day")),
            "signal_date": signal_date,
            "signal_blocked": bool(signal.get("signal_blocked")),
            "factor": str(signal.get("factor") or "EP_TTM"),
            "rebalance_bars": signal.get("rebalance_bars"),
            "holdings": holdings,
            "reconciliation": recon,
            "execution": exec_sim,
        }
        # 相对前一日 holdings 算进出；首日 entered/exited 为空
        _enrich_day(day, days[-1] if days else None)
        days.append(day)

    # 退出行补持有期收益率（买入日→退出观察日）
    _attach_exit_returns(days)

    payload = {
        "package": "EP_Shadow_Forward_Run_v1",
        "kind": "ep_forward_observation",
        "note": "前向观察 / 非净值回测；数据只读自 journal",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "journal_root": str(journal_root),
        "gate": {
            "verdict": gate.get("verdict"),
            "progress": gate.get("progress"),
            "n_forward_trading_days": gate.get("n_forward_trading_days"),
            "forward_target_days": gate.get("forward_target_days"),
            "forward_after_anchor": gate.get("forward_after_anchor"),
            "paper": gate.get("paper"),
            "paper_pass": gate.get("paper_pass"),
            "live_ready": gate.get("live_ready"),
            "waiting": gate.get("waiting") or "",
        },
        "summary": _build_summary(days, gate if isinstance(gate, dict) else {}),
        "n_days": len(days),
        "latest_date": days[-1]["date"] if days else None,
        "days": days,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    """入口：写出 Forward 观察 JSON + Ops 演练 JSON。"""
    args = parse_args()
    payload = export(Path(args.journal_root), Path(args.out))
    print(
        "exported forward",
        payload.get("n_days"),
        "days",
        "latest",
        payload.get("latest_date"),
        "progress",
        (payload.get("gate") or {}).get("progress"),
        "->",
        args.out,
    )
    reh = export_rehearsal(Path(args.ops_root), Path(args.rehearsal_out))
    print(
        "exported rehearsal",
        reh.get("n_days"),
        "days",
        (reh.get("summary") or {}).get("start"),
        "->",
        (reh.get("summary") or {}).get("end"),
        "->",
        args.rehearsal_out,
    )


if __name__ == "__main__":
    main()
