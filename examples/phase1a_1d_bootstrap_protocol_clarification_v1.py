#!/usr/bin/env python3
"""Market_Stock_Direction_Phase1A_1D_Bootstrap_Protocol_Clarification_v1

只冻结 Bootstrap 协议并核验 Forward / 父标签指纹。
不读评价标签做指标，不训练，不拟合基线，不计算预测指标。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

PROJECT = "Market_Stock_Direction_TurningPoint_Research_v1"
PACKAGE = "Market_Stock_Direction_Phase1A_1D_Bootstrap_Protocol_Clarification_v1"
ROOT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output") / PROJECT
OUT = ROOT / PACKAGE
PARENT_LABELS = ROOT / "Direction_Label_And_Data_Qualification_v1" / "labels"
FORWARD_ROOT = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1")
PROTOCOL = OUT / "protocols" / "Bootstrap_Protocol_v1.md"

# 前序已 PASS 包中的资格数字，本包只引用、不重跑审计
KNOWN_VALID_H21_MARKET_DAYS = 464
KNOWN_VALID_H21_STOCK_ROWS = 138911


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


def snapshot_parent_labels() -> Dict[str, str]:
    """只读记录父包方向标签指纹。"""
    names = (
        "market_direction_labels.parquet",
        "stock_direction_labels.parquet",
        "label_validation_report.json",
    )
    return {name: _sha256(PARENT_LABELS / name) for name in names}


def main() -> None:
    """落盘冻结规格并核验未改 Forward / 标签。"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audits").mkdir(parents=True, exist_ok=True)
    forward_before = snapshot_forward()
    labels_before = snapshot_parent_labels()
    protocol_text = PROTOCOL.read_text(encoding="utf-8")
    required_tokens = (
        "L(H) = H",
        "circular block bootstrap",
        "seed = 21",
        "B = 1000",
        "保留该日全部有效股票",
        "d_LogLoss_b",
    )
    missing = [tok for tok in required_tokens if tok not in protocol_text]
    labels_after = snapshot_parent_labels()
    forward_after = snapshot_forward()
    payload: Dict[str, Any] = {
        "package": PACKAGE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "protocol_file": "protocols/Bootstrap_Protocol_v1.md",
        "block_length_rule": "L(H)=H",
        "confirmatory_horizon": 21,
        "confirmatory_block_length": 21,
        "algorithm": "circular_block_bootstrap",
        "n_bootstrap": 1000,
        "seed": 21,
        "ci_level": 0.95,
        "ci_method": "paired_percentile_delta",
        "panel_1d_unit": "signal_date_keep_all_valid_stocks",
        "same_L_for_1a_and_1d": True,
        "independent_lines": ["1A", "1D-D1", "1D-D2"],
        "known_valid_h21_market_days": KNOWN_VALID_H21_MARKET_DAYS,
        "known_valid_h21_stock_rows": KNOWN_VALID_H21_STOCK_ROWS,
        "block_length_feasible_on_known_valid_days": KNOWN_VALID_H21_MARKET_DAYS >= 21,
        "protocol_tokens_missing": missing,
        "no_training": True,
        "no_baseline_fit": True,
        "no_prediction_metrics": True,
        "no_bootstrap_run": True,
        "paper": False,
        "live": False,
        "parent_labels_untouched": labels_before == labels_after,
        "forward_untouched": forward_before == forward_after and len(forward_before) > 0,
        "forward_n_files": len(forward_after),
        "forward_digest_note": "本包只比较执行前后指纹是否一致",
        "parent_label_sha256": labels_after,
    }
    (OUT / "audits" / "bootstrap_protocol_freeze.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps({
        "ok": missing == [] and payload["parent_labels_untouched"] and payload["forward_untouched"],
        "missing": missing,
        "forward_untouched": payload["forward_untouched"],
        "parent_labels_untouched": payload["parent_labels_untouched"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
