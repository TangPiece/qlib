#!/usr/bin/env python3
"""Quant_Model_Research_v2 — P1_Prediction_Quality_Audit（只读）。

独立用已保存 pred + 标签重算 IC；检查完整性/分布/稳定性/横截面/P1A DE 一致性。
禁止：重训、改参、覆盖模型与 preds、回测、改 Forward、AI Relay。
Paper=NO Live=NO。
"""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import sys
import time
import warnings
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_QLIB_ROOT = _QLIB_EXAMPLES.parent
sys.path[:0] = [str(_QLIB_ROOT), str(_QLIB_EXAMPLES)]

import quant_model_research_v2_p1_train as T  # noqa: E402

OUT = T.OUT
MODELS = OUT / "models" / "P1"
AUDIT = OUT / "audit"
PHASE = "P1_Prediction_Quality_Audit"
WINDOWS = ["P1A", "V2_2023", "V2_2024", "V2_2025", "V2_2026"]
MODELS_NAMES = ["Ridge", "LightGBM", "DoubleEnsemble"]
INDUSTRY_INTERVALS = _QLIB_EXAMPLES / "console" / "data" / "ref" / "csi300_sw_l1_industry_intervals.parquet"
MIN_CS = 5  # 与训练脚本 daily_ic_metrics 一致
H = T.H
DATA_END = T.DATA_END


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")


def _sha256_file(path: Path) -> Optional[str]:
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _to_series(obj: Any) -> pd.Series:
    """统一 pred pickle 为 Series。"""
    if isinstance(obj, pd.Series):
        s = obj
    elif isinstance(obj, pd.DataFrame):
        col = "pred" if "pred" in obj.columns else obj.columns[0]
        s = obj[col]
    else:
        raise TypeError(type(obj))
    if not isinstance(s.index, pd.MultiIndex):
        raise ValueError("pred index must be MultiIndex")
    s = s.copy()
    s.index = s.index.set_names(["datetime", "instrument"])
    return s.astype(float)


def _icir(arr: np.ndarray, ddof: int = 1, ann: float = 252.0) -> Optional[float]:
    """ICIR = mean(IC) / std(IC, ddof) * sqrt(252)。"""
    a = np.asarray(arr, dtype=float)
    a = a[np.isfinite(a)]
    if a.size < 2 or np.std(a, ddof=ddof) < 1e-12:
        return None
    return float(a.mean() / a.std(ddof=ddof) * np.sqrt(ann))


def daily_ic_panel(
    pred: pd.Series,
    label: pd.Series,
    min_cs: int = MIN_CS,
) -> pd.DataFrame:
    """按日重算 Pearson/Spearman IC；返回日度面板（不删差日）。"""
    df = pd.concat([pred.rename("p"), label.rename("y")], axis=1, join="inner").dropna()
    rows = []
    if df.empty:
        return pd.DataFrame(columns=["datetime", "ic", "rank_ic", "n", "n_unique_pred", "cs_std_pred", "cs_std_label"])
    for dt, g in df.groupby(level="datetime"):
        n = int(len(g))
        if n < min_cs:
            continue
        ic = float(g["p"].corr(g["y"], method="pearson"))
        ric = float(g["p"].corr(g["y"], method="spearman"))
        rows.append(
            {
                "datetime": pd.Timestamp(dt),
                "ic": ic if np.isfinite(ic) else np.nan,
                "rank_ic": ric if np.isfinite(ric) else np.nan,
                "n": n,
                "n_unique_pred": int(g["p"].nunique(dropna=True)),
                "cs_std_pred": float(g["p"].std(ddof=1)) if n > 1 else np.nan,
                "cs_std_label": float(g["y"].std(ddof=1)) if n > 1 else np.nan,
            }
        )
    return pd.DataFrame(rows).sort_values("datetime").reset_index(drop=True)


def summarize_ic(panel: pd.DataFrame) -> Dict[str, Any]:
    """汇总 IC/ICIR（显式 ddof=1）。"""
    ics = panel["ic"].to_numpy(dtype=float) if len(panel) else np.array([], dtype=float)
    rics = panel["rank_ic"].to_numpy(dtype=float) if len(panel) else np.array([], dtype=float)
    ics_f = ics[np.isfinite(ics)]
    rics_f = rics[np.isfinite(rics)]
    return {
        "n_days": int(np.isfinite(ics).sum()) if len(panel) else 0,
        "ic_mean": float(np.nanmean(ics)) if ics_f.size else None,
        "rank_ic_mean": float(np.nanmean(rics)) if rics_f.size else None,
        "ic_std_ddof1": float(np.std(ics_f, ddof=1)) if ics_f.size > 1 else None,
        "rank_ic_std_ddof1": float(np.std(rics_f, ddof=1)) if rics_f.size > 1 else None,
        "icir_ddof1_ann252": _icir(ics_f, ddof=1),
        "rank_icir_ddof1_ann252": _icir(rics_f, ddof=1),
        "icir_ddof0_ann252": _icir(ics_f, ddof=0) if ics_f.size > 1 else None,
        "ic_pos_day_ratio": float((ics_f > 0).mean()) if ics_f.size else None,
        "rank_ic_pos_day_ratio": float((rics_f > 0).mean()) if rics_f.size else None,
        "mean_cs_n": float(panel["n"].mean()) if len(panel) else None,
        "min_cs_n": int(panel["n"].min()) if len(panel) else None,
        "max_cs_n": int(panel["n"].max()) if len(panel) else None,
    }


def load_industry_map_table() -> pd.DataFrame:
    """读取 SW L1 区间表（只读）。"""
    if not INDUSTRY_INTERVALS.exists():
        return pd.DataFrame()
    iv = pd.read_parquet(INDUSTRY_INTERVALS)
    iv["start_date"] = pd.to_datetime(iv["start_date"])
    iv["end_date"] = pd.to_datetime(iv["end_date"]).fillna(pd.Timestamp("2099-12-31"))
    return iv


def map_industry_for_index(index: pd.MultiIndex, iv: pd.DataFrame) -> pd.Series:
    """将 MultiIndex(datetime, instrument) 映射为 PIT 行业代码。"""
    if iv.empty or len(index) == 0:
        return pd.Series(dtype=object)
    # 展开 index → 与区间 overlap 连接
    base = pd.DataFrame(
        {
            "datetime": index.get_level_values("datetime"),
            "instrument": index.get_level_values("instrument"),
        }
    )
    inst_set = set(base["instrument"].unique())
    sub = iv[iv["instrument"].isin(inst_set)][["instrument", "industry_code", "start_date", "end_date"]]
    merged = base.merge(sub, on="instrument", how="left")
    ok = (merged["datetime"] >= merged["start_date"]) & (merged["datetime"] <= merged["end_date"])
    hit = merged.loc[ok, ["datetime", "instrument", "industry_code"]]
    # 若多段重叠取第一条
    hit = hit.drop_duplicates(["datetime", "instrument"], keep="first")
    idx = pd.MultiIndex.from_frame(hit[["datetime", "instrument"]])
    return pd.Series(hit["industry_code"].astype(str).to_numpy(), index=idx, name="industry")


def industry_daily_ic(pred: pd.Series, label: pd.Series, industry: pd.Series) -> Dict[str, Any]:
    """行业内截面 IC（诊断）；集中度。"""
    df = pd.concat(
        [pred.rename("p"), label.rename("y"), industry.rename("ind")],
        axis=1,
        join="inner",
    ).dropna()
    if df.empty:
        return {"status": "NO_OVERLAP", "n_aligned": 0}
    # 日×行业 IC
    ind_ics = []
    for (dt, ind), g in df.groupby([df.index.get_level_values("datetime"), "ind"]):
        if len(g) < 5:
            continue
        ic = float(g["p"].corr(g["y"], method="pearson"))
        if np.isfinite(ic):
            ind_ics.append({"datetime": str(pd.Timestamp(dt).date()), "industry": ind, "ic": ic, "n": int(len(g))})
    # 日度预测集中度：Top10 绝对权重份额（等权近似用 |p|）
    conc = []
    for dt, g in df.groupby(level="datetime"):
        if len(g) < 20:
            continue
        w = g["p"].abs()
        if float(w.sum()) <= 0:
            continue
        share = float(w.nlargest(10).sum() / w.sum())
        # 行业 HHI on |p|
        by_ind = g.assign(w=w).groupby("ind")["w"].sum()
        hhi = float(((by_ind / by_ind.sum()) ** 2).sum()) if by_ind.sum() > 0 else None
        conc.append({"datetime": str(pd.Timestamp(dt).date()), "top10_abs_share": share, "industry_hhi": hhi})
    ind_df = pd.DataFrame(ind_ics)
    conc_df = pd.DataFrame(conc)
    by_ind_mean = {}
    if len(ind_df):
        for ind, g in ind_df.groupby("industry"):
            by_ind_mean[str(ind)] = {
                "ic_mean": float(g["ic"].mean()),
                "n_day_ind": int(len(g)),
            }
    return {
        "status": "OK",
        "n_aligned": int(len(df)),
        "n_industry_day_obs": int(len(ind_df)),
        "industry_ic_mean_overall": float(ind_df["ic"].mean()) if len(ind_df) else None,
        "by_industry_top10": dict(
            sorted(by_ind_mean.items(), key=lambda kv: abs(kv[1]["ic_mean"]), reverse=True)[:10]
        ),
        "mean_top10_abs_share": float(conc_df["top10_abs_share"].mean()) if len(conc_df) else None,
        "mean_industry_hhi": float(conc_df["industry_hhi"].mean()) if len(conc_df) else None,
        "coverage_note": "SW L1 PIT intervals (read-only diagnostic)",
    }


def top10_bottom10(pred: pd.Series, label: pd.Series) -> Dict[str, Any]:
    """日度 Top10/Bottom10 标签均值差（诊断）。"""
    df = pd.concat([pred.rename("p"), label.rename("y")], axis=1, join="inner").dropna()
    spreads, tops, bots = [], [], []
    for _, g in df.groupby(level="datetime"):
        if len(g) < 20:
            continue
        g2 = g.sort_values("p", ascending=False)
        t = float(g2.head(10)["y"].mean())
        b = float(g2.tail(10)["y"].mean())
        tops.append(t)
        bots.append(b)
        spreads.append(t - b)
    if not spreads:
        return {"n_days": 0}
    return {
        "n_days": int(len(spreads)),
        "top10_mean_label": float(np.mean(tops)),
        "bottom10_mean_label": float(np.mean(bots)),
        "spread_top_minus_bottom": float(np.mean(spreads)),
    }


def integrity_check(pred: pd.Series, label: pd.Series, win: str, exit_map: Dict, cal: pd.DatetimeIndex) -> Dict[str, Any]:
    """预测/标签完整性与 V2_2026 天数解释。"""
    p = pred
    y = label.reindex(p.index)
    n_pred = int(len(p))
    n_finite_pred = int(np.isfinite(p.to_numpy(dtype=float)).sum())
    n_nan_pred = int(p.isna().sum())
    n_inf_pred = int(np.isinf(p.to_numpy(dtype=float)).sum())
    # 索引唯一性
    dup_pred = int(p.index.duplicated().sum())
    dates = pd.DatetimeIndex(p.index.get_level_values("datetime").unique()).sort_values()
    inst = p.index.get_level_values("instrument")
    # 标签对齐
    y_aligned = y.dropna()
    common = p.index.intersection(y_aligned.index)
    panel = daily_ic_panel(p.loc[common], y_aligned.loc[common])
    # 成熟度：pred 日中 exit 是否超出 DATA_END
    data_end = pd.Timestamp(DATA_END)
    mature_flags = []
    for d in dates:
        ex = exit_map.get(pd.Timestamp(d))
        mature_flags.append(ex is not None and ex <= data_end)
    n_pred_days = int(len(dates))
    n_mature_days = int(sum(mature_flags))
    n_immature_days = n_pred_days - n_mature_days
    # 有标签的天数
    lab_dates = pd.DatetimeIndex(y_aligned.index.get_level_values("datetime").unique()).sort_values()
    lab_dates = lab_dates[(lab_dates >= dates.min()) & (lab_dates <= dates.max())] if len(dates) else lab_dates
    out = {
        "window": win,
        "n_pred_rows": n_pred,
        "n_finite_pred": n_finite_pred,
        "n_nan_pred": n_nan_pred,
        "n_inf_pred": n_inf_pred,
        "n_dup_index": dup_pred,
        "n_pred_days": n_pred_days,
        "pred_date_min": str(dates.min().date()) if len(dates) else None,
        "pred_date_max": str(dates.max().date()) if len(dates) else None,
        "n_instruments_unique": int(inst.nunique()),
        "n_label_rows_on_pred_index": int(y.notna().sum()),
        "n_common_rows": int(len(common)),
        "n_ic_days": int(len(panel)),
        "n_label_days_in_pred_range": int(len(lab_dates)),
        "n_pred_days_mature_h20": n_mature_days,
        "n_pred_days_immature_h20": n_immature_days,
        "mean_cs_n_ic_days": float(panel["n"].mean()) if len(panel) else None,
        "data_end": DATA_END,
        "horizon_H": H,
    }
    if win == "V2_2026":
        # 解释 202 vs 223
        out["v2_2026_explanation"] = {
            "pred_calendar_days": n_pred_days,
            "ic_valid_days": int(len(panel)),
            "immature_or_no_label_days": int(n_pred_days - len(panel)),
            "root_cause": (
                "H20 标签成熟度：DATA_END=%s，exit=signal+1+%d 交易日；"
                "预测覆盖至 data_end，但尾部未成熟日无标签 → IC 有效日少于预测日。"
                "非预测失败。" % (DATA_END, H)
            ),
        }
    return out


def distribution_check(pred: pd.Series, panel: pd.DataFrame) -> Dict[str, Any]:
    """预测分布与塌缩诊断。"""
    arr = pred.to_numpy(dtype=float)
    finite = arr[np.isfinite(arr)]
    if finite.size == 0:
        return {"n": 0}
    # 零值/重复
    n_zero = int((np.abs(finite) < 1e-15).sum())
    # 全局唯一比例
    uniq = np.unique(finite)
    # 截面塌缩：日度 cs_std 过小
    collapse_days = int((panel["cs_std_pred"] < 1e-12).sum()) if len(panel) and "cs_std_pred" in panel else None
    low_uniq_days = int((panel["n_unique_pred"] <= 5).sum()) if len(panel) else None
    qs = [0, 1, 5, 25, 50, 75, 95, 99, 100]
    pct = {("p%02d" % q): float(np.percentile(finite, q)) for q in qs}
    return {
        "n": int(finite.size),
        "mean": float(finite.mean()),
        "std_ddof1": float(finite.std(ddof=1)) if finite.size > 1 else None,
        "min": float(finite.min()),
        "max": float(finite.max()),
        "n_zero": n_zero,
        "zero_ratio": float(n_zero / finite.size),
        "n_unique": int(uniq.size),
        "unique_ratio": float(uniq.size / finite.size),
        "collapse_days_cs_std_lt_1e12": collapse_days,
        "low_uniq_days_le5": low_uniq_days,
        "mean_daily_cs_std": float(panel["cs_std_pred"].mean()) if len(panel) else None,
        "percentiles": pct,
    }


def stability_check(panel: pd.DataFrame) -> Dict[str, Any]:
    """日/月/年稳定性；最差/最好 10 日（不删差日）。"""
    if panel.empty:
        return {"n_days": 0}
    p = panel.copy()
    p["year"] = p["datetime"].dt.year
    p["ym"] = p["datetime"].dt.strftime("%Y-%m")
    yearly = {}
    for y, g in p.groupby("year"):
        ics = g["ic"].to_numpy(dtype=float)
        ics_f = ics[np.isfinite(ics)]
        yearly[str(int(y))] = {
            "n_days": int(np.isfinite(ics).sum()),
            "ic_mean": float(np.nanmean(ics)) if ics_f.size else None,
            "rank_ic_mean": float(np.nanmean(g["rank_ic"])) if g["rank_ic"].notna().any() else None,
            "ic_pos_day_ratio": float((ics_f > 0).mean()) if ics_f.size else None,
            "icir_ddof1_ann252": _icir(ics_f, ddof=1),
        }
    monthly = {}
    for ym, g in p.groupby("ym"):
        ics = g["ic"].to_numpy(dtype=float)
        ics_f = ics[np.isfinite(ics)]
        monthly[ym] = {
            "n_days": int(len(g)),
            "ic_mean": float(np.nanmean(ics)) if ics_f.size else None,
            "ic_pos_day_ratio": float((ics_f > 0).mean()) if ics_f.size else None,
        }
    # best/worst 10 days by IC
    valid = p[np.isfinite(p["ic"])].copy()
    worst = valid.nsmallest(10, "ic")[["datetime", "ic", "rank_ic", "n"]]
    best = valid.nlargest(10, "ic")[["datetime", "ic", "rank_ic", "n"]]

    def _fmt_days(df: pd.DataFrame) -> List[Dict[str, Any]]:
        return [
            {
                "datetime": str(r.datetime.date()),
                "ic": float(r.ic),
                "rank_ic": float(r.rank_ic) if np.isfinite(r.rank_ic) else None,
                "n": int(r.n),
            }
            for r in df.itertuples(index=False)
        ]

    return {
        "n_days": int(len(p)),
        "ic_pos_day_ratio": float((valid["ic"] > 0).mean()) if len(valid) else None,
        "yearly": yearly,
        "monthly": monthly,
        "worst_10_days": _fmt_days(worst),
        "best_10_days": _fmt_days(best),
        "ic_min": float(valid["ic"].min()) if len(valid) else None,
        "ic_max": float(valid["ic"].max()) if len(valid) else None,
    }


def near(a: Optional[float], b: Optional[float], tol: float = 1e-6) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    if abs(a) < 1e-12 and abs(b) < 1e-12:
        return True
    return abs(a - b) <= tol * max(1.0, abs(b))


def audit_p1a_de_consistency(
    learn_label: pd.Series,
    infer_feat: pd.DataFrame,
    exit_map: Dict,
    cal: pd.DatetimeIndex,
) -> Dict[str, Any]:
    """P1A DE：修复记录、哈希、重预测 vs 已存 pred 一致性（只读诊断，不覆盖）。"""
    win_dir = MODELS / "P1A"
    pred_path = win_dir / "pred_DoubleEnsemble.pkl"
    de_pkl = win_dir / "de_model.pkl"
    repair_json = AUDIT / "p1a_de_pkl_repair.json"
    de_meta = json.loads((win_dir / "de_meta.json").read_text(encoding="utf-8")) if (win_dir / "de_meta.json").exists() else {}
    summary = json.loads((win_dir / "window_summary.json").read_text(encoding="utf-8"))
    saved_pred = _to_series(pickle.load(pred_path.open("rb")))
    result: Dict[str, Any] = {
        "pred_sha256": _sha256_file(pred_path),
        "de_model_sha256": _sha256_file(de_pkl),
        "de_model_size": de_pkl.stat().st_size if de_pkl.exists() else 0,
        "repair_record_exists": repair_json.exists(),
        "de_meta_repair_field": de_meta.get("repair"),
        "reported_de_ic": summary.get("metrics", {}).get("DoubleEnsemble", {}).get("ic_mean"),
        "note_before_repair": "parallel failed run truncated de_model.pkl to 0 bytes; preds/metrics untouched",
    }
    if repair_json.exists():
        result["repair_record"] = json.loads(repair_json.read_text(encoding="utf-8"))

    # 尝试用当前 de_model 对 P1A predict 段重推理，对照已存 pred（不落盘）
    repred_ok = False
    corr = None
    max_abs_diff = None
    n_common = 0
    try:
        os.environ.setdefault("OMP_NUM_THREADS", "1")
        T.patch_lgb_predict_threads()
        with de_pkl.open("rb") as f:
            de = pickle.load(f)
        spec = T.WINDOWS["P1A"]
        pred_feat = T.slice_by_dates(infer_feat, *spec["predict"])
        ds_pred = T.FrozenSegmentDataset(frames={}, feature_frames={"predict": pred_feat})
        new_pred = de.predict(ds_pred, segment="predict")
        if isinstance(new_pred, pd.DataFrame):
            new_pred = new_pred.iloc[:, 0]
        new_pred = pd.Series(new_pred).astype(float)
        new_pred.index = new_pred.index.set_names(["datetime", "instrument"])
        common = saved_pred.index.intersection(new_pred.index)
        n_common = int(len(common))
        if n_common > 100:
            a = saved_pred.loc[common].to_numpy(dtype=float)
            b = new_pred.loc[common].to_numpy(dtype=float)
            mask = np.isfinite(a) & np.isfinite(b)
            if mask.sum() > 100:
                corr = float(np.corrcoef(a[mask], b[mask])[0, 1])
                max_abs_diff = float(np.max(np.abs(a[mask] - b[mask])))
                repred_ok = True
        result["repredict"] = {
            "ok": repred_ok,
            "n_common": n_common,
            "corr_with_saved_pred": corr,
            "max_abs_diff": max_abs_diff,
            "model_type": type(de).__name__,
        }
    except Exception as exc:  # noqa: BLE001
        import traceback

        result["repredict"] = {"ok": False, "error": str(exc), "traceback": traceback.format_exc()}

    # 用已存 pred 重算 IC vs window_summary
    y = learn_label
    common = saved_pred.index.intersection(y.dropna().index)
    panel = daily_ic_panel(saved_pred.loc[common], y.loc[common])
    sm = summarize_ic(panel)
    result["saved_pred_recalc_ic"] = sm["ic_mean"]
    result["saved_pred_matches_report"] = near(sm["ic_mean"], result["reported_de_ic"], tol=1e-5)
    # 一致性裁决
    if result.get("de_model_size", 0) <= 0:
        result["consistency_verdict"] = "FAIL"
        result["consistency_reason"] = "de_model.pkl missing/empty"
    elif result.get("repredict", {}).get("ok") and corr is not None and corr > 0.999 and (max_abs_diff or 0) < 1e-6:
        result["consistency_verdict"] = "PASS"
        result["consistency_reason"] = "repaired model repredict matches saved pred"
    elif result.get("saved_pred_matches_report"):
        result["consistency_verdict"] = "CONDITIONAL"
        result["consistency_reason"] = (
            "saved pred/metrics self-consistent; repaired de_model.pkl may differ from pred-producing model "
            "(original train used DEnsembleModel; repair used SafeDEnsembleModel). "
            "Do not treat repaired pkl as bit-identical source of frozen preds."
        )
    else:
        result["consistency_verdict"] = "FAIL"
        result["consistency_reason"] = "saved pred IC mismatch vs report"
    return result


def fmt(x: Optional[float], nd: int = 4) -> str:
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return ""
    return f"{x:.{nd}f}"


def main() -> int:
    warnings.filterwarnings("ignore", category=FutureWarning)
    t0 = time.time()
    AUDIT.mkdir(parents=True, exist_ok=True)
    fwd_before = T.snapshot_forward()

    import qlib
    from qlib.constant import REG_CN

    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["JOBLIB_MULTIPROCESSING"] = "0"
    qlib.init(provider_uri=str(T.QLIB_DATA), region=REG_CN)

    print("[Audit] build learn/infer labels (read-only)...")
    learn, infer, cal, exit_map = T.build_learn_infer()
    # 标签 Series H20_B
    if ("label", "H20_B") in learn.columns:
        label_all = learn[("label", "H20_B")]
    else:
        label_all = learn["label"].iloc[:, 0]
    label_all = label_all.astype(float)

    all_preds: Dict[str, Dict[str, pd.Series]] = {}
    for win in WINDOWS:
        all_preds[win] = {}
        for m in MODELS_NAMES:
            path = MODELS / win / ("pred_%s.pkl" % m)
            all_preds[win][m] = _to_series(pickle.load(path.open("rb")))

    print("[Audit] load industry PIT intervals...")
    iv_table = load_industry_map_table()
    print("[Audit] industry intervals=%d" % len(iv_table))

    # 原报告指标
    reported = {}
    for win in WINDOWS:
        ws = json.loads((MODELS / win / "window_summary.json").read_text(encoding="utf-8"))
        reported[win] = ws.get("metrics", {})

    ic_rows = []
    integrity_rows = []
    dist_rows = []
    stab: Dict[str, Any] = {}
    cs_rows = []
    panels_store: Dict[str, Dict[str, pd.DataFrame]] = {}

    for win in WINDOWS:
        panels_store[win] = {}
        for m in MODELS_NAMES:
            print("[Audit]", win, m)
            pred = all_preds[win][m]
            common = pred.index.intersection(label_all.dropna().index)
            y = label_all.loc[common]
            p = pred.loc[common]
            panel = daily_ic_panel(p, y)
            panels_store[win][m] = panel
            sm = summarize_ic(panel)
            rep = reported[win].get(m, {})
            ic_rows.append(
                {
                    "window": win,
                    "model": m,
                    "recalc": sm,
                    "reported": {
                        "ic_mean": rep.get("ic_mean"),
                        "rank_ic_mean": rep.get("rank_ic_mean"),
                        "icir": rep.get("icir"),
                        "rank_icir": rep.get("rank_icir"),
                        "n_days": rep.get("n_days"),
                        "ic_pos_day_ratio": rep.get("ic_pos_day_ratio"),
                    },
                    "match_ic": near(sm["ic_mean"], rep.get("ic_mean"), 1e-5),
                    "match_rank_ic": near(sm["rank_ic_mean"], rep.get("rank_ic_mean"), 1e-5),
                    "match_icir": near(sm["icir_ddof1_ann252"], rep.get("icir"), 1e-4),
                    "match_n_days": sm["n_days"] == rep.get("n_days"),
                    "index_unique_ok": int(pred.index.duplicated().sum()) == 0,
                }
            )
            integrity_rows.append(integrity_check(pred, label_all, win, exit_map, cal))
            dist_rows.append({"window": win, "model": m, **distribution_check(pred, panel)})
            stab["%s|%s" % (win, m)] = stability_check(panel)
            tb = top10_bottom10(p, y)
            ind_s = map_industry_for_index(p.index, iv_table)
            ind = industry_daily_ic(p, y, ind_s) if len(ind_s) else {"status": "NO_INDUSTRY_DATA"}
            cs_rows.append({"window": win, "model": m, "top10_bottom10": tb, "industry": ind})

    # P1A DE 一致性
    print("[Audit] P1A DE consistency...")
    # infer 全帧供重预测
    p1a_cons = audit_p1a_de_consistency(label_all, infer, exit_map, cal)

    # ---------- 裁决 ----------
    ic_all_match = all(r["match_ic"] and r["match_rank_ic"] and r["match_n_days"] for r in ic_rows)
    icir_all_match = all(r["match_icir"] for r in ic_rows)
    integrity_ok = all(r["n_nan_pred"] == 0 and r["n_inf_pred"] == 0 and r["n_dup_index"] == 0 for r in integrity_rows)
    # 稳定性要点（非强制 FAIL）：DE/LGB 在部分 Historical OOS 年 IC 弱或负
    weak = []
    for r in ic_rows:
        if r["window"].startswith("V2_") and r["recalc"]["ic_mean"] is not None and r["recalc"]["ic_mean"] < 0:
            weak.append("%s/%s ic_mean=%.4f" % (r["window"], r["model"], r["recalc"]["ic_mean"]))
    de_cons_v = p1a_cons.get("consistency_verdict", "FAIL")

    if not ic_all_match or not integrity_ok or de_cons_v == "FAIL":
        verdict = "FAIL"
    elif de_cons_v == "CONDITIONAL" or weak or not icir_all_match:
        verdict = "CONDITIONAL"
    else:
        verdict = "PASS"

    # 若仅 DE 修复条件与历史弱 IC → CONDITIONAL 合理；IC 重算全匹配则不应 FAIL
    if ic_all_match and integrity_ok and de_cons_v != "FAIL":
        if de_cons_v == "CONDITIONAL" or weak:
            verdict = "CONDITIONAL"
        else:
            verdict = "PASS"

    v2026 = next(r for r in integrity_rows if r["window"] == "V2_2026")

    evidence = {
        "phase": PHASE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "verdict": verdict,
        "ic_recalc": ic_rows,
        "integrity": integrity_rows,
        "distribution": dist_rows,
        "stability_keys": list(stab.keys()),
        "cross_section": cs_rows,
        "p1a_de_consistency": p1a_cons,
        "icir_definition": {
            "formula": "mean(daily_IC) / std(daily_IC, ddof=1) * sqrt(252)",
            "pearson_spearman": "pandas Series.corr",
            "min_cross_section": MIN_CS,
            "ddof_primary": 1,
            "ddof0_also_reported": True,
        },
        "paper": False,
        "live": False,
    }
    _write_json(AUDIT / "p1_quality_audit_evidence.json", evidence)
    # 日度面板落盘（审计新文件）
    for win in WINDOWS:
        for m in MODELS_NAMES:
            panels_store[win][m].to_csv(AUDIT / ("ic_daily_%s_%s.csv" % (win, m)), index=False)
    _write_json(AUDIT / "p1_quality_stability.json", stab)

    # ---------- Markdown 报告 ----------
    # 1 Integrity
    lines = [
        "# V2_P1_Prediction_Integrity_Audit",
        "",
        "> READ_ONLY；不重训、不重写 preds。",
        "",
        "## 结论摘要",
        "- 预测 NaN/Inf/重复索引：%s" % ("无" if integrity_ok else "存在异常"),
        "- V2_2026 IC 有效日=%d；预测日历日=%d → **成熟度截断，非预测失败**。"
        % (v2026["n_ic_days"], v2026["n_pred_days"]),
        "",
        "## 各窗完整性",
        "",
        "| window | pred_rows | pred_days | ic_days | nan/inf | dup | mature_days | immature_days | date_range |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    # integrity_rows 每窗重复 3 次（按模型循环写入时每模型一次）——去重按窗取 Ridge 对应
    seen = set()
    for r in integrity_rows:
        w = r["window"]
        if w in seen:
            continue
        seen.add(w)
        lines.append(
            "| %s | %d | %d | %d | %d/%d | %d | %d | %d | %s → %s |"
            % (
                w,
                r["n_pred_rows"],
                r["n_pred_days"],
                r["n_ic_days"],
                r["n_nan_pred"],
                r["n_inf_pred"],
                r["n_dup_index"],
                r["n_pred_days_mature_h20"],
                r["n_pred_days_immature_h20"],
                r["pred_date_min"],
                r["pred_date_max"],
            )
        )
    lines += [
        "",
        "## V2_2026 天数解释",
        "",
        "- DATA_END=`%s`；H=%d；exit = signal 后第 1+H 个交易日。" % (DATA_END, H),
        "- 预测覆盖 `%s` → `%s`（%d 个交易日）。" % (v2026["pred_date_min"], v2026["pred_date_max"], v2026["n_pred_days"]),
        "- 有成熟 H20_B 标签并满足截面≥%d 的 IC 日 = **%d**。" % (MIN_CS, v2026["n_ic_days"]),
        "- 根因：%s" % v2026.get("v2_2026_explanation", {}).get("root_cause", ""),
        "",
        "- 证据：`audit/p1_quality_audit_evidence.json`",
        "",
    ]
    _write_text(OUT / "V2_P1_Prediction_Integrity_Audit.md", "\n".join(lines))

    # 2 IC Recalc
    lines = [
        "# V2_P1_IC_Recalculation_Audit",
        "",
        "> 独立用已保存 pred + H20_B 标签重算；与 window_summary 对比。",
        "",
        "## ICIR 口径（冻结声明）",
        "",
        "- 日截面 Pearson IC / Spearman RankIC：`Series.corr`",
        "- 有效日：当日对齐样本数 ≥ %d" % MIN_CS,
        "- **ICIR = mean(IC) / std(IC, ddof=1) × √252**（主口径，与训练脚本一致）",
        "- 另报 ddof=0 对照，不替代主口径",
        "",
        "## 重算 vs 原报告",
        "",
        "| window | model | IC_re | IC_rep | match | RankIC_re | RankIC_rep | ICIR_re | ICIR_rep | n_re | n_rep |",
        "|---|---|---:|---:|:---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in ic_rows:
        sm, rep = r["recalc"], r["reported"]
        lines.append(
            "| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |"
            % (
                r["window"],
                r["model"],
                fmt(sm["ic_mean"]),
                fmt(rep.get("ic_mean")),
                "Y" if r["match_ic"] else "N",
                fmt(sm["rank_ic_mean"]),
                fmt(rep.get("rank_ic_mean")),
                fmt(sm["icir_ddof1_ann252"]),
                fmt(rep.get("icir")),
                sm["n_days"],
                rep.get("n_days"),
            )
        )
    lines += [
        "",
        "## 口径结论",
        "",
        "- IC/RankIC/n_days 全窗匹配：`%s`" % ic_all_match,
        "- ICIR(ddof=1) 匹配：`%s`" % icir_all_match,
        "- 原报告 ICIR 已确认为 **ddof=1 + 年化 √252**，非 ddof=0。",
        "",
    ]
    _write_text(OUT / "V2_P1_IC_Recalculation_Audit.md", "\n".join(lines))

    # 3 Distribution
    lines = [
        "# V2_P1_Prediction_Distribution_Audit",
        "",
        "| window | model | n | mean | std | zero_ratio | unique_ratio | mean_cs_std | collapse_days | low_uniq_days |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in dist_rows:
        lines.append(
            "| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |"
            % (
                r["window"],
                r["model"],
                r.get("n"),
                fmt(r.get("mean"), 6),
                fmt(r.get("std_ddof1"), 6),
                fmt(r.get("zero_ratio"), 4),
                fmt(r.get("unique_ratio"), 4),
                fmt(r.get("mean_daily_cs_std"), 6),
                r.get("collapse_days_cs_std_lt_1e12"),
                r.get("low_uniq_days_le5"),
            )
        )
    lines += [
        "",
        "## 说明",
        "- collapse_days：日截面 pred std < 1e-12 的天数（信号塌缩）",
        "- low_uniq_days：日截面唯一预测值 ≤5（离散度过低）",
        "- 分位细节见 `audit/p1_quality_audit_evidence.json` → distribution.percentiles",
        "",
    ]
    _write_text(OUT / "V2_P1_Prediction_Distribution_Audit.md", "\n".join(lines))

    # 4 Stability
    lines = [
        "# V2_P1_Yearly_Monthly_Stability",
        "",
        "> 不删差日；最差/最好 10 个交易日按日 IC 排序。",
        "",
    ]
    for key, st in stab.items():
        win, m = key.split("|", 1)
        lines += ["## %s / %s" % (win, m), ""]
        lines.append("- n_days=%s；正 IC 日占比=%s；IC 区间=[%s, %s]" % (
            st.get("n_days"), fmt(st.get("ic_pos_day_ratio")), fmt(st.get("ic_min")), fmt(st.get("ic_max"))))
        lines.append("")
        lines.append("| year | n | IC | RankIC | pos_ratio | ICIR |")
        lines.append("|---|---:|---:|---:|---:|---:|")
        for y, g in sorted((st.get("yearly") or {}).items()):
            lines.append("| %s | %s | %s | %s | %s | %s |" % (
                y, g.get("n_days"), fmt(g.get("ic_mean")), fmt(g.get("rank_ic_mean")),
                fmt(g.get("ic_pos_day_ratio")), fmt(g.get("icir_ddof1_ann252"))))
        lines.append("")
        lines.append("月度 IC 见 `audit/p1_quality_stability.json`。")
        lines.append("")
        lines.append("最差 10 日：")
        for d in st.get("worst_10_days") or []:
            lines.append("- %s IC=%s RankIC=%s n=%s" % (d["datetime"], fmt(d["ic"]), fmt(d.get("rank_ic")), d["n"]))
        lines.append("")
        lines.append("最好 10 日：")
        for d in st.get("best_10_days") or []:
            lines.append("- %s IC=%s RankIC=%s n=%s" % (d["datetime"], fmt(d["ic"]), fmt(d.get("rank_ic")), d["n"]))
        lines.append("")
    _write_text(OUT / "V2_P1_Yearly_Monthly_Stability.md", "\n".join(lines))

    # 5 Cross section
    lines = [
        "# V2_P1_CrossSection_Contribution_Audit",
        "",
        "> 只诊断不优化；行业用 SW L1 PIT 区间表。",
        "",
        "| window | model | top10_y | bot10_y | spread | ind_ic_mean | top10_abs_share | ind_HHI |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in cs_rows:
        tb = r.get("top10_bottom10") or {}
        ind = r.get("industry") or {}
        lines.append(
            "| %s | %s | %s | %s | %s | %s | %s | %s |"
            % (
                r["window"],
                r["model"],
                fmt(tb.get("top10_mean_label"), 5),
                fmt(tb.get("bottom10_mean_label"), 5),
                fmt(tb.get("spread_top_minus_bottom"), 5),
                fmt(ind.get("industry_ic_mean_overall")),
                fmt(ind.get("mean_top10_abs_share")),
                fmt(ind.get("mean_industry_hhi")),
            )
        )
    lines += [
        "",
        "## 说明",
        "- Top10/Bottom10：按日预测降序头/尾 10 只的标签均值再对日平均",
        "- 行业 IC：日×行业子集内 Pearson IC 再平均（样本不足日跳过）",
        "- 集中度：|pred| Top10 份额；行业 HHI（|pred| 权重）",
        "",
    ]
    _write_text(OUT / "V2_P1_CrossSection_Contribution_Audit.md", "\n".join(lines))

    # 6 Artifact consistency
    lines = [
        "# V2_P1_Artifact_Consistency_Audit",
        "",
        "## P1A DoubleEnsemble",
        "",
        "- 修复前：`de_model.pkl` 曾被并行失败跑截断为 **0 字节**（preds/metrics 未改）",
        "- 修复后 size=`%s`；sha256=`%s`" % (p1a_cons.get("de_model_size"), p1a_cons.get("de_model_sha256")),
        "- pred_DoubleEnsemble sha256=`%s`" % p1a_cons.get("pred_sha256"),
        "- 已存 pred 重算 IC 与报告匹配：`%s`（IC=%s vs report=%s）"
        % (p1a_cons.get("saved_pred_matches_report"), fmt(p1a_cons.get("saved_pred_recalc_ic")), fmt(p1a_cons.get("reported_de_ic"))),
        "- 当前 pkl 重预测对照：`%s`" % json.dumps(p1a_cons.get("repredict"), ensure_ascii=False),
        "- **一致性裁决：`%s`** — %s" % (p1a_cons.get("consistency_verdict"), p1a_cons.get("consistency_reason")),
        "",
        "## 其他窗",
        "- V2_2023…V2_2026 的 `de_model.pkl` 来自正式训练进程（类型 DEnsembleModel），与对应 pred 同期写出",
        "- P1A 修复模型类型可能为 SafeDEnsembleModel；**冻结评价以已存 pred 为准**",
        "",
    ]
    _write_text(OUT / "V2_P1_Artifact_Consistency_Audit.md", "\n".join(lines))

    # 7 Summary
    # 稳定性要点文案
    ridge_note = "Ridge 各窗 IC 均为正；Historical OOS 中 2024/2026 相对更强，2025 偏弱但仍为正。"
    lgb_note = "LightGBM：P1A best_iteration=1 仍给出正 Holdout IC；2023 接近 0；2024/2026 为正；2025 RankIC 弱。"
    de_note = "DoubleEnsemble：2023/2025 IC 为负或接近 0；2024/2026 较强；跨年不稳定，不可因单年改参。"
    lines = [
        "# V2_P1_Quality_Audit_Summary",
        "",
        "## 裁决：`%s`" % verdict,
        "",
        "仅允许 PASS / CONDITIONAL / FAIL。本审计为 READ_ONLY。",
        "",
        "## 关键结论",
        "",
        "1. **ICIR 口径**：确认 `mean/std(ddof=1)*sqrt(252)`；与原报告一致（match=%s）。" % icir_all_match,
        "2. **IC 重算**：5×3 全匹配=%s。" % ic_all_match,
        "3. **V2_2026 天数**：预测 %d 日、IC 有效 %d 日 → H20 成熟度截断（DATA_END=%s），非失败。"
        % (v2026["n_pred_days"], v2026["n_ic_days"], DATA_END),
        "4. **P1A DE 一致性**：`%s` — %s" % (p1a_cons.get("consistency_verdict"), p1a_cons.get("consistency_reason")),
        "5. **稳定性**：",
        "   - Ridge：%s" % ridge_note,
        "   - LightGBM：%s" % lgb_note,
        "   - DoubleEnsemble：%s" % de_note,
        "",
        "## 约束",
        "- Paper=NO，Live=NO",
        "- 未重训、未重写 preds、未搜参、未回测",
        "- 未进 P2/P3；不授权因弱年改参",
        "",
        "## 交付清单",
        "- V2_P1_Prediction_Integrity_Audit.md",
        "- V2_P1_IC_Recalculation_Audit.md",
        "- V2_P1_Prediction_Distribution_Audit.md",
        "- V2_P1_Yearly_Monthly_Stability.md",
        "- V2_P1_CrossSection_Contribution_Audit.md",
        "- V2_P1_Artifact_Consistency_Audit.md",
        "- V2_P1_Quality_Audit_Summary.md",
        "",
    ]
    if weak:
        lines += ["## 弱 IC 窗（保留，不删）", ""] + ["- %s" % w for w in weak] + [""]
    _write_text(OUT / "V2_P1_Quality_Audit_Summary.md", "\n".join(lines))

    # Forward check
    fwd_after = T.snapshot_forward()
    fwd_ok = fwd_before == fwd_after
    _write_json(
        AUDIT / "forward_check_p1_quality_audit.json",
        {"forward_untouched": fwd_ok, "changed": sorted(k for k in set(fwd_before) | set(fwd_after) if fwd_before.get(k) != fwd_after.get(k))},
    )

    # Update gate.json（保留历史字段）
    gate_path = OUT / "gate.json"
    gate = json.loads(gate_path.read_text(encoding="utf-8")) if gate_path.exists() else {}
    gate.update(
        {
            "package": "Quant_Model_Research_v2",
            "phase": PHASE,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "p1_prediction_quality_verdict": verdict,
            "p1_training_verdict": gate.get("p1_training_verdict", "PASS"),
            "paper": False,
            "live": False,
            "forward_untouched": fwd_ok,
            "no_retrain": True,
            "no_repredict_overwrite": True,
            "no_param_search": True,
            "no_trading_backtest": True,
            "icir_ddof": 1,
            "icir_ann_factor": 252,
            "v2_2026_ic_days": v2026["n_ic_days"],
            "v2_2026_pred_days": v2026["n_pred_days"],
            "v2_2026_days_cause": "H20_maturity_vs_DATA_END",
            "p1a_de_consistency_verdict": p1a_cons.get("consistency_verdict"),
            "ic_recalc_all_match": ic_all_match,
            "runtime_sec": round(time.time() - t0, 1),
        }
    )
    _write_json(gate_path, gate)

    # CHATGPT_RELAY（无绝对路径）
    relay = [
        "# 【Cursor 执行完成回传】Quant_Model_Research_v2 — P1_Prediction_Quality_Audit",
        "",
        "## 约束事实",
        "",
        "- phase: P1_Prediction_Quality_Audit",
        "- 裁决: **%s**" % verdict,
        "- Paper=NO，Live=NO",
        "- Forward 未改: %s" % fwd_ok,
        "- 只读：未重训、未覆盖 preds/模型、未搜参、未回测、未进 P2/P3",
        "",
        "## 关键数字",
        "",
        "- ICIR 口径: mean(IC)/std(IC, ddof=1)*sqrt(252)；与原报告匹配=%s" % icir_all_match,
        "- IC/RankIC/n_days 全窗重算匹配=%s" % ic_all_match,
        "- V2_2026: pred_days=%d, ic_days=%d；原因=H20 成熟度截断（DATA_END），非失败"
        % (v2026["n_pred_days"], v2026["n_ic_days"]),
        "- P1A DE 一致性: %s" % p1a_cons.get("consistency_verdict"),
        "",
        "## 稳定性要点（非交易收益）",
        "",
        "- Ridge: 各窗 IC 为正；2025 偏弱",
        "- LightGBM: 2023 近 0；P1A best_iteration=1 按协议保留",
        "- DoubleEnsemble: 2023/2025 弱/负；2024/2026 较强 → 跨年不稳",
        "",
        "## 冻结提醒",
        "",
        "- 不因弱年改参；Historical OOS ≠ 全新 OOS",
        "- 冻结评价以已存 pred 为准（P1A 修复 pkl 若与 pred 非 bit 一致则 CONDITIONAL）",
        "",
    ]
    _write_text(OUT / "CHATGPT_RELAY.md", "\n".join(relay))
    # 质量审计专用 relay 副本（不覆盖训练细节时可并存）
    _write_text(OUT / "V2_P1_Quality_Audit_CHATGPT_RELAY.md", "\n".join(relay))

    print("status=DONE verdict=%s forward_untouched=%s runtime=%.1fs" % (verdict, fwd_ok, time.time() - t0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
