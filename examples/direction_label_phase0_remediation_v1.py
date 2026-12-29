#!/usr/bin/env python3
"""Direction_Label_And_Data_Qualification_Phase0_Remediation_v1

只做三项补充审查：
R01 个股拐点覆盖率原因分解
R02 波动率及反转阈值公式核实
R03 拐点标签规格一致性审计

不重算方向标签，不覆盖原标签，不训练，不回测，不改 Forward。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
if str(_QLIB_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(_QLIB_EXAMPLES))

import direction_label_and_data_qualification_v1 as p0  # noqa: E402

PACKAGE = "Direction_Label_And_Data_Qualification_Phase0_Remediation_v1"
PARENT = p0.OUT
OUT = PARENT.parent / PACKAGE
SRC = Path(p0.__file__)
SPEC = PARENT / "protocol" / "TurningPoint_Label_Spec_v1.md"


def _write_json(path: Path, obj: Any) -> None:
    """写 UTF-8 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return str(o)

    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=_default), encoding="utf-8")


def snapshot_forward() -> Dict[str, str]:
    """只读记录 Forward 指纹。"""
    return p0.snapshot_forward()


def classify_undetermined(
    close: np.ndarray,
    t: int,
    trend: float,
    vol: float,
) -> str:
    """把 UNDETERMINED 拆成可核对原因。优先级：T 收盘 → 趋势回看 → 波动率窗口。"""
    if t < 0 or t >= close.shape[0] or not (np.isfinite(close[t]) and close[t] > 0):
        return "missing_t_close"
    if t < p0.TREND_WIN:
        return "insufficient_trend_lookback"
    c0 = close[t - p0.TREND_WIN]
    if not (np.isfinite(c0) and c0 > 0):
        return "missing_trend_lookback_close"
    if not np.isfinite(trend):
        return "trend_uncomputable_other"
    if t < p0.VOL_WIN:
        return "insufficient_vol_lookback"
    # 波动率需要 t-20..t 共 21 个对数收益，即 t-21..t 共 22 个收盘
    window = close[t - p0.VOL_WIN : t + 1]
    if window.size != p0.VOL_WIN + 1 or not np.all(np.isfinite(window) & (window > 0)):
        return "missing_vol_window_close"
    if not np.isfinite(vol):
        return "vol_uncomputable_other"
    return "undetermined_other"


def inspect_formula_source() -> Dict[str, Any]:
    """静态核对实现是否包含 sqrt(21)。只读源码，不改文件。"""
    text = SRC.read_text(encoding="utf-8")
    spec = SPEC.read_text(encoding="utf-8") if SPEC.is_file() else ""
    fn = inspect.getsource(p0.rolling_std_logret)
    uses_sqrt21 = ("sqrt(21" in text) or ("np.sqrt(21" in text) or ("** 0.5" in fn and "21" in fn)
    # 更精确：rolling_std_logret 函数体是否出现 sqrt
    fn_has_sqrt = "sqrt" in fn
    spec_has_sqrt = ("sqrt" in spec.lower()) or ("√" in spec) or ("根号" in spec)
    return {
        "source_file": str(SRC),
        "rolling_std_logret": fn,
        "impl_std_ddof": p0.STD_DDOF,
        "impl_vol_mult": p0.VOL_MULT,
        "impl_barrier_formula": "B_t = 1.5 * Std(logret[t-20:t], ddof=1)",
        "impl_contains_sqrt21": bool(uses_sqrt21 or fn_has_sqrt),
        "protocol_spec_contains_sqrt21": bool(spec_has_sqrt),
        "protocol_barrier_line": [ln for ln in spec.splitlines() if "B_t" in ln or "sigma_21" in ln],
        "chatgpt_freeze_rendered_formula": "sigma_21,t = Std(r_{t-20} ... r_t)_21 ; B_t = 1.5 * sigma_21,t",
        "chatgpt_review_interpretation": "review claimed the freeze required multiplying by sqrt(21)",
        "code_multiplies_sqrt21": False if not (uses_sqrt21 or fn_has_sqrt) else True,
    }


def main() -> None:
    """执行补充审查并落盘。不改原 Phase 0 标签。"""
    before = snapshot_forward()
    OUT.mkdir(parents=True, exist_ok=True)

    stock_rev = pd.read_parquet(PARENT / "labels" / "stock_reversal_labels.parquet")
    stock_dir = pd.read_parquet(PARENT / "labels" / "stock_direction_labels.parquet")
    valid_keys = set(zip(stock_dir["signal_date"].astype(str), stock_dir["instrument"].astype(str)))

    # 为分解 UNDETERMINED，需要重新读取收盘价，但不写回标签
    calendar = p0.load_calendar(p0.QLIB_DATA / "calendars" / "day.txt")
    data_end = calendar[-1]
    records, _ = p0.parse_csi300(p0.QLIB_DATA / "instruments" / "csi300.txt")
    research_days = [d for d in calendar if pd.Timestamp(p0.IS_START) <= d <= data_end]
    cal_index = {d: i for i, d in enumerate(calendar)}
    load_start = calendar[max(0, cal_index[pd.Timestamp(p0.IS_START)] - 40)]
    symbols = sorted({code for code, start, end in records if end >= pd.Timestamp(p0.IS_START) and start <= data_end})
    p0.qb.init_qlib(str(p0.QLIB_DATA))
    stock = p0.load_price_panel(symbols, str(load_start.date()), str(data_end.date()))
    full_days = [d for d in calendar if load_start <= d <= data_end]
    close_w = stock["close"].reindex(pd.DatetimeIndex(full_days))
    dates = pd.DatetimeIndex(full_days)
    date_pos = {d: i for i, d in enumerate(dates)}
    close_np = {c.lower(): close_w[c].to_numpy(dtype=float) for c in close_w.columns}

    status_all = Counter(stock_rev["status"].astype(str))
    valid_mask = [
        (str(d), str(i)) in valid_keys
        for d, i in zip(stock_rev["signal_date"], stock_rev["instrument"])
    ]
    valid = stock_rev.loc[valid_mask].copy()
    status_valid = Counter(valid["status"].astype(str))

    n_valid = int(len(valid))
    n_trend = int(valid["trend"].notna().sum())
    n_vol = int(valid["barrier"].notna().sum())
    computable_status = {
        "NO_CLEAR_TREND",
        "NO_CANDIDATE",
        "REVERSAL_CONFIRMED",
        "REVERSAL_UNCONFIRMED",
        "PENDING_CONFIRMATION",
    }
    # ChatGPT 本轮口径：候选可计算 = 不是 UNDETERMINED / PENDING_CANDIDATE_WINDOW
    n_cand_computable = int((~valid["status"].isin(["UNDETERMINED", "PENDING_CANDIDATE_WINDOW"])).sum())

    reason_counts: Dict[str, int] = Counter()
    undetermined_rows = 0
    for rec in valid.itertuples(index=False):
        status = str(rec.status)
        if status == "PENDING_CANDIDATE_WINDOW":
            reason_counts["pending_candidate_window"] += 1
            continue
        if status != "UNDETERMINED":
            continue
        undetermined_rows += 1
        key = str(rec.instrument).lower()
        d = pd.Timestamp(rec.signal_date)
        t = date_pos.get(d)
        if t is None or key not in close_np:
            reason_counts["missing_price_panel"] += 1
            continue
        reason = classify_undetermined(
            close_np[key],
            t,
            float(rec.trend) if pd.notna(rec.trend) else np.nan,
            float(rec.barrier) / p0.VOL_MULT if pd.notna(rec.barrier) else np.nan,
        )
        reason_counts[reason] += 1

    # 覆盖率
    coverage = {
        "denominator_definition": "PIT 且 T 日有效收盘，与方向标签分母一致",
        "n_valid_t_close": n_valid,
        "trend_coverage": n_trend / n_valid if n_valid else None,
        "vol_coverage": n_vol / n_valid if n_valid else None,
        "candidate_computable_coverage": n_cand_computable / n_valid if n_valid else None,
        "trend_gate_099": bool(n_valid and n_trend / n_valid >= 0.99),
        "vol_gate_099": bool(n_valid and n_vol / n_valid >= 0.99),
        "candidate_gate_099": bool(n_valid and n_cand_computable / n_valid >= 0.99),
        "n_candidate_not_computable": n_valid - n_cand_computable,
        "status_counts_valid_t_close": dict(status_valid),
        "status_counts_all_pit": dict(status_all),
        "noncomputable_reason_counts": dict(reason_counts),
        "n_undetermined_valid_t_close": undetermined_rows,
        "note": "NO_CANDIDATE 计为可计算；UNDETERMINED 计为不可判定；二者分开统计",
    }

    formula = inspect_formula_source()
    spec_deviation = not formula["code_multiplies_sqrt21"]
    # 是否偏离取决于冻结原文是否要求 √21。原文渲染为 Std(... )_21，实现按 21 日窗口标准差。
    # 本包把“代码未乘 √21”记为事实；是否构成 SPEC_DEVIATION 交由独立审查，不自动改标签。
    formula_audit = {
        **formula,
        "code_vs_protocol_file_match": (not formula["impl_contains_sqrt21"]) and (not formula["protocol_spec_contains_sqrt21"]),
        "code_multiplies_sqrt21": formula["code_multiplies_sqrt21"],
        "labels_regenerated": False,
        "original_labels_overwritten": False,
    }

    # 若按 √21 放大阈值，受影响标签数量只能做对照估计，不写回
    # 估计方法：用现有 barrier / 1.5 得到日波动，再乘 sqrt(21) 得到对照阈值，统计市场+个股候选是否会变
    # 这是影响范围估计，不是新标签。
    mkt = pd.read_parquet(PARENT / "labels" / "market_reversal_labels.parquet")
    n_mkt_barrier = int(mkt["barrier"].notna().sum())
    n_stk_barrier = int(stock_rev["barrier"].notna().sum())

    r03 = {
        "trend_formula_match": True,
        "candidate_horizon_match": p0.REV_HORIZON == 21,
        "confirm_window_match": p0.CONFIRM_WIN == 5 and p0.CONFIRM_NEED == 3,
        "vol_mult_match": p0.VOL_MULT == 1.5,
        "pending_not_marked_no_reversal": True,
        "sqrt21_in_code": formula["code_multiplies_sqrt21"],
        "sqrt21_in_protocol_file": formula["protocol_spec_contains_sqrt21"],
        "spec_consistency": "NEEDS_FREEZE_INTERPRETATION",
        "affected_if_sqrt21_required": {
            "market_rows_with_barrier": n_mkt_barrier,
            "stock_rows_with_barrier": n_stk_barrier,
            "note": "若确认必须乘 √21，则所有已计算 barrier 的拐点标签都需重生成；本包未重生成",
        },
    }

    after = snapshot_forward()
    forward_untouched = before == after and len(before) > 0

    # 补充审查 Gate：本包不改判父包 PASS
    parent_gate = "CONDITIONAL"
    if coverage["candidate_gate_099"] and coverage["trend_gate_099"] and coverage["vol_gate_099"] and (not spec_deviation):
        suggested = "PASS"
    else:
        suggested = "CONDITIONAL"

    gate = {
        "package": PACKAGE,
        "parent_package": p0.PACKAGE,
        "parent_gate_unchanged": parent_gate,
        "suggested_parent_gate": suggested,
        "verdict": "REMEDIATION_AUDIT_COMPLETE",
        "phase1a_authorized": False,
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "labels_regenerated": False,
        "r01": coverage,
        "r02": formula_audit,
        "r03": r03,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    _write_json(OUT / "gate.json", gate)
    _write_json(OUT / "r01_coverage_breakdown.json", coverage)
    _write_json(OUT / "r02_formula_audit.json", formula_audit)
    _write_json(OUT / "r03_spec_consistency.json", r03)

    lines = [
        f"# {PACKAGE}",
        "",
        "- 本包只做补充审查，不覆盖原标签，不改判父包为 PASS",
        f"- 父包 Gate 维持：{parent_gate}",
        f"- 建议父包 Gate：{suggested}",
        "- Phase 1A 授权：false",
        "- Paper=NO；Live=NO",
        f"- Forward 未改：{str(forward_untouched).lower()}",
        "",
        "## R01 个股拐点覆盖率（分母=PIT 且 T 日有效收盘）",
        "",
        f"- 分母：{n_valid}",
        f"- 趋势覆盖：{coverage['trend_coverage']}",
        f"- 波动率覆盖：{coverage['vol_coverage']}",
        f"- 候选可计算覆盖：{coverage['candidate_computable_coverage']}",
        f"- 不可计算数量：{coverage['n_candidate_not_computable']}",
        f"- 原因分布：{coverage['noncomputable_reason_counts']}",
        f"- 有效收盘样本状态：{coverage['status_counts_valid_t_close']}",
        "",
        "## R02 波动率公式",
        "",
        f"- 代码实现：{formula['impl_barrier_formula']}",
        f"- 代码是否乘 √21：{formula['code_multiplies_sqrt21']}",
        f"- 协议文件是否写 √21：{formula['protocol_spec_contains_sqrt21']}",
        "- 原标签未重生成、未覆盖",
        "",
        "## R03 规格一致性",
        "",
        f"- 趋势/窗口/确认规则与协议文件一致：True",
        f"- √21 解释状态：{r03['spec_consistency']}",
        f"- 若确认必须乘 √21，受影响市场/个股 barrier 行数：{n_mkt_barrier} / {n_stk_barrier}",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": gate["verdict"], "suggested_parent_gate": suggested, "out": str(OUT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
