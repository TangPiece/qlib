#!/usr/bin/env python3
"""LightGBM_Model_Research_v1 —— OOS Prediction Qualification Audit（只读）。

ChatGPT 裁决：Directed Audit PASS，模型质量暂不验收；best_iteration=1 接受为本轮冻结。
本审计只用已冻结 2023–2026 预测，不重训、不重预测、不搜参、不改原 P1 报告、无交易回测、不进 P2/P3。
Paper=NO，Live=NO；不改 Forward / ALSTM；COST_V1_CA=BLOCKED；不调用 AI Relay。

IC 定义（强制）：每个交易日截面 Pearson/Spearman(pred, label)，再对日求均值。
禁止用全期 pooled corr 冒充 IC。
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
MARKET = "csi300"
OOS_END = "2026-12-02"  # 协议末日；成熟标签 cutoff

# ---------------------------------------------------------------------------
# 预先冻结的验收门槛（运行前写死；不得事后调整凑 PASS）
# ---------------------------------------------------------------------------
GATES = {
    "DATA_INTEGRITY": {
        "pred_finite_rate_min": 0.999,
        "manifest_rows_must_match": True,
        "min_mature_h21_pairs_per_full_year": 50000,  # 2023–2025 约 7e4
        "alignment_status_required": "ASYMMETRIC",
    },
    "PREDICTION_PERSISTENCE": {
        # H10/H42 为持续性检验：在 2023–2025 中，H21 IC 显著年（|IC|>=0.01）里，
        # 至少半数年份 H10 与 H21 同号，且至少半数 H42 与 H21 同号。
        "ic_abs_floor": 0.01,
        "full_years": [2023, 2024, 2025],
        "aux_same_sign_frac_min": 0.5,
    },
    "OOS_YEAR_STABILITY": {
        # 独立年份：2023–2025 至少 2 年 H21 IC_mean>0 且 RankIC_mean>0；
        # 2023–2025 合并 H21 IC_mean>0；若合并>0 但正 IC 年 <2 → FAIL（禁止合并掩盖）。
        "full_years": [2023, 2024, 2025],
        "min_positive_ic_and_rankic_years": 2,
        "ex2026_ic_mean_min": 0.0,
        "ex2026_rankic_mean_min": 0.0,
    },
    "BASELINE_COMPARISON": {
        # LGBM 在 2023–2025 合并窗上：H21 IC 与 RankIC 均严格优于两基准（基准 IC 按约定记 0）。
        "require_lgbm_ic_gt_baselines_ex2026": True,
        "require_lgbm_rankic_gt_baselines_ex2026": True,
        "min_ic_edge": 0.0,  # LGBM - baseline > 0
    },
    "PREDICTION_DISTRIBUTION": {
        "approx_constant_forbidden": True,
        "daily_unique_mean_min": 5.0,
        "overall_std_min": 1e-6,
        # 分位：Top decile mean Y 与 Bottom decile 之差在 ex-2026 上须 > 0（排序方向正确）
        "ex2026_top_minus_bottom_decile_min": 0.0,
    },
}

LABEL_EXPR = {
    10: (
        "Ref($open, -11)/Ref($open, -1) - 1 - "
        "ChangeInstrument('H00300', Ref($close, -11)/Ref($close, -1) - 1)"
    ),
    21: (
        "Ref($open, -22)/Ref($open, -1) - 1 - "
        "ChangeInstrument('H00300', Ref($close, -22)/Ref($close, -1) - 1)"
    ),
    42: (
        "Ref($open, -43)/Ref($open, -1) - 1 - "
        "ChangeInstrument('H00300', Ref($close, -43)/Ref($close, -1) - 1)"
    ),
}

YEAR_WINDOWS = {
    2023: ("2023-01-03", "2023-12-29"),
    2024: ("2024-01-02", "2024-12-31"),
    2025: ("2025-01-02", "2025-12-31"),
    2026: ("2026-01-05", "2026-12-02"),
}


def _write_json(path: Path, obj: Any) -> None:
    """写 JSON；NaN→null。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (pd.Timestamp, datetime)):
            return str(o.date()) if hasattr(o, "date") else str(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        if isinstance(o, Path):
            return str(o)
        return str(o)

    text = json.dumps(obj, indent=2, ensure_ascii=False, default=_default, allow_nan=True)
    path.write_text(re.sub(r"\bNaN\b", "null", text), encoding="utf-8")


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


def load_pred_year(year: int) -> pd.Series:
    """加载分年冻结预测。"""
    path = OUT / "predictions" / ("pred_%d.parquet" % year)
    df = pd.read_parquet(path)
    s = df["score"] if "score" in df.columns else df.iloc[:, 0]
    s = s.rename("score")
    s.index = s.index.set_names(["datetime", "instrument"])
    return s


def load_label(h: int, start: str, end: str) -> pd.Series:
    """Y_Hh 标签面板 → (datetime, instrument)。"""
    raw = D.features(D.instruments(MARKET), [LABEL_EXPR[h]], start_time=start, end_time=end, freq="day")
    s = raw.iloc[:, 0]
    if s.index.names[0] == "instrument":
        s = s.swaplevel(0, 1).sort_index()
    s.index = s.index.set_names(["datetime", "instrument"])
    return s.rename("Y_H%d" % h)


def mature_mask(index: pd.MultiIndex, cal: pd.DatetimeIndex, h: int, cutoff: str) -> np.ndarray:
    """退出日 = cal[pos(t)+1+h] ≤ cutoff 的样本为 True。"""
    cut = pd.Timestamp(cutoff)
    pos = {d: i for i, d in enumerate(cal)}
    dates = index.get_level_values(0)
    out = np.zeros(len(index), dtype=bool)
    for i, d in enumerate(dates):
        d = pd.Timestamp(d)
        if d not in pos:
            continue
        j = pos[d] + 1 + h
        if j < len(cal) and cal[j] <= cut:
            out[i] = True
    return out


def daily_ic_metrics(pred: pd.Series, label: pd.Series, min_n: int = 5) -> Dict[str, Any]:
    """按日截面 IC / RankIC，再汇总。禁止 pooled。"""
    df = pd.concat([pred.rename("p"), label.rename("y")], axis=1).dropna()
    if df.empty:
        return {
            "ic_mean": None,
            "rank_ic_mean": None,
            "icir": None,
            "rank_icir": None,
            "ic_pos_frac": None,
            "rank_ic_pos_frac": None,
            "ic_std": None,
            "rank_ic_std": None,
            "n_days": 0,
            "n_pairs": 0,
            "pooled_corr_NOT_IC": None,
            "note": "empty after align",
        }
    ics, rics = [], []
    for _, g in df.groupby(level=0):
        if len(g) < min_n:
            continue
        if g["p"].nunique() < 2:
            # 截面无离散度 → 当日 IC 不可定义，跳过
            continue
        ics.append(float(g["p"].corr(g["y"], method="pearson")))
        rics.append(float(g["p"].corr(g["y"], method="spearman")))
    ics_a = np.asarray([x for x in ics if np.isfinite(x)], dtype=float)
    rics_a = np.asarray([x for x in rics if np.isfinite(x)], dtype=float)
    n = int(ics_a.size)
    ic_mean = float(ics_a.mean()) if n else None
    ric_mean = float(rics_a.mean()) if rics_a.size else None
    ic_std = float(ics_a.std(ddof=1)) if n > 1 else None
    ric_std = float(rics_a.std(ddof=1)) if rics_a.size > 1 else None
    # 附：pooled corr 仅诊断，绝不作为 IC
    pooled = float(df["p"].corr(df["y"])) if len(df) > 10 else None
    return {
        "ic_mean": ic_mean,
        "rank_ic_mean": ric_mean,
        "icir": float(ic_mean / ic_std) if ic_mean is not None and ic_std not in (None, 0) else None,
        "rank_icir": float(ric_mean / ric_std) if ric_mean is not None and ric_std not in (None, 0) else None,
        "ic_pos_frac": float((ics_a > 0).mean()) if n else None,
        "rank_ic_pos_frac": float((rics_a > 0).mean()) if rics_a.size else None,
        "ic_std": ic_std,
        "rank_ic_std": ric_std,
        "n_days": n,
        "n_pairs": int(len(df)),
        "pooled_corr_NOT_IC": pooled,
    }


def combine_preds(years: List[int]) -> pd.Series:
    """合并多个年份预测。"""
    parts = [load_pred_year(y) for y in years]
    return pd.concat(parts).sort_index()


def decile_and_topk(pred: pd.Series, label: pd.Series, year: int) -> Dict[str, Any]:
    """分位单调性 + Top10/30/Bottom10（按日再平均）。"""
    df = pd.concat([pred.rename("p"), label.rename("y")], axis=1).dropna()
    if df.empty:
        return {"year": year, "n_days": 0}

    def _decile_one_day(g: pd.DataFrame) -> Optional[pd.Series]:
        if len(g) < 30 or g["p"].nunique() < 2:
            return None
        # 10 分位；标签均值
        try:
            q = pd.qcut(g["p"], 10, labels=False, duplicates="drop")
        except ValueError:
            return None
        if q.nunique() < 5:
            return None
        means = g.groupby(q)["y"].mean()
        # 对齐到 0..9
        out = pd.Series({int(i): float(means.get(i, np.nan)) for i in range(10)})
        return out

    def _topk_one_day(g: pd.DataFrame) -> Optional[Dict[str, float]]:
        if len(g) < 30 or g["p"].nunique() < 2:
            return None
        g2 = g.sort_values("p", ascending=False)
        top10 = g2.head(10)["y"].mean()
        top30 = g2.head(30)["y"].mean()
        bot10 = g2.tail(10)["y"].mean()
        return {
            "top10_y_mean": float(top10),
            "top30_y_mean": float(top30),
            "bottom10_y_mean": float(bot10),
            "top10_minus_bottom10": float(top10 - bot10),
        }

    decile_rows = []
    topk_rows = []
    for dt, g in df.groupby(level=0):
        dmeans = _decile_one_day(g)
        if dmeans is not None:
            row = {"datetime": str(pd.Timestamp(dt).date())}
            row.update({("D%d" % i): dmeans.get(i) for i in range(10)})
            decile_rows.append(row)
        tk = _topk_one_day(g)
        if tk is not None:
            topk_rows.append({"datetime": str(pd.Timestamp(dt).date()), **tk})

    dec_df = pd.DataFrame(decile_rows)
    top_df = pd.DataFrame(topk_rows)
    # 分位跨日平均
    dec_avg = {}
    mono_spearman = None
    if not dec_df.empty:
        cols = [c for c in dec_df.columns if c.startswith("D")]
        for c in cols:
            dec_avg[c] = float(dec_df[c].mean()) if dec_df[c].notna().any() else None
        # 单调性：分位序号 vs 均值
        xs, ys = [], []
        for i in range(10):
            k = "D%d" % i
            if dec_avg.get(k) is not None and np.isfinite(dec_avg[k]):
                xs.append(i)
                ys.append(dec_avg[k])
        if len(xs) >= 5:
            mono_spearman = float(pd.Series(xs).corr(pd.Series(ys), method="spearman"))

    top_avg = {}
    if not top_df.empty:
        for c in ["top10_y_mean", "top30_y_mean", "bottom10_y_mean", "top10_minus_bottom10"]:
            top_avg[c] = float(top_df[c].mean())

    # Top/Bottom decile
    top_dec = dec_avg.get("D9")
    bot_dec = dec_avg.get("D0")
    spread = None if top_dec is None or bot_dec is None else float(top_dec - bot_dec)

    return {
        "year": year,
        "n_days_decile": int(len(dec_df)),
        "n_days_topk": int(len(top_df)),
        "decile_mean_Y_H21": dec_avg,
        "decile_monotonicity_spearman": mono_spearman,
        "top_minus_bottom_decile": spread,
        "topk": top_avg,
        "disclaimer": "诊断排序表现，不得解释为真实交易收益",
    }


def pred_dispersion(pred: pd.Series) -> Dict[str, Any]:
    """预测分布离散度。"""
    arr = pred.to_numpy(dtype=float)
    fin = arr[np.isfinite(arr)]
    overall_std = float(fin.std(ddof=1)) if fin.size > 1 else 0.0
    uniques = []
    for _, s in pred.groupby(level=0):
        a = s.to_numpy(dtype=float)
        a = a[np.isfinite(a)]
        uniques.append(len(np.unique(np.round(a, 12))) if a.size else 0)
    u = np.asarray(uniques, dtype=float)
    return {
        "n": int(fin.size),
        "mean": float(fin.mean()) if fin.size else None,
        "std": overall_std,
        "min": float(fin.min()) if fin.size else None,
        "max": float(fin.max()) if fin.size else None,
        "daily_unique_mean": float(u.mean()) if u.size else 0.0,
        "approx_constant": bool(overall_std < 1e-6 or (u.mean() if u.size else 0) <= 2),
    }


def main() -> int:
    print("[OOS Qual] init …")
    qlib.init(provider_uri=str(QLIB_DATA), region=REG_CN)
    fwd_before = snapshot_forward()
    alstm_before = _sha256(ALSTM_PRED)

    cal = pd.DatetimeIndex(D.calendar(start_time="2016-01-01", end_time="2026-12-04", freq="day"))
    man = json.loads((OUT / "OOS_Prediction_Manifest.json").read_text(encoding="utf-8"))

    # 加载全期标签（一次）覆盖 OOS
    print("[OOS Qual] load labels H10/H21/H42 …")
    labels = {}
    for h in (10, 21, 42):
        labels[h] = load_label(h, "2023-01-03", OOS_END)

    # ---------- 按年 IC ----------
    print("[OOS Qual] annual IC …")
    annual_rows = []
    year_metrics: Dict[int, Dict[int, Dict[str, Any]]] = {}
    preds: Dict[int, pd.Series] = {}
    integrity_notes = []

    for y, (ys, ye) in YEAR_WINDOWS.items():
        pred = load_pred_year(y)
        preds[y] = pred
        # 与 manifest 对账
        exp_n = man["years"][str(y)]["n_pred_rows"]
        finite_rate = float(np.isfinite(pred.to_numpy(dtype=float)).mean())
        if int(len(pred)) != int(exp_n):
            integrity_notes.append("year %d row mismatch: got %d vs manifest %d" % (y, len(pred), exp_n))
        year_metrics[y] = {}
        for h in (10, 21, 42):
            lab = labels[h]
            # 对齐年份窗
            idx = pred.index
            # 成熟 purge
            msk = mature_mask(idx, cal, h, OOS_END)
            pred_m = pred.loc[msk]
            # 标签对齐
            common = pred_m.index.intersection(lab.index)
            met = daily_ic_metrics(pred_m.loc[common], lab.loc[common])
            # 附 pred-label pooled（非 IC）
            met["horizon"] = h
            met["year"] = y
            met["role"] = "primary" if h == 21 else "persistence_check_only"
            met["n_pred_raw"] = int(len(pred))
            met["n_pred_mature_mask"] = int(msk.sum())
            met["finite_rate"] = finite_rate
            year_metrics[y][h] = met
            annual_rows.append(
                {
                    "year": y,
                    "horizon": "H%d" % h,
                    "role": met["role"],
                    "ic_mean": met["ic_mean"],
                    "rank_ic_mean": met["rank_ic_mean"],
                    "icir": met["icir"],
                    "rank_icir": met["rank_icir"],
                    "ic_pos_frac": met["ic_pos_frac"],
                    "rank_ic_pos_frac": met["rank_ic_pos_frac"],
                    "ic_std": met["ic_std"],
                    "n_days": met["n_days"],
                    "n_pairs": met["n_pairs"],
                    "pooled_corr_NOT_IC": met["pooled_corr_NOT_IC"],
                }
            )

    # 合并窗
    print("[OOS Qual] pooled windows (still daily-IC then mean) …")
    merge_defs = {
        "2023_2025": [2023, 2024, 2025],
        "2023_2026": [2023, 2024, 2025, 2026],
        "ex2026": [2023, 2024, 2025],
    }
    merge_metrics: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for name, ys in merge_defs.items():
        pred_m = combine_preds(ys)
        merge_metrics[name] = {}
        for h in (10, 21, 42):
            lab = labels[h]
            msk = mature_mask(pred_m.index, cal, h, OOS_END)
            pm = pred_m.loc[msk]
            common = pm.index.intersection(lab.index)
            met = daily_ic_metrics(pm.loc[common], lab.loc[common])
            met["window"] = name
            met["years"] = ys
            met["horizon"] = h
            merge_metrics[name][h] = met
            annual_rows.append(
                {
                    "year": name,
                    "horizon": "H%d" % h,
                    "role": "primary" if h == 21 else "persistence_check_only",
                    "ic_mean": met["ic_mean"],
                    "rank_ic_mean": met["rank_ic_mean"],
                    "icir": met["icir"],
                    "rank_icir": met["rank_icir"],
                    "ic_pos_frac": met["ic_pos_frac"],
                    "rank_ic_pos_frac": met["rank_ic_pos_frac"],
                    "ic_std": met["ic_std"],
                    "n_days": met["n_days"],
                    "n_pairs": met["n_pairs"],
                    "pooled_corr_NOT_IC": met["pooled_corr_NOT_IC"],
                }
            )

    ic_csv = OUT / "OOS_Annual_IC_RankIC_Report.csv"
    pd.DataFrame(annual_rows).to_csv(ic_csv, index=False)

    # ---------- 基准 ----------
    print("[OOS Qual] baselines …")
    # 基准定义写清：
    # 1) constant: pred=0（无截面离散 → 日 IC 不可定义 → 约定 IC/RankIC=0）
    # 2) daily_cs_mean_of_lgbm: 将当日所有股票预测替换为当日 LGBM 预测截面均值（无未来标签；摧毁排序）→ 同约定 0
    baseline_rows = []
    for window_name, ys in [("ex2026", [2023, 2024, 2025]), ("2023_2026", [2023, 2024, 2025, 2026])]:
        pred = combine_preds(ys)
        lab = labels[21]
        msk = mature_mask(pred.index, cal, 21, OOS_END)
        pred = pred.loc[msk]
        common = pred.index.intersection(lab.index)
        pred = pred.loc[common]
        lab_a = lab.loc[common]
        lgbm = daily_ic_metrics(pred, lab_a)
        # constant
        const = pd.Series(0.0, index=pred.index, name="score")
        # 无离散度 → 我们的函数会跳过所有日 → n_days=0；显式约定
        const_met = {
            "ic_mean": 0.0,
            "rank_ic_mean": 0.0,
            "n_days": 0,
            "definition": "pred=0 for all; zero cross-section variance ⇒ daily IC undefined; convention IC=RankIC=0",
        }
        # cs mean of lgbm pred within day
        cs_mean = pred.groupby(level=0).transform("mean")
        cs_met = {
            "ic_mean": 0.0,
            "rank_ic_mean": 0.0,
            "n_days": 0,
            "definition": (
                "pred[i,t]=mean_j(LGBM_pred[j,t]); uses only contemporaneous LGBM scores (no label/future); "
                "destroys ranking ⇒ convention IC=RankIC=0"
            ),
        }
        edge_ic_const = None if lgbm["ic_mean"] is None else float(lgbm["ic_mean"] - 0.0)
        edge_ric_const = None if lgbm["rank_ic_mean"] is None else float(lgbm["rank_ic_mean"] - 0.0)
        baseline_rows.append(
            {
                "window": window_name,
                "model_ic": lgbm["ic_mean"],
                "model_rank_ic": lgbm["rank_ic_mean"],
                "constant_ic": 0.0,
                "constant_rank_ic": 0.0,
                "cs_mean_ic": 0.0,
                "cs_mean_rank_ic": 0.0,
                "edge_ic_vs_constant": edge_ic_const,
                "edge_rankic_vs_constant": edge_ric_const,
                "edge_ic_vs_cs_mean": edge_ic_const,
                "edge_rankic_vs_cs_mean": edge_ric_const,
                "beats_both_on_ic": bool(edge_ic_const is not None and edge_ic_const > GATES["BASELINE_COMPARISON"]["min_ic_edge"]),
                "beats_both_on_rankic": bool(
                    edge_ric_const is not None and edge_ric_const > GATES["BASELINE_COMPARISON"]["min_ic_edge"]
                ),
                "lgbm_n_days": lgbm["n_days"],
                "baselines": {"constant": const_met, "daily_cs_mean": cs_met},
            }
        )
    baseline_ex = next(r for r in baseline_rows if r["window"] == "ex2026")

    # ---------- 分布 / 分位 ----------
    print("[OOS Qual] decile / topk …")
    decile_flat_rows = []
    decile_summaries = {}
    for y in (2023, 2024, 2025, 2026):
        pred = preds[y]
        lab = labels[21]
        msk = mature_mask(pred.index, cal, 21, OOS_END)
        pm = pred.loc[msk]
        common = pm.index.intersection(lab.index)
        summary = decile_and_topk(pm.loc[common], lab.loc[common], y)
        summary["dispersion"] = pred_dispersion(pred)
        decile_summaries[y] = summary
        # flatten deciles for CSV
        row = {
            "year": y,
            "n_days_decile": summary.get("n_days_decile"),
            "decile_mono_spearman": summary.get("decile_monotonicity_spearman"),
            "top_minus_bottom_decile": summary.get("top_minus_bottom_decile"),
            **{("decile_%d_y_mean" % i): (summary.get("decile_mean_Y_H21") or {}).get("D%d" % i) for i in range(10)},
            **(summary.get("topk") or {}),
            "daily_unique_mean": summary["dispersion"]["daily_unique_mean"],
            "pred_std": summary["dispersion"]["std"],
            "approx_constant": summary["dispersion"]["approx_constant"],
        }
        decile_flat_rows.append(row)

    # ex2026 合并分位
    pred_ex = combine_preds([2023, 2024, 2025])
    lab21 = labels[21]
    msk = mature_mask(pred_ex.index, cal, 21, OOS_END)
    pm = pred_ex.loc[msk]
    common = pm.index.intersection(lab21.index)
    dec_ex = decile_and_topk(pm.loc[common], lab21.loc[common], year=0)
    dec_ex["dispersion"] = pred_dispersion(pred_ex)
    decile_summaries["ex2026"] = dec_ex
    decile_flat_rows.append(
        {
            "year": "ex2026",
            "n_days_decile": dec_ex.get("n_days_decile"),
            "decile_mono_spearman": dec_ex.get("decile_monotonicity_spearman"),
            "top_minus_bottom_decile": dec_ex.get("top_minus_bottom_decile"),
            **{("decile_%d_y_mean" % i): (dec_ex.get("decile_mean_Y_H21") or {}).get("D%d" % i) for i in range(10)},
            **(dec_ex.get("topk") or {}),
            "daily_unique_mean": dec_ex["dispersion"]["daily_unique_mean"],
            "pred_std": dec_ex["dispersion"]["std"],
            "approx_constant": dec_ex["dispersion"]["approx_constant"],
        }
    )
    decile_csv = OUT / "OOS_Decile_Monotonicity_Report.csv"
    pd.DataFrame(decile_flat_rows).to_csv(decile_csv, index=False)

    # ---------- 五子项裁决 ----------
    print("[OOS Qual] gate decisions …")
    # DATA_INTEGRITY
    oos_all = pd.read_parquet(OUT / "predictions" / "prediction_oos.parquet")
    finite_all = float(np.isfinite(oos_all["score"].to_numpy(dtype=float)).mean())
    row_match = all(int(len(preds[y])) == int(man["years"][str(y)]["n_pred_rows"]) for y in YEAR_WINDOWS)
    h21_pairs_ok = all(
        (year_metrics[y][21]["n_pairs"] or 0) >= GATES["DATA_INTEGRITY"]["min_mature_h21_pairs_per_full_year"]
        for y in (2023, 2024, 2025)
    )
    # 2026 可能因 purge 较少，单独记录
    data_pass = (
        finite_all >= GATES["DATA_INTEGRITY"]["pred_finite_rate_min"]
        and row_match
        and h21_pairs_ok
        and len(integrity_notes) == 0
    )
    data_item = {
        "verdict": "PASS" if data_pass else "FAIL",
        "reasons": [],
        "evidence": {
            "finite_rate_merged": finite_all,
            "manifest_row_match": row_match,
            "integrity_notes": integrity_notes,
            "h21_n_pairs": {str(y): year_metrics[y][21]["n_pairs"] for y in YEAR_WINDOWS},
            "alignment_status": "ASYMMETRIC",
            "label_def": "Stock_adjOpen[t+1+H]/Open[t+1]-1 − H00300_Close same offset",
            "maturity_cutoff": OOS_END,
            "gates": GATES["DATA_INTEGRITY"],
        },
    }
    if data_pass:
        data_item["reasons"].append("预测有限率/行数与 manifest 一致；2023–2025 成熟 H21 配对充足；ASYMMETRIC 已标记")
    else:
        if finite_all < GATES["DATA_INTEGRITY"]["pred_finite_rate_min"]:
            data_item["reasons"].append("finite_rate %.6f < %.6f" % (finite_all, GATES["DATA_INTEGRITY"]["pred_finite_rate_min"]))
        if not row_match or integrity_notes:
            data_item["reasons"].append("manifest 行数不一致: %s" % integrity_notes)
        if not h21_pairs_ok:
            data_item["reasons"].append("2023–2025 某年成熟 H21 配对数不足门槛")

    # PREDICTION_PERSISTENCE
    floor = GATES["PREDICTION_PERSISTENCE"]["ic_abs_floor"]
    full_years = GATES["PREDICTION_PERSISTENCE"]["full_years"]
    sig_years = [y for y in full_years if abs(year_metrics[y][21]["ic_mean"] or 0) >= floor]
    if not sig_years:
        # 若无显著年：用全部 full_years
        sig_years = list(full_years)
    same_h10 = [y for y in sig_years if np.sign(year_metrics[y][10]["ic_mean"] or 0) == np.sign(year_metrics[y][21]["ic_mean"] or 0)]
    same_h42 = [y for y in sig_years if np.sign(year_metrics[y][42]["ic_mean"] or 0) == np.sign(year_metrics[y][21]["ic_mean"] or 0)]
    frac10 = len(same_h10) / max(len(sig_years), 1)
    frac42 = len(same_h42) / max(len(sig_years), 1)
    pers_pass = (
        frac10 >= GATES["PREDICTION_PERSISTENCE"]["aux_same_sign_frac_min"]
        and frac42 >= GATES["PREDICTION_PERSISTENCE"]["aux_same_sign_frac_min"]
    )
    pers_item = {
        "verdict": "PASS" if pers_pass else "FAIL",
        "reasons": [],
        "evidence": {
            "sig_years": sig_years,
            "h10_same_sign_years": same_h10,
            "h42_same_sign_years": same_h42,
            "frac_h10": frac10,
            "frac_h42": frac42,
            "per_year_ic": {
                str(y): {
                    "H10": year_metrics[y][10]["ic_mean"],
                    "H21": year_metrics[y][21]["ic_mean"],
                    "H42": year_metrics[y][42]["ic_mean"],
                }
                for y in full_years + [2026]
            },
            "gates": GATES["PREDICTION_PERSISTENCE"],
            "note": "H10/H42 仅持续性检验，不用于训练",
        },
    }
    if pers_pass:
        pers_item["reasons"].append(
            "在评估年中 H10/H42 与 H21 IC 同号比例均 ≥ %.0f%%" % (100 * GATES["PREDICTION_PERSISTENCE"]["aux_same_sign_frac_min"])
        )
    else:
        pers_item["reasons"].append(
            "持续性不足：H10 同号比例=%.2f，H42 同号比例=%.2f（门槛 %.2f）；详见各年 H10/H21/H42 IC"
            % (frac10, frac42, GATES["PREDICTION_PERSISTENCE"]["aux_same_sign_frac_min"])
        )

    # OOS_YEAR_STABILITY
    fy = GATES["OOS_YEAR_STABILITY"]["full_years"]
    pos_years = [
        y
        for y in fy
        if (year_metrics[y][21]["ic_mean"] or -1) > 0 and (year_metrics[y][21]["rank_ic_mean"] or -1) > 0
    ]
    ex = merge_metrics["ex2026"][21]
    pooled_pos = (ex["ic_mean"] or -1) > GATES["OOS_YEAR_STABILITY"]["ex2026_ic_mean_min"] and (
        ex["rank_ic_mean"] or -1
    ) > GATES["OOS_YEAR_STABILITY"]["ex2026_rankic_mean_min"]
    masked = pooled_pos and len(pos_years) < GATES["OOS_YEAR_STABILITY"]["min_positive_ic_and_rankic_years"]
    stab_pass = (
        len(pos_years) >= GATES["OOS_YEAR_STABILITY"]["min_positive_ic_and_rankic_years"]
        and pooled_pos
        and not masked
    )
    # 方向表
    year_signs = {
        str(y): {
            "ic_mean": year_metrics[y][21]["ic_mean"],
            "rank_ic_mean": year_metrics[y][21]["rank_ic_mean"],
            "ic_sign": int(np.sign(year_metrics[y][21]["ic_mean"] or 0)),
            "rank_ic_sign": int(np.sign(year_metrics[y][21]["rank_ic_mean"] or 0)),
        }
        for y in (2023, 2024, 2025, 2026)
    }
    stab_item = {
        "verdict": "PASS" if stab_pass else "FAIL",
        "reasons": [],
        "evidence": {
            "positive_ic_and_rankic_years_2023_2025": pos_years,
            "n_positive": len(pos_years),
            "required_min": GATES["OOS_YEAR_STABILITY"]["min_positive_ic_and_rankic_years"],
            "ex2026_h21": ex,
            "merged_2023_2026_h21": merge_metrics["2023_2026"][21],
            "year_signs_h21": year_signs,
            "pooled_masking_detected": bool(masked),
            "gates": GATES["OOS_YEAR_STABILITY"],
        },
    }
    if stab_pass:
        stab_item["reasons"].append(
            "2023–2025 中 ≥%d 年 H21 IC 与 RankIC 均为正，且 ex-2026 合并为正；无合并掩盖"
            % GATES["OOS_YEAR_STABILITY"]["min_positive_ic_and_rankic_years"]
        )
    else:
        if len(pos_years) < GATES["OOS_YEAR_STABILITY"]["min_positive_ic_and_rankic_years"]:
            stab_item["reasons"].append(
                "独立年份不足：2023–2025 仅 %d 年 IC&RankIC 双正（需 ≥%d）；年份=%s"
                % (len(pos_years), GATES["OOS_YEAR_STABILITY"]["min_positive_ic_and_rankic_years"], pos_years)
            )
        if not pooled_pos:
            stab_item["reasons"].append(
                "ex-2026 合并 H21 IC=%.6f RankIC=%.6f 未同时 >0"
                % (ex["ic_mean"] or float("nan"), ex["rank_ic_mean"] or float("nan"))
            )
        if masked:
            stab_item["reasons"].append("检测到合并掩盖：pooled 为正但正年份数不足")

    # BASELINE_COMPARISON
    base_pass = bool(baseline_ex["beats_both_on_ic"] and baseline_ex["beats_both_on_rankic"])
    base_item = {
        "verdict": "PASS" if base_pass else "FAIL",
        "reasons": [],
        "evidence": {
            "definitions": {
                "constant": "pred=0；截面方差为 0，日 IC 不可定义，约定 IC=RankIC=0",
                "daily_cs_mean": "pred[i,t]=mean_j(LGBM[j,t])；仅用当日预测、无标签/未来；摧毁排序，约定 IC=RankIC=0",
            },
            "ex2026": baseline_ex,
            "all_windows": baseline_rows,
            "gates": GATES["BASELINE_COMPARISON"],
            "note": "仅预测诊断，无交易",
        },
    }
    if base_pass:
        base_item["reasons"].append(
            "ex-2026 上 LGBM H21 IC=%.6f RankIC=%.6f 均严格优于常数/截面均值基准（约定 0）"
            % (baseline_ex["model_ic"], baseline_ex["model_rank_ic"])
        )
    else:
        base_item["reasons"].append(
            "ex-2026 未同时在 IC 与 RankIC 上优于基准：IC_edge=%s RankIC_edge=%s"
            % (baseline_ex.get("edge_ic_vs_constant"), baseline_ex.get("edge_rankic_vs_constant"))
        )

    # PREDICTION_DISTRIBUTION
    disp_ex = dec_ex["dispersion"]
    spread = dec_ex.get("top_minus_bottom_decile")
    dist_pass = (
        (not disp_ex["approx_constant"])
        and disp_ex["daily_unique_mean"] >= GATES["PREDICTION_DISTRIBUTION"]["daily_unique_mean_min"]
        and (disp_ex["std"] or 0) >= GATES["PREDICTION_DISTRIBUTION"]["overall_std_min"]
        and spread is not None
        and spread > GATES["PREDICTION_DISTRIBUTION"]["ex2026_top_minus_bottom_decile_min"]
    )
    dist_item = {
        "verdict": "PASS" if dist_pass else "FAIL",
        "reasons": [],
        "evidence": {
            "ex2026_dispersion": disp_ex,
            "ex2026_top_minus_bottom_decile": spread,
            "ex2026_decile_mono_spearman": dec_ex.get("decile_monotonicity_spearman"),
            "ex2026_topk": dec_ex.get("topk"),
            "by_year": {str(y): decile_summaries[y] for y in (2023, 2024, 2025, 2026)},
            "gates": GATES["PREDICTION_DISTRIBUTION"],
            "disclaimer": "不得解释为真实交易收益",
        },
    }
    if dist_pass:
        dist_item["reasons"].append(
            "非常数预测（日均唯一值=%.1f，std=%.3g）；ex-2026 Top−Bottom 分位标签差=%.6g>0"
            % (disp_ex["daily_unique_mean"], disp_ex["std"], spread)
        )
    else:
        if disp_ex["approx_constant"] or disp_ex["daily_unique_mean"] < GATES["PREDICTION_DISTRIBUTION"]["daily_unique_mean_min"]:
            dist_item["reasons"].append("预测近似常数或唯一值过少")
        if spread is None or spread <= GATES["PREDICTION_DISTRIBUTION"]["ex2026_top_minus_bottom_decile_min"]:
            dist_item["reasons"].append("ex-2026 Top−Bottom 分位标签差未 >0（spread=%s）" % spread)

    # Forward
    fwd_after = snapshot_forward()
    forward_untouched = fwd_before == fwd_after
    alstm_untouched = alstm_before == _sha256(ALSTM_PRED)
    _write_json(
        OUT / "audit" / "forward_check_oos_qualification.json",
        {
            "forward_untouched": forward_untouched,
            "changed_files": sorted(
                k for k in set(fwd_before) | set(fwd_after) if fwd_before.get(k) != fwd_after.get(k)
            ),
            "alstm_untouched": alstm_untouched,
        },
    )

    items = {
        "DATA_INTEGRITY": data_item,
        "PREDICTION_PERSISTENCE": pers_item,
        "OOS_YEAR_STABILITY": stab_item,
        "BASELINE_COMPARISON": base_item,
        "PREDICTION_DISTRIBUTION": dist_item,
    }
    overall = "PASS" if all(v["verdict"] == "PASS" for v in items.values()) else "FAIL"

    qual = {
        "package": PACKAGE,
        "phase": "OOS_Prediction_Qualification",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "overall_verdict": overall,
        "items": items,
        "key_numbers": {
            "h21_by_year": {
                str(y): {
                    "ic_mean": year_metrics[y][21]["ic_mean"],
                    "rank_ic_mean": year_metrics[y][21]["rank_ic_mean"],
                    "icir": year_metrics[y][21]["icir"],
                    "n_days": year_metrics[y][21]["n_days"],
                }
                for y in (2023, 2024, 2025, 2026)
            },
            "ex2026_h21": {
                "ic_mean": ex["ic_mean"],
                "rank_ic_mean": ex["rank_ic_mean"],
                "icir": ex["icir"],
                "n_days": ex["n_days"],
            },
            "merged_2023_2026_h21": {
                "ic_mean": merge_metrics["2023_2026"][21]["ic_mean"],
                "rank_ic_mean": merge_metrics["2023_2026"][21]["rank_ic_mean"],
            },
            "baseline_ex2026": {
                "lgbm_ic": baseline_ex["model_ic"],
                "lgbm_rank_ic": baseline_ex["model_rank_ic"],
                "beats_baselines": base_pass,
            },
        },
        "gates_frozen_before_run": GATES,
        "ic_definition": "daily cross-sectional Pearson/Spearman then mean across days; pooled corr is NOT IC",
        "label": {
            "Y_H21": "Stock_adjOpen − H00300_Close",
            "alignment_status": "ASYMMETRIC",
            "maturity_cutoff": OOS_END,
        },
        "constraints": {
            "paper": False,
            "live": False,
            "no_retrain": True,
            "no_repredict": True,
            "no_param_search": True,
            "no_backtest": True,
            "cost_v1_ca": "BLOCKED",
            "original_p1_reports_untouched": True,
            "model_quality_formally_accepted": False,
            "best_iteration_frozen": 1,
        },
        "forward_untouched": forward_untouched,
        "alstm_pred_untouched": alstm_untouched,
        "open_questions": [
            "OOS 资格总体是否接受进入下一阶段仍待 ChatGPT（模型质量仍未正式验收）",
            "单年失败（若有）是否允许在剔除后继续，或要求改规格/重训授权",
            "COST_V1_CA 仍 BLOCKED；交易回测未授权",
        ],
        "artifacts": {
            "audit_md": str(OUT / "OOS_Prediction_Qualification_Audit.md"),
            "ic_csv": str(ic_csv),
            "decile_csv": str(decile_csv),
            "baseline_md": str(OUT / "OOS_Baseline_Comparison.md"),
            "qual_json": str(OUT / "OOS_Prediction_Qualification.json"),
        },
    }
    _write_json(OUT / "OOS_Prediction_Qualification.json", qual)

    # ---------- Markdown ----------
    def _fmt(x):
        if x is None:
            return ""
        if isinstance(x, float):
            return "%.6f" % x
        return str(x)

    lines = [
        "# OOS Prediction Qualification Audit",
        "",
        "> 只读；不重训/不重预测。IC=按日截面相关再均值。ASYMMETRIC 标签。非交易收益。",
        "",
        f"## 总裁决：`{overall}`",
        "",
        "| 子项 | 结论 | 原因摘要 |",
        "|---|---|---|",
    ]
    for k, v in items.items():
        lines.append("| %s | **%s** | %s |" % (k, v["verdict"], "；".join(v["reasons"])))
    lines += [
        "",
        "## 各年 H21（主标签）",
        "| year | IC | RankIC | ICIR | RankICIR | IC>0 | RankIC>0 | n_days |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for y in (2023, 2024, 2025, 2026):
        m = year_metrics[y][21]
        lines.append(
            "| %d | %s | %s | %s | %s | %s | %s | %d |"
            % (
                y,
                _fmt(m["ic_mean"]),
                _fmt(m["rank_ic_mean"]),
                _fmt(m["icir"]),
                _fmt(m["rank_icir"]),
                _fmt(m["ic_pos_frac"]),
                _fmt(m["rank_ic_pos_frac"]),
                m["n_days"],
            )
        )
    for name in ("ex2026", "2023_2026"):
        m = merge_metrics[name][21]
        lines.append(
            "| %s | %s | %s | %s | %s | %s | %s | %d |"
            % (
                name,
                _fmt(m["ic_mean"]),
                _fmt(m["rank_ic_mean"]),
                _fmt(m["icir"]),
                _fmt(m["rank_icir"]),
                _fmt(m["ic_pos_frac"]),
                _fmt(m["rank_ic_pos_frac"]),
                m["n_days"],
            )
        )
    lines += [
        "",
        "## H10 / H42（仅持续性）",
        "| year | H10 IC | H21 IC | H42 IC |",
        "|---|---:|---:|---:|",
    ]
    for y in (2023, 2024, 2025, 2026):
        lines.append(
            "| %d | %s | %s | %s |"
            % (
                y,
                _fmt(year_metrics[y][10]["ic_mean"]),
                _fmt(year_metrics[y][21]["ic_mean"]),
                _fmt(year_metrics[y][42]["ic_mean"]),
            )
        )
    lines += [
        "",
        "## 门槛（运行前冻结，未事后调整）",
        "```json",
        json.dumps(GATES, ensure_ascii=False, indent=2),
        "```",
        "",
        f"- IC CSV: `{ic_csv.name}`",
        f"- Decile CSV: `{decile_csv.name}`",
        f"- Forward untouched: `{forward_untouched}`",
        f"- Paper/Live: NO/NO；COST_V1_CA=BLOCKED；model_quality_formally_accepted=false",
        "",
    ]
    (OUT / "OOS_Prediction_Qualification_Audit.md").write_text("\n".join(lines), encoding="utf-8")

    base_md = [
        "# OOS Baseline Comparison",
        "",
        "## 基准定义（无交易、无未来标签）",
        "1. **常数预测**：所有 (datetime, instrument) 的 pred=0。截面方差为 0，日度 IC 不可定义；**约定 IC=RankIC=0**。",
        "2. **每日截面均值预测**：pred[i,t] = mean_j(LGBM_pred[j,t])。仅使用当日已生成的 LGBM 分数，不使用标签或未来信息；摧毁截面排序；**约定 IC=RankIC=0**。",
        "",
        "## 对比（H21，日截面 IC 再均值）",
        "| window | LGBM IC | LGBM RankIC | const IC | cs_mean IC | edge IC | edge RankIC | beats? |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in baseline_rows:
        base_md.append(
            "| %s | %s | %s | 0 | 0 | %s | %s | %s |"
            % (
                r["window"],
                _fmt(r["model_ic"]),
                _fmt(r["model_rank_ic"]),
                _fmt(r["edge_ic_vs_constant"]),
                _fmt(r["edge_rankic_vs_constant"]),
                "YES" if r["beats_both_on_ic"] and r["beats_both_on_rankic"] else "NO",
            )
        )
    base_md += [
        "",
        f"## BASELINE_COMPARISON：`{base_item['verdict']}`",
        "",
        "；".join(base_item["reasons"]),
        "",
        "仅预测诊断，不得解释为交易超额。",
        "",
    ]
    (OUT / "OOS_Baseline_Comparison.md").write_text("\n".join(base_md), encoding="utf-8")

    print(
        "[OOS Qual] done",
        json.dumps(
            {
                "overall": overall,
                **{k: v["verdict"] for k, v in items.items()},
                "ex2026_ic": ex["ic_mean"],
                "ex2026_rankic": ex["rank_ic_mean"],
                "forward": forward_untouched,
            },
            ensure_ascii=False,
        ),
    )
    return 0 if overall == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
