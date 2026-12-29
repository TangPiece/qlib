#!/usr/bin/env python3
"""INCREMENTAL_REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_OOS_01

只读已冻结候选 / 基线 JSON，机械算相对 BASELINE_V1=MOM12-1 的增量。
禁止重跑候选、禁止重跑基线、禁止新回测。Paper=NO，Live=NO，不改 EP Forward。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

_QLIB_EXAMPLES = Path(__file__).resolve().parent
if str(_QLIB_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(_QLIB_EXAMPLES))

import pit_turnover_audit_01 as base  # noqa: E402

PACKAGE = "INCREMENTAL_REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_OOS_01"
GATE_NAME = "INCREMENTAL_OOS_REGIME_INDEX_MOM_VOLFILTER"
CAND = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01"
)
BASELINE_DIR = _QLIB_EXAMPLES / "factor_lab_output" / "INCREMENTAL_LOW_VOL_21D_OOS_01"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE

# 两档增量报告的必填数值字段（I12：完整且无无原因 null）
_REQUIRED_NUMERIC_KEYS = [
    "candidate_annual_net_excess_100k",
    "baseline_annual_net_excess_100k",
    "annual_net_excess_increment_100k",
    "candidate_annual_net_excess_200k",
    "baseline_annual_net_excess_200k",
    "annual_net_excess_increment_200k",
    "candidate_sharpe_100k",
    "baseline_sharpe_100k",
    "sharpe_increment_100k",
    "candidate_sharpe_200k",
    "baseline_sharpe_200k",
    "sharpe_increment_200k",
    "sharpe_increment_sum",
    "baseline_n_rebalance_days",
    "baseline_n_daily_returns",
    "baseline_benchmark_missing_days",
]


def _load(path: Path) -> dict:
    """读取 UTF-8 JSON 字典。"""
    return json.loads(path.read_text(encoding="utf-8"))


def _is_finite_number(v: Any) -> bool:
    """判断是否为有限数值（int/float，排除 bool）。"""
    if isinstance(v, bool) or v is None:
        return False
    if isinstance(v, (int, float)):
        return v == v and v not in (float("inf"), float("-inf"))
    return False


def _fields_complete(report: Dict[str, Any]) -> bool:
    """I12：两档关键字段齐全且无无原因 null。"""
    for key in _REQUIRED_NUMERIC_KEYS:
        if key not in report or not _is_finite_number(report[key]):
            return False
    for block_key in ("baseline_execution_compliance", "candidate_execution_compliance"):
        block = report.get(block_key)
        if not isinstance(block, dict) or not block:
            return False
        for v in block.values():
            if v is None:
                return False
    return True


def main() -> None:
    """只读冻结 JSON → 差分 → 写 gate / report / run_meta。"""
    before = base.snapshot_forward()

    cand_100 = _load(CAND / "portfolio_oos_100k.json")
    cand_200 = _load(CAND / "portfolio_oos_200k.json")
    cand_excess = _load(CAND / "excess_oos.json")
    cand_exec = _load(CAND / "execution_report.json")
    cand_yearly = _load(CAND / "yearly_excess.json")
    cand_regime = _load(CAND / "regime_report.json")
    cand_meta = _load(CAND / "run_meta.json")

    base_100 = _load(BASELINE_DIR / "baseline_portfolio_report_100k.json")
    base_200 = _load(BASELINE_DIR / "baseline_portfolio_report_200k.json")
    base_inc = _load(BASELINE_DIR / "incremental_report.json")

    # 基线执行合规取自上一份冻结增量包；本包不重跑基线。
    base_exec = base_inc.get("execution_compliance") or {}
    baseline_compliance = {
        "lot_violations": int(base_exec.get("t2_lot_violations", 0)),
        "fee_missing_count": int(base_exec.get("t3_fee_violations", 0)),
        "negative_cash_days": int(base_exec.get("t4_negative_cash_days", 0)),
        "non_t1_open_trades": int(base_exec.get("t6_future_trade_violations", 0)),
        "lot_floor_reallocation_violations": int(
            base_exec.get("t5_lot_floor_reallocation_violations", 0)
        ),
    }
    candidate_compliance = {
        "lot_violations": int(cand_exec.get("lot_violations", 0)),
        "fee_missing_count": int(cand_exec.get("fee_missing_count", 0)),
        "negative_cash_days": int(cand_exec.get("negative_cash_days", 0)),
        "non_t1_open_trades": int(cand_exec.get("non_t1_open_trades", 0)),
        "target_untradable_count": int(cand_exec.get("target_untradable_count", 0)),
        "target_total_count": int(cand_exec.get("target_total_count", 0)),
        "tradable_target_ratio": cand_exec.get("tradable_target_ratio"),
    }

    c_ex_100 = float(cand_excess["annual_net_excess_100k"])
    c_ex_200 = float(cand_excess["annual_net_excess_200k"])
    b_ex_100 = float(base_100["annual_net_excess"])
    b_ex_200 = float(base_200["annual_net_excess"])
    c_sh_100 = float(cand_100["sharpe"])
    c_sh_200 = float(cand_200["sharpe"])
    b_sh_100 = float(base_100["sharpe"])
    b_sh_200 = float(base_200["sharpe"])

    # 写死公式：increment = candidate − baseline
    inc_ex_100 = c_ex_100 - b_ex_100
    inc_ex_200 = c_ex_200 - b_ex_200
    inc_sh_100 = c_sh_100 - b_sh_100
    inc_sh_200 = c_sh_200 - b_sh_200
    sharpe_sum = inc_sh_100 + inc_sh_200

    base_reb = int(base_100["n_rebalance_days"])
    base_nret = int(base_100["n_daily_returns"])
    # 基线缺基准日：优先 baseline 报告字段，再回落到冻结增量包
    base_missing = int(
        base_inc.get(
            "benchmark_missing_days",
            cand_excess.get("benchmark_missing_days", 0),
        )
    )
    # 与冻结规格对齐：bench_missing 以基线包为准（incremental_report）
    if "benchmark_missing_days" in base_inc:
        base_missing = int(base_inc["benchmark_missing_days"])

    untradable = int(candidate_compliance["target_untradable_count"])
    total_tgt = int(candidate_compliance["target_total_count"])
    untradable_ratio: Optional[float] = (
        (untradable / total_tgt) if total_tgt > 0 else None
    )

    candidate_rerun = False
    baseline_rerun = False
    coverage_used_for_gate = False
    announcement_alignment = "UNVERIFIED"
    l2_field_count = 0

    # yearly / switch：只报告字段，不参与 Gate 阈值
    switch_dates = list(cand_regime.get("switch_dates") or [])
    report: Dict[str, Any] = {
        "candidate_annual_net_excess_100k": c_ex_100,
        "baseline_annual_net_excess_100k": b_ex_100,
        "annual_net_excess_increment_100k": inc_ex_100,
        "candidate_annual_net_excess_200k": c_ex_200,
        "baseline_annual_net_excess_200k": b_ex_200,
        "annual_net_excess_increment_200k": inc_ex_200,
        "candidate_sharpe_100k": c_sh_100,
        "baseline_sharpe_100k": b_sh_100,
        "sharpe_increment_100k": inc_sh_100,
        "candidate_sharpe_200k": c_sh_200,
        "baseline_sharpe_200k": b_sh_200,
        "sharpe_increment_200k": inc_sh_200,
        "sharpe_increment_sum": sharpe_sum,
        "baseline_n_rebalance_days": base_reb,
        "baseline_n_daily_returns": base_nret,
        "baseline_benchmark_missing_days": base_missing,
        "baseline_execution_compliance": baseline_compliance,
        "candidate_execution_compliance": candidate_compliance,
        "candidate_untradable_ratio": untradable_ratio,
        "candidate_rerun": candidate_rerun,
        "baseline_rerun": baseline_rerun,
        "coverage_used_for_gate": coverage_used_for_gate,
        "announcement_alignment": announcement_alignment,
        "l2_field_count": l2_field_count,
        "paper": "NO",
        "live": "NO",
        "ep_forward_unchanged": True,
        "baseline_source": str(BASELINE_DIR),
        "candidate_source": str(CAND),
        "candidate_factor_id": cand_meta.get(
            "candidate", "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_TOP10_EW"
        ),
        "candidate_expression_a": cand_meta.get("expression_a"),
        "candidate_expression_b": cand_meta.get("expression_b"),
        "baseline_id": "BASELINE_V1 = MOM12-1",
        "baseline_expression": "Ref($close,21)/Ref($close,252)-1",
        # --- yearly / switch 只报告（不进 Gate 判定）---
        "yearly_net_excess_100k": cand_yearly.get("yearly_net_excess_100k"),
        "yearly_net_excess_200k": cand_yearly.get("yearly_net_excess_200k"),
        "yearly_n_days_100k": cand_yearly.get("yearly_n_days_100k"),
        "yearly_n_days_200k": cand_yearly.get("yearly_n_days_200k"),
        "switch_count": int(cand_regime.get("switch_count", len(switch_dates))),
        "switch_dates": switch_dates,
        "a_periods": int(cand_regime.get("a_periods", 0)),
        "b_periods": int(cand_regime.get("b_periods", 0)),
        "n_decisions": int(cand_regime.get("n_decisions", 0)),
        "regime_mom_window": cand_regime.get("regime_mom_window"),
        "regime_vol_short": cand_regime.get("regime_vol_short"),
        "regime_vol_long": cand_regime.get("regime_vol_long"),
        "mom_threshold": cand_regime.get("mom_threshold"),
    }

    checks = {
        "I1": inc_ex_100 > 0,
        "I2": inc_ex_200 > 0,
        "I3": inc_sh_100 >= 0,
        "I4": inc_sh_200 >= 0,
        "I5": sharpe_sum > 0,
        "I6": base_reb == 46,
        "I7": base_nret == 956,
        "I8": base_missing == 0,
        "I9": all(v == 0 for v in baseline_compliance.values()),
        "I10": all(
            candidate_compliance[k] == 0
            for k in (
                "lot_violations",
                "fee_missing_count",
                "negative_cash_days",
                "non_t1_open_trades",
            )
        ),
        "I11": (
            untradable_ratio is not None
            and total_tgt > 0
            and untradable_ratio <= 0.05
        ),
        "I12": _fields_complete(report),
        "I13": (candidate_rerun is False) and (baseline_rerun is False),
        "I14": (
            coverage_used_for_gate is False
            and announcement_alignment == "UNVERIFIED"
            and l2_field_count == 0
        ),
    }
    veto: List[str] = [name for name, ok in checks.items() if not ok]

    after = base.snapshot_forward()
    forward_ok = before == after and bool(before)
    report["ep_forward_unchanged"] = forward_ok
    if not forward_ok:
        veto.append("EP_FORWARD_CHANGED")

    status = "FAIL" if veto else "PASS"
    checked_at = datetime.now().isoformat(timespec="seconds")
    gate = {
        "gate": GATE_NAME,
        "status": status,
        "veto_triggered": bool(veto),
        "veto_reasons": veto,
        "checked_at": checked_at,
        "checks": checks,
    }
    run_meta = {
        "package": PACKAGE,
        "mode": "mechanical_incremental_from_frozen_json",
        "candidate_rerun": candidate_rerun,
        "baseline_rerun": baseline_rerun,
        "paper": "NO",
        "live": "NO",
        "ep_forward_unchanged": forward_ok,
        "checked_at": checked_at,
        "status": status,
        "candidate_source": str(CAND),
        "baseline_source": str(BASELINE_DIR),
        "inputs_read": [
            str(CAND / "excess_oos.json"),
            str(CAND / "portfolio_oos_100k.json"),
            str(CAND / "portfolio_oos_200k.json"),
            str(CAND / "execution_report.json"),
            str(CAND / "yearly_excess.json"),
            str(CAND / "regime_report.json"),
            str(CAND / "run_meta.json"),
            str(BASELINE_DIR / "baseline_portfolio_report_100k.json"),
            str(BASELINE_DIR / "baseline_portfolio_report_200k.json"),
            str(BASELINE_DIR / "incremental_report.json"),
        ],
    }

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "incremental_regime_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (OUT / "gate_incremental_regime.json").write_text(
        json.dumps(gate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (OUT / "run_meta.json").write_text(
        json.dumps(run_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # REPORT.md：结论 / Gate / 关键数字；路径仅本地备忘
    lines = [
        f"# {PACKAGE}",
        "",
        "## 结论",
        "",
        f"- **status**: {status}",
        f"- **veto_reasons**: {veto}",
        "- Paper=NO / Live=NO",
        f"- EP Forward 未改（`ep_forward_unchanged={str(forward_ok).lower()}`）",
        "- 未重跑候选、未重跑基线（`candidate_rerun=false`, `baseline_rerun=false`）",
        "",
        "## 冻结规格摘要",
        "",
        "| 项 | 定义 |",
        "|---|---|",
        f"| 候选 | `{report['candidate_factor_id']}` |",
        f"| 候选表达式 A | `{report['candidate_expression_a']}` |",
        f"| 候选表达式 B | `{report['candidate_expression_b']}` |",
        "| 基线 | `BASELINE_V1 = MOM12-1` |",
        "| 基线表达式 | `Ref($close,21)/Ref($close,252)-1` |",
        "| 计算模式 | 只读冻结 JSON 机械差分；不重算日收益/净值/IC；不成交 |",
        "",
        "## Gate 标准（机械，任一不满足 → FAIL）",
        "",
        "| Gate | 标准 |",
        "|---|---|",
        "| I1 | excess_increment_100k > 0 |",
        "| I2 | excess_increment_200k > 0 |",
        "| I3 | sharpe_increment_100k ≥ 0 |",
        "| I4 | sharpe_increment_200k ≥ 0 |",
        "| I5 | sharpe_increment_sum > 0 |",
        "| I6 | baseline_n_rebalance_days = 46 |",
        "| I7 | baseline_n_daily_returns = 956 |",
        "| I8 | baseline_benchmark_missing_days = 0 |",
        "| I9 | 基线 lot/fee/neg_cash/non_t1/lot_floor_reallocation = 0 |",
        "| I10 | 候选 lot/fee/neg_cash/non_t1 = 0 |",
        "| I11 | 候选 untradable/target ≤ 0.05 |",
        "| I12 | 两档报告字段完整无无原因 null |",
        "| I13 | candidate_rerun=false 且 baseline_rerun=false |",
        "| I14 | coverage_used_for_gate=false；announcement_alignment=UNVERIFIED；l2_field_count=0 |",
        "",
        "## Gate 结果",
        "",
        "| Gate | 通过 |",
        "|---|---|",
    ]
    for i in range(1, 15):
        key = f"I{i}"
        lines.append(f"| {key} | {checks[key]} |")

    lines.extend(
        [
            "",
            "## 关键数字",
            "",
            "| 指标 | 数值 |",
            "|---|---|",
            f"| candidate_excess_100k | {c_ex_100} |",
            f"| baseline_excess_100k | {b_ex_100} |",
            f"| annual_net_excess_increment_100k | {inc_ex_100} |",
            f"| candidate_excess_200k | {c_ex_200} |",
            f"| baseline_excess_200k | {b_ex_200} |",
            f"| annual_net_excess_increment_200k | {inc_ex_200} |",
            f"| candidate_sharpe_100k | {c_sh_100} |",
            f"| baseline_sharpe_100k | {b_sh_100} |",
            f"| sharpe_increment_100k | {inc_sh_100} |",
            f"| candidate_sharpe_200k | {c_sh_200} |",
            f"| baseline_sharpe_200k | {b_sh_200} |",
            f"| sharpe_increment_200k | {inc_sh_200} |",
            f"| sharpe_increment_sum | {sharpe_sum} |",
            f"| baseline_n_rebalance_days | {base_reb} |",
            f"| baseline_n_daily_returns | {base_nret} |",
            f"| baseline_benchmark_missing_days | {base_missing} |",
            f"| candidate_untradable_ratio | {untradable_ratio} |",
            "",
            "## yearly / switch（只报告，不参与 Gate）",
            "",
            f"- switch_count: {report['switch_count']}",
            f"- a_periods / b_periods / n_decisions: {report['a_periods']} / {report['b_periods']} / {report['n_decisions']}",
            f"- switch_dates: {switch_dates}",
            f"- yearly_net_excess_100k: {json.dumps(report['yearly_net_excess_100k'], ensure_ascii=False)}",
            f"- yearly_net_excess_200k: {json.dumps(report['yearly_net_excess_200k'], ensure_ascii=False)}",
            f"- yearly_n_days_100k: {json.dumps(report['yearly_n_days_100k'], ensure_ascii=False)}",
            f"- yearly_n_days_200k: {json.dumps(report['yearly_n_days_200k'], ensure_ascii=False)}",
            "",
            "## 来源路径（本地备忘）",
            "",
            f"- 候选（只读，禁止重跑）: `{CAND}`",
            f"- 基线 MOM12-1（只读，禁止重跑）: `{BASELINE_DIR}`",
            "",
            "## 缺口 / 不可验证",
            "",
            "- `announcement_alignment`: UNVERIFIED（本包不核验公告对齐）",
            "- `l2_field_count`: 0（本包不使用 L2）",
            "- `coverage_used_for_gate`: false（覆盖率未参与本 Gate）",
            "",
        ]
    )
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")

    print(
        status,
        veto,
        "ex_inc",
        inc_ex_100,
        inc_ex_200,
        "sh_inc",
        inc_sh_100,
        inc_sh_200,
        "sum",
        sharpe_sum,
        "forward_ok",
        forward_ok,
    )


if __name__ == "__main__":
    main()
