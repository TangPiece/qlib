#!/usr/bin/env python3
"""PIT_TURNOVER_AUDIT_01：低波动候选的只读数据闸。

只核对字段是否存在、CSI300 PIT 覆盖率、成分区间和静态表达式树。
不计算因子收益，不跑回测，不改 Qlib 数据，不改 EP Forward。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_ALPHALENS_EXAMPLES), str(_QLIB_EXAMPLES.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import qlib_bridge as qb  # noqa: E402

PACKAGE = "PIT_TURNOVER_AUDIT_01"
CANDIDATE = "LOW_VOL_21D_TOP10_EW"
# 冻结表达式。高分 = 过去 21 日收益波动更低，高分做多。
EXPRESSION = "-1 * Std($adjclose / Ref($adjclose, 1) - 1, 21)"
IS_START, IS_END = "2017-01-03", "2022-12-30"
OOS_START, OOS_END = "2023-01-03", "2026-12-15"
DATA_END_REQUIRED = "2026-12-15"
COVERAGE_MIN = 0.99
COUNT_MIN, COUNT_MAX = 250, 350
REQUIRED_FIELDS = ("adjclose", "open", "close", "factor")
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()


def _write_json(path: Path, obj: Any) -> None:
    """写 UTF-8 JSON。NaN 写成 null，避免机器可读文件出现非法 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)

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

    text = json.dumps(obj, indent=2, ensure_ascii=False, default=_default)
    path.write_text(text, encoding="utf-8")


def _sha256(path: Path) -> str:
    """分块计算文件 sha256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    """只读记录 EP Forward 目录指纹，执行前后对比用。"""
    if not FORWARD_ROOT.exists():
        return {}
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def _top_split(text: str) -> List[str]:
    """按括号外的逗号切开参数，避免把 Ref(...) 内部逗号拆开。"""
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _call_bodies(expr: str, name: str) -> List[str]:
    """取出某个函数的全部参数串。只认完整函数名，避免 Std 吃掉别的标识。"""
    bodies: List[str] = []
    token = name + "("
    i = 0
    while True:
        j = expr.find(token, i)
        if j < 0:
            break
        # 左边若还是标识符字符，则是更长函数名的后缀，跳过
        if j > 0 and (expr[j - 1].isalnum() or expr[j - 1] == "_"):
            i = j + 1
            continue
        k = j + len(token)
        depth = 1
        while k < len(expr) and depth:
            if expr[k] == "(":
                depth += 1
            elif expr[k] == ")":
                depth -= 1
            k += 1
        if depth != 0:
            break
        bodies.append(expr[j + len(token) : k - 1])
        i = k
    return bodies


def scan_expression(expr: str) -> Dict[str, Any]:
    """静态检查冻结表达式。正 Ref 表示回看过去，负 Ref 表示访问未来。

    不按股票×交易日循环。表达式树不满足门时，未来函数例外计数记为 1。
    """
    compact = re.sub(r"\s+", "", expr)
    fields = sorted(set(re.findall(r"\$[A-Za-z_][A-Za-z0-9_]*", expr)))
    ref_offsets: List[int] = []
    for body in _call_bodies(expr, "Ref"):
        args = _top_split(body)
        if len(args) != 2:
            ref_offsets.append(10**9)  # 参数不完整，当成非法偏移，后面会 FAIL
            continue
        ref_offsets.append(int(args[1]))
    std_windows: List[int] = []
    for body in _call_bodies(expr, "Std"):
        args = _top_split(body)
        if len(args) != 2:
            std_windows.append(-1)
            continue
        std_windows.append(int(args[1]))
    calls = re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\(", expr)
    # 正向移位：除 Ref/Std 以外的函数，或任何把未来拿来当当前的写法
    positive_shift_count = sum(1 for name in calls if name not in {"Ref", "Std"})
    negative_ref_count = sum(1 for n in ref_offsets if n < 0)
    ok = (
        fields == ["$adjclose"]
        and ref_offsets == [1]
        and negative_ref_count == 0
        and std_windows == [21]
        and positive_shift_count == 0
        and compact == re.sub(r"\s+", "", EXPRESSION)
    )
    return {
        "expression": expr,
        "field_accesses": fields,
        "ref_offsets": ref_offsets,
        "negative_ref_count": int(negative_ref_count),
        "std_windows": std_windows,
        "positive_shift_count": int(positive_shift_count),
        "future_function_exception_count": 0 if ok else 1,
        "ref_offset_meaning": "正数=回看过去，负数=访问未来，0=当日",
    }


def load_calendar(path: Path) -> List[np.datetime64]:
    """读取 Qlib day.txt。空行跳过。"""
    days: List[np.datetime64] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text:
            days.append(np.datetime64(text, "D"))
    return days


def slice_days(days: Sequence[np.datetime64], start: str, end: str) -> List[np.datetime64]:
    """取闭区间内的交易日。边界不是交易日时，用区间内实际交易日，不改窗口定义。"""
    lo = np.datetime64(start, "D")
    hi = np.datetime64(end, "D")
    return [d for d in days if lo <= d <= hi]


def parse_csi300(path: Path) -> Tuple[List[Tuple[str, np.datetime64, np.datetime64]], int]:
    """解析成分文件。返回 (记录, 无法解析行数)。空行不计。"""
    records: List[Tuple[str, np.datetime64, np.datetime64]] = []
    bad = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 3:
            bad += 1
            continue
        code, start_s, end_s = parts
        try:
            start = np.datetime64(start_s, "D")
            end = np.datetime64(end_s, "D")
        except Exception:
            bad += 1
            continue
        records.append((code.strip().upper(), start, end))
    return records, bad


def build_membership(
    records: Sequence[Tuple[str, np.datetime64, np.datetime64]],
    dates: Sequence[np.datetime64],
) -> Dict[np.datetime64, set]:
    """T 日成分 = 任一区间满足 start<=T<=end 的代码。同一代码只计一次。"""
    by_code: Dict[str, List[Tuple[np.datetime64, np.datetime64]]] = defaultdict(list)
    for code, start, end in records:
        by_code[code].append((start, end))
    members: Dict[np.datetime64, set] = {}
    for day in dates:
        got = set()
        for code, spans in by_code.items():
            if any(start <= day <= end for start, end in spans):
                got.add(code)
        members[day] = got
    return members


def count_membership_violations(
    records: Sequence[Tuple[str, np.datetime64, np.datetime64]],
    calendar: Sequence[np.datetime64],
    window: Sequence[np.datetime64],
    members: Dict[np.datetime64, set],
) -> int:
    """成分规则例外。

    纳入集合里若没有任何区间覆盖该日，计 1。
    区间端点落在窗口内但代码不在集合里，计 1。
    端点的前一/后一交易日若没有任何区间覆盖，但代码仍在集合里，计 1。
    """
    by_code: Dict[str, List[Tuple[np.datetime64, np.datetime64]]] = defaultdict(list)
    for code, start, end in records:
        by_code[code].append((start, end))
    index = {day: i for i, day in enumerate(calendar)}
    window_set = set(window)
    violations = 0
    for day in window:
        for code in members[day]:
            spans = by_code.get(code, [])
            if not any(start <= day <= end for start, end in spans):
                violations += 1
    for code, spans in by_code.items():
        for start, end in spans:
            if start in window_set and code not in members[start]:
                violations += 1
            if end in window_set and code not in members[end]:
                violations += 1
            if start in index:
                i = index[start]
                if i > 0:
                    prev = calendar[i - 1]
                    covered_prev = any(s <= prev <= e for s, e in spans)
                    if prev in window_set and (not covered_prev) and code in members[prev]:
                        violations += 1
            if end in index:
                i = index[end]
                if i + 1 < len(calendar):
                    nxt = calendar[i + 1]
                    covered_nxt = any(s <= nxt <= e for s, e in spans)
                    if nxt in window_set and (not covered_nxt) and code in members[nxt]:
                        violations += 1
    return int(violations)


def _coverage(values: np.ndarray, mask: np.ndarray) -> Tuple[int, int, Optional[float]]:
    """非空覆盖率。分母是 PIT 股票-交易日，分子是有限值。分母为 0 时返回 None。"""
    den = int(mask.sum())
    num = int(np.isfinite(values).sum()) if den else 0
    # values 已经按 mask 置过非成员为 nan，这里分子只数有限值，分母用 mask
    if den == 0:
        return 0, 0, None
    num = int((np.isfinite(values) & mask).sum())
    return num, den, float(num / den)


def _masked(wide: pd.DataFrame, mask: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
    """对齐到 PIT 网格。缺行缺列视为空，计入分母、不计入分子。"""
    aligned = wide.reindex(index=mask.index, columns=mask.columns)
    values = aligned.to_numpy(dtype=float)
    flags = mask.to_numpy(dtype=bool)
    return values, flags


def main() -> None:
    """执行数据闸并落盘。价格只读，不写回 bundle。"""
    before = snapshot_forward()
    calendar = load_calendar(QLIB_DATA / "calendars" / "day.txt")
    data_end = str(calendar[-1]) if calendar else None
    is_days = slice_days(calendar, IS_START, IS_END)
    oos_days = slice_days(calendar, OOS_START, OOS_END)
    records, bad_lines = parse_csi300(QLIB_DATA / "instruments" / "csi300.txt")
    is_members = build_membership(records, is_days)
    oos_members = build_membership(records, oos_days)
    is_counts = [len(is_members[d]) for d in is_days]
    oos_counts = [len(oos_members[d]) for d in oos_days]
    all_counts = is_counts + oos_counts
    violations = count_membership_violations(records, calendar, is_days, is_members)
    violations += count_membership_violations(records, calendar, oos_days, oos_members)

    symbols = sorted(
        {
            code.lower()
            for code, start, end in records
            if end >= np.datetime64(IS_START, "D") and start <= np.datetime64(OOS_END, "D")
        }
    )
    feature_root = QLIB_DATA / "features"
    field_exists = {
        name: any((feature_root / sym / f"{name}.day.bin").exists() for sym in symbols)
        for name in REQUIRED_FIELDS
    }

    qb.init_qlib(str(QLIB_DATA))
    from qlib.data import D

    raw = D.features(
        symbols,
        ["$adjclose", "$open", "$close", "$factor"],
        start_time=IS_START,
        end_time=OOS_END,
        freq="day",
    )
    if raw is None or raw.empty:
        raise RuntimeError("D.features 返回空表，无法计算覆盖率")
    # 列顺序与请求一致。Qlib 股票代码统一成小写，才能对上成分文件。
    frames = {}
    for i, name in enumerate(REQUIRED_FIELDS):
        series = qb._to_date_asset_series(raw.iloc[:, i])
        series.index = pd.MultiIndex.from_arrays(
            [
                series.index.get_level_values("date"),
                series.index.get_level_values("asset").str.lower(),
            ],
            names=["date", "asset"],
        )
        frames[name] = qb._to_wide(series)

    def member_frame(days: Sequence[np.datetime64], members: Dict[np.datetime64, set]) -> pd.DataFrame:
        """成分布尔宽表。列用小写代码，与行情文件名一致。"""
        cols = sorted({code.lower() for day in days for code in members[day]})
        idx = pd.to_datetime([str(d) for d in days])
        mask = pd.DataFrame(False, index=idx, columns=cols)
        for day, codes in members.items():
            if not codes:
                continue
            mask.loc[pd.Timestamp(str(day)), [c.lower() for c in codes]] = True
        return mask

    is_mask = member_frame(is_days, is_members)
    oos_mask = member_frame(oos_days, oos_members)
    factor = frames["factor"]
    raw_open = frames["open"] / factor
    raw_close = frames["close"] / factor
    bad_factor = ~np.isfinite(factor.to_numpy(dtype=float)) | (factor.to_numpy(dtype=float) <= 0)
    # where 需要与 factor 同形状的布尔表
    bad_factor_df = pd.DataFrame(bad_factor, index=factor.index, columns=factor.columns)
    raw_open = raw_open.where(~bad_factor_df.reindex(index=raw_open.index, columns=raw_open.columns).fillna(True))
    raw_close = raw_close.where(~bad_factor_df.reindex(index=raw_close.index, columns=raw_close.columns).fillna(True))

    def both(wide: pd.DataFrame) -> Dict[str, Optional[float]]:
        is_v, is_m = _masked(wide, is_mask)
        oos_v, oos_m = _masked(wide, oos_mask)
        is_num, is_den, is_cov = _coverage(is_v, is_m)
        oos_num, oos_den, oos_cov = _coverage(oos_v, oos_m)
        return {
            "is": is_cov,
            "oos": oos_cov,
            "is_finite": is_num,
            "is_pit_cells": is_den,
            "oos_finite": oos_num,
            "oos_pit_cells": oos_den,
        }

    coverage = {
        "adjclose": both(frames["adjclose"]),
        "raw_open": both(raw_open),
        "raw_close": both(raw_close),
    }
    formula = scan_expression(EXPRESSION)
    count_min = int(min(all_counts)) if all_counts else None
    count_max = int(max(all_counts)) if all_counts else None

    veto: List[str] = []
    for name in REQUIRED_FIELDS:
        if not field_exists[name]:
            veto.append(f"字段不存在:${name}")
    for key in ("adjclose", "raw_open", "raw_close"):
        for leg in ("is", "oos"):
            cov = coverage[key][leg]
            if cov is None or cov < COVERAGE_MIN:
                veto.append(f"{key}.{leg}覆盖率低于0.99:{cov}")
    if bad_lines != 0:
        veto.append(f"成分文件无法解析行数={bad_lines}")
    if count_min is None or count_min < COUNT_MIN or count_max is None or count_max > COUNT_MAX:
        veto.append(f"每日成分数量超出250-350:min={count_min},max={count_max}")
    if violations != 0:
        veto.append(f"成分规则例外计数={violations}")
    if formula["field_accesses"] != ["$adjclose"]:
        veto.append(f"字段访问集合不等于['$adjclose']:{formula['field_accesses']}")
    if formula["negative_ref_count"] != 0:
        veto.append(f"负Ref偏移个数={formula['negative_ref_count']}")
    if formula["std_windows"] != [21]:
        veto.append(f"Std窗口不等于[21]:{formula['std_windows']}")
    if formula["ref_offsets"] != [1]:
        veto.append("唯一Ref偏移不等于[1]")
    if formula["positive_shift_count"] != 0:
        veto.append(f"正向移位个数={formula['positive_shift_count']}")
    if formula["future_function_exception_count"] != 0:
        veto.append("future_function_exception_count=1")
    if data_end != DATA_END_REQUIRED:
        veto.append(f"数据末端不等于2026-12-15:{data_end}")

    after = snapshot_forward()
    forward_untouched = before == after and bool(before)
    if not forward_untouched:
        veto.append("EP Forward 指纹发生变化或目录不可读")

    status = "FAIL" if veto else "PASS"
    checked_at = datetime.now().isoformat(timespec="seconds")
    audit = {
        "package": PACKAGE,
        "candidate": CANDIDATE,
        "expression": EXPRESSION,
        "direction": "高分做多",
        "window": 21,
        "fields_exist": {f"${n}": bool(field_exists[n]) for n in REQUIRED_FIELDS},
        "raw_open_definition": "$open/$factor；factor 非有限或<=0 时该点为空",
        "raw_close_definition": "$close/$factor；factor 非有限或<=0 时该点为空",
        "adjclose_coverage": coverage["adjclose"],
        "raw_open_coverage": coverage["raw_open"],
        "raw_close_coverage": coverage["raw_close"],
        "unparseable_line_count": int(bad_lines),
        "instrument_daily_count_min": count_min,
        "instrument_daily_count_max": count_max,
        "is_daily_count_min": int(min(is_counts)) if is_counts else None,
        "is_daily_count_max": int(max(is_counts)) if is_counts else None,
        "oos_daily_count_min": int(min(oos_counts)) if oos_counts else None,
        "oos_daily_count_max": int(max(oos_counts)) if oos_counts else None,
        "is_trading_days": len(is_days),
        "oos_trading_days": len(oos_days),
        "membership_violation_count": int(violations),
        "data_end_date": data_end,
        "announcement_alignment": "UNVERIFIED",
        "announcement_alignment_used_for_gate": False,
        "forward_untouched": forward_untouched,
        "paper": False,
        "live": False,
        "turnover_field_absent": True,
        "low_turnover_candidate": "ABANDONED",
    }
    gate = {
        "gate": "DATA_AUDIT",
        "package": PACKAGE,
        "status": status,
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": checked_at,
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "announcement_alignment": "UNVERIFIED",
        "announcement_alignment_used_for_gate": False,
        "alpha_status": "NOT_RUN",
        "trading_status": "NOT_RUN",
    }
    _write_json(OUT / "audit_report.json", audit)
    _write_json(OUT / "formula_scan.json", formula)
    _write_json(OUT / "gate_data_audit.json", gate)
    _write_json(OUT / "gate.json", gate)
    report = f"""# {PACKAGE}

## Gate
- status: {status}
- gate: DATA_AUDIT
- veto_triggered: {str(bool(veto)).lower()}
- Paper: NO；Live: NO
- forward_untouched: {str(forward_untouched).lower()}
- announcement_alignment: UNVERIFIED（不参与通过）

## 候选
- 名称: {CANDIDATE}
- 表达式: `{EXPRESSION}`
- 方向: 高分做多（高分 = 21 日收益波动更低）
- 低换手候选已放弃。本包未计算 IC，未跑回测。

## 关键数字
- 数据末端: {data_end}
- 成分无法解析行数: {bad_lines}
- 每日成分数 min/max: {count_min} / {count_max}
- IS 交易日 {len(is_days)}，成分数 {audit["is_daily_count_min"]}–{audit["is_daily_count_max"]}
- OOS 交易日 {len(oos_days)}，成分数 {audit["oos_daily_count_min"]}–{audit["oos_daily_count_max"]}
- 成分规则例外: {violations}
- $adjclose 覆盖率 IS/OOS: {coverage["adjclose"]["is"]} / {coverage["adjclose"]["oos"]}
- raw_open 覆盖率 IS/OOS: {coverage["raw_open"]["is"]} / {coverage["raw_open"]["oos"]}
- raw_close 覆盖率 IS/OOS: {coverage["raw_close"]["is"]} / {coverage["raw_close"]["oos"]}
- future_function_exception_count: {formula["future_function_exception_count"]}

## 否决
{chr(10).join("- " + x for x in veto) if veto else "- 无"}
"""
    (OUT / "REPORT.md").write_text(report, encoding="utf-8")
    print(json.dumps({"status": status, "veto": veto, "coverage": coverage, "counts": [count_min, count_max]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
