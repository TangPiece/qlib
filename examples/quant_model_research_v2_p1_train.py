#!/usr/bin/env python3
"""Quant_Model_Research_v2 —— P1 正式训练（ChatGPT 已签发 training_authorized=true）。

严格按冻结协议：P1-A + P1-B Final Fit；三模型 Ridge/LGB/DE。
禁止：搜参、改参重训、交易回测、P2/P3、改 Forward/v1/ALSTM/COST_V1。
Paper=NO，Live=NO；不调用 AI Relay。
"""

from __future__ import annotations

import hashlib
import json
import pickle
import re
import sys
import time
import warnings
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd
import yaml

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_QLIB_ROOT = _QLIB_EXAMPLES.parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
if str(_QLIB_ROOT) not in sys.path:
    sys.path.insert(0, str(_QLIB_ROOT))

PACKAGE = "Quant_Model_Research_v2"
PHASE = "P1_Training"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()
DATA_END = "2026-12-04"
MARKET = "csi300"
HANDLER_START = "2016-01-04"
LABEL_EXPR_H20_A = "Ref($open, -21)/Ref($open, -1) - 1"
H = 20
SEED = 2026
AUTH_SOURCE = "ChatGPT P1 训练正式授权"

RIDGE_KW = {"estimator": "ridge", "alpha": 1.0, "fit_intercept": False, "include_valid": False}
LGB_KW = {
    "loss": "mse",
    "learning_rate": 0.05,
    "num_leaves": 31,
    "max_depth": -1,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 5,
    "lambda_l1": 0.0,
    "lambda_l2": 1.0,
    "min_data_in_leaf": 100,
    "max_bin": 255,
    "num_boost_round": 1000,
    "early_stopping_rounds": 50,
    "seed": SEED,
    "num_threads": 1,
}
DE_KW = {
    "base_model": "gbm",
    "loss": "mse",
    "num_models": 3,
    "enable_sr": True,
    "enable_fs": True,
    "alpha1": 1.0,
    "alpha2": 1.0,
    "bins_sr": 10,
    "bins_fs": 5,
    "decay": 0.5,
    "sample_ratios": [0.8, 0.7, 0.6, 0.5, 0.4],
    "sub_weights": [1, 1, 1],
    "epochs": 28,
    "early_stopping_rounds": None,
    "colsample_bytree": 0.8,
    "learning_rate": 0.05,
    "subsample": 0.8,
    "lambda_l1": 0.0,
    "lambda_l2": 1.0,
    "max_depth": -1,
    "num_leaves": 31,
    "num_threads": 1,
    "verbosity": -1,
    "seed": SEED,
}

# 窗定义
WINDOWS = {
    "P1A": {
        "fit_train": ("2017-01-01", "2020-12-31"),
        "valid": ("2021-01-01", "2021-12-31"),
        "final_fit": ("2017-01-01", "2021-12-31"),
        "predict": ("2022-01-01", "2022-12-31"),
        "predict_name": "Holdout_2022",
        "oos_label": "IS_Holdout_2022",
    },
    "V2_2023": {
        "fit_train": ("2017-01-01", "2021-12-31"),
        "valid": ("2022-01-01", "2022-12-31"),
        "final_fit": ("2017-01-01", "2022-12-31"),
        "predict": ("2023-01-01", "2023-12-31"),
        "predict_name": "Historical_OOS_2023",
        "oos_label": "Historical_OOS_2023",
    },
    "V2_2024": {
        "fit_train": ("2017-01-01", "2022-12-31"),
        "valid": ("2023-01-01", "2023-12-31"),
        "final_fit": ("2017-01-01", "2023-12-31"),
        "predict": ("2024-01-01", "2024-12-31"),
        "predict_name": "Historical_OOS_2024",
        "oos_label": "Historical_OOS_2024",
    },
    "V2_2025": {
        "fit_train": ("2017-01-01", "2023-12-31"),
        "valid": ("2024-01-01", "2024-12-31"),
        "final_fit": ("2017-01-01", "2024-12-31"),
        "predict": ("2025-01-01", "2025-12-31"),
        "predict_name": "Historical_OOS_2025",
        "oos_label": "Historical_OOS_2025",
    },
    "V2_2026": {
        "fit_train": ("2017-01-01", "2024-12-31"),
        "valid": ("2025-01-01", "2025-12-31"),
        "final_fit": ("2017-01-01", "2025-12-31"),
        "predict": ("2026-01-01", DATA_END),
        "predict_name": "Historical_OOS_2026",
        "oos_label": "Historical_OOS_2026",
    },
}


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


def _write_json(path: Path, obj: Any) -> None:
    """写 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (datetime, pd.Timestamp)):
            return str(o)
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


def _write_text(path: Path, text: str) -> None:
    """写文本。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _sha256_file(path: Path) -> str:
    """文件哈希。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    """Forward 指纹。"""
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256_file(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def config_hash(obj: Any) -> str:
    """配置哈希。"""
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def index_fingerprint(idx: pd.Index) -> str:
    """索引指纹。"""
    if isinstance(idx, pd.MultiIndex):
        rows = [f"{a}|{b}" for a, b in idx.tolist()]
    else:
        rows = [str(x) for x in idx.tolist()]
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()


# ---------------------------------------------------------------------------
# Frozen Dataset：H20_B + purge 后供三模型共用
# ---------------------------------------------------------------------------


class FrozenSegmentDataset:
    """最小 Dataset 适配器：prepare 返回已处理的 feature/label 帧。"""

    def __init__(self, frames: Dict[str, pd.DataFrame], feature_frames: Optional[Dict[str, pd.DataFrame]] = None):
        """frames: learn 用（含 label）；feature_frames: infer/预测用（可无 label）。"""
        self.frames = frames
        self.feature_frames = feature_frames or {}
        self.segments = {k: None for k in frames}  # LGBModel 检查 "train" in segments

    def prepare(
        self,
        segment: Union[str, List[str]],
        col_set=("feature", "label"),
        data_key=None,
    ):
        """兼容 Model.fit/predict 的 prepare 接口。"""
        if isinstance(segment, list):
            return [self.prepare(s, col_set=col_set, data_key=data_key) for s in segment]
        # 预测：优先 feature_frames
        if col_set == "feature" or col_set == ["feature"]:
            src = self.feature_frames.get(segment, self.frames.get(segment))
            if src is None:
                raise KeyError(segment)
            return src["feature"] if "feature" in src.columns.get_level_values(0) else src
        df = self.frames[segment]
        if col_set is None or col_set == "all":
            return df
        if isinstance(col_set, (list, tuple)):
            cols = []
            for c in col_set:
                cols.extend([x for x in df.columns if x[0] == c])
            return df.loc[:, cols]
        return df[[c for c in df.columns if c[0] == col_set]]


def apply_h20_b(df: pd.DataFrame) -> pd.DataFrame:
    """H20_A → H20_B（日截面去均值），保留 H20_A。"""
    out = df.copy()
    lab = out["label"]
    col = lab.columns[0]
    s = lab[col]
    mu = s.groupby(level="datetime").transform("mean")
    out = out.drop(columns=[("label", c) for c in lab.columns])
    out[("label", "H20_B")] = s - mu
    out[("label", "H20_A")] = s
    # 训练主标签列名保持单列给部分模型：用 H20_B 作为唯一 label 列供 fit
    # Linear/LGB/DE 取 label 全列 squeeze；若两列会报错 → 拟合帧只留 H20_B
    return out


def label_for_fit(df: pd.DataFrame) -> pd.DataFrame:
    """拟合用：label 仅保留 H20_B 一列（LGB/DE 要求单标签）。"""
    out = df.copy()
    if ("label", "H20_A") in out.columns:
        out = out.drop(columns=[("label", "H20_A")])
    return out


def build_exit_map(cal: pd.DatetimeIndex) -> Dict[pd.Timestamp, Optional[pd.Timestamp]]:
    """signal → exit。"""
    pos = {d: i for i, d in enumerate(cal)}
    out: Dict[pd.Timestamp, Optional[pd.Timestamp]] = {}
    for d, i in pos.items():
        j = i + 1 + H
        out[pd.Timestamp(d)] = pd.Timestamp(cal[j]) if j < len(cal) else None
    return out


def apply_purge(df: pd.DataFrame, exit_map: Dict, cutoff: pd.Timestamp) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """H20 maturity purge。"""
    dts = df.index.get_level_values("datetime")
    keep, n_purge, n_oob = [], 0, 0
    for d in dts:
        ex = exit_map.get(pd.Timestamp(d))
        if ex is None:
            keep.append(False)
            n_oob += 1
            n_purge += 1
        elif ex > cutoff:
            keep.append(False)
            n_purge += 1
        else:
            keep.append(True)
    mask = np.array(keep, dtype=bool)
    return df.loc[mask], {
        "maturity_cutoff": str(pd.Timestamp(cutoff).date()),
        "n_before": int(len(df)),
        "n_after": int(mask.sum()),
        "n_purged": int(n_purge),
        "n_oob_exit": int(n_oob),
    }


def slice_by_dates(df: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    """按 datetime 层切片。"""
    dts = df.index.get_level_values("datetime")
    m = (dts >= pd.Timestamp(start)) & (dts <= pd.Timestamp(end))
    return df.loc[m]


# ---------------------------------------------------------------------------
# 评价
# ---------------------------------------------------------------------------


def daily_ic_metrics(pred: pd.Series, label: pd.Series) -> Dict[str, Any]:
    """日截面 IC/RankIC 及稳定性。"""
    df = pd.concat([pred.rename("p"), label.rename("y")], axis=1).dropna()
    if df.empty or not isinstance(df.index, pd.MultiIndex):
        return {"ic_mean": None, "rank_ic_mean": None, "n_days": 0}
    # datetime 层
    names = list(df.index.names)
    lvl = 0 if names[0] in ("datetime", "date") else 1
    ics, rics, day_keys = [], [], []
    for key, g in df.groupby(level=lvl):
        if len(g) < 5:
            continue
        ic = g["p"].corr(g["y"], method="pearson")
        ric = g["p"].corr(g["y"], method="spearman")
        if np.isfinite(ic):
            ics.append(float(ic))
            day_keys.append(key)
        if np.isfinite(ric):
            rics.append(float(ric))
    ics_a = np.asarray(ics, dtype=float)
    rics_a = np.asarray(rics, dtype=float)
    def _icir(a):
        if a.size < 2 or np.std(a, ddof=1) < 1e-12:
            return None
        return float(a.mean() / a.std(ddof=1) * np.sqrt(252))

    # 年度
    yearly = {}
    if day_keys:
        tmp = pd.DataFrame({"ic": ics_a[: len(day_keys)], "dt": pd.to_datetime(day_keys)})
        # 对齐长度：ics 与 day_keys 同步构建
        tmp = pd.DataFrame({"ic": ics, "ric": rics[: len(ics)] if len(rics) >= len(ics) else rics + [np.nan] * (len(ics) - len(rics)), "dt": pd.to_datetime(day_keys)})
        for y, g in tmp.groupby(tmp["dt"].dt.year):
            yearly[str(int(y))] = {
                "ic_mean": float(g["ic"].mean()) if g["ic"].notna().any() else None,
                "rank_ic_mean": float(g["ric"].mean()) if g["ric"].notna().any() else None,
                "n_days": int(g["ic"].notna().sum()),
            }
    # 月度
    monthly = {}
    if day_keys:
        tmp = pd.DataFrame({"ic": ics, "ric": (rics + [np.nan] * max(0, len(ics) - len(rics)))[: len(ics)], "dt": pd.to_datetime(day_keys)})
        for (y, m), g in tmp.groupby([tmp["dt"].dt.year, tmp["dt"].dt.month]):
            monthly["%04d-%02d" % (int(y), int(m))] = {
                "ic_mean": float(g["ic"].mean()) if len(g) else None,
                "n_days": int(len(g)),
            }
    pred_arr = pred.to_numpy(dtype=float)
    pred_arr = pred_arr[np.isfinite(pred_arr)]
    # 分位单调：按预测分 5 组看标签均值
    mono = None
    try:
        al = pd.concat([pred.rename("p"), label.rename("y")], axis=1).dropna()
        al["q"] = pd.qcut(al["p"], 5, labels=False, duplicates="drop")
        means = al.groupby("q")["y"].mean().to_dict()
        mono = {str(k): float(v) for k, v in means.items()}
    except Exception:  # noqa: BLE001
        mono = None
    # Top10/Bottom10 诊断（按日）
    top_bot = {"top10_mean_label": None, "bottom10_mean_label": None}
    try:
        tb_t, tb_b, n = [], [], 0
        for _, g in df.groupby(level=lvl):
            if len(g) < 20:
                continue
            g2 = g.sort_values("p")
            tb_b.append(float(g2.head(10)["y"].mean()))
            tb_t.append(float(g2.tail(10)["y"].mean()))
            n += 1
        if n:
            top_bot = {
                "top10_mean_label": float(np.mean(tb_t)),
                "bottom10_mean_label": float(np.mean(tb_b)),
                "spread_top_minus_bottom": float(np.mean(tb_t) - np.mean(tb_b)),
                "n_days": n,
            }
    except Exception:  # noqa: BLE001
        pass
    return {
        "ic_mean": float(ics_a.mean()) if ics_a.size else None,
        "rank_ic_mean": float(rics_a.mean()) if rics_a.size else None,
        "icir": _icir(ics_a),
        "rank_icir": _icir(rics_a),
        "ic_pos_day_ratio": float((ics_a > 0).mean()) if ics_a.size else None,
        "n_days": int(ics_a.size),
        "yearly": yearly,
        "monthly_n_keys": len(monthly),
        "monthly_sample": {k: monthly[k] for k in list(monthly)[:6]},
        "pred_dist": {
            "n": int(pred_arr.size),
            "mean": float(pred_arr.mean()) if pred_arr.size else None,
            "std": float(pred_arr.std(ddof=1)) if pred_arr.size > 1 else None,
            "min": float(pred_arr.min()) if pred_arr.size else None,
            "max": float(pred_arr.max()) if pred_arr.size else None,
            "p01": float(np.percentile(pred_arr, 1)) if pred_arr.size else None,
            "p99": float(np.percentile(pred_arr, 99)) if pred_arr.size else None,
        },
        "quantile_means": mono,
        "top10_bottom10": top_bot,
    }


# ---------------------------------------------------------------------------
# 训练
# ---------------------------------------------------------------------------


def train_window(
    name: str,
    spec: Dict[str, Any],
    learn_all: pd.DataFrame,
    infer_all: pd.DataFrame,
    exit_map: Dict,
    cal: pd.DatetimeIndex,
    out_dir: Path,
) -> Dict[str, Any]:
    """单窗：LGB 早停 → 三模型 Final Fit → 预测评价。"""
    from qlib.contrib.model.linear import LinearModel
    from qlib.contrib.model.gbdt import LGBModel
    from qlib.workflow import R

    def _cut(s: str) -> pd.Timestamp:
        t = pd.Timestamp(s)
        sub = cal[cal <= t]
        return pd.Timestamp(sub[-1]) if len(sub) else t

    log = {"window": name, "steps": {}}
    print("\n==== WINDOW %s ====" % name)

    # --- 切片 ---
    ft = slice_by_dates(learn_all, *spec["fit_train"])
    va = slice_by_dates(learn_all, *spec["valid"])
    ff_raw = slice_by_dates(learn_all, *spec["final_fit"])
    # Final Fit purge
    ff_cut = _cut(spec["final_fit"][1])
    ff, purge_stats = apply_purge(ff_raw, exit_map, ff_cut)
    # Valid / Fit-Train 也做对应 purge（早停阶段）
    ft_p, ft_purge = apply_purge(ft, exit_map, _cut(spec["fit_train"][1]))
    va_p, va_purge = apply_purge(va, exit_map, _cut(spec["valid"][1]))

    ff_fit = label_for_fit(ff)
    ft_fit = label_for_fit(ft_p)
    va_fit = label_for_fit(va_p)

    # 预测特征 + 评价标签（predict 段；标签需成熟则自然 NaN）
    pred_feat = slice_by_dates(infer_all, *spec["predict"])
    pred_lab = slice_by_dates(learn_all, *spec["predict"])
    # 评价用 purge：cutoff=data_end（全窗成熟）或 predict 期末能成熟的
    pred_lab_b = pred_lab  # 已含 H20_B；未成熟在 DropnaLabel 时已从 learn 去掉
    # infer 可能比 learn 多行（无标签）；评价对齐交集

    idx_ff = ff_fit.index
    parity = {
        "n_final_fit": int(len(ff_fit)),
        "purge": purge_stats,
        "index_sha256": index_fingerprint(idx_ff),
        "fit_train_n": int(len(ft_fit)),
        "valid_n": int(len(va_fit)),
        "fit_train_purge": ft_purge,
        "valid_purge": va_purge,
    }
    log["parity"] = parity
    print("[%s] Final Fit n=%d purged=%d" % (name, parity["n_final_fit"], purge_stats["n_purged"]))

    # --- LGB 早停 ---
    print("[%s] LGB early-stop Fit-Train/Valid..." % name)
    ds_es = FrozenSegmentDataset({"train": ft_fit, "valid": va_fit})
    lgb_es = LGBModel(**dict(LGB_KW))
    evals: Dict[str, Any] = {}
    t0 = time.time()
    with R.start(experiment_name="QMR_v2_P1_%s_LGB_ES" % name):
        lgb_es.fit(ds_es, evals_result=evals, verbose_eval=100)
    best_it = int(lgb_es.model.best_iteration) if lgb_es.model.best_iteration else int(lgb_es.model.current_iteration())
    if best_it <= 0:
        best_it = int(lgb_es.model.current_iteration()) or 1
    es_meta = {
        "best_iteration": best_it,
        "current_iteration": int(lgb_es.model.current_iteration()),
        "elapsed_sec": round(time.time() - t0, 3),
        "early_stopping_rounds": 50,
    }
    log["lgb_earlystop"] = es_meta
    print("[%s] best_iteration=%d" % (name, best_it))

    win_dir = out_dir / name
    win_dir.mkdir(parents=True, exist_ok=True)

    # 顺序：先全部 LightGBM 路径，再 DE（加固），最后 Ridge（sklearn），
    # 降低 macOS 双 libomp 交叉污染窗口。
    ds_ff = FrozenSegmentDataset({"train": ff_fit})

    # --- Final Fit: LGB 固定轮 ---
    print("[%s] LGB Final Fit fixed rounds=%d..." % (name, best_it))
    hp_ff = dict(LGB_KW)
    hp_ff["early_stopping_rounds"] = 0
    hp_ff["num_boost_round"] = best_it
    lgb_ff = LGBModel(**hp_ff)
    t0 = time.time()
    with R.start(experiment_name="QMR_v2_P1_%s_LGB_FF" % name):
        lgb_ff.fit(ds_ff, num_boost_round=best_it, early_stopping_rounds=0, verbose_eval=0)
    lgb_ff_meta = {
        "best_iteration_from_es": best_it,
        "current_iteration": int(lgb_ff.model.current_iteration()),
        "early_stopping": False,
        "elapsed_sec": round(time.time() - t0, 3),
        "n": int(len(ff_fit)),
    }
    lgb_ff.model.save_model(str(win_dir / "lgb_model.txt"))
    with (win_dir / "lgb_model.pkl").open("wb") as f:
        pickle.dump(lgb_ff, f)
    _write_json(win_dir / "lgb_meta.json", {**lgb_ff_meta, **es_meta, "purge": purge_stats})

    try:
        names = lgb_ff.model.feature_name()
        gain = lgb_ff.model.feature_importance(importance_type="gain")
        fi = pd.DataFrame({"feature": names, "gain": gain}).sort_values("gain", ascending=False)
        fi.head(40).to_csv(win_dir / "lgb_feature_importance_top40.csv", index=False)
    except Exception as exc:  # noqa: BLE001
        print("[%s] feature importance skip: %s" % (name, exc))

    # --- Final Fit: DE（SafeDEnsemble：连续 float64 + predict num_threads=1）---
    print("[%s] DoubleEnsemble Final Fit (SafeDE; train=FF, valid=Valid eval-only)..." % name)
    ds_de = FrozenSegmentDataset({"train": ff_fit, "valid": va_fit})
    np.random.seed(SEED)
    de = make_safe_de_model()
    t0 = time.time()
    de.fit(ds_de)
    de_meta = {
        "elapsed_sec": round(time.time() - t0, 3),
        "n_train": int(len(ff_fit)),
        "n_valid_eval_only": int(len(va_fit)),
        "num_models": de.num_models,
        "epochs": de.epochs,
        "sr_fs_on_train_only": True,
        "macos_segfault_mitigation": "SafeDEnsembleModel+Booster.predict(num_threads=1)+contiguous float64",
    }
    save_de_artifacts(de, win_dir)
    _write_json(win_dir / "de_meta.json", {**de_meta, "purge": purge_stats})
    print("[%s] DE done in %.1fs" % (name, de_meta["elapsed_sec"]))

    # --- Final Fit: Ridge（放 DE 之后，减少 OpenMP 交叉）---
    print("[%s] Ridge Final Fit..." % name)
    ridge = LinearModel(**dict(RIDGE_KW))
    t0 = time.time()
    ridge.fit(ds_ff)
    ridge_meta = {
        "elapsed_sec": round(time.time() - t0, 3),
        "n": int(len(ff_fit)),
        "alpha": ridge.alpha,
        "n_features": int(len(ridge.coef_)),
    }
    with (win_dir / "ridge_model.pkl").open("wb") as f:
        pickle.dump(ridge, f)
    _write_json(win_dir / "ridge_meta.json", {**ridge_meta, "purge": purge_stats})

    # --- 预测 ---
    print("[%s] Predict %s..." % (name, spec["predict_name"]))
    ds_pred = FrozenSegmentDataset(
        frames={"predict": pred_lab_b} if len(pred_lab_b) else {},
        feature_frames={"predict": pred_feat},
    )
    # 若 pred_feat 空
    preds = {}
    metrics = {}
    if len(pred_feat) == 0:
        log["predict_error"] = "empty_predict_features"
    else:
        # Ridge predict
        x = pred_feat["feature"] if "feature" in pred_feat.columns.get_level_values(0) else pred_feat
        preds["Ridge"] = pd.Series(x.values @ ridge.coef_ + ridge.intercept_, index=x.index)
        # LGB / DE via dataset
        preds["LightGBM"] = lgb_ff.predict(ds_pred, segment="predict")
        preds["DoubleEnsemble"] = de.predict(ds_pred, segment="predict")

        # 标签：H20_B
        if ("label", "H20_B") in pred_lab_b.columns:
            y = pred_lab_b[("label", "H20_B")]
        else:
            y = pred_lab_b["label"].iloc[:, 0]

        for mname, p in preds.items():
            common = p.index.intersection(y.index)
            met = daily_ic_metrics(p.loc[common], y.loc[common])
            metrics[mname] = met
            # 落盘预测
            p.to_frame("pred").to_pickle(win_dir / ("pred_%s.pkl" % mname))
            print("[%s] %s IC=%.4f RankIC=%.4f n_days=%s" % (
                name, mname, met.get("ic_mean") or np.nan, met.get("rank_ic_mean") or np.nan, met.get("n_days")))

    # 配置哈希
    ch = config_hash({
        "window": name,
        "spec": {k: list(v) if isinstance(v, tuple) else v for k, v in spec.items()},
        "ridge": RIDGE_KW,
        "lgb": LGB_KW,
        "de": DE_KW,
        "best_iteration": best_it,
        "seed": SEED,
        "purge_cutoff": purge_stats["maturity_cutoff"],
    })
    summary = {
        "window": name,
        "oos_label": spec["oos_label"],
        "best_iteration": best_it,
        "parity": parity,
        "ridge_meta": ridge_meta,
        "lgb_earlystop": es_meta,
        "lgb_final_fit": lgb_ff_meta,
        "de_meta": de_meta,
        "metrics": metrics,
        "config_hash": ch,
        "auth_source": AUTH_SOURCE,
    }
    _write_json(win_dir / "window_summary.json", summary)
    log["summary"] = summary
    return summary


def patch_lgb_predict_threads() -> None:
    """macOS：强制 Booster.predict(num_threads=1)，避免 DE 内部 predict 触发 libomp SIGSEGV。

    根因：sklearn/numpy 与 lightgbm 各链一份 libomp；DEnsembleModel.retrieve_loss_curve /
    feature_selection / predict_sub 裸调 Booster.predict 未传 num_threads，易在
    __kmp_suspend_64 SIGSEGV。LGBModel 已自带该保护，DE 没有。
    """
    import lightgbm as lgb

    if getattr(lgb.Booster.predict, "_qmr_v2_patched", False):
        return
    _orig = lgb.Booster.predict

    def _safe_predict(self, data, *args, **kwargs):
        # 全平台统一单线程预测，消除嵌套并行；darwin 上尤为关键
        kwargs["num_threads"] = 1
        # 避免 pandas 非连续视图进入 OpenMP 路径
        if isinstance(data, pd.DataFrame):
            data = np.ascontiguousarray(data.to_numpy(dtype=np.float64))
        elif isinstance(data, np.ndarray) and (not data.flags["C_CONTIGUOUS"] or data.dtype != np.float64):
            data = np.ascontiguousarray(data, dtype=np.float64)
        return _orig(self, data, *args, **kwargs)

    _safe_predict._qmr_v2_patched = True  # type: ignore[attr-defined]
    lgb.Booster.predict = _safe_predict  # type: ignore[method-assign]


# 模块级 Safe 子类：可 pickle；平台加固不影响冻结超参
from qlib.contrib.model.double_ensemble import DEnsembleModel as _DEnsembleModelBase  # noqa: E402


class SafeDEnsembleModel(_DEnsembleModelBase):
    """连续 float64 + predict(num_threads=1)；语义与官方 DEnsembleModel 一致。"""

    def _prepare_data_gbm(self, df_train, df_valid, weights, features):
        import lightgbm as lgb

        x_train = np.ascontiguousarray(df_train["feature"].loc[:, features].to_numpy(dtype=np.float64))
        x_valid = np.ascontiguousarray(df_valid["feature"].loc[:, features].to_numpy(dtype=np.float64))
        y_train, y_valid = df_train["label"], df_valid["label"]
        if y_train.values.ndim == 2 and y_train.values.shape[1] == 1:
            y_train = np.ascontiguousarray(np.squeeze(y_train.values), dtype=np.float64)
            y_valid = np.ascontiguousarray(np.squeeze(y_valid.values), dtype=np.float64)
        else:
            raise ValueError("LightGBM doesn't support multi-label training")
        w = None if weights is None else np.ascontiguousarray(np.asarray(weights, dtype=np.float64))
        dtrain = lgb.Dataset(x_train, label=y_train, weight=w, free_raw_data=False)
        dvalid = lgb.Dataset(x_valid, label=y_valid, free_raw_data=False)
        return dtrain, dvalid

    def retrieve_loss_curve(self, model, df_train, features):
        num_trees = model.num_trees()
        x_train = np.ascontiguousarray(df_train["feature"].loc[:, features].to_numpy(dtype=np.float64))
        y_train = df_train["label"]
        if y_train.values.ndim == 2 and y_train.values.shape[1] == 1:
            y_train = np.squeeze(y_train.values)
        else:
            raise ValueError("LightGBM doesn't support multi-label training")
        n = x_train.shape[0]
        loss_curve = pd.DataFrame(np.zeros((n, num_trees)))
        pred_tree = np.zeros(n, dtype=np.float64)
        for i_tree in range(num_trees):
            pred_tree += model.predict(x_train, start_iteration=i_tree, num_iteration=1, num_threads=1)
            loss_curve.iloc[:, i_tree] = self.get_loss(y_train, pred_tree)
        return loss_curve

    def predict_sub(self, submodel, df_data, features):
        x_data = np.ascontiguousarray(df_data["feature"].loc[:, features].to_numpy(dtype=np.float64))
        return pd.Series(submodel.predict(x_data, num_threads=1), index=df_data.index)

    def predict(self, dataset, segment="test"):
        if not self.ensemble:
            raise ValueError("model is not fitted yet!")
        x_test = dataset.prepare(segment, col_set="feature", data_key=None)
        if not isinstance(x_test, pd.DataFrame):
            raise ValueError("expect feature DataFrame")
        idx = x_test.index
        pred = pd.Series(np.zeros(len(idx)), index=idx)
        for i_sub, submodel in enumerate(self.ensemble):
            feat_sub = self.sub_features[i_sub]
            x = np.ascontiguousarray(x_test.loc[:, feat_sub].to_numpy(dtype=np.float64))
            pred += pd.Series(submodel.predict(x, num_threads=1), index=idx) * self.sub_weights[i_sub]
        return pred / np.sum(self.sub_weights)

    def feature_selection(self, df_train, loss_values):
        x_train, y_train = df_train["feature"], df_train["label"]
        features = x_train.columns
        feat_list = list(features)
        col_idx = {c: i for i, c in enumerate(feat_list)}
        n, f = x_train.shape
        g = pd.DataFrame({"g_value": np.zeros(f, dtype=float)})
        m = len(self.ensemble)
        x_np = np.ascontiguousarray(x_train.to_numpy(dtype=np.float64))
        y_np = np.squeeze(y_train.values) if y_train.values.ndim == 2 else y_train.values
        for i_f in range(f):
            if i_f % 20 == 0:
                print("  [SafeDE FS] feature %d/%d (n=%d, ensemble=%d)" % (i_f, f, n, m), flush=True)
            x_tmp = x_np.copy()
            x_tmp[:, i_f] = np.random.permutation(x_tmp[:, i_f])
            pred = np.zeros(n, dtype=np.float64)
            for i_s, submodel in enumerate(self.ensemble):
                cols = [col_idx[c] for c in self.sub_features[i_s]]
                pred += submodel.predict(np.ascontiguousarray(x_tmp[:, cols]), num_threads=1) / m
            loss_feat = self.get_loss(y_np, pred)
            g.loc[i_f, "g_value"] = np.mean(loss_feat - loss_values) / (np.std(loss_feat - loss_values) + 1e-7)
        g["g_value"] = g["g_value"].replace(np.nan, 0)
        g["bins"] = pd.cut(g["g_value"], self.bins_fs)
        res_feat = []
        sorted_bins = sorted(g["bins"].unique(), reverse=True)
        for i_b, b in enumerate(sorted_bins):
            b_feat = features[g["bins"] == b]
            num_feat = int(np.ceil(self.sample_ratios[i_b] * len(b_feat)))
            if num_feat <= 0 or len(b_feat) == 0:
                continue
            res_feat += np.random.choice(b_feat, size=min(num_feat, len(b_feat)), replace=False).tolist()
        return pd.Index(set(res_feat))


def make_safe_de_model():
    """用冻结 DE_KW 构造可 pickle 的 SafeDEnsembleModel。"""
    return SafeDEnsembleModel(**dict(DE_KW))


def save_de_artifacts(de: Any, win_dir: Path) -> None:
    """落盘 DE：子模型 txt + 可 pickle 的包装对象 + JSON 元数据。"""
    for i, booster in enumerate(de.ensemble):
        booster.save_model(str(win_dir / ("de_submodel_%d.txt" % i)))
    with (win_dir / "de_model.pkl").open("wb") as f:
        pickle.dump(de, f)
    _write_json(
        win_dir / "de_bundle_meta.json",
        {
            "n_submodels": len(de.ensemble),
            "sub_weights": list(de.sub_weights),
            "sub_features_n": [int(len(x)) for x in de.sub_features],
            "params": dict(de.params),
        },
    )


def update_authorization() -> None:
    """先把 gate/freeze 中 training_authorized 更新为 true。"""
    for fname in ("V2_P1_Final_Freeze.json", "gate.json"):
        path = OUT / fname
        obj = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        obj["training_authorized"] = True
        obj["training_authorization_source"] = AUTH_SOURCE
        obj["training_authorized_at"] = datetime.now().isoformat(timespec="seconds")
        obj["phase"] = PHASE
        obj["paper"] = False
        obj["live"] = False
        _write_json(path, obj)
    # yaml
    yp = OUT / "config" / "frozen_p1_spec.yaml"
    doc = yaml.safe_load(yp.read_text(encoding="utf-8")) if yp.exists() else {}
    doc = doc or {}
    doc["training_authorized"] = True
    doc["training_authorization_source"] = AUTH_SOURCE
    doc["phase"] = PHASE
    yp.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print("training_authorized=true recorded:", AUTH_SOURCE)


def build_learn_infer():
    """构建全窗 learn/infer，并施加 H20_B。"""
    from qlib.contrib.data.handler import Alpha158
    from qlib.data import D
    from qlib.data.dataset import DatasetH
    from qlib.data.dataset.handler import DataHandlerLP

    handler = Alpha158(
        instruments=MARKET,
        start_time=HANDLER_START,
        end_time=DATA_END,
        freq="day",
        infer_processors=[{"class": "Fillna", "kwargs": {"fields_group": "feature", "fill_value": 0}}],
        learn_processors=[{"class": "DropnaLabel"}],
        fit_start_time="2017-01-01",
        fit_end_time="2020-12-31",
        label=([LABEL_EXPR_H20_A], ["H20_A"]),
    )
    # 用 DatasetH 一次取出大段
    ds = DatasetH(
        handler=handler,
        segments={"all": ("2017-01-01", DATA_END)},
    )
    print("[Train] prepare learn all...")
    learn = ds.prepare("all", col_set=["feature", "label"], data_key=DataHandlerLP.DK_L)
    print("[Train] prepare infer all...")
    infer = ds.prepare("all", col_set=["feature", "label"], data_key=DataHandlerLP.DK_I)
    # infer 可能仍有 label；特征已 Fillna
    learn = apply_h20_b(learn)
    # infer：若有 label 也做 H20_B 便于对齐；预测只用 feature
    try:
        infer = apply_h20_b(infer)
    except Exception:
        pass
    cal = pd.DatetimeIndex(pd.to_datetime(D.calendar(start_time="2017-01-01", end_time=DATA_END))).normalize()
    return learn, infer, cal, build_exit_map(cal)


def write_reports(results: Dict[str, Any], fwd_ok: bool, runtime: float) -> None:
    """REPORT + gate + CHATGPT_RELAY。"""
    # 汇总表
    rows = []
    for w, s in results.items():
        for model, met in (s.get("metrics") or {}).items():
            rows.append({
                "window": w,
                "oos": s.get("oos_label"),
                "model": model,
                "ic_mean": met.get("ic_mean"),
                "rank_ic_mean": met.get("rank_ic_mean"),
                "icir": met.get("icir"),
                "rank_icir": met.get("rank_icir"),
                "ic_pos_day_ratio": met.get("ic_pos_day_ratio"),
                "n_days": met.get("n_days"),
                "best_iteration": s.get("best_iteration") if model == "LightGBM" else None,
                "n_final_fit": (s.get("parity") or {}).get("n_final_fit"),
                "n_purged": ((s.get("parity") or {}).get("purge") or {}).get("n_purged"),
            })
    _write_json(OUT / "evaluation" / "p1_metrics_summary.json", {"rows": rows, "results": results})

    # REPORT.md
    lines = [
        "# Quant_Model_Research_v2 — P1 Training REPORT",
        "",
        f"> generated: {datetime.now().isoformat(timespec='seconds')}",
        f"> authorization: {AUTH_SOURCE}",
        "> Paper=NO，Live=NO；Historical OOS ≠ 全新 OOS；不做交易回测",
        "",
        "## Gate",
        "",
        f"- phase: {PHASE}",
        "- training_authorized: true",
        f"- forward_untouched: {fwd_ok}",
        f"- runtime_sec: {runtime:.1f}",
        "",
        "## 关键指标",
        "",
        "| window | oos | model | IC | RankIC | ICIR | pos_day | n_days | best_it | n_fit | purged |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            "| {window} | {oos} | {model} | {ic} | {ric} | {icir} | {pos} | {nd} | {bi} | {nf} | {np} |".format(
                window=r["window"],
                oos=r["oos"],
                model=r["model"],
                ic=("%.4f" % r["ic_mean"]) if r["ic_mean"] is not None else "",
                ric=("%.4f" % r["rank_ic_mean"]) if r["rank_ic_mean"] is not None else "",
                icir=("%.3f" % r["icir"]) if r["icir"] is not None else "",
                pos=("%.3f" % r["ic_pos_day_ratio"]) if r["ic_pos_day_ratio"] is not None else "",
                nd=r["n_days"],
                bi=r["best_iteration"] if r["best_iteration"] is not None else "",
                nf=r["n_final_fit"],
                np=r["n_purged"],
            )
        )
    lines += [
        "",
        "## 说明",
        "",
        "- 评价为日截面 IC/RankIC 等，**非交易收益**；不作实盘承诺",
        "- 关注跨年稳定性与相对 Ridge 的增量；禁止因某年差而改参",
        "- DoubleEnsemble SR/FS 仅用 Final Fit 训练数据",
        "",
    ]
    _write_text(OUT / "REPORT.md", "\n".join(lines))

    # CHATGPT_RELAY（无绝对路径）
    relay = [
        "# 【Cursor 执行完成回传】Quant_Model_Research_v2 — P1_Training",
        "",
        "## 约束事实",
        "",
        f"- training_authorized: true（来源：{AUTH_SOURCE}）",
        "- Paper=NO，Live=NO",
        f"- Forward 未改: {fwd_ok}",
        "- 未搜参；未按 Historical OOS 改参；未做交易回测；未进 P2/P3",
        "- 2023–2026 称为 Historical OOS（非全新 OOS）；2027+ 未碰",
        "",
        "## 关键数字",
        "",
        "| window | model | IC | RankIC | ICIR | n_days | best_iteration | n_final_fit | purged |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        relay.append(
            "| {w} | {m} | {ic} | {ric} | {icir} | {nd} | {bi} | {nf} | {np} |".format(
                w=r["window"], m=r["model"],
                ic=("%.4f" % r["ic_mean"]) if r["ic_mean"] is not None else "",
                ric=("%.4f" % r["rank_ic_mean"]) if r["rank_ic_mean"] is not None else "",
                icir=("%.3f" % r["icir"]) if r["icir"] is not None else "",
                nd=r["n_days"],
                bi=r["best_iteration"] if r["best_iteration"] is not None else "",
                nf=r["n_final_fit"], np=r["n_purged"],
            )
        )
    relay += [
        "",
        "## 协议摘要",
        "",
        "- Handler: Fillna(0)+DropnaLabel；标签 H20_B；Alpha158；CSI300 PIT",
        "- Ridge alpha=1.0；LGB early_stopping_rounds=50 → Final Fit 固定轮；DE num_models=3 epochs=28",
        "- seed=2026；num_threads=1",
        "",
    ]
    _write_text(OUT / "CHATGPT_RELAY.md", "\n".join(relay))

    # gate
    p1a_done = "P1A" in results and bool(results["P1A"].get("metrics"))
    p1b_done = all(k in results and results[k].get("metrics") for k in ["V2_2023", "V2_2024", "V2_2025", "V2_2026"])
    gate = {
        "package": PACKAGE,
        "phase": PHASE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "training_authorized": True,
        "training_authorization_source": AUTH_SOURCE,
        "p1a_complete": p1a_done,
        "p1b_complete": p1b_done,
        "p1_training_verdict": "PASS" if (p1a_done and p1b_done and fwd_ok) else "FAIL",
        "paper": False,
        "live": False,
        "forward_untouched": fwd_ok,
        "no_param_search": True,
        "no_trading_backtest": True,
        "historical_oos_not_fresh_oos": True,
        "models_in_scope": ["Ridge", "LightGBM", "DoubleEnsemble"],
        "key_metrics": rows,
        "best_iterations": {k: v.get("best_iteration") for k, v in results.items()},
        "sample_purge": {
            k: {
                "n_final_fit": (v.get("parity") or {}).get("n_final_fit"),
                "n_purged": ((v.get("parity") or {}).get("purge") or {}).get("n_purged"),
            }
            for k, v in results.items()
        },
        "runtime_sec": runtime,
        "open_questions": [
            "OOS 指标仅研究证据，不作实盘承诺",
            "P2/P3 未授权，不得自动升级",
        ],
    }
    _write_json(OUT / "gate.json", gate)
    _write_json(OUT / "V2_P1_Final_Freeze.json", gate)


def main() -> int:
    """P1 正式训练入口。"""
    warnings.filterwarnings("ignore", category=UserWarning)
    t_all = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "models").mkdir(exist_ok=True)
    (OUT / "evaluation").mkdir(exist_ok=True)
    (OUT / "audit").mkdir(exist_ok=True)

    update_authorization()
    # 环境线程限制 + DE predict 补丁（不改冻结超参，仅平台安全）
    import os

    # 必须在 import numpy/sklearn/lightgbm 密集使用前压线程；禁止 joblib 多进程嵌套
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    os.environ["NUMEXPR_NUM_THREADS"] = "1"
    os.environ["JOBLIB_MULTIPROCESSING"] = "0"
    os.environ["LOKY_MAX_CPU_COUNT"] = "1"
    os.environ["QLIB_NUM_WORKERS"] = "1"
    patch_lgb_predict_threads()
    try:
        from threadpoolctl import threadpool_limits

        threadpool_limits(1)
    except Exception:
        pass

    import qlib
    from qlib.constant import REG_CN

    fwd_before = snapshot_forward()
    qlib.init(provider_uri=str(QLIB_DATA), region=REG_CN)

    learn, infer, cal, exit_map = build_learn_infer()
    print("[Train] learn rows=%d infer rows=%d" % (len(learn), len(infer)))

    results: Dict[str, Any] = {}
    models_root = OUT / "models" / "P1"
    for name, spec in WINDOWS.items():
        try:
            results[name] = train_window(name, spec, learn, infer, exit_map, cal, models_root)
            _write_json(OUT / "audit" / ("train_progress_%s.json" % name), {"done": True, "best_iteration": results[name].get("best_iteration")})
        except Exception as exc:  # noqa: BLE001
            import traceback
            err = {"window": name, "error": str(exc), "traceback": traceback.format_exc()}
            _write_json(OUT / "audit" / ("train_error_%s.json" % name), err)
            print("[ERROR]", name, exc)
            raise

    fwd_after = snapshot_forward()
    fwd_ok = fwd_before == fwd_after
    _write_json(OUT / "audit" / "forward_check_p1_train.json", {
        "forward_untouched": fwd_ok,
        "changed": sorted(k for k in set(fwd_before) | set(fwd_after) if fwd_before.get(k) != fwd_after.get(k)),
    })

    runtime = time.time() - t_all
    write_reports(results, fwd_ok, runtime)
    print("status=DONE runtime=%.1fs forward_untouched=%s" % (runtime, fwd_ok))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
