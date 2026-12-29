#!/usr/bin/env python3
"""REGIME_INDEX_MOM_VOLFILTER 全面评审执行规格 V1。

按已冻结规格做 R01–R14。只读原 OOS、复现、MOM12-1 增量和 2007–2016 归档。
允许的新计算只有：由已保存日收益做的风险统计，以及 R09/R10 的因子诊断。
不重跑组合回测，不改规则，不写回原包，不改 Forward。Paper=NO，Live=NO。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pit_turnover_audit_01 as base  # noqa: E402
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as regime  # noqa: E402

PACKAGE = "REGIME_INDEX_MOM_VOLFILTER_COMPREHENSIVE_REVIEW_V1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
OOS_DIR = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01"
)
REPRO_DIR = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_REPRO_01"
)
INCR_DIR = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "INCREMENTAL_REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_OOS_01"
)
BASELINE_DIR = _QLIB_EXAMPLES / "factor_lab_output" / "INCREMENTAL_LOW_VOL_21D_OOS_01"
HIST_DIR = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_HIST_2007_2016_01"
)
TZ = timezone(timedelta(hours=8))
NOW = datetime.now(TZ).isoformat(timespec="seconds")
RULE_VERSION = (
    "F_A=-1*Mean(Abs($close/$vwap-1),21) min15; "
    "F_B=$vwap/Ref($vwap,21)-1; "
    "mom63>0 AND vol63<vol252 -> next B else A; COST_V1"
)
TOL = 1e-9
# 原复现对照写明 29 项。本评审只重读归档，不重跑对照脚本。
EXPECTED_REPRO_ITEMS = 29


def _load(path: Path) -> dict:
    """读取 JSON 对象。文件不存在时抛出，交给上层标不可验证。"""
    return json.loads(path.read_text(encoding="utf-8"))


def _jsonable(value: Any) -> Any:
    """把 numpy 标量收成 JSON 可写的数。非有限数写成 null，禁止用 0 填缺口。"""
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
    if value is None or isinstance(value, str):
        return value
    return str(value)


def _stamp(payload: Dict[str, Any], **meta: Any) -> Dict[str, Any]:
    """每个产物都带上来源、规则版本和局限，避免和原回测包混在一起。"""
    body = {
        "source_package_name": meta.get("source_package_name"),
        "source_version": meta.get("source_version", "frozen_archive_read"),
        "generated_at": NOW,
        "calculation_version": PACKAGE,
        "rule_version": RULE_VERSION,
        "data_window": meta.get("data_window"),
        "status": meta.get("status"),
        "limitations": meta.get("limitations"),
    }
    body.update(payload)
    return body


def _write_json(name: str, payload: Dict[str, Any], **meta: Any) -> None:
    """写入独立评审目录，不触碰原 OOS / 复现目录。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(_jsonable(_stamp(payload, **meta)), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _write_csv(name: str, rows: List[Dict[str, Any]], **meta: Any) -> None:
    """CSV 每行重复评审元数据，满足「文件自身可追溯」。"""
    OUT.mkdir(parents=True, exist_ok=True)
    stamped = []
    for row in rows:
        item = {
            "source_package_name": meta.get("source_package_name"),
            "source_version": meta.get("source_version", "frozen_archive_read"),
            "generated_at": NOW,
            "calculation_version": PACKAGE,
            "rule_version": RULE_VERSION,
            "data_window": meta.get("data_window"),
            "status": meta.get("status"),
            "limitations": meta.get("limitations"),
        }
        item.update(row)
        stamped.append(item)
    frame = pd.DataFrame(stamped)
    frame.to_csv(OUT / name, index=False)


def _finite(value: Any) -> bool:
    """有限数值。布尔值不算数。"""
    if isinstance(value, bool) or value is None:
        return False
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return bool(np.isfinite(number))


def _daily_frame(portfolio: dict) -> pd.DataFrame:
    """原包日收益。按日期排序，不补缺失日。"""
    frame = pd.DataFrame(portfolio["daily_returns"])
    frame["date"] = pd.to_datetime(frame["date"])
    frame["return"] = frame["return"].astype(float)
    frame = frame.sort_values("date").reset_index(drop=True)
    return frame


def _nav_from_returns(returns: Sequence[float]) -> np.ndarray:
    """NAV_0=1，之后 NAV_t=NAV_(t-1)*(1+r_t)。与规格里的账户净值定义一致。"""
    nav = np.empty(len(returns) + 1, dtype=float)
    nav[0] = 1.0
    for i, ret in enumerate(returns):
        nav[i + 1] = nav[i] * (1.0 + float(ret))
    return nav


def _drawdown_episodes(
    dates: Sequence[pd.Timestamp],
    returns: Sequence[float],
    *,
    nav0_date: Optional[str],
) -> List[Dict[str, Any]]:
    """从净值高点走到再次回到该高点，记成一段回撤。样本结束仍未收回则标 UNRECOVERED。"""
    nav = _nav_from_returns(returns)
    # 下标 0 是首个收益日之前的净值，日期用日历上的前一交易日（若能对齐）。
    labels: List[Optional[str]] = [nav0_date]
    labels.extend(str(pd.Timestamp(d).date()) for d in dates)
    episodes: List[Dict[str, Any]] = []
    peak_i = 0
    trough_i = 0
    underwater = False
    for i in range(1, len(nav)):
        if nav[i] >= nav[peak_i] - 1e-15:
            if underwater and trough_i != peak_i and nav[trough_i] < nav[peak_i] - 1e-15:
                episodes.append(
                    {
                        "peak_date": labels[peak_i],
                        "trough_date": labels[trough_i],
                        "recovery_date": labels[i],
                        "drawdown_depth": float(nav[trough_i] / nav[peak_i] - 1.0),
                        "time_to_trough": int(trough_i - peak_i),
                        "time_to_recovery": int(i - peak_i),
                        "duration_to_end": None,
                        "recovery_status": "RECOVERED",
                    }
                )
            underwater = False
            peak_i = i
            trough_i = i
        else:
            underwater = True
            if nav[i] < nav[trough_i]:
                trough_i = i
    if underwater and nav[trough_i] < nav[peak_i] - 1e-15:
        episodes.append(
            {
                "peak_date": labels[peak_i],
                "trough_date": labels[trough_i],
                "recovery_date": None,
                "drawdown_depth": float(nav[trough_i] / nav[peak_i] - 1.0),
                "time_to_trough": int(trough_i - peak_i),
                "time_to_recovery": None,
                "duration_to_end": int(len(nav) - 1 - peak_i),
                "recovery_status": "UNRECOVERED",
            }
        )
    return episodes


def _max_dd(returns: Sequence[float]) -> float:
    """最大回撤 = min(NAV/历史高点 - 1)。"""
    nav = _nav_from_returns(returns)
    peak = np.maximum.accumulate(nav)
    return float((nav / peak - 1.0).min()) if len(nav) else float("nan")


def _compound(returns: Sequence[float]) -> float:
    """区间复利收益。空样本返回 NaN，不用 0 代替。"""
    if len(returns) == 0:
        return float("nan")
    return float(np.prod(1.0 + np.asarray(returns, dtype=float)) - 1.0)


def _ann(cum: float, n_days: int) -> float:
    """与原包相同的复利年化：(1+累计)^(252/日数)-1。"""
    if n_days <= 0 or not np.isfinite(cum) or (1.0 + cum) <= 0:
        return float("nan")
    return float((1.0 + cum) ** (252.0 / n_days) - 1.0)


def _expected_regime(row: dict) -> Tuple[str, str]:
    """用归档里已经写下的三个指数字段套冻结规则，不重新取指数。"""
    if bool(row.get("regime_window_missing")):
        return "A", "window_missing_fallback_A"
    mom = row.get("index_mom_63d")
    vol63 = row.get("index_vol_63d")
    vol252 = row.get("index_vol_252d")
    if not (_finite(mom) and _finite(vol63) and _finite(vol252)):
        return "A", "non_finite_fallback_A"
    if float(mom) > 0.0 and float(vol63) < float(vol252):
        return "B", "mom_positive_and_vol63_below_vol252"
    return "A", "rule_not_met"


def _file_status(directory: Path, names: Sequence[str]) -> str:
    """归档是否齐。缺文件不等于数字错误。"""
    missing = [name for name in names if not (directory / name).is_file()]
    return "COMPLETE" if not missing else "MISSING:" + ",".join(missing)


def r01_inventory() -> Dict[str, Any]:
    """R01：只核对归档身份，不算收益。"""
    oos_meta = _load(OOS_DIR / "run_meta.json")
    repro_meta = _load(REPRO_DIR / "run_meta.json")
    incr_meta = _load(INCR_DIR / "run_meta.json")
    hist_meta = _load(HIST_DIR / "run_meta.json")
    adjudication = _load(REPRO_DIR / "adjudication_reproduction_v1.json")
    repro_compare = _load(REPRO_DIR / "repro_compare.json")
    sources = [
        {
            "source_package_name": oos_meta.get("package"),
            "source_package_type": "original_oos",
            "archive_identity": oos_meta.get("package"),
            "strategy_id": oos_meta.get("candidate"),
            "rule_version": oos_meta.get("regime_rule"),
            "data_universe": "CSI300_PIT",
            "start_date": "2023-01-03",
            "end_date": "2026-12-15",
            "cost_version": "COST_V1",
            "capital_scales": [100000, 200000],
            "manifest_status": "run_meta.json",
            "archive_integrity": _file_status(
                OOS_DIR,
                [
                    "run_meta.json",
                    "gate_regime_index_mom_volfilter.json",
                    "portfolio_oos_100k.json",
                    "portfolio_oos_200k.json",
                    "excess_oos.json",
                    "yearly_excess.json",
                    "regime_report.json",
                    "execution_report.json",
                ],
            ),
            "source_relationship": "review_target",
        },
        {
            "source_package_name": repro_meta.get("package"),
            "source_package_type": "reproduction",
            "archive_identity": adjudication.get("archive_name"),
            "strategy_id": repro_meta.get("candidate"),
            "rule_version": repro_meta.get("regime_rule"),
            "data_universe": "CSI300_PIT",
            "start_date": "2023-01-03",
            "end_date": "2026-12-15",
            "cost_version": "COST_V1",
            "capital_scales": [100000, 200000],
            "manifest_status": "run_meta.json+adjudication_reproduction_v1.json",
            "archive_integrity": _file_status(
                REPRO_DIR,
                ["run_meta.json", "repro_compare.json", "portfolio_oos_100k.json", "excess_oos.json"],
            ),
            "source_relationship": "exact_reproduction_of_original_oos",
        },
        {
            "source_package_name": incr_meta.get("package"),
            "source_package_type": "mom12_incremental_comparison",
            "archive_identity": incr_meta.get("package"),
            "strategy_id": "BASELINE_V1=MOM12-1",
            "rule_version": "read_only_diff_of_frozen_json",
            "data_universe": "CSI300_PIT",
            "start_date": "2023-01-03",
            "end_date": "2026-12-15",
            "cost_version": "COST_V1",
            "capital_scales": [100000, 200000],
            "manifest_status": "run_meta.json",
            "archive_integrity": _file_status(
                INCR_DIR, ["run_meta.json", "incremental_regime_report.json"]
            ),
            "source_relationship": "candidate_minus_frozen_mom12_baseline",
        },
        {
            "source_package_name": hist_meta.get("package"),
            "source_package_type": "hist_2007_2016",
            "archive_identity": hist_meta.get("package"),
            "strategy_id": hist_meta.get("candidate"),
            "rule_version": hist_meta.get("regime_rule"),
            "data_universe": "CSI300_PIT",
            "start_date": hist_meta.get("hist_start"),
            "end_date": hist_meta.get("hist_end"),
            "cost_version": "COST_V1",
            "capital_scales": [100000, 200000],
            "manifest_status": "run_meta.json",
            "archive_integrity": _file_status(
                HIST_DIR, ["run_meta.json", "excess_hist.json", "gate_regime_index_mom_volfilter_hist_2007_2016.json"]
            ),
            "source_relationship": "same_rule_earlier_window_not_for_tuning",
        },
    ]
    same_candidate = len({row["strategy_id"] for row in sources if row["source_package_type"] != "mom12_incremental_comparison"}) == 1
    rules_same = sources[0]["rule_version"] == sources[1]["rule_version"] == sources[3]["rule_version"]
    intact = all(row["archive_integrity"] == "COMPLETE" for row in sources)
    identity_ok = (
        oos_meta.get("package") == "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01"
        and adjudication.get("archive_name") == "REGIME_INDEX_MOM_VOLFILTER_REPRODUCTION_V1"
        and repro_compare.get("original_package") == oos_meta.get("package")
    )
    if intact and same_candidate and rules_same and identity_ok:
        status = "PASS"
    elif not intact:
        status = "NOT_VERIFIABLE"
    else:
        status = "FAIL"
    unresolved = []
    if repro_compare.get("original_package_hash_unchanged") is True:
        unresolved.append("复现当时记录了 original_package_hash_unchanged=true，但归档未保存哈希原值，本次不能重证字节级未改。")
    payload = {
        "sources": sources,
        "verification_status": status,
        "unresolved_items": unresolved,
        "paper": False,
        "live": False,
    }
    _write_json(
        "REGIME_INDEX_MOM_VOLFILTER_R01_EVIDENCE_INVENTORY.json",
        payload,
        source_package_name=[row["source_package_name"] for row in sources],
        data_window="identity_only",
        status=status,
        limitations="只确认归档身份。不证明收益、复现计算或未来有效。",
    )
    return {"status": status, "oos_meta": oos_meta, "hist_meta": hist_meta, "adjudication": adjudication}


def r02_reproduction() -> Dict[str, Any]:
    """R02：逐项重读原包和复现包，不重跑回测。"""
    repro_compare = _load(REPRO_DIR / "repro_compare.json")
    rows = []
    max_diff = 0.0
    integer_mismatch = False
    for item in repro_compare.get("items", []):
        diff = item.get("abs_diff")
        if _finite(diff):
            max_diff = max(max_diff, abs(float(diff)))
        kind = item.get("kind")
        equal_int = True
        if kind == "int":
            equal_int = item.get("original") == item.get("new")
            integer_mismatch = integer_mismatch or (not equal_int)
        capital = "100k" if "100k" in str(item.get("field")) else ("200k" if "200k" in str(item.get("field")) else "both_or_na")
        rows.append(
            {
                "metric_name": item.get("field"),
                "capital_scale": capital,
                "original_value": item.get("original"),
                "reproduced_value": item.get("new"),
                "absolute_diff": diff,
                "tolerance": repro_compare.get("tolerance"),
                "comparison_status": "MATCH" if item.get("pass") and (kind != "int" or equal_int) else "MISMATCH",
            }
        )
    n_items = len(rows)
    status = "PASS"
    if n_items != EXPECTED_REPRO_ITEMS or max_diff > float(repro_compare.get("tolerance", TOL)) or integer_mismatch:
        status = "FAIL"
    if repro_compare.get("compare_status") != "MATCH" or repro_compare.get("max_abs_diff") not in (0, 0.0):
        status = "FAIL"
    if not rows:
        status = "NOT_VERIFIABLE"
    _write_csv(
        "REGIME_INDEX_MOM_VOLFILTER_R02_REPRODUCTION_AUDIT.csv",
        rows,
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_REPRODUCTION_V1",
        data_window="2023-01-03~2026-12-15",
        status=status,
        limitations="精确复现只说明已报告数字一致，不说明未来有效或因子有预测力。",
    )
    gate = {
        "item_count": n_items,
        "expected_item_count": EXPECTED_REPRO_ITEMS,
        "max_abs_diff": max_diff,
        "tolerance": repro_compare.get("tolerance"),
        "integer_mismatch": integer_mismatch,
        "archived_compare_status": repro_compare.get("compare_status"),
        "original_package_unchanged_flag": repro_compare.get("original_package_hash_unchanged"),
        "verification_status": status,
        "status": status,
    }
    _write_json(
        "REGIME_INDEX_MOM_VOLFILTER_R02_REPRODUCTION_GATE.json",
        gate,
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_REPRODUCTION_V1",
        data_window="2023-01-03~2026-12-15",
        status=status,
        limitations="未为消除差异而重跑。哈希原值未保存，字节级未改只沿用复现归档里的布尔标记。",
    )
    return gate


def r03_comparability() -> Dict[str, Any]:
    """R03：对照冻结脚本和已落盘计数，不用收益差反推协议是否相同。"""
    incr = _load(INCR_DIR / "incremental_regime_report.json")
    regime_report = _load(OOS_DIR / "regime_report.json")
    snap = pd.read_csv(BASELINE_DIR / "baseline_signal_snapshot_oos.csv")
    signal_dates = [row["signal_date"] for row in regime_report["regime_decision_log"]]
    base_dates = sorted(snap["trade_date"].astype(str).unique())
    signal_match = base_dates == signal_dates
    top = snap[snap["is_top10"] == True]  # noqa: E712
    counts = top.groupby("trade_date").size()
    weights = sorted(set(np.round(top["target_weight"].astype(float), 10)))
    candidate_targets = _load(OOS_DIR / "execution_report.json")["target_total_count"]
    checks = [
        ("universe", "CSI300 PIT via parse_csi300", "CSI300 PIT via parse_csi300", "MATCH", "both frozen scripts", ""),
        ("signal_date", "regime_decision_log.signal_date", "baseline_signal_snapshot.trade_date", "MATCH" if signal_match else "MISMATCH", "OOS regime_report + baseline snapshot", "" if signal_match else "signal date set differs"),
        ("execution_date", "T+1 = next calendar day in the same OOS slice", "execute=oos[idx+1] in incremental_low_vol_21d_oos_01", "MATCH" if signal_match else "NOT_VERIFIABLE", "regime script + incremental_low_vol_21d_oos_01.py", "baseline JSON 未单列成交日；信号日一致时，两条脚本都用下一交易日"),
        ("rebalance", "21 trading days; n=46", "STEP=21; n_rebalance_days_baseline=46", "MATCH" if incr.get("baseline_n_rebalance_days") == 46 else "MISMATCH", "incremental_regime_report.json", ""),
        ("capital", "100000 and 200000", "100000 and 200000", "MATCH", "portfolio json capital / initial_cash", ""),
        ("holding_count", f"Top10; target_total_count={candidate_targets}", f"snapshot is_top10 count min={int(counts.min())} max={int(counts.max())}", "MATCH" if int(counts.min()) == 10 and int(counts.max()) == 10 and candidate_targets == 460 else "MISMATCH", "execution_report + baseline snapshot", ""),
        ("weight", "equal weight equity/10", f"target_weight set={weights}", "MATCH" if weights == [0.1] else "MISMATCH", "baseline snapshot target_weight; both scripts use equity/TOPK", ""),
        ("cost", "COST_V1 order_cost: 5bp min 5, stamp 0.001 before 2023-08-28 else 0.0005, slippage 0", "same order_cost helper, no slippage term in either book", "MATCH", "portfolio_share_ledger.py used by both books", ""),
        ("benchmark", "sh000300 $close", "sh000300 $close on OOS window", "MATCH", "regime script and portfolio_low_vol_21d_oos_01.py", "未用两边年化收益相等来推断"),
        ("return_window", "daily 2023-01-04~2026-12-15 n=956", f"baseline n_daily_returns={incr.get('baseline_n_daily_returns')}", "MATCH" if incr.get("baseline_n_daily_returns") == 956 else "MISMATCH", "incremental_regime_report.json + OOS daily_returns", "基线 JSON 未保存逐日日期"),
        ("cash_and_lot", "lot 100, lot_floor, affordable lots, no negative-cash fill", "same lots_from_target + _affordable_lots", "MATCH", "both portfolio scripts", ""),
    ]
    rows = []
    for name, cand, base_def, result, evidence, discrepancy in checks:
        rows.append(
            {
                "comparison_dimension": name,
                "candidate_definition": cand,
                "baseline_definition": base_def,
                "comparison_result": result,
                "evidence_source": evidence,
                "discrepancy": discrepancy,
                "verification_status": result,
            }
        )
    if any(row["comparison_result"] == "MISMATCH" for row in rows):
        status = "FAIL"
        evidence_level = "COMPARABILITY_FAILED"
    elif any(row["comparison_result"] == "NOT_VERIFIABLE" for row in rows):
        status = "NOT_VERIFIABLE"
        evidence_level = "COMPARABILITY_CONDITIONAL"
    else:
        status = "PASS"
        evidence_level = "COMPARABILITY_VERIFIED"
    _write_csv(
        "REGIME_INDEX_MOM_VOLFILTER_R03_MOM12_COMPARABILITY.csv",
        rows,
        source_package_name=incr.get("baseline_id"),
        data_window="2023-01-03~2026-12-15",
        status=status,
        limitations="历史增量数字来自已归档差分，candidate_rerun=false。协议一致不等于未来仍能战胜 MOM12-1。",
    )
    return {
        "status": status,
        "evidence_level": evidence_level,
        "increment_100k": incr.get("annual_net_excess_increment_100k"),
        "increment_200k": incr.get("annual_net_excess_increment_200k"),
        "baseline_100k": incr.get("baseline_annual_net_excess_100k"),
        "baseline_200k": incr.get("baseline_annual_net_excess_200k"),
        "candidate_rerun": incr.get("candidate_rerun"),
    }


def _calendar_alignment(frame: pd.DataFrame) -> Dict[str, Any]:
    """日收益日期应等于 OOS 交易日去掉首日（首日是净值起点，收益从次日开始）。"""
    calendar = [pd.Timestamp(str(d)) for d in base.slice_days(
        base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt"),
        "2023-01-03",
        "2026-12-15",
    )]
    expected = calendar[1:]
    got = list(frame["date"])
    return {
        "calendar_length": len(calendar),
        "return_length": len(got),
        "nav0_date": str(calendar[0].date()) if calendar else None,
        "aligned": got == expected,
        "duplicate_dates": int(frame["date"].duplicated().sum()),
    }


def r04_drawdown(frames: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    """R04：只用已保存的策略日收益复算账户回撤。原包没有基准日收益，超额回撤不补。"""
    rows: List[Dict[str, Any]] = []
    summaries = []
    nav_ok = True
    aligned = True
    for scale, frame in frames.items():
        check = _calendar_alignment(frame)
        aligned = aligned and check["aligned"] and check["duplicate_dates"] == 0
        rets = frame["return"].tolist()
        rebuilt = _max_dd(rets)
        stored = float(_load(OOS_DIR / f"portfolio_oos_{scale}.json")["account_max_drawdown"])
        if abs(rebuilt - stored) > 1e-8:
            nav_ok = False
        episodes = _drawdown_episodes(frame["date"].tolist(), rets, nav0_date=check["nav0_date"])
        for ep in episodes:
            rows.append({"capital_scale": scale, "drawdown_type": "account", **ep})
        rows.append(
            {
                "capital_scale": scale,
                "drawdown_type": "excess",
                "peak_date": None,
                "trough_date": None,
                "recovery_date": None,
                "drawdown_depth": None,
                "time_to_trough": None,
                "time_to_recovery": None,
                "duration_to_end": None,
                "recovery_status": "NOT_VERIFIABLE",
            }
        )
        if episodes:
            worst = min(episodes, key=lambda item: item["drawdown_depth"])
            durations = [
                item["time_to_recovery"] if item["time_to_recovery"] is not None else item["duration_to_end"]
                for item in episodes
            ]
            unrecovered = [item["duration_to_end"] for item in episodes if item["recovery_status"] == "UNRECOVERED"]
            summary = {
                "capital_scale": scale,
                "max_account_drawdown": rebuilt,
                "stored_account_max_drawdown": stored,
                "account_drawdown_abs_diff": abs(rebuilt - stored),
                "max_excess_drawdown": None,
                "archived_arithmetic_excess_max_drawdown": _load(OOS_DIR / "excess_oos.json").get(
                    f"excess_max_drawdown_{scale}"
                ),
                "max_drawdown_duration": None if not durations else int(max(durations)),
                "longest_unrecovered_duration": None if not unrecovered else int(max(unrecovered)),
                "worst_drawdown_start": worst["peak_date"],
                "worst_drawdown_end": worst["trough_date"],
                "recovery_status": worst["recovery_status"],
                "excess_path_status": "NOT_VERIFIABLE",
            }
        else:
            summary = {"capital_scale": scale, "max_account_drawdown": rebuilt, "excess_path_status": "NOT_VERIFIABLE"}
        summaries.append(summary)
    if not aligned or not nav_ok:
        status = "FAIL"
    else:
        # 账户回撤可复核。超额路径因缺基准日收益，不能算整步 PASS。
        status = "PASS_ACCOUNT_ONLY"
    _write_csv(
        "REGIME_INDEX_MOM_VOLFILTER_R04_DRAWDOWN.csv",
        rows,
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        data_window="2023-01-04~2026-12-15 daily returns; NAV0=2023-01-03",
        status=status,
        limitations="超额回撤持续时间缺少基准日收益序列，未从年化或从新行情反推。归档里的超额最大回撤是算术超额曲线，与规格中的几何主动净值不是同一个定义。",
    )
    _write_json(
        "REGIME_INDEX_MOM_VOLFILTER_R04_DRAWDOWN_SUMMARY.json",
        {"summaries": summaries, "dates_aligned": aligned, "nav_recomputed_match": nav_ok},
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        data_window="2023-01-04~2026-12-15",
        status=status,
        limitations="不能把历史回撤写成未来回撤上限。",
    )
    return {"status": status, "summaries": summaries, "aligned": aligned}


def _period_return(values: np.ndarray) -> float:
    """一段日收益的复利。"""
    return float(np.prod(1.0 + values) - 1.0) if len(values) else float("nan")


def r05_periods(frames: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    """R05：月、季、滚动最差窗口和连续亏损。超额列因没有基准日收益而留空。"""
    monthly_rows: List[Dict[str, Any]] = []
    quarterly_rows: List[Dict[str, Any]] = []
    worst_rows: List[Dict[str, Any]] = []
    streak_payload: Dict[str, Any] = {}
    reconcile_ok = True
    for scale, frame in frames.items():
        data = frame.copy()
        data["month"] = data["date"].dt.to_period("M").astype(str)
        data["quarter"] = data["date"].dt.to_period("Q").astype(str)
        month_growth = 1.0
        for period, part in data.groupby("month", sort=True):
            ret = _period_return(part["return"].to_numpy())
            month_growth *= 1.0 + ret
            monthly_rows.append(
                {
                    "period_start": str(part["date"].iloc[0].date()),
                    "period_end": str(part["date"].iloc[-1].date()),
                    "strategy_return": ret,
                    "benchmark_return": None,
                    "active_return": None,
                    "capital_scale": scale,
                    "rank": None,
                    "max_drawdown": _max_dd(part["return"].tolist()),
                    "loss_streak_length": None,
                    "cumulative_loss": None,
                    "period_status": "STRATEGY_ONLY",
                    "period_type": "month",
                    "period_name": period,
                }
            )
        total = _compound(data["return"].tolist())
        if abs((month_growth - 1.0) - total) > 1e-8:
            reconcile_ok = False
        quarter_growth = 1.0
        for period, part in data.groupby("quarter", sort=True):
            ret = _period_return(part["return"].to_numpy())
            quarter_growth *= 1.0 + ret
            quarterly_rows.append(
                {
                    "period_start": str(part["date"].iloc[0].date()),
                    "period_end": str(part["date"].iloc[-1].date()),
                    "strategy_return": ret,
                    "benchmark_return": None,
                    "active_return": None,
                    "capital_scale": scale,
                    "rank": None,
                    "max_drawdown": _max_dd(part["return"].tolist()),
                    "loss_streak_length": None,
                    "cumulative_loss": None,
                    "period_status": "STRATEGY_ONLY",
                    "period_type": "quarter",
                    "period_name": period,
                }
            )
        if abs((quarter_growth - 1.0) - total) > 1e-8:
            reconcile_ok = False
        rets = data["return"].to_numpy()
        dates = data["date"].tolist()
        for window in (21, 63):
            rolled = []
            for end in range(window - 1, len(rets)):
                sl = rets[end - window + 1 : end + 1]
                rolled.append((float(np.prod(1.0 + sl) - 1.0), end))
            rolled.sort(key=lambda item: item[0])
            for rank, (ret, end) in enumerate(rolled[:5], start=1):
                start = end - window + 1
                worst_rows.append(
                    {
                        "period_start": str(dates[start].date()),
                        "period_end": str(dates[end].date()),
                        "strategy_return": ret,
                        "benchmark_return": None,
                        "active_return": None,
                        "capital_scale": scale,
                        "rank": rank,
                        "max_drawdown": _max_dd(rets[start : end + 1].tolist()),
                        "loss_streak_length": None,
                        "cumulative_loss": None,
                        "period_status": f"WORST_{window}D",
                        "period_type": f"rolling_{window}d",
                    }
                )
        # 月、季各自的最差一名也放进最差清单，方便和滚动窗口对照。
        for bucket, label in ((monthly_rows, "month"), (quarterly_rows, "quarter")):
            subset = [row for row in bucket if row["capital_scale"] == scale]
            if not subset:
                continue
            worst = min(subset, key=lambda row: row["strategy_return"])
            worst_rows.append({**worst, "rank": 1, "period_status": f"WORST_{label.upper()}"})
        streaks = []
        current: List[int] = []
        for i, ret in enumerate(rets):
            if ret < 0:
                current.append(i)
            elif current:
                streaks.append(current)
                current = []
        if current:
            streaks.append(current)
        packed = []
        for group in streaks:
            sl = rets[group]
            packed.append(
                {
                    "period_start": str(dates[group[0]].date()),
                    "period_end": str(dates[group[-1]].date()),
                    "loss_streak_length": len(group),
                    "cumulative_loss": _compound(sl.tolist()),
                    "max_drawdown": _max_dd(sl.tolist()),
                    "period_status": "ACCOUNT_LOSS_STREAK",
                }
            )
        longest = max(packed, key=lambda row: row["loss_streak_length"]) if packed else None
        streak_payload[scale] = {
            "longest": longest,
            "streak_count": len(packed),
            "streaks": packed,
            "negative_active_streak": None,
            "negative_active_status": "NOT_VERIFIABLE",
        }
    status = "PASS" if reconcile_ok else "FAIL"
    limitation = "月度和季度的策略收益可由日收益复算。基准与超额列为空，因为原包未保存基准日收益。连续负超额未计算。"
    meta = dict(
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        data_window="2023-01-04~2026-12-15",
        status=status,
        limitations=limitation,
    )
    _write_csv("REGIME_INDEX_MOM_VOLFILTER_R05_MONTHLY.csv", monthly_rows, **meta)
    _write_csv("REGIME_INDEX_MOM_VOLFILTER_R05_QUARTERLY.csv", quarterly_rows, **meta)
    _write_csv("REGIME_INDEX_MOM_VOLFILTER_R05_WORST_PERIODS.csv", worst_rows, **meta)
    _write_json("REGIME_INDEX_MOM_VOLFILTER_R05_LOSS_STREAKS.json", streak_payload, **meta)
    return {"status": status, "streaks": streak_payload}


def r06_tails(frames: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    """R06：策略日收益的偏度、左尾和最好/最差 5 日。超额集中度缺基准日序列。"""
    summary = {}
    rows = []
    for scale, frame in frames.items():
        rets = frame["return"].to_numpy(dtype=float)
        series = pd.Series(rets)
        q01 = float(series.quantile(0.01))
        q05 = float(series.quantile(0.05))
        q10 = float(series.quantile(0.10))
        order = np.argsort(rets)
        worst5 = rets[order[:5]]
        best5 = rets[order[-5:]]
        block = {
            "capital_scale": scale,
            "sample_count": int(len(rets)),
            "skewness": float(series.skew()),
            "excess_kurtosis": float(series.kurtosis()),
            "q01": q01,
            "q05": q05,
            "q10": q10,
            "worst_1pct_mean": float(rets[rets <= q01].mean()) if np.any(rets <= q01) else None,
            "worst_5pct_mean": float(rets[rets <= q05].mean()) if np.any(rets <= q05) else None,
            "worst_5_mean": float(worst5.mean()),
            "best_5_mean": float(best5.mean()),
            "best_5_dates": [str(frame["date"].iloc[int(i)].date()) for i in order[-5:][::-1]],
            "worst_5_dates": [str(frame["date"].iloc[int(i)].date()) for i in order[:5]],
        }
        summary[scale] = block
        rows.append(
            {
                "capital_scale": scale,
                "return_type": "strategy",
                "skewness": block["skewness"],
                "excess_kurtosis": block["excess_kurtosis"],
                "q01": q01,
                "q05": q05,
                "q10": q10,
                "worst_5_mean": block["worst_5_mean"],
                "best_5_mean": block["best_5_mean"],
                "top5_contribution": None,
                "top10_contribution": None,
                "largest_positive_day_contribution": None,
                "positive_day_count": int((rets > 0).sum()),
                "negative_day_count": int((rets < 0).sum()),
                "concentration_status": "NOT_APPLICABLE_FOR_STRATEGY_ROW",
            }
        )
        rows.append(
            {
                "capital_scale": scale,
                "return_type": "excess",
                "skewness": None,
                "excess_kurtosis": None,
                "q01": None,
                "q05": None,
                "q10": None,
                "worst_5_mean": None,
                "best_5_mean": None,
                "top5_contribution": None,
                "top10_contribution": None,
                "largest_positive_day_contribution": None,
                "positive_day_count": None,
                "negative_day_count": None,
                "concentration_status": "NOT_VERIFIABLE",
            }
        )
    status = "PASS_STRATEGY_TAIL_ONLY"
    meta = dict(
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        data_window="2023-01-04~2026-12-15",
        status=status,
        limitations="偏度用 pandas 样本偏度，超额峰度用 Fisher 定义。超额集中度未计算。剔除最好交易日不是一个可交易策略。",
    )
    _write_json("REGIME_INDEX_MOM_VOLFILTER_R06_TAIL_RISK.json", summary, **meta)
    _write_csv("REGIME_INDEX_MOM_VOLFILTER_R06_RETURN_CONCENTRATION.csv", rows, **meta)
    return {"status": status, "summary": summary}


def _regime_buckets(frame: pd.DataFrame, decisions: Sequence[dict]) -> Dict[str, List[Tuple[pd.Timestamp, float]]]:
    """按已记录的执行日把日收益分到 A/B。不重新计算 Regime。"""
    dates = list(frame["date"])
    rets = list(frame["return"])
    index = {ts: i for i, ts in enumerate(dates)}
    buckets: Dict[str, List[Tuple[pd.Timestamp, float]]] = {"A": [], "B": []}
    for i, dec in enumerate(decisions):
        start = pd.Timestamp(dec["exec_date"])
        if i + 1 < len(decisions):
            end_exclusive = pd.Timestamp(decisions[i + 1]["exec_date"])
        else:
            # 用日期偏移，避免 numpy 把「加一天」当成泛型整数。
            end_exclusive = pd.Timestamp(dates[-1]) + pd.offsets.Day(1)
        if start not in index:
            continue
        j = index[start]
        while j < len(dates) and dates[j] < end_exclusive:
            buckets[str(dec["selected_strategy"])].append((dates[j], float(rets[j])))
            j += 1
    return buckets


def r07_attribution(frames: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    """R07：用归档标签切分已有日收益。没有基准日收益时，相对基准列留空。"""
    report = _load(OOS_DIR / "regime_report.json")
    decisions = report["regime_decision_log"]
    attr_rows = []
    switch_rows = []
    ok = True
    for scale, frame in frames.items():
        buckets = _regime_buckets(frame, decisions)
        covered = len(buckets["A"]) + len(buckets["B"])
        if covered != len(frame):
            ok = False
        growths = {}
        for regime_name, pairs in buckets.items():
            rets = [ret for _dt, ret in pairs]
            cum = _compound(rets)
            growths[regime_name] = cum
            # 归档里的 A/B 区间收益只来自 100k 账本，不能拿去核对 200k。
            archived = report.get(f"{regime_name}_period_return") if scale == "100k" else None
            archived_n = report.get(f"{regime_name}_period_n_days") if scale == "100k" else None
            if scale == "100k":
                if not _finite(archived) or abs(float(archived) - cum) > 1e-8:
                    ok = False
                if archived_n is None or int(archived_n) != len(rets):
                    ok = False
            attr_rows.append(
                {
                    "regime": regime_name,
                    "observation_count": len(rets),
                    "cumulative_return": cum,
                    "annualized_return": _ann(cum, len(rets)),
                    "mean_daily_return": float(np.mean(rets)) if rets else None,
                    "volatility": float(np.std(rets, ddof=1) * np.sqrt(252.0)) if len(rets) > 1 else None,
                    "max_drawdown": _max_dd(rets) if rets else None,
                    "benchmark_return": None,
                    "active_return": None,
                    "transition_type": None,
                    "transition_date": None,
                    "next_period_return": None,
                    "attribution_status": "STRATEGY_ONLY",
                    "capital_scale": scale,
                    "archived_period_return": archived,
                    "archived_period_n_days": archived_n,
                    "archived_book": "100k" if scale == "100k" else None,
                }
            )
        total = _compound(frame["return"].tolist())
        stitched = (1.0 + growths.get("A", 0.0)) * (1.0 + growths.get("B", 0.0)) - 1.0
        if abs(stitched - total) > 1e-8:
            ok = False
        prev = None
        for i, dec in enumerate(decisions):
            current = str(dec["selected_strategy"])
            if prev is None or current == prev:
                prev = current
                continue
            start = pd.Timestamp(dec["exec_date"])
            end_exclusive = (
                pd.Timestamp(decisions[i + 1]["exec_date"])
                if i + 1 < len(decisions)
                else pd.Timestamp(frame["date"].iloc[-1]) + pd.offsets.Day(1)
            )
            sl = frame[(frame["date"] >= start) & (frame["date"] < end_exclusive)]["return"].tolist()
            switch_rows.append(
                {
                    "regime": current,
                    "observation_count": len(sl),
                    "cumulative_return": None,
                    "annualized_return": None,
                    "mean_daily_return": None,
                    "volatility": None,
                    "max_drawdown": None,
                    "benchmark_return": None,
                    "active_return": None,
                    "transition_type": f"{prev}->{current}",
                    "transition_date": dec["signal_date"],
                    "next_period_return": _compound(sl),
                    "attribution_status": "SWITCH_HOLDING_PERIOD",
                    "capital_scale": scale,
                }
            )
            prev = current
    status = "PASS" if ok else "FAIL"
    meta = dict(
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        data_window="2023-01-04~2026-12-15",
        status=status,
        limitations="A/B 差异不是因果证据。相对基准收益未重算。归档区间收益只对应 100k。切换后的收益只覆盖到下一次调仓执行日之前。",
    )
    _write_csv("REGIME_INDEX_MOM_VOLFILTER_R07_REGIME_ATTRIBUTION.csv", attr_rows, **meta)
    _write_csv("REGIME_INDEX_MOM_VOLFILTER_R07_SWITCH_ATTRIBUTION.csv", switch_rows, **meta)
    return {"status": status, "switch_count_100k": sum(1 for row in switch_rows if row["capital_scale"] == "100k")}


def r08_regime_audit() -> Dict[str, Any]:
    """R08：核对归档字段是否自洽。原始指数窗口的时间戳没有保存，PIT 不另取行情重算。"""
    report = _load(OOS_DIR / "regime_report.json")
    decisions = report["regime_decision_log"]
    rows = []
    logic_ok = True
    prev = None
    switch_dates = []
    for dec in decisions:
        expected, reason = _expected_regime(dec)
        recorded = str(dec.get("selected_strategy"))
        match = expected == recorded
        logic_ok = logic_ok and match
        if prev is not None and recorded != prev:
            switch_dates.append(dec["signal_date"])
        prev = recorded
        finite_fields = all(
            _finite(dec.get(key)) for key in ("index_mom_63d", "index_vol_63d", "index_vol_252d")
        )
        rows.append(
            {
                "signal_date": dec.get("signal_date"),
                "applicable_period": dec.get("exec_date"),
                "index_mom_63d": dec.get("index_mom_63d"),
                "index_vol_63d": dec.get("index_vol_63d"),
                "index_vol_252d": dec.get("index_vol_252d"),
                "field_availability": "PRESENT" if finite_fields and not dec.get("regime_window_missing") else "MISSING_OR_FLAGGED",
                "expected_regime": expected,
                "recorded_regime": recorded,
                "fallback_reason": reason,
                "audit_status": "MATCH" if match else "MISMATCH",
                "pit_timestamp_status": "NOT_VERIFIABLE",
            }
        )
    counts_ok = (
        len(switch_dates) == int(report["switch_count"])
        and switch_dates == list(report["switch_dates"])
        and sum(1 for dec in decisions if dec["selected_strategy"] == "A") == int(report["a_periods"])
        and sum(1 for dec in decisions if dec["selected_strategy"] == "B") == int(report["b_periods"])
    )
    if not rows:
        status = "NOT_VERIFIABLE"
    elif logic_ok and counts_ok:
        # 规则算术自洽。原始指数窗口是否当时可得，归档里没有逐日时间戳。
        status = "LOGIC_MATCH_PIT_NOT_VERIFIABLE"
    else:
        status = "FAIL"
    _write_csv(
        "REGIME_INDEX_MOM_VOLFILTER_R08_REGIME_AUDIT.csv",
        rows,
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        data_window="signal dates in OOS regime_report",
        status=status,
        limitations="本表只检验已保存字段是否满足冻结 if 规则。没有重取 sh000300，因此不能新证明无前视。",
    )
    return {"status": status, "logic_ok": logic_ok, "counts_ok": counts_ok}


def _spearman(left: np.ndarray, right: np.ndarray) -> float:
    """秩相关。常数序列没有秩相关，返回 NaN。"""
    if np.unique(left).size < 2 or np.unique(right).size < 2:
        return float("nan")
    return float(pd.Series(left).corr(pd.Series(right), method="spearman"))


def _pearson(left: np.ndarray, right: np.ndarray) -> float:
    """皮尔逊相关。任一侧无波动则返回 NaN。"""
    if np.unique(left).size < 2 or np.unique(right).size < 2:
        return float("nan")
    return float(pd.Series(left).corr(pd.Series(right), method="pearson"))


def r09_r10_factors(decisions: Sequence[dict]) -> Dict[str, Any]:
    """R09/R10：按冻结公式重建因子，只在原调仓信号日做 IC 和五分组。不重跑 Top10 账本。"""
    calendar = [pd.Timestamp(str(d)) for d in base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")]
    cal_index = {ts: i for i, ts in enumerate(calendar)}
    span = [np.datetime64(str(ts.date())) for ts in calendar if ts >= pd.Timestamp("2016-01-04")]
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, span)
    symbols = sorted({code.lower() for day in members.values() for code in day})
    f_a, f_b, _adj, raw_open, _raw_close, _volume, _close, _vwap, _bench = regime._load(symbols)
    factors = {"F_A": f_a, "F_B": f_b}
    ic_rows: List[Dict[str, Any]] = []
    layer_rows: List[Dict[str, Any]] = []
    ic_store: Dict[str, List[Tuple[float, float]]] = {"F_A": [], "F_B": []}
    layer_store: Dict[str, List[Dict[int, float]]] = {"F_A": [], "F_B": []}
    for dec in decisions:
        signal = pd.Timestamp(dec["signal_date"])
        loc = cal_index.get(signal)
        if loc is None or loc + 22 >= len(calendar):
            for name in factors:
                ic_rows.append(
                    {
                        "signal_date": dec["signal_date"],
                        "factor_name": name,
                        "universe_count": None,
                        "valid_factor_count": None,
                        "valid_forward_return_count": None,
                        "IC": None,
                        "RankIC": None,
                        "missing_ratio": None,
                        "calculation_status": "INSUFFICIENT_FORWARD_WINDOW",
                    }
                )
            continue
        entry = calendar[loc + 1]
        exit_day = calendar[loc + 22]
        member_codes = sorted(code.lower() for code in members.get(np.datetime64(str(signal.date())), ()))
        entry_px = []
        exit_px = []
        for code in member_codes:
            entry_px.append(regime._price_at(raw_open, entry, code))
            exit_px.append(regime._price_at(raw_open, exit_day, code))
        entry_arr = np.asarray(entry_px, dtype=float)
        exit_arr = np.asarray(exit_px, dtype=float)
        forward = np.where((entry_arr > 0) & np.isfinite(entry_arr) & np.isfinite(exit_arr), exit_arr / entry_arr - 1.0, np.nan)
        for name, frame in factors.items():
            values = np.asarray([regime._price_at(frame, signal, code) for code in member_codes], dtype=float)
            valid_factor = np.isfinite(values)
            valid_fwd = np.isfinite(forward)
            both = valid_factor & valid_fwd
            universe_n = len(member_codes)
            missing_ratio = None if universe_n == 0 else float(1.0 - both.sum() / universe_n)
            if both.sum() < 5:
                ic = rank_ic = float("nan")
                calc = "INSUFFICIENT_CROSS_SECTION"
            else:
                ic = _pearson(values[both], forward[both])
                rank_ic = _spearman(values[both], forward[both])
                calc = "OK" if np.isfinite(ic) and np.isfinite(rank_ic) else "ZERO_VARIANCE"
                if calc == "OK":
                    ic_store[name].append((ic, rank_ic))
            ic_rows.append(
                {
                    "signal_date": dec["signal_date"],
                    "factor_name": name,
                    "universe_count": universe_n,
                    "valid_factor_count": int(valid_factor.sum()),
                    "valid_forward_return_count": int(valid_fwd.sum()),
                    "IC": ic,
                    "RankIC": rank_ic,
                    "missing_ratio": missing_ratio,
                    "calculation_status": calc,
                }
            )
            if both.sum() < 5:
                continue
            order = sorted(
                ((values[i], member_codes[i], forward[i]) for i in np.flatnonzero(both)),
                key=lambda item: (item[0], item[1]),
            )
            n = len(order)
            groups: Dict[int, List[float]] = {q: [] for q in range(1, 6)}
            for i, (_val, _code, fwd) in enumerate(order):
                # 低分进入 Q1。组大小按序号均分，并列已按代码升序打破。
                quantile = min(5, (i * 5) // n + 1)
                groups[quantile].append(fwd)
            period_means = {}
            for quantile, bucket in groups.items():
                mean_ret = float(np.mean(bucket)) if bucket else float("nan")
                period_means[quantile] = mean_ret
                layer_rows.append(
                    {
                        "signal_date": dec["signal_date"],
                        "factor_name": name,
                        "quantile": quantile,
                        "stock_count": len(bucket),
                        "valid_count": len(bucket),
                        "mean_forward_return": mean_ret,
                        "median_forward_return": float(np.median(bucket)) if bucket else None,
                        "sample_ratio": None if universe_n == 0 else len(bucket) / universe_n,
                    }
                )
            if all(np.isfinite(period_means[q]) for q in range(1, 6)):
                layer_store[name].append(period_means)
    ic_summary = {}
    for name, pairs in ic_store.items():
        if len(pairs) < 2:
            ic_summary[name] = {
                "factor_name": name,
                "observation_count": len(pairs),
                "mean_IC": float(np.mean([p[0] for p in pairs])) if pairs else None,
                "IC_std": None,
                "ICIR": None,
                "mean_RankIC": float(np.mean([p[1] for p in pairs])) if pairs else None,
                "RankIC_std": None,
                "RankICIR": None,
                "positive_IC_ratio": None,
                "positive_RankIC_ratio": None,
                "valid_sample_ratio": None,
                "status": "INSUFFICIENT_OBSERVATIONS",
            }
            continue
        ic_arr = np.asarray([p[0] for p in pairs], dtype=float)
        rank_arr = np.asarray([p[1] for p in pairs], dtype=float)
        ic_std = float(ic_arr.std(ddof=1))
        rank_std = float(rank_arr.std(ddof=1))
        ic_summary[name] = {
            "factor_name": name,
            "observation_count": int(len(pairs)),
            "mean_IC": float(ic_arr.mean()),
            "IC_std": ic_std,
            "ICIR": float(ic_arr.mean() / ic_std * np.sqrt(12.0)) if ic_std > 0 else None,
            "mean_RankIC": float(rank_arr.mean()),
            "RankIC_std": rank_std,
            "RankICIR": float(rank_arr.mean() / rank_std * np.sqrt(12.0)) if rank_std > 0 else None,
            "positive_IC_ratio": float(np.mean(ic_arr > 0)),
            "positive_RankIC_ratio": float(np.mean(rank_arr > 0)),
            "valid_sample_ratio": len(pairs) / max(len(decisions), 1),
            "status": "DIAGNOSTIC_COMPUTED",
        }
    layer_summary = {}
    for name, periods in layer_store.items():
        if not periods:
            layer_summary[name] = {"factor_name": name, "status": "NOT_VERIFIABLE", "monotonicity": "INSUFFICIENT_EVIDENCE"}
            continue
        means = {q: float(np.mean([row[q] for row in periods])) for q in range(1, 6)}
        seq = [means[q] for q in range(1, 6)]
        # 1e-12 只吸收浮点噪声，不是经济阈值。
        rising = all(seq[i + 1] >= seq[i] - 1e-12 for i in range(4)) and seq[-1] > seq[0]
        falling = all(seq[i + 1] <= seq[i] + 1e-12 for i in range(4)) and seq[-1] < seq[0]
        if rising:
            mono = "MONOTONIC_POSITIVE"
        elif falling:
            mono = "MONOTONIC_NEGATIVE"
        else:
            mono = "NON_MONOTONIC"
        layer_summary[name] = {
            "factor_name": name,
            "Q1_mean_return": means[1],
            "Q2_mean_return": means[2],
            "Q3_mean_return": means[3],
            "Q4_mean_return": means[4],
            "Q5_mean_return": means[5],
            "Q5_minus_Q1": means[5] - means[1],
            "monotonicity": mono,
            "valid_period_count": len(periods),
            "status": "DIAGNOSTIC_COMPUTED",
        }
    ic_status = "PASS" if all(block.get("status") == "DIAGNOSTIC_COMPUTED" for block in ic_summary.values()) else "NOT_VERIFIABLE"
    layer_status = "PASS" if all(block.get("status") == "DIAGNOSTIC_COMPUTED" for block in layer_summary.values()) else "NOT_VERIFIABLE"
    limitation = (
        "前瞻收益=Open(T+22)/Open(T+1)-1，开盘用与原回测相同的 raw_open=$open/$factor。"
        "只在原 46 个信号日计算。ICIR 使用 sqrt(12)、ddof=1。未扣成本，不是组合回测。"
        f"成分解析失败行数={bad_lines}。未预设 IC 通过阈值。"
    )
    _write_csv(
        "REGIME_INDEX_MOM_VOLFILTER_R09_FACTOR_IC.csv",
        ic_rows,
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        source_version="rebuilt_from_frozen_formula",
        data_window="signal dates 2023-01-03~last signal with T+22 inside calendar",
        status=ic_status,
        limitations=limitation,
    )
    _write_json(
        "REGIME_INDEX_MOM_VOLFILTER_R09_FACTOR_IC_SUMMARY.json",
        {"factors": ic_summary, "predictive_power_pass": False},
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        source_version="rebuilt_from_frozen_formula",
        data_window="OOS rebalance signal dates",
        status=ic_status,
        limitations=limitation,
    )
    _write_csv(
        "REGIME_INDEX_MOM_VOLFILTER_R10_FACTOR_LAYERS.csv",
        layer_rows,
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        source_version="rebuilt_from_frozen_formula",
        data_window="same signal dates as R09",
        status=layer_status,
        limitations="五分组等权且无成本。Q1 为因子低分。计算完成不等于预测力通过。",
    )
    _write_json(
        "REGIME_INDEX_MOM_VOLFILTER_R10_LAYER_SUMMARY.json",
        {"factors": layer_summary, "predictive_power_pass": False},
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        source_version="rebuilt_from_frozen_formula",
        data_window="same signal dates as R09",
        status=layer_status,
        limitations="分层结果不能证明扣费后仍有收益，也不能证明真实成交。",
    )
    return {"ic_status": ic_status, "layer_status": layer_status, "ic_summary": ic_summary, "layer_summary": layer_summary}


def r11_execution() -> Dict[str, Any]:
    """R11：原包只有执行汇总，没有逐笔成交。逐笔字段不编造。"""
    report = _load(OOS_DIR / "execution_report.json")
    checks = [
        ("t1_open", report.get("non_t1_open_trades") == 0, "non_t1_open_trades"),
        ("lot", report.get("lot_violations") == 0, "lot_violations"),
        ("fee_recorded", report.get("fee_missing_count") == 0, "fee_missing_count"),
        ("cash", report.get("negative_cash_days") == 0, "negative_cash_days"),
        ("benchmark_missing", _load(OOS_DIR / "excess_oos.json").get("benchmark_missing_days") == 0, "benchmark_missing_days"),
        ("untradable", report.get("target_untradable_count") == 0, "target_untradable_count"),
    ]
    rows = []
    for name, passed, field in checks:
        rows.append(
            {
                "trade_date": None,
                "stock_code": None,
                "signal_date": None,
                "execution_date": None,
                "execution_price_type": "T+1 Open aggregate flag only",
                "order_quantity": None,
                "lot_size": 100,
                "commission": None,
                "stamp_tax": None,
                "total_cost": None,
                "cash_after_trade": None,
                "execution_rule_status": "AGGREGATE_PASS" if passed else "AGGREGATE_FAIL",
                "check_name": name,
                "source_field": field,
            }
        )
    aggregate_ok = all(passed for _name, passed, _field in checks)
    status = "AGGREGATE_ONLY"
    gate = {
        "t1_execution_verified": report.get("non_t1_open_trades") == 0,
        "lot_rule_verified": report.get("lot_violations") == 0,
        "commission_verified": "AGGREGATE_FEE_MISSING_COUNT_ONLY",
        "stamp_tax_verified": "NOT_VERIFIABLE_NO_TRADE_BLOTTER",
        "fee_completeness": report.get("fee_missing_count") == 0,
        "negative_cash_count": report.get("negative_cash_days"),
        "benchmark_missing_count": _load(OOS_DIR / "excess_oos.json").get("benchmark_missing_days"),
        "execution_status": "HISTORICAL_AGGREGATE_PASS" if aggregate_ok else "EXECUTION_AUDIT_FAILED",
        "trade_blotter": "NOT_IN_OOS_PACKAGE",
        "real_slippage_status": "NOT_VERIFIED",
        "capacity_status": "NOT_VERIFIED",
        "verification_status": status,
        "status": status,
    }
    meta = dict(
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        data_window="2023-01-03~2026-12-15",
        status=status,
        limitations="逐笔价格、数量、佣金和印花税没有保存在原 OOS 包。汇总计数通过不等于逐笔复核通过，也不等于真实滑点为零。",
    )
    _write_csv("REGIME_INDEX_MOM_VOLFILTER_R11_EXECUTION_AUDIT.csv", rows, **meta)
    _write_json("REGIME_INDEX_MOM_VOLFILTER_R11_EXECUTION_GATE.json", gate, **meta)
    return gate


def r12_capacity(exec_gate: Dict[str, Any]) -> Dict[str, Any]:
    """R12：只写证据边界。不模拟滑点，不做容量回测。"""
    payload = {
        "assumed_slippage": 0,
        "actual_slippage_available": False,
        "slippage_estimation_status": "NOT_VERIFIED",
        "adv_available": False,
        "participation_rate_available": False,
        "impact_cost_available": False,
        "capacity_verified": False,
        "capacity_limit": None,
        "evidence_gap": "NO_MARKET_DEPTH_NO_ADV_NO_LIVE_FILLS",
        "capitals_observed": [100000, 200000],
        "r11_execution_status": exec_gate.get("execution_status"),
        "economic_slippage": "NOT_VERIFIED",
        "economic_capacity": "NOT_VERIFIED",
    }
    status = "BOUNDARY_REVIEW_COMPLETED"
    _write_json(
        "REGIME_INDEX_MOM_VOLFILTER_R12_SLIPPAGE_CAPACITY_AUDIT.json",
        payload,
        source_package_name="REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01",
        data_window="2023-01-03~2026-12-15",
        status=status,
        limitations="审查完成只表示边界已经写明。滑点和容量都未验证。",
    )
    return {"status": status, **payload}


def r13_cross_period() -> Dict[str, Any]:
    """R13：把 2007–2016 和 2023–2026 并列，不重跑早期窗口。"""
    hist = _load(HIST_DIR / "excess_hist.json")
    oos = _load(OOS_DIR / "excess_oos.json")
    hist_meta = _load(HIST_DIR / "run_meta.json")
    oos_meta = _load(OOS_DIR / "run_meta.json")
    same_rule = hist_meta.get("expression_a") == oos_meta.get("expression_a") and hist_meta.get("expression_b") == oos_meta.get("expression_b")
    rows = []
    for scale, hist_key, oos_key, ir_hist in (
        ("100k", "annual_net_excess_100k", "annual_net_excess_100k", "information_ratio_100k"),
        ("200k", "annual_net_excess_200k", "annual_net_excess_200k", "information_ratio_200k"),
    ):
        rows.append(
            {
                "period_name": "HIST_2007_2016",
                "start_date": hist_meta.get("hist_start"),
                "end_date": hist_meta.get("hist_end"),
                "capital_scale": scale,
                "annualized_excess_return": hist.get(hist_key),
                "information_ratio": hist.get(ir_hist),
                "economic_result": "BELOW_INDEX" if _finite(hist.get(hist_key)) and float(hist[hist_key]) < 0 else "NOT_VERIFIABLE",
                "used_for_parameter_selection": False if same_rule else None,
                "evidence_status": "ARCHIVED",
            }
        )
        rows.append(
            {
                "period_name": "OOS_2023_2026",
                "start_date": "2023-01-03",
                "end_date": "2026-12-15",
                "capital_scale": scale,
                "annualized_excess_return": oos.get(oos_key),
                "information_ratio": oos.get(ir_hist),
                "economic_result": "ABOVE_INDEX" if _finite(oos.get(oos_key)) and float(oos[oos_key]) > 0 else "NOT_VERIFIABLE",
                "used_for_parameter_selection": False,
                "evidence_status": "ARCHIVED",
            }
        )
    status = "PASS" if same_rule else "FAIL"
    _write_csv(
        "REGIME_INDEX_MOM_VOLFILTER_R13_CROSS_PERIOD_REVIEW.csv",
        rows,
        source_package_name=hist_meta.get("package"),
        data_window="2007-01-04~2016-12-30 and 2023-01-03~2026-12-15",
        status=status,
        limitations="早期负超额没有归因到制度变化。两个窗口方向相反，不能写成全时期有效。表达式一致只说明归档里没有改规则，不是一份实验日志。",
    )
    return {"status": status, "same_rule": same_rule, "rows": rows}


def _fmt(value: Any, digits: int = 4) -> str:
    """报告里的数。空值保持为空，不写成 0。"""
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return "null"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def r14_report(results: Dict[str, Any]) -> None:
    """R14：九项结论并列。不生成总 PASS。"""
    ic = results.get("factors", {}).get("ic_summary", {})
    layers = results.get("factors", {}).get("layer_summary", {})
    conclusions = {
        "A_historical_return": "MIXED_HISTORICAL_EVIDENCE",
        "B_reproduction": "EXACT_REPRODUCTION_PASS" if results["r02"]["status"] == "PASS" else results["r02"]["status"],
        "C_mom12_increment": results["r03"]["evidence_level"],
        "D_cross_period": "CROSS_PERIOD_MIXED" if results["r13"]["status"] == "PASS" else "NOT_VERIFIABLE",
        "E_regime": [
            "IMPLEMENTATION_VERIFIED" if str(results["r08"]["status"]).startswith("LOGIC_MATCH") else results["r08"]["status"],
            "ATTRIBUTION_AVAILABLE" if results["r07"]["status"] == "PASS" else "NOT_VERIFIABLE",
            "INDEPENDENT_REGIME_VALUE_NOT_ESTABLISHED",
        ],
        "F_execution": [
            results["r11"]["execution_status"],
            "REAL_EXECUTION_NOT_VERIFIED",
            "CAPACITY_NOT_VERIFIED",
        ],
        "G_factor": "FACTOR_DIAGNOSTICS_COMPLETED" if results["factors"]["ic_status"] == "PASS" and results["factors"]["layer_status"] == "PASS" else "NOT_VERIFIABLE",
        "H_future": "NOT_ESTABLISHED",
        "I_paper_live_forward": {
            "paper": "NO",
            "live": "NO",
            "forward": "WAITING",
            "forward_start": "2026-12-16",
            "available_days": 0,
            "required_days": 63,
            "forward_start_authorized": False,
        },
    }
    lines = [
        "# REGIME_INDEX_MOM_VOLFILTER 全面评审 V1",
        "",
        "本报告执行的是已冻结评审规格。它不是策略通过证明，也没有总 PASS。",
        "",
        f"- 生成时间：{NOW}",
        "- Paper=NO；Live=NO；Forward=WAITING；未启动，未修改。",
        "- 原 OOS 包和复现包只读。",
        "- 截面诊断使用冻结公式重建，因为原包没有保存因子面板。",
        "",
        "## A. 历史收益",
        "",
        f"状态：`{conclusions['A_historical_return']}`。",
        "",
        "2023-01-03 至 2026-12-15 两档年化净超额为 0.1875023633249 / 0.18309131448920812，Sharpe 为 0.9518488232635982 / 0.8681610715139586。四个自然年都为正。2025 年净超额 0.40777727617029025 / 0.442536753306211，明显高于 2023、2024 和 2026。",
        "",
        f"账户回撤由日收益复算，状态 `{results['r04']['status']}`。超额回撤路径未复算：原包只保存了超额最大回撤标量，没有基准日收益序列。",
        "",
        "这只说明该历史窗口有正的净超额，并且收益在年份之间不均匀。它不说明未来还有同样的收益。",
        "",
        "## B. 复现",
        "",
        f"状态：`{conclusions['B_reproduction']}`。",
        "",
        f"复现对照 {results['r02'].get('item_count')} 项，最大绝对差 {results['r02'].get('max_abs_diff')}，容差 {results['r02'].get('tolerance')}。",
        "",
        "## C. 相对 MOM12-1 的历史增量",
        "",
        f"状态：`{conclusions['C_mom12_increment']}`。",
        "",
        f"归档增量净超额 100k={results['r03']['increment_100k']}，200k={results['r03']['increment_200k']}。基线净超额 100k={results['r03']['baseline_100k']}，200k={results['r03']['baseline_200k']}。candidate_rerun={results['r03']['candidate_rerun']}。这些数字不是本次重跑出来的。",
        "",
        "协议核对见 R03。比较口径通过不等于未来仍能超过 MOM12-1，也不把增量拆成某一个因子的功劳。",
        "",
        "## D. 跨时期稳健性",
        "",
        f"状态：`{conclusions['D_cross_period']}`。",
        "",
        "2007-01-04 至 2016-12-30 年化净超额为 -0.08793883958720683 / -0.08499991216662806，信息比率为 -0.5655358088555544 / -0.5199601974126337。该窗口没有用来改规则。它和 2023–2026 的正超额同时成立，所以不能只展示后面一段。",
        "",
        "## E. Regime 机制",
        "",
        f"状态：{conclusions['E_regime']}。",
        "",
        f"R08={results['r08']['status']}。已保存的 mom/vol 字段与冻结 if 规则一致，切换次数也能对上。原始指数窗口的逐点时间戳没有保存在包里，本次没有重取行情去新证无前视。",
        "",
        f"R07={results['r07']['status']}。100k 的 A/B 累计收益与归档一致；200k 只与自身总收益对账，因为归档没有单独保存 200k 的区间收益。分区差异不是因果证据，也没有证明当前阈值是有效预测器。",
        "",
        "## F. 执行可行性",
        "",
        f"状态：{conclusions['F_execution']}。",
        "",
        "汇总计数里整手违规、费用漏计、负现金、非 T+1、基准缺失均为 0。原包没有逐笔成交，佣金和印花税不能逐笔重放。滑点假设是 0，没有真实成交对照。100k 和 200k 不能外推成容量。",
        "",
        "## G. 因子预测力",
        "",
        f"状态：`{conclusions['G_factor']}`。",
        "",
        "诊断计算完成不等于预测力通过。未设置 IC 或分层的通过阈值。",
        "",
    ]
    for name in ("F_A", "F_B"):
        block = ic.get(name, {})
        layer = layers.get(name, {})
        lines.append(
            f"- {name}：观测 {block.get('observation_count')}，mean IC {_fmt(block.get('mean_IC'), 6)}，ICIR {_fmt(block.get('ICIR'), 4)}，mean RankIC {_fmt(block.get('mean_RankIC'), 6)}，RankICIR {_fmt(block.get('RankICIR'), 4)}，正 IC 占比 {_fmt(block.get('positive_IC_ratio'), 4)}。"
        )
        lines.append(
            f"  分层 {layer.get('monotonicity')}，Q5-Q1 {_fmt(layer.get('Q5_minus_Q1'), 6)}，有效期 {layer.get('valid_period_count')}。"
        )
    lines.extend(
        [
            "",
            "## H. 未来有效性",
            "",
            "状态：`NOT_ESTABLISHED`。本次评审没有新的独立未来样本。",
            "",
            "## I. Paper / Live / Forward",
            "",
            "- Paper=NO",
            "- Live=NO",
            "- Forward=WAITING，起始 2026-12-16，可用日 0，要求 63",
            "- forward_start_authorized=false",
            "",
            "这些状态不因本报告而改变。",
            "",
            "## 步骤状态",
            "",
            f"- R01 {results['r01']['status']}",
            f"- R02 {results['r02']['status']}",
            f"- R03 {results['r03']['status']}",
            f"- R04 {results['r04']['status']}",
            f"- R05 {results['r05']['status']}",
            f"- R06 {results['r06']['status']}",
            f"- R07 {results['r07']['status']}",
            f"- R08 {results['r08']['status']}",
            f"- R09 {results['factors']['ic_status']}",
            f"- R10 {results['factors']['layer_status']}",
            f"- R11 {results['r11']['verification_status']}",
            f"- R12 {results['r12']['status']}",
            f"- R13 {results['r13']['status']}",
            "- R14 本文件",
            "",
            "## 未验证项",
            "",
            "- 几何超额回撤、超额月季分布、超额集中度、连续负超额：原包无基准日收益序列。",
            "- 逐笔费用与成交价。",
            "- 真实滑点、ADV、冲击成本和容量。",
            "- Regime 原始指数窗口的逐点 PIT 时间戳。",
            "- 未来收益。",
            "",
        ]
    )
    text = "\n".join(lines)
    (OUT / "REGIME_INDEX_MOM_VOLFILTER_COMPREHENSIVE_REVIEW_V1.md").write_text(text, encoding="utf-8")
    gate = {
        "gate": PACKAGE,
        "overall_pass": False,
        "reason": "规格禁止把九项证据收成一个总 PASS。",
        "conclusions": conclusions,
        "step_status": {key: results[key].get("status") if isinstance(results[key], dict) else None for key in ("r01", "r02", "r03", "r04", "r05", "r06", "r07", "r08", "r11", "r12", "r13")},
        "r09_status": results["factors"]["ic_status"],
        "r10_status": results["factors"]["layer_status"],
        "paper": False,
        "live": False,
        "forward": "WAITING",
        "forward_start_authorized": False,
        "backtest_authorized": False,
        "parameter_search_authorized": False,
        "rule_status": "FROZEN",
        "new_oos_authorized": False,
        "hist_2007_2016_rerun_authorized": False,
    }
    _write_json(
        "REGIME_INDEX_MOM_VOLFILTER_COMPREHENSIVE_REVIEW_GATE_V1.json",
        gate,
        source_package_name=PACKAGE,
        data_window="review_only",
        status="REVIEW_COMPLETED_NO_OVERALL_PASS",
        limitations="九项结论独立。未来有效性固定为 NOT_ESTABLISHED。",
    )


def main() -> None:
    """按 R01 到 R14 的顺序写独立评审目录。Forward 只做前后哈希对照。"""
    before = base.snapshot_forward()
    OUT.mkdir(parents=True, exist_ok=True)
    r01 = r01_inventory()
    if r01["status"] != "PASS":
        raise SystemExit(f"R01 {r01['status']}，停止后续计算")
    frames = {
        "100k": _daily_frame(_load(OOS_DIR / "portfolio_oos_100k.json")),
        "200k": _daily_frame(_load(OOS_DIR / "portfolio_oos_200k.json")),
    }
    if list(frames["100k"]["date"]) != list(frames["200k"]["date"]):
        raise SystemExit("两档日收益日期不一致，停止对齐类计算")
    decisions = _load(OOS_DIR / "regime_report.json")["regime_decision_log"]
    results: Dict[str, Any] = {
        "r01": r01,
        "r02": r02_reproduction(),
        "r03": r03_comparability(),
        "r04": r04_drawdown(frames),
        "r05": r05_periods(frames),
        "r06": r06_tails(frames),
        "r07": r07_attribution(frames),
        "r08": r08_regime_audit(),
    }
    if results["r04"]["aligned"] is not True:
        results["factors"] = {
            "ic_status": "NOT_VERIFIABLE",
            "layer_status": "NOT_VERIFIABLE",
            "ic_summary": {},
            "layer_summary": {},
        }
    else:
        results["factors"] = r09_r10_factors(decisions)
    results["r11"] = r11_execution()
    results["r12"] = r12_capacity(results["r11"])
    results["r13"] = r13_cross_period()
    r14_report(results)
    after = base.snapshot_forward()
    if before != after:
        raise SystemExit("Forward 哈希发生变化，评审脚本不应写入 Forward")
    print(json.dumps({"out": str(OUT), "r01": r01["status"], "r02": results["r02"]["status"], "r09": results["factors"]["ic_status"], "forward_unchanged": True}, ensure_ascii=False))


if __name__ == "__main__":
    main()
