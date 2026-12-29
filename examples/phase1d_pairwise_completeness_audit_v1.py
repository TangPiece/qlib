#!/usr/bin/env python3
"""Stock_Direction_Phase1D_Pairwise_Completeness_Audit_v1

只读取既有 1D 执行产物，补齐 G1/G2 全部配对比较。
不重拟合、不重算预测指标、不重跑 Bootstrap、不跑 OOS。
反向配对的 CI 仅由已落盘 delta_ci 反号得到，因为 replicate 只保存抽样记录。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

PROJECT = "Market_Stock_Direction_TurningPoint_Research_v1"
SRC = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output") / PROJECT / "Stock_Direction_Phase1D_Execution_v1"
OUT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output") / PROJECT / "Stock_Direction_Phase1D_Pairwise_Completeness_Audit_v1"
FORWARD_ROOT = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1")
PARENT_GATE = SRC / "gate.json"
PARENT_LABELS = (
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output")
    / PROJECT
    / "Direction_Label_And_Data_Qualification_v1"
    / "labels"
    / "stock_direction_labels.parquet"
)
ECE_MAX = 0.10

# ChatGPT 指定必须展示的比较；同时保留原执行已报告的反向 G2 观察对
REQUESTED_PAIRS = (
    ("b1", "b0"),
    ("b2", "b0"),
    ("b3", "b0"),
    ("b1", "b2"),
    ("b1", "b3"),
    ("b2", "b3"),
)
ORIGINAL_G2_PAIRS = (
    ("b2", "b1"),
    ("b3", "b1"),
    ("b3", "b2"),
)


def _write_json(path: Path, obj: Any) -> None:
    """写 UTF-8 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def _sha256(path: Path) -> str:
    """分块计算文件 sha256。"""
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


def negate_ci(ci: Dict[str, float]) -> Dict[str, float]:
    """配对差值反号后，百分位区间对调并取负。"""
    return {
        "p025": -float(ci["p975"]),
        "p975": -float(ci["p025"]),
        "mean": -float(ci["mean"]),
    }


def get_delta(delta_ci: Dict[str, Any], challenger: str, baseline: str, metric: str) -> Tuple[Dict[str, float], str]:
    """优先取已存方向；缺失反向时由反号得到，不重跑 Bootstrap。"""
    key = f"{challenger}_minus_{baseline}_{metric}"
    if key in delta_ci:
        return {
            "p025": float(delta_ci[key]["p025"]),
            "p975": float(delta_ci[key]["p975"]),
            "mean": float(delta_ci[key]["mean"]),
        }, "stored"
    rev = f"{baseline}_minus_{challenger}_{metric}"
    if rev in delta_ci:
        return negate_ci(delta_ci[rev]), "reversed_from_existing_delta_ci"
    raise KeyError(key)


def frozen_status(point_better: bool, ece_ok: bool, ci_ok: bool, vs_b0: bool) -> str:
    """复用 1D 执行脚本的冻结判定，不改原始 Gate。"""
    if vs_b0:
        if point_better and ece_ok and ci_ok:
            return "PASS"
        if point_better:
            return "CONDITIONAL"
        return "FAIL"
    if point_better and ci_ok:
        return "PASS"
    if point_better:
        return "CONDITIONAL"
    return "FAIL"


def point_direction(p_ll: float, p_br: float) -> str:
    """点估计方向：LogLoss 与 Brier 必须同时更低才记为改善。"""
    if p_ll < 0 and p_br < 0:
        return "BOTH_BETTER"
    if p_ll > 0 and p_br > 0:
        return "BOTH_WORSE"
    return "MIXED"


def almost_equal(a: float, b: float, tol: float = 1e-12) -> bool:
    """浮点对账。"""
    return abs(float(a) - float(b)) <= tol


def ci_equal(a: Dict[str, float], b: Dict[str, float], tol: float = 1e-12) -> bool:
    """置信区间对账。"""
    return all(almost_equal(a[k], b[k], tol) for k in ("p025", "p975", "mean"))


def frozen_pair_record(detail: Dict[str, Any], task: str, challenger: str, baseline: str) -> Dict[str, Any] | None:
    """从原始 G1/配对记录取冻结判定；没有则返回 None。"""
    if baseline == "b0":
        return detail[task]["g1"][challenger]
    key = f"{challenger}_vs_{baseline}"
    return detail[task]["pairs"].get(key)


def main() -> None:
    """执行只读配对完整性审计。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audits").mkdir(parents=True, exist_ok=True)
    (OUT / "protocols").mkdir(parents=True, exist_ok=True)
    forward_before = snapshot_forward()
    gate_before = _sha256(PARENT_GATE)
    labels_before = _sha256(PARENT_LABELS) if PARENT_LABELS.exists() else None
    report_before = _sha256(SRC / "REPORT.md")
    detail_before = _sha256(SRC / "gates" / "g1_g3_detail.json")
    boot_before = _sha256(SRC / "metrics" / "bootstrap_valid_summary.json")
    metrics_before = _sha256(SRC / "metrics" / "period_metrics.json")

    metrics = json.loads((SRC / "metrics" / "period_metrics.json").read_text(encoding="utf-8"))
    boots = json.loads((SRC / "metrics" / "bootstrap_valid_summary.json").read_text(encoding="utf-8"))
    original_gate = json.loads(PARENT_GATE.read_text(encoding="utf-8"))
    detail = json.loads((SRC / "gates" / "g1_g3_detail.json").read_text(encoding="utf-8"))
    maps = json.loads((SRC / "models" / "baseline_maps.json").read_text(encoding="utf-8"))

    # D2 H=21 B0 三类概率；第三项为 Laplace 先验 FLAT
    d2_b0_h21 = maps["D2"]["21"]["b0"]
    d2_flat_prior = float(d2_b0_h21["probs"][2])

    tables: Dict[str, List[Dict[str, Any]]] = {}
    missing: List[Dict[str, Any]] = []
    reverse_used: List[Dict[str, Any]] = []
    reconcile_fail: List[Dict[str, Any]] = []

    for task in ("D1", "D2"):
        point = metrics[task]["21"]["valid"]["stock_day"]
        delta_ci = boots[task]["21"]["delta_ci"]
        rows: List[Dict[str, Any]] = []
        for challenger, baseline in REQUESTED_PAIRS + ORIGINAL_G2_PAIRS:
            try:
                ci_ll, src_ll = get_delta(delta_ci, challenger, baseline, "logloss")
                ci_br, src_br = get_delta(delta_ci, challenger, baseline, "brier")
            except KeyError as exc:
                missing.append({"task": task, "pair": f"{challenger}-{baseline}", "missing": str(exc)})
                continue
            if src_ll != "stored" or src_br != "stored":
                reverse_used.append(
                    {
                        "task": task,
                        "pair": f"{challenger}-{baseline}",
                        "logloss_src": src_ll,
                        "brier_src": src_br,
                    }
                )
            # 点估计只用已落盘指标做差，不从预测重算 LogLoss/Brier
            p_ll = float(point[challenger]["logloss"] - point[baseline]["logloss"])
            p_br = float(point[challenger]["brier"] - point[baseline]["brier"])
            point_better = p_ll < 0 and p_br < 0
            ece_ok = float(point[challenger]["ece"]) <= ECE_MAX
            ci_ok = ci_ll["p975"] < 0 and ci_br["p975"] < 0
            vs_b0 = baseline == "b0"
            derived_status = frozen_status(point_better, ece_ok, ci_ok, vs_b0)
            frozen = frozen_pair_record(detail, task, challenger, baseline)
            if frozen is not None:
                if frozen["status"] != derived_status:
                    reconcile_fail.append(
                        {
                            "task": task,
                            "pair": f"{challenger}-{baseline}",
                            "frozen": frozen["status"],
                            "derived": derived_status,
                        }
                    )
                if not almost_equal(frozen["delta_logloss_point"], p_ll) or not almost_equal(
                    frozen["delta_brier_point"], p_br
                ):
                    reconcile_fail.append(
                        {
                            "task": task,
                            "pair": f"{challenger}-{baseline}",
                            "reason": "point_delta_mismatch",
                        }
                    )
                if not ci_equal(frozen["delta_logloss_ci"], ci_ll) or not ci_equal(
                    frozen["delta_brier_ci"], ci_br
                ):
                    reconcile_fail.append(
                        {
                            "task": task,
                            "pair": f"{challenger}-{baseline}",
                            "reason": "ci_mismatch",
                        }
                    )
                status = frozen["status"]
                status_source = "original_frozen_record"
            else:
                status = derived_status
                status_source = "derived_from_existing_artifacts_same_frozen_rule"

            rec = {
                "pair": f"{challenger}-{baseline}",
                "challenger": challenger,
                "baseline": baseline,
                "requested_by_review": (challenger, baseline) in REQUESTED_PAIRS,
                "gate_family": "G1" if vs_b0 else "G2_PAIR",
                "status": status,
                "status_source": status_source,
                "point_direction": point_direction(p_ll, p_br),
                "point_better_logloss_and_brier": point_better,
                "ci_ok": ci_ok,
                "ece_ok": ece_ok,
                "logloss_delta_point": p_ll,
                "brier_delta_point": p_br,
                "logloss_delta_ci": ci_ll,
                "brier_delta_ci": ci_br,
                "logloss_ci_crosses_zero": ci_ll["p025"] <= 0 <= ci_ll["p975"],
                "brier_ci_crosses_zero": ci_br["p025"] <= 0 <= ci_br["p975"],
                "challenger_logloss": point[challenger]["logloss"],
                "baseline_logloss": point[baseline]["logloss"],
                "challenger_brier": point[challenger]["brier"],
                "baseline_brier": point[baseline]["brier"],
                "challenger_ece": point[challenger]["ece"],
                "ci_source_logloss": src_ll,
                "ci_source_brier": src_br,
                "n": point[challenger]["n"],
            }
            rows.append(rec)
        tables[task] = rows

    requested_ok = all(
        sum(1 for r in tables[t] if r["requested_by_review"]) == 6 for t in ("D1", "D2")
    )
    brier_ci_complete = all(
        r.get("brier_delta_ci") and "p025" in r["brier_delta_ci"] and "p975" in r["brier_delta_ci"]
        for t in ("D1", "D2")
        for r in tables[t]
        if r["requested_by_review"]
    )

    gate_after = _sha256(PARENT_GATE)
    labels_after = _sha256(PARENT_LABELS) if PARENT_LABELS.exists() else None
    forward_after = snapshot_forward()
    originals_unchanged = (
        gate_before == gate_after
        and labels_before == labels_after
        and report_before == _sha256(SRC / "REPORT.md")
        and detail_before == _sha256(SRC / "gates" / "g1_g3_detail.json")
        and boot_before == _sha256(SRC / "metrics" / "bootstrap_valid_summary.json")
        and metrics_before == _sha256(SRC / "metrics" / "period_metrics.json")
    )
    complete = requested_ok and brier_ci_complete and not missing and not reconcile_fail
    verdict = (
        "PASS"
        if complete and originals_unchanged and forward_before == forward_after and len(forward_before) > 0
        else "FAIL"
    )

    payload = {
        "package": "Stock_Direction_Phase1D_Pairwise_Completeness_Audit_v1",
        "source_package": "Stock_Direction_Phase1D_Execution_v1",
        "horizon": 21,
        "split": "validation",
        "metric_level": "stock_day",
        "recomputed_metrics": False,
        "reran_bootstrap": False,
        "retrained": False,
        "oos_executed": False,
        "replicate_files_contain_metrics": False,
        "reverse_ci_method": "negate_existing_delta_ci_percentiles",
        "original_artifacts_unchanged": originals_unchanged,
        "original_d1_verdict": original_gate["tasks"]["D1"]["verdict"],
        "original_d2_verdict": original_gate["tasks"]["D2"]["verdict"],
        "original_line_gates": {
            "D1": {
                "G1": original_gate["tasks"]["D1"]["G1"],
                "G2": original_gate["tasks"]["D1"]["G2"],
                "G2_reason": original_gate["tasks"]["D1"]["G2_reason"],
                "G3": original_gate["tasks"]["D1"]["G3"],
                "oos_evaluated": original_gate["tasks"]["D1"]["oos_evaluated"],
            },
            "D2": {
                "G1": original_gate["tasks"]["D2"]["G1"],
                "G2": original_gate["tasks"]["D2"]["G2"],
                "G2_reason": original_gate["tasks"]["D2"]["G2_reason"],
                "G3": original_gate["tasks"]["D2"]["G3"],
                "oos_evaluated": original_gate["tasks"]["D2"]["oos_evaluated"],
            },
        },
        "d2_train_relative_flat": 0,
        "d2_valid_relative_flat": 0,
        "d2_h21_b0_n": d2_b0_h21["n"],
        "d2_h21_b0_probs": d2_b0_h21["probs"],
        "d2_h21_b0_relative_flat_prob": d2_flat_prior,
        "d2_flat_probability_is_laplace_prior_only": True,
        "pairs_required_per_task": 6,
        "tables": tables,
        "missing": missing,
        "reverse_ci_from_existing": reverse_used,
        "reconcile_fail": reconcile_fail,
        "completeness_pass": complete,
        "forward_untouched": forward_before == forward_after and len(forward_before) > 0,
        "paper": False,
        "live": False,
        "verdict": verdict,
    }
    _write_json(OUT / "audits" / "pairwise_completeness.json", payload)
    _write_json(
        OUT / "gate.json",
        {
            "package": payload["package"],
            "verdict": verdict,
            "completeness_pass": complete,
            "recomputed_metrics": False,
            "reran_bootstrap": False,
            "retrained": False,
            "oos_executed": False,
            "original_results_unchanged": originals_unchanged,
            "d1_verdict_unchanged": original_gate["tasks"]["D1"]["verdict"],
            "d2_verdict_unchanged": original_gate["tasks"]["D2"]["verdict"],
            "d1_g2_unchanged": original_gate["tasks"]["D1"]["G2"],
            "d2_g2_unchanged": original_gate["tasks"]["D2"]["G2"],
            "d2_flat_probability_is_laplace_prior_only": True,
            "paper": False,
            "live": False,
            "forward_untouched": payload["forward_untouched"],
        },
    )

    protocol = """# Phase 1D Pairwise Completeness Audit Protocol v1

本包只核对既有 `Stock_Direction_Phase1D_Execution_v1` 产物。

## 允许

- 读取已落盘 Validation H=21 股票-日点估计
- 读取已落盘 paired bootstrap delta_ci
- 对缺失的反向配对，将已存 CI 反号：`[-p975, -p025]`
- 用已存点估计做差，得到 LogLoss / Brier 差值

## 禁止

- 重拟合 B0-B3
- 从预测文件重算 LogLoss / Brier / ECE
- 重跑 Bootstrap
- 运行 OOS
- 新增模型或特征
- 改写原始 D1/D2 Gate

## Gate

- PASS：D1/D2 各 6 组指定比较齐全，且均含 LogLoss 与 Brier 差值及 95% CI；原始结论可对账；Forward 未改
- FAIL：缺项、对账失败、或改动原始产物
"""
    (OUT / "protocols" / "Phase1D_Pairwise_Completeness_Audit_Protocol_v1.md").write_text(
        protocol, encoding="utf-8"
    )

    def fmt_row(rec: Dict[str, Any]) -> str:
        ll_ci = rec["logloss_delta_ci"]
        br_ci = rec["brier_delta_ci"]
        return (
            "| {pair} | {fam} | {ll:.6f} | [{ll_lo:.6f}, {ll_hi:.6f}] | {br:.6f} | "
            "[{br_lo:.6f}, {br_hi:.6f}] | {direction} | {status} | {src} |".format(
                pair=rec["pair"],
                fam=rec["gate_family"],
                ll=rec["logloss_delta_point"],
                ll_lo=ll_ci["p025"],
                ll_hi=ll_ci["p975"],
                br=rec["brier_delta_point"],
                br_lo=br_ci["p025"],
                br_hi=br_ci["p975"],
                direction=rec["point_direction"],
                status=rec["status"],
                src=rec["status_source"],
            )
        )

    lines = [
        "# Stock_Direction_Phase1D_Pairwise_Completeness_Audit_v1",
        "",
        f"- 总 Gate：**{verdict}**",
        "- 只读取既有 1D 产物；未重拟合、未重算预测指标、未重跑 Bootstrap、未跑 OOS",
        f"- 原始 D1/D2 结论保持：{original_gate['tasks']['D1']['verdict']} / {original_gate['tasks']['D2']['verdict']}",
        "- 线级 G2 仍为 FAIL，解释 `NO_DEMONSTRATED_INCREMENTAL_VALUE`",
        "- 反向配对 CI 由已存 delta_ci 反号得到；replicate 文件只保存抽样记录，不含逐次指标",
        "",
        "## D2 RELATIVE_FLAT",
        "",
        "- Train RELATIVE_FLAT=0；Validation RELATIVE_FLAT=0",
        f"- H=21 B0 三类概率：{d2_b0_h21['probs']}",
        f"- 其中 RELATIVE_FLAT 概率={d2_flat_prior:.12g}，仅为 Laplace 平滑先验 `(0+1)/(n+3)`",
        "- 该先验不代表训练或验证数据证明了 FLAT 类别的预测能力",
        "",
    ]
    for task in ("D1", "D2"):
        lines += [
            f"## {task} H=21 Validation 配对",
            "",
            "| 配对 | 族 | LogLoss 差值 | LogLoss 95% CI | Brier 差值 | Brier 95% CI | 点估计方向 | 冻结判定 | 判定来源 |",
            "|---|---|---:|---|---:|---|---|---|---|",
        ]
        for rec in tables[task]:
            lines.append(fmt_row(rec))
        lines.append("")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "verdict": verdict,
                "complete": complete,
                "reverse_n": len(reverse_used),
                "reconcile_fail": len(reconcile_fail),
                "missing": len(missing),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
