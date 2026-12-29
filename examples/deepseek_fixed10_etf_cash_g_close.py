#!/usr/bin/env python3
"""任务 G：最终验收签收与关闭。

只读核对 F 交付包，不重跑回测、不改规则、不改既有 CSV 与 zip。
Paper=NO；Live=NO；不改 EP Forward。
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

import deepseek_fixed10_etf_cash_2017_2026_01 as core

OUT = core.OUT
E_OUT = OUT / "E_FINAL"
F_OUT = OUT / "F_FINAL"
G_OUT = OUT / "G_FINAL"
RULE_ID = "FINAL_L120_M60_N3_M_BASE"
EXPECTED_ZIP_SHA = "36b55549b2432e1987b4c057e40046fd5b1cda10231eb9ef4e3103039586bdc1"


def _sha256(path: Path) -> str:
    """按文件字节计算 sha256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _true_count(series: pd.Series) -> int:
    """统计布尔/字符串 True 的个数。"""
    return int(series.astype(str).str.lower().isin(["true", "1"]).sum())


def snapshot_frozen() -> Dict[str, str]:
    """记录既有交付与 F zip 哈希，确认 G 阶段未改写。"""
    paths = [
        OUT / "summary.csv",
        OUT / "trades.csv",
        OUT / "nav_daily.csv",
        OUT / "positions_daily.csv",
        E_OUT / "final_rule_parameters.csv",
        E_OUT / "final_audit_checks.csv",
        F_OUT / "final_deliverable.zip",
        F_OUT / "reproducibility_check.csv",
        F_OUT / "manifest.csv",
        F_OUT / "final_report.md",
    ]
    return {str(p): _sha256(p) for p in paths}


def collect() -> Dict[str, Any]:
    """只读收集验收字段，不重新计算交易。"""
    summary = pd.read_csv(OUT / "summary.csv").iloc[0]
    rule = pd.read_csv(E_OUT / "final_rule_parameters.csv").iloc[0]
    nav = pd.read_csv(OUT / "nav_daily.csv")
    positions = pd.read_csv(OUT / "positions_daily.csv")
    segs = pd.read_csv(E_OUT / "final_segment_summary.csv")
    e_checks = pd.read_csv(E_OUT / "final_audit_checks.csv")
    repro = pd.read_csv(F_OUT / "reproducibility_check.csv")
    f_meta = json.loads((F_OUT / "f_meta.json").read_text(encoding="utf-8"))
    zip_path = F_OUT / "final_deliverable.zip"
    zip_sha = _sha256(zip_path)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zip_n = len(zf.namelist())
        zip_ok = zf.testzip() is None

    excess = float(summary["total_return"]) - float(summary["benchmark_total_return"])
    e_pass_n = _true_count(e_checks["pass_flag"])
    repro_pass_n = _true_count(repro["pass_flag"])
    universe_count = len(str(rule["universe"]).split(";"))

    expected = {
        "rule_id": RULE_ID,
        "universe_count": 10,
        "start_date": "2017-01-03",
        "end_date": "2026-12-11",
        "initial_cash": 1000000.0,
        "benchmark": "sh000300_price_index",
        "fee_case": "base",
        "paper": "NO",
        "live": "NO",
        "final_audit_checks_pass_count": 14,
        "final_audit_checks_total": 14,
        "reproducibility_pass_count": 20,
        "reproducibility_total": 20,
        "zip_file_count": 31,
        "zip_sha256": EXPECTED_ZIP_SHA,
        "f_pass": True,
    }
    actual = {
        "rule_id": str(rule["rule_id"]),
        "universe_count": universe_count,
        "start_date": str(summary["start_date"]),
        "end_date": str(summary["end_date"]),
        "initial_cash": float(summary["initial_cash"]),
        "benchmark": str(rule["benchmark"]),
        "fee_case": str(rule["fee_case"]),
        "paper": str(rule["paper"]),
        "live": str(rule["live"]),
        "final_nav": float(summary["final_nav"]),
        "total_return": float(summary["total_return"]),
        "annualized_return": float(summary["annualized_return"]),
        "max_drawdown": float(summary["max_drawdown"]),
        "sharpe": float(summary["sharpe"]),
        "benchmark_total_return": float(summary["benchmark_total_return"]),
        "excess_total_return": excess,
        "n_trades": int(summary["n_trades"]),
        "n_rebalance": int(summary["n_rebalance"]),
        "nav_rows": int(len(nav)),
        "positions_rows": int(len(positions)),
        "segment_days_sum": int(segs["n_trade_days"].sum()),
        "final_audit_checks_pass_count": e_pass_n,
        "final_audit_checks_total": int(len(e_checks)),
        "reproducibility_pass_count": repro_pass_n,
        "reproducibility_total": int(len(repro)),
        "zip_file_count": zip_n,
        "zip_sha256": zip_sha,
        "f_pass": bool(f_meta.get("f_pass") is True),
    }

    issues: List[str] = []
    for key, exp in expected.items():
        got = actual[key]
        if key == "initial_cash":
            if abs(float(got) - float(exp)) > 1e-9:
                issues.append(f"{key}:{got}!={exp}")
        elif got != exp:
            issues.append(f"{key}:{got}!={exp}")
    if not zip_ok:
        issues.append("zip_not_extractable")
    if str(rule["rule_id"]) == "L240_M120_N2_M":
        issues.append("grid_best_written_as_final")
    if actual["n_trades"] != 385:
        issues.append("n_trades_mismatch")
    if actual["n_rebalance"] != 119:
        issues.append("n_rebalance_mismatch")
    if actual["nav_rows"] != 2414:
        issues.append("nav_rows_mismatch")
    if actual["positions_rows"] != 6099:
        issues.append("positions_rows_mismatch")
    if actual["segment_days_sum"] != 2414:
        issues.append("segment_days_sum_mismatch")
    if abs(actual["final_nav"] - 1475206.7148004423) > 1e-9:
        issues.append("final_nav_mismatch")
    if abs(actual["max_drawdown"] - (-0.4385535389000985)) > 1e-9:
        issues.append("max_drawdown_mismatch")

    actual["acceptance_status"] = "PASS" if not issues else "FAIL"
    actual["acceptance_note"] = "NO_DISCREPANCY" if not issues else ";".join(issues)
    actual["issues"] = issues
    actual["zip_extractable"] = zip_ok
    return actual


def write_outputs(row: Dict[str, Any]) -> None:
    """写出 G1 验收表与 G2 关闭说明。"""
    cols = [
        "rule_id",
        "universe_count",
        "start_date",
        "end_date",
        "initial_cash",
        "benchmark",
        "fee_case",
        "paper",
        "live",
        "final_nav",
        "total_return",
        "annualized_return",
        "max_drawdown",
        "sharpe",
        "benchmark_total_return",
        "excess_total_return",
        "n_trades",
        "n_rebalance",
        "nav_rows",
        "positions_rows",
        "segment_days_sum",
        "final_audit_checks_pass_count",
        "final_audit_checks_total",
        "reproducibility_pass_count",
        "reproducibility_total",
        "zip_file_count",
        "zip_sha256",
        "f_pass",
        "acceptance_status",
        "acceptance_note",
    ]
    pd.DataFrame([{k: row[k] for k in cols}]).to_csv(G_OUT / "final_acceptance.csv", index=False)

    status = "CLOSED" if row["acceptance_status"] == "PASS" else "CLOSED_WITH_ISSUES"
    yearly = pd.read_csv(E_OUT / "final_yearly.csv")
    fee = pd.read_csv(OUT / "D1_D2" / "fee_sensitivity.csv")
    lose_years = [str(int(y)) for y, r in zip(yearly["year"], yearly["strategy_return"]) if float(r) < 0]
    lines = [
        "# 关闭说明",
        "",
        "## 1. 最终冻结规则标识",
        "",
        f"- rule_id: `{row['rule_id']}`",
        "- L=120，M=60，N=3，freq=M，fee_case=base",
        "- 未根据网格结果改最终规则。最终规则不是 L240_M120_N2_M。",
        "",
        "## 2. 交付包文件名与 SHA256",
        "",
        f"- 文件名: final_deliverable.zip",
        f"- 文件数: {row['zip_file_count']}",
        f"- SHA256: {row['zip_sha256']}",
        "",
        "## 3. 最终结果摘要数字",
        "",
        f"- 区间: {row['start_date']} ~ {row['end_date']}",
        f"- initial_cash: {row['initial_cash']}",
        f"- final_nav: {row['final_nav']}",
        f"- total_return: {row['total_return']}",
        f"- annualized_return: {row['annualized_return']}",
        f"- max_drawdown: {row['max_drawdown']}",
        f"- sharpe: {row['sharpe']}",
        f"- benchmark_total_return: {row['benchmark_total_return']}",
        f"- excess_total_return: {row['excess_total_return']}",
        f"- n_trades: {row['n_trades']}",
        f"- n_rebalance: {row['n_rebalance']}",
        f"- 亏损年份: {', '.join(lose_years)}",
        f"- 费用敏感性 final_nav: base={float(fee.loc[fee['fee_case']=='base','final_nav'].iloc[0])}；zero={float(fee.loc[fee['fee_case']=='zero','final_nav'].iloc[0])}；double={float(fee.loc[fee['fee_case']=='double','final_nav'].iloc[0])}",
        "",
        "## 4. 审计与可复现性结论",
        "",
        f"- final_audit_checks: {row['final_audit_checks_pass_count']}/{row['final_audit_checks_total']}",
        f"- reproducibility_check: {row['reproducibility_pass_count']}/{row['reproducibility_total']}",
        f"- f_pass: {row['f_pass']}",
        f"- acceptance_status: {row['acceptance_status']}",
        f"- acceptance_note: {row['acceptance_note']}",
        "",
        "## 5. 未根据网格结果改最终规则",
        "",
        "未根据网格结果改最终规则。网格最高 Sharpe 组合 L240_M120_N2_M 仅作为稳健性事实保留。",
        "",
        "## 6. 未做模拟盘/实盘",
        "",
        "Paper=NO，Live=NO。未做模拟盘，未做实盘。",
        "",
        "## 7. 已知限制",
        "",
        "- ETF 日线止于 2026-12-11。",
        "- 基准 sh000300 为价格指数，不可交易。",
        "- 信号使用 T 日收盘后信息，成交在下一交易日开盘，未使用未来信息。",
        "",
        "## 8. 项目状态",
        "",
        f"- {status}",
        "",
    ]
    (G_OUT / "closure_note.md").write_text("\n".join(lines), encoding="utf-8")
    return status


def main() -> None:
    G_OUT.mkdir(parents=True, exist_ok=True)
    fwd_before = core.snapshot_forward()
    hash_before = snapshot_frozen()
    row = collect()
    status = write_outputs(row)
    hash_after = snapshot_frozen()
    fwd_after = core.snapshot_forward()
    meta = {
        "g_pass": row["acceptance_status"] == "PASS" and hash_before == hash_after and fwd_before == fwd_after,
        "acceptance_status": row["acceptance_status"],
        "acceptance_note": row["acceptance_note"],
        "project_status": status,
        "frozen_untouched": hash_before == hash_after,
        "forward_untouched": fwd_before == fwd_after,
        "paper": "NO",
        "live": "NO",
        "rule_id": RULE_ID,
        "zip_sha256": row["zip_sha256"],
        "issues": row["issues"],
    }
    core._write_json(G_OUT / "g_meta.json", meta)
    print(json.dumps(meta, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
