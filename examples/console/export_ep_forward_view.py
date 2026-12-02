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
import sys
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
    # AI: 控制台「更新」默认先追加新 Forward 日，再重导观察 JSON
    p.add_argument(
        "--append-forward",
        action="store_true",
        help="先调用 ep_shadow_forward_run_v1 追加不可覆盖新日，再导出",
    )
    p.add_argument("--max-new-days", type=int, default=5, help="追加 Forward 时单次最多新日")
    p.add_argument(
        "--forward-after",
        default="2026-11-26",
        help="Forward 锚点（该日之后才计 Forward）",
    )
    return p.parse_args()


def append_forward_observations(journal_root: Path, forward_after: str, max_new_days: int) -> Dict[str, Any]:
    """调用 Forward Runner 仅追加新日快照；不覆盖历史 journal。

    Returns:
        子进程结果摘要（returncode / stdout_tail 等）。
    """
    import subprocess

    examples = FACTOR_LAB.parent  # alphalens/alphalens/examples
    script = examples / "ep_shadow_forward_run_v1.py"
    if not script.is_file():
        raise FileNotFoundError(f"forward runner missing: {script}")
    cmd = [
        sys.executable,
        str(script),
        "--out_dir",
        str(journal_root),
        "--forward_after",
        str(forward_after),
        "--max_new_days",
        str(int(max_new_days)),
    ]
    print("append forward:", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(examples))
    out_tail = "\n".join((proc.stdout or "").splitlines()[-40:])
    err_tail = "\n".join((proc.stderr or "").splitlines()[-20:])
    if out_tail:
        print(out_tail, flush=True)
    if err_tail:
        print(err_tail, flush=True)
    if proc.returncode != 0:
        raise RuntimeError(f"forward append failed rc={proc.returncode}")
    return {
        "returncode": int(proc.returncode),
        "stdout_tail": out_tail,
        "stderr_tail": err_tail,
    }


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


def _is_journal_day_dir(name: str) -> bool:
    """仅 YYYY-MM-DD 日目录（排除 2026-12-01.__bad_... 等隔离目录）。"""
    if len(name) != 10 or name[4] != "-" or name[7] != "-":
        return False
    try:
        datetime.strptime(name, "%Y-%m-%d")
        return True
    except ValueError:
        return False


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
        # 展示持仓优先用实际权重，否则退回目标权重
        w = h.get("actual_weight_100k")
        if not _is_finite(w):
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
    *,
    exit_date: str = "",
) -> Dict[str, List[Dict[str, Any]]]:
    """相对前一日持仓集合差：目标新进 / 目标退出（首日为空）。

    exit_date：卖出参考日（观察日的下一交易日，T+1 Open）。
    """
    prev = _asset_set(prev_holdings)
    cur = _asset_set(cur_holdings)
    entered = [
        {
            "asset": a,
            "name": cur[a].get("name") or "",
            "weight": cur[a].get("weight"),
            "industry_name": cur[a].get("industry_name") or "",
            # 新进：沿用持仓上的 T+1 买入日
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
            # 退出：沿用前日持仓买入日；卖出参考日为 T+1
            "entry_date": str(prev[a].get("entry_date") or ""),
            "exit_date": str(exit_date or ""),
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


def _next_trading_day(day: str) -> Optional[str]:
    """信号日/观察日的下一交易日（T+1 Open 成交参考日）；日历失败返回 None。"""
    if not day:
        return None
    try:
        import pandas as pd
        import qlib
        from qlib.constant import REG_CN
        from qlib.data import D

        qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region=REG_CN)
        sig = pd.Timestamp(day).normalize()
        # future=True：观察窗末端之后仍能解析下一交易日
        cal = D.calendar(start_time=sig, end_time=None, freq="day", future=True)
        if cal is None or len(cal) == 0:
            return None
        for d in cal:
            ts = pd.Timestamp(d).normalize()
            if ts > sig:
                return ts.strftime("%Y-%m-%d")
    except Exception as exc:  # noqa: BLE001 — 控制台导出允许降级
        print(f"warn: next_trading_day({day}) failed ({exc})", flush=True)
    return None


def _attach_forward_entry_dates(
    holdings: List[Dict[str, Any]],
    last_entry: Dict[str, str],
    *,
    signal_date: str,
    date: str,
) -> None:
    """Forward 持仓写入 entry_date：连续持有沿用；新进记 T+1（信号日下一交易日）。"""
    sig = str(signal_date or date or "")
    # 协议 T Close→T+1 Open：买入日用下一交易日，日历失败才退回信号日
    buy = _next_trading_day(sig) if sig else None
    _carry_entry_dates(
        holdings,
        last_entry,
        fallback=str(buy or sig or date or ""),
        csv_entry=False,
    )


def _price_on_or_after(series: "pd.Series", day: str) -> Optional[float]:
    """取 day 当日或之后第一个有效价。"""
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
    """取 day 当日或之前最后一个有效价。"""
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


def _price_on_day(series: "pd.Series", day: str) -> Optional[float]:
    """取 day 当日有效价；无则 None（不跨日外推，供卖出参考日未落地时判空）。"""
    import pandas as pd

    if series is None or series.empty or not day:
        return None
    idx = pd.to_datetime(series.index)
    ser = pd.Series(series.to_numpy(dtype=float), index=idx).sort_index()
    ts = pd.Timestamp(day)
    if ts not in ser.index:
        # 容忍日期归一化后的匹配
        hit = ser.loc[ser.index.normalize() == ts]
        if hit.empty:
            return None
        v = hit.iloc[0]
        return float(v) if pd.notna(v) and float(v) > 0 else None
    v = ser.loc[ts]
    if hasattr(v, "iloc"):
        v = v.iloc[0]
    try:
        fv = float(v)
    except (TypeError, ValueError):
        return None
    return fv if math.isfinite(fv) and fv > 0 else None


def _load_ohlc_by_asset(pairs: List[tuple[str, str, str]]) -> Dict[str, Dict[str, Any]]:
    """按 (asset, entry, asof) 批量拉 $open/$close；失败返回空 dict。"""
    if not pairs:
        return {}
    assets = sorted({a for a, _, _ in pairs})
    start = min(e for _, e, _ in pairs)
    end = max(x for _, _, x in pairs)
    out: Dict[str, Dict[str, Any]] = {}
    try:
        import pandas as pd
        import qlib
        from qlib.constant import REG_CN
        from qlib.data import D

        qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region=REG_CN)
        panel = D.features(assets, ["$open", "$close"], start_time=start, end_time=end)
        if panel is None or getattr(panel, "empty", True):
            return {}
        reset = panel.reset_index()
        cols = list(reset.columns)
        inst_col = "instrument" if "instrument" in cols else cols[0]
        dt_col = "datetime" if "datetime" in cols else ("date" if "date" in cols else cols[1])
        reset[dt_col] = pd.to_datetime(reset[dt_col])
        open_col = "$open" if "$open" in cols else None
        close_col = "$close" if "$close" in cols else None
        for asset, g in reset.groupby(inst_col):
            g = g.set_index(dt_col).sort_index()
            slot: Dict[str, Any] = {}
            if open_col:
                slot["open"] = g[open_col]
            if close_col:
                slot["close"] = g[close_col]
            out[str(asset)] = slot
    except Exception as exc:  # noqa: BLE001 — 控制台导出允许降级
        print(f"warn: period returns OHLC load skipped ({exc})", flush=True)
        return {}
    return out


def _fill_holding_return(
    row: Dict[str, Any],
    ohlc_by: Dict[str, Dict[str, Any]],
    *,
    asset: str,
    entry: str,
    asof: str,
) -> None:
    """持仓收益：close[asof] / open[entry] - 1；asof<entry 或缺价 → ret=None。"""
    if asof and entry and asof < entry:
        row["ret"] = None
        row["entry_px"] = None
        row["exit_px"] = None
        return
    slot = ohlc_by.get(asset) or {}
    open_ser = slot.get("open")
    close_ser = slot.get("close")
    # 入场优先 open，缺则降级 close
    px0 = _price_on_or_after(open_ser, entry) if open_ser is not None else None
    if px0 is None:
        px0 = _price_on_or_after(close_ser, entry) if close_ser is not None else None
    px1 = _price_on_or_before(close_ser, asof) if close_ser is not None else None
    if px0 is not None and px1 is not None and px0 > 0:
        row["ret"] = float(px1 / px0 - 1.0)
        row["entry_px"] = px0
        row["exit_px"] = px1
    else:
        row["ret"] = None
        row["entry_px"] = px0
        row["exit_px"] = px1


def _fill_exit_return(
    row: Dict[str, Any],
    ohlc_by: Dict[str, Dict[str, Any]],
    *,
    asset: str,
    entry: str,
    exit_date: str,
) -> None:
    """退出收益：open[exit] / open[entry] - 1；卖出日无行情则 ret=None。"""
    slot = ohlc_by.get(asset) or {}
    open_ser = slot.get("open")
    close_ser = slot.get("close")
    px0 = _price_on_or_after(open_ser, entry) if open_ser is not None else None
    if px0 is None:
        px0 = _price_on_or_after(close_ser, entry) if close_ser is not None else None
    # 卖出参考日必须当日有价，否则视为尚未成交
    px1 = _price_on_day(open_ser, exit_date) if open_ser is not None else None
    if px1 is None:
        px1 = _price_on_day(close_ser, exit_date) if close_ser is not None else None
    if px0 is not None and px1 is not None and px0 > 0:
        row["ret"] = float(px1 / px0 - 1.0)
        row["entry_px"] = px0
        row["exit_px"] = px1
    else:
        row["ret"] = None
        row["entry_px"] = px0
        row["exit_px"] = px1


def _attach_period_returns(days: List[Dict[str, Any]]) -> None:
    """为退出行与持仓行补持有期收益率（T+1 Open 口径）。"""
    # (kind, row, asset, entry, asof)
    targets: List[tuple[str, Dict[str, Any], str, str, str]] = []
    pairs: List[tuple[str, str, str]] = []
    for day in days:
        observe = str(day.get("date") or "")
        if not observe:
            continue
        for row in day.get("holdings") or []:
            if not isinstance(row, dict):
                continue
            asset = str(row.get("asset") or "")
            entry = str(row.get("entry_date") or "")
            if asset and entry:
                targets.append(("hold", row, asset, entry, observe))
                pairs.append((asset, entry, observe))
        # 展示持仓（含信号日回退的原持仓）也按观察日补收益率
        for row in day.get("display_holdings") or []:
            if not isinstance(row, dict):
                continue
            asset = str(row.get("asset") or "")
            entry = str(row.get("entry_date") or "")
            if asset and entry:
                targets.append(("hold", row, asset, entry, observe))
                pairs.append((asset, entry, observe))
        for row in day.get("exited") or []:
            if not isinstance(row, dict):
                continue
            asset = str(row.get("asset") or "")
            entry = str(row.get("entry_date") or "")
            exit_date = str(row.get("exit_date") or "") or observe
            if asset and entry:
                targets.append(("exit", row, asset, entry, exit_date))
                pairs.append((asset, entry, exit_date))
    if not targets:
        return

    ohlc_by = _load_ohlc_by_asset(pairs)
    for kind, row, asset, entry, asof in targets:
        if kind == "hold":
            _fill_holding_return(row, ohlc_by, asset=asset, entry=entry, asof=asof)
        else:
            _fill_exit_return(row, ohlc_by, asset=asset, entry=entry, exit_date=asof)


def _attach_exit_returns(days: List[Dict[str, Any]]) -> None:
    """兼容旧调用名：退出 + 持仓一并补收益率。"""
    _attach_period_returns(days)


def _lean_book_rows(
    lean_holdings: List[Dict[str, Any]],
    *,
    enrich: Dict[str, Dict[str, Any]],
    names: Dict[str, str],
) -> List[Dict[str, Any]]:
    """把 LEAN 账本持仓行扩成观察页展示行（名称/行业/目标权重来自 enrich）。"""
    out: List[Dict[str, Any]] = []
    for i, lh in enumerate(lean_holdings or [], 1):
        if not isinstance(lh, dict):
            continue
        asset = str(lh.get("asset") or "")
        if not asset:
            continue
        base = enrich.get(asset) or {}
        lots = lh.get("lots")
        aw = lh.get("weight")
        # 账本无手数则跳过（未持有）
        if not (_is_finite(lots) and float(lots) > 0) and not (
            _is_finite(aw) and abs(float(aw)) > 1e-9
        ):
            continue
        out.append(
            {
                "rank": base.get("rank") if base.get("rank") is not None else i,
                "asset": asset,
                "name": str(base.get("name") or names.get(asset, "") or ""),
                "weight": base.get("weight") if _is_finite(base.get("weight")) else aw,
                "actual_lots": lots,
                "actual_weight_100k": aw,
                "ep_raw": base.get("ep_raw"),
                "industry_code": str(base.get("industry_code") or ""),
                "industry_name": str(base.get("industry_name") or ""),
                "mapping_status": str(base.get("mapping_status") or ""),
                "mapping_note": str(base.get("mapping_note") or ""),
                "entry_date": str(lh.get("entry_date") or base.get("entry_date") or ""),
            }
        )
    return out


def _attach_display_holdings(
    days: List[Dict[str, Any]],
    lean_overlay: Dict[str, Any],
    names: Dict[str, str],
) -> None:
    """写入 display_holdings：实际持仓；信号日 LEAN 空仓时回退上一观察日展示持仓。

    - 有账本持仓：以 LEAN book 为准（排除未买入新目标）
    - 信号日/刚平仓日账本为空：回退上一观察日 display_holdings（原持仓仍可见）
    - 行业汇总跟 display_holdings 对齐
    """
    books_100 = ((lean_overlay or {}).get("books") or {}).get("100k") or {}
    for i, day in enumerate(days):
        date = str(day.get("date") or "")
        enrich = {
            str(h.get("asset") or ""): h
            for h in (day.get("holdings") or [])
            if isinstance(h, dict) and h.get("asset")
        }
        b100 = books_100.get(date) or {}
        display = _lean_book_rows(b100.get("holdings") or [], enrich=enrich, names=names)
        source = "lean_book" if display else "empty"

        # 信号日或存在目标退出且当日账本空：回退上一观察日实际持仓
        need_fallback = (not display) and (
            bool(day.get("is_signal_day")) or bool(day.get("exited"))
        )
        if need_fallback and i > 0:
            prev = days[i - 1]
            prev_disp = prev.get("display_holdings")
            if not prev_disp:
                prev_enrich = {
                    str(h.get("asset") or ""): h
                    for h in (prev.get("holdings") or [])
                    if isinstance(h, dict) and h.get("asset")
                }
                prev_book = books_100.get(str(prev.get("date") or "")) or {}
                prev_disp = _lean_book_rows(
                    prev_book.get("holdings") or [],
                    enrich=prev_enrich,
                    names=names,
                )
            if prev_disp:
                display = [dict(h) for h in prev_disp]
                source = "prev_book_fallback"

        day["display_holdings"] = display
        day["display_holdings_source"] = source
        day["n_display_hold"] = len(display)
        # 行业汇总跟展示持仓同一集合
        day["industry_summary"] = _industry_summary(display)


def _warn_signal_date_regression(days: List[Dict[str, Any]]) -> None:
    """若某日 signal_date 早于前一日，打印回退告警（避免 silent 继承旧信号）。"""
    prev_sig = ""
    for day in days:
        sig = str(day.get("signal_date") or "")
        date = str(day.get("date") or "")
        if prev_sig and sig and sig < prev_sig:
            print(
                f"warn: signal_date regression on {date}: {sig} < prev {prev_sig}",
                flush=True,
            )
        if sig:
            prev_sig = sig


def _attach_actual_weight_100k(
    holdings: List[Dict[str, Any]],
    execution: List[Dict[str, Any]],
    *,
    capital: float = 100000.0,
) -> None:
    """用 100k 档 execution 的 filled×open / capital 写 actual_weight_100k。"""
    by_asset: Dict[str, float] = {}
    for e in execution or []:
        if not isinstance(e, dict):
            continue
        cap = e.get("capital")
        if not _is_finite(cap) or abs(float(cap) - capital) > 1e-6:
            continue
        asset = str(e.get("asset") or "")
        lots = e.get("filled_lots")
        px = e.get("raw_exec_price")
        if not asset or not _is_finite(lots) or not _is_finite(px) or capital <= 0:
            continue
        by_asset[asset] = float(lots) * float(px) / capital
    for h in holdings or []:
        asset = str(h.get("asset") or "")
        h["actual_weight_100k"] = float(by_asset.get(asset, 0.0))


def _enrich_day(day: Dict[str, Any], prev: Optional[Dict[str, Any]]) -> None:
    """就地补日级汇总字段（util/drift/进出/行业/实际权重）。"""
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
    # 100k 实际权重（目标权重仍在 holdings.weight）
    _attach_actual_weight_100k(holdings, execution, capital=100000.0)
    # 首个观察日无前日，进出留空，避免把全仓误标为「新进」
    if prev is None:
        day["entered"] = []
        day["exited"] = []
    else:
        observe = str(day.get("date") or "")
        exit_ref = _next_trading_day(observe) if observe else None
        turn = _turnover(
            prev.get("holdings") or [],
            holdings,
            exit_date=str(exit_ref or observe or ""),
        )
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

    # 演练：退出行 + 持仓行补持有期收益率（买入日→观察日）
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
    """扫描 journal 日目录并写出控制台 JSON。不写 journal。

    执行/实际权重/util 优先合并 lean_compat overlay（失败则保留 journal 估算）。
    """
    if not journal_root.is_dir():
        raise FileNotFoundError(f"journal root missing: {journal_root}")

    # 先跑 LEAN 同语义 overlay（只写 lean_run/，不碰 journal/gate）
    lean_overlay: Dict[str, Any] = {"ok": False}
    try:
        from ep_forward_lean_overlay import merge_lean_into_days, run_forward_lean_overlay

        lean_overlay = run_forward_lean_overlay(journal_root)
        print(
            "lean overlay",
            "ok=" + str(lean_overlay.get("ok")),
            "events",
            len(lean_overlay.get("events") or []),
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001 — 观察导出允许降级到 journal 执行
        print(f"warn: lean overlay skipped ({exc})", flush=True)
        lean_overlay = {"ok": False, "error": str(exc)}

    gate = _load_json(journal_root / "forward_gate.json") or {}
    names = _load_name_map()
    journal_dir = journal_root / "forward_journal"
    # 只收 YYYY-MM-DD，避免隔离坏快照目录进入观察序列
    day_dirs = sorted(
        [
            p
            for p in (journal_dir.iterdir() if journal_dir.is_dir() else [])
            if p.is_dir() and _is_journal_day_dir(p.name)
        ]
    )
    days: List[Dict[str, Any]] = []
    # 跨日 last_entry：仅新进赋 T+1 买入日，避免空字段导致再平衡齐跳
    last_entry: Dict[str, str] = {}
    for ddir in day_dirs:
        meta = _load_json(ddir / "meta.json") or {}
        # 与 Runner list_existing 对齐：只收 FORWARD_OBSERVATION
        if str(meta.get("record_class") or "") not in ("", "FORWARD_OBSERVATION"):
            continue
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

    # lean_compat 覆盖执行 / 实际权重 / util（失败则保留 journal）
    if lean_overlay.get("ok"):
        merge_lean_into_days(days, lean_overlay)

    # 展示持仓：实际账本；信号日空仓回退上一日（在补收益率之前写入）
    _attach_display_holdings(days, lean_overlay if lean_overlay.get("ok") else {}, names)

    # 退出行 + 持仓/展示持仓补持有期收益率（买入日→观察日）
    _attach_exit_returns(days)
    _warn_signal_date_regression(days)

    engine = "lean_compat_offline_v1" if lean_overlay.get("ok") else "journal_buy_intent"
    payload = {
        "package": "EP_Shadow_Forward_Run_v1",
        "kind": "ep_forward_observation",
        "note": (
            "前向观察 / 非净值回测；买入日=T+1 Open；进出为目标预告；"
            f"执行层={engine}；只读 journal"
        ),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "journal_root": str(journal_root),
        "execution_engine": engine,
        "lean_run_dir": lean_overlay.get("lean_run_dir") or str(journal_root / "lean_run"),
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
    """入口：可选追加 Forward 新日，再写出观察 JSON + Ops 演练 JSON。"""
    args = parse_args()
    journal_root = Path(args.journal_root)
    if args.append_forward:
        # AI: 追加只写新日目录；既有 YYYY-MM-DD 快照保持不可覆盖
        append_forward_observations(
            journal_root,
            forward_after=str(args.forward_after),
            max_new_days=int(args.max_new_days),
        )
    payload = export(journal_root, Path(args.out))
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
