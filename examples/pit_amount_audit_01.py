#!/usr/bin/env python3
"""PIT_AMOUNT_AUDIT_01：低成交额候选的只读数据闸。

只核对 $amount 是否存在、CSI300 PIT 覆盖率、成分区间和静态表达式树。
执行价格覆盖率只保留为已测事实，不参与本包通过与否。
不计算因子收益，不跑回测。Paper=NO，Live=NO。
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
if str(_QLIB_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(_QLIB_EXAMPLES))

import pit_turnover_audit_01 as base  # noqa: E402

PACKAGE = "PIT_AMOUNT_AUDIT_01"
CANDIDATE = "LOW_AMOUNT_21D_TOP10_EW"
EXPRESSION = "-1 * Mean($amount, 21)"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
# 上一包已测，本包不重算、不改判。
EXEC_IS = 0.9839296321681517
EXEC_OOS = 0.9986973180076628


def scan_amount(expr: str) -> Dict[str, Any]:
    """静态检查冻结的 Mean 表达式。本公式没有 Ref。

    正偏移表示回看过去。出现 Ref、Std 或其他函数都记为不符合本公式。
    """
    fields = sorted(set(base.re.findall(r"\$[A-Za-z_][A-Za-z0-9_]*", expr)))
    ref_bodies = base._call_bodies(expr, "Ref")
    ref_offsets: List[int] = []
    for body in ref_bodies:
        args = base._top_split(body)
        ref_offsets.append(int(args[1]) if len(args) == 2 else 10**9)
    mean_windows: List[int] = []
    for body in base._call_bodies(expr, "Mean"):
        args = base._top_split(body)
        mean_windows.append(int(args[1]) if len(args) == 2 else -1)
    calls = base.re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\(", expr)
    # 本公式只允许 Mean。其他函数视为正向移位，避免把别的表达式判成通过。
    positive_shift_count = sum(1 for name in calls if name != "Mean")
    negative_ref_count = sum(1 for n in ref_offsets if n < 0)
    compact = base.re.sub(r"\s+", "", expr)
    ok = (
        fields == ["$amount"]
        and ref_offsets == []
        and negative_ref_count == 0
        and mean_windows == [21]
        and positive_shift_count == 0
        and compact == base.re.sub(r"\s+", "", EXPRESSION)
    )
    return {
        "expression": expr,
        "field_accesses": fields,
        "ref_offsets": ref_offsets,
        "negative_ref_count": int(negative_ref_count),
        "mean_windows": mean_windows,
        "positive_shift_count": int(positive_shift_count),
        "future_function_exception_count": 0 if ok else 1,
        "ref_offset_meaning": "正数=回看过去，负数=访问未来，0=当日；本公式无 Ref",
    }


def _coverage_pair(wide: pd.DataFrame, is_mask: pd.DataFrame, oos_mask: pd.DataFrame) -> Dict[str, Optional[float]]:
    """IS 与 OOS 分开计算非空覆盖率。分母含停牌日。"""
    out: Dict[str, Optional[float]] = {}
    for leg, mask in (("is", is_mask), ("oos", oos_mask)):
        values, flags = base._masked(wide, mask)
        num, den, cov = base._coverage(values, flags)
        out[leg] = cov
        out[f"{leg}_finite"] = num
        out[f"{leg}_pit_cells"] = den
    return out


def main() -> None:
    """执行 $amount 数据闸并落盘。不改上一包，不改行情文件。"""
    before = base.snapshot_forward()
    calendar = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    data_end = str(calendar[-1]) if calendar else None
    is_days = base.slice_days(calendar, base.IS_START, base.IS_END)
    oos_days = base.slice_days(calendar, base.OOS_START, base.OOS_END)
    records, bad_lines = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    is_members = base.build_membership(records, is_days)
    oos_members = base.build_membership(records, oos_days)
    is_counts = [len(is_members[d]) for d in is_days]
    oos_counts = [len(oos_members[d]) for d in oos_days]
    all_counts = is_counts + oos_counts
    violations = base.count_membership_violations(records, calendar, is_days, is_members)
    violations += base.count_membership_violations(records, calendar, oos_days, oos_members)
    symbols = sorted(
        {
            code.lower()
            for code, start, end in records
            if end >= np.datetime64(base.IS_START, "D") and start <= np.datetime64(base.OOS_END, "D")
        }
    )
    amount_exists = any((base.QLIB_DATA / "features" / sym / "amount.day.bin").exists() for sym in symbols)

    base.qb.init_qlib(str(base.QLIB_DATA))
    from qlib.data import D

    raw = D.features(symbols, ["$amount"], start_time=base.IS_START, end_time=base.OOS_END, freq="day")
    if raw is None or raw.empty:
        raise RuntimeError("D.features 未返回 $amount")
    series = base.qb._to_date_asset_series(raw.iloc[:, 0])
    series.index = pd.MultiIndex.from_arrays(
        [
            series.index.get_level_values("date"),
            series.index.get_level_values("asset").str.lower(),
        ],
        names=["date", "asset"],
    )
    amount = base.qb._to_wide(series)

    def member_frame(days: Sequence[np.datetime64], members: Dict[np.datetime64, set]) -> pd.DataFrame:
        """成分布尔宽表，列名小写以便对齐行情。"""
        cols = sorted({code.lower() for day in days for code in members[day]})
        idx = pd.to_datetime([str(d) for d in days])
        mask = pd.DataFrame(False, index=idx, columns=cols)
        for day, codes in members.items():
            if codes:
                mask.loc[pd.Timestamp(str(day)), [c.lower() for c in codes]] = True
        return mask

    coverage = _coverage_pair(amount, member_frame(is_days, is_members), member_frame(oos_days, oos_members))
    formula = scan_amount(EXPRESSION)
    count_min = int(min(all_counts)) if all_counts else None
    count_max = int(max(all_counts)) if all_counts else None

    veto: List[str] = []
    if not amount_exists:
        veto.append("字段不存在:$amount")
    for leg in ("is", "oos"):
        cov = coverage[leg]
        if cov is None or cov < base.COVERAGE_MIN:
            veto.append(f"amount.{leg}覆盖率低于0.99:{cov}")
    if bad_lines != 0:
        veto.append(f"成分文件无法解析行数={bad_lines}")
    if count_min is None or count_min < base.COUNT_MIN or count_max is None or count_max > base.COUNT_MAX:
        veto.append(f"每日成分数量超出250-350:min={count_min},max={count_max}")
    if violations != 0:
        veto.append(f"成分规则例外计数={violations}")
    if formula["field_accesses"] != ["$amount"]:
        veto.append(f"字段访问集合不等于['$amount']:{formula['field_accesses']}")
    if formula["negative_ref_count"] != 0 or formula["ref_offsets"] != []:
        veto.append(f"Ref偏移不符合空集:{formula['ref_offsets']}")
    if formula["mean_windows"] != [21]:
        veto.append(f"Mean窗口不等于[21]:{formula['mean_windows']}")
    if formula["positive_shift_count"] != 0:
        veto.append(f"正向移位个数={formula['positive_shift_count']}")
    if formula["future_function_exception_count"] != 0:
        veto.append("future_function_exception_count=1")
    if data_end != base.DATA_END_REQUIRED:
        veto.append(f"数据末端不等于2026-12-15:{data_end}")

    after = base.snapshot_forward()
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
        "amount_exists": bool(amount_exists),
        "amount_coverage": coverage,
        "denominator_includes_suspension": True,
        "unparseable_line_count": int(bad_lines),
        "instrument_daily_count_min": count_min,
        "instrument_daily_count_max": count_max,
        "membership_violation_count": int(violations),
        "data_end_date": data_end,
        "announcement_alignment": "UNVERIFIED",
        "announcement_alignment_used_for_gate": False,
        "execution_price_coverage_fact": {
            "is_adjclose_raw_open_raw_close": EXEC_IS,
            "oos_adjclose_raw_open_raw_close": EXEC_OOS,
        },
        "execution_price_coverage_used_for_gate": False,
        "execution_price_coverage_note": "保留为已测事实；后续Trading闸对实际持仓路径raw_open可成交性校验",
        "forward_untouched": forward_untouched,
        "paper": False,
        "live": False,
    }
    gate = {
        "gate": "DATA_AUDIT_AMOUNT",
        "package": PACKAGE,
        "status": status,
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": checked_at,
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "announcement_alignment": "UNVERIFIED",
        "execution_price_coverage_used_for_gate": False,
        "alpha_status": "NOT_RUN",
        "trading_status": "NOT_RUN",
    }
    base._write_json(OUT / "audit_report.json", audit)
    base._write_json(OUT / "formula_scan.json", formula)
    base._write_json(OUT / "gate_data_audit.json", gate)
    base._write_json(OUT / "gate.json", gate)
    report = f"""# {PACKAGE}

## Gate
- status: {status}
- gate: DATA_AUDIT_AMOUNT
- veto_triggered: {str(bool(veto)).lower()}
- Paper: NO；Live: NO
- forward_untouched: {str(forward_untouched).lower()}
- announcement_alignment: UNVERIFIED（不参与通过）
- 执行价格覆盖率不参与本包通过。IS {EXEC_IS}，OOS {EXEC_OOS}。

## 候选
- 名称: {CANDIDATE}
- 表达式: `{EXPRESSION}`
- 方向: 高分做多（高分 = 21 日成交额更低）
- 本包未计算 IC，未跑回测。

## 关键数字
- $amount 存在: {amount_exists}
- $amount 覆盖率 IS/OOS: {coverage["is"]} / {coverage["oos"]}
- 分母含停牌: true
- 每日成分数 min/max: {count_min} / {count_max}
- 成分规则例外: {violations}
- 无法解析行数: {bad_lines}
- 数据末端: {data_end}
- future_function_exception_count: {formula["future_function_exception_count"]}

## 否决
{chr(10).join("- " + x for x in veto) if veto else "- 无"}
"""
    (OUT / "REPORT.md").write_text(report, encoding="utf-8")
    print(status, coverage["is"], coverage["oos"], veto)


if __name__ == "__main__":
    main()
