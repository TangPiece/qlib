#!/usr/bin/env python3
"""COST_V1_CA 独立测试：数据摸底 + 合成用例 +（若可用）真实抽样。

不改冻结 COST_V1 产物、不改 EP Forward、不训练 LightGBM、不调 AI Relay。
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent
ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
FORWARD_ROOT = ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
PYTHON = "/Users/900game/Desktop/ai/qlib/.venv/bin/python"
CN_DATA = Path.home() / ".qlib" / "qlib_data" / "cn_data"

sys.path.insert(0, str(ALPHALENS_EXAMPLES))

from portfolio_share_ledger import mark_equity, order_cost, rebalance_day_ledger  # noqa: E402
from portfolio_share_ledger_cost_v1_ca import (  # noqa: E402
    VERSION_TAG,
    CorporateActionEvent,
    CostV1CALedger,
    compare_with_without_ca_on_ex_div,
    probe_pit_corporate_action_data,
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def forward_fingerprint(root: Path) -> Dict[str, str]:
    """对 EP Forward 全树做 sha256，用于证明本包未改写。"""
    out: Dict[str, str] = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = _sha256(p)
    return out


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def test_cash_dividend_entitlement() -> Dict[str, Any]:
    """现金分红：登记日 entitlement；除权日持仓变化不影响应得现金。"""
    asset = "SYN001"
    record = pd.Timestamp("2024-06-10")
    ex = pd.Timestamp("2024-06-11")
    credit = pd.Timestamp("2024-06-11")  # 同日派息（合成）
    # A：登记日持有 1000，除权日前卖掉 → 仍应入账
    led_a = CostV1CALedger(
        0.0,
        [
            CorporateActionEvent(
                asset=asset,
                action_type="cash_dividend",
                record_date=record,
                ex_date=ex,
                cash_credit_date=credit,
                cash_div_per_share=0.5,
                event_id="A_div",
                source="synthetic",
            )
        ],
    )
    led_a.state.shares = {asset: 1000}
    led_a.record_eod(record, {asset: 10.0})
    led_a.state.shares = {}  # 登记日后清空持仓
    led_a.apply_ca_only(credit, {asset: 9.5})
    cash_a = float(sum(r["cash_in"] for r in led_a.state.ca_cash_rows))

    # B：登记日无持仓，除权日才买入 → 不应入账
    led_b = CostV1CALedger(
        10000.0,
        [
            CorporateActionEvent(
                asset=asset,
                action_type="cash_dividend",
                record_date=record,
                ex_date=ex,
                cash_credit_date=credit,
                cash_div_per_share=0.5,
                event_id="B_div",
                source="synthetic",
            )
        ],
    )
    led_b.record_eod(record, {asset: 10.0})  # 空仓快照
    led_b.state.shares = {asset: 1000}  # 除权日才持有
    led_b.apply_ca_only(credit, {asset: 9.5})
    cash_b = float(sum(r["cash_in"] for r in led_b.state.ca_cash_rows))

    # C：禁止「按当日持仓发钱」——即使当日持仓=1000，无登记日快照 entitlement=0
    assert cash_a == 500.0
    assert cash_b == 0.0
    return {
        "name": "cash_dividend_entitlement",
        "pass": cash_a == 500.0 and cash_b == 0.0,
        "sold_after_record_cash_in": cash_a,
        "bought_after_record_cash_in": cash_b,
        "expected": {"A": 500.0, "B": 0.0},
    }


def test_ex_div_continuity() -> Dict[str, Any]:
    """除息：有 CA 权益连续；无 CA 出现虚假亏损。"""
    r = compare_with_without_ca_on_ex_div(
        asset="SYN001",
        shares=1000,
        pre_ex_price=10.0,
        ex_price=9.5,
        cash_div_per_share=0.5,
        record_date=pd.Timestamp("2024-06-10"),
        ex_date=pd.Timestamp("2024-06-11"),
        cash_credit_date=pd.Timestamp("2024-06-11"),
    )
    ok = (
        abs(r["continuity_gap_with_ca"]) < 1e-9
        and abs(r["phantom_loss_without_ca"] - 500.0) < 1e-9
        and abs(r["cash_in"] - 500.0) < 1e-9
    )
    r["name"] = "ex_div_continuity"
    r["pass"] = bool(ok)
    return r


def test_bonus_share_adjust() -> Dict[str, Any]:
    """送转：股数按比例调整，市值在除权价下连续；无交易费用。"""
    asset = "SYN002"
    record = pd.Timestamp("2024-07-01")
    ex = pd.Timestamp("2024-07-02")
    # 10 送 10 → share_ratio=2；价从 20 → 10
    led = CostV1CALedger(
        0.0,
        [
            CorporateActionEvent(
                asset=asset,
                action_type="bonus",
                record_date=record,
                ex_date=ex,
                cash_credit_date=None,
                share_ratio=2.0,
                event_id="bonus_2x",
                source="synthetic",
            )
        ],
    )
    led.state.shares = {asset: 1000}
    led.record_eod(record, {asset: 20.0})
    eq_pre, _ = mark_equity(led.state.cash, led.state.shares, {asset: 20.0})
    led.apply_ca_only(ex, {asset: 10.0})
    eq_ex, _ = mark_equity(led.state.cash, led.state.shares, {asset: 10.0})
    sh = int(led.state.shares.get(asset, 0))
    fee = float(sum(r["commission"] + r["stamp_tax"] for r in led.state.ca_share_rows))
    ok = sh == 2000 and abs(eq_ex - eq_pre) < 1e-9 and fee == 0.0
    return {
        "name": "bonus_share_adjust",
        "pass": bool(ok),
        "shares_after": sh,
        "equity_pre": eq_pre,
        "equity_ex": eq_ex,
        "ca_fees": fee,
        "continuity_gap": abs(eq_ex - eq_pre),
    }


def test_split_adjust() -> Dict[str, Any]:
    """拆股：1 拆 2，股数×2，价÷2，权益连续。"""
    asset = "SYN003"
    record = pd.Timestamp("2024-08-01")
    ex = pd.Timestamp("2024-08-02")
    led = CostV1CALedger(
        100.0,
        [
            CorporateActionEvent(
                asset=asset,
                action_type="split",
                record_date=record,
                ex_date=ex,
                share_ratio=2.0,
                event_id="split_2",
                source="synthetic",
            )
        ],
    )
    led.state.shares = {asset: 500}
    led.record_eod(record, {asset: 40.0})
    eq_pre, _ = mark_equity(led.state.cash, led.state.shares, {asset: 40.0})
    led.apply_ca_only(ex, {asset: 20.0})
    eq_ex, _ = mark_equity(led.state.cash, led.state.shares, {asset: 20.0})
    ok = led.state.shares[asset] == 1000 and abs(eq_ex - eq_pre) < 1e-9
    return {
        "name": "split_adjust",
        "pass": bool(ok),
        "shares_after": led.state.shares[asset],
        "equity_pre": eq_pre,
        "equity_ex": eq_ex,
        "continuity_gap": abs(eq_ex - eq_pre),
    }


def test_costs_not_duplicated() -> Dict[str, Any]:
    """整手/佣金/印花税仅来自成交；CA 分录费用为 0。"""
    asset = "SYN004"
    dt = pd.Timestamp("2024-09-02")
    record = pd.Timestamp("2024-09-01")
    events = [
        CorporateActionEvent(
            asset=asset,
            action_type="cash_dividend",
            record_date=record,
            ex_date=dt,
            cash_credit_date=dt,
            cash_div_per_share=0.2,
            event_id="cost_div",
            source="synthetic",
        )
    ]
    led = CostV1CALedger(50_000.0, events)
    # 登记日建仓快照
    led.state.shares = {asset: 1000}
    led.record_eod(record, {asset: 10.0})
    # 调仓日：CA + 卖出 500
    day = led.rebalance(
        rebalance_id="rb1",
        dt=dt,
        target_weights={asset: 0.0},
        raw_open={asset: 9.8},
        apply_cost=True,
    )
    ca_fee = float(
        sum(r.get("commission", 0) + r.get("stamp_tax", 0) for r in led.state.ca_cash_rows)
        + sum(r.get("commission", 0) + r.get("stamp_tax", 0) for r in led.state.ca_share_rows)
    )
    trade_cost = float(day.get("sell_cost", 0) + day.get("buy_cost", 0))
    # 对照：同等卖出用原 COST_V1 费用
    _, day0, _, _ = rebalance_day_ledger(
        rebalance_id="rb0",
        equity=1000 * 9.8,
        cash=0.0,
        shares={asset: 1000},
        target_weights={asset: 0.0},
        raw_open={asset: 9.8},
        dt=dt,
        apply_cost=True,
    )
    ok = ca_fee == 0.0 and abs(trade_cost - float(day0["sell_cost"])) < 1e-9 and trade_cost > 0
    return {
        "name": "costs_not_duplicated",
        "pass": bool(ok),
        "ca_fees": ca_fee,
        "trade_cost_ca_ledger": trade_cost,
        "trade_cost_cost_v1_only": float(day0["sell_cost"]),
        "ca_cash_in": float(day.get("ca_cash_in", 0)),
    }


def test_cash_balance_continuity_across_ca() -> Dict[str, Any]:
    """公司行为前后：现金与总资产可对账（分红入账 + 市值变化）。"""
    asset = "SYN005"
    record = pd.Timestamp("2024-10-08")
    ex = pd.Timestamp("2024-10-09")
    led = CostV1CALedger(
        1000.0,
        [
            CorporateActionEvent(
                asset=asset,
                action_type="cash_dividend",
                record_date=record,
                ex_date=ex,
                cash_credit_date=ex,
                cash_div_per_share=1.0,
                event_id="cont_div",
                source="synthetic",
            )
        ],
    )
    led.state.shares = {asset: 200}
    led.record_eod(record, {asset: 15.0})
    cash_before = led.state.cash
    eq_before, _ = mark_equity(led.state.cash, led.state.shares, {asset: 15.0})
    led.apply_ca_only(ex, {asset: 14.0})
    cash_after = led.state.cash
    eq_after, _ = mark_equity(led.state.cash, led.state.shares, {asset: 14.0})
    ok = abs(cash_after - cash_before - 200.0) < 1e-9 and abs(eq_after - eq_before) < 1e-9
    return {
        "name": "cash_equity_continuity",
        "pass": bool(ok),
        "cash_before": cash_before,
        "cash_after": cash_after,
        "cash_delta": cash_after - cash_before,
        "equity_before": eq_before,
        "equity_after": eq_after,
        "equity_gap": abs(eq_after - eq_before),
    }


def test_separate_ledgers_preserved() -> Dict[str, Any]:
    """保留原始成交记录；CA 现金流/股数变化单独成表。"""
    asset = "SYN006"
    record = pd.Timestamp("2024-11-01")
    ex = pd.Timestamp("2024-11-04")
    led = CostV1CALedger(
        100_000.0,
        [
            CorporateActionEvent(
                asset=asset,
                action_type="bonus",
                record_date=record,
                ex_date=ex,
                share_ratio=1.5,
                event_id="sep_bonus",
                source="synthetic",
            )
        ],
    )
    # 调仓买入
    led.rebalance(
        rebalance_id="buy1",
        dt=record,
        target_weights={asset: 1.0},
        raw_open={asset: 10.0},
        apply_cost=True,
    )
    led.record_eod(record, {asset: 10.0})
    n_trades_before = len(led.state.trade_rows)
    led.apply_ca_only(ex, {asset: 10.0 / 1.5})
    frames = led.export_frames()
    ok = (
        n_trades_before > 0
        and len(led.state.trade_rows) == n_trades_before  # CA 不改写成交行
        and len(led.state.ca_share_rows) == 1
        and "trades" in frames
        and "ca_shares" in frames
    )
    return {
        "name": "separate_ledgers",
        "pass": bool(ok),
        "n_trade_rows": len(led.state.trade_rows),
        "n_ca_share_rows": len(led.state.ca_share_rows),
        "n_ca_cash_rows": len(led.state.ca_cash_rows),
    }


def attempt_real_sample() -> Dict[str, Any]:
    """真实抽样：本地无 PIT CA 日历则 BLOCKED，不得伪造事件。"""
    probe = probe_pit_corporate_action_data(CN_DATA, sample_n=500)
    if not probe["pit_corporate_action_calendar_available"]:
        return {
            "name": "real_sample_ca",
            "status": "BLOCKED",
            "pass": False,
            "reason": probe["reason"],
            "probe": probe,
        }
    # 预留：数据可用时在此加载真实事件并跑抽样对账
    return {
        "name": "real_sample_ca",
        "status": "SKIPPED_UNIMPLEMENTED_LOADER",
        "pass": False,
        "reason": "事件 bin 存在但加载器未实现",
        "probe": probe,
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    artifacts = OUT / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)

    fp_before = forward_fingerprint(FORWARD_ROOT)
    _write_json(artifacts / "forward_sha256_before.json", fp_before)

    probe = probe_pit_corporate_action_data(CN_DATA, sample_n=500)
    _write_json(artifacts / "pit_ca_data_probe.json", probe)

    synthetic_tests = [
        test_cash_dividend_entitlement(),
        test_ex_div_continuity(),
        test_bonus_share_adjust(),
        test_split_adjust(),
        test_costs_not_duplicated(),
        test_cash_balance_continuity_across_ca(),
        test_separate_ledgers_preserved(),
    ]
    real = attempt_real_sample()

    # 导出一份合成账本样例（含 trades / ca_*）
    sample_led = CostV1CALedger(
        100_000.0,
        [
            CorporateActionEvent(
                asset="SYN001",
                action_type="cash_dividend",
                record_date=pd.Timestamp("2024-06-10"),
                ex_date=pd.Timestamp("2024-06-11"),
                cash_credit_date=pd.Timestamp("2024-06-11"),
                cash_div_per_share=0.5,
                event_id="sample_div",
                source="synthetic",
            ),
            CorporateActionEvent(
                asset="SYN001",
                action_type="bonus",
                record_date=pd.Timestamp("2024-06-20"),
                ex_date=pd.Timestamp("2024-06-21"),
                share_ratio=1.2,
                event_id="sample_bonus",
                source="synthetic",
            ),
        ],
    )
    sample_led.rebalance(
        rebalance_id="s0",
        dt=pd.Timestamp("2024-06-03"),
        target_weights={"SYN001": 1.0},
        raw_open={"SYN001": 10.0},
    )
    sample_led.record_eod(pd.Timestamp("2024-06-10"), {"SYN001": 10.0})
    sample_led.apply_ca_only(pd.Timestamp("2024-06-11"), {"SYN001": 9.5})
    sample_led.record_eod(pd.Timestamp("2024-06-11"), {"SYN001": 9.5})
    sample_led.record_eod(pd.Timestamp("2024-06-20"), {"SYN001": 12.0})
    sample_led.apply_ca_only(pd.Timestamp("2024-06-21"), {"SYN001": 10.0})
    sample_led.record_eod(pd.Timestamp("2024-06-21"), {"SYN001": 10.0})
    frames = sample_led.export_frames()
    for name, df in frames.items():
        path = artifacts / f"synthetic_ledger_{name}.csv"
        df.to_csv(path, index=False)

    # 无 CA vs 有 CA 对账表
    cont = next(t for t in synthetic_tests if t["name"] == "ex_div_continuity")
    recon = pd.DataFrame(
        [
            {
                "scenario": "without_ca",
                "equity_pre_ex": cont["equity_pre_ex"],
                "equity_ex": cont["equity_ex_without_ca"],
                "gap_vs_pre": cont["phantom_loss_without_ca"],
            },
            {
                "scenario": "with_ca",
                "equity_pre_ex": cont["equity_pre_ex"],
                "equity_ex": cont["equity_ex_with_ca"],
                "gap_vs_pre": cont["continuity_gap_with_ca"],
            },
        ]
    )
    recon.to_csv(artifacts / "ex_div_continuity_reconciliation.csv", index=False)

    fp_after = forward_fingerprint(FORWARD_ROOT)
    _write_json(artifacts / "forward_sha256_after.json", fp_after)
    forward_untouched = fp_before == fp_after and len(fp_before) > 0

    syn_pass = all(bool(t.get("pass")) for t in synthetic_tests)
    data_ok = bool(probe.get("pit_corporate_action_calendar_available"))
    real_ok = real.get("status") == "PASS" and bool(real.get("pass"))

    checks = [
        {
            "id": "pit_ca_calendar_available",
            "status": "PASS" if data_ok else "FAIL",
            "detail": probe.get("reason"),
        },
        {
            "id": "synthetic_cash_dividend_entitlement",
            "status": "PASS" if synthetic_tests[0]["pass"] else "FAIL",
            "detail": synthetic_tests[0],
        },
        {
            "id": "synthetic_ex_div_continuity",
            "status": "PASS" if cont["pass"] else "FAIL",
            "detail": {
                "continuity_gap_with_ca": cont["continuity_gap_with_ca"],
                "phantom_loss_without_ca": cont["phantom_loss_without_ca"],
            },
        },
        {
            "id": "synthetic_bonus_split_share_adjust",
            "status": "PASS"
            if synthetic_tests[2]["pass"] and synthetic_tests[3]["pass"]
            else "FAIL",
            "detail": {"bonus": synthetic_tests[2], "split": synthetic_tests[3]},
        },
        {
            "id": "costs_not_duplicated",
            "status": "PASS" if synthetic_tests[4]["pass"] else "FAIL",
            "detail": synthetic_tests[4],
        },
        {
            "id": "cash_equity_continuity",
            "status": "PASS" if synthetic_tests[5]["pass"] else "FAIL",
            "detail": synthetic_tests[5],
        },
        {
            "id": "separate_trade_and_ca_ledgers",
            "status": "PASS" if synthetic_tests[6]["pass"] else "FAIL",
            "detail": synthetic_tests[6],
        },
        {
            "id": "real_sample_ca",
            "status": real.get("status", "FAIL"),
            "detail": real.get("reason"),
        },
        {
            "id": "forward_untouched",
            "status": "PASS" if forward_untouched else "FAIL",
            "detail": {"n_files": len(fp_before), "changed": not forward_untouched},
        },
        {
            "id": "frozen_cost_v1_untouched_by_design",
            "status": "PASS",
            "detail": "旁路模块 portfolio_share_ledger_cost_v1_ca.py；未修改 portfolio_share_ledger.py",
        },
        {
            "id": "paper_live_off",
            "status": "PASS",
            "detail": {"paper": False, "live": False},
        },
    ]

    # 数据缺口 → 总裁决 BLOCKED（合成逻辑可 PASS，但不得宣称生产可用）
    if not data_ok:
        verdict = "BLOCKED"
    elif not syn_pass or not forward_untouched or not real_ok:
        verdict = "FAIL"
    else:
        verdict = "PASS"

    gate = {
        "package": "COST_V1_CA",
        "version_tag": VERSION_TAG,
        "cost_v1_ca_verdict": verdict,
        "checks": checks,
        "forward_untouched": forward_untouched,
        "paper": False,
        "live": False,
        "pit_corporate_action_data_available": data_ok,
        "synthetic_all_pass": syn_pass,
        "module_path": str(ALPHALENS_EXAMPLES / "portfolio_share_ledger_cost_v1_ca.py"),
        "cost_v1_ssot_path": str(ALPHALENS_EXAMPLES / "portfolio_share_ledger.py"),
        "output_dir": str(OUT),
        "blockers": []
        if data_ok
        else [
            "本地 cn_data 无 PIT 公司行为事件日历（登记日/除权日/每股派息/送转比例）",
            "仅有 dividend_yield / $factor，禁止静默伪造 CA",
        ],
        "open_questions": [
            "现金分红税率口径（税前 vs 个人/机构税后）待冻结",
            "派息日与除权日分离时，盯市连续性报告窗口如何对齐 H00300",
            "送转后非整手持仓与后续 COST_V1 整手卖出的零股处理规则待冻结",
        ],
    }
    _write_json(OUT / "gate.json", gate)
    _write_json(
        artifacts / "test_results.json",
        {"synthetic": synthetic_tests, "real": real, "probe": probe, "verdict": verdict},
    )

    # Implementation / Test 报告
    impl = "\n".join(
        [
            "# COST_V1_CA Implementation Report",
            "",
            f"- package: `COST_V1_CA`",
            f"- version_tag: `{VERSION_TAG}`",
            f"- cost_v1_ca_verdict: **{verdict}**",
            f"- paper: `false` / live: `false`",
            f"- forward_untouched: `{forward_untouched}`",
            f"- pit_corporate_action_data_available: `{data_ok}`",
            "",
            "## 目标",
            "",
            "在冻结 COST_V1（佣金/印花税/整手/先卖后买）之上新增公司行为层，版本号 COST_V1_CA，与旧账本并存。",
            "",
            "## 代码路径",
            "",
            f"- 旁路模块：`{ALPHALENS_EXAMPLES / 'portfolio_share_ledger_cost_v1_ca.py'}`",
            f"- COST_V1 SSOT（只读复用）：`{ALPHALENS_EXAMPLES / 'portfolio_share_ledger.py'}`",
            f"- 本包测试入口：`{OUT / 'run_cost_v1_ca_tests.py'}`",
            f"- 输出目录：`{OUT}`",
            "",
            "## 公司行为层设计",
            "",
            "| 项 | 规则 |",
            "|---|---|",
            "| 现金分红 entitlement | **权益登记日收盘持仓** |",
            "| 现金入账日 | 事件字段 `cash_credit_date`（派息日），可与除权日不同 |",
            "| 禁止项 | 不得在除权日对「当前持仓」一律发钱 |",
            "| 送转/拆股 | `ex_date` 开盘前 `shares = floor(shares * share_ratio)` |",
            "| 费用 | CA 分录 commission/stamp=0；买卖仍走 COST_V1 `order_cost` |",
            "| 分录 | `trades` / `ca_cash` / `ca_shares` / `daily` 分表 |",
            "",
            "## 数据摸底",
            "",
            f"- cn_data：`{CN_DATA}`",
            f"- 抽样 instruments：`{probe.get('sampled_instruments')}`",
            f"- 事件 bin 命中：`{json.dumps(probe.get('required_event_bins'), ensure_ascii=False)}`",
            f"- 代理字段（样本）：`{probe.get('proxy_fields_on_sample')}`",
            f"- 结论：{probe.get('reason')}",
            "",
            "### 候选数据源（未接入，未伪造）",
            "",
        ]
        + [f"- **{c['id']}**：{c['desc']}" for c in probe.get("candidate_sources", [])]
        + [
            "",
            "## 未做事项（边界）",
            "",
            "- 未修改 `portfolio_share_ledger.py` / 已冻结 Qlib_Model_Trading_Qualification_v1 ledger",
            "- 未改 EP Forward journal/meta",
            "- 未做 LightGBM 训练 / P3 正式交易资格 / Paper / Live",
            "- 未调用 AI Relay",
            "- 真实市场 CA 抽样：因数据缺口 **BLOCKED**",
            "",
            "## 阻塞与根因",
            "",
            f"- verdict=`{verdict}`",
            "- 根因：本地缺少可追溯 PIT 公司行为事件日历；合成用例仅验证逻辑，不能替代真实数据验收",
            "",
        ]
    )
    (OUT / "COST_V1_CA_Implementation_Report.md").write_text(impl + "\n", encoding="utf-8")

    test_lines: List[str] = [
        "# COST_V1_CA Test Report",
        "",
        f"- cost_v1_ca_verdict: **{verdict}**",
        f"- synthetic_all_pass: `{syn_pass}`",
        f"- real_sample: `{real.get('status')}`",
        f"- forward_untouched: `{forward_untouched}`",
        "",
        "## 合成用例结果",
        "",
        "| 用例 | PASS | 关键数字 |",
        "|---|---|---|",
    ]
    for t in synthetic_tests:
        key_nums = {k: t[k] for k in t if k not in ("name", "pass", "ca_cash_rows", "probe", "detail")}
        # 压缩展示
        brief = {k: key_nums[k] for k in list(key_nums)[:6]}
        test_lines.append(f"| {t['name']} | {t['pass']} | `{brief}` |")

    test_lines += [
        "",
        "## 除息日无 CA vs 有 CA",
        "",
        f"- equity_pre_ex: `{cont['equity_pre_ex']}`",
        f"- equity_ex_without_ca: `{cont['equity_ex_without_ca']}`（虚假亏损 `{cont['phantom_loss_without_ca']}`）",
        f"- equity_ex_with_ca: `{cont['equity_ex_with_ca']}`（连续性缺口 `{cont['continuity_gap_with_ca']}`）",
        f"- cash_in: `{cont['cash_in']}`",
        "",
        "## 真实抽样",
        "",
        f"- status: **{real.get('status')}**",
        f"- reason: {real.get('reason')}",
        "",
        "## 产物",
        "",
        f"- `gate.json`",
        f"- `artifacts/pit_ca_data_probe.json`",
        f"- `artifacts/test_results.json`",
        f"- `artifacts/synthetic_ledger_*.csv`",
        f"- `artifacts/ex_div_continuity_reconciliation.csv`",
        f"- `artifacts/forward_sha256_before.json` / `after.json`",
        "",
        "## Gate checks 摘要",
        "",
    ]
    for c in checks:
        test_lines.append(f"- **{c['id']}**: {c['status']}")

    (OUT / "COST_V1_CA_Test_Report.md").write_text("\n".join(test_lines) + "\n", encoding="utf-8")

    print(json.dumps({"verdict": verdict, "synthetic_all_pass": syn_pass, "data_ok": data_ok}, ensure_ascii=False))
    return 0 if syn_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
