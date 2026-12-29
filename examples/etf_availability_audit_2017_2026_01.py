#!/usr/bin/env python3
"""ETF_AVAILABILITY_AUDIT_2017_2026_01：本地 Qlib ETF 可用性只读诊断。

唯一问题：sh510300 / sh510500 在 2017-01-03~2026-12-15 的
open/close/adjclose/factor/volume、raw_open/raw_close、日历对齐与 T+1 可成交
是否满足写死门槛，从而允许下一包设计 ETF+股票混合。

硬约束：Paper=NO；Live=NO；不改 Forward；不读/不报 2007–2016 数字；
不跑回测；不算收益/IC；不改 Qlib bundle；禁止 l2_/fundamentals；禁止搜参。
"""

from __future__ import annotations

import hashlib
import json
import struct
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

PACKAGE = "ETF_AVAILABILITY_AUDIT_2017_2026_01"
GATE_NAME = "ETF_AVAILABILITY_AUDIT_2017_2026"
QLIB_DATA = Path("/Users/900game/.qlib/qlib_data/cn_data")
OUT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output") / PACKAGE
FORWARD_ROOT = Path(
    "/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"
)

# 研究窗：严禁切片到 2017 之前
RESEARCH_START, RESEARCH_END = "2017-01-03", "2026-12-15"
IS_START, IS_END = "2017-01-03", "2022-12-30"
OOS_START, OOS_END = "2023-01-03", "2026-12-15"
T1_SIGNAL_END = "2026-12-14"  # T 上界；T+1 需落在研究窗内
FIRST_VALID_MAX = "2017-01-04"
LAST_VALID_MIN = "2026-12-14"
COVERAGE_MIN = 0.99
T1_MIN = 0.99

GATE_ETFS = ("sh510300", "sh510500")
REPORT_ONLY_ETFS = ("sh510050", "sz159919", "sh512100")
ALL_ETFS = GATE_ETFS + REPORT_ONLY_ETFS

REQUIRED_FIELDS = ("open", "close", "adjclose", "factor", "volume")
REPORT_FIELDS = ("vwap", "amount")
ALL_FIELDS = REQUIRED_FIELDS + REPORT_FIELDS


def _write_json(path: Path, obj: Any) -> None:
    """写 UTF-8 JSON；非有限浮点写成 null。"""

    def _default(o: Any) -> Any:
        if isinstance(o, (pd.Timestamp, datetime)):
            return str(pd.Timestamp(o).date())
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return str(o)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, indent=2, ensure_ascii=False, default=_default) + "\n",
        encoding="utf-8",
    )


def _sha256(path: Path) -> str:
    """分块 sha256，用于 Forward 指纹对比。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    """只读记录 EP Forward 目录指纹。"""
    if not FORWARD_ROOT.exists():
        return {}
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def load_calendar(path: Path) -> List[str]:
    """读取 day.txt 交易日字符串列表（YYYY-MM-DD）。"""
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def slice_days(calendar: Sequence[str], start: str, end: str) -> List[str]:
    """按闭区间切交易日；调用方不得传入 2017 之前的 start。"""
    if start < RESEARCH_START:
        raise ValueError(f"禁止访问 2017 之前窗口: start={start}")
    return [d for d in calendar if start <= d <= end]


def _read_day_bin(path: Path, cal_len: int) -> Tuple[Optional[np.ndarray], Dict[str, Any]]:
    """读取 Qlib day.bin：uint32 start_index + float32 序列，对齐到完整日历长度。

    返回 (aligned_series 或 None, meta)。文件不存在时 series=None。
    """
    meta: Dict[str, Any] = {
        "path_exists": path.exists(),
        "start_index": None,
        "n_values": 0,
        "file_bytes": 0,
    }
    if not path.exists():
        return None, meta
    raw = path.read_bytes()
    meta["file_bytes"] = len(raw)
    if len(raw) < 4:
        return None, meta
    start_index = struct.unpack("<I", raw[:4])[0]
    n_values = (len(raw) - 4) // 4
    values = np.frombuffer(raw, dtype="<f4", count=n_values, offset=4).astype(np.float64)
    meta["start_index"] = int(start_index)
    meta["n_values"] = int(n_values)
    aligned = np.full(cal_len, np.nan, dtype=np.float64)
    lo = int(start_index)
    hi = min(cal_len, lo + n_values)
    if lo < cal_len and hi > max(lo, 0):
        src_lo = max(0, -lo)
        dst_lo = max(0, lo)
        aligned[dst_lo:hi] = values[src_lo : src_lo + (hi - dst_lo)]
    return aligned, meta


def _finite_pos(arr: np.ndarray) -> np.ndarray:
    """有限且 >0。"""
    return np.isfinite(arr) & (arr > 0)


def _coverage(mask: np.ndarray) -> Dict[str, Any]:
    """覆盖率：有限真值数 / 分母（含停牌，分母=区间全部交易日）。"""
    den = int(mask.size)
    num = int(np.sum(mask)) if den else 0
    ratio = (num / den) if den else None
    return {"finite": num, "denom": den, "coverage": ratio}


def _first_last_valid(days: Sequence[str], ok: np.ndarray) -> Tuple[Optional[str], Optional[str]]:
    """区间内首末有效日。"""
    idx = np.flatnonzero(ok)
    if idx.size == 0:
        return None, None
    return days[int(idx[0])], days[int(idx[-1])]


def audit_symbol(
    symbol: str,
    calendar: Sequence[str],
    research_days: Sequence[str],
    is_days: Sequence[str],
    oos_days: Sequence[str],
    t1_signal_days: Sequence[str],
) -> Dict[str, Any]:
    """对单只 ETF 做字段存在性、覆盖率、日历对齐与 T+1 可成交诊断。"""
    cal_index = {d: i for i, d in enumerate(calendar)}
    cal_len = len(calendar)
    feat_dir = QLIB_DATA / "features" / symbol

    # 磁盘字段清单：禁止读取/计入 l2_；仅枚举名称
    disk_fields = sorted(p.name for p in feat_dir.glob("*.day.bin")) if feat_dir.exists() else []
    l2_on_disk = [n for n in disk_fields if n.startswith("l2_")]
    non_l2_on_disk = [n for n in disk_fields if not n.startswith("l2_")]

    field_exists: Dict[str, bool] = {}
    series: Dict[str, np.ndarray] = {}
    bin_meta: Dict[str, Any] = {}
    for name in ALL_FIELDS:
        path = feat_dir / f"{name}.day.bin"
        field_exists[name] = path.exists()
        arr, meta = _read_day_bin(path, cal_len)
        bin_meta[name] = meta
        # 缺失文件 → 全日 NaN，覆盖率自然为 0
        series[name] = arr if arr is not None else np.full(cal_len, np.nan, dtype=np.float64)

    # 派生 raw：factor 非有限或 <=0 → raw 空
    open_a = series["open"]
    close_a = series["close"]
    factor_a = series["factor"]
    factor_ok = np.isfinite(factor_a) & (factor_a > 0)
    raw_open = np.where(factor_ok, open_a / factor_a, np.nan)
    raw_close = np.where(factor_ok, close_a / factor_a, np.nan)

    def _idx(days: Sequence[str]) -> np.ndarray:
        return np.array([cal_index[d] for d in days], dtype=np.int64)

    research_idx = _idx(research_days)
    is_idx = _idx(is_days)
    oos_idx = _idx(oos_days)

    def cov_field(arr: np.ndarray, idxs: np.ndarray, *, require_pos: bool = False) -> Dict[str, Any]:
        sub = arr[idxs]
        mask = _finite_pos(sub) if require_pos else np.isfinite(sub)
        return _coverage(mask)

    # 日历对齐：以必核五字段中「存在」的 bin 索引并集为准；全缺则全部研究日 missing
    present_required = [f for f in REQUIRED_FIELDS if field_exists[f]]
    if not present_required:
        missing_calendar_days = len(research_days)
        extra_calendar_days = 0
        calendar_span_note = "required_field_bins_absent"
    else:
        # 取 open（若有）否则首个存在字段的 span，与研究日索引对比
        ref = "open" if field_exists["open"] else present_required[0]
        meta = bin_meta[ref]
        start_i = int(meta["start_index"] or 0)
        n_val = int(meta["n_values"] or 0)
        covered = set(range(start_i, start_i + n_val))
        research_set = set(int(i) for i in research_idx)
        missing_calendar_days = len(research_set - covered)
        # bin 不会产生日历外日期；若 start+n 超出 cal_len 记为异常 extra
        overflow = max(0, (start_i + n_val) - cal_len)
        extra_calendar_days = int(overflow)
        calendar_span_note = f"ref_field={ref}"

    # 有效日：五字段均有限，且 factor>0（可派生 raw）
    def bar_ok(idxs: np.ndarray) -> np.ndarray:
        parts = [
            np.isfinite(series["open"][idxs]),
            np.isfinite(series["close"][idxs]),
            np.isfinite(series["adjclose"][idxs]),
            factor_ok[idxs],
            np.isfinite(series["volume"][idxs]),
        ]
        return np.logical_and.reduce(parts)

    research_ok = bar_ok(research_idx)
    first_valid, last_valid = _first_last_valid(research_days, research_ok)

    # T+1 可成交：T∈[start, T1_SIGNAL_END]；raw_open(T+1)>0 有限且 volume(T+1)>0 有限
    t1_ok_flags: List[bool] = []
    for t in t1_signal_days:
        i_t = cal_index[t]
        # T+1 必须是下一交易日
        if i_t + 1 >= cal_len:
            t1_ok_flags.append(False)
            continue
        i_next = i_t + 1
        next_day = calendar[i_next]
        if next_day > RESEARCH_END:
            t1_ok_flags.append(False)
            continue
        ok = bool(_finite_pos(raw_open[i_next : i_next + 1])[0] and _finite_pos(series["volume"][i_next : i_next + 1])[0])
        t1_ok_flags.append(ok)
    t1_arr = np.array(t1_ok_flags, dtype=bool)
    t1_stats = _coverage(t1_arr)

    # 无原因 null：必核字段缺失，或研究窗内存在非有限且字段文件存在（停牌计入分母，仍计为缺口）
    unexplained_null = False
    unexplained_reasons: List[str] = []
    missing_required = [f for f in REQUIRED_FIELDS if not field_exists[f]]
    if missing_required:
        unexplained_null = True
        unexplained_reasons.append("missing_required_bins:" + ",".join(missing_required))
    for f in REQUIRED_FIELDS:
        if not field_exists[f]:
            continue
        # 文件存在但研究窗全 NaN → 无可用行情
        if not np.any(np.isfinite(series[f][research_idx])):
            unexplained_null = True
            unexplained_reasons.append(f"{f}_all_nan_in_research_window")

    # 本审计未使用任何 l2_ 字段
    l2_field_count = 0

    def window_block(idxs: np.ndarray) -> Dict[str, Any]:
        return {
            "open": cov_field(series["open"], idxs),
            "close": cov_field(series["close"], idxs),
            "factor": cov_field(series["factor"], idxs),
            "adjclose": cov_field(series["adjclose"], idxs),
            "volume": cov_field(series["volume"], idxs),
            "raw_open": cov_field(raw_open, idxs),
            "raw_close": cov_field(raw_close, idxs),
            "vwap": cov_field(series["vwap"], idxs),
            "amount": cov_field(series["amount"], idxs),
        }

    return {
        "symbol": symbol,
        "feature_dir_exists": feat_dir.exists(),
        "in_gate": symbol in GATE_ETFS,
        "field_exists": field_exists,
        "required_fields_all_exist": all(field_exists[f] for f in REQUIRED_FIELDS),
        "disk_non_l2_bins": non_l2_on_disk,
        "disk_l2_bin_count": len(l2_on_disk),
        "l2_field_count_used": l2_field_count,
        "bin_meta": {k: bin_meta[k] for k in ALL_FIELDS},
        "coverage_is": window_block(is_idx),
        "coverage_oos": window_block(oos_idx),
        "coverage_research": window_block(research_idx),
        "missing_calendar_days": int(missing_calendar_days),
        "extra_calendar_days": int(extra_calendar_days),
        "calendar_span_note": calendar_span_note,
        "first_valid_date": first_valid,
        "last_valid_date": last_valid,
        "t1_tradable": {
            "signal_days": int(t1_arr.size),
            "tradable_days": int(t1_arr.sum()),
            "t1_tradable_ratio": t1_stats["coverage"],
            "signal_start": t1_signal_days[0] if t1_signal_days else None,
            "signal_end": t1_signal_days[-1] if t1_signal_days else None,
        },
        "unexplained_null": unexplained_null,
        "unexplained_null_reasons": unexplained_reasons,
        "used_2007_2016": False,
    }


def eval_gates(etf: Dict[str, Any]) -> Tuple[Dict[str, bool], List[str]]:
    """对单只必核 ETF 评估 E1–E8；返回 checks 与 veto 列表。"""
    veto: List[str] = []
    sym = etf["symbol"]
    is_c = etf["coverage_is"]
    oos_c = etf["coverage_oos"]

    def _cov(block: Dict[str, Any], field: str) -> Optional[float]:
        return block[field]["coverage"]

    e1 = bool(etf["required_fields_all_exist"])
    if not e1:
        missing = [f for f, ok in etf["field_exists"].items() if f in REQUIRED_FIELDS and not ok]
        veto.append(f"{sym}.E1_missing_fields:{','.join(missing)}")

    def _ge_pair(fields: Sequence[str], label: str) -> bool:
        ok = True
        for f in fields:
            for leg, block in (("IS", is_c), ("OOS", oos_c)):
                c = _cov(block, f)
                if c is None or c < COVERAGE_MIN:
                    ok = False
                    veto.append(f"{sym}.{label}_{leg}_{f}:{c}")
        return ok

    e2 = _ge_pair(("open", "close", "factor"), "E2")
    e3 = _ge_pair(("raw_open", "raw_close"), "E3")
    e4 = _ge_pair(("adjclose", "volume"), "E4")

    e5 = etf["missing_calendar_days"] == 0 and etf["extra_calendar_days"] == 0
    if not e5:
        veto.append(
            f"{sym}.E5_calendar:missing={etf['missing_calendar_days']},extra={etf['extra_calendar_days']}"
        )

    t1 = etf["t1_tradable"]["t1_tradable_ratio"]
    e6 = t1 is not None and t1 >= T1_MIN
    if not e6:
        veto.append(f"{sym}.E6_t1_tradable_ratio:{t1}")

    fv, lv = etf["first_valid_date"], etf["last_valid_date"]
    e7 = fv is not None and lv is not None and fv <= FIRST_VALID_MAX and lv >= LAST_VALID_MIN
    if not e7:
        veto.append(f"{sym}.E7_first_last:first={fv},last={lv}")

    e8 = (
        (not etf["unexplained_null"])
        and (etf["used_2007_2016"] is False)
        and (etf["l2_field_count_used"] == 0)
    )
    if etf["unexplained_null"]:
        veto.append(f"{sym}.E8_unexplained_null:{';'.join(etf['unexplained_null_reasons'])}")
    if etf["used_2007_2016"]:
        veto.append(f"{sym}.E8_used_2007_2016")
    if etf["l2_field_count_used"] != 0:
        veto.append(f"{sym}.E8_l2_field_count:{etf['l2_field_count_used']}")

    checks = {
        "E1_fields_exist": e1,
        "E2_open_close_factor_coverage": e2,
        "E3_raw_open_close_coverage": e3,
        "E4_adjclose_volume_coverage": e4,
        "E5_calendar_alignment": e5,
        "E6_t1_tradable_ratio": e6,
        "E7_first_last_valid": e7,
        "E8_integrity": e8,
    }
    return checks, veto


def _pct(x: Optional[float]) -> str:
    return "null" if x is None else f"{x:.10f}".rstrip("0").rstrip(".")


def main() -> None:
    """端到端执行审计并落盘；不改行情、不改 Forward。"""
    started = datetime.now().isoformat(timespec="seconds")
    before = snapshot_forward()

    calendar = load_calendar(QLIB_DATA / "calendars" / "day.txt")
    # 硬闸：研究窗不得触达 2017 之前
    research_days = slice_days(calendar, RESEARCH_START, RESEARCH_END)
    is_days = slice_days(calendar, IS_START, IS_END)
    oos_days = slice_days(calendar, OOS_START, OOS_END)
    t1_signal_days = slice_days(calendar, RESEARCH_START, T1_SIGNAL_END)

    etf_reports: Dict[str, Any] = {}
    for sym in ALL_ETFS:
        etf_reports[sym] = audit_symbol(
            sym, calendar, research_days, is_days, oos_days, t1_signal_days
        )

    gate_checks: Dict[str, Any] = {}
    veto_reasons: List[str] = []
    for sym in GATE_ETFS:
        checks, veto = eval_gates(etf_reports[sym])
        gate_checks[sym] = checks
        veto_reasons.extend(veto)

    status = "PASS" if not veto_reasons else "FAIL"
    after = snapshot_forward()
    forward_untouched = before == after and bool(before)
    if not forward_untouched:
        veto_reasons.append("forward_fingerprint_changed_or_missing")
        status = "FAIL"

    finished = datetime.now().isoformat(timespec="seconds")
    OUT.mkdir(parents=True, exist_ok=True)

    audit_doc = {
        "package": PACKAGE,
        "gate": GATE_NAME,
        "question": (
            "本地 Qlib 中 sh510300 与 sh510500 在 2017-01-03~2026-12-15 的 "
            "open/close/adjclose/factor/volume、raw_open/raw_close、日历对齐与 T+1 可成交比例 "
            "是否满足写死门槛，从而允许下一包设计 ETF+股票混合？"
        ),
        "windows": {
            "research": [RESEARCH_START, RESEARCH_END],
            "is": [IS_START, IS_END],
            "oos": [OOS_START, OOS_END],
            "t1_signal": [RESEARCH_START, T1_SIGNAL_END],
            "research_n_days": len(research_days),
            "is_n_days": len(is_days),
            "oos_n_days": len(oos_days),
            "t1_signal_n_days": len(t1_signal_days),
        },
        "denominator_includes_suspension": True,
        "qlib_data": str(QLIB_DATA),
        "gate_etfs": list(GATE_ETFS),
        "report_only_etfs": list(REPORT_ONLY_ETFS),
        "required_fields": list(REQUIRED_FIELDS),
        "report_fields": list(REPORT_FIELDS),
        "raw_definition": "raw_open=$open/$factor; raw_close=$close/$factor; factor非有限或<=0→raw空",
        "etfs": etf_reports,
        "used_2007_2016": False,
        "l2_field_count": 0,
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "alpha_status": "NOT_RUN",
        "trading_status": "NOT_RUN",
        "backtest_status": "NOT_RUN",
    }
    _write_json(OUT / "etf_audit_report.json", audit_doc)

    gate_doc = {
        "gate": GATE_NAME,
        "package": PACKAGE,
        "status": status,
        "veto_triggered": status != "PASS",
        "veto_reasons": veto_reasons,
        "checks_by_etf": gate_checks,
        "thresholds": {
            "coverage_min": COVERAGE_MIN,
            "t1_tradable_min": T1_MIN,
            "first_valid_max": FIRST_VALID_MAX,
            "last_valid_min": LAST_VALID_MIN,
        },
        "used_2007_2016": False,
        "l2_field_count": 0,
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "checked_at": finished,
        "alpha_status": "NOT_RUN",
        "trading_status": "NOT_RUN",
    }
    _write_json(OUT / "gate_etf_availability.json", gate_doc)

    # 摘要关键数字（仅 2017+）
    def _line_etf(sym: str) -> List[str]:
        e = etf_reports[sym]
        return [
            f"### {sym} ({'GATE' if sym in GATE_ETFS else 'report-only'})",
            f"- required_fields_all_exist: {e['required_fields_all_exist']}",
            f"- field_exists: {json.dumps(e['field_exists'], ensure_ascii=False)}",
            f"- disk_non_l2_bins: {e['disk_non_l2_bins']}",
            f"- disk_l2_bin_count (未使用): {e['disk_l2_bin_count']}",
            f"- IS open/close/factor: {_pct(e['coverage_is']['open']['coverage'])} / "
            f"{_pct(e['coverage_is']['close']['coverage'])} / {_pct(e['coverage_is']['factor']['coverage'])}",
            f"- OOS open/close/factor: {_pct(e['coverage_oos']['open']['coverage'])} / "
            f"{_pct(e['coverage_oos']['close']['coverage'])} / {_pct(e['coverage_oos']['factor']['coverage'])}",
            f"- IS raw_open/raw_close: {_pct(e['coverage_is']['raw_open']['coverage'])} / "
            f"{_pct(e['coverage_is']['raw_close']['coverage'])}",
            f"- OOS raw_open/raw_close: {_pct(e['coverage_oos']['raw_open']['coverage'])} / "
            f"{_pct(e['coverage_oos']['raw_close']['coverage'])}",
            f"- IS adjclose/volume: {_pct(e['coverage_is']['adjclose']['coverage'])} / "
            f"{_pct(e['coverage_is']['volume']['coverage'])}",
            f"- OOS adjclose/volume: {_pct(e['coverage_oos']['adjclose']['coverage'])} / "
            f"{_pct(e['coverage_oos']['volume']['coverage'])}",
            f"- IS vwap/amount (报告): {_pct(e['coverage_is']['vwap']['coverage'])} / "
            f"{_pct(e['coverage_is']['amount']['coverage'])}",
            f"- OOS vwap/amount (报告): {_pct(e['coverage_oos']['vwap']['coverage'])} / "
            f"{_pct(e['coverage_oos']['amount']['coverage'])}",
            f"- missing_calendar_days / extra_calendar_days: {e['missing_calendar_days']} / {e['extra_calendar_days']}",
            f"- t1_tradable_ratio: {_pct(e['t1_tradable']['t1_tradable_ratio'])} "
            f"({e['t1_tradable']['tradable_days']}/{e['t1_tradable']['signal_days']})",
            f"- first_valid_date / last_valid_date: {e['first_valid_date']} / {e['last_valid_date']}",
            f"- unexplained_null: {e['unexplained_null']}",
            "",
        ]

    report_lines = [
        f"# {PACKAGE}",
        "",
        "## Gate",
        f"- status: {status}",
        f"- gate: {GATE_NAME}",
        f"- veto_triggered: {str(status != 'PASS').lower()}",
        "- Paper: NO；Live: NO",
        f"- forward_untouched: {str(forward_untouched).lower()}",
        "- used_2007_2016: false",
        "- l2_field_count: 0",
        "- 本包未跑回测、未算收益/IC、未改 Qlib bundle。",
        "",
        "## 冻结规格摘要",
        f"- 研究窗: {RESEARCH_START} ~ {RESEARCH_END}（n={len(research_days)}）",
        f"- IS: {IS_START} ~ {IS_END}（n={len(is_days)}）",
        f"- OOS: {OOS_START} ~ {OOS_END}（n={len(oos_days)}）",
        f"- T+1 信号日 T: {RESEARCH_START} ~ {T1_SIGNAL_END}（n={len(t1_signal_days)}）",
        "- 分母: 区间 day.txt 全部交易日；停牌计入分母",
        "- raw_open=$open/$factor；raw_close=$close/$factor；factor 非有限或<=0 → raw 空",
        "- 必核 ETF: sh510300, sh510500；只报告: sh510050, sz159919, sh512100",
        "",
        "## Gate E1–E8（仅必核）",
    ]
    for sym in GATE_ETFS:
        report_lines.append(f"### {sym}")
        for k, v in gate_checks[sym].items():
            report_lines.append(f"- {k}: {v}")
        report_lines.append("")

    report_lines += ["## 否决", ""]
    if veto_reasons:
        for r in veto_reasons:
            report_lines.append(f"- {r}")
    else:
        report_lines.append("- （无）")
    report_lines.append("")
    report_lines.append("## ETF 明细")
    report_lines.append("")
    for sym in ALL_ETFS:
        report_lines.extend(_line_etf(sym))

    (OUT / "REPORT.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    meta = {
        "package": PACKAGE,
        "gate": GATE_NAME,
        "status": status,
        "started_at": started,
        "finished_at": finished,
        "python": sys.executable,
        "qlib_data": str(QLIB_DATA),
        "output_dir": str(OUT),
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "forward_root": str(FORWARD_ROOT),
        "used_2007_2016": False,
        "l2_field_count": 0,
        "read_only": True,
        "bundle_modified": False,
        "ai_relay": False,
        "next_package_opened": False,
    }
    _write_json(OUT / "run_meta.json", meta)

    # stdout 回报给调度
    print(
        json.dumps(
            {
                "status": status,
                "veto_reasons": veto_reasons,
                "gate_etfs_summary": {
                    sym: {
                        "required_fields_all_exist": etf_reports[sym]["required_fields_all_exist"],
                        "is_open": etf_reports[sym]["coverage_is"]["open"]["coverage"],
                        "is_close": etf_reports[sym]["coverage_is"]["close"]["coverage"],
                        "is_factor": etf_reports[sym]["coverage_is"]["factor"]["coverage"],
                        "oos_open": etf_reports[sym]["coverage_oos"]["open"]["coverage"],
                        "oos_close": etf_reports[sym]["coverage_oos"]["close"]["coverage"],
                        "oos_factor": etf_reports[sym]["coverage_oos"]["factor"]["coverage"],
                        "is_raw_open": etf_reports[sym]["coverage_is"]["raw_open"]["coverage"],
                        "oos_raw_open": etf_reports[sym]["coverage_oos"]["raw_open"]["coverage"],
                        "t1_tradable_ratio": etf_reports[sym]["t1_tradable"]["t1_tradable_ratio"],
                        "first_valid_date": etf_reports[sym]["first_valid_date"],
                        "last_valid_date": etf_reports[sym]["last_valid_date"],
                        "missing_calendar_days": etf_reports[sym]["missing_calendar_days"],
                        "extra_calendar_days": etf_reports[sym]["extra_calendar_days"],
                    }
                    for sym in GATE_ETFS
                },
                "used_2007_2016": False,
                "forward_untouched": forward_untouched,
                "artifacts": [
                    str(OUT / "etf_audit_report.json"),
                    str(OUT / "gate_etf_availability.json"),
                    str(OUT / "REPORT.md"),
                    str(OUT / "run_meta.json"),
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
