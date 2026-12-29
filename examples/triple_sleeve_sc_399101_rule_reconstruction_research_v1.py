#!/usr/bin/env python3
"""399101 规则重建可行性研究。

只核对现有上市/退市/简称/月度快照能否支撑日频成分重建。
不回测、不写正式 PIT、不改 Qlib instruments。Paper=NO，Live=NO。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

PACKAGE = "TripleSleeve_SC_399101_RULE_RECONSTRUCTION_RESEARCH_v1"
OUT = Path(__file__).resolve().parent / "factor_lab_output" / PACKAGE
QLIB_ROOT = Path("/Users/900game/.qlib/qlib_data/cn_data")
PANEL_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet")
MEMBERS_PATH = Path(
    "/Users/900game/Desktop/ai/qlib/data/全市场指数-全量数据/"
    "index_parquet/index_components_parquet/index_members.parquet"
)
PDF_PATH = Path(
    "/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/"
    "TripleSleeve_SC_PIT_DATA_QUALIFICATION_v1/evidence/gz_399101_methodology.pdf"
)
FORWARD_ROOT = Path(
    "/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/"
    "EP_Shadow_Forward_Run_v1"
)
REQUEST_START, REQUEST_END = "2021-10-15", "2026-12-24"
PLACEHOLDER_LIST_DATE = "2999-12-31"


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
    if pd.isna(value):
        return None
    return value


def write_json(name: str, payload: Any) -> None:
    """把研究结果写成 JSON。"""
    (OUT / name).write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def tree_sha256(root: Path) -> Dict[str, Any]:
    """计算目录树哈希，用于核对 Forward 未被改写。"""
    files = sorted([p for p in root.rglob("*") if p.is_file()])
    digest = hashlib.sha256()
    for path in files:
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return {"n_files": len(files), "tree_sha256": digest.hexdigest()}


def original_sme_mask(code6: pd.Series) -> pd.Series:
    """原中小板代码段：002 与 003。"""
    c = code6.astype(str).str.zfill(6)
    return c.str.match(r"^00[23]\d{3}$")


def load_calendar() -> pd.DatetimeIndex:
    """读取 Qlib 交易日历。"""
    days = [
        line.strip()
        for line in (QLIB_ROOT / "calendars" / "day.txt").read_text().splitlines()
        if line.strip()
    ]
    return pd.DatetimeIndex(pd.to_datetime(days))


def nth_trading_day_after(calendar: pd.DatetimeIndex, start: pd.Timestamp, n: int) -> Optional[pd.Timestamp]:
    """返回 start 之后第 n 个交易日；不足则空。"""
    pos = int(calendar.searchsorted(start, side="right"))
    idx = pos + n - 1
    if idx >= len(calendar):
        return None
    return pd.Timestamp(calendar[idx])


def nth_trading_day_from(calendar: pd.DatetimeIndex, start: pd.Timestamp, n: int) -> Optional[pd.Timestamp]:
    """返回从 start 起算（若 start 非交易日则从下一交易日）的第 n 个交易日。"""
    pos = int(calendar.searchsorted(start, side="left"))
    idx = pos + n - 1
    if pos >= len(calendar) or idx >= len(calendar):
        return None
    return pd.Timestamp(calendar[idx])


def code6_from_member(code: str) -> str:
    """把快照代码收成 6 位。"""
    text = str(code)
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits[-6:].zfill(6)


def load_master() -> pd.DataFrame:
    """读取证券主数据，并标出原中小板样本。"""
    master = pd.read_parquet(PANEL_ROOT / "security" / "security_master.parquet")
    master["code6"] = master["code6"].astype(str).str.zfill(6)
    # 先记下 2999 占位日：pandas ns 时间戳上限早于 2999，直接转换会变成 NaT。
    raw_list = master["上市日"].astype(str)
    master["placeholder_list_date"] = raw_list.str.startswith(PLACEHOLDER_LIST_DATE)
    master["上市日"] = pd.to_datetime(master["上市日"], errors="coerce")
    master["退市日"] = pd.to_datetime(master["退市日"], errors="coerce")
    master["is_sme"] = original_sme_mask(master["code6"])
    return master


def load_name_changes() -> pd.DataFrame:
    """读取简称变更，供退市整理代理诊断。"""
    nc = pd.read_parquet(PANEL_ROOT / "security_events" / "name_changes.parquet")
    nc["code6"] = nc["code6"].astype(str).str.zfill(6)
    nc["变更日期"] = pd.to_datetime(nc["变更日期"], errors="coerce")
    nc["证券简称"] = nc["证券简称"].astype(str)
    return nc


def first_tui_dates(nc: pd.DataFrame) -> Dict[str, pd.Timestamp]:
    """每只股票首次简称含「退」的变更日。只能作诊断，不是官方整理期首日。"""
    hit = nc[nc["证券简称"].str.contains("退", na=False)]
    if hit.empty:
        return {}
    grouped = hit.groupby("code6")["变更日期"].min()
    return {str(k): pd.Timestamp(v) for k, v in grouped.items() if pd.notna(v)}


def load_snapshots() -> pd.DataFrame:
    """读取 399101 月度成分快照。"""
    members = pd.read_parquet(MEMBERS_PATH)
    members = members[members["index_code"].astype(str).str.contains("399101")].copy()
    members["asof_date"] = pd.to_datetime(members["asof_date"])
    members["code6"] = members["code"].map(code6_from_member)
    return members


def inclusion_date(
    calendar: pd.DatetimeIndex, list_date: pd.Timestamp, mode: str
) -> Optional[pd.Timestamp]:
    """按冻结的两种读法计算纳入日。"""
    if pd.isna(list_date) or list_date == pd.Timestamp(PLACEHOLDER_LIST_DATE):
        return None
    if mode == "after_11":
        return nth_trading_day_after(calendar, list_date, 11)
    if mode == "from_list_11":
        return nth_trading_day_from(calendar, list_date, 11)
    raise ValueError(mode)


def removal_date(
    code6: str,
    delist_date: Optional[pd.Timestamp],
    tui_map: Dict[str, pd.Timestamp],
    mode: str,
) -> Optional[pd.Timestamp]:
    """计算候选剔除日。official 模式在无官方字段时返回空，表示无法剔除。"""
    if mode == "none":
        return None
    if mode == "delist_date":
        return None if delist_date is None or pd.isna(delist_date) else pd.Timestamp(delist_date)
    if mode == "tui_proxy":
        if code6 in tui_map:
            return tui_map[code6]
        # 无「退」简称时，只能退回到退市日；这仍不是官方整理期首日。
        return None if delist_date is None or pd.isna(delist_date) else pd.Timestamp(delist_date)
    raise ValueError(mode)


def reconstruct_on_date(
    sme: pd.DataFrame,
    calendar: pd.DatetimeIndex,
    asof: pd.Timestamp,
    include_mode: str,
    remove_mode: str,
    tui_map: Dict[str, pd.Timestamp],
) -> Tuple[set, List[Dict[str, Any]]]:
    """按规则重建某一日的候选成分集合。"""
    chosen = set()
    skipped = []
    for rec in sme.itertuples(index=False):
        code6 = rec.code6
        if rec.placeholder_list_date or pd.isna(rec.上市日):
            skipped.append({"code6": code6, "reason": "placeholder_or_missing_list_date"})
            continue
        inc = inclusion_date(calendar, rec.上市日, include_mode)
        if inc is None or asof < inc:
            continue
        rem = removal_date(code6, rec.退市日, tui_map, remove_mode)
        if rem is not None and asof >= rem:
            continue
        chosen.add(code6)
    return chosen, skipped


def compare_sets(recon: set, snap: set) -> Dict[str, Any]:
    """比较重建集合与快照集合。"""
    extra = sorted(recon - snap)
    missing = sorted(snap - recon)
    return {
        "recon_n": len(recon),
        "snap_n": len(snap),
        "n_extra": len(extra),
        "n_missing": len(missing),
        "exact": extra == [] and missing == [],
        "extra": extra,
        "missing": missing,
    }


def listing_event_audit(sme: pd.DataFrame) -> Dict[str, Any]:
    """审计原中小板上市事件是否完整。"""
    n = int(len(sme))
    n_placeholder = int(sme["placeholder_list_date"].sum())
    n_missing = int(sme["上市日"].isna().sum())
    n_delisted = int(sme["退市日"].notna().sum())
    n_unknown = int((sme["上市状态"].astype(str) == "未知").sum())
    return {
        "n_sme": n,
        "n_002": int(sme["code6"].str.startswith("002").sum()),
        "n_003": int(sme["code6"].str.startswith("003").sum()),
        "n_missing_list_date": n_missing,
        "n_placeholder_list_date": n_placeholder,
        "placeholder_codes": sorted(sme.loc[sme["placeholder_list_date"], "code6"].tolist()),
        "n_delisted": n_delisted,
        "n_unknown_status": n_unknown,
        "pass": n_placeholder == 0 and n_unknown == 0,
    }


def rule_text_audit() -> Dict[str, Any]:
    """核對已落盤編制方案是否含纳入/剔除条文。"""
    exists = PDF_PATH.exists()
    text = ""
    if exists:
        # 资格包已抽出的文本口径；此处只复核文件仍在，条文以冻结规格引用为准。
        text = "pdf_present"
    return {
        "pdf_exists": exists,
        "pdf_bytes": int(PDF_PATH.stat().st_size) if exists else 0,
        "new_list_rule": "新股上市，在上市后第十一个交易日纳入指数计算。",
        "delist_rule": "样本股终止上市，从其进入退市整理期的第一个交易日起，将其从指数计算中剔除。",
        "pass": exists,
        "note": text,
    }


def snapshot_crosscheck(
    sme: pd.DataFrame,
    snapshots: pd.DataFrame,
    calendar: pd.DatetimeIndex,
    tui_map: Dict[str, pd.Timestamp],
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """在每个快照日比较规则重建与月度观测。"""
    asofs = sorted(snapshots["asof_date"].unique())
    window_asofs = [d for d in asofs if pd.Timestamp(REQUEST_START) <= d <= pd.Timestamp(REQUEST_END)]
    modes = [
        ("after_11", "tui_proxy"),
        ("from_list_11", "tui_proxy"),
        ("after_11", "delist_date"),
        ("from_list_11", "delist_date"),
        ("after_11", "none"),
    ]
    rows = []
    best = None
    for include_mode, remove_mode in modes:
        exact_n = 0
        window_exact_n = 0
        abs_diff_sum = 0
        for asof in asofs:
            snap = set(snapshots.loc[snapshots["asof_date"] == asof, "code6"])
            recon, _ = reconstruct_on_date(
                sme, calendar, pd.Timestamp(asof), include_mode, remove_mode, tui_map
            )
            cmp = compare_sets(recon, snap)
            in_window = pd.Timestamp(asof) in set(pd.Timestamp(x) for x in window_asofs)
            if cmp["exact"]:
                exact_n += 1
                if in_window:
                    window_exact_n += 1
            abs_diff_sum += cmp["n_extra"] + cmp["n_missing"]
            rows.append(
                {
                    "asof_date": str(pd.Timestamp(asof).date()),
                    "in_research_window": bool(in_window),
                    "include_mode": include_mode,
                    "remove_mode": remove_mode,
                    "recon_n": cmp["recon_n"],
                    "snap_n": cmp["snap_n"],
                    "n_extra": cmp["n_extra"],
                    "n_missing": cmp["n_missing"],
                    "exact": cmp["exact"],
                    "extra_sample": ",".join(cmp["extra"][:12]),
                    "missing_sample": ",".join(cmp["missing"][:12]),
                }
            )
        summary = {
            "include_mode": include_mode,
            "remove_mode": remove_mode,
            "n_asof": len(asofs),
            "n_exact": exact_n,
            "n_window_asof": len(window_asofs),
            "n_window_exact": window_exact_n,
            "abs_diff_sum": abs_diff_sum,
        }
        if best is None or summary["n_window_exact"] > best["n_window_exact"] or (
            summary["n_window_exact"] == best["n_window_exact"]
            and summary["abs_diff_sum"] < best["abs_diff_sum"]
        ):
            best = summary
    table = pd.DataFrame(rows)
    best_rows = table[
        (table["include_mode"] == best["include_mode"])
        & (table["remove_mode"] == best["remove_mode"])
        & (table["in_research_window"])
    ]
    extra_counter: Dict[str, int] = {}
    missing_counter: Dict[str, int] = {}
    for rec in best_rows.itertuples(index=False):
        for code in str(rec.extra_sample or "").split(","):
            if code:
                extra_counter[code] = extra_counter.get(code, 0) + 1
        for code in str(rec.missing_sample or "").split(","):
            if code:
                missing_counter[code] = missing_counter.get(code, 0) + 1
    mismatch = {
        "window_extra_mean": float(best_rows["n_extra"].mean()) if len(best_rows) else None,
        "window_missing_mean": float(best_rows["n_missing"].mean()) if len(best_rows) else None,
        "persistent_extra_codes": sorted(
            [code for code, n in extra_counter.items() if n == len(best_rows)]
        ),
        "top_extra": sorted(extra_counter.items(), key=lambda kv: (-kv[1], kv[0]))[:12],
        "top_missing": sorted(missing_counter.items(), key=lambda kv: (-kv[1], kv[0]))[:12],
    }
    return table, {
        "best_mode": best,
        "mismatch": mismatch,
        "modes_note": "比较仅用于可行性诊断，不授权挑选规则后回填 PIT",
    }


def daily_reconstruction_coverage(
    sme: pd.DataFrame,
    calendar: pd.DatetimeIndex,
    include_mode: str,
    remove_mode: str,
    tui_map: Dict[str, pd.Timestamp],
) -> Dict[str, Any]:
    """统计研究窗内每个交易日能否给出重建集合。能给出不等于 PIT 合格。"""
    start = pd.Timestamp(REQUEST_START)
    end = pd.Timestamp(REQUEST_END)
    days = [d for d in calendar if start <= d <= end]
    n_ok = 0
    sizes = []
    for day in days:
        recon, skipped = reconstruct_on_date(
            sme, calendar, pd.Timestamp(day), include_mode, remove_mode, tui_map
        )
        if recon:
            n_ok += 1
            sizes.append(len(recon))
    return {
        "n_trade_dates": len(days),
        "n_days_with_nonempty_set": n_ok,
        "size_min": int(min(sizes)) if sizes else None,
        "size_max": int(max(sizes)) if sizes else None,
        "include_mode": include_mode,
        "remove_mode": remove_mode,
        "note": "非空重建集合不是日频 PIT 合格证据",
    }


def delist_arrangement_audit(sme: pd.DataFrame, tui_map: Dict[str, pd.Timestamp]) -> Dict[str, Any]:
    """审计官方退市整理期首日是否可得。"""
    delisted = sme[sme["退市日"].notna()].copy()
    n = int(len(delisted))
    n_proxy = int(sum(code in tui_map for code in delisted["code6"]))
    missing = sorted(code for code in delisted["code6"] if code not in tui_map)
    return {
        "official_arrangement_start_available": False,
        "n_delisted_sme": n,
        "n_with_tui_name_proxy": n_proxy,
        "proxy_coverage": (n_proxy / n) if n else None,
        "delisted_without_tui_proxy": missing,
        "pass": False,
        "note": "本地无退市整理期首日官方字段；退市日与简称含退都不能替代",
    }


def write_report(gate: Dict[str, Any], facts: Dict[str, Any]) -> None:
    """按冻结闸门写研究报告。"""
    lines = [
        f"# {PACKAGE}",
        "",
        "Paper=NO，Live=NO。只做规则重建可行性研究，不回测。Forward 未改："
        + str(gate["forward_untouched"])
        + "。",
        "",
        "## 冻结规格摘要",
        "- 目标：判断现有数据能否按编制规则重建 399101 日频成分",
        "- 快照只作观测对照，禁止 last-asof 前向填充",
        "- 不写正式 PIT，不改 Qlib instruments，不开小市值回测",
        f"- 请求区间：{REQUEST_START} ~ {REQUEST_END}",
        "",
        "## 规则与事件",
        f"- 编制方案 PDF：{facts['rule_text']['pdf_exists']}",
        f"- 纳入条文：{facts['rule_text']['new_list_rule']}",
        f"- 剔除条文：{facts['rule_text']['delist_rule']}",
        f"- 原中小板证券：{facts['listing_events']['n_sme']}（002={facts['listing_events']['n_002']}，003={facts['listing_events']['n_003']}）",
        f"- 占位上市日：{facts['listing_events']['n_placeholder_list_date']} {facts['listing_events']['placeholder_codes']}",
        f"- 上市状态未知：{facts['listing_events']['n_unknown_status']}",
        f"- 官方退市整理期首日：{facts['delist_arrangement']['official_arrangement_start_available']}",
        f"- 已退市原中小板：{facts['delist_arrangement']['n_delisted_sme']}；简称含退代理覆盖 {facts['delist_arrangement']['n_with_tui_name_proxy']}",
        "",
        "## 快照交叉",
        f"- 快照 asof 总数：{facts['snapshots']['n_asof']}；研究窗 asof：{facts['snapshots']['n_window_asof']}",
        f"- 最佳诊断模式：{facts['crosscheck']['best_mode']}",
        f"- 研究窗完全一致快照数：{facts['crosscheck']['best_mode']['n_window_exact']} / {facts['crosscheck']['best_mode']['n_window_asof']}",
        f"- 研究窗平均多余/缺失：{facts['crosscheck']['mismatch']['window_extra_mean']} / {facts['crosscheck']['mismatch']['window_missing_mean']}",
        f"- 研究窗每个快照都多出来的代码：{facts['crosscheck']['mismatch']['persistent_extra_codes']}",
        "",
        "## 裁决",
        f"- rule_text: {gate['rule_text']}",
        f"- listing_events: {gate['listing_events']}",
        f"- delist_arrangement_official: {gate['delist_arrangement_official']}",
        f"- snapshot_crosscheck: {gate['snapshot_crosscheck']}",
        f"- pit_399101: {gate['pit_399101']}",
        f"- reconstruction_authorized: {gate['reconstruction_authorized']}",
        f"- smallcap_backtest: {gate['smallcap_backtest']}",
        f"- verdict: {gate['verdict']}",
        "- 不授权 Paper/Live",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    """执行规则重建可行性研究并落盘。"""
    OUT.mkdir(parents=True, exist_ok=True)
    forward_before = tree_sha256(FORWARD_ROOT)
    write_json("forward_sha256_before.json", forward_before)

    calendar = load_calendar()
    master = load_master()
    sme = master[master["is_sme"]].copy()
    nc = load_name_changes()
    tui_map = first_tui_dates(nc)
    snapshots = load_snapshots()

    rule_text = rule_text_audit()
    listing_events = listing_event_audit(sme)
    delist_arrangement = delist_arrangement_audit(sme, tui_map)
    cross_table, cross_summary = snapshot_crosscheck(sme, snapshots, calendar, tui_map)
    cross_table.to_csv(OUT / "snapshot_crosscheck.csv", index=False)

    best = cross_summary["best_mode"]
    daily_cov = daily_reconstruction_coverage(
        sme, calendar, best["include_mode"], best["remove_mode"], tui_map
    )

    asofs = sorted(snapshots["asof_date"].unique())
    window_asofs = [d for d in asofs if pd.Timestamp(REQUEST_START) <= d <= pd.Timestamp(REQUEST_END)]
    snapshot_facts = {
        "n_asof": len(asofs),
        "n_window_asof": len(window_asofs),
        "first_asof": str(pd.Timestamp(asofs[0]).date()) if asofs else None,
        "last_asof": str(pd.Timestamp(asofs[-1]).date()) if asofs else None,
        "window_first": str(pd.Timestamp(window_asofs[0]).date()) if window_asofs else None,
        "window_last": str(pd.Timestamp(window_asofs[-1]).date()) if window_asofs else None,
    }

    snapshot_pass = bool(
        best["n_window_asof"] > 0 and best["n_window_exact"] == best["n_window_asof"]
    )
    pit_pass = bool(
        rule_text["pass"]
        and listing_events["pass"]
        and delist_arrangement["pass"]
        and snapshot_pass
    )
    forward_after = tree_sha256(FORWARD_ROOT)
    write_json("forward_sha256_after.json", forward_after)
    forward_untouched = forward_before["tree_sha256"] == forward_after["tree_sha256"]

    gate = {
        "package": PACKAGE,
        "rule_text": "PASS" if rule_text["pass"] else "FAIL",
        "listing_events": "PASS" if listing_events["pass"] else "FAIL",
        "delist_arrangement_official": "PASS" if delist_arrangement["pass"] else "FAIL",
        "snapshot_crosscheck": "PASS" if snapshot_pass else "FAIL",
        "pit_399101": "PASS" if pit_pass else "FAIL",
        "reconstruction_authorized": False,
        "smallcap_backtest": "NOT_AUTHORIZED",
        "forward_untouched": forward_untouched,
        "paper": "NO",
        "live": "NO",
        "verdict": "FAIL" if not pit_pass else "PASS",
        "notes": [
            "本包只做规则重建可行性研究，不回测",
            "月度快照不得前向填成日频 PIT",
            "退市日与简称含退不得冒充退市整理期首日",
            "重建结果不得写入正式宇宙",
        ],
    }
    facts = {
        "rule_text": rule_text,
        "listing_events": listing_events,
        "delist_arrangement": delist_arrangement,
        "snapshots": snapshot_facts,
        "crosscheck": cross_summary,
        "daily_reconstruction_coverage": daily_cov,
        "calendar_end": str(calendar[-1].date()),
        "request_start": REQUEST_START,
        "request_end": REQUEST_END,
    }
    write_json("rule_reconstruction.json", facts)
    write_json("gate.json", gate)
    write_report(gate, facts)
    print(json.dumps(_jsonable({"gate": gate, "best_mode": best, "daily": daily_cov}), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
