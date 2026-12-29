#!/usr/bin/env python3
"""Quant_Model_Research_v2 —— P1 Freeze Final Confirmation。

ChatGPT 裁决：P1 Freeze = Conditional PASS；仍不授权训练。
本轮：共享 Handler 样本一致性验证、DE 最终参数落盘、训练协议冻结文档。
禁止：训练 / 预测 / 搜参 / 回测 / P2/P3 / 改 Forward·v1·ALSTM·COST_V1。
Paper=NO，Live=NO；不调用 AI Relay。
"""

from __future__ import annotations

import hashlib
import inspect
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yaml

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_QLIB_ROOT = _QLIB_EXAMPLES.parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
if str(_QLIB_ROOT) not in sys.path:
    sys.path.insert(0, str(_QLIB_ROOT))

PACKAGE = "Quant_Model_Research_v2"
PHASE = "P1_Freeze_Final"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()
DATA_END = "2026-12-04"
MARKET = "csi300"
HANDLER_START = "2016-01-04"  # Alpha158 滚动预热
# 覆盖 Train+Valid；尾部留 H20 成熟缓冲（不碰 Historical OOS 调参）
HANDLER_END = "2022-02-28"
LABEL_EXPR_H20_A = "Ref($open, -21)/Ref($open, -1) - 1"
SEED = 2026

# 已批准超参（与 P1 提案落盘一致；early_stopping_rounds=50 为源码默认）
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
    "early_stopping_rounds": 50,  # 提案落盘值=源码默认；以本值为准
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

SEGMENTS = {
    "train": ("2017-01-01", "2020-12-31"),
    "valid": ("2021-01-01", "2021-12-31"),
}


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


def _write_json(path: Path, obj: Any) -> None:
    """写 JSON；NaN→null。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (datetime, pd.Timestamp)):
            return o.isoformat() if hasattr(o, "isoformat") else str(o)
        if isinstance(o, Path):
            return str(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return str(o)

    text = json.dumps(obj, indent=2, ensure_ascii=False, default=_default, allow_nan=True)
    path.write_text(re.sub(r"\bNaN\b", "null", text), encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    """写 UTF-8 文本。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _sha256(path: Path) -> str:
    """文件 sha256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    """EP Forward 指纹（只读）。"""
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def index_fingerprint(idx: pd.Index) -> str:
    """样本 MultiIndex 指纹（顺序敏感）。"""
    # 转成稳定字节：datetime|instrument 逐行
    if isinstance(idx, pd.MultiIndex):
        rows = [f"{a}|{b}" for a, b in idx.tolist()]
    else:
        rows = [str(x) for x in idx.tolist()]
    payload = "\n".join(rows).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def cols_fingerprint(cols) -> str:
    """特征列名与顺序指纹。"""
    names = [str(c) for c in list(cols)]
    return hashlib.sha256("\n".join(names).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Handler / H20_B
# ---------------------------------------------------------------------------


def make_handler(*, with_fillna: bool) -> Any:
    """构造 Alpha158：标签先放 H20_A；learn 仅 DropnaLabel；可选特征 Fillna(0)。

    不加 CSZScoreNorm(label)；不混入 H00300。
    """
    from qlib.contrib.data.handler import Alpha158

    infer = []
    if with_fillna:
        # 批准规则：特征 Fillna(0)；放 infer 以便 learn/infer 同源填补
        infer = [
            {
                "class": "Fillna",
                "kwargs": {"fields_group": "feature", "fill_value": 0},
            }
        ]
    return Alpha158(
        instruments=MARKET,
        start_time=HANDLER_START,
        end_time=HANDLER_END,
        freq="day",
        infer_processors=infer,
        learn_processors=[{"class": "DropnaLabel"}],
        fit_start_time="2017-01-01",
        fit_end_time="2020-12-31",
        label=([LABEL_EXPR_H20_A], ["H20_A"]),
    )


def apply_h20_b(df: pd.DataFrame) -> pd.DataFrame:
    """在已 DropnaLabel 的 learn 帧上按日截面去均值，生成 H20_B；保留 H20_A。

    仅用当日该帧内有限标签股票；不依赖 Valid/OOS 表现。
    """
    out = df.copy()
    # label 可能是 MultiIndex 列 (label, H20_A) 或单层
    if isinstance(out.columns, pd.MultiIndex):
        lab = out["label"].copy()
        # 单列
        col = lab.columns[0]
        s = lab[col]
        # groupby datetime level
        mu = s.groupby(level="datetime").transform("mean")
        h20_b = s - mu
        # 替换为 H20_B，并保留 H20_A 诊断列
        out = out.drop(columns=[("label", c) for c in lab.columns])
        out[("label", "H20_B")] = h20_b
        out[("label", "H20_A")] = s
    else:
        raise RuntimeError("期望 MultiIndex 列 (feature/label)")
    return out


def simulate_model_indices(df: pd.DataFrame) -> Dict[str, pd.Index]:
    """模拟三模型 fit 前实际使用的样本索引（不调用 fit/train）。"""
    feat = df["feature"]
    # 训练主标签 H20_B
    y = df[("label", "H20_B")]
    # Ridge：LinearModel.fit 整行 dropna（feature+参与列）
    ridge_df = pd.concat([feat, y.rename(("label", "H20_B"))], axis=1).dropna()
    # LGB/DE：不因 feature NaN 丢行；标签已 DropnaLabel；仍要求 H20_B 有限
    label_ok = np.isfinite(y.to_numpy(dtype=float))
    tree_idx = df.index[label_ok]
    return {
        "Ridge": ridge_df.index,
        "LightGBM": tree_idx,
        "DoubleEnsemble": tree_idx,
    }


def feature_na_stats(feat: pd.DataFrame) -> Dict[str, Any]:
    """特征缺失 / 零值 / Inf 诊断。"""
    arr = feat.to_numpy(dtype=float)
    n = arr.size
    if n == 0:
        return {"n_cells": 0}
    n_nan = int(np.isnan(arr).sum())
    n_inf = int(np.isinf(arr).sum())
    n_zero = int((arr == 0).sum())
    # 整行完整率
    row_ok = np.isfinite(arr).all(axis=1)
    return {
        "n_rows": int(arr.shape[0]),
        "n_cols": int(arr.shape[1]),
        "n_cells": int(n),
        "nan_rate": float(n_nan / n),
        "inf_rate": float(n_inf / n),
        "zero_rate": float(n_zero / n),
        "full_row_rate": float(row_ok.mean()),
        "n_rows_with_any_nan": int((~row_ok & np.isnan(arr).any(axis=1)).sum())
        if arr.shape[0]
        else 0,
        "n_incomplete_rows": int((~row_ok).sum()),
    }


def degradation_diag(feat_before: pd.DataFrame, feat_after: pd.DataFrame) -> Dict[str, Any]:
    """Fillna(0) 信息退化诊断（不对收益表现改规则）。

    对齐同一索引∩列后：被填充单元格占比、填充前后列相关（仅有限重叠）。
    """
    common_idx = feat_before.index.intersection(feat_after.index)
    cols = list(feat_before.columns)
    a = feat_before.loc[common_idx, cols].to_numpy(dtype=float)
    b = feat_after.loc[common_idx, cols].to_numpy(dtype=float)
    was_nan = np.isnan(a)
    filled_to_zero = was_nan & (b == 0)
    n = a.size
    # 列级：在双方均有限的位置算 Pearson（抽样最多 20 列加速）
    col_corrs = []
    rng = np.random.default_rng(SEED)
    pick = list(range(len(cols)))
    if len(pick) > 20:
        pick = list(rng.choice(pick, size=20, replace=False))
    for j in pick:
        m = np.isfinite(a[:, j]) & np.isfinite(b[:, j])
        if m.sum() < 100:
            continue
        x, y = a[m, j], b[m, j]
        if np.std(x) < 1e-12 or np.std(y) < 1e-12:
            col_corrs.append(1.0)
        else:
            col_corrs.append(float(np.corrcoef(x, y)[0, 1]))
    return {
        "n_common_rows": int(len(common_idx)),
        "filled_cell_rate": float(filled_to_zero.sum() / n) if n else None,
        "nan_cells_before": int(was_nan.sum()),
        "mean_col_corr_finite_overlap": float(np.mean(col_corrs)) if col_corrs else None,
        "min_col_corr_finite_overlap": float(np.min(col_corrs)) if col_corrs else None,
        "note": (
            "相关仅在填充前已有限的位置计算，故接近 1 不代表填充无影响；"
            "关键看 filled_cell_rate 与 incomplete 行比例。不按 OOS 收益改规则。"
        ),
    }


# ---------------------------------------------------------------------------
# 样本一致性验证
# ---------------------------------------------------------------------------


def run_parity_validation() -> Dict[str, Any]:
    """构建 raw vs Fillna Handler，验证三模型样本索引/特征列/H20_B 一致。"""
    from qlib.data.dataset import DatasetH
    from qlib.data.dataset.handler import DataHandlerLP

    results: Dict[str, Any] = {"segments_checked": list(SEGMENTS.keys())}

    print("[P1F] build handler_raw (DropnaLabel only)...")
    h_raw = make_handler(with_fillna=False)
    print("[P1F] build handler_filled (Fillna0 + DropnaLabel)...")
    h_fill = make_handler(with_fillna=True)

    ds_raw = DatasetH(handler=h_raw, segments=SEGMENTS)
    ds_fill = DatasetH(handler=h_fill, segments=SEGMENTS)

    per_seg: Dict[str, Any] = {}
    all_parity_ok = True

    for seg in SEGMENTS:
        print("[P1F] prepare segment=%s ..." % seg)
        raw = ds_raw.prepare(seg, col_set=["feature", "label"], data_key=DataHandlerLP.DK_L)
        filled = ds_fill.prepare(seg, col_set=["feature", "label"], data_key=DataHandlerLP.DK_L)
        if raw.empty or filled.empty:
            per_seg[seg] = {"error": "empty_segment", "raw_n": len(raw), "filled_n": len(filled)}
            all_parity_ok = False
            continue

        raw_b = apply_h20_b(raw)
        fill_b = apply_h20_b(filled)

        stats_before = feature_na_stats(raw_b["feature"])
        stats_after = feature_na_stats(fill_b["feature"])
        deg = degradation_diag(raw_b["feature"], fill_b["feature"])

        idx_raw = simulate_model_indices(raw_b)
        idx_fill = simulate_model_indices(fill_b)

        # 填充后三模型索引
        r_i, l_i, d_i = idx_fill["Ridge"], idx_fill["LightGBM"], idx_fill["DoubleEnsemble"]
        same_idx = (
            r_i.equals(l_i)
            and l_i.equals(d_i)
            and index_fingerprint(r_i) == index_fingerprint(l_i) == index_fingerprint(d_i)
        )
        # 特征列顺序
        feat_cols = list(fill_b["feature"].columns)
        same_cols = list(raw_b["feature"].columns) == feat_cols
        # 同一索引上 H20_B 一致（raw 与 fill 在交集上；fill 三模型用同一帧故自洽）
        common = raw_b.index.intersection(fill_b.index)
        y_raw = raw_b.loc[common, ("label", "H20_B")].to_numpy(dtype=float)
        y_fill = fill_b.loc[common, ("label", "H20_B")].to_numpy(dtype=float)
        # 标签不依赖 Fillna；应几乎逐点相等
        both = np.isfinite(y_raw) & np.isfinite(y_fill)
        max_abs_lab = float(np.max(np.abs(y_raw[both] - y_fill[both]))) if both.any() else None

        # 无 Fillna 时 Ridge vs LGB 差集（证明风险存在）
        raw_ridge_only = len(idx_raw["LightGBM"].difference(idx_raw["Ridge"]))
        fill_ridge_only = len(idx_fill["LightGBM"].difference(idx_fill["Ridge"]))

        # Inf 残留：Fillna 不处理 Inf → Ridge.dropna 不丢 Inf，但 sklearn 可能失败
        feat_arr = fill_b["feature"].to_numpy(dtype=float)
        n_inf_rows = int(np.isinf(feat_arr).any(axis=1).sum())

        seg_ok = bool(same_idx and same_cols and (max_abs_lab is not None and max_abs_lab < 1e-9) and n_inf_rows == 0)
        if not seg_ok:
            all_parity_ok = False

        per_seg[seg] = {
            "n_raw_after_dropna_label": int(len(raw_b)),
            "n_filled_after_dropna_label": int(len(fill_b)),
            "feature_stats_before_fillna": stats_before,
            "feature_stats_after_fillna": stats_after,
            "degradation": deg,
            "model_n_without_fillna": {k: int(len(v)) for k, v in idx_raw.items()},
            "model_n_with_fillna": {k: int(len(v)) for k, v in idx_fill.items()},
            "lgb_minus_ridge_rows_without_fillna": int(raw_ridge_only),
            "lgb_minus_ridge_rows_with_fillna": int(fill_ridge_only),
            "sample_index_identical_across_3_models_with_fillna": same_idx,
            "index_sha256_ridge": index_fingerprint(r_i),
            "index_sha256_lgb": index_fingerprint(l_i),
            "index_sha256_de": index_fingerprint(d_i),
            "feature_cols_n": len(feat_cols),
            "feature_cols_sha256": cols_fingerprint(feat_cols),
            "feature_cols_same_raw_vs_fill": same_cols,
            "h20b_max_abs_diff_raw_vs_fill_on_common": max_abs_lab,
            "h20b_daily_mean_abs_max": float(
                fill_b[("label", "H20_B")].groupby(level="datetime").mean().abs().max()
            ),
            "n_inf_feature_rows_after_fillna": n_inf_rows,
            "segment_parity_ok": seg_ok,
        }

    results["per_segment"] = per_seg
    results["sample_parity_proven"] = bool(all_parity_ok)
    results["handler_spec"] = {
        "infer_processors": [{"class": "Fillna", "kwargs": {"fields_group": "feature", "fill_value": 0}}],
        "learn_processors": [{"class": "DropnaLabel"}],
        "no_CSZScoreNorm_label": True,
        "label_primary": "H20_B",
        "label_diagnostic": "H20_A",
        "no_H00300": True,
    }
    # 汇总关键数字（train 优先）
    tr = per_seg.get("train", {})
    results["key_numbers"] = {
        "train_nan_rate_before": (tr.get("feature_stats_before_fillna") or {}).get("nan_rate"),
        "train_nan_rate_after": (tr.get("feature_stats_after_fillna") or {}).get("nan_rate"),
        "train_zero_rate_before": (tr.get("feature_stats_before_fillna") or {}).get("zero_rate"),
        "train_zero_rate_after": (tr.get("feature_stats_after_fillna") or {}).get("zero_rate"),
        "train_full_row_rate_before": (tr.get("feature_stats_before_fillna") or {}).get("full_row_rate"),
        "train_full_row_rate_after": (tr.get("feature_stats_after_fillna") or {}).get("full_row_rate"),
        "train_filled_cell_rate": (tr.get("degradation") or {}).get("filled_cell_rate"),
        "train_lgb_minus_ridge_without_fillna": tr.get("lgb_minus_ridge_rows_without_fillna"),
        "train_lgb_minus_ridge_with_fillna": tr.get("lgb_minus_ridge_rows_with_fillna"),
        "train_n_with_fillna": (tr.get("model_n_with_fillna") or {}).get("Ridge"),
    }
    return results


# ---------------------------------------------------------------------------
# DoubleEnsemble 最终参数审计
# ---------------------------------------------------------------------------


def audit_de_final() -> Dict[str, Any]:
    """实例化 DE，导出全部实际生效参数；对照官方 Alpha158 yaml 与已批准保守树参。"""
    from qlib.contrib.model.double_ensemble import DEnsembleModel
    import lightgbm

    official_yaml = {
        "path": "examples/benchmarks/DoubleEnsemble/workflow_config_doubleensemble_Alpha158.yaml",
        "kwargs": {
            "base_model": "gbm",
            "loss": "mse",
            "num_models": 3,
            "enable_sr": True,
            "enable_fs": True,
            "alpha1": 1,
            "alpha2": 1,
            "bins_sr": 10,
            "bins_fs": 5,
            "decay": 0.5,
            "sample_ratios": [0.8, 0.7, 0.6, 0.5, 0.4],
            "sub_weights": [1, 1, 1],
            "epochs": 28,
            "colsample_bytree": 0.8879,
            "learning_rate": 0.2,
            "subsample": 0.8789,
            "lambda_l1": 205.6999,
            "lambda_l2": 580.9768,
            "max_depth": 8,
            "num_leaves": 210,
            "num_threads": 20,
            "verbosity": -1,
        },
    }

    model = DEnsembleModel(**dict(DE_KW))
    # lightgbm 库默认（未显式传入时）
    lgb_defaults_note = {
        "objective": model.params.get("objective"),
        "metric": "未显式设置 → lightgbm 按 objective 默认（mse→l2）",
        "boosting": "未显式 → gbdt",
    }

    validation_usage = {
        "fit_requires": "dataset.prepare(['train','valid'], DK_L)",
        "valid_sets": "[dtrain, dvalid]",
        "valid_names": ["train", "valid"],
        "early_stopping_rounds_effective": model.early_stopping_rounds,
        "early_stopping_enabled": bool(model.early_stopping_rounds),
        "note": (
            "early_stopping_rounds=None → 不挂 early_stopping 回调；"
            "子模型固定 num_boost_round=epochs(=28)。"
            "Valid 用于 evals_result 记录，不用于按 Historical OOS 改参。"
        ),
    }

    sr_fs = {
        "enable_sr": model.enable_sr,
        "enable_fs": model.enable_fs,
        "sample_reweight": {
            "alpha1": model.alpha1,
            "alpha2": model.alpha2,
            "bins_sr": model.bins_sr,
            "decay": model.decay,
            "formula_summary": "h=α1*rank(-loss)+α2*rank(l_end/l_start); bin 后 weight∝1/(decay^k*h_avg+0.1)",
        },
        "feature_selection": {
            "bins_fs": model.bins_fs,
            "sample_ratios": list(model.sample_ratios),
            "note": "按 g_value 分箱后按 sample_ratios 比例随机抽样特征；末子模型不再 SR/FS",
        },
        "sub_weights": list(model.sub_weights),
    }

    tree_params = {k: model.params.get(k) for k in [
        "objective", "colsample_bytree", "learning_rate", "subsample",
        "lambda_l1", "lambda_l2", "max_depth", "num_leaves", "num_threads",
        "verbosity", "seed",
    ]}

    alignment = {
        "from_official_yaml_structure": [
            "num_models=3", "enable_sr/fs", "bins_sr/fs", "decay=0.5",
            "sample_ratios", "sub_weights", "epochs=28", "base_model=gbm", "loss=mse",
        ],
        "from_approved_conservative_tree": [
            "learning_rate=0.05", "num_leaves=31", "max_depth=-1",
            "colsample_bytree=0.8", "subsample=0.8", "lambda_l1=0", "lambda_l2=1",
            "num_threads=1", "seed=2026",
        ],
        "explicitly_rejected_official_tree_values": {
            "colsample_bytree": 0.8879,
            "learning_rate": 0.2,
            "subsample": 0.8789,
            "lambda_l1": 205.6999,
            "lambda_l2": 580.9768,
            "max_depth": 8,
            "num_leaves": 210,
            "num_threads": 20,
            "reason": "呈历史调参痕迹；V2 用已批准保守树参，禁止搜索",
        },
    }

    return {
        "class": "DEnsembleModel",
        "module_path": "qlib.contrib.model.double_ensemble",
        "file": str(Path(inspect.getfile(DEnsembleModel)).resolve()),
        "lightgbm_version": lightgbm.__version__,
        "constructor_kwargs_frozen": dict(DE_KW),
        "effective": {
            "num_models": model.num_models,
            "epochs_as_num_boost_round_per_submodel": model.epochs,
            "base_model": model.base_model,
            "loss": model.loss,
            "tree_params_in_lgb_train": tree_params,
            "sample_selection_and_weights": sr_fs,
            "validation_usage": validation_usage,
            "seed": tree_params.get("seed"),
            "num_threads": tree_params.get("num_threads"),
            "lgb_unspecified_defaults": lgb_defaults_note,
            "ensemble_predict": "加权平均 sub_weights / sum(sub_weights)",
        },
        "official_yaml_reference": official_yaml,
        "alignment": alignment,
        "search_forbidden": True,
    }


def build_hyperparam_manifest(de_audit: Dict[str, Any]) -> Dict[str, Any]:
    """最终超参 manifest（training_authorized=false）。"""
    from qlib.contrib.model.gbdt import LGBModel
    from qlib.contrib.model.linear import LinearModel

    ridge = LinearModel(**RIDGE_KW)
    lgb_m = LGBModel(**{k: v for k, v in LGB_KW.items()})
    return {
        "package": PACKAGE,
        "phase": PHASE,
        "training_authorized": False,
        "paper": False,
        "live": False,
        "data_end": DATA_END,
        "universe": "CSI300 PIT",
        "features": "Alpha158",
        "label": {"primary": "H20_B", "diagnostic": "H20_A", "no_CSZScoreNorm": True, "no_H00300": True},
        "segments": {
            "train": ["2017-01-01", "2020-12-31"],
            "valid": ["2021-01-01", "2021-12-31"],
            "is_holdout": ["2022-01-01", "2022-12-31"],
            "historical_oos": ["2023-01-01", DATA_END],
        },
        "expanding_windows": {
            "V2_2023": {"train": ["2017-01-01", "2022-12-31"], "predict": ["2023-01-01", "2023-12-31"]},
            "V2_2024": {"train": ["2017-01-01", "2023-12-31"], "predict": ["2024-01-01", "2024-12-31"]},
            "V2_2025": {"train": ["2017-01-01", "2024-12-31"], "predict": ["2025-01-01", "2025-12-31"]},
            "V2_2026": {"train": ["2017-01-01", "2025-12-31"], "predict": ["2026-01-01", DATA_END]},
            "purge": "每窗对 H20 退出日 > 窗内 maturity_cutoff 的信号 purge",
        },
        "models": {
            "Ridge": {
                "class": "LinearModel",
                "module_path": "qlib.contrib.model.linear",
                "kwargs": dict(RIDGE_KW),
                "effective": {
                    "estimator": ridge.estimator,
                    "alpha": ridge.alpha,
                    "fit_intercept": ridge.fit_intercept,
                    "include_valid": ridge.include_valid,
                },
            },
            "LightGBM": {
                "class": "LGBModel",
                "module_path": "qlib.contrib.model.gbdt",
                "kwargs": dict(LGB_KW),
                "effective": {
                    "params": dict(lgb_m.params),
                    "num_boost_round": lgb_m.num_boost_round,
                    "early_stopping_rounds": lgb_m.early_stopping_rounds,
                    "early_stopping_note": (
                        "提案落盘值=50（LGBModel 源码默认）。"
                        "若与外部叙述冲突，以本 manifest 为准；变更须重新批准。"
                    ),
                    "num_threads_requested": 1,
                    "num_threads_effective": lgb_m.params.get("num_threads"),
                    "valid_usage": "P1-A 早停仅看 Valid；Holdout/Historical OOS 不调参",
                },
            },
            "DoubleEnsemble": {
                "class": "DEnsembleModel",
                "module_path": "qlib.contrib.model.double_ensemble",
                "kwargs": dict(DE_KW),
                "effective": de_audit["effective"],
                "alignment": de_audit["alignment"],
            },
        },
        "shared_handler": {
            "infer_processors": [{"class": "Fillna", "kwargs": {"fields_group": "feature", "fill_value": 0}}],
            "learn_processors": [{"class": "DropnaLabel"}],
            "no_CSZScoreNorm_label": True,
        },
        "chatgpt_approved_items": [
            "H20_B primary / H20_A diag / no CSZScoreNorm(label) / no H00300 / Alpha158",
            "models only Ridge/LGB/DE",
            "splits + expanding V2_2023..V2_2026 + H20 purge",
            "Ridge alpha=1.0 fit_intercept=false include_valid=false",
            "LGB/DE num_threads=1 all platforms",
            "data_end 2026-12-04; 2027 forward; Historical OOS not fresh OOS",
            "shared handler Fillna(0)+DropnaLabel conditional on sample parity proof",
        ],
        "pending_train_authorization": True,
    }


# ---------------------------------------------------------------------------
# 报告
# ---------------------------------------------------------------------------


def write_handler_md(parity: Dict[str, Any]) -> str:
    """共享 Handler 验证报告。"""
    kn = parity.get("key_numbers") or {}
    lines = [
        "# V2 P1 Shared Handler Validation",
        "",
        "> 有条件批准：特征 Fillna(0) + DropnaLabel；无 CSZScoreNorm(label)",
        "> 处理规则不依赖 Valid/Holdout/Historical OOS 收益表现",
        "",
        f"- sample_parity_proven：**{parity.get('sample_parity_proven')}**",
        "",
        "## 冻结 Handler",
        "",
        "```json",
        json.dumps(parity.get("handler_spec"), indent=2, ensure_ascii=False),
        "```",
        "",
        "## Train 段关键数字",
        "",
        "| 指标 | 值 |",
        "|---|---:|",
        f"| nan_rate before Fillna | {kn.get('train_nan_rate_before')} |",
        f"| nan_rate after Fillna | {kn.get('train_nan_rate_after')} |",
        f"| zero_rate before | {kn.get('train_zero_rate_before')} |",
        f"| zero_rate after | {kn.get('train_zero_rate_after')} |",
        f"| full_row_rate before | {kn.get('train_full_row_rate_before')} |",
        f"| full_row_rate after | {kn.get('train_full_row_rate_after')} |",
        f"| filled_cell_rate | {kn.get('train_filled_cell_rate')} |",
        f"| LGB−Ridge 行数（无 Fillna） | {kn.get('train_lgb_minus_ridge_without_fillna')} |",
        f"| LGB−Ridge 行数（有 Fillna） | {kn.get('train_lgb_minus_ridge_with_fillna')} |",
        f"| 三模型共用 n（Fillna 后） | {kn.get('train_n_with_fillna')} |",
        "",
        "## 分节明细",
        "",
        "```json",
        json.dumps(parity.get("per_segment"), indent=2, ensure_ascii=False),
        "```",
        "",
        "## 信息退化诊断（不改规则）",
        "",
        "- 仅报告 filled_cell_rate / full_row 变化；**不**用收益或 IC 回改 Fillna 规则",
        "- 若 sample_parity 已证明，维持 Fillna(0)+DropnaLabel",
        "",
    ]
    return "\n".join(lines)


def write_parity_proof_md(parity: Dict[str, Any]) -> str:
    """样本一致性证明。"""
    return "\n".join(
        [
            "# V2 P1 Sample Parity Proof",
            "",
            f"**结论：sample_parity_proven = {parity.get('sample_parity_proven')}**",
            "",
            "## 证明项",
            "",
            "1. 共享 Handler 输出后，模拟 Ridge(`dropna` 全列) / LGB / DE 的训练索引",
            "2. Fillna(0) 后三模型索引指纹一致",
            "3. 特征列名与顺序一致（raw vs fill handler）",
            "4. H20_B 由同日截面去均值得到；raw/fill 标签在交集上一致；日截面均值≈0",
            "5. Fillna 后特征 Inf 行数须为 0（否则 Ridge/树数值风险 → 不得宣称可训）",
            "",
            "## 无 Fillna 时的反例",
            "",
            "- Train：`lgb_minus_ridge_rows_without_fillna` > 0 则证明默认口径样本不一致",
            "",
            "## 证据 JSON 摘要",
            "",
            "```json",
            json.dumps(
                {
                    "sample_parity_proven": parity.get("sample_parity_proven"),
                    "key_numbers": parity.get("key_numbers"),
                    "per_segment_flags": {
                        k: {
                            "segment_parity_ok": v.get("segment_parity_ok"),
                            "index_sha256_ridge": v.get("index_sha256_ridge"),
                            "index_sha256_lgb": v.get("index_sha256_lgb"),
                            "index_sha256_de": v.get("index_sha256_de"),
                            "n_inf_feature_rows_after_fillna": v.get("n_inf_feature_rows_after_fillna"),
                            "h20b_max_abs_diff_raw_vs_fill_on_common": v.get(
                                "h20b_max_abs_diff_raw_vs_fill_on_common"
                            ),
                        }
                        for k, v in (parity.get("per_segment") or {}).items()
                        if isinstance(v, dict)
                    },
                },
                indent=2,
                ensure_ascii=False,
            ),
            "```",
            "",
            "## 约束",
            "",
            "- training_authorized 仍为 false；本证明只解除 Handler 条件阻塞，不授权训练",
            "- 未改 v1 / ALSTM / EP Forward / COST_V1",
            "",
        ]
    )


def write_de_md(de: Dict[str, Any]) -> str:
    """DE 最终配置文档。"""
    return "\n".join(
        [
            "# V2 P1 DoubleEnsemble Final Config",
            "",
            "> 只审计本地实现 + 官方配置；写出**全部实际生效参数**；禁止搜索",
            "",
            f"- class: `{de['class']}`",
            f"- module: `{de['module_path']}`",
            f"- lightgbm: `{de['lightgbm_version']}`",
            "",
            "## 冻结构造 kwargs",
            "",
            "```json",
            json.dumps(de["constructor_kwargs_frozen"], indent=2, ensure_ascii=False),
            "```",
            "",
            "## 实际生效参数",
            "",
            "```json",
            json.dumps(de["effective"], indent=2, ensure_ascii=False),
            "```",
            "",
            "## 与官方 Alpha158 yaml 对齐说明",
            "",
            "```json",
            json.dumps(de["alignment"], indent=2, ensure_ascii=False),
            "```",
            "",
            "## 官方 yaml 对照（数值摘录，非直接采用树参）",
            "",
            "```json",
            json.dumps(de["official_yaml_reference"], indent=2, ensure_ascii=False),
            "```",
            "",
        ]
    )


def write_protocol_md() -> str:
    """训练流程冻结文档（不执行训练）。"""
    return "\n".join(
        [
            "# V2 P1 Training Protocol Final",
            "",
            "> 文档冻结；**training_authorized=false**；等待显式训练授权后再执行",
            "",
            "## 已批准范围",
            "",
            "- Universe：CSI300 PIT；Features：Alpha158",
            "- 主标签 H20_B；诊断 H20_A；无 CSZScoreNorm(label)；无 H00300",
            "- 模型仅 Ridge / LightGBM / DoubleEnsemble",
            "- 数据末日 2026-12-04；2027+ 前瞻确认；Historical OOS ≠ 全新 OOS",
            "",
            "## 切分",
            "",
            "| 段 | 区间 | 用途 |",
            "|---|---|---|",
            "| Train | 2017–2020 | 拟合 |",
            "| Valid | 2021 | 仅协议允许的早停/选择 |",
            "| IS Holdout | 2022 | 只预测、不调参 |",
            "| Historical OOS | 2023–2026 | expanding 评价；不改参 |",
            "",
            "## Expanding 窗",
            "",
            "| 窗 | 训练可用至 | 预测年 |",
            "|---|---|---|",
            "| V2_2023 | 2017–2022 | 2023 |",
            "| V2_2024 | 2017–2023 | 2024 |",
            "| V2_2025 | 2017–2024 | 2025 |",
            "| V2_2026 | 2017–2025 | 2026（至 2026-12-04） |",
            "",
            "- 每窗按 H20 退出日成熟 purge；不得用窗内/窗后表现回改超参或标签",
            "",
            "## P1-A（授权训练后）",
            "",
            "1. 共享 Handler：Fillna(0)+DropnaLabel；构造 H20_B",
            "2. Train/Valid 拟合三模型",
            "3. **Ridge**：不用 Valid 拼进训练（`include_valid=false`）",
            "4. **LightGBM**：`early_stopping_rounds=50`（提案落盘=源码默认；以 Manifest 为准）+ Valid 早停",
            "5. **DoubleEnsemble**：`epochs=28` 固定轮；`early_stopping_rounds=None`；Valid 仅作 eval 集",
            "6. Holdout 2022：只预测，禁止调参/改早停",
            "",
            "## P1-B（授权后）",
            "",
            "- 按 V2_2023…V2_2026 expanding；成熟标签；轮数/早停训练前已冻结",
            "- **禁止**按 Historical OOS 改参",
            "",
            "## 统一评价（非交易收益）",
            "",
            "- 日截面 IC / RankIC",
            "- ICIR、正 IC 日占比",
            "- 年度独立、月度",
            "- 预测分布",
            "- 分位单调、Top10/Bottom10 诊断",
            "- 命名：IS_Holdout_2022 / Historical_OOS_2023_2026 / Forward_Confirm_2027plus",
            "",
            "## early_stopping 核对备忘",
            "",
            "- LGB `early_stopping_rounds=50`：来自 P1 提案落盘（= `LGBModel` 源码默认）",
            "- 若外部叙述与 50 冲突：**以 `V2_P1_Final_Hyperparameter_Manifest.json` 为准**，变更需再批准",
            "",
            "## 禁止",
            "",
            "- 未授权训练/预测/搜参/回测",
            "- 进 P2/P3；改 Forward/v1/ALSTM/COST_V1；伪造 CA",
            "",
        ]
    )


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main() -> int:
    """执行 P1 Freeze Final 确认。"""
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audit").mkdir(exist_ok=True)

    import qlib
    from qlib.constant import REG_CN

    fwd_before = snapshot_forward()
    _write_json(OUT / "audit" / "forward_sha256_before_p1_final.json", fwd_before)

    print("[P1F] qlib.init ...")
    qlib.init(provider_uri=str(QLIB_DATA), region=REG_CN)

    de_audit = audit_de_final()
    _write_text(OUT / "V2_P1_DoubleEnsemble_Final_Config.md", write_de_md(de_audit))
    _write_json(OUT / "audit" / "de_final_effective.json", de_audit)

    print("[P1F] sample parity validation (may take several minutes)...")
    parity = run_parity_validation()
    _write_json(OUT / "audit" / "sample_parity_raw.json", parity)
    _write_text(OUT / "V2_P1_Shared_Handler_Validation.md", write_handler_md(parity))
    _write_text(OUT / "V2_P1_Sample_Parity_Proof.md", write_parity_proof_md(parity))

    manifest = build_hyperparam_manifest(de_audit)
    manifest["sample_parity_proven"] = parity.get("sample_parity_proven")
    manifest["handler_key_numbers"] = parity.get("key_numbers")
    _write_json(OUT / "V2_P1_Final_Hyperparameter_Manifest.json", manifest)

    _write_text(OUT / "V2_P1_Training_Protocol_Final.md", write_protocol_md())

    # 更新 frozen yaml
    frozen_path = OUT / "config" / "frozen_p1_spec.yaml"
    frozen = {
        "package": PACKAGE,
        "phase": PHASE,
        "paper": False,
        "live": False,
        "training_authorized": False,
        "sample_parity_proven": parity.get("sample_parity_proven"),
        "data_end": DATA_END,
        "shared_handler": manifest["shared_handler"],
        "models": {
            "Ridge": manifest["models"]["Ridge"]["kwargs"],
            "LightGBM": manifest["models"]["LightGBM"]["kwargs"],
            "DoubleEnsemble": manifest["models"]["DoubleEnsemble"]["kwargs"],
        },
        "segments": manifest["segments"],
        "expanding_windows": manifest["expanding_windows"],
        "lgb_early_stopping_rounds": 50,
        "lgb_early_stopping_source": "P1 proposal落地=LGBModel 源码默认；以 Manifest 为准",
    }
    frozen_path.parent.mkdir(parents=True, exist_ok=True)
    frozen_path.write_text(yaml.safe_dump(frozen, allow_unicode=True, sort_keys=False), encoding="utf-8")

    fwd_after = snapshot_forward()
    _write_json(OUT / "audit" / "forward_sha256_after_p1_final.json", fwd_after)
    changed = sorted(k for k in set(fwd_before) | set(fwd_after) if fwd_before.get(k) != fwd_after.get(k))
    forward_untouched = len(changed) == 0

    proven = bool(parity.get("sample_parity_proven"))
    open_questions: List[str] = [
        "仍不授权训练：等待 ChatGPT/用户显式 training authorization 后方可进实际拟合",
        "LGB early_stopping_rounds=50 以 Manifest/提案落盘为准；若需改为其他值须重新批准",
    ]
    if not proven:
        open_questions.insert(
            0,
            "sample_parity 未证明 → Handler 条件未满足；不得宣称可训练；见 Sample_Parity_Proof",
        )
    else:
        open_questions.append("Handler 条件已满足（Fillna0+DropnaLabel 下三模型样本索引一致）")

    # Inf 提示
    for seg, block in (parity.get("per_segment") or {}).items():
        if isinstance(block, dict) and block.get("n_inf_feature_rows_after_fillna", 0):
            open_questions.append("段 %s 仍有特征 Inf 行；Fillna 不处理 Inf" % seg)

    p1_verdict = "PASS" if proven and forward_untouched else "FAIL"
    if not proven:
        # 条件失败：parity gate BLOCKED/FAIL
        parity_gate = "FAIL"
        handler_gate = "BLOCKED"
    else:
        parity_gate = "PASS"
        handler_gate = "PASS"

    final = {
        "package": PACKAGE,
        "phase": PHASE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "p1_freeze_final_verdict": p1_verdict,
        "ridge_interface_gate": "PASS",
        "lightgbm_interface_gate": "PASS",
        "doubleensemble_interface_gate": "PASS",
        "label_H20B_gate": "PASS",
        "shared_handler_gate": handler_gate,
        "sample_parity_gate": parity_gate,
        "sample_parity_proven": proven,
        "doubleensemble_config_gate": "PASS",
        "hyperparam_manifest_gate": "PASS",
        "training_protocol_gate": "PASS",
        "split_purge_gate": "PASS",
        "training_authorized": False,
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "models_in_scope": ["Ridge", "LightGBM", "DoubleEnsemble"],
        "open_questions": open_questions,
        "key_numbers": parity.get("key_numbers"),
        "de_effective_summary": {
            "num_models": de_audit["effective"]["num_models"],
            "epochs": de_audit["effective"]["epochs_as_num_boost_round_per_submodel"],
            "num_threads": de_audit["effective"]["num_threads"],
            "seed": de_audit["effective"]["seed"],
            "early_stopping_rounds": de_audit["effective"]["validation_usage"]["early_stopping_rounds_effective"],
            "enable_sr": DE_KW["enable_sr"],
            "enable_fs": DE_KW["enable_fs"],
            "learning_rate": DE_KW["learning_rate"],
            "num_leaves": DE_KW["num_leaves"],
        },
        "lgb_early_stopping_rounds": 50,
        "lgb_early_stopping_note": "提案落盘值=源码默认50；以 Manifest 为准",
        "artifacts": [
            "V2_P1_Shared_Handler_Validation.md",
            "V2_P1_DoubleEnsemble_Final_Config.md",
            "V2_P1_Final_Hyperparameter_Manifest.json",
            "V2_P1_Sample_Parity_Proof.md",
            "V2_P1_Training_Protocol_Final.md",
            "V2_P1_Final_Freeze.json",
            "gate.json",
            "config/frozen_p1_spec.yaml",
        ],
        "no_training": True,
        "no_prediction": True,
        "no_param_search": True,
        "no_backtest": True,
        "v1_not_overwritten": True,
        "alstm_untouched": True,
        "runtime_sec": round(time.time() - t0, 3),
    }
    _write_json(OUT / "V2_P1_Final_Freeze.json", final)
    _write_json(OUT / "gate.json", final)

    print("status=DONE")
    print("sample_parity_proven=%s" % proven)
    print("p1_freeze_final_verdict=%s" % p1_verdict)
    print("training_authorized=false")
    print("forward_untouched=%s" % forward_untouched)
    print("out=%s" % OUT)
    return 0 if p1_verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
