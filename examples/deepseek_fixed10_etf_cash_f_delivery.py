#!/usr/bin/env python3
"""任务 F：冻结规则的最终交付归档与可复现性验收。

只读既有 C/D/E 交付表，不改规则、标的、费用、区间。
不把网格最高 Sharpe 组合切换为最终规则。
Paper=NO；Live=NO；不改 EP Forward。
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

import deepseek_fixed10_etf_cash_2017_2026_01 as core

OUT = core.OUT
D_OUT = OUT / "D1_D2"
E_OUT = OUT / "E_FINAL"
F_OUT = OUT / "F_FINAL"
RULE_ID = "FINAL_L120_M60_N3_M_BASE"
FROZEN_UNIVERSE = list(core.CODES)
ABS_TOL = 1e-9
PNL_TOL = 1e-6

# F1 清单：只覆盖 DeepSeek 点名的既有交付文件，不改其内容。
F1_FILES: List[Tuple[str, str, Path]] = [
    ("data_check.csv", "C", OUT / "data_check.csv"),
    ("signals_monthly.csv", "C", OUT / "signals_monthly.csv"),
    ("trades.csv", "C", OUT / "trades.csv"),
    ("positions_daily.csv", "C", OUT / "positions_daily.csv"),
    ("nav_daily.csv", "C", OUT / "nav_daily.csv"),
    ("summary.csv", "C", OUT / "summary.csv"),
    ("attribution_by_code.csv", "D1", D_OUT / "attribution_by_code.csv"),
    ("attribution_by_year.csv", "D1", D_OUT / "attribution_by_year.csv"),
    ("drawdown_episodes.csv", "D1", D_OUT / "drawdown_episodes.csv"),
    ("trade_cost_summary.csv", "D1", D_OUT / "trade_cost_summary.csv"),
    ("k_effect.csv", "D1", D_OUT / "k_effect.csv"),
    ("monthly_returns.csv", "D1", D_OUT / "monthly_returns.csv"),
    ("audit_checks.csv", "D1", D_OUT / "audit_checks.csv"),
    ("grid_summary.csv", "D2", D_OUT / "grid_summary.csv"),
    ("grid_yearly.csv", "D2", D_OUT / "grid_yearly.csv"),
    ("grid_rank.csv", "D2", D_OUT / "grid_rank.csv"),
    ("grid_nav_daily.csv", "D2", D_OUT / "grid_nav_daily.csv"),
    ("fee_sensitivity.csv", "D2", D_OUT / "fee_sensitivity.csv"),
    ("fee_sensitivity_nav_daily.csv", "D2", D_OUT / "fee_sensitivity_nav_daily.csv"),
    ("final_rule_parameters.csv", "E", E_OUT / "final_rule_parameters.csv"),
    ("final_segment_summary.csv", "E", E_OUT / "final_segment_summary.csv"),
    ("final_yearly.csv", "E", E_OUT / "final_yearly.csv"),
    ("final_monthly.csv", "E", E_OUT / "final_monthly.csv"),
    ("final_benchmark_alignment.csv", "E", E_OUT / "final_benchmark_alignment.csv"),
    ("final_trades_audit.csv", "E", E_OUT / "final_trades_audit.csv"),
    ("final_positions_audit.csv", "E", E_OUT / "final_positions_audit.csv"),
    ("final_cost_audit.csv", "E", E_OUT / "final_cost_audit.csv"),
    ("final_audit_checks.csv", "E", E_OUT / "final_audit_checks.csv"),
]

PRODUCED_BY = {
    "C": "deepseek_fixed10_etf_cash_2017_2026_01.py",
    "D1": "deepseek_fixed10_etf_cash_d1_d2.py",
    "D2": "deepseek_fixed10_etf_cash_d1_d2.py",
    "E": "deepseek_fixed10_etf_cash_e_delivery.py",
}


def _sha256(path: Path) -> str:
    """按文件字节计算 sha256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _csv_shape(path: Path) -> Tuple[int, int]:
    """返回 CSV 数据行数与列数，不含表头。"""
    df = pd.read_csv(path)
    return int(len(df)), int(df.shape[1])


def _close(actual: float, expected: float, tol: float = ABS_TOL) -> bool:
    """浮点绝对误差比较。"""
    return bool(np.isfinite(actual) and abs(float(actual) - float(expected)) <= tol)


def _fmt(x: Any) -> str:
    """把验收字段写成稳定字符串，避免无意义四舍五入。"""
    if isinstance(x, (bool, np.bool_)):
        return "True" if bool(x) else "False"
    if isinstance(x, (int, np.integer)):
        return str(int(x))
    if isinstance(x, (float, np.floating)):
        return repr(float(x))
    return str(x)


def _check_row(name: str, expected: Any, actual: Any, ok: bool, note: str) -> Dict[str, Any]:
    """构造 reproducibility_check 的一行。"""
    return {
        "check_name": name,
        "expected": _fmt(expected) if not isinstance(expected, str) else expected,
        "actual": _fmt(actual) if not isinstance(actual, str) else actual,
        "pass_flag": bool(ok),
        "note": note,
    }


def snapshot_existing() -> Dict[str, str]:
    """记录既有交付文件哈希，用于确认 F 阶段未改写。"""
    return {name: _sha256(path) for name, _stage, path in F1_FILES}


def build_manifest() -> pd.DataFrame:
    """F1：对指定交付文件生成行数、列数、哈希与检查状态。"""
    rows: List[Dict[str, Any]] = []
    for name, stage, path in F1_FILES:
        if not path.exists():
            rows.append(
                {
                    "file_name": name,
                    "stage": stage,
                    "rows": "",
                    "columns": "",
                    "sha256": "",
                    "produced_by": PRODUCED_BY[stage],
                    "check_status": "FAIL",
                }
            )
            continue
        n_rows, n_cols = _csv_shape(path)
        sha = _sha256(path)
        # 复算一次，确认哈希可由文件内容得到。
        sha2 = _sha256(path)
        ok = n_rows >= 0 and n_cols >= 1 and sha == sha2 and len(sha) == 64
        rows.append(
            {
                "file_name": name,
                "stage": stage,
                "rows": n_rows,
                "columns": n_cols,
                "sha256": sha,
                "produced_by": PRODUCED_BY[stage],
                "check_status": "PASS" if ok else "FAIL",
            }
        )
    return pd.DataFrame(rows)


def build_reproducibility() -> pd.DataFrame:
    """F2：对照冻结规则与既有结果做 20 项验收。"""
    rule = pd.read_csv(E_OUT / "final_rule_parameters.csv").iloc[0]
    summary = pd.read_csv(OUT / "summary.csv").iloc[0]
    signals = pd.read_csv(OUT / "signals_monthly.csv")
    trades = pd.read_csv(OUT / "trades.csv")
    positions = pd.read_csv(OUT / "positions_daily.csv")
    nav = pd.read_csv(OUT / "nav_daily.csv")
    attr = pd.read_csv(D_OUT / "attribution_by_code.csv")
    segments = pd.read_csv(E_OUT / "final_segment_summary.csv")
    e_checks = pd.read_csv(E_OUT / "final_audit_checks.csv")
    rank = pd.read_csv(D_OUT / "grid_rank.csv")

    universe = str(rule["universe"]).split(";")
    signal_count = int(signals["signal_date"].nunique())
    net_pnl = float(attr["net_pnl"].sum())
    final_nav = float(summary["final_nav"])
    initial_cash = float(summary["initial_cash"])
    pnl_err = net_pnl - (final_nav - initial_cash)
    segment_days = int(segments["n_trade_days"].sum())
    e_all_pass = bool(e_checks["pass_flag"].astype(str).str.lower().isin(["true", "1"]).all())
    final_is_grid_best = str(rule["rule_id"]) == "L240_M120_N2_M"
    best_combo = str(rank.sort_values("rank").iloc[0]["combo_id"])
    not_switched = (str(rule["rule_id"]) == RULE_ID) and (best_combo != str(rule["rule_id"])) and (not final_is_grid_best)

    checks = [
        _check_row("rule_id", RULE_ID, str(rule["rule_id"]), str(rule["rule_id"]) == RULE_ID, ""),
        _check_row(
            "universe_count_and_codes",
            "10|" + ";".join(FROZEN_UNIVERSE),
            f"{len(universe)}|" + ";".join(universe),
            len(universe) == 10 and universe == FROZEN_UNIVERSE,
            "codes must match frozen list exactly",
        ),
        _check_row(
            "start_end_date",
            "2017-01-03|2026-12-11",
            f"{summary['start_date']}|{summary['end_date']}",
            str(summary["start_date"]) == "2017-01-03" and str(summary["end_date"]) == "2026-12-11",
            "",
        ),
        _check_row("initial_cash", 1000000.0, float(summary["initial_cash"]), _close(float(summary["initial_cash"]), 1000000.0), "abs tol 1e-9"),
        _check_row(
            "benchmark",
            "sh000300",
            str(rule["benchmark"]),
            "sh000300" in str(rule["benchmark"]),
            "rule file stores sh000300_price_index",
        ),
        _check_row("signal_count", 119, signal_count, signal_count == 119, "unique signal_date in signals_monthly.csv"),
        _check_row("trade_count", 385, int(len(trades)), int(len(trades)) == 385, ""),
        _check_row("positions_rows", 6099, int(len(positions)), int(len(positions)) == 6099, ""),
        _check_row("nav_rows", 2414, int(len(nav)), int(len(nav)) == 2414, ""),
        _check_row("final_nav", 1475206.7148004423, final_nav, _close(final_nav, 1475206.7148004423), "abs tol 1e-9"),
        _check_row(
            "total_return",
            0.4752067148004424,
            float(summary["total_return"]),
            _close(float(summary["total_return"]), 0.4752067148004424),
            "abs tol 1e-9",
        ),
        _check_row(
            "annualized_return",
            0.04143947380298196,
            float(summary["annualized_return"]),
            _close(float(summary["annualized_return"]), 0.04143947380298196),
            "abs tol 1e-9",
        ),
        _check_row(
            "max_drawdown",
            -0.4385535389000985,
            float(summary["max_drawdown"]),
            _close(float(summary["max_drawdown"]), -0.4385535389000985),
            "abs tol 1e-9",
        ),
        _check_row(
            "sharpe",
            0.32151520500430114,
            float(summary["sharpe"]),
            _close(float(summary["sharpe"]), 0.32151520500430114),
            "abs tol 1e-9",
        ),
        _check_row("fee_case", "base", str(rule["fee_case"]), str(rule["fee_case"]) == "base", ""),
        _check_row(
            "paper_live",
            "NO|NO",
            f"{rule['paper']}|{rule['live']}",
            str(rule["paper"]) == "NO" and str(rule["live"]) == "NO",
            "",
        ),
        _check_row(
            "sum_net_pnl_reconcile",
            "<1e-6",
            pnl_err,
            abs(pnl_err) < PNL_TOL,
            "sum(net_pnl) vs final_nav-initial_cash; prior D1/E identity; abs tol 1e-6",
        ),
        _check_row("segment_days_sum", 2414, segment_days, segment_days == 2414, "Segment B starts 2022-01-04"),
        _check_row("final_audit_checks_all_pass", True, e_all_pass, e_all_pass, f"n_checks={len(e_checks)}"),
        _check_row(
            "no_grid_best_switched_to_final",
            True,
            not_switched,
            not_switched,
            f"grid_best={best_combo}; final={rule['rule_id']}",
        ),
    ]
    return pd.DataFrame(checks)


def write_final_report() -> Path:
    """F3：按既有表数字写最终报告，不改口径、不隐瞒亏损年份。"""
    summary = pd.read_csv(OUT / "summary.csv").iloc[0]
    rule = pd.read_csv(E_OUT / "final_rule_parameters.csv").iloc[0]
    segs = pd.read_csv(E_OUT / "final_segment_summary.csv")
    yearly = pd.read_csv(E_OUT / "final_yearly.csv")
    attr = pd.read_csv(D_OUT / "attribution_by_code.csv")
    cost = pd.read_csv(D_OUT / "trade_cost_summary.csv").iloc[0]
    dd = pd.read_csv(D_OUT / "drawdown_episodes.csv").sort_values("max_drawdown")
    grid = pd.read_csv(D_OUT / "grid_summary.csv")
    rank = pd.read_csv(D_OUT / "grid_rank.csv")
    fee = pd.read_csv(D_OUT / "fee_sensitivity.csv")
    e_checks = pd.read_csv(E_OUT / "final_audit_checks.csv")
    names = core.NAMES
    excess = float(summary["total_return"]) - float(summary["benchmark_total_return"])
    monthly_med = float(grid.loc[grid["freq"] == "M", "sharpe"].median())
    quarterly_med = float(grid.loc[grid["freq"] == "Q", "sharpe"].median())
    base_rank = int(rank.loc[rank["combo_id"] == "L120_M60_N3_M", "rank"].iloc[0])
    best = rank.sort_values("rank").iloc[0]
    worst = rank.sort_values("rank").iloc[-1]
    n_sharpe_pos = int((grid["sharpe"] > 0).sum())
    n_ann_pos = int((grid["annualized_return"] > 0).sum())
    n_excess_pos = int((grid["excess_total_return"] > 0).sum())

    lines: List[str] = []
    lines.append("# FINAL REPORT")
    lines.append("")
    lines.append("## 1. 任务目标与边界")
    lines.append("")
    lines.append("本任务仅做历史回测与交付归档。Paper=NO，Live=NO。不进行模拟盘或实盘交易。")
    lines.append("最终规则固定为 `FINAL_L120_M60_N3_M_BASE`。未根据网格结果改最终规则。")
    lines.append("")
    lines.append("## 2. 固定 10 个代码及名称")
    lines.append("")
    lines.append("| code | name |")
    lines.append("|---|---|")
    for code in FROZEN_UNIVERSE:
        lines.append(f"| {code} | {names[code]} |")
    lines.append("")
    lines.append("## 3. 最终冻结规则摘要")
    lines.append("")
    lines.append(f"- rule_id: `{rule['rule_id']}`")
    lines.append(f"- L={int(rule['L'])}，M={int(rule['M'])}，N={int(rule['N'])}，signal_freq={rule['signal_freq']}")
    lines.append(f"- 信号日：{rule['signal_date_rule']}")
    lines.append(f"- 成交日：{rule['execution_date_rule']}")
    lines.append(f"- 入选条件：{rule['condition']}")
    lines.append(f"- 排序：{rule['rank_rule']}")
    lines.append(f"- 权重：{rule['target_weight_rule']}")
    lines.append(f"- 空仓：allow_cash={rule['allow_cash']}，cash_return={rule['cash_return']}")
    lines.append(f"- 整手：lot_size={int(rule['lot_size'])}")
    lines.append(f"- 买入价：{rule['buy_price_rule']}；卖出价：{rule['sell_price_rule']}")
    lines.append(f"- 佣金：{rule['commission_rate']}，最低 {rule['commission_min']}；滑点 {rule['slippage']}；印花税 {rule['stamp_tax']}；过户费 {rule['transfer_fee']}")
    lines.append(f"- 拆分调整：{rule['split_adjust_rule']}")
    lines.append(f"- 估值：{rule['valuation_rule']}")
    lines.append(f"- 信号价：后复权收盘价；成交价：未复权开盘价")
    lines.append(f"- fee_case={rule['fee_case']}")
    lines.append("")
    lines.append("## 4. 回测区间与基准")
    lines.append("")
    lines.append(f"- 回测区间：{summary['start_date']} ~ {summary['end_date']}")
    lines.append("- 基准：sh000300 价格指数，不可交易")
    lines.append("- ETF 日线截止：2026-12-11")
    lines.append("")
    lines.append("## 5. 全样本结果摘要")
    lines.append("")
    lines.append(f"- final_nav={summary['final_nav']}")
    lines.append(f"- total_return={summary['total_return']}")
    lines.append(f"- annualized_return={summary['annualized_return']}")
    lines.append(f"- annual_vol={summary['annual_vol']}")
    lines.append(f"- max_drawdown={summary['max_drawdown']}")
    lines.append(f"- sharpe={summary['sharpe']}")
    lines.append(f"- calmar={summary['calmar']}")
    lines.append(f"- turnover={summary['turnover']}")
    lines.append(f"- n_trades={int(summary['n_trades'])}")
    lines.append(f"- avg_holdings={summary['avg_holdings']}")
    lines.append(f"- cash_ratio_avg={summary['cash_ratio_avg']}")
    lines.append(f"- benchmark_total_return={summary['benchmark_total_return']}")
    lines.append(f"- excess_total_return={excess}")
    lines.append("")
    lines.append("## 6. 分段结果")
    lines.append("")
    lines.append("Segment B 规格起点 2022-01-03 不是交易日，实际起点为 2022-01-04。")
    lines.append("")
    lines.append("| segment | start_date | end_date | n_trade_days | final_nav | total_return | annualized_return | annual_vol | max_drawdown | sharpe | calmar | turnover | n_trades | n_rebalance | avg_holdings | cash_ratio_avg | benchmark_total_return | excess_total_return | total_cost |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for _, r in segs.iterrows():
        lines.append(
            "| {segment} | {start_date} | {end_date} | {n_trade_days} | {final_nav} | {total_return} | {annualized_return} | {annual_vol} | {max_drawdown} | {sharpe} | {calmar} | {turnover} | {n_trades} | {n_rebalance} | {avg_holdings} | {cash_ratio_avg} | {benchmark_total_return} | {excess_total_return} | {total_cost} |".format(
                **{k: r[k] for k in segs.columns}
            )
        )
    lines.append("")
    lines.append("## 7. 分年结果")
    lines.append("")
    lines.append("| year | strategy_return | benchmark_return | excess_return | max_drawdown | avg_holdings | cash_ratio_avg | turnover | total_cost | n_trades | n_rebalance |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for _, r in yearly.iterrows():
        # year 读入后可能变成 2017.0，报告里写成整数年份。
        lines.append(
            "| {year} | {strategy_return} | {benchmark_return} | {excess_return} | {max_drawdown} | {avg_holdings} | {cash_ratio_avg} | {turnover} | {total_cost} | {n_trades} | {n_rebalance} |".format(
                year=int(r["year"]),
                strategy_return=r["strategy_return"],
                benchmark_return=r["benchmark_return"],
                excess_return=r["excess_return"],
                max_drawdown=r["max_drawdown"],
                avg_holdings=r["avg_holdings"],
                cash_ratio_avg=r["cash_ratio_avg"],
                turnover=r["turnover"],
                total_cost=r["total_cost"],
                n_trades=int(r["n_trades"]),
                n_rebalance=int(r["n_rebalance"]),
            )
        )
    lines.append("")
    lines.append(
        f"亏损年份：2018、2021、2022、2023、2024、2026。全样本最大回撤 max_drawdown={summary['max_drawdown']}。"
    )
    lines.append("")
    lines.append("## 8. 归因摘要")
    lines.append("")
    lines.append("| code | name | net_pnl | total_cost | contribution_to_total_return |")
    lines.append("|---|---|---|---|---|")
    for _, r in attr.iterrows():
        lines.append(
            f"| {r['code']} | {r['name']} | {r['net_pnl']} | {r['total_cost']} | {r['contribution_to_total_return']} |"
        )
    lines.append("")
    lines.append(f"- 费用合计 total_cost={cost['total_cost']}")
    lines.append(f"- total_commission={cost['total_commission']}")
    lines.append(f"- total_slippage={cost['total_slippage']}")
    lines.append(f"- split_adjust_count={int(cost['split_adjust_count'])}")
    lines.append(f"- sum(net_pnl)={float(attr['net_pnl'].sum())}")
    lines.append("")
    lines.append("## 9. 风险与回撤摘要")
    lines.append("")
    lines.append("前 5 大回撤：")
    lines.append("")
    lines.append("| episode_id | peak_date | trough_date | recovery_date | max_drawdown | peak_nav | trough_nav | days_to_trough | days_to_recovery |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    top5 = dd.head(5)
    for _, r in top5.iterrows():
        rec = "" if pd.isna(r["recovery_date"]) else r["recovery_date"]
        dtr = "" if pd.isna(r["days_to_recovery"]) else r["days_to_recovery"]
        lines.append(
            f"| {int(r['episode_id'])} | {r['peak_date']} | {r['trough_date']} | {rec} | {r['max_drawdown']} | {r['peak_nav']} | {r['trough_nav']} | {r['days_to_trough']} | {dtr} |"
        )
    lines.append("")
    lines.append("最大回撤 episode_id=1，peak=2021-02-10，trough=2025-04-07，recovery_date 为空，表示样本结束时尚未收复。")
    lines.append("")
    lines.append("## 10. 稳健性与费用敏感性摘要")
    lines.append("")
    lines.append(f"- 网格组合数={len(grid)}")
    lines.append(f"- 最终规则对应网格 combo_id=L120_M60_N3_M，Sharpe 排名={base_rank}")
    lines.append(f"- 网格最高 Sharpe：{best['combo_id']}，sharpe={best['sharpe']}，annualized_return={best['annualized_return']}，max_drawdown={best['max_drawdown']}")
    lines.append(f"- 网格最低 Sharpe：{worst['combo_id']}，sharpe={worst['sharpe']}，annualized_return={worst['annualized_return']}，max_drawdown={worst['max_drawdown']}")
    lines.append(f"- monthly median sharpe={monthly_med}")
    lines.append(f"- quarterly median sharpe={quarterly_med}")
    lines.append(f"- sharpe>0 组合数={n_sharpe_pos}；annualized_return>0 组合数={n_ann_pos}；excess_total_return>0 组合数={n_excess_pos}")
    lines.append("- 未根据网格结果改最终规则。最终规则仍为 FINAL_L120_M60_N3_M_BASE，不是 L240_M120_N2_M。")
    lines.append("")
    lines.append("| fee_case | final_nav | total_return | annualized_return | max_drawdown | sharpe | turnover | n_trades | total_cost |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for _, r in fee.iterrows():
        lines.append(
            f"| {r['fee_case']} | {r['final_nav']} | {r['total_return']} | {r['annualized_return']} | {r['max_drawdown']} | {r['sharpe']} | {r['turnover']} | {int(r['n_trades'])} | {r['total_cost']} |"
        )
    lines.append("")
    lines.append("## 11. 审计结论")
    lines.append("")
    lines.append(f"- final_audit_checks 项数={len(e_checks)}，全部 pass_flag={bool(e_checks['pass_flag'].astype(str).str.lower().isin(['true','1']).all())}")
    lines.append("- 交易/持仓/净值行数：385 / 6099 / 2414")
    lines.append("")
    lines.append("| check_name | expected | actual | pass_flag |")
    lines.append("|---|---|---|---|")
    for _, r in e_checks.iterrows():
        lines.append(f"| {r['check_name']} | {r['expected']} | {r['actual']} | {r['pass_flag']} |")
    lines.append("")
    lines.append("## 12. 交付文件清单")
    lines.append("")
    lines.append("见 `manifest.csv`。打包文件见 `final_deliverable.zip` 与 `final_deliverable_inventory.csv`。")
    lines.append("")
    lines.append("## 13. 已知限制")
    lines.append("")
    lines.append("- ETF 日线止于 2026-12-11。")
    lines.append("- 基准 sh000300 为价格指数，不可交易。")
    lines.append("- 未做模拟盘或实盘。")
    lines.append("- 信号使用 T 日收盘后信息，成交在下一交易日开盘，未使用未来信息。")
    lines.append("- 2026 年分年结果截至 2026-12-11，不是完整自然年。")
    lines.append("")
    path = F_OUT / "final_report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def pack_zip(zip_members: List[Tuple[str, Path]]) -> Path:
    """F4：打包指定文件。使用固定时间戳，便于哈希复算对照。"""
    zip_path = F_OUT / "final_deliverable.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, src in zip_members:
            info = zipfile.ZipInfo(filename=arcname, date_time=(2026, 12, 19, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, src.read_bytes())
    return zip_path


def build_inventory(zip_path: Path, expected_names: List[str]) -> pd.DataFrame:
    """核对 zip 内文件与清单是否一致。"""
    rows: List[Dict[str, Any]] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        names_in_zip = zf.namelist()
        for name in expected_names:
            in_zip = name in names_in_zip
            if not in_zip:
                rows.append({"file_name": name, "in_zip": False, "rows": "", "sha256": "", "pass_flag": False})
                continue
            data = zf.read(name)
            sha = hashlib.sha256(data).hexdigest()
            src = F_OUT / name if (F_OUT / name).exists() else None
            if src is None:
                # 既有 CSV 可能不在 F_OUT，按 F1 路径回查。
                for fname, _stage, path in F1_FILES:
                    if fname == name:
                        src = path
                        break
            src_sha = _sha256(src) if src is not None and src.exists() else ""
            if name.endswith(".csv"):
                # 行数按解压后的 CSV 数据行计。
                tmp = F_OUT / f"_zipcheck_{name}"
                tmp.write_bytes(data)
                n_rows, _n_cols = _csv_shape(tmp)
                tmp.unlink()
            else:
                n_rows = data.decode("utf-8").count("\n")
            ok = in_zip and sha == src_sha
            rows.append(
                {
                    "file_name": name,
                    "in_zip": True,
                    "rows": n_rows,
                    "sha256": sha,
                    "pass_flag": bool(ok),
                }
            )
        extra = [n for n in names_in_zip if n not in expected_names]
    inv = pd.DataFrame(rows)
    inv.attrs["extra"] = extra
    inv.attrs["n_zip"] = len(names_in_zip)
    return inv


def verify_zip(zip_path: Path, expected_names: List[str]) -> Dict[str, Any]:
    """解压核对文件数、名称与内容哈希。"""
    with zipfile.ZipFile(zip_path, "r") as zf:
        bad = zf.testzip()
        names = zf.namelist()
    return {
        "extractable": bad is None,
        "n_files": len(names),
        "names_match": names == expected_names or set(names) == set(expected_names),
        "zip_sha256": _sha256(zip_path),
    }


def main() -> None:
    F_OUT.mkdir(parents=True, exist_ok=True)
    fwd_before = core.snapshot_forward()
    hash_before = snapshot_existing()

    manifest = build_manifest()
    manifest.to_csv(F_OUT / "manifest.csv", index=False)

    repro = build_reproducibility()
    repro.to_csv(F_OUT / "reproducibility_check.csv", index=False)

    report_path = write_final_report()

    zip_members: List[Tuple[str, Path]] = [(name, path) for name, _stage, path in F1_FILES]
    zip_members.extend(
        [
            ("final_report.md", report_path),
            ("manifest.csv", F_OUT / "manifest.csv"),
            ("reproducibility_check.csv", F_OUT / "reproducibility_check.csv"),
        ]
    )
    expected_zip_names = [name for name, _src in zip_members]
    zip_path = pack_zip(zip_members)
    inventory = build_inventory(zip_path, expected_zip_names)
    extra = inventory.attrs.get("extra", [])
    n_zip = inventory.attrs.get("n_zip", 0)
    inventory.to_csv(F_OUT / "final_deliverable_inventory.csv", index=False)
    zip_info = verify_zip(zip_path, expected_zip_names)

    hash_after = snapshot_existing()
    existing_untouched = hash_before == hash_after
    fwd_after = core.snapshot_forward()
    forward_untouched = fwd_before == fwd_after

    report_text = report_path.read_text(encoding="utf-8")
    report_ok = all(
        token in report_text
        for token in [
            "## 1. 任务目标与边界",
            "## 2. 固定 10 个代码及名称",
            "## 3. 最终冻结规则摘要",
            "## 4. 回测区间与基准",
            "## 5. 全样本结果摘要",
            "## 6. 分段结果",
            "## 7. 分年结果",
            "## 8. 归因摘要",
            "## 9. 风险与回撤摘要",
            "## 10. 稳健性与费用敏感性摘要",
            "## 11. 审计结论",
            "## 12. 交付文件清单",
            "## 13. 已知限制",
            "1475206.7148004423",
            "-0.4385535389000985",
            "2018",
            "2021",
            "2022",
            "2023",
            "2024",
            "2026",
            "L240_M120_N2_M",
            "未根据网格结果改最终规则",
            "2022-01-04",
            "Paper=NO",
            "Live=NO",
        ]
    )
    # 最终规则不得写成网格最高 Sharpe 组合。
    report_rule_ok = "最终规则固定为 `FINAL_L120_M60_N3_M_BASE`" in report_text
    report_not_best_final = "最终规则仍为 FINAL_L120_M60_N3_M_BASE，不是 L240_M120_N2_M。" in report_text

    f_pass = bool(
        (manifest["check_status"] == "PASS").all()
        and len(manifest) == len(F1_FILES)
        and bool(repro["pass_flag"].all())
        and len(repro) == 20
        and report_ok
        and report_rule_ok
        and report_not_best_final
        and zip_info["extractable"]
        and zip_info["names_match"]
        and int(n_zip) == len(expected_zip_names)
        and bool(inventory["pass_flag"].all())
        and not extra
        and existing_untouched
        and forward_untouched
    )

    meta = {
        "f_pass": f_pass,
        "rule_id": RULE_ID,
        "paper": "NO",
        "live": "NO",
        "forward_untouched": forward_untouched,
        "existing_csv_untouched": existing_untouched,
        "manifest_rows": int(len(manifest)),
        "manifest_all_pass": bool((manifest["check_status"] == "PASS").all()),
        "repro_rows": int(len(repro)),
        "repro_all_pass": bool(repro["pass_flag"].all()),
        "repro_failed": repro.loc[~repro["pass_flag"], "check_name"].tolist(),
        "zip_sha256": zip_info["zip_sha256"],
        "zip_n_files": zip_info["n_files"],
        "zip_extractable": zip_info["extractable"],
        "inventory_all_pass": bool(inventory["pass_flag"].all()),
        "report_ok": report_ok and report_rule_ok and report_not_best_final,
        "failed_checks": [] if f_pass else ["see f_meta fields"],
    }
    core._write_json(F_OUT / "f_meta.json", meta)
    print(json.dumps(meta, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
