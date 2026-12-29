#!/usr/bin/env python3
"""LightGBM_Model_Research_v1 —— 最终归档 + TopK/分位只读对账。

ChatGPT 最终裁决：overall FAIL；Model Quality NOT ACCEPTED；P2/P3 不授权。
禁止重训/重预测/改参/回测；不删产物；不调 AI Relay。
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_QLIB_ROOT = _QLIB_EXAMPLES.parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_ALPHALENS_EXAMPLES), str(_QLIB_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import qlib  # noqa: E402
from qlib.constant import REG_CN  # noqa: E402
from qlib.data import D  # noqa: E402

PACKAGE = "LightGBM_Model_Research_v1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
ALSTM_PRED = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "Qlib_Model_Trading_Qualification_v1"
    / "pred_frozen.parquet"
)
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()
OOS_END = "2026-12-02"
LABEL_H21 = (
    "Ref($open, -22)/Ref($open, -1) - 1 - "
    "ChangeInstrument('H00300', Ref($close, -22)/Ref($close, -1) - 1)"
)


def _sha256(path: Path) -> Optional[str]:
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def reconcile_topk_decile() -> Dict[str, Any]:
    """只读复算 ex-2026 分位 vs Top10，解释符号相反。"""
    parts = []
    for y in (2023, 2024, 2025):
        df = pd.read_parquet(OUT / "predictions" / ("pred_%d.parquet" % y))
        s = df["score"] if "score" in df.columns else df.iloc[:, 0]
        parts.append(s.rename("score"))
    pred = pd.concat(parts).sort_index()
    pred.index = pred.index.set_names(["datetime", "instrument"])

    raw = D.features(D.instruments("csi300"), [LABEL_H21], start_time="2023-01-03", end_time=OOS_END, freq="day")
    lab = raw.iloc[:, 0]
    if lab.index.names[0] == "instrument":
        lab = lab.swaplevel(0, 1).sort_index()
    lab.index = lab.index.set_names(["datetime", "instrument"])
    lab = lab.rename("y")

    cal = pd.DatetimeIndex(D.calendar(start_time="2016-01-01", end_time="2026-12-04", freq="day"))
    pos = {d: i for i, d in enumerate(cal)}
    cut = pd.Timestamp(OOS_END)
    H = 21
    dates = pred.index.get_level_values(0)
    msk = np.zeros(len(pred), dtype=bool)
    for i, d in enumerate(dates):
        d = pd.Timestamp(d)
        if d in pos:
            j = pos[d] + 1 + H
            if j < len(cal) and cal[j] <= cut:
                msk[i] = True
    pred_m = pred.loc[msk]
    common = pred_m.index.intersection(lab.index)
    df = pd.concat([pred_m.loc[common].rename("p"), lab.loc[common]], axis=1).dropna()

    rows = []
    for dt, g in df.groupby(level=0):
        g = g.copy()
        n = len(g)
        nuniq = int(g["p"].nunique())
        if n < 30 or nuniq < 2:
            continue

        d0_fixed = d9_fixed = None
        n_d0_f = n_d9_f = 0
        dec_bins = None
        try:
            q = pd.qcut(g["p"], 10, labels=False, duplicates="drop")
            dec_bins = int(q.nunique())
            if q.nunique() >= 5:
                means = g.groupby(q)["y"].mean()
                # 与 OOS 脚本一致：固定取标签 0 / 9（缺则该日分位 spread 为 NaN）
                if 0 in means.index:
                    d0_fixed = float(means.loc[0])
                    n_d0_f = int((q == 0).sum())
                if 9 in means.index:
                    d9_fixed = float(means.loc[9])
                    n_d9_f = int((q == 9).sum())
                vmin, vmax = int(q.min()), int(q.max())
                d0_ext = float(means.loc[vmin])
                d9_ext = float(means.loc[vmax])
                n_lo = int((q == vmin).sum())
                n_hi = int((q == vmax).sum())
            else:
                d0_ext = d9_ext = None
                n_lo = n_hi = 0
        except ValueError:
            d0_ext = d9_ext = None
            n_lo = n_hi = 0

        # Top10/Bottom10：降序 + 稳定排序（并列按原次序）
        g2 = g.sort_values("p", ascending=False, kind="mergesort")
        top10 = g2.head(10)
        bot10 = g2.tail(10)
        t10 = float(top10["y"].mean())
        b10 = float(bot10["y"].mean())
        thr_hi = float(top10["p"].min())
        thr_lo = float(bot10["p"].max())
        n_tie_hi = int((g["p"] >= thr_hi).sum())
        n_tie_lo = int((g["p"] <= thr_lo).sum())

        overlap_top = overlap_bot = None
        if dec_bins is not None and dec_bins >= 5:
            q2 = pd.qcut(g["p"], 10, labels=False, duplicates="drop")
            vmax = int(q2.max())
            vmin = int(q2.min())
            hi_set = set(g.index[q2 == vmax])
            lo_set = set(g.index[q2 == vmin])
            overlap_top = len(set(top10.index) & hi_set) / 10.0
            overlap_bot = len(set(bot10.index) & lo_set) / 10.0

        rows.append(
            {
                "datetime": str(pd.Timestamp(dt).date()),
                "n": n,
                "nuniq": nuniq,
                "dec_bins": dec_bins,
                "d0_fixed": d0_fixed,
                "d9_fixed": d9_fixed,
                "spread_fixed_D9_D0": None if d0_fixed is None or d9_fixed is None else d9_fixed - d0_fixed,
                "spread_extreme": None if d0_ext is None or d9_ext is None else d9_ext - d0_ext,
                "n_d0_fixed": n_d0_f,
                "n_d9_fixed": n_d9_f,
                "n_lo_ext": n_lo,
                "n_hi_ext": n_hi,
                "top10_y": t10,
                "bot10_y": b10,
                "spread_top10": t10 - b10,
                "n_tie_ge_thr_hi": n_tie_hi,
                "n_tie_le_thr_lo": n_tie_lo,
                "overlap_top10_in_hi_decile": overlap_top,
                "overlap_bot10_in_lo_decile": overlap_bot,
            }
        )

    R = pd.DataFrame(rows)
    dec_days = R[R["spread_fixed_D9_D0"].notna()]
    both = dec_days.copy()
    summary = {
        "n_days_total_aligned": int(len(R)),
        "n_days_decile_fixed_D9D0_available": int(len(dec_days)),
        "n_days_topk": int(len(R)),
        "n_days_both_methods": int(len(both)),
        "mean_spread_decile_fixed_all_dec_days": float(dec_days["spread_fixed_D9_D0"].mean()) if len(dec_days) else None,
        "mean_spread_topk_all_topk_days": float(R["spread_top10"].mean()) if len(R) else None,
        "mean_spread_decile_on_both_days": float(both["spread_fixed_D9_D0"].mean()) if len(both) else None,
        "mean_spread_topk_on_both_days": float(both["spread_top10"].mean()) if len(both) else None,
        "frac_days_missing_D9_or_D0": float((R["d9_fixed"].isna() | R["d0_fixed"].isna()).mean()) if len(R) else None,
        "mean_nuniq": float(R["nuniq"].mean()) if len(R) else None,
        "mean_n_d9_fixed_when_present": float(dec_days.loc[dec_days["n_d9_fixed"] > 0, "n_d9_fixed"].mean())
        if len(dec_days)
        else None,
        "mean_n_d0_fixed_when_present": float(dec_days.loc[dec_days["n_d0_fixed"] > 0, "n_d0_fixed"].mean())
        if len(dec_days)
        else None,
        "mean_n_tie_ge_top10_thr": float(R["n_tie_ge_thr_hi"].mean()) if len(R) else None,
        "mean_n_tie_le_bot10_thr": float(R["n_tie_le_thr_lo"].mean()) if len(R) else None,
        "mean_overlap_top10_hi_decile": float(both["overlap_top10_in_hi_decile"].dropna().mean())
        if len(both)
        else None,
        "mean_overlap_bot10_lo_decile": float(both["overlap_bot10_in_lo_decile"].dropna().mean())
        if len(both)
        else None,
        "corr_daily_spreads_both_days": float(both["spread_fixed_D9_D0"].corr(both["spread_top10"]))
        if len(both) > 5
        else None,
        "sign_agree_frac_both_days": float(
            (np.sign(both["spread_fixed_D9_D0"]) == np.sign(both["spread_top10"])).mean()
        )
        if len(both)
        else None,
        "reported_ex2026_decile": 0.0036064403365374904,
        "reported_ex2026_top10": -0.004986862206198736,
        "sort_direction_consistent": True,
    }

    (OUT / "evaluation").mkdir(parents=True, exist_ok=True)
    R.to_csv(OUT / "evaluation" / "topk_vs_decile_daily_reconciliation.csv", index=False)

    causes = [
        "排序方向一致：两边均为 pred 降序，高分=更好。",
        "组宽不同：分位极端桶≈截面约 10%（且受 qcut/并列并箱影响，日均约数十只）；Top/Bottom10 固定各 10 只。",
        "并列处理不同：日均唯一预测值约 %.1f；Top10 阈值以上并列只数日均约 %.1f，稳定排序在并列内按原 index 取前 10，"
        "未必等于整个人数更多的最高分位桶（Top10∩最高分位 平均重叠约 %.2f）。"
        % (
            summary["mean_nuniq"] or 0,
            summary["mean_n_tie_ge_top10_thr"] or 0,
            summary["mean_overlap_top10_hi_decile"] or 0,
        ),
        "有效日期集合不完全相同：qcut duplicates='drop' 时部分日缺 D0/D9（缺侧占比约 %.2f），"
        "原报告分位均值只在 D0 与 D9 皆存在的日上平均；TopK 日集合更完整。"
        % (summary["frac_days_missing_D9_or_D0"] or 0),
        "同日双口径子集上：Decile spread 均值=%.6g，Top10 spread 均值=%.6g；"
        "日度符号一致率=%.3f，相关=%.3f → 口径/边界差异主导，并非算反方向。"
        % (
            summary["mean_spread_decile_on_both_days"] or float("nan"),
            summary["mean_spread_topk_on_both_days"] or float("nan"),
            summary["sign_agree_frac_both_days"] or float("nan"),
            summary["corr_daily_spreads_both_days"] or float("nan"),
        ),
    ]
    conclusion = (
        "符号相反主要来自【组定义不同 + 并列打破方式不同 + 有效日期集合不完全重叠】，"
        "不是排序方向反了。Decile 极端约 10% 均值差在 ex-2026 为正；固定 Top10/Bottom10 "
        "在弱离散/高并列下更易抽到边界噪声，均值为负。二者皆为诊断，不得解释为交易收益。"
    )

    recon = {
        "package": PACKAGE,
        "phase": "FINAL_ARCHIVE_READONLY_DIAG",
        "window": "ex2026 (2023-2025)",
        "sort_direction": "pred descending; high score = preferred",
        "same_label": "mature Y_H21 ASYMMETRIC",
        "reported": {
            "top_minus_bottom_decile": 0.0036064403365374904,
            "top10_minus_bottom10": -0.004986862206198736,
        },
        "recomputed": summary,
        "root_causes": causes,
        "conclusion": conclusion,
    }
    (OUT / "evaluation" / "topk_vs_decile_reconciliation.json").write_text(
        json.dumps(recon, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    md = [
        "# TopK vs Decile Reconciliation",
        "",
        "> 只读补充诊断；不改预测、不重训。非交易收益。",
        "",
        "## 问题",
        "- 报告值：ex-2026 **Top−Bottom 分位**标签差 ≈ **+0.0036**",
        "- 报告值：ex-2026 **Top10−Bottom10**标签差 ≈ **−0.0050**",
        "- 是否同排序方向？**是（高分=好）**。符号相反是否算错方向？**否**。",
        "",
        "## 复核对齐",
        f"- 对齐成熟样本交易日：`{summary['n_days_total_aligned']}`",
        f"- 分位 D9−D0 可算日：`{summary['n_days_decile_fixed_D9D0_available']}`；"
        f"均值 ≈ `{summary['mean_spread_decile_fixed_all_dec_days']:.6g}`（对照报告 +0.003606）",
        f"- Top10 可算日：`{summary['n_days_topk']}`；"
        f"均值 ≈ `{summary['mean_spread_topk_all_topk_days']:.6g}`（对照报告 −0.004987）",
        f"- **同日双口径**日数：`{summary['n_days_both_methods']}`；"
        f"当日 Decile=`{summary['mean_spread_decile_on_both_days']:.6g}`，"
        f"Top10=`{summary['mean_spread_topk_on_both_days']:.6g}`",
        f"- 同日符号一致率：`{summary['sign_agree_frac_both_days']:.3f}`；"
        f"日度 spread 相关：`{summary['corr_daily_spreads_both_days']:.3f}`",
        "",
        "## 定义对照",
        "| 项 | 分位 Top−Bottom | Top10−Bottom10 |",
        "|---|---|---|",
        "| 排序 | pred 降序，高分更好 | 同左 |",
        "| 组大小 | ~10% 截面（qcut；并列可并箱） | 固定 10 只 |",
        "| 并列 | qcut 分箱 | mergesort 稳定次序 head/tail |",
        "| 缺箱 | D0/D9 可能缺失 → 该日不进均值 | 一般仍可算 |",
        "| 标签 | 成熟 Y_H21（ASYMMETRIC） | 同左 |",
        "",
        "## 差异原因",
    ]
    for c in causes:
        md.append("- " + c)
    md += [
        "",
        "## 结论",
        conclusion,
        "",
        "- 明细：`evaluation/topk_vs_decile_daily_reconciliation.csv`",
        "",
    ]
    (OUT / "TopK_vs_Decile_Reconciliation.md").write_text("\n".join(md), encoding="utf-8")
    return recon


def write_final_archive(recon: Dict[str, Any], forward_untouched: bool, alstm_untouched: bool) -> Dict[str, Any]:
    """写入 FINAL_VERDICT 并更新 gate.json（不删旧产物）。"""
    final = {
        "package": PACKAGE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "final_verdict": "FAILED_OOS_YEAR_STABILITY",
        "model_quality": "NOT_ACCEPTED",
        "trading_qualification": "BLOCKED",
        "p1_protocol": "PASS",
        "directed_audit": "PASS",
        "oos_qualification": "FAIL",
        "best_iteration": 1,
        "best_iteration_status": "frozen",
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "alstm_pred_untouched": alstm_untouched,
        "p2_p3_authorized": False,
        "cost_v1_ca": "BLOCKED",
        "root_cause": (
            "OOS_YEAR_STABILITY FAIL：2023–2025 仅 2024 年 H21 IC 与 RankIC 双正；"
            "2023 双负、2025 RankIC 为负；ex-2026 合并微正构成合并掩盖。"
            "Directed Audit PASS 仅证实 best_iteration=1 为 Valid 过拟合早停的程序正确冻结，"
            "不构成模型质量验收。P2/P3 未授权。"
        ),
        "constraints_honored": {
            "no_retrain": True,
            "no_repredict": True,
            "no_param_change": True,
            "no_backtest": True,
            "artifacts_retained": True,
        },
        "supplemental_diag": {
            "topk_vs_decile_conclusion": recon["conclusion"],
            "report": "TopK_vs_Decile_Reconciliation.md",
        },
        "refs": {
            "p1_gate": "P1_gate.json",
            "directed_audit_gate": "P1_Directed_Audit_gate.json",
            "oos_qualification": "OOS_Prediction_Qualification.json",
        },
    }
    (OUT / "FINAL_VERDICT.json").write_text(json.dumps(final, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / "FINAL_VERDICT.md").write_text(
        "\n".join(
            [
                "# FINAL VERDICT — LightGBM_Model_Research_v1",
                "",
                f"**最终裁决：`{final['final_verdict']}`**",
                "",
                "- 模型质量：**NOT_ACCEPTED**",
                "- 交易资格：**BLOCKED**",
                "- P1 协议执行：PASS；Directed Audit：PASS；OOS Qualification：**FAIL**",
                "- best_iteration=**1**（冻结，不重训）",
                "- Paper/Live：NO/NO；P2/P3：**不授权**；COST_V1_CA：BLOCKED",
                f"- Forward 未改：`{forward_untouched}`",
                "",
                "## 根因摘要",
                final["root_cause"],
                "",
                "## 补充诊断（只读）",
                recon["conclusion"],
                "",
                "本归档不删除既有模型/预测/审计产物；不改超参、不重训、不进 P2/P3。",
                "",
            ]
        ),
        encoding="utf-8",
    )

    gp = OUT / "gate.json"
    prev: Dict[str, Any] = {}
    if gp.exists():
        try:
            prev = json.loads(gp.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            prev = {}
    gate = {
        **prev,
        "package": PACKAGE,
        "phase": "FINAL",
        "generated_at": final["generated_at"],
        "final_verdict": final["final_verdict"],
        "model_quality": "NOT_ACCEPTED",
        "trading_qualification": "BLOCKED",
        "p1_protocol": "PASS",
        "p1_verdict_ref": prev.get("p1_verdict", "PASS"),
        "directed_audit": "PASS",
        "oos_qualification": "FAIL",
        "best_iteration": 1,
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "p2_p3_authorized": False,
        "cost_v1_ca": "BLOCKED",
        "root_cause": final["root_cause"],
        "final_verdict_ref": "FINAL_VERDICT.json",
        "open_questions": [
            "本包 OOS 年度稳定性失败已归档；若重启需新冻结规格与明确重训授权",
            "COST_V1_CA 仍 BLOCKED",
            "P2/P3 未授权",
        ],
    }
    gp.write_text(json.dumps(gate, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return final


def main() -> int:
    print("[FINAL] init …")
    qlib.init(provider_uri=str(QLIB_DATA), region=REG_CN)
    fwd0 = snapshot_forward()
    alstm0 = _sha256(ALSTM_PRED)

    print("[FINAL] TopK vs Decile reconciliation …")
    recon = reconcile_topk_decile()

    fwd1 = snapshot_forward()
    alstm1 = _sha256(ALSTM_PRED)
    forward_untouched = fwd0 == fwd1
    alstm_untouched = alstm0 == alstm1
    (OUT / "audit" / "forward_check_final_archive.json").write_text(
        json.dumps(
            {
                "forward_untouched": forward_untouched,
                "alstm_untouched": alstm_untouched,
                "changed_files": sorted(k for k in set(fwd0) | set(fwd1) if fwd0.get(k) != fwd1.get(k)),
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    print("[FINAL] write archive …")
    final = write_final_archive(recon, forward_untouched, alstm_untouched)

    # 不删除既有产物
    assert (OUT / "models" / "P1A_earlystop" / "model.txt").exists()
    assert (OUT / "predictions" / "prediction_oos.parquet").exists()
    assert (OUT / "OOS_Prediction_Qualification.json").exists()

    print(
        json.dumps(
            {
                "final_verdict": final["final_verdict"],
                "forward_untouched": forward_untouched,
                "decile_recomputed": recon["recomputed"]["mean_spread_decile_fixed_all_dec_days"],
                "topk_recomputed": recon["recomputed"]["mean_spread_topk_all_topk_days"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
